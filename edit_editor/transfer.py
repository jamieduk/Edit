"""Export / import of settings and skills, with optional PIN (password) encryption.

Two scopes are supported:

``"all"``
    Every settings section in ``config.json`` (editor, toolbar, theme, spell
    check, AI, sandbox, TTS, audio, skills, ...).  The stored password hash and
    window geometry are never exported.

``"ai"``
    Only the AI related settings: ``ai``, ``sandbox``, ``skills`` and the
    security preferences (never the password hash).

A file bundle looks like this (plain)::

    {"format": "edit-editor-settings", "scope": "all", "encrypted": false, "data": {...}}

and like this (encrypted with a PIN)::

    {"format": "edit-editor-settings", "scope": "all", "encrypted": true,
     "crypto": {"kdf": "pbkdf2_hmac_sha256", ...}, "payload": {"ciphertext": ..., "tag": ...}}

Encryption reuses :mod:`edit_editor.secure`, so the PIN used to encrypt is the
exact PIN used to decrypt, and the PIN itself is verified by comparing PBKDF2
hashes before any data is decrypted.
"""

import copy
import json
import time
from pathlib import Path

from . import secure
from .skills import (
    merge_skills, normalise_skill, parse_skills_bundle, save_skill_file,
    skill_from_markdown, slugify
)

BUNDLE_FORMAT="edit-editor-settings"
BUNDLE_VERSION=1

AI_SECTIONS=("ai", "sandbox")
# "security" is handled explicitly: only the preferences are exported, never the
# salted password hash and never the encrypted blobs (they are the user's own
# secrets and are re-exported separately, still encrypted, when requested).
ALL_SECTION_EXCLUDE=("window", "security")
PASSWORD_KEY="password"
SECURITY_PREFS=("encrypt_exports", "password_hint")


class TransferError(Exception):
    """Raised when an import/export cannot be completed."""


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _strip_secrets(section, data):
    """Return a copy of ``data`` without stored password hashes."""
    clean=copy.deepcopy(data if isinstance(data, dict) else {})
    if section=="security":
        clean.pop(PASSWORD_KEY, None)
    return clean


def saved_password(config):
    """True when a settings password (PIN) is set locally.

    Only the salted hash is stored, so the password itself cannot be recovered
    here - the user is prompted for it and the typed password is verified
    against the stored hash before being used to encrypt.
    """
    return bool((config.data.get("security", {}) or {}).get("password"))


def security_prefs(config):
    security=config.data.get("security", {}) or {}
    return {key: security.get(key, "") for key in SECURITY_PREFS}


def collect_settings(config, scope="all"):
    """Collect a JSON-serialisable dict of settings for ``scope``."""
    data=config.data
    if scope=="ai":
        bundle={}
        for section in AI_SECTIONS:
            bundle[section]=_strip_secrets(section, data.get(section, {}))
        bundle["security_prefs"]={
            "encrypt_exports": bool((data.get("security", {}) or {}).get("encrypt_exports", False)),
            "password_hint": (data.get("security", {}) or {}).get("password_hint", "")
        }
        return bundle
    bundle={}
    for section, value in data.items():
        if section in ALL_SECTION_EXCLUDE:
            continue
        bundle[section]=copy.deepcopy(value)
    # Security preferences travel with the "all" scope too, but never the
    # salted password hash or the encrypted blobs.
    bundle["security_prefs"]=security_prefs(config)
    return bundle


