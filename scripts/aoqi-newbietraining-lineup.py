#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐梦之途离线阵容候选算法（只读、不连接游戏）。

基于账号拥有精灵快照与可选敌方队伍信息，按「基础战力 + 属性克制收益 -
被克制风险」对候选精灵打分，生成多套可直接写入阵型的 `ps` 候选串：

- 九宫格槽位：1..9，和游戏内百变阵一致；逐梦之途实战可用槽位为
  1/2/3/5/6/8/9（4/7 留 0）。
- 召唤搭档：可选 `--summon-pair 召唤师实例id:召唤兽实例id`（例如 42:43），
  两者都在背包时保留 6 个普通位 + 1 个召唤位；召唤师固定 2 号位、召唤兽固定 3 号位。
  快照中带 `summonerId` 的契约兽未配对时自动排除，禁止单独进入普通位。
- 多档权重：均衡 / 纯战力 / 克制优先，以及针对敌方主属性的克制补充位与替补变体，
  输出按启发式分数排序的候选列表；这只是候选排序，不保证实战必胜，也不替代本地模拟确认。

本脚本只做离线计算，不发送任何游戏写请求；结果写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
from collections import Counter
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_newbietraining_lineup", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-newbietraining-lineup.json")

# 与 sim/engine.py 的 ATTR_COUNTERS、docs/data.js 的 affinity.counters 同源。
ATTR_COUNTERS: dict[str, tuple[str, ...]] = {
    "神草": ("神水",),
    "神水": ("神火",),
    "神火": ("神草", "神灵"),
    "神灵": ("神光", "神暗"),
    "神光": ("神暗", "神幻"),
    "神暗": ("神光", "神幻"),
    "神幻": ("神火", "神灵"),
    "神无极": (),
}
ATTR_ALIASES = {
    "草": "神草",
    "水": "神水",
    "火": "神火",
    "光": "神光",
    "暗": "神暗",
    "灵": "神灵",
    "幻": "神幻",
    "无极": "神无极",
}

PROFILES: tuple[dict[str, Any], ...] = (
    {"name": "balanced", "atk_weight": 0.30, "def_weight": 0.10, "era_bonus": 0.02},
    {"name": "power", "atk_weight": 0.0, "def_weight": 0.0, "era_bonus": 0.01},
    {"name": "counter", "atk_weight": 0.50, "def_weight": 0.15, "era_bonus": 0.01},
)
PAIR_SLOT_ORDER = (5, 6, 8, 9, 1)
NORMAL_SLOT_ORDER = (5, 6, 8, 9, 1, 2)
REGULAR_SLOTS = 6


class ConfigError(RuntimeError):
    """输入参数或文件格式错误。"""


def normalize_attr(value: Any) -> str:
    text = str(value or "").strip()
    if text in ATTR_COUNTERS:
        return text
    if text in ATTR_ALIASES:
        return ATTR_ALIASES[text]
    if text.startswith("神") and text[1:] in ATTR_COUNTERS:
        return text
    return text


def elem_mult(att_attr: str, def_attr: str) -> float:
    """属性克制倍率：1.5 克制 / 0.5 被克 / 1 平；神无极不参与克制。"""
    att = normalize_attr(att_attr)
    dfn = normalize_attr(def_attr)
    if att == "神无极" or dfn == "神无极":
        return 1.0
    if dfn in ATTR_COUNTERS.get(att, ()):
        return 1.5
    if att in ATTR_COUNTERS.get(dfn, ()):
        return 0.5
    return 1.0


def era_rank(name: str) -> int:
    if "[灵初]" in name:
        return 3
    if "[神运]" in name:
        return 2
    return 1


