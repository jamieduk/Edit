"""Skills: built-in prompt presets plus user supplied readme.md style skill files.

A skill file is a markdown (readme.md style) document::

    ---
    name: Release Notes Writer
    description: Turn a list of commits into user facing release notes.
    ---

    # Release Notes Writer

    You are a technical writer. Given the following changes, write ...

The YAML-ish front matter is optional.  When it is missing the skill name is
taken from the first markdown heading (or the file name), and the whole body is
used as the instruction.  Skills can be disabled (kept but not sent to the AI),
renamed, edited, uploaded from disk, exported and imported.
"""

import copy
import json
import os
import re
import uuid
from pathlib import Path

from .config import PROJECT_ROOT

SKILLS_LIBRARY_DIR=PROJECT_ROOT / "skills"

BUILTIN_SKILLS=[
    {
        "id": "explain",
        "name": "Explain Code",
        "description": "Explain what the selected code or document does, step by step.",
        "instruction": "Explain the following text/code clearly and concisely. Cover its purpose, structure, important logic, and any non-obvious details."
    },
    {
        "id": "review",
        "name": "Code Review",
        "description": "Review code for bugs, security issues, performance, and readability.",
        "instruction": "Review the following code like a senior engineer. Identify bugs, security issues, edge cases, performance problems and readability improvements. Give specific, actionable fixes."
    },
    {
        "id": "refactor",
        "name": "Refactor",
        "description": "Suggest a cleaner, safer refactoring.",
        "instruction": "Refactor the following code for clarity, maintainability and correctness while preserving behavior. Return the improved code in fenced blocks and explain the main changes."
    },
    {
        "id": "tests",
        "name": "Add Tests",
        "description": "Generate unit tests for the code.",
        "instruction": "Write thorough automated tests for the following code, covering normal cases, edge cases and errors. Return the test code in fenced blocks and explain how to run them."
    },
    {
        "id": "fix",
        "name": "Fix Bug",
        "description": "Diagnose and fix a bug in the code.",
        "instruction": "Find and fix the bug in the following code. Explain the root cause, provide the corrected code, and mention how to verify the fix."
    },
    {
        "id": "document",
        "name": "Document",
        "description": "Add clear documentation or docstrings.",
        "instruction": "Add clear, useful documentation and comments to the following code. Keep it accurate and concise, and return the documented code."
    },
    {
        "id": "summarize",
        "name": "Summarize",
        "description": "Summarize the selected text or document.",
        "instruction": "Summarize the following text concisely, highlighting the key points, decisions and any action items."
    },
    {
        "id": "improve_writing",
        "name": "Improve Writing",
        "description": "Improve grammar, clarity and tone of prose.",
        "instruction": "Improve the following writing for clarity, grammar, flow and tone while preserving the original meaning. Return the revised text and briefly list the main edits."
    }
]

SKILL_EXTENSIONS=(".md", ".markdown", ".txt", ".skill")

_FRONT_MATTER_RE=re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_HEADING_RE=re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
_FENCE_RE=re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.DOTALL | re.MULTILINE)


def slugify(text, fallback="skill"):
    """Return a filesystem and config safe identifier for ``text``."""
    base=re.sub(r"[^a-zA-Z0-9]+", "_", str(text or "").strip().lower()).strip("_")
    base=re.sub(r"_{2,}", "_", base)
    if not base:
        base=fallback
    if base[0].isdigit():
        base="skill_"+base
    return base[:64]


def _strip_fences(text):
    return _FENCE_RE.sub("", text or "")


