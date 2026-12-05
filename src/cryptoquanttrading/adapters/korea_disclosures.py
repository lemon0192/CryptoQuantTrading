"""Financial Supervisory Service public company RSS (no credentials)."""

from __future__ import annotations

import re
import urllib.request
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from cryptoquanttrading.errors import DataSourceError

DART_COMPANIES = {"005930": ("00126380", "삼성전자"), "000660": ("00164779", "SK하이닉스")}
DART_GUIDE = "https://dart.fss.or.kr/introduction/content6.do"
DART_HOST = "dart.fss.or.kr"


def _classify(title: str) -> tuple[str, bool] | None:
    text = re.sub(r"[\sㆍ·]", "", title)
    if any(word in text for word in ("유상증자", "전환사채", "신주인수권부사채")):
        # Cancellation, retirement and conversion-price amendments are not fresh share issuance.
        flag = any(word in text for word in ("유상증자", "발행결정")) and not any(
            word in text for word in ("철회", "취소", "소각", "상환", "만기전취득", "발행결과")
        )
        return "자금 조달", flag
    if "자기주식" in text or "자사주" in text:
        return "자사주", False
    if "주요사항보고" in text or any(word in text for word in (
        "영업실적", "실적전망", "매출액또는손익구조", "조회공시요구", "풍문또는보도에대한해명", "기업가치제고계획",
    )):
        return "주요 공시", False
    return None


def parse_company_rss(raw: bytes, symbol: str, *, as_of: datetime) -> list[dict[str, object]]:
    """Parse only the verified company feed; normalize receipt links to official HTTPS."""
    company = DART_COMPANIES[symbol][1]
    try:
        channel = ElementTree.fromstring(raw).find("channel")
    except ElementTree.ParseError as exc:
        raise DataSourceError("DART 공시 응답을 읽지 못했어요.") from exc
    if channel is None or company not in (channel.findtext("title") or "").replace(" ", ""):
        raise DataSourceError("선택한 회사의 DART 공시를 받지 못했어요.")

    rows: dict[str, dict[str, object]] = {}
    for item in channel.findall("item"):
        title = " ".join((item.findtext("title") or "").partition(" - ")[2].split())
        kind = _classify(title)
        if not kind:
            continue
        try:
            link = urlsplit(item.findtext("link") or "")
            receipt = parse_qs(link.query).get("rcpNo", [""])[0]
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            if published.tzinfo is None or link.hostname != DART_HOST or not re.fullmatch(r"[0-9]{14}", receipt):
                raise ValueError("missing publication metadata")
        except (TypeError, ValueError, OverflowError) as exc:
            raise DataSourceError("DART 주요 공시의 발표 시각 또는 원문을 확인할 수 없어요.") from exc
        if published > as_of:
            continue
        category, dilution = kind
        rows.setdefault(receipt, {
            "receipt": receipt, "symbol": symbol, "company": company, "title": title,
            "category": category, "dilution_risk": dilution,
            "correction": bool(re.search(r"^\s*\[[^\]]*정정[^\]]*\]", title)),
            "published_at": published.astimezone(UTC).isoformat(),
            "url": f"https://{DART_HOST}/dsaf001/main.do?rcpNo={receipt}",
        })
    return sorted(rows.values(), key=lambda row: str(row["published_at"]), reverse=True)


def fetch_company_disclosures(symbol: str, as_of: datetime) -> list[dict[str, object]]:
    code, _ = DART_COMPANIES[symbol]
    request = urllib.request.Request(
        f"https://{DART_HOST}/api/companyRSS.xml?crpCd={code}",
        headers={"User-Agent": "CryptoQuantTrading/1.6 (read-only public RSS)", "Accept": "application/rss+xml, application/xml"},
    )
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            body = response.read(1_000_001)
    except (OSError, TimeoutError) as exc:
        raise DataSourceError("DART에서 새 공시를 받지 못했어요.") from exc
    if len(body) > 1_000_000:
        raise DataSourceError("DART 응답이 너무 커서 읽지 못했어요.")
    return parse_company_rss(body, symbol, as_of=as_of)
