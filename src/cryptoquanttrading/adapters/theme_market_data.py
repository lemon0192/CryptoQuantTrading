"""Bounded, read-only connectors for the local theme desk."""

import json
import os
import re
import urllib.request
from datetime import UTC, date, datetime, timedelta
from html import unescape
from math import isfinite
from threading import Lock
from time import monotonic, sleep
from urllib.parse import quote, urlencode, urlsplit
from xml.etree import ElementTree as ET

from cryptoquanttrading.core.markets.sessions import TZ_NY, TZ_SEOUL, session_open_close_utc
from cryptoquanttrading.core.research.theme_flows import month_end, shift_month
from cryptoquanttrading.domain.instruments import CalendarCode

BENCHMARKS = {"KS": ("^KS11", "코스피"), "KQ": ("^KQ11", "코스닥"), "US": ("^GSPC", "S&P 500")}
PRICE_SOURCE = "Yahoo Finance · 지연 일봉"
SEC_HOME = "https://www.sec.gov/Archives/edgar/data/"
SEC_FUNDS = "https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets"
_sec_lock = Lock()
_last_sec_request = 0.0


def fetch(url: str) -> bytes:
    is_sec = (urlsplit(url).hostname or "").endswith(".sec.gov")
    headers = sec_headers() if is_sec else {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) CryptoQuantTrading/1.0", "Accept": "*/*"}
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=6) as response:
        raw = response.read(10_000_001)
    if len(raw) > 10_000_000:
        raise ValueError("source response too large")
    return raw


def sec_headers() -> dict[str, str]:
    global _last_sec_request
    with _sec_lock:
        sleep(max(0, .45 - (monotonic() - _last_sec_request)))
        _last_sec_request = monotonic()
    return {"User-Agent": os.getenv("CQT_SEC_USER_AGENT", "Mozilla/5.0 (X11; Linux x86_64) CryptoQuantTrading/1.0 (local public data research)"),
            "Accept": "*/*"}


def exchange_calendar(market: str):
    return (CalendarCode.US_EQUITY, TZ_NY) if market == "US" else (CalendarCode.KR_EQUITY, TZ_SEOUL)


def expected_close(market: str, now: datetime) -> str:
    calendar, tz = exchange_calendar(market)
    today = now.astimezone(tz).date()
    for offset in range(14):
        day = today - timedelta(days=offset)
        hours = session_open_close_utc(calendar, day)
        if hours and hours[1] + timedelta(minutes=25) <= now:
            return day.isoformat()
    return ""


def price_history(symbol: str, market: str, now: datetime) -> dict:
    path = f"/v8/finance/chart/{quote(symbol, safe='')}?range=5y&interval=1d"
    for host in ("query2", "query1"):
        url = f"https://{host}.finance.yahoo.com{path}"
        try:
            chart = json.loads(fetch(url))["chart"]["result"][0]
            return parse_price(chart, symbol, market, now)
        except (OSError, ValueError, IndexError, TypeError, KeyError):
            continue
    raise ValueError("마감 시세를 받지 못했어요.")


def parse_price(chart: dict, symbol: str, market: str, now: datetime) -> dict:
    meta = chart["meta"]
    currency = "USD" if market == "US" else "KRW"
    if meta["symbol"] != symbol or meta["currency"] != currency:
        raise ValueError("Unexpected instrument or currency")
    calendar, tz = exchange_calendar(market)
    cutoff = expected_close(market, now)
    data = chart["indicators"]
    closes, volume = data["quote"][0]["close"], data["quote"][0]["volume"]
    adjusted = data.get("adjclose", [{}])[0].get("adjclose")
    is_index = symbol.startswith("^")
    if not adjusted and not is_index:
        raise ValueError("Adjusted closes unavailable")
    rows = {}
    for stamp, close, adj, amount in zip(chart["timestamp"], closes, adjusted or closes, volume, strict=True):
        day = datetime.fromtimestamp(stamp, UTC).astimezone(tz).date()
        if day.isoformat() > cutoff or not session_open_close_utc(calendar, day):
            continue
        if not all(isinstance(n, (int, float)) and isfinite(n) and n > 0 for n in (close, adj)):
            continue
        traded = float(close) * amount if isinstance(amount, (int, float)) and isfinite(amount) and amount > 0 else 0
        if isfinite(traded):
            rows[day.isoformat()] = [adj, traded, close]
    if not rows:
        raise ValueError("No completed sessions")
    return {"bars": dict(sorted(rows.items())), "received": now.isoformat(), "source": PRICE_SOURCE,
            "url": f"https://finance.yahoo.com/quote/{quote(symbol, safe='')}/history/"}


