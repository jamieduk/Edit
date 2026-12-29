from pathlib import Path

from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

try:
    from pygments.lexers import get_lexer_by_name
    from pygments.token import Comment, Error, Generic, Keyword, Name, Number, Operator, Punctuation, String, Token
    PYGMENTS_AVAILABLE=True
except Exception:
    PYGMENTS_AVAILABLE=False

LANGUAGES=["Plain Text", "Python", "Bash", "JavaScript", "HTML", "CSS", "JSON", "Markdown", "C", "C++", "Go", "Rust", "SQL"]

LANGUAGE_ALIASES={
    "Plain Text": None,
    "Python": "python",
    "Bash": "bash",
    "JavaScript": "javascript",
    "HTML": "html",
    "CSS": "css",
    "JSON": "json",
    "Markdown": "markdown",
    "C": "c",
    "C++": "cpp",
    "Go": "go",
    "Rust": "rust",
    "SQL": "sql"
}

EXTENSION_MAP={
    ".py": "Python", ".pyw": "Python", ".pyi": "Python",
    ".sh": "Bash", ".bash": "Bash", ".zsh": "Bash",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".html": "HTML", ".htm": "HTML", ".xhtml": "HTML",
    ".css": "CSS", ".scss": "CSS",
    ".json": "JSON", ".jsonc": "JSON",
    ".md": "Markdown", ".markdown": "Markdown", ".mdown": "Markdown",
    ".c": "C", ".h": "C",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++", ".hh": "C++", ".hxx": "C++",
    ".go": "Go",
    ".rs": "Rust",
    ".sql": "SQL"
}


def detect_language(path=None, text=""):
    if path:
        suffix=Path(str(path)).suffix.lower()
        if suffix in EXTENSION_MAP:
            return EXTENSION_MAP[suffix]
        name=Path(str(path)).name.lower()
        if name in ("makefile", "dockerfile"):
            return "Bash"
    if text:
        first_line=text.splitlines()[0] if text.splitlines() else ""
        if first_line.startswith("#!"):
            lowered=first_line.lower()
            if "python" in lowered:
                return "Python"
            if "bash" in lowered or "/sh" in lowered or "zsh" in lowered:
                return "Bash"
            if "node" in lowered:
                return "JavaScript"
    return "Plain Text"


class PygmentsHighlighter(QSyntaxHighlighter):
    def __init__(self, document, language="Plain Text", palette=None):
        super().__init__(document)
        self.language=language or "Plain Text"
        self.palette=palette or {}
        self.lexer=None
        self._cache_rev=-1
        self._cache_text=None
        self._spans=[]
        self._formats={}
        self._cache_valid=False
        self._init_lexer()

    def _init_lexer(self):
        self.lexer=None
        if not PYGMENTS_AVAILABLE:
            return
        alias=LANGUAGE_ALIASES.get(self.language)
        if not alias:
            return
        try:
            self.lexer=get_lexer_by_name(alias, stripnl=False, ensurenl=False)
        except Exception:
            self.lexer=None

    def set_language(self, language):
        self.language=language or "Plain Text"
        self._init_lexer()
        self._cache_valid=False
        self._cache_rev=-1
        self._formats={}
        self.rehighlight()

    def set_palette(self, palette):
        self.palette=palette or {}
        self._formats={}
        self._cache_valid=False
        self._cache_rev=-1
        self.rehighlight()

    def _format_for_token(self, ttype):
        colors=self.palette.get("syntax", {})
        if not colors:
            return None
        key=None
        bold=False
        italic=False
        if ttype in Error:
            key="error"
        elif ttype in Comment:
            key="comment"
            italic=True
        elif ttype in Keyword:
            key="keyword"
        elif ttype in Name.Builtin:
            key="builtin"
        elif ttype in Name.Function:
            key="function"
        elif ttype in Name.Class:
            key="classname"
        elif ttype in Name.Decorator:
            key="decorator"
        elif ttype in Name.Tag:
            key="tag"
        elif ttype in Name.Attribute:
            key="attribute"
        elif ttype in String:
            key="string"
        elif ttype in Number:
            key="number"
        elif ttype in Operator:
            key="operator"
        elif ttype in Punctuation:
            key="punctuation"
        elif ttype in Generic.Heading or ttype in Generic.Subheading:
            key="heading"
            bold=True
        elif ttype in Generic.Inserted:
            key="inserted"
        elif ttype in Generic.Deleted:
            key="deleted"
        elif ttype in Generic.Prompt or ttype in Generic.Output:
            key="text"
        elif ttype in Token.Text:
            return None
        elif ttype in Token:
            return None
        if key is None:
            return None
        color=colors.get(key)
        if not color:
            return None
        cache_key=f"{key}:{color}:{bold}:{italic}"
        fmt=self._formats.get(cache_key)
        if fmt is None:
            fmt=QTextCharFormat()
            fmt.setForeground(QColor(color))
            if bold:
                fmt.setFontWeight(QFont.Weight.DemiBold)
            if italic:
                fmt.setFontItalic(True)
            self._formats[cache_key]=fmt
        return fmt

    def _ensure_spans(self):
        document=self.document()
        try:
            revision=document.revision()
        except Exception:
            revision=hash(document.toPlainText())
        if self._cache_valid and revision==self._cache_rev:
            return
        self._cache_rev=revision
        self._cache_valid=True
        self._spans=[]
        if self.lexer is None:
            return
        text=document.toPlainText()
        self._cache_text=text
        if not text:
            return
        spans=[]
        try:
            tokens=self.lexer.get_tokens_unprocessed(text)
            total=len(text)
            for index, ttype, value in tokens:
                if not value:
                    continue
                fmt=self._format_for_token(ttype)
                if fmt is None:
                    continue
                start=max(0, index)
                end=min(total, index+len(value))
                if end<=start:
                    continue
                if spans and spans[-1][1]==start and spans[-1][2] is fmt:
                    spans[-1]=(spans[-1][0], end, fmt)
                else:
                    spans.append((start, end, fmt))
        except Exception:
            spans=[]
        self._spans=spans

    def highlightBlock(self, text):
        if self.lexer is None or not text:
            return
        self._ensure_spans()
        if not self._spans:
            return
        block_pos=self.currentBlock().position()
        block_end=block_pos+len(text)
        for start, end, fmt in self._spans:
            if end<=block_pos:
                continue
            if start>=block_end:
                break
            local_start=max(start, block_pos)-block_pos
            local_end=min(end, block_end)-block_pos
            if local_end>local_start:
                self.setFormat(local_start, local_end-local_start, fmt)
