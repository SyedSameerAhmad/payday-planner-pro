PYTHON ?= python3

.PHONY: help setup data fx eda budget test lint fmt check clean

help:  ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-8s\033[0m %s\n", $$1, $$2}'

setup:  ## Create virtualenv and install dependencies
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

data:  ## Regenerate local-currency CSVs
	$(PYTHON) scripts/generate_sample_data.py

fx: data  ## Regenerate USD data and monthly summary
	$(PYTHON) scripts/prepare_analysis_data.py

eda: fx  ## Regenerate charts and EDA report
	$(PYTHON) scripts/eda_report.py

budget: eda  ## Generate budgets, status and alerts
	$(PYTHON) scripts/generate_budgets.py
	$(PYTHON) scripts/evaluate_budgets.py

test:  ## Run the test suite
	pytest -q

lint:  ## Run the linter
	ruff check .

fmt:  ## Auto-fix lint issues and format
	ruff check --fix .
	ruff format .

check: lint test  ## Lint + test (what CI runs)

clean:  ## Remove caches
	rm -rf .pytest_cache .ruff_cache
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