def normalize_owned(raw: Any) -> list[dict[str, Any]]:
    """读取 aoqi-owned.json 或 pets 列表，仅保留背包内精灵并按 raceId 去重取最强实例。"""
    if isinstance(raw, dict):
        pets = raw.get("pets")
    elif isinstance(raw, list):
        pets = raw
    else:
        pets = None
    if not isinstance(pets, list):
        raise ConfigError("拥有快照缺少 pets 列表")
    best: dict[int, dict[str, Any]] = {}
    for item in pets:
        if not isinstance(item, dict):
            continue
        bag = str(item.get("bag") or "pack")
        if bag != "pack":
            continue
        try:
            pet_id = int(item.get("id") or 0)
            race_id = int(item.get("raceId") or 0)
        except (TypeError, ValueError):
            continue
        if pet_id <= 0 or race_id <= 0:
            continue
        name = str(item.get("name") or "")
        try:
            power = float(item.get("power") or 0)
        except (TypeError, ValueError):
            power = 0.0
        try:
            level = int(item.get("level") or 0)
        except (TypeError, ValueError):
            level = 0
        pet = {
            "id": pet_id,
            "raceId": race_id,
            "name": name,
            "attr": normalize_attr(item.get("attr")),
            "power": power,
            "level": level,
            "era": era_rank(name),
        }
        try:
            summoner_id = int(item.get("summonerId") or item.get("_summonerId") or 0)
        except (TypeError, ValueError):
            summoner_id = 0
        if summoner_id > 0:
            pet["summonerId"] = summoner_id
            try:
                summoner_race = int(item.get("summonerRaceId") or item.get("_summonerRaceId") or 0)
            except (TypeError, ValueError):
                summoner_race = 0
            if summoner_race > 0:
                pet["summonerRaceId"] = summoner_race
        try:
            summoned_id = int(item.get("summonedId") or item.get("_summonedId") or 0)
        except (TypeError, ValueError):
            summoned_id = 0
        if summoned_id > 0:
            pet["summonedId"] = summoned_id
        old = best.get(race_id)
        if old is None or (pet["power"], pet["level"], pet["id"]) > (old["power"], old["level"], old["id"]):
            best[race_id] = pet
    if not best:
        raise ConfigError("拥有快照中没有可用的背包精灵")
    return list(best.values())


def extract_warehouse_pets(raw: Any) -> list[dict[str, Any]]:
    """提取拥有快照中的仓库精灵（bag!=pack），用于显式披露候选池排除项。"""
    if isinstance(raw, dict):
        pets = raw.get("pets")
    elif isinstance(raw, list):
        pets = raw
    else:
        pets = None
    if not isinstance(pets, list):
        raise ConfigError("拥有快照缺少 pets 列表")
    out: list[dict[str, Any]] = []
    for item in pets:
        if not isinstance(item, dict):
            continue
        bag = str(item.get("bag") or "pack")
        if bag == "pack":
            continue
        try:
            pet_id = int(item.get("id") or 0)
            race_id = int(item.get("raceId") or 0)
        except (TypeError, ValueError):
            continue
        if pet_id <= 0 or race_id <= 0:
            continue
        out.append({
            "id": pet_id,
            "raceId": race_id,
            "name": str(item.get("name") or ""),
            "bag": bag,
            "level": int(item.get("level") or 0),
        })
    return out


def parse_summon_pair(text: str | None) -> tuple[int, int] | None:
    if not text:
        return None
    parts = [x.strip() for x in str(text).replace("#", ":").split(":")]
    if len(parts) != 2 or not all(x.isdigit() for x in parts):
        raise ConfigError("--summon-pair 格式应为 召唤师实例id:召唤兽实例id，例如 42:43")
    pair = (int(parts[0]), int(parts[1]))
    if pair[0] <= 0 or pair[1] <= 0 or pair[0] == pair[1]:
        raise ConfigError("--summon-pair 需要两个不同的正整数实例 id")
    return pair


