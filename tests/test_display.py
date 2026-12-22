"""Currency display tests: USD stays the source of truth."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from payday.budget import load_config
from payday.display import (
    DISCLAIMER,
    DISPLAY_CURRENCIES,
    add_display_columns,
    display_rate,
    format_money,
    to_display,
    validate_display_currency,
)
from payday.fx import load_rates
from payday.workspace import resolve_workspace

DEMO = resolve_workspace("demo")


@pytest.fixture(scope="module")
def rates() -> pd.DataFrame:
    return load_rates(DEMO.fx_rates)


def test_supported_currencies() -> None:
    assert DISPLAY_CURRENCIES == ("USD", "GBP", "EUR", "CAD", "AUD")
    assert validate_display_currency("gbp") == "GBP"
    with pytest.raises(ValueError, match="unsupported display currency"):
        validate_display_currency("JPY")


def test_rates_are_latest_month_and_recognizable(rates: pd.DataFrame) -> None:
    expected = {"USD": 1.0, "GBP": 0.755106, "EUR": 0.903968, "CAD": 1.419452, "AUD": 1.474481}
    for currency, value in expected.items():
        rate, month = display_rate(rates, currency)
        assert month == "2026-11"
        assert rate == pytest.approx(value)
    assert display_rate(rates, "GBP", "2026-09")[0] == pytest.approx(0.745392)


def test_display_rate_rejects_unknown_month(rates: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="no FX rate"):
        display_rate(rates, "GBP", "1999-01")


def test_conversion_is_just_multiplication() -> None:
    assert to_display(1000, 1.0) == 1000.0
    assert to_display(1000, 0.755106) == 755.11
    assert to_display(100, 1.419452) == 141.95
    assert to_display(-50, 0.903968) == -45.2


def test_money_formatting() -> None:
    assert format_money(1234.5, "USD") == "$1,234.50"
    assert format_money(1234.5, "GBP") == "£1,234.50"
    assert format_money(1234.5, "EUR") == "€1,234.50"
    assert format_money(1234.5, "CAD") == "CA$1,234.50"
    assert format_money(1234.5, "AUD") == "A$1,234.50"


def test_add_display_columns_does_not_mutate_input(rates: pd.DataFrame) -> None:
    original = pd.DataFrame({"limit_usd": [100.0, 200.0]})
    result, meta = add_display_columns(original, ["limit_usd"], "GBP", rates)
    assert "limit_usd_GBP" in result.columns
    assert list(original.columns) == ["limit_usd"]
    assert result["limit_usd_GBP"].tolist() == [75.51, 151.02]
    assert meta["currency"] == "GBP"
    assert meta["month"] == "2026-11"
    assert meta["disclaimer"] == DISCLAIMER


def test_config_rejects_unsupported_display_currency(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"version": 1, "display_currency": "JPY"}), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported display currency"):
        load_config(path)


def test_all_five_display_workbooks_exist() -> None:
    for currency in DISPLAY_CURRENCIES:
        path = DEMO.root / f"budget_view_{currency}.xlsx"
        assert path.is_file(), f"missing {path}"


def test_workbook_is_customer_friendly_and_display_only() -> None:
    path = DEMO.root / "budget_view_GBP.xlsx"
    workbook = load_workbook(path, read_only=True, data_only=True)
    assert workbook.sheetnames == ["Budget", "Alerts", "Monthly Summary", "About"]

    sheet = workbook["Budget"]
    headers = [sheet.cell(row=4, column=index).value for index in range(1, sheet.max_column + 1)]
    assert len(headers) == len(set(headers)), headers
    assert "Limit USD" in headers and "Limit GBP" in headers
    assert "Remaining GBP" in headers

    rate, _ = display_rate(load_rates(DEMO.fx_rates), "GBP")
    usd_index = headers.index("Limit USD") + 1
    gbp_index = headers.index("Limit GBP") + 1
    checked = 0
    for row in range(5, min(sheet.max_row, 20) + 1):
        usd = sheet.cell(row=row, column=usd_index).value
        gbp = sheet.cell(row=row, column=gbp_index).value
        assert gbp == pytest.approx(round(usd * rate, 2), abs=0.01)
        checked += 1
    assert checked > 0

    about = workbook["About"]
    about_text = " ".join(str(cell.value) for row in about.iter_rows() for cell in row)
    assert DISCLAIMER in about_text
    assert "not a live exchange quote" in about_text
    workbook.close()
