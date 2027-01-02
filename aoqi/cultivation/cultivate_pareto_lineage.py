"""培养帕累托进化谱系分析辅助（从 cultivate_pareto.py 拆出）。"""
from __future__ import annotations

import json
import os

from aoqi.cultivation import cultivation_policy as POLICY

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
objective_sort_key = POLICY.objective_sort_key
ERA_ORDER = ("灵初", "神运", "星迹", "炫彩", "历代")
ERA_RANK = {era: len(ERA_ORDER) - idx for idx, era in enumerate(ERA_ORDER)}


def sort_records(records: list[dict]) -> list[dict]:
    return sorted(records, key=objective_sort_key)

DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")


DEFAULT_H5_SPIRITS = os.path.join(REPO, "docs", "data", "spirits-h5.json")


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def load_evolution_graph(evo_config_path: str = DEFAULT_EVO_CONFIG,
                         h5_path: str = DEFAULT_H5_SPIRITS) -> dict:
    """从官方进化配置与 H5 进化路径构建精灵进化图（parent -> child 的前置关系）。

    返回 {"parents": {raceId: set(predecessorRaceIds)}, "nodes": set(raceId),
          "names": {raceId: name}, "sources": [...], "errors": [...]}。
    文件缺失或条目异常不抛错，保留 errors，调用方会把未知关系精灵标 lineageUnknown 并保留。
    """
    parents: dict[int, set[int]] = {}
    nodes: set[int] = set()
    names: dict[int, str] = {}
    sources: list[str] = []
    errors: list[str] = []

    def add_edge(pre: int, child: int):
        if pre <= 0 or child <= 0 or pre == child:
            return
        nodes.add(pre)
        nodes.add(child)
        parents.setdefault(int(child), set()).add(int(pre))

    try:
        with open(os.path.abspath(evo_config_path), encoding="utf-8") as fh:
            data = json.load(fh)
        entries = data.get("entries") or {}
        iterable = entries.values() if isinstance(entries, dict) else entries
        for raw in iterable:
            if not isinstance(raw, dict):
                continue
            rid = _int(raw.get("raceId"))
            if rid <= 0:
                continue
            nodes.add(rid)
            name = str(raw.get("name") or "").strip()
            if name:
                names[rid] = name
            for pred in raw.get("requiredRaces") or []:
                pid = _int(pred)
                if pid > 0:
                    add_edge(pid, rid)
        sources.append(os.path.basename(evo_config_path))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"读取进化配置失败：{exc}")

    # 用 H5 的 evoPath 名称序列补边；仅使用配置中能唯一映射到 raceId 的名称。
    name_races: dict[str, set[int]] = {}
    for rid, name in names.items():
        name_races.setdefault(name, set()).add(rid)
    name_to_race = {n: next(iter(ids)) for n, ids in name_races.items() if len(ids) == 1}
    try:
        with open(os.path.abspath(h5_path), encoding="utf-8") as fh:
            h5 = json.load(fh)
        items = h5.get("items") or {}
        iterable = items.values() if isinstance(items, dict) else items
        for raw in iterable:
            if not isinstance(raw, dict):
                continue
            path = [str(x).strip() for x in (raw.get("evoPath") or []) if str(x).strip()]
            for a, b in zip(path, path[1:]):
                ra, rb = name_to_race.get(a), name_to_race.get(b)
                if ra and rb:
                    add_edge(ra, rb)
        sources.append(os.path.basename(h5_path))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"读取 H5 进化路径失败：{exc}")

    return {"parents": parents, "nodes": nodes, "names": names,
            "sources": sources, "errors": errors}


def _ancestry_resolver(graph: dict):
    parents = graph.get("parents") or {}
    cache: dict[int, set[int]] = {}

    def ancestors(rid: int) -> set[int]:
        rid = int(rid)
        if rid in cache:
            return cache[rid]
        seen: set[int] = set()
        stack = [int(p) for p in (parents.get(rid) or ())]
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            stack.extend(int(x) for x in (parents.get(p) or ()))
        seen.discard(rid)
        cache[rid] = seen
        return seen

    return ancestors


def _lineage_components(graph: dict) -> dict[int, str]:
    parents = graph.get("parents") or {}
    nodes = {int(x) for x in (graph.get("nodes") or set())}
    nodes.update(int(x) for x in parents)
    for preds in parents.values():
        nodes.update(int(x) for x in preds)
    undirected: dict[int, set[int]] = {n: set() for n in nodes}
    for child, preds in parents.items():
        for pre in preds:
            undirected.setdefault(int(child), set()).add(int(pre))
            undirected.setdefault(int(pre), set()).add(int(child))
    components: dict[int, str] = {}
    for start in sorted(undirected):
        if start in components:
            continue
        stack = [start]
        seen = set()
        members = []
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            members.append(cur)
            stack.extend(undirected.get(cur) or ())
        if not members:
            continue
        lineage_id = f"lineage:{min(members)}"
        for n in members:
            components[n] = lineage_id
    return components