def parse_id_list(text: str | None, flag: str = "--exclude-ids") -> set[int]:
    """解析逗号分隔的精灵实例 id 列表。"""
    out: set[int] = set()
    if not text:
        return out
    for part in str(text).replace("#", ",").split(","):
        item = part.strip()
        if not item:
            continue
        if not item.isdigit() or int(item) <= 0:
            raise ConfigError(f"{flag} 含非法实例 id：{item!r}")
        out.add(int(item))
    return out


def parse_attr_requirements(text: str | None) -> dict[str, int]:
    """解析属性人数下限，例如 ``神暗:4,神火:2``。"""
    out: dict[str, int] = {}
    if not text:
        return out
    for part in re.split(r"[,，;；#]", str(text)):
        item = part.strip()
        if not item:
            continue
        if ":" not in item:
            raise ConfigError(f"--require-attr 格式应为 属性:人数，例如 神暗:4；收到 {item!r}")
        attr_text, count_text = item.split(":", 1)
        attr = normalize_attr(attr_text)
        if attr not in ATTR_COUNTERS:
            raise ConfigError(f"--require-attr 含未知属性：{attr_text!r}")
        if not count_text.strip().isdigit() or int(count_text) <= 0:
            raise ConfigError(f"--require-attr 人数必须为正整数：{item!r}")
        out[attr] = out.get(attr, 0) + int(count_text)
    return out


def parse_enemy_team(raw: Any) -> list[dict[str, Any]]:
    """解析 ConfigurationFormationService.getFormationObjByTeamId 的返回结构或其包装文件。"""
    if isinstance(raw, dict) and "value" in raw:
        raw = raw.get("value")
    if isinstance(raw, dict) and isinstance(raw.get("pose"), list):
        pose = raw["pose"]
    elif isinstance(raw, dict) and isinstance(raw.get("enemy"), list):
        pose = raw["enemy"]
    elif isinstance(raw, list):
        pose = raw
    else:
        raise ConfigError("敌方队伍文件缺少 pose / enemy 列表")
    out: list[dict[str, Any]] = []
    for entry in pose:
        if not isinstance(entry, dict):
            continue
        pet = entry.get("pet") if isinstance(entry.get("pet"), dict) else entry
        attr = normalize_attr(pet.get("attr"))
        if not attr:
            continue
        out.append({
            "slot": int(entry.get("slot") or 0),
            "raceId": int(pet.get("raceId") or 0),
            "name": str(pet.get("name") or ""),
            "attr": attr,
            "pos": str(pet.get("pos") or ""),
        })
    return out


