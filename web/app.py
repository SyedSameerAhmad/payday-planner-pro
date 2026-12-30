"""FastAPI web app: read-only, isolated customer budget dashboards.

All internal calculations stay in USD. Display currency is a presentation
layer using monthly-average ECB rates, with the same disclaimer as the Excel
workbook. Both the browser download and ``scripts/export_customer_spreadsheet.py``
call ``payday.spreadsheet.export_workbook`` so outputs are identical.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pandas as pd
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from payday.budget import load_config
from payday.display import (
    DISCLAIMER,
    DISPLAY_CURRENCIES,
    RATE_METHOD,
    display_rate,
    format_money,
    to_display,
    validate_display_currency,
)
from payday.spreadsheet import export_workbook
from payday.workspace import Workspace, list_customers, resolve_workspace

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))

STATUS_CHOICES = ("all", "over", "near", "under")
SEVERITY_CHOICES = ("all", "critical", "high", "warning")


def get_workspace(customer_id: str) -> Workspace:
    """Resolve and verify a complete customer workspace, or raise 404."""
    try:
        workspace = resolve_workspace(customer_id)
        workspace.require()
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=f"customer '{customer_id}' not found") from exc
    return workspace


def resolve_currency(workspace: Workspace, currency: str | None) -> str:
    """Use the query currency or the workspace's saved display currency."""
    config = load_config(workspace.budget_config)
    try:
        return validate_display_currency(currency or config["display_currency"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def load_dashboard(workspace: Workspace, currency: str) -> dict:
    """Load USD tables from one workspace and add display-only formatting."""
    rates = pd.read_csv(workspace.fx_rates)
    units_per_usd, month = display_rate(rates, currency)
    status = pd.read_csv(workspace.budget_status, dtype={"month": str})
    alerts = pd.read_csv(workspace.alerts, dtype={"month": str})
    summary = pd.read_csv(workspace.monthly_summary, dtype={"month": str})
    users = pd.read_csv(workspace.users)
    user_names = dict(zip(users["user_id"], users["name"], strict=True))

    def money(amount_usd: float) -> str:
        return format_money(to_display(amount_usd, units_per_usd), currency)

    def named(row: dict) -> dict:
        return {**row, "user_name": user_names.get(row["user_id"], row["user_id"])}

    status_rows = [
        {
            **named(row),
            "limit_display": money(row["monthly_limit_usd"]),
            "actual_display": money(row["actual_usd"]),
            "remaining_display": money(row["remaining_usd"]),
        }
        for row in status.to_dict("records")
    ]
    alert_rows = [
        {
            **named(row),
            "actual_display": money(row["actual_usd"]),
            "limit_display": money(row["limit_usd"]),
            "variance_display": money(row["variance_usd"]),
        }
        for row in alerts.to_dict("records")
    ]
    summary_rows = [
        {
            **named(row),
            "income_display": money(row["income_usd"]),
            "spend_display": money(row["spend_usd"]),
            "savings_display": money(row["savings_usd"]),
            "net_display": money(row["net_usd"]),
            "rent_display": money(row["rent_usd"]),
        }
        for row in summary.to_dict("records")
    ]

    cards = {
        "income": money(summary["income_usd"].sum()),
        "spend": money(summary["spend_usd"].sum()),
        "savings": money(summary["savings_usd"].sum()),
        "net": money(summary["net_usd"].sum()),
        "overspent": int(summary["overspent"].sum()),
        "months": len(summary),
    }
    return {
        "status_rows": status_rows,
        "alert_rows": alert_rows,
        "summary_rows": summary_rows,
        "cards": cards,
        "rate": units_per_usd,
        "rate_month": month,
        "rate_method": RATE_METHOD,
        "months": sorted(summary["month"].unique().tolist()),
        "categories": sorted(status["category"].unique().tolist()),
        "counts": {"status": len(status), "alerts": len(alerts), "summary": len(summary)},
    }


def create_app() -> FastAPI:
    app = FastAPI(title="Payday Planner Pro", version="0.5.0")
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")

    @app.get("/")
    def home(request: Request):
        customers = []
        for customer_id in list_customers():
            workspace = resolve_workspace(customer_id)
            config = load_config(workspace.budget_config)
            customers.append(
                {
                    "id": customer_id,
                    "display_currency": config.get("display_currency", "USD"),
                    "is_demo": customer_id == "demo",
                }
            )
        return templates.TemplateResponse(
            request,
            "home.html",
            {
                "customers": customers,
                "currencies": DISPLAY_CURRENCIES,
                "disclaimer": DISCLAIMER,
            },
        )

    @app.get("/customer/{customer_id}")
    def customer_view(
        request: Request,
        customer_id: str,
        currency: str | None = None,
        status: str = Query("all"),
        severity: str = Query("all"),
        month: str = Query("all"),
    ):
        workspace = get_workspace(customer_id)
        code = resolve_currency(workspace, currency)
        if status not in STATUS_CHOICES or severity not in SEVERITY_CHOICES:
            raise HTTPException(status_code=400, detail="invalid filter")
        data = load_dashboard(workspace, code)

        status_rows = [
            row
            for row in data["status_rows"]
            if (status == "all" or row["status"] == status)
            and (month == "all" or row["month"] == month)
        ]
        alert_rows = [
            row
            for row in data["alert_rows"]
            if (severity == "all" or row["severity"] == severity)
            and (month == "all" or row["month"] == month)
        ]
        summary_rows = [
            row for row in data["summary_rows"] if month == "all" or row["month"] == month
        ]

        return templates.TemplateResponse(
            request,
            "customer.html",
            {
                **data,
                "workspace": workspace,
                "customer_id": workspace.customer_id,
                "currency": code,
                "disclaimer": DISCLAIMER,
                "currencies": DISPLAY_CURRENCIES,
                "status_filter": status,
                "severity_filter": severity,
                "month_filter": month,
                "status_choices": STATUS_CHOICES,
                "severity_choices": SEVERITY_CHOICES,
                "status_rows": status_rows,
                "alert_rows": alert_rows,
                "summary_rows": summary_rows,
            },
        )

    @app.get("/customer/{customer_id}/download")
    def download_workbook(
        customer_id: str,
        background_tasks: BackgroundTasks,
        currency: str | None = None,
    ):
        workspace = get_workspace(customer_id)
        code = resolve_currency(workspace, currency)
        temp_dir = Path(tempfile.mkdtemp(prefix="payday-web-"))
        background_tasks.add_task(shutil.rmtree, temp_dir, ignore_errors=True)
        output = temp_dir / f"budget_view_{code}.xlsx"
        export_workbook(workspace, code, output)
        return FileResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=f"budget_view_{workspace.customer_id}_{code}.xlsx",
        )

    return app


app = create_app()
