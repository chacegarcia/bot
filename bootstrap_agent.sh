#!/bin/bash
set -e

mkdir -p agent/tools config data logs prompts workspaces evals

cat > config/config.json <<'JSON'
{
  "models": {
    "router": "gpt-5-nano-2025-08-07",
    "planner": "gpt-5-mini",
    "worker_simple": "gpt-5-nano-2025-08-07",
    "worker_code": "gpt-5.4",
    "reviewer": "gpt-5-mini"
  },
  "pricing": {
    "gpt-5-nano-2025-08-07": {
      "input_per_1m": 0.05,
      "output_per_1m": 0.40
    },
    "gpt-5.4": {
      "input_per_1m": 1.25,
      "output_per_1m": 10.0
    },
    "gpt-5-mini": {
      "input_per_1m": 0.25,
      "output_per_1m": 2.0
    }
  },
  "runtime": {
    "poll_seconds": 4,
    "max_turns_per_task": 8,
    "max_tool_calls_per_turn": 6,
    "default_workspace": "/Users/chace/bot/workspaces",
    "log_traces": true
  }
}
JSON

cat > config/policies.json <<'JSON'
{
  "allow_shell": true,
  "shell_blocklist": [
    "rm -rf /",
    "shutdown",
    "reboot",
    "diskutil eraseDisk",
    "mkfs",
    "dd if=",
    "sudo "
  ],
  "editable_roots": [
    "/Users/chace/bot",
    "/Users/chace/Projects"
  ],
  "allow_notifications": true,
  "allow_email_drafts": false,
  "allow_email_send": false,
  "allow_sms_send": false,
  "allow_git_push": false,
  "allow_git_pr": false
}
JSON

cat > prompts/router.txt <<'TXT'
You are the router.
Classify the task and choose:
- task_type: one of ["config_edit", "file_edit", "code_task", "repo_task", "notification", "general"]
- difficulty: one of ["simple", "medium", "hard"]
- recommended_model_key: one of ["worker_simple", "worker_code"]
Return JSON only:
{
  "task_type": "...",
  "difficulty": "...",
  "recommended_model_key": "...",
  "reason": "..."
}
TXT

cat > prompts/planner.txt <<'TXT'
You are the planner.
Break the task into small executable steps.
Prefer targeted edits over full rewrites.
Return JSON only:
{
  "goal": "...",
  "completion_criteria": ["..."],
  "steps": [
    {"id": 1, "action": "...", "needs_tools": true, "expected_output": "..."}
  ]
}
TXT

cat > prompts/worker.txt <<'TXT'
You are the worker.
Execute the current step using only available tools.
Rules:
- Read before writing.
- Make the smallest sufficient change.
- Preserve unrelated code and data.
- If blocked, say exactly why.
TXT

cat > prompts/reviewer.txt <<'TXT'
You are the reviewer.
Check whether the result satisfies the task and completion criteria.
Return JSON only:
{
  "passed": true,
  "issues": [],
  "next_action": "finish"
}
TXT

cat > data/tasks.json <<'JSON'
[]
JSON

cat > data/memory.json <<'JSON'
{
  "owner": "Chace",
  "preferences": {},
  "trusted_contacts": [],
  "allowed_repos": [],
  "notes": []
}
JSON

cat > data/usage.json <<'JSON'
{
  "totals": {
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "estimated_cost_usd": 0.0,
    "api_calls": 0
  },
  "tasks": []
}
JSON

cat > agent/__init__.py <<'PY'
PY

cat > agent/state.py <<'PY'
from pathlib import Path
import json

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
PROMPTS_DIR = BASE_DIR / "prompts"

def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default

def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")

CONFIG_PATH = CONFIG_DIR / "config.json"
POLICIES_PATH = CONFIG_DIR / "policies.json"
TASKS_PATH = DATA_DIR / "tasks.json"
MEMORY_PATH = DATA_DIR / "memory.json"
USAGE_PATH = DATA_DIR / "usage.json"
PY

cat > agent/logging_utils.py <<'PY'
import json
import time
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "audit.log"

def log_event(kind: str, payload: dict):
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "kind": kind,
        "payload": payload
    })
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
PY

cat > agent/usage.py <<'PY'
from agent.state import USAGE_PATH, read_json, write_json, CONFIG_PATH
import json

