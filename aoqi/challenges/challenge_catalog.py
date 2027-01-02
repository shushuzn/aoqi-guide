"""挑战候选图鉴辅助：获取途径/年代常量、前置链状态与条目解析。"""
from __future__ import annotations

import re
from typing import Any

ERA_SCORE = {"灵初": 100.0, "神运": 65.0}
MODERN_ERAS = ("灵初", "神运")
EVOLUTION_TYPES = ("evolution_challenge", "event_evolution")
OFFLINE_MARKERS = ("已下线", "已绝版")
ERA_RE = re.compile(r"^\[([^\]]+)\]")
MAX_CHAIN_DEPTH = 16
OBTAIN_STATUS_LABELS = {
    "old_era": "旧时代",
    "offline": "已下线",
    "paid": "付费/商城",
    "unknown": "获取方式待核对",
    "missing": "图鉴未找到",
}
OBTAIN_STATUS_SUMMARY_LABELS = {"available": "已可用", **OBTAIN_STATUS_LABELS}
OBTAIN_STATUS_ORDER = ("available", "old_era", "offline", "paid", "unknown", "missing")
PREREQ_FILTER_LABELS = {
    "all": "全部前置",
    "met": "前置已满足",
    "actionable": "前置可补",
    "blocked": "前置已断",
    "check": "前置待核对",
}
PREREQ_FILTERS = tuple(PREREQ_FILTER_LABELS)
PREREQ_CATEGORIES = ("met", "actionable", "blocked", "check", "none")
ACQUISITION_TYPES = ("direct_challenge", "evolution_challenge", "event_evolution", "direct_claim")
CHALLENGE_TYPES = ("direct_challenge", "evolution_challenge")
ACQUISITION_LABELS = {
    "direct_challenge": "直接挑战",
    "evolution_challenge": "挑战进化",
    "event_evolution": "活动进化",
    "direct_claim": "直接领取/参与领取",
}
DIRECT_CLAIM_MARKERS = (
    "点亮文字", "全民", "活跃", "签到", "拼图", "领取", "赠送",
    "福利中心领取", "免费得", "全民得",
)
NON_CLAIM_MARKERS = (
    "皮肤", "VIP", "充值", "抽奖", "兑钻", "花钻", "购买", "商城",
    "通行证", "兑换商店", "特惠", "圣冕秘阁",
)


def parse_era(name: str, details: dict[str, Any] | None = None) -> str:
    m = ERA_RE.match(str(name or ""))
    if m:
        return m.group(1)
    if details and details.get("era"):
        return str(details["era"])
    return "未知"


def classify_acquisition(birth: str) -> str:
    """按图鉴 birth 文字分类获取方式；无法归入四类的返回 other（不进入候选）。"""
    text = str(birth or "").strip()
    has_challenge = "挑战" in text
    if "进化" in text:
        return "evolution_challenge" if has_challenge else "event_evolution"
    if has_challenge:
        return "direct_challenge"
    if any(marker in text for marker in NON_CLAIM_MARKERS):
        return "other"
    if any(marker in text for marker in DIRECT_CLAIM_MARKERS):
        return "direct_claim"
    return "other"


def classify_obtain(obtains: list[str]) -> tuple[str | None, str]:
    """返回 (获取方式, 主获取文字)；优先取未标注下线的条目。"""
    for raw in obtains or []:
        text = str(raw or "").strip()
        if not text or any(marker in text for marker in OFFLINE_MARKERS):
            continue
        acquisition_type = classify_acquisition(text)
        if acquisition_type in ACQUISITION_TYPES:
            return acquisition_type, text
    return None, ""


def chain_node_status(obtains: list[str], acquisition_type: str | None, era: str) -> str:
    """链节点获取状态：available（已归类可获取）/ old_era / offline / paid / unknown。"""
    if acquisition_type:
        if era and era not in MODERN_ERAS:
            return "old_era"
        return "available"
    joined = " ".join(str(x) for x in (obtains or []))
    if any(marker in joined for marker in OFFLINE_MARKERS):
        return "offline"
    if any(marker in joined for marker in NON_CLAIM_MARKERS):
        return "paid"
    if era and era not in MODERN_ERAS:
        return "old_era"
    return "unknown"


