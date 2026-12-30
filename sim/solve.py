#!/usr/bin/env python3
"""布阵求解器：在 3×3 九宫格里搜「能赢、还赢得快」的摆法。

用法::

    python3 sim/solve.py                      # 默认用 stages/wen1.json 的 own_pool（8 只）
    python3 sim/solve.py --restarts 12 --policy kill
    python3 sim/solve.py --own 318831,317791,316740,316429,316481,318792,318875,321610
    python3 sim/solve.py --own-file my_box.json
    python3 sim/solve.py --enemy 0:319150,1:319059,2:320511,4:319201,5:319582,6:320133,7:322457,8:322147
    python3 sim/solve.py --out /tmp/solve.json
    python3 sim/solve.py --stargod-file stargods.json --stargod-search --stargod-max-steps 4

「我方有什么精灵」不再写死：默认读 stage 的 ``own_pool``，也可以用 ``--own`` /
``--own-file`` 传入你自己的候选池（你仓库里有的精灵 id 列表）。

搜索空间（给定候选池 + slots）::

    候选池 N 只 → 选 slots 只（服从 constraints.max_soul_masters）→ 放进 9 格
    带 attr_variants 的精灵（如诺雅幻元技）每种属性各算一套候选配置

候选配置数 ≤ ENUM_LIMIT 时逐个枚举配置、各自爬山（换位 21 + 挪空格 14）；
候选池更大时不再枚举组合，直接在整个候选池上爬山（换位 / 挪空格 / 换人），
后半程接迭代局部搜索（多步扰动）与局部最优交叉强化；同分平台用造成伤害继续区分。

「最优」只是在这份候选池 + 这套规则口径下的局部最优；换候选池或换规则结论就会变。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import itertools
import json
import math
import multiprocessing
import os
import random
import sys
import time

from affix import affix_info, normalize_affix_id
from enemy_build import enemy_build_config
from engine import Battle, load_json, load_rules, load_stage, with_enemy_attack_mult
from loadout import (
    ASTROLABE_SEARCH_UNMODELED,
    apply_astrolabe_plan_to_effects,
    astrolabe_for_plan,
    astrolabe_plan_audit,
    astrolabe_plan_for_lineup,
    astrolabe_plan_neighbors,
    astrolabe_plan_signature,
    build_astrolabe_space,
    lineup_astrolabe_config,
    lineup_yuanhun_config,
    summarize_astrolabe_space,
)
from owned_contracts import find_owned_file, format_contract_owner, load_owned_contracts
from stargod import (
    build_stargod_space,
    lineup_stargod_config,
    stargod_for_plan,
    stargod_plan_audit,
    stargod_plan_for_lineup,
    stargod_plan_neighbors,
    stargod_plan_signature,
    summarize_stargod_space,
)

CELLS = tuple(range(9))
ENUM_LIMIT = 400          # 候选配置超过这个数就不逐个枚举，改走「换人+换位」爬山
SUMMON_PAIR_CELLS = (1, 2)  # 契约配对固定格：cell1=召唤师(2号位)，cell2=契约兽(3号位)


def parse_summon_pair(spec: str | None) -> tuple[str, str] | None:
    """解析 --summon-pair 召唤师sid:契约兽sid；两者必须是不同模型 sid。"""
    if not spec:
        return None
    parts = [x.strip() for x in str(spec).split(":")]
    if len(parts) != 2 or not all(parts) or parts[0] == parts[1]:
        raise SystemExit("--summon-pair 格式应为 召唤师sid:契约兽sid（例如 OWNER_SID:CONTRACT_SID）")
    return parts[0], parts[1]


def stage_contract_pairs(stage: dict) -> list[tuple[str, str]]:
    """读取关卡 own_contracts 配对列表（去重）；无显式 --summon-pair 时自动采用。"""
    out: list[tuple[str, str]] = []
    for spec in (stage or {}).get("own_contracts") or []:
        if not isinstance(spec, dict):
            continue
        owner, contract = str(spec.get("owner") or ""), str(spec.get("contract") or "")
        if owner and contract and (owner, contract) not in out:
            out.append((owner, contract))
    return out



def _transform_op_targets(spec: dict):
    """列出模型 triggers 里 transform 操作的目标模型 sid（去重保持顺序）。"""
    out = []
    for tr in spec.get("triggers") or []:
        if not isinstance(tr, dict):
            continue
        for op in tr.get("do") or []:
            if not isinstance(op, dict) or op.get("op") != "transform":
                continue
            target = op.get("sid") or op.get("to_sid") or op.get("target_sid")
            if target is not None:
                target = str(target)
                if target not in out:
                    out.append(target)
    return out


def _race_to_model_sid_cache(rules: dict) -> dict[str, str]:
    """raceId → 模型 sid：优先同 sid/文件名，其次按官方 pet-evo-config 名称匹配同名模型。"""
    sp = rules.get("spirits") or {}
    by_name: dict[str, list[str]] = {}
    for sid, spec in sp.items():
        name = (spec or {}).get("name")
        if name:
            by_name.setdefault(str(name), []).append(str(sid))
    out: dict[str, str] = {}
    for sid in sp:
        out[str(sid)] = str(sid)
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "docs", "data", "pet-evo-config.json")
    try:
        with open(cfg_path, encoding="utf-8") as f:
            entries = (json.load(f) or {}).get("entries") or {}
    except Exception:
        entries = {}
    for race, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        sids = by_name.get(str(name)) if name else None
        if sids and len(sids) == 1 and str(race) not in out:
            out[str(race)] = sids[0]
    return out


def collect_assumption_risks(rules: dict, stage: dict, pool: list[str]) -> dict:
    """候选阶段标记/剔除 transform 可达占位模型的池精灵，并扫描关卡敌方/开场变身风险。"""
    sp = rules.get("spirits") or {}
    assumption_sids = {str(sid) for sid, spec in sp.items()
                       if isinstance(spec, dict) and spec.get("model_assumptions")}
    race_map = _race_to_model_sid_cache(rules)
    excluded: dict[str, dict] = {}
    stage_risks: list[dict] = []

    def add_reason(sid: str, reason: dict):
        if sid not in sp:
            return
        rec = excluded.setdefault(str(sid), {
            "sid": str(sid), "name": sp[str(sid)].get("name") or str(sid),
            "reasons": [],
        })
        if reason not in rec["reasons"]:
            rec["reasons"].append(reason)

    for root in pool:
        root = str(root)
        if root not in sp:
            continue
        queue = [(root, [root])]
        visited = {root}
        while queue:
            cur, path = queue.pop(0)
            spec = sp.get(cur) or {}
            if spec.get("model_assumptions"):
                add_reason(root, {
                    "kind": "modelTransformReachable" if len(path) > 1 else "modelAssumptions",
                    "targetModel": cur, "targetName": spec.get("name"),
                    "path": list(path), "assumptions": spec.get("model_assumptions"),
                })
                break
            for target in _transform_op_targets(spec):
                if target in sp and target not in visited:
                    visited.add(target)
                    queue.append((target, path + [target]))

    for e in stage.get("enemy") or []:
        esid = str(e.get("sid")) if isinstance(e, dict) else None
        if not esid or esid not in sp:
            continue
        espec = sp.get(esid) or {}
        for tr in espec.get("triggers") or []:
            if not isinstance(tr, dict):
                continue
            for op in tr.get("do") or []:
                if not isinstance(op, dict) or op.get("op") != "transform":
                    continue
                target = str(op.get("sid") or op.get("to_sid") or "")
                if target in assumption_sids:
                    stage_risks.append({
                        "kind": "enemyTransform", "enemySid": esid,
                        "enemyName": espec.get("name"), "trigger": tr.get("on"),
                        "who": op.get("who"), "targetModel": target,
                        "targetName": (sp.get(target) or {}).get("name"),
                    })

    opening = stage.get("opening") if isinstance(stage.get("opening"), dict) else {}
    for item in opening.get("transforms") or []:
        if not isinstance(item, dict):
            continue
        to_race = item.get("toRace")
        from_race = item.get("fromRace")
        target_sid = race_map.get(str(to_race)) if to_race is not None else None
        if target_sid in assumption_sids:
            from_sid = race_map.get(str(from_race)) if from_race is not None else None
            risk = {
                "kind": "openingTransform", "side": item.get("side"),
                "targetModel": target_sid,
                "targetName": (sp.get(target_sid) or {}).get("name"),
                "fromRace": from_race, "toRace": to_race,
                "fromModel": from_sid,
                "name": item.get("name"), "targetId": item.get("targetId"),
            }
            stage_risks.append(risk)
            if item.get("side") == "A" and from_sid in pool and from_sid in sp:
                add_reason(from_sid, {
                    "kind": "stageOpeningTransform", "targetModel": target_sid,
                    "targetName": (sp.get(target_sid) or {}).get("name"),
                    "path": [from_sid, target_sid],
                    "fromRace": from_race, "toRace": to_race,
                    "source": "stage.opening.transforms",
                })
    return {
        "assumptionModels": sorted(assumption_sids),
        "excluded": [excluded[sid] for sid in sorted(excluded)],
        "stageRisks": stage_risks,
    }


def pair_locked_cells(summon_pair) -> set[int]:
    return set(SUMMON_PAIR_CELLS) if summon_pair else set()


def ensure_summon_pair_pool(pool: list[str], rules: dict, summon_pair) -> list[str]:
    """校验配对模型并确保契约兽进入本次候选池（账号候选池会排除契约兽）。"""
    if not summon_pair:
        return pool
    owner, contract = summon_pair
    sp = rules["spirits"]
    for sid, label in ((owner, "召唤师"), (contract, "契约兽")):
        if sid not in sp:
            raise SystemExit(f"配对{label} {sid} 在规则文件里不存在")
        if not (sp[sid].get("normal") and sp[sid].get("super")):
            raise SystemExit(f"配对{label} {sid}（{sp[sid]['name']}）没有可用普攻/超杀模型，不能参战")
    if owner not in pool:
        raise SystemExit(f"配对召唤师 {owner}（{sp[owner]['name']}）不在候选池里")
    out = list(pool)
    if contract not in out:
        out.append(contract)
    return out


def validate_pool_contracts(pool: list[str], rules: dict, summon_pair, owned_info: dict) -> None:
    """有账号拥有清单时，拒绝候选池/配对中单独上阵或错配的契约兽。"""
    if not owned_info or not owned_info.get("available"):
        return
    contract_sids = set(owned_info.get("contract_sids") or [])
    if not contract_sids:
        return
    sp = rules["spirits"]
    allowed = {summon_pair[1]} if summon_pair else set()
    bad = []
    for sid in pool:
        if sid in contract_sids and sid not in allowed:
            name = sp.get(sid, {}).get("name") or owned_info.get("pet_by_sid", {}).get(sid, {}).get("name") or sid
            bad.append(f"{sid}（{name}，{format_contract_owner(sid, owned_info)}）")
    if bad:
        pair_hint = ""
        if len(bad) == 1:
            sid = bad[0].split("（", 1)[0]
            owner = (owned_info.get("contract_to_owner") or {}).get(sid)
            if owner:
                pair_hint = f"；如确需使用请改用 --summon-pair {owner}:{sid}"
        raise SystemExit("候选池包含不能单独上阵的契约兽：" + "、".join(bad) + pair_hint)
    if not summon_pair:
        return
    owner, contract = summon_pair
    if owner in contract_sids:
        name = sp.get(owner, {}).get("name") or owner
        raise SystemExit(f"配对召唤师 {owner}（{name}）本身是契约兽，不能作为召唤师上阵")
    mapped = (owned_info.get("contract_to_owner") or {}).get(contract)
    if mapped and mapped != owner:
        raise SystemExit(f"契约兽 {contract} 实际契约于召唤师 {mapped}，与 --summon-pair {owner}:{contract} 不一致")
    if contract not in contract_sids:
        owned_sids = set(owned_info.get("owned_sids") or [])
        if contract not in owned_sids:
            raise SystemExit(f"契约兽 {contract} 不在账号拥有清单里，不能上阵")
        raise SystemExit(f"{contract} 在账号拥有清单中不是契约兽，不能用 --summon-pair 上阵")


def pool_rank_key(rules: dict, sid: str, owned_info: dict | None, panel_sids=None):
    """候选池预筛排序键：有实际面板优先，再账号实际战力/图鉴战力，最后 sid 保持确定性。"""
    pet = ((owned_info or {}).get("pet_by_sid") or {}).get(sid) or {}
    owned_power = int(pet.get("power") or 0)
    model_power = int((rules["spirits"].get(sid) or {}).get("power") or 0)
    has_panel = 1 if panel_sids and sid in panel_sids else 0
    return (has_panel, owned_power or model_power, model_power, int(sid) if str(sid).isdigit() else 0)


def trim_pool(pool: list[str], rules: dict, top_n: int, summon_pair=None,
              owned_info: dict | None = None, panel_sids=None) -> list[str]:
    """按实际面板优先、账号战力次之保留前 top_n 只；契约配对固定保留。"""
    top_n = int(top_n or 0)
    if top_n <= 0 or len(pool) <= top_n:
        return list(pool)
    fixed = [x for x in (summon_pair or ()) if x in pool]
    if len(fixed) > top_n:
        raise SystemExit(f"--pool-top {top_n} 不足以容纳契约配对（需要至少 {len(fixed)} 只）")
    rest = [x for x in pool if x not in fixed]
    rest.sort(key=lambda sid: pool_rank_key(rules, sid, owned_info, panel_sids=panel_sids), reverse=True)
    out = fixed + rest[:top_n - len(fixed)]
    return [sid for sid in pool if sid in set(out)]


def with_pair_lock(state, summon_pair):
    """把状态里的召唤师/契约兽固定到 cell1/cell2；不合法的外部状态返回 None。"""
    if not summon_pair:
        return tuple(sorted(state))
    owner, contract = summon_pair
    cell_of = {s: c for c, s in state}
    if cell_of.get(owner) != 1 or cell_of.get(contract) != 2:
        return None
    return tuple(sorted(state))


def soul_master_count(rules: dict, sids) -> int:
    return sum(1 for s in sids if "通灵" in rules["spirits"][s]["role"])


def short_name(rules: dict, sid: str) -> str:
    return rules["spirits"][sid]["name"].split("·")[-1]


def _assumption_count(res: dict | None) -> int:
    return len((res or {}).get("model_assumption_uses") or [])


def parse_attack_mults(text: str | None) -> tuple[float, ...]:
    """解析 --gate-mults：逗号分隔的正数倍率（如 1.5,2.0）。"""
    if not text:
        return (1.5, 2.0)
    out: list[float] = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            val = float(part)
        except ValueError:
            raise SystemExit(f"--gate-mults 需要逗号分隔的正数倍率：{text!r}")
        if val <= 0:
            raise SystemExit("--gate-mults 倍率必须大于 0")
        if val not in out:
            out.append(val)
    if not out:
        raise SystemExit("--gate-mults 至少需要一个倍率")
    return tuple(out)


def _sensitivity_state(res: dict | None) -> str:
    """返回 confirm 敏感性门禁对齐状态：none/safe/risk/incomplete。"""
    rows = (res or {}).get("enemy_attack_sensitivity")
    if not isinstance(rows, list) or not rows:
        return "none"
    if any(r.get("skipped") for r in rows):
        return "incomplete"
    if (res or {}).get("winner") == "A" and all(r.get("cleared") for r in rows):
        return "safe"
    return "risk"


def search_key(res: dict) -> tuple:
    """搜索排序键：严格门禁通过优先，其次避开占位模型出手，再看分数与伤害。

    万化唯心的敌阵灵盾会把 ``b_hp_frac`` 顶回 1.0，导致大量阵型同为 -100 分；
    只看 score 的爬山会被卡死在平台期，连「首回合能打掉对面多少血」都分辨不出来。
    占位模型实际出手会被 confirm 判为 ``model_assumption_exercised``，因此同胜负下
    优先选择未触发 ``model_assumptions`` 的阵型，避免搜索只给出必然被确认门禁拦截的候选。
    ``--gate-search`` 开启时，带 ``gate`` 的结果还会把跨 seed 基础通过数与敌方攻击
    敏感性通过数放在基础胜负之前，保证优先收敛到 confirm 可确认的合法候选。
    """
    uses = _assumption_count(res)
    base = (1 if res.get("winner") == "A" else 0,
            1 if uses == 0 else 0, -uses,
            res.get("score", 0.0), res.get("damage_dealt_a", 0.0), -res.get("heart", 0))
    gate = res.get("gate") if isinstance(res.get("gate"), dict) else None
    if gate:
        return (1 if gate.get("allSafe") else 0,
                int(gate.get("baseClearedCount") or 0),
                int(gate.get("sensitivityCleared") or 0),
                1 if gate.get("complete") else 0) + base
    return base


# ---------------------------------------------------------------------------
# 我方候选池 / 敌阵 输入
# ---------------------------------------------------------------------------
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
        # 召唤师/契约兽固定计入，后续状态构造把它们锁在 cell1/cell2。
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
    """交换两个已占格（21） + 把一个精灵挪到空格（14）；契约配对格与配对 sid 不参与移动。"""
    locked_cells = pair_locked_cells(summon_pair)
    locked_sids = set(summon_pair) if summon_pair else set()
    cells = [c for c, _ in state]
    occ = set(cells)
    free = [c for c in CELLS if c not in occ]
    out = []
    n = len(state)
    for i in range(n):
        ci, si = state[i]
        if ci in locked_cells or si in locked_sids:
            continue
        for j in range(i + 1, n):
            cj, sj = state[j]
            if cj in locked_cells or sj in locked_sids:
                continue
            lst = list(state)
            lst[i], lst[j] = (cj, si), (ci, sj)
            out.append(tuple(sorted(lst)))
    for i in range(n):
        ci, si = state[i]
        if ci in locked_cells or si in locked_sids:
            continue
        for f in free:
            lst = list(state)
            lst[i] = (f, si)
            out.append(tuple(sorted(lst)))
    return out


def pool_neighbours(state: tuple, pool, rules, max_sm: int, summon_pair=None) -> list[tuple]:
    """大候选池：换位 + 挪空格 + 换人（把场上一只换成池里没上的另一只）；配对锁定。"""
    out = list(neighbours(state, summon_pair=summon_pair))
    locked_cells = pair_locked_cells(summon_pair)
    locked_sids = set(summon_pair) if summon_pair else set()
    on_board = {s for _, s in state}
    for i, (cell, sid) in enumerate(state):
        if cell in locked_cells or sid in locked_sids:
            continue
        for cand in pool:
            if cand in on_board or cand in locked_sids:
                continue
            lst = list(state)
            lst[i] = (cell, cand)
            if soul_master_count(rules, [s for _, s in lst]) <= max_sm:
                out.append(tuple(sorted(lst)))
    return out


class EvalGuard:
    """整轮求解共享的模拟预算、墙钟时限、分批进度与占位假设剪枝开关。"""

    def __init__(self, max_evals: int | None = None, progress_every: int = 0,
                 prune_assumption_uses: bool = False, time_limit: float | None = None):
        self.max_evals = max_evals
        self.progress_every = max(0, int(progress_every or 0))
        self.prune_assumption_uses = bool(prune_assumption_uses)
        self.time_limit = float(time_limit) if time_limit else None
        self.used = 0
        self.exhausted = False
        self.budget_stopped = False
        self.timed_out = False
        self.pruned = 0
        self.started = time.time()
        self.deadline = (self.started + self.time_limit) if self.time_limit else None
        self.last = None

    def begin(self) -> bool:
        if self.deadline is not None and time.time() >= self.deadline:
            self.exhausted = True
            self.timed_out = True
            return False
        if self.max_evals is not None and self.used >= int(self.max_evals):
            self.exhausted = True
            self.budget_stopped = True
            return False
        self.used += 1
        if self.max_evals is not None and self.used >= int(self.max_evals):
            self.exhausted = True
            self.budget_stopped = True
        return True

    def release(self, reason: str | None = None) -> None:
        """退回一次已预留但实际跳过（未模拟）的预算。"""
        if self.used > 0:
            self.used -= 1
        if self.max_evals is not None and self.used < int(self.max_evals):
            self.budget_stopped = False
        if reason == "time_limit_exceeded":
            self.timed_out = True
        self.exhausted = bool(self.timed_out or self.budget_stopped)

    def record(self, res: dict) -> None:
        if self.prune_assumption_uses and (res or {}).get("model_assumption_uses"):
            self.pruned += 1
        self.last = {
            "winner": (res or {}).get("winner"),
            "score": (res or {}).get("score"),
            "assumptions": _assumption_count(res),
        }
        if self.progress_every and self.used % self.progress_every == 0:
            last = self.last
            print(f"[solve] 已模拟 {self.used}/{self.max_evals or '∞'} 场，"
                  f"用时 {time.time() - self.started:.1f}s，最近 "
                  f"winner={last['winner']} score={last['score']} assumptions={last['assumptions']}",
                  file=sys.stderr, flush=True)

    def summary(self) -> dict:
        return {
            "maxEvals": self.max_evals,
            "usedEvals": self.used,
            "exhausted": self.exhausted,
            "budgetExhausted": self.budget_stopped,
            "timedOut": self.timed_out,
            "timeLimitSec": self.time_limit,
            "progressEvery": self.progress_every,
            "pruneAssumptionUses": self.prune_assumption_uses,
            "prunedAssumptionUses": self.pruned,
            "elapsedSec": round(time.time() - self.started, 2),
        }


_EVAL_GUARD: EvalGuard | None = None


def _dummy_exhausted_result() -> dict:
    return {
        "winner": None, "score": -1e15, "rounds": 0, "seed": 0,
        "a_hp_frac": 0.0, "b_hp_frac": 1.0, "alive_a": 0, "alive_b": 0,
        "damage_dealt_a": 0.0, "pruned": True, "budget_exhausted": True,
    }


def _guarded_battle_eval(rules, stage, state, enemy, policy="kill", max_rounds=30,
                         attr_override=None, battle_seed=1, guard=None):
    """星神/星轨/联合搜索共享的受守卫单场模拟；预算或时限耗尽返回 None。"""
    g = guard if guard is not None else _EVAL_GUARD
    prune = bool(g and g.prune_assumption_uses)
    if g is not None and not g.begin():
        return None
    b = Battle(rules, stage, list(state), enemy, policy=policy,
               max_rounds=max_rounds, attr_override=attr_override,
               seed=battle_seed, stop_on_assumption=prune,
               deadline=(g.deadline if g is not None else None))
    r = b.score()
    if getattr(b, "deadline_exceeded", False):
        r = dict(r)
        r["deadline_exceeded"] = True
        r["score"] = -1e15
        r["winner"] = None
        if g is not None:
            g.release("time_limit_exceeded")
    elif prune and r.get("model_assumption_uses"):
        r = dict(r)
        r["score"] = -1e15
        r["winner"] = None
        r["pruned"] = True
        r["prune_reason"] = "model_assumption_used"
    if g is not None:
        g.record(r)
    return r


class Evaluator:
    def __init__(self, rules, stage, enemy, policy="kill", attr_override=None,
                 max_rounds=30, battle_seed=1, guard: EvalGuard | None = None):
        self.rules, self.stage, self.enemy = rules, stage, enemy
        self.policy = policy
        self.attr_override = attr_override or {}
        self.max_rounds = max_rounds
        self.battle_seed = int(battle_seed)
        self.guard = guard if guard is not None else _EVAL_GUARD
        self.calls = 0
        self.cache: dict = {}
        self.cache_hits = 0

    def __call__(self, state) -> dict:
        key = tuple(state)
        if key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        prune = bool(self.guard and self.guard.prune_assumption_uses)
        if self.guard is not None and not self.guard.begin():
            return _dummy_exhausted_result()
        self.calls += 1
        b = Battle(self.rules, self.stage, list(state), self.enemy,
                   policy=self.policy, max_rounds=self.max_rounds,
                   attr_override=self.attr_override, seed=self.battle_seed,
                   stop_on_assumption=prune,
                   deadline=(self.guard.deadline if self.guard is not None else None))
        r = b.score()
        if getattr(b, "deadline_exceeded", False):
            r = dict(r)
            r["deadline_exceeded"] = True
            r["score"] = -1e15
            r["winner"] = None
            if self.guard is not None:
                self.guard.release("time_limit_exceeded")
        elif prune and r.get("model_assumption_uses"):
            r = dict(r)
            r["score"] = -1e15
            r["winner"] = None
            r["pruned"] = True
            r["prune_reason"] = "model_assumption_used"
        if self.guard is not None:
            self.guard.record(r)
        self.cache[key] = r
        return r


class PoolEvaluator:
    """候选池很大时用：状态里若带 attr_variants 精灵，自动取各属性里分最高的。"""

    def __init__(self, rules, stage, enemy, policy="kill", max_rounds=30, battle_seed=1,
                 guard: EvalGuard | None = None):
        self.rules, self.stage, self.enemy = rules, stage, enemy
        self.policy = policy
        self.max_rounds = max_rounds
        self.battle_seed = int(battle_seed)
        self.variants = stage.get("attr_variants") or {}
        self.guard = guard if guard is not None else _EVAL_GUARD
        self.calls = 0
        self.cache: dict = {}
        self.cache_hits = 0

    def __call__(self, state) -> dict:
        key = tuple(state)
        if key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        sids = [s for _, s in state]
        vids = [s for s in sids if self.variants.get(s)]
        choices = list(itertools.product(*(self.variants[s] for s in vids))) if vids else [()]
        prune = bool(self.guard and self.guard.prune_assumption_uses)
        best = None
        for choice in choices:
            ov = {("A", s): a for s, a in zip(vids, choice)}
            if self.guard is not None and not self.guard.begin():
                best = best or _dummy_exhausted_result()
                break
            self.calls += 1
            b = Battle(self.rules, self.stage, list(state), self.enemy,
                       policy=self.policy, max_rounds=self.max_rounds,
                       attr_override=ov, seed=self.battle_seed,
                       stop_on_assumption=prune,
                       deadline=(self.guard.deadline if self.guard is not None else None))
            r = b.score()
            deadline_hit = getattr(b, "deadline_exceeded", False)
            if deadline_hit:
                r = dict(r)
                r["deadline_exceeded"] = True
                r["score"] = -1e15
                r["winner"] = None
                if self.guard is not None:
                    self.guard.release("time_limit_exceeded")
            elif prune and r.get("model_assumption_uses"):
                r = dict(r)
                r["score"] = -1e15
                r["winner"] = None
                r["pruned"] = True
                r["prune_reason"] = "model_assumption_used"
            if self.guard is not None:
                self.guard.record(r)
            r["_attr"] = ov
            if best is None or search_key(r) > search_key(best):
                best = r
            if deadline_hit:
                break
        self.cache[key] = best or _dummy_exhausted_result()
        return self.cache[key]


class GateEvaluator:
    """在固定布阵搜索中同时评估基础 seeds 与敌方攻击敏感性倍率。

    - 基础评估使用 ``base_seeds``（默认仅 ``battle_seed``）全部种子；
    - 敏感性评估使用主种子 ``battle_seed`` 与 ``mults``（与 confirm 的
      敌方双攻敏感性复测口径一致）；
    - 聚合结果保留主基础结果字段，并附加 ``enemy_attack_sensitivity``、
      ``sensitivity_safe`` 与 ``gate`` 审计，保证搜索排序与 confirm 门禁对齐。
    """

    def __init__(self, base_ev, rules: dict, stage: dict, enemy, policy: str = "kill",
                 max_rounds: int = 30, battle_seed: int = 1, guard=None,
                 mults=(1.5, 2.0), base_seeds=None, threshold: int = 0,
                 pool_mode: bool = False):
        self.base_ev = base_ev
        self.rules, self.stage, self.enemy = rules, stage, enemy
        self.policy = policy
        self.max_rounds = max_rounds
        self.guard = guard if guard is not None else _EVAL_GUARD
        self.mults = tuple(float(m) for m in mults)
        self.primary_seed = int(battle_seed)
        seeds = []
        for x in (base_seeds or [self.primary_seed]):
            val = int(x)
            if val not in seeds:
                seeds.append(val)
        self.base_seeds = seeds
        self.threshold = max(0, int(threshold or 0))
        self.pool_mode = bool(pool_mode)
        cls = PoolEvaluator if self.pool_mode else Evaluator
        kwargs = {}
        if not self.pool_mode:
            kwargs["attr_override"] = getattr(base_ev, "attr_override", None) or {}
        # 每个基础 seed 一个独立 Evaluator；主 seed 在 base_seeds 中时复用调用方传入的 base_ev。
        self.base_evs = {}
        for seed in self.base_seeds:
            if seed == self.primary_seed:
                self.base_evs[seed] = base_ev
            else:
                self.base_evs[seed] = cls(self.rules, self.stage, self.enemy,
                                          policy=self.policy, max_rounds=self.max_rounds,
                                          battle_seed=seed, guard=self.guard, **kwargs)
        self.sens_evs = []
        for mult in self.mults:
            self.sens_evs.append((mult, cls(
                self.rules, with_enemy_attack_mult(self.stage, mult), self.enemy,
                policy=self.policy, max_rounds=self.max_rounds,
                battle_seed=self.primary_seed, guard=self.guard, **kwargs)))
        self.cache: dict = {}
        self.cache_hits = 0

    @property
    def calls(self) -> int:
        return (sum(ev.calls for ev in self.base_evs.values())
                + sum(ev.calls for _m, ev in self.sens_evs))

    @staticmethod
    def _skipped_result(res: dict) -> bool:
        return bool((res or {}).get("budget_exhausted")
                    or (res or {}).get("deadline_exceeded")
                    or (res or {}).get("skipped"))

    def __call__(self, state) -> dict:
        key = tuple(state)
        if key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        base_results: dict[int, dict] = {}
        seed_rows: list[dict] = []
        base_cleared = 0
        complete = True
        for seed in self.base_seeds:
            r = self.base_evs[seed](state)
            base_results[seed] = r
            cleared = _result_qualifies(r, self.threshold)
            if not self._skipped_result(r):
                if cleared:
                    base_cleared += 1
            else:
                complete = False
            seed_rows.append({"seed": seed, **_seed_res_summary(r)})
        primary_res = base_results.get(self.primary_seed) or next(iter(base_results.values()))
        sens_rows: list[dict] = []
        sens_cleared = 0
        assumption_uses = list(primary_res.get("model_assumption_uses") or [])
        seen_uses = {json.dumps(x, sort_keys=True, default=str) for x in assumption_uses}
        for mult, ev in self.sens_evs:
            r = ev(state)
            skipped = self._skipped_result(r)
            if skipped:
                complete = False
                reason = ("time_limit_exceeded" if r.get("deadline_exceeded")
                          else "eval_budget_exhausted")
                row = {"attackMult": mult, "cleared": False, "alive_a": None,
                       "alive_b": None, "rounds": None, "winner": None,
                       "skipped": True, "skipReason": reason}
            else:
                cleared = r.get("winner") == "A"
                if cleared:
                    sens_cleared += 1
                row = {"attackMult": mult, "cleared": cleared,
                       "alive_a": r.get("alive_a"), "alive_b": r.get("alive_b"),
                       "rounds": r.get("rounds"), "winner": r.get("winner")}
            sens_rows.append(row)
            for use in r.get("model_assumption_uses") or []:
                sig = json.dumps(use, sort_keys=True, default=str)
                if sig not in seen_uses:
                    seen_uses.add(sig)
                    assumption_uses.append(use)
        all_base = base_cleared == len(self.base_seeds)
        all_sens = (len(sens_rows) == len(self.mults)
                    and sens_cleared == len(self.mults))
        all_safe = bool(complete and all_base and all_sens)
        agg = dict(primary_res)
        if assumption_uses:
            agg["model_assumption_uses"] = assumption_uses
        agg["enemy_attack_sensitivity"] = sens_rows
        agg["sensitivity_safe"] = bool(all_sens and complete)
        agg["gate"] = {
            "baseSeeds": list(self.base_seeds),
            "primarySeed": self.primary_seed,
            "attackMults": list(self.mults),
            "baseClearedCount": base_cleared,
            "baseTotal": len(self.base_seeds),
            "sensitivityCleared": sens_cleared,
            "sensitivityTotal": len(self.mults),
            "complete": bool(complete),
            "allSafe": all_safe,
            "seedRows": seed_rows,
            "sensitivity": sens_rows,
        }
        self.cache[key] = agg
        return agg


def hill_climb(start: tuple, ev, neighbor_fn=None, max_steps: int = 80):
    cur = start
    res = ev(cur)
    cur_key = search_key(res)
    for _ in range(max_steps):
        cand_states = neighbor_fn(cur) if neighbor_fn else neighbours(cur)
        best_state, best_res, best_key = None, None, cur_key
        for nb in cand_states:
            r = ev(nb)
            k = search_key(r)
            if k > best_key:
                best_state, best_res, best_key = nb, r, k
        if best_state is None:
            break
        cur, res, cur_key = best_state, best_res, best_key
    return cur, res


def perturb_state(state: tuple, pool: list[str], rules: dict, max_sm: int,
                  rng: random.Random, moves: int = 2, summon_pair=None) -> tuple:
    """对局部最优做 2~3 步随机扰动（换位 / 换人），跳出当前平台盆地；配对锁定。"""
    st = list(state)
    locked_cells = pair_locked_cells(summon_pair)
    locked_sids = set(summon_pair) if summon_pair else set()
    for _ in range(max(1, moves)):
        free_idx = [i for i, (c, s) in enumerate(st)
                    if c not in locked_cells and s not in locked_sids]
        if len(free_idx) >= 2 and rng.random() < 0.35:
            i, j = rng.sample(free_idx, 2)
            ci, si = st[i]
            cj, sj = st[j]
            st[i], st[j] = (ci, sj), (cj, si)
            st.sort()
            continue
        if not free_idx:
            continue
        on_board = {s for _, s in st}
        off = [c for c in pool if c not in on_board and c not in locked_sids]
        if not off:
            continue
        i = rng.choice(free_idx)
        for _try in range(30):
            cand = rng.choice(off)
            lst = list(st)
            lst[i] = (lst[i][0], cand)
            if soul_master_count(rules, [s for _, s in lst]) <= max_sm:
                st = sorted(lst)
                break
    return tuple(st)


def crossover_states(a: tuple, b: tuple, rules: dict, max_sm: int,
                     rng: random.Random, summon_pair=None) -> tuple:
    """两只局部最优个体交叉：保留 A 的站位框架，用 B 的不同精灵替换 1~2 个非锁定位置。"""
    if summon_pair:
        owner, contract = summon_pair
        if with_pair_lock(a, summon_pair) is None or with_pair_lock(b, summon_pair) is None:
            raise ValueError("交叉输入缺少契约配对锁定位置")
        locked_cells = set(SUMMON_PAIR_CELLS)
        locked_sids = {owner, contract}
    else:
        locked_cells, locked_sids = set(), set()
    keep = [s for _, s in a]
    b_only = [s for _, s in b if s not in keep and s not in locked_sids]
    if b_only:
        rng.shuffle(b_only)
        for cand in b_only[:max(1, rng.randint(1, min(2, len(b_only))))]:
            order = [i for i, (c, s) in enumerate(a)
                     if c not in locked_cells and s not in locked_sids]
            rng.shuffle(order)
            for i in order:
                trial = list(keep)
                trial[i] = cand
                if soul_master_count(rules, trial) <= max_sm:
                    keep = trial
                    break
    cell_of = {s: c for c, s in a}
    pairs, used = [], set()
    for s in keep:
        c = cell_of.get(s)
        if c is not None and c not in used and (c not in locked_cells or s in locked_sids):
            pairs.append((c, s))
            used.add(c)
    if summon_pair:
        for s, c in ((owner, 1), (contract, 2)):
            if s not in {x for _, x in pairs}:
                pairs = [(cc, ss) for cc, ss in pairs if cc not in (1, 2)]
                pairs.append((c, s))
                used.add(c)
    free_cells = [c for c in CELLS if c not in used and c not in locked_cells]
    rng.shuffle(free_cells)
    chosen = {s for _, s in pairs}
    for s in keep:
        if s not in chosen:
            pairs.append((free_cells.pop(), s))
    return tuple(sorted(pairs))


def random_state(sids, rng, summon_pair=None) -> tuple:
    if summon_pair:
        owner, contract = summon_pair
        sids = list(sids)
        if owner not in sids or contract not in sids:
            raise ValueError("随机状态的精灵集合缺少契约配对")
        rest = [s for s in sids if s not in (owner, contract)]
        cells = rng.sample([c for c in CELLS if c not in SUMMON_PAIR_CELLS], len(rest))
        pairs = [(1, owner), (2, contract)] + list(zip(cells, rest))
        pairs.sort()
        return tuple(pairs)
    cells = rng.sample(CELLS, len(sids))
    pairs = list(zip(cells, sids))
    rng.shuffle(pairs)
    pairs.sort()
    return tuple(pairs)


def random_feasible_state(pool, slots, rules, max_sm, rng, summon_pair=None) -> tuple:
    if summon_pair:
        owner, contract = summon_pair
        rest_pool = [s for s in pool if s not in (owner, contract)]
        if slots - 2 > len(rest_pool):
            raise SystemExit("候选池里除契约对外不够填满上阵位")
        for _ in range(1000):
            sids = [owner, contract] + rng.sample(rest_pool, slots - 2)
            if soul_master_count(rules, sids) <= max_sm:
                return random_state(sids, rng, summon_pair=summon_pair)
        raise SystemExit("候选池里找不到满足通灵师上限的随机组合")
    for _ in range(1000):
        sids = rng.sample(pool, slots)
        if soul_master_count(rules, sids) <= max_sm:
            return random_state(sids, rng)
    raise SystemExit("候选池里找不到满足通灵师上限的随机组合")


def start_states_from_default(default_state: tuple, sids, slots, rng, restarts,
                              summon_pair=None):
    """起点：沿用截图站位（换下的人的位置让给新上的人）+ 若干随机起点；配对时强制锁 2/3 号位。"""
    if summon_pair:
        starts = [random_state(sids, rng, summon_pair=summon_pair)
                  for _ in range(restarts + 1)]
        return starts
    cell_of = {s: c for c, s in default_state}
    free = [c for c in CELLS if c not in cell_of.values()]
    pairs = [(cell_of[s], s) for s in sids if s in cell_of]
    new_sids = [s for s in sids if s not in cell_of]
    pairs += list(zip(free, new_sids))
    starts = [tuple(sorted(pairs))]
    for _ in range(restarts):
        starts.append(random_state(sids, rng))
    return starts


def optimize_stargod_plan(state, rules, stage, enemy, policy="kill",
                          max_rounds=30, battle_seed=1, attr_override=None,
                          space=None, max_steps=6, eval_budget=None,
                          initial_plan=None, guard=None):
    """固定布阵后搜索更优的星神重分配方案（仅面板外效果口径）。

    - 初始方案：默认上阵精灵保留各自原有非万变星神；传入 ``initial_plan`` 时
      从该方案继续局部搜索（供星神/星轨交替搜索复用）；
    - 每步尝试跨精灵交换槽位或用未占用的有效果星神替换一个槽位；
    - 保持副本不重复、同一精灵非万变槽不重复同类星神、万变槽固定；
    - 返回 None 表示该布阵没有任何可重分配的非万变星神槽位。
    """
    space = space or build_stargod_space(stage.get("own_stargod"))
    lineup_sids = {str(s) for _, s in state}
    baseline = stargod_plan_for_lineup(space, lineup_sids)
    if not baseline:
        return None
    initial = baseline
    if initial_plan is not None:
        initial = tuple(sorted((str(a), str(b)) for a, b in initial_plan))
        if not initial:
            initial = baseline
    cache: dict = {}
    g = guard if guard is not None else _EVAL_GUARD

    def evaluate(plan):
        sig = stargod_plan_signature(space, plan, sids=lineup_sids)
        if sig in cache:
            return cache[sig]
        st = dict(stage)
        st["own_stargod"] = stargod_for_plan(space, plan, sids=lineup_sids)
        r = _guarded_battle_eval(rules, st, state, enemy, policy=policy,
                                 max_rounds=max_rounds, attr_override=attr_override,
                                 battle_seed=battle_seed, guard=g)
        if r is None:
            return None
        cache[sig] = r
        return r

    cur = tuple(initial)
    cur_res = evaluate(cur)
    if cur_res is None:
        return None
    cur_key = search_key(cur_res)
    steps = 0
    while steps < max(0, int(max_steps)):
        if eval_budget is not None and len(cache) >= int(eval_budget):
            break
        if g is not None and g.exhausted:
            break
        best_plan, best_res, best_key = None, None, cur_key
        for nb in stargod_plan_neighbors(space, cur):
            if eval_budget is not None and len(cache) >= int(eval_budget):
                break
            r = evaluate(nb)
            if r is None:
                break
            k = search_key(r)
            if k > best_key:
                best_plan, best_res, best_key = nb, r, k
        if best_plan is None:
            break
        cur, cur_res, cur_key = best_plan, best_res, best_key
        steps += 1
    return {
        "available": True,
        "plan": [[a, b] for a, b in cur],
        "initialPlan": [[a, b] for a, b in initial],
        "res": cur_res,
        "steps": steps,
        "improved": steps > 0,
        "evaluations": len(cache),
        "budgetExhausted": bool(g and g.exhausted),
        "baselinePlan": [[a, b] for a, b in baseline],
        "initial": stargod_plan_audit(space, baseline),
        "audit": stargod_plan_audit(space, cur),
    }


def optimize_astrolabe_plan(state, rules, stage, enemy, policy="kill",
                            max_rounds=30, battle_seed=1, attr_override=None,
                            space=None, max_steps=6, eval_budget=None,
                            initial_plan=None, guard=None):
    """固定布阵后，搜索更优的星轨闪耀选择方案（仅面板外 chance 口径）。

    - 星轨闪耀只在同一只精灵自身各链的资深星迹间做合法子集选择；
    - 通过替换 ``own_effects.chance`` 中原 astrolabe 贡献参与战斗，避免重复叠加；
    - 传入 ``initial_plan`` 时从该方案继续局部搜索（供星神/星轨交替搜索复用）；
    - 元魂等阶/专属保持固定输入，不在此搜索；
    - 返回 None 表示上阵精灵都没有可搜索的星轨候选。
    """
    space = space or build_astrolabe_space(stage.get("own_astrolabe"))
    lineup_sids = {str(s) for _, s in state}
    baseline = astrolabe_plan_for_lineup(space, lineup_sids)
    if not any((space.get("sids") or {}).get(sid, {}).get("searchable") for sid in lineup_sids):
        return None
    initial = baseline
    if initial_plan is not None:
        initial = {str(sid): [str(k) for k in (keys or [])]
                   for sid, keys in initial_plan.items()}
        for sid in baseline:
            initial.setdefault(sid, list(baseline.get(sid) or []))
    base_effects = stage.get("own_effects") or {}
    own_astrolabe = stage.get("own_astrolabe") or {}
    cache: dict = {}
    g = guard if guard is not None else _EVAL_GUARD

    def evaluate(plan):
        sig = astrolabe_plan_signature(space, plan, sids=lineup_sids)
        if sig in cache:
            return cache[sig]
        st = dict(stage)
        st["own_effects"] = apply_astrolabe_plan_to_effects(
            base_effects, own_astrolabe, space, plan, sids=lineup_sids)
        st["own_astrolabe"] = astrolabe_for_plan(space, plan, sids=lineup_sids)
        r = _guarded_battle_eval(rules, st, state, enemy, policy=policy,
                                 max_rounds=max_rounds, attr_override=attr_override,
                                 battle_seed=battle_seed, guard=g)
        if r is None:
            return None
        cache[sig] = r
        return r

    cur = {sid: list(initial.get(sid) or []) for sid in sorted(initial)}
    cur_res = evaluate(cur)
    if cur_res is None:
        return None
    cur_key = search_key(cur_res)
    steps = 0
    while steps < max(0, int(max_steps)):
        if eval_budget is not None and len(cache) >= int(eval_budget):
            break
        if g is not None and g.exhausted:
            break
        best_plan, best_res, best_key = None, None, cur_key
        for nb in astrolabe_plan_neighbors(space, cur):
            if eval_budget is not None and len(cache) >= int(eval_budget):
                break
            r = evaluate(nb)
            if r is None:
                break
            k = search_key(r)
            if k > best_key:
                best_plan, best_res, best_key = nb, r, k
        if best_plan is None:
            break
        cur, cur_res, cur_key = best_plan, best_res, best_key
        steps += 1
    return {
        "available": True,
        "plan": {sid: list(keys) for sid, keys in sorted(cur.items())},
        "initialPlan": {sid: list(keys) for sid, keys in sorted(initial.items())},
        "res": cur_res,
        "steps": steps,
        "improved": steps > 0,
        "evaluations": len(cache),
        "budgetExhausted": bool(g and g.exhausted),
        "baselinePlan": {sid: list(keys) for sid, keys in sorted(baseline.items())},
        "initial": astrolabe_plan_audit(space, baseline, sids=lineup_sids),
        "audit": astrolabe_plan_audit(space, cur, baseline, sids=lineup_sids),
    }


def _cap_eval_budget(*values):
    ints = [int(v) for v in values if v is not None]
    return min(ints) if ints else None


def optimize_joint_loadout(state, rules, stage, enemy, policy="kill",
                           max_rounds=30, battle_seed=1, attr_override=None,
                           stargod_space=None, astrolabe_space=None,
                           stargod_max_steps=6, astrolabe_max_steps=6,
                           stargod_eval_budget=None, astrolabe_eval_budget=None,
                           joint_max_rounds=2, joint_eval_budget=1600, guard=None):
    """星神槽位重分配 + 星轨闪耀选择的交替坐标搜索。

    每轮先在当前星轨方案下优化星神，再在当前星神方案下优化星轨，
    直到一轮不再严格提升搜索评分、达到轮数上限或联合评估预算用尽。
    这是启发式坐标搜索，不宣称两系统联合全局最优。
    """
    sg_space = stargod_space or build_stargod_space(stage.get("own_stargod"))
    ast_space = astrolabe_space or build_astrolabe_space(stage.get("own_astrolabe"))
    lineup_sids = {str(s) for _, s in state}
    base_effects = stage.get("own_effects") or {}
    own_astrolabe = stage.get("own_astrolabe") or {}

    base_sg = stargod_plan_for_lineup(sg_space, lineup_sids) if sg_space else {}
    base_ast = astrolabe_plan_for_lineup(ast_space, lineup_sids) if ast_space else {}
    if not base_sg and not any((ast_space.get("sids") or {}).get(sid, {}).get("searchable")
                               for sid in lineup_sids):
        return None

    cur_sg = [tuple(x) for x in base_sg]
    cur_ast = {sid: list(keys) for sid, keys in base_ast.items()}

    def stage_for_sg(ast_plan):
        st = dict(stage)
        if ast_space and ast_plan:
            st["own_effects"] = apply_astrolabe_plan_to_effects(
                base_effects, own_astrolabe, ast_space, ast_plan, sids=lineup_sids)
            st["own_astrolabe"] = astrolabe_for_plan(ast_space, ast_plan, sids=lineup_sids)
        return st

    def stage_for_ast(sg_plan):
        st = dict(stage)
        if sg_space and sg_plan:
            st["own_stargod"] = stargod_for_plan(sg_space, sg_plan, sids=lineup_sids)
        return st

    # 初始结果（双方都取账号当前配置）
    g = guard if guard is not None else _EVAL_GUARD
    init_stage = stage_for_sg(cur_ast)
    init_stage["own_stargod"] = stargod_for_plan(sg_space, cur_sg, sids=lineup_sids)
    initial_res = _guarded_battle_eval(rules, init_stage, state, enemy, policy=policy,
                                       max_rounds=max_rounds, attr_override=attr_override,
                                       battle_seed=battle_seed, guard=g)
    if initial_res is None:
        return None
    initial_key = search_key(initial_res)
    best_key = initial_key
    best_res = initial_res
    best_sg_opt, best_ast_opt = None, None
    total_evals = 0
    rounds_done = 0
    improving_rounds = 0

    for _rnd in range(max(0, int(joint_max_rounds))):
        if g is not None and g.exhausted:
            break
        remaining = (int(joint_eval_budget) - total_evals) if joint_eval_budget is not None else None
        if remaining is not None and remaining <= 0:
            break
        prev_key = best_key
        rounds_done += 1

        # 1) 固定当前星轨，优化星神
        sg_opt = optimize_stargod_plan(
            state, rules, stage_for_sg(cur_ast), enemy, policy=policy,
            max_rounds=max_rounds, battle_seed=battle_seed,
            attr_override=attr_override, space=sg_space,
            max_steps=stargod_max_steps,
            eval_budget=_cap_eval_budget(stargod_eval_budget, remaining),
            initial_plan=cur_sg, guard=g,
        )
        if sg_opt:
            cur_sg = [tuple(x) for x in sg_opt.get("plan") or []]
            total_evals += int(sg_opt.get("evaluations") or 0)

        remaining = (int(joint_eval_budget) - total_evals) if joint_eval_budget is not None else None
        ast_opt = None
        final_res = sg_opt.get("res") if sg_opt else None
        # 2) 固定当前星神，优化星轨
        if remaining is None or remaining > 0:
            ast_opt = optimize_astrolabe_plan(
                state, rules, stage_for_ast(cur_sg), enemy, policy=policy,
                max_rounds=max_rounds, battle_seed=battle_seed,
                attr_override=attr_override, space=ast_space,
                max_steps=astrolabe_max_steps,
                eval_budget=_cap_eval_budget(astrolabe_eval_budget, remaining),
                initial_plan=cur_ast, guard=g,
            )
            if ast_opt:
                cur_ast = {str(sid): [str(k) for k in (keys or [])]
                           for sid, keys in (ast_opt.get("plan") or {}).items()}
                total_evals += int(ast_opt.get("evaluations") or 0)
                final_res = ast_opt.get("res")
        if final_res is None:
            break
        final_key = search_key(final_res)
        if final_key >= prev_key:
            best_key, best_res = final_key, final_res
            if sg_opt:
                best_sg_opt = sg_opt
            if ast_opt:
                best_ast_opt = ast_opt
        if final_key <= prev_key:
            break
        improving_rounds += 1

    # 若预算在优化过程中用完前还没有任何方案对象，至少给出基线方案审计
    if best_sg_opt is None and base_sg:
        best_sg_opt = {
            "available": True,
            "plan": [[a, b] for a, b in cur_sg],
            "res": best_res,
            "steps": 0,
            "improved": False,
            "evaluations": 0,
            "audit": stargod_plan_audit(sg_space, tuple(cur_sg)),
        }
    if best_ast_opt is None and base_ast:
        best_ast_opt = {
            "available": True,
            "plan": {sid: list(keys) for sid, keys in sorted(cur_ast.items())},
            "res": best_res,
            "steps": 0,
            "improved": False,
            "evaluations": 0,
            "audit": astrolabe_plan_audit(ast_space, cur_ast, sids=lineup_sids),
        }
    return {
        "available": True,
        "mode": "alternating",
        "rounds": rounds_done,
        "improvingRounds": improving_rounds,
        "maxRounds": int(joint_max_rounds),
        "improved": best_key > initial_key,
        "evaluations": total_evals,
        "evalBudget": joint_eval_budget,
        "initialKey": list(initial_key),
        "finalKey": list(best_key),
        "res": best_res,
        "budgetExhausted": bool(g and g.exhausted),
        "stargod_plan": best_sg_opt,
        "astrolabe_plan": best_ast_opt,
    }


# ---------------------------------------------------------------------------
def render_grid(state: tuple, rules: dict) -> list[str]:
    """3×3 文本阵型（0-2 上排 / 3-5 中排 / 6-8 下排）。"""
    by_cell = dict(state)
    rows = []
    for r in range(3):
        cells = []
        for c in range(3):
            idx = r * 3 + c
            sid = by_cell.get(idx)
            if sid is None:
                cells.append(f"[{idx}: 空]")
            else:
                short = rules["spirits"][sid]["name"].split("·")[-1]
                cells.append(f"[{idx}: {short}]")
        rows.append("  ".join(cells))
    return rows



def _file_sha256(path: str | None) -> str | None:
    if not path or not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _profile_meta(args) -> dict:
    return {
        "panelFile": args.panel_file,
        "panelSha256": _file_sha256(args.panel_file),
        "stargodFile": args.stargod_file,
        "stargodSha256": _file_sha256(args.stargod_file),
        "astrolabeFile": args.astrolabe_file,
        "astrolabeSha256": _file_sha256(args.astrolabe_file),
        "yuanhunFile": args.yuanhun_file,
        "yuanhunSha256": _file_sha256(args.yuanhun_file),
        "effectsFile": args.effects_file,
        "effectsSha256": _file_sha256(args.effects_file),
        "stargodModeling": (
            "星神属性已包含在实际面板，不重复叠；当前仅额外模拟开局气势"
            "（气吞山河/气贯星河）与面板外概率属性；star_gods 为本次模拟采用的账号星神配置"
        ),
        "astrolabeSearch": {
            "enabled": bool(getattr(args, "astrolabe_search", False)),
            "maxSteps": getattr(args, "astrolabe_max_steps", None),
            "topK": getattr(args, "astrolabe_top_k", None),
            "evalBudget": getattr(args, "astrolabe_eval_budget", None),
            "yuanhunFixed": True,
        },
        "jointSearch": {
            "enabled": bool(getattr(args, "stargod_search", False)
                            and getattr(args, "astrolabe_search", False)),
            "maxRounds": getattr(args, "joint_max_rounds", None),
            "topK": getattr(args, "joint_top_k", None),
            "evalBudget": getattr(args, "joint_eval_budget", None),
        },
        "seedSweep": {
            "battleSeeds": getattr(args, "battle_seeds", None),
            "topK": getattr(args, "seed_top_k", None),
        },
        "stargodSearch": {
            "enabled": bool(getattr(args, "stargod_search", False)),
            "maxSteps": getattr(args, "stargod_max_steps", None),
            "topK": getattr(args, "stargod_top_k", None),
            "evalBudget": getattr(args, "stargod_eval_budget", None),
            "modeling": (
                "--stargod-search 开启时在固定布阵上搜索星神槽位重分配；"
                "只重分配非万变槽且模拟面板外效果，六维属性率随拆卸变化未建模；"
                "默认 fixed 仍使用 stargod-file 原配置"
            ),
        },
        "astrolabeModeling": (
            "星轨（天迹星轮）属性已含在实际面板；选中星迹的面板外概率属性汇总在 effects.json.chance，"
            "astrolabe 为本次模拟采用的选中星迹/突破状态配置"
        ),
        "yuanhunModeling": (
            "元魂属性与等阶的六维加成已含在实际面板；元魂等阶的面板外概率属性汇总在 effects.json.chance，"
            "yuanhun 为本次模拟采用的元魂槽位/等阶配置"
        ),
        "chanceModeling": (
            "暴击/防暴/命中/闪避/破击/格挡为面板外概率属性，按 battle_seed 固定种子掷骰："
            "暴击率-防暴率、闪避率-命中率、格挡率-破击率均截断到[0,1]；"
            "闪避使本次攻击落空，格挡使本次伤害减半，暴击按(2+暴伤提升)倍结算；"
            "显式[暴击蓄力]必暴不受防暴率抵扣；同种子同输入可复现"
        ),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="奥奇传说 布阵求解器")
    ap.add_argument("--stage", default="wen1", help="关卡文件（sim/stages/<stage>.json）")
    ap.add_argument("--stage-file", default=None, help="直接从仓库外 JSON 路径加载关卡草稿（优先于 --stage）")
    ap.add_argument("--own", default=None, help="我方候选池：逗号分隔的精灵 id，覆盖 stage.own_pool")
    ap.add_argument("--own-file", default=None, help="我方候选池 JSON 文件（sid 列表 / {own_pool:[...]}）")
    ap.add_argument("--owned-file", default=None,
                    help="账号拥有清单 aoqi-owned.json（默认自动取候选池同目录或仓库上级）；用于校验契约兽归属")
    ap.add_argument("--allow-model-assumptions", action="store_true",
                    help="保留 transform 可达占位模型的候选（默认候选阶段预剔除，避免模拟后才发现 model_assumption_exercised）")
    ap.add_argument("--pool-top", type=int, default=0,
                    help="按账号战力（无则图鉴战力）预筛候选池前 N 只；0=不预筛；契约配对固定保留")
    ap.add_argument("--enemy", default=None, help="敌阵覆盖：'0:319150,1:319059,...'（cell:sid）")
    ap.add_argument("--panel-file", default=None, help="己方实际面板覆盖 JSON：{sid: {life, pa, pd, ma, md, speed}}")
    ap.add_argument("--flags-file", default=None, help="己方初始 flag JSON：{sid: [flag, ...]} 或 {sid: {flag: 层数}}")
    ap.add_argument("--stargod-file", default=None, help="己方星神槽位 JSON：{sid: [{name, level, ...}]}（由 scripts/aoqi-sim-profile.py 导出）")
    sg_mode = ap.add_mutually_exclusive_group()
    sg_mode.add_argument("--stargod-search", dest="stargod_search", action="store_true",
                         help="开启星神配置搜索变量：固定布阵下重分配非万变星神槽位（仅模拟面板外效果）")
    sg_mode.add_argument("--stargod-fixed", dest="stargod_search", action="store_false",
                         help="固定使用 --stargod-file 原有星神配置（默认）")
    ap.set_defaults(stargod_search=False)
    ap.add_argument("--stargod-max-steps", type=int, default=6,
                    help="星神重分配的局部搜索步数上限（默认 6）")
    ap.add_argument("--stargod-top-k", type=int, default=1,
                    help="只对排前 K 个布阵结果做星神重分配（默认 1）")
    ap.add_argument("--stargod-eval-budget", type=int, default=800,
                    help="星神重分配最多评估多少种不同效果配置（默认 800）")
    ast_mode = ap.add_mutually_exclusive_group()
    ast_mode.add_argument("--astrolabe-search", dest="astrolabe_search", action="store_true",
                          help="开启星轨闪耀选择搜索：在上阵精灵各自已点亮资深星迹中重选闪耀链（仅面板外 chance）")
    ast_mode.add_argument("--astrolabe-fixed", dest="astrolabe_search", action="store_false",
                          help="固定使用 --astrolabe-file 原有星轨配置（默认）")
    ap.set_defaults(astrolabe_search=False)
    ap.add_argument("--astrolabe-max-steps", type=int, default=6,
                    help="星轨闪耀选择的局部搜索步数上限（默认 6）")
    ap.add_argument("--astrolabe-top-k", type=int, default=1,
                    help="只对排前 K 个布阵结果做星轨选择搜索（默认 1）")
    ap.add_argument("--astrolabe-eval-budget", type=int, default=800,
                    help="星轨选择最多评估多少种不同 chance 配置（默认 800）")
    ap.add_argument("--joint-top-k", type=int, default=None,
                    help="同时开启星神与星轨搜索时，对排前 K 个布阵结果做交替联合搜索（默认取星神/星轨 top-k 较大值）")
    ap.add_argument("--joint-max-rounds", type=int, default=2,
                    help="星神/星轨交替坐标搜索最多几轮（默认 2）")
    ap.add_argument("--joint-eval-budget", type=int, default=1600,
                    help="交替联合搜索两系统合计最多评估多少场（默认 1600）")
    ap.add_argument("--astrolabe-file", default=None, help="己方星轨配置 JSON：{sid: {selected: [...], chance: {...}}}（由 scripts/aoqi-sim-profile.py 导出）")
    ap.add_argument("--yuanhun-file", default=None, help="己方元魂等阶 JSON：{sid: {slots: [...], chance: {...}}}（由 scripts/aoqi-sim-profile.py 导出）")
    ap.add_argument("--effects-file", default=None, help="己方非面板效果 JSON：{sid: {mods: [[dealt/taken, 值], ...], chance: {...}}}（由 scripts/aoqi-sim-profile.py 导出）")
    ap.add_argument("--slots", type=int, default=None,
                    help="上阵数量，默认读 stage.constraints.own_slots；传 --summon-pair 时默认在此基础上+1")
    ap.add_argument("--summon-pair", default=None,
                    help="契约配对：召唤师模型sid:契约兽模型sid（如 OWNER_SID:CONTRACT_SID）；"
                         "固定 cell1=召唤师、cell2=契约兽，候选池缺契约兽时自动补入")
    ap.add_argument("--policy", default="kill", choices=["kill", "threat", "soul", "random", "column"])
    ap.add_argument("--affix", type=int, default=None, choices=list(range(10)),
                    help="己方百变阵加成（阵法属性）id：0=无，1..9 见 sim/affix.py")
    ap.add_argument("--affix-search", action="store_true",
                    help="布阵求解后对前 --affix-top-k 个候选用 --battle-seed 比较 1..9 号百变阵加成并选最佳")
    ap.add_argument("--affix-top-k", type=int, default=3,
                    help="--affix-search 参与比较的候选数（默认 3）")
    ap.add_argument("--gate-search", action="store_true",
                    help="布阵搜索同时按 --battle-seeds 基础门禁与敌方双攻敏感性（默认 1.5x/2.0x）"
                         "排序并输出 gate 审计；当前只支持固定星神/星轨/百变阵配置")
    ap.add_argument("--gate-mults", default="1.5,2.0",
                    help="--gate-search 的敌方攻击倍率列表（默认 1.5,2.0）")
    ap.add_argument("--restarts", type=int, default=8)
    ap.add_argument("--seed", type=int, default=7, help="搜索起点/扰动随机种子（不影响战斗掷骰）")
    ap.add_argument("--battle-seed", type=int, default=1, help="战斗概率掷骰种子（同种子同布阵可复现）")
    ap.add_argument("--battle-seeds", default=None,
                    help="最终候选方案多 seed 复评：逗号分隔 seed 列表（如 1,2,3）；不传则只用 --battle-seed")
    ap.add_argument("--seed-top-k", type=int, default=3,
                    help="对排前多少最终候选方案做多 seed 复评（默认 3）")
    ap.add_argument("--seed-jobs", type=int, default=0,
                    help="多 seed 复评并行进程数（默认 min(4,任务数)，1=顺序）")
    ap.add_argument("--threshold", type=int, default=None,
                    help="存活门槛覆盖（累计[龙之力]类关卡）；默认取关卡 rule.pass_survive_num，0 表示只看胜负")
    ap.add_argument("--max-rounds", type=int, default=30)
    ap.add_argument("--max-evals", type=int, default=None,
                    help="整轮求解模拟场次上限（达到后停止新增模拟并保留当前最优）")
    ap.add_argument("--time-limit", type=float, default=None,
                    help="整轮求解墙钟时限（秒，含最终多 seed 复评；到点停止新增模拟并保留当前结果）")
    ap.add_argument("--progress-every", type=int, default=0,
                    help="每累计 N 场模拟向 stderr 输出一次进度（默认 0 不输出）")
    ap.add_argument("--prune-assumption-uses", action="store_true",
                    help="一旦实际出手触发 model_assumptions 立即中止该场并标记剪枝")
    ap.add_argument("--out", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.max_evals is not None and args.max_evals < 0:
        raise SystemExit("--max-evals 不能为负数")
    if args.progress_every < 0:
        raise SystemExit("--progress-every 不能为负数")
    if args.time_limit is not None and args.time_limit <= 0:
        raise SystemExit("--time-limit 必须大于 0")
    global _EVAL_GUARD
    _EVAL_GUARD = EvalGuard(args.max_evals, args.progress_every,
                           args.prune_assumption_uses, time_limit=args.time_limit)
    battle_seeds = None
    if args.battle_seeds:
        try:
            battle_seeds = [int(x.strip()) for x in args.battle_seeds.split(",") if x.strip()]
        except ValueError:
            raise SystemExit("--battle-seeds 需要逗号分隔的整数种子，例如 1,2,3")
        if not battle_seeds:
            raise SystemExit("--battle-seeds 至少需要一个整数种子")
    args.battle_seeds = battle_seeds
    gate_mults = parse_attack_mults(args.gate_mults) if args.gate_search else ()
    if args.gate_search and (args.affix_search or args.stargod_search or args.astrolabe_search):
        raise SystemExit(
            "--gate-search 当前只支持固定星神/星轨/百变阵配置，不能与 "
            "--stargod-search / --astrolabe-search / --affix-search 同用；"
            "百变阵请用 --affix 指定")

    rules = load_rules()          # sim/models/：一只精灵一个模型文件
    if args.stage_file:
        if not os.path.exists(args.stage_file):
            raise SystemExit(f"找不到关卡文件：{args.stage_file}")
        stage = load_json(args.stage_file)
    else:
        stage = load_stage(args.stage)
    if args.affix is not None:
        if args.affix_search:
            raise SystemExit("--affix 与 --affix-search 不能同时使用")
        stage["own_affix"] = int(args.affix)
    stage["own_affix"] = normalize_affix_id(stage.get("own_affix"))
    if args.affix_search and args.affix_top_k <= 0:
        raise SystemExit("--affix-top-k 必须大于 0")
    if args.threshold is not None:
        if args.threshold < 0:
            raise SystemExit("--threshold 不能为负数")
        survive_threshold = int(args.threshold)
        threshold_source = "cli"
    else:
        stage_threshold = int((stage.get("rule") or {}).get("pass_survive_num") or 0)
        survive_threshold = stage_threshold
        threshold_source = "stage.rule.pass_survive_num" if stage_threshold > 0 else "none"
    if args.panel_file:
        with open(args.panel_file, "r", encoding="utf-8") as f:
            stage["own_panel"] = {str(k): v for k, v in json.load(f).items()}
    if args.flags_file:
        with open(args.flags_file, "r", encoding="utf-8") as f:
            stage["own_flags"] = {str(k): v for k, v in json.load(f).items()}
    if args.stargod_file:
        with open(args.stargod_file, "r", encoding="utf-8") as f:
            stage["own_stargod"] = {str(k): v for k, v in json.load(f).items()}
    if args.stargod_search and not stage.get("own_stargod"):
        raise SystemExit("--stargod-search 需要同时提供 --stargod-file（含账号星神槽位）")
    if args.astrolabe_file:
        with open(args.astrolabe_file, "r", encoding="utf-8") as f:
            stage["own_astrolabe"] = {str(k): v for k, v in json.load(f).items()}
    if args.yuanhun_file:
        with open(args.yuanhun_file, "r", encoding="utf-8") as f:
            stage["own_yuanhun"] = {str(k): v for k, v in json.load(f).items()}
    if args.effects_file:
        with open(args.effects_file, "r", encoding="utf-8") as f:
            stage["own_effects"] = {str(k): v for k, v in json.load(f).items()}
    if args.astrolabe_search and not stage.get("own_astrolabe"):
        raise SystemExit("--astrolabe-search 需要同时提供 --astrolabe-file（含账号星轨配置与候选）")
    if args.astrolabe_search and not stage.get("own_effects"):
        raise SystemExit("--astrolabe-search 需要同时提供 --effects-file（用于替换星轨 chance，避免漏算/重复）")
    if args.astrolabe_search and not any(
            isinstance(a, dict) and isinstance(a.get("candidates"), list)
            for a in (stage.get("own_astrolabe") or {}).values()):
        raise SystemExit("--astrolabe-search 需要 astrolabe.json 含 candidates（请用新版 scripts/aoqi-sim-profile.py 重新导出）")
    if args.enemy:
        enemy = parse_enemy(args.enemy)
    else:
        enemy = [(e["cell"], e["sid"]) for e in stage["enemy"]]

    if args.own and args.own_file:
        raise SystemExit("--own 和 --own-file 只能给一个")
    if args.pool_top < 0:
        raise SystemExit("--pool-top 不能为负数")
    if args.own:
        pool = parse_own(args.own)
    elif args.own_file:
        pool = load_own_file(args.own_file)
    else:
        pool = list(stage["own_pool"])
    if args.owned_file and not os.path.isfile(args.owned_file):
        raise SystemExit(f"找不到账号拥有清单：{args.owned_file}")
    owned_path = args.owned_file or find_owned_file(args.own_file)
    owned_info = load_owned_contracts(owned_path)

    summon_pair = parse_summon_pair(args.summon_pair)
    stage_pairs = stage_contract_pairs(stage)
    auto_stage_pair = False
    if summon_pair:
        stage["own_contracts"] = [{"owner": summon_pair[0], "contract": summon_pair[1]}]
    elif len(stage_pairs) == 1:
        summon_pair = stage_pairs[0]
        auto_stage_pair = True
    elif len(stage_pairs) > 1:
        raise SystemExit(
            "关卡 own_contracts 包含多个配对，请用 --summon-pair 明确指定："
            + "、".join(f"{o}:{c}" for o, c in stage_pairs))
    pool = ensure_summon_pair_pool(pool, rules, summon_pair)
    validate_pool_contracts(pool, rules, summon_pair, owned_info)
    pool_loaded = len(pool)
    risk_info = collect_assumption_risks(rules, stage, pool)
    assumption_excluded = risk_info["excluded"]
    assumption_retained = []
    if assumption_excluded and not getattr(args, "allow_model_assumptions", False):
        excluded_sids = {x["sid"] for x in assumption_excluded}
        if summon_pair:
            for member, label in ((summon_pair[0], "召唤师"), (summon_pair[1], "契约兽")):
                if str(member) in excluded_sids:
                    raise SystemExit(
                        f"契约配对{label} {member} 的模型存在占位假设（transform 可达），"
                        "默认候选阶段预剔除；补齐模型或显式加 --allow-model-assumptions")
        kept = [sid for sid in pool if str(sid) not in excluded_sids]
        if len(kept) < len(pool):
            assumption_excluded = [x for x in assumption_excluded if x["sid"] in excluded_sids]
        pool = kept
    elif assumption_excluded:
        assumption_retained = assumption_excluded
        assumption_excluded = []
    base_slots = args.slots if args.slots is not None else int(
        (stage.get("constraints") or {}).get("own_slots", 7))
    slots = int(base_slots) + (1 if (summon_pair and args.slots is None and not auto_stage_pair) else 0)
    if summon_pair and slots < 2:
        raise SystemExit("--summon-pair 至少需要 2 个上阵位")
    if len(pool) < slots:
        raise SystemExit(
            f"候选池按占位模型预剔除后仅剩 {len(pool)} 只，少于上阵位 {slots}；"
            "需补齐这些模型或使用 --allow-model-assumptions 保留候选")
    pool_before_top = len(pool)
    if args.pool_top > 0:
        pool = trim_pool(pool, rules, args.pool_top, summon_pair=summon_pair, owned_info=owned_info,
                         panel_sids=set((stage.get("own_panel") or {}).keys()))
    max_sm = int((stage.get("constraints") or {}).get("max_soul_masters", 1))
    validate_pool(rules, pool, slots)

    default_state = tuple(sorted((e["cell"], e["sid"]) for e in stage.get("own_default") or []))
    if len(default_state) != slots or any(s not in pool for _, s in default_state):
        default_state = None
    if default_state is not None and summon_pair:
        default_state = with_pair_lock(default_state, summon_pair)
    rng = random.Random(args.seed)
    t0 = time.time()

    if summon_pair:
        n_combos = math.comb(len(pool) - 2, slots - 2)
    else:
        n_combos = math.comb(len(pool), slots)
    n_variants = 1
    for s in pool:
        v = (stage.get("attr_variants") or {}).get(s)
        if v:
            n_variants *= len(v)
    use_enum = n_combos * min(n_variants, 2) <= ENUM_LIMIT

    def _make_ev(cls, **kw):
        ev = cls(rules, stage, enemy, policy=args.policy,
                 max_rounds=args.max_rounds, battle_seed=args.battle_seed, **kw)
        if gate_mults:
            ev = GateEvaluator(ev, rules, stage, enemy, policy=args.policy,
                               max_rounds=args.max_rounds, battle_seed=args.battle_seed,
                               guard=_EVAL_GUARD, mults=gate_mults,
                               base_seeds=battle_seeds, threshold=survive_threshold,
                               pool_mode=(cls is PoolEvaluator))
        return ev

    results = []
    if use_enum:
        # 小候选池：枚举候选配置，各自爬山
        base_ev = _make_ev(Evaluator)
        base = base_ev(default_state) if default_state else None
        if base is not None and not args.quiet:
            print(f"【基线】截图原阵：{fmt(base)}")
        for cfg in make_configs(rules, stage, pool=pool, slots=slots, summon_pair=summon_pair):
            ev = _make_ev(Evaluator, attr_override=cfg["attr_override"])
            sids = cfg["sids"]
            if default_state:
                starts = start_states_from_default(default_state, sids, slots, rng, args.restarts,
                                                   summon_pair=summon_pair)
            else:
                starts = [random_state(sids, rng, summon_pair=summon_pair)
                          for _ in range(args.restarts + 1)]
            if summon_pair:
                # random_state 保证配对锁定；这里再防御性校验，避免后续调参误放普通站位。
                fixed_starts = []
                for st in starts:
                    st = with_pair_lock(st, summon_pair)
                    if st is not None:
                        fixed_starts.append(st)
                starts = fixed_starts
            best_state, best_res = None, None
            for st in starts:
                s, r = hill_climb(st, ev)
                if best_res is None or search_key(r) > search_key(best_res):
                    best_state, best_res = s, r
            results.append({"tag": cfg["tag"], "sids": sids, "state": best_state,
                            "res": best_res, "attr_override": cfg["attr_override"],
                            "calls": ev.calls})
            if not args.quiet:
                print(f"【{cfg['tag']}】最佳 {fmt(best_res)}  (评估 {ev.calls} 场)")
    else:
        # 大候选池：不做组合枚举，直接在池子上爬山（换人 / 换位 / 挪空格）
        ev = _make_ev(PoolEvaluator)
        nbr = lambda st: pool_neighbours(st, pool, rules, max_sm, summon_pair=summon_pair)  # noqa: E731
        total_starts = max(1, args.restarts)
        best_state, best_res = None, None
        elites: list[tuple[tuple, dict]] = []
        for idx in range(total_starts):
            if default_state and idx == 0:
                st = default_state
            elif best_state is not None and idx >= max(1, total_starts // 2):
                # 后半程改用「局部最优 + 多步扰动」的迭代局部搜索，而不是纯随机重开
                st = perturb_state(best_state, pool, rules, max_sm, rng, moves=2,
                                   summon_pair=summon_pair)
            else:
                st = random_feasible_state(pool, slots, rules, max_sm, rng,
                                           summon_pair=summon_pair)
            s, r = hill_climb(st, ev, nbr)
            elites.append((s, r))
            if best_res is None or search_key(r) > search_key(best_res):
                best_state, best_res = s, r
        # 局部最优之间做交叉强化：组合两个高分阵的精灵，再各自爬山
        if args.restarts >= 4 and len(elites) >= 4:
            elites.sort(key=lambda x: search_key(x[1]), reverse=True)
            seen = {best_state}
            for i in range(min(3, len(elites) - 1)):
                a = elites[0][0]
                b = elites[i + 1][0]
                child = crossover_states(a, b, rules, max_sm, rng, summon_pair=summon_pair)
                if child in seen:
                    child = perturb_state(b, pool, rules, max_sm, rng, moves=2,
                                          summon_pair=summon_pair)
                if child in seen:
                    continue
                seen.add(child)
                s, r = hill_climb(child, ev, nbr)
                if search_key(r) > search_key(best_res):
                    best_state, best_res = s, r
        best_attr = best_res.get("_attr", {})
        best_res = {k: v for k, v in best_res.items() if k != "_attr"}
        results.append({"tag": f"池上爬山（{len(pool)} 选 {slots}）",
                        "sids": tuple(s for _, s in best_state), "state": best_state,
                        "res": best_res, "attr_override": best_attr,
                        "calls": ev.calls})
        if not args.quiet:
            print(f"【池上爬山】最佳 {fmt(best_res)}  (评估 {ev.calls} 场)")

    stargod_space = build_stargod_space(stage.get("own_stargod")) if args.stargod_search else None
    if args.stargod_search:
        if not stargod_space.get("slots"):
            raise SystemExit("--stargod-search 的 --stargod-file 里没有可重分配的非万变星神槽位")
    astrolabe_space = build_astrolabe_space(stage.get("own_astrolabe")) if args.astrolabe_search else None
    if args.astrolabe_search:
        if not astrolabe_space.get("sids"):
            raise SystemExit("--astrolabe-search 的 --astrolabe-file 为空")
    joint_enabled = bool(args.stargod_search and args.astrolabe_search)
    joint_top_k = None
    if joint_enabled:
        joint_top_k = (args.joint_top_k if args.joint_top_k is not None
                       else max(1, int(args.stargod_top_k), int(args.astrolabe_top_k)))
        args.joint_top_k = joint_top_k
        planned = set()
        for _ in range(len(results)):
            todo = [r for r in results[:max(0, int(joint_top_k))]
                    if id(r) not in planned]
            if not todo:
                break
            for r in todo:
                planned.add(id(r))
                opt = optimize_joint_loadout(
                    r["state"], rules, stage, enemy, policy=args.policy,
                    max_rounds=args.max_rounds, battle_seed=args.battle_seed,
                    attr_override=r.get("attr_override"),
                    stargod_space=stargod_space, astrolabe_space=astrolabe_space,
                    stargod_max_steps=args.stargod_max_steps,
                    astrolabe_max_steps=args.astrolabe_max_steps,
                    stargod_eval_budget=args.stargod_eval_budget,
                    astrolabe_eval_budget=args.astrolabe_eval_budget,
                    joint_max_rounds=args.joint_max_rounds,
                    joint_eval_budget=args.joint_eval_budget,
                )
                if not opt:
                    continue
                if opt.get("stargod_plan"):
                    r["stargod_plan"] = opt["stargod_plan"]
                if opt.get("astrolabe_plan"):
                    r["astrolabe_plan"] = opt["astrolabe_plan"]
                r["joint_loadout"] = {
                    "mode": opt.get("mode"),
                    "rounds": opt.get("rounds"),
                    "improvingRounds": opt.get("improvingRounds"),
                    "maxRounds": opt.get("maxRounds"),
                    "improved": bool(opt.get("improved")),
                    "evaluations": opt.get("evaluations"),
                    "evalBudget": opt.get("evalBudget"),
                    "initialKey": opt.get("initialKey"),
                    "finalKey": opt.get("finalKey"),
                }
                if search_key(opt["res"]) > search_key(r["res"]):
                    r["res"] = opt["res"]
            results.sort(key=lambda x: search_key(x["res"]), reverse=True)
    else:
        if args.stargod_search:
            planned = set()
            for _ in range(len(results)):
                todo = [r for r in results[:max(0, int(args.stargod_top_k))]
                        if id(r) not in planned]
                if not todo:
                    break
                for r in todo:
                    planned.add(id(r))
                    opt = optimize_stargod_plan(
                        r["state"], rules, stage, enemy, policy=args.policy,
                        max_rounds=args.max_rounds, battle_seed=args.battle_seed,
                        attr_override=r.get("attr_override"), space=stargod_space,
                        max_steps=args.stargod_max_steps,
                        eval_budget=args.stargod_eval_budget,
                    )
                    if not opt:
                        continue
                    r["stargod_plan"] = opt
                    if search_key(opt["res"]) > search_key(r["res"]):
                        r["res"] = opt["res"]
                results.sort(key=lambda x: search_key(x["res"]), reverse=True)
        else:
            results.sort(key=lambda x: search_key(x["res"]), reverse=True)
        if args.astrolabe_search:
            for r in results[:max(0, int(args.astrolabe_top_k))]:
                ast_stage = dict(stage)
                if r.get("stargod_plan") and stargod_space:
                    plan_sg = [tuple(x) for x in r["stargod_plan"].get("plan") or []]
                    ast_stage["own_stargod"] = stargod_for_plan(stargod_space, plan_sg,
                                                                sids={str(s) for _, s in r["state"]})
                opt = optimize_astrolabe_plan(
                    r["state"], rules, ast_stage, enemy, policy=args.policy,
                    max_rounds=args.max_rounds, battle_seed=args.battle_seed,
                    attr_override=r.get("attr_override"), space=astrolabe_space,
                    max_steps=args.astrolabe_max_steps,
                    eval_budget=args.astrolabe_eval_budget,
                )
                if not opt:
                    continue
                r["astrolabe_plan"] = opt
                if search_key(opt["res"]) > search_key(r["res"]):
                    r["res"] = opt["res"]
        results.sort(key=lambda x: search_key(x["res"]), reverse=True)

    # 百变阵加成搜索：对前 K 个候选比较 1..9 号加成，不改变未开启时的旧输出。
    affix_search_meta = None
    if args.affix_search and results:
        results.sort(key=lambda x: search_key(x["res"]), reverse=True)
        top_n = min(len(results), max(1, int(args.affix_top_k)))
        affix_incomplete = False
        for r in results[:top_n]:
            picked = pick_best_affix(
                r, rules, stage, enemy, args,
                stargod_space=stargod_space if "stargod_space" in locals() else None,
                astrolabe_space=astrolabe_space if "astrolabe_space" in locals() else None,
                battle_seeds=battle_seeds, threshold=survive_threshold)
            r["calls"] = int(r.get("calls") or 0) + int(picked.get("calls") or 0)
            audit = {k: picked.get(k) for k in
                     ("chosen", "chosenDesc", "incomplete", "criterion", "rankKey",
                      "base", "options")}
            r["affix_search"] = audit
            if picked.get("chosen") is not None:
                r["affix"] = int(picked["chosen"])
            if picked.get("res"):
                r["res"] = picked["res"]
            if picked.get("incomplete"):
                affix_incomplete = True
        def _candidate_pre_sweep_key(item: dict):
            audit = item.get("affix_search") or {}
            rank = audit.get("rankKey")
            if isinstance(rank, list) and rank:
                return (1, tuple(rank), search_key(item.get("res") or {}))
            return (0, (), search_key(item.get("res") or {}))

        results.sort(key=_candidate_pre_sweep_key, reverse=True)
        affix_search_meta = {
            "enabled": True,
            "topK": top_n,
            "incomplete": affix_incomplete,
            "criterion": "seed_sweep robustKey on --battle-seeds (or --battle-seed); ties keep lower affix id",
        }

    # 最终候选多 seed 复评：--gate-search 已在搜索中评估全部 --battle-seeds，
    # 这里直接汇总每个结果的基础 seed 行，不重复模拟；未开启 gate-search 时保持原逻辑。
    if battle_seeds and gate_mults:
        wanted = set(int(x) for x in battle_seeds)
        for r in results:
            gate = (r.get("res") or {}).get("gate")
            seed_rows = (gate or {}).get("seedRows") if isinstance(gate, dict) else None
            if seed_rows:
                per_seed = [row for row in seed_rows if int(row.get("seed")) in wanted]
                r["seed_sweep"] = summarize_seed_sweep(battle_seeds, per_seed)
        results.sort(key=robust_search_key, reverse=True)
    elif battle_seeds:
        sweep_top = max(0, min(int(args.seed_top_k), len(results)))
        candidates = [
            {k: results[idx].get(k) for k in
             ("state", "stargod_plan", "astrolabe_plan", "attr_override", "affix")}
            for idx in range(sweep_top)
        ]
        seed_tasks: list[dict] = []
        seed_meta: list[tuple[int, int]] = []
        skipped_meta: list[tuple[int, int, str]] = []
        guard = _EVAL_GUARD
        deadline = guard.deadline if guard is not None else None
        prune = bool(guard is not None and guard.prune_assumption_uses)
        all_pairs = [(idx, sd) for idx in range(sweep_top) for sd in battle_seeds]
        planned_jobs = int(args.seed_jobs) if args.seed_jobs and args.seed_jobs > 0 else min(4, len(all_pairs))
        use_pool = planned_jobs > 1 and len(all_pairs) > 1

        def _skip_reason() -> str:
            return "time_limit_exceeded" if (guard is not None and guard.timed_out) else "eval_budget_exhausted"

        def _seed_payload(idx: int, sd: int) -> dict:
            return {
                "r": candidates[idx], "seed": sd, "rules": rules,
                "stage": stage, "enemy": enemy, "policy": args.policy,
                "max_rounds": args.max_rounds,
                "stargod_space": stargod_space, "astrolabe_space": astrolabe_space,
                "deadline": deadline, "stop_on_assumption": prune,
            }

        per_result: dict[int, list[dict]] = {idx: [] for idx in range(sweep_top)}
        if not use_pool:
            for idx, sd in all_pairs:
                if guard is not None and not guard.begin():
                    skipped_meta.append((idx, sd, _skip_reason()))
                    continue
                res_sd = _seed_sweep_worker(_seed_payload(idx, sd))
                if res_sd.get("skipped"):
                    reason = str(res_sd.get("reason") or "time_limit_exceeded")
                    if guard is not None:
                        guard.release(reason)
                    skipped_meta.append((idx, sd, reason))
                    continue
                if guard is not None:
                    guard.record(res_sd)
                per_result[idx].append({"seed": sd, **_seed_res_summary(res_sd)})
        else:
            for idx, sd in all_pairs:
                if guard is not None and not guard.begin():
                    skipped_meta.append((idx, sd, _skip_reason()))
                    continue
                seed_meta.append((idx, sd))
                seed_tasks.append(_seed_payload(idx, sd))
            ctx = None
            shared_context = None
            pool_tasks = seed_tasks
            if seed_tasks:
                try:
                    ctx = multiprocessing.get_context("fork")
                except ValueError:
                    ctx = None
                if ctx is not None:
                    shared_context = {
                        "rules": rules, "stage": stage, "enemy": enemy,
                        "policy": args.policy, "max_rounds": args.max_rounds,
                        "stargod_space": stargod_space, "astrolabe_space": astrolabe_space,
                        "candidates": candidates, "deadline": deadline,
                        "stop_on_assumption": prune,
                    }
                    pool_tasks = [{"index": idx, "seed": sd} for idx, sd in seed_meta]
                pool_kwargs = {"max_workers": min(planned_jobs, len(seed_tasks)), "mp_context": ctx}
                if shared_context is not None:
                    pool_kwargs["initializer"] = _seed_sweep_init
                    pool_kwargs["initargs"] = (shared_context,)
                with concurrent.futures.ProcessPoolExecutor(**pool_kwargs) as executor:
                    for meta, res_sd in zip(seed_meta, executor.map(_seed_sweep_worker, pool_tasks)):
                        if res_sd.get("skipped"):
                            reason = str(res_sd.get("reason") or "time_limit_exceeded")
                            if guard is not None:
                                guard.release(reason)
                            skipped_meta.append((meta[0], meta[1], reason))
                            continue
                        if guard is not None:
                            guard.record(res_sd)
                        per_result[meta[0]].append({"seed": meta[1], **_seed_res_summary(res_sd)})
        for idx, sd, reason in skipped_meta:
            per_result[idx].append({"seed": sd, "skipped": True, "reason": reason,
                                    "winner": None, "score": None,
                                    "assumptionCount": 0})
        for idx, r in enumerate(results[:sweep_top]):
            r["seed_sweep"] = summarize_seed_sweep(battle_seeds, per_result[idx])
        results.sort(key=robust_search_key, reverse=True)
        if skipped_meta and guard is not None and guard.progress_every:
            print(f"[solve] 多 seed 复评预算/时限耗尽，跳过 {len(skipped_meta)} 场",
                  file=sys.stderr, flush=True)
    if not args.quiet:
        for r in results:
            if r.get("joint_loadout"):
                jl = r["joint_loadout"]
                print(f"星神/星轨交替（{r['tag']}）：{jl.get('rounds')} 轮，"
                      f"提升 {jl.get('improvingRounds')} 轮，合计评估 {jl.get('evaluations')} 场")
            if r.get("stargod_plan"):
                sp = r["stargod_plan"]
                print(f"星神重配（{r['tag']}）：移动 {sp['audit']['movedCount']} 槽，"
                      f"步数 {sp['steps']}，评估 {sp['evaluations']} 场")
            if r.get("astrolabe_plan"):
                ap = r["astrolabe_plan"]
                print(f"星轨闪耀（{r['tag']}）：调整 {ap['audit']['changedCount']} 只，"
                      f"步数 {ap['steps']}，评估 {ap['evaluations']} 场")
            if r.get("seed_sweep"):
                agg = r["seed_sweep"]["aggregate"]
                print(f"多 seed 复评（{r['tag']}）：胜 {agg['winCount']}/{agg['count']}，"
                      f"均分 {agg['scoreMean']:.2f}，最低 {agg['scoreMin']:.2f}")
            gate = (r.get("res") or {}).get("gate")
            if isinstance(gate, dict):
                print(f"门禁敏感性（{r['tag']}）：基础 {gate['baseClearedCount']}/{gate['baseTotal']}，"
                      f"敌方双攻 {gate['sensitivityCleared']}/{gate['sensitivityTotal']}，"
                      f"allSafe={gate.get('allSafe')}")
        print()
        print("=" * 64)
        total_calls = sum(r.get("calls", 0) for r in results)
        verdict = unmodeled_rule_verdict(stage) or solution_verdict(results, threshold=survive_threshold)
        print(f"搜索完成：{time.time() - t0:.1f}s，累计模拟 {total_calls} 场")
        if survive_threshold > 0:
            print(f"存活门槛：{survive_threshold}（来源：{threshold_source}）")
        if not verdict["solution_found"]:
            print(f"结论：{verdict['verdict']}（未找到可行布阵）— {verdict['note']}")
        for i, r in enumerate(results, 1):
            print(f"\n#{i} {r['tag']}  score={r['res']['score']}  {fmt(r['res'])}")
            for line in render_grid(r["state"], rules):
                print("    " + line)

    if args.out:
        verdict = unmodeled_rule_verdict(stage) or solution_verdict(results, threshold=survive_threshold)
        own_stargod = stage.get("own_stargod") or {}
        own_astrolabe = stage.get("own_astrolabe") or {}
        own_yuanhun = stage.get("own_yuanhun") or {}
        out_results = []
        for r in results:
            result_own_stargod = own_stargod
            sg_out = None
            sp = r.get("stargod_plan")
            if sp and stargod_space:
                plan = [tuple(x) for x in sp.get("plan") or []]
                result_own_stargod = stargod_for_plan(stargod_space, plan)
                sg_out = {
                    "mode": "search",
                    "improved": bool(sp.get("improved")),
                    "steps": sp.get("steps"),
                    "evaluations": sp.get("evaluations"),
                    "evalBudget": args.stargod_eval_budget,
                    "plan": sp.get("plan"),
                    "initial": sp.get("initial"),
                    "audit": sp.get("audit"),
                }
            result_own_astrolabe = own_astrolabe
            ast_out = None
            ap = r.get("astrolabe_plan")
            if ap and astrolabe_space:
                ast_out = {
                    "mode": "search",
                    "improved": bool(ap.get("improved")),
                    "steps": ap.get("steps"),
                    "evaluations": ap.get("evaluations"),
                    "evalBudget": args.astrolabe_eval_budget,
                    "plan": ap.get("plan"),
                    "initial": ap.get("initial"),
                    "audit": ap.get("audit"),
                }
                result_own_astrolabe = astrolabe_for_plan(
                    astrolabe_space, ap.get("plan") or {},
                    sids={str(s) for _, s in r["state"]})
            fixed_affix = stage.get("own_affix") if not args.affix_search else None
            result_affix = int(r.get("affix") if r.get("affix") is not None
                               else (fixed_affix or 0))
            out_results.append({
                "tag": r["tag"],
                "state": [list(x) for x in r["state"]],
                "res": r["res"],
                "affix": result_affix,
                "ownAffix": affix_info(result_affix),
                "affix_search": r.get("affix_search"),
                "star_gods": lineup_stargod_config(r["state"], result_own_stargod),
                "stargod_search": sg_out,
                "astrolabe": lineup_astrolabe_config(r["state"], result_own_astrolabe),
                "astrolabe_search": ast_out,
                "joint_loadout": r.get("joint_loadout"),
                "seed_sweep": r.get("seed_sweep"),
                "yuanhun": lineup_yuanhun_config(r["state"], own_yuanhun),
                "yuanhun_search": {
                    "mode": "fixed",
                    "reason": "元魂等阶/专属 jobId/jobLevel 绑定账号与精灵，不假设跨精灵重分配；保留 effects 中原有 chance/mods",
                },
            })
        out = {
            "stage": args.stage,
            "rules": "sim/models",
            "policy": args.policy,
            "seed": args.seed,
            "battle_seed": args.battle_seed,
            "battle_seeds": battle_seeds,
            "seed_sweep_top_k": int(args.seed_top_k) if battle_seeds else None,
            "gateSearch": {
                "enabled": bool(gate_mults),
                "attackMults": list(gate_mults),
                "baseSeeds": (battle_seeds if battle_seeds else
                              ([args.battle_seed] if gate_mults else [])),
                "primarySeed": args.battle_seed if gate_mults else None,
                "searchEvaluatedAllSeeds": bool(gate_mults and battle_seeds),
                "criterion": ("allSafe > baseClearedCount > sensitivityCleared > complete > "
                              "winner/clean/score/damage" if gate_mults else None),
            },
            "survive_threshold": survive_threshold,
            "threshold_source": threshold_source,
            "restarts": args.restarts,
            "pool": pool,
            "pool_before_top": pool_before_top,
            "pool_top": int(args.pool_top) if args.pool_top > 0 else None,
            "owned_contracts_checked": bool(owned_info.get("available")),
            "slots": slots,
            "summon_pair": (
                {"owner": summon_pair[0], "contract": summon_pair[1],
                 "cells": {"owner": 1, "contract": 2}}
                if summon_pair else None
            ),
            "profile": _profile_meta(args),
            "ownAffix": affix_info(
                (stage.get("own_affix") if not args.affix_search
                 else (results[0].get("affix") if results and results[0].get("affix") is not None else 0))),
            "affixSearch": affix_search_meta or {
                "enabled": False,
                "topK": None,
                "incomplete": False,
                "criterion": None,
            },
            "solution_found": verdict["solution_found"],
            "verdict": verdict["verdict"],
            "verdict_note": verdict["note"],
            "blockReasons": verdict.get("blockReasons") or [],
            "assumptionExcluded": assumption_excluded,
            "assumptionRetained": assumption_retained,
            "stageAssumptionRisks": risk_info["stageRisks"],
            "candidateStats": {
                "poolLoaded": pool_loaded,
                "assumptionExcluded": len(assumption_excluded),
                "assumptionRetained": len(assumption_retained),
                "poolAfterAssumptionFilter": pool_loaded - len(assumption_excluded),
                "poolBeforeTop": pool_before_top,
                "poolAfterTop": len(pool),
                "slots": slots,
                "candidateConfigs": len(results),
                "simulationCalls": sum(int(r.get("calls") or 0) for r in results),
                "stageAssumptionRisks": len(risk_info["stageRisks"]),
            },
            "evalGuard": _EVAL_GUARD.summary() if _EVAL_GUARD is not None else None,
            "ruleUnmodeledEffects": (stage.get("rule") or {}).get("unmodeled_effects") or [],
            "enemy_build": enemy_build_config(stage, enemy, rules),
            "stargod_search": {
                "enabled": bool(args.stargod_search),
                "mode": "search" if args.stargod_search else "fixed",
                "maxSteps": args.stargod_max_steps if args.stargod_search else None,
                "topK": args.stargod_top_k if args.stargod_search else None,
                "evalBudget": args.stargod_eval_budget if args.stargod_search else None,
                "space": summarize_stargod_space(stargod_space) if stargod_space else None,
            },
            "astrolabe_search": {
                "enabled": bool(args.astrolabe_search),
                "mode": "search" if args.astrolabe_search else "fixed",
                "maxSteps": args.astrolabe_max_steps if args.astrolabe_search else None,
                "topK": args.astrolabe_top_k if args.astrolabe_search else None,
                "evalBudget": args.astrolabe_eval_budget if args.astrolabe_search else None,
                "space": summarize_astrolabe_space(astrolabe_space) if astrolabe_space else None,
                "yuanhunSearch": {
                    "mode": "fixed",
                    "reason": "元魂等阶/专属当前不可作为跨精灵重分配变量；固定保留 effects 中的元魂 chance/mods",
                },
                "unmodeled": list(ASTROLABE_SEARCH_UNMODELED),
            },
            "joint_search": {
                "enabled": joint_enabled,
                "mode": "alternating" if joint_enabled else "off",
                "maxRounds": int(args.joint_max_rounds) if joint_enabled else None,
                "topK": joint_top_k if joint_enabled else None,
                "evalBudget": int(args.joint_eval_budget) if joint_enabled else None,
                "note": ("星神与星轨交替坐标搜索，整轮不再严格提升、达到轮数上限或联合预算即停；"
                         "属于启发式搜索，不宣称两系统联合全局最优"),
            },
            "seed_sweep": {
                "enabled": bool(battle_seeds),
                "seeds": battle_seeds,
                "topK": int(args.seed_top_k) if battle_seeds else None,
                "ranking": "winCount > cleanCount > -assumptionCount > scoreMin > scoreMean > damageMean > -heartMean" if battle_seeds else None,
                "incomplete": any((r.get("seed_sweep") or {}).get("incomplete")
                                  for r in out_results if isinstance(r.get("seed_sweep"), dict)),
            },
            "results": out_results,
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        if not args.quiet:
            print(f"\n已写出 {args.out}")
    return 0


def _seed_res_summary(res: dict) -> dict:
    uses = list(res.get("model_assumption_uses") or [])
    return {
        "winner": res.get("winner"),
        "score": res.get("score"),
        "survive_a": res.get("survive_a"),
        "alive_a": res.get("alive_a"),
        "alive_b": res.get("alive_b"),
        "rounds": res.get("rounds"),
        "heart": res.get("heart"),
        "damage_dealt_a": res.get("damage_dealt_a"),
        "a_hp_frac": res.get("a_hp_frac"),
        "b_hp_frac": res.get("b_hp_frac"),
        "assumptionCount": len(uses),
        "model_assumption_uses": uses,
    }


def summarize_seed_sweep(seeds: list[int], per_seed: list[dict]) -> dict:
    completed = [p for p in per_seed if not p.get("skipped")]
    skipped = [p for p in per_seed if p.get("skipped")]
    scores = [float(p.get("score") or 0.0) for p in completed]
    damages = [float(p.get("damage_dealt_a") or 0.0) for p in completed]
    hearts = [float(p.get("heart") or 0.0) for p in completed]
    wins = sum(1 for p in completed if p.get("winner") == "A")
    assumption_counts = [int(p.get("assumptionCount", _assumption_count(p))) for p in completed]
    assumption_count = sum(assumption_counts)
    clean_count = sum(1 for c in assumption_counts if c == 0)
    score_mean = round(sum(scores) / len(scores), 6) if scores else 0.0
    damage_mean = round(sum(damages) / len(damages), 6) if damages else 0.0
    heart_mean = round(sum(hearts) / len(hearts), 6) if hearts else 0.0
    score_min = round(min(scores), 6) if scores else 0.0
    score_max = round(max(scores), 6) if scores else 0.0
    aggregate = {
        "count": len(per_seed),
        "completedCount": len(completed),
        "skippedCount": len(skipped),
        "incomplete": bool(skipped),
        "winCount": wins,
        "cleanCount": clean_count,
        "assumptionCount": assumption_count,
        "scoreMean": score_mean,
        "scoreMin": score_min,
        "scoreMax": score_max,
        "damageMean": damage_mean,
        "heartMean": heart_mean,
        "robustKey": [wins, clean_count, -assumption_count, score_min, score_mean,
                      damage_mean, -heart_mean],
    }
    return {"seeds": list(seeds), "perSeed": per_seed, "aggregate": aggregate,
            "incomplete": bool(skipped),
            "skippedSeeds": [{"seed": p.get("seed"), "reason": p.get("reason")} for p in skipped]}


def _gate_rank_prefix(res: dict | None) -> tuple:
    gate = (res or {}).get("gate") if isinstance((res or {}).get("gate"), dict) else None
    if not gate:
        return ()
    return (1 if gate.get("allSafe") else 0,
            int(gate.get("baseClearedCount") or 0),
            int(gate.get("sensitivityCleared") or 0),
            1 if gate.get("complete") else 0)


def robust_search_key(r: dict) -> tuple:
    sweep = r.get("seed_sweep")
    res = r.get("res") or {}
    prefix = _gate_rank_prefix(res)
    if isinstance(sweep, dict):
        agg = sweep.get("aggregate") or {}
        base = (int(agg.get("winCount") or 0), int(agg.get("cleanCount") or 0),
                -int(agg.get("assumptionCount") or 0),
                float(agg.get("scoreMin") or 0.0),
                float(agg.get("scoreMean") or 0.0), float(agg.get("damageMean") or 0.0),
                -float(agg.get("heartMean") or 0.0))
        return prefix + base
    score = float(res.get("score") or 0.0)
    uses = _assumption_count(res)
    base = (1 if res.get("winner") == "A" else 0, 1 if uses == 0 else 0, -uses,
            score, score, float(res.get("damage_dealt_a") or 0.0),
            -float(res.get("heart") or 0.0))
    return prefix + base


def evaluate_result_with_plans(r: dict, seed: int, rules: dict, stage: dict,
                               enemy, policy: str = "kill", max_rounds: int = 30,
                               stargod_space: dict | None = None,
                               astrolabe_space: dict | None = None,
                               stop_on_assumption: bool = False,
                               deadline: float | None = None,
                               affix: int | None = None) -> dict:
    """按结果最终星神/星轨方案、百变阵加成与给定 battle seed 重跑一场战斗。"""
    st = dict(stage)
    if affix is None:
        affix = r.get("affix")
    if affix is not None:
        st["own_affix"] = normalize_affix_id(affix)
    lineup_sids = {str(s) for _, s in r["state"]}
    if r.get("stargod_plan") and stargod_space:
        plan_sg = [tuple(x) for x in r["stargod_plan"].get("plan") or []]
        st["own_stargod"] = stargod_for_plan(stargod_space, plan_sg, sids=lineup_sids)
    if r.get("astrolabe_plan") and astrolabe_space:
        plan_ast = r["astrolabe_plan"].get("plan") or {}
        st["own_effects"] = apply_astrolabe_plan_to_effects(
            stage.get("own_effects") or {}, stage.get("own_astrolabe") or {},
            astrolabe_space, plan_ast, sids=lineup_sids)
        st["own_astrolabe"] = astrolabe_for_plan(astrolabe_space, plan_ast, sids=lineup_sids)
    res = Battle(rules, st, list(r["state"]), enemy, policy=policy,
                 max_rounds=max_rounds, attr_override=r.get("attr_override"),
                 seed=seed, stop_on_assumption=bool(stop_on_assumption),
                 deadline=deadline).score()
    if res.get("deadline_exceeded"):
        return res
    if stop_on_assumption and res.get("model_assumption_uses"):
        res = dict(res)
        res["score"] = -1e15
        res["winner"] = None
        res["pruned"] = True
        res["prune_reason"] = "model_assumption_used"
    return res


def pick_best_affix(r: dict, rules: dict, stage: dict, enemy, args,
                     stargod_space: dict | None = None,
                     astrolabe_space: dict | None = None,
                     battle_seeds: list[int] | None = None,
                     threshold: int = 0) -> dict:
    """对单个候选依次模拟 1..9 号百变阵加成，按多种子稳健键选最佳（平手保留较小 id）。"""
    guard = _EVAL_GUARD
    deadline = guard.deadline if guard is not None else None
    prune = bool(guard is not None and guard.prune_assumption_uses)
    seeds = list(battle_seeds) if battle_seeds else [int(args.battle_seed)]
    primary_seed = int(args.battle_seed) if int(args.battle_seed) in seeds else seeds[0]
    rows: list[dict] = []
    best_id: int | None = None
    best_key: tuple | None = None
    best_res: dict | None = None
    calls = 0
    incomplete = False
    for aid in range(1, 10):
        per_seed: list[dict] = []
        primary_res: dict | None = None
        affix_incomplete = False
        for seed in seeds:
            if guard is not None and not guard.begin():
                incomplete = True
                affix_incomplete = True
                break
            res = evaluate_result_with_plans(
                r, seed, rules, stage, enemy, policy=args.policy,
                max_rounds=args.max_rounds, stargod_space=stargod_space,
                astrolabe_space=astrolabe_space, stop_on_assumption=prune,
                deadline=deadline, affix=aid)
            if res.get("deadline_exceeded"):
                incomplete = True
                affix_incomplete = True
                if guard is not None:
                    guard.release("time_limit_exceeded")
                break
            if guard is not None:
                guard.record(res)
            calls += 1
            per_seed.append({"seed": seed, **_seed_res_summary(res)})
            if seed == primary_seed:
                primary_res = res
        if affix_incomplete or primary_res is None:
            incomplete = True
            break
        sweep = summarize_seed_sweep(seeds, per_seed)
        agg = sweep["aggregate"]
        wins = int(agg.get("winCount") or 0)
        qualified = sum(
            1 for p in per_seed
            if p.get("winner") == "A"
            and (threshold <= 0 or int(p.get("survive_a") or 0) >= threshold)
        )
        rank_key = (qualified, wins, int(agg.get("cleanCount") or 0),
                    -int(agg.get("assumptionCount") or 0),
                    float(agg.get("scoreMin") or 0.0),
                    float(agg.get("scoreMean") or 0.0),
                    float(agg.get("damageMean") or 0.0),
                    -float(agg.get("heartMean") or 0.0))
        rows.append({
            "id": aid, "desc": affix_info(aid)["desc"],
            "seeds": seeds,
            "qualifiedCount": qualified,
            "winCount": wins,
            "cleanCount": int(agg.get("cleanCount") or 0),
            "scoreMin": agg.get("scoreMin"),
            "scoreMean": agg.get("scoreMean"),
            "damageMean": agg.get("damageMean"),
            "heartMean": agg.get("heartMean"),
            "robustKey": list(agg.get("robustKey") or []),
            "winner": primary_res.get("winner"), "score": primary_res.get("score"),
            "rounds": primary_res.get("rounds"),
            "damage_dealt_a": primary_res.get("damage_dealt_a"),
            "a_hp_frac": primary_res.get("a_hp_frac"),
            "b_hp_frac": primary_res.get("b_hp_frac"),
            "perSeed": per_seed,
        })
        if best_key is None or rank_key > best_key:
            best_id, best_key, best_res = aid, rank_key, primary_res
    base = r.get("res") or {}
    return {
        "chosen": best_id,
        "chosenDesc": affix_info(best_id)["desc"] if best_id is not None else None,
        "res": best_res,
        "rankKey": list(best_key) if best_key is not None else None,
        "calls": calls,
        "incomplete": incomplete or best_id is None,
        "criterion": "seed_sweep robustKey on --battle-seeds (or --battle-seed); ties keep lower affix id",
        "base": {
            "winner": base.get("winner"), "score": base.get("score"),
            "rounds": base.get("rounds"), "damage_dealt_a": base.get("damage_dealt_a"),
        },
        "options": rows,
    }


def _skipped_seed_sweep_result(seed: int, reason: str) -> dict:
    return {
        "seed": seed, "skipped": True, "reason": reason, "skipReason": reason,
        "winner": None, "score": None, "assumptionCount": 0,
        "survive_a": 0, "alive_a": 0, "alive_b": 0, "rounds": 0,
        "heart": 0, "damage_dealt_a": 0.0, "a_hp_frac": 0.0, "b_hp_frac": 0.0,
        "model_assumption_uses": [],
    }


_SEED_SWEEP_CONTEXT = None


def _seed_sweep_init(context: dict) -> None:
    """fork 进程池 initializer：每个 worker 继承一次共享关卡/候选上下文。"""
    global _SEED_SWEEP_CONTEXT
    _SEED_SWEEP_CONTEXT = context


def _seed_sweep_worker(payload: dict) -> dict:
    """供多进程池调用的单候选单 seed 复评入口；到点未开始则标记 skipped。"""
    ctx = _SEED_SWEEP_CONTEXT
    deadline = payload.get("deadline")
    if deadline is None and ctx is not None:
        deadline = ctx.get("deadline")
    if deadline is not None and time.time() >= float(deadline):
        return _skipped_seed_sweep_result(payload["seed"], "time_limit_exceeded")
    prune = payload.get("stop_on_assumption")
    if prune is None and ctx is not None:
        prune = ctx.get("stop_on_assumption")
    prune = bool(prune)
    if ctx is not None and "index" in payload and "r" not in payload:
        r = (ctx.get("candidates") or [])[int(payload["index"])]
        res = evaluate_result_with_plans(
            r, payload["seed"], ctx["rules"], ctx["stage"], ctx["enemy"],
            policy=ctx["policy"], max_rounds=ctx["max_rounds"],
            stargod_space=ctx.get("stargod_space"),
            astrolabe_space=ctx.get("astrolabe_space"),
            stop_on_assumption=prune, deadline=deadline,
        )
    else:
        rules = payload.get("rules")
        if rules is None and ctx is not None:
            rules = ctx.get("rules")
        res = evaluate_result_with_plans(
            payload["r"], payload["seed"], rules, payload["stage"], payload["enemy"],
            policy=payload["policy"], max_rounds=payload["max_rounds"],
            stargod_space=payload.get("stargod_space"),
            astrolabe_space=payload.get("astrolabe_space"),
            stop_on_assumption=prune, deadline=deadline,
        )
    if res.get("deadline_exceeded"):
        return _skipped_seed_sweep_result(payload["seed"], "time_limit_exceeded")
    return res


def _result_qualifies(res: dict, threshold: int) -> bool:
    if (res or {}).get("winner") != "A":
        return False
    if threshold <= 0:
        return True
    try:
        return int(res.get("survive_a") or 0) >= threshold
    except (TypeError, ValueError):
        return False


def _seed_sweep_qualified(sw: dict, threshold: int) -> tuple[int, int, int]:
    """返回 (满足胜负+门槛的 seed 数, winner==A 的 seed 数, 总 seed 数)。"""
    seeds = sw.get("seeds") or []
    total = len(seeds)
    per_seed = sw.get("perSeed") or []
    wins = sum(1 for p in per_seed if p.get("winner") == "A")
    if threshold <= 0:
        agg = sw.get("aggregate") or {}
        wins_agg = int(agg.get("winCount") or wins)
        return wins_agg, wins_agg, total
    qualified = sum(1 for p in per_seed
                    if p.get("winner") == "A"
                    and int(p.get("survive_a") or 0) >= threshold)
    return qualified, wins, total


def unmodeled_rule_verdict(stage: dict) -> dict | None:
    """关卡存在尚未建模的官方规则条款时，求解结论标记为不完整规则模型而不是无解。"""
    gaps = (stage.get("rule") or {}).get("unmodeled_effects") or []
    if not gaps:
        return None
    texts = []
    for g in gaps:
        if isinstance(g, dict):
            texts.append(str(g.get("text") or g.get("kind") or g))
        else:
            texts.append(str(g))
    return {
        "solution_found": False,
        "verdict": "incomplete_rule_model",
        "note": ("官方关卡规则存在尚未建模的条款：" + "；".join(texts)
                 + "。本轮求解结果不能当作无解，也不能据此确认或发起挑战；先补齐规则参数/引擎建模。"),
        "blockReasons": [{
            "code": "incomplete_rule_model",
            "message": "关卡规则存在尚未建模条款，不能据此判定无解或发起挑战",
            "ruleGaps": texts,
        }],
    }


def _sweep_assumptions(sw: dict) -> int:
    agg = sw.get("aggregate") or {}
    if "assumptionCount" in agg:
        return int(agg.get("assumptionCount") or 0)
    per_seed = sw.get("perSeed") or []
    return sum(int(p.get("assumptionCount", _assumption_count(p))) for p in per_seed)


def solution_verdict(results: list[dict], threshold: int = 0) -> dict:
    """汇总搜索是否找到满足关卡胜利条件（及可选存活门槛）的布阵。

    注意：求解器是启发式搜索，``no_solution_found`` 只表示在本轮候选池、
    模型、敌方配置、种子与重启次数下没有找到合格布阵，不等同于数学证明
    该关无解；有 ``seed_sweep`` 复评结果时，只有复评的全部 seed 都同时满足
    胜负与存活门槛才记为 solved，部分达标会明确标注为未稳健达标。
    threshold>0 时（如累计[龙之力]类关卡的 pass_survive_num），要求
    ``winner == "A"`` 且 ``survive_a >= threshold``，与 confirm 口径对齐。
    任何复评或候选实际触发了 ``model_assumptions``（占位倍率等），都不能
    判 solved，而返回 ``incomplete_model``，与 confirm 的 model_gaps 门禁对齐。
    ``blockReasons`` 给出结构化阻断原因，便于 prepare/上层门禁直接消费。
    """
    threshold = max(0, int(threshold or 0))
    threshold_note = f"且存活达到门槛 {threshold}" if threshold > 0 else ""

    def reason(code: str, message: str, **detail) -> dict:
        out = {"code": code, "message": message}
        out.update(detail)
        return out

    swept = [r for r in results if isinstance(r.get("seed_sweep"), dict)]
    if swept:
        robust = []
        robust_sens_incomplete = []
        robust_sens_risk = []
        assumption_bound = []
        partial = []
        partial_details = []
        any_win_below_threshold = False
        for r in swept:
            sw = r["seed_sweep"]
            qualified, wins, total = _seed_sweep_qualified(sw, threshold)
            if total > 0 and qualified == total:
                if _sweep_assumptions(sw) == 0:
                    sens_state = _sensitivity_state(r.get("res"))
                    if sens_state == "incomplete":
                        robust_sens_incomplete.append(r)
                    elif sens_state == "risk":
                        robust_sens_risk.append(r)
                    else:
                        robust.append(r)
                else:
                    assumption_bound.append(r)
            elif qualified > 0:
                partial.append(r)
                partial_details.append({
                    "tag": r.get("tag"), "qualifiedSeeds": qualified,
                    "totalSeeds": total, "threshold": threshold,
                })
            elif wins > 0 and threshold > 0:
                any_win_below_threshold = True
        if robust:
            return {
                "solution_found": True,
                "verdict": "solved",
                "note": f"至少一个候选方案在复评的全部 battle seed 下满足胜利条件{threshold_note}，且全程未触发占位模型。",
                "blockReasons": [],
            }
        if robust_sens_incomplete:
            tags = [r.get("tag") for r in robust_sens_incomplete]
            return {
                "solution_found": False,
                "verdict": "incomplete_sensitivity",
                "note": ("存在复评全部 seed 过关的布阵，但敌方攻击敏感性复测未完成"
                         "（预算/时限不足），不能当作已确认方案。"),
                "blockReasons": [reason(
                    "sensitivity_incomplete",
                    "敌方攻击敏感性复测未完成，不能确认",
                    candidateTags=tags, threshold=threshold)],
            }
        if robust_sens_risk:
            tags = [r.get("tag") for r in robust_sens_risk]
            rows = [(r.get("res") or {}).get("enemy_attack_sensitivity") or []
                    for r in robust_sens_risk]
            return {
                "solution_found": False,
                "verdict": "sensitivity_risk",
                "note": ("存在复评全部 seed 过关的布阵，但敌方双攻 1.5x/2.0x 敏感性复测"
                         "未全部通过，按 confirm 门禁不能当作已确认方案。"),
                "blockReasons": [reason(
                    "sensitivity_risk",
                    "敌方攻击敏感性复测未全部通过，按 confirm 门禁不能确认",
                    candidateTags=tags, sensitivity=rows, threshold=threshold)],
            }
        incomplete_sweeps = [r for r in swept if (r.get("seed_sweep") or {}).get("incomplete")]
        if incomplete_sweeps:
            details = [{"tag": r.get("tag"),
                        "skippedSeeds": (r.get("seed_sweep") or {}).get("skippedSeeds") or []}
                       for r in incomplete_sweeps]
            return {
                "solution_found": False,
                "verdict": "incomplete_seed_sweep",
                "note": ("多 seed 复评因模拟预算或墙钟时限未完成，被跳过的 seed 不等于通过；"
                         "本轮不能当作已找到稳健布阵，也不能据此判定无解。"),
                "blockReasons": [reason(
                    "seed_sweep_incomplete",
                    "多 seed 复评未在预算/时限内完成，不能确认稳健过关",
                    candidates=details)],
            }
        if assumption_bound:
            tags = [r.get("tag") for r in assumption_bound]
            return {
                "solution_found": False,
                "verdict": "incomplete_model",
                "note": ("存在在复评的全部 seed 下过关的布阵，但实际触发了模型占位假设"
                         "（model_assumption_uses），按 confirm 门禁不能当作已确认；"
                         "需补齐该模型或换用不触发假设的布阵。"),
                "blockReasons": [reason(
                    "model_assumption_exercised",
                    "复评过关的布阵触发了模型占位假设，不能作为已确认方案",
                    candidateTags=tags, threshold=threshold)],
            }
        if partial:
            return {
                "solution_found": False,
                "verdict": "no_solution_found",
                "note": (f"部分复评 seed 满足胜利条件{threshold_note}，但未在全部复评 seed 下复现，"
                         "不能当作稳健过关；也可能是其他布阵未进入复评范围或启发式搜索未覆盖，仍需复核。"),
                "blockReasons": [reason(
                    "seed_partial",
                    "部分复评 seed 满足胜利条件，但未在全部 seed 下复现",
                    threshold=threshold, candidates=partial_details)],
            }
        if any_win_below_threshold:
            return {
                "solution_found": False,
                "verdict": "no_solution_found",
                "note": (f"复评 seed 中有获胜记录但存活未达到门槛 {threshold}，"
                         "按 confirm 的累计存活门槛口径不算过关。"),
                "blockReasons": [reason(
                    "threshold_not_met",
                    f"复评 seed 中有获胜记录但存活未达到门槛 {threshold}",
                    threshold=threshold)],
            }
        return {
            "solution_found": False,
            "verdict": "no_solution_found",
            "note": (f"本轮搜索在复评的全部 seed 下均未找到满足胜利条件{threshold_note}的布阵；"
                     "可能是模型/候选池/敌方日志推断口径下本身无解，也可能是启发式搜索未覆盖，"
                     "不能直接当作已证明无解，也不能发挑战。"),
            "blockReasons": [reason(
                "no_qualifying_lineup",
                f"复评的全部 seed 下没有满足胜利条件{threshold_note}的布阵",
                threshold=threshold, candidates=len(swept))],
        }
    qualified_all = [r for r in results
                     if _result_qualifies(r.get("res") or {}, threshold)]
    qualified_clean = [r for r in qualified_all
                       if _assumption_count(r.get("res")) == 0]
    qualified_safe = [r for r in qualified_clean
                      if _sensitivity_state(r.get("res")) in ("none", "safe")]
    if qualified_safe:
        return {
            "solution_found": True,
            "verdict": "solved",
            "note": f"至少找到一个在本轮模拟中满足胜利条件{threshold_note}、且未触发占位模型的布阵。",
            "blockReasons": [],
        }
    sens_incomplete = [r for r in qualified_clean
                       if _sensitivity_state(r.get("res")) == "incomplete"]
    if sens_incomplete:
        tags = [r.get("tag") for r in sens_incomplete]
        return {
            "solution_found": False,
            "verdict": "incomplete_sensitivity",
            "note": ("存在满足胜利条件的布阵，但敌方攻击敏感性复测未完成"
                     "（预算/时限不足），不能当作已确认方案。"),
            "blockReasons": [reason(
                "sensitivity_incomplete",
                "敌方攻击敏感性复测未完成，不能确认",
                candidateTags=tags, threshold=threshold)],
        }
    sens_risk = [r for r in qualified_clean
                 if _sensitivity_state(r.get("res")) == "risk"]
    if sens_risk:
        tags = [r.get("tag") for r in sens_risk]
        rows = [(r.get("res") or {}).get("enemy_attack_sensitivity") or []
                for r in sens_risk]
        return {
            "solution_found": False,
            "verdict": "sensitivity_risk",
            "note": ("存在满足胜利条件的布阵，但敌方双攻 1.5x/2.0x 敏感性复测"
                     "未全部通过，按 confirm 门禁不能当作已确认方案。"),
            "blockReasons": [reason(
                "sensitivity_risk",
                "敌方攻击敏感性复测未全部通过，按 confirm 门禁不能确认",
                candidateTags=tags, sensitivity=rows, threshold=threshold)],
        }
    if qualified_all:
        tags = [r.get("tag") for r in qualified_all]
        return {
            "solution_found": False,
            "verdict": "incomplete_model",
            "note": ("存在满足胜利条件的布阵，但实际触发了模型占位假设"
                     "（model_assumption_uses），按 confirm 门禁不能当作已确认；"
                     "需补齐该模型或换用不触发假设的布阵。"),
            "blockReasons": [reason(
                "model_assumption_exercised",
                "满足胜利条件的布阵触发了模型占位假设，不能作为已确认方案",
                candidateTags=tags, threshold=threshold)],
        }
    any_winner = any((r.get("res") or {}).get("winner") == "A" for r in results)
    if any_winner and threshold > 0:
        return {
            "solution_found": False,
            "verdict": "no_solution_found",
            "note": (f"本轮有布阵获胜但存活未达到门槛 {threshold}，"
                     "按 confirm 的累计存活门槛口径不算过关。"),
            "blockReasons": [reason(
                "threshold_not_met",
                f"本轮有布阵获胜但存活未达到门槛 {threshold}",
                threshold=threshold)],
        }
    return {
        "solution_found": False,
        "verdict": "no_solution_found",
        "note": ("本轮搜索未找到满足胜利条件的布阵；可能是当前模型/候选池/敌方日志推断口径下"
                 "本身无解，也可能是启发式搜索未覆盖，不能直接当作已证明无解，也不能发挑战。"),
        "blockReasons": [reason(
            "no_qualifying_lineup",
            f"本轮搜索未找到满足胜利条件{threshold_note}的布阵",
            threshold=threshold, candidates=len(results))],
    }


def fmt(r: dict) -> str:
    w = {"A": "胜", "B": "负", "draw": "平"}[r["winner"]]
    return (f"{w} | {r['rounds']} 回合 | 己血 {r['a_hp_frac']:.0%} 敌血 {r['b_hp_frac']:.0%} | "
            f"存活 {r['alive_a']}:{r['alive_b']} | 伤害 {r.get('damage_dealt_a', 0):,.0f} | score {r['score']}")


if __name__ == "__main__":
    main()