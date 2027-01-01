#!/usr/bin/env python3
# -*- coding: utf-8 -*-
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
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_honor_medal", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-honor-medal.json")
DEFAULT_CONFIG = os.path.join(HERE, "data", "honor-medal.json")

INFO_CMD = "131_1"
CLAIM_ACHIEVEMENT_CMD = "131_2"
CLAIM_LEVEL_CMD = "131_3"
REWARD_KINDS = ("物品", "服装", "皮肤", "精灵", "进化")
PET_REWARD_KINDS = {"皮肤", "精灵", "进化"}
ERROR_MESSAGES = {
    -1: "参数错误或目标不存在",
    -2: "条件未达成",
    -3: "奖励已领取或无可领取奖励",
    -4: "奖励状态异常",
}


class ConfigError(RuntimeError):
    """静态配置错误。"""


class StateError(RuntimeError):
    """服务端状态无法解析或缺少必要字段。"""


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_reward_part(part: str) -> dict[str, Any]:
    text = str(part or "").strip()
    head = text.split("$", 1)[0]
    kind = None
    body = ""
    for prefix in REWARD_KINDS:
        if head.startswith(prefix + ","):
            kind = prefix
            body = head[len(prefix) + 1:]
            break
    if kind is None:
        return {
            "raw": text, "kind": "unknown", "itemType": None, "itemId": None,
            "num": None, "petReward": False, "petRewardId": None,
            "summary": text or "未知奖励",
        }
    chunks = [x for x in body.split("#") if x]
    first = chunks[0] if chunks else ""
    cols = [x for x in first.split(":") if x != ""]
    item_type = None
    item_id = None
    num = 1
    if len(cols) >= 3:
        item_type = as_int(cols[0])
        item_id = as_int(cols[1])
        num = as_int(cols[2])
    elif len(cols) == 2:
        item_type = as_int(cols[0])
        item_id = as_int(cols[1])
    elif len(cols) == 1:
        item_id = as_int(cols[0])
    pet_reward = kind in PET_REWARD_KINDS
    compensation = text.split("$", 1)[1] if "$" in text else ""
    if kind == "物品":
        label = f"物品 {item_type}:{item_id}×{num}" if item_id is not None else text
    elif kind == "服装":
        label = f"服装 {item_type}:{item_id}×{num}" if item_id is not None else text
    else:
        label = f"{kind} {item_id}×{num}" if item_id is not None else text
    if len(chunks) > 1:
        label += f"（×{len(chunks)}组）"
    return {
        "raw": text, "kind": kind, "itemType": item_type, "itemId": item_id,
        "num": num, "petReward": pet_reward,
        "petRewardId": item_id if pet_reward else None,
        "compensation": compensation, "summary": label,
    }


def parse_rewards(raw: Any) -> list[dict[str, Any]]:
    text = str(raw or "").strip()
    if not text:
        return []
    return [parse_reward_part(part) for part in text.split("|") if part.strip()]


def load_config(path: str = DEFAULT_CONFIG) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"无法读取荣誉勋章节配置：{path}：{e}") from e
    if not isinstance(raw, dict):
        raise ConfigError("荣誉勋章节配置根节点必须是对象")
    achievements_raw = raw.get("achievement")
    level_config_raw = raw.get("levelConfig")
    v_to_level_raw = raw.get("v_to_level")
    if not isinstance(achievements_raw, list) or not isinstance(level_config_raw, list) or not isinstance(v_to_level_raw, list):
        raise ConfigError("荣誉勋章节配置缺少 achievement / levelConfig / v_to_level")
    achievements: dict[int, dict[str, Any]] = {}
    for item in achievements_raw:
        if not isinstance(item, dict):
            continue
        aid = as_int(item.get("id"))
        if aid is None:
            continue
        achievements[aid] = {
            "id": aid, "name": str(item.get("name") or f"成就 {aid}"),
            "tab": str(item.get("tab") or ""), "desc": str(item.get("desc") or ""),
            "isOnline": bool(item.get("isOnline")), "isNew": bool(item.get("isNew")),
        }
    levels_by_achievement: dict[int, list[dict[str, Any]]] = {}
    for item in level_config_raw:
        if not isinstance(item, dict):
            continue
        level_id = as_int(item.get("id"))
        target = as_int(item.get("targetValue"))
        honor = as_int(item.get("honorValue"))
        if level_id is None or target is None or honor is None:
            continue
        aid = level_id // 100
        levels_by_achievement.setdefault(aid, []).append({
            "id": level_id, "targetValue": target, "honorValue": honor,
            "rewardParams": str(item.get("rewardParams") or ""),
            "rewards": parse_rewards(item.get("rewardParams")),
        })
    for aid in levels_by_achievement:
        levels_by_achievement[aid].sort(key=lambda x: x["id"])
    level_rewards = []
    for item in v_to_level_raw:
        if not isinstance(item, dict):
            continue
        level = as_int(item.get("level"))
        need = as_int(item.get("valueNeed"))
        if level is None or need is None:
            continue
        rewards = parse_rewards(item.get("rewardParams"))
        level_rewards.append({
            "level": level, "valueNeed": need,
            "rewardParams": str(item.get("rewardParams") or ""),
            "rewards": rewards, "hasReward": bool(rewards),
        })
    level_rewards.sort(key=lambda x: x["level"])
    return {
        "raw": raw,
        "achievements": achievements,
        "levelsByAchievement": levels_by_achievement,
        "levelRewards": level_rewards,
    }


