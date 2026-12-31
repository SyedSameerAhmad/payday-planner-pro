"""Tests for the customer-facing web app (Week 5)."""

from __future__ import annotations

import io
import shutil
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import web.services as services
from payday.display import DISCLAIMER, display_rate, format_money, to_display
from payday.fx import load_rates
from payday.workspace import ROOT, resolve_workspace
from web.app import create_app

DEMO = resolve_workspace("demo")
CANONICAL_DISCLAIMER = (
    "Display-only conversion using monthly-average ECB reference rates. "
    "This is not a live exchange quote, a bank transaction, or a promise to "
    "convert or transfer money. All internal calculations remain in USD."
)
NON_CANONICAL_PHRASE = "Display only; not a live exchange quote"
CATEGORIES = [
    "Rent",
    "Food",
    "Transport",
    "Shopping",
    "Utilities",
    "Entertainment",
    "Savings",
]


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_home_lists_available_workspaces(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    for customer_id in ("demo", "alice", "bob"):
        assert f"/customer/{customer_id}" in response.text
    assert "Create a customer workspace" in response.text
    assert "Last updated" in response.text
    assert CANONICAL_DISCLAIMER in response.text
    assert NON_CANONICAL_PHRASE not in response.text
    assert DISCLAIMER in response.text
    assert "/static/style.css" in response.text


def test_default_currency_comes_from_workspace_config(client: TestClient) -> None:
    alice = client.get("/customer/alice")
    assert alice.status_code == 200
    assert "GBP" in alice.text and "£" in alice.text
    bob = client.get("/customer/bob")
    assert bob.status_code == 200
    assert "CAD" in bob.text and "CA$" in bob.text
    demo = client.get("/customer/demo")
    assert demo.status_code == 200
    assert "USD" in demo.text and "$" in demo.text


def test_customer_page_shows_only_that_customers_data(client: TestClient) -> None:
    demo = client.get("/customer/demo?currency=GBP&month=all")
    assert demo.status_code == 200
    assert "Limit (GBP)" in demo.text
    assert "Actual (GBP)" in demo.text
    assert "Remaining (GBP)" in demo.text
    assert CANONICAL_DISCLAIMER == DISCLAIMER
    assert CANONICAL_DISCLAIMER in demo.text
    assert NON_CANONICAL_PHRASE not in demo.text
    assert "Alice Smith" not in demo.text
    assert "Carol Brown" not in demo.text
    assert "C001" not in demo.text  # alice/bob user id, never in demo

    alice = client.get("/customer/alice?currency=GBP")
    assert alice.status_code == 200
    assert "Alice Smith" in alice.text
    assert "U012" not in alice.text  # a demo-only user id
    assert "Chloe Harris" not in alice.text

    bob = client.get("/customer/bob?currency=CAD")
    assert bob.status_code == 200
    assert "Bob Lee" in bob.text
    assert "Alice Smith" not in bob.text


def test_dashboard_sections_and_accessibility(client: TestClient) -> None:
    response = client.get("/customer/demo?currency=EUR&month=all")
    assert response.status_code == 200
    text = response.text
    for label in (
        "Financial overview",
        "Monthly income",
        "Total expenses",
        "Savings",
        "Remaining budget",
        "Budget health",
        "Under budget",
        "Near limit",
        "Over budget",
        "Category breakdown",
        "Alerts",
        "Monthly summary",
        "Budget details",
        "Alert details",
        "Last updated:",
        "ECB monthly average",
    ):
        assert label in text
    for category in CATEGORIES:
        assert f'class="category-name">{category}' in text
    assert 'role="meter"' in text
    assert 'aria-label="Display currency"' in text
    assert 'aria-label="Month navigation"' in text
    assert 'class="sr-only"' in text
    assert 'role="note"' in text
    assert CANONICAL_DISCLAIMER in text
    assert text.count(CANONICAL_DISCLAIMER) == 2  # banner + footer, identical wording


def test_display_amounts_match_ecb_rate(client: TestClient) -> None:
    rates = load_rates(DEMO.fx_rates)
    rate, month = display_rate(rates, "EUR")
    response = client.get("/customer/demo?currency=EUR&month=all&status=over")
    assert response.status_code == 200
    assert f"{rate:.6f} EUR per 1 USD" in response.text
    assert month in response.text

    status = pd.read_csv(DEMO.budget_status, dtype={"month": str})
    breach = status[status["status"] == "over"].iloc[0]
    expected = format_money(to_display(breach["monthly_limit_usd"], rate), "EUR")
    assert expected in response.text
    assert f"${breach['monthly_limit_usd']:,.2f} USD" in response.text


def test_month_navigation_and_historical_comparison(client: TestClient) -> None:
    months = sorted(pd.read_csv(DEMO.monthly_summary, dtype={"month": str})["month"].unique())
    default = client.get("/customer/demo?currency=USD")
    assert default.status_code == 200
    assert 'value="all" selected' in default.text
    assert "All months combined" in default.text
    assert "Monthly summary" in default.text
    for month in months:
        assert month in default.text  # historical comparison table

    first = client.get(f"/customer/demo?currency=USD&month={months[0]}")
    assert first.status_code == 200
    assert f'value="{months[0]}" selected' in first.text
    assert f"month={months[1]}&amp;" in first.text  # next month link
    assert 'aria-label="Previous month' not in first.text
    assert 'aria-label="Next month' in first.text

    last = client.get(f"/customer/demo?currency=USD&month={months[-1]}")
    assert 'aria-label="Previous month' in last.text
    assert 'aria-label="Next month' not in last.text


def test_filters_and_empty_state_messages(client: TestClient) -> None:
    response = client.get("/customer/demo?currency=USD&status=over&severity=critical&month=2026-10")
    assert response.status_code == 200
    assert "ALERT0017" in response.text
    assert "ALERT0046" not in response.text  # different month

    empty = client.get("/customer/bob?currency=CAD&severity=critical")
    assert empty.status_code == 200
    assert "No alerts match this filter" in empty.text


def test_invalid_customer_currency_and_filters(client: TestClient) -> None:
    missing = client.get("/customer/does-not-exist")
    assert missing.status_code == 404
    assert "was not found" in missing.text
    assert "Back to workspaces" in missing.text
    assert CANONICAL_DISCLAIMER in missing.text

    traversal = client.get("/customer/../etc")
    assert traversal.status_code == 404

    bad_currency = client.get("/customer/demo?currency=JPY")
    assert bad_currency.status_code == 400
    assert "Supported display currencies" in bad_currency.text
    assert CANONICAL_DISCLAIMER in bad_currency.text

    assert client.get("/customer/demo?status=bogus").status_code == 400
    assert client.get("/customer/demo?severity=bogus").status_code == 400
    assert client.get("/customer/demo?month=1999-01").status_code == 400


@pytest.mark.parametrize("currency", ["USD", "GBP", "EUR", "CAD", "AUD"])
def test_download_matches_committed_workbook(client: TestClient, currency: str) -> None:
    response = client.get(f"/customer/demo/download?currency={currency}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert f"budget_view_demo_{currency}.xlsx" in response.headers["content-disposition"]
    committed = (DEMO.root / f"budget_view_{currency}.xlsx").read_bytes()
    assert response.content == committed

    workbook = load_workbook(io.BytesIO(response.content), read_only=True)
    assert workbook.sheetnames == ["Budget", "Alerts", "Monthly Summary", "About"]
    about = " ".join(
        str(cell.value) for row in workbook["About"].iter_rows() for cell in row if cell.value
    )
    assert DISCLAIMER in about
    assert CANONICAL_DISCLAIMER in about
    workbook.close()


def test_download_respects_workspace_and_currency(client: TestClient) -> None:
    alice = resolve_workspace("alice")
    bob = resolve_workspace("bob")

    # Omitting currency uses the workspace's saved display_currency
    alice_default = client.get("/customer/alice/download")
    assert alice_default.status_code == 200
    assert "budget_view_alice_GBP.xlsx" in alice_default.headers["content-disposition"]
    assert alice_default.content == (alice.root / "budget_view_GBP.xlsx").read_bytes()

    bob_default = client.get("/customer/bob/download")
    assert bob_default.status_code == 200
    assert "budget_view_bob_CAD.xlsx" in bob_default.headers["content-disposition"]
    assert bob_default.content == (bob.root / "budget_view_CAD.xlsx").read_bytes()

    # Alice's downloaded workbook contains only Alice's user
    wb = load_workbook(io.BytesIO(alice_default.content), read_only=True)
    user_ids = {row[0] for row in wb["Budget"].iter_rows(min_row=5, values_only=True) if row[0]}
    assert user_ids == {"C001"}
    wb.close()

    assert client.get("/customer/does-not-exist/download").status_code == 404
    assert client.get("/customer/alice/download?currency=JPY").status_code == 400


@pytest.fixture
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary repo copy so workspace creation tests never touch real data."""
    (tmp_path / "data" / "customers").mkdir(parents=True)
    shutil.copytree(
        ROOT / "scripts", tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copytree(ROOT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("fx_rates.csv", "categories.csv"):
        shutil.copy2(ROOT / "data" / name, tmp_path / "data" / name)
    shutil.copytree(ROOT / "data" / "reference", tmp_path / "data" / "reference")
    monkeypatch.setattr(services, "ROOT", tmp_path)
    return tmp_path


def test_create_workspace_route_isolated(isolated_repo: Path) -> None:
    app_client = TestClient(create_app())
    response = app_client.post(
        "/workspaces/create",
        data={
            "customer_id": "carol",
            "name": "Carol Brown",
            "city": "Sydney",
            "country": "Australia",
            "currency": "AUD",
            "income_usd": "5100",
            "display_currency": "AUD",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/customer/carol?created=1"

    created = isolated_repo / "data" / "customers" / "carol"
    assert (created / "budget_status.csv").is_file()
    assert (created / "alerts.csv").is_file()
    assert (created / "budget_view_AUD.xlsx").is_file()
    assert set(p.name for p in (isolated_repo / "data" / "customers").iterdir()) == {"carol"}

    dashboard = app_client.get("/customer/carol?created=1")
    assert dashboard.status_code == 200
    assert "Carol Brown" in dashboard.text
    assert "Alice Smith" not in dashboard.text
    assert "Workspace created" in dashboard.text
    assert CANONICAL_DISCLAIMER in dashboard.text
    assert NON_CANONICAL_PHRASE not in dashboard.text

    home = app_client.get("/")
    assert "/customer/carol" in home.text
    assert "/customer/demo" not in home.text

    duplicate = app_client.post(
        "/workspaces/create",
        data={
            "customer_id": "carol",
            "name": "Carol Brown",
            "city": "Sydney",
            "country": "Australia",
            "currency": "AUD",
            "income_usd": "5100",
            "display_currency": "AUD",
        },
        follow_redirects=False,
    )
    assert duplicate.status_code == 303
    assert duplicate.headers["location"].startswith("/?error=")

    invalid = app_client.post(
        "/workspaces/create",
        data={
            "customer_id": "../bad",
            "name": "Bad",
            "city": "Nowhere",
            "country": "None",
            "currency": "USD",
            "income_usd": "1000",
            "display_currency": "USD",
        },
        follow_redirects=False,
    )
    assert invalid.status_code == 303
    assert invalid.headers["location"].startswith("/?error=")
    assert not (isolated_repo / "data" / "customers" / "bad").exists()
