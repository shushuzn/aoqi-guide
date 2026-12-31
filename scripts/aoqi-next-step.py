#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奥奇传说「下一步」只读汇总器。

把多个标准只读预览脚本输出的新鲜快照聚合为可执行下一步：
- `aoqi-activity.py`（schema `aoqi-activity/1`）
- `aoqi-daily.py`（schema `aoqi-daily/1`）
- `aoqi-vipgift.py`（schema `aoqi-vipgift/1`）
- `aoqi-urc.py --op info`（schema `aoqi-urc/1`）
- `aoqi-longtingxunli.py --op info`（schema `aoqi-longtingxunli/1`）
- `aoqi-lingchuwen.py --op info`（schema `aoqi-lingchuwen/1`）
- `aoqi-eternalbattlefield.py --op info`（schema `aoqi-eternalbattlefield/1`）
- `aoqi-eternalbattlefield-shop.py`（schema `aoqi-eternalbattlefield-shop/1`）

只使用 `--max-age-minutes`（有限正数）内的快照；过期、损坏、`ok` 非 true、内层
结构畸形或未提供的来源不产出下一步，内层结构畸形记入 `errorSources` 与 `warnings`。
永恒战场普通关卡若在尝试记录中已失败则不推荐该关卡，改列入 `blocked` 并保留伤害
占比与缺口；尝试记录损坏或任一记录条目格式无效时同样不推荐永恒战场关卡。
每条建议附带只读 `suggestedCommand`（不含任何写参数）。结果 JSON 只写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import shlex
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
    "urc": "aoqi-urc/1",
    "ltxl": "aoqi-longtingxunli/1",
    "lingchuwen": "aoqi-lingchuwen/1",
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

_WRITE_UTILS = None
_EXCHANGE_POLICY = None


class SourceFormatError(ValueError):
    """来源快照内层结构不符合预期。"""


def load_write_utils():
    global _WRITE_UTILS
    if _WRITE_UTILS is not None:
        return _WRITE_UTILS
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_next_step", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _WRITE_UTILS = mod
    return mod


