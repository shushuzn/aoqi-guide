#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精灵图鉴主索引核心实现（只读，供 core/lineup 共用）。

统一所有脚本的图鉴名称归一化、索引读取与拥有精灵 sid 解析，避免同一个名称在不同
脚本里因为括号/间隔点/双形态属性后缀处理不一致而得到不同结果。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_INDEX = os.path.join(REPO, "docs", "data", "spirits-index.json")

_PUNCT_TRANS = str.maketrans({
    "（": "(", "）": ")", "•": "·", "・": "·", "．": "·", "‧": "·",
})
_ATTR_SUFFIX_RE = re.compile(r"\([^()]*\)$")


def normalize_name(value: Any) -> str:
    """名称匹配用归一化：去空白、统一全半角括号与间隔点。"""
    return re.sub(r"\s+", "", str(value or "")).translate(_PUNCT_TRANS)


# 兼容旧脚本命名
def norm_name(value: Any) -> str:
    return normalize_name(value)


def strip_attr_suffix(value: Any) -> str:
    return _ATTR_SUFFIX_RE.sub("", normalize_name(value))


def load_index_document(index_path: str | None = None) -> dict[str, Any]:
    path = os.path.abspath(index_path or DEFAULT_INDEX)
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"图鉴索引读取失败：{path}：{exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
        raise ValueError(f"图鉴索引缺少 rows 列表：{path}")
    return doc


def index_maps_from_rows(rows: list) -> tuple[dict[str, list[str]], dict[str, str]]:
    """把索引 rows 转成 name/alias -> [sid] 与 sid -> attr 映射。"""
    by_name: dict[str, list[str]] = {}
    attr_by_sid: dict[str, str] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) < 4:
            raise ValueError(f"图鉴索引第 {index} 行格式非法")
        sid = str(row[0])
        attr_by_sid[sid] = str(row[3] or "")
        names = [normalize_name(row[1])]
        if len(row) > 8 and row[8]:
            names.extend(normalize_name(x) for x in str(row[8]).split("|") if normalize_name(x))
        for name in names:
            if name and sid not in by_name.setdefault(name, []):
                by_name[name].append(sid)
    return by_name, attr_by_sid


def index_names_for_eras(eras: list[str], index_path: str | None = None) -> list[str]:
    """返回图鉴主索引中指定时代的官方归一化名称（供扫描器按图鉴时代补充匹配）。"""
    doc = load_index_document(index_path)
    wanted = {str(e) for e in (eras or [])}
    names: set[str] = set()
    for index, row in enumerate(doc["rows"]):
        if not isinstance(row, list) or len(row) < 4:
            raise ValueError(f"图鉴索引第 {index} 行格式非法")
        if str(row[2] or "") not in wanted:
            continue
        name = normalize_name(row[1])
        if name:
            names.add(name)
    return sorted(names)


def load_index_maps(index_path: str | None = None) -> tuple[dict[str, list[str]], dict[str, str]]:
    doc = load_index_document(index_path)
    path = os.path.abspath(index_path or DEFAULT_INDEX)
    try:
        return index_maps_from_rows(doc["rows"])
    except ValueError as exc:
        raise ValueError(f"{exc}：{path}") from exc


def resolve_pet_sid(pet: dict, by_name: dict[str, list[str]],
                    attr_by_sid: dict[str, str]) -> str | None:
    """按官方名/别名、双形态括号属性后缀与实例 attr 解析拥有精灵的模型 sid。"""
    name = normalize_name((pet or {}).get("name"))
    ids = list(by_name.get(name) or [])
    if not ids:
        for key, sids in by_name.items():
            match = _ATTR_SUFFIX_RE.search(key)
            if match and key[:match.start()] == name:
                for sid in sids:
                    if sid not in ids:
                        ids.append(sid)
    if len(ids) > 1 and (pet or {}).get("attr"):
        matched = [sid for sid in ids if attr_by_sid.get(sid) == str(pet.get("attr"))]
        if matched:
            ids = matched
    return str(ids[0]) if len(ids) == 1 else None


def load_index(index_path: str | None = None) -> dict[str, Any]:
    """返回标准图鉴视图：文件、rows、by_name、attr_by_sid。"""
    path = os.path.abspath(index_path or DEFAULT_INDEX)
    doc = load_index_document(path)
    by_name, attr_by_sid = index_maps_from_rows(doc["rows"])
    return {"path": path, "rows": doc["rows"], "by_name": by_name,
            "attr_by_sid": attr_by_sid, "document": doc}


def resolve_pet_sid_from_index(pet: dict, index_path: str | None = None) -> str | None:
    view = load_index(index_path)
    return resolve_pet_sid(pet, view["by_name"], view["attr_by_sid"])


__all__ = [
    "REPO",
    "DEFAULT_INDEX",
    "normalize_name",
    "norm_name",
    "strip_attr_suffix",
    "load_index_document",
    "index_maps_from_rows",
    "index_names_for_eras",
    "load_index_maps",
    "resolve_pet_sid",
    "load_index",
    "resolve_pet_sid_from_index",
]
