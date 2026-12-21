# Payday Planner Pro

[![CI](https://github.com/SyedSameerAhmad/payday-planner-pro/actions/workflows/ci.yml/badge.svg)](https://github.com/SyedSameerAhmad/payday-planner-pro/actions/workflows/ci.yml)

A personal-finance analytics toolkit: generate realistic multi-currency transaction data, analyse spending by category, and build toward budgeting insights and alerts.

> **Status:** Week 3 — configurable budgets, remaining budget, severity rules, and explainable recommendations complete.

---

## Features

- **Synthetic dataset generator** — 12 fictional users across the US, UK, Canada, Australia, and Germany, with ~3 months of realistic, deterministic transactions.
- **Multi-currency aware** — amounts are recorded locally (USD, GBP, CAD, AUD, EUR) and normalized to USD with real ECB monthly-average rates.
- **Category taxonomy** — Food, Rent, Transport, Shopping, Utilities, Entertainment, Savings.
- **Data integrity tests** — schema, null, currency, FX, budget, and summary checks run in CI (37 tests).
- **Fixed seed** — regenerating the data always produces identical files.
- **EDA report** — charts and a Markdown summary of spend, rent burden, savings, and overspent months.
- **Budgeting engine** — per-user caps and a savings floor, with **remaining budget**, configurable limits, severity-based alerts, and explainable recommendations.
- **Rent affordability is separate** — 35% of income is a recommendation; actual rent share produces its own `high` alert.
- **Customer-configurable** — change category percentages, custom dollar limits, or the savings goal in `data/budget_config.json`.

## Project structure

```
payday-planner-pro/
├── data/
│   ├── users.csv             # 12 fictional users
│   ├── categories.csv        # 7 categories
│   ├── transactions.csv      # 507 local-currency transactions
│   ├── fx_rates.csv          # monthly ECB-average rates (units per USD)
│   ├── reference/            # raw ECB daily rates (audit trail)
│   ├── transactions_usd.csv  # transactions + amount_usd + rate used
│   ├── monthly_summary.csv   # one row per user per month
│   ├── budgets.csv           # 84 per-user category limits
│   ├── budget_config.json    # saved, customizable preferences
│   ├── budget_status.csv     # 252 actual-vs-limit rows
│   └── alerts.csv            # 66 severity-rated alerts + recommendations
├── docs/
│   └── data-dictionary.md    # every column, conventions, FX method
├── src/payday/
│   ├── fx.py                 # reusable conversion utilities
│   └── budget.py             # limits, evaluation, alerts
├── scripts/
│   ├── generate_sample_data.py
│   ├── prepare_analysis_data.py
│   ├── eda_report.py
│   ├── generate_budgets.py
│   ├── evaluate_budgets.py
│   └── manage_budget_config.py
├── reports/                  # 5 charts + eda_report.md
├── tests/
│   ├── test_data.py          # dataset integrity
│   ├── test_fx.py            # conversion and summary integrity
│   └── test_budget.py        # budgets, status, alerts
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

# 3. Regenerate everything (optional — all data/ files are committed)
python3 scripts/generate_sample_data.py   # local-currency CSVs
python3 scripts/prepare_analysis_data.py  # USD conversion + monthly summary
python3 scripts/eda_report.py              # charts + reports/eda_report.md
python3 scripts/generate_budgets.py        # per-user category limits
python3 scripts/evaluate_budgets.py        # status + alerts

# 4. Run the data checks
pytest -q
```

Using `make`:

```bash
make data    # regenerate all CSVs
make eda     # regenerate charts and report
make budget  # regenerate budgets, status and alerts
make check   # ruff + pytest (same as CI)
```

Customize a customer's budget (saved to `data/budget_config.json`):

```bash
python3 scripts/manage_budget_config.py --user U001 --category Food --share 0.20
python3 scripts/manage_budget_config.py --user U003 --category Shopping --limit 300
python3 scripts/manage_budget_config.py --user U005 --savings-goal 0.25
python3 scripts/manage_budget_config.py --show
make budget   # apply the saved configuration
```

## Dataset at a glance

| File | Rows | Description |
|---|---|---|
| `data/users.csv` | 12 | One row per fictional user |
| `data/categories.csv` | 7 | Spending/saving category taxonomy |
| `data/transactions.csv` | 507 | Sep–Nov 2026 local-currency transactions |
| `data/fx_rates.csv` | 15 | 3 months × 5 currencies, ECB monthly averages |
| `data/transactions_usd.csv` | 507 | Transactions with `amount_usd` and rate used |
| `data/monthly_summary.csv` | 36 | Per user-month income, spend, savings, flags |
| `data/budgets.csv` | 84 | Per-user category limits (caps + savings floor) |
| `data/budget_status.csv` | 252 | Actual vs limit per user-month-category |
| `data/alerts.csv` | 66 | Severity-rated alerts with recommendations |

See [`docs/data-dictionary.md`](docs/data-dictionary.md) for every column.

### Example: cross-currency analysis (safe)

```python
import pandas as pd

tx = pd.read_csv("data/transactions_usd.csv")  # amount_usd is comparable
budget = (
    tx.query("type == 'expense' and category != 'Savings'")
    .groupby("category")["amount_usd"]
    .sum()
    .sort_values(ascending=False)
)
print(budget)
```

### Example: rent burden and overspend flags

```python
import pandas as pd

summary = pd.read_csv("data/monthly_summary.csv")
print(summary.groupby("user_id")["rent_pct_of_income"].mean().sort_values(ascending=False))
print(summary[summary["overspent"]][["user_id", "month", "net_usd"]])
```

### Example: remaining budget and breaches

```python
import pandas as pd

status = pd.read_csv("data/budget_status.csv", dtype={"month": str})
cols = ["category", "monthly_limit_usd", "actual_usd", "remaining_usd", "status"]
print(status[(status["user_id"] == "U001") & (status["month"] == "2026-09")][cols])

print(status[status["status"] == "over"][["user_id", "month", "category", "variance_usd"]])

alerts = pd.read_csv("data/alerts.csv", dtype={"month": str})
print(alerts["alert_type"].value_counts())
print(alerts[alerts["severity"] == "critical"][["user_id", "month", "message"]])
```

### Week 2 results

- Total expense spend across all users: **$99,273.30 USD**; savings: **$24,932.97**
- Rent is 58% of tracked spend; highest rent burden: U012 (New York, 44.6%)
- **3 overspent user-months** out of 36, caused by a car repair, laptop, and holiday
- Charts and full table: [`reports/eda_report.md`](reports/eda_report.md)

### Week 3 results

- **84 limits**: 72 caps + 12 savings floors, derived from income shares that now total an exact **100%** (Food 18% → 17%). Spending categories are maximum caps; Savings is a minimum floor — unspent headroom does not have to be spent
- **252 status rows**: 188 under, 13 near, 51 over, each with a `remaining_usd` (limit − actual)
- **66 alerts** with configurable severity: 22 missed savings goals (`warning`), 17 rent-affordability concerns (`high`), 13 category overruns (`high`), 11 near-limit warnings (`warning`), 3 overspent months (`critical`)
- Each alert carries an explainable recommendation based on the actual numbers (e.g. "reduce next month's Shopping allocation by $X", "$Y remaining")
- Rent is handled in two separate measurements: 35% of income is the **recommended budget**, while actual rent share above 35% produces a `rent_affordability` alert — **not** a spending violation
- The three injected one-off events are all caught: U004 car repair (Transport), U006 laptop (Shopping), U009 holiday (Entertainment)
- Limits are customizable per user via `data/budget_config.json` (share changes, custom dollar limits, savings goal) while income-share defaults remain unchanged until edited

## Conventions

- **Amounts are positive**, in the user's local currency. `type` distinguishes `income` from `expense`.
- **Salary** is the only income category; it is deliberately not part of the seven spending categories.
- **Savings** is a category with `type = expense` representing a transfer out of the spending budget; it is tracked separately from consumption in the summary and budget tables.
- **Never aggregate `amount` across currencies.** Use `amount_usd` from `transactions_usd.csv`.
- **FX rates** are monthly averages of ECB daily reference rates; the raw daily data is kept in `data/reference/` for audit.
- **Budgets** are income-share based (defaults sum to 100%) but customizable per user in `data/budget_config.json`. Spending categories are maximum caps and Savings is a minimum floor. `status == "over"` always means a constraint was violated: spend above a cap, or savings below the floor.
- **Rent** has no tolerance folded into its limit: 35% of income is a *recommended budget*, and actual rent share above 35% is reported separately as an affordability concern.
- **`remaining_usd`** is `monthly_limit_usd − actual_usd`: negative means a cap was overspent; positive on a floor means still needed to hit the savings goal.

## Roadmap

| Week | Focus |
|---|---|
| 1 | Environment, sample dataset, categories, repository ✅ |
| 2 | Data validation, FX conversion, EDA charts + report ✅ |
| 3 | Budgeting engine, category limits, alerts ✅ |
| 4 | Insights, alerts, and reporting |

## License

[MIT](LICENSE)
