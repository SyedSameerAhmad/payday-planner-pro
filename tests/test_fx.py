"""Tests for the FX conversion and normalized analysis tables."""

from __future__ import annotations

import pandas as pd
import pytest

from payday.fx import load_rates, to_usd
from payday.workspace import resolve_workspace

DATA = resolve_workspace("demo").root


@pytest.fixture(scope="module")
def rates() -> pd.DataFrame:
    return load_rates(DATA / "fx_rates.csv")


@pytest.fixture(scope="module")
def transactions() -> pd.DataFrame:
    return pd.read_csv(DATA / "transactions.csv", parse_dates=["date"])


def test_rate_table_structure(rates: pd.DataFrame) -> None:
    assert len(rates) == 15  # 3 months x 5 currencies
    assert set(rates["month"]) == {"2026-09", "2026-10", "2026-11"}
    assert set(rates["currency"]) == {"USD", "GBP", "CAD", "AUD", "EUR"}
    assert not rates.duplicated(["month", "currency"]).any()
    assert not rates.isna().any().any()


def test_usd_rate_is_one(rates: pd.DataFrame) -> None:
    usd = rates[rates["currency"] == "USD"]
    assert len(usd) == 3
    assert (usd["units_per_usd"] == 1.0).all()


def test_rate_reciprocals_are_consistent(rates: pd.DataFrame) -> None:
    product = rates["units_per_usd"] * rates["usd_per_unit"]
    assert ((product - 1.0).abs() < 1e-6).all()


def test_conversion_matches_manual_calculation(
    rates: pd.DataFrame, transactions: pd.DataFrame
) -> None:
    converted = to_usd(transactions, rates)
    sample = converted[(converted["currency"] == "GBP") & (converted["month"] == "2026-09")].iloc[0]
    rate = rates.query("month == '2026-09' and currency == 'GBP'")["units_per_usd"].iloc[0]
    assert sample["amount_usd"] == round(sample["amount"] / rate, 2)


def test_converted_table_is_complete(rates: pd.DataFrame, transactions: pd.DataFrame) -> None:
    converted = to_usd(transactions, rates)
    assert len(converted) == len(transactions)
    assert (converted["amount_usd"] > 0).all()
    assert not converted["amount_usd"].isna().any()
    assert set(converted["month"]) == {"2026-09", "2026-10", "2026-11"}
    # USD rows must be unchanged apart from rounding to cents.
    usd_rows = converted[converted["currency"] == "USD"]
    assert (usd_rows["amount_usd"] == usd_rows["amount"].round(2)).all()


def test_missing_rate_is_rejected(rates: pd.DataFrame, transactions: pd.DataFrame) -> None:
    broken = rates[rates["currency"] != "GBP"].copy()
    gbp_rows = transactions[transactions["currency"] == "GBP"].head(10)
    with pytest.raises(ValueError, match="no FX rate"):
        to_usd(gbp_rows, broken)


def test_analysis_tables_exist() -> None:
    for name in ("transactions_usd.csv", "monthly_summary.csv"):
        assert (DATA / name).is_file(), f"missing {name}"


def test_monthly_summary() -> None:
    summary = pd.read_csv(DATA / "monthly_summary.csv")
    assert len(summary) == 36  # 12 users x 3 months
    assert not summary.isna().any().any()
    assert summary["user_id"].nunique() == 12
    assert set(summary["month"]) == {"2026-09", "2026-10", "2026-11"}
    assert (summary["rent_pct_of_income"] <= 45.0).all()
    assert int(summary["overspent"].sum()) == 3
    assert (summary["net_usd"] == (summary["income_usd"] - summary["outflow_usd"]).round(2)).all()
