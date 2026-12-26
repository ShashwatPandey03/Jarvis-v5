"""API keys and the GitHub token, encrypted at rest.

The encrypted file lives in the project's data folder; the key that opens it lives
in the user's home folder, so sharing or zipping the project does not leak secrets.
This does not protect against someone who can already use your Windows account.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from app.config import PROJECT_ROOT

SECRET_NAMES = (
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "SARVAM_API_KEY", "TOGETHER_API_KEY", "FIREWORKS_API_KEY", "CEREBRAS_API_KEY", "NVIDIA_API_KEY", "MOONSHOT_API_KEY", "GROQ_API_KEY",
    "MISTRAL_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY", "XAI_API_KEY",
    "HUGGINGFACEHUB_API_TOKEN", "OPENAI_COMPAT_API_KEY", "GITHUB_TOKEN",
)


def _key_file() -> Path:
    return Path(os.getenv("JARVIS_HOME") or Path.home() / ".jarvis") / "secret.key"


def _data_file() -> Path:
    return Path(os.getenv("JARVIS_SECRETS_FILE") or PROJECT_ROOT / "data" / "secrets.enc")


def _cipher():
    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:
        raise RuntimeError("Missing package 'cryptography'. Run: pip install -r requirements.txt") from exc
    path = _key_file()
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(Fernet.generate_key())
    return Fernet(path.read_bytes())


def _read() -> dict[str, str]:
    path = _data_file()
    if not path.is_file():
        return {}
    try:
        return json.loads(_cipher().decrypt(path.read_bytes()))
    except Exception as exc:
        raise RuntimeError(f"Saved keys cannot be opened. Delete {path} and enter them again.") from exc


def save(name: str, value: str) -> None:
    """Store a secret; an empty value removes it."""
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown secret '{name}'.")
    value = value.strip()
    if any(c.isspace() for c in value) or not value.isascii():
        raise ValueError("A key cannot contain spaces or special characters. Copy it again.")
    data = _read()
    if value:
        data[name] = value
        os.environ[name] = value
    else:
        data.pop(name, None)
        os.environ.pop(name, None)
    path = _data_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(_cipher().encrypt(json.dumps(data).encode()))
    os.replace(temp, path)


def load_into_env() -> None:
    for name, value in _read().items():
        os.environ[name] = value


def configured() -> dict[str, bool]:
    return {name: bool(os.getenv(name, "").strip()) for name in SECRET_NAMES}
