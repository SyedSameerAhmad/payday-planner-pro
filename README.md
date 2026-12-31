# Payday Planner Pro

[![CI](https://github.com/SyedSameerAhmad/payday-planner-pro/actions/workflows/ci.yml/badge.svg)](https://github.com/SyedSameerAhmad/payday-planner-pro/actions/workflows/ci.yml)

A personal-finance analytics toolkit: generate realistic multi-currency transaction data, analyse spending by category, and turn the results into a customer-ready budget workbook.

> **Status:** Week 5 (`v0.5.0`) — customer-facing browser application complete: read-only dashboard, workspace management, display-currency switch, and Excel download. Internal analysis remains USD-only.

---

## Features

- **Isolated customer workspaces** — each customer has their own folder under `data/customers/<id>/` with private records, budgets, config, reports, and workbook. No customer can see another's data.
- **Customer-facing web app** — a FastAPI + Jinja2 dashboard with cream/beige and sage-green styling: financial overview, budget health, category progress bars, alerts, historical monthly comparison, workspace selector/creation, display-currency switch, and workbook download (`make serve`). Minimal JavaScript (one inline `onchange` submit for month selection).
- **Customer-facing spreadsheet** — a styled `.xlsx` with Budget, Alerts, Monthly Summary, and About sheets; the CLI and CSVs remain the development interface.
- **Display-only currency views** — GBP, EUR, CAD, AUD or USD using the same ECB monthly-average rates as the USD normalization. Both the web app and workbook state plainly that this is **not** a live quote, bank transaction, or promise to convert money.
- **Synthetic demo dataset** — 12 fictional users across the US, UK, Canada, Australia, and Germany, ~3 months of deterministic transactions.
- **Multi-currency aware** — amounts are recorded locally and normalized to USD; raw amounts are never summed across currencies.
- **Category taxonomy** — Food, Rent, Transport, Shopping, Utilities, Entertainment, Savings.
- **Real FX data** — ECB daily reference rates, averaged by month, with the raw JSON kept for audit.
- **Budgeting engine** — caps plus a savings floor, remaining budget, severity rules, and explainable recommendations. Rent affordability is a separate concern, not a violation.
- **Reproducible** — fixed seed, deterministic CSVs, and byte-identical Excel files on regeneration.
- **Tested in CI** — 74 tests on Python 3.12 and 3.13.

---

## Project structure

```
payday-planner-pro/
├── data/
│   ├── reference/               # raw ECB daily JSON (shared, read-only audit)
│   ├── fx_rates.csv             # canonical ECB monthly averages (shared)
│   ├── categories.csv           # canonical 7-category taxonomy (shared)
│   └── customers/
│       ├── demo/                # original 12 demo users (default workspace)
│       │   ├── users.csv
│       │   ├── categories.csv
│       │   ├── fx_rates.csv
│       │   ├── transactions.csv
│       │   ├── transactions_usd.csv
│       │   ├── monthly_summary.csv
│       │   ├── budget_config.json
│       │   ├── budgets.csv
│       │   ├── budget_status.csv
│       │   ├── alerts.csv
│       │   ├── budget_view_USD.xlsx  # + GBP, EUR, CAD, AUD
│       │   └── reports/              # EDA report + 5 charts
│       ├── alice/               # independent GBP-display customer
│       └── bob/                 # independent CAD-display customer
├── docs/
│   └── data-dictionary.md
├── src/payday/
│   ├── workspace.py             # per-customer path resolution and creation
│   ├── display.py               # display-only conversion and disclaimer
│   ├── spreadsheet.py           # shared workbook builder (CLI + web download)
│   ├── fx.py                    # ECB rate loading + USD conversion
│   └── budget.py                # limits, evaluation, alerts
├── web/
│   ├── app.py                   # FastAPI factory, static mount, friendly error pages
│   ├── routes.py                # HTTP routes and request validation
│   ├── services.py              # dashboard aggregation and workspace creation
│   ├── templates/               # base, home, customer, error pages (Jinja2)
│   └── static/style.css         # cream/beige, sage green, responsive layout
├── scripts/
│   ├── create_customer.py       # scaffold a new isolated customer
│   ├── generate_sample_data.py  # demo data only
│   ├── prepare_analysis_data.py
│   ├── eda_report.py
│   ├── generate_budgets.py
│   ├── evaluate_budgets.py
│   ├── manage_budget_config.py
│   └── export_customer_spreadsheet.py
├── tests/
│   ├── test_data.py             # schema, values, currencies
│   ├── test_fx.py               # rates, USD conversion, summary
│   ├── test_budget.py           # budgets, status, alerts, config
│   ├── test_workspace.py        # isolation and customer ids
│   ├── test_display.py          # display math, config, workbook contents
│   ├── test_regression.py       # Week 1-3 results unchanged by migration
│   └── test_web.py              # routes, isolation, filters, download
├── .github/workflows/ci.yml
├── Makefile
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

All customer-scoped scripts accept `--customer <id>` and default to `demo`. Customer ids are lowercased and restricted to letters, digits, `-` and `_`.

---

## Quick start

**Requirements:** Python 3.12+ (tested on 3.14).

```bash
git clone <repo-url>
cd payday-planner-pro

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Regenerate the demo workspace (all files are committed already)
make data
make budget CUSTOMER=demo
make spreadsheet CUSTOMER=demo

pytest -q
```

Using `make`:

```bash
make list-customers                          # list complete workspaces
make fx CUSTOMER=alice                       # USD data for one customer
make eda CUSTOMER=alice                      # charts + report inside that workspace
make budget CUSTOMER=alice                   # budgets + status + alerts
make spreadsheet CUSTOMER=alice CURRENCY=GBP # customer-facing workbook
make customer CUSTOMER=alice                 # the whole pipeline for one customer
make serve                                   # web app at http://127.0.0.1:8000
make check                                   # ruff + pytest (same as CI)
```

### Create a new customer

```bash
python3 scripts/create_customer.py \
    --customer carol --name "Carol Brown" \
    --city Sydney --country Australia --currency AUD \
    --income-usd 5000 --display-currency AUD
make customer CUSTOMER=carol
```

The sample generator deliberately refuses to write to any workspace other than `demo`; real customers must be created through `create_customer.py` (or the **Create a customer workspace** form on the web app's home page) and populated with their own records.

### Configure a customer

Configuration lives in `data/customers/<id>/budget_config.json`, so changing one customer never affects another.

```bash
python3 scripts/manage_budget_config.py --customer demo --display-currency GBP
python3 scripts/manage_budget_config.py --customer demo --user U001 --category Food --share 0.20
python3 scripts/manage_budget_config.py --customer demo --user U003 --category Shopping --limit 300
python3 scripts/manage_budget_config.py --customer demo --user U005 --savings-goal 0.25
python3 scripts/manage_budget_config.py --customer alice --show
make budget CUSTOMER=demo
make spreadsheet CUSTOMER=demo
```

`display_currency` only changes the presentation layer. All budgets, limits, alerts, and calculations stay in USD.

### The customer-facing workbook

`data/customers/<id>/budget_view_<CURRENCY>.xlsx` contains:

| Sheet | Contents |
|---|---|
| **Budget** | Limit, spend, remaining and utilization per user-month-category, in USD plus the selected display currency, with status shading |
| **Alerts** | Ranked alerts with severity shading, supporting numbers, and a recommended next step |
| **Monthly Summary** | Income, spend, savings, outflow, net and rent per user-month |
| **About** | Customer id, display rate and month, regeneration command, the exact disclaimer, and how to read the sheets |

> **Display disclaimer:** *"Display only; not a live exchange quote, bank transaction, or promise to convert or transfer. All internal calculations remain USD."*
>
> The workbook also states the full Week 4 wording: *"Display-only conversion using monthly-average ECB reference rates. This is not a live exchange quote, a bank transaction, or a promise to convert or transfer money. All internal calculations remain in USD."*

The latest month in the rate table is used unless a month is passed explicitly. For USD, display columns are omitted because they would duplicate the USD columns.

### Customer web app (Week 5)

**Running locally** (a virtualenv is recommended on Arch / PEP 668 systems):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
make serve
# open http://127.0.0.1:8000
```

The app is read-only with respect to budgets — it never edits category limits, savings goals, or budget configuration (reserved for Week 6) and never changes the USD calculation engine.

| Route | What it does |
|---|---|
| `GET /` | Lists complete customer workspaces (`demo`, `alice`, `bob`) with last-updated timestamps and a form to create a new isolated workspace |
| `POST /workspaces/create` | Validates input, creates a new isolated workspace via `payday.workspace.create_workspace`, and runs the existing CLI pipeline (USD normalization, EDA reports, budgets, alerts, workbook) |
| `GET /customer/<id>?currency=GBP&status=over&severity=all&month=all` | Read-only dashboard: financial overview, budget health, category progress bars, alerts, historical monthly comparison, budget status and alert tables, last-updated timestamp, monthly navigation, display currency with USD reference amounts, and the exact disclaimers |
| `GET /customer/<id>/download?currency=GBP` | Downloads the same deterministic workbook produced by `scripts/export_customer_spreadsheet.py` |

The display currency defaults to `display_currency` in that customer's `budget_config.json`; the currency switch and download share the same choice. Workspace selection/creation is a development/demo mechanism, **not production authentication** — strict isolation is enforced by resolving all paths through `payday.workspace`. Unknown customers return 404; unsupported currencies and invalid filters/months return 400, both with helpful HTML error pages. No live FX quote is fetched.

**Architecture:** `web/app.py` builds the FastAPI app, mounts `/static`, and renders friendly 400/404 pages; `web/routes.py` handles validation and HTTP responses; `web/services.py` aggregates already-computed USD CSVs into display-ready view models and delegates new-workspace creation to `scripts/`; `web/templates/` holds Jinja2 pages; `web/static/style.css` holds the responsive cream/beige/sage theme. No financial formulas are duplicated in the web layer.

---

## Demo dataset at a glance

Paths below are relative to `data/customers/demo/`.

| File | Rows | Description |
|---|---|---|
| `users.csv` | 12 | One row per fictional user |
| `categories.csv` | 7 | Spending/saving category taxonomy |
| `fx_rates.csv` | 15 | 3 months × 5 currencies, ECB monthly averages |
| `transactions.csv` | 507 | Sep–Nov 2026 local-currency transactions |
| `transactions_usd.csv` | 507 | Transactions with `amount_usd` and rate used |
| `monthly_summary.csv` | 36 | Per user-month income, spend, savings, flags |
| `budgets.csv` | 84 | Per-user category limits (caps + savings floor) |
| `budget_status.csv` | 252 | Actual vs limit per user-month-category |
| `alerts.csv` | 66 | Severity-rated alerts with recommendations |

See [`docs/data-dictionary.md`](docs/data-dictionary.md) for every column.

### Example: cross-currency analysis (safe)

```python
import pandas as pd

tx = pd.read_csv("data/customers/demo/transactions_usd.csv")
budget = (
    tx.query("type == 'expense' and category != 'Savings'")
    .groupby("category")["amount_usd"]
    .sum()
    .sort_values(ascending=False)
)
print(budget)
```

### Example: remaining budget and breaches

```python
import pandas as pd

status = pd.read_csv("data/customers/demo/budget_status.csv", dtype={"month": str})
cols = ["category", "monthly_limit_usd", "actual_usd", "remaining_usd", "status"]
print(status[(status["user_id"] == "U001") & (status["month"] == "2026-09")][cols])

alerts = pd.read_csv("data/customers/demo/alerts.csv", dtype={"month": str})
print(alerts["alert_type"].value_counts())
print(alerts[alerts["severity"] == "critical"][["user_id", "month", "message"]])
```

### Results

- **Week 2:** $99,273.30 USD expense spend; $24,932.97 savings; highest rent burden U012 (New York, 44.6%); 3 overspent user-months of 36.
- **Week 3:** 84 limits (72 caps + 12 savings floors), 252 status rows (188 under, 13 near, 51 over), 66 alerts (22 missed savings, 17 rent affordability, 13 category over, 11 near limit, 3 month overspent).
- **Week 4:** all Week 1–3 demo results unchanged after migration; three isolated workspaces (`demo`, `alice`, `bob`) and all five demo display workbooks generated and tested.
- **Week 5:** read-only web dashboard per customer with financial overview, budget health, category progress bars, monthly comparison, filters, optional workspace creation, display-currency switch, and identical workbook downloads; 74 tests total.

Full EDA report: `data/customers/demo/reports/eda_report.md`.

---

## Conventions

- **Amounts are positive**, in the customer's local currency. `type` distinguishes `income` from `expense`.
- **Salary** is the only income category and is not part of the seven spending categories.
- **Savings** is an `expense` representing a transfer out of the spending budget; tracked as a minimum floor.
- **Never aggregate `amount` across currencies.** Use `amount_usd` from `transactions_usd.csv`.
- **FX rates** are monthly averages of ECB daily reference rates; raw daily data is in `data/reference/`.
- **Display conversion** is `display_amount = usd_amount × units_per_usd(currency, month)`. It is presentation only; no live quote, no transaction, no conversion promise.
- **Budgets** are USD income-share based and customizable per customer. Spending categories are maximum caps; Savings is a minimum floor. `status == "over"` always means a violation.
- **Rent** has no tolerance folded into its 35% recommended budget; actual rent share above 35% raises a separate `high` affordability alert.
- **`remaining_usd`** is `monthly_limit_usd − actual_usd`: negative means a cap was overspent; positive on a floor means still needed to hit the savings goal.
- **Customer isolation:** ids are local to a workspace; a `U001` in one customer's folder is unrelated to a `U001` in another's.

## Roadmap

| Week | Focus |
|---|---|
| 1 | Environment, sample dataset, categories, repository ✅ |
| 2 | Data validation, FX conversion, EDA charts + report ✅ |
| 3 | Budgeting engine, category limits, alerts ✅ |
| 4 | Isolated customers, display currency, spreadsheet deliverable ✅ |
| 5 | Customer-facing web app (dashboard, workspace management, currency switch, download) ✅ |
| 6 | Planned: edit category limits and savings goals in the web UI |

## License

[MIT](LICENSE)
