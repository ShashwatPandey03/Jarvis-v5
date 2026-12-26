"""Repair targets: the bundled sample plus multi-file workspaces in any supported language."""

from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.config import PROJECT_ROOT, Settings
from app.languages import LANGUAGES, is_test_file

SAMPLE_ID = "sample"
BENCHMARK_DIR = PROJECT_ROOT / "benchmarks" / "cases"
SKIP_DIRS = {".git", "node_modules", "vendor", "target", "build", "dist", "__pycache__", ".venv", "venv"}
MAX_FILE_BYTES = 64_000
MAX_FILES = 10_000
ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,80}$")


@dataclass
class Project:
    id: str
    name: str
    root: Path
    language: str
    files: dict[str, str]  # editable source files
    tests: dict[str, str]  # read-only for the agent
    test_command: list[str] | None = None
    origin: str | None = None  # GitHub "owner/repo" when imported

    @property
    def is_sample(self) -> bool:
        return self.id == SAMPLE_ID

    @property
    def local_modules(self) -> set[str]:
        names: set[str] = set()
        for rel in self.files:
            parts = rel.rsplit(".", 1)[0].split("/")
            names.update(parts)
        if self.is_sample:
            names.add("sample_app")
        return names


def _walk(root: Path):
    count = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if name.startswith(".") or path.is_symlink():
                continue
            count += 1
            if count > MAX_FILES:
                raise ValueError(f"Project has more than {MAX_FILES} files.")
            yield path, path.relative_to(root).as_posix()


def detect_language(root: Path) -> str:
    counts: Counter[str] = Counter()
    for path, _ in _walk(root):
        for lang in LANGUAGES.values():
            if lang.key != "web" and path.suffix in lang.extensions:
                counts[lang.key] += 1
    if not counts:
        if any(path.suffix in LANGUAGES["web"].extensions for path, _ in _walk(root)):
            return "web"
        raise ValueError("No source code files found in this project.")
    return counts.most_common(1)[0][0]


def load_from_dir(root: Path, project_id: str, name: str | None = None) -> Project:
    """Load a project folder. An optional jarvis.json may set {"language", "test_command"}."""
    root = root.resolve()
    if not root.is_dir():
        raise KeyError(f"Project '{project_id}' not found.")
    meta: dict = {}
    meta_path = root / "jarvis.json"
    if not meta_path.is_file():
        meta_path = root / "nexus.json"
    if meta_path.is_file() and not meta_path.is_symlink():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    language = meta.get("language") or detect_language(root)
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language '{language}'.")
    command = meta.get("test_command")
    if command is not None and not (isinstance(command, list) and all(isinstance(c, str) for c in command)):
        raise ValueError("jarvis.json test_command must be a list of strings.")

    files: dict[str, str] = {}
    tests: dict[str, str] = {}
    for path, rel in _walk(root):
        if path.suffix not in LANGUAGES[language].extensions or path.stat().st_size > MAX_FILE_BYTES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        (tests if is_test_file(language, rel) else files)[rel] = text

    origin_path = root.parent / f"{root.name}.origin"
    origin = origin_path.read_text(encoding="utf-8").strip() if origin_path.is_file() else None
    return Project(project_id, name or meta.get("name") or project_id, root, language, files, tests, command, origin)


def sample_project(settings: Settings) -> Project:
    target = settings.sample_target_file
    source = (settings.sample_dir / target).read_text(encoding="utf-8")
    test = (settings.sample_dir / "tests" / "test_calculator.py").read_text(encoding="utf-8")
    return Project(
        SAMPLE_ID, "Bundled calculator sample", settings.sample_dir, "python",
        {target: source}, {"tests/test_calculator.py": test},
    )


def load_project(project_id: str, settings: Settings) -> Project:
    if project_id == SAMPLE_ID:
        return sample_project(settings)
    if not ID_RE.match(project_id):
        raise KeyError(f"Invalid project id '{project_id}'.")
    return load_from_dir(settings.workspaces_dir / project_id, project_id)


def list_projects(settings: Settings) -> list[dict]:
    items = [{"id": SAMPLE_ID, "language": "python", "name": "Bundled calculator sample", "origin": None}]
    if settings.workspaces_dir.is_dir():
        for child in sorted(settings.workspaces_dir.iterdir()):
            if not child.is_dir() or not ID_RE.match(child.name):
                continue
            try:
                p = load_from_dir(child, child.name)
            except (ValueError, OSError):
                continue
            items.append({"id": p.id, "language": p.language, "name": p.name, "origin": p.origin})
    return items


def list_examples() -> list[str]:
    return sorted(p.name for p in BENCHMARK_DIR.iterdir() if p.is_dir()) if BENCHMARK_DIR.is_dir() else []


def import_directory(source: Path, project_id: str, settings: Settings) -> Project:
    """Copy a local folder into the workspace area. The source folder is never modified."""
    if not ID_RE.match(project_id) or project_id == SAMPLE_ID:
        raise ValueError("Project id may contain only letters, digits, '-' and '_'.")
    dest = settings.workspaces_dir / project_id
    if dest.exists():
        raise ValueError(f"Project '{project_id}' already exists.")

    def _ignore(directory: str, names: list[str]) -> list[str]:
        return [n for n in names if n in SKIP_DIRS or n == ".env" or (Path(directory) / n).is_symlink()]

    shutil.copytree(source, dest, ignore=_ignore)
    try:
        return load_from_dir(dest, project_id)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def import_example(case: str, settings: Settings) -> Project:
    if case not in list_examples():
        raise KeyError(f"Unknown example '{case}'.")
    if (settings.workspaces_dir / case).exists():
        return load_project(case, settings)
    return import_directory(BENCHMARK_DIR / case, case, settings)
