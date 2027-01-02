# -*- coding: utf-8 -*-
"""可获取精灵收益/前置评分的纯计算核心。

从 challenge_candidates.py 拆出；主模块继续导出这里的函数名以保持调用兼容。
"""
from __future__ import annotations

import glob
import os
import re
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.cultivation import cultivation_policy as POLICY
from aoqi.lineup import spirits_index as SPIRITS_INDEX

from .challenge_catalog import (
    ERA_SCORE,
    MAX_CHAIN_DEPTH,
    chain_node_status,
    classify_obtain,
    parse_era,
)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def read_json(path: str, *, label: str = "JSON 文件") -> Any:
    return WRITE_UTILS.load_json_file(path, label=label)


def load_state_pets(path: str) -> list[dict[str, Any]]:
    data = read_json(path, label="账号状态文件")
    if isinstance(data, dict):
        pets = data.get("pets")
    elif isinstance(data, list):
        pets = data
    else:
        pets = None
    if not isinstance(pets, list):
        raise ValueError(f"账号状态文件缺少 pets 列表：{path}")
    return WRITE_UTILS.require_object_list(pets, label="账号状态文件 pets", source=path)


def load_dictionary(path: str) -> list[dict[str, Any]]:
    data = read_json(path, label="图鉴字典")
    if isinstance(data, dict):
        for key in ("items", "data", "pets"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError(f"图鉴字典应为数组或含 items 的 JSON：{path}")
    return WRITE_UTILS.require_object_list(data, label="图鉴字典", source=path)


def load_docs_details(docs_dir: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(glob.glob(os.path.join(docs_dir, "*.json"))):
        data = read_json(path, label="图鉴归档")
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError(f"图鉴归档必须为数组或含 items 列表的 JSON：{path}")
        WRITE_UTILS.require_object_list(items, label="图鉴归档条目", source=path)
        for item in items:
            name = str(item.get("name") or "").strip()
            if name and name not in out:
                out[name] = item
    return out


def load_modeled_ids(path: str) -> set[str]:
    if not os.path.exists(path):
        return set()
    data = read_json(path, label="已建模清单")
    ids = data.get("ids") if isinstance(data, dict) else data
    if not isinstance(ids, list):
        raise ValueError(f"已建模清单必须为数组或含 ids 列表的 JSON：{path}")
    out: set[str] = set()
    for index, item in enumerate(ids):
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            raise ValueError(f"已建模清单存在非字符串/整数条目（第 {index} 项）：{path}")
        text = str(item).strip()
        if text:
            out.add(text)
    return out


def load_stage_targets(stages_dir: str) -> dict[str, dict[str, list[str]]]:
    """扫描关卡元数据的 target_name(s) / target_sids / target_race_ids。

    若关卡声明了 target_sids 或 target_race_ids，则只按精确 sid/raceId 匹配，
    不再按同名核心名泛匹配（避免把同名不同代/不同形态的精灵误判为已建模关卡）。
    """
    out: dict[str, dict[str, list[str]]] = {"names": {}, "sids": {}, "raceIds": {}}
    for path in sorted(glob.glob(os.path.join(stages_dir, "*.json"))):
        data = read_json(path, label="关卡文件")
        if not isinstance(data, dict):
            raise ValueError(f"关卡文件根节点必须是对象：{path}")
        stage_id = str(data.get("id") or os.path.splitext(os.path.basename(path))[0])

        def _target_list(field: str) -> list[str]:
            raw = data.get(field)
            if raw is None:
                return []
            if not isinstance(raw, list):
                raise ValueError(f"关卡文件 {field} 必须是列表：{path}")
            values = []
            for index, item in enumerate(raw):
                if isinstance(item, bool) or not isinstance(item, (str, int)):
                    raise ValueError(f"关卡文件 {field} 存在非法条目（第 {index} 项）：{path}")
                text = str(item).strip()
                if text:
                    values.append(text)
            return values

        sids = _target_list("target_sids")
        race_ids = _target_list("target_race_ids")
        for sid in dict.fromkeys(sids):
            out["sids"].setdefault(sid, []).append(stage_id)
        for rid in dict.fromkeys(race_ids):
            out["raceIds"].setdefault(rid, []).append(stage_id)
        if sids or race_ids:
            continue
        names: list[str] = []
        single = data.get("target_name")
        if single is not None and not isinstance(single, str):
            raise ValueError(f"关卡文件 target_name 必须是字符串：{path}")
        if isinstance(single, str) and single.strip():
            names.append(single.strip())
        names.extend(_target_list("target_names"))
        for name in dict.fromkeys(names):
            out["names"].setdefault(name, []).append(stage_id)
    for bucket in out.values():
        for ids in bucket.values():
            ids.sort()
    return out


def norm_match_name(name: str) -> str:
    """与网页 buildIndex/matchPets 一致的名字规范化（公共图鉴模块）。"""
    return SPIRITS_INDEX.normalize_name(name)


def strip_era_prefix(name: str) -> str:
    return re.sub(r"^\[[^\]]*\]", "", str(name or ""))


def levenshtein(a: str, b: str) -> int:
    m, n = len(a), len(b)
    if not m:
        return n
    if not n:
        return m
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        cur = [i] + [0] * n
        for j in range(1, n + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[n]


def load_spirits_index(path: str) -> list[dict[str, Any]] | None:
    """读取公开图鉴索引（与网页 matchPets 使用同一份数据）；不存在时返回 None，损坏报错。"""
    if not path or not os.path.exists(path):
        return None
    data = read_json(path, label="公开图鉴索引")
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise ValueError(f"公开图鉴索引必须是含 rows 列表的对象：{path}")
    out: list[dict[str, Any]] = []
    for index, r in enumerate(data["rows"]):
        if not isinstance(r, list) or len(r) < 7:
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项格式非法：{path}")
        if isinstance(r[0], bool) or not isinstance(r[0], (str, int)) or not str(r[0]).strip():
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项 id 非法：{path}")
        if r[1] is not None and not isinstance(r[1], str):
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项 name 非法：{path}")
        try:
            power = float(r[6] or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项 power 非法：{path}") from exc
        aliases_raw = r[8] if len(r) > 8 and r[8] is not None else ""
        out.append({
            "id": str(r[0]),
            "name": str(r[1] or ""),
            "era": str(r[2] or ""),
            "attr": str(r[3] or ""),
            "role": str(r[5] or ""),
            "power": power,
            "aliases": [x.strip() for x in str(aliases_raw).split("|") if x.strip()],
        })
    return out


def docs_as_index_rows(docs: dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    """无公开索引时用图鉴目录合成同结构行，保持同一匹配与统计口径。"""
    out: list[dict[str, Any]] = []
    for doc_name, item in (docs or {}).items():
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or doc_name or "").strip()
        if not name:
            continue
        out.append({
            "id": str(item.get("id") or name),
            "name": name,
            "era": str(item.get("era") or "").strip() or parse_era(name, item),
            "attr": str(item.get("attr") or "未知").strip() or "未知",
            "role": str(item.get("role") or "未知").strip() or "未知",
            "power": float(item.get("power") or 0),
            "aliases": [],
        })
    return out


def match_owned_to_catalog(pets: list[dict[str, Any]], index_rows: list[dict[str, Any]] | None,
                           docs: dict[str, dict[str, Any]] | None) -> tuple[dict[str, dict[str, Any]], int]:
    """按网页 matchPets 的规则把账号精灵匹配到公开图鉴行，返回（去重匹配行, 未匹配记录数）。"""
    rows = index_rows if index_rows is not None else docs_as_index_rows(docs)
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, list[str]] = {}
    by_alias: dict[str, list[str]] = {}
    by_suffix_base: dict[str, list[str]] = {}
    by_era: dict[str, list[dict[str, str]]] = {}

    def add_unique(mapping: dict[str, list[str]], key: str, rid: str) -> None:
        if not key:
            return
        bucket = mapping.setdefault(key, [])
        if rid not in bucket:
            bucket.append(rid)

    for row in rows:
        rid = str(row.get("id") or "")
        if not rid:
            continue
        by_id[rid] = row
        key = norm_match_name(row.get("name") or "")
        add_unique(by_name, key, rid)
        match_names = [key]
        for alias in row.get("aliases") or []:
            ak = norm_match_name(alias)
            if ak:
                add_unique(by_alias, ak, rid)
                match_names.append(ak)
        for nk in match_names:
            base = re.sub(r"\([^()]*\)$", "", nk)
            if base and base != nk:
                add_unique(by_suffix_base, base, rid)
        by_era.setdefault(str(row.get("era") or ""), []).append(
            {"id": rid, "base": strip_era_prefix(key)}
        )

    def exact(key: str) -> list[str] | None:
        if key in by_name:
            return list(by_name[key])
        if key in by_alias:
            return list(by_alias[key])
        return None

    def lookup(name: str) -> list[str] | None:
        key = norm_match_name(name)
        ids = exact(key)
        stripped = re.sub(r"\(旧\)$", "", key)
        if ids is None and stripped != key:
            ids = exact(stripped)
        if ids is None and stripped in by_suffix_base:
            ids = list(by_suffix_base[stripped])
        if ids is None:
            era_match = re.match(r"^\[([^\]]+)\]", stripped)
            era = era_match.group(1) if era_match else "历代"
            base = strip_era_prefix(stripped)
            cands = [c for c in by_era.get(era, []) if levenshtein(base, c["base"]) <= 1]
            if len(cands) == 1:
                ids = [cands[0]["id"]]
        return ids

    matched: dict[str, dict[str, Any]] = {}
    unmatched_count = 0
    for pet in pets:
        name = str(pet.get("name") or "")
        ids = lookup(name)
        if not ids:
            unmatched_count += 1
            continue
        pet_power = float(pet.get("power") or 0)
        for sid in ids:
            row = by_id.get(sid)
            if not row:
                continue
            prev = matched.get(sid)
            if prev is None:
                matched[sid] = {
                    "id": sid,
                    "name": str(row.get("name") or ""),
                    "era": str(row.get("era") or "").strip(),
                    "role": str(row.get("role") or "未知").strip() or "未知",
                    "attr": str(row.get("attr") or "未知").strip() or "未知",
                    "power": pet_power if pet_power > 0 else float(row.get("power") or 0),
                }
            elif pet_power > prev["power"]:
                prev["power"] = pet_power
    return matched, unmatched_count


def build_docs_lookup(docs: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """建立公开图鉴名称索引，供 CLI 把字典候选解析为规范图鉴形态。"""
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, list[str]] = {}
    by_suffix_base: dict[str, list[str]] = {}
    by_era: dict[str, list[dict[str, str]]] = {}

    def add_unique(mapping: dict[str, list[str]], key: str, rid: str) -> None:
        if not key:
            return
        bucket = mapping.setdefault(key, [])
        if rid not in bucket:
            bucket.append(rid)

    for doc_name, item in (docs or {}).items():
        if not isinstance(item, dict):
            continue
        rid = str(item.get("id") or "").strip()
        name = str(item.get("name") or doc_name or "").strip()
        if not rid or not name:
            continue
        key = norm_match_name(name)
        if not key:
            continue
        era = str(item.get("era") or "").strip() or parse_era(name, item)
        by_id[rid] = {"id": rid, "name": name, "era": era, "doc": item}
        add_unique(by_name, key, rid)
        base = re.sub(r"\([^()]*\)$", "", key)
        if base and base != key:
            add_unique(by_suffix_base, base, rid)
        by_era.setdefault(era, []).append({"id": rid, "base": strip_era_prefix(key)})
    return {"by_id": by_id, "by_name": by_name, "by_suffix_base": by_suffix_base, "by_era": by_era}


def resolve_docs_forms(name: str, lookup: dict[str, Any] | None) -> list[dict[str, Any]]:
    """把字典名解析为一个或多个公开图鉴形态：精确名、去（旧）后缀、去形态括号、同时代错字唯一匹配。"""
    if not lookup:
        return []
    by_id = lookup.get("by_id") or {}
    by_name = lookup.get("by_name") or {}
    by_suffix_base = lookup.get("by_suffix_base") or {}
    by_era = lookup.get("by_era") or {}
    key = norm_match_name(name)
    stripped = re.sub(r"\(旧\)$", "", key)
    ids: list[str] | None = None
    if key in by_name:
        ids = list(by_name[key])
    elif stripped != key and stripped in by_name:
        ids = list(by_name[stripped])
    if ids is None and stripped in by_suffix_base:
        ids = list(by_suffix_base[stripped])
    if ids is None:
        era_match = re.match(r"^\[([^\]]+)\]", stripped)
        era = era_match.group(1) if era_match else "历代"
        base = strip_era_prefix(stripped)
        cands = [c for c in by_era.get(era, []) if levenshtein(base, c["base"]) <= 1]
        if len(cands) == 1:
            ids = [cands[0]["id"]]
    return [by_id[rid] for rid in (ids or []) if rid in by_id]


def docs_form_available(row: dict[str, Any]) -> bool:
    """公开图鉴条目必须有可归类的公开获取方式，才与公开候选池实体一致。"""
    item = row.get("doc") or {}
    raw = item.get("obtain")
    if isinstance(raw, str):
        obtains = [raw]
    elif isinstance(raw, list):
        obtains = [str(x).strip() for x in raw if str(x).strip()]
    else:
        obtains = []
    if not obtains:
        return False
    acquisition_type, _ = classify_obtain(obtains)
    return bool(acquisition_type)


def normalize_name(name: str) -> str:
    """去掉末尾形态括号（如「(神平衡)」）后再匹配官方进化配置（公共图鉴模块）。"""
    return SPIRITS_INDEX.strip_attr_suffix(name)


def load_evo_config(path: str) -> dict[str, dict[str, Any]]:
    """按规范化名称索引官方进化配置的前置形态名称与 raceId；文件损坏或结构非法直接报错。"""
    if not os.path.exists(path):
        raise ValueError(f"官方进化配置不存在：{path}")
    data = read_json(path, label="官方进化配置")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        raise ValueError(f"官方进化配置必须是含 entries 对象的 JSON：{path}")
    entries = data["entries"]
    index: dict[str, dict[str, Any]] = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            raise ValueError(f"官方进化配置 entries[{key!r}] 必须是对象：{path}")
        raw_names = entry.get("requiredNames")
        if raw_names is None:
            raw_names = []
        if not isinstance(raw_names, list) or any(not isinstance(x, str) for x in raw_names):
            raise ValueError(f"官方进化配置 entries[{key!r}].requiredNames 必须是字符串列表：{path}")
        req_names = [x.strip() for x in raw_names if x.strip()]
        raw_races = entry.get("requiredRaces")
        if raw_races is None:
            raw_races = []
        if not isinstance(raw_races, list):
            raise ValueError(f"官方进化配置 entries[{key!r}].requiredRaces 必须是列表：{path}")
        try:
            req_races = WRITE_UTILS.parse_int_list(
                raw_races, label=f"官方进化配置 entries[{key!r}].requiredRaces", source=path,
                positive=True, dedupe=False)
        except ValueError as exc:
            raise ValueError(
                f"官方进化配置 entries[{key!r}].requiredRaces 存在非法值：{exc}") from exc
        raw_name = entry.get("name")
        if raw_name is not None and not isinstance(raw_name, str):
            raise ValueError(f"官方进化配置 entries[{key!r}].name 必须是字符串：{path}")
        name = normalize_name(raw_name or "")
        if name and (req_names or req_races):
            race_raw = entry.get("raceId")
            if race_raw is not None and (isinstance(race_raw, bool) or not isinstance(race_raw, (int, str))):
                raise ValueError(f"官方进化配置 entries[{key!r}].raceId 非法：{race_raw!r}")
            try:
                race_id = int(race_raw) if race_raw is not None else None
            except (TypeError, ValueError) as exc:
                raise ValueError(f"官方进化配置 entries[{key!r}].raceId 非法：{race_raw!r}") from exc
            index[name] = {"name": str(raw_name or "").strip(),
                           "raceId": race_id,
                           "requiredNames": req_names, "requiredRaces": req_races}
    return index


def evaluate_prereq(name: str, evo_index: dict[str, dict[str, Any]],
                    owned_names_norm: set[str], owned_race_ids: set[str]) -> dict[str, Any]:
    """按名称 + raceId 双匹配判断进化前置是否已拥有。"""
    entry = evo_index.get(normalize_name(name)) if evo_index else None
    names = list((entry or {}).get("requiredNames") or [])
    races = list((entry or {}).get("requiredRaces") or [])
    if not (names or races):
        return {"prereqKnown": False, "prereqNames": [], "prereqRaces": [],
                "prereqMet": None, "prereqMissing": []}
    missing: list[str] = []
    for i in range(max(len(names), len(races))):
        req_name = names[i] if i < len(names) else ""
        req_race = races[i] if i < len(races) else None
        met = bool((req_name and normalize_name(req_name) in owned_names_norm)
                   or (req_race is not None and str(req_race) in owned_race_ids))
        if not met:
            missing.append(req_name or f"raceId {req_race}")
    return {"prereqKnown": True, "prereqNames": names, "prereqRaces": races,
            "prereqMet": not missing, "prereqMissing": missing}


def build_prereq_chain(target_name: str, evo_prereqs: dict[str, dict[str, Any]],
                       catalog_by_norm: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """按官方进化配置递归展开多步前置链，返回（最早形态→直接前置, 是否因深度上限截断）。"""
    chain: list[dict[str, Any]] = []
    seen = {normalize_name(target_name)}
    cur = evo_prereqs.get(normalize_name(target_name)) if evo_prereqs else None
    depth = 0
    truncated = False
    while cur and depth < MAX_CHAIN_DEPTH:
        names = list(cur.get("requiredNames") or [])
        races = list(cur.get("requiredRaces") or [])
        count = max(len(names), len(races))
        if not count:
            break
        next_entry = None
        next_norm = ""
        for i in range(count):
            req_name = names[i] if i < len(names) else ""
            req_race = races[i] if i < len(races) else None
            norm_req = normalize_name(req_name)
            doc = catalog_by_norm.get(norm_req) if norm_req else None
            display_name = (doc or {}).get("name") or req_name or (f"raceId {req_race}" if req_race is not None else "")
            node: dict[str, Any] = {"name": display_name}
            if req_race is not None:
                node["raceId"] = req_race
            if doc:
                doc_id = doc.get("id")
                if doc_id not in (None, ""):
                    node["id"] = str(doc_id)
                obtains = [str(x).strip() for x in (doc.get("obtain") or []) if str(x).strip()]
                acq, _ = classify_obtain(obtains)
                if acq:
                    node["acquisitionType"] = acq
                era = str(doc.get("era") or "").strip() or parse_era(display_name, doc)
                status = chain_node_status(obtains, acq, era)
            else:
                status = "missing"
            if status != "available":
                node["obtainStatus"] = status
            chain.append(node)
            if norm_req and norm_req not in seen and evo_prereqs.get(norm_req):
                next_norm = norm_req
                next_entry = evo_prereqs.get(norm_req)
        depth += 1
        if not next_entry or not next_norm:
            break
        if depth >= MAX_CHAIN_DEPTH:
            truncated = True
            break
        seen.add(next_norm)
        cur = next_entry
    chain.reverse()
    return chain, truncated


def score_candidate(candidate: dict[str, Any], owned_stats: dict[str, Any]) -> dict[str, Any]:
    era = candidate["era"]
    power = float(candidate.get("power") or 0)
    role = candidate["role"]
    attr = candidate["attr"]

    era_score = ERA_SCORE.get(era, 25.0)
    max_owned_power = float(owned_stats["maxPower"] or 0)
    power_score = clamp(100.0 * power / max(max_owned_power, 1.0)) if power > 0 else 0.0

    role_count = int(owned_stats["roleCounts"].get(role, 0))
    role_best = float(owned_stats["roleBestPower"].get(role, 0.0))
    if role == "未知":
        role_score = 30.0
    elif role_count == 0:
        role_score = 100.0
    else:
        scarcity = max(0.0, 100.0 - 25.0 * role_count)
        upgrade = clamp(100.0 * (power - role_best) / max(power, 1.0)) if power > 0 else 0.0
        role_score = 0.6 * scarcity + 0.4 * upgrade

    attr_count = int(owned_stats["attrCounts"].get(attr, 0))
    if attr == "未知":
        attr_score = 30.0
    elif attr_count == 0:
        attr_score = 100.0
    elif attr_count == 1:
        attr_score = 60.0
    elif attr_count == 2:
        attr_score = 35.0
    else:
        attr_score = 15.0

    benefit = (0.35 * era_score + 0.25 * power_score
               + 0.25 * role_score + 0.15 * attr_score)
    stage_count = len(candidate.get("stages") or [])
    if stage_count > 0:
        stage_score = 100.0
    elif candidate.get("modeled"):
        stage_score = 60.0
    else:
        stage_score = 15.0
    entry_score = 100.0 if candidate.get("entryType") in ("activity", "arrow") else (50.0 if candidate.get("send") else 0.0)
    readiness = 0.7 * stage_score + 0.3 * entry_score
    priority = 0.75 * benefit + 0.25 * readiness

    reasons = [f"时代 {era}"]
    if role == "未知":
        reasons.append("图鉴未收录职业")
    elif role_count == 0:
        reasons.append(f"补缺职业 {role}")
    else:
        reasons.append(f"职业 {role}（已有 {role_count} 只）")
    if attr == "未知":
        reasons.append("图鉴未收录属性")
    else:
        reasons.append(f"属性 {attr}（已有 {attr_count} 只）")
    if power > 0:
        reasons.append(f"图鉴战力 {int(power)}")
    else:
        reasons.append("图鉴未收录战力")
    reasons.extend([
        (f"本地关卡已建模：{','.join(candidate.get('stages') or [])}" if stage_count
         else ("仅有技能模型，尚未建关卡" if candidate.get("modeled") else "尚无本地模型/关卡")),
        f"获得方式：{candidate.get('birth') or '未知'}",
    ])
    return {
        "benefitScore": round(benefit, 2),
        "readinessScore": round(readiness, 2),
        "priorityScore": round(priority, 2),
        "scores": {
            "era": round(era_score, 2),
            "power": round(power_score, 2),
            "roleGap": round(role_score, 2),
            "attrGap": round(attr_score, 2),
            "stageModel": round(stage_score, 2),
            "entry": round(entry_score, 2),
        },
        "reasons": reasons,
    }


def load_bridge_index(path: str | None) -> dict[str, dict[str, Any]]:
    """读取一个或多个 aoqi-challenge-bridge/1 结果，按 stageId 建索引。"""
    if not path:
        return {}
    data = read_json(path, label="桥接文件")
    entries: list[dict[str, Any]] = []
    expected_schema = "aoqi-challenge-bridge/1"
    if isinstance(data, dict) and data.get("schema") == expected_schema:
        entries = [data]
    elif isinstance(data, list):
        entries = [x for x in data if isinstance(x, dict)]
        if len(entries) != len(data):
            raise ValueError(f"桥接文件列表存在非对象条目：{path}")
    elif isinstance(data, dict):
        if "schema" in data:
            raise ValueError(f"不支持的桥接文件 schema：{data.get('schema')!r}")
        container_keys = ("bridges", "results", "plans", "byStage")
        present = [key for key in container_keys if key in data]
        if not present:
            raise ValueError(f"无法识别的桥接文件容器结构（缺少 bridges/results/plans/byStage）：{path}")
        if len(present) != 1:
            raise ValueError(f"桥接文件容器键必须恰好一个，实际：{', '.join(present)}：{path}")
        key = present[0]
        if key == "byStage":
            stage_entries = data["byStage"]
            if not isinstance(stage_entries, dict):
                raise ValueError(f"桥接文件 byStage 必须是对象：{path}")
            for stage_id, item in stage_entries.items():
                if not isinstance(item, dict):
                    raise ValueError(f"桥接文件 byStage[{stage_id!r}] 存在非对象条目：{path}")
                entries.append({**item, "stageId": item.get("stageId") or stage_id})
        else:
            raw_entries = data[key]
            if not isinstance(raw_entries, list):
                raise ValueError(f"桥接文件 {key} 必须是列表：{path}")
            if any(not isinstance(x, dict) for x in raw_entries):
                raise ValueError(f"桥接文件 {key} 列表存在非对象条目：{path}")
            entries.extend(raw_entries)
    else:
        raise ValueError(f"桥接文件根节点必须是对象或列表：{path}")
    for entry in entries:
        if entry.get("schema") != expected_schema:
            raise ValueError(f"桥接条目 schema 不符合 {expected_schema}：{entry.get('schema')!r}")
    index: dict[str, dict[str, Any]] = {}
    for entry in entries:
        target = entry.get("target")
        if target is not None and not isinstance(target, dict):
            raise ValueError(f"桥接条目 target 必须是对象：{path}")
        stage = entry.get("stage")
        if stage is not None and not isinstance(stage, dict):
            raise ValueError(f"桥接条目 stage 必须是对象：{path}")
        target = target or {}
        stage = stage or {}
        stage_id = str(entry.get("stageId") or target.get("stageId") or stage.get("id") or "").strip()
        if not stage_id:
            raise ValueError(f"桥接条目缺少 stageId：{path}")
        if stage_id in index:
            raise ValueError(f"桥接文件 stageId 重复：{stage_id}：{path}")
        raw_actions = entry.get("recommendedActions")
        if raw_actions is None:
            actions: list[dict[str, Any]] = []
        elif not isinstance(raw_actions, list):
            raise ValueError(f"桥接条目 {stage_id} 的 recommendedActions 必须是列表：{path}")
        else:
            actions = WRITE_UTILS.require_object_list(
                raw_actions, label=f"桥接条目 {stage_id} recommendedActions", source=path)
        top = actions[0] if actions else None
        if top is not None:
            try:
                POLICY.validate_action(top)
            except ValueError as exc:
                raise ValueError(f"桥接文件 {stage_id} 的 recommendedActions[0] 不符合培养策略：{exc}") from exc
        raw_bottlenecks = entry.get("bottlenecks")
        if raw_bottlenecks is None:
            bottlenecks: list[dict[str, Any]] = []
        elif not isinstance(raw_bottlenecks, list):
            raise ValueError(f"桥接条目 {stage_id} 的 bottlenecks 必须是列表：{path}")
        else:
            bottlenecks = WRITE_UTILS.require_object_list(
                raw_bottlenecks, label=f"桥接条目 {stage_id} bottlenecks", source=path)
        raw_lineup = entry.get("lineupPets")
        if raw_lineup is None:
            lineup_pets: list[dict[str, Any]] = []
        elif not isinstance(raw_lineup, list):
            raise ValueError(f"桥接条目 {stage_id} 的 lineupPets 必须是列表：{path}")
        else:
            lineup_pets = WRITE_UTILS.require_object_list(
                raw_lineup, label=f"桥接条目 {stage_id} lineupPets", source=path)
        next_command = entry.get("nextCommand")
        if next_command is None:
            next_command = {}
        elif not isinstance(next_command, dict):
            raise ValueError(f"桥接条目 {stage_id} 的 nextCommand 必须是对象：{path}")
        index[stage_id] = {
            "stageId": stage_id,
            "confirmStatus": entry.get("confirmStatus"),
            "solveVerdict": entry.get("solveVerdict"),
            "lineupPetCount": len(lineup_pets),
            "bottleneckPets": [
                {"petId": b.get("petId"), "name": b.get("name"), "severity": b.get("severity")}
                for b in bottlenecks[:5]
            ],
            "recommendedActionCount": len(actions),
            "topAction": ({
                "petId": top.get("petId"), "name": top.get("name"), "op": top.get("op"),
                "command": top.get("command"), "priorityScore": top.get("priorityScore"),
                "resourceWeight": top.get("resourceWeight"),
                "expectedPowerGain": top.get("expectedPowerGain"),
            } if top else None),
            "nextCommand": next_command,
            "stateStale": bool(entry.get("stateStale")),
            "battleReportApplied": bool(entry.get("battleReportApplied")),
            "readOnly": entry.get("readOnly", True),
        }
    return index
