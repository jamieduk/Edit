import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

from PyQt6.QtCore import QThread, pyqtSignal

try:
    import pyttsx3
except Exception:
    pyttsx3=None

try:
    import soundfile as sf
    import sounddevice as sd
except Exception:
    sf=None
    sd=None

_VOICES_CACHE=None


def chunk_text(text, max_chars=280):
    text=(text or "").strip()
    if not text:
        return []
    chunks=[]
    for paragraph in re.split(r"\n+", text):
        paragraph=paragraph.strip()
        if not paragraph:
            continue
        sentences=re.split(r"(?<=[.!?;:])\s+", paragraph)
        current=""
        for sentence in sentences:
            sentence=sentence.strip()
            if not sentence:
                continue
            if len(sentence)>max_chars:
                if current:
                    chunks.append(current)
                    current=""
                for word in sentence.split():
                    if len(current)+len(word)+1>max_chars:
                        if current:
                            chunks.append(current)
                        current=word
                    else:
                        current=(current+" "+word).strip()
                if current:
                    chunks.append(current)
                    current=""
                continue
            if len(current)+len(sentence)+1>max_chars:
                if current:
                    chunks.append(current)
                current=sentence
            else:
                current=(current+" "+sentence).strip()
        if current:
            chunks.append(current)
    return chunks or [text[:max_chars]]


def list_voices(force=False):
    global _VOICES_CACHE
    if _VOICES_CACHE is not None and not force:
        return list(_VOICES_CACHE)
    voices=[]
    if pyttsx3 is not None:
        try:
            engine=pyttsx3.init()
            for voice in engine.getProperty("voices") or []:
                voice_id=str(getattr(voice, "id", "") or "")
                name=str(getattr(voice, "name", "") or voice_id)
                languages=getattr(voice, "languages", None) or []
                language_text=""
                if languages:
                    try:
                        first=languages[0]
                        if isinstance(first, bytes):
                            language_text=first.decode("utf-8", errors="ignore")
                        else:
                            language_text=str(first)
                    except Exception:
                        language_text=""
                label=name
                if language_text:
                    label="%s (%s)" % (name, language_text)
                voices.append({"id": voice_id, "name": label})
            try:
                engine.stop()
            except Exception:
                pass
        except Exception:
            voices=[]
    _VOICES_CACHE=voices
    return list(voices)


def _play_with_sounddevice(path, stop_check, pause_check):
    if sf is None or sd is None:
        return False
    try:
        data, samplerate=sf.read(path, dtype="float32")
    except Exception:
        return False
    try:
        if getattr(data, "ndim", 1)>1:
            data=data.mean(axis=1)
        sd.play(data, samplerate)
        stream=sd.get_stream()
        while stream is not None and stream.active:
            if stop_check():
                try:
                    sd.stop()
                except Exception:
                    pass
                break
            time.sleep(0.03)
        return True
    except Exception:
        try:
            sd.stop()
        except Exception:
            pass
        return False


def _play_with_platform_player(path, stop_check):
    if os.name=="nt":
        try:
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME)
            return True
        except Exception:
            return False
    if sys_platform_is_mac():
        candidates=[["afplay", path]]
    else:
        candidates=[["paplay", path], ["aplay", "-q", path], ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]]
    for command in candidates:
        if shutil.which(command[0]) is None:
            continue
        try:
            proc=subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while proc.poll() is None:
                if stop_check():
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
                    break
                time.sleep(0.05)
            return True
        except Exception:
            continue
    return False


def sys_platform_is_mac():
    import sys
    return sys.platform=="darwin"


