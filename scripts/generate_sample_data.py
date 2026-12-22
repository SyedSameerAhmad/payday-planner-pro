"""Generate fictional sample data for Payday Planner Pro (Week 1).

Creates:
    data/users.csv        -- 12 fictional users
    data/categories.csv   -- the 7 spending/saving categories
    data/transactions.csv -- ~3 months of transactions per user

The dataset is Western-oriented: users in the US (USD), Canada (CAD),
the UK (GBP), Australia (AUD) and Germany (EUR). Base amounts are
defined in USD and scaled per currency so the numbers look realistic.

Deterministic: the same seed always produces the same files.

Usage:
    python3 scripts/generate_sample_data.py
"""

from __future__ import annotations

import csv
import random
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.workspace import resolve_workspace  # noqa: E402

SEED = 42
MONTHS = [(2026, 9), (2026, 10), (2026, 11)]  # Sep, Oct, Nov 2026

CATEGORIES = [
    ("Food", "expense", "Groceries, restaurants, cafes"),
    ("Rent", "expense", "Monthly housing payment"),
    ("Transport", "expense", "Fuel, ride-hailing, public transport"),
    ("Shopping", "expense", "Clothing, electronics, personal items"),
    ("Utilities", "expense", "Electricity, gas, internet, mobile"),
    ("Entertainment", "expense", "Streaming, cinema, outings"),
    ("Savings", "savings", "Transfers into savings or investments"),
]

INCOME_CATEGORY = "Salary"

# Rough purchasing-power scale from USD to each local currency.
CURRENCY_SCALE = {"USD": 1.0, "CAD": 1.35, "GBP": 0.8, "AUD": 1.52, "EUR": 0.93}

# Rent is much more expensive in a few of these cities; the base ratio alone
# understates them (especially London and New York).
CITY_RENT_MULTIPLIER = {
    "Austin": 1.0,
    "Seattle": 1.25,
    "New York": 1.7,
    "Toronto": 1.2,
    "Vancouver": 1.3,
    "London": 1.8,
    "Manchester": 1.05,
    "Edinburgh": 1.1,
    "Sydney": 1.35,
    "Melbourne": 1.15,
    "Berlin": 1.1,
    "Munich": 1.2,
}

# A few deliberately difficult months, so a budgeting tool has overspends to flag.
# Keys: (user_id, (year, month)); values: (description, category, low USD, high USD).
OVERSPEND_EVENTS = {
    ("U004", (2026, 10)): ("Car repair", "Transport", 1_800, 3_200),
    ("U006", (2026, 11)): ("Laptop replacement", "Shopping", 1_400, 2_200),
    ("U009", (2026, 9)): ("Holiday trip", "Entertainment", 2_000, 3_000),
}

# user_id, name, email, city, country, currency, monthly income in USD
USERS = [
    ("U001", "Ava Thompson", "ava.thompson@example.com", "Austin", "United States", "USD", 4_800),
    ("U002", "Liam Carter", "liam.carter@example.com", "Seattle", "United States", "USD", 6_200),
    ("U003", "Sophie Martin", "sophie.martin@example.com", "Toronto", "Canada", "CAD", 4_100),
    ("U004", "Noah Wilson", "noah.wilson@example.com", "Vancouver", "Canada", "CAD", 3_600),
    ("U005", "Emily Clarke", "emily.clarke@example.com", "London", "United Kingdom", "GBP", 3_400),
    (
        "U006",
        "Oliver Bennett",
        "oliver.bennett@example.com",
        "Manchester",
        "United Kingdom",
        "GBP",
        2_600,
    ),
    ("U007", "Isla Murphy", "isla.murphy@example.com", "Edinburgh", "United Kingdom", "GBP", 4_300),
    ("U008", "Jack Robinson", "jack.robinson@example.com", "Sydney", "Australia", "AUD", 5_100),
    ("U009", "Chloe Harris", "chloe.harris@example.com", "Melbourne", "Australia", "AUD", 3_900),
    ("U010", "Lena Fischer", "lena.fischer@example.com", "Berlin", "Germany", "EUR", 3_200),
    ("U011", "Jonas Weber", "jonas.weber@example.com", "Munich", "Germany", "EUR", 4_600),
    ("U012", "Grace Turner", "grace.turner@example.com", "New York", "United States", "USD", 7_400),
]

