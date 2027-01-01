#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""外部攻略精灵名单只读核对与目标进化前置隔离。

输入外部攻略/视频得到的中文精灵名单（完整官方名、简称或 raceId），按本地官方图鉴索引、
官方 `pet-evo-config.json` 与账号拥有快照逐只核对，输出：

- 名称解析结果：`exact` / `base_name` / `alias` / `partial_unique` / `race_id_resolved` /
  `race_id_only` / `ambiguous` / `unresolved` / `race_id_conflict`；
- 拥有状态统一口径：`pack_ready`（背包可用）/ `warehouse_needs_retrieve`
  （仓库已拥有，取回背包即可上阵，不是不能用）/ `not_owned_exact`（快照未找到该官方形态）
  / `ambiguous_name` / `unverified`；
- 目标精灵进化前置：只读取官方 `pet-evo-config.json` 的 `requiredRaces` 并单独列出拥有情况，
  绝不把攻略阵容中的精灵合并为目标前置。

本脚本只读离线数据，不连接游戏、不发送任何写请求；结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import spirits_index as SPIRITS_INDEX  # noqa: E402

DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-lineup-audit.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_SPIRITS_INDEX = os.path.join(REPO, "docs", "data", "spirits-index.json")


def _load_module(filename: str, module_name: str) -> Any:
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402

PET_STATUS = _load_module("aoqi-pet-status-utils.py", "aoqi_pet_status_utils_for_lineup_audit")


def normalize_name(text: Any) -> str:
    return SPIRITS_INDEX.normalize_name(text)


def base_name(name: str) -> str:
    return re.sub(r"^\[[^\]]+\]\s*", "", normalize_name(name)).strip()


def _load_evo_entries(path: str) -> dict[str, dict[str, Any]]:
    data = WRITE_UTILS.load_json_object(path, label="官方精灵进化配置")
    raw = data.get("entries")
    if not isinstance(raw, dict):
        raise ValueError(f"官方精灵进化配置缺少 entries 对象：{path}")
    out: dict[str, dict[str, Any]] = {}
    for key, row in raw.items():
        if not isinstance(row, dict):
            raise ValueError(f"官方精灵进化配置 entries[{key!r}] 必须是对象：{path}")
        race_id = WRITE_UTILS.parse_strict_int(
            row.get("raceId", key), label=f"entries[{key!r}].raceId", source=path, positive=True)
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"官方精灵进化配置 entries[{key!r}].name 必须是非空字符串：{path}")
        req_races = WRITE_UTILS.parse_int_list(
            row.get("requiredRaces") or [], label=f"entries[{key!r}].requiredRaces", source=path, positive=True)
        req_names_raw = row.get("requiredNames") or []
        if not isinstance(req_names_raw, list) or any(not isinstance(x, str) for x in req_names_raw):
            raise ValueError(f"官方精灵进化配置 entries[{key!r}].requiredNames 必须是字符串列表：{path}")
        out[str(race_id)] = {
            "raceId": race_id,
            "name": normalize_name(name),
            "evoType": row.get("evoType"),
            "evoTypeLabel": row.get("evoTypeLabel"),
            "requiredRaces": req_races,
            "requiredNames": [normalize_name(x) for x in req_names_raw if normalize_name(x)],
            "cmdEvoId": row.get("cmdEvoId"),
        }
    return out


def _load_spirits_index(path: str) -> list[dict[str, Any]]:
    data = WRITE_UTILS.load_json_object(path, label="官方图鉴索引")
    rows = data.get("rows")
    if not isinstance(rows, list):
        raise ValueError(f"官方图鉴索引缺少 rows 列表：{path}")
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, list) or len(row) < 2:
            raise ValueError(f"官方图鉴索引 rows[{idx}] 必须是至少含 id/name 的数组：{path}")
        sid = WRITE_UTILS.parse_strict_int(row[0], label=f"rows[{idx}][0] sid", source=path, positive=True)
        name = row[1]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"官方图鉴索引 rows[{idx}][1] name 必须是非空字符串：{path}")
        aliases: list[str] = []
        if len(row) > 8 and row[8] not in (None, ""):
            raw_alias = row[8]
            if isinstance(raw_alias, list):
                if any(not isinstance(x, str) for x in raw_alias):
                    raise ValueError(f"官方图鉴索引 rows[{idx}][8] aliases 必须是字符串列表或字符串：{path}")
                aliases = [normalize_name(x) for x in raw_alias if normalize_name(x)]
            elif isinstance(raw_alias, str):
                aliases = [normalize_name(x) for x in re.split(r"[|,，/、]", raw_alias) if normalize_name(x)]
            else:
                raise ValueError(f"官方图鉴索引 rows[{idx}][8] aliases 类型非法：{path}")
        out.append({"sid": sid, "name": normalize_name(name), "aliases": aliases})
    return out


