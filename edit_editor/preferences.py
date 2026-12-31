from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFontComboBox, QFormLayout,
    QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget
)

from .ai_settings import AISettingsDialog, AISettingsWidget
from .spellcheck import SUPPORTED_LANGUAGES
from .theme import get_palette
from .tts import list_voices


def _scroll_page(widget):
    area=QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


class TTSSettingsWidget(QWidget):
    preview_requested=pyqtSignal(dict)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config=config
        self._build_ui()
        self.load_from_config()

    def _build_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        info=QLabel("Read Aloud uses the selected text when something is highlighted, otherwise it reads the entire active document. The default engine is pyttsx3 (offline, cross-platform). Piper TTS is an optional neural engine hook if you have a Piper executable and voice .onnx model installed.")
        info.setWordWrap(True)
        info.setObjectName("mutedLabel")
        root.addWidget(info)
        form=QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.engine_combo=QComboBox()
        self.engine_combo.addItem("pyttsx3 (offline, cross-platform)", "pyttsx3")
        self.engine_combo.addItem("Piper TTS (neural, optional)", "piper")
        self.engine_combo.currentIndexChanged.connect(self._update_piper_enabled)
        form.addRow("TTS Engine", self.engine_combo)
        voice_row=QWidget()
        voice_layout=QHBoxLayout(voice_row)
        voice_layout.setContentsMargins(0, 0, 0, 0)
        voice_layout.setSpacing(6)
        self.voice_combo=QComboBox()
        self.voice_combo.setMinimumWidth(220)
        self.refresh_voices_button=QPushButton("Refresh Voices")
        self.refresh_voices_button.clicked.connect(lambda: self.refresh_voices(force=True))
        voice_layout.addWidget(self.voice_combo, 1)
        voice_layout.addWidget(self.refresh_voices_button)
        form.addRow("Voice", voice_row)
        self.rate_spin=QSpinBox()
        self.rate_spin.setRange(50, 450)
        self.rate_spin.setSingleStep(5)
        self.rate_spin.setSuffix(" wpm")
        form.addRow("Rate", self.rate_spin)
        self.volume_spin=QSpinBox()
        self.volume_spin.setRange(0, 100)
        self.volume_spin.setSuffix(" %")
        form.addRow("Volume", self.volume_spin)
        piper_exe_row=QWidget()
        piper_exe_layout=QHBoxLayout(piper_exe_row)
        piper_exe_layout.setContentsMargins(0, 0, 0, 0)
        piper_exe_layout.setSpacing(6)
        self.piper_path_input=QLineEdit()
        self.piper_path_input.setPlaceholderText("Path to Piper executable (optional)")
        self.piper_browse_button=QPushButton("Browse...")
        self.piper_browse_button.clicked.connect(self._browse_piper)
        piper_exe_layout.addWidget(self.piper_path_input, 1)
        piper_exe_layout.addWidget(self.piper_browse_button)
        form.addRow("Piper Executable", piper_exe_row)
        piper_model_row=QWidget()
        piper_model_layout=QHBoxLayout(piper_model_row)
        piper_model_layout.setContentsMargins(0, 0, 0, 0)
        piper_model_layout.setSpacing(6)
        self.piper_model_input=QLineEdit()
        self.piper_model_input.setPlaceholderText("Path to Piper voice model (.onnx)")
        self.piper_model_browse_button=QPushButton("Browse...")
        self.piper_model_browse_button.clicked.connect(self._browse_piper_model)
        piper_model_layout.addWidget(self.piper_model_input, 1)
        piper_model_layout.addWidget(self.piper_model_browse_button)
        form.addRow("Piper Voice Model", piper_model_row)
        root.addLayout(form)
        preview_row=QHBoxLayout()
        self.preview_button=QPushButton("Preview Voice")
        self.preview_button.setToolTip("Read a short sample using the settings currently shown (saved or not)")
        self.preview_button.clicked.connect(self._preview)
        preview_row.addWidget(self.preview_button)
        preview_row.addStretch(1)
        root.addLayout(preview_row)
        self.status_label=QLabel("")
        self.status_label.setObjectName("mutedLabel")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)
        root.addStretch(1)

    def refresh_voices(self, force=False):
        current_id=self.voice_combo.currentData()
        if current_id is None:
            current_id=self.voice_combo.currentText()
        voices=list_voices(force=force)
        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        self.voice_combo.addItem("System default voice", "")
        for voice in voices:
            self.voice_combo.addItem(voice["name"] or voice["id"], voice["id"])
        saved_id=(self.config.data.get("tts", {}).get("voice") or "")
        wanted=current_id if current_id is not None else saved_id
        if wanted:
            index=self.voice_combo.findData(wanted)
            if index<0:
                self.voice_combo.addItem("Saved voice (%s)" % wanted, wanted)
                index=self.voice_combo.count()-1
            self.voice_combo.setCurrentIndex(index)
        self.voice_combo.blockSignals(False)
        if not voices:
            self.status_label.setText("No pyttsx3 voices were reported by this system. pyttsx3 may still work with its default voice; check that the engine is installed and audio drivers are available.")

    def _browse_piper(self):
        start=self.piper_path_input.text().strip() or ""
        path, _filter=QFileDialog.getOpenFileName(self, "Select Piper Executable", start, "Executables (*);;All files (*)")
        if path:
            self.piper_path_input.setText(path)

    def _browse_piper_model(self):
        start=self.piper_model_input.text().strip() or ""
        path, _filter=QFileDialog.getOpenFileName(self, "Select Piper Voice Model", start, "ONNX models (*.onnx);;All files (*)")
        if path:
            self.piper_model_input.setText(path)

    def _update_piper_enabled(self):
        enabled=self.engine_combo.currentData()=="piper"
        for widget in (self.piper_path_input, self.piper_browse_button, self.piper_model_input, self.piper_model_browse_button):
            widget.setEnabled(enabled)

    def _preview(self):
        settings=dict(self.config.data.get("tts", {}))
        settings.update({
            "engine": self.engine_combo.currentData() or "pyttsx3",
            "voice": self.voice_combo.currentData() or "",
            "rate": int(self.rate_spin.value()),
            "volume": float(self.volume_spin.value())/100.0,
            "piper_path": self.piper_path_input.text().strip(),
            "piper_model": self.piper_model_input.text().strip()
        })
        self.status_label.setText("Playing preview...")
        self.preview_requested.emit(settings)

    def load_from_config(self):
        tts=self.config.data.get("tts", {})
        index=self.engine_combo.findData(tts.get("engine", "pyttsx3"))
        self.engine_combo.setCurrentIndex(index if index>=0 else 0)
        self.rate_spin.setValue(int(tts.get("rate", 175) or 175))
        self.volume_spin.setValue(int(round(float(tts.get("volume", 0.9) if tts.get("volume") is not None else 0.9)*100)))
        self.piper_path_input.setText(tts.get("piper_path") or "")
        self.piper_model_input.setText(tts.get("piper_model") or "")
        self.refresh_voices(force=False)
        saved_voice=tts.get("voice") or ""
        if saved_voice:
            index=self.voice_combo.findData(saved_voice)
            if index<0:
                self.voice_combo.addItem("Saved voice (%s)" % saved_voice, saved_voice)
                index=self.voice_combo.count()-1
            self.voice_combo.setCurrentIndex(index)
        self._update_piper_enabled()

    def apply_to_config(self):
        self.config.data["tts"]={
            "engine": self.engine_combo.currentData() or "pyttsx3",
            "voice": self.voice_combo.currentData() or "",
            "rate": int(self.rate_spin.value()),
            "volume": round(float(self.volume_spin.value())/100.0, 2),
            "piper_path": self.piper_path_input.text().strip(),
            "piper_model": self.piper_model_input.text().strip()
        }


