"""Evaluate actual spend against budgets and write alerts.

Run with:  python3 scripts/evaluate_budgets.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import build_alerts, evaluate, load_budgets, load_config  # noqa: E402

DATA = ROOT / "data"


def main() -> None:
    config = load_config()
    budgets = load_budgets()
    transactions = pd.read_csv(DATA / "transactions_usd.csv", parse_dates=["date"])
    summary = pd.read_csv(DATA / "monthly_summary.csv", dtype={"month": str})

    status = evaluate(transactions, budgets, summary, config)
    alerts = build_alerts(status, summary, config)
    status.to_csv(DATA / "budget_status.csv", index=False)
    alerts.to_csv(DATA / "alerts.csv", index=False)

    print(f"wrote {len(status):>3} rows -> {DATA / 'budget_status.csv'}")
    print(f"wrote {len(alerts):>3} rows -> {DATA / 'alerts.csv'}")
    print("\nstatus counts:")
    print(status["status"].value_counts().to_string())
    print("\nalerts by type:")
    print(alerts["alert_type"].value_counts().to_string())
    print("\ncritical alerts:")
    print(
        alerts[alerts["severity"] == "critical"][
            ["alert_id", "user_id", "month", "alert_type", "message"]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