# Amounts below are in USD; they are scaled by the user's currency.
EXPENSE_ITEMS = {
    "Food": [
        ("Weekly groceries", 60, 160),
        ("Restaurant dinner", 15, 70),
        ("Coffee and snacks", 4, 12),
    ],
    "Transport": [
        ("Fuel", 35, 90),
        ("Ride-hailing trip", 8, 30),
        ("Public transport pass", 25, 90),
    ],
    "Shopping": [
        ("Clothing", 25, 150),
        ("Electronics accessory", 30, 200),
        ("Personal care items", 10, 50),
    ],
    "Entertainment": [
        ("Streaming subscription", 10, 25),
        ("Cinema tickets", 12, 35),
        ("Weekend outing", 25, 90),
    ],
}

PAYMENT_METHODS = ["card", "cash", "bank_transfer", "wallet"]


class Money:
    """Converts base (USD) amounts into a user's local currency."""

    def __init__(self, currency: str) -> None:
        self.scale = CURRENCY_SCALE[currency]

    def amount(
        self, low: float, high: float, spread: float = 0.15, rng: random.Random = random
    ) -> int:
        value = rng.uniform(low, high) * self.scale
        value *= 1 + rng.uniform(-spread, spread)
        return max(1, int(round(value)))


def month_days(year: int, month: int) -> list[date]:
    """All dates in a given month."""
    d = date(year, month, 1)
    days = []
    while d.month == month:
        days.append(d)
        d += timedelta(days=1)
    return days


def build_transactions(
    users: list[tuple] | None = None,
    events: dict | None = None,
    seed: int = SEED,
) -> list[dict]:
    """Build deterministic transactions for the given user tuples.

    ``users`` uses the same 7-field shape as ``USERS``; ``events`` uses the
    ``OVERSPEND_EVENTS`` shape. Passing empty events is how new customer
    workspaces are generated without the demo users' one-off anomalies.
    """
    users = USERS if users is None else users
    events = OVERSPEND_EVENTS if events is None else events
    rng = random.Random(seed)
    rows: list[dict] = []
    txn_no = 0

    for user_id, _, _, city, _, currency, income_usd in users:
        money = Money(currency)
        income = round(income_usd * CURRENCY_SCALE[currency])

        # Rent is roughly a quarter to a third of income, adjusted by city.
        rent_base = min(
            income * 0.45,  # cap rent burden at 45% of net income
            income * rng.uniform(0.24, 0.34) * CITY_RENT_MULTIPLIER.get(city, 1.0),
        )

        for year, month in MONTHS:
            days = month_days(year, month)
            monthly: list[tuple[date, str, str, int, str]] = []

            # Salary arrives on the 25th (or last day if shorter month).
            payday = date(year, month, 25) if month != 2 else date(year, month, 28)
            monthly.append((payday, INCOME_CATEGORY, "Monthly salary", income, "bank_transfer"))

            # Rent on the 1st.
            monthly.append(
                (
                    days[0],
                    "Rent",
                    "Monthly rent",
                    min(
                        int(income * 0.45),  # cap applies after jitter too
                        max(1, int(round(rent_base * rng.uniform(0.97, 1.03)))),
                    ),
                    "bank_transfer",
                )
            )

            # Utilities around the 8th-12th.
            for label, low, high in [
                ("Electricity bill", 55, 180),
                ("Internet bill", 45, 90),
                ("Mobile bill", 20, 65),
            ]:
                monthly.append(
                    (
                        rng.choice(days[7:12]),
                        "Utilities",
                        label,
                        money.amount(low, high, rng=rng),
                        rng.choice(["card", "wallet"]),
                    )
                )

            # Groceries: one shop per week.
            for week in range(4):
                monthly.append(
                    (
                        days[min(week * 7 + rng.randint(1, 4), len(days) - 1)],
                        "Food",
                        "Weekly groceries",
                        money.amount(60, 160, rng=rng),
                        rng.choice(["card", "cash"]),
                    )
                )

            # 3-5 extra discretionary transactions.
            for _ in range(rng.randint(3, 5)):
                category = rng.choice(list(EXPENSE_ITEMS))
                label, low, high = rng.choice(EXPENSE_ITEMS[category])
                monthly.append(
                    (
                        rng.choice(days),
                        category,
                        label,
                        money.amount(low, high, rng=rng),
                        rng.choice(PAYMENT_METHODS),
                    )
                )

            # Occasional one-off purchase can push a user over budget.
            event = events.get((user_id, (year, month)))
            if event:
                label, category, low_usd, high_usd = event
                monthly.append(
                    (
                        rng.choice(days),
                        category,
                        label,
                        money.amount(low_usd, high_usd, 0.05, rng),
                        rng.choice(PAYMENT_METHODS),
                    )
                )

            # Savings transfer the day after payday, or last day if overflow.
            save_day = payday + timedelta(days=1)
            if save_day > days[-1]:
                save_day = days[-1]
            savings_rate = rng.uniform(0.08, 0.2)
            monthly.append(
                (
                    save_day,
                    "Savings",
                    "Transfer to savings account",
                    money.amount(
                        income * savings_rate * 0.9, income * savings_rate * 1.1, 0.05, rng
                    ),
                    "bank_transfer",
                )
            )

            for txn_date, category, description, amount, method in sorted(monthly):
                txn_no += 1
                rows.append(
                    {
                        "transaction_id": f"TXN{txn_no:05d}",
                        "user_id": user_id,
                        "date": txn_date.isoformat(),
                        "type": "income" if category == INCOME_CATEGORY else "expense",
                        "category": category,
                        "description": description,
                        "amount": amount,
                        "currency": currency,
                        "payment_method": method,
                    }
                )

    return rows


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows):>4} rows -> {path}")


