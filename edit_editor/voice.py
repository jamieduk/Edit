import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
import time

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout
)

try:
    import numpy as np
except Exception:
    np=None

try:
    import sounddevice as sd
except Exception:
    sd=None

try:
    import soundfile as sf
except Exception:
    sf=None

_WHISPER_MODELS={}
_WHISPER_LOCK=threading.Lock()

AUDIO_FILTER="Audio files (*.wav *.mp3 *.m4a *.ogg *.flac);;All files (*)"
AUDIO_EXTENSIONS={".wav", ".mp3", ".m4a", ".ogg", ".flac"}


class AudioRecorder(QObject):
    elapsed=pyqtSignal(int)
    error=pyqtSignal(str)

    def __init__(self, sample_rate=16000, parent=None):
        super().__init__(parent)
        self.sample_rate=int(sample_rate or 16000)
        self._stream=None
        self._chunks=[]
        self._recording=False
        self._start_time=0.0
        self._timer=QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)

    def is_recording(self):
        return self._recording

    def start(self):
        if self._recording:
            return True
        if np is None or sd is None or sf is None:
            self.error.emit("Microphone recording requires numpy, sounddevice and soundfile. Install them with: pip install numpy sounddevice soundfile")
            return False
        self._chunks=[]
        self._start_time=time.monotonic()

        def callback(indata, frames, time_info, status):
            try:
                self._chunks.append(indata.copy())
            except Exception:
                pass

        try:
            stream=sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="float32", callback=callback)
            stream.start()
        except Exception as exc:
            self.error.emit("Could not start microphone recording: %s" % exc)
            return False
        self._stream=stream
        self._recording=True
        self._timer.start()
        self.elapsed.emit(0)
        return True

    def stop(self):
        if not self._recording:
            return None
        self._recording=False
        self._timer.stop()
        stream=self._stream
        self._stream=None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        if not self._chunks:
            self.error.emit("No audio was captured from the microphone.")
            return None
        try:
            data=np.concatenate(self._chunks, axis=0)
            if getattr(data, "ndim", 1)>1:
                data=data[:, 0]
            fd, path=tempfile.mkstemp(prefix="edit_editor_recording_", suffix=".wav")
            os.close(fd)
            sf.write(path, data, self.sample_rate, subtype="PCM_16")
        except Exception as exc:
            self.error.emit("Could not save the recording: %s" % exc)
            return None
        finally:
            self._chunks=[]
        return path

    def cancel(self):
        self._recording=False
        self._timer.stop()
        stream=self._stream
        self._stream=None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self._chunks=[]

    def _tick(self):
        if self._recording:
            self.elapsed.emit(int(time.monotonic()-self._start_time))


