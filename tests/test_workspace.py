"""Isolation tests: each customer owns an independent workspace."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from payday.budget import load_config
from payday.workspace import (
    CUSTOMER_FILES,
    WORKSPACE_FILES,
    create_workspace,
    list_customers,
    resolve_workspace,
)

ROOT = Path(__file__).resolve().parents[1]


def test_default_workspace_is_demo() -> None:
    workspace = resolve_workspace()
    assert workspace.customer_id == "demo"
    assert workspace.root.name == "demo"
    workspace.require()


def test_customer_id_is_normalized_and_validated() -> None:
    assert resolve_workspace("Alice").customer_id == "alice"
    for bad in ("", ".", "..", "../etc", "a/b", "bad name"):
        with pytest.raises(ValueError):
            resolve_workspace(bad)


def test_all_customers_have_complete_workspaces() -> None:
    customers = list_customers()
    assert {"demo", "alice", "bob"} <= set(customers)
    for customer_id in customers:
        resolve_workspace(customer_id).require()


def test_all_three_workspaces_are_present() -> None:
    """Locally created sample customers prove more than one tenant works."""
    for customer_id in ("demo", "alice", "bob"):
        workspace = resolve_workspace(customer_id)
        for name in WORKSPACE_FILES:
            assert (workspace.root / name).is_file(), f"{customer_id} missing {name}"


def test_customer_files_do_not_leak_between_workspaces() -> None:
    users = {
        customer_id: pd.read_csv(resolve_workspace(customer_id).users)
        for customer_id in ("demo", "alice", "bob")
    }
    assert len(users["demo"]) == 12
    assert len(users["alice"]) == 1
    assert len(users["bob"]) == 1
    assert set(users["demo"]["user_id"]).isdisjoint(users["alice"]["user_id"])
    assert set(users["demo"]["user_id"]).isdisjoint(users["bob"]["user_id"])
    # Local ids may repeat across tenants; the people and files must not.
    assert users["alice"]["name"].iloc[0] != users["bob"]["name"].iloc[0]
    assert resolve_workspace("alice").root != resolve_workspace("bob").root

    demo_transactions = pd.read_csv(resolve_workspace("demo").transactions)
    alice_transactions = pd.read_csv(resolve_workspace("alice").transactions)
    assert len(demo_transactions) == 507
    assert len(alice_transactions) == 41
    # Ids are local to a workspace; the records themselves belong to different users.
    assert set(demo_transactions["user_id"]).isdisjoint(alice_transactions["user_id"])
    assert resolve_workspace("demo").transactions != resolve_workspace("alice").transactions


def test_each_customer_has_its_own_configuration() -> None:
    configs = {
        customer_id: load_config(resolve_workspace(customer_id).budget_config)
        for customer_id in ("demo", "alice", "bob")
    }
    assert configs["demo"]["display_currency"] == "USD"
    assert configs["alice"]["display_currency"] == "GBP"
    assert configs["bob"]["display_currency"] == "CAD"
    assert configs["demo"]["overrides"] == {}


def test_changing_one_config_does_not_change_another() -> None:
    alice_path = resolve_workspace("alice").budget_config
    bob_path = resolve_workspace("bob").budget_config
    alice = load_config(alice_path)
    bob_before = load_config(bob_path)
    alice["shares"]["Food"] = 0.42
    assert load_config(bob_path)["shares"]["Food"] == bob_before["shares"]["Food"]
    assert load_config(alice_path)["shares"]["Food"] != 0.42  # change was in-memory only


def test_create_workspace_is_refused_when_it_exists(tmp_path: Path) -> None:
    with pytest.raises(FileExistsError):
        create_workspace(
            "alice",
            users=pd.DataFrame(),
            transactions=pd.DataFrame(),
            config={},
            base=ROOT / "data" / "customers",
        )


def test_create_workspace_writes_isolated_files(tmp_path: Path) -> None:
    workspace = create_workspace(
        "newcustomer",
        users=pd.DataFrame({"user_id": ["N001"]}),
        transactions=pd.DataFrame({"transaction_id": ["TXN00001"]}),
        config={"version": 1, "display_currency": "EUR"},
        base=tmp_path,
        shared_root=ROOT / "data",
    )
    # A new workspace has base records; derived CSVs are built by the pipeline.
    for name in ("users.csv", "transactions.csv", "budget_config.json"):
        assert (workspace.root / name).is_file()
    assert (workspace.root / "fx_rates.csv").is_file()
    assert (workspace.root / "categories.csv").is_file()
    saved = json.loads(workspace.budget_config.read_text(encoding="utf-8"))
    assert saved["display_currency"] == "EUR"
    assert len(CUSTOMER_FILES) == 8
