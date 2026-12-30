"""Tests for the customer-facing web app (Week 5)."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from payday.display import DISCLAIMER, display_rate, format_money, to_display
from payday.fx import load_rates
from payday.workspace import resolve_workspace
from web.app import create_app

DEMO = resolve_workspace("demo")


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_home_lists_complete_customers(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    for customer_id in ("demo", "alice", "bob"):
        assert f"/customer/{customer_id}" in response.text
    assert DISCLAIMER in response.text


def test_default_currency_comes_from_workspace_config(client: TestClient) -> None:
    assert "customer alice" in client.get("/customer/alice").text.lower()
    alice = client.get("/customer/alice").text
    assert "GBP" in alice and "£" in alice
    bob = client.get("/customer/bob").text
    assert "CAD" in bob and "CA$" in bob
    demo = client.get("/customer/demo").text
    assert "USD" in demo and "$" in demo


def test_customer_page_shows_only_that_customers_data(client: TestClient) -> None:
    demo = client.get("/customer/demo?currency=GBP")
    assert demo.status_code == 200
    assert "Limit (GBP)" in demo.text
    assert "Spent (GBP)" in demo.text
    assert "Remaining (GBP)" in demo.text
    assert DISCLAIMER in demo.text
    assert "not a live exchange quote" in demo.text.lower()
    assert "Alice Smith" not in demo.text
    assert "Carol Brown" not in demo.text

    alice = client.get("/customer/alice?currency=GBP")
    assert alice.status_code == 200
    assert "Alice Smith" in alice.text
    assert "U012" not in alice.text  # a demo-only user id


def test_display_amounts_match_ecb_rate(client: TestClient) -> None:
    rates = load_rates(DEMO.fx_rates)
    rate, month = display_rate(rates, "EUR")
    response = client.get("/customer/demo?currency=EUR&status=over")
    assert response.status_code == 200
    assert f"{rate:.6f} EUR per 1 USD" in response.text
    assert month in response.text

    status = pd.read_csv(DEMO.budget_status, dtype={"month": str})
    breach = status[status["status"] == "over"].iloc[0]
    expected = format_money(to_display(breach["monthly_limit_usd"], rate), "EUR")
    assert "$" in response.text
    assert expected in response.text
    assert f"${breach['monthly_limit_usd']:,.2f} USD" in response.text


def test_filters_narrow_tables(client: TestClient) -> None:
    response = client.get("/customer/demo?currency=USD&status=over&severity=critical&month=2026-10")
    assert response.status_code == 200
    assert "16 of 252 rows" in response.text
    assert "ALERT0017" in response.text
    assert "ALERT0046" not in response.text  # different month


def test_invalid_customer_currency_and_filter(client: TestClient) -> None:
    assert client.get("/customer/does-not-exist").status_code == 404
    assert client.get("/customer/../etc").status_code == 404
    assert client.get("/customer/demo?currency=JPY").status_code == 400
    assert client.get("/customer/demo?status=bogus").status_code == 400
    assert client.get("/customer/demo?severity=bogus").status_code == 400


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
    workbook.close()
