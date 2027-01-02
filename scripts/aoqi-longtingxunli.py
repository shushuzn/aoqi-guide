#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""龙庭巡礼（longtingxunli）标准接口包装。

协议：`1008_20261231_ltxl_0_0` 状态、`0_6` 积分奖励领取、
`1_1` 创建队伍（消耗门票）、`1_2` 解散队伍、`1_3` 公开队伍、
`1_6` 随机匹配（结果经 `1_9` 推送）、`1_7` 退出队伍、`1_8` 队伍挑战（结果经 `1_10` 推送）。
默认只读：`info` 查询状态，`create-team/fight/claim-score/dismiss-team/exit-team` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写前重读状态，写后自动回读 `0_0` 校验。
挑战使用账号当前生效阵型，脚本仅校验阵型全部为灵初时代，不修改阵型；结果 JSON 只写仓库外。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from typing import Any

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import _bootstrap  # noqa: E402,F401

from aoqi.core import api_client  # noqa: E402
from aoqi.core import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.events import local_confirm_gate as LOCAL_CONFIRM_GATE
from aoqi.events.longtingxunli import (  # noqa: E402,F401
    BOSS_PLANS,
    CMD_BUY_ENERGY,
    CMD_CLAIM_SCORE,
    CMD_CREATE_TEAM,
    CMD_DISMISS_TEAM,
    CMD_EXIT_TEAM,
    CMD_FIGHT,
    CMD_INFO,
    CMD_PUBLIC_TEAM,
    CMD_RANDOM_JOIN,
    COMMANDS,
    DEFAULT_OUT,
    ENERGY_RECOVER_TIME,
    EVENT_FIGHT_RESULT,
    EVENT_TEAM_CHANGED,
    FIGHT_CD_MS,
    HERE,
    MAX_ENERGY,
    OPS,
    REPO,
    SCORE_REWARDS,
    TICKET_CONFIG_IDS,
    TICKET_IDS,
    TICKET_NAMES,
    _as_bool_list,
    _as_int,
    _classify_action,
    _find_team,
    _print_info,
    build_action_js,
    build_assist_js,
    build_fight_js,
    build_parser,
    build_plan,
    build_random_join_js,
    build_state_js,
    evaluate_outcome,
    parse_info_response,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    wu = WRITE_UTILS
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，--apply 已忽略。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.op == "fight":
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, _ = LOCAL_CONFIRM_GATE.validate_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-longtingxunli/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            if isinstance(raw_state, dict) and isinstance(raw_state.get("response"), dict):
                raw_state = raw_state["response"]
            state = parse_info_response(raw_state)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取龙庭巡礼状态失败：{raw_state!r}")
            state = parse_info_response(raw_state)

        result["stateBefore"] = state
        plan = build_plan(
            args.op, state, ticket_id=args.ticket_id, team_id=args.team_id or None,
            use_system_training=args.use_system_training, index=args.index,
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
        elif not args.apply:
            result["ok"] = True
            if args.op == "claim-score":
                result["summary"] = {"wouldWrite": True, "requests": plan.get("requests")}
            else:
                result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            req = plan["request"]
            result["payload"] = req.get("payload")
            t0 = time.time()
            write_eval_error = None
            try:
                if args.op == "fight":
                    resp = client.eval(build_fight_js(req["payload"]["id"], bool(req["payload"]["use"]), args.wait_ms))
                elif args.op == "assist":
                    cnt = max(1, min(20, int(args.count)))
                    resp = client.eval(build_assist_js(cnt, bool(args.use_system_training), args.wait_ms))
                elif args.op == "random-join":
                    resp = client.eval(build_random_join_js(int(req["payload"].get("s", -1)), args.wait_ms))
                elif args.op == "claim-score":
                    responses = []
                    for sub in plan.get("requests") or []:
                        responses.append(client.eval(build_action_js(sub["cmd"], sub["payload"], args.wait_ms)))
                        if len(plan.get("requests") or []) > 1:
                            time.sleep(0.5)
                    resp = responses[0] if len(responses) == 1 else {"multi": responses}
                else:
                    resp = client.eval(build_action_js(req["cmd"], req["payload"], args.wait_ms))
            except Exception as exc:
                write_eval_error = f"{type(exc).__name__}: {exc}"
                resp = {"__error": write_eval_error}
            timings["writeSec"] = round(time.time() - t0, 2)
            result["writeResponse"] = resp
            result["writeAttempted"] = 1
            if write_eval_error:
                result["writeEvalError"] = write_eval_error
                result["errors"].append(
                    f"写请求执行异常：{write_eval_error}；结果不确定，已停止，禁止自动重试"
                )
            wu_status = _classify_action(resp)
            if wu_status["ok"]:
                result["writeOk"] = 1
            elif wu_status.get("ambiguous"):
                result["ambiguousWrite"] = 1
            # 写请求已可能到达服务端即记为已发，避免回读异常时误判为未写。
            result["applied"] = bool(wu_status["ok"] or wu_status.get("ambiguous"))

            after_state = None
            try:
                t0 = time.time()
                after_wrap = client.eval(build_state_js(args.wait_ms))
                timings["stateAfterSec"] = round(time.time() - t0, 2)
            except Exception as exc:
                result["readbackError"] = f"{type(exc).__name__}: {exc}"
                result["errors"].append(
                    f"写后回读异常：{result['readbackError']}；已停止，禁止自动重试"
                )
            else:
                if isinstance(after_wrap, dict) and not after_wrap.get("__timeout") and not after_wrap.get("__error"):
                    try:
                        after_state = parse_info_response(after_wrap)
                    except Exception as exc:
                        after_state = None
                        result["errors"].append(f"写后回读解析失败：{exc}")
                else:
                    after_state = None
                    result["errors"].append(f"写后回读失败：{after_wrap!r}")
            result["stateAfter"] = after_state
            if isinstance(after_state, dict):
                outcome = evaluate_outcome(args.op, plan, state, after_state, resp)
                result["verified"] = outcome["verified"]
                result["verifiedByReadback"] = outcome["verifiedByReadback"]
                for key in ("teamId", "isKill", "roundResult", "scoreBefore", "scoreAfter",
                            "energyBefore", "energyAfter", "claimedServerIds"):
                    if key in outcome:
                        result[key] = outcome[key]
                for err in outcome["errors"]:
                    result["errors"].append(err)
                result["applied"] = bool(
                    result.get("applied") or outcome["writeResponseOk"] or outcome["verifiedByReadback"]
                )
                if outcome["verifiedByReadback"]:
                    result["ambiguousConfirmedWrite"] = 1
                result["ok"] = bool(outcome["verified"] and not result["errors"])
            else:
                result["verified"] = False
                result["ok"] = False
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
    wu.finalize_write_result(result, action="请先只读复核单写结果")
    wu.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        _print_info(result.get("summary") or {})
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in result["summary"].get("blockedReasons") or []))
    elif not args.apply:
        if args.op == "claim-score":
            print(f"预览请求：{json.dumps((result.get('plan') or {}).get('requests'), ensure_ascii=False)}")
        else:
            print(f"预览请求：{result['command']} {json.dumps((result.get('plan') or {}).get('request', {}).get('payload'), ensure_ascii=False)}")
    else:
        print(f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
              f"isKill={result.get('isKill')} score={result.get('scoreBefore')}->{result.get('scoreAfter')} "
              f"errors={result.get('errors')}")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
