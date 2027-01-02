"""逐梦之途战报观测提取：BR 解析、初始气势/护盾观测、敌方契约与规则文本清洗。"""
from __future__ import annotations

import json
import re
from typing import Any

from .newbietraining_battle_infer import build_model_name_map


def extract_raw_br(log_doc: Any) -> dict[str, Any] | None:
    if not isinstance(log_doc, dict):
        return None
    if isinstance(log_doc.get("raw"), dict):
        return log_doc["raw"]
    if isinstance(log_doc.get("response"), dict) and isinstance(log_doc["response"].get("br"), dict):
        return log_doc["response"]["br"]
    if isinstance(log_doc.get("writeResponse"), dict) and isinstance(log_doc["writeResponse"].get("br"), dict):
        return log_doc["writeResponse"]["br"]
    if isinstance(log_doc.get("br"), dict):
        return log_doc["br"]
    if isinstance(log_doc.get("or"), dict) or isinstance(log_doc.get("fr"), (dict, list)):
        return log_doc
    return None


def count_br_rounds(br: dict[str, Any]) -> int:
    fr = br.get("fr")
    if isinstance(fr, list):
        return sum(len(seg.get("rl") or []) for seg in fr if isinstance(seg, dict))
    if isinstance(fr, dict) and isinstance(fr.get("rl"), list):
        return len(fr["rl"])
    if isinstance(br.get("rl"), list):
        return len(br["rl"])
    return 0


def extract_team_observations(br: dict[str, Any] | None, team_index: int) -> dict[str, Any]:
    """从服务端 br 读取指定阵营（0=己方 1=敌方）实际站位/最大生命/起始气势。"""
    out: dict[str, Any] = {
        "found": False,
        "battleId": br.get("bi") if isinstance(br, dict) else None,
        "winnerRaw": br.get("win") if isinstance(br, dict) else None,
        "roundCount": count_br_rounds(br) if isinstance(br, dict) else 0,
        "units": [],
    }
    if not isinstance(br, dict):
        return out
    teams = ((br.get("or") or {}).get("team") or []) if isinstance(br.get("or"), dict) else []
    if not isinstance(teams, list) or len(teams) <= team_index:
        return out
    team = teams[team_index] if isinstance(teams[team_index], dict) else {}
    for player in team.get("players") or []:
        if not isinstance(player, dict):
            continue
        for c in player.get("cts") or []:
            if not isinstance(c, dict):
                continue
            x, y = c.get("x"), c.get("y")
            try:
                xi, yi = int(x), int(y)
                cell = yi * 3 + xi if 0 <= xi <= 2 and 0 <= yi <= 2 else None
            except (TypeError, ValueError):
                cell = None
            try:
                vigour = int(c.get("vigour"))
            except (TypeError, ValueError):
                vigour = None
            out["units"].append({
                "teamPetId": c.get("id"),
                "raceId": c.get("raceId"),
                "name": c.get("name") or "",
                "attr": str(c.get("attr") or ""),
                "cell": cell,
                "maxHp": c.get("maxHp"),
                "hp": c.get("hp"),
                "shp": c.get("shp"),
                "vigour": vigour,
                "bfs": c.get("bfs") or "",
                "uskills": c.get("uskills") or "",
            })
    out["found"] = bool(out["units"])
    return out


def extract_enemy_observations(br: dict[str, Any] | None) -> dict[str, Any]:
    """从服务端 br 读取敌方队伍实际站位/最大生命/起始气势。"""
    return extract_team_observations(br, 1)


def extract_own_observations(br: dict[str, Any] | None) -> dict[str, Any]:
    """从服务端 br 读取己方队伍实际站位/起始气势（用于按日志初始化模拟气势）。"""
    return extract_team_observations(br, 0)






