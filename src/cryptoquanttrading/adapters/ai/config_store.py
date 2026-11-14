"""Isolated local configuration store for LLM research providers (P10-1).

Strictly separated from `ui_settings.json` and exchange-order prohibitions:
stores only non-exchange research LLM preferences (`gemini`, `openai`, `ollama`, `fallback`).
"""

from __future__ import annotations

import base64
import ctypes
import json
import logging
import os
from collections.abc import Mapping
from ctypes import wintypes
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from cryptoquanttrading.errors import StorageError, ValidationError

logger = logging.getLogger(__name__)
_DPAPI_ENTROPY = b"CryptoQuantTrading-LLM-Secret-v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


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
    llm_secret: str = field(default="", repr=False)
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

    def secret_source(self, environ: Mapping[str, str] | None = None) -> str:
        """Identify active secret origin (`env`, `protected_store`, or `none`) with env precedence."""
        env = os.environ if environ is None else environ
        if env.get("CQT_LLM_API_KEY", "").strip():
            return "env:CQT_LLM_API_KEY"
        if self.provider is LLMProviderKind.GEMINI and env.get("GEMINI_API_KEY", "").strip():
            return "env:GEMINI_API_KEY"
        if self.provider is LLMProviderKind.OPENAI and env.get("OPENAI_API_KEY", "").strip():
            return "env:OPENAI_API_KEY"
        if self.llm_secret.strip():
            return "protected_store"
        return "none"

    def resolved_secret(self, environ: Mapping[str, str] | None = None) -> str:
        """Resolve API token with OS environment variables taking precedence over stored secret."""
        env = os.environ if environ is None else environ
        universal = env.get("CQT_LLM_API_KEY", "").strip()
        if universal:
            return universal
        if self.provider is LLMProviderKind.GEMINI:
            gem = env.get("GEMINI_API_KEY", "").strip()
            if gem:
                return gem
        if self.provider is LLMProviderKind.OPENAI:
            oai = env.get("OPENAI_API_KEY", "").strip()
            if oai:
                return oai
        return self.llm_secret.strip()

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
            "secret_source": self.secret_source(environ),
            "timeout_seconds": self.timeout_seconds,
        }


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]


def _protect_secret(plaintext: str) -> str:
    """Protect secret using Windows DPAPI (falls back to POSIX 0600 store off-Windows)."""
    raw = plaintext.encode("utf-8")
    if os.name != "nt":
        return "posix-b64:" + base64.b64encode(raw).decode("ascii")

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    in_buf = ctypes.create_string_buffer(raw, len(raw))
    ent_buf = ctypes.create_string_buffer(_DPAPI_ENTROPY, len(_DPAPI_ENTROPY))
    in_blob = _DataBlob(len(raw), ctypes.cast(in_buf, ctypes.c_void_p))
    ent_blob = _DataBlob(len(_DPAPI_ENTROPY), ctypes.cast(ent_buf, ctypes.c_void_p))
    out_blob = _DataBlob()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "CryptoQuantTrading-LLM",
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise StorageError("Windows DPAPI CryptProtectData failed")
    try:
        protected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)
    return "dpapi:" + base64.b64encode(protected).decode("ascii")


