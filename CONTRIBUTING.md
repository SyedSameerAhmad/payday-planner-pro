# Contributing

Thanks for taking a look at Payday Planner Pro.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Before opening a pull request

```bash
make check   # ruff + pytest
```

## Guidelines

- Keep the dataset reproducible: never hand-edit files in `data/`. Change
  `scripts/generate_sample_data.py` and regenerate.
- Update `docs/data-dictionary.md` whenever a column or category changes.
- Add or adjust a test in `tests/` for any behaviour change.
- Commit messages: short imperative subject (`Add FX conversion table`).

## Data conventions

- Amounts are positive; `type` marks income vs expense.
- `Salary` is the only income category and is not a spending category.
- Never aggregate across currencies without an FX conversion.
