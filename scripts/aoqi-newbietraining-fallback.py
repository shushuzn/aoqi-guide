#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐梦之途启发式失败后的本地模拟回退入口（只读账号数据，不连接游戏）。

触发条件：auto-challenge 结果 ``stopReason == "battle-lost"``。
流程：
1. 从结果 ``stopContext`` 定位地图/节点/关卡与敌方队伍 id；
2. 优先加载已有本地关卡 ``sim/stages/<stageId>.json``；
3. 缺少本地关卡时，用敌方队伍 JSON（缺失时从失败战报 `or.team[1]` 快照恢复站位）+ 失败场次的服务端战斗日志生成关卡草稿：
   - 敌阵站位/模型 sid 来自敌方队伍配置；
   - 敌方生命、起始气势来自服务端 ``br`` 中的敌方队伍快照；
   - 战斗日志可观测字段用于校准草稿，不臆造未观测的攻防/规则字段；
4. 本地模型/账号面板齐全时调用 ``sim/solve.py --stage-file`` 做本地布阵求解；
   缺模型或缺少账号面板等数据时，在输出中列出缺失项；返回码 3 不是流程终点，缺模型按官方技能原文整段补充建模并导出后再求解，缺面板先刷新面板，草稿不写回仓库。

结果 JSON 只写仓库外；不修改账号，不发送任何游戏写请求。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_newbietraining_fallback", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
SIM_DIR = os.path.join(REPO, "sim")
SCHEMA = "aoqi-newbietraining-fallback/1"
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-newbietraining-fallback.json")
STAGE_CONFIG = os.path.join(HERE, "data", "newbietraining-stages.json")


class FallbackError(Exception):
    """回退输入不合法或无法生成本地模拟所需的最小数据。"""


def load_json(path: str) -> Any:
    if not path or not os.path.exists(path):
        raise FallbackError(f"找不到文件：{path!r}")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as exc:
        raise FallbackError(f"JSON 不合法：{path}: {exc}") from exc


def write_json(path: str, data: Any) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=1)


def assert_outside_repo(path: str, label: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label=label, repo_root=REPO)
    except ValueError as exc:
        raise FallbackError(f"{label} 必须写在仓库外：{path}") from exc


_SID_RESOLVER = None


