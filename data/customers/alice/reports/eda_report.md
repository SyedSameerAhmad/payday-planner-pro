# Week 2 EDA report

- Transactions: 41 (USD-normalized)
- User-months: 3
- Total expense spend: $10,413.55
- Total savings: $1,844.50

## Spend by category (USD)

| Category | Total USD | Share of spend |
|---|---:|---:|
| Rent | 7,380.88 | 70.9% |
| Food | 1,735.48 | 16.7% |
| Utilities | 756.65 | 7.3% |
| Shopping | 213.45 | 2.0% |
| Transport | 185.41 | 1.8% |
| Entertainment | 141.68 | 1.4% |

## Highest rent burden (avg % of income)

- C001: 44.4%

## Overspent user-months

| User | Month | Income USD | Outflow USD | Net USD |
|---|---|---:|---:|---:|

## Method

Amounts converted from local currency to USD using monthly averages of ECB daily reference rates (`data/fx_rates.csv`). Savings is excluded from spend and tracked separately. Overspent means spend + savings exceeded that month's income.
