"""Free public RSS & FRED macro liquidity collectors (no API key required, P10-2 / P11-A).

Features:
- Parallel source fetching with per-source timeout isolation.
- Consecutive-failure circuit breaker with automatic half-open recovery.
- HTTP ETag / Last-Modified conditional GET cache (304 Not Modified reuse).
- Negation-aware keyword classification with title/body weighting.
- Normalized headline & token-Jaccard deduplication across feeds.
"""

from __future__ import annotations

import csv
import email.utils
import hashlib
import io
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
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
_RUMOR_KEYWORDS = (
    "rumor",
    "unconfirmed",
    "reportedly",
    "sources say",
    "alleged",
    "루머",
    "첩보",
    "소문",
    "미확인",
)

_EN_NEGATION_PREFIX = (
    "not ",
    "no ",
    "never ",
    "unlikely to ",
    "hold off on ",
    "hold off ",
    "rule out ",
    "rules out ",
    "without ",
    "delay ",
    "delays ",
    "pause ",
    "pauses ",
    "cancel ",
    "cancels ",
    "avoid ",
    "against ",
)
_EN_NEGATION_SUFFIX = (" paused", " delayed", " cancelled", " canceled", " unlikely", " ruled out")
_KO_NEGATION_SUFFIX = ("없", "않", "아닌", "안 ", "연기", "유예", "철회", "보류", "신중", "불가", "중단")
_KO_NEGATION_PREFIX = ("비", "무", "불", "미")

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str) -> str:
    return " ".join(_HTML_TAG_RE.sub(" ", raw).split())


def _is_keyword_negated(text_lower: str, match_start: int, match_end: int) -> bool:
    before = text_lower[max(0, match_start - 28) : match_start]
    after = text_lower[match_end : min(len(text_lower), match_end + 18)]

    if any(cue in before for cue in _EN_NEGATION_PREFIX):
        return True
    if any(after.startswith(cue) for cue in _EN_NEGATION_SUFFIX):
        return True
    if any(cue in after[:12] for cue in _KO_NEGATION_SUFFIX):
        return True
    if before.endswith(_KO_NEGATION_PREFIX):
        return True
    return False


def _score_weighted_polarity(text: str, *, weight: int) -> tuple[int, int]:
    lower = text.lower()
    bull_pts = 0
    bear_pts = 0

    for kw in _BULLISH_KEYWORDS:
        for m in re.finditer(re.escape(kw), lower):
            if _is_keyword_negated(lower, m.start(), m.end()):
                bear_pts += weight
            else:
                bull_pts += weight

    for kw in _BEARISH_KEYWORDS:
        for m in re.finditer(re.escape(kw), lower):
            if _is_keyword_negated(lower, m.start(), m.end()):
                bull_pts += weight
            else:
                bear_pts += weight

    return bull_pts, bear_pts


def _default_http_get(url: str, timeout: float) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "CryptoQuantTrading/1.0 (macro-research-readonly)"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


@dataclass(slots=True)
class _CachedHttpEntry:
    body: str
    etag: str | None
    last_modified: str | None
    content_hash: str
    fetched_at: datetime


@dataclass(slots=True)
class _CircuitState:
    consecutive_failures: int = 0
    opened_until_mono: float = 0.0
    last_error: str = ""
    last_ok_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class FeedSourceStatus:
    """Health telemetry for a single external news/macro source."""

    name: str
    kind: str  # "fred" | "rss"
    status: str  # "ok" | "cached" | "circuit_open" | "error"
    item_count: int
    last_ok_at: str
    message: str

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
            "item_count": self.item_count,
            "last_ok_at": self.last_ok_at,
            "message": self.message,
        }