def annotate_lineage(records: list[dict], graph: dict, era_priority: str = "latest",
                     instance_policy: str = "best") -> tuple[list[dict], dict]:
    """按官方进化链标注并过滤：只保留每条链上的已拥有最终形态。

    - 若账号已拥有某个精灵的进化后代（沿 requiredRaces / evoPath 可达），该精灵视为
      evolutionPredecessor 排除；
    - 不同并行进化链的同年代表终态形都保留，不按本体名合并；
    - 同一 raceId 的重复实例在 latest 模式默认只留养成度最高的一只；
    - 缺少官方进化关系的精灵标 lineageUnknown 并保留，不静默丢弃。
    """
    parents = graph.get("parents") or {}
    nodes = {int(x) for x in (graph.get("nodes") or set())}
    nodes.update(int(x) for x in parents)
    for preds in parents.values():
        nodes.update(int(x) for x in preds)
    components = _lineage_components(graph)
    ancestors = _ancestry_resolver(graph)
    names = {int(k): str(v) for k, v in (graph.get("names") or {}).items()}

    for rec in records:
        rid = _int(rec.get("raceId"))
        known = rid in nodes
        rec["lineageId"] = components.get(rid) if known else None
        rec["lineageSource"] = "official" if known else "unknown"
        rec["lineageUnknown"] = not known
        rec["eligible"] = True
        rec["status"] = "eligible"
        rec["statusReason"] = ""
        rec["onFrontier"] = False

    if era_priority != "latest":
        return records, {
            "lineageUnknownCount": sum(1 for r in records if r.get("lineageUnknown")),
            "excludedByReason": {},
        }

    # 找出每条 owned raceId 是哪些 owned raceId 的祖先（进化前置）。
    descendants: dict[int, set[int]] = {}
    owned_races = {_int(r.get("raceId")) for r in records if _int(r.get("raceId")) > 0}
    for orid in sorted(owned_races):
        if orid not in nodes:
            continue
        for anc in ancestors(orid):
            if anc in owned_races and anc != orid:
                descendants.setdefault(anc, set()).add(orid)

    excluded_reasons: dict[str, int] = {}
    # 1) 进化前位淘汰
    for rec in records:
        rid = _int(rec.get("raceId"))
        if rec.get("lineageUnknown"):
            continue
        if rid in descendants:
            rec["eligible"] = False
            rec["status"] = "evolutionPredecessor"
            desc_names = [names.get(x) or f"raceId={x}" for x in sorted(descendants[rid])]
            rec["statusReason"] = "账号已拥有进化后代：" + "、".join(desc_names)
            excluded_reasons["evolutionPredecessor"] = excluded_reasons.get("evolutionPredecessor", 0) + 1

    # 2) 同 raceId 重复实例默认只保留养成度最高的一只（按等级高、战力高、缺口小、petId小）
    if instance_policy == "best":
        groups: dict[int, list[dict]] = {}
        for rec in records:
            if not rec.get("eligible"):
                continue
            groups.setdefault(_int(rec.get("raceId")), []).append(rec)
        for rid, items in groups.items():
            if len(items) <= 1:
                continue
            ranked = sorted(items, key=lambda r: (-_int(r.get("level")),) + objective_sort_key(r))
            best = ranked[0]
            for other in ranked[1:]:
                other["eligible"] = False
                other["status"] = "duplicateInstance"
                other["statusReason"] = f"同 raceId={rid} 重复实例，保留 petId={best.get('petId')}"
                excluded_reasons["duplicateInstance"] = excluded_reasons.get("duplicateInstance", 0) + 1

    info = {
        "lineageUnknownCount": sum(1 for r in records if r.get("lineageUnknown")),
        "excludedByReason": excluded_reasons,
        "lineageWarnings": [
            f"raceId={r.get('raceId')} {r.get('name')} 缺少官方进化关系，按 lineageUnknown 保留"
            for r in records if r.get("lineageUnknown")
        ],
    }
    return records, info