def _load_owned_snapshot(path: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = WRITE_UTILS.load_json_file(path, label="拥有精灵快照")
    if isinstance(data, dict):
        raw_pets = data.get("pets")
        meta = data
    elif isinstance(data, list):
        raw_pets = data
        meta = {}
    else:
        raise ValueError(f"拥有精灵快照必须是含 pets 列表的对象：{path}")
    pets = WRITE_UTILS.require_pet_records(raw_pets, label="拥有精灵 pets", source=path)
    out: list[dict[str, Any]] = []
    for idx, pet in enumerate(pets):
        race_id = WRITE_UTILS.parse_strict_int(
            pet.get("raceId"), label=f"pets[{idx}].raceId", source=path, positive=True)
        name = pet.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"拥有精灵 pets[{idx}].name 必须是非空字符串：{path}")
        bag = pet.get("bag")
        if bag is not None and not isinstance(bag, str):
            raise ValueError(f"拥有精灵 pets[{idx}].bag 必须是字符串：{path}")
        row = dict(pet)
        row["raceId"] = race_id
        row["name"] = normalize_name(name)
        row["bag"] = str(bag or "pack")
        out.append(row)
    return out, meta


def build_catalog(index_rows: list[dict[str, Any]], evo_entries: dict[str, dict[str, Any]],
                  owned_pets: list[dict[str, Any]]) -> dict[str, Any]:
    """构建官方名称/简称/别名目录，并记录 raceId 来源供输出核对口径。"""
    by_name: dict[str, dict[str, Any]] = {}

    def add(name: str, *, source: str, race_id: int | None = None, sid: int | None = None,
            aliases: list[str] | None = None) -> None:
        norm = normalize_name(name)
        if not norm:
            return
        entry = by_name.setdefault(norm, {
            "officialName": norm, "raceIds": set(), "raceSources": {}, "sids": set(), "aliases": set(),
        })
        if race_id is not None:
            entry["raceIds"].add(int(race_id))
            entry["raceSources"].setdefault(int(race_id), set()).add(source)
        if sid is not None:
            entry["sids"].add(int(sid))
        for alias in aliases or []:
            if alias and alias != norm:
                entry["aliases"].add(alias)

    for row in index_rows:
        add(row["name"], source="spirits-index", sid=row["sid"], aliases=row.get("aliases") or [])
    for entry in evo_entries.values():
        add(entry["name"], source="pet-evo-config", race_id=entry["raceId"])
    for pet in owned_pets:
        add(pet["name"], source="owned_snapshot", race_id=pet["raceId"])

    by_base: dict[str, set[str]] = {}
    by_alias: dict[str, set[str]] = {}
    for name, entry in by_name.items():
        base = base_name(name)
        if base:
            by_base.setdefault(base, set()).add(name)
        for alias in entry["aliases"]:
            by_alias.setdefault(alias, set()).add(name)
    return {"by_name": by_name, "by_base": by_base, "by_alias": by_alias}


def _catalog_view(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "officialName": entry.get("officialName"),
        "raceIds": sorted(entry.get("raceIds") or []),
        "sids": sorted(entry.get("sids") or []),
    }


def _catalog_ambiguous(entry: dict[str, Any]) -> bool:
    race_ids = entry.get("raceIds") or set()
    sids = entry.get("sids") or set()
    return len(race_ids) > 1 or (len(sids) > 1 and not race_ids)


