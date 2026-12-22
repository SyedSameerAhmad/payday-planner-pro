"""Regression tests: migration to workspaces preserved every Week 1-3 result."""

from __future__ import annotations

import pandas as pd
import pytest

from payday.workspace import resolve_workspace

DEMO = resolve_workspace("demo")


@pytest.fixture(scope="module")
def users() -> pd.DataFrame:
    return pd.read_csv(DEMO.users)


@pytest.fixture(scope="module")
def transactions() -> pd.DataFrame:
    return pd.read_csv(DEMO.transactions, parse_dates=["date"])


@pytest.fixture(scope="module")
def summary() -> pd.DataFrame:
    return pd.read_csv(DEMO.monthly_summary, dtype={"month": str})


@pytest.fixture(scope="module")
def budgets() -> pd.DataFrame:
    return pd.read_csv(DEMO.budgets)


@pytest.fixture(scope="module")
def status() -> pd.DataFrame:
    return pd.read_csv(DEMO.budget_status, dtype={"month": str})


@pytest.fixture(scope="module")
def alerts() -> pd.DataFrame:
    return pd.read_csv(DEMO.alerts, dtype={"month": str})


def test_demo_dataset_sizes(users: pd.DataFrame, transactions: pd.DataFrame) -> None:
    assert len(users) == 12
    assert len(transactions) == 507
    assert set(transactions["currency"]) == {"USD", "GBP", "CAD", "AUD", "EUR"}


def test_demo_summary_is_unchanged(summary: pd.DataFrame) -> None:
    assert len(summary) == 36
    assert summary["user_id"].nunique() == 12
    assert int(summary["overspent"].sum()) == 3
    assert set(summary["month"]) == {"2026-09", "2026-10", "2026-11"}
    assert summary.groupby("user_id")["rent_pct_of_income"].mean().max() == pytest.approx(
        44.5667, abs=0.001
    )


def test_demo_budgets_are_unchanged(budgets: pd.DataFrame) -> None:
    assert len(budgets) == 84
    assert budgets["goal_type"].value_counts().to_dict() == {"cap": 72, "floor": 12}
    assert sum(budgets.loc[budgets["user_id"] == "U001", "monthly_limit_usd"]) == pytest.approx(
        1680 + 816 + 480 + 480 + 384 + 240 + 720
    )


def test_demo_status_and_alerts_are_unchanged(status: pd.DataFrame, alerts: pd.DataFrame) -> None:
    assert len(status) == 252
    assert status["status"].value_counts().to_dict() == {"under": 188, "near": 13, "over": 51}
    assert len(alerts) == 66
    assert alerts["alert_type"].value_counts().to_dict() == {
        "savings_goal_missed": 22,
        "rent_affordability": 17,
        "category_over": 13,
        "budget_near_limit": 11,
        "month_overspent": 3,
    }
    assert alerts["severity"].value_counts().to_dict() == {
        "warning": 33,
        "high": 30,
        "critical": 3,
    }