def load_exchange_policy():
    global _EXCHANGE_POLICY
    if _EXCHANGE_POLICY is not None:
        return _EXCHANGE_POLICY
    path = os.path.join(HERE, "aoqi-exchange-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_exchange_policy_next_step", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _EXCHANGE_POLICY = mod
    return mod


def parse_time(value: Any) -> dt.datetime | None:
    return load_write_utils().parse_utc_timestamp(value)


def _doc_timestamp(doc: dict[str, Any]) -> Any:
    for key in ("generatedAt", "collectedAt", "finishedAt"):
        if doc.get(key):
            return doc.get(key)
    return None


def _as_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _need_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SourceFormatError(f"{label} 必须是对象，实际为 {type(value).__name__}")
    return value


def _need_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise SourceFormatError(f"{label} 必须是数组，实际为 {type(value).__name__}")
    return value


def _opt_dict(container: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    value = container.get(key)
    if value is None:
        return {}
    return _need_dict(value, f"{label}.{key}")


def _opt_list(container: dict[str, Any], key: str, label: str) -> list[Any]:
    value = container.get(key)
    if value is None:
        return []
    return _need_list(value, f"{label}.{key}")


def _need_int_field(container: dict[str, Any], key: str, label: str) -> int:
    value = container.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise SourceFormatError(f"{label}.{key} 必须是整数，实际为 {value!r}")
    return value


def _need_bool_field(container: dict[str, Any], key: str, label: str) -> bool:
    value = container.get(key)
    if not isinstance(value, bool):
        raise SourceFormatError(f"{label}.{key} 必须是布尔值，实际为 {value!r}")
    return value


def _opt_bool_field(container: dict[str, Any], key: str, label: str) -> bool | None:
    value = container.get(key)
    if value is None:
        return None
    if not isinstance(value, bool):
        raise SourceFormatError(f"{label}.{key} 必须是布尔值，实际为 {value!r}")
    return value


def _opt_int_field(container: dict[str, Any], key: str, label: str, default: int = 0) -> int:
    value = container.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise SourceFormatError(f"{label}.{key} 必须是整数，实际为 {value!r}")
    return value


def _count_items(value: Any, label: str) -> int:
    if isinstance(value, list):
        for idx, item in enumerate(value):
            if isinstance(item, bool) or not isinstance(item, (int, dict, str)):
                raise SourceFormatError(
                    f"{label}[{idx}] 必须是整数、字符串或对象，实际为 {type(item).__name__}")
        return len(value)
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 0:
            raise SourceFormatError(f"{label} 不能为负数：{value}")
        return value
    raise SourceFormatError(f"{label} 必须是数组或非负整数，实际为 {type(value).__name__}")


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
    load_write_utils().validate_age_limit(
        max_age_minutes, allow_none=False, allow_zero=False, label="max_age_minutes")
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    else:
        now = now.astimezone(dt.timezone.utc)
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
    if "ok" in doc and doc.get("ok") is not True:
        status["error"] = f"快照 ok 非 true（{doc.get('ok')!r}）"
        return status
    status["usable"] = True
    return status


def _activity_command(name: str) -> str:
    return ("python3 scripts/aoqi-activity.py --activities " + shlex.quote(str(name))
            + " --out ../.aoqi-tmp/next-step-activity.json")


def _collect_activity(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                      blocked: list[dict[str, Any]]) -> None:
    activities = _need_dict(doc.get("activities"), "activity.activities")
    for name, act in activities.items():
        if not isinstance(name, str) or not name:
            raise SourceFormatError(f"activity.activities 的键必须是活动名字符串：{name!r}")
        label = f"activity.activities.{name}"
        _need_dict(act, label)
        ok = _need_bool_field(act, "ok", label)
        available = _opt_bool_field(act, "available", label)
        # 探测失败或明确标记不可用（含服务器 r=-26 的已结束/未开放活动）不产出下一步。
        if not ok or available is False:
            continue
        for key in ("claimableDetails", "items", "exchangeableGoods", "needsSelect",
                    "claimed", "remainingDetails", "claimedDetails", "paidFixedClaimable"):
            if key in act and act[key] is not None:
                _need_list(act[key], f"{label}.{key}")
        needs_select = act.get("needsSelect") or []
        for idx, item in enumerate(needs_select):
            _need_dict(item, f"{label}.needsSelect[{idx}]")
        goods = act.get("exchangeableGoods")
        if goods is not None:
            _need_list(goods, f"{label}.exchangeableGoods")
        claimable = 0
        for key in ("claimable", "claimableFixed"):
            if key in act and act[key] is not None:
                claimable += _count_items(act[key], f"{label}.{key}")
        items = _names_preview(act.get("items") or act.get("claimableDetails"))
        command = _activity_command(name)
        if claimable > 0:
            detail = f"可领 {claimable} 项"
            if items:
                detail += "：" + "、".join(items)
            next_steps.append({
                "id": f"activity:{name}:claim",
                "priority": 10,
                "action": "claim",
                "title": f"领取{ACTIVITY_LABELS.get(name, name)}",
                "detail": detail,
                "source": "activity",
                "requiresUserConfirmation": True,
                "suggestedCommand": command,
                "evidence": {"activity": name, "claimable": claimable, "items": items},
            })
        if needs_select:
            next_steps.append({
                "id": f"activity:{name}:select",
                "priority": 15,
                "action": "select",
                "title": f"{ACTIVITY_LABELS.get(name, name)}有自选奖励待确认",
                "detail": f"待选自选 {len(needs_select)} 项，需先核对候选池与账号养成后给出唯一推荐",
                "source": "activity",
                "requiresUserConfirmation": True,
                "suggestedCommand": command,
                "evidence": {"activity": name, "needsSelectCount": len(needs_select)},
            })
        if name == "yp-preview":
            if goods:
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
                    "suggestedCommand": command,
                    "evidence": {"exchangeableGoodCount": len(goods)},
                })


