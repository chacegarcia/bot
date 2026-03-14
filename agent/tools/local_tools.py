from pathlib import Path
import json
import subprocess
from agent.state import CONFIG_PATH, POLICIES_PATH, read_json, write_json
from agent.logging_utils import log_event
from agent.tools.github_tools import github_tool_schemas, dispatch_github_tool

def _safe_path(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()

def _editable(path: Path) -> bool:
    policies = read_json(POLICIES_PATH, {})
    roots = [Path(p).expanduser().resolve() for p in policies.get("editable_roots", [])]
    return any(str(path).startswith(str(root)) for root in roots)

def read_file(path: str):
    p = _safe_path(path)
    if not p.exists():
        return {"ok": False, "error": f"File not found: {p}"}
    try:
        return {"ok": True, "path": str(p), "content": p.read_text(encoding="utf-8")}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def write_file(path: str, content: str):
    p = _safe_path(path)
    if not _editable(p):
        return {"ok": False, "error": f"Path not editable by policy: {p}"}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(p), "bytes_written": len(content.encode('utf-8'))}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def list_dir(path: str):
    p = _safe_path(path)
    if not p.exists():
        return {"ok": False, "error": f"Path not found: {p}"}
    try:
        items = []
        for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            items.append({"name": item.name, "path": str(item), "is_dir": item.is_dir()})
        return {"ok": True, "path": str(p), "items": items}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def set_config_value(key_path: str, value):
    cfg = read_json(CONFIG_PATH, {})
    keys = key_path.split(".")
    cur = cfg
    for key in keys[:-1]:
        if key not in cur or not isinstance(cur[key], dict):
            cur[key] = {}
        cur = cur[key]
    cur[keys[-1]] = value
    write_json(CONFIG_PATH, cfg)
    return {"ok": True, "key_path": key_path, "value": value}

def run_shell(command: str, cwd: str = None):
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_shell", False):
        return {"ok": False, "error": "Shell disabled by policy"}
    blocked = policies.get("shell_blocklist", [])
    if any(b in command for b in blocked):
        return {"ok": False, "error": "Blocked command by policy"}
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=str(_safe_path(cwd)) if cwd else None,
            capture_output=True,
            text=True,
            timeout=60
        )
        return {
            "ok": True,
            "command": command,
            "returncode": result.returncode,
            "stdout": result.stdout[-12000:],
            "stderr": result.stderr[-12000:]
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

def notify_user(message: str):
    print("[NOTIFY]", message)
    return {"ok": True, "message": message}

def tool_schemas():
    return [
        {
            "type": "function",
            "name": "read_file",
            "description": "Read a UTF-8 text file from disk",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "write_file",
            "description": "Write a UTF-8 text file to disk",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "list_dir",
            "description": "List files and folders in a directory",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "set_config_value",
            "description": "Set a nested config value in config/config.json using dot notation like models.router",
            "parameters": {
                "type": "object",
                "properties": {"key_path": {"type": "string"}, "value": {}},
                "required": ["key_path", "value"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "run_shell",
            "description": "Run a local shell command, subject to policy blocklists",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}, "cwd": {"type": "string"}},
                "required": ["command"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "notify_user",
            "description": "Print a local notification message",
            "parameters": {
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
                "additionalProperties": False
            }
        }
    ] + github_tool_schemas()

def dispatch_tool(name: str, args: dict):
    log_event("tool_call", {"name": name, "args": args})
    fn_map = {
        "read_file": read_file,
        "write_file": write_file,
        "list_dir": list_dir,
        "set_config_value": set_config_value,
        "run_shell": run_shell,
        "notify_user": notify_user
    }
    if name in fn_map:
        result = fn_map[name](**args)
    else:
        result = dispatch_github_tool(name, args)
    log_event("tool_result", {"name": name, "result": result})
    return result
