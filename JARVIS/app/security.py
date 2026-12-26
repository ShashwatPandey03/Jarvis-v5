"""AST-based static security screening for AI-generated candidate Python patches.

NOTE: Static AST screening is a defense-in-depth gate before running code in the
Docker sandbox. It is NOT a substitute for container isolation or a full security audit.
"""

from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass

MAX_CODE_BYTES = 64_000
MAX_AST_NODES = 2_500

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        "collections",
        "dataclasses",
        "decimal",
        "fractions",
        "functools",
        "itertools",
        "math",
        "numbers",
        "re",
        "statistics",
        "string",
        "typing",
    }
)

BLOCKED_CALLS: frozenset[str] = frozenset(
    {
        "__import__",
        "breakpoint",
        "compile",
        "delattr",
        "eval",
        "exec",
        "exit",
        "getattr",
        "globals",
        "help",
        "input",
        "locals",
        "memoryview",
        "open",
        "quit",
        "setattr",
        "vars",
    }
)

BLOCKED_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "__bases__",
        "__builtins__",
        "__class__",
        "__closure__",
        "__code__",
        "__dict__",
        "__globals__",
        "__loader__",
        "__mro__",
        "__spec__",
        "__subclasses__",
        "gi_frame",
        "cr_frame",
        "f_builtins",
        "f_globals",
        "f_locals",
    }
)


@dataclass(frozen=True)
class SecurityFinding:
    severity: str  # "critical" | "high" | "medium"
    rule: str
    message: str
    line: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class SecurityReport:
    safe: bool
    findings: list[SecurityFinding]
    ast_nodes: int
    code_bytes: int

    def to_dict(self) -> dict:
        return {
            "safe": self.safe,
            "findings": [f.to_dict() for f in self.findings],
            "ast_nodes": self.ast_nodes,
            "code_bytes": self.code_bytes,
        }


def _root_module(name: str) -> str:
    return name.split(".", 1)[0]


def screen_code(code: str, allowed_imports: frozenset[str] = ALLOWED_IMPORTS) -> SecurityReport:
    """Parse and statically inspect candidate Python code before sandbox execution."""
    findings: list[SecurityFinding] = []
    encoded_len = len(code.encode("utf-8"))

    if not code or not code.strip():
        findings.append(
            SecurityFinding(
                severity="high",
                rule="EMPTY_CODE",
                message="Candidate code is empty.",
            )
        )
        return SecurityReport(safe=False, findings=findings, ast_nodes=0, code_bytes=encoded_len)

    if encoded_len > MAX_CODE_BYTES:
        findings.append(
            SecurityFinding(
                severity="high",
                rule="CODE_TOO_LARGE",
                message=f"Candidate code exceeds {MAX_CODE_BYTES} bytes ({encoded_len} bytes).",
            )
        )
        return SecurityReport(safe=False, findings=findings, ast_nodes=0, code_bytes=encoded_len)

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        findings.append(
            SecurityFinding(
                severity="high",
                rule="SYNTAX_ERROR",
                message=f"Python syntax error: {exc.msg}",
                line=exc.lineno,
            )
        )
        return SecurityReport(safe=False, findings=findings, ast_nodes=0, code_bytes=encoded_len)

    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        findings.append(
            SecurityFinding(
                severity="high",
                rule="AST_TOO_COMPLEX",
                message=f"Candidate AST has {len(nodes)} nodes (limit: {MAX_AST_NODES}).",
            )
        )

    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = _root_module(alias.name)
                if root not in allowed_imports:
                    findings.append(
                        SecurityFinding(
                            severity="critical",
                            rule="RESTRICTED_IMPORT",
                            message=f"Import '{alias.name}' is not in the sandbox allowlist.",
                            line=node.lineno,
                        )
                    )

        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        rule="RELATIVE_IMPORT",
                        message="Relative imports are blocked in candidate patches.",
                        line=node.lineno,
                    )
                )
                continue
            if node.module:
                root = _root_module(node.module)
                if root not in allowed_imports:
                    findings.append(
                        SecurityFinding(
                            severity="critical",
                            rule="RESTRICTED_IMPORT",
                            message=f"Import from '{node.module}' is not in the sandbox allowlist.",
                            line=node.lineno,
                        )
                    )

        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in BLOCKED_CALLS:
                    findings.append(
                        SecurityFinding(
                            severity="critical",
                            rule="BLOCKED_CALL",
                            message=f"Call to '{node.func.id}()' is prohibited.",
                            line=node.lineno,
                        )
                    )
                elif node.func.id == "type" and len(node.args) == 3:
                    findings.append(
                        SecurityFinding(
                            severity="high",
                            rule="DYNAMIC_TYPE_CREATION",
                            message="3-argument type() dynamic class creation is prohibited.",
                            line=node.lineno,
                        )
                    )
            elif isinstance(node.func, ast.Attribute) and node.func.attr in BLOCKED_ATTRIBUTES:
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        rule="BLOCKED_ATTRIBUTE_CALL",
                        message=f"Calling restricted attribute '.{node.func.attr}' is prohibited.",
                        line=node.lineno,
                    )
                )

        elif isinstance(node, ast.Attribute):
            if node.attr in BLOCKED_ATTRIBUTES:
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        rule="BLOCKED_ATTRIBUTE",
                        message=f"Accessing restricted attribute '.{node.attr}' is prohibited.",
                        line=node.lineno,
                    )
                )

        elif isinstance(node, ast.Name):
            if node.id in {"__builtins__", "__import__"}:
                findings.append(
                    SecurityFinding(
                        severity="critical",
                        rule="BLOCKED_NAME",
                        message=f"Referencing '{node.id}' is prohibited.",
                        line=node.lineno,
                    )
                )

        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await)):
            findings.append(
                SecurityFinding(
                    severity="medium",
                    rule="ASYNC_DISALLOWED",
                    message="Async constructs are not allowed for this synchronous sample target.",
                    line=node.lineno,
                )
            )

    if allowed_imports is ALLOWED_IMPORTS:  # multi-file screening adds these itself
        findings.extend(_escape_findings(code))

    return SecurityReport(
        safe=len(findings) == 0,
        findings=findings,
        ast_nodes=len(nodes),
        code_bytes=encoded_len,
    )


