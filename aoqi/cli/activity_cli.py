"""活动奖励只读预览与固定奖励领取 CLI 主流程。

从 `scripts/aoqi-activity.py` 迁入；脚本保留可注入 API/预领取刷新 loader、
QJFK 选择配置入口与 `main` 薄包装，确保现有 monkeypatch 与门禁仍然生效。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from aoqi.activity.activity_core import (
    attach_fiveday_details,
    build_activity_js,
    build_reback_skin_draw_config,
    build_reback_skin_progress_select_config,
    build_reback_skin_select_config,
    build_select_config,
    build_xnb_pass_select_config,
    build_yp_preview_plan_config,
    needs_owned_refresh_before_apply,
    parse_activities,
    should_refresh_owned_after_activity,
    summarize,
)
from aoqi.core import write_utils as WRITE_UTILS
from aoqi.exchange.reback_exchange import DEFAULT_OWNED_PATH, annotate_reback_exchange

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity.json")
SUPPORTED = ["fiveday", "bilibili", "reback-login", "reback-collect", "reback-memory", "reback-task", "reback-skin", "qjfk",
             "yp-draw", "yp-forge", "yp-preorder", "yp-preview", "xnb-pass", "star-rank"]


def run_main(argv: list[str] | None = None, *, load_api, load_preclaim_refresh,
             build_qjfk_select_config) -> int:
    ap = argparse.ArgumentParser(description="活动奖励只读预览与固定奖励领取（默认只读，--apply 才领固定奖励，自选奖励不自动领）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--activities", help=f"要处理的活动，逗号分隔（可选：{', '.join(SUPPORTED)}；默认全部）")
    ap.add_argument("--apply", action="store_true", help="领取固定奖励；不传时只读预览")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    ap.add_argument("--select-task", help="kind:select 已批准任务契约（配合 --apply 领取回归签到指定精灵神运极品）")
    ap.add_argument("--select-index", type=int, help="回归签到自选奖励 index（当前支持 0=第1天通灵师任选、2=第3天、9=第10天）")
    ap.add_argument("--select-choice", help="已确认方案中的具体选项名，如「[灵初]业火虚无·伏妖」")
    ap.add_argument("--select-race", type=int, help="可选：强制校验目标精灵 raceId")
    ap.add_argument("--qjfk-task", help="年费团队送豪礼 kind:select 已批准任务契约")
    ap.add_argument("--qjfk-index", type=int, help="年费团队送豪礼档位 index（Strengthen 2/5、Material 0/1/3/4、PetPool 1/4）")
    ap.add_argument("--qjfk-option", type=int, help="年费团队送豪礼选项 index（0/1；Strengthen 需配合 --qjfk-pet，PetPool 需配合 --qjfk-race，Material 都不需要）")
    ap.add_argument("--qjfk-choice", help="已确认方案中的具体选项名")
    ap.add_argument("--qjfk-pet", type=int, help="Strengthen 目标精灵 pet 实例 id；Material/PetPool 不使用")
    ap.add_argument("--qjfk-race", type=int, help="PetPool 必填：候选精灵 raceId；Strengthen 可选：强制校验目标精灵 raceId")
    ap.add_argument("--qjfk-evolve", action="store_true", help="PetPool 的 PetOpen 候选领取成功后在活动会话内执行官方 1022_1 进化并回读")
    ap.add_argument("--qjfk-evolve-pet", type=int, help="配合 --qjfk-evolve 指定放入进化的前置精灵实例 id；不传时按背包优先/等级/实例自动选择")
    ap.add_argument("--reback-skin-task", help="回归皮肤任选大奖 kind:select 已批准任务契约")
    ap.add_argument("--reback-skin-option", type=int, help="皮肤任选选项 index（0..15，15=皮肤碎片*100）")
    ap.add_argument("--reback-skin-choice", help="已确认方案中的具体选项名，如「P92·正理」")
    ap.add_argument("--reback-skin-draw", type=int, help="回归抽皮肤抽奖次数（每抽消耗 20 代币，必须配合 --apply 且仅用户明确点名时使用）")
    ap.add_argument("--reback-skin-progress-task", help="回归抽皮肤 Choice 进度奖励 kind:select 已批准任务契约")
    ap.add_argument("--reback-skin-progress-index", type=int, help="回归抽皮肤 Choice 进度奖励 index（0/1/2/3/5/7）")
    ap.add_argument("--reback-skin-progress-option", type=int, help="进度奖励选项 index（0=首项，1=次项）")
    ap.add_argument("--reback-skin-progress-choice", help="已确认方案中的具体进度选项名")
    ap.add_argument("--reback-skin-progress-pet", type=int, help="选择「放入精灵激活专属星迹」时的背包精灵实例 id")
    ap.add_argument("--reback-skin-progress-chain", type=int, help="可选：专属星迹链下标；未传时要求该精灵仅有一条未点亮专属星迹链")
    ap.add_argument("--yp-preview-task", help="2027年费预热四期宝库兑换 kind:select 已批准任务契约")
    ap.add_argument("--yp-preview-plan", help="宝库兑换计划：index[:qty] 逗号分隔，如 0:1,1:5,2:4")
    ap.add_argument("--yp-preview-target", action="append", default=[], help="强化商品目标：index:petId，可重复（组合43多次兑换按目标顺序分配元魂槽）")
    ap.add_argument("--xnb-pass-task", help="小诺生日通行证自选奖励 kind:select 已批准任务契约")
    ap.add_argument("--xnb-pass-level", type=int, help="小诺生日通行证档位 1..30（免费自选仅第 30 档）")
    ap.add_argument("--xnb-pass-tier", choices=["free", "paid"], help="通行证档位：free=同游赠礼，paid=同心臻礼（需已购买）")
    ap.add_argument("--xnb-pass-option", type=int, help="选项 index：免费第30档 0=指定精灵源兽神觉提升1阶/1=源兽碎片×38；付费档按预览 options")
    ap.add_argument("--xnb-pass-choice", help="已确认方案中的具体选项名")
    ap.add_argument("--xnb-pass-pet", type=int, help="免费第30档 option=0 的背包精灵实例 id")
    ap.add_argument("--xnb-pass-race", type=int, help="可选：校验免费第30档目标精灵 raceId 在官方候选内")
    ap.add_argument("--xnb-pass-include-paid", action="store_true", help="付费档固定材料奖励随 --apply 一并领取（仅账号已购买同心臻礼时生效）")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻领取请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包的毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    ap.add_argument("--active-only", action="store_true",
                    help="只读摘要过滤 available=false 的已结束/未开放活动（输出 JSON 仍保留原始条目）")
    ap.add_argument("--owned-out", help="预览标注/领取前刷新所使用的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    activities = parse_activities(args.activities)
    select = build_select_config(
        args.select_task, args.select_index, args.select_choice,
        args.select_race, activities, bool(args.apply),
    )
    qjfk_select = build_qjfk_select_config(
        args.qjfk_task, args.qjfk_index, args.qjfk_option, args.qjfk_choice,
        args.qjfk_pet, args.qjfk_race, activities, bool(args.apply), bool(args.qjfk_evolve),
        args.qjfk_evolve_pet,
    )
    reback_skin_draw = build_reback_skin_draw_config(args.reback_skin_draw, activities, bool(args.apply))
    reback_skin_select = build_reback_skin_select_config(
        args.reback_skin_task, args.reback_skin_option, args.reback_skin_choice,
        activities, bool(args.apply),
    )
    reback_skin_progress_select = build_reback_skin_progress_select_config(
        args.reback_skin_progress_task, args.reback_skin_progress_index, args.reback_skin_progress_option,
        args.reback_skin_progress_choice, args.reback_skin_progress_pet, args.reback_skin_progress_chain,
        activities, bool(args.apply),
    )
    if reback_skin_draw > 0 and reback_skin_select:
        raise SystemExit("回归抽皮肤抽奖与皮肤任选不能在同一批执行：先抽奖并重新只读预览后再确认选择")
    if reback_skin_draw > 0 and reback_skin_progress_select:
        raise SystemExit("回归抽皮肤抽奖与 Choice 进度奖励不能在同一批执行：先抽奖并重新只读预览后再确认选择")
    if reback_skin_select and reback_skin_progress_select:
        raise SystemExit("回归抽皮肤皮肤任选与 Choice 进度奖励不能在同一批执行：分批选择并逐次回读确认")
    yp_preview_owned_path = (args.owned_out or os.environ.get("AOQI_OWNED_FILE")
                             or os.path.join(os.path.dirname(REPO), "aoqi-owned.json"))
    yp_preview_plan = build_yp_preview_plan_config(
        args.yp_preview_task, args.yp_preview_plan, args.yp_preview_target,
        activities, bool(args.apply), yp_preview_owned_path,
    )
    xnb_pass_select = build_xnb_pass_select_config(
        args.xnb_pass_task, args.xnb_pass_level, args.xnb_pass_tier, args.xnb_pass_option,
        args.xnb_pass_choice, args.xnb_pass_pet, args.xnb_pass_race,
        activities, bool(args.apply),
    )

    api = load_api()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    owned_refresh = None
    refresh_error = None
    with client:
        if args.apply and needs_owned_refresh_before_apply(activities, select, qjfk_select, yp_preview_plan,
                                                            xnb_pass_select):
            refresh_mod = load_preclaim_refresh()
            try:
                owned_refresh = refresh_mod.read_and_refresh_owned(
                    client, out_path=args.owned_out, source="aoqi-activity preclaim", wait_ms=args.wait_ms,
                )
                refresh_mod.require_refresh_ok(owned_refresh, "领取精灵")
            except refresh_mod.RefreshError as e:
                refresh_error = str(e)
                owned_refresh = {"ok": False, "error": refresh_error}
                val = {"ok": False, "applied": False, "activities": {}, "errors": [refresh_error], "ownedRefresh": owned_refresh}
            else:
                val = client.eval(build_activity_js(activities, bool(args.apply), args.throttle_ms, args.wait_ms,
                                                   select, qjfk_select, reback_skin_select, reback_skin_draw,
                                                   reback_skin_progress_select, yp_preview_plan,
                                                   bool(args.xnb_pass_include_paid), xnb_pass_select))
        else:
            val = client.eval(build_activity_js(activities, bool(args.apply), args.throttle_ms, args.wait_ms,
                                               select, qjfk_select, reback_skin_select, reback_skin_draw,
                                               reback_skin_progress_select, yp_preview_plan,
                                               bool(args.xnb_pass_include_paid), xnb_pass_select))
        if args.apply and should_refresh_owned_after_activity(val) and not refresh_error:
            refresh_mod = load_preclaim_refresh()
            try:
                owned_refresh_after = refresh_mod.read_and_refresh_owned(
                    client, out_path=args.owned_out, source="aoqi-activity postwrite", wait_ms=args.wait_ms,
                )
            except Exception as e:
                owned_refresh_after = {"ok": False, "error": str(e)}
            val["ownedRefreshAfter"] = owned_refresh_after
            val["cacheStale"] = not (isinstance(owned_refresh_after, dict) and owned_refresh_after.get("ok") is True)
    if owned_refresh is not None:
        val["ownedRefresh"] = owned_refresh
    if refresh_error:
        val["applyError"] = f"领取前拥有精灵刷新失败，未发送任何写请求：{refresh_error}"
    refresh_warnings = []
    for refresh_info in (val.get("ownedRefresh"), val.get("ownedRefreshAfter")):
        refresh_warnings.extend(WRITE_UTILS.refresh_warning_messages(refresh_info))
    if refresh_warnings:
        existing_warnings = list(val.get("warnings") or [])
        for msg in refresh_warnings:
            if msg not in existing_warnings:
                existing_warnings.append(msg)
        val["warnings"] = existing_warnings
    val["schema"] = "aoqi-activity/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    val["activitiesRequested"] = activities
    attach_fiveday_details(val)
    annotate_reback_exchange(val, args.owned_out or DEFAULT_OWNED_PATH)
    WRITE_UTILS.finalize_write_result(val, action="请先只读复核领取/进化结果")
    WRITE_UTILS.atomic_write_json(out_path, val, indent=1)
    summary = summarize(val, active_only=bool(args.active_only))
    summary["out"] = out_path
    summary["elapsedSec"] = val.get("elapsedSec")
    summary["ownedRefresh"] = val.get("ownedRefresh")
    summary["ownedRefreshAfter"] = val.get("ownedRefreshAfter")
    summary["applyError"] = val.get("applyError")
    summary["strictRefresh"] = bool(args.strict_refresh)
    print(json.dumps(summary, ensure_ascii=False))
    if not val.get("ok"):
        return 2
    if args.strict_refresh and summary.get("cacheStale"):
        return 3
    return 0
