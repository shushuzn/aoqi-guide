# -*- coding: utf-8 -*-
"""每日签到与每日活跃的纯状态归一化与计划生成。

只做数据校验、状态整理与请求计划构造，不访问文件、浏览器或网络；
协议请求发送与写后回读留在 scripts/aoqi-daily.py。
"""
from __future__ import annotations

import re
from typing import Any

from .daily_select import SIGN_ALL_DAYS, SIGN_PET_OPTION_SPECS, SIGN_REWARD_TYPES, SIGN_REWARDS

SIGN_EXT = "SignGetPrize"
SIGN_ACT_ID = 5784
SIGN_CMD_INFO = "1019_0"
SIGN_CMD_BONUS = "1019_1"
SIGN_CMD_SIGN = "1019_4"
DAILY_EXT = "TimelinessActExtension"
DAILY_CMD_INFO = "1008_20170623_dt_0"
DAILY_CMD_DAY = "1008_20170623_dt_1"
DAILY_CMD_WEEK = "1008_20170623_dt_2"
DAILY_DAY_THRESHOLDS = [10, 20, 30, 60, 100]
DAILY_WEEK_THRESHOLDS = [150, 300, 600, 900, 1200]
DAILY_ERRORS = {
    -4: "已经获得了这个奖励",
    -2: "参数有误",
    -3: "活跃值不够",
    -12345: "今天有点疲劳，明天再来领取",
}