# ---------------------------------------------------------------------------
# Multi-file, multi-language screening
# ---------------------------------------------------------------------------
# For repositories we reject only what the patch NEWLY introduces: a real project
# may legitimately import os already. Non-Python rules are pattern based, which is
# weaker than the Python AST gate; container isolation remains the real boundary.

_JS_RULES = {
    "RESTRICTED_MODULE": r"""['"`](?:node:)?(?:child_process|fs|fs/promises|net|http|https|http2|dgram|tls|dns|cluster|worker_threads|vm|inspector|module|repl)['"`]""",
    "DYNAMIC_CODE": r"\beval\b|\bFunction\s*\(|\bimport\s*\(|\brequire\s*\(\s*[^'\"\s)]|\bconstructor\s*\.\s*constructor\b|\\u\{?[0-9a-fA-F]{2,}",
    "PROCESS_ACCESS": r"\bprocess\b|\bglobalThis\b|\bglobal\s*[.\[]",
    "NETWORK_CALL": r"\bfetch\s*\(|\bWebSocket\b",
}
_JAVA_RULES = {
    "PROCESS_ACCESS": r"\bRuntime\b|\bProcessBuilder\b|System\s*\.\s*(?:exit|load|loadLibrary|getenv|setProperty)\b",
    "RESTRICTED_PACKAGE": r"\bjava\s*\.\s*(?:net|nio|io\s*\.\s*(?:File|RandomAccess)|lang\s*\.\s*(?:reflect|invoke))|\bjavax\s*\.\s*script|\bsun\s*\.|\bjdk\s*\.",
    "DYNAMIC_CODE": r"\bClass\s*\.\s*forName\b|\bClassLoader\b|\bUnsafe\b|\bnative\b|\\u+[0-9a-fA-F]{4}",
}
_GO_RULES = {
    "RESTRICTED_PACKAGE": r'"(?:os|os/exec|os/signal|syscall|unsafe|net|net/[^"]*|plugin|C|io/ioutil|debug/[^"]*|runtime/debug)"',
    "COMPILER_DIRECTIVE": r"//go:(?:linkname|cgo_\w+|build)|//\s*#cgo",
}
_PATTERN_RULES = {"javascript": _JS_RULES, "typescript": _JS_RULES, "java": _JAVA_RULES, "go": _GO_RULES}


