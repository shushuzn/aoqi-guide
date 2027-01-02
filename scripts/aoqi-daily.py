"""每日签到与每日活跃奖励接口包装（SignGetPrize / TimelinessActExtension）。

协议来源：
- 常驻签到活动 SignGetPrize（ACT_ID=5784，CONFIGURE_KEY="signgetprize"）：
  ClientSA `1019_0 {ai:5784}` 读取签到天数 t、今日是否签到 hs、奖励领取状态 `b<serverIndex>.oo`；
  `1019_4 {ai:5784, name:"sign"}` 今日签到；
  `1019_1 {ai:5784, bi:<serverIndex>, ci}` 领取固定奖励（当前仅第 11 天「万变红星*1」为固定奖励）；
  `1019_1 {ai:5784, bi:<serverIndex>, ch:<choice>, ci}` 领取任选奖励（任选默认只标记 needsSelect，不自动领取）；
  `1019_1` 回包回调接收 `(resp, ci)`，官方 `ClientSA.requestR` 会为全部 1019_1 请求补 `ci`，
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
- 每日活跃/周活跃奖励（TimelinessActExtension，`DiamondTaskClient`）：
  `1008_20170623_dt_0` 读取 `av` 今日活跃、`wav` 本周活跃、`bi` 今日奖励领取状态、`wbi` 本周奖励领取状态；
  `1008_20170623_dt_1 {ci, bi}` 领取今日活跃档位奖励；
  `1008_20170623_dt_2 {ci, bi}` 领取本周活跃档位奖励；
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
  今日活跃阈值为 [10, 20, 30, 60, 100]，本周活跃阈值为 [150, 300, 600, 900, 1200]。

行为：
- 默认只读预览；任何写操作必须显式 `--apply --user-said <用户原话>`；
- `--op info`：只读汇总签到状态、每日/周活跃奖励可领与已领状态，签到状态同时解析 `po`/`pg` 精灵状态数组；
- `--op sign`：今日签到（已签或已满 11 天时阻断；写后回读 hs/t 校验）；
- `--op claim`：只领取固定奖励（签到第 11 天固定奖励 + 今日/本周活跃奖励）；
  任选签到奖励只列出 needsSelect，不发送 `ch`；写前校验、逐笔回读状态，任一失败立即停止且不重试；
- `--op select`：签到任选奖励标准包装；
  第 1/3/5/7/9 天官方面板直接选 `1019_1 {ai:5784, bi:<serverIndex>, ch:<optionIndex>, ci}`（80 精灵选项 + index 80 材料补偿）；
  第 2/4/6/8/10 天官方走 StrengthenCombo 神运极品面板（`ActStrengthenPayment.doPay`）：选中 target 时
  `1019_1 {ai:5784, bi, ch:0, pi:<目标精灵实例 id>, ci}`，材料补偿 `1019_1 {ai:5784, bi, ch:1, pi:-1, ci}`，
  `ci` 由 `AQLib.ActUtil.getNewChangeSetId()` 生成；选项按官方 `SignGetPrize` 配置生成，PetOpen/PetGain 选项按 `po`/`pg`
  标注已开启/已获得并阻断，PetOpen 按 `docs/data/pet-evo-config.json` 的 `evoType`/`cmdEvoId` 区分直接新获得
  （`1022_1 {pi:-1, ch:0}`）与需前置（`evoType=2`，`1022_1 {pi:<前置实例>, ch:1}`）；选择 PetOpen/PetGain 前必须
  实时刷新背包+仓库拥有缓存（`aoqi-preclaim-refresh.py` 门禁，失败零写入中止），PetOpen 写后串接 `1022_1` 完成实际获得，
  最终回读要求签到奖励已领、`pg[petIndex]=true` 且实时背包/仓库出现目标精灵；
  默认只读列出待选档位/选项；`--apply --user-said` 需 `kind:select` 已批准契约与 `--select-task`，
  按 `aoqi-op-guard.py step --surface "选TA：<选项名>"`（神运极品带目标精灵实例）门禁发送，写后回读 `bX.oo`，
  神运极品校验目标精灵 `checkPetIsReachCombo is true`（缺失/未知即阻断，不得跳过）；
  状态输出只保留选项数量，完整选项表仅在 `--op select` 计划/预览按需生成；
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
from aoqi.daily_core import (  # noqa: E402,F401
    _PET_ACQUIRE_MOD,
    DAILY_CMD_INFO,
    DAILY_ERRORS,
    DEFAULT_OUT,
    DEFAULT_OWNED_MAX_AGE_SEC,
    DEFAULT_OWNED_PATH,
    PET_EVO_CONFIG_PATH,
    REPO,
    SIGN_ACT_ID,
    SIGN_CMD_BONUS,
    SIGN_CMD_INFO,
    SIGN_COMMON_ENHANCE_COMBO,
    SIGN_COMMON_ENHANCE_RACES,
    SIGN_EXT,
    SIGN_PET_RACE_IDS,
    _as_int,
    _classify_response,
    _load_pet_acquire_utils,
    _owned_cache_freshness,
    _response_error,
    build_parser,
    build_read_js,
    build_sign_select_options,
    build_xt_js,
    guard_select_step,
    item_still_claimable,
    load_owned_pets,
    load_owned_races,
    load_pet_evo_config,
    load_pet_evo_module,
    load_preclaim_module,
    make_claim_plan,
    make_plan,
    make_select_plan,
    make_sign_plan,
    normalize_bag_pets,
    normalize_daily_state,
    normalize_sign_state,
    normalize_state,
    read_live_owned_snapshot,
    sign_option_aliases,
    sign_pet_index,
    summarize_state,
    validate_live_strengthen_target,
    verify_claim_item,
    verify_live_pet_owned,
    verify_select_claim_opened,
    verify_sign_write,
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
    select_args = (args.select_index is not None or args.select_choice is not None
                   or args.select_race is not None or args.select_option is not None
                   or args.select_pet_id is not None or args.select_prereq_id is not None
                   or bool(args.select_task))
    if args.op != "select" and select_args:
        print("错误：--select-* 参数只能配合 --op select 使用", file=sys.stderr)
        return 2
    if args.op == "select":
        if args.select_index is None and (args.select_choice or args.select_race is not None
                                          or args.select_option is not None
                                          or args.select_pet_id is not None
                                          or args.select_prereq_id is not None):
            print("错误：指定 --select-choice/--select-race/--select-option/--select-pet-id/"
                  "--select-prereq-id 时必须同时提供 --select-index", file=sys.stderr)
            return 2
        if args.apply:
            if args.select_index is None:
                print("错误：--op select --apply 必须提供 --select-index", file=sys.stderr)
                return 2
            if not str(args.select_choice or "").strip():
                print("错误：--op select --apply 必须提供 --select-choice（界面选项名）", file=sys.stderr)
                return 2
            if not str(args.select_task or "").strip() or not os.path.isfile(args.select_task):
                print("错误：--op select --apply 必须提供存在的 --select-task 任务契约文件", file=sys.stderr)
                return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-daily/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
        "summary": {},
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
            resp = client.eval(build_xt_js(
                req["ext"], req["cmd"], req.get("payload") or {},
                args.wait_ms, bool(req.get("withCi")),
            ))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        pre_live_entries = None
        pre_live_preclaim = None
        if args.op == "select" and args.apply and args.select_index is not None:
            prize = next((p for p in (state.get("sign", {}).get("prizes") or [])
                          if int(p.get("serverIndex", -1)) == int(args.select_index)), None)
            if prize and int(prize.get("day") or 0) in (1, 3, 5, 7, 9):
                try:
                    pre_live_preclaim = load_preclaim_module()
                    pre_live_entries, pre_refresh = read_live_owned_snapshot(
                        client, pre_live_preclaim, args.wait_ms, timings, args.owned_cache,
                        source="aoqi-daily select preclaim",
                    )
                    result["ownedRefresh"] = pre_refresh
                except Exception as exc:
                    raise RuntimeError(
                        f"写前拥有精灵实时刷新/校验失败，已中止写入：{exc}"
                    ) from exc
        plan = make_plan(
            args.op, state, select_index=args.select_index, select_choice=args.select_choice,
            select_race=args.select_race, select_option=args.select_option,
            select_pet_id=args.select_pet_id, select_prereq_id=args.select_prereq_id,
            select_owned_path=args.owned_cache,
        )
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
                "items": len(plan.get("items") or []),
                "pendingSelect": plan.get("pendingSelect") or [],
                "target": plan.get("target"),
                "options": plan.get("options") or [],
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {
                "blockedReasons": plan.get("blockedReasons") or [],
                "pendingSelect": plan.get("pendingSelect") or [],
                "options": plan.get("options") or [],
            }
        elif args.op == "sign":
            req = plan["request"]
            resp = send_xt(req)
            result["writes"].append({"request": req, "response": resp})
            result["writeAttempted"] += 1
            status = _classify_response(resp)
            if status["ok"]:
                result["writeOk"] += 1
            elif status["ambiguous"]:
                result["ambiguousWrite"] += 1
            err = _response_error(resp)
            if err and not status["ambiguous"]:
                result["errors"].append(f"签到失败：{err}")
                result["ok"] = False
            else:
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                state_after = read_state()
                result["stateAfter"] = summarize_state(state_after)
                verified, verr = verify_sign_write(state_after, "sign", state)
                result["verified"] = verified
                if not verified:
                    msg = verr or "签到回读校验失败"
                    if status["ambiguous"]:
                        msg = f"写响应不确定且{msg}"
                    result["errors"].append(msg)
                    result["ok"] = False
                else:
                    result["applied"] = True
                    result["summary"] = result["stateAfter"]
                    result["ok"] = True
                    if status["ambiguous"]:
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
        elif args.op == "select":
            target = plan.get("target")
            current = read_state()
            live_reason = validate_live_strengthen_target(current, target) if target else None
            if not target or not item_still_claimable(current, target) or live_reason:
                result["stateAfter"] = summarize_state(current)
                reason = live_reason or "写前重读已不可领取或已领取"
                result["blocked"] = True
                result["blockedReasons"] = [f"写前重读：{reason}"]
                result["summary"] = {"wouldWrite": False, "blockedReasons": result["blockedReasons"]}
                result["ok"] = True
            else:
                preclaim = None
                pet_evo = None
                if target.get("selectKind") in ("PetOpen", "PetGain"):
                    try:
                        preclaim = pre_live_preclaim or load_preclaim_module()
                        pet_evo = load_pet_evo_module()
                        if pre_live_entries is not None:
                            live_entries = pre_live_entries
                        else:
                            live_entries, refresh = read_live_owned_snapshot(
                                client, preclaim, args.wait_ms, timings, args.owned_cache,
                                source="aoqi-daily select preclaim",
                            )
                            result["ownedRefresh"] = refresh
                        if target.get("selectKind") == "PetOpen":
                            entry = load_pet_evo_config().get(str(target.get("raceId")))
                            if not isinstance(entry, dict):
                                raise RuntimeError(f"缺少 raceId={target.get('raceId')} 官方 evo 配置")
                            evo_type = entry.get("evoType")
                            if evo_type == 1:
                                evo_arg: int | None = -1
                            elif evo_type in (2, 3):
                                evo_arg = (int(target["prereqId"])
                                           if target.get("prereqExplicit") else None)
                            else:
                                raise RuntimeError(f"不支持的 PetOpen evoType={evo_type!r}")
                            target["evoPlan"] = pet_evo.plan_evolve(
                                entry, live_entries, int(target["raceId"]), evo_arg,
                            )
                    except Exception as exc:
                        result["errors"].append(
                            f"写前拥有精灵实时刷新/校验失败，已中止写入：{exc}"
                        )
                        result["ok"] = False
                        target = None
                if target is not None:
                    try:
                        guard_select_step(args.select_task, target["guardChoice"])
                    except Exception as exc:
                        result["errors"].append(str(exc))
                        result["ok"] = False
                        target = None
                if target is not None:
                    req = target["request"]
                    t0 = time.time()
                    try:
                        resp = send_xt(req)
                    except Exception as exc:
                        resp = None
                        result["errors"].append(f"{target['label']} 写请求异常：{exc}")
                    timings["writeSec"] = round(time.time() - t0, 2)
                    status = WRITE_UTILS.classify_write_resp(resp, require_r=True)
                    result["writes"].append({
                        "kind": "signSelect", "day": target["day"], "choice": target["choice"],
                        "request": req, "response": resp, "class": status,
                    })
                    sign_write = result["writes"][-1]
                    result["writeAttempted"] += 1
                    result["writeOk"] += 1 if status["ok"] else 0
                    result["ambiguousWrite"] += 1 if status["ambiguous"] else 0
                    if status["ok"]:
                        result["ok"] = True
                    elif status["definiteFail"]:
                        result["errors"].append(
                            f"{target['label']} 写入失败：{status.get('error') or 'server r!=1'}"
                        )
                        result["ok"] = False
                    else:
                        result["warnings"].append(
                            f"{target['label']} 写响应不确定（{status.get('error') or 'unknown'}），继续只读回读确认"
                        )
                    if status["ok"] or status["ambiguous"]:
                        result["verified"] = False
                        time.sleep(max(0, args.throttle_ms) / 1000.0)
                        current = read_state()
                        result["stateAfter"] = summarize_state(current)
                        opened_ok, opened_err = verify_select_claim_opened(current, target)
                        if not opened_ok:
                            prefix = "写响应不确定且" if status["ambiguous"] else ""
                            result["errors"].append(
                                f"{target['label']} {prefix}回读校验失败：{opened_err or '未知原因'}"
                            )
                            result["ok"] = False
                        else:
                            evo_ok = True
                            evo_errs: list[str] = []
                            evo_info: dict[str, Any] | None = None
                            live_pets_after: list[dict[str, Any]] | None = None
                            select_kind = target.get("selectKind")
                            if select_kind == "PetOpen":
                                pi = target.get("petIndex")
                                pg = current["sign"].get("petGet") or []
                                pg_ok = pi is not None and int(pi) < len(pg) and bool(pg[int(pi)])
                                if not pg_ok:
                                    try:
                                        t0 = time.time()
                                        ar = client.eval(pet_evo.build_apply_js(target.get("evoPlan") or {}, args.wait_ms))
                                        timings["evoWriteSec"] = round(time.time() - t0, 2)
                                    except Exception as exc:
                                        ar = None
                                        evo_ok = False
                                        evo_errs.append(f"1022_1 调用失败：{exc}")
                                    if ar is not None:
                                        if not isinstance(ar, dict):
                                            evo_ok = False
                                            evo_errs.append("1022_1 调用返回非对象")
                                        else:
                                            evo_plan = target.get("evoPlan") or {}
                                            js_errors = list(ar.get("errors") or [])
                                            other_errors = [
                                                e for e in js_errors
                                                if not str(e).startswith("1022_1 写入失败: ")
                                                and not str(e).startswith("构造/发送 1022_1 失败: ")
                                            ]
                                            attempted = int(ar.get("writeAttempted") or 0)
                                            writ_ok_n = int(ar.get("writeOk") or 0)
                                            ambiguous = int(ar.get("ambiguousWrite") or 0)
                                            result["writeAttempted"] += attempted
                                            result["writeOk"] += writ_ok_n
                                            result["ambiguousWrite"] += ambiguous
                                            resp_evo = ar.get("response")
                                            resp_evo_class = WRITE_UTILS.classify_write_resp(resp_evo, require_r=True)
                                            after = ar.get("after") if isinstance(ar.get("after"), dict) else {}
                                            after_pets = preclaim.snapshot_pets({
                                                "pack": after.get("pack") or [],
                                                "warehouse": after.get("warehouse") or [],
                                            })
                                            verified_evo, v_errors = pet_evo.verify_after(evo_plan, ar, after_pets)
                                            response_ok = bool(resp_evo_class["ok"])
                                            readback_confirmed = bool(
                                                resp_evo_class["ambiguous"] and ambiguous > 0
                                                and verified_evo and not other_errors
                                            )
                                            evo_ok = bool(
                                                not other_errors
                                                and (response_ok or readback_confirmed)
                                                and verified_evo
                                            )
                                            evo_entry = {
                                                "kind": "petEvo", "day": target["day"],
                                                "raceId": target["raceId"], "choice": target["choice"],
                                                "plan": evo_plan, "response": resp_evo,
                                                "move": ar.get("move"),
                                                "errors": js_errors,
                                                "writeAttempted": attempted, "writeOk": writ_ok_n,
                                                "ambiguousWrite": ambiguous,
                                                "verified": evo_ok,
                                            }
                                            if readback_confirmed:
                                                evo_entry["verifiedByReadback"] = True
                                                result["verifiedByReadback"] = True
                                                result["ambiguousConfirmedWrite"] += 1
                                            result["writes"].append(evo_entry)
                                            if evo_ok:
                                                evo_info = {k: evo_plan.get(k) for k in ("mode", "pi", "targetRace", "evi", "ch")}
                                                ref_after = pet_evo.refresh_owned_after_apply(preclaim, after, args.owned_cache)
                                                result["ownedRefreshAfter"] = ref_after
                                                pet_evo.add_owned_refresh_warning(result, ref_after)
                                                live_pets_after = after_pets
                                                current = read_state()
                                                result["stateAfter"] = summarize_state(current)
                                            else:
                                                if other_errors:
                                                    evo_errs.extend(other_errors)
                                                if not response_ok and not readback_confirmed:
                                                    evo_errs.extend(js_errors or ["1022_1 响应失败"])
                                                if not verified_evo:
                                                    evo_errs.extend(v_errors)
                                if evo_ok and live_pets_after is None:
                                    try:
                                        live_pets_after, ref_after = read_live_owned_snapshot(
                                            client, preclaim, args.wait_ms, timings, args.owned_cache,
                                            source="aoqi-daily select after",
                                        )
                                        result["ownedRefreshAfter"] = ref_after
                                        pet_evo.add_owned_refresh_warning(result, ref_after)
                                    except Exception as exc:
                                        evo_ok = False
                                        evo_errs.append(f"写后拥有精灵实时快照失败：{exc}")
                            elif select_kind == "PetGain":
                                try:
                                    live_pets_after, ref_after = read_live_owned_snapshot(
                                        client, preclaim, args.wait_ms, timings, args.owned_cache,
                                        source="aoqi-daily select after",
                                    )
                                    result["ownedRefreshAfter"] = ref_after
                                    pet_evo.add_owned_refresh_warning(result, ref_after)
                                except Exception as exc:
                                    evo_ok = False
                                    evo_errs.append(f"写后拥有精灵实时快照失败：{exc}")
                            if evo_ok and select_kind in ("PetOpen", "PetGain"):
                                if live_pets_after is None:
                                    evo_ok = False
                                    evo_errs.append("缺少写后实时背包/仓库快照")
                                else:
                                    live_ok, live_err = verify_live_pet_owned(live_pets_after, target)
                                    if not live_ok:
                                        evo_ok = False
                                        evo_errs.append(live_err or "实时背包/仓库未找到目标精灵")
                            if not evo_ok:
                                prefix = "写响应不确定且" if status["ambiguous"] else ""
                                detail = "；".join(x for x in evo_errs if x) or "后续校验失败"
                                result["errors"].append(
                                    f"{target['label']} {prefix}后续校验失败：{detail}"
                                )
                                result["ok"] = False
                            else:
                                verified, verr = verify_claim_item(current, target)
                                if not verified:
                                    prefix = "写响应不确定且" if status["ambiguous"] else ""
                                    result["errors"].append(
                                        f"{target['label']} {prefix}回读校验失败：{verr or '未知原因'}"
                                    )
                                    result["ok"] = False
                                else:
                                    if status["ambiguous"]:
                                        sign_write["verifiedByReadback"] = True
                                        result["verifiedByReadback"] = True
                                        result["ambiguousConfirmedWrite"] += 1
                                    result["applied"] = True
                                    result["verified"] = True
                                    result["ok"] = True
                                    applied_info = {
                                        "kind": target["kind"], "index": target["index"],
                                        "day": target["day"], "label": target["label"],
                                        "selectKind": target.get("selectKind"),
                                        "option": target.get("option"),
                                        "petId": target.get("petId"),
                                        "petIndex": target.get("petIndex"),
                                        "evoType": target.get("evoType"),
                                        "raceId": target.get("raceId"), "choice": target["choice"],
                                        "request": req,
                                    }
                                    if evo_info:
                                        applied_info["evo"] = evo_info
                                        applied_info["evoVerified"] = True
                                    result["summary"]["applied"] = applied_info
                                    result["summary"]["pendingSelect"] = current["sign"].get("needsSelect") or []
        else:  # claim --apply
            items = list(plan.get("items") or [])
            if not items:
                result["ok"] = True
                result["summary"] = {
                    "appliedCount": 0,
                    "pendingSelect": plan.get("pendingSelect") or [],
                    "needsSignToday": plan.get("needsSignToday"),
                    "message": "当前没有可自动领取的固定奖励",
                }
            else:
                current = state
                all_verified = True
                applied_count = 0
                for item in items:
                    # 写前重新读取并校验；若前一笔已顺带领取则跳过，避免重复写。
                    current = read_state()
                    if not item_still_claimable(current, item):
                        result["writes"].append({
                            "kind": item["kind"], "index": item["index"], "label": item["label"],
                            "skipped": True, "reason": "写前重读已不可领取或已领取",
                        })
                        continue
                    req = item["request"]
                    resp = send_xt(req)
                    result["writes"].append({
                        "kind": item["kind"], "index": item["index"], "label": item["label"],
                        "request": req, "response": resp,
                    })
                    strict_one = item["kind"] in ("dailyDay", "dailyWeek")
                    result["writeAttempted"] += 1
                    status = _classify_response(resp, strict_one=strict_one)
                    if status["ok"]:
                        result["writeOk"] += 1
                    elif status["ambiguous"]:
                        result["ambiguousWrite"] += 1
                    err = _response_error(resp, strict_one=strict_one)
                    if err and not status["ambiguous"]:
                        result["errors"].append(f"{item['label']} 领取失败：{err}")
                        all_verified = False
                        break
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    current = read_state()
                    verified, verr = verify_claim_item(current, item)
                    if not verified:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(
                            f"{item['label']} {prefix}回读校验失败：{verr or '未知原因'}"
                        )
                        all_verified = False
                        break
                    applied_count += 1
                    if status["ambiguous"]:
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
                        result["writes"][-1]["verifiedByReadback"] = True
                result["stateAfter"] = summarize_state(current)
                result["verified"] = all_verified
                result["applied"] = applied_count > 0
                result["summary"] = {
                    "appliedCount": applied_count,
                    "pendingSelect": plan.get("pendingSelect") or [],
                    "needsSignToday": plan.get("needsSignToday"),
                }
                result["ok"] = all_verified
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
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    plan = result.get("plan") if isinstance(result.get("plan"), dict) else {}
    if args.op == "info":
        s = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        sign = s.get("sign") if isinstance(s.get("sign"), dict) else None
        daily = s.get("daily") if isinstance(s.get("daily"), dict) else None
        if sign is None or daily is None:
            print(f"info：失败（{'; '.join(result.get('errors') or ['未取得状态'])}）")
        else:
            print(f"签到：{sign['signDays']}/{sign['allSignDays']} 天，今日已签={sign['todaySigned']}，"
                  f"固定可领={len(sign['claimableFixed'])}，任选待选={len(sign['needsSelect'])}")
            print(f"每日活跃：今日 {daily['dayActiveValue']}（可领 {len(daily['claimableDay'])} 档），"
                  f"本周 {daily['weekActiveValue']}（可领 {len(daily['claimableWeek'])} 档）")
    elif result.get("blocked"):
        print(f"{args.op} 预览：阻断")
        for reason in (plan.get("blockedReasons") or []):
            print(f"  - {reason}")
    elif args.op == "sign" and not args.apply and plan:
        print("签到预览：允许签到（需 --apply --user-said）" if plan.get("allowed") else "签到预览：阻断")
    elif args.op == "claim" and not args.apply and plan:
        print(f"领取预览：固定可领 {len(plan.get('items') or [])} 项，任选待选 {len(plan.get('pendingSelect') or [])} 项"
              + ("" if plan.get("allowed") else "（阻断）"))
        for item in plan.get("items") or []:
            print(f"  - {item['label']}")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.op == "select" and not args.apply and plan:
        pending = plan.get("pendingSelect") or []
        print(f"签到自选预览：待选 {len(pending)} 项")
        for p in pending:
            print(f"  - 第 {p['day']} 天（bi {p['serverIndex']}）：{p['desc']}")
        target = plan.get("target")
        if target:
            print(f"  目标：第 {target['day']} 天 {target['label']}，ch={target['option']}")
        elif plan.get("options"):
            print("  可选操作项：")
            for opt in plan["options"]:
                suffix = ""
                if opt.get("available") is False:
                    suffix = f" [不可选：{opt.get('blockedReason') or '状态未知'}]"
                elif opt.get("state") == "available":
                    suffix = " [可选]"
                if "alreadyOpen" in opt:
                    suffix += f" po={opt.get('alreadyOpen')} pg={opt.get('alreadyGain')}"
                print(f"    ch={opt['option']} {opt['label']}{suffix}")
            cands = plan.get("candidatePets") or []
            if cands:
                print("  背包神运极品候选精灵：")
                for p in cands:
                    reach = "已达" if p.get("reachCombo") is True else (
                        "未知" if p.get("reachCombo") is None else "未达")
                    print(f"    id={p['id']} raceId={p['raceId']} Lv.{p.get('level', 0)} "
                          f"{p.get('name') or ''}（{reach}）")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.apply:
        print(f"{args.op}：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')} "
              f"applied={result.get('applied')}")
        summary = result.get("summary") or {}
        if summary.get("appliedCount") is not None:
            print(f"  已领取 {summary.get('appliedCount')} 项，任选待处理 {len(summary.get('pendingSelect') or [])} 项")
        if summary.get("applied"):
            print(f"  已选：{summary['applied'].get('label')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    elif result.get("errors"):
        print(f"{args.op}：失败（{'; '.join(result.get('errors') or [])}）")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
