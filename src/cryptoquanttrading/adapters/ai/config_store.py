"""Isolated local configuration store for LLM research providers (P10-1).

Strictly separated from `ui_settings.json` and exchange-order prohibitions:
stores only non-exchange research LLM preferences (`gemini`, `openai`, `ollama`, `fallback`).
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from cryptoquanttrading.errors import StorageError, ValidationError


class LLMProviderKind(StrEnum):
    """Supported research LLM provider backends."""

    GEMINI = "gemini"
    OPENAI = "openai"
    OLLAMA = "ollama"
    FALLBACK = "fallback"


_DEFAULT_MODELS: dict[LLMProviderKind, str] = {
    LLMProviderKind.GEMINI: "gemini-2.5-flash",
    LLMProviderKind.OPENAI: "gpt-4.1-mini",
    LLMProviderKind.OLLAMA: "qwen2.5:7b-instruct",
    LLMProviderKind.FALLBACK: "macro-weighted-v1",
}

_DEFAULT_ENDPOINTS: dict[LLMProviderKind, str] = {
    LLMProviderKind.GEMINI: "https://generativelanguage.googleapis.com/v1beta",
    LLMProviderKind.OPENAI: "https://api.openai.com/v1/chat/completions",
    LLMProviderKind.OLLAMA: "http://127.0.0.1:11434/api/generate",
    LLMProviderKind.FALLBACK: "",
}


@dataclass(frozen=True, slots=True)
class LLMProviderConfig:
    """Validated research-only LLM provider settings."""

    provider: LLMProviderKind = LLMProviderKind.GEMINI
    model_name: str = "gemini-2.5-flash"
    endpoint_url: str = "https://generativelanguage.googleapis.com/v1beta"
    llm_secret: str = ""
    timeout_seconds: float = 20.0

    def __post_init__(self) -> None:
        if not isinstance(self.provider, LLMProviderKind):
            raise ValidationError("provider must be a LLMProviderKind")
        clean_model = self.model_name.strip()
        if not clean_model:
            clean_model = _DEFAULT_MODELS[self.provider]
        object.__setattr__(self, "model_name", clean_model)
        clean_endpoint = self.endpoint_url.strip() or _DEFAULT_ENDPOINTS[self.provider]
        object.__setattr__(self, "endpoint_url", clean_endpoint)
        if self.timeout_seconds <= 0:
            raise ValidationError("timeout_seconds must be positive")

    @classmethod
    def default_for(cls, provider: LLMProviderKind) -> LLMProviderConfig:
        return cls(
            provider=provider,
            model_name=_DEFAULT_MODELS[provider],
            endpoint_url=_DEFAULT_ENDPOINTS[provider],
        )

    def resolved_secret(self, environ: Mapping[str, str] | None = None) -> str:
        """Resolve stored research LLM token or environment variable fallback."""
        if self.llm_secret.strip():
            return self.llm_secret.strip()
        env = os.environ if environ is None else environ
        if self.provider is LLMProviderKind.GEMINI:
            return env.get("GEMINI_API_KEY", "").strip()
        if self.provider is LLMProviderKind.OPENAI:
            return env.get("OPENAI_API_KEY", "").strip()
        return ""

    def masked_summary(self, environ: Mapping[str, str] | None = None) -> dict[str, object]:
        """Return UI-safe dictionary without exposing plaintext secrets."""
        secret = self.resolved_secret(environ)
        masked = ""
        if secret:
            masked = f"{secret[:4]}...{secret[-3:]}" if len(secret) > 8 else "****"
        return {
            "provider": self.provider.value,
            "model_name": self.model_name,
            "endpoint_url": self.endpoint_url,
            "has_key": bool(secret),
            "masked_key": masked,
            "timeout_seconds": self.timeout_seconds,
        }


class LLMConfigStore:
    """Atomic file store for `llm_provider_config.json` in `data_dir`."""

    FILENAME = "llm_provider_config.json"

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._path = self._data_dir / self.FILENAME

    @property
    def path(self) -> Path:
        return self._path

    def load_or_default(self) -> LLMProviderConfig:
        if not self._path.exists():
            return LLMProviderConfig.default_for(LLMProviderKind.GEMINI)
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            provider = LLMProviderKind(str(raw.get("provider", LLMProviderKind.GEMINI.value)))
            return LLMProviderConfig(
                provider=provider,
                model_name=str(raw.get("model_name", _DEFAULT_MODELS[provider])),
                endpoint_url=str(raw.get("endpoint_url", _DEFAULT_ENDPOINTS[provider])),
                llm_secret=str(raw.get("llm_secret", "")),
                timeout_seconds=float(raw.get("timeout_seconds", 20.0)),
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError, ValidationError):
            return LLMProviderConfig.default_for(LLMProviderKind.GEMINI)

    def save(self, config: LLMProviderConfig) -> Path:
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "provider": config.provider.value,
                "model_name": config.model_name,
                "endpoint_url": config.endpoint_url,
                "llm_secret": config.llm_secret,
                "timeout_seconds": config.timeout_seconds,
            }
            tmp = self._path.with_name(f".{self._path.name}.tmp.{os.getpid()}")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)
            return self._path
        except OSError as exc:
            raise StorageError(f"failed saving LLM provider config: {exc}") from exc
