#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""神裁探秘（seasonpves4）标准接口包装。

协议：`1008_20261231_sp0` 状态、`sp1` 挑战、`sp2` 领取挂机收益、`sp3` 每周快速领取。
官方配置 5 座塔各 80 层，按日期分批开放；当前阵型需全部为灵初时代。
默认只读：`info` 查询状态，`challenge/claim-hangup/quick-gain` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写前重读状态、写后回读 `sp0` 校验。
`challenge --count N` 在同一页面会话内按当前生效阵型连续推进 N 层，失败时同阵最多重试 10 次；
不修改阵型，结果 JSON 只写仓库外。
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
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-seasonpves4.json")

CMD_INFO = "1008_20261231_sp0"
CMD_FIGHT = "1008_20261231_sp1"
CMD_CLAIM_HANGUP = "1008_20261231_sp2"
CMD_QUICK_GAIN = "1008_20261231_sp3"
COMMANDS = {
    "info": CMD_INFO,
    "claim-hangup": CMD_CLAIM_HANGUP,
    "quick-gain": CMD_QUICK_GAIN,
    "challenge": CMD_FIGHT,
}
OPS = tuple(COMMANDS)

TOWER_NAMES = ("秩序之塔", "命运之塔", "次元之塔", "终湮之塔", "希望之塔")
TOWER_COUNT = len(TOWER_NAMES)
FLOORS_PER_TOWER = 80
CHECKPOINT_INTERVAL = 10
HANGUP_MAX_SECONDS = 345600
QUICK_HOURS = 8
QUICK_WEEKLY_LIMIT = 3
HELP_REQUEST_WEEKLY_LIMIT = 3
SAME_LINEUP_MAX_ATTEMPTS = 10
CST = dt.timezone(dt.timedelta(hours=8))

# 官方 `SPVES4Config.BOSS_PLAN` 的每塔开放批次（最后层号, 开放日期 YYYYMMDD）。
TOWER_OPEN_SCHEDULE: dict[int, tuple[tuple[int, str], ...]] = {
    0: ((60, "20261231"), (80, "20270108")),
    1: ((40, "20261231"), (60, "20270108"), (80, "20270115")),
    2: ((20, "20270108"), (40, "20270115"), (60, "20270122"), (80, "20270129")),
    3: ((20, "20270115"), (40, "20270122"), (60, "20270129"), (80, "20270205")),
    4: ((20, "20270122"), (40, "20270129"), (80, "20270205")),
}

# 官方 `SPVES4Client.errorMap`。
ERROR_MESSAGES: dict[int, str] = {
    -1: "当前没有可领取的挂机收益",
    -2: "奖励发放失败，请核对奖励记录",
    -3: "请求参数有误，请重新打开活动",
    -4: "当前关卡尚未开放",
    -5: "战斗服务失败，请稍后重试",
    -6: "当前关卡不可跳过录像",
    -7: "出战阵容中有非灵初精灵",
    -8: "当前关卡或求助已变化，请刷新后重试",
    -9: "双方联盟不一致，无法协助",
    -10: "本周次数不足",
    -11: "尚未满足该关卡的协助或领奖条件",
    -12: "活动当前未开放",
    -13: "你已经发布过这个请求",
    -14: "协助正在处理中，请稍后查看结果",
    -15: "不在联盟",
}


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_spves4", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_spves4", path)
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


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    return default


def server_date_str(server_now_ms: int) -> str | None:
    """把服务器毫秒时间戳转为北京时间 YYYYMMDD。"""
    if not server_now_ms or server_now_ms <= 0:
        return None
    return dt.datetime.fromtimestamp(server_now_ms / 1000, tz=CST).strftime("%Y%m%d")


def open_floor_for_tower(tower_id: int, date_str: str | None) -> int:
    """按官方开放批次返回指定塔在该日期已开放的层数。"""
    if date_str is None or tower_id not in TOWER_OPEN_SCHEDULE:
        return 0
    opened = 0
    for last_floor, open_date in TOWER_OPEN_SCHEDULE[tower_id]:
        if date_str >= open_date:
            opened = last_floor
        else:
            break
    return opened


