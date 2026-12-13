# Payday Planner Pro

[![CI](https://github.com/SyedSameerAhmad/payday-planner-pro/actions/workflows/ci.yml/badge.svg)](https://github.com/SyedSameerAhmad/payday-planner-pro/actions/workflows/ci.yml)

A personal-finance analytics toolkit: generate realistic multi-currency transaction data, analyse spending by category, and build toward budgeting insights and alerts.

> **Status:** Week 1 — foundation and sample dataset.

---

## Features

- **Synthetic dataset generator** — 12 fictional users across the US, UK, Canada, Australia, and Germany, with ~3 months of realistic, deterministic transactions.
- **Multi-currency aware** — amounts are recorded in each user's local currency (USD, GBP, CAD, AUD, EUR).
- **Category taxonomy** — Food, Rent, Transport, Shopping, Utilities, Entertainment, Savings.
- **Data integrity tests** — schema, null, currency, and category checks run in CI.
- **Fixed seed** — regenerating the data always produces identical files.

## Project structure

```
payday-planner-pro/
├── data/                     # generated sample CSVs (committed for convenience)
│   ├── users.csv
│   ├── categories.csv
│   └── transactions.csv
├── docs/
│   └── data-dictionary.md    # column definitions and conventions
├── scripts/
│   └── generate_sample_data.py
├── tests/
│   └── test_data.py          # pandas-based data integrity tests
├── .github/workflows/ci.yml  # lint + test on push/PR
├── Makefile                  # common tasks
├── pyproject.toml            # package metadata, ruff + pytest config
├── requirements.txt
└── LICENSE
```

## Quick start

**Requirements:** Python 3.12+ (tested on 3.14).

```bash
git clone <repo-url>
cd payday-planner-pro

# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Regenerate the sample dataset (optional — data/ is committed)
python3 scripts/generate_sample_data.py

# 4. Run the data checks
pytest -q
```

Using `make`:

```bash
make data     # regenerate CSVs
make test     # run tests
make lint     # ruff
```

## Dataset at a glance

| File | Rows | Description |
|---|---|---|
| `data/users.csv` | 12 | One row per fictional user |
| `data/categories.csv` | 7 | Spending/saving category taxonomy |
| `data/transactions.csv` | 506 | Sep–Nov 2026 transactions |

See [`docs/data-dictionary.md`](docs/data-dictionary.md) for every column.

### Example: spending by category for one user

```python
import pandas as pd

tx = pd.read_csv("data/transactions.csv", parse_dates=["date"])

budget = (
    tx.query("user_id == 'U001' and type == 'expense'")
    .groupby("category")["amount"]
    .sum()
    .sort_values(ascending=False)
)
print(budget)
```

### Example: rent as a share of income

```python
import pandas as pd

users = pd.read_csv("data/users.csv")
tx = pd.read_csv("data/transactions.csv", parse_dates=["date"])

rent = tx[tx.category == "Rent"].groupby("user_id")["amount"].mean()
ratio = (rent / users.set_index("user_id")["monthly_income"]).round(2)
print(ratio.sort_values(ascending=False))
```

## Conventions

- **Amounts are positive**, in the user's local currency. `type` distinguishes `income` from `expense`.
- **Salary** is the only income category; it is deliberately not part of the seven spending categories.
- **Savings** is a category with `type = savings` and represents a transfer out of the spending budget.
- **Never aggregate `amount` across currencies.** Convert with an FX table first (planned for Week 2).

## Roadmap

| Week | Focus |
|---|---|
| 1 | Environment, sample dataset, categories, repository ✅ |
| 2 | Data cleaning, FX conversion, EDA notebooks |
| 3 | Budgeting engine and category limits |
| 4 | Insights, alerts, and reporting |

## License

[MIT](LICENSE)
