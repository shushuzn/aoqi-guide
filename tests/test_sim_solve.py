#!/usr/bin/env python3
"""sim 求解器自测：`python3 tests/test_sim_solve.py`。

覆盖候选池配置、外部输入、结论判定、爬山/扰动/交叉、增量缓存与多 seed 复评相关核心；
核心规则、关卡规则与基础引擎测试保留在 `test_sim.py`。
"""
from __future__ import annotations

import random
import sys
import types

from sim_test_common import SIM_DIR, check, finish

sys.path.insert(0, SIM_DIR)
import solve as solve_mod  # noqa: E402

# 离线夹具测试使用合成候选池，不读取账号真实拥有清单；建模门禁本身由 tests/test_owned_model_gate.py 验证
solve_mod.enforce_for_simulation = lambda *a, **k: {"complete": True, "skipped": "offline_fixture"}
try:
    import confirm as _confirm_gate_patch  # noqa: E402
    _confirm_gate_patch.enforce_for_simulation = lambda *a, **k: {"complete": True, "skipped": "offline_fixture"}
except Exception:
    pass
from engine import Battle, load_rules, load_stage  # noqa: E402


def test_pool_top_and_contract_validation():
    rules = load_rules("wen1")
    info = {
        "available": True,
        "contract_sids": ["c1"],
        "contract_to_owner": {"c1": "a1"},
        "owned_sids": ["a1", "a2", "b1", "c1"],
        "pet_by_sid": {
            "a1": {"power": 100, "id": 11, "name": "owner"},
            "a2": {"power": 400, "id": 12, "name": "strong"},
            "b1": {"power": 300, "id": 13, "name": "mid"},
            "c1": {"power": 500, "id": 14, "name": "contract"},
        },
    }
    trimmed = solve_mod.trim_pool(["a1", "a2", "b1", "c1"], rules, 3,
                                  summon_pair=("a1", "c1"), owned_info=info)
    check("solve: --pool-top 按账号战力预筛并固定保留契约配对",
          set(trimmed) == {"a1", "c1", "a2"}, str(trimmed))
    blocked = False
    try:
        solve_mod.validate_pool_contracts(["a1", "c1"], rules, None, info)
    except SystemExit as exc:
        blocked = True
        check("solve: 未声明配对时拒绝候选池里的契约兽",
              "契约兽" in str(exc) and "--summon-pair" in str(exc), str(exc))
    check("solve: 未声明配对时拦截契约兽", blocked, "未拦截")
    bad_pair = False
    try:
        solve_mod.validate_pool_contracts(["a1", "c1"], rules, ("a2", "c1"), info)
    except SystemExit as exc:
        bad_pair = True
        check("solve: 配对召唤师与契约兽归属不一致时拒绝", "实际契约于" in str(exc), str(exc))
    check("solve: 配对归属不一致拦截", bad_pair, "未拦截")
    solve_mod.validate_pool_contracts(["a1", "c1"], rules, ("a1", "c1"), info)
    check("solve: 合法契约配对校验通过", True)