def require_info_ok(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise StateError("131_1 回包不是对象")
    if raw.get("__timeout"):
        raise StateError("131_1 读取超时")
    if raw.get("__error"):
        raise StateError(f"131_1 读取失败：{raw.get('__error')}")
    if "r" in raw and raw.get("r") is not None and as_int(raw.get("r")) != 1:
        raise StateError(f"131_1 服务端返回 r={raw.get('r')}")
    for key in ("s1", "s2", "s3", "s4"):
        if as_int(raw.get(key)) is None:
            raise StateError(f"131_1 回包缺少荣誉值字段 {key}")
    if not isinstance(raw.get("tsgrec"), list):
        raise StateError("131_1 回包缺少已领取等级奖励列表 tsgrec")
    return raw


def build_overview(config: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    raw = require_info_ok(raw)
    totals = {f"s{i}": as_int(raw.get(f"s{i}")) or 0 for i in range(1, 5)}
    total = sum(totals.values())
    current_level = 0
    next_level = None
    for row in config["levelRewards"]:
        if total >= row["valueNeed"]:
            current_level = row["level"]
        elif next_level is None:
            next_level = {"level": row["level"], "valueNeed": row["valueNeed"]}
    claimed_levels = [as_int(x) for x in raw.get("tsgrec", []) if as_int(x) is not None]
    claimed_set = set(claimed_levels)
    pet_got = {as_int(x) for x in (raw.get("pg") or []) if as_int(x) is not None}
    pet_open = {as_int(x) for x in (raw.get("po") or []) if as_int(x) is not None}
    level_rewards = []
    for row in config["levelRewards"]:
        if not row["hasReward"]:
            continue
        reached = total >= row["valueNeed"]
        claimed = row["level"] in claimed_set
        pet_ids = [r["petRewardId"] for r in row["rewards"] if r["petReward"] and r["petRewardId"] is not None]
        level_rewards.append({
            "level": row["level"], "valueNeed": row["valueNeed"],
            "rewards": row["rewards"], "reached": reached, "claimed": claimed,
            "claimable": reached and not claimed,
            "petRewardIds": pet_ids,
            "petRewardGot": any(pid in pet_got for pid in pet_ids),
            "petRewardOpen": any(pid in pet_open for pid in pet_ids),
        })
    claimable_levels = [x for x in level_rewards if x["claimable"]]
    achievements = []
    claimable_achievements = []
    missing_achievements = []
    for aid, ach in sorted(config["achievements"].items()):
        if not ach["isOnline"]:
            continue
        state = raw.get(f"t{aid}")
        if not isinstance(state, dict):
            missing_achievements.append({"id": aid, "name": ach["name"]})
            continue
        progress = as_int(state.get("p"))
        claimed_lv = as_int(state.get("lv"))
        if progress is None or claimed_lv is None:
            missing_achievements.append({"id": aid, "name": ach["name"], "reason": "缺少 p/lv"})
            continue
        details = config["levelsByAchievement"].get(aid, [])
        detail_states = []
        claimable_detail = []
        for detail in details:
            claimed = claimed_lv >= detail["id"]
            reached = progress >= detail["targetValue"]
            state_row = {
                "id": detail["id"], "targetValue": detail["targetValue"],
                "honorValue": detail["honorValue"], "rewards": detail["rewards"],
                "claimed": claimed, "reached": reached,
                "claimable": reached and not claimed,
            }
            detail_states.append(state_row)
            if state_row["claimable"]:
                claimable_detail.append(state_row)
        next_unclaimed = next((x for x in detail_states if not x["claimed"]), None)
        row = {
            "id": aid, "name": ach["name"], "tab": ach["tab"], "desc": ach["desc"],
            "progress": progress, "claimedLevelId": claimed_lv,
            "cpn": as_int(state.get("cpn")),
            "maxLevel": not next_unclaimed,
            "nextTarget": (next_unclaimed["targetValue"] if next_unclaimed else None),
            "nextLevelId": (next_unclaimed["id"] if next_unclaimed else None),
            "nextRewards": (next_unclaimed["rewards"] if next_unclaimed else []),
            "claimableLevels": claimable_detail,
            "claimable": bool(claimable_detail),
            "levels": detail_states,
        }
        achievements.append(row)
        if row["claimable"]:
            claimable_achievements.append({
                "id": aid, "name": ach["name"], "tab": ach["tab"],
                "progress": progress, "claimedLevelId": claimed_lv,
                "claimableLevels": claimable_detail,
                "nextClaimLevel": claimable_detail[0],
            })
    return {
        "totals": totals,
        "totalHonorValue": total,
        "currentLevel": current_level,
        "nextLevel": next_level,
        "claimedLevelRewards": sorted(claimed_levels),
        "levelRewards": level_rewards,
        "claimableLevelRewards": claimable_levels,
        "achievements": achievements,
        "claimableAchievements": claimable_achievements,
        "missingAchievements": missing_achievements,
        "claimableAchievementCount": len(claimable_achievements),
        "claimableLevelRewardCount": len(claimable_levels),
    }


def plan_claim_achievement(config: dict[str, Any], overview: dict[str, Any], achievement_id: int) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "claim-achievement", "canApply": False, "errors": [], "warnings": [],
        "achievementId": achievement_id, "payload": None,
    }
    ach_cfg = config["achievements"].get(achievement_id)
    if not ach_cfg:
        plan["errors"].append(f"未知成就 id：{achievement_id}")
        return plan
    if not ach_cfg["isOnline"]:
        plan["errors"].append(f"成就 {achievement_id}（{ach_cfg['name']}）不在线，不能领取")
        return plan
    row = next((x for x in overview["achievements"] if x["id"] == achievement_id), None)
    if row is None:
        plan["errors"].append(f"131_1 缺少成就 {achievement_id} 的状态，无法确认可领取")
        return plan
    if not row["claimableLevels"]:
        if row["maxLevel"]:
            plan["errors"].append(f"成就 {achievement_id}（{ach_cfg['name']}）所有等级奖励已领取")
        else:
            plan["errors"].append(
                f"成就 {achievement_id}（{ach_cfg['name']}）当前进度 {row['progress']}，"
                f"下一目标 {row['nextTarget']}，未达成可领取等级"
            )
        return plan
    target = row["claimableLevels"][0]
    pet_ids = [r["petRewardId"] for r in target["rewards"] if r["petReward"] and r["petRewardId"] is not None]
    if len(set(pet_ids)) > 1:
        plan["errors"].append(f"成就 {achievement_id} 目标等级包含多个精灵/皮肤奖励，协议未支持")
        return plan
    payload: dict[str, Any] = {"t": achievement_id}
    if pet_ids:
        payload["pi"] = pet_ids[0]
    tab_key = str(ach_cfg["tab"]).split("-")[0]
    plan.update({
        "canApply": True,
        "name": ach_cfg["name"],
        "tab": tab_key,
        "progress": row["progress"],
        "claimedLevelIdBefore": row["claimedLevelId"],
        "targetLevel": target,
        "payload": payload,
        "honorBefore": overview["totals"].get(f"s{tab_key}"),
        "honorAfterExpected": (overview["totals"].get(f"s{tab_key}") or 0) + target["honorValue"],
        "rewards": target["rewards"],
    })
    return plan


def plan_claim_level(config: dict[str, Any], overview: dict[str, Any], level: int) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "claim-level", "canApply": False, "errors": [], "warnings": [],
        "level": level, "payload": None,
    }
    row = next((x for x in config["levelRewards"] if x["level"] == level), None)
    if row is None:
        plan["errors"].append(f"未知荣誉等级：{level}")
        return plan
    if not row["hasReward"]:
        plan["errors"].append(f"荣誉等级 {level} 没有可领取奖励")
        return plan
    if level in set(overview["claimedLevelRewards"]):
        plan["errors"].append(f"荣誉等级 {level} 奖励已领取")
        return plan
    if overview["totalHonorValue"] < row["valueNeed"]:
        plan["errors"].append(
            f"荣誉等级 {level} 需要荣誉值 {row['valueNeed']}，当前 {overview['totalHonorValue']}，未达成"
        )
        return plan
    pet_ids = [r["petRewardId"] for r in row["rewards"] if r["petReward"] and r["petRewardId"] is not None]
    if len(set(pet_ids)) > 1:
        plan["errors"].append(f"荣誉等级 {level} 包含多个精灵/皮肤奖励，协议未支持")
        return plan
    payload: dict[str, Any] = {"lv": level}
    if pet_ids:
        payload["pi"] = pet_ids[0]
    plan.update({
        "canApply": True,
        "valueNeed": row["valueNeed"],
        "rewards": row["rewards"],
        "payload": payload,
        "totalHonorValueBefore": overview["totalHonorValue"],
    })
    return plan


