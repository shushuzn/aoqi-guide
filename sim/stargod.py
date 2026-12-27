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


# ---------------------------------------------------------------------------
# 星神槽位重分配（把星神配置作为布阵搜索变量）
# ---------------------------------------------------------------------------
STARGOD_SEARCH_UNMODELED = (
    "仅重分配非万变星神槽位；万变槽固定，不参与交换。",
    "只按官方等级表模拟星神的面板外效果（开局气势/概率属性）；"
    "六维属性率已锁定在账号实际面板 panels.json 中，随拆卸产生的面板变化未建模。",
    "未纳入职业限制（starGodType.limitJobExclusion/limitJobNoAddZdl）与专用星神背包限制；"
    "应用到游戏前必须按实际装备规则逐槽核对。",
)


def _copy_signature(entry: dict) -> tuple:
    """星神副本在模拟中的等价签名：同名同等级同类型视为完全等价。"""
    try:
        lvl = int(entry.get("level") or 0)
    except (TypeError, ValueError):
        lvl = 0
    try:
        typ = int(entry.get("starGodType") or 0)
    except (TypeError, ValueError):
        typ = 0
    return (str(entry.get("name") or "").strip(), lvl, typ)


def star_god_has_modeled_effect(entry: dict) -> bool:
    """该星神在引擎中是否有已建模的面板外效果（开局气势或概率属性）。"""
    if not isinstance(entry, dict):
        return False
    eff = star_god_entry_effect(entry.get("name"), entry.get("level"))
    return bool(eff.get("flags") or eff.get("chance"))


def _copy_effect_key(entry: dict) -> tuple:
    """只按引擎实际读取的 flags/chance 给副本归类（忽略仅影响面板的属性率）。"""
    if not isinstance(entry, dict):
        return ((), ())
    eff = star_god_entry_effect(entry.get("name"), entry.get("level"))
    return (tuple(sorted((eff.get("flags") or {}).items())),
            tuple(sorted((eff.get("chance") or {}).items())))


def build_stargod_space(own_stargod: dict | None) -> dict:
    """把账号星神配置整理成可重分配的副本池与槽位。

    - 每个非万变（changeable=False）的已装备星神是一份独立副本；
    - 万变槽（changeable=True）固定留在原精灵，不参与交换；
    - 候选池包含所有传入 sid 的副本（可取仓库/未上阵精灵身上的副本）。
    """
    own = own_stargod or {}
    copies: dict[str, dict] = {}
    slots: list[dict] = []
    fixed: dict[str, list[dict]] = {}
    for sid in sorted(own, key=str):
        entries = own.get(sid) or []
        if not isinstance(entries, list):
            continue
        sid_s = str(sid)
        for pos, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            try:
                idx = int(raw.get("index")) if raw.get("index") is not None else pos
            except (TypeError, ValueError):
                idx = pos
            entry = dict(raw)
            entry["index"] = idx
            entry["ownerSid"] = sid_s
            entry["ownerSlot"] = idx
            if entry.get("changeable"):
                entry["copyId"] = f"{sid_s}#{idx}#fixed"
                fixed.setdefault(sid_s, []).append(entry)
                continue
            base = f"{sid_s}#{idx}"
            cid = base
            n = 2
            while cid in copies:
                cid = f"{base}~{n}"
                n += 1
            entry["copyId"] = cid
            copies[cid] = entry
            slots.append({"sid": sid_s, "index": idx, "slotKey": cid})
    slot_by_key = {s["slotKey"]: s for s in slots}
    initial_plan = tuple(sorted((s["slotKey"], s["slotKey"]) for s in slots))
    return {
        "copies": copies,
        "slots": slots,
        "slotByKey": slot_by_key,
        "fixed": fixed,
        "initialPlan": initial_plan,
    }


