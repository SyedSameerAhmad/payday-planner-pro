"""Normalize transactions to USD and build a monthly summary table.

Run with:  python3 scripts/prepare_analysis_data.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.fx import load_rates, to_usd  # noqa: E402
from payday.workspace import resolve_workspace  # noqa: E402


def build_monthly_summary(transactions_usd: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    """Aggregate converted transactions into one row per user per month.

    Savings is tracked separately from consumption: it is a transfer, not an
    expense. ``overspent`` means total outflow (spend + savings) exceeded
    that month's income.
    """
    pivot = transactions_usd.pivot_table(
        index=["user_id", "month"],
        columns="category",
        values="amount_usd",
        aggfunc="sum",
        fill_value=0.0,
    )

    salary = pivot.get("Salary", pd.Series(0.0, index=pivot.index))
    savings = pivot.get("Savings", pd.Series(0.0, index=pivot.index))
    expense_columns = [c for c in pivot.columns if c not in {"Salary", "Savings"}]
    expense = pivot[expense_columns].sum(axis=1)

    summary = pd.DataFrame(
        {
            "income_usd": salary.round(2),
            "spend_usd": expense.round(2),
            "savings_usd": savings.round(2),
            "rent_usd": pivot.get("Rent", pd.Series(0.0, index=pivot.index)).round(2),
            "food_usd": pivot.get("Food", pd.Series(0.0, index=pivot.index)).round(2),
        }
    )
    summary["outflow_usd"] = (summary["spend_usd"] + summary["savings_usd"]).round(2)
    summary["net_usd"] = (summary["income_usd"] - summary["outflow_usd"]).round(2)
    summary["rent_pct_of_income"] = (summary["rent_usd"] / summary["income_usd"] * 100).round(1)
    summary["savings_rate_pct"] = (summary["savings_usd"] / summary["income_usd"] * 100).round(1)
    summary["overspent"] = summary["net_usd"] < 0

    lookup = users.set_index("user_id")[["country", "currency", "city"]]
    summary = summary.join(lookup, on="user_id").reset_index()
    columns = [
        "user_id",
        "month",
        "country",
        "city",
        "currency",
        "income_usd",
        "spend_usd",
        "savings_usd",
        "outflow_usd",
        "net_usd",
        "rent_usd",
        "food_usd",
        "rent_pct_of_income",
        "savings_rate_pct",
        "overspent",
    ]
    return summary[columns].sort_values(["user_id", "month"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    args = parser.parse_args()
    workspace = resolve_workspace(args.customer)

    rates = load_rates(workspace.fx_rates)
    transactions = pd.read_csv(workspace.transactions, parse_dates=["date"])
    users = pd.read_csv(workspace.users)

    converted = to_usd(transactions, rates)
    converted.to_csv(workspace.transactions_usd, index=False)

    summary = build_monthly_summary(converted, users)
    summary.to_csv(workspace.monthly_summary, index=False)

    print(f"workspace: {workspace.root}")
    print(f"wrote {len(converted):>4} rows -> {workspace.transactions_usd}")
    print(f"wrote {len(summary):>4} rows -> {workspace.monthly_summary}")
    print(f"\nFX source : {rates['source'].iloc[0]}")
    print(f"FX method : {rates['rate_type'].iloc[0]}")
    print(f"months    : {', '.join(sorted(converted['month'].unique()))}")
    print(f"overspent user-months: {int(summary['overspent'].sum())} of {len(summary)}")


if __name__ == "__main__":
    main()
