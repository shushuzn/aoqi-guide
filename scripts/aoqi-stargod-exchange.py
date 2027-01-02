"""星神魔盒 / 兑换中心 page11 星神兑换接口包装（默认只读预览）。

官方实现：`exchangecenter` 活动 `stargodbox2505`（兑换中心 → 星神魔盒）：
- 只读：`1008_20240301_shop_0`，payload `{ai: <serverId>}`，回包 `b1` 内
  `det1/wet1/tet1/met1` 为对应周期已兑换次数；
- 写入：`1008_20240301_shop_2`，payload
  `{bi, ci, prizeId, ai, costId, n}`；`bi=1`，`costId` 为 `"星神id:数量,..."`，
  `prizeId` 为自选目标星神 defineId（随机项为 0）。

安全门禁：默认只读；`--apply` 必须提供已批准 `kind:select` 任务契约与用户确认原话，
写前重读限购与材料库存，写后回读目标增加、材料扣减与限购计数；结果只写仓库外。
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

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.stargod_exchange import (  # noqa: E402,F401
    APPLY_JS_TEMPLATE,
    DEFAULT_OUT,
    DIAMOND_ID,
    DIAMOND_TYPE,
    EXCHANGE_CMD,
    GUARD,
    HERE,
    LIMIT_FIELDS,
    LIMIT_LABELS,
    READ_CMD,
    READ_JS_TEMPLATE,
    TABS,
    build_apply_js,
    build_plan,
    build_read_js,
    carnival_active,
    catalog_entry,
    effective_diamond_cost,
    effective_limit,
    evaluate_apply,
    now_iso,
    parse_pick_ids,
    parse_used,
    resolve_target,
    tab_overview,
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
    ap = argparse.ArgumentParser(description="星神魔盒兑换（兑换中心 page11）包装：默认只读预览，--apply 才写入")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--tab", choices=list(TABS), help="兑换页签：red-to-red / gold-to-red / gold-to-gold / purple-to-gold")
    ap.add_argument("--target", help="目标星神 defineId 或名称（自选页签必填）")
    ap.add_argument("--pick-ids", help="消耗星神：id:数量,id:数量（总数需满足需求）")
    ap.add_argument("--qty", type=int, default=1, help="兑换次数（默认 1）")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1500, help="写后首次回读前等待毫秒数（默认 1500）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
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
        "schema": "aoqi-stargod-exchange/1", "collectedAt": now_iso(),
        "applied": bool(args.apply), "userSaid": args.user_said if args.apply else None,
        "requested": {"tab": args.tab, "target": args.target, "pickIds": args.pick_ids, "qty": args.qty},
    }
    exit_code = 0
    with client:
        read_js = build_read_js(args.wait_ms)
        snapshot = client.eval(read_js)
        result["snapshot"] = {
            "ok": snapshot.get("ok"), "errors": snapshot.get("errors") or [],
            "readAt": snapshot.get("readAt"), "balances": snapshot.get("balances") or {},
            "inventory": snapshot.get("inventory") or {},
            "inventoryNonZero": {k: v for k, v in (snapshot.get("inventory") or {}).items() if int(v or 0) > 0},
            "carnival": snapshot.get("carnival") or {}, "tabs": tab_overview(snapshot),
        }
        if args.tab:
            plan = build_plan(snapshot, args.tab, args.target, args.pick_ids, args.qty)
        else:
            plan = {
                "tab": None, "canApply": False, "errors": ["未指定 --tab；上方为四个页签只读概览"],
                "warnings": [], "payloadTemplate": None, "guardChoice": None, "guardSurface": None,
            }
        result["plan"] = plan

        if args.apply:
            if not snapshot.get("ok"):
                result["applyError"] = "快照读取失败，未发送任何写请求"
            elif not plan.get("canApply"):
                result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            else:
                guard_step(args.task, plan["guardSurface"])
                apply_raw = client.eval(build_apply_js(plan, args.wait_ms, args.throttle_ms))
                apply_result = evaluate_apply(plan, apply_raw)
                result["applyResult"] = apply_result
                result["writeAttempted"] = apply_result.get("writeAttempted", 0)
                result["writeOk"] = apply_result.get("writeOk", 0)
                result["ambiguousWrite"] = apply_result.get("ambiguousWrite", 0)
                result["ambiguousConfirmedWrite"] = apply_result.get("ambiguousConfirmedWrite", 0)
                result["ambiguousPendingWrite"] = apply_result.get("ambiguousPendingWrite", 0)
                result["writeUncertain"] = apply_result.get("writeUncertain", False)
                result["verifiedByReadback"] = apply_result.get("verifiedByReadback", False)
                result["warnings"] = apply_result.get("warnings") or []
                result["ok"] = bool(apply_result.get("ok"))
                if not result["ok"]:
                    exit_code = 2
            if "ok" not in result:
                result["ok"] = False
                exit_code = 2
            # 无论是否写入，都补充一次完整只读回读供后续核验
            after = client.eval(read_js)
            result["after"] = {
                "ok": after.get("ok"), "errors": after.get("errors") or [],
                "readAt": after.get("readAt"), "balances": after.get("balances") or {},
                "inventory": after.get("inventory") or {},
                "inventoryNonZero": {k: v for k, v in (after.get("inventory") or {}).items() if int(v or 0) > 0},
                "carnival": after.get("carnival") or {}, "tabs": tab_overview(after),
            }
        elif snapshot.get("ok") is not True:
            result["ok"] = False
            exit_code = 2
        else:
            result["ok"] = True

    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    print(json.dumps({
        "out": out_path, "ok": result.get("ok"), "tab": args.tab,
        "canApply": plan.get("canApply"), "errors": plan.get("errors") or [],
        "target": plan.get("targetName"), "targetId": plan.get("targetId"),
        "guardChoice": plan.get("guardChoice"), "payloadTemplate": plan.get("payloadTemplate"),
        "applyResult": result.get("applyResult"),
    }, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
