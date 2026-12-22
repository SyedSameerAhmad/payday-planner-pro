"""Inspect or update one customer's saved budget configuration.

Examples:
    python3 scripts/manage_budget_config.py --show
    python3 scripts/manage_budget_config.py --customer demo --display-currency GBP
    python3 scripts/manage_budget_config.py --user U001 --category Food --share 0.20
    python3 scripts/manage_budget_config.py --user U003 --category Shopping --limit 300
    python3 scripts/manage_budget_config.py --user U005 --savings-goal 0.25
    python3 scripts/manage_budget_config.py --reset-user U001
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import DEFAULT_SHARES, load_config, save_config  # noqa: E402
from payday.display import DISPLAY_CURRENCIES, validate_display_currency  # noqa: E402
from payday.workspace import resolve_workspace  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    parser.add_argument("--show", action="store_true", help="print the current config")
    parser.add_argument("--user", help="user id to customize, e.g. U001")
    parser.add_argument("--category", help="category to customize")
    parser.add_argument("--share", type=float, help="new category share, e.g. 0.20")
    parser.add_argument("--limit", type=float, help="new custom dollar limit")
    parser.add_argument("--savings-goal", type=float, help="new savings share for this user")
    parser.add_argument("--reset-user", help="remove all overrides for a user")
    parser.add_argument(
        "--display-currency",
        help=f"currency for customer-facing display: {', '.join(DISPLAY_CURRENCIES)}",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    workspace = resolve_workspace(args.customer)
    path = workspace.budget_config
    config = load_config(path)

    if args.show:
        print(json.dumps(config, indent=2))
        return

    if args.reset_user:
        config["overrides"].pop(args.reset_user, None)
        save_config(config, path)
        print(f"{args.customer}: removed overrides for {args.reset_user}")
        return

    if args.display_currency:
        code = validate_display_currency(args.display_currency)
        config["display_currency"] = code
        save_config(config, path)
        print(f"{args.customer}: display currency = {code}")
        print(f"saved {path}; regenerate the spreadsheet to apply it")
        return

    if not args.user:
        raise SystemExit("provide --user, --reset-user, --display-currency, or --show")

    override = config["overrides"].setdefault(args.user, {})

    if args.savings_goal is not None:
        if args.savings_goal <= 0:
            raise SystemExit("savings goal must be positive")
        override.setdefault("shares", {})["Savings"] = args.savings_goal
        print(f"{args.user}: savings goal = {args.savings_goal:.0%}")
    elif args.limit is not None:
        if not args.category or args.category not in DEFAULT_SHARES:
            raise SystemExit(f"--limit needs a known --category: {sorted(DEFAULT_SHARES)}")
        if args.limit <= 0:
            raise SystemExit("limit must be positive")
        override.setdefault("limits_usd", {})[args.category] = args.limit
        print(f"{args.user}: {args.category} limit = {args.limit:,.2f}")
    elif args.share is not None:
        if not args.category or args.category not in DEFAULT_SHARES:
            raise SystemExit(f"--share needs a known --category: {sorted(DEFAULT_SHARES)}")
        if args.share <= 0:
            raise SystemExit("share must be positive")
        override.setdefault("shares", {})[args.category] = args.share
        print(f"{args.user}: {args.category} share = {args.share:.0%}")
    else:
        raise SystemExit("nothing to change: use --share, --limit, or --savings-goal")

    save_config(config, path)
    print(f"saved {path}; run 'make budget' to regenerate outputs")


if __name__ == "__main__":
    main()
