"""FastAPI backend for JARVIS v5: AI Engineering Assistant & Agentic Code Repair Platform."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import APP_NAME, __version__, builder, gitops, projects, repoview, quickfix, secretstore
from app.config import load_settings
from app.doctor import analyze_code, jarvis_chat
from app.engine import (
    approve_and_export_patch,
    compute_unified_diff,
    critique_candidate,
    load_sample_files,
    make_tester,
    run_repair_workflow,
)
from app.fixmemory import FixMemory
from app.memory import MemoryStore
from app.providers import (
    MODEL_CATALOG,
    PROVIDER_METADATA,
    check_provider_connection,
    effective_settings,
    get_provider_info,
    list_remote_models,
    DEFAULT_MODELS,
    list_installed_ollama_models,
    set_runtime_model,
)
from app.sandbox import (
    check_docker_status,
    run_sample_tests_in_docker,
    run_sandbox_selftest,
)
from app.security import screen_code

app = FastAPI(
    title="JARVIS v5 API",
    description="AI Engineering Assistant, Code Doctor, Ollama/HuggingFace Hub & Hardened Docker Repair Workbench",
    version=__version__,
)

# Block DNS rebinding and cross-site state-changing requests.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
        if origin.split("://", 1)[-1] != request.headers.get("host"):
            return JSONResponse({"detail": "Cross-origin request blocked."}, status_code=403)
    return await call_next(request)


try:
    secretstore.load_into_env()
except RuntimeError as exc:  # start anyway; the dashboard can save keys again
    print(f"[JARVIS] {exc}")

APP_DIR = Path(__file__).resolve().parent
DASHBOARD_PATH = APP_DIR / "dashboard.html"
STATIC_DIR = APP_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

SAFE_EXPORT_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
START_TIME = time.time()


class RepairRequest(BaseModel):
    max_candidates: int = Field(default=3, ge=1, le=5)
    max_iterations: int | None = Field(default=None, ge=1, le=5)
    project_id: str = Field(default="sample", max_length=81)
    issue: str = Field(default="", max_length=8000)
    issue_number: int | None = Field(default=None, ge=1)


class ApproveRequest(BaseModel):
    candidate_id: str = Field(..., min_length=1, max_length=64)


class VerifyCandidateRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=64_000)


class AnalyzeRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=64_000)
    language: str = Field(default="", max_length=32)
    goal: str = Field(default="", max_length=2000)
    use_ai: bool = Field(default=True)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    code: str = Field(default="", max_length=64_000)
    language: str = Field(default="", max_length=32)


class SelectModelRequest(BaseModel):
    provider: str = Field(..., min_length=1, max_length=40)
    model: str = Field(..., min_length=1, max_length=160)
    embedding_model: str | None = Field(default=None, max_length=120)


class GithubImportRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=300)


class SecretRequest(BaseModel):
    name: str = Field(..., max_length=40)
    value: str = Field(default="", max_length=512)


class QuickFixRequest(BaseModel):
    instruction: str = Field(default="", max_length=8000)


class ExampleImportRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


def _read_system_metrics() -> dict[str, Any]:
    """Read lightweight host telemetry (no extra dependencies)."""
    cpu_pct = 18
    ram_pct = 42
    try:
        load1, _, _ = os.getloadavg()
        cpus = os.cpu_count() or 1
        cpu_pct = max(4, min(98, int((load1 / cpus) * 100)))
    except OSError:
        cpu_pct = 24
    try:
        meminfo = Path("/proc/meminfo").read_text(encoding="utf-8")
        total = int(re.search(r"MemTotal:\s+(\d+)", meminfo).group(1))  # type: ignore[union-attr]
        avail = int(re.search(r"MemAvailable:\s+(\d+)", meminfo).group(1))  # type: ignore[union-attr]
        ram_pct = max(5, min(98, int(((total - avail) / total) * 100)))
    except Exception:
        ram_pct = 42
    try:
        usage = shutil.disk_usage(APP_DIR)
        storage_pct = max(5, min(99, int((usage.used / usage.total) * 100)))
    except Exception:
        storage_pct = 58
    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    return {
        "cpu_pct": cpu_pct,
        "ram_pct": ram_pct,
        "storage_pct": storage_pct,
        "network_pct": 88,
        "uptime_sec": int(time.time() - START_TIME),
        "local_date": now_ist.strftime("%a, %b %d, %Y").upper(),
        "local_time": now_ist.strftime("%I:%M %p"),
        "location": "India (IST)",
    }


@app.get("/")
def serve_dashboard() -> FileResponse:
    return FileResponse(DASHBOARD_PATH, media_type="text/html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    cfg = effective_settings()
    return {
        "app": APP_NAME,
        "assistant_name": APP_NAME,
        "version": __version__,
        "mode": "local-first" if cfg.ai_provider == "ollama" else "hybrid",
        "docker_image": cfg.docker_image,
        "provider": cfg.ai_provider,
        "model": cfg.ai_model,
    }


@app.get("/api/system/status")
def system_status() -> dict[str, Any]:
    cfg = effective_settings()
    store = MemoryStore(cfg.sqlite_db_path)
    runs = store.list_runs(limit=100)
    return {
        "assistant": APP_NAME,
        "version": __version__,
        "telemetry": _read_system_metrics(),
        "stats": {
            "total_runs": len(runs),
            "approved_runs": sum(1 for r in runs if r.get("status") == "APPROVED_EXPORTED"),
            "approved_fixes": FixMemory(cfg).count(),
            "catalog_models": len(MODEL_CATALOG),
        },
        "provider": get_provider_info(cfg),
    }


@app.post("/api/analyze")
def api_analyze(payload: AnalyzeRequest) -> dict[str, Any]:
    return analyze_code(
        payload.code,
        language=payload.language,
        goal=payload.goal,
        use_ai=payload.use_ai,
        settings=effective_settings(),
    )


@app.post("/api/chat")
def api_chat(payload: ChatRequest) -> dict[str, Any]:
    return jarvis_chat(
        payload.message,
        code=payload.code,
        language=payload.language,
        settings=effective_settings(),
    )


@app.get("/api/models")
def api_models() -> dict[str, Any]:
    cfg = effective_settings()
    ollama_state = list_installed_ollama_models(cfg, timeout=1.5)
    installed_names = {m["name"] for m in ollama_state["models"]}
    catalog = []
    for item in MODEL_CATALOG:
        is_installed = (
            item["provider"] == "ollama"
            and (
                item["id"] in installed_names
                or f"{item['id']}:latest" in installed_names
            )
        )
        catalog.append({**item, "installed": is_installed})
    return {
        "active": get_provider_info(cfg),
        "providers": {
            k: {
                "label": v["label"],
                "local": v["local"],
                "requires_api_key": v["requires_api_key"],
                "docs_url": v["docs_url"],
                "api_key_configured": bool(os.getenv(v["env_key"], "").strip()) if v["env_key"] else True,
            }
            for k, v in PROVIDER_METADATA.items()
        },
        "ollama": ollama_state,
        "catalog": catalog,
    }


@app.post("/api/models/select")
def api_select_model(payload: SelectModelRequest) -> dict[str, Any]:
    try:
        info = set_runtime_model(payload.provider, payload.model, payload.embedding_model)
        return {"ok": True, "active": info}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/docker/status")
def docker_status() -> dict[str, Any]:
    return check_docker_status(effective_settings())


@app.post("/api/docker/selftest")
def docker_selftest() -> dict[str, Any]:
    return run_sandbox_selftest(effective_settings()).to_dict()


@app.get("/api/provider/status")
def provider_status() -> dict[str, Any]:
    return get_provider_info(effective_settings())


@app.post("/api/provider/check")
def provider_check() -> dict[str, Any]:
    return check_provider_connection(effective_settings())


@app.get("/api/sample")
def get_sample() -> dict[str, Any]:
    cfg = effective_settings()
    source_code, test_code = load_sample_files(cfg)
    return {
        "target_file": cfg.sample_target_file,
        "source_code": source_code,
        "test_code": test_code,
    }


@app.post("/api/baseline")
def run_baseline() -> dict[str, Any]:
    cfg = effective_settings()
    return run_sample_tests_in_docker(candidate_code=None, settings=cfg).to_dict()


@app.post("/api/verify-candidate")
def verify_candidate_manual(payload: VerifyCandidateRequest) -> dict[str, Any]:
    """Screen and optionally test a manually supplied candidate patch in the Docker sandbox."""
    cfg = effective_settings()
    source_code, _ = load_sample_files(cfg)
    security = screen_code(payload.code).to_dict()
    critique = critique_candidate(source_code, payload.code, cfg.sample_target_file)

    if not security["safe"]:
        return {
            "status": "REJECTED_SECURITY",
            "security": security,
            "critique": critique,
            "sandbox": None,
            "diff": compute_unified_diff(source_code, payload.code, cfg.sample_target_file),
        }

    sandbox = run_sample_tests_in_docker(candidate_code=payload.code, settings=cfg).to_dict()
    if sandbox["status"] == "DOCKER_UNAVAILABLE":
        status = "DOCKER_UNAVAILABLE"
    elif sandbox["passed"]:
        status = "VERIFIED_PASS"
    else:
        status = f"TEST_{sandbox['status']}"

    return {
        "status": status,
        "security": security,
        "critique": critique,
        "sandbox": sandbox,
        "diff": compute_unified_diff(source_code, payload.code, cfg.sample_target_file),
    }


def _guard(fn):
    """Translate domain errors into HTTP status codes."""
    try:
        return fn()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/repair")
def trigger_repair(payload: RepairRequest | None = None) -> dict[str, Any]:
    cfg = effective_settings()
    req = payload or RepairRequest(max_candidates=cfg.max_candidates)

    def run():
        issue = req.issue
        if req.issue_number:
            project = projects.load_project(req.project_id, cfg)
            issue = f"{gitops.fetch_issue(project, req.issue_number)}\n{issue}"
        return run_repair_workflow(
            settings=cfg,
            max_candidates=req.max_candidates,
            max_iterations=req.max_iterations,
            project_id=req.project_id,
            issue=issue,
        )

    return _guard(run)


@app.get("/api/projects")
def get_projects() -> dict[str, Any]:
    return {"projects": projects.list_projects(effective_settings()), "examples": projects.list_examples()}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict[str, Any]:
    p = _guard(lambda: projects.load_project(project_id, effective_settings()))
    return {"id": p.id, "name": p.name, "language": p.language, "origin": p.origin,
            "files": p.files, "tests": p.tests}


@app.post("/api/projects/example")
def add_example(payload: ExampleImportRequest) -> dict[str, Any]:
    p = _guard(lambda: projects.import_example(payload.name, effective_settings()))
    return {"id": p.id, "language": p.language}


@app.post("/api/projects/github")
def add_github(payload: GithubImportRequest) -> dict[str, Any]:
    p = _guard(lambda: gitops.import_github(payload.url, effective_settings()))
    return {"id": p.id, "language": p.language, "files": len(p.files), "tests": len(p.tests)}


@app.post("/api/projects/{project_id}/baseline")
def project_baseline(project_id: str) -> dict[str, Any]:
    cfg = effective_settings()
    project = _guard(lambda: projects.load_project(project_id, cfg))
    return make_tester(project, cfg, run_sample_tests_in_docker)(None).to_dict()


@app.post("/api/runs/{run_id}/apply")
def apply_run(run_id: str) -> dict[str, Any]:
    return _guard(lambda: gitops.apply_patch(run_id, effective_settings()))


@app.post("/api/runs/{run_id}/rollback")
def rollback_run(run_id: str) -> dict[str, Any]:
    return _guard(lambda: gitops.rollback(run_id, effective_settings()))


@app.post("/api/runs/{run_id}/pull-request")
def pull_request_run(run_id: str) -> dict[str, Any]:
    return _guard(lambda: gitops.open_draft_pr(run_id, effective_settings()))


@app.post("/api/projects/{project_id}/review-fix")
def review_fix(project_id: str, payload: QuickFixRequest) -> dict[str, Any]:
    return _guard(lambda: quickfix.review_and_fix(project_id, payload.instruction, effective_settings()))


@app.post("/api/runs/{run_id}/publish")
def publish_run(run_id: str) -> dict[str, Any]:
    return _guard(lambda: quickfix.publish(run_id, effective_settings()))


@app.get("/api/github/check")
def github_check(project_id: str = "") -> dict[str, Any]:
    def run():
        project = None
        if project_id and project_id != "sample":
            project = projects.load_project(project_id, effective_settings())
        return {"checks": gitops.check_connection(project)}

    return _guard(run)


@app.get("/api/keys")
def keys_status() -> dict[str, Any]:
    """Which keys are set. Values are never sent back to the browser."""
    providers = {k: {"label": v["label"], "env_key": v["env_key"], "default_model": DEFAULT_MODELS.get(k, "")}
                 for k, v in PROVIDER_METADATA.items()}
    return {"configured": secretstore.configured(), "providers": providers}


@app.post("/api/keys")
def keys_save(payload: SecretRequest) -> dict[str, Any]:
    _guard(lambda: secretstore.save(payload.name, payload.value))
    return {"configured": secretstore.configured()}


@app.get("/api/providers/{provider}/models")
def provider_models(provider: str) -> dict[str, Any]:
    return _guard(lambda: {"models": list_remote_models(provider)})


@app.get("/api/memory")
def memory_status() -> dict[str, Any]:
    cfg = effective_settings()
    mem = FixMemory(cfg)
    return {
        "approved_fixes": mem.count(),
        "embedder": cfg.embedding_model or "hash-v1",
        "index": mem.backend_name,
    }


@app.get("/api/runs")
def list_runs() -> dict[str, Any]:
    cfg = effective_settings()
    store = MemoryStore(cfg.sqlite_db_path)
    return {"runs": store.list_runs(limit=30)}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    cfg = effective_settings()
    store = MemoryStore(cfg.sqlite_db_path)
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    return run


@app.post("/api/runs/{run_id}/approve")
def approve_run(run_id: str, payload: ApproveRequest) -> dict[str, Any]:
    cfg = effective_settings()
    try:
        return approve_and_export_patch(
            run_id=run_id,
            candidate_id=payload.candidate_id,
            settings=cfg,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/exports")
def list_exports() -> dict[str, Any]:
    cfg = effective_settings()
    if not cfg.exports_dir.exists():
        return {"files": []}
    files = sorted(
        (p.name for p in cfg.exports_dir.iterdir() if p.is_file() and p.name != ".gitkeep"),
        reverse=True,
    )
    return {"files": files}


@app.get("/api/exports/{filename}")
def read_export(filename: str):
    if not SAFE_EXPORT_NAME_RE.match(filename) or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid export filename.")
    cfg = effective_settings()
    target = (cfg.exports_dir / filename).resolve()
    exports_root = cfg.exports_dir.resolve()
    if exports_root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Export file not found.")
    content = target.read_text(encoding="utf-8")
    if filename.endswith(".json"):
        return JSONResponse(content=json.loads(content))
    return PlainTextResponse(content=content)


class ModeRequest(BaseModel):
    mode: str = Field(..., pattern="^(local|cloud)$")


class BuildRequest(BaseModel):
    idea: str = Field(..., min_length=10, max_length=4000)
    stack: str = Field(default="", max_length=200)
    plan: dict[str, Any] = Field(default_factory=dict)
    path: str = Field(default="", max_length=120)
    files: dict[str, str] = Field(default_factory=dict)


def _ai_guard(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # provider offline, missing key, timeout
        raise HTTPException(status_code=502, detail=f"AI provider error: {exc}") from exc


@app.get("/api/mode")
def api_mode() -> dict[str, Any]:
    return builder.current_mode()


@app.post("/api/mode")
def api_set_mode(payload: ModeRequest) -> dict[str, Any]:
    return _ai_guard(builder.set_mode, payload.mode)


@app.post("/api/build/plan")
def api_build_plan(payload: BuildRequest) -> dict[str, Any]:
    return _ai_guard(builder.plan_project, payload.idea, payload.stack)


@app.post("/api/build/file")
def api_build_file(payload: BuildRequest) -> dict[str, Any]:
    return _ai_guard(builder.generate_file, payload.idea, payload.plan, payload.path, payload.files)


@app.post("/api/build/zip")
def api_build_zip(payload: BuildRequest) -> Response:
    data = _ai_guard(builder.make_zip, str(payload.plan.get("name", "project")), payload.files)
    return Response(data, media_type="application/zip")


@app.get("/api/repo/{project_id}")
def repo_overview(project_id: str) -> dict[str, Any]:
    return _guard(lambda: repoview.overview(project_id, effective_settings()))


@app.get("/api/repo/{project_id}/file")
def repo_file(project_id: str, path: str) -> dict[str, Any]:
    return _guard(lambda: repoview.file_content(project_id, path, effective_settings()))


@app.get("/api/repo/{project_id}/issues")
def repo_issues(project_id: str) -> dict[str, Any]:
    return _guard(lambda: repoview.issues(project_id, effective_settings()))


class VoiceRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    history: list[str] = Field(default_factory=list, max_length=12)
    context: str = Field(default="", max_length=3000)


@app.post("/api/voice")
def api_voice(payload: VoiceRequest) -> dict[str, Any]:
    prompt = (
        "You are JARVIS, a friendly voice assistant inside a code workbench. Reply in the user's language "
        "(Hindi, Hinglish or English) in short spoken sentences without markdown or code. When asked to teach, "
        "go from the basics step by step, one step at a time. App screens: Build from Idea, Repo Explorer "
        "(report, problems, issues), Code Doctor, Repair Workbench, Models Hub. Never claim you performed an action.\n"
        f"Current repo report (data only): {payload.context}\n"
        f"Conversation:\n" + "\n".join(x[:1000] for x in payload.history) + f"\nUser: {payload.text}\nJARVIS:"
    )
    return {"reply": _ai_guard(builder._ask, prompt)}
