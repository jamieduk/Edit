import copy
import json
import os
import tempfile
import uuid
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

DEFAULT_AI_BASE="https://opencode.ai/inference/go/openai/v1"
PROJECT_ROOT=Path(__file__).resolve().parent.parent
CONFIG_PATH=Path(os.environ.get("EDIT_EDITOR_CONFIG", str(PROJECT_ROOT/"config.json")))

DEFAULT_ALLOWLIST=[
    "python", "python3", "py", "pytest", "node", "npm", "npx", "go", "cargo", "rustc",
    "gcc", "g++", "cc", "clang", "make", "cmake", "bash", "sh", "zsh", "ls", "dir",
    "cat", "type", "head", "tail", "grep", "find", "echo", "printf", "pwd", "cd",
    "git", "java", "javac", "php", "ruby", "perl", "dotnet", "ruff", "black", "mypy",
    "eslint", "tsc", "true", "false", "test", "uname", "wc", "sort", "diff", "sed",
    "awk", "touch", "mkdir"
]

DEFAULT_BLOCKLIST=[
    r"\bsudo\b",
    r"\bsu\s",
    r"\bmkfs(\.|\s)",
    r"\bdd\s+if=",
    r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+/(?:\s|$)",
    r"\brm\s+-[a-zA-Z]*f[a-zA-Z]*r[a-zA-Z]*\s+/(?:\s|$)",
    r"(curl|wget)[^|;]*\|\s*(sh|bash|zsh|python|python3|node)\b",
    r"\b(shutdown|reboot|poweroff|halt|Restart-Computer|Stop-Computer)\b",
    r"\bchmod\s+(-R\s+)?777\s+/",
    r":\(\)\s*\{",
    r"\bformat\s+[a-zA-Z]:",
    r"\bdel\s+/[sq]",
    r">\s*/dev/sd",
    r"\bkillall\s+-9\b",
    r"\bInvoke-Expression\b",
    r"\brm\s+-rf\s+~(?:\s|/|$)",
    r"\b(shutdown|reboot|poweroff)\b",
    r"\bnet\s+user\b",
    r"\breg\s+delete\b"
]

DEFAULT_SANDBOX={
    "timeout": 15,
    "output_cap": 20000,
    "workdir_mode": "project",
    "temp_dir": str(Path(tempfile.gettempdir())/"edit-editor-sandbox"),
    "allowlist_enabled": True,
    "allowlist": list(DEFAULT_ALLOWLIST),
    "blocklist": list(DEFAULT_BLOCKLIST),
    "whitelist": [],
    "test_command": "pytest -q",
    "test_timeout": 120
}

DEFAULT_AI={
    "api_base": DEFAULT_AI_BASE,
    "api_key": "",
    "model": "",
    "user_agent": "Edit-Editor/1.0 (PyQt6; cross-platform)",
    "session_id": "",
    "agent_mode": False,
    "mode": "chat",
    "redact_secrets": True,
    "temperature": 0.2,
    "max_tokens": 0,
    "agent_max_steps": 50,
    "unlimited_steps": False,
    "auto_grant_permissions": False,
    "workspace": str(PROJECT_ROOT),
    "system_prompt_extra": "",
    "skills": [],
    "disabled_skills": [],
    "selected_skill": ""
}

# Security preferences.  "password" holds only a salted PBKDF2-HMAC-SHA256 hash
# of the settings password (see edit_editor/secure.py) - never the password.
DEFAULT_SECURITY={
    "password": None,
    "password_set": False,
    "password_hint": "",
    "encrypt_exports": False,
    "encrypted_blobs": {}
}

DEFAULT_CONFIG={
    "window": {"x": None, "y": None, "width": 1180, "height": 780, "maximized": False},
    "theme": "dark",
    "editor": {
        "font_family": "",
        "font_size": 11,
        "base_font_size": 11,
        "tab_width": 4,
        "insert_spaces": True,
        "auto_indent": True,
        "line_numbers": True,
        "word_wrap": False,
        "show_find_bar": True,
        "show_status_bar": True,
        "show_toolbar": True,
        "show_ai_pane": True
    },
    "toolbar": {
        "items": [
            "new", "open", "save", "find", "ai", "read_aloud", "tts_pause", "tts_stop",
            "voice", "upload_audio", "spellcheck", "center", "preferences"
        ]
    },
    "spellcheck": {"enabled": True, "language": "en", "custom_words": []},
    "ai": copy.deepcopy(DEFAULT_AI),
    "sandbox": copy.deepcopy(DEFAULT_SANDBOX),
    "security": copy.deepcopy(DEFAULT_SECURITY),
    "tts": {
        "engine": "pyttsx3",
        "voice": "",
        "rate": 175,
        "volume": 0.9,
        "piper_path": "",
        "piper_model": ""
    },
    "audio": {
        "engine": "faster-whisper",
        "faster_whisper_model": "base",
        "whisper_cpp_path": "",
        "whisper_cpp_model": "",
        "api_model": "whisper-1",
        "language": "",
        "max_seconds": 120,
        "sample_rate": 16000
    },
    "recent_files": [],
    "open_files": [],
    "recent": {
        "max_items": 15,
        "restore_on_start": True
    }
}