def build_bundle(config, scope="all", password=None, include_skills=True):
    """Build an export bundle.  Encrypts the payload when ``password`` is given."""
    scope="ai" if scope=="ai" else "all"
    settings=collect_settings(config, scope)
    if not include_skills and scope=="all":
        settings.pop("skills", None)
    if not include_skills and scope=="ai":
        settings.get("ai", {}).pop("skills", None)
        settings.get("ai", {}).pop("disabled_skills", None)
    skills=[copy.deepcopy(skill) for skill in merge_skills(config)] if include_skills else []
    body={
        "scope": scope,
        "exported": _now(),
        "settings": settings,
        "skills": [
            {key: value for key, value in skill.items() if key in
             ("id", "name", "description", "instruction", "enabled", "builtin", "source", "filename", "body")}
            for skill in skills
        ]
    }
    if password:
        if not str(password).strip():
            raise TransferError("Enter a password (PIN) or leave it blank for an unencrypted export.")
        envelope=secure.encrypt_json(body, password)
        return {
            "format": BUNDLE_FORMAT,
            "version": BUNDLE_VERSION,
            "scope": scope,
            "encrypted": True,
            "exported": body["exported"],
            "crypto": envelope["crypto"],
            "payload": {
                "ciphertext": envelope["ciphertext"],
                "tag": envelope["tag"],
                "created": envelope["created"]
            }
        }
    return {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "scope": scope,
        "encrypted": False,
        "exported": body["exported"],
        "data": body
    }


def bundle_text(bundle):
    return json.dumps(bundle, indent=2, ensure_ascii=False)


