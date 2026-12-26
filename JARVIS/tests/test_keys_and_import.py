"""Encrypted key storage, cloud provider requests and forgiving GitHub URLs."""

import os

import pytest

from app import gitops, providers, secretstore
from app.config import Settings


def test_keys_are_encrypted_and_removable(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("JARVIS_SECRETS_FILE", str(tmp_path / "secrets.enc"))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    secretstore.save("SARVAM_API_KEY", "sk_test_123")
    assert b"sk_test_123" not in (tmp_path / "secrets.enc").read_bytes()
    os.environ.pop("SARVAM_API_KEY")
    secretstore.load_into_env()
    assert os.environ["SARVAM_API_KEY"] == "sk_test_123"
    secretstore.save("SARVAM_API_KEY", "")
    assert "SARVAM_API_KEY" not in os.environ
    with pytest.raises(ValueError):
        secretstore.save("PATH", "x")


@pytest.mark.parametrize("provider", [p for p in providers.BASE_URLS])
def test_every_cloud_provider_builds_a_request(provider, monkeypatch):
    seen = {}

    def fake(url, headers, payload, timeout):
        seen.update(url=url, headers=headers, payload=payload)
        if provider == "anthropic":
            return {"content": [{"type": "text", "text": "ok"}]}
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(providers, "_http_json", fake)
    monkeypatch.setenv(providers.PROVIDER_METADATA[provider]["env_key"], "k")
    providers._RUNTIME_OVERRIDE.clear()
    cfg = Settings.from_env()
    object.__setattr__(cfg, "ai_provider", provider)
    object.__setattr__(cfg, "ai_model", providers.DEFAULT_MODELS[provider])
    assert providers.build_chat_model(cfg).invoke("hi").content == "ok"
    assert seen["url"].startswith(providers.BASE_URLS[provider])


@pytest.mark.parametrize("url", [
    "me/repo", "github.com/me/repo", "https://www.github.com/me/repo.git", "git@github.com:me/repo.git",
    "https://github.com/me/repo/tree/main", "https://github.com/me/repo?tab=readme",
])
def test_pasted_github_urls_work(url):
    assert gitops.parse_github_url(url) == ("me", "repo")
