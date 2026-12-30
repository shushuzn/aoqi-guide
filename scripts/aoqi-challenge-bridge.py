#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挑战 → 培养只读桥接：把目标关卡/阵容瓶颈映射为当前账号的培养预览计划。

输入账号培养状态、可选本地求解/多 seed 确认结果、战报摘要与关卡/候选目标，
输出 `aoqi-challenge-bridge/1` JSON。脚本只读，不发送任何账号写请求；输出必须位于仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SIM_DIR = os.path.join(REPO, "sim")
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge-bridge.json")
DEFAULT_POOL = os.path.join(os.path.dirname(REPO), "aoqi-own-pool-pack-maxed.json")
DEFAULT_PANEL = os.path.join(os.path.dirname(REPO), "aoqi-own-panels.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_INDEX = os.path.join(REPO, "docs", "data", "spirits-index.json")
DEFAULT_STAGES_DIR = os.path.join(SIM_DIR, "stages")
SCHEMA = "aoqi-challenge-bridge/1"


def _load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_module("aoqi_write_utils_for_challenge_bridge", "aoqi-write-utils.py")


def load_pareto_module():
    return _load_module("aoqi_cultivate_pareto_for_challenge_bridge", "aoqi-cultivate-pareto.py")


def read_json(path: str) -> Any:
    with open(os.path.abspath(path), "r", encoding="utf-8") as fh:
        return json.load(fh)


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _int_list(values: Any, *, label: str = "petIds") -> list[int]:
    out: list[int] = []
    if values is None:
        return out
    if isinstance(values, str):
        items = [x.strip() for x in values.split(",") if x.strip()]
    elif isinstance(values, (list, tuple, set)):
        items = list(values)
    else:
        raise ValueError(f"{label} 必须是逗号分隔字符串或整数列表")
    for value in items:
        if isinstance(value, bool):
            raise ValueError(f"{label} 含非法整数：{value!r}")
        if isinstance(value, int):
            n = value
        elif isinstance(value, str) and value.strip().lstrip("+-").isdigit():
            n = int(value.strip())
        else:
            raise ValueError(f"{label} 含非法整数：{value!r}")
        if n <= 0:
            raise ValueError(f"{label} 含非正整数：{value!r}")
        if n not in out:
            out.append(n)
    return out


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="--out", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def state_pets(state: dict, *, source: str = "") -> list[dict]:
    if not isinstance(state, dict):
        raise ValueError("账号状态必须是对象")
    pets = state.get("pets")
    if pets is None:
        pets = []
    return WRITE_UTILS.require_object_list(pets, label="账号状态 pets", source=source)


def load_state(path: str) -> dict:
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"培养状态读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("pets"), list):
        raise ValueError(f"培养状态缺少 pets 列表：{path}")
    WRITE_UTILS.require_object_list(data["pets"], label="培养状态 pets", source=path)
    return data


def load_stage_meta(stage_id: str | None = None, stage_file: str | None = None,
                    stages_dir: str = DEFAULT_STAGES_DIR) -> tuple[dict | None, str | None]:
    if stage_file:
        path = os.path.abspath(stage_file)
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            raise ValueError(f"关卡文件读取失败：{path}：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"关卡文件不是对象：{stage_file}")
        return data, path
    if not stage_id:
        return None, None
    safe = os.path.basename(str(stage_id))
    path = os.path.join(stages_dir, f"{safe}.json")
    if os.path.exists(path):
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            raise ValueError(f"关卡文件读取失败：{path}：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"关卡文件不是对象：{path}")
        return data, path
    return None, None


def select_candidate(candidate_doc: Any, *, race_id: int | None = None,
                     name: str | None = None) -> dict | None:
    if candidate_doc is None:
        return None
    if not isinstance(candidate_doc, dict):
        raise ValueError("候选文档根节点必须是对象")
    candidates = candidate_doc.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("候选文档缺少 candidates 列表")
    WRITE_UTILS.require_object_list(candidates, label="候选文档 candidates")
    for cand in candidates:
        if race_id and _int(cand.get("dictRaceId"), 0) == int(race_id):
            return cand
        if name and str(cand.get("name") or "") == str(name):
            return cand
    if race_id or name:
        return None
    return candidates[0] if candidates else None


def load_candidate_doc(path: str | None) -> dict | None:
    if not path:
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"候选文件读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"候选文件根节点必须是对象：{path}")
    if data.get("schema") != "aoqi-challenge-candidates/2":
        raise ValueError(f"候选文件 schema 不符合 aoqi-challenge-candidates/2：{data.get('schema')!r}")
    if not isinstance(data.get("candidates"), list):
        raise ValueError(f"候选文件缺少 candidates 列表：{path}")
    WRITE_UTILS.require_object_list(data["candidates"], label="候选文件 candidates", source=path)
    return data


def load_sid_index(index_path: str | None = None) -> tuple[list | None, dict]:
    """读取官方精灵索引；缺文件返回空状态，已存在但损坏或结构非法直接带路径报错。"""
    path = os.path.abspath(index_path or DEFAULT_INDEX)
    status = {"path": path, "provided": bool(index_path), "status": "missing",
              "rowCount": 0, "reason": "找不到精灵索引文件"}
    if not os.path.exists(path):
        return None, status
    try:
        index = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"精灵索引读取失败：{path}：{exc}") from exc
    if not isinstance(index, dict) or not isinstance(index.get("rows"), list):
        raise ValueError(f"精灵索引必须是含 rows 列表的对象：{path}")
    rows = index["rows"]
    for row_index, row in enumerate(rows):
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            raise ValueError(f"精灵索引 rows 第 {row_index} 项格式非法：{path}")
        for cell_index in (0, 1):
            cell = row[cell_index]
            if isinstance(cell, bool) or not isinstance(cell, (str, int)):
                raise ValueError(
                    f"精灵索引 rows 第 {row_index} 项第 {cell_index + 1} 列类型非法：{path}")
    status.update({"status": "ok", "rowCount": len(rows), "reason": ""})
    return rows, status


def build_sid_pet_map_with_status(state: dict, index_path: str | None = None) -> tuple[dict[str, dict], dict]:
    """建立模型 sid → 账号实例映射，并返回精灵索引读取状态。"""
    pets = state_pets(state)
    mapping: dict[str, dict] = {}
    for pet in pets:
        sid = pet.get("sid") or pet.get("modelSid")
        if sid:
            mapping.setdefault(str(sid), pet)
    rows, status = load_sid_index(index_path)
    if rows is None:
        return mapping, status
    by_name: dict[str, list[dict]] = {}
    for pet in pets:
        name = str(pet.get("name") or "").strip()
        if name:
            by_name.setdefault(name, []).append(pet)
    for row in rows:
        sid = str(row[0] or "").strip()
        name = str(row[1] or "").strip()
        if not sid or not name or sid in mapping or name not in by_name:
            continue
        best = max(by_name[name], key=lambda p: (_int(p.get("power")), _int(p.get("id"))))
        mapping[sid] = best
    return mapping, status


def build_sid_pet_map(state: dict, index_path: str | None = None) -> dict[str, dict]:
    """建立模型 sid → 账号实例的映射：优先状态显式 sid，其次按官方索引同名匹配。"""
    return build_sid_pet_map_with_status(state, index_path)[0]


def extract_lineup_sids(solve_doc: dict | None, lineup_sids: list | None = None) -> tuple[list[list], int | None]:
    """从求解结果第一条候选或显式列表提取 [[cell, sid], ...]；非法条目直接报错。"""
    def parse_item(item, label: str) -> list:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            raise ValueError(f"{label} 必须是 [cell, sid] 形式")
        cell, sid = item[0], item[1]
        if isinstance(cell, bool) or not isinstance(cell, int):
            raise ValueError(f"{label} 的 cell 必须是整数：{cell!r}")
        if isinstance(sid, bool) or not isinstance(sid, (str, int)):
            raise ValueError(f"{label} 的 sid 非法：{sid!r}")
        sid_text = str(sid).strip()
        if not sid_text:
            raise ValueError(f"{label} 的 sid 不能为空")
        return [cell, sid_text]

    if lineup_sids is not None:
        if not isinstance(lineup_sids, list):
            raise ValueError("lineup_sids 必须是列表")
        out = [parse_item(item, f"lineup_sids 第 {idx} 项") for idx, item in enumerate(lineup_sids)]
        if out:
            return sorted(out, key=lambda x: (x[0], x[1])), None
    if solve_doc is None:
        return [], None
    if not isinstance(solve_doc, dict):
        raise ValueError("求解结果必须是 JSON 对象")
    results = solve_doc.get("results")
    if results is None:
        return [], None
    if not isinstance(results, list):
        raise ValueError("求解结果 results 必须是列表")
    for idx, result in enumerate(results):
        if not isinstance(result, dict):
            raise ValueError(f"求解结果 results 第 {idx} 项必须是对象")
        state = result.get("state")
        if state is None:
            continue
        if not isinstance(state, list):
            raise ValueError(f"求解结果 results 第 {idx} 项 state 必须是列表")
        if not state:
            continue
        out = [parse_item(item, f"求解结果 results 第 {idx} 项 state 第 {j} 项")
               for j, item in enumerate(state)]
        if out:
            return sorted(out, key=lambda x: (x[0], x[1])), idx
    return [], None


def derive_confirm_status(solve_doc: dict | None, confirm_doc: dict | None) -> tuple[str, str | None, str | None]:
    if not isinstance(solve_doc, dict):
        return "needs_solve", None, None
    verdict = solve_doc.get("verdict")
    note = solve_doc.get("verdict_note") or solve_doc.get("note")
    if verdict == "incomplete_rule_model":
        return "unmodeled_rule", verdict, note
    if not solve_doc.get("solution_found"):
        return ("no_solution_found" if verdict in (None, "no_solution_found") else "failed"), verdict, note
    if isinstance(confirm_doc, dict):
        cverdict = confirm_doc.get("verdict")
        if cverdict == "confirmed":
            return "confirmed", verdict, confirm_doc.get("note") or note
        if cverdict == "provisional":
            return "provisional", verdict, confirm_doc.get("note") or note
        if cverdict == "failed":
            return "failed", verdict, confirm_doc.get("note") or note
        return "needs_confirm", verdict, note
    return "needs_confirm", verdict, note


def panel_freshness(panel_file: str | None, max_age_minutes: float = 30,
                    now: dt.datetime | None = None) -> dict:
    if not panel_file:
        return {"path": None, "provided": False, "status": "not_provided",
                "stale": False, "ageMinutes": None, "reason": ""}
    path = os.path.abspath(panel_file)
    if not os.path.exists(path):
        return {"path": path, "provided": True, "status": "missing",
                "stale": True, "ageMinutes": None, "reason": "找不到面板文件"}
    current = now or dt.datetime.now(dt.timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=dt.timezone.utc)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            panel = json.load(fh)
    except (OSError, ValueError) as exc:
        current_age = max(0.0, (current - dt.datetime.fromtimestamp(
            os.path.getmtime(path), tz=dt.timezone.utc)).total_seconds() / 60.0)
        return {"path": path, "provided": True, "status": "invalid", "stale": True,
                "ageMinutes": round(current_age, 2),
                "reason": f"面板文件不是合法 JSON：{exc}"}
    if not isinstance(panel, dict):
        current_age = max(0.0, (current - dt.datetime.fromtimestamp(
            os.path.getmtime(path), tz=dt.timezone.utc)).total_seconds() / 60.0)
        return {"path": path, "provided": True, "status": "invalid", "stale": True,
                "ageMinutes": round(current_age, 2), "reason": "面板文件必须是 JSON 对象"}
    mtime = dt.datetime.fromtimestamp(os.path.getmtime(path), tz=dt.timezone.utc)
    age = max(0.0, (current - mtime).total_seconds() / 60.0)
    stale = age > float(max_age_minutes)
    return {"path": path, "provided": True, "status": "stale" if stale else "ok",
            "stale": stale, "ageMinutes": round(age, 2),
            "reason": f"面板文件已过 {age:.1f} 分钟，超过上限 {max_age_minutes:g} 分钟" if stale else ""}


def extract_battle_units(report: dict | None) -> dict[str, dict]:
    if not isinstance(report, dict):
        return {}
    if isinstance(report.get("battleLogReport"), dict):
        report = report["battleLogReport"]
    teams = report.get("teams")
    if not isinstance(teams, list) or not teams:
        return {}
    me_team = None
    for team in teams:
        if isinstance(team, dict) and team.get("side") == "me":
            me_team = team
            break
    if me_team is None:
        me_team = next((t for t in teams if isinstance(t, dict)), None)
    if not isinstance(me_team, dict):
        return {}
    units = me_team.get("units")
    if not isinstance(units, list):
        return {}
    out: dict[str, dict] = {}
    total_damage = sum(max(0, _int(u.get("damageDealt"))) for u in units if isinstance(u, dict))
    for unit in units:
        if not isinstance(unit, dict):
            continue
        name = str(unit.get("name") or "").strip()
        if not name:
            continue
        death_turns = unit.get("deathTurns") if isinstance(unit.get("deathTurns"), list) else []
        turns = [_int(t, 0) for t in death_turns if _int(t, 0) > 0]
        dealt = _int(unit.get("damageDealt"))
        out[name] = {
            "name": name,
            "damageDealt": dealt,
            "damageTaken": _int(unit.get("damageTaken")),
            "deathCount": _int(unit.get("deathCount")),
            "deathTurns": turns,
            "reviveCount": _int(unit.get("reviveCount")),
            "finalHp": _int(unit.get("finalHp")),
            "aliveAtEnd": bool(unit.get("aliveAtEnd")),
            "damageShare": round(dealt / total_damage, 4) if total_damage > 0 else None,
        }
    return out


def _battle_flags(stats: dict | None) -> dict:
    if not isinstance(stats, dict):
        return {}
    turns = stats.get("deathTurns") or []
    died_early = any(t <= 1 for t in turns)
    died = bool(stats.get("deathCount")) or stats.get("aliveAtEnd") is False
    zero_damage = stats.get("damageDealt") == 0
    return {"diedEarly": died_early, "died": died, "zeroDamage": zero_damage}


def _battle_reasons(stats: dict, flags: dict) -> list[str]:
    reasons = []
    if flags.get("diedEarly"):
        turns = ",".join(str(t) for t in (stats.get("deathTurns") or []))
        reasons.append(f"战报：第 {turns} 回合早阵亡")
    elif flags.get("died"):
        reasons.append(f"战报：阵亡 {stats.get('deathCount', 0)} 次，结算存活={stats.get('aliveAtEnd')}")
    if flags.get("zeroDamage"):
        reasons.append("战报：造成伤害为 0")
    if stats.get("damageShare") is not None and stats.get("damageShare") <= 0.05 and not flags.get("zeroDamage"):
        reasons.append(f"战报：伤害占比仅 {stats.get('damageShare')}")
    return reasons


def _pet_public(pet: dict) -> dict:
    return {
        "petId": _int(pet.get("id")),
        "raceId": _int(pet.get("raceId")),
        "name": str(pet.get("name") or ""),
        "sid": str(pet.get("sid") or pet.get("modelSid") or ""),
        "level": _int(pet.get("level")),
    }


def _action_public(action: dict, pet: dict, severity: int, relevance: str) -> dict:
    return {
        "petId": _int(pet.get("id")),
        "raceId": _int(pet.get("raceId")),
        "sid": str(pet.get("sid") or pet.get("modelSid") or ""),
        "name": str(pet.get("name") or ""),
        "op": action.get("op"),
        "args": action.get("args") or [],
        "reason": action.get("reason"),
        "command": action.get("command"),
        "expectedPowerGain": action.get("expectedPowerGain"),
        "estimatedCost": action.get("estimatedCost"),
        "costUnit": action.get("costUnit"),
        "efficiency": action.get("efficiency"),
        "priorityScore": action.get("priorityScore"),
        "resourceWeight": action.get("resourceWeight"),
        "feasible": action.get("feasible", True),
        "challengeGoal": True,
        "challengeRelevance": relevance,
        "targetPetPriority": severity,
    }


def _solve_command(stage_id: str | None, stage_path: str | None, pool_file: str | None,
                   panel_file: str | None, profile_args: list[str] | None = None) -> str | None:
    parts = ["python3", "sim/solve.py"]
    if stage_path:
        parts += ["--stage-file", stage_path]
    elif stage_id:
        parts += ["--stage", str(stage_id)]
    else:
        return None
    if pool_file:
        parts += ["--own-file", pool_file]
    if panel_file:
        parts += ["--panel-file", panel_file]
    parts += profile_args or []
    parts += ["--out", "<solve-out.json>"]
    return " ".join(parts)


def _confirm_command(stage_id: str | None, stage_path: str | None, pool_file: str | None,
                     panel_file: str | None, lineup_sids: list[list] | None,
                     profile_args: list[str] | None = None) -> str | None:
    if not lineup_sids:
        return None
    parts = ["python3", "sim/confirm.py"]
    if stage_path:
        parts += ["--stage-file", stage_path]
    elif stage_id:
        parts += ["--stage", str(stage_id)]
    else:
        return None
    if pool_file:
        parts += ["--own-file", pool_file]
    if panel_file:
        parts += ["--panel-file", panel_file]
    spec = ",".join(f"{_int(c)}:{sid}" for c, sid in lineup_sids)
    parts += ["--lineup", spec]
    parts += profile_args or []
    parts += ["--out", "<confirm-out.json>"]
    return " ".join(parts)


def build_plan(*, state: dict, stage: dict | None = None, stage_id: str | None = None,
               stage_path: str | None = None, solve_doc: dict | None = None,
               confirm_doc: dict | None = None, battle_report: dict | None = None,
               candidate: dict | None = None, race_id: int | None = None,
               sid_index_path: str | None = None, state_path: str | None = None,
               panel_file: str | None = None, pool_file: str | None = None,
               lineup_sids: list | None = None, goal_pet_ids: list | str | None = None,
               profile_args: list[str] | None = None, max_actions: int = 8,
               max_state_age_minutes: float = 30, now: dt.datetime | None = None,
               pareto_mod=None, source_reason: str | None = None) -> dict:
    """纯只读构建桥接计划；不发送账号请求，不修改输入对象。"""
    pareto_mod = pareto_mod or load_pareto_module()
    current = now or dt.datetime.now(dt.timezone.utc)
    freshness = pareto_mod.state_freshness(state, max_state_age_minutes, now=current)
    panel = panel_freshness(panel_file, max_state_age_minutes, now=current)
    confirm_status, solve_verdict, verdict_note = derive_confirm_status(solve_doc, confirm_doc)

    if stage is None and stage_id and not stage_path:
        stage, stage_path = load_stage_meta(stage_id=stage_id)
    if stage_id is None and isinstance(stage, dict):
        stage_id = str(stage.get("id") or "") or None
    if stage_id is None and isinstance(candidate, dict):
        stages = candidate.get("stages") if isinstance(candidate.get("stages"), list) else []
        if stages:
            stage_id = str(stages[0])
            if stage is None:
                stage, stage_path = load_stage_meta(stage_id=stage_id)
    if race_id is None and isinstance(candidate, dict):
        race_id = _int(candidate.get("dictRaceId"), 0) or None
    if race_id is None and isinstance(stage, dict):
        tids = stage.get("target_race_ids") if isinstance(stage.get("target_race_ids"), list) else []
        race_id = _int(tids[0], 0) if tids else None

    pets = state_pets(state)
    pet_by_id = {_int(p.get("id")): p for p in pets if _int(p.get("id")) > 0}
    sid_map, sid_index_status = build_sid_pet_map_with_status(state, sid_index_path)
    raw_lineup, candidate_index = extract_lineup_sids(solve_doc, lineup_sids)
    battle_units = extract_battle_units(battle_report)

    lineup_pets: list[dict] = []
    unresolved_sids: list[str] = []
    mapped_by_id: dict[int, dict] = {}
    for cell, sid in raw_lineup:
        pet = sid_map.get(str(sid))
        if pet is None:
            unresolved_sids.append(str(sid))
            lineup_pets.append({"cell": cell, "sid": str(sid), "petId": None, "name": None,
                                "raceId": None, "mapped": False, "source": "solveLineup"})
            continue
        pid = _int(pet.get("id"))
        mapped_by_id[pid] = pet
        entry = {"cell": cell, "sid": str(sid), "petId": pid, "name": str(pet.get("name") or ""),
                 "raceId": _int(pet.get("raceId")), "mapped": True, "source": "solveLineup"}
        stats = battle_units.get(str(pet.get("name") or ""))
        if stats:
            entry["battleStats"] = stats
        lineup_pets.append(entry)

    explicit_goal_ids = _int_list(goal_pet_ids)
    focus_pets: list[dict] = []
    for pid in explicit_goal_ids:
        pet = pet_by_id.get(pid)
        if pet is None or pid in mapped_by_id:
            continue
        mapped_by_id[pid] = pet
        focus_pets.append(pet)
        entry = {"cell": None, "sid": str(pet.get("sid") or pet.get("modelSid") or ""),
                 "petId": pid, "name": str(pet.get("name") or ""),
                 "raceId": _int(pet.get("raceId")), "mapped": True, "source": "goalPetIds"}
        stats = battle_units.get(str(pet.get("name") or ""))
        if stats:
            entry["battleStats"] = stats
        lineup_pets.append(entry)

    state_stale = bool(freshness.get("stale"))
    blockers = []
    if state_stale:
        blockers.append("stale-state")
    if panel.get("status") in ("missing", "stale"):
        blockers.append("panel-" + str(panel["status"]))

    bottlenecks: list[dict] = []
    recommended_actions: list[dict] = []
    analyzed_records: dict[int, dict] = {}
    pet_rank: dict[int, int] = {}
    if not state_stale:
        catalog = state.get("stargodCatalog")
        balances = state.get("balances")
        for pid, pet in mapped_by_id.items():
            record = pareto_mod.analyze_pet(pet, catalog=catalog, balances=balances)
            pareto_mod.validate_record(record)
            analyzed_records[pid] = record
            stats = battle_units.get(str(pet.get("name") or ""))
            flags = _battle_flags(stats)
            objectives = record.get("objectives") or {}
            power_gap = _int(objectives.get("power_gap"))
            subsystem_gap = float(objectives.get("subsystem_gap") or 0.0)
            has_gap = power_gap > 0 or subsystem_gap > 0
            battle_issue = bool(flags.get("diedEarly") or flags.get("zeroDamage") or flags.get("died"))
            if flags.get("diedEarly"):
                severity = 0
            elif flags.get("zeroDamage"):
                severity = 1
            elif flags.get("died"):
                severity = 2
            elif has_gap:
                severity = 3
            else:
                severity = 4
            pet_rank[pid] = severity
            if not has_gap and not battle_issue:
                continue
            reasons = []
            if power_gap > 0:
                reasons.append(f"战力缺口 {power_gap}")
            if subsystem_gap > 0:
                reasons.append(f"子系统缺口 {subsystem_gap:g}")
            if stats:
                reasons.extend(_battle_reasons(stats, flags))
            acts = []
            for act in record.get("priorityActions") or record.get("nextActions") or []:
                if act.get("feasible") is False:
                    continue
                if len(acts) >= 3:
                    break
                pareto_mod.validate_action(act)
                acts.append({
                    "op": act.get("op"), "command": act.get("command"),
                    "reason": act.get("reason"), "priorityScore": act.get("priorityScore"),
                    "resourceWeight": act.get("resourceWeight"),
                    "expectedPowerGain": act.get("expectedPowerGain"),
                    "estimatedCost": act.get("estimatedCost"), "costUnit": act.get("costUnit"),
                })
            entry = {
                "petId": pid,
                "raceId": _int(pet.get("raceId")),
                "sid": str(pet.get("sid") or pet.get("modelSid") or ""),
                "name": str(pet.get("name") or ""),
                "currentPower": _int(objectives.get("current_power")),
                "powerGap": power_gap,
                "subsystemGap": subsystem_gap,
                "severity": severity,
                "reasons": reasons,
                "battleStats": stats,
                "battleFlags": flags,
                "topActions": acts,
                "actionableCount": len(acts),
            }
            bottlenecks.append(entry)
        bottlenecks = pareto_mod.sort_bottlenecks(bottlenecks)
        for pid, record in analyzed_records.items():
            pet = mapped_by_id[pid]
            severity = pet_rank.get(pid, 4)
            relevance = "lineup_bottleneck" if any(b["petId"] == pid for b in bottlenecks) else "lineup"
            actions = record.get("priorityActions") or record.get("nextActions") or []
            for act in actions:
                if act.get("feasible") is False:
                    continue
                pareto_mod.validate_action(act)
                recommended_actions.append(_action_public(act, pet, severity, relevance))
        recommended_actions.sort(key=lambda a: (
            _int(a.get("targetPetPriority"), 4),
            0 if a.get("feasible") else 1,
            -float(a.get("priorityScore") or 0.0),
            _int(a.get("petId")), str(a.get("op") or ""),
        ))
        seen = set()
        deduped = []
        for act in recommended_actions:
            key = (act.get("petId"), act.get("op"), tuple(act.get("args") or []))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(act)
        recommended_actions = deduped[:max(0, int(max_actions or 0))]

    target = {
        "stageId": stage_id,
        "stageTitle": (stage or {}).get("title") if isinstance(stage, dict) else None,
        "targetName": (((stage or {}).get("target_name") if isinstance(stage, dict) else None)
                       or (candidate or {}).get("name") or (candidate or {}).get("coreName")),
        "targetSids": list((stage or {}).get("target_sids") or []) if isinstance(stage, dict) else [],
        "targetRaceIds": list((stage or {}).get("target_race_ids") or []) if isinstance(stage, dict) else [],
        "raceId": race_id,
        "candidateName": (candidate or {}).get("name"),
        "candidateModelSid": (candidate or {}).get("modelSid"),
        "acquisitionType": (candidate or {}).get("acquisitionType"),
        "acquisitionLabel": (candidate or {}).get("acquisitionLabel"),
        "stages": list((candidate or {}).get("stages") or ([stage_id] if stage_id else [])),
        "prereqKnown": (candidate or {}).get("prereqKnown"),
        "prereqMet": (candidate or {}).get("prereqMet"),
        "firstMissing": (candidate or {}).get("firstMissing"),
        "candidateNextAction": (candidate or {}).get("nextAction"),
    }

    solve_cmd = _solve_command(stage_id, stage_path, pool_file, panel_file, profile_args)
    confirm_cmd = _confirm_command(stage_id, stage_path, pool_file, panel_file, raw_lineup, profile_args)
    next_command: dict[str, Any] = {"type": "none", "command": None, "hint": ""}
    if state_stale:
        next_command = {
            "type": "refresh_state",
            "command": "python3 scripts/aoqi-cultivation-scan.py",
            "hint": f"培养状态已过期或不完整（{freshness.get('reason') or '缺少 collectedAt'}），先重新扫描拥有/培养状态",
        }
    elif panel.get("status") in ("missing", "stale"):
        next_command = {
            "type": "refresh_panel",
            "command": "python3 scripts/aoqi-refresh.py --need panels",
            "hint": f"面板画像不可用（{panel.get('reason') or panel.get('status')}），先刷新实际面板",
        }
    elif confirm_status == "needs_solve":
        next_command = {
            "type": "run_solve",
            "command": solve_cmd,
            "hint": "尚无本地求解结果；先运行只读求解并多 seed 确认，再回到桥接评估",
        }
    elif confirm_status == "needs_confirm":
        next_command = {
            "type": "run_confirm",
            "command": confirm_cmd or solve_cmd,
            "hint": "已有求解候选但未完成多 seed 确认；先补本地确认，不能直接开战",
        }
    elif confirm_status == "confirmed":
        next_command = {
            "type": "challenge",
            "command": None,
            "hint": "本地确认已通过；仍需用户明确授权后从指定入口进入挑战",
        }
    elif confirm_status == "unmodeled_rule":
        next_command = {
            "type": "fix_model",
            "command": None,
            "hint": "关卡规则模型不完整；先补齐官方规则建模，再做求解确认",
        }
    elif recommended_actions:
        top = recommended_actions[0]
        next_command = {
            "type": "cultivate",
            "command": top.get("command"),
            "hint": f"优先处理 {top.get('name')}（实例 {top.get('petId')}）的 {top.get('op')}；"
                    "培养写操作需用户单独明确授权，完成后重跑本地求解/确认",
        }
    elif stage_id and not solve_doc:
        next_command = {
            "type": "run_solve",
            "command": solve_cmd,
            "hint": "尚无本地求解结果；先运行只读求解并多 seed 确认",
        }
    elif confirm_status in ("no_solution_found", "failed", "provisional"):
        next_command = {
            "type": "solve_confirm",
            "command": confirm_cmd or solve_cmd,
            "hint": "当前状态未找到可确认阵容；刷新状态/面板或调整候选池后重新求解确认",
        }

    refresh_commands = []
    if state_stale:
        refresh_commands.append({"type": "refresh_state", "command": "python3 scripts/aoqi-cultivation-scan.py"})
    if panel.get("status") in ("missing", "stale"):
        refresh_commands.append({"type": "refresh_panel", "command": "python3 scripts/aoqi-refresh.py --need panels"})

    return {
        "schema": SCHEMA,
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "readOnly": True,
        "trigger": source_reason,
        "inputs": {
            "state": os.path.abspath(state_path) if state_path else None,
            "stagePath": os.path.abspath(stage_path) if stage_path else None,
            "panelFile": panel.get("path"),
            "poolFile": os.path.abspath(pool_file) if pool_file else None,
            "lineupSids": raw_lineup,
            "solveCandidateIndex": candidate_index,
        },
        "target": target,
        "stageId": stage_id,
        "confirmStatus": confirm_status,
        "solveVerdict": solve_verdict,
        "verdictNote": verdict_note,
        "stateFreshness": freshness,
        "stateStale": state_stale,
        "panelFreshness": panel,
        "sidIndexStatus": sid_index_status,
        "blockers": blockers,
        "lineupPets": lineup_pets,
        "unresolvedSids": unresolved_sids,
        "battleReportApplied": bool(battle_units),
        "bottlenecks": bottlenecks,
        "recommendedActions": recommended_actions,
        "recommendedActionCount": len(recommended_actions),
        "nextCommand": next_command,
        "refreshCommands": refresh_commands,
        "notes": [
            "只读计划，不发送账号写请求；recommendedActions 中的命令均不带 --apply。",
            "confirmStatus=confirmed 仅表示本地多 seed 确认通过，不代表可跳过用户授权或指定入口。",
            "no_solution_found 是启发式未找到，不是证明无解；provisional/failed 不应冒充可通过。",
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="挑战 → 培养只读桥接计划")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"账号培养状态 JSON（默认 {DEFAULT_STATE}）")
    ap.add_argument("--stage", help="关卡 id（sim/stages/<stage>.json）")
    ap.add_argument("--stage-file", help="仓库外关卡 JSON（优先于 --stage）")
    ap.add_argument("--solve-file", help="sim/solve.py 输出 JSON（只读）")
    ap.add_argument("--confirm-file", help="sim/confirm.py 输出 JSON（只读）")
    ap.add_argument("--battle-report", help="aoqi-battle-report/1 JSON 或含 battleLogReport 的 JSON")
    ap.add_argument("--candidate-file", help="aoqi-challenge-candidates.py 输出 JSON")
    ap.add_argument("--race-id", type=int, default=None, help="候选目标 raceId")
    ap.add_argument("--candidate-name", help="候选目标名称")
    ap.add_argument("--goal-pet-ids", default="", help="额外目标精灵实例 id，逗号分隔")
    ap.add_argument("--pool-file", default=DEFAULT_POOL, help="候选池 JSON（用于生成下一步命令）")
    ap.add_argument("--panel-file", default=DEFAULT_PANEL, help="实际面板 JSON（检查存在性与新鲜度）")
    ap.add_argument("--spirits-index", default=DEFAULT_INDEX, help="官方精灵索引 JSON（sid→名称映射）")
    ap.add_argument("--max-state-age-minutes", type=float, default=30,
                    help="培养状态/面板有效期（分钟，默认 30）")
    ap.add_argument("--max-actions", type=int, default=8, help="最多输出培养动作数（默认 8）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON（仓库外，默认 {DEFAULT_OUT}）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = assert_outside_repo(args.out)
        state = load_state(args.state)
        candidate_doc = load_candidate_doc(args.candidate_file)
        candidate = select_candidate(candidate_doc, race_id=args.race_id, name=args.candidate_name)
        if candidate_doc is not None and candidate is None and (args.race_id or args.candidate_name):
            raise ValueError("候选文件中未找到匹配 raceId/名称的候选")
        stage = None
        stage_path = None
        stage_id = str(args.stage).strip() if args.stage else None
        if stage_id is None and candidate and "stages" in candidate:
            stages = candidate.get("stages")
            if not isinstance(stages, list):
                raise ValueError("候选文件 stages 必须是列表")
            for index, item in enumerate(stages):
                if isinstance(item, bool) or not isinstance(item, (str, int)) or not str(item).strip():
                    raise ValueError(f"候选文件 stages 第 {index} 项非法：{item!r}")
            if stages:
                stage_id = str(stages[0]).strip()
        stage, stage_path = load_stage_meta(stage_id=stage_id, stage_file=args.stage_file)
        if not any([stage_id, stage, candidate, args.race_id, args.goal_pet_ids]):
            raise ValueError("至少提供一个目标来源：--stage / --stage-file / --candidate-file / --race-id / --goal-pet-ids")
        def load_optional(path: str | None, label: str) -> Any:
            if not path:
                return None
            try:
                return read_json(path)
            except (OSError, ValueError) as exc:
                raise ValueError(f"{label}读取失败：{path}：{exc}") from exc

        solve_doc = load_optional(args.solve_file, "求解结果")
        confirm_doc = load_optional(args.confirm_file, "确认结果")
        battle_report = load_optional(args.battle_report, "战斗日志")
        plan = build_plan(
            state=state, stage=stage, stage_id=stage_id, stage_path=stage_path,
            solve_doc=solve_doc, confirm_doc=confirm_doc, battle_report=battle_report,
            candidate=candidate, race_id=args.race_id, sid_index_path=args.spirits_index,
            state_path=args.state, panel_file=args.panel_file, pool_file=args.pool_file,
            goal_pet_ids=args.goal_pet_ids, max_actions=args.max_actions,
            max_state_age_minutes=args.max_state_age_minutes,
        )
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        WRITE_UTILS.atomic_write_json(out_path, plan, indent=2)
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    status = plan.get("confirmStatus")
    nxt = plan.get("nextCommand") or {}
    print(f"目标：{plan['target'].get('targetName') or plan['target'].get('candidateName') or plan.get('stageId')}；"
          f"确认状态：{status}；阵容精灵：{len(plan.get('lineupPets') or [])}；"
          f"瓶颈：{len(plan.get('bottlenecks') or [])}；培养动作：{plan.get('recommendedActionCount', 0)}")
    print(f"下一步：{nxt.get('hint') or '无'}（type={nxt.get('type')}）")
    print(f"结果：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())