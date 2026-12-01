"""Phase 15 regulatory disclosure adapters: SEC EDGAR (8-K, 10-Q, Form 4) & DART OpenAPI.

Read-only network adapters with strict rate limiting, User-Agent contact enforcement
for SEC EDGAR, and clean deterministic offline fallbacks. Zero order endpoints.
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
from datetime import UTC, datetime
from typing import Any

from cryptoquanttrading.core.research.disclosures import (
    DisclosureRecord,
    DisclosureSource,
    classify_disclosure,
)
from cryptoquanttrading.errors import ValidationError

_DEFAULT_SEC_USER_AGENT = os.environ.get("CQT_SEC_USER_AGENT", "CryptoQuantTrading/1.6 research@local.invalid")
_SEC_MIN_INTERVAL_SEC = 0.12  # <= ~8 req/sec (under SEC 10 req/sec fair access limit)


class _SecRateLimiter:
    def __init__(self, min_interval_sec: float = _SEC_MIN_INTERVAL_SEC) -> None:
        self._min_interval = min_interval_sec
        self._lock = threading.Lock()
        self._last_call = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait_for = self._min_interval - (now - self._last_call)
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_call = time.monotonic()


_SEC_LIMITER = _SecRateLimiter()


def validate_sec_user_agent(user_agent: str) -> str:
    """Ensure SEC EDGAR User-Agent includes app name and contact identifier (email/URL)."""
    clean = user_agent.strip()
    if not clean or ("@" not in clean and "http" not in clean.lower()):
        raise ValidationError("SEC EDGAR 요청에는 연락처가 포함된 User-Agent가 필요합니다.")
    return clean


def _http_get_text(url: str, *, headers: dict[str, str] | None = None, timeout: float = 6.0) -> str:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "CryptoQuantTrading/1.6"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_sec_submissions_json(
    raw_json: str,
    *,
    symbol: str,
    company_name: str,
    cik: str,
    limit: int = 8,
    allowed_forms: frozenset[str] = frozenset({"8-K", "10-Q", "10-K", "4", "S-3"}),
) -> list[DisclosureRecord]:
    """Parse SEC data.sec.gov/submissions/CIK{cik}.json recent filings."""
    payload = json.loads(raw_json)
    recent = payload.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    dates = recent.get("filingDate", [])
    acc_nums = recent.get("accessionNumber", [])
    prim_docs = recent.get("primaryDocument", [])
    descriptions = recent.get("primaryDocDescription", [])

    cik_clean = str(int(cik)) if cik.isdigit() else cik.lstrip("0") or cik
    records: list[DisclosureRecord] = []
    for idx, form in enumerate(forms):
        form_str = str(form).strip().upper()
        if form_str not in allowed_forms:
            continue
        date_str = str(dates[idx]) if idx < len(dates) else ""
        try:
            pub_dt = datetime.strptime(date_str, "%Y-%m-%d").replace(hour=21, tzinfo=UTC)
        except ValueError:
            continue
        acc = str(acc_nums[idx]) if idx < len(acc_nums) else f"{idx}"
        doc = str(prim_docs[idx]) if idx < len(prim_docs) else ""
        desc = str(descriptions[idx]) if idx < len(descriptions) else ""
        label_form = "Form 4" if form_str == "4" else form_str
        title = desc.strip() or f"{company_name} {label_form} 공시 접수 ({date_str})"
        acc_no_dash = acc.replace("-", "")
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{acc_no_dash}/{doc}"
            if acc_no_dash and doc
            else ""
        )
        records.append(
            classify_disclosure(
                disclosure_id=f"sec-{symbol.lower()}-{acc}",
                symbol=symbol,
                company_name=company_name,
                source=DisclosureSource.SEC_EDGAR,
                form_type=label_form,
                title=title,
                summary=desc or title,
                published_at_utc=pub_dt,
                available_at_utc=pub_dt,
                url=url,
            )
        )
        if len(records) >= limit:
            break
    return records


def fetch_sec_edgar_filings(
    *,
    cik: str,
    symbol: str,
    company_name: str,
    user_agent: str = _DEFAULT_SEC_USER_AGENT,
    limit: int = 5,
    http_get: Callable[[str, dict[str, str], float], str] | None = None,
    timeout: float = 6.0,
) -> tuple[list[DisclosureRecord], str]:
    """Fetch SEC EDGAR submissions JSON with contact header and rate limiter."""
    ua = validate_sec_user_agent(user_agent)
    cik_padded = cik.strip().zfill(10)
    url = f"https://data.sec.gov/submissions/CIK{cik_padded}.json"
    _SEC_LIMITER.wait()
    getter = http_get or (lambda u, h, t: _http_get_text(u, headers=h, timeout=t))
    try:
        raw = getter(url, {"User-Agent": ua, "Accept": "application/json"}, timeout)
        rows = parse_sec_submissions_json(raw, symbol=symbol, company_name=company_name, cik=cik_padded, limit=limit)
        return rows, "ok"
    except (OSError, urllib.error.URLError, ValueError, json.JSONDecodeError) as exc:
        return [], f"SEC EDGAR 조회 지연: {type(exc).__name__}"


def parse_dart_list_json(raw_json: str, *, limit: int = 10) -> list[DisclosureRecord]:
    """Parse DART OpenAPI `list.json` response into `DisclosureRecord` entries."""
    payload: dict[str, Any] = json.loads(raw_json)
    if str(payload.get("status", "")) not in {"000", ""}:
        return []
    items = payload.get("list") or []
    records: list[DisclosureRecord] = []
    for row in items:
        rcept_no = str(row.get("rcept_no", "")).strip()
        corp_name = str(row.get("corp_name", "")).strip()
        stock_code = str(row.get("stock_code", "")).strip() or corp_name
        report_nm = str(row.get("report_nm", "")).strip()
        rcept_dt = str(row.get("rcept_dt", "")).strip()
        if not report_nm or not rcept_dt:
            continue
        try:
            # DART rcept_dt is YYYYMMDD (KST business day -> UTC 00:00 conservative)
            pub_dt = datetime.strptime(rcept_dt, "%Y%m%d").replace(tzinfo=UTC)
        except ValueError:
            continue
        url = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}" if rcept_no else ""
        records.append(
            classify_disclosure(
                disclosure_id=f"dart-{rcept_no or len(records)}",
                symbol=stock_code,
                company_name=corp_name or stock_code,
                source=DisclosureSource.DART,
                form_type="DART 공시",
                title=report_nm,
                summary=f"{corp_name} — {report_nm}",
                published_at_utc=pub_dt,
                available_at_utc=pub_dt,
                url=url,
            )
        )
        if len(records) >= limit:
            break
    return records


def fetch_dart_disclosures(
    *,
    api_key: str | None = None,
    corp_code: str = "",
    limit: int = 8,
    http_get: Callable[[str, dict[str, str], float], str] | None = None,
    timeout: float = 6.0,
) -> tuple[list[DisclosureRecord], str]:
    """Fetch recent DART OpenAPI filings if API key is configured; else offline notice."""
    key = (api_key if api_key is not None else os.environ.get("DART_API_KEY", "")).strip()
    if not key:
        return [], "DART_API_KEY 미설정 — 예시·내장 공시 규격으로 동작"
    params: dict[str, str] = {"crtfc_key": key, "page_count": str(max(1, min(100, limit)))}
    if corp_code.strip():
        params["corp_code"] = corp_code.strip()
    url = "https://opendart.fss.or.kr/api/list.json?" + urllib.parse.urlencode(params)
    getter = http_get or (lambda u, h, t: _http_get_text(u, headers=h, timeout=t))
    try:
        raw = getter(url, {"User-Agent": "CryptoQuantTrading/1.6"}, timeout)
        rows = parse_dart_list_json(raw, limit=limit)
        return rows, "ok"
    except (OSError, urllib.error.URLError, ValueError, json.JSONDecodeError) as exc:
        return [], f"DART OpenAPI 조회 지연: {type(exc).__name__}"


def build_seed_disclosures(now_utc: datetime | None = None) -> list[DisclosureRecord]:
    """Deterministic fallback disclosures shown when offline or keys are unconfigured."""
    ref = now_utc.astimezone(UTC) if now_utc and now_utc.tzinfo else (now_utc or datetime.now(tz=UTC))
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    return [
        classify_disclosure(
            disclosure_id="seed-dart-005930-earnings",
            symbol="005930",
            company_name="삼성전자",
            source=DisclosureSource.DART,
            form_type="잠정실적",
            title="[예시] 연결재무제표 기준 영업이익 잠정실적 공시",
            summary="반도체 부문 수익성 개선이 반영된 분기 잠정실적 참고 사례입니다.",
            published_at_utc=ref,
            available_at_utc=ref,
            is_example=True,
        ),
        classify_disclosure(
            disclosure_id="seed-sec-nvda-10q",
            symbol="NVDA",
            company_name="NVIDIA",
            source=DisclosureSource.SEC_EDGAR,
            form_type="10-Q",
            title="[Sample] Quarterly Report 10-Q filing summary",
            summary="Data center revenue growth disclosed in Form 10-Q.",
            published_at_utc=ref,
            available_at_utc=ref,
            is_example=True,
        ),
    ]
