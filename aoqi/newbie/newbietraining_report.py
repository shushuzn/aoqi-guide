# -*- coding: utf-8 -*-
"""逐梦之途状态整理、奖励计划与汇总输出（从 newbietraining.py 拆出）。"""
from __future__ import annotations

import json
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS

from .newbietraining_config import ConfigError
from .newbietraining_protocol import (
    classify_response,
    response_error,
    response_ok,
    verify_op_effect_by_state,
)


def parse_progress(value: Any) -> tuple[int, int]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return 0, 0
    a, b = text.split(":", 1)
    try:
        return int(a), int(b)
    except ValueError:
        return 0, 0


def build_claim_plan(raw_state: Any, tasks: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """按当前 1034_2_0 回包列出已完成且未领取的固定任务奖励。"""
    if not isinstance(raw_state, dict) or not response_ok(raw_state):
        return []
    claimed = {int(x) for x in (raw_state.get("tr") or []) if str(x).isdigit()}
    plan: list[dict[str, Any]] = []
    for raw in sorted(tasks.values(), key=lambda x: int(x["taskId"])):
        tid = int(raw["taskId"])
        reward = str(raw.get("reward") or "").strip()
        if not reward:
            continue
        cur, target = parse_progress(raw_state.get(f"tk{tid}", ""))
        if target <= 0 or cur < target or tid in claimed:
            continue
        plan.append({
            "taskId": tid,
            "desc": raw.get("desc") or "",
            "progress": cur,
            "target": target,
            "progressText": f"{cur}/{target}",
            "reward": reward,
            "rewardText": raw.get("rewardText") or reward,
        })
    return plan


def parse_state(raw: Any, tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """把 1034_2_0 回包整理成可读状态，同时保留关键原始字段。"""
    if not isinstance(raw, dict):
        return {"ok": False, "error": "empty response", "raw": raw}
    ok = response_ok(raw)
    out: dict[str, Any] = {
        "ok": ok,
        "error": None if ok else response_error(raw),
        "r": raw.get("r"),
        "currentMap": raw.get("curm"),
        "currentNode": raw.get("curn"),
        "nodeLevelProgress": raw.get("ps"),
        "nodePassStates": {},
        "mapNodes": {},
        "newbieFlag": raw.get("nh"),
        "lingchuBattlePower": raw.get("lczdl"),
        "taskRewardClaimed": raw.get("tr") or [],
        "tasks": {},
        "introStates": raw.get("in") or [],
        "currentNodePetOpen": raw.get("curpo") or [],
        "currentNodePetGain": raw.get("curpg") or [],
        "oldPlayerBonus": {},
    }
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("m") and k[1:].isdigit()):
        val = raw.get(key)
        out["mapNodes"][key] = val if isinstance(val, list) else []
        out["nodePassStates"][key] = {
            "total": len(val) if isinstance(val, list) else 0,
            "passed": sum(1 for x in val if x is True),
        }
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("tk") and k[2:].isdigit()):
        out["tasks"][key] = raw.get(key)
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("ohp") and k[3:].isdigit()):
        out["oldPlayerBonus"][key] = raw.get(key)
    if tasks is not None:
        plan = build_claim_plan(raw, tasks)
        out["claimableCount"] = len(plan)
        out["claimableTasks"] = plan
        out["claimableRewardSummary"] = {}
        for item in plan:
            key = item["rewardText"]
            out["claimableRewardSummary"][key] = out["claimableRewardSummary"].get(key, 0) + 1
        out["claimedTaskIds"] = sorted({int(x) for x in (raw.get("tr") or []) if str(x).isdigit()})
    return out