def _convert_to_wav_16k(path):
    if np is None:
        raise RuntimeError("numpy is required for audio conversion")
    target=16000
    temp_path=None
    if sf is not None:
        try:
            data, samplerate=sf.read(path, dtype="float32", always_2d=False)
            if getattr(data, "ndim", 1)>1:
                data=data.mean(axis=1)
            if samplerate!=target and len(data)>0:
                new_length=int(round(len(data)*target/samplerate))
                if new_length<=0:
                    new_length=1
                old_x=np.linspace(0.0, len(data)-1, num=len(data))
                new_x=np.linspace(0.0, len(data)-1, num=new_length)
                data=np.interp(new_x, old_x, data).astype("float32")
            fd, temp_path=tempfile.mkstemp(prefix="edit_editor_audio_", suffix=".wav")
            os.close(fd)
            sf.write(temp_path, data, target, subtype="PCM_16")
            return temp_path
        except Exception:
            if temp_path:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
    ffmpeg=shutil.which("ffmpeg")
    if ffmpeg:
        fd, temp_path=tempfile.mkstemp(prefix="edit_editor_audio_", suffix=".wav")
        os.close(fd)
        try:
            result=subprocess.run([ffmpeg, "-y", "-i", path, "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", temp_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        except Exception as exc:
            result=None
        if result is not None and result.returncode==0 and os.path.exists(temp_path):
            return temp_path
        try:
            os.remove(temp_path)
        except OSError:
            pass
    raise RuntimeError("Could not decode the audio file. Install soundfile/ffmpeg or use the faster-whisper engine, which supports common formats.")


def _default_whisper_cache():
    import sys
    if os.name=="nt":
        base=os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        candidate=Path(base)/"Edit-Editor"/"whisper"
    elif sys.platform=="darwin":
        candidate=Path.home()/"Library"/"Caches"/"Edit-Editor"/"whisper"
    else:
        base=os.environ.get("XDG_CACHE_HOME") or str(Path.home()/".cache")
        candidate=Path(base)/"edit-editor"/"whisper"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        test=candidate/".write_test"
        test.write_text("ok", encoding="utf-8")
        test.unlink()
        return candidate
    except Exception:
        fallback=Path(tempfile.gettempdir())/"edit-editor-whisper-cache"
        try:
            fallback.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return fallback


def transcribe_with_faster_whisper(path, model_size="base", language="", device="cpu", compute_type="int8"):
    model_key="%s|%s|%s" % (model_size, device, compute_type)
    download_root=str(_default_whisper_cache())
    with _WHISPER_LOCK:
        model=_WHISPER_MODELS.get(model_key)
        if model is None:
            env_keys=("HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "TRANSFORMERS_CACHE")
            saved={key: os.environ.get(key) for key in env_keys}
            try:
                os.environ["HF_HOME"]=download_root
                os.environ["HF_HUB_CACHE"]=os.path.join(download_root, "hub")
                os.environ["HUGGINGFACE_HUB_CACHE"]=os.path.join(download_root, "hub")
                os.environ["TRANSFORMERS_CACHE"]=os.path.join(download_root, "transformers")
                try:
                    from faster_whisper import WhisperModel
                except Exception:
                    raise RuntimeError("faster-whisper is not installed. Install it with: pip install faster-whisper — or choose another engine in Preferences > Voice & Audio. The first run downloads the selected model.")
                try:
                    model=WhisperModel(model_size, device=device, compute_type=compute_type, download_root=download_root)
                except TypeError:
                    model=WhisperModel(model_size, device=device, compute_type=compute_type)
            finally:
                for key, value in saved.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key]=value
            _WHISPER_MODELS[model_key]=model
    segments, info=model.transcribe(path, language=(language or None), vad_filter=True)
    parts=[]
    for segment in segments:
        text=(getattr(segment, "text", "") or "").strip()
        if text:
            parts.append(text)
    return " ".join(parts).strip()


def transcribe_with_whisper_cpp(path, executable="", model="", language=""):
    if not executable or not os.path.isfile(executable):
        raise RuntimeError("whisper.cpp executable not found. Set its path in Preferences > Voice & Audio, or switch to another transcription engine.")
    if not model or not os.path.isfile(model):
        raise RuntimeError("whisper.cpp model file (.bin) not found. Set its path in Preferences > Voice & Audio.")
    wav_path=None
    cleanup=False
    try:
        if str(path).lower().endswith(".wav") and sf is not None:
            try:
                info=sf.info(path)
                if info.samplerate==16000 and info.channels==1 and info.subtype=="PCM_16":
                    wav_path=path
                else:
                    wav_path=_convert_to_wav_16k(path)
                    cleanup=True
            except Exception:
                wav_path=_convert_to_wav_16k(path)
                cleanup=True
        else:
            wav_path=_convert_to_wav_16k(path)
            cleanup=True
        args=[executable, "-m", model, "-f", wav_path, "-nt"]
        if language:
            args+=["-l", language]
        try:
            result=subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900)
        except subprocess.TimeoutExpired:
            raise RuntimeError("whisper.cpp transcription timed out")
        text=""
        if result.returncode==0:
            text=(result.stdout or b"").decode("utf-8", errors="replace")
        else:
            fallback_args=[executable, "-m", model, "-f", wav_path]
            if language:
                fallback_args+=["-l", language]
            retry=subprocess.run(fallback_args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=900)
            if retry.returncode!=0:
                error_text=(result.stderr or b"").decode("utf-8", errors="replace").strip()
                if not error_text:
                    error_text=(retry.stderr or b"").decode("utf-8", errors="replace").strip()
                raise RuntimeError("whisper.cpp failed: %s" % (error_text or "unknown error"))
            lines=[]
            for line in (retry.stdout or b"").decode("utf-8", errors="replace").splitlines():
                cleaned=re.sub(r"^\s*\[[^\]]*\]\s*", "", line).strip()
                if cleaned:
                    lines.append(cleaned)
            text=" ".join(lines)
        text=re.sub(r"^\s*\[[^\]]*\]\s*", "", text, flags=re.MULTILINE)
        text=" ".join(text.split())
        return text.strip()
    finally:
        if cleanup and wav_path:
            try:
                os.remove(wav_path)
            except OSError:
                pass


def transcribe_with_api(path, base="", api_key="", user_agent="", session_id="", model="whisper-1", language="", timeout=180):
    import requests
    from .ai_client import normalize_base, build_headers, _parse_error
    url=normalize_base(base)+"/audio/transcriptions"
    headers=build_headers(api_key, user_agent, session_id)
    headers.pop("Content-Type", None)
    data={"model": model or "whisper-1"}
    if language:
        data["language"]=language
    try:
        with open(path, "rb") as handle:
            files={"file": (os.path.basename(path), handle, "application/octet-stream")}
            response=requests.post(url, headers=headers, files=files, data=data, timeout=timeout)
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError("Could not connect to %s: %s" % (url, exc))
    except requests.exceptions.Timeout:
        raise RuntimeError("Transcription request timed out")
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("Transcription request failed: %s" % exc)
    if response.status_code>=400:
        raise RuntimeError("Transcription API error %s: %s" % (response.status_code, _parse_error(response)))
    try:
        payload=response.json()
    except Exception:
        payload={}
    text=payload.get("text") if isinstance(payload, dict) else None
    if not text:
        raise RuntimeError("Transcription API returned no text")
    return str(text).strip()


def transcribe_audio(path, options):
    options=options or {}
    engine=options.get("engine", "faster-whisper")
    language=(options.get("language") or "").strip()
    if engine=="whisper-cpp":
        text=transcribe_with_whisper_cpp(path, options.get("whisper_cpp_path", ""), options.get("whisper_cpp_model", ""), language)
    elif engine=="api":
        text=transcribe_with_api(
            path,
            options.get("api_base", ""),
            options.get("api_key", ""),
            options.get("user_agent", ""),
            options.get("session_id", ""),
            options.get("api_model", "whisper-1"),
            language
        )
    else:
        text=transcribe_with_faster_whisper(path, options.get("faster_whisper_model", "base"), language)
    if not text or not text.strip():
        raise RuntimeError("No speech was recognized in the audio.")
    return text.strip()


class TranscribeWorker(QThread):
    succeeded=pyqtSignal(str)
    failed=pyqtSignal(str)

    def __init__(self, audio_path, options, parent=None):
        super().__init__(parent)
        self.audio_path=audio_path
        self.options=dict(options or {})

    def run(self):
        try:
            text=transcribe_audio(self.audio_path, self.options)
            self.succeeded.emit(text)
        except Exception as exc:
            self.failed.emit(str(exc))


class TranscriptDialog(QDialog):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Audio Transcription")
        self.setModal(True)
        self.resize(540, 340)
        self.choice="cancel"
        layout=QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        note=QLabel("Transcription result (you can edit it before using):")
        note.setObjectName("mutedLabel")
        layout.addWidget(note)
        self.text_edit=QPlainTextEdit()
        self.text_edit.setPlainText(text)
        self.text_edit.setMinimumHeight(160)
        layout.addWidget(self.text_edit, 1)
        buttons=QHBoxLayout()
        buttons.setSpacing(6)
        cancel_button=QPushButton("Cancel")
        insert_button=QPushButton("Insert at Cursor")
        prompt_button=QPushButton("Put in AI Prompt")
        send_button=QPushButton("Send to AI")
        send_button.setObjectName("primaryButton")
        cancel_button.clicked.connect(self._cancel)
        insert_button.clicked.connect(lambda: self._choose("insert"))
        prompt_button.clicked.connect(lambda: self._choose("prompt"))
        send_button.clicked.connect(lambda: self._choose("send"))
        buttons.addWidget(cancel_button)
        buttons.addStretch(1)
        buttons.addWidget(insert_button)
        buttons.addWidget(prompt_button)
        buttons.addWidget(send_button)
        layout.addLayout(buttons)

    def _cancel(self):
        self.choice="cancel"
        self.reject()

    def _choose(self, choice):
        self.choice=choice
        self.accept()

    def result_text(self):
        return self.text_edit.toPlainText().strip()
