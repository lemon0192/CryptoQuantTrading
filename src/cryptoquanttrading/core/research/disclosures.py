"""Phase 15 pure domain logic: SEC/DART disclosures, KR supply/demand, Cross-Checks 7-12,
and US-overnight -> KR pre-open briefing.

Pure `core/` module: zero network, DB, or UI imports. All timestamps stored in UTC
with explicit `available_at_utc` for zero-lookahead guarantees.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from cryptoquanttrading.core.research.situation_room import (
    Desk1TechnicalReport,
    Desk2AnomalyReport,
    ImpactDirection,
    IntelDomain,
    IntelType,
    SituationIntelItem,
    TrustTier,
)
from cryptoquanttrading.domain import Candle


class DisclosureSource(StrEnum):
    SEC_EDGAR = "sec_edgar"
    DART = "dart"


class DisclosureCategory(StrEnum):
    DILUTION = "dilution"
    INSIDER_SELL = "insider_sell"
    INSIDER_BUY = "insider_buy"
    EARNINGS = "earnings"
    MATERIAL_EVENT = "material_event"


CATEGORY_LABELS_KO: dict[DisclosureCategory, str] = {
    DisclosureCategory.DILUTION: "희석 공시 (유상증자·CB/BW)",
    DisclosureCategory.INSIDER_SELL: "내부자 매도 (임원·대주주)",
    DisclosureCategory.INSIDER_BUY: "내부자 매수 · 자사주 취득",
    DisclosureCategory.EARNINGS: "정기·잠정 실적 공시",
    DisclosureCategory.MATERIAL_EVENT: "주요사항 공시",
}

_DILUTION_KEYWORDS = (
    "유상증자",
    "전환사채",
    "신주인수권부사채",
    "교환사채",
    "제3자배정",
    "주주배정",
    "cb발행",
    "bw발행",
    "convertible note",
    "secondary offering",
    "at-the-market",
    "atm offering",
    "shelf registration",
    "s-3",
)
_INSIDER_SELL_KEYWORDS = (
    "임원 매도",
    "지분 매도",
    "장내매도",
    "대주주 매도",
    "처분",
    "insider sale",
    "form 4 sale",
    "disposition",
    "sold shares",
)
_INSIDER_BUY_KEYWORDS = (
    "자기주식 취득",
    "자사주 매입",
    "자사주 취득",
    "자사주 소각",
    "장내매수",
    "insider purchase",
    "share repurchase",
    "buyback",
)
_EARNINGS_KEYWORDS = (
    "10-q",
    "10-k",
    "분기보고서",
    "반기보고서",
    "사업보고서",
    "잠정실적",
    "영업실적",
    "earnings",
    "quarterly results",
)
_POS_EARNINGS_HINTS = ("호실적", "어닝 서프라이즈", "영업이익 증가", "사상 최대", "beat", "record revenue", "surge")
_NEG_EARNINGS_HINTS = ("어닝 쇼크", "적자 전환", "영업손실", "감소", "miss", "guidance cut", "decline")


def _utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class DisclosureRecord:
    """Normalized Tier-1 official regulatory filing (SEC EDGAR or KR DART)."""

    disclosure_id: str
    symbol: str
    company_name: str
    source: DisclosureSource
    form_type: str
    title: str
    summary: str
    published_at_utc: datetime
    available_at_utc: datetime
    category: DisclosureCategory
    direction: ImpactDirection
    impact_score: int
    is_dilution: bool
    is_insider_sell: bool
    url: str = ""
    is_example: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "disclosure_id": self.disclosure_id,
            "symbol": self.symbol,
            "company_name": self.company_name,
            "source": self.source.value,
            "source_label": "SEC EDGAR" if self.source is DisclosureSource.SEC_EDGAR else "금융감독원 DART",
            "form_type": self.form_type,
            "title": self.title,
            "summary": self.summary,
            "published_at_utc": _utc(self.published_at_utc).isoformat(),
            "available_at_utc": _utc(self.available_at_utc).isoformat(),
            "trust_tier": TrustTier.TIER1_OFFICIAL.value,
            "trust_tier_label": "1급 공식 확인",
            "category": self.category.value,
            "category_label": CATEGORY_LABELS_KO[self.category],
            "direction": self.direction.value,
            "impact_score": self.impact_score,
            "is_dilution": self.is_dilution,
            "is_insider_sell": self.is_insider_sell,
            "url": self.url,
            "is_example": self.is_example,
        }


def classify_disclosure(
    *,
    disclosure_id: str,
    symbol: str,
    company_name: str,
    source: DisclosureSource,
    form_type: str,
    title: str,
    summary: str = "",
    published_at_utc: datetime,
    available_at_utc: datetime | None = None,
    url: str = "",
    is_example: bool = False,
) -> DisclosureRecord:
    """Classify a raw SEC/DART filing into a Tier-1 regulatory signal.

    Invariant: dilution filings (유상증자, CB, BW, secondary offering) always default
    to BEARISH because equity dilution harms existing shareholders unless countered.
    """
    blob = f"{form_type} {title} {summary}".lower()
    pub = _utc(published_at_utc)
    avail = _utc(available_at_utc) if available_at_utc is not None else pub

    if any(k in blob for k in _DILUTION_KEYWORDS):
        category = DisclosureCategory.DILUTION
        direction = ImpactDirection.BEARISH
        score = 84
        is_dilution = True
        is_insider_sell = False
    elif any(k in blob for k in _INSIDER_SELL_KEYWORDS) or ("form 4" in blob and ("sale" in blob or "매도" in blob)):
        category = DisclosureCategory.INSIDER_SELL
        direction = ImpactDirection.BEARISH
        score = 72
        is_dilution = False
        is_insider_sell = True
    elif any(k in blob for k in _INSIDER_BUY_KEYWORDS):
        category = DisclosureCategory.INSIDER_BUY
        direction = ImpactDirection.BULLISH
        score = 74
        is_dilution = False
        is_insider_sell = False
    elif any(k in blob for k in _EARNINGS_KEYWORDS):
        category = DisclosureCategory.EARNINGS
        is_dilution = False
        is_insider_sell = False
        pos = any(k in blob for k in _POS_EARNINGS_HINTS)
        neg = any(k in blob for k in _NEG_EARNINGS_HINTS)
        if pos and not neg:
            direction = ImpactDirection.BULLISH
            score = 76
        elif neg and not pos:
            direction = ImpactDirection.BEARISH
            score = 76
        else:
            direction = ImpactDirection.NEUTRAL
            score = 55
    else:
        category = DisclosureCategory.MATERIAL_EVENT
        is_dilution = False
        is_insider_sell = False
        if any(k in blob for k in ("수주", "계약 체결", "배당 확대", "승인", "partnership", "contract")):
            direction = ImpactDirection.BULLISH
            score = 68
        elif any(k in blob for k in ("소송", "거래정지", "감사의견", "횡령", "조사", "lawsuit", "investigation")):
            direction = ImpactDirection.BEARISH
            score = 78
        else:
            direction = ImpactDirection.NEUTRAL
            score = 50

    return DisclosureRecord(
        disclosure_id=disclosure_id,
        symbol=symbol.strip().upper(),
        company_name=company_name.strip() or symbol.strip().upper(),
        source=source,
        form_type=form_type.strip() or "공시",
        title=title.strip(),
        summary=(summary or title).strip(),
        published_at_utc=pub,
        available_at_utc=avail,
        category=category,
        direction=direction,
        impact_score=score,
        is_dilution=is_dilution,
        is_insider_sell=is_insider_sell,
        url=url,
        is_example=is_example,
    )


def disclosure_to_intel_item(rec: DisclosureRecord) -> SituationIntelItem:
    """Promote a regulatory filing into a Desk 4 / Desk 5 Tier-1 official intel item."""
    if rec.is_dilution:
        hidden = "희석 공시(유상증자·전환사채 등)는 주당 가치 희석 우려로 기본 악재(하락 경계)로 분류합니다."
    elif rec.is_insider_sell:
        hidden = "내부자·주요 주주 매도 공시가 확인되어 호재성 뉴스와의 괴리 여부를 교차 점검해야 합니다."
    elif rec.category is DisclosureCategory.INSIDER_BUY:
        hidden = "자사주 매입·내부자 매수 공시는 경영진의 저평가 인식 신호로 해석됩니다."
    elif rec.category is DisclosureCategory.EARNINGS:
        hidden = "정기·잠정 실적 공시가 시장 기대치와 실제 주가 수급에 반영되는지 확인이 필요합니다."
    else:
        hidden = "공시 원문 기준 1급 공식 사실로 접수되었으며 차트 수급과의 정합성을 점검합니다."

    return SituationIntelItem(
        intel_id=f"disc_{rec.disclosure_id}",
        item_type=IntelType.MARKET_NEWS,
        domain=IntelDomain.MARKET,
        trust_tier=TrustTier.TIER1_OFFICIAL,
        direction=rec.direction,
        impact_score=rec.impact_score,
        speaker_name=rec.company_name,
        speaker_role=f"{rec.form_type} 공시",
        source_name="SEC EDGAR" if rec.source is DisclosureSource.SEC_EDGAR else "금융감독원 DART",
        published_at=rec.published_at_utc.strftime("%Y-%m-%d %H:%M UTC"),
        surface_summary=rec.title,
        hidden_context=hidden,
        is_example=rec.is_example,
    )


@dataclass(frozen=True, slots=True)
class KrInvestorFlowSnapshot:
    """Korea equity investor flow & margin/short telemetry (read-only)."""

    symbol: str
    as_of_utc: datetime
    foreign_net_krw_100m: Decimal  # 외국인 순매수 (억원)
    institution_net_krw_100m: Decimal  # 기관 순매수 (억원)
    retail_net_krw_100m: Decimal  # 개인 순매수 (억원)
    short_ratio_pct: Decimal  # 공매도 거래대금 비중 (%)
    credit_balance_change_pct: Decimal  # 신용잔고 전일비 (%)
    usdkrw_change_pct: Decimal = Decimal("0")  # 원/달러 환율 일간 변화율 (%)
    is_example: bool = False


@dataclass(frozen=True, slots=True)
class KrSupplyReport:
    """Desk 2 Korea equity supply/demand assessment."""

    symbol: str
    regime: str  # twin_buy | fx_foreign_selloff | retail_leverage_warn | balanced
    regime_label: str
    severity: str  # 평온 | 관심 | 주의 | 경계
    score: Decimal  # -100 .. +100
    fx_foreign_outflow_alert: bool
    summary_line: str
    snapshot: KrInvestorFlowSnapshot

    def as_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "regime": self.regime,
            "regime_label": self.regime_label,
            "severity": self.severity,
            "score": float(round(self.score, 1)),
            "fx_foreign_outflow_alert": self.fx_foreign_outflow_alert,
            "summary_line": self.summary_line,
            "foreign_net_krw_100m": float(round(self.snapshot.foreign_net_krw_100m, 1)),
            "institution_net_krw_100m": float(round(self.snapshot.institution_net_krw_100m, 1)),
            "retail_net_krw_100m": float(round(self.snapshot.retail_net_krw_100m, 1)),
            "short_ratio_pct": float(round(self.snapshot.short_ratio_pct, 2)),
            "credit_balance_change_pct": float(round(self.snapshot.credit_balance_change_pct, 2)),
            "usdkrw_change_pct": float(round(self.snapshot.usdkrw_change_pct, 2)),
            "is_example": self.snapshot.is_example,
        }


def analyze_kr_supply_demand(snap: KrInvestorFlowSnapshot) -> KrSupplyReport:
    """Evaluate foreign/institution/retail flow, short/credit stress, and FX coupling."""
    fx_outflow = (
        snap.usdkrw_change_pct >= Decimal("0.5")
        and snap.foreign_net_krw_100m <= Decimal("-500")
    )
    twin_buy = (
        snap.foreign_net_krw_100m >= Decimal("300")
        and snap.institution_net_krw_100m >= Decimal("200")
    )
    overheated_retail = (
        snap.retail_net_krw_100m >= Decimal("500")
        and (snap.credit_balance_change_pct >= Decimal("1.5") or snap.short_ratio_pct >= Decimal("8.0"))
        and snap.foreign_net_krw_100m < Decimal("0")
    )

    if fx_outflow:
        return KrSupplyReport(
            symbol=snap.symbol,
            regime="fx_foreign_selloff",
            regime_label="환율 급등 · 외국인 동반 순매도 경보",
            severity="경계",
            score=Decimal("-38"),
            fx_foreign_outflow_alert=True,
            summary_line=(
                f"원/달러 환율 {snap.usdkrw_change_pct:+.2f}% 상승과 함께 외국인 "
                f"{snap.foreign_net_krw_100m:+.0f}억 순매도가 출회되고 있습니다."
            ),
            snapshot=snap,
        )
    if twin_buy:
        return KrSupplyReport(
            symbol=snap.symbol,
            regime="twin_buy",
            regime_label="외국인 · 기관 쌍끌이 매수",
            severity="주의",
            score=Decimal("32"),
            fx_foreign_outflow_alert=False,
            summary_line=(
                f"외국인({snap.foreign_net_krw_100m:+.0f}억)과 기관({snap.institution_net_krw_100m:+.0f}억)이 "
                "동반 순매수하며 수급을 받치고 있습니다."
            ),
            snapshot=snap,
        )
    if overheated_retail:
        return KrSupplyReport(
            symbol=snap.symbol,
            regime="retail_leverage_warn",
            regime_label="개인 신용·공매도 부담 경계",
            severity="주의",
            score=Decimal("-22"),
            fx_foreign_outflow_alert=False,
            summary_line=(
                f"개인 순매수({snap.retail_net_krw_100m:+.0f}억) 속 신용잔고({snap.credit_balance_change_pct:+.2f}%)·"
                f"공매도 비중({snap.short_ratio_pct:.1f}%) 부담이 커졌습니다."
            ),
            snapshot=snap,
        )
    return KrSupplyReport(
        symbol=snap.symbol,
        regime="balanced",
        regime_label="수급 균형 · 특이 쏠림 없음",
        severity="평온",
        score=Decimal("0"),
        fx_foreign_outflow_alert=False,
        summary_line=(
            f"외국인 {snap.foreign_net_krw_100m:+.0f}억 · 기관 {snap.institution_net_krw_100m:+.0f}억 · "
            f"개인 {snap.retail_net_krw_100m:+.0f}억으로 수급이 균형권입니다."
        ),
        snapshot=snap,
    )


@dataclass(frozen=True, slots=True)
class CrossCheckFinding:
    """Individual cross-verification rule output for patterns 7-12."""

    code: str  # ⑦..⑫
    key: str
    title: str
    triggered: bool
    tone: str  # bull | warn | bear | neutral
    detail: str

    def as_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "key": self.key,
            "title": self.title,
            "triggered": self.triggered,
            "tone": self.tone,
            "detail": self.detail,
        }


def evaluate_cross_checks_7_to_12(
    *,
    desk1: Desk1TechnicalReport,
    desk2: Desk2AnomalyReport,
    intel_items: Sequence[SituationIntelItem] = (),
    disclosures: Sequence[DisclosureRecord] = (),
    candles: Sequence[Candle] = (),
    rate_dollar_headwind: bool = False,
    index_return_pct: Decimal | None = None,
    kr_supply: KrSupplyReport | None = None,
) -> tuple[CrossCheckFinding, ...]:
    """Evaluate Phase 15 Cross-Verification Patterns ⑦ through ⑫."""
    has_pos_earnings = any(
        d.category is DisclosureCategory.EARNINGS and d.direction is ImpactDirection.BULLISH
        for d in disclosures
    )
    has_insider_sell = any(d.is_insider_sell for d in disclosures)
    has_dilution = any(d.is_dilution for d in disclosures)
    has_bull_narrative = any(
        it.trust_tier is not TrustTier.TIER3_RUMOR and it.direction is ImpactDirection.BULLISH
        for it in intel_items
    )

    # ⑦ 실적 괴리: 호실적 공시에도 주가·수급이 약세
    earnings_divergence = has_pos_earnings and (
        desk1.price_change_pct <= Decimal("-1.0") or desk2.flow_score <= Decimal("-15")
    )
    f7 = CrossCheckFinding(
        code="⑦",
        key="earnings_divergence",
        title="실적 괴리",
        triggered=earnings_divergence,
        tone="warn" if earnings_divergence else "neutral",
        detail=(
            "호실적 공시에도 차익 매물·하락 수급이 출회되어 재료 소멸 위험이 감지됩니다."
            if earnings_divergence
            else "호실적과 수급 간 뚜렷한 역방향 괴리는 없습니다."
        ),
    )

    # ⑧ 갭 방어 실패: 시가 갭 상승 후 종가가 시가 아래로 밀리고 거래대금 부담
    gap_fail = False
    ordered = sorted(candles, key=lambda c: c.open_time)
    if len(ordered) >= 2:
        prev, last = ordered[-2], ordered[-1]
        if prev.close > 0:
            open_gap_pct = ((last.open - prev.close) / prev.close) * Decimal("100")
            if open_gap_pct >= Decimal("1.0") and last.close < last.open and last.close <= prev.close:
                gap_fail = True
    f8 = CrossCheckFinding(
        code="⑧",
        key="gap_defense_failure",
        title="갭 방어 실패",
        triggered=gap_fail,
        tone="bear" if gap_fail else "neutral",
        detail=(
            "장초 갭 상승분을 지키지 못하고 직전 종가 이하로 되밀려 추격 매수 함정이 발생했습니다."
            if gap_fail
            else "직전 봉 대비 갭 상승 이탈 패턴이 포착되지 않았습니다."
        ),
    )

    # ⑨ 내부자 매도 + 호재
    insider_vs_hype = has_insider_sell and has_bull_narrative
    f9 = CrossCheckFinding(
        code="⑨",
        key="insider_sell_with_bull_news",
        title="내부자 매도 + 호재",
        triggered=insider_vs_hype,
        tone="warn" if insider_vs_hype else "neutral",
        detail=(
            "외부 호재성 보도·발언이 확산되는 가운데 내부자 매도 공시가 동시에 포착되었습니다."
            if insider_vs_hype
            else "호재 국면과 겹친 내부자 매도 공시는 확인되지 않았습니다."
        ),
    )

    # ⑩ 지수만 강한 장: 지수는 +0.8% 이상인데 개별 종목 수익률·외국인 수급이 부진
    index_only = (
        index_return_pct is not None
        and index_return_pct >= Decimal("0.8")
        and (
            desk1.price_change_pct <= Decimal("-0.3")
            or (kr_supply is not None and kr_supply.snapshot.foreign_net_krw_100m < Decimal("-200"))
        )
    )
    f10 = CrossCheckFinding(
        code="⑩",
        key="narrow_index_breadth",
        title="지수만 강한 장",
        triggered=index_only,
        tone="warn" if index_only else "neutral",
        detail=(
            f"대표 지수({index_return_pct:+.2f}%) 상승에도 개별 종목·체결 수급({desk1.price_change_pct:+.2f}%)이 따라오지 못합니다."
            if index_only and index_return_pct is not None
            else "지수와 개별 종목 수급 간 체감 온도 괴리가 크지 않습니다."
        ),
    )

    # ⑪ 금리 역풍 랠리: 미10년물·달러 역풍 속 위험자산 상승
    rate_headwind_rally = rate_dollar_headwind and desk1.price_change_pct >= Decimal("0.8")
    f11 = CrossCheckFinding(
        code="⑪",
        key="rate_headwind_rally",
        title="금리 역풍 랠리",
        triggered=rate_headwind_rally,
        tone="warn" if rate_headwind_rally else "neutral",
        detail=(
            "미 국채 금리·달러 강세 역풍을 거스른 상승이어서 지속 여부에 보수적 점검이 필요합니다."
            if rate_headwind_rally
            else "금리·달러 역풍과 역행하는 과열 랠리 신호는 없습니다."
        ),
    )

    # ⑫ 희석 공시 충격
    f12 = CrossCheckFinding(
        code="⑫",
        key="dilution_shock",
        title="희석 공시 충격",
        triggered=has_dilution,
        tone="bear" if has_dilution else "neutral",
        detail=(
            "유상증자·전환사채 등 지분 희석 공시가 확인되어 기본 악재 경계 태세가 적용되었습니다."
            if has_dilution
            else "유상증자·전환사채 등 희석성 공시는 접수되지 않았습니다."
        ),
    )

    return (f7, f8, f9, f10, f11, f12)


@dataclass(frozen=True, slots=True)
class UsToKrPreOpenBrief:
    """Morning handover brief translating US overnight close to KR pre-open posture."""

    headline: str
    us_session_summary: str
    kr_outlook_tone: str  # bull | warn | bear | neutral
    key_watchpoints: tuple[str, ...]
    generated_at_utc: datetime

    def as_dict(self) -> dict[str, object]:
        return {
            "headline": self.headline,
            "us_session_summary": self.us_session_summary,
            "kr_outlook_tone": self.kr_outlook_tone,
            "key_watchpoints": list(self.key_watchpoints),
            "generated_at_utc": _utc(self.generated_at_utc).isoformat(),
        }


def build_us_to_kr_preopen_brief(
    *,
    qqq_candles: Sequence[Candle],
    usdkrw_candles: Sequence[Candle],
    rate_dollar_headwind: bool,
    kr_supply: KrSupplyReport | None = None,
    disclosures: Sequence[DisclosureRecord] = (),
    as_of_utc: datetime | None = None,
) -> UsToKrPreOpenBrief:
    """Compile overnight US close + FX + DART disclosures into KR pre-open brief."""
    ref = _utc(as_of_utc) if as_of_utc is not None else datetime.now(tz=UTC)
    qqq_sorted = sorted(qqq_candles, key=lambda c: c.open_time)
    fx_sorted = sorted(usdkrw_candles, key=lambda c: c.open_time)

    qqq_ret = Decimal("0")
    if len(qqq_sorted) >= 2 and qqq_sorted[-2].close > 0:
        qqq_ret = ((qqq_sorted[-1].close - qqq_sorted[-2].close) / qqq_sorted[-2].close) * Decimal("100")

    fx_ret = Decimal("0")
    fx_px = Decimal("0")
    if len(fx_sorted) >= 2 and fx_sorted[-2].close > 0:
        fx_px = fx_sorted[-1].close
        fx_ret = ((fx_px - fx_sorted[-2].close) / fx_sorted[-2].close) * Decimal("100")
    elif fx_sorted:
        fx_px = fx_sorted[-1].close

    kr_dilutions = [d for d in disclosures if d.source is DisclosureSource.DART and d.is_dilution]

    watchpoints: list[str] = []
    if qqq_ret >= Decimal("0.8") and not rate_dollar_headwind:
        tone = "bull"
        headline = f"미국 밤장 강세({qqq_ret:+.2f}%) · 한국 반도체·대형주 우호적 개장 기대"
    elif kr_dilutions or (rate_dollar_headwind and qqq_ret <= Decimal("-0.5")):
        tone = "bear"
        headline = "미국 금리·증시 부담 및 공시 변수로 한국 장초 방어적 출발 예상"
    elif rate_dollar_headwind or fx_ret >= Decimal("0.4"):
        tone = "warn"
        headline = f"나스닥({qqq_ret:+.2f}%) 대비 환율·금리 역풍으로 장초 수급 확인 필요"
    else:
        tone = "neutral"
        headline = f"미국 밤장 혼조({qqq_ret:+.2f}%) · 한국 장초 외국인 현선물 수급 관망"

    fx_str = f"{fx_px:,.1f}원({fx_ret:+.2f}%)" if fx_px > 0 else "기준 환율 대기"
    us_summary = f"미 기술주(QQQ) {qqq_ret:+.2f}% 마감 · 원/달러 {fx_str} · 금리/달러 {'역풍 경계' if rate_dollar_headwind else '중립'}"

    watchpoints.append(
        f"장 시작 30분 외국인 순매수 방향 확인 ({kr_supply.regime_label if kr_supply else '수급 데이터 대기'})"
    )
    if kr_dilutions:
        watchpoints.append(f"DART 희석 공시({kr_dilutions[0].company_name} · {kr_dilutions[0].form_type}) 장초 매물 소화 점검")
    else:
        watchpoints.append("미국 반도체·기술주 야간 흐름의 국내 대형주 시가 갭 유지 여부 점검")
    if fx_ret >= Decimal("0.4"):
        watchpoints.append("원/달러 환율 상승 압력이 외국인 현물 매도로 번지는지 경계")
    else:
        watchpoints.append("환율 안정 구간에서 기관·외국인 동반 수급 유입 여부 확인")

    return UsToKrPreOpenBrief(
        headline=headline,
        us_session_summary=us_summary,
        kr_outlook_tone=tone,
        key_watchpoints=tuple(watchpoints[:3]),
        generated_at_utc=ref,
    )
