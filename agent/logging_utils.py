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