def chain_step_label(step: dict[str, Any] | None) -> str:
    """把链节点获取方式与状态拼成中文标签（如「旧时代·挑战进化」）。"""
    if not isinstance(step, dict):
        return ""
    parts: list[str] = []
    status = str(step.get("obtainStatus") or "")
    if status in OBTAIN_STATUS_LABELS:
        parts.append(OBTAIN_STATUS_LABELS[status])
    acq = str(step.get("acquisitionType") or "")
    if acq in ACQUISITION_LABELS:
        parts.append(ACQUISITION_LABELS[acq])
    return "·".join(parts)


def chain_node_status_key(node: dict[str, Any] | None) -> str:
    """把节点归入汇总状态键：available/old_era/offline/paid/unknown/missing。"""
    if not isinstance(node, dict):
        return "unknown"
    status = str(node.get("obtainStatus") or "")
    if status in OBTAIN_STATUS_SUMMARY_LABELS:
        return status
    if str(node.get("acquisitionType") or "") in ACQUISITION_TYPES:
        return "available"
    return "unknown"


def prereq_category(candidate: dict[str, Any] | None) -> str:
    if not isinstance(candidate, dict):
        return "none"
    if candidate.get("acquisitionType") not in EVOLUTION_TYPES:
        return "none"
    if not candidate.get("prereqKnown"):
        return "check"
    if candidate.get("prereqMet"):
        return "met"
    status = chain_node_status_key(candidate.get("firstMissing"))
    if status == "available":
        return "actionable"
    if status in ("old_era", "offline", "missing"):
        return "blocked"
    return "check"


def summarize_prereq(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "known": 0,
        "met": 0,
        "missing": 0,
        "unknown": 0,
        "chainTruncated": 0,
        "missingByStatus": {key: 0 for key in OBTAIN_STATUS_ORDER},
        "categories": {key: 0 for key in PREREQ_CATEGORIES},
    }
    for c in candidates or []:
        summary["categories"][prereq_category(c)] += 1
        if c.get("chainTruncated"):
            summary["chainTruncated"] += 1
        if c.get("acquisitionType") not in EVOLUTION_TYPES:
            continue
        if not c.get("prereqKnown"):
            summary["unknown"] += 1
            continue
        summary["known"] += 1
        if c.get("prereqMet"):
            summary["met"] += 1
            continue
        summary["missing"] += 1
        status = chain_node_status_key(c.get("firstMissing"))
        summary["missingByStatus"][status] += 1
    return summary


def core_name(name: str) -> str:
    text = ERA_RE.sub("", str(name or "").strip(), count=1).strip()
    if "·" in text:
        text = text.rsplit("·", 1)[-1]
    return text.strip()


def parse_entry(send: str) -> dict[str, Any]:
    """从图鉴 sendPlace 拆出入口类型与活动名。"""
    raw = str(send or "").strip()
    if raw.startswith("btnNewAct_"):
        parts = raw.split("_")
        return {
            "entryType": "activity",
            "entryActivity": parts[1] if len(parts) > 1 else "",
            "entryAction": "_".join(parts[2:]) if len(parts) > 2 else "",
            "send": raw,
        }
    if raw.startswith("arrow_"):
        parts = raw.split("_")
        return {
            "entryType": "arrow",
            "entryActivity": parts[1] if len(parts) > 1 else "",
            "entryAction": "",
            "send": raw,
        }
    if raw.startswith("btnService_"):
        parts = raw.split("_")
        return {
            "entryType": "service",
            "entryActivity": parts[1] if len(parts) > 1 else "",
            "entryAction": "_".join(parts[2:]) if len(parts) > 2 else "",
            "send": raw,
        }
    return {"entryType": "other" if raw else "none", "entryActivity": "", "entryAction": "", "send": raw}
