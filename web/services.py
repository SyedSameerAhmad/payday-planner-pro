"""Web-layer services: dashboard aggregation and workspace creation.

Reads already-computed USD CSVs from an isolated workspace and adds
display-only currency formatting. Budgeting logic stays in payday/scripts.
"""

from __future__ import annotations

import copy
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from payday.budget import DEFAULT_CONFIG, load_config
from payday.display import (
    DISPLAY_CURRENCIES,
    RATE_METHOD,
    display_rate,
    format_money,
    to_display,
    validate_display_currency,
)
from payday.workspace import ROOT, Workspace, create_workspace, list_customers, resolve_workspace

STATUS_ORDER = {"over": 0, "near": 1, "under": 2}
SEVERITY_ORDER = {"critical": 0, "high": 1, "warning": 2}
CATEGORY_ORDER = ["Rent", "Food", "Transport", "Shopping", "Utilities", "Entertainment", "Savings"]


def _customers_dir() -> Path:
    return ROOT / "data" / "customers"


def workspace_or_none(customer_id: str) -> Workspace | None:
    try:
        workspace = resolve_workspace(customer_id, _customers_dir())
        workspace.require()
    except (ValueError, FileNotFoundError):
        return None
    return workspace


def workspace_last_updated(workspace: Workspace) -> str:
    candidates = [
        workspace.budget_status,
        workspace.alerts,
        workspace.monthly_summary,
        workspace.budget_config,
    ]
    existing = [p.stat().st_mtime for p in candidates if p.exists()]
    stamp = max(existing) if existing else workspace.root.stat().st_mtime
    return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M")


def list_customer_cards() -> list[dict]:
    cards = []
    for customer_id in list_customers(_customers_dir()):
        workspace = resolve_workspace(customer_id, _customers_dir())
        config = load_config(workspace.budget_config)
        users = pd.read_csv(workspace.users)
        summary = pd.read_csv(workspace.monthly_summary)
        cards.append(
            {
                "id": customer_id,
                "display_currency": config.get("display_currency", "USD"),
                "is_demo": customer_id == "demo",
                "user_count": len(users),
                "months": int(summary["month"].nunique()),
                "last_updated": workspace_last_updated(workspace),
            }
        )
    return cards


def _money(amount_usd: float, currency: str, rate: float) -> str:
    return format_money(to_display(amount_usd, rate), currency)


