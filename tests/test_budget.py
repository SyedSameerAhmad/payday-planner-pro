"""Tests for configurable budgets, evaluation, alerts, and recommendations."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from payday.budget import (
    CATEGORY_RULES,
    DEFAULT_SHARES,
    build_budgets,
    classify,
    evaluate,
    load_budgets,
    load_config,
    save_config,
)
from payday.workspace import resolve_workspace

DATA = resolve_workspace("demo").root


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
def config() -> dict:
    return load_config(DATA / "budget_config.json")


@pytest.fixture(scope="module")
def budgets() -> pd.DataFrame:
    return load_budgets(DATA / "budgets.csv")


@pytest.fixture(scope="module")
def status() -> pd.DataFrame:
    return pd.read_csv(DATA / "budget_status.csv", dtype={"month": str})


@pytest.fixture(scope="module")
def alerts() -> pd.DataFrame:
    return pd.read_csv(DATA / "alerts.csv", dtype={"month": str})


def test_default_shares_sum_to_100_percent() -> None:
    assert sum(DEFAULT_SHARES.values()) == pytest.approx(1.0)
    assert DEFAULT_SHARES["Food"] == 0.17
    assert set(DEFAULT_SHARES) == set(CATEGORY_RULES)


def test_budget_coverage(budgets: pd.DataFrame, users: pd.DataFrame) -> None:
    assert len(budgets) == len(users) * len(CATEGORY_RULES) == 84
    assert not budgets.duplicated(["user_id", "category"]).any()
    assert set(budgets["category"]) == set(CATEGORY_RULES)
    assert (budgets["monthly_limit_usd"] > 0).all()
    assert budgets["goal_type"].value_counts().to_dict() == {"cap": 72, "floor": 12}


def test_budgets_are_reproducible(
    budgets: pd.DataFrame, users: pd.DataFrame, summary: pd.DataFrame, config: dict
) -> None:
    rebuilt = build_budgets(users, summary, config)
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


def test_classify_uses_configurable_thresholds() -> None:
    thresholds = {"near_cap_pct": 0.80, "floor_buffer_pct": 1.10}
    assert classify(85, 100, "cap", thresholds) == ("near", 15)
    assert classify(75, 100, "cap", thresholds) == ("under", 25)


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


def test_remaining_budget_is_limit_minus_actual(status: pd.DataFrame) -> None:
    expected = (status["monthly_limit_usd"] - status["actual_usd"]).round(2)
    pd.testing.assert_series_equal(
        status["remaining_usd"], expected, check_dtype=False, check_names=False
    )
    over_caps = status[(status["status"] == "over") & (status["goal_type"] == "cap")]
    over_floors = status[(status["status"] == "over") & (status["goal_type"] == "floor")]
    assert (over_caps["remaining_usd"] < 0).all()
    assert (over_floors["remaining_usd"] > 0).all()  # still needed to reach the goal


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


def test_alerts_have_expected_types_and_severity(alerts: pd.DataFrame) -> None:
    assert alerts["alert_id"].is_unique
    assert not alerts.isna().any().any()
    assert set(alerts["alert_type"]) == {
        "category_over",
        "savings_goal_missed",
        "month_overspent",
        "rent_affordability",
        "budget_near_limit",
    }
    assert (alerts["recommendation"].str.len() > 0).all()

    severity = alerts.groupby("alert_type")["severity"].agg(lambda s: set(s))
    for alert_type, expected in {
        "budget_near_limit": "warning",
        "category_over": "high",
        "savings_goal_missed": "warning",
        "month_overspent": "critical",
        "rent_affordability": "high",
    }.items():
        assert severity[alert_type] == {expected}

    assert (alerts.loc[alerts["alert_type"] == "budget_near_limit", "variance_usd"] >= 0).all()
    breached = alerts[alerts["alert_type"] != "budget_near_limit"]
    assert (breached["variance_usd"] < 0).all()


def test_alerts_match_status_rows(alerts: pd.DataFrame, status: pd.DataFrame) -> None:
    category_alerts = alerts[alerts["alert_type"].isin(["category_over", "savings_goal_missed"])]
    alert_pairs = set(map(tuple, category_alerts[["user_id", "month", "category"]].values))

    rent_alerts = alerts[alerts["alert_type"] == "rent_affordability"]
    rent_pairs = set(map(tuple, rent_alerts[["user_id", "month", "category"]].values))

    status_over = set(
        map(
            tuple,
            status.loc[status["status"] == "over", ["user_id", "month", "category"]].values,
        )
    )
    assert alert_pairs == status_over - rent_pairs

    near_alerts = alerts[alerts["alert_type"] == "budget_near_limit"]
    near_pairs = set(map(tuple, near_alerts[["user_id", "month", "category"]].values))
    status_near = set(
        map(
            tuple,
            status.loc[
                (status["status"] == "near") & (status["goal_type"] == "cap"),
                ["user_id", "month", "category"],
            ].values,
        )
    )
    assert near_pairs == status_near


def test_rent_affordability_is_separate_from_spending_violations(
    alerts: pd.DataFrame, summary: pd.DataFrame
) -> None:
    rent_alerts = alerts[alerts["alert_type"] == "rent_affordability"]
    assert len(rent_alerts) > 0
    assert (rent_alerts["category"] == "Rent").all()

    lookup = summary.set_index(["user_id", "month"])
    for row in rent_alerts.itertuples():
        assert lookup.loc[(row.user_id, row.month), "rent_pct_of_income"] > 35
        assert "housing costs" in row.recommendation

    combined = alerts[alerts["alert_type"] == "category_over"]
    assert not (combined["category"] == "Rent").any()


def test_recommendations_are_explainable(alerts: pd.DataFrame) -> None:
    expected_phrases = {
        "category_over": "Consider reducing next month's",
        "budget_near_limit": "remaining",
        "savings_goal_missed": "missed by",
        "rent_affordability": "housing costs",
        "month_overspent": "Review discretionary categories",
    }
    for alert_type, phrase in expected_phrases.items():
        rows = alerts[alerts["alert_type"] == alert_type]
        assert len(rows) > 0
        assert rows["recommendation"].str.contains(phrase, regex=False).all()


def test_config_round_trip_and_validation(tmp_path: Path) -> None:
    config = load_config(DATA / "budget_config.json")
    assert config["shares"] == DEFAULT_SHARES
    assert config["overrides"] == {}

    config["shares"]["Food"] = 0.20
    path = tmp_path / "budget_config.json"
    save_config(config, path)
    assert load_config(path)["shares"]["Food"] == 0.20

    broken = tmp_path / "broken.json"
    save_config({"version": 1, "shares": {"Food": 0.2}}, broken)
    with pytest.raises(ValueError, match="exactly the 7"):
        load_config(broken)


def test_custom_limits_and_savings_goal_are_applied(
    users: pd.DataFrame, summary: pd.DataFrame
) -> None:
    config = load_config(DATA / "budget_config.json")
    config["overrides"]["U001"] = {
        "shares": {"Food": 0.20, "Savings": 0.25},
        "limits_usd": {"Shopping": 300.0},
    }
    budgets = build_budgets(users, summary, config)
    user = budgets[budgets["user_id"] == "U001"].set_index("category")
    income = summary[summary["user_id"] == "U001"]["income_usd"].mean()

    assert user.loc["Food", "monthly_limit_usd"] == round(income * 0.20, 2)
    assert user.loc["Savings", "monthly_limit_usd"] == round(income * 0.25, 2)
    assert user.loc["Shopping", "monthly_limit_usd"] == 300.0
    assert user.loc["Shopping", "rule"] == "custom dollar limit"

    other = budgets[budgets["user_id"] == "U002"].set_index("category")
    assert other.loc["Food", "monthly_limit_usd"] == round(
        summary[summary["user_id"] == "U002"]["income_usd"].mean() * 0.17, 2
    )


def test_evaluate_requires_full_budget_coverage(
    budgets: pd.DataFrame, transactions: pd.DataFrame, summary: pd.DataFrame
) -> None:
    incomplete = budgets[budgets["category"] != "Food"].copy()
    with pytest.raises(ValueError, match="no budget"):
        evaluate(transactions, incomplete, summary)
