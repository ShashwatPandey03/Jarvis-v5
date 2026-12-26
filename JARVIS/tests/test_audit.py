"""Regression tests for problems found in the audit."""

from dataclasses import replace

from app.config import load_settings
from app.engine import run_repair_workflow
from app.providers import build_chat_model
from app.sandbox import _run_bounded
from app.security import screen_changes, screen_code


def test_reexported_system_modules_are_blocked():
    assert not screen_code("from dataclasses import sys\n").safe
    assert not screen_code("import dataclasses\nx = dataclasses.sys.modules\n").safe


def test_patch_cannot_import_tests():
    bad = "import tests.test_inventory as t\n"
    assert not screen_changes("python", {"a.py": "x = 1\n"}, {"a.py": bad}, {"a"})["safe"]
    assert not screen_code("from sample_app.tests import test_calculator\n").safe


def test_huge_output_is_truncated_in_memory():
    import sys
    proc = _run_bounded([sys.executable, "-c", "print('x' * 5_000_000)"], 30)
    assert proc.returncode == 0 and len(proc.stdout) <= 12_000


def test_ollama_context_is_set_and_oversize_prompt_stops(tmp_path):
    cfg = replace(load_settings(), ai_provider="ollama", ollama_num_ctx=8192)
    assert build_chat_model(cfg).num_ctx == 8192
    from types import SimpleNamespace
    from app.sandbox import SandboxResult
    fail = SandboxResult("FAILED", False, 1, "", "boom", 1, None, "i", [])
    small = replace(cfg, ollama_num_ctx=300, sqlite_db_path=tmp_path / "d.db")
    llm = SimpleNamespace(invoke=lambda p: SimpleNamespace(content="- cause"))
    run = run_repair_workflow(settings=small, llm_factory=lambda s, t: llm, docker_runner=lambda **k: fail)
    assert run["status"] == "PROVIDER_ERROR" and "OLLAMA_NUM_CTX" in run["error"]


def test_retry_with_large_project_still_fits_default_context(tmp_path):
    """Sources, long failure log and retry feedback must all fit in 8192 tokens."""
    from types import SimpleNamespace
    from app.sandbox import SandboxResult
    fail = SandboxResult("FAILED", False, 1, "", "E" * 12_000, 1, None, "i", [])
    cfg = replace(load_settings(), ai_provider="ollama", ollama_num_ctx=8192, sqlite_db_path=tmp_path / "d.db")
    ws = replace(cfg, workspaces_override=tmp_path / "ws")
    src = tmp_path / "big"
    (src / "tests").mkdir(parents=True)
    for i in range(8):
        (src / f"m{i}.py").write_text("# filler\n" * 600)
    (src / "tests" / "test_m.py").write_text("# t\n" * 3000)
    from app import projects
    projects.import_directory(src, "big", ws)
    reply = "### FILE: m0.py\n```python\nx = 1\n```"
    llm = SimpleNamespace(invoke=lambda p: SimpleNamespace(content=reply))
    import app.engine as engine
    original = engine.run_project_tests
    engine.run_project_tests = lambda *a, **k: fail
    try:
        run = run_repair_workflow(settings=ws, project_id="big", llm_factory=lambda s, t: llm,
                                  max_candidates=1, max_iterations=3)
    finally:
        engine.run_project_tests = original
    assert run["iteration"] == 3, run["error"]
