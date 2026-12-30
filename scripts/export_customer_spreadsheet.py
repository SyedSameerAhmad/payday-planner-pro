"""Export a customer-facing Excel workbook from an isolated workspace.

The workbook is a presentation layer: all internal data stays in USD. Display
columns use the same monthly-average ECB rates as the analysis pipeline and
carry an explicit disclaimer that this is not a live quote or a transaction.

Run with:
    python3 scripts/export_customer_spreadsheet.py [--customer demo] [--currency GBP]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.budget import load_config  # noqa: E402
from payday.display import DISCLAIMER, validate_display_currency  # noqa: E402
from payday.spreadsheet import export_workbook  # noqa: E402
from payday.workspace import resolve_workspace  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    parser.add_argument("--currency", help="override display currency from the saved config")
    parser.add_argument("--output", type=Path, help="output .xlsx path")
    args = parser.parse_args()

    workspace = resolve_workspace(args.customer).require()
    config = load_config(workspace.budget_config)
    currency = validate_display_currency(args.currency or config["display_currency"])
    output = args.output or workspace.root / f"budget_view_{currency}.xlsx"
    meta = export_workbook(workspace, currency, output)

    print(f"workspace : {workspace.root}")
    print(f"display   : {currency} (internal: USD)")
    print(
        f"rate      : {meta['units_per_usd']:.6f} {currency}/USD, "
        f"{meta['month']} ECB monthly average"
    )
    print(f"disclaimer: {DISCLAIMER}")
    print(f"wrote     : {output}")
    print(f"preview   : {meta['preview']} = $1,000.00 USD (display only)")


if __name__ == "__main__":
    main()
