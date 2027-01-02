#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全民挑战·温（lingchuwen，活动 5955）标准接口包装。

只读默认：`--op info` 查询活动状态；`--op fight/restart` 只生成预览计划，不发送写请求。
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动重新读取 `1019_0` 做回读校验。
结果 JSON 默认写到仓库外持久目录（`../aoqi-lingchuwen-artifacts/aoqi-lingchuwen.json`）。
"""
from __future__ import annotations

import os
from typing import Any

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import _bootstrap  # noqa: E402,F401

from aoqi.cli.lingchuwen_cli import (  # noqa: E402
    enemy_units_for_calibration as _cli_enemy_units_for_calibration,
)
from aoqi.cli.lingchuwen_cli import (
    run_calibrate as _cli_run_calibrate,
)
from aoqi.cli.lingchuwen_cli import (
    run_main,
)
from aoqi.core import api_client  # noqa: E402
from aoqi.core import owned_contracts as OWNED_CONTRACTS  # noqa: E402,F401
from aoqi.newbie import newbietraining_fallback as NEWBIE_FALLBACK  # noqa: E402
from aoqi.newbie.lingchuwen import (  # noqa: E402,F401
    _STREAM_STDERR_LOCK,
    ACTIVITY_ID,
    ACTIVITY_POLICY,
    CMD_FIGHT,
    CMD_INFO,
    CMD_RESTART,
    COMMANDS,
    DAILY_WINS,
    DATA_DIR,
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUT,
    DEFAULT_OWN_FILE,
    DEFAULT_OWNED_FILE,
    DEFAULT_PANEL_FILE,
    HERE,
    NORMAL_RULE_SIDS,
    NORMAL_RULES,
    NORMAL_STAGE_TEAMS,
    NORMAL_TOTAL,
    PANEL_KEYS,
    PET_NAME,
    PET_RACE_ID,
    REPO,
    RESET_GOLD,
    _active_own_contracts_from_br,
    _kill_process_group,
    _model_playable,
    _read_command_payload,
    _read_json_strict,
    _run_json_command,
    _run_json_command_streaming,
    _sha256_file,
    _sim_profile_flags_cli,
    _sim_solver_digest,
    _stage_contract_pairs,
    affix_info,
    build_action_js,
    build_confirm_command,
    build_parser,
    build_plan,
    build_prepare_confirm_summary,
    build_prepare_guard,
    build_solve_command,
    build_state_js,
    choose_best_solve_candidate,
    classify_prepare_failure,
    describe_plan,
    enemy_slots_from_team_config,
    evaluate_outcome,
    grid_to_ps_index,
    lineup_to_ps,
    load_owned_contracts_module,
    load_pool_sids,
    load_prepare_state,
    missing_panel_sids,
    normalize_stage,
    panel_refresh_command,
    parse_info_response,
    parse_prepare_battle_seeds,
    prepare_solve_cache_key,
    prepare_solve_tasks,
    resolve_sim_profile,
    run_prepare,
    solve_command_timeout,
    solve_payload_cacheable,
    solve_rank_key,
    valid_summon_pairs,
)
from aoqi.tools import affix as AFFIX  # noqa: E402,F401


def load_api_module():
    return api_client


def load_fallback_module():
    return NEWBIE_FALLBACK


def enemy_units_for_calibration(stage: dict[str, Any], log_obs: dict[str, Any], models_dir: str):
    return _cli_enemy_units_for_calibration(stage, log_obs, models_dir, load_fallback=load_fallback_module)


def run_calibrate(args, result: dict[str, Any], timings: dict[str, float]) -> None:
    _cli_run_calibrate(args, result, timings, load_fallback=load_fallback_module)


def main(argv: list[str] | None = None) -> int:
    return run_main(argv, load_api=load_api_module, load_fallback=load_fallback_module)


if __name__ == "__main__":
    raise SystemExit(main())
