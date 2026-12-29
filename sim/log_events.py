"""服务端战斗日志的首条主行动前动作解析（``orrt=2`` / ``si=None``）。

首条主行动之前服务端会先下发若干进场前动作：例如变身（``tn.rl`` 中 ``o=1,t=1`` 且
带 ``cf``/``cr`` race 字段）、初始加成或场地效果。``orrt=2`` 在战斗中也会继续出现
（通灵、连携、额外行动等），因此只扫描首条主行动之前的动作，不能把中段 ``orrt=2``
误当成开场动作。本模块只做结构化提取与模型缺口标注，不猜测未建模效果。
"""
from __future__ import annotations

import json
import os
from typing import Any


def _team_maps(br: dict) -> tuple[dict[int, str], dict[int, str]]:
    teams = ((br.get("or") or {}).get("team") or [])
    maps: list[dict[int, str]] = [{}, {}]
    for ti in (0, 1):
        if not isinstance(teams, list) or len(teams) <= ti:
            continue
        team = teams[ti] if isinstance(teams[ti], dict) else {}
        for player in team.get("players") or []:
            if not isinstance(player, dict):
                continue
            for c in player.get("cts") or []:
                if not isinstance(c, dict):
                    continue
                try:
                    cid = int(c.get("id"))
                except (TypeError, ValueError):
                    continue
                maps[ti][cid] = "A" if ti == 0 else "B"
    return maps[0], maps[1]


def _team_races(br: dict) -> dict[int, int]:
    """实例 id → raceId。"""
    out: dict[int, int] = {}
    teams = ((br.get("or") or {}).get("team") or [])
    for ti in (0, 1):
        if not isinstance(teams, list) or len(teams) <= ti:
            continue
        team = teams[ti] if isinstance(teams[ti], dict) else {}
        for player in team.get("players") or []:
            if not isinstance(player, dict):
                continue
            for c in player.get("cts") or []:
                if not isinstance(c, dict):
                    continue
                try:
                    cid = int(c.get("id"))
                except (TypeError, ValueError):
                    continue
                if c.get("raceId") is not None:
                    try:
                        out[cid] = int(c.get("raceId"))
                    except (TypeError, ValueError):
                        pass
    return out


def _model_path_for_race(race: Any, models_dir: str) -> str | None:
    """把 raceId 映射到模型文件路径（文件名/raceId 精确匹配优先，否则按官方名称匹配同名模型）。"""
    if race is None or not models_dir or not os.path.isdir(models_dir):
        return None
    direct = os.path.join(models_dir, f"{race}.json")
    if os.path.exists(direct):
        return direct
    target_name = None
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(models_dir)), "docs", "data", "pet-evo-config.json")
    try:
        with open(cfg_path, encoding="utf-8") as f:
            entries = (json.load(f) or {}).get("entries") or {}
        entry = entries.get(str(race))
        if isinstance(entry, dict):
            target_name = entry.get("name")
    except Exception:
        pass
    for fn in os.listdir(models_dir):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(models_dir, fn)
        try:
            with open(path, encoding="utf-8") as f:
                md = json.load(f)
        except Exception:
            continue
        if not isinstance(md, dict):
            continue
        if md.get("raceId") is not None and str(md.get("raceId")) == str(race):
            return path
        if target_name and md.get("name") == target_name:
            return path
    return None


def _has_transform_trigger(path: str | None) -> bool:
    if not path:
        return False
    try:
        with open(path, encoding="utf-8") as f:
            md = json.load(f)
    except Exception:
        return False
    for tr in (md.get("triggers") or []) if isinstance(md, dict) else []:
        if not isinstance(tr, dict):
            continue
        for op in tr.get("do") or []:
            if isinstance(op, dict) and op.get("op") == "transform":
                return True
    return False


def _transform_target_modeled(to_race: Any, models_dir: str) -> bool:
    """是否有模型用 transform 触发指向该 race 对应的模型 sid。"""
    path = _model_path_for_race(to_race, models_dir)
    if not path:
        return False
    try:
        with open(path, encoding="utf-8") as f:
            target = json.load(f)
    except Exception:
        return False
    target_sid = str(target.get("sid") or os.path.basename(path)[:-5])
    if not os.path.isdir(models_dir):
        return False
    for fn in os.listdir(models_dir):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(models_dir, fn), encoding="utf-8") as f:
                md = json.load(f)
        except Exception:
            continue
        for tr in (md.get("triggers") or []) if isinstance(md, dict) else []:
            if not isinstance(tr, dict):
                continue
            for op in tr.get("do") or []:
                if (isinstance(op, dict) and op.get("op") == "transform"
                        and str(op.get("sid") or op.get("to_sid") or "") == target_sid):
                    return True
    return False


def _model_races(models_dir: str) -> set[str]:
    """返回有模型可用的 raceId 集合：模型文件名/sid/raceId 及官方图鉴 raceId→同名模型。"""
    races: set[str] = set()
    if not models_dir or not os.path.isdir(models_dir):
        return races
    names: dict[str, list[str]] = {}
    for fn in os.listdir(models_dir):
        if not fn.endswith(".json"):
            continue
        races.add(fn[:-5])
        try:
            with open(os.path.join(models_dir, fn), encoding="utf-8") as f:
                md = json.load(f)
        except Exception:
            continue
        if not isinstance(md, dict):
            continue
        if md.get("raceId") is not None:
            races.add(str(md["raceId"]))
        if md.get("sid") is not None:
            races.add(str(md["sid"]))
        if md.get("name"):
            names.setdefault(str(md["name"]), []).append(fn[:-5])
    # 模型 sid 是图鉴 sid，与战斗 raceId 不同；用官方进化配置的 raceId→名称映射到同名模型。
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(models_dir)), "docs", "data", "pet-evo-config.json")
    try:
        with open(cfg_path, encoding="utf-8") as f:
            entries = (json.load(f) or {}).get("entries") or {}
        for race, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            if entry.get("name") in names:
                races.add(str(race))
    except Exception:
        pass
    return races


