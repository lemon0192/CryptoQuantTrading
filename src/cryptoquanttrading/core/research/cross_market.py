"""Phase 13 Cross-Market Cross-Refinement Engine (Pure `core/` domain).

Implements:
  - BTC–Nasdaq (QQQ) coupling regime & Cross-Check #13 (동조 붕괴)
  - Cross-Check #11: US10Y Rate + DXY Dollar Headwind confirmation (금리·달러 역풍)
  - Kimchi Premium (김치 프리미엄) calculation & overheat/discount signal
  - Top-3 VIP Agenda synthesis for the Situation Room Executive Brief
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from math import sqrt

from cryptoquanttrading.core.markets.time_sync import align_cross_market_series
from cryptoquanttrading.domain.models import Candle

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class CouplingAssessment:
    """BTC–Nasdaq (QQQ) coupling state & Cross-Check #13 breakdown detection."""

    regime: str  # coupled_risk_on | coupled_risk_off | decoupled_warning | neutral_mixed
    regime_label: str
    correlation: float
    btc_change_pct: float
    qqq_change_pct: float
    breakdown_detected: bool
    summary_line: str

    def as_dict(self) -> dict[str, object]:
        return {
            "regime": self.regime,
            "regime_label": self.regime_label,
            "correlation": round(self.correlation, 2),
            "btc_change_pct": round(self.btc_change_pct, 2),
            "qqq_change_pct": round(self.qqq_change_pct, 2),
            "breakdown_detected": self.breakdown_detected,
            "summary_line": self.summary_line,
        }


@dataclass(frozen=True, slots=True)
class MacroHeadwindAssessment:
    """Cross-Check #11: US10Y yield + DXY dollar simultaneous headwind."""

    headwind_active: bool
    us10y_level: float | None
    us10y_change_bp: float
    dxy_level: float | None
    dxy_change_pct: float
    status_label: str
    summary_line: str

    def as_dict(self) -> dict[str, object]:
        return {
            "headwind_active": self.headwind_active,
            "us10y_level": round(self.us10y_level, 2) if self.us10y_level is not None else None,
            "us10y_change_bp": round(self.us10y_change_bp, 1),
            "dxy_level": round(self.dxy_level, 2) if self.dxy_level is not None else None,
            "dxy_change_pct": round(self.dxy_change_pct, 2),
            "status_label": self.status_label,
            "summary_line": self.summary_line,
        }


@dataclass(frozen=True, slots=True)
class KimchiPremiumSnapshot:
    """Korea-Global BTC price spread (김치 프리미엄)."""

    premium_pct: Decimal | None
    status_label: str
    tone: str  # warn | bull | neutral
    summary_line: str

    def as_dict(self) -> dict[str, object]:
        return {
            "premium_pct": float(round(self.premium_pct, 2)) if self.premium_pct is not None else None,
            "status_label": self.status_label,
            "tone": self.tone,
            "summary_line": self.summary_line,
        }


@dataclass(frozen=True, slots=True)
class VipAgendaItem:
    """Single VIP agenda card item (3 per Executive Brief)."""

    agenda_id: str
    tag: str
    title: str
    detail: str
    tone: str  # bull | warn | bear | neutral

    def as_dict(self) -> dict[str, object]:
        return {
            "agenda_id": self.agenda_id,
            "tag": self.tag,
            "title": self.title,
            "detail": self.detail,
            "tone": self.tone,
        }


@dataclass(frozen=True, slots=True)
class CrossMarketReport:
    """Combined Phase 13 cross-market intelligence report."""

    coupling: CouplingAssessment
    headwind: MacroHeadwindAssessment
    kimchi_premium: KimchiPremiumSnapshot
    vip_agendas: tuple[VipAgendaItem, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "coupling": self.coupling.as_dict(),
            "headwind": self.headwind.as_dict(),
            "kimchi_premium": self.kimchi_premium.as_dict(),
            "vip_agendas": [a.as_dict() for a in self.vip_agendas],
        }


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 3 or len(ys) != n:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    den_x = sqrt(sum((x - mx) ** 2 for x in xs))
    den_y = sqrt(sum((y - my) ** 2 for y in ys))
    if den_x == 0.0 or den_y == 0.0:
        return 0.0
    return max(-1.0, min(1.0, num / (den_x * den_y)))


