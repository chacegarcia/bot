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
