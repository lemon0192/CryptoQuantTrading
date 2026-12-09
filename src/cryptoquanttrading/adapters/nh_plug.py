"""Read-only NH Investment & Securities (namuh PLUG) quote client.

Only the token endpoint and two domestic-stock *quote* endpoints are reachable from this
module. The same credentials can place real orders, so every path is checked against an
allow-list before a request is built; no order, balance, or account path is listed.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptoquanttrading.adapters.ai.config_store import _protect_secret, _unprotect_secret
from cryptoquanttrading.adapters.exchanges.live_klines import LIVE_INTERVALS, LiveBar, LiveBars
from cryptoquanttrading.adapters.market_quotes import LiveMarketQuote
from cryptoquanttrading.errors import DataSourceError, StorageError

NH_PLUG_BASE_URL = "https://api.nhplug.com:8443"
NH_PLUG_KEY_ENV = "NHPLUG_APP_KEY"
NH_PLUG_SECRET_ENV = "NHPLUG_APP_SECRET"
#: Stocks this app watches. Index quotes are not offered by the domestic-stock quote API.
NH_PLUG_STOCKS = frozenset({"005930", "000660"})

_TOKEN_PATH = "/oauth2/token"
_CURRENT_PRICE = "/krstock/quote/v1/currentPrice"
_CURRENT_EXECUTION = "/krstock/quote/v1/currentExecution"
_QUOTE_PATHS = frozenset({_CURRENT_PRICE, _CURRENT_EXECUTION})
_TOKEN_FILENAME = ".nhplug_token.dpapi"
_KST = ZoneInfo("Asia/Seoul")
_MAX_BYTES = 2_000_000
#: Sign codes for a fall; the rate itself arrives unsigned. Both code styles appear in responses.
_DOWN_SIGNS = frozenset({"4", "5", "8", "9", "1F", "19"})


@dataclass(frozen=True, slots=True)
class NhExecution:
    """One row of today's time-ordered executions."""

    at: datetime
    price: Decimal
    volume: Decimal
    cumulative_volume: Decimal


class _Unauthorized(Exception):
    pass


