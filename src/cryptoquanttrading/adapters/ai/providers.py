"""Multi-provider LLM macro intelligence & Copilot adapter (Gemini / OpenAI / Ollama, P10-1)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from decimal import Decimal

from cryptoquanttrading.adapters.ai.config_store import LLMProviderConfig, LLMProviderKind
from cryptoquanttrading.core.research.macro import (
    MacroDomainWeights,
    MacroIntelItem,
    MacroVerdict,
    suggest_dynamic_regime_weights,
    synthesize_macro_verdict,
)
from cryptoquanttrading.errors import DataSourceError, ValidationError

JsonHttpTransport = Callable[[str, dict[str, str], bytes, float], dict[str, object]]


def _default_json_post(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout: float,
) -> dict[str, object]:
    req = urllib.request.Request(
        url,
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except TimeoutError as exc:
        raise TimeoutError(f"LLM endpoint timed out after {timeout}s") from exc
    except urllib.error.HTTPError as exc:
        raise DataSourceError(f"LLM endpoint returned HTTP {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise DataSourceError(f"LLM endpoint unreachable: {exc.reason}") from exc
    except OSError as exc:
        raise DataSourceError(f"LLM transport error: {exc}") from exc

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError(f"invalid JSON envelope from LLM endpoint: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValidationError("LLM response envelope must be a JSON object")
    return parsed


def _extract_llm_text(provider: LLMProviderKind, envelope: dict[str, object]) -> str:
    if provider is LLMProviderKind.GEMINI:
        cands = envelope.get("candidates")
        if isinstance(cands, list) and cands and isinstance(cands[0], dict):
            content = cands[0].get("content")
            if isinstance(content, dict):
                parts = content.get("parts")
                if isinstance(parts, list) and parts and isinstance(parts[0], dict):
                    txt = parts[0].get("text")
                    if isinstance(txt, str):
                        return txt
        raise ValidationError("unrecognized Gemini response structure")
    if provider is LLMProviderKind.OPENAI:
        choices = envelope.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                return msg["content"]
        raise ValidationError("unrecognized OpenAI response structure")
    if provider is LLMProviderKind.OLLAMA:
        resp = envelope.get("response")
        if isinstance(resp, str):
            return resp
        msg = envelope.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            return msg["content"]
        raise ValidationError("unrecognized Ollama response structure")
    raise ValidationError(f"provider {provider.value} does not support text extraction")


class MultiProviderMacroLLM:
    """Macro context synthesis & Copilot Q&A over Gemini, OpenAI, Ollama, or deterministic fallback."""

    def __init__(
        self,
        config: LLMProviderConfig,
        *,
        transport: JsonHttpTransport | None = None,
    ) -> None:
        self._config = config
        self._transport = transport if transport is not None else _default_json_post

    @property
    def config(self) -> LLMProviderConfig:
        return self._config

    def _can_call_remote_or_local(self) -> tuple[bool, str | None]:
        prov = self._config.provider
        if prov is LLMProviderKind.FALLBACK:
            return False, None
        if prov in {LLMProviderKind.GEMINI, LLMProviderKind.OPENAI}:
            if not self._config.resolved_secret():
                return False, f"{prov.value.upper()} API 키 미설정 — 매크로 가중치 폴백 사용 중"
        return True, None

    def _invoke_prompt(self, prompt: str, *, expect_json: bool) -> str:
        prov = self._config.provider
        model = self._config.model_name
        timeout = self._config.timeout_seconds

        if prov is LLMProviderKind.GEMINI:
            base = self._config.endpoint_url.rstrip("/")
            url = f"{base}/models/{urllib.parse.quote(model, safe='')}:generateContent"
            secret = self._config.resolved_secret()
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": secret,
            }
            gen_cfg: dict[str, object] = {"temperature": 0.1}
            if expect_json:
                gen_cfg["responseMimeType"] = "application/json"
            payload = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            }
        elif prov is LLMProviderKind.OPENAI:
            url = self._config.endpoint_url
            secret = self._config.resolved_secret()
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {secret}",
            }
            payload = {
                "model": model,
                "temperature": 0.1,
                "messages": [{"role": "user", "content": prompt}],
            }
            if expect_json:
                payload["response_format"] = {"type": "json_object"}
        elif prov is LLMProviderKind.OLLAMA:
            url = self._config.endpoint_url
            headers = {"Content-Type": "application/json"}
            payload = {
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.1},
            }
            if expect_json:
                payload["format"] = "json"
        else:
            raise ValidationError("fallback provider cannot execute HTTP call")

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        envelope = self._transport(url, headers, body, timeout)
        return _extract_llm_text(prov, envelope)

    def synthesize_with_mode(
        self,
        items: list[MacroIntelItem] | tuple[MacroIntelItem, ...],
        anchor_weights: MacroDomainWeights,
        *,
        auto_weight_mode: bool = False,
        symbol: str = "BTCUSDT",
        timeframe: str = "1h",
        market_trend_score: Decimal = Decimal("0.35"),
    ) -> tuple[MacroVerdict, str | None, MacroDomainWeights, str]:
        """Synthesize verdict and optionally auto-tilt domain weights around user's anchor."""
        effective_weights = anchor_weights
        weight_reason = ""
        if auto_weight_mode:
            effective_weights, weight_reason = suggest_dynamic_regime_weights(
                items, anchor_weights
            )
        verdict, note = self.synthesize(
            items,
            effective_weights,
            symbol=symbol,
            timeframe=timeframe,
            market_trend_score=market_trend_score,
        )
        return verdict, note, effective_weights, weight_reason

    def synthesize(
        self,
        items: list[MacroIntelItem] | tuple[MacroIntelItem, ...],
        weights: MacroDomainWeights,
        *,
        symbol: str = "BTCUSDT",
        timeframe: str = "1h",
        market_trend_score: Decimal = Decimal("0.35"),
    ) -> tuple[MacroVerdict, str | None]:
        """Return MacroVerdict synthesized by LLM (or safe fallback + reason note on error)."""
        baseline = synthesize_macro_verdict(
            items,
            weights,
            symbol=symbol,
            timeframe=timeframe,
            market_trend_score=market_trend_score,
            model_label=f"{self._config.provider.value}:{self._config.model_name}",
        )
        can_call, reason = self._can_call_remote_or_local()
        if not can_call:
            return (
                MacroVerdict(
                    symbol=baseline.symbol,
                    timeframe=baseline.timeframe,
                    total_score=baseline.total_score,
                    target_weight_pct=baseline.target_weight_pct,
                    regime_label=baseline.regime_label,
                    confidence_label=baseline.confidence_label,
                    narrative=baseline.narrative,
                    invalidation_rule=baseline.invalidation_rule,
                    domain_contributions=baseline.domain_contributions,
                    fact_summaries=baseline.fact_summaries,
                    rumor_summaries=baseline.rumor_summaries,
                    rumor_conflict_count=baseline.rumor_conflict_count,
                    selected_strategy_id=baseline.selected_strategy_id,
                    model_label=(
                        "macro-weighted-fallback"
                        if self._config.provider is not LLMProviderKind.FALLBACK
                        else baseline.model_label
                    ),
                ),
                reason,
            )

        context_payload = {
            "symbol": symbol,
            "timeframe": timeframe,
            "weights": weights.as_dict(),
            "baseline_contributions": list(baseline.domain_contributions),
            "facts": [it.as_dict() for it in items if not it.is_rumor][:12],
            "rumors": [it.as_dict() for it in items if it.is_rumor][:12],
        }
        prompt = (
            "당신은 거시경제·유동성·외교·크립토 매크로 트레이딩 참모입니다. "
            "확정 정보(facts)와 미확인 첩보(rumors) 사이의 신빙성, 선반영, 충돌 맥락을 분석해 "
            "반드시 단일 JSON 객체로만 답하세요. 키: "
            "target_weight_pct(0~85 정수), regime_label(짧은 한국어), confidence_label(높음/중립/경계), "
            "narrative(정보 vs 첩보 맥락을 대비 설명하는 2~3문장 한국어), invalidation_rule(무효화 기준 1문장 한국어).\n"
            f"INPUT={json.dumps(context_payload, ensure_ascii=False)}"
        )
        try:
            raw_text = self._invoke_prompt(prompt, expect_json=True)
            cleaned = raw_text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.strip("`").lstrip("json").strip()
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                raise ValidationError("LLM JSON payload must be an object")
            weight_val = int(parsed.get("target_weight_pct", baseline.target_weight_pct))
            weight_val = max(0, min(85, weight_val))
            regime = str(parsed.get("regime_label", baseline.regime_label)).strip() or baseline.regime_label
            conf = str(parsed.get("confidence_label", baseline.confidence_label)).strip() or baseline.confidence_label
            narrative = str(parsed.get("narrative", baseline.narrative)).strip() or baseline.narrative
            invalidation = (
                str(parsed.get("invalidation_rule", baseline.invalidation_rule)).strip()
                or baseline.invalidation_rule
            )
            return (
                MacroVerdict(
                    symbol=baseline.symbol,
                    timeframe=baseline.timeframe,
                    total_score=baseline.total_score,
                    target_weight_pct=weight_val,
                    regime_label=regime,
                    confidence_label=conf,
                    narrative=narrative,
                    invalidation_rule=invalidation,
                    domain_contributions=baseline.domain_contributions,
                    fact_summaries=baseline.fact_summaries,
                    rumor_summaries=baseline.rumor_summaries,
                    rumor_conflict_count=baseline.rumor_conflict_count,
                    selected_strategy_id=baseline.selected_strategy_id,
                    model_label=f"{self._config.provider.value}:{self._config.model_name}",
                ),
                None,
            )
        except Exception as exc:
            return baseline, f"LLM 호출 실패로 안전 폴백 사용 ({exc})"

    def answer_copilot(
        self,
        question: str,
        *,
        verdict: MacroVerdict,
        items: list[MacroIntelItem] | tuple[MacroIntelItem, ...],
        weights: MacroDomainWeights,
    ) -> tuple[str, MacroDomainWeights | None]:
        """Answer a trader's follow-up question in Korean; optionally suggest updated weights."""
        clean_q = question.strip()
        if not clean_q:
            raise ValidationError("question cannot be empty")

        suggested_weights: MacroDomainWeights | None = None
        if any(k in clean_q for k in ("보수", "외교 높", "외교 가중", "리스크 높")):
            suggested_weights = MacroDomainWeights(
                liquidity=25, diplomacy=55, news=10, market=10
            )
        elif any(k in clean_q for k in ("유동성 높", "유동성 중시", "통화량")):
            suggested_weights = MacroDomainWeights(
                liquidity=55, diplomacy=20, news=15, market=10
            )

        can_call, _ = self._can_call_remote_or_local()
        if can_call:
            prompt = (
                "당신은 거시경제·지정학·유동성 기반 퀀트 트레이딩 AI 참모입니다. "
                "아래 현재 판단과 정보/첩보 피드를 바탕으로 사용자의 질문에 한국어로 명확하고 간결하게(3~4문장) 답하세요.\n"
                f"CURRENT_VERDICT={json.dumps(verdict.as_dict(), ensure_ascii=False)}\n"
                f"WEIGHTS={json.dumps(weights.as_dict(), ensure_ascii=False)}\n"
                f"ITEMS={json.dumps([i.as_dict() for i in items[:10]], ensure_ascii=False)}\n"
                f"QUESTION={clean_q}"
            )
            try:
                reply = self._invoke_prompt(prompt, expect_json=False).strip()
                if reply:
                    return reply, suggested_weights
            except Exception:
                pass

        # Deterministic contextual fallback answers when offline/no API key
        if suggested_weights is not None and suggested_weights.diplomacy >= 50:
            preview = synthesize_macro_verdict(
                items,
                suggested_weights,
                symbol=verdict.symbol,
                timeframe=verdict.timeframe,
                model_label=verdict.model_label,
            )
            return (
                f"외교·지정학 가중치를 55%로 상향 반영했습니다. 미확인 첩보 리스크가 더 크게 반영되어 "
                f"권고 목표 비중이 {preview.target_weight_pct}%({preview.regime_label})로 조정됩니다.",
                suggested_weights,
            )
        if any(k in clean_q for k in ("거짓", "루머", "해소", "오보")):
            no_rumor = [it for it in items if not it.is_rumor]
            preview = synthesize_macro_verdict(
                no_rumor,
                weights,
                symbol=verdict.symbol,
                timeframe=verdict.timeframe,
                model_label=verdict.model_label,
            )
            return (
                f"만약 현재 미확인 악재 첩보가 거짓 루머로 확인되어 제거되면, 팩트 기반 점수가 개선되어 "
                f"{verdict.symbol} 목표 비중을 {verdict.target_weight_pct}% → {preview.target_weight_pct}%까지 상향할 여지가 생깁니다. "
                f"공식 부인 보도 직후 분할 증액을 권고합니다.",
                None,
            )
        if any(k in clean_q for k in ("위험", "손절", "무효", "반전")):
            return f"현재 핵심 무효화 시나리오: {verdict.invalidation_rule}. 현재 미확인 악재 첩보는 {verdict.rumor_conflict_count}건입니다.", None

        return (
            f"{verdict.symbol} 기준 현재 판단은 '{verdict.regime_label}'(권고 비중 {verdict.target_weight_pct}%)입니다. "
            f"{verdict.narrative}",
            suggested_weights,
        )