def next_unlock_date(tower_id: int, floor: int) -> str | None:
    """返回该塔下一批层数的开放日期（无则 None）。"""
    for last_floor, open_date in TOWER_OPEN_SCHEDULE.get(tower_id, ()):
        if last_floor > floor:
            return open_date
    return None


def _parse_formation(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        pets_raw = raw.get("pets")
        all_lingchu = raw.get("allLingChu")
    elif isinstance(raw, list):
        pets_raw = raw
        all_lingchu = None
    else:
        return None
    if not isinstance(pets_raw, list) or not pets_raw:
        return None
    pets: list[dict[str, Any]] = []
    for item in pets_raw:
        if not isinstance(item, dict):
            return None
        race_id = _as_int(item.get("raceId"))
        if race_id is None or race_id <= 0:
            return None
        is_lingchu = item.get("isLingChu")
        if not isinstance(is_lingchu, bool):
            return None
        pets.append({
            "id": _as_int(item.get("id")),
            "raceId": race_id,
            "name": item.get("name") if isinstance(item.get("name"), str) else "",
            "isLingChu": is_lingchu,
            "level": _as_int(item.get("level"), 0) or 0,
        })
    computed = all(p["isLingChu"] for p in pets)
    if all_lingchu is not None and bool(all_lingchu) != computed:
        all_lingchu = computed
    return {"allLingChu": computed, "pets": pets}


def parse_info_response(resp: Any) -> dict[str, Any]:
    """把 `1008_20261231_sp0` 回包（或状态包装）解析为结构化状态（纯函数）。"""
    wu = load_write_utils()
    if not isinstance(resp, dict):
        raise RuntimeError("读取神裁探秘状态失败：回包不是对象")
    wrap: dict[str, Any] = resp
    info_resp = resp.get("info") if isinstance(resp.get("info"), dict) else resp
    status = wu.classify_write_resp(info_resp, require_r=True, allow_r_zero=False)
    if not status["ok"]:
        raise RuntimeError(f"读取神裁探秘状态失败：{status['error']}")

    floors_raw = info_resp.get("f")
    if not isinstance(floors_raw, list) or len(floors_raw) < TOWER_COUNT:
        raise RuntimeError("读取神裁探秘状态失败：f 不是 5 塔进度数组")
    floors: list[int] = []
    for i in range(TOWER_COUNT):
        value = floors_raw[i]
        parsed = _as_int(value)
        if parsed is None or parsed < 0 or parsed > FLOORS_PER_TOWER:
            raise RuntimeError(f"读取神裁探秘状态失败：f[{i}] 非法")
        floors.append(parsed)

    server_now = _as_int(wrap.get("serverNow"), 0) or 0
    date_str = server_date_str(server_now)
    open_floors = [open_floor_for_tower(i, date_str) for i in range(TOWER_COUNT)]

    coins = _as_int(info_resp.get("sc"), 0) or 0
    hangup_minutes = _as_int(info_resp.get("mt"), 0) or 0
    quick_remaining = _as_int(info_resp.get("ql"), 0) or 0
    request_remaining = _as_int(info_resp.get("rl"), 0) or 0
    help_remaining = _as_int(info_resp.get("hl"), 0) or 0
    help_available = _as_int(info_resp.get("hc"), 0) or 0
    if min(coins, hangup_minutes, quick_remaining, request_remaining, help_remaining, help_available) < 0:
        raise RuntimeError("读取神裁探秘状态失败：计数字段为负数")

    towers: list[dict[str, Any]] = []
    for i in range(TOWER_COUNT):
        floor = floors[i]
        opened = open_floors[i]
        next_floor = floor + 1 if floor < opened else None
        towers.append({
            "towerId": i,
            "name": TOWER_NAMES[i],
            "floor": floor,
            "openFloor": opened,
            "nextFloor": next_floor,
            "remainingFloors": max(0, opened - floor),
            "nextUnlockDate": next_unlock_date(i, opened),
            "allFloorsPassed": floor >= FLOORS_PER_TOWER,
        })

    formation = _parse_formation(wrap.get("formation"))
    userId = _as_int(wrap.get("userId"))
    raw_user_id = info_resp.get("_userId")
    if userId is None and raw_user_id is not None:
        userId = _as_int(raw_user_id)

    return {
        "open": True,
        "seasonLevel": _as_int(info_resp.get("lv"), 0) or 0,
        "floors": floors,
        "towers": towers,
        "totalCleared": sum(floors),
        "totalOpenFloor": sum(open_floors),
        "remainingOpenFloors": sum(max(0, open_floors[i] - floors[i]) for i in range(TOWER_COUNT)),
        "coins": coins,
        "hangupMinutes": hangup_minutes,
        "hangupSeconds": hangup_minutes * 60,
        "quickWeeklyRemaining": quick_remaining,
        "quickWeeklyLimit": QUICK_WEEKLY_LIMIT,
        "quickHours": QUICK_HOURS,
        "requestRemaining": request_remaining,
        "helpRemaining": help_remaining,
        "helpAvailableCount": help_available,
        "hasAssistReward": _as_bool(info_resp.get("ar")),
        "titleClaimed": _as_bool(info_resp.get("tc")),
        "lastSettleTime": _as_int(info_resp.get("t"), 0) or 0,
        "serverDate": date_str,
        "serverNow": server_now,
        "formation": formation,
        "userId": userId,
    }


def build_plan(op: str, state: dict[str, Any], *, tower: int | None = None,
               use_system_training: bool = False) -> dict[str, Any]:
    """生成只读计划或写请求描述（纯函数）。"""
    plan: dict[str, Any] = {"op": op, "kind": "info", "allowed": True, "blockedReasons": [], "request": None}
    if op == "info":
        return plan

    if op == "claim-hangup":
        plan["kind"] = "claim-hangup"
        coins = int(state.get("coins") or 0)
        plan["coinsBefore"] = coins
        if coins <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("当前没有可领取的挂机收益")
            return plan
        plan["request"] = {"cmd": CMD_CLAIM_HANGUP, "payload": {}, "generatesCi": True}
        return plan

    if op == "quick-gain":
        plan["kind"] = "quick-gain"
        remaining = int(state.get("quickWeeklyRemaining") or 0)
        plan["quickWeeklyRemainingBefore"] = remaining
        plan["quickHours"] = QUICK_HOURS
        if remaining <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("本周快速领取次数不足")
            return plan
        if int(state.get("coins") or 0) > 0:
            plan["warnings"] = ["存在未领取挂机收益，建议先执行 claim-hangup 避免被快速领取覆盖"]
        plan["request"] = {"cmd": CMD_QUICK_GAIN, "payload": {}, "generatesCi": True}
        return plan

    if op == "challenge":
        plan["kind"] = "challenge"
        towers = state.get("towers")
        if not isinstance(towers, list) or len(towers) != TOWER_COUNT:
            plan["allowed"] = False
            plan["blockedReasons"].append("状态缺少完整 5 塔进度")
            return plan
        if tower is None:
            selected = next((t for t in towers if t.get("nextFloor") is not None), None)
            if selected is None:
                plan["allowed"] = False
                plan["blockedReasons"].append("当前没有可挑战的已开放层数")
                return plan
        else:
            if isinstance(tower, bool) or not isinstance(tower, int) or tower < 0 or tower >= TOWER_COUNT:
                plan["allowed"] = False
                plan["blockedReasons"].append(f"无效的塔编号：{tower}（有效范围 0..{TOWER_COUNT - 1}）")
                return plan
            selected = towers[tower]
        tower_id = int(selected["towerId"])
        floor = int(selected.get("floor") or 0)
        open_floor = int(selected.get("openFloor") or 0)
        if floor >= FLOORS_PER_TOWER:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"{selected['name']}已通关全部 {FLOORS_PER_TOWER} 层")
            return plan
        if floor >= open_floor:
            if open_floor <= 0:
                unlock = next_unlock_date(tower_id, 0)
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"{selected['name']}尚未开放" + (f"（{unlock} 开放）" if unlock else ""))
            else:
                unlock = next_unlock_date(tower_id, open_floor)
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"{selected['name']}当前已通关全部已开放层数（{open_floor} 层）"
                    + (f"，更多层数将于 {unlock} 开放" if unlock else ""))
            return plan
        formation = state.get("formation")
        if not isinstance(formation, dict) or not formation.get("pets"):
            plan["allowed"] = False
            plan["blockedReasons"].append("当前阵型信息不可用，无法确认全部为灵初时代")
            return plan
        if not formation.get("allLingChu"):
            plan["allowed"] = False
            plan["blockedReasons"].append("当前阵型存在非灵初时代精灵，神裁探秘仅允许灵初时代精灵出战")
            return plan
        target_floor = floor + 1
        plan["towerId"] = tower_id
        plan["towerName"] = selected["name"]
        plan["floorBefore"] = floor
        plan["targetFloor"] = target_floor
        plan["useSystemTraining"] = bool(use_system_training)
        plan["request"] = {
            "cmd": CMD_FIGHT,
            "payload": {
                "use": bool(use_system_training),
                "sweep": False,
                "ti": tower_id + 1,
            },
            "generatesCi": True,
        }
        return plan

    plan["allowed"] = False
    plan["blockedReasons"].append(f"不支持的操作：{op}")
    return plan


