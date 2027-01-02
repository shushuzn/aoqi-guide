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

import datetime as dt
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    challenge_policy,  # noqa: E402
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402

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


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    wu = WRITE_UTILS
    if args.repeat and args.op != "challenge":
        print("错误：--repeat 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.uid is not None and args.op != "help-member":
        print("错误：--uid 仅适用于 --op help-member", file=sys.stderr)
        return 2
    if args.floor is not None and args.op != "help-member":
        print("错误：--floor 仅适用于 --op help-member", file=sys.stderr)
        return 2
    if args.allow_overwrite_hangup and args.op != "quick-gain":
        print("错误：--allow-overwrite-hangup 仅适用于 --op quick-gain", file=sys.stderr)
        return 2
    if args.use_system_training and args.op != "challenge":
        print("错误：--use-system-training 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.tower is not None and args.op not in ("challenge", "request-help", "help-member", "union-progress"):
        print("错误：--tower 不适用于 --op " + args.op, file=sys.stderr)
        return 2
    if args.count != 1 and args.op not in ("quick-gain", "challenge"):
        print("错误：--count 仅适用于 --op challenge 或 --op quick-gain", file=sys.stderr)
        return 2
    if args.page != 0 and args.op not in ("help-list", "assist-records"):
        print("错误：--page 仅适用于 --op help-list 或 --op assist-records", file=sys.stderr)
        return 2
    if args.max_fail_attempts != SAME_LINEUP_MAX_ATTEMPTS and args.op != "challenge":
        print("错误：--max-fail-attempts 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.attempt_ledger and args.op != "challenge":
        print("错误：--attempt-ledger 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.apply and args.op in READONLY_OPS:
        print(f"提示：--op {args.op} 是只读查询，--apply 已忽略。", file=sys.stderr)
        args.apply = False
    if args.op in ("help-list", "assist-records", "union-progress") and args.offline:
        print(f"错误：--op {args.op} 需要在线读取，不能使用 --offline", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.count < 1 or args.count > 20:
        print("错误：--count 必须在 1..20 之间", file=sys.stderr)
        return 2
    lineup_error = CHALLENGE_POLICY.validate_same_lineup_tries(
        args.max_fail_attempts, flag="--max-fail-attempts", maximum=CHALLENGE_POLICY.SAME_LINEUP_MAX_TRIES,
    )
    if lineup_error:
        print(lineup_error, file=sys.stderr)
        return 2
    if args.challenge_interval_ms != CHALLENGE_INTERVAL_MS_DEFAULT and args.op != "challenge":
        print("错误：--challenge-interval-ms 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.challenge_interval_ms < 0 or args.challenge_interval_ms > 60000:
        print("错误：--challenge-interval-ms 必须在 0..60000 之间", file=sys.stderr)
        return 2
    if args.page < 0 or args.page > MAX_PAGE:
        print(f"错误：--page 必须在 0..{MAX_PAGE} 之间", file=sys.stderr)
        return 2
    if args.tower is not None and (args.tower < 0 or args.tower >= TOWER_COUNT):
        print(f"错误：--tower 必须在 0..{TOWER_COUNT - 1} 之间", file=sys.stderr)
        return 2
    if args.uid is not None and args.uid <= 0:
        print("错误：--uid 必须为正整数", file=sys.stderr)
        return 2
    if args.floor is not None and (args.floor < 1 or args.floor > FLOORS_PER_TOWER):
        print(f"错误：--floor 必须在 1..{FLOORS_PER_TOWER} 之间", file=sys.stderr)
        return 2
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    if args.all_pages and args.op not in ("help-list", "assist-records"):
        print("错误：--all-pages 仅支持 --op help-list 或 --op assist-records", file=sys.stderr)
        return 2
    local_confirm_summary: dict[str, Any] = {}
    if args.op == "challenge" and args.apply:
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, local_confirm_summary = wu.validate_local_confirm_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
        ledger_path = ""
        if args.op == "challenge":
            ledger_path = args.attempt_ledger or os.path.join(
                os.path.dirname(os.path.abspath(out_path)), ".aoqi-challenge-attempts.json",
            )
            ledger_path = wu.assert_outside_repo(ledger_path, label="挑战尝试台账", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-seasonpves4/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "localConfirm": local_confirm_summary,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "readbackError": None,
        "writeEvalError": None,
        "errors": [],
    }

    client = None
    rounds_verified_by_readback: bool | None = None

    def record_round_verification(outcome: dict[str, Any]) -> None:
        nonlocal rounds_verified_by_readback
        # 已确认未生效且无错误的常规战斗失败/重试尝试不计入最终回读聚合；
        # 已生效、未确认或带错误的轮次仍按 AND 聚合。
        if (outcome.get("verified") is True
                and outcome.get("resolution") == "confirmed_no_effect"
                and not outcome.get("errors")):
            return
        round_verified = bool(outcome.get("verifiedByReadback"))
        rounds_verified_by_readback = (
            round_verified if rounds_verified_by_readback is None
            else bool(rounds_verified_by_readback and round_verified)
        )

    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            if isinstance(raw_state, dict) and isinstance(raw_state.get("response"), dict):
                merged_state = dict(raw_state["response"])
                for key in ("serverNow", "formation", "userId", "leagueId"):
                    if key in raw_state and key not in merged_state:
                        merged_state[key] = raw_state[key]
                raw_state = merged_state
            state = parse_info_response(raw_state)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=11,
            )
            t0 = time.time()
            client.connect()
            client.__enter__()
            timings["connectSec"] = round(time.time() - t0, 2)
            t0 = time.time()
            state = _read_live_state(client, args.wait_ms)
            timings["stateBeforeSec"] = round(time.time() - t0, 2)

        result["stateBefore"] = state
        plan = build_plan(
            args.op, state, tower=args.tower, use_system_training=bool(args.use_system_training),
            page=args.page, allow_overwrite_hangup=bool(args.allow_overwrite_hangup),
            uid=args.uid, repeat=bool(args.repeat),
            help_floor=args.floor if args.op == "help-member" else None,
        )
        result["plan"] = plan
        result["command"] = (plan.get("request") or {}).get("cmd") or COMMANDS[args.op]

        if args.op == "info":
            result["ok"] = True
            result["summary"] = state
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif args.op in ("help-list", "assist-records"):
            if client is None:
                raise RuntimeError(f"{args.op} 需要在线读取")
            summary = _fetch_paged(client, state, args.op, args)
            if args.op == "help-list":
                result["helpList"] = summary
            else:
                result["assistRecords"] = summary
            result["ok"] = True
            result["summary"] = summary
        elif args.op == "union-progress":
            if client is None:
                raise RuntimeError("union-progress 需要在线读取")
            req = plan["request"]
            resp = client.eval(build_action_js(
                req["cmd"], req["payload"], args.wait_ms, generate_ci=False,
            ))
            parsed = parse_union_progress_response(resp)
            result["unionProgress"] = parsed
            result["ok"] = True
            result["summary"] = parsed
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            if args.op in ("claim-hangup", "quick-gain", "request-help", "claim-assist", "help-member"):
                current = state
                iterations: list[dict[str, Any]] = []
                max_iters = int(args.count) if args.op == "quick-gain" else 1
                for idx in range(max_iters):
                    cur_plan = build_plan(
                        args.op, current,
                        tower=args.tower if args.op in ("request-help", "help-member") else None,
                        allow_overwrite_hangup=bool(args.allow_overwrite_hangup),
                        uid=args.uid,
                        help_floor=args.floor if args.op == "help-member" else None,
                    )
                    if not cur_plan.get("allowed"):
                        if idx == 0:
                            result["blocked"] = True
                            result["ok"] = True
                            result["summary"] = {"blockedReasons": cur_plan.get("blockedReasons") or []}
                            break
                        result["stopReason"] = "；".join(cur_plan.get("blockedReasons") or [])
                        break
                    result["plan"] = cur_plan
                    before = current
                    resp, after, outcome = _write_and_verify(client, result, args.op, cur_plan, before, args)
                    record_round_verification(outcome)
                    entry = {
                        "index": idx,
                        "ok": bool(outcome.get("verified") and not outcome.get("errors")),
                        "win": None,
                        "elapsedSec": outcome.get("elapsedSec"),
                        "resolution": outcome.get("resolution"),
                    }
                    for key in ("coinsBefore", "coinsAfter", "quickWeeklyRemainingBefore",
                                "quickWeeklyRemainingAfter", "requestRemainingBefore",
                                "requestRemainingAfter", "helpRemainingBefore",
                                "helpRemainingAfter", "hasAssistRewardBefore",
                                "hasAssistRewardAfter", "uid", "ti", "floor",
                                "serverCode", "serverDollar"):
                        if key in outcome:
                            entry[key] = outcome[key]
                    entry["errors"] = list(outcome.get("errors") or [])
                    iterations.append(entry)
                    result["errors"].extend(entry["errors"])
                    if result["errors"] or after is None:
                        result["verified"] = False
                        break
                    current = after
                    result["verified"] = bool(outcome.get("verified"))
                    result["applied"] = True
                    if args.op != "quick-gain":
                        break
                    if idx + 1 < max_iters and int(current.get("quickWeeklyRemaining") or 0) <= 0:
                        result["stopReason"] = "本周快速领取次数已用完"
                        break
                result["iterations"] = iterations
                if result.get("blocked"):
                    pass
                elif result["errors"]:
                    result["ok"] = False
                else:
                    result["ok"] = bool(result.get("applied") and result.get("verified", True))
                if result.get("applied"):
                    result["summary"] = {
                        "applied": True,
                        "iterations": iterations,
                        "stateAfter": result.get("stateAfter"),
                    }
            elif args.op == "challenge":
                current = state
                cleared: list[dict[str, Any]] = []
                repeated: list[dict[str, Any]] = []
                attempts_log: list[dict[str, Any]] = []
                failed_floor = None
                stop_reason = None
                state_after_confirmed = True
                result["verified"] = False
                max_floors = int(args.count)
                max_attempts = CHALLENGE_POLICY.require_same_lineup_tries(
                    args.max_fail_attempts, flag="--max-fail-attempts",
                    maximum=CHALLENGE_POLICY.SAME_LINEUP_MAX_TRIES,
                )
                lineup_key = CHALLENGE_POLICY.challenge_lineup_key(state.get("formation"))
                attempt_ledger = CHALLENGE_POLICY.load_attempt_ledger(ledger_path)
                while (len(repeated) if args.repeat else len(cleared)) < max_floors:
                    cur_plan = build_plan(
                        "challenge", current, tower=args.tower,
                        use_system_training=bool(args.use_system_training),
                        repeat=bool(args.repeat),
                    )
                    if not cur_plan.get("allowed"):
                        if not cleared and not attempts_log:
                            result["blocked"] = True
                            result["ok"] = True
                            result["summary"] = {"blockedReasons": cur_plan.get("blockedReasons") or []}
                        else:
                            stop_reason = "；".join(cur_plan.get("blockedReasons") or [])
                        break
                    result["plan"] = cur_plan
                    tower_id = int(cur_plan["towerId"])
                    target_floor = int(cur_plan["targetFloor"])
                    repeat_challenge = bool(cur_plan.get("repeatChallenge"))
                    exhausted = CHALLENGE_POLICY.find_exhausted_lineup(
                        attempt_ledger, activity="seasonpves4", tower_id=tower_id,
                        floor=target_floor, lineup_key=lineup_key,
                    )
                    if exhausted and not repeat_challenge:
                        reason = (
                            f"{cur_plan['towerName']}第{target_floor}层该阵容已验证不可行"
                            f"（此前同阵刷满 {exhausted.get('attempts')} 次仍失败），禁止原样重复尝试；"
                            "请更换未验证阵容，或先只读查询官方通用挑战攻略再回退/校准/求解"
                        )
                        if not cleared and not attempts_log:
                            result["blocked"] = True
                            result["ok"] = True
                            result["summary"] = {"blockedReasons": [reason], "exhaustedLineup": exhausted}
                        else:
                            stop_reason = reason
                        break
                    before = current
                    floor_cleared = False
                    for attempt in range(1, max_attempts + 1):
                        if attempts_log and args.challenge_interval_ms > 0:
                            time.sleep(args.challenge_interval_ms / 1000.0)
                        resp, after, outcome = _write_and_verify(
                            client, result, "challenge", cur_plan, before, args,
                        )
                        record_round_verification(outcome)
                        floor_before_entry = int(before["floors"][tower_id])
                        floor_after_entry = (
                            int(after["floors"][tower_id]) if after is not None else None
                        )
                        if repeat_challenge:
                            attempt_ok = bool(
                                outcome.get("verified") and not outcome.get("errors")
                                and not outcome.get("serviceFailure")
                                and outcome.get("win")
                                and outcome.get("resolution") == "confirmed_effect"
                            )
                        else:
                            attempt_ok = bool(
                                outcome.get("verified") and not outcome.get("errors")
                                and not outcome.get("serviceFailure")
                                and outcome.get("win")
                                and floor_after_entry == floor_before_entry + 1
                            )
                        entry = {
                            "towerId": tower_id,
                            "towerName": cur_plan["towerName"],
                            "floor": target_floor,
                            "attempt": attempt,
                            "repeatChallenge": repeat_challenge,
                            "ok": attempt_ok,
                            "win": outcome.get("win"),
                            "floorBefore": floor_before_entry,
                            "floorAfter": floor_after_entry,
                            "elapsedSec": outcome.get("elapsedSec"),
                            "resolution": outcome.get("resolution"),
                            "serviceFailure": bool(outcome.get("serviceFailure")),
                            "retryableFailure": bool(outcome.get("retryableFailure")),
                            "serverCode": outcome.get("serverCode"),
                            "serverDollar": outcome.get("serverDollar"),
                            "errors": list(outcome.get("errors") or []),
                        }
                        attempts_log.append(entry)
                        result["errors"].extend(entry["errors"])
                        if after is None:
                            state_after_confirmed = False
                        else:
                            state_after_confirmed = True
                        if entry["errors"]:
                            result["verified"] = False
                            if isinstance(resp, dict) and resp.get("br") is not None:
                                result["lastFailureResponse"] = resp
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层执行异常"
                            break
                        if after is None:
                            result["verified"] = False
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层写后回读失败"
                            break
                        result["applied"] = True
                        if (repeat_challenge and entry["win"]
                                and entry["resolution"] == "confirmed_effect"):
                            repeated.append({
                                "towerId": tower_id,
                                "towerName": cur_plan["towerName"],
                                "floor": target_floor,
                                "attempts": attempt,
                                "elapsedSec": entry["elapsedSec"],
                            })
                            current = after
                            floor_cleared = True
                            print(
                                f"[{dt.datetime.now().strftime('%H:%M:%S')}] 重复挑战胜利 "
                                f"{cur_plan['towerName']} 第{target_floor}层"
                                f"（第{attempt}次，耗时 {entry['elapsedSec']}s，层数保持 "
                                f"{after['floors'][tower_id]}/{after['towers'][tower_id]['openFloor']}）",
                                flush=True,
                            )
                            break
                        if (not repeat_challenge and entry["win"]
                                and entry["floorAfter"] > entry["floorBefore"]):
                            cleared.append({
                                "towerId": tower_id,
                                "towerName": cur_plan["towerName"],
                                "floor": target_floor,
                                "attempts": attempt,
                                "elapsedSec": entry["elapsedSec"],
                            })
                            current = after
                            floor_cleared = True
                            print(
                                f"[{dt.datetime.now().strftime('%H:%M:%S')}] 通关 {cur_plan['towerName']} "
                                f"第{target_floor}层（第{attempt}次，耗时 {entry['elapsedSec']}s，"
                                f"当前进度 {after['floors'][tower_id]}/{after['towers'][tower_id]['openFloor']}）",
                                flush=True,
                            )
                            break
                        if entry["win"] and not repeat_challenge:
                            result["verified"] = False
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层层数未推进"
                            break
                        if entry["serviceFailure"]:
                            print(
                                f"[{dt.datetime.now().strftime('%H:%M:%S')}] 战斗服务失败 "
                                f"{cur_plan['towerName']} 第{target_floor}层 "
                                f"第{attempt}/{max_attempts}次（耗时 {entry['elapsedSec']}s，回读层数未推进，继续尝试）",
                                flush=True,
                            )
                            current = after
                            continue
                        print(
                            f"[{dt.datetime.now().strftime('%H:%M:%S')}] 失败 {cur_plan['towerName']} "
                            f"第{target_floor}层 第{attempt}/{max_attempts}次（耗时 {entry['elapsedSec']}s）",
                            flush=True,
                        )
                        current = after
                        if isinstance(resp, dict) and resp.get("br") is not None:
                            result["lastFailureResponse"] = resp
                    if result["errors"] or not floor_cleared:
                        if not result["errors"] and not floor_cleared:
                            failed_floor = {
                                "towerId": tower_id,
                                "towerName": cur_plan["towerName"],
                                "floor": target_floor,
                                "attempts": max_attempts,
                                "repeatChallenge": repeat_challenge,
                            }
                            if lineup_key:
                                CHALLENGE_POLICY.record_exhausted_lineup(
                                    ledger_path, activity="seasonpves4", tower_id=tower_id,
                                    floor=target_floor, lineup_key=lineup_key,
                                    attempts=max_attempts, tower_name=cur_plan["towerName"],
                                )
                                result["attemptLedgerPath"] = ledger_path
                                result["exhaustedLineupKey"] = lineup_key
                            result["errors"].append(CHALLENGE_POLICY.exhaustion_message(
                                f"{cur_plan['towerName']}第{target_floor}层", max_attempts,
                            ))
                        break
                result["clearedFloors"] = cleared
                result["clearedCount"] = len(cleared)
                result["repeatedFloors"] = repeated
                result["repeatCount"] = len(repeated)
                result["attempts"] = attempts_log
                result["attemptCount"] = len(attempts_log)
                result["floorsBefore"] = state["floors"]
                result["floorsAfter"] = current["floors"]
                result["floorsAfterConfirmed"] = state_after_confirmed
                result["stateAfter"] = current if state_after_confirmed else None
                result["verified"] = bool((cleared or repeated) and not result["errors"])
                if failed_floor:
                    result["failedFloor"] = failed_floor
                if stop_reason:
                    result["stopReason"] = stop_reason
                if result.get("blocked"):
                    pass
                elif result["errors"]:
                    result["ok"] = False
                else:
                    result["ok"] = bool(result.get("applied") or not (cleared or repeated))
                challenge_summary = {
                    "applied": bool(result.get("applied")),
                    "clearedCount": len(cleared),
                    "clearedFloors": cleared,
                    "repeatCount": len(repeated),
                    "repeatedFloors": repeated,
                    "repeatChallenge": bool(args.repeat),
                    "attemptCount": len(attempts_log),
                    "floorsAfter": current["floors"],
                    "floorsAfterConfirmed": state_after_confirmed,
                    "stopReason": stop_reason,
                }
                if result.get("blocked") and isinstance(result.get("summary"), dict):
                    challenge_summary["blockedReasons"] = list(
                        result["summary"].get("blockedReasons") or []
                    )
                    if result["summary"].get("exhaustedLineup"):
                        challenge_summary["exhaustedLineup"] = result["summary"]["exhaustedLineup"]
                result["summary"] = challenge_summary
            else:
                raise RuntimeError(f"不支持的写操作：{args.op}")
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wu.finalize_write_result(
        result, action="请先只读复核单写结果",
        verified_by_readback=rounds_verified_by_readback,
    )
    wu.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        _print_info(result.get("summary") or {})
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif args.op == "help-list":
        _print_help_list(result.get("summary") or {})
    elif args.op == "assist-records":
        _print_assist_records(result.get("summary") or {})
    elif args.op == "union-progress":
        _print_union_progress(result.get("summary") or {}, result.get("plan") or {})
    elif not args.apply:
        req = (result.get("plan") or {}).get("request") or {}
        payload = dict(req.get("payload") or {})
        if req.get("generatesCi"):
            payload["ci"] = "<ActUtil.getNewChangeSetId()>"
        print(f"预览请求：{result.get('command')} {json.dumps(payload, ensure_ascii=False)}")
    else:
        summary = result.get("summary") or {}
        if args.op == "challenge":
            repeat_text = (f"，重复挑战胜利 {summary.get('repeatCount', 0)} 次"
                           if summary.get("repeatChallenge") else "")
            print(
                f"执行结果：ok={result.get('ok')} 通关 {summary.get('clearedCount', 0)} 层{repeat_text}，"
                f"尝试 {summary.get('attemptCount', 0)} 次，层数 {result.get('floorsBefore')}->{result.get('floorsAfter')} "
                f"耗时 {result['timings'].get('totalSec')}s errors={result.get('errors')}"
            )
        else:
            print(
                f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
                f"耗时 {result['timings'].get('totalSec')}s errors={result.get('errors')}"
            )
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
