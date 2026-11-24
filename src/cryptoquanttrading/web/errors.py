"""Korean API error envelope and domain-exception translation for the web UI."""

from __future__ import annotations

import re
from dataclasses import dataclass

from cryptoquanttrading.errors import (
    ConfigError,
    CQTError,
    DataIntegrityError,
    DataSourceError,
    SimulationError,
    StorageError,
    StrategyError,
    ValidationError,
)

# Known English engine messages -> Korean sentences shown to the user.
_DETAIL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"snapshot market/timeframe mismatches paper account", re.I),
        "모의투자 계좌는 BTCUSDT · 1시간봉 스냅샷만 진행할 수 있어요. "
        "① 데이터 탭에서 BTCUSDT 1시간봉 스냅샷을 만든 뒤 다시 시도해 주세요.",
    ),
    (re.compile(r"snapshot_id must be non-empty", re.I), "스냅샷을 먼저 선택해 주세요."),
    (re.compile(r"unknown snapshot|snapshot .*not found", re.I), "선택한 스냅샷을 찾을 수 없어요."),
    (
        re.compile(r"blind replay session has not started", re.I),
        "블라인드 훈련을 먼저 시작해 주세요.",
    ),
    (
        re.compile(r"prediction.*(lock|before).*reveal|reveal.*before.*prediction", re.I),
        "다음 봉을 보기 전에 예측을 먼저 잠가야 해요.",
    ),
    (re.compile(r"probabilit", re.I), "상승·하락·횡보 확률의 합이 1이 되도록 입력해 주세요."),
    (re.compile(r"emergency", re.I), "비상 정지 상태를 바꿀 수 없어요. 담당자 확인 후 다시 시도해 주세요."),
    (re.compile(r"timestamp|isoformat|utc", re.I), "날짜·시각 형식이 올바르지 않아요. 예: 2026-01-01T00:00:00Z"),
    (re.compile(r"max_steps must be", re.I), "진행할 봉 수는 1 이상이어야 해요."),
    (re.compile(r"unknown worker task", re.I), "해당 작업을 찾을 수 없어요."),
)

_HANGUL = re.compile(r"[\uac00-\ud7a3]")


def korean_detail(raw: str) -> str:
    """Return a Korean sentence for a raw engine message (keeps Korean messages as they are)."""
    text = (raw or "").strip()
    if not text:
        return ""
    if _HANGUL.search(text):
        return text
    for pattern, ko in _DETAIL_PATTERNS:
        if pattern.search(text):
            return ko
    return f"입력값이나 데이터 상태를 확인해 주세요. (기술 정보: {text})"


@dataclass(slots=True)
class ApiError(Exception):
    """Error raised by web handlers; rendered as `{message, detail, recoverable, code}`."""

    status_code: int
    message: str
    detail: str = ""
    recoverable: bool = True
    code: str = "WEB_ERROR"

    def payload(self) -> dict[str, object]:
        return {
            "message": self.message,
            "detail": self.detail,
            "recoverable": self.recoverable,
            "code": self.code,
        }


def from_domain_error(exc: Exception, message: str) -> ApiError:
    """Map a domain exception to an ApiError with a Korean title and translated detail."""
    detail = korean_detail(str(exc))
    if isinstance(exc, ValidationError | ValueError | StrategyError | ConfigError):
        return ApiError(400, message, detail, True, getattr(exc, "code", "VALIDATION_ERROR"))
    if isinstance(exc, SimulationError):
        return ApiError(409, message, detail, True, exc.code)
    if isinstance(exc, DataSourceError):
        return ApiError(502, message, detail, True, exc.code)
    if isinstance(exc, StorageError | DataIntegrityError):
        return ApiError(409, message, detail, True, exc.code)
    if isinstance(exc, CQTError):
        return ApiError(500, message, detail, True, exc.code)
    return ApiError(500, message, "예상하지 못한 오류가 발생했어요. 로그를 확인해 주세요.", False, "INTERNAL")
