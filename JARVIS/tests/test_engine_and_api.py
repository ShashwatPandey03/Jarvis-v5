"""Integration tests for LangGraph workflow, SQLite persistence, approvals, and FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.engine import (
    approve_and_export_patch,
    extract_python_code,
    run_repair_workflow,
)
from app.main import app
from app.memory import MemoryStore
from app.sandbox import SandboxResult

FIXED_CODE = '''"""Sample calculator module with all bugs fixed."""


def add(a: float, b: float) -> float:
    return a + b


def multiply(a: float, b: float) -> float:
    return a * b


def calculate_total(price: float, quantity: int, discount_pct: float = 0.0) -> float:
    if price < 0:
        raise ValueError("price must be non-negative")
    if quantity < 0:
        raise ValueError("quantity must be non-negative")
    if not 0 <= discount_pct <= 100:
        raise ValueError("discount_pct must be between 0 and 100")
    subtotal = price * quantity
    discount_amount = subtotal * (discount_pct / 100.0)
    return round(subtotal - discount_amount, 2)


def safe_divide(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("division by zero")
    return a / b


def average(values: list[float]) -> float:
    if not values:
        raise ValueError("values must not be empty")
    return sum(values) / len(values)
'''

UNSAFE_CODE = "import os\nos.system('echo pwned')\n"


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        ai_provider="ollama",
        ai_model="qwen2.5-coder:3b",
        ollama_base_url="http://127.0.0.1:11434",
        ai_temperature=0.0,
        ai_timeout_seconds=30,
        langsmith_tracing=False,
        docker_image="python:3.11-slim",
        docker_timeout_seconds=10,
        docker_memory_limit="512m",
        docker_cpu_limit="1",
        docker_pids_limit=64,
        docker_user="65534:65534",
        max_candidates=2,
        sqlite_db_path=tmp_path / "jarvis_test.db",
        exports_dir=tmp_path / "exports",
        sample_dir=Path(__file__).resolve().parent.parent / "sample_app",
    )


def _fake_sandbox(candidate_code: str | None = None, settings: Settings | None = None) -> SandboxResult:
    if candidate_code is None:
        return SandboxResult(
            status="FAILED",
            passed=False,
            exit_code=1,
            stdout="",
            stderr="AssertionError: 8 != 15",
            duration_ms=120,
            container_name="sbx-base",
            image="python:3.11-slim",
            security_flags=["--network", "none"],
            error="Container exited with code 1.",
        )
    if "a * b" in candidate_code and "price * quantity" in candidate_code and "b == 0" in candidate_code:
        return SandboxResult(
            status="PASSED",
            passed=True,
            exit_code=0,
            stdout="Ran 9 tests in 0.002s\nOK",
            stderr="",
            duration_ms=140,
            container_name="sbx-pass",
            image="python:3.11-slim",
            security_flags=["--network", "none", "--read-only"],
        )
    return SandboxResult(
        status="FAILED",
        passed=False,
        exit_code=1,
        stdout="",
        stderr="FAIL",
        duration_ms=130,
        container_name="sbx-fail",
        image="python:3.11-slim",
        security_flags=["--network", "none"],
        error="Container exited with code 1.",
    )


def test_extract_python_code_from_markdown_fence() -> None:
    raw = "Here is the fix:\n```python\ndef f():\n    return 1\n```\nDone!"
    assert extract_python_code(raw) == "def f():\n    return 1\n"


def test_full_langgraph_workflow_and_human_export(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    store = MemoryStore(cfg.sqlite_db_path)
    sample_orig = (cfg.sample_dir / "calculator.py").read_text(encoding="utf-8")

    call_counter = {"n": 0}

    class FakeLLM:
        def invoke(self, prompt: str):
            call_counter["n"] += 1
            if "Investigator Agent" in prompt:
                return SimpleNamespace(content="- multiply uses +\n- calculate_total uses -\n- safe_divide missing zero check")
            # First repair attempt returns unsafe code; second returns valid fix
            if "Attempt 2" not in prompt:
                return SimpleNamespace(content=f"```python\n{UNSAFE_CODE}```")
            return SimpleNamespace(content=f"```python\n{FIXED_CODE}```")

    run = run_repair_workflow(
        settings=cfg,
        memory=store,
        max_candidates=2,
        llm_factory=lambda s, t: FakeLLM(),
        docker_runner=_fake_sandbox,
    )

    assert run["status"] == "AWAITING_APPROVAL"
    assert len(run["candidates"]) == 2
    assert run["candidates"][0]["status"] == "REJECTED_SECURITY"
    assert run["candidates"][0]["sandbox"] is None  # never executed in Docker!
    assert run["candidates"][1]["status"] == "VERIFIED_PASS"
    assert run["selected_candidate_id"] == "cand-2"

    # Persist check
    fetched = store.get_run(run["run_id"])
    assert fetched is not None
    assert fetched["selected_candidate_id"] == "cand-2"

    # Human approval exports separately and leaves original file untouched
    approved = approve_and_export_patch(
        run_id=run["run_id"],
        candidate_id="cand-2",
        settings=cfg,
        memory=store,
        docker_runner=_fake_sandbox,
    )
    assert approved["run"]["status"] == "APPROVED_EXPORTED"
    export_code = cfg.exports_dir / approved["export_files"]["code"]
    export_patch = cfg.exports_dir / approved["export_files"]["patch"]
    export_report = cfg.exports_dir / approved["export_files"]["report"]
    assert export_code.exists() and export_patch.exists() and export_report.exists()
    assert (cfg.sample_dir / "calculator.py").read_text(encoding="utf-8") == sample_orig


def test_workflow_stops_safely_when_docker_unavailable(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    store = MemoryStore(cfg.sqlite_db_path)

    def unavail_runner(candidate_code=None, settings=None):
        return SandboxResult(
            status="DOCKER_UNAVAILABLE",
            passed=False,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            container_name=None,
            image="python:3.11-slim",
            security_flags=[],
            error="Docker daemon stopped",
        )

    run = run_repair_workflow(
        settings=cfg,
        memory=store,
        llm_factory=lambda s, t: (_ for _ in ()).throw(AssertionError("LLM must not run when Docker unavailable")),
        docker_runner=unavail_runner,
    )
    assert run["status"] == "DOCKER_UNAVAILABLE"
    assert run["candidates"] == []


def test_api_endpoints_and_path_traversal_protection(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    client = TestClient(app)

    with patch("app.main.load_settings", return_value=cfg):
        assert client.get("/").status_code == 200
        assert client.get("/api/health").json()["version"] == "5.0.0"
        sample = client.get("/api/sample").json()
        assert "def multiply" in sample["source_code"]

        # AST rejection via API
        res_bad = client.post("/api/verify-candidate", json={"code": UNSAFE_CODE})
        assert res_bad.status_code == 200
        assert res_bad.json()["status"] == "REJECTED_SECURITY"
        assert res_bad.json()["sandbox"] is None

        # Path traversal blocked
        assert client.get("/api/exports/..secret").status_code == 400
        assert client.get("/api/exports/%2e%2e%2fconfig.py").status_code in (400, 404)