def analyze_btc_nasdaq_coupling(
    btc_candles: Sequence[Candle],
    qqq_candles: Sequence[Candle],
    *,
    as_of_utc: datetime | None = None,
) -> CouplingAssessment:
    """Evaluate BTC–QQQ alignment at common UTC anchors without future leakage."""
    now_utc = (
        as_of_utc.astimezone(UTC)
        if as_of_utc is not None and as_of_utc.tzinfo
        else (as_of_utc.replace(tzinfo=UTC) if as_of_utc is not None else datetime.now(tz=UTC))
    )
    btc_known = [c for c in sorted(btc_candles, key=lambda x: x.known_at) if c.known_at <= now_utc]
    qqq_known = [c for c in sorted(qqq_candles, key=lambda x: x.known_at) if c.known_at <= now_utc]
    if len(btc_known) < 4 or len(qqq_known) < 4:
        return CouplingAssessment(
            regime="neutral_mixed",
            regime_label="표본 축적 중",
            correlation=0.0,
            btc_change_pct=0.0,
            qqq_change_pct=0.0,
            breakdown_detected=False,
            summary_line="BTC와 나스닥(QQQ) 공통 시점 비교 표본을 모으고 있습니다.",
        )

    anchors = [c.known_at for c in qqq_known[-24:]]
    aligned = align_cross_market_series({"BTCUSDT": btc_known, "QQQ": qqq_known}, anchors)
    if len(aligned) < 4:
        btc_ret = float((btc_known[-1].close - btc_known[-2].close) / btc_known[-2].close * _HUNDRED) if btc_known[-2].close > _ZERO else 0.0
        qqq_ret = float((qqq_known[-1].close - qqq_known[-2].close) / qqq_known[-2].close * _HUNDRED) if qqq_known[-2].close > _ZERO else 0.0
        corr = 0.0
    else:
        btc_rets: list[float] = []
        qqq_rets: list[float] = []
        for idx in range(1, len(aligned)):
            b_prev = aligned[idx - 1].candles_by_symbol["BTCUSDT"].close
            b_curr = aligned[idx].candles_by_symbol["BTCUSDT"].close
            q_prev = aligned[idx - 1].candles_by_symbol["QQQ"].close
            q_curr = aligned[idx].candles_by_symbol["QQQ"].close
            if b_prev > _ZERO and q_prev > _ZERO:
                btc_rets.append(float((b_curr - b_prev) / b_prev * _HUNDRED))
                qqq_rets.append(float((q_curr - q_prev) / q_prev * _HUNDRED))
        btc_ret = btc_rets[-1] if btc_rets else 0.0
        qqq_ret = qqq_rets[-1] if qqq_rets else 0.0
        corr = _pearson(btc_rets, qqq_rets)

    sharp_divergence = (
        (btc_ret >= 1.2 and qqq_ret <= -0.8)
        or (btc_ret <= -1.2 and qqq_ret >= 0.8)
    )
    breakdown = sharp_divergence or corr < -0.2

    if breakdown:
        return CouplingAssessment(
            regime="decoupled_warning",
            regime_label="⑬ 동조 붕괴 경보",
            correlation=corr,
            btc_change_pct=btc_ret,
            qqq_change_pct=qqq_ret,
            breakdown_detected=True,
            summary_line=(
                f"비트코인({btc_ret:+.1f}%)과 나스닥({qqq_ret:+.1f}%)이 엇갈려 위험자산 동조가 일시 이탈했습니다."
            ),
        )
    if corr >= 0.35 and btc_ret >= 0 and qqq_ret >= 0:
        return CouplingAssessment(
            regime="coupled_risk_on",
            regime_label="동반 위험선호",
            correlation=corr,
            btc_change_pct=btc_ret,
            qqq_change_pct=qqq_ret,
            breakdown_detected=False,
            summary_line=f"비트코인과 나스닥이 같은 방향(상관계수 {corr:.2f})으로 위험선호 흐름을 타고 있습니다.",
        )
    if corr >= 0.35 and btc_ret < 0 and qqq_ret < 0:
        return CouplingAssessment(
            regime="coupled_risk_off",
            regime_label="동반 위험회피",
            correlation=corr,
            btc_change_pct=btc_ret,
            qqq_change_pct=qqq_ret,
            breakdown_detected=False,
            summary_line=f"비트코인과 나스닥이 동반 조정(상관계수 {corr:.2f})을 받아 거시 압력이 공유되고 있습니다.",
        )
    return CouplingAssessment(
        regime="neutral_mixed",
        regime_label="약한 동조 · 혼조",
        correlation=corr,
        btc_change_pct=btc_ret,
        qqq_change_pct=qqq_ret,
        breakdown_detected=False,
        summary_line=f"BTC({btc_ret:+.1f}%)·나스닥({qqq_ret:+.1f}%) 간 강한 쏠림 없이 각자 재료에 반응 중입니다.",
    )


