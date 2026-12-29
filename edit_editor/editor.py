import re

from PyQt6.QtCore import QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetricsF, QPainter,
    QTextCharFormat, QTextCursor, QTextFormat
)
from PyQt6.QtWidgets import QMenu, QPlainTextEdit, QTextEdit, QWidget

from .syntax import PygmentsHighlighter

LEADING_WS_RE=re.compile(r"^[ \t]*")


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor=editor

    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    zoom_step=pyqtSignal(int)
    files_dropped=pyqtSignal(list)
    word_added=pyqtSignal(str)
    ai_requested=pyqtSignal()
    read_aloud_requested=pyqtSignal()
    language_changed=pyqtSignal(str)

    def __init__(self, config, spell_service=None, parent=None):
        super().__init__(parent)
        self.config=config
        self.spell_service=spell_service
        self.palette_data={}
        self.tab_width=4
        self.insert_spaces=True
        self.auto_indent=True
        self.line_numbers=True
        self.word_wrap=False
        self._spell_enabled=True
        self._spell_ranges=[]
        self._find_ranges=[]
        self._find_current=-1
        self._language="Plain Text"
        self._file_path=None
        self.highlighter=None
        self.setObjectName("editor")
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.setAcceptDrops(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.line_number_area=LineNumberArea(self)
        self._spell_timer=QTimer(self)
        self._spell_timer.setSingleShot(True)
        self._spell_timer.setInterval(300)
        self._spell_timer.timeout.connect(self.run_spellcheck)
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.on_cursor_position_changed)
        self.textChanged.connect(self.schedule_spellcheck)
        self.apply_settings()
        self.set_language("Plain Text")
        self.update_line_number_area_width(0)
        self.refresh_extra_selections()

    def apply_settings(self):
        editor_cfg=self.config.data.get("editor", {})
        self.tab_width=int(editor_cfg.get("tab_width", 4) or 4)
        self.insert_spaces=bool(editor_cfg.get("insert_spaces", True))
        self.auto_indent=bool(editor_cfg.get("auto_indent", True))
        self.line_numbers=bool(editor_cfg.get("line_numbers", True))
        self.word_wrap=bool(editor_cfg.get("word_wrap", False))
        self._spell_enabled=bool(self.config.data.get("spellcheck", {}).get("enabled", True))
        font_family=editor_cfg.get("font_family") or ""
        font_size=int(editor_cfg.get("font_size", 11) or 11)
        font=QFont()
        if font_family:
            font.setFamily(font_family)
        else:
            font=QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(max(5, font_size))
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(QFontMetricsF(font).horizontalAdvance(" ")*self.tab_width)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if self.word_wrap else QPlainTextEdit.LineWrapMode.NoWrap)
        self.setViewportMargins(self.line_number_area_width() if self.line_numbers else 0, 0, 0, 0)
        self.line_number_area.setVisible(self.line_numbers)
        self.line_number_area.update()
        self.refresh_extra_selections()
        if self._spell_enabled:
            self.schedule_spellcheck()
        else:
            self._spell_ranges=[]
            self.refresh_extra_selections()

    def apply_palette(self, palette):
        self.palette_data=palette or {}
        if self.highlighter is not None:
            self.highlighter.set_palette(self.palette_data)
        self.line_number_area.update()
        self.refresh_extra_selections()

    def set_language(self, language):
        language=language or "Plain Text"
        changed=language!=self._language
        self._language=language
        if self.highlighter is None:
            self.highlighter=PygmentsHighlighter(self.document(), language, self.palette_data)
        else:
            self.highlighter.set_language(language)
        if changed:
            self.language_changed.emit(language)
        if self._spell_enabled:
            self.schedule_spellcheck()

    def language(self):
        return self._language

    def set_spellcheck_enabled(self, enabled):
        self._spell_enabled=bool(enabled)
        if self._spell_enabled:
            self.schedule_spellcheck()
        else:
            self._spell_timer.stop()
            self._spell_ranges=[]
            self.refresh_extra_selections()

    def schedule_spellcheck(self):
        if not self._spell_enabled or self.spell_service is None:
            return
        if not getattr(self, "_spell_timer", None):
            return
        self._spell_timer.start()

    def run_spellcheck(self):
        if not self._spell_enabled or self.spell_service is None or not self.spell_service.available():
            self._spell_ranges=[]
            self.refresh_extra_selections()
            return
        text=self.toPlainText()
        if len(text)>400000:
            text=text[:400000]
        errors=self.spell_service.check_text(text)
        self._spell_ranges=[(start, end, word) for start, end, word in errors]
        self.refresh_extra_selections()

    def set_find_highlight(self, ranges, current=-1):
        self._find_ranges=list(ranges or [])
        self._find_current=current
        self.refresh_extra_selections()

    def refresh_extra_selections(self):
        selections=[]
        doc=self.document()
        p=self.palette_data or {}
        text_color=p.get("text", "#e6f0ff")
        current_line=p.get("current_line", "#102640")
        line_sel=QTextEdit.ExtraSelection()
        cursor=QTextCursor(doc)
        cursor.setPosition(self.textCursor().block().position())
        fmt=QTextCharFormat()
        fmt.setBackground(QColor(current_line))
        fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
        line_sel.cursor=cursor
        line_sel.format=fmt
        selections.append(line_sel)
        find_match=p.get("find_match", "#8a6d1f")
        find_current=p.get("find_current", "#c98a1b")
        selection_text=p.get("selection_text", "#ffffff")
        total=doc.characterCount()
        for index, item in enumerate(self._find_ranges):
            try:
                start, end=item
            except Exception:
                continue
            if start<0 or end>total or end<=start:
                continue
            cursor=QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            fmt=QTextCharFormat()
            fmt.setBackground(QColor(find_current if index==self._find_current else find_match))
            fmt.setForeground(QColor(selection_text))
            sel=QTextEdit.ExtraSelection()
            sel.cursor=cursor
            sel.format=fmt
            selections.append(sel)
        spell_color=p.get("spell_error", "#ff5d73")
        for item in self._spell_ranges:
            start, end=item[0], item[1]
            if start<0 or end>total or end<=start:
                continue
            cursor=QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            fmt=QTextCharFormat()
            fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            fmt.setUnderlineColor(QColor(spell_color))
            sel=QTextEdit.ExtraSelection()
            sel.cursor=cursor
            sel.format=fmt
            selections.append(sel)
        self.setExtraSelections(selections)

    def on_cursor_position_changed(self):
        self.refresh_extra_selections()
        if self.line_numbers:
            self.line_number_area.update()

    def line_col(self):
        cursor=self.textCursor()
        return cursor.blockNumber()+1, cursor.positionInBlock()+1

    def selected_text(self):
        cursor=self.textCursor()
        if not cursor.hasSelection():
            return ""
        return cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n")

    def insert_ai_text(self, text):
        cursor=self.textCursor()
        cursor.insertText(text)
        self.setTextCursor(cursor)

    def replace_selection_text(self, text):
        cursor=self.textCursor()
        if not cursor.hasSelection():
            return False
        cursor.insertText(text)
        self.setTextCursor(cursor)
        return True

    def replace_document_text(self, text):
        cursor=self.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        return True

    def replace_range(self, start, end, text):
        cursor=QTextCursor(self.document())
        cursor.setPosition(max(0, start))
        cursor.setPosition(max(0, end), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text)

    def add_word_to_dictionary(self, word):
        if self.spell_service is not None:
            self.spell_service.add_word(word)
        self.word_added.emit(word)
        self.run_spellcheck()

    def line_number_area_width(self):
        if not self.line_numbers:
            return 0
        digits=max(2, len(str(max(1, self.blockCount()))))
        digit_width=self.fontMetrics().horizontalAdvance("9")
        return 22+digit_width*digits

    def update_line_number_area_width(self, _count=0):
        self.setViewportMargins(self.line_number_area_width() if self.line_numbers else 0, 0, 0, 0)

    def update_line_number_area(self, rect, dy):
        if not self.line_numbers:
            return
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr=self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event):
        painter=QPainter(self.line_number_area)
        p=self.palette_data or {}
        bg=QColor(p.get("bg_alt", "#0c1a2e"))
        painter.fillRect(event.rect(), bg)
        text_color=QColor(p.get("line_number", "#4d6f96"))
        current_color=QColor(p.get("cyan", "#22d3ee"))
        block=self.firstVisibleBlock()
        block_number=block.blockNumber()
        top=round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom=top+round(self.blockBoundingRect(block).height())
        current_block=self.textCursor().blockNumber()
        width=self.line_number_area.width()-8
        while block.isValid() and top<=event.rect().bottom():
            if block.isVisible() and bottom>=event.rect().top():
                number=str(block_number+1)
                painter.setPen(current_color if block_number==current_block else text_color)
                painter.drawText(0, top, width, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, number)
            block=block.next()
            top=bottom
            bottom=top+round(self.blockBoundingRect(block).height())
            block_number+=1
        painter.end()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta=event.angleDelta().y()
            if delta:
                self.zoom_step.emit(1 if delta>0 else -1)
                event.accept()
                return
        super().wheelEvent(event)

    def _indent_block(self, block, indent):
        cursor=QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.insertText(indent)

    def _unindent_block(self, block):
        text=block.text()
        remove=0
        if text.startswith("\t"):
            remove=1
        else:
            spaces=0
            for ch in text[:self.tab_width]:
                if ch==" ":
                    spaces+=1
                else:
                    break
            remove=spaces
        if remove>0:
            cursor=QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.setPosition(block.position()+remove, QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()

    def indent_selection(self):
        cursor=self.textCursor()
        indent=(" "*self.tab_width) if self.insert_spaces else "\t"
        doc=self.document()
        start_block=doc.findBlock(cursor.selectionStart())
        end_pos=cursor.selectionEnd()
        end_block=doc.findBlock(end_pos)
        if end_block!=start_block and end_pos==end_block.position():
            end_block=end_block.previous()
        first=start_block.blockNumber()
        last=end_block.blockNumber()
        sel_start=start_block.position()
        cursor.beginEditBlock()
        for number in range(first, last+1):
            block=doc.findBlockByNumber(number)
            if block.isValid():
                self._indent_block(block, indent)
        sel_end_block=doc.findBlockByNumber(last)
        sel_end=sel_end_block.position()+len(sel_end_block.text())
        new_cursor=QTextCursor(doc)
        new_cursor.setPosition(min(sel_start, doc.characterCount()-1))
        new_cursor.setPosition(sel_end, QTextCursor.MoveMode.KeepAnchor)
        cursor.endEditBlock()
        self.setTextCursor(new_cursor)

    def unindent_selection(self):
        cursor=self.textCursor()
        doc=self.document()
        start_block=doc.findBlock(cursor.selectionStart())
        end_pos=cursor.selectionEnd()
        end_block=doc.findBlock(end_pos)
        if end_block!=start_block and end_pos==end_block.position():
            end_block=end_block.previous()
        first=start_block.blockNumber()
        last=end_block.blockNumber()
        sel_start=start_block.position()
        cursor.beginEditBlock()
        for number in range(first, last+1):
            block=doc.findBlockByNumber(number)
            if block.isValid():
                self._unindent_block(block)
        sel_end_block=doc.findBlockByNumber(last)
        sel_end=sel_end_block.position()+len(sel_end_block.text())
        new_cursor=QTextCursor(doc)
        if cursor.hasSelection():
            new_cursor.setPosition(min(sel_start, doc.characterCount()-1))
            new_cursor.setPosition(sel_end, QTextCursor.MoveMode.KeepAnchor)
        else:
            new_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.endEditBlock()
        self.setTextCursor(new_cursor)

    def keyPressEvent(self, event):
        key=event.key()
        modifiers=event.modifiers()
        if key==Qt.Key.Key_Tab and not (modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)):
            if self.textCursor().hasSelection():
                self.indent_selection()
            elif self.insert_spaces:
                cursor=self.textCursor()
                column=cursor.positionInBlock()
                needed=self.tab_width-(column % self.tab_width)
                cursor.insertText(" "*needed)
            else:
                self.textCursor().insertText("\t")
            return
        if key==Qt.Key.Key_Backtab or (key==Qt.Key.Key_Tab and modifiers & Qt.KeyboardModifier.ShiftModifier):
            self.unindent_selection()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.auto_indent and not self.textCursor().hasSelection():
            cursor=self.textCursor()
            block_text=cursor.block().text()
            before=block_text[:cursor.positionInBlock()]
            indent=LEADING_WS_RE.match(before).group(0)
            extra=""
            if self._language=="Python" and before.rstrip().endswith(":"):
                extra=(" "*self.tab_width) if self.insert_spaces else "\t"
            cursor.insertText("\n"+indent+extra)
            self.setTextCursor(cursor)
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu=self.createStandardContextMenu()
        cursor=self.cursorForPosition(event.pos())
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        word=cursor.selectedText().strip()
        if word and self._spell_enabled and self.spell_service is not None and self.spell_service.available():
            if not self.spell_service.is_correct(word) and any(ch.isalpha() for ch in word):
                suggestions=self.spell_service.suggestions(word, 6)
                start=cursor.selectionStart()
                end=cursor.selectionEnd()
                if suggestions:
                    menu.addSeparator()
                    for suggestion in suggestions:
                        action=menu.addAction(suggestion)
                        action.triggered.connect(lambda checked=False, s=suggestion, a=start, b=end: self.replace_range(a, b, s))
                menu.addSeparator()
                add_action=menu.addAction("Add \"%s\" to Dictionary" % word)
                add_action.triggered.connect(lambda checked=False, w=word: self.add_word_to_dictionary(w))
        menu.addSeparator()
        ai_action=menu.addAction("Ask AI About This (Alt+I)")
        ai_action.triggered.connect(self.ai_requested.emit)
        tts_action=menu.addAction("Read Aloud")
        tts_action.triggered.connect(self.read_aloud_requested.emit)
        menu.exec(event.globalPos())

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            paths=[url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)