def score_pet(pet: dict[str, Any], enemy_attrs: list[str], profile: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    power = max(0.0, float(pet.get("power") or 0))
    era_bonus = 1.0 + float(profile.get("era_bonus") or 0) * (max(1, int(pet.get("era") or 1)) - 1) / 2.0
    if not enemy_attrs:
        return round(power * era_bonus, 2), {"base": power, "atk_mult": 1.0, "taken_mult": 1.0, "era_mult": round(era_bonus, 4)}
    atk = sum(elem_mult(str(pet.get("attr") or ""), a) for a in enemy_attrs) / len(enemy_attrs)
    taken = sum(elem_mult(a, str(pet.get("attr") or "")) for a in enemy_attrs) / len(enemy_attrs)
    factor = 1.0 + float(profile.get("atk_weight") or 0) * (atk - 1.0) + float(profile.get("def_weight") or 0) * (1.0 - taken)
    factor = max(0.35, factor)
    mult = factor * era_bonus
    return round(power * mult, 2), {
        "base": power,
        "atk_mult": round(atk, 4),
        "taken_mult": round(taken, 4),
        "factor": round(factor, 4),
        "era_mult": round(era_bonus, 4),
    }


def _sort_key(unit: dict[str, Any]) -> tuple[float, int, float, int]:
    return (float(unit.get("_score") or 0), int(unit.get("era") or 0), float(unit.get("power") or 0), -int(unit.get("id") or 0))


def _build_candidate(
    selected: list[dict[str, Any]],
    summoner: dict[str, Any] | None,
    summon: dict[str, Any] | None,
    profile_name: str,
    enemy_attrs: list[str],
) -> dict[str, Any] | None:
    regular = sorted((dict(x) for x in selected), key=_sort_key, reverse=True)
    if summoner is not None and summon is not None:
        regular = [x for x in regular if int(x["id"]) != int(summoner["id"])]
        regular.insert(0, dict(summoner))
        # 召唤师固定放到 2 号位，召唤兽固定放到 3 号位；其余普通位按分数填入。
        others = sorted(regular[1:], key=_sort_key, reverse=True)
        slots = [0] * 9
        slots[1] = int(summoner["id"])
        slots[2] = int(summon["id"])
        order = [s for s in PAIR_SLOT_ORDER if s != 2][: len(others)]
        # 如果剩余普通位不足 5 个（异常输入），按剩余槽位补齐，避免丢弃已选精灵。
        if len(others) > len(order):
            order = [s for s in (1, 5, 6, 8, 9) if s not in (2, 3)][: len(others)]
        for slot, unit in zip(order, others):
            slots[slot - 1] = int(unit["id"])
        all_units = [summoner, summon, *others]
    else:
        if len(regular) > REGULAR_SLOTS:
            regular = regular[:REGULAR_SLOTS]
        slots = [0] * 9
        for slot, unit in zip(NORMAL_SLOT_ORDER, regular):
            slots[slot - 1] = int(unit["id"])
        all_units = regular
    used = [int(x) for x in slots if int(x) > 0]
    if len(used) != len(set(used)):
        return None
    total = sum(float(u.get("_score") or 0) for u in all_units)
    placed = []
    by_id = {int(u["id"]): u for u in all_units}
    for idx, pid in enumerate(slots, start=1):
        if pid <= 0 or pid not in by_id:
            continue
        u = by_id[pid]
        placed.append({
            "slot": idx,
            "id": int(u["id"]),
            "raceId": int(u["raceId"]),
            "name": u.get("name") or "",
            "attr": u.get("attr") or "",
            "power": u.get("power") or 0,
            "score": u.get("_score") or 0,
            "era": u.get("era") or 1,
            "summon": pid == (int(summon["id"]) if summon is not None else -1),
        })
    return {
        "ps": "#".join(str(int(x)) for x in slots),
        "profile": profile_name,
        "score": round(total, 2),
        "units": placed,
        "summonPair": [int(summoner["id"]), int(summon["id"])] if summoner is not None and summon is not None else None,
        "enemyAttrs": dict(Counter(enemy_attrs)),
    }


def _select_for_profile(
    regular_pool: list[dict[str, Any]],
    slots_needed: int,
    profile: dict[str, Any],
    enemy_attrs: list[str],
    *,
    forced_id: int | None = None,
    forced_counter_attr: str | None = None,
    required_ids: set[int] | None = None,
    required_attrs: dict[str, int] | None = None,
    pre_counts: Counter | None = None,
) -> list[dict[str, Any]]:
    scored: list[dict[str, Any]] = []
    for raw in regular_pool:
        unit = dict(raw)
        sc, detail = score_pet(unit, enemy_attrs, profile)
        unit["_score"] = sc
        unit["_scoreDetail"] = detail
        scored.append(unit)
    scored.sort(key=_sort_key, reverse=True)
    selected: list[dict[str, Any]] = []

    def add(unit: dict[str, Any]) -> bool:
        if any(int(x["id"]) == int(unit["id"]) for x in selected):
            return False
        if len(selected) >= slots_needed:
            raise ConfigError("强制上阵/属性人数要求超过可用上阵位")
        selected.append(unit)
        return True

    if forced_id is not None:
        hit = next((u for u in scored if int(u["id"]) == int(forced_id)), None)
        if hit is not None:
            add(hit)
    for pid in sorted(int(x) for x in (required_ids or set())):
        hit = next((u for u in scored if int(u["id"]) == pid), None)
        if hit is None:
            raise ConfigError(f"--include-ids 的实例 {pid} 不在当前可上阵普通位中")
        add(hit)
    counts = Counter(pre_counts or {})
    for unit in selected:
        counts[str(unit.get("attr") or "")] += 1
    for attr, need in sorted((required_attrs or {}).items()):
        while counts.get(attr, 0) < int(need):
            hit = next(
                (u for u in scored if u.get("attr") == attr and all(int(u["id"]) != int(x["id"]) for x in selected)),
                None,
            )
            if hit is None:
                raise ConfigError(f"--require-attr {attr}:{need} 当前阵容无法满足")
            add(hit)
            counts[attr] += 1
    if forced_counter_attr:
        hit = next((u for u in scored if u.get("attr") == forced_counter_attr and all(int(u["id"]) != int(x["id"]) for x in selected)), None)
        if hit is not None and len(selected) < slots_needed:
            add(hit)
    for unit in scored:
        if len(selected) >= slots_needed:
            break
        if any(int(x["id"]) == int(unit["id"]) for x in selected):
            continue
        selected.append(unit)
    return selected[:slots_needed]


def rank_lineup_candidates(
    owned: list[dict[str, Any]],
    enemy_units: list[dict[str, Any]] | None = None,
    *,
    summon_pair: tuple[int, int] | None = None,
    exclude_ids: set[int] | list[int] | None = None,
    include_ids: set[int] | list[int] | None = None,
    require_attrs: dict[str, int] | None = None,
    limit: int = 6,
    warehouse_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
    """生成按启发式分数排序、去重后的阵型候选（ps 字符串）。

    ``include_ids`` 强制指定实例进入普通位（用于依赖特定机制的低战力精灵）；
    ``require_attrs`` 约束上阵精灵的属性人数下限（例如 ``{"神暗": 4}``），
    不满足时抛出 ConfigError，不静默退化。
    """
    if not owned:
        raise ConfigError("没有可用的拥有精灵")
    if limit <= 0:
        raise ConfigError("limit 必须为正整数")
    enemy_attrs = [normalize_attr(u.get("attr")) for u in (enemy_units or []) if normalize_attr(u.get("attr"))]
    by_id = {int(u["id"]): u for u in owned}
    excluded = {int(x) for x in (exclude_ids or [])}
    if any(x <= 0 for x in excluded):
        raise ConfigError("exclude_ids 必须为正整数实例 id")
    forced_include = {int(x) for x in (include_ids or [])}
    if any(x <= 0 for x in forced_include):
        raise ConfigError("include_ids 必须为正整数实例 id")
    missing_include = sorted(x for x in forced_include if x not in by_id)
    if missing_include:
        in_warehouse = sorted(set(missing_include) & set(warehouse_ids or ()))
        if in_warehouse:
            raise ConfigError(
                f"--include-ids 的实例在仓库（bag=vip），需先在游戏内取回背包并重新扫描候选池：{in_warehouse}；"
                "仓库精灵已拥有，不是未拥有或不能用"
            )
        raise ConfigError(
            f"--include-ids 的实例不在当前拥有快照的背包精灵中（可能未拥有或仅仓库有）：{missing_include}"
        )
    if forced_include & excluded:
        raise ConfigError("--include-ids 与 --exclude-ids 冲突")
    attr_req = {normalize_attr(k): int(v) for k, v in (require_attrs or {}).items()}
    if any(v <= 0 for v in attr_req.values()):
        raise ConfigError("--require-attr 人数必须为正整数")
    contract_ids = {
        int(u["id"]) for u in owned
        if int(u.get("summonerId") or 0) > 0
    }
    summoner = summon = None
    pair_valid = False
    if summon_pair:
        s0, s1 = int(summon_pair[0]), int(summon_pair[1])
        if s0 <= 0 or s1 <= 0 or s0 == s1:
            raise ConfigError("--summon-pair 需要两个不同的正整数实例 id")
        if s0 not in by_id or s1 not in by_id:
            wh = sorted({s0, s1} & set(warehouse_ids or ()))
            suffix = "；其中在仓库的实例需先取回背包并重新扫描" if wh else ""
            raise ConfigError(
                f"--summon-pair {s0}:{s1} 的召唤师或召唤兽不在当前拥有快照的背包精灵中，禁止只取其一上阵{suffix}"
            )
        if {s0, s1} & excluded:
            raise ConfigError("--summon-pair 与 --exclude-ids 冲突")
        linked = int(by_id[s1].get("summonerId") or 0)
        if linked > 0 and linked != s0:
            raise ConfigError(
                f"--summon-pair {s0}:{s1} 与账号快照不一致：实例 {s1} 的召唤师是 {linked}"
            )
        summoner = dict(by_id[s0])
        summon = dict(by_id[s1])
        pair_valid = True
    pair_ids = {int(summoner["id"]), int(summon["id"])} if pair_valid else set()
    # 未显式配成召唤搭档的契约兽一律不得进入普通位，避免单独上阵被服务端清空。
    auto_excluded = set(contract_ids) - pair_ids
    regular_pool = [
        u for u in owned
        if int(u["id"]) not in pair_ids
        and int(u["id"]) not in excluded
        and int(u["id"]) not in auto_excluded
    ]
    slots_needed = REGULAR_SLOTS - (1 if pair_valid else 0)
    max_slots = slots_needed + (2 if pair_valid else 0)
    required_regular_ids = {x for x in forced_include if x not in pair_ids}
    if len(required_regular_ids) > slots_needed:
        raise ConfigError("--include-ids 数量超过可上阵普通位")
    if sum(attr_req.values()) > max_slots:
        raise ConfigError("--require-attr 属性人数合计超过可上阵人数")
    deployable = ([summoner, summon] if pair_valid else []) + regular_pool
    available_attrs = Counter(str(u.get("attr") or "") for u in deployable)
    for attr, need in attr_req.items():
        if available_attrs.get(attr, 0) < need:
            raise ConfigError(f"--require-attr {attr}:{need} 当前背包可上阵精灵只有 {available_attrs.get(attr, 0)} 只")
    pair_attr_counts = Counter(
        str(u.get("attr") or "") for u in ([summoner, summon] if pair_valid else [])
    )
    if not pair_valid and (forced_include & contract_ids):
        bad = sorted(forced_include & contract_ids)
        raise ConfigError(
            f"--include-ids 命中了契约兽 {bad}；契约兽不能单独上阵，必须用 --summon-pair 召唤师:契约兽 一起上阵"
        )
    dominant_attr = None
    if enemy_attrs:
        attr, cnt = Counter(enemy_attrs).most_common(1)[0]
        if cnt >= max(2, len(enemy_attrs) // 2):
            dominant_attr = attr
    counter_attr_for_dom = None
    if dominant_attr:
        candidates_attr = [a for a, cs in ATTR_COUNTERS.items() if dominant_attr in cs]
        if candidates_attr:
            # 若多个属性都能克制，按可上阵精灵的克制覆盖数量选最合适的一个。
            counter_attr_for_dom = max(
                candidates_attr,
                key=lambda a: (sum(1 for p in regular_pool if p.get("attr") == a), -candidates_attr.index(a)),
            )

    raw_candidates: list[dict[str, Any]] = []
    # 1) 三个权重档位
    for profile in PROFILES:
        selected = _select_for_profile(
            regular_pool,
            slots_needed,
            profile,
            enemy_attrs,
            forced_id=None,
            required_ids=required_regular_ids,
            required_attrs=attr_req,
            pre_counts=pair_attr_counts,
        )
        cand = _build_candidate(
            selected,
            summoner if pair_valid else None,
            summon if pair_valid else None,
            str(profile["name"]),
            enemy_attrs,
        )
        if cand:
            raw_candidates.append(cand)
    # 2) 敌方主属性克制补充位
    if counter_attr_for_dom:
        profile = dict(PROFILES[2])
        selected = _select_for_profile(
            regular_pool,
            slots_needed,
            profile,
            enemy_attrs,
            forced_id=None,
            forced_counter_attr=counter_attr_for_dom,
            required_ids=required_regular_ids,
            required_attrs=attr_req,
            pre_counts=pair_attr_counts,
        )
        cand = _build_candidate(
            selected,
            summoner if pair_valid else None,
            summon if pair_valid else None,
            f"counter-lock-{counter_attr_for_dom}",
            enemy_attrs,
        )
        if cand:
            raw_candidates.append(cand)
    # 3) 在均衡阵容基础上逐个替换最低分普通位，生成替补变体
    if raw_candidates and limit > len(raw_candidates) and not forced_include and not attr_req:
        base_profile = PROFILES[0]
        base_selected = _select_for_profile(
            regular_pool,
            slots_needed,
            base_profile,
            enemy_attrs,
            forced_id=None,
        )
        scored_pool = []
        for raw in regular_pool:
            unit = dict(raw)
            unit["_score"], unit["_scoreDetail"] = score_pet(unit, enemy_attrs, base_profile)
            scored_pool.append(unit)
        scored_pool.sort(key=_sort_key, reverse=True)
        base_ids = {int(u["id"]) for u in base_selected}
        outsiders = [u for u in scored_pool if int(u["id"]) not in base_ids]
        swappable = sorted(
            [u for u in base_selected if summoner is None or int(u["id"]) != int(summoner["id"])],
            key=_sort_key,
        )
        for out_unit in outsiders:
            if len(raw_candidates) >= limit:
                break
            for victim in swappable:
                alt = [u for u in base_selected if int(u["id"]) != int(victim["id"])] + [out_unit]
                cand = _build_candidate(
                    alt,
                    summoner if pair_valid else None,
                    summon if pair_valid else None,
                    f"swap-{int(victim['id'])}-{int(out_unit['id'])}",
                    enemy_attrs,
                )
                if cand:
                    raw_candidates.append(cand)
                    break
    # 去重并按启发式分数排序
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for cand in raw_candidates:
        if cand["ps"] in seen:
            continue
        seen.add(cand["ps"])
        unique.append(cand)
    unique.sort(key=lambda c: (float(c.get("score") or 0), len(c.get("units") or [])), reverse=True)
    for idx, cand in enumerate(unique[:limit], start=1):
        cand["rank"] = idx
    return unique[:limit]


def load_owned_file(path: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as e:
        raise ConfigError(f"读取拥有快照失败：{e}") from e
    except json.JSONDecodeError as e:
        raise ConfigError(f"拥有快照不是合法 JSON：{e}") from e
    return normalize_owned(raw), extract_warehouse_pets(raw)


def load_enemy_file(path: str) -> list[dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as e:
        raise ConfigError(f"读取敌方队伍失败：{e}") from e
    except json.JSONDecodeError as e:
        raise ConfigError(f"敌方队伍不是合法 JSON：{e}") from e
    return parse_enemy_team(raw)


def build_plan(
    owned: list[dict[str, Any]],
    enemy_units: list[dict[str, Any]] | None = None,
    *,
    summon_pair: tuple[int, int] | None = None,
    exclude_ids: set[int] | list[int] | None = None,
    include_ids: set[int] | list[int] | None = None,
    require_attrs: dict[str, int] | None = None,
    limit: int = 6,
    warehouse_pets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    warehouse_rows = [p for p in (warehouse_pets or []) if isinstance(p, dict)]
    warehouse_ids = {int(p.get("id") or 0) for p in warehouse_rows if int(p.get("id") or 0) > 0}
    cands = rank_lineup_candidates(
        owned, enemy_units, summon_pair=summon_pair, exclude_ids=exclude_ids,
        include_ids=include_ids, require_attrs=require_attrs, limit=limit,
        warehouse_ids=warehouse_ids,
    )
    excluded = sorted({int(x) for x in (exclude_ids or [])})
    included = sorted({int(x) for x in (include_ids or [])})
    attr_req = {normalize_attr(k): int(v) for k, v in (require_attrs or {}).items()}
    return {
        "schema": "aoqi-newbietraining-lineup/1",
        "generatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ownedCount": len(owned),
        "enemyCount": len(enemy_units or []),
        "enemyAttrs": dict(Counter(normalize_attr(u.get("attr")) for u in (enemy_units or []) if normalize_attr(u.get("attr")))),
        "summonPair": list(summon_pair) if summon_pair else None,
        "excludeIds": excluded,
        "includeIds": included,
        "requireAttrs": attr_req,
        "warehouseExcludedCount": len(warehouse_rows),
        "warehouseExcluded": {
            "count": len(warehouse_rows),
            "raceIds": sorted({int(p["raceId"]) for p in warehouse_rows if p.get("raceId")}),
            "note": "仓库精灵已拥有，取回背包并重新扫描后可进入候选池；不是未拥有或不能用。",
        },
        "candidates": cands,
        "note": "离线启发式候选排序，不保证实战必胜；未发送任何游戏写请求。",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="逐梦之途离线阵容候选算法（只读，不连接游戏）")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help="aoqi-owned.json 路径（仓库外）")
    ap.add_argument("--enemy-team", help="可选：ConfigurationFormationService.getFormationObjByTeamId 的 JSON 输出")
    ap.add_argument("--summon-pair", help="可选：召唤师实例id:召唤兽实例id，例如 42:43；两者都在背包时启用 7 人阵，缺一即报错；未配对契约兽自动排除")
    ap.add_argument("--exclude-ids", help="可选：逗号分隔的实例 id，从普通位排除（例如召唤兽 43 需由 --summon-pair 携带，不能单独上阵）")
    ap.add_argument("--include-ids", help="可选：必须上阵的实例 id（逗号分隔，用于依赖特定机制的低战力精灵）；缺失或与排除冲突直接报错")
    ap.add_argument("--require-attr", help="可选：属性人数下限，如 神暗:4 或 神暗:4,神火:2；不满足直接报错")
    ap.add_argument("--limit", type=int, default=6, help="最多输出候选数（默认 6）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="候选计划输出路径（默认仓库外 aoqi-newbietraining-lineup.json）")
    args = ap.parse_args(argv)
    try:
        owned, warehouse_pets = load_owned_file(args.owned)
        enemy = load_enemy_file(args.enemy_team) if args.enemy_team else []
        pair = parse_summon_pair(args.summon_pair)
        excluded = parse_id_list(args.exclude_ids)
        included = parse_id_list(args.include_ids, flag="--include-ids")
        require_attrs = parse_attr_requirements(args.require_attr)
        plan = build_plan(
            owned, enemy, summon_pair=pair, exclude_ids=excluded,
            include_ids=included, require_attrs=require_attrs, limit=args.limit,
            warehouse_pets=warehouse_pets,
        )
    except ConfigError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    try:
        parent = os.path.dirname(out_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        WRITE_UTILS.atomic_write_json(out_path, plan, indent=2)
    except OSError as e:
        print(f"错误：写入输出失败：{e}", file=sys.stderr)
        return 1
    print(json.dumps({
        "out": out_path,
        "ownedCount": plan["ownedCount"],
        "enemyCount": plan["enemyCount"],
        "candidateCount": len(plan["candidates"]),
        "top": plan["candidates"][0]["ps"] if plan["candidates"] else None,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