def test_assumption_prefilter_and_block_reasons():
    synthetic = {
        "spirits": {
            "root": {"name": "根", "triggers": [
                {"on": "round_start", "do": [{"op": "transform", "sid": "assumed"}]}]},
            "assumed": {"name": "占位", "model_assumptions": ["占位倍率"]},
            "plain": {"name": "普通", "normal": {"mult": 1.0}, "super": {"mult": 2.0}},
        }
    }
    stage_risk = {"enemy": [], "opening": {"transforms": [
        {"side": "A", "fromRace": "root", "toRace": "assumed", "name": "测试"},
    ]}}
    risk = solve_mod.collect_assumption_risks(synthetic, stage_risk, ["root", "plain"])
    excluded = {x["sid"]: x for x in risk["excluded"]}
    check("solve: 开场 transform 可达占位模型的候选被标记剔除",
          "root" in excluded and "plain" not in excluded
          and excluded["root"]["reasons"][0]["kind"] == "modelTransformReachable"
          and excluded["root"]["reasons"][0]["targetModel"] == "assumed",
          str(risk))
    check("solve: 关卡开场 transform 占位风险写入 stageRisks",
          any(x.get("kind") == "openingTransform" and x.get("targetModel") == "assumed"
              for x in risk["stageRisks"]), str(risk["stageRisks"]))
    risk2 = solve_mod.collect_assumption_risks(synthetic, {}, ["root"])
    check("solve: 候选自身 transform 链可达占位模型时预剔除",
          risk2["excluded"] and risk2["excluded"][0]["sid"] == "root"
          and risk2["excluded"][0]["reasons"][0]["path"] == ["root", "assumed"],
          str(risk2))
    v_none = solve_mod.solution_verdict([{"res": {"winner": "B"}}])
    check("solve: no_solution_found 带结构化 blockReasons",
          v_none["blockReasons"][0]["code"] == "no_qualifying_lineup", str(v_none))
    v_dirty = solve_mod.solution_verdict([{
        "res": {"winner": "A", "model_assumption_uses": [{"modelSid": "713"}]}
    }])
    check("solve: 占位模型触发返回 model_assumption_exercised blockReasons",
          v_dirty["blockReasons"][0]["code"] == "model_assumption_exercised", str(v_dirty))
    v_threshold = solve_mod.solution_verdict([{"res": {"winner": "A", "survive_a": 1}}], threshold=7)
    check("solve: 门槛未达返回 threshold_not_met blockReasons",
          v_threshold["blockReasons"][0]["code"] == "threshold_not_met", str(v_threshold))
    import json as _json
    import os as _os
    import tempfile as _tempfile
    base_spirit = {
        "attr": "光", "role": "神攻", "power": 1,
        "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
        "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
        "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
    }
    cli_rules = {"spirits": {
        "322484": dict(base_spirit, name="根", triggers=[
            {"on": "round_start", "do": [{"op": "transform", "sid": "713"}]}]),
        "713": dict(base_spirit, name="占位", model_assumptions=["占位倍率"]),
    }}
    with _tempfile.TemporaryDirectory() as td:
        stage_path = _os.path.join(td, "stage.json")
        out_path = _os.path.join(td, "out.json")
        _json.dump({
            "id": "t", "enemy": [],
            "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {},
            "opening": {"transforms": [{"side": "A", "fromRace": 7758, "toRace": 713}]},
        }, open(stage_path, "w", encoding="utf-8"))
        orig_load_rules = solve_mod.load_rules
        solve_mod.load_rules = lambda *a, **k: cli_rules
        try:
            blocked = False
            try:
                solve_mod.main(["--stage-file", stage_path, "--own", "322484", "--slots", "1",
                                "--restarts", "1", "--max-rounds", "2", "--quiet", "--out", out_path])
            except SystemExit as exc:
                blocked = True
                check("solve: CLI 默认剔除占位模型候选并明确报错",
                      "占位模型预剔除" in str(exc) and "--allow-model-assumptions" in str(exc),
                      str(exc))
            check("solve: CLI 默认预剔除确实阻断", blocked, "未阻断")
            rc = solve_mod.main(["--stage-file", stage_path, "--own", "322484", "--slots", "1",
                                 "--restarts", "1", "--max-rounds", "2", "--quiet",
                                 "--allow-model-assumptions", "--out", out_path])
            payload = _json.load(open(out_path, encoding="utf-8"))
            check("solve: --allow-model-assumptions 保留候选并输出候选统计",
                  rc == 0 and payload["assumptionExcluded"] == []
                  and payload["assumptionRetained"] and payload["candidateStats"]["poolLoaded"] == 1
                  and payload["candidateStats"]["assumptionRetained"] == 1
                  and payload["stageAssumptionRisks"], str(payload.get("candidateStats")))
        finally:
            solve_mod.load_rules = orig_load_rules
            solve_mod._EVAL_GUARD = None


