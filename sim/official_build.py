#!/usr/bin/env python3
"""官方建议敌方配置：按图鉴名称匹配精灵，读取官方 ``rec.星神推荐`` 并拉满星神。

口径（与 ``sim/README.md`` 一致）：
- 敌方模型 sid（如 7213）不一定等于官方图鉴 id，因此按精灵**名称**匹配
  ``docs/data/spirits/*.json`` 的官方条目；
- 官方条目里的 ``rec.星神推荐`` 是策划给出的推荐星神组合，敌方按这套组合
  每颗拉到官方配置最高等级（当前为 8 级）；
- 敌方已从游戏内采集的面板字段（如 ``enemy_panel`` 的生命/速度）保持原值；
  未采集的攻防字段用模型基础属性 × 官方推荐星神的满级属性率补齐；
- 星神的开局气势、概率属性、属性率都来自 ``sim/data/stargod_effects.json``
  （官方 ``stargodconfig.json`` 派生）；没有数值的特殊触发文本（如诛敌不息）
  保留在审计里，标为未建模。
"""
from __future__ import annotations

import glob
import json
import os
import re

from stargod import max_star_god_level, star_god_effects, star_god_entry_effect, star_god_names

SIM_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SIM_DIR)
SPIRITS_GLOB = os.path.join(ROOT, "docs", "data", "spirits", "*.json")

_BY_NAME: dict[str, dict] | None = None
_BUILD_CACHE: dict[str, dict] = {}


def _norm_name(name) -> str:
    s = str(name or "").strip()
    s = re.sub(r"^\[[^\]]+\]", "", s)
    return re.sub(r"\s+", "", s)


def load_official_by_name() -> dict[str, dict]:
    """读取 docs/data/spirits 全部官方条目，建立名称 → 条目索引（模块级缓存）。"""
    global _BY_NAME
    if _BY_NAME is not None:
        return _BY_NAME
    out: dict[str, dict] = {}
    for path in sorted(glob.glob(SPIRITS_GLOB)):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        items = data.get("items") if isinstance(data, dict) else data
        if isinstance(data, dict) and "items" not in data and data.get("name"):
            items = [data]
        for it in items or []:
            if not isinstance(it, dict) or not it.get("name"):
                continue
            name = str(it["name"])
            prev = out.get(name)
            # 同名旧条目优先保留有 stats/rec 的现代条目；完全重复时保留先出现的。
            if prev is None or (not prev.get("rec") and it.get("rec")) or (
                    not prev.get("stats") and it.get("stats")):
                out[name] = it
    _BY_NAME = out
    return out


def official_record_by_name(name: str) -> dict | None:
    by_name = load_official_by_name()
    rec = by_name.get(str(name or "").strip())
    if rec is not None:
        return rec
    norm = _norm_name(name)
    for k, v in by_name.items():
        if _norm_name(k) == norm:
            return v
    return None


def parse_star_god_rec(text: str | None, known: set[str] | None = None) -> list[str]:
    """从官方 ``rec.星神推荐`` 文本里解析星神名，保持顺序并去重。

    官方文本常用空格/逗号/顿号/加号分隔，偶尔混有「【星神大全】」等尾巴或
    少分隔符的旧文本；先按分隔符切，再对不认识的片段做已知名称贪心匹配。
    """
    if not text:
        return []
    known = known or star_god_names()
    cleaned = re.sub(r"【[^】]*】", " ", str(text))
    cleaned = cleaned.replace("’", "").replace("'", "")
    tokens = [t.strip() for t in re.split(r"[\s,，、;；+]+", cleaned) if t.strip()]
    ordered = sorted(known, key=len, reverse=True)
    pat = re.compile("|".join(re.escape(n) for n in ordered)) if ordered else None
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if tok in known:
            names = [tok]
        elif pat is not None:
            names = pat.findall(tok)
            # 只有整段几乎都被已知星神名覆盖时才采纳，避免把说明文字误当星神。
            if names and sum(len(x) for x in names) < len(tok) - 2:
                names = []
        else:
            names = []
        for n in names:
            if n not in seen:
                seen.add(n)
                out.append(n)
    return out