class AudioSettingsWidget(QWidget):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config=config
        self._build_ui()
        self.load_from_config()

    def _build_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        info=QLabel("Voice Input records from the system microphone and Upload Audio accepts .wav, .mp3, .m4a, .ogg and .flac files. Local offline transcription is supported through faster-whisper (optional pip package) or a local whisper.cpp executable. The API option posts audio to <AI base URL>/audio/transcriptions if your endpoint supports it.")
        info.setWordWrap(True)
        info.setObjectName("mutedLabel")
        root.addWidget(info)
        form=QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.engine_combo=QComboBox()
        self.engine_combo.addItem("faster-whisper (local offline)", "faster-whisper")
        self.engine_combo.addItem("whisper.cpp (local offline)", "whisper-cpp")
        self.engine_combo.addItem("OpenAI-compatible API (audio/transcriptions)", "api")
        self.engine_combo.currentIndexChanged.connect(self._update_enabled)
        form.addRow("Transcription Engine", self.engine_combo)
        self.faster_model_combo=QComboBox()
        self.faster_model_combo.setEditable(True)
        self.faster_model_combo.addItems(["tiny", "base", "small", "medium", "large-v3"])
        self.faster_model_combo.setToolTip("faster-whisper model size (or a local model path). Larger models are slower but more accurate; the first use downloads the model.")
        form.addRow("faster-whisper Model", self.faster_model_combo)
        faster_note=QLabel("Install optional local transcription with: pip install faster-whisper")
        faster_note.setObjectName("mutedLabel")
        faster_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("", faster_note)
        whisper_exe_row=QWidget()
        whisper_exe_layout=QHBoxLayout(whisper_exe_row)
        whisper_exe_layout.setContentsMargins(0, 0, 0, 0)
        whisper_exe_layout.setSpacing(6)
        self.whisper_cpp_path_input=QLineEdit()
        self.whisper_cpp_path_input.setPlaceholderText("Path to whisper.cpp executable (e.g. whisper-cli)")
        self.whisper_cpp_browse=QPushButton("Browse...")
        self.whisper_cpp_browse.clicked.connect(self._browse_whisper_cpp)
        whisper_exe_layout.addWidget(self.whisper_cpp_path_input, 1)
        whisper_exe_layout.addWidget(self.whisper_cpp_browse)
        form.addRow("whisper.cpp Executable", whisper_exe_row)
        whisper_model_row=QWidget()
        whisper_model_layout=QHBoxLayout(whisper_model_row)
        whisper_model_layout.setContentsMargins(0, 0, 0, 0)
        whisper_model_layout.setSpacing(6)
        self.whisper_cpp_model_input=QLineEdit()
        self.whisper_cpp_model_input.setPlaceholderText("Path to whisper.cpp model (ggml-*.bin)")
        self.whisper_cpp_model_browse=QPushButton("Browse...")
        self.whisper_cpp_model_browse.clicked.connect(self._browse_whisper_cpp_model)
        whisper_model_layout.addWidget(self.whisper_cpp_model_input, 1)
        whisper_model_layout.addWidget(self.whisper_cpp_model_browse)
        form.addRow("whisper.cpp Model", whisper_model_row)
        self.api_model_input=QLineEdit()
        self.api_model_input.setPlaceholderText("whisper-1")
        form.addRow("API Transcription Model", self.api_model_input)
        self.language_input=QLineEdit()
        self.language_input.setPlaceholderText("auto (leave blank for automatic detection)")
        self.language_input.setToolTip("Optional ISO language code such as en, es, fr, de. Leave blank for auto detection.")
        form.addRow("Language", self.language_input)
        self.max_seconds_spin=QSpinBox()
        self.max_seconds_spin.setRange(5, 600)
        self.max_seconds_spin.setSuffix(" s")
        self.max_seconds_spin.setToolTip("Maximum microphone recording length. Recording stops automatically at this limit.")
        form.addRow("Max Recording Length", self.max_seconds_spin)
        root.addLayout(form)
        after=QLabel("After transcription a dialog lets you edit the text and choose Insert at Cursor, Put in AI Prompt, or Send to AI.")
        after.setWordWrap(True)
        after.setObjectName("mutedLabel")
        root.addWidget(after)
        root.addStretch(1)

    def _browse_whisper_cpp(self):
        start=self.whisper_cpp_path_input.text().strip() or ""
        path, _filter=QFileDialog.getOpenFileName(self, "Select whisper.cpp Executable", start, "Executables (*);;All files (*)")
        if path:
            self.whisper_cpp_path_input.setText(path)

    def _browse_whisper_cpp_model(self):
        start=self.whisper_cpp_model_input.text().strip() or ""
        path, _filter=QFileDialog.getOpenFileName(self, "Select whisper.cpp Model", start, "whisper.cpp models (*.bin);;All files (*)")
        if path:
            self.whisper_cpp_model_input.setText(path)

    def _update_enabled(self):
        engine=self.engine_combo.currentData()
        faster=engine=="faster-whisper"
        cpp=engine=="whisper-cpp"
        api=engine=="api"
        self.faster_model_combo.setEnabled(faster)
        for widget in (self.whisper_cpp_path_input, self.whisper_cpp_browse, self.whisper_cpp_model_input, self.whisper_cpp_model_browse):
            widget.setEnabled(cpp)
        self.api_model_input.setEnabled(api)

    def load_from_config(self):
        audio=self.config.data.get("audio", {})
        index=self.engine_combo.findData(audio.get("engine", "faster-whisper"))
        self.engine_combo.setCurrentIndex(index if index>=0 else 0)
        self.faster_model_combo.setCurrentText(audio.get("faster_whisper_model") or "base")
        self.whisper_cpp_path_input.setText(audio.get("whisper_cpp_path") or "")
        self.whisper_cpp_model_input.setText(audio.get("whisper_cpp_model") or "")
        self.api_model_input.setText(audio.get("api_model") or "whisper-1")
        self.language_input.setText(audio.get("language") or "")
        self.max_seconds_spin.setValue(int(audio.get("max_seconds", 120) or 120))
        self._update_enabled()

    def apply_to_config(self):
        audio=self.config.data.setdefault("audio", {})
        audio["engine"]=self.engine_combo.currentData() or "faster-whisper"
        audio["faster_whisper_model"]=self.faster_model_combo.currentText().strip() or "base"
        audio["whisper_cpp_path"]=self.whisper_cpp_path_input.text().strip()
        audio["whisper_cpp_model"]=self.whisper_cpp_model_input.text().strip()
        audio["api_model"]=self.api_model_input.text().strip() or "whisper-1"
        audio["language"]=self.language_input.text().strip()
        audio["max_seconds"]=int(self.max_seconds_spin.value())
        audio.setdefault("sample_rate", 16000)


