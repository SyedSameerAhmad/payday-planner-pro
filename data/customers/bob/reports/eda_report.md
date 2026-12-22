# Week 2 EDA report

- Transactions: 41 (USD-normalized)
- User-months: 3
- Total expense spend: $7,691.15
- Total savings: $2,582.18

## Spend by category (USD)

| Category | Total USD | Share of spend |
|---|---:|---:|
| Rent | 4,963.44 | 64.5% |
| Food | 1,561.53 | 20.3% |
| Utilities | 680.42 | 8.8% |
| Shopping | 191.93 | 2.5% |
| Transport | 166.26 | 2.2% |
| Entertainment | 127.57 | 1.7% |

## Highest rent burden (avg % of income)

- C001: 36.0%

## Overspent user-months

| User | Month | Income USD | Outflow USD | Net USD |
|---|---|---:|---:|---:|

## Method

Amounts converted from local currency to USD using monthly averages of ECB daily reference rates (`data/fx_rates.csv`). Savings is excluded from spend and tracked separately. Overspent means spend + savings exceeded that month's income.
