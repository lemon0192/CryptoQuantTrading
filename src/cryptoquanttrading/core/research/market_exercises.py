"""Isolated market hypotheses and deterministic minutes. No I/O or portfolio inputs."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from cryptoquanttrading.core.markets.events import evaluate_event_standby
from cryptoquanttrading.core.markets.sessions import evaluate_market_session
from cryptoquanttrading.core.research.situation_room import (
    BriefingWeights,
    ImpactDirection,
    IntelDomain,
    IntelType,
    PresidentDailyBrief,
    SituationIntelItem,
    TrustTier,
    _parse_intel_published_at,
    compile_president_daily_brief,
)
from cryptoquanttrading.domain.instruments import InstrumentSpec, MarketTheater
from cryptoquanttrading.domain.models import Candle
from cryptoquanttrading.errors import ValidationError


@dataclass(frozen=True, slots=True)
class ExercisePreset:
    title: str
    channel: str
    desk: IntelType
    domain: IntelDomain
    risk: bool
    check: str


PRESETS = {
    "rates_up": ExercisePreset("미국 기준금리 0.5%p 인상", "할인율과 조달 비용 상승", IntelType.OFFICIAL_REMARK,
                                IntelDomain.LIQUIDITY, True, "미국 2년물 금리와 주요 지수의 마감 방향을 함께 확인하세요."),
    "rates_down": ExercisePreset("미국 기준금리 0.5%p 인하", "조달 비용 완화와 경기 둔화 가능성", IntelType.OFFICIAL_REMARK,
                                  IntelDomain.LIQUIDITY, False, "금리 하락이 경기 위축 우려를 반영하는지도 확인하세요."),
    "dollar_up": ExercisePreset("달러 지수 2% 상승", "달러 강세와 위험자산 자금 이동", IntelType.MARKET_NEWS,
                                 IntelDomain.MARKET, True, "달러 지수와 원·달러 환율이 함께 움직이는지 확인하세요."),
    "volatility_up": ExercisePreset("시장 변동성 급등", "위험 회피와 유동성 저하", IntelType.MARKET_NEWS,
                                     IntelDomain.MARKET, True, "변동성 상승이 마감까지 이어지는지 거래량과 함께 확인하세요."),
}

_ASSET_PATH = {
    MarketTheater.KR_EQUITY: "외국인 자금 흐름과 원·달러 환율의 반응을 살펴보세요.",
    MarketTheater.US_EQUITY: "할인율 변화에 민감한 업종이 지수와 다른 방향을 보이는지 살펴보세요.",
    MarketTheater.CRYPTO: "달러 유동성과 거래량이 같은 방향으로 움직이는지 살펴보세요.",
    MarketTheater.MACRO: "관련 금리·환율의 다음 관측에서 가정의 방향과 일치하는지 살펴보세요.",
}


def exposure_note(preset: str, theater: MarketTheater) -> str:
    base = PRESETS[preset]
    return f"{base.channel} 가정이에요. {_ASSET_PATH[theater]}"


def _summary(brief: PresidentDailyBrief) -> dict:
    return {
        "posture": brief.posture_label, "score": float(round(brief.composite_score, 1)),
        "probabilities": {"up": brief.up_prob_pct, "flat": brief.flat_prob_pct, "down": brief.down_prob_pct},
    }


def run_exercise(
    preset: str, *, instrument: InstrumentSpec, timeframe: str, origin: str, at: datetime,
    candles: Sequence[Candle], intel: Sequence[SituationIntelItem], weights: BriefingWeights,
) -> dict:
    if preset not in PRESETS:
        raise ValidationError("목록에 있는 시장 가정을 골라 주세요.")
    assumption = PRESETS[preset]
    completed = [c for c in candles if c.known_at <= at and c.market.symbol == instrument.symbol
                 and c.timeframe.value == timeframe and origin not in {"SEED", "UNAVAILABLE"}]
    saved = [i for i in intel if not i.is_example and (when := _parse_intel_published_at(i.published_at)) and when <= at]
    effect = exposure_note(preset, instrument.theater)
    base = {"preset": preset, "title": assumption.title, "symbol": instrument.symbol, "instrument_label": instrument.display_name_ko,
            "timeframe": timeframe, "created_at": at.isoformat(), "channel": effect, "watch": assumption.check,
            "known_at": max((c.known_at for c in completed), default=at).isoformat() if completed else None}
    if not completed:
        return {**base, "status": "unavailable", "baseline": None, "hypothesis": None, "desks": [],
                "market_note": "확정된 실제 시세가 없어 영향 경로만 보여줘요.", "reversal": assumption.check}

    magnitude = 68 if instrument.theater in (MarketTheater.US_EQUITY, MarketTheater.CRYPTO) else 50
    direction = ImpactDirection.BEARISH if assumption.risk else ImpactDirection.BULLISH
    if instrument.theater is MarketTheater.MACRO:
        direction = ImpactDirection.NEUTRAL  # No blanket equity polarity for yields or FX.
    hypothetical = SituationIntelItem(
        f"hypothesis-{preset}", assumption.desk, assumption.domain, TrustTier.TIER1_OFFICIAL, direction, magnitude,
        "시장 가정", "실험용 입력", "실제 발표 아님", at.isoformat(), assumption.title, assumption.channel,
    )

    def compile_view(items: list[SituationIntelItem]) -> PresidentDailyBrief:
        return compile_president_daily_brief(
            symbol=instrument.symbol, timeframe=timeframe, candles=completed, items=items, weights=weights,
            data_origin=origin, as_of=at, theater=instrument.theater, calendar_code=instrument.calendar_code,
            currency=instrument.currency, session_snapshot=evaluate_market_session(instrument.calendar_code, at),
            widen_scenario_dispersion=evaluate_event_standby(at).widen_scenario_dispersion,
        )

    actual, simulated = compile_view(saved), compile_view([hypothetical, *saved])
    desks = [
        ("차트 감시", actual.desk1.technical_score, simulated.desk1.technical_score, "관측한 가격은 바꾸지 않아요."),
        ("이상 매매", actual.desk2.flow_score, simulated.desk2.flow_score, "관측한 거래량은 바꾸지 않아요."),
        ("공직자 발언", actual.desk5.official_score, simulated.desk5.official_score, "정책 가정이 이 점수에 반영돼요." if assumption.desk is IntelType.OFFICIAL_REMARK else "새 발언은 가정하지 않았어요."),
        ("뉴스·첩보", actual.desk5.intel_score, simulated.desk5.intel_score, "시장 가정이 이 점수에 반영돼요." if assumption.desk is IntelType.MARKET_NEWS else "새 뉴스는 가정하지 않았어요."),
        ("교차 검증", actual.desk5.cross_adjustment, simulated.desk5.cross_adjustment, f"{actual.desk5.alignment_status} → {simulated.desk5.alignment_status}"),
    ]
    return {**base, "status": "ready", "baseline": _summary(actual), "hypothesis": _summary(simulated),
            "desks": [{"name": n, "baseline": float(round(a, 1)), "hypothesis": float(round(b, 1)), "note": note}
                      for n, a, b, note in desks], "market_note": actual.desk1.summary_line,
            "red_team": simulated.desk6.dissent_headline, "reversal": simulated.desk6.invalidation_rule,
            "saved_observations": origin == "SNAPSHOT" or (actual.freshness is not None and actual.freshness.level == "stale")}


def rule_debate(exercise: dict) -> dict[str, str]:
    if exercise["status"] == "ready":
        original = exercise["baseline"]["probabilities"]["up"]
        shocked = exercise["hypothesis"]["probabilities"]["up"]
        probability = f"같은 자료에서 가정을 더하니 규칙 기반 상승 비중은 {original}%에서 {shocked}%로 바뀌었어요."
    else:
        probability = "실제 마감 시세가 없어 가능성만 비교하고 수치는 판단하지 않아요."
    return {
        "bull_1": f"{exercise['market_note']} 가정만으로 관측된 추세가 바뀐 것은 아니에요.",
        "red_1": f"{exercise['channel']} 가격이 바로 반응하지 않더라도 영향이 없다고 단정할 수 없어요.",
        "bull_2": f"레드팀이 짚은 영향 경로는 점검하되, 아직 추세 변화로 볼 증거는 없어요. {probability}",
        "red_2": f"참모가 말한 기존 추세가 유지되더라도 실제 충격의 크기는 이 실험으로 알 수 없어요. {exercise['watch']}",
        "verdict": f"단일 가정만으로 결론을 내리지 않아요. 판단을 다시 볼 조건: {exercise['reversal']}",
    }
