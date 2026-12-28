PYTHON ?= python3
RUFF ?= ruff
NODE ?= node
SITE_PORT ?= 8080
JS_FILES := $(wildcard docs/*.js)

.PHONY: check lint compile js-check test data-check hygiene serve

lint:
	$(RUFF) check .

compile:
	$(PYTHON) -m compileall -q scripts sim tests

js-check:
	@for f in $(JS_FILES); do $(NODE) --check "$$f" || exit 1; done
	@echo "JS 语法检查通过"

test:
	$(PYTHON) tests/test_aoqi_gui.py
	$(PYTHON) tests/test_aoqi_op_guard.py
	$(PYTHON) tests/test_aoqi_password_exchange.py
	$(PYTHON) tests/test_aoqi_scan.py
	$(PYTHON) tests/test_aoqi_api.py
	$(PYTHON) tests/test_aoqi_source_scan.py
	$(PYTHON) tests/test_aoqi_source_pareto.py
	$(PYTHON) tests/test_aoqi_cultivation_scan.py
	$(PYTHON) tests/test_aoqi_stargod_scan.py
	$(PYTHON) tests/test_aoqi_stargod_pareto.py
	$(PYTHON) tests/test_aoqi_pet_organize.py
	$(PYTHON) tests/test_aoqi_cultivate.py
	$(PYTHON) tests/test_aoqi_cultivate_stargod.py
	$(PYTHON) tests/test_aoqi_cultivate_source.py
	$(PYTHON) tests/test_aoqi_cultivate_equipment.py
	$(PYTHON) tests/test_aoqi_cultivate_pareto.py
	$(PYTHON) tests/test_aoqi_cultivate_pareto_auto.py
	$(PYTHON) tests/test_aoqi_challenge.py
	$(PYTHON) tests/test_aoqi_challenge_strategies.py
	$(PYTHON) tests/test_aoqi_challenge_candidates.py
	$(PYTHON) tests/test_aoqi_claim_check.py
	$(PYTHON) tests/test_aoqi_pet_dict.py
	$(PYTHON) tests/test_aoqi_contract.py
	$(PYTHON) tests/test_aoqi_daily.py
	$(PYTHON) tests/test_aoqi_formation.py
	$(PYTHON) tests/test_aoqi_mail.py
	$(PYTHON) tests/test_aoqi_pet_basic.py
	$(PYTHON) tests/test_aoqi_multiform.py
	$(PYTHON) tests/test_aoqi_vipgift.py
	$(PYTHON) tests/test_aoqi_petskin.py
	$(PYTHON) tests/test_aoqi_claim_apply.py
	$(PYTHON) tests/test_aoqi_preclaim_refresh.py
	$(PYTHON) tests/test_aoqi_refresh.py
	$(PYTHON) tests/test_aoqi_activity.py
	$(PYTHON) tests/test_aoqi_activity_config.py
	$(PYTHON) tests/test_aoqi_newbietraining.py
	$(PYTHON) tests/test_aoqi_newbietraining_fallback.py
	$(PYTHON) tests/test_aoqi_newbietraining_loop.py
	$(PYTHON) tests/test_aoqi_relation.py
	$(PYTHON) tests/test_aoqi_pet_evo.py
	$(PYTHON) tests/test_aoqi_pet_move.py
	$(PYTHON) tests/test_aoqi_reback_exchange_plan.py
	$(PYTHON) tests/test_aoqi_reback_exchange_apply.py
	$(PYTHON) tests/test_aoqi_monthly_welfare.py
	$(PYTHON) tests/test_aoqi_league_shop.py
	$(PYTHON) tests/test_aoqi_honor_medal.py
	$(PYTHON) tests/test_aoqi_inventory.py
	$(PYTHON) tests/test_check_repo_hygiene.py
	$(PYTHON) tests/test_aoqi_sim_profile.py
	$(PYTHON) tests/test_export_modeled.py
	$(PYTHON) tests/test_fetch_h5_evo_config.py
	$(PYTHON) tests/test_sim.py
	$(PYTHON) tests/test_sim_models_a.py
	$(PYTHON) tests/test_sim_models_b.py
	$(PYTHON) tests/test_sim_models_c.py
	$(PYTHON) tests/test_sim_confirm.py
	$(PYTHON) tests/test_sim_replay_gate.py
	$(PYTHON) tests/test_sim_search.py

data-check:
	$(PYTHON) scripts/check_data.py
	$(PYTHON) scripts/export_modeled.py --check

hygiene:
	$(PYTHON) scripts/check_repo_hygiene.py

check: lint compile js-check data-check hygiene test

serve:
	$(PYTHON) -m http.server $(SITE_PORT) --directory docs