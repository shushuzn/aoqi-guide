"""神裁探秘协议解析：服务端日期/楼层开放计算、响应解析与严格字段校验。"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any

from ..core import write_utils as WRITE_UTILS
from ..core.parsing import to_int_reject_bool as _as_int
from .seasonpves4_eval import FLOORS_PER_TOWER, TOWER_COUNT, TOWER_NAMES

CMD_INFO = "1008_20261231_sp0"

QUICK_HOURS = 8
QUICK_WEEKLY_LIMIT = 3


CST = dt.timezone(dt.timedelta(hours=8))

# 官方 `SPVES4Config.BOSS_PLAN` 的每塔开放批次（最后层号, 开放日期 YYYYMMDD）。
TOWER_OPEN_SCHEDULE: dict[int, tuple[tuple[int, str], ...]] = {
    0: ((60, "20261231"), (80, "20270108")),
    1: ((40, "20261231"), (60, "20270108"), (80, "20270115")),
    2: ((20, "20270108"), (40, "20270115"), (60, "20270122"), (80, "20270129")),
    3: ((20, "20270115"), (40, "20270122"), (60, "20270129"), (80, "20270205")),
    4: ((20, "20270122"), (40, "20270129"), (80, "20270205")),
}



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