def parse_front_matter(text):
    """Split a skill file into (metadata dict, body text).

    Supports ``key: value`` pairs, quoted values, ``key: [a, b]`` lists and
    simple multi-line ``|`` / ``>`` blocks.  YAML libraries are not required.
    """
    raw=(text or "").replace("\r\n", "\n").replace("\r", "\n")
    match=_FRONT_MATTER_RE.match(raw)
    if not match:
        return {}, raw.strip("\n")
    meta={}
    current_key=None
    current_mode=None
    buffer=[]
    for line in match.group(1).split("\n"):
        if current_key is not None and (line.startswith(" ") or line.startswith("\t")):
            buffer.append(line.strip())
            continue
        if current_key is not None:
            joined=(" " if current_mode=="fold" else "\n").join(buffer).strip()
            meta[current_key]=joined
            current_key=None
            current_mode=None
            buffer=[]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _sep, value=line.partition(":")
        key=key.strip().lower().replace(" ", "_").replace("-", "_")
        value=value.strip()
        if value in ("|", "|-", "|+", ">"):
            current_key=key
            current_mode="fold" if value.startswith(">") else "literal"
            buffer=[]
            continue
        if value.startswith("[") and value.endswith("]"):
            inner=value[1:-1].strip()
            meta[key]=[item.strip().strip("'\"") for item in inner.split(",") if item.strip()]
            continue
        if len(value)>=2 and value[0]==value[-1] and value[0] in "'\"":
            value=value[1:-1]
        if value.lower() in ("true", "yes", "on"):
            meta[key]=True
        elif value.lower() in ("false", "no", "off"):
            meta[key]=False
        else:
            meta[key]=value
    if current_key is not None:
        joined=(" " if current_mode=="fold" else "\n").join(buffer).strip()
        meta[current_key]=joined
    return meta, raw[match.end():].strip("\n")


def _clean_instruction(body):
    """Drop a leading title heading and normalise whitespace for prompt use."""
    text=(body or "").strip("\n")
    if not text:
        return ""
    lines=text.split("\n")
    index=0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index < len(lines):
        heading=lines[index].strip()
        if re.match(r"^[ \t]{0,3}#{1,6}[ \t]+", heading):
            index += 1
    kept=lines[index:]
    return "\n".join(kept).strip("\n")


def skill_from_markdown(text, fallback_name="", skill_id=None, source_path=None):
    """Build a skill dict from readme.md style text."""
    meta, body=parse_front_matter(text)
    cleaned=_clean_instruction(body)
    name=str(meta.get("name") or meta.get("title") or "").strip()
    if not name:
        heading=_HEADING_RE.search(_strip_fences(body))
        if heading:
            name=heading.group(1).strip()
    if not name:
        raw_name=fallback_name or (Path(source_path).stem if source_path else "")
        name=raw_name.replace("_", " ").replace("-", " ").strip().title() or "Untitled Skill"
    description=str(meta.get("description") or meta.get("summary") or "").strip()
    if not description:
        for block in re.split(r"\n\s*\n", cleaned):
            line=block.strip().split("\n")[0].strip()
            if line and not line.startswith("#"):
                description=re.sub(r"\s+", " ", line)[:200]
                break
    instruction=cleaned or str(meta.get("instruction") or "").strip()
    if not instruction:
        instruction=description or "Apply the %s skill to the following content." % name
    disabled=meta.get("disabled")
    enabled=True
    if isinstance(disabled, bool):
        enabled=not disabled
    elif isinstance(disabled, str) and disabled.strip():
        enabled=disabled.strip().lower() not in ("true", "yes", "1", "on")
    if isinstance(meta.get("enabled"), bool):
        enabled=bool(meta["enabled"])
    return {
        "id": skill_id or slugify(name, "skill"),
        "name": name,
        "description": description,
        "instruction": instruction,
        "enabled": enabled,
        "builtin": False,
        "source": "user",
        "filename": Path(source_path).name if source_path else "",
        "body": body.strip("\n")
    }


def skill_to_markdown(skill):
    """Serialise a skill dict back to readme.md style text."""
    name=str(skill.get("name") or skill.get("id") or "Untitled Skill").strip() or "Untitled Skill"
    description=str(skill.get("description") or "").strip()
    instruction=str(skill.get("instruction") or skill.get("body") or "").strip()
    lines=["---", "name: %s" % name.replace("\n", " ")]
    if description:
        lines.append("description: %s" % description.replace("\n", " "))
    lines.append("enabled: %s" % ("true" if skill.get("enabled", True) else "false"))
    lines.append("id: %s" % (skill.get("id") or slugify(name)))
    lines.append("---")
    lines.append("")
    lines.append("# %s" % name)
    lines.append("")
    lines.append(instruction)
    lines.append("")
    return "\n".join(lines)


