"""Language runners: how each supported language is tested inside the Docker sandbox."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Language:
    key: str
    label: str
    extensions: tuple[str, ...]
    image_env: str
    default_image: str
    fence: str
    pids: int = 64
    tmpfs_size: str = "64m"
    tmpfs_exec: bool = False  # Go runs compiled test binaries from /tmp
    min_timeout: int = 0
    env: dict[str, str] = field(default_factory=dict)

    @property
    def image(self) -> str:
        return os.getenv(self.image_env, "").strip() or self.default_image


LANGUAGES: dict[str, Language] = {
    "python": Language("python", "Python", (".py",), "DOCKER_IMAGE", "python:3.11-slim", "python"),
    "javascript": Language(
        "javascript", "JavaScript", (".js", ".mjs", ".cjs", ".jsx"), "DOCKER_IMAGE_NODE", "node:22-slim",
        "javascript", pids=128, min_timeout=30,
    ),
    "typescript": Language(
        "typescript", "TypeScript", (".ts", ".tsx"), "DOCKER_IMAGE_NODE", "node:22-slim",
        "typescript", pids=128, min_timeout=30,
    ),
    "java": Language(
        "java", "Java", (".java",), "DOCKER_IMAGE_JAVA", "eclipse-temurin:21-jdk",
        "java", pids=256, min_timeout=60,
    ),
    "go": Language(
        "go", "Go", (".go",), "DOCKER_IMAGE_GO", "golang:1.24",
        "go", pids=256, tmpfs_size="512m", tmpfs_exec=True, min_timeout=180,
        env={
            "GOCACHE": "/tmp/gocache",
            "GOPATH": "/tmp/gopath",
            "GOPROXY": "off",
            "GOTOOLCHAIN": "local",
            "CGO_ENABLED": "0",
        },
    ),
    # Review & Fix only: no test runner.
    "web": Language(
        "web", "Web / Other",
        (".html", ".htm", ".css", ".scss", ".vue", ".svelte", ".php", ".c", ".cpp", ".cs", ".rb", ".rs",
         ".kt", ".swift", ".dart"),
        "DOCKER_IMAGE", "python:3.11-slim", "",
    ),
}


def is_test_file(language: str, rel: str) -> bool:
    parts = rel.split("/")
    name = parts[-1]
    in_test_dir = any(p in {"tests", "test", "__tests__"} for p in parts[:-1])
    if language == "python":
        return in_test_dir or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
    if language in {"javascript", "typescript"}:
        return in_test_dir or bool(re.search(r"\.(test|spec)\.[cm]?[jt]s$", name))
    if language == "java":
        return in_test_dir or name.endswith("Test.java")
    if language == "go":
        return name.endswith("_test.go")
    return False


def default_test_command(language: str, test_files: dict[str, str]) -> list[str]:
    """Build the in-container test command. Runs with the project mounted read-only at /workspace."""
    if language == "python":
        base = ["python", "-B", "-m", "unittest", "discover", "-v"]
        if any(p.startswith("tests/") for p in test_files):
            return base + (["-s", "tests", "-t", "."] if "tests/__init__.py" in test_files else ["-s", "tests"])
        return base
    if language in {"javascript", "typescript"}:
        targets = sorted(p for p in test_files if re.search(r"\.(test|spec)\.[cm]?[jt]s$", p)) or sorted(test_files)
        flags = ["--experimental-strip-types"] if language == "typescript" else []
        return ["node", *flags, "--test", "--test-reporter=tap", *[f"./{t}" for t in targets]]
    if language == "java":
        classes = []
        for rel, text in sorted(test_files.items()):
            if not rel.endswith("Test.java"):
                continue
            pkg = re.search(r"^\s*package\s+([\w.]+)\s*;", text, flags=re.M)
            name = rel.rsplit("/", 1)[-1][: -len(".java")]
            classes.append(f"{pkg.group(1)}.{name}" if pkg else name)
        script = (
            "set -e; mkdir -p /tmp/out; find . -name '*.java' > /tmp/sources.txt; "
            "javac -d /tmp/out @/tmp/sources.txt; "
            'for c in "$@"; do java -ea -cp /tmp/out "$c"; echo "JARVIS-TEST-OK $c"; done'
        )
        return ["sh", "-c", script, "sh", *classes]
    if language == "go":
        return ["go", "test", "-v", "-count=1", "./..."]
    raise ValueError(f"Unsupported language: {language}")


def count_tests(language: str, output: str) -> int | None:
    """Best-effort count of executed tests, used to reject patches that make tests vanish."""
    if language == "python":
        m = re.findall(r"^Ran (\d+) tests?", output, flags=re.M)
        return int(m[-1]) if m else None
    if language in {"javascript", "typescript"}:
        m = re.findall(r"^# tests (\d+)", output, flags=re.M)
        return int(m[-1]) if m else None
    if language == "go":
        n = len(re.findall(r"^=== RUN ", output, flags=re.M))
        return n or None
    if language == "java":
        n = len(re.findall(r"^JARVIS-TEST-OK ", output, flags=re.M))
        return n or None
    return None
