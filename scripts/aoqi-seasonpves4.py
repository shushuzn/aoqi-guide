#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""神裁探秘（seasonpves4）标准接口包装。

协议：`1008_20261231_sp0` 状态、`sp1` 挑战、`sp2` 领取挂机收益、`sp3` 每周快速领取、
`sp4` 发起求助、`sp5` 盟友求助列表、`sp6` 协助盟友、`sp7` 协助记录、`sp9` 领取协助奖励、
`sp10` 联盟本塔进度。
官方配置 5 座塔各 80 层，按日期分批开放；当前阵型需全部为灵初时代。
默认只读：`info/help-list/assist-records/union-progress` 查询状态、盟友求助与协助记录，
`challenge/claim-hangup/quick-gain/request-help/claim-assist/help-member` 只生成预览计划；
写操作必须显式 `--apply --user-said "<用户原话>"`，写前重读状态，
任意已发送写请求都回读 `sp0` 校验并区分已确认生效/已确认未生效/仍不确定。
`challenge --count N` 在同一页面会话内按当前生效阵型连续推进 N 层，失败时同阵至少刷关 10 次（`--max-fail-attempts` 不得低于 10）；
`sp1` 返回 `r=-5` 时仅回读层数为 `floor_before+1` 算成功，维持 `floor_before` 记一次可重试服务失败，其他层数变化记冲突。
不修改阵型，结果 JSON 只写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import math
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_challenge_policy():
    path = os.path.join(HERE, "aoqi-challenge-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_policy_spves4", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHALLENGE_POLICY = _load_challenge_policy()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-seasonpves4.json")

CMD_INFO = "1008_20261231_sp0"
CMD_FIGHT = "1008_20261231_sp1"
CMD_CLAIM_HANGUP = "1008_20261231_sp2"
CMD_QUICK_GAIN = "1008_20261231_sp3"
CMD_REQUEST_HELP = "1008_20261231_sp4"
CMD_HELP_LIST = "1008_20261231_sp5"
CMD_HELP_MEMBER = "1008_20261231_sp6"
CMD_ASSIST_RECORDS = "1008_20261231_sp7"
CMD_GAIN_ASSIST_REWARDS = "1008_20261231_sp9"
CMD_UNION_PROGRESS = "1008_20261231_sp10"
COMMANDS = {
    "info": CMD_INFO,
    "claim-hangup": CMD_CLAIM_HANGUP,
    "quick-gain": CMD_QUICK_GAIN,
    "challenge": CMD_FIGHT,
    "request-help": CMD_REQUEST_HELP,
    "help-list": CMD_HELP_LIST,
    "help-member": CMD_HELP_MEMBER,
    "assist-records": CMD_ASSIST_RECORDS,
    "claim-assist": CMD_GAIN_ASSIST_REWARDS,
    "union-progress": CMD_UNION_PROGRESS,
}
OPS = tuple(COMMANDS)
READONLY_OPS = ("info", "help-list", "assist-records", "union-progress")

TOWER_NAMES = ("秩序之塔", "命运之塔", "次元之塔", "终湮之塔", "希望之塔")
TOWER_COUNT = len(TOWER_NAMES)
FLOORS_PER_TOWER = 80
CHECKPOINT_INTERVAL = 10
HANGUP_MAX_SECONDS = 345600
QUICK_HOURS = 8
QUICK_WEEKLY_LIMIT = 3
HELP_REQUEST_WEEKLY_LIMIT = 3
SAME_LINEUP_MAX_ATTEMPTS = CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES
CHALLENGE_INTERVAL_MS_DEFAULT = 6000
MAX_PAGE = 100
MAX_PAGES = MAX_PAGE + 1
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
    elif isinstance(raw, list):
        pets_raw = raw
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
        if is_lingchu is not None and not isinstance(is_lingchu, bool):
            return None
        pets.append({
            "id": _as_int(item.get("id")),
            "raceId": race_id,
            "name": item.get("name") if isinstance(item.get("name"), str) else "",
            "isLingChu": is_lingchu,
            "level": _as_int(item.get("level"), 0) or 0,
        })
    if all(p["isLingChu"] is True for p in pets):
        computed: bool | None = True
    elif any(p["isLingChu"] is False for p in pets):
        computed = False
    else:
        computed = None
    return {"allLingChu": computed, "pets": pets}


def _strict_nonneg_int(value: Any, label: str) -> int:
    """严格解析非负整数，拒绝 bool、非整数浮点、字符串与负数。"""
    if isinstance(value, bool):
        raise RuntimeError(f"读取神裁探秘状态失败：{label} 必须为非负整数")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and math.isfinite(value) and value.is_integer():
        number = int(value)
    else:
        raise RuntimeError(f"读取神裁探秘状态失败：{label} 必须为非负整数")
    if number < 0:
        raise RuntimeError(f"读取神裁探秘状态失败：{label} 必须为非负整数")
    return number


def _strict_flag(value: Any, label: str) -> bool:
    """严格解析布尔标记（bool 或 0/1 整数）。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise RuntimeError(f"读取神裁探秘状态失败：{label} 必须为布尔值或 0/1")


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
    if not isinstance(floors_raw, list) or len(floors_raw) != TOWER_COUNT:
        raise RuntimeError("读取神裁探秘状态失败：f 不是 5 塔进度数组")
    floors: list[int] = []
    for i in range(TOWER_COUNT):
        parsed = _strict_nonneg_int(floors_raw[i], f"f[{i}]")
        if parsed > FLOORS_PER_TOWER:
            raise RuntimeError(f"读取神裁探秘状态失败：f[{i}] 非法")
        floors.append(parsed)

    server_now = _strict_nonneg_int(wrap.get("serverNow"), "serverNow")
    if server_now <= 0:
        raise RuntimeError("读取神裁探秘状态失败：serverNow 缺失或非法")
    date_str = server_date_str(server_now)
    open_floors = [open_floor_for_tower(i, date_str) for i in range(TOWER_COUNT)]

    for key in ("sc", "mt", "ql", "rl", "hl", "hc", "lv"):
        if key not in info_resp:
            raise RuntimeError(f"读取神裁探秘状态失败：缺少字段 {key}")
    coins = _strict_nonneg_int(info_resp["sc"], "sc")
    hangup_minutes = _strict_nonneg_int(info_resp["mt"], "mt")
    quick_remaining = _strict_nonneg_int(info_resp["ql"], "ql")
    request_remaining = _strict_nonneg_int(info_resp["rl"], "rl")
    help_remaining = _strict_nonneg_int(info_resp["hl"], "hl")
    help_available = _strict_nonneg_int(info_resp["hc"], "hc")
    season_level = _strict_nonneg_int(info_resp["lv"], "lv")
    last_settle_time = (
        _strict_nonneg_int(info_resp["t"], "t") if "t" in info_resp else 0
    )
    title_claimed = _strict_flag(info_resp["tc"], "tc") if "tc" in info_resp else False
    has_assist_reward = _strict_flag(info_resp["ar"], "ar") if "ar" in info_resp else False

    repeat_powers: list[int] = []
    assisted_towers = [False] * TOWER_COUNT
    if "ba" in info_resp and "bp" not in info_resp:
        raise RuntimeError("读取神裁探秘状态失败：ba 缺少配套 bp")
    if "bp" in info_resp:
        bp_raw = info_resp.get("bp")
        if not isinstance(bp_raw, list) or len(bp_raw) != TOWER_COUNT:
            raise RuntimeError("读取神裁探秘状态失败：bp 不是 5 塔数组")
        repeat_powers = [
            _strict_nonneg_int(bp_raw[i], f"bp[{i}]") for i in range(TOWER_COUNT)
        ]
        if "ba" in info_resp:
            ba_raw = info_resp.get("ba")
            if not isinstance(ba_raw, list) or len(ba_raw) != TOWER_COUNT:
                raise RuntimeError("读取神裁探秘状态失败：ba 不是 5 塔协助标记数组")
            assisted_towers = [
                _strict_flag(ba_raw[i], f"ba[{i}]") for i in range(TOWER_COUNT)
            ]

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
    league_id = None
    if "leagueId" in wrap and wrap.get("leagueId") is not None:
        league_id = _strict_nonneg_int(wrap.get("leagueId"), "leagueId")

    return {
        "open": True,
        "seasonLevel": season_level,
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
        "hasAssistReward": has_assist_reward,
        "repeatPowers": repeat_powers,
        "assistedTowers": assisted_towers,
        "titleClaimed": title_claimed,
        "lastSettleTime": last_settle_time,
        "serverDate": date_str,
        "serverNow": server_now,
        "leagueId": league_id,
        "formation": formation,
        "userId": userId,
    }


def _league_block_reason(state: dict[str, Any], action: str) -> str | None:
    """联盟专属操作的 fail-closed 门禁：0 为未入联盟，None 为无法确认。"""
    league_id = state.get("leagueId")
    if league_id == 0:
        return f"当前未加入联盟，无法{action}"
    if league_id is None:
        return f"无法确认联盟状态（leagueId 缺失），已阻断{action}"
    return None


def build_plan(op: str, state: dict[str, Any], *, tower: int | None = None,
               use_system_training: bool = False, page: int = 0,
               allow_overwrite_hangup: bool = False,
               uid: int | None = None, repeat: bool = False,
               help_floor: int | None = None) -> dict[str, Any]:
    """生成只读计划或写请求描述（纯函数）。"""
    plan: dict[str, Any] = {"op": op, "kind": "info", "allowed": True, "blockedReasons": [], "request": None}
    if op == "info":
        return plan

    if op == "help-list":
        plan["kind"] = "help-list"
        reason = _league_block_reason(state, "查看盟友求助")
        if reason:
            plan["allowed"] = False
            plan["blockedReasons"].append(reason)
            return plan
        page_i = _as_int(page)
        if page_i is None or page_i < 0 or page_i > MAX_PAGE:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"无效的页码：{page}（有效范围 0..{MAX_PAGE}）")
            return plan
        plan["page"] = page_i
        plan["request"] = {"cmd": CMD_HELP_LIST, "payload": {"pg": page_i, "id": ""}, "generatesCi": False}
        return plan

    if op == "assist-records":
        plan["kind"] = "assist-records"
        page_i = _as_int(page)
        if page_i is None or page_i < 0 or page_i > MAX_PAGE:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"无效的页码：{page}（有效范围 0..{MAX_PAGE}）")
            return plan
        plan["page"] = page_i
        plan["request"] = {"cmd": CMD_ASSIST_RECORDS, "payload": {"pg": page_i}, "generatesCi": False}
        return plan

    if op == "union-progress":
        plan["kind"] = "union-progress"
        reason = _league_block_reason(state, "查看联盟进度")
        if reason:
            plan["allowed"] = False
            plan["blockedReasons"].append(reason)
            return plan
        towers = state.get("towers")
        if not isinstance(towers, list) or len(towers) != TOWER_COUNT:
            plan["allowed"] = False
            plan["blockedReasons"].append("状态缺少完整 5 塔进度")
            return plan
        if tower is None:
            selected = next((t for t in towers if int(t.get("openFloor") or 0) > 0), towers[0])
        else:
            if isinstance(tower, bool) or not isinstance(tower, int) or tower < 0 or tower >= TOWER_COUNT:
                plan["allowed"] = False
                plan["blockedReasons"].append(f"无效的塔编号：{tower}（有效范围 0..{TOWER_COUNT - 1}）")
                return plan
            selected = towers[tower]
        tower_id = int(selected["towerId"])
        if int(selected.get("openFloor") or 0) <= 0:
            unlock = next_unlock_date(tower_id, 0)
            plan["allowed"] = False
            plan["blockedReasons"].append(
                f"{selected['name']}尚未开放" + (f"（{unlock} 开放）" if unlock else ""))
            return plan
        plan["towerId"] = tower_id
        plan["towerName"] = selected["name"]
        plan["request"] = {
            "cmd": CMD_UNION_PROGRESS,
            "payload": {"ti": tower_id + 1},
            "generatesCi": False,
        }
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
        coins = int(state.get("coins") or 0)
        if coins > 0:
            plan["warnings"] = [f"存在未领取挂机收益（{coins} 挂机币），快速领取会覆盖未领取收益"]
            if not allow_overwrite_hangup:
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"存在未领取挂机收益（{coins} 挂机币），快速领取会覆盖；"
                    "请先执行 claim-hangup，或显式传入 --allow-overwrite-hangup"
                )
                return plan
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
            if repeat:
                selected = next((
                    t for t in towers
                    if int(t.get("openFloor") or 0) > 0
                    and int(t.get("floor") or 0) == int(t.get("openFloor") or 0)
                ), None)
                if selected is None:
                    plan["allowed"] = False
                    plan["blockedReasons"].append(
                        "当前没有可重复挑战的塔（需某塔已达到当前最高开放层；可用 --tower 指定）")
                    return plan
            else:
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
        repeat_challenge = False
        if repeat:
            if open_floor <= 0:
                unlock = next_unlock_date(tower_id, 0)
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"{selected['name']}尚未开放" + (f"（{unlock} 开放）" if unlock else ""))
                return plan
            if floor != open_floor:
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"{selected['name']}当前进度 {floor} 层，未到当前开放最高层 {open_floor} 层，"
                    "不能重复挑战")
                return plan
            repeat_challenge = True
        elif floor >= FLOORS_PER_TOWER:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"{selected['name']}已通关全部 {FLOORS_PER_TOWER} 层")
            return plan
        elif floor >= open_floor:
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
                    + (f"，更多层数将于 {unlock} 开放" if unlock else "")
                    + "；如需重打当前最高开放层可加 --repeat")
            return plan
        formation = state.get("formation")
        if not isinstance(formation, dict) or not formation.get("pets"):
            plan["allowed"] = False
            plan["blockedReasons"].append("当前阵型信息不可用，无法确认全部为灵初时代")
            return plan
        all_lingchu = formation.get("allLingChu")
        if all_lingchu is None:
            plan["allowed"] = False
            plan["blockedReasons"].append(
                "当前阵型存在时代无法确认的精灵（图鉴数据未就绪），无法确认全部为灵初时代"
            )
            return plan
        if not all_lingchu:
            plan["allowed"] = False
            plan["blockedReasons"].append("当前阵型存在非灵初时代精灵，神裁探秘仅允许灵初时代精灵出战")
            return plan
        target_floor = floor if repeat_challenge else floor + 1
        plan["towerId"] = tower_id
        plan["towerName"] = selected["name"]
        plan["floorBefore"] = floor
        plan["targetFloor"] = target_floor
        plan["repeatChallenge"] = repeat_challenge
        if repeat_challenge:
            powers = state.get("repeatPowers") or []
            assisted = state.get("assistedTowers") or []
            power = powers[tower_id] if tower_id < len(powers) else 0
            is_assisted = bool(assisted[tower_id]) if tower_id < len(assisted) else False
            plan["repeatPower"] = int(power) if (not is_assisted and int(power or 0) > 0) else None
            plan["assisted"] = is_assisted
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

    if op == "request-help":
        plan["kind"] = "request-help"
        reason = _league_block_reason(state, "请求盟友帮助")
        if reason:
            plan["allowed"] = False
            plan["blockedReasons"].append(reason)
            return plan
        towers = state.get("towers")
        if not isinstance(towers, list) or len(towers) != TOWER_COUNT:
            plan["allowed"] = False
            plan["blockedReasons"].append("状态缺少完整 5 塔进度")
            return plan
        if tower is None:
            selected = next((t for t in towers if t.get("nextFloor") is not None), None)
            if selected is None:
                plan["allowed"] = False
                plan["blockedReasons"].append("当前没有可发起求助的已开放层数")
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
        remaining = int(state.get("requestRemaining") or 0)
        plan["requestRemainingBefore"] = remaining
        if remaining <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("本周求助次数不足")
            return plan
        plan["towerId"] = tower_id
        plan["towerName"] = selected["name"]
        plan["floorBefore"] = floor
        plan["targetFloor"] = floor + 1
        plan["request"] = {
            "cmd": CMD_REQUEST_HELP,
            "payload": {"ti": tower_id + 1},
            "generatesCi": False,
        }
        return plan

    if op == "claim-assist":
        plan["kind"] = "claim-assist"
        has_assist = bool(state.get("hasAssistReward"))
        plan["hasAssistRewardBefore"] = has_assist
        if not has_assist:
            plan["allowed"] = False
            plan["blockedReasons"].append("当前没有可领取的协助奖励")
            return plan
        plan["request"] = {
            "cmd": CMD_GAIN_ASSIST_REWARDS,
            "payload": {},
            "generatesCi": True,
        }
        return plan

    if op == "help-member":
        plan["kind"] = "help-member"
        reason = _league_block_reason(state, "协助盟友")
        if reason:
            plan["allowed"] = False
            plan["blockedReasons"].append(reason)
            return plan
        if isinstance(uid, bool) or not isinstance(uid, int) or uid <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("help-member 需要有效的盟友 uid（--uid）")
            return plan
        if tower is None:
            plan["allowed"] = False
            plan["blockedReasons"].append("help-member 必须用 --tower 指定盟友求助所在塔")
            return plan
        if isinstance(tower, bool) or not isinstance(tower, int) or tower < 0 or tower >= TOWER_COUNT:
            plan["allowed"] = False
            plan["blockedReasons"].append(f"无效的塔编号：{tower}（有效范围 0..{TOWER_COUNT - 1}）")
            return plan
        towers = state.get("towers")
        if not isinstance(towers, list) or len(towers) != TOWER_COUNT:
            plan["allowed"] = False
            plan["blockedReasons"].append("状态缺少完整 5 塔进度")
            return plan
        selected = towers[tower]
        tower_id = int(selected["towerId"])
        open_floor = int(selected.get("openFloor") or 0)
        if open_floor <= 0:
            unlock = next_unlock_date(tower_id, 0)
            plan["allowed"] = False
            plan["blockedReasons"].append(
                f"{selected['name']}尚未开放" + (f"（{unlock} 开放）" if unlock else ""))
            return plan
        if help_floor is not None:
            if (isinstance(help_floor, bool) or not isinstance(help_floor, int)
                    or help_floor < 1 or help_floor > FLOORS_PER_TOWER):
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"无效的求助层数：{help_floor}（有效范围 1..{FLOORS_PER_TOWER}）")
                return plan
            if help_floor > open_floor:
                plan["allowed"] = False
                plan["blockedReasons"].append(
                    f"{selected['name']}第 {help_floor} 层尚未开放（当前开放至 {open_floor} 层）")
                return plan
            plan["expectedFloor"] = help_floor
        remaining = int(state.get("helpRemaining") or 0)
        plan["helpRemainingBefore"] = remaining
        if remaining <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("本周协助次数不足")
            return plan
        plan["uid"] = uid
        plan["towerId"] = tower_id
        plan["towerName"] = selected["name"]
        plan["request"] = {
            "cmd": CMD_HELP_MEMBER,
            "payload": {"uid": uid, "ti": tower_id + 1},
            "generatesCi": False,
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
  const out = {{ info, formation: null, userId: null, serverNow: 0, leagueId: null }};
  try {{
    const rawNow = (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function')
      ? Number(A.DateUtil.getServerTimeInMS()) : NaN;
    out.serverNow = (Number.isFinite(rawNow) && rawNow > 0) ? rawNow : 0;
  }} catch (e) {{ out.serverNow = 0; }}
  try {{ out.userId = Number(A.UserInfo && A.UserInfo.userId) || null; }} catch (e) {{}}
  try {{
    const ls = SC && SC.getService('LeagueService');
    if (!ls) {{
      out.leagueId = null;
    }} else {{
      const brief = ls.myLeagueBriefInfo;
      if (brief === null) {{
        out.leagueId = 0;
      }} else {{
        const rawLeagueId = (brief.id !== undefined) ? brief.id : brief._id;
        const leagueId = Number(rawLeagueId);
        out.leagueId = (Number.isFinite(leagueId) && leagueId > 0) ? leagueId : null;
      }}
    }}
  }} catch (e) {{ out.leagueId = null; }}
  try {{
    const fsvc = SC && SC.getService('FormationService');
    const dict = SC && SC.getService('PetDictionaryDataService');
    const form = fsvc && fsvc.getCurrentFormation();
    const arr = form && form.getFormationPetArray(true);
    if (Array.isArray(arr) && arr.length > 0) {{
      out.formation = arr.map((p) => {{
        const raceId = Number(p && (p.raceId || p.id)) || 0;
        let name = p && p.name || '';
        let isLingChu = null;
        try {{
          const item = (dict && typeof dict.getDataItemByRaceId === 'function')
            ? dict.getDataItemByRaceId(raceId) : null;
          if (item) {{
            name = name || item.name || '';
            if (typeof item.isLingChu === 'function') isLingChu = Boolean(item.isLingChu());
            else if (typeof item.isLingChu === 'boolean') isLingChu = item.isLingChu;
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
    }}
  }} catch (e) {{}}
  return out;
}})"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 30000, *,
                    generate_ci: bool = True) -> str:
    """发送单个命令（默认嵌入 ActUtil.getNewChangeSetId() 生成的 ci）并等待同命令回包。"""
    cmd_js = json.dumps(cmd)
    base_payload = dict(payload)
    base_payload.pop("ci", None)
    payload_js = json.dumps(base_payload, ensure_ascii=False)
    if generate_ci:
        ci_block = """let ci = null;
  try {
    const act = A.ActUtil;
    if (!act || typeof act.getNewChangeSetId !== 'function') throw new Error('ActUtil.getNewChangeSetId 不可用');
    ci = act.getNewChangeSetId();
  } catch (err) {
    resolve({ __error: '生成 ci 失败：' + String(err && err.message || err) });
    return;
  }"""
        payload_extra = ", { ci: ci }"
        sent_ci = "ci"
    else:
        ci_block = "const ci = null;"
        payload_extra = ""
        sent_ci = "null"
    payload_build_js = f"const payload = Object.assign({{}}, {payload_js}{payload_extra});"
    body_payload_js = f"Object.assign({{}}, {payload_js}{payload_extra})"
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  {ci_block}
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    const body = (v && typeof v === 'object') ? Object.assign({{}}, v) : {{ __raw: v }};
    body.__sentCi = {sent_ci};
    body.__payload = {body_payload_js};
    resolve(body);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    {payload_build_js}
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def _classify_action(action_resp: Any) -> dict[str, Any]:
    wu = load_write_utils()
    if not isinstance(action_resp, dict):
        return {
            "ok": False, "error": "写响应不是对象", "ambiguous": True,
            "definiteFail": False, "kind": "empty_response",
            "serverCode": None, "serverDollar": None,
        }
    if action_resp.get("__error"):
        msg = str(action_resp["__error"])
        if action_resp.get("__evalException"):
            msg = f"执行异常：{msg}"
        return {
            "ok": False, "error": msg, "ambiguous": True,
            "definiteFail": False, "kind": "error",
            "serverCode": None, "serverDollar": None,
        }
    if action_resp.get("__timeout"):
        return {
            "ok": False, "error": "timeout", "ambiguous": True,
            "definiteFail": False, "kind": "timeout",
            "serverCode": None, "serverDollar": None,
        }
    status = dict(wu.classify_write_resp(action_resp, require_r=True, allow_r_zero=False))
    raw_r = action_resp.get("r")
    code = _as_int(raw_r)
    dollar = action_resp.get("$")
    status["serverCode"] = code
    status["serverDollar"] = dollar if isinstance(dollar, str) else None
    if not status.get("ok") and code is not None and code in ERROR_MESSAGES:
        parts = []
        if raw_r is not None:
            parts.append(f"r={raw_r}")
        if isinstance(dollar, str):
            parts.append(f"$={dollar}")
        status["error"] = f"server {' '.join(parts)}（{ERROR_MESSAGES[code]}）"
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


def _require_int_value(value: Any, label: str, prefix: str, *,
                       minimum: int = 0, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f"{prefix}：{label} 必须为整数")
    if value < minimum or (maximum is not None and value > maximum):
        raise RuntimeError(f"{prefix}：{label} 超出范围（{value}）")
    return value


def _require_flag_value(value: Any, label: str, prefix: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise RuntimeError(f"{prefix}：{label} 必须为布尔值或 0/1")


def _require_str_value(value: Any, label: str, prefix: str, *, allow_empty: bool = True) -> str:
    if not isinstance(value, str):
        raise RuntimeError(f"{prefix}：{label} 必须为字符串")
    if not allow_empty and not value:
        raise RuntimeError(f"{prefix}：{label} 不能为空")
    return value


def parse_help_list_response(resp: Any, page: int = 0) -> dict[str, Any]:
    """解析 `1008_20261231_sp5` 盟友求助列表回包（纯函数，只读）。"""
    prefix = "读取盟友求助列表失败"
    if not isinstance(resp, dict):
        raise RuntimeError(f"{prefix}：回包不是对象")
    status = _classify_action(resp)
    if not status.get("ok"):
        raise RuntimeError(f"{prefix}：{status.get('error')}")
    items_raw = resp.get("l")
    if items_raw is None:
        items_raw = []
    if not isinstance(items_raw, list):
        raise RuntimeError(f"{prefix}：l 不是数组")
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(items_raw):
        if not isinstance(raw, dict):
            raise RuntimeError(f"{prefix}：第 {idx + 1} 项不是对象")
        label = f"第 {idx + 1} 项"
        if "uid" not in raw or "ti" not in raw or "f" not in raw:
            raise RuntimeError(f"{prefix}：{label} 缺少 uid/ti/f")
        uid = _require_int_value(raw["uid"], f"{label} uid", prefix, minimum=1)
        ti = _require_int_value(raw["ti"], f"{label} ti", prefix, minimum=1, maximum=TOWER_COUNT)
        floor = _require_int_value(raw["f"], f"{label} f", prefix, minimum=1, maximum=FLOORS_PER_TOWER)
        timestamp = (
            _require_int_value(raw["t"], f"{label} t", prefix, minimum=0)
            if "t" in raw else 0
        )
        if "ch" not in raw:
            raise RuntimeError(f"{prefix}：{label} 缺少 ch")
        ch = _require_flag_value(raw["ch"], f"{label} ch", prefix)
        name = (
            _require_str_value(raw["nm"], f"{label} nm", prefix)
            if "nm" in raw else ""
        )
        items.append({
            "uid": uid, "ti": ti, "f": floor, "t": timestamp, "ch": ch, "name": name,
        })
    total_explicit = "n" in resp
    if total_explicit:
        total = _require_int_value(resp["n"], "n", prefix, minimum=0)
        if total < len(items):
            raise RuntimeError(f"{prefix}：n={total} 小于当前页条目数 {len(items)}")
    else:
        total = len(items)
    help_available_explicit = "hc" in resp
    if help_available_explicit:
        help_available = _require_int_value(resp["hc"], "hc", prefix, minimum=0)
    else:
        # 官方在回包缺少 hc 时按条目 ch 统计本周可协助次数。
        help_available = sum(1 for item in items if item["ch"])
    return {
        "page": page,
        "count": len(items),
        "total": total,
        "totalExplicit": total_explicit,
        "helpAvailableCount": help_available,
        "helpAvailableExplicit": help_available_explicit,
        "items": items,
    }


def parse_assist_records_response(resp: Any, page: int = 0) -> dict[str, Any]:
    """解析 `1008_20261231_sp7` 协助记录回包（纯函数，只读）。"""
    prefix = "读取协助记录失败"
    if not isinstance(resp, dict):
        raise RuntimeError(f"{prefix}：回包不是对象")
    status = _classify_action(resp)
    if not status.get("ok"):
        raise RuntimeError(f"{prefix}：{status.get('error')}")
    items_raw = resp.get("l")
    if items_raw is None:
        items_raw = []
    if not isinstance(items_raw, list):
        raise RuntimeError(f"{prefix}：l 不是数组")
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(items_raw):
        if not isinstance(raw, dict):
            raise RuntimeError(f"{prefix}：第 {idx + 1} 项不是对象")
        label = f"第 {idx + 1} 项"
        if "uid" not in raw or "ti" not in raw or "f" not in raw:
            raise RuntimeError(f"{prefix}：{label} 缺少 uid/ti/f")
        uid = _require_int_value(raw["uid"], f"{label} uid", prefix, minimum=0)
        ti = _require_int_value(raw["ti"], f"{label} ti", prefix, minimum=1, maximum=TOWER_COUNT)
        floor = _require_int_value(raw["f"], f"{label} f", prefix, minimum=1, maximum=FLOORS_PER_TOWER)
        timestamp = (
            _require_int_value(raw["t"], f"{label} t", prefix, minimum=0)
            if "t" in raw else 0
        )
        direction = (
            _require_str_value(raw["d"], f"{label} d", prefix)
            if "d" in raw else ""
        )
        name = (
            _require_str_value(raw["nm"], f"{label} nm", prefix)
            if "nm" in raw else ""
        )
        items.append({
            "uid": uid, "ti": ti, "f": floor, "t": timestamp, "d": direction, "name": name,
        })
    total_explicit = "n" in resp
    if total_explicit:
        total = _require_int_value(resp["n"], "n", prefix, minimum=0)
        if total < len(items):
            raise RuntimeError(f"{prefix}：n={total} 小于当前页条目数 {len(items)}")
    else:
        total = len(items)
    return {
        "page": page,
        "count": len(items),
        "total": total,
        "totalExplicit": total_explicit,
        "items": items,
    }


def parse_union_progress_response(resp: Any) -> dict[str, Any]:
    """解析 `1008_20261231_sp10` 联盟本塔进度回包（纯函数，只读）。"""
    prefix = "读取联盟进度失败"
    if not isinstance(resp, dict):
        raise RuntimeError(f"{prefix}：回包不是对象")
    status = _classify_action(resp)
    if not status.get("ok"):
        raise RuntimeError(f"{prefix}：{status.get('error')}")
    members_raw = resp.get("l")
    if members_raw is None:
        members_raw = []
    if not isinstance(members_raw, list):
        raise RuntimeError(f"{prefix}：l 不是数组")
    members: list[dict[str, Any]] = []
    floor_counts: dict[str, int] = {}
    skipped = 0
    for idx, raw in enumerate(members_raw):
        if not isinstance(raw, dict):
            raise RuntimeError(f"{prefix}：第 {idx + 1} 项不是对象")
        label = f"第 {idx + 1} 项"
        if "f" not in raw:
            raise RuntimeError(f"{prefix}：{label} 缺少 f")
        raw_floor = raw["f"]
        if isinstance(raw_floor, bool) or not isinstance(raw_floor, int):
            raise RuntimeError(f"{prefix}：{label} f 必须为整数")
        floor = raw_floor
        if floor > FLOORS_PER_TOWER:
            raise RuntimeError(f"{prefix}：{label} f 超出范围（{floor}）")
        raw_name = raw.get("nm")
        if raw_name is None:
            name = ""
        elif isinstance(raw_name, str):
            name = raw_name
        else:
            raise RuntimeError(f"{prefix}：{label} nm 必须为字符串")
        # 官方前端会跳过 f<=0 或空名字的占位成员条目，不因整包失败。
        if floor <= 0 or name == "":
            skipped += 1
            continue
        members.append({"floor": floor, "name": name})
        key = str(floor)
        floor_counts[key] = floor_counts.get(key, 0) + 1
    return {
        "count": len(members),
        "skipped": skipped,
        "members": members,
        "floorCounts": floor_counts,
    }


def _readback_error_text(readback_error: str | None) -> str:
    if readback_error:
        return f"写后回读异常：{readback_error}；无法确认写请求结果，已停止，禁止自动重试"
    return "写后回读失败，无法确认写请求结果；禁止自动重试"


def evaluate_outcome(op: str, plan: dict[str, Any], before: dict[str, Any],
                     after: dict[str, Any] | None, action_resp: Any, *,
                     readback_error: str | None = None) -> dict[str, Any]:
    """根据写响应与写后回读状态判断结果（纯函数）。

    resolution 取值：confirmed_effect / confirmed_no_effect / uncertain / conflict。
    """
    status = _classify_action(action_resp)
    resp = action_resp if isinstance(action_resp, dict) else {}
    out: dict[str, Any] = {
        "writeResponseOk": bool(status.get("ok")),
        "writeError": status.get("error") or None,
        "serverCode": status.get("serverCode"),
        "serverDollar": status.get("serverDollar"),
        "verified": False,
        "verifiedByReadback": False,
        "resolution": "uncertain",
        "errors": [],
    }
    after_ok = isinstance(after, dict)

    def resolved_by_readback() -> None:
        out.update({
            "verified": True,
            "verifiedByReadback": True,
            "resolution": "confirmed_effect",
            "writeError": None,
            "resolvedByReadback": True,
        })

    def strict_response_int(key: str, *, minimum: int,
                            maximum: int | None = None) -> tuple[int | None, str | None]:
        raw = resp.get(key)
        try:
            value = _require_int_value(
                raw, key, "回包字段", minimum=minimum, maximum=maximum)
        except RuntimeError as exc:
            return None, str(exc)
        return value, None

    def help_target_mismatch() -> str | None:
        tower_id = int(plan["towerId"])
        expected_ti = tower_id + 1
        if "ti" not in resp:
            return None
        ti, err = strict_response_int("ti", minimum=1, maximum=TOWER_COUNT)
        if err:
            out["ti"] = None
            return f"回包 ti={resp.get('ti')!r} 非法（{err}）"
        out["ti"] = ti
        if ti != expected_ti:
            return f"回包 ti={resp.get('ti')!r} 与目标塔 {expected_ti} 不一致"
        return None

    def response_uid_mismatch(expected: int | None) -> str | None:
        if "uid" not in resp:
            return None
        uid, err = strict_response_int("uid", minimum=1)
        if err:
            out["uid"] = None
            return f"回包 uid={resp.get('uid')!r} 非法（{err}）"
        out["uid"] = uid
        if expected is not None and uid != expected:
            return f"回包 uid={resp.get('uid')!r} 与目标盟友 {expected} 不一致"
        return None

    def help_floor_mismatch() -> str | None:
        if "f" not in resp:
            return None
        floor, err = strict_response_int("f", minimum=1, maximum=FLOORS_PER_TOWER)
        if err:
            out["floor"] = None
            return f"回包 f={resp.get('f')!r} 非法（{err}）"
        out["floor"] = floor
        expected: int | None = None
        if op == "request-help" and plan.get("targetFloor") is not None:
            expected = int(plan["targetFloor"])
        elif op == "help-member" and plan.get("expectedFloor") is not None:
            expected = int(plan["expectedFloor"])
        if expected is not None and floor != expected:
            label = "目标层" if op == "request-help" else "期望层"
            return f"回包 f={floor} 与{label} {expected} 不一致"
        return None

    # 官方战斗服务失败（r=-5）：回读层数未推进则按一次失败尝试继续，不靠 $ 字段直接停。
    if op == "challenge" and status.get("serverCode") == -5:
        tower_id = int(plan.get("towerId"))
        floor_before = int(before["floors"][tower_id])
        repeat_challenge = bool(plan.get("repeatChallenge"))
        expected_floor = floor_before if repeat_challenge else floor_before + 1
        out.update({
            "towerId": tower_id,
            "towerName": str(plan.get("towerName") or TOWER_NAMES[tower_id]),
            "floorBefore": floor_before,
            "targetFloor": int(plan.get("targetFloor") or expected_floor),
            "advanced": False,
            "win": None,
            "repeatChallenge": repeat_challenge,
        })
        if not after_ok:
            out["errors"].append(_readback_error_text(readback_error))
            return out
        floor_after = int(after["floors"][tower_id])
        out["floorAfter"] = floor_after
        out["advanced"] = floor_after > floor_before
        if not repeat_challenge and floor_after == floor_before + 1:
            out.update({
                "win": True, "verified": True, "verifiedByReadback": True,
                "resolution": "confirmed_effect", "writeError": None,
            })
            return out
        if floor_after == floor_before:
            out.update({
                "win": False, "verified": True, "serviceFailure": True,
                "retryableFailure": True, "resolution": "confirmed_no_effect",
                "note": "战斗服务失败且回读层数未推进，按一次失败尝试继续",
            })
            return out
        out.update({"resolution": "conflict"})
        if repeat_challenge:
            out["errors"].append(
                f"战斗服务失败但重复挑战回读层数变化（应保持 {floor_before}）："
                f"{floor_before}->{floor_after}")
        else:
            out["errors"].append(
                f"战斗服务失败但回读层数异常：{floor_before}->{floor_after}"
                f"（期望 {floor_before} 或 {floor_before + 1}）")
        return out

    if status.get("ok"):
        if not after_ok:
            out["errors"].append(_readback_error_text(readback_error))
            return out
        if op == "claim-hangup":
            before_coins = int(before.get("coins") or 0)
            after_coins = int(after.get("coins") or 0)
            out["coinsBefore"] = before_coins
            out["coinsAfter"] = after_coins
            if after_coins != 0:
                out["errors"].append(f"写后回读挂机币未清零：{before_coins}->{after_coins}")
                out["resolution"] = "conflict"
                return out
            if int(after.get("hangupMinutes") or 0) > int(before.get("hangupMinutes") or 0):
                out["errors"].append("写后回读有效挂机分钟数增加")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "quick-gain":
            before_q = int(before.get("quickWeeklyRemaining") or 0)
            after_q = int(after.get("quickWeeklyRemaining") or 0)
            out["quickWeeklyRemainingBefore"] = before_q
            out["quickWeeklyRemainingAfter"] = after_q
            if after_q != before_q - 1:
                out["errors"].append(f"写后回读本周快速领取次数未减 1：{before_q}->{after_q}")
                out["resolution"] = "conflict"
                return out
            if int(after.get("coins") or 0) != 0:
                out["errors"].append(f"写后回读挂机币未清零：{after.get('coins')}")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "challenge":
            tower_id = int(plan.get("towerId"))
            tile_name = str(plan.get("towerName") or TOWER_NAMES[tower_id])
            floor_before = int(before["floors"][tower_id])
            floor_after = int(after["floors"][tower_id])
            target_floor = int(plan.get("targetFloor") or (floor_before + 1))
            win = _challenge_win(resp)
            repeat_challenge = bool(plan.get("repeatChallenge"))
            out.update({
                "towerId": tower_id,
                "towerName": tile_name,
                "floorBefore": floor_before,
                "floorAfter": floor_after,
                "targetFloor": target_floor,
                "repeatChallenge": repeat_challenge,
                "win": win,
                "advanced": floor_after > floor_before,
            })
            if win is None:
                out["errors"].append("战斗回包缺少 win/br 胜负标记")
                out["resolution"] = "conflict"
                return out
            if repeat_challenge:
                if floor_after != floor_before:
                    out["errors"].append(
                        f"重复挑战回读层数与写前不一致：{floor_before}->{floor_after}")
                    out["resolution"] = "conflict"
                    return out
                # 重复挑战胜利时层数预期不变，回读只能确认层数一致，不能单独证明胜利。
                out.update({
                    "verified": True,
                    "verifiedByReadback": False,
                    "resolution": "confirmed_effect" if win else "confirmed_no_effect",
                    "writeError": None,
                    "responseConfirmed": True,
                    "readbackConsistent": True,
                    "readbackLimited": True,
                })
                if win:
                    out["note"] = "重复挑战层数本应保持不变；效果以战斗回包为准，回读仅确认层数一致"
                return out
            if win and floor_after == floor_before:
                out["errors"].append(f"战斗标记胜利但回读层数未推进：{floor_before}->{floor_after}")
                out["resolution"] = "conflict"
                return out
            if floor_after < floor_before:
                out["errors"].append(f"战斗回读层数回退：{floor_before}->{floor_after}")
                out["resolution"] = "conflict"
                return out
            if floor_after not in (floor_before, target_floor):
                out["errors"].append(
                    f"战斗回读层数异常：{floor_before}->{floor_after}"
                    f"（期望 {floor_before} 或 {target_floor}）")
                out["resolution"] = "conflict"
                return out
            if floor_after == target_floor:
                if not win:
                    out["win"] = True
                resolved_by_readback()
                return out
            out["verified"] = True
            out["resolution"] = "confirmed_no_effect"
            return out

        if op == "request-help":
            tower_id = int(plan["towerId"])
            before_rl = int(before.get("requestRemaining") or 0)
            after_rl = int(after.get("requestRemaining") or 0)
            out["requestRemainingBefore"] = before_rl
            out["requestRemainingAfter"] = after_rl
            mismatch = help_target_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = response_uid_mismatch(None)
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = help_floor_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            if after_rl != before_rl - 1:
                out["errors"].append(f"写后回读本周求助次数未减 1：{before_rl}->{after_rl}")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "help-member":
            tower_id = int(plan["towerId"])
            before_hl = int(before.get("helpRemaining") or 0)
            after_hl = int(after.get("helpRemaining") or 0)
            out["helpRemainingBefore"] = before_hl
            out["helpRemainingAfter"] = after_hl
            mismatch = response_uid_mismatch(int(plan.get("uid")))
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = help_target_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = help_floor_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            if after_hl != before_hl - 1:
                out["errors"].append(f"写后回读本周协助次数未减 1：{before_hl}->{after_hl}")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "claim-assist":
            before_has = bool(before.get("hasAssistReward"))
            after_has = bool(after.get("hasAssistReward"))
            out["hasAssistRewardBefore"] = before_has
            out["hasAssistRewardAfter"] = after_has
            if after_has:
                out["errors"].append("写后回读协助奖励仍为可领取")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        out["errors"].append(f"不支持评估的操作：{op}")
        out["resolution"] = "conflict"
        return out

    if status.get("ambiguous"):
        if not after_ok:
            out["errors"].append(_readback_error_text(readback_error))
            return out
        resolved = False
        if op == "claim-hangup":
            before_coins = int(before.get("coins") or 0)
            after_coins = int(after.get("coins") or 0)
            out["coinsBefore"] = before_coins
            out["coinsAfter"] = after_coins
            out["postStateUnchanged"] = (after_coins == before_coins)
            resolved = (before_coins > 0 and after_coins == 0
                        and int(after.get("hangupMinutes") or 0) <= int(before.get("hangupMinutes") or 0))
        elif op == "quick-gain":
            before_q = int(before.get("quickWeeklyRemaining") or 0)
            after_q = int(after.get("quickWeeklyRemaining") or 0)
            out["quickWeeklyRemainingBefore"] = before_q
            out["quickWeeklyRemainingAfter"] = after_q
            out["postStateUnchanged"] = (after_q == before_q)
            resolved = (after_q == before_q - 1 and int(after.get("coins") or 0) == 0)
        elif op == "challenge":
            tower_id = int(plan.get("towerId"))
            floor_before = int(before["floors"][tower_id])
            floor_after = int(after["floors"][tower_id])
            repeat_challenge = bool(plan.get("repeatChallenge"))
            target_floor = floor_before if repeat_challenge else floor_before + 1
            out.update({
                "towerId": tower_id,
                "towerName": str(plan.get("towerName") or TOWER_NAMES[tower_id]),
                "floorBefore": floor_before,
                "floorAfter": floor_after,
                "targetFloor": int(plan.get("targetFloor") or target_floor),
                "advanced": floor_after > floor_before,
                "win": None,
                "repeatChallenge": repeat_challenge,
                "postStateUnchanged": floor_after == floor_before,
            })
            if repeat_challenge:
                if floor_after != floor_before:
                    out["errors"].append(
                        f"重复挑战回包不确定且回读层数变化（应保持 {floor_before}）："
                        f"{floor_before}->{floor_after}")
                    out["resolution"] = "conflict"
                    return out
            elif floor_after == floor_before + 1:
                out["win"] = True
                resolved = True
            elif floor_after != floor_before:
                out["errors"].append(
                    f"回包不确定且回读层数异常：{floor_before}->{floor_after}"
                    f"（期望 {floor_before} 或 {floor_before + 1}）")
                out["resolution"] = "conflict"
                return out
        elif op == "request-help":
            before_rl = int(before.get("requestRemaining") or 0)
            after_rl = int(after.get("requestRemaining") or 0)
            out["requestRemainingBefore"] = before_rl
            out["requestRemainingAfter"] = after_rl
            out["postStateUnchanged"] = (after_rl == before_rl)
            for mismatch in (
                help_target_mismatch(),
                response_uid_mismatch(None),
                help_floor_mismatch(),
            ):
                if mismatch:
                    out["errors"].append(mismatch)
                    out["resolution"] = "conflict"
                    return out
            resolved = (after_rl == before_rl - 1)
        elif op == "help-member":
            before_hl = int(before.get("helpRemaining") or 0)
            after_hl = int(after.get("helpRemaining") or 0)
            out["helpRemainingBefore"] = before_hl
            out["helpRemainingAfter"] = after_hl
            out["postStateUnchanged"] = (after_hl == before_hl)
            for mismatch in (
                response_uid_mismatch(int(plan.get("uid"))),
                help_target_mismatch(),
                help_floor_mismatch(),
            ):
                if mismatch:
                    out["errors"].append(mismatch)
                    out["resolution"] = "conflict"
                    return out
            resolved = (after_hl == before_hl - 1)
        elif op == "claim-assist":
            before_has = bool(before.get("hasAssistReward"))
            after_has = bool(after.get("hasAssistReward"))
            out["hasAssistRewardBefore"] = before_has
            out["hasAssistRewardAfter"] = after_has
            out["postStateUnchanged"] = (after_has == before_has)
            resolved = (before_has and not after_has)
        if resolved:
            resolved_by_readback()
            return out
        out["errors"].append(
            f"写请求响应不确定（{status.get('error')}）；写后回读未确认预期变化，仍不确定，禁止自动重试"
        )
        return out

    # 明确失败回包同样对比写前/写后状态，避免“回包失败但状态已生效”被误报为未生效。
    if not after_ok:
        out["errors"].append(f"写请求失败：{status.get('error')}")
        out["errors"].append(_readback_error_text(readback_error))
        out["resolution"] = "uncertain"
        return out

    effect = False
    unchanged = False
    conflict = None
    if op == "claim-hangup":
        before_coins = int(before.get("coins") or 0)
        after_coins = int(after.get("coins") or 0)
        before_mt = int(before.get("hangupMinutes") or 0)
        after_mt = int(after.get("hangupMinutes") or 0)
        out.update({"coinsBefore": before_coins, "coinsAfter": after_coins})
        effect = before_coins > 0 and after_coins == 0 and after_mt <= before_mt
        unchanged = after_coins == before_coins and after_mt == before_mt
        if not effect and not unchanged:
            conflict = f"挂机状态发生非预期变化：挂机币 {before_coins}->{after_coins}，分钟 {before_mt}->{after_mt}"
    elif op == "quick-gain":
        before_q = int(before.get("quickWeeklyRemaining") or 0)
        after_q = int(after.get("quickWeeklyRemaining") or 0)
        before_coins = int(before.get("coins") or 0)
        after_coins = int(after.get("coins") or 0)
        out.update({
            "quickWeeklyRemainingBefore": before_q,
            "quickWeeklyRemainingAfter": after_q,
            "coinsBefore": before_coins,
            "coinsAfter": after_coins,
        })
        effect = after_q == before_q - 1 and after_coins == 0
        unchanged = after_q == before_q and after_coins == before_coins
        if not effect and not unchanged:
            conflict = (f"快速领取状态发生非预期变化：次数 {before_q}->{after_q}，"
                        f"挂机币 {before_coins}->{after_coins}")
    elif op == "challenge":
        tower_id = int(plan.get("towerId"))
        floor_before = int(before["floors"][tower_id])
        floor_after = int(after["floors"][tower_id])
        repeat_challenge = bool(plan.get("repeatChallenge"))
        target_floor = floor_before if repeat_challenge else floor_before + 1
        out.update({
            "towerId": tower_id,
            "towerName": str(plan.get("towerName") or TOWER_NAMES[tower_id]),
            "floorBefore": floor_before,
            "floorAfter": floor_after,
            "targetFloor": int(plan.get("targetFloor") or target_floor),
            "win": None,
            "repeatChallenge": repeat_challenge,
            "advanced": floor_after > floor_before,
        })
        if repeat_challenge:
            if floor_after == floor_before:
                unchanged = True
            else:
                conflict = (
                    f"写请求失败但重复挑战回读层数变化（应保持 {floor_before}）："
                    f"{floor_before}->{floor_after}")
        elif floor_after == floor_before + 1:
            effect = True
            out["win"] = True
        elif floor_after == floor_before:
            unchanged = True
        elif floor_after < floor_before:
            conflict = f"回读层数回退：{floor_before}->{floor_after}"
        else:
            conflict = (
                f"回读层数异常推进：{floor_before}->{floor_after}"
                f"（期望 {floor_before + 1}）")
    elif op == "request-help":
        tower_id = int(plan["towerId"])
        before_rl = int(before.get("requestRemaining") or 0)
        after_rl = int(after.get("requestRemaining") or 0)
        out["requestRemainingBefore"] = before_rl
        out["requestRemainingAfter"] = after_rl
        mismatch = help_target_mismatch() or response_uid_mismatch(None) or help_floor_mismatch()
        if mismatch:
            conflict = mismatch
        elif after_rl == before_rl - 1:
            effect = True
        elif after_rl == before_rl:
            unchanged = True
        else:
            conflict = f"求助次数发生非预期变化：{before_rl}->{after_rl}"
    elif op == "help-member":
        tower_id = int(plan["towerId"])
        before_hl = int(before.get("helpRemaining") or 0)
        after_hl = int(after.get("helpRemaining") or 0)
        out["helpRemainingBefore"] = before_hl
        out["helpRemainingAfter"] = after_hl
        mismatch = (
            response_uid_mismatch(int(plan.get("uid")))
            or help_target_mismatch()
            or help_floor_mismatch()
        )
        if mismatch:
            conflict = mismatch
        elif after_hl == before_hl - 1:
            effect = True
        elif after_hl == before_hl:
            unchanged = True
        else:
            conflict = f"协助次数发生非预期变化：{before_hl}->{after_hl}"
    elif op == "claim-assist":
        before_has = bool(before.get("hasAssistReward"))
        after_has = bool(after.get("hasAssistReward"))
        out["hasAssistRewardBefore"] = before_has
        out["hasAssistRewardAfter"] = after_has
        effect = before_has and not after_has
        unchanged = after_has == before_has
        if not effect and not unchanged:
            conflict = f"协助奖励状态发生非预期变化：{before_has}->{after_has}"

    if effect:
        out["originalWriteError"] = status.get("error")
        resolved_by_readback()
        return out
    out["errors"].append(f"写请求失败：{status.get('error')}")
    if conflict:
        out["errors"].append(conflict)
        out["resolution"] = "conflict"
    else:
        out["resolution"] = "confirmed_no_effect"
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
    league_text = ""
    if state.get("leagueId") == 0:
        league_text = "，未加入联盟"
    elif state.get("leagueId") is None:
        league_text = "，联盟状态未知"
    print(
        f"神裁探秘：神裁等级 {state.get('seasonLevel')}，可领挂机 {state.get('coins')} "
        f"（{state.get('hangupMinutes')} 分钟），本周快速领取剩余 "
        f"{state.get('quickWeeklyRemaining')}/{QUICK_WEEKLY_LIMIT} 次，"
        f"本周求助剩余 {state.get('requestRemaining')} 次，本周协助剩余 "
        f"{state.get('helpRemaining')} 次{league_text}，活动日期 {state.get('serverDate') or '未知'}"
    )
    powers = state.get("repeatPowers") or []
    assisted = state.get("assistedTowers") or []
    for t in state.get("towers") or []:
        next_text = f"下一层 {t['nextFloor']}" if t.get("nextFloor") is not None else "暂无可挑战层"
        extra = ""
        tower_id = int(t["towerId"])
        if (t.get("floor") == t.get("openFloor") and int(t.get("openFloor") or 0) > 0):
            extra = "，可重复挑战"
            power = powers[tower_id] if tower_id < len(powers) else 0
            is_assisted = bool(assisted[tower_id]) if tower_id < len(assisted) else False
            if not is_assisted and int(power or 0) > 0:
                extra += f"（最低战力 {int(power)}）"
        print(f"  {t['name']}：{t['floor']}/{t['openFloor']} 层，{next_text}{extra}")
    remaining = state.get("remainingOpenFloors")
    if remaining:
        print(f"  今日可推进层数：{remaining} 层")
    if state.get("hasAssistReward"):
        print("  有可领取的协助奖励")
    assisted = state.get("assistedTowers") or []
    assisted_names = [TOWER_NAMES[i] for i, flag in enumerate(assisted) if flag]
    if assisted_names:
        print("  已获协助通关：" + "、".join(assisted_names))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="神裁探秘标准接口包装（默认只读）")
    ap.add_argument("--op", choices=list(OPS), default="info")
    ap.add_argument("--tower", type=int, default=None, help="塔编号 0..4：0 秩序/1 命运/2 次元/3 终湮/4 希望；默认取首个未完成塔")
    ap.add_argument("--count", type=int, default=1,
                    help="challenge 连续推进层数（--repeat 时为重复挑战次数）；quick-gain 连续快速领取次数（1-20）")
    ap.add_argument("--max-fail-attempts", type=int, default=SAME_LINEUP_MAX_ATTEMPTS,
                    help="challenge 同一层同阵最少尝试次数（默认 10；不得低于 10）")
    ap.add_argument("--challenge-interval-ms", type=int, default=CHALLENGE_INTERVAL_MS_DEFAULT,
                    help="challenge 相邻挑战请求最小间隔毫秒数（默认 6000，等待战斗结算冷却）")
    ap.add_argument("--use-system-training", action="store_true", help="challenge 启用官方 use 系统培训开关")
    ap.add_argument("--repeat", action="store_true",
                    help="challenge 重复挑战已通关的当前最高开放层（官方 isRepeatChallenge，不推进层数）")
    ap.add_argument("--page", type=int, default=0, help="help-list/assist-records 页码（默认 0）")
    ap.add_argument("--all-pages", action="store_true", help="help-list/assist-records 自动翻页汇总")
    ap.add_argument("--uid", type=int, default=None, help="help-member 协助的盟友 uid")
    ap.add_argument("--floor", type=int, default=None,
                    help="help-member 可选：期望的盟友求助层数（来自 help-list 的 f，1..80）")
    ap.add_argument("--allow-overwrite-hangup", action="store_true",
                    help="quick-gain 允许在存在未领取挂机收益时继续（会覆盖未领取收益）")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--confirm-file", default="", help="挑战写前必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（sp0 回包或含 info/formation/serverNow 字段）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--attempt-ledger", default="",
                    help="挑战失败阵容台账路径（省略时放在 --out 同目录 .aoqi-challenge-attempts.json，必须仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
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
    # 每轮写前清空上一次回读状态，避免多轮写入失败时顶层残留旧 stateAfter。
    result["stateAfter"] = None
    result["readbackError"] = None
    result["verifiedByReadback"] = False
    t0 = time.time()
    eval_error = None
    try:
        resp = client.eval(build_action_js(
            req["cmd"], req["payload"], wait_ms,
            generate_ci=bool(req.get("generatesCi", True)),
        ))
    except Exception as exc:
        eval_error = f"{type(exc).__name__}: {exc}"
        resp = {"__error": eval_error, "__evalException": True}
        result["writeEvalError"] = eval_error
    elapsed = round(time.time() - t0, 2)
    status = _classify_action(resp)
    _record_action(result, resp, status)
    # 只要写请求可能已到达服务端就先记为已发送，避免回读失败或异常时误判为未写。
    if status.get("ok") or status.get("ambiguous"):
        result["applied"] = True

    after = None
    readback_error = None
    try:
        t0 = time.time()
        after = _read_live_state(client, args.wait_ms)
        elapsed = round(elapsed + time.time() - t0, 2)
        result["stateAfter"] = after
    except Exception as exc:
        readback_error = f"{type(exc).__name__}: {exc}"
        result["readbackError"] = readback_error
        elapsed = round(elapsed + time.time() - t0, 2)

    outcome = evaluate_outcome(op, plan, before, after, resp, readback_error=readback_error)
    if outcome.get("verifiedByReadback"):
        result["verifiedByReadback"] = True
    if status.get("ambiguous") and outcome.get("verified") and outcome.get("verifiedByReadback"):
        result["ambiguousConfirmedWrite"] = int(result.get("ambiguousConfirmedWrite") or 0) + 1
    outcome["elapsedSec"] = elapsed
    if eval_error:
        outcome["writeEvalError"] = eval_error
    return resp, after, outcome


def _tower_label(ti: Any) -> str:
    idx = _as_int(ti)
    if idx is not None and 1 <= idx <= TOWER_COUNT:
        return TOWER_NAMES[idx - 1]
    return f"第{ti}塔"


def _print_help_list(summary: dict[str, Any]) -> None:
    items = summary.get("items") or []
    hc = summary.get("helpAvailableCount")
    if hc is None:
        hc_text = ""
    elif summary.get("helpAvailableExplicit"):
        hc_text = f"，本周可协助次数 {hc}"
    else:
        hc_text = f"，可协助条数 {hc}（回包缺 hc，按已读取条目 ch 统计）"
    total = summary.get("total", len(items))
    total_text = f"共 {total} 条" if summary.get("totalKnown", True) else f"本页共 {total} 条，总数未知"
    print(f"盟友求助：{summary.get('count', len(items))} 条（{total_text}）{hc_text}")
    for item in items[:5]:
        name = item.get("name") or "未知玩家"
        print(
            f"  {name}（uid={item.get('uid')}）：{_tower_label(item.get('ti'))} 第 {item.get('f')} 层"
            f"{'，可协助' if item.get('ch') else ''}"
        )
    if len(items) > 5:
        print(f"  ……其余 {len(items) - 5} 条已写入结果 JSON")
    if summary.get("truncated"):
        print(
            f"  警告：分页达到最大页码 {summary.get('maxPage', MAX_PAGE)}"
            f"（共 {summary.get('pagesLimit', MAX_PAGES)} 页上限），仍有条目未读取，结果已截断"
        )
    if summary.get("inconsistent"):
        print("  警告：各页返回的显式总数 n 前后不一致")
    if summary.get("incomplete") and not summary.get("truncated"):
        print(
            f"  警告：分页提前结束，已读取 {summary.get('count', len(items))} 条，"
            f"少于显式总数 {summary.get('total')} 条"
        )


def _print_assist_records(summary: dict[str, Any]) -> None:
    items = summary.get("items") or []
    total = summary.get("total", len(items))
    total_text = f"共 {total} 条" if summary.get("totalKnown", True) else f"本页共 {total} 条，总数未知"
    print(f"协助记录：{summary.get('count', len(items))} 条（{total_text}）")
    for item in items[:5]:
        direction = "协助他人" if item.get("d") == "out" else "被协助" if item.get("d") == "in" else "记录"
        name = item.get("name") or "未知玩家"
        print(
            f"  {name}（uid={item.get('uid')}）：{direction} "
            f"{_tower_label(item.get('ti'))} 第 {item.get('f')} 层"
        )
    if len(items) > 5:
        print(f"  ……其余 {len(items) - 5} 条已写入结果 JSON")
    if summary.get("truncated"):
        print(
            f"  警告：分页达到最大页码 {summary.get('maxPage', MAX_PAGE)}"
            f"（共 {summary.get('pagesLimit', MAX_PAGES)} 页上限），仍有条目未读取，结果已截断"
        )
    if summary.get("inconsistent"):
        print("  警告：各页返回的显式总数 n 前后不一致")
    if summary.get("incomplete") and not summary.get("truncated"):
        print(
            f"  警告：分页提前结束，已读取 {summary.get('count', len(items))} 条，"
            f"少于显式总数 {summary.get('total')} 条"
        )


def _print_union_progress(summary: dict[str, Any], plan: dict[str, Any]) -> None:
    members = summary.get("members") or []
    skipped_text = f"，跳过 {summary.get('skipped', 0)} 条无效占位" if summary.get("skipped") else ""
    print(f"{plan.get('towerName') or '联盟进度'}：{summary.get('count', len(members))} 名成员已通关记录{skipped_text}")
    floor_counts = summary.get("floorCounts") or {}
    if floor_counts:
        distribution = "、".join(
            f"{floor}层 {floor_counts[floor]}人"
            for floor in sorted(floor_counts, key=lambda x: int(x), reverse=True)
        )
        print(f"  楼层分布：{distribution}")
    for item in members[:10]:
        print(f"  {item.get('name')}：第 {item.get('floor')} 层")
    if len(members) > 10:
        print(f"  ……其余 {len(members) - 10} 名成员已写入结果 JSON")


def _fetch_paged(client: Any, state: dict[str, Any], op: str,
                 args: argparse.Namespace) -> dict[str, Any]:
    """在线分页读取 help-list 或 assist-records；--all-pages 时自动翻页汇总。"""
    page = int(args.page)
    pages: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    total = 0
    total_known = False
    help_available: int | None = None
    help_available_explicit_seen = False
    truncated = False
    inconsistent = False
    explicit_totals: set[int] = set()
    while page <= MAX_PAGE:
        plan = build_plan(op, state, page=page)
        req = plan["request"]
        resp = client.eval(build_action_js(
            req["cmd"], req["payload"], args.wait_ms, generate_ci=False,
        ))
        if op == "help-list":
            parsed = parse_help_list_response(resp, page=page)
            if parsed["helpAvailableExplicit"]:
                help_available = parsed["helpAvailableCount"]
                help_available_explicit_seen = True
            elif not help_available_explicit_seen:
                help_available = (help_available or 0) + parsed["helpAvailableCount"]
        else:
            parsed = parse_assist_records_response(resp, page=page)
        pages.append(parsed)
        items.extend(parsed["items"])
        if parsed.get("totalExplicit"):
            total_known = True
            explicit_totals.add(parsed["total"])
            if len(explicit_totals) > 1:
                inconsistent = True
            total = max(total, parsed["total"])
        if not args.all_pages or not parsed["items"]:
            break
        if total_known and len(items) >= total:
            break
        if page >= MAX_PAGE:
            truncated = True
            break
        page += 1
    incomplete = bool(
        args.all_pages and total_known and not truncated and len(items) < total
    )
    complete = bool(
        args.all_pages and not truncated and not incomplete and not inconsistent
        and (not total_known or len(items) >= total)
    )
    summary: dict[str, Any] = {
        "page": int(args.page),
        "pages": len(pages),
        "count": len(items),
        "total": max(total, len(items)) if total_known else len(items),
        "totalKnown": total_known,
        "truncated": truncated,
        "incomplete": incomplete,
        "inconsistent": inconsistent,
        "complete": complete,
        "maxPage": MAX_PAGE,
        "pagesLimit": MAX_PAGES,
        "items": items,
    }
    if op == "help-list":
        summary["helpAvailableCount"] = help_available
        summary["helpAvailableExplicit"] = help_available_explicit_seen
    return summary


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    wu = load_write_utils()
    if args.repeat and args.op != "challenge":
        print("错误：--repeat 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.uid is not None and args.op != "help-member":
        print("错误：--uid 仅适用于 --op help-member", file=sys.stderr)
        return 2
    if args.floor is not None and args.op != "help-member":
        print("错误：--floor 仅适用于 --op help-member", file=sys.stderr)
        return 2
    if args.allow_overwrite_hangup and args.op != "quick-gain":
        print("错误：--allow-overwrite-hangup 仅适用于 --op quick-gain", file=sys.stderr)
        return 2
    if args.use_system_training and args.op != "challenge":
        print("错误：--use-system-training 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.tower is not None and args.op not in ("challenge", "request-help", "help-member", "union-progress"):
        print("错误：--tower 不适用于 --op " + args.op, file=sys.stderr)
        return 2
    if args.count != 1 and args.op not in ("quick-gain", "challenge"):
        print("错误：--count 仅适用于 --op challenge 或 --op quick-gain", file=sys.stderr)
        return 2
    if args.page != 0 and args.op not in ("help-list", "assist-records"):
        print("错误：--page 仅适用于 --op help-list 或 --op assist-records", file=sys.stderr)
        return 2
    if args.max_fail_attempts != SAME_LINEUP_MAX_ATTEMPTS and args.op != "challenge":
        print("错误：--max-fail-attempts 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.attempt_ledger and args.op != "challenge":
        print("错误：--attempt-ledger 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.apply and args.op in READONLY_OPS:
        print(f"提示：--op {args.op} 是只读查询，--apply 已忽略。", file=sys.stderr)
        args.apply = False
    if args.op in ("help-list", "assist-records", "union-progress") and args.offline:
        print(f"错误：--op {args.op} 需要在线读取，不能使用 --offline", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.count < 1 or args.count > 20:
        print("错误：--count 必须在 1..20 之间", file=sys.stderr)
        return 2
    lineup_error = CHALLENGE_POLICY.validate_same_lineup_tries(
        args.max_fail_attempts, flag="--max-fail-attempts", maximum=CHALLENGE_POLICY.SAME_LINEUP_MAX_TRIES,
    )
    if lineup_error:
        print(lineup_error, file=sys.stderr)
        return 2
    if args.challenge_interval_ms != CHALLENGE_INTERVAL_MS_DEFAULT and args.op != "challenge":
        print("错误：--challenge-interval-ms 仅适用于 --op challenge", file=sys.stderr)
        return 2
    if args.challenge_interval_ms < 0 or args.challenge_interval_ms > 60000:
        print("错误：--challenge-interval-ms 必须在 0..60000 之间", file=sys.stderr)
        return 2
    if args.page < 0 or args.page > MAX_PAGE:
        print(f"错误：--page 必须在 0..{MAX_PAGE} 之间", file=sys.stderr)
        return 2
    if args.tower is not None and (args.tower < 0 or args.tower >= TOWER_COUNT):
        print(f"错误：--tower 必须在 0..{TOWER_COUNT - 1} 之间", file=sys.stderr)
        return 2
    if args.uid is not None and args.uid <= 0:
        print("错误：--uid 必须为正整数", file=sys.stderr)
        return 2
    if args.floor is not None and (args.floor < 1 or args.floor > FLOORS_PER_TOWER):
        print(f"错误：--floor 必须在 1..{FLOORS_PER_TOWER} 之间", file=sys.stderr)
        return 2
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    if args.all_pages and args.op not in ("help-list", "assist-records"):
        print("错误：--all-pages 仅支持 --op help-list 或 --op assist-records", file=sys.stderr)
        return 2
    local_confirm_summary: dict[str, Any] = {}
    if args.op == "challenge" and args.apply:
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, local_confirm_summary = wu.validate_local_confirm_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
        ledger_path = ""
        if args.op == "challenge":
            ledger_path = args.attempt_ledger or os.path.join(
                os.path.dirname(os.path.abspath(out_path)), ".aoqi-challenge-attempts.json",
            )
            ledger_path = wu.assert_outside_repo(ledger_path, label="挑战尝试台账", repo_root=REPO)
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
        "localConfirm": local_confirm_summary,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "readbackError": None,
        "writeEvalError": None,
        "errors": [],
    }

    client = None
    rounds_verified_by_readback: bool | None = None

    def record_round_verification(outcome: dict[str, Any]) -> None:
        nonlocal rounds_verified_by_readback
        # 已确认未生效且无错误的常规战斗失败/重试尝试不计入最终回读聚合；
        # 已生效、未确认或带错误的轮次仍按 AND 聚合。
        if (outcome.get("verified") is True
                and outcome.get("resolution") == "confirmed_no_effect"
                and not outcome.get("errors")):
            return
        round_verified = bool(outcome.get("verifiedByReadback"))
        rounds_verified_by_readback = (
            round_verified if rounds_verified_by_readback is None
            else bool(rounds_verified_by_readback and round_verified)
        )

    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            if isinstance(raw_state, dict) and isinstance(raw_state.get("response"), dict):
                merged_state = dict(raw_state["response"])
                for key in ("serverNow", "formation", "userId", "leagueId"):
                    if key in raw_state and key not in merged_state:
                        merged_state[key] = raw_state[key]
                raw_state = merged_state
            state = parse_info_response(raw_state)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=11,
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
            page=args.page, allow_overwrite_hangup=bool(args.allow_overwrite_hangup),
            uid=args.uid, repeat=bool(args.repeat),
            help_floor=args.floor if args.op == "help-member" else None,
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
        elif args.op in ("help-list", "assist-records"):
            if client is None:
                raise RuntimeError(f"{args.op} 需要在线读取")
            summary = _fetch_paged(client, state, args.op, args)
            if args.op == "help-list":
                result["helpList"] = summary
            else:
                result["assistRecords"] = summary
            result["ok"] = True
            result["summary"] = summary
        elif args.op == "union-progress":
            if client is None:
                raise RuntimeError("union-progress 需要在线读取")
            req = plan["request"]
            resp = client.eval(build_action_js(
                req["cmd"], req["payload"], args.wait_ms, generate_ci=False,
            ))
            parsed = parse_union_progress_response(resp)
            result["unionProgress"] = parsed
            result["ok"] = True
            result["summary"] = parsed
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            if args.op in ("claim-hangup", "quick-gain", "request-help", "claim-assist", "help-member"):
                current = state
                iterations: list[dict[str, Any]] = []
                max_iters = int(args.count) if args.op == "quick-gain" else 1
                for idx in range(max_iters):
                    cur_plan = build_plan(
                        args.op, current,
                        tower=args.tower if args.op in ("request-help", "help-member") else None,
                        allow_overwrite_hangup=bool(args.allow_overwrite_hangup),
                        uid=args.uid,
                        help_floor=args.floor if args.op == "help-member" else None,
                    )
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
                    record_round_verification(outcome)
                    entry = {
                        "index": idx,
                        "ok": bool(outcome.get("verified") and not outcome.get("errors")),
                        "win": None,
                        "elapsedSec": outcome.get("elapsedSec"),
                        "resolution": outcome.get("resolution"),
                    }
                    for key in ("coinsBefore", "coinsAfter", "quickWeeklyRemainingBefore",
                                "quickWeeklyRemainingAfter", "requestRemainingBefore",
                                "requestRemainingAfter", "helpRemainingBefore",
                                "helpRemainingAfter", "hasAssistRewardBefore",
                                "hasAssistRewardAfter", "uid", "ti", "floor",
                                "serverCode", "serverDollar"):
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
                    if args.op != "quick-gain":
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
                        "stateAfter": result.get("stateAfter"),
                    }
            elif args.op == "challenge":
                current = state
                cleared: list[dict[str, Any]] = []
                repeated: list[dict[str, Any]] = []
                attempts_log: list[dict[str, Any]] = []
                failed_floor = None
                stop_reason = None
                state_after_confirmed = True
                result["verified"] = False
                max_floors = int(args.count)
                max_attempts = CHALLENGE_POLICY.require_same_lineup_tries(
                    args.max_fail_attempts, flag="--max-fail-attempts",
                    maximum=CHALLENGE_POLICY.SAME_LINEUP_MAX_TRIES,
                )
                lineup_key = CHALLENGE_POLICY.challenge_lineup_key(state.get("formation"))
                attempt_ledger = CHALLENGE_POLICY.load_attempt_ledger(ledger_path)
                while (len(repeated) if args.repeat else len(cleared)) < max_floors:
                    cur_plan = build_plan(
                        "challenge", current, tower=args.tower,
                        use_system_training=bool(args.use_system_training),
                        repeat=bool(args.repeat),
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
                    repeat_challenge = bool(cur_plan.get("repeatChallenge"))
                    exhausted = CHALLENGE_POLICY.find_exhausted_lineup(
                        attempt_ledger, activity="seasonpves4", tower_id=tower_id,
                        floor=target_floor, lineup_key=lineup_key,
                    )
                    if exhausted and not repeat_challenge:
                        reason = (
                            f"{cur_plan['towerName']}第{target_floor}层该阵容已验证不可行"
                            f"（此前同阵刷满 {exhausted.get('attempts')} 次仍失败），禁止原样重复尝试；"
                            "请更换未验证阵容，或先只读查询官方通用挑战攻略再回退/校准/求解"
                        )
                        if not cleared and not attempts_log:
                            result["blocked"] = True
                            result["ok"] = True
                            result["summary"] = {"blockedReasons": [reason], "exhaustedLineup": exhausted}
                        else:
                            stop_reason = reason
                        break
                    before = current
                    floor_cleared = False
                    for attempt in range(1, max_attempts + 1):
                        if attempts_log and args.challenge_interval_ms > 0:
                            time.sleep(args.challenge_interval_ms / 1000.0)
                        resp, after, outcome = _write_and_verify(
                            client, result, "challenge", cur_plan, before, args,
                        )
                        record_round_verification(outcome)
                        floor_before_entry = int(before["floors"][tower_id])
                        floor_after_entry = (
                            int(after["floors"][tower_id]) if after is not None else None
                        )
                        if repeat_challenge:
                            attempt_ok = bool(
                                outcome.get("verified") and not outcome.get("errors")
                                and not outcome.get("serviceFailure")
                                and outcome.get("win")
                                and outcome.get("resolution") == "confirmed_effect"
                            )
                        else:
                            attempt_ok = bool(
                                outcome.get("verified") and not outcome.get("errors")
                                and not outcome.get("serviceFailure")
                                and outcome.get("win")
                                and floor_after_entry == floor_before_entry + 1
                            )
                        entry = {
                            "towerId": tower_id,
                            "towerName": cur_plan["towerName"],
                            "floor": target_floor,
                            "attempt": attempt,
                            "repeatChallenge": repeat_challenge,
                            "ok": attempt_ok,
                            "win": outcome.get("win"),
                            "floorBefore": floor_before_entry,
                            "floorAfter": floor_after_entry,
                            "elapsedSec": outcome.get("elapsedSec"),
                            "resolution": outcome.get("resolution"),
                            "serviceFailure": bool(outcome.get("serviceFailure")),
                            "retryableFailure": bool(outcome.get("retryableFailure")),
                            "serverCode": outcome.get("serverCode"),
                            "serverDollar": outcome.get("serverDollar"),
                            "errors": list(outcome.get("errors") or []),
                        }
                        attempts_log.append(entry)
                        result["errors"].extend(entry["errors"])
                        if after is None:
                            state_after_confirmed = False
                        else:
                            state_after_confirmed = True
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
                        if (repeat_challenge and entry["win"]
                                and entry["resolution"] == "confirmed_effect"):
                            repeated.append({
                                "towerId": tower_id,
                                "towerName": cur_plan["towerName"],
                                "floor": target_floor,
                                "attempts": attempt,
                                "elapsedSec": entry["elapsedSec"],
                            })
                            current = after
                            floor_cleared = True
                            print(
                                f"[{dt.datetime.now().strftime('%H:%M:%S')}] 重复挑战胜利 "
                                f"{cur_plan['towerName']} 第{target_floor}层"
                                f"（第{attempt}次，耗时 {entry['elapsedSec']}s，层数保持 "
                                f"{after['floors'][tower_id]}/{after['towers'][tower_id]['openFloor']}）",
                                flush=True,
                            )
                            break
                        if (not repeat_challenge and entry["win"]
                                and entry["floorAfter"] > entry["floorBefore"]):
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
                        if entry["win"] and not repeat_challenge:
                            result["verified"] = False
                            stop_reason = f"{cur_plan['towerName']}第{target_floor}层层数未推进"
                            break
                        if entry["serviceFailure"]:
                            print(
                                f"[{dt.datetime.now().strftime('%H:%M:%S')}] 战斗服务失败 "
                                f"{cur_plan['towerName']} 第{target_floor}层 "
                                f"第{attempt}/{max_attempts}次（耗时 {entry['elapsedSec']}s，回读层数未推进，继续尝试）",
                                flush=True,
                            )
                            current = after
                            continue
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
                                "repeatChallenge": repeat_challenge,
                            }
                            if lineup_key:
                                CHALLENGE_POLICY.record_exhausted_lineup(
                                    ledger_path, activity="seasonpves4", tower_id=tower_id,
                                    floor=target_floor, lineup_key=lineup_key,
                                    attempts=max_attempts, tower_name=cur_plan["towerName"],
                                )
                                result["attemptLedgerPath"] = ledger_path
                                result["exhaustedLineupKey"] = lineup_key
                            result["errors"].append(CHALLENGE_POLICY.exhaustion_message(
                                f"{cur_plan['towerName']}第{target_floor}层", max_attempts,
                            ))
                        break
                result["clearedFloors"] = cleared
                result["clearedCount"] = len(cleared)
                result["repeatedFloors"] = repeated
                result["repeatCount"] = len(repeated)
                result["attempts"] = attempts_log
                result["attemptCount"] = len(attempts_log)
                result["floorsBefore"] = state["floors"]
                result["floorsAfter"] = current["floors"]
                result["floorsAfterConfirmed"] = state_after_confirmed
                result["stateAfter"] = current if state_after_confirmed else None
                result["verified"] = bool((cleared or repeated) and not result["errors"])
                if failed_floor:
                    result["failedFloor"] = failed_floor
                if stop_reason:
                    result["stopReason"] = stop_reason
                if result.get("blocked"):
                    pass
                elif result["errors"]:
                    result["ok"] = False
                else:
                    result["ok"] = bool(result.get("applied") or not (cleared or repeated))
                challenge_summary = {
                    "applied": bool(result.get("applied")),
                    "clearedCount": len(cleared),
                    "clearedFloors": cleared,
                    "repeatCount": len(repeated),
                    "repeatedFloors": repeated,
                    "repeatChallenge": bool(args.repeat),
                    "attemptCount": len(attempts_log),
                    "floorsAfter": current["floors"],
                    "floorsAfterConfirmed": state_after_confirmed,
                    "stopReason": stop_reason,
                }
                if result.get("blocked") and isinstance(result.get("summary"), dict):
                    challenge_summary["blockedReasons"] = list(
                        result["summary"].get("blockedReasons") or []
                    )
                    if result["summary"].get("exhaustedLineup"):
                        challenge_summary["exhaustedLineup"] = result["summary"]["exhaustedLineup"]
                result["summary"] = challenge_summary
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
    wu.finalize_write_result(
        result, action="请先只读复核单写结果",
        verified_by_readback=rounds_verified_by_readback,
    )
    wu.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        _print_info(result.get("summary") or {})
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif args.op == "help-list":
        _print_help_list(result.get("summary") or {})
    elif args.op == "assist-records":
        _print_assist_records(result.get("summary") or {})
    elif args.op == "union-progress":
        _print_union_progress(result.get("summary") or {}, result.get("plan") or {})
    elif not args.apply:
        req = (result.get("plan") or {}).get("request") or {}
        payload = dict(req.get("payload") or {})
        if req.get("generatesCi"):
            payload["ci"] = "<ActUtil.getNewChangeSetId()>"
        print(f"预览请求：{result.get('command')} {json.dumps(payload, ensure_ascii=False)}")
    else:
        summary = result.get("summary") or {}
        if args.op == "challenge":
            repeat_text = (f"，重复挑战胜利 {summary.get('repeatCount', 0)} 次"
                           if summary.get("repeatChallenge") else "")
            print(
                f"执行结果：ok={result.get('ok')} 通关 {summary.get('clearedCount', 0)} 层{repeat_text}，"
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
