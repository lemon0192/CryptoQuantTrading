"""Shared honest metric containers and high-precision Decimal helpers (P5-A)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from enum import StrEnum

from cryptoquanttrading.errors import ValidationError

_ZERO = Decimal("0")
_ONE = Decimal("1")
_PRECISION_DIGITS = 50
_QUANTIZE_TOLERANCE = Decimal("1e-18")


class MetricStatus(StrEnum):
    CALCULATED = "calculated"
    NA = "na"


def validate_finite_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError(f"{name} must be a finite Decimal")
    return value


def decimal_sqrt(value: Decimal) -> Decimal:
    """Compute high-precision square root strictly in Decimal arithmetic."""
    dec = validate_finite_decimal(value, "value")
    if dec < _ZERO:
        raise ValidationError("cannot compute square root of negative Decimal")
    if dec == _ZERO:
        return _ZERO
    with localcontext() as ctx:
        ctx.prec = _PRECISION_DIGITS
        result = dec.sqrt()
    return _trim_trailing_zeros(result)


def decimal_pow(base: Decimal, exponent: Decimal) -> Decimal:
    """Compute `base ** exponent` in high-precision Decimal without float conversion."""
    b = validate_finite_decimal(base, "base")
    e = validate_finite_decimal(exponent, "exponent")
    if b < _ZERO:
        raise ValidationError("cannot raise negative base to fractional Decimal exponent")
    if e == _ZERO or b == _ONE:
        return _ONE
    if b == _ZERO:
        if e < _ZERO:
            raise ValidationError("cannot raise zero to negative exponent")
        return _ZERO
    with localcontext() as ctx:
        ctx.prec = _PRECISION_DIGITS
        try:
            result = (e * b.ln()).exp()
        except (InvalidOperation, OverflowError) as exc:
            raise ValidationError(f"decimal exponentiation overflow/invalid: {exc}") from exc
    if not result.is_finite():
        raise ValidationError("decimal exponentiation produced non-finite result")
    return _trim_trailing_zeros(result)


def _trim_trailing_zeros(value: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = _PRECISION_DIGITS
        try:
            quantized = value.quantize(_QUANTIZE_TOLERANCE)
        except InvalidOperation:
            normalized = value.normalize()
        else:
            normalized = quantized.normalize()
    if normalized == _ZERO:
        return _ZERO
    return normalized


@dataclass(frozen=True, slots=True)
class MetricValue:
    """Honest analytical scalar that enforces explicit reason strings for N/A outcomes."""

    status: MetricStatus
    value: Decimal | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, MetricStatus):
            raise ValidationError("metric status must be a MetricStatus")
        if self.status is MetricStatus.CALCULATED:
            validate_finite_decimal(self.value, "metric.value")
        else:
            if self.value is not None:
                raise ValidationError("N/A MetricValue cannot hold a numeric value")
            if not isinstance(self.reason, str) or not self.reason.strip():
                raise ValidationError("N/A MetricValue requires a non-empty reason")

    @classmethod
    def of(cls, value: Decimal, *, reason: str | None = None) -> MetricValue:
        return cls(status=MetricStatus.CALCULATED, value=value, reason=reason)

    @classmethod
    def na(cls, reason: str) -> MetricValue:
        return cls(status=MetricStatus.NA, value=None, reason=reason)

    @property
    def is_available(self) -> bool:
        return self.status is MetricStatus.CALCULATED and self.value is not None

    @property
    def display(self) -> str:
        if self.is_available and self.value is not None:
            return str(self.value)
        return "N/A"

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "value": str(self.value) if self.value is not None else None,
            "display": self.display,
            "reason": self.reason,
        }
