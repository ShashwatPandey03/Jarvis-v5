"""Read-only, GitHub-style view of an imported project: files, detected problems and issues."""
from __future__ import annotations

import re
from collections import Counter

from app import gitops, projects
from app.config import Settings

LIMIT = 200_000
THREATS = [
    ("high", "Threat: private key or cloud key committed", r"BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}"),
    ("high", "Threat: shell command injection risk", r"shell\s*=\s*True|os\.system\("),
    ("high", "Threat: unsafe deserialization", r"pickle\.loads?\(|yaml\.load\((?!.*SafeLoader)"),
    ("high", "Threat: SQL built from strings", r"execute\(\s*(f['\"]|['\"].*['\"]\s*[%+])"),
    ("medium", "Threat: TLS verification disabled", r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false"),
    ("medium", "Threat: possible XSS via raw HTML", r"\.innerHTML\s*=|dangerouslySetInnerHTML"),
    ("medium", "Threat: weak hash", r"hashlib\.(md5|sha1)\("),
    ("medium", "Threat: debug mode enabled", r"debug\s*=\s*True"),
]
CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".html", ".css"}
RULES = [
    ("high", "Unresolved merge conflict", re.compile(r"^(<{7}|>{7}) ")),
    ("high", "Possible hardcoded secret", re.compile(r"(?i)(api_?key|secret|password|token)\w*\s*[:=]\s*['\"][^'\"]{8,}['\"]")),
    ("medium", "Dynamic code execution (eval/exec)", re.compile(r"(?<![.\w])(eval|exec)\s*\(")),
    ("medium", "Bare except hides errors", re.compile(r"^\s*except\s*:")),
    ("low", "TODO / FIXME left in code", re.compile(r"(#|//|/\*)\s*(TODO|FIXME)\b")),
]


def _read(path) -> str | None:
    if path.stat().st_size > LIMIT:
        return None
    data = path.read_bytes()
    return None if b"\0" in data else data.decode("utf-8", "replace")


def scan(rel: str, text: str) -> list[dict]:
    found = []
    rules = RULES + [(level, title, re.compile(pattern)) for level, title, pattern in THREATS]
    for n, line in enumerate(text.splitlines(), 1):
        for level, title, rule in rules:
            if rule.search(line):
                found.append({"level": level, "title": title, "path": rel, "line": n})
    if rel.endswith(".py"):
        try:
            compile(text, rel, "exec")
        except (SyntaxError, ValueError) as exc:
            found.append({"level": "high", "title": f"Syntax error: {getattr(exc, 'msg', exc)}",
                          "path": rel, "line": getattr(exc, "lineno", None) or 1})
    return found


def overview(project_id: str, settings: Settings) -> dict:
    project = projects.load_project(project_id, settings)
    files, problems, sizes, readme = [], [], Counter(), ""
    for path, rel in projects._walk(project.root):
        files.append(rel)
        if path.suffix in CODE:
            sizes[path.suffix[1:]] += path.stat().st_size
            text = _read(path)
            if text is not None:
                problems += scan(rel, text)
        elif rel.lower() == "readme.md":
            readme = _read(path) or ""
    order = {"high": 0, "medium": 1, "low": 2}
    problems.sort(key=lambda p: order[p["level"]])
    total = sum(sizes.values()) or 1
    lower = {f.lower() for f in files}
    missing = [label for label, ok in (
        ("README", "readme.md" in lower), ("Tests", bool(project.tests)),
        ("LICENSE", any(f.startswith("license") for f in lower)),
        (".gitignore", (project.root / ".gitignore").is_file()),
    ) if not ok]
    levels = Counter(p["level"] for p in problems)
    score = max(0, 100 - min(60, 10 * levels["high"]) - min(20, 3 * levels["medium"]) - min(5, levels["low"]) - 5 * len(missing))
    report = {"score": score, "levels": levels, "types": Counter(p["title"] for p in problems).most_common(8),
              "hot": Counter(p["path"] for p in problems).most_common(6), "missing": missing,
              "threats": sum(p["title"].startswith("Threat") or "secret" in p["title"] for p in problems)}
    return {"id": project_id, "name": project.name, "origin": project.origin, "files": files[:2000],
            "readme": readme, "report": report, "problems": problems[:300], "has_tests": bool(project.tests),
            "languages": [{"name": k, "percent": round(v * 100 / total, 1)} for k, v in sizes.most_common(5)]}


def file_content(project_id: str, rel: str, settings: Settings) -> dict:
    root = projects.load_project(project_id, settings).root
    # Only paths produced by the walker are served: no traversal, hidden files or symlinks.
    for path, known in projects._walk(root):
        if known == rel:
            text = _read(path)
            return {"path": rel, "content": text if text is not None else "(binary or too large to preview)"}
    raise KeyError("File not found.")


def issues(project_id: str, settings: Settings) -> dict:
    origin = projects.load_project(project_id, settings).origin
    if not origin:
        return {"issues": []}
    data = gitops._api("GET", f"/repos/{origin}/issues?state=open&per_page=50")
    return {"issues": [{"number": i["number"], "title": i["title"], "body": (i.get("body") or "")[:4000],
                        "labels": [x["name"] for x in i.get("labels", [])]}
                       for i in data if "pull_request" not in i]}