def test_eval_guard_budget_and_prune():
    rules = {"spirits": {
        "root": {"name": "根", "attr": "光", "role": "神攻", "power": 1,
                 "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
                 "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
                 "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
                 "triggers": [{"on": "round_start",
                               "do": [{"op": "transform", "sid": "assumed"}]}]},
        "assumed": {"name": "占位", "attr": "光", "role": "神攻", "power": 1,
                    "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
                    "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
                    "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
                    "model_assumptions": ["占位倍率"]},
        "foe": {"name": "敌", "attr": "暗", "role": "平衡", "power": 1,
                "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
                "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1}},
    }}
    stage = {"id": "t", "enemy": [{"cell": 0, "sid": "foe"}],
             "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {}}
    guard = solve_mod.EvalGuard(max_evals=1, progress_every=1, prune_assumption_uses=True)
    ev = solve_mod.Evaluator(rules, stage, [(0, "foe")], max_rounds=2, guard=guard)
    r1 = ev(((0, "root"),))
    r2 = ev(((0, "root"),))
    check("solve: guard 占位假设剪枝标记并记录",
          r1.get("pruned") is True and guard.pruned == 1, str(r1))
    check("solve: guard 达到 max-evals 后不再新增模拟",
          guard.used == 1 and guard.exhausted is True and r2 is r1 and ev.calls == 1,
          str(guard.summary()))
    pev = solve_mod.PoolEvaluator(rules, stage, [(0, "foe")], max_rounds=2,
                                  guard=solve_mod.EvalGuard(max_evals=0))
    pr = pev(((1, "root"),))
    check("solve: PoolEvaluator 预算为 0 直接返回剪枝占位结果",
          pr.get("budget_exhausted") is True and pr.get("score", 0) < 0, str(pr))


def test_stage_contracts_time_limit_and_seed_budget():
    import json as _json
    import os as _os
    import tempfile as _tempfile
    import time as _time

    pairs = solve_mod.stage_contract_pairs({
        "own_contracts": [{"owner": "10", "contract": "11"},
                          {"owner": "10", "contract": "11"},
                          {"owner": "", "contract": "x"}],
    })
    check("solve: stage own_contracts 去重解析", pairs == [("10", "11")], str(pairs))

    guard = solve_mod.EvalGuard(time_limit=0.001)
    _time.sleep(0.02)
    ok = guard.begin()
    check("solve: EvalGuard 墙钟时限到点后拒绝新增模拟",
          ok is False and guard.timed_out is True and guard.exhausted is True
          and guard.summary().get("timedOut") is True, str(guard.summary()))

    sw = solve_mod.summarize_seed_sweep([1, 2], [
        {"seed": 1, "winner": "A", "score": 1.0, "assumptionCount": 0},
        {"seed": 2, "skipped": True, "reason": "eval_budget_exhausted",
         "winner": None, "score": None, "assumptionCount": 0},
    ])
    check("solve: seed sweep 预算跳过显式标记 incomplete 且不计为通过",
          sw.get("incomplete") is True and sw["aggregate"]["completedCount"] == 1
          and sw["aggregate"]["winCount"] == 1 and sw["aggregate"]["cleanCount"] == 1
          and sw["skippedSeeds"][0]["reason"] == "eval_budget_exhausted", str(sw))
    verdict = solve_mod.solution_verdict([{"tag": "x", "seed_sweep": sw}])
    check("solve: 未完成的多 seed 复评返回 incomplete_seed_sweep 而非 solved/无解",
          verdict["solution_found"] is False and verdict["verdict"] == "incomplete_seed_sweep"
          and verdict["blockReasons"][0]["code"] == "seed_sweep_incomplete", str(verdict))

    base_spirit = {
        "attr": "光", "role": "神攻", "power": 1,
        "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
        "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
        "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
    }
    cli_rules = {"spirits": {
        "10": dict(base_spirit, name="召唤师"),
        "11": dict(base_spirit, name="契约兽"),
    }}
    with _tempfile.TemporaryDirectory() as td:
        stage_path = _os.path.join(td, "stage.json")
        out_path = _os.path.join(td, "out.json")
        owned_path = _os.path.join(td, "owned.json")
        _json.dump({"id": "contract-auto", "enemy": [],
                    "constraints": {"own_slots": 2, "max_soul_masters": 1}, "rule": {},
                    "own_contracts": [{"owner": "10", "contract": "11"}]},
                   open(stage_path, "w", encoding="utf-8"))
        _json.dump({"pets": []}, open(owned_path, "w", encoding="utf-8"))
        orig_load_rules = solve_mod.load_rules
        solve_mod.load_rules = lambda *a, **k: cli_rules
        try:
            rc = solve_mod.main(["--stage-file", stage_path, "--own", "10",
                                 "--owned-file", owned_path, "--restarts", "1",
                                 "--max-rounds", "1", "--battle-seeds", "1,2",
                                 "--max-evals", "1", "--quiet", "--out", out_path])
            payload = _json.load(open(out_path, encoding="utf-8"))
            check("solve: CLI 自动采用关卡 own_contracts 配对且预算覆盖多 seed 复评",
                  rc == 0 and payload.get("summon_pair") == {
                      "owner": "10", "contract": "11", "placement": "free"}
                  and payload.get("slots") == 2
                  and payload["evalGuard"]["usedEvals"] == 1
                  and payload["seed_sweep"]["incomplete"] is True
                  and payload["verdict"] == "incomplete_seed_sweep"
                  and payload["results"][0]["seed_sweep"]["incomplete"] is True,
                  str({"summon_pair": payload.get("summon_pair"), "slots": payload.get("slots"),
                       "guard": payload.get("evalGuard"), "verdict": payload.get("verdict"),
                       "seed_sweep": payload.get("seed_sweep")}))
        finally:
            solve_mod.load_rules = orig_load_rules
            solve_mod._EVAL_GUARD = None


def test_seed_sweep_deadline_and_prune():
    """最终多 seed 复评：worker 到点返回 skipped、占位假设可剪枝、EvalGuard 可退回跳过预算。"""
    import time as _time
    rules = {"spirits": {
        "root": {
            "name": "根", "attr": "光", "role": "神攻", "power": 1,
            "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
            "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
            "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
            "triggers": [{"on": "round_start",
                          "do": [{"op": "transform", "sid": "assumed"}]}],
        },
        "assumed": {
            "name": "占位", "attr": "光", "role": "神攻", "power": 1,
            "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
            "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
            "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
            "model_assumptions": ["占位倍率"],
        },
        "foe": {"name": "敌", "attr": "暗", "role": "平衡", "power": 1,
                "stats": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
                "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1}},
    }}
    stage = {"id": "t", "enemy": [{"cell": 0, "sid": "foe"}],
             "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {}}
    r = {"state": [(0, "root")]}
    pruned = solve_mod.evaluate_result_with_plans(
        r, 1, rules, stage, [(0, "foe")], max_rounds=2, stop_on_assumption=True)
    check("solve: 最终复评支持占位假设实际出手即剪枝",
          pruned.get("pruned") is True and pruned.get("stopped_on_assumption") is True
          and pruned.get("winner") is None and pruned.get("score", 0) < 0, str(pruned))
    skipped = solve_mod._seed_sweep_worker({
        "r": r, "seed": 1, "rules": rules, "stage": stage, "enemy": [(0, "foe")],
        "policy": "kill", "max_rounds": 2, "deadline": _time.time() - 1,
        "stop_on_assumption": True,
    })
    check("solve: 最终复评 worker 在墙钟时限到点后直接返回 skipped",
          skipped.get("skipped") is True and skipped.get("reason") == "time_limit_exceeded",
          str(skipped))
    guard = solve_mod.EvalGuard(max_evals=1)
    assert guard.begin() is True and guard.used == 1 and guard.exhausted is True
    guard.release("time_limit_exceeded")
    summary = guard.summary()
    check("solve: EvalGuard 退回跳过任务预算并标记超时",
          summary["usedEvals"] == 0 and summary["timedOut"] is True
          and summary["budgetExhausted"] is False and summary["exhausted"] is True, str(summary))


def test_affix_search_uses_multi_seed_robust_key():
    """--affix-search 在 --battle-seeds 下必须按跨 seed 稳健结果选加成，而非单 seed 分数。"""
    old_guard = solve_mod._EVAL_GUARD
    old_eval = solve_mod.evaluate_result_with_plans
    calls = []

    def fake_eval(r, seed, rules, stage, enemy, **kw):
        aid = kw["affix"]
        calls.append((aid, seed))
        if aid == 2 and seed == 1:
            res = {"winner": "A", "score": 100.0, "survive_a": 1, "alive_a": 1,
                   "alive_b": 0, "rounds": 3, "heart": 0, "damage_dealt_a": 900.0,
                   "a_hp_frac": 0.9, "b_hp_frac": 0.0, "model_assumption_uses": []}
        elif aid == 7:
            res = {"winner": "A", "score": 10.0, "survive_a": 1, "alive_a": 1,
                   "alive_b": 0, "rounds": 5, "heart": 0, "damage_dealt_a": 500.0,
                   "a_hp_frac": 0.9, "b_hp_frac": 0.0, "model_assumption_uses": []}
        else:
            res = {"winner": "B", "score": -50.0, "survive_a": 0, "alive_a": 0,
                   "alive_b": 1, "rounds": 4, "heart": 0, "damage_dealt_a": 100.0,
                   "a_hp_frac": 0.0, "b_hp_frac": 0.9, "model_assumption_uses": []}
        return res

    solve_mod._EVAL_GUARD = None
    solve_mod.evaluate_result_with_plans = fake_eval
    try:
        args = types.SimpleNamespace(battle_seed=1, policy="kill", max_rounds=30)
        picked = solve_mod.pick_best_affix(
            {"res": {}, "state": []}, {}, {}, [], args,
            battle_seeds=[1, 2, 3], threshold=0)
    finally:
        solve_mod.evaluate_result_with_plans = old_eval
        solve_mod._EVAL_GUARD = old_guard
    row7 = next((x for x in picked["options"] if x["id"] == 7), None)
    row2 = next((x for x in picked["options"] if x["id"] == 2), None)
    check("solve: --affix-search 多种子下选跨 seed 全胜加成而非单 seed 高分成",
          picked["chosen"] == 7 and picked["calls"] == 27
          and row7 and row7["winCount"] == 3 and row7["qualifiedCount"] == 3
          and row2 and row2["winCount"] == 1
          and "seed_sweep" in picked["criterion"],
          str(picked)[:600])
    check("solve: 多种子加成搜索记录跨 seed 排名键",
          picked.get("rankKey") and picked["rankKey"][0] == 3
          and picked["rankKey"][1] == 3, str(picked.get("rankKey")))


def test_gate_search_and_sensitivity_verdict():
    """--gate-search：搜索按敌方双攻敏感性排序，结论对齐 confirm 敏感性门禁。"""
    import json as _json
    import os as _os
    import tempfile as _tempfile
    base_spirit = {
        "attr": "光", "role": "神攻", "power": 1,
        "stats": {"life": 100, "pa": 10, "pd": 0, "ma": 0, "md": 0, "speed": 10},
        "normal": {"label": "普", "use": "pa", "mult": 1.0, "targets": 1},
        "super": {"label": "超", "use": "pa", "mult": 2.0, "targets": 1},
    }
    rules = {"spirits": {
        "risky": dict(base_spirit, name="低血", stats={
            "life": 250, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 100}),
        "safe": dict(base_spirit, name="高血", stats={
            "life": 5000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 100}),
        "foe": dict(base_spirit, name="敌", role="平衡", stats={
            "life": 1500, "pa": 100, "pd": 0, "ma": 0, "md": 0, "speed": 50},
            normal={"label": "普", "use": "pa", "mult": 2.0, "targets": 1}),
    }}
    stage = {"id": "gate-test", "enemy": [{"cell": 0, "sid": "foe"}],
             "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {}}
    enemy = [(0, "foe")]
    scaled = solve_mod.with_enemy_attack_mult(stage, 1.5)
    check("engine: with_enemy_attack_mult 缩放 pa/ma 且不修改原关卡",
          scaled["enemy_panel_mult"]["foe"]["pa"] == 1.5
          and scaled["enemy_panel_mult"]["foe"]["ma"] == 1.5
          and "enemy_panel_mult" not in stage, str(scaled.get("enemy_panel_mult")))

    guard = solve_mod.EvalGuard()
    gb = solve_mod.GateEvaluator(
        solve_mod.Evaluator(rules, stage, enemy, max_rounds=3, battle_seed=1, guard=guard),
        rules, stage, enemy, max_rounds=3, battle_seed=1, guard=guard,
        mults=(1.5, 2.0), base_seeds=[1, 2], threshold=0)
    r_risk = gb(((0, "risky"),))
    r_safe = gb(((0, "safe"),))
    check("solve: GateEvaluator 输出基础 seed 与敏感性审计",
          r_risk["gate"]["baseClearedCount"] == 2 and r_risk["gate"]["baseTotal"] == 2
          and r_risk["gate"]["sensitivityCleared"] == 0
          and r_risk["sensitivity_safe"] is False
          and [x["attackMult"] for x in r_risk["enemy_attack_sensitivity"]] == [1.5, 2.0]
          and r_safe["gate"]["allSafe"] is True and r_safe["sensitivity_safe"] is True,
          str(r_risk.get("gate")))
    check("solve: 搜索键优先严格门禁全通过候选而非基础高伤候选",
          solve_mod.search_key(r_safe) > solve_mod.search_key(r_risk),
          f"{solve_mod.search_key(r_safe)} vs {solve_mod.search_key(r_risk)}")
    v_risk = solve_mod.solution_verdict([{"tag": "risky", "res": r_risk}])
    v_safe = solve_mod.solution_verdict([{"tag": "safe", "res": r_safe}])
    check("solve: 单结果基础过关但敏感性失败返回 sensitivity_risk",
          v_risk["solution_found"] is False and v_risk["verdict"] == "sensitivity_risk"
          and v_risk["blockReasons"][0]["code"] == "sensitivity_risk", str(v_risk))
    check("solve: 严格门禁全通过候选判 solved", v_safe["solution_found"] is True
          and v_safe["verdict"] == "solved", str(v_safe))
    r_risk_sweep = {"tag": "risky", "res": r_risk,
                    "seed_sweep": solve_mod.summarize_seed_sweep(
                        [1, 2], r_risk["gate"]["seedRows"])}
    v_sweep = solve_mod.solution_verdict([r_risk_sweep])
    check("solve: 多 seed 全胜但敏感性失败仍判 sensitivity_risk",
          v_sweep["solution_found"] is False and v_sweep["verdict"] == "sensitivity_risk",
          str(v_sweep))
    r_mock_incomplete = dict(r_risk)
    r_mock_incomplete["enemy_attack_sensitivity"] = [
        {"attackMult": 1.5, "cleared": False, "skipped": True,
         "skipReason": "eval_budget_exhausted"}]
    v_incomplete = solve_mod.solution_verdict([
        {"tag": "x", "res": dict(r_mock_incomplete, winner="A")}])
    check("solve: 敏感性预算跳过返回 incomplete_sensitivity 而非 solved",
          v_incomplete["verdict"] == "incomplete_sensitivity"
          and v_incomplete["solution_found"] is False, str(v_incomplete))

    with _tempfile.TemporaryDirectory() as td:
        stage_path = _os.path.join(td, "stage.json")
        out_path = _os.path.join(td, "out.json")
        _json.dump(stage, open(stage_path, "w", encoding="utf-8"))
        orig_load_rules = solve_mod.load_rules
        solve_mod.load_rules = lambda *a, **k: rules
        try:
            rc = solve_mod.main([
                "--stage-file", stage_path, "--own", "risky", "--slots", "1",
                "--restarts", "1", "--max-rounds", "3", "--policy", "kill",
                "--gate-search", "--battle-seeds", "1,2", "--quiet", "--out", out_path])
            payload = _json.load(open(out_path, encoding="utf-8"))
            res0 = payload["results"][0]["res"]
            check("solve: CLI --gate-search 输出 gateSearch 且结论为 sensitivity_risk",
                  rc == 0 and payload["gateSearch"]["enabled"] is True
                  and payload["gateSearch"]["searchEvaluatedAllSeeds"] is True
                  and payload["gateSearch"]["attackMults"] == [1.5, 2.0]
                  and res0.get("sensitivity_safe") is False
                  and [x["attackMult"] for x in res0["enemy_attack_sensitivity"]] == [1.5, 2.0]
                  and payload["verdict"] == "sensitivity_risk"
                  and payload["results"][0]["seed_sweep"]["aggregate"]["winCount"] == 2,
                  str((payload.get("verdict"), payload.get("gateSearch"),
                       res0.get("enemy_attack_sensitivity"))))
            blocked = False
            try:
                solve_mod.main([
                    "--stage-file", stage_path, "--own", "risky", "--slots", "1",
                    "--restarts", "1", "--gate-search", "--affix-search", "--quiet"])
            except SystemExit as exc:
                blocked = "固定星神/星轨/百变阵配置" in str(exc)
            check("solve: --gate-search 与 --affix-search 不支持的组合被拒绝",
                  blocked, "未拒绝")
        finally:
            solve_mod.load_rules = orig_load_rules
            solve_mod._EVAL_GUARD = None



def test_guard_exhausted_no_false_no_solution():
    """预算/时限耗尽时，启发式未找到解不得输出 no_solution_found。"""
    class _G:
        def summary(self):
            return {"maxEvals": 1, "usedEvals": 1, "exhausted": True,
                    "budgetExhausted": True, "timedOut": False}

    old = solve_mod._EVAL_GUARD
    try:
        solve_mod._EVAL_GUARD = _G()
        raw = {"solution_found": False, "verdict": "no_solution_found",
               "note": "未找到", "blockReasons": [{"code": "no_qualifying_lineup"}]}
        out = solve_mod._guarded_final_verdict(raw)
        check("solve: 预算耗尽不得输出 no_solution_found",
              out["verdict"] == "search_incomplete"
              and out["solution_found"] is False
              and any(x.get("code") == "search_incomplete" for x in out["blockReasons"]),
              str(out))
        solved = {"solution_found": True, "verdict": "solved", "note": "ok", "blockReasons": []}
        check("solve: 已找到解时保留 solved",
              solve_mod._guarded_final_verdict(solved)["verdict"] == "solved")
    finally:
        solve_mod._EVAL_GUARD = old


def main() -> int:
    test_gate_search_and_sensitivity_verdict()
    test_assumption_prefilter_and_block_reasons()
    test_affix_search_uses_multi_seed_robust_key()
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


    test_pool_top_and_contract_validation()
    test_eval_guard_budget_and_prune()
    test_stage_contracts_time_limit_and_seed_budget()
    test_seed_sweep_deadline_and_prune()
    test_guard_exhausted_no_false_no_solution()
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
