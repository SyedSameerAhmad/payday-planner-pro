"""Evaluate actual spend against budgets and write alerts.

Run with:  python3 scripts/evaluate_budgets.py [--customer demo]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import build_alerts, evaluate, load_budgets, load_config  # noqa: E402
from payday.workspace import resolve_workspace  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    args = parser.parse_args()
    workspace = resolve_workspace(args.customer)

    config = load_config(workspace.budget_config)
    budgets = load_budgets(workspace.budgets)
    transactions = pd.read_csv(workspace.transactions_usd, parse_dates=["date"])
    summary = pd.read_csv(workspace.monthly_summary, dtype={"month": str})

    status = evaluate(transactions, budgets, summary, config)
    alerts = build_alerts(status, summary, config)
    status.to_csv(workspace.budget_status, index=False)
    alerts.to_csv(workspace.alerts, index=False)

    print(f"workspace: {workspace.root}")
    print(f"wrote {len(status):>3} rows -> {workspace.budget_status}")
    print(f"wrote {len(alerts):>3} rows -> {workspace.alerts}")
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