USER_COLUMNS = [
    "user_id",
    "name",
    "email",
    "city",
    "country",
    "monthly_income",
    "currency",
    "joined_date",
]
CATEGORY_COLUMNS = ["category", "type", "description"]
TRANSACTION_COLUMNS = [
    "transaction_id",
    "user_id",
    "date",
    "type",
    "category",
    "description",
    "amount",
    "currency",
    "payment_method",
]


def build_user_rows(users: list[tuple] | None = None, seed: int = SEED) -> list[dict]:
    users = USERS if users is None else users
    rows = []
    for index, (user_id, name, email, city, country, currency, income_usd) in enumerate(users):
        rng = random.Random(seed + index)
        rows.append(
            {
                "user_id": user_id,
                "name": name,
                "email": email,
                "city": city,
                "country": country,
                "monthly_income": round(income_usd * CURRENCY_SCALE[currency]),
                "currency": currency,
                "joined_date": date(2025, rng.randint(1, 12), rng.randint(1, 28)).isoformat(),
            }
        )
    return rows


def build_category_rows() -> list[dict]:
    return [
        {"category": name, "type": kind, "description": desc} for name, kind, desc in CATEGORIES
    ]


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="must be 'demo'")
    args = parser.parse_args()
    if args.customer != "demo":
        raise SystemExit(
            "the sample generator only writes the demo workspace; "
            "use scripts/create_customer.py for a real customer"
        )
    workspace = resolve_workspace()
    if not workspace.fx_rates.exists():
        shutil.copy2(ROOT / "data" / "fx_rates.csv", workspace.fx_rates)
    write_csv(workspace.users, USER_COLUMNS, build_user_rows())
    write_csv(workspace.categories, CATEGORY_COLUMNS, build_category_rows())
    write_csv(workspace.transactions, TRANSACTION_COLUMNS, build_transactions())
    print(f"workspace: {workspace.root}")


if __name__ == "__main__":
    main()
