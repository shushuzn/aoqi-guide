# -*- coding: utf-8 -*-
"""求解候选配置与邻域生成：池校验、候选组合、阵型状态与换位/换人邻居。"""
from __future__ import annotations

import itertools
import json

CELLS = tuple(range(9))


def soul_master_count(rules: dict, sids) -> int:
    return sum(1 for s in sids if "通灵" in rules["spirits"][s]["role"])


def short_name(rules: dict, sid: str) -> str:
    return rules["spirits"][sid]["name"].split("·")[-1]


def validate_pool(rules: dict, pool: list[str], slots: int) -> None:
    sp = rules["spirits"]
    missing = [s for s in pool if s not in sp]
    if missing:
        raise SystemExit("这些 sid 在规则文件里不存在：" + ", ".join(missing))
    unplayable = [f"{s}({sp[s]['name']})" for s in pool
                  if not (sp[s].get("normal") and sp[s].get("super"))]
    if unplayable:
        raise SystemExit("这些精灵没有可用的普攻/超杀模型（还没建模或图鉴无技能），不能参战：\n  "
                         + "\n  ".join(unplayable))
    if len(pool) < slots:
        raise SystemExit(f"候选池只有 {len(pool)} 只，不够上阵 {slots} 只")


# ---------------------------------------------------------------------------
# 候选配置 / 邻居
# ---------------------------------------------------------------------------
def make_configs(rules: dict, stage: dict, pool=None, slots=None, summon_pair=None) -> list[dict]:
    """候选配置：{tag, sids, attr_override}。attr_variants 来自 stage。"""
    pool = list(pool if pool is not None else stage["own_pool"])
    if slots is None:
        slots = int((stage.get("constraints") or {}).get("own_slots", 7)) + (1 if summon_pair else 0)
    if summon_pair:
        slots = int(slots)
        if slots < 2:
            raise SystemExit("契约配对至少需要 2 个上阵位（召唤师+契约兽）")
        owner, contract = summon_pair
        if owner not in pool or contract not in pool:
            raise SystemExit("契约配对的召唤师与契约兽必须同时在候选池")
        if slots - 2 > len(pool) - 2:
            raise SystemExit(f"候选池除契约对外只有 {len(pool) - 2} 只，不够填满 {slots} 个上阵位")
        rest = [s for s in pool if s not in (owner, contract)]
        combos = itertools.combinations(rest, slots - 2)
        # 召唤师/契约兽固定计入，站位自由，搜索时不可被换下。
        combos = [(owner, contract, *c) for c in combos]
    else:
        combos = itertools.combinations(pool, slots)
    max_sm = int((stage.get("constraints") or {}).get("max_soul_masters", 1))
    variants = stage.get("attr_variants") or {}
    out = []
    for combo in combos:
        if soul_master_count(rules, combo) > max_sm:
            continue
        vids = [s for s in combo if variants.get(s)]
        if vids:
            for choice in itertools.product(*(variants[s] for s in vids)):
                ov = {("A", s): a for s, a in zip(vids, choice)}
                tag = "；".join(f"{short_name(rules, s)}→{a}" for s, a in zip(vids, choice))
                out.append({"tag": tag, "sids": combo, "attr_override": ov})
        else:
            out.append({"tag": "无幻元变体" if variants else "候选配置",
                        "sids": combo, "attr_override": {}})
    return out


def state_from_sids(sids, cells) -> tuple:
    return tuple(sorted(zip(cells, sids)))


def neighbours(state: tuple, summon_pair=None) -> list[tuple]:
    """交换两个已占格 + 把一个精灵挪到空格；契约配对位置自由，可正常换位/挪位。"""
    cells = [c for c, _ in state]
    occ = set(cells)
    free = [c for c in CELLS if c not in occ]
    out = []
    n = len(state)
    for i in range(n):
        ci, si = state[i]
        for j in range(i + 1, n):
            cj, sj = state[j]
            lst = list(state)
            lst[i], lst[j] = (cj, si), (ci, sj)
            out.append(tuple(sorted(lst)))
    for i in range(n):
        ci, si = state[i]
        for f in free:
            lst = list(state)
            lst[i] = (f, si)
            out.append(tuple(sorted(lst)))
    return out


def pool_neighbours(state: tuple, pool, rules, max_sm: int, summon_pair=None) -> list[tuple]:
    """大候选池：换位 + 挪空格 + 换人；契约配对双方不可被换下，站位自由。"""
    out = list(neighbours(state, summon_pair=summon_pair))
    locked_sids = set(summon_pair) if summon_pair else set()
    on_board = {s for _, s in state}
    for i, (cell, sid) in enumerate(state):
        if sid in locked_sids:
            continue
        for cand in pool:
            if cand in on_board or cand in locked_sids:
                continue
            lst = list(state)
            lst[i] = (cell, cand)
            if soul_master_count(rules, [s for _, s in lst]) <= max_sm:
                out.append(tuple(sorted(lst)))
    return out


def parse_enemy(spec: str) -> list[tuple[int, str]]:
    """`0:319150,1:319059,...` → [(cell, sid), ...]"""
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        cell, sid = part.split(":")
        out.append((int(cell), str(sid).strip()))
    return sorted(out)


def parse_own(spec: str) -> list[str]:
    return [x.strip() for x in spec.split(",") if x.strip()]


def load_own_file(path: str) -> list[str]:
    """严格读取候选池文件：["sid",...] / {"own_pool": [...]} / {"owned": [...]}。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"{path}: 读取候选池失败：{exc}") from exc
    if isinstance(data, dict):
        for key in ("own_pool", "owned", "sids", "box"):
            if key in data:
                data = data[key]
                break
        else:
            raise SystemExit(f"{path}: JSON 里没找到 own_pool/owned/sids/box 字段")
    if not isinstance(data, list):
        raise SystemExit(f"{path}: 需要 sid 的列表")
    out = []
    for idx, x in enumerate(data):
        if isinstance(x, dict):
            if "sid" in x:
                x = x.get("sid")
            elif "id" in x:
                x = x.get("id")
            else:
                raise SystemExit(f"{path}: 候选池第 {idx} 项对象缺少 sid/id 字段")
        if isinstance(x, bool) or not isinstance(x, (str, int)):
            raise SystemExit(f"{path}: 候选池第 {idx} 项 sid 非法：{x!r}")
        sid = str(x).strip()
        if not sid or (isinstance(x, int) and x <= 0):
            raise SystemExit(f"{path}: 候选池第 {idx} 项 sid 为空或非法：{x!r}")
        out.append(sid)
    return out
