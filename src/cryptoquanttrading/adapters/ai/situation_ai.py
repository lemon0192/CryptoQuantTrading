"""BAZE Gateway AI adapter for White House Situation Room subtext decoding & VIP Q&A.

Server-only module: reads `BAZE_API_KEY` and `BAZE_API_BASE` from environment.
Never exposes keys or raw upstream errors to client payloads.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence

from cryptoquanttrading.core.research.situation_room import (
    ImpactDirection,
    IntelDomain,
    IntelType,
    PresidentDailyBrief,
    SituationIntelItem,
    TrustTier,
    answer_vip_question_deterministically,
    decode_intel_heuristically,
)
from cryptoquanttrading.errors import DataSourceError

RETRYABLE_AI_ERROR_MESSAGE = (
    "AI 요청을 완료하지 못했어요. 다시 시도해 주세요. 계속되면 앱 관리자에게 알려 주세요."
)
DEFAULT_BAZE_MODEL = "gpt-6-luna"

GatewayTransport = Callable[[str, dict[str, str], bytes, float], dict[str, object]]


def strip_markdown_artifacts(text: str) -> str:
    """Ensure plain Korean prose with zero raw markdown symbols (`**`, `###`, backticks)."""
    cleaned = text.replace("**", "").replace("__", "").replace("`", "")
    lines: list[str] = []
    for raw_line in cleaned.splitlines():
        line = re.sub(r"^\s*#{1,6}\s*", "", raw_line).strip()
        line = re.sub(r"^\s*[-*•]\s+", "", line).strip()
        if line:
            lines.append(line)
    return " ".join(lines).strip()


def _default_gateway_post(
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
    except (TimeoutError, urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
        raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE) from exc

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE) from exc
    if not isinstance(parsed, dict):
        raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE)
    return parsed


class SituationGatewayAI:
    """Calls BAZE AI Gateway when configured, with deterministic offline fallback."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_base: str | None = None,
        model: str = DEFAULT_BAZE_MODEL,
        transport: GatewayTransport | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._api_key = api_key
        self._api_base = api_base
        self._model = model
        self._transport = transport if transport is not None else _default_gateway_post
        self._timeout = timeout_seconds

    def _credentials(self) -> tuple[str, str]:
        key = (
            self._api_key
            if self._api_key is not None
            else os.environ.get("BAZE_API_KEY", "").strip()
        )
        base = (
            self._api_base
            if self._api_base is not None
            else os.environ.get("BAZE_API_BASE", "").strip()
        )
        return key, base

    @property
    def is_configured(self) -> bool:
        key, base = self._credentials()
        return bool(key and base)

    def _chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        max_tokens: int = 550,
    ) -> str:
        key, base = self._credentials()
        if not key or not base:
            raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE)
        url = f"{base.rstrip('/')}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        }
        payload: dict[str, object] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        envelope = self._transport(
            url,
            headers,
            json.dumps(payload).encode("utf-8"),
            self._timeout,
        )
        choices = envelope.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                content = msg["content"].strip()
                if content:
                    return content
        raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE)

    def decode_intel(
        self,
        raw_text: str,
        *,
        intel_id: str,
        published_at: str,
        item_type: IntelType = IntelType.OFFICIAL_REMARK,
        speaker_name: str = "",
        speaker_role: str = "",
        source_name: str = "",
        use_ai: bool = True,
    ) -> tuple[SituationIntelItem, str]:
        """Decode official remark / news / field intel into subtext and trust tier."""
        if not use_ai or not self.is_configured:
            item = decode_intel_heuristically(
                raw_text,
                intel_id=intel_id,
                published_at=published_at,
                item_type=item_type,
                speaker_name=speaker_name,
                speaker_role=speaker_role,
                source_name=source_name,
            )
            return item, "rule_engine"

        system_prompt = (
            "당신은 백악관 상황실 제3본부(공직자·정책 해독국) 및 제5본부(방첩·진위 검증실) 수석 분석관입니다. "
            "입력된 발언·뉴스·첩보를 분석해 반드시 순수 JSON 객체만 반환하세요. 마크다운 기호(**, #, -)는 절대 쓰지 마세요.\n"
            "필수 JSON 키:\n"
            "- domain: 'liquidity' | 'diplomacy' | 'policy' | 'market' 중 하나\n"
            "- trust_tier: 'tier1_official' (정부·중앙은행·당국 공식 발언/발표) | 'tier2_credible' (유력 언론·기관 집계) | 'tier3_rumor' (익명·소문·미확인 첩보)\n"
            "- direction: 'bullish' (유동성 완화·수급 호재) | 'neutral' (원론적 중립) | 'bearish' (긴축·규제·지정학 경계)\n"
            "- impact_score: 20~95 사이 정수\n"
            "- speaker_name: 발언자 이름 또는 주체 (한국어, 모르면 입력 문맥에서 추론)\n"
            "- speaker_role: 직책 또는 발표 성격 (한국어)\n"
            "- surface_summary: 표면적으로 말한 핵심 요지 1~2문장 (한국어 평문)\n"
            "- hidden_context: 발언 배경·정치적 의도·시장 파급 속뜻 해독 2문장 (한국어 평문)"
        )
        user_prompt = (
            f"접수 분류: {item_type.value}\n"
            f"입력 발언자: {speaker_name or '미지정'}\n"
            f"입력 직책: {speaker_role or '미지정'}\n"
            f"입력 출처: {source_name or '상황실 직접 접수'}\n"
            f"원문 내용: {raw_text.strip()}"
        )
        raw_reply = self._chat_completion(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=True,
            max_tokens=500,
        )
        try:
            start = raw_reply.find("{")
            end = raw_reply.rfind("}")
            parsed = json.loads(raw_reply[start : end + 1] if start != -1 and end != -1 else raw_reply)
        except json.JSONDecodeError as exc:
            raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE) from exc

        if not isinstance(parsed, dict):
            raise DataSourceError(RETRYABLE_AI_ERROR_MESSAGE)

        domain_val = str(parsed.get("domain", "policy")).strip().lower()
        domain = (
            IntelDomain(domain_val)
            if domain_val in {d.value for d in IntelDomain}
            else IntelDomain.POLICY
        )

        tier_val = str(parsed.get("trust_tier", "tier2_credible")).strip().lower()
        if item_type is IntelType.FIELD_INTEL:
            trust_tier = TrustTier.TIER3_RUMOR
        elif tier_val in {t.value for t in TrustTier}:
            trust_tier = TrustTier(tier_val)
        else:
            trust_tier = TrustTier.TIER2_CREDIBLE

        dir_val = str(parsed.get("direction", "neutral")).strip().lower()
        direction = (
            ImpactDirection(dir_val)
            if dir_val in {d.value for d in ImpactDirection}
            else ImpactDirection.NEUTRAL
        )

        try:
            score = max(15, min(95, int(parsed.get("impact_score", 60))))
        except (TypeError, ValueError):
            score = 60

        eff_speaker = strip_markdown_artifacts(
            str(parsed.get("speaker_name") or speaker_name or "주요 당국자")
        )
        eff_role = strip_markdown_artifacts(
            str(parsed.get("speaker_role") or speaker_role or "정책 브리핑")
        )
        surface = strip_markdown_artifacts(str(parsed.get("surface_summary") or raw_text[:130]))
        hidden = strip_markdown_artifacts(
            str(
                parsed.get("hidden_context")
                or "표면 발언 이면의 실제 자금 유입 여부와 차트 지지선 반응을 함께 대조해야 합니다."
            )
        )
        eff_source = source_name.strip() or (
            "상황실 직접 접수 · AI 검증"
            if trust_tier is not TrustTier.TIER3_RUMOR
            else "현장 첩보 접수 · 격리 감시"
        )

        return (
            SituationIntelItem(
                intel_id=intel_id,
                item_type=item_type,
                domain=domain,
                trust_tier=trust_tier,
                direction=direction,
                impact_score=score,
                speaker_name=eff_speaker,
                speaker_role=eff_role,
                source_name=eff_source,
                published_at=published_at,
                surface_summary=surface,
                hidden_context=hidden,
                is_example=False,
            ),
            "baze_ai",
        )

    def ask_chief_of_staff(
        self,
        question: str,
        *,
        brief: PresidentDailyBrief,
        items: Sequence[SituationIntelItem],
        recent_qa: Sequence[dict[str, str]] = (),
    ) -> tuple[str, str]:
        """Answer VIP question synthesizing all 6 desks in plain Korean sentences."""
        if not self.is_configured:
            return answer_vip_question_deterministically(question, brief, items), "rule_engine"

        verified_lines = [
            f"[{it.speaker_name}/{TRUST_LABEL(it.trust_tier)}] 표면: {it.surface_summary} / 속뜻: {it.hidden_context}"
            for it in items[:6]
            if it.trust_tier is not TrustTier.TIER3_RUMOR
        ]
        rumor_lines = [
            f"[격리 첩보] {it.surface_summary}"
            for it in items[:4]
            if it.trust_tier is TrustTier.TIER3_RUMOR
        ]

        system_prompt = (
            "당신은 백악관 트레이딩 상황실의 비서실장(AI 참모)입니다. 최고 의사결정권자(VIP)의 질문에 "
            "6개 전담 부서(차트감시국, 이상매매추적국, 발언해독국, 뉴스첩보국, 방첩진위검증실, 레드팀)의 현재 보고서를 종합해 답하세요.\n"
            "작성 규칙:\n"
            "1) 마크다운 기호(**, ###, `, 글머리 기호 -)를 절대 쓰지 말고 자연스러운 한국어 평문 문장(정중한 해요체 또는 브리핑체)으로 4~6문장 이내로 답하세요.\n"
            "2) 실존 인물을 사칭해 1인칭으로 말하지 말고, 객관적인 참모 분석으로 설명하세요.\n"
            "3) 주류 전망뿐 아니라 레드팀의 판단 폐기 기준선(가격·조건)을 반드시 함께 짚어 주세요."
        )
        context_block = (
            f"관제 대상: {brief.symbol} ({brief.timeframe}), 현재가 ${brief.desk1.latest_close:,.2f}\n"
            f"경계 태세: {brief.posture_label} (상승 {brief.up_prob_pct}% / 횡보 {brief.flat_prob_pct}% / 하락 {brief.down_prob_pct}%)\n"
            f"제1본부(차트): {brief.desk1.summary_line} — {brief.desk1.trend_detail}\n"
            f"제2본부(이상매매): {brief.desk2.summary_line} ({brief.desk2.flow_bias_label})\n"
            f"제5본부(교차검증): [{brief.desk5.alignment_status}] {brief.desk5.pattern_title} — {brief.desk5.summary_verdict}\n"
            f"제6본부(레드팀): {brief.desk6.dissent_headline} / 폐기 기준: {brief.desk6.invalidation_rule}\n"
            f"확인된 발언·뉴스: {' | '.join(verified_lines) if verified_lines else '없음'}\n"
            f"격리된 3급 첩보: {' | '.join(rumor_lines) if rumor_lines else '없음'}"
        )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": f"{system_prompt}\n\n[현재 상황실 브리핑 데이터]\n{context_block}"},
        ]
        for turn in list(recent_qa)[-4:]:
            role = "assistant" if turn.get("role") == "assistant" else "user"
            messages.append({"role": role, "content": str(turn.get("content", ""))})
        messages.append({"role": "user", "content": question.strip()})

        reply = self._chat_completion(messages, json_mode=False, max_tokens=520)
        return strip_markdown_artifacts(reply), "baze_ai"

    def generate_executive_memo(
        self,
        *,
        brief: PresidentDailyBrief,
        items: Sequence[SituationIntelItem],
    ) -> tuple[str, str]:
        """Generate an on-demand Chief-of-Staff strategic synthesis memo."""
        if not self.is_configured:
            memo = answer_vip_question_deterministically("향후 3대 시나리오 핵심 대응 지침 요약", brief, items)
            return memo, "rule_engine"

        system_prompt = (
            "당신은 백악관 트레이딩 상황실 비서실장입니다. 현재 6개 부서 보고서와 3대 미래 시나리오를 바탕으로 "
            "최고 결정권자를 위한 특별 작전 메모를 3~4문장의 깔끔한 한국어 평문으로 작성하세요. "
            "마크다운 기호(**, #, -, `)는 절대 사용하지 마세요."
        )
        user_prompt = (
            f"종목: {brief.symbol} ({brief.timeframe}), 경계 태세: {brief.posture_label}\n"
            f"확률: 상승 {brief.up_prob_pct}%, 횡보 {brief.flat_prob_pct}%, 하락 {brief.down_prob_pct}%\n"
            f"교차검증: {brief.desk5.pattern_title} — {brief.desk5.detail_explanation}\n"
            f"레드팀 경고 및 폐기선: {brief.desk6.invalidation_rule}"
        )
        reply = self._chat_completion(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=False,
            max_tokens=420,
        )
        return strip_markdown_artifacts(reply), "baze_ai"


def TRUST_LABEL(tier: TrustTier) -> str:
    if tier is TrustTier.TIER1_OFFICIAL:
        return "1급 공식"
    if tier is TrustTier.TIER2_CREDIBLE:
        return "2급 유력"
    return "3급 격리"
