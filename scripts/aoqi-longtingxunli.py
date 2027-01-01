#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""龙庭巡礼（longtingxunli）标准接口包装。

协议：`1008_20261231_ltxl_0_0` 状态、`0_6` 积分奖励领取、
`1_1` 创建队伍（消耗门票）、`1_2` 解散队伍、`1_3` 公开队伍、
`1_6` 随机匹配（结果经 `1_9` 推送）、`1_7` 退出队伍、`1_8` 队伍挑战（结果经 `1_10` 推送）。
默认只读：`info` 查询状态，`create-team/fight/claim-score/dismiss-team/exit-team` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写前重读状态，写后自动回读 `0_0` 校验。
挑战使用账号当前生效阵型，脚本仅校验阵型全部为灵初时代，不修改阵型；结果 JSON 只写仓库外。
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
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-longtingxunli.json")

CMD_INFO = "1008_20261231_ltxl_0_0"
CMD_BUY_ENERGY = "1008_20261231_ltxl_0_1"
CMD_CLAIM_SCORE = "1008_20261231_ltxl_0_6"
CMD_CREATE_TEAM = "1008_20261231_ltxl_1_1"
CMD_DISMISS_TEAM = "1008_20261231_ltxl_1_2"
CMD_PUBLIC_TEAM = "1008_20261231_ltxl_1_3"
CMD_RANDOM_JOIN = "1008_20261231_ltxl_1_6"
CMD_EXIT_TEAM = "1008_20261231_ltxl_1_7"
CMD_FIGHT = "1008_20261231_ltxl_1_8"
EVENT_FIGHT_RESULT = "1008_20261231_ltxl_1_10"
EVENT_TEAM_CHANGED = "1008_20261231_ltxl_1_9"
COMMANDS = {
    "info": CMD_INFO,
    "create-team": CMD_CREATE_TEAM,
    "fight": CMD_FIGHT,
    "claim-score": CMD_CLAIM_SCORE,
    "dismiss-team": CMD_DISMISS_TEAM,
    "public-team": CMD_PUBLIC_TEAM,
    "random-join": CMD_RANDOM_JOIN,
    "assist": CMD_RANDOM_JOIN,
    "exit-team": CMD_EXIT_TEAM,
}
OPS = tuple(COMMANDS)

MAX_ENERGY = 400
ENERGY_RECOVER_TIME = 108
FIGHT_CD_MS = 20000
TICKET_IDS = (3305, 3306)
TICKET_NAMES = {3305: "普通门票", 3306: "高级门票"}
TICKET_CONFIG_IDS = {3305: 1, 3306: 2}

