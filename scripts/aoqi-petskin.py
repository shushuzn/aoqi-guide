"""精灵皮肤接口包装（ChangePetSkinService，PetSkinExtension `1020_*`）。

协议来源（H5 客户端 `ChangePetSkinService` / `Cpsv3Client` / `Cpsv3Controller`）：
- `1020_0`（payload null）返回 `gs` 数组：每项 `{g, tr, hg, hs}`，`g` 为配置皮肤组
  索引（1 基，客户端 `valueOfId(g)` 对应 `getAllPetSkins()[g-1]`），字段分别表示
  试用中、已拥有、已领取分享奖励；
- 客户端通过 `ChangePetSkinService.getSwitchSkinPetRaceIds(raceId, true)` 判断精灵
  可切换的 raceId（首项为本体 raceId，其余为同组皮肤 raceId），用皮肤配置的
  `price`、`tryingCardId`、`exchangingMaterial` 与 `ItemService.getMyItemQuantityById`
  校验购买/体验卡/兑换材料数量；
- 写命令：
  - `1020_1 {pi,si}` 切换已拥有/试用中的皮肤（`si` 为目标 raceId，可切回本体）；
  - `1020_3 {pi,si}` 使用体验卡试用皮肤；
  - `1020_0_0 {si}` 钻石购买皮肤（`si` 用皮肤组 canonical `raceId`）；
  - `1020_0_1 {si}` 皮肤币兑换皮肤（`si` 用皮肤组 canonical `raceId`）；
  - `1020_2 {si}` 领取皮肤分享奖励（`si` 用皮肤组 canonical `raceId`）。

行为：
- `--op info` 只读读取 `1020_0` 与皮肤配置/背包精灵，列出已拥有、试用中与已领分享
  奖励的皮肤及每个精灵可切换/可试用/可购买/可兑换的皮肤；
- `switch|try|buy|exchange|share` 默认只读预览；写操作必须显式
  `--apply --user-said <用户原话>`，写前重读 `1020_0` 并重新生成计划，逐项校验
  精灵/皮肤组/拥有状态/余额/材料/钻石，写后重新读取 `1020_0` 并用 `2_1_R {pi}`
  回读当前皮肤，回读不一致或失败立即停止不重试；
- 结果只写仓库外 JSON。
"""

from __future__ import annotations

