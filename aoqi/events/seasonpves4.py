"""神裁探秘（seasonpves4）核心解析、规划、结算与读写编排。

从 `scripts/aoqi-seasonpves4.py` 迁入的公共实现；脚本保留原始模块说明、
`load_api_module` 可注入入口与 `main` CLI 调度，并通过静态导入兼容导出全部核心接口。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import time
from typing import Any

from aoqi.core.parsing import to_bool_strict_zero_one as _as_bool  # noqa: F401
from aoqi.core.parsing import to_int_reject_bool as _as_int

from .. import challenge_policy as CHALLENGE_POLICY
from .. import write_utils as WRITE_UTILS
from .seasonpves4_eval import (  # noqa: E402,F401
    ERROR_MESSAGES,
    FLOORS_PER_TOWER,
    TOWER_COUNT,
    TOWER_NAMES,
    _challenge_win,
    _classify_action,
    _readback_error_text,
    _require_int_value,
    evaluate_outcome,
)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "scripts")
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
    wu = WRITE_UTILS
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
