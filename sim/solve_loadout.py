# -*- coding: utf-8 -*-
"""星神/星轨/联合装备方案的局部搜索（从 solve.py 拆出）。"""
from __future__ import annotations

from loadout import (
    apply_astrolabe_plan_to_effects,
    astrolabe_for_plan,
    astrolabe_plan_audit,
    astrolabe_plan_for_lineup,
    astrolabe_plan_neighbors,
    astrolabe_plan_signature,
    build_astrolabe_space,
)
from solve_guard import _EVAL_GUARD, _guarded_battle_eval
from solve_summary import _cap_eval_budget, search_key
from stargod import (
    build_stargod_space,
    stargod_for_plan,
    stargod_plan_audit,
    stargod_plan_for_lineup,
    stargod_plan_neighbors,
    stargod_plan_signature,
)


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