import datetime as dt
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
from aoqi.petskin import (  # noqa: E402,F401
    CMD_BUY,
    CMD_EXCHANGE,
    CMD_INFO,
    CMD_SHARE,
    CMD_SWITCH,
    CMD_TRY,
    CMD_VIEW_SINGLE,
    DEFAULT_OUT,
    GUARD,
    PET_EXT,
    REPO,
    SKIN_EXT,
    _as_flag,
    _as_int,
    _canonical_race,
    _classify_response,
    _group_flags,
    _option_by_race,
    _pet_by_id,
    _response_error,
    _skin_meta_by_race,
    _verify_common,
    build_parser,
    build_read_js,
    build_view_js,
    build_xt_js,
    compact_plan,
    guard_check_exchange,
    guard_exchange_step,
    make_plan,
    normalize_option,
    normalize_skin,
    normalize_state,
    parse_view_pet,
    pet_view_race_id,
    summarize_state,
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
    if args.apply and args.op == "exchange":
        if not args.task or not os.path.isfile(args.task):
            print("错误：皮肤币兑换必须提供已存在的 --task 任务契约（kind:select 已批准，仓库外）", file=sys.stderr)
            return 2
        try:
            WRITE_UTILS.assert_outside_repo(args.task, label="任务契约", repo_root=REPO)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        guard_check_exchange(args.task, args.user_said)

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-petskin/1",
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
            raw = client.eval(build_read_js(args.wait_ms))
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
        plan = make_plan(args.op, state, args.pet_id, args.skin_race_id)
        result["plan"] = compact_plan(plan)

        if args.op == "info":
            result["ok"] = True
            result["summary"] = {
                "account": result["stateBefore"]["account"],
                "petCount": result["stateBefore"]["petCount"],
                "petsWithSkinCount": result["stateBefore"]["petsWithSkinCount"],
                "diamond": result["stateBefore"]["diamond"],
                "skinGroupCount": result["stateBefore"]["skinGroupCount"],
                "visibleSkinCount": result["stateBefore"]["visibleSkinCount"],
            }
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "petId": plan.get("petId"),
                "targetRaceId": plan.get("skinRaceId"),
                "canonicalRaceId": plan.get("canonicalRaceId"),
                "targetName": plan.get("targetName"),
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        else:
            current = read_state()
            replan = make_plan(args.op, current, args.pet_id, args.skin_race_id)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法执行皮肤操作"])
                )
                result["ok"] = False
            else:
                if args.op == "exchange":
                    target_name = str(replan.get("targetName") or replan.get("skinRaceId") or "").strip()
                    guard_exchange_step(args.task, f"兑换：{target_name}")
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp)
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp)
                if err and not status["ambiguous"]:
                    result["errors"].append(f"皮肤操作失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    checks: list[str] = []
                    state_after = read_state()
                    result["stateAfter"] = summarize_state(state_after)
                    if args.op == "switch":
                        raw_pet = view_pet(int(args.pet_id or 0))
                        race_after = pet_view_race_id(raw_pet)
                        state_pet = _pet_by_id(state_after, int(args.pet_id or 0))
                        state_race = state_pet["raceId"] if state_pet else None
                        if race_after is None:
                            checks.append("2_1_R 回读缺少 r")
                        elif race_after != int(args.skin_race_id or 0):
                            checks.append(
                                f"2_1_R 回读 raceId={race_after} 与目标 {args.skin_race_id} 不一致"
                            )
                        if state_pet is None:
                            checks.append(f"状态回读找不到精灵 id={args.pet_id}")
                        elif state_race != int(args.skin_race_id or 0):
                            checks.append(
                                f"背包状态 raceId={state_race} 与目标 {args.skin_race_id} 不一致"
                            )
                        result["verification"] = {
                            "petId": int(args.pet_id or 0),
                            "raceIdBefore": replan.get("raceIdBefore"),
                            "raceIdAfter": race_after,
                            "stateRaceIdAfter": state_race,
                            "targetRaceId": int(args.skin_race_id or 0),
                            "targetName": replan.get("targetName"),
                            "isOriginal": replan.get("isOriginal"),
                        }
                    elif args.op == "try":
                        raw_pet = view_pet(int(args.pet_id or 0))
                        race_after = pet_view_race_id(raw_pet)
                        state_pet = _pet_by_id(state_after, int(args.pet_id or 0))
                        state_race = state_pet["raceId"] if state_pet else None
                        opt_after = _option_by_race(state_pet, int(args.skin_race_id or 0)) if state_pet else None
                        trying_after = opt_after.get("trying") if opt_after else None
                        card_id = replan.get("tryingCardId")
                        card_before = replan.get("tryingCardQtyBefore")
                        card_after = state_after["itemQty"].get(str(card_id)) if card_id else None
                        if race_after is None:
                            checks.append("2_1_R 回读缺少 r")
                        elif race_after != int(args.skin_race_id or 0):
                            checks.append(
                                f"2_1_R 回读 raceId={race_after} 与体验目标 {args.skin_race_id} 不一致"
                            )
                        if state_pet is None:
                            checks.append(f"状态回读找不到精灵 id={args.pet_id}")
                        elif state_race != int(args.skin_race_id or 0):
                            checks.append(
                                f"背包状态 raceId={state_race} 与体验目标 {args.skin_race_id} 不一致"
                            )
                        if trying_after is not True:
                            checks.append(f"1020_0 回读 trying={trying_after!r}，未标记试用中")
                        if card_before is None or card_after is None:
                            checks.append(f"体验卡库存回读缺失（id={card_id}）")
                        elif card_after != card_before - 1:
                            checks.append(
                                f"体验卡库存 before={card_before} after={card_after}，未按预期减 1"
                            )
                        result["verification"] = {
                            "petId": int(args.pet_id or 0),
                            "raceIdBefore": replan.get("raceIdBefore"),
                            "raceIdAfter": race_after,
                            "stateRaceIdAfter": state_race,
                            "targetRaceId": int(args.skin_race_id or 0),
                            "tryingAfter": trying_after,
                            "tryingCardId": card_id,
                            "cardQtyBefore": card_before,
                            "cardQtyAfter": card_after,
                        }
                    elif args.op == "buy":
                        g = replan["target"]["groupIndex"]
                        owned_after, trying_after, shared_after, _ = _group_flags(state_after, int(g))
                        diamond_after = state_after.get("diamond")
                        price = replan.get("price")
                        if owned_after is not True:
                            checks.append(f"1020_0 回读 owned={owned_after!r}，未标记已拥有")
                        if diamond_after is None or price is None:
                            checks.append("钻石余额或价格回读缺失")
                        elif diamond_after != int(replan.get("diamondBefore") or 0) - int(price):
                            checks.append(
                                f"钻石余额 before={replan.get('diamondBefore')} after={diamond_after}，"
                                f"未按价格 {price} 扣减"
                            )
                        result["verification"] = {
                            "targetRaceId": replan.get("canonicalRaceId"),
                            "ownedAfter": owned_after,
                            "price": price,
                            "diamondBefore": replan.get("diamondBefore"),
                            "diamondAfter": diamond_after,
                        }
                    elif args.op == "exchange":
                        g = replan["target"]["groupIndex"]
                        owned_after, trying_after, shared_after, _ = _group_flags(state_after, int(g))
                        mat_id = replan.get("materialId")
                        mat_num = replan.get("materialNum")
                        mat_before = replan.get("materialQtyBefore")
                        mat_after = state_after["itemQty"].get(str(mat_id)) if mat_id else None
                        if owned_after is not True:
                            checks.append(f"1020_0 回读 owned={owned_after!r}，未标记已拥有")
                        if mat_before is None or mat_after is None:
                            checks.append(f"兑换材料库存回读缺失（id={mat_id}）")
                        elif mat_after != int(mat_before) - int(mat_num or 0):
                            checks.append(
                                f"兑换材料库存 before={mat_before} after={mat_after}，"
                                f"未按数量 {mat_num} 扣减"
                            )
                        result["verification"] = {
                            "targetRaceId": replan.get("canonicalRaceId"),
                            "ownedAfter": owned_after,
                            "materialId": mat_id,
                            "materialNum": mat_num,
                            "materialQtyBefore": mat_before,
                            "materialQtyAfter": mat_after,
                        }
                    elif args.op == "share":
                        g = replan["target"]["groupIndex"]
                        owned_after, trying_after, shared_after, _ = _group_flags(state_after, int(g))
                        if shared_after is not True:
                            checks.append(f"1020_0 回读 shared={shared_after!r}，分享奖励未标记已领")
                        result["verification"] = {
                            "targetRaceId": replan.get("canonicalRaceId"),
                            "ownedBefore": replan.get("ownedBefore"),
                            "sharedAfter": shared_after,
                        }
                    _verify_common(result["errors"], checks)
                    if checks:
                        if status["ambiguous"]:
                            result["errors"].append("写响应不确定且回读校验未通过")
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        result["ok"] = True
                        result["summary"] = compact_plan(replan) | {
                            "verified": True,
                        }
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True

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
        for key in (
            "ownedCount", "tryingCount", "sharedPrizeCount", "petCount",
            "petsWithSkinCount", "wouldWrite", "petId", "targetRaceId",
            "canonicalRaceId", "targetName", "blockedReasons",
        ):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