def normalise_skill(entry, index=0):
    """Return a clean skill dict (never raises) from arbitrary input."""
    if not isinstance(entry, dict):
        return None
    name=str(entry.get("name") or entry.get("title") or "").strip()
    skill_id=slugify(entry.get("id") or name or "skill_%d" % index, "skill_%d" % index)
    instruction=str(entry.get("instruction") or entry.get("body") or entry.get("prompt") or "").strip()
    description=str(entry.get("description") or "").strip()
    if not name and not instruction:
        return None
    if not name:
        name=skill_id.replace("_", " ").title()
    if not instruction:
        instruction=description
    if not description:
        description=re.sub(r"\s+", " ", instruction)[:200]
    enabled=True
    raw_enabled=entry.get("enabled")
    if isinstance(raw_enabled, bool):
        enabled=raw_enabled
    elif isinstance(raw_enabled, str):
        enabled=raw_enabled.strip().lower() not in ("false", "0", "no", "off", "disabled")
    elif entry.get("disabled") is not None:
        enabled=not bool(entry.get("disabled"))
    return {
        "id": skill_id,
        "name": name,
        "description": description,
        "instruction": instruction,
        "enabled": enabled,
        "builtin": bool(entry.get("builtin", False)),
        "source": str(entry.get("source") or ("builtin" if entry.get("builtin") else "user")),
        "filename": str(entry.get("filename") or ""),
        "body": str(entry.get("body") or "")
    }


def default_builtin_entries(disabled_ids=None):
    disabled_ids=set(disabled_ids or [])
    entries=[]
    for skill in BUILTIN_SKILLS:
        entry=copy.deepcopy(skill)
        entry.update({"enabled": skill["id"] not in disabled_ids, "builtin": True, "source": "builtin", "filename": "", "body": ""})
        entries.append(entry)
    return entries


def library_dir():
    """Folder where uploaded skill markdown files are kept."""
    return SKILLS_LIBRARY_DIR


def _unique_id(skill_id, used):
    candidate=skill_id or "skill"
    suffix=2
    while candidate in used:
        candidate="%s_%d" % (skill_id, suffix)
        suffix += 1
    used.add(candidate)
    return candidate


def load_user_skills(library_path=None):
    """Load skill markdown files from the library folder (never raises)."""
    folder=Path(library_path) if library_path else library_dir()
    skills=[]
    used=set()
    if not folder.is_dir():
        return skills
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in SKILL_EXTENSIONS:
            continue
        try:
            text=path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        skill=skill_from_markdown(text, fallback_name=path.stem, source_path=path)
        skill["id"]=_unique_id(skill["id"], used)
        skills.append(skill)
    return skills


