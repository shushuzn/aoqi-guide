"""月福利中心商店接口包装（统一商店框架 serverId=5，活动 1792）。

月福利中心商店不是独立协议，而是 `storeexchangeframework` 的 `serverId=5`：
- 只读：`1008_20260313_es_0`（payload `{}`），回包 `si5.ac` 是福利币，
  `si5.bi<index>.pl` 是该商品本期已兑换数量。
- 写入：`1008_20260313_es_1`，payload `{bi, ci, esi:5, n}`；
  - BatchMaterial 只带基础字段，`n` 为数量；
  - Choice 额外带 `ch`（0 基选项下标），`n=1`；
  - CommonEnhancePrize / Strengthen 额外带 `ch:0` 与 `pi`（背包精灵实例 id），`n=1`。

安全门禁：
1. 默认只读预览，只有显式 `--apply` 才发送写请求；
2. `--apply` 必须提供已批准的 kind:select 任务契约与用户确认原话；
3. 写前刷新拥有精灵缓存，每笔写前调用 `aoqi-op-guard.py step`；
4. 逐笔请求前重新读取商店/余额/目标精灵状态并校验，失败立即停止不重试；
5. 每笔写后回读商店、余额与目标精灵养成状态验证，结果只写仓库外。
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

from aoqi import (  # noqa: E402
    api_client,
    preclaim,
)
from aoqi import claim_check as claim_check_mod  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.monthly_welfare import (  # noqa: E402,F401
    ACT_ID,
    COMBO_LABELS,
    CURRENCY_ID,
    CURRENCY_TYPE,
    DEFAULT_CONFIG,
    DEFAULT_OUT,
    EXPERIENCE_FRUIT_CONFIG,
    EXPERIENCE_FRUIT_ITEMS,
    EXPERIENCE_FRUIT_KEYS,
    PURPLE_STARGOD_LABELS,
    SHOP_BUY_CMD,
    SHOP_ID,
    SHOP_READ_CMD,
    SOURCE_LABELS,
    STARGOD_LABELS,
    STRENGTHEN_VERIFY_FIELDS,
    ConfigError,
    _parse_snapshot,
    _strict_count,
    _strict_si5,
    attach_refresh_status,
    build_buy_js,
    build_plan,
    build_read_js,
    experience_fruit_stock,
    guard_check,
    guard_step,
    item_state,
    load_experience_fruit_items,
    load_shop_config,
    material_label,
    option_owned,
    parse_cost,
    parse_limit,
    parse_material,
    parse_pick,
    parse_picks,
    parse_simple_params,
    parse_unlock,
    pick_inventory_keys,
    pick_needs_experience_fruit_stock,
    refresh_is_stale,
    resolve_option,
    result_exit_code,
    shop_apply_pet_choice,
    shop_currency,
    shop_overview,
    shop_pet_choice_meta,
    strengthen_precheck,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="月福利中心商店接口包装（默认只读预览；--apply 才写入）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--pick", action="append", default=[],
                    help="兑换项，可重复：商品index:pet=raceId / :petId=id / :opt=选项 / :qty=数量")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="写前刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help=f"月福利商店静态配置路径（默认 {DEFAULT_CONFIG}）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    claim_check = claim_check_mod
    try:
        out_path = claim_check.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
    items = load_shop_config(args.config)
    picks = parse_picks(args.pick)
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)

    inv_keys = pick_inventory_keys(picks, items)
    if pick_needs_experience_fruit_stock(picks, items):
        inv_keys = sorted(set(inv_keys) | set(EXPERIENCE_FRUIT_KEYS),
                          key=lambda x: tuple(int(t) for t in x.split(":")))
    api = api_client
    refresh_mod = preclaim
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    started = time.time()
    now = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {
        "schema": "aoqi-monthly-welfare/1",
        "collectedAt": now(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "picks": [p["raw"] for p in picks],
    }
    final_status = False
    outcomes: list[dict[str, Any]] = []
    plan: dict[str, Any] = {"canApply": False, "errors": [], "rows": []}
    owned_refresh = None

    with client:
        read_js = build_read_js(args.config, inv_keys, args.wait_ms)
        snapshot = client.eval(read_js)
        if not isinstance(snapshot, dict):
            snapshot = {"ok": False, "errors": [f"读取回包不是对象：{type(snapshot).__name__}"]}
        try:
            parsed_snapshot = _parse_snapshot(snapshot)
            snapshot_parse_error = None
        except ValueError as exc:
            parsed_snapshot = None
            snapshot_parse_error = str(exc)
        snapshot_errors = list(snapshot.get("errors") or []) if isinstance(snapshot.get("errors"), list) else []
        if snapshot_parse_error:
            snapshot_errors.append(f"快照记录非法：{snapshot_parse_error}")
        snapshot_ok = bool(snapshot.get("ok")) and not snapshot_errors
        try:
            overview = shop_overview(items, snapshot) if parsed_snapshot is not None else []
        except ValueError as exc:
            snapshot_ok = False
            snapshot_errors.append(f"商店状态非法：{exc}")
            overview = []
        result["snapshot"] = {
            "ok": snapshot_ok, "errors": snapshot_errors,
            "readAt": snapshot.get("readAt"),
            "packCount": len(parsed_snapshot["pack"]) if parsed_snapshot else None,
            "warehouseCount": len(parsed_snapshot["warehouse"]) if parsed_snapshot else None,
            "currency": parsed_snapshot["coins"] if parsed_snapshot else snapshot.get("currency"),
            "ac": parsed_snapshot["ac"] if parsed_snapshot else None,
            "inventory": parsed_snapshot["inventory"] if parsed_snapshot else {},
            "shop": overview,
            "shopRaw": parsed_snapshot["raw"] if parsed_snapshot else None,
        }
        plan = build_plan(items, picks, snapshot, inv_keys)
        result["plan"] = plan
        if not snapshot_ok:
            plan["canApply"] = False
            plan["errors"].append("快照读取失败：" + "；".join(snapshot_errors or ["未知错误"]))
        elif not picks:
            plan["canApply"] = False

        if args.apply and plan.get("canApply"):
            try:
                owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                    {
                        "pack": parsed_snapshot["pack"],
                        "warehouse": parsed_snapshot["warehouse"],
                        "errors": [],
                    },
                    out_path=args.owned_out,
                    source="aoqi-monthly-welfare prewrite",
                )
                refresh_mod.require_refresh_ok(owned_refresh, "月福利兑换")
            except refresh_mod.RefreshError as e:
                owned_refresh = {"ok": False, "error": str(e)}
                plan["canApply"] = False
                result["applyError"] = f"写前拥有精灵刷新失败，未发送任何写请求：{e}"
        elif args.apply and not plan.get("canApply"):
            result["applyError"] = "计划不可执行（存在错误或阻断项，或未提供兑换项），未发送任何写请求"
        result["ownedRefresh"] = owned_refresh

        if args.apply and plan.get("canApply"):
            for row in plan["rows"]:
                surface = f"月福利兑换：{row['guardChoice']}"
                guard_step(args.task, surface)
                row_out: dict[str, Any] = {
                    "seq": row.get("seq"), "index": row["index"], "name": row.get("name"),
                    "guardChoice": row["guardChoice"], "guardSurface": surface,
                    "action": row.get("action"), "buy": None, "verified": False, "errors": [],
                }
                try:
                    buy = client.eval(build_buy_js(row, items, args.wait_ms, args.throttle_ms))
                except Exception as e:  # noqa: BLE001
                    buy = {"ok": False, "sent": False, "errors": [f"eval exception: {e}"]}
                row_out["buy"] = buy
                row_out["writeAttempted"] = int((buy or {}).get("writeAttempted") or 0)
                row_out["writeOk"] = int((buy or {}).get("writeOk") or 0)
                row_out["ambiguousWrite"] = int((buy or {}).get("ambiguousWrite") or 0)
                row_out["ambiguousConfirmedWrite"] = int((buy or {}).get("ambiguousConfirmedWrite") or 0)
                row_out["verifiedByReadback"] = bool((buy or {}).get("verifiedByReadback"))
                row_out["ambiguous"] = bool((buy or {}).get("ambiguous"))
                row_out["errors"].extend(x for x in (buy.get("errors") or []))
                row_out["verified"] = bool(buy.get("ok"))
                if row_out["verified"] and (row.get("petChoice") or {}).get("kind") == "PetOpen":
                    pet_out = shop_apply_pet_choice(row, client, args.wait_ms, args.throttle_ms)
                    row_out["petChoiceResult"] = pet_out
                    if pet_out.get("move") is not None:
                        row_out["move"] = pet_out.get("move")
                    if pet_out.get("evolution") is not None:
                        row_out["evolution"] = pet_out.get("evolution")
                    row_out["writeAttempted"] += int(pet_out.get("writeAttempted") or 0)
                    row_out["writeOk"] += int(pet_out.get("writeOk") or 0)
                    row_out["ambiguousWrite"] += int(pet_out.get("ambiguousWrite") or 0)
                    row_out["ambiguousConfirmedWrite"] += int(pet_out.get("ambiguousConfirmedWrite") or 0)
                    row_out["ambiguous"] = bool(row_out["ambiguous"]) or bool(pet_out.get("ambiguous"))
                    row_out["errors"].extend(pet_out.get("errors") or [])
                    row_out["verified"] = bool(row_out["verified"] and pet_out.get("ok"))
                    row_out["verifiedByReadback"] = bool(
                        row_out.get("verifiedByReadback")
                        or (pet_out.get("evolution") or {}).get("verifiedByReadback"))
                outcomes.append(row_out)
                if not row_out["verified"]:
                    break
        result["outcomes"] = outcomes

        # 无论是否中途失败，都回读商店/余额/背包并刷新拥有缓存
        after_snapshot = client.eval(read_js)
        if not isinstance(after_snapshot, dict):
            after_snapshot = {"ok": False, "errors": [f"回读回包不是对象：{type(after_snapshot).__name__}"]}
        try:
            parsed_after = _parse_snapshot(after_snapshot)
            after_parse_error = None
        except ValueError as exc:
            parsed_after = None
            after_parse_error = str(exc)
        after_errors = list(after_snapshot.get("errors") or []) if isinstance(after_snapshot.get("errors"), list) else []
        if after_parse_error:
            after_errors.append(f"快照记录非法：{after_parse_error}")
        after_ok = bool(after_snapshot.get("ok")) and not after_errors
        try:
            after_overview = shop_overview(items, after_snapshot) if parsed_after is not None else []
        except ValueError as exc:
            after_ok = False
            after_errors.append(f"商店状态非法：{exc}")
            after_overview = []
        result["after"] = {
            "ok": after_ok, "errors": after_errors,
            "readAt": after_snapshot.get("readAt"),
            "currency": parsed_after["coins"] if parsed_after else after_snapshot.get("currency"),
            "ac": parsed_after["ac"] if parsed_after else None,
            "inventory": parsed_after["inventory"] if parsed_after else {},
            "shop": after_overview,
            "shopRaw": parsed_after["raw"] if parsed_after else None,
            "packCount": len(parsed_after["pack"]) if parsed_after else None,
            "warehouseCount": len(parsed_after["warehouse"]) if parsed_after else None,
        }
        after_pets = (parsed_after["pack"] + parsed_after["warehouse"]) if parsed_after else []
        for row_out, row in zip(outcomes, plan.get("rows") or []):
            pc = row.get("petChoice") or {}
            if not pc or not row_out.get("verified"):
                continue
            if not after_ok:
                row_out["verified"] = False
                row_out["errors"].append("兑换后回读快照异常：" + "；".join(after_errors or ["未知错误"]))
            elif not any(p.get("raceId") == pc.get("raceId") for p in after_pets):
                row_out["verified"] = False
                row_out["errors"].append(f"兑换后回读未找到目标精灵 raceId={pc.get('raceId')}")
        if args.apply:
            try:
                if parsed_after is None:
                    raise refresh_mod.RefreshError("写后回读快照记录非法：" + (after_parse_error or "未知错误"))
                result["ownedRefreshAfter"] = refresh_mod.refresh_owned_from_snapshot(
                    {
                        "pack": parsed_after["pack"],
                        "warehouse": parsed_after["warehouse"],
                        "errors": [],
                    },
                    out_path=args.owned_out,
                    source="aoqi-monthly-welfare readback",
                )
            except refresh_mod.RefreshError as e:
                result["ownedRefreshAfter"] = {"ok": False, "error": str(e)}

    if args.apply:
        final_status = bool(
            plan.get("canApply") and not result.get("applyError")
            and len(outcomes) == len(plan["rows"]) and all(o.get("verified") for o in outcomes)
        )
        # 写后回读必须一致且没有读取错误
        if final_status and not (result.get("after") or {}).get("ok"):
            final_status = False
    else:
        final_status = snapshot_ok and (bool(plan.get("canApply")) if picks else True)
    write_attempted = sum(int(o.get("writeAttempted") or 0) for o in outcomes)
    write_ok = sum(int(o.get("writeOk") or 0) for o in outcomes)
    write_ambiguous = sum(int(o.get("ambiguousWrite") or 0) for o in outcomes)
    write_confirmed = sum(int(o.get("ambiguousConfirmedWrite") or 0) for o in outcomes)
    write_counts = WRITE_UTILS.summarize_write_counts(
        write_attempted, write_ok, write_ambiguous, write_confirmed)
    result["writeAttempted"] = write_counts["writeAttempted"]
    result["writeOk"] = write_counts["writeOk"]
    result["ambiguousWrite"] = write_counts["ambiguousWrite"]
    result["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    result["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    result["verifiedByReadback"] = bool(write_ambiguous > 0 and write_confirmed == write_ambiguous)
    result["writeUncertain"] = write_ambiguous > 0
    result["ok"] = final_status
    refresh_fields = attach_refresh_status(result, bool(args.apply), bool(args.strict_refresh))
    for msg in WRITE_UTILS.write_uncertainty_warnings(write_counts):
        if msg not in result["warnings"]:
            result["warnings"].append(msg)
    if write_ambiguous > 0:
        refresh_fields["warnings"] = result["warnings"]
    result["elapsedSec"] = round(time.time() - started, 1)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    summary = {
        "ok": final_status, "applied": bool(args.apply), "out": out_path,
        "acBefore": (result.get("snapshot") or {}).get("ac"),
        "currencyBefore": plan.get("currencyBefore"),
        "currencyAfter": plan.get("currencyAfter"),
        "acAfter": (result.get("after") or {}).get("ac"),
        "totalCost": plan.get("totalCost"),
        "rows": [
            {"seq": r.get("seq"), "index": r["index"], "name": r.get("name"), "guo": r.get("guardChoice"),
             "cost": r.get("costTotal"), "blockedReason": r.get("blockedReason")}
            for r in plan.get("rows", [])
        ],
        "writeAttempted": write_attempted,
        "writeOk": write_ok,
        "ambiguousWrite": write_ambiguous,
        "ambiguousConfirmedWrite": write_counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": write_counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(result.get("verifiedByReadback")),
        "outcomes": [
            {"seq": o["seq"], "index": o["index"], "name": o["name"], "verified": o["verified"],
             "sent": (o.get("buy") or {}).get("sent"), "errors": o["errors"],
             "warnings": (o.get("buy") or {}).get("warnings"),
             "writeAttempted": int(o.get("writeAttempted") or 0),
             "writeOk": int(o.get("writeOk") or 0),
             "ambiguousWrite": int(o.get("ambiguousWrite") or 0),
             "ambiguousConfirmedWrite": int(o.get("ambiguousConfirmedWrite") or 0),
             "verifiedByReadback": bool(o.get("verifiedByReadback")),
             "ambiguous": bool(o.get("ambiguous")),
             "petChoiceResult": o.get("petChoiceResult")}
            for o in outcomes
        ],
        "errors": list(plan.get("errors") or []) + ([result.get("applyError")] if result.get("applyError") else []),
        "ownedRefresh": owned_refresh,
    }
    summary["rows"] = [
        {"seq": r.get("seq"), "index": r["index"], "name": r.get("name"),
         "guardChoice": r.get("guardChoice"), "cost": r.get("costTotal"),
         "blockedReason": r.get("blockedReason")}
        for r in plan.get("rows", [])
    ]
    summary.update(refresh_fields)
    print(json.dumps(summary, ensure_ascii=False))
    return result_exit_code(final_status, bool(refresh_fields["cacheStale"]), bool(args.strict_refresh))


if __name__ == "__main__":
    raise SystemExit(main())
