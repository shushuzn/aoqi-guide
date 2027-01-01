PYTHON ?= python3
RUFF ?= ruff
NODE ?= node
SITE_PORT ?= 8080
CHECK_JOBS ?= 4
JS_FILES := $(wildcard docs/*.js)
MAKEFLAGS += -j$(CHECK_JOBS)

.PHONY: check lint compile js-check test data-check hygiene docs-report serve coverage-check coverage-refresh policy-sync-check

ACTIVITY_CONFIG ?= ../.aoqi-tmp/activityconfig.json
COVERAGE_OUT ?= ../.aoqi-tmp/activity-coverage-report.json
COVERAGE_REFRESH_CONFIG ?= ../.aoqi-tmp/activityconfig.refreshed.json
ACTIVITY_URL ?= https://aoqi.100bt.com/h5/config/activity/activityconfig.json
ACTIVITY_LIVE_OUT ?= ../.aoqi-tmp/activity-live-report.json
POLICY_SYNC_OUT ?= ../.aoqi-tmp/service-policy-sync.json

lint:
	$(RUFF) check .

compile:
	$(PYTHON) -m compileall -q scripts sim tests

js-check:
	@for f in $(JS_FILES); do $(NODE) --check "$$f" || exit 1; done
	@echo "JS 语法检查通过"

TEST_FILES ?= $(sort $(wildcard tests/test_*.py))

test:
	$(PYTHON) scripts/run_tests.py $(TEST_FILES)

data-check:
	$(PYTHON) scripts/check_data.py
	$(PYTHON) scripts/export_modeled.py --check
	$(PYTHON) scripts/export_challenge_pool.py --check

hygiene:
	$(PYTHON) scripts/check_repo_hygiene.py

docs-report:
	$(PYTHON) scripts/check_repo_hygiene.py --docs-report

check: lint compile js-check data-check hygiene test

coverage-check:
	$(PYTHON) scripts/aoqi-activity-coverage.py --config "$(ACTIVITY_CONFIG)" --out "$(COVERAGE_OUT)"

coverage-refresh:
	$(PYTHON) scripts/aoqi-activity-coverage.py --config "$(COVERAGE_REFRESH_CONFIG)" --refresh-config --config-url "$(ACTIVITY_URL)" --out "$(COVERAGE_OUT)"
	$(PYTHON) scripts/aoqi-activity-live.py --report "$(COVERAGE_OUT)" --config "$(COVERAGE_REFRESH_CONFIG)" --out "$(ACTIVITY_LIVE_OUT)" $(if $(CDP),--cdp "$(CDP)",)

policy-sync-check:
	$(PYTHON) scripts/aoqi-service-policy-sync.py --out "$(POLICY_SYNC_OUT)"

serve:
	$(PYTHON) -m http.server $(SITE_PORT) --directory docs
