#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奥奇传说「下一步」只读汇总器。

把多个标准只读预览脚本输出的新鲜快照聚合为可执行下一步：
- `aoqi-activity.py`（schema `aoqi-activity/1`）
- `aoqi-daily.py`（schema `aoqi-daily/1`）
- `aoqi-vipgift.py`（schema `aoqi-vipgift/1`）
- `aoqi-eternalbattlefield.py --op info`（schema `aoqi-eternalbattlefield/1`）
- `aoqi-eternalbattlefield-shop.py`（schema `aoqi-eternalbattlefield-shop/1`）

只使用 `--max-age-minutes` 内的快照；过期、损坏、ok=false 或未提供的来源
不产出下一步。永恒战场普通关卡若在尝试记录中已失败则不推荐该关卡，改列入
blocked 并保留伤害占比与缺口。结果 JSON 只写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-next-step.json")
DEFAULT_ATTEMPT_LEDGER = os.path.join(os.path.dirname(REPO), ".aoqi-ebf-attempts.json")

SOURCE_SCHEMAS = {
    "activity": "aoqi-activity/1",
    "daily": "aoqi-daily/1",
    "vipgift": "aoqi-vipgift/1",
    "ebf-info": "aoqi-eternalbattlefield/1",
    "ebf-shop": "aoqi-eternalbattlefield-shop/1",
}

ACTIVITY_LABELS = {
    "fiveday": "五日福利",
    "bilibili": "哔哩哔哩激励",
    "reback-login": "回归签到",
    "reback-collect": "回归收集奖励",
    "reback-memory": "回归回忆奖励",
    "reback-task": "回归每日任务",
    "reback-skin": "回归皮肤",
    "qjfk": "年费团队送豪礼",
    "yp-draw": "2027年费预热抽奖",
    "yp-forge": "2027年费预热锻造",
    "yp-preorder": "2027年费预热预购",
    "yp-preview": "2027年费预热四期宝库",
    "xnb-pass": "小诺生日通行证",
    "star-rank": "奥奇之星",
}


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_next_step", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_time(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _doc_timestamp(doc: dict[str, Any]) -> Any:
    for key in ("generatedAt", "collectedAt", "finishedAt"):
        if doc.get(key):
            return doc.get(key)
    return None


def _as_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _names_preview(values: Any, limit: int = 3) -> list[str]:
    out: list[str] = []
    if isinstance(values, list):
        for item in values:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                text = item.get("desc") or item.get("name") or item.get("rewardDesc")
                if isinstance(text, str) and text.strip():
                    out.append(text.strip())
            if len(out) >= limit:
                break
    return out


def check_freshness(kind: str, doc: dict[str, Any], now: dt.datetime,
                    max_age_minutes: float) -> dict[str, Any]:
    expected_schema = SOURCE_SCHEMAS[kind]
    status: dict[str, Any] = {
        "source": kind,
        "schema": doc.get("schema"),
        "timestamp": _doc_timestamp(doc),
        "ageMinutes": None,
        "fresh": False,
        "usable": False,
        "error": None,
    }
    if doc.get("schema") != expected_schema:
        status["error"] = f"schema 不匹配：期望 {expected_schema}，实际 {doc.get('schema')!r}"
        return status
    ts = parse_time(status["timestamp"])
    if ts is None:
        status["error"] = "缺少可解析的生成时间"
        return status
    age_min = (now - ts).total_seconds() / 60.0
    status["ageMinutes"] = round(age_min, 2)
    if age_min < -5:
        status["error"] = "快照时间晚于当前时间超过 5 分钟"
        return status
    if age_min > max_age_minutes:
        status["error"] = f"快照已过期（{status['ageMinutes']} 分钟 > {max_age_minutes} 分钟）"
        return status
    status["fresh"] = True
    if doc.get("ok") is False:
        status["error"] = "快照 ok=false"
        return status
    status["usable"] = True
    return status


