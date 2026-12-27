#!/usr/bin/env python3
"""星轨（天迹星轮）与元魂等阶配置的输出整理。

口径：
- 六维属性（生命/双攻/双防/速度）已由实际面板承载，不在这里重复加；
- 选中星迹与元魂等阶带来的面板外概率属性（暴击/防暴/命中/闪避/破击/格挡）
  汇总在 ``effects.json`` 的 ``chance`` 中，由引擎挂到单位上；
- 求解结果输出本次模拟采用的星轨配置（选中星迹）与元魂等阶，便于复现。
"""
from __future__ import annotations


def astrolabe_config(entry: dict | None) -> dict:
    """整理一只精灵的星轨配置（选中星迹、突破状态与面板外概率属性）。"""
    if not isinstance(entry, dict):
        return {"breakthrough": None, "twinkleCount": 0, "selected": [], "chance": {}}
    selected = []
    for t in entry.get("selected") or []:
        if not isinstance(t, dict):
            continue
        selected.append({
            "defineId": t.get("defineId"),
            "name": t.get("name"),
            "exclusive": bool(t.get("exclusive", False)),
            "basicBuff": t.get("basicBuff") or "",
            "twinkleBuff": t.get("twinkleBuff") or "",
            "twinkleProps": t.get("twinkleProps") or "",
            "chance": dict(t.get("chance") or {}),
            "modeled": list(t.get("modeled") or []),
            "unmodeled": list(t.get("unmodeled") or []),
        })
    return {
        "breakthrough": entry.get("breakthrough"),
        "twinkleCount": entry.get("twinkleCount", len(selected)),
        "selected": selected,
        "chance": dict(entry.get("chance") or {}),
    }


def lineup_astrolabe_config(lineup: list[tuple[int, str]], own_astrolabe: dict | None) -> list[dict]:
    """按布阵输出每只上场精灵的星轨配置（未提供星轨文件时返回空配置）。"""
    own_astrolabe = own_astrolabe or {}
    out = []
    for cell, sid in sorted(lineup):
        out.append({"cell": int(cell), "sid": str(sid),
                    **astrolabe_config(own_astrolabe.get(str(sid)))})
    return out


def yuanhun_config(entry: dict | None) -> dict:
    """整理一只精灵的元魂等阶配置（各槽职业、等阶、面板外概率属性）。"""
    if not isinstance(entry, dict):
        return {"slots": [], "chance": {}}
    slots = []
    for sl in entry.get("slots") or []:
        if not isinstance(sl, dict):
            continue
        slots.append({
            "jobId": sl.get("jobId"),
            "jobName": sl.get("jobName") or "",
            "jobLevel": sl.get("jobLevel"),
            "levelName": sl.get("levelName") or "",
            "effectDesc": sl.get("effectDesc") or "",
            "chance": dict(sl.get("chance") or {}),
            "modeled": list(sl.get("modeled") or []),
            "unmodeled": list(sl.get("unmodeled") or []),
        })
    return {"slots": slots, "chance": dict(entry.get("chance") or {})}


def lineup_yuanhun_config(lineup: list[tuple[int, str]], own_yuanhun: dict | None) -> list[dict]:
    """按布阵输出每只上场精灵的元魂等阶配置（未提供元魂文件时返回空配置）。"""
    own_yuanhun = own_yuanhun or {}
    out = []
    for cell, sid in sorted(lineup):
        out.append({"cell": int(cell), "sid": str(sid),
                    **yuanhun_config(own_yuanhun.get(str(sid)))})
    return out


# ---------------------------------------------------------------------------
# 星轨闪耀选择搜索：把各链已点亮资深星迹的「选中/未选中」做成搜索变量
# ---------------------------------------------------------------------------
import copy  # noqa: E402
import itertools  # noqa: E402

ASTROLABE_SEARCH_UNMODELED = (
    "星轨候选集仅来自 profile astrolabe.json.candidates（每条链已点亮的资深星迹）；未点亮或未导出的星迹不可选",
    "星轨选择只重算面板外概率属性 chance；星迹文本里的非概率效果与六维属性仍以实际面板为准，不重复叠加",
    "元魂等阶/专属当前为固定输入：jobId/jobLevel 绑定账号与精灵，不模拟跨精灵重分配；其 chance/mods 保留在 effects 中",
    "搜索评估按星轨 chance 签名缓存：不同星迹组合若 chance 合计相同，在战斗模拟中视为等价",
)


