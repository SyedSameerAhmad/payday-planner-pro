"""Budget limits and evaluation for Payday Planner Pro.

Budgets are per user and per category, expressed in USD. Cap categories have a
maximum allowed spend; Savings has a *floor* (a minimum goal). In both cases,
``status == "over"`` means the budget constraint was violated.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUDGETS_PATH = ROOT / "data" / "budgets.csv"

# category: (share of monthly income, goal type, human-readable rule)
CATEGORY_RULES: dict[str, tuple[float, str, str]] = {
    "Rent": (0.35, "cap", "35% of net income, capped at observed city-adjusted rent"),
    "Food": (0.18, "cap", "18% of net income"),
    "Transport": (0.10, "cap", "10% of net income"),
    "Shopping": (0.10, "cap", "10% of net income"),
    "Utilities": (0.08, "cap", "8% of net income"),
    "Entertainment": (0.05, "cap", "5% of net income"),
    "Savings": (0.15, "floor", "at least 15% of net income"),
}

BUDGET_COLUMNS = [
    "user_id",
    "category",
    "goal_type",
    "monthly_limit_usd",
    "rule",
    "source",
]
STATUS_COLUMNS = [
    "user_id",
    "month",
    "category",
    "goal_type",
    "actual_usd",
    "monthly_limit_usd",
    "variance_usd",
    "utilization_pct",
    "status",
]
ALERT_COLUMNS = [
    "alert_id",
    "user_id",
    "month",
    "alert_type",
    "category",
    "severity",
    "actual_usd",
    "limit_usd",
    "variance_usd",
    "message",
]

NEAR_CUTOFF = 0.90  # 90% of a cap is "near"
FLOOR_BUFFER = 1.10  # up to 110% of a floor is "near"


def build_budgets(users: pd.DataFrame, summary: pd.DataFrame) -> pd.DataFrame:
    """Derive one monthly budget per user and category from observed income.

    Rent is special: a fixed commitment. Its limit is the smaller of the 35%
    guideline and the observed rent plus a 3% tolerance, so cheap cities are
    not given an artificially generous limit while expensive cities still show
    a genuine rent-burden breach.
    """
    income = summary.groupby("user_id")["income_usd"].mean()
    observed_rent = summary.groupby("user_id")["rent_usd"].mean()

    rows: list[dict] = []
    for user_id in users["user_id"]:
        for category, (share, goal_type, rule) in CATEGORY_RULES.items():
            limit = income[user_id] * share
            if category == "Rent":
                # Rent is a fixed commitment: allow 3% normal variation, but
                # never exceed the 35%-of-income guideline.
                limit = min(limit, observed_rent[user_id] * 1.03)
            rows.append(
                {
                    "user_id": user_id,
                    "category": category,
                    "goal_type": goal_type,
                    "monthly_limit_usd": round(float(limit), 2),
                    "rule": rule,
                    "source": "monthly_summary.csv (mean income_usd)",
                }
            )
    return pd.DataFrame(rows)[BUDGET_COLUMNS]


def load_budgets(path: Path = DEFAULT_BUDGETS_PATH) -> pd.DataFrame:
    """Load and validate a budget table."""
    budgets = pd.read_csv(path, dtype={"user_id": str, "category": str})
    missing = set(BUDGET_COLUMNS) - set(budgets.columns)
    if missing:
        raise ValueError(f"budgets.csv is missing columns: {sorted(missing)}")
    if budgets.duplicated(["user_id", "category"]).any():
        raise ValueError("budgets.csv has duplicate (user_id, category) rows")
    if (budgets["monthly_limit_usd"] <= 0).any():
        raise ValueError("budget limits must be positive")
    if not set(budgets["goal_type"]) <= {"cap", "floor"}:
        raise ValueError("goal_type must be 'cap' or 'floor'")
    return budgets[BUDGET_COLUMNS]


def classify(actual: float, limit: float, goal_type: str) -> tuple[str, float]:
    """Return (status, variance) for one actual/limit pair.

    Variance is always positive in the favourable direction: headroom for a
    cap, surplus above a floor. A negative variance therefore means a breach.
    """
    if goal_type == "cap":
        variance = limit - actual
        if actual > limit:
            status = "over"
        elif actual >= NEAR_CUTOFF * limit:
            status = "near"
        else:
            status = "under"
    elif goal_type == "floor":
        variance = actual - limit
        if actual < limit:
            status = "over"
        elif actual < FLOOR_BUFFER * limit:
            status = "near"
        else:
            status = "under"
    else:
        raise ValueError(f"unknown goal_type: {goal_type}")
    return status, round(variance, 2)


def evaluate(
    transactions_usd: pd.DataFrame,
    budgets: pd.DataFrame,
    summary: pd.DataFrame,
) -> pd.DataFrame:
    """Compare actual USD spend to budgets for every user-month-category."""
    actual = (
        transactions_usd.groupby(["user_id", "month", "category"])["amount_usd"]
        .sum()
        .round(2)
        .rename("actual_usd")
        .reset_index()
    )

    periods = summary[["user_id", "month"]].drop_duplicates()
    categories = pd.DataFrame({"category": list(CATEGORY_RULES)})
    full_index = periods.merge(categories, how="cross")
    merged = full_index.merge(actual, on=["user_id", "month", "category"], how="left")
    merged = merged.merge(budgets, on=["user_id", "category"], how="left", validate="many_to_one")
    merged["actual_usd"] = merged["actual_usd"].fillna(0.0).round(2)

    missing = merged["monthly_limit_usd"].isna()
    if missing.any():
        examples = merged.loc[missing, ["user_id", "category"]].drop_duplicates().head(5)
        raise ValueError(f"no budget for some categories; examples: {examples.to_dict('records')}")

    results = [
        classify(row.actual_usd, row.monthly_limit_usd, row.goal_type)
        for row in merged.itertuples()
    ]
    merged[["status", "variance_usd"]] = pd.DataFrame(results, index=merged.index)
    merged["utilization_pct"] = (merged["actual_usd"] / merged["monthly_limit_usd"] * 100).round(1)
    return (
        merged[STATUS_COLUMNS].sort_values(["user_id", "month", "category"]).reset_index(drop=True)
    )


def build_alerts(status: pd.DataFrame, summary: pd.DataFrame) -> pd.DataFrame:
    """Create one alert per breached budget and per overspent month."""
    alerts: list[dict] = []

    for row in status[status["status"] == "over"].itertuples():
        missed_goal = row.goal_type == "floor"
        severity = "critical" if row.variance_usd <= -0.25 * row.monthly_limit_usd else "warning"
        if missed_goal:
            message = (
                f"Savings goal missed: {row.actual_usd:,.2f} saved vs "
                f"{row.monthly_limit_usd:,.2f} target "
                f"({abs(row.variance_usd):,.2f} short)"
            )
        else:
            message = (
                f"{row.category} spend {row.actual_usd:,.2f} exceeded limit "
                f"{row.monthly_limit_usd:,.2f} by {abs(row.variance_usd):,.2f}"
            )
        alerts.append(
            {
                "user_id": row.user_id,
                "month": row.month,
                "alert_type": "savings_goal_missed" if missed_goal else "category_over",
                "category": row.category,
                "severity": severity,
                "actual_usd": row.actual_usd,
                "limit_usd": row.monthly_limit_usd,
                "variance_usd": row.variance_usd,
                "message": message,
            }
        )

    for row in summary[summary["overspent"]].itertuples():
        alerts.append(
            {
                "user_id": row.user_id,
                "month": row.month,
                "alert_type": "month_overspent",
                "category": "ALL",
                "severity": "critical",
                "actual_usd": row.outflow_usd,
                "limit_usd": row.income_usd,
                "variance_usd": round(row.net_usd, 2),
                "message": (
                    f"Total outflow {row.outflow_usd:,.2f} exceeded income "
                    f"{row.income_usd:,.2f} by {abs(row.net_usd):,.2f}"
                ),
            }
        )

    result = pd.DataFrame(alerts, columns=[c for c in ALERT_COLUMNS if c != "alert_id"])
    result = result.sort_values(["user_id", "month", "alert_type", "category"])
    result = result.reset_index(drop=True)
    result.insert(0, "alert_id", [f"ALERT{i:04d}" for i in range(1, len(result) + 1)])
    return result[ALERT_COLUMNS]
