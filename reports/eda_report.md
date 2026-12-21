# Week 2 EDA report

- Transactions: 507 (USD-normalized)
- User-months: 36
- Total expense spend: $99,273.30
- Total savings: $24,932.97

## Spend by category (USD)

| Category | Total USD | Share of spend |
|---|---:|---:|
| Rent | 57,605.58 | 58.0% |
| Food | 19,498.59 | 19.6% |
| Utilities | 8,251.93 | 8.3% |
| Shopping | 5,411.45 | 5.5% |
| Transport | 4,475.96 | 4.5% |
| Entertainment | 4,029.79 | 4.1% |

## Highest rent burden (avg % of income)

- U012: 44.6%
- U005: 43.9%
- U004: 41.6%

## Overspent user-months

| User | Month | Income USD | Outflow USD | Net USD |
|---|---|---:|---:|---:|
| U004 | 2026-10 | 3,437.02 | 5,406.59 | -1,969.57 |
| U006 | 2026-11 | 2,754.58 | 4,412.62 | -1,658.04 |
| U009 | 2026-09 | 4,221.54 | 6,481.14 | -2,259.60 |

## Method

Amounts converted from local currency to USD using monthly averages of ECB daily reference rates (`data/fx_rates.csv`). Savings is excluded from spend and tracked separately. Overspent means spend + savings exceeded that month's income.