def analyze_rate_dollar_headwind(
    us10y_candles: Sequence[Candle],
    dxy_candles: Sequence[Candle],
    *,
    as_of_utc: datetime | None = None,
) -> MacroHeadwindAssessment:
    """Cross-Check #11: Detect simultaneous US10Y yield spike + DXY rally headwind."""
    now_utc = (
        as_of_utc.astimezone(UTC)
        if as_of_utc is not None and as_of_utc.tzinfo
        else (as_of_utc.replace(tzinfo=UTC) if as_of_utc is not None else datetime.now(tz=UTC))
    )
    y_bars = [c for c in sorted(us10y_candles, key=lambda x: x.open_time) if c.known_at <= now_utc]
    d_bars = [c for c in sorted(dxy_candles, key=lambda x: x.open_time) if c.known_at <= now_utc]

    y_lvl = float(y_bars[-1].close) if y_bars else None
    d_lvl = float(d_bars[-1].close) if d_bars else None
    y_bp = float((y_bars[-1].close - y_bars[-2].close) * _HUNDRED) if len(y_bars) >= 2 else 0.0
    d_pct = (
        float((d_bars[-1].close - d_bars[-2].close) / d_bars[-2].close * _HUNDRED)
        if len(d_bars) >= 2 and d_bars[-2].close > _ZERO
        else 0.0
    )

    headwind = y_bp >= 4.0 and d_pct >= 0.25
    if headwind:
        return MacroHeadwindAssessment(
            headwind_active=True,
            us10y_level=y_lvl,
            us10y_change_bp=y_bp,
            dxy_level=d_lvl,
            dxy_change_pct=d_pct,
            status_label="⑪ 금리·달러 역풍 경계",
            summary_line=(
                f"미국 10년물 금리(+{y_bp:.0f}bp)와 달러지수(+{d_pct:.2f}%)가 동시에 올라 유동성 역풍이 불고 있습니다."
            ),
        )
    if y_bp <= -4.0 and d_pct <= -0.25:
        return MacroHeadwindAssessment(
            headwind_active=False,
            us10y_level=y_lvl,
            us10y_change_bp=y_bp,
            dxy_level=d_lvl,
            dxy_change_pct=d_pct,
            status_label="금리·달러 완화 순풍",
            summary_line="금리와 달러가 동반 진정되어 위험자산 유동성 환경에 우호적입니다.",
        )
    return MacroHeadwindAssessment(
        headwind_active=False,
        us10y_level=y_lvl,
        us10y_change_bp=y_bp,
        dxy_level=d_lvl,
        dxy_change_pct=d_pct,
        status_label="거시 압력 보통",
        summary_line="미 국채 금리와 달러 환율 모두 위험자산에 급격한 유동성 충격을 주지 않고 있습니다.",
    )


