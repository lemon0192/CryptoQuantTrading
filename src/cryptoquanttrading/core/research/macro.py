"""Pure-Python macro intelligence domain weighting & Fact-vs-Rumor synthesis (P10-1)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.forecasts import DecisionKind, Scenario
from cryptoquanttrading.core.research.analyst import (
    ContextualThesisResponse,
    FilteredAnalysisContext,
)
from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.scenarios import ScenarioTriad
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_FACT_TRUST = Decimal("1.00")
_RUMOR_TRUST = Decimal("0.45")
_INTERP_TRUST = Decimal("0.75")


class MacroDomain(StrEnum):
    """Macro intelligence channels aligned with discretionary-quant context."""

    LIQUIDITY = "liquidity"
    DIPLOMACY = "diplomacy"
    NEWS = "news"
    MARKET = "market"


class MacroDirection(StrEnum):
    """Directional market implication of an intelligence item."""

    BULLISH = "bullish"
    BEARISH = "bearish"
    MIXED = "mixed"


@dataclass(frozen=True, slots=True)
class MacroIntelItem:
    """Single macro intelligence or rumor signal with trust weighting."""

    intel_id: str
    domain: MacroDomain
    category: LedgerClaimCategory
    direction: MacroDirection
    impact_score: Decimal
    source_name: str
    summary: str
    published_at: datetime
    source_url: str | None = None
    bar_offset: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.intel_id, str) or not self.intel_id.strip():
            raise ValidationError("intel_id must be non-empty")
        if not isinstance(self.domain, MacroDomain):
            raise ValidationError("domain must be a MacroDomain")
        if not isinstance(self.category, LedgerClaimCategory):
            raise ValidationError("category must be a LedgerClaimCategory")
        if not isinstance(self.direction, MacroDirection):
            raise ValidationError("direction must be a MacroDirection")
        if not isinstance(self.impact_score, Decimal) or not (
            Decimal("-1") <= self.impact_score <= _ONE
        ):
            raise ValidationError("impact_score must be a Decimal in [-1, 1]")
        if not isinstance(self.source_name, str) or not self.source_name.strip():
            raise ValidationError("source_name must be non-empty")
        if not isinstance(self.summary, str) or not self.summary.strip():
            raise ValidationError("summary must be non-empty")
        if self.published_at.tzinfo is None:
            raise ValidationError("published_at must be timezone-aware")

    @property
    def is_rumor(self) -> bool:
        return self.category is LedgerClaimCategory.UNCONFIRMED_RUMOR

    @property
    def trust_weight(self) -> Decimal:
        if self.category is LedgerClaimCategory.VERIFIED_FACT:
            return _FACT_TRUST
        if self.category is LedgerClaimCategory.UNCONFIRMED_RUMOR:
            return _RUMOR_TRUST
        return _INTERP_TRUST

    def as_dict(self) -> dict[str, object]:
        return {
            "intel_id": self.intel_id,
            "domain": self.domain.value,
            "category": self.category.value,
            "is_rumor": self.is_rumor,
            "direction": self.direction.value,
            "impact_score": float(self.impact_score),
            "trust_weight": float(self.trust_weight),
            "source_name": self.source_name,
            "summary": self.summary,
            "published_at": self.published_at.astimezone(UTC).isoformat(),
            "source_url": self.source_url or "",
            "bar_offset": self.bar_offset,
        }


@dataclass(frozen=True, slots=True)
class MacroDomainWeights:
    """User-adjustable domain priorities across liquidity, diplomacy, news, and market."""

    liquidity: int = 40
    diplomacy: int = 35
    news: int = 15
    market: int = 10

    def __post_init__(self) -> None:
        for name in ("liquidity", "diplomacy", "news", "market"):
            val = getattr(self, name)
            if not isinstance(val, int) or isinstance(val, bool) or val < 0 or val > 100:
                raise ValidationError(f"weight '{name}' must be an int in [0, 100]")
        if self.total <= 0:
            raise ValidationError("at least one macro domain weight must be positive")

    @property
    def total(self) -> int:
        return self.liquidity + self.diplomacy + self.news + self.market

    def normalized(self) -> dict[MacroDomain, Decimal]:
        t = Decimal(self.total)
        return {
            MacroDomain.LIQUIDITY: Decimal(self.liquidity) / t,
            MacroDomain.DIPLOMACY: Decimal(self.diplomacy) / t,
            MacroDomain.NEWS: Decimal(self.news) / t,
            MacroDomain.MARKET: Decimal(self.market) / t,
        }

    def as_dict(self) -> dict[str, int]:
        return {
            "liquidity": self.liquidity,
            "diplomacy": self.diplomacy,
            "news": self.news,
            "market": self.market,
            "total": self.total,
        }


@dataclass(frozen=True, slots=True)
class MacroVerdict:
    """Interpreted macro context contrasting verified facts vs unconfirmed rumors."""

    symbol: str
    timeframe: str
    total_score: Decimal
    target_weight_pct: int
    regime_label: str
    confidence_label: str
    narrative: str
    invalidation_rule: str
    domain_contributions: tuple[dict[str, object], ...]
    fact_summaries: tuple[str, ...]
    rumor_summaries: tuple[str, ...]
    rumor_conflict_count: int
    selected_strategy_id: str | None
    model_label: str

    def as_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "total_score": float(self.total_score),
            "target_weight_pct": self.target_weight_pct,
            "regime_label": self.regime_label,
            "confidence_label": self.confidence_label,
            "narrative": self.narrative,
            "invalidation_rule": self.invalidation_rule,
            "domain_contributions": list(self.domain_contributions),
            "fact_summaries": list(self.fact_summaries),
            "rumor_summaries": list(self.rumor_summaries),
            "rumor_conflict_count": self.rumor_conflict_count,
            "selected_strategy_id": self.selected_strategy_id or "",
            "model_label": self.model_label,
        }


def _domain_weighted_score(items: list[MacroIntelItem]) -> Decimal:
    if not items:
        return _ZERO
    weighted_sum = _ZERO
    trust_sum = _ZERO
    for item in items:
        trust = item.trust_weight
        weighted_sum += item.impact_score * trust
        trust_sum += trust
    if trust_sum <= _ZERO:
        return _ZERO
    return (weighted_sum / trust_sum).quantize(Decimal("0.0001"))


def _domain_label_ko(domain: MacroDomain) -> str:
    return {
        MacroDomain.LIQUIDITY: "통화 · 유동성",
        MacroDomain.DIPLOMACY: "외교 · 지정학",
        MacroDomain.NEWS: "뉴스 · 정책",
        MacroDomain.MARKET: "차트 · 가격 추세",
    }[domain]


def suggest_dynamic_regime_weights(
    items: list[MacroIntelItem] | tuple[MacroIntelItem, ...],
    anchor_weights: MacroDomainWeights,
) -> tuple[MacroDomainWeights, str]:
    """Tilt weights within bounded ±20pt around user's anchor based on active macro regime."""
    liq = anchor_weights.liquidity
    dip = anchor_weights.diplomacy
    news = anchor_weights.news
    mkt = anchor_weights.market

    bearish_geo = sum(
        1 for it in items if it.domain is MacroDomain.DIPLOMACY and it.impact_score < _ZERO
    )
    geo_rumors = sum(
        1 for it in items if it.domain is MacroDomain.DIPLOMACY and it.is_rumor
    )
    strong_liq = sum(
        1
        for it in items
        if it.domain is MacroDomain.LIQUIDITY
        and not it.is_rumor
        and abs(it.impact_score) >= Decimal("0.65")
    )
    news_hits = sum(1 for it in items if it.domain is MacroDomain.NEWS)

    if bearish_geo >= 1 or geo_rumors >= 1:
        tilt = min(20, 10 + 5 * (bearish_geo + geo_rumors - 1))
        dip_new = min(75, dip + tilt)
        delta = dip_new - dip
        # Absorb tilt proportionally from liquidity/news first
        take_liq = min(max(0, liq - 10), delta // 2 + delta % 2)
        take_news = min(max(0, news - 5), delta - take_liq)
        rem = delta - take_liq - take_news
        take_mkt = min(max(0, mkt - 5), rem)
        rem -= take_mkt
        take_liq += rem
        adjusted = MacroDomainWeights(
            liquidity=max(0, liq - take_liq),
            diplomacy=dip_new,
            news=max(0, news - take_news),
            market=max(0, mkt - take_mkt),
        )
        reason = (
            f"외교·지정학 충돌/첩보 {bearish_geo + geo_rumors}건 감지로 "
            f"외교 가중치를 {dip}% → {adjusted.diplomacy}%로 자동 상향했습니다."
        )
        return adjusted, reason

    if strong_liq >= 1:
        tilt = 15
        liq_new = min(75, liq + tilt)
        delta = liq_new - liq
        take_dip = min(max(0, dip - 10), delta // 2 + delta % 2)
        take_news = min(max(0, news - 5), delta - take_dip)
        rem = delta - take_dip - take_news
        take_mkt = min(max(0, mkt - 5), rem)
        adjusted = MacroDomainWeights(
            liquidity=liq_new,
            diplomacy=max(0, dip - take_dip),
            news=max(0, news - take_news),
            market=max(0, mkt - take_mkt),
        )
        reason = (
            f"공식 통화·유동성 강한 변화({strong_liq}건)로 "
            f"유동성 가중치를 {liq}% → {adjusted.liquidity}%로 자동 상향했습니다."
        )
        return adjusted, reason

    if news_hits >= 2:
        tilt = 10
        news_new = min(60, news + tilt)
        delta = news_new - news
        take_liq = min(max(0, liq - 15), delta)
        adjusted = MacroDomainWeights(
            liquidity=max(0, liq - take_liq),
            diplomacy=dip,
            news=news_new,
            market=max(0, mkt - (delta - take_liq)),
        )
        reason = f"뉴스·정책 재료 증가({news_hits}건)에 맞춰 뉴스 가중치를 {adjusted.news}%로 조정했습니다."
        return adjusted, reason

    return anchor_weights, "특이 국면 전환 신호가 없어 사용자 기본 기준선을 그대로 유지합니다."


def synthesize_macro_verdict(
    items: list[MacroIntelItem] | tuple[MacroIntelItem, ...],
    weights: MacroDomainWeights,
    *,
    symbol: str = "BTCUSDT",
    timeframe: str = "1h",
    market_trend_score: Decimal = Decimal("0.35"),
    model_label: str = "macro-weighted-v1",
) -> MacroVerdict:
    """Compute transparent Fact-vs-Rumor weighted regime and target position sizing."""
    norm = weights.normalized()
    by_domain: dict[MacroDomain, list[MacroIntelItem]] = {d: [] for d in MacroDomain}
    for item in items:
        by_domain[item.domain].append(item)

    raw_scores: dict[MacroDomain, Decimal] = {
        MacroDomain.LIQUIDITY: _domain_weighted_score(by_domain[MacroDomain.LIQUIDITY]),
        MacroDomain.DIPLOMACY: _domain_weighted_score(by_domain[MacroDomain.DIPLOMACY]),
        MacroDomain.NEWS: _domain_weighted_score(by_domain[MacroDomain.NEWS]),
        MacroDomain.MARKET: (
            _domain_weighted_score(by_domain[MacroDomain.MARKET])
            if by_domain[MacroDomain.MARKET]
            else max(Decimal("-1"), min(_ONE, market_trend_score))
        ),
    }

    contributions: list[dict[str, object]] = []
    total_score = _ZERO
    weight_pct_map = {
        MacroDomain.LIQUIDITY: weights.liquidity,
        MacroDomain.DIPLOMACY: weights.diplomacy,
        MacroDomain.NEWS: weights.news,
        MacroDomain.MARKET: weights.market,
    }
    for dom in (MacroDomain.LIQUIDITY, MacroDomain.DIPLOMACY, MacroDomain.NEWS, MacroDomain.MARKET):
        contrib = (norm[dom] * raw_scores[dom]).quantize(Decimal("0.0001"))
        total_score += contrib
        contributions.append(
            {
                "domain": dom.value,
                "label": _domain_label_ko(dom),
                "weight_pct": weight_pct_map[dom],
                "raw_score_pct": round(float(raw_scores[dom] * Decimal("100")), 1),
                "contribution_pt": round(float(contrib * Decimal("100")), 1),
            }
        )

    facts = [it for it in items if not it.is_rumor]
    rumors = [it for it in items if it.is_rumor]
    bearish_rumors = [it for it in rumors if it.impact_score < _ZERO]

    raw_target = int(((total_score + Decimal("0.35")) * Decimal("75")).to_integral_value())
    target_weight = max(0, min(85, raw_target))
    # Risk cap when unconfirmed bearish diplomatic/macro rumors conflict with trend
    if len(bearish_rumors) >= 2:
        target_weight = min(target_weight, 25)
    elif len(bearish_rumors) == 1 and target_weight > 55:
        target_weight = 55

    if total_score >= Decimal("0.22") and len(bearish_rumors) == 0:
        regime = "적극 위험선호 · 유동성 우위"
        conf = "높음"
        strategy_id: str | None = "donchian_breakout"
    elif total_score <= Decimal("-0.08"):
        regime = "위험회피 · 현금 방어"
        conf = "경계"
        strategy_id = None
        target_weight = min(target_weight, 10)
    else:
        regime = "조심스러운 분할 진입 (혼조)"
        conf = "중립 · 경계" if bearish_rumors else "중립"
        strategy_id = "sma_cross" if target_weight > 0 else None

    liq_pts = round(float(raw_scores[MacroDomain.LIQUIDITY] * Decimal("100")))
    geo_pts = round(float(raw_scores[MacroDomain.DIPLOMACY] * Decimal("100")))
    narrative = (
        f"{symbol} 기준 통화·유동성 점수({liq_pts:+d}점)와 외교·지정학 점수({geo_pts:+d}점)가 교차하고 있습니다. "
        f"확정 정보 {len(facts)}건과 미확인 첩보 {len(rumors)}건(악재 첩보 {len(bearish_rumors)}건)을 신뢰도 가중치로 대조한 결과 "
        f"'{regime}' 구간으로 판독되며 목표 비중 {target_weight}%를 제안합니다."
    )
    invalidation = (
        "미확인 외교·지정학 첩보가 공식 성명으로 확정되거나, 중앙은행 순유동성이 감소 추세로 전환되면 즉시 비중 0%(현금 대피)"
    )

    return MacroVerdict(
        symbol=symbol,
        timeframe=timeframe,
        total_score=total_score.quantize(Decimal("0.0001")),
        target_weight_pct=target_weight,
        regime_label=regime,
        confidence_label=conf,
        narrative=narrative,
        invalidation_rule=invalidation,
        domain_contributions=tuple(contributions),
        fact_summaries=tuple(f"[{it.source_name}] {it.summary}" for it in facts[:4]),
        rumor_summaries=tuple(f"[{it.source_name}] {it.summary}" for it in rumors[:4]),
        rumor_conflict_count=len(bearish_rumors),
        selected_strategy_id=strategy_id,
        model_label=model_label,
    )


class MacroWeightedFallbackAnalyst:
    """Offline macro-weighted AIContextAnalyst compatible with Phase 6-7 safety gates."""

    def __init__(self, *, model_version: str = "macro-weighted-v1") -> None:
        self._model_version = model_version

    def synthesize(self, context: FilteredAnalysisContext) -> ContextualThesisResponse:
        snap = context.quantitative_snapshot
        trend_raw = snap.get("trend_score", _ZERO)
        trend_score = (
            Decimal(str(trend_raw)) if isinstance(trend_raw, (Decimal, int, float, str)) else _ZERO
        )
        now = context.as_of
        synthetic_items: list[MacroIntelItem] = []
        for idx, rec in enumerate(context.admissible_evidence):
            summary_lower = rec.summary.lower()
            domain = MacroDomain.NEWS
            if any(k in summary_lower for k in ("m2", "fed", "유동성", "금리", "rrp", "liquidity")):
                domain = MacroDomain.LIQUIDITY
            elif any(k in summary_lower for k in ("외교", "관세", "전쟁", "제재", "tariff", "diplom")):
                domain = MacroDomain.DIPLOMACY
            is_counter = rec.category is LedgerClaimCategory.COUNTER_EVIDENCE
            synthetic_items.append(
                MacroIntelItem(
                    intel_id=rec.evidence_id or f"ev-{idx}",
                    domain=domain,
                    category=rec.category,
                    direction=MacroDirection.BEARISH if is_counter else MacroDirection.BULLISH,
                    impact_score=Decimal("-0.55") if is_counter else Decimal("0.55"),
                    source_name=rec.source_name,
                    summary=rec.summary,
                    published_at=rec.published_at or now,
                    source_url=rec.source_url,
                )
            )

        verdict = synthesize_macro_verdict(
            synthetic_items,
            MacroDomainWeights(),
            symbol=context.market.symbol,
            timeframe=context.timeframe.value,
            market_trend_score=max(Decimal("-1"), min(_ONE, trend_score)),
            model_label=self._model_version,
        )
        score = verdict.total_score
        if score > Decimal("0.15"):
            p_up, p_down, p_side = Decimal("0.55"), Decimal("0.20"), Decimal("0.25")
        elif score < Decimal("-0.10"):
            p_up, p_down, p_side = Decimal("0.20"), Decimal("0.55"), Decimal("0.25")
        else:
            p_up, p_down, p_side = Decimal("0.35"), Decimal("0.30"), Decimal("0.35")

        weight_dec = (Decimal(verdict.target_weight_pct) / Decimal("100")).quantize(
            Decimal("0.01")
        )
        capped_weight = min(weight_dec, context.max_target_weight)
        allow_risk_on = snap.get("allow_risk_on", True) is not False
        drawdown_halted = snap.get("drawdown_halted", False) is True
        if not allow_risk_on or drawdown_halted or capped_weight <= _ZERO:
            decision_kind = DecisionKind.WAIT
            strategy_id = None
            capped_weight = _ZERO
        else:
            decision_kind = DecisionKind.SELECT_STRATEGY
            strategy_id = (
                verdict.selected_strategy_id
                if verdict.selected_strategy_id in context.allowed_strategy_ids
                else context.allowed_strategy_ids[0]
            )

        triad = ScenarioTriad(
            bull=Scenario(
                name="bull",
                trigger_condition="유동성 유입 지속 및 외교 첩보 리스크 해소",
                invalidation=verdict.invalidation_rule,
                implied_bias="bullish",
            ),
            bear=Scenario(
                name="bear",
                trigger_condition="지정학·관세 첩보가 공식 조치로 격상되거나 유동성 축소",
                invalidation="외교 협상 타결 공식 발표",
                implied_bias="bearish",
            ),
            sideways=Scenario(
                name="sideways",
                trigger_condition="유동성 호재와 지정학 경계심이 상쇄되는 박스권",
                invalidation="상·하단 주요 레짐 분기 이탈",
                implied_bias="neutral",
            ),
        )
        cited = tuple(rec.evidence_id for rec in context.admissible_evidence)
        return ContextualThesisResponse(
            summary=verdict.narrative,
            probabilities={"up": p_up, "down": p_down, "sideways": p_side},
            triad=triad,
            cited_evidence_ids=cited,
            invalidation=verdict.invalidation_rule,
            decision_kind=decision_kind,
            selected_strategy_id=strategy_id,
            target_weight=capped_weight,
            entry_trigger=verdict.regime_label,
            rationale=verdict.narrative,
            model_version=self._model_version,
            prompt_version="macro-weighted-v1",
            claimed_metrics={
                "macro_score": verdict.total_score,
                "target_weight_pct": verdict.target_weight_pct,
            },
        )