def _candidate_key(item: dict) -> str | None:
    ci = item.get("chainIndex")
    si = item.get("slotIndex")
    did = item.get("defineId")
    if ci is None or si is None or did is None:
        return None
    try:
        return f"{int(ci)}:{int(si)}:{int(did)}"
    except (TypeError, ValueError):
        return None


def _normalize_candidate(item: dict) -> dict:
    return {
        "key": _candidate_key(item) or "",
        "defineId": item.get("defineId"),
        "chainIndex": item.get("chainIndex"),
        "slotIndex": item.get("slotIndex"),
        "name": item.get("name") or "",
        "exclusive": bool(item.get("exclusive", False)),
        "basicBuff": item.get("basicBuff") or "",
        "twinkleBuff": item.get("twinkleBuff") or "",
        "twinkleProps": item.get("twinkleProps") or "",
        "chance": {k: round(float(v), 6) for k, v in (item.get("chance") or {}).items()},
        "modeled": list(item.get("modeled") or []),
        "unmodeled": list(item.get("unmodeled") or []),
    }


def build_astrolabe_space(own_astrolabe: dict | None) -> dict:
    """把 astrolabe.json 转成按 sid 的星轨候选空间。

    - 有 ``candidates`` 字段（新 profile）时，候选集为已点亮资深星迹全集，可搜索；
    - 旧 profile 没有 ``candidates`` 时退化为仅当前 ``selected``，不制造不存在的候选；
    - 每条精灵最多选 ``maxTwinkleCount`` 条链，且链不重复。
    """
    sids: dict[str, dict] = {}
    for raw_sid, entry in (own_astrolabe or {}).items():
        sid = str(raw_sid)
        if not isinstance(entry, dict):
            continue
        has_candidates = isinstance(entry.get("candidates"), list)
        raw_candidates = entry.get("candidates") if has_candidates else (entry.get("selected") or [])
        options: dict[str, dict] = {}
        for item in raw_candidates:
            if not isinstance(item, dict):
                continue
            key = _candidate_key(item)
            if not key:
                continue
            # 候选必须是已点亮星迹；旧 profile 的 selected 没有 isLighted 字段，按当前已选中保留
            if item.get("isLighted") is False:
                continue
            cand = _normalize_candidate(item)
            cand["key"] = key
            options[key] = cand

        selected_keys = []
        for item in entry.get("selected") or []:
            if not isinstance(item, dict):
                continue
            key = _candidate_key(item)
            if key is None:
                did = item.get("defineId")
                matches = [k for k, c in options.items() if c.get("defineId") == did]
                key = matches[0] if len(matches) == 1 else None
            if key is None:
                continue
            if key not in options:
                cand = _normalize_candidate(item)
                cand["key"] = key
                options[key] = cand
            selected_keys.append(key)
        selected_keys = sorted(set(selected_keys))

        max_twinkle = entry.get("maxTwinkleCount")
        if max_twinkle is None:
            max_twinkle = len(options) if options else 0
        try:
            max_count = max(0, int(max_twinkle))
        except (TypeError, ValueError):
            max_count = 0
        searchable = bool(has_candidates and options and max_count > 0)
        sids[sid] = {
            "options": options,
            "selected": selected_keys,
            "maxCount": max_count,
            "searchable": searchable,
            "hasCandidates": has_candidates,
            "base": {
                "raw": entry.get("raw") or "",
                "breakthrough": entry.get("breakthrough"),
                "canBreakthrough": entry.get("canBreakthrough"),
                "maxTwinkleCount": entry.get("maxTwinkleCount"),
            },
        }
    return {"sids": sids}


def summarize_astrolabe_space(space: dict | None) -> dict:
    space = space or {}
    sids = space.get("sids") or {}
    searchable = [sid for sid, ent in sids.items() if ent.get("searchable")]
    return {
        "pets": len(sids),
        "petsWithCandidates": sum(1 for ent in sids.values() if ent.get("hasCandidates")),
        "searchablePets": len(searchable),
        "candidateTraceCount": sum(len(ent.get("options") or {}) for ent in sids.values()),
        "selectedTraceCount": sum(len(ent.get("selected") or []) for ent in sids.values()),
        "unmodeled": list(ASTROLABE_SEARCH_UNMODELED),
    }


