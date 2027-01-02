"""月福利中心日/周钻石任务与日常任务活动接口包装。

协议来源（H5 客户端 `dailytaskservice.js` / 各活动脚本）：
- 日/周任务状态 `TimelinessActExtension` `1008_20170623_dt_0`，字段：
  `av/wav` 日/周活跃度，`bi/wbi` 活跃奖励已领状态（5 档），`ti/wti` 日/周任务进度，
  `wdti` 周任务的今日进度（受每日上限约束）。
- 活跃奖励 `1008_20170623_dt_1 {ci, bi}` / `1008_20170623_dt_2 {ci, bi}`；
  `ci` 由 `AQLib.ActUtil.getNewChangeSetId()` 生成；回包 `ids` 为本次服务端
  标记已领的全部档位索引（发送一次可一次领取当前全部可领档位），客户端按
  `ids` 逐项写入 `bi/wbi`。
- 日常任务补齐动作：
  联盟签到 `LeagueExtension 1015_1_1/1015_1_2`；
  领取红钻 `RobotAssistExtension 88_66_2_0/88_66_2_3`；
  源兽之门 `PJXExtension 2_36_1/2_36_8`（百星/VIP 一键完成，`ci` 取
  `AmountUpdateService.getServerMaterialKey()`）；
  采摘缤纷树 `TimelinessActExtension 1008_20190531_gbt_1/1008_20190531_gbt_6`；
  星轮探险 `TimelinessActExtension 1008_20220603_swa_0_0/1008_20220603_swa_0_1`；
  灵骑破封 `129_0/129_0_0/129_0_1`；
  农场收获 `1008_20260522_nf_0/nf_2/nf_3`。

行为：默认只读；`--apply --user-said <原话>` 还需 `--task <任务契约>` 通过
`aoqi-op-guard.py check/step` 后才发送写请求；写后重读校验，结果只写仓库外 JSON。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.diamond_task import (  # noqa: E402,F401
    ACTION_META,
    DAY_TASK_IDS,
    DAY_THRESHOLDS,
    DEFAULT_OUT,
    LEAGUE_EXT,
    PJX_EXT,
    TASK_EXT,
    TASK_META,
    WEEK_TASK_IDS,
    WEEK_THRESHOLDS,
    _action_request,
    _as_bool,
    _as_int,
    _choose_ride_material,
    build_parser,
    build_read_js,
    build_xt_js,
    make_action_plan,
    make_claim_plan,
    normalize_task_state,
    read_action_state,
    read_task_state,
    read_xt,
    response_error,
    send_xt,
    summarize_task_state,
    verify_action_after,
)

REPO = os.path.realpath(os.path.join(HERE, ".."))
GUARD = os.path.join(HERE, "aoqi-op-guard.py")


def load_api_module():
    return api_client


def guard_check(task_path: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "check", "--task", os.path.abspath(task_path)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("任务契约校验失败：" + (proc.stderr or proc.stdout).strip())


def guard_step(task_path: str, surface: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "step", "--task", os.path.abspath(task_path),
                           "--surface", surface], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("任务门禁拦截：" + (proc.stderr or proc.stdout).strip())


def _claimable_for_side(state: dict[str, Any], side: str) -> list[dict[str, Any]]:
    return state["claimableDaily"] if side == "daily" else state["claimableWeekly"]


def apply_claim_active(client: Any, task_path: str, user_said: str, side: str,
                       wait_ms: int, throttle_ms: int, result: dict[str, Any]) -> dict[str, Any]:
    state = read_task_state(client, wait_ms)
    result["stateBefore"] = summarize_task_state(state)
    plan = make_claim_plan(state, side)
    result["plan"] = plan
    if not plan["allowed"]:
        result["ok"] = True
        result["blocked"] = True
        result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        return result
    sides = [s for s in ("daily", "weekly") if side in (s, "both")]
    verified_items: list[dict[str, Any]] = []
    before = state
    for current_side in sides:
        while True:
            claimable = _claimable_for_side(before, current_side)
            if not claimable:
                break
            item = claimable[0]
            target = {
                "side": current_side, "index": item["index"], "threshold": item["threshold"],
                "cmd": "1008_20170623_dt_1" if current_side == "daily" else "1008_20170623_dt_2",
                "surface": "日钻石任务：活跃奖励" if current_side == "daily" else "周钻石任务：活跃奖励",
            }
            guard_step(task_path, target["surface"])
            time.sleep(max(0, throttle_ms) / 1000.0)
            resp = send_xt(client, TASK_EXT, target["cmd"], {"bi": target["index"]}, wait_ms, "act")
            result["writes"].append({"target": target, "response": resp})
            result["writeAttempted"] += 1
            err, ambiguous = response_error(resp)
            if err:
                if ambiguous:
                    result["ambiguousWrite"] += 1
                    result["errors"].append(f"领取{current_side}活跃奖励 index={target['index']} 回包不确定：{err}")
                else:
                    result["errors"].append(f"领取{current_side}活跃奖励 index={target['index']} 失败：{err}")
                result["ok"] = False
                break
            ids = resp.get("ids") if isinstance(resp, dict) else None
            if not isinstance(ids, list) or not all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < 5 for x in ids):
                result["errors"].append(f"领取{current_side}活跃奖励回包 ids 无效：{ids!r}")
                result["ok"] = False
                break
            result["writeOk"] += 1
            time.sleep(max(0, throttle_ms) / 1000.0)
            after = read_task_state(client, wait_ms)
            states = after["dailyPrizeStates"] if current_side == "daily" else after["weeklyPrizeStates"]
            before_states = before["dailyPrizeStates"] if current_side == "daily" else before["weeklyPrizeStates"]
            unmarked = [idx for idx in ids if idx >= len(states) or not states[idx]]
            if unmarked:
                result["errors"].append(
                    f"写后回读：{current_side} 活跃奖励回包 ids={ids} 中 {unmarked} 仍未标记已领"
                )
                result["ok"] = False
                result["stateAfter"] = summarize_task_state(after)
                break
            newly_claimed = [t for t in claimable if states[t["index"]]]
            if not newly_claimed:
                result["errors"].append(
                    f"写后回读：{current_side} 活跃奖励 index={target['index']} 领取后仍未标记已领"
                )
                result["ok"] = False
                result["stateAfter"] = summarize_task_state(after)
                break
            for item in newly_claimed:
                if not before_states[item["index"]]:
                    verified_items.append({"side": current_side, "index": item["index"],
                                           "threshold": item["threshold"]})
            before = after
        if result.get("ok") is False:
            break
    if result.get("ok") is not False:
        result["stateAfter"] = summarize_task_state(before)
        result["verification"] = {"items": verified_items}
        result["verified"] = True
        result["applied"] = True
        result["ok"] = True
        remaining_daily = len(before["claimableDaily"]) if side in ("daily", "both") else 0
        remaining_weekly = len(before["claimableWeekly"]) if side in ("weekly", "both") else 0
        result["summary"] = {
            "claimed": verified_items, "claimedCount": len(verified_items),
            "dailyActive": before["dailyActive"], "weeklyActive": before["weeklyActive"],
            "remainingDaily": remaining_daily, "remainingWeekly": remaining_weekly,
        }
    return result


def _apply_one_action(client: Any, action: str, task_path: str, user_said: str,
                      material_id: int | None, wait_ms: int, throttle_ms: int,
                      result: dict[str, Any]) -> dict[str, Any]:
    before = read_action_state(client, action, wait_ms)
    plan = make_action_plan(action, before, material_id)
    result["plan"] = plan
    if not plan["allowed"]:
        result["ok"] = True
        result["blocked"] = True
        result["summary"] = {"action": action, "name": ACTION_META[action]["name"],
                             "blockedReasons": plan["blockedReasons"], "wouldWrite": False}
        return result
    guard_step(task_path, ACTION_META[action]["surface"])
    if action == "farm-harvest":
        farm_index = plan["farmIndex"]
        guard_step(task_path, ACTION_META[action]["surface"])
        time.sleep(max(0, throttle_ms) / 1000.0)
        enter_resp = send_xt(client, "", "1008_20260522_nf_2", {"fi": farm_index}, wait_ms, None)
        result["writes"].append({"action": action, "step": "enterFarm", "response": enter_resp})
        err, _ = response_error(enter_resp)
        fls = enter_resp.get("fls") if isinstance(enter_resp, dict) else None
        if err or not isinstance(fls, list):
            result["errors"].append(f"进入农场 {farm_index} 失败：{err or '缺少 fls'}")
            result["ok"] = False
            return result
        field_index = next((i for i, crop in enumerate(fls) if (_as_int(crop) or 0) > 0), None)
        if field_index is None:
            result["errors"].append(f"农场 {farm_index} 没有可收获作物")
            result["ok"] = False
            return result
        time.sleep(max(0, throttle_ms) / 1000.0)
        resp = send_xt(client, "", "1008_20260522_nf_3", {"fi": field_index}, wait_ms, None)
        result["writes"].append({"action": action, "step": "pickField", "fieldIndex": field_index,
                                 "response": resp})
        result["writeAttempted"] += 1
        err, ambiguous = response_error(resp)
        if err:
            if ambiguous:
                result["ambiguousWrite"] += 1
            result["errors"].append(f"农场收获失败：{err}")
            result["ok"] = False
            return result
        result["writeOk"] += 1
        time.sleep(max(0, throttle_ms) / 1000.0)
        after = read_action_state(client, action, wait_ms)
        verify_errors = verify_action_after(action, before, after, plan, field_index)
        if verify_errors:
            result["errors"].extend(verify_errors)
            result["ok"] = False
            result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
            return result
        result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
        result["verified"] = True
        result["applied"] = True
        result["ok"] = True
        result["summary"] = {"action": action, "name": ACTION_META[action]["name"],
                             "applied": True, "farmIndex": farm_index, "fieldIndex": field_index}
        return result
    req = plan["requests"][0]
    time.sleep(max(0, throttle_ms) / 1000.0)
    resp = send_xt(client, req["ext"], req["cmd"], req.get("payload") or {}, wait_ms, req.get("ciMode"))
    result["writes"].append({"action": action, "request": req, "response": resp})
    result["writeAttempted"] += 1
    err, ambiguous = response_error(resp)
    if err:
        if ambiguous:
            result["ambiguousWrite"] += 1
        result["errors"].append(f"{ACTION_META[action]['name']}失败：{err}")
        result["ok"] = False
        return result
    result["writeOk"] += 1
    time.sleep(max(0, throttle_ms) / 1000.0)
    after = read_action_state(client, action, wait_ms)
    verify_errors = verify_action_after(action, before, after, plan)
    if verify_errors:
        result["errors"].extend(verify_errors)
        result["ok"] = False
        result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
        return result
    result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
    result["verified"] = True
    result["applied"] = True
    result["ok"] = True
    result["summary"] = {"action": action, "name": ACTION_META[action]["name"], "applied": True}
    return result


def apply_action_or_all(client: Any, action: str, task_path: str, user_said: str,
                        material_id: int | None, wait_ms: int, throttle_ms: int,
                        result: dict[str, Any]) -> dict[str, Any]:
    actions = ["league-sign", "redbank", "source-gate", "goldbean", "starwheel", "ride", "farm-harvest"] \
        if action == "all-daily" else [action]
    finished_daily: set[int] = set()
    if action == "all-daily":
        task_state_before = read_task_state(client, wait_ms)
        result["taskStateBefore"] = summarize_task_state(task_state_before)
        finished_daily = {t["id"] for t in task_state_before["dailyTasks"] if t["finished"]}
    outcomes = []
    for name in actions:
        task_id = ACTION_META[name]["taskId"]
        if task_id in finished_daily:
            skipped = {
                "ok": True, "blocked": True, "skipped": True, "action": name,
                "writes": [], "errors": [], "plan": None,
                "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
                "writeUncertain": False, "verifiedByReadback": False,
                "summary": {"action": name, "name": ACTION_META[name]["name"],
                            "blockedReasons": ["日钻石任务已完成"], "wouldWrite": False},
            }
            outcomes.append(skipped)
            continue
        sub: dict[str, Any] = {
            "ok": False, "action": name, "writes": [], "errors": [], "plan": None,
            "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
            "writeUncertain": False, "verifiedByReadback": False,
        }
        try:
            sub = _apply_one_action(client, name, task_path, user_said, material_id,
                                    wait_ms, throttle_ms, sub)
        except Exception as exc:
            sub["ok"] = False
            sub["errors"].append(str(exc))
        outcomes.append(sub)
        result["writes"].extend(sub.get("writes") or [])
        result["errors"].extend(f"{ACTION_META[name]['name']}：{e}" for e in sub.get("errors") or [])
        result["writeAttempted"] += sub.get("writeAttempted", 0)
        result["writeOk"] += sub.get("writeOk", 0)
        result["ambiguousWrite"] += sub.get("ambiguousWrite", 0)
        if not sub.get("ok"):
            result["ok"] = False
            break
    result["outcomes"] = outcomes
    if result.get("ok") is not False:
        result["applied"] = any(o.get("applied") for o in outcomes)
        result["verified"] = all(o.get("verified") or o.get("blocked") for o in outcomes)
        result["ok"] = True
        result["summary"] = {
            "actions": [o.get("summary") for o in outcomes],
            "appliedCount": sum(1 for o in outcomes if o.get("applied")),
            "blockedCount": sum(1 for o in outcomes if o.get("blocked")),
        }
    return result

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.op == "info" and args.apply:
        print("提示：--op info 只读，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.op == "action" and not args.action:
        raise SystemExit("--op action 必须提供 --action")
    if args.op == "claim-active" and not args.apply:
        pass
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        try:
            guard_check(args.task)
        except Exception as exc:
            raise SystemExit(str(exc))

    out_path = WRITE_UTILS.assert_outside_repo(args.out, label="输出文件")
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-diamond-task/1", "generatedAt": started.isoformat(),
        "op": args.op, "action": args.action, "side": args.side,
        "readOnly": not args.apply, "applied": False, "plan": None,
        "stateBefore": None, "stateAfter": None, "writes": [],
        "verification": {}, "verified": False,
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0, "errors": [], "warnings": [],
    }
    client = None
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

        if args.op == "info":
            t1 = time.time()
            state = read_task_state(client, args.wait_ms)
            timings["readSec"] = round(time.time() - t1, 2)
            result["stateBefore"] = summarize_task_state(state)
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif args.op == "claim-active":
            if args.apply:
                result = apply_claim_active(client, args.task, args.user_said, args.side,
                                            args.wait_ms, args.throttle_ms, result)
            else:
                state = read_task_state(client, args.wait_ms)
                result["stateBefore"] = summarize_task_state(state)
                plan = make_claim_plan(state, args.side)
                result["plan"] = plan
                result["ok"] = True
                result["blocked"] = not plan["allowed"]
                result["summary"] = {
                    "wouldWrite": bool(plan["targets"]), "targets": plan["targets"],
                    "blockedReasons": plan["blockedReasons"],
                }
        elif args.op == "action":
            if args.apply:
                result = apply_action_or_all(client, args.action, args.task, args.user_said,
                                             args.material_id, args.wait_ms, args.throttle_ms, result)
            else:
                if args.action == "all-daily":
                    plans = []
                    for name in ["league-sign", "redbank", "source-gate", "goldbean",
                                 "starwheel", "ride", "farm-harvest"]:
                        st = read_action_state(client, name, args.wait_ms)
                        time.sleep(max(0, args.throttle_ms) / 1000.0)
                        plans.append(make_action_plan(name, st, args.material_id))
                    result["plan"] = plans
                    result["ok"] = True
                    result["summary"] = {"plans": plans}
                else:
                    st = read_action_state(client, args.action, args.wait_ms)
                    plan = make_action_plan(args.action, st, args.material_id)
                    result["plan"] = plan
                    result["ok"] = True
                    result["blocked"] = not plan["allowed"]
                    result["summary"] = plan["preview"]
                    result["blockedReasons"] = plan["blockedReasons"]
    except Exception as exc:
        result["ok"] = False
        result["errors"].append(str(exc))
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    result["timings"] = timings
    result["finishedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
    result.setdefault("ok", False)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    status = "OK" if result.get("ok") else "FAILED"
    print(f"{status} op={args.op} out={out_path}")
    summary = result.get("summary")
    if isinstance(summary, dict):
        for key in ("dailyActive", "weeklyActive", "claimableDaily", "claimableWeekly",
                    "unfinishedDaily", "unfinishedWeekly", "blockedReasons", "wouldWrite",
                    "targets", "claimedCount", "appliedCount", "blockedCount"):
            if key in summary:
                print(f"  {key}: {json.dumps(summary[key], ensure_ascii=False)}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
