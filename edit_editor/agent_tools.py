import difflib
import json
import os
import re
import shlex
import signal
import subprocess
import time
from pathlib import Path

from .config import PROJECT_ROOT

TOOL_DEFINITIONS=[
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files and folders in the workspace (read-only).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative folder path inside the workspace. Defaults to '.'"},
                    "max_results": {"type": "integer", "description": "Maximum entries to return (default 200)."}
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file from the workspace (read-only).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative file path inside the workspace."},
                    "start_line": {"type": "integer", "description": "Optional 1-based first line."},
                    "end_line": {"type": "integer", "description": "Optional 1-based last line."}
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Search workspace file names and contents with a regular expression (read-only).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Regular expression or text to search for."},
                    "path": {"type": "string", "description": "Optional relative folder to search in."},
                    "max_results": {"type": "integer", "description": "Maximum matches (default 80)."}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "propose_edit",
            "description": "Propose an edit to a file and return a unified diff without modifying anything. Requires old_text to match exactly once.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative file path inside the workspace."},
                    "old_text": {"type": "string", "description": "Exact existing text to replace."},
                    "new_text": {"type": "string", "description": "Replacement text."}
                },
                "required": ["path", "old_text", "new_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write a complete file in the workspace. Requires explicit user confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative file path inside the workspace."},
                    "content": {"type": "string", "description": "Complete new file content."}
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a shell command inside the sandbox. Requires confirmation unless the command is whitelisted. Timeout, output caps, allowlist and blocklist are enforced.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute."},
                    "cwd": {"type": "string", "description": "Optional relative working directory inside the sandbox."}
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_tests",
            "description": "Run the configured test command inside the sandbox and return pass/fail output. Requires confirmation unless whitelisted.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Optional test command overriding the configured test command."}
                }
            }
        }
    }
]

READ_ONLY_TOOLS={"list_files", "read_file", "search_files", "propose_edit"}
CONFIRM_TOOLS={"write_file", "run_command", "run_tests"}
PLANNING_TOOLS={"list_files", "read_file", "search_files"}
ALL_TOOL_NAMES={"list_files", "read_file", "search_files", "propose_edit", "write_file", "run_command", "run_tests"}

IGNORED_DIRS={".git", "node_modules", "venv", ".venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build", ".idea", ".vscode", ".next", ".tox"}
SENSITIVE_ENV_FRAGMENTS=("API_KEY", "SECRET", "TOKEN", "PASSWORD", "PASSWD", "CREDENTIAL", "PRIVATE_KEY")


class SandboxError(Exception):
    pass


def tools_for_mode(mode, agent_enabled):
    if not agent_enabled:
        return []
    if mode=="planning":
        names=PLANNING_TOOLS
    else:
        names=ALL_TOOL_NAMES
    return [definition for definition in TOOL_DEFINITIONS if definition["function"]["name"] in names]


def is_command_whitelisted(config, command):
    patterns=config.data.get("sandbox", {}).get("whitelist", []) or []
    cleaned=(command or "").strip()
    for pattern in patterns:
        prefix=str(pattern).strip()
        if prefix and cleaned.startswith(prefix):
            return True
    return False


def _to_int(value, default):
    try:
        return int(value)
    except Exception:
        return default


def _cap_text(text, cap, label="output"):
    if text is None:
        return ""
    if cap<=0 or len(text)<=cap:
        return text
    removed=len(text)-cap
    return text[:cap]+"\n...[%s truncated, %d characters omitted]" % (label, removed)


def _kill_process_tree(proc):
    try:
        if os.name=="nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=10)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _split_command_segments(command):
    segments=[]
    current=[]
    quote=None
    escaped=False
    index=0
    length=len(command)
    while index<length:
        ch=command[index]
        if escaped:
            current.append(ch)
            escaped=False
            index+=1
            continue
        if ch=="\\" and quote!="'":
            current.append(ch)
            escaped=True
            index+=1
            continue
        if quote:
            current.append(ch)
            if ch==quote:
                quote=None
            index+=1
            continue
        if ch in ("'", '"'):
            quote=ch
            current.append(ch)
            index+=1
            continue
        two=command[index:index+2]
        if two in ("&&", "||"):
            segments.append("".join(current))
            current=[]
            index+=2
            continue
        if ch in (";", "|", "\n"):
            segments.append("".join(current))
            current=[]
            index+=1
            continue
        current.append(ch)
        index+=1
    if current:
        segments.append("".join(current))
    return segments


