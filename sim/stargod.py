#!/usr/bin/env python3
"""星神效果接入（来自官方 ``stargodconfig.json`` 的等级数值表）。

口径：
- 星神带来的生命/攻防/速度等**六维属性加成**，在己方已经体现在账号实际面板
  （``--panel-file``）里，这里 **绝不重复加属性**；只有在敌方面板未采集到该字段时
  （例如只读到生命/速度，没有攻防），才用官方推荐星神的满级属性率补齐。
- 面板外的确定性/概率效果逐项按官方表接入：
  * 开局气势：气吞山河、气贯星河等；
  * 概率属性：暴击/防暴/命中/闪避/破击/格挡，交给引擎 ``chance`` 按固定种子掷骰；
  * 六维属性率：超物攻/超物防/超魔攻/超魔防/生命。
- 特殊触发文本（如诛敌不息、天煞孤星）在官方配置里没有数值属性，保持未建模。
"""
from __future__ import annotations

import json
import os

_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "data", "stargod_effects.json")
_TABLE: dict | None = None
_CHANCE_KEYS = ("crit_rate", "anti_crit_rate", "hit_rate", "dodge_rate",
                "pierce_rate", "block_rate")
_STAT_KEYS = ("life", "pa", "pd", "ma", "md", "speed")


def load_stargod_table() -> dict:
    """加载官方星神效果表（``sim/data/stargod_effects.json``，模块级缓存）。"""
    global _TABLE
    if _TABLE is None:
        with open(_DATA_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        _TABLE = data.get("starGods") if isinstance(data, dict) else {}
    return _TABLE or {}


def star_god_names() -> set[str]:
    return set(load_stargod_table().keys())


def max_star_god_level(name: str) -> int:
    entry = load_stargod_table().get(str(name).strip()) or {}
    try:
        return int(entry.get("maxLevel") or 1)
    except (TypeError, ValueError):
        return 1


def star_god_entry_effect(name: str, level) -> dict:
    """返回单颗星神在指定等级下的已建模效果：``flags/chance/rates``。"""
    name = str(name or "").strip()
    entry = load_stargod_table().get(name)
    if not isinstance(entry, dict):
        return {"flags": {}, "chance": {}, "rates": {}}
    levels = entry.get("levels") or {}
    try:
        lv = max(1, int(level or 1))
    except (TypeError, ValueError):
        lv = 1
    spec = levels.get(str(lv))
    if not isinstance(spec, dict):
        # 低等级缺数据时退到不高于该等级的最高已知等级；高等级封顶到最高等级。
        known = sorted(int(k) for k in levels if str(k).isdigit())
        if not known:
            return {"flags": {}, "chance": {}, "rates": {}}
        pick = max([k for k in known if k <= lv], default=known[-1])
        spec = levels.get(str(pick)) or {}
    return {
        "flags": dict(spec.get("flags") or {}),
        "chance": dict(spec.get("chance") or {}),
        "rates": dict(spec.get("rates") or {}),
    }


def start_rage_of_entry(entry: dict) -> int:
    """单颗星神的开局气势加成；未知星神返回 0。"""
    if not isinstance(entry, dict):
        return 0
    eff = star_god_entry_effect(entry.get("name"), entry.get("level"))
    return int((eff.get("flags") or {}).get("开局势能", 0) or 0)


def star_god_start_rage(entries: list[dict] | None) -> int:
    """多颗槽位中取开局气势加成（同类只生效一次，异类取最大）。"""
    if not entries:
        return 0
    vals = [start_rage_of_entry(e) for e in entries if isinstance(e, dict)]
    return max(vals) if vals else 0


def star_god_effects(entries: list[dict] | None) -> dict:
    """把星神槽位汇总成引擎可用效果（同名星神只生效一次）。

    返回 ``{"flags": {...}, "chance": {...}, "rates": {...}}``；
    ``flags`` 取各星神效果最大值，``chance``/``rates`` 按不同名槽位相加。
    """
    flags: dict[str, int] = {}
    chance: dict[str, float] = {}
    rates: dict[str, float] = {}
    seen: set[str] = set()
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        name = str(e.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        eff = star_god_entry_effect(name, e.get("level"))
        for k, v in (eff.get("flags") or {}).items():
            try:
                fv = int(v)
            except (TypeError, ValueError):
                continue
            if fv:
                flags[str(k)] = max(int(flags.get(str(k), 0)), fv)
        for k, v in (eff.get("chance") or {}).items():
            if k in _CHANCE_KEYS:
                try:
                    chance[str(k)] = round(chance.get(str(k), 0.0) + float(v), 6)
                except (TypeError, ValueError):
                    continue
        for k, v in (eff.get("rates") or {}).items():
            if k in _STAT_KEYS:
                try:
                    rates[str(k)] = round(rates.get(str(k), 0.0) + float(v), 6)
                except (TypeError, ValueError):
                    continue
    return {"flags": flags, "chance": chance, "rates": rates}


def star_god_flags(entries: list[dict] | None) -> dict[str, int]:
    """把星神槽位转成引擎初始 flag（兼容旧调用，仅含 flags）。"""
    return star_god_effects(entries)["flags"]


def _effect_lines(eff: dict) -> list[str]:
    lines = []
    for k, v in (eff.get("flags") or {}).items():
        lines.append(f"{k}+{v}")
    for k, v in (eff.get("chance") or {}).items():
        lines.append(f"{k}+{v:g}")
    for k, v in (eff.get("rates") or {}).items():
        lines.append(f"{k}率+{v:g}")
    return lines


def stargod_config(entries: list[dict] | None) -> list[dict]:
    """把某只精灵的星神槽位整理成结果里可展示/复现的配置列表。"""
    out = []
    for i, e in enumerate(entries or []):
        if not isinstance(e, dict):
            continue
        eff = star_god_entry_effect(e.get("name"), e.get("level"))
        out.append({
            "slot": e.get("index", i),
            "defineId": e.get("defineId"),
            "name": e.get("name"),
            "level": e.get("level"),
            "quality": e.get("quality"),
            "changeable": bool(e.get("changeable", False)),
            "modeled": _effect_lines(eff),
        })
    return out


def lineup_stargod_config(lineup: list[tuple[int, str]], own_stargod: dict | None) -> list[dict]:
    """按布阵输出每只上场精灵的星神配置（未提供星神文件时返回空槽位列表）。"""
    own_stargod = own_stargod or {}
    out = []
    for cell, sid in sorted(lineup):
        entries = own_stargod.get(str(sid)) or []
        out.append({
            "cell": int(cell),
            "sid": str(sid),
            "slots": stargod_config(entries),
        })
    return out
