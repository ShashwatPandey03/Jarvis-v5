"""Hardened Docker sandbox runner for isolated candidate code verification.

Key guarantees:
- NEVER falls back to executing candidate code on the host machine.
- Returns status='DOCKER_UNAVAILABLE' when Docker CLI, daemon, or image is missing.
- Applies strict isolation flags: --network none, --read-only, --cap-drop ALL,
  --security-opt no-new-privileges, --user 65534:65534, memory/CPU/PID limits,
  noexec tmpfs for /tmp, and read-only workspace bind mount.
- Enforces execution timeout and forcibly removes timed-out containers.
- Always removes temporary workspace directories.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from app.config import Settings, load_settings
from app.languages import LANGUAGES, count_tests, default_test_command


@dataclass(frozen=True)
class SandboxResult:
    """Structured result from a Docker sandbox run."""

    status: str  # PASSED | FAILED | TIMEOUT | DOCKER_UNAVAILABLE | ERROR
    passed: bool
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    container_name: str | None
    image: str
    security_flags: list[str]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


OUTPUT_LIMIT = 12_000


def _run_bounded(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    """Like subprocess.run(capture_output=True), but keeps only the tail of each stream in memory."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    tails = [bytearray(), bytearray()]

    def drain(stream: Any, tail: bytearray) -> None:
        for chunk in iter(lambda: stream.read(65536), b""):
            tail.extend(chunk)
            del tail[:-OUTPUT_LIMIT]

    readers = [threading.Thread(target=drain, args=(s, t), daemon=True)
               for s, t in zip((proc.stdout, proc.stderr), tails)]
    for reader in readers:
        reader.start()
    expired = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        expired = True
        proc.kill()
        proc.wait()
    for reader in readers:
        reader.join(timeout=5)
    out, err = (t.decode("utf-8", errors="replace") for t in tails)
    if expired:
        raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def _docker_executable() -> str | None:
    return shutil.which("docker")


