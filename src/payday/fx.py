"""Currency conversion for the sample transaction data.

Rates come from the ECB reference rates saved in ``data/fx_rates.csv``.
Each row is a *monthly average of daily ECB rates*, expressed as units of the
local currency per 1 USD. Converting to USD is therefore::

    amount_usd = amount_local / units_per_usd

Using a monthly average keeps the data deterministic and avoids pretending we
know the intraday rate at which a fictional transaction occurred.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RATES_PATH = ROOT / "data" / "fx_rates.csv"

REQUIRED_RATE_COLUMNS = [
    "month",
    "currency",
    "units_per_usd",
    "usd_per_unit",
    "source",
    "rate_type",
    "observations",
]


def load_rates(path: Path = DEFAULT_RATES_PATH) -> pd.DataFrame:
    """Load and validate the FX rate table.

    Raises:
        FileNotFoundError: if the rate file does not exist.
        ValueError: if the table is malformed (missing months, bad USD rate,
            duplicate keys, or non-positive rates).
    """
    rates = pd.read_csv(path, dtype={"month": str, "currency": str})
    missing = set(REQUIRED_RATE_COLUMNS) - set(rates.columns)
    if missing:
        raise ValueError(f"fx_rates.csv is missing columns: {sorted(missing)}")

    if rates.duplicated(["month", "currency"]).any():
        raise ValueError("fx_rates.csv has duplicate (month, currency) rows")
    if (rates["units_per_usd"] <= 0).any():
        raise ValueError("fx_rates.csv contains non-positive exchange rates")
    if not (rates.loc[rates["currency"] == "USD", "units_per_usd"] == 1.0).all():
        raise ValueError("USD rates must be exactly 1.0")

    rates["units_per_usd"] = rates["units_per_usd"].astype(float)
    return rates


def to_usd(transactions: pd.DataFrame, rates: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return transactions with an additional ``amount_usd`` column.

    The rate is looked up by (month, currency). ``month`` is derived from the
    transaction date, so the input must have a parseable ``date`` column.

    Raises:
        ValueError: if required columns are missing or a rate is not found.
    """
    required = {"date", "amount", "currency"}
    missing = required - set(transactions.columns)
    if missing:
        raise ValueError(f"transactions are missing columns: {sorted(missing)}")

    if rates is None:
        rates = load_rates()

    result = transactions.copy()
    result["date"] = pd.to_datetime(result["date"])
    result["month"] = result["date"].dt.strftime("%Y-%m")

    lookup = rates[["month", "currency", "units_per_usd"]].rename(
        columns={"units_per_usd": "fx_units_per_usd"}
    )
    result = result.merge(lookup, on=["month", "currency"], how="left", validate="many_to_one")

    missing_rates = result["fx_units_per_usd"].isna()
    if missing_rates.any():
        examples = result.loc[missing_rates, ["month", "currency"]].drop_duplicates().head(5)
        raise ValueError(
            f"no FX rate for {int(missing_rates.sum())} transactions; "
            f"examples: {examples.to_dict('records')}"
        )

    result["amount_usd"] = (result["amount"] / result["fx_units_per_usd"]).round(2)
    return result
