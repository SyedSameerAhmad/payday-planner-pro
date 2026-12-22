"""Export a customer-facing Excel workbook from an isolated workspace.

The workbook is a presentation layer: all internal data stays in USD. Display
columns use the same monthly-average ECB rates as the analysis pipeline and
carry an explicit disclaimer that this is not a live quote or a transaction.

Run with:
    python3 scripts/export_customer_spreadsheet.py [--customer demo] [--currency GBP]
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import load_config  # noqa: E402
from payday.display import (  # noqa: E402
    DISCLAIMER,
    RATE_METHOD,
    add_display_columns,
    format_money,
    validate_display_currency,
)
from payday.workspace import resolve_workspace  # noqa: E402

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14, color="1F3864")
NOTE_FONT = Font(italic=True, color="7F6000")

STATUS_FILL = {
    "over": PatternFill("solid", fgColor="F8CBAD"),
    "near": PatternFill("solid", fgColor="FFE699"),
    "under": PatternFill("solid", fgColor="E2EFDA"),
}
SEVERITY_FILL = {
    "critical": PatternFill("solid", fgColor="F4B183"),
    "high": PatternFill("solid", fgColor="F8CBAD"),
    "warning": PatternFill("solid", fgColor="FFE699"),
}

FIXED_TIMESTAMP = datetime(2026, 1, 1)  # keeps workbook bytes deterministic


def normalize_zip_timestamps(path: Path) -> None:
    """Rewrite an .xlsx zip with fixed entry timestamps for reproducibility."""
    stamp = (
        FIXED_TIMESTAMP.year,
        FIXED_TIMESTAMP.month,
        FIXED_TIMESTAMP.day,
        FIXED_TIMESTAMP.hour,
        FIXED_TIMESTAMP.minute,
        FIXED_TIMESTAMP.second,
    )
    iso = FIXED_TIMESTAMP.strftime("%Y-%m-%dT%H:%M:%SZ")
    with zipfile.ZipFile(path) as source:
        entries = []
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == "docProps/core.xml":
                pattern = r"(<dcterms:modified\b[^>]*>)[^<]*(</dcterms:modified>)"
                data = re.sub(pattern, rf"\g<1>{iso}\g<2>", data.decode("utf-8")).encode("utf-8")
            entries.append((info, data))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for info, data in entries:
            fixed = zipfile.ZipInfo(info.filename, date_time=stamp)
            fixed.compress_type = info.compress_type
            fixed.create_system = info.create_system
            fixed.external_attr = info.external_attr
            fixed.internal_attr = info.internal_attr
            target.writestr(fixed, data)


def write_title(ws, title: str, note: str) -> int:
    """Write a title and disclaimer note; return the next free row index."""
    ws["A1"] = title
    ws["A1"].font = TITLE_FONT
    ws["A2"] = note
    ws["A2"].font = NOTE_FONT
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=8)
    ws.row_dimensions[2].height = 30
    return 4


def write_table(ws, frame: pd.DataFrame, start_row: int, *, number_columns: set[str]) -> None:
    """Write a DataFrame as a styled table starting at ``start_row``."""
    for column_index, name in enumerate(frame.columns, start=1):
        cell = ws.cell(row=start_row, column=column_index, value=name)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row_offset, values in enumerate(frame.itertuples(index=False), start=1):
        for column_index, (name, value) in enumerate(
            zip(frame.columns, values, strict=True), start=1
        ):
            if isinstance(value, (pd.Timestamp,)):
                value = value.strftime("%Y-%m-%d")
            cell = ws.cell(row=start_row + row_offset, column=column_index, value=value)
            if name in number_columns and isinstance(value, (int, float)):
                cell.number_format = "#,##0.00"
            if name == "status" and value in STATUS_FILL:
                cell.fill = STATUS_FILL[value]
            if name == "severity" and value in SEVERITY_FILL:
                cell.fill = SEVERITY_FILL[value]

    for column_index, name in enumerate(frame.columns, start=1):
        width = max(
            len(str(name)),
            min(60, int(frame[name].astype(str).str.len().max()) if len(frame) else 0),
        )
        ws.column_dimensions[get_column_letter(column_index)].width = min(62, max(11, width + 2))
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)


def with_display(
    frame: pd.DataFrame, columns: list[str], currency: str, rates: pd.DataFrame
) -> tuple[pd.DataFrame, list[str]]:
    """Add display columns, except for USD where they would duplicate the USD ones."""
    if currency == "USD":
        return frame.copy(), []
    result, _ = add_display_columns(frame, columns, currency, rates)
    return result, [f"{column}_{currency}" for column in columns]


def build_budget_sheet(
    ws, status: pd.DataFrame, currency: str, rates: pd.DataFrame, meta: dict
) -> None:
    amount_columns = ["monthly_limit_usd", "actual_usd", "remaining_usd"]
    display, extra = with_display(status, amount_columns, currency, rates)
    labels = {
        "monthly_limit_usd": "Limit USD",
        "actual_usd": "Spent USD",
        "remaining_usd": "Remaining USD",
    }
    for source, label in zip(amount_columns, ["Limit", "Spent", "Remaining"], strict=True):
        labels[f"{source}_{currency}"] = f"{label} {currency}"
    table = display.rename(
        columns={
            "user_id": "User",
            "month": "Month",
            "category": "Category",
            "goal_type": "Goal",
            "utilization_pct": "Used %",
            "status": "Status",
            **labels,
        }
    )[
        [
            "User",
            "Month",
            "Category",
            "Goal",
            "Limit USD",
            "Spent USD",
            "Remaining USD",
            "Used %",
            "Status",
            *[labels[name] for name in extra],
        ]
    ]
    note = (
        f"Display {currency} @ {meta['units_per_usd']:.6f} {currency} per USD "
        f"({meta['month']} ECB monthly average). {DISCLAIMER}"
    )
    row = write_title(ws, "Budget vs actual", note)
    write_table(
        ws,
        table,
        row,
        number_columns={"Limit USD", "Spent USD", "Remaining USD", "Used %"}
        | {labels[name] for name in extra},
    )


def build_alerts_sheet(
    ws, alerts: pd.DataFrame, currency: str, rates: pd.DataFrame, meta: dict
) -> None:
    amount_columns = ["actual_usd", "limit_usd"]
    display, extra = with_display(alerts, amount_columns, currency, rates)
    labels = {"actual_usd": "Actual USD", "limit_usd": "Limit USD"}
    labels.update(
        {
            f"{source}_{currency}": f"{label} {currency}"
            for source, label in zip(amount_columns, ["Actual", "Limit"], strict=True)
        }
    )
    table = display.rename(
        columns={
            "alert_id": "ID",
            "user_id": "User",
            "month": "Month",
            "alert_type": "Type",
            "category": "Category",
            "severity": "Severity",
            "variance_usd": "Variance USD",
            "message": "What happened",
            "recommendation": "What to do next",
            **labels,
        }
    )[
        [
            "ID",
            "User",
            "Month",
            "Type",
            "Category",
            "Severity",
            "Actual USD",
            "Limit USD",
            "Variance USD",
            *[labels[name] for name in extra],
            "What happened",
            "What to do next",
        ]
    ]
    row = write_title(ws, "Alerts and recommendations", DISCLAIMER)
    write_table(
        ws,
        table,
        row,
        number_columns={"Actual USD", "Limit USD", "Variance USD"}
        | {labels[name] for name in extra},
    )


def build_summary_sheet(ws, summary: pd.DataFrame, currency: str, rates: pd.DataFrame) -> None:
    columns = ["income_usd", "spend_usd", "savings_usd", "outflow_usd", "net_usd", "rent_usd"]
    display, extra = with_display(summary, columns, currency, rates)
    rename = {name: name.replace("_usd", " USD").title() for name in columns}
    rename.update(
        {f"{name}_{currency}": f"{name.replace('_usd', '').title()} {currency}" for name in columns}
    )
    table = display.rename(columns=rename)[
        ["user_id", "month", "country", "city"]
        + [rename[name] for name in columns]
        + [rename[name] for name in extra]
    ]
    row = write_title(ws, "Monthly summary", DISCLAIMER)
    write_table(ws, table, row, number_columns={rename[name] for name in columns + extra})


def build_about_sheet(ws, customer_id: str, currency: str, meta: dict, counts: dict) -> None:
    ws["A1"] = "About this spreadsheet"
    ws["A1"].font = TITLE_FONT
    rows = [
        ("Customer workspace", customer_id),
        ("Display currency", currency),
        ("Internal currency", "USD (all calculations, limits and alerts)"),
        ("Display rate", f"{meta['units_per_usd']:.6f} {currency} per 1 USD"),
        ("Rate month", meta["month"]),
        ("Rate method", RATE_METHOD),
        ("Source", "ECB reference rates via frankfurter.dev (saved in data/reference/)"),
        (
            "Regenerate",
            "python3 scripts/export_customer_spreadsheet.py "
            f"--customer {customer_id} --currency {currency}",
        ),
        ("", ""),
        ("IMPORTANT", DISCLAIMER),
        ("", ""),
        ("Budget rows", counts["status"]),
        ("Alert rows", counts["alerts"]),
        ("Monthly rows", counts["summary"]),
        ("", ""),
        (
            "How to use",
            "Filter Status = over to see breaches; Remaining shows how much is "
            "left (negative means overspent).",
        ),
        (
            "Savings",
            "Savings is a minimum goal, not a spending cap. A positive "
            "Remaining means still needed.",
        ),
        (
            "Rent",
            "35% of income is a recommended budget; rent above 35% is an "
            "affordability alert, not a violation.",
        ),
    ]
    for index, (label, value) in enumerate(rows, start=3):
        ws.cell(row=index, column=1, value=label).font = Font(bold=True)
        cell = ws.cell(row=index, column=2, value=value)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if label == "IMPORTANT":
            cell.font = NOTE_FONT
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    parser.add_argument("--currency", help="override display currency from the saved config")
    parser.add_argument("--output", type=Path, help="output .xlsx path")
    args = parser.parse_args()

    workspace = resolve_workspace(args.customer).require()
    config = load_config(workspace.budget_config)
    currency = validate_display_currency(args.currency or config["display_currency"])
    rates = pd.read_csv(workspace.fx_rates)
    status = pd.read_csv(workspace.budget_status, dtype={"month": str})
    alerts = pd.read_csv(workspace.alerts, dtype={"month": str})
    summary = pd.read_csv(workspace.monthly_summary, dtype={"month": str})

    from payday.display import display_rate

    _, month = display_rate(rates, currency)
    meta = {"units_per_usd": display_rate(rates, currency)[0], "month": month}

    workbook = Workbook()
    workbook.properties.created = FIXED_TIMESTAMP
    workbook.properties.modified = FIXED_TIMESTAMP
    workbook.properties.title = f"Payday Planner Pro - {workspace.customer_id}"
    workbook.properties.subject = f"Budget view displayed in {currency} (internal currency USD)"

    build_budget_sheet(workbook.active, status, currency, rates, meta)
    workbook.active.title = "Budget"
    build_alerts_sheet(workbook.create_sheet("Alerts"), alerts, currency, rates, meta)
    build_summary_sheet(workbook.create_sheet("Monthly Summary"), summary, currency, rates)
    build_about_sheet(
        workbook.create_sheet("About"),
        workspace.customer_id,
        currency,
        meta,
        {"status": len(status), "alerts": len(alerts), "summary": len(summary)},
    )

    output = args.output or workspace.root / f"budget_view_{currency}.xlsx"
    output.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output)
    normalize_zip_timestamps(output)

    print(f"workspace : {workspace.root}")
    print(f"display   : {currency} (internal: USD)")
    print(
        f"rate      : {meta['units_per_usd']:.6f} {currency}/USD, "
        f"{meta['month']} ECB monthly average"
    )
    print(f"disclaimer: {DISCLAIMER}")
    print(f"wrote     : {output}")
    preview = format_money(1000 * meta["units_per_usd"], currency)
    print(f"preview   : {preview} = $1,000.00 USD (display only)")


if __name__ == "__main__":
    main()
