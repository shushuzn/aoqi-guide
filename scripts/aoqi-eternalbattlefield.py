#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""永恒战场（eternalbattlefield）标准接口包装。

协议：`1008_20240705_ebf0` 状态、`1008_20240705_ebf4` 普通关卡挑战、
`1008_20240705_ebf7` 周挑战、`1008_20240705_ebf2` 进度奖励。
默认只读：`info` 查询状态，`fight/week-fight/claim-progress` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动回读 `ebf0` 校验。
战斗使用账号当前生效阵型，本脚本不修改阵型；结果 JSON 只写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-eternalbattlefield.json")
DEFAULT_ATTEMPT_LEDGER = os.path.join(os.path.dirname(REPO), ".aoqi-ebf-attempts.json")

CMD_INFO = "1008_20240705_ebf0"
CMD_EXCHANGE = "1008_20240705_ebf1"
CMD_PROGRESS = "1008_20240705_ebf2"
CMD_STRENGTHEN = "1008_20240705_ebf3"
CMD_FIGHT = "1008_20240705_ebf4"
CMD_CHOOSE_RESULT = "1008_20240705_ebf5"
CMD_RESTART = "1008_20240705_ebf6"
CMD_WEEK_FIGHT = "1008_20240705_ebf7"
COMMANDS = {
    "info": CMD_INFO,
    "fight": CMD_FIGHT,
    "week-fight": CMD_WEEK_FIGHT,
    "claim-progress": CMD_PROGRESS,
}
OPS = tuple(COMMANDS)
FIGHT_FAILURE_POLICY = ("永恒战场普通关卡单次失败即停：禁止自动连续重试或切换增益连打；"
                       "先汇报 Boss 血量、伤害、伤害占比与缺口，换阵容或补强后再由用户明确指令重新挑战。")

# 第 24 期「龙魂破晓战役」当前在线配置（2026-12-11 ~ 2027-01-14，来自 H5 活动包）。
CAMPAIGN_META: dict[int, dict[str, Any]] = {
    24: {
        "name": "龙魂破晓战役",
        "start": "2026-12-11",
        "end": "2027-01-14",
        "featuredPets": [7744, 7748, 7752, 7758, 7763, 7779],
        "bigLevels": [
            {"index": 0, "needPassLv": [], "subLevelIds": [326, 327], "teamIds": [33989, 33990],
             "bossHp": [100000000, 100000000], "buffIds": [44, 48], "ruleId": 14, "tip": "全民"},
            {"index": 1, "needPassLv": [0], "subLevelIds": [328, 329, 330], "teamIds": [33991, 33992, 33993],
             "bossHp": [150000000, 150000000, 150000000], "buffIds": [44, 48], "ruleId": 14, "tip": "全民"},
            {"index": 2, "needPassLv": [1], "subLevelIds": [331, 332, 333], "teamIds": [33994, 33995, 33996],
             "bossHp": [200000000, 200000000, 200000000], "buffIds": [45, 46, 52], "ruleId": 15, "tip": "中级"},
            {"index": 3, "needPassLv": [1], "subLevelIds": [334, 335, 336], "teamIds": [33997, 33998, 33999],
             "bossHp": [200000000, 200000000, 200000000], "buffIds": [45, 46, 52], "ruleId": 15, "tip": "中级"},
            {"index": 4, "needPassLv": [2, 3], "subLevelIds": [337, 338, 339], "teamIds": [34000, 34001, 34002],
             "bossHp": [300000000, 300000000, 300000000], "buffIds": [54, 53, 48], "ruleId": 16,
             "tip": "满增益全民可过"},
            {"index": 5, "needPassLv": [4],
             "subLevelIds": [368, 369, 370, 371, 372, 373],
             "teamIds": [34207, 34208, 34209, 34210, 34211, 34212],
             "bossHp": [150000000, 200000000, 100000000, 100000000, 300000000, 150000000],
             "buffIds": [54, 53, 48], "ruleId": 17, "tip": "高端"},
        ],
        "weeks": [
            {"week": 0, "start": "2026-12-11", "subDungeonIds": [366, 367],
             "featuredPets": [7740, 7748], "damageTiers": [
                 [50000, 200000000, 200000000, 350000000],
                 [50000, 50000000, 100000000, 200000000],
             ], "buffId": 6},
            {"week": 1, "start": "2026-12-18", "subDungeonIds": [374, 375],
             "featuredPets": [7748, 7758], "damageTiers": [
                 [50000, 20000000, 100000000, 250000000],
                 [50000, 20000000, 100000000, 300000000],
             ], "buffId": 6},
            {"week": 2, "start": "2026-12-25", "subDungeonIds": [376, 377],
             "featuredPets": [7758, 7779], "damageTiers": [
                 [50000, 20000000, 100000000, 300000000],
                 [50000, 20000000, 100000000, 350000000],
             ], "buffId": 6},
            {"week": 3, "start": "2026-12-31", "subDungeonIds": [378, 379],
             "featuredPets": [7779, 7790], "damageTiers": [
                 [50000, 20000000, 100000000, 300000000],
                 [50000, 20000000, 100000000, 200000000],
             ], "buffId": 6},
            {"week": 4, "start": "2027-01-08", "subDungeonIds": [380, 381],
             "featuredPets": [7790, 7802], "damageTiers": [
                 [50000, 20000000, 100000000, 320000000],
                 [50000, 20000000, 100000000, 280000000],
             ], "buffId": 6},
        ],
    },
}


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_eb", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_eb", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _as_int(value: Any, default: int | None = None) -> int | None:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool_list(value: Any) -> list[bool]:
    if not isinstance(value, list):
        return []
    return [bool(x) for x in value]