def astrolabe_plan_for_lineup(space: dict, lineup_sids) -> dict[str, list[str]]:
    """按上阵 sid 取当前星轨选择作为初始方案。"""
    plan: dict[str, list[str]] = {}
    for sid in sorted({str(s) for s in lineup_sids}):
        ent = (space.get("sids") or {}).get(sid)
        if ent is not None:
            plan[sid] = list(ent.get("selected") or [])
    return plan


def valid_astrolabe_plan(space: dict, plan) -> bool:
    if not isinstance(plan, dict):
        return False
    sids = space.get("sids") or {}
    for raw_sid, keys in plan.items():
        sid = str(raw_sid)
        ent = sids.get(sid)
        if ent is None:
            return False
        if not isinstance(keys, (list, tuple)):
            return False
        if len(set(keys)) != len(keys):
            return False
        if len(keys) > int(ent.get("maxCount") or 0):
            return False
        options = ent.get("options") or {}
        for key in keys:
            if str(key) not in options:
                return False
    return True


def _plan_astrolabe_chance(space: dict, sid: str, keys) -> dict[str, float]:
    ent = (space.get("sids") or {}).get(sid) or {}
    options = ent.get("options") or {}
    chance: dict[str, float] = {}
    for key in keys or []:
        cand = options.get(str(key)) or {}
        for k, v in (cand.get("chance") or {}).items():
            chance[k] = round(chance.get(k, 0.0) + float(v), 6)
    return chance


def astrolabe_for_plan(space: dict, plan, sids=None) -> dict[str, dict]:
    """按方案生成 astrolabe.json 形态的映射，供结果展示与确认输出。"""
    out: dict[str, dict] = {}
    target_sids = sorted({str(s) for s in sids}) if sids is not None else sorted(
        {str(s) for s in (plan or {})})
    for sid in target_sids:
        ent = (space.get("sids") or {}).get(sid)
        if ent is None:
            continue
        keys = [str(k) for k in (plan.get(sid) or [])]
        options = ent.get("options") or {}
        selected = []
        for key in keys:
            cand = options.get(key)
            if not cand:
                continue
            selected.append({
                "defineId": cand.get("defineId"),
                "chainIndex": cand.get("chainIndex"),
                "slotIndex": cand.get("slotIndex"),
                "name": cand.get("name") or "",
                "exclusive": bool(cand.get("exclusive", False)),
                "basicBuff": cand.get("basicBuff") or "",
                "twinkleBuff": cand.get("twinkleBuff") or "",
                "twinkleProps": cand.get("twinkleProps") or "",
                "chance": dict(cand.get("chance") or {}),
                "modeled": list(cand.get("modeled") or []),
                "unmodeled": list(cand.get("unmodeled") or []),
            })
        base = ent.get("base") or {}
        out[sid] = {
            "raw": base.get("raw") or "",
            "breakthrough": base.get("breakthrough"),
            "canBreakthrough": base.get("canBreakthrough"),
            "maxTwinkleCount": base.get("maxTwinkleCount"),
            "twinkleCount": len(selected),
            "selected": selected,
            "chance": _plan_astrolabe_chance(space, sid, keys),
        }
    return out


def astrolabe_plan_audit(space: dict, plan, initial_plan=None, sids=None) -> dict:
    target_sids = sorted({str(s) for s in sids}) if sids is not None else sorted(
        {str(s) for s in (plan or {})})
    pets = []
    unmodeled: list[str] = []
    changed = []
    total_selected = 0
    for sid in target_sids:
        ent = (space.get("sids") or {}).get(sid)
        if ent is None:
            continue
        keys = [str(k) for k in (plan.get(sid) or [])]
        options = ent.get("options") or {}
        chains = []
        names = []
        for key in keys:
            cand = options.get(key) or {}
            chains.append(cand.get("chainIndex"))
            names.append(cand.get("name") or "")
            for line in cand.get("unmodeled") or []:
                if line not in unmodeled:
                    unmodeled.append(line)
        total_selected += len(keys)
        init_keys = None
        if isinstance(initial_plan, dict):
            init_keys = [str(k) for k in (initial_plan.get(sid) or [])]
            if sorted(init_keys) != sorted(keys):
                changed.append(sid)
        pets.append({
            "sid": sid,
            "selected": keys,
            "chainIndices": chains,
            "names": names,
            "chance": _plan_astrolabe_chance(space, sid, keys),
            "maxTwinkleCount": ent.get("maxCount"),
            "searchable": bool(ent.get("searchable")),
            "changedFromInitial": None if init_keys is None else sorted(init_keys) != sorted(keys),
        })
    return {
        "pets": pets,
        "selectedCount": total_selected,
        "changedPets": changed,
        "changedCount": len(changed),
        "unmodeled": list(unmodeled) + list(ASTROLABE_SEARCH_UNMODELED),
    }