class NhPlugReadOnlySource:
    """Quote-only client. The 24h token is cached on disk because re-issuing raises a security alert."""

    def __init__(
        self,
        *,
        token_dir: Path | None = None,
        opener: Callable[..., object] = urllib.request.urlopen,
        timeout: float = 4.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._token_file = Path(token_dir) / _TOKEN_FILENAME if token_dir is not None else None
        self._opener = opener
        self._timeout = timeout
        self._clock = clock
        self._lock = threading.Lock()
        self._token = ""
        self._token_expires_at = datetime.min.replace(tzinfo=UTC)

    @staticmethod
    def is_configured() -> bool:
        return bool(os.getenv(NH_PLUG_KEY_ENV, "").strip() and os.getenv(NH_PLUG_SECRET_ENV, "").strip())

    @staticmethod
    def supports(symbol: str) -> bool:
        return symbol.strip().upper() in NH_PLUG_STOCKS

    # ---- token -------------------------------------------------------------------------

    def _read(self, request: urllib.request.Request) -> object:
        try:
            with self._opener(request, timeout=self._timeout) as response:  # type: ignore[attr-defined]
                raw = response.read(_MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise _Unauthorized from None
            # Never chain the original error: the token request URL carries the credentials.
            raise DataSourceError(f"NH투자증권 서버가 요청을 거절했어요. (HTTP {exc.code})") from None
        except (TimeoutError, urllib.error.URLError, OSError):
            raise DataSourceError("NH투자증권 서버에 연결하지 못했어요.") from None
        if len(raw) > _MAX_BYTES:
            raise DataSourceError("NH투자증권 응답 크기가 허용 범위를 넘었어요.")
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise DataSourceError("NH투자증권 응답 형식이 올바르지 않아요.") from None

    def _load_cached_token(self, now: datetime) -> bool:
        if self._token_file is None or not self._token_file.exists():
            return False
        try:
            saved = json.loads(_unprotect_secret(self._token_file.read_text(encoding="utf-8")))
            expires_at = datetime.fromisoformat(str(saved["expires_at"]))
            token = str(saved["access_token"])
        except (OSError, StorageError, ValueError, KeyError, TypeError):
            return False
        if not token or expires_at.tzinfo is None or now + timedelta(minutes=5) >= expires_at:
            return False
        self._token, self._token_expires_at = token, expires_at
        return True

    def _save_token(self) -> None:
        if self._token_file is None:
            return
        payload = json.dumps({"access_token": self._token, "expires_at": self._token_expires_at.isoformat()})
        try:
            self._token_file.parent.mkdir(parents=True, exist_ok=True)
            self._token_file.write_text(_protect_secret(payload), encoding="utf-8")
        except (OSError, StorageError):
            # Without the file the token still works for this process; it is just re-issued next start.
            pass

    def _forget_token(self) -> None:
        self._token = ""
        self._token_expires_at = datetime.min.replace(tzinfo=UTC)
        if self._token_file is not None:
            try:
                self._token_file.unlink(missing_ok=True)
            except OSError:
                pass

    def _access_token(self) -> str:
        app_key = os.getenv(NH_PLUG_KEY_ENV, "").strip()
        app_secret = os.getenv(NH_PLUG_SECRET_ENV, "").strip()
        if not app_key or not app_secret:
            raise DataSourceError(f"{NH_PLUG_KEY_ENV}와 {NH_PLUG_SECRET_ENV}을 설정하면 국내 주식 장중 시세를 조회할 수 있어요.")
        now = self._clock().astimezone(UTC)
        with self._lock:
            if self._token and now + timedelta(minutes=5) < self._token_expires_at:
                return self._token
            if self._load_cached_token(now):
                return self._token
            query = urllib.parse.urlencode({
                "appkey": app_key, "appsecretkey": app_secret, "grant_type": "client_credentials", "scope": "oob",
            })
            request = urllib.request.Request(
                f"{NH_PLUG_BASE_URL}{_TOKEN_PATH}?{query}",
                data=b"",
                headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
                method="POST",
            )
            try:
                body = self._read(request)
            except _Unauthorized:
                raise DataSourceError("NH투자증권이 앱키를 받아들이지 않았어요. 키와 시크릿을 확인해 주세요.") from None
            token = body.get("access_token") if isinstance(body, dict) else None
            if not isinstance(token, str) or not token:
                raise DataSourceError("NH투자증권 접근 토큰을 받지 못했어요.")
            try:
                expires_in = max(600, int(body.get("expires_in", 86400)))  # type: ignore[union-attr]
            except (TypeError, ValueError):
                expires_in = 86400
            self._token = token
            self._token_expires_at = now + timedelta(seconds=expires_in)
            self._save_token()
            return token

    # ---- quotes ------------------------------------------------------------------------

    def _quote(self, path: str, fields: dict[str, str]) -> dict[str, object]:
        if path not in _QUOTE_PATHS:
            raise DataSourceError("시세 조회가 아닌 경로는 호출하지 않아요.")
        for attempt in (0, 1):
            request = urllib.request.Request(
                f"{NH_PLUG_BASE_URL}{path}",
                data=json.dumps({"Input_0": fields}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self._access_token()}",
                },
                method="POST",
            )
            try:
                body = self._read(request)
            except _Unauthorized:
                # A rejected token is the only reason to issue a new one, and only once.
                with self._lock:
                    self._forget_token()
                if attempt == 0:
                    continue
                raise DataSourceError("NH투자증권이 접근 토큰을 받아들이지 않았어요.") from None
            if not isinstance(body, dict):
                raise DataSourceError("NH투자증권 응답 형식이 올바르지 않아요.")
            return body
        raise DataSourceError("NH투자증권 시세를 받지 못했어요.")

    @staticmethod
    def _number(value: object, field: str) -> Decimal:
        try:
            result = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, TypeError):
            raise DataSourceError(f"NH투자증권 응답의 {field} 값이 올바르지 않아요.") from None
        if not result.is_finite():
            raise DataSourceError(f"NH투자증권 응답의 {field} 값이 올바르지 않아요.")
        return result

    def _stock(self, symbol: str) -> str:
        clean = symbol.strip().upper()
        if clean not in NH_PLUG_STOCKS:
            raise DataSourceError("NH투자증권 시세 조회 대상이 아니에요.")
        return clean

    def fetch(self, symbol: str) -> LiveMarketQuote:
        clean = self._stock(symbol)
        body = self._quote(_CURRENT_PRICE, {"market_cd": "KRX", "iem_cd": clean})
        output = body.get("Output_0")
        if not isinstance(output, dict):
            raise DataSourceError(f"NH투자증권 현재가를 받지 못했어요. ({str(body.get('rsp_msg', '')).strip()[:80]})")
        price = self._number(output.get("stck_prpr"), "stck_prpr")
        if price <= 0:
            raise DataSourceError("NH투자증권 현재가가 0 이하예요.")
        # The rate arrives unsigned and the sign code can be blank, so the previous close decides the direction.
        change: Decimal | None = None
        try:
            previous = self._number(output.get("stck_prdy_clpr"), "stck_prdy_clpr")
        except DataSourceError:
            previous = Decimal(0)
        if previous > 0:
            change = ((price - previous) / previous * 100).quantize(Decimal("0.01"))
        elif output.get("prdy_ctrt") not in (None, ""):
            change = self._number(output.get("prdy_ctrt"), "prdy_ctrt")
            if str(output.get("prdy_vrss_sign", "")).strip() in _DOWN_SIGNS:
                change = -abs(change)
        now = self._clock().astimezone(UTC)
        return LiveMarketQuote(
            symbol=clean,
            price=price,
            change_pct=change,
            currency="KRW",
            source="NH투자증권 현재가 조회",
            observed_at=now,
            received_at=now,
            time_label="NH 조회 응답 시각 · 장중 체결 시각 아님",
        )

    def fetch_executions(self, symbol: str, *, count: int = 9999) -> list[NhExecution]:
        """Today's regular-session executions in ascending time order."""
        clean = self._stock(symbol)
        body = self._quote(_CURRENT_EXECUTION, {
            "market_cd": "KRX", "iem_cd": clean, "array_cnt": str(count), "view_main_yn": "Y",
        })
        rows = body.get("Output_0")
        if not isinstance(rows, list):
            return []
        today = self._clock().astimezone(_KST).date()
        ticks: list[NhExecution] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            digits = "".join(ch for ch in str(row.get("bsop_hour", "")) if ch.isdigit())[:6]
            if len(digits) != 6:
                continue
            try:
                at = datetime(
                    today.year, today.month, today.day, int(digits[:2]), int(digits[2:4]), int(digits[4:6]), tzinfo=_KST,
                ).astimezone(UTC)
                price = self._number(row.get("stck_prpr"), "stck_prpr")
                volume = self._number(row.get("cntg_vol"), "cntg_vol")
                cumulative = self._number(row.get("acml_vol"), "acml_vol")
            except (ValueError, DataSourceError):
                continue
            if price > 0 and volume >= 0:
                ticks.append(NhExecution(at, price, volume, cumulative))
        # Cumulative volume only grows, so it orders executions that share a second.
        return sorted(ticks, key=lambda tick: tick.cumulative_volume)