_ESCAPE_NAMES = frozenset({"sys", "os", "builtins", "modules", "_os", "_sys"})


def _is_test_name(name: str) -> bool:
    return name in {"tests", "conftest"} or name.startswith("test_") or name.endswith("_test")


def _escape_findings(code: str) -> list[SecurityFinding]:
    """Modules re-exported by allowed modules (from dataclasses import sys) and imports of test code."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    found: list[SecurityFinding] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names]
            module = getattr(node, "module", None)
            parts = [p for n in [*names, module or ""] for p in n.split(".")]
            if any(_is_test_name(p) for p in parts):
                found.append(SecurityFinding("critical", "TEST_TAMPERING",
                                             "Patch imports test code and could disable tests.", node.lineno))
            if isinstance(node, ast.ImportFrom) and _ESCAPE_NAMES.intersection(names):
                found.append(SecurityFinding("critical", "REEXPORTED_MODULE",
                                             f"Importing a system module through '{module}' is prohibited.", node.lineno))
        elif isinstance(node, ast.Attribute) and node.attr in _ESCAPE_NAMES:
            found.append(SecurityFinding("critical", "REEXPORTED_MODULE",
                                         f"Accessing '.{node.attr}' is prohibited.", node.lineno))
    return found


def _screen_python_file(original: str, candidate: str, local_modules: set[str]) -> list[SecurityFinding]:
    local = frozenset(m for m in local_modules if m not in sys.stdlib_module_names)
    allowed = frozenset(set(ALLOWED_IMPORTS) | local)  # always a new object
    found = screen_code(candidate, allowed_imports=allowed).findings + _escape_findings(candidate)
    if not original.strip():
        return found
    before = screen_code(original, allowed_imports=allowed).findings + _escape_findings(original)
    existing = Counter((f.rule, f.message) for f in before)
    fresh: list[SecurityFinding] = []
    for f in found:
        key = (f.rule, f.message)
        if existing[key] > 0 and f.rule not in {"SYNTAX_ERROR", "CODE_TOO_LARGE", "EMPTY_CODE"}:
            existing[key] -= 1
        else:
            fresh.append(f)
    return fresh


def _screen_pattern_file(language: str, original: str, candidate: str) -> list[SecurityFinding]:
    if not candidate.strip():
        return [SecurityFinding("high", "EMPTY_CODE", "Candidate code is empty.")]
    if len(candidate.encode("utf-8")) > MAX_CODE_BYTES:
        return [SecurityFinding("high", "CODE_TOO_LARGE", f"File exceeds {MAX_CODE_BYTES} bytes.")]
    findings: list[SecurityFinding] = []
    for rule, pattern in _PATTERN_RULES[language].items():
        before = Counter(m.group(0) for m in re.finditer(pattern, original))
        for match in re.finditer(pattern, candidate):
            token = match.group(0)
            if before[token] > 0:
                before[token] -= 1
                continue
            line = candidate.count("\n", 0, match.start()) + 1
            findings.append(SecurityFinding("critical", rule, f"Patch introduces '{token.strip()}'.", line))
    return findings


def screen_changes(
    language: str,
    originals: dict[str, str],
    changes: dict[str, str],
    local_modules: set[str] | None = None,
) -> dict:
    """Screen every changed file of a candidate patch and return one combined report."""
    findings: list[dict] = []
    if not changes:
        findings.append(SecurityFinding("high", "EMPTY_CODE", "Candidate changes no files.").to_dict())
    for path, code in changes.items():
        original = originals.get(path, "")
        if language == "python":
            found = _screen_python_file(original, code, local_modules or set())
        else:
            found = _screen_pattern_file(language, original, code)
        findings.extend({**f.to_dict(), "file": path} for f in found)
    return {
        "safe": not findings,
        "findings": findings,
        "code_bytes": sum(len(c.encode("utf-8")) for c in changes.values()),
        "method": "ast" if language == "python" else "pattern",
    }