def official_enemy_stargod(name: str) -> dict:
    """给一只敌方精灵生成官方推荐满级星神配置（模块级缓存）。"""
    key = str(name or "").strip()
    if key in _BUILD_CACHE:
        return _BUILD_CACHE[key]
    rec = official_record_by_name(key)
    info: dict = {
        "status": "no_official_entry",
        "officialId": None,
        "officialName": None,
        "rec": None,
        "entries": [],
        "unmodeled": [],
    }
    if rec is not None:
        info["officialId"] = str(rec.get("id")) if rec.get("id") is not None else None
        info["officialName"] = rec.get("name")
        rec_map = rec.get("rec") if isinstance(rec.get("rec"), dict) else {}
        rec_text = rec_map.get("星神推荐")
        info["rec"] = rec_text
        names = parse_star_god_rec(rec_text)
        if names:
            info["status"] = "official_rec"
            entries = []
            unmodeled = []
            for i, n in enumerate(names):
                lv = max_star_god_level(n)
                entries.append({
                    "index": i,
                    "name": n,
                    "level": lv,
                    "source": "official_rec_max",
                })
                eff = star_god_entry_effect(n, lv)
                if not (eff.get("flags") or eff.get("chance") or eff.get("rates")):
                    unmodeled.append(n)
            info["entries"] = entries
            info["unmodeled"] = unmodeled
        elif rec_text:
            info["status"] = "no_parsed_rec"
        else:
            info["status"] = "no_rec"
    _BUILD_CACHE[key] = info
    return info


def enemy_entries_for_unit(stage: dict, sid: str, name: str) -> tuple[list[dict], dict]:
    """返回某只敌方单位实际采用的星神槽位与来源审计。"""
    stage_sg = stage.get("enemy_stargod") if isinstance(stage.get("enemy_stargod"), dict) else {}
    if str(sid) in stage_sg:
        entries = stage_sg[str(sid)] or []
        return entries, {
            "status": "stage_override", "source": "stage.enemy_stargod",
            "officialId": None, "rec": None, "unmodeled": [],
        }
    mode = str(stage.get("enemy_stargod_mode") or "off")
    if mode != "official_max":
        return [], {"status": "disabled", "source": "stage.enemy_stargod_mode!=official_max",
                    "officialId": None, "rec": None, "unmodeled": []}
    info = official_enemy_stargod(name)
    return list(info.get("entries") or []), info


def enemy_build_config(stage: dict, enemy: list[tuple[int, str]], rules: dict) -> list[dict]:
    """给 solve/confirm 输出用的敌方星神配置与缺口审计（不含战斗内计算）。"""
    out = []
    enemy_panel = stage.get("enemy_panel") if isinstance(stage.get("enemy_panel"), dict) else {}
    for cell, sid in sorted(enemy):
        spec = (rules.get("spirits") or {}).get(str(sid)) or {}
        name = spec.get("name") or str(sid)
        entries, info = enemy_entries_for_unit(stage, str(sid), name)
        eff = star_god_effects(entries)
        panel_fields = set((enemy_panel.get(str(sid)) or {}).keys())
        rate_fill = {k: v for k, v in (eff.get("rates") or {}).items()
                     if k not in panel_fields}
        out.append({
            "cell": int(cell),
            "sid": str(sid),
            "name": name,
            "status": info.get("status"),
            "officialId": info.get("officialId"),
            "rec": info.get("rec"),
            "star_gods": [{
                "name": e.get("name"), "level": e.get("level"),
                "effects": star_god_entry_effect(e.get("name"), e.get("level")),
            } for e in entries],
            "unmodeled": info.get("unmodeled") or [],
            "chance": eff.get("chance") or {},
            "rate_fill": rate_fill,
            "panel_fields": sorted(panel_fields),
        })
    return out
