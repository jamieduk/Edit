import re

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget
)


class FindBar(QWidget):
    hide_requested=pyqtSignal()
    status_message=pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("findBar")
        self.editor=None
        self.matches=[]
        self.current_index=-1
        self._setup_ui()
        self._refresh_timer=QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(180)
        self._refresh_timer.timeout.connect(lambda: self.refresh(reset_current=False))

    def _setup_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(4)
        top=QHBoxLayout()
        top.setSpacing(6)
        self.find_input=QLineEdit()
        self.find_input.setObjectName("findInput")
        self.find_input.setPlaceholderText("Find...")
        self.find_input.setClearButtonEnabled(True)
        self.find_input.setMinimumWidth(180)
        self.find_input.installEventFilter(self)
        self.prev_button=QPushButton("Previous")
        self.prev_button.setToolTip("Previous match (Shift+Enter)")
        self.next_button=QPushButton("Next")
        self.next_button.setToolTip("Next match (Enter)")
        self.count_label=QLabel("")
        self.count_label.setObjectName("mutedLabel")
        self.count_label.setMinimumWidth(90)
        self.case_cb=QCheckBox("Match case")
        self.regex_cb=QCheckBox("Regex")
        self.close_button=QToolButton()
        self.close_button.setText("×")
        self.close_button.setToolTip("Hide Find & Replace bar (Esc)")
        top.addWidget(self.find_input, 1)
        top.addWidget(self.prev_button)
        top.addWidget(self.next_button)
        top.addWidget(self.count_label)
        top.addWidget(self.case_cb)
        top.addWidget(self.regex_cb)
        top.addWidget(self.close_button)
        root.addLayout(top)
        bottom=QHBoxLayout()
        bottom.setSpacing(6)
        self.replace_input=QLineEdit()
        self.replace_input.setObjectName("replaceInput")
        self.replace_input.setPlaceholderText("Replace with...")
        self.replace_input.installEventFilter(self)
        self.replace_button=QPushButton("Replace")
        self.replace_button.setToolTip("Replace current match")
        self.replace_all_button=QPushButton("Replace All")
        self.replace_all_button.setToolTip("Replace all matches")
        bottom.addWidget(self.replace_input, 1)
        bottom.addWidget(self.replace_button)
        bottom.addWidget(self.replace_all_button)
        root.addLayout(bottom)
        self.find_input.textChanged.connect(lambda _text: self.refresh(reset_current=True))
        self.case_cb.toggled.connect(lambda _checked: self.refresh(reset_current=True))
        self.regex_cb.toggled.connect(lambda _checked: self.refresh(reset_current=True))
        self.next_button.clicked.connect(self.find_next)
        self.prev_button.clicked.connect(self.find_previous)
        self.replace_button.clicked.connect(self.replace_current)
        self.replace_all_button.clicked.connect(self.replace_all)
        self.close_button.clicked.connect(self.hide_requested.emit)

    def eventFilter(self, obj, event):
        if event.type()==QEvent.Type.KeyPress:
            key=event.key()
            if obj is self.find_input:
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                        self.find_previous()
                    else:
                        self.find_next()
                    return True
                if key==Qt.Key.Key_Escape:
                    self.hide_requested.emit()
                    return True
            if obj is self.replace_input:
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    self.replace_current()
                    return True
                if key==Qt.Key.Key_Escape:
                    self.hide_requested.emit()
                    return True
        return super().eventFilter(obj, event)

    def attach(self, editor):
        if self.editor is editor:
            self.refresh(reset_current=False)
            return
        if self.editor is not None:
            try:
                self.editor.textChanged.disconnect(self._on_editor_text_changed)
            except Exception:
                pass
        self.editor=editor
        self.matches=[]
        self.current_index=-1
        if editor is not None:
            editor.textChanged.connect(self._on_editor_text_changed)
        self.refresh(reset_current=True)

    def _on_editor_text_changed(self):
        if self.isVisible():
            self._refresh_timer.start()

    def focus_find(self, initial_text=None):
        if initial_text is not None:
            self.find_input.blockSignals(True)
            self.find_input.setText(initial_text)
            self.find_input.blockSignals(False)
            self.refresh(reset_current=True)
        self.find_input.setFocus()
        self.find_input.selectAll()

    def _compile(self):
        query=self.find_input.text()
        if not query:
            return None, None
        flags=re.MULTILINE
        if not self.case_cb.isChecked():
            flags|=re.IGNORECASE
        if self.regex_cb.isChecked():
            try:
                return re.compile(query, flags), None
            except re.error as exc:
                return None, str(exc)
        return re.compile(re.escape(query), flags), None

    def _set_error(self, message):
        self.find_input.setStyleSheet("border:1px solid #ff5c7a;")
        self.count_label.setText(message)
        self.matches=[]
        self.current_index=-1
        if self.editor is not None:
            try:
                self.editor.set_find_highlight([], -1)
            except RuntimeError:
                self.editor=None

    def _clear_error(self):
        self.find_input.setStyleSheet("")

    def refresh(self, reset_current=False):
        if self.editor is None:
            self.matches=[]
            self.current_index=-1
            self.count_label.setText("")
            return
        try:
            text=self.editor.toPlainText()
        except RuntimeError:
            self.editor=None
            return
        pattern, error=self._compile()
        if error is not None:
            self._set_error("Invalid regex")
            return
        self._clear_error()
        if pattern is None:
            self.matches=[]
            self.current_index=-1
            self.count_label.setText("")
            self.editor.set_find_highlight([], -1)
            return
        matches=[(m.start(), m.end()) for m in pattern.finditer(text) if m.end()>m.start()]
        self.matches=matches
        if reset_current or self.current_index>=len(matches):
            self.current_index=-1
        if not matches:
            self.count_label.setText("No results")
        elif self.current_index>=0:
            self.count_label.setText("%d of %d" % (self.current_index+1, len(matches)))
        else:
            self.count_label.setText("%d match%s" % (len(matches), "" if len(matches)==1 else "es"))
        self.editor.set_find_highlight(matches, self.current_index)

    def _select_index(self, index):
        if self.editor is None or index<0 or index>=len(self.matches):
            return
        start, end=self.matches[index]
        cursor=QTextCursor(self.editor.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.editor.ensureCursorVisible()
        self.current_index=index
        self.editor.set_find_highlight(self.matches, index)
        self.count_label.setText("%d of %d" % (index+1, len(self.matches)))

    def find_next(self):
        if self.editor is None:
            return
        self.refresh(reset_current=False)
        if not self.matches:
            if self.find_input.text() and self.find_input.styleSheet()=="":
                self.count_label.setText("No results")
            return
        cursor=self.editor.textCursor()
        if cursor.hasSelection():
            target=cursor.selectionEnd()
        else:
            target=cursor.position()
        chosen=None
        for index, (start, end) in enumerate(self.matches):
            if start>=target:
                chosen=index
                break
        if chosen is None:
            chosen=0
        if cursor.hasSelection() and cursor.selectionStart()==self.matches[chosen][0] and cursor.selectionEnd()==self.matches[chosen][1] and len(self.matches)>1:
            chosen=(chosen+1) % len(self.matches)
        self._select_index(chosen)

    def find_previous(self):
        if self.editor is None:
            return
        self.refresh(reset_current=False)
        if not self.matches:
            return
        cursor=self.editor.textCursor()
        if cursor.hasSelection():
            target=cursor.selectionStart()
        else:
            target=cursor.position()
        chosen=None
        for index in range(len(self.matches)-1, -1, -1):
            start, end=self.matches[index]
            if end<=target:
                chosen=index
                break
        if chosen is None:
            chosen=len(self.matches)-1
        if cursor.hasSelection() and cursor.selectionStart()==self.matches[chosen][0] and cursor.selectionEnd()==self.matches[chosen][1] and len(self.matches)>1:
            chosen=(chosen-1) % len(self.matches)
        self._select_index(chosen)

    def _replacement_text(self, pattern, matched_text):
        replacement=self.replace_input.text()
        if self.regex_cb.isChecked():
            try:
                return pattern.sub(replacement, matched_text, count=1)
            except re.error:
                return replacement
        return replacement

    def replace_current(self):
        if self.editor is None:
            return
        pattern, error=self._compile()
        if error is not None:
            self._set_error("Invalid regex")
            return
        if pattern is None or not self.matches:
            self.find_next()
            return
        cursor=self.editor.textCursor()
        selected=self.editor.selected_text()
        if cursor.hasSelection() and (cursor.selectionStart(), cursor.selectionEnd()) in self.matches and selected:
            replacement=self._replacement_text(pattern, selected)
            cursor.insertText(replacement)
            self.refresh(reset_current=False)
            self.find_next()
        else:
            self.find_next()

    def replace_all(self):
        if self.editor is None:
            return
        pattern, error=self._compile()
        if error is not None:
            self._set_error("Invalid regex")
            return
        if pattern is None:
            return
        text=self.editor.toPlainText()
        replacement=self.replace_input.text()
        if self.regex_cb.isChecked():
            try:
                new_text, count=pattern.subn(replacement, text)
            except re.error:
                self._set_error("Invalid replacement")
                return
        else:
            new_text, count=pattern.subn(lambda _match: replacement, text)
        if count:
            self.editor.replace_document_text(new_text)
            self.refresh(reset_current=False)
            self.count_label.setText("Replaced %d" % count)
            self.status_message.emit("Replaced %d occurrence%s" % (count, "" if count==1 else "s"))
        else:
            self.count_label.setText("No results")
