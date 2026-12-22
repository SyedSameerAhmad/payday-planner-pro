"""Per-customer data workspaces.

Each customer owns an isolated directory under ``data/customers/<id>/`` with
their own budget configuration and financial CSVs. The ECB reference JSON in
``data/reference/`` is shared, read-only audit data; each workspace carries its
own copy of the small ``fx_rates.csv`` and ``categories.csv`` tables so a
customer folder is self-contained and can be delivered on its own.

The ``demo`` workspace holds the original 12 fictional demo users. All scripts
default to it, so the development CLI keeps working unchanged.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
CUSTOMERS_DIR = DATA / "customers"
DEMO_CUSTOMER = "demo"

# Reference tables copied into every workspace from the canonical data/ root.
SHARED_FILES = ("fx_rates.csv", "categories.csv")

# Files that belong to one customer and must never be shared between them.
CUSTOMER_FILES = (
    "users.csv",
    "transactions.csv",
    "transactions_usd.csv",
    "monthly_summary.csv",
    "budget_config.json",
    "budgets.csv",
    "budget_status.csv",
    "alerts.csv",
)
WORKSPACE_FILES = SHARED_FILES + CUSTOMER_FILES


@dataclass(frozen=True)
class Workspace:
    """A single customer's isolated data directory."""

    customer_id: str
    root: Path

    def path(self, filename: str) -> Path:
        if filename not in WORKSPACE_FILES:
            raise ValueError(f"unknown workspace file: {filename}")
        return self.root / filename

    def exists(self) -> bool:
        return self.root.is_dir()

    def require(self) -> Workspace:
        """Raise if the workspace is missing any required file."""
        missing = [name for name in WORKSPACE_FILES if not (self.root / name).is_file()]
        if missing:
            raise FileNotFoundError(
                f"workspace '{self.customer_id}' is missing: {', '.join(missing)}"
            )
        return self

    @property
    def users(self) -> Path:
        return self.path("users.csv")

    @property
    def transactions(self) -> Path:
        return self.path("transactions.csv")

    @property
    def transactions_usd(self) -> Path:
        return self.path("transactions_usd.csv")

    @property
    def monthly_summary(self) -> Path:
        return self.path("monthly_summary.csv")

    @property
    def budget_config(self) -> Path:
        return self.path("budget_config.json")

    @property
    def budgets(self) -> Path:
        return self.path("budgets.csv")

    @property
    def budget_status(self) -> Path:
        return self.path("budget_status.csv")

    @property
    def alerts(self) -> Path:
        return self.path("alerts.csv")

    @property
    def fx_rates(self) -> Path:
        return self.path("fx_rates.csv")

    @property
    def categories(self) -> Path:
        return self.path("categories.csv")


def _validate_customer_id(customer_id: str) -> str:
    """Prevent path traversal and ambiguous customer names."""
    if not isinstance(customer_id, str) or not customer_id.strip():
        raise ValueError("customer_id must be a non-empty string")
    customer_id = customer_id.strip().lower()
    if customer_id in {".", ".."} or "/" in customer_id or "\\" in customer_id:
        raise ValueError(f"invalid customer_id: {customer_id!r}")
    if not all(char.isalnum() or char in "-_" for char in customer_id):
        raise ValueError("customer_id may only contain letters, digits, '-' and '_'")
    return customer_id


def resolve_workspace(customer_id: str | None = None, base: Path = CUSTOMERS_DIR) -> Workspace:
    """Resolve a customer id to its workspace; ``None`` means ``demo``."""
    if customer_id is None:
        customer_id = DEMO_CUSTOMER
    customer_id = _validate_customer_id(customer_id)
    return Workspace(customer_id, base / customer_id)


def list_customers(base: Path = CUSTOMERS_DIR) -> list[str]:
    """Return customer ids that have a complete workspace, demo first."""
    if not base.is_dir():
        return []
    found = [
        path.name for path in base.iterdir() if path.is_dir() and not path.name.startswith(".")
    ]
    complete = []
    for customer_id in found:
        try:
            resolve_workspace(customer_id, base).require()
        except (ValueError, FileNotFoundError):
            continue
        complete.append(customer_id)
    return sorted(complete, key=lambda cid: (cid != DEMO_CUSTOMER, cid))


def create_workspace(
    customer_id: str,
    users: pd.DataFrame,
    transactions: pd.DataFrame,
    config: dict,
    *,
    base: Path = CUSTOMERS_DIR,
    shared_root: Path = DATA,
) -> Workspace:
    """Create a new, isolated workspace. Refuses to overwrite an existing one."""
    workspace = resolve_workspace(customer_id, base)
    if workspace.exists():
        raise FileExistsError(f"workspace already exists: {workspace.root}")
    workspace.root.mkdir(parents=True)

    for name in SHARED_FILES:
        shutil.copy2(shared_root / name, workspace.root / name)
    users.to_csv(workspace.users, index=False)
    transactions.to_csv(workspace.transactions, index=False)
    workspace.budget_config.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return workspace
