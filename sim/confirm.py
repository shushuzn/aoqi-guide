#!/usr/bin/env python3
"""多关挑战的本地确认门禁（万化唯心/精英狩猎等）。

用途：在点击游戏内挑战前，用已建模规则逐关跑完并核对累计[龙之力]。
候选池只从现成账号扫描结果读取（scripts/aoqi-scan.py 生成的 own_pool 文件），
不写死候选池，也不在仓库里保存具体布阵或通关结论。

用法::

    # 1) 刷新拥有精灵候选池（不重新登录账号，只读 aoqi-owned.json）
    python3 scripts/aoqi-scan.py --regen-pool

    # 2) 单关搜索（求解器对万化唯心关卡自动按存活数打分）
    python3 sim/solve.py --stage wanhua1 --own-file aoqi-own-pool.json \\
        --panel-file aoqi-own-panels.json --out /tmp/wanhua1.json

    # 3) 七关汇总确认（lineups.json: {"wanhua1": [[cell, sid], ...], ...}）
    python3 sim/confirm.py --own-file aoqi-own-pool.json \\
        --panel-file aoqi-own-panels.json --lineup-file /tmp/lineups.json

可选：先跑 `solve.py --stargod-search` / `--astrolabe-search`，再用 `--stargod-plan-file` /
`--astrolabe-plan-file <solve输出>` 让确认按搜索出的星神槽位 / 星轨闪耀方案重算
（星神需同时给 `--stargod-file`，星轨需同时给 `--astrolabe-file` 与 `--effects-file`）；
不提供时行为与原来一致。

退出码：0=模拟通过且全队有实际面板覆盖（confirmed）；2=模拟未通过；
3=模拟通过但部分精灵仍用模型图鉴面板（provisional），不视为严格确认。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import glob
import hashlib
import json
import multiprocessing
import os
import re
import sys
import time

from affix import affix_info, normalize_affix_id
from enemy_build import enemy_build_config
from engine import STAT_KEYS, Battle, load_json, load_rules, load_stage, with_enemy_attack_mult
from loadout import (
    apply_astrolabe_plan_to_effects,
    astrolabe_for_plan,
    astrolabe_plan_audit,
    astrolabe_plan_for_lineup,
    build_astrolabe_space,
    lineup_astrolabe_config,
    lineup_yuanhun_config,
    valid_astrolabe_plan,
)
from log_events import opening_model_gaps
from owned_contracts import find_owned_file, format_contract_owner, load_owned_contracts
from stargod import (
    build_stargod_space,
    lineup_stargod_config,
    stargod_for_plan,
    stargod_plan_audit,
    valid_stargod_plan,
)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OWN_FILE = os.path.join(os.path.dirname(HERE), "aoqi-own-pool.json")


def parse_lineup(spec: str) -> list[tuple[int, str]]:
    """"0:sid,1:sid,..." → [(cell, sid), ...]；与 solve.py 的 --enemy 写法一致。"""
    out: list[tuple[int, str]] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        cell, sid = part.split(":", 1)
        out.append((int(cell), str(sid).strip()))
    return sorted(out)


def normalize_lineup(raw) -> list[tuple[int, str]]:
    if isinstance(raw, str):
        return parse_lineup(raw)
    if not isinstance(raw, list):
        raise SystemExit("lineup 必须是 [[cell, sid], ...] 或 'cell:sid,...'")
    out: list[tuple[int, str]] = []
    for item in raw:
        if isinstance(item, dict):
            out.append((int(item["cell"]), str(item["sid"])))
        else:
            out.append((int(item[0]), str(item[1])))
    return sorted(out)


def load_own_pool(path: str) -> list[str]:
    if not os.path.exists(path):
        raise SystemExit(f"找不到拥有精灵候选池：{path}；先执行 python3 scripts/aoqi-scan.py --regen-pool")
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
            raise SystemExit(f"{path}: 缺少 own_pool 字段（应由 scripts/aoqi-scan.py 生成）")
    if not isinstance(data, list):
        raise SystemExit(f"{path}: 需要 sid 列表")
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


def load_json_map(path: str | None, label: str) -> dict:
    if not path:
        return {}
    if not os.path.exists(path):
        raise SystemExit(f"找不到 {label}：{path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: 需要 JSON 对象，形如 {{sid: {{...}}}}")
    return {str(k): v for k, v in data.items()}


def discover_stages(names: str | None) -> list[str]:
    if names:
        return [x.strip() for x in names.split(",") if x.strip()]
    files = glob.glob(os.path.join(HERE, "stages", "wanhua*.json"))
    files.sort(key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0))
    if not files:
        raise SystemExit("sim/stages/ 下没有 wanhua*.json 关卡文件")
    return [os.path.splitext(os.path.basename(p))[0] for p in files]


def parse_summon_pair(spec: str | None) -> tuple[str, str] | None:
    """解析 --summon-pair 召唤师sid:契约兽sid。"""
    if not spec:
        return None
    parts = [x.strip() for x in str(spec).split(":")]
    if len(parts) != 2 or not all(parts) or parts[0] == parts[1]:
        raise SystemExit("--summon-pair 格式应为 召唤师sid:契约兽sid（例如 OWNER_SID:CONTRACT_SID）")
    return parts[0], parts[1]


def unmodeled_rule_gaps(stages: dict[str, dict]) -> dict[str, list]:
    """返回各关卡尚未建模的官方规则条款；非空时 confirm 不得给出 confirmed。"""
    gaps: dict[str, list] = {}
    for sid, stage in stages.items():
        eff = (stage.get("rule") or {}).get("unmodeled_effects") or []
        if eff:
            gaps[sid] = eff
    return gaps


def stage_contract_pairs(stage: dict) -> list[tuple[str, str]]:
    """读取关卡固定的 own_contracts 配对列表（去重）。"""
    out: list[tuple[str, str]] = []
    for spec in stage.get("own_contracts") or []:
        if not isinstance(spec, dict):
            continue
        owner, contract = str(spec.get("owner") or ""), str(spec.get("contract") or "")
        if owner and contract and (owner, contract) not in out:
            out.append((owner, contract))
    return out


def validate_pool_contracts(pool_list: list[str], rules: dict, summon_pair,
                            owned_info: dict | None, extra_contracts=None) -> list[str]:
    """有账号拥有清单时，拒绝候选池中不能单独上阵或配对错误的契约兽。"""
    if not owned_info or not owned_info.get("available"):
        return []
    contract_sids = set(owned_info.get("contract_sids") or [])
    if not contract_sids:
        return []
    sp = rules["spirits"]
    errs: list[str] = []
    pairs: list[tuple[str, str]] = []
    if summon_pair:
        pairs.append(tuple(summon_pair))
    for pair in extra_contracts or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            item = (str(pair[0]), str(pair[1]))
            if item[0] and item[1] and item not in pairs:
                pairs.append(item)
    allowed = {contract for _owner, contract in pairs}
    for sid in pool_list:
        if sid in contract_sids and sid not in allowed:
            name = sp.get(sid, {}).get("name") or owned_info.get("pet_by_sid", {}).get(sid, {}).get("name") or sid
            owner = (owned_info.get("contract_to_owner") or {}).get(sid)
            hint = f"，如确需使用请改用 --summon-pair {owner}:{sid}" if owner else ""
            errs.append(f"候选池包含契约兽 {sid}（{name}，{format_contract_owner(sid, owned_info)}），不能单独上阵{hint}")
    raw_pack = owned_info.get("pack_sids")
    pack_sids = set(raw_pack) if isinstance(raw_pack, list) else None
    if pack_sids is not None:
        for sid in pool_list:
            if sid not in pack_sids:
                name = sp.get(sid, {}).get("name") or owned_info.get("pet_by_sid", {}).get(sid, {}).get("name") or sid
                errs.append(f"候选池包含仓库中的精灵 {sid}（{name}），需先取回背包并重新扫描候选池")
    for pair in pairs:
        owner, contract = pair
        label_prefix = "--summon-pair" if summon_pair == pair else "own_contracts"
        if pack_sids is not None:
            for label, sid in (("配对召唤师", owner), ("契约兽", contract)):
                if sid not in pack_sids:
                    errs.append(f"{label} {sid} 在仓库中，需先取回背包并重新扫描")
        if owner in contract_sids:
            errs.append(f"配对召唤师 {owner} 本身是契约兽，不能作为召唤师上阵")
        mapped = (owned_info.get("contract_to_owner") or {}).get(contract)
        if mapped and mapped != owner:
            errs.append(f"契约兽 {contract} 实际契约于召唤师 {mapped}，与 {label_prefix} {owner}:{contract} 不一致")
        if contract not in contract_sids:
            owned_sids = set(owned_info.get("owned_sids") or [])
            if contract not in owned_sids:
                errs.append(f"契约兽 {contract} 不在账号拥有清单里，不能上阵")
            else:
                errs.append(f"{contract} 在账号拥有清单中不是契约兽，不能用 {label_prefix} 上阵")
    return errs


def validate_lineup(stage: dict, lineup: list[tuple[int, str]], pool: set[str], rules: dict,
                    summon_pair=None, slots_override: int | None = None,
                    owned_info: dict | None = None) -> list[str]:
    errs: list[str] = []
    base_slots = int((stage.get("constraints") or {}).get("own_slots", 7))
    if slots_override is not None:
        slots = int(slots_override)
    elif summon_pair:
        slots = base_slots + 1
    else:
        slots = base_slots
    if len(lineup) != slots:
        errs.append(f"需要上阵 {slots} 只，实际 {len(lineup)} 只")
    cells = [c for c, _ in lineup]
    if len(set(cells)) != len(cells) or any(c < 0 or c > 8 for c in cells):
        errs.append(f"站位格必须是 0..8 且不重复：{cells}")
    sp = rules["spirits"]
    max_sm = int((stage.get("constraints") or {}).get("max_soul_masters", 1))
    sm_count = sum(1 for _c, sid in lineup
                   if sid in sp and "通灵" in str(sp[sid].get("role") or ""))
    if sm_count > max_sm:
        errs.append(f"关卡限制最多上阵 {max_sm} 名通灵师，当前 {sm_count} 名")
    for cell, sid in lineup:
        if sid not in pool:
            errs.append(f"格{cell} {sid} 不在账号扫描候选池里（先 --regen-pool 或先建模；若在仓库需先取回背包重扫，不是未拥有或不能用）")
        if sid not in sp:
            errs.append(f"格{cell} {sid} 没有规则模型")
        elif not (sp[sid].get("normal") and sp[sid].get("super")):
            errs.append(f"格{cell} {sid} 缺普攻/超杀模型，不能参战")
    pairs = stage_contract_pairs(stage)
    if summon_pair and tuple(summon_pair) not in pairs:
        pairs.append(tuple(summon_pair))
    pos = {sid: cell for cell, sid in lineup}
    allowed = {c for o, c in pairs if (summon_pair == (o, c)) or (o in pos and c in pos)}
    if owned_info and owned_info.get("available"):
        contract_sids = set(owned_info.get("contract_sids") or [])
        raw_pack = owned_info.get("pack_sids")
        pack_sids = set(raw_pack) if isinstance(raw_pack, list) else None
        for cell, sid in lineup:
            if pack_sids is not None and sid not in pack_sids:
                name = sp.get(sid, {}).get("name") or owned_info.get("pet_by_sid", {}).get(sid, {}).get("name") or sid
                errs.append(f"格{cell} {sid}（{name}）在仓库中，需先取回背包并重新扫描才能上阵")
            if sid in contract_sids and sid not in allowed:
                owner = (owned_info.get("contract_to_owner") or {}).get(sid)
                errs.append(f"格{cell} {sid} 是契约兽（{format_contract_owner(sid, owned_info)}），不能单独上阵"
                            + (f"；请改用 --summon-pair {owner}:{sid}" if owner else ""))
    for owner, contract in pairs:
        explicit = summon_pair == (owner, contract)
        in_owner, in_contract = owner in pos, contract in pos
        if not explicit and not in_contract:
            # 关卡 own_contracts 是可选配对：契约兽不在阵时不强制召唤师带契约兽
            continue
        if explicit or in_owner or in_contract:
            if not in_owner:
                errs.append(f"契约配对缺少召唤师 {owner}（必须在 cell1 / 2号位）")
            elif pos[owner] != 1:
                errs.append(f"契约配对召唤师 {owner} 必须在 cell1（2号位），当前在 cell{pos[owner]}")
        if explicit or in_contract:
            if not in_contract:
                errs.append(f"契约配对缺少契约兽 {contract}（必须在 cell2 / 3号位）")
            elif pos[contract] != 2:
                errs.append(f"契约配对契约兽 {contract} 必须在 cell2（3号位），当前在 cell{pos[contract]}")
    return errs


def missing_panel_fields(lineup: list[tuple[int, str]], panels: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for _cell, sid in lineup:
        got = panels.get(sid) or {}
        miss = [k for k in STAT_KEYS if k not in got]
        if miss:
            out[sid] = miss
    return out


def load_lineups(path: str | None, global_spec: str | None, stage_ids: list[str]) -> dict[str, list[tuple[int, str]]]:
    if path and global_spec:
        raise SystemExit("--lineup-file 和 --lineup 只能给一个")
    raw: dict = {}
    if path:
        if not os.path.exists(path):
            raise SystemExit(f"找不到布阵文件：{path}")
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, list):
            if len(stage_ids) != 1:
                raise SystemExit("lineup 文件是列表时只能配合单个 --stages 使用")
            raw = {stage_ids[0]: raw}
        if not isinstance(raw, dict):
            raise SystemExit("lineup 文件需要 {\"关卡id\": [[cell, sid], ...], ...} 或 {\"all\": ...}")
    elif global_spec:
        raw = {"all": global_spec}
    return {sid: normalize_lineup(raw.get(sid, raw.get("all"))) for sid in stage_ids}


def _normalize_stargod_plan(raw, label: str) -> tuple:
    """把列表或含 plan/stargod_search 的对象统一成 ((slotKey, copyId), ...)。"""
    if isinstance(raw, dict):
        if isinstance(raw.get("stargod_search"), dict) and raw["stargod_search"].get("plan") is not None:
            raw = raw["stargod_search"]["plan"]
        elif raw.get("plan") is not None:
            raw = raw["plan"]
        else:
            raise SystemExit(f"{label}: 缺少 plan 字段")
    if not isinstance(raw, list):
        raise SystemExit(f"{label}: 星神方案需要 [[slotKey, copyId], ...]")
    out = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise SystemExit(f"{label}: 星神方案每项需要 [slotKey, copyId]，实际 {item!r}")
        out.append((str(item[0]), str(item[1])))
    return tuple(sorted(out))


def load_stargod_plan_file(path: str, stage_ids: list[str], result_index: int = 0) -> dict[str, tuple]:
    """读取星神方案：支持 solve.py 输出、单方案对象/列表、或 {stage|all: 方案}。"""
    if not os.path.exists(path):
        raise SystemExit(f"找不到星神方案文件：{path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return {"all": _normalize_stargod_plan(data, path)}
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: 星神方案文件需要 JSON 对象或列表")
    if isinstance(data.get("results"), list):
        with_plan = [
            r for r in data["results"]
            if isinstance(r, dict) and isinstance(r.get("stargod_search"), dict)
            and r["stargod_search"].get("plan") is not None
        ]
        if not with_plan:
            raise SystemExit(f"{path}: solve 输出里没有 results[].stargod_search.plan（需用 --stargod-search 运行）")
        idx = result_index if result_index >= 0 else len(with_plan) + result_index
        if idx < 0 or idx >= len(with_plan):
            raise SystemExit(f"{path}: 星神方案索引 {result_index} 超出范围（带方案结果数 {len(with_plan)}）")
        return {"all": _normalize_stargod_plan(with_plan[idx]["stargod_search"], path)}
    if "plan" in data or "stargod_search" in data:
        return {"all": _normalize_stargod_plan(data, path)}
    unknown = sorted(set(data) - set(stage_ids) - {"all"})
    if unknown:
        raise SystemExit(f"{path}: 未知关卡键 {unknown}（应为关卡 id 或 all）")
    return {k: _normalize_stargod_plan(v, f"{path}:{k}") for k, v in data.items()}


def resolve_stargod_plan(plans: dict[str, tuple], stage_id: str) -> tuple:
    if stage_id in plans:
        return plans[stage_id]
    if "all" in plans:
        return plans["all"]
    raise SystemExit(f"星神方案缺少关卡 {stage_id}（需要该关卡键或 all）")


def apply_stargod_plan(space: dict, lineup: list[tuple[int, str]], plan, label: str = "星神方案"):
    """校验方案覆盖该布阵全部非万变槽且合法，返回 Battle 用星神映射与审计。"""
    lineup_sids = {str(sid) for _, sid in lineup}
    expected = {s["slotKey"] for s in space.get("slots") or [] if s["sid"] in lineup_sids}
    plan = tuple(sorted((str(a), str(b)) for a, b in plan))
    got_slots = {a for a, _ in plan}
    if len(plan) != len(got_slots):
        raise SystemExit(f"{label}: 存在重复目标槽位")
    missing = sorted(expected - got_slots)
    extra = sorted(got_slots - expected)
    if missing or extra:
        raise SystemExit(
            f"{label}: 槽位与该关布阵不匹配（缺 {missing or '无'}，多 {extra or '无'}）；"
            "请确认方案对应同一套布阵，或按关卡分别提供方案")
    if not valid_stargod_plan(space, plan):
        raise SystemExit(f"{label}: 不合法（副本重复分配/槽位不存在/同一精灵普通槽重复同类星神）")
    mapping = stargod_for_plan(space, plan, sids=lineup_sids)
    return mapping, stargod_plan_audit(space, plan)


def _normalize_astrolabe_plan(raw, label: str) -> dict[str, list[str]]:
    """把列表/对象统一成 {sid: [chain:slot:defineId, ...]}。"""
    if isinstance(raw, dict):
        if isinstance(raw.get("astrolabe_search"), dict) and isinstance(raw["astrolabe_search"].get("plan"), dict):
            raw = raw["astrolabe_search"]["plan"]
        elif isinstance(raw.get("plan"), dict):
            raw = raw["plan"]
    if not isinstance(raw, dict):
        raise SystemExit(f"{label}: 星轨方案需要 JSON 对象 {{sid: [星迹键, ...]}}")
    out: dict[str, list[str]] = {}
    for sid, keys in raw.items():
        if not isinstance(keys, list):
            raise SystemExit(f"{label}: 星轨方案 {sid} 的值需要列表，实际 {type(keys).__name__}")
        norm = []
        for key in keys:
            if not isinstance(key, str) or len(key.split(":")) != 3:
                raise SystemExit(f"{label}: 非法星迹键 {key!r}（应形如 chainIndex:slotIndex:defineId）")
            norm.append(key)
        out[str(sid)] = sorted(set(norm))
    return out


def load_astrolabe_plan_file(path: str, stage_ids: list[str], result_index: int = 0) -> dict[str, dict]:
    """读取星轨方案：支持 solve.py 输出、单方案对象、或 {stage|all: 方案}。"""
    if not os.path.exists(path):
        raise SystemExit(f"找不到星轨方案文件：{path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: 星轨方案文件需要 JSON 对象")
    if isinstance(data.get("results"), list):
        with_plan = [
            r for r in data["results"]
            if isinstance(r, dict) and isinstance(r.get("astrolabe_search"), dict)
            and isinstance(r["astrolabe_search"].get("plan"), dict)
        ]
        if not with_plan:
            raise SystemExit(f"{path}: solve 输出里没有 results[].astrolabe_search.plan（需用 --astrolabe-search 运行）")
        idx = result_index if result_index >= 0 else len(with_plan) + result_index
        if idx < 0 or idx >= len(with_plan):
            raise SystemExit(f"{path}: 星轨方案索引 {result_index} 超出范围（带方案结果数 {len(with_plan)}）")
        return {"all": _normalize_astrolabe_plan(with_plan[idx]["astrolabe_search"], path)}
    if isinstance(data.get("astrolabe_search"), dict) or isinstance(data.get("plan"), dict):
        return {"all": _normalize_astrolabe_plan(data, path)}
    if data and set(data).issubset(set(stage_ids) | {"all"}) and all(
            isinstance(v, dict) for v in data.values()):
        return {k: _normalize_astrolabe_plan(v, f"{path}:{k}") for k, v in data.items()}
    # 否则视为单个方案 {sid: [keys...]}
    if all(isinstance(v, list) for v in data.values()):
        return {"all": _normalize_astrolabe_plan(data, path)}
    raise SystemExit(f"{path}: 无法识别星轨方案格式")


def resolve_astrolabe_plan(plans: dict[str, dict], stage_id: str) -> dict:
    if stage_id in plans:
        return plans[stage_id]
    if "all" in plans:
        return plans["all"]
    raise SystemExit(f"星轨方案缺少关卡 {stage_id}（需要该关卡键或 all）")


def apply_astrolabe_plan(space: dict, lineup: list[tuple[int, str]], plan,
                         label: str = "星轨方案"):
    """校验星轨方案覆盖该布阵所有有星轨数据的精灵且合法，返回输出映射与审计。"""
    lineup_sids = {str(sid) for _, sid in lineup}
    space_sids = space.get("sids") or {}
    expected = {sid for sid in lineup_sids if sid in space_sids}
    got = {str(sid) for sid in plan or {}}
    missing = sorted(expected - got)
    extra = sorted(got - expected)
    if missing or extra:
        raise SystemExit(
            f"{label}: 精灵与该关布阵不匹配（缺 {missing or '无'}，多 {extra or '无'}）；"
            "请确认方案对应同一套布阵，或按关卡分别提供方案")
    if not valid_astrolabe_plan(space, plan):
        raise SystemExit(
            f"{label}: 不合法（星迹键不存在/重复/超过 maxTwinkleCount/未选中候选）")
    mapping = astrolabe_for_plan(space, plan, sids=lineup_sids)
    initial = astrolabe_plan_for_lineup(space, lineup_sids)
    return mapping, astrolabe_plan_audit(space, plan, initial, sids=lineup_sids)


def evaluate(stage: dict, lineup: list[tuple[int, str]], panels: dict, flags: dict,
             rules: dict, max_rounds: int, stargods: dict | None = None,
             effects: dict | None = None, seed: int = 1, policy: str = "column",
             deadline: float | None = None) -> tuple[dict, object]:
    st = copy.deepcopy(stage)
    if panels:
        st["own_panel"] = panels
    if flags:
        st["own_flags"] = flags
    if stargods:
        st["own_stargod"] = stargods
    if effects:
        st["own_effects"] = effects
    enemy = [(e["cell"], e["sid"]) for e in st["enemy"]]
    battle = Battle(rules, st, lineup, enemy, max_rounds=max_rounds, seed=seed,
                    policy=policy, deadline=deadline)
    res = battle.score()
    if getattr(battle, "deadline_exceeded", False):
        res = dict(res)
        res["deadline_exceeded"] = True
    return res, battle


def parse_battle_seeds(text: str | None, fallback_seed: int) -> list[int]:
    """解析 --battle-seeds；未提供时沿用单个 --battle-seed。"""
    if not text:
        return [int(fallback_seed)]
    out: list[int] = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        val = int(part)
        if val not in out:
            out.append(val)
    if not out:
        raise SystemExit("--battle-seeds 至少需要一个整数种子")
    return out


class ConfirmEvalGuard:
    """多 stage/seed 确认任务共享的场次预算、墙钟时限与分批进度。"""

    def __init__(self, max_evals: int | None = None, progress_every: int = 0,
                 time_limit: float | None = None, total_tasks: int = 0):
        self.max_evals = max_evals
        self.progress_every = max(0, int(progress_every or 0))
        self.time_limit = float(time_limit) if time_limit else None
        self.total_tasks = int(total_tasks or 0)
        self.used = 0
        self.completed = 0
        self.skipped = 0
        self.exhausted = False
        self.budget_stopped = False
        self.timed_out = False
        self.started = time.time()
        self.deadline = (self.started + self.time_limit) if self.time_limit else None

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

    def record(self, sid: str, out: dict) -> None:
        if out.get("skipped"):
            self.skipped += 1
        else:
            self.completed += 1
        if self.progress_every and (self.completed + self.skipped) % self.progress_every == 0:
            seed_text = f" seed={out.get('seed')}" if out.get("seed") is not None else ""
            status = (f"跳过({out.get('skipReason')})" if out.get("skipped")
                      else f"cleared={bool(out.get('cleared'))}")
            print(f"[confirm] 已处理 {self.completed + self.skipped}/{self.total_tasks} 个确认任务，"
                  f"用时 {time.time() - self.started:.1f}s，最近 {sid}{seed_text} {status}",
                  file=sys.stderr, flush=True)

    def summary(self) -> dict:
        return {
            "maxEvals": self.max_evals,
            "usedEvals": self.used,
            "completedEvals": self.completed,
            "skippedEvals": self.skipped,
            "totalTasks": self.total_tasks,
            "exhausted": self.exhausted,
            "budgetExhausted": self.budget_stopped,
            "timedOut": self.timed_out,
            "timeLimitSec": self.time_limit,
            "progressEvery": self.progress_every,
            "elapsedSec": round(time.time() - self.started, 2),
        }


def _skipped_seed_result(seed: int, reason: str) -> dict:
    return {
        "seed": seed, "cleared": False, "survive_a": 0, "alive_a": 0, "alive_b": 0,
        "rounds": 0, "heart": 0, "a_hp_frac": 0.0, "winner": None,
        "assumptionUses": [], "skipped": True, "skipReason": reason,
    }


_SEED_EVAL_CONTEXT = None


def _seed_eval_init(context: dict) -> None:
    """fork 进程池 initializer：每个 worker 继承一次共享关卡/阵容/面板/规则上下文。"""
    global _SEED_EVAL_CONTEXT
    _SEED_EVAL_CONTEXT = context


def _seed_eval_worker(payload: dict) -> dict:
    """供多进程池调用的单 seed 评估入口（数据均为可序列化普通对象）。"""
    ctx = _SEED_EVAL_CONTEXT
    if (ctx is not None and "sid" in payload and "stage" not in payload
            and payload["sid"] in (ctx.get("stages") or {})):
        sid = payload["sid"]
        stage_ctx = ctx["stages"][sid]
        rules = ctx["rules"]
        stage = stage_ctx["stage"]
        lineup = stage_ctx["lineup"]
        panels = ctx["panels"]
        flags = ctx["flags"]
        max_rounds = ctx["max_rounds"]
        stargods = stage_ctx.get("stargods")
        effects = stage_ctx.get("effects")
        policy = ctx["policy"]
        seed = payload["seed"]
    else:
        rules = payload.get("rules")
        if rules is None and ctx is not None:
            rules = ctx.get("rules")
        stage = payload["stage"]
        lineup = payload["lineup"]
        panels = payload["panels"]
        flags = payload["flags"]
        max_rounds = payload["max_rounds"]
        stargods = payload.get("stargods")
        effects = payload.get("effects")
        policy = payload["policy"]
        seed = payload["seed"]
    deadline = payload.get("deadline")
    if deadline is None and ctx is not None:
        deadline = ctx.get("deadline")
    if deadline is not None and time.time() >= float(deadline):
        return _skipped_seed_result(payload["seed"], "time_limit_exceeded")
    res, battle = evaluate(
        stage, lineup, panels, flags,
        rules, max_rounds, stargods=stargods,
        effects=effects, seed=seed, policy=policy, deadline=deadline,
    )
    if getattr(battle, "deadline_exceeded", False) or res.get("deadline_exceeded"):
        return _skipped_seed_result(payload["seed"], "time_limit_exceeded")
    return {
        "seed": payload["seed"],
        "cleared": res.get("winner") == "A",
        "survive_a": int(res.get("survive_a", 0) or 0),
        "alive_a": res.get("alive_a"),
        "alive_b": res.get("alive_b"),
        "rounds": res.get("rounds"),
        "heart": res.get("heart"),
        "a_hp_frac": res.get("a_hp_frac"),
        "winner": res.get("winner"),
        "assumptionUses": list(getattr(battle, "assumption_uses", []) or []),
    }


def collect_lineup_assumptions(stages: dict[str, dict], lineups: dict[str, list],
                               rules: dict) -> dict[str, list]:
    """列出关卡上阵模型及其 transform 可达目标模型声明的 model_assumptions。"""
    spirits = rules.get("spirits") or {}
    out: dict[str, list] = {}
    for sid in stages:
        queue = [str(m_sid) for _c, m_sid in (lineups.get(sid) or [])]
        seen: set[str] = set()
        found: dict[str, dict] = {}
        while queue:
            msid = queue.pop(0)
            if msid in seen:
                continue
            seen.add(msid)
            spec = spirits.get(msid) or {}
            assumptions = spec.get("model_assumptions") or []
            if assumptions:
                found[msid] = {"sid": msid, "name": spec.get("name") or msid,
                               "assumptions": [str(x) for x in assumptions]}
            for tr in spec.get("triggers") or []:
                for op in tr.get("do") or []:
                    if op.get("op") == "transform":
                        target = str(op.get("sid") or op.get("to_sid") or "")
                        if target and target not in seen:
                            queue.append(target)
        if found:
            out[sid] = list(found.values())
    return out


def collect_model_gaps(stages: dict[str, dict], models_dir: str | None = None) -> dict[str, list]:
    gaps: dict[str, list] = {}
    if models_dir is None:
        models_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
    for sid, stage in stages.items():
        stage_gaps = list(stage.get("model_gaps") or [])
        opening = stage.get("opening")
        if isinstance(opening, dict):
            derived = opening_model_gaps(opening, models_dir)
            seen = {(g.get("kind"), g.get("targetId"), g.get("toRace")) for g in stage_gaps}
            for g in derived:
                key = (g.get("kind"), g.get("targetId"), g.get("toRace"))
                if key not in seen:
                    stage_gaps.append(g)
                    seen.add(key)
        if stage_gaps:
            gaps[sid] = stage_gaps
    return gaps


def collect_sensitivity_blockers(rule_gaps, model_gaps, calibrated_ids, replay_ok,
                                 seed_sweep_incomplete, panels_complete) -> list[str]:
    """按确认 verdict 的优先级列出需要跳过敏感性复测的阻断原因。"""
    blockers: list[str] = []
    if rule_gaps:
        blockers.append("rule_gaps")
    if model_gaps:
        blockers.append("model_gaps")
    if calibrated_ids and not replay_ok:
        blockers.append("incomplete_replay")
    if seed_sweep_incomplete:
        blockers.append("incomplete_seed_sweep")
    if not panels_complete:
        blockers.append("panel_gaps")
    return blockers


def enemy_attack_sensitivity(stage: dict, lineup, panels, flags, rules,
                             max_rounds: int, stargods=None, effects=None,
                             seed: int = 1, policy: str = "column",
                             mults=(1.5, 2.0), guard=None,
                             task_prefix: str | None = None) -> list[dict]:
    """敌方攻击上调 1.5x / 2.0x 复测；任一档不再过关即视为模拟结论脆弱。"""
    rows: list[dict] = []
    for mult in mults:
        label = f"{task_prefix or 'sensitivity'}@{mult}x"
        if guard is not None and not guard.begin():
            reason = "time_limit_exceeded" if guard.timed_out else "eval_budget_exhausted"
            row = {"attackMult": mult, "cleared": False, "alive_a": None, "alive_b": None,
                   "rounds": None, "winner": None, "skipped": True, "skipReason": reason}
            rows.append(row)
            guard.record(label, row)
            continue
        st = with_enemy_attack_mult(stage, mult)
        res, battle = evaluate(st, lineup, panels, flags, rules, max_rounds,
                               stargods=stargods, effects=effects, seed=seed, policy=policy,
                               deadline=(guard.deadline if guard is not None else None))
        if getattr(battle, "deadline_exceeded", False) or res.get("deadline_exceeded"):
            row = {"attackMult": mult, "cleared": False, "alive_a": None, "alive_b": None,
                   "rounds": None, "winner": None, "skipped": True,
                   "skipReason": "time_limit_exceeded"}
            rows.append(row)
            if guard is not None:
                guard.release("time_limit_exceeded")
                guard.record(label, row)
            continue
        row = {
            "attackMult": mult, "cleared": res.get("winner") == "A",
            "alive_a": res.get("alive_a"), "alive_b": res.get("alive_b"),
            "rounds": res.get("rounds"), "winner": res.get("winner"),
        }
        rows.append(row)
        if guard is not None:
            guard.record(label, row)
    return rows



REPLAY_REQUIRED_CHECKS = (
    "initialVigour", "contractRevive", "maxHp", "initialShield",
    "openingActions", "outcomeReplay",
)


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_replay_doc(replay_doc, replay_path: str, calibrated_ids: list[str],
                        stages: dict[str, dict]) -> list[str]:
    """强校验 replay_gate 摘要：schema/检查项/结果/战报原文存在与 sha256/校准来源一致。"""
    issues: list[str] = []
    if not isinstance(replay_doc, dict):
        return [f"回放门禁结果不是 JSON 对象：{replay_path}"]
    if replay_doc.get("schema") != "aoqi-replay-gate/1":
        issues.append(f"回放门禁 schema 非法：{replay_doc.get('schema')!r}")
    if replay_doc.get("ok") is not True:
        issues.append(f"回放门禁未通过：{replay_path}")
    doc_stage = str(replay_doc.get("stage") or "")
    if not doc_stage:
        issues.append("回放门禁缺少 stage")
    checks = replay_doc.get("checks")
    if not isinstance(checks, dict):
        issues.append("回放门禁缺少 checks")
        checks = {}
    for name in REPLAY_REQUIRED_CHECKS:
        chk = checks.get(name)
        if not isinstance(chk, dict) or chk.get("ok") is not True:
            issues.append(f"回放门禁检查项未通过或缺项：{name}")
    if "contracts" in checks:
        cchk = checks.get("contracts")
        if not isinstance(cchk, dict) or cchk.get("ok") is not True:
            issues.append("回放门禁检查项未通过：contracts")
    outcome = checks.get("outcomeReplay") if isinstance(checks.get("outcomeReplay"), dict) else {}
    matched = outcome.get("matchedSeeds")
    if not isinstance(matched, list) or not matched:
        issues.append("回放门禁 outcomeReplay.matchedSeeds 为空")
    if outcome.get("actualWinner") not in ("A", "B"):
        issues.append("回放门禁 outcomeReplay.actualWinner 非法")
    doc_bid = replay_doc.get("battleId")
    if doc_bid in (None, ""):
        issues.append("回放门禁缺少 battleId")

    battle_log = str(replay_doc.get("battleLog") or "")
    actual_log_sha = ""
    if not battle_log:
        issues.append("回放门禁缺少 battleLog")
    elif not os.path.isfile(battle_log):
        issues.append(f"回放战报原文不存在：{battle_log}")
    else:
        actual_log_sha = _file_sha256(battle_log)
    doc_sha = str(replay_doc.get("battleLogSha256") or "")
    if not doc_sha:
        issues.append("回放门禁缺少 battleLogSha256")
    elif actual_log_sha and doc_sha != actual_log_sha:
        issues.append(f"回放战报 sha256 与摘要不一致：{battle_log}")
    rlog = os.path.abspath(battle_log) if battle_log else ""

    for sid in calibrated_ids:
        cf = stages[sid].get("calibratedFrom") or {}
        if doc_stage and doc_stage != str(sid):
            issues.append(f"[{sid}] 回放门禁 stage={doc_stage} 与校准关卡不一致")
        if doc_bid not in (None, "") and cf.get("battleId") not in (None, "") \
                and str(cf.get("battleId")) != str(doc_bid):
            issues.append(f"[{sid}] 回放门禁 battleId 与 calibratedFrom.battleId 不一致")
        src = str(cf.get("fightFile") or "")
        if not src:
            issues.append(f"[{sid}] calibratedFrom 缺少 fightFile")
            continue
        src_abs = os.path.abspath(src)
        if rlog and src_abs != rlog:
            issues.append(f"[{sid}] 回放战报 {rlog} 不是校准来源战报 {src_abs}")
        if not os.path.isfile(src_abs):
            issues.append(f"[{sid}] 校准来源战报不存在：{src_abs}")
            continue
        src_actual = _file_sha256(src_abs)
        src_sha = str(cf.get("fightFileSha256") or "")
        if not src_sha:
            issues.append(f"[{sid}] calibratedFrom 缺少 fightFileSha256")
        elif src_sha != src_actual:
            issues.append(f"[{sid}] 校准来源战报 sha256 不一致：{src_abs}")
        if doc_sha and doc_sha != src_actual:
            issues.append(f"[{sid}] 回放摘要 sha256 与校准来源战报不一致")
        if actual_log_sha and actual_log_sha != src_actual:
            issues.append(f"[{sid}] 回放战报原文与校准来源战报 sha256 不一致")
    return issues


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="多关挑战本地确认门禁")
    ap.add_argument("--stages", default=None, help="逗号分隔关卡 id，默认发现 sim/stages/wanhua*.json")
    ap.add_argument("--stage-file", default=None, help="直接从仓库外 JSON 路径加载单个关卡草稿（忽略 --stages 自动发现）")
    ap.add_argument("--own-file", default=DEFAULT_OWN_FILE,
                    help=f"拥有精灵候选池 JSON（默认 {DEFAULT_OWN_FILE}）")
    ap.add_argument("--owned-file", default=None,
                    help="账号拥有清单 aoqi-owned.json（默认自动取候选池同目录或仓库上级）；用于校验契约兽归属")
    ap.add_argument("--panel-file", default=None, help="己方实际面板覆盖 JSON：{sid: {life, pa, ...}}")
    ap.add_argument("--flags-file", default=None, help="己方初始 flag JSON：{sid: [flag,...]}")
    ap.add_argument("--stargod-file", default=None, help="己方星神槽位 JSON：{sid: [{name, level, ...}]}")
    ap.add_argument("--stargod-plan-file", default=None,
                    help="星神重分配方案 JSON（solve.py 输出，或 {关卡id|all: [[slotKey, copyId], ...]}）")
    ap.add_argument("--stargod-plan-index", type=int, default=0,
                    help="从 solve.py 输出的带方案 results 中选择第几个（默认 0）")
    ap.add_argument("--astrolabe-plan-file", default=None,
                    help="星轨闪耀选择方案 JSON（solve.py --astrolabe-search 输出，或 {关卡id|all: 方案}）")
    ap.add_argument("--astrolabe-plan-index", type=int, default=0,
                    help="从 solve.py 输出的带方案 results 中选择第几个（默认 0）")
    ap.add_argument("--astrolabe-file", default=None, help="己方星轨配置 JSON：{sid: {selected: [...], candidates: [...], chance: {...}}}")
    ap.add_argument("--yuanhun-file", default=None, help="己方元魂等阶 JSON：{sid: {slots: [...], chance: {...}}}")
    ap.add_argument("--effects-file", default=None, help="己方非面板效果 JSON：{sid: {mods: [...], chance: {...}}}")
    ap.add_argument("--lineup-file", default=None, help="各关布阵 JSON：{stage_id: [[cell, sid], ...]} 或 {\"all\": ...}")
    ap.add_argument("--lineup", default=None, help="所有关卡共用同一布阵：'0:sid,1:sid,...'")
    ap.add_argument("--summon-pair", default=None,
                    help="契约配对：召唤师模型sid:契约兽模型sid；要求两者同时上阵且固定 cell1=召唤师、cell2=契约兽")
    ap.add_argument("--slots", type=int, default=None,
                    help="上阵数量覆盖；默认读 stage.constraints.own_slots，传 --summon-pair 且未传 --slots 时为 own_slots+1")
    ap.add_argument("--threshold", type=int, default=None, help="累计[龙之力]门槛，默认读关卡 rule.pass_survive_num")
    ap.add_argument("--battle-seed", type=int, default=1, help="战斗概率掷骰种子（同种子可复现）")
    ap.add_argument("--battle-seeds", default=None,
                    help="逗号分隔多个战斗种子（如 1,2,3,4）；一次性在同进程/进程池全部确认")
    ap.add_argument("--jobs", type=int, default=0,
                    help="多 seed 并行进程数（默认 min(4,种子数)，1=顺序）")
    ap.add_argument("--policy", default="column", choices=["kill", "threat", "soul", "random", "column"],
                    help="目标选择策略；column 按服务端日志口径优先同列最前、同列无目标随机")
    ap.add_argument("--affix", type=int, default=None, choices=list(range(10)),
                    help="己方百变阵加成（阵法属性）id：0=无，1..9 见 sim/affix.py；覆盖 stage.own_affix")
    ap.add_argument("--max-rounds", type=int, default=30)
    ap.add_argument("--max-evals", type=int, default=None,
                    help="多 stage/seed 确认任务总数上限（超出任务标记 skipped，不当作通过）")
    ap.add_argument("--time-limit", type=float, default=None,
                    help="多 stage/seed 确认墙钟时限秒（到点后未开始的任务标记 skipped）")
    ap.add_argument("--progress-every", type=int, default=0,
                    help="每处理 N 个 stage-seed 任务向 stderr 输出一次进度（默认 0）")
    ap.add_argument("--replay-file", default=None,
                    help="校准关卡对应的 sim/replay_gate.py 输出 JSON；存在 calibratedFrom 时必填且需 ok=true")
    ap.add_argument("--out", default=None, help="写出结构化确认结果 JSON（不要写进仓库）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.max_evals is not None and args.max_evals < 0:
        raise SystemExit("--max-evals 不能为负数")
    if args.progress_every < 0:
        raise SystemExit("--progress-every 不能为负数")
    if args.time_limit is not None and args.time_limit <= 0:
        raise SystemExit("--time-limit 必须大于 0")
    battle_seeds = parse_battle_seeds(args.battle_seeds, args.battle_seed)
    n_jobs = max(1, min(int(args.jobs) if args.jobs and args.jobs > 0 else min(4, len(battle_seeds)), len(battle_seeds)))

    rules = load_rules()
    if args.stage_file:
        if not os.path.exists(args.stage_file):
            raise SystemExit(f"找不到关卡文件：{args.stage_file}")
        stage_obj = load_json(args.stage_file)
        stage_id = str(stage_obj.get("id") or os.path.splitext(os.path.basename(args.stage_file))[0])
        stage_ids = [stage_id]
        stages = {stage_id: stage_obj}
    else:
        stage_ids = discover_stages(args.stages)
        stages = {sid: load_stage(sid) for sid in stage_ids}
    for sid in stage_ids:
        if args.affix is not None:
            stages[sid]["own_affix"] = int(args.affix)
        stages[sid]["own_affix"] = normalize_affix_id(stages[sid].get("own_affix"))
    summon_pair = parse_summon_pair(args.summon_pair)
    if summon_pair:
        for st in stages.values():
            st["own_contracts"] = [{"owner": summon_pair[0], "contract": summon_pair[1]}]
    if args.owned_file and not os.path.isfile(args.owned_file):
        raise SystemExit(f"找不到账号拥有清单：{args.owned_file}")
    owned_path = args.owned_file or find_owned_file(args.own_file)
    owned_info = load_owned_contracts(owned_path)
    pool_list = load_own_pool(args.own_file)
    stage_contracts_all: list[tuple[str, str]] = []
    for st in stages.values():
        for pair in stage_contract_pairs(st):
            if pair not in stage_contracts_all:
                stage_contracts_all.append(pair)
    contract_errs = validate_pool_contracts(
        pool_list, rules, summon_pair, owned_info, extra_contracts=stage_contracts_all)
    if contract_errs:
        raise SystemExit("；".join(contract_errs))
    pool = set(pool_list)
    if summon_pair:
        # 账号候选池默认排除契约兽；显式声明配对时补入候选池并校验模型可参战。
        for sid, label in ((summon_pair[0], "召唤师"), (summon_pair[1], "契约兽")):
            if sid not in rules["spirits"]:
                raise SystemExit(f"配对{label} {sid} 没有规则模型")
            if not (rules["spirits"][sid].get("normal") and rules["spirits"][sid].get("super")):
                raise SystemExit(f"配对{label} {sid} 缺普攻/超杀模型，不能参战")
        if summon_pair[0] not in pool:
            raise SystemExit(f"配对召唤师 {summon_pair[0]} 不在账号扫描候选池里（若在仓库需先取回背包重扫，不是未拥有或不能用）")
        pool.add(summon_pair[1])
    panels = load_json_map(args.panel_file, "面板文件")
    flags = load_json_map(args.flags_file, "flag 文件")
    stargods = load_json_map(args.stargod_file, "星神文件")
    astrolabe = load_json_map(args.astrolabe_file, "星轨文件")
    yuanhun = load_json_map(args.yuanhun_file, "元魂文件")
    effects = load_json_map(args.effects_file, "效果文件")
    lineups = load_lineups(args.lineup_file, args.lineup, stage_ids)
    # 关卡内固化的 own_contracts：仅在本阵同时上阵召唤师与契约兽时生效并补入候选池校验
    for sid in stage_ids:
        lineup_sids = {s for _c, s in lineups[sid]}
        for owner, contract in stage_contract_pairs(stages[sid]):
            if owner not in lineup_sids or contract not in lineup_sids:
                continue
            for member, label in ((owner, "召唤师"), (contract, "契约兽")):
                if member not in rules["spirits"]:
                    raise SystemExit(f"[{sid}] 配对{label} {member} 没有规则模型")
                if not (rules["spirits"][member].get("normal") and rules["spirits"][member].get("super")):
                    raise SystemExit(f"[{sid}] 配对{label} {member} 缺普攻/超杀模型，不能参战")
            pool.add(contract)
    stage_thresholds = {sid: int((stages[sid].get("rule") or {}).get("pass_survive_num", 0))
                        for sid in stage_ids}
    distinct_thresholds = set(stage_thresholds.values())
    if args.threshold is not None:
        threshold = int(args.threshold)
        threshold_source = "cli"
    elif len(distinct_thresholds) == 1:
        threshold = next(iter(distinct_thresholds))
        threshold_source = "stage.rule.pass_survive_num" if threshold > 0 else "none"
    else:
        raise SystemExit("关卡门槛不一致，请用 --threshold 指定累计[龙之力]门槛")

    errors: dict[str, list[str]] = {}
    for sid in stage_ids:
        errs = validate_lineup(stages[sid], lineups[sid], pool, rules,
                               summon_pair=summon_pair, slots_override=args.slots,
                               owned_info=owned_info)
        if errs:
            errors[sid] = errs
    if errors:
        for sid, errs in errors.items():
            for e in errs:
                print(f"[{sid}] {e}", file=os.sys.stderr)
        return 1

    stage_stargods: dict[str, dict] = {}
    plan_audits: dict[str, tuple] = {}
    if args.stargod_plan_file:
        if not stargods:
            raise SystemExit("--stargod-plan-file 需要同时提供 --stargod-file（原始账号星神槽位）")
        plans = load_stargod_plan_file(args.stargod_plan_file, stage_ids, args.stargod_plan_index)
        space = build_stargod_space(stargods)
        for sid in stage_ids:
            plan = resolve_stargod_plan(plans, sid)
            mapping, audit = apply_stargod_plan(
                space, lineups[sid], plan, label=f"[{sid}] 星神方案")
            stage_stargods[sid] = mapping
            plan_audits[sid] = (plan, audit)

    stage_astrolabe: dict[str, dict] = {}
    astrolabe_plan_audits: dict[str, tuple] = {}
    stage_effects: dict[str, dict] = {}
    if args.astrolabe_plan_file:
        if not astrolabe:
            raise SystemExit("--astrolabe-plan-file 需要同时提供 --astrolabe-file（账号星轨配置与候选）")
        if not effects:
            raise SystemExit("--astrolabe-plan-file 需要同时提供 --effects-file（用于按新星轨方案重算 chance）")
        ast_plans = load_astrolabe_plan_file(
            args.astrolabe_plan_file, stage_ids, args.astrolabe_plan_index)
        ast_space = build_astrolabe_space(astrolabe)
        for sid in stage_ids:
            ast_plan = resolve_astrolabe_plan(ast_plans, sid)
            mapping, audit = apply_astrolabe_plan(
                ast_space, lineups[sid], ast_plan, label=f"[{sid}] 星轨方案")
            stage_astrolabe[sid] = mapping
            astrolabe_plan_audits[sid] = (ast_plan, audit)
            stage_effects[sid] = apply_astrolabe_plan_to_effects(
                effects, astrolabe, ast_space, ast_plan,
                sids={str(s) for _, s in lineups[sid]})

    # 同一批种子：顺序路径逐任务执行前检查预算/时限，并行路径先预留预算并在跳过时退回。
    seed_results: dict[tuple[str, int], dict] = {}
    seed_results_by_stage: dict[str, list[dict]] = {}
    tasks: list[dict] = []
    task_meta: list[tuple[str, int]] = []
    stage_contexts: dict[str, dict] = {}
    guard = ConfirmEvalGuard(args.max_evals, args.progress_every, args.time_limit,
                             total_tasks=len(stage_ids) * len(battle_seeds))
    for sid in stage_ids:
        stage_contexts[sid] = {
            "stage": stages[sid], "lineup": lineups[sid],
            "stargods": stage_stargods.get(sid, stargods),
            "effects": stage_effects.get(sid, effects),
        }
    all_pairs = [(sid, seed) for sid in stage_ids for seed in battle_seeds]
    use_pool = n_jobs > 1 and len(all_pairs) > 1

    def _seed_payload(sid: str, seed: int) -> dict:
        ctx_row = stage_contexts[sid]
        return {
            "stage": ctx_row["stage"], "lineup": ctx_row["lineup"],
            "panels": panels, "flags": flags, "rules": rules,
            "max_rounds": args.max_rounds, "stargods": ctx_row["stargods"],
            "effects": ctx_row["effects"], "seed": seed, "policy": args.policy,
            "deadline": guard.deadline,
        }

    def _record_seed_out(sid: str, seed: int, out: dict, *, reserved: bool = True) -> None:
        seed_results[(sid, seed)] = out
        if reserved and out.get("skipped"):
            guard.release(str(out.get("skipReason") or "time_limit_exceeded"))
        guard.record(sid, out)

    if not use_pool:
        for sid, seed in all_pairs:
            if not guard.begin():
                reason = "time_limit_exceeded" if guard.timed_out else "eval_budget_exhausted"
                _record_seed_out(sid, seed, _skipped_seed_result(seed, reason), reserved=False)
                continue
            _record_seed_out(sid, seed, _seed_eval_worker(_seed_payload(sid, seed)))
    else:
        for sid, seed in all_pairs:
            if not guard.begin():
                reason = "time_limit_exceeded" if guard.timed_out else "eval_budget_exhausted"
                _record_seed_out(sid, seed, _skipped_seed_result(seed, reason), reserved=False)
                continue
            task_meta.append((sid, seed))
            tasks.append(_seed_payload(sid, seed))
        if tasks:
            try:
                ctx = multiprocessing.get_context("fork")
            except ValueError:
                ctx = None
            pool_kwargs = {"max_workers": min(n_jobs, len(tasks)), "mp_context": ctx}
            pool_tasks = tasks
            if ctx is not None:
                shared_context = {
                    "rules": rules, "panels": panels, "flags": flags,
                    "max_rounds": args.max_rounds, "policy": args.policy,
                    "stages": stage_contexts, "deadline": guard.deadline,
                }
                pool_tasks = [{"sid": sid, "seed": seed} for sid, seed in task_meta]
                pool_kwargs["initializer"] = _seed_eval_init
                pool_kwargs["initargs"] = (shared_context,)
            with concurrent.futures.ProcessPoolExecutor(**pool_kwargs) as executor:
                for meta, out in zip(task_meta, executor.map(_seed_eval_worker, pool_tasks)):
                    _record_seed_out(meta[0], meta[1], out)
    seed_sweep_incomplete = any(
        bool((seed_results.get((sid, seed)) or {}).get("skipped"))
        for sid in stage_ids for seed in battle_seeds)
    skipped_seed_details = [
        {"stage": sid, "seed": seed,
         "reason": (seed_results.get((sid, seed)) or {}).get("skipReason")}
        for sid in stage_ids for seed in battle_seeds
        if (seed_results.get((sid, seed)) or {}).get("skipped")
    ]

    rows = []
    used_sids: set[str] = set()
    per_seed_total = {seed: 0 for seed in battle_seeds}
    all_clear = True
    for sid in stage_ids:
        lineup = lineups[sid]
        used_sids.update(x[1] for x in lineup)
        stage_sg = stage_stargods.get(sid, stargods)
        stage_ast = stage_astrolabe.get(sid, astrolabe)
        per_stage = [seed_results[(sid, seed)] for seed in battle_seeds]
        seed_results_by_stage[sid] = per_stage
        for item in per_stage:
            per_seed_total[item["seed"]] += item["survive_a"]
        res = per_stage[0]
        survive = min(item["survive_a"] for item in per_stage)
        cleared = all(item["cleared"] for item in per_stage)
        all_clear = all_clear and cleared
        enemy = [(e["cell"], e["sid"]) for e in stages[sid].get("enemy") or []]
        rows.append({"stage": sid, "cleared": cleared, "survive_a": survive,
                     "alive_a": res.get("alive_a"), "alive_b": res.get("alive_b"),
                     "ownAffix": affix_info(stages[sid].get("own_affix")),
                     "rounds": res.get("rounds"), "heart": res.get("heart"),
                     "a_hp_frac": res.get("a_hp_frac"), "lineup": [[c, s] for c, s in lineup],
                     "seed_sweep": {
                         "seeds": list(battle_seeds),
                         "count": len(per_stage),
                         "clearedCount": sum(1 for x in per_stage if x["cleared"]),
                         "winCount": sum(1 for x in per_stage if x["cleared"]),
                         "clearedAll": cleared,
                         "surviveMin": survive,
                         "surviveBySeed": {str(x["seed"]): x["survive_a"] for x in per_stage},
                         "assumptionBySeed": {str(x["seed"]): len(x.get("assumptionUses") or []) for x in per_stage},
                         "assumptionCount": sum(len(x.get("assumptionUses") or []) for x in per_stage),
                         "skippedCount": sum(1 for x in per_stage if x.get("skipped")),
                         "incomplete": any(bool(x.get("skipped")) for x in per_stage),
                         "results": per_stage,
                     },
                     "star_gods": lineup_stargod_config(lineup, stage_sg),
                     "stargod_plan": (
                         {"used": True, "source": os.path.abspath(args.stargod_plan_file),
                          "plan": [[a, b] for a, b in plan_audits[sid][0]],
                          "audit": plan_audits[sid][1]}
                         if sid in plan_audits else None),
                     "astrolabe": lineup_astrolabe_config(lineup, stage_ast),
                     "astrolabe_plan": (
                         {"used": True, "source": os.path.abspath(args.astrolabe_plan_file),
                          "plan": astrolabe_plan_audits[sid][0],
                          "audit": astrolabe_plan_audits[sid][1]}
                         if sid in astrolabe_plan_audits else None),
                     "yuanhun": lineup_yuanhun_config(lineup, yuanhun),
                     "enemy_build": enemy_build_config(stages[sid], enemy, rules)})
        if not args.quiet:
            print(f"{sid}: {'过关' if cleared else '失败'} | 存活 {survive}/{len(lineup)} | "
                  f"{res.get('rounds')} 回合 | 心象 {res.get('heart')} | 己血 {res.get('a_hp_frac', 0):.0%}")

    total_survive = min(per_seed_total.values()) if per_seed_total else 0
    clears_threshold = all_clear and total_survive >= threshold
    lineup_assumptions = collect_lineup_assumptions(
        {sid: stages[sid] for sid in stage_ids},
        {sid: lineups[sid] for sid in stage_ids}, rules)
    assumption_uses: list[dict] = []
    for sid in stage_ids:
        for item in seed_results_by_stage.get(sid, []):
            for use in item.get("assumptionUses") or []:
                assumption_uses.append({"stage": sid, "seed": item.get("seed"), **use})
    panel_gaps = {}
    for sid in sorted(used_sids):
        miss = missing_panel_fields([(0, sid)], panels).get(sid)
        if miss:
            panel_gaps[sid] = miss
    panels_complete = not panel_gaps
    rule_gaps = unmodeled_rule_gaps({sid: stages[sid] for sid in stage_ids})
    rules_complete = not rule_gaps
    model_gaps = collect_model_gaps({sid: stages[sid] for sid in stage_ids})
    for use in assumption_uses:
        gaps = model_gaps.setdefault(use["stage"], [])
        if not any(g.get("kind") == "model_assumption_exercised"
                   and g.get("modelSid") == use.get("modelSid") for g in gaps):
            gaps.append({
                "kind": "model_assumption_exercised",
                "modelSid": use.get("modelSid"), "name": use.get("name"),
                "actionKind": use.get("kind"), "round": use.get("round"),
                "alreadyActedThisRound": bool(use.get("alreadyActedThisRound")),
                "mainTurn": use.get("mainTurn"),
                "assumptions": use.get("assumptions") or [],
            })
    models_complete = not model_gaps

    # 回放门禁：账号私有校准关卡必须附带回放结果且 ok=true；否则不得 confirmed。
    calibrated_ids = [sid for sid in stage_ids if isinstance(stages[sid].get("calibratedFrom"), dict)]
    replay_issues: list[str] = []
    replay_doc = None
    if args.replay_file:
        if not os.path.isfile(args.replay_file):
            raise SystemExit(f"找不到回放门禁结果：{args.replay_file}")
        replay_doc = load_json(args.replay_file)
        replay_issues.extend(validate_replay_doc(replay_doc, args.replay_file, calibrated_ids, stages))
    elif calibrated_ids:
        replay_issues.append("校准关卡缺少 --replay-file 回放门禁结果：" + ", ".join(calibrated_ids))
    replay_ok = not replay_issues
    if not calibrated_ids and not args.replay_file:
        replay_ok = None

    sensitivity: dict[str, list] = {}
    sensitivity_incomplete = False
    sensitivity_skipped_reason = None
    skipped_sensitivity: list[dict] = []
    sensitivity_blockers = collect_sensitivity_blockers(
        rule_gaps, model_gaps, calibrated_ids, replay_ok,
        seed_sweep_incomplete, panels_complete)
    if sensitivity_blockers:
        sensitivity_skipped_reason = sensitivity_blockers[0]
    if sensitivity_skipped_reason is not None:
        for sid in stage_ids:
            sens_rows = []
            for mult in (1.5, 2.0):
                sens_rows.append({"attackMult": mult, "cleared": False, "alive_a": None,
                                  "alive_b": None, "rounds": None, "winner": None,
                                  "skipped": True, "skipReason": sensitivity_skipped_reason})
                skipped_sensitivity.append({
                    "stage": sid, "attackMult": mult,
                    "reason": sensitivity_skipped_reason,
                })
            sensitivity[sid] = sens_rows
    else:
        guard.total_tasks += len(stage_ids) * 2
        for sid in stage_ids:
            sens_rows = enemy_attack_sensitivity(
                stages[sid], lineups[sid], panels, flags, rules, int(args.max_rounds),
                stargods=stage_stargods.get(sid, stargods),
                effects=stage_effects.get(sid, effects),
                seed=int(args.battle_seed), policy=args.policy,
                guard=guard, task_prefix=sid)
            sensitivity[sid] = sens_rows
            for row in sens_rows:
                if row.get("skipped"):
                    reason = str(row.get("skipReason") or "eval_budget_exhausted")
                    skipped_sensitivity.append({
                        "stage": sid, "attackMult": row.get("attackMult"), "reason": reason,
                    })
                    if reason in ("time_limit_exceeded", "eval_budget_exhausted"):
                        sensitivity_incomplete = True
    sensitivity_safe = (not seed_sweep_incomplete and not sensitivity_incomplete
                        and all(row.get("cleared") for rows in sensitivity.values() for row in rows))

    confirmed = (clears_threshold and panels_complete and rules_complete
                 and models_complete and replay_ok is not False and sensitivity_safe
                 and not sensitivity_incomplete)
    if rule_gaps:
        verdict = "incomplete_rule_model"
    elif model_gaps:
        verdict = "incomplete_model"
    elif calibrated_ids and not replay_ok:
        verdict = "incomplete_replay"
    elif seed_sweep_incomplete:
        verdict = "incomplete_seed_sweep"
    elif not panels_complete and clears_threshold:
        verdict = "incomplete_panels"
    elif sensitivity_incomplete:
        verdict = "incomplete_sensitivity"
    elif confirmed:
        verdict = "confirmed"
    elif clears_threshold and not sensitivity_safe:
        verdict = "sensitivity_risk"
    else:
        verdict = "provisional" if clears_threshold else "failed"
    own_affix_id = (args.affix if args.affix is not None
                    else (stages[stage_ids[0]].get("own_affix") if len(stage_ids) == 1 else 0))
    summary = {
        "verdict": verdict,
        "confirmed": confirmed,
        "policy": args.policy,
        "ownAffix": affix_info(own_affix_id),
        "battle_seed": args.battle_seed,
        "battle_seeds": list(battle_seeds),
        "seed_jobs": n_jobs,
        "seed_sweep": {
            "enabled": len(battle_seeds) > 1,
            "seeds": list(battle_seeds),
            "count": len(battle_seeds),
            "completedCount": max(0, len(stage_ids) * len(battle_seeds) - len(skipped_seed_details)),
            "skippedCount": len(skipped_seed_details),
            "skippedSeeds": skipped_seed_details,
            "incomplete": seed_sweep_incomplete,
            "allStagesCleared": all_clear,
            "surviveMin": total_survive,
            "surviveBySeed": {str(k): v for k, v in per_seed_total.items()},
        },
        "evalGuard": guard.summary(),
        "clears_threshold": clears_threshold,
        "all_stages_cleared": all_clear,
        "total_survive_a": total_survive,
        "threshold": threshold,
        "threshold_source": threshold_source,
        "panels_complete": panels_complete,
        "panel_gaps": panel_gaps,
        "rule_gaps": rule_gaps,
        "model_gaps": model_gaps,
        "model_assumptions": lineup_assumptions,
        "model_assumption_uses": assumption_uses,
        "models_complete": models_complete,
        "replay_ok": replay_ok,
        "replay_issues": replay_issues,
        "calibrated_stages": calibrated_ids,
        "enemy_attack_sensitivity": sensitivity,
        "sensitivity_safe": sensitivity_safe,
        "sensitivity_incomplete": sensitivity_incomplete,
        "sensitivity_skipped_reason": sensitivity_skipped_reason,
        "sensitivity_blockers": sensitivity_blockers,
        "skipped_sensitivity": skipped_sensitivity,
        "own_pool_size": len(pool_list),
        "summon_pair": (
            {"owner": summon_pair[0], "contract": summon_pair[1],
             "cells": {"owner": 1, "contract": 2}}
            if summon_pair else None
        ),
        "own_contracts": {
            sid: [{"owner": o, "contract": c} for o, c in stage_contract_pairs(stages[sid])]
            for sid in stage_ids
        },
        "stargod_plan_file": os.path.abspath(args.stargod_plan_file) if args.stargod_plan_file else None,
        "stargod_plan_index": args.stargod_plan_index if args.stargod_plan_file else None,
        "astrolabe_plan_file": os.path.abspath(args.astrolabe_plan_file) if args.astrolabe_plan_file else None,
        "astrolabe_plan_index": args.astrolabe_plan_index if args.astrolabe_plan_file else None,
        "stages": rows,
    }
    if not args.quiet:
        print(f"汇总：累计存活 {total_survive}/{threshold} | "
              f"{'全关过关' if all_clear else '存在未过关'} | 面板覆盖 {'完整' if panels_complete else '不完整'} → {verdict}")
        if panel_gaps:
            print("面板缺口（这些 sid 仍在用模型图鉴面板，不能算严格确认）：" + ", ".join(sorted(panel_gaps)))
        if rule_gaps:
            print("规则缺口（存在尚未建模的官方规则条款，不能算 confirmed）：" + ", ".join(sorted(rule_gaps)))
        if lineup_assumptions:
            names = []
            for rows in lineup_assumptions.values():
                names.extend(f"{x['sid']}:{x['name']}" for x in rows)
            print("模型假设（近似/占位项，若实际出手将按模型缺口处理）：" + ", ".join(sorted(set(names))))
        if assumption_uses:
            details = []
            for x in assumption_uses:
                state = "已行动过" if x.get("alreadyActedThisRound") else "尚未行动"
                details.append(f"R{x.get('round')} {x.get('side')}{x.get('cell')} "
                               f"{x.get('modelSid')}:{x.get('name')} {x.get('kind')}"
                               f"（{x.get('mainTurn') and '主行动' or '连携/额外'}，{state}）")
            print("模型假设已被本场出手实际使用，不能算 confirmed："
                  + ", ".join(sorted(set(details))))
        if model_gaps:
            print("模型缺口（开场变身/未建模事件，不能算 confirmed）：" + ", ".join(sorted(model_gaps)))
        if replay_issues:
            print("回放缺口：" + "；".join(replay_issues))
        if seed_sweep_incomplete:
            print("多 seed 确认未在预算/时限内完成，跳过任务不能当作通过：" +
                  ", ".join(f"{x['stage']}#{x['seed']}({x['reason']})" for x in skipped_seed_details))
        if sensitivity_incomplete:
            print("敏感性复测未在预算/时限内完成，跳过项不能当作通过：" +
                  ", ".join(f"{x['stage']}@{x['attackMult']}x({x['reason']})"
                            for x in skipped_sensitivity))
        elif sensitivity_skipped_reason and sensitivity_skipped_reason != "incomplete_seed_sweep":
            print(f"敏感性复测已跳过：{sensitivity_skipped_reason}")
        elif not sensitivity_safe and not seed_sweep_incomplete:
            print("敏感性风险：敌方攻击上调 1.5x/2.0x 后不再稳定过关，不能算 confirmed")
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
    if confirmed:
        return 0
    if seed_sweep_incomplete or sensitivity_incomplete or clears_threshold:
        return 3
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
