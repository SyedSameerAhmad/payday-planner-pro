"""Display-only currency conversion for customer-facing output.

All analysis and budgets stay in USD. This module converts USD values into a
customer's chosen display currency using the **same monthly-average ECB
reference rates** already used to normalize transactions. It is deliberately a
presentation layer: no transaction is converted, no live quote is fetched, and
no money is moved.

    display_amount = usd_amount * units_per_usd(currency, month)
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from payday.fx import load_rates

DISPLAY_CURRENCIES = ("USD", "GBP", "EUR", "CAD", "AUD")

CURRENCY_SYMBOLS = {
    "USD": "$",
    "GBP": "£",
    "EUR": "€",
    "CAD": "CA$",
    "AUD": "A$",
}

DISCLAIMER = (
    "Display-only conversion using monthly-average ECB reference rates. "
    "This is not a live exchange quote, a bank transaction, or a promise to "
    "convert or transfer money. All internal calculations remain in USD."
)

RATE_METHOD = "ECB monthly mean of daily reference rates (same table as USD normalization)"


def validate_display_currency(currency: str) -> str:
    """Return a normalized currency code or raise for an unsupported one."""
    if not isinstance(currency, str):
        raise ValueError("display currency must be a string")
    code = currency.strip().upper()
    if code not in DISPLAY_CURRENCIES:
        choices = ", ".join(DISPLAY_CURRENCIES)
        raise ValueError(f"unsupported display currency {currency!r}; choose from {choices}")
    return code


def display_rate(rates: pd.DataFrame, currency: str, month: str | None = None) -> tuple[float, str]:
    """Return ``(units_per_usd, month_used)`` for a display currency.

    If ``month`` is omitted, the latest month in the rate table is used. This is
    deterministic and is a display convention only — see ``DISCLAIMER``.
    """
    code = validate_display_currency(currency)
    subset = rates[rates["currency"] == code]
    if subset.empty:
        raise ValueError(f"no FX rates for {code}")
    used_month = month or sorted(subset["month"].astype(str))[-1]
    row = subset[subset["month"].astype(str) == used_month]
    if row.empty:
        raise ValueError(f"no FX rate for {code} in {used_month}")
    return float(row["units_per_usd"].iloc[0]), str(used_month)


def to_display(amount_usd: float, units_per_usd: float) -> float:
    """Convert one USD amount to display units, rounded to cents."""
    return round(float(amount_usd) * float(units_per_usd), 2)


def format_money(amount: float, currency: str) -> str:
    """Format a display amount with the currency's conventional symbol."""
    code = validate_display_currency(currency)
    return f"{CURRENCY_SYMBOLS[code]}{float(amount):,.2f}"


def add_display_columns(
    frame: pd.DataFrame,
    columns: list[str],
    currency: str,
    rates: pd.DataFrame,
    month: str | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Add ``<column>_<currency>`` columns plus rate metadata to a copy.

    Returns the augmented frame and a metadata dict describing the rate used.
    """
    code = validate_display_currency(currency)
    rate, used_month = display_rate(rates, code, month)
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f"missing amount columns: {sorted(missing)}")

    result = frame.copy()
    for column in columns:
        result[f"{column}_{code}"] = (result[column].astype(float) * rate).round(2)
    result["display_currency"] = code
    result["display_units_per_usd"] = rate
    result["display_rate_month"] = used_month
    meta = {
        "currency": code,
        "units_per_usd": rate,
        "month": used_month,
        "method": RATE_METHOD,
        "disclaimer": DISCLAIMER,
    }
    return result, meta


def load_workspace_rates(path: Path) -> pd.DataFrame:
    """Load the FX table from a customer workspace."""
    return load_rates(path)