class PreferencesDialog(QDialog):
    preview_tts_requested=pyqtSignal(dict)
    customize_toolbar_requested=pyqtSignal()
    center_window_requested=pyqtSignal()
    reset_geometry_requested=pyqtSignal()
    applied=pyqtSignal()
    standalone_ai_saved=pyqtSignal()
    skills_changed=pyqtSignal()
    settings_imported=pyqtSignal()

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config=config
        self.setWindowTitle("Preferences — Edit-Editor")
        self.setModal(True)
        self.resize(880, 800)
        root=QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        self.tabs=QTabWidget()
        self.tabs.addTab(self._build_general_tab(), "General")
        self.tabs.addTab(_scroll_page(self._build_editor_tab()), "Editor")
        self.tabs.addTab(_scroll_page(self._build_appearance_tab()), "Appearance")
        self.tabs.addTab(_scroll_page(self._build_spell_tab()), "Spell Check")
        self.ai_tab=AISettingsWidget(self.config, embedded=True)
        self.ai_tab.skills_tab.skills_changed.connect(self.skills_changed.emit)
        self.ai_tab.settings_imported.connect(self.settings_imported.emit)
        self.ai_tab.back_requested.connect(lambda: self.tabs.setCurrentIndex(0))
        self.ai_tab.open_standalone_requested.connect(self._open_standalone_ai_settings)
        self.tabs.addTab(self.ai_tab, "AI Settings")
        self.tts_tab=TTSSettingsWidget(self.config)
        self.tts_tab.preview_requested.connect(self.preview_tts_requested.emit)
        self.tabs.addTab(_scroll_page(self.tts_tab), "Text to Speech")
        self.audio_tab=AudioSettingsWidget(self.config)
        self.tabs.addTab(_scroll_page(self.audio_tab), "Voice & Audio")
        root.addWidget(self.tabs, 1)
        footer=QHBoxLayout()
        footer.setSpacing(8)
        hint=QLabel("Preferences and AI Settings are linked: AI Settings is available here as a tab, as a standalone window, from the AI Settings menu and from the AI pane gear button.")
        hint.setWordWrap(True)
        hint.setObjectName("mutedLabel")
        hint.setMaximumWidth(470)
        footer.addWidget(hint, 1)
        self.apply_button=QPushButton("Apply")
        self.cancel_button=QPushButton("Cancel")
        self.ok_button=QPushButton("OK")
        self.ok_button.setObjectName("primaryButton")
        self.ok_button.setDefault(True)
        self.apply_button.clicked.connect(self._apply_clicked)
        self.cancel_button.clicked.connect(self.reject)
        self.ok_button.clicked.connect(self._ok_clicked)
        footer.addWidget(self.apply_button)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.ok_button)
        root.addLayout(footer)
        self.load_from_config()

    def _build_general_tab(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)
        ai_group=QGroupBox("AI Integration")
        ai_layout=QVBoxLayout(ai_group)
        ai_text=QLabel("OpenCode Go-compatible AI assistant with model selector (Fetch Models), one-touch context reading (Alt+I), agent mode (default OFF), tools, sandbox and planning / build-test modes. AI Settings appears as its own tab in Preferences and as a standalone window; both have the same options and link back to each other.")
        ai_text.setWordWrap(True)
        ai_text.setObjectName("mutedLabel")
        ai_layout.addWidget(ai_text)
        ai_buttons=QHBoxLayout()
        load_ai_button=QPushButton("Load AI Settings")
        load_ai_button.setObjectName("primaryButton")
        load_ai_button.setToolTip("Jump to the AI Settings tab inside Preferences")
        load_ai_button.clicked.connect(lambda: self.tabs.setCurrentWidget(self.ai_tab))
        standalone_ai_button=QPushButton("Open Standalone AI Settings...")
        standalone_ai_button.setToolTip("Open AI Settings in its own window (same options, with a link back to Preferences)")
        standalone_ai_button.clicked.connect(self._open_standalone_ai_settings)
        ai_buttons.addWidget(load_ai_button)
        ai_buttons.addWidget(standalone_ai_button)
        ai_buttons.addStretch(1)
        ai_layout.addLayout(ai_buttons)
        layout.addWidget(ai_group)
        toolbar_group=QGroupBox("Toolbar")
        toolbar_layout=QVBoxLayout(toolbar_group)
        toolbar_text=QLabel("Add, remove and reorder toolbar buttons. Changes are saved persistently in config.json.")
        toolbar_text.setObjectName("mutedLabel")
        toolbar_text.setWordWrap(True)
        toolbar_layout.addWidget(toolbar_text)
        toolbar_button=QPushButton("Customize Toolbar...")
        toolbar_button.clicked.connect(self.customize_toolbar_requested.emit)
        toolbar_row=QHBoxLayout()
        toolbar_row.addWidget(toolbar_button)
        toolbar_row.addStretch(1)
        toolbar_layout.addLayout(toolbar_row)
        layout.addWidget(toolbar_group)
        window_group=QGroupBox("Window Geometry")
        window_layout=QVBoxLayout(window_group)
        window_text=QLabel("The window remembers its size, position and maximized state. Center moves it to the active screen at its current size (Ctrl+Alt+C). Reset restores a clean default centered layout (Ctrl+Shift+R).")
        window_text.setObjectName("mutedLabel")
        window_text.setWordWrap(True)
        window_layout.addWidget(window_text)
        window_buttons=QHBoxLayout()
        center_button=QPushButton("Center Window now")
        center_button.clicked.connect(self.center_window_requested.emit)
        reset_button=QPushButton("Reset Window Geometry now")
        reset_button.clicked.connect(self.reset_geometry_requested.emit)
        window_buttons.addWidget(center_button)
        window_buttons.addWidget(reset_button)
        window_buttons.addStretch(1)
        window_layout.addLayout(window_buttons)
        layout.addWidget(window_group)
        layout.addStretch(1)
        return page

    def _build_editor_tab(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        form=QFormLayout()
        form.setSpacing(9)
        self.auto_indent_check=QCheckBox("Auto-indent new lines using the current line indentation")
        self.line_numbers_check=QCheckBox("Show line numbers")
        self.word_wrap_check=QCheckBox("Wrap long lines")
        self.insert_spaces_check=QCheckBox("Insert spaces when Tab is pressed (instead of a tab character)")
        self.insert_spaces_check.setToolTip("By default Tab inserts spaces to the next 4-space stop")
        self.tab_width_spin=QSpinBox()
        self.tab_width_spin.setRange(2, 8)
        self.tab_width_spin.setSuffix(" spaces")
        self.tab_width_spin.setToolTip("Tab width, 4 spaces by default")
        self.show_find_bar_check=QCheckBox("Always show the Find & Replace bar above the editor")
        self.show_find_bar_check.setToolTip("The bar stays docked above the text editor and supports match case, regex, previous/next, replace and replace all")
        self.show_status_bar_check=QCheckBox("Show status bar")
        self.show_toolbar_check=QCheckBox("Show toolbar")
        self.show_ai_pane_check=QCheckBox("Show AI assistant pane")
        self.restore_open_files_check=QCheckBox("Reopen the files that were open when Edit-Editor last closed")
        self.restore_open_files_check.setToolTip("Automatically load previously open files on start up")
        for widget in (self.auto_indent_check, self.line_numbers_check, self.word_wrap_check, self.insert_spaces_check):
            layout.addWidget(widget)
        form.addRow("Tab Width", self.tab_width_spin)
        layout.addLayout(form)
        for widget in (self.show_find_bar_check, self.show_status_bar_check, self.show_toolbar_check, self.show_ai_pane_check, self.restore_open_files_check):
            layout.addWidget(widget)
        note=QLabel("Tab inserts 4 spaces by default. With a multi-line selection Tab indents the selected lines and Shift+Tab unindents. Zoom with Ctrl+= / Ctrl+- / Ctrl+0 or Ctrl+mouse wheel.")
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _build_appearance_tab(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        form=QFormLayout()
        form.setSpacing(9)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.theme_combo=QComboBox()
        self.theme_combo.addItem("Dark Cobalt Blue (default)", "dark")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.setToolTip("Toggle between the default Dark Cobalt Blue theme and the Light theme")
        form.addRow("Theme", self.theme_combo)
        self.system_font_check=QCheckBox("Use system default monospace font")
        self.system_font_check.toggled.connect(lambda checked: self.font_combo.setEnabled(not checked))
        self.font_combo=QFontComboBox()
        form.addRow("Editor Font", self.font_combo)
        form.addRow("", self.system_font_check)
        self.base_font_size_spin=QSpinBox()
        self.base_font_size_spin.setRange(6, 40)
        self.base_font_size_spin.setSuffix(" pt")
        self.base_font_size_spin.setToolTip("Default editor font size. Ctrl+0 resets zoom to this size.")
        form.addRow("Default Font Size", self.base_font_size_spin)
        layout.addLayout(form)
        note=QLabel("The Dark Cobalt Blue theme uses deep navy/cobalt panels, slate toolbars, crisp light text and glowing cobalt/cyan accents for active tabs and focus states.")
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _build_spell_tab(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        self.spell_enabled_check=QCheckBox("Enable real-time spell checking (red squiggly underlines and right-click suggestions)")
        layout.addWidget(self.spell_enabled_check)
        form=QFormLayout()
        form.setSpacing(9)
        self.spell_language_combo=QComboBox()
        for language in SUPPORTED_LANGUAGES:
            self.spell_language_combo.addItem(language, language)
        form.addRow("Dictionary Language", self.spell_language_combo)
        layout.addLayout(form)
        words_label=QLabel("Custom dictionary words (one per line). Right-click a misspelled word in the editor to add a word or pick a suggestion:")
        words_label.setWordWrap(True)
        words_label.setObjectName("mutedLabel")
        layout.addWidget(words_label)
        self.custom_words_input=QPlainTextEdit()
        self.custom_words_input.setPlaceholderText("Edit-Editor\nOpenCode\nPyQt6")
        self.custom_words_input.setMinimumHeight(150)
        layout.addWidget(self.custom_words_input)
        note=QLabel("Spell checking uses pyspellchecker so it works without OS C-library dependencies on Linux, macOS and Windows. Toggle it quickly from the toolbar or View menu.")
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _open_standalone_ai_settings(self):
        dialog=AISettingsDialog(self.config, self)
        result=dialog.exec()
        if dialog.open_preferences:
            self.tabs.setCurrentIndex(0)
            return
        if result==QDialog.DialogCode.Accepted:
            self.ai_tab.load_from_config()
            self.standalone_ai_saved.emit()

    def load_from_config(self):
        editor=self.config.data.get("editor", {})
        self.auto_indent_check.setChecked(bool(editor.get("auto_indent", True)))
        self.line_numbers_check.setChecked(bool(editor.get("line_numbers", True)))
        self.word_wrap_check.setChecked(bool(editor.get("word_wrap", False)))
        self.insert_spaces_check.setChecked(bool(editor.get("insert_spaces", True)))
        self.tab_width_spin.setValue(int(editor.get("tab_width", 4) or 4))
        self.show_find_bar_check.setChecked(bool(editor.get("show_find_bar", True)))
        self.show_status_bar_check.setChecked(bool(editor.get("show_status_bar", True)))
        self.show_toolbar_check.setChecked(bool(editor.get("show_toolbar", True)))
        self.show_ai_pane_check.setChecked(bool(editor.get("show_ai_pane", True)))
        self.restore_open_files_check.setChecked(bool(self.config.data.get("recent", {}).get("restore_on_start", True)))
        theme_index=self.theme_combo.findData(self.config.data.get("theme", "dark"))
        self.theme_combo.setCurrentIndex(theme_index if theme_index>=0 else 0)
        family=editor.get("font_family") or ""
        self.system_font_check.setChecked(not bool(family))
        self.font_combo.setEnabled(bool(family))
        try:
            if family:
                self.font_combo.setCurrentFont(QFont(family))
            else:
                self.font_combo.setCurrentFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        except Exception:
            pass
        self.base_font_size_spin.setValue(int(editor.get("base_font_size", 11) or 11))
        spell=self.config.data.get("spellcheck", {})
        self.spell_enabled_check.setChecked(bool(spell.get("enabled", True)))
        language_index=self.spell_language_combo.findData(spell.get("language", "en"))
        self.spell_language_combo.setCurrentIndex(language_index if language_index>=0 else 0)
        self.custom_words_input.setPlainText("\n".join(spell.get("custom_words", []) or []))
        self.ai_tab.load_from_config()
        self.tts_tab.load_from_config()
        self.audio_tab.load_from_config()

    def apply_all(self):
        editor=self.config.data.setdefault("editor", {})
        editor["auto_indent"]=bool(self.auto_indent_check.isChecked())
        editor["line_numbers"]=bool(self.line_numbers_check.isChecked())
        editor["word_wrap"]=bool(self.word_wrap_check.isChecked())
        editor["insert_spaces"]=bool(self.insert_spaces_check.isChecked())
        editor["tab_width"]=int(self.tab_width_spin.value())
        editor["show_find_bar"]=bool(self.show_find_bar_check.isChecked())
        editor["show_status_bar"]=bool(self.show_status_bar_check.isChecked())
        editor["show_toolbar"]=bool(self.show_toolbar_check.isChecked())
        editor["show_ai_pane"]=bool(self.show_ai_pane_check.isChecked())
        self.config.data.setdefault("recent", {})["restore_on_start"]=bool(self.restore_open_files_check.isChecked())
        self.config.data["theme"]=self.theme_combo.currentData() or "dark"
        editor["font_family"]="" if self.system_font_check.isChecked() else self.font_combo.currentFont().family()
        base_size=int(self.base_font_size_spin.value())
        editor["base_font_size"]=base_size
        editor["font_size"]=base_size
        spell=self.config.data.setdefault("spellcheck", {})
        spell["enabled"]=bool(self.spell_enabled_check.isChecked())
        spell["language"]=self.spell_language_combo.currentData() or "en"
        spell["custom_words"]=[line.strip() for line in self.custom_words_input.toPlainText().splitlines() if line.strip()]
        self.ai_tab.apply_to_config()
        self.tts_tab.apply_to_config()
        self.audio_tab.apply_to_config()
        self.config.save()

    def _apply_clicked(self):
        self.apply_all()
        self.applied.emit()

    def _ok_clicked(self):
        self.apply_all()
        self.applied.emit()
        self.accept()