def execute_prepared(spec):
    started=time.monotonic()
    kwargs={}
    if os.name=="nt":
        kwargs["creationflags"]=subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"]=True
    try:
        proc=subprocess.Popen(
            spec["command"],
            shell=True,
            cwd=spec["cwd"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=spec["env"],
            **kwargs
        )
    except Exception as exc:
        return {
            "command": spec["command"],
            "cwd": spec["cwd"],
            "returncode": -1,
            "stdout": "",
            "stderr": "Failed to start command: %s" % exc,
            "timed_out": False,
            "duration": round(time.monotonic()-started, 3)
        }
    timed_out=False
    stdout=""
    stderr=""
    try:
        stdout, stderr=proc.communicate(timeout=spec["timeout"])
    except subprocess.TimeoutExpired:
        timed_out=True
        _kill_process_tree(proc)
        try:
            stdout, stderr=proc.communicate(timeout=5)
        except Exception:
            stdout, stderr="", ""
        stderr=(stderr or "")+"\n[Command timed out after %s seconds and was terminated]" % spec["timeout"]
    duration=round(time.monotonic()-started, 3)
    cap=spec.get("output_cap", 20000)
    return {
        "command": spec["command"],
        "cwd": spec["cwd"],
        "returncode": proc.returncode if proc.returncode is not None else -1,
        "stdout": _cap_text(stdout, cap, "stdout"),
        "stderr": _cap_text(stderr, cap, "stderr"),
        "timed_out": timed_out,
        "duration": duration
    }


class Sandbox:
    def __init__(self, config):
        self.config=config

    def _cfg(self):
        return self.config.data.get("sandbox", {})

    def workspace_root(self):
        raw=self.config.data.get("ai", {}).get("workspace") or str(PROJECT_ROOT)
        try:
            root=Path(raw).expanduser().resolve()
        except Exception:
            root=PROJECT_ROOT.resolve()
        if not root.exists() or not root.is_dir():
            root=PROJECT_ROOT.resolve()
        return root

    def temp_root(self):
        raw=self._cfg().get("temp_dir") or ""
        if raw:
            root=Path(raw).expanduser()
        else:
            root=Path(os.path.join(os.path.expanduser("~"), ".edit-editor-sandbox"))
        try:
            root.mkdir(parents=True, exist_ok=True)
        except Exception:
            root=Path(os.path.join(Path.home(), ".edit-editor-sandbox"))
            try:
                root.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
        return root.resolve()

    def command_root(self):
        mode=self._cfg().get("workdir_mode", "project")
        if mode=="temp":
            return self.temp_root()
        return self.workspace_root()

    def resolve_workspace_path(self, path, must_exist=False):
        root=self.workspace_root()
        return self._resolve_under(root, path, must_exist=must_exist, label="workspace")

    def _resolve_under(self, root, path, must_exist=False, label="sandbox"):
        raw=str(path or ".").strip() or "."
        candidate=Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate=root/candidate
        try:
            resolved=candidate.resolve()
        except Exception as exc:
            raise SandboxError("Invalid path %s: %s" % (raw, exc))
        try:
            resolved.relative_to(root)
        except ValueError:
            raise SandboxError("Path '%s' is outside the allowed %s folder (%s)" % (raw, label, root))
        if must_exist and not resolved.exists():
            raise SandboxError("Path does not exist: %s" % raw)
        return resolved

    def relative(self, path):
        try:
            return str(Path(path).resolve().relative_to(self.workspace_root()))
        except Exception:
            try:
                return str(Path(path).resolve().relative_to(self.command_root()))
            except Exception:
                return str(path)

    def sanitized_env(self):
        env={}
        for key, value in os.environ.items():
            upper=key.upper()
            if key=="OPENCODE_API_KEY" or key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
                continue
            if any(fragment in upper for fragment in SENSITIVE_ENV_FRAGMENTS):
                continue
            env[key]=value
        env["PYTHONUNBUFFERED"]="1"
        env["PYTHONDONTWRITEBYTECODE"]="1"
        return env

    def prepare_command(self, command, cwd=None, timeout=None):
        cleaned=(command or "").strip()
        if not cleaned:
            raise SandboxError("Empty command")
        cfg=self._cfg()
        for pattern in cfg.get("blocklist", []) or []:
            try:
                if re.search(pattern, cleaned, re.IGNORECASE):
                    raise SandboxError("Command blocked by sandbox blocklist (pattern: %s)" % pattern)
            except re.error:
                if pattern and pattern in cleaned:
                    raise SandboxError("Command blocked by sandbox blocklist")
        if cfg.get("allowlist_enabled", True):
            allowlist=[str(item).strip().lower() for item in (cfg.get("allowlist", []) or []) if str(item).strip()]
            if allowlist:
                allowed=set(allowlist)
                for segment in _split_command_segments(cleaned):
                    part=segment.strip()
                    if not part:
                        continue
                    try:
                        tokens=shlex.split(part, posix=(os.name!="nt"))
                    except Exception:
                        tokens=part.split()
                    index=0
                    while index<len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[index]):
                        index+=1
                    if index>=len(tokens):
                        continue
                    token=tokens[index].lstrip("(!{")
                    if not token:
                        continue
                    name=Path(token).name.lower()
                    stem=Path(token).stem.lower()
                    if name not in allowed and stem not in allowed:
                        raise SandboxError("Command '%s' is not in the sandbox allowlist. Add it in AI Settings > Sandbox if you trust it." % token)
        root=self.command_root()
        if cwd:
            workdir=self._resolve_under(root, cwd, must_exist=True, label="sandbox")
            if not workdir.is_dir():
                raise SandboxError("Working directory is not a folder: %s" % cwd)
        else:
            workdir=root
        if not workdir.exists():
            try:
                workdir.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                raise SandboxError("Cannot create sandbox working directory: %s" % exc)
        resolved_timeout=timeout if timeout is not None else _to_int(cfg.get("timeout", 15), 15)
        resolved_timeout=max(1, min(_to_int(resolved_timeout, 15), 3600))
        return {
            "command": cleaned,
            "cwd": str(workdir),
            "timeout": resolved_timeout,
            "output_cap": max(500, _to_int(cfg.get("output_cap", 20000), 20000)),
            "env": self.sanitized_env(),
            "root": str(root)
        }

    def run_command(self, command, cwd=None, timeout=None):
        spec=self.prepare_command(command, cwd=cwd, timeout=timeout)
        return execute_prepared(spec)

    def test_command(self, override=None):
        configured=self._cfg().get("test_command") or "pytest -q"
        return (override or "").strip() or configured