def match_catalog_name(catalog: dict[str, Any], raw_name: str) -> tuple[list[str], str]:
    text = normalize_name(raw_name)
    if not text:
        return [], "unresolved"
    if text in catalog["by_name"]:
        return [text], "exact"
    for key, resolution in (("by_base", "base_name"), ("by_alias", "alias")):
        names = sorted(catalog[key].get(text) or [])
        if names:
            return names, resolution
    if len(text) >= 2:
        partial = sorted(name for name in catalog["by_name"] if base_name(name).endswith(text))
        if len(partial) == 1:
            return partial, "partial_unique"
        if len(partial) > 1:
            return partial, "ambiguous"
    return [], "unresolved"


def _lookup_name_by_race(race_id: int, evo_by_race: dict[int, dict[str, Any]],
                         owned_pets: list[dict[str, Any]],
                         catalog: dict[str, Any]) -> str | None:
    for entry in catalog["by_name"].values():
        if race_id in (entry.get("raceIds") or set()):
            return entry.get("officialName")
    evo = evo_by_race.get(race_id)
    if evo:
        return evo["name"]
    for pet in owned_pets:
        if pet.get("raceId") == race_id:
            return pet.get("name")
    return None


def _resolve_item(item: dict[str, Any], *, owned_pets: list[dict[str, Any]], catalog: dict[str, Any],
                  evo_by_race: dict[int, dict[str, Any]], owned_by_race: dict[int, str],
                  index: int) -> dict[str, Any]:
    raw_name = item.get("name")
    input_race = item.get("raceId")
    slot = item.get("slot", index + 1)
    row: dict[str, Any] = {
        "slot": slot,
        "inputName": raw_name,
        "inputRaceId": input_race,
    }
    name_matches: list[str] = []
    name_resolution = "none"
    if raw_name:
        name_matches, name_resolution = match_catalog_name(catalog, raw_name)

    def finish(status_row: dict[str, Any], **extra: Any) -> dict[str, Any]:
        row.update(status_row)
        row.update(extra)
        return row

    def no_conclusion(status: str, resolution: str, *, candidates: list[str] | None = None,
                      extra: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {
            "resolution": resolution,
            "officialName": None,
            "raceId": input_race,
            "raceIdSource": "input" if input_race is not None else "none",
            "sids": [],
            "nameMatches": candidates or [],
            "matchedCandidates": [_catalog_view(catalog["by_name"][n]) for n in (candidates or [])],
        }
        payload.update(extra or {})
        return finish(PET_STATUS.status_result(status), **payload)

    # 1) 明确冲突：名称唯一匹配到已有官方 raceId，但输入 raceId 不同
    if len(name_matches) == 1 and input_race is not None:
        entry = catalog["by_name"][name_matches[0]]
        race_ids = entry.get("raceIds") or set()
        if race_ids and input_race not in race_ids:
            row.update(PET_STATUS.status_result(PET_STATUS.UNVERIFIED))
            row.update({
                "resolution": "race_id_conflict",
                "officialName": entry["officialName"],
                "raceId": input_race,
                "raceIdSource": "input",
                "sids": sorted(entry.get("sids") or []),
                "nameMatches": name_matches,
                "matchedCandidates": [_catalog_view(entry)],
                "conflict": {"inputRaceId": input_race, "catalogRaceIds": sorted(race_ids)},
            })
            return row

    candidate_entry: dict[str, Any] | None = None
    resolution = name_resolution
    synthetic_race_only = False
    if len(name_matches) == 1 and not _catalog_ambiguous(catalog["by_name"][name_matches[0]]):
        candidate_entry = catalog["by_name"][name_matches[0]]
    elif len(name_matches) > 1 or (len(name_matches) == 1 and _catalog_ambiguous(catalog["by_name"][name_matches[0]])):
        if input_race is None:
            status = PET_STATUS.AMBIGUOUS_NAME if len(name_matches) > 1 else PET_STATUS.AMBIGUOUS_NAME
            return no_conclusion(status, "ambiguous", candidates=name_matches)
    elif name_resolution == "unresolved" and input_race is None:
        return no_conclusion(PET_STATUS.UNVERIFIED, "unresolved")

    # 2) 名称未唯一（或缺失）但提供 raceId：按输入 raceId 回查官方名；仍查不到则按 raceId 核对拥有状态
    if candidate_entry is None and input_race is not None:
        resolved_name = _lookup_name_by_race(input_race, evo_by_race, owned_pets, catalog)
        if resolved_name and resolved_name in catalog["by_name"]:
            candidate_entry = catalog["by_name"][resolved_name]
        else:
            for entry in catalog["by_name"].values():
                if input_race in (entry.get("raceIds") or set()):
                    candidate_entry = entry
                    break
        if candidate_entry is None:
            synthetic_race_only = True
            resolution = "race_id_only"
        else:
            resolution = "race_id_resolved"

    if candidate_entry is None and not synthetic_race_only:
        return no_conclusion(PET_STATUS.UNVERIFIED, "unresolved")

    if synthetic_race_only:
        official_name = None
        race_id = input_race
        sids: list[int] = []
        race_sources = ["input"]
        matched_candidates: list[dict[str, Any]] = []
        basis = "raceId"
        extra_note = "输入 raceId 未在本地官方索引/进化配置匹配到名称；按 raceId 核对拥有状态，名称待核对"
    else:
        assert candidate_entry is not None
        official_name = candidate_entry.get("officialName")
        race_ids = sorted(candidate_entry.get("raceIds") or [])
        if len(race_ids) > 1 and input_race not in race_ids:
            return no_conclusion(PET_STATUS.AMBIGUOUS_NAME, "ambiguous",
                                 candidates=[official_name] if official_name else [])
        if input_race is not None:
            race_id = input_race
        elif len(race_ids) == 1:
            race_id = race_ids[0]
        else:
            race_id = None
        sids = sorted(candidate_entry.get("sids") or [])
        sources = sorted({src for srcs in (candidate_entry.get("raceSources") or {}).values() for src in srcs})
        if input_race is not None and not race_ids:
            race_sources = ["input"]
        elif race_id is not None:
            race_sources = sorted((candidate_entry.get("raceSources") or {}).get(race_id, set())) or ["catalog"]
        else:
            race_sources = []
        matched_candidates = [_catalog_view(candidate_entry)]
        basis = "raceId" if race_id is not None else "officialName"
        extra_note = None
        if input_race is not None and race_id is not None and "pet-evo-config" in sources:
            basis = "raceId"
        if name_resolution == "partial_unique":
            extra_note = "简称唯一匹配到该官方名，需再核对完整官方名"
        elif name_resolution in ("ambiguous", "unresolved") and input_race is not None:
            extra_note = "输入名称未唯一匹配，采用输入 raceId 回查到的官方形态"

    instances = PET_STATUS.find_owned_instances(
        owned_pets, race_id=race_id, official_name=official_name,
        sid=sids[0] if len(sids) == 1 else None,
    )
    status_row = PET_STATUS.classify_instances(instances)
    if basis == "officialName" and official_name:
        # 名称精确且官方图鉴存在但本地未映射 raceId：拥有状态按完整官方名核对，不声称已核对 raceId
        if status_row["availability"] == PET_STATUS.PACK_READY:
            status_row["availabilityMessage"] = "按完整官方名核对：已拥有且在背包，可直接上阵"
        elif status_row["availability"] == PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE:
            status_row["availabilityMessage"] = "按完整官方名核对：已拥有但在仓库，取回背包后即可上阵，不是不能用"
        elif status_row["availability"] == PET_STATUS.NOT_OWNED_EXACT:
            status_row["availabilityMessage"] = "按完整官方名核对：当前拥有快照未找到该形态；需核对获取方式或前置，不能据此断言形态不对"

    row.update(status_row)
    row.update({
        "resolution": resolution,
        "officialName": official_name,
        "raceId": race_id,
        "raceIdSource": "+".join(race_sources) if race_sources else "none",
        "sids": sids,
        "nameMatches": name_matches,
        "matchedCandidates": matched_candidates,
        "matchBasis": basis,
    })
    if extra_note:
        row["availabilityMessage"] = f"{row['availabilityMessage']}；{extra_note}"
    return row


def _audit_target(target_race: int, *, owned_pets: list[dict[str, Any]],
                  evo_by_race: dict[int, dict[str, Any]]) -> dict[str, Any]:
    entry = evo_by_race.get(target_race)
    owned_by_race = {p["raceId"]: p["name"] for p in owned_pets}
    target_instances = PET_STATUS.find_owned_instances(owned_pets, race_id=target_race)
    target_owned = PET_STATUS.classify_instances(target_instances)
    base: dict[str, Any] = {
        "raceId": target_race,
        "configured": bool(entry),
        "officialName": entry["name"] if entry else owned_by_race.get(target_race),
        "targetOwned": target_owned,
        "source": "docs/data/pet-evo-config.json",
        "requiredRaces": [],
        "requiredNames": [],
        "allRequiredOwned": None,
        "allRequiredInPack": None,
        "missingRequiredRaces": [],
        "warehouseRequiredRaces": [],
        "requiredPets": [],
        "note": "目标进化前置只读取官方 pet-evo-config.json 的 requiredRaces，与攻略阵容精灵分开，不合并。",
    }
    if not entry:
        base["note"] = (
            "目标 raceId 不在官方 pet-evo-config.json 中，未推断进化前置；"
            "不得用攻略阵容精灵代替目标前置，需先核对官方进入方式。"
        )
        return base
    req_races = list(entry.get("requiredRaces") or [])
    req_names = list(entry.get("requiredNames") or [])
    req_rows: list[dict[str, Any]] = []
    for idx, rid in enumerate(req_races):
        req_evo = evo_by_race.get(rid) or {}
        req_name = req_evo.get("name") or (req_names[idx] if idx < len(req_names) else None) or owned_by_race.get(rid)
        instances = PET_STATUS.find_owned_instances(owned_pets, race_id=rid)
        status_row = PET_STATUS.classify_instances(instances)
        req_row = {
            "raceId": rid,
            "officialName": req_name,
            "nameSource": "pet-evo-config" if req_evo.get("name") else ("requiredNames" if idx < len(req_names) else "raceId"),
        }
        req_row.update(status_row)
        req_rows.append(req_row)
    missing = [r["raceId"] for r in req_rows if r.get("ownedExact") is not True]
    warehouse = [r["raceId"] for r in req_rows if r.get("availability") == PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE]
    base.update({
        "evoType": entry.get("evoType"),
        "evoTypeLabel": entry.get("evoTypeLabel"),
        "cmdEvoId": entry.get("cmdEvoId"),
        "requiredRaces": req_races,
        "requiredNames": req_names,
        "requiredPets": req_rows,
        "allRequiredOwned": not missing,
        "allRequiredInPack": all(r.get("availability") == PET_STATUS.PACK_READY for r in req_rows),
        "missingRequiredRaces": missing,
        "warehouseRequiredRaces": warehouse,
    })
    return base


def build_audit(*, owned_pets: list[dict[str, Any]], evo_entries: dict[str, dict[str, Any]],
                index_rows: list[dict[str, Any]], lineup_items: list[dict[str, Any]],
                target_race: int | None = None, owned_meta: dict[str, Any] | None = None,
                sources: dict[str, Any] | None = None) -> dict[str, Any]:
    """纯数据审计入口，供 CLI 与离线测试共用。"""
    catalog = build_catalog(index_rows, evo_entries, owned_pets)
    evo_by_race = {row["raceId"]: row for row in evo_entries.values()}
    owned_by_race = {p["raceId"]: p["name"] for p in owned_pets}
    rows = [
        _resolve_item(item, owned_pets=owned_pets, catalog=catalog, evo_by_race=evo_by_race,
                      owned_by_race=owned_by_race, index=idx)
        for idx, item in enumerate(lineup_items)
    ]
    target = _audit_target(target_race, owned_pets=owned_pets, evo_by_race=evo_by_race) if target_race else None
    counts = {
        PET_STATUS.PACK_READY: 0,
        PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE: 0,
        PET_STATUS.OWNED_NOT_DEPLOYABLE: 0,
        PET_STATUS.OWNED_RELATIVE_ONLY: 0,
        PET_STATUS.NOT_OWNED_EXACT: 0,
        PET_STATUS.AMBIGUOUS_NAME: 0,
        PET_STATUS.UNVERIFIED: 0,
    }
    resolution_counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("availability") or PET_STATUS.UNVERIFIED)
        counts[status] = counts.get(status, 0) + 1
        res = str(row.get("resolution") or "unknown")
        resolution_counts[res] = resolution_counts.get(res, 0) + 1
    summary = {
        "totalLineupEntries": len(rows),
        "resolvedCount": sum(1 for r in rows if r.get("ownedExact") is not None),
        "packReadyCount": counts.get(PET_STATUS.PACK_READY, 0),
        "warehouseNeedsRetrieveCount": counts.get(PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE, 0),
        "ownedNotDeployableCount": counts.get(PET_STATUS.OWNED_NOT_DEPLOYABLE, 0),
        "notOwnedExactCount": counts.get(PET_STATUS.NOT_OWNED_EXACT, 0),
        "ambiguousCount": counts.get(PET_STATUS.AMBIGUOUS_NAME, 0),
        "unverifiedCount": counts.get(PET_STATUS.UNVERIFIED, 0),
        "availabilityCounts": counts,
        "resolutionCounts": resolution_counts,
    }
    if target:
        summary.update({
            "targetConfigured": bool(target.get("configured")),
            "targetRequiredCount": len(target.get("requiredRaces") or []),
            "targetRequiredOwnedCount": sum(1 for r in target.get("requiredPets") or [] if r.get("ownedExact") is True),
            "targetAllRequiredOwned": target.get("allRequiredOwned"),
            "targetAllRequiredInPack": target.get("allRequiredInPack"),
            "targetWarehouseRequiredCount": len(target.get("warehouseRequiredRaces") or []),
        })
    else:
        summary.update({
            "targetConfigured": None,
            "targetRequiredCount": None,
            "targetRequiredOwnedCount": None,
            "targetAllRequiredOwned": None,
            "targetAllRequiredInPack": None,
            "targetWarehouseRequiredCount": None,
        })
    return {
        "schema": "aoqi-lineup-audit/1",
        "generatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "readOnly": True,
        "applied": False,
        "sources": {
            **(sources or {}),
            "ownedAt": (owned_meta or {}).get("at"),
        },
        "target": target,
        "lineup": rows,
        "summary": summary,
        "notes": [
            "拥有状态以 aoqi-owned.json 快照为准；歧义或未匹配项只标待核对，不下“形态不对/缺失/不能用”的结论。",
            "仓库精灵（bag=vip）已拥有：先在游戏内取回背包即可上阵，不是未拥有或不能用。",
            "目标进化前置只取官方 pet-evo-config.json 的 requiredRaces；攻略阵容精灵不参与目标前置判定。",
        ],
    }


