"""Git snapshots for apply/rollback, plus GitHub import and draft pull requests."""

from __future__ import annotations

import base64
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None

from app.config import PROJECT_ROOT, Settings
from app.engine import _add_trace, candidate_changes, load_run_project, make_tester
from app.memory import MemoryStore
from app.projects import ID_RE, Project, load_from_dir, load_project

GITHUB_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9][\w.-]*)/([A-Za-z0-9_][\w.-]*?)(?:\.git)?/?$")
API = "https://api.github.com"


def _token() -> str:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    env_file = PROJECT_ROOT / ".env"
    if not token and env_file.is_file():  # token added to .env after the server started
        try:
            from dotenv import dotenv_values

            token = (dotenv_values(env_file).get("GITHUB_TOKEN") or "").strip()
        except ImportError:  # pragma: no cover
            pass
    return token


def git(cwd: Path, *args: str, auth: bool = False) -> str:
    """Run git with hooks and prompts disabled. The token never touches argv or .git/config."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    if auth and _token():
        basic = base64.b64encode(f"x-access-token:{_token()}".encode()).decode()
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0=f"Authorization: Basic {basic}",
        )
    base = ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false",
            "-c", "core.autocrlf=false", "-c", "user.name=JARVIS", "-c", "user.email=jarvis@localhost"]
    try:
        proc = subprocess.run([*base, *args], cwd=cwd, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=180)
    except FileNotFoundError as exc:
        raise RuntimeError("Git is not installed or not on PATH. Install it from https://git-scm.com.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"git {args[0]} timed out. Check your internet connection.") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {proc.stderr.strip()[-500:]}")
    return proc.stdout.strip()


def snapshot(root: Path) -> str:
    """Make sure the workspace is its own git repo with a clean commit; return its SHA."""
    if not (root / ".git").is_dir():
        git(root, "init", "-q")
        git(root, "add", "-A")
        git(root, "commit", "-q", "--allow-empty", "-m", "JARVIS baseline snapshot")
    elif git(root, "status", "--porcelain"):
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "JARVIS snapshot before repair")
    return git(root, "rev-parse", "HEAD")


def _remove_tree(path: Path) -> None:
    """rmtree that also removes Git's read-only object files on Windows."""
    def retry(func: Any, target: str, _exc: Any) -> None:
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onerror=retry)


def normalize_github_url(url: str) -> str:
    """Accept the forms people actually paste: owner/repo, no scheme, SSH, .../tree/main, ?tab=..."""
    text = url.strip().split("?")[0].split("#")[0].rstrip("/")
    text = re.sub(r"^git@github\.com:", "https://github.com/", text)
    text = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "https://github.com/", text)
    if re.fullmatch(r"[\w-]+/[\w.-]+", text):
        text = f"https://github.com/{text}"
    return re.sub(r"^(https://github\.com/[^/]+/[^/]+)/(?:tree|blob|pulls?|issues)(?:/.*)?$", r"\1", text)


def parse_github_url(url: str) -> tuple[str, str]:
    m = GITHUB_URL_RE.match(normalize_github_url(url))
    if not m:
        raise ValueError("Use a URL like https://github.com/owner/repo")
    return m.group(1), m.group(2)


def import_github(url: str, settings: Settings) -> Project:
    owner, repo = parse_github_url(url)
    project_id = re.sub(r"[^A-Za-z0-9_-]", "-", f"{owner}-{repo}")[:80]
    if not ID_RE.match(project_id):
        raise ValueError("Unsupported repository name.")
    dest = settings.workspaces_dir / project_id
    if dest.exists():
        if (settings.workspaces_dir / f"{project_id}.origin").is_file():
            return load_from_dir(dest, project_id, f"{owner}/{repo}")  # already imported: reuse it
        _remove_tree(dest)  # leftover of a failed import
    settings.workspaces_dir.mkdir(parents=True, exist_ok=True)
    try:
        git(settings.workspaces_dir, "-c", "protocol.allow=never", "-c", "protocol.https.allow=always",
            "-c", "core.symlinks=false", "-c", "core.longpaths=true", "clone", "--depth", "1", "--no-recurse-submodules",
            f"https://github.com/{owner}/{repo}.git", project_id, auth=True)
        (settings.workspaces_dir / f"{project_id}.origin").write_text(f"{owner}/{repo}", encoding="utf-8")
        return load_from_dir(dest, project_id, f"{owner}/{repo}")
    except Exception as exc:
        _remove_tree(dest)
        (settings.workspaces_dir / f"{project_id}.origin").unlink(missing_ok=True)
        if any(t in str(exc) for t in ("not found", "Authentication failed", "could not read Username", "403")):
            raise RuntimeError(
                f"Cannot open {owner}/{repo}. Check the spelling. For a private repo, save a GitHub token first."
            ) from exc
        raise


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if _token():
        headers["Authorization"] = f"Bearer {_token()}"
    return headers


