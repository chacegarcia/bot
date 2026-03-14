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
