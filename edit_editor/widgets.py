from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QAbstractButton


class ToggleSwitch(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._track_on=QColor("#2f9bff")
        self._track_off=QColor("#1c3a5c")
        self._knob_on=QColor("#ffffff")
        self._knob_off=QColor("#9db9da")

    def set_colors(self, track_on, track_off, knob_on, knob_off):
        self._track_on=QColor(track_on)
        self._track_off=QColor(track_off)
        self._knob_on=QColor(knob_on)
        self._knob_off=QColor(knob_off)
        self.update()

    def sizeHint(self):
        return QSize(46, 24)

    def minimumSizeHint(self):
        return QSize(46, 24)

    def paintEvent(self, _event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width=self.width()
        height=self.height()
        radius=height/2
        track_rect=self.rect().adjusted(1, 2, -1, -2)
        track_color=self._track_on if self.isChecked() else self._track_off
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(track_rect, radius, radius)
        knob_size=min(height-8, 18)
        knob_y=(height-knob_size)/2
        if self.isChecked():
            knob_x=width-knob_size-4
            knob_color=self._knob_on
        else:
            knob_x=4
            knob_color=self._knob_off
        painter.setBrush(knob_color)
        painter.drawEllipse(int(knob_x), int(knob_y), int(knob_size), int(knob_size))
        if self.hasFocus():
            painter.setPen(Qt.PenStyle.NoPen)
        painter.end()
