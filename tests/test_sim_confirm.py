#!/usr/bin/env python3
"""sim 确认门禁与统计回归：`python3 tests/test_sim_confirm.py`。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile

from sim_test_common import _astro_test_data, check, finish

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim"))
import solve as solve_mod  # noqa: E402

# 离线夹具测试使用合成候选池，不读取账号真实拥有清单；建模门禁本身由 tests/test_owned_model_gate.py 验证
solve_mod.enforce_for_simulation = lambda *a, **k: {"complete": True, "skipped": "offline_fixture"}
try:
    import confirm as _confirm_gate_patch  # noqa: E402
    _confirm_gate_patch.enforce_for_simulation = lambda *a, **k: {"complete": True, "skipped": "offline_fixture"}
except Exception:
    pass
from engine import Battle, load_rules, load_stage  # noqa: E402


def test_wanghua_heart_elite_rules():
    """万化唯心规则：精英横排首位1800%合计、心象累计/3点触发、标记精灵连携、第4大回合前结束。"""
    rules = load_rules()
    stage = {
        "modes": ["精英狩猎", "心象"],
        "enemy_panel": {"7588": {"life": 1000000, "speed": 400, "pa": 1250000,
                                  "ma": 1250000, "pd": 450000, "md": 450000}},
        "enemy_flags": {"7588": {"精英": 1}, "7213": {"标记": 1}},
    }
    own = [(0, "317791"), (2, "317791"), (3, "317791"),
           (5, "317791"), (6, "317791"), (8, "317791")]
    enemy = [(0, "7588")]
    # 1) 精英 400 速度先手：只打每排首位(2/5/8)，合计1800%均摊600%，非前排不掉血
    b = Battle(rules, stage, own, enemy, max_rounds=30)
    for u in b.by_side["A"]:
        u.st["speed"] = 1
        u.st["life"] = 5000000; u.hp = 5000000
        u.st["pd"] = 100000000; u.st["md"] = 100000000
    elite0 = b.by_side["B"][0]
    elite0.st["speed"] = 400
    elite0.st["life"] = 1e12; elite0.hp = 1e12
    res = b.run()
    assert res["rounds"] == 3, res  # 万化唯心最多3大回合
    assert res.get("survive_a") is not None and "heart" in res
    assert res["winner"] == "A" and res["survive_a"] == res["alive_a"]  # 存活满3大回合即通关成功
    assert any("精英狩猎" in ln for ln in b.logs), "精英特殊攻击未触发"
    # 非前排未受精英伤害（只检查精英首回合日志，己方自己出手的日志不算）
    elite_logs = [ln for ln in b.logs if ln.startswith("R1 星光入怀")]
    assert any("精英狩猎" in ln for ln in elite_logs)
    assert not any("[A0" in ln or "[A3" in ln or "[A6" in ln for ln in elite_logs), elite_logs[:5]

    # 2) 心象：2点 + 受非克制攻击 +1 → 满3点触发横排首位灵盾与随机1只连携/回气
    b2 = Battle(rules, {**stage, "enemy_panel": {}}, [(8, "317791")], [(0, "7588")], max_rounds=1)
    b2.heart = 2
    att, dfd = b2.by_side["A"][0], b2.by_side["B"][0]
    att.attr = "神无极"
    dfd.attr = "神火"
    sh0 = dfd.shield
    b2._hit(att, dfd, {"use": "pa", "mult": 2.0}, "normal")
    assert dfd.shield >= sh0 + dfd.max_hp, (sh0, dfd.shield, dfd.max_hp)
    assert dfd.flags.get("回气储备", 0) == 1
    assert dfd.used.get("_links", 0) == 1
    assert b2.heart == 0

    # 3) 标记精灵出手后令精英获得1次连携（同回合只触发1次），精英立刻连携出手
    b3 = Battle(rules, {**stage, "enemy_panel": {}}, [(8, "317791")], [(4, "7213"), (0, "7588")], max_rounds=1)
    marked = [u for u in b3.by_side["B"] if u.sid == "7213"][0]
    elite = [u for u in b3.by_side["B"] if u.sid == "7588"][0]
    marked.st["life"] = 50000000; marked.hp = 50000000
    elite.st["life"] = 50000000; elite.hp = 50000000
    b3.round = 1
    b3._take_turn(marked)
    assert b3.link_gained["B"] >= 1
    assert b3.act_count["B"] == 2, b3.act_count  # 标记精灵 + 精英被连携
    assert any("获得[连携]" in ln for ln in b3.logs)

    # 4) 7关完整关卡文件可加载并可跑完3大回合（只验证规则/数据结构，不构成通关确认）
    own_test = [(0, "318877"), (1, "318792"), (2, "316429"), (4, "316740"),
                (5, "318875"), (7, "316481"), (8, "317791")]
    for i in range(1, 8):
        st = load_stage(f"wanhua{i}")
        assert len(st["enemy"]) == 8, (i, st["enemy"])
        assert st["enemy_flags"]["7588"]["精英"] == 1
        assert st["rule"]["max_rounds"] == 3 and st["rule"]["pass_survive_num"] == 48
        enemy = [(e["cell"], e["sid"]) for e in st["enemy"]]
        b4 = Battle(rules, st, own_test, enemy, max_rounds=30)
        r4 = b4.run()
        assert 1 <= r4["rounds"] <= 3, r4
        assert r4["winner"] in ("A", "B", "draw")
        assert r4["survive_a"] == r4["alive_a"]

    # 5) 同一侧多个英雄光环只生效一次（第2关同时存在大天使6853/光明王6833，不应叠加两次团队属性）
    hero_stage = {
        "enemy_panel": {"7588": {"life": 100000000, "speed": 400, "pa": 1250000,
                                  "ma": 1250000, "pd": 450000, "md": 450000}},
        "enemy_flags": {"7588": {"精英": 1}},
    }
    b5 = Battle(rules, hero_stage, [(8, "317791")], [(0, "7588"), (1, "6853"), (2, "6833")], max_rounds=1)
    b5.run()
    elite_after = [u for u in b5.by_side["B"] if u.sid == "7588"][0]
    assert abs(elite_after.st["life"] - 100050000) < 1, elite_after.st["life"]  # 只加一次 +50000
    assert sum(1 for m in elite_after.mods if m[0] == "dealt" and abs(m[1] - 0.25) < 1e-6) == 1
    assert sum(1 for m in elite_after.mods if m[0] == "taken" and abs(m[1] + 0.20) < 1e-6) == 1

def test_confirm_gate_helpers():
    """本地确认门禁：候选池来源、布阵校验、面板缺口识别与结构化结果。"""
    import confirm as confirm_mod

    rules = load_rules()
    stage = load_stage("wanhua1")
    discovered = confirm_mod.discover_stages(None)
    check("confirm: 自动发现关卡并按数字顺序排列", discovered[:2] == ["wanhua1", "wanhua2"], str(discovered))
    pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
    spec = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
    lineup = confirm_mod.parse_lineup(spec)
    check("confirm: 合法布阵通过校验", confirm_mod.validate_lineup(stage, lineup, pool, rules) == [])
    bad = [(0, "999999")] + lineup[1:]
    errs = confirm_mod.validate_lineup(stage, bad, pool, rules)
    check("confirm: 拒绝不在扫描候选池/无模型的精灵",
          any("不在账号扫描候选池" in e for e in errs) and any("没有规则模型" in e for e in errs), str(errs))
    gaps = confirm_mod.missing_panel_fields(
        lineup, {"318877": {k: 1 for k in ("life", "pa", "pd", "ma", "md", "speed")}})
    check("confirm: 识别缺失实际面板的精灵", "318877" not in gaps and "317791" in gaps, str(gaps))
    rule_gaps = confirm_mod.unmodeled_rule_gaps({
        "s1": {"rule": {"unmodeled_effects": [{"text": "神平衡职业双攻和双防大幅提升"}]}},
        "s2": {"rule": {"unmodeled_effects": []}},
    })
    check("confirm: 未建模官方规则列入 rule_gaps 并阻断 confirmed",
          list(rule_gaps) == ["s1"] and confirm_mod.unmodeled_rule_gaps({"s2": {"rule": {}}}) == {},
          str(rule_gaps))
    with tempfile.TemporaryDirectory() as td:
        own = os.path.join(td, "own.json")
        out = os.path.join(td, "confirm.json")
        with open(own, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        rc = confirm_mod.main(["--stages", "wanhua1", "--own-file", own, "--lineup", spec,
                               "--out", out, "--quiet"])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 模拟未过门槛时返回失败退出码并写出结构化结果",
              rc == 2 and data["verdict"] == "failed" and data["clears_threshold"] is False
              and data["total_survive_a"] < data["threshold"], str(data))
        check("confirm: 未提供星神方案时保持原行为",
              data["stargod_plan_file"] is None
              and data["stages"][0].get("stargod_plan") is None, str(data.get("stargod_plan_file")))

def test_stargod_sim():
    """星神模拟：官方等级表；己方属性在面板不重复加；概率/开局气势接入；敌方按官方推荐拉满。"""
    from stargod import star_god_effects, star_god_flags, star_god_start_rage, start_rage_of_entry
    check("星神: 气吞山河 官方1级+25 / 8级+80",
          start_rage_of_entry({"name": "气吞山河", "level": 1}) == 25
          and start_rage_of_entry({"name": "气吞山河", "level": 8}) == 80, "")
    check("星神: 气贯星河 官方1级+30 / 8级+80 封顶",
          start_rage_of_entry({"name": "气贯星河", "level": 1}) == 30
          and start_rage_of_entry({"name": "气贯星河", "level": 8}) == 80, "")
    check("星神: 未知/无属性星神不臆造效果",
          star_god_start_rage([{"name": "诛敌不息", "level": 8}]) == 0, "")
    check("星神: flag 输出 8 级开局气势 +80",
          star_god_flags([{"name": "气吞山河", "level": 8}]) == {"开局势能": 80}, "")
    eff = star_god_effects([
        {"name": "人品大帝", "level": 8}, {"name": "斗破苍穹", "level": 8},
        {"name": "天神霸体", "level": 8}, {"name": "圣战魂", "level": 8},
    ])
    check("星神: 概率属性与属性率按官方表输出",
          eff["chance"] == {"crit_rate": 0.42, "pierce_rate": 0.64, "block_rate": 0.6}
          and eff["rates"] == {"pa": 0.13}, str(eff))
    from stargod import lineup_stargod_config, stargod_config
    cfg = stargod_config([{"index": 3, "defineId": 51, "name": "气吞山河", "level": 8, "quality": 5,
                           "changeable": False}, {"index": 0, "defineId": 87, "name": "诛敌不息", "level": 8}])
    check("星神配置输出: 含槽位/名称/等级/已模拟效果",
          cfg[0]["slot"] == 3 and cfg[0]["name"] == "气吞山河" and cfg[0]["level"] == 8
          and cfg[0]["modeled"] == ["开局势能+80"]
          and cfg[1]["modeled"] == [], str(cfg))
    lu = lineup_stargod_config([(4, "t1"), (0, "t2")], {"t1": [{"index": 0, "name": "气吞山河", "level": 8}]})
    check("星神配置输出: 按布阵列每只精灵并保留未配置精灵空槽",
          [x["sid"] for x in lu] == ["t2", "t1"] and lu[0]["slots"] == [] and len(lu[1]["slots"]) == 1, str(lu))

    def spec(role):
        return {"name": "测试" + role, "attr": "神无极", "role": role,
                "stats": {"life": 100000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}
    tiny = {"spirits": {"t1": spec("神平衡"), "t2": spec("神攻"), "e": spec("神平衡")}}
    enemy = [(4, "e")]
    # 同为神平衡：带气吞山河 → 第 1 回合 100 气势，可超杀
    b = Battle(tiny, {"own_stargod": {"t1": [{"name": "气吞山河", "level": 8}]}},
               [(0, "t1")], enemy, max_rounds=1)
    u = [x for x in b.units if x.sid == "t1"][0]
    check("星神: 面板不被重复叠属性", abs(u.max_hp - 100000) < 1, str(u.max_hp))
    b.round = 1
    b._take_turn(u)
    check("星神: 神平衡带气吞山河第1回合超杀",
          any(" x2 " in l for l in b.logs) and not any(" x1 " in l for l in b.logs), str(b.logs))
    # 神攻超杀门槛同为 100 气势（150 是神攻气势上限），130 气势第 1 回合可超杀
    b = Battle(tiny, {"own_stargod": {"t2": [{"name": "气吞山河", "level": 8}]}},
               [(0, "t2")], enemy, max_rounds=1)
    u = [x for x in b.units if x.sid == "t2"][0]
    b.round = 1
    b._take_turn(u)
    check("星神: 神攻带气吞山河第1回合超杀（130>=100）",
          any(" x2 " in l for l in b.logs) and not any(" x1 " in l for l in b.logs), str(b.logs))
    # 不带星神 → 第 1 回合普攻
    b = Battle(tiny, {}, [(0, "t1")], enemy, max_rounds=1)
    u = [x for x in b.units if x.sid == "t1"][0]
    b.round = 1
    b._take_turn(u)
    check("星神: 无星神第1回合普攻", any(" x1 " in l for l in b.logs), str(b.logs))

    # 己方星神概率与 effects.chance 相加，不覆盖；己方属性仍不重复叠面板
    b = Battle(tiny, {
        "own_stargod": {"t1": [{"name": "人品大帝", "level": 8}, {"name": "命魂", "level": 8}]},
        "own_effects": {"t1": {"chance": {"crit_rate": 0.05}}},
    }, [(0, "t1")], enemy, max_rounds=1)
    u = [x for x in b.units if x.sid == "t1"][0]
    check("星神: 己方概率与既有 chance 相加、属性不重复叠",
          abs(u.chance.get("crit_rate", 0) - 0.47) < 1e-9
          and abs(u.max_hp - 100000) < 1 and abs(u.st["pa"] - 1000) < 1,
          f"{u.chance} {u.max_hp} {u.st['pa']}")

    # 敌方：只采用关卡面板字段，不按官方推荐/满配叠加任何隐藏属性率
    def badge_spec():
        return {"name": "[灵初]煌耀璨金·龙尊", "attr": "神无极", "role": "神平衡",
                "stats": {"life": 100000, "pa": 1000, "pd": 1000, "ma": 1000, "md": 1000, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}
    erules = {"spirits": {"e": badge_spec()}}
    estage = {
        "enemy_stargod_mode": "official_max",  # 旧字段应被忽略
        "enemy_panel": {"e": {"life": 150000, "speed": 20, "pa": 120000}},
        "enemy_inference": {"units": {"e": {
            "status": "battle_log_inferred", "source": "battle_log",
            "fields": {"life": {"method": "server_maxHp_battle_start_inverse"},
                       "pa": {"method": "damage_inversion_median", "samples": 3}},
            "unmodeled": ["speed: 服务端战报无速度字段"],
        }}},
    }
    b = Battle(erules, estage, [], [(4, "e")], max_rounds=1)
    e = [x for x in b.units if x.sid == "e"][0]
    check("敌方面板: 已采集/日志推断字段直接生效且无隐藏属性率补齐",
          abs(e.st["life"] - 150000) < 1 and abs(e.st["speed"] - 20) < 1
          and abs(e.st["pa"] - 120000) < 1 and abs(e.st["pd"] - 1000) < 1,
          str(e.st))
    check("敌方面板: 不生成官方推荐配置/概率属性",
          not e.chance and not e.flags and not hasattr(e, "officialId"),
          f"{e.chance} {e.flags}")
    from enemy_build import enemy_build_config
    audit = enemy_build_config(estage, [(4, "e")], erules)[0]
    check("敌方审计: enemy_build 记录采用字段与未建模缺口",
          audit["status"] == "battle_log_inferred"
          and [x["field"] for x in audit["adopted"]] == ["life", "pa", "speed"]
          and "speed: 服务端战报无速度字段" in audit["unmodeled"]
          and "officialId" not in audit and "star_gods" not in audit,
          str(audit))
    b_off = Battle(erules, {"enemy_panel": {"e": {"life": 150000}}}, [], [(4, "e")], max_rounds=1)
    e_off = [x for x in b_off.units if x.sid == "e"][0]
    check("敌方面板: 未提供字段保留模型基础值且不触发假设",
          abs(e_off.st["pa"] - 1000) < 1 and abs(e_off.st["life"] - 150000) < 1
          and not e_off.chance, str(e_off.st))

    # 关卡通灵技条件加成：stats_add 支持按属性字典，只加己阵对应属性
    srules = load_rules()
    soul_stage = {"rule": {"soul_skills_sids": ["318792"],
                           "stats_add": {"pa": 400000, "ma": 400000, "pd": 200000, "md": 200000}}}
    sb = Battle(srules, soul_stage, [(0, "318792")], [], max_rounds=1)
    su = [x for x in sb.units if x.side == "A"][0]
    before = dict(su.st)
    sb._apply_stage_rule()
    check("关卡通灵技条件加成: 字典 stats_add 只加指定属性",
          abs(su.st["pa"] - before["pa"] - 400000) < 1 and abs(su.st["ma"] - before["ma"] - 400000) < 1
          and abs(su.st["pd"] - before["pd"] - 200000) < 1 and abs(su.st["md"] - before["md"] - 200000) < 1
          and abs(su.st["life"] - before["life"]) < 1, str(su.st))

    # 其他养成：面板之外的元魂增伤/减伤只进 mods，不改六维；未提供的 sid 不生效
    b = Battle(tiny, {"own_effects": {"t1": {"mods": [["dealt", 0.05], ["taken", -0.05]]}}},
               [(0, "t1"), (1, "t2")], enemy, max_rounds=1)
    u1 = [x for x in b.units if x.sid == "t1"][0]
    u2 = [x for x in b.units if x.sid == "t2"][0]
    check("其他养成: 元魂增减伤只进 mods、不叠六维",
          abs(u1.mod_sum("dealt", 1) - 0.05) < 1e-9
          and abs(u1.mod_sum("taken", 1) + 0.05) < 1e-9
          and abs(u1.max_hp - 100000) < 1 and abs(u1.st["pa"] - 1000) < 1,
          f"{u1.mod_sum('dealt', 1)} {u1.mod_sum('taken', 1)} hp={u1.max_hp} pa={u1.st['pa']}")
    check("其他养成: 面板未列出精灵不继承他人效果",
          u2.mod_sum("dealt", 1) == 0 and u2.max_hp == 100000, str(u2.mods))

def test_confirm_stargod_plan():
    """confirm 星神方案：按方案重算、槽位覆盖校验、非法副本拒绝、solve 输出读取与 CLI 集成。"""
    import confirm as confirm_mod
    from stargod import build_stargod_space

    def spec(role):
        return {"name": "测试" + role, "attr": "神无极", "role": role,
                "stats": {"life": 100000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}

    trules = {"spirits": {"t2": spec("神平衡"), "e": spec("神平衡")}}
    lineup = [(0, "t2")]
    tstage = {"enemy": [{"cell": 4, "sid": "e"}]}
    own = {
        "t2": [{"index": 0, "defineId": 1, "name": "命魂", "level": 8,
                "changeable": False, "starGodType": 5}],
        "t3": [{"index": 0, "defineId": 2, "name": "气吞山河", "level": 8,
                "changeable": False, "starGodType": 4}],
    }
    space = build_stargod_space(own)
    plan = (("t2#0", "t3#0"),)
    mapping, audit = confirm_mod.apply_stargod_plan(space, lineup, plan, label="测试方案")
    check("confirm 星神方案: 应用方案并输出移动审计",
          audit["movedCount"] == 1 and audit["slots"][0]["name"] == "气吞山河"
          and audit["slots"][0]["sourceSid"] == "t3", str(audit))
    res_plan, _ = confirm_mod.evaluate(tstage, lineup, {}, {}, trules, 1, stargods=mapping)
    res_orig, _ = confirm_mod.evaluate(tstage, lineup, {}, {}, trules, 1, stargods=own)
    check("confirm 星神方案: 按方案重算开局气势并影响战斗结果",
          res_plan["damage_dealt_a"] > res_orig["damage_dealt_a"],
          f"{res_plan['damage_dealt_a']} vs {res_orig['damage_dealt_a']}")

    # 非法：副本重复分配（同精灵两个槽位用同一副本）
    own2 = {
        "t2": [
            {"index": 0, "defineId": 1, "name": "命魂", "level": 8,
             "changeable": False, "starGodType": 5},
            {"index": 2, "defineId": 4, "name": "泰坦之躯", "level": 8,
             "changeable": False, "starGodType": 14},
        ],
        "t3": [{"index": 0, "defineId": 2, "name": "气吞山河", "level": 8,
                "changeable": False, "starGodType": 4}],
    }
    space2 = build_stargod_space(own2)
    bad_dup = (("t2#0", "t3#0"), ("t2#2", "t3#0"))
    raised = ""
    try:
        confirm_mod.apply_stargod_plan(space2, lineup, bad_dup, label="重复副本")
    except SystemExit as e:
        raised = str(e)
    check("confirm 星神方案: 拒绝副本重复分配", "不合法" in raised, raised)
    raised = ""
    try:
        confirm_mod.apply_stargod_plan(space2, lineup, (("t2#0", "t2#0"),), label="缺槽位")
    except SystemExit as e:
        raised = str(e)
    check("confirm 星神方案: 拒绝与布阵槽位不匹配的方案", "不匹配" in raised and "t2#2" in raised, raised)

    # 方案文件格式：solve 输出（按带方案 results 索引取值）与按关卡/all 映射
    with tempfile.TemporaryDirectory() as td:
        solve_out = os.path.join(td, "solve.json")
        with open(solve_out, "w", encoding="utf-8") as f:
            json.dump({"results": [
                {"stargod_search": None},
                {"stargod_search": {"plan": [["t2#2", "t2#2"], ["t2#0", "t2#0"]]}},
                {"stargod_search": {"plan": [["t2#0", "t3#0"], ["t2#2", "t2#2"]]}},
            ]}, f)
        p1 = confirm_mod.load_stargod_plan_file(solve_out, ["wanhua1"], result_index=1)
        p0 = confirm_mod.load_stargod_plan_file(solve_out, ["wanhua1"], result_index=0)
        check("confirm 星神方案: 读取 solve 输出并按带方案索引选择",
              p0["all"] == (("t2#0", "t2#0"), ("t2#2", "t2#2"))
              and p1["all"] == (("t2#0", "t3#0"), ("t2#2", "t2#2")),
              f"{p0} / {p1}")
        map_file = os.path.join(td, "plans.json")
        with open(map_file, "w", encoding="utf-8") as f:
            json.dump({"all": [["t2#0", "t3#0"], ["t2#2", "t2#2"]]}, f)
        pm = confirm_mod.load_stargod_plan_file(map_file, ["wanhua1"])
        check("confirm 星神方案: 解析 all/关卡映射格式",
              confirm_mod.resolve_stargod_plan(pm, "wanhua1")[0][1] == "t3#0", str(pm))

    # CLI 集成：真实关卡 wanhua1，用合成星神槽位跑方案确认
    pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
    spec_line = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
    with tempfile.TemporaryDirectory() as td:
        own_path = os.path.join(td, "own.json")
        sg_path = os.path.join(td, "stargods.json")
        plan_path = os.path.join(td, "plan.json")
        out = os.path.join(td, "confirm.json")
        with open(own_path, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        sg_data = {
            sid: [{"index": 0, "defineId": 1, "name": "命魂", "level": 8,
                   "changeable": False, "starGodType": 5}]
            for sid in sorted(pool)
        }
        with open(sg_path, "w", encoding="utf-8") as f:
            json.dump(sg_data, f)
        plan_data = [[f"{sid}#0", f"{sid}#0"] for sid in sorted(pool)]
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump({"all": plan_data}, f)
        rc = confirm_mod.main([
            "--stages", "wanhua1", "--own-file", own_path, "--lineup", spec_line,
            "--stargod-file", sg_path, "--stargod-plan-file", plan_path,
            "--battle-seed", "123", "--out", out, "--quiet",
        ])
        data = json.load(open(out, encoding="utf-8"))
        row = data["stages"][0]
        check("confirm 星神方案: CLI 按方案重算并输出审计/最终星神配置",
              rc in (2, 3, 0) and row["stargod_plan"]["used"] is True
              and row["stargod_plan"]["audit"]["movedCount"] == 0
              and len(row["star_gods"]) == len(pool)
              and all(x["slots"] for x in row["star_gods"])
              and data["stargod_plan_file"] == os.path.abspath(plan_path),
              str(row.get("stargod_plan")))
        # 缺少 --stargod-file 时拒绝应用方案
        raised = ""
        try:
            confirm_mod.main([
                "--stages", "wanhua1", "--own-file", own_path, "--lineup", spec_line,
                "--stargod-plan-file", plan_path, "--quiet",
            ])
        except SystemExit as e:
            raised = str(e)
        check("confirm 星神方案: 缺原始星神文件时拒绝应用方案",
              "--stargod-file" in raised, raised)

def test_loadout_and_chance_stats():
    """星轨/元魂等阶：概率属性只挂 chance 不改六维；100% 暴击与显式必暴可复现；配置输出可复现。"""
    from loadout import astrolabe_config, lineup_astrolabe_config, lineup_yuanhun_config, yuanhun_config
    astro = {
        "raw": "0:1|1:1#70:1:1|1:1#94:1:1|298:0:0",
        "breakthrough": False, "twinkleCount": 2,
        "selected": [
            {"defineId": 70, "name": "星运·暴击Ⅱ", "exclusive": False,
             "basicBuff": "全属性率+0.02", "twinkleBuff": "暴击率+45%",
             "twinkleProps": "暴击率+0.45", "chance": {"crit_rate": 0.45},
             "modeled": ["暴击率+45%"], "unmodeled": []},
            {"defineId": 94, "name": "星运·生命Ⅰ", "exclusive": False,
             "basicBuff": "全属性率+0.02", "twinkleBuff": "生命+20%",
             "twinkleProps": "生命率+0.2", "chance": {},
             "modeled": [], "unmodeled": []},
        ],
        "chance": {"crit_rate": 0.45},
    }
    ac = astrolabe_config(astro)
    check("星轨配置输出: 保留选中星迹/突破状态/概率属性",
          len(ac["selected"]) == 2 and ac["selected"][0]["defineId"] == 70
          and ac["selected"][0]["modeled"] == ["暴击率+45%"]
          and ac["selected"][0]["unmodeled"] == []
          and ac["breakthrough"] is False and ac["chance"] == {"crit_rate": 0.45}, str(ac))
    lac = lineup_astrolabe_config([(4, "t1"), (0, "t2")], {"t1": astro})
    check("星轨配置输出: 按布阵列每只精灵并保留未配置精灵空配置",
          [x["sid"] for x in lac] == ["t2", "t1"]
          and lac[0]["selected"] == [] and lac[0]["chance"] == {}
          and len(lac[1]["selected"]) == 2, str(lac))
    yh = {
        "slots": [
            {"jobId": 611, "jobName": "神攻·夯实基础", "jobLevel": 5,
             "levelName": "5级神攻·夯实基础", "effectDesc": "超物攻、超魔攻+32400，生命+43200",
             "chance": {}, "modeled": [], "unmodeled": []},
            {"jobId": 612, "jobName": "神攻·锤炼技巧", "jobLevel": 5,
             "levelName": "5级神攻·锤炼技巧",
             "effectDesc": "暴击率+15%，防暴率、命中率、闪避率、破击率、格挡率+20%",
             "chance": {"crit_rate": 0.15, "anti_crit_rate": 0.2, "hit_rate": 0.2,
                        "dodge_rate": 0.2, "pierce_rate": 0.2, "block_rate": 0.2},
             "modeled": ["暴击率+15%"], "unmodeled": ["抵抗之力+76"]},
        ],
        "chance": {"crit_rate": 0.15, "anti_crit_rate": 0.2, "hit_rate": 0.2,
                   "dodge_rate": 0.2, "pierce_rate": 0.2, "block_rate": 0.2},
    }
    yc = yuanhun_config(yh)
    check("元魂等阶配置输出: 槽位职业/等阶/概率属性与未建模项",
          len(yc["slots"]) == 2 and yc["slots"][1]["jobLevel"] == 5
          and yc["slots"][1]["chance"]["crit_rate"] == 0.15
          and yc["slots"][1]["unmodeled"] == ["抵抗之力+76"]
          and yc["chance"]["block_rate"] == 0.2, str(yc))
    lyc = lineup_yuanhun_config([(0, "t1")], {"t1": yh})
    check("元魂等阶配置输出: 按布阵列输出", len(lyc[0]["slots"]) == 2, str(lyc))

    def spec(role):
        return {"name": "测试" + role, "attr": "神无极", "role": role,
                "stats": {"life": 100000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}
    tiny = {"spirits": {"t1": spec("神平衡"), "e": spec("神平衡")}}

    def enemy_hp_after_first_turn(crit_rate):
        eff = {"t1": {"mods": [], "chance": {"crit_rate": crit_rate, "hit_rate": 0.2}}}
        b = Battle(tiny, {"own_effects": eff}, [(0, "t1")], [(4, "e")], max_rounds=1)
        u = [x for x in b.units if x.sid == "t1"][0]
        e = [x for x in b.units if x.sid == "e"][0]
        b.round = 1
        b._take_turn(u)
        return u, e.hp

    u0, hp0 = enemy_hp_after_first_turn(0.0)
    u1, hp1 = enemy_hp_after_first_turn(1.0)
    check("星轨/元魂概率属性: 挂到单位 chance，不改六维面板",
          u0.chance == {"crit_rate": 0.0, "hit_rate": 0.2}
          and abs(u0.max_hp - 100000) < 1 and abs(u0.st["pa"] - 1000) < 1,
          f"{u0.chance} hp={u0.max_hp} pa={u0.st['pa']}")
    check("星轨/元魂概率属性: 100%暴击按2倍结算（种子概率掷骰路径）",
          abs((100000 - hp0) - 1050) < 1 and abs((100000 - hp1) - 2100) < 1,
          f"hp0={hp0} hp1={hp1}")

def test_seeded_chance_rolls():
    """概率属性按固定种子掷骰：可复现、防暴/命中/破击抵扣、必暴不受防暴影响。"""
    def spec(role):
        return {"name": "测试" + role, "attr": "神无极", "role": role,
                "stats": {"life": 100000000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}
    tiny = {"spirits": {"t1": spec("神平衡"), "e": spec("神平衡")}}

    def battle(att_chance=None, def_chance=None, seed=1):
        eff = {"t1": {"chance": att_chance or {}}}
        b = Battle(tiny, {"own_effects": eff}, [(0, "t1")], [(4, "e")],
                   max_rounds=1, seed=seed)
        u, e = b.by_side["A"][0], b.by_side["B"][0]
        e.chance.update(def_chance or {})
        b.round = 1
        return b, u, e

    def single_hit(att_chance=None, def_chance=None, seed=1, turns=1):
        b, u, e = battle(att_chance, def_chance, seed)
        hp0 = e.hp
        for _ in range(turns):
            b._hit(u, e, {"use": "pa", "mult": 1.0}, "normal")
        return b, hp0 - e.hp, e.hp

    # 同种子可复现；不同种子产生不同掷骰序列
    b1, loss1, _ = single_hit({"crit_rate": 0.5}, seed=1, turns=20)
    b2, loss2, _ = single_hit({"crit_rate": 0.5}, seed=1, turns=20)
    b3, loss3, _ = single_hit({"crit_rate": 0.5}, seed=2, turns=20)
    check("种子概率: 同种子同输入结果与日志完全一致",
          b1.chance_rolls == b2.chance_rolls and loss1 == loss2 and b1.logs == b2.logs
          and b1.chance_rolls["crit"][0] == 20,
          f"{b1.chance_rolls} {loss1} vs {loss2}")
    check("种子概率: 不同种子可产生不同暴击序列",
          (b1.chance_rolls["crit"], loss1) != (b3.chance_rolls["crit"], loss3),
          f"seed1={b1.chance_rolls['crit']},{loss1} seed2={b3.chance_rolls['crit']},{loss3}")
    losses = {single_hit({"crit_rate": 0.5}, seed=s, turns=12)[1] for s in range(1, 8)}
    check("种子概率: 多次固定种子抽样同时出现暴击与未暴击", len(losses) >= 2, str(sorted(losses)))

    # 暴击率-防暴率抵扣、100% 暴击按 2 倍结算、显式必暴不受防暴率影响
    _, loss_crit, _ = single_hit({"crit_rate": 1.0})
    _, loss_blocked_crit, _ = single_hit({"crit_rate": 1.0}, {"anti_crit_rate": 1.0})
    check("种子概率: 100%暴击按2倍、防暴率等额抵扣",
          abs(loss_crit - 2100) < 1 and abs(loss_blocked_crit - 1050) < 1,
          f"crit={loss_crit} anti={loss_blocked_crit}")
    b, u, e = battle({"crit_rate": 0.2}, {"anti_crit_rate": 1.0})
    u.crit_charge.append(1.0)
    u.crit_dmg_bonus.append(0.5)
    hp0 = e.hp
    b._take_turn(u)
    check("种子概率: 显式暴击蓄力必暴且不被防暴率抵消，并带暴伤提升",
          abs((hp0 - e.hp) - 2625) < 1 and b.chance_rolls["crit"][0] == 0,
          f"loss={hp0 - e.hp} rolls={b.chance_rolls['crit']}")

    # 闪避率-命中率抵扣：100% 闪避完全落空，命中率抵消后正常命中
    _, loss_dodge, _ = single_hit({}, {"dodge_rate": 1.0})
    _, loss_hit, _ = single_hit({"hit_rate": 1.0}, {"dodge_rate": 1.0})
    _, loss_no_dodge, _ = single_hit({"hit_rate": 0.4}, {"dodge_rate": 0.4})
    check("种子概率: 100%闪避落空，命中率可完全抵消",
          loss_dodge == 0 and abs(loss_hit - 1050) < 1 and abs(loss_no_dodge - 1050) < 1,
          f"dodge={loss_dodge} hit={loss_hit} cancel={loss_no_dodge}")
    b_dodge, _, _ = single_hit({}, {"dodge_rate": 0.5}, seed=1, turns=30)
    dodge = b_dodge.chance_rolls["dodge"]
    check("种子概率: 概率闪避按固定种子掷骰且日志标记闪避",
          0 < dodge[1] < dodge[0] == 30
          and sum(1 for ln in b_dodge.logs if ln.endswith("闪避")) == dodge[1]
          and dodge[1] + sum(1 for ln in b_dodge.logs if " dmg=" in ln) == 30,
          f"rolls={dodge}")

    # 格挡率-破击率抵扣：100% 格挡伤害减半，破击率可完全抵消
    _, loss_blk, _ = single_hit({}, {"block_rate": 1.0})
    _, loss_pierce, _ = single_hit({"pierce_rate": 1.0}, {"block_rate": 1.0})
    _, loss_cancel_blk, _ = single_hit({"pierce_rate": 0.4}, {"block_rate": 0.4})
    check("种子概率: 100%格挡减半，破击率可完全抵消",
          abs(loss_blk - 525) < 1 and abs(loss_pierce - 1050) < 1 and abs(loss_cancel_blk - 1050) < 1,
          f"block={loss_blk} pierce={loss_pierce} cancel={loss_cancel_blk}")
    b_blk, _, _ = single_hit({}, {"block_rate": 0.5}, seed=1, turns=30)
    blk = b_blk.chance_rolls["block"]
    check("种子概率: 概率格挡按固定种子掷骰且日志标记格挡",
          0 < blk[1] < blk[0] == 30
          and sum(1 for ln in b_blk.logs if ln.endswith("格挡")) == blk[1],
          f"rolls={blk}")

    # run() 结果带 seed 与掷骰计数，solve/confirm 可透传固定种子
    b, _, _ = battle({"crit_rate": 0.5}, seed=9)
    res = b.run()
    check("种子概率: run 结果输出 seed 与 chance_rolls",
          res.get("seed") == 9 and set(res.get("chance_rolls", {})) == {"crit", "dodge", "block"},
          str(res.get("chance_rolls")))
    import confirm as confirm_mod  # noqa: E402
    pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
    spec_line = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
    with tempfile.TemporaryDirectory() as td:
        own = os.path.join(td, "own.json")
        out = os.path.join(td, "confirm.json")
        with open(own, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        rc = confirm_mod.main(["--stages", "wanhua1", "--own-file", own, "--lineup", spec_line,
                               "--battle-seed", "123", "--out", out, "--quiet"])
        data = json.load(open(out, encoding="utf-8"))
        check("种子概率: confirm 透传 --battle-seed 并写入结果",
              rc in (2, 3, 0) and data.get("battle_seed") == 123, str(data.get("battle_seed")))

def test_seed_sweep():
    """多 seed 复评：聚合 mean/min/winCount、稳健排序键、部分 seed 可胜不记为 solved、CLI 输出。"""
    from solve import robust_search_key, solution_verdict, summarize_seed_sweep
    per = [
        {"seed": 1, "winner": "A", "score": 20.0, "damage_dealt_a": 1000.0, "heart": -1.0},
        {"seed": 2, "winner": "B", "score": 0.0, "damage_dealt_a": 500.0, "heart": -2.0},
    ]
    sw = summarize_seed_sweep([1, 2], per)
    agg = sw["aggregate"]
    check("多 seed 复评: 聚合计数/均值/最低分/稳健键",
          agg["count"] == 2 and agg["winCount"] == 1
          and agg["scoreMean"] == 10.0 and agg["scoreMin"] == 0.0
          and agg["scoreMax"] == 20.0 and agg["damageMean"] == 750.0
          and agg["cleanCount"] == 2 and agg["assumptionCount"] == 0
          and agg["robustKey"] == [1, 2, 0, 0.0, 10.0, 750.0, 1.5],
          str(agg))
    r_partial = {"res": per[0], "seed_sweep": sw}
    check("多 seed 复评: 部分 seed 可胜不判 solved",
          robust_search_key(r_partial) == (1, 2, 0, 0.0, 10.0, 750.0, 1.5)
          and solution_verdict([r_partial])["solution_found"] is False
          and "未在全部" in solution_verdict([r_partial])["note"],
          str(solution_verdict([r_partial])))
    per_all = [dict(x, winner="A", score=10.0) for x in per]
    sw_all = summarize_seed_sweep([1, 2], per_all)
    r_all = {"res": per_all[0], "seed_sweep": sw_all}
    check("多 seed 复评: 全部 seed 可胜才判 solved",
          solution_verdict([r_all])["solution_found"] is True
          and solution_verdict([r_all])["verdict"] == "solved",
          str(solution_verdict([r_all])))
    # 稳健排序：胜场多/最低分高者优先
    r_bad = {"res": per[0], "seed_sweep": summarize_seed_sweep([1, 2], [
        dict(per[0], score=20.0), dict(per[1], score=0.0)])}
    r_good = {"res": per[0], "seed_sweep": summarize_seed_sweep([1, 2], [
        dict(per[0], score=5.0), dict(per[0], score=5.0)])}
    check("多 seed 复评: 按稳健键排序（全胜优先于部分胜）",
          robust_search_key(r_good) > robust_search_key(r_bad),
          f"{robust_search_key(r_good)} vs {robust_search_key(r_bad)}")
    # 占位模型出手：单结果/多种子都不得判 solved，且无假设方案排序更高
    clean_res = {"winner": "A", "score": 100.0, "damage_dealt_a": 10.0}
    dirty_res = {"winner": "A", "score": 100.0, "damage_dealt_a": 10.0,
                 "model_assumption_uses": [{"modelSid": "713", "kind": "super", "round": 1}]}
    v_dirty = solution_verdict([{"res": dirty_res}])
    check("模型假设: 单结果触发占位模型返回 incomplete_model 而非 solved",
          v_dirty["solution_found"] is False and v_dirty["verdict"] == "incomplete_model"
          and "占位" in v_dirty["note"], str(v_dirty))
    sw_dirty = summarize_seed_sweep([1, 2], [
        {"seed": 1, **clean_res}, {"seed": 2, **dirty_res, "assumptionCount": 1}])
    v_sw_dirty = solution_verdict([{"res": clean_res, "seed_sweep": sw_dirty}])
    check("模型假设: 多种子任一 seed 触发占位模型返回 incomplete_model",
          sw_dirty["aggregate"]["cleanCount"] == 1 and sw_dirty["aggregate"]["assumptionCount"] == 1
          and v_sw_dirty["solution_found"] is False and v_sw_dirty["verdict"] == "incomplete_model",
          str((sw_dirty["aggregate"], v_sw_dirty)))
    sw_clean = summarize_seed_sweep([1, 2], [
        {"seed": 1, **clean_res}, {"seed": 2, **clean_res}])
    check("模型假设: 无占位模型方案优先于触发占位模型方案",
          robust_search_key({"res": clean_res, "seed_sweep": sw_clean})
          > robust_search_key({"res": clean_res, "seed_sweep": sw_dirty}),
          f"{robust_search_key({'res': clean_res, 'seed_sweep': sw_clean})} vs "
          f"{robust_search_key({'res': clean_res, 'seed_sweep': sw_dirty})}")

    astro, effects = _astro_test_data()
    with tempfile.TemporaryDirectory() as td:
        ast_path = os.path.join(td, "astrolabe.json")
        eff_path = os.path.join(td, "effects.json")
        out = os.path.join(td, "sweep.json")
        cli_astro = {sid: json.loads(json.dumps(astro["t2"])) for sid in ("318877", "318792")}
        cli_eff = {sid: json.loads(json.dumps(effects["t2"])) for sid in ("318877", "318792")}
        with open(ast_path, "w", encoding="utf-8") as f:
            json.dump(cli_astro, f, ensure_ascii=False)
        with open(eff_path, "w", encoding="utf-8") as f:
            json.dump(cli_eff, f, ensure_ascii=False)
        rc = solve_mod.main([
            "--own", "318877,318792", "--slots", "1", "--restarts", "0",
            "--max-rounds", "1", "--battle-seed", "1",
            "--astrolabe-file", ast_path, "--effects-file", eff_path,
            "--astrolabe-search", "--astrolabe-max-steps", "1",
            "--battle-seeds", "1,2,3", "--seed-top-k", "2", "--out", out, "--quiet",
        ])
        d = json.load(open(out, encoding="utf-8"))
        swept = [r for r in d["results"] if r.get("seed_sweep")]
        first = swept[0] if swept else {}
        check("多 seed 复评: CLI 输出 battle_seeds/seed_sweep 与逐 seed 汇总",
              rc == 0 and d["battle_seeds"] == [1, 2, 3]
              and d["seed_sweep"]["enabled"] is True
              and d["profile"]["seedSweep"]["battleSeeds"] == [1, 2, 3]
              and len(swept) == min(2, len(d["results"]))
              and len(first["seed_sweep"]["perSeed"]) == 3
              and [x["seed"] for x in first["seed_sweep"]["perSeed"]] == [1, 2, 3]
              and first["seed_sweep"]["aggregate"]["count"] == 3,
              str(d.get("seed_sweep")))
        raised = ""
        try:
            solve_mod.main([
                "--own", "318877,318792", "--slots", "1", "--restarts", "0",
                "--max-rounds", "1", "--battle-seeds", "1,x", "--quiet",
            ])
        except SystemExit as e:
            raised = str(e)
        check("多 seed 复评: 拒绝非法 --battle-seeds", "--battle-seeds" in raised, raised)

def test_confirm_multi_seed_parallel():
    """confirm 多 seed 单进程并行：--jobs=2 与顺序执行结果一致并写入 seed_jobs。"""
    import confirm as confirm_mod  # noqa: E402
    pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
    spec_line = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
    with tempfile.TemporaryDirectory() as td:
        own = os.path.join(td, "own.json")
        with open(own, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        outs = {}
        for jobs in (1, 2):
            out = os.path.join(td, f"confirm-j{jobs}.json")
            rc = confirm_mod.main([
                "--stages", "wanhua1", "--own-file", own, "--lineup", spec_line,
                "--battle-seeds", "1,2", "--jobs", str(jobs), "--max-rounds", "2",
                "--out", out, "--quiet",
            ])
            outs[jobs] = (rc, json.load(open(out, encoding="utf-8")))
        rc1, d1 = outs[1]
        rc2, d2 = outs[2]
        s1 = d1["stages"][0]["seed_sweep"]
        s2 = d2["stages"][0]["seed_sweep"]
        check("多 seed 并行: --jobs=2 与顺序结果一致",
              rc1 == rc2 and d2.get("seed_jobs") == 2 and d1.get("seed_jobs") == 1
              and s1["clearedCount"] == s2["clearedCount"]
              and s1["winCount"] == s2["winCount"]
              and s1["surviveBySeed"] == s2["surviveBySeed"]
              and [r["seed"] for r in s2["results"]] == [1, 2],
              str((s1, s2)))


def test_confirm_seed_budget_time_and_progress():
    """confirm 多 seed 预算/时限：跳过任务显式标记、返回 incomplete_seed_sweep 且不冒充失败/确认。"""
    import contextlib  # noqa: E402
    import io  # noqa: E402

    import confirm as confirm_mod  # noqa: E402
    pool = {"318877", "318792", "316429", "316740", "318875", "316481", "317791"}
    spec_line = "0:318877,1:318792,2:316429,4:316740,5:318875,7:316481,8:317791"
    with tempfile.TemporaryDirectory() as td:
        own = os.path.join(td, "own.json")
        with open(own, "w", encoding="utf-8") as f:
            json.dump({"own_pool": sorted(pool)}, f)
        out = os.path.join(td, "confirm-budget.json")
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = confirm_mod.main([
                "--stages", "wanhua1", "--own-file", own, "--lineup", spec_line,
                "--battle-seeds", "1,2,3", "--jobs", "1", "--max-rounds", "2",
                "--max-evals", "1", "--progress-every", "1", "--out", out, "--quiet",
            ])
        d = json.load(open(out, encoding="utf-8"))
        sw = d["seed_sweep"]
        check("confirm 预算: 多 seed 超出 --max-evals 的记录 skipped 且不当作通过",
              rc == 3 and d.get("verdict") == "incomplete_seed_sweep"
              and d.get("confirmed") is False
              and sw.get("incomplete") is True and sw.get("skippedCount") == 2
              and sw.get("completedCount") == 1
              and all(r.get("skipped") and r.get("cleared") is False
                      for r in d["stages"][0]["seed_sweep"]["results"][1:])
              and d.get("evalGuard", {}).get("usedEvals") == 1
              and d.get("evalGuard", {}).get("skippedEvals") == 2
              and "[confirm]" in buf.getvalue(),
              str((rc, d.get("verdict"), sw, d.get("evalGuard"))))
        out2 = os.path.join(td, "confirm-timeout.json")
        rc2 = confirm_mod.main([
            "--stages", "wanhua1", "--own-file", own, "--lineup", spec_line,
            "--battle-seeds", "1,2", "--jobs", "1", "--max-rounds", "2",
            "--time-limit", "0.000001", "--out", out2, "--quiet",
        ])
        d2 = json.load(open(out2, encoding="utf-8"))
        check("confirm 时限: 墙钟时限到点后未开始任务标记 skipped 并返回 incomplete_seed_sweep",
              rc2 == 3 and d2.get("verdict") == "incomplete_seed_sweep"
              and d2.get("seed_sweep", {}).get("skippedCount") == 2
              and d2.get("evalGuard", {}).get("usedEvals") == 0
              and d2.get("evalGuard", {}).get("timedOut") is True
              and all(r.get("skipReason") == "time_limit_exceeded"
                      for r in d2["stages"][0]["seed_sweep"]["results"]),
              str((rc2, d2.get("verdict"), d2.get("seed_sweep"), d2.get("evalGuard"))))
    g = confirm_mod.ConfirmEvalGuard(max_evals=1)
    assert g.begin() is True and g.used == 1 and g.exhausted is True
    g.release("time_limit_exceeded")
    gsum = g.summary()
    check("confirm 预算: 跳过任务可退回预留预算并标记超时",
          gsum["usedEvals"] == 0 and gsum["timedOut"] is True
          and gsum["budgetExhausted"] is False and gsum["exhausted"] is True, str(gsum))
    blockers = confirm_mod.collect_sensitivity_blockers(
        {"s": ["gap"]}, {"s": [{"kind": "x"}]}, ["s"], False, True, True)
    check("confirm 敏感性: 阻断原因按 verdict 优先级排序",
          blockers == ["rule_gaps", "model_gaps", "incomplete_replay", "incomplete_seed_sweep"],
          str(blockers))


def test_verdict_threshold():
    """solve 胜负判定与 confirm 存活门槛对齐：单结果与多 seed 均需 winner=A 且存活达标。"""
    from solve import solution_verdict, summarize_seed_sweep
    win_low = {"res": {"winner": "A", "survive_a": 5, "score": 1.0}}
    win_ok = {"res": {"winner": "A", "survive_a": 7, "score": 1.0}}
    v_low = solution_verdict([win_low], threshold=7)
    check("胜负门槛: 无门槛时只看胜负（保持旧口径）",
          solution_verdict([win_low])["solution_found"] is True
          and solution_verdict([win_low], threshold=0)["solution_found"] is True, "")
    check("胜负门槛: 获胜但存活不足门槛不判 solved",
          v_low["solution_found"] is False and v_low["verdict"] == "no_solution_found"
          and "存活未达到门槛 7" in v_low["note"], str(v_low))
    v_ok = solution_verdict([win_low, win_ok], threshold=7)
    check("胜负门槛: 获胜且存活达到门槛才判 solved",
          v_ok["solution_found"] is True and v_ok["verdict"] == "solved"
          and "门槛 7" in v_ok["note"], str(v_ok))

    per_all_win_low = [
        {"seed": 1, "winner": "A", "survive_a": 5, "score": 2.0, "damage_dealt_a": 10.0, "heart": 0.0},
        {"seed": 2, "winner": "A", "survive_a": 6, "score": 2.0, "damage_dealt_a": 10.0, "heart": 0.0},
    ]
    sw_low = summarize_seed_sweep([1, 2], per_all_win_low)
    v_sw_low = solution_verdict([{"res": per_all_win_low[0], "seed_sweep": sw_low}], threshold=7)
    check("胜负门槛: 多 seed 全胜但存活都不足门槛不判 solved",
          v_sw_low["solution_found"] is False
          and "存活未达到门槛 7" in v_sw_low["note"], str(v_sw_low))
    per_partial = [
        {"seed": 1, "winner": "A", "survive_a": 8, "score": 2.0, "damage_dealt_a": 10.0, "heart": 0.0},
        {"seed": 2, "winner": "A", "survive_a": 6, "score": 2.0, "damage_dealt_a": 10.0, "heart": 0.0},
    ]
    sw_partial = summarize_seed_sweep([1, 2], per_partial)
    v_sw_partial = solution_verdict([{"res": per_partial[0], "seed_sweep": sw_partial}], threshold=7)
    check("胜负门槛: 多 seed 部分满足门槛不判 solved",
          v_sw_partial["solution_found"] is False
          and "部分复评 seed 满足胜利条件且存活达到门槛 7" in v_sw_partial["note"],
          str(v_sw_partial))
    per_all_ok = [
        {"seed": 1, "winner": "A", "survive_a": 8, "score": 2.0, "damage_dealt_a": 10.0, "heart": 0.0},
        {"seed": 2, "winner": "A", "survive_a": 7, "score": 2.0, "damage_dealt_a": 10.0, "heart": 0.0},
    ]
    sw_ok = summarize_seed_sweep([1, 2], per_all_ok)
    v_sw_ok = solution_verdict([{"res": per_all_ok[0], "seed_sweep": sw_ok}], threshold=7)
    check("胜负门槛: 多 seed 全部满足胜负+存活门槛才判 solved",
          v_sw_ok["solution_found"] is True and v_sw_ok["verdict"] == "solved",
          str(v_sw_ok))

    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "thr.json")
        base_args = ["--own", "318877,318792", "--slots", "1", "--restarts", "0",
                     "--max-rounds", "1", "--battle-seed", "1", "--quiet"]
        rc = solve_mod.main(base_args + ["--threshold", "7", "--out", out])
        d = json.load(open(out, encoding="utf-8"))
        check("胜负门槛: CLI --threshold 覆盖并写入输出/判定",
              rc == 0 and d["survive_threshold"] == 7 and d["threshold_source"] == "cli"
              and any(r["res"].get("winner") == "A" for r in d["results"]) == d["solution_found"]
              and (d["solution_found"] is False or all(
                  r["res"].get("survive_a", 0) >= 7 for r in d["results"] if r["res"].get("winner") == "A")),
              str({k: d.get(k) for k in ("survive_threshold", "threshold_source", "solution_found")}))
        out2 = os.path.join(td, "default.json")
        rc2 = solve_mod.main(base_args + ["--out", out2])
        d2 = json.load(open(out2, encoding="utf-8"))
        check("胜负门槛: 无门槛关卡默认只按胜负判定",
              rc2 == 0 and d2["survive_threshold"] == 0 and d2["threshold_source"] == "none",
              str({k: d2.get(k) for k in ("survive_threshold", "threshold_source")}))

def test_summon_pair_validation():
    """confirm 契约配对校验：双方同时在阵，站位自由，默认 slots=own_slots+1。"""
    import confirm as confirm_mod  # noqa: E402
    rules = {"spirits": {
        sid: {"name": sid, "role": "平衡", "normal": {"mult": 1.0}, "super": {"mult": 2.0}}
        for sid in ("o", "c", "a", "b", "d", "e", "f")
    }}
    stage = {"constraints": {"own_slots": 6}}
    pool = set(rules["spirits"])
    lineup = [(0, "a"), (1, "o"), (2, "c"), (3, "b"), (4, "d"), (5, "e"), (6, "f")]
    check("confirm 配对: 7 位阵任意合法站位通过校验",
          confirm_mod.validate_lineup(stage, lineup, pool, rules,
                                      summon_pair=("o", "c")) == [], "")
    errs = confirm_mod.validate_lineup(stage, lineup, pool, rules)
    check("confirm 配对: 未声明配对时 stage own_slots=6 拒绝 7 位阵并提示转 6",
          any("需要上阵 6" in e for e in errs), str(errs))
    swapped = [(0, "a"), (1, "c"), (2, "o"), (3, "b"), (4, "d"), (5, "e"), (6, "f")]
    check("confirm 配对: 召唤师与契约兽位置互换仍通过",
          confirm_mod.validate_lineup(stage, swapped, pool, rules,
                                      summon_pair=("o", "c")) == [], "")
    free = [(0, "a"), (3, "o"), (6, "c"), (1, "b"), (4, "d"), (5, "e"), (2, "f")]
    check("confirm 配对: 双方在任意不同格位均通过",
          confirm_mod.validate_lineup(stage, free, pool, rules,
                                      summon_pair=("o", "c")) == [], "")
    missing = [x for x in lineup if x[1] != "c"]
    errs3 = confirm_mod.validate_lineup(stage, missing, pool, rules, summon_pair=("o", "c"))
    check("confirm 配对: 缺少契约兽直接报错",
          any("缺少契约兽" in e for e in errs3), str(errs3))
    missing_owner = [x for x in lineup if x[1] != "o"]
    errs4 = confirm_mod.validate_lineup(stage, missing_owner, pool, rules, summon_pair=("o", "c"))
    check("confirm 配对: 缺少召唤师直接报错",
          any("缺少召唤师" in e for e in errs4), str(errs4))
    check("confirm 配对: --slots 显式覆盖优先", confirm_mod.validate_lineup(
        stage, lineup, pool, rules, summon_pair=("o", "c"), slots_override=7) == [], "")



def test_confirm_no_threshold_and_contracts():
    """无累计存活门槛默认 0；拥有清单存在时拒绝单独上阵契约兽与错配。"""
    import confirm as confirm_mod
    rules = load_rules()
    info = {
        "available": True,
        "contract_sids": ["318832"],
        "contract_to_owner": {"318832": "318913"},
        "owned_sids": ["318913", "318832"],
        "pet_by_sid": {},
    }
    errs = confirm_mod.validate_pool_contracts(["318913", "318832"], rules, None, info)
    check("confirm: 候选池含契约兽时拒绝",
          any("契约兽" in e and "--summon-pair" in e for e in errs), str(errs))
    stage = {"constraints": {"own_slots": 2}, "rule": {}}
    lineup = [(1, "318913"), (2, "318832")]
    check("confirm: 声明合法配对后允许上阵",
          confirm_mod.validate_lineup(stage, lineup, set(lineup_sids := [x[1] for x in lineup]), rules,
                                      summon_pair=("318913", "318832"), slots_override=2,
                                      owned_info=info) == [], "")
    bad_lineup = [(1, "318913"), (2, "318832")]
    errs2 = confirm_mod.validate_lineup(stage, bad_lineup, set(lineup_sids), rules, owned_info=info)
    check("confirm: 未声明配对时拒绝契约兽单独上阵",
          any("契约兽" in e for e in errs2), str(errs2))

    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "stage.json")
        own = os.path.join(td, "own.json")
        panel = os.path.join(td, "panel.json")
        out = os.path.join(td, "out.json")
        json.dump({"id": "no-threshold-test", "enemy": [{"cell": 4, "sid": "319666"}],
                   "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {}},
                  open(stage_path, "w", encoding="utf-8"))
        json.dump({"own_pool": ["321299"]}, open(own, "w", encoding="utf-8"))
        json.dump({"321299": {"life": 10000000, "pa": 10000000, "pd": 10000000,
                              "ma": 10000000, "md": 10000000, "speed": 9999}},
                  open(panel, "w", encoding="utf-8"))
        rc = confirm_mod.main(["--stage-file", stage_path, "--own-file", own,
                               "--panel-file", panel, "--lineup", "0:321299",
                               "--out", out, "--quiet"])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 无 pass_survive_num 的关卡默认门槛 0",
              rc == 0 and data["verdict"] == "confirmed"
              and data["threshold"] == 0 and data["threshold_source"] == "none", str(data.get("threshold")))


def test_confirm_pack_replay_model_gaps_sensitivity():
    """候选池只认背包；校准关卡需回放通过；开场模型缺口与攻击敏感性阻断 confirmed。"""
    import confirm as confirm_mod
    rules = load_rules()
    info = {
        "available": True,
        "contract_sids": ["318832"],
        "contract_to_owner": {"318832": "318913"},
        "owned_sids": ["318913", "318832"],
        "pack_sids": ["318913"],
        "pet_by_sid": {},
    }
    errs = confirm_mod.validate_pool_contracts(["318913", "318832"], rules, None, info)
    check("confirm: 仓库中的契约兽不能进入候选池",
          any("仓库" in e for e in errs), str(errs))
    errs_line = confirm_mod.validate_lineup(
        {"constraints": {"own_slots": 1}, "rule": {}},
        [(0, "318832")], {"318832"}, rules,
        owned_info=dict(info, contract_sids=[]))
    check("confirm: 仓库中的精灵不能直接上阵",
          any("仓库" in e for e in errs_line), str(errs_line))

    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "stage.json")
        own = os.path.join(td, "own.json")
        panel = os.path.join(td, "panel.json")
        out = os.path.join(td, "out.json")
        replay = os.path.join(td, "replay.json")
        log = os.path.join(td, "fight.json")
        base_stage = {"id": "gate-test", "enemy": [{"cell": 4, "sid": "319666"}],
                      "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {}}
        json.dump({"own_pool": ["321299"]}, open(own, "w", encoding="utf-8"))
        json.dump({"321299": {"life": 10000000, "pa": 10000000, "pd": 10000000,
                              "ma": 10000000, "md": 10000000, "speed": 9999}},
                  open(panel, "w", encoding="utf-8"))
        with open(log, "w", encoding="utf-8") as f:
            f.write("{}\n")
        log_sha = hashlib.sha256(open(log, "rb").read()).hexdigest()
        replay_doc = {
            "schema": "aoqi-replay-gate/1", "ok": True, "stage": "gate-test",
            "battleLog": log, "battleLogSha256": log_sha, "battleId": 123,
            "checks": {
                "initialVigour": {"ok": True}, "contractRevive": {"ok": True},
                "contracts": {"ok": True}, "maxHp": {"ok": True},
                "initialShield": {"ok": True}, "openingActions": {"ok": True},
                "outcomeReplay": {"ok": True, "actualWinner": "A", "matchedSeeds": [1]},
            },
        }
        json.dump(replay_doc, open(replay, "w", encoding="utf-8"))
        argv = ["--stage-file", stage_path, "--own-file", own, "--panel-file", panel,
                "--lineup", "0:321299", "--out", out, "--quiet"]
        # 校准关卡未附回放：不得 confirmed
        cal = dict(base_stage, calibratedFrom={
            "fightFile": log, "fightFileSha256": log_sha, "battleId": 123})
        json.dump(cal, open(stage_path, "w", encoding="utf-8"))
        rc = confirm_mod.main(argv)
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 校准关卡缺回放阻断 confirmed",
              rc == 3 and data["verdict"] == "incomplete_replay" and not data["confirmed"],
              str(data.get("verdict")))
        # 强校验：缺 schema/checks、battleId 不符、sha 不符、战报原文缺失均阻断
        for label, patch in (
            ("旧摘要无 checks/schema", {"schema": None, "checks": None, "battleLogSha256": None}),
            ("battleId 不一致", {"battleId": 999}),
            ("battleLogSha256 不一致", {"battleLogSha256": "0" * 64}),
            ("某 check 失败", {"checks": dict(replay_doc["checks"], maxHp={"ok": False})}),
        ):
            bad = dict(replay_doc)
            bad.update(patch)
            json.dump(bad, open(replay, "w", encoding="utf-8"))
            rc_bad = confirm_mod.main(argv + ["--replay-file", replay])
            data_bad = json.load(open(out, encoding="utf-8"))
            check(f"confirm: 回放强校验拦截（{label}）",
                  rc_bad == 3 and data_bad["verdict"] == "incomplete_replay"
                  and data_bad["replay_ok"] is False and not data_bad["confirmed"],
                  str(data_bad.get("replay_issues")))
        json.dump(replay_doc, open(replay, "w", encoding="utf-8"))
        # 回放强校验通过且来源匹配：恢复 confirmed；敏感性结果写入
        rc = confirm_mod.main(argv + ["--replay-file", replay])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 回放通过且敏感性安全时 confirmed",
              rc == 0 and data["verdict"] == "confirmed"
              and data["replay_ok"] is True and data["sensitivity_safe"] is True
              and all(r["attackMult"] == 1.5 for r in data["enemy_attack_sensitivity"]["gate-test"][:1]),
              str(data.get("verdict")))
        # 敏感性复测接入预算守卫：seed 用掉唯一预算后，两档敏感性任务标记 skipped 并判 incomplete_sensitivity
        rc_sens = confirm_mod.main(argv + ["--replay-file", replay, "--max-evals", "1"])
        data_sens = json.load(open(out, encoding="utf-8"))
        check("confirm 敏感性: 预算耗尽标记 skipped 且判 incomplete_sensitivity",
              rc_sens == 3 and data_sens["verdict"] == "incomplete_sensitivity"
              and data_sens["confirmed"] is False
              and data_sens.get("sensitivity_incomplete") is True
              and data_sens["sensitivity_safe"] is False
              and data_sens["evalGuard"]["usedEvals"] == 1
              and data_sens["evalGuard"]["skippedEvals"] == 2
              and all(r.get("skipped") and r.get("skipReason") == "eval_budget_exhausted"
                      for r in data_sens["enemy_attack_sensitivity"]["gate-test"])
              and len(data_sens.get("skipped_sensitivity") or []) == 2,
              str((rc_sens, data_sens.get("verdict"), data_sens.get("evalGuard"),
                   data_sens.get("enemy_attack_sensitivity"))))
        # 战报原文缺失
        os.remove(log)
        rc = confirm_mod.main(argv + ["--replay-file", replay])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 回放战报原文缺失阻断 confirmed",
              rc == 3 and data["verdict"] == "incomplete_replay"
              and any("不存在" in x for x in data["replay_issues"]),
              str(data.get("replay_issues")))
        # 开场模型缺口阻断
        gap_stage = dict(cal, model_gaps=[{"kind": "opening_transform_model_missing",
                                           "targetId": 1, "toRace": 713}])
        json.dump(gap_stage, open(stage_path, "w", encoding="utf-8"))
        rc = confirm_mod.main(argv + ["--replay-file", replay])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 开场模型缺口阻断 confirmed 并跳过敏感性复测",
              rc == 3 and data["verdict"] == "incomplete_model" and not data["confirmed"]
              and data.get("sensitivity_skipped_reason") == "model_gaps"
              and all(r.get("skipped") and r.get("skipReason") == "model_gaps"
                      for r in data["enemy_attack_sensitivity"]["gate-test"]),
              str((data.get("verdict"), data.get("sensitivity_skipped_reason"))))
        sens = confirm_mod.enemy_attack_sensitivity(
            base_stage, [(0, "321299")],
            {"321299": {"life": 10000000, "pa": 10000000, "pd": 10000000,
                        "ma": 10000000, "md": 10000000, "speed": 9999}},
            {}, rules, 30)
        check("confirm: 敌方攻击敏感性测试覆盖 1.5x/2.0x",
              [r["attackMult"] for r in sens] == [1.5, 2.0], str(sens))


def test_confirm_constraints_and_default_policy():
    """confirm 强制 max_soul_masters 门禁，默认策略与回放门禁统一为 column。"""
    import confirm as confirm_mod
    rules = {"spirits": {
        "s1": {"name": "s1", "role": "通灵师", "normal": {"mult": 1.0}, "super": {"mult": 2.0}},
        "s2": {"name": "s2", "role": "通灵师", "normal": {"mult": 1.0}, "super": {"mult": 2.0}},
        "a": {"name": "a", "role": "平衡", "normal": {"mult": 1.0}, "super": {"mult": 2.0}},
    }}
    stage = {"constraints": {"own_slots": 2, "max_soul_masters": 1}}
    errs = confirm_mod.validate_lineup(stage, [(0, "s1"), (1, "s2")], {"s1", "s2"}, rules)
    check("confirm: 上阵通灵师数量超过 max_soul_masters 被拒绝",
          any("通灵师" in e and "max" not in e for e in errs), str(errs))
    stage2 = {"constraints": {"own_slots": 2, "max_soul_masters": 2}}
    check("confirm: max_soul_masters=2 时两名通灵师通过",
          confirm_mod.validate_lineup(stage2, [(0, "s1"), (1, "s2")], {"s1", "s2"}, rules) == [], "")
    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "stage.json")
        own = os.path.join(td, "own.json")
        panel = os.path.join(td, "panel.json")
        out = os.path.join(td, "out.json")
        json.dump({"id": "policy-default-test", "enemy": [{"cell": 4, "sid": "319666"}],
                   "constraints": {"own_slots": 1, "max_soul_masters": 1}, "rule": {}},
                  open(stage_path, "w", encoding="utf-8"))
        json.dump({"own_pool": ["321299"]}, open(own, "w", encoding="utf-8"))
        json.dump({"321299": {"life": 10000000, "pa": 10000000, "pd": 10000000,
                              "ma": 10000000, "md": 10000000, "speed": 9999}},
                  open(panel, "w", encoding="utf-8"))
        seen = {}
        orig_battle = confirm_mod.Battle
        class SpyBattle(orig_battle):
            def __init__(self, *args, **kwargs):
                seen.setdefault("policy", kwargs.get("policy"))
                super().__init__(*args, **kwargs)
        confirm_mod.Battle = SpyBattle
        try:
            rc = confirm_mod.main(["--stage-file", stage_path, "--own-file", own,
                                   "--panel-file", panel, "--lineup", "0:321299",
                                   "--out", out, "--quiet"])
        finally:
            confirm_mod.Battle = orig_battle
        check("confirm: 命令行默认策略为 column",
              rc == 0 and seen.get("policy") == "column", f"rc={rc} seen={seen}")


def test_lineup_model_assumptions_helper():
    import confirm as confirm_mod
    rules = {"spirits": {
        "root": {"name": "根", "triggers": [
            {"on": "round_start", "do": [{"op": "transform", "sid": "assumed"}]}]},
        "assumed": {"name": "占位", "model_assumptions": ["占位倍率"]},
        "plain": {"name": "普通", "normal": {"mult": 1.0}, "super": {"mult": 2.0}},
    }}
    lineups = {"wen2": [[0, "root"], [1, "plain"]]}
    out = confirm_mod.collect_lineup_assumptions({"wen2": {}}, lineups, rules)
    rows = out.get("wen2") or []
    assert any(x["sid"] == "assumed" and x.get("assumptions") for x in rows), rows
    assert confirm_mod.collect_lineup_assumptions(
        {"wen2": {}}, {"wen2": [[0, "plain"]]}, rules) == {}
    print("  ok  confirm 列出上阵阵容经 transform 可达模型的 model_assumptions")



def test_stage_own_contracts_validation():
    import confirm as confirm_mod
    rules = {"spirits": {
        sid: {"name": sid, "role": "平衡", "normal": {"mult": 1.0}, "super": {"mult": 2.0}}
        for sid in ("o", "c", "a", "b", "d", "e", "f")
    }}
    stage = {"constraints": {"own_slots": 7},
             "own_contracts": [{"owner": "o", "contract": "c"}]}
    pool = set(rules["spirits"])
    lineup = [(0, "a"), (1, "o"), (2, "c"), (3, "b"), (4, "d"), (5, "e"), (6, "f")]
    check("confirm stage own_contracts: 任意站位同时上阵通过",
          confirm_mod.validate_lineup(stage, lineup, pool, rules) == [], "")
    wrong = [(0, "a"), (1, "c"), (2, "o"), (3, "b"), (4, "d"), (5, "e"), (6, "f")]
    errs = confirm_mod.validate_lineup(stage, wrong, pool, rules)
    check("confirm stage own_contracts: 位置互换仍通过",
          errs == [], str(errs))
    orphan = [x for x in lineup if x[1] != "o"]
    errs2 = confirm_mod.validate_lineup(stage, orphan, pool, rules, slots_override=6)
    check("confirm stage own_contracts: 契约兽缺召唤师拒绝",
          any("缺少召唤师" in e for e in errs2), str(errs2))
    owner_only = [x for x in lineup if x[1] != "c"]
    check("confirm stage own_contracts: 召唤师单独上阵允许（不强制契约兽）",
          confirm_mod.validate_lineup(stage, owner_only, pool, rules, slots_override=6) == [], "")
    check("confirm stage own_contracts: stage_contract_pairs 读取关卡配对",
          confirm_mod.stage_contract_pairs(stage) == [("o", "c")], "")
    info = {"available": True, "contract_sids": ["c"], "contract_to_owner": {"c": "o"},
            "owned_sids": ["o", "c"], "pet_by_sid": {}}
    errs3 = confirm_mod.validate_pool_contracts(["o", "c"], rules, None, info,
                                                extra_contracts=[("o", "c")])
    check("confirm stage own_contracts: 关卡配对允许候选池含契约兽",
          errs3 == [], str(errs3))

def test_battle_deadline_and_panel_gap_verdict():
    """单场 Battle 到墙钟时限立即中止；面板缺口单独判 incomplete_panels 而非 sensitivity_risk。"""
    import time

    import confirm as confirm_mod
    rules = load_rules()
    stage = {"id": "panel-gap-test", "enemy": [{"cell": 4, "sid": "319666"}],
             "constraints": {"own_slots": 1, "max_soul_masters": 1},
             "rule": {"round_start_winner": {"side": "A", "round": 1}}}
    b = Battle(rules, stage, [(0, "321299")], [(4, "319666")],
               max_rounds=30, deadline=time.time())
    res = b.score()
    check("engine: Battle 到墙钟时限立即中止并标记 deadline_exceeded",
          res.get("deadline_exceeded") is True and res.get("winner") is None
          and res.get("rounds") == 0 and res.get("score") == -1e15, str(res))
    ev_res, ev_b = confirm_mod.evaluate(
        stage, [(0, "321299")], {}, {}, rules, 30, deadline=time.time())
    check("confirm: evaluate 透传 deadline 给 Battle",
          getattr(ev_b, "deadline_exceeded", False) is True
          and ev_res.get("deadline_exceeded") is True, str(ev_res))
    b_turn = Battle(rules, stage, [(0, "321299")], [(4, "319666")], max_rounds=30)
    b_turn.deadline_exceeded = True
    before_hp = [u.hp for u in b_turn.units]
    b_turn._take_turn(b_turn.by_side["A"][0], main=True)
    check("engine: _take_turn 入口与内部连携/额外出手遵循 deadline_exceeded 不继续出手",
          b_turn.action_trace == [] and [u.hp for u in b_turn.units] == before_hp,
          str((b_turn.action_trace, [u.hp for u in b_turn.units], before_hp)))
    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "stage.json")
        own = os.path.join(td, "own.json")
        panel = os.path.join(td, "panel.json")
        out = os.path.join(td, "out.json")
        json.dump(stage, open(stage_path, "w", encoding="utf-8"))
        json.dump({"own_pool": ["321299"]}, open(own, "w", encoding="utf-8"))
        json.dump({}, open(panel, "w", encoding="utf-8"))
        rc = confirm_mod.main([
            "--stage-file", stage_path, "--own-file", own, "--panel-file", panel,
            "--lineup", "0:321299", "--out", out, "--quiet"])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: 面板缺口单独判 incomplete_panels 且敏感性跳过原因一致",
              rc == 3 and data["verdict"] == "incomplete_panels"
              and data["confirmed"] is False
              and data["panels_complete"] is False
              and data.get("sensitivity_skipped_reason") == "panel_gaps"
              and data.get("sensitivity_blockers") == ["panel_gaps"]
              and len(data.get("skipped_sensitivity") or []) == 2
              and all(x.get("skipped") and x.get("skipReason") == "panel_gaps"
                      for x in data["enemy_attack_sensitivity"]["panel-gap-test"]),
              str((rc, data.get("verdict"), data.get("sensitivity_blockers"))))



def test_own_affix_model_and_confirm():
    """百变阵加成 1..9：六维/概率/flag 只作用己方，并可经 confirm --affix 透传与回显。"""
    import confirm as confirm_mod

    rules = load_rules()
    base_stage = {
        "id": "affix-test",
        "enemy": [{"cell": 4, "sid": "319666"}],
        "constraints": {"own_slots": 1, "max_soul_masters": 1},
        "rule": {"round_start_winner": {"side": "A", "round": 1}},
        "own_panel": {"321299": {"life": 1000, "pa": 100, "pd": 100,
                                  "ma": 100, "md": 100, "speed": 100}},
    }
    own = [(0, "321299")]
    enemy = [(4, "319666")]
    b0 = Battle(rules, base_stage, own, enemy, max_rounds=1)
    a0 = b0.by_side["A"][0]
    check("affix: 默认 0 不改六维与概率",
          a0.st["pa"] == 100 and a0.st["pd"] == 100 and not a0.chance, str((a0.st, a0.chance)))
    mul_cases = [(1, {"pa": 105.0}), (2, {"ma": 105.0}),
                 (3, {"pd": 110.0, "md": 110.0})]
    for aid, expected in mul_cases:
        b = Battle(rules, {**base_stage, "own_affix": aid}, own, enemy, max_rounds=1)
        a = b.by_side["A"][0]
        ok = all(abs(a.st[k] - v) < 1e-6 for k, v in expected.items())
        check(f"affix: {aid} 号乘法加成应用于己方 {expected}", ok, str((aid, a.st)))
    chance_cases = [(4, "crit_rate", 0.15, None, None),
                    (5, "anti_crit_rate", 0.20, None, None),
                    (6, "hit_rate", 0.20, "抵抗之力", 20),
                    (7, "dodge_rate", 0.20, "强化之力", 50),
                    (8, "pierce_rate", 0.20, None, None),
                    (9, "block_rate", 0.20, None, None)]
    for aid, key, val, flag, fval in chance_cases:
        b = Battle(rules, {**base_stage, "own_affix": aid}, own, enemy, max_rounds=1)
        a = b.by_side["A"][0]
        ok = abs(float(a.chance.get(key, 0.0)) - val) < 1e-9
        if flag:
            ok = ok and int(a.flags.get(flag, 0)) == fval
        check(f"affix: {aid} 号概率属性 {key}={val}" + (f" 且 {flag}+{fval}" if flag else ""),
              ok, str((aid, a.chance, a.flags)))
    bad = False
    try:
        Battle(rules, {**base_stage, "own_affix": 10}, own, enemy, max_rounds=1)
    except ValueError:
        bad = True
    check("affix: 非法 id 被拒绝", bad)

    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "stage.json")
        own_path = os.path.join(td, "own.json")
        panel_path = os.path.join(td, "panel.json")
        out = os.path.join(td, "out.json")
        json.dump(base_stage, open(stage_path, "w", encoding="utf-8"))
        json.dump({"own_pool": ["321299"]}, open(own_path, "w", encoding="utf-8"))
        json.dump(base_stage["own_panel"], open(panel_path, "w", encoding="utf-8"))
        rc = confirm_mod.main([
            "--stage-file", stage_path, "--own-file", own_path,
            "--panel-file", panel_path, "--lineup", "0:321299",
            "--affix", "4", "--out", out, "--quiet"])
        data = json.load(open(out, encoding="utf-8"))
        check("confirm: --affix 4 透传并回显到摘要与关卡行",
              rc == 0 and data.get("ownAffix") == {"id": 4, "desc": "暴击率+15%"}
              and data["stages"][0]["ownAffix"]["id"] == 4,
              str((rc, data.get("ownAffix"), data.get("stages"))))



def main() -> int:
    test_confirm_constraints_and_default_policy()
    test_battle_deadline_and_panel_gap_verdict()
    test_own_affix_model_and_confirm()
    test_lineup_model_assumptions_helper()
    test_wanghua_heart_elite_rules()
    test_summon_pair_validation()
    test_stage_own_contracts_validation()
    test_confirm_no_threshold_and_contracts()
    test_confirm_pack_replay_model_gaps_sensitivity()
    test_confirm_gate_helpers()
    test_stargod_sim()
    test_confirm_stargod_plan()
    test_loadout_and_chance_stats()
    test_seeded_chance_rolls()
    test_seed_sweep()
    test_confirm_multi_seed_parallel()
    test_confirm_seed_budget_time_and_progress()
    test_verdict_threshold()
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
