"""Free public RSS & FRED macro liquidity collectors (no API key required, P10-2)."""

from __future__ import annotations

import csv
import email.utils
import io
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from cryptoquanttrading.core.research.evidence import LedgerClaimCategory
from cryptoquanttrading.core.research.macro import (
    MacroDirection,
    MacroDomain,
    MacroIntelItem,
)

HttpTextGetter = Callable[[str, float], str]

_DEFAULT_RSS_SOURCES: tuple[tuple[str, str, MacroDomain, LedgerClaimCategory], ...] = (
    (
        "미 연준 (Fed 공식 RSS)",
        "https://www.federalreserve.gov/feeds/press_all.xml",
        MacroDomain.LIQUIDITY,
        LedgerClaimCategory.VERIFIED_FACT,
    ),
    (
        "BBC World (외교·지정학 RSS)",
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        MacroDomain.DIPLOMACY,
        LedgerClaimCategory.INTERPRETATION,
    ),
    (
        "CoinDesk (크립토·ETF RSS)",
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        MacroDomain.NEWS,
        LedgerClaimCategory.INTERPRETATION,
    ),
)

_DEFAULT_FRED_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("FRED M2 통화량 (WM2NS)", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=WM2NS", "WM2NS"),
    ("FRED 역레포 잔고 (RRPONTSYD)", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=RRPONTSYD", "RRP"),
)

_BULLISH_KEYWORDS = (
    "cut",
    "ease",
    "easing",
    "inflow",
    "approve",
    "expansion",
    "stimulus",
    "truce",
    "ceasefire",
    "deal",
    "rally",
    "growth",
    "buyback",
    "완화",
    "인하",
    "유입",
    "타결",
    "휴전",
    "승인",
    "확대",
)
_BEARISH_KEYWORDS = (
    "hike",
    "tighten",
    "tariff",
    "sanction",
    "war",
    "strike",
    "attack",
    "ban",
    "lawsuit",
    "outflow",
    "inflation",
    "default",
    "crisis",
    "halt",
    "conflict",
    "긴축",
    "인상",
    "관세",
    "제재",
    "전쟁",
    "공격",
    "유출",
    "중단",
    "위기",
)
_RUMOR_KEYWORDS = ("rumor", "unconfirmed", "reportedly", "sources say", "alleged", "루머", "첩보", "소문", "미확인")


def _default_http_get(url: str, timeout: float) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "CryptoQuantTrading/1.0 (macro-research-readonly)"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def classify_macro_text(
    text: str,
    *,
    default_domain: MacroDomain,
    default_category: LedgerClaimCategory,
) -> tuple[MacroDomain, LedgerClaimCategory, MacroDirection, Decimal]:
    """Heuristically classify headline/snippet into domain, category, direction, and impact."""
    lower = text.lower()
    domain = default_domain
    if any(k in lower for k in ("fed", "fomc", "m2", "rate", "liquidity", "treasury", "ecb", "유동성", "금리", "연준")):
        domain = MacroDomain.LIQUIDITY
    elif any(k in lower for k in ("tariff", "sanction", "war", "diplom", "china", "iran", "russia", "nato", "관세", "외교", "제재", "휴전", "해협")):
        domain = MacroDomain.DIPLOMACY

    category = default_category
    if any(k in lower for k in _RUMOR_KEYWORDS):
        category = LedgerClaimCategory.UNCONFIRMED_RUMOR

    bull_hits = sum(1 for k in _BULLISH_KEYWORDS if k in lower)
    bear_hits = sum(1 for k in _BEARISH_KEYWORDS if k in lower)
    if bull_hits > bear_hits:
        direction = MacroDirection.BULLISH
        impact = Decimal("0.55")
    elif bear_hits > bull_hits:
        direction = MacroDirection.BEARISH
        impact = Decimal("-0.60")
    else:
        direction = MacroDirection.MIXED
        impact = Decimal("0.05")
    return domain, category, direction, impact


def _parse_pubdate(raw: str | None, fallback: datetime) -> datetime:
    if not raw:
        return fallback
    try:
        dt = email.utils.parsedate_to_datetime(raw.strip())
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (TypeError, ValueError):
        pass
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError:
        return fallback


def parse_rss_feed_xml(
    xml_text: str,
    *,
    source_name: str,
    default_domain: MacroDomain,
    default_category: LedgerClaimCategory,
    limit: int = 4,
    now: datetime | None = None,
) -> list[MacroIntelItem]:
    """Parse RSS 2.0 or Atom XML into MacroIntelItem entries."""
    ref_now = now or datetime.now(tz=UTC)
    root = ET.fromstring(xml_text)
    items: list[MacroIntelItem] = []

    rss_items = root.findall(".//item")
    if rss_items:
        for idx, node in enumerate(rss_items[:limit]):
            title = (node.findtext("title") or "").strip()
            if not title:
                continue
            link = (node.findtext("link") or "").strip() or None
            pub_dt = _parse_pubdate(node.findtext("pubDate"), ref_now)
            domain, category, direction, impact = classify_macro_text(
                title,
                default_domain=default_domain,
                default_category=default_category,
            )
            items.append(
                MacroIntelItem(
                    intel_id=f"rss-{abs(hash((source_name, title))) % 10_000_000}-{idx}",
                    domain=domain,
                    category=category,
                    direction=direction,
                    impact_score=impact,
                    source_name=source_name,
                    summary=title[:220],
                    published_at=pub_dt,
                    source_url=link,
                )
            )
        return items

    # Atom fallback
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    atom_entries = root.findall(".//atom:entry", ns) or root.findall(".//entry")
    for idx, node in enumerate(atom_entries[:limit]):
        title = (node.findtext("atom:title", namespaces=ns) or node.findtext("title") or "").strip()
        if not title:
            continue
        updated = node.findtext("atom:updated", namespaces=ns) or node.findtext("updated")
        pub_dt = _parse_pubdate(updated, ref_now)
        domain, category, direction, impact = classify_macro_text(
            title,
            default_domain=default_domain,
            default_category=default_category,
        )
        items.append(
            MacroIntelItem(
                intel_id=f"atom-{abs(hash((source_name, title))) % 10_000_000}-{idx}",
                domain=domain,
                category=category,
                direction=direction,
                impact_score=impact,
                source_name=source_name,
                summary=title[:220],
                published_at=pub_dt,
            )
        )
    return items


def parse_fred_liquidity_csv(
    csv_text: str,
    *,
    source_name: str,
    series_code: str,
    now: datetime | None = None,
) -> tuple[MacroIntelItem | None, str]:
    """Parse FRED CSV series and compute directional liquidity delta."""
    ref_now = now or datetime.now(tz=UTC)
    reader = csv.reader(io.StringIO(csv_text))
    rows: list[tuple[str, Decimal]] = []
    for row in reader:
        if len(row) < 2 or row[0].upper() == "DATE" or row[1].strip() in {"", "."}:
            continue
        try:
            rows.append((row[0].strip(), Decimal(row[1].strip())))
        except InvalidOperation:
            continue
    if len(rows) < 2:
        return None, "데이터 부족"

    prev_date, prev_val = rows[-2]
    cur_date, cur_val = rows[-1]
    delta = cur_val - prev_val
    pct = (delta / prev_val * Decimal("100")) if prev_val > Decimal("0") else Decimal("0")

    # For RRP (Reverse Repo), falling RRP releases liquidity into markets (bullish)
    if series_code == "RRP":
        bullish = delta <= Decimal("0")
        summary = (
            f"연준 역레포(RRP) {cur_date} 기준 {cur_val:,.1f}B "
            f"({delta:+,.1f}B — {'유동성 방출/호재' if bullish else '유동성 흡수/경계'})"
        )
        headline = f"RRP {cur_val:,.0f}B ({delta:+.1f}B)"
    else:
        bullish = delta >= Decimal("0")
        summary = (
            f"{series_code} {cur_date} 기준 {cur_val:,.1f} "
            f"({prev_date} 대비 {pct:+.2f}% — {'통화량 완화' if bullish else '통화량 위축'})"
        )
        headline = f"{series_code} {pct:+.2f}%"

    item = MacroIntelItem(
        intel_id=f"fred-{series_code.lower()}-{cur_date}",
        domain=MacroDomain.LIQUIDITY,
        category=LedgerClaimCategory.VERIFIED_FACT,
        direction=MacroDirection.BULLISH if bullish else MacroDirection.BEARISH,
        impact_score=Decimal("0.68") if bullish else Decimal("-0.55"),
        source_name=source_name,
        summary=summary,
        published_at=ref_now,
        source_url=f"https://fred.stlouisfed.org/series/{series_code}",
    )
    return item, headline


def default_seed_macro_items(now: datetime | None = None) -> list[MacroIntelItem]:
    """Deterministic initial macro sample set shown before live collection runs."""
    ref = (now or datetime.now(tz=UTC)).astimezone(UTC)
    return [
        MacroIntelItem(
            intel_id="seed-liq-1",
            domain=MacroDomain.LIQUIDITY,
            category=LedgerClaimCategory.VERIFIED_FACT,
            direction=MacroDirection.BULLISH,
            impact_score=Decimal("0.70"),
            source_name="샘플 · FRED 유동성 지표",
            summary="미 연준 역레포(RRP) 잔고 감소 및 달러 순유동성 유입세 유지 (자동 수집 버튼으로 최신화 가능)",
            published_at=ref - timedelta(minutes=25),
            bar_offset=4,
        ),
        MacroIntelItem(
            intel_id="seed-geo-1",
            domain=MacroDomain.DIPLOMACY,
            category=LedgerClaimCategory.UNCONFIRMED_RUMOR,
            direction=MacroDirection.BEARISH,
            impact_score=Decimal("-0.65"),
            source_name="샘플 · 외교 첩보(미확인)",
            summary="주요국 관세·핵심 광물 협상 실무 라인 지연 루머 (공식 확인 전 단계)",
            published_at=ref - timedelta(minutes=12),
            bar_offset=10,
        ),
        MacroIntelItem(
            intel_id="seed-news-1",
            domain=MacroDomain.NEWS,
            category=LedgerClaimCategory.VERIFIED_FACT,
            direction=MacroDirection.BULLISH,
            impact_score=Decimal("0.45"),
            source_name="샘플 · 기관 수급 브리핑",
            summary="미국 현물 비트코인 ETF 순유입 흐름 지속 및 변동성 안정",
            published_at=ref - timedelta(minutes=40),
            bar_offset=13,
        ),
    ]


@dataclass(frozen=True, slots=True)
class MacroFeedSnapshot:
    """Aggregated result of collecting free public RSS and FRED liquidity sources."""

    items: tuple[MacroIntelItem, ...]
    liquidity_headline: str
    diplomacy_headline: str
    news_headline: str
    warnings: tuple[str, ...]
    fetched_at: datetime


class MacroFeedCollector:
    """Collect public RSS headlines and FRED liquidity CSVs with graceful fallback."""

    def __init__(self, *, http_get: HttpTextGetter | None = None, timeout_seconds: float = 8.0) -> None:
        self._http_get = http_get if http_get is not None else _default_http_get
        self._timeout = timeout_seconds

    def collect_all(self, *, now: datetime | None = None) -> MacroFeedSnapshot:
        ref = (now or datetime.now(tz=UTC)).astimezone(UTC)
        collected: list[MacroIntelItem] = []
        warnings: list[str] = []
        liq_headlines: list[str] = []

        for source_name, url, series_code in _DEFAULT_FRED_SOURCES:
            try:
                csv_text = self._http_get(url, self._timeout)
                item, headline = parse_fred_liquidity_csv(
                    csv_text, source_name=source_name, series_code=series_code, now=ref
                )
                if item is not None:
                    collected.append(item)
                    liq_headlines.append(headline)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                warnings.append(f"{source_name} 수집 건너뜀: {exc}")

        for source_name, url, default_domain, default_cat in _DEFAULT_RSS_SOURCES:
            try:
                xml_text = self._http_get(url, self._timeout)
                collected.extend(
                    parse_rss_feed_xml(
                        xml_text,
                        source_name=source_name,
                        default_domain=default_domain,
                        default_category=default_cat,
                        limit=3,
                        now=ref,
                    )
                )
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                ET.ParseError,
                ValueError,
            ) as exc:
                warnings.append(f"{source_name} 수집 건너뜀: {exc}")

        if not collected:
            collected = default_seed_macro_items(ref)
            warnings.append("오프라인/네트워크 제한으로 기본 샘플 브리핑을 표시합니다.")

        collected.sort(key=lambda it: it.published_at, reverse=True)
        liq_count = sum(1 for it in collected if it.domain is MacroDomain.LIQUIDITY)
        geo_count = sum(1 for it in collected if it.domain is MacroDomain.DIPLOMACY)
        news_count = sum(1 for it in collected if it.domain is MacroDomain.NEWS)

        return MacroFeedSnapshot(
            items=tuple(collected),
            liquidity_headline=", ".join(liq_headlines) if liq_headlines else f"유동성 신호 {liq_count}건",
            diplomacy_headline=f"외교·지정학 {geo_count}건 감시",
            news_headline=f"뉴스·정책 {news_count}건 수집",
            warnings=tuple(warnings),
            fetched_at=ref,
        )