def _unprotect_secret(encoded: str) -> str:
    """Reverse `_protect_secret` for Windows DPAPI or POSIX fallback."""
    stripped = encoded.strip()
    if not stripped:
        return ""
    if stripped.startswith("posix-b64:"):
        return base64.b64decode(stripped.removeprefix("posix-b64:")).decode("utf-8")
    if stripped.startswith("dpapi:"):
        if os.name != "nt":
            raise StorageError("DPAPI-protected secret cannot be decrypted on non-Windows OS")
        payload = base64.b64decode(stripped.removeprefix("dpapi:"))
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel32.LocalFree.restype = wintypes.HLOCAL

        in_buf = ctypes.create_string_buffer(payload, len(payload))
        ent_buf = ctypes.create_string_buffer(_DPAPI_ENTROPY, len(_DPAPI_ENTROPY))
        in_blob = _DataBlob(len(payload), ctypes.cast(in_buf, ctypes.c_void_p))
        ent_blob = _DataBlob(len(_DPAPI_ENTROPY), ctypes.cast(ent_buf, ctypes.c_void_p))
        out_blob = _DataBlob()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(ent_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise StorageError("Windows DPAPI CryptUnprotectData failed")
        try:
            raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            if out_blob.pbData:
                kernel32.LocalFree(out_blob.pbData)
        return raw.decode("utf-8")
    raise StorageError("Unsupported protected secret format")


class LLMConfigStore:
    """Atomic file store separating `llm_provider_config.json` from protected secrets."""

    FILENAME = "llm_provider_config.json"
    SECRET_FILENAME = ".llm_secret.dpapi"

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = Path(data_dir)
        self._path = self._data_dir / self.FILENAME
        self._secret_path = self._data_dir / self.SECRET_FILENAME

    @property
    def path(self) -> Path:
        return self._path

    def _read_protected_secret(self) -> str:
        if not self._secret_path.exists():
            return ""
        try:
            return _unprotect_secret(self._secret_path.read_text(encoding="utf-8"))
        except (OSError, StorageError, ValueError) as exc:
            logger.warning("Failed to decrypt protected LLM secret: %s", exc)
            return ""

    def _write_protected_secret(self, secret: str) -> None:
        clean = secret.strip()
        if not clean:
            if self._secret_path.exists():
                self._secret_path.unlink()
            return
        self._data_dir.mkdir(parents=True, exist_ok=True)
        encoded = _protect_secret(clean)
        tmp = self._secret_path.with_name(f".{self._secret_path.name}.tmp.{os.getpid()}")
        tmp.write_text(encoded, encoding="utf-8")
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, self._secret_path)

    def _write_config_json(self, config: LLMProviderConfig, *, has_stored_secret: bool) -> Path:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "provider": config.provider.value,
            "model_name": config.model_name,
            "endpoint_url": config.endpoint_url,
            "secret_storage": ("dpapi" if os.name == "nt" else "restricted_file")
            if has_stored_secret
            else "none",
            "timeout_seconds": config.timeout_seconds,
        }
        tmp = self._path.with_name(f".{self._path.name}.tmp.{os.getpid()}")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)
        return self._path

    def load_or_default(self) -> LLMProviderConfig:
        if not self._path.exists():
            return LLMProviderConfig.default_for(LLMProviderKind.GEMINI)
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            provider = LLMProviderKind(str(raw.get("provider", LLMProviderKind.GEMINI.value)))
            model_name = str(raw.get("model_name", _DEFAULT_MODELS[provider]))
            endpoint_url = str(raw.get("endpoint_url", _DEFAULT_ENDPOINTS[provider]))
            timeout_seconds = float(raw.get("timeout_seconds", 20.0))

            stored_secret = self._read_protected_secret()
            if "llm_secret" in raw:
                legacy_secret = str(raw.get("llm_secret", "")).strip()
                if legacy_secret and not stored_secret:
                    self._write_protected_secret(legacy_secret)
                    stored_secret = legacy_secret
                migrated_cfg = LLMProviderConfig(
                    provider=provider,
                    model_name=model_name,
                    endpoint_url=endpoint_url,
                    llm_secret=stored_secret,
                    timeout_seconds=timeout_seconds,
                )
                self._write_config_json(migrated_cfg, has_stored_secret=bool(stored_secret))
                logger.info("Migrated legacy plaintext llm_secret out of %s", self._path)
                return migrated_cfg

            return LLMProviderConfig(
                provider=provider,
                model_name=model_name,
                endpoint_url=endpoint_url,
                llm_secret=stored_secret,
                timeout_seconds=timeout_seconds,
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError, ValidationError):
            return LLMProviderConfig.default_for(LLMProviderKind.GEMINI)

    def save(self, config: LLMProviderConfig) -> Path:
        try:
            clean_secret = config.llm_secret.strip()
            self._write_protected_secret(clean_secret)
            return self._write_config_json(config, has_stored_secret=bool(clean_secret))
        except OSError as exc:
            raise StorageError(f"failed saving LLM provider config: {exc}") from exc