def build_info_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": INFO_CMD, "waitMs": max(1000, int(wait_ms))}
    return """
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, raw: null, error: null, readAt: new Date().toISOString()};
  if (!A || !A.SocketClient || !A.ExtMap) { out.error = 'AQLib unavailable'; return out; }
  const sock = A.SocketClient && A.SocketClient.instance;
  if (!sock) { out.error = 'SocketClient.instance unavailable'; return out; }
  const raw = await new Promise((resolve) => {
    let done = false;
    let t = null;
    const cleanup = () => { try { sock.removeEventListener(cfg.cmd, on); } catch (e) {} clearTimeout(t); };
    const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
    t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
    try {
      sock.addEventListener(cfg.cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cfg.cmd), cfg.cmd, null);
    } catch (e) {
      if (done) return; done = true; cleanup();
      resolve({__error: (e && e.message) || String(e)});
    }
  });
  out.raw = raw;
  if (raw && raw.__timeout) out.error = '131_1 timeout';
  else if (raw && raw.__error) out.error = '131_1 error: ' + raw.__error;
  else if (raw && raw.r !== undefined && raw.r !== null && Number(raw.r) !== 1) out.error = '131_1 r=' + raw.r;
  else out.ok = true;
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_claim_js(cmd: str, payload: dict[str, Any], wait_ms: int = 8000) -> str:
    cfg = {"cmd": cmd, "payload": payload, "waitMs": max(1000, int(wait_ms))}
    return WRITE_UTILS.inject_write_resp_classifier("""
