"""永恒战场（战役状态、增益/挑战计划、协议 JS 与战报/失败即停判定）核心。

从 `scripts/aoqi-eternalbattlefield.py` 迁入；脚本保留原始说明、可注入 API 入口、
尝试台账路径、命令行解析 `build_parser`、CLI `main` 与静态兼容导出。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from typing import Any

from aoqi import write_utils as WRITE_UTILS

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-eternalbattlefield.json")
DEFAULT_ATTEMPT_LEDGER = os.path.join(os.path.dirname(REPO), "aoqi-eternalbattlefield-attempts.json")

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
    wu = WRITE_UTILS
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
    wu = WRITE_UTILS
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