def _percent(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return round((numerator / denominator) * 100, 1)


def _pick_month(requested: str | None, months: list[str]) -> str:
    if requested in months:
        return requested
    if requested == "all":
        return "all"
    return months[-1] if months else "all"


def load_dashboard(workspace: Workspace, currency: str, month: str | None = "all") -> dict:
    code = validate_display_currency(currency)
    rates = pd.read_csv(workspace.fx_rates)
    units_per_usd, rate_month = display_rate(rates, code)

    status = pd.read_csv(workspace.budget_status, dtype={"month": str})
    alerts = pd.read_csv(workspace.alerts, dtype={"month": str})
    summary = pd.read_csv(workspace.monthly_summary, dtype={"month": str})
    users = pd.read_csv(workspace.users)

    user_names = dict(zip(users["user_id"], users["name"], strict=True))
    months = sorted(summary["month"].unique().tolist())
    selected_month = _pick_month(month, months)

    def named(row: dict) -> dict:
        return {**row, "user_name": user_names.get(row["user_id"], row["user_id"])}

    status_rows = []
    for row in status.to_dict("records"):
        limit = float(row["monthly_limit_usd"])
        actual = float(row["actual_usd"])
        pct = min(float(row["utilization_pct"]), 999.0)
        status_rows.append(
            {
                **named(row),
                "limit_display": _money(limit, code, units_per_usd),
                "actual_display": _money(actual, code, units_per_usd),
                "remaining_display": _money(float(row["remaining_usd"]), code, units_per_usd),
                "progress_pct": min(pct, 100.0),
            }
        )

    alert_rows = []
    for row in alerts.to_dict("records"):
        alert_rows.append(
            {
                **named(row),
                "actual_display": _money(float(row["actual_usd"]), code, units_per_usd),
                "limit_display": _money(float(row["limit_usd"]), code, units_per_usd),
                "variance_display": _money(float(row["variance_usd"]), code, units_per_usd),
            }
        )

    summary_rows = []
    for row in summary.to_dict("records"):
        summary_rows.append(
            {
                **named(row),
                "income_display": _money(float(row["income_usd"]), code, units_per_usd),
                "spend_display": _money(float(row["spend_usd"]), code, units_per_usd),
                "savings_display": _money(float(row["savings_usd"]), code, units_per_usd),
                "net_display": _money(float(row["net_usd"]), code, units_per_usd),
                "rent_display": _money(float(row["rent_usd"]), code, units_per_usd),
            }
        )

    scoped_summary = [
        r for r in summary_rows if selected_month == "all" or r["month"] == selected_month
    ]
    scoped_status = [
        r for r in status_rows if selected_month == "all" or r["month"] == selected_month
    ]
    scoped_alerts = [
        r for r in alert_rows if selected_month == "all" or r["month"] == selected_month
    ]

    income_usd = sum(float(r["income_usd"]) for r in scoped_summary)
    spend_usd = sum(float(r["spend_usd"]) for r in scoped_summary)
    savings_usd = sum(float(r["savings_usd"]) for r in scoped_summary)
    remaining_usd = income_usd - spend_usd - savings_usd
    overview = {
        "income": _money(income_usd, code, units_per_usd),
        "spend": _money(spend_usd, code, units_per_usd),
        "savings": _money(savings_usd, code, units_per_usd),
        "remaining": _money(remaining_usd, code, units_per_usd),
        "remaining_usd": remaining_usd,
        "overspent_months": sum(int(r["overspent"]) for r in scoped_summary),
        "month_count": len({r["month"] for r in scoped_summary}),
    }

    health_counts = {"under": 0, "near": 0, "over": 0}
    for row in scoped_status:
        health_counts[row["status"]] = health_counts.get(row["status"], 0) + 1
    total = sum(health_counts.values())
    health = {
        **health_counts,
        "total": total,
        "under_pct": _percent(health_counts["under"], total),
        "near_pct": _percent(health_counts["near"], total),
        "over_pct": _percent(health_counts["over"], total),
    }

    category_rows = []
    for category in CATEGORY_ORDER:
        rows = [r for r in scoped_status if r["category"] == category]
        if not rows:
            continue
        actual_usd = sum(float(r["actual_usd"]) for r in rows)
        limit_usd = sum(float(r["monthly_limit_usd"]) for r in rows)
        utilization = _percent(actual_usd, limit_usd)
        over_count = sum(1 for r in rows if r["status"] == "over")
        near_count = sum(1 for r in rows if r["status"] == "near")
        state = "over" if over_count else "near" if near_count else "under"
        category_rows.append(
            {
                "category": category,
                "goal_type": rows[0]["goal_type"],
                "actual_display": _money(actual_usd, code, units_per_usd),
                "limit_display": _money(limit_usd, code, units_per_usd),
                "remaining_display": _money(limit_usd - actual_usd, code, units_per_usd),
                "utilization_pct": utilization,
                "progress_pct": min(utilization, 100.0),
                "status": state,
                "over_count": over_count,
                "near_count": near_count,
            }
        )

    monthly_compare = []
    max_spend = max(
        (sum(float(r["spend_usd"]) for r in summary_rows if r["month"] == m) for m in months),
        default=0.0,
    )
    max_savings = max(
        (sum(float(r["savings_usd"]) for r in summary_rows if r["month"] == m) for m in months),
        default=0.0,
    )
    for month_value in months:
        rows = [r for r in summary_rows if r["month"] == month_value]
        income_m = sum(float(r["income_usd"]) for r in rows)
        spend_m = sum(float(r["spend_usd"]) for r in rows)
        savings_m = sum(float(r["savings_usd"]) for r in rows)
        monthly_compare.append(
            {
                "month": month_value,
                "income_display": _money(income_m, code, units_per_usd),
                "spend_display": _money(spend_m, code, units_per_usd),
                "savings_display": _money(savings_m, code, units_per_usd),
                "net_display": _money(income_m - spend_m - savings_m, code, units_per_usd),
                "spend_pct": _percent(spend_m, max_spend),
                "savings_pct": _percent(savings_m, max_savings),
                "is_selected": month_value == selected_month,
            }
        )

    prev_month = next_month = None
    if selected_month in months:
        idx = months.index(selected_month)
        prev_month = months[idx - 1] if idx > 0 else None
        next_month = months[idx + 1] if idx < len(months) - 1 else None

    status_rows_sorted = sorted(
        scoped_status,
        key=lambda r: (r["month"], STATUS_ORDER.get(r["status"], 9), r["category"], r["user_name"]),
    )
    alert_rows_sorted = sorted(
        scoped_alerts,
        key=lambda r: (r["month"], SEVERITY_ORDER.get(r["severity"], 9), r["alert_id"]),
    )
    summary_rows_sorted = sorted(scoped_summary, key=lambda r: (r["month"], r["user_name"]))

    return {
        "currency": code,
        "currencies": list(DISPLAY_CURRENCIES),
        "rate": units_per_usd,
        "rate_month": rate_month,
        "rate_method": RATE_METHOD,
        "months": months,
        "selected_month": selected_month,
        "prev_month": prev_month,
        "next_month": next_month,
        "overview": overview,
        "health": health,
        "category_rows": category_rows,
        "monthly_compare": monthly_compare,
        "status_rows": status_rows_sorted,
        "alert_rows": alert_rows_sorted,
        "summary_rows": summary_rows_sorted,
        "counts": {
            "status": len(scoped_status),
            "alerts": len(scoped_alerts),
            "summary": len(scoped_summary),
            "status_total": len(status_rows),
            "alerts_total": len(alert_rows),
            "summary_total": len(summary_rows),
        },
        "last_updated": workspace_last_updated(workspace),
        "empty": {
            "status": len(scoped_status) == 0,
            "alerts": len(scoped_alerts) == 0,
            "summary": len(scoped_summary) == 0,
            "categories": len(category_rows) == 0,
        },
    }


def create_customer_workspace(
    *,
    customer_id: str,
    name: str,
    city: str,
    country: str,
    currency: str,
    income_usd: float,
    display_currency: str,
) -> Workspace:
    """Create and fully prepare an isolated customer workspace."""
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from generate_sample_data import (  # local import
        TRANSACTION_COLUMNS,
        USER_COLUMNS,
        build_transactions,
        build_user_rows,
    )

    if not name.strip():
        raise ValueError("Name is required.")
    if not city.strip() or not country.strip():
        raise ValueError("City and country are required.")
    if income_usd <= 0:
        raise ValueError("Monthly income (USD) must be greater than 0.")
    currency_code = currency.strip().upper()
    if currency_code not in {"USD", "GBP", "CAD", "AUD", "EUR"}:
        raise ValueError("Currency must be one of USD, GBP, CAD, AUD, EUR.")
    display = validate_display_currency(display_currency)

    user = (
        "C001",
        name.strip(),
        f"{name.strip().lower().replace(' ', '.')}@example.com",
        city.strip(),
        country.strip(),
        currency_code,
        float(income_usd),
    )
    config = copy.deepcopy(DEFAULT_CONFIG)
    config["display_currency"] = display

    workspace = create_workspace(
        customer_id,
        users=pd.DataFrame(build_user_rows([user]), columns=USER_COLUMNS),
        transactions=pd.DataFrame(
            build_transactions([user], events={}), columns=TRANSACTION_COLUMNS
        ),
        config=config,
        base=_customers_dir(),
        shared_root=ROOT / "data",
    )

    commands = [
        [sys.executable, "scripts/prepare_analysis_data.py", "--customer", workspace.customer_id],
        [sys.executable, "scripts/eda_report.py", "--customer", workspace.customer_id],
        [sys.executable, "scripts/generate_budgets.py", "--customer", workspace.customer_id],
        [sys.executable, "scripts/evaluate_budgets.py", "--customer", workspace.customer_id],
        [
            sys.executable,
            "scripts/export_customer_spreadsheet.py",
            "--customer",
            workspace.customer_id,
        ],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            shutil.rmtree(workspace.root, ignore_errors=True)
            message = (result.stderr or result.stdout or "pipeline failed").strip()
            raise ValueError(f"Could not prepare workspace: {message}")
    return workspace