def _as_int_list(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    out: list[int] = []
    for x in value:
        n = _as_int(x, 0)
        out.append(int(n if n is not None else 0))
    return out


def parse_info_response(resp: Any) -> dict[str, Any]:
    """把 `1008_20240705_ebf0` 回包解析为结构化状态（纯函数）。"""
    wu = load_write_utils()
    status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
    if not status["ok"]:
        raise RuntimeError(f"读取永恒战场状态失败：{status['error']}")
    if not isinstance(resp, dict):
        raise RuntimeError("读取永恒战场状态失败：回包不是对象")

    campaigns: list[dict[str, Any]] = []
    for key, val in resp.items():
        if not (isinstance(key, str) and key.startswith("battle") and key[6:].isdigit()):
            continue
        if not isinstance(val, dict):
            continue
        campaign_id = int(key[6:])
        meta = CAMPAIGN_META.get(campaign_id) or {}
        lvl = val.get("lvl") if isinstance(val.get("lvl"), dict) else {}
        pass_lv = _as_bool_list(lvl.get("pm"))
        pets = _as_bool_list(lvl.get("pets"))
        raw_sublevels: dict[int, dict[str, Any]] = {}
        for skey, sval in lvl.items():
            if isinstance(skey, str) and skey.startswith("sublvl") and skey[6:].isdigit() and isinstance(sval, dict):
                raw_sublevels[int(skey[6:])] = sval

        big_meta = {int(x["index"]): x for x in meta.get("bigLevels", [])}
        max_big = max([len(pass_lv), len(raw_sublevels), *(list(big_meta) + [0])])
        big_levels: list[dict[str, Any]] = []
        for i in range(max_big):
            bm = big_meta.get(i) or {}
            sub_meta = list(bm.get("subLevelIds") or [])
            raw_sub = raw_sublevels.get(i) or {}
            dp = _as_bool_list(raw_sub.get("dp"))
            sub_count = max(len(dp), len(sub_meta))
            subs: list[dict[str, Any]] = []
            for j in range(sub_count):
                subs.append({
                    "index": j,
                    "subLevelId": sub_meta[j] if j < len(sub_meta) else None,
                    "teamId": (bm.get("teamIds") or [None] * sub_count)[j]
                    if j < len(bm.get("teamIds") or []) else None,
                    "bossHp": (bm.get("bossHp") or [None] * sub_count)[j]
                    if j < len(bm.get("bossHp") or []) else None,
                    "passed": bool(dp[j]) if j < len(dp) else False,
                })
            need = [int(x) for x in (bm.get("needPassLv") or [])]
            unlocked = not need or any(0 <= x < len(pass_lv) and pass_lv[x] for x in need)
            big_levels.append({
                "index": i,
                "passed": bool(pass_lv[i]) if i < len(pass_lv) else False,
                "unlocked": unlocked,
                "needPassLv": need,
                "subLevelIds": sub_meta,
                "teamIds": list(bm.get("teamIds") or []),
                "bossHp": list(bm.get("bossHp") or []),
                "buffIds": list(bm.get("buffIds") or []),
                "ruleId": bm.get("ruleId"),
                "tip": bm.get("tip"),
                "subLevels": subs,
                "passedSubLevels": sum(1 for x in subs if x["passed"]),
            })

        wc = val.get("wc") if isinstance(val.get("wc"), dict) else {}
        week_meta = {int(x["week"]): x for x in meta.get("weeks", [])}
        weeks: list[dict[str, Any]] = []
        for wkey, wval in wc.items():
            if not (isinstance(wkey, str) and wkey.startswith("c") and wkey[1:].isdigit()):
                continue
            if not isinstance(wval, dict):
                continue
            wi = int(wkey[1:])
            wm = week_meta.get(wi) or {}
            progress = _as_int_list(wval.get("progress"))
            damage = _as_int_list(wval.get("damage"))
            week_pets = _as_bool_list(wval.get("pets"))
            tier_count = len((wm.get("damageTiers") or [[]])[0]) if wm.get("damageTiers") else None
            max_progress = tier_count * 2 if tier_count else None
            progress_count = sum(progress)
            weeks.append({
                "week": wi,
                "progress": progress,
                "progressCount": progress_count,
                "maxProgress": max_progress,
                "complete": bool(max_progress is not None and progress_count >= max_progress),
                "damage": damage,
                "pets": week_pets,
                "featuredPets": list(wm.get("featuredPets") or []),
                "damageTiers": wm.get("damageTiers"),
                "start": wm.get("start"),
                "buffId": wm.get("buffId"),
            })

        featured_race_ids = list(meta.get("featuredPets") or [])
        campaigns.append({
            "campaignId": campaign_id,
            "name": meta.get("name"),
            "start": meta.get("start"),
            "end": meta.get("end"),
            "progress": _as_int(lvl.get("p"), 0) or 0,
            "passLv": pass_lv,
            "passedCount": sum(1 for x in pass_lv if x),
            "pets": pets,
            "ownedPetCount": sum(1 for x in pets if x),
            "featuredPets": featured_race_ids,
            "bigLevels": big_levels,
            "weeks": weeks,
        })

    if not campaigns:
        raise RuntimeError("永恒战场状态回包缺少 battle<campaignId> 数据")
    current = next((x for x in campaigns if x["campaignId"] == 24), campaigns[0])
    next_fight = None
    for bl in current["bigLevels"]:
        if not bl["unlocked"] or bl["passed"]:
            continue
        for sl in bl["subLevels"]:
            if not sl["passed"]:
                next_fight = {"campaign": current["campaignId"], "bigLevel": bl["index"],
                              "subLevel": sl["index"], "subLevelId": sl["subLevelId"],
                              "teamId": sl["teamId"], "bossHp": sl["bossHp"],
                              "buffIds": bl["buffIds"]}
                break
        if next_fight:
            break
    return {
        "open": bool(resp.get("fo")) if "fo" in resp else None,
        "campaigns": campaigns,
        "currentCampaign": current["campaignId"],
        "nextFight": next_fight,
    }


def get_campaign_state(state: dict[str, Any], campaign: int) -> dict[str, Any] | None:
    return next((x for x in state.get("campaigns") or [] if int(x.get("campaignId", -1)) == int(campaign)), None)


def build_plan(op: str, state: dict[str, Any], *, campaign: int = 24, big_level: int | None = None,
               sub_level: int | None = None, buff: int | None = None, week: int | None = None,
               star: int = -1) -> dict[str, Any]:
    """根据只读状态生成写前计划与阻断原因（纯函数）。"""
    if op not in OPS:
        return {"allowed": False, "blockedReasons": [f"不支持的操作：{op}"]}
    if op == "info":
        return {"allowed": True, "kind": "info", "campaign": int(campaign)}
    camp = get_campaign_state(state, campaign)
    if camp is None:
        return {"allowed": False, "blockedReasons": [f"当前状态没有第 {campaign} 期永恒战场数据"]}

    if op == "fight":
        if big_level is None or sub_level is None:
            return {"allowed": False, "blockedReasons": ["fight 需要 --big-level 与 --sub-level"]}
        bl = next((x for x in camp["bigLevels"] if int(x["index"]) == int(big_level)), None)
        if bl is None:
            return {"allowed": False, "blockedReasons": [f"第 {campaign} 期不存在大关 {big_level}"]}
        if not bl.get("unlocked"):
            need = "、".join(str(x) for x in bl.get("needPassLv") or [])
            return {"allowed": False, "blockedReasons": [f"大关 {big_level} 未解锁：需先通过前置大关 {need}"]}
        sl = next((x for x in bl["subLevels"] if int(x["index"]) == int(sub_level)), None)
        if sl is None:
            return {"allowed": False, "blockedReasons": [f"大关 {big_level} 不存在小关 {sub_level}"]}
        if bl.get("passed"):
            return {"allowed": False, "blockedReasons": [f"大关 {big_level} 已通关"]}
        if sl.get("passed"):
            return {"allowed": False, "blockedReasons": [f"大关 {big_level} 小关 {sub_level} 已通关"]}
        buff_ids = [int(x) for x in (bl.get("buffIds") or [])]
        chosen_buff = int(buff) if buff is not None else (buff_ids[0] if buff_ids else None)
        if chosen_buff is None:
            return {"allowed": False, "blockedReasons": ["缺少可用的玩家增益 buff，需传 --buff"]}
        if buff_ids and chosen_buff not in buff_ids:
            return {"allowed": False, "blockedReasons": [
                f"buff {chosen_buff} 不属于大关 {big_level} 的增益列表 {buff_ids}"]}
        return {
            "allowed": True,
            "kind": "fight",
            "campaign": int(campaign),
            "bigLevel": int(big_level),
            "subLevel": int(sub_level),
            "subLevelId": sl.get("subLevelId"),
            "teamId": sl.get("teamId"),
            "bossHp": sl.get("bossHp"),
            "buff": chosen_buff,
            "request": {
                "cmd": CMD_FIGHT,
                "payload": {"bi": int(campaign), "lvl": int(big_level), "slvl": int(sub_level), "t": chosen_buff},
            },
        }

    if op == "week-fight":
        if week is None or sub_level is None:
            return {"allowed": False, "blockedReasons": ["week-fight 需要 --week 与 --sub-level"]}
        wk = next((x for x in camp["weeks"] if int(x["week"]) == int(week)), None)
        if wk is None:
            return {"allowed": False, "blockedReasons": [f"当前状态中没有已开放的第 {week} 周周挑战"]}
        wm = next((x for x in (CAMPAIGN_META.get(int(campaign), {}).get("weeks") or [])
                   if int(x["week"]) == int(week)), None)
        formation_count = len(wm.get("subDungeonIds") or []) if wm else 2
        if int(sub_level) < 0 or int(sub_level) >= formation_count:
            return {"allowed": False, "blockedReasons": [
                f"周挑战阵容索引需为 0..{formation_count - 1}，收到 {sub_level}"]}
        return {
            "allowed": True,
            "kind": "week-fight",
            "campaign": int(campaign),
            "week": int(week),
            "subLevel": int(sub_level),
            "featuredPets": wk.get("featuredPets") or [],
            "damageTiers": wk.get("damageTiers"),
            "request": {
                "cmd": CMD_WEEK_FIGHT,
                "payload": {"bi": int(campaign), "lvl": int(week), "slvl": int(sub_level)},
            },
        }

    if op == "claim-progress":
        if int(star) != -1 and int(star) < 0:
            return {"allowed": False, "blockedReasons": ["--star 需为 -1（一键领取）或非负进度档位"]}
        return {
            "allowed": True,
            "kind": "claim-progress",
            "campaign": int(campaign),
            "star": int(star),
            "request": {"cmd": CMD_PROGRESS, "payload": {"bi": int(campaign), "star": int(star)}},
        }
    return {"allowed": False, "blockedReasons": [f"不支持的操作：{op}"]}


def build_state_js(wait_ms: int = 15000) -> str:
    """读取 ebf0 状态；在浏览器里生成新的 changeSetId 并监听唯一协议回包。"""
    cmd_js = json.dumps(CMD_INFO)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener({cmd_js}, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    const ci = (A.ActUtil && A.ActUtil.getNewChangeSetId)
      ? A.ActUtil.getNewChangeSetId() : String(Date.now());
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{ ci }});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 15000) -> str:
    """发送单个写命令并等待一次协议回包（不自动重试）。"""
    cmd_js = json.dumps(cmd)
    payload_js = json.dumps(payload, ensure_ascii=False)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    const ci = (A.ActUtil && A.ActUtil.getNewChangeSetId)
      ? A.ActUtil.getNewChangeSetId() : String(Date.now());
    const payload = {payload_js};
    payload.ci = ci;
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def _sub_after(state: dict[str, Any], campaign: int, big_level: int, sub_level: int) -> dict[str, Any] | None:
    camp = get_campaign_state(state, campaign)
    if not camp:
        return None
    bl = next((x for x in camp.get("bigLevels") or [] if int(x["index"]) == int(big_level)), None)
    if not bl:
        return None
    return next((x for x in bl.get("subLevels") or [] if int(x["index"]) == int(sub_level)), None)


