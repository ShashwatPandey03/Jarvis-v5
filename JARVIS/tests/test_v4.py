"""v4 features: retry loop, multi-file repos, languages, fix memory, apply/rollback, draft PR, API guards.

Container tests run for real when Docker and the images are available, else they skip.
The LLM is scripted, so these check the pipeline and not model quality.
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import gitops, projects
from app.config import load_settings
from app.engine import approve_and_export_patch, parse_patch, run_repair_workflow
from app.fixmemory import FixMemory
from app.languages import LANGUAGES, count_tests
from app.main import app
from app.sandbox import check_docker_status, run_project_tests
from app.security import screen_changes

SOLUTIONS = projects.BENCHMARK_DIR.parent / "solutions"


@pytest.fixture
def cfg(tmp_path: Path):
    return replace(load_settings(), sqlite_db_path=tmp_path / "t.db", exports_dir=tmp_path / "exports",
                   workspaces_override=tmp_path / "ws", ai_provider="ollama", sandbox_runtime="")


def _need(cfg, language: str) -> None:
    image = cfg.docker_image if language == "python" else LANGUAGES[language].image
    status = check_docker_status(cfg, image=image)
    if not status["docker_ready"]:
        pytest.skip(status["error"])


def _reply(case: str, project) -> str:
    out = []
    for rel in project.files:
        fix = SOLUTIONS / case / rel
        if fix.is_file():
            out.append(f"### FILE: {rel}\n```\n{fix.read_text(encoding='utf-8')}```")
    return "\n".join(out)


def _llm(*repairs: str):
    queue = list(repairs)
    prompts: list[str] = []

    class Fake:
        def invoke(self, prompt):
            prompts.append(prompt)
            if "Investigator Agent" in prompt:
                return SimpleNamespace(content="- hypothesis")
            return SimpleNamespace(content=queue.pop(0) if len(queue) > 1 else queue[0])

    return (lambda s, t: Fake()), prompts


@pytest.mark.parametrize("case", projects.list_examples())
def test_every_example_fails_then_passes_in_sandbox(cfg, case):
    project = projects.import_example(case, cfg)
    _need(cfg, project.language)
    fixed = {p: (SOLUTIONS / case / p).read_text(encoding="utf-8") for p in project.files if (SOLUTIONS / case / p).is_file()}
    before = run_project_tests(project, None, cfg)
    after = run_project_tests(project, fixed, cfg)
    assert not before.passed
    assert after.passed, after.stdout + after.stderr


def test_reflection_loop_repairs_multifile_project_on_second_round(cfg):
    project = projects.import_example("py_inventory", cfg)
    _need(cfg, "python")
    wrong = "### FILE: inventory/stock.py\n```python\n" + project.files["inventory/stock.py"] + "# no-op\n```"
    factory, prompts = _llm(wrong, _reply("py_inventory", project))
    run = run_repair_workflow(settings=cfg, project_id=project.id, llm_factory=factory,
                              max_candidates=1, max_iterations=3)
    assert run["status"] == "AWAITING_APPROVAL", run["candidates"]
    assert run["iteration"] == 2
    assert [c["status"] for c in run["candidates"]] == ["TEST_FAILED", "VERIFIED_PASS"]
    assert "Why Your Previous Patches Failed" in prompts[-1]
    assert any(t["agent"] == "Reflector" for t in run["trace"])


def test_loop_stops_at_max_iterations(cfg):
    project = projects.import_example("py_intervals", cfg)
    _need(cfg, "python")
    factory, _ = _llm("```python\ndef merge(intervals):\n    return []\n```")
    run = run_repair_workflow(settings=cfg, project_id=project.id, llm_factory=factory,
                              max_candidates=1, max_iterations=2)
    assert run["status"] == "NO_VERIFIED_PATCH"
    assert run["iteration"] == 2


def test_approve_remember_apply_rollback_and_draft_pr(cfg, monkeypatch):
    project = projects.import_example("py_inventory", cfg)
    _need(cfg, "python")
    original = dict(project.files)
    factory, _ = _llm(_reply("py_inventory", project))
    run = run_repair_workflow(settings=cfg, project_id=project.id, llm_factory=factory, max_candidates=1)
    with pytest.raises(ValueError):
        gitops.apply_patch(run["run_id"], cfg)  # not approved yet
    approve_and_export_patch(run_id=run["run_id"], candidate_id="cand-1", settings=cfg)
    assert FixMemory(cfg).count() == 1
    assert projects.load_project(project.id, cfg).files == original

    gitops.apply_patch(run["run_id"], cfg)
    assert projects.load_project(project.id, cfg).files != original

    # Draft PR with GitHub and `git push` faked; everything else is real.
    (cfg.workspaces_dir / f"{project.id}.origin").write_text("me/demo", encoding="utf-8")
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    calls, real_git = [], gitops.git

    def fake_api(method, path, **kw):
        calls.append((method, path, kw.get("json")))
        return {"default_branch": "main", "html_url": "https://github.com/me/demo/pull/1"}

    def fake_git(cwd, *args, auth=False):
        if args[0] == "push":
            calls.append(("push", args[-1], None))
            return ""
        return real_git(cwd, *args, auth=auth)

    monkeypatch.setattr(gitops, "_api", fake_api)
    monkeypatch.setattr(gitops, "git", fake_git)
    assert gitops.open_draft_pr(run["run_id"], cfg)["pull_request"].endswith("/pull/1")
    assert calls[-1][2]["draft"] is True
    assert "test-token" not in (project.root / ".git" / "config").read_text()

    gitops.rollback(run["run_id"], cfg)
    assert projects.load_project(project.id, cfg).files == original

    # The approved fix is recalled for a similar failure.
    factory, prompts = _llm(_reply("py_inventory", project))
    again = run_repair_workflow(settings=cfg, project_id=project.id, llm_factory=factory, max_candidates=1)
    assert again["similar_fixes"]
    assert "Similar Approved Fixes From Memory" in prompts[-1]


def test_apply_keeps_crlf_line_endings(cfg):
    project = projects.import_example("py_intervals", cfg)
    _need(cfg, "python")
    path = project.root / "intervals.py"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    factory, _ = _llm(_reply("py_intervals", project).split("\n", 1)[1])
    run = run_repair_workflow(settings=cfg, project_id=project.id, llm_factory=factory, max_candidates=1)
    approve_and_export_patch(run_id=run["run_id"], candidate_id="cand-1", settings=cfg)
    gitops.apply_patch(run["run_id"], cfg)
    data = path.read_bytes()
    assert b"sorted(intervals)" in data
    assert data.count(b"\n") == data.count(b"\r\n")


def test_stale_run_cannot_be_approved(cfg):
    project = projects.import_example("py_intervals", cfg)
    _need(cfg, "python")
    factory, _ = _llm(_reply("py_intervals", project).split("\n", 1)[1])
    run = run_repair_workflow(settings=cfg, project_id=project.id, llm_factory=factory, max_candidates=1)
    (project.root / "intervals.py").write_text("changed = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed since"):
        approve_and_export_patch(run_id=run["run_id"], candidate_id="cand-1", settings=cfg)


def test_patch_parser_cannot_edit_tests_or_escape(cfg):
    project = projects.import_example("py_inventory", cfg)
    raw = "".join(f"### FILE: {p}\n```python\nx = 1\n```\n" for p in
                  ["tests/test_inventory.py", "../../evil.py", "inventory/stock.py"])
    changes, rejected = parse_patch(raw, project)
    assert list(changes) == ["inventory/stock.py"]
    assert rejected == ["tests/test_inventory.py", "../../evil.py"]


@pytest.mark.parametrize("language,bad", [
    ("python", "import os\n"),
    ("javascript", "require('child_process').execSync('id')\n"),
    ("typescript", "import fs from 'node:fs';\n"),
    ("java", "class A { void f() throws Exception { Runtime.getRuntime().exec(\"id\"); } }\n"),
    ("go", 'package p\nimport "os/exec"\n'),
])
def test_screen_rejects_newly_introduced_danger(language, bad):
    assert not screen_changes(language, {"f": ""}, {"f": bad})["safe"]


def test_screen_allows_what_the_project_already_did():
    original = "import os\n\ndef f():\n    return os.name\n"
    assert screen_changes("python", {"a.py": original}, {"a.py": original + "\n"})["safe"]
    assert not screen_changes("python", {"a.py": original}, {"a.py": original + "import socket\n"})["safe"]


def test_count_tests():
    assert count_tests("python", "Ran 9 tests in 0.1s") == 9
    assert count_tests("javascript", "# tests 3\n") == 3


def test_symlinks_are_never_loaded(cfg, tmp_path):
    secret = tmp_path / "secret.py"
    secret.write_text("TOKEN = 'x'\n")
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("x = 1\n")
    try:
        (src / "leak.py").symlink_to(secret)
    except OSError:
        pytest.skip("symlinks need extra privileges on this OS")
    assert list(projects.import_directory(src, "p1", cfg).files) == ["a.py"]


@pytest.mark.parametrize("url", ["file:///etc", "https://evil.com/a/b", "https://github.com/a/b/../..",
                                 "https://github.com/-x/y"])
def test_bad_github_urls(url):
    with pytest.raises(ValueError):
        gitops.parse_github_url(url)


def test_api_blocks_cross_site_and_rebinding(cfg):
    client = TestClient(app)
    with patch("app.main.load_settings", return_value=cfg):
        assert client.post("/api/projects/example", json={"name": "js_cart"},
                           headers={"origin": "https://evil.example"}).status_code == 403
        assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400
        assert client.post("/api/projects/example", json={"name": "js_cart"}).status_code == 200
        assert client.get("/api/projects/js_cart").json()["language"] == "javascript"
        assert client.get("/api/projects/nope").status_code == 404
        assert client.get("/api/memory").json()["approved_fixes"] == 0


def test_missing_runtime_fails_closed(cfg):
    _need(cfg, "python")
    status = check_docker_status(replace(cfg, sandbox_runtime="no-such-runtime"))
    assert status["docker_ready"] is False


def test_real_ollama_client_against_stub_server(cfg):
    """Exercises the real langchain-ollama HTTP path (stub server, no model)."""
    project = projects.import_example("py_intervals", cfg)
    _need(cfg, "python")
    fix = (SOLUTIONS / "py_intervals" / "intervals.py").read_text(encoding="utf-8")

    class Stub(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            prompt = body["messages"][-1]["content"]
            text = "- bug" if "Investigator Agent" in prompt else f"```python\n{fix}```"
            out = json.dumps({"model": body["model"], "created_at": "2026-01-01T00:00:00Z",
                              "message": {"role": "assistant", "content": text},
                              "done": True, "done_reason": "stop"}) + "\n"
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(out.encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        run = run_repair_workflow(
            settings=replace(cfg, ollama_base_url=f"http://127.0.0.1:{server.server_port}"),
            project_id=project.id, max_candidates=1)
    finally:
        server.shutdown()
    assert run["status"] == "AWAITING_APPROVAL", run["error"]
