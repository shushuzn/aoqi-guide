#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""排位赛（QualifyingCompetitionService，协议 16_6_*）只读预览与单局出战包装。

协议来源：H5 客户端 `js/activities/20261203/qualifyingcompetitionservice.js`
中的 `QCClient` / `QCController` / `QCFightPanel`：

- 只读状态 `16_6_0`：返回赛季信息（`wp/lt/lmt/tc/st/ws/wc/sc/ur/isk/ebs/lst/islsk/ifo`）
  与当前守阵 `dinfo`（`p.cf.ps`、`p.cf.zdl`、`p.sp`、`bi`）。客户端把它包装为
  `AQLib.Dictionary` 的 `info` 与 `defend`，其中 `info` 是整包，`defend` 是 `dinfo`。
- 匹配 `16_6_5`：无 payload；服务端成功推送 `16_6_11`（对手信息，含 `rn/rs/score/isk/p/lmt`）；
  匹配超时推送 `16_6_13`；取消匹配 `16_6_6`（无 payload）。
- 准备出战 `16_6_7`：payload `{ci, to}`；客户端 `QCFightPanel.sendReadyMsg` 传 `to=null`，
  `ci` 来自 `InteractHelper.getNewChangeSetId()`（`ActUtil.getNewChangeSetId()`）；
  服务端战斗结束推送 `16_6_12`（`rec/as/ds/nr/newStar/newScore/isk/gc/br` 等；
  `r=-104` 表示对方离开，不计胜负）；准备超时/取消推送 `16_6_13`。
- 认输/退出 `16_6_14`：匹配成功但未完成时清理对局。

安全约束：
1. 默认只读预览，不发送任何写命令；
2. `--apply` 才执行一局（匹配→准备→等待结果→回读 `16_6_0`），且必须提供 `--user-said`；
3. 写前校验守阵已设置、排位开放时间与匹配冷却，脚本不会自动改守阵或改阵；
4. 匹配超时按官方 120 秒逻辑自动发送 `16_6_6` 取消，准备/结果超时发送 `16_6_14`；
5. 结果只写仓库外 JSON，不提交账号数据。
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_qualifying", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-qualifying.json")

EXT_NAME = "ArenaExtension"
CMD_GET_INFO = "16_6_0"
CMD_MATCH = "16_6_5"
CMD_CANCEL_MATCH = "16_6_6"
CMD_READY = "16_6_7"
CMD_GIVE_UP = "16_6_14"
EVENT_MATCHED = "16_6_11"
EVENT_FINISH = "16_6_12"
EVENT_TIMEOUT = "16_6_13"

MATCH_CD_MS = 20000
MATCH_TIMEOUT_SEC = 130
READY_TIMEOUT_SEC = 130

ERR_MESSAGES = {
    -101: "不存在的战斗结果",
    -102: "服务暂停",
    -103: "不在匹配中",
    -104: "对方已经离开",
    -105: "不存在该玩家",
    -106: "设置阵型失败",
    -107: "获取排行榜错误",
    -108: "已经获得",
    -109: "没有奖励",
    -110: "参数错误",
    -111: "领取错误",
    -113: "app错误",
    -116: "已经在匹配到玩家了，无法取消",
    -117: "正在匹配中",
    -119: "没有邀请该玩家",
    -120: "不在比赛时间内，无法进行匹配和邀请",
    -126: "匹配过于频繁，请稍后再试",
}

RANK_RANGES = [
    (0, "无段位", (0,)),
    (1, "白银3", (1, 2, 3)),
    (2, "白银2", (4, 5, 6)),
    (3, "白银1", (7, 8, 9)),
    (4, "黄金3", (10, 11, 12)),
    (5, "黄金2", (13, 14, 15)),
    (6, "黄金1", (16, 17, 18)),
    (7, "钻石4", (19, 20, 21)),
    (8, "钻石3", (22, 23, 24)),
    (9, "钻石2", (25, 26, 27)),
    (10, "钻石1", (28, 29, 30)),
    (11, "传说", (31,)),
    (12, "王者", (31,)),
]

