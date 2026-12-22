"""Budget limits, evaluation, and customer-facing alerts.

Budgets are per user and per category, expressed in USD. Cap categories have a
maximum allowed spend; Savings has a *floor* (a minimum goal). ``status ==
"over"`` always means a constraint was violated.

Limits start from income-share defaults but can be customized in
``data/budget_config.json``: per-user percentage changes, custom dollar limits,
and a different savings goal. Rent affordability is reported separately from
rent-budget breaches (35% of income by default).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pandas as pd

from payday.display import DISPLAY_CURRENCIES, validate_display_currency

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUDGETS_PATH = ROOT / "data" / "budgets.csv"
DEFAULT_CONFIG_PATH = ROOT / "data" / "budget_config.json"

# Caps plus a savings floor: 35 + 17 + 10 + 10 + 8 + 5 + 15 = 100%.
DEFAULT_SHARES: dict[str, float] = {
    "Rent": 0.35,
    "Food": 0.17,
    "Transport": 0.10,
    "Shopping": 0.10,
    "Utilities": 0.08,
    "Entertainment": 0.05,
    "Savings": 0.15,
}

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "display_currency": "USD",
    "shares": copy.deepcopy(DEFAULT_SHARES),
    "thresholds": {
        "near_cap_pct": 0.90,
        "floor_buffer_pct": 1.10,
        "rent_affordability_pct": 35.0,
        "severity": {
            "near": "warning",
            "category_over": "high",
            "savings_goal_missed": "warning",
            "month_overspent": "critical",
            "rent_affordability": "high",
        },
    },
    "overrides": {},
}

GOAL_TYPES: dict[str, str] = {
    category: "floor" if category == "Savings" else "cap" for category in DEFAULT_SHARES
}

# Kept for callers that want the default shares/rule text directly.
CATEGORY_RULES: dict[str, tuple[float, str, str]] = {
    "Rent": (0.35, "cap", "35% of net income (recommended rent budget)"),
    "Food": (0.17, "cap", "17% of net income"),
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
    "remaining_usd",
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
    "recommendation",
]

NEAR_CUTOFF = DEFAULT_CONFIG["thresholds"]["near_cap_pct"]
FLOOR_BUFFER = DEFAULT_CONFIG["thresholds"]["floor_buffer_pct"]


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load budget configuration, falling back to built-in defaults.

    Missing keys are filled from ``DEFAULT_CONFIG`` so an older or partial
    configuration file remains usable.
    """
    config = copy.deepcopy(DEFAULT_CONFIG)
    if not path.exists():
        return config

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("budget config must be a JSON object")
    if data.get("version") != 1:
        raise ValueError(f"unsupported budget config version: {data.get('version')}")

    if "display_currency" in data:
        config["display_currency"] = validate_display_currency(data["display_currency"])
    if config["display_currency"] not in DISPLAY_CURRENCIES:
        raise ValueError("display_currency is not supported")

    shares = data.get("shares")
    if shares is not None:
        if set(shares) != set(DEFAULT_SHARES):
            raise ValueError("shares must define exactly the 7 known categories")
        if any(float(value) <= 0 for value in shares.values()):
            raise ValueError("category shares must be positive")
        config["shares"] = {key: float(value) for key, value in shares.items()}

    thresholds = data.get("thresholds")
    if thresholds is not None:
        for key, value in thresholds.items():
            if key == "severity":
                config["thresholds"]["severity"].update(value)
            elif key in config["thresholds"]:
                config["thresholds"][key] = value

    overrides = data.get("overrides")
    if overrides is not None:
        if not isinstance(overrides, dict):
            raise ValueError("overrides must be a JSON object")
        for user_id, values in overrides.items():
            if not isinstance(values, dict):
                raise ValueError(f"override for {user_id} must be an object")
            unknown = set(values) - {"shares", "limits_usd"}
            if unknown:
                raise ValueError(f"unknown override keys for {user_id}: {sorted(unknown)}")
            for key in ("shares", "limits_usd"):
                data_map = values.get(key, {})
                if set(data_map) - set(DEFAULT_SHARES):
                    raise ValueError(f"unknown categories in {user_id}.{key}")
            config["overrides"][user_id] = values

    return config


def save_config(config: dict[str, Any], path: Path = DEFAULT_CONFIG_PATH) -> None:
    """Persist a budget configuration as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def effective_shares(config: dict[str, Any], user_id: str) -> dict[str, float]:
    """Default category shares with one user's overrides applied."""
    shares = dict(config["shares"])
    override = config["overrides"].get(user_id, {}).get("shares", {})
    shares.update({key: float(value) for key, value in override.items()})
    return shares


