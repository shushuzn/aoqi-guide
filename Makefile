PYTHON ?= python3
RUFF ?= ruff
NODE ?= node
SITE_PORT ?= 8080
JS_FILES := $(wildcard docs/*.js)

.PHONY: check lint compile js-check test data-check serve

lint:
	$(RUFF) check .

compile:
	$(PYTHON) -m compileall -q scripts sim

js-check:
	@for f in $(JS_FILES); do $(NODE) --check "$$f" || exit 1; done
	@echo "JS 语法检查通过"

test:
	$(PYTHON) scripts/test_aoqi_gui.py
	$(PYTHON) scripts/test_aoqi_op_guard.py
	$(PYTHON) scripts/test_aoqi_scan.py
	$(PYTHON) scripts/test_aoqi_api.py
	$(PYTHON) scripts/test_aoqi_source_scan.py
	$(PYTHON) scripts/test_aoqi_source_pareto.py
	$(PYTHON) scripts/test_aoqi_cultivation_scan.py
	$(PYTHON) scripts/test_aoqi_stargod_scan.py
	$(PYTHON) scripts/test_aoqi_stargod_pareto.py
	$(PYTHON) scripts/test_aoqi_pet_organize.py
	$(PYTHON) sim/test_sim.py

data-check:
	$(PYTHON) scripts/check_data.py
	$(PYTHON) scripts/export_modeled.py --check

check: lint compile js-check data-check test

serve:
	$(PYTHON) -m http.server $(SITE_PORT) --directory docs