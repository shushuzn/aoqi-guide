"""荣誉勋章与成就奖励接口包装（HonorMedalService / XT 131_*）。

协议来源：H5 服务端类 HonorMedalClient（init_svcs bundle）：
- `131_1`（payload null）读取荣誉值（`s1..s4`）、各成就进度（`t<id> = {p,lv,cpn}`）、
  已领取荣誉等级奖励（`tsgrec`）、皮肤/精灵奖励状态（`pg/po`）；
- `131_2 {t:<成就id>[,pi:<皮肤/精灵奖励id>]}` 领取下一个已达成的成就等级奖励；
- `131_3 {lv:<荣誉等级>[,pi:<皮肤/精灵奖励id>]}` 领取荣誉等级奖励。

默认只读预览；写操作必须显式 `--apply --user-said <用户原话>`：
写前读取 `131_1` 重新生成计划并校验，写后重新读取 `131_1` 回读校验，
失败或不一致立即停止且不重试；结果只写仓库外 JSON。
"""

from __future__ import annotations

import argparse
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
from aoqi.honor_medal import (  # noqa: E402,F401
    CLAIM_ACHIEVEMENT_CMD,
    CLAIM_LEVEL_CMD,
    DEFAULT_CONFIG,
    DEFAULT_OUT,
    ERROR_MESSAGES,
    INFO_CMD,
    PET_REWARD_KINDS,
    REWARD_KINDS,
    ConfigError,
    StateError,
    _classify_response,
    as_int,
    assert_outside_repo,
    build_claim_js,
    build_info_js,
    build_overview,
    build_summary,
    config_details_for_row,
    config_reward_raw,
    load_config,
    parse_reward_part,
    parse_rewards,
    plan_claim_achievement,
    plan_claim_level,
    require_info_ok,
    response_error_message,
    verify_claim_achievement,
    verify_claim_level,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="荣誉勋章与成就奖励接口包装（默认只读预览；写操作须 --apply --user-said）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--op", choices=("info", "claim-achievement", "claim-level"), default="info",
                    help="操作：info 只读总览 / claim-achievement 领取成就奖励 / claim-level 领取荣誉等级奖励")
    ap.add_argument("--achievement-id", type=int, help="成就 id（--op claim-achievement 必填）")
    ap.add_argument("--level", type=int, help="荣誉等级（--op claim-level 必填）")
    ap.add_argument("--apply", action="store_true", help="实际发送领取请求；不传时只读预览")
    ap.add_argument("--user-said", help="--apply 必填：用户明确要求执行该写操作的原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help=f"荣誉勋章节静态配置路径（默认 {DEFAULT_CONFIG}）")
    args = ap.parse_args(argv)

    try:
        out_path = assert_outside_repo(args.out)
    except ValueError as e:
        raise SystemExit(str(e))
    config = load_config(args.config)
    if args.op == "info" and args.apply:
        raise SystemExit("--op info 是只读查询，不能与 --apply 同用")
    if args.op == "claim-achievement" and args.achievement_id is None:
        raise SystemExit("--op claim-achievement 必须提供 --achievement-id")
    if args.op == "claim-level" and args.level is None:
        raise SystemExit("--op claim-level 必须提供 --level")
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")

    api = api_client
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    started = time.time()
    now = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {
        "schema": "aoqi-honor-medal/1",
        "collectedAt": now(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "op": args.op,
        "achievementId": args.achievement_id,
        "level": args.level,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "ambiguousPendingWrite": 0,
        "verifiedByReadback": False,
    }
    plan: dict[str, Any] = {"op": args.op, "canApply": False, "errors": []}
    outcome: dict[str, Any] | None = None
    verify: dict[str, Any] = {}
    before_overview: dict[str, Any] = {}
    after_overview: dict[str, Any] = {}

    with client:
        info_res = client.eval(build_info_js(args.wait_ms))
        raw = info_res.get("raw") if isinstance(info_res, dict) else None
        result["snapshot"] = {
            "ok": bool(info_res.get("ok")) if isinstance(info_res, dict) else False,
            "error": (info_res.get("error") if isinstance(info_res, dict) else "eval failed"),
            "readAt": info_res.get("readAt") if isinstance(info_res, dict) else None,
        }
        if not result["snapshot"]["ok"]:
            result["snapshot"]["rawError"] = response_error_message(raw)
            result["ok"] = False
            result["elapsedSec"] = round(time.time() - started, 1)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            WRITE_UTILS.finalize_write_result(result, action="请先只读复核荣誉勋章结果")
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(build_summary(result))
            print(out_path)
            return 2
        try:
            before_overview = build_overview(config, raw)
        except StateError as e:
            result["snapshot"]["parseError"] = str(e)
            result["ok"] = False
            result["elapsedSec"] = round(time.time() - started, 1)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            WRITE_UTILS.finalize_write_result(result, action="请先只读复核荣誉勋章结果")
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(f"荣誉勋章状态解析失败：{e}")
            print(out_path)
            return 2
        result["snapshot"].update(before_overview)
        if args.op == "claim-achievement":
            plan = plan_claim_achievement(config, before_overview, args.achievement_id or 0)
        elif args.op == "claim-level":
            plan = plan_claim_level(config, before_overview, args.level or 0)
        result["plan"] = plan

        if args.apply and plan.get("canApply"):
            cmd = CLAIM_ACHIEVEMENT_CMD if args.op == "claim-achievement" else CLAIM_LEVEL_CMD
            try:
                outcome = client.eval(build_claim_js(cmd, plan["payload"], args.wait_ms))
            except Exception as e:  # noqa: BLE001
                outcome = {"ok": False, "sent": False, "error": f"eval exception: {e}"}
            result["outcome"] = outcome
            raw_resp = outcome.get("resp") if isinstance(outcome, dict) else None
            status = _classify_response(raw_resp)
            result["writeAttempted"] = 1
            if isinstance(outcome, dict) and outcome.get("ok"):
                result["writeOk"] = 1
                proceed_readback = True
            elif isinstance(outcome, dict) and outcome.get("sent") and status["ambiguous"]:
                result["ambiguousWrite"] = 1
                proceed_readback = True
            else:
                proceed_readback = False
            if not proceed_readback:
                verify = {"error": outcome.get("error") or response_error_message(raw_resp) or "写入失败"}
            else:
                time.sleep(0.6)
                after_res = client.eval(build_info_js(args.wait_ms))
                after_raw = after_res.get("raw") if isinstance(after_res, dict) else None
                result["after"] = {
                    "ok": bool(after_res.get("ok")) if isinstance(after_res, dict) else False,
                    "error": (after_res.get("error") if isinstance(after_res, dict) else "eval failed"),
                    "readAt": after_res.get("readAt") if isinstance(after_res, dict) else None,
                }
                if result["after"]["ok"]:
                    try:
                        after_overview = build_overview(config, after_raw)
                    except StateError as e:
                        result["after"]["parseError"] = str(e)
                        result["verify"] = {"error": f"写后状态解析失败：{e}"}
                        result["ok"] = False
                    else:
                        result["after"].update(after_overview)
                        if args.op == "claim-achievement":
                            verify_ok, verify = verify_claim_achievement(plan, before_overview, after_overview)
                        else:
                            verify_ok, verify = verify_claim_level(plan, before_overview, after_overview)
                        result["verify"] = verify
                        result["ok"] = bool(verify_ok)
                        if verify_ok and status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] = 1
                            result["verify"]["verifiedByReadback"] = True
                else:
                    verify = {"error": "写后回读失败：" + str(result["after"].get("error"))}
                    result["verify"] = verify
                    result["ok"] = False
        else:
            result["ok"] = bool(before_overview) and (bool(plan.get("canApply")) if args.op.startswith("claim-") else True)
            if args.apply and not plan.get("canApply"):
                result["applyError"] = "计划不可执行，未发送任何写请求"

    result["elapsedSec"] = round(time.time() - started, 1)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核荣誉勋章结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    print(build_summary(result))
    print(out_path)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