def build_budgets(
    users: pd.DataFrame,
    summary: pd.DataFrame,
    config: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Derive one monthly budget per user and category from observed income.

    Default limits are income shares. A user override may replace any share or
    set an explicit dollar limit. Rent has no observed-rent cap: affordability
    is measured separately in ``build_alerts``.
    """
    if config is None:
        config = load_config()
    income = summary.groupby("user_id")["income_usd"].mean()

    rows: list[dict] = []
    for user_id in users["user_id"]:
        shares = effective_shares(config, user_id)
        override = config["overrides"].get(user_id, {})
        custom = override.get("limits_usd", {})
        for category, share in shares.items():
            goal_type = GOAL_TYPES[category]
            if category in custom:
                limit = float(custom[category])
                rule = "custom dollar limit"
                source = "budget_config.json (user override)"
            else:
                limit = income[user_id] * share
                rule = (
                    f"at least {share:.0%} of net income"
                    if goal_type == "floor"
                    else f"{share:.0%} of net income"
                )
                if category == "Rent":
                    rule += " (recommended rent budget)"
                source = "budget_config.json (income share)"
            rows.append(
                {
                    "user_id": user_id,
                    "category": category,
                    "goal_type": goal_type,
                    "monthly_limit_usd": round(limit, 2),
                    "rule": rule,
                    "source": source,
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


def classify(
    actual: float,
    limit: float,
    goal_type: str,
    thresholds: dict[str, Any] | None = None,
) -> tuple[str, float]:
    """Return ``(status, variance)`` for one actual/limit pair.

    Variance is positive in the favourable direction: headroom for a cap,
    surplus above a floor. Negative variance means a breach.
    """
    if thresholds is None:
        thresholds = DEFAULT_CONFIG["thresholds"]
    if goal_type == "cap":
        variance = limit - actual
        if actual > limit:
            status = "over"
        elif actual >= thresholds["near_cap_pct"] * limit:
            status = "near"
        else:
            status = "under"
    elif goal_type == "floor":
        variance = actual - limit
        if actual < limit:
            status = "over"
        elif actual < thresholds["floor_buffer_pct"] * limit:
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
    config: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Compare actual USD spend to budgets for every user-month-category.

    ``remaining_usd`` is the customer-facing value: budget limit minus actual
    spending. For a savings floor, a positive value means still needed to reach
    the goal; a negative value means the goal was exceeded.
    """
    if config is None:
        config = load_config()
    actual = (
        transactions_usd.groupby(["user_id", "month", "category"])["amount_usd"]
        .sum()
        .round(2)
        .rename("actual_usd")
        .reset_index()
    )

    periods = summary[["user_id", "month"]].drop_duplicates()
    categories = pd.DataFrame({"category": list(config["shares"])})
    full_index = periods.merge(categories, how="cross")
    merged = full_index.merge(actual, on=["user_id", "month", "category"], how="left")
    merged = merged.merge(budgets, on=["user_id", "category"], how="left", validate="many_to_one")
    merged["actual_usd"] = merged["actual_usd"].fillna(0.0).round(2)

    missing = merged["monthly_limit_usd"].isna()
    if missing.any():
        examples = merged.loc[missing, ["user_id", "category"]].drop_duplicates().head(5)
        raise ValueError(f"no budget for some categories; examples: {examples.to_dict('records')}")

    results = [
        classify(
            row.actual_usd,
            row.monthly_limit_usd,
            row.goal_type,
            config["thresholds"],
        )
        for row in merged.itertuples()
    ]
    merged[["status", "variance_usd"]] = pd.DataFrame(results, index=merged.index)
    merged["remaining_usd"] = (merged["monthly_limit_usd"] - merged["actual_usd"]).round(2)
    merged["utilization_pct"] = (merged["actual_usd"] / merged["monthly_limit_usd"] * 100).round(1)
    return (
        merged[STATUS_COLUMNS].sort_values(["user_id", "month", "category"]).reset_index(drop=True)
    )


def build_alerts(
    status: pd.DataFrame,
    summary: pd.DataFrame,
    config: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Create alerts with severity and an explainable next-step recommendation."""
    if config is None:
        config = load_config()
    thresholds = config["thresholds"]
    severity = thresholds["severity"]
    rent_limit_pct = float(thresholds["rent_affordability_pct"])
    rent_pct = summary.set_index(["user_id", "month"])["rent_pct_of_income"]

    alerts: list[dict] = []

    for row in status[status["status"].isin(["over", "near"])].itertuples():
        missed_goal = row.goal_type == "floor"
        above_rent_limit = (
            row.category == "Rent" and rent_pct.get((row.user_id, row.month), 0) > rent_limit_pct
        )
        if row.status == "over" and above_rent_limit:
            # Reported as an affordability concern, not a spending violation.
            continue
        if row.status == "near" and missed_goal:
            # The 90% rule applies to spending caps, not the savings goal.
            continue

        if row.status == "near":
            alert_type = "budget_near_limit"
            level = severity["near"]
            message = (
                f"{row.category} spending reached {row.utilization_pct:.1f}% "
                f"of its {row.monthly_limit_usd:,.2f} limit"
            )
            recommendation = (
                f"{row.category} spending is approaching its limit. "
                f"You have {row.remaining_usd:,.2f} remaining."
            )
        elif missed_goal:
            alert_type = "savings_goal_missed"
            level = severity["savings_goal_missed"]
            shortfall = -row.remaining_usd
            message = (
                f"Savings goal missed: {row.actual_usd:,.2f} saved vs "
                f"{row.monthly_limit_usd:,.2f} target ({shortfall:,.2f} short)"
            )
            recommendation = (
                f"Your savings goal was missed by {shortfall:,.2f}. "
                f"Consider setting aside {shortfall:,.2f} next month."
            )
        else:
            alert_type = "category_over"
            level = severity["category_over"]
            overspend = -row.remaining_usd
            message = (
                f"{row.category} spend {row.actual_usd:,.2f} exceeded limit "
                f"{row.monthly_limit_usd:,.2f} by {overspend:,.2f}"
            )
            recommendation = (
                f"{row.category} exceeded its budget by {overspend:,.2f}. "
                f"Consider reducing next month's {row.category.lower()} allocation."
            )

        alerts.append(
            {
                "user_id": row.user_id,
                "month": row.month,
                "alert_type": alert_type,
                "category": row.category,
                "severity": level,
                "actual_usd": row.actual_usd,
                "limit_usd": row.monthly_limit_usd,
                "variance_usd": row.variance_usd,
                "message": message,
                "recommendation": recommendation,
            }
        )

    for row in summary[summary["rent_pct_of_income"] > rent_limit_pct].itertuples():
        limit = round(row.income_usd * rent_limit_pct / 100, 2)
        alerts.append(
            {
                "user_id": row.user_id,
                "month": row.month,
                "alert_type": "rent_affordability",
                "category": "Rent",
                "severity": severity["rent_affordability"],
                "actual_usd": row.rent_usd,
                "limit_usd": limit,
                "variance_usd": round(limit - row.rent_usd, 2),
                "message": (
                    f"Rent takes up {row.rent_pct_of_income:.1f}% of income, "
                    f"above the {rent_limit_pct:.0f}% guideline"
                ),
                "recommendation": (
                    f"Your rent takes up {row.rent_pct_of_income:.1f}% of your "
                    "income. Consider reviewing your housing costs."
                ),
            }
        )

    for row in summary[summary["overspent"]].itertuples():
        shortfall = abs(row.net_usd)
        alerts.append(
            {
                "user_id": row.user_id,
                "month": row.month,
                "alert_type": "month_overspent",
                "category": "ALL",
                "severity": severity["month_overspent"],
                "actual_usd": row.outflow_usd,
                "limit_usd": row.income_usd,
                "variance_usd": round(row.net_usd, 2),
                "message": (
                    f"Total outflow {row.outflow_usd:,.2f} exceeded income "
                    f"{row.income_usd:,.2f} by {shortfall:,.2f}"
                ),
                "recommendation": (
                    f"Spending exceeded income by {shortfall:,.2f}. "
                    "Review discretionary categories to bring spending down."
                ),
            }
        )

    result = pd.DataFrame(alerts, columns=[c for c in ALERT_COLUMNS if c != "alert_id"])
    result = result.sort_values(["user_id", "month", "alert_type", "category"])
    result = result.reset_index(drop=True)
    result.insert(0, "alert_id", [f"ALERT{i:04d}" for i in range(1, len(result) + 1)])
    return result[ALERT_COLUMNS]