def _week_after(state: dict[str, Any], campaign: int, week: int) -> dict[str, Any] | None:
    camp = get_campaign_state(state, campaign)
    if not camp:
        return None
    return next((x for x in camp.get("weeks") or [] if int(x["week"]) == int(week)), None)


def evaluate_outcome(op: str, plan: dict[str, Any], before: dict[str, Any], after: dict[str, Any],
                     action_resp: Any) -> dict[str, Any]:
    """根据写响应与回读状态判断结果和一致性（纯函数）。"""
    wu = load_write_utils()
    status = wu.classify_write_resp(action_resp, require_r=False, allow_r_zero=False)
    out: dict[str, Any] = {
        "writeResponseOk": bool(status["ok"]),
        "writeError": status.get("error") or None,
        "passed": None,
        "damage": None,
        "progress": None,
        "verified": False,
        "verifiedByReadback": False,
        "errors": [],
    }
    resp = action_resp if isinstance(action_resp, dict) else {}
    if op == "fight":
        campaign, big, sub = int(plan["campaign"]), int(plan["bigLevel"]), int(plan["subLevel"])
        b_sub = _sub_after(before, campaign, big, sub)
        a_sub = _sub_after(after, campaign, big, sub)
        if b_sub is None or a_sub is None:
            out["errors"].append("回读状态缺少目标小关进度")
            return out
        out["damage"] = _as_int(resp.get("damage"))
        out["passed"] = bool(a_sub.get("passed"))
        boss_hp = _as_int(plan.get("bossHp"))
        out["bossHp"] = boss_hp
        if out["damage"] is not None and boss_hp:
            out["damagePct"] = round(out["damage"] * 100.0 / boss_hp, 2)
            out["damageGap"] = max(boss_hp - out["damage"], 0)
        else:
            out["damagePct"] = None
            out["damageGap"] = None
        out["stopAfterFailure"] = not out["passed"]
        if out["stopAfterFailure"]:
            out["failurePolicy"] = FIGHT_FAILURE_POLICY
        if not status["ok"]:
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        if not resp.get("br") and out["damage"] is None:
            out["errors"].append("写回包缺少 br/damage 字段")
            return out
        if out["passed"] and not b_sub.get("passed"):
            out["verified"] = True
            out["verifiedByReadback"] = True
        elif not out["passed"] and not b_sub.get("passed"):
            out["verified"] = True
        else:
            out["errors"].append("写后回读与小关通过状态不一致")
        return out

    if op == "week-fight":
        campaign, week, idx = int(plan["campaign"]), int(plan["week"]), int(plan["subLevel"])
        b_wk = _week_after(before, campaign, week)
        a_wk = _week_after(after, campaign, week)
        if b_wk is None or a_wk is None:
            out["errors"].append("回读状态缺少周挑战记录")
            return out
        before_progress = _as_int_list(b_wk.get("progress"))
        after_progress = _as_int_list(a_wk.get("progress"))
        before_damage = _as_int_list(b_wk.get("damage"))
        after_damage = _as_int_list(a_wk.get("damage"))
        if idx >= len(after_progress) or idx >= len(after_damage):
            out["errors"].append("回读状态缺少目标周挑战阵容槽位")
            return out
        out["progress"] = after_progress[idx]
        out["damage"] = after_damage[idx]
        if not status["ok"]:
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        if not resp.get("br"):
            out["errors"].append("写回包缺少 br 字段")
            return out
        bp = before_progress[idx] if idx < len(before_progress) else 0
        bd = before_damage[idx] if idx < len(before_damage) else 0
        rp = _as_int(resp.get("p"))
        rd = _as_int(resp.get("damage"))
        if after_progress[idx] < bp or after_damage[idx] < bd:
            out["errors"].append(
                f"写后回读回退：进度 {bp}->{after_progress[idx]}，伤害 {bd}->{after_damage[idx]}")
            return out
        if rp is not None and after_progress[idx] < rp:
            out["errors"].append(f"写后回读进度 {after_progress[idx]} 小于回包 {rp}")
            return out
        if rd is not None and after_damage[idx] < rd:
            out["errors"].append(f"写后回读伤害 {after_damage[idx]} 小于回包 {rd}")
            return out
        if after_progress[idx] > bp or after_damage[idx] > bd:
            out["verifiedByReadback"] = True
        out["verified"] = True
        return out

    if op == "claim-progress":
        if not status["ok"]:
            if status.get("ambiguous"):
                out["errors"].append(
                    "写请求响应不确定"
                    f"（{status.get('error')}）；ebf0 回包没有进度奖励已领标记字段，无法回读确认是否领取，"
                    "禁止自动重试，请人工核对奖励状态"
                )
            else:
                out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = False
        return out

    out["errors"].append(f"不支持评估的操作：{op}")
    return out


