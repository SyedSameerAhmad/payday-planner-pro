"""Exploratory data analysis for the USD-normalized sample dataset.

Run with:  python3 scripts/eda_report.py

Writes charts and a text report to reports/. Uses a headless matplotlib
backend so it works in CI as well as locally.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from payday.workspace import resolve_workspace  # noqa: E402

# Pointed at the active customer workspace by main().
DATA = ROOT / "data"
REPORTS = ROOT / "reports"

EXPENSE_CATEGORIES = [
    "Rent",
    "Food",
    "Utilities",
    "Transport",
    "Shopping",
    "Entertainment",
]
COLORS = {
    "Rent": "#4c72b0",
    "Food": "#dd8452",
    "Utilities": "#55a868",
    "Transport": "#c44e52",
    "Shopping": "#8172b3",
    "Entertainment": "#937860",
}


def load_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    summary = pd.read_csv(DATA / "monthly_summary.csv", dtype={"month": str})
    tx = pd.read_csv(DATA / "transactions_usd.csv", parse_dates=["date"])
    return summary, tx


def chart_spend_by_category(tx: pd.DataFrame) -> None:
    monthly = (
        tx[tx["category"].isin(EXPENSE_CATEGORIES)]
        .groupby(["month", "category"])["amount_usd"]
        .sum()
        .unstack(fill_value=0.0)
        .reindex(columns=EXPENSE_CATEGORIES, fill_value=0.0)
    )
    ax = monthly.plot(
        kind="bar",
        stacked=True,
        color=[COLORS[c] for c in EXPENSE_CATEGORIES],
        figsize=(9, 5),
    )
    ax.set_title("Monthly expense spend (all users, USD)")
    ax.set_xlabel("Month")
    ax.set_ylabel("USD")
    ax.legend(title="Category", bbox_to_anchor=(1.01, 1), loc="upper left")
    ax.figure.tight_layout()
    ax.figure.savefig(REPORTS / "monthly_spend_by_category_usd.png", dpi=150)
    plt.close(ax.figure)


def chart_spend_by_country(tx: pd.DataFrame) -> None:
    users = pd.read_csv(DATA / "users.csv")
    spend = tx[tx["category"].isin(EXPENSE_CATEGORIES)].merge(
        users[["user_id", "country"]], on="user_id"
    )
    totals = spend.groupby("country")["amount_usd"].sum().sort_values(ascending=False)
    ax = totals.plot(kind="barh", color="#4c72b0", figsize=(8, 4))
    ax.set_title("Total expense spend by country (USD, 3 months)")
    ax.set_xlabel("USD")
    ax.invert_yaxis()
    ax.figure.tight_layout()
    ax.figure.savefig(REPORTS / "spend_by_country_usd.png", dpi=150)
    plt.close(ax.figure)


def chart_rent_burden(summary: pd.DataFrame) -> None:
    burden = summary.groupby("user_id")["rent_pct_of_income"].mean().sort_values()
    colors = ["#c44e52" if v > 40 else "#4c72b0" for v in burden]
    ax = burden.plot(kind="barh", color=colors, figsize=(8, 5))
    ax.set_title("Average rent as % of income (red = above 40%)")
    ax.set_xlabel("% of monthly income")
    ax.axvline(30, color="grey", linestyle="--", linewidth=1, label="30% guideline")
    ax.legend()
    ax.figure.tight_layout()
    ax.figure.savefig(REPORTS / "rent_to_income_by_user.png", dpi=150)
    plt.close(ax.figure)


def chart_net_by_user_month(summary: pd.DataFrame) -> None:
    grid = summary.pivot(index="user_id", columns="month", values="net_usd")
    fig, ax = plt.subplots(figsize=(7, 7))
    image = ax.imshow(grid, cmap="RdYlGn", aspect="auto", vmin=-2500, vmax=2500)
    ax.set_xticks(range(len(grid.columns)), grid.columns)
    ax.set_yticks(range(len(grid.index)), grid.index)
    for row in range(len(grid.index)):
        for col in range(len(grid.columns)):
            value = grid.iloc[row, col]
            ax.text(
                col,
                row,
                f"{value:,.0f}",
                ha="center",
                va="center",
                fontsize=8,
                color="black" if -1500 < value < 1500 else "white",
            )
    ax.set_title("Net income minus outflow by user and month (USD)")
    fig.colorbar(image, ax=ax, label="USD")
    fig.tight_layout()
    fig.savefig(REPORTS / "net_by_user_month.png", dpi=150)
    plt.close(fig)


def chart_savings_rate(summary: pd.DataFrame) -> None:
    rates = summary.groupby("user_id")["savings_rate_pct"].mean()
    ax = rates.plot(kind="bar", color="#55a868", figsize=(9, 4))
    ax.set_title("Average savings rate by user (% of income)")
    ax.set_ylabel("% of income")
    ax.axhline(20, color="grey", linestyle="--", linewidth=1, label="20% goal")
    ax.legend()
    ax.figure.tight_layout()
    ax.figure.savefig(REPORTS / "savings_rate_by_user.png", dpi=150)
    plt.close(ax.figure)


def write_text_report(summary: pd.DataFrame, tx: pd.DataFrame) -> None:
    expense = tx[tx["category"].isin(EXPENSE_CATEGORIES)]
    by_category = (
        expense.groupby("category")["amount_usd"].sum().sort_values(ascending=False).round(2)
    )
    overspent = summary[summary["overspent"]]
    rent_high = summary.groupby("user_id")["rent_pct_of_income"].mean().nlargest(3)

    lines = [
        "# Week 2 EDA report",
        "",
        f"- Transactions: {len(tx):,} (USD-normalized)",
        f"- User-months: {len(summary)}",
        f"- Total expense spend: ${expense['amount_usd'].sum():,.2f}",
        f"- Total savings: ${tx[tx['category'] == 'Savings']['amount_usd'].sum():,.2f}",
        "",
        "## Spend by category (USD)",
        "",
        "| Category | Total USD | Share of spend |",
        "|---|---:|---:|",
    ]
    total = by_category.sum()
    for category, amount in by_category.items():
        lines.append(f"| {category} | {amount:,.2f} | {amount / total:.1%} |")

    lines += [
        "",
        "## Highest rent burden (avg % of income)",
        "",
    ]
    for user, pct in rent_high.items():
        lines.append(f"- {user}: {pct:.1f}%")

    lines += [
        "",
        "## Overspent user-months",
        "",
        "| User | Month | Income USD | Outflow USD | Net USD |",
        "|---|---|---:|---:|---:|",
    ]
    for _, row in overspent.iterrows():
        lines.append(
            f"| {row['user_id']} | {row['month']} | {row['income_usd']:,.2f} | "
            f"{row['outflow_usd']:,.2f} | {row['net_usd']:,.2f} |"
        )

    lines += [
        "",
        "## Method",
        "",
        "Amounts converted from local currency to USD using monthly averages of "
        "ECB daily reference rates (`data/fx_rates.csv`). Savings is excluded "
        "from spend and tracked separately. Overspent means spend + savings "
        "exceeded that month's income.",
        "",
    ]
    (REPORTS / "eda_report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    global DATA, REPORTS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", default="demo", help="customer workspace id")
    args = parser.parse_args()
    workspace = resolve_workspace(args.customer)
    DATA = workspace.root
    REPORTS = workspace.root / "reports"
    REPORTS.mkdir(parents=True, exist_ok=True)
    summary, tx = load_tables()

    chart_spend_by_category(tx)
    chart_spend_by_country(tx)
    chart_rent_burden(summary)
    chart_net_by_user_month(summary)
    chart_savings_rate(summary)
    write_text_report(summary, tx)

    print("charts written to reports/:")
    for path in sorted(REPORTS.glob("*.png")):
        print(f"  {path.name}")
    print("report: reports/eda_report.md")


if __name__ == "__main__":
    main()