# 官方活动 JS `LTXLConfig.BOSS_PLAN`：plan 序号从 1 起，与回包 teams.tl[].m 对应。
BOSS_PLANS: dict[int, dict[str, Any]] = {
    1: {"name": "黄金", "teamId": 30001, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    2: {"name": "希望", "teamId": 30013, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 33},
    3: {"name": "薄伽丘", "teamId": 30003, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    4: {"name": "时空", "teamId": 30004, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    5: {"name": "次元", "teamId": 30005, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    6: {"name": "秩序", "teamId": 30006, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    7: {"name": "王者", "teamId": 30011, "maxHp": 500000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    8: {"name": "不休", "teamId": 30014, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 33},
    9: {"name": "双生", "teamId": 30012, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    10: {"name": "阿瑞斯", "teamId": 30007, "maxHp": 1000000000, "score": 1000, "leaderScore": 2500,
         "bonusEnergy": 18, "costEnergy": 15, "seasonLevel": 12},
    11: {"name": "修尔", "teamId": 30008, "maxHp": 1000000000, "score": 1000, "leaderScore": 2500,
         "bonusEnergy": 18, "costEnergy": 15, "seasonLevel": 12},
    12: {"name": "诺亚", "teamId": 30009, "maxHp": 1000000000, "score": 1000, "leaderScore": 2500,
         "bonusEnergy": 18, "costEnergy": 15, "seasonLevel": 12},
    13: {"name": "玻丽娅", "teamId": 30010, "maxHp": 500000000, "score": 500, "leaderScore": 1000,
         "bonusEnergy": 12, "costEnergy": 12, "seasonLevel": 5},
}

# 官方 `LTXLConfig.SCORE_BONUS`：serverId 1..13。
SCORE_REWARDS: list[dict[str, Any]] = [
    {"serverId": 1, "threshold": 1000, "desc": "龙元*250", "materialId": 3304, "amount": 250},
    {"serverId": 2, "threshold": 3000, "desc": "龙元*500", "materialId": 3304, "amount": 500},
    {"serverId": 3, "threshold": 5000, "desc": "龙元*500", "materialId": 3304, "amount": 500},
    {"serverId": 4, "threshold": 10000, "desc": "龙元*1250", "materialId": 3304, "amount": 1250},
    {"serverId": 5, "threshold": 20000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 6, "threshold": 30000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 7, "threshold": 40000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 8, "threshold": 50000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 9, "threshold": 60000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 10, "threshold": 70000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 11, "threshold": 80000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 12, "threshold": 90000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 13, "threshold": 100000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
]


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_ltxl", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_ltxl", path)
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


def parse_info_response(resp: Any) -> dict[str, Any]:
    """把 `1008_20261231_ltxl_0_0` 回包（或状态包装）解析为结构化状态（纯函数）。"""
    wu = load_write_utils()
    if not isinstance(resp, dict):
        raise RuntimeError("读取龙庭巡礼状态失败：回包不是对象")
    wrap: dict[str, Any] = resp
    info_resp = resp
    if isinstance(resp.get("info"), dict):
        info_resp = resp["info"]
    status = wu.classify_write_resp(info_resp, require_r=False, allow_r_zero=False)
    if not status["ok"]:
        raise RuntimeError(f"读取龙庭巡礼状态失败：{status['error']}")

    score_raw = info_resp.get("score") if isinstance(info_resp.get("score"), dict) else {}
    teams_raw = info_resp.get("teams") if isinstance(info_resp.get("teams"), dict) else {}
    progress_raw = info_resp.get("progress") if isinstance(info_resp.get("progress"), dict) else {}
    energy_raw = info_resp.get("energy") if isinstance(info_resp.get("energy"), dict) else {}
    ps = _as_bool_list(progress_raw.get("ps"))
    total_score = _as_int(score_raw.get("ts"), 0) or 0
    user_id = _as_int(wrap.get("userId"))
    server_now = _as_int(wrap.get("serverNow"), 0) or 0

    own_teams: list[dict[str, Any]] = []
    tl_raw = teams_raw.get("tl") if isinstance(teams_raw.get("tl"), list) else []
    for team in tl_raw:
        if not isinstance(team, dict):
            continue
        plan_index = _as_int(team.get("m"), 0) or 0
        plan = BOSS_PLANS.get(plan_index, {})
        bd = team.get("bd") if isinstance(team.get("bd"), list) else []
        dmg = sum(max(0, _as_int(x, 0) or 0) for x in bd)
        tm_raw = team.get("tm") if isinstance(team.get("tm"), list) else []
        teammates: list[dict[str, Any]] = []
        me_is_leader = False
        for m in tm_raw:
            if not isinstance(m, dict):
                continue
            is_leader = bool(m.get("isl"))
            uid = _as_int(m.get("ui"))
            teammates.append({
                "userId": uid,
                "name": m.get("nn"),
                "damage": _as_int(m.get("d"), 0) or 0,
                "isLeader": is_leader,
            })
            if is_leader and user_id is not None and uid == user_id:
                me_is_leader = True
        max_hp = int(plan.get("maxHp") or 0)
        own_teams.append({
            "code": str(team.get("id") if team.get("id") is not None else ""),
            "planIndex": plan_index,
            "planName": plan.get("name"),
            "stars": _as_int(team.get("s"), 0) or 0,
            "maxHp": max_hp,
            "damage": dmg,
            "remainHp": max(0, max_hp - dmg) if max_hp else None,
            "fightTimes": _as_int(team.get("mft"), 0) or 0,
            "costEnergy": int(plan.get("costEnergy") or 0),
            "score": int(plan.get("score") or 0),
            "leaderScore": int(plan.get("leaderScore") or 0),
            "bonusEnergy": int(plan.get("bonusEnergy") or 0),
            "meIsLeader": me_is_leader,
            "teammates": teammates,
            "randomEnter": bool(team.get("isp")),
        })
    if user_id is None:
        # 离线样本未提供 userId 时，退回以队伍成员中 isl 标记推断队长。
        for t in own_teams:
            t["meIsLeader"] = any(bool(x.get("isLeader")) for x in t["teammates"]) or not t["teammates"]
    last_fight_ts = _as_int(teams_raw.get("cd"), 0) or 0
    cooldown_ms = 0
    if last_fight_ts > 0 and server_now > 0:
        cooldown_ms = max(0, last_fight_ts + FIGHT_CD_MS - server_now)

    rewards: list[dict[str, Any]] = []
    for i, r in enumerate(SCORE_REWARDS):
        claimed = bool(ps[i]) if i < len(ps) else False
        reached = total_score >= int(r["threshold"])
        rewards.append({
            "index": i,
            "serverId": r["serverId"],
            "threshold": r["threshold"],
            "desc": r["desc"],
            "materialId": r["materialId"],
            "amount": r["amount"],
            "claimed": claimed,
            "eligible": reached and not claimed,
        })
    claimable_owned = 0
    for r in rewards:
        if r["eligible"]:
            claimable_owned += int(r["amount"])

    items_raw = wrap.get("items") if isinstance(wrap.get("items"), dict) else {}
    tickets: dict[str, int] = {}
    for tid in TICKET_IDS:
        n = _as_int(items_raw.get(str(tid), items_raw.get(tid)), 0) or 0
        tickets[str(tid)] = n
    formation_raw = wrap.get("formation") if isinstance(wrap.get("formation"), dict) else {}
    formation = None
    if formation_raw:
        all_raw = formation_raw.get("allLingChu")
        all_lingchu = all_raw if isinstance(all_raw, bool) else None
        formation = {
            "allLingChu": all_lingchu,
            "pets": formation_raw.get("pets") if isinstance(formation_raw.get("pets"), list) else [],
        }

    return {
        "open": True,
        "seasonLevel": _as_int(info_resp.get("lv"), 0) or 0,
        "totalScore": total_score,
        "seasonScore": _as_int(score_raw.get("s"), 0) or 0,
        "weeklyScore": _as_int(score_raw.get("ws"), 0) or 0,
        "helperScore": _as_int(score_raw.get("hs"), 0) or 0,
        "killStars": _as_int(score_raw.get("ks"), 0) or 0,
        "energy": _as_int(energy_raw.get("e"), 0) or 0,
        "energyRecoverSeconds": _as_int(energy_raw.get("rt"), 0) or 0,
        "progress": ps,
        "scoreRewards": rewards,
        "claimableScoreCount": sum(1 for r in rewards if r["eligible"]),
        "claimableMaterialAmount": claimable_owned,
        "ownTeams": own_teams,
        "tickets": tickets,
        "formation": formation,
        "lastFightTimestamp": last_fight_ts,
        "cooldownMs": cooldown_ms,
        "userId": user_id,
        "serverNow": server_now,
    }


def _find_team(state: dict[str, Any], team_id: str | None) -> dict[str, Any] | None:
    teams = state.get("ownTeams") or []
    if team_id is None or str(team_id) == "":
        own = [t for t in teams if t.get("meIsLeader")]
        return own[0] if own else (teams[0] if teams else None)
    return next((t for t in teams if str(t.get("code")) == str(team_id)), None)


def build_plan(op: str, state: dict[str, Any], *, ticket_id: int = 3305, team_id: str | None = None,
               use_system_training: bool = False, index: str = "all") -> dict[str, Any]:
    """生成只读计划或写请求描述（纯函数）。"""
    plan: dict[str, Any] = {"op": op, "kind": "info", "allowed": True, "blockedReasons": [], "request": None}
    if op == "info":
        return plan

    if op == "create-team":
        plan["kind"] = "create-team"
        if ticket_id not in TICKET_IDS:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"不支持的队伍门票参数：{ticket_id}")
            return plan
        count = int((state.get("tickets") or {}).get(str(ticket_id), 0) or 0)
        if count <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"{TICKET_NAMES.get(ticket_id, ticket_id)}数量为 0")
            return plan
        if state.get("ownTeams"):
            plan["allowed"] = False
            plan["blockedReasons"].append("当前已有未结束的队伍，请先完成或解散当前队伍")
            return plan
        plan["ticketId"] = ticket_id
        plan["ticketConfigId"] = TICKET_CONFIG_IDS[ticket_id]
        plan["ticketName"] = TICKET_NAMES.get(ticket_id, str(ticket_id))
        plan["ticketCountBefore"] = count
        plan["request"] = {"cmd": CMD_CREATE_TEAM, "payload": {"tid": TICKET_CONFIG_IDS[ticket_id]}}
        return plan

    if op == "fight":
        plan["kind"] = "fight"
        team = _find_team(state, team_id)
        if not team:
            plan["allowed"] = False
            plan["blockedReasons"].append("没有可挑战的队伍")
            return plan
        if team.get("maxHp") and int(team.get("remainHp") or 0) <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("目标队伍首领生命已归零，需重新查询状态")
            return plan
        cost = int(team.get("costEnergy") or 0)
        energy = int(state.get("energy") or 0)
        if cost <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("目标队伍缺少有效体力消耗配置")
            return plan
        if energy < cost:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"体力不足：当前 {energy}，需要 {cost}")
            return plan
        if int(state.get("cooldownMs") or 0) > 0:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"挑战冷却中，剩余 {int(state['cooldownMs']) / 1000:.0f} 秒")
            return plan
        formation = state.get("formation")
        if isinstance(formation, dict) and formation.get("allLingChu") is None:
            plan["allowed"] = False
            plan["blockedReasons"].append("当前阵型存在时代无法确认的精灵，无法确认全部为灵初时代")
            return plan
        if isinstance(formation, dict) and not formation.get("allLingChu"):
            plan["allowed"] = False
            plan["blockedReasons"].append("当前阵型存在非灵初时代精灵，龙庭巡礼仅允许灵初时代阵型")
            return plan
        plan["team"] = team
        plan["teamId"] = team["code"]
        plan["useSystemTraining"] = bool(use_system_training)
        plan["energyBefore"] = energy
        plan["costEnergy"] = cost
        plan["request"] = {
            "cmd": CMD_FIGHT,
            "event": EVENT_FIGHT_RESULT,
            "payload": {"id": team["code"], "use": bool(use_system_training)},
        }
        if team["code"].isdigit():
            plan["request"]["payload"]["id"] = int(team["code"])
        return plan

    if op == "claim-score":
        plan["kind"] = "claim-score"
        rewards = state.get("scoreRewards") or []
        selected: list[dict[str, Any]] = []
        if str(index).strip().lower() == "all":
            selected = [r for r in rewards if r.get("eligible")]
            if not selected:
                plan["allowed"] = False
                plan["blockedReasons"].append("没有达到条件且未领取的积分奖励")
                return plan
        else:
            raw = str(index).strip()
            try:
                server_id = int(raw)
            except ValueError:
                plan["allowed"] = False
                plan["blockedReasons"].append(f"无效积分奖励档位：{index}")
                return plan
            reward = next((r for r in rewards if int(r["serverId"]) == server_id), None)
            if not reward:
                plan["allowed"] = False
                plan["blockedReasons"].append(f"积分奖励档位不存在：{server_id}")
                return plan
            if reward["claimed"]:
                plan["allowed"] = False
                plan["blockedReasons"].append(f"积分奖励档位 {server_id} 已领取")
                return plan
            if not reward["eligible"]:
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"积分不足：当前 {state.get('totalScore')}，档位 {server_id} 需要 {reward['threshold']}")
                return plan
            selected = [reward]
        plan["rewards"] = selected
        plan["requests"] = [
            {"cmd": CMD_CLAIM_SCORE, "payload": {"index": int(r["serverId"])}} for r in selected
        ]
        plan["request"] = plan["requests"][0]
        return plan

    if op == "public-team":
        plan["kind"] = "public-team"
        team = _find_team(state, team_id)
        if not team:
            plan["allowed"] = False
            plan["blockedReasons"].append("没有可公开的队伍")
            return plan
        if not team.get("meIsLeader"):
            plan["allowed"] = False
            plan["blockedReasons"].append("只有队长可以公开队伍")
            return plan
        if team.get("randomEnter"):
            plan["allowed"] = False
            plan["blockedReasons"].append("队伍已处于公开匹配状态")
            return plan
        plan["teamId"] = team["code"]
        plan["request"] = {"cmd": CMD_PUBLIC_TEAM, "payload": {"id": team["code"]}}
        if str(team["code"]).isdigit():
            plan["request"]["payload"]["id"] = int(team["code"])
        return plan

    if op == "assist":
        plan["kind"] = "assist"
        formation = state.get("formation")
        if not formation or not formation.get("allLingChu"):
            plan["allowed"] = False
            if isinstance(formation, dict) and formation.get("allLingChu") is None:
                plan["blockedReasons"].append("当前阵型存在时代无法确认的精灵，无法确认全部为灵初时代")
            else:
                plan["blockedReasons"].append("当前阵型未全部为灵初时代")
        if int(state.get("energy") or 0) <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("体力不足")
        if int(state.get("cooldownMs") or 0) > 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("仍在挑战冷却中")
        plan["request"] = {
            "cmd": CMD_RANDOM_JOIN,
            "event": EVENT_TEAM_CHANGED,
            "payload": {"s": -1},
            "then": CMD_FIGHT,
        }
        return plan

    if op == "random-join":
        plan["kind"] = "random-join"
        if any(not t.get("meIsLeader") for t in state.get("ownTeams") or []):
            plan["allowed"] = False
            plan["blockedReasons"].append("当前已加入其他玩家队伍，请先退出后再匹配")
            return plan
        plan["starFilter"] = -1
        plan["request"] = {
            "cmd": CMD_RANDOM_JOIN,
            "event": EVENT_TEAM_CHANGED,
            "payload": {"s": -1},
        }
        return plan

    if op == "dismiss-team":
        plan["kind"] = "dismiss-team"
        team = _find_team(state, team_id)
        if not team:
            plan["allowed"] = False
            plan["blockedReasons"].append("没有可解散的队伍")
            return plan
        if not team.get("meIsLeader"):
            plan["allowed"] = False
            plan["blockedReasons"].append("只有队长可以解散队伍；非队长请使用 exit-team")
            return plan
        plan["teamId"] = team["code"]
        plan["request"] = {"cmd": CMD_DISMISS_TEAM, "payload": {"id": team["code"]}}
        if str(team["code"]).isdigit():
            plan["request"]["payload"]["id"] = int(team["code"])
        return plan

    if op == "exit-team":
        plan["kind"] = "exit-team"
        team = _find_team(state, team_id)
        if not team:
            plan["allowed"] = False
            plan["blockedReasons"].append("没有可退出的队伍")
            return plan
        if team.get("meIsLeader"):
            plan["allowed"] = False
            plan["blockedReasons"].append("队长请使用 dismiss-team 解散队伍")
            return plan
        plan["teamId"] = team["code"]
        plan["request"] = {"cmd": CMD_EXIT_TEAM, "payload": {"id": team["code"]}}
        if str(team["code"]).isdigit():
            plan["request"]["payload"]["id"] = int(team["code"])
        return plan

    plan["allowed"] = False
    plan["blockedReasons"].append(f"不支持的操作：{op}")
    return plan


def build_state_js(wait_ms: int = 15000) -> str:
    """读取 ltxl 状态、门票数量、当前阵型时代与服务器时间（只读）。"""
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
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{}});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))().then(async (info) => {{
  if (!info || info.__error || info.__timeout) return info;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const out = {{ info, items: {{}}, formation: null, userId: null, serverNow: 0 }};
  try {{
    out.serverNow = (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function')
      ? Number(A.DateUtil.getServerTimeInMS()) : Date.now();
  }} catch (e) {{ out.serverNow = Date.now(); }}
  try {{ out.userId = Number(A.UserInfo && A.UserInfo.userId) || null; }} catch (e) {{}}
  for (let attempt = 0; attempt < 30; attempt++) {{
    try {{
      const isvc = SC && SC.getService('ItemService');
      const i3305 = isvc && isvc.getItemById(3305);
      const i3306 = isvc && isvc.getItemById(3306);
      if (i3305 && i3306) {{
        out.items['3305'] = Number(isvc.getMyItemQuantityById(3305)) || 0;
        out.items['3306'] = Number(isvc.getMyItemQuantityById(3306)) || 0;
        break;
      }}
    }} catch (e) {{}}
    await new Promise((r) => setTimeout(r, 300));
  }}
  for (let attempt = 0; attempt < 30; attempt++) {{
    try {{
      const fsvc = SC && SC.getService('FormationService');
      const dict = SC && SC.getService('PetDictionaryDataService');
      const form = fsvc && fsvc.getCurrentFormation();
      const arr = form && form.getFormationPetArray(true);
      if (Array.isArray(arr) && arr.length > 0) {{
        const pets = arr.map((p) => {{
          const raceId = Number(p && (p.raceId || p.id)) || 0;
          let name = p && p.name || '';
          let isLingChu = null;
          try {{
            const item = dict && dict.getDataItemByRaceId(raceId);
            if (item) {{
              name = name || item.name || '';
              if (typeof item.isLingChu === 'function') isLingChu = Boolean(item.isLingChu());
            }}
          }} catch (e) {{}}
          return {{ raceId, name, isLingChu }};
        }});
        if (pets.length > 0) {{
          const allKnown = pets.every((p) => p.isLingChu !== null);
          out.formation = {{
            allLingChu: allKnown ? pets.every((p) => p.isLingChu === true) : null,
            pets
          }};
          break;
        }}
      }}
    }} catch (e) {{}}
    await new Promise((r) => setTimeout(r, 300));
  }}
  return out;
}})"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 15000) -> str:
    """发送单个写命令并等待同命令回包（不自动重试）。"""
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
    const payload = {payload_js};
    try {{
      if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
        payload.ci = A.ActUtil.getNewChangeSetId();
      }}
    }} catch (e) {{}}
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_fight_js(team_id: str | int, use_system_training: bool, wait_ms: int = 30000) -> str:
    """发送 1_8 队伍挑战，并等待 1_10 战斗结果事件。"""
    cmd_js = json.dumps(CMD_FIGHT)
    ev_js = json.dumps(EVENT_FIGHT_RESULT)
    id_js = json.dumps(team_id)
    use_js = "true" if use_system_training else "false"
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  const ev = {ev_js};
  const teamId = {id_js};
  let done = false;
  let ack = null;
  let result = null;
  const finish = (extra) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, onAck); }} catch (e) {{}}
    try {{ sock.removeEventListener(ev, onResult); }} catch (e) {{}}
    clearTimeout(timer);
    clearTimeout(ackTimer);
    resolve(Object.assign({{ ack, result }}, extra || {{}}));
  }};
  const onAck = (e) => {{
    ack = (e && e.params) ? e.params : e;
    if (ack && ack.r !== undefined && Number(ack.r) !== 1 && !ack.br) {{
      ackTimer = setTimeout(() => finish({{ __ackError: true }}), 200);
    }}
  }};
  const onResult = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (!p || p.id === undefined || String(p.id) !== String(teamId)) return;
    result = p;
    finish();
  }};
  let timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  let ackTimer = null;
  try {{
    const payload = {{ id: teamId, use: {use_js} }};
    try {{
      if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
        payload.ci = A.ActUtil.getNewChangeSetId();
      }}
    }} catch (e) {{}}
    sock.addEventListener(cmd, onAck);
    sock.addEventListener(ev, onResult);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_random_join_js(star: int = -1, wait_ms: int = 30000) -> str:
    """发送 1_6 随机匹配，并等待 1_9 中的 team 事件。"""
    cmd_js = json.dumps(CMD_RANDOM_JOIN)
    ev_js = json.dumps(EVENT_TEAM_CHANGED)
    star_js = int(star)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  const ev = {ev_js};
  let done = false;
  let ack = null;
  let result = null;
  const finish = (extra) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, onAck); }} catch (e) {{}}
    try {{ sock.removeEventListener(ev, onTeam); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(Object.assign({{ ack, result }}, extra || {{}}));
  }};
  const onAck = (e) => {{
    ack = (e && e.params) ? e.params : e;
    if (ack && ack.r !== undefined && Number(ack.r) !== 1) {{
      setTimeout(() => finish({{ __ackError: true }}), 200);
    }}
  }};
  const onTeam = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (!p || p.team == null) return;
    result = p;
    finish();
  }};
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    const payload = {{ s: {star_js} }};
    try {{
      if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
        payload.ci = A.ActUtil.getNewChangeSetId();
      }}
    }} catch (e) {{}}
    sock.addEventListener(cmd, onAck);
    sock.addEventListener(ev, onTeam);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_assist_js(count: int = 1, use: bool = True, wait_ms: int = 30000) -> str:
    """在同一页面会话内完成随机匹配并连续挑战：1_6 → 1_9 team → 1_8/1_10。"""
    join_cmd = json.dumps(CMD_RANDOM_JOIN)
    ev_join = json.dumps(EVENT_TEAM_CHANGED)
    fight_cmd = json.dumps(CMD_FIGHT)
    ev_fight = json.dumps(EVENT_FIGHT_RESULT)
    cost_map = json.dumps({str(k): int(v.get("costEnergy") or 0) for k, v in BOSS_PLANS.items()})
    return f"""(async () => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return {{ __error: 'SocketClient 未就绪' }};
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const joinCmd = {join_cmd};
  const evJoin = {ev_join};
  const fightCmd = {fight_cmd};
  const evFight = {ev_fight};
  const costMap = {cost_map};
  const cleanTeam = (t) => ({{
    id: t.id, m: t.m, s: t.s, isp: !!t.isp, mft: t.mft, bd: t.bd,
    tm: (t.tm || []).map((x) => ({{ ui: x.ui, nn: x.nn, isl: !!x.isl, d: x.d }})),
  }});
  const join = await new Promise((resolve) => {{
    let done = false, ack = null, result = null;
    const finish = (extra) => {{
      if (done) return; done = true;
      try {{ sock.removeEventListener(joinCmd, onAck); }} catch (e) {{}}
      try {{ sock.removeEventListener(evJoin, onTeam); }} catch (e) {{}}
      clearTimeout(timer); clearTimeout(ackTimer);
      resolve(Object.assign({{ ack, result }}, extra || {{}}));
    }};
    const onAck = (e) => {{
      ack = (e && e.params) ? e.params : e;
      if (ack && ack.r !== undefined && Number(ack.r) !== 1) ackTimer = setTimeout(() => finish({{ __ackError: true }}), 200);
    }};
    const onTeam = (e) => {{
      const p = (e && e.params) ? e.params : e;
      if (!p || p.team == null) return;
      result = p; finish();
    }};
    let timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
    let ackTimer = null;
    try {{
      const payload = {{ s: -1 }};
      try {{
        if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
          payload.ci = A.ActUtil.getNewChangeSetId();
        }}
      }} catch (e) {{}}
      sock.addEventListener(joinCmd, onAck);
      sock.addEventListener(evJoin, onTeam);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(joinCmd), joinCmd, payload);
    }} catch (err) {{ finish({{ __error: String(err && err.message || err) }}); }}
  }});
  const jres = join.result || {{}};
  if (!jres.team) return {{ join: {{ ack: join.ack, __timeout: !!join.__timeout, __error: join.__error || null }}, fights: [] }};
  const teamRaw = jres.team;
  const team = cleanTeam(teamRaw);
  const teamId = team.id;
  const planIndex = Number(team.m) || 0;
  const fights = [];
  for (let i = 0; i < {int(count)}; i++) {{
    if (i > 0) await wait(21000);
    const fr = await new Promise((resolve) => {{
      let done = false, ack = null, result = null;
      const finish = (extra) => {{
        if (done) return; done = true;
        try {{ sock.removeEventListener(fightCmd, onAck); }} catch (e) {{}}
        try {{ sock.removeEventListener(evFight, onResult); }} catch (e) {{}}
        clearTimeout(timer); clearTimeout(ackTimer);
        resolve(Object.assign({{ ack, result }}, extra || {{}}));
      }};
      const onAck = (e) => {{
        ack = (e && e.params) ? e.params : e;
        if (ack && ack.r !== undefined && Number(ack.r) !== 1) ackTimer = setTimeout(() => finish({{ __ackError: true }}), 200);
      }};
      const onResult = (e) => {{
        const p = (e && e.params) ? e.params : e;
        if (!p || p.id === undefined || String(p.id) !== String(teamId)) return;
        result = p; finish();
      }};
      let timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
      let ackTimer = null;
      try {{
        const payload = {{ id: teamId, use: {json.dumps(bool(use))} }};
        try {{
          if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
            payload.ci = A.ActUtil.getNewChangeSetId();
          }}
        }} catch (e) {{}}
        sock.addEventListener(fightCmd, onAck);
        sock.addEventListener(evFight, onResult);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(fightCmd), fightCmd, payload);
      }} catch (err) {{ finish({{ __error: String(err && err.message || err) }}); }}
    }});
    const raw = fr.result || fr.ack || null;
    const clean = raw && typeof raw === 'object' ? {{
      _cmd: raw._cmd, r: raw.r, id: raw.id, isw: raw.isw, isbe: raw.isbe,
      bd: raw.bd, tm: raw.tm, score: raw.score, energy: raw.energy,
      hasBr: raw.br != null,
    }} : raw;
    fights.push({{
      ack: fr.ack || null, result: clean,
      __timeout: !!fr.__timeout, __error: fr.__error || null, __ackError: !!fr.__ackError,
    }});
    if (fr.__timeout || fr.__error || fr.__ackError) break;
    if (clean && (clean.isw || clean.isbe || !clean.hasBr)) break;
  }}
  return {{ joinAck: join.ack || null, team, planIndex, costEnergy: Number(costMap[String(planIndex)] || 0), fights }};
}})()"""