def _collect_daily(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                   blocked: list[dict[str, Any]]) -> None:
    summary = _need_dict(doc.get("summary"), "daily.summary")
    sign = _opt_dict(summary, "sign", "daily.summary")
    daily = _opt_dict(summary, "daily", "daily.summary")
    fixed = _opt_list(sign, "claimableFixed", "daily.summary.sign")
    needs_select = _opt_list(sign, "needsSelect", "daily.summary.sign")
    for idx, item in enumerate(fixed):
        _need_dict(item, f"daily.summary.sign.claimableFixed[{idx}]")
    for idx, item in enumerate(needs_select):
        _need_dict(item, f"daily.summary.sign.needsSelect[{idx}]")
    day_prizes = _opt_list(daily, "dayPrizes", "daily.summary.daily")
    week_prizes = _opt_list(daily, "weekPrizes", "daily.summary.daily")
    for idx, item in enumerate(day_prizes):
        label = f"daily.summary.daily.dayPrizes[{idx}]"
        _need_dict(item, label)
        _need_bool_field(item, "claimable", label)
        for flag in ("claimed", "eligible"):
            _opt_bool_field(item, flag, label)
    for idx, item in enumerate(week_prizes):
        label = f"daily.summary.daily.weekPrizes[{idx}]"
        _need_dict(item, label)
        _need_bool_field(item, "claimable", label)
        for flag in ("claimed", "eligible"):
            _opt_bool_field(item, flag, label)
    fixed_count = len(fixed)
    day_count = sum(1 for p in day_prizes if p["claimable"] is True)
    week_count = sum(1 for p in week_prizes if p["claimable"] is True)
    command = "python3 scripts/aoqi-daily.py --op info --out ../.aoqi-tmp/next-step-daily.json"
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
            "suggestedCommand": command,
            "evidence": {"fixed": fixed_count, "day": day_count, "week": week_count},
        })
    if needs_select:
        next_steps.append({
            "id": "daily:select",
            "priority": 16,
            "action": "select",
            "title": "每日签到有自选奖励待确认",
            "detail": f"待选 {len(needs_select)} 项",
            "source": "daily",
            "requiresUserConfirmation": True,
            "suggestedCommand": command,
            "evidence": {"needsSelectCount": len(needs_select)},
        })


def _collect_vipgift(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                     blocked: list[dict[str, Any]]) -> None:
    summary = _need_dict(doc.get("summary"), "vipgift.summary")
    weekly = _opt_dict(summary, "weekly", "vipgift.summary")
    monthly = _opt_dict(summary, "monthly", "vipgift.summary")
    weekly_claim = _need_bool_field(weekly, "canClaim", "vipgift.summary.weekly")
    monthly_claim = _need_bool_field(monthly, "canClaim", "vipgift.summary.monthly")
    names = []
    if weekly_claim:
        names.append("周礼包")
    if monthly_claim:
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
            "suggestedCommand": "python3 scripts/aoqi-vipgift.py --op info --out ../.aoqi-tmp/next-step-vipgift.json",
            "evidence": {"weekly": weekly_claim, "monthly": monthly_claim},
        })