def build_lineages(records: list[dict], graph: dict) -> list[dict]:
    """按进化链汇总账号拥有的形态与保留/排除状态。"""
    groups: dict[str, list[dict]] = {}
    for rec in records:
        lineage_id = rec.get("lineageId")
        key = lineage_id or f"unknown:{_int(rec.get('raceId'))}"
        groups.setdefault(key, []).append(rec)
    out = []
    for key, items in groups.items():
        ranked = sort_records(items)
        eligible = [r for r in ranked if r.get("eligible")]
        frontier_ids = {r["petId"] for r in eligible if r.get("onFrontier")}
        lineage_id = items[0].get("lineageId")
        name = (eligible[0]["name"] if eligible else ranked[0]["name"])
        out.append({
            "lineageId": lineage_id,
            "lineageKey": key,
            "lineageName": name,
            "lineageSource": "official" if lineage_id else "unknown",
            "lineageWarning": "" if lineage_id else "缺少官方进化关系，保留为候选",
            "memberCount": len(items),
            "eligibleCount": len(eligible),
            "frontierCount": len(frontier_ids),
            "keptPetIds": [r["petId"] for r in eligible],
            "frontierPetIds": sorted(frontier_ids),
            "parallelLatestForms": len({r.get("raceId") for r in eligible if r.get("raceId")}),
            "maxPower": max((r["objectives"]["current_power"] for r in items), default=0),
            "members": [{
                "petId": r["petId"], "raceId": r["raceId"], "name": r["name"],
                "era": r["era"], "level": r["level"],
                "power": r["objectives"]["current_power"],
                "eligible": bool(r.get("eligible")),
                "onFrontier": bool(r.get("onFrontier")),
                "status": r.get("status"),
                "statusReason": r.get("statusReason") or "",
                "lineageSource": r.get("lineageSource"),
            } for r in ranked],
        })
    out.sort(key=lambda x: (-x["maxPower"], x["lineageKey"]))
    return out


def build_era_summary(records: list[dict], frontier: list[dict], latest_era: str | None) -> list[dict]:
    frontier_ids = {r["petId"] for r in frontier}
    by_era: dict[str, list[dict]] = {}
    for rec in records:
        by_era.setdefault(rec["era"], []).append(rec)
    summary = []
    for era, items in by_era.items():
        ranked = sort_records(items)
        best = ranked[0]
        frontier_items = [r for r in ranked if r["petId"] in frontier_ids]
        eligible = [r for r in ranked if r.get("eligible")]
        excluded = [r for r in ranked if not r.get("eligible")]
        excluded_by_reason: dict[str, int] = {}
        for r in excluded:
            reason = str(r.get("status") or "excluded")
            excluded_by_reason[reason] = excluded_by_reason.get(reason, 0) + 1
        summary.append({
            "era": era,
            "eraRank": ERA_RANK.get(era, 0),
            "obsolete": bool(latest_era and era != latest_era and not eligible),
            "count": len(items),
            "eligibleCount": len(eligible),
            "excludedCount": len(excluded),
            "excludedByReason": excluded_by_reason,
            "maxPower": max(r["objectives"]["current_power"] for r in items),
            "averagePower": round(sum(r["objectives"]["current_power"] for r in items) / len(items), 1),
            "bestPetId": best["petId"],
            "bestPetName": best["name"],
            "frontierCount": len(frontier_items),
            "topFrontierPetId": frontier_items[0]["petId"] if frontier_items else None,
        })
    summary.sort(key=lambda e: (-e["eraRank"], -e["maxPower"], e["era"]))
    return summary


def cross_era_same_base(records: list[dict], latest_era: str | None) -> list[dict]:
    """同名本体跨时代都有版本时，有最新时代版本就只推荐最新时代版本。"""
    groups: dict[str, list[dict]] = {}
    for rec in records:
        groups.setdefault(rec["baseName"], []).append(rec)
    out = []
    for base, items in groups.items():
        eras = {r["era"] for r in items}
        if len(eras) <= 1:
            continue
        ranked = sorted(items, key=lambda r: (
            -(1 if latest_era and r["era"] == latest_era else 0),
            -r["eraRank"],
        ) + objective_sort_key(r))
        chosen = ranked[0]
        out.append({
            "baseName": base,
            "chosenPetId": chosen["petId"],
            "chosenEra": chosen["era"],
            "chosenPower": chosen["objectives"]["current_power"],
            "candidates": [{
                "petId": r["petId"], "era": r["era"], "name": r["name"],
                "obsolete": bool(latest_era and r["era"] != latest_era),
                "power": r["objectives"]["current_power"],
                "powerGap": r["objectives"]["power_gap"],
                "subsystemGap": r["objectives"]["subsystem_gap"],
            } for r in ranked],
        })
    out.sort(key=lambda g: (-g["chosenPower"], g["baseName"]))
    return out