def _collect_activity(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                      blocked: list[dict[str, Any]]) -> None:
    activities = doc.get("activities")
    if not isinstance(activities, dict):
        return
    for name, act in activities.items():
        if not isinstance(act, dict) or act.get("ok") is False:
            continue
        label = ACTIVITY_LABELS.get(name, name)
        claimable = _as_int(act.get("claimable")) + _as_int(act.get("claimableFixed"))
        items = _names_preview(act.get("items") or act.get("claimableDetails"))
        if claimable > 0:
            detail = f"可领 {claimable} 项"
            if items:
                detail += "：" + "、".join(items)
            next_steps.append({
                "id": f"activity:{name}:claim",
                "priority": 10,
                "action": "claim",
                "title": f"领取{label}",
                "detail": detail,
                "source": "activity",
                "requiresUserConfirmation": True,
                "evidence": {"activity": name, "claimable": claimable, "items": items},
            })
        needs_select = act.get("needsSelect")
        if isinstance(needs_select, list) and needs_select:
            next_steps.append({
                "id": f"activity:{name}:select",
                "priority": 15,
                "action": "select",
                "title": f"{label}有自选奖励待确认",
                "detail": f"待选自选 {len(needs_select)} 项，需先核对候选池与账号养成后给出唯一推荐",
                "source": "activity",
                "requiresUserConfirmation": True,
                "evidence": {"activity": name, "needsSelectCount": len(needs_select)},
            })
        if name == "yp-preview":
            goods = act.get("exchangeableGoods")
            if isinstance(goods, list) and goods:
                names = _names_preview(goods, limit=3)
                detail = f"可兑换 {len(goods)} 项"
                if names:
                    detail += "：" + "、".join(names)
                next_steps.append({
                    "id": "activity:yp-preview:exchange",
                    "priority": 45,
                    "action": "exchange",
                    "title": "2027年费预热四期宝库有可兑换项",
                    "detail": detail,
                    "source": "activity",
                    "requiresUserConfirmation": True,
                    "evidence": {"exchangeableGoodCount": len(goods)},
                })


def _collect_daily(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                   blocked: list[dict[str, Any]]) -> None:
    summary = doc.get("summary") if isinstance(doc.get("summary"), dict) else {}
    sign = summary.get("sign") if isinstance(summary.get("sign"), dict) else {}
    daily = summary.get("daily") if isinstance(summary.get("daily"), dict) else {}
    fixed_count = len(sign.get("claimableFixed") or [])
    needs_select = sign.get("needsSelect") or []
    day_count = sum(1 for p in (daily.get("dayPrizes") or []) if isinstance(p, dict) and p.get("claimable"))
    week_count = sum(1 for p in (daily.get("weekPrizes") or []) if isinstance(p, dict) and p.get("claimable"))
    if fixed_count or day_count or week_count:
        details = []
        if fixed_count:
            details.append(f"签到固定奖励 {fixed_count} 项")
        if day_count:
            details.append(f"今日活跃 {day_count} 档")
        if week_count:
            details.append(f"本周活跃 {week_count} 档")
        next_steps.append({
            "id": "daily:claim",
            "priority": 20,
            "action": "claim",
            "title": "领取每日签到/活跃奖励",
            "detail": "，".join(details),
            "source": "daily",
            "requiresUserConfirmation": True,
            "evidence": {"fixed": fixed_count, "day": day_count, "week": week_count},
        })
    if isinstance(needs_select, list) and needs_select:
        next_steps.append({
            "id": "daily:select",
            "priority": 16,
            "action": "select",
            "title": "每日签到有自选奖励待确认",
            "detail": f"待选 {len(needs_select)} 项",
            "source": "daily",
            "requiresUserConfirmation": True,
            "evidence": {"needsSelectCount": len(needs_select)},
        })


def _collect_vipgift(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                     blocked: list[dict[str, Any]]) -> None:
    summary = doc.get("summary") if isinstance(doc.get("summary"), dict) else {}
    weekly = summary.get("weekly") if isinstance(summary.get("weekly"), dict) else {}
    monthly = summary.get("monthly") if isinstance(summary.get("monthly"), dict) else {}
    names = []
    if weekly.get("canClaim") is True:
        names.append("周礼包")
    if monthly.get("canClaim") is True:
        names.append("月礼包")
    if names:
        next_steps.append({
            "id": "vipgift:claim",
            "priority": 30,
            "action": "claim",
            "title": "领取VIP" + "/".join(names),
            "detail": f"VIP{summary.get('vipLevel') if summary.get('vipLevel') is not None else ''} 可领：" + "、".join(names),
            "source": "vipgift",
            "requiresUserConfirmation": True,
            "evidence": {"weekly": weekly.get("canClaim"), "monthly": monthly.get("canClaim")},
        })