def stargod_plan_for_lineup(space: dict, lineup_sids) -> tuple:
    """生成某套上阵精灵的初始星神方案：各精灵保留自己原有的非万变星神。"""
    sids = {str(s) for s in lineup_sids}
    pairs = [(s["slotKey"], s["slotKey"]) for s in space.get("slots") or []
             if s["sid"] in sids]
    return tuple(sorted(pairs))


def valid_stargod_plan(space: dict, plan) -> bool:
    """校验分配方案：副本不重复、目标槽存在、同一精灵非万变槽不出现同类星神。"""
    copies = space.get("copies") or {}
    slot_by_key = space.get("slotByKey") or {}
    used = set()
    types_by_sid: dict[str, set] = {}
    seen_slots = set()
    for slot_key, copy_id in plan:
        if slot_key in seen_slots:
            return False
        seen_slots.add(slot_key)
        slot = slot_by_key.get(slot_key)
        copy = copies.get(copy_id)
        if slot is None or copy is None or copy_id in used:
            return False
        used.add(copy_id)
        sid = slot["sid"]
        typ = copy.get("starGodType")
        try:
            typ_i = int(typ or 0)
        except (TypeError, ValueError):
            typ_i = 0
        if typ_i > 0:
            key = ("type", typ_i)
        else:
            key = ("def", str(copy.get("defineId") or copy.get("name") or ""))
        bucket = types_by_sid.setdefault(sid, set())
        if key in bucket:
            return False
        bucket.add(key)
    return True


def stargod_plan_signature(space: dict, plan, sids=None) -> tuple:
    """用于评估缓存的等价签名：按每只精灵最终生效的 flags/chance 归类。"""
    mapping = stargod_for_plan(space, plan, sids=sids)
    if sids is not None:
        sid_list = sorted({str(s) for s in sids})
    else:
        sid_list = sorted(mapping, key=str)
    out = []
    for sid in sid_list:
        eff = star_god_effects(mapping.get(sid) or [])
        out.append((
            sid,
            tuple(sorted((eff.get("flags") or {}).items())),
            tuple(sorted((eff.get("chance") or {}).items())),
        ))
    return tuple(out)


def stargod_for_plan(space: dict, plan, sids=None) -> dict:
    """按分配方案生成 Battle 可用的 ``own_stargod`` 映射。"""
    sids_set = {str(s) for s in sids} if sids is not None else None
    out: dict[str, list[dict]] = {}
    # 万变槽固定保留
    for sid, entries in (space.get("fixed") or {}).items():
        if sids_set is not None and sid not in sids_set:
            continue
        out.setdefault(sid, []).extend(dict(e) for e in entries)
    copies = space.get("copies") or {}
    slot_by_key = space.get("slotByKey") or {}
    for slot_key, copy_id in plan:
        slot = slot_by_key.get(slot_key)
        copy = copies.get(copy_id)
        if slot is None or copy is None:
            continue
        sid = slot["sid"]
        if sids_set is not None and sid not in sids_set:
            continue
        entry = {k: v for k, v in copy.items()
                 if k not in ("copyId", "ownerSid", "ownerSlot")}
        entry["index"] = slot["index"]
        entry["sourceSid"] = copy.get("ownerSid")
        entry["sourceSlot"] = copy.get("ownerSlot")
        entry["changeable"] = False
        out.setdefault(sid, []).append(entry)
    for sid in out:
        out[sid].sort(key=lambda e: int(e.get("index") or 0))
    return out


