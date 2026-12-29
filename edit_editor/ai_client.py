import re

import requests
from PyQt6.QtCore import QThread, pyqtSignal

from .config import DEFAULT_AI_BASE

DEFAULT_SYSTEM_PROMPT=(
    "You are Edit-Editor AI, an expert coding and writing assistant embedded in a desktop text editor. "
    "Be concise, accurate, and helpful. When providing code, use fenced code blocks and mention the language."
)

_SECRET_PATTERNS=[
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL), "***REDACTED_PRIVATE_KEY***"),
    (re.compile(r"(?i)\b(api[_-]?key|apikey|client[_-]?secret|access[_-]?token|auth[_-]?token|refresh[_-]?token|secret|token|password|passwd|pwd)\b(\s*[:=]\s*)([\"']?)([^\s\"'`,;]{4,})\3"), lambda m: "%s%s***REDACTED***" % (m.group(1), m.group(2))),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]{8,}=*"), "Bearer ***REDACTED***"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{10,}\b"), "***REDACTED_KEY***"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "***REDACTED_TOKEN***"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "***REDACTED_KEY***"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "***REDACTED_TOKEN***"),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@]+):([^/\s@]+)@"), lambda m: "%s%s:***REDACTED***@" % (m.group(1), m.group(2)))
]


def redact_secrets(text):
    if not text:
        return text, 0
    total=0
    result=text
    for pattern, replacement in _SECRET_PATTERNS:
        if callable(replacement):
            result, count=pattern.subn(replacement, result)
        else:
            result, count=pattern.subn(replacement, result)
        total+=count
    return result, total


def normalize_base(base):
    value=(base or "").strip() or DEFAULT_AI_BASE
    value=value.rstrip("/")
    if value.endswith("/chat/completions"):
        value=value[:-len("/chat/completions")]
    if value.endswith("/models"):
        value=value[:-len("/models")]
    return value


def chat_url(base):
    return normalize_base(base)+"/chat/completions"


def models_url(base):
    return normalize_base(base)+"/models"


def transcription_url(base):
    return normalize_base(base)+"/audio/transcriptions"


def build_headers(api_key, user_agent, session_id):
    headers={
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": (user_agent or "").strip() or "Edit-Editor/1.0 (PyQt6; cross-platform)",
        "x-opencode-session": (session_id or "").strip() or "edit-editor-session"
    }
    key=(api_key or "").strip()
    if key:
        headers["Authorization"]="Bearer "+key
    return headers


def _parse_error(response):
    message=""
    try:
        data=response.json()
        if isinstance(data, dict):
            error=data.get("error")
            if isinstance(error, dict):
                message=str(error.get("message") or error.get("code") or error)
            elif error:
                message=str(error)
            elif data.get("detail"):
                message=str(data.get("detail"))
            elif data.get("message"):
                message=str(data.get("message"))
    except Exception:
        pass
    if not message:
        message=(response.text or "").strip()[:600]
    return message or ("HTTP %s" % response.status_code)


def chat_completion_request(base, api_key, user_agent, session_id, payload, timeout=180):
    url=chat_url(base)
    headers=build_headers(api_key, user_agent, session_id)
    try:
        response=requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.exceptions.Timeout as exc:
        raise RuntimeError("Request timed out after %s seconds (%s)" % (timeout, exc))
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError("Could not connect to %s: %s" % (url, exc))
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("Request failed: %s" % exc)
    if response.status_code>=400:
        raise RuntimeError("API error %s: %s" % (response.status_code, _parse_error(response)))
    try:
        data=response.json()
    except Exception as exc:
        raise RuntimeError("API returned invalid JSON: %s" % exc)
    if not isinstance(data, dict):
        raise RuntimeError("API returned an unexpected response")
    if "error" in data and "choices" not in data:
        error=data.get("error")
        if isinstance(error, dict):
            message=error.get("message") or str(error)
        else:
            message=str(error)
        raise RuntimeError("API error: %s" % message)
    return data


def fetch_models_request(base, api_key, user_agent, session_id, timeout=30):
    url=models_url(base)
    headers=build_headers(api_key, user_agent, session_id)
    try:
        response=requests.get(url, headers=headers, timeout=timeout)
    except requests.exceptions.Timeout:
        raise RuntimeError("Fetching models timed out")
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError("Could not connect to %s: %s" % (url, exc))
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("Request failed: %s" % exc)
    if response.status_code>=400:
        raise RuntimeError("API error %s: %s" % (response.status_code, _parse_error(response)))
    try:
        data=response.json()
    except Exception as exc:
        raise RuntimeError("API returned invalid JSON: %s" % exc)
    entries=[]
    if isinstance(data, dict):
        for key in ("data", "models", "result"):
            value=data.get(key)
            if isinstance(value, list):
                entries=value
                break
    elif isinstance(data, list):
        entries=data
    ids=[]
    for entry in entries:
        model_id=None
        if isinstance(entry, str):
            model_id=entry
        elif isinstance(entry, dict):
            model_id=entry.get("id") or entry.get("name") or entry.get("model")
        if model_id and isinstance(model_id, str):
            ids.append(model_id)
    seen=set()
    unique=[]
    for model_id in sorted(ids):
        if model_id not in seen:
            seen.add(model_id)
            unique.append(model_id)
    if not unique:
        raise RuntimeError("No models returned by the API")
    return unique


_ACTIVE_WORKERS=set()


def start_worker(worker):
    _ACTIVE_WORKERS.add(worker)

    def cleanup():
        _ACTIVE_WORKERS.discard(worker)

    worker.finished.connect(cleanup)
    worker.finished.connect(worker.deleteLater)
    worker.start()
    return worker


class APIWorker(QThread):
    succeeded=pyqtSignal(object)
    failed=pyqtSignal(str)

    def __init__(self, fn, args=None, kwargs=None, parent=None):
        super().__init__(parent)
        self.fn=fn
        self.args=tuple(args or ())
        self.kwargs=dict(kwargs or {})

    def run(self):
        try:
            result=self.fn(*self.args, **self.kwargs)
            self.succeeded.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))