class TTSWorker(QThread):
    started=pyqtSignal()
    paused_changed=pyqtSignal(bool)
    finished=pyqtSignal()
    failed=pyqtSignal(str)
    chunk_changed=pyqtSignal(str)

    def __init__(self, text, voice="", rate=175, volume=0.9, engine="pyttsx3", piper_path="", piper_model="", parent=None):
        super().__init__(parent)
        self.text=text or ""
        self.voice=voice or ""
        self.rate=int(rate or 175)
        self.volume=float(volume if volume is not None else 0.9)
        self.engine_name=engine or "pyttsx3"
        self.piper_path=piper_path or ""
        self.piper_model=piper_model or ""
        self._stop=False
        self._paused=False
        self._lock=threading.Lock()
        self._engine=None
        self._temp_files=[]

    def stop(self):
        with self._lock:
            self._stop=True
            self._paused=False
        engine=self._engine
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass

    def toggle_pause(self):
        with self._lock:
            if self._stop:
                return
            self._paused=not self._paused
            paused=self._paused
        self.paused_changed.emit(paused)
        return paused

    def is_paused(self):
        return self._paused

    def _wait_if_paused(self):
        while True:
            with self._lock:
                if self._stop:
                    return False
                paused=self._paused
            if not paused:
                return True
            time.sleep(0.06)

    def _stop_requested(self):
        with self._lock:
            return self._stop

    def run(self):
        self.started.emit()
        try:
            if self.engine_name=="piper":
                self._run_piper()
            else:
                self._run_pyttsx3()
        except Exception as exc:
            self.failed.emit(str(exc))
            self._cleanup_temp()
            return
        self._cleanup_temp()
        self.finished.emit()

    def _run_pyttsx3(self):
        if pyttsx3 is None:
            raise RuntimeError("pyttsx3 is not installed. Run: pip install pyttsx3 (or switch to Piper TTS in TTS Settings).")
        chunks=chunk_text(self.text)
        if not chunks:
            return
        engine=pyttsx3.init()
        self._engine=engine
        try:
            if self.voice:
                try:
                    engine.setProperty("voice", self.voice)
                except Exception:
                    pass
            try:
                engine.setProperty("rate", max(50, min(self.rate, 450)))
            except Exception:
                pass
            try:
                engine.setProperty("volume", max(0.0, min(self.volume, 1.0)))
            except Exception:
                pass
            for chunk in chunks:
                if not self._wait_if_paused():
                    break
                self.chunk_changed.emit(chunk[:160])
                engine.say(chunk)
                engine.runAndWait()
                if self._stop_requested():
                    try:
                        engine.stop()
                    except Exception:
                        pass
                    break
        finally:
            try:
                engine.stop()
            except Exception:
                pass
            self._engine=None

    def _run_piper(self):
        if not self.piper_path or not os.path.isfile(self.piper_path):
            raise RuntimeError("Piper TTS executable not found. Set the Piper executable path in TTS Settings or switch to pyttsx3.")
        if not self.piper_model or not os.path.isfile(self.piper_model):
            raise RuntimeError("Piper voice model not found. Set the .onnx model path in TTS Settings or switch to pyttsx3.")
        chunks=chunk_text(self.text, max_chars=220)
        if not chunks:
            return
        for chunk in chunks:
            if not self._wait_if_paused():
                break
            self.chunk_changed.emit(chunk[:160])
            fd, wav_path=tempfile.mkstemp(prefix="edit_editor_piper_", suffix=".wav")
            os.close(fd)
            self._temp_files.append(wav_path)
            try:
                result=subprocess.run(
                    [self.piper_path, "--model", self.piper_model, "--output_file", wav_path],
                    input=chunk.encode("utf-8"),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=120
                )
            except subprocess.TimeoutExpired:
                raise RuntimeError("Piper TTS timed out")
            if result.returncode!=0:
                message=(result.stderr or b"").decode("utf-8", errors="replace").strip()
                raise RuntimeError("Piper TTS failed: %s" % (message or "unknown error"))
            if not os.path.exists(wav_path) or os.path.getsize(wav_path)==0:
                raise RuntimeError("Piper TTS produced no audio")
            played=_play_with_sounddevice(wav_path, self._stop_requested, lambda: self._paused)
            if not played:
                _play_with_platform_player(wav_path, self._stop_requested)
            if self._stop_requested():
                break

    def _cleanup_temp(self):
        for path in self._temp_files:
            try:
                os.remove(path)
            except OSError:
                pass
        self._temp_files=[]
