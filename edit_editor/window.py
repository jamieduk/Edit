import os
from pathlib import Path

from PyQt6.QtCore import QEvent, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QColor, QCursor, QKeySequence, QPainter
from PyQt6.QtWidgets import (
    QApplication, QDialog, QDockWidget, QFileDialog, QHBoxLayout, QLabel,
    QMainWindow, QMenu, QMessageBox, QStackedWidget, QStatusBar, QTabBar,
    QToolBar, QToolButton, QVBoxLayout, QWidget, QWidgetAction
)

from .ai_client import start_worker
from .ai_pane import AIPane
from .ai_settings import AISettingsDialog
from .config import PROJECT_ROOT
from .editor import CodeEditor
from .findbar import FindBar
from .icons import icon
from .preferences import PreferencesDialog
from . import recent as recent_files
from .spellcheck import SpellService
from .syntax import LANGUAGES, detect_language
from .theme import build_stylesheet, get_palette
from .toolbar_custom import TOOLBAR_ACTION_MAP, CustomizeToolbarDialog
from .tts import TTSWorker
from .voice import (
    AUDIO_EXTENSIONS, AUDIO_FILTER, AudioRecorder, TranscribeWorker,
    TranscriptDialog
)


class RecentFileRow(QWidget):
    """One row of the Recent Files menu: [x] + filename + folder."""

    clicked=pyqtSignal()

    def __init__(self, parent=None, palette=None):
        super().__init__(parent)
        self._palette=palette or {}
        self._hover=False
        self.setObjectName("recentEntry")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event):
        self._hover=True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover=False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color=QColor(self._palette.get("tab_active" if self._hover else "menu_bg", "#0d1e34"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 4, 4)
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self, config, files=None, parent=None):
        super().__init__(parent)
        self.config=config
        self._palette=get_palette(config.data.get("theme", "dark"))
        self.editors=[]
        self._untitled_counter=0
        self._icon_actions=[]
        self._geometry_ready=False
        self._start_maximized=False
        self._closing=False
        self._spell_service=None
        self._spell_signature=None
        self._tts_worker=None
        self._tts_generation=0
        self._tts_preview=False
        self._transcribe_worker=None
        self._transcribe_path=None
        self._transcribe_remove_after=False
        self._audio_busy=False
        self.recorder=None
        self.setWindowTitle("Edit-Editor")
        self.setAcceptDrops(True)
        self._build_spell_service()
        self._build_ui()
        self._create_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()
        self._build_ai_dock()
        self._connect_misc()
        self._restore_geometry()
        self._open_startup_files(files)
        self.apply_all_settings()

    def _build_spell_service(self):
        spell=self.config.data.get("spellcheck", {})
        language=spell.get("language", "en") or "en"
        custom=tuple(spell.get("custom_words", []) or [])
        signature=(language, custom)
        if self._spell_service is not None and signature==self._spell_signature:
            return self._spell_service
        self._spell_service=SpellService(language=language, custom_words=list(custom))
        self._spell_signature=signature
        return self._spell_service

    def _build_ui(self):
        central=QWidget(self)
        layout=QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        tab_container=QWidget(central)
        tab_layout=QHBoxLayout(tab_container)
        tab_layout.setContentsMargins(6, 4, 6, 0)
        tab_layout.setSpacing(0)
        self.tab_bar=QTabBar(tab_container)
        self.tab_bar.setObjectName("editorTabBar")
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setMovable(True)
        self.tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tab_bar.setUsesScrollButtons(True)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setMinimumHeight(33)
        tab_layout.addWidget(self.tab_bar, 1)
        layout.addWidget(tab_container)
        self.find_bar=FindBar(central)
        self.find_bar.hide()
        self.find_bar.hide_requested.connect(lambda: self._set_find_bar_visible(False, save=True))
        self.find_bar.status_message.connect(self.set_status)
        layout.addWidget(self.find_bar)
        self.stack=QStackedWidget(central)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self._geometry_timer=QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.setInterval(450)
        self._geometry_timer.timeout.connect(self._save_geometry)
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_bar.tabCloseRequested.connect(self.close_tab)
        self.tab_bar.tabMoved.connect(self._on_tab_moved)

    def _make_action(self, text, icon_name=None, shortcuts=None, checkable=False, tooltip=None, slot=None, color_role="text"):
        action=QAction(text, self)
        if checkable:
            action.setCheckable(True)
        if shortcuts:
            if isinstance(shortcuts, (list, tuple)):
                sequences=[]
                for item in shortcuts:
                    if isinstance(item, QKeySequence.StandardKey):
                        sequences.append(QKeySequence(item))
                    else:
                        sequences.append(QKeySequence(item))
                action.setShortcuts(sequences)
            else:
                if isinstance(shortcuts, QKeySequence.StandardKey):
                    action.setShortcut(QKeySequence(shortcuts))
                else:
                    action.setShortcut(QKeySequence(shortcuts))
        if tooltip:
            action.setToolTip(tooltip)
            action.setStatusTip(tooltip)
        if slot is not None:
            if checkable:
                action.toggled.connect(slot)
            else:
                action.triggered.connect(lambda checked=False, fn=slot: fn())
        if icon_name:
            self._icon_actions.append((action, icon_name, color_role))
        return action

    def _create_actions(self):
        self.action_new=self._make_action("New", "new", "Ctrl+N", tooltip="Create a new document (Ctrl+N)", slot=self.new_document)
        self.action_open=self._make_action("Open...", "open", "Ctrl+O", tooltip="Open file(s) (Ctrl+O)", slot=self.open_dialog)
        self.action_save=self._make_action("Save", "save", "Ctrl+S", tooltip="Save current document (Ctrl+S)", slot=self.save_current)
        self.action_save_as=self._make_action("Save As...", "save_as", "Ctrl+Shift+S", tooltip="Save current document as a new file (Ctrl+Shift+S)", slot=self.save_current_as)
        self.action_clear_recent=self._make_action("Clear Recent Files", "clear", tooltip="Remove every entry from the Recent Files list", slot=self.clear_recent_files)
        self.action_close_tab=self._make_action("Close Tab", None, "Ctrl+W", tooltip="Close the current tab (Ctrl+W)", slot=lambda: self.close_tab(self.tab_bar.currentIndex()))
        self.action_quit=self._make_action("Quit", None, "Ctrl+Q", tooltip="Quit Edit-Editor (Ctrl+Q)", slot=self.close)
        self.action_undo=self._make_action("Undo", None, QKeySequence.StandardKey.Undo, tooltip="Undo (Ctrl+Z)", slot=self._edit_undo)
        self.action_redo=self._make_action("Redo", None, [QKeySequence.StandardKey.Redo, "Ctrl+Y", "Ctrl+Shift+Z"], tooltip="Redo (Ctrl+Y / Ctrl+Shift+Z)", slot=self._edit_redo)
        self.action_cut=self._make_action("Cut", None, QKeySequence.StandardKey.Cut, tooltip="Cut selection", slot=self._edit_cut)
        self.action_copy=self._make_action("Copy", None, QKeySequence.StandardKey.Copy, tooltip="Copy selection", slot=self._edit_copy)
        self.action_paste=self._make_action("Paste", None, QKeySequence.StandardKey.Paste, tooltip="Paste clipboard", slot=self._edit_paste)
        self.action_select_all=self._make_action("Select All", None, QKeySequence.StandardKey.SelectAll, tooltip="Select all text (Ctrl+A)", slot=self._edit_select_all)
        self.action_find=self._make_action("Find / Replace...", "find", "Ctrl+F", tooltip="Show Find & Replace bar and focus the find field (Ctrl+F)", slot=self.show_find_dialog)
        self.action_ai=self._make_action("Ask AI (Selection or Document)", "ai", "Alt+I", tooltip="Read selected text (or the whole document if nothing is selected) and send it to AI (Alt+I)", slot=self.trigger_ai_context, color_role="cyan")
        self.action_preferences=self._make_action("Preferences...", "preferences", "Ctrl+,", tooltip="Open Preferences (Ctrl+,)", slot=lambda: self.open_preferences(0))
        self.action_redo.setMenuRole(QAction.MenuRole.NoRole)
        self.action_preferences.setMenuRole(QAction.MenuRole.PreferencesRole)
        self.action_quit.setMenuRole(QAction.MenuRole.QuitRole)
        self.action_show_find=self._make_action("Find & Replace Bar", "find", checkable=True, tooltip="Show or hide the always-available Find & Replace bar above the editor", slot=self._on_show_find_toggled)
        self.action_line_numbers=self._make_action("Line Numbers", checkable=True, tooltip="Show or hide line numbers", slot=self._on_line_numbers_toggled)
        self.action_word_wrap=self._make_action("Word Wrap", checkable=True, tooltip="Wrap long lines", slot=self._on_word_wrap_toggled)
        self.action_show_toolbar=self._make_action("Show Toolbar", checkable=True, tooltip="Show or hide the toolbar", slot=self._on_show_toolbar_toggled)
        self.action_show_status_bar=self._make_action("Show Status Bar", checkable=True, tooltip="Show or hide the status bar", slot=self._on_show_status_bar_toggled)
        self.action_show_ai=self._make_action("AI Assistant Pane", checkable=True, tooltip="Show or hide the collapsible AI assistant pane", slot=self._on_show_ai_toggled)
        self.action_zoom_in=self._make_action("Zoom In", None, ["Ctrl++", "Ctrl+="], tooltip="Make editor text larger (Ctrl+= or Ctrl+plus)", slot=lambda: self.zoom_editor(1))
        self.action_zoom_out=self._make_action("Zoom Out", None, "Ctrl+-", tooltip="Make editor text smaller (Ctrl+-)", slot=lambda: self.zoom_editor(-1))
        self.action_zoom_reset=self._make_action("Reset Zoom", None, "Ctrl+0", tooltip="Reset editor text size to the default (Ctrl+0)", slot=self.reset_zoom)
        self.action_center_window=self._make_action("Center Window", "center", "Ctrl+Alt+C", tooltip="Center the window on the active screen at its current size (Ctrl+Alt+C)", slot=self.center_window)
        self.action_reset_geometry=self._make_action("Reset Window Geometry", "reset_geometry", "Ctrl+Shift+R", tooltip="Reset window size and position to a clean centered default (Ctrl+Shift+R)", slot=self.reset_window_geometry)
        self.action_fullscreen=self._make_action("Full Screen", None, "F11", checkable=True, tooltip="Toggle full screen (F11)", slot=self._on_fullscreen_toggled)
        self.action_customize_toolbar=self._make_action("Customize Toolbar...", "toolbar", tooltip="Add, remove and reorder toolbar buttons", slot=lambda: self.open_customize_toolbar())
        self.action_tts_play=self._make_action("Read Aloud", "read_aloud", tooltip="Read selected text (or the whole document if nothing is selected) aloud", slot=self.start_tts, color_role="cyan")
        self.action_tts_pause=self._make_action("Pause TTS", "tts_pause", tooltip="Pause or resume Read Aloud", slot=self.pause_tts)
        self.action_tts_stop=self._make_action("Stop TTS", "tts_stop", tooltip="Stop Read Aloud", slot=self.stop_tts)
        self.action_tts_pause.setEnabled(False)
        self.action_tts_stop.setEnabled(False)
        self.action_voice=self._make_action("Voice Input", "voice", checkable=True, tooltip="Record audio from the microphone and transcribe it to text or AI", slot=self._on_voice_action_toggled, color_role="cyan")
        self.action_upload_audio=self._make_action("Upload Audio...", "upload_audio", tooltip="Upload an audio file (.wav, .mp3, .m4a, .ogg, .flac) to transcribe", slot=self.upload_audio)
        self.action_spellcheck=self._make_action("Spell Check", "spellcheck", "F7", checkable=True, tooltip="Toggle real-time spell checking (F7)", slot=self._on_spellcheck_toggled)
        self.action_agent_mode=self._make_action("Agent Mode", "agent", checkable=True, tooltip="Agent Mode (default OFF): allow the AI to use tools with confirmation, sandboxing and a read-only workspace boundary", slot=self._on_agent_mode_toggled, color_role="cyan")
        self.action_redact_secrets=self._make_action("Redact Secrets Before Sending Context", checkable=True, tooltip="Sanitize API keys, passwords and tokens before sending document text to the AI API", slot=self._on_redact_toggled)
        self.action_ai_settings=self._make_action("AI Settings...", "ai_settings", tooltip="Open AI Settings (OpenCode Go API, model, agent mode, sandbox, tools and security)", slot=self.open_ai_settings)
        self.action_ai_settings.setMenuRole(QAction.MenuRole.NoRole)
        self.mode_group=QActionGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_actions={}
        for label, mode in (("Chat / Ask", "chat"), ("Planning", "planning"), ("Build / Test", "build")):
            action=QAction(label, self)
            action.setCheckable(True)
            action.setData(mode)
            action.triggered.connect(lambda checked=False, m=mode: self.set_ai_mode(m))
            self.mode_group.addAction(action)
            self.mode_actions[mode]=action
        self.language_group=QActionGroup(self)
        self.language_group.setExclusive(True)
        self.language_actions={}
        for language in LANGUAGES:
            action=QAction(language, self)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, lang=language: self.set_editor_language(lang))
            self.language_group.addAction(action)
            self.language_actions[language]=action

    def _build_menus(self):
        menubar=self.menuBar()
        file_menu=menubar.addMenu("&File")
        file_menu.addAction(self.action_new)
        file_menu.addAction(self.action_open)
        self.recent_menu=QMenu("Recent Files", self)
        self.recent_menu.setToolTipsVisible(True)
        self.recent_menu.setMouseTracking(True)
        self.recent_menu.aboutToShow.connect(self._populate_recent_menu)
        self.recent_menu.addAction(self.action_clear_recent)
        file_menu.addMenu(self.recent_menu)
        file_menu.addSeparator()
        file_menu.addAction(self.action_save)
        file_menu.addAction(self.action_save_as)
        file_menu.addSeparator()
        file_menu.addAction(self.action_close_tab)
        file_menu.addSeparator()
        file_menu.addAction(self.action_quit)
        edit_menu=menubar.addMenu("&Edit")
        edit_menu.addAction(self.action_undo)
        edit_menu.addAction(self.action_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.action_cut)
        edit_menu.addAction(self.action_copy)
        edit_menu.addAction(self.action_paste)
        edit_menu.addAction(self.action_select_all)
        edit_menu.addSeparator()
        edit_menu.addAction(self.action_find)
        edit_menu.addAction(self.action_ai)
        edit_menu.addSeparator()
        edit_menu.addAction(self.action_preferences)
        view_menu=menubar.addMenu("&View")
        view_menu.addAction(self.action_show_find)
        self.language_menu_view=QMenu("Language", self)
        for language in LANGUAGES:
            self.language_menu_view.addAction(self.language_actions[language])
        view_menu.addMenu(self.language_menu_view)
        view_menu.addSeparator()
        view_menu.addAction(self.action_line_numbers)
        view_menu.addAction(self.action_word_wrap)
        view_menu.addSeparator()
        view_menu.addAction(self.action_show_toolbar)
        view_menu.addAction(self.action_show_status_bar)
        view_menu.addAction(self.action_show_ai)
        view_menu.addSeparator()
        view_menu.addAction(self.action_zoom_in)
        view_menu.addAction(self.action_zoom_out)
        view_menu.addAction(self.action_zoom_reset)
        view_menu.addSeparator()
        view_menu.addAction(self.action_center_window)
        view_menu.addAction(self.action_reset_geometry)
        view_menu.addAction(self.action_fullscreen)
        view_menu.addSeparator()
        view_menu.addAction(self.action_customize_toolbar)
        tools_menu=menubar.addMenu("&Tools")
        tools_menu.addAction(self.action_spellcheck)
        tools_menu.addSeparator()
        tts_menu=tools_menu.addMenu("Text to Speech")
        tts_menu.addAction(self.action_tts_play)
        tts_menu.addAction(self.action_tts_pause)
        tts_menu.addAction(self.action_tts_stop)
        tts_menu.addSeparator()
        tts_settings_action=tts_menu.addAction("TTS Settings...")
        tts_settings_action.triggered.connect(lambda checked=False: self.open_preferences(5))
        voice_menu=tools_menu.addMenu("Voice & Audio")
        voice_menu.addAction(self.action_voice)
        voice_menu.addAction(self.action_upload_audio)
        voice_menu.addSeparator()
        audio_settings_action=voice_menu.addAction("Voice & Audio Settings...")
        audio_settings_action.triggered.connect(lambda checked=False: self.open_preferences(6))
        tools_menu.addSeparator()
        run_tests_action=tools_menu.addAction("Run Tests in Sandbox...")
        run_tests_action.setToolTip("Open the AI pane and run the configured test command in the sandbox")
        run_tests_action.triggered.connect(lambda checked=False: self.run_tests_from_menu())
        ai_menu=menubar.addMenu("AI &Settings")
        ai_menu.addAction(self.action_ai_settings)
        ai_tab_action=ai_menu.addAction("Open AI Settings Tab in Preferences")
        ai_tab_action.triggered.connect(lambda checked=False: self.open_preferences(4))
        ai_menu.addSeparator()
        ai_menu.addAction(self.action_agent_mode)
        ai_menu.addAction(self.action_redact_secrets)
        ai_menu.addSeparator()
        mode_menu=ai_menu.addMenu("Operating Mode")
        for mode in ("chat", "planning", "build"):
            mode_menu.addAction(self.mode_actions[mode])
        ai_menu.addSeparator()
        ai_menu.addAction(self.action_ai)
        ai_menu.addAction(self.action_preferences)
        help_menu=menubar.addMenu("&Help")
        about_action=help_menu.addAction("About Edit-Editor")
        about_action.triggered.connect(self.show_about)
        self.language_menu_status=QMenu(self)
        for language in LANGUAGES:
            self.language_menu_status.addAction(self.language_actions[language])

    def _build_toolbar(self):
        self.toolbar=QToolBar("Main Toolbar", self)
        self.toolbar.setObjectName("mainToolBar")
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.setIconSize(QSize(21, 21))
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)
        self.toolbar_action_map={
            "new": self.action_new,
            "open": self.action_open,
            "save": self.action_save,
            "save_as": self.action_save_as,
            "find": self.action_find,
            "ai": self.action_ai,
            "agent": self.action_agent_mode,
            "read_aloud": self.action_tts_play,
            "tts_pause": self.action_tts_pause,
            "tts_stop": self.action_tts_stop,
            "voice": self.action_voice,
            "upload_audio": self.action_upload_audio,
            "spellcheck": self.action_spellcheck,
            "center": self.action_center_window,
            "reset_geometry": self.action_reset_geometry,
            "ai_settings": self.action_ai_settings,
            "preferences": self.action_preferences
        }
        self._rebuild_toolbar()

    def _rebuild_toolbar(self):
        if not hasattr(self, "toolbar"):
            return
        self.toolbar.clear()
        for item_id in self.config.data.get("toolbar", {}).get("items", []) or []:
            action=self.toolbar_action_map.get(item_id)
            if action is not None:
                self.toolbar.addAction(action)

    def _build_statusbar(self):
        status_bar=QStatusBar(self)
        self.setStatusBar(status_bar)
        self.status_label=QLabel("Ready")
        self.status_label.setObjectName("statusLabel")
        status_bar.addWidget(self.status_label, 1)
        self.language_button=QToolButton(self)
        self.language_button.setText("Plain Text")
        self.language_button.setToolTip("Syntax highlighting language — click to choose")
        self.language_button.setMenu(self.language_menu_status)
        self.language_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        status_bar.addPermanentWidget(self.language_button)
        self.cursor_label=QLabel("Ln 1, Col 1")
        self.cursor_label.setToolTip("Line and column position")
        status_bar.addPermanentWidget(self.cursor_label)
        self.zoom_label=QLabel("Zoom 100%")
        self.zoom_label.setToolTip("Ctrl+= / Ctrl++ zoom in, Ctrl+- zoom out, Ctrl+0 reset, Ctrl+wheel zoom")
        status_bar.addPermanentWidget(self.zoom_label)
        self.recording_label=QLabel("")
        self.recording_label.hide()
        status_bar.addPermanentWidget(self.recording_label)
        self.spell_label=QLabel("Spell: ON")
        status_bar.addPermanentWidget(self.spell_label)

    def _build_ai_dock(self):
        self.ai_pane=AIPane(self.config, self.current_editor, self)
        self.ai_pane.insert_at_cursor_requested.connect(self.ai_insert_at_cursor)
        self.ai_pane.replace_selection_requested.connect(self.ai_replace_selection)
        self.ai_pane.replace_document_requested.connect(self.ai_replace_document)
        self.ai_pane.save_to_new_tab_requested.connect(self.ai_save_to_new_tab)
        self.ai_pane.request_ai_settings.connect(self.open_ai_settings)
        self.ai_pane.agent_mode_changed.connect(self._on_pane_agent_mode_changed)
        self.ai_pane.mode_changed.connect(self._on_pane_mode_changed)
        self.ai_pane.status_message.connect(self.set_status)
        self.ai_dock=QDockWidget("AI Assistant", self)
        self.ai_dock.setObjectName("aiDock")
        self.ai_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.ai_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable | QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.ai_pane.setMinimumWidth(360)
        self.ai_dock.setMinimumWidth(370)
        self.ai_dock.setWidget(self.ai_pane)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.ai_dock)
        self.ai_dock.visibilityChanged.connect(self._on_dock_visibility_changed)

    def _connect_misc(self):
        audio=self.config.data.get("audio", {})
        self.recorder=AudioRecorder(int(audio.get("sample_rate", 16000) or 16000), self)
        self.recorder.elapsed.connect(self._on_recording_elapsed)
        self.recorder.error.connect(self._on_recorder_error)

    def _restore_geometry(self):
        win=self.config.data.get("window", {}) or {}
        default_rect=self._default_geometry_rect()
        try:
            width=max(400, int(win.get("width") or default_rect.width()))
            height=max(300, int(win.get("height") or default_rect.height()))
        except Exception:
            width=default_rect.width()
            height=default_rect.height()
        x=win.get("x")
        y=win.get("y")
        self._start_maximized=bool(win.get("maximized", False))
        if x is not None and y is not None:
            try:
                saved=QRect(int(x), int(y), width, height)
                screens=QApplication.screens()
                visible=False
                best_screen=None
                best_area=0
                for screen in screens:
                    area=screen.availableGeometry()
                    inter=saved.intersected(area)
                    intersection_area=inter.width()*inter.height()
                    if inter.width()>=80 and inter.height()>=40:
                        visible=True
                    if intersection_area>best_area:
                        best_area=intersection_area
                        best_screen=screen
                if visible and best_screen is not None:
                    avail=best_screen.availableGeometry()
                    clamped=QRect(saved.x(), saved.y(), min(saved.width(), avail.width()), min(saved.height(), avail.height()))
                    self.setGeometry(clamped)
                    return
            except Exception:
                pass
        self.setGeometry(default_rect)
        self._start_maximized=False

    def _default_geometry_rect(self):
        screen=QApplication.primaryScreen()
        if screen is None:
            return QRect(100, 100, 1180, 780)
        avail=screen.availableGeometry()
        width=max(520, min(1180, int(avail.width()*0.82)))
        height=max(420, min(780, int(avail.height()*0.82)))
        width=min(width, avail.width())
        height=min(height, avail.height())
        x=avail.x()+(avail.width()-width)//2
        y=avail.y()+(avail.height()-height)//2
        return QRect(x, y, width, height)

    def show_window(self):
        if self._start_maximized:
            self.showMaximized()
        else:
            self.show()
        self._geometry_ready=True

    def _schedule_geometry_save(self):
        if self._geometry_ready and not self._closing:
            self._geometry_timer.start()

    def _save_geometry(self):
        normal=self.normalGeometry() if (self.isMaximized() or self.isFullScreen()) else self.geometry()
        if normal.width()<200 or normal.height()<150:
            return
        win=self.config.data.setdefault("window", {})
        win.update({
            "x": int(normal.x()),
            "y": int(normal.y()),
            "width": int(normal.width()),
            "height": int(normal.height()),
            "maximized": bool(self.isMaximized())
        })
        self.config.save()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._schedule_geometry_save()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_geometry_save()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.WindowStateChange:
            self._schedule_geometry_save()
            if hasattr(self, "action_fullscreen") and not self.isFullScreen():
                self.action_fullscreen.blockSignals(True)
                self.action_fullscreen.setChecked(False)
                self.action_fullscreen.blockSignals(False)

    def center_window(self):
        screen=QApplication.screenAt(self.frameGeometry().center()) or QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is None:
            return
        avail=screen.availableGeometry()
        if self.isMaximized() or self.isFullScreen():
            size=self.normalGeometry().size()
            self.showNormal()
        else:
            size=self.size()
        width=min(size.width(), avail.width())
        height=min(size.height(), avail.height())
        if width!=self.width() or height!=self.height():
            self.resize(width, height)
        x=avail.x()+max(0, (avail.width()-self.width())//2)
        y=avail.y()+max(0, (avail.height()-self.height())//2)
        self.move(x, y)
        self.raise_()
        self.activateWindow()
        self.set_status("Window centered on active screen")
        self._save_geometry()

    def reset_window_geometry(self):
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        self.setGeometry(self._default_geometry_rect())
        self.set_status("Window geometry reset to centered default")
        self._save_geometry()

    def _apply_theme(self):
        theme=self.config.data.get("theme", "dark")
        self._palette=get_palette(theme)
        app=QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme))
        self._apply_icons()
        for editor in self.editors:
            editor.apply_palette(self._palette)
        if hasattr(self, "ai_pane"):
            self.ai_pane.apply_palette(self._palette)
        if hasattr(self, "recording_label"):
            self.recording_label.setStyleSheet("color: %s; font-weight: bold;" % self._palette.get("danger", "#ff5c7a"))
        if hasattr(self, "action_voice") and (self.recorder is None or not self.recorder.is_recording()):
            self.action_voice.setIcon(icon("voice", self._palette.get("cyan", "#22d3ee"), self._palette.get("bg_panel", "#0f2138")))

    def _apply_icons(self):
        for action, icon_name, color_role in self._icon_actions:
            key="cyan" if color_role=="cyan" else "text"
            color=self._palette.get(key, "#dbeafe")
            action.setIcon(icon(icon_name, color, self._palette.get("bg_panel", "#0f2138")))

    def apply_all_settings(self):
        self._apply_theme()
        self._build_spell_service()
        for editor in self.editors:
            editor.spell_service=self._spell_service
            editor.apply_palette(self._palette)
            editor.apply_settings()
        self._apply_view_states()
        self._sync_spell_ui()
        if hasattr(self, "ai_pane"):
            self.ai_pane.apply_palette(self._palette)
            self.ai_pane.reload_settings()
        self._sync_ai_menu()
        self._update_zoom_status()
        self._update_cursor_status()

    def _apply_view_states(self):
        editor_cfg=self.config.data.get("editor", {})
        self._set_find_bar_visible(bool(editor_cfg.get("show_find_bar", True)), save=False)
        self._set_toolbar_visible(bool(editor_cfg.get("show_toolbar", True)), save=False)
        self._set_statusbar_visible(bool(editor_cfg.get("show_status_bar", True)), save=False)
        self._set_dock_visible(bool(editor_cfg.get("show_ai_pane", True)), save=False)
        for action, key, default in (
            (self.action_line_numbers, "line_numbers", True),
            (self.action_word_wrap, "word_wrap", False),
            (self.action_show_find, "show_find_bar", True),
            (self.action_show_toolbar, "show_toolbar", True),
            (self.action_show_status_bar, "show_status_bar", True),
            (self.action_show_ai, "show_ai_pane", True)
        ):
            action.blockSignals(True)
            action.setChecked(bool(editor_cfg.get(key, default)))
            action.blockSignals(False)

    def _set_find_bar_visible(self, visible, save=True, attach=True):
        visible=bool(visible)
        self.find_bar.setVisible(visible)
        if hasattr(self, "action_show_find"):
            self.action_show_find.blockSignals(True)
            self.action_show_find.setChecked(visible)
            self.action_show_find.blockSignals(False)
        if attach:
            if visible:
                self.find_bar.attach(self.current_editor())
            else:
                self.find_bar.attach(None)
        if save:
            self.config.data.setdefault("editor", {})["show_find_bar"]=visible
            self.config.save()
        return visible

    def _on_show_find_toggled(self, checked):
        self._set_find_bar_visible(bool(checked), save=True)

    def _set_toolbar_visible(self, visible, save=True):
        visible=bool(visible)
        self.toolbar.setVisible(visible)
        self.action_show_toolbar.blockSignals(True)
        self.action_show_toolbar.setChecked(visible)
        self.action_show_toolbar.blockSignals(False)
        if save:
            self.config.data.setdefault("editor", {})["show_toolbar"]=visible
            self.config.save()

    def _on_show_toolbar_toggled(self, checked):
        self._set_toolbar_visible(bool(checked), save=True)

    def _set_statusbar_visible(self, visible, save=True):
        visible=bool(visible)
        self.statusBar().setVisible(visible)
        self.action_show_status_bar.blockSignals(True)
        self.action_show_status_bar.setChecked(visible)
        self.action_show_status_bar.blockSignals(False)
        if save:
            self.config.data.setdefault("editor", {})["show_status_bar"]=visible
            self.config.save()

    def _on_show_status_bar_toggled(self, checked):
        self._set_statusbar_visible(bool(checked), save=True)

    def _set_dock_visible(self, visible, save=True):
        visible=bool(visible)
        self.ai_dock.setVisible(visible)
        self.action_show_ai.blockSignals(True)
        self.action_show_ai.setChecked(visible)
        self.action_show_ai.blockSignals(False)
        if save:
            self.config.data.setdefault("editor", {})["show_ai_pane"]=visible
            self.config.save()

    def _on_show_ai_toggled(self, checked):
        self._set_dock_visible(bool(checked), save=True)

    def _on_dock_visibility_changed(self, visible):
        if self._closing or not self.isVisible() or self.isMinimized():
            return
        if hasattr(self, "action_show_ai"):
            self.action_show_ai.blockSignals(True)
            self.action_show_ai.setChecked(bool(visible))
            self.action_show_ai.blockSignals(False)
        self.config.data.setdefault("editor", {})["show_ai_pane"]=bool(visible)
        self.config.save()

    def _on_line_numbers_toggled(self, checked):
        self.config.data.setdefault("editor", {})["line_numbers"]=bool(checked)
        self.config.save()
        for editor in self.editors:
            editor.apply_settings()

    def _on_word_wrap_toggled(self, checked):
        self.config.data.setdefault("editor", {})["word_wrap"]=bool(checked)
        self.config.save()
        for editor in self.editors:
            editor.apply_settings()

    def _on_fullscreen_toggled(self, checked):
        if checked:
            self.showFullScreen()
        else:
            self.showNormal()

    def _sync_ai_menu(self):
        ai=self.config.data.get("ai", {})
        if hasattr(self, "action_agent_mode"):
            self.action_agent_mode.blockSignals(True)
            self.action_agent_mode.setChecked(bool(ai.get("agent_mode", False)))
            self.action_agent_mode.blockSignals(False)
        if hasattr(self, "action_redact_secrets"):
            self.action_redact_secrets.blockSignals(True)
            self.action_redact_secrets.setChecked(bool(ai.get("redact_secrets", True)))
            self.action_redact_secrets.blockSignals(False)
        mode=ai.get("mode", "chat")
        for mode_key, action in self.mode_actions.items():
            action.blockSignals(True)
            action.setChecked(mode_key==mode)
            action.blockSignals(False)

    def _sync_spell_ui(self):
        enabled=bool(self.config.data.get("spellcheck", {}).get("enabled", True))
        available=bool(self._spell_service is not None and self._spell_service.available())
        self.action_spellcheck.blockSignals(True)
        self.action_spellcheck.setChecked(enabled)
        self.action_spellcheck.blockSignals(False)
        if not available:
            self.spell_label.setText("Spell: N/A")
            self.spell_label.setToolTip("pyspellchecker is not available")
        elif enabled:
            self.spell_label.setText("Spell: ON")
            self.spell_label.setToolTip("Real-time spell checking is on")
        else:
            self.spell_label.setText("Spell: OFF")
            self.spell_label.setToolTip("Real-time spell checking is off")

    def _on_spellcheck_toggled(self, checked):
        enabled=bool(checked)
        self.config.data.setdefault("spellcheck", {})["enabled"]=enabled
        self.config.save()
        for editor in self.editors:
            editor.set_spellcheck_enabled(enabled)
        self._sync_spell_ui()
        self.set_status("Spell checking %s" % ("enabled" if enabled else "disabled"))

    def _on_redact_toggled(self, checked):
        self.config.data.setdefault("ai", {})["redact_secrets"]=bool(checked)
        self.config.save()
        self.set_status("Secret redaction %s" % ("enabled" if checked else "disabled"))

    def _on_agent_mode_toggled(self, checked):
        enabled=bool(checked)
        self.config.data.setdefault("ai", {})["agent_mode"]=enabled
        self.config.save()
        self.ai_pane.set_agent_mode(enabled, from_user=False)
        if enabled:
            self.open_ai_pane()
        self.set_status("Agent Mode is now %s" % ("ON" if enabled else "OFF"))

    def _on_pane_agent_mode_changed(self, enabled):
        self.action_agent_mode.blockSignals(True)
        self.action_agent_mode.setChecked(bool(enabled))
        self.action_agent_mode.blockSignals(False)
        self.set_status("Agent Mode is now %s" % ("ON" if enabled else "OFF"))

    def _on_pane_mode_changed(self, _mode):
        self._sync_ai_menu()

    def set_ai_mode(self, mode):
        index=self.ai_pane.mode_combo.findData(mode)
        if index>=0:
            self.ai_pane.mode_combo.setCurrentIndex(index)
        self.config.data.setdefault("ai", {})["mode"]=mode
        self.config.save()
        self._sync_ai_menu()
        self.set_status("AI mode set to %s" % mode.capitalize())

    def open_ai_settings(self):
        dialog=AISettingsDialog(self.config, self)
        dialog.settings_imported.connect(self.on_settings_imported)
        result=dialog.exec()
        if dialog.open_preferences:
            self.open_preferences(0)
            return
        if result==QDialog.DialogCode.Accepted:
            self.on_ai_settings_saved()

    def on_ai_settings_saved(self):
        if hasattr(self, "ai_pane"):
            self.ai_pane.reload_settings()
            self.ai_pane.refresh_skills()
        self._sync_ai_menu()
        self.set_status("AI Settings saved")

    def open_preferences(self, tab_index=0):
        dialog=PreferencesDialog(self.config, self)
        if 0<=tab_index<dialog.tabs.count():
            dialog.tabs.setCurrentIndex(tab_index)
        dialog.customize_toolbar_requested.connect(lambda: self.open_customize_toolbar(dialog))
        dialog.center_window_requested.connect(self.center_window)
        dialog.reset_geometry_requested.connect(self.reset_window_geometry)
        dialog.preview_tts_requested.connect(lambda settings: self.start_tts(preview_settings=settings))
        dialog.applied.connect(self.on_preferences_applied)
        dialog.standalone_ai_saved.connect(self.on_ai_settings_saved)
        dialog.skills_changed.connect(self.on_skills_changed)
        dialog.settings_imported.connect(self.on_settings_imported)
        dialog.exec()

    def on_settings_imported(self):
        """Settings or skills were imported: re-apply everything to the window."""
        self.apply_all_settings()
        if hasattr(self, "ai_pane"):
            self.ai_pane.reload_settings()
            self.ai_pane.refresh_skills()
        self._sync_ai_menu()
        self.set_status("Settings imported")

    def on_skills_changed(self):
        """The skill library changed: rebuild the AI pane skill selector."""
        if hasattr(self, "ai_pane"):
            self.ai_pane.refresh_skills()
        self.set_status("Skills updated")

    def on_preferences_applied(self):
        self.apply_all_settings()
        self.set_status("Preferences applied")

    def open_customize_toolbar(self, parent=None):
        dialog=CustomizeToolbarDialog(self.config.data.get("toolbar", {}).get("items", []), parent or self, palette=self._palette)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.config.data.setdefault("toolbar", {})["items"]=dialog.result_items()
            self.config.save()
            self._rebuild_toolbar()
            self.set_status("Toolbar updated")

    # ------------------------------------------------------------------ #
    # Recent Files
    # ------------------------------------------------------------------ #
    def _recent_max_items(self):
        try:
            return max(1, int(self.config.data.get("recent", {}).get("max_items", 15) or 15))
        except Exception:
            return 15

    def _populate_recent_menu(self):
        """Rebuild the Recent Files submenu: [x] Remove icon + filename."""
        menu=self.recent_menu
        menu.clear()
        paths=recent_files.recent_files(self.config)
        if not paths:
            empty=menu.addAction("No recent files")
            empty.setEnabled(False)
        for path in paths:
            entry=self._make_recent_entry(path)
            widget_action=QWidgetAction(menu)
            widget_action.setDefaultWidget(entry)
            menu.addAction(widget_action)
        menu.addSeparator()
        menu.addAction(self.action_clear_recent)
        self.action_clear_recent.setEnabled(bool(paths))

    def _make_recent_entry(self, path):
        """One Recent Files row: a Remove icon before the filename."""
        row=RecentFileRow(self.recent_menu, palette=self._palette)
        layout=QHBoxLayout(row)
        layout.setContentsMargins(6, 2, 8, 2)
        layout.setSpacing(6)
        remove_button=QToolButton(row)
        remove_button.setObjectName("recentRemoveButton")
        remove_button.setAutoRaise(True)
        remove_button.setIconSize(QSize(14, 14))
        remove_button.setIcon(icon("remove", self._palette.get("danger", "#ff5c7a"), self._palette.get("menu_bg", "#0d1e34")))
        remove_button.setToolTip("Remove this file from Recent Files")
        remove_button.setStatusTip("Remove this file from the Recent Files list")
        remove_button.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_button.clicked.connect(lambda checked=False, p=path: self.remove_recent_file(p))
        layout.addWidget(remove_button)
        label=QLabel(Path(path).name, row)
        label.setObjectName("recentFileLabel")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        font=label.font()
        font.setBold(True)
        label.setFont(font)
        layout.addWidget(label, 1)
        folder=QLabel(str(Path(path).parent), row)
        folder.setObjectName("mutedLabel")
        folder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        folder.setStyleSheet("color: %s;" % self._palette.get("text_dim", "#5f7fa3"))
        layout.addWidget(folder)
        row.setToolTip(path)
        row.file_path=path
        row.clicked.connect(lambda p=path: self.open_recent_file(p))
        return row

    def open_recent_file(self, path):
        self.recent_menu.hide()
        if not Path(path).exists():
            QMessageBox.warning(self, "Recent Files", "That file no longer exists:\n%s" % path)
            self.remove_recent_file(path)
            return None
        return self.open_file(path)

    def remove_recent_file(self, path):
        # Close the submenu first: the rows are rebuilt from scratch next time
        # it opens, so the widget that was clicked is not deleted underneath us.
        self._close_recent_menu()
        recent_files.remove_recent_file(self.config, path)
        self.set_status("Removed %s from Recent Files" % Path(path).name)
        return True

    def clear_recent_files(self):
        self._close_recent_menu()
        recent_files.clear_recent_files(self.config)
        self.set_status("Recent Files list cleared")
        return True

    def _close_recent_menu(self):
        try:
            self.recent_menu.hide()
            parent=self.recent_menu.parentWidget()
            if parent is not None and hasattr(parent, "hide"):
                parent.hide()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Previously open files (auto-loaded on start up)
    # ------------------------------------------------------------------ #
    def _remember_open_files(self):
        paths=[]
        for editor in self.editors:
            file_path=getattr(editor, "file_path", None)
            if not file_path:
                continue
            try:
                if Path(file_path).is_file():
                    paths.append(file_path)
            except Exception:
                continue
        recent_files.set_open_files(self.config, paths)
        return paths

    def _restore_open_files_on_start(self, files):
        restored=[]
        if not (files or []):
            if not bool(self.config.data.get("recent", {}).get("restore_on_start", True)):
                return restored
            for path in recent_files.open_files(self.config):
                if not path:
                    continue
                try:
                    if Path(path).is_file():
                        if self.open_file(path, silent=True, remember=False) is not None:
                            restored.append(path)
                except Exception:
                    continue
        return restored

    def set_status(self, message):
        if hasattr(self, "status_label") and self.status_label is not None:
            self.status_label.setText(str(message))

    def show_about(self):
        QMessageBox.about(
            self,
            "About Edit-Editor",
            "<h3>Edit-Editor</h3>"
            "<p>Made by J~Net (c) 2026</p>"
            "<p>A gedit-style cross-platform desktop text editor built with Python and PyQt6.</p>"
            "<p><b>Shortcuts:</b> Alt+I Ask AI &middot; Ctrl+F Find/Replace &middot; Ctrl+= / Ctrl+- / Ctrl+0 Zoom &middot; "
            "Ctrl+Alt+C Center Window &middot; Ctrl+Shift+R Reset Geometry &middot; F7 Spell Check &middot; F11 Full Screen</p>"
            "<p>AI: OpenCode Go-compatible endpoint with Agent Mode (default OFF), sandboxed tools, "
            "planning and build/test modes, secret redaction, TTS and voice transcription.</p>"
        )

    def new_document(self):
        self.new_tab()
        self.set_status("New document")

    def current_editor(self):
        index=self.tab_bar.currentIndex()
        if 0<=index<len(self.editors):
            return self.editors[index]
        return None

    def _on_tab_moved(self, from_index, to_index):
        if 0<=from_index<len(self.editors) and 0<=to_index<len(self.editors):
            editor=self.editors.pop(from_index)
            self.editors.insert(to_index, editor)
        self._on_tab_changed(self.tab_bar.currentIndex())

    def _on_tab_changed(self, index):
        if index<0 or index>=len(self.editors):
            return
        editor=self.editors[index]
        self.stack.setCurrentWidget(editor)
        if self.find_bar.isVisible():
            self.find_bar.attach(editor)
        self._update_language_actions()
        self._update_cursor_status()
        self._update_window_title()
        editor.setFocus()

    def _display_name(self, editor):
        file_path=getattr(editor, "file_path", None)
        if file_path:
            try:
                return Path(file_path).name
            except Exception:
                return str(file_path)
        return getattr(editor, "tab_custom_name", None) or getattr(editor, "untitled_name", "Untitled")

    def _update_tab_title(self, editor):
        try:
            index=self.editors.index(editor)
        except ValueError:
            return
        name=self._display_name(editor)
        modified=editor.document().isModified()
        title=name+("*" if modified else "")
        self.tab_bar.setTabText(index, title)
        file_path=getattr(editor, "file_path", None)
        self.tab_bar.setTabToolTip(index, str(file_path) if file_path else name)
        if editor is self.current_editor():
            self._update_window_title()

    def _update_window_title(self):
        editor=self.current_editor()
        if editor is None:
            self.setWindowTitle("Edit-Editor")
            return
        self.setWindowTitle("%s — Edit-Editor" % self.tab_bar.tabText(self.tab_bar.currentIndex()))

    def _on_editor_modified(self, editor):
        self._update_tab_title(editor)

    def new_tab(self, text="", file_path=None, language=None, custom_name=None, modified=False):
        editor=CodeEditor(self.config, self._spell_service, self)
        editor.file_path=file_path
        editor.tab_custom_name=custom_name
        if file_path is None and custom_name is None:
            self._untitled_counter+=1
            editor.untitled_name="Untitled %d" % self._untitled_counter
        else:
            editor.untitled_name=custom_name or Path(file_path).name
        editor.apply_palette(self._palette)
        lang=language or detect_language(file_path, text)
        editor.set_language(lang)
        editor.setPlainText(text or "")
        editor.document().setModified(bool(modified))
        editor.zoom_step.connect(self.zoom_editor)
        editor.files_dropped.connect(self.handle_dropped_paths)
        editor.word_added.connect(self.on_custom_word_added)
        editor.ai_requested.connect(self.trigger_ai_context)
        editor.read_aloud_requested.connect(lambda: self.start_tts())
        editor.language_changed.connect(self._on_editor_language_changed)
        editor.document().modificationChanged.connect(lambda _modified, ed=editor: self._on_editor_modified(ed))
        editor.cursorPositionChanged.connect(self._update_cursor_status)
        editor.selectionChanged.connect(self._update_cursor_status)
        self.stack.addWidget(editor)
        self.editors.append(editor)
        self.tab_bar.addTab("Untitled")
        index=len(self.editors)-1
        self.tab_bar.setCurrentIndex(index)
        self._update_tab_title(editor)
        if self.find_bar.isVisible():
            self.find_bar.attach(editor)
        self._on_tab_changed(self.tab_bar.currentIndex())
        editor.setFocus()
        return editor

    def close_tab(self, index):
        if index<0 or index>=len(self.editors):
            return
        editor=self.editors[index]
        if not self._maybe_save_editor(editor):
            return
        if self.find_bar.editor is editor:
            self.find_bar.attach(None)
        self.editors.pop(index)
        self.tab_bar.removeTab(index)
        self.stack.removeWidget(editor)
        editor.deleteLater()
        if not self.editors:
            self._remember_open_files()
            self.close()
            return
        self._remember_open_files()
        self._on_tab_changed(self.tab_bar.currentIndex())
        self.set_status("Closed tab")

    def _maybe_save_editor(self, editor, switch=True):
        if not editor.document().isModified():
            return True
        if switch:
            try:
                index=self.editors.index(editor)
                self.tab_bar.setCurrentIndex(index)
            except ValueError:
                pass
        box=QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Save Changes")
        box.setText("Save changes to \"%s\" before closing?" % self._display_name(editor))
        box.setInformativeText("Your changes will be lost if you don't save them.")
        box.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        box.exec()
        clicked=box.clickedButton()
        if clicked is box.button(QMessageBox.StandardButton.Save):
            return self.save_editor(editor)
        if clicked is box.button(QMessageBox.StandardButton.Discard):
            return True
        return False

    def open_dialog(self):
        editor=self.current_editor()
        start_dir=str(Path(editor.file_path).parent) if editor is not None and getattr(editor, "file_path", None) else str(Path.home())
        paths, _filter=QFileDialog.getOpenFileNames(self, "Open Files", start_dir, "All files (*)")
        for path in paths:
            self.open_file(path)

    def open_file(self, path, silent=False, remember=True):
        try:
            p=Path(path).expanduser().resolve()
        except Exception:
            return None
        if p.exists() and p.suffix.lower() in AUDIO_EXTENSIONS and p.is_file():
            self._start_transcription(str(p), remove_after=False)
            return None
        if not p.exists():
            if not silent:
                QMessageBox.warning(self, "Open File", "File not found:\n%s" % p)
            return None
        if p.is_dir():
            if not silent:
                QMessageBox.warning(self, "Open File", "That path is a folder, not a file:\n%s" % p)
            return None
        for editor in self.editors:
            existing=getattr(editor, "file_path", None)
            if existing:
                try:
                    if Path(existing).resolve()==p:
                        self.tab_bar.setCurrentIndex(self.editors.index(editor))
                        editor.setFocus()
                        return editor
                except Exception:
                    pass
        try:
            data=p.read_bytes()
            if b"\x00" in data[:4096]:
                raise ValueError("this looks like a binary file")
            try:
                text=data.decode("utf-8")
            except UnicodeDecodeError:
                text=data.decode("latin-1")
        except Exception as exc:
            if not silent:
                QMessageBox.warning(self, "Open File", "Could not open %s:\n%s" % (p, exc))
            return None
        language=detect_language(str(p), text)
        editor=self.new_tab(text=text, file_path=str(p), language=language)
        editor.document().setModified(False)
        self._update_tab_title(editor)
        self._on_tab_changed(self.tab_bar.currentIndex())
        if remember:
            self._note_recent_file(str(p))
        self._remember_open_files()
        self.set_status("Opened %s" % p.name)
        return editor

    def _note_recent_file(self, path):
        if not path:
            return
        recent_files.add_recent_file(self.config, path, max_items=self._recent_max_items())

    def _open_startup_files(self, files):
        restored=self._restore_open_files_on_start(files)
        for path in files or []:
            if not path:
                continue
            try:
                if Path(path).exists() and Path(path).is_file():
                    self.open_file(path, silent=True)
            except Exception:
                pass
        if not self.editors:
            self.new_tab()
        if restored:
            self.set_status("Restored %d previously open file(s)" % len(restored))
        self._remember_open_files()

    def save_editor(self, editor):
        if editor is None:
            return False
        file_path=getattr(editor, "file_path", None)
        if not file_path:
            return self.save_editor_as(editor)
        return self._write_editor_file(editor, Path(file_path))

    def save_editor_as(self, editor):
        if editor is None:
            return False
        suggestion=getattr(editor, "file_path", None) or str(Path.home()/"untitled.txt")
        path, _filter=QFileDialog.getSaveFileName(self, "Save As", suggestion, "Text files (*.txt);;All files (*)")
        if not path:
            return False
        return self._write_editor_file(editor, Path(path))

    def _write_editor_file(self, editor, path):
        try:
            path.write_text(editor.toPlainText(), encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self, "Save Error", "Could not save %s:\n%s" % (path, exc))
            return False
        editor.file_path=str(path)
        editor.tab_custom_name=None
        editor.document().setModified(False)
        detected=detect_language(str(path), "")
        if detected!="Plain Text":
            editor.set_language(detected)
        self._update_tab_title(editor)
        self._update_window_title()
        self._note_recent_file(str(path))
        self._remember_open_files()
        self.set_status("Saved %s" % path.name)
        return True

    def save_current(self):
        editor=self.current_editor()
        return self.save_editor(editor) if editor is not None else False

    def save_current_as(self):
        editor=self.current_editor()
        return self.save_editor_as(editor) if editor is not None else False

    def _edit_undo(self):
        editor=self.current_editor()
        if editor is not None:
            editor.undo()

    def _edit_redo(self):
        editor=self.current_editor()
        if editor is not None:
            editor.redo()

    def _edit_cut(self):
        editor=self.current_editor()
        if editor is not None:
            editor.cut()

    def _edit_copy(self):
        editor=self.current_editor()
        if editor is not None:
            editor.copy()

    def _edit_paste(self):
        editor=self.current_editor()
        if editor is not None:
            editor.paste()

    def _edit_select_all(self):
        editor=self.current_editor()
        if editor is not None:
            editor.selectAll()

    def show_find_dialog(self):
        self._set_find_bar_visible(True, save=True)
        initial=None
        editor=self.current_editor()
        if editor is not None:
            selected=editor.selected_text()
            if selected and "\n" not in selected and len(selected)<200:
                initial=selected
        self.find_bar.focus_find(initial)

    def zoom_editor(self, delta):
        editor_cfg=self.config.data.setdefault("editor", {})
        current=int(editor_cfg.get("font_size", 11) or 11)
        new_size=max(6, min(72, current+int(delta)))
        if new_size==current:
            return
        editor_cfg["font_size"]=new_size
        self.config.save()
        for editor in self.editors:
            editor.apply_settings()
        self._update_zoom_status()
        base=int(editor_cfg.get("base_font_size", 11) or 11)
        pct=int(round(100*new_size/base)) if base else 100
        self.set_status("Editor zoom %d%% (%d pt)" % (pct, new_size))

    def reset_zoom(self):
        editor_cfg=self.config.data.setdefault("editor", {})
        base=int(editor_cfg.get("base_font_size", 11) or 11)
        editor_cfg["font_size"]=base
        self.config.save()
        for editor in self.editors:
            editor.apply_settings()
        self._update_zoom_status()
        self.set_status("Editor zoom reset to 100%% (%d pt)" % base)

    def _update_zoom_status(self):
        if not hasattr(self, "zoom_label"):
            return
        editor_cfg=self.config.data.get("editor", {})
        size=int(editor_cfg.get("font_size", 11) or 11)
        base=int(editor_cfg.get("base_font_size", 11) or 11)
        pct=int(round(100*size/base)) if base else 100
        self.zoom_label.setText("Zoom %d%%" % pct)
        self.zoom_label.setToolTip("Editor font: %d pt (base %d pt)\nCtrl+= / Ctrl++ zoom in, Ctrl+- zoom out, Ctrl+0 reset, Ctrl+mouse wheel zoom" % (size, base))

    def _on_editor_language_changed(self, _language):
        self._update_language_actions()
        self._update_cursor_status()

    def _update_language_actions(self):
        editor=self.current_editor()
        current=editor.language() if editor is not None else "Plain Text"
        for language, action in self.language_actions.items():
            action.blockSignals(True)
            action.setChecked(language==current)
            action.blockSignals(False)
        if hasattr(self, "language_button"):
            self.language_button.setText(current)

    def set_editor_language(self, language):
        editor=self.current_editor()
        if editor is None:
            return
        editor.set_language(language)
        self._update_language_actions()
        self.set_status("Language: %s" % language)

    def _update_cursor_status(self):
        editor=self.current_editor()
        if editor is None:
            self.cursor_label.setText("Ln 1, Col 1")
            return
        try:
            line, col=editor.line_col()
            cursor=editor.textCursor()
            selected=cursor.selectionEnd()-cursor.selectionStart() if cursor.hasSelection() else 0
        except RuntimeError:
            return
        text="Ln %d, Col %d" % (line, col)
        if selected:
            text+="  |  %d selected" % selected
        self.cursor_label.setText(text)
        self.language_button.setText(editor.language())
        self._update_language_actions()

    def on_custom_word_added(self, word):
        cleaned=(word or "").strip().lower()
        if not cleaned:
            return
        spell_cfg=self.config.data.setdefault("spellcheck", {})
        words=list(spell_cfg.get("custom_words", []) or [])
        if cleaned not in [str(item).lower() for item in words]:
            words.append(cleaned)
        spell_cfg["custom_words"]=words
        self.config.save()
        self._spell_signature=(spell_cfg.get("language", "en") or "en", tuple(words))
        for editor in self.editors:
            if editor.spell_service is self._spell_service:
                editor.schedule_spellcheck()
        self.set_status("Added \"%s\" to the spell check dictionary" % cleaned)

    def open_ai_pane(self):
        self._set_dock_visible(True, save=True)
        try:
            self.ai_dock.raise_()
        except Exception:
            pass

    def trigger_ai_context(self):
        self.open_ai_pane()
        self.ai_pane.trigger_ai_context()

    def run_tests_from_menu(self):
        self.open_ai_pane()
        self.ai_pane.run_tests_manual()

    def ai_insert_at_cursor(self, text):
        editor=self.current_editor()
        if editor is None:
            return
        editor.insert_ai_text(text)
        editor.setFocus()
        self.set_status("AI output inserted at cursor")

    def ai_replace_selection(self, text):
        editor=self.current_editor()
        if editor is None:
            return
        if editor.replace_selection_text(text):
            editor.setFocus()
            self.set_status("AI output replaced the selection")
        else:
            self.set_status("No selection to replace — select text first, or use Insert at Cursor")

    def ai_replace_document(self, text):
        editor=self.current_editor()
        if editor is None:
            return
        editor.replace_document_text(text)
        editor.setFocus()
        self.set_status("Document replaced with AI output (Ctrl+Z to undo)")

    def ai_save_to_new_tab(self, text):
        language="Markdown" if "```" in text else "Plain Text"
        editor=self.new_tab(text=text, language=language, custom_name="AI Output", modified=True)
        editor.setFocus()
        self.set_status("AI output saved to a new tab")

    def start_tts(self, preview_settings=None):
        preview=preview_settings is not None
        if preview:
            text="This is a preview of the Edit-Editor text to speech voice."
            settings=dict(preview_settings)
        else:
            editor=self.current_editor()
            if editor is None:
                self.set_status("No document to read aloud")
                return
            selected=editor.selected_text()
            text=selected if selected.strip() else editor.toPlainText()
            settings=dict(self.config.data.get("tts", {}))
        if not text.strip():
            self.set_status("No text to read aloud")
            return
        self._stop_existing_tts()
        self._tts_generation+=1
        generation=self._tts_generation
        self._tts_preview=preview
        worker=TTSWorker(
            text,
            voice=settings.get("voice", ""),
            rate=settings.get("rate", 175),
            volume=settings.get("volume", 0.9),
            engine=settings.get("engine", "pyttsx3"),
            piper_path=settings.get("piper_path", ""),
            piper_model=settings.get("piper_model", "")
        )
        self._tts_worker=worker
        worker.paused_changed.connect(lambda paused, g=generation: self._on_tts_paused(paused, g))
        worker.finished.connect(lambda g=generation: self._on_tts_finished(g))
        worker.failed.connect(lambda message, g=generation: self._on_tts_failed(message, g))
        self.action_tts_pause.setText("Pause TTS")
        self.action_tts_pause.setEnabled(True)
        self.action_tts_stop.setEnabled(True)
        self.set_status("Playing voice preview..." if preview else "Reading aloud...")
        start_worker(worker)

    def _stop_existing_tts(self):
        worker=self._tts_worker
        if worker is not None:
            try:
                worker.stop()
                worker.wait(700)
            except Exception:
                pass
            self._tts_worker=None

    def pause_tts(self):
        worker=self._tts_worker
        if worker is None or not worker.isRunning():
            self.set_status("Nothing is being read aloud")
            return
        worker.toggle_pause()

    def stop_tts(self):
        worker=self._tts_worker
        if worker is None:
            return
        worker.stop()
        self.action_tts_pause.setEnabled(False)
        self.set_status("Stopping read aloud...")

    def _on_tts_paused(self, paused, generation):
        if generation!=self._tts_generation:
            return
        self.action_tts_pause.setText("Resume TTS" if paused else "Pause TTS")
        if paused:
            self.set_status("Read aloud paused")
        else:
            self.set_status("Playing voice preview..." if self._tts_preview else "Reading aloud...")

    def _on_tts_finished(self, generation):
        if generation!=self._tts_generation:
            return
        self._tts_worker=None
        self.action_tts_pause.setText("Pause TTS")
        self.action_tts_pause.setEnabled(False)
        self.action_tts_stop.setEnabled(False)
        self.set_status("Voice preview finished" if self._tts_preview else "Finished reading aloud")

    def _on_tts_failed(self, message, generation):
        if generation!=self._tts_generation:
            return
        self._tts_worker=None
        self.action_tts_pause.setText("Pause TTS")
        self.action_tts_pause.setEnabled(False)
        self.action_tts_stop.setEnabled(False)
        self.set_status("Text to speech failed: %s" % message)
        if not self._closing:
            QMessageBox.warning(self, "Text to Speech Error", message)

    def _stop_tts_for_close(self):
        worker=self._tts_worker
        if worker is None:
            return
        try:
            worker.stop()
            worker.wait(1200)
            if worker.isRunning():
                worker.terminate()
                worker.wait(500)
        except Exception:
            pass
        self._tts_worker=None

    def _on_voice_action_toggled(self, checked):
        if self._audio_busy:
            self._reset_voice_ui()
            return
        if checked:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        if self.recorder is None or self.recorder.is_recording():
            return
        audio=self.config.data.get("audio", {})
        self.recorder.sample_rate=int(audio.get("sample_rate", 16000) or 16000)
        if not self.recorder.start():
            self._reset_voice_ui()
            return
        self.action_voice.setToolTip("Stop recording")
        self.action_voice.setIcon(icon("stop", self._palette.get("danger", "#ff5c7a"), self._palette.get("bg_panel", "#0f2138")))
        self.recording_label.setText("● Recording 0:00")
        self.recording_label.show()
        self.set_status("Recording from microphone — click Voice Input again to stop")

    def _stop_recording(self):
        if self.recorder is None or not self.recorder.is_recording():
            self._reset_voice_ui()
            return
        path=self.recorder.stop()
        self._reset_voice_ui()
        if path:
            self._start_transcription(path, remove_after=True)

    def _reset_voice_ui(self):
        self.action_voice.blockSignals(True)
        self.action_voice.setChecked(False)
        self.action_voice.blockSignals(False)
        self.action_voice.setToolTip(TOOLBAR_ACTION_MAP["voice"]["tooltip"])
        self.action_voice.setIcon(icon("voice", self._palette.get("cyan", "#22d3ee"), self._palette.get("bg_panel", "#0f2138")))
        self.recording_label.hide()
        self.recording_label.setText("")

    def _on_recording_elapsed(self, seconds):
        if self.recorder is None or not self.recorder.is_recording():
            return
        minutes, secs=divmod(int(seconds), 60)
        self.recording_label.setText("● Recording %d:%02d" % (minutes, secs))
        max_seconds=int(self.config.data.get("audio", {}).get("max_seconds", 120) or 120)
        if seconds>=max_seconds:
            self.set_status("Maximum recording length reached — transcribing...")
            self.action_voice.setChecked(False)

    def _on_recorder_error(self, message):
        self._reset_voice_ui()
        self.set_status("Voice input error: %s" % message)
        if not self._closing:
            QMessageBox.warning(self, "Voice Input Error", message)

    def upload_audio(self):
        if self._audio_busy:
            self.set_status("Transcription already in progress")
            return
        start_dir=str(Path.home())
        editor=self.current_editor()
        if editor is not None and getattr(editor, "file_path", None):
            start_dir=str(Path(editor.file_path).parent)
        path, _filter=QFileDialog.getOpenFileName(self, "Upload Audio File", start_dir, AUDIO_FILTER)
        if path:
            self._start_transcription(path, remove_after=False)

    def _audio_options(self):
        audio=self.config.data.get("audio", {})
        ai=self.config.data.get("ai", {})
        return {
            "engine": audio.get("engine", "faster-whisper"),
            "faster_whisper_model": audio.get("faster_whisper_model", "base"),
            "whisper_cpp_path": audio.get("whisper_cpp_path", ""),
            "whisper_cpp_model": audio.get("whisper_cpp_model", ""),
            "api_model": audio.get("api_model", "whisper-1"),
            "language": audio.get("language", ""),
            "api_base": ai.get("api_base", ""),
            "api_key": self.config.effective_api_key(),
            "user_agent": ai.get("user_agent", ""),
            "session_id": self.config.ensure_session_id()
        }

    def _safe_remove(self, path):
        if not path:
            return
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass

    def _start_transcription(self, path, remove_after=False):
        if self._transcribe_worker is not None and self._transcribe_worker.isRunning():
            self.set_status("A transcription is already running")
            if remove_after:
                self._safe_remove(path)
            return
        if not Path(path).exists():
            self.set_status("Audio file not found: %s" % path)
            if remove_after:
                self._safe_remove(path)
            return
        options=self._audio_options()
        worker=TranscribeWorker(path, options)
        self._transcribe_worker=worker
        self._transcribe_path=path
        self._transcribe_remove_after=bool(remove_after)
        self._set_audio_busy(True)
        engine_label={
            "faster-whisper": "faster-whisper",
            "whisper-cpp": "whisper.cpp",
            "api": "OpenAI-compatible API"
        }.get(options.get("engine", "faster-whisper"), options.get("engine", ""))
        self.set_status("Transcribing audio with %s..." % engine_label)
        worker.succeeded.connect(lambda text, w=worker, p=path, rm=bool(remove_after): self._on_transcription_succeeded(w, text, p, rm))
        worker.failed.connect(lambda message, w=worker, p=path, rm=bool(remove_after): self._on_transcription_failed(w, message, p, rm))
        worker.finished.connect(lambda w=worker: self._on_transcription_finished(w))
        start_worker(worker)

    def _set_audio_busy(self, busy):
        self._audio_busy=bool(busy)
        self.action_voice.setEnabled(not busy)
        self.action_upload_audio.setEnabled(not busy)

    def _on_transcription_succeeded(self, worker, text, path, remove_after):
        if worker is not self._transcribe_worker:
            return
        self._transcribe_worker=None
        self._transcribe_path=None
        self._transcribe_remove_after=False
        self._set_audio_busy(False)
        if remove_after:
            self._safe_remove(path)
        self.set_status("Transcription complete")
        dialog=TranscriptDialog(text, self)
        dialog.exec()
        choice=dialog.choice
        if choice=="cancel":
            return
        final_text=dialog.result_text()
        if not final_text:
            self.set_status("Transcription was empty")
            return
        if choice=="insert":
            editor=self.current_editor()
            if editor is not None:
                editor.insert_ai_text(final_text)
                editor.setFocus()
                self.set_status("Transcription inserted at cursor")
        elif choice=="prompt":
            self.open_ai_pane()
            self.ai_pane.set_prompt_text(final_text)
            self.set_status("Transcription placed in the AI prompt")
        elif choice=="send":
            self.open_ai_pane()
            self.ai_pane.set_prompt_text(final_text)
            self.ai_pane.trigger_ai_context()
            self.set_status("Sending transcription to AI...")

    def _on_transcription_failed(self, worker, message, path, remove_after):
        if worker is not self._transcribe_worker:
            return
        self._transcribe_worker=None
        self._transcribe_path=None
        self._transcribe_remove_after=False
        self._set_audio_busy(False)
        if remove_after:
            self._safe_remove(path)
        self.set_status("Transcription failed: %s" % message)
        if not self._closing:
            QMessageBox.warning(self, "Transcription Error", message+"\n\nTranscription settings are in Preferences > Voice & Audio.")

    def _on_transcription_finished(self, worker):
        if worker is self._transcribe_worker:
            self._transcribe_worker=None
            self._transcribe_path=None
            self._transcribe_remove_after=False
            self._set_audio_busy(False)

    def handle_dropped_paths(self, paths):
        for raw in paths or []:
            path=str(raw)
            if not path:
                continue
            try:
                exists=Path(path).exists()
            except Exception:
                exists=False
            if not exists:
                continue
            suffix=Path(path).suffix.lower()
            if suffix in AUDIO_EXTENSIONS:
                if self._audio_busy or (self._transcribe_worker is not None and self._transcribe_worker.isRunning()):
                    self.set_status("Audio transcription already in progress")
                else:
                    self._start_transcription(path, remove_after=False)
            else:
                self.open_file(path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths=[url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
            if paths:
                self.handle_dropped_paths(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def closeEvent(self, event):
        background=False
        if hasattr(self, "ai_pane") and self.ai_pane.has_background_work():
            background=True
        if self._transcribe_worker is not None and self._transcribe_worker.isRunning():
            background=True
        if background:
            box=QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Background Work Running")
            box.setText("AI or audio transcription work is still running. Close anyway?")
            box.setInformativeText("Running AI tool commands and transcriptions will be cancelled.")
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            box.exec()
            if box.clickedButton() is not box.button(QMessageBox.StandardButton.Yes):
                event.ignore()
                return
        for editor in list(self.editors):
            if not self._maybe_save_editor(editor):
                event.ignore()
                return
        self._closing=True
        try:
            self._geometry_timer.stop()
        except Exception:
            pass
        if self.recorder is not None:
            self.recorder.cancel()
        self._stop_tts_for_close()
        if self._transcribe_worker is not None:
            try:
                if self._transcribe_worker.isRunning():
                    self._transcribe_worker.terminate()
                    self._transcribe_worker.wait(1000)
            except Exception:
                pass
            if self._transcribe_remove_after:
                self._safe_remove(self._transcribe_path)
            self._transcribe_worker=None
        if hasattr(self, "ai_pane"):
            self.ai_pane.shutdown()
        self._remember_open_files()
        self._save_geometry()
        event.accept()

