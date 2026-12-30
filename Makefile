PYTHON ?= python3
CUSTOMER ?= demo
CURRENCY ?=

.PHONY: help setup data fx eda budget spreadsheet customer list-customers serve test lint fmt check clean

help:  ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup:  ## Create virtualenv and install dependencies
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

data:  ## Regenerate local-currency CSVs (demo workspace only)
	$(PYTHON) scripts/generate_sample_data.py --customer demo

fx: data  ## Regenerate USD data and monthly summary for $(CUSTOMER)
	$(PYTHON) scripts/prepare_analysis_data.py --customer $(CUSTOMER)

eda: fx  ## Regenerate charts and EDA report for $(CUSTOMER)
	$(PYTHON) scripts/eda_report.py --customer $(CUSTOMER)

budget: eda  ## Generate budgets, status and alerts for $(CUSTOMER)
	$(PYTHON) scripts/generate_budgets.py --customer $(CUSTOMER)
	$(PYTHON) scripts/evaluate_budgets.py --customer $(CUSTOMER)

spreadsheet: budget  ## Export the customer-facing Excel workbook
	$(PYTHON) scripts/export_customer_spreadsheet.py --customer $(CUSTOMER) $(if $(CURRENCY),--currency $(CURRENCY),)

customer: spreadsheet  ## Full isolated pipeline for CUSTOMER=<id>

list-customers:  ## List complete customer workspaces
	PYTHONPATH=src $(PYTHON) -c "from payday.workspace import list_customers; print('\n'.join(list_customers()))"

serve:  ## Run the customer web app locally at http://127.0.0.1:8000
	$(PYTHON) -m uvicorn web.app:app --reload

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
