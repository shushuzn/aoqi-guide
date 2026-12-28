#!/usr/bin/env python3
"""sim 核心自测：`python3 tests/test_sim.py`。

覆盖规则文件完整性、克制、关卡规则、求解器核心与基础引擎行为；逐只模型与确认/搜索
回归拆分在同目录 `test_sim_models_*.py`、`test_sim_confirm.py`、`test_sim_search.py`。
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile

from sim_test_common import SIM_DIR, check, finish, tank

sys.path.insert(0, SIM_DIR)
import solve as solve_mod  # noqa: E402
from engine import Battle, elem_mult, load_rules, load_stage  # noqa: E402


def main() -> int:
    rules = load_rules("wen1")
    stage = load_stage("wen1")
    sp = rules["spirits"]
    enemy = [(e["cell"], e["sid"]) for e in stage["enemy"]]
    base = [(e["cell"], e["sid"]) for e in stage["own_default"]]

    mdir = os.path.join(SIM_DIR, "models")
    nfiles = len([f for f in os.listdir(mdir) if f.endswith(".json")])

    # --- 1. 规则文件完整性 ---
    check("rules: 与 models/ 文件一一对应", len(sp) == nfiles, f"{len(sp)} vs {nfiles}")
    for sid, s in sp.items():
        for k in ("name", "attr", "role", "stats", "normal", "super"):
            check(f"{sid} has {k}", k in s)
        check(f"{sid} stats 6 项", all(k in s["stats"] for k in
                                          ("life", "pa", "pd", "ma", "md", "speed")))
        check(f"{sid} notes", bool(s.get("notes")))
        if "通灵" in s["role"] and not s.get("no_soul_skill"):
            check(f"{sid} 通灵师有 soul 配置", bool(s.get("soul")))

    # --- 2. 克制 ---
    check("神火 克 神草", elem_mult("神火", "神草") == 1.5)
    check("神草 被 神火 克", elem_mult("神草", "神火") == 0.5)
    check("神无极 不被克", elem_mult("神光", "神无极") == 1.0)
    check("同属性 1.0", elem_mult("神光", "神光") == 1.0)

    # --- 3. 原阵（暗黑通灵师）打不过 ---
    r0 = Battle(rules, stage, base, enemy, max_rounds=30).score()
    check("暗黑当通灵师：关卡规则不生效", r0["rule_applied"] is False)

    # --- 4. 诺雅当通灵师 → 关卡规则生效 ---
    own_nuoya = [x for x in base if x[1] != "318792"] + [(6, "321610")]
    r1 = Battle(rules, stage, own_nuoya, enemy, max_rounds=30,
                attr_override={("A", "321610"): "神灵"}).score()
    check("诺雅当通灵师：关卡规则生效", r1["rule_applied"] is True)

    # --- 5. 开局触发：阿瑞斯同格敌阵精灵[受伤提升·20%]，不再转移[集中] ---
    b = Battle(rules, stage, base, enemy)
    for u in b.units:
        b._fire("battle_start", u)
    a5 = [u for u in b.by_side["A"] if u.cell == 5][0]
    check("阿瑞斯 同格敌阵 受伤提升+20%", ("taken", 0.2, None) in a5.mods, str(a5.mods))
    check("阿瑞斯 不再把[集中]贴到 5 号格", a5.focus_until is None, a5.name)

    # --- 6. [命运渺远]：第 1 大回合开始，诺雅被沉默 ---
    b2 = Battle(rules, stage, own_nuoya, enemy,
                attr_override={("A", "321610"): "神灵"})
    for u in b2.units:
        b2._fire("battle_start", u)
    b2._apply_stage_rule()
    b2.round = 1
    b2._round_start()
    nuoya = [u for u in b2.by_side["A"] if u.sid == "321610"][0]
    check("命运渺远 压住诺雅通灵", nuoya.silence_until >= 1, str(nuoya.silence_until))

    # --- 7. 我自不休 4 条命（45% × 3 次复活）---
    b3 = Battle(rules, stage, own_nuoya, enemy,
                attr_override={("A", "321610"): "神灵"})
    b3.run()
    revives = sum(1 for line in b3.logs if "我自不休" in line and "复活" in line)
    check("我自不休 复活 3 次", revives == 3, str(revives))

    # --- 8. sim/models/：一只精灵一份模型文件（含整段技能原文）---
    files = sorted(f for f in os.listdir(mdir) if f.endswith(".json"))
    bad = []
    for fn in files:
        m = json.load(open(os.path.join(mdir, fn), encoding="utf-8"))
        if m.get("sid") != fn[:-5]:
            bad.append(fn + ":sid")
        if not m.get("skills"):
            bad.append(fn + ":无整段原文")
        for sk in m.get("skills") or []:
            if not sk.get("effect"):
                bad.append(fn + ":空原文")
    check("models: 每份含 sid + 整段技能原文，与文件名一致", not bad, str(bad[:5]))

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
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump({"own_pool": stage["own_pool"]}, tf)
        tmp = tf.name
    rc = solve_mod.main(["--own-file", tmp, "--restarts", "0", "--quiet"])
    os.unlink(tmp)
    check("solve: --own-file 跑通", rc == 0)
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


    # 灵初热血（318831）：热血焚火、灵初负面追击与幻梦成真联动
    bw = Battle(rules, {"own_flags": {"318831": ["幻梦成真"]}},
                [(5, "318831")], [(3, "319150"), (5, "318792")], max_rounds=1)
    rx2 = bw.by_side["A"][0]
    front_b = [u for u in bw.by_side["B"] if u.cell == 3][0]
    other_b = [u for u in bw.by_side["B"] if u.cell == 5][0]
    bw._fire("round_start", rx2)
    check("灵初热血: 幻梦成真后首回合令敌阵同横排首位获得焚火与灵力枷锁",
          len(front_b.dots) == 1 and front_b.stun == 1 and len(other_b.dots) == 0,
          f"front_dots={len(front_b.dots)} stun={front_b.stun} other={len(other_b.dots)}")
    st0 = front_b.stun
    bw._fire("round_start", rx2)
    check("灵初热血: 幻梦成真联动只触发一次", front_b.stun == st0,
          f"stun={front_b.stun}")
    bw.round = 1
    front_b.hp = 1e9
    front_b.shield = 0.0
    front_b.mods.append(("taken", 0.3, None))
    hp0 = front_b.hp
    bw._fire("after_hit", rx2, {"target": front_b, "kind": "normal",
                                "skill": rx2.spec["normal"], "mult": 2.0, "hp_loss": 0})
    check("灵初热血: 攻击带灵初负面目标后追25%双攻最大值毁灭伤害",
          abs((hp0 - front_b.hp) - rx2.top_atk() * 0.25) < 1.0,
          f"loss={hp0 - front_b.hp:,.0f} exp={rx2.top_atk() * 0.25:,.0f}")

    # 万化唯心第一关敌阵模型：加载与关键超杀效果
    for eid in ("7213", "7200", "7588", "7211", "7238", "7094", "7217", "7170",
                "6855", "7422", "7078", "6853", "6833", "6809",
                "6645", "6631", "6764", "6953", "6643",
                "7110", "7056", "7282", "7042", "7081", "7178", "7390",
                "6722", "6799", "6705", "6711",
                "7021", "7155", "7020", "6515", "6532", "6576",
                "7006", "7009", "6974"):
        check(f"敌方模型 {eid}: 已进入模拟器模型集", eid in sp, f"missing={eid}")
    bz = Battle(rules, {}, [(0, "318792"), (1, "318875"), (2, "316481")],
                [(0, "7213")], max_rounds=1)
    e7213 = bz.by_side["B"][0]
    for a in bz.by_side["A"]:
        a.hp = 1e12
        a.flags["格挡之力"] = 500
    bz.round = 2
    bz._take_turn(e7213)
    gb = sorted(a.flags.get("格挡之力", 0) for a in bz.by_side["A"])
    check("敌方7213: 超杀前移除目标400格挡之力并造成毁灭伤害/降魂2",
          gb[0] == 100.0 and all(a.hp < 1e12 for a in bz.by_side["A"]),
          f"guards={gb}")


    # 关卡规则：round_start_winner 到指定大回合开始直接判指定方胜（模拟 70062 类规则）
    stage_rs = {"rule": {"type": "newbietraining", "round_start_winner": {"side": "B", "round": 3}}}
    b = Battle(rules, stage_rs, [(0, "318877")], [(4, "321760")], max_rounds=6)
    for u in b.units:
        tank(u)
    r = b.run()
    check("关卡规则: round_start_winner 到回合开始判指定方胜且不被 draw 覆盖",
          r["winner"] == "B" and r["rounds"] == 3 and any("关卡规则判定 B 方胜利" in l for l in b.logs),
          str({k: r.get(k) for k in ("winner", "rounds")}))

    # 关卡规则：职业属性倍率只作用于指定职业，按显式 stats/mult 计算，不臆造数值
    stage_rb = {"rule": {"type": "newbietraining", "role_stat_buffs": [
        {"side": "A", "roles": ["神平衡"], "stats": ["pa", "ma", "pd", "md"], "mult": 1.5}]}}
    brb = Battle(rules, stage_rb, [(0, "318875"), (1, "318832")], [(4, "321760")])
    u_bal = [u for u in brb.by_side["A"] if u.sid == "318875"][0]
    u_other = [u for u in brb.by_side["A"] if u.sid == "318832"][0]
    before_bal = {k: u_bal.st[k] for k in ("pa", "ma", "pd", "md", "life", "speed")}
    before_other = {k: u_other.st[k] for k in ("pa", "ma", "pd", "md")}
    brb._apply_stage_rule()
    check("关卡规则: role_stat_buffs 仅放大指定职业的双攻双防",
          all(abs(u_bal.st[k] - before_bal[k] * 1.5) < 1e-6 for k in ("pa", "ma", "pd", "md"))
          and u_bal.st["life"] == before_bal["life"] and u_bal.st["speed"] == before_bal["speed"]
          and all(u_other.st[k] == before_other[k] for k in ("pa", "ma", "pd", "md"))
          and brb._stage_rule_applied is True,
          f"bal={u_bal.st} other={u_other.st}")

    # 区分关卡/敌队配置与精灵本身技能：70062/40120 只在 stage，不进御神模型；龙尊连击与御界次元在模型本身
    yushen_model = json.dumps(sp["320509"], ensure_ascii=False)
    longzun_model = sp["319314"]
    check("关卡配置与精灵模型分离: 70062/40120 不在御神模型，龙尊 hits/御界次元在模型",
          "70062" not in yushen_model and "40120" not in yushen_model
          and longzun_model["normal"].get("hits") == 2
          and longzun_model["super"].get("hits") == 3
          and any(t.get("on") == "enemy_death" and "连携储备" in json.dumps(t, ensure_ascii=False)
                  for t in longzun_model.get("triggers", [])),
          "separation failed")

    # 节点 36 Boss stage 已落盘并声明 70062 第3大回合判负规则
    st_path = os.path.join(os.path.dirname(__file__), "..", "sim", "stages", "m5boss.json")
    st = json.load(open(st_path, encoding="utf-8"))
    check("m5boss stage: 含御神/末炎/茜茜/玻丽娅并声明第3大回合判 B 胜",
          [e["sid"] for e in st["enemy"]] == ["320609", "320700", "320661", "320509"]
          and st["rule"]["round_start_winner"] == {"side": "B", "round": 3}
          and st["enemy_panel"]["320509"]["life"] == 93500654,
          str(st.get("rule", {}).get("round_start_winner")))

    # 目标策略 random：固定种子可复现、不同种子可选出不同目标
    def random_targets(seed_r):
        br = Battle(rules, {}, [(0, "318877")], [(4, "321760"), (5, "322380"), (6, "321943")],
                    policy="random", seed=seed_r, max_rounds=1)
        for u in br.units:
            tank(u)
        br.round = 2
        br._take_turn(br.by_side["A"][0])
        return [l for l in br.logs if "[A0]→" in l]
    rt1 = random_targets(1)
    rt1b = random_targets(1)
    rts = {tuple(random_targets(sd)) for sd in range(1, 8)}
    check("目标策略 random: 同种子目标可复现、不同种子产生不同目标",
          rt1 == rt1b and len(rts) > 1, f"unique={len(rts)}")

    # 服务端战斗日志校准：cycle 模式每回合双方各 1 个主行动单位按站位轮转，初始气势按日志注入
    stage_cycle = {"rule": {"type": "newbietraining", "turn_mode": "cycle"},
                   "own_initial_vigour": {"318832": 130, "318910": 150},
                   "enemy_initial_vigour": {"321760": 50, "321943": 150}}
    bc = Battle(rules, stage_cycle, [(0, "318832"), (2, "318910")],
                [(1, "321760"), (5, "321943")], max_rounds=2)
    for u in bc.units:
        tank(u)
    rc = bc.run()
    a_cell0 = [u for u in bc.by_side["A"] if u.cell == 0][0]
    a_cell2 = [u for u in bc.by_side["A"] if u.cell == 2][0]
    b_cell1 = [u for u in bc.by_side["B"] if u.cell == 1][0]
    b_cell5 = [u for u in bc.by_side["B"] if u.cell == 5][0]
    check("cycle 模式: 每回合双方各 1 个主行动单位并按站位轮转",
          bc.turn_mode == "cycle" and rc["rounds"] == 2
          and a_cell0.used.get("_main_turns") == 1 and a_cell2.used.get("_main_turns") == 1
          and b_cell1.used.get("_main_turns") == 1 and b_cell5.used.get("_main_turns") == 1
          and sum(u.used.get("_main_turns", 0) for u in bc.by_side["A"]) == 2
          and sum(u.used.get("_main_turns", 0) for u in bc.by_side["B"]) == 2,
          f"main_turns={[u.used.get('_main_turns') for u in bc.units]}")
    check("cycle 模式: 初始气势达标超杀（含次回合首次主行动）、50 首行动普攻",
          a_cell0.flags.get("初始气势") == 130 and a_cell0.used.get("_supers:1", 0) >= 1
          and a_cell2.used.get("_supers:2", 0) >= 1
          and b_cell1.flags.get("初始气势") == 50 and b_cell1.used.get("_supers:1", 0) == 0
          and b_cell5.used.get("_supers:2", 0) >= 1,
          f"128_super={a_cell0.used.get('_supers:1', 0)} 50_super={b_cell1.used.get('_supers:1', 0)}")
    # 无日志初始气势时沿用星神口径：回气储备消耗 1 层转超杀
    bc.round = 1
    u_tmp = a_cell0
    u_tmp.flags.pop("初始气势", None)
    u_tmp.flags["回气储备"] = 1
    check("opening_turn_kind: 回气储备消耗 1 层补足首回合超杀",
          bc._opening_turn_kind(u_tmp) == "super" and u_tmp.flags.get("回气储备") == 0)
    u_tmp2 = [u for u in bc.by_side["A"] if u.cell == 2][0]
    u_tmp2.flags["初始气势"] = 130
    u_tmp2.flags["回气储备"] = 1
    check("opening_turn_kind: 初始气势130神攻带回气储备消耗1层转超杀",
          bc._opening_turn_kind(u_tmp2) == "super" and u_tmp2.flags.get("回气储备") == 0)
    stage_cycle_b = {"rule": {"type": "newbietraining", "turn_mode": "cycle",
                              "cycle_first_side": "B"},
                     "own_initial_vigour": {"318832": 130},
                     "enemy_initial_vigour": {"321760": 50, "321943": 150}}
    bb = Battle(rules, stage_cycle_b, [(0, "318832"), (2, "318910")],
                [(1, "321760"), (5, "321943")], max_rounds=1)
    for u in bb.units:
        tank(u)
    order = []
    orig_take = bb._take_turn
    def rec_take(u, *args, **kwargs):
        order.append(u.side)
        return orig_take(u, *args, **kwargs)
    bb._take_turn = rec_take
    bb.run()
    check("cycle_first_side=B: 每回合先由敌方主行动再轮到己方",
          bb.cycle_first_side == "B" and order[:2] == ["B", "A"], f"order={order}")
    try:
        Battle(rules, {"rule": {"turn_mode": "bogus"}}, [(0, "318832")], [(4, "321760")])
    except ValueError:
        pass
    else:
        raise AssertionError("未知 turn_mode 应报错")
    try:
        Battle(rules, {"rule": {"cycle_first_side": "C"}}, [(0, "318832")], [(4, "321760")])
    except ValueError:
        pass
    else:
        raise AssertionError("未知 cycle_first_side 应报错")

    # column 目标策略：优先同列站位最前；同列无存活目标时随机存活目标
    bcol = Battle(rules, {}, [(1, "318792")],
                  [(0, "319149"), (4, "319424")], policy="column", seed=1)
    a_col = bcol.by_side["A"][0]
    picked = bcol._pick_targets(a_col, bcol._skill_for(a_col, "normal"))
    check("column 目标策略: 同列优先选站位最靠前目标",
          len(picked) == 1 and picked[0].cell == 4, f"picked={[u.cell for u in picked]}")
    bcol2 = Battle(rules, {}, [(2, "318792")],
                   [(0, "319149"), (4, "319424")], policy="column", seed=1)
    a_col2 = bcol2.by_side["A"][0]
    picked2 = bcol2._pick_targets(a_col2, bcol2._skill_for(a_col2, "normal"))
    check("column 目标策略: 同列无存活目标时从存活敌方选目标",
          len(picked2) == 1 and picked2[0] in bcol2.by_side["B"],
          f"picked={[u.cell for u in picked2]}")

    # 通灵师阵亡后满魂：按通灵技原文改为恢复 20% 生命值并立刻出手
    bt = Battle(rules, {}, [(0, "318792")], [(4, "321760")], max_rounds=2)
    for u in bt.units:
        tank(u)
    sm = bt.by_side["A"][0]
    sm.alive = False
    sm.hp = 0.0
    sm.soul = 10
    bt.round = 1
    bt._gain_soul("A", 2)
    check("通灵师阵亡满魂：恢复20%生命并立刻出手",
          sm.alive and abs(sm.hp - sm.max_hp * 0.2) < 1 and sm.transformed
          and any("阵亡通灵复活" in line for line in bt.logs),
          f"alive={sm.alive} hp={sm.hp:.0f}/{sm.max_hp:.0f} transformed={sm.transformed}")

    # 显式技能索敌模式优先于阵型目标策略（policy=column 时 lowest_power_enemy 仍选战力最低者）
    bmode = Battle(rules, {}, [(0, "320661")],
                   [(0, "317791"), (1, "318156")], policy="column", seed=1)
    att_mode = bmode.by_side["A"][0]
    picked_mode = bmode._pick_targets(att_mode, att_mode.spec["normal"])
    check("显式 lowest_power_enemy 优先于 column 策略",
          len(picked_mode) == 1 and picked_mode[0].sid == "318156",
          f"picked={[u.sid for u in picked_mode]}")

    # 暗黑灵初梦之队回合回魂：仅统计存活且未持有[幻梦成真]的带 tag 精灵
    bd = Battle(rules, {}, [(0, "318792"), (1, "318831"), (2, "318832")],
                [(4, "321760")], max_rounds=1)
    for u in bd.units:
        tank(u)
    dark = [u for u in bd.by_side["A"] if u.sid == "318792"][0]
    hot = [u for u in bd.by_side["A"] if u.sid == "318831"][0]
    duola = [u for u in bd.by_side["A"] if u.sid == "318832"][0]
    hot.flags["幻梦成真"] = 1
    duola.flags["幻梦成真"] = 1
    hot.acted_round = 1
    bd.round = 1
    bd._round_end()
    check("暗黑回合回魂: 计入未持有幻梦成真的存活梦之队",
          dark.soul == 4, f"soul={dark.soul}")

    # 正义携带契约精灵阿洛伊斯时自身与契约各获得 1 次死亡复生50%
    brv = Battle(rules, {}, [(0, "322147"), (1, "319201")], [(4, "321760")])
    for u in brv.units:
        brv._fire("battle_start", u)
    jr = [u for u in brv.by_side["A"] if u.sid == "322147"][0]
    al = [u for u in brv.by_side["A"] if u.sid == "319201"][0]
    check("正义携带阿洛伊斯: 双方各获1次50%死亡复生",
          len(jr.revives) == 1 and jr.revives[0]["pct"] == 0.5
          and len(al.revives) == 1 and al.revives[0]["pct"] == 0.5,
          f"正义={jr.revives} 阿洛伊斯={al.revives}")
    brv2 = Battle(rules, {}, [(0, "322147")], [(4, "321760")])
    for u in brv2.units:
        brv2._fire("battle_start", u)
    jr2 = brv2.by_side["A"][0]
    check("正义未携带阿洛伊斯: 不获死亡复生", len(jr2.revives) == 0, str(jr2.revives))

    # 英雄技团队 +50000 生命应在自身百分比生命倍率之后结算
    bhp = Battle(rules, {"own_panel": {"318156": {"life": 673639}}},
                 [(7, "319278"), (8, "318156")], [(4, "321760")])
    tank(bhp.by_side["A"][0])
    bhp._fire_battle_start()
    milk = [u for u in bhp.by_side["A"] if u.sid == "318156"][0]
    check("英雄技+50000生命在自身生命倍率之后结算",
          abs(milk.max_hp - (673639 * 2 + 50000)) < 1,
          f"maxHp={milk.max_hp}")
    bmult = Battle(rules, {"own_panel": {"318156": {"life": 673639}},
                           "own_panel_mult": {"318156": {"life": 1.5}}},
                   [(7, "319278"), (8, "318156")], [(4, "321760")])
    tank(bmult.by_side["A"][0])
    bmult._fire_battle_start()
    milkm = [u for u in bmult.by_side["A"] if u.sid == "318156"][0]
    check("关卡 own_panel_mult 在面板覆盖后、battle_start 光环前生效",
          abs(milkm.max_hp - (673639 * 1.5 * 2 + 50000)) < 1,
          f"maxHp={milkm.max_hp}")

    # 标准被动：大回合开始恢复满气势（第1大回合除外）→ 首次主行动在 round>=2 也超杀
    bv = Battle(rules, {"rule": {"turn_mode": "cycle"},
                        "own_initial_vigour": {"319314": 130}},
                [(2, "319314")], [(0, "321760")])
    lz = [u for u in bv.by_side["A"] if u.sid == "319314"][0]
    bv.round = 1
    k1 = bv._opening_turn_kind(lz)
    bv.round = 2
    k2 = bv._opening_turn_kind(lz)
    check("标准被动大回合回满气势: 神攻130第1回合普攻、第2回合起超杀",
          lz.round_start_full_vigour and k1 == "normal" and k2 == "super",
          f"r1={k1} r2={k2} flag={lz.round_start_full_vigour}")

    # 首次死亡但被自身死亡复生立即救回：仍触发通灵师首次死亡回魂 +2
    bfd = Battle(rules, {}, [(0, "318792"), (1, "319844")], [(4, "321760")])
    tank(bfd.by_side["B"][0])
    darkm = [u for u in bfd.by_side["A"] if u.sid == "318792"][0]
    milkn = [u for u in bfd.by_side["A"] if u.sid == "319844"][0]
    milkn.hp = 1.0
    bfd._kill(milkn)
    check("首次死亡被复生救回仍回魂+2", darkm.soul == 2 and milkn.alive,
          f"soul={darkm.soul} alive={milkn.alive}")

    # mod_taken 正向上限：受伤提升·40% 最多叠到 150%
    bcap = Battle(rules, {}, [(0, "321760")], [(4, "321760")])
    src = bcap.by_side["A"][0]
    dst = bcap.by_side["B"][0]
    for _ in range(5):
        bcap._do_op({"op": "mod_taken", "who": "target", "v": 0.4, "cap": 1.5},
                    src, {"target": dst}, "cap")
    check("mod_taken 正向叠加受 cap=1.5 限制",
          abs(dst.mod_sum("taken", bcap.round) - 1.5) < 1e-9,
          f"taken={dst.mod_sum('taken', bcap.round)}")

    # 关卡规则：我方打出无法行动时秒杀对手（仅对生效的 stun 目标；免疫者不触发）
    bsk = Battle(rules, {"rule": {"type": "newbietraining", "stun_kill_sides": ["A"]}},
                 [(0, "318831")], [(4, "321760")])
    ask = bsk.by_side["A"][0]
    bsk_target = bsk.by_side["B"][0]
    tank(ask)
    tank(bsk_target)
    bsk._do_op({"op": "stun", "who": "target", "turns": 1}, ask, {"target": bsk_target}, "test")
    check("关卡规则: 我方施加无法行动时秒杀对手",
          (not bsk_target.alive) and bsk_target.hp == 0,
          f"alive={bsk_target.alive} hp={bsk_target.hp} stun={bsk_target.stun}")
    bsk2 = Battle(rules, {"rule": {"type": "newbietraining", "stun_kill_sides": ["A"]}},
                  [(0, "318831")], [(4, "321760")])
    ask2 = bsk2.by_side["A"][0]
    bsk_immune = bsk2.by_side["B"][0]
    tank(ask2)
    tank(bsk_immune)
    bsk_immune.immune_unstoppable = True
    bsk2._do_op({"op": "stun", "who": "target", "turns": 1}, ask2, {"target": bsk_immune}, "test")
    check("关卡规则: 无法行动被免疫时不触发秒杀",
          bsk_immune.alive and bsk_immune.hp == bsk_immune.max_hp and bsk_immune.stun == 0,
          f"alive={bsk_immune.alive} hp={bsk_immune.hp} stun={bsk_immune.stun}")

    # 己方契约兽：面板生命进场 +30%（召唤师本体不叠加）
    bcb = Battle(rules, {"own_panel": {"318832": {"life": 100000}, "318913": {"life": 100000}},
                         "own_contracts": [{"owner": "318913", "contract": "318832"}]},
                 [(0, "318832"), (2, "318913")], [(4, "321760")])
    cbm = [u for u in bcb.by_side["A"] if u.sid == "318832"][0]
    cbo = [u for u in bcb.by_side["A"] if u.sid == "318913"][0]
    check("契约兽进场生命+30%", abs(cbm.max_hp - 130000) < 1e-6,
          f"contract={cbm.max_hp} owner={cbo.max_hp}")
    check("契约召唤师生命不叠加", abs(cbo.max_hp - 100000) < 1e-6, str(cbo.max_hp))

    # 关卡级最大回合与超时判负（逐梦之途 Boss：15回合未击败判B胜）
    btimeout = Battle(rules, {"rule": {"type": "newbietraining", "max_rounds": 1,
                                        "timeout_winner": "B"}},
                      [(0, "318831")], [(4, "321760")], max_rounds=30)
    for u in btimeout.units:
        tank(u)
    rtout = btimeout.run()
    check("关卡 max_rounds 覆盖并支持 timeout_winner=B",
          rtout["winner"] == "B" and rtout["rounds"] == 1,
          f"winner={rtout['winner']} rounds={rtout['rounds']}")

    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
