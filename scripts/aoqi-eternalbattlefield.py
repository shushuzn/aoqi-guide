"""永恒战场（eternalbattlefield）标准接口包装。

协议：`1008_20240705_ebf0` 状态、`1008_20240705_ebf4` 普通关卡挑战、
`1008_20240705_ebf7` 周挑战、`1008_20240705_ebf2` 进度奖励。
默认只读：`info` 查询状态，`fight/week-fight/claim-progress` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动回读 `ebf0` 校验。
战斗使用账号当前生效阵型，本脚本不修改阵型；结果 JSON 只写仓库外。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import _bootstrap  # noqa: E402,F401

from aoqi.activity.eternalbattlefield import (  # noqa: E402,F401
    CAMPAIGN_META,
    CMD_CHOOSE_RESULT,
    CMD_EXCHANGE,
    CMD_FIGHT,
    CMD_INFO,
    CMD_PROGRESS,
    CMD_RESTART,
    CMD_STRENGTHEN,
    CMD_WEEK_FIGHT,
    COMMANDS,
    DEFAULT_ATTEMPT_LEDGER,
    DEFAULT_OUT,
    FIGHT_FAILURE_POLICY,
    OPS,
    _as_bool_list,
    _as_int,
    _as_int_list,
    _attempt_key,
    _print_info,
    _sub_after,
    _week_after,
    build_action_js,
    build_plan,
    build_state_js,
    evaluate_outcome,
    fight_retry_block,
    get_campaign_state,
    load_attempt_ledger,
    parse_info_response,
    record_fight_attempt,
)
from aoqi.core import api_client  # noqa: E402
from aoqi.core import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.events import local_confirm_gate as LOCAL_CONFIRM_GATE


def load_api_module():
    return api_client

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="永恒战场标准接口包装（默认只读）")
    ap.add_argument("--op", choices=list(OPS), default="info")
    ap.add_argument("--campaign", type=int, default=24, help="活动期号，默认 24")
    ap.add_argument("--big-level", type=int, default=None, help="大关索引 0..5")
    ap.add_argument("--sub-level", type=int, default=None, help="fight 为小关索引；week-fight 为阵容索引 0/1")
    ap.add_argument("--buff", type=int, default=None, help="fight 的玩家增益 id；默认取该大关首个增益")
    ap.add_argument("--week", type=int, default=None, help="week-fight 的周索引")
    ap.add_argument("--star", type=int, default=-1, help="claim-progress 档位，-1 为一键领取")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--confirm-file", default="", help="挑战写前必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（ebf0 回包或含 response 字段）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--attempt-ledger", default=DEFAULT_ATTEMPT_LEDGER,
                    help=f"普通关卡尝试记录（默认 {DEFAULT_ATTEMPT_LEDGER}，仓库外）")
    ap.add_argument("--allow-retry", action="store_true",
                    help="用户明确要求重试时放行已失败过的普通关卡")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="状态/回包等待毫秒数")
    return ap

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
    if args.apply and args.op == "fight" and not args.allow_retry:
        try:
            retry_block = fight_retry_block(args.attempt_ledger, args.campaign, args.big_level, args.sub_level)
        except Exception as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        if retry_block:
            print("阻断：" + retry_block, file=sys.stderr)
            return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-eternalbattlefield/1",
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
            info_resp = raw_state
            if isinstance(info_resp, dict) and isinstance(info_resp.get("response"), dict):
                info_resp = info_resp["response"]
            elif isinstance(info_resp, dict) and isinstance(info_resp.get("value"), dict):
                value = info_resp["value"]
                if isinstance(value.get("resp"), dict):
                    info_resp = value["resp"]
            state = parse_info_response(info_resp)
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
                raise RuntimeError(f"读取永恒战场状态失败：{raw_state!r}")
            state = parse_info_response(raw_state)

        result["stateBefore"] = state
        plan = build_plan(
            args.op, state, campaign=args.campaign, big_level=args.big_level,
            sub_level=args.sub_level, buff=args.buff, week=args.week, star=args.star,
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
            result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            req = plan["request"]
            result["payload"] = req["payload"]
            t0 = time.time()
            write_eval_error = None
            try:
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
            wu_status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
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
                result["passed"] = outcome.get("passed")
                result["damage"] = outcome.get("damage")
                result["progress"] = outcome.get("progress")
                result["damagePct"] = outcome.get("damagePct")
                result["damageGap"] = outcome.get("damageGap")
                result["stopAfterFailure"] = outcome.get("stopAfterFailure")
                if outcome.get("failurePolicy"):
                    result["failurePolicy"] = outcome["failurePolicy"]
                for err in outcome["errors"]:
                    result["errors"].append(err)
                result["applied"] = bool(
                    result.get("applied") or outcome["writeResponseOk"] or outcome["verifiedByReadback"]
                )
                if outcome["verifiedByReadback"]:
                    result["ambiguousConfirmedWrite"] = 1
                result["ok"] = bool(outcome["verified"] and not result["errors"])
                if args.op == "fight" and outcome.get("passed") is not None:
                    try:
                        record_fight_attempt(args.attempt_ledger, plan, outcome, wu)
                    except Exception as exc:
                        result.setdefault("warnings", []).append(f"尝试记录写入失败：{exc}")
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
        print(f"预览请求：{result['command']} {json.dumps((result.get('plan') or {}).get('request', {}).get('payload'), ensure_ascii=False)}")
    else:
        print(f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
              f"passed={result.get('passed')} damage={result.get('damage')} "
              f"damagePct={result.get('damagePct')} progress={result.get('progress')} "
              f"errors={result.get('errors')}")
        if args.op == "fight" and result.get("stopAfterFailure"):
            print(f"停止：本次未通关（伤害占比 {result.get('damagePct')}%，"
                  f"伤害缺口 {result.get('damageGap')}）；{FIGHT_FAILURE_POLICY}", file=sys.stderr)
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
