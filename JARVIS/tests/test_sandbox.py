"""Unit tests for hardened Docker sandbox runner (mocked daemon scenarios)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from app.config import Settings
from app.sandbox import (
    build_docker_run_args,
    check_docker_status,
    run_in_docker,
    run_sample_tests_in_docker,
)


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        ai_provider="ollama",
        ai_model="qwen2.5-coder:3b",
        ollama_base_url="http://127.0.0.1:11434",
        ai_temperature=0.0,
        ai_timeout_seconds=30,
        langsmith_tracing=False,
        docker_image="python:3.11-slim",
        docker_timeout_seconds=5,
        docker_memory_limit="512m",
        docker_cpu_limit="1",
        docker_pids_limit=64,
        docker_user="65534:65534",
        max_candidates=2,
        sqlite_db_path=tmp_path / "test.db",
        exports_dir=tmp_path / "exports",
        sample_dir=Path(__file__).resolve().parent.parent / "sample_app",
    )


def test_build_docker_run_args_enforces_hardening_flags(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    cmd, flags = build_docker_run_args(
        container_name="jarvis-sbx-test",
        mount_dir=tmp_path,
        command=["python", "-V"],
        settings=cfg,
    )
    joined = " ".join(cmd)
    assert "--rm" in flags
    assert "--network none" in joined
    assert "--read-only" in joined
    assert "--cap-drop ALL" in joined
    assert "--security-opt no-new-privileges" in joined
    assert "--memory 512m" in joined
    assert "--memory-swap 512m" in joined
    assert "--cpus 1" in joined
    assert "--pids-limit 64" in joined
    assert "--user 65534:65534" in joined
    assert "/tmp:rw,noexec,nosuid,size=64m" in joined
    assert f"{tmp_path.resolve()}:/workspace:ro" in joined


def test_docker_unavailable_fails_safely_without_host_execution(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    with patch("app.sandbox._docker_executable", return_value=None):
        status = check_docker_status(cfg)
        assert status["docker_ready"] is False
        assert status["cli_found"] is False

        result = run_sample_tests_in_docker(candidate_code="def multiply(a,b): return a*b", settings=cfg)
        assert result.status == "DOCKER_UNAVAILABLE"
        assert result.passed is False
        assert result.exit_code is None


def test_timeout_triggers_force_remove_container_cleanup(tmp_path: Path) -> None:
    cfg = _test_settings(tmp_path)
    called_cmds: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        called_cmds.append(list(cmd))
        if "run" in cmd:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5, output=b"partial", stderr=b"")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("app.sandbox._docker_executable", return_value="/usr/bin/docker"),
        patch("app.sandbox.subprocess.run", side_effect=fake_run),
        patch("app.sandbox._run_bounded", side_effect=lambda cmd, timeout: fake_run(cmd)),
    ):
        result = run_in_docker(
            command=["python", "-c", "while True: pass"],
            mount_dir=None,
            settings=cfg,
            skip_status_check=True,
        )

    assert result.status == "TIMEOUT"
    assert result.passed is False
    assert result.container_name is not None
    # Verify cleanup called `docker rm -f <container_name>`
    cleanup_calls = [c for c in called_cmds if "rm" in c and "-f" in c]
    assert len(cleanup_calls) == 1
    assert cleanup_calls[0][-1] == result.container_name
