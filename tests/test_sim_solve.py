#!/usr/bin/env python3
"""sim 求解器自测：`python3 tests/test_sim_solve.py`。

覆盖候选池配置、外部输入、结论判定、爬山/扰动/交叉、增量缓存与多 seed 复评相关核心；
核心规则、关卡规则与基础引擎测试保留在 `test_sim.py`。
"""
from __future__ import annotations

import random
import sys

from sim_test_common import SIM_DIR, check, finish

sys.path.insert(0, SIM_DIR)
import solve as solve_mod  # noqa: E402
from engine import Battle, load_rules, load_stage  # noqa: E402


def main() -> int:
    rules = load_rules("wen1")
    stage = load_stage("wen1")
    enemy = [(e["cell"], e["sid"]) for e in stage["enemy"]]

    # --- 9. 求解器：我方候选池来自外部输入（不再写死 8 只）---
    cfg = solve_mod.make_configs(rules, stage)
    check("solve: 默认 8 选 7 → 3 个候选配置", len(cfg) == 3, str(len(cfg)))
    pool7 = [x for x in stage["own_pool"] if x != "321610"]
    cfg7 = solve_mod.make_configs(rules, stage, pool=pool7, slots=7)
    check("solve: 传入 7 只候选池 → 1 个配置", len(cfg7) == 1 and cfg7[0]["sids"] == tuple(pool7), str(len(cfg7)))
    check("solve: parse_enemy", solve_mod.parse_enemy("0:319150, 1:319059") == [(0, "319150"), (1, "319059")])
    try:
        solve_mod.validate_pool(rules, ["999999"], 1)
        unknown_blocked = False
    except SystemExit:
        unknown_blocked = True
    check("solve: 没有模型的精灵被拦截", unknown_blocked)
    v_none = solve_mod.solution_verdict([{"res": {"winner": "B"}}, {"res": {"winner": "draw"}}])
    v_yes = solve_mod.solution_verdict([{"res": {"winner": "B"}}, {"res": {"winner": "A"}}])
    v_incomplete = solve_mod.unmodeled_rule_verdict(
        {"rule": {"unmodeled_effects": [{"kind": "role_stat_buff", "text": "神平衡职业双攻和双防大幅提升"}]}})
    check("solve: 未建模规则返回 incomplete_rule_model 而不是 no_solution_found",
          v_incomplete is not None and v_incomplete["solution_found"] is False
          and v_incomplete["verdict"] == "incomplete_rule_model"
          and solve_mod.unmodeled_rule_verdict({"rule": {"unmodeled_effects": []}}) is None,
          str(v_incomplete))
    check("solve: 无解/未找到解显式标记，且不冒充已证明无解",
          v_none["solution_found"] is False and v_none["verdict"] == "no_solution_found"
          and "不能直接当作已证明无解" in v_none["note"]
          and v_yes["solution_found"] is True and v_yes["verdict"] == "solved",
          f"{v_none} {v_yes}")
    old_limit = solve_mod.ENUM_LIMIT
    solve_mod.ENUM_LIMIT = 0
    try:
        rc = solve_mod.main(["--restarts", "1", "--max-rounds", "8", "--quiet"])
    finally:
        solve_mod.ENUM_LIMIT = old_limit
    check("solve: 池上爬山路径跑通（ENUM_LIMIT=0 强制）", rc == 0)

    # --- 9b. 求解算法改进：伤害平滑信号 / 平台爬山 / 缓存 / 扰动交叉 ---
    rb = Battle(rules, {}, [(0, "319150")], [(4, "319666")], max_rounds=1).score()
    check("engine: 灵盾吸收的伤害也计入 damage_dealt_a",
          rb["b_hp_frac"] == 1.0 and rb["damage_dealt_a"] > 0, str(rb.get("damage_dealt_a")))
    k0 = solve_mod.search_key({"score": -100.0, "damage_dealt_a": 0.0, "heart": 1})
    k1 = solve_mod.search_key({"score": -100.0, "damage_dealt_a": 600000.0, "heart": 2})
    check("solve: 同分平台按造成伤害继续排序", k1 > k0)

    class _PlateauEv:
        def __init__(self):
            self.calls = 0

        def __call__(self, st):
            self.calls += 1
            target = ((0, "a"), (2, "b"))
            return {"score": -100.0, "damage_dealt_a": 100.0 if st == target else 10.0,
                    "heart": 0}

    pev = _PlateauEv()
    st, res = solve_mod.hill_climb(((0, "a"), (1, "b")), pev, solve_mod.neighbours)
    check("solve: 总分全平也能靠伤害信号爬到更优站位",
          st == ((0, "a"), (2, "b")) and res["damage_dealt_a"] == 100.0)

    sev = solve_mod.Evaluator(rules, stage, enemy, max_rounds=1)
    st_one = ((4, "319150"),)
    r_first = sev(st_one)
    r_second = sev(st_one)
    check("solve: Evaluator 同阵型命中缓存不重复模拟",
          sev.calls == 1 and sev.cache_hits == 1 and r_first is r_second)
    pev2 = solve_mod.PoolEvaluator(rules, stage, enemy, max_rounds=1)
    p_first = pev2(st_one)
    p_second = pev2(st_one)
    check("solve: PoolEvaluator 同阵型命中缓存",
          pev2.cache_hits == 1 and p_first is p_second)

    rng = random.Random(11)
    p8 = list(stage["own_pool"])
    a_state = solve_mod.random_state(p8[:7], rng)
    b_state = solve_mod.random_state(p8[1:8], rng)
    for moved in (solve_mod.perturb_state(a_state, p8, rules, 1, rng, moves=2),
                  solve_mod.crossover_states(a_state, b_state, rules, 1, rng)):
        sids = [x for _, x in moved]
        ok = (len(moved) == 7 and len({c for c, _ in moved}) == 7
              and all(x in p8 for x in sids)
              and solve_mod.soul_master_count(rules, sids) <= 1)
        check("solve: 扰动/交叉后仍是合法阵型", ok, str(moved))
        if not ok:
            break


    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