def save_skill_file(skill, library_path=None):
    """Write a skill to the library folder and return the file path."""
    folder=Path(library_path) if library_path else library_dir()
    folder.mkdir(parents=True, exist_ok=True)
    filename=str(skill.get("filename") or "").strip()
    if not filename:
        filename="%s.md" % slugify(skill.get("name") or skill.get("id") or "skill")
    filename=Path(filename).name
    if Path(filename).suffix.lower() not in SKILL_EXTENSIONS:
        filename += ".md"
    path=folder / filename
    path.write_text(skill_to_markdown(skill), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def remove_skill_file(filename, library_path=None):
    """Delete a skill markdown file from the library folder."""
    if not filename:
        return False
    folder=Path(library_path) if library_path else library_dir()
    path=folder / Path(str(filename)).name
    try:
        if path.is_file():
            path.unlink()
            return True
    except OSError:
        pass
    return False


def merge_skills(config, library_path=None):
    """Combine configured skills, built-ins and library files into one list."""
    ai=config.data.get("ai", {}) if hasattr(config, "data") else {}
    stored=ai.get("skills")
    disabled=ai.get("disabled_skills") or []
    entries=[]
    used=set()
    if isinstance(stored, list) and stored:
        for index, item in enumerate(stored):
            skill=normalise_skill(item, index)
            if skill is None:
                continue
            skill["id"]=_unique_id(skill["id"], used)
            entries.append(skill)
    else:
        for skill in default_builtin_entries(disabled):
            skill["id"]=_unique_id(skill["id"], used)
            entries.append(skill)
    known_names={skill.get("filename") for skill in entries if skill.get("filename")}
    for skill in load_user_skills(library_path):
        if skill.get("filename") and skill["filename"] in known_names:
            continue
        skill["id"]=_unique_id(skill["id"], used)
        entries.append(skill)
    return entries


def resolve_skill(config, skill_id):
    """Look up a single skill by id from the merged list."""
    if not skill_id:
        return None
    for skill in merge_skills(config):
        if skill["id"]==skill_id:
            return skill
    return None


def enabled_skills(config):
    return [skill for skill in merge_skills(config) if skill.get("enabled", True)]


def skills_payload(config):
    """Return a JSON-serialisable snapshot of every skill (for export)."""
    entries=[]
    for index, skill in enumerate(merge_skills(config)):
        entry=copy.deepcopy(skill)
        entry.setdefault("id", "skill_%d" % index)
        entries.append(entry)
    return entries


def skills_to_markdown_bundle(config):
    """Render every skill as one combined markdown document."""
    parts=["# Edit-Editor Skills", ""]
    for skill in merge_skills(config):
        parts.append("<!-- skill: %s%s -->" % (skill.get("id"), "" if skill.get("enabled", True) else " (disabled)"))
        parts.append(skill_to_markdown(skill).strip())
        parts.append("")
    return "\n".join(parts)


def parse_skills_bundle(text):
    """Parse a combined markdown bundle produced by ``skills_to_markdown_bundle``.

    Falls back to treating the text as a single skill document.
    """
    raw=(text or "").replace("\r\n", "\n")
    chunks=re.split(r"^<!--\s*skill:.*?-->\s*$", raw, flags=re.MULTILINE)
    skills=[]
    for chunk in chunks:
        chunk=chunk.strip("\n")
        if not chunk or chunk.lstrip().startswith("# Edit-Editor Skills"):
            chunk=re.sub(r"\A#\s+Edit-Editor Skills\s*\n", "", chunk).strip("\n")
        if "---" not in chunk and "name:" not in chunk:
            continue
        skill=skill_from_markdown(chunk)
        if skill.get("instruction"):
            skills.append(skill)
    if not skills:
        skill=skill_from_markdown(raw)
        if skill.get("instruction"):
            skills.append(skill)
    return skills


class SkillStore:
    """Runtime, reactively rebuilt view of the currently available skills."""

    def __init__(self, config, library_path=None):
        self.config=config
        self.library_path=library_path
        self._skills=[]
        self.reload()

    def reload(self):
        self._skills=merge_skills(self.config, self.library_path)
        return self._skills

    @property
    def skills(self):
        return list(self._skills)

    def enabled(self):
        return [skill for skill in self._skills if skill.get("enabled", True)]

    def get(self, skill_id):
        if not skill_id:
            return None
        for skill in self._skills:
            if skill["id"]==skill_id:
                return skill
        return None

    def markdown_text(self):
        return skills_to_markdown_bundle(self.config)


# Module level default store used when no config is available.
SKILLS=copy.deepcopy(BUILTIN_SKILLS)
for _skill in SKILLS:
    _skill["enabled"]=True
    _skill["builtin"]=True
    _skill["source"]="builtin"
    _skill["filename"]=""
    _skill["body"]=""


def get_skill(skill_id):
    """Look up a built-in skill (kept for backwards compatibility)."""
    for skill in SKILLS:
        if skill["id"]==skill_id:
            return skill
    return None
