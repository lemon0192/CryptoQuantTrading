"""Deterministic current-universe classification, breadth and fund-flow calculations."""

import re
from calendar import monthrange
from datetime import date, timedelta
from statistics import mean, median

PERIODS = {"1d": (1, 0), "1w": (5, 0), "1m": (0, 1), "3m": (0, 3),
           "6m": (0, 6), "1y": (0, 12), "3y": (0, 36), "5y": (0, 60)}
THEMES = {
    "semi": ("반도체", None, {"3674"}, {"반도체 제조"}),
    "memory": ("메모리 반도체", "semi", set(), {"메모리 반도체"}),
    "equipment": ("반도체 장비", "semi", set(), {"반도체 제조 장비", "반도체 검사 장비"}),
    "defense": ("방산", None, {"3761", "3769"}, {"방위사업", "국방 사업"}),
    "grid": ("전력망·변압기", None, set(), {"송배전 설비", "전력망 시공"}),
    "power": ("발전·전력 유틸리티", None, {"4911", "4931"}, {"전력 판매", "전력 생산"}),
    "nuclear": ("원전 설비·건설", None, set(), {"원전 설비", "원전 건설", "원자로 설계·공급"}),
    "uranium": ("우라늄·핵연료", None, {"1094"}, {"우라늄 채굴", "민간 원전 연료 공급"}),
    "battery": ("배터리", None, {"3691"}, {"이차전지 제조", "이차전지 양극재"}),
    "auto": ("자동차", None, {"3711"}, {"자동차 제조"}),
    "ship": ("조선", None, {"3731"}, {"선박 건조"}),
    "robot": ("로봇", None, set(), {"산업용 로봇", "수술 로봇", "협동로봇"}),
    "bio": ("바이오·제약", None, {"2834", "2836"}, {"바이오의약품", "의약품 개발"}),
    "bank": ("은행·금융", None, {"6021", "6022", "6029", "6035", "6036", "6712"}, {"은행업"}),
}
KR_INDUSTRIES = {
    "semi": r"반도체소자 제조업|^반도체 제조업$", "equipment": r"반도체 제조용 기계 제조업",
    "defense": r"무기 및 총포탄 제조업", "power": r"송전 및 배전업|전기업|발전업",
    "battery": r"이차전지 제조업", "auto": r"자동차 제조업", "ship": r"선박.*건조업",
    "robot": r"산업용 로봇 제조업", "bank": r"은행업|신용조합",
}


def classify(business: list[str], industry: dict | None, evidence: dict | None) -> list[dict]:
    """Company name, share prices and ambient keywords aren't classification evidence."""
    result = {}
    for key, (name, parent, codes, activities) in THEMES.items():
        reported = sorted(set(business) & activities) if evidence else []
        industry_match = bool(industry and (
            (industry["source"] == "SEC EDGAR" and industry.get("code") in codes)
            or (industry["source"] == "금융감독원 DART" and key in KR_INDUSTRIES
                and re.search(KR_INDUSTRIES[key], industry["label"]))
        ))
        if reported or industry_match:
            proof = {**evidence, "reason": " · ".join(reported)} if reported else {
                **industry, "reason": f"공식 업종: {industry['label']}",
            }
            result[key] = {"id": key, "name": name, "evidence": proof}
            if parent and parent not in result:
                result[parent] = {"id": parent, "name": THEMES[parent][0], "evidence": proof}
    return list(result.values())