def _walk_workspace(sandbox, start_path, max_files=4000):
    root=sandbox.workspace_root()
    base=sandbox.resolve_workspace_path(start_path or ".", must_exist=True)
    if base.is_file():
        yield base
        return
    seen=0
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:]=sorted(name for name in dirnames if name not in IGNORED_DIRS and not name.startswith("."))
        for filename in sorted(filenames):
            candidate=Path(dirpath)/filename
            try:
                candidate.resolve().relative_to(root)
            except Exception:
                continue
            yield candidate
            seen+=1
            if seen>=max_files:
                return


def tool_list_files(sandbox, args):
    path=args.get("path", ".")
    max_results=max(1, min(_to_int(args.get("max_results"), 200), 2000))
    base=sandbox.resolve_workspace_path(path, must_exist=True)
    root=sandbox.workspace_root()
    entries=[]
    if base.is_file():
        entries.append(sandbox.relative(base))
    else:
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:]=sorted(name for name in dirnames if name not in IGNORED_DIRS and not name.startswith("."))
            for name in dirnames:
                entries.append(sandbox.relative(Path(dirpath)/name)+"/")
                if len(entries)>=max_results:
                    break
            if len(entries)>=max_results:
                break
            for name in sorted(filenames):
                entries.append(sandbox.relative(Path(dirpath)/name))
                if len(entries)>=max_results:
                    break
            if len(entries)>=max_results:
                break
    suffix=""
    if len(entries)>=max_results:
        suffix="\n...[truncated at %d entries]" % max_results
    if not entries:
        return "(empty folder)"
    return "\n".join(entries)+suffix


def tool_read_file(sandbox, args):
    path=args.get("path", "")
    resolved=sandbox.resolve_workspace_path(path, must_exist=True)
    if resolved.is_dir():
        raise SandboxError("Path is a directory, not a file: %s" % path)
    try:
        content=resolved.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        raise SandboxError("Could not read %s: %s" % (path, exc))
    lines=content.splitlines()
    total=len(lines)
    start=_to_int(args.get("start_line"), 1)
    end=_to_int(args.get("end_line"), 0)
    start=max(1, start)
    if end<=0:
        end=total
    end=min(max(start, end), total)
    selected=lines[start-1:end]
    body="\n".join(selected)
    if len(body)>40000:
        body=body[:40000]+"\n...[content truncated at 40000 characters]"
    header="File: %s (lines %d-%d of %d)\n" % (sandbox.relative(resolved), start, end if total else 0, total)
    if not content:
        return header+"(empty file)"
    return header+body