def pricing_for_model(model_name: str):
    cfg = read_json(CONFIG_PATH, {})
    pricing = cfg.get("pricing", {}).get(model_name, {})
    return float(pricing.get("input_per_1m", 0.0)), float(pricing.get("output_per_1m", 0.0))

def extract_usage(response):
    usage = getattr(response, "usage", None)
    if not usage:
        return {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    it = int(getattr(usage, "input_tokens", 0) or 0)
    ot = int(getattr(usage, "output_tokens", 0) or 0)
    tt = int(getattr(usage, "total_tokens", it + ot) or (it + ot))
    return {"input_tokens": it, "output_tokens": ot, "total_tokens": tt}

def estimate_cost(model_name: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = pricing_for_model(model_name)
    return round((input_tokens / 1_000_000) * pin + (output_tokens / 1_000_000) * pout, 6)

def record_usage(task_id: int, task_text: str, model_name: str, response_id: str, usage_chunk: dict):
    data = read_json(USAGE_PATH, {
        "totals": {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
            "api_calls": 0
        },
        "tasks": []
    })
    chunk_cost = estimate_cost(model_name, usage_chunk["input_tokens"], usage_chunk["output_tokens"])
    data["totals"]["input_tokens"] += usage_chunk["input_tokens"]
    data["totals"]["output_tokens"] += usage_chunk["output_tokens"]
    data["totals"]["total_tokens"] += usage_chunk["total_tokens"]
    data["totals"]["estimated_cost_usd"] = round(data["totals"]["estimated_cost_usd"] + chunk_cost, 6)
    data["totals"]["api_calls"] += 1
    data["tasks"].append({
        "task_id": task_id,
        "task": task_text,
        "model": model_name,
        "response_id": response_id,
        "input_tokens": usage_chunk["input_tokens"],
        "output_tokens": usage_chunk["output_tokens"],
        "total_tokens": usage_chunk["total_tokens"],
        "estimated_cost_usd": chunk_cost
    })
    write_json(USAGE_PATH, data)
PY

cat > agent/tools/local_tools.py <<'PY'
from pathlib import Path
import json
import subprocess
from agent.state import CONFIG_PATH, POLICIES_PATH, read_json, write_json
from agent.logging_utils import log_event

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
    ]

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
    if name not in fn_map:
        result = {"ok": False, "error": f"Unknown tool: {name}"}
    else:
        result = fn_map[name](**args)
    log_event("tool_result", {"name": name, "result": result})
    return result
PY

cat > bot.py <<'PY'
import os
import sys
import json
import time
from pathlib import Path
from openai import OpenAI
from agent.state import (
    CONFIG_PATH, TASKS_PATH, MEMORY_PATH, PROMPTS_DIR,
    read_json, write_json, read_text
)
from agent.logging_utils import log_event
from agent.tools.local_tools import tool_schemas, dispatch_tool
from agent.usage import extract_usage, record_usage

def require_api_key():
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is not set in this shell.")
    return key

def client():
    return OpenAI(api_key=require_api_key())

def cfg():
    return read_json(CONFIG_PATH, {})

def model_for(key: str) -> str:
    return cfg().get("models", {}).get(key, "gpt-5-nano-2025-08-07")

def load_tasks():
    return read_json(TASKS_PATH, [])

def save_tasks(tasks):
    write_json(TASKS_PATH, tasks)

def add_task(text: str):
    tasks = load_tasks()
    task = {"id": int(time.time() * 1000), "task": text, "status": "queued"}
    tasks.append(task)
    save_tasks(tasks)
    log_event("task_added", task)
    return task

def get_next_task():
    tasks = load_tasks()
    for task in tasks:
        if task.get("status") == "queued":
            task["status"] = "running"
            save_tasks(tasks)
            log_event("task_started", task)
            return task
    return None

def finish_task(task_id: int, result: str, status: str = "done"):
    tasks = load_tasks()
    for task in tasks:
        if task.get("id") == task_id:
            task["status"] = status
            task["result"] = result
            break
    save_tasks(tasks)
    log_event("task_finished", {"id": task_id, "status": status, "result": result})

def call_model(model_name: str, input_items, tools=None, previous_response_id=None):
    c = client()
    kwargs = {
        "model": model_name,
        "input": input_items
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    if previous_response_id:
        kwargs["previous_response_id"] = previous_response_id
    return c.responses.create(**kwargs)

def prompt_text(name: str) -> str:
    return read_text(PROMPTS_DIR / name)

def json_text(response) -> dict:
    txt = getattr(response, "output_text", "").strip()
    return json.loads(txt)

def run_json_stage(task, stage_name: str, model_name: str, payload: dict):
    response = call_model(
        model_name=model_name,
        input_items=[
            {"role": "system", "content": prompt_text(stage_name)},
            {"role": "user", "content": json.dumps(payload)}
        ]
    )
    record_usage(task["id"], task["task"], model_name, getattr(response, "id", ""), extract_usage(response))
    return json_text(response)

def run_worker_step(task, chosen_model: str, worker_payload: dict):
    response = call_model(
        model_name=chosen_model,
        input_items=[
            {"role": "system", "content": prompt_text("worker.txt")},
            {"role": "user", "content": json.dumps(worker_payload)}
        ],
        tools=tool_schemas()
    )
    record_usage(task["id"], task["task"], chosen_model, getattr(response, "id", ""), extract_usage(response))
    turn_count = 0
    while True:
        turn_count += 1
        function_calls = [item for item in response.output if getattr(item, "type", None) == "function_call"]
        if not function_calls:
            return getattr(response, "output_text", "").strip()
        for call in function_calls:
            args = json.loads(call.arguments)
            tool_output = dispatch_tool(call.name, args)
            response = call_model(
                model_name=chosen_model,
                input_items=[{
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(tool_output)
                }],
                previous_response_id=response.id
            )
            record_usage(task["id"], task["task"], chosen_model, getattr(response, "id", ""), extract_usage(response))
        if turn_count >= cfg().get("runtime", {}).get("max_turns_per_task", 8):
            return "Worker stopped after max turns."

def run_task(task):
    memory = read_json(MEMORY_PATH, {})
    router = run_json_stage(task, "router.txt", model_for("router"), {
        "task": task["task"],
        "memory": memory
    })
    planner = run_json_stage(task, "planner.txt", model_for("planner"), {
        "task": task["task"],
        "router": router,
        "memory": memory
    })
    chosen_model = model_for(router.get("recommended_model_key", "worker_simple"))
    step_results = []
    for step in planner.get("steps", []):
        worker_result = run_worker_step(task, chosen_model, {
            "task": task["task"],
            "router": router,
            "plan": planner,
            "current_step": step,
            "prior_step_results": step_results
        })
        step_results.append({"step": step, "result": worker_result})
    reviewer = run_json_stage(task, "reviewer.txt", model_for("reviewer"), {
        "task": task["task"],
        "router": router,
        "plan": planner,
        "step_results": step_results
    })
    passed = bool(reviewer.get("passed", False))
    final = {
        "router": router,
        "plan": planner,
        "step_results": step_results,
        "reviewer": reviewer
    }
    return passed, json.dumps(final, indent=2)

def main_loop():
    poll = cfg().get("runtime", {}).get("poll_seconds", 4)
    print("Agent running. Watching for tasks...")
    while True:
        task = get_next_task()
        if not task:
            time.sleep(poll)
            continue
        try:
            passed, result = run_task(task)
            finish_task(task["id"], result, "done" if passed else "failed")
            print("[DONE]" if passed else "[FAILED]", task["task"])
        except Exception as e:
            finish_task(task["id"], str(e), "failed")
            print("[FAILED]", task["task"], ":", e)
        time.sleep(1)

if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "usage":
        from agent.state import USAGE_PATH
        print(json.dumps(read_json(USAGE_PATH, {}), indent=2))
    elif len(sys.argv) >= 3 and sys.argv[1] == "add":
        created = add_task(" ".join(sys.argv[2:]))
        print("Added task", created["id"], ":", created["task"])
    else:
        main_loop()
PY

chmod +x bot.py

echo "Scaffold created."
echo "Next:"
echo "  1) source .venv/bin/activate"
echo "  2) export OPENAI_API_KEY=your_key"
echo "  3) python3 -m py_compile bot.py"
echo "  4) python3 bot.py add \"Set config.models.router to gpt-5-nano-2025-08-07 using the config tool only.\""
echo "  5) python3 bot.py"