def shift_month(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def month_end(day: date, months: int = 0) -> date:
    shifted = shift_month(day.replace(day=1), months + 1)
    return shifted - timedelta(days=1)


def index_window(history: dict, period: str) -> tuple[str, str] | None:
    days = list(history)
    if not days:
        return None
    sessions, months = PERIODS[period]
    if sessions:
        return (days[-sessions - 1], days[-1]) if len(days) > sessions else None
    target = shift_month(date.fromisoformat(days[-1]), -months)
    start = next((day for day in days if day >= target.isoformat()), None)
    return (start, days[-1]) if start and date.fromisoformat(start) <= target + timedelta(days=7) else None


def measure(history: dict, benchmark: dict, period: str) -> dict | None:
    window = index_window(benchmark, period)
    if not window or any(day not in history for day in window):
        return None
    start, end = window
    sessions = [day for day in benchmark if start < day <= end]
    if len(sessions) < 1 or len(sessions) < (PERIODS[period][0] or PERIODS[period][1] * 15):
        return None
    if sum(day in history for day in sessions) / len(sessions) < .9:
        return None
    # Yahoo publishes volume and close, not actual traded value. This is an explicitly labeled proxy.
    typical = [history[d][1] for d in list(benchmark)[-21:-1] if d in history and history[d][1] > 0]
    turnover = history[end][1]
    change = (history[end][0] / history[start][0] - 1) * 100
    relative = change - (benchmark[end][0] / benchmark[start][0] - 1) * 100
    return {"change": round(change, 2), "relative": round(relative, 2), "start": start, "end": end,
            "advanced": change > 0, "close": history[end][2] if len(history[end]) > 2 else None,
            "turnover": turnover if turnover > 0 else None,
            "turnover_ratio": round(turnover / median(typical), 2) if turnover and len(typical) >= 10 else None}


def basket(members: list[dict]) -> dict:
    observed = [row for row in members if row["price"] is not None]
    count = len(observed)
    ranked = count >= 2 and count * 2 >= len(members)
    traded = [row["price"]["turnover_ratio"] for row in observed if row["price"]["turnover_ratio"] is not None]
    return {"total": len(members), "count": count, "ranked": ranked,
            "change": round(mean(row["price"]["change"] for row in observed), 2) if ranked else None,
            "relative": round(mean(row["price"]["relative"] for row in observed), 2) if ranked else None,
            "breadth": round(sum(row["price"]["advanced"] for row in observed) / count * 100, 1) if ranked else None,
            "turnover_ratio": round(median(traded), 2) if ranked and len(traded) * 2 >= count and traded else None}


def public_fund_months(filings: list[dict], as_of: str) -> tuple[dict, dict]:
    def order(row):
        return row["published"], row.get("amended", False), row.get("accession", row["url"])

    # Replace whole amended reports first, then deduplicate overlapping observation months.
    public = sorted((row for row in filings if row["report"] <= row["published"] <= as_of), key=order)
    latest_reports = {row["report"]: row for row in public}
    flow, assets = {}, {}
    for filing in sorted(latest_reports.values(), key=order):
        stored = bool(filing.get("saved_copy"))
        flow.update((row["month"], {**row, "saved_copy": stored}) for row in filing["flows"] if row["month"] <= filing["report"])
        if base := filing["assets"]:
            assets[base["month"]] = {**base, "saved_copy": stored}
    return flow, assets

def fund_window(flow: dict, assets: dict, months: int, *, end_month: str | None = None) -> dict | None:
    if not flow or not months or (end_month and end_month not in flow):
        return None
    end = date.fromisoformat(end_month or max(flow))
    recent = [flow.get(month_end(end, -offset).isoformat()) for offset in reversed(range(months))]
    base = assets.get(month_end(end, -months).isoformat())
    available = [row for row in recent if row is not None]
    stored = any(row["saved_copy"] for row in available)
    if len(available) < months:
        return {"end": end.isoformat(), "count": len(available), "need": months, "net": None, "ratio": None,
                "published": max(row["published"] for row in available), "months": available, "base": None, "saved_copy": stored}
    net = round(sum(row["net"] for row in available), 2)
    return {"end": end.isoformat(), "count": months, "need": months, "net": net,
            "ratio": round(net / base["assets"] * 100, 3) if base and base["assets"] > 0 else None,
            "published": max([row["published"] for row in available] + ([base["published"]] if base else [])),
            "months": available, "base": base, "saved_copy": stored or bool(base and base["saved_copy"])}
