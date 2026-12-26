#!/usr/bin/env python3
"""官方建议敌方配置：按图鉴名称匹配精灵，按官方推荐把敌方养成拉满。

口径（与 ``sim/README.md`` 一致）：
- 敌方模型 sid（如 7213）不一定等于官方图鉴 id，因此按精灵**名称**匹配
  ``docs/data/spirits/*.json`` 的官方条目；
- 星神：把官方 ``rec.星神推荐`` 里的星神全部拉到官方配置最高等级（当前 8 级）；
- 星轨/元魂：官方图鉴没有现代灵初敌方的逐只推荐，按官方配置派生表
  ``sim/data/loadout_max_effects.json`` 做统一满配假设——星轨为核心+4 连结+
  名称匹配的专属星灵/星运+两条职业默认星运，元魂按职业取最高两个职业魂等阶；
- 敌方已从游戏内采集的面板字段（如 ``enemy_panel`` 的生命/速度）保持原值，
  未采集字段用模型基础属性 ×（1 + 三系统属性率之和）+ 元魂固定六维补齐；
- 开局气势、概率属性、属性率来自官方 stargodconfig / astrolabeconfig /
  petbadgeconfig 派生表；无精确数值或特殊触发文本列入 ``unmodeled`` 审计。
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
        role = spec.get("role")
        entries, info = enemy_entries_for_unit(stage, str(sid), name)
        eff = enemy_effects_for_unit(stage, str(sid), name, role)
        rec = official_record_by_name(name) or {}
        panel_fields = set((enemy_panel.get(str(sid)) or {}).keys())
        rate_fill = {k: v for k, v in (eff.get("rates") or {}).items()
                     if k not in panel_fields}
        flat_fill = {k: v for k, v in (eff.get("flat") or {}).items()
                     if k not in panel_fields}
        out.append({
            "cell": int(cell),
            "sid": str(sid),
            "name": name,
            "status": info.get("status"),
            "officialId": info.get("officialId"),
            "rec": info.get("rec"),
            "officialRec": rec.get("rec") if isinstance(rec.get("rec"), dict) else None,
            "star_gods": [{
                "name": e.get("name"), "level": e.get("level"),
                "effects": star_god_entry_effect(e.get("name"), e.get("level")),
            } for e in entries],
            "loadout": eff.get("loadout"),
            "unmodeled": eff.get("unmodeled") or [],
            "chance": eff.get("chance") or {},
            "rate_fill": rate_fill,
            "flat_fill": flat_fill,
            "panel_fields": sorted(panel_fields),
        })
    return out


# ---------------------------------------------------------------------------
# 敌方其它养成：天迹星轮 + 元魂等阶（官方配置派生的满配模板）
# ---------------------------------------------------------------------------
_LOADOUT_TABLE: dict | None = None
_LOADOUT_CACHE: dict[tuple[str, str], dict] = {}
_TRAIL_DEFAULTS = {
    "attack": ["星运·暴击Ⅱ", "星运·破击Ⅱ"],
    "defense": ["星运·格挡Ⅱ", "星运·防暴Ⅱ"],
    "hit": ["星运·命中Ⅱ", "星运·破击Ⅱ"],
}
_ROLE_ALIASES = {
    "神速度": "神速",
    "神召唤师": "神召唤",
    "神通灵师": "神通灵",
    "超级英雄": "英雄",
}


def load_loadout_table() -> dict:
    global _LOADOUT_TABLE
    if _LOADOUT_TABLE is None:
        path = os.path.join(SIM_DIR, "data", "loadout_max_effects.json")
        with open(path, "r", encoding="utf-8") as f:
            _LOADOUT_TABLE = json.load(f)
    return _LOADOUT_TABLE


def _trail_role_key(role: str | None) -> str:
    r = str(role or "")
    if any(k in r for k in ("神盾", "辅助", "治疗", "神平衡")):
        return "defense"
    if any(k in r for k in ("神攻", "神速", "神召唤", "神通灵", "英雄", "天觉者", "元素师", "赋能师")):
        return "attack"
    return "hit"


def _normalize_job_role(role: str | None) -> str | None:
    r = str(role or "").strip()
    roles = (load_loadout_table().get("yuanhun") or {}).get("roles") or {}
    if r in roles:
        return r
    if r in _ROLE_ALIASES and _ROLE_ALIASES[r] in roles:
        return _ROLE_ALIASES[r]
    for key in sorted(roles, key=len, reverse=True):
        if r.startswith(key) or key in r:
            return key
    return None


def _short_name(name: str) -> list[str]:
    text = re.sub(r"^\[[^\]]+\]", "", str(name or ""))
    return [p.strip() for p in text.split("·") if p.strip()]


def _pick_exclusive_trace(name: str, entries: dict) -> dict | None:
    """按精灵名匹配专属星灵/星运；完全同名优先，其次名称包含，取最高 defineId。"""
    tokens = _short_name(name)
    if not tokens:
        return None
    exact: list[tuple[int, dict]] = []
    contains: list[tuple[int, dict]] = []
    for k, ent in entries.items():
        if not ent.get("exclusive"):
            continue
        short = str(ent.get("name") or "").split("·", 1)[-1]
        did = int(k)
        if any(tok == short for tok in tokens):
            exact.append((did, ent))
        elif any(tok and (tok in short or short in tok) and len(tok) >= 2 for tok in tokens):
            contains.append((did, ent))
    picks = exact or contains
    if not picks:
        return None
    did, ent = max(picks, key=lambda x: x[0])
    out = dict(ent)
    out["defineId"] = did
    out["match"] = "exact" if exact else "contains"
    return out


def _sum_effects(items: list[dict]) -> dict:
    chance: dict[str, float] = {}
    rates: dict[str, float] = {}
    flat: dict[str, float] = {}
    for it in items:
        for k, v in (it.get("chance") or {}).items():
            chance[k] = round(chance.get(k, 0.0) + float(v), 6)
        for k, v in (it.get("rates") or {}).items():
            rates[k] = round(rates.get(k, 0.0) + float(v), 6)
        for k, v in (it.get("flat") or {}).items():
            flat[k] = round(flat.get(k, 0.0) + float(v), 6)
    return {"chance": chance, "rates": rates, "flat": flat}


def official_enemy_loadout(name: str, role: str | None = None) -> dict:
    """敌方满配天迹星轮 + 元魂等阶（官方配置派生，模块级缓存）。

    - 星轨：核心 + 4 个连结全属性率、2 条星运（官方 ``天迹星轮`` 推荐优先，
      否则按职业默认攻系暴击Ⅱ+破击Ⅱ / 守系格挡Ⅱ+防暴Ⅱ / 命中Ⅱ+破击Ⅱ）以及
      按精灵名匹配的专属星灵；
    - 元魂：按职业取官方配置里等级最高的两个 ``type=0`` 职业魂（如神攻 7 级
      夯实基础 + 锤炼技巧），解析 ``propsStr`` 的概率/属性率/固定属性。
    - 只给敌方未采集的面板字段补属性（见 engine），已有面板字段不重复叠。
    """
    key = (str(name or "").strip(), str(role or "").strip())
    if key in _LOADOUT_CACHE:
        return _LOADOUT_CACHE[key]
    table = load_loadout_table()
    astro_tbl = table.get("astrolabe") or {}
    entries = astro_tbl.get("entries") or {}
    role_key = _trail_role_key(role)
    selected: list[dict] = []
    unmodeled: list[str] = []

    excl = _pick_exclusive_trace(name, entries)
    if excl is not None:
        excl = dict(excl)
        excl["source"] = "exclusive_match"
        selected.append(excl)
        if excl.get("special"):
            unmodeled.append(f"星轨专属触发：{excl.get('name')} — {excl.get('special')}")
    by_name = {str(v.get("name")): (int(k), v) for k, v in entries.items()
               if not v.get("exclusive")}
    for want in _TRAIL_DEFAULTS[role_key]:
        hit = by_name.get(want)
        if hit is None:
            continue
        did, ent = hit
        item = dict(ent)
        item["defineId"] = did
        item["source"] = f"role_default:{role_key}"
        selected.append(item)
        if item.get("special"):
            unmodeled.append(f"星轨触发：{item.get('name')} — {item.get('special')}")

    core = astro_tbl.get("core") or {}
    link = astro_tbl.get("link") or {}
    all_rate = float(core.get("allStatRate") or 0.0)
    all_rate += int(link.get("count") or 0) * float(link.get("eachAllStatRate") or 0.0)
    all_rate += sum(float(x.get("allStatRate") or 0.0) for x in selected)
    astro_sum = _sum_effects(selected)
    rates = dict(astro_sum["rates"])
    if all_rate:
        for stat in ("life", "pa", "pd", "ma", "md", "speed"):
            rates[stat] = round(rates.get(stat, 0.0) + all_rate, 6)
    astro = {
        "roleKey": role_key,
        "coreAllStatRate": float(core.get("allStatRate") or 0.0),
        "linkCount": int(link.get("count") or 0),
        "linkEachAllStatRate": float(link.get("eachAllStatRate") or 0.0),
        "selected": [{
            "defineId": x.get("defineId"), "name": x.get("name"),
            "source": x.get("source"), "match": x.get("match"),
            "allStatRate": x.get("allStatRate", 0.0),
            "chance": x.get("chance") or {}, "rates": x.get("rates") or {},
            "flat": x.get("flat") or {}, "special": x.get("special") or "",
        } for x in selected],
        "allStatRate": round(all_rate, 6),
        "chance": astro_sum["chance"],
        "rates": rates,
        "flat": astro_sum["flat"],
        "unmodeled": unmodeled,
    }

    # 元魂：按职业取配置中等级最高、defineId 最大的两个 type=0 职业魂。
    job_role = _normalize_job_role(role)
    jobs_tbl = ((table.get("yuanhun") or {}).get("roles") or {})
    jobs = [dict(x) for x in (jobs_tbl.get(job_role) or [])] if job_role else []
    job_unmodeled: list[str] = []
    for j in jobs:
        extra = list(j.get("unmodeledProps") or [])
        # effectDesc 含有非 propsStr 可表达的特殊说明时记入未建模；纯属性描述不重复记。
        if not (j.get("chance") or j.get("rates") or j.get("flat")):
            desc = str(j.get("effectDesc") or "").strip()
            if desc:
                job_unmodeled.append(f"{j.get('name')}：{desc}")
        for line in extra:
            if line not in job_unmodeled:
                job_unmodeled.append(f"{j.get('name')}：{line}")
    yh_sum = _sum_effects(jobs)
    yuanhun = {
        "jobRole": job_role,
        "jobs": [{
            "jobId": j.get("jobId"), "name": j.get("name"), "level": j.get("level"),
            "propsStr": j.get("propsStr"), "chance": j.get("chance") or {},
            "rates": j.get("rates") or {}, "flat": j.get("flat") or {},
        } for j in jobs],
        "chance": yh_sum["chance"],
        "rates": yh_sum["rates"],
        "flat": yh_sum["flat"],
        "unmodeled": job_unmodeled,
    }
    out = {"astrolabe": astro, "yuanhun": yuanhun,
           "unmodeled": unmodeled + job_unmodeled}
    _LOADOUT_CACHE[key] = out
    return out


def enemy_effects_for_unit(stage: dict, sid: str, name: str, role: str | None = None) -> dict:
    """汇总某只敌方单位按官方推荐拉满后的星神 + 星轨 + 元魂效果。"""
    mode = str(stage.get("enemy_stargod_mode") or "off")
    entries, info = enemy_entries_for_unit(stage, sid, name)
    if mode != "official_max" and not entries:
        return {
            "status": info.get("status"), "starGods": [],
            "flags": {}, "chance": {}, "rates": {}, "flat": {},
            "loadout": None, "unmodeled": [],
        }
    sg = star_god_effects(entries)
    loadout = official_enemy_loadout(name, role) if mode == "official_max" else None
    chance = dict(sg.get("chance") or {})
    rates = dict(sg.get("rates") or {})
    flat: dict[str, float] = {}
    unmodeled = list(info.get("unmodeled") or [])
    if loadout:
        astro = loadout.get("astrolabe") or {}
        yh = loadout.get("yuanhun") or {}
        for src in (astro.get("chance"), yh.get("chance")):
            for k, v in (src or {}).items():
                chance[k] = round(chance.get(k, 0.0) + float(v), 6)
        for src in (astro.get("rates"), yh.get("rates")):
            for k, v in (src or {}).items():
                rates[k] = round(rates.get(k, 0.0) + float(v), 6)
        for src in (astro.get("flat"), yh.get("flat")):
            for k, v in (src or {}).items():
                flat[k] = round(flat.get(k, 0.0) + float(v), 6)
        unmodeled += list(loadout.get("unmodeled") or [])
    return {
        "status": info.get("status"), "starGods": entries,
        "flags": sg.get("flags") or {}, "chance": chance,
        "rates": rates, "flat": flat, "loadout": loadout,
        "unmodeled": list(dict.fromkeys(unmodeled)),
    }
