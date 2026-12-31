"""HTTP routes for the Payday Planner Pro web app."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote_plus

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from payday.budget import load_config
from payday.display import DISCLAIMER, DISPLAY_CURRENCIES, validate_display_currency
from payday.spreadsheet import export_workbook

from .services import (
    create_customer_workspace,
    list_customer_cards,
    load_dashboard,
    workspace_or_none,
)

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))
# Exact short disclaimer required by the Week 5 specification, shown alongside
# the full Week 4 disclaimer (which also states the ECB rate basis).
templates.env.globals["short_disclaimer"] = (
    "Display only; not a live exchange quote, bank transaction, or promise to "
    "convert or transfer. All internal calculations remain USD."
)

STATUS_CHOICES = ("all", "over", "near", "under")
SEVERITY_CHOICES = ("all", "critical", "high", "warning")

router = APIRouter()


def _workspace_or_404(customer_id: str):
    workspace = workspace_or_none(customer_id)
    if workspace is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Customer workspace '{customer_id}' was not found. "
                "Choose an existing workspace from the home page."
            ),
        )
    return workspace


def _currency_or_400(workspace, currency: str | None) -> str:
    config = load_config(workspace.budget_config)
    raw = currency or config.get("display_currency", "USD")
    try:
        return validate_display_currency(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{exc}. Supported display currencies: {', '.join(DISPLAY_CURRENCIES)}. "
                "All internal calculations remain in USD."
            ),
        ) from exc


@router.get("/")
def home(request: Request, error: str | None = None):
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "customers": list_customer_cards(),
            "currencies": DISPLAY_CURRENCIES,
            "disclaimer": DISCLAIMER,
            "error": error,
        },
    )


@router.post("/workspaces/create")
def create_workspace_route(
    customer_id: str = Form(...),
    name: str = Form(...),
    city: str = Form(...),
    country: str = Form(...),
    currency: str = Form("USD"),
    income_usd: float = Form(...),
    display_currency: str = Form("USD"),
):
    try:
        workspace = create_customer_workspace(
            customer_id=customer_id,
            name=name,
            city=city,
            country=country,
            currency=currency,
            income_usd=income_usd,
            display_currency=display_currency,
        )
    except (ValueError, FileExistsError) as exc:
        return RedirectResponse(url=f"/?error={quote_plus(str(exc))}", status_code=303)
    return RedirectResponse(
        url=f"/customer/{workspace.customer_id}?created=1",
        status_code=303,
    )


@router.get("/customer/{customer_id}")
def customer_view(
    request: Request,
    customer_id: str,
    currency: str | None = None,
    status: str = Query("all"),
    severity: str = Query("all"),
    month: str = Query("all"),
    created: str | None = None,
):
    workspace = _workspace_or_404(customer_id)
    code = _currency_or_400(workspace, currency)
    if status not in STATUS_CHOICES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status filter '{status}'. Use: {', '.join(STATUS_CHOICES)}.",
        )
    if severity not in SEVERITY_CHOICES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid severity filter '{severity}'. Use: {', '.join(SEVERITY_CHOICES)}.",
        )
    all_data = load_dashboard(workspace, code, month="all")
    if month != "all" and month not in all_data["months"]:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid month '{month}'. "
                f"Available months: {', '.join(all_data['months'])} or 'all'."
            ),
        )
    data = all_data if month == "all" else load_dashboard(workspace, code, month=month)

    # Apply detail filters
    status_rows = [r for r in data["status_rows"] if status == "all" or r["status"] == status]
    alert_rows = [r for r in data["alert_rows"] if severity == "all" or r["severity"] == severity]

    return templates.TemplateResponse(
        request,
        "customer.html",
        {
            **data,
            "workspace": workspace,
            "customer_id": workspace.customer_id,
            "status_filter": status,
            "severity_filter": severity,
            "month_filter": data["selected_month"],
            "status_choices": STATUS_CHOICES,
            "severity_choices": SEVERITY_CHOICES,
            "status_rows": status_rows,
            "alert_rows": alert_rows,
            "disclaimer": DISCLAIMER,
            "created": created,
        },
    )


@router.get("/customer/{customer_id}/download")
def download_workbook(
    customer_id: str,
    background_tasks: BackgroundTasks,
    currency: str | None = None,
):
    workspace = _workspace_or_404(customer_id)
    code = _currency_or_400(workspace, currency)
    temp_dir = Path(tempfile.mkdtemp(prefix="payday-web-"))
    background_tasks.add_task(shutil.rmtree, temp_dir, ignore_errors=True)
    output = temp_dir / f"budget_view_{code}.xlsx"
    export_workbook(workspace, code, output)
    return FileResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"budget_view_{workspace.customer_id}_{code}.xlsx",
    )