def sec_company(cik: int, symbol: str | None, now: datetime) -> tuple[dict | None, dict]:
    url = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
    body = json.loads(fetch(url))
    if symbol and symbol not in body.get("tickers", []):
        raise ValueError("Company ticker mismatch")
    code, label = body.get("sic"), body.get("sicDescription")
    return ({"source": "SEC EDGAR", "code": code, "label": label,
             "date": now.date().isoformat(), "url": f"https://www.sec.gov/edgar/browse/?CIK={cik}"}
            if code and label else None), body


def annual_section(body: dict, cik: int, as_of: str) -> tuple[str, dict] | None:
    filings = body["filings"]["recent"]
    for form, accession, filed, doc in zip(*(filings[key] for key in (
        "form", "accessionNumber", "filingDate", "primaryDocument",
    )), strict=True):
        if form != "10-K" or filed > as_of or not re.fullmatch(r"[\w.-]+\.html?", doc):
            continue
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            continue
        url = f"{SEC_HOME}{cik}/{accession.replace('-', '')}/{doc}"
        raw = fetch(url).decode(errors="replace")
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", raw)).split())
        # Skip the table of contents. Only Item 1 Business is classification evidence.
        for part in re.split(r"\bitem\s+1\s*[.:]?\s+business\b", text, flags=re.I)[1:]:
            section = re.split(r"\bitem\s+1[a-c]\s*[.:]?\s+", part, maxsplit=1, flags=re.I)[0]
            if len(section) >= 1000:
                return section, {"source": "SEC 연차보고서 · 사업 내용", "date": filed, "url": url}
        return None
    return None


def korea_search(query: str) -> list[dict]:
    params = urlencode({"textCrpNm": query, "currentPage": 1, "searchType": 1})
    raw = fetch(f"https://dart.fss.or.kr/dsae001/search.ax?{params}").decode(errors="replace")
    return [{"registrant": code, "name": unescape(name)} for code, name in
            re.findall(r"select\('(\d{8})'\);\" title=\"([^\"]+?) 기업개황", raw)][:16]


def korea_company(registrant: str, now: datetime) -> tuple[dict, dict]:
    url = f"https://dart.fss.or.kr/dsae001/selectPopup.ax?selectKey={registrant}"
    raw = fetch(url).decode(errors="replace")
    text = " ".join(unescape(re.sub(r"<[^>]+>", " ", raw)).split())
    symbol = re.search(r"종목코드\s+([0-9A-Z]{6})\b", text)
    name = re.search(r"공시회사명\s+(.+?)\s+종목코드", text)
    industry = re.search(r"업종명\s+(.+?)\s+설립일", text)
    market = re.search(r"법인구분\s+(유가증권시장|코스닥시장|코스닥)", text)
    if not (symbol and market and industry):
        raise ValueError("DART listed company unavailable")
    suffix = "KS" if market[1] == "유가증권시장" else "KQ"
    identity = {"symbol": f"{symbol[1]}.{suffix}", "market": suffix, "name": name[1] if name else symbol[1]}
    return identity, {"source": "금융감독원 DART", "label": industry[1], "code": None,
                      "date": now.date().isoformat(), "url": url}


