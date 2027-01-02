# -*- coding: utf-8 -*-
#!/usr/bin/env python3
"""基于账号拥有精灵，对可获取精灵做只读收益排序（挑战 / 挑战进化 / 活动进化 / 直接领取）。

数据来源（全部本地只读）：
- 账号培养快照（默认仓库外 ../aoqi-cultivation-state.json）：已拥有精灵、战力；
- H5 图鉴字典缓存（.spirits-cache/pet-dict.json）：获得方式文字 birth 与入口按钮 send；
  按 birth 区分 `direct_challenge`（直接挑战）、`evolution_challenge`（挑战进化）、
  `event_evolution`（活动进化）、`direct_claim`（可直接领取/参与领取）四类；
- 图鉴归档 docs/data/spirits/*.json：时代 / 职业 / 属性 / 图鉴战力；
- docs/data/modeled-sids.json 与 sim/stages/*.json：本地模型和关卡建模情况。

排序口径（透明可复算，不代表官方强度结论）：
- benefitScore（收益）= 35% 时代 + 25% 图鉴战力 + 25% 职业缺口 + 15% 属性覆盖；
  - 时代：灵初 100，神运 65；默认只筛这两个时代；
  - 图鉴战力：相对账号当前最高战力归一；
  - 职业缺口：账号同职业数量越少、相对同职业最高战力越高，得分越高；
  - 属性覆盖：账号同属性越少得分越高；
- readinessScore（可执行性）= 70% 本地关卡建模 + 30% 入口识别；
- priorityScore = 75% benefitScore + 25% readinessScore。
- 职业/属性缺口默认只统计灵初/神运已拥有精灵（`--stats-scope modern`），`--stats-scope all` 改为统计全部拥有；战力基准仍取账号最高战力。

默认按 priorityScore 排序；传 `--sort benefit` 可改按 benefitScore 排序，`--challenges-only`
只看直接挑战与挑战进化。每个候选附带 nextAction / nextActionHint，结果顶层附 recommendation，
明确下一步是可本地确认、补关卡模型、补前置/核入口还是走直接领取核验。进化类候选按官方
`pet-evo-config.json` 输出 prereqKnown / prereqNames / prereqRaces / prereqMet / prereqMissing，
并用名称与 raceId 双匹配拥有清单；同时递归展开多步前置链（prereqChain / firstMissing /
chainTruncated），标记每个节点的获取状态，前置未满足时 nextAction=get_prerequisite 并降权。

注意：本脚本只做本地只读评估，不验证活动入口当前是否在线，也不发送挑战请求。
即使排第一，也只有 canLocalConfirm=true 且属于挑战类（direct_challenge / evolution_challenge）
的候选才可继续走 solve/confirm；入口是否仍开放、活动进化的具体规则与领取条件需在已登录游戏页面只读核对。
`direct_claim` 候选可用 `scripts/aoqi-claim-check.py` 调用活动只读 getInfo 协议核验真实领取状态。
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.cultivation import cultivation_policy as POLICY  # noqa: F401
from aoqi.lineup import spirits_index as SPIRITS_INDEX  # noqa: F401

from .challenge_catalog import (  # noqa: E402,F401
    ACQUISITION_LABELS,
    ACQUISITION_TYPES,
    CHALLENGE_TYPES,
    DIRECT_CLAIM_MARKERS,
    ERA_RE,
    ERA_SCORE,
    EVOLUTION_TYPES,
    MAX_CHAIN_DEPTH,
    MODERN_ERAS,
    NON_CLAIM_MARKERS,
    OBTAIN_STATUS_LABELS,
    OBTAIN_STATUS_ORDER,
    OBTAIN_STATUS_SUMMARY_LABELS,
    OFFLINE_MARKERS,
    PREREQ_CATEGORIES,
    PREREQ_FILTER_LABELS,
    PREREQ_FILTERS,
    chain_node_status,
    chain_node_status_key,
    chain_step_label,
    classify_acquisition,
    classify_obtain,
    core_name,
    parse_entry,
    parse_era,
    prereq_category,
    summarize_prereq,
)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_DICT = os.path.join(REPO, ".spirits-cache", "pet-dict.json")
DEFAULT_DOCS_DIR = os.path.join(REPO, "docs", "data", "spirits")
DEFAULT_MODELED = os.path.join(REPO, "docs", "data", "modeled-sids.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_STAGES_DIR = os.path.join(REPO, "sim", "stages")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge-candidates.json")


from .challenge_candidates_core import (  # noqa: F401
    build_docs_lookup,
    build_prereq_chain,
    clamp,
    docs_as_index_rows,
    docs_form_available,
    evaluate_prereq,
    levenshtein,
    load_bridge_index,
    load_dictionary,
    load_docs_details,
    load_evo_config,
    load_modeled_ids,
    load_spirits_index,
    load_stage_targets,
    load_state_pets,
    match_owned_to_catalog,
    norm_match_name,
    normalize_name,
    read_json,
    resolve_docs_forms,
    score_candidate,
    strip_era_prefix,
)


def next_action(candidate: dict[str, Any]) -> tuple[str, str]:
    """按候选状态给出下一步只读动作代码与中文提示。"""
    acq = candidate.get("acquisitionType")
    prereq_met = candidate.get("prereqMet")
    if acq in EVOLUTION_TYPES and candidate.get("prereqKnown") and prereq_met is False:
        first = candidate.get("firstMissing") or {}
        missing = str(first.get("name") or "") or " / ".join(candidate.get("prereqMissing") or candidate.get("prereqNames") or [])
        label = chain_step_label(first)
        how = f"（{label}）" if label else ""
        return "get_prerequisite", f"先获取前置形态：{missing}{how}；之后再回来核对进化入口与条件。"
    prefix = ""
    if acq in EVOLUTION_TYPES:
        prefix = "前置形态已拥有；" if prereq_met is True else "前置形态待核对；"
    if acq == "direct_claim":
        return "claim_check", "用 scripts/aoqi-claim-check.py 只读核验活动当前是否可领取；离线图鉴记录不等于现在能领。"
    bridge = candidate.get("cultivationBridge") if isinstance(candidate.get("cultivationBridge"), dict) else None
    if bridge:
        status = str(bridge.get("confirmStatus") or "")
        if status == "confirmed":
            return "ready_to_challenge", (
                f"{prefix}本地确认已通过（{bridge.get('stageId')}）；仍需用户明确授权并从指定入口进入挑战。")
        if status in ("no_solution_found", "failed", "provisional", "unmodeled_rule",
                      "missing_panel", "missing_model", "needs_refresh", "needs_confirm", "stale_state"):
            top = bridge.get("topAction") if isinstance(bridge.get("topAction"), dict) else {}
            cmd = str(top.get("command") or "").strip()
            if cmd:
                return "cultivate_for_stage", (
                    f"{prefix}本地确认未通过（{status}）；先按桥接计划培养目标精灵：{cmd}"
                    "（只读预览命令，写操作需用户单独明确授权），完成后重跑本地求解/确认。")
            hint = (bridge.get("nextCommand") or {}).get("hint") if isinstance(bridge.get("nextCommand"), dict) else ""
            if status in ("no_solution_found", "failed", "provisional"):
                return "cultivate_for_stage", (
                    f"{prefix}本地确认未通过（{status}）；{hint or '先补齐瓶颈精灵培养或刷新状态/面板后重跑确认。'}")
            if status == "unmodeled_rule":
                return "add_stage_model", f"{prefix}关卡规则模型不完整；先补齐官方规则建模再做本地确认。"
            if status in ("missing_panel", "needs_refresh", "stale_state"):
                return "refresh_state", f"{prefix}{hint or '先刷新账号状态或面板画像。'}"
    if candidate.get("canLocalConfirm"):
        return "solve_confirm", f"{prefix}本地已有该关卡模型，可先做本地求解/确认预览，再决定是否进游戏挑战。"
    if candidate.get("modeled"):
        return "add_stage_model", f"{prefix}已有技能模型但缺关卡模型；先补关卡建模，或在游戏内核对入口与规则。"
    if acq in EVOLUTION_TYPES:
        return "live_check_evolution", f"{prefix}先核对活动/入口是否开放，再补技能与关卡模型。"
    return "live_check", "先在游戏内核对挑战入口是否仍开放，再补技能与关卡模型。"


def sort_candidates(candidates: list[dict[str, Any]], sort_by: str = "priority") -> list[dict[str, Any]]:
    """前置未满足的候选降权，其余按 priority（综合分）或 benefit（收益分）降序排序。"""
    def needs_prereq(c: dict[str, Any]) -> int:
        return 1 if c.get("prereqKnown") and c.get("prereqMet") is False else 0

    if sort_by == "benefit":
        candidates.sort(key=lambda c: (needs_prereq(c), -c["benefitScore"], -c["priorityScore"],
                                       -int(c["power"]), c["name"]))
    else:
        candidates.sort(key=lambda c: (needs_prereq(c), -c["priorityScore"], -c["benefitScore"],
                                       -int(c["power"]), c["name"]))
    return candidates


def build_candidates(state: dict[str, Any] | list[Any], dictionary: list[dict[str, Any]],
                     docs: dict[str, dict[str, Any]], modeled_ids: set[str],
                     stage_targets: dict[str, dict[str, list[str]]], eras: tuple[str, ...] | None = None,
                     acquisition_types: tuple[str, ...] | None = None,
                     sort_by: str = "priority",
                     evo_index: dict[str, dict[str, Any]] | None = None,
                     stats_scope: str = "modern",
                     index_rows: list[dict[str, Any]] | None = None,
                     prereq_filter: str = "all",
                     bridge_index: dict[str, dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if prereq_filter not in PREREQ_FILTERS:
        raise ValueError(f"未知前置筛选：{prereq_filter}（可选 {', '.join(PREREQ_FILTERS)}）")
    pets = state.get("pets") if isinstance(state, dict) else state
    if pets is None:
        pets = []
    pets = WRITE_UTILS.require_object_list(pets, label="账号状态 pets")

    owned_names: set[str] = set()
    owned_names_norm: set[str] = set()
    owned_race_ids: set[str] = set()
    for pet in pets:
        name = str(pet.get("name") or "").strip()
        if name:
            owned_names.add(name)
            owned_names_norm.add(normalize_name(name))
        race_id = str(pet.get("raceId") or "").strip()
        if race_id:
            owned_race_ids.add(race_id)

    owned_role_counts: dict[str, int] = {}
    owned_role_best: dict[str, float] = {}
    owned_attr_counts: dict[str, int] = {}
    scoped_count = 0
    scope_mode = "all" if stats_scope == "all" else "modern"
    evo_index = evo_index or {}
    catalog_by_norm: dict[str, dict[str, Any]] = {}
    for doc_name, item in (docs or {}).items():
        if not isinstance(item, dict):
            continue
        item_name = str(item.get("name") or doc_name or "").strip()
        norm = normalize_name(item_name)
        if norm and norm not in catalog_by_norm:
            catalog_by_norm[norm] = {**item, "name": item_name}

    # 已拥有统计：职业/属性只统计匹配公开图鉴的去重精灵，未匹配记录单独计数，不制造“未知”职业/属性。
    # 匹配规则与网页 matchPets 一致（含别名、末尾形态括号、同时代编辑距离容错）。
    matched_rows, unmatched_count = match_owned_to_catalog(pets, index_rows, docs)
    max_power = max(
        [float(p.get("power") or 0) for p in pets]
        + [float(r.get("power") or 0) for r in matched_rows.values()]
        + [0.0]
    )
    for row in matched_rows.values():
        pet_era = row["era"]
        if scope_mode == "modern" and pet_era not in ("", "未知") and pet_era not in MODERN_ERAS:
            continue
        scoped_count += 1
        role = row["role"]
        attr = row["attr"]
        power = row["power"]
        owned_role_counts[role] = owned_role_counts.get(role, 0) + 1
        owned_role_best[role] = max(owned_role_best.get(role, 0.0), power)
        owned_attr_counts[attr] = owned_attr_counts.get(attr, 0) + 1

    owned_stats = {
        "ownedCount": len(pets),
        "matchedCount": len(matched_rows),
        "unmatchedCount": unmatched_count,
        "scopedCount": scoped_count,
        "statsScope": scope_mode,
        "maxPower": max_power,
        "roleCounts": owned_role_counts,
        "roleBestPower": owned_role_best,
        "attrCounts": owned_attr_counts,
    }

    candidates: list[dict[str, Any]] = []
    excluded: dict[str, int] = {
        "notObtainable": 0,
        "typeFiltered": 0,
        "offline": 0,
        "noEntry": 0,
        "oldEra": 0,
        "alreadyOwned": 0,
        "duplicate": 0,
        "notInPublicCatalog": 0,
        "publicCatalogUnavailable": 0,
    }
    allowed_types = set(acquisition_types) if acquisition_types is not None else set(ACQUISITION_TYPES)
    seen_raw_names: set[str] = set()
    seen_candidate_keys: set[str] = set()
    docs_lookup = build_docs_lookup(docs)
    for row in dictionary:
        raw_name = str(row.get("name") or "").strip()
        if not raw_name:
            continue
        birth = str(row.get("birth") or "").strip()
        send = str(row.get("send") or "").strip()
        race_raw = row.get("raceId")
        race_id = str(race_raw) if race_raw is not None else ""
        acquisition_type = classify_acquisition(birth)

        if acquisition_type == "other":
            excluded["notObtainable"] += 1
            continue
        if acquisition_type not in allowed_types:
            excluded["typeFiltered"] += 1
            continue
        if any(marker in birth for marker in OFFLINE_MARKERS):
            excluded["offline"] += 1
            continue
        if not send:
            excluded["noEntry"] += 1
            continue
        raw_details = docs.get(raw_name) or {}
        raw_era = parse_era(raw_name, raw_details)
        if eras is not None and raw_era not in eras:
            excluded["oldEra"] += 1
            continue
        if raw_name in owned_names or (race_id and race_id in owned_race_ids):
            excluded["alreadyOwned"] += 1
            continue
        if raw_name in seen_raw_names:
            excluded["duplicate"] += 1
            continue
        seen_raw_names.add(raw_name)

        forms = resolve_docs_forms(raw_name, docs_lookup)
        if not forms:
            excluded["notInPublicCatalog"] += 1
            continue
        available_forms = [form for form in forms if docs_form_available(form)]
        if not available_forms:
            excluded["publicCatalogUnavailable"] += 1
            continue
        kept_forms: list[dict[str, Any]] = []
        for form in available_forms:
            sid = str(form.get("id") or "")
            if sid in matched_rows:
                excluded["alreadyOwned"] += 1
                continue
            if sid in seen_candidate_keys:
                excluded["duplicate"] += 1
                continue
            seen_candidate_keys.add(sid)
            kept_forms.append(form)
        if not kept_forms:
            continue

        entry = parse_entry(send)
        for form in kept_forms:
            canonical_name = str(form.get("name") or raw_name)
            details = form.get("doc") or {}
            model_sid = str(form.get("id") or "").strip() or None
            era = str(form.get("era") or "").strip() or raw_era
            target = core_name(canonical_name)
            raw_target = core_name(raw_name)
            stages: list[str] = []
            names_map = stage_targets.get("names") or {}
            for key in dict.fromkeys([target, raw_target]):
                if key:
                    stages.extend(names_map.get(key) or [])
            for key in dict.fromkeys([canonical_name, raw_name]):
                if key:
                    stages.extend(names_map.get(key) or [])
            if model_sid:
                stages.extend((stage_targets.get("sids") or {}).get(model_sid) or [])
            if race_id:
                stages.extend((stage_targets.get("raceIds") or {}).get(race_id) or [])
            stages = sorted(dict.fromkeys(stages))
            role = str(details.get("role") or "").strip() or "未知"
            attr = str(details.get("attr") or "").strip() or "未知"
            power = int(details.get("power") or 0)
            candidate: dict[str, Any] = {
                "id": model_sid or "",
                "name": canonical_name,
                "coreName": target,
                "dictRaceId": race_raw,
                "modelSid": model_sid,
                "era": era,
                "role": role,
                "attr": attr,
                "power": power,
                "birth": birth,
                "send": send,
                "acquisitionType": acquisition_type,
                "acquisitionLabel": ACQUISITION_LABELS[acquisition_type],
                "isChallenge": acquisition_type in ("direct_challenge", "evolution_challenge"),
                "isDirectClaim": acquisition_type == "direct_claim",
                "needsEvolution": acquisition_type in ("evolution_challenge", "event_evolution"),
                **entry,
                "modeled": bool(model_sid and model_sid in modeled_ids),
                "stages": stages,
                "canLocalConfirm": bool(stages),
                "requiresLiveCheck": True,
            }
            if canonical_name != raw_name:
                candidate["dictName"] = raw_name
            thumb = str(details.get("thumb") or "").strip()
            if thumb:
                candidate["thumb"] = thumb
            if bridge_index:
                for stage_id in stages:
                    if stage_id in bridge_index:
                        candidate["cultivationBridge"] = bridge_index[stage_id]
                        break
            candidate.update(score_candidate(candidate, owned_stats))
            if acquisition_type in EVOLUTION_TYPES:
                prereq = evaluate_prereq(canonical_name, evo_index, owned_names_norm, owned_race_ids)
                chain, chain_truncated = build_prereq_chain(canonical_name, evo_index, catalog_by_norm)
                for node in chain:
                    node_name = str(node.get("name") or "")
                    node_race = node.get("raceId")
                    node["owned"] = bool(
                        (node_name and normalize_name(node_name) in owned_names_norm)
                        or (node_race is not None and str(node_race) in owned_race_ids)
                    )
                candidate.update(prereq)
                first_missing = None
                if prereq["prereqKnown"] and prereq["prereqMet"] is False:
                    first_missing = next((n for n in chain if not n["owned"]), None)
                    if first_missing is None:
                        missing_name = (prereq["prereqMissing"] or [""])[0]
                        first_missing = {"name": missing_name, "owned": False}
                candidate["prereqChain"] = chain
                candidate["firstMissing"] = first_missing
                candidate["chainTruncated"] = bool(chain_truncated)
            else:
                prereq = {"prereqKnown": False, "prereqNames": [], "prereqRaces": [],
                          "prereqMet": None, "prereqMissing": []}
                candidate.update(prereq)
                candidate["prereqChain"] = []
                candidate["firstMissing"] = None
                candidate["chainTruncated"] = False
            if acquisition_type in EVOLUTION_TYPES:
                if not prereq["prereqKnown"]:
                    candidate["reasons"].append("前置形态待核对（官方进化配置未匹配）")
                elif prereq["prereqMet"]:
                    req_text = " / ".join(prereq["prereqNames"]) or " / ".join(str(x) for x in prereq["prereqRaces"])
                    candidate["reasons"].append(f"前置形态已拥有：{req_text}")
                else:
                    candidate["reasons"].append(f"前置形态未拥有：{' / '.join(prereq['prereqMissing'])}")
                    if candidate.get("firstMissing"):
                        fm = candidate["firstMissing"]
                        label = chain_step_label(fm)
                        how = f"（{label}）" if label else ""
                        candidate["reasons"].append(f"最早缺失形态：{fm['name']}{how}")
            action, hint = next_action(candidate)
            candidate["nextAction"] = action
            candidate["nextActionHint"] = hint
            candidates.append(candidate)

    if prereq_filter != "all":
        candidates = [c for c in candidates if prereq_category(c) == prereq_filter]
    acquisition_summary = {key: 0 for key in ACQUISITION_TYPES}
    for c in candidates:
        acquisition_summary[c["acquisitionType"]] += 1
    sort_candidates(candidates, sort_by)
    prereq_summary = summarize_prereq(candidates)
    summary = {
        "ownedSummary": owned_stats,
        "dictionaryCount": len(dictionary),
        "excluded": excluded,
        "acquisitionSummary": acquisition_summary,
        "prereqSummary": prereq_summary,
        "prereqFilter": prereq_filter,
        "candidateCount": len(candidates),
        "bridgeAppliedCount": sum(1 for c in candidates if c.get("cultivationBridge")),
    }
    return candidates, summary

def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="基于账号拥有精灵，对挑战获得的可获取精灵做只读收益排序")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"账号培养/拥有快照 JSON（默认 {DEFAULT_STATE}）")
    ap.add_argument("--dict-file", default=DEFAULT_DICT,
                    help=f"图鉴字典 JSON（含 birth/send；默认 {DEFAULT_DICT}）")
    ap.add_argument("--docs-dir", default=DEFAULT_DOCS_DIR, help="图鉴归档目录（docs/data/spirits）")
    ap.add_argument("--modeled-file", default=DEFAULT_MODELED, help="已建模 sid 列表 JSON")
    ap.add_argument("--evo-config-file", default=DEFAULT_EVO_CONFIG,
                    help=f"官方进化配置（默认 {DEFAULT_EVO_CONFIG}）")
    ap.add_argument("--stages-dir", default=DEFAULT_STAGES_DIR, help="关卡目录（sim/stages）")
    ap.add_argument("--eras", default="灵初,神运",
                    help="纳入候选的时代，逗号分隔；传 all 表示不过滤时代（默认 灵初,神运）")
    ap.add_argument("--acquisition-types", default="",
                    help="只筛指定获取方式，逗号分隔：direct_challenge,evolution_challenge,event_evolution,direct_claim；默认四类全含")
    ap.add_argument("--challenges-only", action="store_true", help="只看直接挑战与挑战进化类（direct_challenge,evolution_challenge）")
    ap.add_argument("--evolutions-only", action="store_true", help="只看进化类（evolution_challenge,event_evolution）")
    ap.add_argument("--claims-only", action="store_true", help="只看直接领取/参与领取类（direct_claim）")
    ap.add_argument("--sort", choices=("priority", "benefit"), default="priority",
                    help="排序方式：priority 综合分（默认）或 benefit 收益分")
    ap.add_argument("--stats-scope", choices=("modern", "all"), default="modern",
                    help="职业/属性缺口统计口径：modern 仅灵初/神运（默认）或 all 全部拥有")
    ap.add_argument("--prereq-filter", choices=PREREQ_FILTERS, default="all",
                    help="前置筛选：all 全部（默认）/ met 前置已满足 / actionable 前置可补 / blocked 前置已断 / check 前置待核对")
    ap.add_argument("--top", type=int, default=10, help="控制台显示前 N 名（默认 10）")
    ap.add_argument("--bridge-file", default=None,
                    help="aoqi-challenge-bridge.py 输出 JSON；按 stageId 合并 cultivationBridge 并细化 nextAction")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结构化结果输出（仓库外，默认 {DEFAULT_OUT}）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = assert_outside_repo(args.out)
        state = load_state_pets(args.state)
        dictionary = load_dictionary(args.dict_file)
        docs = load_docs_details(args.docs_dir)
        modeled = load_modeled_ids(args.modeled_file)
        evo_index = load_evo_config(args.evo_config_file)
        stage_targets = load_stage_targets(args.stages_dir)
        bridge_index = load_bridge_index(args.bridge_file)
        index_path = os.path.join(os.path.dirname(os.path.abspath(args.docs_dir)), "spirits-index.json")
        index_rows = load_spirits_index(index_path)
        era_arg = str(args.eras or "").strip()
        eras = None if era_arg.lower() in ("all", "*", "") else tuple(
            x.strip() for x in era_arg.split(",") if x.strip()
        )
        shortcuts = (args.challenges_only, args.evolutions_only, args.claims_only)
        if sum(1 for x in shortcuts if x) > 1:
            raise ValueError("--challenges-only / --evolutions-only / --claims-only 只能选一个")
        if any(shortcuts) and str(args.acquisition_types or "").strip():
            raise ValueError("--acquisition-types 不能与 --challenges-only / --evolutions-only / --claims-only 同时使用")
        if args.challenges_only:
            acquisition_types: tuple[str, ...] | None = CHALLENGE_TYPES
        elif args.evolutions_only:
            acquisition_types = ("evolution_challenge", "event_evolution")
        elif args.claims_only:
            acquisition_types = ("direct_claim",)
        elif str(args.acquisition_types or "").strip():
            acquisition_types = tuple(
                x.strip() for x in args.acquisition_types.split(",") if x.strip()
            )
            bad = [x for x in acquisition_types if x not in ACQUISITION_TYPES]
            if bad:
                raise ValueError(f"未知获取方式：{bad}（可选 {', '.join(ACQUISITION_TYPES)}）")
        else:
            acquisition_types = None
        candidates, summary = build_candidates(
            state, dictionary, docs, modeled, stage_targets, eras=eras,
            acquisition_types=acquisition_types, sort_by=args.sort,
            evo_index=evo_index, stats_scope=args.stats_scope, index_rows=index_rows,
            prereq_filter=args.prereq_filter, bridge_index=bridge_index,
        )
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    result = {
        "schema": "aoqi-challenge-candidates/2",
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "inputs": {
            "state": os.path.abspath(args.state),
            "dictFile": os.path.abspath(args.dict_file),
            "docsDir": os.path.abspath(args.docs_dir),
            "modeledFile": os.path.abspath(args.modeled_file),
            "evoConfigFile": os.path.abspath(args.evo_config_file),
            "bridgeFile": os.path.abspath(args.bridge_file) if args.bridge_file else None,
            "stagesDir": os.path.abspath(args.stages_dir),
            "eras": list(eras) if eras is not None else "all",
            "acquisitionTypes": list(acquisition_types) if acquisition_types is not None else list(ACQUISITION_TYPES),
            "sortBy": args.sort,
            "statsScope": args.stats_scope,
            "prereqFilter": args.prereq_filter,
            "prereqFilterLabel": PREREQ_FILTER_LABELS[args.prereq_filter],
            "indexFile": index_path if index_rows is not None else None,
        },
        **summary,
        "scoringNote": "只读收益估计，不代表官方强度结论；requiresLiveCheck=true 表示入口在线状态需另行核对。",
        "top": candidates[:1],
        "recommendation": ({
            key: candidates[0].get(key)
            for key in ("name", "acquisitionType", "acquisitionLabel", "benefitScore",
                        "readinessScore", "priorityScore", "canLocalConfirm",
                        "requiresLiveCheck", "prereqKnown", "prereqNames", "prereqRaces",
                        "prereqMet", "prereqMissing", "prereqChain", "firstMissing",
                        "chainTruncated", "cultivationBridge", "nextAction", "nextActionHint")
        } if candidates else None),
        "candidates": candidates,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    type_counts = summary.get("acquisitionSummary") or {}
    type_text = "，".join(f"{ACQUISITION_LABELS[k]} {type_counts.get(k, 0)}" for k in ACQUISITION_TYPES)
    owned_summary = summary["ownedSummary"]
    print(f"可获取候选 {len(candidates)} 只（账号拥有 {owned_summary['ownedCount']} 只，图鉴匹配 {owned_summary['matchedCount']} 只，未匹配 {owned_summary['unmatchedCount']} 条；{type_text}）；结果：{out_path}")
    print("说明：仅本地只读评估；入口是否仍开放、活动进化/直接领取的具体条件需在游戏内核对，未建模关卡不可直接挑战。")
    for i, c in enumerate(candidates[:max(0, args.top)], 1):
        stages = ",".join(c["stages"]) if c["stages"] else "无"
        print(f"{i}. {c['name']} | {c['acquisitionLabel']} | 优先级 {c['priorityScore']}"
              f"（收益 {c['benefitScore']} / 可执行 {c['readinessScore']}）"
              f" | {c['role']}/{c['attr']} 战力{c['power']} | 关卡:{stages} | 入口:{c['send']}")
    if candidates:
        top = candidates[0]
        print(f"推荐优先核对：{top['name']}（{top['acquisitionLabel']}）；canLocalConfirm={top['canLocalConfirm']}")
        print(f"下一步：{top['nextActionHint']}（nextAction={top['nextAction']}）")
    return 0