def parse_bundle(text):
    """Parse bundle JSON, decrypting it when needed.

    Returns ``(bundle dict, body dict)`` where ``body`` is the decrypted core
    (``{"scope", "settings", "skills", ...}``).
    """
    if isinstance(text, dict):
        bundle=text
    else:
        try:
            bundle=json.loads(text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise TransferError("That file is not valid JSON: %s" % exc)
    if not isinstance(bundle, dict):
        raise TransferError("That file does not contain an Edit-Editor settings bundle.")
    if secure.is_envelope(bundle):
        raise TransferError("This file is an encrypted payload. Use Import with the matching password.")
    if bundle.get("format")!=BUNDLE_FORMAT:
        raise TransferError("That file is not an Edit-Editor settings bundle (missing %s marker)." % BUNDLE_FORMAT)
    if bundle.get("encrypted"):
        raise secure.PasswordRequired("This bundle is encrypted. Enter the password (PIN) used when it was exported.")
    body=bundle.get("data")
    if not isinstance(body, dict) or "settings" not in body:
        raise TransferError("The settings bundle is missing its data section.")
    return bundle, body


def decrypt_bundle(text, password):
    """Decrypt an encrypted bundle file with ``password``.

    Raises :class:`edit_editor.secure.PasswordRequired`, :class:`edit_editor.secure.WrongPassword`
    or :class:`TransferError`.
    """
    if isinstance(text, dict):
        bundle=text
    else:
        try:
            bundle=json.loads(text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise TransferError("That file is not valid JSON: %s" % exc)
    if not isinstance(bundle, dict):
        raise TransferError("That file does not contain an Edit-Editor settings bundle.")
    if bundle.get("format")!=BUNDLE_FORMAT:
        raise TransferError("That file is not an Edit-Editor settings bundle (missing %s marker)." % BUNDLE_FORMAT)
    if not bundle.get("encrypted"):
        return bundle, bundle.get("data") or {}
    crypto=bundle.get("crypto") or {}
    payload=bundle.get("payload") or {}
    envelope={
        "format": secure.ENVELOPE_FORMAT,
        "version": secure.ENVELOPE_VERSION,
        "crypto": crypto,
        "ciphertext": payload.get("ciphertext"),
        "tag": payload.get("tag")
    }
    body=secure.decrypt_json(envelope, password)
    if not isinstance(body, dict) or "settings" not in body:
        raise TransferError("The decrypted bundle is missing its data section.")
    return bundle, body


def bundle_is_encrypted(text):
    """True when the bundle text is encrypted and needs a password."""
    try:
        return secure.looks_encrypted(text)
    except Exception:
        return False


def describe_bundle(text):
    """Return a short human readable summary without decrypting anything."""
    try:
        raw=text if isinstance(text, dict) else json.loads(text)
    except Exception:
        return {"valid": False, "encrypted": False, "scope": "", "skills": 0, "sections": []}
    if not isinstance(raw, dict):
        return {"valid": False, "encrypted": False, "scope": "", "skills": 0, "sections": []}
    if raw.get("format")!=BUNDLE_FORMAT:
        return {"valid": False, "encrypted": False, "scope": "", "skills": 0, "sections": []}
    encrypted=bool(raw.get("encrypted"))
    info={
        "valid": True,
        "encrypted": encrypted,
        "scope": raw.get("scope", ""),
        "exported": raw.get("exported", ""),
        "skills": 0,
        "sections": []
    }
    if not encrypted:
        body=raw.get("data") or {}
        info["scope"]=body.get("scope", info["scope"])
        info["skills"]=len(body.get("skills") or [])
        settings=body.get("settings") or {}
        info["sections"]=sorted(settings.keys())
    return info


def apply_import(config, body, scope_override=None, library_path=None, include_skills=True):
    """Apply a (decrypted) bundle body to ``config``.

    The stored settings password hash is never overwritten by an import.
    Returns a summary dict describing what changed.
    """
    if not isinstance(body, dict):
        raise TransferError("Nothing to import.")
    scope=scope_override or body.get("scope") or "all"
    settings=copy.deepcopy(body.get("settings") or {})
    summary={"scope": scope, "sections": [], "skills": 0, "skill_files": 0}
    current_skills=merge_skills(config, library_path)
    stored_security=copy.deepcopy(config.data.get("security", {}) or {})

    if scope=="ai":
        for section in AI_SECTIONS:
            if section in settings and isinstance(settings[section], dict):
                merged=dict(config.data.get(section, {}) or {})
                merged.update(settings[section])
                config.data[section]=merged
                summary["sections"].append(section)
        prefs=settings.get("security_prefs")
        if isinstance(prefs, dict):
            security=config.data.setdefault("security", {})
            if "encrypt_exports" in prefs:
                security["encrypt_exports"]=bool(prefs["encrypt_exports"])
            if "password_hint" in prefs:
                security["password_hint"]=str(prefs["password_hint"] or "")
            summary["sections"].append("security_prefs")
        if not include_skills:
            settings.setdefault("settings", {})
    else:
        prefs=settings.get("security_prefs")
        for section, value in settings.items():
            if section in ALL_SECTION_EXCLUDE or section=="security_prefs":
                continue
            if isinstance(value, dict) and isinstance(config.data.get(section), dict):
                merged=dict(config.data.get(section) or {})
                merged.update(copy.deepcopy(value))
                config.data[section]=merged
            else:
                config.data[section]=copy.deepcopy(value)
            summary["sections"].append(section)
        if isinstance(prefs, dict):
            security=config.data.setdefault("security", {})
            for key, value in prefs.items():
                if key in SECURITY_PREFS:
                    security[key]=value
            summary["sections"].append("security_prefs")

    skills_in=body.get("skills") if include_skills else None
    if include_skills and isinstance(skills_in, list) and skills_in:
        merged_skills=_merge_skill_lists(current_skills, skills_in)
        config.data.setdefault("ai", {})["skills"]=merged_skills
        config.data["ai"]["disabled_skills"]=[
            skill["id"] for skill in merged_skills if not skill.get("enabled", True)
        ]
        summary["skills"]=len(skills_in)
        for skill in merged_skills:
            if skill.get("filename"):
                try:
                    save_skill_file(skill, library_path)
                    summary["skill_files"]+=1
                except OSError:
                    pass

    # Never let an import replace the locally stored password hash.
    if stored_security.get(PASSWORD_KEY):
        config.data.setdefault("security", {})[PASSWORD_KEY]=stored_security[PASSWORD_KEY]
    else:
        config.data.setdefault("security", {}).pop(PASSWORD_KEY, None)
    config.save()
    return summary


def _merge_skill_lists(current, incoming):
    """Merge imported skills over existing ones, keeping ids unique and stable."""
    merged=[copy.deepcopy(skill) for skill in current]
    by_id={skill["id"]: index for index, skill in enumerate(merged)}
    by_name={str(skill.get("name", "")).strip().lower(): index for index, skill in enumerate(merged)}
    for index, raw in enumerate(incoming):
        skill=normalise_skill(raw, index)
        if skill is None:
            continue
        existing=None
        if skill["id"] in by_id:
            existing=by_id[skill["id"]]
        elif skill["name"].strip().lower() in by_name:
            existing=by_name[skill["name"].strip().lower()]
        if existing is not None:
            previous=merged[existing]
            filename=skill.get("filename") or previous.get("filename") or ""
            merged[existing]={**previous, **skill, "id": previous["id"], "filename": filename,
                              "builtin": bool(previous.get("builtin", False))}
            by_id[merged[existing]["id"]]=existing
            by_name[str(merged[existing].get("name", "")).strip().lower()]=existing
        else:
            used=set(by_id.keys())
            candidate=skill["id"]
            suffix=2
            while candidate in used:
                candidate="%s_%d" % (skill["id"], suffix)
                suffix += 1
            skill["id"]=candidate
            merged.append(skill)
            by_id[skill["id"]]=len(merged)-1
            by_name[str(skill.get("name", "")).strip().lower()]=len(merged)-1
    return merged


# --------------------------------------------------------------------------- #
# Skills only export / import
# --------------------------------------------------------------------------- #
def skills_export_json(config, password=None):
    """Export the skill list as a JSON bundle (optionally encrypted)."""
    skills=[
        {key: value for key, value in skill.items() if key in
         ("id", "name", "description", "instruction", "enabled", "builtin", "source", "filename", "body")}
        for skill in merge_skills(config)
    ]
    body={"scope": "skills", "exported": _now(), "settings": {}, "skills": skills}
    if password:
        envelope=secure.encrypt_json(body, password)
        return {
            "format": BUNDLE_FORMAT, "version": BUNDLE_VERSION, "scope": "skills",
            "encrypted": True, "exported": body["exported"],
            "crypto": envelope["crypto"],
            "payload": {"ciphertext": envelope["ciphertext"], "tag": envelope["tag"], "created": envelope["created"]}
        }
    return {
        "format": BUNDLE_FORMAT, "version": BUNDLE_VERSION, "scope": "skills",
        "encrypted": False, "exported": body["exported"], "data": body
    }


def import_skills_text(config, text, password=None, library_path=None):
    """Import skills from a JSON bundle or a readme.md style skill document."""
    text=(text or "").strip()
    if not text:
        raise TransferError("The file is empty.")
    skills=[]
    encrypted=False
    raw=None
    if text.lstrip().startswith("{"):
        raw=text
        info=describe_bundle(text)
        if not info["valid"]:
            raise TransferError("That JSON file is not an Edit-Editor skills bundle.")
        encrypted=info["encrypted"]
        bundle, body=decrypt_bundle(text, password)
        skills=[skill for skill in (body.get("skills") or []) if isinstance(skill, dict)]
        scope=body.get("scope") or bundle.get("scope") or ""
        if scope in ("all", "ai") and body.get("skills") is None:
            skills=merge_skills(config, library_path)
    else:
        skills=parse_skills_bundle(text)
    if not skills:
        skill=skill_from_markdown(text)
        if skill.get("instruction"):
            skills=[skill]
    if not skills:
        raise TransferError("No skills were found in that file.")
    normalised=[]
    for index, raw_skill in enumerate(skills):
        skill=normalise_skill(raw_skill, index)
        if skill is not None:
            normalised.append(skill)
    summary=apply_import(
        config, {"scope": "skills", "settings": {}, "skills": normalised},
        scope_override="skills", library_path=library_path, include_skills=True
    )
    summary["encrypted"]=encrypted
    return summary


def save_text(path, text):
    path=Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


def read_text(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def suggested_filename(scope="all", encrypted=False):
    stamp=time.strftime("%Y%m%d-%H%M%S")
    suffix="enc" if encrypted else "json"
    name="edit-editor-%s-settings" % ("ai" if scope=="ai" else "all")
    return "%s-%s.%s" % (name, stamp, suffix)


def skill_filename(skill):
    name=slugify(skill.get("name") or skill.get("id") or "skill")
    return "%s.md" % name
