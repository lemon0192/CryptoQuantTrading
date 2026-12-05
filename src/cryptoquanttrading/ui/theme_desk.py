"""Local theme observation desk, independent of the trading and AI workspaces."""

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date, datetime, timedelta
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from cryptoquanttrading.adapters import theme_market_data as data
from cryptoquanttrading.adapters import theme_sec_bulk as nport
from cryptoquanttrading.adapters.theme_sec_snapshot import disclosed_snapshot
from cryptoquanttrading.adapters.theme_universe import (
    FUNDS,
    KR,
    KR_TERMS,
    REVIEW,
    REVIEWED_BUSINESS,
    STRUCTURAL,
    US,
    US_TERMS,
)
from cryptoquanttrading.core.research.theme_flows import (
    PERIODS,
    THEMES,
    basket,
    classify,
    fund_window,
    measure,
    month_end,
    public_fund_months,
)
from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.storage.theme_store import ThemeStore

_SOURCE_ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, ParseError, BadZipFile)
_MARKETS = {"all": {"KS", "KQ", "US"}, "kr": {"KS", "KQ"}, "us": {"US"}}
_SEED = {
    **{code: {"symbol": code, "market": code[-2:], "name": name, "registrant": registrant, "type": "stock"}
       for code, (name, registrant) in KR.items()},
    **{code: {"symbol": code, "market": "US", "name": name, "registrant": cik, "type": "stock"}
       for code, (name, cik) in US.items()},
    **{code: {"symbol": code, "market": "US", "name": f"{code} ETF", "type": "etf"} for code in FUNDS},
}


def _reviewed(code: str, as_of: str) -> tuple[list[str], dict] | None:
    known = REVIEWED_BUSINESS.get(code)
    if known and known[0] <= as_of:
        day, source, url, activities = known
        return list(activities), {"source": source, "url": url, "date": day}
    return None