def _print_info(state: dict[str, Any]) -> None:
    for camp in state.get("campaigns") or []:
        total_subs = sum(len(x.get("subLevels") or []) for x in camp.get("bigLevels") or [])
        passed_subs = sum(int(x.get("passedSubLevels") or 0) for x in camp.get("bigLevels") or [])
        print(f"永恒战场 第{camp['campaignId']}期{camp.get('name') or ''}："
              f"大关 {camp.get('passedCount')}/{len(camp.get('bigLevels') or [])}，"
              f"小关 {passed_subs}/{total_subs}，"
              f"加成精灵 {camp.get('ownedPetCount')}/{len(camp.get('pets') or [])}")
        for wk in camp.get("weeks") or []:
            print(f"  周挑战第{wk['week']}周：进度 {wk.get('progressCount')}/{wk.get('maxProgress')}，"
                  f"伤害 {wk.get('damage')}")



def _attempt_key(campaign: int, big_level: int, sub_level: int) -> str:
    return f"{int(campaign)}:{int(big_level)}:{int(sub_level)}"


def load_attempt_ledger(path: str) -> dict[str, Any]:
    if not path or not os.path.exists(path):
        return {"schema": "aoqi-ebf-attempts/1", "attempts": {}}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"永恒战场尝试记录损坏：{path}（{exc}）") from exc
    if not isinstance(data, dict) or not isinstance(data.get("attempts"), dict):
        raise RuntimeError(f"永恒战场尝试记录损坏：{path}")
    if data.get("schema") != "aoqi-ebf-attempts/1":
        raise RuntimeError(f"永恒战场尝试记录版本不支持：{path}")
    for key, rec in data["attempts"].items():
        if not isinstance(key, str) or not re.fullmatch(r"\d+:\d+:\d+", key):
            raise RuntimeError(f"永恒战场尝试记录损坏：{path}（关卡键无效 {key!r}）")
        if not isinstance(rec, dict):
            raise RuntimeError(f"永恒战场尝试记录损坏：{path}（{key} 不是对象）")
        if rec.get("lastResult") != "failed":
            raise RuntimeError(
                f"永恒战场尝试记录损坏：{path}（{key} 的 lastResult 非 failed）")
    return data


