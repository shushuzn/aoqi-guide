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

test:
	$(PYTHON) scripts/run_tests.py tests/test_aoqi_gui.py \
		tests/test_aoqi_op_guard.py \
		tests/test_aoqi_password_exchange.py \
		tests/test_aoqi_scan.py \
		tests/test_aoqi_api.py \
		tests/test_aoqi_session.py \
		tests/test_aoqi_source_scan.py \
		tests/test_aoqi_source_pareto.py \
		tests/test_aoqi_cultivation_scan.py \
		tests/test_aoqi_stargod_scan.py \
		tests/test_aoqi_stargod_pareto.py \
		tests/test_aoqi_pet_organize.py \
		tests/test_aoqi_cultivate.py \
		tests/test_aoqi_cultivate_stargod.py \
		tests/test_aoqi_cultivate_source.py \
		tests/test_aoqi_cultivate_equipment.py \
		tests/test_aoqi_cultivate_pareto.py \
		tests/test_aoqi_cultivate_pareto_auto.py \
		tests/test_aoqi_cultivation_policy.py \
		tests/test_aoqi_cultivate_unload.py \
		tests/test_aoqi_challenge.py \
		tests/test_aoqi_challenge_policy.py \
		tests/test_aoqi_compliance_guard.py \
		tests/test_aoqi_challenge_strategies.py \
		tests/test_aoqi_lineup_audit.py \
		tests/test_aoqi_challenge_candidates.py \
		tests/test_aoqi_challenge_bridge.py \
		tests/test_challenge_picker.py \
		tests/test_aoqi_claim_check.py \
		tests/test_aoqi_pet_dict.py \
		tests/test_aoqi_contract.py \
		tests/test_aoqi_daily.py \
		tests/test_aoqi_urc.py \
		tests/test_aoqi_diamond_task.py \
		tests/test_aoqi_formation.py \
		tests/test_aoqi_qualifying.py \
		tests/test_aoqi_arena.py \
		tests/test_aoqi_mail.py \
		tests/test_aoqi_pet_basic.py \
		tests/test_aoqi_multiform.py \
		tests/test_aoqi_vipgift.py \
		tests/test_aoqi_vipdiamond_events.py \
		tests/test_aoqi_petskin.py \
		tests/test_aoqi_claim_apply.py \
		tests/test_aoqi_preclaim_refresh.py \
		tests/test_aoqi_write_utils.py \
		tests/test_aoqi_refresh.py \
		tests/test_aoqi_activity.py \
		tests/test_aoqi_activity_config.py \
		tests/test_aoqi_activity_extended.py \
		tests/test_aoqi_activity_coverage.py \
		tests/test_aoqi_activity_live.py \
		tests/test_aoqi_lingchu_challenge.py \
		tests/test_aoqi_service_content.py \
		tests/test_aoqi_service_policy_sync.py \
		tests/test_aoqi_eternalbattlefield.py \
		tests/test_aoqi_next_step.py \
		tests/test_aoqi_eternalbattlefield_shop.py \
		tests/test_aoqi_longtingxunli.py \
		tests/test_aoqi_ss4_tree.py \
		tests/test_aoqi_s4_shop.py \
		tests/test_aoqi_seasonpves4.py \
		tests/test_aoqi_newbietraining.py \
		tests/test_aoqi_newbietraining_fallback.py \
		tests/test_aoqi_newbietraining_fallback_cli.py \
		tests/test_aoqi_newbietraining_loop.py \
		tests/test_aoqi_lingchuwen.py  \
		tests/test_aoqi_lingchuzhengli.py \
		tests/test_aoqi_local_confirm_gate.py\
		tests/test_aoqi_lingchuwen_loop.py \
		tests/test_aoqi_relation.py \
		tests/test_aoqi_pet_evo.py \
		tests/test_aoqi_pet_move.py \
		tests/test_aoqi_reback_exchange_plan.py \
		tests/test_aoqi_reback_exchange_apply.py \
		tests/test_aoqi_pet_acquire_utils.py \
		tests/test_aoqi_monthly_welfare.py \
		tests/test_aoqi_league_shop.py \
		tests/test_aoqi_exchange_policy.py \
		tests/test_aoqi_qualifying_shop.py \
		tests/test_aoqi_stargod_exchange.py \
		tests/test_aoqi_stargod_hunt.py \
		tests/test_aoqi_honor_medal.py \
		tests/test_aoqi_inventory.py \
		tests/test_check_repo_hygiene.py \
		tests/test_aoqi_sim_profile.py \
		tests/test_export_modeled.py \
		tests/test_archive_scripts.py \
		tests/test_fetch_h5_evo_config.py \
		tests/test_sim.py \
		tests/test_sim_solve.py \
		tests/test_sim_solve_own_file.py \
		tests/test_sim_models_a.py \
		tests/test_sim_models_b.py \
		tests/test_sim_models_c.py \
		tests/test_sim_all_attr.py \
		tests/test_sim_confirm.py \
		tests/test_sim_replay_gate.py \
		tests/test_sim_search.py \
		tests/test_owned_model_gate.py \
		tests/test_spirits_weekly_sync.py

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
