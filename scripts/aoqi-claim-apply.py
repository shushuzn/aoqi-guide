"""领取「点亮文字」活动精灵：默认只读预览，--apply 才发送 1022_1 领取/进化请求。

当前覆盖在期「点亮文字」活动入口：
- lingchuvictoria（凛霜誓刃·维多利亚）

已结束的旧活动（lingchukala/lingchuuriel/lingchuxi/lingchuzhugeliang）已移除；
旧活动候选由 `aoqi-claim-check.py` 标为 unsupported。

协议（来自 H5 客户端 `PetEvoPanelClient.evoPet`，XT 命令 `1022_1`）：
    {ci: 变更集 id, pi: 前置精灵实例 id 或 -1, ri: 目标 raceId,
     evi: 官方 petevoconfig 的 cmdEvoId, ch: 0 直接领取1级 / 1 放入进化}

安全约束：
- 默认只读：仅调用活动 getInfo、getMyPets、仓库列表，不发送任何写请求；
- `--apply` 必须同时给出 `--user-said` 和明确的 `--activities`（逗号分隔活动名）；
- 只处理显式点名的活动；不领取自选奖励、不购买、不消耗钻石；
- 自动路线（`--mode auto`）优先把已拥有的前置形态放入进化（官方提示：神运继承全部养成，
  非神运继承部分养成），否则直接领取 1 级；前置若在仓库，先调用
  `PetDataService.sendPet2Package` 取回背包再进化；
- 写请求逐只发送，任一失败立即停止且不重试；发送后无论成败都重新读取活动状态与背包/仓库
  做回读校验；结果 JSON 只能写到仓库外。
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
SCRIPTS = HERE
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-claim-apply.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (  # noqa: E402
    api_client,
    claim_check,
    preclaim,
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.claim_apply_core import (  # noqa: E402,F401
    ACTIVITY_PROBE,
    EVO_CMD,
    REQUIRED_TOKENS,
    SUPPORTED,
    TARGET_ACTIVITY_RACE,
    _snapshot_int,
    activity_specific_post_assertions,
    build_apply_js,
    build_plan,
    build_read_js,
    build_target_specs,
    evaluate_activity,
    find_predecessor,
    parse_activities,
    read_json,
    snapshot_pets,
    summarize,
    summarize_response,
    verify_plan,
)


def load_claim_check():
    return claim_check

def load_api_module():
    return api_client

def load_refresh_module():
    return preclaim

refresh_is_stale = WRITE_UTILS.refresh_is_stale

attach_refresh_status = WRITE_UTILS.attach_refresh_status

result_exit_code = WRITE_UTILS.result_exit_code

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按官方 1022_1 协议领取活动精灵（默认只读预览，--apply 才写入）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--activities", help=f"要处理的活动，逗号分隔（可选：{', '.join(SUPPORTED)}；默认全部用于预览）")
    ap.add_argument("--mode", choices=("auto", "direct", "evolve"), default="auto",
                    help="路线：auto=有前置走进化否则直接1级（默认）；direct=全部直接1级；evolve=只走放入进化")
    ap.add_argument("--apply", action="store_true", help="实际发送 1022_1 领取/进化请求；不传时只读预览")
    ap.add_argument("--user-said", help="--apply 必填：用户明确要求领取的原话，用于审计门禁")
    ap.add_argument("--apply-limit", type=int, default=0,
                    help="可选：最多实际发送多少个领取请求（0 表示不限，仅用于分批；默认 0）")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包的毫秒数（默认 8000）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="领取前刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    out_path = os.path.abspath(args.out)
    try:
        assert_outside_repo = load_claim_check().assert_outside_repo
        out_path = assert_outside_repo(out_path)
    except ValueError as e:
        raise SystemExit(str(e))
    activities = parse_activities(args.activities)
    if args.apply:
        if not args.user_said or not str(args.user_said).strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确要求领取的原话）")
        if not args.activities:
            raise SystemExit("--apply 必须用 --activities 明确点名要领取的活动")
    if args.apply_limit < 0:
        raise SystemExit("--apply-limit 不能为负数")

    check_mod = load_claim_check()
    evo_config = check_mod.load_evo_config(args.evo_config)
    targets = build_target_specs(activities, evo_config, check_mod)
    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    result: dict[str, Any] = {
        "schema": "aoqi-claim-apply/1",
        "collectedAt": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "activitiesRequested": activities,
        "mode": args.mode,
        "targets": [{k: v for k, v in t.items() if k not in ("probeCmd", "probePayload")} for t in targets],
    }
    with client:
        snapshot = client.eval(build_read_js(targets, args.wait_ms))
        if not isinstance(snapshot, dict):
            snapshot = {
                "ok": False, "errors": [f"读取快照回包不是对象：{type(snapshot).__name__}"],
                "pets": [], "pack": [], "warehouse": [], "activities": {},
                "capacity": 0, "packCount": 0,
            }
        raw_pets = snapshot.get("pets")
        raw_acts = snapshot.get("activities")
        result["snapshot"] = {
            "ok": snapshot.get("ok"),
            "errors": snapshot.get("errors") if isinstance(snapshot.get("errors"), list) else [],
            "capacity": snapshot.get("capacity"),
            "packCount": snapshot.get("packCount"),
            "petCount": len(raw_pets) if isinstance(raw_pets, list) else 0,
            "activities": {
                k: summarize_response(v) for k, v in raw_acts.items()
            } if isinstance(raw_acts, dict) else {},
        }
        plan = build_plan(snapshot, targets, args.mode, check_mod)
        try:
            plan["beforePets"] = snapshot_pets(snapshot)
        except ValueError as exc:
            err = f"快照精灵记录非法：{exc}"
            plan["beforePets"] = []
            plan["canApply"] = False
            if err not in plan["errors"]:
                plan["errors"].append(err)
        result["plan"] = plan
        if snapshot.get("errors"):
            plan["canApply"] = False
            snap_errors = snapshot.get("errors")
            if isinstance(snap_errors, list):
                plan["errors"].extend(f"snapshot: {x}" for x in snap_errors)
            else:
                plan["errors"].append(f"snapshot: {snap_errors}")
        owned_refresh = None
        if args.apply:
            refresh_mod = load_refresh_module()
            try:
                owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                    snapshot, out_path=args.owned_out, source="aoqi-claim-apply preclaim",
                )
                refresh_mod.require_refresh_ok(owned_refresh, "领取精灵")
            except refresh_mod.RefreshError as e:
                owned_refresh = {"ok": False, "error": str(e)}
                plan["canApply"] = False
                result["applyError"] = f"领取前拥有精灵刷新失败，未发送任何写请求：{e}"
            result["ownedRefresh"] = owned_refresh
        apply_result = None
        verify = None
        if args.apply:
            if not plan.get("canApply"):
                result.setdefault("applyError", "计划不可执行（存在错误或没有可领取目标），未发送任何写请求")
            elif args.apply_limit and plan.get("claimCount", 0) > args.apply_limit:
                # 分批：只执行前 limit 个 claim，更新计划中的 targets 状态，其余保留但不发送。
                executed = 0
                for item in plan["targets"]:
                    if item["action"] != "claim":
                        continue
                    if executed >= args.apply_limit:
                        item["action"] = "deferred"
                        item["reason"] = f"达到 --apply-limit={args.apply_limit}，本次不发送"
                    else:
                        executed += 1
                plan["canApply"] = executed > 0 and not plan.get("errors")
                if plan["canApply"]:
                    apply_result = client.eval(build_apply_js(plan, targets, args.throttle_ms, args.wait_ms))
                    result["apply"] = apply_result
                    if apply_result.get("after"):
                        verify = verify_plan(plan, apply_result, apply_result["after"], targets, check_mod)
            else:
                apply_result = client.eval(build_apply_js(plan, targets, args.throttle_ms, args.wait_ms))
                result["apply"] = apply_result
                if apply_result.get("after"):
                    verify = verify_plan(plan, apply_result, apply_result["after"], targets, check_mod)
    result["verify"] = verify
    apply_info = apply_result if isinstance(apply_result, dict) else {}
    write_attempted = int(apply_info.get("writeAttempted") or 0)
    write_ok = int(apply_info.get("writeOk") or 0)
    write_ambiguous = int(apply_info.get("ambiguousWrite") or 0)
    result["writeAttempted"] = write_attempted
    result["writeOk"] = write_ok
    result["ambiguousWrite"] = write_ambiguous
    result["writeUncertain"] = write_ambiguous > 0
    wrote = bool(args.apply and apply_result is not None)
    if wrote:
        refresh_mod = load_refresh_module()
        after_snapshot = apply_result.get("after") if isinstance(apply_result, dict) else None
        if isinstance(after_snapshot, dict):
            try:
                owned_after = refresh_mod.refresh_owned_from_snapshot(
                    after_snapshot, out_path=args.owned_out, source="aoqi-claim-apply postwrite",
                )
            except Exception as e:
                owned_after = {"ok": False, "error": str(e)}
        else:
            owned_after = {"ok": False, "error": "缺少写后回读快照，未刷新拥有缓存"}
        result["ownedRefreshAfter"] = owned_after
    if args.apply:
        verify_ok = isinstance(verify, dict) and verify.get("verified")
        apply_errors = apply_info.get("errors") or []
        failed = apply_info.get("failed")
        claims = apply_info.get("claims") or []
        uncertain_confirmed = bool(
            verify_ok and not plan.get("errors") and not result.get("applyError")
            and write_ambiguous > 0
            and isinstance(failed, dict) and failed.get("stage") == "1022_1"
            and len(apply_errors) == 1 and str(apply_errors[0]).startswith("apply stopped:")
            and claims and all(c.get("ok") is True or c.get("ambiguous") is True for c in claims)
        )
        result["uncertainConfirmedByReadback"] = uncertain_confirmed
        result["ok"] = bool(
            verify_ok and not plan.get("errors") and not result.get("applyError")
            and (not apply_errors or uncertain_confirmed)
        )
    else:
        result["ok"] = bool(not plan.get("errors") and plan.get("claimCount") is not None)
    verify_results = verify.get("results") if isinstance(verify, dict) else None
    confirmed_ambiguous = sum(
        1 for r in (verify_results or [])
        if isinstance(r, dict) and r.get("claimAmbiguous") and r.get("verifiedByReadback")
    ) if args.apply else 0
    write_counts = WRITE_UTILS.summarize_write_counts(
        write_attempted, write_ok, write_ambiguous, confirmed_ambiguous,
    )
    result["writeAttempted"] = write_counts["writeAttempted"]
    result["writeOk"] = write_counts["writeOk"]
    result["ambiguousWrite"] = write_counts["ambiguousWrite"]
    result["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    result["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    result["verifiedByReadback"] = bool(result.get("uncertainConfirmedByReadback"))
    refresh_fields = attach_refresh_status(result, wrote, bool(args.strict_refresh))
    for write_msg in WRITE_UTILS.write_uncertainty_warnings(write_counts):
        if write_msg not in result["warnings"]:
            result["warnings"].append(write_msg)
    if write_ambiguous > 0:
        refresh_fields["warnings"] = result["warnings"]
    result["elapsedSec"] = round(time.time() - started, 1)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    summary = summarize(plan, bool(args.apply), verify)
    summary["out"] = out_path
    summary["ok"] = result["ok"]
    summary["applyError"] = result.get("applyError")
    summary["ownedRefresh"] = result.get("ownedRefresh")
    summary["writeAttempted"] = write_attempted
    summary["writeOk"] = write_ok
    summary["ambiguousWrite"] = write_ambiguous
    summary["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    summary["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    summary["verifiedByReadback"] = bool(result.get("verifiedByReadback"))
    summary["writeUncertain"] = write_ambiguous > 0
    summary["uncertainConfirmedByReadback"] = bool(result.get("uncertainConfirmedByReadback"))
    summary.update(refresh_fields)
    apply_errors = list(result.get("apply", {}).get("errors") or [])
    if result.get("uncertainConfirmedByReadback"):
        summary["applyErrors"] = apply_errors
        summary["errors"] = list(plan.get("errors") or [])
    else:
        summary["errors"] = list(plan.get("errors") or []) + apply_errors
    print(json.dumps(summary, ensure_ascii=False))
    return result_exit_code(bool(result["ok"]), bool(result["cacheStale"]), bool(args.strict_refresh))


if __name__ == "__main__":
    raise SystemExit(main())
