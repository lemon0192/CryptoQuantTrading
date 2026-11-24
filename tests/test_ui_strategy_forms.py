from __future__ import annotations

import pytest

from cryptoquanttrading.errors import ValidationError
from cryptoquanttrading.ui.strategy_forms import build_parameters_text, strategy_form_rows


def test_sma_cross_form_composes_engine_parameters_text() -> None:
    assert build_parameters_text("sma_cross", {"fast_period": "5", "slow_period": "20"}) == (
        "fast_period=5, slow_period=20"
    )


def test_defaults_are_used_when_fields_are_empty() -> None:
    assert build_parameters_text("sma_cross", {}) == "fast_period=5, slow_period=20"
    assert build_parameters_text("buy_and_hold", None) == ""


def test_invalid_form_values_raise_korean_validation_errors() -> None:
    with pytest.raises(ValidationError):
        build_parameters_text("sma_cross", {"fast_period": "30", "slow_period": "20"})
    with pytest.raises(ValidationError):
        build_parameters_text("sma_cross", {"fast_period": "abc"})
    with pytest.raises(ValidationError):
        build_parameters_text("sma_cross", {"fast_period": "2.5"})
    with pytest.raises(ValidationError):
        build_parameters_text("rsi_mean_reversion", {"oversold": "80", "overbought": "70"})


def test_form_rows_follow_registered_order_and_cover_unknown_ids() -> None:
    rows = strategy_form_rows(["sma_cross", "custom_x"])
    assert [r["strategy_id"] for r in rows] == ["sma_cross", "custom_x"]
    assert len(rows[0]["fields"]) == 2
    assert rows[1]["fields"] == []
