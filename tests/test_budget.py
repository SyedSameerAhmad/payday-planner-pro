"""Tests for budget limits, evaluation, and alerts."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from payday.budget import (
    CATEGORY_RULES,
    build_budgets,
    classify,
    evaluate,
    load_budgets,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


@pytest.fixture(scope="module")
def users() -> pd.DataFrame:
    return pd.read_csv(DATA / "users.csv")


@pytest.fixture(scope="module")
def summary() -> pd.DataFrame:
    return pd.read_csv(DATA / "monthly_summary.csv", dtype={"month": str})


@pytest.fixture(scope="module")
def transactions() -> pd.DataFrame:
    return pd.read_csv(DATA / "transactions_usd.csv")


@pytest.fixture(scope="module")
def budgets() -> pd.DataFrame:
    return load_budgets()


@pytest.fixture(scope="module")
def status() -> pd.DataFrame:
    return pd.read_csv(DATA / "budget_status.csv", dtype={"month": str})


@pytest.fixture(scope="module")
def alerts() -> pd.DataFrame:
    return pd.read_csv(DATA / "alerts.csv", dtype={"month": str})


def test_budget_coverage(budgets: pd.DataFrame, users: pd.DataFrame) -> None:
    assert len(budgets) == len(users) * len(CATEGORY_RULES) == 84
    assert not budgets.duplicated(["user_id", "category"]).any()
    assert set(budgets["category"]) == set(CATEGORY_RULES)
    assert (budgets["monthly_limit_usd"] > 0).all()
    assert budgets["goal_type"].value_counts().to_dict() == {"cap": 72, "floor": 12}


def test_budgets_are_reproducible(
    budgets: pd.DataFrame, users: pd.DataFrame, summary: pd.DataFrame
) -> None:
    rebuilt = build_budgets(users, summary)
    assert_frame_equal(rebuilt, budgets, check_dtype=False)


def test_classify_cap() -> None:
    assert classify(50, 100, "cap") == ("under", 50)
    assert classify(95, 100, "cap") == ("near", 5)
    assert classify(100, 100, "cap") == ("near", 0)
    assert classify(120, 100, "cap") == ("over", -20)


def test_classify_floor() -> None:
    assert classify(14, 15, "floor") == ("over", -1)
    assert classify(15, 15, "floor") == ("near", 0)
    assert classify(16, 15, "floor") == ("near", 1)
    assert classify(20, 15, "floor") == ("under", 5)


def test_classify_rejects_unknown_goal_type() -> None:
    with pytest.raises(ValueError, match="unknown goal_type"):
        classify(10, 10, "unknown")


def test_status_table_is_complete(
    status: pd.DataFrame, users: pd.DataFrame, budgets: pd.DataFrame
) -> None:
    assert len(status) == len(users) * 3 * len(CATEGORY_RULES) == 252
    assert not status.isna().any().any()
    assert status["user_id"].nunique() == len(users)
    assert status["month"].nunique() == 3
    assert set(status["status"]) <= {"under", "near", "over"}
    assert not status.duplicated(["user_id", "month", "category"]).any()

    # No budget row should be missing from the evaluation.
    pairs = set(map(tuple, status[["user_id", "category"]].drop_duplicates().values))
    assert pairs == set(map(tuple, budgets[["user_id", "category"]].values))


def test_status_math(status: pd.DataFrame) -> None:
    breached = status[status["status"] == "over"]
    assert (breached["variance_usd"] < 0).all()
    assert (status.loc[status["status"] != "over", "variance_usd"] >= 0).all()
    recomputed = (status["actual_usd"] / status["monthly_limit_usd"] * 100).round(1)
    pd.testing.assert_series_equal(
        status["utilization_pct"], recomputed, check_dtype=False, check_names=False
    )


def test_known_overspend_events_flagged(status: pd.DataFrame) -> None:
    expected = [
        ("U004", "2026-10", "Transport"),
        ("U006", "2026-11", "Shopping"),
        ("U009", "2026-09", "Entertainment"),
    ]
    flagged = status[status["status"] == "over"]
    for user_id, month, category in expected:
        assert (
            (flagged["user_id"] == user_id)
            & (flagged["month"] == month)
            & (flagged["category"] == category)
        ).any()


def test_alerts_are_consistent(alerts: pd.DataFrame, status: pd.DataFrame) -> None:
    assert alerts["alert_id"].is_unique
    assert not alerts.isna().any().any()
    assert set(alerts["alert_type"]) <= {
        "category_over",
        "savings_goal_missed",
        "month_overspent",
    }
    assert (alerts["variance_usd"] < 0).all()
    assert len(alerts[alerts["alert_type"] == "month_overspent"]) == 3
    assert set(alerts.loc[alerts["alert_type"] == "month_overspent", "user_id"]) == {
        "U004",
        "U006",
        "U009",
    }

    # Every category alert must correspond to a breached status row.
    category_alerts = alerts[alerts["alert_type"].isin(["category_over", "savings_goal_missed"])]
    status_over = set(
        map(
            tuple,
            status.loc[status["status"] == "over", ["user_id", "month", "category"]].values,
        )
    )
    alert_pairs = set(
        map(
            tuple,
            category_alerts[["user_id", "month", "category"]].values,
        )
    )
    assert alert_pairs == status_over


def test_evaluate_requires_full_budget_coverage(
    budgets: pd.DataFrame, transactions: pd.DataFrame, summary: pd.DataFrame
) -> None:
    incomplete = budgets[budgets["category"] != "Food"].copy()
    with pytest.raises(ValueError, match="no budget"):
        evaluate(transactions, incomplete, summary)