def fight_retry_block(path: str, campaign: int, big_level: int, sub_level: int) -> str | None:
    if big_level is None or sub_level is None:
        return None
    ledger = load_attempt_ledger(path)
    rec = ledger["attempts"].get(_attempt_key(campaign, big_level, sub_level))
    if not isinstance(rec, dict) or rec.get("lastResult") != "failed":
        return None
    return (f"该关卡上次挑战失败（伤害 {rec.get('damage')} / Boss {rec.get('bossHp')}，"
            f"伤害占比 {rec.get('damagePct')}%，缺口 {rec.get('damageGap')}）；"
            "单次失败即停，禁止自动连续重试或切换增益连打；换阵容或补强后，"
            "用户明确要求重试时加 --allow-retry")


def record_fight_attempt(path: str, plan: dict[str, Any], outcome: dict[str, Any], wu: Any) -> None:
    ledger = load_attempt_ledger(path)
    key = _attempt_key(plan["campaign"], plan["bigLevel"], plan["subLevel"])
    if outcome.get("passed"):
        ledger["attempts"].pop(key, None)
    else:
        ledger["attempts"][key] = {
            "campaign": int(plan["campaign"]),
            "bigLevel": int(plan["bigLevel"]),
            "subLevel": int(plan["subLevel"]),
            "lastResult": "failed",
            "bossHp": outcome.get("bossHp"),
            "damage": outcome.get("damage"),
            "damagePct": outcome.get("damagePct"),
            "damageGap": outcome.get("damageGap"),
            "stopAfterFailure": True,
            "recordedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    ledger["updatedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
    wu.atomic_write_json(path, ledger, indent=2)

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="永恒战场标准接口包装（默认只读）")
    ap.add_argument("--op", choices=list(OPS), default="info")
    ap.add_argument("--campaign", type=int, default=24, help="活动期号，默认 24")
    ap.add_argument("--big-level", type=int, default=None, help="大关索引 0..5")
    ap.add_argument("--sub-level", type=int, default=None, help="fight 为小关索引；week-fight 为阵容索引 0/1")
    ap.add_argument("--buff", type=int, default=None, help="fight 的玩家增益 id；默认取该大关首个增益")
    ap.add_argument("--week", type=int, default=None, help="week-fight 的周索引")
    ap.add_argument("--star", type=int, default=-1, help="claim-progress 档位，-1 为一键领取")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--confirm-file", default="", help="挑战写前必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（ebf0 回包或含 response 字段）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--attempt-ledger", default=DEFAULT_ATTEMPT_LEDGER,
                    help=f"普通关卡尝试记录（默认 {DEFAULT_ATTEMPT_LEDGER}，仓库外）")
    ap.add_argument("--allow-retry", action="store_true",
                    help="用户明确要求重试时放行已失败过的普通关卡")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="状态/回包等待毫秒数")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    wu = load_write_utils()
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，--apply 已忽略。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.op == "fight":
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, _ = wu.validate_local_confirm_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.apply and args.op == "fight" and not args.allow_retry:
        try:
            retry_block = fight_retry_block(args.attempt_ledger, args.campaign, args.big_level, args.sub_level)
        except Exception as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        if retry_block:
            print("阻断：" + retry_block, file=sys.stderr)
            return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-eternalbattlefield/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            info_resp = raw_state
            if isinstance(info_resp, dict) and isinstance(info_resp.get("response"), dict):
                info_resp = info_resp["response"]
            elif isinstance(info_resp, dict) and isinstance(info_resp.get("value"), dict):
                value = info_resp["value"]
                if isinstance(value.get("resp"), dict):
                    info_resp = value["resp"]
            state = parse_info_response(info_resp)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取永恒战场状态失败：{raw_state!r}")
            state = parse_info_response(raw_state)

        result["stateBefore"] = state
        plan = build_plan(
            args.op, state, campaign=args.campaign, big_level=args.big_level,
            sub_level=args.sub_level, buff=args.buff, week=args.week, star=args.star,
        )
        result["plan"] = plan
        result["command"] = (plan.get("request") or {}).get("cmd") or COMMANDS[args.op]

        if args.op == "info":
            result["ok"] = True
            result["summary"] = state
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            req = plan["request"]
            result["payload"] = req["payload"]
            t0 = time.time()
            write_eval_error = None
            try:
                resp = client.eval(build_action_js(req["cmd"], req["payload"], args.wait_ms))
            except Exception as exc:
                write_eval_error = f"{type(exc).__name__}: {exc}"
                resp = {"__error": write_eval_error}
            timings["writeSec"] = round(time.time() - t0, 2)
            result["writeResponse"] = resp
            result["writeAttempted"] = 1
            if write_eval_error:
                result["writeEvalError"] = write_eval_error
                result["errors"].append(
                    f"写请求执行异常：{write_eval_error}；结果不确定，已停止，禁止自动重试"
                )
            wu_status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
            if wu_status["ok"]:
                result["writeOk"] = 1
            elif wu_status.get("ambiguous"):
                result["ambiguousWrite"] = 1
            # 写请求已可能到达服务端即记为已发，避免回读异常时误判为未写。
            result["applied"] = bool(wu_status["ok"] or wu_status.get("ambiguous"))

            after_state = None
            try:
                t0 = time.time()
                after_wrap = client.eval(build_state_js(args.wait_ms))
                timings["stateAfterSec"] = round(time.time() - t0, 2)
            except Exception as exc:
                result["readbackError"] = f"{type(exc).__name__}: {exc}"
                result["errors"].append(
                    f"写后回读异常：{result['readbackError']}；已停止，禁止自动重试"
                )
            else:
                if isinstance(after_wrap, dict) and not after_wrap.get("__timeout") and not after_wrap.get("__error"):
                    try:
                        after_state = parse_info_response(after_wrap)
                    except Exception as exc:
                        after_state = None
                        result["errors"].append(f"写后回读解析失败：{exc}")
                else:
                    after_state = None
                    result["errors"].append(f"写后回读失败：{after_wrap!r}")
            result["stateAfter"] = after_state
            if isinstance(after_state, dict):
                outcome = evaluate_outcome(args.op, plan, state, after_state, resp)
                result["verified"] = outcome["verified"]
                result["verifiedByReadback"] = outcome["verifiedByReadback"]
                result["passed"] = outcome.get("passed")
                result["damage"] = outcome.get("damage")
                result["progress"] = outcome.get("progress")
                result["damagePct"] = outcome.get("damagePct")
                result["damageGap"] = outcome.get("damageGap")
                result["stopAfterFailure"] = outcome.get("stopAfterFailure")
                if outcome.get("failurePolicy"):
                    result["failurePolicy"] = outcome["failurePolicy"]
                for err in outcome["errors"]:
                    result["errors"].append(err)
                result["applied"] = bool(
                    result.get("applied") or outcome["writeResponseOk"] or outcome["verifiedByReadback"]
                )
                if outcome["verifiedByReadback"]:
                    result["ambiguousConfirmedWrite"] = 1
                result["ok"] = bool(outcome["verified"] and not result["errors"])
                if args.op == "fight" and outcome.get("passed") is not None:
                    try:
                        record_fight_attempt(args.attempt_ledger, plan, outcome, wu)
                    except Exception as exc:
                        result.setdefault("warnings", []).append(f"尝试记录写入失败：{exc}")
            else:
                result["verified"] = False
                result["ok"] = False
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wu.finalize_write_result(result, action="请先只读复核单写结果")
    wu.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        _print_info(result.get("summary") or {})
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in result["summary"].get("blockedReasons") or []))
    elif not args.apply:
        print(f"预览请求：{result['command']} {json.dumps((result.get('plan') or {}).get('request', {}).get('payload'), ensure_ascii=False)}")
    else:
        print(f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
              f"passed={result.get('passed')} damage={result.get('damage')} "
              f"damagePct={result.get('damagePct')} progress={result.get('progress')} "
              f"errors={result.get('errors')}")
        if args.op == "fight" and result.get("stopAfterFailure"):
            print(f"停止：本次未通关（伤害占比 {result.get('damagePct')}%，"
                  f"伤害缺口 {result.get('damageGap')}）；{FIGHT_FAILURE_POLICY}", file=sys.stderr)
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())