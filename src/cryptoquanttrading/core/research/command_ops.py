"""Phase 16 Killer Features (v2.0.0) pure domain logic:
1. 24-hour periodic reports & offline catch-up ("부재중 보고")
2. What-if War Game simulator (strictly isolated from live brief)
3. 2-round Staff Debate transcript (Bull vs. Red Team -> Chief of Staff verdict)
4. Manual Holdings Exposure monitor (local-only, zero order path)
5. Semantic news clustering (representative item selection to reduce AI calls)

Pure `core/` module: zero network, DB, or UI imports.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from cryptoquanttrading.core.research.disclosures import (
    CrossCheckFinding,
    DisclosureRecord,
)
from cryptoquanttrading.core.research.situation_room import (
    PresidentDailyBrief,
    SituationIntelItem,
    format_asset_price,
)

_KST = ZoneInfo("Asia/Seoul")
_ET = ZoneInfo("America/New_York")

AI_TIER_POLICY: tuple[dict[str, str], ...] = (
    {"tier": "rule", "label": "1단계 · 상시 규칙 엔진", "cost": "무료", "scope": "차트·수급·교차검증·장애/한도 폴백"},
    {"tier": "fast", "label": "2단계 · 경량 모델", "cost": "저비용", "scope": "첩보 분류·번역·유사 뉴스 묶기"},
    {"tier": "reasoning", "label": "3단계 · 고성능 추론", "cost": "중비용", "scope": "심층 속뜻 해독·정기 종합 보고"},
    {"tier": "on_demand", "label": "4단계 · 요청형 참모", "cost": "버튼 실행 전용", "scope": "찬반 토론·전쟁 게임·VIP 직통 문답"},
)


# ---------------------------------------------------------------------------
# 1. 24-Hour Periodic Reports & Missed Catch-Up
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PeriodicSlot:
    slot_key: str
    slot_label: str
    scheduled_utc: datetime


@dataclass(frozen=True, slots=True)
class PeriodicReportRecord:
    report_id: str
    slot_key: str
    slot_label: str
    scheduled_for_utc: datetime
    generated_at_utc: datetime
    is_missed_catchup: bool
    symbol: str
    posture_level: int
    headline: str
    summary: str

    def as_dict(self) -> dict[str, object]:
        return {
            "report_id": self.report_id,
            "slot_key": self.slot_key,
            "slot_label": self.slot_label,
            "scheduled_for_utc": self.scheduled_for_utc.astimezone(UTC).isoformat(),
            "generated_at_utc": self.generated_at_utc.astimezone(UTC).isoformat(),
            "is_missed_catchup": self.is_missed_catchup,
            "symbol": self.symbol,
            "posture_level": self.posture_level,
            "headline": self.headline,
            "summary": self.summary,
        }


def due_periodic_slots(
    *,
    since_utc: datetime,
    now_utc: datetime,
    existing_keys: set[tuple[str, str]] = frozenset(),
) -> list[PeriodicSlot]:
    """Enumerate scheduled 24h report slots between `since_utc` and `now_utc`."""
    start = since_utc.astimezone(UTC) if since_utc.tzinfo else since_utc.replace(tzinfo=UTC)
    end = now_utc.astimezone(UTC) if now_utc.tzinfo else now_utc.replace(tzinfo=UTC)
    if end <= start:
        return []

    # Scan day range covering both KST and ET dates
    day_cursor = (start - timedelta(days=1)).date()
    end_day = (end + timedelta(days=1)).date()
    slots: list[PeriodicSlot] = []

    while day_cursor <= end_day:
        if day_cursor.weekday() < 5:
            kr_dt = datetime.combine(day_cursor, time(8, 30), tzinfo=_KST).astimezone(UTC)
            us_pre_dt = datetime.combine(day_cursor, time(8, 30), tzinfo=_ET).astimezone(UTC)
            us_post_dt = datetime.combine(day_cursor, time(16, 15), tzinfo=_ET).astimezone(UTC)
            candidates = (
                ("kr_preopen", "한국장 개장 전 정기 보고", kr_dt),
                ("us_preopen", "미국장 개장 전 정기 보고", us_pre_dt),
                ("us_postclose", "미국장 마감 후 정기 보고", us_post_dt),
            )
        else:
            wk_dt = datetime.combine(day_cursor, time(10, 0), tzinfo=_KST).astimezone(UTC)
            candidates = (("weekend_crypto", "주말 코인 단독 감시 보고", wk_dt),)

        for key, label, sched_utc in candidates:
            if start < sched_utc <= end:
                dedup = (key, sched_utc.strftime("%Y-%m-%dT%H:%M"))
                if dedup not in existing_keys:
                    slots.append(PeriodicSlot(slot_key=key, slot_label=label, scheduled_utc=sched_utc))
        day_cursor += timedelta(days=1)

    slots.sort(key=lambda s: s.scheduled_utc)
    return slots


def build_periodic_report(
    slot: PeriodicSlot,
    brief: PresidentDailyBrief,
    *,
    generated_at_utc: datetime,
    is_missed_catchup: bool,
) -> PeriodicReportRecord:
    """Compile a periodic briefing entry from the current 6-Desk brief."""
    gen = generated_at_utc.astimezone(UTC) if generated_at_utc.tzinfo else generated_at_utc.replace(tzinfo=UTC)
    prefix = "[부재중 보고] " if is_missed_catchup else ""
    slot_time_kst = slot.scheduled_utc.astimezone(_KST).strftime("%m/%d %H:%M KST")
    headline = f"{prefix}{slot.slot_label} ({slot_time_kst}) — {brief.posture_label}"
    summary = (
        f"[{slot.slot_label}] {brief.symbol} · {brief.vip_line_crosscheck} / "
        f"지침: {brief.vip_line_directive}"
    )
    rid = f"per-{slot.slot_key}-{slot.scheduled_utc.strftime('%Y%m%d%H%M')}"
    return PeriodicReportRecord(
        report_id=rid,
        slot_key=slot.slot_key,
        slot_label=slot.slot_label,
        scheduled_for_utc=slot.scheduled_utc,
        generated_at_utc=gen,
        is_missed_catchup=is_missed_catchup,
        symbol=brief.symbol,
        posture_level=brief.posture_level,
        headline=headline,
        summary=summary,
    )


# ---------------------------------------------------------------------------
# 2. What-If War Game Simulator (strictly separated from live brief)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WarGameResult:
    scenario_prompt: str
    is_simulation: bool
    isolation_notice: str
    baseline_posture_level: int
    simulated_posture_level: int
    simulated_posture_label: str
    simulated_up_pct: int
    simulated_flat_pct: int
    simulated_down_pct: int
    desk_impacts: tuple[str, ...]
    recommended_contingency: str

    def as_dict(self) -> dict[str, object]:
        return {
            "scenario_prompt": self.scenario_prompt,
            "is_simulation": self.is_simulation,
            "isolation_notice": self.isolation_notice,
            "baseline_posture_level": self.baseline_posture_level,
            "simulated_posture_level": self.simulated_posture_level,
            "simulated_posture_label": self.simulated_posture_label,
            "simulated_up_pct": self.simulated_up_pct,
            "simulated_flat_pct": self.simulated_flat_pct,
            "simulated_down_pct": self.simulated_down_pct,
            "desk_impacts": list(self.desk_impacts),
            "recommended_contingency": self.recommended_contingency,
        }


def _posture_label_for(level: int) -> str:
    return {
        1: "1단계 · 전면 방어 (가정 스트레스)",
        2: "2단계 · 경계 강화 (가정 스트레스)",
        3: "3단계 · 주시 관망 (가정 스트레스)",
        4: "4단계 · 우호적 흐름 (가정 우호)",
        5: "5단계 · 강세 순항 (가정 우호)",
    }.get(level, "3단계 · 주시 관망")


def simulate_war_game(
    scenario_prompt: str,
    brief: PresidentDailyBrief,
) -> WarGameResult:
    """Run an isolated What-If stress simulation without altering live brief/ledger."""
    prompt = scenario_prompt.strip() or "FOMC가 기준금리를 0.5%p 인상하면?"
    low = prompt.lower()

    up_base = next((s.probability_pct for s in brief.scenarios if s.stance == "bullish"), 33)
    down_base = next((s.probability_pct for s in brief.scenarios if s.stance == "bearish"), 33)

    shock = 0
    impacts: list[str] = []
    if any(k in low for k in ("인상", "긴축", "0.5%p", "hike", "금리 급등")):
        shock -= 24
        impacts.append("제3본부(정책): 매파적 긴축 충격으로 유동성 할인 반영")
        impacts.append("제2본부(자금): 위험자산 자금 이탈 및 달러 강세 가정")
    elif any(k in low for k in ("환율", "1450", "1,450", "외국인 순매도")):
        shock -= 20
        impacts.append("제2본부(한국 수급): 원/달러 급등에 따른 외국인 현물 매도 압력 확대")
        impacts.append("제5본부(검증): ⑪ 금리·환율 역풍 경보 발동")
    elif any(k in low for k in ("유상증자", "희석", "cb", "전환사채")):
        shock -= 22
        impacts.append("제4·5본부(공시): ⑫ 희석 공시 충격(1급 악재) 적용")
        impacts.append("제1본부(차트): 시가 갭 하락 및 지지선 테스트 가정")
    elif any(k in low for k in ("급락", "-10%", "폭락", "crash", "전쟁")):
        shock -= 30
        impacts.append("제1본부(차트): 핵심 지지선 이탈 및 변동성 통로 하단 돌파")
        impacts.append("제6본부(레드팀): 판단 폐기 기준선 즉시 발동 시나리오")
    elif any(k in low for k in ("인하", "완화", "cut", "etf 승인", "서프라이즈")):
        shock += 20
        impacts.append("제3본부(정책): 완화적 유동성 공급 기대로 위험선호 회복")
        impacts.append("제2본부(자금): 돌파 거래량 동반 추세 추종 유입 가정")
    else:
        shock -= 12
        impacts.append("제6본부(레드팀): 돌발 이벤트 발생 시 변동성 확장 스트레스 적용")

    sim_up = max(10, min(75, up_base + shock))
    sim_down = max(10, min(75, down_base - shock))
    sim_flat = 100 - sim_up - sim_down
    if sim_flat < 12:
        diff = 12 - sim_flat
        if sim_up >= sim_down:
            sim_up -= diff
        else:
            sim_down -= diff
        sim_flat = 12

    net_bias = sim_up - sim_down
    if net_bias <= -25:
        sim_level = 1
        contingency = "전면 방어 전환: 레드팀 폐기선 이탈 여부를 최우선 감시하고 신규 위험 노출을 중단하십시오."
    elif net_bias <= -8:
        sim_level = 2
        contingency = "경계 강화: 비중 축소 및 환율·거래량 이탈 진정 확인 후 대응하십시오."
    elif net_bias < 10:
        sim_level = 3
        contingency = "관망 유지: 변동성 수렴 후 방향성 확정 시에만 분할 대응하십시오."
    elif net_bias < 25:
        sim_level = 4
        contingency = "우호적 시나리오 대비: 핵심 지지선 방어 시에만 단계적 접근이 유효합니다."
    else:
        sim_level = 5
        contingency = "추세 확산 대비: 단기 과열(RSI 70+) 시 분할 점검 기준을 병행하십시오."

    return WarGameResult(
        scenario_prompt=prompt,
        is_simulation=True,
        isolation_notice="가정 시뮬레이션 결과 — 실제 일일 브리핑 및 감찰관실 원장과 완전히 분리되어 있습니다.",
        baseline_posture_level=brief.posture_level,
        simulated_posture_level=sim_level,
        simulated_posture_label=_posture_label_for(sim_level),
        simulated_up_pct=sim_up,
        simulated_flat_pct=sim_flat,
        simulated_down_pct=sim_down,
        desk_impacts=tuple(impacts),
        recommended_contingency=contingency,
    )


# ---------------------------------------------------------------------------
# 3. 2-Round Staff Debate Transcript
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DebateTurn:
    round_no: int
    speaker: str
    stance: str  # bull | redteam | chief
    argument: str

    def as_dict(self) -> dict[str, object]:
        return {
            "round_no": self.round_no,
            "speaker": self.speaker,
            "stance": self.stance,
            "argument": self.argument,
        }


@dataclass(frozen=True, slots=True)
class StaffDebateTranscript:
    symbol: str
    generated_at_utc: datetime
    mode: str  # ai | rule
    turns: tuple[DebateTurn, ...]
    winner_stance: str  # bull | redteam | balanced
    verdict_headline: str
    action_guideline: str

    def as_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "generated_at_utc": self.generated_at_utc.astimezone(UTC).isoformat(),
            "mode": self.mode,
            "turns": [t.as_dict() for t in self.turns],
            "winner_stance": self.winner_stance,
            "verdict_headline": self.verdict_headline,
            "action_guideline": self.action_guideline,
        }


def build_deterministic_staff_debate(
    brief: PresidentDailyBrief,
    *,
    now_utc: datetime | None = None,
) -> StaffDebateTranscript:
    """Construct a structured 2-round Bull vs. Red Team debate + Chief verdict."""
    ref = now_utc.astimezone(UTC) if now_utc and now_utc.tzinfo else (now_utc or datetime.now(tz=UTC))
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)

    d1, d2, d5, d6 = brief.desk1, brief.desk2, brief.desk5, brief.desk6
    close_s = format_asset_price(d1.latest_close, brief.symbol)
    sup_s = format_asset_price(d1.support_price, brief.symbol)
    inv_s = format_asset_price(d6.invalidation_price, brief.symbol)
    turns = (
        DebateTurn(
            round_no=1,
            speaker="강세 참모 (제1·3본부)",
            stance="bull",
            argument=(
                f"{brief.symbol} 현재가 {close_s} 기준 차트는 '{d1.trend_label}'이고 "
                f"제5본부 검증 점수(공식 {d5.official_score:+.0f})가 추세 지속 가능성을 지지합니다."
            ),
        ),
        DebateTurn(
            round_no=1,
            speaker="레드팀 (제6본부)",
            stance="redteam",
            argument=(
                f"{d6.dissent_headline}. {d6.blind_spots[0] if d6.blind_spots else d6.dissent_detail}"
            ),
        ),
        DebateTurn(
            round_no=2,
            speaker="강세 참모 (재반박)",
            stance="bull",
            argument=(
                f"거래량 배수 {d2.latest_volume_multiple:.2f}배({d2.flow_bias_label})와 핵심 지지선 "
                f"{sup_s} 방어가 유지되는 한 상방 시나리오 유효성은 남아 있습니다."
            ),
        ),
        DebateTurn(
            round_no=2,
            speaker="레드팀 (최종 반박)",
            stance="redteam",
            argument=(
                f"단, 판단 폐기 기준선 {inv_s} 이탈 시 즉시 가정이 붕괴되므로 "
                f"과신 금지가 필수입니다. {d6.sample_sufficiency_warning}".strip()
            ),
        ),
    )
    if brief.posture_level >= 4:
        winner = "bull"
        verdict = f"비서실장 판결: 우호 흐름 조건부 채택 ({brief.posture_label})"
    elif brief.posture_level <= 2:
        winner = "redteam"
        verdict = f"비서실장 판결: 레드팀 경계 의견 채택 ({brief.posture_label})"
    else:
        winner = "balanced"
        verdict = f"비서실장 판결: 양측 근거 팽팽 — 조건부 관망 ({brief.posture_label})"

    return StaffDebateTranscript(
        symbol=brief.symbol,
        generated_at_utc=ref,
        mode="rule",
        turns=turns,
        winner_stance=winner,
        verdict_headline=verdict,
        action_guideline=brief.vip_line_directive,
    )


# ---------------------------------------------------------------------------
# 4. Manual Holdings Exposure Monitor (Local-only, Zero Order Paths)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HoldingPosition:
    holding_id: str
    symbol: str
    display_name: str
    weight_pct: Decimal
    avg_price: Decimal | None = None
    memo: str = ""
    updated_at_utc: datetime | None = None


@dataclass(frozen=True, slots=True)
class HoldingExposureAlert:
    holding_id: str
    symbol: str
    display_name: str
    weight_pct: Decimal
    risk_level: str  # 안정 | 점검 | 주의 | 경계
    impact_summary: str
    action_hint: str

    def as_dict(self) -> dict[str, object]:
        return {
            "holding_id": self.holding_id,
            "symbol": self.symbol,
            "display_name": self.display_name,
            "weight_pct": float(round(self.weight_pct, 1)),
            "risk_level": self.risk_level,
            "impact_summary": self.impact_summary,
            "action_hint": self.action_hint,
        }


def evaluate_holdings_exposure(
    holdings: Sequence[HoldingPosition],
    *,
    brief: PresidentDailyBrief,
    disclosures: Sequence[DisclosureRecord] = (),
    cross_checks_7_12: Sequence[CrossCheckFinding] = (),
    rate_dollar_headwind: bool = False,
) -> list[HoldingExposureAlert]:
    """Assess how the current briefing affects manually entered local holdings."""
    triggered_cc = [c for c in cross_checks_7_12 if c.triggered]
    out: list[HoldingExposureAlert] = []
    for h in holdings:
        sym = h.symbol.upper()
        sym_dilutions = [d for d in disclosures if d.symbol.upper() == sym and d.is_dilution]
        reasons: list[str] = []
        risk = "안정"

        if sym_dilutions:
            risk = "경계"
            reasons.append(f"희석 공시({sym_dilutions[0].form_type}) 직격")
        if sym == brief.symbol.upper() and brief.posture_level <= 2:
            risk = "경계" if h.weight_pct >= Decimal("25") else "주의"
            reasons.append(f"상황실 경계 태세 {brief.posture_level}단계")
        if rate_dollar_headwind and h.weight_pct >= Decimal("20"):
            if risk == "안정":
                risk = "점검"
            reasons.append("금리·달러 역풍 구간 내 고비중 노출")
        if triggered_cc and sym == brief.symbol.upper():
            if risk in {"안정", "점검"}:
                risk = "주의"
            reasons.append(f"교차검증 {', '.join(c.code + c.title for c in triggered_cc[:2])}")

        if not reasons:
            reasons.append(f"비중 {h.weight_pct:.1f}% 기준 현재 특이 악재 신호 없음")

        hint = (
            "로컬 관제 전용: 비중 과다 및 악재 경보 여부를 점검하고 폐기 기준선을 확인하세요."
            if risk in {"경계", "주의"}
            else "현재 태세 유지 가능 (정기 브리핑 변동 시 재점검)"
        )
        out.append(
            HoldingExposureAlert(
                holding_id=h.holding_id,
                symbol=sym,
                display_name=h.display_name or sym,
                weight_pct=h.weight_pct,
                risk_level=risk,
                impact_summary=" · ".join(reasons),
                action_hint=hint,
            )
        )
    return out


# ---------------------------------------------------------------------------
# 5. Semantic News Clustering (Representative Selection for AI Budget Savings)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NewsCluster:
    cluster_id: str
    representative_id: str
    representative_title: str
    domain: str
    direction: str
    item_ids: tuple[str, ...]
    duplicate_count: int

    def as_dict(self) -> dict[str, object]:
        return {
            "cluster_id": self.cluster_id,
            "representative_id": self.representative_id,
            "representative_title": self.representative_title,
            "domain": self.domain,
            "direction": self.direction,
            "item_ids": list(self.item_ids),
            "duplicate_count": self.duplicate_count,
        }


def _tokens(text: str) -> set[str]:
    clean = re.sub(r"[^0-9a-zA-Z가-힣\s]", " ", text.lower())
    return {tok for tok in clean.split() if len(tok) >= 2}


def cluster_intel_items(items: Sequence[SituationIntelItem]) -> tuple[NewsCluster, ...]:
    """Group semantically overlapping intel items and keep 1 representative per cluster."""
    clusters: list[tuple[SituationIntelItem, set[str], list[SituationIntelItem]]] = []
    # Sort so highest trust tier & impact score becomes representative first
    tier_rank = {"tier1_official": 3, "tier2_credible": 2, "tier3_rumor": 1}
    ordered = sorted(
        items,
        key=lambda it: (tier_rank.get(it.trust_tier.value, 0), it.impact_score),
        reverse=True,
    )

    for it in ordered:
        toks = _tokens(it.surface_summary)
        matched = False
        for rep, rep_toks, members in clusters:
            if rep.domain is it.domain and rep.direction is it.direction and toks and rep_toks:
                jaccard = len(toks & rep_toks) / max(1, len(toks | rep_toks))
                if jaccard >= 0.40:
                    members.append(it)
                    matched = True
                    break
        if not matched:
            clusters.append((it, toks, [it]))

    return tuple(
        NewsCluster(
            cluster_id=f"clu-{idx + 1}",
            representative_id=rep.intel_id,
            representative_title=rep.surface_summary,
            domain=rep.domain.value,
            direction=rep.direction.value,
            item_ids=tuple(m.intel_id for m in members),
            duplicate_count=max(0, len(members) - 1),
        )
        for idx, (rep, _toks, members) in enumerate(clusters)
    )
