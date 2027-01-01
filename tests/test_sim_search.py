#!/usr/bin/env python3
"""sim 搜索与星神/星盘/联携配置回归：`python3 tests/test_sim_search.py`。"""
from __future__ import annotations

import json
import os
import sys
import tempfile

from sim_test_common import _astro_test_data, _astro_test_spec, check, finish

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim"))
import solve as solve_mod  # noqa: E402

# 离线夹具测试使用合成候选池，不读取账号真实拥有清单；建模门禁本身由 tests/test_owned_model_gate.py 验证
solve_mod.enforce_for_simulation = lambda *a, **k: {"complete": True, "skipped": "offline_fixture"}
try:
    import confirm as _confirm_gate_patch  # noqa: E402
    _confirm_gate_patch.enforce_for_simulation = lambda *a, **k: {"complete": True, "skipped": "offline_fixture"}
except Exception:
    pass
from engine import Battle  # noqa: E402


def test_stargod_search():
    """星神重分配搜索：库存不重复、万变固定、同类约束、开局气势/概率变化、同种子复现。"""
    from stargod import (
        build_stargod_space,
        stargod_for_plan,
        stargod_plan_audit,
        stargod_plan_for_lineup,
        stargod_plan_neighbors,
        stargod_plan_signature,
        valid_stargod_plan,
    )

    def spec(role):
        return {"name": "测试" + role, "attr": "神无极", "role": role,
                "stats": {"life": 100000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}

    trules = {"spirits": {"t2": spec("神平衡"), "e": spec("神平衡")}}
    tenemy = [(4, "e")]

    def base_own():
        return {
            # t2 两个普通槽 + 一个固定万变槽（人品大帝）
            "t2": [
                {"index": 0, "defineId": 1, "name": "命魂", "level": 8, "quality": 5,
                 "changeable": False, "starGodType": 5},
                {"index": 1, "defineId": 3, "name": "人品大帝", "level": 8, "quality": 5,
                 "changeable": True, "starGodType": 7},
                {"index": 2, "defineId": 4, "name": "泰坦之躯", "level": 8, "quality": 5,
                 "changeable": False, "starGodType": 14},
            ],
            # 仓库/未上阵精灵身上的可分配副本
            "t3": [
                {"index": 0, "defineId": 2, "name": "气吞山河", "level": 8, "quality": 5,
                 "changeable": False, "starGodType": 4},
                {"index": 2, "defineId": 6, "name": "天神霸体", "level": 8, "quality": 5,
                 "changeable": False, "starGodType": 9},
                {"index": 3, "defineId": 1, "name": "命魂", "level": 8, "quality": 5,
                 "changeable": False, "starGodType": 5},
            ],
        }

    space = build_stargod_space(base_own())
    initial = stargod_plan_for_lineup(space, {"t2"})
    check("星神搜索: 空间含全部普通槽副本且初始方案合法",
          len(space["slots"]) == 5 and len(space["copies"]) == 5
          and dict(initial)["t2#0"] == "t2#0" and valid_stargod_plan(space, initial),
          f"slots={len(space['slots'])} initial={initial}")
    check("星神搜索: 同一副本不能同时分配给两个槽位",
          not valid_stargod_plan(space, (("t2#0", "t3#0"), ("t2#2", "t3#0"))), "")
    check("星神搜索: 同一精灵普通槽不能出现同类星神",
          not valid_stargod_plan(space, (("t2#0", "t3#3"), ("t2#2", "t2#0"))), "")
    check("星神搜索: 同一精灵普通槽不同类型合法",
          valid_stargod_plan(space, (("t2#0", "t3#3"), ("t2#2", "t3#0"))), "")

    mapping = stargod_for_plan(space, initial, sids={"t2"})
    fixed = [e for e in mapping.get("t2", []) if e.get("changeable")]
    check("星神搜索: 万变槽固定保留在原精灵且不进入可分配副本",
          len(fixed) == 1 and fixed[0].get("name") == "人品大帝"
          and all(not str(cid).endswith("#fixed") for cid in space["copies"]),
          str(mapping))
    audit = stargod_plan_audit(space, initial)
    check("星神搜索: 审计记录固定万变槽",
          len(audit["fixedChangeable"]) == 1 and audit["fixedChangeable"][0]["changeable"] is True,
          str(audit["fixedChangeable"]))

    nbs = stargod_plan_neighbors(space, initial)
    check("星神搜索: 邻居包含用未上阵有效果副本替换槽位",
          any(dict(nb).get("t2#0") == "t3#0" or dict(nb).get("t2#2") == "t3#0" for nb in nbs),
          f"neighbors={len(nbs)}")
    check("星神搜索: 邻居不包含同精灵槽位互换",
          all(not (dict(nb).get("t2#0") == "t2#2" and dict(nb).get("t2#2") == "t2#0")
              for nb in nbs), "")

    # 开局气势：把未上阵精灵的 气吞山河 重配给神平衡 t2 → 第1回合从普攻变超杀
    stage = {"own_stargod": base_own()}
    opt = solve_mod.optimize_stargod_plan(
        [(0, "t2")], trules, stage, tenemy, max_rounds=1, space=space, max_steps=2)
    check("星神搜索: 局部搜索会重配气吞山河并提升评分",
          bool(opt and opt["improved"] and opt["steps"] >= 1
               and opt["audit"]["movedCount"] >= 1
               and any(s["name"] == "气吞山河" and s["sourceSid"] == "t3"
                       for s in opt["audit"]["slots"])),
          str(opt and opt["audit"]))
    init_res = Battle(trules, {"own_stargod": stargod_for_plan(space, initial, sids={"t2"})},
                      [(0, "t2")], tenemy, max_rounds=1).score()
    check("星神搜索: 重配后伤害高于初始固定配置",
          opt["res"]["damage_dealt_a"] > init_res["damage_dealt_a"],
          f"{opt['res']['damage_dealt_a']} vs {init_res['damage_dealt_a']}")

    # 概率属性：把未上阵的 人品大帝 重配给 t2 → 暴击率 0.42
    space2 = build_stargod_space({
        "t2": [{"index": 0, "defineId": 1, "name": "命魂", "level": 8,
                "changeable": False, "starGodType": 5}],
        "t3": [{"index": 0, "defineId": 3, "name": "人品大帝", "level": 8,
                "changeable": False, "starGodType": 7}],
    })
    plan2 = (("t2#0", "t3#0"),)
    m2 = stargod_for_plan(space2, plan2, sids={"t2"})
    b2 = Battle(trules, {"own_stargod": m2}, [(0, "t2")], tenemy, max_rounds=1)
    u2 = [x for x in b2.units if x.sid == "t2"][0]
    check("星神搜索: 重配后按方案重算概率属性（暴击率+0.42）",
          abs(u2.chance.get("crit_rate", 0) - 0.42) < 1e-9, str(u2.chance))

    # 同种子复现
    opt2 = solve_mod.optimize_stargod_plan(
        [(0, "t2")], trules, {"own_stargod": base_own()}, tenemy,
        max_rounds=1, space=build_stargod_space(base_own()), max_steps=2)
    check("星神搜索: 同种子复现方案、步数与结果",
          opt["plan"] == opt2["plan"] and opt["steps"] == opt2["steps"]
          and opt["evaluations"] == opt2["evaluations"] and opt["res"] == opt2["res"],
          f"plan={opt['plan']} vs {opt2['plan']}")
    check("星神搜索: 不同配置的规划签名不同",
          stargod_plan_signature(space, initial, sids={"t2"}) !=
          stargod_plan_signature(space, tuple(opt["plan"]), sids={"t2"}), "")
    opt_budget = solve_mod.optimize_stargod_plan(
        [(0, "t2")], trules, {"own_stargod": base_own()}, tenemy,
        max_rounds=1, space=build_stargod_space(base_own()), max_steps=3, eval_budget=2)
    check("星神搜索: eval-budget 限制不同效果配置的评估数",
          opt_budget["evaluations"] <= 2, str(opt_budget["evaluations"]))
    g_sg = solve_mod.EvalGuard(max_evals=1)
    opt_guard = solve_mod.optimize_stargod_plan(
        [(0, "t2")], trules, {"own_stargod": base_own()}, tenemy,
        max_rounds=1, space=build_stargod_space(base_own()), max_steps=3, guard=g_sg)
    check("星神搜索: 共享 EvalGuard 预算覆盖星神重配评估",
          bool(opt_guard and opt_guard["evaluations"] == 1 and opt_guard["steps"] == 0
               and g_sg.used == 1 and g_sg.exhausted is True
               and opt_guard.get("budgetExhausted") is True),
          str((opt_guard and opt_guard.get("evaluations"), g_sg.summary())))

    # CLI 集成：--stargod-search 输出方案审计，--stargod-fixed 保持固定配置
    with tempfile.TemporaryDirectory() as td:
        sg = os.path.join(td, "stargods.json")
        out = os.path.join(td, "search.json")
        out_fixed = os.path.join(td, "fixed.json")
        with open(sg, "w", encoding="utf-8") as f:
            json.dump({
                "318877": [{"index": 0, "defineId": 1, "name": "命魂", "level": 8,
                            "quality": 5, "changeable": False, "starGodType": 5}],
                "318792": [{"index": 0, "defineId": 2, "name": "气吞山河", "level": 8,
                            "quality": 5, "changeable": False, "starGodType": 4}],
            }, f)
        base_args = ["--own", "318877,318792", "--slots", "1", "--restarts", "0",
                     "--max-rounds", "1", "--stargod-file", sg, "--quiet"]
        rc = solve_mod.main(base_args + ["--stargod-search", "--stargod-max-steps", "1",
                                         "--out", out])
        d = json.load(open(out, encoding="utf-8"))
        check("星神搜索: CLI 开启后 meta/结果写入星神方案审计",
              rc == 0 and d["stargod_search"]["enabled"] is True
              and d["stargod_search"]["mode"] == "search"
              and d["results"] and d["results"][0].get("stargod_search") is not None
              and d["results"][0]["stargod_search"]["mode"] == "search"
              and d["profile"]["stargodSearch"]["enabled"] is True,
              str(d.get("stargod_search")))
        rc2 = solve_mod.main(base_args + ["--stargod-fixed", "--out", out_fixed])
        d2 = json.load(open(out_fixed, encoding="utf-8"))
        check("星神搜索: --stargod-fixed 保持固定配置且不输出搜索方案",
              rc2 == 0 and d2["stargod_search"]["enabled"] is False
              and d2["stargod_search"]["mode"] == "fixed"
              and all(r.get("stargod_search") is None for r in d2["results"]),
              str(d2.get("stargod_search")))


def test_astrolabe_search():
    """星轨闪耀搜索：候选/上限校验、替换 chance 不重复叠加、局部搜索提升评分、同种子复现、CLI 输出。"""
    from loadout import (
        apply_astrolabe_plan_to_effects,
        astrolabe_for_plan,
        astrolabe_plan_for_lineup,
        astrolabe_plan_neighbors,
        astrolabe_plan_signature,
        build_astrolabe_space,
        valid_astrolabe_plan,
    )
    astro, effects = _astro_test_data()
    space = build_astrolabe_space(astro)
    initial = astrolabe_plan_for_lineup(space, {"t2"})
    check("星轨搜索: 候选空间含两条已点亮资深星迹且初始方案合法",
          space["sids"]["t2"]["searchable"] is True
          and len(space["sids"]["t2"]["options"]) == 2
          and initial == {"t2": ["1:1:94"]}
          and valid_astrolabe_plan(space, initial), f"{initial} {space['sids']['t2']}")
    check("星轨搜索: 超过 maxTwinkleCount 的选择不合法",
          not valid_astrolabe_plan(space, {"t2": ["1:1:94", "2:1:70"]}), "")
    nbs = list(astrolabe_plan_neighbors(space, initial))
    check("星轨搜索: 邻居是同一精灵候选链的合法替换",
          len(nbs) == 1 and nbs[0]["t2"] == ["2:1:70"], str(nbs))

    st = {"own_astrolabe": astro, "own_effects": effects}
    opt = solve_mod.optimize_astrolabe_plan(
        [(0, "t2")], {"spirits": {"t2": _astro_test_spec("神平衡"),
                                  "e": _astro_test_spec("神平衡")}},
        st, [(4, "e")], max_rounds=1, space=space, max_steps=2)
    check("星轨搜索: 局部搜索改选暴击星迹并提升评分",
          bool(opt and opt["improved"] and opt["steps"] == 1
               and opt["plan"]["t2"] == ["2:1:70"]
               and opt["audit"]["changedCount"] == 1),
          str(opt and opt.get("audit")))
    new_eff = apply_astrolabe_plan_to_effects(
        effects, astro, space, opt["plan"], sids={"t2"})
    check("星轨搜索: 替换 chance 保留元魂来源/mods 且不重复叠加",
          new_eff["t2"]["mods"] == [["dealt", 0.05]]
          and abs(new_eff["t2"]["chance"]["crit_rate"] - 1.1) < 1e-9
          and any(s.get("source") == "yuanhun_grade" for s in new_eff["t2"]["sources"])
          and any(s.get("source") == "astrolabe" and s.get("chance") == {"crit_rate": 1.0}
                  for s in new_eff["t2"]["sources"]),
          str(new_eff))
    final_astro = astrolabe_for_plan(space, opt["plan"], sids={"t2"})
    check("星轨搜索: 输出最终星轨选中配置",
          final_astro["t2"]["selected"][0]["defineId"] == 70
          and final_astro["t2"]["chance"] == {"crit_rate": 1.0}, str(final_astro))

    trules = {"spirits": {"t2": _astro_test_spec("神平衡"), "e": _astro_test_spec("神平衡")}}
    base_res = Battle(trules, {"own_effects": effects}, [(0, "t2")], [(4, "e")],
                      max_rounds=1, seed=1).score()
    new_res = Battle(trules, {"own_effects": new_eff}, [(0, "t2")], [(4, "e")],
                     max_rounds=1, seed=1).score()
    check("星轨搜索: 改选后按新 chance 模拟并提高伤害",
          opt["res"] == new_res and new_res["damage_dealt_a"] > base_res["damage_dealt_a"],
          f"{new_res['damage_dealt_a']} vs {base_res['damage_dealt_a']}")
    opt2 = solve_mod.optimize_astrolabe_plan(
        [(0, "t2")], trules, st, [(4, "e")], max_rounds=1,
        space=build_astrolabe_space(astro), max_steps=2)
    check("星轨搜索: 同种子复现方案/步数/评估数/结果",
          opt["plan"] == opt2["plan"] and opt["steps"] == opt2["steps"]
          and opt["evaluations"] == opt2["evaluations"] and opt["res"] == opt2["res"],
          f"{opt['plan']} vs {opt2['plan']}")
    check("星轨搜索: 不同 chance 方案签名不同",
          astrolabe_plan_signature(space, initial, sids={"t2"}) !=
          astrolabe_plan_signature(space, opt["plan"], sids={"t2"}), "")
    # 旧 profile 无 candidates：只保留当前选择，不制造候选也不返回搜索方案
    legacy = {"t2": {k: v for k, v in astro["t2"].items() if k != "candidates"}}
    legacy_space = build_astrolabe_space(legacy)
    legacy_opt = solve_mod.optimize_astrolabe_plan(
        [(0, "t2")], trules, {"own_astrolabe": legacy, "own_effects": effects},
        [(4, "e")], max_rounds=1)
    check("星轨搜索: 旧 profile 无 candidates 时降级为固定输入",
          legacy_space["sids"]["t2"]["searchable"] is False and legacy_opt is None, "")
    g_ast = solve_mod.EvalGuard(max_evals=1)
    opt_guard = solve_mod.optimize_astrolabe_plan(
        [(0, "t2")], trules, st, [(4, "e")], max_rounds=1,
        space=build_astrolabe_space(astro), max_steps=2, guard=g_ast)
    check("星轨搜索: 共享 EvalGuard 预算覆盖星轨选择评估",
          bool(opt_guard and opt_guard["evaluations"] == 1 and opt_guard["steps"] == 0
               and g_ast.used == 1 and g_ast.exhausted is True
               and opt_guard.get("budgetExhausted") is True),
          str((opt_guard and opt_guard.get("evaluations"), g_ast.summary())))

    # CLI 集成：--astrolabe-search 输出方案审计；--astrolabe-fixed 保持原配置
    with tempfile.TemporaryDirectory() as td:
        ast_path = os.path.join(td, "astrolabe.json")
        eff_path = os.path.join(td, "effects.json")
        out = os.path.join(td, "search.json")
        out_fixed = os.path.join(td, "fixed.json")
        cli_astro = {}
        cli_eff = {}
        for sid in ("318877", "318792"):
            a = json.loads(json.dumps(astro["t2"]))
            e = json.loads(json.dumps(effects["t2"]))
            cli_astro[sid] = a
            cli_eff[sid] = e
        with open(ast_path, "w", encoding="utf-8") as f:
            json.dump(cli_astro, f, ensure_ascii=False)
        with open(eff_path, "w", encoding="utf-8") as f:
            json.dump(cli_eff, f, ensure_ascii=False)
        base_args = ["--own", "318877,318792", "--slots", "1", "--restarts", "0",
                     "--max-rounds", "1", "--astrolabe-file", ast_path,
                     "--effects-file", eff_path, "--quiet"]
        rc = solve_mod.main(base_args + ["--astrolabe-search",
                                         "--astrolabe-max-steps", "1", "--out", out])
        d = json.load(open(out, encoding="utf-8"))
        res0 = d["results"][0] if d["results"] else {}
        check("星轨搜索: CLI 开启后写入星轨方案/最终配置与元魂固定审计",
              rc == 0 and d["astrolabe_search"]["enabled"] is True
              and d["astrolabe_search"]["mode"] == "search"
              and d["astrolabe_search"]["space"]["searchablePets"] >= 1
              and d["astrolabe_search"]["yuanhunSearch"]["mode"] == "fixed"
              and res0.get("astrolabe_search") is not None
              and res0["astrolabe_search"]["mode"] == "search"
              and any(x["selected"] for x in res0.get("astrolabe", []))
              and d["profile"]["astrolabeSearch"]["enabled"] is True,
              str(d.get("astrolabe_search")))
        rc2 = solve_mod.main(base_args + ["--astrolabe-fixed", "--out", out_fixed])
        d2 = json.load(open(out_fixed, encoding="utf-8"))
        check("星轨搜索: --astrolabe-fixed 保持固定配置且不输出搜索方案",
              rc2 == 0 and d2["astrolabe_search"]["enabled"] is False
              and d2["astrolabe_search"]["mode"] == "fixed"
              and all(r.get("astrolabe_search") is None for r in d2["results"]),
              str(d2.get("astrolabe_search")))

def test_confirm_astrolabe_plan():
    """confirm 星轨方案：覆盖/上限校验、替换 effects 后重算、方案文件格式、CLI 集成与缺文件拒绝。"""
    import confirm as confirm_mod
    from loadout import apply_astrolabe_plan_to_effects, build_astrolabe_space
    astro, effects = _astro_test_data()
    space = build_astrolabe_space(astro)
    lineup = [(0, "t2")]
    plan = {"t2": ["2:1:70"]}
    mapping, audit = confirm_mod.apply_astrolabe_plan(space, lineup, plan, label="测试星轨")
    check("confirm 星轨方案: 应用方案并输出最终选中配置/审计",
          mapping["t2"]["selected"][0]["defineId"] == 70
          and mapping["t2"]["chance"] == {"crit_rate": 1.0}
          and audit["changedPets"] == ["t2"] and audit["selectedCount"] == 1,
          str(audit))
    bad = ""
    try:
        confirm_mod.apply_astrolabe_plan(space, lineup, {"t2": ["1:1:94", "2:1:70"]},
                                         label="超上限")
    except SystemExit as e:
        bad = str(e)
    check("confirm 星轨方案: 拒绝超过 maxTwinkleCount 的方案", "不合法" in bad, bad)
    bad = ""
    extra_plan = {"t2": ["2:1:70"], "t3": []}
    try:
        confirm_mod.apply_astrolabe_plan(space, lineup, extra_plan, label="多余精灵")
    except SystemExit as e:
        bad = str(e)
    check("confirm 星轨方案: 拒绝与布阵精灵不匹配的方案", "不匹配" in bad and "t3" in bad, bad)
    bad = ""
    try:
        confirm_mod.apply_astrolabe_plan(space, lineup, {}, label="缺方案")
    except SystemExit as e:
        bad = str(e)
    check("confirm 星轨方案: 拒绝缺少上阵精灵的方案", "不匹配" in bad and "t2" in bad, bad)

    new_eff = apply_astrolabe_plan_to_effects(effects, astro, space, plan, sids={"t2"})
    trules = {"spirits": {"t2": _astro_test_spec("神平衡"), "e": _astro_test_spec("神平衡")}}
    tstage = {"enemy": [{"cell": 4, "sid": "e"}]}
    r_orig, _ = confirm_mod.evaluate(tstage, lineup, {}, {}, trules, 1, effects=effects, seed=1)
    r_new, _ = confirm_mod.evaluate(tstage, lineup, {}, {}, trules, 1, effects=new_eff, seed=1)
    check("confirm 星轨方案: 按替换后的 effects 重算并影响战斗结果",
          r_new["damage_dealt_a"] > r_orig["damage_dealt_a"],
          f"{r_new['damage_dealt_a']} vs {r_orig['damage_dealt_a']}")

    with tempfile.TemporaryDirectory() as td:
        solve_out = os.path.join(td, "solve.json")
        with open(solve_out, "w", encoding="utf-8") as f:
            json.dump({"results": [
                {"astrolabe_search": None},
                {"astrolabe_search": {"plan": {"t2": ["1:1:94"]}}},
                {"astrolabe_search": {"plan": {"t2": ["2:1:70"]}}},
            ]}, f)
        p0 = confirm_mod.load_astrolabe_plan_file(solve_out, ["wanhua1"], result_index=0)
        p1 = confirm_mod.load_astrolabe_plan_file(solve_out, ["wanhua1"], result_index=1)
        check("confirm 星轨方案: 读取 solve 输出并按带方案索引选择",
              confirm_mod.resolve_astrolabe_plan(p0, "wanhua1") == {"t2": ["1:1:94"]}
              and confirm_mod.resolve_astrolabe_plan(p1, "wanhua1") == {"t2": ["2:1:70"]},
              f"{p0} / {p1}")
        map_file = os.path.join(td, "plans.json")
        with open(map_file, "w", encoding="utf-8") as f:
            json.dump({"all": {"t2": ["2:1:70"]}}, f)
        pm = confirm_mod.load_astrolabe_plan_file(map_file, ["wanhua1"])
        check("confirm 星轨方案: 解析 all/关卡映射格式",
              confirm_mod.resolve_astrolabe_plan(pm, "wanhua1") == {"t2": ["2:1:70"]}, str(pm))

        # CLI 集成：真实关卡 wanhua1，合成星轨/effects 方案
        pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
        spec_line = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
        own_path = os.path.join(td, "own.json")
        ast_path = os.path.join(td, "astrolabe.json")
        eff_path = os.path.join(td, "effects.json")
        plan_path = os.path.join(td, "plan.json")
        out = os.path.join(td, "confirm.json")
        with open(own_path, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        cli_astro = {}
        cli_eff = {}
        for sid in sorted(pool):
            cli_astro[sid] = json.loads(json.dumps(astro["t2"]))
            cli_eff[sid] = json.loads(json.dumps(effects["t2"]))
        with open(ast_path, "w", encoding="utf-8") as f:
            json.dump(cli_astro, f, ensure_ascii=False)
        with open(eff_path, "w", encoding="utf-8") as f:
            json.dump(cli_eff, f, ensure_ascii=False)
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump({"all": {sid: ["1:1:94"] for sid in sorted(pool)}}, f,
                      ensure_ascii=False)
        rc = confirm_mod.main([
            "--stages", "wanhua1", "--own-file", own_path, "--lineup", spec_line,
            "--astrolabe-file", ast_path, "--effects-file", eff_path,
            "--astrolabe-plan-file", plan_path, "--battle-seed", "123",
            "--out", out, "--quiet",
        ])
        data = json.load(open(out, encoding="utf-8"))
        row = data["stages"][0]
        check("confirm 星轨方案: CLI 按方案重算并输出审计/最终星轨配置",
              rc in (2, 3, 0) and row["astrolabe_plan"]["used"] is True
              and row["astrolabe_plan"]["audit"]["changedCount"] == 0
              and len(row["astrolabe"]) == len(pool)
              and all(x["selected"] and x["selected"][0]["defineId"] == 94 for x in row["astrolabe"])
              and data["astrolabe_plan_file"] == os.path.abspath(plan_path),
              str(row.get("astrolabe_plan")))
        raised = ""
        try:
            confirm_mod.main([
                "--stages", "wanhua1", "--own-file", own_path, "--lineup", spec_line,
                "--astrolabe-file", ast_path, "--astrolabe-plan-file", plan_path, "--quiet",
            ])
        except SystemExit as e:
            raised = str(e)
        check("confirm 星轨方案: 缺 effects 文件时拒绝应用方案",
              "--effects-file" in raised, raised)
        raised = ""
        try:
            confirm_mod.main([
                "--stages", "wanhua1", "--own-file", own_path, "--lineup", spec_line,
                "--effects-file", eff_path, "--astrolabe-plan-file", plan_path, "--quiet",
            ])
        except SystemExit as e:
            raised = str(e)
        check("confirm 星轨方案: 缺星轨文件时拒绝应用方案",
              "--astrolabe-file" in raised, raised)

def _joint_test_data():
    astro, effects = _astro_test_data()
    own_sg = {
        "t2": [{"index": 0, "defineId": 1, "name": "命魂", "level": 8, "quality": 5,
                "changeable": False, "starGodType": 5}],
        "t3": [{"index": 0, "defineId": 2, "name": "气吞山河", "level": 8, "quality": 5,
                "changeable": False, "starGodType": 4}],
    }
    return astro, effects, own_sg

def test_joint_loadout_search():
    """星神/星轨交替坐标搜索：双系统均提升、轮数/预算上限、与 confirm 联合方案重算一致。"""
    import confirm as confirm_mod
    from loadout import apply_astrolabe_plan_to_effects, build_astrolabe_space
    from stargod import build_stargod_space
    astro, effects, own_sg = _joint_test_data()
    trules = {"spirits": {"t2": _astro_test_spec("神平衡"), "e": _astro_test_spec("神平衡")}}
    stage = {"own_astrolabe": astro, "own_effects": effects, "own_stargod": own_sg}
    sg_space = build_stargod_space(own_sg)
    ast_space = build_astrolabe_space(astro)
    opt = solve_mod.optimize_joint_loadout(
        [(0, "t2")], trules, stage, [(4, "e")], max_rounds=1, battle_seed=1,
        stargod_space=sg_space, astrolabe_space=ast_space,
        stargod_max_steps=2, astrolabe_max_steps=2,
        stargod_eval_budget=300, astrolabe_eval_budget=300,
        joint_max_rounds=2, joint_eval_budget=500,
    )
    check("联合搜索: 交替搜索同时改进星神与星轨",
          bool(opt and opt["improved"] and opt["mode"] == "alternating"
               and opt["rounds"] >= 1 and opt["improvingRounds"] >= 1
               and opt["stargod_plan"]["audit"]["movedCount"] >= 1
               and opt["astrolabe_plan"]["audit"]["changedPets"] == ["t2"]),
          str(opt and {k: opt.get(k) for k in
                       ("rounds", "improvingRounds", "evaluations")}))
    base_res = Battle(trules, stage, [(0, "t2")], [(4, "e")], max_rounds=1, seed=1).score()
    check("联合搜索: 联合方案得分/伤害高于初始方案",
          opt["res"]["damage_dealt_a"] > base_res["damage_dealt_a"]
          and solve_mod.search_key(opt["res"]) > solve_mod.search_key(base_res),
          f"{opt['res']['damage_dealt_a']} vs {base_res['damage_dealt_a']}")
    check("联合搜索: 合计评估不超过联合预算",
          opt["evaluations"] <= 500, str(opt["evaluations"]))
    tight = solve_mod.optimize_joint_loadout(
        [(0, "t2")], trules, stage, [(4, "e")], max_rounds=1, battle_seed=1,
        stargod_space=sg_space, astrolabe_space=ast_space,
        joint_max_rounds=2, joint_eval_budget=1,
    )
    check("联合搜索: joint-eval-budget 严格限制合计评估数",
          bool(tight and tight["evaluations"] <= 1), str(tight and tight["evaluations"]))
    g_joint = solve_mod.EvalGuard(max_evals=1)
    guarded = solve_mod.optimize_joint_loadout(
        [(0, "t2")], trules, stage, [(4, "e")], max_rounds=1, battle_seed=1,
        stargod_space=sg_space, astrolabe_space=ast_space,
        joint_max_rounds=2, joint_eval_budget=500, guard=g_joint)
    check("联合搜索: 共享 EvalGuard 预算覆盖联合搜索并保留初始结果",
          bool(guarded and guarded["evaluations"] == 0 and guarded["rounds"] == 0
               and guarded.get("budgetExhausted") is True
               and g_joint.used == 1 and g_joint.exhausted is True
               and guarded["res"] == base_res),
          str(guarded and {k: guarded.get(k) for k in ("evaluations", "rounds", "budgetExhausted")}))

    # 用 confirm 的双方案入口重算，应复现联合搜索的最终结果
    sg_mapping, sg_audit = confirm_mod.apply_stargod_plan(
        sg_space, [(0, "t2")], opt["stargod_plan"]["plan"], label="联合星神")
    ast_mapping, ast_audit = confirm_mod.apply_astrolabe_plan(
        ast_space, [(0, "t2")], opt["astrolabe_plan"]["plan"], label="联合星轨")
    new_eff = apply_astrolabe_plan_to_effects(
        effects, astro, ast_space, opt["astrolabe_plan"]["plan"], sids={"t2"})
    confirm_res, _ = confirm_mod.evaluate(
        {"enemy": [{"cell": 4, "sid": "e"}]}, [(0, "t2")], {}, {}, trules, 1,
        stargods=sg_mapping, effects=new_eff, seed=1)
    check("联合搜索: confirm 同时应用星神+星轨方案重算结果一致",
          sg_audit["movedCount"] >= 1 and ast_audit["changedPets"] == ["t2"]
          and confirm_res["damage_dealt_a"] == opt["res"]["damage_dealt_a"]
          and confirm_res["score"] == opt["res"]["score"]
          and confirm_res["winner"] == opt["res"]["winner"],
          f"{confirm_res['score']} vs {opt['res']['score']}")

    # CLI：同时开启 --stargod-search 与 --astrolabe-search 时走交替联合搜索
    with tempfile.TemporaryDirectory() as td:
        sg_path = os.path.join(td, "stargods.json")
        ast_path = os.path.join(td, "astrolabe.json")
        eff_path = os.path.join(td, "effects.json")
        out = os.path.join(td, "joint.json")
        with open(sg_path, "w", encoding="utf-8") as f:
            json.dump({"318877": own_sg["t2"], "318792": own_sg["t3"]}, f, ensure_ascii=False)
        cli_astro = {sid: json.loads(json.dumps(astro["t2"])) for sid in ("318877", "318792")}
        cli_eff = {sid: json.loads(json.dumps(effects["t2"])) for sid in ("318877", "318792")}
        with open(ast_path, "w", encoding="utf-8") as f:
            json.dump(cli_astro, f, ensure_ascii=False)
        with open(eff_path, "w", encoding="utf-8") as f:
            json.dump(cli_eff, f, ensure_ascii=False)
        rc = solve_mod.main([
            "--own", "318877,318792", "--slots", "1", "--restarts", "0",
            "--max-rounds", "1", "--battle-seed", "1",
            "--stargod-file", sg_path, "--astrolabe-file", ast_path,
            "--effects-file", eff_path, "--stargod-search", "--astrolabe-search",
            "--joint-max-rounds", "1", "--joint-eval-budget", "200",
            "--out", out, "--quiet",
        ])
        d = json.load(open(out, encoding="utf-8"))
        res0 = d["results"][0] if d["results"] else {}
        check("联合搜索: CLI 双开关走交替模式并写入联合审计/双方案",
              rc == 0 and d["joint_search"]["enabled"] is True
              and d["joint_search"]["mode"] == "alternating"
              and d["profile"]["jointSearch"]["enabled"] is True
              and d["profile"]["jointSearch"]["topK"] == d["joint_search"]["topK"]
              and res0.get("joint_loadout") is not None
              and res0["joint_loadout"]["mode"] == "alternating"
              and res0["joint_loadout"]["evaluations"] <= 200
              and res0.get("stargod_search") is not None
              and res0.get("astrolabe_search") is not None,
              str(d.get("joint_search")))

    # confirm.py CLI 同时传入星神与星轨方案时联合重算并输出两份审计
    pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
    spec_line = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
    with tempfile.TemporaryDirectory() as td:
        own_path = os.path.join(td, "own.json")
        sg_path = os.path.join(td, "stargods.json")
        ast_path = os.path.join(td, "astrolabe.json")
        eff_path = os.path.join(td, "effects.json")
        sg_plan_path = os.path.join(td, "sg-plan.json")
        ast_plan_path = os.path.join(td, "ast-plan.json")
        out = os.path.join(td, "confirm.json")
        with open(own_path, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        sg_data = {sid: json.loads(json.dumps(own_sg["t2"])) for sid in sorted(pool)}
        cli_astro = {sid: json.loads(json.dumps(astro["t2"])) for sid in sorted(pool)}
        cli_eff = {sid: json.loads(json.dumps(effects["t2"])) for sid in sorted(pool)}
        with open(sg_path, "w", encoding="utf-8") as f:
            json.dump(sg_data, f, ensure_ascii=False)
        with open(ast_path, "w", encoding="utf-8") as f:
            json.dump(cli_astro, f, ensure_ascii=False)
        with open(eff_path, "w", encoding="utf-8") as f:
            json.dump(cli_eff, f, ensure_ascii=False)
        with open(sg_plan_path, "w", encoding="utf-8") as f:
            json.dump({"all": [[f"{sid}#0", f"{sid}#0"] for sid in sorted(pool)]}, f)
        with open(ast_plan_path, "w", encoding="utf-8") as f:
            json.dump({"all": {sid: ["2:1:70"] for sid in sorted(pool)}}, f,
                      ensure_ascii=False)
        rc2 = confirm_mod.main([
            "--stages", "wanhua1", "--own-file", own_path, "--lineup", spec_line,
            "--stargod-file", sg_path, "--stargod-plan-file", sg_plan_path,
            "--astrolabe-file", ast_path, "--effects-file", eff_path,
            "--astrolabe-plan-file", ast_plan_path, "--battle-seed", "1",
            "--out", out, "--quiet",
        ])
        cd = json.load(open(out, encoding="utf-8"))
        crow = cd["stages"][0]
        check("联合搜索: confirm 同时应用两份方案文件并输出双审计",
              rc2 in (0, 2, 3)
              and crow["stargod_plan"]["used"] is True
              and crow["astrolabe_plan"]["used"] is True
              and crow["astrolabe_plan"]["audit"]["changedCount"] == len(pool)
              and all(x["selected"] and x["selected"][0]["defineId"] == 70
                      for x in crow["astrolabe"])
              and cd["stargod_plan_file"] == os.path.abspath(sg_plan_path)
              and cd["astrolabe_plan_file"] == os.path.abspath(ast_plan_path),
              str(crow.get("astrolabe_plan", {}).get("audit", {}).get("changedCount")))

def test_summon_pair_search():
    """契约配对：候选池补入契约兽、站位自由，枚举/邻居/扰动/交叉都不丢配对。"""
    import random

    def spec(name, role="平衡"):
        return {"name": name, "attr": "神光", "role": role,
                "stats": {"life": 1000, "pa": 10, "pd": 0, "ma": 0, "md": 0, "speed": 1},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}

    pair = ("o", "c")
    rules = {"spirits": {sid: spec(sid) for sid in ("o", "c", "a", "b", "d", "e")}}
    check("契约配对: 候选池缺契约兽时自动补入且保留原池顺序",
          solve_mod.ensure_summon_pair_pool(["o", "a"], rules, pair) == ["o", "a", "c"], "")
    try:
        solve_mod.ensure_summon_pair_pool(["a"], rules, pair)
        raise AssertionError("召唤师不在候选池应报错")
    except SystemExit as exc:
        check("契约配对: 召唤师不在候选池直接拒绝", "召唤师" in str(exc), str(exc))
    try:
        solve_mod.parse_summon_pair("o:o")
        raise AssertionError("同 sid 配对应报错")
    except SystemExit as exc:
        check("契约配对: 相同 sid 配对直接拒绝", "--summon-pair" in str(exc), str(exc))

    pool = ["o", "c", "a", "b", "d", "e"]
    stage = {"constraints": {"own_slots": 4, "max_soul_masters": 1},
             "own_pool": pool}
    configs = solve_mod.make_configs(rules, stage, pool=pool, slots=4, summon_pair=pair)
    check("契约配对: 枚举配置固定包含召唤师与契约兽，其余从普通池组合",
          len(configs) == 6 and all(set(c["sids"]) >= set(pair) and len(c["sids"]) == 4
                                    for c in configs),
          str([c["sids"] for c in configs]))

    rng = random.Random(3)
    st = solve_mod.random_feasible_state(pool, 4, rules, 1, rng, summon_pair=pair)
    check("契约配对: 随机起点包含双方且站位不固定",
          set(dict(st).values()) >= set(pair) and len(st) == 4
          and len({c for c, _ in st}) == 4, str(st))
    check("契约配对: 任意站位包含双方即通过 with_pair_lock",
          solve_mod.with_pair_lock(((0, "c"), (8, "o")), pair) is not None, "")
    check("契约配对: 缺少任一一方被 with_pair_lock 拒绝",
          solve_mod.with_pair_lock(((1, "c"), (2, "a")), pair) is None, "")
    for nb in solve_mod.neighbours(st, summon_pair=pair):
        if solve_mod.with_pair_lock(nb, pair) is None:
            raise AssertionError(f"邻居破坏契约配对：{nb}")
    for nb in solve_mod.pool_neighbours(st, pool, rules, 1, summon_pair=pair):
        if solve_mod.with_pair_lock(nb, pair) is None:
            raise AssertionError(f"池邻居破坏契约配对：{nb}")
    check("契约配对: 换位/换人邻居保持 pair", True, "")
    for _ in range(10):
        st = solve_mod.perturb_state(st, pool, rules, 1, rng, moves=2, summon_pair=pair)
        if solve_mod.with_pair_lock(st, pair) is None:
            raise AssertionError(f"扰动破坏契约配对：{st}")
    check("契约配对: 扰动保持 pair", True, "")
    st2 = solve_mod.random_feasible_state(pool, 4, rules, 1, rng, summon_pair=pair)
    child = solve_mod.crossover_states(st, st2, rules, 1, rng, summon_pair=pair)
    check("契约配对: 交叉保持 pair 且每个 sid 不重复",
          solve_mod.with_pair_lock(child, pair) is not None
          and len({s for _, s in child}) == 4, str(child))

    # CLI：真实模型配对，契约兽不在 --own 池中也会被补入；输出记录 summon_pair 且锁定站位
    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "pair-stage.json")
        out = os.path.join(td, "pair-solve.json")
        with open(stage_path, "w", encoding="utf-8") as f:
            json.dump({
                "id": "pair-test",
                "enemy": [{"cell": 0, "sid": "319314"}],
                "enemy_panel": {"319314": {"life": 1, "pa": 1, "pd": 0, "ma": 0, "md": 0, "speed": 1}},
                "constraints": {"own_slots": 1, "max_soul_masters": 99},
                "own_pool": ["319497"],
            }, f, ensure_ascii=False)
        rc = solve_mod.main([
            "--stage-file", stage_path, "--own", "319497", "--slots", "2",
            "--summon-pair", "319497:319314", "--restarts", "0",
            "--max-rounds", "1", "--battle-seed", "1", "--out", out, "--quiet",
        ])
        d = json.load(open(out, encoding="utf-8"))
        state0 = d["results"][0]["state"] if d.get("results") else []
        cell_of = {int(c): str(s) for c, s in state0}
        check("契约配对: CLI 自动补入契约兽且双方上阵、站位自由",
              rc == 0 and d.get("summon_pair") == {
                  "owner": "319497", "contract": "319314", "placement": "free"}
              and set(cell_of.values()) == {"319497", "319314"}
              and len(cell_of) == 2
              and "319314" in d.get("pool", []),
              str(d.get("summon_pair")))


def main() -> int:
    test_stargod_search()
    test_summon_pair_search()
    test_astrolabe_search()
    test_confirm_astrolabe_plan()
    test_joint_loadout_search()
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
