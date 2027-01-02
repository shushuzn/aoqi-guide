"""aoqi-relation.py 精灵羁绊/团队（RelationService）接口包装。

覆盖客户端 RelationClient 的 4 个 XT 命令：
- 2_43_1 getInfo 只读读取团队点数、阶段、成员激活/战力验证状态
- 2_43_2 activate 激活背包内团队成员的羁绊点（+activatePoints）
- 2_43_3 verifyZdl 验证成员战力（达到 reqVerifyZdl 后 +verifyZdlPoints）
- 2_43_4 gainTeamRelationPhasePrize 领取团队阶段奖励

默认只读预览；任何写命令都必须显式传 `--apply --user-said <用户原话>`，
写前读状态、写后重新读取 2_43_1 回读校验，失败立即停止且不重试；
结果只写仓库外 JSON，不写入仓库。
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
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.relation import (  # noqa: E402,F401
    CMD_ACTIVATE,
    CMD_CLAIM_PHASE,
    CMD_GET_INFO,
    CMD_VERIFY_ZDL,
    COMMANDS,
    DEFAULT_OUT,
    RelationError,
    _classify_response,
    build_command_js,
    build_state_js,
    get_team,
    load_extra_race_ids,
    member_label,
    normalize_state,
    parse_pids,
    plan_activate,
    plan_claim_phase,
    plan_verify_zdl,
    response_error,
    response_ok,
    summarize_state,
    verify_after_activate,
    verify_after_claim_phase,
    verify_after_verify_zdl,
    write_json,
)


def load_api_module():
    return api_client

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="奥奇传说精灵羁绊/团队接口包装（默认只读）")
    ap.add_argument("--op", choices=list(COMMANDS), default="info", help="info / activate / verify-zdl / claim-phase")
    ap.add_argument("--team-id", type=int, help="团队 id（info 可选；写操作必填；已知伟大航路为 70）")
    ap.add_argument("--pids", help="activate/verify-zdl 的目标背包精灵实例 id，逗号分隔；省略或 auto 表示自动选择")
    ap.add_argument("--phase", type=int, help="claim-phase 的阶段序号（1 起始，例如 1 表示第一阶段「熟悉」）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--owned", default=os.path.join(os.path.dirname(HERE), "..", "aoqi-owned.json"),
                    help="仓库外拥有缓存路径，仅用于定位团队定义（默认为仓库上级 aoqi-owned.json）")
    ap.add_argument("--wait-ms", type=int, default=10000, help="等待接口回包毫秒数（默认 10000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap.parse_args(argv)

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")
    if args.op in ("activate", "verify-zdl", "claim-phase") and not args.team_id:
        raise SystemExit(f"--op {args.op} 必须提供 --team-id")
    if args.op == "claim-phase" and not args.phase:
        raise SystemExit("--op claim-phase 必须提供 --phase（1 起始）")

    try:
        extra_race_ids = load_extra_race_ids(args.owned)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
        settle_sec=0,
    )
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "ok": False,
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "teamId": args.team_id,
        "applied": False,
        "payload": None,
        "plan": None,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }
    try:
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        with client:
            t0 = time.time()
            raw = client.eval(build_state_js(
                team_id=args.team_id, timeout_ms=args.wait_ms, fallback_race_ids=extra_race_ids
            ))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            before = normalize_state(raw)
            result["stateBefore"] = before
            if args.op == "info":
                result["ok"] = True
                result["summary"] = summarize_state(before, [args.team_id] if args.team_id else None)
            else:
                team = get_team(before, int(args.team_id))
                if args.op == "activate":
                    plan = plan_activate(team, parse_pids(args.pids))
                elif args.op == "verify-zdl":
                    plan = plan_verify_zdl(team, parse_pids(args.pids))
                else:
                    plan = plan_claim_phase(team, int(args.phase))
                result["plan"] = plan
                if not args.apply:
                    result["ok"] = True
                    result["summary"] = summarize_state(before, [int(args.team_id)])
                else:
                    if not plan["items"] and args.op in ("activate", "verify-zdl"):
                        label = "可激活的成员" if args.op == "activate" else "可提交战力验证的成员"
                        raise RelationError("没有" + label + "：" + json.dumps(plan["blocked"], ensure_ascii=False))
                    if args.op == "activate":
                        payload = {"pids": plan["pids"]}
                        cmd = CMD_ACTIVATE
                    elif args.op == "verify-zdl":
                        payload = {"pids": plan["pids"]}
                        cmd = CMD_VERIFY_ZDL
                    else:
                        payload = plan["payload"]
                        cmd = CMD_CLAIM_PHASE
                    result["payload"] = payload
                    t0 = time.time()
                    wr = client.eval(build_command_js(cmd, payload, args.wait_ms))
                    timings["writeSec"] = round(time.time() - t0, 2)
                    result["writeResponse"] = wr
                    result["writeAttempted"] += 1
                    if isinstance(wr, dict) and wr.get("ok"):
                        raw_resp = wr.get("params") if wr.get("params") is not None else wr
                        status = _classify_response(raw_resp)
                        if status["ok"]:
                            result["writeOk"] += 1
                        elif status["ambiguous"]:
                            result["ambiguousWrite"] += 1
                        else:
                            raise RelationError(f"{cmd} 写入失败：{response_error(raw_resp)}")
                    elif isinstance(wr, dict) and wr.get("timeout"):
                        status = {"ok": False, "ambiguous": True, "kind": "timeout"}
                        result["ambiguousWrite"] += 1
                    else:
                        raw_resp = wr.get("params") if isinstance(wr, dict) and wr.get("params") is not None else wr
                        raise RelationError(f"{cmd} 写入失败：{response_error(raw_resp)}")
                    t0 = time.time()
                    raw_after = client.eval(build_state_js(
                        team_id=args.team_id, timeout_ms=args.wait_ms, fallback_race_ids=extra_race_ids
                    ))
                    timings["stateAfterSec"] = round(time.time() - t0, 2)
                    after = normalize_state(raw_after)
                    result["stateAfter"] = after
                    if args.op == "activate":
                        ok, errs = verify_after_activate(team, get_team(after, int(args.team_id)), plan)
                    elif args.op == "verify-zdl":
                        ok, errs = verify_after_verify_zdl(team, get_team(after, int(args.team_id)), plan)
                    else:
                        ok, errs = verify_after_claim_phase(after, plan)
                    result["applied"] = True
                    if not ok:
                        result["errors"] = errs
                        raise RelationError("写后回读校验失败：" + "；".join(errs))
                    result["ok"] = True
                    result["summary"] = summarize_state(after, [int(args.team_id)])
                    if status.get("ambiguous"):
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
    except RelationError as e:
        result["errors"] = [str(e)]
    except Exception as e:
        result["errors"] = [f"unexpected: {e}"]
    result["userSaid"] = args.user_said
    result["schema"] = "aoqi-relation/1"
    result["startedAt"] = started.strftime("%Y-%m-%dT%H:%M:%SZ")
    result["elapsedSec"] = round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 1)
    timings["totalSec"] = result["elapsedSec"]
    result["timings"] = timings
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核关系操作结果")
    write_json(out_path, result)
    if result.get("ok"):
        print(result.get("summary") or "")
        if result.get("plan"):
            print("计划：" + json.dumps(result["plan"], ensure_ascii=False))
    else:
        print("失败：" + "；".join(result.get("errors") or []), file=sys.stderr)
    timing_text = " ".join(f"{k}={v}s" for k, v in timings.items())
    print(f"已写入 {out_path}（{result['elapsedSec']}s；{timing_text}）", file=sys.stderr)
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