def is_nonfatal_dollar(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parts = [x.strip() for x in value.split("#")]
    return bool(parts) and all(re.match(r"^3-", p) for p in parts)


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    return None


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def _as_bool_list(value: Any) -> list[bool] | None:
    if not isinstance(value, list):
        return None
    out = []
    for item in value:
        b = _as_bool(item)
        if b is None:
            return None
        out.append(bool(b))
    return out


def _strict_pet_int(value: Any, label: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or value is None:
        raise RuntimeError(f"{label} 缺失或类型非法：{value!r}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
    else:
        raise RuntimeError(f"{label} 必须是整数：{value!r}")
    if positive and num <= 0:
        raise RuntimeError(f"{label} 必须为正整数：{value!r}")
    if not positive and num < 0:
        raise RuntimeError(f"{label} 必须为非负整数：{value!r}")
    return num


def normalize_bag_pets(bag_pets: Any) -> list[dict[str, Any]]:
    """严格校验签到背包精灵列表，畸形条目不得静默跳过。"""
    if bag_pets is None:
        return []
    if not isinstance(bag_pets, list):
        raise RuntimeError("签到背包精灵列表必须是数组")
    out: list[dict[str, Any]] = []
    for idx, p in enumerate(bag_pets):
        if not isinstance(p, dict):
            raise RuntimeError(f"签到背包精灵[{idx}] 必须是对象")
        rec = dict(p)
        rec["id"] = _strict_pet_int(p.get("id"), f"签到背包精灵[{idx}].id", positive=True)
        rec["raceId"] = _strict_pet_int(p.get("raceId"), f"签到背包精灵[{idx}].raceId", positive=True)
        level_raw = p.get("level")
        rec["level"] = 0 if level_raw is None else _strict_pet_int(
            level_raw, f"签到背包精灵[{idx}].level", positive=False)
        rec["name"] = str(p.get("name") or "")
        rec["bag"] = str(p.get("bag") or "pack")
        if "reachCombo" in p and p.get("reachCombo") is not None and not isinstance(p.get("reachCombo"), bool):
            raise RuntimeError(f"签到背包精灵[{idx}].reachCombo 必须是布尔值或 null：{p.get('reachCombo')!r}")
        if "reachComboError" in p and p.get("reachComboError") is not None and not isinstance(p.get("reachComboError"), str):
            raise RuntimeError(f"签到背包精灵[{idx}].reachComboError 必须是字符串：{p.get('reachComboError')!r}")
        out.append(rec)
    return out


def normalize_sign_state(raw: Any, pet_names: dict | None = None,
                         bag_pets: list | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"签到查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("签到查询 1019_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"签到查询 1019_0 失败：{raw['__error']}")
    if raw.get("$") is not None and not is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"签到查询 1019_0 服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"签到查询 1019_0 返回失败：r={raw.get('r')}")
    sign_days = _as_int(raw.get("t"))
    today_signed = _as_bool(raw.get("hs"))
    if sign_days is None or today_signed is None:
        raise RuntimeError(f"签到状态缺少 t/hs：{raw!r}")
    pet_open = _as_bool_list(raw.get("po")) or []
    pet_get = _as_bool_list(raw.get("pg")) or []
    prizes = []
    for rule in SIGN_REWARDS:
        si = int(rule["serverIndex"])
        slot = raw.get(f"b{si}")
        claimed = None
        if isinstance(slot, dict):
            claimed = _as_bool(slot.get("oo"))
        kind = SIGN_REWARD_TYPES.get(int(rule["type"]), "fixed")
        prize = {
            "day": int(rule["day"]),
            "serverIndex": si,
            "type": int(rule["type"]),
            "kind": kind,
            "desc": rule["desc"],
            "claimed": claimed,
            "eligible": sign_days >= int(rule["day"]),
        }
        if kind == "select":
            prize["optionCount"] = (2 if int(rule["day"]) in (2, 4, 6, 8, 10)
                                     else len(SIGN_PET_OPTION_SPECS) + 1)
        prize["claimableFixed"] = bool(prize["eligible"] and kind == "fixed" and claimed is False)
        prize["needsSelect"] = bool(prize["eligible"] and kind == "select" and claimed is False)
        prizes.append(prize)
    return {
        "signDays": sign_days,
        "allSignDays": SIGN_ALL_DAYS,
        "todaySigned": bool(today_signed),
        "prizes": prizes,
        "claimableFixed": [p for p in prizes if p["claimableFixed"]],
        "needsSelect": [p for p in prizes if p["needsSelect"]],
        "unknownFixed": [p["serverIndex"] for p in prizes
                         if p["eligible"] and p["kind"] == "fixed" and p["claimed"] is None],
        "petOpen": pet_open,
        "petGet": pet_get,
        "petNames": dict(pet_names or {}),
        "bagPets": normalize_bag_pets(bag_pets),
    }


def normalize_daily_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"每日活跃查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("每日活跃查询 1008_20170623_dt_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"每日活跃查询失败：{raw['__error']}")
    if raw.get("$") is not None and not is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"每日活跃查询服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"每日活跃查询返回失败：r={raw.get('r')}")
    day_active = _as_int(raw.get("av"))
    week_active = _as_int(raw.get("wav"))
    if day_active is None or week_active is None:
        raise RuntimeError(f"每日活跃状态缺少 av/wav：{raw!r}")
    bi = raw.get("bi")
    wbi = raw.get("wbi")
    if not isinstance(bi, list) or not isinstance(wbi, list):
        raise RuntimeError("每日活跃状态缺少 bi/wbi 数组")

    def parse_prizes(states: list[Any], thresholds: list[int], prefix: str) -> list[dict[str, Any]]:
        out = []
        for idx, threshold in enumerate(thresholds):
            claimed = bool(states[idx]) if idx < len(states) else False
            out.append({
                "index": idx,
                "threshold": int(threshold),
                "claimed": claimed,
                "eligible": (day_active if prefix == "day" else week_active) >= int(threshold),
                "claimable": bool(
                    not claimed and (day_active if prefix == "day" else week_active) >= int(threshold)
                ),
            })
        return out

    day_prizes = parse_prizes(bi, DAILY_DAY_THRESHOLDS, "day")
    week_prizes = parse_prizes(wbi, DAILY_WEEK_THRESHOLDS, "week")
    return {
        "dayActiveValue": day_active,
        "weekActiveValue": week_active,
        "dayPrizes": day_prizes,
        "weekPrizes": week_prizes,
        "claimableDay": [p for p in day_prizes if p["claimable"]],
        "claimableWeek": [p for p in week_prizes if p["claimable"]],
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取每日/签到状态失败：{error or raw!r}")
    if raw.get("bagPets") is not None and not isinstance(raw.get("bagPets"), list):
        raise RuntimeError("读取每日/签到状态失败：bagPets 必须是数组")
    bag_pets = raw.get("bagPets") or []
    return {
        "sign": normalize_sign_state(
            raw.get("sign"),
            raw.get("petNames") if isinstance(raw.get("petNames"), dict) else None,
            bag_pets,
        ),
        "daily": normalize_daily_state(raw.get("daily")),
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    sign = state["sign"]
    daily = state["daily"]
    return {
        "sign": {
            "signDays": sign["signDays"],
            "allSignDays": sign["allSignDays"],
            "todaySigned": sign["todaySigned"],
            "claimableFixed": sign["claimableFixed"],
            "needsSelect": sign["needsSelect"],
            "unknownFixed": sign["unknownFixed"],
            "prizes": sign["prizes"],
        },
        "daily": {
            "dayActiveValue": daily["dayActiveValue"],
            "weekActiveValue": daily["weekActiveValue"],
            "claimableDay": daily["claimableDay"],
            "claimableWeek": daily["claimableWeek"],
            "dayPrizes": daily["dayPrizes"],
            "weekPrizes": daily["weekPrizes"],
        },
    }



def make_sign_plan(sign_state: dict[str, Any]) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "sign",
        "allowed": False,
        "blockedReasons": [],
        "request": None,
        "needsWrite": False,
        "signDaysBefore": sign_state.get("signDays"),
        "todaySignedBefore": sign_state.get("todaySigned"),
    }
    if sign_state.get("todaySigned") is True:
        plan["blockedReasons"].append("今日已签到，无需重复签到")
    elif int(sign_state.get("signDays") or 0) >= SIGN_ALL_DAYS:
        plan["blockedReasons"].append(f"签到天数已达 {SIGN_ALL_DAYS} 天，无需继续签到")
    else:
        plan["request"] = {
            "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_SIGN,
            "payload": {"ai": SIGN_ACT_ID, "name": "sign"}, "withCi": False,
        }
        plan["needsWrite"] = True
        plan["allowed"] = True
    return plan


def make_claim_plan(sign_state: dict[str, Any], daily_state: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    blocked: list[str] = []
    if sign_state.get("unknownFixed"):
        blocked.append(
            "签到固定奖励领取状态无法确认（缺少 bX.oo）：serverIndex="
            + ",".join(str(x) for x in sign_state["unknownFixed"])
        )
    for prize in daily_state.get("claimableDay") or []:
        items.append({
            "kind": "dailyDay",
            "label": f"今日活跃 {prize['threshold']} 档（index {prize['index']}）",
            "index": int(prize["index"]),
            "threshold": int(prize["threshold"]),
            "request": {
                "type": "xt", "ext": DAILY_EXT, "cmd": DAILY_CMD_DAY,
                "payload": {"bi": int(prize["index"])}, "withCi": True,
            },
        })
    for prize in daily_state.get("claimableWeek") or []:
        items.append({
            "kind": "dailyWeek",
            "label": f"本周活跃 {prize['threshold']} 档（index {prize['index']}）",
            "index": int(prize["index"]),
            "threshold": int(prize["threshold"]),
            "request": {
                "type": "xt", "ext": DAILY_EXT, "cmd": DAILY_CMD_WEEK,
                "payload": {"bi": int(prize["index"])}, "withCi": True,
            },
        })
    for prize in sign_state.get("claimableFixed") or []:
        items.append({
            "kind": "signFixed",
            "label": f"签到第 {prize['day']} 天 {prize['desc']}（bi {prize['serverIndex']}）",
            "index": int(prize["serverIndex"]),
            "day": int(prize["day"]),
            "request": {
                "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_BONUS,
                "payload": {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"])}, "withCi": True,
            },
        })
    pending_select = list(sign_state.get("needsSelect") or [])
    return {
        "op": "claim",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "items": items,
        "needsWrite": bool(items) and not blocked,
        "pendingSelect": [
            {"day": p["day"], "serverIndex": p["serverIndex"], "desc": p["desc"], "kind": "select"}
            for p in pending_select
        ],
        "needsSignToday": not bool(sign_state.get("todaySigned")),
    }

