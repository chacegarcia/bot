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