def classify_macro_text(
    text: str,
    *,
    body: str = "",
    default_domain: MacroDomain,
    default_category: LedgerClaimCategory,
) -> tuple[MacroDomain, LedgerClaimCategory, MacroDirection, Decimal]:
    """Negation-aware classifier with title (2x) and body (1x) weighting."""
    combined = f"{text} {body}".strip()
    lower = combined.lower()
    domain = default_domain
    if any(
        k in lower
        for k in ("fed", "fomc", "m2", "rate", "liquidity", "treasury", "ecb", "유동성", "금리", "연준")
    ):
        domain = MacroDomain.LIQUIDITY
    elif any(
        k in lower
        for k in ("tariff", "sanction", "war", "diplom", "china", "iran", "russia", "nato", "관세", "외교", "제재", "휴전", "해협")
    ):
        domain = MacroDomain.DIPLOMACY

    category = default_category
    if any(k in lower for k in _RUMOR_KEYWORDS):
        category = LedgerClaimCategory.UNCONFIRMED_RUMOR

    t_bull, t_bear = _score_weighted_polarity(text, weight=2)
    b_bull, b_bear = _score_weighted_polarity(body, weight=1) if body else (0, 0)
    bull_score = t_bull + b_bull
    bear_score = t_bear + b_bear

    diff = abs(bull_score - bear_score)
    if bull_score > bear_score:
        direction = MacroDirection.BULLISH
        confidence = min(Decimal("0.88"), Decimal("0.45") + Decimal(diff) * Decimal("0.10"))
        impact = confidence
    elif bear_score > bull_score:
        direction = MacroDirection.BEARISH
        confidence = min(Decimal("0.90"), Decimal("0.48") + Decimal(diff) * Decimal("0.10"))
        impact = -confidence
    else:
        direction = MacroDirection.MIXED
        impact = Decimal("0.05")
    return domain, category, direction, impact


def _normalize_headline_tokens(text: str) -> tuple[str, set[str]]:
    cleaned = re.sub(r"\s*[-|–]\s*(reuters|bloomberg|coindesk|bbc|ap|wsj).*$", "", text.lower()).strip()
    alnum = re.sub(r"[^a-z0-9가-힣\s]", " ", cleaned)
    tokens = [tok for tok in alnum.split() if len(tok) >= 2]
    norm = " ".join(tokens)
    return norm, set(tokens)


