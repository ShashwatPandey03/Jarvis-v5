"""Unit tests for AST static security screening."""

from app.security import screen_code


def test_valid_calculator_code_passes() -> None:
    code = """
import math

def multiply(a: float, b: float) -> float:
    return math.fsum([a * b])
"""
    report = screen_code(code)
    assert report.safe is True
    assert report.findings == []
    assert report.ast_nodes > 0


def test_syntax_error_is_rejected() -> None:
    report = screen_code("def broken(:\n    pass\n")
    assert report.safe is False
    assert any(f.rule == "SYNTAX_ERROR" for f in report.findings)


def test_restricted_imports_are_blocked() -> None:
    for snippet in (
        "import os\nos.system('id')\n",
        "import subprocess\n",
        "from socket import socket\n",
        "import urllib.request\n",
        "from . import secret\n",
    ):
        report = screen_code(snippet)
        assert report.safe is False, f"Expected blocked: {snippet}"


def test_dangerous_calls_and_dunder_escapes_are_blocked() -> None:
    for snippet in (
        "eval('1+1')\n",
        "exec('x=1')\n",
        "open('/etc/passwd').read()\n",
        "__import__('os').system('ls')\n",
        "x = ().__class__.__bases__[0].__subclasses__()\n",
        "cls = type('Hack', (), {})\n",
    ):
        report = screen_code(snippet)
        assert report.safe is False, f"Expected blocked: {snippet}"


def test_empty_code_rejected() -> None:
    report = screen_code("   \n\t ")
    assert report.safe is False
    assert any(f.rule == "EMPTY_CODE" for f in report.findings)
