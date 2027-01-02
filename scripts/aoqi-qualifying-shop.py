"""排位赛兑换商店（统一商店框架 serverId=3）接口包装。

默认只读预览：读取 1008_20260313_es_2 {i:3} 的商店状态与 4:3247/3248 货币，
按 --picks-file 逐项核对任选/养成目标并输出计划；--apply 才发送 es_1 写请求。

支持商品（index=serverId）：选择 PetOpen 的 Choice（任选英雄），以及
CommonEnhancePrize 的 combo 11/91/31/41/92/34/84（满级、源兽满星、满金星+
万变金星、元魂满级、源兽升1阶、装备1颗红星、满1条星迹）；满1条星迹可按
qty 连续选择多条未点亮普通星迹链。任选选项的 pg/po 只是账号已拥有标记，
只阻断所选选项已占用，不再因其它已拥有选项误阻断。

picks JSON 示例::

    {"picks": [
      {"index": 2, "opt": 7517},
      {"index": 1, "opt": 7434},
      {"index": 10, "pet": 7517}
    ]}

Choice 每项用 opt 指定目标 raceId；CommonEnhancePrize 用 pet（raceId）或 petId
指定背包内目标，可选 qty（默认 1，仅 index=8 满1条星迹可 >1）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
import _bootstrap  # noqa: E402,F401

from aoqi.core import api_client
from aoqi.core import write_utils as WRITE_UTILS
from aoqi.core.paths import default_data_dir  # noqa: E402
from aoqi.exchange import claim_check as claim_check_mod
from aoqi.exchange import preclaim
from aoqi.exchange import reback_exchange_apply as REBACK
from aoqi.shop.qualifying_shop import (  # noqa: E402,F401
    ACT_ID,
    CONFIG_SCHEMA,
    CURRENCY_IDS,
    CURRENCY_TYPE,
    EXCHANGE_CMD,
    EXCHANGE_READ_CMD,
    QUALIFYING_EXCHANGE_TEMPLATE,
    RESULT_SCHEMA,
    SHOP_ID,
    SUPPORTED_COMBOS,
    _patch_exchange_template,
    _raw_shop_stars,
    _strict_pick_qty,
    build_config_map,
    build_currency_js,
    build_evolve_js,
    build_exchange_js,
    build_move_js,
    build_read_js,
    execute_plan,
    guard_check,
    guard_step,
    load_shop_config,
    normalize_snapshot,
    parse_item_config,
    parse_picks_file,
    parse_unlock_threshold,
    plan_picks,
    plan_summary,
    read_snapshot,
)

DEFAULT_SHOP_CONFIG = os.path.join(HERE, "data", "qualifying-shop.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_OUT = str(default_data_dir(REPO) / "qualifying-shop-apply.json")
DEFAULT_OWNED_OUT = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="排位赛兑换商店接口包装（默认只读预览，--apply 才写入）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--picks-file", required=True, help="要执行的兑换列表 JSON（仓库外）")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换与进化写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--shop-config", default=DEFAULT_SHOP_CONFIG, help="官方商店配置 JSON 路径")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="写前/写后刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    claim_check = claim_check_mod
    try:
        out_path = claim_check.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as exc:
        raise SystemExit(str(exc))
    picks = parse_picks_file(args.picks_file)
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)
        dirty = REBACK.dirty_worktree_files()
        if dirty:
            raise SystemExit(
                "仓库存在未提交改动，禁止在同一命令中混合程序改进与兑换写操作；"
                "请先提交推送或清理工作区后再单独执行兑换。未发送任何写请求。"
            )

    config = load_shop_config(args.shop_config)
    evo_config = REBACK.load_evo_config(args.evo_config)
    api = api_client
    refresh_mod = preclaim
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    started = time.time()
    now = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {
        "schema": RESULT_SCHEMA, "collectedAt": now(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None, "picksFile": os.path.abspath(args.picks_file),
    }
    final_status = False
    owned_refresh = None
    with client:
        try:
            snapshot = read_snapshot(client, args.wait_ms)
        except Exception as exc:  # noqa: BLE001
            result.update({"ok": False, "error": f"读取失败：{exc}", "elapsedSec": round(time.time() - started, 1)})
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({"ok": False, "error": result["error"], "out": out_path}, ensure_ascii=False))
            return 2
        plan = plan_picks(picks, config, snapshot, evo_config)
        result["snapshotSummary"] = REBACK.snapshot_summary(snapshot)
        result["plan"] = plan
        plan_ok = bool(plan.get("canApply"))
        if not args.apply:
            result["ok"] = plan_ok
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            summary = {"ok": plan_ok, "applied": False, "out": out_path, "plan": plan_summary(plan)}
            print(json.dumps(summary, ensure_ascii=False))
            return 0 if plan_ok else 1
        if not plan_ok:
            result["ok"] = False
            result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({"ok": False, "error": result["applyError"], "out": out_path,
                              "plan": plan_summary(plan)}, ensure_ascii=False))
            return 1
        try:
            owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                snapshot, out_path=args.owned_out, source="aoqi-qualifying-shop prewrite",
            )
            refresh_mod.require_refresh_ok(owned_refresh, "排位商店兑换")
        except Exception as exc:  # noqa: BLE001
            result["ok"] = False
            result["ownedRefresh"] = {"ok": False, "error": str(exc)}
            result["applyError"] = f"写前拥有精灵刷新失败，未发送任何写请求：{exc}"
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({"ok": False, "error": result["applyError"], "out": out_path}, ensure_ascii=False))
            return 1
        result["ownedRefreshBefore"] = owned_refresh
        outcomes = execute_plan(client, plan, args, guard_step)
        result["outcomes"] = outcomes
        write_attempted = sum(int((o.get("exchange") or {}).get("writeAttempted") or 0)
                              + int((o.get("move") or {}).get("writeAttempted") or 0)
                              + int((o.get("evolve") or {}).get("writeAttempted") or 0) for o in outcomes)
        write_ok = sum(int((o.get("exchange") or {}).get("writeOk") or 0)
                       + int((o.get("move") or {}).get("writeOk") or 0)
                       + int((o.get("evolve") or {}).get("writeOk") or 0) for o in outcomes)
        write_amb = sum(int((o.get("exchange") or {}).get("ambiguousWrite") or 0)
                        + int((o.get("move") or {}).get("ambiguousWrite") or 0)
                        + int((o.get("evolve") or {}).get("ambiguousWrite") or 0) for o in outcomes)
        result["writeAttempted"] = write_attempted
        result["writeOk"] = write_ok
        result["ambiguousWrite"] = write_amb
        result["writeUncertain"] = write_amb > 0
        all_verified = bool(outcomes) and len(outcomes) == len(plan["items"]) and all(o.get("verified") for o in outcomes)
        result["allVerified"] = all_verified
        # 写后重新读最新快照并刷新拥有缓存（即使某步失败也尝试读回）。
        try:
            after_snapshot = read_snapshot(client, args.wait_ms)
            result["afterSummary"] = REBACK.snapshot_summary(after_snapshot)
            after_plan_state = plan_picks(picks, config, after_snapshot, evo_config)
            result["afterPlanPreview"] = plan_summary(after_plan_state)
        except Exception as exc:  # noqa: BLE001
            after_snapshot = None
            result["afterSummary"] = {"ok": False, "error": str(exc)}
        if after_snapshot is not None:
            try:
                result["ownedRefreshAfter"] = refresh_mod.refresh_owned_from_snapshot(
                    after_snapshot, out_path=args.owned_out, source="aoqi-qualifying-shop readback",
                )
            except Exception as exc:  # noqa: BLE001
                result["ownedRefreshAfter"] = {"ok": False, "error": str(exc)}
        result["ok"] = bool(all_verified and write_amb == 0)
        final_status = result["ok"]
        result["elapsedSec"] = round(time.time() - started, 1)
        WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
        summary = {
            "ok": final_status, "applied": True, "out": out_path,
            "writeAttempted": write_attempted, "writeOk": write_ok, "ambiguousWrite": write_amb,
            "allVerified": all_verified,
            "currenciesBefore": plan.get("currenciesBefore"),
            "currenciesAfter": (result.get("afterSummary") or {}).get("currencies"),
            "outcomes": [
                {"index": o["index"], "name": o.get("name"), "verified": o.get("verified"),
                 "errors": o.get("errors"),
                 "writeAttempted": int((o.get("exchange") or {}).get("writeAttempted") or 0)
                                    + int((o.get("evolve") or {}).get("writeAttempted") or 0)}
                for o in outcomes
            ],
        }
        print(json.dumps(summary, ensure_ascii=False))
    return 0 if final_status else 1


if __name__ == "__main__":
    raise SystemExit(main())