def _classify_action(action_resp: Any) -> dict[str, Any]:
    wu = load_write_utils()
    if not isinstance(action_resp, dict):
        return {"ok": False, "error": "写响应不是对象", "ambiguous": False}
    multi = action_resp.get("multi")
    if isinstance(multi, list):
        if not multi:
            return {"ok": False, "error": "批量写响应为空", "ambiguous": False}
        statuses = [_classify_action(x) for x in multi]
        ok = all(bool(x.get("ok")) for x in statuses)
        ambiguous = any(bool(x.get("ambiguous")) for x in statuses)
        errors = [str(x.get("error")) for x in statuses if not x.get("ok") and x.get("error")]
        return {"ok": ok, "ambiguous": ambiguous and not ok, "error": "; ".join(errors) if not ok else ""}
    if action_resp.get("__error"):
        return {"ok": False, "error": str(action_resp["__error"]), "ambiguous": True, "kind": "error"}
    if action_resp.get("__timeout"):
        return {"ok": False, "error": "timeout", "ambiguous": True}
    candidate = None
    if action_resp.get("ack") is not None:
        candidate = action_resp.get("ack")
    if candidate is None and action_resp.get("result") is not None:
        candidate = action_resp.get("result")
    if candidate is None:
        candidate = action_resp
    if isinstance(candidate, dict):
        return wu.classify_write_resp(candidate, require_r=False, allow_r_zero=False)
    return {"ok": False, "error": "写响应缺少对象内容", "ambiguous": False}