def _collect_ebf_info(doc: dict[str, Any], ledger: dict[str, Any],
                      next_steps: list[dict[str, Any]], blocked: list[dict[str, Any]]) -> None:
    state = doc.get("stateBefore") if isinstance(doc.get("stateBefore"), dict) else {}
    summary = doc.get("summary") if isinstance(doc.get("summary"), dict) else {}
    next_fight = state.get("nextFight") or summary.get("nextFight")
    if not isinstance(next_fight, dict):
        return
    campaign = next_fight.get("campaign")
    big = next_fight.get("bigLevel")
    sub = next_fight.get("subLevel")
    if campaign is None or big is None or sub is None:
        return
    key = f"{int(campaign)}:{int(big)}:{int(sub)}"
    rec = (ledger.get("attempts") or {}).get(key) if isinstance(ledger, dict) else None
    campaigns = state.get("campaigns") or summary.get("campaigns") or []
    camp_name = ""
    if isinstance(campaigns, list) and campaigns and isinstance(campaigns[0], dict):
        camp_name = str(campaigns[0].get("name") or "")
    title = f"挑战永恒战场「{camp_name}」第{int(big) + 1}大关第{int(sub) + 1}小关"
    if isinstance(rec, dict) and rec.get("lastResult") == "failed":
        blocked.append({
            "id": f"ebf:blocked:{key}",
            "source": "ebf-info",
            "title": title,
            "reason": "该关卡上次挑战失败且已触发单次失败即停",
            "evidence": {
                "bossHp": rec.get("bossHp"),
                "damage": rec.get("damage"),
                "damagePct": rec.get("damagePct"),
                "damageGap": rec.get("damageGap"),
            },
            "nextAction": "先换阵容或补强，再按用户明确指令重试（需 --allow-retry）",
        })
        return
    buffs = next_fight.get("buffIds") or []
    detail = f"Boss 血量 {next_fight.get('bossHp')}"
    if buffs:
        detail += f"，可用增益 {buffs}"
    next_steps.append({
        "id": f"ebf:fight:{key}",
        "priority": 60,
        "action": "challenge",
        "title": title,
        "detail": detail,
        "source": "ebf-info",
        "requiresUserConfirmation": True,
        "evidence": {
            "campaign": campaign,
            "bigLevel": big,
            "subLevel": sub,
            "bossHp": next_fight.get("bossHp"),
            "buffIds": buffs,
        },
    })


def _collect_ebf_shop(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                      blocked: list[dict[str, Any]]) -> None:
    available = None
    for container in (doc.get("snapshot"), doc.get("after"), doc):
        if isinstance(container, dict) and isinstance(container.get("available"), list):
            available = container.get("available")
            break
    if not available:
        return
    names = [str(x.get("name") or "") for x in available[:3] if isinstance(x, dict)]
    detail = f"可兑换 {len(available)} 项"
    if names and any(names):
        detail += "：" + "、".join(n for n in names if n)
    next_steps.append({
        "id": "ebf-shop:exchange",
        "priority": 40,
        "action": "exchange",
        "title": "永恒战场商店有可兑换项",
        "detail": detail,
        "source": "ebf-shop",
        "requiresUserConfirmation": True,
        "evidence": {"availableCount": len(available), "names": names},
    })


