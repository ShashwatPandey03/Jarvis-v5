"""Live Docker integration tests (skipped automatically if Docker or image is unavailable)."""

import pytest

from app.sandbox import (
    check_docker_status,
    run_in_docker,
    run_sample_tests_in_docker,
    run_sandbox_selftest,
)

VALID_FIX = '''"""Sample calculator module with all bugs fixed."""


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
        raise ValueError("division by zero is not allowed")
    return a / b


def average(values: list[float]) -> float:
    if not values:
        raise ValueError("values must not be empty")
    return sum(values) / len(values)
'''


def _require_docker() -> None:
    status = check_docker_status()
    if not status["docker_ready"]:
        pytest.skip(f"Docker sandbox not ready: {status['error']}")


def test_live_sandbox_selftest_runs_as_non_root() -> None:
    _require_docker()
    res = run_sandbox_selftest()
    assert res.passed is True
    assert "JARVIS sandbox running" in res.stdout
    assert "uid=65534" in res.stdout


def test_live_baseline_fails_in_docker() -> None:
    _require_docker()
    res = run_sample_tests_in_docker(candidate_code=None)
    assert res.status == "FAILED"
    assert res.passed is False
    assert "test_multiply_basic" in (res.stderr + res.stdout)


def test_live_valid_fix_passes_in_docker() -> None:
    _require_docker()
    res = run_sample_tests_in_docker(candidate_code=VALID_FIX)
    assert res.status == "PASSED"
    assert res.passed is True
    assert "OK" in (res.stderr + res.stdout)


def test_live_container_filesystem_is_read_only_and_network_disabled() -> None:
    _require_docker()
    ro_check = run_in_docker(
        command=[
            "python",
            "-c",
            "open('/test_write', 'w').write('x')",
        ]
    )
    assert ro_check.passed is False
    assert "Read-only file system" in ro_check.stderr or "PermissionError" in ro_check.stderr

    net_check = run_in_docker(
        command=[
            "python",
            "-c",
            "import socket; s=socket.socket(); s.settimeout(2); s.connect(('1.1.1.1', 53))",
        ]
    )
    assert net_check.passed is False
