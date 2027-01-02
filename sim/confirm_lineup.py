# -*- coding: utf-8 -*-
"""本地确认阵容加载与校验：阵型解析、候选池校验、面板字段检查与多关卡阵容读取。"""
from __future__ import annotations

import glob
import json
import os
import re

from engine_types import STAT_KEYS
from owned_contracts import format_contract_owner

HERE = os.path.dirname(os.path.abspath(__file__))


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
    # 候选池必须纳入背包+仓库全部拥有精灵，仓库条目允许留在候选池参与搜索；
    # 真正上阵的阵容仍由 validate_lineup 按 pack_sids 严格拦截“仓库精灵直接上阵”。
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
        if (explicit or in_owner or in_contract) and not in_owner:
            errs.append(f"契约配对缺少召唤师 {owner}（契约兽 {contract} 必须与召唤师同时在阵）")
        if (explicit or in_contract) and not in_contract:
            errs.append(f"契约配对缺少契约兽 {contract}（召唤师 {owner} 必须与契约兽同时在阵）")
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
