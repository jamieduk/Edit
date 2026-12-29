from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout, QWidget
)

TOOLBAR_ACTIONS=[
    {"id": "new", "label": "New", "icon": "new", "tooltip": "Create a new document (Ctrl+N)"},
    {"id": "open", "label": "Open", "icon": "open", "tooltip": "Open file(s) (Ctrl+O)"},
    {"id": "save", "label": "Save", "icon": "save", "tooltip": "Save current document (Ctrl+S)"},
    {"id": "save_as", "label": "Save As", "icon": "save_as", "tooltip": "Save current document as a new file (Ctrl+Shift+S)"},
    {"id": "find", "label": "Find & Replace", "icon": "find", "tooltip": "Show or hide the Find & Replace bar (Ctrl+F)"},
    {"id": "ai", "label": "Ask AI", "icon": "ai", "tooltip": "Read selected text (or the whole document if nothing is selected) and send it to AI (Alt+I)"},
    {"id": "agent", "label": "Agent Mode", "icon": "agent", "tooltip": "Toggle AI Agent Mode ON/OFF (default OFF)"},
    {"id": "read_aloud", "label": "Read Aloud", "icon": "read_aloud", "tooltip": "Read selected text (or the whole document) aloud"},
    {"id": "tts_pause", "label": "Pause TTS", "icon": "tts_pause", "tooltip": "Pause or resume Read Aloud"},
    {"id": "tts_stop", "label": "Stop TTS", "icon": "tts_stop", "tooltip": "Stop Read Aloud"},
    {"id": "voice", "label": "Voice Input", "icon": "voice", "tooltip": "Record from the microphone and transcribe to text or AI"},
    {"id": "upload_audio", "label": "Upload Audio", "icon": "upload_audio", "tooltip": "Transcribe an audio file (.wav, .mp3, .m4a, .ogg, .flac)"},
    {"id": "spellcheck", "label": "Spell Check", "icon": "spellcheck", "tooltip": "Toggle real-time spell checking"},
    {"id": "center", "label": "Center Window", "icon": "center", "tooltip": "Center the window on the active screen at its current size (Ctrl+Alt+C)"},
    {"id": "reset_geometry", "label": "Reset Window Geometry", "icon": "reset_geometry", "tooltip": "Reset window size and position to the default centered state (Ctrl+Shift+R)"},
    {"id": "ai_settings", "label": "AI Settings", "icon": "ai_settings", "tooltip": "Open AI Settings (OpenCode Go API, model, agent, sandbox, tools)"},
    {"id": "preferences", "label": "Preferences", "icon": "preferences", "tooltip": "Open Preferences"}
]

TOOLBAR_ACTION_MAP={item["id"]: item for item in TOOLBAR_ACTIONS}


