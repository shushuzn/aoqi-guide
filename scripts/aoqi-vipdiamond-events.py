"""充VIP兑豪礼 / 组队兑钻花钻接口包装（V币商店 + 组队个人花钻档位）。

协议来源（H5 活动脚本）：
- 充VIP兑豪礼 `chargevipexchangegift251031`：
  `1008_20251031_cvg_0 {}` 读状态；`1008_20251031_cvg_1 {id,ch,pi,bi,ci}` 兑换；
  `id` 为商品 index。当前包装支持 index=0「指定精灵金钻极品」
  （`CommonEnhancePrize` 组合 11-62-31-91），需要 `pi` 指定背包精灵实例。
- 组队兑钻花钻 `teamdiamondgaingiftv4`：
  `1008_20200302_hzz_0 {}` 读状态；个人花钻档位 `1008_20200302_hzz_1`
  使用 `{index,ch,pi,ci}`，`index = 配置 index + 1`。
  配置 index=1（100钻档）为「源兽神觉升至满星」，`ch=0, pi=<背包实例>`；
  配置 index=2（200钻档）为三选一，选项顺序为
  `0:[神运]掣电霆凰·诺亚`、`1:[神运]祈月王者·诺雅`、`2:源兽碎片×66`。

行为：默认只读；写操作必须 `--apply --user-said --task`，先刷新实时拥有精灵并
校验目标/余额/限购，再走 `aoqi-op-guard.py` 的 `kind:select` 方案门禁，写后回读
状态与目标养成/持有状态，结果只写仓库外 JSON。V币兑换另走 `check-exchange`。
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, ".."))

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (  # noqa: E402
    api_client,
    preclaim,
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.vipdiamond_events import (  # noqa: E402,F401
    CVG_COMBO,
    CVG_EXCHANGE_CMD,
    CVG_INFO_CMD,
    CVG_ITEM_INDEX,
    CVG_PACK_COST,
    DEFAULT_OUT,
    DEFAULT_OWNED_PATH,
    HZZ_100_EXCLUDED_RACES,
    HZZ_200_CHOICES,
    HZZ_INFO_CMD,
    HZZ_PERSONAL_CMD,
    HZZ_TIER_100_SERVER_ID,
    HZZ_TIER_200_SERVER_ID,
    PACK_CAPACITY,
    _as_int,
    _as_int_list,
    build_cmd_js,
    build_pet_probe_js,
    normalize_cvg_state,
    normalize_hzz_state,
    plan_cvg_exchange,
    plan_hzz_personal,
    summarize_cvg,
    summarize_hzz,
)


def load_api_module():
    return api_client

def load_preclaim_module() -> Any:
    return preclaim

def guard_step(task_path: str, choice: str) -> str:
    if not task_path or not os.path.isfile(task_path):
        raise RuntimeError("写操作必须提供存在的 --task 任务契约文件")
    surface = str(choice).strip()
    if not surface.startswith("选TA："):
        surface = "选TA：" + surface
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "aoqi-op-guard.py"),
         "step", "--task", task_path, "--surface", surface],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("任务契约 step 校验失败：" + ((proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"))
    return (proc.stdout or "").strip()

def guard_exchange(task_path: str, user_said: str) -> str:
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "aoqi-op-guard.py"),
         "check-exchange", "--task", task_path, "--user-said", user_said],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("兑换任务契约 check-exchange 校验失败：" + ((proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"))
    return (proc.stdout or "").strip()

def read_live_owned_snapshot(client: Any, preclaim: Any, wait_ms: int,
                             owned_cache: str, source: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    snapshot = client.eval(preclaim.build_owned_read_js(wait_ms))
    if not isinstance(snapshot, dict):
        raise RuntimeError("实时拥有精灵快照不是对象")
    errors = [str(x) for x in (snapshot.get("errors") or []) if str(x)]
    if not snapshot.get("ok") or errors:
        raise RuntimeError("；".join(errors) or "实时拥有精灵快照 ok=false")
    pets = preclaim.snapshot_pets(snapshot)
    if not pets:
        raise RuntimeError("实时背包+仓库快照为空")
    refresh = preclaim.refresh_owned_from_snapshot(snapshot, out_path=owned_cache, source=source)
    return pets, refresh

def response_error(resp: Any, status: dict[str, Any]) -> str | None:
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回缺少 r",
        r_formatter=lambda r: f"服务器返回失败 r={r!r}",
    )

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="充VIP兑豪礼 / 组队兑钻花钻接口包装（默认只读；写操作需 --apply --user-said --task）")
    ap.add_argument("--op", choices=["info", "hzz-personal", "cvg-exchange"], default="info")
    ap.add_argument("--tier", type=int, choices=[100, 200], help="组队个人花钻档位")
    ap.add_argument("--pet-id", type=int, default=0, help="目标背包精灵实例 id")
    ap.add_argument("--choice-race", type=int, default=0, help="200 钻档目标精灵 raceId（5669/5763）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said 与 --task）")
    ap.add_argument("--user-said", help="用户明确确认原话")
    ap.add_argument("--task", help="aoqi-op-guard.py kind:select 任务契约 JSON（仓库外）")
    ap.add_argument("--owned-cache", default=DEFAULT_OWNED_PATH, help="拥有精灵缓存路径（仓库外）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="接口等待毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结果 JSON 路径（默认 {DEFAULT_OUT}）")
    return ap.parse_args(argv)

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确确认原话 --user-said", file=sys.stderr)
        return 2
    if args.op == "hzz-personal" and args.tier is None:
        print("错误：--op hzz-personal 必须提供 --tier 100|200", file=sys.stderr)
        return 2
    if args.apply and not str(args.task or "").strip():
        print("错误：--apply 必须提供 --task 任务契约文件", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
        owned_path = WRITE_UTILS.assert_outside_repo(args.owned_cache, label="拥有缓存路径", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    result: dict[str, Any] = {
        "schema": "aoqi-vipdiamond-events/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "stateAfter": None,
        "petProbeBefore": None,
        "petProbeAfter": None,
        "verified": None,
        "verifiedByReadback": False,
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0,
        "warnings": [], "summary": {}, "errors": [],
    }
    client = None
    timings: dict[str, float] = {}
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp, headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60, settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()

        def eval_cmd(cmd: str, payload: dict[str, Any] | None = None, *, with_ci: bool = False) -> dict[str, Any]:
            t1 = time.time()
            resp = client.eval(build_cmd_js(cmd, payload or {}, args.wait_ms, with_ci=with_ci))
            key = "writeSec" if with_ci else "readSec"
            timings[key] = round(timings.get(key, 0.0) + time.time() - t1, 2)
            return resp if isinstance(resp, dict) else {"__error": "回包不是对象"}

        def read_hzz() -> dict[str, Any]:
            return normalize_hzz_state(eval_cmd(HZZ_INFO_CMD))

        def read_cvg() -> dict[str, Any]:
            return normalize_cvg_state(eval_cmd(CVG_INFO_CMD))

        def probe(pet_id: int) -> dict[str, Any]:
            raw = client.eval(build_pet_probe_js(pet_id, args.wait_ms))
            if not isinstance(raw, dict) or raw.get("__error"):
                raise RuntimeError("目标精灵探测失败：" + str((raw or {}).get("__error") if isinstance(raw, dict) else raw))
            return raw

        if args.op == "info":
            hzz = read_hzz()
            cvg = read_cvg()
            result["ok"] = True
            result["summary"] = {"hzz": summarize_hzz(hzz), "cvg": summarize_cvg(cvg)}
            result["plan"] = {"allowed": True, "needsWrite": False, "blockedReasons": []}
            print("充VIP兑豪礼：V币余额 %d，指定精灵金钻极品可兑=%s" % (
                result["summary"]["cvg"]["daibi"], result["summary"]["cvg"]["index0Available"]))
            print("组队兑钻花钻：个人花钻 %d，100档可领=%s，200档可领=%s" % (
                result["summary"]["hzz"]["cost"], result["summary"]["hzz"]["pendingTier100"],
                result["summary"]["hzz"]["pendingTier200"]))
        else:
            preclaim = load_preclaim_module()
            pets: list[dict[str, Any]] | None = None
            bag_count: int | None = None
            if args.op == "hzz-personal" and args.tier == 200:
                pets, refresh = read_live_owned_snapshot(
                    client, preclaim, args.wait_ms, owned_path, "aoqi-vipdiamond preclaim")
                result["ownedRefreshBefore"] = refresh
                bag_count = sum(1 for p in pets if p.get("bag") == "pack")
            pet_probe = None
            if args.op == "cvg-exchange" or (args.op == "hzz-personal" and args.tier == 100):
                if args.pet_id <= 0:
                    raise RuntimeError("该操作必须提供正整数 --pet-id")
                pet_probe = probe(args.pet_id)
            result["petProbeBefore"] = pet_probe

            if args.op == "hzz-personal":
                state = read_hzz()
                result["stateBefore"] = summarize_hzz(state)
                plan = plan_hzz_personal(
                    state, args.tier, pet_id=args.pet_id, pet_probe=pet_probe,
                    choice_race=args.choice_race, pets=pets, bag_count=bag_count)
            else:
                state = read_cvg()
                result["stateBefore"] = summarize_cvg(state)
                plan = plan_cvg_exchange(state, pet_id=args.pet_id, pet_probe=pet_probe)
            result["plan"] = plan
            if args.apply:
                if not plan["allowed"]:
                    result["ok"] = True
                    result["blocked"] = True
                    result["blockedReasons"] = plan["blockedReasons"]
                    result["summary"] = {"blockedReasons": plan["blockedReasons"]}
                else:
                    guard_step(args.task, plan["guardChoice"])
                    if args.op == "cvg-exchange":
                        guard_exchange(args.task, args.user_said)
                    if args.op == "hzz-personal":
                        write_cmd = HZZ_PERSONAL_CMD
                        write_payload = dict(plan["payload"])
                    else:
                        write_cmd = CVG_EXCHANGE_CMD
                        write_payload = dict(plan["payload"])
                    result["writeAttempted"] = 1
                    resp = eval_cmd(write_cmd, write_payload, with_ci=True)
                    status = WRITE_UTILS.classify_write_resp(resp, require_r=True)
                    result["writes"].append({
                        "cmd": write_cmd, "payload": write_payload,
                        "response": resp, "status": status,
                    })
                    if status["ok"]:
                        result["writeOk"] = 1
                    elif status["ambiguous"]:
                        result["ambiguousWrite"] = 1
                    else:
                        result["errors"].append(response_error(resp, status) or "写请求失败")
                    # 无论回包是否明确成功都读回一次，区分已生效/未生效。
                    if args.op == "hzz-personal":
                        state_after = read_hzz()
                        result["stateAfter"] = summarize_hzz(state_after)
                        if args.tier == 100:
                            pet_after = probe(args.pet_id)
                            result["petProbeAfter"] = pet_after
                            slots = pet_after.get("slots") if pet_after.get("found") else []
                            verified = bool(slots) and all(bool(s.get("isStarLevelMax")) for s in slots)
                        else:
                            race = int(plan["target"].get("raceId") or 0)
                            after_pets, refresh = read_live_owned_snapshot(
                                client, preclaim, args.wait_ms, owned_path,
                                "aoqi-vipdiamond after")
                            result["ownedRefreshAfter"] = refresh
                            verified = any(_as_int(p.get("raceId")) == race for p in after_pets)
                            result["afterOwnedRaceFound"] = verified
                        verified = verified and plan["payload"]["index"] in state_after["gt"]
                    else:
                        state_after = read_cvg()
                        result["stateAfter"] = summarize_cvg(state_after)
                        pet_after = probe(args.pet_id)
                        result["petProbeAfter"] = pet_after
                        times_after = state_after["li"][0] if state_after["li"] else 0
                        verified = (times_after >= 1 and pet_after.get("comboReach") is True
                                    and state_after["daibi"] == state["daibi"] - CVG_PACK_COST)
                    result["verified"] = bool(verified)
                    if verified:
                        result["applied"] = True
                        result["ok"] = True
                        result["verifiedByReadback"] = True
                        if result["ambiguousWrite"] == 1:
                            result["ambiguousConfirmedWrite"] = 1
                        result["summary"] = {"applied": plan["target"], "verifiedByReadback": True}
                    else:
                        result["ok"] = False
                        result["errors"].append("写后回读未确认目标状态生效，禁止自动重试")
            else:
                result["ok"] = True
                result["summary"] = {
                    "wouldWrite": bool(plan["allowed"]),
                    "blockedReasons": plan["blockedReasons"],
                    "target": plan.get("target"),
                }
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
    WRITE_UTILS.finalize_write_result(result, action="请只读复核目标状态")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if result["ok"] and result["applied"]:
        print(f"写入成功并回读确认：{args.op} tier={args.tier or '-'} target={result['plan']['guardChoice']}")
    elif result["ok"] and not args.apply and args.op != "info":
        plan = result.get("plan") or {}
        print(("预览可写：" if plan.get("allowed") else "预览阻断：") + str(plan.get("guardChoice")))
        for reason in plan.get("blockedReasons") or []:
            print("  - " + reason)
    elif not result["ok"]:
        print("失败：" + "；".join(result.get("errors") or ["未知错误"]), file=sys.stderr)
        return 1
    print(f"已写入 {out_path}（totalSec={result['timings'].get('totalSec')}s）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