def build_state_js(wait_ms: int = 20000) -> str:
    """读取神裁探秘状态与当前阵型时代（只读）。"""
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
  const timer = setTimeout(() => finish({{ __timeout: true }}), {int(wait_ms)});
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
  const out = {{ info, formation: null, userId: null, serverNow: 0 }};
  try {{
    out.serverNow = (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function')
      ? Number(A.DateUtil.getServerTimeInMS()) : Date.now();
  }} catch (e) {{ out.serverNow = Date.now(); }}
  try {{ out.userId = Number(A.UserInfo && A.UserInfo.userId) || null; }} catch (e) {{}}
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
          return {{
            id: Number(p && p.id) || 0,
            raceId,
            name,
            isLingChu,
            level: Number(p && p.level) || 0
          }};
        }});
        if (pets.some((p) => p.isLingChu !== null)) {{
          out.formation = pets.map((p) => Object.assign({{}}, p, {{
            isLingChu: p.isLingChu === null ? false : p.isLingChu
          }}));
          break;
        }}
      }}
    }} catch (e) {{}}
    await new Promise((r) => setTimeout(r, 300));
  }}
  return out;
}})"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 30000) -> str:
    """发送单个写命令（自动嵌入 ActUtil.getNewChangeSetId() 生成的 ci）并等待同命令回包。"""
    cmd_js = json.dumps(cmd)
    base_payload = dict(payload)
    base_payload.pop("ci", None)
    payload_js = json.dumps(base_payload, ensure_ascii=False)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  let ci = null;
  try {{
    const act = A.ActUtil;
    if (!act || typeof act.getNewChangeSetId !== 'function') throw new Error('ActUtil.getNewChangeSetId 不可用');
    ci = act.getNewChangeSetId();
  }} catch (err) {{
    resolve({{ __error: '生成 ci 失败：' + String(err && err.message || err) }});
    return;
  }}
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    const body = (v && typeof v === 'object') ? Object.assign({{}}, v) : {{ __raw: v }};
    body.__sentCi = ci;
    body.__payload = Object.assign({{}}, {payload_js}, {{ ci: ci }});
    resolve(body);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {int(wait_ms)});
  try {{
    const payload = Object.assign({{}}, {payload_js}, {{ ci: ci }});
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def _classify_action(action_resp: Any) -> dict[str, Any]:
    wu = load_write_utils()
    if not isinstance(action_resp, dict):
        return {"ok": False, "error": "写响应不是对象", "ambiguous": False, "definiteFail": False}
    if action_resp.get("__error"):
        return {"ok": False, "error": str(action_resp["__error"]), "ambiguous": False, "definiteFail": False}
    if action_resp.get("__timeout"):
        return {"ok": False, "error": "timeout", "ambiguous": True, "definiteFail": False}
    status = wu.classify_write_resp(action_resp, require_r=True, allow_r_zero=False)
    if not status.get("ok"):
        raw_r = action_resp.get("r")
        code = _as_int(raw_r)
        if code is not None and code in ERROR_MESSAGES:
            status = dict(status)
            status["error"] = f"{status.get('error')}（{ERROR_MESSAGES[code]}）"
    return status


def _challenge_win(resp: dict[str, Any]) -> bool | None:
    if "win" in resp:
        value = resp.get("win")
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
    br = resp.get("br")
    if isinstance(br, dict) and "win" in br:
        value = br.get("win")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value) == 0
        if isinstance(value, bool):
            return value
    return None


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
    if status.get("ambiguous"):
        out["errors"].append(f"写请求响应不确定（{status.get('error')}）；禁止自动重试")
        return out
    if not status.get("ok"):
        out["errors"].append(f"写请求失败：{status.get('error')}")
        return out

    if op == "claim-hangup":
        before_coins = int(before.get("coins") or 0)
        after_coins = int(after.get("coins") or 0)
        out["coinsBefore"] = before_coins
        out["coinsAfter"] = after_coins
        if after_coins != 0:
            out["errors"].append(f"写后回读挂机币未清零：{before_coins}->{after_coins}")
            return out
        if int(after.get("hangupMinutes") or 0) > int(before.get("hangupMinutes") or 0):
            out["errors"].append("写后回读有效挂机分钟数增加")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = True
        return out

    if op == "quick-gain":
        before_q = int(before.get("quickWeeklyRemaining") or 0)
        after_q = int(after.get("quickWeeklyRemaining") or 0)
        out["quickWeeklyRemainingBefore"] = before_q
        out["quickWeeklyRemainingAfter"] = after_q
        if after_q != before_q - 1:
            out["errors"].append(f"写后回读本周快速领取次数未减 1：{before_q}->{after_q}")
            return out
        if int(after.get("coins") or 0) != 0:
            out["errors"].append(f"写后回读挂机币未清零：{after.get('coins')}")
            return out
        out["verified"] = True
        out["verifiedByReadback"] = True
        return out

    if op == "challenge":
        tower_id = int(plan.get("towerId"))
        tile_name = str(plan.get("towerName") or TOWER_NAMES[tower_id])
        floor_before = int(before["floors"][tower_id])
        floor_after = int(after["floors"][tower_id])
        target_floor = int(plan.get("targetFloor") or (floor_before + 1))
        win = _challenge_win(resp)
        out.update({
            "towerId": tower_id,
            "towerName": tile_name,
            "floorBefore": floor_before,
            "floorAfter": floor_after,
            "targetFloor": target_floor,
            "win": win,
            "advanced": floor_after > floor_before,
        })
        if win is None:
            out["errors"].append("战斗回包缺少 win/br 胜负标记")
            return out
        if win and floor_after != floor_before + 1:
            out["errors"].append(f"战斗标记胜利但回读层数未推进：{floor_before}->{floor_after}")
            return out
        if not win and floor_after > floor_before:
            out["win"] = True
            out["verifiedByReadback"] = True
        out["verified"] = True
        return out

    out["errors"].append(f"不支持评估的操作：{op}")
    return out


def _compact_response(resp: Any) -> dict[str, Any]:
    """保留回包标量字段与战报胜负，不把完整 br 战报写入结果。"""
    if not isinstance(resp, dict):
        return {"__raw": resp}
    out = {k: v for k, v in resp.items() if k != "br"}
    br = resp.get("br")
    if isinstance(br, dict):
        out["brSummary"] = {"win": br.get("win")}
        out["brPresent"] = True
    return out


def _print_info(state: dict[str, Any]) -> None:
    print(
        f"神裁探秘：神裁等级 {state.get('seasonLevel')}，可领挂机 {state.get('coins')} "
        f"（{state.get('hangupMinutes')} 分钟），本周快速领取剩余 "
        f"{state.get('quickWeeklyRemaining')}/{QUICK_WEEKLY_LIMIT} 次，"
        f"本周求助剩余 {state.get('requestRemaining')} 次，活动日期 {state.get('serverDate') or '未知'}"
    )
    for t in state.get("towers") or []:
        next_text = f"下一层 {t['nextFloor']}" if t.get("nextFloor") is not None else "暂无可挑战层"
        print(f"  {t['name']}：{t['floor']}/{t['openFloor']} 层，{next_text}")
    remaining = state.get("remainingOpenFloors")
    if remaining:
        print(f"  今日可推进层数：{remaining} 层")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="神裁探秘标准接口包装（默认只读）")
    ap.add_argument("--op", choices=list(OPS), default="info")
    ap.add_argument("--tower", type=int, default=None, help="塔编号 0..4：0 秩序/1 命运/2 次元/3 终湮/4 希望；默认取首个未完成塔")
    ap.add_argument("--count", type=int, default=1,
                    help="challenge 连续推进层数；quick-gain 连续快速领取次数（1-20）")
    ap.add_argument("--max-fail-attempts", type=int, default=SAME_LINEUP_MAX_ATTEMPTS,
                    help="challenge 同一层同阵最多尝试次数（默认 10）")
    ap.add_argument("--use-system-training", action="store_true", help="challenge 启用官方 use 系统培训开关")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（sp0 回包或含 info/formation/serverNow 字段）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="使用无头浏览器（可能切换登录会话）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=20000, help="状态/回包等待毫秒数")
    return ap