def load_sid_resolver():
    """复用账号扫描的图鉴名称/属性 → 模型 sid 解析器（模块内缓存一次）。"""
    global _SID_RESOLVER
    if _SID_RESOLVER is not None:
        return _SID_RESOLVER
    scan_path = os.path.join(HERE, "aoqi-scan.py")
    spec = importlib.util.spec_from_file_location("aoqi_scan_for_fallback", scan_path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _SID_RESOLVER = mod.make_pet_sid_resolver()
    return _SID_RESOLVER


def normalize_enemy_pose(enemy_team_doc: dict[str, Any]) -> list[dict[str, Any]]:
    doc = enemy_team_doc.get("value") if isinstance(enemy_team_doc.get("value"), dict) else enemy_team_doc
    pose = doc.get("pose")
    if not isinstance(pose, list) or not pose:
        raise FallbackError("敌方队伍 JSON 缺少非空 pose（先运行 aoqi-newbietraining.py --op enemy-team）")
    units = []
    seen_cells: set[int] = set()
    for entry in pose:
        if not isinstance(entry, dict):
            continue
        pet = entry.get("pet") if isinstance(entry.get("pet"), dict) else None
        if not pet:
            continue
        try:
            slot = int(entry.get("slot"))
        except (TypeError, ValueError):
            raise FallbackError(f"敌方队伍 pose.slot 不合法：{entry.get('slot')!r}")
        cell = slot - 1
        if not (0 <= cell <= 8) or cell in seen_cells:
            raise FallbackError(f"敌方队伍站位不合法或重复：slot={slot} cell={cell}")
        seen_cells.add(cell)
        units.append({
            "slot": slot,
            "cell": cell,
            "raceId": pet.get("raceId"),
            "name": str(pet.get("name") or ""),
            "attr": str(pet.get("attr") or ""),
            "job": pet.get("job"),
            "pos": pet.get("pos"),
        })
    if not units:
        raise FallbackError("敌方队伍 JSON 没有解析出任何带 pet 的站位")
    return units


_MODEL_NAME_INDEX = None


def _model_name_index() -> dict[str, list[tuple[str, str]]]:
    global _MODEL_NAME_INDEX
    if _MODEL_NAME_INDEX is not None:
        return _MODEL_NAME_INDEX
    idx: dict[str, list[tuple[str, str]]] = {}
    models_dir = os.path.join(SIM_DIR, "models")
    try:
        names = sorted(os.listdir(models_dir))
    except OSError:
        names = []
    for fn in names:
        if not fn.endswith(".json"):
            continue
        try:
            md = load_json(os.path.join(models_dir, fn))
        except Exception:
            continue
        name = str(md.get("name") or "")
        sid = str(md.get("sid") or fn[:-5])
        idx.setdefault(name, []).append((str(md.get("attr") or ""), sid))
    _MODEL_NAME_INDEX = idx
    return idx


def resolve_enemy_models(units: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    resolver = load_sid_resolver()
    resolved: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for u in units:
        sid = None
        # 优先使用与 raceId 同名的专属模型文件（含敌方版本/伴随单位），
        # 避免同名多形态被名称解析器合并成通用版本。
        race = u.get("raceId")
        if race is not None:
            race_path = os.path.join(SIM_DIR, "models", f"{race}.json")
            if os.path.exists(race_path):
                sid = str(race)
        if sid is None and resolver is not None:
            sid = resolver({"name": u.get("name") or "", "attr": u.get("attr") or ""})
        if sid is None:
            # 兜底：用模型内 name/attr 唯一匹配（不自动翻译、不猜技能）。
            matches = [
                mid for mattr, mid in _model_name_index().get(str(u.get("name") or ""), [])
                if not u.get("attr") or mattr == str(u.get("attr") or "")
            ]
            if len(matches) == 1:
                sid = matches[0]
        item = dict(u)
        item["sid"] = str(sid) if sid is not None else None
        item["modelPath"] = os.path.join(SIM_DIR, "models", f"{sid}.json") if sid else None
        item["modelExists"] = bool(sid and os.path.exists(item["modelPath"]))
        if not item["modelExists"]:
            missing.append({"raceId": u.get("raceId"), "name": u.get("name"), "attr": u.get("attr")})
        resolved.append(item)
    return resolved, missing


def enemy_units_from_log_observations(
    log_obs: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """缺少敌方队伍 JSON 时，从服务端 br 的敌方快照恢复站位与模型解析。"""
    raw_units: list[dict[str, Any]] = []
    for obs in log_obs.get("units") or []:
        if not isinstance(obs, dict) or obs.get("cell") is None:
            continue
        cell = int(obs["cell"])
        if not (0 <= cell <= 8):
            continue
        raw_units.append({
            "slot": cell + 1,
            "cell": cell,
            "raceId": obs.get("raceId"),
            "name": str(obs.get("name") or ""),
            # 日志 attr 是数字编码，留空让模型解析优先按 raceId，其次按唯一名称兜底。
            "attr": "",
            "job": None,
            "pos": None,
            "source": "server_br",
        })
    if not raw_units:
        return [], []
    return resolve_enemy_models(raw_units)


def merge_log_only_enemies(
    enemy_units: list[dict[str, Any]],
    log_obs: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """把服务端日志中存在但敌方 pose 未列出的单位（如英雄/契约附带单位）补入敌阵。

    以 raceId（缺失时用 name）按数量配对：配置里已有 1 只时，日志同种族第 2 只视为额外单位。
    """
    def key(u: dict[str, Any]) -> str:
        return str(u.get("raceId")) if u.get("raceId") is not None else str(u.get("name") or "")

    counts: dict[str, int] = {}
    for u in enemy_units:
        k = key(u)
        counts[k] = counts.get(k, 0) + 1
    seen: dict[str, int] = {}
    extra_specs: list[dict[str, Any]] = []
    for obs in log_obs.get("units") or []:
        if not isinstance(obs, dict):
            continue
        k = key(obs)
        if not k or obs.get("cell") is None:
            continue
        seen[k] = seen.get(k, 0) + 1
        if seen[k] <= counts.get(k, 0):
            continue
        extra_specs.append({
            "slot": None,
            "cell": int(obs["cell"]),
            "raceId": obs.get("raceId"),
            "name": str(obs.get("name") or ""),
            "attr": str(obs.get("attr") or ""),
            "job": None,
            "pos": None,
            "source": "server_br",
        })
    if not extra_specs:
        return list(enemy_units), [], []
    resolved, missing = resolve_enemy_models(extra_specs)
    return list(enemy_units) + resolved, resolved, missing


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


_MODEL_NAME_MAP = None


def build_model_name_map() -> dict[str, str]:
    """模型名 → sid；同名多形态优先非「敌方版本」的唯一模型，否则视为歧义不猜测。"""
    global _MODEL_NAME_MAP
    if _MODEL_NAME_MAP is not None:
        return _MODEL_NAME_MAP
    groups: dict[str, list[tuple[str, bool]]] = {}
    models_dir = os.path.join(SIM_DIR, "models")
    for fn in os.listdir(models_dir):
        if not fn.endswith(".json"):
            continue
        try:
            md = load_json(os.path.join(models_dir, fn))
        except Exception:
            continue
        name = str(md.get("name") or "")
        sid = str(md.get("sid") or fn[:-5])
        if not name:
            continue
        is_enemy = str(md.get("notes") or "").startswith("敌方版本")
        groups.setdefault(name, []).append((sid, is_enemy))
    names: dict[str, str] = {}
    for name, items in groups.items():
        unique = sorted({sid for sid, _ in items})
        if len(unique) == 1:
            names[name] = unique[0]
            continue
        own_like = sorted({sid for sid, is_enemy in items if not is_enemy})
        if len(own_like) == 1:
            names[name] = own_like[0]
    _MODEL_NAME_MAP = names
    return names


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


_REPLAY_GATE = None


def _load_replay_gate():
    global _REPLAY_GATE
    if _REPLAY_GATE is not None:
        return _REPLAY_GATE
    path = os.path.join(SIM_DIR, "replay_gate.py")
    spec = importlib.util.spec_from_file_location("aoqi_replay_gate_for_fallback", path)
    if spec is None or spec.loader is None:
        raise FallbackError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _REPLAY_GATE = module
    return module


def observe_first_actions(br: dict[str, Any] | None) -> dict[int, dict[Any, dict[str, Any]]]:
    """按服务端主行动序列取每个队伍单位首次出手的类型（普攻/超杀）。

    额外出手/通灵连击/伴随单位的首次动作不代表主行动开场气势；仅取主行动。
    用于识别「初始气势 < 100 但首次主行动是超杀」的关卡初始回气储备。
    """
    out: dict[int, dict[Any, dict[str, Any]]] = {0: {}, 1: {}}
    if not isinstance(br, dict):
        return out
    for action in _load_replay_gate().extract_main_actions(br):
        side = 0 if action.get("side") == "A" else 1
        uid = action.get("uid")
        if uid is None or uid in out[side]:
            continue
        out[side][uid] = {"kind": action.get("kind"), "pr": action.get("pr")}
    return out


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
            md = load_json(str(u["modelPath"]))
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


def lookup_official_stage_rule(context: dict[str, Any] | None, config_path: str | None = None) -> dict[str, Any] | None:
    """按 mapId/nodeId/levelIndex 查 newbietraining-stages.json 的官方规则文本与关卡元数据。"""
    if not isinstance(context, dict):
        return None
    try:
        map_id = str(int(context.get("mapId")))
        node_id = int(context.get("nodeId"))
        level_index = int(context.get("levelIndex"))
    except (TypeError, ValueError):
        return None
    path = config_path or STAGE_CONFIG
    if not os.path.exists(path):
        return None
    doc = load_json(path)
    for node in (doc.get("maps") or {}).get(map_id) or []:
        if not isinstance(node, dict) or int(node.get("nodeId", -1)) != node_id:
            continue
        levels = node.get("levels") or []
        if not (1 <= level_index <= len(levels)):
            return None
        level = levels[level_index - 1]
        return {
            "mapId": int(map_id),
            "nodeId": node_id,
            "nodeName": str(node.get("name") or ""),
            "levelId": level.get("levelId", level_index),
            "typeParams": str(level.get("typeParams") or ""),
            "rule": level.get("rule") or "",
            "bonus": level.get("bonus") or "",
            "strategy": level.get("strategy") or "",
            "killingPower": level.get("killingPower", 0),
        }
    return None


def parse_official_rule_text(raw_text: Any) -> dict[str, Any]:
    """把官方 LEVEL_CONFIG.rule 文本转成可审计条款；只转化有明确判据/数值的规则。

    - “需 N 个大回合（内）击杀所有敌人/胜利” → win_condition + round_start_winner；
    - “击杀所有敌人即可获胜” → eliminate_all；
    - “我方/敌方打出无法行动效果时，秒杀对手” → stun_kill_sides；
    - “X职业双攻和双防提升 P%/倍”有明确数值时 → role_stat_buffs；
      仅写“大幅提升”无倍率时列入 unmodeled_effects，不臆造倍率；
    - 推荐/建议类条款只作提示，不计入模拟规则；其余无法建模的条款全部列入
      unmodeled_effects，防止模拟静默忽略规则。
    """
    text = clean_rule_text(raw_text)
    clauses: list[dict[str, Any]] = []
    unmodeled: list[dict[str, Any]] = []
    role_buffs: list[dict[str, Any]] = []
    soul_buffs: list[dict[str, Any]] = []
    stun_kill_sides: list[str] = []
    win_condition: dict[str, Any] | None = None
    if not text:
        return {"text": "", "win_condition": None, "role_stat_buffs": [], "soul_skill_buffs": [],
                "stun_kill_sides": [], "unmodeled_effects": [], "clauses": []}
    role_stat_map = {"双攻和双防": ["pa", "ma", "pd", "md"], "双攻": ["pa", "ma"], "双防": ["pd", "md"]}
    advice_markers = ("推荐", "建议", "通关推荐", "战斗技巧")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        body = re.sub(r"^\d+[.、]\s*", "", line).strip()
        if not body:
            continue
        m = re.search(r"需\s*(\d+)\s*个大回合(?:内)?\s*(?:击杀所有敌人|胜利)", body)
        if m:
            rounds = int(m.group(1))
            cond = {"type": "eliminate_all_within_rounds", "rounds": rounds, "text": m.group(0)}
            if win_condition is None or (win_condition.get("rounds") or 999) > rounds:
                win_condition = cond
            clauses.append({"text": m.group(0), "kind": "kill_all_rounds", "modeled": True, "rounds": rounds})
            # 同一行可能还有前置/后续规则（如“敌方血量极高，受到克制伤害后立即死亡，需…”、
            # “需2个大回合胜利；己阵生效…通灵技时全阵双攻+40万”），剩余部分必须继续审计
            body = (body[:m.start()] + body[m.end():]).strip(" ，；;。")
            if not body:
                continue
        m2 = re.match(r"^击杀所有敌人即可获胜", body)
        if m2:
            win_condition = {"type": "eliminate_all", "rounds": None, "text": m2.group(0)}
            clauses.append({"text": m2.group(0), "kind": "eliminate_all", "modeled": True})
            body = body[m2.end():].strip(" ，；;。")
            if not body:
                continue
        m_stun = re.search(r"(我方|敌方)打出无法行动效果时[，,]?\s*秒杀(?:对手|目标)", body)
        if m_stun:
            side = "A" if m_stun.group(1) == "我方" else "B"
            if side not in stun_kill_sides:
                stun_kill_sides.append(side)
            clauses.append({"text": m_stun.group(0), "kind": "stun_kill", "modeled": True, "side": side})
            body = (body[:m_stun.start()] + body[m_stun.end():]).strip(" ，；;。")
            if not body:
                continue
        m_soul = re.search(r"己阵生效(.+?)通灵技时", body)
        if m_soul:
            soul_name = m_soul.group(1).strip()
            stats_add: dict[str, float] = {}
            for am in re.finditer(r"(双攻和双防|双攻|双防)\s*\+\s*(\d+(?:\.\d+)?)\s*(万)?", body):
                label, num, unit = am.group(1), float(am.group(2)), 10000.0 if am.group(3) else 1.0
                amount = num * unit
                if label in ("双攻", "双攻和双防"):
                    stats_add["pa"] = amount
                    stats_add["ma"] = amount
                if label in ("双防", "双攻和双防"):
                    stats_add["pd"] = amount
                    stats_add["md"] = amount
            if stats_add and all(k in stats_add for k in ("pa", "ma", "pd", "md")):
                soul_buffs.append({"soulName": soul_name, "statsAdd": stats_add, "source": body})
                clauses.append({"text": body, "kind": "soul_skill_stat_buff", "modeled": True,
                                "soulName": soul_name, "statsAdd": stats_add})
                continue
            effect = {"kind": "soul_skill_stat_buff", "text": body,
                      "reason": f"无法解析通灵技名称/数值：{soul_name!r}"}
            unmodeled.append(effect)
            clauses.append({"text": body, "kind": "soul_skill_stat_buff", "modeled": False})
            continue
        m = re.search(r"(神平衡|神攻|神盾|神速度|神英雄|通灵师|超级英雄|召唤师)职业[^，。；\n]*?(双攻和双防|双攻|双防)[^，。；\n]*?(?:大幅提升|提升|增加)", body)
        if m:
            role, stat_label = m.group(1), m.group(2)
            stats = role_stat_map[stat_label]
            pct = re.search(r"(\d+(?:\.\d+)?)\s*%", body)
            times = re.search(r"(\d+(?:\.\d+)?)\s*倍", body)
            if pct or times:
                mult = 1.0 + float(pct.group(1)) / 100.0 if pct else float(times.group(1))
                buff = {"roles": [role], "stats": stats, "mult": round(mult, 6), "source": body}
                role_buffs.append(buff)
                clauses.append({"text": body, "kind": "role_stat_buff", "modeled": True, "mult": round(mult, 6)})
            else:
                effect = {"kind": "role_stat_buff", "role": role, "stats": stats, "text": body,
                          "reason": "官方规则只写“大幅提升”，未给出数值倍率"}
                unmodeled.append(effect)
                clauses.append({"text": body, "kind": "role_stat_buff", "modeled": False})
            continue
        if any(marker in body for marker in advice_markers):
            clauses.append({"text": body, "kind": "recommendation", "modeled": False, "affects_simulation": False})
            continue
        effect = {"kind": "rule_clause", "text": body, "reason": "官方规则条款尚未转换为引擎字段"}
        unmodeled.append(effect)
        clauses.append({"text": body, "kind": "rule_clause", "modeled": False})
    return {
        "text": text,
        "win_condition": win_condition,
        "role_stat_buffs": role_buffs,
        "soul_skill_buffs": soul_buffs,
        "stun_kill_sides": stun_kill_sides,
        "unmodeled_effects": unmodeled,
        "clauses": clauses,
    }


def apply_official_rule_to_stage(
    stage: dict[str, Any],
    context: dict[str, Any] | None,
    diffs: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """把官方规则文本/回合限制写入关卡 rule，并统一回退口径为默认 all 大回合模式。"""
    diffs = diffs if diffs is not None else []
    rule = stage.setdefault("rule", {})
    if not isinstance(rule, dict):
        rule = {}
        stage["rule"] = rule
    official = lookup_official_stage_rule(context)
    if official is None:
        if rule.get("officialRuleStatus") != "not-found":
            diffs.append({"sid": None, "field": "rule.officialRuleStatus", "before": rule.get("officialRuleStatus"),
                          "after": "not-found", "source": "newbietraining-stages.json 未匹配 map/node/level"})
            rule["officialRuleStatus"] = "not-found"
        return None
    parsed = parse_official_rule_text(official.get("rule"))
    source = "newbietraining-stages.json 官方 LEVEL_CONFIG.rule"

    def set_field(key: str, value: Any, src: str) -> None:
        if rule.get(key) != value:
            diffs.append({"sid": None, "field": f"rule.{key}", "before": rule.get(key), "after": value, "source": src})
            rule[key] = value

    rounds = (parsed.get("win_condition") or {}).get("rounds")
    set_field("officialRuleStatus", "found", source)
    set_field("officialRule", {
        "mapId": official["mapId"], "nodeId": official["nodeId"], "nodeName": official["nodeName"],
        "levelId": official["levelId"], "typeParams": official["typeParams"],
        "killAllRounds": rounds, "clauses": parsed["clauses"],
    }, source)
    set_field("text", parsed["text"], source)
    set_field("turn_mode", "all", "服务端 csn=大回合编号、pr=跨大回合累计主行动序号；默认 all 每大回合全体按站位行动")
    if "cycle_first_side" in rule:
        diffs.append({"sid": None, "field": "rule.cycle_first_side", "before": rule.get("cycle_first_side"),
                      "after": None, "source": "cycle_first_side 不再由回退脚本按 pr 推断"})
        rule.pop("cycle_first_side", None)
    if parsed.get("win_condition"):
        set_field("win_condition", parsed["win_condition"], source)
        if rounds and (parsed["win_condition"].get("type") == "eliminate_all_within_rounds"):
            set_field("round_start_winner", {"side": "B", "round": int(rounds) + 1},
                      source + f" → 第{int(rounds) + 1}大回合开始判 B 胜")
            if rule.get("round_start_winner_source") != "official.kill_all_rounds":
                diffs.append({"sid": None, "field": "rule.round_start_winner_source", "before": rule.get("round_start_winner_source"),
                              "after": "official.kill_all_rounds", "source": source})
                rule["round_start_winner_source"] = "official.kill_all_rounds"
        elif rule.get("round_start_winner_source") == "official.kill_all_rounds":
            diffs.append({"sid": None, "field": "rule.round_start_winner", "before": rule.get("round_start_winner"),
                          "after": None, "source": source})
            rule.pop("round_start_winner", None)
            rule.pop("round_start_winner_source", None)
    if parsed.get("role_stat_buffs"):
        set_field("role_stat_buffs", parsed["role_stat_buffs"], source)
    if parsed.get("stun_kill_sides"):
        set_field("stun_kill_sides", sorted(parsed["stun_kill_sides"]), source)
    elif "stun_kill_sides" in rule:
        diffs.append({"sid": None, "field": "rule.stun_kill_sides", "before": rule.get("stun_kill_sides"),
                      "after": None, "source": source})
        rule.pop("stun_kill_sides", None)
    soul_buffs = parsed.get("soul_skill_buffs") or []
    if soul_buffs:
        model_sids: list[str] = []
        models_dir = os.path.join(SIM_DIR, "models")
        for fn in sorted(os.listdir(models_dir)):
            if not fn.endswith(".json"):
                continue
            try:
                md = load_json(os.path.join(models_dir, fn))
            except Exception:
                continue
            if not isinstance(md, dict) or not md.get("soul"):
                continue
            name = str(md.get("name") or "")
            if any(str(b.get("soulName") or "") and str(b.get("soulName")) in name for b in soul_buffs):
                model_sids.append(str(md.get("sid") or fn[:-5]))
        merged_add: dict[str, float] = {}
        for b in soul_buffs:
            for k, v in (b.get("statsAdd") or {}).items():
                merged_add[k] = merged_add.get(k, 0.0) + float(v)
        if model_sids and merged_add:
            set_field("soul_skills_sids", sorted(set(model_sids)), source)
            set_field("stats_add", {k: int(round(v)) for k, v in merged_add.items()}, source)
        else:
            unmodeled = list(parsed.get("unmodeled_effects") or [])
            unmodeled.append({"kind": "soul_skill_stat_buff",
                              "text": "; ".join(str(b.get("source") or "") for b in soul_buffs),
                              "reason": "未找到对应通灵师模型 sid"})
            set_field("unmodeled_effects", unmodeled, source)
            parsed = dict(parsed)
            parsed["unmodeled_effects"] = unmodeled
    set_field("unmodeled_effects", parsed.get("unmodeled_effects") or [], source)
    return {"official": official, "parsed": parsed}


def build_stage_draft(
    stage_id: str,
    context: dict[str, Any],
    enemy_units: list[dict[str, Any]],
    log_obs: dict[str, Any],
    own_obs: dict[str, Any] | None = None,
    log_br: dict[str, Any] | None = None,
    summon_pair: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """用敌队配置 + 服务端日志生成可被 sim/solve.py 读取的最小关卡草稿。"""
    obs_by_race = {str(u.get("raceId")): u for u in log_obs.get("units") or [] if u.get("raceId") is not None}
    obs_by_name = {str(u.get("name") or ""): u for u in log_obs.get("units") or [] if u.get("name")}
    first_actions = observe_first_actions(log_br)
    enemy = []
    enemy_panel: dict[str, dict[str, Any]] = {}
    enemy_flags: dict[str, dict[str, int]] = {}
    diffs: list[dict[str, Any]] = []
    for u in enemy_units:
        cell = int(u["cell"])
        sid = u.get("sid")
        if not sid or not u.get("modelExists"):
            continue
        entry: dict[str, Any] = {"cell": cell, "sid": str(sid)}
        if u.get("raceId") is not None:
            entry["raceId"] = u.get("raceId")
        enemy.append(entry)
        obs = obs_by_race.get(str(u.get("raceId"))) or obs_by_name.get(str(u.get("name") or ""))
        if not obs:
            continue
        panel: dict[str, Any] = {}
        if obs.get("maxHp") is not None:
            try:
                max_hp = int(float(obs["maxHp"]))
                if max_hp > 0:
                    panel["life"] = max_hp
            except (TypeError, ValueError):
                pass
        if panel:
            enemy_panel[str(sid)] = panel
            diffs.append({"sid": str(sid), "field": "enemy_panel.life", "value": panel["life"], "source": "server_br.or.team[1]"})
        try:
            vigour = int(obs.get("vigour")) if obs.get("vigour") is not None else None
        except (TypeError, ValueError):
            vigour = None
        if vigour is not None and vigour >= 100:
            enemy_flags.setdefault(str(sid), {})["回气储备"] = 1
            diffs.append({"sid": str(sid), "field": "enemy_flags.回气储备", "value": 1, "source": f"server_br vigour={vigour}"})
        elif opening_super_without_vigour(obs, first_actions, 1):
            enemy_flags.setdefault(str(sid), {})["回气储备"] = 1
            diffs.append({"sid": str(sid), "field": "enemy_flags.回气储备", "value": 1,
                          "source": f"server_br 初始气势={vigour} 但首次动作超杀"})
    enemy.sort(key=lambda x: x["cell"])
    enemy_contracts = build_enemy_contracts(enemy_units)
    if enemy_contracts:
        diffs.append({"sid": None, "field": "enemy_contracts", "value": enemy_contracts,
                      "source": "模型 contract_owner_raceId 与日志伴随单位"})
    enemy_initial_vigour = observe_initial_vigour(log_obs, enemy_units)
    own_initial_vigour = observe_initial_vigour(own_obs)
    enemy_initial_shield = observe_initial_shield(log_obs, enemy_units)
    own_initial_shield = observe_initial_shield(own_obs)
    for sid, vig in enemy_initial_vigour.items():
        diffs.append({"sid": sid, "field": "enemy_initial_vigour", "value": vig, "source": "server_br.or.team[1]"})
    for sid, vig in own_initial_vigour.items():
        diffs.append({"sid": sid, "field": "own_initial_vigour", "value": vig, "source": "server_br.or.team[0]"})
    for sid, val in enemy_initial_shield.items():
        diffs.append({"sid": sid, "field": "enemy_initial_shield", "value": val, "source": "server_br.or.team[1] shp"})
    for sid, val in own_initial_shield.items():
        diffs.append({"sid": sid, "field": "own_initial_shield", "value": val, "source": "server_br.or.team[0] shp"})
    stage = {
        "id": stage_id,
        "title": f"逐梦之途 {context.get('nodeName') or ''} 第{context.get('levelIndex')}小关（本地模拟草稿）",
        "target_name": f"敌方队伍 {context.get('enemyTeamId') or ''}".strip(),
        "target_sids": [e["sid"] for e in enemy],
        "date": dt.date.today().isoformat(),
        "source": (
            f"newbietraining map={context.get('mapId')} node={context.get('nodeId')} "
            f"level={context.get('levelIndex')} enemyTeam={context.get('enemyTeamId')}; "
            "敌方队伍配置 + 失败场次服务端战斗日志"
        ),
        "modes": ["逐梦之途"],
        "rule": {
            "type": "newbietraining",
            "text": "",
            "note": "草稿填入日志可观测的站位/生命/初始气势，并按战斗日志伤害反推可观测的敌方攻防面板；服务端 csn 是大回合编号、pr 是跨大回合累计主行动序号，按默认 all 大回合模式模拟（不再按 pr 推断 cycle）；未观测属性保留模型基础值并写入 enemy_inference 未建模缺口，官方规则文本与可建模条款在保存前合并。",
            "turn_mode": "all",
        },
        "enemy": enemy,
        **({"enemy_contracts": enemy_contracts} if enemy_contracts else {}),
        "enemy_panel": enemy_panel,
        "enemy_flags": enemy_flags,
        "enemy_flags_note": "起始气势>=100 或初始气势<100 但首次动作超杀时按[回气储备]=1 映射；精确初始气势同时写入 enemy_initial_vigour。",
        "own_initial_vigour": own_initial_vigour,
        "enemy_initial_vigour": enemy_initial_vigour,
        "own_initial_shield": own_initial_shield,
        "enemy_initial_shield": enemy_initial_shield,
        "constraints": {"max_soul_masters": 1, "own_slots": 6},
        **({"own_contracts": [{"owner": summon_pair.split(":", 1)[0].strip(),
                              "contract": summon_pair.split(":", 1)[1].strip()}]}
           if isinstance(summon_pair, str) and ":" in summon_pair else {}),
        "battleLogEvidence": {
            "found": bool(log_obs.get("found")),
            "battleId": log_obs.get("battleId"),
            "winnerRaw": log_obs.get("winnerRaw"),
            "roundCount": log_obs.get("roundCount"),
            "observedEnemyCount": len(log_obs.get("units") or []),
            "observedOwnCount": len((own_obs or {}).get("units") or []),
        },
        "calibrationDiffs": diffs,
    }
    apply_official_rule_to_stage(stage, context, diffs)
    stage["calibrationDiffs"] = diffs
    return stage, diffs


def calibrate_existing_stage(
    stage: dict[str, Any],
    enemy_units: list[dict[str, Any]],
    log_obs: dict[str, Any],
    own_obs: dict[str, Any] | None = None,
    log_br: dict[str, Any] | None = None,
    summon_pair: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """把服务器日志中可观测到的站位/生命/初始气势/行动节奏合并到已有本地关卡副本。"""
    out = json.loads(json.dumps(stage, ensure_ascii=False))
    obs_by_race = {str(u.get("raceId")): u for u in log_obs.get("units") or [] if u.get("raceId") is not None}
    obs_by_name = {str(u.get("name") or ""): u for u in log_obs.get("units") or [] if u.get("name")}
    diffs: list[dict[str, Any]] = []
    enemy_panel = out.setdefault("enemy_panel", {})
    enemy_flags = out.setdefault("enemy_flags", {})
    first_actions = observe_first_actions(log_br)
    # 补齐/对齐敌阵条目的 raceId 与日志额外伴随单位，便于回放门禁同格多单位匹配。
    enemy_entries = out.setdefault("enemy", [])
    for u in enemy_units:
        sid = u.get("sid")
        if not sid or not u.get("modelExists"):
            continue
        match = next((e for e in enemy_entries if isinstance(e, dict) and str(e.get("sid")) == str(sid)
                      and int(e.get("cell", -1)) == int(u.get("cell", -2))), None)
        if match is None:
            match = {"cell": int(u["cell"]), "sid": str(sid)}
            if u.get("raceId") is not None:
                match["raceId"] = u.get("raceId")
            enemy_entries.append(match)
            diffs.append({"sid": str(sid), "field": "enemy", "after": match, "source": "server_br 额外单位"})
        elif u.get("raceId") is not None and str(match.get("raceId")) != str(u.get("raceId")):
            diffs.append({"sid": str(sid), "field": "enemy.raceId", "before": match.get("raceId"),
                          "after": u.get("raceId"), "source": "敌方队伍配置 raceId"})
            match["raceId"] = u.get("raceId")
    enemy_contracts = build_enemy_contracts(enemy_units)
    if enemy_contracts and out.get("enemy_contracts") != enemy_contracts:
        diffs.append({"sid": None, "field": "enemy_contracts", "before": out.get("enemy_contracts"),
                      "after": enemy_contracts, "source": "模型 contract_owner_raceId 与日志伴随单位"})
        out["enemy_contracts"] = enemy_contracts
    for u in enemy_units:
        sid = u.get("sid")
        if not sid:
            continue
        obs = obs_by_race.get(str(u.get("raceId"))) or obs_by_name.get(str(u.get("name") or ""))
        if not obs:
            continue
        try:
            max_hp = int(float(obs.get("maxHp"))) if obs.get("maxHp") is not None else None
        except (TypeError, ValueError):
            max_hp = None
        if max_hp and max_hp > 0:
            panel = enemy_panel.setdefault(str(sid), {})
            if panel.get("life") != max_hp:
                diffs.append({"sid": str(sid), "field": "enemy_panel.life", "before": panel.get("life"), "after": max_hp, "source": "server_br.or.team[1]"})
                panel["life"] = max_hp
        try:
            vigour = int(obs.get("vigour")) if obs.get("vigour") is not None else None
        except (TypeError, ValueError):
            vigour = None
        if vigour is not None and vigour >= 100:
            flags = enemy_flags.setdefault(str(sid), {})
            if flags.get("回气储备") != 1:
                diffs.append({"sid": str(sid), "field": "enemy_flags.回气储备", "before": flags.get("回气储备"), "after": 1, "source": f"server_br vigour={vigour}"})
                flags["回气储备"] = 1
        elif opening_super_without_vigour(obs, first_actions, 1):
            flags = enemy_flags.setdefault(str(sid), {})
            if flags.get("回气储备") != 1:
                diffs.append({"sid": str(sid), "field": "enemy_flags.回气储备", "before": flags.get("回气储备"),
                              "after": 1, "source": f"server_br 初始气势={vigour} 但首次动作超杀"})
                flags["回气储备"] = 1
    rule = out.setdefault("rule", {})
    if not isinstance(rule, dict):
        rule = {}
        out["rule"] = rule
    if rule.get("turn_mode") == "cycle":
        diffs.append({"sid": None, "field": "rule.turn_mode", "before": "cycle", "after": "all",
                      "source": "服务端 csn=大回合编号、pr=跨大回合累计主行动序号，默认 all 每大回合全体按站位行动"})
        rule["turn_mode"] = "all"
    if isinstance(rule, dict) and "cycle_first_side" in rule:
        diffs.append({"sid": None, "field": "rule.cycle_first_side", "before": rule.get("cycle_first_side"),
                      "after": None, "source": "cycle_first_side 不再由回退脚本按 pr 推断"})
        rule.pop("cycle_first_side", None)
    if "enemy_stargod_mode" in out:
        before = out.pop("enemy_stargod_mode")
        diffs.append({"sid": None, "field": "enemy_stargod_mode", "before": before,
                      "after": None, "source": "删除官方推荐/满配假设"})
    for field, obs, resolved in (("enemy_initial_vigour", log_obs, enemy_units),
                                ("own_initial_vigour", own_obs, None)):
        observed = observe_initial_vigour(obs, resolved)
        target = out.setdefault(field, {})
        for sid, vig in observed.items():
            if target.get(str(sid)) != vig:
                diffs.append({"sid": str(sid), "field": field, "before": target.get(str(sid)), "after": vig, "source": "server_br"})
                target[str(sid)] = vig
    for field, obs, resolved in (("enemy_initial_shield", log_obs, enemy_units),
                                ("own_initial_shield", own_obs, None)):
        observed = observe_initial_shield(obs, resolved)
        target = out.setdefault(field, {})
        for sid, val in observed.items():
            if target.get(str(sid)) != val:
                diffs.append({"sid": str(sid), "field": field, "before": target.get(str(sid)), "after": val, "source": "server_br shp"})
                target[str(sid)] = val
    if diffs:
        out.setdefault("calibrationDiffs", []).extend(diffs)
    try:
        if SIM_DIR not in sys.path:
            sys.path.insert(0, SIM_DIR)
        from log_events import extract_opening_actions, opening_model_gaps
        if isinstance(log_br, dict):
            opening = extract_opening_actions(log_br)
            out["opening"] = opening
            out["model_gaps"] = opening_model_gaps(opening, os.path.join(SIM_DIR, "models"))
    except Exception as exc:
        out["opening"] = {"available": False, "error": str(exc)}
        out["model_gaps"] = [{"kind": "opening_parse_error", "detail": str(exc)}]
    return out, diffs


def _model_battle_start_dealt_bonus(model: dict[str, Any]) -> tuple[float, list[str]]:
    """模型在战斗开始无条件获得的增伤（mod_dealt self/team），用于伤害反推修正。"""
    bonus = 0.0
    sources: list[str] = []
    for tr in model.get("triggers") or []:
        if not isinstance(tr, dict) or tr.get("on") != "battle_start":
            continue
        if tr.get("cond"):
            continue
        for op in tr.get("do") or []:
            if not isinstance(op, dict) or op.get("op") != "mod_dealt":
                continue
            if op.get("who") not in ("self", "team"):
                continue
            try:
                v = float(op.get("v") or 0.0)
            except (TypeError, ValueError):
                continue
            if v:
                bonus += v
                sources.append(f"battle_start:{op.get('who')}:{v:g}")
    return bonus, sources


def _model_battle_start_mods_by_scope(model: dict[str, Any], kind: str) -> tuple[float, float]:
    """返回模型 battle_start 无条件触发的 (team 合计, self 合计) mod_dealt / mod_taken 值。"""
    team = 0.0
    self_v = 0.0
    for tr in model.get("triggers") or []:
        if not isinstance(tr, dict) or tr.get("on") != "battle_start" or tr.get("cond"):
            continue
        for op in tr.get("do") or []:
            if not isinstance(op, dict) or op.get("op") != kind:
                continue
            who = op.get("who")
            if who not in ("self", "team"):
                continue
            try:
                v = float(op.get("v") or 0.0)
            except (TypeError, ValueError):
                continue
            if who == "team":
                team += v
            else:
                self_v += v
    return team, self_v


def _stage_enemy_stat_add(stage: dict[str, Any]) -> float:
    rule = stage.get("rule") if isinstance(stage.get("rule"), dict) else {}
    lc = rule.get("lingchu_lunhui") if isinstance(rule.get("lingchu_lunhui"), dict) else {}
    try:
        return float(lc.get("enemy_stat_add") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _stage_enemy_taken_mod(stage: dict[str, Any]) -> float:
    rule = stage.get("rule") if isinstance(stage.get("rule"), dict) else {}
    lc = rule.get("lingchu_lunhui") if isinstance(rule.get("lingchu_lunhui"), dict) else {}
    try:
        return float(lc.get("enemy_taken_mod") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _load_model_json(sid: str | None) -> dict[str, Any] | None:
    if not sid:
        return None
    path = os.path.join(SIM_DIR, "models", f"{sid}.json")
    if not os.path.exists(path):
        return None
    try:
        return WRITE_UTILS.load_json_object(path, label=f"精灵模型 {sid}")
    except ValueError as exc:
        raise FallbackError(str(exc)) from exc


def _numeric_stat_panel(path: str | None) -> dict[str, dict[str, float]]:
    if not path or not os.path.exists(path):
        return {}
    try:
        data = WRITE_UTILS.load_json_object(path, label="己方数值面板")
    except ValueError as exc:
        raise FallbackError(str(exc)) from exc
    out: dict[str, dict[str, float]] = {}
    for sid, row in data.items():
        if not isinstance(row, dict):
            raise FallbackError(f"己方数值面板 {sid} 必须是对象：{path}")
        stats: dict[str, float] = {}
        for key, value in row.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise FallbackError(f"己方数值面板 {sid}.{key} 必须是数值：{path}")
            stats[str(key)] = float(value)
        out[str(sid)] = stats
    return out


def build_own_chance_map(
    effects: dict[str, Any] | None,
    stargods: dict[str, Any] | None,
    affix_id: int | None = 0,
) -> dict[str, dict[str, float]]:
    """按引擎口径汇总己方星神/效果/百变阵的 chance，用于从战报结果反推敌方概率下界。"""
    if SIM_DIR not in sys.path:
        sys.path.insert(0, SIM_DIR)
    from affix import get_affix  # type: ignore
    from stargod import star_god_effects  # type: ignore

    out: dict[str, dict[str, float]] = {}
    for sid in set(effects or {}) | set(stargods or {}):
        ch: dict[str, float] = {}
        sg = star_god_effects((stargods or {}).get(sid))
        for k, v in (sg.get("chance") or {}).items():
            ch[str(k)] = round(ch.get(str(k), 0.0) + float(v), 6)
        eff = (effects or {}).get(sid) if isinstance((effects or {}).get(sid), dict) else {}
        for k, v in (eff.get("chance") or {}).items():
            try:
                ch[str(k)] = round(ch.get(str(k), 0.0) + float(v), 6)
            except (TypeError, ValueError):
                continue
        affix = get_affix(affix_id)
        for k, v in (affix.get("chance") or {}).items():
            ch[str(k)] = round(ch.get(str(k), 0.0) + float(v), 6)
        if ch:
            out[str(sid)] = ch
    return out


def infer_enemy_build_from_battle_log(
    stage: dict[str, Any],
    log_obs: dict[str, Any],
    own_obs: dict[str, Any] | None,
    log_br: dict[str, Any] | None,
    own_panel_file: str | None = None,
    allow_single_sample: bool = False,
    own_chance: dict[str, dict[str, float]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """从服务端战斗日志反推敌方有效面板，替代官方推荐/满配假设。

    只写入有观测证据的字段：
    - 生命：由 ``extract_enemy_observations`` 的 ``maxHp`` 经 battle_start 反推后已在
      ``enemy_panel.life`` 对齐；
    - 物防/魔防：己方攻击敌方时，按引擎伤害公式
      ``raw = max(0, atk - def) * mult + 0.05 * atk`` 反解，取多命中位数；
    - 物攻/魔攻：敌方攻击己方时，按同一公式反解，取多命中位数。
    反解前按属性克制、暴击 2 倍、格挡 0.5 倍修正，并扣除攻击方模型在 battle_start
    无条件获得的 mod_dealt 增伤（self/team）；目标被击杀导致的实际伤害截断
    不能作为精确样本，但敌方击杀己方时的伤害可作为攻击力下界写入
    ``min_pa/min_ma``（引擎取其与模型/面板攻击的较大值）。免疫、未命中和非正样本不纳入。
    样本不足或分离不出技能附加效果时不写字段，列入 ``unmodeled``；不猜测星神/星轨/
    元魂配置，也不按属性率补未观测属性。
    """
    if not isinstance(log_br, dict) or not isinstance(log_obs, dict) or not log_obs.get("found"):
        return stage, []
    try:
        sys.path.insert(0, SIM_DIR)
        from engine import STAT_KEYS, elem_mult  # type: ignore
    except Exception:
        return stage, []
    out = json.loads(json.dumps(stage, ensure_ascii=False))
    panels = out.setdefault("enemy_panel", {})
    panel_file_map = _numeric_stat_panel(own_panel_file)
    name_map = build_model_name_map()
    if not isinstance(own_obs, dict):
        own_obs = {}

    enemy_entries = [e for e in (out.get("enemy") or []) if isinstance(e, dict)]
    enemy_by_id: dict[Any, dict[str, Any]] = {}
    for u in log_obs.get("units") or []:
        if not isinstance(u, dict) or u.get("teamPetId") is None:
            continue
        race = str(u.get("raceId")) if u.get("raceId") is not None else ""
        cell = u.get("cell")
        candidates = [e for e in enemy_entries
                      if str(e.get("sid")) and (e.get("raceId") is not None
                      and str(e.get("raceId")) == race)]
        exact = [e for e in candidates if cell is not None and int(e.get("cell", -1)) == int(cell)]
        entry = (exact or candidates or [e for e in enemy_entries
                 if str(e.get("sid")) == race])[0] if candidates or any(
                 str(e.get("sid")) == race for e in enemy_entries) else None
        if entry is None:
            continue
        sid = str(entry.get("sid"))
        md = _load_model_json(sid)
        if md is None:
            continue
        enemy_by_id[u["teamPetId"]] = {
            "sid": sid, "model": md, "attr": md.get("attr") or "",
            "stats": md.get("stats") if isinstance(md.get("stats"), dict) else {},
        }

    # battle_start 团队/自身增减伤：校准反推必须与引擎实际生效的 mod 一致，否则敌方面板会重复计算。
    unique_enemy_models: dict[str, dict[str, Any]] = {}
    for info in enemy_by_id.values():
        unique_enemy_models.setdefault(str(info.get("sid")), info["model"])
    team_dealt_start = 0.0
    team_taken_start = 0.0
    self_dealt_start: dict[str, float] = {}
    self_taken_start: dict[str, float] = {}
    for sid_key, model in unique_enemy_models.items():
        td, sd = _model_battle_start_mods_by_scope(model, "mod_dealt")
        tt, st = _model_battle_start_mods_by_scope(model, "mod_taken")
        team_dealt_start += td
        team_taken_start += tt
        self_dealt_start[sid_key] = sd
        self_taken_start[sid_key] = st
    stage_add = _stage_enemy_stat_add(out)
    stage_taken = _stage_enemy_taken_mod(out)

    own_by_id: dict[Any, dict[str, Any]] = {}
    for u in own_obs.get("units") or []:
        if not isinstance(u, dict) or u.get("teamPetId") is None:
            continue
        sid = name_map.get(str(u.get("name") or ""))
        md = _load_model_json(sid)
        panel = panel_file_map.get(str(sid)) if sid else None
        if not sid or md is None or not panel:
            continue
        own_by_id[u["teamPetId"]] = {
            "sid": str(sid), "model": md, "attr": md.get("attr") or "",
            "stats": panel, "chance": (own_chance or {}).get(str(sid)) or {},
        }

    def skill_spec(model: dict[str, Any], si: Any) -> dict[str, Any] | None:
        key = "super" if str(si).startswith("2") else "normal"
        sk = model.get(key)
        if not isinstance(sk, dict):
            return None
        use = sk.get("use")
        mult = float(sk.get("mult") or 0.0)
        if use not in ("pa", "ma") or mult <= 0:
            return None
        return {"use": use, "mult": mult}

    def damage_of(target: dict[str, Any]) -> tuple[float, bool]:
        tn = target.get("tn") if isinstance(target.get("tn"), dict) else {}
        try:
            hp_loss = max(0.0, -float(tn.get("att_hps") or 0.0))
            shield_loss = max(0.0, -float(tn.get("att_shps") or 0.0))
            remain = tn.get("ahp")
            lethal = remain is not None and float(remain) <= 0.0
            return hp_loss + shield_loss, lethal
        except (TypeError, ValueError):
            return 0.0, False

    samples: dict[str, dict[str, list[float]]] = {}
    lower_samples: dict[str, dict[str, list[float]]] = {}
    outcomes: dict[str, dict[str, dict[str, int]]] = {}
    rejected: dict[str, dict[str, int]] = {}
    chance_bounds: dict[str, dict[str, float]] = {}
    attacker_bonus_by_sid: dict[str, tuple[float, list[str]]] = {}

    def _valid_value(value: float) -> bool:
        return value > 0.0 and value == value and value not in (float("inf"), float("-inf"))

    def add_sample(sid: str, stat: str, value: float, *, adopted_stat: str) -> None:
        if not _valid_value(value):
            rejected.setdefault(sid, {})[stat] = rejected.setdefault(sid, {}).get(stat, 0) + 1
            return
        samples.setdefault(sid, {}).setdefault(stat, []).append(float(value))
        _ = adopted_stat

    def add_lower_bound(sid: str, stat: str, value: float) -> None:
        if not _valid_value(value):
            rejected.setdefault(sid, {})[stat] = rejected.setdefault(sid, {}).get(stat, 0) + 1
            return
        lower_samples.setdefault(sid, {}).setdefault(stat, []).append(float(value))

    for seg in log_br.get("fr") or []:
        if not isinstance(seg, dict):
            continue
        for action in seg.get("rl") or []:
            if not isinstance(action, dict) or action.get("si") is None:
                continue
            cti = action.get("cti")
            cci = action.get("cci")
            targets = action.get("trl")
            if cti not in (0, 1) or cci is None or not isinstance(targets, list):
                continue
            if cti == 0:
                attacker = own_by_id.get(cci)
                if not attacker:
                    continue
                sk = skill_spec(attacker["model"], action.get("si"))
                if not sk:
                    continue
                atk = float(attacker["stats"].get(sk["use"], 0.0) or 0.0)
                if atk <= 0.0:
                    continue
                att_bonus, _att_src = _model_battle_start_dealt_bonus(attacker["model"])
                att_factor = max(0.05, 1.0 + att_bonus)
                for target in targets:
                    if not isinstance(target, dict) or target.get("tti") != 1:
                        continue
                    defender = enemy_by_id.get(target.get("tci"))
                    if not defender:
                        continue
                    sid = defender["sid"]
                    out_row = outcomes.setdefault(sid, {}).setdefault("taken", {"hits": 0, "crits": 0, "blocks": 0, "misses": 0})
                    if target.get("ishit") is False:
                        out_row["misses"] += 1
                        continue
                    if target.get("isIm"):
                        continue
                    out_row["hits"] += 1
                    if target.get("iscr"):
                        out_row["crits"] += 1
                    if target.get("isbl"):
                        out_row["blocks"] += 1
                    own_ch = attacker["chance"]
                    if not target.get("iscr") and own_ch.get("crit_rate"):
                        need = round(float(own_ch["crit_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["anti_crit_rate"] = max(float(row.get("anti_crit_rate", 0.0)), need)
                    if target.get("isbl") and own_ch.get("pierce_rate"):
                        need = round(float(own_ch["pierce_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["block_rate"] = max(float(row.get("block_rate", 0.0)), need)
                    dmg, lethal = damage_of(target)
                    if dmg <= 0.0 or lethal:
                        # 己方击杀敌方属于伤害截断，不能反推敌方防御
                        continue
                    k = float(elem_mult(attacker["attr"], defender["attr"]))
                    if target.get("iscr"):
                        k *= 2.0
                    # 服务端 isbl 是格挡标记（本次伤害减半）；护盾吸收另见 att_shps/shp，不是 isbl。
                    if target.get("isbl"):
                        k *= 0.5
                    if k <= 0.0:
                        continue
                    taken_factor = max(0.4, 1.0 + stage_taken + team_taken_start
                                       + self_taken_start.get(str(sid), 0.0))
                    raw = dmg / (k * att_factor * taken_factor)
                    stat = "pd" if sk["use"] == "pa" else "md"
                    # raw = (atk - def) * mult + 0.05 * atk；反解的是含关卡加成的有效防御，需减 stage_add 回填基础面板
                    implied = atk - (raw - 0.05 * atk) / sk["mult"] - stage_add
                    add_sample(sid, stat, implied, adopted_stat=stat)
            else:
                attacker = enemy_by_id.get(cci)
                if not attacker:
                    continue
                sk = skill_spec(attacker["model"], action.get("si"))
                if not sk:
                    continue
                att_bonus_self, att_src = _model_battle_start_dealt_bonus(attacker["model"])
                # _model_battle_start_dealt_bonus 已含本模型的 team 项；改按全队 team 光环 + 自身 self 项统一计算。
                t_dealt, s_dealt = _model_battle_start_mods_by_scope(attacker["model"], "mod_dealt")
                att_bonus = team_dealt_start + self_dealt_start.get(str(attacker["sid"]), 0.0)
                att_src = list(att_src)
                if team_dealt_start:
                    att_src.append(f"enemy_team_start:{team_dealt_start:g}")
                attacker_bonus_by_sid[attacker["sid"]] = (att_bonus, att_src)
                att_factor = max(0.05, 1.0 + att_bonus)
                for target in targets:
                    if not isinstance(target, dict) or target.get("tti") != 0:
                        continue
                    defender = own_by_id.get(target.get("tci"))
                    if not defender:
                        continue
                    sid = attacker["sid"]
                    out_row = outcomes.setdefault(sid, {}).setdefault("dealt", {"hits": 0, "crits": 0, "blocks": 0, "misses": 0})
                    if target.get("ishit") is False:
                        out_row["misses"] += 1
                        continue
                    if target.get("isIm"):
                        continue
                    out_row["hits"] += 1
                    if target.get("iscr"):
                        out_row["crits"] += 1
                    if target.get("isbl"):
                        out_row["blocks"] += 1
                    def_ch = defender["chance"]
                    if def_ch.get("dodge_rate"):
                        need = round(float(def_ch["dodge_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["hit_rate"] = max(float(row.get("hit_rate", 0.0)), need)
                    if target.get("iscr") and def_ch.get("anti_crit_rate"):
                        need = round(float(def_ch["anti_crit_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["crit_rate"] = max(float(row.get("crit_rate", 0.0)), need)
                    dmg, lethal = damage_of(target)
                    if dmg <= 0.0:
                        continue
                    k = float(elem_mult(attacker["attr"], defender["attr"]))
                    if target.get("iscr"):
                        k *= 2.0
                    if target.get("isbl"):
                        k *= 0.5
                    if k <= 0.0:
                        continue
                    raw = dmg / (k * att_factor)
                    dfn = float(defender["stats"].get("pd" if sk["use"] == "pa" else "md", 0.0) or 0.0)
                    stat = "pa" if sk["use"] == "pa" else "ma"
                    # raw = (atk - dfn) * mult + 0.05 * atk；反解有效攻击后减去关卡加回填基础面板
                    implied = (raw + sk["mult"] * dfn) / (sk["mult"] + 0.05) - stage_add
                    if lethal:
                        # 击杀时日志 att_hps 是至少打出的生命损失，反推值只作攻击力下界
                        add_lower_bound(sid, stat, implied)
                    else:
                        add_sample(sid, stat, implied, adopted_stat=stat)

    first_actions = observe_first_actions(log_br)
    obs_by_id = {u.get("teamPetId"): u for u in log_obs.get("units") or []
                 if isinstance(u, dict) and u.get("teamPetId") is not None}
    inference_units: dict[str, Any] = {}
    diffs: list[dict[str, Any]] = []
    for team_pet_id, info in enemy_by_id.items():
        sid = info["sid"]
        obs = obs_by_id.get(team_pet_id) or {}
        panel = panels.get(sid) if isinstance(panels.get(sid), dict) else {}
        fields: dict[str, Any] = {}
        unit_samples = samples.get(sid) or {}
        adopted_any = False
        for stat in ("pa", "pd", "ma", "md"):
            vals = unit_samples.get(stat) or []
            if len(vals) >= 3:
                value = float(sorted(vals)[len(vals) // 2]) if len(vals) % 2 else (
                    sum(sorted(vals)[len(vals) // 2 - 1:len(vals) // 2 + 1]) / 2.0)
                method = "damage_inversion_median"
            elif len(vals) == 2 and min(vals) > 0 and max(vals) / min(vals) <= 1.35:
                value = sum(vals) / 2.0
                method = "damage_inversion_mean_2"
            elif allow_single_sample and len(vals) == 1:
                value = float(vals[0])
                method = "damage_inversion_single_sample"
            else:
                continue
            if value <= 0:
                continue
            value_int = int(round(value))
            detail = {
                "value": value_int,
                "samples": len(vals),
                "min": int(round(min(vals))),
                "max": int(round(max(vals))),
                "method": method,
                "adopted": stat not in panel,
            }
            if sid in attacker_bonus_by_sid and attacker_bonus_by_sid[sid][0]:
                detail["attackerDealtBonus"] = round(attacker_bonus_by_sid[sid][0], 4)
                detail["attackerBonusSources"] = attacker_bonus_by_sid[sid][1]
            fields[stat] = detail
            if stat in panel:
                continue
            panel[stat] = value_int
            adopted_any = True
            diffs.append({
                "sid": sid, "field": f"enemy_panel.{stat}", "value": value_int,
                "sampleCount": len(vals), "source": f"server_br 伤害反推{method}",
            })
        for stat in ("pa", "ma"):
            vals = (lower_samples.get(sid) or {}).get(stat) or []
            if not vals:
                continue
            lb = int(round(max(vals)))
            if lb <= 0:
                continue
            key = f"min_{stat}"
            old_lb = panel.get(key)
            detail = {
                "value": lb, "samples": len(vals),
                "min": int(round(min(vals))), "max": lb,
                "method": "damage_inversion_lethal_lower_bound",
                "adopted": True, "lowerBound": True,
            }
            if sid in attacker_bonus_by_sid and attacker_bonus_by_sid[sid][0]:
                detail["attackerDealtBonus"] = round(attacker_bonus_by_sid[sid][0], 4)
                detail["attackerBonusSources"] = attacker_bonus_by_sid[sid][1]
            fields[key] = detail
            if old_lb is None or float(old_lb) != float(lb):
                panel[key] = lb
                adopted_any = True
                diffs.append({
                    "sid": sid, "field": f"enemy_panel.{key}", "value": lb,
                    "sampleCount": len(vals),
                    "source": "server_br 致死伤害反推攻击力下界",
                })
        out_row = outcomes.get(sid) or {}
        chance_row = chance_bounds.get(sid) or {}
        if chance_row:
            target_chance = out.setdefault("enemy_chance", {}).setdefault(sid, {})
            for key, value in sorted(chance_row.items()):
                rounded = round(float(value), 4)
                fields[f"chance.{key}"] = {
                    "value": rounded,
                    "samples": sum(int((out_row.get(side) or {}).get("hits", 0)) for side in ("dealt", "taken")),
                    "method": "battle_log_outcome_lower_bound",
                    "adopted": True,
                    "lowerBound": True,
                }
                if target_chance.get(key) != rounded:
                    diffs.append({
                        "sid": sid, "field": f"enemy_chance.{key}", "value": rounded,
                        "source": "server_br 命中/暴击/格挡结果下界",
                    })
                    target_chance[key] = rounded
            adopted_any = True
        if "life" in panel:
            fields["life"] = {
                "value": panel.get("life"), "samples": 1,
                "method": "server_maxHp_battle_start_inverse",
                "adopted": True,
                "observedMaxHp": obs.get("maxHp"),
            }
        if "speed" in panel:
            fields["speed"] = {"value": panel.get("speed"), "samples": 1,
                               "method": "stage.enemy_panel", "adopted": True}
        unmodeled: list[str] = []
        for stat in STAT_KEYS:
            if stat in panel:
                continue
            if stat == "speed":
                unmodeled.append("speed: 服务端战报无速度字段，主行动按站位轮转，保留模型基础值")
            elif stat in ("pa", "pd", "ma", "md"):
                n = len(unit_samples.get(stat) or [])
                lb = panel.get(f"min_{stat}") if stat in ("pa", "ma") else None
                if lb is not None:
                    unmodeled.append(f"{stat}: 仅有致死伤害下界 min_{stat}={lb}，缺少非致死精确样本（n={n}）")
                else:
                    unmodeled.append(f"{stat}: 战斗日志伤害反推有效样本不足（n={n}）")
            else:
                unmodeled.append(f"{stat}: 未观测到可反推数据，保留模型基础值")
        if chance_row:
            rest = sorted(set(("hit_rate", "dodge_rate", "crit_rate", "anti_crit_rate",
                               "pierce_rate", "block_rate")) - set(chance_row))
            unmodeled.append(
                "概率属性精确值未知；按日志命中/暴击/格挡结果写入下界 "
                + ", ".join(f"{k}={round(float(v), 4)}" for k, v in sorted(chance_row.items()))
                + (f"；其余未观测概率保留模型基础值：{','.join(rest)}" if rest else "")
            )
        elif out_row:
            unmodeled.append(
                "概率属性（暴击/格挡/命中/闪避/破击）未取得可反推样本：日志样本 "
                + ", ".join(f"{k} hits={v.get('hits', 0)}, crits={v.get('crits', 0)}, blocks={v.get('blocks', 0)}, misses={v.get('misses', 0)}"
                            for k, v in sorted(out_row.items()))
                + "，受技能必暴/必格挡/必中影响，不能与养成概率分离"
            )
        else:
            unmodeled.append("概率属性（暴击/格挡/命中/闪避/破击）未取得可反推样本：无有效出手/受击样本")
        fa = (first_actions.get(1) or {}).get(team_pet_id)
        fields_note = "battle_log_damage_inversion"
        status = ("battle_log_inferred" if (adopted_any or any(
            f.get("adopted") and f.get("method", "").startswith("damage_inversion")
            for f in fields.values())) else ("observed_panel" if panel else "unobserved"))
        inference_units[sid] = {
            "status": status,
            "source": fields_note if status == "battle_log_inferred" else "stage.enemy_panel",
            "fields": fields,
            "evidence": {
                "battleId": log_obs.get("battleId"),
                "maxHp": obs.get("maxHp"),
                "vigour": obs.get("vigour"),
                "firstAction": fa.get("kind") if isinstance(fa, dict) else None,
                "modelStats": info["stats"],
            },
            "observed": {
                "outcomes": out_row,
                "rejectedSamples": rejected.get(sid) or {},
            },
            "unmodeled": unmodeled,
        }
        # 清掉已删除的旧官方模式字段，避免审计里继续出现假设口径。
    if "enemy_stargod_mode" in out:
        before = out.pop("enemy_stargod_mode")
        diffs.append({
            "sid": None, "field": "enemy_stargod_mode", "before": before, "after": None,
            "source": "删除官方推荐/满配假设",
        })
    out["enemy_inference"] = {
        "schema": "aoqi-enemy-inference/1",
        "source": "battle_log",
        "battleId": log_obs.get("battleId"),
        "formula": "raw = max(0, atk - def) * mult + 0.05 * atk; 反推前按属性克制/暴击/格挡修正; 概率字段按日志结果反推下界",
        "units": inference_units,
    }
    if diffs:
        out.setdefault("calibrationDiffs", []).extend(diffs)
    return out, diffs


def align_enemy_panel_life_with_battle_start(
    stage: dict[str, Any],
    log_obs: dict[str, Any],
    enemy_units: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """按引擎 battle_start 后 max_hp 对齐日志观测值。

    服务端 br 的 maxHp 已包含进场属性光环（如英雄技+50000）以及模型自带的
    生命上限倍率；直接把 maxHp 当 enemy_panel.life 会让引擎再乘一次倍率/再加一次
    光环。这里用同一引擎探测单位对 panel.life 的线性响应，反推出真正的前面板值。
    """
    if not isinstance(log_obs, dict) or not log_obs.get("found"):
        return stage, []
    try:
        sys.path.insert(0, SIM_DIR)
        from engine import Battle, load_rules  # type: ignore
        rules = load_rules()
    except Exception:
        return stage, []
    out = json.loads(json.dumps(stage, ensure_ascii=False))
    panel = out.setdefault("enemy_panel", {})
    obs_by_race = {str(u.get("raceId")): u for u in log_obs.get("units") or []
                   if isinstance(u, dict) and u.get("raceId") is not None}
    obs_by_name = {str(u.get("name") or ""): u for u in log_obs.get("units") or []
                   if isinstance(u, dict) and u.get("name")}
    try:
        enemy = [(int(e["cell"]), str(e["sid"])) for e in out.get("enemy") or []]
        if not enemy:
            return stage, []
    except Exception:
        return stage, []

    targets: dict[str, float] = {}
    for cell, sid in enemy:
        unit_spec = next((x for x in enemy_units if str(x.get("sid")) == sid), None)
        if unit_spec is None:
            continue
        obs = None
        if unit_spec.get("raceId") is not None:
            obs = obs_by_race.get(str(unit_spec["raceId"]))
        if obs is None and unit_spec.get("name"):
            obs = obs_by_name.get(str(unit_spec["name"]))
        if obs is None or obs.get("maxHp") is None:
            continue
        try:
            targets[sid] = float(obs["maxHp"])
        except (TypeError, ValueError):
            continue
    if not targets:
        return stage, []

    def measure(st: dict[str, Any]) -> dict[str, float]:
        b = Battle(rules, st, [], enemy, max_rounds=1, seed=1, policy="column")
        b._assign_dragon_lord_authority()
        b._fire_battle_start()
        return {str(u.sid): float(u.max_hp) for u in b.units if u.side == "B"}

    before_life = {sid: panel.get(sid, {}).get("life") for sid in targets
                   if isinstance(panel.get(sid), dict)}
    for _ in range(4):
        cur_pred = measure(out)
        probe = json.loads(json.dumps(out, ensure_ascii=False))
        probe_panel = probe.setdefault("enemy_panel", {})
        delta_life = 100000.0
        for sid in targets:
            if isinstance(probe_panel.get(sid), dict) and probe_panel[sid].get("life") is not None:
                probe_panel[sid]["life"] = float(probe_panel[sid]["life"]) + delta_life
        probe_pred = measure(probe)
        changed = False
        for sid, actual in targets.items():
            if sid not in cur_pred or sid not in probe_pred:
                continue
            if not isinstance(panel.get(sid), dict) or panel[sid].get("life") is None:
                continue
            cur_life = float(panel[sid]["life"])
            if abs(cur_pred[sid] - actual) <= max(1.0, actual * 0.0005):
                continue
            slope = (probe_pred[sid] - cur_pred[sid]) / delta_life
            if slope <= 1e-9:
                continue
            new_life = cur_life + (actual - cur_pred[sid]) / slope
            if new_life <= 0:
                continue
            new_int = int(round(new_life))
            if new_int != int(cur_life):
                panel[sid]["life"] = new_int
                changed = True
        if not changed:
            break
    diffs: list[dict[str, Any]] = []
    for sid, actual in targets.items():
        old = before_life.get(sid)
        cur = panel.get(sid, {}).get("life")
        if old is not None and cur is not None and int(old) != int(cur):
            diffs.append({
                "sid": sid, "field": "enemy_panel.life",
                "before": old, "after": cur,
                "source": "server_br.or.team[1] maxHp 经引擎 battle_start 线性反推前面板",
            })
    if diffs:
        out.setdefault("calibrationDiffs", []).extend(diffs)
    return out, diffs


def find_existing_stage(stage_id: str, explicit: str | None) -> str | None:
    if explicit:
        if not os.path.exists(explicit):
            raise FallbackError(f"找不到指定关卡文件：{explicit}")
        return os.path.abspath(explicit)
    candidate = os.path.join(SIM_DIR, "stages", f"{stage_id}.json")
    return candidate if os.path.exists(candidate) else None


def find_failed_battle_log(result: dict[str, Any], explicit: str | None) -> str | None:
    if explicit:
        if not os.path.exists(explicit):
            raise FallbackError(f"找不到指定战斗日志：{explicit}")
        return os.path.abspath(explicit)
    battle_ops = {"challenge", "challenge-boss", "try-use-pass"}
    steps = result.get("steps") if isinstance(result.get("steps"), list) else []
    for step in reversed(steps):
        if isinstance(step, dict) and step.get("op") in battle_ops and step.get("battleLogPath"):
            if os.path.exists(str(step.get("battleLogPath"))):
                return str(step["battleLogPath"])
    return None


def detect_local_inputs(args: argparse.Namespace) -> tuple[dict[str, str | None], list[str]]:
    base = os.path.dirname(REPO)
    defaults = {
        "own_file": os.path.join(base, "aoqi-own-pool.json"),
        "panel_file": os.path.join(base, "aoqi-sim-profile", "panels.json"),
        "stargod_file": os.path.join(base, "aoqi-sim-profile", "stargods.json"),
        "astrolabe_file": os.path.join(base, "aoqi-sim-profile", "astrolabe.json"),
        "yuanhun_file": os.path.join(base, "aoqi-sim-profile", "yuanhun.json"),
        "effects_file": os.path.join(base, "aoqi-sim-profile", "effects.json"),
    }
    explicit = {
        "own_file": args.own_file,
        "panel_file": args.panel_file,
        "stargod_file": args.stargod_file,
        "astrolabe_file": args.astrolabe_file,
        "yuanhun_file": args.yuanhun_file,
        "effects_file": args.effects_file,
    }
    resolved: dict[str, str | None] = {}
    missing: list[str] = []
    for key, default_path in defaults.items():
        path = explicit.get(key)
        if path:
            if not os.path.exists(path):
                missing.append(f"{key.replace('_file', '')}: {path}")
                resolved[key] = None
            else:
                resolved[key] = os.path.abspath(path)
        else:
            resolved[key] = default_path if os.path.exists(default_path) else None
    if not resolved["own_file"]:
        if not any(m.startswith("own:") for m in missing):
            missing.append("own_file")
    if not resolved["panel_file"]:
        if not any(m.startswith("panel:") for m in missing):
            missing.append("panel_file")
    return resolved, missing


def run_local_solve(
    stage_path: str,
    inputs: dict[str, str | None],
    args: argparse.Namespace,
    solve_out: str,
) -> dict[str, Any]:
    if args.no_solve:
        return {"status": "skipped", "reason": "--no-solve"}
    solve_slots = int(args.slots) + (1 if getattr(args, "summon_pair", None) else 0)
    cmd = [
        sys.executable, os.path.join(SIM_DIR, "solve.py"),
        "--stage-file", stage_path,
        "--own-file", str(inputs["own_file"]),
        "--panel-file", str(inputs["panel_file"]),
        "--slots", str(solve_slots),
        "--restarts", str(int(args.restarts)),
        "--max-rounds", str(int(args.max_rounds)),
        "--battle-seed", str(int(args.battle_seed)),
        "--policy", "column",
        "--out", solve_out,
    ]
    if getattr(args, "summon_pair", None):
        cmd.extend(["--summon-pair", str(args.summon_pair)])
    for key, opt in (
        ("stargod_file", "--stargod-file"),
        ("astrolabe_file", "--astrolabe-file"),
        ("yuanhun_file", "--yuanhun-file"),
        ("effects_file", "--effects-file"),
    ):
        if inputs.get(key):
            cmd.extend([opt, str(inputs[key])])
    try:
        proc = subprocess.run(cmd, cwd=SIM_DIR, capture_output=True, text=True, timeout=float(args.timeout))
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "timeout",
            "command": cmd,
            "outPath": solve_out,
            "error": f"本地求解超过 {args.timeout}s",
            "stdoutTail": str(exc.stdout or "")[-2000:],
            "stderrTail": str(exc.stderr or "")[-2000:],
        }
    return {
        "status": "ok" if proc.returncode == 0 else "failed",
        "returncode": proc.returncode,
        "command": cmd,
        "outPath": solve_out,
        "stdoutTail": (proc.stdout or "")[-2000:],
        "stderrTail": (proc.stderr or "")[-2000:],
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="逐梦之途启发式失败后的本地模拟回退")
    ap.add_argument("--result", required=True, help="aoqi-newbietraining.py auto-challenge 结果 JSON（battle-lost）")
    ap.add_argument("--enemy-team", help="aoqi-newbietraining.py --op enemy-team 输出 JSON")
    ap.add_argument("--stage-file", help="已有本地关卡 JSON；省略时先查 sim/stages/<stageId>.json")
    ap.add_argument("--battle-log", help="服务端战斗日志 JSON；省略时使用结果中失败步骤的 battleLogPath")
    ap.add_argument("--map-id", type=int, help="结果缺少 stopContext 时手动指定地图 id")
    ap.add_argument("--node", type=int, help="结果缺少 stopContext 时手动指定节点 id")
    ap.add_argument("--level-index", type=int, help="结果缺少 stopContext 时手动指定 1 基关卡序号")
    ap.add_argument("--enemy-team-id", type=int, help="结果缺少 stopContext 时手动指定敌方队伍 id")
    ap.add_argument("--stage-out", help="校准后的关卡草稿输出（仓库外；默认与 --out 同目录 <stageId>.stage.json）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"回退结果输出（仓库外，默认 {DEFAULT_OUT}）")
    ap.add_argument("--own-file", help="本地模拟候选池 JSON（默认自动探测上级目录 aoqi-own-pool.json）")
    ap.add_argument("--panel-file", help="实际面板 JSON（默认自动探测上级目录 aoqi-sim-profile/panels.json）")
    ap.add_argument("--stargod-file", help="星神槽位 JSON（默认自动探测）")
    ap.add_argument("--astrolabe-file", help="星轨 JSON（默认自动探测）")
    ap.add_argument("--yuanhun-file", help="元魂 JSON（默认自动探测）")
    ap.add_argument("--effects-file", help="面板外效果 JSON（默认自动探测）")
    ap.add_argument("--slots", type=int, default=6, help="本地求解普通位上阵数量（默认 6；传 --summon-pair 时自动+1）")
    ap.add_argument("--summon-pair", default=None,
                    help="契约配对（模型 sid）：召唤师sid:契约兽sid；传给 sim/solve.py 要求双方同时在阵、站位自由并启用 7 位")
    ap.add_argument("--restarts", type=int, default=8, help="本地求解 restarts（默认 8）")
    ap.add_argument("--max-rounds", type=int, default=30, help="本地模拟最大回合（默认 30）")
    ap.add_argument("--battle-seed", type=int, default=1, help="本地模拟固定种子（默认 1）")
    ap.add_argument("--timeout", type=float, default=180.0, help="本地求解超时秒数（默认 180）")
    ap.add_argument("--no-solve", action="store_true", help="只准备/校准关卡，不执行本地求解")
    return ap


def run_fallback(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    out_path = assert_outside_repo(args.out, "--out")
    result = load_json(args.result)
    if not isinstance(result, dict):
        raise FallbackError("结果 JSON 必须是对象")
    if result.get("stopReason") != "battle-lost":
        raise FallbackError(f"只有 stopReason=battle-lost 才进入本地模拟回退，当前：{result.get('stopReason')!r}")
    ctx = dict(result.get("stopContext") or {})
    if args.map_id is not None:
        ctx["mapId"] = args.map_id
    if args.node is not None:
        ctx["nodeId"] = args.node
    if args.level_index is not None:
        ctx["levelIndex"] = args.level_index
    if args.enemy_team_id is not None:
        ctx["enemyTeamId"] = args.enemy_team_id
    if not ctx.get("mapId") or not ctx.get("nodeId") or not ctx.get("levelIndex"):
        raise FallbackError("结果缺少 stopContext（mapId/nodeId/levelIndex），可用 --map-id --node --level-index 补全")
    stage_id = str(ctx.get("stageId") or f"newbietraining-m{ctx['mapId']}n{ctx['nodeId']}l{ctx['levelIndex']}")
    ctx["stageId"] = stage_id

    enemy_team_path = args.enemy_team
    if not enemy_team_path:
        team_id = ctx.get("enemyTeamId")
        if team_id:
            guess = os.path.join(os.path.dirname(REPO), f"aoqi-newbietraining-enemy-m{ctx['mapId']}n{ctx['nodeId']}l{ctx['levelIndex']}.json")
            if os.path.exists(guess):
                enemy_team_path = guess
    existing_stage_path = find_existing_stage(stage_id, args.stage_file)
    battle_log_path = find_failed_battle_log(result, args.battle_log)
    log_obs: dict[str, Any] = {"found": False, "units": []}
    own_obs: dict[str, Any] = {"found": False, "units": []}
    br: dict[str, Any] | None = None
    if battle_log_path:
        br = extract_raw_br(load_json(battle_log_path))
        log_obs = extract_enemy_observations(br)
        own_obs = extract_own_observations(br)
    else:
        log_obs["note"] = "未找到失败场次服务端战斗日志（auto-challenge 需传 --battle-log-dir 才会落盘）"

    enemy_units: list[dict[str, Any]] = []
    missing_models: list[dict[str, Any]] = []
    enemy_from_file = bool(enemy_team_path)
    if enemy_team_path:
        enemy_team = load_json(enemy_team_path)
        raw_units = normalize_enemy_pose(enemy_team)
        enemy_units, missing_models = resolve_enemy_models(raw_units)
    if not enemy_units and log_obs.get("found"):
        enemy_units, missing_models = enemy_units_from_log_observations(log_obs)
        enemy_from_file = False
    if enemy_units and log_obs.get("found") and enemy_from_file:
        enemy_units, extra_log_units, extra_missing = merge_log_only_enemies(enemy_units, log_obs)
        if extra_missing:
            missing_models.extend(extra_missing)
    if existing_stage_path is None and not enemy_units:
        raise FallbackError("缺少本地关卡且没有 --enemy-team，且失败战报无可恢复的敌方站位，无法生成模拟草稿")

    inputs, local_missing = detect_local_inputs(args)
    calibration_diffs: list[dict[str, Any]] = []
    if existing_stage_path:
        stage = load_json(existing_stage_path)
        stage_source = "existing-stage"
        if enemy_units and log_obs.get("found"):
            stage, calibration_diffs = calibrate_existing_stage(stage, enemy_units, log_obs, own_obs, log_br=br)
    else:
        stage, calibration_diffs = build_stage_draft(stage_id, ctx, enemy_units, log_obs, own_obs, log_br=br,
                                                    summon_pair=getattr(args, "summon_pair", None))
        stage_source = "server-log-draft"
    if enemy_units and log_obs.get("found"):
        stage, life_diffs = align_enemy_panel_life_with_battle_start(stage, log_obs, enemy_units)
        calibration_diffs.extend(life_diffs)
    if log_obs.get("found") and br is not None:
        own_chance: dict[str, dict[str, float]] = {}
        try:
            if inputs.get("effects_file"):
                eff = load_json(str(inputs["effects_file"]))
                if isinstance(eff, dict):
                    for sid_, row in eff.items():
                        if isinstance(row, dict) and isinstance(row.get("chance"), dict):
                            own_chance.setdefault(str(sid_), {}).update(
                                {k: float(v) for k, v in row["chance"].items()
                                 if isinstance(v, (int, float))})
            if inputs.get("stargod_file"):
                sys.path.insert(0, SIM_DIR)
                from stargod import star_god_effects  # type: ignore
                sg_map = load_json(str(inputs["stargod_file"]))
                if isinstance(sg_map, dict):
                    for sid_, entries in sg_map.items():
                        sg_ch = (star_god_effects(entries).get("chance") or {})
                        if sg_ch:
                            row = own_chance.setdefault(str(sid_), {})
                            for k, v in sg_ch.items():
                                row[k] = round(float(row.get(k, 0.0)) + float(v), 6)
        except Exception:
            own_chance = {}
        stage, infer_diffs = infer_enemy_build_from_battle_log(
            stage, log_obs, own_obs, br, inputs.get("panel_file"),
            own_chance=own_chance)
        calibration_diffs.extend(infer_diffs)
    apply_official_rule_to_stage(stage, ctx, calibration_diffs)
    stage.setdefault("id", stage_id)
    stage_out = assert_outside_repo(
        args.stage_out or os.path.join(os.path.dirname(out_path), f"{stage_id}.stage.json"),
        "--stage-out",
    )
    write_json(stage_out, stage)

    rule_gaps = (stage.get("rule") or {}).get("unmodeled_effects") or []
    missing_reasons = []
    if missing_models:
        missing_reasons.append(f"missingModels: {len(missing_models)}")
    if local_missing:
        missing_reasons.extend(local_missing)
    if missing_models or local_missing:
        sim = {
            "status": "blocked-missing-data",
            "missingModels": missing_models,
            "missingLocalInputs": local_missing,
            "reason": "本地模型/账号模拟输入不全，未执行求解；先用上面的缺失项补齐或按战斗日志继续校准关卡",
        }
    elif rule_gaps:
        missing_reasons.append(f"unmodeledRule: {len(rule_gaps)}")
        sim = {
            "status": "blocked-unmodeled-rule",
            "unmodeledEffects": rule_gaps,
            "missingModels": missing_models,
            "missingLocalInputs": local_missing,
            "reason": "官方关卡规则存在尚未建模的条款，未执行求解；先补齐规则参数/引擎建模，不能把当前结果当作无解或可挑战结论",
        }
    else:
        solve_out = os.path.join(os.path.dirname(out_path), f"{stage_id}.solve.json")
        sim = run_local_solve(stage_out, inputs, args, solve_out)
        sim["missingModels"] = missing_models
        sim["missingLocalInputs"] = local_missing

    summary = {
        "schema": SCHEMA,
        "ok": not missing_reasons,
        "applied": False,
        "resultPath": os.path.abspath(args.result),
        "stopContext": ctx,
        "stageId": stage_id,
        "stageSource": stage_source,
        "stagePath": stage_out,
        "enemyTeamPath": os.path.abspath(enemy_team_path) if enemy_team_path else None,
        "battleLogPath": battle_log_path,
        "battleLogFound": bool(log_obs.get("found")),
        "battleLogEvidence": {
            "battleId": log_obs.get("battleId"),
            "winnerRaw": log_obs.get("winnerRaw"),
            "roundCount": log_obs.get("roundCount"),
            "observedEnemyCount": len(log_obs.get("units") or []),
            "note": log_obs.get("note"),
        },
        "calibrationDiffs": calibration_diffs,
        "ruleUnmodeledEffects": rule_gaps,
        "missingModels": missing_models,
        "localInputs": inputs,
        "sim": sim,
        "collectedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "errors": missing_reasons,
    }
    write_json(out_path, summary)
    return (3 if missing_reasons else 0), summary


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        code, summary = run_fallback(args)
    except FallbackError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=1))
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