def load_lineup_candidates(path: str) -> list[str]:
    """读取 aoqi-newbietraining-lineup.py 生成的候选计划，返回去重后的 ps 列表。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"读取阵容候选文件失败：{e}") from e
    items = data.get("candidates") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise ConfigError("阵容候选文件缺少非空 candidates 列表")
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        ps = item.get("ps") if isinstance(item, dict) else item
        text = str(ps or "").strip()
        parts = text.split("#") if text else []
        if len(parts) != 9 or not all(p.isdigit() for p in parts):
            raise ConfigError(f"阵容候选 ps 格式错误：{ps!r}")
        if not any(int(p) > 0 for p in parts):
            raise ConfigError(f"阵容候选 ps 为空阵：{ps!r}")
        if text not in seen:
            seen.add(text)
            out.append(text)
    if not out:
        raise ConfigError("阵容候选文件没有有效 ps")
    return out


def annotate_generic_write_result(val: dict[str, Any], op: str, action: dict[str, Any]) -> dict[str, Any]:
    """给普通写回包补齐写统计，并用写后状态确认不确定写。"""
    if not isinstance(val, dict):
        return val
    wstatus = classify_response(val.get("response"))
    val["writeAttempted"] = 1
    val["writeOk"] = 1 if wstatus["ok"] else 0
    val["ambiguousWrite"] = 1 if (wstatus["ambiguous"] and not wstatus["ok"]) else 0
    val["ambiguousConfirmedWrite"] = 0
    val["ambiguousPendingWrite"] = 1 if (wstatus["ambiguous"] and not wstatus["ok"]) else 0
    val["verifiedByReadback"] = False
    val["warnings"] = list(val.get("warnings") or [])
    if wstatus["ambiguous"] and not wstatus["ok"]:
        before_raw = val.get("before")
        after_raw = val.get("after")
        before_ok = (val.get("beforeOk") if "beforeOk" in val
                     else bool(isinstance(before_raw, dict) and response_ok(before_raw)))
        after_ok = (val.get("afterOk") if "afterOk" in val
                    else bool(isinstance(after_raw, dict) and response_ok(after_raw)))
        payload = val.get("payload") if isinstance(val.get("payload"), dict) else (action or {}).get("payload")
        if before_ok and after_ok and verify_op_effect_by_state(op, payload, before_raw, after_raw):
            val["ambiguousConfirmedWrite"] = 1
            val["ambiguousPendingWrite"] = 0
            val["verifiedByReadback"] = True
            val["errors"] = [
                e for e in (val.get("errors") or [])
                if not str(e).startswith("写命令失败：")
            ]
            msg = f"写响应不确定（{response_error(val.get('response'))}），但写后回读已确认成功"
            if msg not in val["warnings"]:
                val["warnings"].append(msg)
            val["ok"] = bool(before_ok and after_ok and not val["errors"])
    return val


def summarize(val: dict[str, Any], tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    counts = WRITE_UTILS.summarize_write_counts(
        val.get("writeAttempted"), val.get("writeOk"),
        val.get("ambiguousWrite"), val.get("ambiguousConfirmedWrite"),
    )
    before = parse_state(val.get("before"), tasks) if val.get("before") is not None else None
    after = parse_state(val.get("after"), tasks) if val.get("after") is not None else None
    response = val.get("response") if isinstance(val.get("response"), dict) else None
    battle = None
    battle_win = val.get("battleWin")
    if isinstance(response, dict) and isinstance(response.get("br"), dict):
        br = response["br"]
        if battle_win is None:
            battle_win = br.get("win")
        battle = {
            "win": br.get("win"),
            "battleId": br.get("bi"),
            "roundCount": br.get("rc"),
            "keys": sorted(br.keys()),
        }
    return {
        "ok": val.get("ok"),
        "applied": val.get("applied"),
        "command": val.get("command"),
        "payload": val.get("payload"),
        "before": {
            "ok": before and before.get("ok"),
            "currentMap": before and before.get("currentMap"),
            "currentNode": before and before.get("currentNode"),
            "nodePassStates": before and before.get("nodePassStates"),
            "tasks": before and before.get("tasks"),
            "taskRewardClaimed": before and before.get("taskRewardClaimed"),
            "newbieFlag": before and before.get("newbieFlag"),
            "lingchuBattlePower": before and before.get("lingchuBattlePower"),
            "claimableCount": before and before.get("claimableCount"),
            "claimableRewardSummary": before and before.get("claimableRewardSummary"),
            "claimableTasks": before and before.get("claimableTasks"),
            "claimedTaskIds": before and before.get("claimedTaskIds"),
        } if before else None,
        "after": {
            "ok": after and after.get("ok"),
            "currentMap": after and after.get("currentMap"),
            "currentNode": after and after.get("currentNode"),
            "nodePassStates": after and after.get("nodePassStates"),
            "tasks": after and after.get("tasks"),
            "taskRewardClaimed": after and after.get("taskRewardClaimed"),
            "claimableCount": after and after.get("claimableCount"),
            "claimableRewardSummary": after and after.get("claimableRewardSummary"),
            "claimableTasks": after and after.get("claimableTasks"),
            "claimedTaskIds": after and after.get("claimedTaskIds"),
        } if after else None,
        "response": {
            "r": response.get("r"),
            "error": response_error(response) if response is not None and not response_ok(response) else None,
            "battle": battle,
        } if response is not None else None,
        "claimPlan": val.get("claimPlan"),
        "claims": [
            {
                "taskId": c.get("taskId"),
                "ok": c.get("ok"),
                "r": (c.get("response") or {}).get("r") if isinstance(c.get("response"), dict) else None,
            }
            for c in (val.get("claims") or []) if isinstance(c, dict)
        ],
        "battleWin": battle_win,
        "battleLost": bool(val.get("battleLost")),
        "stopReason": val.get("stopReason"),
        "stopContext": val.get("stopContext"),
        "battleLogPath": val.get("battleLogPath"),
        "fallback": val.get("fallback"),
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(val.get("verifiedByReadback")),
        "warnings": val.get("warnings") or [],
        "errors": val.get("errors") or [],
    }


def summarize_auto(val: dict[str, Any], tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    counts = WRITE_UTILS.summarize_write_counts(
        val.get("writeAttempted"), val.get("writeOk"),
        val.get("ambiguousWrite"), val.get("ambiguousConfirmedWrite"),
    )
    before = parse_state(val.get("before"), tasks)
    after = parse_state(val.get("after"), tasks)
    steps = list(val.get("steps") or [])
    return {
        "ok": val.get("ok"),
        "applied": val.get("applied"),
        "op": "auto-challenge",
        "appliedUserSaid": val.get("userSaid"),
        "maps": val.get("maps"),
        "stopReason": val.get("stopReason"),
        "errors": val.get("errors") or [],
        "planCount": len(val.get("plan") or []),
        "plan": (val.get("plan") or [])[:30],
        "stepCounts": val.get("stepCounts") or {},
        "failedStepCount": val.get("failedStepCount"),
        "battleCount": val.get("battleCount"),
        "battleWinCount": val.get("battleWinCount"),
        "battleLossCount": val.get("battleLossCount"),
        "lineupCandidatesCount": val.get("lineupCandidatesCount"),
        "maxLineupTries": val.get("maxLineupTries"),
        "sameLineupTries": val.get("sameLineupTries"),
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(val.get("verifiedByReadback")),
        "warnings": val.get("warnings") or [],
        "changed": val.get("changed"),
        "lczdlBefore": val.get("lczdlBefore"),
        "lczdlAfter": val.get("lczdlAfter"),
        "before": {
            "currentMap": before.get("currentMap"),
            "currentNode": before.get("currentNode"),
            "nodePassStates": before.get("nodePassStates"),
            "lingchuBattlePower": before.get("lingchuBattlePower"),
        },
        "after": {
            "currentMap": after.get("currentMap"),
            "currentNode": after.get("currentNode"),
            "nodePassStates": after.get("nodePassStates"),
            "lingchuBattlePower": after.get("lingchuBattlePower"),
        },
        "lastSteps": steps[-20:],
        "progressCount": len(val.get("progress") or []),
        "lastProgress": (val.get("progress") or [])[-10:],
        "out": val.get("out"),
        "elapsedSec": val.get("elapsedSec"),
    }
