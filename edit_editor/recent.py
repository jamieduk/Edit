"""Recent files + restore-session helpers.

The recent list lives in ``config.json`` under ``recent_files`` (most recent
first).  The files that were open in tabs are stored under
``open_files`` so the next start can reload them (``restore_open_files``).
"""
from pathlib import Path

# How many entries the Recent Files list keeps.
MAX_RECENT=15

# Open files that are restored on start up never add to the recents list when
# they come back, so the ordering stays stable between runs.
_KEY="recent_files"
_OPEN_KEY="open_files"


def _norm(path):
    try:
        return str(Path(path).expanduser().resolve())
    except Exception:
        return str(path)


def recent_files(config):
    """Return the recent file list (most recent first, de-duplicated)."""
    raw=config.data.get(_KEY) or []
    result=[]
    seen=set()
    for item in raw:
        if not item:
            continue
        norm=_norm(item)
        if norm in seen:
            continue
        seen.add(norm)
        result.append(norm)
    return result


def add_recent_file(config, path, max_items=MAX_RECENT):
    """Move ``path`` to the front of the recent list and persist it."""
    if not path:
        return recent_files(config)
    norm=_norm(path)
    items=[item for item in recent_files(config) if item!=norm]
    items.insert(0, norm)
    items=items[:max(1, int(max_items or MAX_RECENT))]
    if config.data.get(_KEY)!=items:
        config.data[_KEY]=items
        config.save()
    return items


def remove_recent_file(config, path):
    """Remove ``path`` from the recent list and persist it."""
    norm=_norm(path)
    items=[item for item in recent_files(config) if item!=norm]
    if config.data.get(_KEY)!=items:
        config.data[_KEY]=items
        config.save()
    return items


def clear_recent_files(config):
    if config.data.get(_KEY):
        config.data[_KEY]=[]
        config.save()
    return []


def prune_recent_files(config):
    """Drop entries whose file no longer exists (keeps the list tidy)."""
    items=recent_files(config)
    kept=[item for item in items if Path(item).exists()]
    if kept!=items:
        config.data[_KEY]=kept
        config.save()
    return kept


# --------------------------------------------------------------------------- #
# Previously open files (session restore)
# --------------------------------------------------------------------------- #
def open_files(config):
    raw=config.data.get(_OPEN_KEY) or []
    result=[]
    seen=set()
    for item in raw:
        if not item:
            continue
        norm=_norm(item)
        if norm in seen:
            continue
        seen.add(norm)
        result.append(norm)
    return result


def set_open_files(config, paths):
    """Remember the files currently open in tabs (saved on exit and changes)."""
    result=[]
    seen=set()
    for item in paths or []:
        if not item:
            continue
        try:
            p=Path(item)
        except Exception:
            continue
        if not p.is_file():
            continue
        norm=_norm(item)
        if norm in seen:
            continue
        seen.add(norm)
        result.append(norm)
    if config.data.get(_OPEN_KEY)!=result:
        config.data[_OPEN_KEY]=result
        config.save()
    return result
