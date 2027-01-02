#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""神裁探秘（seasonpves4）标准接口包装。

协议：`1008_20261231_sp0` 状态、`sp1` 挑战、`sp2` 领取挂机收益、`sp3` 每周快速领取、
`sp4` 发起求助、`sp5` 盟友求助列表、`sp6` 协助盟友、`sp7` 协助记录、`sp9` 领取协助奖励、
`sp10` 联盟本塔进度。
官方配置 5 座塔各 80 层，按日期分批开放；当前阵型需全部为灵初时代。
默认只读：`info/help-list/assist-records/union-progress` 查询状态、盟友求助与协助记录，
`challenge/claim-hangup/quick-gain/request-help/claim-assist/help-member` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写前重读状态，
任意已发送写请求都回读 `sp0` 校验并区分已确认生效/已确认未生效/仍不确定。
`challenge --count N` 在同一页面会话内按当前生效阵型连续推进 N 层，失败时同阵至少刷关 10 次（`--max-fail-attempts` 不得低于 10）；
`sp1` 返回 `r=-5` 时仅回读层数为 `floor_before+1` 算成功，维持 `floor_before` 记一次可重试服务失败，其他层数变化记冲突。
不修改阵型，结果 JSON 只写仓库外。
"""
from __future__ import annotations

import os
import sys
import time  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    challenge_policy,  # noqa: E402
)

CHALLENGE_POLICY = challenge_policy
from aoqi.seasonpves4 import (  # noqa: E402,F401
    CHALLENGE_INTERVAL_MS_DEFAULT,
    CHECKPOINT_INTERVAL,
    CMD_ASSIST_RECORDS,
    CMD_CLAIM_HANGUP,
    CMD_FIGHT,
    CMD_GAIN_ASSIST_REWARDS,
    CMD_HELP_LIST,
    CMD_HELP_MEMBER,
    CMD_INFO,
    CMD_QUICK_GAIN,
    CMD_REQUEST_HELP,
    CMD_UNION_PROGRESS,
    COMMANDS,
    CST,
    DEFAULT_OUT,
    ERROR_MESSAGES,
    FLOORS_PER_TOWER,
    HANGUP_MAX_SECONDS,
    HELP_REQUEST_WEEKLY_LIMIT,
    MAX_PAGE,
    MAX_PAGES,
    OPS,
    QUICK_HOURS,
    QUICK_WEEKLY_LIMIT,
    READONLY_OPS,
    REPO,
    SAME_LINEUP_MAX_ATTEMPTS,
    TOWER_COUNT,
    TOWER_NAMES,
    TOWER_OPEN_SCHEDULE,
    _as_bool,
    _as_int,
    _challenge_win,
    _classify_action,
    _compact_response,
    _fetch_paged,
    _league_block_reason,
    _parse_formation,
    _print_assist_records,
    _print_help_list,
    _print_info,
    _print_union_progress,
    _read_live_state,
    _readback_error_text,
    _record_action,
    _require_flag_value,
    _require_int_value,
    _require_str_value,
    _strict_flag,
    _strict_nonneg_int,
    _tower_label,
    _write_and_verify,
    build_action_js,
    build_parser,
    build_plan,
    build_state_js,
    evaluate_outcome,
    next_unlock_date,
    open_floor_for_tower,
    parse_assist_records_response,
    parse_help_list_response,
    parse_info_response,
    parse_union_progress_response,
    server_date_str,
)
from aoqi.seasonpves4_cli import run_main  # noqa: E402


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return run_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
