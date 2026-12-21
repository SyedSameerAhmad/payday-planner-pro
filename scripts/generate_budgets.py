"""Generate per-user category budgets from observed income.

Run with:  python3 scripts/generate_budgets.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import build_budgets, load_config  # noqa: E402

DATA = ROOT / "data"


def main() -> None:
    users = pd.read_csv(DATA / "users.csv")
    summary = pd.read_csv(DATA / "monthly_summary.csv")
    config = load_config()
    budgets = build_budgets(users, summary, config)
    budgets.to_csv(DATA / "budgets.csv", index=False)

    print(f"wrote {len(budgets):>3} rows -> {DATA / 'budgets.csv'}")
    print(f"default shares total: {sum(config['shares'].values()):.0%}")
    print(f"user overrides: {len(config['overrides'])}")
    print(budgets.groupby("goal_type")["monthly_limit_usd"].agg(["count", "mean"]).round(2))
    print("\nexample limits for U001:")
    print(
        budgets[budgets["user_id"] == "U001"][
            ["category", "goal_type", "monthly_limit_usd"]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
