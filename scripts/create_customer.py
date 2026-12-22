"""Create a new, isolated customer workspace with its own records and config.

Example:
    python3 scripts/create_customer.py --customer alice --name "Alice Smith" \
        --city London --country "United Kingdom" --currency GBP \
        --income-usd 5200 --display-currency GBP

Then run the pipeline for that customer:
    make customer CUSTOMER=alice
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from generate_sample_data import (  # noqa: E402
    TRANSACTION_COLUMNS,
    USER_COLUMNS,
    build_transactions,
    build_user_rows,
)

from payday.budget import DEFAULT_CONFIG  # noqa: E402
from payday.display import validate_display_currency  # noqa: E402
from payday.workspace import create_workspace  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", required=True, help="new customer id, e.g. alice")
    parser.add_argument("--name", required=True, help="customer's display name")
    parser.add_argument("--user-id", default="C001", help="user id inside this workspace")
    parser.add_argument("--city", required=True)
    parser.add_argument("--country", required=True)
    parser.add_argument("--currency", required=True, help="transaction currency")
    parser.add_argument("--income-usd", type=float, required=True, help="monthly net income in USD")
    parser.add_argument("--display-currency", default="USD")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    display_currency = validate_display_currency(args.display_currency)
    email = f"{args.name.strip().lower().replace(' ', '.')}@example.com"
    user = (
        args.user_id,
        args.name,
        email,
        args.city,
        args.country,
        args.currency.upper(),
        args.income_usd,
    )

    config = copy.deepcopy(DEFAULT_CONFIG)
    config["display_currency"] = display_currency

    workspace = create_workspace(
        args.customer,
        users=pd.DataFrame(build_user_rows([user]), columns=USER_COLUMNS),
        transactions=pd.DataFrame(
            build_transactions([user], events={}), columns=TRANSACTION_COLUMNS
        ),
        config=config,
    )
    print(f"created isolated workspace: {workspace.root}")
    user_rows = build_user_rows([user])
    tx_rows = build_transactions([user], events={})
    print(f"users: {len(user_rows)}, transactions: {len(tx_rows)}")
    print(f"display currency: {display_currency}")
    print(f"next: make customer CUSTOMER={args.customer}")


if __name__ == "__main__":
    main()
