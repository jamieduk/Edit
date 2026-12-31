from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

_ICON_CACHE={}

_SVG={
    "new": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M12 11v6M9 14h6"/>',
    "open": '<path d="M3 7V5h6l2 2h9v2"/><path d="M3 7h18l-2 12H4z"/>',
    "save": '<path d="M5 3h12l2 2v16H5z"/><path d="M8 3v6h7V3"/><rect x="8" y="13" width="8" height="6" rx="1"/>',
    "save_as": '<path d="M4 4h10l2 2v5"/><path d="M4 4h12v16H4z"/><path d="M8 4v4h6V4"/><path d="M14 21l1-4 5-5 2 2-5 5z"/>',
    "find": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "ai": '<path d="M10 2.5l1.7 4.8L16.5 9l-4.8 1.7L10 15.5l-1.7-4.8L3.5 9l4.8-1.7z" fill="{c}" stroke="none"/><path d="M18 14l.9 2.1L21 17l-2.1.9L18 20l-.9-2.1L15 17l2.1-.9z" fill="{c}" stroke="none"/><circle cx="18.5" cy="5.5" r="1.1" fill="{c}" stroke="none"/>',
    "agent": '<rect x="4" y="8" width="16" height="11" rx="2"/><path d="M12 8V4"/><circle cx="12" cy="3.5" r="1"/><circle cx="9" cy="13" r="1.3" fill="{c}"/><circle cx="15" cy="13" r="1.3" fill="{c}"/><path d="M9 17h6"/>',
    "read_aloud": '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16 8.5c2 2 2 5 0 7"/><path d="M18.5 6c3.5 3.5 3.5 8.5 0 12"/>',
    "tts_pause": '<rect x="6.5" y="5" width="3.5" height="14" rx="1" fill="{c}"/><rect x="14" y="5" width="3.5" height="14" rx="1" fill="{c}"/>',
    "tts_stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}"/>',
    "voice": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3M8 21h8"/>',
    "upload_audio": '<path d="M12 15V4M8 8l4-4 4 4"/><path d="M4 16v4h16v-4"/>',
    "spellcheck": '<path d="M5 3h14v18H5z"/><path d="M8 7h8"/><path d="M8 13l2.5 2.5L16 10"/>',
    "center": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/><circle cx="12" cy="12" r="2.2" fill="{c}"/>',
    "reset_geometry": '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M9 21h6M12 17v4"/><path d="M9 10.5a3.5 3.5 0 0 1 6-1.5"/><path d="M15 10.5V8h-2.5"/>',
    "preferences": '<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2.3" fill="{bg}" stroke="{c}"/><circle cx="15" cy="12" r="2.3" fill="{bg}" stroke="{c}"/><circle cx="7" cy="18" r="2.3" fill="{bg}" stroke="{c}"/>',
    "ai_settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
    "insert": '<path d="M4 12h11M11 8l4 4-4 4"/><path d="M19 4v16"/>',
    "replace": '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
    "replace_document": '<path d="M5 3h10l3 3v15H5z"/><path d="M7.5 12h9l-2-2M16.5 16h-9l2 2"/>',
    "save_tab": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M12 10v7M9 14l3 3 3-3"/>',
    "send": '<path d="M3 11.5L21 4l-7 17-3.2-6.8z"/><path d="M10.8 14.2L21 4"/>',
    "clear": '<path d="M4 7h16M9 7V4h6v3"/><path d="M7 7l1 13h8l1-13"/><path d="M10 11v6M14 11v6"/>',
    "play": '<path d="M7 4l13 8-13 8z" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}"/>',
    "pause": '<rect x="6.5" y="5" width="3.5" height="14" rx="1" fill="{c}"/><rect x="14" y="5" width="3.5" height="14" rx="1" fill="{c}"/>',
    "toolbar": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "audio": '<path d="M4 10v4M8 6v12M12 9v6M16 4v16M20 10v4"/>',
    "refresh": '<path d="M20 5v5h-5"/><path d="M19 10a8 8 0 0 0-14-3"/><path d="M4 19v-5h5"/><path d="M5 14a8 8 0 0 0 14 3"/>',
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "recent": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3.2 2"/>',
    "remove": '<path d="M9 9l6 6M15 9l-6 6"/><circle cx="12" cy="12" r="8.5"/>'
}


def icon(name, color="#dbeafe", bg="#0f2138"):
    key=(name, color, bg)
    cached=_ICON_CACHE.get(key)
    if cached is not None:
        return cached
    body=_SVG.get(name)
    if body is None:
        body='<circle cx="12" cy="12" r="8"/>'
    body=body.replace("{c}", color).replace("{bg}", bg)
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="64" height="64" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    renderer=QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap=QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, 64, 64))
    painter.end()
    result=QIcon(pixmap)
    _ICON_CACHE[key]=result
    return result


def clear_cache():
    _ICON_CACHE.clear()