def _collect_urc(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                 blocked: list[dict[str, Any]]) -> None:
    summary = _need_dict(doc.get("summary"), "urc.summary")
    raw_days = _need_list(summary.get("claimableDays"), "urc.summary.claimableDays")
    fixed: list[dict[str, Any]] = []
    choices: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_days):
        label = f"urc.summary.claimableDays[{idx}]"
        _need_dict(raw, label)
        day = _need_int_field(raw, "day", label)
        if day <= 0:
            raise SourceFormatError(f"{label}.day 必须为正整数：{day}")
        index = _opt_int_field(raw, "index", label)
        kind = raw.get("kind")
        if kind is not None and not isinstance(kind, str):
            raise SourceFormatError(f"{label}.kind 必须是字符串，实际为 {kind!r}")
        kind = kind or ""
        desc = raw.get("desc")
        if desc is not None and not isinstance(desc, str):
            raise SourceFormatError(f"{label}.desc 必须是字符串，实际为 {desc!r}")
        row = {"day": day, "index": index, "kind": kind}
        if (desc or "").strip():
            row["desc"] = desc.strip()
        (choices if kind.startswith("choice_") else fixed).append(row)
    command = "python3 scripts/aoqi-urc.py --op info --out ../.aoqi-tmp/next-step-urc.json"
    if fixed:
        labels = [f"第{d['day']}天（{d.get('desc') or d['kind'] or '奖励'}）" for d in fixed[:3]]
        detail = f"可领 {len(fixed)} 天：" + "、".join(labels)
        next_steps.append({
            "id": "urc:claim",
            "priority": 12,
            "action": "claim",
            "title": "领取活跃福利签到奖励",
            "detail": detail,
            "source": "urc",
            "requiresUserConfirmation": True,
            "suggestedCommand": command,
            "evidence": {"days": fixed},
        })
    if choices:
        labels = [f"第{d['day']}天（{d.get('desc') or d['kind']}）" for d in choices[:3]]
        detail = f"待选自选 {len(choices)} 天：" + "、".join(labels)
        next_steps.append({
            "id": "urc:select",
            "priority": 14,
            "action": "select",
            "title": "活跃福利有签到自选奖励待确认",
            "detail": detail + "；需先核对候选池与账号养成后给出唯一推荐",
            "source": "urc",
            "requiresUserConfirmation": True,
            "suggestedCommand": command,
            "evidence": {"days": choices},
        })


def _collect_ltxl(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                  blocked: list[dict[str, Any]]) -> None:
    summary = _need_dict(doc.get("summary"), "ltxl.summary")
    if _need_bool_field(summary, "open", "ltxl.summary") is False:
        return
    raw_rewards = _need_list(summary.get("scoreRewards"), "ltxl.summary.scoreRewards")
    rewards: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_rewards):
        label = f"ltxl.summary.scoreRewards[{idx}]"
        _need_dict(raw, label)
        eligible = _need_bool_field(raw, "eligible", label)
        claimed = _need_bool_field(raw, "claimed", label)
        server_id = _opt_int_field(raw, "serverId", label)
        threshold = _opt_int_field(raw, "threshold", label)
        desc = raw.get("desc")
        if desc is not None and not isinstance(desc, str):
            raise SourceFormatError(f"{label}.desc 必须是字符串，实际为 {desc!r}")
        if eligible and not claimed:
            rewards.append({
                "serverId": server_id,
                "threshold": threshold,
                "desc": desc or "",
            })
    claimable_count = _opt_int_field(summary, "claimableScoreCount", "ltxl.summary")
    if claimable_count < 0:
        raise SourceFormatError(f"ltxl.summary.claimableScoreCount 不能为负数：{claimable_count}")
    count = len(rewards) if rewards else claimable_count
    if count <= 0:
        return
    detail = f"可领 {count} 档积分奖励"
    if rewards:
        labels = [f"{r['threshold']}分档（{r['desc'] or '奖励'}）" for r in rewards[:3]]
        detail += "：" + "、".join(labels)
    next_steps.append({
        "id": "ltxl:claim-score",
        "priority": 18,
        "action": "claim",
        "title": "领取龙庭巡礼积分奖励",
        "detail": detail,
        "source": "ltxl",
        "requiresUserConfirmation": True,
        "suggestedCommand": "python3 scripts/aoqi-longtingxunli.py --op info --out ../.aoqi-tmp/next-step-ltxl.json",
        "evidence": {"claimableCount": count, "rewards": rewards,
                     "totalScore": _opt_int_field(summary, "totalScore", "ltxl.summary")},
    })