def korea_annual(registrant: str, now: datetime) -> tuple[str, dict] | None:
    host = "https://dart.fss.or.kr"
    params = urlencode({"textCrpCik": registrant, "startDate": shift_month(now.date(), -20).strftime("%Y.%m.%d"),
                        "endDate": now.strftime("%Y.%m.%d"), "publicType": "A001", "currentPage": 1,
                        "maxResults": 20, "sort": "date", "series": "desc"})
    listing = fetch(f"{host}/dsab001/search.ax?{params}").decode(errors="replace")
    receipt = re.search(r'href="/dsaf001/main\.do\?rcpNo=(\d{14})"[^>]*title="[^\"]*사업보고서', listing)
    if not receipt or receipt[1][:8] > now.strftime("%Y%m%d"):
        return None
    url = f"{host}/dsaf001/main.do?rcpNo={receipt[1]}"
    tree = fetch(url).decode(errors="replace")
    evidence = []
    for node in re.finditer(r"\['text'\]\s*=\s*\"[^\"]*(?:사업의 개요|주요 제품 및 서비스)\"[^;]*;(.*?)(?=\bvar node|\.push\(|</script>)", tree, re.S):
        values = dict(re.findall(r"\['(rcpNo|dcmNo|eleId|offset|length|dtd)'\]\s*=\s*\"([\w.]+)\"", node[1]))
        if len(values) != 6 or values["rcpNo"] != receipt[1]:
            continue
        raw = fetch(f"{host}/report/viewer.do?{urlencode(values)}").decode(errors="replace")
        evidence.append(" ".join(unescape(re.sub(r"<[^>]+>", " ", raw)).split()))
        if len(evidence) == 2:
            break
    return (" ".join(evidence), {"source": "DART 사업보고서 · 사업 내용", "url": url,
                                  "date": date.fromisoformat(receipt[1][:8]).isoformat()}) if evidence else None


def filing_index(series: str, cik: int, now: datetime) -> list[dict]:
    found = []
    for form in ("NPORT-P", "NPORT-P/A"):
        params = urlencode({"q": f'"{series}"', "forms": form,
                            "startdt": shift_month(now.date(), -66).isoformat(), "enddt": now.date().isoformat()})
        try:
            found.extend(json.loads(fetch(f"https://efts.sec.gov/LATEST/search-index?{params}"))["hits"]["hits"])
        except (OSError, ValueError, KeyError, TypeError):
            if form == "NPORT-P":
                raise
    result = []
    for item in found:
        doc = item["_source"]
        accession, posted, reported = doc.get("adsh", ""), doc.get("file_date"), doc.get("period_ending")
        if (f"{cik:010d}" in doc.get("ciks", []) and doc.get("form") in {"NPORT-P", "NPORT-P/A"}
                and re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession) and posted and reported
                and reported <= posted <= now.date().isoformat()):
            url = f"{SEC_HOME}{cik}/{accession.replace('-', '')}/primary_doc.xml"
            result.append({"url": url, "published": posted, "report": reported})
    return sorted(result, key=lambda row: row["published"], reverse=True)


def parse_filing(raw: bytes, filing: dict, series: str) -> dict:
    root = ET.fromstring(raw)
    info = root.find(".//{*}genInfo")
    fund = root.find(".//{*}fundInfo")
    if info is None or fund is None or info.findtext("{*}seriesId") != series:
        raise ValueError("Fund series mismatch")
    reported = date.fromisoformat(info.findtext("{*}repPdDate") or "")
    if reported.isoformat() != filing["report"] or month_end(reported) != reported:
        raise ValueError("Fund report date mismatch")
    flows = []
    for index in (1, 2, 3):
        node = fund.find(f".//{{*}}mon{index}Flow")
        if node is None:
            continue
        sales, redemptions = (float(node.attrib[key]) for key in ("sales", "redemption"))
        if all(isfinite(n) and n >= 0 for n in (sales, redemptions)):
            flows.append({**filing, "month": month_end(reported, index - 3).isoformat(),
                          "net": round(sales - redemptions, 2), "sales": sales, "redemptions": redemptions})
    assets = float(fund.findtext("{*}netAssets") or 0)
    return {"flows": flows, "assets": {**filing, "month": filing["report"], "assets": assets}
            if isfinite(assets) and assets > 0 else None}