def tool_search_files(sandbox, args):
    query=str(args.get("query", "")).strip()
    if not query:
        raise SandboxError("query is required")
    max_results=max(1, min(_to_int(args.get("max_results"), 80), 500))
    try:
        regex=re.compile(query, re.IGNORECASE)
    except re.error:
        regex=re.compile(re.escape(query), re.IGNORECASE)
    root=sandbox.workspace_root()
    base=sandbox.resolve_workspace_path(args.get("path", "."), must_exist=True)
    results=[]
    files_checked=0
    for candidate in _walk_workspace(sandbox, base):
        files_checked+=1
        rel=sandbox.relative(candidate)
        if regex.search(rel):
            results.append("%s: [filename match]" % rel)
            if len(results)>=max_results:
                break
        try:
            if candidate.stat().st_size>1200000:
                continue
            data=candidate.read_bytes()
        except Exception:
            continue
        if b"\x00" in data[:2048]:
            continue
        text=data.decode("utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                snippet=line.strip()
                if len(snippet)>240:
                    snippet=snippet[:240]+"..."
                results.append("%s:%d: %s" % (rel, lineno, snippet))
                if len(results)>=max_results:
                    break
        if len(results)>=max_results:
            break
    if not results:
        return "No matches for /%s/ in workspace." % query
    suffix=""
    if len(results)>=max_results:
        suffix="\n...[truncated at %d matches]" % max_results
    return "\n".join(results)+suffix


def tool_propose_edit(sandbox, args):
    path=args.get("path", "")
    old_text=args.get("old_text")
    new_text=args.get("new_text")
    if not isinstance(old_text, str) or old_text=="":
        raise SandboxError("old_text is required and must be non-empty")
    if not isinstance(new_text, str):
        new_text=""
    resolved=sandbox.resolve_workspace_path(path, must_exist=True)
    if resolved.is_dir():
        raise SandboxError("Path is a directory, not a file: %s" % path)
    try:
        content=resolved.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        raise SandboxError("Could not read %s: %s" % (path, exc))
    count=content.count(old_text)
    if count==0:
        raise SandboxError("old_text was not found in %s. Read the file again and copy the exact text." % path)
    if count>1:
        raise SandboxError("old_text matches %d locations in %s. Include more surrounding context so it is unique." % (count, path))
    updated=content.replace(old_text, new_text, 1)
    rel=sandbox.relative(resolved)
    diff="".join(difflib.unified_diff(
        content.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile="a/"+rel,
        tofile="b/"+rel
    ))
    if not diff:
        diff="(no change)"
    if len(diff)>24000:
        diff=diff[:24000]+"\n...[diff truncated]"
    return "Proposed edit for %s (NOT written yet):\n%s\nUse write_file (requires user confirmation) to apply the full new content." % (rel, diff)


def tool_write_file(sandbox, args):
    path=args.get("path", "")
    content=args.get("content")
    if not isinstance(content, str):
        raise SandboxError("content must be a string")
    resolved=sandbox.resolve_workspace_path(path, must_exist=False)
    if resolved.exists() and resolved.is_dir():
        raise SandboxError("Path is a directory: %s" % path)
    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(content, encoding="utf-8")
    except Exception as exc:
        raise SandboxError("Could not write %s: %s" % (path, exc))
    return json.dumps({"status": "written", "path": sandbox.relative(resolved), "bytes": len(content.encode("utf-8"))})


def execute_local_tool(sandbox, name, args):
    if name=="list_files":
        return tool_list_files(sandbox, args)
    if name=="read_file":
        return tool_read_file(sandbox, args)
    if name=="search_files":
        return tool_search_files(sandbox, args)
    if name=="propose_edit":
        return tool_propose_edit(sandbox, args)
    if name=="write_file":
        return tool_write_file(sandbox, args)
    raise SandboxError("Unknown or unsupported tool: %s" % name)


def format_command_result(result):
    lines=[]
    status="PASS" if result.get("returncode")==0 and not result.get("timed_out") else "FAIL"
    lines.append("status: %s" % status)
    lines.append("command: %s" % result.get("command", ""))
    lines.append("cwd: %s" % result.get("cwd", ""))
    lines.append("returncode: %s" % result.get("returncode"))
    if result.get("timed_out"):
        lines.append("timed_out: true")
    lines.append("duration_seconds: %s" % result.get("duration"))
    if result.get("stdout"):
        lines.append("--- stdout ---")
        lines.append(result["stdout"])
    if result.get("stderr"):
        lines.append("--- stderr ---")
        lines.append(result["stderr"])
    return "\n".join(lines)
