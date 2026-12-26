"""Idea-to-project builder and Local/Cloud AI switch. Generated code is never executed here."""
from __future__ import annotations

import io
import json
import os
import re
import zipfile
from pathlib import PurePosixPath

from app import providers

MAX_FILES = 12
_LAST: dict[str, tuple[str, str]] = {}


def _safe_path(path: str) -> str:
    p = str(path).strip().replace("\\", "/")
    if not re.fullmatch(r"[A-Za-z0-9_.\-/]{1,120}", p) or p.startswith("/") or p.endswith("/") or ".." in PurePosixPath(p).parts:
        raise ValueError(f"Unsafe file path: {path!r}")
    return p


def _ask(prompt: str) -> str:
    result = providers.build_chat_model().invoke(prompt)
    content = getattr(result, "content", result)
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content).strip()


def plan_project(idea: str, stack: str) -> dict:
    raw = _ask(
        "You are a senior software architect. Plan a small, complete, runnable project.\n"
        f"Idea: {idea}\nPreferred stack: {stack or 'choose the simplest suitable one'}\n"
        f"Use at most {MAX_FILES} files and include README.md with run steps.\n"
        'Reply with JSON only: {"name": "...", "summary": "...", "files": [{"path": "...", "purpose": "..."}]}'
    )
    try:
        plan = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        files = {_safe_path(f["path"]): str(f.get("purpose", "")) for f in plan["files"]}
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"The model returned an unusable plan. Try again or use a stronger model. ({exc})") from exc
    if not files:
        raise ValueError("The plan has no files.")
    files.setdefault("README.md", "Setup and run instructions")
    keep = list(files)[:MAX_FILES]
    if "README.md" not in keep:
        keep[-1] = "README.md"
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(plan.get("name", ""))).strip("-")[:40] or "jarvis-project"
    return {"name": name, "summary": str(plan.get("summary", "")), "files": [{"path": p, "purpose": files[p]} for p in keep]}


def generate_file(idea: str, plan: dict, path: str, done: dict[str, str]) -> dict:
    path = _safe_path(path)
    context = "\n\n".join(f"--- {p} ---\n{c[:2500]}" for p, c in done.items())[-9000:]
    raw = _ask(
        f"Project idea: {idea}\nFile plan: {json.dumps(plan.get('files', []))}\n"
        f"Already written:\n{context}\n\nWrite the complete content of `{path}`. "
        "No placeholders or TODOs. Keep names consistent with the other files. "
        "Reply with only the file content inside one fenced block."
    )
    # Greedy match keeps nested fences inside a README intact.
    match = re.search(r"```[\w+-]*\n(.*)\n```", raw, re.S)
    content = (match.group(1) if match else raw).rstrip() + "\n"
    warning = ""
    if path.endswith(".py"):
        try:
            compile(content, path, "exec")
        except SyntaxError as exc:
            warning = f"Syntax error on line {exc.lineno}: {exc.msg}"
    return {"path": path, "content": content, "warning": warning}


def make_zip(name: str, files: dict[str, str]) -> bytes:
    root = re.sub(r"[^A-Za-z0-9_-]+", "-", name) or "project"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, content in list(files.items())[:MAX_FILES]:
            z.writestr(f"{root}/{_safe_path(path)}", content)
    return buf.getvalue()


def current_mode() -> dict:
    cfg = providers.effective_settings()
    local = cfg.ai_provider == "ollama"
    return {"mode": "local" if local else "cloud", "provider": cfg.ai_provider, "model": cfg.ai_model}


def set_mode(mode: str) -> dict:
    now = current_mode()
    if mode == now["mode"]:
        return now
    _LAST[now["mode"]] = (now["provider"], now["model"])
    if mode in _LAST:
        choice = _LAST[mode]
    elif mode == "local":
        choice = ("ollama", "qwen2.5-coder:3b")
    else:
        choice = None
        for entry in providers.MODEL_CATALOG:
            key = providers.PROVIDER_METADATA.get(entry["provider"], {}).get("env_key")
            if entry["provider"] != "ollama" and key and os.getenv(key, "").strip():
                if choice is None or entry.get("recommended"):
                    choice = (entry["provider"], entry["id"])
                if entry.get("recommended"):
                    break
        if choice is None:
            raise ValueError("No cloud API key found. Add one in Models Hub first.")
    providers.set_runtime_model(*choice)
    return current_mode()