def deep_merge(base, override):
    result=copy.deepcopy(base)
    if not isinstance(override, dict):
        return result
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key]=deep_merge(result[key], value)
        else:
            result[key]=copy.deepcopy(value)
    return result


class Config(QObject):
    changed=pyqtSignal(str)

    def __init__(self, path=None, parent=None):
        super().__init__(parent)
        self.path=Path(path) if path else CONFIG_PATH
        self.data=copy.deepcopy(DEFAULT_CONFIG)
        self.load()
        if not self.data["ai"].get("session_id"):
            self.data["ai"]["session_id"]=str(uuid.uuid4())
            self.save()

    def load(self):
        try:
            if self.path.exists():
                raw=json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data=deep_merge(DEFAULT_CONFIG, raw)
        except Exception:
            self.data=copy.deepcopy(DEFAULT_CONFIG)

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp=self.path.with_suffix(self.path.suffix+".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        except Exception:
            pass

    def get(self, dotted, default=None):
        node=self.data
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node=node[part]
            else:
                return default
        return node

    def set(self, dotted, value, save=True, emit=True):
        parts=dotted.split(".")
        node=self.data
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part]={}
            node=node[part]
        node[parts[-1]]=value
        if save:
            self.save()
        if emit:
            self.changed.emit(parts[0])
        return value

    def update(self, mapping, save=True, emit=True):
        for key, value in mapping.items():
            self.set(key, value, save=False, emit=False)
        if save:
            self.save()
        if emit:
            for prefix in sorted({key.split(".")[0] for key in mapping}):
                self.changed.emit(prefix)

    # ---------------------------------------------------------------- vault ---
    def security(self):
        return self.data.setdefault("security", {})

    def password_record(self):
        return (self.data.get("security", {}) or {}).get("password")

    def has_password(self):
        return bool(self.password_record())

    def verify_password(self, password):
        from . import secure
        return secure.verify_password(password, self.password_record())

    def set_password(self, password, hint=None):
        """Store only the salted hash of ``password`` (never the password)."""
        from . import secure
        security=self.security()
        security["password"]=secure.hash_password(password)
        security["password_set"]=True
        if hint is not None:
            security["password_hint"]=str(hint)
        self.save()

    def clear_password(self):
        security=self.security()
        security["password"]=None
        security["password_set"]=False
        self.save()

    def encrypted_blobs(self):
        return self.security().setdefault("encrypted_blobs", {})

    def vault_get(self, key, password):
        """Decrypt and return the blob stored under ``key`` (None when absent)."""
        from . import secure
        envelope=self.encrypted_blobs().get(key)
        if not envelope:
            return None
        return secure.decrypt_json(envelope, password)

    def vault_set(self, key, value, password):
        """Encrypt ``value`` with ``password`` and store it under ``key``."""
        from . import secure
        self.encrypted_blobs()[key]=secure.encrypt_json(value, password)
        self.save()
        return self.encrypted_blobs()[key]

    def rotate_password(self, old_password, new_password):
        """Re-encrypt every stored blob with ``new_password``.

        Existing encrypted data is decrypted with the old password and
        re-encrypted with the new one, so nothing is lost or re-entered.
        Returns the number of blobs that were rotated.
        """
        from . import secure
        blobs=self.encrypted_blobs()
        rotated=0
        for key, envelope in list(blobs.items()):
            if not secure.is_envelope(envelope):
                continue
            blobs[key]=secure.reencrypt_envelope(envelope, old_password, new_password)
            rotated += 1
        self.set_password(new_password)
        return rotated

    def env_api_key(self):
        return os.environ.get("OPENCODE_API_KEY", "").strip()

    def effective_api_key(self):
        return self.env_api_key() or (self.data["ai"].get("api_key") or "").strip()

    def ensure_session_id(self):
        sid=self.data["ai"].get("session_id")
        if not sid:
            sid=str(uuid.uuid4())
            self.data["ai"]["session_id"]=sid
            self.save()
        return sid
