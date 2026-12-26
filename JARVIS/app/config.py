"""Central configuration loader for JARVIS v5."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - graceful fallback when python-dotenv isn't installed
    def load_dotenv(*_args, **_kwargs) -> bool:
        return False

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _get_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
        return max(minimum, value)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from environment variables."""

    ai_provider: str
    ai_model: str
    ollama_base_url: str
    ai_temperature: float
    ai_timeout_seconds: int
    langsmith_tracing: bool

    docker_image: str
    docker_timeout_seconds: int
    docker_memory_limit: str
    docker_cpu_limit: str
    docker_pids_limit: int
    docker_user: str

    max_candidates: int
    sqlite_db_path: Path
    exports_dir: Path
    sample_dir: Path
    sample_target_file: str = "calculator.py"
    max_iterations: int = 3
    sandbox_runtime: str = ""  # "" = Docker default (runc); "runsc" = gVisor; "kata-fc" = Firecracker
    ollama_num_ctx: int = 8192  # Ollama's default is only 4k below 24 GiB VRAM
    embedding_model: str = "nomic-embed-text"  # optional Ollama embedding model for fix memory
    custom_base_url: str = ""  # OpenAI-compatible custom endpoint (LM Studio, vLLM, OpenRouter)
    workspaces_override: Path | None = None

    @property
    def workspaces_dir(self) -> Path:
        return self.workspaces_override or self.sqlite_db_path.parent / "workspaces"

    @classmethod
    def from_env(cls) -> "Settings":
        provider = os.getenv("AI_PROVIDER", "ollama").strip().lower() or "ollama"
        default_model = {
            "ollama": "qwen2.5-coder:7b",
            "huggingface": "Qwen/Qwen2.5-Coder-32B-Instruct",
            "groq": "openai/gpt-oss-120b",
            "gemini": "gemini-3.5-flash",
            "anthropic": "claude-sonnet-5-6",
            "openai": "gpt-6.1-sol",
            "sarvam": "sarvam-105b",
            "mistral": "codestral-latest",
            "deepseek": "deepseek-flash",
            "openrouter": "openrouter/auto",
            "xai": "grok-4.7",
            "openai_compat": "local-model",
        }.get(provider, "qwen2.5-coder:7b")

        db_raw = os.getenv("SQLITE_DB_PATH", "data/jarvis.db").strip()
        exports_raw = os.getenv("EXPORTS_DIR", "exports").strip()
        db_path = Path(db_raw) if Path(db_raw).is_absolute() else PROJECT_ROOT / db_raw
        exports_path = (
            Path(exports_raw) if Path(exports_raw).is_absolute() else PROJECT_ROOT / exports_raw
        )

        return cls(
            ai_provider=provider,
            ai_model=os.getenv("AI_MODEL", default_model).strip() or default_model,
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip(),
            ai_temperature=_get_float("AI_TEMPERATURE", 0.1),
            ai_timeout_seconds=_get_int("AI_TIMEOUT_SECONDS", 90),
            langsmith_tracing=os.getenv("LANGSMITH_TRACING", "false").strip().lower() == "true",
            docker_image=os.getenv("DOCKER_IMAGE", "python:3.11-slim").strip() or "python:3.11-slim",
            docker_timeout_seconds=_get_int("DOCKER_TIMEOUT_SECONDS", 15),
            docker_memory_limit=os.getenv("DOCKER_MEMORY_LIMIT", "512m").strip() or "512m",
            docker_cpu_limit=os.getenv("DOCKER_CPU_LIMIT", "1").strip() or "1",
            docker_pids_limit=_get_int("DOCKER_PIDS_LIMIT", 64),
            docker_user=os.getenv("DOCKER_USER", "65534:65534").strip() or "65534:65534",
            max_candidates=min(5, _get_int("MAX_CANDIDATES", 3)),
            sqlite_db_path=db_path,
            exports_dir=exports_path,
            sample_dir=PROJECT_ROOT / "sample_app",
            max_iterations=min(5, _get_int("MAX_ITERATIONS", 3)),
            sandbox_runtime=os.getenv("SANDBOX_RUNTIME", "").strip(),
            ollama_num_ctx=_get_int("OLLAMA_NUM_CTX", 8192, 2048),
            embedding_model=os.getenv("EMBEDDING_MODEL", "").strip(),
            custom_base_url=os.getenv("OPENAI_COMPAT_BASE_URL", "").strip(),
        )


def load_settings() -> Settings:
    """Reload settings dynamically so .env changes take effect cleanly."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings.from_env()
