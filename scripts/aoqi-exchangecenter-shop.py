"""兑换中心 page7 源兽 / page8 元魂 / page9 精华商店接口包装（默认只读预览）。

官方实现（exchangecenter.js）：
- 只读：`1008_20240301_shop_0`，payload `{ai: <serverId>}`；
- 写入：`1008_20240301_shop_1`，payload `{bi: <itemId>, ci, n: <qty>, ai: <serverId>}`。
  bi 是页签内的商品 id；每个页签有独立 serverId（ai）。
- 限购计数位于回包 `b<itemId>` 内：总限 `tet<itemId>`、年限 `yet<itemId>`、
  季限 `nset<itemId>`、周限 `wet<itemId>`、日限 `det<itemId>`、月限 `nmet<itemId>`。
- 价格与奖励以官方配置快照 `scripts/data/exchangecenter-shop.json` 为准。

安全门禁：默认只读；`--apply` 必须提供已批准 `kind:select` 任务契约与用户确认原话，
逐项写前重读限购/余额、写后轮询回读余额扣减、限购计数增加、目标数量增加；结果只写仓库外。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
GUARD = os.path.join(HERE, "aoqi-op-guard.py")

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.exchangecenter_shop import (  # noqa: E402,F401
    APPLY_JS_TEMPLATE,
    DATA,
    DEFAULT_OUT,
    EXCHANGE_CMD,
    LIMIT_FIELDS,
    LIMIT_LABELS,
    PAGE_CURRENCY,
    PAGE_NAMES,
    READ_CMD,
    READ_JS_TEMPLATE,
    _is_active,
    _material_key,
    balance_of,
    build_apply_js,
    build_plan,
    build_read_js,
    catalog_items,
    catalog_tabs,
    currency_of_page,
    evaluate_apply,
    item_cost,
    item_reward,
    item_state,
    load_buy_specs,
    load_catalog,
    now_iso,
    page_overview,
    parse_buy_arg,
    parse_used,
)


def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, GUARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("任务契约校验未通过：" + (proc.stderr or proc.stdout or "gate failed").strip())

def guard_step(task_path: str, surface: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "step", "--task", os.path.abspath(task_path), "--surface", surface],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"操作门禁未通过（{surface}）：" + (proc.stderr or proc.stdout or "gate failed").strip())

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="兑换中心源兽/元魂/精华商店包装：默认只读预览，--apply 才写入")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--page", type=int, choices=[7, 8, 9], help="只读概览指定页面：7 源兽 / 8 元魂 / 9 精华")
    ap.add_argument("--buy", action="append", help="兑换项 page:tab:itemId:qty，可重复")
    ap.add_argument("--plan-file", help="仓库外 JSON 计划文件：buys 数组或 {buys:[...]}，每项含 page/tab/itemId/qty")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1500, help="写后首次回读前等待毫秒数（默认 1500）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(os.path.abspath(args.out))
        catalog = load_catalog()
        buys = load_buy_specs(args)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)

    api = api_client
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    result: dict[str, Any] = {
        "schema": "aoqi-exchangecenter-shop/1", "collectedAt": now_iso(),
        "applied": bool(args.apply), "userSaid": args.user_said if args.apply else None,
        "catalogSource": catalog.get("source"), "catalogRetrievedAt": catalog.get("retrievedAt"),
        "requested": {"page": args.page, "buys": buys},
    }
    exit_code = 0
    with client:
        read_js = build_read_js(catalog, args.wait_ms)
        snapshot = client.eval(read_js)
        result["snapshot"] = {
            "ok": snapshot.get("ok"), "errors": snapshot.get("errors") or [],
            "readAt": snapshot.get("readAt"),
            "inventory": snapshot.get("inventory") or {},
            "balances": {
                "source": int((snapshot.get("inventory") or {}).get("4:1359") or 0),
                "yuanhun": int((snapshot.get("inventory") or {}).get("4:1389") or 0),
                "essence": int((snapshot.get("inventory") or {}).get("4:2077") or 0),
            },
            "tabs": {
                key: {"serverId": val.get("serverId"), "raw": val.get("raw")}
                for key, val in (snapshot.get("tabs") or {}).items()
            },
        }
        if args.page or not buys:
            rows = page_overview(snapshot, catalog, page=args.page, active_only=True)
            result["overview"] = {"count": len(rows), "items": rows}
        if buys:
            plan = build_plan(snapshot, catalog, buys)
        else:
            plan = {
                "canApply": False, "errors": ["未指定 --buy/--plan-file；上方为只读概览"],
                "warnings": [], "buys": [], "totals": {},
            }
        result["plan"] = plan

        if args.apply:
            if not snapshot.get("ok"):
                result["applyError"] = "快照读取失败，未发送任何写请求"
            elif not plan.get("canApply"):
                result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            else:
                apply_results: list[dict[str, Any]] = []
                totals = {
                    "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
                    "ambiguousConfirmedWrite": 0, "ambiguousPendingWrite": 0,
                }
                all_ok = True
                for idx, buy in enumerate(plan["buys"], 1):
                    guard_step(args.task, buy["guardSurface"])
                    raw = client.eval(build_apply_js(buy, args.wait_ms, args.throttle_ms))
                    res = evaluate_apply(buy, raw)
                    apply_results.append({"index": idx, "buy": buy, "result": res})
                    for key in totals:
                        totals[key] += int(res.get(key) or 0)
                    if not res.get("ok"):
                        all_ok = False
                        result["applyError"] = (
                            f"第 {idx} 项兑换失败/待复核：{buy['tabName']} {buy['name']}×{buy['qty']}；"
                            "已停止后续写请求，请先只读核对"
                        )
                        break
                # 无论是否全部成功，都补充一次完整只读回读
                after = client.eval(read_js)
                result["after"] = {
                    "ok": after.get("ok"), "errors": after.get("errors") or [],
                    "readAt": after.get("readAt"),
                    "inventory": after.get("inventory") or {},
                    "balances": {
                        "source": int((after.get("inventory") or {}).get("4:1359") or 0),
                        "yuanhun": int((after.get("inventory") or {}).get("4:1389") or 0),
                        "essence": int((after.get("inventory") or {}).get("4:2077") or 0),
                    },
                    "tabs": {
                        key: {"serverId": val.get("serverId"), "raw": val.get("raw")}
                        for key, val in (after.get("tabs") or {}).items()
                    },
                }
                result["applyResults"] = apply_results
                result["summary"] = totals
                result["writeAttempted"] = totals["writeAttempted"]
                result["writeOk"] = totals["writeOk"]
                result["ambiguousWrite"] = totals["ambiguousWrite"]
                result["ambiguousConfirmedWrite"] = totals["ambiguousConfirmedWrite"]
                result["ambiguousPendingWrite"] = totals["ambiguousPendingWrite"]
                result["writeUncertain"] = totals["ambiguousPendingWrite"] > 0
                result["verifiedByReadback"] = bool(apply_results and all_ok)
                result["ok"] = bool(all_ok and len(apply_results) == len(plan["buys"]))
                result["warnings"] = [w for r in apply_results for w in (r["result"].get("warnings") or [])]
                if not result["ok"]:
                    exit_code = 2
            if "ok" not in result:
                result["ok"] = False
                exit_code = 2
        elif snapshot.get("ok") is not True:
            result["ok"] = False
            exit_code = 2
        else:
            result["ok"] = True

    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    print(json.dumps({
        "out": out_path, "ok": result.get("ok"), "canApply": plan.get("canApply"),
        "errors": plan.get("errors") or [], "balances": (result.get("snapshot") or {}).get("balances"),
        "buys": len(plan.get("buys") or []), "spends": plan.get("spends") or {},
        "writeAttempted": result.get("writeAttempted"), "writeOk": result.get("writeOk"),
        "applyError": result.get("applyError"),
        "guardChoices": [b.get("guardChoice") for b in (plan.get("buys") or [])],
    }, ensure_ascii=False))
    return exit_code

if __name__ == "__main__":
    sys.exit(main())