def _collect_lingchuwen(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                        blocked: list[dict[str, Any]]) -> None:
    summary = _need_dict(doc.get("summary"), "lingchuwen.summary")
    if _need_bool_field(summary, "complete", "lingchuwen.summary") is True:
        return
    stage = _need_int_field(summary, "nextStage", "lingchuwen.summary")
    remaining = _need_int_field(summary, "remainingWins", "lingchuwen.summary")
    passed = _opt_int_field(summary, "passed", "lingchuwen.summary")
    total = _opt_int_field(summary, "total", "lingchuwen.summary", default=15) or 15
    team_id = summary.get("nextTeamId")
    if team_id is not None and (isinstance(team_id, bool) or not isinstance(team_id, int)):
        raise SourceFormatError(f"lingchuwen.summary.nextTeamId 必须是整数，实际为 {team_id!r}")
    if not (1 <= stage <= 15) or remaining <= 0:
        return
    detail = f"当前通过 {passed}/{total} 阵，下一阵第{stage}阵"
    if isinstance(team_id, int) and not isinstance(team_id, bool) and team_id > 0:
        detail += f"（teamId={team_id}）"
    detail += f"，今日剩余 {remaining} 次"
    next_steps.append({
        "id": f"lingchuwen:fight:{stage}",
        "priority": 55,
        "action": "challenge",
        "title": f"挑战全民挑战·温第{stage}阵",
        "detail": detail,
        "source": "lingchuwen",
        "requiresUserConfirmation": True,
        "suggestedCommand": "python3 scripts/aoqi-lingchuwen.py --op info --out ../.aoqi-tmp/next-step-lingchuwen.json",
        "evidence": {"stage": stage, "teamId": team_id, "passed": passed, "total": total,
                     "remainingWins": remaining},
    })


def _collect_ebf_info(doc: dict[str, Any], ledger_attempts: dict[str, Any],
                      ledger_warning: str, next_steps: list[dict[str, Any]],
                      blocked: list[dict[str, Any]]) -> None:
    state_raw = doc.get("stateBefore")
    summary_raw = doc.get("summary")
    if state_raw is not None:
        state_raw = _need_dict(state_raw, "ebf-info.stateBefore")
    if summary_raw is not None:
        summary_raw = _need_dict(summary_raw, "ebf-info.summary")
    if state_raw is None and summary_raw is None:
        raise SourceFormatError("ebf-info 缺少对象类型的 stateBefore/summary")
    state = state_raw or {}
    summary = summary_raw or {}
    next_fight = state.get("nextFight") or summary.get("nextFight")
    if next_fight is None:
        return
    _need_dict(next_fight, "ebf-info.nextFight")
    campaign = _need_int_field(next_fight, "campaign", "ebf-info.nextFight")
    big = _need_int_field(next_fight, "bigLevel", "ebf-info.nextFight")
    sub = _need_int_field(next_fight, "subLevel", "ebf-info.nextFight")
    if campaign < 0 or big < 0 or sub < 0:
        raise SourceFormatError(
            f"ebf-info.nextFight 坐标不能为负数：{campaign}:{big}:{sub}")
    key = f"{campaign}:{big}:{sub}"
    campaigns_raw = state.get("campaigns")
    if campaigns_raw is None:
        campaigns_raw = summary.get("campaigns")
    if campaigns_raw is not None:
        _need_list(campaigns_raw, "ebf-info.campaigns")
        for idx, camp in enumerate(campaigns_raw):
            _need_dict(camp, f"ebf-info.campaigns[{idx}]")
    campaigns = campaigns_raw or []
    camp_name = ""
    matched = next((c for c in campaigns if _as_int(c.get("campaignId")) == campaign), None)
    if (matched is None and len(campaigns) == 1 and isinstance(campaigns[0], dict)
            and (isinstance(campaigns[0].get("campaignId"), bool)
                 or not isinstance(campaigns[0].get("campaignId"), int))):
        matched = campaigns[0]
    if matched is not None:
        name = matched.get("name")
        if name is not None and not isinstance(name, str):
            raise SourceFormatError(f"ebf-info.campaigns.name 必须是字符串，实际为 {name!r}")
        camp_name = str(name or "")
    title = f"挑战永恒战场「{camp_name}」第{big + 1}大关第{sub + 1}小关"
    if ledger_warning:
        blocked.append({
            "id": f"ebf:blocked:{key}",
            "source": "ebf-info",
            "title": title,
            "reason": "永恒战场尝试记录不可用，无法确认该关卡是否已失败并触发即停",
            "evidence": {"ledgerWarning": str(ledger_warning)},
            "nextAction": "先检查并修复尝试记录，再按最新尝试结果决定是否挑战",
        })
        return
    rec = ledger_attempts.get(key)
    if rec is not None and (not isinstance(rec, dict) or rec.get("lastResult") != "failed"):
        raise SourceFormatError(f"永恒战场尝试记录 {key} 格式无效")
    if rec is not None:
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
    buffs_raw = next_fight.get("buffIds")
    buffs = _need_list(buffs_raw, "ebf-info.nextFight.buffIds") if buffs_raw is not None else []
    for idx, buff in enumerate(buffs):
        if isinstance(buff, bool) or not isinstance(buff, int):
            raise SourceFormatError(
                f"ebf-info.nextFight.buffIds[{idx}] 必须是整数，实际为 {buff!r}")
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
        "suggestedCommand": "python3 scripts/aoqi-eternalbattlefield.py --op info --out ../.aoqi-tmp/next-step-ebf-info.json",
        "evidence": {
            "campaign": campaign,
            "bigLevel": big,
            "subLevel": sub,
            "bossHp": next_fight.get("bossHp"),
            "buffIds": buffs,
        },
    })