@dataclass(slots=True)
class _SymbolTape:
    day: object
    first_ms: int = 0
    last_cumulative: Decimal = Decimal(-1)
    last_poll: float = float("-inf")
    received_at: datetime = datetime.min.replace(tzinfo=UTC)
    missed: bool = False
    seconds: dict[int, list[Decimal]] = field(default_factory=dict)


class NhLiveBarService:
    """Builds second/minute bars from today's executions, accumulated while the app runs.

    The API returns only the latest 300 executions (well under a minute for a busy stock) and
    has no intraday-bar endpoint, so bars exist only from the first poll onward.
    """

    VENUE = "NH투자증권 체결 · 앱에서 본 뒤부터 누적"

    def __init__(
        self,
        source: NhPlugReadOnlySource,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        min_poll_seconds: float = 0.9,
    ) -> None:
        self._source = source
        self._monotonic = monotonic
        self._clock = clock
        self._min_poll = min_poll_seconds
        self._lock = threading.Lock()
        self._tapes: dict[str, _SymbolTape] = {}

    def _poll(self, symbol: str) -> _SymbolTape:
        now = self._clock().astimezone(UTC)
        day = now.astimezone(_KST).date()
        tape = self._tapes.get(symbol)
        if tape is None or tape.day != day:
            tape = self._tapes[symbol] = _SymbolTape(day=day)
        if self._monotonic() - tape.last_poll < self._min_poll:
            return tape
        tape.last_poll = self._monotonic()
        ticks = self._source.fetch_executions(symbol)
        tape.received_at = now
        fresh = [tick for tick in ticks if tick.cumulative_volume > tape.last_cumulative]
        if fresh and tape.last_cumulative >= 0 and len(fresh) == len(ticks):
            # Every row is new, so executions between two polls were never seen.
            tape.missed = fresh[0].cumulative_volume - fresh[0].volume > tape.last_cumulative
        for tick in fresh:
            key = int(tick.at.timestamp()) * 1000
            if not tape.first_ms:
                tape.first_ms = key
            bucket = tape.seconds.get(key)
            if bucket is None:
                tape.seconds[key] = [tick.price, tick.price, tick.price, tick.price, tick.volume]
            else:
                bucket[1] = max(bucket[1], tick.price)
                bucket[2] = min(bucket[2], tick.price)
                bucket[3] = tick.price
                bucket[4] += tick.volume
            tape.last_cumulative = tick.cumulative_volume
        return tape

    def fetch(self, symbol: str, interval: str) -> LiveBars:
        seconds = LIVE_INTERVALS.get(interval)
        if seconds is None:
            raise DataSourceError("지원하지 않는 봉 단위예요.")
        clean = symbol.strip().upper()
        with self._lock:
            tape = self._poll(clean)
            span = seconds * 1000
            now_ms = int(self._clock().timestamp() * 1000)
            grouped: dict[int, list[Decimal]] = {}
            for key in sorted(tape.seconds):
                start = key - key % span
                # A minute bar that began before the first poll would be missing its early trades.
                if seconds >= 60 and start < tape.first_ms:
                    continue
                o, h, low, c, v = tape.seconds[key]
                bar = grouped.get(start)
                if bar is None:
                    grouped[start] = [o, h, low, c, v]
                else:
                    bar[1], bar[2], bar[3], bar[4] = max(bar[1], h), min(bar[2], low), c, bar[4] + v
            keep = 3600 if seconds < 60 else 600
            bars = tuple(
                LiveBar(start, o, h, low, c, v, closed=start + span <= now_ms)
                for start, (o, h, low, c, v) in list(grouped.items())[-keep:]
            )
            venue = self.VENUE + (" · 일부 체결 누락" if tape.missed else "")
            return LiveBars(bars=bars, venue=venue, received_at=tape.received_at)
