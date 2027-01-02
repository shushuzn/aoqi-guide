"""S4 赛季商店（统一商店框架，读取 `1008_20260313_es_2` / 兑换 `1008_20260313_es_1`，shopId=10）接口包装。

当前仅支持 `BatchMaterial` 直接材料商品（含 4:3307 兑换玩法代币与 4:3304 商店区材料）；
Choice/PetOpen/CommonEnhancePrize/PetSkinBuy 等自选或养成类商品先在预览中阻断，需专用流程处理。
默认只读预览；写操作必须 `--apply --task <契约> --user-said <用户原话>`，
逐项走操作门禁、写前实时读 `es_2` 校验限购/解锁/余额/禁换、写后回读 `es_2` 与货币/奖励数量；
失败或响应不确定立即停止且禁止自动重试；结果只写仓库外 JSON。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path:
    sys.path.insert(0, os.path.dirname(HERE))

from aoqi import api_client  # noqa: E402
from aoqi import exchange_policy as EXCHANGE_POLICY  # noqa: E402,F401
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.s4_shop import (  # noqa: E402,F401
    ACT_ID,
    CONFIG_SCHEMA,
    DEFAULT_CONFIG,
    DEFAULT_OUT,
    EXCHANGE_CMD,
    MATERIAL_KINDS,
    NON_EXCHANGEABLE_KINDS,
    READ_CMD,
    SHOP_ID,
    SUPPORTED_KINDS,
    ConfigError,
    StateError,
    as_int,
    assert_outside_repo,
    build_exchange_js,
    build_plan,
    build_state_js,
    is_material_item,
    load_config,
    parse_picks,
    parse_state,
    pending_non_material,
    require_int,
    state_material_ids,
    strict_nonneg,
    today_from_server_now,
)

GUARD = os.path.join(HERE, "aoqi-op-guard.py")
REPO = os.path.realpath(os.path.join(HERE, ".."))


def load_api_module():
    return api_client

def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, GUARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("操作门禁未通过：" + (proc.stderr or proc.stdout or "check-exchange failed").strip())

def guard_step(task_path: str, surface: str) -> None:
    proc = subprocess.run(
        [sys.executable, GUARD, "step", "--task", os.path.abspath(task_path), "--surface", surface],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit(f"操作门禁未通过（{surface}）：{msg}")

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="S4 赛季商店标准接口包装（默认只读）")
    ap.add_argument("--op", choices=["info", "exchange"], default="info")
    ap.add_argument("--pick", action="append", default=[], help="exchange 商品 serverId[:数量]，可重复")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换请求（需 --task 与 --user-said）")
    ap.add_argument("--task", default="", help="--apply 必填：已批准的任务契约路径（仓库外）")
    ap.add_argument("--user-said", default="", help="--apply 必填：用户明确指令原话")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（es_2 回包或含 info/materials/serverNow）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON 路径（必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="等待回包毫秒数（>=1）")
    ap.add_argument("--throttle-ms", type=int, default=300, help="相邻请求间隔毫秒数（>=0）")
    return ap

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须 >= 1", file=sys.stderr)
        return 2
    if args.throttle_ms < 0:
        print("错误：--throttle-ms 必须 >= 0", file=sys.stderr)
        return 2
    try:
        out_path = assert_outside_repo(args.out)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply:
        if not str(args.user_said or "").strip():
            print("错误：写操作必须提供 --user-said <用户原话>", file=sys.stderr)
            return 2
        if not args.task or not os.path.isfile(args.task):
            print("错误：写操作必须提供已存在的 --task 任务契约（仓库外）", file=sys.stderr)
            return 2
        try:
            assert_outside_repo(args.task)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        guard_check(args.task, args.user_said)
    if args.offline and args.apply:
        print("错误：离线模式不能执行 --apply", file=sys.stderr)
        return 2
    if args.op == "exchange":
        try:
            picks = parse_picks(args.pick)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
    else:
        picks = []
        if args.pick:
            print("错误：--op info 不接受 --pick", file=sys.stderr)
            return 2
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "op": args.op, "ok": False, "errors": [], "timings": timings,
        "userSaid": args.user_said if args.apply else None, "task": args.task if args.apply else None,
    }
    client = None
    try:
        material_ids = state_material_ids(cfg)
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
            raw_state = client.eval(build_state_js(material_ids, args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取 S4 商店状态失败：{raw_state!r}")
            state = parse_state(raw_state, cfg)
        result["stateBefore"] = state
        plan = build_plan(args.op, state, cfg, picks)
        result["plan"] = plan
        if args.op == "info":
            result["ok"] = True
            result["summary"] = {
                "hwaf": state["hwaf"],
                "currencies": {f"4:{k}": v for k, v in state["materials"].items() if k in (3304, 3307)},
                "goodsCount": len(cfg["items"]),
            }
        elif not plan["allowed"]:
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "items": plan["items"], "balancesAfter": plan["balancesAfter"]}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            outcomes: list[dict[str, Any]] = []
            for row in plan["items"]:
                sid = row["serverId"]
                qty = row["qty"]
                item = cfg["items"][sid]
                surface = f"S4赛季商店：兑换 {item['name']}×{qty}"
                guard_step(args.task, surface)
                t0 = time.time()
                try:
                    ex = client.eval(build_exchange_js(item, qty, args.wait_ms, args.throttle_ms))
                except Exception as exc:
                    ex = {"ok": False, "sent": True, "errors": [f"执行异常：{type(exc).__name__}: {exc}"]}
                outcomes.append({"serverId": sid, "name": item["name"], "qty": qty, "result": ex})
                if isinstance(ex, dict) and ex.get("sent"):
                    result["applied"] = True
                if not isinstance(ex, dict) or not ex.get("ok"):
                    errs = ex.get("errors") if isinstance(ex, dict) else [f"回包畸形：{ex!r}"]
                    result["errors"].extend(f"{item['name']}×{qty}：{e}" for e in (errs or ["兑换失败"]))
                    break
                if args.throttle_ms > 0:
                    time.sleep(args.throttle_ms / 1000.0)
            timings["writeSec"] = round(time.time() - t0, 2) if plan["items"] else 0.0
            result["outcomes"] = outcomes
            result["ok"] = len(outcomes) == len(plan["items"]) and not result["errors"]
            result["verified"] = result["ok"]
            result["verifiedByReadback"] = result["ok"]
            t0 = time.time()
            try:
                after_wrap = client.eval(build_state_js(material_ids, args.wait_ms))
            except Exception as exc:
                after_wrap = {"__error": f"{type(exc).__name__}: {exc}"}
            timings["stateAfterSec"] = round(time.time() - t0, 2)
            if not isinstance(after_wrap, dict) or after_wrap.get("__error") or after_wrap.get("__timeout"):
                result["errors"].append(f"最终回读失败：{after_wrap!r}")
                result["ok"] = False
                result["verified"] = False
            else:
                result["stateAfter"] = parse_state(after_wrap, cfg)
    except SystemExit as exc:
        result["errors"].append(str(exc))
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
    timings["totalSec"] = round((ended - started).total_seconds(), 2)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核兑换结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    if args.op == "info":
        print(f"S4 商店：hwaf={state['hwaf']}，代币3307={state['materials'].get(3307)}，代币3304={state['materials'].get(3304)}")
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif not args.apply:
        print("预览：" + "；".join(
            f"{r.get('name')}×{r['qty']} 需4:{r.get('costId')}×{r.get('costTotal')}"
            for r in (result.get("summary") or {}).get("items") or []
        ))
    else:
        print(f"执行结果：ok={result.get('ok')} verified={result.get('verified')} errors={result.get('errors')}")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1

if __name__ == "__main__":
    raise SystemExit(main())
