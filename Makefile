PYTHON ?= python3
RUFF ?= ruff
SITE_PORT ?= 8080

.PHONY: check lint compile test data-check serve

lint:
	$(RUFF) check .

compile:
	$(PYTHON) -m compileall -q scripts sim

test:
	$(PYTHON) scripts/test_aoqi_gui.py
	$(PYTHON) sim/test_sim.py

data-check:
	$(PYTHON) scripts/check_data.py
	$(PYTHON) scripts/export_modeled.py --check

check: lint compile data-check test

serve:
	$(PYTHON) -m http.server $(SITE_PORT) --directory docs