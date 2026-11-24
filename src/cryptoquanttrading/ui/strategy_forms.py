"""Korean per-strategy numeric input forms composed into `parameters_text` (UI 3B).

The web UI renders one numeric field per entry and passes raw strings back; this module
validates them and composes the exact ``key=value, key=value`` text consumed by
``BacktestViewModel`` so the engine contract stays 100% unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from cryptoquanttrading.errors import ValidationError


@dataclass(frozen=True, slots=True)
class StrategyField:
    key: str
    label: str
    default: str
    help_text: str
    integer: bool = True
    minimum: Decimal = Decimal("1")
    maximum: Decimal = Decimal("1000")

    def as_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "default": self.default,
            "help_text": self.help_text,
            "integer": self.integer,
            "minimum": str(self.minimum),
            "maximum": str(self.maximum),
        }


@dataclass(frozen=True, slots=True)
class StrategyForm:
    strategy_id: str
    title: str
    description: str
    fields: tuple[StrategyField, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "title": self.title,
            "description": self.description,
            "fields": [f.as_dict() for f in self.fields],
        }


STRATEGY_FORMS: dict[str, StrategyForm] = {
    form.strategy_id: form
    for form in (
        StrategyForm(
            "buy_and_hold",
            "단순 매수 보유 (Buy & Hold)",
            "시작 시점에 전액 매수해 끝까지 보유하는 비교 기준선입니다. 추가 설정이 없습니다.",
            (),
        ),
        StrategyForm(
            "sma_cross",
            "이동평균 교차 (SMA Cross)",
            "단기선이 장기선을 상향 돌파하면 매수, 하향 이탈하면 매도합니다.",
            (
                StrategyField("fast_period", "단기 이동평균 기간(봉)", "5", "예: 5 — 장기보다 작아야 합니다"),
                StrategyField("slow_period", "장기 이동평균 기간(봉)", "20", "예: 20 — 단기보다 커야 합니다"),
            ),
        ),
        StrategyForm(
            "donchian_breakout",
            "돈치안 돌파 (Donchian)",
            "직전 N봉 고점을 돌파하면 매수하고, 직전 M봉 저점을 이탈하면 청산합니다.",
            (
                StrategyField("entry_period", "진입 채널 기간(고점·봉)", "20", "예: 20"),
                StrategyField("exit_period", "청산 채널 기간(저점·봉)", "10", "예: 10"),
            ),
        ),
        StrategyForm(
            "rsi_mean_reversion",
            "RSI 평균회귀",
            "RSI가 과매도 기준 이하로 내려가면 매수하고, 과매수 기준 이상이면 청산합니다.",
            (
                StrategyField("period", "RSI 계산 기간(봉)", "14", "예: 14", maximum=Decimal("500")),
                StrategyField(
                    "oversold", "과매도 진입 기준(≤)", "30", "0~100 사이, 예: 30",
                    integer=False, minimum=Decimal("0"), maximum=Decimal("100"),
                ),
                StrategyField(
                    "overbought", "과매수 청산 기준(≥)", "70", "0~100 사이, 예: 70",
                    integer=False, minimum=Decimal("0"), maximum=Decimal("100"),
                ),
            ),
        ),
    )
}


def strategy_form_rows(strategy_ids: list[str] | None = None) -> list[dict[str, object]]:
    """Return form rows (registered order when ids given; unknown ids get a generic form)."""
    ids = strategy_ids if strategy_ids is not None else list(STRATEGY_FORMS)
    rows: list[dict[str, object]] = []
    for sid in ids:
        form = STRATEGY_FORMS.get(sid)
        if form is None:
            form = StrategyForm(sid, sid, "등록된 사용자 전략입니다. 고급 입력에서 파라미터를 직접 지정하세요.", ())
        rows.append(form.as_dict())
    return rows


def _parse_number(raw: object, field: StrategyField) -> Decimal:
    text = str(raw if raw is not None else "").strip().replace(",", "")
    if not text:
        text = field.default
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValidationError(f"'{field.label}'에는 숫자를 입력해 주세요 (입력값: {text!r})") from exc
    if not value.is_finite():
        raise ValidationError(f"'{field.label}'에는 유한한 숫자를 입력해 주세요")
    if field.integer and value != value.to_integral_value():
        raise ValidationError(f"'{field.label}'은(는) 정수여야 합니다 (입력값: {text})")
    if value < field.minimum or value > field.maximum:
        raise ValidationError(
            f"'{field.label}'은(는) {field.minimum}~{field.maximum} 범위여야 합니다 (입력값: {text})"
        )
    return value


def build_parameters_text(strategy_id: str, values: dict[str, object] | None) -> str:
    """Validate Korean form inputs and compose engine-compatible ``parameters_text``."""
    sid = (strategy_id or "").strip()
    form = STRATEGY_FORMS.get(sid)
    if form is None:
        if not sid:
            raise ValidationError("전략을 먼저 선택해 주세요")
        return ""
    provided = values or {}
    parsed: dict[str, Decimal] = {}
    for field in form.fields:
        parsed[field.key] = _parse_number(provided.get(field.key), field)
    if sid == "sma_cross" and parsed["fast_period"] >= parsed["slow_period"]:
        raise ValidationError("단기 이동평균 기간은 장기 이동평균 기간보다 작아야 합니다")
    if sid == "rsi_mean_reversion" and parsed["oversold"] >= parsed["overbought"]:
        raise ValidationError("과매도 진입 기준은 과매수 청산 기준보다 작아야 합니다")
    parts = []
    for field in form.fields:
        val = parsed[field.key]
        text = str(int(val)) if field.integer else format(val.normalize(), "f")
        parts.append(f"{field.key}={text}")
    return ", ".join(parts)
