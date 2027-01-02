"""S4 赛季禁果圣树（赛季养成）接口包装（1008_20261231_sds0/1/2）。

协议来自 H5 `seasonservice.js` 的 `SS4Client`：
- `1008_20261231_sds0 {}` 读取状态：`level/exp/points/use/config`（10 个方案）；
- `1008_20261231_sds1 {}` 消耗道具 `4:3303` 升级，回包携带新的 `exp`，随后需重读 `sds0`；
- `1008_20261231_sds2 {id,use,name,nodes:[{talentId,talentLv}]}` 保存方案并切换使用方案。

默认只读预览；写操作必须显式 `--apply --user-said <用户原话>`，写后重读 `sds0` 回读校验，
失败或不确定立即停止且不自动重试；结果只写仓库外 JSON。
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

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.ss4_tree import (  # noqa: E402,F401
    CMD_INFO,
    CMD_SAVE,
    CMD_UPGRADE,
    DEFAULT_CONFIG,
    DEFAULT_OUT,
    ERROR_MESSAGES,
    ConfigError,
    StateError,
    _date_key,
    _normalize_nodes,
    as_int,
    assert_outside_repo,
    build_action_js,
    build_parser,
    build_plan,
    build_state_js,
    canonical_nodes,
    classify_write,
    do_save,
    do_upgrade,
    error_text,
    evaluate_plan,
    evaluate_readback,
    load_config,
    parse_info,
    parse_nodes_arg,
    parse_state,
    require_int,
    today_from_server_now,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须 >= 1", file=sys.stderr)
        return 2
    try:
        out_path = assert_outside_repo(args.out)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        print("错误：写操作必须提供 --user-said <用户原话>", file=sys.stderr)
        return 2
    if args.op in ("upgrade", "save-plan") and not args.apply and args.user_said:
        pass
    if args.offline and args.apply:
        print("错误：离线模式不能执行 --apply", file=sys.stderr)
        return 2
    if args.op == "upgrade" and not (1 <= args.times <= 500):
        print("错误：--times 须在 1..500", file=sys.stderr)
        return 2
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "op": args.op, "ok": False, "errors": [],
        "timings": timings, "userSaid": args.user_said if args.apply else None,
        "stateFile": args.state_file or None,
    }
    client = None
    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            state = parse_state(raw_state, cfg)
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
                raise RuntimeError(f"读取禁果圣树状态失败：{raw_state!r}")
            state = parse_state(raw_state, cfg)
        result["stateBefore"] = state
        plan = build_plan(args.op, state, cfg, args)
        result["plan"] = plan
        result["command"] = (plan.get("request") or {}).get("cmd") or CMD_INFO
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
            if args.op == "upgrade":
                write_out = do_upgrade(client, state, plan, args, timings)
            else:
                write_out = do_save(client, plan, args, timings)
            result.update(write_out)
            t0 = time.time()
            after_wrap = client.eval(build_state_js(args.wait_ms))
            timings["stateAfterSec"] = round(time.time() - t0, 2)
            if not isinstance(after_wrap, dict) or after_wrap.get("__error") or after_wrap.get("__timeout"):
                result["errors"].append(f"写后回读失败：{after_wrap!r}；已停止，禁止自动重试")
                result["ok"] = False
            else:
                after_state = parse_state(after_wrap, cfg)
                result["stateAfter"] = after_state
                evaluate_readback(args.op, plan, state, after_state, result)
                result["verified"] = bool(result.get("verified"))
                result["ok"] = bool(result.get("verified") and not result.get("errors"))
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
    timings["totalSec"] = round((ended - started).total_seconds(), 2)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    if args.op == "info":
        print(
            f"禁果圣树：等级 {state['level']}/{state['maxLevel']}，经验 {state['exp']}，"
            f"点数 {state['points']}，道具3303 {state.get('item3303')}，使用方案 {state['use']}"
        )
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif not args.apply:
        print(f"预览请求：{(plan.get('request') or {}).get('cmd')} {json.dumps((plan.get('request') or {}).get('payload'), ensure_ascii=False)}")
    else:
        print(
            f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
            f"level={result.get('levelBefore')}->{result.get('levelAfter')} "
            f"exp={result.get('expBefore')}->{result.get('expAfter')} "
            f"item3303={result.get('item3303Before')}->{result.get('item3303After')} "
            f"errors={result.get('errors')}"
        )
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
