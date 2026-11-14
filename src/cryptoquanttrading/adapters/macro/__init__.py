"""Free public macro intelligence feed adapters (RSS & FRED CSV, P10-2)."""

from __future__ import annotations

from cryptoquanttrading.adapters.macro.feeds import (
    MacroFeedCollector,
    MacroFeedSnapshot,
    default_seed_macro_items,
    parse_fred_liquidity_csv,
    parse_rss_feed_xml,
)

__all__ = [
    "MacroFeedCollector",
    "MacroFeedSnapshot",
    "default_seed_macro_items",
    "parse_fred_liquidity_csv",
    "parse_rss_feed_xml",
]
