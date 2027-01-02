"""全民挑战·温（lingchuwen）状态解析、规划、准备求解与校准辅助核心。

从 `scripts/aoqi-lingchuwen.py` 迁入的实现；脚本保留原始模块说明、
`load_api_module`/`load_fallback_module` 可注入入口、校准与 `main` CLI 调度，
并通过静态导入兼容导出全部核心接口。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS

from .lingchuwen_prepare import (  # noqa: F401
    _STREAM_STDERR_LOCK,
    ACTIVITY_ID,
    ACTIVITY_POLICY,
    CMD_FIGHT,
    CMD_INFO,
    CMD_RESTART,
    COMMANDS,
    DAILY_WINS,
    DATA_DIR,
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUT,
    DEFAULT_OWN_FILE,
    DEFAULT_OWNED_FILE,
    DEFAULT_PANEL_FILE,
    HERE,
    NORMAL_RULE_SIDS,
    NORMAL_RULES,
    NORMAL_STAGE_TEAMS,
    NORMAL_TOTAL,
    PANEL_KEYS,
    PET_NAME,
    PET_RACE_ID,
    REPO,
    RESET_GOLD,
    _active_own_contracts_from_br,
    _kill_process_group,
    _model_playable,
    _read_command_payload,
    _read_json_strict,
    _run_json_command,
    _run_json_command_streaming,
    _sha256_file,
    _sim_profile_flags_cli,
    _sim_solver_digest,
    _stage_contract_pairs,
    build_confirm_command,
    build_prepare_confirm_summary,
    build_prepare_guard,
    build_solve_command,
    choose_best_solve_candidate,
    classify_prepare_failure,
    enemy_slots_from_team_config,
    grid_to_ps_index,
    lineup_to_ps,
    load_owned_contracts_module,
    load_pool_sids,
    load_prepare_state,
    missing_panel_sids,
    panel_refresh_command,
    parse_prepare_battle_seeds,
    prepare_solve_cache_key,
    prepare_solve_tasks,
    resolve_sim_profile,
    solve_command_timeout,
    solve_payload_cacheable,
    solve_rank_key,
    valid_summon_pairs,
)
from .lingchuwen_protocol import (  # noqa: E402,F401
    affix_info,
    build_action_js,
    build_plan,
    build_state_js,
    describe_plan,
    evaluate_outcome,
    normalize_stage,
    parse_info_response,
)


def run_prepare(args, result: dict[str, Any], timings: dict[str, float]) -> None:
    """本地只读预检：普通阵 vs 契约配对求解比较 → confirm → 写阵 ps 预览与下一步命令。"""
    t0 = time.time()
    stage = normalize_stage(args.stage)
    if stage is None:
        raise RuntimeError("--op prepare 需要 --stage 1..15")
    result["stage"] = stage
    result["teamId"] = NORMAL_STAGE_TEAMS[stage - 1]
    stage_name = f"wen{stage}"
    stage_file = args.stage_file or os.path.join(REPO, "sim", "stages", f"{stage_name}.json")
    if not os.path.isfile(stage_file):
        raise RuntimeError(f"找不到关卡文件：{stage_file}")
    stage_obj = _read_json_strict(stage_file, "关卡文件")
    if not isinstance(stage_obj, dict):
        raise RuntimeError(f"关卡文件必须是 JSON 对象：{stage_file}")
    stage_id = str(stage_obj.get("id") or stage_name)
    stage_slots = int((stage_obj.get("constraints") or {}).get("own_slots", 7))
    for label, path in (("候选池", args.own_file), ("面板", args.panel_file), ("拥有清单", args.owned_file)):
        if not os.path.isfile(path):
            raise RuntimeError(f"找不到{label}：{path}")

    state = load_prepare_state(args.state_file) if args.state_file else None
    guard = build_prepare_guard(stage, state)
    policy = dict(ACTIVITY_POLICY, remainingWins=(guard.get("remainingWins") if guard.get("stateChecked") else None))

    if not guard["allowed"]:
        result["ok"] = True
        result["blocked"] = True
        result["prepare"] = {
            "guard": guard,
            "attemptPolicy": policy,
            "stage": stage,
            "stageId": stage_id,
        }
        result["summary"] = {"blockedReasons": guard["blockedReasons"]}
        timings["prepareSec"] = round(time.time() - t0, 2)
        return

    oc = load_owned_contracts_module()
    owned_info = oc.load_owned_contracts(args.owned_file)
    if not owned_info.get("available"):
        raise RuntimeError(f"无法读取账号拥有清单：{args.owned_file}")
    pool = load_pool_sids(args.own_file)
    profile = resolve_sim_profile(args)
    profile_flags: list[str] = []
    for key, flag in (("stargods", "--stargod-file"), ("astrolabe", "--astrolabe-file"),
                      ("yuanhun", "--yuanhun-file"), ("effects", "--effects-file")):
        if profile["present"].get(key):
            profile_flags += [flag, profile["files"][key]]
    models_dir = os.path.join(REPO, "sim", "models")
    cache_dir = os.path.abspath(args.cache_dir or os.path.join(
        os.path.dirname(os.path.abspath(args.panel_file)), "aoqi-lingchuwen-solve-cache"))
    try:
        WRITE_UTILS.assert_outside_repo(cache_dir, label="求解缓存目录", repo_root=REPO)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    panel_missing = missing_panel_sids(pool, args.panel_file)
    panel_gate: dict[str, Any] = {
        "poolCount": len(pool),
        "missingCount": len(panel_missing),
        "missing": panel_missing[:30],
        "refreshCommand": panel_refresh_command(panel_missing, args) if panel_missing else None,
        "refreshAttempt": None,
        "fallbackAllowed": bool(getattr(args, "allow_panel_fallback", False)),
    }
    if panel_missing and getattr(args, "refresh_missing_panels", False) and not args.offline:
        cmd = [sys.executable, os.path.join(HERE, "aoqi-refresh.py"), "--need", "panels",
               "--panel-sids", ",".join(panel_missing),
               "--cache-dir", os.path.dirname(os.path.abspath(args.panel_file))]
        if getattr(args, "cdp", ""):
            cmd += ["--cdp", args.cdp]
        elif getattr(args, "headless", False):
            cmd += ["--headless"]
            if getattr(args, "chromium", ""):
                cmd += ["--chromium", args.chromium]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=max(30, int(args.solve_timeout)))
        panel_missing = missing_panel_sids(pool, args.panel_file)
        panel_gate["refreshAttempt"] = {"command": " ".join(shlex.quote(str(x)) for x in cmd),
                                        "returncode": r.returncode,
                                        "ok": r.returncode == 0 and not panel_missing,
                                        "missingAfter": panel_missing[:30]}
        panel_gate["missingCount"] = len(panel_missing)
        panel_gate["missing"] = panel_missing[:30]
        panel_gate["refreshCommand"] = panel_refresh_command(panel_missing, args) if panel_missing else None
    if panel_missing and not panel_gate["fallbackAllowed"]:
        reasons = [f"候选池缺少实际六维面板：{', '.join(panel_missing[:10])}"
                   + (f" 等 {len(panel_missing)} 只" if len(panel_missing) > 10 else "")]
        block_reasons = [{
            "code": "panel_gaps",
            "message": "候选池缺少实际六维面板，需刷新面板后重试",
            "missing": panel_missing[:30],
            "missingCount": len(panel_missing),
        }]
        result["ok"] = True
        result["blocked"] = True
        result["blockReasons"] = block_reasons
        result["prepare"] = {
            "stage": stage,
            "stageId": stage_id,
            "guard": guard,
            "attemptPolicy": policy,
            "panelGaps": panel_gate,
            "blockReasons": block_reasons,
        }
        result["summary"] = {"blockedReasons": reasons, "panelGaps": panel_gate}
        timings["prepareSec"] = round(time.time() - t0, 2)
        return
    if panel_missing:
        profile.setdefault("warnings", []).append(
            f"已按 --allow-panel-fallback 允许 {len(panel_missing)} 只缺面板候选回退图鉴基础值")
    pairs = valid_summon_pairs(owned_info, pool, models_dir)
    stage_pairs, stage_task_pairs, solve_tasks = prepare_solve_tasks(stage_obj, pairs)
    battle_seeds = parse_prepare_battle_seeds(args)
    seed_top_k = max(1, int(getattr(args, "seed_top_k", 1) or 1))
    work_dir = tempfile.mkdtemp(prefix="aoqi-lingchuwen-prepare-")
    solve_max_evals = int(getattr(args, "solve_max_evals", 0) or 0)
    solve_time_limit = int(getattr(args, "solve_time_limit", 0) or 0)
    solve_progress_every = int(getattr(args, "solve_progress_every", 0) or 0)
    solve_max_rounds = int(getattr(args, "solve_max_rounds", 0) or 0)

    use_cache = not bool(getattr(args, "no_solve_cache", False))
    cache_stats = {"enabled": use_cache, "dir": cache_dir, "hits": 0, "misses": 0}

    def solve_one(tag: str, pair: dict[str, Any] | None) -> dict[str, Any]:
        out_path = os.path.join(work_dir, f"solve-{tag}.json")
        cache_key = prepare_solve_cache_key(args, stage_obj, profile, pair)
        cache_file = os.path.join(cache_dir, f"{cache_key}.json")
        payload = None
        cache_hit = False
        if use_cache and os.path.isfile(cache_file):
            try:
                cached = json.load(open(cache_file, encoding="utf-8"))
                if (isinstance(cached, dict) and cached.get("key") == cache_key
                        and isinstance(cached.get("payload"), dict)
                        and solve_payload_cacheable(cached["payload"])):
                    payload = cached["payload"]
                    cache_hit = True
                    WRITE_UTILS.atomic_write_json(out_path, payload, indent=1)
            except Exception:
                payload = None
        if payload is None:
            cmd, stream_prefix = build_solve_command(
                args, stage_file=stage_file if args.stage_file else None,
                stage_name=stage_name, profile_flags=profile_flags,
                battle_seeds=battle_seeds, seed_top_k=seed_top_k,
                stage_slots=stage_slots, out_path=out_path, tag=tag, pair=pair)
            payload = _run_json_command(cmd, out_path, solve_command_timeout(args),
                                        stream_prefix=stream_prefix)
            if use_cache and solve_payload_cacheable(payload):
                try:
                    os.makedirs(cache_dir, exist_ok=True)
                    WRITE_UTILS.atomic_write_json(cache_file, {
                        "schema": "aoqi-lingchuwen-solve-cache/2",
                        "key": cache_key,
                        "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "payload": payload,
                    }, indent=1)
                except Exception:
                    pass
        entry: dict[str, Any] = {
            "mode": "summon_pair" if pair else "baseline",
            "summonPair": ({"owner": pair["owner"], "contract": pair["contract"]}
                           if pair else None),
            "solveFile": out_path,
            "cacheHit": cache_hit,
            "cacheKey": cache_key,
        }
        if payload.get("__error"):
            entry["error"] = payload["__error"]
            err_text = str(payload["__error"])
            code = "model_assumption_exercised" if "占位假设" in err_text or "预剔除" in err_text else "solve_error"
            entry["blockReasons"] = [{"code": code, "message": err_text}]
            return entry
        results = payload.get("results") or []
        first = results[0] if results else {}
        seed_sweep = first.get("seed_sweep") if isinstance(first.get("seed_sweep"), dict) else {}
        aggregate = seed_sweep.get("aggregate") if isinstance(seed_sweep.get("aggregate"), dict) else {}
        affix_obj = first.get("ownAffix") if isinstance(first.get("ownAffix"), dict) else None
        affix_id = first.get("affix") if first.get("affix") is not None else getattr(args, "affix", None)
        if affix_obj is None and affix_id is not None:
            affix_obj = affix_info(affix_id)
        entry.update({
            "solutionFound": bool(payload.get("solution_found")),
            "verdict": payload.get("verdict"),
            "verdictNote": payload.get("verdict_note"),
            "lineup": first.get("state") or [],
            "res": first.get("res"),
            "affix": (int(affix_id) if affix_id is not None else 0),
            "ownAffix": affix_obj,
            "affixSearch": payload.get("affixSearch") or first.get("affix_search"),
            "poolSize": len(payload.get("pool") or []),
            "slots": payload.get("slots"),
            "summonPair": payload.get("summon_pair"),
            "poolTop": payload.get("pool_top"),
            "poolBeforeTop": payload.get("pool_before_top"),
            "blockReasons": payload.get("blockReasons") or [],
            "candidateStats": payload.get("candidateStats"),
            "assumptionExcluded": payload.get("assumptionExcluded") or [],
            "assumptionRetained": payload.get("assumptionRetained") or [],
            "stageAssumptionRisks": payload.get("stageAssumptionRisks") or [],
            "seedSweep": aggregate,
            "seedCount": int(aggregate.get("count") or len(seed_sweep.get("seeds") or []) or 0),
            "cleanCount": int(aggregate.get("cleanCount") or 0),
            "assumptionCount": int(aggregate.get("assumptionCount") or 0),
            "modelAssumptionUses": [
                {"seed": p.get("seed"), **(u or {})}
                for p in (seed_sweep.get("perSeed") or [])
                for u in (p.get("model_assumption_uses") or [])
            ],
        })
        return entry

    tasks = solve_tasks
    jobs = max(1, min(int(getattr(args, "solve_jobs", 4) or 4), len(tasks)))
    if jobs == 1:
        candidates = [solve_one(tag, pair) for tag, pair in tasks]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool_exec:
            candidates = list(pool_exec.map(lambda item: solve_one(*item), tasks))
    cache_stats["hits"] = sum(1 for c in candidates if c.get("cacheHit"))
    cache_stats["misses"] = sum(1 for c in candidates if not c.get("cacheHit"))
    chosen = choose_best_solve_candidate(candidates)
    comparison = [{
        "mode": c.get("mode"),
        "summonPair": c.get("summonPair"),
        "affix": c.get("affix"),
        "ownAffix": c.get("ownAffix"),
        "affixSearch": c.get("affixSearch"),
        "solutionFound": c.get("solutionFound"),
        "verdict": c.get("verdict"),
        "lineup": c.get("lineup"),
        "res": ({k: (c.get("res") or {}).get(k) for k in
                 ("winner", "alive_a", "alive_b", "rounds", "a_hp_frac", "damage_dealt_a", "score")}
                if c.get("res") else None),
        "seedSweep": c.get("seedSweep"),
        "cleanCount": c.get("cleanCount"),
        "assumptionCount": c.get("assumptionCount"),
        "verdictNote": c.get("verdictNote"),
        "blockReasons": c.get("blockReasons") or [],
        "candidateStats": c.get("candidateStats"),
        "error": c.get("error"),
        "solveFile": c.get("solveFile"),
        "cacheHit": c.get("cacheHit"),
    } for c in candidates]
    prepare = {
        "stage": stage,
        "stageId": stage_id,
        "teamId": NORMAL_STAGE_TEAMS[stage - 1],
        "guard": guard,
        "attemptPolicy": policy,
        "policy": str(getattr(args, "policy", "") or ""),
        "ownAffix": None,
        "validSummonPairs": [{"owner": p["owner"], "contract": p["contract"],
                              "ownerName": p.get("ownerName"), "contractName": p.get("contractName"),
                              "ownerPower": p.get("ownerPower"), "contractPower": p.get("contractPower")}
                             for p in pairs],
        "stageContracts": [{"owner": o, "contract": c} for o, c in stage_pairs],
        "solveLimits": {
            "maxEvals": solve_max_evals or None,
            "timeLimit": solve_time_limit or None,
            "progressEvery": solve_progress_every or None,
            "pruneAssumptionUses": bool(getattr(args, "solve_prune_assumption_uses", False)),
            "maxRounds": solve_max_rounds or None,
            "policy": str(getattr(args, "policy", "") or ""),
            "subprocessTimeout": solve_command_timeout(args),
        },
        "comparison": comparison,
        "simProfile": {
            "dir": profile["dir"],
            "present": profile["present"],
            "stale": profile["stale"],
            "warnings": profile["warnings"],
            "missingInPanels": profile["missingInPanels"][:20],
            "mismatchedPanels": (profile.get("mismatchedPanels") or [])[:20],
            "passedArgs": profile_flags,
        },
        "workDir": work_dir,
        "panelGaps": panel_gate,
        "solveCache": cache_stats,
    }
    result["prepare"] = prepare
    if chosen is None or not chosen.get("solutionFound"):
        assumption_bound = [c for c in candidates if c.get("verdict") == "incomplete_model"]
        failed_reasons = []
        for c in candidates:
            for br in c.get("blockReasons") or []:
                item = dict(br) if isinstance(br, dict) else {"code": "unknown", "message": str(br)}
                item["mode"] = c.get("mode")
                if item not in failed_reasons:
                    failed_reasons.append(item)
        if not failed_reasons:
            failed_reasons.append({
                "code": "no_qualifying_lineup",
                "message": "所有候选（普通阵与契约配对）均未找到可行解",
            })
        prepare["blockReasons"] = failed_reasons
        result["blockReasons"] = failed_reasons
        if assumption_bound:
            names = ", ".join(c.get("mode") or "?" for c in assumption_bound)
            prepare["failureCode"] = "incomplete_model"
            raise RuntimeError(f"候选在多种子复评中触发占位模型（incomplete_model）：{names}")
        failure_code, failure_message = classify_prepare_failure(candidates, failed_reasons)
        prepare["failureCode"] = failure_code
        prepare["retryable"] = failure_code == "incomplete_seed_sweep"
        raise RuntimeError(failure_message)
    chosen_affix = chosen.get("affix")
    if chosen_affix is None:
        chosen_affix = int(args.affix) if getattr(args, "affix", None) is not None else 0
    chosen_affix = int(chosen_affix)
    chosen_own_affix = chosen.get("ownAffix") if isinstance(chosen.get("ownAffix"), dict) else affix_info(chosen_affix)
    prepare["affix"] = chosen_affix
    prepare["ownAffix"] = chosen_own_affix
    prepare["affixSearch"] = chosen.get("affixSearch")
    prepare["chosen"] = {
        "mode": chosen.get("mode"),
        "summonPair": chosen.get("summonPair"),
        "lineup": chosen.get("lineup"),
        "affix": chosen_affix,
        "ownAffix": chosen_own_affix,
        "res": comparison[candidates.index(chosen)]["res"] if chosen in candidates else None,
    }
    if stage_task_pairs:
        baseline_found = False
        pair_found = sum(1 for c in candidates if c.get("solutionFound"))
        pair_candidate_count = len(stage_task_pairs)
    else:
        baseline_found = bool(candidates[0].get("solutionFound"))
        pair_found = sum(1 for c in candidates[1:] if c.get("solutionFound"))
        pair_candidate_count = len(pairs)
    prepare["comparisonSummary"] = {
        "baselineFound": baseline_found,
        "pairCandidates": pair_candidate_count,
        "pairFound": pair_found,
        "chosenMode": chosen.get("mode"),
        "battleSeeds": battle_seeds,
        "selectionOrder": "solutionFound > cleanAllSeeds > winner==A > alive_a > a_hp_frac > -rounds > damage_dealt_a > score",
    }

    lineup_obj = {stage_id: [[int(c), str(s)] for c, s in chosen["lineup"]]}
    lineup_path = os.path.join(work_dir, "lineup.json")
    WRITE_UTILS.atomic_write_json(lineup_path, lineup_obj, indent=2)
    confirm_out = os.path.join(work_dir, "confirm.json")
    confirm_cmd, confirm_prefix = build_confirm_command(
        args, stage_file=stage_file if args.stage_file else None,
        stage_name=stage_name, profile_flags=profile_flags,
        battle_seeds=battle_seeds, stage_slots=stage_slots,
        out_path=confirm_out, chosen_pair=chosen.get("summonPair"),
        affix=chosen_affix)
    confirm_timeout = max(int(args.solve_timeout),
                          int(getattr(args, "confirm_time_limit", 0) or 0) + 30)
    payload = _run_json_command(confirm_cmd, confirm_out, confirm_timeout,
                                stream_prefix=confirm_prefix)
    if payload.get("__error"):
        raise RuntimeError(f"本地确认失败：{payload['__error']}")
    confirmed = bool(payload.get("confirmed"))
    prepare["confirm"] = build_prepare_confirm_summary(payload, confirm_out)
    if not confirmed:
        confirm_reasons = []
        if payload.get("verdict"):
            confirm_reasons.append({
                "code": str(payload.get("verdict")),
                "message": f"本地确认未通过：{payload.get('verdict')}",
                "verdict": payload.get("verdict"),
            })
        if payload.get("replay_issues"):
            confirm_reasons.append({
                "code": "replay_gate_failed",
                "message": "回放门禁结果强校验未通过",
                "issues": payload.get("replay_issues"),
            })
        if payload.get("model_gaps"):
            confirm_reasons.append({
                "code": "model_gaps",
                "message": "模型缺口阻断确认",
                "modelGaps": payload.get("model_gaps"),
            })
        if payload.get("rule_gaps"):
            confirm_reasons.append({
                "code": "rule_gaps",
                "message": "关卡规则缺口阻断确认",
                "ruleGaps": payload.get("rule_gaps"),
            })
        if payload.get("panel_gaps"):
            confirm_reasons.append({
                "code": "panel_gaps",
                "message": "面板缺口阻断确认",
                "panelGaps": payload.get("panel_gaps"),
            })
        if payload.get("sensitivity_safe") is False:
            if payload.get("sensitivity_incomplete"):
                confirm_reasons.append({
                    "code": "sensitivity_incomplete",
                    "message": "敌方攻击敏感性复测未在预算/时限内完成",
                    "skipped": payload.get("skipped_sensitivity"),
                })
            elif not payload.get("sensitivity_skipped_reason"):
                confirm_reasons.append({
                    "code": "sensitivity_failed",
                    "message": "敌方攻击敏感性检查未通过",
                    "sensitivity": payload.get("enemy_attack_sensitivity"),
                })
        if not confirm_reasons:
            confirm_reasons.append({
                "code": "confirm_failed",
                "message": f"本地确认未通过：{payload.get('verdict')}",
                "verdict": payload.get("verdict"),
            })
        prepare["blockReasons"] = confirm_reasons
        result["blockReasons"] = confirm_reasons
        raise RuntimeError(f"本地确认未通过：{payload.get('verdict')}")

    formation = lineup_to_ps(chosen["lineup"], owned_info.get("pet_by_sid") or {})
    prepare["formationPreview"] = formation
    if formation.get("missingPetIds"):
        raise RuntimeError("缺少上阵精灵实例 id，无法生成阵型串：" + ", ".join(formation["missingPetIds"]))
    ps_q = shlex.quote(formation["ps"])
    set_formation_out = os.path.join(DEFAULT_ARTIFACT_DIR, "aoqi-set-formation.json")
    fight_out = os.path.join(DEFAULT_ARTIFACT_DIR, "aoqi-lingchuwen-fight.json")
    affix_q = str(chosen_affix)
    prepare["nextSteps"] = {
        "setFormationPreview": f"python3 scripts/aoqi-newbietraining.py --op set-formation --ps {ps_q} --affix {affix_q} --out {shlex.quote(set_formation_out)}",
        "setFormationApply": f"python3 scripts/aoqi-newbietraining.py --op set-formation --ps {ps_q} --affix {affix_q} --apply --user-said '<用户原话>' --out {shlex.quote(set_formation_out)}",
        "fightPreview": f"python3 scripts/aoqi-lingchuwen.py --op fight --stage {stage} --out {shlex.quote(fight_out)}",
        "fightApply": f"python3 scripts/aoqi-lingchuwen.py --op fight --stage {stage} --apply --user-said '<用户原话>' --out {shlex.quote(fight_out)}",
    }
    result["ok"] = True
    result["summary"] = {
        "stage": stage,
        "mode": chosen.get("mode"),
        "confirmed": True,
        "ps": formation["ps"],
        "affix": chosen_affix,
        "ownAffix": chosen_own_affix,
        "comparisonSummary": prepare["comparisonSummary"],
        "simProfileStale": profile["stale"],
        "simProfileWarnings": profile["warnings"],
        "solveCache": cache_stats,
        "modelAssumptions": payload.get("model_assumptions"),
        "confirmSeedSweep": payload.get("seed_sweep"),
        "confirmEvalGuard": payload.get("evalGuard"),
        "confirmSensitivity": {
            "safe": payload.get("sensitivity_safe"),
            "incomplete": payload.get("sensitivity_incomplete"),
            "skippedReason": payload.get("sensitivity_skipped_reason"),
        },
    }
    timings["prepareSec"] = round(time.time() - t0, 2)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="全民挑战·温（lingchuwen，5955）标准接口包装")
    ap.add_argument("--op", choices=["info", "fight", "restart", "prepare", "calibrate"], default="info",
                    help="操作：info 只读状态（默认）/ fight 挑战普通阵 / restart 重置最近通关普通阵 / prepare 本地求解确认与阵型预览 / calibrate 用战报校准本地关卡")
    ap.add_argument("--fight-file", default="", help="calibrate 必填：--op fight 的输出 JSON（含 writeResponse.br）")
    ap.add_argument("--calibrated-out", default="", help="calibrate 输出校准关卡路径（默认 ../aoqi-lingchuwen-artifacts/aoqi-lingchuwen-stageN-calibrated.json，必须放仓库外）")
    ap.add_argument("--stage", type=int, default=None, help="普通挑战第 1..15 阵（fight/restart/prepare 必填）")
    ap.add_argument("--stage-file", default="", help="prepare 可选：仓库外关卡 JSON 覆盖 sim/stages/wenN.json")
    ap.add_argument("--replay-file", default="", help="prepare 可选：sim/replay_gate.py 输出 JSON（校准关卡必填且需 ok=true）")
    ap.add_argument("--own-file", default=DEFAULT_OWN_FILE, help="prepare 候选池 JSON（默认 ../aoqi-own-pool.json）")
    ap.add_argument("--panel-file", default=DEFAULT_PANEL_FILE, help="prepare 实际面板 JSON（默认 ../aoqi-own-panels.json）")
    ap.add_argument("--owned-file", default=DEFAULT_OWNED_FILE, help="prepare 拥有清单 aoqi-owned.json")
    ap.add_argument("--sim-profile-dir", default="", help="账号养成档案目录（默认取 panel-file 同目录下的 aoqi-sim-profile）")
    ap.add_argument("--pool-top", type=int, default=20, help="prepare 求解候选池按战力预筛前 N 只（默认 20）")
    ap.add_argument("--restarts", type=int, default=8, help="prepare 传给 solve.py 的重启次数（默认 8）")
    ap.add_argument("--battle-seeds", default="1,2,3",
                    help="prepare 多种子复评种子（逗号分隔，默认 1,2,3；求解与确认共用）")
    ap.add_argument("--seed-top-k", type=int, default=1,
                    help="prepare 传给 solve.py 的 --seed-top-k（默认 1）")
    ap.add_argument("--solve-timeout", type=int, default=180, help="prepare 单次求解/确认子进程超时秒数（默认 180）")
    ap.add_argument("--solve-jobs", type=int, default=4, help="prepare 并行求解普通阵/各契约配对的进程数（默认 4）")
    ap.add_argument("--solve-max-evals", type=int, default=0,
                    help="透传 solve.py --max-evals，整轮求解最多模拟场次（0 不限）")
    ap.add_argument("--solve-time-limit", type=int, default=0,
                    help="透传 solve.py --time-limit，整轮墙钟时限秒（0 不限，含多 seed 复评）")
    ap.add_argument("--solve-progress-every", type=int, default=0,
                    help="透传 solve.py --progress-every，并实时转发求解进度到 stderr（0 关闭）")
    ap.add_argument("--solve-prune-assumption-uses", action="store_true",
                    help="透传 solve.py --prune-assumption-uses，首次触发占位假设即剪枝该场")
    ap.add_argument("--solve-max-rounds", type=int, default=0,
                    help="透传 solve.py --max-rounds，清场回合上限（0 用 solve 默认 30）")
    ap.add_argument("--confirm-max-evals", type=int, default=0,
                    help="透传 confirm.py --max-evals，多 stage/seed 确认任务上限（0 不限）")
    ap.add_argument("--confirm-time-limit", type=int, default=0,
                    help="透传 confirm.py --time-limit，多 seed 确认墙钟时限秒（0 不限）")
    ap.add_argument("--confirm-progress-every", type=int, default=0,
                    help="透传 confirm.py --progress-every，并实时转发确认进度到 stderr（0 关闭）")
    ap.add_argument("--policy", default="column", choices=["kill", "threat", "soul", "random", "column"],
                    help="求解与确认共用的目标选择策略（默认 column，与确认服务端日志口径一致）")
    ap.add_argument("--affix", type=int, default=None, choices=list(range(10)),
                    help="百变阵加成 id：0=无，1..9 固定；省略时求解比较 1..9 自动选择并传给确认")
    ap.add_argument("--cache-dir", default="", help="prepare 求解缓存目录（默认 panel-file 同目录 aoqi-lingchuwen-solve-cache，必须仓库外）")
    ap.add_argument("--no-solve-cache", action="store_true", help="prepare 不使用求解缓存（强制重算）")
    ap.add_argument("--refresh-missing-panels", action="store_true", help="prepare 在求解前按缺失候选池 sid 定点刷新实际面板（需已登录浏览器）")
    ap.add_argument("--allow-panel-fallback", action="store_true", help="prepare 允许缺实际面板的候选回退图鉴基础值（默认明确阻断）")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--confirm-file", default="", help="fight --apply 必填：sim/confirm.py 输出 JSON（verdict=confirmed 且含 wen<阵位>）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--offline", action="store_true", help="离线模式：仅加载模拟状态/文件，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（含 p2/ft/po/pg/b0...，可含 gold）")
    ap.add_argument("--owned", default="", help="未使用，保留与其它账号脚本一致的参数位")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 的默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="写回包/状态等待毫秒数")
    return ap