def parse_lineup_items(path: str | None, names_text: str | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if path:
        raw = WRITE_UTILS.load_json_file(path, label="攻略精灵名单")
        if isinstance(raw, dict):
            if "lineup" in raw:
                raw = raw["lineup"]
            elif "pets" in raw:
                raw = raw["pets"]
            else:
                raise ValueError(f"攻略精灵名单对象缺少 lineup/pets 列表：{path}")
        if not isinstance(raw, list):
            raise ValueError(f"攻略精灵名单必须是数组或含 lineup/pets 的对象：{path}")
        for idx, entry in enumerate(raw):
            if isinstance(entry, str):
                name = normalize_name(entry)
                if not name:
                    raise ValueError(f"攻略精灵名单第 {idx} 项名称为空：{path}")
                items.append({"slot": idx + 1, "name": name, "raceId": None})
            elif isinstance(entry, dict):
                name_raw = entry.get("name")
                if name_raw is not None and not isinstance(name_raw, str):
                    raise ValueError(f"攻略精灵名单第 {idx} 项 name 必须是字符串：{path}")
                name = normalize_name(name_raw or "") or None
                race_raw = entry.get("raceId")
                race_id = WRITE_UTILS.parse_strict_int(
                    race_raw, label=f"lineup[{idx}].raceId", source=path, positive=True, allow_none=True) \
                    if race_raw is not None else None
                if name is None and race_id is None:
                    raise ValueError(f"攻略精灵名单第 {idx} 项至少需要 name 或 raceId：{path}")
                slot = entry.get("slot")
                if slot is None:
                    slot = idx + 1
                elif isinstance(slot, bool) or not isinstance(slot, (int, str)):
                    raise ValueError(f"攻略精灵名单第 {idx} 项 slot 非法：{slot!r}：{path}")
                items.append({"slot": slot, "name": name, "raceId": race_id})
            else:
                raise ValueError(f"攻略精灵名单第 {idx} 项必须是名称字符串或对象：{path}")
    if names_text:
        extra = [normalize_name(x) for x in re.split(r"[,，;；\n]+", names_text) if normalize_name(x)]
        for name in extra:
            items.append({"slot": len(items) + 1, "name": name, "raceId": None})
    return items


def print_summary(doc: dict[str, Any], out_path: str) -> None:
    summary = doc.get("summary") or {}
    target = doc.get("target")
    target_out = None
    if isinstance(target, dict):
        target_out = {
            "raceId": target.get("raceId"),
            "configured": target.get("configured"),
            "officialName": target.get("officialName"),
            "allRequiredOwned": target.get("allRequiredOwned"),
            "allRequiredInPack": target.get("allRequiredInPack"),
            "requiredPets": [
                {
                    "raceId": r.get("raceId"),
                    "officialName": r.get("officialName"),
                    "availability": r.get("availability"),
                    "ownedExact": r.get("ownedExact"),
                }
                for r in (target.get("requiredPets") or [])
            ],
        }
    out = {
        "ok": True,
        "readOnly": True,
        "applied": False,
        "target": target_out,
        "summary": summary,
        "lineup": [
            {
                "slot": r.get("slot"),
                "inputName": r.get("inputName"),
                "officialName": r.get("officialName"),
                "raceId": r.get("raceId"),
                "resolution": r.get("resolution"),
                "availability": r.get("availability"),
            }
            for r in (doc.get("lineup") or [])
        ],
        "out": out_path,
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))