CMD_MAP = {
    "info": CMD_GET_INFO,
    "match": CMD_MATCH,
    "cancelMatch": CMD_CANCEL_MATCH,
    "ready": CMD_READY,
    "giveUp": CMD_GIVE_UP,
    "matchSuccess": EVENT_MATCHED,
    "finish": EVENT_FINISH,
    "timeout": EVENT_TIMEOUT,
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_qualifying", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 aoqi-api.py：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_challenge_module() -> Any:
    path = os.path.join(HERE, "aoqi-challenge.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_for_qualifying", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 aoqi-challenge.py：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_battle_summary(br: Any, *, my_name: str | None = None) -> dict[str, Any]:
    return load_challenge_module().build_battle_report(br, my_name=my_name)


def format_battle_summary(report: dict[str, Any]) -> str:
    teams = {t.get("side"): t for t in report.get("teams") or [] if isinstance(t, dict)}
    me = teams.get("me") or {}
    rival = teams.get("rival") or {}
    damage = report.get("damageTotal") or {}
    parts = [
        f"战斗摘要：我方 {me.get('name') or '-'}（{me.get('unitCount', 0)}只/存活{me.get('aliveAtEnd', 0)}，"
        f"战力{me.get('power', 0)}/速度{me.get('speed', 0)}） vs 对手 {rival.get('name') or '-'}"
        f"（{rival.get('unitCount', 0)}只/存活{rival.get('aliveAtEnd', 0)}，战力{rival.get('power', 0)}/速度{rival.get('speed', 0)}）；"
        f"动作 {report.get('actionCount', 0)}，回合 {report.get('turnCount', 0)}，"
        f"伤害 我方{damage.get('me', 0)} / 对手{damage.get('rival', 0)}"
    ]
    top_hits = report.get("topHits") or []
    if top_hits:
        top = top_hits[0]
        parts.append(
            f"最高单次：{top.get('sourceName')} → {top.get('targetName')} {top.get('damage')}"
        )
    deaths = report.get("deaths") or []
    revives = report.get("revives") or []
    top_units = report.get("topDamageUnits") or []
    if top_units:
        top_unit = top_units[0]
        parts.append(
            f"最高输出单位：{top_unit.get('name')} 伤害 {top_unit.get('damageDealt')}"
            f"（承伤 {top_unit.get('damageTaken')}，死亡 {top_unit.get('deathCount', 0)} 次）"
        )
    parts.append(f"死亡事件 {report.get('deathCount', len(deaths))}，复活事件 {report.get('reviveCount', len(revives))}")
    if deaths:
        names = "、".join(str(d.get("unitName") or "") for d in deaths[:4])
        parts.append(f"阵亡：{names}")
    if revives:
        names = "、".join(str(r.get("unitName") or "") for r in revives[:4])
        parts.append(f"复活：{names}")
    return "；".join(parts)


def format_actual_battle_comparison(comparison: dict[str, Any]) -> str:
    power_gap = comparison.get("powerGap")
    speed_gap = comparison.get("speedGap")
    parts = [
        f"实战面板对比：我方 {comparison.get('myTeam') or '-'} 战力 {comparison.get('myPower', 0)}/"
        f"速度 {comparison.get('mySpeed', 0)} vs 对手 {comparison.get('rivalTeam') or '-'} 战力 "
        f"{comparison.get('rivalPower', 0)}/速度 {comparison.get('rivalSpeed', 0)}",
        f"战力差 {power_gap:+d}" if isinstance(power_gap, int) else "战力差 -",
        f"速度差 {speed_gap:+d}" if isinstance(speed_gap, int) else "速度差 -",
        f"存活 {comparison.get('myAliveAtEnd')}/{comparison.get('myUnitCount')} vs "
        f"{comparison.get('rivalAliveAtEnd')}/{comparison.get('rivalUnitCount')}",
    ]
    return "；".join(parts)


def _as_int(value: Any, default: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return False


def rank_info(stars: Any, king_tier: bool = False) -> dict[str, Any]:
    star_num = _as_int(stars, 0) or 0
    if star_num <= 0:
        return {"id": 0, "name": "无段位", "stars": star_num}
    if star_num >= 31:
        return {"id": 12 if king_tier else 11, "name": "王者" if king_tier else "传说", "stars": star_num}
    for rid, name, ranges in RANK_RANGES:
        if star_num in ranges:
            start = min(ranges)
            return {"id": rid, "name": name, "stars": star_num, "starInRank": star_num - start + 1}
    return {"id": -1, "name": "未知段位", "stars": star_num}


def error_text_from_r(r: Any, raw: dict[str, Any] | None = None) -> str:
    code = _as_int(r)
    if code is None:
        return f"服务器返回失败 r={r!r}"
    text = ERR_MESSAGES.get(code, "未知错误")
    detail = f"服务器返回失败 r={code}（{text}）"
    if code == -126 and isinstance(raw, dict) and raw.get("mst") is not None:
        detail += f" mst={raw.get('mst')}"
    return detail


def classify_ack(resp: Any) -> dict[str, Any]:
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=False)


def ack_error_text(resp: Any) -> str | None:
    status = classify_ack(resp)
    if status.get("ok"):
        return None
    return WRITE_UTILS.write_resp_error_text(
        resp,
        status,
        empty_text="回包不是对象",
        timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常",
        missing_r_text="回包缺少 r",
        r_formatter=lambda r: error_text_from_r(r, resp if isinstance(resp, dict) else None),
    )


def normalize_read_envelope(envelope: Any, *, now_ms: int | None = None) -> dict[str, Any]:
    """归一化 `16_6_0` 只读回包与前端服务器时间。"""
    if not isinstance(envelope, dict):
        raise RuntimeError(f"排位赛状态查询回包不是对象：{envelope!r}")
    if envelope.get("__error"):
        raise RuntimeError(f"排位赛状态查询失败：{envelope['__error']}")
    raw = envelope.get("resp") if isinstance(envelope.get("resp"), dict) else envelope
    if raw.get("__timeout"):
        raise RuntimeError("排位赛状态查询 16_6_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"排位赛状态查询 16_6_0 失败：{raw['__error']}")
    if raw.get("$") is not None:
        raise RuntimeError(f"排位赛状态查询 16_6_0 服务端异常：$={raw['$']}")
    r_value = raw.get("r")
    if r_value not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"排位赛状态查询 16_6_0 {error_text_from_r(r_value, raw)}")

    server_now = _as_int(envelope.get("serverNowMs"), now_ms) or int(time.time() * 1000)
    server_hour = dt.datetime.fromtimestamp(server_now / 1000, tz=dt.timezone.utc).astimezone(
        dt.timezone(dt.timedelta(hours=8))
    ).hour

    stars = _as_int(raw.get("st"), 0) or 0
    king_tier = _as_bool(raw.get("isk"))
    dinfo = raw.get("dinfo") if isinstance(raw.get("dinfo"), dict) else {}
    p = dinfo.get("p") if isinstance(dinfo.get("p"), dict) else {}
    cf = p.get("cf") if isinstance(p.get("cf"), dict) else {}
    ps = str(cf.get("ps") or "") if isinstance(cf, dict) else ""
    slot_values = [seg.strip() for seg in ps.split("#")] if ps.strip() else []
    filled_slot_values = [seg for seg in slot_values if seg not in {"", "0", "-1"}]
    filled_slots = len(filled_slot_values)
    has_formation = filled_slots > 0
    slot_count = len(slot_values)
    empty_slots = max(0, slot_count - filled_slots) if slot_values else 0
    empty_slot_indexes = [
        idx + 1 for idx, seg in enumerate(slot_values) if seg in {"", "0", "-1"}
    ]
    slot_counts: dict[str, int] = {}
    for seg in filled_slot_values:
        slot_counts[seg] = slot_counts.get(seg, 0) + 1
    duplicate_slot_ids = sorted(seg for seg, count in slot_counts.items() if count > 1)
    lmt = _as_int(raw.get("lmt"), 0) or 0
    cooldown_remaining = 0
    if lmt > 0:
        cooldown_remaining = max(0, int((lmt + MATCH_CD_MS - server_now + 999) // 1000))
    blocked_hour = (server_hour > 4 and server_hour < 8) or server_hour >= 22 or server_hour < 3

    return {
        "raw": raw,
        "serverNowMs": server_now,
        "serverHour": server_hour,
        "withinOpenHours": not blocked_hour,
        "weekProgress": _as_int(raw.get("wp"), 0) or 0,
        "totalBeLegend": _as_int(raw.get("lt"), 0) or 0,
        "matchCooldownAt": lmt,
        "matchCooldownRemainingSec": cooldown_remaining,
        "totalFights": _as_int(raw.get("tc"), 0) or 0,
        "wins": _as_int(raw.get("wc"), 0) or 0,
        "winStreak": _as_int(raw.get("ws"), 0) or 0,
        "stars": stars,
        "score": _as_int(raw.get("sc"), 0) or 0,
        "personalRank": _as_int(raw.get("ur"), 0) or 0,
        "kingTier": king_tier,
        "everBestStar": _as_int(raw.get("ebs"), 0) or 0,
        "firstIn": _as_bool(raw.get("ifo")),
        "lastSeasonStar": _as_int(raw.get("lst"), 0) or 0,
        "lastSeasonKing": _as_bool(raw.get("islsk")),
        "rank": rank_info(stars, king_tier),
        "defendFormation": {
            "hasFormation": has_formation,
            "name": str(p.get("n") or ""),
            "power": _as_int(cf.get("zdl"), _as_int(p.get("zdl"), 0)) or 0,
            "speed": _as_int(p.get("sp"), 0) or 0,
            "buffId": _as_int(dinfo.get("bi"), _as_int(dinfo.get("b"), -1)),
            "slots": ps,
            "slotCount": slot_count,
            "filledSlots": filled_slots,
            "emptySlots": empty_slots,
            "emptySlotIndexes": empty_slot_indexes,
            "duplicateSlotIds": duplicate_slot_ids,
        },
        "canMatch": bool(has_formation and not blocked_hour and cooldown_remaining == 0),
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in state.items() if k not in {"raw"}}
    return out


def build_plan(state: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    warnings: list[str] = []
    formation = state["defendFormation"]
    if not formation["hasFormation"]:
        reasons.append("未设置排位守阵：请先在游戏内排位赛设置守阵，脚本不会自动改阵")
    elif int(formation.get("filledSlots") or 0) < 7:
        empty_text = ",".join(str(i) for i in formation.get("emptySlotIndexes") or []) or "-"
        warnings.append(
            f"排位守阵仅上阵 {formation.get('filledSlots', 0)}/{formation.get('slotCount', 0)} 格"
            f"（常规满编为 7 格；空位 {empty_text}），请检查是否漏上阵；脚本不会自动改阵"
        )
    duplicates = formation.get("duplicateSlotIds") or []
    if duplicates:
        warnings.append(
            f"排位守阵存在重复上阵槽位 id：{','.join(duplicates)}，请检查是否重复上阵；脚本不会自动改阵"
        )
    if not state["withinOpenHours"]:
        reasons.append(
            f"未到排位开放时间（当前服务器 {state['serverHour']}:00；开放 03:00-05:00、08:00-22:00）"
        )
    cooldown = int(state.get("matchCooldownRemainingSec") or 0)
    if cooldown > 0:
        reasons.append(f"匹配冷却中：剩余 {cooldown} 秒")
    return {
        "allowed": not reasons,
        "blockedReasons": reasons,
        "warnings": warnings,
        "needsWrite": True,
        "steps": [CMD_MATCH, CMD_READY, EVENT_FINISH, CMD_GET_INFO],
        "request": {
            "match": {"cmd": CMD_MATCH, "payload": None},
            "ready": {"cmd": CMD_READY, "payload": {"ci": "<ActUtil.getNewChangeSetId()>", "to": None}},
            "cancelOnMatchTimeout": {"cmd": CMD_CANCEL_MATCH, "payload": None},
            "giveUpOnReadyTimeout": {"cmd": CMD_GIVE_UP, "payload": None},
        },
        "autoSetDefendFormation": False,
    }


def build_strength_comparison(state: dict[str, Any], match_info: dict[str, Any]) -> dict[str, Any]:
    formation = state.get("defendFormation") or {}
    own_power = int(formation.get("power") or 0)
    own_speed = int(formation.get("speed") or 0)
    rival_power = int((match_info or {}).get("rivalPower") or 0)
    rival_speed = int((match_info or {}).get("rivalSpeed") or 0)
    my_rank = state.get("rank") or {}
    rival_rank = (match_info or {}).get("rivalRank") or {}
    my_stars = int(state.get("stars") or 0)
    rival_stars = int((match_info or {}).get("rivalStars") or 0)

    def gap_pct(rival: int, own: int) -> float | None:
        if rival <= 0 or own <= 0:
            return None
        return round((rival - own) * 100.0 / own, 1)

    power_pct = gap_pct(rival_power, own_power)
    speed_pct = gap_pct(rival_speed, own_speed)
    warnings: list[str] = []
    if own_power > 0 and rival_power > 0 and rival_power > own_power * 1.15:
        warnings.append(
            f"按守阵面板对比，对手战力明显高于我方守阵：{rival_power} vs {own_power}"
            f"（+{rival_power - own_power}，+{power_pct}%）；脚本不自动取消匹配"
        )
    if own_speed > 0 and rival_speed > 0 and rival_speed > own_speed * 1.15:
        warnings.append(
            f"按守阵面板对比，对手速度明显高于我方守阵：{rival_speed} vs {own_speed}"
            f"（+{rival_speed - own_speed}，+{speed_pct}%）；脚本不自动取消匹配"
        )
    rival_higher_rank = None
    if rival_stars > 0 or my_stars > 0:
        rival_higher_rank = rival_stars > my_stars
    if rival_stars - my_stars >= 5:
        warnings.append(
            f"按段位面板对比，对手段位/星数明显高于我方：{rival_rank.get('name') or '-'} {rival_stars} 星"
            f" vs {my_rank.get('name') or '-'} {my_stars} 星（越级挑战）；脚本不自动取消匹配"
        )
    return {
        "basis": "defendFormation",
        "myRank": my_rank,
        "myStars": my_stars,
        "rivalRank": rival_rank,
        "rivalStars": rival_stars,
        "rankGapStars": rival_stars - my_stars,
        "rivalHigherRank": rival_higher_rank,
        "myPower": own_power,
        "rivalPower": rival_power,
        "powerGap": rival_power - own_power if own_power and rival_power else None,
        "powerGapPct": power_pct,
        "mySpeed": own_speed,
        "rivalSpeed": rival_speed,
        "speedGap": rival_speed - own_speed if own_speed and rival_speed else None,
        "speedGapPct": speed_pct,
        "warnings": warnings,
    }


def build_actual_battle_comparison(state: dict[str, Any], pre_match: dict[str, Any] | None,
                                   battle_summary: dict[str, Any] | None) -> dict[str, Any]:
    teams = {
        t.get("side"): t for t in (battle_summary or {}).get("teams") or []
        if isinstance(t, dict)
    }
    me = teams.get("me") or {}
    rival = teams.get("rival") or {}
    my_power = int(me.get("power") or 0)
    rival_power = int(rival.get("power") or 0)
    my_speed = int(me.get("speed") or 0)
    rival_speed = int(rival.get("speed") or 0)

    def gap_pct(rival_value: int, own_value: int) -> float | None:
        if rival_value <= 0 or own_value <= 0:
            return None
        return round((rival_value - own_value) * 100.0 / own_value, 1)

    power_pct = gap_pct(rival_power, my_power)
    speed_pct = gap_pct(rival_speed, my_speed)
    warnings: list[str] = []
    if my_power > 0 and rival_power > 0 and rival_power > my_power * 1.15:
        warnings.append(
            f"按结算实战面板对比，对手战力明显高于我方：{rival_power} vs {my_power}"
            f"（+{rival_power - my_power}，+{power_pct}%）；脚本不自动取消匹配"
        )
    if my_speed > 0 and rival_speed > 0 and rival_speed > my_speed * 1.15:
        warnings.append(
            f"按结算实战面板对比，对手速度明显高于我方：{rival_speed} vs {my_speed}"
            f"（+{rival_speed - my_speed}，+{speed_pct}%）；脚本不自动取消匹配"
        )
    pre = pre_match or {}
    return {
        "basis": "battleReport",
        "preMatchBasis": pre.get("basis"),
        "myTeam": str(me.get("name") or ""),
        "rivalTeam": str(rival.get("name") or ""),
        "myRank": state.get("rank"),
        "myStars": state.get("stars"),
        "rivalRank": pre.get("rivalRank"),
        "rivalStars": pre.get("rivalStars"),
        "rankGapStars": pre.get("rankGapStars"),
        "rivalHigherRank": pre.get("rivalHigherRank"),
        "myPower": my_power,
        "rivalPower": rival_power,
        "powerGap": rival_power - my_power if my_power and rival_power else None,
        "powerGapPct": power_pct,
        "mySpeed": my_speed,
        "rivalSpeed": rival_speed,
        "speedGap": rival_speed - my_speed if my_speed and rival_speed else None,
        "speedGapPct": speed_pct,
        "myUnitCount": me.get("unitCount"),
        "myAliveAtEnd": me.get("aliveAtEnd"),
        "rivalUnitCount": rival.get("unitCount"),
        "rivalAliveAtEnd": rival.get("aliveAtEnd"),
        "warnings": warnings,
    }


def cleanup_status(result: dict[str, Any]) -> str:
    if result.get("canceled"):
        item = result.get("cancelMatch") or {}
        if item.get("ok"):
            return "cancel_ok"
        if item.get("ambiguous"):
            return "cancel_uncertain"
        return "cancel_failed"
    if result.get("giveUpSent"):
        item = result.get("giveUp") or {}
        if item.get("ok"):
            return "giveup_ok"
        if item.get("ambiguous"):
            return "giveup_uncertain"
        return "giveup_failed"
    return "not_needed"


def normalize_match_event(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    p = raw.get("p") if isinstance(raw.get("p"), dict) else {}
    cf = p.get("cf") if isinstance(p.get("cf"), dict) else {}
    stars = _as_int(raw.get("rs"), 0) or 0
    isk = _as_bool(raw.get("isk"))
    return {
        "rivalNick": str(raw.get("rn") or ""),
        "rivalPower": _as_int(cf.get("zdl"), _as_int(p.get("zdl"), 0)) or 0,
        "rivalSpeed": _as_int(p.get("sp"), 0) or 0,
        "rivalStars": stars,
        "rivalRank": rank_info(stars, isk),
        "rivalScore": _as_int(raw.get("score"), None),
        "isAI": _as_bool(raw.get("ai")),
        "matchCooldownAt": _as_int(raw.get("lmt"), 0) or 0,
        "hasRivalFormation": bool(cf.get("ps")),
        "matches": raw.get("rn") is not None,
    }


def normalize_finish_event(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"outcome": "unknown", "opponentLeft": False}
    r_code = _as_int(raw.get("r"))
    opponent_left = r_code == -104
    rec = raw.get("rec") if isinstance(raw.get("rec"), dict) else {}
    br = raw.get("br") if isinstance(raw.get("br"), dict) else None
    my_survivals = _as_int(rec.get("as") if rec.get("as") is not None else raw.get("as"))
    rival_survivals = _as_int(rec.get("ds") if rec.get("ds") is not None else raw.get("ds"))
    outcome = "unknown"
    if opponent_left:
        outcome = "opponent_left"
    elif my_survivals is not None and rival_survivals is not None:
        if my_survivals > rival_survivals:
            outcome = "win"
        elif my_survivals < rival_survivals:
            outcome = "lose"
        else:
            outcome = "draw"
    elif isinstance(br, dict) and br.get("win") is not None:
        br_win = _as_int(br.get("win"))
        outcome = "win" if br_win == 0 else "lose"
    new_star = _as_int(rec.get("newStar") if rec.get("newStar") is not None else raw.get("newStar"))
    new_score = _as_int(rec.get("newScore") if rec.get("newScore") is not None else raw.get("newScore"))
    new_my_rank = _as_int(rec.get("nr") if rec.get("nr") is not None else raw.get("nr"))
    gain_coin = _as_int(rec.get("gc") if rec.get("gc") is not None else raw.get("gc"), 0) or 0
    battle_id = rec.get("bi") if rec.get("bi") is not None else raw.get("bi")
    if battle_id is None and isinstance(br, dict) and br.get("bi") is not None:
        battle_id = br.get("bi")
    return {
        "r": r_code,
        "opponentLeft": opponent_left,
        "outcome": outcome,
        "matchCompleted": outcome in {"win", "lose", "draw"},
        "mySurvivals": my_survivals,
        "rivalSurvivals": rival_survivals,
        "gainCoin": gain_coin,
        "newStar": new_star,
        "newStarRank": rank_info(new_star, _as_bool(raw.get("isk"))) if new_star is not None else None,
        "newScore": new_score,
        "newMyRank": new_my_rank,
        "battleId": battle_id,
        "showResultDirectly": _as_bool(raw.get("srd")),
        "hasBattleResult": bool(isinstance(br, dict) and br),
        "battleResultWin": _as_int(br.get("win")) if isinstance(br, dict) else None,
        "rawKeys": sorted(str(k) for k in raw.keys())[:40],
    }


def build_readback(before: dict[str, Any], after: dict[str, Any], finish: dict[str, Any] | None) -> dict[str, Any]:
    deltas = {
        "totalFights": int(after["totalFights"]) - int(before["totalFights"]),
        "wins": int(after["wins"]) - int(before["wins"]),
        "stars": int(after["stars"]) - int(before["stars"]),
        "score": int(after["score"]) - int(before["score"]),
        "weekProgress": int(after["weekProgress"]) - int(before["weekProgress"]),
        "winStreak": int(after["winStreak"]) - int(before["winStreak"]),
    }
    cooldown_changed = after.get("matchCooldownAt") != before.get("matchCooldownAt")
    outcome = (finish or {}).get("outcome", "unknown")
    evidence = any(v != 0 for v in deltas.values()) or cooldown_changed
    terminal = outcome in {"win", "lose", "draw", "opponent_left"}
    return {
        "verified": bool(terminal and evidence),
        "evidence": evidence,
        "terminalOutcome": terminal,
        "cooldownChanged": cooldown_changed,
        "deltas": deltas,
        "before": {
            "rank": before["rank"],
            "totalFights": before["totalFights"],
            "wins": before["wins"],
            "winStreak": before["winStreak"],
            "stars": before["stars"],
            "score": before["score"],
            "weekProgress": before["weekProgress"],
        },
        "after": {
            "rank": after["rank"],
            "totalFights": after["totalFights"],
            "wins": after["wins"],
            "winStreak": after["winStreak"],
            "stars": after["stars"],
            "score": after["score"],
            "weekProgress": after["weekProgress"],
        },
    }


JS_RUNTIME = r"""
  function getNowMs() {
    try {
      if (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function') return Number(A.DateUtil.getServerTimeInMS());
      if (A.UserInfo && typeof A.UserInfo.getServerTime === 'function') {
        const d = A.UserInfo.getServerTime();
        if (d && typeof d.getTime === 'function') return d.getTime();
      }
    } catch (e) {}
    return Date.now();
  }
  function sendXt(cmd, payload) {
    const ext = (A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function')
      ? A.ExtMap.getExtNameFromCmd(cmd) : '';
    sock.sendXtMessage(ext, cmd, payload == null ? null : payload);
  }
  function stateObj() {
    if (!window.__aoqiQualifying) {
      window.__aoqiQualifying = { listeners: {}, events: {}, waiters: [] };
    }
    const st = window.__aoqiQualifying;
    if (!st.listeners) st.listeners = {};
    if (!st.events) st.events = {};
    if (!st.waiters) st.waiters = [];
    return st;
  }
  function notify(st) {
    const waiters = st.waiters.splice(0);
    for (const w of waiters) {
      try { w(); } catch (e) {}
    }
  }
  function attach(st, cmd) {
    if (st.listeners[cmd]) return;
    const fn = (e) => {
      const p = (e && e.params && typeof e.params === 'object') ? e.params : {};
      (st.events[cmd] = st.events[cmd] || []).push(p);
      notify(st);
    };
    st.listeners[cmd] = fn;
    try { sock.addEventListener(cmd, fn); } catch (e) {}
  }
  function clearQueue(st, cmd) {
    st.events[cmd] = [];
  }
  function takeEvent(st, cmd) {
    const arr = st.events[cmd];
    if (!arr || !arr.length) return null;
    return arr.shift();
  }
  function waitFor(st, cmds, ms) {
    return new Promise((resolve) => {
      let done = false;
      let timer = null;
      const check = () => {
        for (const c of cmds) {
          const ev = takeEvent(st, c);
          if (ev !== null) return { cmd: c, params: ev };
        }
        return null;
      };
      const finish = (value) => {
        if (done) return;
        done = true;
        if (timer) clearTimeout(timer);
        resolve(value);
      };
      const waiter = () => {
        if (done) return;
        const value = check();
        if (value) finish(value);
        else if (!done) st.waiters.push(waiter);
      };
      timer = setTimeout(() => finish(null), Math.max(1, Number(ms)));
      const initial = check();
      if (initial) finish(initial);
      else st.waiters.push(waiter);
    });
  }
"""


def js_config(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, ensure_ascii=False)


def build_read_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_GET_INFO, "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { ok: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const response = await new Promise((resolve) => {
    let done = false;
    let timer = null;
    const finish = (value) => {
      if (done) return;
      done = true;
      if (timer) clearTimeout(timer);
      try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
      resolve(value);
    };
    const on = (e) => finish((e && e.params && typeof e.params === 'object') ? e.params : {});
    timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
    try {
      sock.addEventListener(cfg.cmd, on);
      sendXt(cfg.cmd, null);
    } catch (err) {
      finish({ __error: String((err && err.message) || err) });
    }
  });
  return { ok: true, resp: response, serverNowMs: getNowMs() };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_match_start_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_MATCH, "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  for (const c of Object.keys(st.listeners || {})) {
    try { sock.removeEventListener(c, st.listeners[c]); } catch (e) {}
  }
  st.listeners = {};
  st.events = {};
  st.waiters = [];
  ['16_6_5', '16_6_11', '16_6_13'].forEach((c) => attach(st, c));
  try {
    sendXt(cfg.cmd, null);
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, ['16_6_5'], cfg.waitMs);
  return { sent: true, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_match_poll_js(wait_ms: int = 5000) -> str:
    cfg = {"waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = window.__aoqiQualifying;
  if (!st) return { __error: '尚未发送匹配请求' };
  ['16_6_11', '16_6_13'].forEach((c) => attach(st, c));
  const ev = await waitFor(st, ['16_6_11', '16_6_13'], cfg.waitMs);
  if (!ev) return { state: 'waiting' };
  if (ev.cmd === '16_6_11') return { state: 'matched', match: ev.params };
  return { state: 'timeout_event', params: ev.params };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_cancel_match_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_CANCEL_MATCH, "waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  attach(st, cfg.cmd);
  clearQueue(st, cfg.cmd);
  try {
    sendXt(cfg.cmd, null);
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, [cfg.cmd], cfg.waitMs);
  return { sent: true, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_ready_start_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_READY, "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  ['16_6_7', '16_6_12', '16_6_13'].forEach((c) => {
    attach(st, c);
    clearQueue(st, c);
  });
  let ci;
  try {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    ci = A.ActUtil.getNewChangeSetId();
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  if (ci === undefined || ci === null || ci === '') {
    return { sent: false, __error: 'ActUtil.getNewChangeSetId 返回空值' };
  }
  const payload = { ci: ci, to: null };
  try {
    sendXt(cfg.cmd, payload);
  } catch (err) {
    return { sent: false, payload: payload, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, ['16_6_7'], cfg.waitMs);
  return { sent: true, ci: ci, payload: payload, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_finish_poll_js(wait_ms: int = 5000) -> str:
    cfg = {"waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = window.__aoqiQualifying;
  if (!st) return { __error: '尚未进入出战准备' };
  ['16_6_12', '16_6_13'].forEach((c) => attach(st, c));
  const ev = await waitFor(st, ['16_6_12', '16_6_13'], cfg.waitMs);
  if (!ev) return { state: 'waiting' };
  if (ev.cmd === '16_6_12') return { state: 'finished', finish: ev.params };
  return { state: 'timeout_event', params: ev.params };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_give_up_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_GIVE_UP, "waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  attach(st, cfg.cmd);
  clearQueue(st, cfg.cmd);
  try {
    sendXt(cfg.cmd, null);
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, [cfg.cmd], cfg.waitMs);
  return { sent: true, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_cleanup_js() -> str:
    return r"""
(() => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  const st = window.__aoqiQualifying;
  if (sock && st && st.listeners) {
    for (const c of Object.keys(st.listeners)) {
      try { sock.removeEventListener(c, st.listeners[c]); } catch (e) {}
    }
  }
  try { delete window.__aoqiQualifying; } catch (e) { window.__aoqiQualifying = null; }
  return { ok: true };
})()
"""


def read_state(client: Any, wait_ms: int, timings: dict[str, float]) -> dict[str, Any]:
    t0 = time.time()
    envelope = client.eval(build_read_js(wait_ms))
    timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t0, 2)
    return normalize_read_envelope(envelope)


def record_ack(result: dict[str, Any], phase: str, resp_envelope: Any) -> dict[str, Any]:
    sent = bool(isinstance(resp_envelope, dict) and resp_envelope.get("sent"))
    ack = (resp_envelope or {}).get("ack") if isinstance(resp_envelope, dict) else None
    if not sent:
        err = (resp_envelope or {}).get("__error") if isinstance(resp_envelope, dict) else "发送失败"
        return {"sent": False, "phase": phase, "error": str(err or "发送失败"), "ambiguous": False}
    result["writeAttempted"] += 1
    status = classify_ack(ack)
    if status["ok"]:
        result["writeOk"] += 1
    elif status["ambiguous"]:
        result["ambiguousWrite"] += 1
    item = {
        "sent": True,
        "phase": phase,
        "ack": ack,
        "ok": bool(status["ok"]),
        "ambiguous": bool(status["ambiguous"]),
        "definiteFail": bool(status["definiteFail"]),
        "error": ack_error_text(ack),
    }
    result.setdefault("acks", []).append(item)
    return item


def confirm_ambiguous(result: dict[str, Any], write_item: dict[str, Any] | None) -> None:
    if not write_item or not write_item.get("ambiguous"):
        return
    if write_item.get("confirmed"):
        return
    write_item["confirmed"] = True
    result["ambiguousConfirmedWrite"] = int(result.get("ambiguousConfirmedWrite") or 0) + 1


def wait_match_result(client: Any, args: argparse.Namespace, result: dict[str, Any],
                      timings: dict[str, float]) -> dict[str, Any]:
    started = time.time()
    deadline = started + max(1, int(args.match_timeout))
    last_report = -1
    while True:
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        wait_ms = min(max(50, int(args.poll_ms)), max(50, int(remaining * 1000)))
        t0 = time.time()
        ev = client.eval(build_match_poll_js(wait_ms))
        timings["pollSec"] = round(timings.get("pollSec", 0.0) + time.time() - t0, 2)
        if not isinstance(ev, dict):
            raise RuntimeError(f"匹配轮询回包异常：{ev!r}")
        if ev.get("__error"):
            raise RuntimeError(f"匹配轮询失败：{ev['__error']}")
        state = ev.get("state")
        if state == "matched":
            return {"state": "matched", "match": ev.get("match") or {}}
        if state == "timeout_event":
            return {"state": "timeout_event", "params": ev.get("params") or {}}
        elapsed = int(time.time() - started)
        if elapsed // 5 != last_report:
            last_report = elapsed // 5
            print(f"[qualifying] 等待匹配... {elapsed}s/{args.match_timeout}s", flush=True)
        if time.time() - t0 < 0.05:
            time.sleep(0.05)
    return {"state": "deadline"}


def wait_finish_result(client: Any, args: argparse.Namespace, result: dict[str, Any],
                       timings: dict[str, float]) -> dict[str, Any]:
    started = time.time()
    deadline = started + max(1, int(args.ready_timeout))
    last_report = -1
    while True:
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        wait_ms = min(max(50, int(args.poll_ms)), max(50, int(remaining * 1000)))
        t0 = time.time()
        ev = client.eval(build_finish_poll_js(wait_ms))
        timings["pollSec"] = round(timings.get("pollSec", 0.0) + time.time() - t0, 2)
        if not isinstance(ev, dict):
            raise RuntimeError(f"战斗结果轮询回包异常：{ev!r}")
        if ev.get("__error"):
            raise RuntimeError(f"战斗结果轮询失败：{ev['__error']}")
        state = ev.get("state")
        if state == "finished":
            return {"state": "finished", "finish": ev.get("finish") or {}}
        if state == "timeout_event":
            return {"state": "timeout_event", "params": ev.get("params") or {}}
        elapsed = int(time.time() - started)
        if elapsed // 5 != last_report:
            last_report = elapsed // 5
            print(f"[qualifying] 等待出战结果... {elapsed}s/{args.ready_timeout}s", flush=True)
        if time.time() - t0 < 0.05:
            time.sleep(0.05)
    return {"state": "deadline"}


def attempt_give_up(client: Any, result: dict[str, Any], wait_ms: int) -> dict[str, Any]:
    result["giveUpSent"] = True
    try:
        env = client.eval(build_give_up_js(wait_ms))
    except Exception as exc:
        result["errors"].append(f"认输清理失败：{type(exc).__name__}: {exc}")
        result["giveUp"] = {"sent": False, "error": str(exc)}
        return result["giveUp"]
    item = record_ack(result, "giveUp", env)
    result["giveUp"] = item
    if not item["sent"]:
        result["errors"].append(f"认输清理发送失败：{item.get('error')}")
    elif item["definiteFail"]:
        result["errors"].append(f"认输清理失败：{item.get('error')}")
    elif item["ambiguous"]:
        result["warnings"].append("认输清理回包不确定，请只读复核对局状态")
    return item


def attempt_cancel_match(client: Any, result: dict[str, Any], wait_ms: int) -> dict[str, Any]:
    result["canceled"] = True
    try:
        env = client.eval(build_cancel_match_js(wait_ms))
    except Exception as exc:
        result["errors"].append(f"取消匹配失败：{type(exc).__name__}: {exc}")
        result["cancelMatch"] = {"sent": False, "error": str(exc)}
        return result["cancelMatch"]
    item = record_ack(result, "cancelMatch", env)
    result["cancelMatch"] = item
    if not item["sent"]:
        result["errors"].append(f"取消匹配发送失败：{item.get('error')}")
    elif item["definiteFail"]:
        result["errors"].append(f"取消匹配失败：{item.get('error')}")
    elif item["ambiguous"]:
        result["warnings"].append("取消匹配回包不确定，请只读复核是否仍在匹配中")
    return item


def run_flow(client: Any, args: argparse.Namespace, result: dict[str, Any], timings: dict[str, float]) -> None:
    before = read_state(client, args.wait_ms, timings)
    result["stateBefore"] = summarize_state(before)
    plan = build_plan(before)
    result["plan"] = plan
    result["blockedReasons"] = list(plan["blockedReasons"])
    for warning in plan.get("warnings") or []:
        result["warnings"].append(warning)
    if not args.apply:
        result["ok"] = True
        result["summary"] = {
            "readOnly": True,
            "canMatch": before["canMatch"],
            "blockedReasons": plan["blockedReasons"],
            "warnings": list(plan.get("warnings") or []),
            "state": summarize_state(before),
        }
        return
    if not plan["allowed"]:
        result["blocked"] = True
        result["ok"] = True
        result["summary"] = {"blockedReasons": plan["blockedReasons"], "state": summarize_state(before)}
        return

    result["applied"] = True
    match_env = client.eval(build_match_start_js(args.wait_ms))
    match_ack = record_ack(result, "match", match_env)
    result["matchAck"] = match_ack
    if not match_ack["sent"]:
        result["errors"].append(f"匹配请求发送失败：{match_ack.get('error')}")
        result["ok"] = False
        return
    if match_ack["definiteFail"]:
        result["errors"].append(f"匹配请求失败：{match_ack.get('error')}")
        result["ok"] = False
        return
    if match_ack["ambiguous"]:
        result["warnings"].append("匹配请求回包不确定，继续等待服务端匹配推送")

    print("[qualifying] 已发送匹配请求，等待匹配成功推送 16_6_11", flush=True)
    match_wait = wait_match_result(client, args, result, timings)
    result["matchWait"] = match_wait
    if match_wait.get("state") == "matched":
        confirm_ambiguous(result, result.get("matchAck"))
        match_info = normalize_match_event(match_wait.get("match"))
        result["match"] = match_info
        result["matched"] = True
        comparison = build_strength_comparison(before, match_info)
        result["strengthComparison"] = comparison
        for warning in comparison.get("warnings") or []:
            result["warnings"].append(warning)
        rival = match_info.get("rivalNick") or "未知对手"
        print(
            f"[qualifying] 匹配成功：对手 {rival} 战力 {match_info.get('rivalPower')} "
            f"速度 {match_info.get('rivalSpeed')} 段位 {(match_info.get('rivalRank') or {}).get('name')} "
            f"{match_info.get('rivalStars')} 星",
            flush=True,
        )
        for warning in comparison.get("warnings") or []:
            print(f"[qualifying] 警告：{warning}", flush=True)
    else:
        result["matched"] = False
        result["matchCompleted"] = False
        if match_wait.get("state") == "timeout_event":
            result["matchEventTimeout"] = match_wait.get("params") or {}
            result["outcome"] = "match_timeout"
            result["warnings"].append("服务端推送 16_6_13：匹配超时")
        else:
            result["outcome"] = "match_timeout"
            result["warnings"].append(f"匹配 {args.match_timeout} 秒内未成功，自动取消匹配")
            attempt_cancel_match(client, result, args.wait_ms)
        # 未匹配成功时做只读回读，不改变账号。
        try:
            after = read_state(client, args.wait_ms, timings)
            result["stateAfter"] = summarize_state(after)
            result["readback"] = {
                "verified": None,
                "terminalOutcome": False,
                "deltas": {
                    "totalFights": int(after["totalFights"]) - int(before["totalFights"]),
                    "wins": int(after["wins"]) - int(before["wins"]),
                    "stars": int(after["stars"]) - int(before["stars"]),
                    "score": int(after["score"]) - int(before["score"]),
                    "weekProgress": int(after["weekProgress"]) - int(before["weekProgress"]),
                    "winStreak": int(after["winStreak"]) - int(before["winStreak"]),
                },
            }
        except Exception as exc:
            result["errors"].append(f"未匹配后回读失败：{type(exc).__name__}: {exc}")
        result["ok"] = not result["errors"]
        result["summary"] = {"matched": False, "outcome": result.get("outcome"), "canceled": bool(result.get("canceled"))}
        return

    # 匹配成功：发送准备出战（ci 由客户端生成、to=null）
    ready_env = client.eval(build_ready_start_js(args.wait_ms))
    ready_ack = record_ack(result, "ready", ready_env)
    result["ready"] = {
        "sent": bool(ready_env.get("sent")) if isinstance(ready_env, dict) else False,
        "ci": ready_env.get("ci") if isinstance(ready_env, dict) else None,
        "payload": ready_env.get("payload") if isinstance(ready_env, dict) else None,
        "ack": ready_env.get("ack") if isinstance(ready_env, dict) else None,
        "ok": ready_ack.get("ok"),
        "ambiguous": ready_ack.get("ambiguous"),
        "error": ready_ack.get("error"),
    }
    if not ready_ack["sent"]:
        result["errors"].append(f"准备出战发送失败：{ready_ack.get('error')}")
        attempt_give_up(client, result, args.wait_ms)
        result["outcome"] = "ready_failed"
    elif ready_ack["definiteFail"]:
        result["errors"].append(f"准备出战失败：{ready_ack.get('error')}")
        attempt_give_up(client, result, args.wait_ms)
        result["outcome"] = "ready_failed"
    else:
        if ready_ack["ambiguous"]:
            result["warnings"].append("准备出战回包不确定，继续等待服务端战斗结果推送")
        finish_wait = wait_finish_result(client, args, result, timings)
        finish_for_result = dict(finish_wait)
        if finish_wait.get("state") == "finished":
            finish_raw = finish_wait.get("finish") or {}
            raw_battle = finish_raw.get("br") if isinstance(finish_raw.get("br"), dict) else None
            if isinstance(finish_raw, dict):
                finish_for_result["finish"] = {k: v for k, v in finish_raw.items() if k != "br"}
            if isinstance(raw_battle, dict) and raw_battle:
                result["_rawBattleLog"] = raw_battle
                if "or" in raw_battle or "fr" in raw_battle:
                    try:
                        summary = build_battle_summary(
                            raw_battle,
                            my_name=(before.get("defendFormation") or {}).get("name") or None,
                        )
                    except Exception as exc:
                        result["warnings"].append(f"战斗摘要解析失败：{type(exc).__name__}: {exc}")
                    else:
                        result["battleSummary"] = summary
                        print("[qualifying] " + format_battle_summary(summary), flush=True)
                        actual = build_actual_battle_comparison(
                            before, result.get("strengthComparison"), summary
                        )
                        result["actualBattleComparison"] = actual
                        print("[qualifying] " + format_actual_battle_comparison(actual), flush=True)
                        for warning in actual.get("warnings") or []:
                            result["warnings"].append(warning)
                            print(f"[qualifying] 警告：{warning}", flush=True)
        result["finishWait"] = finish_for_result
        if finish_wait.get("state") == "finished":
            confirm_ambiguous(result, result.get("ready"))
            finish_raw = finish_wait.get("finish") or {}
            finish_info = normalize_finish_event(finish_raw)
            result["finish"] = finish_info
            result["outcome"] = finish_info["outcome"]
            if finish_info["opponentLeft"]:
                result["warnings"].append("对方已离开（16_6_12 r=-104），该局不计胜负")
            if finish_info["outcome"] == "unknown":
                result["warnings"].append("已收到 16_6_12，但未解析出胜负字段")
        elif finish_wait.get("state") == "timeout_event":
            result["outcome"] = "timeout"
            result["timeoutEvent"] = finish_wait.get("params") or {}
            result["warnings"].append("服务端推送 16_6_13：准备/战斗超时")
        else:
            result["outcome"] = "timeout"
            result["warnings"].append(f"等待出战结果超过 {args.ready_timeout} 秒，发送 16_6_14 退出对局")
            attempt_give_up(client, result, args.wait_ms)

    # 写后回读校验
    try:
        after = read_state(client, args.wait_ms, timings)
        result["stateAfter"] = summarize_state(after)
        readback = build_readback(before, after, result.get("finish"))
        result["readback"] = readback
        result["verified"] = readback["verified"]
        result["matchCompleted"] = result.get("outcome") in {"win", "lose", "draw"}
        if readback["terminalOutcome"] and not readback["verified"]:
            result["errors"].append("写后回读未确认本局战绩变化")
        elif not readback["terminalOutcome"] and result.get("outcome") in {"win", "lose", "draw"}:
            result["errors"].append("回读缺少终局结果")
    except Exception as exc:
        result["errors"].append(f"写后回读失败：{type(exc).__name__}: {exc}")
        result["verified"] = False
    result["ok"] = not result["errors"]
    result["summary"] = {
        "matched": True,
        "outcome": result.get("outcome"),
        "matchCompleted": bool(result.get("matchCompleted")),
        "readbackVerified": result.get("verified"),
        "battleSummary": result.get("battleSummary"),
        "actualBattleComparison": result.get("actualBattleComparison"),
        "cleanupStatus": cleanup_status(result),
        "stateAfter": result.get("stateAfter"),
        "readback": result.get("readback"),
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="排位赛只读预览与单局出战包装（默认只读；--apply --user-said 才执行一局）"
    )
    ap.add_argument("--apply", action="store_true", help="执行一局排位（匹配→准备→结果→回读），必须配 --user-said")
    ap.add_argument("--user-said", help="用户明确要求执行排位单局的指令原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="使用无头 Chromium 新开会话（可能顶号）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="单次接口回包等待毫秒数（默认 8000）")
    ap.add_argument("--poll-ms", type=int, default=5000, help="等待匹配/结果轮询单次等待毫秒数（默认 5000）")
    ap.add_argument("--match-timeout", type=int, default=MATCH_TIMEOUT_SEC, help="匹配超时秒数（默认 130）")
    ap.add_argument("--ready-timeout", type=int, default=READY_TIMEOUT_SEC, help="准备与战斗结果超时秒数（默认 130）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--battle-log-out", help="可选：把 16_6_12 的完整原始战斗 br 另存为独立 JSON（必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.match_timeout < 1 or args.ready_timeout < 1:
        print("错误：--match-timeout 与 --ready-timeout 必须为正整数秒", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    battle_log_out = None
    if args.battle_log_out:
        try:
            battle_log_out = WRITE_UTILS.assert_outside_repo(
                args.battle_log_out, label="战斗日志 JSON", repo_root=REPO
            )
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        if battle_log_out == out_path:
            print("错误：--battle-log-out 不能与 --out 指向同一文件", file=sys.stderr)
            return 2
        if os.path.exists(battle_log_out):
            print(f"错误：战斗日志文件已存在，拒绝覆盖：{args.battle_log_out}", file=sys.stderr)
            return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-qualifying/1",
        "generatedAt": started.isoformat(),
        "readOnly": not args.apply,
        "applied": False,
        "blocked": False,
        "blockedReasons": [],
        "commands": CMD_MAP,
        "stateBefore": None,
        "stateAfter": None,
        "plan": None,
        "matchAck": None,
        "match": None,
        "matched": False,
        "strengthComparison": None,
        "actualBattleComparison": None,
        "ready": None,
        "finish": None,
        "finishWait": None,
        "battleSummary": None,
        "battleLogPath": None,
        "outcome": None,
        "matchCompleted": False,
        "verified": None,
        "readback": None,
        "canceled": False,
        "cancelMatch": None,
        "giveUpSent": False,
        "giveUp": None,
        "cleanupStatus": "not_needed",
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "errors": [],
        "warnings": [],
    }
    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp,
            headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60,
            settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()
        run_flow(client, args, result, timings)
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.eval(build_cleanup_js())
            except Exception:
                pass
            try:
                client.close()
            except Exception:
                pass

    raw_battle = result.pop("_rawBattleLog", None)
    if battle_log_out:
        if isinstance(raw_battle, dict):
            battle_payload = {
                "schema": "aoqi-qualifying-battle-log/1",
                "generatedAt": started.isoformat(),
                "battleId": (result.get("finish") or {}).get("battleId")
                or raw_battle.get("bi"),
                "br": raw_battle,
            }
            try:
                os.makedirs(os.path.dirname(battle_log_out), exist_ok=True)
                WRITE_UTILS.atomic_write_json(battle_log_out, battle_payload, indent=2)
            except Exception as exc:
                result["warnings"].append(
                    f"写入 --battle-log-out 失败：{type(exc).__name__}: {exc}"
                )
            else:
                result["battleLogPath"] = battle_log_out
        else:
            result["warnings"].append("未收到可保存的完整战斗日志 br，未写入 --battle-log-out")
    result["cleanupStatus"] = cleanup_status(result)

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    if not result.get("blockedReasons"):
        result["blockedReasons"] = (result.get("plan") or {}).get("blockedReasons") or []
    WRITE_UTILS.finalize_write_result(result, action="请只读复核排位赛状态")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if not args.apply:
        st = result.get("stateBefore")
        if result.get("ok") and isinstance(st, dict):
            rank = (st.get("rank") or {})
            formation = st.get("defendFormation") or {}
            if formation.get("hasFormation"):
                empty_indexes = formation.get("emptySlotIndexes") or []
                empty_text = f"，空位 {','.join(str(i) for i in empty_indexes)}" if empty_indexes else ""
                formation_text = (
                    f"已设置（{formation.get('filledSlots', 0)}/{formation.get('slotCount', 0)} 格，"
                    f"战力 {formation.get('power', 0)}，速度 {formation.get('speed', 0)}{empty_text}）"
                )
            else:
                formation_text = "未设置"
            print(
                f"排位状态：{rank.get('name')} 星数={st.get('stars')} 战绩={st.get('wins')}/{st.get('totalFights')} "
                f"周进度={st.get('weekProgress')} 守阵={formation_text}"
            )
            if result.get("blockedReasons"):
                print("当前暂不可开赛：")
                for reason in result["blockedReasons"]:
                    print(f"  - {reason}")
            else:
                print("当前可开赛；执行一局请使用 --apply --user-said \"用户原话\"")
    elif result.get("blocked"):
        print("已阻断，未发送任何写请求：")
        for reason in result.get("blockedReasons") or []:
            print(f"  - {reason}")
    else:
        print(f"排位单局：ok={result.get('ok')} outcome={result.get('outcome')} verified={result.get('verified')}")
        if isinstance(result.get("battleSummary"), dict):
            print(format_battle_summary(result["battleSummary"]))
        if isinstance(result.get("actualBattleComparison"), dict):
            print(format_actual_battle_comparison(result["actualBattleComparison"]))
        if result.get("cleanupStatus") not in (None, "not_needed"):
            print(f"清理状态：{result['cleanupStatus']}")
        rb = result.get("readback") or {}
        if rb.get("deltas"):
            print(f"回读变化：{json.dumps(rb['deltas'], ensure_ascii=False)}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    for warn in result.get("warnings") or []:
        print(f"警告：{warn}", file=sys.stderr)
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())