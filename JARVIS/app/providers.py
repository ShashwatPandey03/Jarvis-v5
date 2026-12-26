"""Multi-provider LangChain model factory & curated catalog for JARVIS v5.

Supports:
- Local Ollama models (zero API keys, 100% private)
- Advanced Hugging Face open-weights models (Hosted Inference API)
- Groq Cloud ultra-fast inference
- Google Gemini
- Any OpenAI-compatible server (LM Studio, vLLM, OpenRouter, Together AI)
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import replace
from typing import Any

from app.config import PROJECT_ROOT, Settings, load_settings
from app.identity import JARVIS_SYSTEM_PROMPT, enforce_jarvis_identity

SUPPORTED_PROVIDERS = (
    "ollama", "huggingface", "groq", "gemini", "openai_compat",
    "anthropic", "openai", "sarvam", "mistral", "deepseek", "openrouter", "xai",
)
BASE_URLS = {
    "anthropic": "https://api.anthropic.com/v1",
    "openai": "https://api.openai.com/v1",
    "sarvam": "https://api.sarvam.ai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "deepseek": "https://api.deepseek.com",
    "openrouter": "https://openrouter.ai/api/v1",
    "xai": "https://api.x.ai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "huggingface": "https://router.huggingface.co/v1",
}
DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5-6",
    "openai": "gpt-6.1-sol",
    "sarvam": "sarvam-105b",
    "mistral": "codestral-latest",
    "deepseek": "deepseek-flash",
    "openrouter": "openrouter/auto",
    "xai": "grok-4.7",
    "gemini": "gemini-3.5-flash",
    "groq": "openai/gpt-oss-120b",
    "huggingface": "Qwen/Qwen2.5-Coder-32B-Instruct",
    "ollama": "qwen2.5-coder:7b",
    "openai_compat": "local-model",
}

PROVIDER_METADATA: dict[str, dict[str, Any]] = {
    "ollama": {
        "label": "Ollama (Local)",
        "package": "langchain_ollama",
        "requires_api_key": False,
        "env_key": None,
        "local": True,
        "docs_url": "https://ollama.com/library",
    },
    "huggingface": {
        "label": "Hugging Face (Advanced Open Models)",
        "package": "json",
        "requires_api_key": True,
        "env_key": "HUGGINGFACEHUB_API_TOKEN",
        "local": False,
        "docs_url": "https://huggingface.co/settings/tokens",
    },
    "groq": {
        "label": "Groq Cloud (Ultra-Fast)",
        "package": "json",
        "requires_api_key": True,
        "env_key": "GROQ_API_KEY",
        "local": False,
        "docs_url": "https://console.groq.com/keys",
    },
    "gemini": {
        "label": "Google Gemini",
        "package": "json",
        "requires_api_key": True,
        "env_key": "GOOGLE_API_KEY",
        "local": False,
        "docs_url": "https://aistudio.google.com/apikey",
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "package": "json",
        "requires_api_key": True,
        "env_key": "ANTHROPIC_API_KEY",
        "local": False,
        "docs_url": "https://platform.claude.com/",
    },
    "openai": {
        "label": "OpenAI",
        "package": "json",
        "requires_api_key": True,
        "env_key": "OPENAI_API_KEY",
        "local": False,
        "docs_url": "https://platform.openai.com/api-keys",
    },
    "sarvam": {
        "label": "Sarvam AI",
        "package": "json",
        "requires_api_key": True,
        "env_key": "SARVAM_API_KEY",
        "local": False,
        "docs_url": "https://dashboard.sarvam.ai/",
    },
    "mistral": {
        "label": "Mistral",
        "package": "json",
        "requires_api_key": True,
        "env_key": "MISTRAL_API_KEY",
        "local": False,
        "docs_url": "https://console.mistral.ai/",
    },
    "deepseek": {
        "label": "DeepSeek",
        "package": "json",
        "requires_api_key": True,
        "env_key": "DEEPSEEK_API_KEY",
        "local": False,
        "docs_url": "https://platform.deepseek.com/",
    },
    "openrouter": {
        "label": "OpenRouter (many models)",
        "package": "json",
        "requires_api_key": True,
        "env_key": "OPENROUTER_API_KEY",
        "local": False,
        "docs_url": "https://openrouter.ai/keys",
    },
    "xai": {
        "label": "xAI Grok",
        "package": "json",
        "requires_api_key": True,
        "env_key": "XAI_API_KEY",
        "local": False,
        "docs_url": "https://console.x.ai/",
    },
    "openai_compat": {
        "label": "OpenAI-Compatible (LM Studio / vLLM / OpenRouter)",
        "package": "httpx",
        "requires_api_key": False,
        "env_key": "OPENAI_COMPAT_API_KEY",
        "local": False,
        "docs_url": "https://openrouter.ai/models",
    },
}

# Curated catalog of top coding, debugging, reasoning, and embedding models
MODEL_CATALOG: list[dict[str, Any]] = [
    # --- OLLAMA LOCAL MODELS ---
    {
        "id": "qwen2.5-coder:3b",
        "provider": "ollama",
        "name": "Qwen 2.5 Coder 3B",
        "tier": "Fast Local",
        "size": "1.9 GB",
        "ram": "4 GB+ RAM",
        "speed": "Very Fast",
        "strength": "Quick Python/JS bug fixes on laptops",
        "tags": ["coding", "local", "lightweight"],
        "recommended": False,
        "pull_cmd": "ollama pull qwen2.5-coder:3b",
    },
    {
        "id": "qwen2.5-coder:7b",
        "provider": "ollama",
        "name": "Qwen 2.5 Coder 7B",
        "tier": "Recommended",
        "size": "4.7 GB",
        "ram": "8 GB+ RAM",
        "speed": "Fast",
        "strength": "Best overall balance for multi-language repair & review",
        "tags": ["coding", "local", "best-balance"],
        "recommended": True,
        "pull_cmd": "ollama pull qwen2.5-coder:7b",
    },
    {
        "id": "qwen2.5-coder:14b",
        "provider": "ollama",
        "name": "Qwen 2.5 Coder 14B",
        "tier": "Pro Local",
        "size": "9.0 GB",
        "ram": "16 GB+ RAM",
        "speed": "Balanced",
        "strength": "Near-frontier local multi-file repair & refactoring",
        "tags": ["coding", "local", "pro"],
        "recommended": False,
        "pull_cmd": "ollama pull qwen2.5-coder:14b",
    },
    {
        "id": "deepseek-coder-v2:16b",
        "provider": "ollama",
        "name": "DeepSeek-Coder-V2 16B (MoE)",
        "tier": "Architecture",
        "size": "8.9 GB",
        "ram": "16 GB+ RAM",
        "speed": "Fast (MoE)",
        "strength": "Deep debugging, system design & 300+ languages",
        "tags": ["coding", "moe", "architecture"],
        "recommended": True,
        "pull_cmd": "ollama pull deepseek-coder-v2:16b",
    },
    {
        "id": "deepseek-r1:7b",
        "provider": "ollama",
        "name": "DeepSeek-R1 7B (Reasoning)",
        "tier": "Reasoning",
        "size": "4.7 GB",
        "ram": "8 GB+ RAM",
        "speed": "Thoughtful",
        "strength": "Step-by-step chain-of-thought root-cause debugging",
        "tags": ["reasoning", "debugging", "local"],
        "recommended": False,
        "pull_cmd": "ollama pull deepseek-r1:7b",
    },
    {
        "id": "codestral:22b",
        "provider": "ollama",
        "name": "Codestral 22B (Mistral)",
        "tier": "Specialist",
        "size": "12.0 GB",
        "ram": "24 GB+ RAM",
        "speed": "Balanced",
        "strength": "80+ languages, fill-in-the-middle & enterprise patches",
        "tags": ["coding", "specialist", "pro"],
        "recommended": False,
        "pull_cmd": "ollama pull codestral:22b",
    },
    {
        "id": "gemma2:9b",
        "provider": "ollama",
        "name": "Gemma 2 9B",
        "tier": "General + Code",
        "size": "5.4 GB",
        "ram": "10 GB+ RAM",
        "speed": "Fast",
        "strength": "Clear Hinglish/English explanations & doc generation",
        "tags": ["general", "explanations", "local"],
        "recommended": False,
        "pull_cmd": "ollama pull gemma2:9b",
    },
    {
        "id": "llama3.2:3b",
        "provider": "ollama",
        "name": "Llama 3.2 3B",
        "tier": "Ultra-Fast",
        "size": "2.0 GB",
        "ram": "4 GB+ RAM",
        "speed": "Instant",
        "strength": "Lightning-fast chat assistant & quick code walkthroughs",
        "tags": ["chat", "lightweight", "local"],
        "recommended": False,
        "pull_cmd": "ollama pull llama3.2:3b",
    },
    {
        "id": "nomic-embed-text",
        "provider": "ollama",
        "name": "Nomic Embed Text",
        "tier": "Embedding",
        "size": "274 MB",
        "ram": "1 GB+ RAM",
        "speed": "Instant",
        "strength": "Semantic FAISS fix-memory embeddings for past repairs",
        "tags": ["embedding", "memory", "local"],
        "recommended": True,
        "pull_cmd": "ollama pull nomic-embed-text",
    },
    # --- HUGGING FACE ADVANCED OPEN-WEIGHTS MODELS ---
    {
        "id": "Qwen/Qwen2.5-Coder-32B-Instruct",
        "provider": "huggingface",
        "name": "Qwen 2.5 Coder 32B Instruct",
        "tier": "Flagship HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Fast",
        "strength": "Top open-weights coding & automated patch repair model",
        "tags": ["huggingface", "coding", "flagship"],
        "recommended": True,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=Qwen/Qwen2.5-Coder-32B-Instruct",
    },
    {
        "id": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "provider": "huggingface",
        "name": "Qwen 2.5 Coder 7B Instruct",
        "tier": "Fast HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Very Fast",
        "strength": "Cost-efficient hosted coding assistant via HF Inference",
        "tags": ["huggingface", "coding", "fast"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=Qwen/Qwen2.5-Coder-7B-Instruct",
    },
    {
        "id": "deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct",
        "provider": "huggingface",
        "name": "DeepSeek-Coder-V2 Lite",
        "tier": "Multi-Lang HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Fast",
        "strength": "Strong repository-level debugging & refactoring",
        "tags": ["huggingface", "coding", "moe"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct",
    },
    {
        "id": "deepseek-ai/DeepSeek-R1-Distill-Qwen-14B",
        "provider": "huggingface",
        "name": "DeepSeek-R1 Distill Qwen 14B",
        "tier": "Reasoning HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Balanced",
        "strength": "Deep logical error tracing & edge-case verification",
        "tags": ["huggingface", "reasoning", "debugging"],
        "recommended": True,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=deepseek-ai/DeepSeek-R1-Distill-Qwen-14B",
    },
    {
        "id": "meta-llama/Llama-3.3-70B-Instruct",
        "provider": "huggingface",
        "name": "Llama 3.3 70B Instruct",
        "tier": "Flagship HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Balanced",
        "strength": "High-accuracy architecture advice & Hinglish/English chat",
        "tags": ["huggingface", "general", "flagship"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=meta-llama/Llama-3.3-70B-Instruct",
    },
    {
        "id": "bigcode/starcoder2-15b-instruct-v0.1",
        "provider": "huggingface",
        "name": "StarCoder2 15B Instruct",
        "tier": "Code Gen HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Fast",
        "strength": "Trained on 600+ programming languages (BigCode)",
        "tags": ["huggingface", "coding", "completion"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=bigcode/starcoder2-15b-instruct-v0.1",
    },
    {
        "id": "mistralai/Codestral-22B-v0.1",
        "provider": "huggingface",
        "name": "Codestral 22B v0.1",
        "tier": "Specialist HF",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Fast",
        "strength": "Precision diff generation & test suite writing",
        "tags": ["huggingface", "coding", "tests"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=huggingface & AI_MODEL=mistralai/Codestral-22B-v0.1",
    },
    # --- GROQ / GEMINI CLOUD BACKUPS ---
    {
        "id": "openai/gpt-oss-120b",
        "provider": "groq",
        "name": "GPT-OSS 120B (Groq LPU)",
        "tier": "Ultra-Fast Cloud",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Instant (LPU)",
        "strength": "Blazing fast multi-agent repair iterations via Groq",
        "tags": ["groq", "fast", "general"],
        "recommended": True,
        "pull_cmd": "Set AI_PROVIDER=groq & GROQ_API_KEY in .env",
    },
    {
        "id": "qwen/qwen3-32b",
        "provider": "groq",
        "name": "Qwen 3 32B (Groq LPU)",
        "tier": "Coding Cloud",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Instant (LPU)",
        "strength": "High-speed code analysis & step-by-step repair",
        "tags": ["groq", "coding", "reasoning"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=groq & AI_MODEL=qwen/qwen3-32b",
    },
    {
        "id": "gemini-3.5-flash",
        "provider": "gemini",
        "name": "Gemini 3.5 Flash",
        "tier": "Fast Cloud",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Very Fast",
        "strength": "Huge context window for full multi-file repository scans",
        "tags": ["gemini", "fast", "multifile"],
        "recommended": True,
        "pull_cmd": "Set AI_PROVIDER=gemini & GOOGLE_API_KEY in .env",
    },
    {
        "id": "gemini-3.1-flash-lite",
        "provider": "gemini",
        "name": "Gemini 3.1 Flash-Lite",
        "tier": "Flagship Cloud",
        "size": "Cloud API",
        "ram": "0 GB Local",
        "speed": "Thoughtful",
        "strength": "Complex architecture, security audits & hard bugs",
        "tags": ["gemini", "flagship", "security"],
        "recommended": False,
        "pull_cmd": "Set AI_PROVIDER=gemini & AI_MODEL=gemini-3.1-flash-lite",
    },
]

# Cloud providers configured from the dashboard
MODEL_CATALOG += [
    {"id": mid, "provider": "anthropic", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "Anthropic Claude", "tags": ["anthropic"], "recommended": mid == "claude-sonnet-5-6",
     "pull_cmd": "Add the Anthropic Claude key in Models Hub, then Use AI"}
    for mid in ['claude-sonnet-5-6', 'claude-opus-5-6', 'claude-haiku-5-5']
]
MODEL_CATALOG += [
    {"id": mid, "provider": "openai", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "OpenAI", "tags": ["openai"], "recommended": mid == "gpt-6.1-sol",
     "pull_cmd": "Add the OpenAI key in Models Hub, then Use AI"}
    for mid in ['gpt-6.1-sol', 'gpt-6-luna', 'gpt-6.3-astra']
]
MODEL_CATALOG += [
    {"id": mid, "provider": "sarvam", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "Sarvam AI", "tags": ["sarvam"], "recommended": mid == "sarvam-105b",
     "pull_cmd": "Add the Sarvam AI key in Models Hub, then Use AI"}
    for mid in ['sarvam-105b']
]
MODEL_CATALOG += [
    {"id": mid, "provider": "mistral", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "Mistral", "tags": ["mistral"], "recommended": mid == "codestral-latest",
     "pull_cmd": "Add the Mistral key in Models Hub, then Use AI"}
    for mid in ['codestral-latest']
]
MODEL_CATALOG += [
    {"id": mid, "provider": "deepseek", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "DeepSeek", "tags": ["deepseek"], "recommended": mid == "deepseek-flash",
     "pull_cmd": "Add the DeepSeek key in Models Hub, then Use AI"}
    for mid in ['deepseek-flash', 'deepseek-v4-pro']
]
MODEL_CATALOG += [
    {"id": mid, "provider": "openrouter", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "OpenRouter (many models)", "tags": ["openrouter"], "recommended": mid == "openrouter/auto",
     "pull_cmd": "Add the OpenRouter (many models) key in Models Hub, then Use AI"}
    for mid in ['openrouter/auto']
]
MODEL_CATALOG += [
    {"id": mid, "provider": "xai", "name": mid, "tier": "Cloud", "size": "Cloud API", "ram": "0 GB Local",
     "speed": "Cloud", "strength": "xAI Grok", "tags": ["xai"], "recommended": mid == "grok-4.7",
     "pull_cmd": "Add the xAI Grok key in Models Hub, then Use AI"}
    for mid in ['grok-4.7']
]

# Runtime selection override (allows instant UI model switching without restart)
_RUNTIME_OVERRIDE: dict[str, str] = {}


def set_runtime_model(provider: str, model: str, embedding_model: str | None = None) -> dict[str, Any]:
    """Switch active provider/model at runtime (also persisted if .env exists)."""
    provider = provider.strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported provider '{provider}'. Choose one of: {', '.join(SUPPORTED_PROVIDERS)}.")
    model = model.strip()
    if not model or len(model) > 160:
        raise ValueError("Invalid model name.")
    _RUNTIME_OVERRIDE["ai_provider"] = provider
    _RUNTIME_OVERRIDE["ai_model"] = model
    os.environ["AI_PROVIDER"] = provider
    os.environ["AI_MODEL"] = model
    if embedding_model is not None:
        _RUNTIME_OVERRIDE["embedding_model"] = embedding_model.strip()
        os.environ["EMBEDDING_MODEL"] = embedding_model.strip()

    # Optional: persist softly in .env if the file already exists
    env_path = PROJECT_ROOT / ".env"
    if env_path.is_file():
        try:
            lines = env_path.read_text(encoding="utf-8").splitlines()
            updates = {"AI_PROVIDER": provider, "AI_MODEL": model}
            if embedding_model is not None:
                updates["EMBEDDING_MODEL"] = embedding_model.strip()
            seen = set()
            out = []
            for line in lines:
                matched = False
                for key, val in updates.items():
                    if line.startswith(f"{key}="):
                        out.append(f"{key}={val}")
                        seen.add(key)
                        matched = True
                        break
                if not matched:
                    out.append(line)
            for key, val in updates.items():
                if key not in seen:
                    out.append(f"{key}={val}")
            env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        except OSError:
            pass

    return get_provider_info(effective_settings())


def effective_settings(settings: Settings | None = None) -> Settings:
    """Return Settings with any live runtime provider/model override applied."""
    cfg = settings or load_settings()
    if not _RUNTIME_OVERRIDE:
        return cfg
    return replace(
        cfg,
        ai_provider=_RUNTIME_OVERRIDE.get("ai_provider", cfg.ai_provider),
        ai_model=_RUNTIME_OVERRIDE.get("ai_model", cfg.ai_model),
        embedding_model=_RUNTIME_OVERRIDE.get("embedding_model", cfg.embedding_model),
    )


def list_installed_ollama_models(settings: Settings | None = None, timeout: float = 2.0) -> dict[str, Any]:
    """Query local Ollama daemon for already-pulled models."""
    cfg = effective_settings(settings)
    url = f"{cfg.ollama_base_url.rstrip('/')}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.load(resp)
        models = [
            {
                "name": m.get("name", ""),
                "size_mb": round(m.get("size", 0) / (1024 * 1024), 1),
                "modified_at": m.get("modified_at", ""),
            }
            for m in data.get("models", [])
            if m.get("name")
        ]
        return {"reachable": True, "base_url": cfg.ollama_base_url, "models": models, "error": None}
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {"reachable": False, "base_url": cfg.ollama_base_url, "models": [], "error": str(exc)}


def recommend_models_for_task(language: str, code_length: int, has_security_issue: bool = False) -> list[dict[str, str]]:
    """Recommend the best Ollama and Hugging Face models based on task complexity."""
    recs: list[dict[str, str]] = []
    if code_length > 2500 or has_security_issue:
        recs.append({
            "id": "qwen2.5-coder:14b",
            "provider": "ollama",
            "reason": f"Best local choice for larger {language} codebases & security fixes (16GB+ RAM).",
        })
        recs.append({
            "id": "Qwen/Qwen2.5-Coder-32B-Instruct",
            "provider": "huggingface",
            "reason": "Top open-weights model via Hugging Face for deep security & multi-bug reasoning.",
        })
    elif language in {"java", "go", "typescript"}:
        recs.append({
            "id": "deepseek-coder-v2:16b",
            "provider": "ollama",
            "reason": f"Strong MoE coding specialist for typed languages like {language}.",
        })
        recs.append({
            "id": "mistralai/Codestral-22B-v0.1",
            "provider": "huggingface",
            "reason": "Excels at precision multi-language patches & test generation.",
        })
    else:
        recs.append({
            "id": "qwen2.5-coder:7b",
            "provider": "ollama",
            "reason": f"Ideal local balance of speed & accuracy for {language} debugging (8GB+ RAM).",
        })
        recs.append({
            "id": "deepseek-r1:7b",
            "provider": "ollama",
            "reason": "Step-by-step chain-of-thought reasoning for tricky logic bugs.",
        })
        recs.append({
            "id": "Qwen/Qwen2.5-Coder-32B-Instruct",
            "provider": "huggingface",
            "reason": "Best free/hosted Hugging Face upgrade if your laptop has limited RAM.",
        })
    return recs


# Extra OpenAI-compatible clouds. Pick a model from the provider's live list after saving the key.
for _id, _label, _url, _env in (
    ("together", "Together AI", "https://api.together.ai/v1", "TOGETHER_API_KEY"),
    ("fireworks", "Fireworks AI", "https://api.fireworks.ai/inference/v1", "FIREWORKS_API_KEY"),
    ("cerebras", "Cerebras", "https://api.cerebras.ai/v1", "CEREBRAS_API_KEY"),
    ("nvidia", "NVIDIA NIM", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY"),
    ("moonshot", "Moonshot Kimi", "https://api.moonshot.ai/v1", "MOONSHOT_API_KEY"),
):
    BASE_URLS[_id] = _url
    PROVIDER_METADATA[_id] = {"label": _label, "package": "json", "requires_api_key": True,
                              "env_key": _env, "local": False, "docs_url": _url}
    if _id not in SUPPORTED_PROVIDERS:
        SUPPORTED_PROVIDERS = (*SUPPORTED_PROVIDERS, _id)


class ProviderConfigError(RuntimeError):
    """Raised when the selected AI provider is misconfigured or missing dependencies."""


def get_provider_info(settings: Settings | None = None) -> dict[str, Any]:
    """Return safe, secret-free metadata about the configured AI provider."""
    cfg = effective_settings(settings)
    meta = PROVIDER_METADATA.get(cfg.ai_provider)
    if meta is None:
        return {
            "provider": cfg.ai_provider,
            "supported": False,
            "model": cfg.ai_model,
            "local": False,
            "requires_api_key": False,
            "api_key_configured": False,
            "assistant_name": "JARVIS",
            "error": f"Unsupported AI_PROVIDER '{cfg.ai_provider}'. Choose one of: {', '.join(SUPPORTED_PROVIDERS)}.",
        }

    env_key = meta["env_key"]
    key_configured = bool(os.getenv(env_key, "").strip()) if env_key else True

    package_installed = True
    try:
        __import__(meta["package"])
    except ImportError:
        package_installed = False

    return {
        "provider": cfg.ai_provider,
        "label": meta["label"],
        "supported": True,
        "model": cfg.ai_model,
        "embedding_model": cfg.embedding_model or "hash-v1",
        "base_url": cfg.ollama_base_url if cfg.ai_provider == "ollama" else (cfg.custom_base_url or None),
        "local": meta["local"],
        "package": meta["package"],
        "package_installed": package_installed,
        "requires_api_key": meta["requires_api_key"],
        "env_key": env_key,
        "api_key_configured": key_configured,
        "langsmith_tracing": cfg.langsmith_tracing,
        "docs_url": meta["docs_url"],
        "assistant_name": "JARVIS",
        "catalog_count": len(MODEL_CATALOG),
    }


class _OpenAICompatLLM:
    """Minimal zero-dependency wrapper for OpenAI-compatible chat endpoints (LM Studio, vLLM, OpenRouter)."""

    def __init__(self, base_url: str, model: str, api_key: str, temperature: float, timeout: int) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.timeout = timeout

    def invoke(self, prompt: Any) -> Any:
        text = prompt if isinstance(prompt, str) else str(prompt)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": JARVIS_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        }
        if "api.openai.com" not in self.base_url:  # reasoning models reject a custom temperature
            payload["temperature"] = self.temperature
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        if "api.sarvam.ai" in self.base_url:
            payload["max_tokens"] = 8192  # the default of 2048 cuts files off
        url = f"{self.base_url}/chat/completions"
        try:
            data = _http_json(url, headers, payload, self.timeout)
        except RuntimeError as exc:
            if "max_tokens" not in payload or "max_tokens" not in str(exc):
                raise
            payload["max_tokens"] = 4096  # lower plan limit
            data = _http_json(url, headers, payload, self.timeout)
        choice = data["choices"][0]
        content = choice["message"].get("content")
        if choice.get("finish_reason") == "length" or not content:
            raise RuntimeError("The AI reply was cut off or empty. Ask about fewer or smaller files.")
        return _message(content)


class _AnthropicLLM:
    """Claude Messages API. No temperature: current models do not accept it."""

    def __init__(self, model: str, api_key: str, timeout: int) -> None:
        self.model, self.api_key, self.timeout = model, api_key, timeout

    def invoke(self, prompt: Any) -> Any:
        data = _http_json(
            f"{BASE_URLS['anthropic']}/messages",
            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
            {
                "model": self.model,
                "max_tokens": 16000,
                "system": JARVIS_SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": str(prompt)}],
            },
            self.timeout,
        )
        if data.get("stop_reason") == "max_tokens":
            raise RuntimeError("The AI reply was cut off. Ask about fewer or smaller files.")
        content = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        if not content:
            raise RuntimeError(f"Claude returned no text (stop_reason: {data.get('stop_reason')}).")
        return _message(content)


def _message(content: str) -> Any:
    return type("JARVISMessage", (), {"content": enforce_jarvis_identity(content)})()


def _http_json(url: str, headers: dict[str, str], payload: dict[str, Any] | None, timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=None if payload is None else json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "JARVIS/5.2", **headers},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        hint = {401: "Wrong API key.", 403: "This key has no access.", 404: "Model name not found.",
                429: "Rate limit or credit finished."}.get(exc.code, "")
        raise RuntimeError(f"AI API error {exc.code}. {hint} {detail}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"AI API unreachable: {exc}") from None


def list_remote_models(provider: str) -> list[str]:
    """Live model names for a provider, using the saved key."""
    if provider not in BASE_URLS:
        raise ValueError("Live model list is not available for this provider.")
    if provider == "sarvam":
        return ["sarvam-105b", "sarvam-105b-conversations"]
    key = os.getenv(PROVIDER_METADATA[provider]["env_key"], "").strip()
    if not key:
        raise ValueError("Save the API key first.")
    headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if provider == "anthropic"
               else {"Authorization": f"Bearer {key}"})
    data = _http_json(f"{BASE_URLS[provider]}/models", headers, None, 20)
    return sorted(str(m["id"]).removeprefix("models/") for m in data.get("data", []))


def build_chat_model(settings: Settings | None = None, temperature: float | None = None) -> Any:
    """Instantiate the configured LangChain chat model."""
    cfg = effective_settings(settings)
    temp = cfg.ai_temperature if temperature is None else temperature
    provider = cfg.ai_provider

    if provider == "ollama":
        try:
            from langchain_ollama import ChatOllama
        except ImportError as exc:
            raise ProviderConfigError(
                "Missing dependency 'langchain-ollama'. Install with: pip install langchain-ollama"
            ) from exc

        return ChatOllama(
            model=cfg.ai_model,
            base_url=cfg.ollama_base_url,
            temperature=temp,
            num_ctx=cfg.ollama_num_ctx,
            client_kwargs={"timeout": cfg.ai_timeout_seconds},
        )

    if provider in BASE_URLS:
        env_key = PROVIDER_METADATA[provider]["env_key"]
        api_key = os.getenv(env_key, "").strip()
        if not api_key:
            raise ProviderConfigError(
                f"{env_key} is missing. Add it in Models Hub > Use AI (or in .env), "
                "or switch AI_PROVIDER=ollama."
            )
        timeout = max(cfg.ai_timeout_seconds, 300)
        if provider == "anthropic":
            return _AnthropicLLM(cfg.ai_model, api_key, timeout)
        return _OpenAICompatLLM(BASE_URLS[provider], cfg.ai_model, api_key, temp, timeout)

    if provider == "openai_compat":
        base_url = cfg.custom_base_url or os.getenv("OPENAI_COMPAT_BASE_URL", "http://127.0.0.1:1234/v1").strip()
        api_key = os.getenv("OPENAI_COMPAT_API_KEY", "").strip()
        return _OpenAICompatLLM(base_url, cfg.ai_model, api_key, temp, cfg.ai_timeout_seconds)

    raise ProviderConfigError(
        f"Unsupported AI_PROVIDER '{provider}'. Choose one of: {', '.join(SUPPORTED_PROVIDERS)}."
    )


def invoke_jarvis_prompt(prompt: str, settings: Settings | None = None, temperature: float | None = None) -> str:
    """Invoke the configured LLM strictly under the JARVIS persona & identity guard."""
    llm = build_chat_model(effective_settings(settings), temperature=temperature)
    full_prompt = f"{JARVIS_SYSTEM_PROMPT}\n\n{prompt}"
    result = llm.invoke(full_prompt)
    content = getattr(result, "content", str(result))
    if isinstance(content, list):
        content = "\n".join(
            part.get("text", str(part)) if isinstance(part, dict) else str(part)
            for part in content
        )
    return enforce_jarvis_identity(str(content).strip())


def check_provider_connection(settings: Settings | None = None) -> dict[str, Any]:
    """Send a lightweight probe prompt to verify the configured AI model responds as JARVIS."""
    cfg = effective_settings(settings)
    info = get_provider_info(cfg)
    if not info.get("supported"):
        return {**info, "ok": False, "latency_ms": 0, "response_preview": None}

    start = time.perf_counter()
    try:
        content = invoke_jarvis_prompt("Reply with exactly: JARVIS READY", cfg, temperature=0.0)
        latency_ms = int((time.perf_counter() - start) * 1000)
        return {
            **info,
            "ok": True,
            "latency_ms": latency_ms,
            "response_preview": content[:200],
            "error": None,
        }
    except Exception as exc:
        latency_ms = int((time.perf_counter() - start) * 1000)
        hint = None
        if cfg.ai_provider == "ollama":
            hint = (
                f"Ensure Ollama is running at {cfg.ollama_base_url} and the model is pulled: "
                f"ollama pull {cfg.ai_model}"
            )
        elif cfg.ai_provider == "huggingface":
            hint = "Add the Hugging Face token in Models Hub > Use AI."
        return {
            **info,
            "ok": False,
            "latency_ms": latency_ms,
            "response_preview": None,
            "error": str(exc),
            "hint": hint,
        }