def evaluate_outcome(op: str, plan: dict[str, Any], before: dict[str, Any], after: dict[str, Any],
                     action_resp: Any) -> dict[str, Any]:
    """根据写响应与写后回读状态判断结果和一致性（纯函数）。"""
    status = _classify_action(action_resp)
    out: dict[str, Any] = {
        "writeResponseOk": bool(status.get("ok")),
        "writeError": status.get("error") or None,
        "verified": False,
        "verifiedByReadback": False,
        "errors": [],
    }
    resp = action_resp if isinstance(action_resp, dict) else {}
    if op == "create-team":
        if status.get("ambiguous"):
            out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
            return out
        if not status.get("ok"):
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        team_id = None
        payload = resp.get("result") or resp.get("ack") or resp
        if isinstance(payload, dict):
            team_obj = payload.get("team") if isinstance(payload.get("team"), dict) else None
            if team_obj and team_obj.get("id") is not None:
                team_id = str(team_obj.get("id"))
        before_ids = {str(t.get("code")) for t in before.get("ownTeams") or []}
        after_ids = {str(t.get("code")) for t in after.get("ownTeams") or []}
        new_ids = after_ids - before_ids
        if team_id is None and len(after_ids) > len(before_ids):
            team_id = sorted(new_ids)[0] if new_ids else None
        if team_id is not None and team_id in after_ids and (not before_ids or team_id not in before_ids):
            out["teamId"] = team_id
            out["verified"] = True
            ticket_id = str(plan.get("ticketId"))
            before_n = int((before.get("tickets") or {}).get(ticket_id, 0) or 0)
            after_n = int((after.get("tickets") or {}).get(ticket_id, 0) or 0)
            if after_n > before_n:
                out["errors"].append(f"回读门票数量增加：{before_n}->{after_n}")
            elif after_n == before_n:
                out["errors"].append("回读门票数量未减少")
            if not out["errors"]:
                out["verifiedByReadback"] = True
        else:
            out["errors"].append("写后回读未发现新建队伍")
        return out

    if op == "fight":
        if status.get("ambiguous"):
            out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
            return out
        if not status.get("ok"):
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        result = resp.get("result") if isinstance(resp.get("result"), dict) else None
        ack = resp.get("ack") if isinstance(resp.get("ack"), dict) else None
        if result is None and ack is not None and ack.get("br") is not None:
            result = ack
        if result is None:
            out["errors"].append("写回包缺少 1_10 战斗结果")
            return out
        if result.get("isbe"):
            out["errors"].append("战斗结果返回错误 isbe")
            return out
        if result.get("br") is None:
            out["errors"].append("战斗结果缺少 br 战报")
            return out
        team_id = str(plan.get("teamId"))
        before_team = _find_team(before, team_id)
        after_team = _find_team(after, team_id)
        before_score = int(before.get("totalScore") or 0)
        after_score = int(after.get("totalScore") or 0)
        before_energy = int(before.get("energy") or 0)
        after_energy = int(after.get("energy") or 0)
        is_kill = bool(result.get("isw"))
        out["isKill"] = is_kill
        out["roundResult"] = {
            "isw": is_kill,
            "isbe": bool(result.get("isbe")),
            "score": result.get("score"),
            "energy": result.get("energy"),
        }
        team_plan = plan.get("team") if isinstance(plan.get("team"), dict) else {}
        cost_energy = int(plan.get("costEnergy") or team_plan.get("costEnergy") or 0)
        bonus_energy = int(team_plan.get("bonusEnergy") or 0) if is_kill else 0
        max_expected_energy = before_energy - cost_energy + bonus_energy
        if before_energy > 0 and after_energy > max_expected_energy:
            out["errors"].append(
                f"回读体力异常：{before_energy}->{after_energy}（消耗{cost_energy}，击杀返还{bonus_energy}）")
        if after_score < before_score:
            out["errors"].append(f"回读积分回退：{before_score}->{after_score}")
        if is_kill:
            if after_team is not None:
                out["errors"].append("战斗结果标记首领已击杀，但回读队伍仍存在")
                return out
            if after_score <= before_score:
                out["errors"].append("战斗结果标记首领已击杀，但回读总积分未增加")
                return out
            out["verified"] = not out["errors"]
            if out["verified"]:
                out["verifiedByReadback"] = True
            out["scoreBefore"] = before_score
            out["scoreAfter"] = after_score
        else:
            if after_team is None:
                # 可能被队友击杀：若积分增加则接受为回读确认。
                if after_score > before_score:
                    out["verified"] = True
                    out["verifiedByReadback"] = True
                    out["scoreBefore"] = before_score
                    out["scoreAfter"] = after_score
                else:
                    out["errors"].append("未击杀但回读队伍消失且积分未增加")
                return out
            if before_team is not None and after_team.get("damage", 0) <= before_team.get("damage", 0):
                out["errors"].append("未击杀但回读队伍累计伤害未增加")
                return out
            out["verified"] = not out["errors"]
            if out["verified"]:
                out["verifiedByReadback"] = True
        out["energyBefore"] = before_energy
        out["energyAfter"] = after_energy
        return out

    if op == "claim-score":
        if status.get("ambiguous"):
            out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
            return out
        if not status.get("ok"):
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        claimed_after = {int(r["serverId"]) for r in after.get("scoreRewards") or [] if r.get("claimed")}
        missing = [int(r["serverId"]) for r in plan.get("rewards") or [] if int(r["serverId"]) not in claimed_after]
        if missing:
            out["errors"].append(f"写后回读积分奖励未标记已领：{missing}")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = True
        out["claimedServerIds"] = [int(r["serverId"]) for r in plan.get("rewards") or []]
        return out

    if op == "assist":
        join_ack = resp.get("joinAck") if isinstance(resp, dict) else None
        join_status = _classify_action({"ack": join_ack})
        if not join_status.get("ok"):
            out["errors"].append(f"随机匹配失败：{join_status.get('error')}")
            return out
        team = resp.get("team") if isinstance(resp, dict) else None
        if not isinstance(team, dict) or not team.get("id"):
            out["errors"].append("随机匹配未返回队伍")
            return out
        fights = resp.get("fights") if isinstance(resp.get("fights"), list) else []
        if not fights:
            out["errors"].append("随机匹配后未产生战斗结果")
            return out
        team_id = str(team.get("id"))
        plan_index = int(team.get("m") or 0)
        plan_info = BOSS_PLANS.get(plan_index, {})
        max_hp = int(plan_info.get("maxHp") or 0)
        bd_before = team.get("bd") if isinstance(team.get("bd"), list) else []
        dmg_before = sum(max(0, _as_int(x, 0) or 0) for x in bd_before)
        own_uid = _as_int(before.get("userId"))
        round_results = []
        dmg_after = dmg_before
        my_total = 0
        killed = False
        valid = True
        for i, item in enumerate(fights):
            if not isinstance(item, dict):
                valid = False
                out["errors"].append(f"第 {i + 1} 场战斗结果不是对象")
                break
            if item.get("__timeout"):
                out["errors"].append(f"第 {i + 1} 场战斗等待结果超时，禁止自动重试")
                out["ambiguous"] = True
                valid = False
                break
            if item.get("__error"):
                out["errors"].append(f"第 {i + 1} 场战斗出错：{item.get('__error')}")
                valid = False
                break
            ack = item.get("ack") if isinstance(item.get("ack"), dict) else None
            st = _classify_action({"ack": ack})
            if not st.get("ok"):
                out["errors"].append(f"第 {i + 1} 场战斗写请求失败：{st.get('error')}")
                valid = False
                break
            res = item.get("result") if isinstance(item.get("result"), dict) else None
            if not res or res.get("isbe") or res.get("hasBr") is not True:
                out["errors"].append(f"第 {i + 1} 场战斗结果缺少有效战报")
                valid = False
                break
            bd_now = res.get("bd") if isinstance(res.get("bd"), list) else []
            dmg_now = sum(max(0, _as_int(x, 0) or 0) for x in bd_now)
            if dmg_now <= dmg_after:
                out["errors"].append(f"第 {i + 1} 场战斗累计伤害未增加：{dmg_after}->{dmg_now}")
                valid = False
                break
            my_delta = 0
            if own_uid is not None:
                for tm in res.get("tm") or []:
                    if isinstance(tm, dict) and _as_int(tm.get("ui")) == own_uid:
                        my_delta = _as_int(tm.get("d"), 0) or 0
                        break
            round_results.append({
                "isw": bool(res.get("isw")),
                "isbe": bool(res.get("isbe")),
                "damageAfter": dmg_now,
                "damageDelta": dmg_now - dmg_after,
                "myDamage": my_delta,
                "score": res.get("score"),
                "energy": res.get("energy"),
            })
            dmg_after = dmg_now
            my_total += max(0, my_delta)
            if res.get("isw"):
                killed = True
                break
        if not valid:
            return out
        out["teamId"] = team_id
        out["isKill"] = killed
        out["roundResults"] = round_results
        out["assist"] = {
            "planIndex": plan_index,
            "planName": plan_info.get("name"),
            "stars": _as_int(team.get("s"), 0) or 0,
            "maxHp": max_hp,
            "damageBefore": dmg_before,
            "damageAfter": dmg_after,
            "myDamage": my_total,
            "fightCount": len(round_results),
        }
        before_score = int(before.get("totalScore") or 0)
        after_score = int(after.get("totalScore") or 0)
        before_helper = int(before.get("helperScore") or 0)
        after_helper = int(after.get("helperScore") or 0)
        before_energy = int(before.get("energy") or 0)
        after_energy = int(after.get("energy") or 0)
        if killed:
            if after_score <= before_score and after_helper <= before_helper:
                out["errors"].append("战斗结果标记首领已击杀，但回读总积分/助战积分未增加")
                return out
            out["verified"] = True
            out["verifiedByReadback"] = True
        else:
            if after_energy >= before_energy and before_energy > 0:
                out["errors"].append(f"回读体力未减少：{before_energy}->{after_energy}")
                return out
            out["verified"] = True
            out["verifiedByReadback"] = True
        out["scoreBefore"] = before_score
        out["scoreAfter"] = after_score
        out["helperScoreBefore"] = before_helper
        out["helperScoreAfter"] = after_helper
        out["energyBefore"] = before_energy
        out["energyAfter"] = after_energy
        return out

    if op == "public-team":
        if status.get("ambiguous"):
            out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
            return out
        if not status.get("ok"):
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        after_team = _find_team(after, str(plan.get("teamId")))
        if after_team is None or not after_team.get("randomEnter"):
            out["errors"].append("写后回读队伍未处于公开匹配状态")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = True
        return out

    if op == "random-join":
        if status.get("ambiguous"):
            out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
            return out
        if not status.get("ok"):
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        result = resp.get("result") if isinstance(resp.get("result"), dict) else None
        before_ids = {str(t.get("code")) for t in before.get("ownTeams") or []}
        joined = None
        if result and isinstance(result.get("team"), dict):
            joined = result["team"]
        joined_id = str(joined.get("id")) if isinstance(joined, dict) and joined.get("id") is not None else None
        after_candidates = [t for t in after.get("ownTeams") or [] if str(t.get("code")) not in before_ids]
        if joined_id is None and len(after_candidates) == 1:
            joined_id = str(after_candidates[0].get("code"))
            out["verifiedByReadback"] = True
        if joined_id is None:
            out["errors"].append("写后回读未发现新加入的队伍")
            return out
        target = next((t for t in after.get("ownTeams") or [] if str(t.get("code")) == joined_id), None)
        if target is None:
            out["errors"].append(f"写后回读缺少队伍 {joined_id}")
            return out
        if target.get("meIsLeader"):
            out["errors"].append("随机匹配返回的队伍被判定为队长，状态异常")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = True
        out["teamId"] = joined_id
        return out

    if op in ("dismiss-team", "exit-team"):
        if status.get("ambiguous"):
            out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
            return out
        if not status.get("ok"):
            out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        team_id = str(plan.get("teamId"))
        still = _find_team(after, team_id)
        if still is not None:
            out["errors"].append("写后回读队伍仍存在")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = True
        return out

    out["errors"].append(f"不支持评估的操作：{op}")
    return out