class CustomizeToolbarDialog(QDialog):
    def __init__(self, current_ids, parent=None, palette=None):
        super().__init__(parent)
        self.setWindowTitle("Customize Toolbar")
        self.setModal(True)
        self.resize(680, 480)
        self._palette=palette or {}
        self._items={item["id"]: item for item in TOOLBAR_ACTIONS}
        self._current=[item_id for item_id in current_ids if item_id in self._items]
        seen=set()
        deduped=[]
        for item_id in self._current:
            if item_id not in seen:
                seen.add(item_id)
                deduped.append(item_id)
        self._current=deduped
        self._build_ui()
        self._populate()

    def _build_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        note=QLabel("Add, remove and reorder toolbar buttons. Each button has a clear icon and tooltip. Changes are saved to config.json when you click OK.")
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        root.addWidget(note)
        lists=QHBoxLayout()
        lists.setSpacing(10)
        left=QVBoxLayout()
        left.addWidget(QLabel("Available buttons"))
        self.available_list=QListWidget()
        self.available_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.available_list.itemDoubleClicked.connect(lambda item: self._add_item(item))
        left.addWidget(self.available_list, 1)
        lists.addLayout(left, 1)
        middle=QVBoxLayout()
        middle.addStretch(1)
        self.add_button=QPushButton("Add →")
        self.add_button.setToolTip("Add the selected button(s) to the toolbar")
        self.add_button.clicked.connect(self._add_selected)
        self.remove_button=QPushButton("← Remove")
        self.remove_button.setToolTip("Remove the selected button(s) from the toolbar")
        self.remove_button.clicked.connect(self._remove_selected)
        middle.addWidget(self.add_button)
        middle.addWidget(self.remove_button)
        middle.addStretch(1)
        lists.addLayout(middle)
        right=QVBoxLayout()
        right.addWidget(QLabel("Toolbar buttons (top to bottom)"))
        self.current_list=QListWidget()
        self.current_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        right.addWidget(self.current_list, 1)
        order_row=QHBoxLayout()
        self.up_button=QPushButton("Move Up")
        self.up_button.clicked.connect(lambda: self._move(-1))
        self.down_button=QPushButton("Move Down")
        self.down_button.clicked.connect(lambda: self._move(1))
        order_row.addWidget(self.up_button)
        order_row.addWidget(self.down_button)
        order_row.addStretch(1)
        right.addLayout(order_row)
        lists.addLayout(right, 1)
        root.addLayout(lists, 1)
        footer=QHBoxLayout()
        reset_button=QPushButton("Reset Defaults")
        reset_button.clicked.connect(self._reset_defaults)
        footer.addWidget(reset_button)
        footer.addStretch(1)
        cancel_button=QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        ok_button=QPushButton("OK")
        ok_button.setObjectName("primaryButton")
        ok_button.setDefault(True)
        ok_button.clicked.connect(self.accept)
        footer.addWidget(cancel_button)
        footer.addWidget(ok_button)
        root.addLayout(footer)

    def _icon_for(self, item_id):
        item=self._items.get(item_id)
        if not item:
            return None
        from .icons import icon
        return icon(item["icon"], self._palette.get("text", "#dbeafe"), self._palette.get("bg_panel", "#0f2138"))

    def _make_item(self, item_id):
        item=self._items[item_id]
        widget_item=QListWidgetItem(item["label"])
        widget_item.setData(Qt.ItemDataRole.UserRole, item_id)
        widget_item.setToolTip(item["tooltip"])
        icon=self._icon_for(item_id)
        if icon is not None:
            widget_item.setIcon(icon)
        return widget_item

    def _populate(self):
        self.available_list.clear()
        self.current_list.clear()
        for item_id in self._current:
            self.current_list.addItem(self._make_item(item_id))
        for item in TOOLBAR_ACTIONS:
            if item["id"] not in self._current:
                self.available_list.addItem(self._make_item(item["id"]))

    def _selected_ids(self, list_widget):
        return [item.data(Qt.ItemDataRole.UserRole) for item in list_widget.selectedItems()]

    def _add_item(self, item):
        item_id=item.data(Qt.ItemDataRole.UserRole)
        if item_id and item_id not in self._current:
            self._current.append(item_id)
            self._populate()

    def _add_selected(self):
        selected=self._selected_ids(self.available_list)
        if not selected:
            return
        for item_id in selected:
            if item_id not in self._current:
                self._current.append(item_id)
        self._populate()

    def _remove_selected(self):
        selected=set(self._selected_ids(self.current_list))
        if not selected:
            return
        self._current=[item_id for item_id in self._current if item_id not in selected]
        self._populate()

    def _move(self, delta):
        selected=self._selected_ids(self.current_list)
        if not selected:
            return
        if len(selected)>1:
            selected=[selected[0]]
        item_id=selected[0]
        index=self._current.index(item_id)
        new_index=index+delta
        if new_index<0 or new_index>=len(self._current):
            return
        self._current.insert(new_index, self._current.pop(index))
        self._populate()
        for row in range(self.current_list.count()):
            list_item=self.current_list.item(row)
            if list_item.data(Qt.ItemDataRole.UserRole)==item_id:
                self.current_list.setCurrentItem(list_item)
                break

    def _reset_defaults(self):
        from .config import DEFAULT_CONFIG
        self._current=[item_id for item_id in DEFAULT_CONFIG["toolbar"]["items"] if item_id in self._items]
        self._populate()

    def result_items(self):
        return list(self._current)