(async () => {
  const cfg = __CONFIG__;
  __WRITE_RESP_CLASSIFIER__
  const A = window.AQLib;
  const out = {ok: false, sent: false, ambiguous: false, cmd: cfg.cmd, payload: null, resp: null, error: null, at: new Date().toISOString()};
  if (!A || !A.SocketClient || !A.ExtMap) { out.error = 'AQLib unavailable'; return out; }
  const sock = A.SocketClient && A.SocketClient.instance;
  if (!sock) { out.error = 'SocketClient.instance unavailable'; return out; }
  const payload = Object.assign({}, cfg.payload);
  try {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    payload.ci = A.ActUtil.getNewChangeSetId();
    if (payload.ci === undefined || payload.ci === null || payload.ci === '') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 返回空');
    }
  } catch (e) {
    out.error = String((e && e.message) || e);
    return out;
  }
  out.payload = payload;
  const raw = await new Promise((resolve) => {
    let done = false;
    let t = null;
    const cleanup = () => { try { sock.removeEventListener(cfg.cmd, on); } catch (e) {} clearTimeout(t); };
    const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
    t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
    try {
      sock.addEventListener(cfg.cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cfg.cmd), cfg.cmd, payload);
      out.sent = true;
    } catch (e) {
      if (done) return; done = true; cleanup();
      resolve({__error: (e && e.message) || String(e)});
    }
  });
  out.resp = raw;
  const status = classifyWriteResp(raw, true, false);
  out.ambiguous = !!status.ambiguous;
  if (status.kind === 'timeout') out.error = cfg.cmd + ' timeout';
  else if (status.kind === 'error') out.error = cfg.cmd + ' error: ' + String(raw && raw.__error);
  else if (status.kind === 'dollar') out.error = cfg.cmd + ' $=' + String(raw && raw.$);
  else if (status.kind === 'r') out.error = cfg.cmd + ' r=' + String(raw && raw.r);
  else if (!status.ok) out.error = cfg.cmd + ' ' + status.error;
  else out.ok = true;
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))))