def _read_live_state(client: Any, wait_ms: int) -> dict[str, Any]:
    raw = client.eval(build_state_js(wait_ms))
    if not isinstance(raw, dict) or raw.get("__error") or raw.get("__timeout"):
        raise RuntimeError(f"读取神裁探秘状态失败：{raw!r}")
    return parse_info_response(raw)


def _record_action(result: dict[str, Any], resp: Any, status: dict[str, Any]) -> None:
    result["writeAttempted"] = int(result.get("writeAttempted") or 0) + 1
    if status.get("ok"):
        result["writeOk"] = int(result.get("writeOk") or 0) + 1
    elif status.get("ambiguous"):
        result["ambiguousWrite"] = int(result.get("ambiguousWrite") or 0) + 1
    result["writeResponse"] = _compact_response(resp)


def _write_and_verify(client: Any, result: dict[str, Any], op: str, plan: dict[str, Any],
                      before: dict[str, Any], args: argparse.Namespace) -> tuple[Any, dict[str, Any] | None, dict[str, Any]]:
    req = plan["request"]
    wait_ms = max(int(args.wait_ms), 30000) if op == "challenge" else int(args.wait_ms)
    t0 = time.time()
    resp = client.eval(build_action_js(req["cmd"], req["payload"], wait_ms))
    elapsed = round(time.time() - t0, 2)
    status = _classify_action(resp)
    _record_action(result, resp, status)
    after = None
    outcome = evaluate_outcome(op, plan, before, before, resp)
    if status.get("ok"):
        t0 = time.time()
        after = _read_live_state(client, args.wait_ms)
        elapsed = round((elapsed + time.time() - t0), 2)
        outcome = evaluate_outcome(op, plan, before, after, resp)
        result["stateAfter"] = after
    outcome["elapsedSec"] = elapsed
    return resp, after, outcome


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    wu = load_write_utils()
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，--apply 已忽略。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.count < 1 or args.count > 20:
        print("错误：--count 必须在 1..20 之间", file=sys.stderr)
        return 2
    if args.max_fail_attempts < 1 or args.max_fail_attempts > 100:
        print("错误：--max-fail-attempts 必须在 1..100 之间", file=sys.stderr)
        return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-seasonpves4/1",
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
            client.__enter__()
            timings["connectSec"] = round(time.time() - t0, 2)
            t0 = time.time()
            state = _read_live_state(client, args.wait_ms)
            timings["stateBeforeSec"] = round(time.time() - t0, 2)

        result["stateBefore"] = state
        plan = build_plan(
            args.op, state, tower=args.tower, use_system_training=bool(args.use_system_training),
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
            if args.op in ("claim-hangup", "quick-gain"):
                current = state
                iterations: list[dict[str, Any]] = []
                max_iters = 1 if args.op == "claim-hangup" else int(args.count)
                for idx in range(max_iters):
                    cur_plan = build_plan(args.op, current)
                    if not cur_plan.get("allowed"):
                        if idx == 0:
                            result["blocked"] = True
                            result["ok"] = True
                            result["summary"] = {"blockedReasons": cur_plan.get("blockedReasons") or []}
                            break
                        result["stopReason"] = "；".join(cur_plan.get("blockedReasons") or [])
                        break
                    result["plan"] = cur_plan
                    before = current
                    resp, after, outcome = _write_and_verify(client, result, args.op, cur_plan, before, args)
                    entry = {
                        "index": idx,
                        "ok": bool(outcome.get("verified") and not outcome.get("errors")),
                        "win": None,
                        "elapsedSec": outcome.get("elapsedSec"),
                    }
                    for key in ("coinsBefore", "coinsAfter", "quickWeeklyRemainingBefore",
                                "quickWeeklyRemainingAfter"):
                        if key in outcome:
                            entry[key] = outcome[key]
                    entry["errors"] = list(outcome.get("errors") or [])
                    iterations.append(entry)
                    result["errors"].extend(entry["errors"])
                    if result["errors"] or after is None:
                        result["verified"] = False
                        break
                    current = after
                    result["verified"] = bool(outcome.get("verified"))
                    result["applied"] = True
                    if args.op == "claim-hangup":
                        break
                    if idx + 1 < max_iters and int(current.get("quickWeeklyRemaining") or 0) <= 0:
                        result["stopReason"] = "本周快速领取次数已用完"
                        break
                result["iterations"] = iterations
                if result.get("blocked"):
                    pass
                elif result["errors"]:
                    result["ok"] = False
                else:
                    result["ok"] = bool(result.get("applied") and result.get("verified", True))
                if result.get("applied"):
                    result["summary"] = {
                        "applied": True,
                        "iterations": iterations,
                        "stateAfter": current,
                    }
            elif args.op == "challenge":
                current = state
                cleared: list[dict[str, Any]] = []
                attempts_log: list[dict[str, Any]] = []
                failed_floor = None
                stop_reason = None
                result["verified"] = True
                max_floors = int(args.count)
                max_attempts = int(args.max_fail_attempts)
                while len(cleared) < max_floors:
                    cur_plan = build_plan(
                        "challenge", current, tower=args.tower,
                        use_system_training=bool(args.use_system_training),
                    )
                    if not cur_plan.get("allowed"):
                        if not cleared and not attempts_log:
                            result["blocked"] = True
                            result["ok"] = True
                            result["summary"] = {"blockedReasons": cur_plan.get("blockedReasons") or []}
                        else:
                            stop_reason = "；".join(cur_plan.get("blockedReasons") or [])
                        break
                    result["plan"] = cur_plan
                    tower_id = int(cur_plan["towerId"])
                    target_floor = int(cur_plan["targetFloor"])
                    before = current
                    floor_cleared = False
                    for attempt in range(1, max_attempts + 1):
                        resp, after, outcome = _write_and_verify(
                            client, result, "challenge", cur_plan, before, args,
                        )
                        entry = {
                            "towerId": tower_id,
                            "towerName": cur_plan["towerName"],
                            "floor": target_floor,
                            "attempt": attempt,
                            "ok": bool(outcome.get("verified") and not outcome.get("errors")),
                            "win": outcome.get("win"),
                            "floorBefore": before["floors"][tower_id],
                            "floorAfter": after["floors"][tower_id] if after is not None else None,
                            "elapsedSec": outcome.get("elapsedSec"),
                            "errors": list(outcome.get("errors") or []),
                        }
                        attempts_log.append(entry)
                        result["errors"].extend(entry["errors"])
                        if entry["errors"]:
                            result["verified"] = False
                            if isinstance(resp, dict) and resp.get("br") is not None:
                                result["lastFailureResponse"] = resp
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层执行异常"
                            break
                        if after is None:
                            result["verified"] = False
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层写后回读失败"
                            break
                        result["applied"] = True
                        if entry["win"] and entry["floorAfter"] > entry["floorBefore"]:
                            cleared.append({
                                "towerId": tower_id,
                                "towerName": cur_plan["towerName"],
                                "floor": target_floor,
                                "attempts": attempt,
                                "elapsedSec": entry["elapsedSec"],
                            })
                            current = after
                            floor_cleared = True
                            print(
                                f"[{dt.datetime.now().strftime('%H:%M:%S')}] 通关 {cur_plan['towerName']} "
                                f"第{target_floor}层（第{attempt}次，耗时 {entry['elapsedSec']}s，"
                                f"当前进度 {after['floors'][tower_id]}/{after['towers'][tower_id]['openFloor']}）",
                                flush=True,
                            )
                            break
                        if entry["win"]:
                            result["verified"] = False
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层层数未推进"
                            break
                        print(
                            f"[{dt.datetime.now().strftime('%H:%M:%S')}] 失败 {cur_plan['towerName']} "
                            f"第{target_floor}层 第{attempt}/{max_attempts}次（耗时 {entry['elapsedSec']}s）",
                            flush=True,
                        )
                        current = after
                        if isinstance(resp, dict) and resp.get("br") is not None:
                            result["lastFailureResponse"] = resp
                    if result["errors"] or not floor_cleared:
                        if not result["errors"] and not floor_cleared:
                            failed_floor = {
                                "towerId": tower_id,
                                "towerName": cur_plan["towerName"],
                                "floor": target_floor,
                                "attempts": max_attempts,
                            }
                            result["errors"].append(
                                f"{cur_plan['towerName']}第{target_floor}层同阵连续 {max_attempts} 次挑战失败，"
                                "已停止自动重试；需换阵或补强后再挑战"
                            )
                        break
                result["clearedFloors"] = cleared
                result["clearedCount"] = len(cleared)
                result["attempts"] = attempts_log
                result["attemptCount"] = len(attempts_log)
                result["floorsBefore"] = state["floors"]
                result["floorsAfter"] = current["floors"]
                result["stateAfter"] = current
                if failed_floor:
                    result["failedFloor"] = failed_floor
                if stop_reason:
                    result["stopReason"] = stop_reason
                if result.get("blocked"):
                    pass
                elif result["errors"]:
                    result["ok"] = False
                else:
                    result["ok"] = bool(result.get("applied") or not cleared)
                result["summary"] = {
                    "applied": bool(result.get("applied")),
                    "clearedCount": len(cleared),
                    "clearedFloors": cleared,
                    "attemptCount": len(attempts_log),
                    "floorsAfter": current["floors"],
                    "stopReason": stop_reason,
                }
            else:
                raise RuntimeError(f"不支持的写操作：{args.op}")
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
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif not args.apply:
        req = (result.get("plan") or {}).get("request") or {}
        payload = dict(req.get("payload") or {})
        if req.get("generatesCi"):
            payload["ci"] = "<ActUtil.getNewChangeSetId()>"
        print(f"预览请求：{result.get('command')} {json.dumps(payload, ensure_ascii=False)}")
    else:
        summary = result.get("summary") or {}
        if args.op == "challenge":
            print(
                f"执行结果：ok={result.get('ok')} 通关 {summary.get('clearedCount', 0)} 层，"
                f"尝试 {summary.get('attemptCount', 0)} 次，层数 {result.get('floorsBefore')}->{result.get('floorsAfter')} "
                f"耗时 {result['timings'].get('totalSec')}s errors={result.get('errors')}"
            )
        else:
            print(
                f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
                f"耗时 {result['timings'].get('totalSec')}s errors={result.get('errors')}"
            )
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