EBF_SHOP_CURRENCY = "4:3237"


def _collect_ebf_shop(doc: dict[str, Any], next_steps: list[dict[str, Any]],
                      blocked: list[dict[str, Any]]) -> None:
    containers: list[tuple[str, dict[str, Any]]] = []
    for key in ("snapshot", "after"):
        if key not in doc or doc[key] is None:
            continue
        container = _need_dict(doc[key], f"ebf-shop.{key}")
        ok = _opt_bool_field(container, "ok", f"ebf-shop.{key}")
        if key == "snapshot" and ok is False:
            raise SourceFormatError("ebf-shop.snapshot.ok 为 false，商店快照不可用")
        if ok is False:
            # after 读取失败时不得用其 available/shop/currency 继续汇总
            continue
        containers.append((key, container))
    official = dict(containers)
    candidates = list(containers) + [("root", doc)]
    available = None
    active_label = "ebf-shop"
    active_container: dict[str, Any] = doc
    found = False
    for label, container in candidates:
        if "available" in container:
            available = _need_list(container.get("available"), f"ebf-shop.{label}.available")
            active_label = label
            active_container = container
            found = True
            break
    if not found:
        raise SourceFormatError("ebf-shop 缺少 available 列表")
    currency = None
    if "currency" in active_container and active_container.get("currency") is not None:
        currency = _need_int_field(active_container, "currency", f"ebf-shop.{active_label}")
        if currency < 0:
            raise SourceFormatError(
                f"ebf-shop.{active_label}.currency 不能为负，实际为 {currency!r}")
    shop_by_index: dict[int, dict[str, Any]] = {}
    for container_key, container in official.items():
        if container.get("shop") is None:
            continue
        shop = _need_list(container.get("shop"), f"ebf-shop.{container_key}.shop")
        for idx, row in enumerate(shop):
            row_label = f"ebf-shop.{container_key}.shop[{idx}]"
            _need_dict(row, row_label)
            row_index = row.get("index")
            if isinstance(row_index, int) and not isinstance(row_index, bool):
                shop_by_index.setdefault(row_index, row)
    rows = []
    for idx, item in enumerate(available):
        label = f"ebf-shop.available[{idx}]"
        _need_dict(item, label)
        name = item.get("name")
        if name is not None and not isinstance(name, str):
            raise SourceFormatError(f"{label}.name 必须是字符串，实际为 {name!r}")
        if _opt_bool_field(item, "forbidden", label) is True or item.get("forbiddenReason"):
            continue
        if _opt_bool_field(item, "unlocked", label) is False:
            continue
        row_index = item.get("index")
        ref = (shop_by_index.get(row_index)
               if isinstance(row_index, int) and not isinstance(row_index, bool) else None)
        ref_label = f"{label}.shopRow"
        if ref is not None:
            if _opt_bool_field(ref, "forbidden", ref_label) is True or ref.get("forbiddenReason"):
                continue
            if _opt_bool_field(ref, "unlocked", ref_label) is False:
                continue
        remaining_values = []
        cost_values = []
        for src, src_label in ((item, label), (ref, ref_label)):
            if src is None:
                continue
            if "remaining" in src and src.get("remaining") is not None:
                rem = _need_int_field(src, "remaining", src_label)
                if rem < 0:
                    raise SourceFormatError(f"{src_label}.remaining 不能为负，实际为 {rem!r}")
                remaining_values.append(rem)
            if "cost" in src and src.get("cost") is not None:
                cost = _need_int_field(src, "cost", src_label)
                if cost < 0:
                    raise SourceFormatError(f"{src_label}.cost 不能为负，实际为 {cost!r}")
                cost_values.append(cost)
            if "costCurrency" in src and src.get("costCurrency") is not None:
                cur = src.get("costCurrency")
                if not isinstance(cur, str):
                    raise SourceFormatError(
                        f"{src_label}.costCurrency 必须是字符串，实际为 {cur!r}")
                if cur != EBF_SHOP_CURRENCY:
                    cost_values = None
                    break
        if cost_values is None:
            continue
        if remaining_values and min(remaining_values) <= 0:
            continue
        if "maxAffordableQty" in item and item.get("maxAffordableQty") is not None:
            max_qty = _need_int_field(item, "maxAffordableQty", label)
            if max_qty <= 0:
                continue
        cost = cost_values[0] if cost_values else 0
        if currency is not None and cost > 0 and currency < cost:
            continue
        policy = load_exchange_policy()
        options = None
        if item.get("options") is not None:
            options = _need_list(item.get("options"), f"{label}.options")
            for opt_idx, opt in enumerate(options):
                _need_dict(opt, f"{label}.options[{opt_idx}]")
            if item.get("kind") == "Choice":
                ref_options = {}
                if ref is not None and isinstance(ref.get("options"), list):
                    ref_options = {o.get("index"): o for o in ref["options"] if isinstance(o, dict)}
                options = [
                    o for o in options
                    if not policy.option_forbidden_reason(o)
                    and not (ref_options.get(o.get("index")) or {}).get("forbiddenReason")
                ]
                if not options:
                    continue
            item = dict(item)
            item["options"] = options
        elif item.get("kind") == "Choice":
            continue
        reason = policy.forbidden_reason(
            item.get("name") or "", kind=str(item.get("kind") or ""),
            simple_params=item.get("simpleParams") or "", grant=item.get("grant"),
            options=options if item.get("kind") == "Choice" else None,
        )
        if reason:
            continue
        rows.append(item)
    if not rows:
        return
    names = [str(x.get("name") or "") for x in rows[:3]]
    detail = f"可兑换 {len(rows)} 项"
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
        "suggestedCommand": "python3 scripts/aoqi-eternalbattlefield-shop.py --out ../.aoqi-tmp/next-step-ebf-shop.json",
        "evidence": {"availableCount": len(rows), "names": names},
    })


