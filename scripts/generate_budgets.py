"""Generate per-user category budgets from observed income.

Run with:  python3 scripts/generate_budgets.py [--customer demo]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import build_budgets, load_config  # noqa: E402
from payday.workspace import resolve_workspace  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    args = parser.parse_args()
    workspace = resolve_workspace(args.customer)

    users = pd.read_csv(workspace.users)
    summary = pd.read_csv(workspace.monthly_summary)
    config = load_config(workspace.budget_config)
    budgets = build_budgets(users, summary, config)
    budgets.to_csv(workspace.budgets, index=False)

    print(f"workspace: {workspace.root}")
    print(f"wrote {len(budgets):>3} rows -> {workspace.budgets}")
    print(f"default shares total: {sum(config['shares'].values()):.0%}")
    print(f"display currency    : {config['display_currency']}")
    print(f"user overrides      : {len(config['overrides'])}")
    print("\nexample limits for the first user:")
    first_user = users["user_id"].iloc[0]
    print(
        budgets[budgets["user_id"] == first_user][
            ["category", "goal_type", "monthly_limit_usd"]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