def extract_opening_actions(br: dict) -> dict[str, Any]:
    """提取首条主行动之前的动作及其目标事件（变身/未知效果）。"""
    own_ids, enemy_ids = _team_maps(br)
    races = _team_races(br)
    actions: list[dict[str, Any]] = []
    stopped = False
    for seg in br.get("fr") or []:
        if stopped or not isinstance(seg, dict):
            continue
        for idx, a in enumerate(seg.get("rl") or []):
            if not isinstance(a, dict):
                continue
            is_opening = a.get("orrt") == 2 or a.get("si") is None
            if not is_opening:
                # 首条主行动（orrt=1 且带 si）开始后，后续 orrt=2 是战斗内通灵/连携等额外行动。
                stopped = True
                break
            targets: list[dict[str, Any]] = []
            for tr in a.get("trl") or []:
                if not isinstance(tr, dict):
                    continue
                try:
                    tid = int(tr.get("tci"))
                except (TypeError, ValueError):
                    tid = None
                side = own_ids.get(tid) or enemy_ids.get(tid) or ""
                tn = tr.get("tn") if isinstance(tr.get("tn"), dict) else {}
                events: list[dict[str, Any]] = []
                for ev in tn.get("rl") or []:
                    if not isinstance(ev, dict):
                        continue
                    to_race = ev.get("cr") if ev.get("cr") is not None else ev.get("cf")
                    from_race = ev.get("or") if ev.get("or") is not None else ev.get("cf")
                    e: dict[str, Any] = {
                        "op": ev.get("o"), "type": ev.get("t"),
                        "fromRace": from_race,
                        "toRace": to_race,
                    }
                    if (to_race is not None and from_race is not None
                            and str(from_race) != str(to_race)
                            and (str(ev.get("o")) == "1" or str(ev.get("t")) == "1")):
                        e["kind"] = "transform"
                    else:
                        e["kind"] = "unknown"
                        e["rawKeys"] = sorted(str(k) for k in ev.keys())
                    events.append(e)
                targets.append({
                    "targetId": tid, "side": side, "name": tr.get("tpn") or tr.get("name") or "",
                    "cell": tr.get("tci"), "hpAfter": tn.get("ahp"),
                    "events": events,
                })
            actor_id = a.get("cci")
            actor_side = own_ids.get(actor_id) or enemy_ids.get(actor_id) or ""
            actions.append({
                "index": idx, "orrt": a.get("orrt"), "epbi": a.get("epbi"),
                "hasPrl": bool(a.get("prl")), "targets": targets,
                "actorId": actor_id, "actorSide": actor_side,
                "actorRace": races.get(actor_id) if isinstance(actor_id, int) else None,
            })
    transforms: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    for act in actions:
        for t in act["targets"]:
            for ev in t["events"]:
                if ev["kind"] == "transform":
                    transforms.append({
                        "actionIndex": act["index"], "targetId": t["targetId"],
                        "side": t["side"], "name": t["name"],
                        "fromRace": ev["fromRace"], "toRace": ev["toRace"],
                        "actorId": act.get("actorId"), "actorSide": act.get("actorSide"),
                        "actorRace": act.get("actorRace"),
                    })
                else:
                    unknown.append({
                        "kind": "opening_event_unmodeled", "actionIndex": act["index"],
                        "targetId": t["targetId"], "name": t["name"],
                        "op": ev.get("op"), "type": ev.get("type"),
                        "rawKeys": ev.get("rawKeys"),
                    })
    return {
        "available": bool(actions),
        "actionCount": len(actions),
        "actions": actions,
        "transforms": transforms,
        "unknown": unknown,
    }


def opening_model_gaps(opening: dict[str, Any], models_dir: str) -> list[dict[str, Any]]:
    """把进场前动作转换为未建模缺口（变身 target 或未知事件）。"""
    races = _model_races(models_dir)
    actor_models: dict[str, bool] = {}
    gaps: list[dict[str, Any]] = []
    for tr in opening.get("transforms") or []:
        actor_race = tr.get("actorRace")
        actor_key = str(actor_race) if actor_race is not None else ""
        if actor_key and actor_key not in actor_models:
            actor_models[actor_key] = _has_transform_trigger(
                _model_path_for_race(actor_race, models_dir))
        to_race = str(tr.get("toRace"))
        # 来源模型已声明 transform 触发且目标模板存在 → 由引擎复现，不再记为缺口。
        if actor_key and actor_models.get(actor_key) and to_race in races:
            continue
        if to_race in races and _transform_target_modeled(to_race, models_dir):
            continue
        if to_race not in races:
            gaps.append({
                "kind": "opening_transform_model_missing",
                "targetId": tr.get("targetId"), "side": tr.get("side"),
                "name": tr.get("name"), "fromRace": tr.get("fromRace"),
                "toRace": tr.get("toRace"),
                "detail": "进场前变身目标 race 无模型，模拟按变身前的形态行动",
            })
        else:
            gaps.append({
                "kind": "opening_transform_unmodeled",
                "targetId": tr.get("targetId"), "side": tr.get("side"),
                "name": tr.get("name"), "fromRace": tr.get("fromRace"),
                "toRace": tr.get("toRace"),
                "detail": "服务端在首条主行动前执行了变身，模拟引擎不会自动复现该进场动作",
            })
    return gaps
