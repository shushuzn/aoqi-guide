"""精灵基础操作接口包装（PJXExtension：治疗、跟随、改名）。

协议来源（H5 客户端 pet 数据服务、背包/精灵面板、PetClient）：
- `2_1_10 {}`：读取背包精灵列表（`pl/pps/fpid/ppc`）；客户端 `PetDataService` 提供精灵
  `curHp/maxHp/level/name/nameAuto/customName/isRentPet`，对应 `2_1_10` 原始 `chp` 与 `PetBuild` 计算出的血量上限。
- `2_1_17`（payload `null`）：非 VIP 一键治疗全部非租借背包精灵，金币费用按客户端公式
  `sum(ceil(0.4 * level * (maxHp - curHp) / maxHp))` 计算；VIP 客户端改用 `QiQiExtension` `27_4 {}` 免费治疗；
  VIP 周年期间非 VIP 也可直接发 `2_1_17` 免费治疗。
- `2_1_12 {id}`：设置跟随精灵（`id=0` 取消跟随），回包含 `fpid`，客户端 `PetDataService.getCurFollowPetId()` 随之更新。
- `2_1_30 {petId, name}`：修改精灵名；回包 `r` 缺省或为 1 表示成功，`r=6` 表示名字有违规字符。
- `2_1_R {pi:<id>}`：读取单只精灵详情，回包 `p` 含 `chp` 与 `customName/n`，用于写后回读。

行为：
- `--op info` 只读列出背包精灵血量、受伤数、治疗金币费用、跟随精灵与金币余额；
- `--op heal` 默认只读预览，写操作必须显式 `--apply --user-said <用户原话>`；
  非 VIP 校验金币余额足够，写后逐只 `2_1_R` 回读 `chp >= maxHp`，失败即停不重试；
- `--op follow --pet-id N` 设置跟随（0 取消跟随），写后回读 `fpid` 与客户端状态；
- `--op rename --pet-id N --name 新名字` 改名，写后 `2_1_R` 回读名称；
- 结果只写仓库外 JSON。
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
from aoqi.pet_basic import (  # noqa: E402,F401
    CMD_CHANGE_NAME,
    CMD_HEAL_BATCH,
    CMD_LOAD_PACK,
    CMD_QQ_VIP_HEAL,
    CMD_SET_FOLLOW,
    CMD_VIEW_SINGLE,
    DEFAULT_OUT,
    NAME_CONFLICT_CODE,
    PET_EXT,
    QQ_EXT,
    _as_bool,
    _as_int,
    _classify_response,
    _pet_by_id,
    _response_error,
    build_parser,
    build_read_js,
    build_view_js,
    build_xt_js,
    heal_cost_for_pet,
    make_follow_plan,
    make_heal_plan,
    make_plan,
    make_rename_plan,
    normalize_pet,
    normalize_state,
    parse_view_pet,
    pet_display_name,
    summarize_state,
    validate_pet_name,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-pet-basic/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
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

        def read_state() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_read_js())
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_state(raw)

        def send_xt(req: dict[str, Any]) -> Any:
            t1 = time.time()
            resp = client.eval(build_xt_js(req["ext"], req["cmd"], req.get("payload"), args.wait_ms))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        def view_pet(pet_id: int) -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_view_js(pet_id, args.wait_ms))
            timings["viewSec"] = round(timings.get("viewSec", 0.0) + time.time() - t1, 2)
            return parse_view_pet(raw)

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        plan = make_plan(args.op, state, args.pet_id, args.name)
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "mode": plan.get("mode"),
                "cost": plan.get("cost"),
                "targets": len(plan.get("targets") or []),
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif args.op == "heal":
            current = read_state()
            replan = make_heal_plan(current)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法治疗"])
                )
                result["ok"] = False
            else:
                planned_targets = list(replan.get("targets") or [])
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "heal")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "heal")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"精灵治疗失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    bad = []
                    verified_pets = []
                    for target in planned_targets:
                        raw_pet = view_pet(int(target["id"]))
                        hp_after = _as_int(raw_pet.get("chp"))
                        max_hp = int(target["maxHp"])
                        if hp_after is None:
                            bad.append(f"id={target['id']} 回读缺少 chp")
                        elif hp_after < max_hp:
                            bad.append(f"id={target['id']} 回读 chp={hp_after} < maxHp={max_hp}")
                        else:
                            verified_pets.append({
                                "id": target["id"], "name": target["name"],
                                "hpBefore": target["curHp"], "hpAfter": hp_after, "maxHp": max_hp,
                            })
                    result["verification"] = {"mode": replan.get("mode"), "pets": verified_pets}
                    if bad:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(f"{prefix}精灵治疗回读校验失败：" + "；".join(bad))
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True
                        try:
                            result["stateAfter"] = summarize_state(read_state())
                        except Exception as exc:
                            result["stateAfterError"] = str(exc)
                        result["summary"] = {
                            "mode": replan.get("mode"),
                            "cost": replan.get("cost"),
                            "healedCount": len(verified_pets),
                            "pets": verified_pets,
                        }
                        result["ok"] = True
        elif args.op == "follow":
            current = read_state()
            replan = make_follow_plan(current, args.pet_id)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法设置跟随"])
                )
                result["ok"] = False
            else:
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "follow")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "follow")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"设置跟随失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    state_after = read_state()
                    target_id = int(args.pet_id or 0)
                    fpid_resp = _as_int(resp.get("fpid")) if isinstance(resp, dict) else None
                    follow_after = state_after.get("followPetId")
                    checks = []
                    if fpid_resp is not None and fpid_resp != target_id:
                        checks.append(f"回包 fpid={fpid_resp} 与目标 {target_id} 不一致")
                    if not state_after.get("followKnown"):
                        checks.append("回读跟随状态未知")
                    elif int(follow_after or 0) != target_id:
                        checks.append(f"回读 followPetId={follow_after} 与目标 {target_id} 不一致")
                    result["verification"] = {
                        "targetId": target_id, "followBefore": plan.get("followBefore"),
                        "responseFpid": fpid_resp, "followAfter": follow_after,
                    }
                    result["stateAfter"] = summarize_state(state_after)
                    if checks:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(f"{prefix}设置跟随回读校验失败：" + "；".join(checks))
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True
                        result["summary"] = {
                            "targetId": target_id, "followBefore": plan.get("followBefore"),
                            "followAfter": follow_after,
                        }
                        result["ok"] = True
        else:  # rename
            current = read_state()
            replan = make_rename_plan(current, args.pet_id, args.name)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法改名"])
                )
                result["ok"] = False
            else:
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "rename")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "rename")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"精灵改名失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    raw_pet = view_pet(int(args.pet_id or 0))
                    name_after = pet_display_name(raw_pet)
                    result["verification"] = {
                        "petId": int(args.pet_id or 0), "nameBefore": plan.get("nameBefore"),
                        "nameAfter": name_after, "targetName": args.name,
                    }
                    if name_after != args.name:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(
                            f"{prefix}精灵改名回读校验失败：回读名称 {name_after!r} 与目标 {args.name!r} 不一致"
                        )
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True
                        try:
                            result["stateAfter"] = summarize_state(read_state())
                        except Exception as exc:
                            result["stateAfterError"] = str(exc)
                        result["summary"] = {
                            "petId": int(args.pet_id or 0),
                            "nameBefore": plan.get("nameBefore"), "nameAfter": name_after,
                        }
                        result["ok"] = True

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
    if result.get("summary") and isinstance(result["summary"], dict):
        for key in ("count", "injuredCount", "totalHealCost", "followPetId", "cost", "healedCount", "blockedReasons"):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
