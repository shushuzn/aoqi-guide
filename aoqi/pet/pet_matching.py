# -*- coding: utf-8 -*-
"""精灵图鉴名称匹配公共模块（只读）。

统一扫描器与领取前拥有刷新共用的 name/旧名/别名/属性消歧与近似匹配规则，
索引路径可显式传入，公共包内不做任何脚本动态加载。
"""
from __future__ import annotations

import os
import re

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.lineup import spirits_index

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_INDEX = os.path.join(REPO, "docs", "data", "spirits-index.json")


def norm(s: str) -> str:
    return spirits_index.normalize_name(s)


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
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
        prev = cur
    return prev[n]


def load_index(index_file: str | None = None) -> dict:
    path = os.path.abspath(index_file or DEFAULT_INDEX)
    try:
        data = WRITE_UTILS.load_json_object(path, label="图鉴索引")
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    rows = data.get("rows")
    if not isinstance(rows, list):
        raise SystemExit(f"图鉴索引缺少 rows 列表：{path}")
    return data


def make_lookup(index_file: str | None = None):
    """返回 name -> [sid, ...] 的匹配函数（与 docs/owned.js 的 matchPets 同一套规则）。"""
    idx = load_index(index_file)
    by_name: dict[str, list[str]] = {}
    by_alias: dict[str, list[str]] = {}
    by_suffix_base: dict[str, list[str]] = {}
    by_era: dict[str, list[tuple[str, str]]] = {}

    def add_unique(m: dict[str, list[str]], key: str, rid: str) -> None:
        arr = m.setdefault(key, [])
        if rid not in arr:
            arr.append(rid)

    for r in idx["rows"]:
        rid = str(r[0])
        key = norm(r[1])
        add_unique(by_name, key, rid)
        names_for_match = [key]
        if len(r) > 8 and r[8]:
            for alias in str(r[8]).split("|"):
                ak = norm(alias)
                if ak:
                    add_unique(by_alias, ak, rid)
                    names_for_match.append(ak)
        for nk in names_for_match:
            base = re.sub(r"\([^()]*\)$", "", nk)
            if base and base != nk:
                add_unique(by_suffix_base, base, rid)
        by_era.setdefault(r[2] or "", []).append((rid, re.sub(r"^\[[^\]]*\]", "", key)))

    cache: dict[str, list[str] | None] = {}

    def lookup(name: str):
        key = norm(name)
        if key in cache:
            return cache[key]
        ids = None
        if key in by_name:
            ids = by_name[key].copy()
        elif key in by_alias:
            ids = by_alias[key].copy()
        stripped = re.sub(r"\(旧\)$", "", key)
        if not ids and stripped != key:
            if stripped in by_name:
                ids = by_name[stripped].copy()
            elif stripped in by_alias:
                ids = by_alias[stripped].copy()
        if not ids and stripped in by_suffix_base:
            ids = by_suffix_base[stripped].copy()
        if not ids:
            m = re.match(r"^\[([^\]]+)\]", stripped)
            era = m.group(1) if m else "历代"
            base_name = re.sub(r"^\[[^\]]*\]", "", stripped)
            cands = [cid for cid, b in by_era.get(era, []) if levenshtein(base_name, b) <= 1]
            if len(cands) == 1:
                ids = cands
        cache[key] = ids
        return ids

    return lookup


def make_pet_sid_resolver(index_file: str | None = None):
    """返回单只宠物 → 图鉴/模型 sid 的匹配函数（与 match_pets 同一套规则）。"""
    lookup = make_lookup(index_file)
    idx = load_index(index_file)
    idx_attr = {str(r[0]): str(r[3] or "") for r in idx["rows"]}

    def resolve(pet: dict) -> str | None:
        ids = lookup(pet.get("name", "")) or []
        if len(ids) > 1:
            attr = str(pet.get("attr") or "")
            if attr:
                matched = [sid for sid in ids if idx_attr.get(str(sid), "") == attr]
                if matched:
                    ids = matched
        if len(ids) == 1:
            return str(ids[0])
        return None

    return resolve


def match_pets(pets: list[dict], index_file: str | None = None) -> tuple[list[str], list[dict]]:
    """与 docs/owned.js 的 matchPets 保持同一套匹配规则；同名多形态优先按属性消歧。"""
    lookup = make_lookup(index_file)
    idx = load_index(index_file)
    idx_attr = {str(r[0]): str(r[3] or "") for r in idx["rows"]}
    owned = set()
    unmatched = []
    for p in pets:
        ids = lookup(p.get("name", ""))
        if ids and len(ids) > 1:
            attr = str(p.get("attr") or "")
            if attr:
                matched = [sid for sid in ids if idx_attr.get(str(sid), "") == attr]
                if matched:
                    ids = matched
        if not ids:
            unmatched.append({
                "raceId": int(p.get("raceId") or 0),
                "id": int(p.get("id") or 0),
                "name": p.get("name", ""),
                "level": int(p.get("level") or 0),
                "bag": p.get("bag", ""),
            })
        else:
            owned.update(ids)
    return sorted(owned, key=lambda x: int(x)), unmatched
