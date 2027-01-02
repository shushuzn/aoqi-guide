"""经典/传奇竞技场（ArenaV3）标准接口包装。

协议（H5 `js/services/arenaservice.js`）：
- `16_24_A` 读取全局竞技场状态（`zao1` 经典竞技场、`zao2` 传奇竞技场）；
- `16_24_F {n:username, t:fieldIndex+1, p:rank}` 只读查看对手守阵；
- `16_24_E {p:目标排名, t:fieldIndex+1, i:是否系统养成, c:变化集ID, ci:变化集ID}`
  发起一次挑战；`c` 来自 `InteractHelper.getNewChangeSetId()`，`ci` 来自
  `ActUtil.getNewChangeSetId()`，响应携带 `br` 战报与 `z` 更新后的战区状态。

默认只读：`info` / `defend` / `fight` 预览；写操作必须显式
`--apply --user-said "<用户原话>"`，写前重读并检查次数/守阵/冷却，写后回读 `16_24_A`。
本脚本不修改阵型；结果 JSON 只写仓库外。
"""

from __future__ import annotations

import datetime as dt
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
from aoqi.arena import (  # noqa: E402,F401
    CMD_CHALLENGE,
    CMD_DEFEND,
    CMD_INFO,
    DEFAULT_OUT,
    ERROR_TEXT,
    EXT,
    FIELDS,
    ONCE_PRIZES,
    _as_bool,
    _as_int,
    _assert_outside,
    _classify_write,
    _response_error,
    _wrap_resp,
    build_parser,
    build_xt_js,
    make_plan,
    normalize_defend,
    normalize_field,
    normalize_info,
    normalize_once_prizes,
    parse_fight_result,
    parse_player,
    parse_players,
    summarize_info,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op in ("info", "defend"):
        print("提示：--op info/defend 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.op == "fight":
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, _ = WRITE_UTILS.validate_local_confirm_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    if args.op in ("defend", "fight") and args.target_rank is None:
        print(f"错误：--op {args.op} 必须提供 --target-rank", file=sys.stderr)
        return 2

    try:
        out_path = _assert_outside(args.out, "结果 JSON")
        battle_log_path = _assert_outside(args.battle_log_out, "战报路径")
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-arena/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "field": args.field,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "defend": None,
        "writes": [],
        "battleResult": None,
        "battleLogReport": None,
        "verification": {},
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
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

        def read_info() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_xt_js(EXT, CMD_INFO, None, args.wait_ms))
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_info(raw, args.field)

        def read_defend(rank: int, username: str) -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_xt_js(EXT, CMD_DEFEND, {
                "n": username, "t": args.field, "p": rank,
            }, args.wait_ms))
            timings["defendSec"] = round(timings.get("defendSec", 0.0) + time.time() - t1, 2)
            return normalize_defend(raw, rank, args.field)

        state = read_info()
        result["stateBefore"] = summarize_info(state)
        plan = make_plan(args.op, state, args.target_rank, args.field)
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif args.op == "claim-once" and not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "fieldName": state["fieldName"],
                "seasonTopRank": state["seasonTopRank"],
                "targets": [
                    {"idx": t["idx"], "serverZoneId": t["serverZoneId"], "desc": t["desc"]}
                    for t in plan.get("targets") or []
                ],
            }
        elif args.op == "claim-once":
            if not plan.get("allowed"):
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
            else:
                claimed: list[dict[str, Any]] = []
                current = read_info()
                result["stateBefore"] = summarize_info(current)
                replan = make_plan("claim-once", current, None, args.field)
                result["plan"] = replan
                if not replan.get("allowed"):
                    result["ok"] = True
                    result["blocked"] = True
                    result["summary"] = {"blockedReasons": replan.get("blockedReasons") or []}
                else:
                    all_ok = True
                    for target in replan["targets"]:
                        current = read_info()
                        target_now = next((p for p in current.get("oncePrizes") or []
                                           if p["idx"] == target["idx"] and p.get("canClaim")), None)
                        if target_now is None:
                            result["errors"].append(f"写前重读阻断：排名奖励 idx={target['idx']} 已不可领")
                            all_ok = False
                            break
                        req = target["request"]
                        resp = client.eval(build_xt_js(
                            req.get("ext") or EXT, req["cmd"], req.get("payload") or {},
                            args.wait_ms, with_ci=bool(req.get("withCi")),
                        ))
                        result["writes"].append({"request": req, "response": resp})
                        result["writeAttempted"] += 1
                        status = _classify_write(resp)
                        if status["ok"]:
                            result["writeOk"] += 1
                        elif status.get("ambiguous"):
                            result["ambiguousWrite"] += 1
                        err = _response_error(resp, status)
                        if err and not status.get("ambiguous"):
                            result["errors"].append(f"领取排名奖励 idx={target['idx']}失败：{err}")
                            all_ok = False
                            break
                        time.sleep(max(0, args.throttle_ms) / 1000.0)
                        after = read_info()
                        after_target = next((p for p in after.get("oncePrizes") or []
                                             if p["idx"] == target["idx"]), None)
                        if after_target is None or not after_target.get("claimed"):
                            prefix = "写响应不确定且" if status.get("ambiguous") else ""
                            result["errors"].append(f"{prefix}回读校验失败：排名奖励 idx={target['idx']} 未标记已领")
                            result["verified"] = False
                            result["ok"] = False
                            all_ok = False
                            result["stateAfter"] = summarize_info(after)
                            break
                        if status.get("ambiguous"):
                            result["ambiguousConfirmedWrite"] += 1
                        claimed.append({
                            "idx": target["idx"], "serverZoneId": target["serverZoneId"],
                            "desc": target["desc"], "response": resp,
                        })
                        result["stateAfter"] = summarize_info(after)
                    if all_ok:
                        after = read_info()
                        result["stateAfter"] = summarize_info(after)
                        result["verified"] = True
                        result["verifiedByReadback"] = True
                        result["ok"] = True
                    result["claimedOncePrizes"] = claimed
                    result["verification"] = {
                        "claimedCount": len(claimed),
                        "stateAfter": result.get("stateAfter"),
                    }
                    result["summary"] = {
                        "claimedCount": len(claimed),
                        "claimedOncePrizes": [
                            {"idx": c["idx"], "serverZoneId": c["serverZoneId"], "desc": c["desc"]}
                            for c in claimed
                        ],
                        "remainingClaimable": (result.get("stateAfter") or {}).get("claimableOncePrizes") or [],
                        "verified": bool(result.get("verified")),
                    }
        elif args.op == "defend":
            target = next((p for p in state.get("players") or []
                           if int(p.get("rank") or 0) == args.target_rank), None)
            if not plan.get("allowed") or target is None:
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": plan.get("blockedReasons") or ["目标排名不在对手列表"]}
            else:
                defend = read_defend(args.target_rank, target["username"])
                result["defend"] = defend
                result["ok"] = True
                result["summary"] = {
                    "fieldName": state["fieldName"], "targetRank": args.target_rank,
                    "nickName": defend["nickName"], "power": defend["power"],
                    "speed": defend["speed"], "petCount": defend["petCount"],
                    "hasHero": defend["hasHero"], "formationName": defend["formationId"],
                }
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "targetRank": args.target_rank,
                "fieldName": state["fieldName"],
                "myRank": state["myRank"],
                "remainingAttempts": state["remainingAttempts"],
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        else:
            current = read_info()
            result["stateBefore"] = summarize_info(current)
            replan = make_plan("fight", current, args.target_rank, args.field)
            result["plan"] = replan
            if not replan.get("allowed"):
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": replan.get("blockedReasons") or []}
            else:
                req = replan["request"]
                payload = dict(req.get("payload") or {})
                t1 = time.time()
                resp = client.eval(build_xt_js(
                    req.get("ext") or EXT, req["cmd"], payload, args.wait_ms,
                    arena_change_set=bool(req.get("arenaChangeSet")),
                ))
                timings["writeSec"] = round(time.time() - t1, 2)
                result["writes"].append({"request": req, "response": resp})
                result["writeAttempted"] += 1
                if isinstance(resp, dict) and isinstance(resp.get("br"), dict):
                    br = resp["br"]
                    result["battleLogReport"] = {
                        "battleId": br.get("bi"), "winnerRaw": br.get("win"),
                        "hasRounds": isinstance(br.get("fr"), (list, dict)) or isinstance(br.get("rl"), list),
                    }
                    if battle_log_path:
                        WRITE_UTILS.atomic_write_json(battle_log_path, br, indent=1)
                        result["battleLogPath"] = battle_log_path
                status = _classify_write(resp)
                if status["ok"]:
                    result["writeOk"] += 1
                elif status.get("ambiguous"):
                    result["ambiguousWrite"] += 1
                err = _response_error(resp, status)
                if err and not status.get("ambiguous"):
                    result["errors"].append(f"竞技场挑战失败：{err}")
                    result["ok"] = False
                if isinstance(resp, dict) and status["ok"]:
                    fr = parse_fight_result(resp)
                    result["battleResult"] = fr
                    if fr.get("ok") is False and fr.get("reason"):
                        result["errors"].append(f"挑战结果解析失败：{fr['reason']}")
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                after = read_info()
                result["stateAfter"] = summarize_info(after)
                used_delta = after["challengesUsedToday"] - current["challengesUsedToday"]
                rank_after = after["myRank"]
                if status.get("ambiguous"):
                    if used_delta == 1:
                        result["ambiguousConfirmedWrite"] = 1
                    verified = used_delta == 1
                else:
                    verified = status["ok"] and used_delta == 1
                result["verification"] = {
                    "challengesUsedDelta": used_delta,
                    "rankBefore": current["myRank"],
                    "rankAfter": rank_after,
                    "remainingAttemptsAfter": after["remainingAttempts"],
                }
                result["verified"] = bool(verified)
                result["verifiedByReadback"] = bool(verified)
                if not verified:
                    if status.get("ambiguous"):
                        result["errors"].append("写响应不确定且回读未确认挑战次数增加，禁止自动重试")
                    else:
                        result["errors"].append("挑战后回读校验失败：今日挑战次数未按预期 +1")
                write_reported_ok = bool(status["ok"] or (status.get("ambiguous") and used_delta == 1))
                result["ok"] = bool(write_reported_ok and verified and
                                    not (result["battleResult"] and result["battleResult"].get("ok") is False))
                result["summary"] = {
                    "win": (result.get("battleResult") or {}).get("win"),
                    "direct": (result.get("battleResult") or {}).get("direct"),
                    "rankBefore": current["myRank"],
                    "rankAfter": rank_after,
                    "challengesUsedDelta": used_delta,
                    "remainingAttemptsAfter": after["remainingAttempts"],
                    "verified": result["verified"],
                    "ambiguousConfirmedWrite": result["ambiguousConfirmedWrite"],
                }
                if result["ambiguousWrite"] and result["ambiguousConfirmedWrite"]:
                    result.setdefault("warnings", []).append("写响应不确定，已通过回读确认成功")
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
    verified_value = result.get("verified")
    result = WRITE_UTILS.finalize_write_result(result)
    if verified_value is not None:
        result["verifiedByReadback"] = bool(verified_value)
    if "ok" not in result:
        result["ok"] = False
    try:
        WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    except Exception as exc:
        print(f"错误：写入结果失败：{exc}", file=sys.stderr)
        return 2
    print(out_path)
    if not result.get("ok"):
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
        return 2
    if result.get("blocked"):
        for reason in (result.get("summary") or {}).get("blockedReasons") or []:
            print(f"阻断：{reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