def observe_initial_vigour(
    obs: dict[str, Any] | None,
    resolved_units: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """把服务端队伍快照中的 vigour 按模型 sid 汇总为初始气势映射。

    敌方按 raceId/名称映射到已解析的敌方站位 sid；己方只接受名称唯一的模型名，
    同名多形态无属性消歧时不猜测（保持缺失）。
    """
    if not isinstance(obs, dict):
        return {}
    units = obs.get("units") or []
    by_race: dict[str, str] = {}
    by_name: dict[str, str] = {}
    if resolved_units:
        for ru in resolved_units:
            sid = ru.get("sid")
            if not sid:
                continue
            if ru.get("raceId") is not None:
                by_race[str(ru["raceId"])] = str(sid)
            if ru.get("name"):
                by_name[str(ru["name"])] = str(sid)
    names = build_model_name_map() if not resolved_units else {}
    out: dict[str, int] = {}
    for unit in units:
        if not isinstance(unit, dict) or unit.get("vigour") is None:
            continue
        name = str(unit.get("name") or "")
        race = str(unit.get("raceId")) if unit.get("raceId") is not None else ""
        sid = by_race.get(race) or by_name.get(name) or names.get(name)
        if not sid:
            continue
        try:
            out[str(sid)] = int(unit["vigour"])
        except (TypeError, ValueError):
            continue
    return out


def observe_initial_shield(
    obs: dict[str, Any] | None,
    resolved_units: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """把服务端队伍快照中的进场灵盾 shp 按模型 sid 汇总为正整数映射。"""
    if not isinstance(obs, dict):
        return {}
    units = obs.get("units") or []
    by_race: dict[str, str] = {}
    by_name: dict[str, str] = {}
    if resolved_units:
        for ru in resolved_units:
            sid = ru.get("sid")
            if not sid:
                continue
            if ru.get("raceId") is not None:
                by_race[str(ru["raceId"])] = str(sid)
            if ru.get("name"):
                by_name[str(ru["name"])] = str(sid)
    names = build_model_name_map() if not resolved_units else {}
    out: dict[str, int] = {}
    for unit in units:
        if not isinstance(unit, dict) or unit.get("shp") is None:
            continue
        name = str(unit.get("name") or "")
        race = str(unit.get("raceId")) if unit.get("raceId") is not None else ""
        sid = by_race.get(race) or by_name.get(name) or names.get(name)
        if not sid:
            continue
        try:
            val = int(float(unit["shp"]))
        except (TypeError, ValueError):
            continue
        if val > 0:
            out[str(sid)] = val
    return out








def _load_json(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build_enemy_contracts(enemy_units: list[dict[str, Any]]) -> list[dict[str, str]]:
    """按模型声明的 contract_owner_raceId 生成关卡伴随单位契约。"""
    sid_by_race: dict[str, str] = {}
    for u in enemy_units:
        if u.get("sid") and u.get("raceId") is not None and u.get("modelExists"):
            sid_by_race.setdefault(str(u["raceId"]), str(u["sid"]))
    contracts: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for u in enemy_units:
        sid = u.get("sid")
        if not sid or not u.get("modelExists") or not u.get("modelPath"):
            continue
        try:
            md = _load_json(str(u["modelPath"]))
        except Exception:
            continue
        owner_race = md.get("contract_owner_raceId")
        if owner_race is None:
            continue
        owner_sid = sid_by_race.get(str(owner_race))
        if not owner_sid or owner_sid == str(sid):
            continue
        key = (str(sid), owner_sid)
        if key not in seen:
            seen.add(key)
            contracts.append({"sid": str(sid), "owner": owner_sid})
    return contracts


def opening_super_without_vigour(
    obs: dict[str, Any] | None,
    first_actions: dict[int, dict[Any, dict[str, Any]]],
    team_index: int,
) -> bool:
    """服务端快照初始气势<100 且该单位日志首次动作是超杀。"""
    if not isinstance(obs, dict) or obs.get("vigour") is None:
        return False
    try:
        if int(obs["vigour"]) >= 100:
            return False
    except (TypeError, ValueError):
        return False
    pet_id = obs.get("teamPetId")
    if pet_id is None:
        return False
    info = (first_actions.get(team_index) or {}).get(pet_id)
    return bool(info and info.get("kind") == "super")


def clean_rule_text(raw_text: Any) -> str:
    """去掉官方 LEVEL_CONFIG.rule 中的 <font> 标签，保留换行分条原文。"""
    return re.sub(r"<[^>]+>", "", str(raw_text or "")).strip()