def _ledger_problem(ledger: Any) -> str | None:
    if not isinstance(ledger, dict):
        return f"尝试记录不是对象（{type(ledger).__name__}）"
    if ledger.get("schema") != "aoqi-ebf-attempts/1":
        return f"尝试记录 schema 不匹配：{ledger.get('schema')!r}"
    attempts = ledger.get("attempts")
    if not isinstance(attempts, dict):
        return "尝试记录 attempts 必须是对象"
    for key, rec in attempts.items():
        if not isinstance(key, str) or not re.fullmatch(r"\d+:\d+:\d+", key):
            return f"尝试记录关卡键无效：{key!r}"
        if not isinstance(rec, dict):
            return f"尝试记录 {key} 不是对象"
        if rec.get("lastResult") != "failed":
            return f"尝试记录 {key} 的 lastResult 无效：{rec.get('lastResult')!r}"
    return None


def build_report(docs: dict[str, dict[str, Any] | None], ledger: dict[str, Any],
                 now: dt.datetime, max_age_minutes: float) -> dict[str, Any]:
    load_write_utils().validate_age_limit(
        max_age_minutes, allow_none=False, allow_zero=False, label="max_age_minutes")
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    else:
        now = now.astimezone(dt.timezone.utc)
    ledger_problem = _ledger_problem(ledger)
    ledger_warning = ""
    if isinstance(ledger, dict) and ledger.get("warning"):
        ledger_warning = str(ledger["warning"])
    elif ledger_problem:
        ledger_warning = f"尝试记录格式无效：{ledger_problem}"
    ledger_attempts = (ledger.get("attempts")
                       if isinstance(ledger, dict) and isinstance(ledger.get("attempts"), dict)
                       and ledger_problem is None else {})
    freshness: list[dict[str, Any]] = []
    next_steps: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    warnings: list[str] = []
    stale_sources: list[str] = []
    error_sources: list[str] = []
    missing_sources: list[str] = []
    if ledger_warning:
        warnings.append(ledger_warning)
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
        local_steps: list[dict[str, Any]] = []
        local_blocked: list[dict[str, Any]] = []
        try:
            if kind == "activity":
                _collect_activity(doc, local_steps, local_blocked)
            elif kind == "daily":
                _collect_daily(doc, local_steps, local_blocked)
            elif kind == "vipgift":
                _collect_vipgift(doc, local_steps, local_blocked)
            elif kind == "urc":
                _collect_urc(doc, local_steps, local_blocked)
            elif kind == "ltxl":
                _collect_ltxl(doc, local_steps, local_blocked)
            elif kind == "lingchuwen":
                _collect_lingchuwen(doc, local_steps, local_blocked)
            elif kind == "ebf-info":
                _collect_ebf_info(doc, ledger_attempts, ledger_warning,
                                  local_steps, local_blocked)
            elif kind == "ebf-shop":
                _collect_ebf_shop(doc, local_steps, local_blocked)
        except SourceFormatError as exc:
            message = f"来源 {kind} 内层结构无效：{exc}"
            status["usable"] = False
            status["error"] = message
            error_sources.append(kind)
            warnings.append(message)
            continue
        next_steps.extend(local_steps)
        blocked.extend(local_blocked)
    next_steps.sort(key=lambda x: (x["priority"], x["id"]))
    return {
        "schema": "aoqi-next-step/1",
        "generatedAt": now.isoformat(),
        "maxAgeMinutes": max_age_minutes,
        "freshness": freshness,
        "staleSources": stale_sources,
        "errorSources": error_sources,
        "missingSources": missing_sources,
        "warnings": warnings,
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
        return {"schema": "aoqi-ebf-attempts/1", "attempts": {},
                "warning": f"无法读取尝试记录：{path}"}
    problem = _ledger_problem(data)
    if problem:
        return {"schema": "aoqi-ebf-attempts/1", "attempts": {},
                "warning": f"尝试记录格式无效：{path}（{problem}）"}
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
    ap.add_argument("--urc", default="", help="aoqi-urc.py --op info 只读输出 JSON")
    ap.add_argument("--ltxl", default="", help="aoqi-longtingxunli.py --op info 只读输出 JSON")
    ap.add_argument("--lingchuwen", default="", help="aoqi-lingchuwen.py --op info 只读输出 JSON")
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
    try:
        wu.validate_age_limit(args.max_age_minutes, allow_none=False, allow_zero=False,
                              label="--max-age-minutes")
    except ValueError:
        print("错误：--max-age-minutes 必须为有限正数", file=sys.stderr)
        return 2
    now = parse_time(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print("错误：--now 不是合法 ISO8601 时间", file=sys.stderr)
        return 2
    docs = {
        "activity": load_doc(args.activity),
        "daily": load_doc(args.daily),
        "vipgift": load_doc(args.vipgift),
        "urc": load_doc(args.urc),
        "ltxl": load_doc(args.ltxl),
        "lingchuwen": load_doc(args.lingchuwen),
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
    for warning in report.get("warnings") or []:
        print(f"警告：{warning}", file=sys.stderr)
    for item in report["blocked"]:
        print(f"已阻断：{item['title']}；{item['reason']}（建议：{item['nextAction']}）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
