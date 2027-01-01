#!/usr/bin/env python3
"""服务端战报回放门禁：真实挑战后、再次求解/开战前核对本地模拟口径。

核对四类事实：
1. 初始气势：服务端 br 双方 cts[].vigour 与关卡 own_initial_vigour / enemy_initial_vigour 一致；
2. 契约复生：未携带契约精灵时，模型不得保留无条件 revives；
3. 进场生命：关卡面板经 battle_start 后的 maxHp 与服务端 br 的 maxHp 一致（容差 2%）；
4. 结果与主行动序列：在给定 seed 集合中，至少一个 seed 复现真实胜负且前 3 个主行动
   （阵营/站位/普攻或超杀）一致；否则说明模型或关卡口径仍与实战不一致。

退出码：0=门禁通过；2=存在不一致；1=输入错误。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
REPO = os.path.dirname(HERE)

from engine import Battle, load_rules  # noqa: E402
from log_events import extract_opening_actions, opening_model_gaps  # noqa: E402
from owned_contracts import find_owned_file, load_owned_contracts  # noqa: E402


def load_compliance_guard():
    path = os.path.join(REPO, "scripts", "aoqi-compliance-guard.py")
    spec = importlib.util.spec_from_file_location("aoqi_compliance_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def extract_raw_br(log_doc) -> dict:
    if isinstance(log_doc, dict):
        if isinstance(log_doc.get("raw"), dict):
            return log_doc["raw"]
        if isinstance(log_doc.get("writeResponse"), dict) and isinstance(log_doc["writeResponse"].get("br"), dict):
            return log_doc["writeResponse"]["br"]
        if isinstance(log_doc.get("br"), dict):
            return log_doc["br"]
        if "or" in log_doc or "fr" in log_doc:
            return log_doc
    raise ValueError("战斗日志缺少 raw/br 战斗对象")


def _cell_of(c: dict):
    try:
        x, y = int(c.get("x")), int(c.get("y"))
        if 0 <= x <= 2 and 0 <= y <= 2:
            return y * 3 + x
    except (TypeError, ValueError):
        pass
    return None


def extract_team_obs(br: dict, team_index: int) -> list[dict]:
    teams = ((br.get("or") or {}).get("team") or [])
    if not isinstance(teams, list) or len(teams) <= team_index:
        return []
    out = []
    team = teams[team_index] if isinstance(teams[team_index], dict) else {}
    for player in team.get("players") or []:
        for c in (player.get("cts") or []) if isinstance(player, dict) else []:
            if not isinstance(c, dict):
                continue
            try:
                vigour = int(c.get("vigour"))
            except (TypeError, ValueError):
                vigour = None
            out.append({
                "id": c.get("id"), "raceId": c.get("raceId"), "name": c.get("name") or "",
                "cell": _cell_of(c), "maxHp": c.get("maxHp"), "hp": c.get("hp"),
                "vigour": vigour, "shp": c.get("shp"),
            })
    return out


def _ordered_raw_actions(br: dict) -> list[dict]:
    out: list[dict] = []
    for seg in br.get("fr") or []:
        if not isinstance(seg, dict):
            continue
        for a in seg.get("rl") or []:
            if not isinstance(a, dict):
                continue
            if a.get("cti") not in (0, 1) or a.get("cci") is None or a.get("si") is None:
                continue
            out.append(a)
    return out


def _main_queue_order(raw_actions: list[dict]) -> dict[int, list]:
    """用 seqa/seqb 还原该侧主行动的固定循环队列顺序。

    日志里主行动会把自己从余队列移除，额外出手的余队列仍包含自身；伴随单位
    （异灵/神使）不在任何主队列里。首条主行动的「自身 + 余队列」即本轮完整顺序，
    之后按该顺序循环匹配即可同时排除额外动作、伴随单位与同一技能的多段重复记录。
    旧日志没有余队列字段时返回空，由调用方回退旧口径。
    """
    orders: dict[int, list] = {}
    for cti, seq_key in ((0, "seqa"), (1, "seqb")):
        for a in raw_actions:
            if a.get("cti") != cti:
                continue
            seq = a.get(seq_key)
            if not isinstance(seq, list):
                continue
            cci = a.get("cci")
            if cci is None or cci in seq:
                continue
            order = [cci]
            for x in seq:
                if x not in order:
                    order.append(x)
            if order:
                orders[cti] = order
                break
    return orders


def extract_main_actions(br: dict) -> list[dict]:
    """从服务端 rl 动作流提取双方真实主行动（忽略额外连击/通灵/连携）。

    优先按 seqa/seqb 余队列识别：主行动会移除自身，额外出手不会；不属于主队列的
    伴随单位（异灵/神使）不计入主行动。旧日志没有余队列字段时回退到每方每 pr
    首个动作（兼容历史夹具）。
    """
    id_to_cell = {}
    for team_index in (0, 1):
        for u in extract_team_obs(br, team_index):
            if u.get("id") is not None:
                id_to_cell[(team_index, u["id"])] = u.get("cell")
    raw_actions = _ordered_raw_actions(br)
    orders = _main_queue_order(raw_actions)
    cursor = {cti: 0 for cti in orders}
    actions: list[dict] = []
    seen: set[tuple] = set()
    for a in raw_actions:
        cti = a.get("cti")
        cci = a.get("cci")
        si = a.get("si")
        pr = a.get("pr")
        if cti not in (0, 1) or cci is None or si is None:
            continue
        if cti in orders:
            order = orders[cti]
            seq_key = "seqa" if cti == 0 else "seqb"
            seq = a.get(seq_key)
            is_extra = isinstance(seq, list) and cci in seq
            if order[cursor[cti]] != cci or is_extra:
                continue
            cursor[cti] = (cursor[cti] + 1) % len(order)
        else:
            if pr is None:
                continue
            key = (pr, cti)
            if key in seen:
                continue
            seen.add(key)
        try:
            is_super = int(str(si)[0]) == 2
        except (TypeError, ValueError):
            is_super = str(si).startswith("2")
        actions.append({
            "pr": pr, "side": "A" if cti == 0 else "B",
            "cell": id_to_cell.get((cti, cci)), "uid": cci, "si": si,
            "kind": "super" if is_super else "normal",
        })
    return actions


def _build_model_index(models_dir: str) -> tuple[dict[str, str], dict[str, str], dict[str, list[str]]]:
    """返回唯一名称映射、race 映射与同名 sid 组；同名组用于按 raceId 排除别名模型。"""
    by_name: dict[str, str] = {}
    by_race: dict[str, str] = {}
    groups: dict[str, list[str]] = {}
    ambiguous_names: set[str] = set()
    for fn in sorted(os.listdir(models_dir)):
        if not fn.endswith(".json"):
            continue
        try:
            md = load_json(os.path.join(models_dir, fn))
        except Exception:
            continue
        sid = str(md.get("sid") or fn[:-5])
        name = str(md.get("name") or "")
        race = md.get("raceId")
        if race is not None:
            by_race.setdefault(str(race), sid)
        if name:
            group = groups.setdefault(name, [])
            if sid not in group:
                group.append(sid)
            if name in by_name and by_name[name] != sid:
                ambiguous_names.add(name)
            else:
                by_name[name] = sid
    for name in ambiguous_names:
        by_name.pop(name, None)
    return by_name, by_race, groups


def build_model_maps(models_dir: str) -> tuple[dict[str, str], dict[str, str]]:
    by_name, by_race, _ = _build_model_index(models_dir)
    return by_name, by_race


def _resolve_log_sid(unit: dict, by_name: dict[str, str], by_race: dict[str, str],
                     groups: dict[str, list[str]], owned_by_id: dict[int, str]) -> tuple[str | None, str]:
    """解析日志己方单位 sid：优先拥有清单实例 id，其次唯一名称，最后同名组 + raceId。"""
    try:
        uid = int(unit.get("id"))
    except (TypeError, ValueError):
        uid = None
    if uid is not None and uid in owned_by_id:
        return owned_by_id[uid], "owned-id"
    name = str(unit.get("name") or "")
    if name in by_name:
        return by_name[name], "name"
    race = str(unit.get("raceId")) if unit.get("raceId") is not None else ""
    if race and race in by_race:
        sid = by_race[race]
        # 若 race 映射到别名文件，优先同名组中排除别名后的唯一实体
        group = groups.get(name) or []
        non_alias = [x for x in group if x != race]
        if len(non_alias) == 1:
            return non_alias[0], "race-non-alias"
        return sid, "race"
    group = groups.get(name) or []
    if len(group) == 1:
        return group[0], "name-group"
    non_alias = [x for x in group if x != race]
    if len(non_alias) == 1:
        return non_alias[0], "race-non-alias"
    return None, "unresolved"


def derive_lineup_from_log(br: dict, models_dir: str, owned: dict | None = None) -> list[tuple[int, str]]:
    by_name, by_race, groups = _build_model_index(models_dir)
    owned_by_id: dict[int, str] = {}
    if isinstance(owned, dict) and owned.get("available"):
        for sid, rec in (owned.get("pet_by_sid") or {}).items():
            if not isinstance(rec, dict):
                continue
            try:
                uid = int(rec.get("id"))
            except (TypeError, ValueError):
                continue
            if uid:
                owned_by_id[uid] = str(sid)
    lineup: list[tuple[int, str]] = []
    for u in extract_team_obs(br, 0):
        sid, how = _resolve_log_sid(u, by_name, by_race, groups, owned_by_id)
        if u.get("cell") is None or not sid:
            raise ValueError(
                f"无法从日志解析己方精灵：cell={u.get('cell')} id={u.get('id')} "
                f"raceId={u.get('raceId')} name={u.get('name')!r}")
        lineup.append((int(u["cell"]), sid))
    if not lineup:
        raise ValueError("战斗日志中没有己方队伍")
    return sorted(lineup)


def check_initial_vigour(stage: dict, own_obs: list[dict], enemy_obs: list[dict],
                         lineup: list[tuple[int, str]]) -> tuple[list[dict], list[dict]]:
    mismatches: list[dict] = []
    warnings: list[dict] = []
    own_cell_sid = {int(c): str(s) for c, s in lineup}
    for u in own_obs:
        cell = u.get("cell")
        sid = own_cell_sid.get(int(cell)) if cell is not None else None
        if not sid or u.get("vigour") is None:
            continue
        actual = stage.get("own_initial_vigour") or {}
        got = actual.get(str(sid))
        if got is None or int(got) != int(u["vigour"]):
            mismatches.append({
                "field": "own_initial_vigour", "sid": str(sid), "cell": cell,
                "stage": got, "log": int(u["vigour"]),
            })
    entries = [e for e in (stage.get("enemy") or []) if isinstance(e, dict)]
    by_race: dict[str, dict] = {}
    by_cell: dict[int, list[dict]] = {}
    for e in entries:
        if e.get("raceId") is not None:
            by_race[str(e["raceId"])] = e
        try:
            by_cell.setdefault(int(e["cell"]), []).append(e)
        except (KeyError, TypeError, ValueError):
            continue
    explicit = stage.get("enemy_initial_vigour") or {}
    flags = stage.get("enemy_flags") or {}
    seen_cells: set[tuple] = set()
    for u in enemy_obs:
        cell = u.get("cell")
        if cell is None or u.get("vigour") is None:
            continue
        entry = None
        race = str(u.get("raceId")) if u.get("raceId") is not None else None
        if race and race in by_race:
            entry = by_race[race]
        else:
            cands = by_cell.get(int(cell)) or []
            if len(cands) == 1:
                entry = cands[0]
            else:
                for e in cands:
                    if race and str(e.get("sid")) == race:
                        entry = e
                        break
        if not entry:
            continue
        sid = str(entry.get("sid"))
        key = (int(cell), sid)
        if key in seen_cells:
            continue
        seen_cells.add(key)
        vig = int(u["vigour"])
        got = explicit.get(str(sid))
        flag_ok = vig >= 100 and int((flags.get(str(sid)) or {}).get("回气储备", 0) or 0) >= 1
        if got is not None and int(got) != vig:
            mismatches.append({
                "field": "enemy_initial_vigour", "sid": str(sid), "cell": cell,
                "stage": got, "log": vig,
            })
        elif got is None and vig < 100 and not flag_ok:
            mismatches.append({
                "field": "enemy_initial_vigour", "sid": str(sid), "cell": cell,
                "stage": None, "log": vig,
            })
    return mismatches, warnings


def audit_contract_revive(lineup: list[tuple[int, str]], models_dir: str) -> list[dict]:
    """未携带契约精灵时，模型若有 revives 且由 grant_revive 触发对应契约 sid，判为模拟虚高。"""
    lineup_sids = {str(sid) for _, sid in lineup}
    issues: list[dict] = []
    for _, sid in lineup:
        path = os.path.join(models_dir, f"{sid}.json")
        if not os.path.exists(path):
            continue
        md = load_json(path)
        if not md.get("revives"):
            continue
        contract_targets: set[str] = set()
        for trig in md.get("triggers") or []:
            for op in (trig.get("do") or []) if isinstance(trig, dict) else []:
                if isinstance(op, dict) and op.get("op") == "grant_revive" and op.get("sid") is not None:
                    contract_targets.add(str(op["sid"]))
        missing_contracts = sorted(contract_targets - lineup_sids)
        if contract_targets and missing_contracts:
            issues.append({
                "sid": str(sid), "name": md.get("name"),
                "reason": "模型带无条件 revives，但其 grant_revive 目标契约精灵不在本阵",
                "contractTargets": sorted(contract_targets),
                "missingContracts": missing_contracts,
            })
    return issues


def stage_contract_issues(stage: dict, lineup: list[tuple[int, str]]) -> list[dict]:
    """校验关卡固化 own_contracts 与当前阵型一致：契约兽在阵时必须有对应召唤师。"""
    pos = {str(sid): int(cell) for cell, sid in lineup}
    issues: list[dict] = []
    for spec in stage.get("own_contracts") or []:
        if not isinstance(spec, dict):
            continue
        owner, contract = str(spec.get("owner") or ""), str(spec.get("contract") or "")
        if not owner or not contract:
            continue
        if contract not in pos and owner not in pos:
            continue
        if contract in pos and owner not in pos:
            issues.append({"owner": owner, "contract": contract,
                           "reason": "契约兽在阵但缺少召唤师（必须同时在阵）"})
    return issues


def resolve_lineup_contracts(lineup: list[tuple[int, str]], owned: dict | None) -> list[dict]:
    """本阵同时上阵的召唤师-契约兽配对；未提供拥有清单时为空。"""
    if not isinstance(owned, dict) or not owned.get("available"):
        return []
    lineup_sids = {str(sid) for _, sid in lineup}
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for pair in owned.get("pairs") or []:
        owner, contract = str(pair.get("owner")), str(pair.get("contract"))
        key = (owner, contract)
        if owner in lineup_sids and contract in lineup_sids and key not in seen:
            seen.add(key)
            out.append({"owner": owner, "contract": contract})
    return out


def apply_owned_contracts(stage: dict, contracts: list[dict]) -> dict:
    """把本阵生效的契约关系写入关卡副本；生命倍率仅保留关卡显式配置，不默认 ×1.3。"""
    st = copy.deepcopy(stage)
    if contracts:
        existing = [x for x in (st.get("own_contracts") or []) if isinstance(x, dict)]
        explicit_mult = {}
        for spec in existing:
            key = (str(spec.get("owner")), str(spec.get("contract")))
            mult = spec.get("lifeMult", spec.get("life_mult"))
            if mult is not None:
                explicit_mult[key] = mult
        merged: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for spec in existing + contracts:
            key = (str(spec.get("owner")), str(spec.get("contract")))
            if key[0] and key[1] and key not in seen:
                seen.add(key)
                row = {"owner": key[0], "contract": key[1]}
                if key in explicit_mult:
                    row["lifeMult"] = explicit_mult[key]
                merged.append(row)
        st["own_contracts"] = merged
    return st


def check_max_hp(stage: dict, own_obs: list[dict], enemy_obs: list[dict],
                 lineup: list[tuple[int, str]], panels: dict | None,
                 stargods: dict | None, effects: dict | None,
                 rules: dict, rel_tol: float = 0.02,
                 owned: dict | None = None, flags: dict | None = None) -> list[dict]:
    st = apply_owned_contracts(stage, resolve_lineup_contracts(lineup, owned))
    if panels:
        st["own_panel"] = panels
    if flags:
        st["own_flags"] = flags
    if stargods:
        st["own_stargod"] = stargods
    if effects:
        st["own_effects"] = effects
    enemy = [(e["cell"], e["sid"]) for e in st.get("enemy") or []]
    battle = Battle(rules, st, list(lineup), enemy, max_rounds=1, seed=1, policy="column")
    battle._assign_dragon_lord_authority()
    battle._fire_battle_start()
    battle._apply_stage_rule()
    obs_by_side_cell = {
        "A": {int(u["cell"]): u for u in own_obs if u.get("cell") is not None},
        "B": {int(u["cell"]): u for u in enemy_obs if u.get("cell") is not None},
    }
    mismatches: list[dict] = []
    for u in battle.units:
        obs = obs_by_side_cell.get(u.side, {}).get(int(u.cell))
        if not obs:
            continue
        try:
            actual = float(obs.get("maxHp"))
        except (TypeError, ValueError):
            continue
        if actual <= 0:
            continue
        diff = abs(float(u.max_hp) - actual)
        if diff > max(1.0, actual * rel_tol):
            mismatches.append({
                "side": u.side, "cell": u.cell, "sid": u.sid,
                "simulated": round(float(u.max_hp), 1), "log": round(actual, 1),
                "diff": round(float(u.max_hp) - actual, 1),
            })
    return mismatches


def check_initial_shield(stage: dict, own_obs: list[dict], enemy_obs: list[dict],
                         lineup: list[tuple[int, str]], panels: dict | None,
                         stargods: dict | None, effects: dict | None,
                         rules: dict, rel_tol: float = 0.02,
                         owned: dict | None = None, flags: dict | None = None) -> list[dict]:
    """核对进场灵盾：按战报 shp（缺省跳过）与模拟 battle_start + 关卡初始灵盾覆盖比对。"""
    st = apply_owned_contracts(stage, resolve_lineup_contracts(lineup, owned))
    if panels:
        st["own_panel"] = panels
    if flags:
        st["own_flags"] = flags
    if stargods:
        st["own_stargod"] = stargods
    if effects:
        st["own_effects"] = effects
    enemy = [(e["cell"], e["sid"]) for e in st.get("enemy") or []]
    battle = Battle(rules, st, list(lineup), enemy, max_rounds=1, seed=1, policy="column")
    battle._assign_dragon_lord_authority()
    battle._fire_battle_start()
    battle._apply_initial_shields()
    battle._apply_stage_rule()
    obs_by_side_cell = {
        "A": {int(u["cell"]): u for u in own_obs if u.get("cell") is not None},
        "B": {int(u["cell"]): u for u in enemy_obs if u.get("cell") is not None},
    }
    mismatches: list[dict] = []
    for u in battle.units:
        obs = obs_by_side_cell.get(u.side, {}).get(int(u.cell))
        if not obs or obs.get("shp") is None:
            continue
        try:
            actual = float(obs.get("shp"))
        except (TypeError, ValueError):
            continue
        if actual < 0:
            continue
        sim = float(u.shield)
        if abs(sim - actual) > max(1.0, max(actual, sim) * rel_tol):
            mismatches.append({
                "side": u.side, "cell": u.cell, "sid": u.sid,
                "simulated": round(sim, 1), "log": round(actual, 1),
                "diff": round(sim - actual, 1),
            })
    return mismatches


def compare_trace(real_actions: list[dict], sim_trace: list[dict]) -> dict:
    limit = min(len(real_actions), 8)
    matched = 0
    for i in range(limit):
        r = real_actions[i]
        if i >= len(sim_trace):
            break
        s = sim_trace[i]
        if (r.get("side") == s.get("side") and r.get("cell") == s.get("cell")
                and r.get("kind") == s.get("kind")):
            matched += 1
        else:
            break
    required = min(len(real_actions), 3)
    return {
        "matchedPrefix": matched,
        "requiredPrefix": required,
        "totalReal": len(real_actions),
        "passed": matched >= required and required > 0,
        "realPrefix": real_actions[:limit],
        "simPrefix": sim_trace[:limit],
    }


def simulate_seed(stage: dict, lineup, panels, stargods, effects, rules,
                  seed: int, max_rounds: int, policy: str,
                  owned: dict | None = None, flags: dict | None = None) -> tuple[dict, list[dict]]:
    st = apply_owned_contracts(stage, resolve_lineup_contracts(lineup, owned))
    if panels:
        st["own_panel"] = panels
    if flags:
        st["own_flags"] = flags
    if stargods:
        st["own_stargod"] = stargods
    if effects:
        st["own_effects"] = effects
    enemy = [(e["cell"], e["sid"]) for e in st.get("enemy") or []]
    battle = Battle(rules, st, list(lineup), enemy, max_rounds=max_rounds, seed=seed, policy=policy)
    res = battle.score()
    return res, list(battle.action_trace)


def load_lineup_file(path: str, stage_id: str, br: dict, models_dir: str,
                     owned: dict | None = None) -> list[tuple[int, str]]:
    if not path:
        return derive_lineup_from_log(br, models_dir, owned=owned)
    doc = load_json(path)
    raw = None
    if isinstance(doc, dict):
        if stage_id in doc:
            raw = doc[stage_id]
        elif "all" in doc:
            raw = doc["all"]
        elif "lineup" in doc:
            raw = doc["lineup"]
    else:
        raw = doc
    if raw is None:
        raise ValueError(f"布阵文件里找不到关卡 {stage_id}（需要该键或 all）")
    if isinstance(raw, str):
        out = []
        for part in raw.split(","):
            if part.strip():
                c, s = part.split(":", 1)
                out.append((int(c), str(s).strip()))
        return sorted(out)
    out = [(int(x[0]), str(x[1])) for x in raw]
    return sorted(out)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="服务端战报回放门禁")
    ap.add_argument("--battle-log", required=True, help="服务端战斗日志 JSON（仓库外）")
    ap.add_argument("--stage-file", required=True, help="校准后的关卡文件（仓库外或 sim/stages）")
    ap.add_argument("--lineup-file", help="当前布阵 JSON；省略时按日志己方实例 id/拥有清单解析")
    ap.add_argument("--own-file", help="己方候选池（仅用于检查 sid 是否存在，可不传）")
    ap.add_argument("--panel-file", help="己方实际面板 JSON")
    ap.add_argument("--flags-file", help="己方初始 flag JSON")
    ap.add_argument("--stargod-file", help="己方星神槽位 JSON")
    ap.add_argument("--astrolabe-file", help="己方星轨配置 JSON（与 confirm 同口径记录/审计）")
    ap.add_argument("--yuanhun-file", help="己方元魂等阶 JSON（与 confirm 同口径记录/审计）")
    ap.add_argument("--effects-file", help="己方非战斗外效果 JSON")
    ap.add_argument("--owned-file", help="己方拥有清单 aoqi-owned.json（用于解析日志阵容实例 id 与契约兽配对；省略时按 --own-file 同目录自动查找）")
    ap.add_argument("--seeds", default="1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16",
                    help="待搜索/回放验证的 seed 列表")
    ap.add_argument("--max-rounds", type=int, default=30)
    ap.add_argument("--policy", default="column",
                    choices=["kill", "threat", "soul", "random", "column"])
    ap.add_argument("--max-hp-rel-tol", type=float, default=0.02)
    ap.add_argument("--out", help="回放门禁结果 JSON（建议仓库外）")
    ap.add_argument("--quiet", action="store_true")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        log_doc = load_json(args.battle_log)
        br = extract_raw_br(log_doc)
        stage = load_json(args.stage_file)
        stage_id = str(stage.get("id") or os.path.splitext(os.path.basename(args.stage_file))[0])
        models_dir = os.path.join(HERE, "models")
        owned_path = args.owned_file or (find_owned_file(args.own_file) if args.own_file else None)
        if args.owned_file and not os.path.isfile(args.owned_file):
            raise ValueError(f"找不到拥有清单：{args.owned_file}")
        owned = load_owned_contracts(owned_path) if owned_path else {}
        lineup = load_lineup_file(args.lineup_file, stage_id, br, models_dir, owned=owned)
        own_obs = extract_team_obs(br, 0)
        enemy_obs = extract_team_obs(br, 1)
        real_actions = extract_main_actions(br)
        opening = extract_opening_actions(br)
        opening_gaps = opening_model_gaps(opening, models_dir)
        panels = load_json(args.panel_file) if args.panel_file else {}
        flags = load_json(args.flags_file) if args.flags_file else {}
        stargods = load_json(args.stargod_file) if args.stargod_file else {}
        astrolabe = load_json(args.astrolabe_file) if args.astrolabe_file else {}
        yuanhun = load_json(args.yuanhun_file) if args.yuanhun_file else {}
        effects = load_json(args.effects_file) if args.effects_file else {}
        rules = load_rules()
    except Exception as exc:
        print(f"回放门禁输入错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    actual_winner = "A" if str(br.get("win")) in ("0", "A", "a") or br.get("win") == 0 else "B"
    vig_mismatch, vig_warnings = check_initial_vigour(stage, own_obs, enemy_obs, lineup)
    contract_issues = audit_contract_revive(lineup, models_dir)
    stage_contract_problems = stage_contract_issues(stage, lineup)
    active_contracts = resolve_lineup_contracts(lineup, owned)
    hp_mismatch = check_max_hp(
        stage, own_obs, enemy_obs, lineup, panels, stargods, effects, rules,
        rel_tol=float(args.max_hp_rel_tol), owned=owned, flags=flags)
    shield_mismatch = check_initial_shield(
        stage, own_obs, enemy_obs, lineup, panels, stargods, effects, rules,
        rel_tol=float(args.max_hp_rel_tol), owned=owned, flags=flags)
    seeds: list[int] = []
    for part in str(args.seeds).split(","):
        if part.strip():
            val = int(part.strip())
            if val not in seeds:
                seeds.append(val)
    seed_rows = []
    matched_seeds = []
    for seed in seeds:
        res, trace = simulate_seed(
            stage, lineup, panels, stargods, effects, rules,
            seed=seed, max_rounds=int(args.max_rounds), policy=args.policy,
            owned=owned, flags=flags)
        trace_cmp = compare_trace(real_actions, trace)
        outcome_ok = res.get("winner") == actual_winner
        seed_rows.append({
            "seed": seed, "winner": res.get("winner"), "aliveA": res.get("alive_a"),
            "aliveB": res.get("alive_b"), "rounds": res.get("rounds"),
            "outcomeMatches": outcome_ok, "trace": trace_cmp,
        })
        if outcome_ok and trace_cmp["passed"]:
            matched_seeds.append(seed)
    outcome_ok = bool(matched_seeds)
    policy_ok = args.policy == "column"
    calibration = load_compliance_guard().audit_stage_calibration(
        stage, require_audit=bool(stage.get("enemy_inference")))
    ok = ((not vig_mismatch) and (not contract_issues) and (not stage_contract_problems)
          and (not hp_mismatch) and (not shield_mismatch) and (not opening_gaps)
          and outcome_ok and policy_ok and calibration.get("ok") is True)
    with open(args.battle_log, "rb") as _bf:
        _battle_log_sha256 = hashlib.sha256(_bf.read()).hexdigest()
    summary = {
        "schema": "aoqi-replay-gate/1",
        "ok": ok,
        "policy": args.policy,
        "stage": stage_id,
        "stageFile": os.path.abspath(args.stage_file),
        "battleLog": os.path.abspath(args.battle_log),
        "battleLogSha256": _battle_log_sha256,
        "battleId": br.get("bi"),
        "lineup": [[c, s] for c, s in lineup],
        "profileFiles": {
            "panels": os.path.abspath(args.panel_file) if args.panel_file else None,
            "flags": os.path.abspath(args.flags_file) if args.flags_file else None,
            "stargods": os.path.abspath(args.stargod_file) if args.stargod_file else None,
            "astrolabe": os.path.abspath(args.astrolabe_file) if args.astrolabe_file else None,
            "yuanhun": os.path.abspath(args.yuanhun_file) if args.yuanhun_file else None,
            "effects": os.path.abspath(args.effects_file) if args.effects_file else None,
            "panelCount": len(panels) if isinstance(panels, dict) else 0,
            "flagsCount": len(flags) if isinstance(flags, dict) else 0,
            "stargodCount": len(stargods) if isinstance(stargods, dict) else 0,
            "astrolabeCount": len(astrolabe) if isinstance(astrolabe, dict) else 0,
            "yuanhunCount": len(yuanhun) if isinstance(yuanhun, dict) else 0,
            "effectsCount": len(effects) if isinstance(effects, dict) else 0,
        },
        "checks": {
            "initialVigour": {"ok": not vig_mismatch, "mismatches": vig_mismatch,
                              "warnings": vig_warnings},
            "contractRevive": {"ok": not contract_issues, "issues": contract_issues},
            "contracts": {
                "ok": not stage_contract_problems, "ownedFile": owned_path,
                "available": bool(owned.get("available")),
                "active": active_contracts, "stageIssues": stage_contract_problems,
            },
            "maxHp": {"ok": not hp_mismatch, "mismatches": hp_mismatch,
                      "relTol": float(args.max_hp_rel_tol)},
            "initialShield": {"ok": not shield_mismatch, "mismatches": shield_mismatch,
                              "relTol": float(args.max_hp_rel_tol)},
            "openingActions": {"ok": not opening_gaps, "available": opening.get("available"),
                               "actionCount": opening.get("actionCount"),
                               "transforms": opening.get("transforms") or [],
                               "gaps": opening_gaps},
            "outcomeReplay": {
                "ok": outcome_ok, "actualWinner": actual_winner,
                "matchedSeeds": matched_seeds, "seeds": seed_rows,
                "realMainActions": real_actions[:16],
            },
            "policy": {
                "ok": policy_ok, "policy": args.policy,
                "required": "column",
            },
            "calibrationEvidence": calibration,
        },
    }
    out_path = args.out
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
            f.write("\n")
    if not args.quiet:
        print(json.dumps({
            "ok": ok, "battleId": br.get("bi"), "stage": stage_id,
            "initialVigourMismatches": len(vig_mismatch),
            "contractIssues": len(contract_issues),
            "activeContracts": active_contracts,
            "maxHpMismatches": len(hp_mismatch),
            "openingModelGaps": len(opening_gaps),
            "actualWinner": actual_winner, "matchedSeeds": matched_seeds,
            "out": os.path.abspath(out_path) if out_path else None,
        }, ensure_ascii=False, indent=1))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