def _api(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        resp = httpx.request(method, f"{API}{path}", headers=_headers(), timeout=30, **kwargs)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"GitHub API unreachable: {exc}") from exc
    if resp.status_code >= 300:
        try:
            message = resp.json().get("message", "")
        except ValueError:
            message = resp.text
        raise RuntimeError(f"GitHub API {resp.status_code}: {message[:200]}")
    return resp.json()


def fetch_issue(project: Project, number: int) -> str:
    if not project.origin:
        raise ValueError("Issues can only be loaded for projects imported from GitHub.")
    data = _api("GET", f"/repos/{project.origin}/issues/{int(number)}")
    return f"#{number} {data.get('title', '')}\n\n{data.get('body') or ''}"[:8000]


def _approved(run_id: str, store: MemoryStore) -> dict[str, Any]:
    run = store.get_run(run_id)
    if run is None:
        raise KeyError(f"Repair run '{run_id}' not found.")
    if run.get("status") not in {"APPROVED_EXPORTED", "ROLLED_BACK"}:
        raise ValueError("Approve and export a verified patch first.")
    return run


def apply_patch(run_id: str, settings: Settings, store: MemoryStore | None = None,
                runner: Any = None) -> dict[str, Any]:
    """Apply an approved patch to the workspace; auto-rollback if tests fail afterwards."""
    from app.sandbox import run_sample_tests_in_docker

    store = store or MemoryStore(settings.sqlite_db_path)
    run = _approved(run_id, store)
    if run.get("applied"):
        raise ValueError("Already applied.")
    project = load_run_project(run, settings)
    if project.is_sample:
        raise ValueError("The bundled sample is never modified. Use the files in exports/.")
    cand = next(c for c in run["candidates"] if c["id"] == run["approved_candidate_id"])
    changes = candidate_changes(cand, project)

    before = snapshot(project.root)
    try:
        for rel, code in changes.items():
            target = project.root / rel
            if b"\r\n" in target.read_bytes():  # keep the file's Windows line endings
                code = code.replace("\n", "\r\n")
            target.write_bytes(code.encode("utf-8"))
        result = make_tester(load_project(project.id, settings), settings,
                             runner or run_sample_tests_in_docker)(None)
        if not result.passed:
            raise ValueError(f"Tests failed after apply ({result.status}); rolled back automatically.")
        git(project.root, "add", "--", *changes)
        git(project.root, "commit", "-q", "-m", f"fix: JARVIS verified repair ({run_id})")
    except Exception:
        git(project.root, "checkout", "-q", before, "--", *changes)
        raise

    run["applied"] = {"before": before, "after": git(project.root, "rev-parse", "HEAD")}
    run["status"] = "APPROVED_EXPORTED"
    run["trace"] = _add_trace(run, "Apply", "ok", "Patch committed; post-apply tests passed.", result.duration_ms)
    store.save_run(run)
    return run


