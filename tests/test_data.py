"""Data integrity tests for the sample dataset.

Run with:  pytest -q
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

EXPECTED_CATEGORIES = {
    "Food",
    "Rent",
    "Transport",
    "Shopping",
    "Utilities",
    "Entertainment",
    "Savings",
}
EXPECTED_CURRENCIES = {"USD", "GBP", "CAD", "AUD", "EUR"}


@pytest.fixture(scope="module")
def users() -> pd.DataFrame:
    df = pd.read_csv(DATA / "users.csv")
    return df


@pytest.fixture(scope="module")
def categories() -> pd.DataFrame:
    df = pd.read_csv(DATA / "categories.csv")
    return df


@pytest.fixture(scope="module")
def transactions() -> pd.DataFrame:
    df = pd.read_csv(DATA / "transactions.csv", parse_dates=["date"])
    return df


def test_files_exist() -> None:
    for name in ("users.csv", "categories.csv", "transactions.csv"):
        assert (DATA / name).is_file(), f"missing {name}"


def test_users_schema(users: pd.DataFrame) -> None:
    expected = [
        "user_id",
        "name",
        "email",
        "city",
        "country",
        "monthly_income",
        "currency",
        "joined_date",
    ]
    assert list(users.columns) == expected
    assert users["user_id"].is_unique
    assert users["user_id"].str.match(r"^U\d{3}$").all()
    assert users["email"].str.endswith("@example.com").all()
    assert (users["monthly_income"] > 0).all()


def test_categories_match_taxonomy(categories: pd.DataFrame) -> None:
    assert set(categories["category"]) == EXPECTED_CATEGORIES
    assert set(categories["type"]) <= {"expense", "savings"}
    assert len(categories) == 7


def test_transactions_schema(transactions: pd.DataFrame) -> None:
    expected = [
        "transaction_id",
        "user_id",
        "date",
        "type",
        "category",
        "description",
        "amount",
        "currency",
        "payment_method",
    ]
    assert list(transactions.columns) == expected
    assert transactions["transaction_id"].is_unique
    assert transactions["transaction_id"].str.match(r"^TXN\d{5}$").all()


def test_no_missing_values(
    users: pd.DataFrame, categories: pd.DataFrame, transactions: pd.DataFrame
) -> None:
    assert not users.isna().any().any()
    assert not categories.isna().any().any()
    assert not transactions.isna().any().any()


def test_amounts_and_types(transactions: pd.DataFrame) -> None:
    assert (transactions["amount"] > 0).all()
    assert set(transactions["type"]) <= {"income", "expense"}
    assert set(transactions["currency"]) <= EXPECTED_CURRENCIES
    assert set(transactions["payment_method"]) <= {
        "card",
        "cash",
        "bank_transfer",
        "wallet",
    }

    income_rows = transactions[transactions["type"] == "income"]
    assert set(income_rows["category"]) == {"Salary"}
    expense_rows = transactions[transactions["type"] == "expense"]
    assert set(expense_rows["category"]) == EXPECTED_CATEGORIES


def test_transaction_categories_are_known(
    transactions: pd.DataFrame, categories: pd.DataFrame
) -> None:
    known = set(categories["category"]) | {"Salary"}
    assert set(transactions["category"]) <= known


def test_transaction_users_exist(users: pd.DataFrame, transactions: pd.DataFrame) -> None:
    assert set(transactions["user_id"]) <= set(users["user_id"])
    # Every user should have data.
    assert set(users["user_id"]) == set(transactions["user_id"])


def test_currency_matches_user(users: pd.DataFrame, transactions: pd.DataFrame) -> None:
    merged = transactions.merge(
        users[["user_id", "currency"]], on="user_id", suffixes=("", "_user")
    )
    assert (merged["currency"] == merged["currency_user"]).all()


def test_dates_are_in_expected_window(transactions: pd.DataFrame) -> None:
    assert transactions["date"].min() == pd.Timestamp("2026-09-01")
    assert transactions["date"].max() == pd.Timestamp("2026-11-30")


def test_each_user_has_three_months_of_data(transactions: pd.DataFrame) -> None:
    months = transactions.assign(month=transactions["date"].dt.to_period("M"))
    counts = months.groupby("user_id")["month"].nunique()
    assert (counts == 3).all(), counts[counts != 3]