def check_docker_status(settings: Settings | None = None, image: str | None = None) -> dict[str, Any]:
    """Check whether Docker CLI, daemon, sandbox image (and runtime, if set) are ready."""
    cfg = settings or load_settings()
    if image:
        cfg = replace(cfg, docker_image=image)
    docker_bin = _docker_executable()

    if not docker_bin:
        return {
            "docker_ready": False,
            "cli_found": False,
            "daemon_running": False,
            "image_present": False,
            "image": cfg.docker_image,
            "docker_version": None,
            "error": "Docker CLI not found in PATH.",
            "hint": "Install Docker Desktop (https://www.docker.com/products/docker-desktop/) and restart your terminal.",
        }

    version: str | None = None
    try:
        info_proc = subprocess.run(
            [docker_bin, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception as exc:
        return {
            "docker_ready": False,
            "cli_found": True,
            "daemon_running": False,
            "image_present": False,
            "image": cfg.docker_image,
            "docker_version": None,
            "error": f"Failed to contact Docker daemon: {exc}",
            "hint": "Start Docker Desktop / Docker Engine and try again.",
        }

    if info_proc.returncode != 0:
        err_text = (info_proc.stderr or info_proc.stdout).strip()
        return {
            "docker_ready": False,
            "cli_found": True,
            "daemon_running": False,
            "image_present": False,
            "image": cfg.docker_image,
            "docker_version": None,
            "error": err_text or "Docker daemon is not running.",
            "hint": "Start Docker Desktop / Docker Engine and wait until it reports healthy.",
        }

    version = info_proc.stdout.strip() or None

    try:
        img_proc = subprocess.run(
            [docker_bin, "image", "inspect", cfg.docker_image],
            capture_output=True,
            text=True,
            timeout=10,
        )
        image_present = img_proc.returncode == 0
    except Exception:
        image_present = False

    if not image_present:
        return {
            "docker_ready": False,
            "cli_found": True,
            "daemon_running": True,
            "image_present": False,
            "image": cfg.docker_image,
            "docker_version": version,
            "error": f"Sandbox image '{cfg.docker_image}' is not available locally.",
            "hint": f"Pull the image first: docker pull {cfg.docker_image}",
        }

    if cfg.sandbox_runtime:
        try:
            rt = subprocess.run(
                [docker_bin, "info", "--format", "{{range $k, $v := .Runtimes}}{{$k}} {{end}}"],
                capture_output=True, text=True, timeout=10,
            )
            runtimes = rt.stdout.split()
        except Exception:
            runtimes = []
        if cfg.sandbox_runtime not in runtimes:
            # Fail closed: never silently downgrade to a weaker runtime.
            return {
                "docker_ready": False,
                "cli_found": True,
                "daemon_running": True,
                "image_present": True,
                "image": cfg.docker_image,
                "docker_version": version,
                "error": f"SANDBOX_RUNTIME '{cfg.sandbox_runtime}' is not registered with Docker.",
                "hint": "Register the runtime in Docker's daemon.json, or clear SANDBOX_RUNTIME.",
            }

    return {
        "docker_ready": True,
        "cli_found": True,
        "daemon_running": True,
        "image_present": True,
        "image": cfg.docker_image,
        "docker_version": version,
        "error": None,
        "hint": None,
    }


def build_docker_run_args(
    *,
    container_name: str,
    mount_dir: Path | None,
    command: list[str],
    settings: Settings,
    pids_limit: int | None = None,
    tmpfs_size: str = "64m",
    tmpfs_exec: bool = False,
    extra_env: dict[str, str] | None = None,
) -> tuple[list[str], list[str]]:
    """Construct hardened `docker run` arguments and return (full_cmd, security_flags)."""
    security_flags = [
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        settings.docker_memory_limit,
        "--memory-swap",
        settings.docker_memory_limit,
        "--cpus",
        str(settings.docker_cpu_limit),
        "--pids-limit",
        str(pids_limit or settings.docker_pids_limit),
        "--user",
        settings.docker_user,
        "--tmpfs",
        f"/tmp:rw,{'exec' if tmpfs_exec else 'noexec'},nosuid,size={tmpfs_size}",
    ]
    if settings.sandbox_runtime:
        security_flags += ["--runtime", settings.sandbox_runtime]

    cmd = ["docker", "run", "--name", container_name, *security_flags]
    cmd.extend(["-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp"])

    for key, value in (extra_env or {}).items():
        cmd.extend(["-e", f"{key}={value}"])

    if mount_dir is not None:
        cmd.extend(["-v", f"{mount_dir.resolve()}:/workspace:ro", "-w", "/workspace"])

    cmd.append(settings.docker_image)
    cmd.extend(command)
    return cmd, security_flags


def _force_remove_container(docker_bin: str, container_name: str) -> None:
    """Best-effort cleanup for containers that timed out or hung."""
    try:
        subprocess.run(
            [docker_bin, "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        pass


def _make_world_readable(root: Path) -> None:
    """Ensure non-root container UID (65534:65534) can read staged workspace files."""
    for dirpath, dirnames, filenames in os.walk(root):
        os.chmod(dirpath, 0o755)
        for dirname in dirnames:
            os.chmod(Path(dirpath) / dirname, 0o755)
        for filename in filenames:
            os.chmod(Path(dirpath) / filename, 0o644)


def run_in_docker(
    *,
    command: list[str],
    mount_dir: Path | None = None,
    settings: Settings | None = None,
    skip_status_check: bool = False,
    **run_options: Any,
) -> SandboxResult:
    """Execute a command inside a hardened Docker container with timeout and cleanup."""
    cfg = settings or load_settings()
    docker_bin = _docker_executable()
    container_name = f"jarvis-sbx-{uuid.uuid4().hex[:12]}"

    if not skip_status_check:
        status = check_docker_status(cfg)
        if not status["docker_ready"]:
            return SandboxResult(
                status="DOCKER_UNAVAILABLE",
                passed=False,
                exit_code=None,
                stdout="",
                stderr="",
                duration_ms=0,
                container_name=None,
                image=cfg.docker_image,
                security_flags=[],
                error=f"{status['error']} {status.get('hint') or ''}".strip(),
            )
    elif not docker_bin:
        return SandboxResult(
            status="DOCKER_UNAVAILABLE",
            passed=False,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            container_name=None,
            image=cfg.docker_image,
            security_flags=[],
            error="Docker CLI not found in PATH.",
        )

    cmd, security_flags = build_docker_run_args(
        container_name=container_name,
        mount_dir=mount_dir,
        command=command,
        settings=cfg,
        **run_options,
    )
    if docker_bin:
        cmd[0] = docker_bin

    start = time.perf_counter()
    try:
        proc = _run_bounded(cmd, cfg.docker_timeout_seconds)
        duration_ms = int((time.perf_counter() - start) * 1000)
        passed = proc.returncode == 0
        return SandboxResult(
            status="PASSED" if passed else "FAILED",
            passed=passed,
            exit_code=proc.returncode,
            stdout=(proc.stdout or "")[-12_000:],
            stderr=(proc.stderr or "")[-12_000:],
            duration_ms=duration_ms,
            container_name=container_name,
            image=cfg.docker_image,
            security_flags=security_flags,
            error=None if passed else f"Container exited with code {proc.returncode}.",
        )
    except subprocess.TimeoutExpired as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        _force_remove_container(docker_bin or "docker", container_name)
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return SandboxResult(
            status="TIMEOUT",
            passed=False,
            exit_code=None,
            stdout=stdout[-12_000:],
            stderr=stderr[-12_000:],
            duration_ms=duration_ms,
            container_name=container_name,
            image=cfg.docker_image,
            security_flags=security_flags,
            error=f"Execution timed out after {cfg.docker_timeout_seconds}s; container force-removed.",
        )
    except FileNotFoundError:
        return SandboxResult(
            status="DOCKER_UNAVAILABLE",
            passed=False,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            container_name=None,
            image=cfg.docker_image,
            security_flags=[],
            error="Docker executable not found.",
        )
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        _force_remove_container(docker_bin or "docker", container_name)
        return SandboxResult(
            status="ERROR",
            passed=False,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=duration_ms,
            container_name=container_name,
            image=cfg.docker_image,
            security_flags=security_flags,
            error=str(exc),
        )


def run_sandbox_selftest(settings: Settings | None = None) -> SandboxResult:
    """Run a harmless verification command inside the hardened container."""
    return run_in_docker(
        command=[
            "python",
            "-c",
            "import os, sys; print(f'JARVIS sandbox running | uid={os.getuid()} | py={sys.version.split()[0]}')",
        ],
        mount_dir=None,
        settings=settings,
    )


def run_sample_tests_in_docker(
    *,
    candidate_code: str | None = None,
    settings: Settings | None = None,
) -> SandboxResult:
    """Stage sample_app (optionally replacing calculator.py with candidate_code) and run unittest inside Docker.

    Uses Python's built-in `unittest` module so `python:3.11-slim` works out of the box
    without installing packages inside the isolated container.
    """
    cfg = settings or load_settings()

    # Check Docker readiness before creating temp files
    status = check_docker_status(cfg)
    if not status["docker_ready"]:
        return SandboxResult(
            status="DOCKER_UNAVAILABLE",
            passed=False,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            container_name=None,
            image=cfg.docker_image,
            security_flags=[],
            error=f"{status['error']} {status.get('hint') or ''}".strip(),
        )

    temp_dir = Path(tempfile.mkdtemp(prefix="jarvis_stage_"))
    try:
        staged_app = temp_dir / "sample_app"
        shutil.copytree(
            cfg.sample_dir,
            staged_app,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        if candidate_code is not None:
            target_path = staged_app / cfg.sample_target_file
            target_path.write_text(candidate_code, encoding="utf-8")

        _make_world_readable(temp_dir)

        return run_in_docker(
            command=[
                "python",
                "-B",
                "-m",
                "unittest",
                "discover",
                "-s",
                "/workspace/sample_app/tests",
                "-t",
                "/workspace",
                "-v",
            ],
            mount_dir=temp_dir,
            settings=cfg,
            skip_status_check=True,
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _skip_in_stage(directory: str, names: list[str]) -> list[str]:
    """Never copy VCS metadata, caches or symlinks (they could point at host files)."""
    skip = {".git", "__pycache__", ".pytest_cache", "node_modules", ".env"}
    return [n for n in names if n in skip or n.endswith(".pyc") or (Path(directory) / n).is_symlink()]


def run_project_tests(
    project: Any,
    changes: dict[str, str] | None = None,
    settings: Settings | None = None,
) -> SandboxResult:
    """Stage a project (with optional candidate file changes) and run its tests in the sandbox."""
    cfg = settings or load_settings()
    lang = LANGUAGES[project.language]
    image = lang.image if project.language != "python" else cfg.docker_image
    run_cfg = replace(
        cfg,
        docker_image=image,
        docker_timeout_seconds=max(cfg.docker_timeout_seconds, lang.min_timeout),
    )

    if not project.tests:
        return SandboxResult(
            status="ERROR", passed=False, exit_code=None, stdout="", stderr="", duration_ms=0,
            container_name=None, image=image, security_flags=[], error="This project has no tests to run.",
        )

    status = check_docker_status(run_cfg)
    if not status["docker_ready"]:
        return SandboxResult(
            status="DOCKER_UNAVAILABLE", passed=False, exit_code=None, stdout="", stderr="",
            duration_ms=0, container_name=None, image=image, security_flags=[],
            error=f"{status['error']} {status.get('hint') or ''}".strip(),
        )

    temp_dir = Path(tempfile.mkdtemp(prefix="jarvis_stage_"))
    try:
        stage = temp_dir / "project"
        shutil.copytree(project.root, stage, ignore=_skip_in_stage)
        for rel, code in (changes or {}).items():
            target = (stage / rel).resolve()
            if stage.resolve() not in target.parents:
                raise ValueError(f"Unsafe path in patch: {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
        _make_world_readable(temp_dir)
        return run_in_docker(
            command=project.test_command or default_test_command(project.language, project.tests),
            mount_dir=stage,
            settings=run_cfg,
            skip_status_check=True,
            pids_limit=max(cfg.docker_pids_limit, lang.pids),
            tmpfs_size=lang.tmpfs_size,
            tmpfs_exec=lang.tmpfs_exec,
            extra_env=lang.env,
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def tests_in_output(language: str, result: Any) -> int | None:
    return count_tests(language, f"{result.stdout}\n{result.stderr}")
