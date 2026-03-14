from pathlib import Path
import subprocess
from agent.state import POLICIES_PATH, read_json
from agent.logging_utils import log_event

def _safe_path(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()

def _allowed_repo(repo_path: Path) -> bool:
    policies = read_json(POLICIES_PATH, {})
    allowed = [_safe_path(p) for p in policies.get("allowed_repos", [])]
    return any(str(repo_path).startswith(str(root)) for root in allowed)

def _run_git(args, cwd: Path):
    result = subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=60
    )
    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": result.stdout[-12000:],
        "stderr": result.stderr[-12000:]
    }

def git_status(repo_path: str):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_status", False):
        return {"ok": False, "error": "git_status disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    return _run_git(["git", "status", "--short", "--branch"], repo)

def git_current_branch(repo_path: str):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_status", False):
        return {"ok": False, "error": "git_current_branch disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    return _run_git(["git", "branch", "--show-current"], repo)

def git_create_branch(repo_path: str, branch_name: str):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_branch", False):
        return {"ok": False, "error": "git branch operations disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    return _run_git(["git", "checkout", "-b", branch_name], repo)

def git_checkout(repo_path: str, branch_name: str):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_branch", False):
        return {"ok": False, "error": "git branch operations disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    return _run_git(["git", "checkout", branch_name], repo)

def git_add_all(repo_path: str):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_commit", False):
        return {"ok": False, "error": "git add disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    return _run_git(["git", "add", "."], repo)

def git_commit(repo_path: str, message: str):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_commit", False):
        return {"ok": False, "error": "git_commit disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    return _run_git(["git", "commit", "-m", message], repo)

def git_push(repo_path: str, remote: str = "origin", branch_name: str = ""):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_push", False):
        return {"ok": False, "error": "git_push disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}
    args = ["git", "push", remote]
    if branch_name:
        args.append(branch_name)
    return _run_git(args, repo)

def gh_create_pr(repo_path: str, title: str, body: str, base: str = "main", head: str = ""):
    repo = _safe_path(repo_path)
    policies = read_json(POLICIES_PATH, {})
    if not policies.get("allow_git_pr", False):
        return {"ok": False, "error": "gh_create_pr disabled by policy"}
    if not _allowed_repo(repo):
        return {"ok": False, "error": f"Repo path not allowed: {repo}"}

    args = ["gh", "pr", "create", "--title", title, "--body", body, "--base", base]
    if head:
        args.extend(["--head", head])

    result = subprocess.run(
        args,
        cwd=str(repo),
        capture_output=True,
        text=True,
        timeout=120
    )
    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": result.stdout[-12000:],
        "stderr": result.stderr[-12000:]
    }

def github_tool_schemas():
    return [
        {
            "type": "function",
            "name": "git_status",
            "description": "Get git status for an allowed local repository",
            "parameters": {
                "type": "object",
                "properties": {"repo_path": {"type": "string"}},
                "required": ["repo_path"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "git_current_branch",
            "description": "Get the current branch name for an allowed local repository",
            "parameters": {
                "type": "object",
                "properties": {"repo_path": {"type": "string"}},
                "required": ["repo_path"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "git_create_branch",
            "description": "Create a new branch in an allowed local repository",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string"},
                    "branch_name": {"type": "string"}
                },
                "required": ["repo_path", "branch_name"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "git_checkout",
            "description": "Checkout an existing branch in an allowed local repository",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string"},
                    "branch_name": {"type": "string"}
                },
                "required": ["repo_path", "branch_name"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "git_add_all",
            "description": "Run git add . in an allowed local repository",
            "parameters": {
                "type": "object",
                "properties": {"repo_path": {"type": "string"}},
                "required": ["repo_path"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "git_commit",
            "description": "Commit staged changes in an allowed local repository",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string"},
                    "message": {"type": "string"}
                },
                "required": ["repo_path", "message"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "git_push",
            "description": "Push changes if policy allows it",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string"},
                    "remote": {"type": "string"},
                    "branch_name": {"type": "string"}
                },
                "required": ["repo_path"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "gh_create_pr",
            "description": "Create a pull request with GitHub CLI if policy allows it",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string"},
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "base": {"type": "string"},
                    "head": {"type": "string"}
                },
                "required": ["repo_path", "title", "body"],
                "additionalProperties": False
            }
        }
    ]

def dispatch_github_tool(name: str, args: dict):
    log_event("github_tool_call", {"name": name, "args": args})
    fn_map = {
        "git_status": git_status,
        "git_current_branch": git_current_branch,
        "git_create_branch": git_create_branch,
        "git_checkout": git_checkout,
        "git_add_all": git_add_all,
        "git_commit": git_commit,
        "git_push": git_push,
        "gh_create_pr": gh_create_pr
    }
    if name not in fn_map:
        result = {"ok": False, "error": f"Unknown github tool: {name}"}
    else:
        result = fn_map[name](**args)
    log_event("github_tool_result", {"name": name, "result": result})
    return result
