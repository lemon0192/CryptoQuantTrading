"""Phase 14 Inspectorate (감찰관실): immutable forecast ledger, zero-leakage Brier grading,
monthly audit report, desk scorecards, and VIP-gated weight adjustment proposals.

Pure `core/` module: zero UI, web, DB, or network imports.
Reuses `_multiclass_brier` from `core/analytics/forecasts.py` and `canonical_sha256`
from `core/research/experiments.py`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from cryptoquanttrading.core.analytics.forecasts import _multiclass_brier
from cryptoquanttrading.core.markets.sessions import TZ_NY, TZ_SEOUL, session_open_close_utc
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.domain.instruments import CalendarCode, MarketTheater
from cryptoquanttrading.domain.models import Candle, Timeframe
from cryptoquanttrading.errors import SimulationError, ValidationError

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_UNIFORM_BRIER = Decimal("2") / Decimal("3")  # 3-class uniform [1/3, 1/3, 1/3] Brier score = 0.6667
MIN_PATTERN_SAMPLE_THRESHOLD = 20
_EQUITY_CALENDARS = {
    MarketTheater.KR_EQUITY.value: (CalendarCode.KR_EQUITY, TZ_SEOUL),
    MarketTheater.US_EQUITY.value: (CalendarCode.US_EQUITY, TZ_NY),
}

DESK_LABELS_KO: dict[str, str] = {
    "chart": "제1본부 · 기술·차트",
    "anomaly": "제2본부 · 이상 매매",
    "official": "제3본부 · 공직자 발언",
    "intel": "제4본부 · 뉴스·첩보",
}


def compute_forecast_digest(
    *,
    forecast_id: str,
    symbol: str,
    timeframe: str,
    theater: str,
    pattern_code: str,
    issued_at_utc: datetime,
    expires_at_utc: datetime,
    horizon_bars: int,
    anchor_close: Decimal,
    up_prob_pct: int,
    flat_prob_pct: int,
    down_prob_pct: int,
    desk1_score: Decimal,
    desk2_score: Decimal,
    desk3_score: Decimal,
    desk4_score: Decimal,
    weights_chart: int,
    weights_anomaly: int,
    weights_official: int,
    weights_intel: int,
    posture_level: int,
    invalidation_price: Decimal,
    maturity_session: date | None = None,
) -> str:
    """Compute canonical SHA-256 digest over immutable pre-outcome forecast fields."""
    payload = {
        "forecast_id": forecast_id,
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "theater": theater,
        "pattern_code": pattern_code,
        "issued_at_utc": issued_at_utc.astimezone(UTC).isoformat(),
        "expires_at_utc": expires_at_utc.astimezone(UTC).isoformat(),
        "horizon_bars": horizon_bars,
        "anchor_close": str(anchor_close),
        "up_prob_pct": up_prob_pct,
        "flat_prob_pct": flat_prob_pct,
        "down_prob_pct": down_prob_pct,
        "desk1_score": str(desk1_score),
        "desk2_score": str(desk2_score),
        "desk3_score": str(desk3_score),
        "desk4_score": str(desk4_score),
        "weights": {
            "chart": weights_chart,
            "anomaly": weights_anomaly,
            "official": weights_official,
            "intel": weights_intel,
        },
        "posture_level": posture_level,
        "invalidation_price": str(invalidation_price),
    }
    if maturity_session is not None:
        payload["maturity_session"] = maturity_session.isoformat()
    return canonical_sha256(payload)


@dataclass(frozen=True, slots=True)
class ImmutableForecastRecord:
    """Append-only snapshot of a published 3-scenario brief locked before outcome."""

    forecast_id: str
    symbol: str
    timeframe: str
    theater: str
    pattern_code: str
    issued_at_utc: datetime
    expires_at_utc: datetime
    horizon_bars: int
    anchor_close: Decimal
    up_prob_pct: int
    flat_prob_pct: int
    down_prob_pct: int
    desk1_score: Decimal
    desk2_score: Decimal
    desk3_score: Decimal
    desk4_score: Decimal
    weights_chart: int
    weights_anomaly: int
    weights_official: int
    weights_intel: int
    posture_level: int
    invalidation_price: Decimal
    content_digest: str
    vip_stance: str = "none"  # none | up | flat | down
    maturity_session: date | None = None

    def verify_integrity(self) -> bool:
        expected = compute_forecast_digest(
            forecast_id=self.forecast_id,
            symbol=self.symbol,
            timeframe=self.timeframe,
            theater=self.theater,
            pattern_code=self.pattern_code,
            issued_at_utc=self.issued_at_utc,
            expires_at_utc=self.expires_at_utc,
            horizon_bars=self.horizon_bars,
            anchor_close=self.anchor_close,
            up_prob_pct=self.up_prob_pct,
            flat_prob_pct=self.flat_prob_pct,
            down_prob_pct=self.down_prob_pct,
            desk1_score=self.desk1_score,
            desk2_score=self.desk2_score,
            desk3_score=self.desk3_score,
            desk4_score=self.desk4_score,
            weights_chart=self.weights_chart,
            weights_anomaly=self.weights_anomaly,
            weights_official=self.weights_official,
            weights_intel=self.weights_intel,
            posture_level=self.posture_level,
            invalidation_price=self.invalidation_price,
            maturity_session=self.maturity_session,
        )
        return expected == self.content_digest

    def predicted_top(self) -> str:
        pairs = (
            ("up", self.up_prob_pct),
            ("flat", self.flat_prob_pct),
            ("down", self.down_prob_pct),
        )
        return max(pairs, key=lambda x: x[1])[0]

    def as_dict(self) -> dict[str, object]:
        return {
            "forecast_id": self.forecast_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "theater": self.theater,
            "pattern_code": self.pattern_code,
            "issued_at_utc": self.issued_at_utc.astimezone(UTC).isoformat(),
            "expires_at_utc": self.expires_at_utc.astimezone(UTC).isoformat(),
            "horizon_bars": self.horizon_bars,
            "maturity_session": self.maturity_session.isoformat() if self.maturity_session else None,
            "anchor_close": float(self.anchor_close),
            "up_prob_pct": self.up_prob_pct,
            "flat_prob_pct": self.flat_prob_pct,
            "down_prob_pct": self.down_prob_pct,
            "predicted_top": self.predicted_top(),
            "posture_level": self.posture_level,
            "invalidation_price": float(self.invalidation_price),
            "vip_stance": self.vip_stance,
            "content_digest": self.content_digest,
            "integrity_ok": self.verify_integrity(),
        }


@dataclass(frozen=True, slots=True)
class ForecastOutcomeGrading:
    """Zero-leakage post-expiry evaluation record for a single forecast."""

    forecast_id: str
    realized_outcome: str  # up | flat | down
    realized_close: Decimal
    realized_return_pct: Decimal
    brier_score: Decimal
    predicted_top: str
    is_hit: bool
    vip_hit: bool | None
    desk1_hit: bool | None
    desk2_hit: bool | None
    desk3_hit: bool | None
    desk4_hit: bool | None
    graded_at_utc: datetime
    outcome_bar_open_utc: datetime
    outcome_bar_known_utc: datetime
    miss_root_cause: str

    def as_dict(self) -> dict[str, object]:
        return {
            "forecast_id": self.forecast_id,
            "realized_outcome": self.realized_outcome,
            "realized_close": float(self.realized_close),
            "realized_return_pct": float(round(self.realized_return_pct, 2)),
            "brier_score": float(round(self.brier_score, 4)),
            "predicted_top": self.predicted_top,
            "is_hit": self.is_hit,
            "vip_hit": self.vip_hit,
            "desk1_hit": self.desk1_hit,
            "desk2_hit": self.desk2_hit,
            "desk3_hit": self.desk3_hit,
            "desk4_hit": self.desk4_hit,
            "graded_at_utc": self.graded_at_utc.astimezone(UTC).isoformat(),
            "outcome_bar_open_utc": self.outcome_bar_open_utc.astimezone(UTC).isoformat(),
            "outcome_bar_known_utc": self.outcome_bar_known_utc.astimezone(UTC).isoformat(),
            "miss_root_cause": self.miss_root_cause,
        }


@dataclass(frozen=True, slots=True)
class DeskScorecard:
    desk_key: str
    desk_label: str
    judged_count: int
    hit_count: int
    hit_rate_pct: float | None
    current_weight: int
    suggested_weight: int

    def as_dict(self) -> dict[str, object]:
        return {
            "desk_key": self.desk_key,
            "desk_label": self.desk_label,
            "judged_count": self.judged_count,
            "hit_count": self.hit_count,
            "hit_rate_pct": round(self.hit_rate_pct, 1) if self.hit_rate_pct is not None else None,
            "current_weight": self.current_weight,
            "suggested_weight": self.suggested_weight,
        }


@dataclass(frozen=True, slots=True)
class WeightAdjustmentProposal:
    """VIP-gated weight adjustment suggestion (NEVER auto-applied)."""

    proposal_id: str
    has_changes: bool
    current_weights: dict[str, int]
    suggested_weights: dict[str, int]
    rationale: str
    status: str  # pending | approved | deferred | rejected

    def as_dict(self) -> dict[str, object]:
        return {
            "proposal_id": self.proposal_id,
            "has_changes": self.has_changes,
            "current_weights": dict(self.current_weights),
            "suggested_weights": dict(self.suggested_weights),
            "rationale": self.rationale,
            "status": self.status,
        }


@dataclass(frozen=True, slots=True)
class VipApprovalEntry:
    approval_id: str
    target_type: str  # weight_proposal | forecast_call
    target_id: str
    decision: str  # approved | deferred | rejected
    vip_stance: str  # none | up | flat | down
    memo: str
    created_at_utc: datetime

    def as_dict(self) -> dict[str, object]:
        return {
            "approval_id": self.approval_id,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "decision": self.decision,
            "vip_stance": self.vip_stance,
            "memo": self.memo,
            "created_at_utc": self.created_at_utc.astimezone(UTC).isoformat(),
        }


def _new_equity_maturity(theater: str, issued: datetime, sessions: int) -> tuple[date, datetime]:
    calendar, timezone = _EQUITY_CALENDARS[theater]
    day = issued.astimezone(timezone).date()
    while True:
        times = session_open_close_utc(calendar, day)
        if times and times[0] > issued:
            sessions -= 1
            if sessions == 0:
                return day, times[1]
        day += timedelta(days=1)


def equity_outcome_session(record: ImmutableForecastRecord) -> date | None:
    """New rows seal a session. Legacy rows keep their deadline and require its last eligible session."""
    if record.theater not in _EQUITY_CALENDARS or record.timeframe != Timeframe.DAY_1.value:
        return None
    if record.maturity_session is not None:
        return record.maturity_session
    calendar, _ = _EQUITY_CALENDARS[record.theater]
    day = record.expires_at_utc.date() - timedelta(days=1)  # Legacy daily bars mature at next UTC midnight.
    while day > record.issued_at_utc.date():
        if session_open_close_utc(calendar, day):
            return day
        day -= timedelta(days=1)
    return None


def build_immutable_forecast_record(
    *,
    forecast_id: str,
    symbol: str,
    timeframe: str,
    theater: str,
    pattern_code: str,
    issued_at_utc: datetime,
    anchor_close: Decimal,
    up_prob_pct: int,
    flat_prob_pct: int,
    down_prob_pct: int,
    desk1_score: Decimal,
    desk2_score: Decimal,
    desk3_score: Decimal,
    desk4_score: Decimal,
    weights_chart: int,
    weights_anomaly: int,
    weights_official: int,
    weights_intel: int,
    posture_level: int,
    invalidation_price: Decimal,
    horizon_bars: int = 24,
    vip_stance: str = "none",
) -> ImmutableForecastRecord:
    """Construct a digest-sealed immutable forecast record."""
    if horizon_bars < 1:
        raise ValidationError("horizon_bars는 1 이상이어야 합니다.")
    if not all(0 <= p <= 100 for p in (up_prob_pct, flat_prob_pct, down_prob_pct)) or (
        up_prob_pct + flat_prob_pct + down_prob_pct != 100
    ):
        raise ValidationError("3대 시나리오 확률 합계는 100%여야 합니다.")
    issued = issued_at_utc.astimezone(UTC) if issued_at_utc.tzinfo else issued_at_utc.replace(tzinfo=UTC)
    tf = Timeframe(timeframe)
    maturity_session = None
    if theater in _EQUITY_CALENDARS and tf is Timeframe.DAY_1:
        maturity_session, expires = _new_equity_maturity(theater, issued, horizon_bars)
    else:
        expires = issued + tf.duration * horizon_bars
    digest = compute_forecast_digest(
        forecast_id=forecast_id,
        symbol=symbol.upper(),
        timeframe=timeframe,
        theater=theater,
        pattern_code=pattern_code,
        issued_at_utc=issued,
        expires_at_utc=expires,
        horizon_bars=horizon_bars,
        anchor_close=anchor_close,
        up_prob_pct=up_prob_pct,
        flat_prob_pct=flat_prob_pct,
        down_prob_pct=down_prob_pct,
        desk1_score=desk1_score,
        desk2_score=desk2_score,
        desk3_score=desk3_score,
        desk4_score=desk4_score,
        weights_chart=weights_chart,
        weights_anomaly=weights_anomaly,
        weights_official=weights_official,
        weights_intel=weights_intel,
        posture_level=posture_level,
        invalidation_price=invalidation_price,
        maturity_session=maturity_session,
    )
    return ImmutableForecastRecord(
        forecast_id=forecast_id,
        symbol=symbol.upper(),
        timeframe=timeframe,
        theater=theater,
        pattern_code=pattern_code,
        issued_at_utc=issued,
        expires_at_utc=expires,
        horizon_bars=horizon_bars,
        anchor_close=anchor_close,
        up_prob_pct=up_prob_pct,
        flat_prob_pct=flat_prob_pct,
        down_prob_pct=down_prob_pct,
        desk1_score=desk1_score,
        desk2_score=desk2_score,
        desk3_score=desk3_score,
        desk4_score=desk4_score,
        weights_chart=weights_chart,
        weights_anomaly=weights_anomaly,
        weights_official=weights_official,
        weights_intel=weights_intel,
        posture_level=posture_level,
        invalidation_price=invalidation_price,
        content_digest=digest,
        vip_stance=vip_stance,
        maturity_session=maturity_session,
    )


def _score_to_stance(score: Decimal) -> str | None:
    if score >= Decimal("12"):
        return "up"
    if score <= Decimal("-12"):
        return "down"
    return None


def _diagnose_miss(
    record: ImmutableForecastRecord,
    *,
    realized_outcome: str,
    ret_pct: Decimal,
    d1_hit: bool | None,
    d2_hit: bool | None,
    d3_hit: bool | None,
    d4_hit: bool | None,
) -> str:
    predicted = record.predicted_top()
    if predicted == realized_outcome:
        return "적중"
    wrong_desks: list[str] = []
    if d1_hit is False:
        wrong_desks.append("제1본부(차트)")
    if d2_hit is False:
        wrong_desks.append("제2본부(자금)")
    if d3_hit is False:
        wrong_desks.append("제3본부(발언)")
    if d4_hit is False:
        wrong_desks.append("제4본부(첩보)")
    culprit = ", ".join(wrong_desks) if wrong_desks else "변동성 박스 이탈"
    dir_ko = {"up": "상승", "flat": "횡보", "down": "하락"}
    return (
        f"'{dir_ko[predicted]}' 우위를 예상했으나 실제 {ret_pct:+.2f}%({dir_ko[realized_outcome]})로 마감. "
        f"주요 오판 요인: {culprit}"
    )


def grade_due_forecast(
    record: ImmutableForecastRecord,
    candles: Sequence[Candle],
    *,
    as_of_utc: datetime,
    flat_band_pct: Decimal = Decimal("1.0"),
) -> ForecastOutcomeGrading | None:
    """Use a completed, known maturity observation; never replace it with a later or older close."""
    if not record.verify_integrity():
        raise SimulationError(f"예측 원장 무결성 검증 실패: {record.forecast_id}")

    ref_utc = as_of_utc.astimezone(UTC) if as_of_utc.tzinfo else as_of_utc.replace(tzinfo=UTC)
    if ref_utc < record.expires_at_utc:
        return None
    if record.anchor_close <= _ZERO:
        raise ValidationError(f"anchor_close must be positive for {record.forecast_id}")

    equity = record.theater in _EQUITY_CALENDARS
    target = equity_outcome_session(record) if equity else None
    if equity and target is None:
        return None
    # A new equity forecast expires at the exchange close. The normalized daily bar
    # becomes usable separately (at earliest the next UTC midnight).
    available_by = ref_utc if record.maturity_session is not None else record.expires_at_utc
    eligible = [
        c
        for c in candles
        if c.market.symbol.upper() == record.symbol.upper()
        and c.timeframe.value == record.timeframe
        and (c.open_time.date() == target if equity else c.open_time.astimezone(UTC) > record.issued_at_utc)
        and c.known_at.astimezone(UTC) <= available_by
        and c.known_at.astimezone(UTC) <= ref_utc
    ]
    if not eligible:
        return None

    eligible.sort(key=lambda c: c.open_time)
    outcome_bar = eligible[-1]
    if record.theater == "crypto" and outcome_bar.close_time + Timeframe(record.timeframe).duration <= record.expires_at_utc:
        return None  # An earlier close must never stand in for a missing maturity close.
    realized_close = outcome_bar.close
    ret_pct = (realized_close - record.anchor_close) / record.anchor_close * _HUNDRED

    if ret_pct >= flat_band_pct:
        realized = "up"
    elif ret_pct <= -flat_band_pct:
        realized = "down"
    else:
        realized = "flat"

    probs = {
        "up": Decimal(record.up_prob_pct) / _HUNDRED,
        "flat": Decimal(record.flat_prob_pct) / _HUNDRED,
        "down": Decimal(record.down_prob_pct) / _HUNDRED,
    }
    brier = _multiclass_brier(probs, realized)
    predicted_top = record.predicted_top()
    is_hit = predicted_top == realized

    vip_hit: bool | None = None
    if record.vip_stance in {"up", "flat", "down"}:
        vip_hit = record.vip_stance == realized

    def _desk_hit(score: Decimal) -> bool | None:
        st = _score_to_stance(score)
        if st is None:
            return None
        return st == realized

    d1_hit = _desk_hit(record.desk1_score)
    d2_hit = _desk_hit(record.desk2_score)
    d3_hit = _desk_hit(record.desk3_score)
    d4_hit = _desk_hit(record.desk4_score)

    return ForecastOutcomeGrading(
        forecast_id=record.forecast_id,
        realized_outcome=realized,
        realized_close=realized_close,
        realized_return_pct=ret_pct,
        brier_score=brier,
        predicted_top=predicted_top,
        is_hit=is_hit,
        vip_hit=vip_hit,
        desk1_hit=d1_hit,
        desk2_hit=d2_hit,
        desk3_hit=d3_hit,
        desk4_hit=d4_hit,
        graded_at_utc=ref_utc,
        outcome_bar_open_utc=outcome_bar.open_time.astimezone(UTC),
        outcome_bar_known_utc=outcome_bar.known_at.astimezone(UTC),
        miss_root_cause=_diagnose_miss(
            record,
            realized_outcome=realized,
            ret_pct=ret_pct,
            d1_hit=d1_hit,
            d2_hit=d2_hit,
            d3_hit=d3_hit,
            d4_hit=d4_hit,
        ),
    )


def build_monthly_inspectorate_report(
    *,
    records: Sequence[ImmutableForecastRecord],
    gradings: Sequence[ForecastOutcomeGrading],
    current_weights: dict[str, int],
    approvals: Sequence[VipApprovalEntry] = (),
    as_of_utc: datetime | None = None,
    latest_proposal_status: str = "pending",
) -> dict[str, object]:
    """Build monthly Inspectorate report: hit rate, Brier score, top-3 misses,
    desk scorecards, VIP-gated weight proposal, and VIP personal hit rate.
    """
    ref_utc = (
        as_of_utc.astimezone(UTC)
        if as_of_utc is not None and as_of_utc.tzinfo
        else (as_of_utc.replace(tzinfo=UTC) if as_of_utc is not None else datetime.now(tz=UTC))
    )
    window_start = ref_utc - timedelta(days=30)

    rec_by_id = {r.forecast_id: r for r in records}
    recent_records = [r for r in records if window_start <= r.issued_at_utc <= ref_utc]
    recent_ids = {r.forecast_id for r in recent_records if r.verify_integrity()}
    recent_gradings = [
        g
        for g in gradings
        if g.forecast_id in recent_ids and g.graded_at_utc <= ref_utc
    ]

    graded_count = len(recent_gradings)
    total_issued = len(recent_records)
    pending_count = max(0, total_issued - graded_count)

    hits = sum(1 for g in recent_gradings if g.is_hit)
    hit_rate = (hits / graded_count * 100.0) if graded_count > 0 else None
    avg_brier = (
        float(sum((g.brier_score for g in recent_gradings), start=_ZERO) / Decimal(graded_count))
        if graded_count > 0
        else None
    )
    brier_skill = (1.0 - (avg_brier / float(_UNIFORM_BRIER))) if avg_brier is not None else None

    vip_judged = [g for g in recent_gradings if g.vip_hit is not None]
    vip_hits = sum(1 for g in vip_judged if g.vip_hit)
    vip_hit_rate = (vip_hits / len(vip_judged) * 100.0) if vip_judged else None

    # Top-3 worst misses (highest Brier error among misses)
    misses = sorted(
        (g for g in recent_gradings if not g.is_hit),
        key=lambda g: g.brier_score,
        reverse=True,
    )[:3]
    top_misses = [
        {
            "forecast_id": m.forecast_id,
            "symbol": rec_by_id[m.forecast_id].symbol,
            "timeframe": rec_by_id[m.forecast_id].timeframe,
            "issued_at_utc": rec_by_id[m.forecast_id].issued_at_utc.isoformat(),
            "brier_score": float(round(m.brier_score, 4)),
            "realized_return_pct": float(round(m.realized_return_pct, 2)),
            "miss_root_cause": m.miss_root_cause,
        }
        for m in misses
    ]

    # Per-desk hit statistics
    desk_stats: dict[str, tuple[int, int]] = {}
    for key, attr in (
        ("chart", "desk1_hit"),
        ("anomaly", "desk2_hit"),
        ("official", "desk3_hit"),
        ("intel", "desk4_hit"),
    ):
        vals = [getattr(g, attr) for g in recent_gradings if getattr(g, attr) is not None]
        desk_stats[key] = (len(vals), sum(1 for v in vals if v))

    suggested = dict(current_weights)
    rationale_parts: list[str] = []
    if graded_count >= 4:
        # Nudge top-performing desk +5, weakest desk -5 (sum stays 100, bounded [10, 50])
        ranked = []
        for key, (cnt, h) in desk_stats.items():
            rate = (h / cnt) if cnt > 0 else 0.5
            ranked.append((rate, key, cnt))
        ranked.sort(reverse=True)
        best_rate, best_key, best_cnt = ranked[0]
        worst_rate, worst_key, worst_cnt = ranked[-1]
        if (
            best_key != worst_key
            and best_cnt >= 2
            and worst_cnt >= 2
            and (best_rate - worst_rate) >= 0.15
            and suggested[best_key] <= 45
            and suggested[worst_key] >= 15
        ):
            suggested[best_key] += 5
            suggested[worst_key] -= 5
            rationale_parts.append(
                f"최근 30일 적중률 우위({DESK_LABELS_KO[best_key]} {best_rate * 100:.0f}%)를 +5%p 높이고, "
                f"부진 본부({DESK_LABELS_KO[worst_key]} {worst_rate * 100:.0f}%)를 -5%p 낮추는 조정안을 건의합니다."
            )
    if not rationale_parts:
        rationale_parts.append("최근 채점 표본 기준으로 현행 본부 가중치(합계 100%) 유지를 건의합니다.")

    has_changes = suggested != current_weights
    evidence_key = canonical_sha256(sorted(g.forecast_id for g in recent_gradings))[:12]
    weights_key = canonical_sha256({"current": current_weights, "suggested": suggested})[:12]
    prefix = f"prop_{evidence_key}_"
    applied = next((a for a in reversed(approvals) if a.target_type == "weight_proposal"
                    and a.decision == "approved" and a.target_id.startswith(prefix) and a.created_at_utc <= ref_utc), None)
    if applied:
        suggested = dict(current_weights)
        has_changes = False
        rationale_parts = ["이 채점 표본으로 이미 조정안을 승인했어요. 새 채점 표본이 생기면 다시 검토해요."]
    proposal = WeightAdjustmentProposal(
        proposal_id=applied.target_id if applied else f"{prefix}{weights_key}",
        has_changes=has_changes,
        current_weights=dict(current_weights),
        suggested_weights=suggested,
        rationale=" ".join(rationale_parts),
        status="approved" if applied else latest_proposal_status,
    )

    scorecards: list[DeskScorecard] = []
    for key in ("chart", "anomaly", "official", "intel"):
        cnt, h = desk_stats[key]
        scorecards.append(
            DeskScorecard(
                desk_key=key,
                desk_label=DESK_LABELS_KO[key],
                judged_count=cnt,
                hit_count=h,
                hit_rate_pct=(h / cnt * 100.0) if cnt > 0 else None,
                current_weight=int(current_weights.get(key, 25)),
                suggested_weight=int(suggested.get(key, 25)),
            )
        )

    grading_by_id = {g.forecast_id: g.as_dict() for g in gradings if g.graded_at_utc <= ref_utc}
    return {
        "period_label": f"{ref_utc.strftime('%Y-%m')} 월간 감찰 (최근 30일)",
        "total_issued": total_issued,
        "graded_count": graded_count,
        "pending_count": pending_count,
        "hit_rate_pct": round(hit_rate, 1) if hit_rate is not None else None,
        "avg_brier_score": round(avg_brier, 4) if avg_brier is not None else None,
        "brier_skill_vs_uniform": round(brier_skill, 3) if brier_skill is not None else None,
        "vip_judged_count": len(vip_judged),
        "vip_hit_rate_pct": round(vip_hit_rate, 1) if vip_hit_rate is not None else None,
        "top_misses": top_misses,
        "desk_scorecards": [sc.as_dict() for sc in scorecards],
        "weight_proposal": proposal.as_dict(),
        "recent_forecasts": [
            {
                **r.as_dict(),
                "grading": grading_by_id.get(r.forecast_id),
            }
            for r in [r for r in reversed(records) if r.issued_at_utc <= ref_utc][:15]
        ],
        "approvals": [a.as_dict() for a in reversed(approvals) if a.created_at_utc <= ref_utc][:15],
    }
