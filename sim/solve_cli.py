# -*- coding: utf-8 -*-
"""求解器 CLI 编排（从 solve.py 拆出，保持 solve.py 命令行与导入兼容）。"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import multiprocessing
import os
import random
import sys
import time

from solve import (
    ASTROLABE_SEARCH_UNMODELED,
    ENUM_LIMIT,
    EvalGuard,
    Evaluator,
    GateEvaluator,
    PoolEvaluator,
    _guarded_final_verdict,
    _profile_meta,
    _seed_res_summary,
    _seed_sweep_init,
    _seed_sweep_worker,
    affix_info,
    astrolabe_for_plan,
    build_astrolabe_space,
    build_stargod_space,
    collect_assumption_risks,
    concurrent,
    crossover_states,
    enemy_build_config,
    enforce_for_simulation,
    ensure_summon_pair_pool,
    find_owned_file,
    fmt,
    hill_climb,
    lineup_astrolabe_config,
    lineup_stargod_config,
    lineup_yuanhun_config,
    load_json,
    load_own_file,
    load_owned_contracts,
    load_rules,
    load_stage,
    make_configs,
    normalize_affix_id,
    optimize_astrolabe_plan,
    optimize_joint_loadout,
    optimize_stargod_plan,
    parse_attack_mults,
    parse_enemy,
    parse_own,
    parse_summon_pair,
    perturb_state,
    pick_best_affix,
    pool_neighbours,
    random_feasible_state,
    random_state,
    render_grid,
    robust_search_key,
    search_key,
    stage_contract_pairs,
    stargod_for_plan,
    start_states_from_default,
    summarize_astrolabe_space,
    summarize_seed_sweep,
    summarize_stargod_space,
    trim_pool,
    unmodeled_rule_verdict,
    validate_pool,
    validate_pool_contracts,
    with_pair_lock,
)
from solve_verdict import solution_verdict

_SYNC_NAMES = ['ASTROLABE_SEARCH_UNMODELED', 'ENUM_LIMIT', 'EvalGuard', 'Evaluator', 'GateEvaluator', 'PoolEvaluator', '_guarded_final_verdict', '_profile_meta', '_seed_res_summary', '_seed_sweep_init', '_seed_sweep_worker', 'affix_info', 'astrolabe_for_plan', 'build_astrolabe_space', 'build_stargod_space', 'collect_assumption_risks', 'concurrent', 'crossover_states', 'enemy_build_config', 'enforce_for_simulation', 'ensure_summon_pair_pool', 'find_owned_file', 'fmt', 'hill_climb', 'lineup_astrolabe_config', 'lineup_stargod_config', 'lineup_yuanhun_config', 'load_json', 'load_own_file', 'load_owned_contracts', 'load_rules', 'load_stage', 'make_configs', 'normalize_affix_id', 'optimize_astrolabe_plan', 'optimize_joint_loadout', 'optimize_stargod_plan', 'parse_attack_mults', 'parse_enemy', 'parse_own', 'parse_summon_pair', 'perturb_state', 'pick_best_affix', 'pool_neighbours', 'random_feasible_state', 'random_state', 'render_grid', 'robust_search_key', 'search_key', 'stage_contract_pairs', 'stargod_for_plan', 'start_states_from_default', 'summarize_astrolabe_space', 'summarize_seed_sweep', 'summarize_stargod_space', 'trim_pool', 'unmodeled_rule_verdict', 'validate_pool', 'validate_pool_contracts', 'with_pair_lock']


def _sync_solve_bindings():
    import solve as _solve
    for _name in _SYNC_NAMES:
        globals()[_name] = getattr(_solve, _name)


def _build_solve_parser():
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
                         "要求召唤师与契约兽同时在阵、站位自由，候选池缺契约兽时自动补入")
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
    return ap


def _run_multi_seed_sweep(args, results, *, rules, stage, enemy, battle_seeds,
                          stargod_space, astrolabe_space, guard) -> None:
    """对候选前 K 名执行多 seed 复评并写回 seed_sweep。"""
    sweep_top = max(0, min(int(args.seed_top_k), len(results)))
    candidates = [
        {k: results[idx].get(k) for k in
         ("state", "stargod_plan", "astrolabe_plan", "attr_override", "affix")}
        for idx in range(sweep_top)
    ]
    seed_tasks: list[dict] = []
    seed_meta: list[tuple[int, int]] = []
    skipped_meta: list[tuple[int, int, str]] = []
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


def main(argv=None):
    _sync_solve_bindings()
    args = _build_solve_parser().parse_args(argv)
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
    enforce_for_simulation(owned_path)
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
                # random_state 已包含配对双方；这里再防御性校验，避免后续调参误放缺员状态。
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
        _run_multi_seed_sweep(
            args, results, rules=rules, stage=stage, enemy=enemy,
            battle_seeds=battle_seeds, stargod_space=stargod_space,
            astrolabe_space=astrolabe_space, guard=_EVAL_GUARD)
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
        verdict = _guarded_final_verdict(unmodeled_rule_verdict(stage) or solution_verdict(results, threshold=survive_threshold))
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
        verdict = _guarded_final_verdict(unmodeled_rule_verdict(stage) or solution_verdict(results, threshold=survive_threshold))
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
                 "placement": "free"}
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

