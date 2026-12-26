"""Review & Fix -> draft PR, against a local bare repo. No network, Docker or model needed."""

import subprocess
from types import SimpleNamespace

from app import gitops, quickfix
from app.config import Settings


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout


def test_review_fix_publishes_branch_without_touching_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "data" / "j.db"))
    monkeypatch.setenv("GITHUB_TOKEN", "dummy")
    cfg = Settings.from_env()
    src = tmp_path / "src"
    src.mkdir()
    (src / "index.html").write_bytes(b"<h1>Helo</h1>\r\n")
    _git(src, "init", "-q", "-b", "main")
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "init")
    remote = tmp_path / "remote.git"
    _git(tmp_path, "clone", "-q", "--bare", str(src), str(remote))
    cfg.workspaces_dir.mkdir(parents=True)
    ws = cfg.workspaces_dir / "me-web"
    _git(tmp_path, "-c", "core.autocrlf=false", "clone", "-q", "--depth", "1", remote.as_uri(), str(ws))
    (cfg.workspaces_dir / "me-web.origin").write_text("me/web")

    reply = "- typo\n\n### FILE: index.html\n```html\n<h1>Hello</h1>\n```\n"
    llm = lambda *_: SimpleNamespace(invoke=lambda _p: reply)
    run = quickfix.review_and_fix("me-web", "fix typo", cfg, llm_factory=llm)
    assert run["status"] == "REVIEW_READY" and "+<h1>Hello</h1>" in run["diff"]

    real = gitops.git
    monkeypatch.setattr(gitops, "git", lambda cwd, *a, auth=False: real(
        cwd, *[str(remote) if x == "https://github.com/me/web.git" else x for x in a], auth=auth))
    monkeypatch.setattr(gitops, "_api", lambda method, path, **k: (
        {"default_branch": "main"} if method == "GET" else {"html_url": "https://github.com/me/web/pull/1"}))
    done = quickfix.publish(run["run_id"], cfg)

    assert done["pull_request"].endswith("/pull/1")
    pushed = subprocess.run(["git", "show", f"jarvis/{run['run_id']}:index.html"], cwd=remote,
                            capture_output=True, check=True).stdout
    assert pushed == b"<h1>Hello</h1>\r\n"
    assert (ws / "index.html").read_bytes() == b"<h1>Helo</h1>\r\n"
