"""Optional local HTTP LLM context analyst adapter (Ollama / OpenAI-compatible, P6-G)."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Literal

from cryptoquanttrading.core.research.analyst import FilteredAnalysisContext
from cryptoquanttrading.errors import ConfigError, DataSourceError, ValidationError

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class OptionalLocalLLMContextAnalyst:
    """Opt-in local HTTP adapter implementing AIContextAnalyst without core coupling."""

    def __init__(
        self,
        *,
        model_name: str = "qwen2.5:7b-instruct",
        endpoint_url: str = "http://127.0.0.1:11434/api/generate",
        api_format: Literal["ollama", "openai"] = "ollama",
        prompt_version: str = "local-llm-context-v1",
        timeout_seconds: float | None = None,
        allow_remote: bool = False,
    ) -> None:
        if not isinstance(model_name, str) or not model_name.strip():
            raise ConfigError("model_name must be a non-empty string")
        if not isinstance(endpoint_url, str) or not endpoint_url.strip():
            raise ConfigError("endpoint_url must be a non-empty string")
        parsed = urllib.parse.urlparse(endpoint_url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ConfigError("endpoint_url must be a valid http(s) URL")
        if not allow_remote and parsed.hostname.lower() not in _LOCAL_HOSTS:
            raise ConfigError(
                f"remote LLM host '{parsed.hostname}' blocked unless allow_remote=True"
            )
        if api_format not in {"ollama", "openai"}:
            raise ConfigError("api_format must be 'ollama' or 'openai'")
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ConfigError("timeout_seconds must be positive")

        self.model_name = model_name.strip()
        self.endpoint_url = endpoint_url.strip()
        self.api_format = api_format
        self.prompt_version = prompt_version.strip() or "local-llm-context-v1"
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def build_prompt(context: FilteredAnalysisContext) -> str:
        """Build strict JSON-only contextual synthesis prompt from admissible evidence."""
        payload = json.dumps(context.as_prompt_payload(), ensure_ascii=False, sort_keys=True)
        return (
            "You are a quantitative research contextual analyst. "
            "Synthesize ONLY from the provided admissible_evidence and quantitative_snapshot. "
            "Respond ONLY with a single JSON object containing keys: "
            "summary, probabilities ({up, down, sideways}), scenarios ({bull, bear, sideways} "
            "each with name, trigger_condition, invalidation, implied_bias), "
            "cited_evidence_ids, invalidation, decision_kind, selected_strategy_id, "
            "target_weight, entry_trigger, rationale, claimed_metrics.\n"
            f"INPUT_CONTEXT={payload}"
        )

    def _build_request_body(self, context: FilteredAnalysisContext) -> bytes:
        prompt = self.build_prompt(context)
        if self.api_format == "openai":
            body: dict[str, object] = {
                "model": self.model_name,
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
            }
        else:
            body = {
                "model": self.model_name,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0},
            }
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _extract_content(envelope: object) -> str | dict[str, object]:
        if not isinstance(envelope, dict):
            raise ValidationError("LLM response envelope must be a JSON object")
        if {"summary", "probabilities", "scenarios", "cited_evidence_ids"} <= set(envelope):
            return envelope
        if "response" in envelope and isinstance(envelope["response"], (str, dict)):
            return envelope["response"]
        message = envelope.get("message")
        if isinstance(message, dict) and isinstance(message.get("content"), (str, dict)):
            return message["content"]
        choices = envelope.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict):
                msg = first.get("message")
                if isinstance(msg, dict) and isinstance(msg.get("content"), (str, dict)):
                    return msg["content"]
        raise ValidationError("unrecognized local LLM HTTP response format")

    def synthesize(self, context: FilteredAnalysisContext) -> str | dict[str, object]:
        timeout = (
            self.timeout_seconds
            if self.timeout_seconds is not None
            else float(context.timeout_seconds)
        )
        req = urllib.request.Request(
            self.endpoint_url,
            data=self._build_request_body(context),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
        except TimeoutError as exc:
            raise TimeoutError(f"local LLM endpoint timed out after {timeout}s") from exc
        except urllib.error.HTTPError as exc:
            raise DataSourceError(
                f"local LLM endpoint returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise TimeoutError(f"local LLM request timed out: {exc.reason}") from exc
            raise DataSourceError(f"local LLM endpoint unreachable: {exc.reason}") from exc
        except OSError as exc:
            raise DataSourceError(f"local LLM transport failure: {exc}") from exc

        try:
            envelope = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"invalid JSON from local LLM transport: {exc}") from exc

        content = self._extract_content(envelope)
        if isinstance(content, dict):
            parsed = dict(content)
            parsed.setdefault("model_version", self.model_name)
            parsed.setdefault("prompt_version", self.prompt_version)
            return parsed
        try:
            maybe_dict = json.loads(content)
        except json.JSONDecodeError:
            return content
        if isinstance(maybe_dict, dict):
            maybe_dict.setdefault("model_version", self.model_name)
            maybe_dict.setdefault("prompt_version", self.prompt_version)
            return maybe_dict
        return content