def build_report(docs: dict[str, dict[str, Any] | None], ledger: dict[str, Any],
                 now: dt.datetime, max_age_minutes: float) -> dict[str, Any]:
    freshness: list[dict[str, Any]] = []
    next_steps: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    stale_sources: list[str] = []
    error_sources: list[str] = []
    missing_sources: list[str] = []
    for kind in SOURCE_SCHEMAS:
        doc = docs.get(kind)
        if not isinstance(doc, dict):
            missing_sources.append(kind)
            continue
        status = check_freshness(kind, doc, now, max_age_minutes)
        freshness.append(status)
        if not status["usable"]:
            if status.get("fresh"):
                error_sources.append(kind)
            else:
                stale_sources.append(kind)
            continue
        if kind == "activity":
            _collect_activity(doc, next_steps, blocked)
        elif kind == "daily":
            _collect_daily(doc, next_steps, blocked)
        elif kind == "vipgift":
            _collect_vipgift(doc, next_steps, blocked)
        elif kind == "ebf-info":
            _collect_ebf_info(doc, ledger, next_steps, blocked)
        elif kind == "ebf-shop":
            _collect_ebf_shop(doc, next_steps, blocked)
    next_steps.sort(key=lambda x: (x["priority"], x["id"]))
    return {
        "schema": "aoqi-next-step/1",
        "generatedAt": now.isoformat(),
        "maxAgeMinutes": max_age_minutes,
        "freshness": freshness,
        "staleSources": stale_sources,
        "errorSources": error_sources,
        "missingSources": missing_sources,
        "nextSteps": next_steps,
        "recommended": next_steps[0]["id"] if next_steps else None,
        "blocked": blocked,
    }


def load_ledger(path: str) -> dict[str, Any]:
    if not path or not os.path.exists(path):
        return {"schema": "aoqi-ebf-attempts/1", "attempts": {}}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"schema": "aoqi-ebf-attempts/1", "attempts": {}, "warning": f"无法读取尝试记录：{path}"}
    if not isinstance(data, dict) or not isinstance(data.get("attempts"), dict):
        return {"schema": "aoqi-ebf-attempts/1", "attempts": {}, "warning": f"尝试记录格式无效：{path}"}
    return data


def load_doc(path: str) -> dict[str, Any] | None:
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        return {"schema": None, "ok": False, "error": str(exc)}
    return data if isinstance(data, dict) else {"schema": None, "ok": False, "error": "JSON 根对象不是对象"}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="下一步只读汇总（从新鲜标准只读预览快照聚合）")
    ap.add_argument("--activity", default="", help="aoqi-activity.py 只读预览输出 JSON")
    ap.add_argument("--daily", default="", help="aoqi-daily.py 只读预览输出 JSON")
    ap.add_argument("--vipgift", default="", help="aoqi-vipgift.py 只读输出 JSON")
    ap.add_argument("--ebf-info", default="", help="aoqi-eternalbattlefield.py --op info 输出 JSON")
    ap.add_argument("--ebf-shop", default="", help="aoqi-eternalbattlefield-shop.py 只读预览/回读输出 JSON")
    ap.add_argument("--ebf-attempt-ledger", default=DEFAULT_ATTEMPT_LEDGER)
    ap.add_argument("--max-age-minutes", type=float, default=30.0)
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}）")
    ap.add_argument("--now", default="", help="调试用：指定当前时间 ISO8601（默认系统 UTC）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    wu = load_write_utils()
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    now = parse_time(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print("错误：--now 不是合法 ISO8601 时间", file=sys.stderr)
        return 2
    docs = {
        "activity": load_doc(args.activity),
        "daily": load_doc(args.daily),
        "vipgift": load_doc(args.vipgift),
        "ebf-info": load_doc(args.ebf_info),
        "ebf-shop": load_doc(args.ebf_shop),
    }
    report = build_report(docs, load_ledger(args.ebf_attempt_ledger), now, args.max_age_minutes)
    wu.atomic_write_json(out_path, report, indent=2)
    if report["nextSteps"]:
        print("下一步建议：")
        for i, step in enumerate(report["nextSteps"], 1):
            print(f"{i}. [{step['action']}] {step['title']}：{step['detail']}")
    else:
        print("当前没有基于新鲜只读快照验证的可执行下一步。")
    if report["staleSources"]:
        print("已忽略过期/无效来源：" + "、".join(report["staleSources"]), file=sys.stderr)
    if report["missingSources"]:
        print("未提供来源：" + "、".join(report["missingSources"]) + "（不作为可执行依据）", file=sys.stderr)
    for item in report["blocked"]:
        print(f"已阻断：{item['title']}；{item['reason']}（建议：{item['nextAction']}）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