def _assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="--out", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出必须位于仓库外，避免提交账号数据：{path}") from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="外部攻略精灵名单只读核对与目标进化前置隔离")
    ap.add_argument("--lineup-file", help="攻略精灵名单 JSON：字符串数组或 {name,raceId,slot} 对象数组/含 lineup(pets) 的对象")
    ap.add_argument("--names", help="逗号/分号/换行分隔的精灵名称（与 --lineup-file 可同时使用）")
    ap.add_argument("--target-race", type=int, help="目标精灵 raceId；只按官方 pet-evo-config.json 核对 requiredRaces")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help=f"拥有精灵快照（默认 {DEFAULT_OWNED}）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--spirits-index", default=DEFAULT_SPIRITS_INDEX, help="官方图鉴索引 spirits-index.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须位于仓库外）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if not args.lineup_file and not args.names and args.target_race is None:
            raise ValueError("至少提供 --lineup-file、--names 或 --target-race 之一")
        if args.target_race is not None and args.target_race <= 0:
            raise ValueError(f"--target-race 必须为正整数：{args.target_race}")
        out_path = _assert_outside_repo(args.out)
        evo_entries = _load_evo_entries(args.evo_config)
        index_rows = _load_spirits_index(args.spirits_index)
        owned_pets, owned_meta = _load_owned_snapshot(args.owned)
        lineup_items = parse_lineup_items(args.lineup_file, args.names)
        doc = build_audit(
            owned_pets=owned_pets,
            evo_entries=evo_entries,
            index_rows=index_rows,
            lineup_items=lineup_items,
            target_race=args.target_race,
            owned_meta=owned_meta,
            sources={
                "owned": os.path.abspath(args.owned),
                "evoConfig": os.path.abspath(args.evo_config),
                "spiritsIndex": os.path.abspath(args.spirits_index),
                "lineupFile": os.path.abspath(args.lineup_file) if args.lineup_file else None,
            },
        )
        WRITE_UTILS.atomic_write_json(out_path, doc, indent=2)
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    print_summary(doc, out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