def rollback(run_id: str, settings: Settings, store: MemoryStore | None = None) -> dict[str, Any]:
    store = store or MemoryStore(settings.sqlite_db_path)
    run = store.get_run(run_id)
    if run is None:
        raise KeyError(f"Repair run '{run_id}' not found.")
    if not run.get("applied"):
        raise ValueError("Nothing to roll back for this run.")
    root = load_project(run["project_id"], settings).root
    if git(root, "rev-parse", "HEAD") != run["applied"]["after"] or git(root, "status", "--porcelain"):
        raise ValueError("Workspace has newer changes; refusing to overwrite them.")
    git(root, "reset", "-q", "--hard", run["applied"]["before"])
    run["applied"] = None
    run["status"] = "ROLLED_BACK"
    run["trace"] = _add_trace(run, "Rollback", "ok", "Workspace restored to the pre-repair snapshot.", 0)
    store.save_run(run)
    return run


def open_draft_pr(run_id: str, settings: Settings, store: MemoryStore | None = None) -> dict[str, Any]:
    store = store or MemoryStore(settings.sqlite_db_path)
    run = _approved(run_id, store)
    if not run.get("applied"):
        raise ValueError("Apply the patch before opening a pull request.")
    project = load_project(run["project_id"], settings)
    if not project.origin:
        raise ValueError("This project was not imported from GitHub.")
    if not _token():
        raise ValueError("Set GITHUB_TOKEN in .env (needs contents and pull-request write access).")
    if git(project.root, "rev-parse", "HEAD") != run["applied"]["after"]:
        raise ValueError("Workspace HEAD moved since this run was applied.")

    body = (
        "Automated repair proposed by JARVIS and approved by a human.\n\n"
        f"Verified in an isolated, network-less Docker sandbox.\n\nRoot cause:\n{run.get('root_cause', '')[:3000]}"
    )
    url = push_and_open_pr(project.root, project.origin, run_id, f"JARVIS repair ({run_id})", body)
    run["pull_request"] = url
    run["trace"] = _add_trace(run, "Draft PR", "ok", f"Opened draft pull request {url}", 0)
    store.save_run(run)
    return run


def push_and_open_pr(cwd: Path, origin: str, run_id: str, title: str, body: str) -> str:
    base = _api("GET", f"/repos/{origin}")["default_branch"]
    branch = f"jarvis/{run_id}"
    try:
        git(cwd, "push", f"https://github.com/{origin}.git", f"HEAD:refs/heads/{branch}", auth=True)
    except RuntimeError as exc:
        if any(code in str(exc) for code in ("403", "401", "Permission", "Authentication failed")):
            raise RuntimeError(
                f"GitHub refused the push to {origin}. GITHUB_TOKEN needs write access to this repo "
                "(Contents: Read and write, Pull requests: Read and write). For someone else's repo, "
                "fork it and import your fork."
            ) from exc
        raise
    pr = _api("POST", f"/repos/{origin}/pulls", json={
        "title": title, "head": branch, "base": base, "body": body, "draft": True,
    })
    return pr["html_url"]


def check_connection(project: Project | None) -> list[dict[str, Any]]:
    """Step-by-step diagnosis of why publishing to GitHub would fail."""
    checks = [{"name": "Git installed", "ok": bool(shutil.which("git")),
               "detail": "" if shutil.which("git") else "Install Git from https://git-scm.com, then restart."}]
    checks.append({"name": "GITHUB_TOKEN in .env", "ok": bool(_token()),
                   "detail": "" if _token() else "Add GITHUB_TOKEN=... to the .env file."})
    if _token():
        try:
            checks.append({"name": "Token accepted by GitHub", "ok": True, "detail": _api("GET", "/user").get("login", "")})
        except RuntimeError as exc:
            checks.append({"name": "Token accepted by GitHub", "ok": False, "detail": str(exc)})
    if project is None or not project.origin:
        checks.append({"name": "GitHub repo selected", "ok": False, "detail": "Import your repo and select it in the Workbench."})
    elif _token():
        try:
            push = bool(_api("GET", f"/repos/{project.origin}").get("permissions", {}).get("push"))
            checks.append({"name": f"Your account can push to {project.origin}", "ok": push,
                           "detail": "Token write permissions are confirmed only at push time." if push else "Fork the repo and import your fork."})
        except RuntimeError as exc:
            checks.append({"name": f"Token can see {project.origin}", "ok": False, "detail": str(exc)})
    return checks