def astrolabe_plan_neighbors(space: dict, plan):
    """单只精灵枚举所有合法星轨子集（1..maxTwinkleCount 条链），逐个生成邻居。"""
    for sid in sorted(plan):
        ent = (space.get("sids") or {}).get(sid)
        if not ent or not ent.get("searchable"):
            continue
        options = sorted((ent.get("options") or {}).keys())
        max_count = min(int(ent.get("maxCount") or 0), len(options))
        if max_count <= 0:
            continue
        current = set(plan.get(sid) or [])
        for size in range(1, max_count + 1):
            for combo in itertools.combinations(options, size):
                if set(combo) == current:
                    continue
                nb = {k: list(v) for k, v in plan.items()}
                nb[sid] = list(combo)
                yield nb


def astrolabe_plan_signature(space: dict, plan, sids=None) -> tuple:
    target_sids = sorted({str(s) for s in sids}) if sids is not None else sorted(plan)
    sig = []
    for sid in target_sids:
        if sid not in (space.get("sids") or {}):
            continue
        chance = _plan_astrolabe_chance(space, sid, plan.get(sid) or [])
        sig.append((sid, tuple(sorted((k, round(v, 6)) for k, v in chance.items()
                                      if abs(v) > 1e-9))))
    return tuple(sig)


def apply_astrolabe_plan_to_effects(base_effects: dict | None, own_astrolabe: dict | None,
                                    space: dict, plan, sids=None) -> dict:
    """用星轨方案替换 effects.json 中原星轨 chance，避免与元魂/其他来源重复或漏算。"""
    base_effects = base_effects or {}
    own_astrolabe = own_astrolabe or {}
    target = sorted({str(s) for s in sids}) if sids is not None else sorted(
        {str(s) for s in (plan or {})})
    out: dict = {str(k): copy.deepcopy(v) for k, v in base_effects.items()}
    for sid in target:
        eff = out.get(sid)
        if not isinstance(eff, dict):
            eff = {"mods": [], "sources": []}
        else:
            eff = copy.deepcopy(eff)
        chance = dict(eff.get("chance") or {})
        sources = list(eff.get("sources") or [])

        # 1) 扣除原 effects 中由 astrolabe 贡献的 chance
        astro_chance: dict[str, float] = {}
        for src in sources:
            if isinstance(src, dict) and src.get("source") == "astrolabe":
                for k, v in (src.get("chance") or {}).items():
                    astro_chance[k] = round(astro_chance.get(k, 0.0) + float(v), 6)
        old_entry = own_astrolabe.get(sid) or {}
        old_chance = old_entry.get("chance") if isinstance(old_entry, dict) else {}
        if not astro_chance and old_chance:
            astro_chance = {k: float(v) for k, v in old_chance.items()
                            if float(chance.get(k, 0.0)) + 1e-9 >= float(v)}
        for k, v in astro_chance.items():
            nv = round(float(chance.get(k, 0.0)) - v, 6)
            if abs(nv) < 1e-9:
                chance.pop(k, None)
            else:
                chance[k] = nv
        sources = [s for s in sources if not (isinstance(s, dict) and s.get("source") == "astrolabe")]

        # 2) 加入新方案的星轨 chance
        new_chance = _plan_astrolabe_chance(space, sid, (plan or {}).get(sid) or [])
        for k, v in new_chance.items():
            chance[k] = round(chance.get(k, 0.0) + float(v), 6)
        if new_chance:
            selected = astrolabe_for_plan(space, plan, sids=[sid]).get(sid, {}).get("selected") or []
            sources.append({
                "source": "astrolabe",
                "selected": [{"defineId": t.get("defineId"), "name": t.get("name")} for t in selected],
                "chance": new_chance,
            })
        if chance:
            eff["chance"] = {k: v for k, v in chance.items() if abs(v) > 1e-9}
        else:
            eff.pop("chance", None)
        eff["sources"] = sources
        if eff.get("mods") or eff.get("sources") or eff.get("chance"):
            out[sid] = eff
        else:
            out.pop(sid, None)
    return out