def verify_claim_achievement(plan: dict[str, Any], before: dict[str, Any], after: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    target = plan["targetLevel"]
    aid = plan["achievementId"]
    tab = plan["tab"]
    before_row = next((x for x in before["achievements"] if x["id"] == aid), None)
    after_row = next((x for x in after["achievements"] if x["id"] == aid), None)
    verify: dict[str, Any] = {
        "achievementId": aid, "targetLevelId": target["id"],
        "claimedLevelIdBefore": before_row.get("claimedLevelId") if before_row else None,
        "claimedLevelIdAfter": after_row.get("claimedLevelId") if after_row else None,
        "honorBefore": before["totals"].get(f"s{tab}"),
        "honorAfter": after["totals"].get(f"s{tab}"),
        "rewards": target["rewards"],
    }
    if after_row is None:
        return False, {**verify, "error": "写后回读缺少该成就状态"}
    before_lv = before_row.get("claimedLevelId") if before_row else 0
    after_lv = after_row.get("claimedLevelId") or 0
    if after_lv < target["id"]:
        return False, {**verify, "error": f"写后成就已领等级 {after_lv} 未达到目标等级 {target['id']}"}
    details = {row["id"]: row for row in config_details_for_row(after_row)}
    new_details = [
        details[level_id] for level_id in sorted(details)
        if level_id > (before_lv or 0) and level_id <= after_lv
    ]
    expected_delta = sum(int(x.get("honorValue") or 0) for x in new_details)
    actual_delta = (after["totals"].get(f"s{tab}") or 0) - (before["totals"].get(f"s{tab}") or 0)
    verify["newLevelIds"] = [x["id"] for x in new_details]
    verify["honorDeltaExpected"] = expected_delta
    verify["honorDeltaActual"] = actual_delta
    if actual_delta != expected_delta:
        return False, {**verify, "error": f"荣誉值增量不符：期望 +{expected_delta}，实际 +{actual_delta}"}
    if after_row["progress"] < (before_row or {}).get("progress", 0):
        return False, {**verify, "error": "写后成就进度回退"}
    if before_row and before_row.get("claimedLevelId") is not None and after_lv <= before_lv:
        return False, {**verify, "error": "写后已领等级未前进"}
    verify["progressAfter"] = after_row["progress"]
    return True, verify


def config_details_for_row(row: dict[str, Any]) -> list[dict[str, Any]]:
    return row.get("levels") or []


def verify_claim_level(plan: dict[str, Any], before: dict[str, Any], after: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    level = plan["level"]
    verify: dict[str, Any] = {
        "level": level, "rewardParams": config_reward_raw(before, level),
        "rewards": plan["rewards"],
        "totalHonorValueBefore": before["totalHonorValue"],
        "totalHonorValueAfter": after["totalHonorValue"],
        "claimedLevelsBefore": before["claimedLevelRewards"],
        "claimedLevelsAfter": after["claimedLevelRewards"],
    }
    if level not in set(after["claimedLevelRewards"]):
        return False, {**verify, "error": f"写后 tsgrec 未包含荣誉等级 {level}"}
    if after["totalHonorValue"] != before["totalHonorValue"]:
        return False, {**verify, "error": "写后总荣誉值发生变化"}
    pet_ids = [r["petRewardId"] for r in plan["rewards"] if r["petReward"] and r["petRewardId"] is not None]
    if pet_ids:
        after_pet = next((x for x in after["levelRewards"] if x["level"] == level), None)
        verify["petRewardIds"] = pet_ids
        verify["petRewardGot"] = bool(after_pet and after_pet.get("petRewardGot"))
        verify["petRewardOpen"] = bool(after_pet and after_pet.get("petRewardOpen"))
        if after_pet and not (after_pet.get("petRewardGot") or after_pet.get("petRewardOpen")):
            verify["warning"] = "等级奖励已由 tsgrec 确认领取，但 pg/po 未标记该精灵/皮肤奖励状态"
    return True, verify


def config_reward_raw(overview: dict[str, Any], level: int) -> str:
    row = next((x for x in overview["levelRewards"] if x["level"] == level), None)
    if not row:
        return ""
    return "|".join(r.get("raw", "") for r in row.get("rewards") or [])


def _classify_response(resp: Any) -> dict[str, Any]:
    # 荣誉勋章命令要求显式 r=1，缺失 r 视为不确定响应。
    return WRITE_UTILS.classify_write_resp(resp, require_r=True, allow_r_zero=False)


def response_error_message(resp: Any) -> str | None:
    status = _classify_response(resp)
    if status["ok"]:
        return None
    kind = status.get("kind")
    if kind == "empty_response":
        return "回包不是对象"
    if kind == "timeout":
        return "请求超时"
    if kind == "error":
        return f"请求异常：{(resp or {}).get('__error')}"
    if kind == "dollar":
        return f"服务端异常 $={(resp or {}).get('$')}"
    if kind == "missing_r":
        return "回包缺少 r"
    try:
        r = int(resp.get("r"))
    except (TypeError, ValueError):
        r = None
    msg = ERROR_MESSAGES.get(r)
    return f"服务端返回 r={(resp or {}).get('r')}" + (f"（{msg}）" if msg else "")


def build_summary(result: dict[str, Any]) -> str:
    snap = result.get("snapshot") or {}
    lines = [
        f"荣誉值 {snap.get('totalHonorValue', 0)}，当前荣誉等级 {snap.get('currentLevel', 0)}；"
        f"可领荣誉等级奖励 {snap.get('claimableLevelRewardCount', 0)} 项，"
        f"可领成就 {snap.get('claimableAchievementCount', 0)} 项。"
    ]
    if snap.get("claimableLevelRewards"):
        names = []
        for row in snap["claimableLevelRewards"][:8]:
            rewards = "、".join(r.get("summary", r.get("raw", "")) for r in row.get("rewards") or [])
            names.append(f"Lv.{row['level']}（荣誉值 {row['valueNeed']}）：{rewards}")
        lines.append("可领等级奖励：" + "；".join(names))
    if snap.get("claimableAchievements"):
        names = []
        for row in snap["claimableAchievements"][:8]:
            lv = row.get("nextClaimLevel") or {}
            rewards = "、".join(r.get("summary", r.get("raw", "")) for r in lv.get("rewards") or [])
            names.append(f"{row['id']} {row['name']}（进度 {row['progress']}，下一档 {lv.get('targetValue')}，荣誉值 +{lv.get('honorValue')}）")
        lines.append("可领成就：" + "；".join(names))
    plan = result.get("plan") or {}
    if result.get("applied"):
        outcome = result.get("outcome") or {}
        verify = result.get("verify") or {}
        if result.get("ok"):
            lines.append(f"已发送 {outcome.get('cmd', '')} 并回读校验通过。")
        else:
            errs = plan.get("errors") or []
            if errs:
                lines.append("未执行：" + "；".join(errs))
            elif verify.get("error"):
                lines.append("执行校验失败：" + str(verify.get("error")))
            elif outcome.get("error"):
                lines.append("执行失败：" + str(outcome.get("error")))
            else:
                lines.append("执行失败，未完成回读校验。")
    elif result.get("op") in ("claim-achievement", "claim-level"):
        if plan.get("canApply"):
            lines.append(f"预览可执行 {plan['op']}：{json.dumps(plan.get('payload'), ensure_ascii=False)}（需 --apply --user-said）")
        else:
            lines.append("预览不可执行：" + "；".join(plan.get("errors") or ["无可领取项或状态未确认"]))
    return "\n".join(lines)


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

    api = load_module("aoqi_api_for_honor_medal", "aoqi-api.py")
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
    sys.exit(main())