def stargod_plan_neighbors(space: dict, plan, include_replacements: bool = True) -> list[tuple]:
    """星神分配邻居：跨精灵交换两个槽位 + 用未占用且有效果的星神副本替换一个槽位。"""
    plan = tuple(sorted(plan))
    cur = dict(plan)
    keys = [k for k, _ in plan]
    slot_by_key = space.get("slotByKey") or {}
    copies = space.get("copies") or {}
    used = {cid for _, cid in plan}
    out: list[tuple] = []
    seen: set[tuple] = set()

    def accept(np: dict) -> None:
        t = tuple(sorted(np.items()))
        if t in seen:
            return
        if valid_stargod_plan(space, t):
            seen.add(t)
            out.append(t)

    # 跨精灵槽位交换（同精灵内交换不改变效果，跳过）
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            ki, kj = keys[i], keys[j]
            si = slot_by_key.get(ki, {}).get("sid")
            sj = slot_by_key.get(kj, {}).get("sid")
            if si == sj or cur[ki] == cur[kj]:
                continue
            if _copy_effect_key(copies.get(cur[ki]) or {}) == _copy_effect_key(copies.get(cur[kj]) or {}):
                continue
            np = dict(cur)
            np[ki], np[kj] = cur[kj], cur[ki]
            accept(np)

    if include_replacements:
        # 按「建模效果 + 星神类型」取一个未占用代表，避免同效果副本重复评估
        sig_reps: dict[tuple, str] = {}
        for cid in sorted(copies):
            if cid in used:
                continue
            copy = copies[cid]
            if not star_god_has_modeled_effect(copy):
                continue
            sig = (_copy_effect_key(copy), _copy_signature(copy)[2])
            if sig not in sig_reps:
                sig_reps[sig] = cid
        for k in keys:
            cur_cid = cur.get(k)
            cur_copy = copies.get(cur_cid) or {}
            cur_sig = (_copy_effect_key(cur_copy), _copy_signature(cur_copy)[2])
            for sig, cid in sorted(sig_reps.items(), key=lambda kv: str(kv[0])):
                if sig == cur_sig:
                    continue
                np = dict(cur)
                np[k] = cid
                accept(np)
    return out


def stargod_plan_audit(space: dict, plan) -> dict:
    """把分配方案整理成可审计结构（含来源与移动数量）。"""
    copies = space.get("copies") or {}
    slot_by_key = space.get("slotByKey") or {}
    slots = []
    moved = 0
    for slot_key, copy_id in sorted(plan):
        slot = slot_by_key.get(slot_key) or {}
        copy = copies.get(copy_id) or {}
        is_moved = slot_key != copy_id
        if is_moved:
            moved += 1
        slots.append({
            "sid": slot.get("sid"),
            "slot": slot.get("index"),
            "copyId": copy_id,
            "defineId": copy.get("defineId"),
            "name": copy.get("name"),
            "level": copy.get("level"),
            "quality": copy.get("quality"),
            "starGodType": copy.get("starGodType"),
            "sourceSid": copy.get("ownerSid"),
            "sourceSlot": copy.get("ownerSlot"),
            "moved": is_moved,
            "modeled": star_god_has_modeled_effect(copy),
        })
    fixed = []
    for sid, entries in sorted((space.get("fixed") or {}).items()):
        for e in entries:
            fixed.append({
                "sid": sid, "slot": e.get("index"), "defineId": e.get("defineId"),
                "name": e.get("name"), "level": e.get("level"),
                "changeable": True, "locked": True,
            })
    return {
        "slots": slots,
        "fixedChangeable": fixed,
        "movedCount": moved,
        "assignedCount": len(slots),
        "supplyCopyCount": len(copies),
        "unassignedCopyCount": max(0, len(copies) - len({cid for _, cid in plan})),
        "unmodeled": list(STARGOD_SEARCH_UNMODELED),
    }


def summarize_stargod_space(space: dict) -> dict:
    """星神搜索空间统计，写入输出 meta。"""
    copies = space.get("copies") or {}
    return {
        "slotCount": len(space.get("slots") or []),
        "copyCount": len(copies),
        "effectfulCopyCount": sum(1 for c in copies.values() if star_god_has_modeled_effect(c)),
        "fixedChangeableCount": sum(len(v) for v in (space.get("fixed") or {}).values()),
        "unmodeled": list(STARGOD_SEARCH_UNMODELED),
    }