def compute_kimchi_premium(
    btc_krw_price: Decimal | None,
    btc_usd_price: Decimal | None,
    usdkrw_rate: Decimal | None,
) -> KimchiPremiumSnapshot:
    """Compute Korea-Global BTC price spread (`김치 프리미엄`)."""
    if (
        btc_krw_price is None
        or btc_usd_price is None
        or usdkrw_rate is None
        or btc_usd_price <= _ZERO
        or usdkrw_rate <= _ZERO
    ):
        return KimchiPremiumSnapshot(
            premium_pct=None,
            status_label="계산 대기",
            tone="neutral",
            summary_line="국내·해외 BTC 가격과 원/달러 환율 동기화 후 김치 프리미엄을 계산합니다.",
        )
    global_krw = btc_usd_price * usdkrw_rate
    prem = (btc_krw_price / global_krw - Decimal("1")) * _HUNDRED
    if prem >= Decimal("3.0"):
        return KimchiPremiumSnapshot(
            premium_pct=prem,
            status_label=f"김프 과열 (+{prem:.1f}%)",
            tone="warn",
            summary_line=f"국내 가격이 해외보다 {prem:.1f}% 높아 단기 과열 및 차익 매도 유입에 유의해야 합니다.",
        )
    if prem <= Decimal("-1.0"):
        return KimchiPremiumSnapshot(
            premium_pct=prem,
            status_label=f"역프리미엄 ({prem:.1f}%)",
            tone="bull",
            summary_line=f"국내 가격이 해외보다 {abs(prem):.1f}% 낮아 국내 수급 위축이 과도한 구간입니다.",
        )
    return KimchiPremiumSnapshot(
        premium_pct=prem,
        status_label=f"김프 정상 ({prem:+.1f}%)",
        tone="neutral",
        summary_line=f"국내외 가격 차가 {prem:+.1f}%로 정상 범위에서 안정적으로 움직이고 있습니다.",
    )


def build_cross_market_report(
    *,
    btc_candles: Sequence[Candle],
    qqq_candles: Sequence[Candle],
    us10y_candles: Sequence[Candle],
    dxy_candles: Sequence[Candle],
    btc_krw_price: Decimal | None = None,
    btc_usd_price: Decimal | None = None,
    usdkrw_rate: Decimal | None = None,
    event_standby_label: str = "48시간 내 주요 거시 이벤트 없음",
    event_is_standby: bool = False,
    as_of_utc: datetime | None = None,
) -> CrossMarketReport:
    """Synthesize Cross-Market checks + Top-3 VIP Agenda items."""
    coupling = analyze_btc_nasdaq_coupling(btc_candles, qqq_candles, as_of_utc=as_of_utc)
    headwind = analyze_rate_dollar_headwind(us10y_candles, dxy_candles, as_of_utc=as_of_utc)
    kimchi = compute_kimchi_premium(btc_krw_price, btc_usd_price, usdkrw_rate)

    agendas = (
        VipAgendaItem(
            agenda_id="agenda_coupling",
            tag="크로스마켓 · ⑬",
            title=coupling.regime_label,
            detail=coupling.summary_line,
            tone="warn" if coupling.breakdown_detected else "bull" if coupling.regime == "coupled_risk_on" else "neutral",
        ),
        VipAgendaItem(
            agenda_id="agenda_macro",
            tag="거시 유동성 · ⑪",
            title=headwind.status_label,
            detail=f"{headwind.summary_line} ({kimchi.status_label})",
            tone="warn" if headwind.headwind_active else "bull" if "순풍" in headwind.status_label else "neutral",
        ),
        VipAgendaItem(
            agenda_id="agenda_event",
            tag="48시간 일정",
            title="이벤트 대기 경계" if event_is_standby else "일정 평온",
            detail=event_standby_label,
            tone="warn" if event_is_standby else "neutral",
        ),
    )
    return CrossMarketReport(
        coupling=coupling,
        headwind=headwind,
        kimchi_premium=kimchi,
        vip_agendas=agendas,
    )
