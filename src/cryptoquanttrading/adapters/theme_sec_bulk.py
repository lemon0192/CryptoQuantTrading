"""Read two small tables from the SEC's published N-PORT archives, not holdings dumps."""

import csv
import io
import re
import urllib.request
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation

from cryptoquanttrading.adapters.theme_market_data import SEC_FUNDS, SEC_HOME, fetch, sec_headers
from cryptoquanttrading.core.research.theme_flows import month_end

_FOLDER = "https://www.sec.gov/files/dera/data/form-n-port-data-sets/"


def releases() -> list[str]:
    raw = fetch(SEC_FUNDS).decode(errors="replace")
    quarters = sorted(set(re.findall(r'/form-n-port-data-sets/(\d{4}q[1-4])_nport\.zip', raw)), reverse=True)
    if not quarters:
        raise ValueError("SEC release list unavailable")
    return quarters


def _range(url: str, spec: str) -> tuple[int, int, bytes]:
    request = urllib.request.Request(url, headers={**sec_headers(), "Range": f"bytes={spec}"})
    with urllib.request.urlopen(request, timeout=9) as response:
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
        if response.status != 206 or not match:
            raise ValueError("SEC partial archive unavailable")
        first, last, total = map(int, match.groups())
        size = last - first + 1
        if not 0 < size <= 6_000_000:
            raise ValueError("Archive range too large")
        result = response.read(size + 1)
        if len(result) != size:
            raise ValueError("Truncated archive range")
    return first, total, result


class _PartialZip(io.RawIOBase):
    def __init__(self, url: str) -> None:
        self.url = url
        tail, self.size, index = _range(url, "-65536")
        self.offset = 0
        self.ranges = [(tail, index)]

    def prefix(self, end: int) -> None:
        if not 0 < end < min(self.size, 6_000_000):
            raise ValueError("Selected SEC tables too far into archive")
        start, total, raw = _range(self.url, f"0-{end - 1}")
        if start != 0 or total != self.size or len(raw) != end:
            raise ValueError("SEC archive changed during read")
        self.ranges.append((0, raw))

    def tell(self) -> int:
        return self.offset

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        position = offset if whence == io.SEEK_SET else (self.offset if whence == io.SEEK_CUR else self.size) + offset
        if position < 0:
            raise ValueError("Negative archive offset")
        self.offset = position
        return self.offset

    def read(self, size: int = -1) -> bytes:
        end = self.size if size < 0 else min(self.size, self.offset + size)
        if end <= self.offset:
            return b""
        for start, buffer in self.ranges:
            if start <= self.offset and end <= start + len(buffer):
                raw = buffer[self.offset - start:end - start]
                self.offset = end
                return raw
        raise ValueError("Unexpected SEC archive read")


def quarter_dataset(quarter: str, series_ciks: dict[str, int]) -> dict:
    if not re.fullmatch(r"\d{4}q[1-4]", quarter):
        raise ValueError("Invalid release")
    stream = _PartialZip(f"{_FOLDER}{quarter}_nport.zip")
    with zipfile.ZipFile(stream) as archive:
        names = ("SUBMISSION.tsv", "FUND_REPORTED_INFO.tsv")
        infos = [archive.getinfo(name) for name in names]
        if any(info.file_size > 18_000_000 for info in infos):
            raise ValueError("Selected SEC tables too large")
        stream.prefix(max(info.header_offset + info.compress_size + 65536 for info in infos))
        return parse_tables(*(archive.read(name).decode("utf-8-sig") for name in names), series_ciks)


def parse_tables(submissions: str, fund_info: str, series_ciks: dict[str, int]) -> dict:
    def rows(text: str):
        return csv.DictReader(io.StringIO(text), delimiter="\t")

    details = {row["ACCESSION_NUMBER"]: row for row in rows(submissions)
               if row["SUB_TYPE"] in {"NPORT-P", "NPORT-P/A"}}
    result: dict = {}
    for row in rows(fund_info):
        series, receipt = row["SERIES_ID"], row["ACCESSION_NUMBER"]
        if series not in series_ciks or receipt not in details or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", receipt):
            continue
        meta = details[receipt]
        try:
            reported, posted = (datetime.strptime(meta[key], "%d-%b-%Y").date() for key in ("REPORT_DATE", "FILING_DATE"))
        except ValueError:
            continue
        if month_end(reported) != reported or posted < reported:
            continue
        filing = {"url": f"{SEC_HOME}{series_ciks[series]}/{receipt.replace('-', '')}/{receipt}-index.htm",
                  "published": posted.isoformat(), "report": reported.isoformat(),
                  "accession": receipt, "amended": meta["SUB_TYPE"] == "NPORT-P/A"}
        flows = []
        for index in range(1, 4):
            sales, redemption = (_money(row.get(f"{field}_FLOW_MON{index}")) for field in ("SALES", "REDEMPTION"))
            if sales is not None and redemption is not None:
                flows.append({**filing, "month": month_end(reported, index - 3).isoformat(),
                              "sales": float(sales), "redemptions": float(redemption), "net": float(round(sales - redemption, 2))})
        assets = _money(row.get("NET_ASSETS"))
        result.setdefault(series, {})[receipt] = {**filing, "flows": flows,
              "assets": {**filing, "month": reported.isoformat(), "assets": float(assets)} if assets else None}
    return result


def _money(raw: str | None) -> Decimal | None:
    try:
        value = Decimal(raw or "NaN")
        return value if value.is_finite() and 0 <= value < 1e20 else None
    except InvalidOperation:
        return None