class ThemeDesk:
    def __init__(self, store: ThemeStore, live: bool) -> None:
        self.store, self.live = store, live
        self._lock = RLock()
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="theme-desk")
        self._prices = store.all_cache("price")
        self._profiles = store.all_cache("profile")
        self._funds = {series: {"filings": filings} for series, filings in disclosed_snapshot().items()}
        for series, cached in store.all_cache("fund").items():
            self._funds[series] = {**cached, "filings": {**self._funds.get(series, {}).get("filings", {}), **cached["filings"]}}
        self._jobs: set[str] = set()
        self._closed = False
        self._attempts: dict[str, datetime] = {}
        self._failed: dict[str, int] = {}
        self._price_failures: set[str] = set()
        self._signature: tuple = ()

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)

    def start(self, *, force: bool = False) -> None:
        if not self.live:
            return
        now = datetime.now(UTC)
        signature = tuple(data.expected_close(market, now) for market in data.BENCHMARKS)
        with self._lock:
            if self._closed:
                return
            jobs = {"price": (self._refresh_prices, timedelta(hours=2)),
                    "profile": (self._refresh_profiles, timedelta(days=1)),
                    "fund": (self._refresh_funds, timedelta(hours=8))}
            for key, (fn, wait) in jobs.items():
                last = self._attempts.get(key)
                new_close = key == "price" and signature != self._signature
                if key not in self._jobs and (force or new_close or not last or now - last >= wait):
                    self._jobs.add(key)
                    self._attempts[key] = now
                    if key == "price":
                        self._signature = signature
                    self._pool.submit(self._run, key, fn, now, force)

    def _run(self, key, fn, now, force):
        try:
            count, changed = fn(now, force)
        except _SOURCE_ERRORS:
            count, changed = 1, False
        finally:
            with self._lock:
                self._jobs.discard(key)
                if "count" in locals():
                    self._failed[key] = count
        if changed and not self._closed:
            self._capture()

    def _capture(self) -> None:
        now = datetime.now(UTC)
        with self._lock:
            observed = bool(self._prices)
        if observed:
            # The archive is a point-in-time weekly comparison, never restated using today's universe.
            archived = self.board("all", "1w", now=now)
            self.store.observe(now.isoformat(timespec="microseconds"), archived)

    def _persist(self, kind, key, value, now):
        self.store.put(kind, key, now.isoformat(), value)
        with self._lock:
            cache = {"price": self._prices, "fund": self._funds, "profile": self._profiles}[kind]
            cache[key] = value

    def _refresh_prices(self, now, force):
        watch = {code: seed["market"] for code, seed in _SEED.items() if seed["type"] == "stock"}
        with self._lock:
            lookup = dict(self._profiles)
        for custom in self.store.customs():
            if not custom["hidden"]:
                watch.update({code: (lookup.get(code) or _SEED[code])["market"] for code in custom["symbols"]})
        watch = {**{code: market for market, (code, _) in data.BENCHMARKS.items()}, **watch}
        changed, failed = False, set()

        def refresh(code, market):
            cached = self._prices.get(code)
            last = next(reversed(cached["bars"]), "") if cached else ""
            if self._closed or (not force and last and last == data.expected_close(market, now) and len(cached["bars"][last]) > 2):
                return False
            value = data.price_history(code, market, now)
            if next(reversed(value["bars"])) < last:
                raise ValueError("Source returned older price history")
            self._persist("price", code, value, now)
            return not cached or value["bars"] != cached["bars"]

        with ThreadPoolExecutor(max_workers=5) as pool:
            pending = {pool.submit(refresh, code, market): code for code, market in watch.items()}
            for job in as_completed(pending):
                try:
                    changed = job.result() or changed
                except _SOURCE_ERRORS:
                    failed.add(pending[job])
        with self._lock:
            self._price_failures = failed
        return len(failed), changed

    def _resolve(self, seed: dict, now: datetime, *, force: bool = False) -> dict:
        code, market = seed["symbol"], seed["market"]
        old = self._profiles.get(code)
        if old and not force and old.get("checked", "")[:10] == now.date().isoformat():
            return old
        industry, filed, name = None, None, seed["name"]
        try:
            if market == "US":
                industry, document = data.sec_company(seed["registrant"], code, now)
                name = document.get("name") or name
            else:
                identity, industry = data.korea_company(seed["registrant"], now)
                if identity["symbol"] != code:
                    raise ValueError("DART symbol mismatch")
                name = identity["name"]
        except _SOURCE_ERRORS:
            if old:
                return old
            raise ValueError("공식 종목 정보를 받지 못했어요.") from None
        try:
            filed = (data.annual_section(document, seed["registrant"], now.date().isoformat()) if market == "US"
                     else data.korea_annual(seed["registrant"], now))
        except _SOURCE_ERRORS:
            pass
        facts, evidence = [], None
        if filed:
            text, evidence = filed
            facts = [fact for fact, pattern in (US_TERMS if market == "US" else KR_TERMS).items()
                     if re.search(pattern, text, re.I)]
        elif old and old.get("report"):
            facts, evidence = old["facts"], old["report"]
        reviewed = _reviewed(code, now.date().isoformat())
        if reviewed and not facts and (not evidence or evidence["date"] <= reviewed[1]["date"]):
            facts, evidence = reviewed
        value = {**seed, "official_name": name, "industry": industry, "facts": facts, "report": evidence,
                 "checked": now.isoformat()}
        self._persist("profile", code, value, now)
        return value

    def _refresh_profiles(self, now, force):
        def refresh(seed):
            if self._closed:
                return False
            before = self._profiles.get(seed["symbol"], {})
            after = self._resolve(seed, now, force=force)
            return any(after.get(field) != before.get(field) for field in ("facts", "report", "industry"))

        failed, changed = 0, False
        with ThreadPoolExecutor(max_workers=5) as pool:
            pending = [pool.submit(refresh, seed) for seed in _SEED.values() if seed["type"] == "stock"]
            for job in as_completed(pending):
                try:
                    changed = job.result() or changed
                except _SOURCE_ERRORS:
                    failed += 1
        return failed, changed

    def _refresh_funds(self, now, force):
        failed, changed = 0, False
        series_ciks = {series: cik for _, cik, series in FUNDS.values()}
        codes = {series: code for code, (_, _, series) in FUNDS.items()}
        archives = nport.releases()[:22]
        for offset, quarter in enumerate(archives):
            if self._closed:
                break
            cached = self.store.cache("fund_release", quarter)
            if cached and (offset > 1 or (not force and now - datetime.fromisoformat(cached[0]) < timedelta(days=7))):
                continue
            try:
                for series, found in nport.quarter_dataset(quarter, series_ciks).items():
                    old = self._funds.get(series, {}).get("filings", {})
                    filings = {**old, **found}
                    changed = changed or filings != old
                    self._persist("fund", series, {"code": codes[series], "filings": filings, "checked": now.isoformat()}, now)
                self.store.put("fund_release", quarter, now.isoformat(), {"collected": True})
            except _SOURCE_ERRORS:
                failed += 1
                if failed >= 3 and offset == 2:
                    break
        return failed, changed

    def instrument(self, code: str, profile: dict | None = None) -> dict | None:
        row = profile or self._profiles.get(code) or _SEED.get(code)
        if not row:
            return None
        facts, proof = row.get("facts", []), row.get("report")
        reviewed = _reviewed(code, date.today().isoformat())
        if not facts and reviewed and (not proof or proof["date"] <= reviewed[1]["date"]):
            facts, proof = reviewed
        themes = classify(facts, row.get("industry"), proof)
        return {"symbol": code, "market": row["market"], "name": row["name"], "type": row["type"],
                "official_name": row.get("official_name"), "industry": row.get("industry"), "themes": themes,
                "state": "verified" if themes else "unclassified" if proof or row["type"] == "etf" else "review"}

    def _extended_search(self, query: str, now):
        seeds = []
        if re.search(r"[가-힣]", query) or re.fullmatch(r"\d{6}", query):
            for result in data.korea_search(query)[:5]:
                try:
                    item, _ = data.korea_company(result["registrant"], now)
                    seeds.append({**item, "registrant": result["registrant"], "type": "stock"})
                except _SOURCE_ERRORS:
                    continue
        else:
            cached = self.store.cache("registry", "us")
            if not cached or cached[0][:10] != now.date().isoformat():
                try:
                    url = "https://www.sec.gov/files/company_tickers_exchange.json"
                    registry = json.loads(data.fetch(url))
                    self.store.put("registry", "us", now.isoformat(), registry)
                    cached = (now.isoformat(), registry)
                except _SOURCE_ERRORS:
                    if not cached:
                        raise
            for cik, name, symbol, exchange in cached[1]["data"]:
                if (exchange not in {"NYSE", "Nasdaq", "NYSE American"} or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}", symbol)
                        or not (query.casefold() == symbol.casefold() or query.casefold() in name.casefold())):
                    continue
                seeds.append({"symbol": symbol, "market": "US", "name": name, "registrant": cik, "type": "stock"})
            seeds.sort(key=lambda row: row["symbol"].casefold() != query.casefold())
        return seeds[:5]

    def search(self, query: str) -> dict:
        query = query.strip()
        with self._lock:
            codes = dict.fromkeys([*_SEED, *self._profiles])
            scanned = [self.instrument(code) for code in codes]
        def matches(row):
            return any(query.casefold() in str(row[key] or "").casefold()
                       for key in ("symbol", "name", "official_name"))

        rows = [row for row in scanned if matches(row)]
        exact = any(query.casefold() in {row["symbol"].split(".")[0].casefold(), row["name"].casefold()} for row in rows)
        status = "local"
        if not exact and self.live and len(query) >= 2:
            try:
                for seed in self._extended_search(query, datetime.now(UTC)):
                    if any(row["symbol"] == seed["symbol"] for row in rows):
                        continue
                    try:
                        row = self.instrument(seed["symbol"], self._resolve(seed, datetime.now(UTC)))
                        rows.append(row)
                    except _SOURCE_ERRORS:
                        continue
                status = "searched"
            except _SOURCE_ERRORS:
                status = "unavailable"
        rows.sort(key=lambda row: (row["symbol"].split(".")[0].casefold() != query.casefold(), row["name"].casefold() != query.casefold()))
        return {"items": rows[:35], "status": status}

    def save_custom(self, theme_id: str | None, name: str, symbols: list[str], hidden: bool) -> dict:
        now = datetime.now(UTC)
        codes = list(dict.fromkeys(symbol.upper().strip() for symbol in symbols))
        existing = self.store.customs()
        if theme_id and not any(row["id"] == theme_id for row in existing):
            raise ValidationError("찾을 수 없는 내 테마예요.")
        if (not theme_id and len(existing) >= 24) or len({code for row in existing if row["id"] != theme_id
                for code in row["symbols"]} | set(codes)) > 60:
            raise ValidationError("내 테마 24개, 중복을 뺀 종목 60개까지 관측할 수 있어요.")
        if not name.strip() or not codes or any(not self.instrument(code) for code in codes):
            raise ValidationError("이름과 검색에서 확인한 종목을 넣어 주세요.")
        result = self.store.save_custom(theme_id or f"my-{uuid4().hex[:16]}", now.isoformat(),
                                        {"name": name.strip(), "symbols": codes, "hidden": hidden})
        if self.live and not hidden:
            with self._lock:
                self._signature = ()
        return result

    def note(self, theme_id, text, event_date, url):
        if theme_id not in THEMES and not any(row["id"] == theme_id for row in self.store.customs()):
            raise ValidationError("메모를 붙일 테마가 없어요.")
        try:
            reference = urlsplit(url) if url else None
        except ValueError:
            raise ValidationError("원문 링크는 올바른 HTTPS 주소로 적어 주세요.") from None
        if not text.strip() or (reference and (reference.scheme != "https" or not reference.hostname
                                                   or reference.username or reference.password)):
            raise ValidationError("메모 내용을 입력하고, 원문 링크는 HTTPS 주소로 적어 주세요.")
        result = {"id": uuid4().hex, "text": text.strip(), "date": event_date.isoformat(), "url": url,
                  "saved": datetime.now(UTC).isoformat()}
        self.store.save_note(theme_id, result)
        return result

    def board(self, region: str, period: str, *, now=None) -> dict:
        now = now or datetime.now(UTC)
        scope = _MARKETS[region]
        with self._lock:
            prices, profiles, funds = dict(self._prices), dict(self._profiles), dict(self._funds)
            jobs, failed, price_failures = sorted(self._jobs), {**self._failed}, set(self._price_failures)
        custom = self.store.customs()
        universe = {code: self.instrument(code, profiles.get(code)) for code in _SEED if _SEED[code]["type"] == "stock"}
        benchmarks = {}
        for market in scope:
            code, name = data.BENCHMARKS[market]
            price = prices.get(code, {})
            bars = price.get("bars", {})
            end = next(reversed(bars), None)
            expected = data.expected_close(market, now)
            benchmarks[market] = {"name": name, "end": end, "expected": expected,
                                  "stale": bool(end and end < expected), "received": price.get("received"),
                                  "failed": code in price_failures, "url": price.get("url")}
        observations = {}
        as_of = now.astimezone(data.TZ_NY).date().isoformat()
        months = PERIODS[period][1] or 1
        fund_inputs = {}
        for code, (_, _, series) in FUNDS.items():
            entry = funds.get(series, {})
            filings = [item if "report" in item else {**(item["assets"] or item["flows"][-1]), **item}
                       for item in entry.get("filings", {}).values() if "report" in item or item["assets"] or item["flows"]]
            records, assets = public_fund_months(filings, as_of)
            latest = fund_window(records, assets, 1)
            window = fund_window(records, assets, months) if months > 1 else latest
            fund_inputs[code] = {"symbol": code, "series": series, "currency": "USD", "latest": latest,
                                 "selected": window, "received": entry.get("checked"), "saved_copy": bool(latest and latest["saved_copy"]),
                                 "partial": bool(failed.get("fund")), "records": records, "assets": assets}

        def windows_for(codes: list[str]):
            if not codes or "US" not in scope:
                return []
            rows = [fund_inputs[code] for code in codes]
            confirmed = [row for row in rows if row["latest"]]
            newest = max((row["latest"]["end"] for row in confirmed), default=None)
            comparisons = None
            best = 0
            if newest and len(confirmed) >= 2:
                common_target = max(2, (len(confirmed) + 1) // 2)
                for offset in range(6):
                    end_date = month_end(date.fromisoformat(newest), -offset).isoformat()
                    options = {row["symbol"]: fund_window(row["records"], row["assets"], months, end_month=end_date)
                               for row in confirmed}
                    count = sum(option is not None and option["net"] is not None for option in options.values())
                    if count > best:
                        best, comparisons = count, options
                    if count >= common_target:
                        break
            return [{**{k: v for k, v in row.items() if k not in {"records", "assets"}},
                     "comparison": comparisons.get(row["symbol"]) if best >= 2 and comparisons else None} for row in rows]

        def member(code, stock):
            if code not in observations:
                market = stock["market"]
                bench = prices.get(data.BENCHMARKS[market][0], {}).get("bars", {})
                price = prices.get(code, {})
                observations[code] = {**stock, "price": measure(price.get("bars", {}), bench, period),
                                      "received": price.get("received"), "price_url": price.get("url"),
                                      "stale": benchmarks[market]["stale"] or code in price_failures}
            return observations[code]

        def build(theme_id, name, parent, members, codes, definition=None):
            metrics = basket(members)
            rows = windows_for(codes)
            structural = [{"published": d, "period": p, "stage": s, "region": r, "source": src, "text": text, "url": url}
                          for d, p, s, r, src, text, url in STRUCTURAL.get(theme_id, ()) if d <= now.date().isoformat()]
            members.sort(key=lambda row: (row["price"] is None, -row["price"]["change"] if row["price"] else 0))
            return {"id": theme_id, "name": name, "parent": parent, "members": members, "metrics": metrics,
                    "funds": rows, "structure": structural, "review": REVIEW.get(theme_id), "custom": definition}

        all_ranked_members = set()
        rows = []
        for theme_id, (name, parent, _, _) in THEMES.items():
            members = [member(code, row) for code, row in universe.items() if row["market"] in scope
                       and any(t["id"] == theme_id for t in row["themes"])]
            all_ranked_members.update(row["symbol"] for row in members if row["price"] is not None)
            rows.append(build(theme_id, name, parent, members, [code for code, (tag, _, _) in FUNDS.items() if tag == theme_id]))
        for definition in custom:
            if definition["hidden"]:
                continue
            members = [member(code, item) for code in definition["symbols"]
                       if (item := self.instrument(code, profiles.get(code))) and item["market"] in scope]
            rows.append(build(definition["id"], definition["name"], None, members,
                              [code for code in definition["symbols"] if code in FUNDS], definition))
        rows.sort(key=lambda row: (row["metrics"]["relative"] is None, -(row["metrics"]["relative"] or 0)))
        eligible = [row for row in universe.values() if row["market"] in scope]
        return {"rows": rows, "benchmarks": benchmarks, "jobs": jobs, "failed": failed, "region": region,
                "period": period, "universe": len(eligible), "classified": sum(bool(row["themes"]) for row in eligible),
                "observed": len(all_ranked_members), "customs": custom, "archives": self.store.archives(), "funds": windows_for(list(FUNDS)),
                "price_source": data.PRICE_SOURCE, "fund_source_url": data.SEC_FUNDS}

    def summary(self) -> dict:
        board = self.board("all", "1w")
        themes = [row for row in board["rows"] if not row["custom"] and not row["parent"]]
        def compact(row):
            return {"id": row["id"], "name": row["name"], "relative": row["metrics"]["relative"]}
        gain = [compact(row) for row in themes if (row["metrics"]["relative"] or 0) > 0][:3]
        loss = [compact(row) for row in themes[::-1] if (row["metrics"]["relative"] or 0) < 0][:3]
        use_comparison = any(fund["comparison"] for fund in board["funds"])
        funds = [{"symbol": fund["symbol"], "id": FUNDS[fund["symbol"]][0], "latest": flow, "saved_copy": flow["saved_copy"]}
                 for fund in board["funds"] if (flow := fund["comparison"] if use_comparison else fund["latest"])
                 and flow["net"] is not None]
        month = max((fund["latest"]["end"] for fund in funds), default="")
        funds = sorted((fund for fund in funds if fund["latest"]["end"] == month and fund["latest"]["net"] > 0),
                       key=lambda fund: -fund["latest"]["net"])[:3]
        return {"gain": gain, "loss": loss, "funds": funds, "month": month, "jobs": board["jobs"],
                "benchmarks": board["benchmarks"], "observed": board["observed"]}