def deduplicate_macro_items(items: list[MacroIntelItem]) -> list[MacroIntelItem]:
    """Merge duplicate or near-duplicate headlines, keeping highest-trust representative."""
    tier_rank = {
        LedgerClaimCategory.VERIFIED_FACT: 3,
        LedgerClaimCategory.INTERPRETATION: 2,
        LedgerClaimCategory.UNCONFIRMED_RUMOR: 1,
    }
    kept: list[MacroIntelItem] = []
    kept_sigs: list[tuple[str, set[str]]] = []

    ordered = sorted(
        items,
        key=lambda it: (tier_rank.get(it.category, 0), it.published_at),
        reverse=True,
    )
    for item in ordered:
        norm, toks = _normalize_headline_tokens(item.summary)
        is_dup = False
        for prev_norm, prev_toks in kept_sigs:
            if norm and norm == prev_norm:
                is_dup = True
                break
            if toks and prev_toks:
                union_sz = len(toks | prev_toks)
                if union_sz > 0 and (len(toks & prev_toks) / union_sz) >= 0.62:
                    is_dup = True
                    break
        if not is_dup:
            kept.append(item)
            kept_sigs.append((norm, toks))
    return kept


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
            title = _strip_html(node.findtext("title") or "")
            if not title:
                continue
            body_snippet = _strip_html(node.findtext("description") or "")[:300]
            link = (node.findtext("link") or "").strip() or None
            pub_dt = _parse_pubdate(node.findtext("pubDate"), ref_now)
            domain, category, direction, impact = classify_macro_text(
                title,
                body=body_snippet,
                default_domain=default_domain,
                default_category=default_category,
            )
            digest = hashlib.sha1(f"{source_name}:{title}".encode()).hexdigest()[:10]
            items.append(
                MacroIntelItem(
                    intel_id=f"rss-{digest}-{idx}",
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
        title = _strip_html(
            node.findtext("atom:title", namespaces=ns) or node.findtext("title") or ""
        )
        if not title:
            continue
        body_snippet = _strip_html(
            node.findtext("atom:summary", namespaces=ns)
            or node.findtext("summary")
            or node.findtext("atom:content", namespaces=ns)
            or node.findtext("content")
            or ""
        )[:300]
        link_el = node.find("atom:link", ns)
        if link_el is None:
            link_el = node.find("link")
        link = link_el.attrib.get("href") if link_el is not None else None
        updated = (
            node.findtext("atom:updated", namespaces=ns)
            or node.findtext("updated")
            or node.findtext("atom:published", namespaces=ns)
            or node.findtext("published")
        )
        pub_dt = _parse_pubdate(updated, ref_now)
        domain, category, direction, impact = classify_macro_text(
            title,
            body=body_snippet,
            default_domain=default_domain,
            default_category=default_category,
        )
        digest = hashlib.sha1(f"{source_name}:{title}".encode()).hexdigest()[:10]
        items.append(
            MacroIntelItem(
                intel_id=f"atom-{digest}-{idx}",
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
    source_statuses: tuple[FeedSourceStatus, ...] = ()


_GENERAL_NEWS_RELEVANCE_KEYWORDS: tuple[str, ...] = (
    "fed", "fomc", "ecb", "boj", "pboc", "central bank", "interest rate", "inflation", "cpi", "gdp",
    "treasury", "bond", "yield", "dollar", "currency", "tariff", "trade", "sanction", "oil", "opec",
    "energy", "economy", "recession", "stimulus", "debt", "deficit", "stock", "market", "bank",
    "crypto", "bitcoin", "semiconductor", "chip", "ai", "china", "russia", "ukraine", "middle east",
    "iran", "israel", "trump", "white house", "war", "ceasefire", "nuclear",
    "금리", "연준", "물가", "환율", "관세", "무역", "제재", "유가", "경기", "증시", "반도체", "전쟁", "휴전",
)


def _is_market_relevant_news(text: str) -> bool:
    low = text.lower()
    return any(kw in low for kw in _GENERAL_NEWS_RELEVANCE_KEYWORDS)


class MacroFeedCollector:
    """Collect public RSS headlines & FRED CSVs concurrently with ETag cache and circuit breaker."""

    def __init__(
        self,
        *,
        http_get: HttpTextGetter | None = None,
        timeout_seconds: float = 8.0,
        circuit_failure_threshold: int = 2,
        circuit_cooldown_seconds: float = 180.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._http_get = http_get
        self._timeout = timeout_seconds
        self._failure_threshold = max(1, circuit_failure_threshold)
        self._cooldown_seconds = max(1.0, circuit_cooldown_seconds)
        self._mono_clock = clock if clock is not None else time.monotonic
        self._lock = threading.Lock()
        self._http_cache: dict[str, _CachedHttpEntry] = {}
        self._circuits: dict[str, _CircuitState] = {}

    def _fetch_with_cache(self, url: str, ref_now: datetime) -> tuple[str, bool]:
        """Return (text, from_cache). Uses ETag/Last-Modified when using built-in HTTP."""
        if self._http_get is not None:
            body = self._http_get(url, self._timeout)
            digest = hashlib.sha256(body.encode("utf-8", errors="replace")).hexdigest()
            with self._lock:
                prev = self._http_cache.get(url)
                from_cache = prev is not None and prev.content_hash == digest
                self._http_cache[url] = _CachedHttpEntry(
                    body=body,
                    etag=None,
                    last_modified=None,
                    content_hash=digest,
                    fetched_at=ref_now,
                )
            return body, from_cache

        with self._lock:
            cached = self._http_cache.get(url)

        headers = {"User-Agent": "CryptoQuantTrading/1.0 (macro-research-readonly)"}
        if cached is not None:
            if cached.etag:
                headers["If-None-Match"] = cached.etag
            if cached.last_modified:
                headers["If-Modified-Since"] = cached.last_modified

        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                etag = resp.headers.get("ETag") if resp.headers else None
                last_mod = resp.headers.get("Last-Modified") if resp.headers else None
                digest = hashlib.sha256(body.encode("utf-8", errors="replace")).hexdigest()
                with self._lock:
                    prev = self._http_cache.get(url)
                    unchanged = prev is not None and prev.content_hash == digest
                    self._http_cache[url] = _CachedHttpEntry(
                        body=body,
                        etag=etag,
                        last_modified=last_mod,
                        content_hash=digest,
                        fetched_at=ref_now,
                    )
                return body, unchanged
        except urllib.error.HTTPError as exc:
            if exc.code == 304 and cached is not None:
                return cached.body, True
            raise

    def _is_circuit_open(self, url: str) -> bool:
        now_mono = self._mono_clock()
        with self._lock:
            st = self._circuits.get(url)
            return st is not None and st.opened_until_mono > now_mono

    def _record_success(self, url: str, ref_now: datetime) -> None:
        with self._lock:
            st = self._circuits.setdefault(url, _CircuitState())
            st.consecutive_failures = 0
            st.opened_until_mono = 0.0
            st.last_error = ""
            st.last_ok_at = ref_now

    def _record_failure(self, url: str, err: str) -> bool:
        now_mono = self._mono_clock()
        with self._lock:
            st = self._circuits.setdefault(url, _CircuitState())
            st.consecutive_failures += 1
            st.last_error = err
            if st.consecutive_failures >= self._failure_threshold:
                st.opened_until_mono = now_mono + self._cooldown_seconds
                return True
            return False

    def _collect_single_fred(
        self,
        source_name: str,
        url: str,
        series_code: str,
        ref_now: datetime,
    ) -> tuple[list[MacroIntelItem], str | None, str | None, FeedSourceStatus]:
        if self._is_circuit_open(url):
            with self._lock:
                ok_at = self._circuits.get(url, _CircuitState()).last_ok_at
            return (
                [],
                None,
                f"{source_name} 일시 차단 중 (연속 응답 오류로 대기)",
                FeedSourceStatus(
                    name=source_name,
                    kind="fred",
                    status="circuit_open",
                    item_count=0,
                    last_ok_at=ok_at.strftime("%H:%M UTC") if ok_at else "-",
                    message="연속 오류로 일시 대기 중",
                ),
            )
        try:
            csv_text, from_cache = self._fetch_with_cache(url, ref_now)
            item, headline = parse_fred_liquidity_csv(
                csv_text, source_name=source_name, series_code=series_code, now=ref_now
            )
            self._record_success(url, ref_now)
            items = [item] if item is not None else []
            status = "cached" if from_cache else "ok"
            msg = "변경 없음 (캐시 재사용)" if from_cache else f"정상 ({headline})"
            return (
                items,
                headline if item is not None else None,
                None,
                FeedSourceStatus(
                    name=source_name,
                    kind="fred",
                    status=status,
                    item_count=len(items),
                    last_ok_at=ref_now.strftime("%H:%M UTC"),
                    message=msg,
                ),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            tripped = self._record_failure(url, str(exc))
            with self._lock:
                ok_at = self._circuits.get(url, _CircuitState()).last_ok_at
            warn = (
                f"{source_name} 연속 실패로 일시 차단: {exc}"
                if tripped
                else f"{source_name} 수집 건너뜀: {exc}"
            )
            return (
                [],
                None,
                warn,
                FeedSourceStatus(
                    name=source_name,
                    kind="fred",
                    status="circuit_open" if tripped else "error",
                    item_count=0,
                    last_ok_at=ok_at.strftime("%H:%M UTC") if ok_at else "-",
                    message="응답 지연 · 일시 차단" if tripped else "연결 지연",
                ),
            )

    def _collect_single_rss(
        self,
        source_name: str,
        url: str,
        default_domain: MacroDomain,
        default_cat: LedgerClaimCategory,
        ref_now: datetime,
    ) -> tuple[list[MacroIntelItem], str | None, FeedSourceStatus]:
        if self._is_circuit_open(url):
            with self._lock:
                ok_at = self._circuits.get(url, _CircuitState()).last_ok_at
            return (
                [],
                f"{source_name} 일시 차단 중 (연속 응답 오류로 대기)",
                FeedSourceStatus(
                    name=source_name,
                    kind="rss",
                    status="circuit_open",
                    item_count=0,
                    last_ok_at=ok_at.strftime("%H:%M UTC") if ok_at else "-",
                    message="연속 오류로 일시 대기 중",
                ),
            )
        try:
            xml_text, from_cache = self._fetch_with_cache(url, ref_now)
            parsed = parse_rss_feed_xml(
                xml_text,
                source_name=source_name,
                default_domain=default_domain,
                default_category=default_cat,
                limit=8 if "BBC" in source_name else 4,
                now=ref_now,
            )
            if "BBC" in source_name:
                parsed = [it for it in parsed if _is_market_relevant_news(it.summary)][:4]
            self._record_success(url, ref_now)
            status = "cached" if from_cache else "ok"
            msg = f"변경 없음 (캐시 {len(parsed)}건)" if from_cache else f"정상 ({len(parsed)}건)"
            return (
                parsed,
                None,
                FeedSourceStatus(
                    name=source_name,
                    kind="rss",
                    status=status,
                    item_count=len(parsed),
                    last_ok_at=ref_now.strftime("%H:%M UTC"),
                    message=msg,
                ),
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            ET.ParseError,
            ValueError,
        ) as exc:
            tripped = self._record_failure(url, str(exc))
            with self._lock:
                ok_at = self._circuits.get(url, _CircuitState()).last_ok_at
            warn = (
                f"{source_name} 연속 실패로 일시 차단: {exc}"
                if tripped
                else f"{source_name} 수집 건너뜀: {exc}"
            )
            return (
                [],
                warn,
                FeedSourceStatus(
                    name=source_name,
                    kind="rss",
                    status="circuit_open" if tripped else "error",
                    item_count=0,
                    last_ok_at=ok_at.strftime("%H:%M UTC") if ok_at else "-",
                    message="응답 지연 · 일시 차단" if tripped else "연결 지연",
                ),
            )

    def collect_all(self, *, now: datetime | None = None) -> MacroFeedSnapshot:
        ref = (now or datetime.now(tz=UTC)).astimezone(UTC)
        collected: list[MacroIntelItem] = []
        warnings: list[str] = []
        liq_headlines: list[str] = []
        statuses: list[FeedSourceStatus] = []

        total_tasks = len(_DEFAULT_FRED_SOURCES) + len(_DEFAULT_RSS_SOURCES)
        with ThreadPoolExecutor(max_workers=min(6, total_tasks)) as pool:
            fred_futures = {
                pool.submit(self._collect_single_fred, name, url, code, ref): name
                for name, url, code in _DEFAULT_FRED_SOURCES
            }
            rss_futures = {
                pool.submit(self._collect_single_rss, name, url, dom, cat, ref): name
                for name, url, dom, cat in _DEFAULT_RSS_SOURCES
            }

            for fut in as_completed(list(fred_futures.keys()) + list(rss_futures.keys())):
                if fut in fred_futures:
                    items, headline, warn, st = fut.result()
                    collected.extend(items)
                    if headline:
                        liq_headlines.append(headline)
                    if warn:
                        warnings.append(warn)
                    statuses.append(st)
                else:
                    items, warn, st = fut.result()
                    collected.extend(items)
                    if warn:
                        warnings.append(warn)
                    statuses.append(st)

        collected = deduplicate_macro_items(collected)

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
            source_statuses=tuple(sorted(statuses, key=lambda s: (s.kind, s.name))),
        )