def _print_info(state: dict[str, Any]) -> None:
    teams = state.get("ownTeams") or []
    print(
        f"龙庭巡礼：总积分 {state.get('totalScore')}，赛季等级 {state.get('seasonLevel')}，"
        f"体力 {state.get('energy')}/{MAX_ENERGY}，普通门票 {state.get('tickets', {}).get('3305', 0)}，"
        f"高级门票 {state.get('tickets', {}).get('3306', 0)}"
    )
    for t in teams:
        print(
            f"  队伍 {t.get('code')}：{t.get('planName') or '未知首领'} 剩余生命 {t.get('remainHp')}/"
            f"{t.get('maxHp')}，已挑战 {t.get('fightTimes')} 次，每次消耗 {t.get('costEnergy')} 体力，"
            f"队长={t.get('meIsLeader')}"
        )
    claimable = [r for r in state.get("scoreRewards") or [] if r.get("eligible")]
    if claimable:
        print("  可领取积分奖励：" + "；".join(
            f"{r['serverId']}档({r['threshold']}分·{r['desc']})" for r in claimable))
    else:
        print("  可领取积分奖励：无")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="龙庭巡礼标准接口包装（默认只读）")
    ap.add_argument("--op", choices=list(OPS), default="info")
    ap.add_argument("--ticket-id", type=int, default=3305, help="create-team 使用的门票道具 id（3305 普通 / 3306 高级）")
    ap.add_argument("--team-id", default="", help="目标队伍 code；默认取自己的队长队伍")
    ap.add_argument("--use-system-training", action="store_true", help="fight 时启用系统培训开关（官方 use 字段）")
    ap.add_argument("--index", default="all", help="claim-score 档位 serverId 1..13，或 all 领取全部可领档位")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--confirm-file", default="", help="挑战写前必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（0_0 回包或含 info/response 字段）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=20000, help="状态/回包等待毫秒数")
    ap.add_argument("--count", type=int, default=1, help="assist 单次会话内连续挑战次数（1-20）")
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
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-longtingxunli/1",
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
            if isinstance(raw_state, dict) and isinstance(raw_state.get("response"), dict):
                raw_state = raw_state["response"]
            state = parse_info_response(raw_state)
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
                raise RuntimeError(f"读取龙庭巡礼状态失败：{raw_state!r}")
            state = parse_info_response(raw_state)

        result["stateBefore"] = state
        plan = build_plan(
            args.op, state, ticket_id=args.ticket_id, team_id=args.team_id or None,
            use_system_training=args.use_system_training, index=args.index,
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
            if args.op == "claim-score":
                result["summary"] = {"wouldWrite": True, "requests": plan.get("requests")}
            else:
                result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            req = plan["request"]
            result["payload"] = req.get("payload")
            t0 = time.time()
            write_eval_error = None
            try:
                if args.op == "fight":
                    resp = client.eval(build_fight_js(req["payload"]["id"], bool(req["payload"]["use"]), args.wait_ms))
                elif args.op == "assist":
                    cnt = max(1, min(20, int(args.count)))
                    resp = client.eval(build_assist_js(cnt, bool(args.use_system_training), args.wait_ms))
                elif args.op == "random-join":
                    resp = client.eval(build_random_join_js(int(req["payload"].get("s", -1)), args.wait_ms))
                elif args.op == "claim-score":
                    responses = []
                    for sub in plan.get("requests") or []:
                        responses.append(client.eval(build_action_js(sub["cmd"], sub["payload"], args.wait_ms)))
                        if len(plan.get("requests") or []) > 1:
                            time.sleep(0.5)
                    resp = responses[0] if len(responses) == 1 else {"multi": responses}
                else:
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
            wu_status = _classify_action(resp)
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
                for key in ("teamId", "isKill", "roundResult", "scoreBefore", "scoreAfter",
                            "energyBefore", "energyAfter", "claimedServerIds"):
                    if key in outcome:
                        result[key] = outcome[key]
                for err in outcome["errors"]:
                    result["errors"].append(err)
                result["applied"] = bool(
                    result.get("applied") or outcome["writeResponseOk"] or outcome["verifiedByReadback"]
                )
                if outcome["verifiedByReadback"]:
                    result["ambiguousConfirmedWrite"] = 1
                result["ok"] = bool(outcome["verified"] and not result["errors"])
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
        if args.op == "claim-score":
            print(f"预览请求：{json.dumps((result.get('plan') or {}).get('requests'), ensure_ascii=False)}")
        else:
            print(f"预览请求：{result['command']} {json.dumps((result.get('plan') or {}).get('request', {}).get('payload'), ensure_ascii=False)}")
    else:
        print(f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
              f"isKill={result.get('isKill')} score={result.get('scoreBefore')}->{result.get('scoreAfter')} "
              f"errors={result.get('errors')}")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
