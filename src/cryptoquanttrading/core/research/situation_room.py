"""White House Situation Room (PDB) 6-Desk Intelligence & Cross-Refinement Engine.

Pure domain module (`core/`): zero network, database, file I/O, or web imports.
Orchestrates:
  - Desk 1: Technical & Chart Signals Desk (기술·차트 감시국)
  - Desk 2: Market Anomaly & Flow Desk (이상 매매·자금 추적국)
  - Desk 3: VIP Official Remarks & Policy Context Desk (고위 공직자·정책 해독국)
  - Desk 4: Global News & Field Intel Desk (글로벌 뉴스·첩보 수집국)
  - Desk 5: Counter-Rumor & Cross-Verification Gate (방첩·진위 검증실)
  - Desk 6: Red Team / Devil's Advocate Desk (반대 심문 레드팀)
  - Chief of Staff: President's Daily Brief & 3-Scenario War Room (비서실장 종합 결재 보고)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.indicators.technical import (
    GapPolicy,
    donchian_series,
    rsi_series,
    sma_series,
)
from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")


class TrustTier(StrEnum):
    TIER1_OFFICIAL = "tier1_official"
    TIER2_CREDIBLE = "tier2_credible"
    TIER3_RUMOR = "tier3_rumor"


class IntelType(StrEnum):
    OFFICIAL_REMARK = "official_remark"
    MARKET_NEWS = "market_news"
    FIELD_INTEL = "field_intel"


class IntelDomain(StrEnum):
    LIQUIDITY = "liquidity"
    DIPLOMACY = "diplomacy"
    POLICY = "policy"
    MARKET = "market"


class ImpactDirection(StrEnum):
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"


TRUST_TIER_LABELS: dict[TrustTier, str] = {
    TrustTier.TIER1_OFFICIAL: "1급 공식 확인",
    TrustTier.TIER2_CREDIBLE: "2급 유력 보도",
    TrustTier.TIER3_RUMOR: "3급 미확인 첩보",
}

INTEL_TYPE_LABELS: dict[IntelType, str] = {
    IntelType.OFFICIAL_REMARK: "고위 공직자 발언",
    IntelType.MARKET_NEWS: "거시·시장 뉴스",
    IntelType.FIELD_INTEL: "현장 입수 첩보",
}

DOMAIN_LABELS: dict[IntelDomain, str] = {
    IntelDomain.LIQUIDITY: "금리 · 유동성",
    IntelDomain.DIPLOMACY: "외교 · 지정학",
    IntelDomain.POLICY: "통상 · 규제 정책",
    IntelDomain.MARKET: "기관 수급 · 시장",
}

IMPACT_LABELS: dict[ImpactDirection, str] = {
    ImpactDirection.BULLISH: "완화 · 상승 호재",
    ImpactDirection.NEUTRAL: "원론적 중립 · 관망",
    ImpactDirection.BEARISH: "긴축 · 하락 경계",
}


@dataclass(frozen=True, slots=True)
class SituationIntelItem:
    """Normalized briefing item produced by Desk 3 (Officials) or Desk 4 (News/Intel)."""

    intel_id: str
    item_type: IntelType
    domain: IntelDomain
    trust_tier: TrustTier
    direction: ImpactDirection
    impact_score: int  # 0..100
    speaker_name: str
    speaker_role: str
    source_name: str
    published_at: str
    surface_summary: str
    hidden_context: str
    is_example: bool = False

    def as_dict(self, cross_check_note: str = "") -> dict[str, object]:
        return {
            "intel_id": self.intel_id,
            "item_type": self.item_type.value,
            "item_type_label": INTEL_TYPE_LABELS[self.item_type],
            "domain": self.domain.value,
            "domain_label": DOMAIN_LABELS[self.domain],
            "trust_tier": self.trust_tier.value,
            "trust_tier_label": TRUST_TIER_LABELS[self.trust_tier],
            "direction": self.direction.value,
            "direction_label": IMPACT_LABELS[self.direction],
            "impact_score": self.impact_score,
            "speaker_name": self.speaker_name,
            "speaker_role": self.speaker_role,
            "source_name": self.source_name,
            "published_at": self.published_at,
            "surface_summary": self.surface_summary,
            "hidden_context": self.hidden_context,
            "is_example": self.is_example,
            "is_rumor": self.trust_tier is TrustTier.TIER3_RUMOR,
            "cross_check_note": cross_check_note,
        }


@dataclass(frozen=True, slots=True)
class IndicatorSeriesPoint:
    timestamp_ms: int
    value: float

    def as_dict(self) -> dict[str, float | int]:
        return {"timestamp_ms": self.timestamp_ms, "value": self.value}


@dataclass(frozen=True, slots=True)
class Desk1TechnicalReport:
    """Desk 1 (기술·차트 감시국): pure indicator telemetry & Korean plain-language reading."""

    latest_close: Decimal
    price_change_pct: Decimal
    sma_fast_period: int
    sma_slow_period: int
    sma_fast: Decimal | None
    sma_slow: Decimal | None
    rsi_14: Decimal | None
    channel_upper: Decimal | None
    channel_middle: Decimal | None
    channel_lower: Decimal | None
    channel_position_pct: Decimal | None
    support_price: Decimal
    resistance_price: Decimal
    trend_label: str
    trend_detail: str
    rsi_label: str
    rsi_detail: str
    channel_label: str
    channel_detail: str
    summary_line: str
    technical_score: Decimal  # -100 .. +100
    sma_fast_points: tuple[IndicatorSeriesPoint, ...]
    sma_slow_points: tuple[IndicatorSeriesPoint, ...]
    channel_upper_points: tuple[IndicatorSeriesPoint, ...]
    channel_lower_points: tuple[IndicatorSeriesPoint, ...]
    rsi_points: tuple[IndicatorSeriesPoint, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "latest_close": float(self.latest_close),
            "price_change_pct": float(round(self.price_change_pct, 2)),
            "sma_fast_period": self.sma_fast_period,
            "sma_slow_period": self.sma_slow_period,
            "sma_fast": float(round(self.sma_fast, 2)) if self.sma_fast is not None else None,
            "sma_slow": float(round(self.sma_slow, 2)) if self.sma_slow is not None else None,
            "rsi_14": float(round(self.rsi_14, 1)) if self.rsi_14 is not None else None,
            "channel_upper": (
                float(round(self.channel_upper, 2)) if self.channel_upper is not None else None
            ),
            "channel_middle": (
                float(round(self.channel_middle, 2)) if self.channel_middle is not None else None
            ),
            "channel_lower": (
                float(round(self.channel_lower, 2)) if self.channel_lower is not None else None
            ),
            "channel_position_pct": (
                float(round(self.channel_position_pct, 1))
                if self.channel_position_pct is not None
                else None
            ),
            "support_price": float(round(self.support_price, 2)),
            "resistance_price": float(round(self.resistance_price, 2)),
            "trend_label": self.trend_label,
            "trend_detail": self.trend_detail,
            "rsi_label": self.rsi_label,
            "rsi_detail": self.rsi_detail,
            "channel_label": self.channel_label,
            "channel_detail": self.channel_detail,
            "summary_line": self.summary_line,
            "technical_score": float(round(self.technical_score, 1)),
            "sma_fast_points": [p.as_dict() for p in self.sma_fast_points],
            "sma_slow_points": [p.as_dict() for p in self.sma_slow_points],
            "channel_upper_points": [p.as_dict() for p in self.channel_upper_points],
            "channel_lower_points": [p.as_dict() for p in self.channel_lower_points],
            "rsi_points": [p.as_dict() for p in self.rsi_points],
        }


@dataclass(frozen=True, slots=True)
class AnomalyEvent:
    """Single unusual trading footprint detected strictly from prior baseline bars."""

    timestamp_ms: int
    iso_time: str
    kind: str
    kind_label: str
    severity: str  # 관심 | 주의 | 경계
    is_bullish_flow: bool
    price: Decimal
    volume_multiple: Decimal
    price_change_pct: Decimal
    explanation: str

    def as_dict(self) -> dict[str, object]:
        return {
            "timestamp_ms": self.timestamp_ms,
            "iso_time": self.iso_time,
            "kind": self.kind,
            "kind_label": self.kind_label,
            "severity": self.severity,
            "is_bullish_flow": self.is_bullish_flow,
            "price": float(round(self.price, 2)),
            "volume_multiple": float(round(self.volume_multiple, 2)),
            "price_change_pct": float(round(self.price_change_pct, 2)),
            "explanation": self.explanation,
        }


@dataclass(frozen=True, slots=True)
class Desk2AnomalyReport:
    """Desk 2 (이상 매매·자금 추적국): unusual volume, shock bars, wick absorption."""

    alert_level: str  # 평온 | 관심 | 주의 | 경계
    flow_bias_label: str
    latest_volume_multiple: Decimal
    recent_anomaly_count: int
    summary_line: str
    flow_score: Decimal  # -100 .. +100
    events: tuple[AnomalyEvent, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "alert_level": self.alert_level,
            "flow_bias_label": self.flow_bias_label,
            "latest_volume_multiple": float(round(self.latest_volume_multiple, 2)),
            "recent_anomaly_count": self.recent_anomaly_count,
            "summary_line": self.summary_line,
            "flow_score": float(round(self.flow_score, 1)),
            "events": [e.as_dict() for e in self.events],
        }


@dataclass(frozen=True, slots=True)
class CrossRefinementResult:
    """Desk 5 (방첩·진위 검증실): cross-verification between narratives and market tape."""

    pattern_code: str
    pattern_title: str
    alignment_status: str  # 신호 일치 | 모순 감지 · 주의 | 선행 징후 포착 | 관망 균형
    summary_verdict: str
    detail_explanation: str
    official_score: Decimal
    intel_score: Decimal
    verified_count: int
    official_count: int
    quarantined_rumor_count: int
    cross_adjustment: Decimal
    item_notes: dict[str, str]

    def as_dict(self) -> dict[str, object]:
        return {
            "pattern_code": self.pattern_code,
            "pattern_title": self.pattern_title,
            "alignment_status": self.alignment_status,
            "summary_verdict": self.summary_verdict,
            "detail_explanation": self.detail_explanation,
            "official_score": float(round(self.official_score, 1)),
            "intel_score": float(round(self.intel_score, 1)),
            "verified_count": self.verified_count,
            "official_count": self.official_count,
            "quarantined_rumor_count": self.quarantined_rumor_count,
            "cross_adjustment": float(round(self.cross_adjustment, 1)),
        }


@dataclass(frozen=True, slots=True)
class RedTeamAssessment:
    """Desk 6 (반대 심문 레드팀): mandatory counter-thesis & invalidation line."""

    dissent_headline: str
    dissent_detail: str
    blind_spots: tuple[str, ...]
    invalidation_price: Decimal
    invalidation_rule: str

    def as_dict(self) -> dict[str, object]:
        return {
            "dissent_headline": self.dissent_headline,
            "dissent_detail": self.dissent_detail,
            "blind_spots": list(self.blind_spots),
            "invalidation_price": float(round(self.invalidation_price, 2)),
            "invalidation_rule": self.invalidation_rule,
        }


@dataclass(frozen=True, slots=True)
class BriefingWeights:
    """Chief of Staff desk weighting (must sum to 100)."""

    chart: int = 25
    anomaly: int = 25
    official: int = 30
    intel: int = 20

    def __post_init__(self) -> None:
        for name, val in (
            ("chart", self.chart),
            ("anomaly", self.anomaly),
            ("official", self.official),
            ("intel", self.intel),
        ):
            if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 100:
                raise ValidationError(f"{name} 비중은 0~100 사이 정수여야 해요.")
        if self.chart + self.anomaly + self.official + self.intel != 100:
            raise ValidationError("4개 본부의 반영 비중 합계는 정확히 100%가 되어야 해요.")

    def as_dict(self) -> dict[str, int]:
        return {
            "chart": self.chart,
            "anomaly": self.anomaly,
            "official": self.official,
            "intel": self.intel,
        }


@dataclass(frozen=True, slots=True)
class FutureScenarioCard:
    """One of the 3 structured future scenarios for the War Room."""

    code: str
    title: str
    stance: str  # bullish | neutral | bearish
    probability_pct: int
    trigger_condition: str
    target_zone: str
    vip_action: str
    invalidation_line: str

    def as_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "title": self.title,
            "stance": self.stance,
            "probability_pct": self.probability_pct,
            "trigger_condition": self.trigger_condition,
            "target_zone": self.target_zone,
            "vip_action": self.vip_action,
            "invalidation_line": self.invalidation_line,
        }


@dataclass(frozen=True, slots=True)
class PresidentDailyBrief:
    """Complete output of the 6-Desk White House Situation Room pipeline."""

    symbol: str
    timeframe: str
    posture_level: int  # 1..5
    posture_label: str
    posture_tag: str
    composite_score: Decimal  # -100 .. +100
    up_prob_pct: int
    flat_prob_pct: int
    down_prob_pct: int
    vip_line_essence: str
    vip_line_crosscheck: str
    vip_line_directive: str
    desk1: Desk1TechnicalReport
    desk2: Desk2AnomalyReport
    desk5: CrossRefinementResult
    desk6: RedTeamAssessment
    scenarios: tuple[FutureScenarioCard, ...]
    weights: BriefingWeights

    def as_dict(self, items: Sequence[SituationIntelItem]) -> dict[str, object]:
        official_items = [
            it.as_dict(self.desk5.item_notes.get(it.intel_id, ""))
            for it in items
            if it.item_type is IntelType.OFFICIAL_REMARK
        ]
        all_items = [it.as_dict(self.desk5.item_notes.get(it.intel_id, "")) for it in items]
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "posture_level": self.posture_level,
            "posture_label": self.posture_label,
            "posture_tag": self.posture_tag,
            "composite_score": float(round(self.composite_score, 1)),
            "up_prob_pct": self.up_prob_pct,
            "flat_prob_pct": self.flat_prob_pct,
            "down_prob_pct": self.down_prob_pct,
            "vip_summary": {
                "essence": self.vip_line_essence,
                "crosscheck": self.vip_line_crosscheck,
                "directive": self.vip_line_directive,
            },
            "desk1_technical": self.desk1.as_dict(),
            "desk2_anomaly": self.desk2.as_dict(),
            "desk3_official_remarks": official_items,
            "desk4_all_intel": all_items,
            "desk5_verification": self.desk5.as_dict(),
            "desk6_red_team": self.desk6.as_dict(),
            "scenarios": [s.as_dict() for s in self.scenarios],
            "weights": self.weights.as_dict(),
        }


def _clamp_dec(val: Decimal, lo: Decimal = Decimal("-100"), hi: Decimal = _HUNDRED) -> Decimal:
    if val < lo:
        return lo
    if val > hi:
        return hi
    return val


def analyze_desk1_technical(candles: Sequence[Candle]) -> Desk1TechnicalReport:
    """Run Desk 1 (기술·차트 감시국) pure indicator analysis over candles."""
    if not candles:
        raise ValidationError("분석할 캔들 데이터가 없어요.")

    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    n_bars = len(ordered)
    fast_p = min(20, max(3, n_bars // 4))
    slow_p = min(50, max(fast_p + 2, n_bars // 2)) if n_bars >= 8 else max(fast_p + 1, n_bars)
    chan_p = min(20, max(4, n_bars // 3))
    rsi_p = min(14, max(3, n_bars - 2)) if n_bars >= 5 else 3

    sma_fast_seq = sma_series(ordered, fast_p, gap_policy=GapPolicy.ALLOW_GAPS)
    sma_slow_seq = (
        sma_series(ordered, slow_p, gap_policy=GapPolicy.ALLOW_GAPS)
        if n_bars >= slow_p
        else tuple([None] * n_bars)
    )
    chan_seq = donchian_series(
        ordered, chan_p, include_current=True, gap_policy=GapPolicy.ALLOW_GAPS
    )
    rsi_seq = (
        rsi_series(ordered, rsi_p, gap_policy=GapPolicy.ALLOW_GAPS)
        if n_bars > rsi_p
        else tuple([None] * n_bars)
    )

    latest = ordered[-1]
    first = ordered[0]
    chg_pct = (
        (latest.close - first.close) / first.close * _HUNDRED if first.close > _ZERO else _ZERO
    )

    latest_fast = sma_fast_seq[-1] if sma_fast_seq else None
    latest_slow = sma_slow_seq[-1] if sma_slow_seq else None
    latest_chan = chan_seq[-1] if chan_seq else None
    latest_rsi = rsi_seq[-1] if rsi_seq else None

    recent_window = ordered[-min(24, n_bars) :]
    support = min(c.low for c in recent_window)
    resistance = max(c.high for c in recent_window)

    score = _ZERO

    # 1. Trend Alignment
    if latest_fast is not None and latest_slow is not None:
        if latest.close > latest_fast > latest_slow:
            trend_label = "상승 정배열 순항"
            trend_detail = (
                f"현재 가격이 단기선({fast_p}봉)과 장기선({slow_p}봉) 위에 모두 올라타 매수 추세가 뚜렷합니다."
            )
            score += Decimal("42")
        elif latest.close < latest_fast < latest_slow:
            trend_label = "하락 역배열 압박"
            trend_detail = (
                f"현재 가격이 단기선({fast_p}봉)·장기선({slow_p}봉) 아래에 머물러 반등 시 저항이 따르는 구간입니다."
            )
            score -= Decimal("42")
        elif latest.close >= latest_fast:
            trend_label = "단기 반등 회복세"
            trend_detail = "장기 추세선 부근에서 단기 평균선을 회복하며 바닥 다지기를 시도하고 있습니다."
            score += Decimal("16")
        else:
            trend_label = "단기 탄력 둔화"
            trend_detail = "장기 추세는 유지되나 단기 평균선 아래로 내려와 숨 고르기가 진행 중입니다."
            score -= Decimal("16")
    else:
        trend_label = "초기 추세 형성 중"
        trend_detail = "충분한 이동평균 이력을 쌓으며 방향을 탐색하고 있습니다."

    # 2. RSI Energy
    if latest_rsi is not None:
        if latest_rsi >= Decimal("70"):
            rsi_label = f"단기 과열 경보 (RSI {latest_rsi:.0f})"
            rsi_detail = "매수세가 강하게 몰렸으나 단기 과열권에 들어와 추격 매수보다 눌림목 확인이 유리합니다."
            score += Decimal("8")  # strong momentum, tempered by overheat
        elif latest_rsi >= Decimal("56"):
            rsi_label = f"매수 에너지 우위 (RSI {latest_rsi:.0f})"
            rsi_detail = "과열 부담 없이 매수 탄력이 살아 있는 우호적인 구간입니다."
            score += Decimal("24")
        elif latest_rsi <= Decimal("30"):
            rsi_label = f"과매도 침체 구간 (RSI {latest_rsi:.0f})"
            rsi_detail = "단기 투매로 가격 피로도가 극에 달해 기술적 되돌림 반등이 나올 수 있는 자리입니다."
            score -= Decimal("12")
        elif latest_rsi <= Decimal("44"):
            rsi_label = f"매도 압력 우세 (RSI {latest_rsi:.0f})"
            rsi_detail = "매수 기세가 약해져 지지선 방어 여부를 먼저 확인해야 합니다."
            score -= Decimal("24")
        else:
            rsi_label = f"중립 균형 (RSI {latest_rsi:.0f})"
            rsi_detail = "매수·매도 어느 한쪽으로 쏠리지 않고 다음 촉매를 기다리는 균형 상태입니다."
    else:
        rsi_label = "에너지 계측 중"
        rsi_detail = "과열·침체 지표를 산출하는 중입니다."

    # 3. Volatility Channel Position
    chan_pos: Decimal | None = None
    c_up = latest_chan.upper if latest_chan else None
    c_mid = latest_chan.middle if latest_chan else None
    c_lo = latest_chan.lower if latest_chan else None
    if c_up is not None and c_lo is not None and c_up > c_lo:
        chan_pos = (latest.close - c_lo) / (c_up - c_lo) * _HUNDRED
        if chan_pos >= Decimal("90"):
            channel_label = "상단 저항 돌파 시도"
            channel_detail = f"최근 {chan_p}봉 최고가 통로 상단({c_up:,.2f}) 부근을 강하게 두드리고 있습니다."
            score += Decimal("18")
        elif chan_pos >= Decimal("60"):
            channel_label = "변동성 통로 상단부"
            channel_detail = f"중심선({c_mid:,.2f}) 위쪽에서 안정적으로 가격대를 높여 가는 흐름입니다."
            score += Decimal("10")
        elif chan_pos <= Decimal("12"):
            channel_label = "하단 방어선 시험 중"
            channel_detail = f"최근 {chan_p}봉 최저가 방어선({c_lo:,.2f}) 바로 위에서 지지력을 시험받고 있습니다."
            score -= Decimal("18")
        elif chan_pos <= Decimal("40"):
            channel_label = "변동성 통로 하단부"
            channel_detail = f"중심선({c_mid:,.2f}) 아래쪽에 위치해 상단 회복 전까지 보수적 시각이 필요합니다."
            score -= Decimal("10")
        else:
            channel_label = "가격 통로 중심 등락"
            channel_detail = f"상단({c_up:,.2f})과 하단({c_lo:,.2f}) 한가운데서 박스권 등락 중입니다."
    else:
        channel_label = "변동폭 관찰 중"
        channel_detail = "가격 통로 폭이 매우 좁아 조만간 방향성 확대가 예상됩니다."

    score = _clamp_dec(score)
    summary_line = f"{trend_label} · {rsi_label} · 핵심 지지 ${support:,.0f} / 저항 ${resistance:,.0f}"

    def _pts(seq: Sequence[Decimal | None]) -> tuple[IndicatorSeriesPoint, ...]:
        out: list[IndicatorSeriesPoint] = []
        for c, val in zip(ordered, seq, strict=False):
            if val is not None:
                out.append(
                    IndicatorSeriesPoint(
                        timestamp_ms=int(c.open_time.timestamp() * 1000),
                        value=float(round(val, 2)),
                    )
                )
        return tuple(out)

    up_pts = tuple(
        IndicatorSeriesPoint(int(c.open_time.timestamp() * 1000), float(round(ch.upper, 2)))
        for c, ch in zip(ordered, chan_seq, strict=False)
        if ch is not None
    )
    lo_pts = tuple(
        IndicatorSeriesPoint(int(c.open_time.timestamp() * 1000), float(round(ch.lower, 2)))
        for c, ch in zip(ordered, chan_seq, strict=False)
        if ch is not None
    )

    return Desk1TechnicalReport(
        latest_close=latest.close,
        price_change_pct=chg_pct,
        sma_fast_period=fast_p,
        sma_slow_period=slow_p,
        sma_fast=latest_fast,
        sma_slow=latest_slow,
        rsi_14=latest_rsi,
        channel_upper=c_up,
        channel_middle=c_mid,
        channel_lower=c_lo,
        channel_position_pct=chan_pos,
        support_price=support,
        resistance_price=resistance,
        trend_label=trend_label,
        trend_detail=trend_detail,
        rsi_label=rsi_label,
        rsi_detail=rsi_detail,
        channel_label=channel_label,
        channel_detail=channel_detail,
        summary_line=summary_line,
        technical_score=score,
        sma_fast_points=_pts(sma_fast_seq),
        sma_slow_points=_pts(sma_slow_seq),
        channel_upper_points=up_pts,
        channel_lower_points=lo_pts,
        rsi_points=_pts(rsi_seq),
    )


def analyze_desk2_anomalies(candles: Sequence[Candle]) -> Desk2AnomalyReport:
    """Run Desk 2 (이상 매매·자금 추적국) strictly point-in-time anomaly detection."""
    if not candles:
        raise ValidationError("이상 매매를 검사할 캔들 데이터가 없어요.")

    ordered = tuple(sorted(candles, key=lambda c: c.open_time))
    events: list[AnomalyEvent] = []
    lookback = 20

    latest_vol_mult = Decimal("1")

    for idx in range(min(5, len(ordered)), len(ordered)):
        start_i = max(0, idx - lookback)
        prior = ordered[start_i:idx]
        if not prior:
            continue
        bar = ordered[idx]
        avg_vol = sum((c.volume for c in prior), start=_ZERO) / Decimal(len(prior))
        avg_range = sum((c.high - c.low for c in prior), start=_ZERO) / Decimal(len(prior))
        prior_high = max(c.high for c in prior)
        prior_low = min(c.low for c in prior)

        vol_mult = (bar.volume / avg_vol) if avg_vol > _ZERO else Decimal("1")
        if idx == len(ordered) - 1:
            latest_vol_mult = vol_mult

        bar_range = bar.high - bar.low
        range_mult = (bar_range / avg_range) if avg_range > _ZERO else Decimal("1")
        bar_chg = ((bar.close - bar.open) / bar.open * _HUNDRED) if bar.open > _ZERO else _ZERO
        bullish_bar = bar.close >= bar.open

        upper_wick = bar.high - max(bar.open, bar.close)
        lower_wick = min(bar.open, bar.close) - bar.low
        ts_ms = int(bar.open_time.timestamp() * 1000)
        iso_str = bar.open_time.strftime("%m-%d %H:%M")

        # 1. Volume Explosion (>= 2.0x prior average)
        if vol_mult >= Decimal("2.0"):
            sev = "경계" if vol_mult >= Decimal("2.8") else "주의"
            direction_word = "대량 매수 유입" if bullish_bar else "대량 매도 출회"
            events.append(
                AnomalyEvent(
                    timestamp_ms=ts_ms,
                    iso_time=iso_str,
                    kind="volume_explosion",
                    kind_label=f"거래량 {vol_mult:.1f}배 폭증 ({direction_word})",
                    severity=sev,
                    is_bullish_flow=bullish_bar,
                    price=bar.close,
                    volume_multiple=vol_mult,
                    price_change_pct=bar_chg,
                    explanation=(
                        f"직전 평균 대비 {vol_mult:.1f}배 거래량이 한꺼번에 터지며 "
                        f"{'가격을 끌어올린 기관·대형 자금 유입' if bullish_bar else '물량을 쏟아낸 집중 매도'} 흔적이 포착되었습니다."
                    ),
                )
            )
            continue

        # 2. Wick Absorption / Distribution (>= 55% wick with >= 1.3x volume & meaningful range)
        if bar_range > _ZERO and range_mult >= Decimal("1.2") and vol_mult >= Decimal("1.25"):
            if lower_wick / bar_range >= Decimal("0.55"):
                events.append(
                    AnomalyEvent(
                        timestamp_ms=ts_ms,
                        iso_time=iso_str,
                        kind="lower_wick_absorption",
                        kind_label="급락 받아내기 (아래꼬리 저가 매집)",
                        severity="주의",
                        is_bullish_flow=True,
                        price=bar.close,
                        volume_multiple=vol_mult,
                        price_change_pct=bar_chg,
                        explanation=(
                            f"장중 급락 물량을 아래에서 강하게 받아 올리며 긴 아래꼬리를 남겼습니다 "
                            f"(평소 대비 거래량 {vol_mult:.1f}배)."
                        ),
                    )
                )
                continue
            if upper_wick / bar_range >= Decimal("0.55"):
                events.append(
                    AnomalyEvent(
                        timestamp_ms=ts_ms,
                        iso_time=iso_str,
                        kind="upper_wick_distribution",
                        kind_label="고점 매도 폭탄 (윗꼬리 물량 출회)",
                        severity="주의",
                        is_bullish_flow=False,
                        price=bar.close,
                        volume_multiple=vol_mult,
                        price_change_pct=bar_chg,
                        explanation=(
                            f"고점 돌파 시도 직후 대기 매도 물량이 쏟아지며 긴 윗꼬리가 발생했습니다 "
                            f"(거래량 {vol_mult:.1f}배)."
                        ),
                    )
                )
                continue

        # 3. Price Shock / Range Expansion Bar
        if range_mult >= Decimal("2.2"):
            sev = "경계" if range_mult >= Decimal("3.0") else "주의"
            events.append(
                AnomalyEvent(
                    timestamp_ms=ts_ms,
                    iso_time=iso_str,
                    kind="price_shock",
                    kind_label="급격한 변동성 충격봉" + (" (급등)" if bullish_bar else " (급락)"),
                    severity=sev,
                    is_bullish_flow=bullish_bar,
                    price=bar.close,
                    volume_multiple=vol_mult,
                    price_change_pct=bar_chg,
                    explanation=(
                        f"평소 봉 길이의 {range_mult:.1f}배에 달하는 장대봉이 출현해 단기 수급 균형이 깨졌습니다."
                    ),
                )
            )
            continue

        # 4. Prior 20-bar High/Low Breakout with above-average volume
        if vol_mult >= Decimal("1.35") and (bar.close > prior_high or bar.close < prior_low):
            up_break = bar.close > prior_high
            events.append(
                AnomalyEvent(
                    timestamp_ms=ts_ms,
                    iso_time=iso_str,
                    kind="range_breakout",
                    kind_label="주요 저항선 돌파" if up_break else "주요 지지선 이탈",
                    severity="관심",
                    is_bullish_flow=up_break,
                    price=bar.close,
                    volume_multiple=vol_mult,
                    price_change_pct=bar_chg,
                    explanation=(
                        f"거래량 증가({vol_mult:.1f}배)와 함께 직전 {len(prior)}봉 "
                        f"{'최고가를 상향 돌파' if up_break else '최저가를 하향 이탈'}했습니다."
                    ),
                )
            )

    # Keep most recent 12 events (newest first for display), focus score on recent 24 bars
    cutoff_ms = int(ordered[-min(24, len(ordered))].open_time.timestamp() * 1000)
    recent_events = [e for e in events if e.timestamp_ms >= cutoff_ms]

    flow_score = _ZERO
    for ev in recent_events:
        weight = (
            Decimal("26")
            if ev.severity == "경계"
            else Decimal("16")
            if ev.severity == "주의"
            else Decimal("10")
        )
        flow_score += weight if ev.is_bullish_flow else -weight
    flow_score = _clamp_dec(flow_score)

    if any(e.severity == "경계" for e in recent_events[-3:]):
        alert_level = "경계"
    elif any(e.severity == "주의" for e in recent_events[-5:]):
        alert_level = "주의"
    elif recent_events:
        alert_level = "관심"
    else:
        alert_level = "평온"

    if flow_score >= Decimal("15"):
        flow_bias_label = "이상 매수 자금 유입 우세"
    elif flow_score <= Decimal("-15"):
        flow_bias_label = "이상 매도·차익실현 압력 우세"
    else:
        flow_bias_label = "특이 자금 편중 없음"

    newest_first = tuple(reversed(events[-12:]))
    if newest_first:
        top = newest_first[0]
        summary_line = (
            f"[{alert_level}] 최근 24봉 내 특이 징후 {len(recent_events)}건 · 최근: {top.kind_label}"
        )
    else:
        summary_line = "[평온] 비정상 대량 체결이나 급격한 시세 조작·쏠림 징후가 감지되지 않았습니다."

    return Desk2AnomalyReport(
        alert_level=alert_level,
        flow_bias_label=flow_bias_label,
        latest_volume_multiple=latest_vol_mult,
        recent_anomaly_count=len(recent_events),
        summary_line=summary_line,
        flow_score=flow_score,
        events=newest_first,
    )


def _score_items(items: Sequence[SituationIntelItem]) -> Decimal:
    if not items:
        return _ZERO
    weighted_sum = _ZERO
    total_w = _ZERO
    for it in items:
        tier_w = (
            Decimal("1.0")
            if it.trust_tier is TrustTier.TIER1_OFFICIAL
            else Decimal("0.75")
            if it.trust_tier is TrustTier.TIER2_CREDIBLE
            else Decimal("0.0")
        )
        if tier_w == _ZERO:
            continue
        sign = (
            Decimal("1")
            if it.direction is ImpactDirection.BULLISH
            else Decimal("-1")
            if it.direction is ImpactDirection.BEARISH
            else _ZERO
        )
        weighted_sum += sign * Decimal(it.impact_score) * tier_w
        total_w += tier_w
    if total_w == _ZERO:
        return _ZERO
    return _clamp_dec(weighted_sum / total_w)


def run_desk5_cross_refinement(
    desk1: Desk1TechnicalReport,
    desk2: Desk2AnomalyReport,
    items: Sequence[SituationIntelItem],
) -> CrossRefinementResult:
    """Run Desk 5 (방첩·진위 검증실): 6-pattern cross-verification between words and money."""
    verified = [it for it in items if it.trust_tier is not TrustTier.TIER3_RUMOR]
    rumors = [it for it in items if it.trust_tier is TrustTier.TIER3_RUMOR]
    officials = [it for it in verified if it.item_type is IntelType.OFFICIAL_REMARK]
    other_intel = [it for it in verified if it.item_type is not IntelType.OFFICIAL_REMARK]

    official_score = _score_items(officials)
    intel_score = _score_items(other_intel)
    narrative_score = (
        (official_score * Decimal("0.6") + intel_score * Decimal("0.4"))
        if officials and other_intel
        else official_score
        if officials
        else intel_score
    )
    tape_score = desk1.technical_score * Decimal("0.55") + desk2.flow_score * Decimal("0.45")

    bearish_rumors = [r for r in rumors if r.direction is ImpactDirection.BEARISH]
    has_upper_wick_sell = any(
        e.kind in {"upper_wick_distribution", "volume_explosion"} and not e.is_bullish_flow
        for e in desk2.events[:3]
    )
    has_lower_wick_buy = any(
        e.kind in {"lower_wick_absorption", "volume_explosion"} and e.is_bullish_flow
        for e in desk2.events[:3]
    )

    cross_adj = _ZERO
    # Apply 6 Cross-Refinement Matrix Rules
    if narrative_score >= Decimal("18") and (
        has_upper_wick_sell or (desk1.rsi_14 is not None and desk1.rsi_14 >= Decimal("72"))
    ):
        pattern_code = "DISTRIBUTION_TRAP"
        pattern_title = "뉴스 이용 고점 물량 넘기기 경보"
        alignment_status = "모순 감지 · 주의"
        summary_verdict = "공직자 발언·뉴스는 우호적이나, 실제 차트에서는 고점 매도 물량이 출회되고 있습니다."
        detail_explanation = (
            "제3·4본부의 표면 소식은 호재이지만 제1·2본부 감시망에서 과열 또는 고점 대량 매도 흔적이 동시에 포착되었습니다. "
            "좋은 소식을 틈타 대형 자금이 차익을 실현하는 전형적인 구간이므로 흥분한 추격 매수를 억제하도록 정제했습니다."
        )
        cross_adj = Decimal("-18")
    elif (narrative_score <= Decimal("-15") or len(bearish_rumors) >= 1) and (
        has_lower_wick_buy or desk2.flow_score >= Decimal("12")
    ):
        pattern_code = "ABSORPTION_UNDER_FEAR"
        pattern_title = "악재·루머 속 저가 매집 방어 포착"
        alignment_status = "모순 감지 · 주의"
        summary_verdict = "표면 소식과 루머는 불안하지만, 실제 시장 하단에서는 저가 매수 자금이 물량을 받아내고 있습니다."
        detail_explanation = (
            "외부 소문이나 긴축 우려와 달리 제2본부 자금 추적 결과 급락 시 강한 받아내기(매집성 거래량)가 확인됩니다. "
            "공포에 휩쓸린 성급한 손절보다 하방 지지 유지 여부를 차분히 지켜보도록 정제했습니다."
        )
        cross_adj = Decimal("14")
    elif abs(narrative_score) < Decimal("15") and desk2.alert_level in {"주의", "경계"}:
        pattern_code = "SILENT_PRE_POSITIONING"
        pattern_title = "무소식 속 선행 이상 자금 움직임 포착"
        alignment_status = "선행 징후 포착"
        dir_txt = "매수 유입" if desk2.flow_score >= _ZERO else "매도 이탈"
        summary_verdict = f"뚜렷한 공식 발표 전에 차트에서 비정상 {dir_txt} 거래량이 먼저 터졌습니다."
        detail_explanation = (
            "아직 제3·4본부에 접수된 대형 정책 발표는 조용하나 제2본부에서 평균을 크게 웃도는 이상 매매가 선행 포착되었습니다. "
            "미공개 일정이나 대형 수급 변화가 진행 중일 가능성이 높아 경계 등급을 격상했습니다."
        )
        cross_adj = Decimal("8") if desk2.flow_score >= _ZERO else Decimal("-10")
    elif narrative_score >= Decimal("18") and tape_score >= Decimal("18"):
        pattern_code = "CONFIRMED_BULL"
        pattern_title = "정책·뉴스 호재와 실제 매수 자금 정방향 일치"
        alignment_status = "신호 일치"
        summary_verdict = "확인된 완화적 맥락과 차트 상승 추세·자금 유입이 한 방향으로 일치합니다."
        detail_explanation = (
            "제3·4본부의 1·2급 확인 정보와 제1·2본부의 추세·거래량 흐름이 모순 없이 맞물려 상승 신뢰도가 높습니다."
        )
        cross_adj = Decimal("10")
    elif narrative_score <= Decimal("-18") and tape_score <= Decimal("-18"):
        pattern_code = "CONFIRMED_DEFENSE"
        pattern_title = "정책·거시 악재와 실제 자금 이탈 동시 진행"
        alignment_status = "신호 일치"
        summary_verdict = "긴축·위험 요인과 차트 추세 이탈이 동시에 나타나 방어 태세가 최우선입니다."
        detail_explanation = (
            "공식 우려 요인이 실제 시장 매도세로 이어지고 있어 섣부른 저점 매수보다 현금·위험 관리가 필요한 국면입니다."
        )
        cross_adj = Decimal("-12")
    elif abs(narrative_score) >= Decimal("22") and abs(tape_score) <= Decimal("10"):
        pattern_code = "NARRATIVE_EXHAUSTION"
        pattern_title = "발언·뉴스 대비 시장 반응 제한 (선반영 징후)"
        alignment_status = "관망 균형"
        summary_verdict = "강한 발언·뉴스가 나왔으나 실제 가격과 거래량은 차분해 이미 선반영된 흐름입니다."
        detail_explanation = (
            "헤드라인의 자극도에 비해 실제 시장 참여자들의 추가 추격 매매가 크지 않아 재료의 충격도를 한 단계 낮춰 반영했습니다."
        )
        cross_adj = _ZERO
    else:
        pattern_code = "BALANCED_WATCH"
        pattern_title = "부서 간 특이 모순 없음 · 방향 탐색"
        alignment_status = "관망 균형"
        summary_verdict = "차트 수급과 대외 정책·뉴스가 큰 충돌 없이 다음 핵심 변수를 기다리고 있습니다."
        detail_explanation = (
            f"확인된 정보 {len(verified)}건을 반영하고 미확인 첩보 {len(rumors)}건은 단독 결론에서 분리 격리했습니다."
        )

    # Per-item cross-check notes
    item_notes: dict[str, str] = {}
    for it in items:
        if it.trust_tier is TrustTier.TIER3_RUMOR:
            item_notes[it.intel_id] = (
                "3급 미확인 첩보로 분류되어 결론 왜곡 방지를 위해 격리 보관 중 (차트 이상 매매 동반 시에만 경보 격상)"
            )
        elif it.direction is ImpactDirection.BULLISH:
            if tape_score >= Decimal("12"):
                item_notes[it.intel_id] = "차트 상승 추세·매수 수급과 방향 일치 (신뢰 유지)"
            elif tape_score <= Decimal("-12"):
                item_notes[it.intel_id] = "내용은 호재이나 실제 차트 수급은 약세 — 시장 반영 지연 또는 매도 소화 중"
            else:
                item_notes[it.intel_id] = "차트 중립 구간 — 거래량 동반 돌파 시 실질 효력 발생"
        elif it.direction is ImpactDirection.BEARISH:
            if tape_score <= Decimal("-12"):
                item_notes[it.intel_id] = "실제 차트 약세·매도 압력과 일치 — 핵심 하방 경계 요인"
            elif tape_score >= Decimal("12"):
                item_notes[it.intel_id] = "우려 요인이나 현재 시장 매수세가 이를 이겨내며 소화 중"
            else:
                item_notes[it.intel_id] = "하단 지지선 이탈 여부를 결정할 잠재 압박 요인"
        else:
            item_notes[it.intel_id] = "원론적·중립 맥락으로 단독 추세 유발력 제한적"

    return CrossRefinementResult(
        pattern_code=pattern_code,
        pattern_title=pattern_title,
        alignment_status=alignment_status,
        summary_verdict=summary_verdict,
        detail_explanation=detail_explanation,
        official_score=official_score,
        intel_score=intel_score,
        verified_count=len(verified),
        official_count=len(officials),
        quarantined_rumor_count=len(rumors),
        cross_adjustment=cross_adj,
        item_notes=item_notes,
    )


def run_desk6_red_team(
    composite_score: Decimal,
    desk1: Desk1TechnicalReport,
    desk2: Desk2AnomalyReport,
    desk5: CrossRefinementResult,
) -> RedTeamAssessment:
    """Run Desk 6 (레드팀 반대 심문관): challenge the consensus and set invalidation line."""
    spots: list[str] = []
    if desk5.quarantined_rumor_count > 0:
        spots.append(
            f"격리 중인 미확인 첩보 {desk5.quarantined_rumor_count}건이 공식 사실로 확인될 경우 급격한 변동성 폭발 위험이 있습니다."
        )
    if desk1.rsi_14 is not None and desk1.rsi_14 >= Decimal("68"):
        spots.append(
            f"과열 지표(RSI {desk1.rsi_14:.0f})가 높아 작은 악재에도 차익 실현 매물이 연쇄 출회될 수 있습니다."
        )
    elif desk1.rsi_14 is not None and desk1.rsi_14 <= Decimal("33"):
        spots.append(
            f"과매도 구간(RSI {desk1.rsi_14:.0f})이어서 숏 커버링·저가 매수에 의한 급반등(약세 함정)이 나올 수 있습니다."
        )
    if desk2.alert_level in {"주의", "경계"}:
        spots.append(
            "최근 비정상 거래량·충격봉이 포착된 직후여서 호가창 쏠림에 따른 양방향 흔들기가 발생할 수 있습니다."
        )

    if composite_score >= Decimal("12"):
        dissent_headline = "강세 낙관 경계 — 기대감 선반영 및 지지선 붕괴 시 급락 위험 점검"
        dissent_detail = (
            "다수 부서가 우호적 흐름을 보고 있으나, 고위 공직자의 완화적 수사가 실제 유동성 공급 지연으로 판명되거나 "
            "단기 차익 매물이 출회될 경우 상승분이 빠르게 반납될 수 있습니다."
        )
        inv_price = desk1.support_price
        inv_rule = (
            f"핵심 지지선 ${inv_price:,.2f} 아래로 거래량을 동반해 마감하거나, "
            f"1급 공식 긴축·규제 발표가 나오면 상승 우위 판단을 즉시 폐기하고 방어 태세로 전환하십시오."
        )
        if not spots:
            spots.append("돌파 실패 시 상단 저항선 부근 매물이 단기 실망 매도로 돌아설 가능성")
    elif composite_score <= Decimal("-12"):
        dissent_headline = "과잉 비관 경계 — 악재 선반영 후 기습적인 유동성 반등 가능성 점검"
        dissent_detail = (
            "현재 경계 신호가 우세하지만, 이미 알려진 우려 요인에 시장이 내성을 갖기 시작하면 "
            "완화적 발언 한마디에도 가파른 되돌림 상승이 나타날 수 있습니다."
        )
        inv_price = desk1.resistance_price
        inv_rule = (
            f"상단 저항선 ${inv_price:,.2f} 위로 거래량이 실리며 안착하면 약세 경계 판단을 폐기하고 "
            f"추세 전환 시나리오로 재편하십시오."
        )
        if not spots:
            spots.append("저점 부근 대기 매수세가 유입될 경우 하락 추격자가 역방향에 갇힐 위험")
    else:
        dissent_headline = "박스권 안일함 경계 — 조용한 수렴 뒤 급격한 한쪽 쏠림 대비"
        dissent_detail = (
            "부서 간 점수가 균형을 이루는 횡보 국면일수록 갑작스러운 공직자 발언이나 대량 체결 한 번에 "
            "방향성이 크게 터지는 경향이 있습니다."
        )
        inv_price = desk1.support_price
        inv_rule = (
            f"하단 ${desk1.support_price:,.2f} 이탈 시 전면 방어로, 상단 ${desk1.resistance_price:,.2f} 돌파 시 "
            f"추세 추종으로 관망 입장을 즉시 수정하십시오."
        )
        if not spots:
            spots.append("변동성 축소 구간 종료 직후 발생하는 가짜 돌파(속임수 움직임) 위험")

    return RedTeamAssessment(
        dissent_headline=dissent_headline,
        dissent_detail=dissent_detail,
        blind_spots=tuple(spots[:3]),
        invalidation_price=inv_price,
        invalidation_rule=inv_rule,
    )


def compile_president_daily_brief(
    *,
    symbol: str,
    timeframe: str,
    candles: Sequence[Candle],
    items: Sequence[SituationIntelItem],
    weights: BriefingWeights | None = None,
) -> PresidentDailyBrief:
    """Execute the full 6-Desk White House Situation Room pipeline and produce the VIP PDB."""
    eff_weights = weights or BriefingWeights()
    desk1 = analyze_desk1_technical(candles)
    desk2 = analyze_desk2_anomalies(candles)
    desk5 = run_desk5_cross_refinement(desk1, desk2, items)

    raw_composite = (
        desk1.technical_score * Decimal(eff_weights.chart)
        + desk2.flow_score * Decimal(eff_weights.anomaly)
        + desk5.official_score * Decimal(eff_weights.official)
        + desk5.intel_score * Decimal(eff_weights.intel)
    ) / _HUNDRED

    composite = _clamp_dec(raw_composite + desk5.cross_adjustment)
    desk6 = run_desk6_red_team(composite, desk1, desk2, desk5)

    # Readiness Posture 1..5
    if composite <= Decimal("-38"):
        posture_level = 1
        posture_label = "1단계 · 전면 방어 (복합 위험 경보)"
        posture_tag = "DEFENSE-1"
    elif composite <= Decimal("-14"):
        posture_level = 2
        posture_label = "2단계 · 경계 강화 (하방·변동성 주의)"
        posture_tag = "WATCH-2"
    elif composite < Decimal("15"):
        posture_level = 3
        posture_label = "3단계 · 주시 관망 (방향성 탐색)"
        posture_tag = "GUARDED-3"
    elif composite < Decimal("40"):
        posture_level = 4
        posture_label = "4단계 · 우호적 흐름 (분할 대응 구간)"
        posture_tag = "FAVORABLE-4"
    else:
        posture_level = 5
        posture_label = "5단계 · 강세 순항 (추세 확증 구간)"
        posture_tag = "ADVANCE-5"

    # Normalized Future Probabilities (Up / Flat / Down = 100)
    score_f = float(composite)
    flat_p = max(18, min(42, round(36 - abs(score_f) * 0.2)))
    rem = 100 - flat_p
    up_ratio = max(0.12, min(0.88, 0.5 + score_f / 135.0))
    up_p = round(rem * up_ratio)
    down_p = 100 - flat_p - up_p

    # VIP 3-Line Executive Summary
    vip_essence = (
        f"{symbol}({timeframe}) 현재가 ${desk1.latest_close:,.2f} 기준, "
        f"차트는 '{desk1.trend_label}', 자금 감시망은 '{desk2.flow_bias_label}' 상태를 가리키고 있습니다."
    )
    vip_crosscheck = f"[{desk5.alignment_status}] {desk5.summary_verdict}"
    if posture_level >= 4:
        vip_directive = (
            f"우호적 시나리오를 기본으로 두되 추격 매수 대신 ${desk1.support_price:,.0f} 지지 유지 여부를 기준점으로 삼으십시오."
        )
    elif posture_level <= 2:
        vip_directive = (
            f"하방 경계가 우선인 구간입니다. ${desk1.resistance_price:,.0f} 회복과 거래량 안정이 확인되기 전까지 보수적으로 대응하십시오."
        )
    else:
        vip_directive = (
            f"섣부른 방향 예단보다 상단 ${desk1.resistance_price:,.0f} 돌파 또는 하단 ${desk1.support_price:,.0f} 지지 확인 후 움직이는 것이 유리합니다."
        )

    upside_target = desk1.resistance_price * Decimal("1.035")
    downside_target = desk1.support_price * Decimal("0.965")

    scenarios = (
        FutureScenarioCard(
            code="bull_case",
            title="강세 전개 시나리오 (상방 돌파 및 추세 확산)",
            stance="bullish",
            probability_pct=up_p,
            trigger_condition=(
                f"상단 저항선 ${desk1.resistance_price:,.0f}을 평소 대비 1.5배 이상 거래량으로 돌파하고 완화적 정책 기조가 유지될 때"
            ),
            target_zone=f"${desk1.resistance_price:,.0f} 안착 후 ${upside_target:,.0f} 구간 시도",
            vip_action="돌파 직후 눌림목 지지 확인 시 우호적 비중 유지, 과열(RSI 70+) 도달 시 분할 점검",
            invalidation_line=f"${desk1.support_price:,.0f} 핵심 지지선 하향 이탈 시 즉시 폐기",
        ),
        FutureScenarioCard(
            code="base_range",
            title="박스권 수렴 시나리오 (에너지 응축 및 관망)",
            stance="neutral",
            probability_pct=flat_p,
            trigger_condition=(
                f"추가 공식 발언 전까지 ${desk1.support_price:,.0f} ~ ${desk1.resistance_price:,.0f} 통로 안에서 매수·매도세가 팽팽히 맞설 때"
            ),
            target_zone=f"${desk1.support_price:,.0f} ~ ${desk1.resistance_price:,.0f} 박스권 등락",
            vip_action="박스권 한가운데 추격 자제, 다음 고위 공직자 발표 및 이상 거래량 발생 대기",
            invalidation_line="거래량 2배 이상 동반한 상·하단 통로 이탈 발생 시 종료",
        ),
        FutureScenarioCard(
            code="bear_case",
            title="하락 경계 시나리오 (지지 붕괴 또는 정책·수급 충격)",
            stance="bearish",
            probability_pct=down_p,
            trigger_condition=(
                f"핵심 방어선 ${desk1.support_price:,.0f}이 대량 매도세와 함께 무너지거나 긴축·규제 악재가 공식 확인될 때"
            ),
            target_zone=f"${desk1.support_price:,.0f} 이탈 시 ${downside_target:,.0f} 하방 지지 탐색",
            vip_action="레드팀 판단 폐기 기준 발동 — 성급한 물타기 금지 및 현금·방어 최우선 유지",
            invalidation_line=f"${desk1.resistance_price:,.0f} 재탈환 및 매수 거래량 회복 시 경계 완화",
        ),
    )

    return PresidentDailyBrief(
        symbol=symbol,
        timeframe=timeframe,
        posture_level=posture_level,
        posture_label=posture_label,
        posture_tag=posture_tag,
        composite_score=composite,
        up_prob_pct=up_p,
        flat_prob_pct=flat_p,
        down_prob_pct=down_p,
        vip_line_essence=vip_essence,
        vip_line_crosscheck=vip_crosscheck,
        vip_line_directive=vip_directive,
        desk1=desk1,
        desk2=desk2,
        desk5=desk5,
        desk6=desk6,
        scenarios=scenarios,
        weights=eff_weights,
    )


_BULL_WORDS = (
    "인하",
    "완화",
    "유동성 공급",
    "순유입",
    "승인",
    "타결",
    "휴전",
    "부양",
    "매집",
    "확대",
    "비둘기",
    "완충",
    "지원",
    "cut",
    "easing",
    "inflow",
    "approve",
    "stimulus",
    "deal",
    "truce",
)

_BEAR_WORDS = (
    "인상",
    "긴축",
    "관세",
    "제재",
    "전쟁",
    "공습",
    "충돌",
    "규제",
    "기소",
    "유출",
    "동결 장기화",
    "매파",
    "과열 경고",
    "위기",
    "중단",
    "hike",
    "tighten",
    "tariff",
    "sanction",
    "war",
    "ban",
    "outflow",
)

_RUMOR_WORDS = (
    "루머",
    "첩보",
    "소문",
    "미확인",
    "익명",
    "전언",
    "카더라",
    "추정",
    "설이",
    "rumor",
    "unconfirmed",
    "reportedly",
    "sources say",
)


def decode_intel_heuristically(
    raw_text: str,
    *,
    intel_id: str,
    published_at: str,
    item_type: IntelType = IntelType.OFFICIAL_REMARK,
    speaker_name: str = "",
    speaker_role: str = "",
    source_name: str = "",
) -> SituationIntelItem:
    """Deterministic Desk 3/4/5 decoder used for offline fallback or instant intake."""
    clean = " ".join(raw_text.strip().split())
    if not clean:
        raise ValidationError("분석할 발언이나 첩보 내용을 입력해 주세요.")

    lower = clean.lower()
    combined_meta = f"{speaker_name} {speaker_role} {source_name} {clean}".lower()

    # Domain detection
    if any(
        k in combined_meta
        for k in ("연준", "금리", "유동성", "통화", "국채", "재무", "fomc", "fed", "rate", "m2", "역레포")
    ):
        domain = IntelDomain.LIQUIDITY
    elif any(
        k in combined_meta
        for k in ("외교", "전쟁", "휴전", "중동", "해협", "정상회담", "지정학", "안보", "러시아", "이란")
    ):
        domain = IntelDomain.DIPLOMACY
    elif any(
        k in combined_meta
        for k in ("관세", "규제", "법안", "승인", "당국", "백악관", "대통령", "행정명령", "sec", "tariff")
    ):
        domain = IntelDomain.POLICY
    else:
        domain = IntelDomain.MARKET

    # Trust Tier classification
    has_rumor_cue = any(k in combined_meta for k in _RUMOR_WORDS)
    if item_type is IntelType.FIELD_INTEL or has_rumor_cue:
        trust_tier = TrustTier.TIER3_RUMOR
    elif item_type is IntelType.OFFICIAL_REMARK and any(
        k in combined_meta
        for k in ("연준", "대통령", "장관", "의장", "이사", "총재", "백악관", "공식", "성명", "연설", "fed")
    ):
        trust_tier = TrustTier.TIER1_OFFICIAL
    elif any(k in combined_meta for k in ("공식", "발표", "보도자료", "연준", "재무부")):
        trust_tier = TrustTier.TIER1_OFFICIAL
    else:
        trust_tier = TrustTier.TIER2_CREDIBLE

    bull_hits = sum(1 for k in _BULL_WORDS if k in lower)
    bear_hits = sum(1 for k in _BEAR_WORDS if k in lower)
    if bull_hits > bear_hits:
        direction = ImpactDirection.BULLISH
        impact_score = min(90, 58 + bull_hits * 10)
    elif bear_hits > bull_hits:
        direction = ImpactDirection.BEARISH
        impact_score = min(92, 60 + bear_hits * 10)
    else:
        direction = ImpactDirection.NEUTRAL
        impact_score = 42

    eff_speaker = speaker_name.strip()
    eff_role = speaker_role.strip()
    if not eff_speaker:
        if item_type is IntelType.OFFICIAL_REMARK:
            eff_speaker = "주요 정책 당국자"
            eff_role = eff_role or "통화·경제 정책 라인"
        elif item_type is IntelType.FIELD_INTEL:
            eff_speaker = "현장 정보원"
            eff_role = eff_role or "시장 비공식 동향"
        else:
            eff_speaker = "글로벌 경제 속보"
            eff_role = eff_role or DOMAIN_LABELS[domain]

    eff_source = source_name.strip() or (
        "상황실 직접 접수 (공식 발언)"
        if trust_tier is TrustTier.TIER1_OFFICIAL
        else "상황실 현장 첩보망"
        if trust_tier is TrustTier.TIER3_RUMOR
        else "상황실 입수 보도"
    )

    surface = clean if len(clean) <= 130 else clean[:127] + "..."

    if trust_tier is TrustTier.TIER3_RUMOR:
        hidden_context = (
            "공식 문서나 당국 확인을 거치지 않은 미확인 첩보입니다. 실제 호가창에서 2배 이상의 이상 거래량이 "
            "동시에 발생하는지 대조하기 전까지 단독 행동 근거로 삼지 않고 격리 감시합니다."
        )
    elif direction is ImpactDirection.BULLISH:
        hidden_context = (
            "표면적인 표현 너머로 시장 충격을 완화하고 유동성 여건을 우호적으로 유지하려는 정책적 의도가 읽힙니다. "
            "실제 매수 거래량이 뒷받침될 경우 위험자산 하방 경직성을 높이는 요인입니다."
        )
    elif direction is ImpactDirection.BEARISH:
        hidden_context = (
            "물가·규제 또는 대외 불확실성에 대한 경계심을 시장에 미리 주입해 과열 기대를 누르려는 신호입니다. "
            "단기 차익 실현 매물의 빌미가 될 수 있어 핵심 지지선 방어 확인이 필요합니다."
        )
    else:
        hidden_context = (
            "기존 정책 입장을 재확인하며 시장의 과도한 선제 해석을 경계하는 원론적 발언입니다. "
            "단독으로 추세를 바꾸기보다 향후 발표될 실제 지표와 수급 방향에 무게가 실립니다."
        )

    return SituationIntelItem(
        intel_id=intel_id,
        item_type=item_type,
        domain=domain,
        trust_tier=trust_tier,
        direction=direction,
        impact_score=impact_score,
        speaker_name=eff_speaker,
        speaker_role=eff_role,
        source_name=eff_source,
        published_at=published_at,
        surface_summary=surface,
        hidden_context=hidden_context,
        is_example=False,
    )


def answer_vip_question_deterministically(
    question: str,
    brief: PresidentDailyBrief,
    items: Sequence[SituationIntelItem],
) -> str:
    """Offline Chief-of-Staff synthesis when external AI gateway is not configured."""
    q_clean = question.strip()
    official_cnt = sum(
        1
        for it in items
        if it.item_type is IntelType.OFFICIAL_REMARK and it.trust_tier is not TrustTier.TIER3_RUMOR
    )
    rumor_cnt = brief.desk5.quarantined_rumor_count
    top_scenario = max(brief.scenarios, key=lambda s: s.probability_pct)

    lines = [
        f"질문하신 '{q_clean}' 사안에 대해 6개 전담 부서 보고를 종합해 보고드립니다.",
        f"현재 {brief.symbol}({brief.timeframe}) 경계 태세는 '{brief.posture_label}'이며, "
        f"미래 전개 확률은 상승 {brief.up_prob_pct}%, 횡보 {brief.flat_prob_pct}%, 하락 {brief.down_prob_pct}%로 산출되었습니다.",
        f"제1·2본부 감시 결과 차트는 '{brief.desk1.trend_label}'({brief.desk1.rsi_label}) 상태이고 "
        f"자금 흐름은 '{brief.desk2.flow_bias_label}'(이상 징후 경보: {brief.desk2.alert_level})을 보이고 있습니다.",
        f"제3·4·5본부 대조 결과 검증된 공직자 발언 {official_cnt}건과 공개 소식을 반영하고 미확인 첩보 {rumor_cnt}건은 격리했으며, "
        f"교차검증 판정은 '{brief.desk5.pattern_title}'입니다.",
        f"가장 확률이 높은 경로는 '{top_scenario.title}'({top_scenario.probability_pct}%)이나, "
        f"제6본부 레드팀 권고에 따라 {brief.desk6.invalidation_rule}",
    ]
    return " ".join(lines)

