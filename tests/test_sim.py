#!/usr/bin/env python3
"""sim 自测：`python3 tests/test_sim.py`。

不依赖第三方库。断言：
  - sim/models/ 每只精灵一份模型文件（含整段技能原文 + 可执行模型）；
  - 模型完整度 + 引擎的机械行为（规则生效、开局触发、沉默、复活、连携、受击次数增减伤）；
  - 求解器支持外部输入我方候选池（--own / --own-file / 大池子池上爬山）。
"""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM_DIR = os.path.join(ROOT, "sim")
sys.path.insert(0, SIM_DIR)

import solve as solve_mod  # noqa: E402
from engine import Battle, elem_mult, load_rules, load_stage  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ok  " if cond else " FAIL ") + name + (f"  {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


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

    # --- 5. 开局触发：[集中·全体] 贴到同格（5 号格）的己阵精灵 ---
    b = Battle(rules, stage, base, enemy)
    for u in b.units:
        b._fire("battle_start", u)
    a5 = [u for u in b.by_side["A"] if u.cell == 5][0]
    check("阿瑞斯 [集中] 贴 5 号格", a5.focus_until is not None, a5.name)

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

    # --- 10. 逐只新建的 7 份模型（319666/320933/319993/321715/321717/321299/321300）---
    new7 = ["319666", "320933", "319993", "321715", "321717", "321299", "321300"]
    check("models: 7 只新模型已入 models/", all(x in sp for x in new7))
    check("models: 新模型都有 normal/super/skills",
          all(sp[x].get("normal") and sp[x].get("super") for x in new7))

    # 坎德尔：开战生命 ×1.6
    b = Battle(rules, {}, [(4, "319666")], [(4, "319150")], max_rounds=2)
    kd = [u for u in b.units if u.sid == "319666"][0]
    b._fire("battle_start", kd)
    check("坎德尔: 生命×1.6", abs(kd.max_hp - sp["319666"]["stats"]["life"] * 1.6) < 1,
          str(kd.max_hp))

    # 极耀神女：第 2 大回合 3 次出手（超杀 + 二段连击 2 次额外出手）
    b = Battle(rules, {}, [(4, "321715")], [(4, "319150")], max_rounds=2)
    b.run()
    hits_r2 = [l for l in b.logs if l.startswith("R2 逆时空·极耀神女") and "→" in l]
    check("极耀神女: 第 2 大回合出手 3 次", len(hits_r2) == 3, str(len(hits_r2)))

    # 究：攻击前变成克制目标的属性（神灵 → 神火）
    b = Battle(rules, {}, [(4, "321299")], [(4, "319059")], max_rounds=1)
    jiu = [u for u in b.units if u.sid == "321299"][0]
    en = [u for u in b.units if u.sid == "319059"][0]
    b._fire("before_act", jiu, {"target": en})
    check("究: 攻击前变为克制目标的属性", jiu.attr == "神火", jiu.attr)

    # 维蕾塔：带茧受击累计 600% → 毁灭伤害 + 消耗茧
    b = Battle(rules, {}, [(4, "319993")], [(4, "319150"), (0, "319059"), (3, "319201")], max_rounds=1)
    v = [u for u in b.units if u.sid == "319993"][0]
    v.flags["迷魇缚茧"] = 1
    atk = [u for u in b.units if u.sid == "319150"][0]
    for _ in range(3):
        b._fire("after_damaged", v, {"attacker": atk, "elem": 1.0, "kind": "super",
                                     "skill": {"mult": 2.0}, "mult": 2.0})
    dead = [u.sid for u in b.units if u.side == "B" and not u.alive]
    check("维蕾塔: 600% 触发毁灭伤害并消耗茧", v.flags.get("迷魇缚茧") == 0 and sorted(dead) == ["319059", "319201"],
          f"{dead} {v.flags}")

    # 缪斯：己阵 6 种神属性判定
    b = Battle(rules, {}, [(0, "319150"), (1, "319666"), (2, "320933"), (3, "319993"), (4, "321299"), (5, "320511")],
               [(8, "319059")])
    m = [u for u in b.units if u.sid == "319150"][0]
    check("缪斯: 队伍 6 种神属性 cond 成立", b._cond_ok({"team_attr_kinds_gte": 6}, m, {}))
    b2 = Battle(rules, {}, [(0, "319150"), (1, "319666"), (2, "320933"), (3, "319993"), (4, "321299"), (5, "321715")],
                [(8, "319059")])
    m2 = [u for u in b2.units if u.sid == "319150"][0]
    check("缪斯: 只有 5 种神属性时 cond 不成立", not b2._cond_ok({"team_attr_kinds_gte": 6}, m2, {}))

    # --- 11. 逐只整段建模第 2 批（12 只）---
    batch2 = ["322333", "322332", "322278", "322277", "322177", "322095", "322096",
              "321988", "321984", "321943", "321942", "321939", "321760"]
    check("models: 第 2 批已入 models/", all(x in sp for x in batch2))
    check("models: 第 2 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch2))

    # 魔霸天王：受击前 60% 减伤按 4 次受击计数（每大回合 1 次）
    b = Battle(rules, {}, [(4, "322333")], [(4, "319150")], max_rounds=1)
    att = [u for u in b.units if u.sid == "319150"][0]
    dfd = [u for u in b.units if u.sid == "322333"][0]
    dmg0 = b._damage(att, dfd, sp["319150"]["normal"])
    b._fire("before_damage", dfd, {"attacker": att, "defender": dfd, "mult": 2.0, "elem": 1.0})
    b._fire("before_damage", dfd, {"attacker": att, "defender": dfd, "mult": 2.0, "elem": 1.0})
    dmg1 = b._damage(att, dfd, sp["319150"]["normal"])
    check("魔霸天王: 受伤减少60%且每回合约1次", len(dfd.hit_mods) == 1 and abs(dmg1 / dmg0 - 0.4) < 0.01,
          f"{dfd.hit_mods} {dmg0:.0f}->{dmg1:.0f}")
    for _ in range(4):
        b._hit(att, dfd, sp["319150"]["normal"], "normal")
    check("魔霸天王: 4 次受击后减伤到期", not dfd.hit_mods, str(dfd.hit_mods))

    # 果宝战神：超杀打 1 纵列（3 位）；同纵列回血 2 位 3 次
    b = Battle(rules, {}, [(0, "322278")], [(2, "319059"), (5, "319150"), (8, "319666")], max_rounds=1)
    gb = [u for u in b.units if u.sid == "322278"][0]
    tg = b._pick_targets(gb, sp["322278"]["super"])
    check("果宝战神: 超杀选同纵列 3 位", len(tg) == 3 and len({t.cell % 3 for t in tg}) == 1,
          str([t.cell for t in tg]))
    b._fire("battle_start", gb)
    check("果宝战神: 英雄技光环 +50000 生命", abs(gb.max_hp - sp["322278"]["stats"]["life"] - 50000) < 1,
          str(gb.max_hp))

    # 修诺：纵列位置分支 → 第 1 纵列不触发广域打击，否则目标数 +1
    b = Battle(rules, {}, [(0, "322332")], [(2, "319059"), (5, "319150"), (8, "319666")], max_rounds=1)
    xn = [u for u in b.units if u.sid == "322332"][0]
    b._fire("before_act", xn, {"kind": "super", "target": None})
    check("修诺: 第 1 纵列不给广域打击", not xn.flags.get("wide_strike"))
    b = Battle(rules, {}, [(1, "322332")], [(2, "319059"), (5, "319150"), (8, "319666")], max_rounds=1)
    xn = [u for u in b.units if u.sid == "322332"][0]
    b._fire("before_act", xn, {"kind": "super", "target": None})
    t2 = b._pick_targets(xn, sp["322332"]["super"])
    check("修诺: 非第 1 纵列广域打击 +1 目标", xn.flags.get("wide_strike") == 1 and len(t2) == 3,
          f"{xn.flags} {len(t2)}")

    # 潘多拉：主目标 + 相邻 2 位；带阿瑞斯(322096)时给其集中 + 受伤降低 30% 1 回合
    b = Battle(rules, {}, [(4, "322095"), (0, "322096")], [(4, "319150"), (3, "319059"), (5, "319666")], max_rounds=2)
    pd = [u for u in b.units if u.sid == "322095"][0]
    tp = b._pick_targets(pd, sp["322095"]["super"])
    check("潘多拉: 超杀 3 位（主目标+相邻）", len(tp) == 3 and len({t.cell for t in tp}) == 3,
          str([t.cell for t in tp]))
    ar = [u for u in b.units if u.sid == "322096"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("潘多拉: 给灵初王者阿瑞斯贴集中 + 受伤降低30%",
          ar.focus_until is not None and ar.mod_sum("taken", 1) <= -0.29,
          f"{ar.focus_until} {ar.mod_sum('taken', 1)}")

    # 天鹰阿瑞斯：超杀后给 2 位己阵神草/神水/神火/神无极精灵[连携储备] + 目标灵力枷锁(无法行动 1 次)
    b = Battle(rules, {}, [(0, "322096"), (1, "320511"), (2, "319582")], [(4, "319150")], max_rounds=1)
    ar = [u for u in b.units if u.sid == "322096"][0]
    en = [u for u in b.units if u.sid == "319150"][0]
    for u in b.units:
        b._fire("battle_start", u)
    b.round = 2
    b._take_turn(ar)
    fy = [u for u in b.units if u.sid == "320511"][0]
    als = [u for u in b.units if u.sid == "319582"][0]
    check("天鹰阿瑞斯: 神火友军获连携储备、第 3 位不给、目标灵力枷锁致无法行动",
          fy.flags.get("连携储备") == 1 and ar.flags.get("连携储备") == 1
          and not als.flags.get("连携储备") and en.stun == 1,
          f"{ar.flags} {fy.flags} {als.flags} stun={en.stun}")

    # 幻月绽星·诺雅：超杀给同横排神幻/神无极友军 1 次[连携] → 该友军随后出手
    b = Battle(rules, {}, [(4, "322277"), (3, "322333")], [(4, "319150")], max_rounds=2)
    b.round = 2
    ny = [u for u in b.units if u.sid == "322277"][0]
    b._take_turn(ny)
    acted = [l for l in b.logs if "R2 [灵初]果宝特攻·魔霸天王[A3]" in l and "→" in l]
    check("幻月诺雅: 同横排神幻友军获连携并立刻出手", len(acted) >= 1, str(len(acted)))
    check("幻月诺雅: 降敌阵 2 魂的触发存在",
          any(t.get("on") == "after_damaged" for t in sp["322277"]["triggers"]))

    # 回气储备：第 1 回合也能超杀
    b = Battle(rules, {}, [(0, "321984")], [(4, "319150")], max_rounds=1)
    lh = [u for u in b.units if u.sid == "321984"][0]
    b._take_turn(lh)
    normal_hit = any("x2 " in l for l in b.logs)
    b = Battle(rules, {}, [(0, "321984")], [(4, "319150")], max_rounds=1)
    lh = [u for u in b.units if u.sid == "321984"][0]
    lh.flags["回气储备"] = 1
    b._take_turn(lh)
    super_hit = any("x8 " in l for l in b.logs)
    check("回气储备: 第 1 回合由普攻变超杀", normal_hit and super_hit)

    # 终湮魔誓·路因加德：带 321988 → 生命×2、集中 2 回合；回血后刷新集中
    b = Battle(rules, {}, [(0, "321942"), (1, "321988")], [(4, "319150")], max_rounds=5)
    lx = [u for u in b.units if u.sid == "321942"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("小路因: 带灵初路因加德 → 生命×2 且集中 2 回合",
          abs(lx.max_hp - sp["321942"]["stats"]["life"] * 2) < 1 and lx.focus_until == 2,
          f"{lx.max_hp} {lx.focus_until}")
    b.round = 3
    b._fire("after_heal", lx, {"src": lx})
    check("小路因: 自身回血后刷新集中 2 回合", lx.focus_until == 5, str(lx.focus_until))

    # 天秤正义：生命×3；命运之轮：开局隐身 1 回合
    b = Battle(rules, {}, [(0, "322177"), (1, "321760")], [(4, "319150")], max_rounds=2)
    zy = [u for u in b.units if u.sid == "322177"][0]
    lw = [u for u in b.units if u.sid == "321760"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("天秤正义: 生命×3", abs(zy.max_hp - sp["322177"]["stats"]["life"] * 3) < 1, str(zy.max_hp))
    check("命运之轮: 开局隐身 1 回合", lw.stealth_until == 1, str(lw.stealth_until))

    # --- 12. 逐只整段建模第 3 批（14 只）---
    batch3 = ["320894", "320820", "321660", "321659", "321298", "321761", "320895",
              "321161", "321469", "321355", "322485", "320944", "322484", "321814", "322455"]
    check("models: 第 3 批已入 models/", all(x in sp for x in batch3))
    check("models: 第 3 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch3))

    # 香颂：开局隐身 1 回合 + 敌阵同横排前后端各得[幻奏迷心]
    b = Battle(rules, {}, [(3, "320894")], [(3, "319150"), (4, "319666"), (5, "319059")], max_rounds=1)
    xs = [u for u in b.units if u.sid == "320894"][0]
    for u in b.units:
        b._fire("battle_start", u)
    marked = sorted(u.cell for u in b.units if u.side == "B" and u.flags.get("幻奏迷心"))
    check("香颂: 隐身 1 回合 + 同横排前后端标记", xs.stealth_until == 1 and marked == [3, 5], str(marked))

    # 艾希：超杀给下一位神攻友军[连携储备]；攻击前给目标[疗愈衰减·75%]
    b = Battle(rules, {}, [(0, "321660"), (1, "321298")], [(4, "319150")], max_rounds=2)
    ai = [u for u in b.units if u.sid == "321660"][0]
    lq = [u for u in b.units if u.sid == "321298"][0]
    en = [u for u in b.units if u.sid == "319150"][0]
    b.round = 2
    b._take_turn(ai)
    check("艾希: 下一位神攻友军获连携储备", lq.flags.get("连携储备") == 1, str(lq.flags))
    check("艾希: 攻击前给目标疗愈衰减", len(en.heal_decay) >= 1, str(en.heal_decay))
    en.hp = en.max_hp * 0.5
    before = en.hp
    b._do_op({"op": "heal", "who": "target", "pct": 0.25}, ai, {"target": en}, "t_heal")
    check("艾希: 疗愈衰减把 25% 治疗削到 0", en.hp == before, f"{before:.0f}->{en.hp:.0f}")

    # 力量：超杀后[连击]额外出手 1 次；开局固伤提升 1200
    b = Battle(rules, {}, [(0, "321298")], [(4, "319150")], max_rounds=2)
    ll = [u for u in b.units if u.sid == "321298"][0]
    b._fire("battle_start", ll)
    check("力量: 固伤提升 1200", any(m[0] == "flat" and m[1] == 1200 for m in ll.mods), str(ll.mods))
    b.round = 2
    b._take_turn(ll)
    hits_r2 = [l for l in b.logs if l.startswith("R2 [灵初]曦光圣火·力量") and "→" in l]
    check("力量: 第 2 回合超杀 + 连击共 2 次出手", len(hits_r2) == 2, str(len(hits_r2)))

    # 龙炎：超杀后[生命补给·25%] → 下个大回合开始回血
    b = Battle(rules, {}, [(0, "321161")], [(4, "319150")], max_rounds=3)
    ly = [u for u in b.units if u.sid == "321161"][0]
    b.round = 2
    b._take_turn(ly)
    check("龙炎: 超杀后记生命补给", ly.flags.get("生命补给") == 1, str(ly.flags))
    ly.hp = ly.max_hp * 0.3
    hp_before = ly.hp
    b.round = 3
    b._round_start()
    check("龙炎: 下回合开始回 25% 生命并消耗补给",
          abs(ly.hp - (hp_before + ly.max_hp * 0.25)) < 1 and ly.flags.get("生命补给") == 0,
          f"{ly.hp:.0f}")

    # 塔梨：开局受伤降低 40% + 5 次危机信号；超杀后 100% 灵盾 + 集中 3 回合
    b = Battle(rules, {}, [(0, "321469")], [(4, "319150")], max_rounds=2)
    tl = [u for u in b.units if u.sid == "321469"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("塔梨: 受伤降低40% + 危机信号×5", tl.mod_sum("taken", 1) == -0.4 and tl.flags.get("危机信号") == 5,
          f"{tl.mod_sum('taken', 1)} {tl.flags}")
    b.round = 2
    b._take_turn(tl)
    check("塔梨: 超杀后 100% 灵盾 + 集中 3 回合", abs(tl.shield - tl.max_hp) < 1 and tl.focus_until == 5,
          f"{tl.shield:.0f} {tl.focus_until}")

    # 星绛：超杀后降敌阵 4 魂 + 己阵所有同 sid 星绛获[连携储备] + 1 次 40% 复活
    b = Battle(rules, {}, [(0, "322485"), (1, "322485")], [(4, "319150"), (5, "320511")], max_rounds=2)
    xj = [u for u in b.units if u.sid == "322485"]
    fy = [u for u in b.units if u.sid == "320511"][0]
    fy.st["life"] = 6000000.0
    fy.hp = 6000000.0
    fy.soul = 6
    check("星绛: 1 次 40% 复活", len(xj[0].revives) == 1 and xj[0].revives[0]["pct"] == 0.4)
    b.round = 2
    b._take_turn(xj[0])
    check("星绛: 敌阵 -4 魂 + 同 sid 星绛获连携储备",
          fy.soul == 2 and all(u.flags.get("连携储备") == 1 for u in xj),
          f"soul={fy.soul} {[u.flags for u in xj]}")

    # 修尔：超杀前标记生命上限最高敌人；超杀后龙威断业；固伤提升 1200
    b = Battle(rules, {}, [(0, "320944")], [(4, "319150"), (5, "319666")], max_rounds=2)
    xe = [u for u in b.units if u.sid == "320944"][0]
    top = [u for u in b.units if u.sid == "319150"][0]
    other = [u for u in b.units if u.sid == "319666"][0]
    b._fire("battle_start", xe)
    check("修尔: 固伤提升 1200", any(m[0] == "flat" and m[1] == 1200 for m in xe.mods))
    b.round = 2
    b._take_turn(xe)
    check("修尔: 最高生命目标被标记 + 龙威断业",
          top.flags.get("断业标记") == 1 and not other.flags.get("断业标记") and xe.flags.get("龙威断业") == 1,
          f"{top.flags} {other.flags} {xe.flags}")

    # 维多利亚：伤害提升 40%；带 322455 → 双方全员获[连携储备]
    b = Battle(rules, {}, [(0, "322484"), (1, "322455")], [(4, "319150")], max_rounds=1)
    wd = [u for u in b.units if u.sid == "322484"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("维多利亚: 伤害提升40%（+帝释天光环25%）+ 双方连携储备",
          abs(wd.mod_sum("dealt", 1) - 0.65) < 1e-9 and all(u.flags.get("连携储备") == 1 for u in b.units),
          f"{wd.mod_sum('dealt', 1)} {[u.flags.get('连携储备') for u in b.units]}")

    # 帝释天：超杀后 1 次[连携]+1 次[回气储备]；英雄技光环
    b = Battle(rules, {}, [(0, "322455"), (1, "319666")], [(4, "319150")], max_rounds=2)
    dst = [u for u in b.units if u.sid == "322455"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("帝释天: 英雄技光环 +50000 生命", abs(dst.max_hp - sp["322455"]["stats"]["life"] - 50000) < 1,
          str(dst.max_hp))
    b.round = 2
    b._take_turn(dst)
    check("帝释天: 超杀后得连携 + 回气储备",
          dst.used.get("_links") == 1 and dst.flags.get("回气储备") == 1,
          f"{dst.used.get('_links')} {dst.flags}")

    # 斗战胜佛：二段连击（超杀后额外出手 2 次）+ 第 3 次攻击后灵力枷锁
    b = Battle(rules, {}, [(0, "321814")], [(4, "319150")], max_rounds=2)
    ds = [u for u in b.units if u.sid == "321814"][0]
    en = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", ds)
    b.round = 2
    b._take_turn(ds)
    hits = [l for l in b.logs if l.startswith("R2 [灵初]圣空镇世·斗战胜佛") and "→" in l]
    check("斗战胜佛: 第 2 回合共 3 次出手（超杀+二段连击 2 次）", len(hits) == 3, str(len(hits)))
    check("斗战胜佛: 第 3 次攻击后目标灵力枷锁（无法行动）", en.stun == 1, str(en.stun))

    # --- 13. 逐只整段建模第 4 批（15 只）---
    batch4 = ["321471", "321084", "321085", "320854", "320930", "320934", "320943",
              "321295", "321716", "321579", "320932", "321120", "321121", "321197", "321857"]
    check("models: 第 4 批已入 models/", all(x in sp for x in batch4))
    check("models: 第 4 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch4))

    # 白起：生命×2 + 受伤降低 30%；元素技给己阵所有神光 25% 生命上限盾；超杀后集中 3 回合
    b = Battle(rules, {}, [(0, "321471"), (1, "319150")], [(4, "319666")], max_rounds=2)
    bq = [u for u in b.units if u.sid == "321471"][0]
    ally = [u for u in b.units if u.sid == "319150"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("白起: 生命×2 + 受伤降低30%", abs(bq.max_hp - sp["321471"]["stats"]["life"] * 2) < 1
          and bq.mod_sum("taken", 1) == -0.3, f"{bq.max_hp} {bq.mod_sum('taken', 1)}")
    check("白起: 己阵神光获 25% 生命上限盾（按白起生命算）",
          abs(bq.shield - bq.max_hp * 0.25) < 1 and abs(ally.shield - bq.max_hp * 0.25) < 1,
          f"{bq.shield:.0f} {ally.shield:.0f} {bq.max_hp:.0f}")
    b.round = 2
    b._take_turn(bq)
    check("白起: 超杀后集中 3 回合", bq.focus_until == 5, str(bq.focus_until))

    # 七虹御龙：生命×1.3；超杀后自身与同横排血量最低友军各 50% 生命上限盾；前 3 回合格挡之力 800
    b = Battle(rules, {}, [(0, "321084"), (1, "319666")], [(4, "319150")], max_rounds=2)
    qh = [u for u in b.units if u.sid == "321084"][0]
    mate = [u for u in b.units if u.sid == "319666"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("七虹御龙: 生命×1.3", abs(qh.max_hp - sp["321084"]["stats"]["life"] * 1.3) < 1, str(qh.max_hp))
    b.round = 2
    b._take_turn(qh)
    exp = qh.max_hp * 0.5
    check("七虹御龙: 自身+同横排血最低友军各 50% 生命上限盾",
          abs(qh.shield - exp) < 1 and abs(mate.shield - exp) < 1, f"{qh.shield:.0f} {mate.shield:.0f}")
    b.round = 1
    b._round_start()
    check("七虹御龙: 前 3 回合格挡之力 800", qh.flags.get("格挡之力") == 800, str(qh.flags))

    # 璨金：超杀后横排毁灭伤害合计 300% 双攻最大值（均摊）+ 降敌阵 2 魂
    b = Battle(rules, {}, [(0, "320854")], [(0, "320511"), (4, "321760"), (5, "321943")], max_rounds=2)
    cj = [u for u in b.units if u.sid == "320854"][0]
    e4 = [u for u in b.units if u.sid == "321760"][0]
    e5 = [u for u in b.units if u.sid == "321943"][0]
    fy = [u for u in b.units if u.sid == "320511"][0]
    fy.st["life"] = 9000000.0
    fy.hp = 9000000.0
    fy.soul = 10
    e4.st["life"] = 5000000.0
    e4.hp = e4.max_hp
    b.round = 2
    b._take_turn(cj)
    per = cj.top_atk() * 3.0 / 2
    check("璨金: 目标所在横排均摊 300% 毁灭伤害 + 降 2 魂",
          abs((e4.max_hp - e4.hp) - per) < 1 and (e5.max_hp - e5.hp) > per
          and fy.hp == fy.max_hp and fy.soul == 8,
          f"{e4.max_hp - e4.hp:.0f} vs {per:.0f}; soul={fy.soul}")

    # 双生类：开局免伤 1 次受击 + 超杀 2 目标
    b = Battle(rules, {}, [(0, "320930")], [(4, "319150"), (5, "319666")], max_rounds=1)
    ss = [u for u in b.units if u.sid == "320930"][0]
    b._fire("battle_start", ss)
    t2 = b._pick_targets(ss, sp["320930"]["super"])
    check("双生: 免伤 1 次 + 超杀 2 目标", ss.immune == 1 and len(t2) == 2, f"{ss.immune} {len(t2)}")

    # 乾坤：己阵神灵获免疫 1 次 + 自身再 +1；克制攻击后降敌阵 1 魂
    b = Battle(rules, {}, [(0, "321716"), (1, "319059")], [(4, "320511")], max_rounds=1)
    qk = [u for u in b.units if u.sid == "321716"][0]
    hl = [u for u in b.units if u.sid == "319059"][0]
    fy = [u for u in b.units if u.sid == "320511"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("乾坤: 神灵友军免疫1次、自身免疫2次", hl.immune == 1 and qk.immune == 2,
          f"{hl.immune} {qk.immune}")
    fy.soul = 5
    b._fire("after_hit", qk, {"target": fy, "elem": 1.5})
    check("乾坤: 克制目标后降敌阵 1 魂", fy.soul == 4, str(fy.soul))

    # 隐士：横排毁灭伤害 300% 均摊 + 受伤降低 40%
    b = Battle(rules, {}, [(0, "321579")], [(4, "321760"), (5, "321943")], max_rounds=2)
    ys = [u for u in b.units if u.sid == "321579"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("隐士: 受伤降低40%", ys.mod_sum("taken", 1) == -0.4)
    b.round = 2
    b._take_turn(ys)
    e4 = [u for u in b.units if u.sid == "321760"][0]
    e5 = [u for u in b.units if u.sid == "321943"][0]
    per = ys.top_atk() * 3.0 / 2
    check("隐士: 横排毁灭伤害均摊 300%",
          abs((e5.max_hp - e5.hp) - per) < 1 and (e4.max_hp - e4.hp) > per,
          f"{e5.max_hp - e5.hp:.0f} vs {per:.0f}")

    # 恋人：固伤提升 1200；超杀前给目标疗愈衰减 100%
    b = Battle(rules, {}, [(0, "320932")], [(4, "319150")], max_rounds=2)
    lr = [u for u in b.units if u.sid == "320932"][0]
    en = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", lr)
    check("恋人: 固伤提升1200", any(m[0] == "flat" and m[1] == 1200 for m in lr.mods))
    b.round = 2
    b._take_turn(lr)
    check("恋人: 超杀前给目标疗愈衰减100%", len(en.heal_decay) >= 1 and en.heal_decay[0][0] == 1.0,
          str(en.heal_decay))

    # 战车：打神盾/神平衡→战意激增；否则→二段连击
    b = Battle(rules, {}, [(0, "321120")], [(4, "319150")], max_rounds=2)
    zc = [u for u in b.units if u.sid == "321120"][0]
    b.round = 2
    b._take_turn(zc)
    check("战车: 打神平衡目标得战意激增（不给连击）",
          zc.flags.get("战意激增·400%") == 1 and not zc.flags.get("_extra_used:2"), str(zc.flags))
    b = Battle(rules, {}, [(0, "321120")], [(4, "321299")], max_rounds=2)
    zc = [u for u in b.units if u.sid == "321120"][0]
    b.round = 2
    b._take_turn(zc)
    hits = [l for l in b.logs if l.startswith("R2 [灵初]铁驭征伐·战车") and "→" in l]
    check("战车: 打非神盾/神平衡目标→二段连击 3 次出手", len(hits) == 3, str(len(hits)))

    # 奇迹黯影·修尔：超杀前给目标疗愈衰减 45%
    b = Battle(rules, {}, [(0, "321121")], [(4, "319150")], max_rounds=2)
    xe = [u for u in b.units if u.sid == "321121"][0]
    en = [u for u in b.units if u.sid == "319150"][0]
    b.round = 2
    b._take_turn(xe)
    check("奇迹修尔: 超杀前目标疗愈衰减45%",
          len(en.heal_decay) >= 1 and en.heal_decay[0][0] == 0.45, str(en.heal_decay))

    # 斐希司：生命×1.65；解神·亦：初始 1 次 50% 复活 + 超杀后再给 1 次
    b = Battle(rules, {}, [(0, "321197"), (1, "321857")], [(4, "319150")], max_rounds=2)
    fx = [u for u in b.units if u.sid == "321197"][0]
    js = [u for u in b.units if u.sid == "321857"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("斐希司: 生命×1.65", abs(fx.max_hp - sp["321197"]["stats"]["life"] * 1.65) < 1, str(fx.max_hp))
    check("解神亦: 初始 1 次 50% 复活", len(js.revives) == 1 and js.revives[0]["pct"] == 0.5)
    b.round = 2
    b._take_turn(js)
    check("解神亦: 超杀后再获 1 次 50% 复活", len(js.revives) == 2, str(len(js.revives)))

    # --- 14. 逐只整段建模第 5 批（15 只）---
    batch5 = ["321195", "321858", "318778", "321262", "321580", "321196", "321261",
              "321263", "321856", "322178", "322228", "321980", "320853", "320855", "321353"]
    check("models: 第 5 批已入 models/", all(x in sp for x in batch5))
    check("models: 第 5 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch5))

    # 神源神女：生命×1.65
    b = Battle(rules, {}, [(0, "321195")], [(4, "321760")], max_rounds=1)
    sn = [u for u in b.units if u.sid == "321195"][0]
    b._fire("battle_start", sn)
    check("神源神女: 生命×1.65", abs(sn.max_hp - sp["321195"]["stats"]["life"] * 1.65) < 1, str(sn.max_hp))

    # 解神·赤：初始 1 次 50% 复活 + 超杀后每击再获 1 次（共 3 次）
    b = Battle(rules, {}, [(0, "321858")], [(4, "321760")], max_rounds=2)
    ch = [u for u in b.units if u.sid == "321858"][0]
    check("解神赤: 初始 1 次 50% 复活", len(ch.revives) == 1 and ch.revives[0]["pct"] == 0.5)
    b.round = 2
    b._take_turn(ch)
    check("解神赤: 超杀后 +1 次 50% 复活", len(ch.revives) == 2, str(len(ch.revives)))

    # 诺亚：2/3 目标；击杀降敌阵 1 魂；死亡→下回合满血复活→获 1 次连携
    check("诺亚: 普攻 2 目标 / 超杀 3 目标",
          sp["318778"]["normal"]["targets"] == 2 and sp["318778"]["super"]["targets"] == 3)
    b = Battle(rules, {}, [(0, "318778")], [(4, "321760"), (5, "320511")], max_rounds=2)
    noah = [u for u in b.units if u.sid == "318778"][0]
    victim = [u for u in b.units if u.sid == "321760"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9000000.0
    sm.soul = 5
    victim.hp = 1.0
    b.round = 1
    b._take_turn(noah)
    check("诺亚: 击杀后降敌阵 1 魂（含首次死亡 +2）", not victim.alive and sm.soul == 6, str(sm.soul))
    b._kill(noah)
    check("诺亚: 死亡后下回合前不在场", not noah.alive)
    b.round = 2
    b._round_start()
    check("诺亚: 时光回溯满血复活且获 1 次连携",
          noah.alive and abs(noah.hp - noah.max_hp) < 1 and noah.used.get("_links", 0) == 1,
          f"{noah.alive} {noah.hp:.0f} {noah.used}")

    # 蜜蕊可：超杀后给血量最低友军回自身 50% 生命（3 次）
    b = Battle(rules, {}, [(0, "321262"), (1, "321760")], [(4, "321943")], max_rounds=2)
    mrk = [u for u in b.units if u.sid == "321262"][0]
    ally = [u for u in b.units if u.sid == "321760"][0]
    ally.hp = 100000.0
    b.round = 2
    b._take_turn(mrk)
    check("蜜蕊可: 超杀后最低血友军回自身50%生命",
          abs(ally.hp - (100000.0 + mrk.max_hp * 0.5)) < 1, f"{ally.hp:.0f}")

    # 夕：进战 100% 灵盾 + 受伤-40%；超杀后 +50% 灵盾（3 次）、己阵魂 +4、集中 2 回合
    b = Battle(rules, {}, [(0, "321580"), (1, "320511")], [(4, "321760")], max_rounds=3)
    xi = [u for u in b.units if u.sid == "321580"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.soul = 0
    for u in b.units:
        b._fire("battle_start", u)
    check("夕: 进战 100% 灵盾 + 受伤-40%",
          abs(xi.shield - xi.max_hp) < 1 and xi.mod_sum("taken", 1) == -0.4, f"{xi.shield:.0f}")
    b.round = 2
    b._take_turn(xi)
    check("夕: 超杀后 +50% 灵盾 + 己阵魂+4 + 集中 2 回合",
          abs(xi.shield - xi.max_hp * 1.5) < 1 and sm.soul == 4 and xi.focus_until == 4,
          f"{xi.shield:.0f} soul={sm.soul} focus={xi.focus_until}")
    b.round = 3
    b._take_turn(xi)
    check("夕: 已有集中时不重复获得（集中不延长）", xi.focus_until == 4, str(xi.focus_until))

    # 阿瑞斯：受伤-45%；前 3 回合开始回 80% 生命；超杀后 +200 格挡之力
    b = Battle(rules, {}, [(0, "321196")], [(4, "321760")], max_rounds=2)
    ars = [u for u in b.units if u.sid == "321196"][0]
    for u in b.units:
        b._fire("battle_start", u)
    ars.hp = ars.max_hp * 0.1
    b.round = 1
    b._round_start()
    check("阿瑞斯: 受伤-45% + 回合开始回80%生命",
          ars.mod_sum("taken", 1) == -0.45 and abs(ars.hp - ars.max_hp * 0.9) < 1,
          f"{ars.mod_sum('taken',1)} {ars.hp:.0f}")
    b.round = 2
    b._take_turn(ars)
    check("阿瑞斯: 超杀后 +200 格挡之力", ars.flags.get("格挡之力") == 200, str(ars.flags))

    # 路西法：初始 1 次 50% 复活；超杀后目标灵力枷锁（无法行动）；攻击前降目标格挡之力 400；己阵神火≥2 → 同横排首位敌阵受伤+80%
    b = Battle(rules, {}, [(3, "321856"), (4, "321984")], [(4, "321760"), (0, "321943")], max_rounds=2)
    lxf = [u for u in b.units if u.sid == "321856"][0]
    front = [u for u in b.units if u.sid == "321760"][0]
    for u in b.units:
        b._fire("battle_start", u)
    front.st["life"] = 9000000.0
    front.hp = 9000000.0
    check("路西法: 己阵神火≥2 → 同横排首位敌阵受伤+80% + 初始 1 次复活",
          front.mod_sum("taken", 1) == 0.8 and len(lxf.revives) == 1,
          f"{front.mod_sum('taken',1)} {len(lxf.revives)}")
    b.round = 2
    b._take_turn(lxf)
    stunned = [u for u in b.by_side["B"] if u.stun == 1 and u.flags.get("格挡之力") == -400]
    check("路西法: 超杀后目标无法行动 + 攻击前目标格挡之力 -400",
          len(stunned) == 1, str([(u.sid, u.stun, u.flags) for u in b.by_side["B"]]))

    # 碎空：2 次 100% 复活；超杀后 +1 次；英雄技属性光环；神幻/神无极≥4 恢复生命后全阵暴伤+40%
    b = Battle(rules, {}, [(0, "322178"), (1, "322228"), (2, "321195"), (3, "322332")], [(4, "321760")], max_rounds=2)
    sk = [u for u in b.units if u.sid == "322178"][0]
    check("碎空: 初始 2 次 100% 复活", sk.revives and sk.revives[0]["pct"] == 1.0 and sk.revives[0]["times"] == 2,
          str(sk.revives))
    for u in b.units:
        b._fire("battle_start", u)
    check("碎空: 英雄技光环 五维+50000 / 伤害+25% / 受伤-20%",
          sk.st["pa"] == sp["322178"]["stats"]["pa"] + 50000 and sk.mod_sum("dealt", 1) == 0.25
          and sk.mod_sum("taken", 1) == -0.2, f"{sk.st['pa']} {sk.mod_sum('dealt',1)} {sk.mod_sum('taken',1)}")
    b._fire("after_heal", sk, {})
    check("碎空: 神幻/神无极≥4 恢复生命后全阵暴伤提升40%",
          all(u.flags.get("暴伤提升·40%") == 1 for u in b.by_side["A"]), str(sk.flags))
    b.round = 2
    b._take_turn(sk)
    check("碎空: 超杀后 +1 次 100% 复活", sum(x["times"] for x in sk.revives) == 3, str(sk.revives))

    # 卡拉：1 次 50% 复活；超杀后 +1 次复活、2 次糖衣恶咒、降敌阵 3 魂；受非克制攻击后降敌阵 1 魂
    b = Battle(rules, {}, [(0, "322228")], [(4, "321760"), (5, "320511")], max_rounds=2)
    kl = [u for u in b.units if u.sid == "322228"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9000000.0
    sm.soul = 10
    check("卡拉: 初始 1 次 50% 复活", len(kl.revives) == 1)
    b.round = 2
    b._take_turn(kl)
    check("卡拉: 超杀后 +1 次复活 + 2 次糖衣恶咒 + 降 3 魂",
          len(kl.revives) == 2 and kl.flags.get("糖衣恶咒") == 2 and sm.soul == 7,
          f"{len(kl.revives)} {kl.flags} {sm.soul}")
    b._fire("after_damaged", kl, {"elem": 1.0})
    check("卡拉: 受非克制攻击后降敌阵 1 魂", sm.soul == 6, str(sm.soul))
    b._fire("after_damaged", kl, {"elem": 1.5})
    check("卡拉: 受克制攻击不降魂", sm.soul == 6, str(sm.soul))

    # 阿里阿德涅：超杀后 +1 次 50% 复活 + 目标灵力迷惑（下回合打自己）；神攻友军 全伤提升·3000；回合结束 凛冬灵力+1
    b = Battle(rules, {}, [(0, "321980"), (1, "321814")], [(4, "321760")], max_rounds=2)
    al = [u for u in b.units if u.sid == "321980"][0]
    atk_ally = [u for u in b.units if u.sid == "321814"][0]
    foe = [u for u in b.units if u.sid == "321760"][0]
    for u in b.units:
        b._fire("battle_start", u)
    check("阿里阿德涅: 己阵神攻获全伤提升·3000", atk_ally.flags.get("全伤提升·3000") == 1, str(atk_ally.flags))
    b.round = 2
    b._take_turn(al)
    check("阿里阿德涅: 超杀后 +1 次 50% 复活 + 目标灵力迷惑",
          len(al.revives) == 1 and foe.confuse == 1, f"{len(al.revives)} {foe.confuse}")
    foe_hp0 = foe.hp
    b._take_turn(foe)
    check("阿里阿德涅: 灵力迷惑目标下次出手打自己",
          foe.confuse == 0 and foe.hp < foe_hp0, f"{foe.confuse} {foe.hp:.0f}/{foe_hp0:.0f}")
    b._round_end()
    check("阿里阿德涅: 回合结束获 1 点凛冬灵力", al.flags.get("凛冬灵力") == 1, str(al.flags))

    # 乐蒂：无死亡→同横排/同纵列获 40% 复活；有死亡→最低血 6 位回自身 30% 生命；咒缚之力≥200→+100 万生命
    b = Battle(rules, {}, [(0, "320853"), (1, "321760"), (8, "321943")], [(4, "322228")], max_rounds=2)
    lt = [u for u in b.units if u.sid == "320853"][0]
    a1 = [u for u in b.units if u.sid == "321760"][0]
    a8 = [u for u in b.units if u.sid == "321943"][0]
    b.round = 2
    b._take_turn(lt)
    check("乐蒂: 无死亡时自身与同横排/同纵列友军获 40% 复活，不同排不同列不获",
          len(lt.revives) == 1 and lt.revives[0]["pct"] == 0.4
          and len(a1.revives) == 1 and len(a8.revives) == 0,
          f"{len(lt.revives)} {len(a1.revives)} {len(a8.revives)}")
    b._kill(a8)
    lt.hp = lt.max_hp * 0.1
    a1.hp = a1.max_hp * 0.5
    b.round = 3
    b._take_turn(lt)
    check("乐蒂: 有死亡时最低血友军回自身30%生命（不再发复活）",
          abs(lt.hp - (lt.max_hp * 0.1 + lt.max_hp * 0.3)) < 1 and len(lt.revives) == 1,
          f"{lt.hp:.0f}/{lt.max_hp:.0f} {len(lt.revives)}")
    lt.hp = 1.0
    lt.flags["咒缚之力"] = 200
    b._fire("battle_start", lt)
    check("乐蒂: 咒缚之力≥200 进战额外 +1000000 生命",
          abs(lt.hp - (1.0 + 1000000.0)) < 1, f"{lt.hp:.0f}")
    check("乐蒂: 三只同技能模型都在", all(sp[x]["normal"]["mult"] == 2.0 and sp[x]["super"]["mult"] == 2.0
                                       for x in ("320853", "320855", "321353")))

    # --- 15. 逐只整段建模第 6 批（15 只）---
    batch6 = ["321569", "321581", "320896", "321901", "321607", "321608", "321982",
              "320851", "320852", "321160", "321468", "321472", "318871", "322380", "321661"]
    check("models: 第 6 批已入 models/", all(x in sp for x in batch6))
    check("models: 第 6 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch6))

    # 奈非利塔：受伤-30%
    b = Battle(rules, {}, [(0, "321569")], [(4, "321760")], max_rounds=1)
    nf = [u for u in b.units if u.sid == "321569"][0]
    b._fire("battle_start", nf)
    check("奈非利塔: 受伤-30%", nf.mod_sum("taken", 1) == -0.3)

    # 噩礼丝：免疫1次；前3回合开始给敌阵血最高+2 雷涌（横排速度优再给同排首位+2）；超杀后横排合计+3 雷涌、目标按层数吃毁灭伤害
    b = Battle(rules, {}, [(0, "320896")], [(0, "321760")], max_rounds=2)
    el = [u for u in b.units if u.sid == "320896"][0]
    foe = [u for u in b.units if u.sid == "321760"][0]
    foe.st["life"] = 20000000.0
    foe.hp = 20000000.0
    b._fire("battle_start", el)
    check("噩礼丝: 进战免疫1次", el.immune == 1)
    b.round = 1
    b._round_start()
    check("噩礼丝: 回合开始血最高敌+2 雷涌 + 横排速度优给首位敌+2",
          foe.flags.get("惊霆雷涌") == 4, str(foe.flags))
    b.round = 2
    hp0 = foe.hp
    b._fire("after_act", el, {"kind": "super", "target": foe})
    exp = el.top_atk() * 7
    check("噩礼丝: 超杀后横排合计+3 雷涌（共7层）且目标吃 7×100% 双攻毁灭伤害",
          foe.flags.get("惊霆雷涌") == 7 and abs((hp0 - foe.hp) - exp) < 3,
          f"{foe.flags} {hp0 - foe.hp:.0f} vs {exp:.0f}")

    # 启：超杀前目标 +2 强化消除；超杀后 100% 灵盾 + 钥启神光
    b = Battle(rules, {}, [(0, "321607")], [(4, "321760")], max_rounds=2)
    qi = [u for u in b.units if u.sid == "321607"][0]
    foe = [u for u in b.units if u.sid == "321760"][0]
    b.round = 2
    b._take_turn(qi)
    check("启: 超杀前目标+2强化消除 + 超杀后100%灵盾 + 钥启神光",
          foe.flags.get("强化消除") == 2 and abs(qi.shield - qi.max_hp) < 1
          and qi.flags.get("钥启神光") == 1,
          f"{foe.flags} {qi.shield:.0f} {qi.flags}")

    # 薇斯佩拉：生命×3；英雄技光环；神火/神无极≥5 时 神火友军 血冠眷属 + 自身 万血之冠
    b = Battle(rules, {}, [(0, "321982"), (1, "321195"), (2, "322332"), (3, "321943"), (4, "321814")],
               [(4, "321760")], max_rounds=1)
    wsp = [u for u in b.units if u.sid == "321982"][0]
    fire_ally = [u for u in b.units if u.sid == "321943"][0]
    wuji_ally = [u for u in b.units if u.sid == "321195"][0]
    b._fire("battle_start", wsp)
    check("薇斯佩拉: 生命×3 + 英雄技光环",
          abs(wsp.max_hp - (sp["321982"]["stats"]["life"] * 3.0 + 50000)) < 1
          and wsp.mod_sum("dealt", 1) == 0.25 and wsp.mod_sum("taken", 1) == -0.2,
          f"{wsp.max_hp:.0f} {wsp.mod_sum('dealt',1)} {wsp.mod_sum('taken',1)}")
    check("薇斯佩拉: 神火/神无极≥5 → 神火获血冠眷属、自身万血之冠",
          fire_ally.flags.get("血冠眷属") == 1 and wsp.flags.get("万血之冠") == 1
          and wsp.flags.get("血冠眷属") == 1 and not wuji_ally.flags.get("血冠眷属"),
          f"{fire_ally.flags} {wsp.flags} {wuji_ally.flags}")
    b = Battle(rules, {}, [(0, "321982"), (1, "321195")], [(4, "321760")], max_rounds=1)
    wsp = [u for u in b.units if u.sid == "321982"][0]
    b._fire("battle_start", wsp)
    check("薇斯佩拉: 神火/神无极不足5时不触发", not wsp.flags.get("万血之冠"), str(wsp.flags))

    # 卡雅：伤害+20%；英雄技光环；神速≥4 → 战力最高2位 圣庭之种；超杀前横排最前神速 圣庭之种；超杀后吸2魂；受伤后降2魂×3
    own5 = [(0, "320851"), (1, "320896"), (2, "320932"), (3, "321980"), (4, "321858")]
    b = Battle(rules, {}, own5, [(4, "321760"), (5, "320511")], max_rounds=2)
    ky = [u for u in b.units if u.sid == "320851"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9000000.0
    sm.soul = 10
    front_speed = [u for u in b.units if u.sid == "320896"][0]
    b._fire("battle_start", ky)
    top2 = sorted([u for u in b.by_side["A"]], key=lambda u: -u.power)[:2]
    check("卡雅: 伤害+20% + 神速≥4 战力最高2位获圣庭之种",
          abs(ky.mod_sum("dealt", 1) - 0.45) < 1e-9 and all(u.flags.get("圣庭之种") == 1 for u in top2),
          f"{ky.mod_sum('dealt',1)} {[(u.sid,u.flags.get('圣庭之种')) for u in b.by_side['A']]}")
    b.round = 2
    b._take_turn(ky)
    check("卡雅: 超杀前同横排最前神速获圣庭之种 + 超杀后吸2魂",
          front_speed.flags.get("圣庭之种", 0) >= 1 and sm.soul == 8,
          f"{front_speed.flags} {sm.soul}")
    b._fire("after_damaged", ky, {"elem": 1.0})
    check("卡雅: 受伤后降2魂", sm.soul == 6, str(sm.soul))

    # 帝释天：超杀后-2魂；前3回合开始 team_tag 站位最前2 固伤降低2000、最后2 固伤提升2000
    b = Battle(rules, {}, [(0, "321160"), (4, "321196"), (8, "321121")], [(4, "321760"), (5, "320511")], max_rounds=2)
    ds = [u for u in b.units if u.sid == "321160"][0]
    a4 = [u for u in b.units if u.sid == "321196"][0]
    a8 = [u for u in b.units if u.sid == "321121"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9000000.0
    sm.soul = 10
    b.round = 1
    b._round_start()
    ft = lambda u: sum(v for k, v, until in u.mods if k == "flat_taken")
    fd = lambda u: sum(v for k, v, until in u.mods if k == "flat")
    check("帝释天: 站位最前2 固伤降低2000、最后2 固伤提升2000",
          ft(ds) == 2000 and ft(a4) == 2000 and fd(a8) == 2000 and fd(a4) == 2000 and fd(ds) == 0,
          f"{ft(ds)} {ft(a4)} {fd(a4)} {fd(a8)} {fd(ds)}")
    b.round = 2
    b._take_turn(ds)
    check("帝释天: 超杀后降敌阵2魂", sm.soul == 8, str(sm.soul))

    # 小亚咪：超杀前 疗愈衰减45%；克制攻击后降敌1魂；超杀后连击（额外出手1次）
    b = Battle(rules, {}, [(0, "321468")], [(4, "322380"), (5, "320511")], max_rounds=2)
    ya = [u for u in b.units if u.sid == "321468"][0]
    foe = [u for u in b.units if u.sid == "322380"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 30000000.0
    sm.soul = 10
    foe.st["life"] = 20000000.0
    foe.hp = 20000000.0
    b.round = 2
    b._take_turn(ya)
    hits = [l for l in b.logs if "→" in l and "[A0]" in l]
    check("小亚咪: 超杀前疗愈衰减45% + 连击共2次出手 + 两次克制各降1魂",
          foe.heal_decay and foe.heal_decay[0][0] == 0.45 and len(hits) == 2 and sm.soul == 8,
          f"{foe.heal_decay} hits={len(hits)} soul={sm.soul}")
    b._fire("after_hit", ya, {"target": foe, "elem": 1.0})
    check("小亚咪: 非克制攻击不降魂", sm.soul == 8, str(sm.soul))

    # 爱心：吸收敌阵魂=存活灵初梦之队数量（≤5）；受非克制攻击后+1魂
    b = Battle(rules, {}, [(0, "318871"), (1, "318875"), (2, "318831"), (9, "320511")],
               [(4, "321760"), (5, "320511")], max_rounds=2)
    ax = [u for u in b.units if u.sid == "318871"][0]
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    sm_b.hp = sm_b.st["life"] = 9000000.0
    sm_b.soul = 10
    sm_a.soul = 0
    b.round = 2
    b._take_turn(ax)
    check("爱心: 超杀后按存活灵初梦之队数吸敌阵3魂", sm_b.soul == 7, str(sm_b.soul))
    b._fire("after_damaged", ax, {"elem": 1.0})
    check("爱心: 受非克制攻击后自身+1魂", sm_a.soul == 1, str(sm_a.soul))

    # 倒吊人：受伤-60%
    b = Battle(rules, {}, [(0, "322380")], [(4, "321760")], max_rounds=1)
    dd = [u for u in b.units if u.sid == "322380"][0]
    b._fire("battle_start", dd)
    check("倒吊人: 受伤-60%", dd.mod_sum("taken", 1) == -0.6)

    # 次元龙尊：生命×1.6 + 光环；超杀后集中3回合 + 3次免伤（各3次）；受伤但血未掉降敌阵4魂（每回合2次）
    b = Battle(rules, {}, [(0, "321661")], [(4, "321760"), (5, "320511")], max_rounds=3)
    cl = [u for u in b.units if u.sid == "321661"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9000000.0
    sm.soul = 10
    b._fire("battle_start", cl)
    check("次元龙尊: 生命×1.6 + 英雄技光环",
          abs(cl.max_hp - (sp["321661"]["stats"]["life"] * 1.6 + 50000)) < 1
          and cl.mod_sum("dealt", 1) == 0.25 and cl.mod_sum("taken", 1) == -0.2,
          f"{cl.max_hp:.0f} {cl.mod_sum('dealt',1)} {cl.mod_sum('taken',1)}")
    b.round = 2
    b._take_turn(cl)
    check("次元龙尊: 超杀后集中3回合 + 3次免伤",
          cl.focus_until == 5 and cl.immune == 3, f"{cl.focus_until} {cl.immune}")
    b._fire("after_damaged", cl, {"hp_loss": 0.0})
    b._fire("after_damaged", cl, {"hp_loss": 0.0})
    b._fire("after_damaged", cl, {"hp_loss": 0.0})
    check("次元龙尊: 血未掉时降敌阵4魂（每回合2次）", sm.soul == 2, str(sm.soul))
    b._fire("after_damaged", cl, {"hp_loss": 500.0})
    check("次元龙尊: 血掉了不降魂", sm.soul == 2, str(sm.soul))

    # --- 16. 逐只整段建模第 7 批（15 只）---
    batch7 = ["322180", "322425", "320477", "321122", "321758", "320375", "320377",
              "321508", "321565", "319371", "319373", "319560", "320230", "321424", "321427"]
    check("models: 第 7 批已入 models/", all(x in sp for x in batch7))
    check("models: 第 7 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch7))
    check("tags: 321122 带灵初奇迹团队/五王",
          sp["321122"].get("tags") == ["灵初奇迹团队", "灵初奇迹五王"])

    # 322180 至高王者·龙尊：生命×2、伤害+50%；超杀横排 3 位各 150%
    b = Battle(rules, {}, [(0, "322180")], [(0, "321760"), (1, "322380"), (2, "321814")], max_rounds=2)
    wl = [u for u in b.units if u.sid == "322180"][0]
    b._fire("battle_start", wl)
    check("至高王者龙尊: 生命×2 + 伤害+50%",
          abs(wl.max_hp - sp["322180"]["stats"]["life"] * 2.0) < 1 and wl.mod_sum("dealt", 1) == 0.5,
          f"{wl.max_hp:.0f} {wl.mod_sum('dealt',1)}")
    b.round = 2
    b._take_turn(wl)
    hits7 = [l for l in b.logs if "[A0]→" in l]
    check("至高王者龙尊: 超杀打整横排 3 位（合计 450% 均摊各 150%）", len(hits7) == 3, str(hits7))

    # 322425 冰灵王：受伤-60%（6回合×3）、100%灵盾×3、英雄技光环
    b = Battle(rules, {}, [(0, "322425"), (1, "321760")], [(4, "321760")], max_rounds=2)
    fy = [u for u in b.units if u.sid == "322425"][0]
    mate = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    b._fire("battle_start", fy)
    b.round = 2
    b._take_turn(fy)
    check("冰灵王: 受伤-60%（叠加光环-20%）+ 100%灵盾 + 全队光环",
          abs(fy.mod_sum("taken", 2) - (-0.8)) < 1e-9 and abs(fy.shield - fy.max_hp) < 1
          and mate.mod_sum("dealt", 2) == 0.25,
          f"{fy.mod_sum('taken',2)} {fy.shield:.0f}/{fy.max_hp:.0f} {mate.mod_sum('dealt',2)}")

    # 320477 维蕾塔：超杀+迷魇缚茧，累计 600% → 每横排最前 4.5×双攻最大值毁灭伤害
    b = Battle(rules, {}, [(0, "320477")], [(0, "321760"), (1, "322380"), (3, "321943"), (6, "321814")], max_rounds=2)
    vl = [u for u in b.units if u.sid == "320477"][0]
    for u in b.by_side["B"]:
        u.st["life"] = 2e7; u.hp = 2e7
    b.round = 2
    b._take_turn(vl)
    check("维蕾塔: 超杀后获 1 层迷魇缚茧", vl.flags.get("迷魇缚茧") == 1, str(vl.flags))
    fronts = [u for u in b.by_side["B"] if u.cell in (0, 3, 6)]
    backs = [u for u in b.by_side["B"] if u.cell in (1,)]
    hp0 = {u.uid: u.hp for u in b.by_side["B"]}
    for _ in range(3):
        b._fire("after_damaged", vl, {"mult": 2.0, "hp_loss": 0.0})
    exp = vl.top_atk() * 4.5
    check("维蕾塔: 累计600%触发各横排最前吃 4.5×双攻最大值毁灭伤害并清层",
          all(abs((hp0[u.uid] - u.hp) - exp) < 3 for u in fronts)
          and hp0[backs[0].uid] == backs[0].hp
          and vl.flags.get("迷魇缚茧", 0) == 0 and vl.flags.get("cum_hit", 0) == 0,
          f"{[hp0[u.uid]-u.hp for u in fronts]} exp={exp:.0f} {vl.flags}")

    # 321122 诺亚：灵初奇迹团队≥5 → 全队变神无极；前3回合开始暴击蓄力+25%复活
    own6 = [(0, "321122"), (1, "321196"), (2, "321161"), (3, "321121"), (4, "321160")]
    b = Battle(rules, {}, own6, [(4, "321760")], max_rounds=4)
    ny = [u for u in b.units if u.sid == "321122"][0]
    b._fire("battle_start", ny)
    check("诺亚: 灵初奇迹团队≥5 → 己阵灵初奇迹团队全变神无极",
          all(u.attr == "神无极" for u in b.by_side["A"]),
          str([(u.sid, u.attr) for u in b.by_side["A"]]))
    b.round = 1; b._round_start()
    check("诺亚: 第1回合开始获暴击蓄力 + 25%复活",
          ny.flags.get("暴击蓄力") == 1 and ny.revives and ny.revives[-1]["pct"] == 0.25
          and ny.revives[-1]["times"] == 1, f"{ny.flags} {ny.revives}")
    b._kill(ny)
    check("诺亚: 25%复活生效", ny.alive and abs(ny.hp - ny.max_hp * 0.25) < 1, f"{ny.alive} {ny.hp:.0f}")
    b2 = Battle(rules, {}, [(0, "321122"), (1, "321196"), (2, "321161"), (3, "321121"), (4, "321760")],
                [(4, "321760")], max_rounds=1)
    ny2 = [u for u in b2.units if u.sid == "321122"][0]
    b2._fire("battle_start", ny2)
    check("诺亚: 灵初奇迹团队不足5位不变属性",
          ny2.attr == "神光" and all(u.attr != "神无极" for u in b2.by_side["A"]))

    # 321758 次元：生命×1.6、光环、超杀集中3回合+免伤3、护盾全吸收降4魂(每回合2次)
    b = Battle(rules, {}, [(0, "321758")], [(4, "321760"), (5, "320511")], max_rounds=3)
    cy = [u for u in b.units if u.sid == "321758"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9e6; sm.soul = 10
    b._fire("battle_start", cy)
    check("清泉次元: 生命×1.6 + 光环",
          abs(cy.max_hp - (sp["321758"]["stats"]["life"] * 1.6 + 50000)) < 1
          and cy.mod_sum("dealt", 1) == 0.25 and cy.mod_sum("taken", 1) == -0.2)
    b.round = 2
    b._take_turn(cy)
    check("清泉次元: 超杀后集中3回合 + 3次免伤",
          cy.focus_until == 5 and cy.immune == 3, f"{cy.focus_until} {cy.immune}")
    for _ in range(3):
        b._fire("after_damaged", cy, {"hp_loss": 0.0})
    check("清泉次元: 血未掉降4魂（每回合2次）", sm.soul == 2, str(sm.soul))

    # 320375/320377 末炎：超杀免疫1×3、出手后+2魂（每回合1次）、首死令敌同横排双攻最高者灵力迷惑
    for sid_m, name_m in (("320375", "丹心末炎"), ("320377", "薄暮末炎")):
        b = Battle(rules, {}, [(4, sid_m), (9, "320511")], [(3, "321943"), (4, "320230"), (5, "321760")], max_rounds=2)
        my = [u for u in b.units if u.sid == sid_m][0]
        sm = [u for u in b.units if u.sid == "320511"][0]
        hi = [u for u in b.units if u.sid == "321943"][0]
        sm.hp = sm.st["life"] = 9e6; sm.soul = 0
        b.round = 2
        b._take_turn(my)
        b._take_turn(my)
        check(f"{name_m}: 超杀免疫1（可叠加触发）+ 出手后每回合+2魂（第二次不再加）",
              my.immune == 2 and sm.soul == 2, f"{my.immune} {sm.soul}")
        my.confuse = 0
        b._kill(my)
        check(f"{name_m}: 首次死亡令敌阵同横排双攻最高者灵力迷惑",
              hi.confuse == 1 and [u for u in b.by_side["B"] if u.sid == "320230"][0].confuse == 0,
              f"{hi.confuse}")

    # 321508/321565 极：超杀 50%灵盾×3 + 下1位出手敌灵力枷锁×3；受伤-30%；回合结束灵盾25%+无极灵力
    for sid_j, name_j in (("321508", "至元极"), ("321565", "永夜极")):
        b = Battle(rules, {}, [(0, sid_j)], [(3, "321760"), (4, "322380")], max_rounds=2)
        ji = [u for u in b.units if u.sid == sid_j][0]
        fast = [u for u in b.units if u.sid == "321760"][0]  # 速度1463 > 倒吊人1453
        b._fire("battle_start", ji)
        check(f"{name_j}: 受伤-30%", ji.mod_sum("taken", 1) == -0.3)
        b.round = 2
        b._take_turn(ji)
        check(f"{name_j}: 超杀后 50%灵盾 + 敌阵下1位出手者（速度最高未出手）灵力枷锁",
              abs(ji.shield - ji.max_hp * 0.5) < 1 and fast.stun == 1
              and [u for u in b.by_side["B"] if u.sid == "322380"][0].stun == 0,
              f"{ji.shield:.0f} {fast.stun}")
        b.round = 1
        b._round_end()
        check(f"{name_j}: 己阵完整回合结束获25%灵盾 + 1层无极灵力",
              ji.flags.get("无极灵力") == 1 and abs(ji.shield - ji.max_hp * 0.75) < 2,
              f"{ji.flags} {ji.shield:.0f}/{ji.max_hp:.0f}")

    # 319371/319373 菲娜娜：超杀各横排最前 200%；逆克制不减少；有盾→伤害+30%；无盾→全体疗愈衰减45%
    for sid_f, name_f in (("319371", "告白菲娜娜"), ("319373", "紫宸菲娜娜")):
        b = Battle(rules, {}, [(0, sid_f)], [(0, "321760"), (1, "322380"), (3, "321943"), (6, "321814")], max_rounds=2)
        fn = [u for u in b.units if u.sid == sid_f][0]
        for u in b.by_side["B"]:
            u.st["life"] = 3e7; u.hp = 3e7
        b.round = 2
        b._take_turn(fn)
        hits_f = [l for l in b.logs if "[A0]→" in l]
        tgt = [u for u in b.by_side["B"] if u.sid == "321943"][0]  # 神火 被神灵克
        md = sp["321943"]["stats"]["md"]
        raw = max(0.0, sp[sid_f]["stats"]["ma"] - md) * 2.0 + 0.05 * sp[sid_f]["stats"]["ma"]
        loss = 3e7 - tgt.hp
        check(f"{name_f}: 超杀打各横排最前 3 位 + 逆克制伤害不减少",
              len(hits_f) == 3 and abs(loss - raw) < 2,
              f"hits={len(hits_f)} loss={loss:.0f} raw={raw:.0f}")
        check(f"{name_f}: 无盾目标获疗愈衰减45%",
              all(u.heal_decay and u.heal_decay[0][0] == 0.45 for u in b.by_side["B"] if u.cell in (0, 3, 6)),
              str([(u.cell, u.heal_decay) for u in b.by_side["B"]]))
        b2 = Battle(rules, {}, [(0, sid_f)], [(0, "321760")], max_rounds=2)
        fn2 = [u for u in b2.units if u.sid == sid_f][0]
        t2 = [u for u in b2.by_side["B"] if u.sid == "321760"][0]
        t2.shield = 100.0
        b2.round = 2
        b2._take_turn(fn2)
        check(f"{name_f}: 目标有灵盾 → 自身伤害+30%（不出疗愈衰减）",
              fn2.mod_sum("dealt", 2) == 0.3 and not t2.heal_decay,
              f"{fn2.mod_sum('dealt',2)} {t2.heal_decay}")

    # 319560 曼陀罗：超杀 2 位各 300%；连击仅 1 次（当回合多打 1 轮）
    b = Battle(rules, {}, [(0, "319560")], [(4, "321760"), (5, "320511")], max_rounds=3)
    mt = [u for u in b.units if u.sid == "319560"][0]
    sm = [u for u in b.units if u.sid == "320511"][0]
    sm.hp = sm.st["life"] = 9e6
    b.round = 2
    b._take_turn(mt)
    h1 = [l for l in b.logs if "[A0]→" in l]
    b.round = 3
    b._take_turn(mt)
    h2 = [l for l in b.logs if "[A0]→" in l][len(h1):]
    check("曼陀罗: 超杀打2位 + 连击额外1轮（共4次）且仅触发1次（下一轮2次）",
          len(h1) == 4 and len(h2) == 2, f"{len(h1)} {len(h2)}")

    # 320230 拉斐尔：首次超杀→生命上限最高2位免疫1×3；第二次超杀→+4魂；克制后降1魂；受击后最低血回100%×2
    b = Battle(rules, {}, [(0, "320230"), (1, "321760"), (9, "320511")], [(4, "321760"), (5, "320511")], max_rounds=2)
    lf = [u for u in b.units if u.sid == "320230"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    sm_a.hp = sm_a.st["life"] = 9e6; sm_a.soul = 0
    sm_b.hp = sm_b.st["life"] = 3e7; sm_b.soul = 10
    b.round = 2
    b._take_turn(lf)
    top2 = sorted(b.by_side["A"], key=lambda u: -u.max_hp)[:2]
    low1 = sorted(b.by_side["A"], key=lambda u: u.max_hp)[0]
    check("拉斐尔: 本回合第1次超杀→生命上限最高2位获1次免疫",
          all(u.immune == 1 for u in top2) and lf.immune == (1 if lf in top2 else 0),
          str([(u.sid, u.immune) for u in b.by_side["A"]]))
    b._take_turn(lf)
    check("拉斐尔: 本回合第2次超杀→己阵+4魂", sm_a.soul == 4, str(sm_a.soul))
    b._fire("after_hit", lf, {"target": sm_b, "elem": 1.5})
    check("拉斐尔: 克制攻击后降敌阵1魂", sm_b.soul == 9, str(sm_b.soul))
    low1.hp = 100.0
    b._fire("after_damaged", lf, {"hp_loss": 100.0})
    hpa = low1.hp
    b._fire("after_damaged", lf, {"hp_loss": 100.0})
    low1.hp = 100.0
    b._fire("after_damaged", lf, {"hp_loss": 100.0})
    check("拉斐尔: 受击后最低血友军回自身100%基础生命（2次上限）",
          abs(hpa - min(low1.max_hp, 100.0 + lf.max_hp)) < 2 and low1.hp == 100.0,
          f"{hpa:.0f} {low1.hp:.0f}")

    # 321424/321427 秩序：1 次 40% 死亡复生
    for sid_z, name_z in (("321424", "蓝庭秩序"), ("321427", "恒规秩序龙尊")):
        b = Battle(rules, {}, [(0, sid_z)], [(4, "321760")], max_rounds=1)
        zx = [u for u in b.units if u.sid == sid_z][0]
        check(f"{name_z}: 初始1次死亡复生·40%",
              len(zx.revives) == 1 and zx.revives[0]["pct"] == 0.4 and zx.revives[0]["times"] == 1,
              str(zx.revives))
        b._kill(zx)
        alive1 = zx.alive and abs(zx.hp - zx.max_hp * 0.4) < 1
        b._kill(zx)
        check(f"{name_z}: 复活1次后再次死亡不再复活", alive1 and not zx.alive)

    # --- 17. 逐只整段建模第 8 批（15 只）---
    batch8 = ["321507", "319531", "318788", "319200", "321765", "319556", "319562",
              "319840", "321354", "321356", "318829", "320897", "320931", "320935", "321034"]
    check("models: 第 8 批已入 models/", all(x in sp for x in batch8))
    check("models: 第 8 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch8))

    def tank(u, life=3e7):
        u.st["life"] = life
        u.hp = life

    # 321507 阿瑞斯：受伤-40%；出手后圣盾形态+集中1回合+75%盾+50%回血(3次)；形态下普攻/超杀给战力最高神攻50%/150%盾；超杀后该神攻回血+复活+连携储备
    b = Battle(rules, {}, [(0, "321507"), (1, "321943"), (2, "320230")], [(4, "321760"), (5, "320511")], max_rounds=2)
    ar = [u for u in b.units if u.sid == "321507"][0]
    ag = [u for u in b.units if u.sid == "321943"][0]
    tank([u for u in b.units if u.sid == "321760" and u.side == "B"][0])
    b._fire("battle_start", ar)
    check("辉金阿瑞斯: 受伤-40%", ar.mod_sum("taken", 1) == -0.4)
    ar.hp = 1.0
    b.round = 1
    b._take_turn(ar)
    check("辉金阿瑞斯: 第1次出手后圣盾形态 + 集中1回合 + 75%灵盾 + 50%回血",
          ar.flags.get("圣盾形态") == 1 and ar.focus_until == 2
          and abs(ar.shield - ar.max_hp * 0.75) < 1
          and abs(ar.hp - min(ar.max_hp, 1.0 + ar.max_hp * 0.5)) < 2,
          f"{ar.flags} {ar.focus_until} {ar.shield:.0f} {ar.hp:.0f}")
    ag.hp = 1.0
    ag_sh0 = ag.shield
    b.round = 2
    b._take_turn(ar)
    check("辉金阿瑞斯: 圣盾形态超杀给战力最高神攻 150%灵盾 + 回50%血 + 死亡复生50% + 连携储备",
          abs((ag.shield - ag_sh0) - ar.max_hp * 1.5) < 1
          and abs(ag.hp - min(ag.max_hp, 1.0 + ar.max_hp * 0.5)) < 2
          and ag.revives and ag.revives[-1]["pct"] == 0.5
          and ag.flags.get("连携储备") == 1,
          f"{ag.shield - ag_sh0:.0f} vs {ar.max_hp*1.5:.0f} {ag.hp:.0f} {ag.revives} {ag.flags}")

    # 319531 阿特拉斯：受伤-30%；超杀后同纵列合计60%灵盾均摊 + 格挡之力400；前3回合青穹之力；受击累计400% → 敌-3魂；带枷锁时自身+4魂
    b = Battle(rules, {}, [(0, "319531"), (3, "321760"), (6, "320511")], [(4, "321760"), (5, "320511")], max_rounds=2)
    at = [u for u in b.units if u.sid == "319531"][0]
    col1 = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    foe_t = [u for u in b.units if u.sid == "321760" and u.side == "B"][0]
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    tank(foe_t); tank(sm_b, 9e6)
    sm_b.soul = 10; sm_a.soul = 0
    b._fire("battle_start", at)
    check("阿特拉斯: 受伤-30%", at.mod_sum("taken", 1) == -0.3)
    b.round = 2
    b._take_turn(at)
    each = at.max_hp * 0.6 / 3
    check("阿特拉斯: 超杀后同纵列3位合计60%灵盾均摊 + 400格挡之力",
          abs(at.shield - each) < 1 and abs(col1.shield - each) < 1
          and abs(sm_a.shield - each) < 1 and at.flags.get("格挡之力") == 400,
          f"{at.shield:.0f} {col1.shield:.0f} {sm_a.shield:.0f} vs {each:.0f}")
    b.round = 1
    b._round_start()
    check("阿特拉斯: 第1回合开始获1次青穹之力", at.flags.get("青穹之力") == 1, str(at.flags))
    b._fire("after_damaged", at, {"mult": 2.0, "hp_loss": 0.0})
    b._fire("after_damaged", at, {"mult": 2.0, "hp_loss": 0.0})
    check("阿特拉斯: 受击累计400% → 降敌阵3魂并清层",
          sm_b.soul == 7 and at.flags.get("青穹之力", 0) == 0 and at.flags.get("青穹累计", 0) == 0,
          f"{sm_b.soul} {at.flags}")
    at.flags["青穹之力"] = 1
    at.stun = 1
    b._fire("after_damaged", at, {"mult": 4.0, "hp_loss": 0.0})
    at.stun = 0
    check("阿特拉斯: 带灵力枷锁时触发额外自身+4魂",
          sm_b.soul == 4 and sm_a.soul == 4, f"{sm_b.soul} {sm_a.soul}")

    # 318788 愚者：受伤-30%；超必杀后 30% 灵盾
    b = Battle(rules, {}, [(0, "318788")], [(4, "321760")], max_rounds=2)
    yz = [u for u in b.units if u.sid == "318788"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", yz)
    b.round = 2
    b._take_turn(yz)
    check("愚者: 受伤-30% + 超必杀后30%灵盾",
          yz.mod_sum("taken", 2) == -0.3 and abs(yz.shield - yz.max_hp * 0.3) < 1,
          f"{yz.mod_sum('taken',2)} {yz.shield:.0f}")

    # 319200 熊猫：进战60%盾；超杀后二段连击（额外2次，仅1次）；回合结束满血固伤+1250否则回10%
    b = Battle(rules, {}, [(0, "319200")], [(4, "321760"), (5, "320511")], max_rounds=3)
    xm = [u for u in b.units if u.sid == "319200"][0]
    tank(b.by_side["B"][0]); tank(b.by_side["B"][1], 9e6)
    b._fire("battle_start", xm)
    sh0 = xm.shield
    check("熊猫: 进战60%基础生命上限灵盾 + 二段连击上限2", abs(sh0 - xm.max_hp * 0.6) < 1)
    b.round = 2
    b._take_turn(xm)
    h_r2 = len([l for l in b.logs if "[A0]→" in l])
    b.round = 3
    b._take_turn(xm)
    h_r3 = len([l for l in b.logs if "[A0]→" in l]) - h_r2
    check("熊猫: 超杀后二段连击=当回合共3次出手（下一回合1次）", h_r2 == 3 and h_r3 == 1, f"{h_r2} {h_r3}")
    xm.hp = xm.max_hp
    b.round = 1
    b._round_end()
    fl = [v for k, v, until in xm.mods if k == "flat"]
    check("熊猫: 满血回合结束获固伤提升1250", fl == [1250.0], str(fl))
    xm.hp = 100.0
    b.round = 2
    b._round_end()
    check("熊猫: 非满血回合结束回自身10%基础生命",
          abs(xm.hp - min(xm.max_hp, 100.0 + xm.max_hp * 0.1)) < 2, f"{xm.hp:.0f}")

    # 321765 诺亚：普攻/超杀各2位 200%/300%；超杀后敌-3魂；固伤提升1500 + 英雄技光环
    b = Battle(rules, {}, [(0, "321765")], [(4, "321760"), (5, "320511")], max_rounds=2)
    ny = [u for u in b.units if u.sid == "321765"][0]
    tank(b.by_side["B"][0]); sm_b = b.by_side["B"][1]; tank(sm_b, 9e6); sm_b.soul = 10
    b._fire("battle_start", ny)
    b.round = 1
    b._take_turn(ny)
    h1 = len([l for l in b.logs if "[A0]→" in l])
    b.round = 2
    b._take_turn(ny)
    h2 = len([l for l in b.logs if "[A0]→" in l]) - h1
    check("凰临诺亚: 普攻/超杀各打2位 + 超杀后敌-3魂 + 固伤1500 + 光环",
          h1 == 2 and h2 == 2 and sm_b.soul == 7
          and [v for k, v, until in ny.mods if k == "flat"] == [1500.0]
          and ny.mod_sum("dealt", 2) == 0.25,
          f"{h1} {h2} {sm_b.soul} {ny.mod_sum('dealt',2)}")

    # 妮卡 ×3：超杀后获1次连携（友军出手后立刻追加1次出手）；回合开始同横排首位其他友军获守护骑士
    for sid_n, name_n in (("319556", "香颂妮卡"), ("319562", "十字妮卡"), ("319840", "梦幻妮卡")):
        b = Battle(rules, {}, [(0, sid_n), (1, "321760")], [(4, "321760"), (5, "320511")], max_rounds=1)
        nk = [u for u in b.units if u.sid == sid_n][0]
        mate = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
        tank(b.by_side["B"][0]); tank(b.by_side["B"][1], 9e6)
        b.round = 1
        b._fire("round_start", nk)
        check(f"{name_n}: 同横排首位其他友军获守护骑士", mate.flags.get("守护骑士") == 1 and nk.flags.get("守护骑士", 0) == 0,
              f"{mate.flags} {nk.flags}")
        b._take_turn(nk)
        n1 = len([l for l in b.logs if "[A0]→" in l])
        b._take_turn(mate)
        n2 = len([l for l in b.logs if "[A0]→" in l])
        check(f"{name_n}: 超杀/出手后获连携——友军出手后立刻追加1次出手", n1 == 1 and n2 == 2, f"{n1} {n2}")

    # 薄伽丘 ×2：超杀600% + 50%灵盾×3 + 吸敌2魂；受伤-30% + 光环
    for sid_b, name_b in (("321354", "水波薄伽丘"), ("321356", "渊尽薄伽丘")):
        b = Battle(rules, {}, [(0, sid_b)], [(4, "321760"), (5, "320511")], max_rounds=2)
        bq = [u for u in b.units if u.sid == sid_b][0]
        tank(b.by_side["B"][0]); sm_b = b.by_side["B"][1]; tank(sm_b, 9e6); sm_b.soul = 10
        b._fire("battle_start", bq)
        b.round = 2
        b._take_turn(bq)
        check(f"{name_b}: 超杀后50%灵盾×3 + 吸敌2魂 + 受伤-30% + 光环",
              abs(bq.shield - bq.max_hp * 0.5) < 1 and sm_b.soul == 8
              and bq.mod_sum("taken", 2) == -0.5 and bq.mod_sum("dealt", 2) == 0.25,
              f"{bq.shield:.0f} {sm_b.soul} {bq.mod_sum('taken',2)} {bq.mod_sum('dealt',2)}")

    # 318829 热血：超杀前给目标热血焚火(dot 3回合)；攻击带负面(带dot)后追25%双攻最大值毁灭伤害
    b = Battle(rules, {}, [(0, "318829")], [(4, "321760")], max_rounds=3)
    rx = [u for u in b.units if u.sid == "318829"][0]
    foe = b.by_side["B"][0]
    tank(foe)
    b.round = 2
    hp0 = foe.hp
    b._take_turn(rx)
    exp = b._damage(rx, foe, rx.spec["super"]) + rx.top_atk() * 0.25
    check("热血: 超杀前挂热血焚火(3回合) + 带dot目标追25%双攻最大值毁灭伤害",
          len(foe.dots) == 1 and foe.dots[0]["until"] == 5
          and abs((hp0 - foe.hp) - exp) < 3,
          f"{foe.dots} {hp0 - foe.hp:.0f} vs {exp:.0f}")
    hp1 = foe.hp
    b._round_end()
    check("热血: 回合结束热血焚火吃75%双攻最大值", abs((hp1 - foe.hp) - rx.top_atk() * 0.75) < 3,
          f"{hp1 - foe.hp:.0f} vs {rx.top_atk()*0.75:.0f}")

    # 超神 ×2：超杀后群星闪避flag + 自身与身前友军各回30%(3次)；伤害+20% + 光环
    for sid_c, name_c in (("320897", "渊夜超神"), ("321034", "无尽超神")):
        b = Battle(rules, {}, [(4, sid_c), (1, "321760")], [(4, "321760"), (5, "320511")], max_rounds=2)
        cs = [u for u in b.units if u.sid == sid_c][0]
        front = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
        tank(b.by_side["B"][0]); tank(b.by_side["B"][1], 9e6)
        b._fire("battle_start", cs)
        cs.hp = 1.0; front.hp = 1.0
        b.round = 2
        b._take_turn(cs)
        check(f"{name_c}: 超杀后群星闪避flag + 自身与身前友军各回30% + 伤害+20% + 光环",
              cs.flags.get("群星闪避") == 1
              and abs(cs.hp - min(cs.max_hp, 1.0 + cs.max_hp * 0.3)) < 2
              and abs(front.hp - min(front.max_hp, 1.0 + cs.max_hp * 0.3)) < 2
              and abs(cs.mod_sum("dealt", 2) - 0.45) < 1e-9,
              f"{cs.flags} {cs.hp:.0f} {front.hp:.0f} {cs.mod_sum('dealt',2)}")

    # 双生 / 天刑圣裁·龙尊：超杀后生命最低2位回30%×3；1次40%复活
    for sid_s, name_s in (("320931", "蚀欲双生"), ("320935", "天刑龙尊")):
        b = Battle(rules, {}, [(0, sid_s), (1, "321760"), (2, "322380")], [(4, "321760")], max_rounds=2)
        ss = [u for u in b.units if u.sid == sid_s][0]
        a1 = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
        a2 = [u for u in b.units if u.sid == "322380" and u.side == "A"][0]
        tank(b.by_side["B"][0])
        a1.hp = 1.0; a2.hp = 2.0; ss.hp = 3.0
        b.round = 2
        b._take_turn(ss)
        check(f"{name_s}: 超杀后生命最低2位各回自身30% + 初始1次40%复活",
              abs(a1.hp - min(a1.max_hp, 1.0 + ss.max_hp * 0.3)) < 2
              and abs(a2.hp - min(a2.max_hp, 2.0 + ss.max_hp * 0.3)) < 2
              and ss.hp == 3.0
              and len(ss.revives) == 1 and ss.revives[0]["pct"] == 0.4,
              f"{a1.hp:.0f} {a2.hp:.0f} {ss.hp} {ss.revives}")
        b._kill(ss)
        check(f"{name_s}: 40%复活生效", ss.alive and abs(ss.hp - ss.max_hp * 0.4) < 1, f"{ss.alive} {ss.hp:.0f}")

    # --- 18. 逐只整段建模第 9 批（15 只）---
    batch9 = ["321296", "318953", "322381", "322382", "319841", "319844", "321294",
              "318950", "321425", "319244", "320378", "319199", "319056", "319805", "319810"]
    check("models: 第 9 批已入 models/", all(x in sp for x in batch9))
    check("models: 第 9 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch9))

    # 321296 不落王冕·双生：同 40% 复活 + 超杀后最低2位回30%×3
    b = Battle(rules, {}, [(0, "321296"), (1, "321760"), (2, "322380")], [(4, "321760")], max_rounds=2)
    s2 = [u for u in b.units if u.sid == "321296"][0]
    a1 = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    a2 = [u for u in b.units if u.sid == "322380" and u.side == "A"][0]
    tank(b.by_side["B"][0])
    a1.hp = 1.0; a2.hp = 2.0; s2.hp = 3.0
    b.round = 2
    b._take_turn(s2)
    check("不落王冕双生: 超杀后最低2位回30% + 1次40%复活",
          abs(a1.hp - min(a1.max_hp, 1.0 + s2.max_hp * 0.3)) < 2
          and abs(a2.hp - min(a2.max_hp, 2.0 + s2.max_hp * 0.3)) < 2
          and s2.hp == 3.0 and s2.revives == [{"pct": 0.4, "times": 1}],
          f"{a1.hp:.0f} {a2.hp:.0f} {s2.hp} {s2.revives}")

    # 318953 魔术师：超杀后30%灵盾×3；敌阵同横排3位→伤害+25%/受伤-20%
    b = Battle(rules, {}, [(0, "318953")], [(0, "321760"), (1, "322380"), (2, "321943")], max_rounds=2)
    ms = [u for u in b.units if u.sid == "318953"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", ms)
    check("魔术师: 敌同横排3位→伤害+25% 受伤-20%",
          ms.mod_sum("dealt", 1) == 0.25 and ms.mod_sum("taken", 1) == -0.2,
          f"{ms.mod_sum('dealt',1)} {ms.mod_sum('taken',1)}")
    b.round = 2
    b._take_turn(ms)
    check("魔术师: 超杀后30%基础生命上限灵盾", abs(ms.shield - ms.max_hp * 0.3) < 1, f"{ms.shield:.0f}")
    b2 = Battle(rules, {}, [(0, "318953")], [(0, "321760"), (1, "322380")], max_rounds=1)
    ms2 = [u for u in b2.units if u.sid == "318953"][0]
    b2._fire("battle_start", ms2)
    check("魔术师: 敌同横排不足3位不触发", ms2.mod_sum("dealt", 1) == 0 and ms2.mod_sum("taken", 1) == 0)

    # 兰德斯 ×2：通灵 12 魂、通灵时最低血回50% + 相邻友军得连携
    for sid_l, name_l in (("322381", "怒海兰德斯"), ("322382", "怒潮兰德斯")):
        b = Battle(rules, {}, [(4, sid_l), (1, "321760"), (9, "320511")], [(4, "321760"), (5, "320511")], max_rounds=3)
        lds = [u for u in b.units if u.sid == sid_l][0]
        near = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
        sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
        tank(b.by_side["B"][0]); tank(sm_b, 9e6)
        check(f"{name_l}: 通灵阈值12魂", lds.soul_cfg and lds.soul_cfg["threshold"] == 12 and lds.soul_master)
        near.hp = 1.0
        b.round = 2
        lds.soul = 12
        b._check_transmigrate(lds)
        check(f"{name_l}: 通灵→30%灵盾 + 最低血友军回50% + 相邻友军获连携立刻出手",
              lds.transformed and abs(lds.shield - lds.max_hp * 0.3) < 1
              and abs(near.hp - min(near.max_hp, 1.0 + lds.max_hp * 0.5)) < 2
              and near.acted_round == 2,
              f"{lds.transformed} {lds.shield:.0f} {near.hp:.0f} acted={near.acted_round}")

    # 诺亚 ×3（消除时间/时朔天神/沁爽夏日）：普攻2位110%、超杀4位220%、逆克制不减少、首死30%+隐身+连携、回血得连携
    for sid_y, name_y in (("319841", "消除时间诺亚"), ("319844", "时朔天神诺亚"), ("321294", "沁爽夏日诺亚")):
        b = Battle(rules, {}, [(0, sid_y)], [(0, "321760"), (1, "322380"), (3, "321943"), (4, "320230")], max_rounds=2)
        ny = [u for u in b.units if u.sid == sid_y][0]
        for u in b.by_side["B"]:
            tank(u)
        b.by_side["B"][0].hp = 1e7  # 321760 神灵 被神光打 0.5 克
        b.round = 1
        hp0 = b.by_side["B"][0].hp
        b._take_turn(ny)
        n1 = len([l for l in b.logs if "[A0]→" in l])
        md = sp["321760"]["stats"]["md"]
        raw = max(0.0, sp[sid_y]["stats"]["ma"] - md) * 1.1 + 0.05 * sp[sid_y]["stats"]["ma"]
        check(f"{name_y}: 普攻2位110% + 逆克制伤害不减少",
              n1 == 2 and abs((hp0 - b.by_side["B"][0].hp) - raw) < 2,
              f"{n1} {hp0 - b.by_side['B'][0].hp:.0f} vs {raw:.0f}")
        b.logs.clear()
        b.round = 2
        b._take_turn(ny)
        check(f"{name_y}: 超杀4位220%", len([l for l in b.logs if "[A0]→" in l]) == 4)
        b._kill(ny)
        check(f"{name_y}: 首死回30% + 隐身1回合 + 获连携",
              ny.alive and abs(ny.hp - ny.max_hp * 0.3) < 1
              and ny.stealth_until == b.round + 1 and ny.used.get("_links", 0) == 1,
              f"{ny.alive} {ny.hp:.0f} stealth={ny.stealth_until} links={ny.used.get('_links')}")
        b._fire("after_heal", ny, {"src": ny})
        check(f"{name_y}: 恢复生命后获连携", ny.used.get("_links", 0) == 2, str(ny.used.get("_links")))

    # 318950 温：生命×2；超杀后下回合开始复生（回来源生命上限100%）；2次上限
    b = Battle(rules, {}, [(0, "318950")], [(4, "321760")], max_rounds=3)
    wen = [u for u in b.units if u.sid == "318950"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", wen)
    check("温: 生命与上限+100%", abs(wen.max_hp - sp["318950"]["stats"]["life"] * 2.0) < 1, f"{wen.max_hp:.0f}")
    b.round = 2
    b._take_turn(wen)
    wen.hp = 1.0
    b.round = 3
    b._round_start()
    check("温: 超杀后下回合开始复生回来源生命上限100%",
          abs(wen.hp - min(wen.max_hp, 1.0 + wen.max_hp)) < 2 and wen.hp == wen.max_hp,
          f"{wen.hp:.0f}/{wen.max_hp:.0f}")

    # 321425 龙神：1次40%复活；首次出手+4魂；超杀后变圣剑形态+回气储备+连携+最低2位回30%；英雄技身前相邻得复活+暴击蓄力
    b = Battle(rules, {}, [(0, "321425"), (1, "321760"), (6, "320511")], [(4, "321760"), (5, "320511")], max_rounds=3)
    ls = [u for u in b.units if u.sid == "321425"][0]
    fr = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    sm_a = [u for u in b.units if u.sid == "320511"][0]
    tank(b.by_side["B"][0]); tank(b.by_side["B"][1], 9e6)
    sm_a.hp = sm_a.st["life"] = 9e6; sm_a.soul = 0
    b._fire("battle_start", ls)
    check("龙神: 1次40%复活 + 身前相邻友军得40%复活与暴击蓄力 + 英雄技光环",
          ls.revives == [{"pct": 0.4, "times": 1}] and fr.revives == [{"pct": 0.4, "times": 1}]
          and fr.flags.get("暴击蓄力") == 1 and ls.mod_sum("dealt", 1) == 0.25,
          f"{ls.revives} {fr.revives} {fr.flags}")
    fr.hp = 1.0; sm_a.hp = 2.0; ls.hp = 3.0
    b.round = 1
    b._take_turn(ls)
    check("龙神: 首次出手后+4通灵之魂", sm_a.soul == 4, str(sm_a.soul))
    b.round = 2
    ls.hp = ls.max_hp
    b._take_turn(ls)
    check("龙神: 超杀后圣剑形态 + 回气储备 + 连携 + 最低2位回30%",
          ls.flags.get("圣剑形态") == 1 and ls.flags.get("回气储备") == 1
          and ls.used.get("_links", 0) == 1
          and abs(fr.hp - min(fr.max_hp, 1.0 + ls.max_hp * 0.3)) < 2
          and abs(sm_a.hp - min(sm_a.max_hp, 2.0 + ls.max_hp * 0.3)) < 2,
          f"{ls.flags} links={ls.used.get('_links')} {fr.hp:.0f} {sm_a.hp:.0f}")

    # 319244 天兔座：二段连击（当回合3次，下回合1次）；受伤-40%
    b = Battle(rules, {}, [(0, "319244")], [(4, "321760"), (5, "320511")], max_rounds=3)
    tt = [u for u in b.units if u.sid == "319244"][0]
    tank(b.by_side["B"][0]); tank(b.by_side["B"][1], 9e6)
    b._fire("battle_start", tt)
    b.round = 2
    b._take_turn(tt)
    h_r2 = len([l for l in b.logs if "[A0]→" in l])
    b.round = 3
    b._take_turn(tt)
    h_r3 = len([l for l in b.logs if "[A0]→" in l]) - h_r2
    check("天兔座: 受伤-40% + 超杀后二段连击每大回合1次（当回合3次）",
          tt.mod_sum("taken", 3) == -0.4 and h_r2 == 3 and h_r3 == 3, f"{tt.mod_sum('taken',3)} {h_r2} {h_r3}")

    # 320378 欲蝶：本回合第1次超杀前令目标横排双攻最高者灵力迷惑；出手后每回合+2魂（1次）；首死令敌同横排双攻最高者迷惑
    b = Battle(rules, {}, [(0, "320378"), (8, "320511")], [(0, "321943"), (1, "320230")], max_rounds=2)
    yd = [u for u in b.units if u.sid == "320378"][0]
    sm_a = [u for u in b.units if u.sid == "320511"][0]
    hi = [u for u in b.units if u.sid == "321943"][0]
    other = [u for u in b.units if u.sid == "320230"][0]
    for u in b.by_side["B"]:
        tank(u)
    sm_a.hp = sm_a.st["life"] = 9e6; sm_a.soul = 0
    b.round = 2
    b._take_turn(yd)
    b._take_turn(yd)
    check("欲蝶: 第1次超杀令目标横排双攻最高者灵力迷惑 + 每回合+2魂仅1次",
          hi.confuse == 1 and other.confuse == 0 and sm_a.soul == 2,
          f"{hi.confuse} {other.confuse} {sm_a.soul}")
    hi.confuse = 0
    b._kill(yd)
    check("欲蝶: 首次死亡令敌阵同横排双攻最高者灵力迷惑", hi.confuse == 1 and other.confuse == 0,
          f"{hi.confuse} {other.confuse}")

    # 319199 安：二段连击(当回合3次)；受击后永久固伤+450(3次)；前3回合开始献祭50万并枷锁最低战力敌
    b = Battle(rules, {}, [(0, "319199")], [(4, "321760"), (5, "322380")], max_rounds=3)
    an = [u for u in b.units if u.sid == "319199"][0]
    tank(b.by_side["B"][0]); tank(b.by_side["B"][1])
    lowp = min(b.by_side["B"], key=lambda u: (u.power, u.cell))
    hp0 = an.hp
    b.round = 1
    b._fire("round_start", an)
    check("安: 献祭50万生命 + 最低战力敌获枷锁",
          abs((hp0 - an.hp) - 500000) < 1 and lowp.stun == 1
          and all(u.stun == (1 if u is lowp else 0) for u in b.by_side["B"]),
          f"{hp0 - an.hp:.0f} {lowp.sid} {lowp.stun}")
    for _ in range(4):
        b._fire("after_damaged", an, {"mult": 2.0, "hp_loss": 100.0})
    fl = [v for k, v, until in an.mods if k == "flat"]
    check("安: 受击后永久固伤提升450（3次上限）", fl == [450.0, 450.0, 450.0], str(fl))
    b.round = 2
    b._take_turn(an)
    check("安: 超杀后二段连击当回合3次", len([l for l in b.logs if "[A0]→" in l]) == 3,
          str(len([l for l in b.logs if "[A0]→" in l])))

    # 319056 金玉：超杀后连击（当回合2次）+ 金玉团子4
    b = Battle(rules, {}, [(0, "319056")], [(4, "321760"), (5, "320511")], max_rounds=2)
    jy = [u for u in b.units if u.sid == "319056"][0]
    tank(b.by_side["B"][0]); tank(b.by_side["B"][1], 9e6)
    b.round = 2
    b._take_turn(jy)
    check("金玉: 超杀后连击当回合2次 + 4次金玉团子",
          len([l for l in b.logs if "[A0]→" in l]) == 2 and jy.flags.get("金玉团子") == 4,
          f"{len([l for l in b.logs if '[A0]→' in l])} {jy.flags}")

    # 秩序 ×2：超杀3位各220% + 吸敌2魂；固伤提升1200
    for sid_o, name_o in (("319805", "丝弦秩序"), ("319810", "正序秩序")):
        b = Battle(rules, {}, [(0, sid_o)], [(4, "321760"), (5, "320511"), (6, "321943")], max_rounds=2)
        oz = [u for u in b.units if u.sid == sid_o][0]
        for u in b.by_side["B"]:
            tank(u)
        sm_b = b.by_side["B"][1]; sm_b.soul = 10
        b._fire("battle_start", oz)
        b.round = 2
        b._take_turn(oz)
        check(f"{name_o}: 超杀3位各220% + 吸敌2魂 + 固伤提升1200",
              len([l for l in b.logs if "[A0]→" in l]) == 3 and sm_b.soul == 8
              and [v for k, v, until in oz.mods if k == "flat"] == [1200.0],
              f"{len([l for l in b.logs if '[A0]→' in l])} {sm_b.soul}")

    # --- 19. 逐只整段建模第 10 批（15 只）---
    batch10 = ["320661", "322148", "322149", "319202", "320051", "320479", "320766",
               "321083", "319967", "321506", "318790", "319665", "319058", "319060", "320480"]
    check("models: 第 10 批已入 models/", all(x in sp for x in batch10))
    check("models: 第 10 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch10))

    # 320661 玻丽娅：普/超打战力最低；超杀后枷锁；每回合出手后吸 2 魂；第 3 次超杀令下位迷惑；敌阵无法行动再吸 2 魂
    b = Battle(rules, {}, [(0, "320661")], [(0, "320511"), (4, "321760"), (5, "322380"), (6, "321943")], max_rounds=5)
    bl = [u for u in b.units if u.sid == "320661"][0]
    smb = [u for u in b.units if u.sid == "320511"][0]
    for u in b.by_side["B"]:
        tank(u)
    smb.soul = 10
    low = min(b.by_side["B"], key=lambda u: (u.power, u.cell))
    hp0 = low.hp
    b.round = 1
    b._take_turn(bl)
    check("玻丽娅: 普攻打敌阵战力最低 1 位 + 出手后吸 2 魂",
          abs((hp0 - low.hp) > 0) and smb.soul == 8, f"{hp0 - low.hp:.0f} {smb.soul}")
    b.round = 2
    b._take_turn(bl)
    check("玻丽娅: 超杀后枷锁目标 + [囚美缚神]吸 2 魂 + 每回合吸 2 魂",
          low.stun == 1 and smb.soul == 4, f"{low.stun} {smb.soul}")
    b.round = 3
    b._take_turn(bl)
    b.round = 4
    b._take_turn(bl)
    confused = [u.sid for u in b.by_side["B"] if u.confuse == 1]
    check("玻丽娅: 累计第 3 次超杀令敌阵下位出手者灵力迷惑",
          bl.flags.get("残像超杀") == 3 and len(confused) == 1, f"{bl.flags} {confused}")

    # 弥娅 ×2：通灵 16 魂；完整回合结束后有 神幻/神光/神火/神无极 出手 +6；受伤-30%
    for sid_m, name_m in (("322148", "造化凝时弥娅"), ("322149", "造化凝光弥娅")):
        b = Battle(rules, {}, [(0, sid_m), (1, "321760")], [(4, "321760")], max_rounds=2)
        my = [u for u in b.units if u.sid == sid_m][0]
        tank(b.by_side["B"][0])
        b._fire("battle_start", my)
        check(f"{name_m}: 通灵阈值16 + 受伤-30%",
              my.soul_cfg and my.soul_cfg["threshold"] == 16 and my.mod_sum("taken", 1) == -0.3,
              f"{my.soul_cfg and my.soul_cfg['threshold']} {my.mod_sum('taken', 1)}")
        my.soul = 0
        my.acted_round = 1
        b.round = 1
        b._round_end()
        check(f"{name_m}: 完整回合有 神幻系 出手→+6 魂", my.soul == 6, str(my.soul))

    # 319202 安：二段连击当回合 3 次；受击固伤 +450×3；前 3 回合献祭 50 万 + 枷锁最低战力敌
    b = Battle(rules, {}, [(0, "319202")], [(4, "321760"), (5, "322380")], max_rounds=2)
    an2 = [u for u in b.units if u.sid == "319202"][0]
    tank(b.by_side["B"][0]); tank(b.by_side["B"][1])
    lowp = min(b.by_side["B"], key=lambda u: (u.power, u.cell))
    hp0 = an2.hp
    b.round = 1
    b._fire("round_start", an2)
    check("殛魔安: 献祭50万 + 最低战力敌枷锁",
          abs((hp0 - an2.hp) - 500000) < 1 and lowp.stun == 1, f"{hp0 - an2.hp:.0f} {lowp.stun}")
    for _ in range(4):
        b._fire("after_damaged", an2, {"mult": 2.0, "hp_loss": 100.0})
    fl = [v for k, v, until in an2.mods if k == "flat"]
    b.round = 2
    b._take_turn(an2)
    check("殛魔安: 固伤+450×3 + 超杀后二段连击当回合3次",
          fl == [450.0, 450.0, 450.0] and len([l for l in b.logs if "[A0]→" in l]) == 3
          and sp["319202"]["super"]["label"] == "破魔涤世", f"{fl} {len([l for l in b.logs if '[A0]→' in l])}")

    # 320051 影月：超杀 1 横排 600%；每回合开始给同排血上限最高 [影月幽华]；超杀吸 2 魂 + 每个带免疫友军再 1 魂
    b = Battle(rules, {}, [(0, "320051")], [(3, "321760"), (4, "322380"), (5, "321943")], max_rounds=2)
    yu = [u for u in b.units if u.sid == "320051"][0]
    for u in b.by_side["B"]:
        tank(u)
    b.round = 2
    b._take_turn(yu)
    check("影月: 超杀1横排3位各200%", len([l for l in b.logs if "[A0]→" in l]) == 3,
          str(len([l for l in b.logs if "[A0]→" in l])))
    b = Battle(rules, {}, [(0, "320051"), (1, "321760")], [(4, "321760"), (8, "320511")], max_rounds=3)
    yu = [u for u in b.units if u.sid == "320051"][0]
    ally = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    smb = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    for u in b.by_side["B"]:
        tank(u)
    smb.soul = 10
    b.round = 1
    b._fire("round_start", yu)
    check("影月: 回合开始同横排血上限最高友军得[影月幽华]", ally.flags.get("影月幽华") == 1, str(ally.flags))
    ally.immune = 1
    b.round = 2
    b._take_turn(yu)
    check("影月: 超杀吸敌2魂 + 带免疫友军额外吸1魂", smb.soul == 7, str(smb.soul))

    # 320479 大乔：超杀后二段连击当回合 3 次；打克制目标每次命中吸敌 1 魂
    b = Battle(rules, {}, [(0, "320479")], [(4, "322381")], max_rounds=2)
    dq = [u for u in b.units if u.sid == "320479"][0]
    smb = [u for u in b.units if u.sid == "322381"][0]
    tank(smb)
    smb.soul = 10
    b.round = 2
    b._take_turn(dq)
    check("大乔: 超杀后二段连击3次 + 克制命中3次吸3魂",
          len([l for l in b.logs if "[A0]→" in l]) == 3 and smb.soul == 7,
          f"{len([l for l in b.logs if '[A0]→' in l])} {smb.soul}")

    # 梵天 ×2：进战同站位敌 [命运审判]+枷锁→150% 双攻最大值毁灭伤害（3 次解除）；超杀后免疫 1 次受击（3 次）
    for sid_f, name_f in (("320766", "御命梵天"), ("321083", "异端梵天")):
        b = Battle(rules, {}, [(0, sid_f)], [(0, "321760"), (3, "321943")], max_rounds=2)
        ft = [u for u in b.units if u.sid == sid_f][0]
        tg = [u for u in b.units if u.sid == "321760"][0]
        for u in b.by_side["B"]:
            tank(u)
        hp0 = tg.hp
        b._fire("battle_start", ft)
        check(f"{name_f}: 同站位敌得[命运审判]+枷锁并立刻受150%毁灭伤害",
              tg.stun == 1 and tg.flags.get("命运审判") == 1
              and abs((hp0 - tg.hp) - 1.5 * ft.top_atk()) < 1,
              f"{tg.stun} {tg.flags} {hp0 - tg.hp:.0f} vs {1.5 * ft.top_atk():.0f}")
        b._do_op({"op": "stun", "who": "enemy_same_cell", "n": 1}, ft, {}, "t")
        b._do_op({"op": "stun", "who": "enemy_same_cell", "n": 1}, ft, {}, "t")
        check(f"{name_f}: 累计3次毁灭伤害后解除命运审判",
              tg.flags.get("命运审判") == 0 and abs((hp0 - tg.hp) - 4.5 * ft.top_atk()) < 2,
              f"{tg.flags} {hp0 - tg.hp:.0f} vs {4.5 * ft.top_atk():.0f}")
        b.round = 2
        b._take_turn(ft)
        check(f"{name_f}: 超杀后获免疫1次受击", ft.immune == 1, str(ft.immune))

    # 319967 冥皇：超杀1纵列3位各100% + 对命中各目标200%双攻最大值毁灭伤害
    b = Battle(rules, {}, [(0, "319967")], [(2, "321760"), (5, "322380"), (8, "321943")], max_rounds=2)
    mh = [u for u in b.units if u.sid == "319967"][0]
    for u in b.by_side["B"]:
        tank(u)
    b.round = 2
    b._take_turn(mh)
    check("冥皇: 超杀1纵列3位 + 各受200%双攻最大值毁灭伤害",
          len([l for l in b.logs if "[A0]→" in l]) == 3
          and len([l for l in b.logs if "毁灭伤害→" in l]) == 3,
          f"{len([l for l in b.logs if '[A0]→' in l])} {len([l for l in b.logs if '毁灭伤害→' in l])}")

    # 321506 究：通灵14魂（克制600%→6魂、回合结束神无极每位+1≤3）；攻击前变克制属性；通灵后回50%生命
    b = Battle(rules, {}, [(4, "321506")], [(4, "319059")], max_rounds=1)
    jiu = [u for u in b.units if u.sid == "321506"][0]
    en = [u for u in b.units if u.sid == "319059"][0]
    b._fire("before_act", jiu, {"target": en})
    check("远洋究: 攻击前变为克制目标的属性 + 通灵配置",
          jiu.attr == "神火" and jiu.soul_cfg["threshold"] == 14
          and jiu.soul_cfg["counter_soul"] == {"per": 600, "gain": 6}
          and jiu.soul_cfg["round_end_per_attr"] == {"attr": "神无极", "max": 3, "gain": 1},
          f"{jiu.attr} {jiu.soul_cfg}")
    b = Battle(rules, {}, [(0, "321506"), (1, "321760")], [(4, "321760")], max_rounds=2)
    jiu = [u for u in b.units if u.sid == "321506"][0]
    tank(b.by_side["B"][0])
    jiu.hp = 1.0
    jiu.soul = 14
    b.round = 2
    b._check_transmigrate(jiu)
    check("远洋究: 通灵后回50%基础生命 + 30%灵盾",
          jiu.transformed and abs(jiu.hp - min(jiu.max_hp, 1.0 + 0.5 * jiu.max_hp)) < 2
          and abs(jiu.shield - 0.3 * jiu.max_hp) < 1,
          f"{jiu.hp:.0f} {jiu.shield:.0f}")
    b = Battle(rules, {}, [(0, "321506"), (1, "321760")], [(4, "321760")], max_rounds=1)
    jiu = [u for u in b.units if u.sid == "321506"][0]
    tank(b.by_side["B"][0])
    jiu.soul = 0
    b.round = 1
    b._round_end()
    check("远洋究: 完整回合结束存活神无极每位+1魂(≤3)", jiu.soul == 1, str(jiu.soul))

    # 318790 泰德：进战60%灵盾；超杀后连击；与终湮神同阵→斗志昂扬 3 回合成长 + 第2回合分享给终湮神
    b = Battle(rules, {}, [(0, "318790"), (2, "321988")], [(4, "321760")], max_rounds=2)
    td = [u for u in b.units if u.sid == "318790"][0]
    ly = [u for u in b.units if u.sid == "321988"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", td)
    check("泰德: 进战60%灵盾 + 与终湮神同阵得[斗志昂扬]",
          abs(td.shield - 0.6 * td.max_hp) < 1 and td.flags.get("斗志昂扬") == 1,
          f"{td.shield:.0f} {td.flags}")
    b.round = 1
    b._fire("round_end", td)
    check("泰德: 完整回合结束 +伤害20%/受伤-10%",
          abs(td.mod_sum("dealt", 1) - 0.2) < 1e-6 and abs(td.mod_sum("taken", 1) + 0.1) < 1e-6,
          f"{td.mod_sum('dealt', 1)} {td.mod_sum('taken', 1)}")
    b.round = 4
    b._fire("round_end", td)
    check("泰德: 斗志昂扬仅前3回合成长", abs(td.mod_sum("dealt", 4) - 0.2) < 1e-6,
          str(td.mod_sum("dealt", 4)))
    b.round = 2
    b._fire("round_start", td)
    b.round = 3
    b._fire("round_start", td)
    check("泰德: 第2回合开始终湮神得同强度增减伤(一次)",
          abs(ly.mod_sum("dealt", 3) - 0.2) < 1e-6 and abs(ly.mod_sum("taken", 3) + 0.1) < 1e-6,
          f"{ly.mod_sum('dealt', 3)} {ly.mod_sum('taken', 3)}")
    b = Battle(rules, {}, [(0, "318790")], [(4, "321760")], max_rounds=2)
    td = [u for u in b.units if u.sid == "318790"][0]
    tank(b.by_side["B"][0])
    b.round = 2
    b._take_turn(td)
    check("泰德: 超杀后连击当回合2次", len([l for l in b.logs if "[A0]→" in l]) == 2,
          str(len([l for l in b.logs if "[A0]→" in l])))

    # 319665 星格：普打1横排2位100%；超杀1横排600%且3目标时首次命中+100%（hit_mod 1 次）；逆克制不减伤；同排敌全灭得连携+回气储备
    b = Battle(rules, {}, [(0, "319665")], [(3, "321760"), (4, "320051"), (5, "320766")], max_rounds=2)
    xg = [u for u in b.units if u.sid == "319665"][0]
    for u in b.by_side["B"]:
        tank(u)
    b.round = 1
    b._take_turn(xg)
    check("星格: 普攻1横排2位", len([l for l in b.logs if "[A0]→" in l]) == 2,
          str(len([l for l in b.logs if "[A0]→" in l])))
    hps = {u.uid: u.hp for u in b.by_side["B"]}
    b.logs.clear()
    first = min(b.by_side["B"], key=lambda f: (f.eff(), -f.top_atk(), f.cell))
    b.round = 2
    b._take_turn(xg)
    pa = sp["319665"]["stats"]["pa"]

    def _raw(u):
        k = elem_mult("神光", u.attr)
        if k < 1.0:
            k = 1.0
        return (max(0.0, pa - u.st["pd"]) * 2.0 + 0.05 * pa) * k

    check("星格: 超杀1横排3位 + 3目标时首次命中+100%（消耗后失效）",
          len([l for l in b.logs if "[A0]→" in l]) == 3 and not xg.hit_mods
          and abs((hps[first.uid] - first.hp) - 2.0 * _raw(first)) < 2,
          f"{len([l for l in b.logs if '[A0]→' in l])} {hps[first.uid] - first.hp:.0f} vs {2.0 * _raw(first):.0f}")
    b = Battle(rules, {}, [(0, "319665")], [(4, "320051")], max_rounds=1)
    xg = [u for u in b.units if u.sid == "319665"][0]
    en = b.by_side["B"][0]
    tank(en)
    h0 = en.hp
    b.round = 1
    b._take_turn(xg)
    raw = max(0.0, sp["319665"]["stats"]["pa"] - en.st["pd"]) * 1.0 + 0.05 * sp["319665"]["stats"]["pa"]
    check("星格: 逆克制目标伤害不减少",
          abs((h0 - en.hp) - raw) < 2, f"{h0 - en.hp:.0f} vs {raw:.0f}")
    b = Battle(rules, {}, [(0, "319665"), (8, "320511")], [(1, "321760")], max_rounds=1)
    xg = [u for u in b.units if u.sid == "319665"][0]
    en = b.by_side["B"][0]
    tank(en)
    b._kill(en, xg)
    check("星格: 敌阵同横排全灭→1次连携 + 1次回气储备",
          xg.used.get("_links") == 1 and xg.flags.get("回气储备") == 1, f"{xg.used.get('_links')} {xg.flags}")

    # 无烬 ×2：英雄技光环+60%灵盾；神平衡≥5 回合开始前3位得[裂空炎狱]；超杀后最低血2位50%毁灭伤害；攻/受击后各50%毁灭伤害共2次/回合
    for sid_w, name_w in (("319058", "潜游无烬"), ("319060", "玄冕无烬")):
        b = Battle(rules, {}, [(0, sid_w), (1, "321760")], [(4, "321760"), (5, "322380"), (2, "321943")], max_rounds=3)
        wj = [u for u in b.units if u.sid == sid_w][0]
        al = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
        for u in b.by_side["B"]:
            tank(u)
        b._fire("battle_start", wj)
        check(f"{name_w}: 英雄技光环(五维+50000/伤害+25%/受伤-20%) + 60%基础生命灵盾",
              abs(al.max_hp - sp["321760"]["stats"]["life"] - 50000) < 1
              and abs(wj.mod_sum("dealt", 1) - 0.25) < 1e-6 and abs(wj.mod_sum("taken", 1) + 0.2) < 1e-6
              and abs(wj.shield - 0.6 * wj.max_hp) < 1,
              f"{al.max_hp:.0f} {wj.mod_sum('dealt', 1)} {wj.shield:.0f}/{wj.max_hp:.0f}")
        b.round = 2
        b.logs.clear()
        b._take_turn(wj)
        td3 = len([l for l in b.logs if "毁灭伤害→" in l])
        e4 = b.by_side["B"][0]
        b._fire("after_damaged", wj, {"attacker": e4, "mult": 2.0, "hp_loss": 100.0})
        td4 = len([l for l in b.logs if "毁灭伤害→" in l])
        b._fire("after_damaged", wj, {"attacker": e4, "mult": 2.0, "hp_loss": 100.0})
        td5 = len([l for l in b.logs if "毁灭伤害→" in l])
        check(f"{name_w}: 超杀后最低血2位毁灭伤害 + 攻/受击后共2次/回合",
              td3 == 3 and td4 == 4 and td5 == 4, f"{td3} {td4} {td5}")
        b2 = Battle(rules, {}, [(0, sid_w), (1, "319199"), (2, "319202"), (3, "318790"), (4, "319056"), (5, "318953")],
                    [(8, "321760")], max_rounds=1)
        wj2 = [u for u in b2.units if u.sid == sid_w][0]
        b2._fire("round_start", wj2)
        f1 = [u for u in b2.units if u.cell == 1][0].flags.get("裂空炎狱")
        f4 = [u for u in b2.units if u.cell == 4][0].flags.get("裂空炎狱")
        check(f"{name_w}: 神平衡≥5 → 回合开始站位最前3位神平衡得[裂空炎狱]",
              f1 == 1 and f4 is None, f"{f1} {f4}")

    # 320480 希里欧斯：常驻固伤降低2500；超杀后固伤降低5000(6回合)×3 + 回自身50%生命×3
    b = Battle(rules, {}, [(0, "320480")], [(4, "321760")], max_rounds=5)
    hs = [u for u in b.units if u.sid == "320480"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", hs)
    check("希里欧斯: 常驻[固伤降低·2500]",
          [v for k, v, u in hs.mods if k == "flat_taken"] == [2500.0], str(hs.mods))
    hs.hp = 1.0
    b.round = 2
    b._take_turn(hs)
    ft5 = [(v, u) for k, v, u in hs.mods if k == "flat_taken" and v == 5000.0]
    check("希里欧斯: 超杀后回50%生命 + 固伤降低5000持续6回合",
          abs(hs.hp - min(hs.max_hp, 1.0 + 0.5 * hs.max_hp)) < 2 and len(ft5) == 1 and ft5[0][1] == 8,
          f"{hs.hp:.0f} {ft5}")
    b.round = 3
    b._take_turn(hs)
    b.round = 4
    b._take_turn(hs)
    b.round = 5
    b._take_turn(hs)
    ft5 = [v for k, v, u in hs.mods if k == "flat_taken" and v == 5000.0]
    check("希里欧斯: [固伤降低·5000] 触发3次上限", len(ft5) == 3, str(len(ft5)))

    print()

# --- 20. 逐只整段建模第 11 批（15 只）---
    batch11 = ["321813", "318908", "318910", "320701", "321940", "319842", "319845",
               "321609", "319773", "319775", "320423", "322229", "320509", "319090", "321159"]
    check("models: 第 11 批已入 models/", all(x in sp for x in batch11))
    check("models: 第 11 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch11))

    # 321813 末日希里欧斯（同 320480）：固伤降低 2500 常驻；超杀后 5000(6回合) + 回 50% 生命
    b = Battle(rules, {}, [(0, "321813")], [(4, "321760")], max_rounds=2)
    hs = [u for u in b.units if u.sid == "321813"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", hs)
    hs.hp = 1.0
    b.round = 2
    b._take_turn(hs)
    check("末日希里欧斯: 常驻固伤降低2500 + 超杀回50%生命与5000降伤",
          [v for k, v, u in hs.mods if k == "flat_taken"] == [2500.0, 5000.0]
          and abs(hs.hp - min(hs.max_hp, 1.0 + 0.5 * hs.max_hp)) < 2 and hs.mods[1][2] == 8,
          f"{hs.mods} {hs.hp:.0f}")

    # 铁血超能：普攻 3 位 100%；超杀后按存活灵初梦之队数吸敌阵魂（≤5）；逆克制不减伤
    b = Battle(rules, {}, [(0, "318908"), (1, "318831"), (2, "318871")], [(4, "321760"), (8, "320511")], max_rounds=2)
    cn = [u for u in b.units if u.sid == "318908"][0]
    smb = [u for u in b.units if u.sid == "320511"][0]
    for u in b.by_side["B"]:
        tank(u)
    smb.soul = 10
    b.round = 2
    b._take_turn(cn)
    check("铁血超能: 超杀后按存活灵初梦之队(2)吸敌2魂 + 逆克制不减伤",
          smb.soul == 8 and sp["318908"].get("no_disadvantage") is True, str(smb.soul))
    b = Battle(rules, {}, [(0, "318908")], [(4, "321760"), (5, "322380"), (6, "321943")], max_rounds=1)
    cn = [u for u in b.units if u.sid == "318908"][0]
    for u in b.by_side["B"]:
        tank(u)
    b.round = 1
    b._take_turn(cn)
    check("铁血超能: 普攻3位各100%", len([l for l in b.logs if "[A0]→" in l]) == 3,
          str(len([l for l in b.logs if "[A0]→" in l])))

    # 超凡无双超能（当前版本）：普攻 3 位 110%；超杀 3 位 220% 且出手后获得[连击]；逆克制不减伤
    b = Battle(rules, {}, [(0, "318910"), (1, "318831"), (2, "318871")], [(4, "321760"), (5, "322380"), (6, "321943")], max_rounds=2)
    cn = [u for u in b.units if u.sid == "318910"][0]
    for u in b.by_side["B"]:
        tank(u)
    b.round = 2
    b._fire("after_act", cn, {"kind": "super"})
    link_ok = cn.flags.get("extra_actions") == 1
    b.logs.clear()
    b._take_turn(cn)
    sup_hits = [l for l in b.logs if "[A0]→" in l]
    check("超凡无双超能: 超杀3位220% + 出手后获得连击(额外1次出手6段) + 逆克制不减伤",
          len(sup_hits) == 6 and link_ok
          and sp["318910"]["normal"]["mult"] == 1.1
          and sp["318910"]["super"]["mult"] == 2.2 and sp["318910"].get("no_disadvantage") is True,
          f"hits={len(sup_hits)} link={link_ok}")
    b = Battle(rules, {}, [(0, "318910")], [(4, "321760"), (5, "322380"), (6, "321943")], max_rounds=1)
    cn = [u for u in b.units if u.sid == "318910"][0]
    for u in b.by_side["B"]:
        tank(u)
    b.round = 1
    b._take_turn(cn)
    check("超凡无双超能: 普攻3位各110%", len([l for l in b.logs if "[A0]→" in l]) == 3,
          str(len([l for l in b.logs if "[A0]→" in l])))

    # 烬狂炽勇·热血（当前版本）：普攻 200%、超杀 600%，超杀出手后降敌阵 4 魂
    b = Battle(rules, {}, [(0, "318831")], [(4, "320511")], max_rounds=2)
    rx = [u for u in b.units if u.sid == "318831"][0]
    smb = [u for u in b.units if u.sid == "320511"][0]
    tank(smb); smb.soul = 10
    b.round = 2
    b._take_turn(rx)
    check("烬狂炽勇·热血: 超杀600%且出手后降敌阵4魂",
          sp["318831"]["super"]["mult"] == 6.0 and smb.soul == 6,
          f"mult={sp['318831']['super']['mult']} soul={smb.soul}")

    # 圣佑御魂·暗黑（当前版本）：普攻/超杀 300%，出手前目标受伤提升40%，出手后连击且每大回合最多1次
    b = Battle(rules, {}, [(0, "318792")], [(4, "321760")], max_rounds=2)
    an = [u for u in b.units if u.sid == "318792"][0]
    foe = [u for u in b.by_side["B"] if u.sid == "321760"][0]
    tank(foe)
    b.round = 1
    b._take_turn(an)
    hits1 = [l for l in b.logs if "[A0]→" in l]
    b.logs.clear()
    b.round = 2
    b._take_turn(an)
    hits2 = [l for l in b.logs if "[A0]→" in l]
    check("圣佑御魂·暗黑: 普攻/超杀300% + 目标受伤提升40% + 每回合最多1次连击",
          sp["318792"]["normal"]["mult"] == 3.0 and sp["318792"]["super"]["mult"] == 3.0
          and len(hits1) == 2 and len(hits2) == 2
          and abs(foe.mod_sum("taken", 2) - 1.6) < 1e-6,
          f"r1={len(hits1)} r2={len(hits2)} taken={foe.mod_sum('taken', 2)}")

    # 泽非尔 ×2：常驻受伤-40%；超杀后若血≥50% 得150%灵盾+受伤-20%(1回合)；前3回合横排4属性得神风聚灵，己阵受击后消耗1层枷锁首位敌
    for sid_z, name_z in (("320701", "彷徨泽非尔"), ("321940", "孤城泽非尔")):
        b = Battle(rules, {}, [(0, sid_z), (1, "321760")], [(0, "320509"), (1, "318953")], max_rounds=3)
        ze = [u for u in b.units if u.sid == sid_z][0]
        for u in b.by_side["B"]:
            tank(u)
        b._fire("battle_start", ze)
        ok0 = abs(ze.mod_sum("taken", 1) + 0.4) < 1e-6
        b.round = 2
        b._take_turn(ze)
        check(f"{name_z}: 受伤-40%常驻 + 超杀后≥50%血得150%灵盾与受伤-20%",
              ok0 and abs(ze.shield - 1.5 * ze.max_hp) < 1
              and abs(ze.mod_sum("taken", 2) + 0.6) < 1e-6,
              f"{ok0} {ze.mod_sum('taken', 2)} {ze.shield:.0f}")
        ze.flags.clear(); ze.shield = 0.0; ze.mods.clear()
        b._fire("battle_start", ze)
        ze.hp = ze.max_hp * 0.4
        b.round = 3
        b._take_turn(ze)
        check(f"{name_z}: 血<50% 超杀不触发灵盾", ze.shield == 0.0 and abs(ze.mod_sum("taken", 3) + 0.4) < 1e-6,
              f"{ze.shield} {ze.mod_sum('taken', 3)}")
        ze.hp = ze.max_hp
        b.round = 1
        b._fire("round_start", ze)
        check(f"{name_z}: 同横排4种属性→2点神风聚灵", ze.flags.get("神风聚灵") == 2, str(ze.flags))
        e0 = min(b.by_side["B"], key=lambda u: u.cell)
        b._fire("ally_damaged", ze, {"attacker": e0, "defender": ze, "hp_loss": 100.0})
        check(f"{name_z}: 己阵受击消耗1层→枷锁敌阵首位",
              ze.flags.get("神风聚灵") == 1 and e0.stun == 1, f"{ze.flags} {e0.stun}")

    # 正理 ×2：轮回跃境(首次死亡+4魂)；死亡累计轮回灵力(4→吸2魂)；超杀 2 位 220% + 2层/4层广域打击 + 降4魂
    for sid_lz, name_lz in (("319842", "玉魄正理"), ("319845", "无尽轮回正理")):
        b = Battle(rules, {}, [(0, sid_lz), (1, "321760"), (8, "320511")], [(4, "321760"), (8, "320511")], max_rounds=3)
        lz = [u for u in b.units if u.sid == sid_lz][0]
        ally = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
        sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
        sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
        for u in b.by_side["B"]:
            tank(u)
        b._fire("battle_start", lz)
        check(f"{name_lz}: 进战全阵获[轮回跃境]", all(u.flags.get("轮回跃境") == 1 for u in b.by_side["A"]))
        sm_a.soul = 0
        b._kill(ally)
        check(f"{name_lz}: 轮回跃境首次死亡回魂2→4 + 正理获1点轮回灵力",
              sm_a.soul == 4 and lz.flags.get("轮回灵力") == 1, f"{sm_a.soul} {lz.flags}")
        sm_b.soul = 10
        lz.flags["轮回灵力"] = 3
        en = min(b.by_side["B"], key=lambda u: u.cell)
        en.first_death = True
        b._kill(en)
        check(f"{name_lz}: 轮回灵力满4→吸敌2魂并清零",
              lz.flags.get("轮回灵力") == 0 and sm_b.soul == 8, f"{lz.flags} {sm_b.soul}")
        b = Battle(rules, {}, [(0, sid_lz)], [(4, "321760"), (5, "322380"), (6, "321943"), (7, "320230")], max_rounds=3)
        lz = [u for u in b.units if u.sid == sid_lz][0]
        for u in b.by_side["B"]:
            tank(u)
        lz.flags["轮回灵力"] = 2
        b.round = 2
        b._take_turn(lz)
        h2 = len([l for l in b.logs if "[A0]→" in l])
        lz.flags["轮回灵力"] = 4
        b.round = 3
        b._take_turn(lz)
        h3 = len([l for l in b.logs if "[A0]→" in l]) - h2
        check(f"{name_lz}: 超杀2位220% + 2层广域打击3目标 / 4层4目标", h2 == 3 and h3 == 4, f"{h2} {h3}")

    # 321609 诺雅：通灵14魂 + 进战5魂 + 完整回合神光系出手+5 + 受伤-30%
    b = Battle(rules, {}, [(0, "321609"), (1, "321760")], [(4, "321760")], max_rounds=2)
    ny = [u for u in b.units if u.sid == "321609"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", ny)
    check("昼夜诺雅: 进战+5魂 + 受伤-30% + 通灵14",
          ny.soul == 5 and ny.mod_sum("taken", 1) == -0.3 and ny.soul_cfg["threshold"] == 14,
          f"{ny.soul} {ny.mod_sum('taken', 1)}")
    ny.soul = 0
    ny.acted_round = 1
    b.round = 1
    b._round_end()
    check("昼夜诺雅: 完整回合有神光系出手+5魂", ny.soul == 5, str(ny.soul))

    # 次元龙 ×2：普攻连出2次；超杀敌阵全体合计800%均摊；敌亡≤1给炎统之力（出手后枷锁首位敌），≥2给焚寂之力
    for sid_cy, name_cy in (("319773", "火次元"), ("319775", "次元龙")):
        b = Battle(rules, {}, [(0, sid_cy)], [(4, "321760"), (5, "322380"), (6, "321943"), (7, "320230")], max_rounds=2)
        cy = [u for u in b.units if u.sid == sid_cy][0]
        for u in b.by_side["B"]:
            tank(u)
        b.round = 1
        b._take_turn(cy)
        n1 = len([l for l in b.logs if "[A0]→" in l])
        e0 = min(b.by_side["B"], key=lambda u: u.cell)
        check(f"{name_cy}: 普攻连续出手2次 + 敌亡≤1得炎统之力并于第2次出手后枷锁首位敌",
              n1 == 2 and e0.stun == 1 and cy.flags.get("炎统之力", 0) == 0,
              f"{n1} {e0.stun} {cy.flags}")
        b = Battle(rules, {}, [(0, sid_cy)], [(4, "321760"), (5, "322380"), (6, "321943"), (7, "320230")], max_rounds=2)
        cy = [u for u in b.units if u.sid == sid_cy][0]
        for u in b.by_side["B"]:
            tank(u)
        b.round = 2
        b._take_turn(cy)
        ma = sp[sid_cy]["stats"]["ma"]
        exp = 0.0
        for u in b.by_side["B"]:
            k = elem_mult(sp[sid_cy]["attr"], u.attr)
            if k < 1.0:
                k = 1.0
            exp += (max(0.0, ma - u.st["md"]) * 2.0 + 0.05 * ma) * k
        hits = [l for l in b.logs if "[A0]→" in l]
        got = sum(float(l.split("dmg=")[1].split()[0].replace(",", "")) for l in hits)
        check(f"{name_cy}: 超杀敌阵全体合计800%均摊(4位各200%)",
              len(hits) == 4 and abs(got - exp) < 4,
              f"{len(hits)} {got:.0f} vs {exp:.0f}")
        b2 = Battle(rules, {}, [(0, sid_cy)], [(4, "321760"), (5, "322380"), (6, "321943")], max_rounds=3)
        cy2 = [u for u in b2.units if u.sid == sid_cy][0]
        for u in b2.by_side["B"]:
            tank(u)
        b2._kill(b2.by_side["B"][0]); b2._kill(b2.by_side["B"][1])
        b2.round = 3
        b2._take_turn(cy2)
        check(f"{name_cy}: 敌阵死亡≥2→得焚寂之力", cy2.flags.get("焚寂之力") == 1, str(cy2.flags))

    # 320423 奈非利塔：常驻受伤-30%；超杀1横排2位400% + 50%灵盾×3；攻击未掉血→战意激增(每回合3次)
    b = Battle(rules, {}, [(0, "320423")], [(3, "321760"), (4, "322380")], max_rounds=2)
    nf = [u for u in b.units if u.sid == "320423"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", nf)
    b.round = 2
    b._take_turn(nf)
    check("奈非利塔: 受伤-30% + 超杀1横排2位 + 50%灵盾",
          abs(nf.mod_sum("taken", 1) + 0.3) < 1e-6 and len([l for l in b.logs if "[A0]→" in l]) == 2
          and abs(nf.shield - 0.5 * nf.max_hp) < 1,
          f"{nf.mod_sum('taken', 1)} {len([l for l in b.logs if '[A0]→' in l])} {nf.shield:.0f}")
    for _ in range(4):
        b._fire("after_hit", nf, {"hp_loss": 0.0, "elem": 1.0, "mult": 2.0})
    check("奈非利塔: 目标未掉血→战意激增（每大回合3次上限）", nf.flags.get("战意激增") == 3, str(nf.flags))

    # 322229 御命龙皇梵天：英雄技光环；超杀400%+吸2魂；空位非满→分身flag；满9人→前3回合每次死亡复生100%+战意激增
    b = Battle(rules, {}, [(0, "322229"), (1, "321760")], [(4, "321760"), (8, "320511")], max_rounds=2)
    ft = [u for u in b.units if u.sid == "322229"][0]
    al = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    smb = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    for u in b.by_side["B"]:
        tank(u)
    smb.soul = 10
    b._fire("battle_start", ft)
    check("御命龙皇梵天: 英雄技光环(+50000生命/伤害+25%/受伤-20%) + 有空位记分身flag",
          abs(al.max_hp - sp["321760"]["stats"]["life"] - 50000) < 1 and abs(ft.mod_sum("dealt", 1) - 0.25) < 1e-6
          and ft.flags.get("分身") == 1,
          f"{al.max_hp:.0f} {ft.mod_sum('dealt', 1)} {ft.flags}")
    b.round = 2
    b._take_turn(ft)
    check("御命龙皇梵天: 超杀400% + 降敌阵2魂", smb.soul == 8, str(smb.soul))
    full_own = [(i, s) for i, s in enumerate(["322229", "321760", "322380", "321943", "320230", "320511", "319199", "319202", "318790"])]
    b2 = Battle(rules, {}, full_own, [(4, "321760")], max_rounds=4)
    ft2 = [u for u in b2.units if u.sid == "322229"][0]
    tank(b2.by_side["B"][0])
    b2._fire("battle_start", ft2)
    ok0 = "分身" not in ft2.flags
    for r in (1, 2, 3, 4):
        b2.round = r
        b2._fire("round_start", ft2)
    check("御命龙皇梵天: 满员无分身→前3回合各得1次100%死亡复生+战意激增",
          ok0 and len(ft2.revives) == 3 and all(rv == {"pct": 1.0, "times": 1} for rv in ft2.revives)
          and ft2.flags.get("战意激增") == 3,
          f"{ok0} {ft2.revives} {ft2.flags}")

    # 320509 御神：超杀枷锁目标；同横排敌合计3次无法行动→吸3魂(1次)；英雄技：神火/神无极≥4 前5回合结束给所有带枷锁的敌合计100%毁灭伤害
    b = Battle(rules, {}, [(0, "320509")], [(0, "321760"), (1, "322380"), (2, "321943"), (8, "320511")], max_rounds=2)
    ys = [u for u in b.units if u.sid == "320509"][0]
    smb = [u for u in b.units if u.sid == "320511"][0]
    for u in b.by_side["B"]:
        tank(u)
    smb.soul = 10
    b.round = 2
    b._take_turn(ys)
    check("御神: 超杀后枷锁目标", sum(1 for u in b.by_side["B"] if u.stun == 1) == 1,
          str([(u.sid, u.stun) for u in b.by_side["B"]]))
    for i in range(4):
        b._do_op({"op": "stun", "who": "enemy_first", "n": 1}, ys, {}, f"t{i}")
    check("御神: 同横排敌累计3次无法行动→吸敌3魂（1次）", smb.soul == 7, str(smb.soul))
    b2 = Battle(rules, {}, [(0, "320509"), (1, "320511"), (2, "321506"), (3, "319058")], [(4, "321760"), (5, "322380")], max_rounds=5)
    ys2 = [u for u in b2.units if u.sid == "320509"][0]
    e4 = b2.by_side["B"][0]
    tank(e4); tank(b2.by_side["B"][1])
    e4.stun = 1
    hp0 = e4.hp
    b2.round = 2
    b2._fire("round_end", ys2)
    check("御神: 英雄技神火/神无极≥4→回合结束带枷锁敌受100%双攻最大值毁灭伤害",
          abs((hp0 - e4.hp) - ys2.top_atk()) < 1, f"{hp0 - e4.hp:.0f} vs {ys2.top_atk():.0f}")

    # 319090 诸葛亮：首位战力比较→枷锁敌首位；超杀后得八卦迷阵（1次）
    b = Battle(rules, {}, [(0, "319090")], [(0, "321760")], max_rounds=1)
    zg = [u for u in b.units if u.sid == "319090"][0]
    en = b.by_side["B"][0]
    tank(en)
    b._fire("battle_start", zg)
    low = en.stun
    b2 = Battle(rules, {}, [(0, "322381"), (1, "319090")], [(0, "321760")], max_rounds=3)
    zg2 = [u for u in b2.units if u.sid == "319090"][0]
    en2 = b2.by_side["B"][0]
    tank(en2)
    b2._fire("battle_start", zg2)
    check("诸葛亮: 己阵首位战力低不触发 / 高→枷锁敌阵首位",
          low == 0 and en2.stun == 1, f"{low} {en2.stun}")
    b2.round = 2
    b2._take_turn(zg2)
    b2.round = 3
    b2._take_turn(zg2)
    check("诸葛亮: 超杀后获八卦迷阵（仅1次）", zg2.flags.get("八卦迷阵") == 1, str(zg2.flags))

    # 321159 大天使：光环+60%灵盾；超杀辅助无伤+全阵暴击蓄力；死亡≥2 回最低2位20%血(1次)；圣魔护佑：目标≥4→300万盾；每5回合回最低1位30%×3
    b = Battle(rules, {}, [(0, "321159"), (1, "320480"), (2, "319056"), (3, "321813"), (4, "321506")],
               [(4, "321760"), (5, "322380")], max_rounds=6)
    dts = [u for u in b.units if u.sid == "321159"][0]
    e4 = b.by_side["B"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", dts)
    check("大天使: 英雄技光环 + 60%灵盾 + 神光/神无极≥5 全阵3次圣魔护佑",
          abs(dts.shield - 0.6 * dts.max_hp) < 1 and abs(dts.mod_sum("dealt", 1) - 0.25) < 1e-6
          and all(u.flags.get("圣魔护佑") == 3 for u in b.by_side["A"] if u.side == "A"),
          f"{dts.shield:.0f} {[u.flags.get('圣魔护佑') for u in b.by_side['A']]}")
    hp_e = {u.uid: u.hp for u in b.by_side["B"]}
    b.round = 2
    b._take_turn(dts)
    check("大天使: 超杀为辅助无伤害 + 全阵暴击蓄力",
          all(hp_e[u.uid] == u.hp for u in b.by_side["B"])
          and all(u.flags.get("暴击蓄力") == 1 for u in b.by_side["A"] if u.side == "A"),
          str(hp_e))
    ally1 = [u for u in b.by_side["A"] if u.cell == 1][0]
    ally2 = [u for u in b.by_side["A"] if u.cell == 2][0]
    ally1.hp = 1.0; ally2.hp = 2.0
    b._fire("ally_before_act", dts, {"actor": ally1, "targets": [e4, e4, e4, e4],
                                     "skill": {}, "kind": "super"})
    check("大天使: 圣魔护佑(目标数≥4)→300万灵盾并消耗1层",
          abs(dts.shield - (0.6 * dts.max_hp + 3000000)) < 1 and dts.flags.get("圣魔护佑") == 2,
          f"{dts.shield:.0f} {dts.flags}")
    b._kill(ally1, e4); b._kill(ally2, e4)
    a3 = [u for u in b.by_side["A"] if u.cell == 3][0]
    a3.hp = 1.0
    b.round = 3
    b._take_turn(dts)
    hp_after = a3.hp
    check("大天使: 己阵死亡≥2→最低2位回20%(1次)",
          abs(hp_after - min(a3.max_hp, 1.0 + 0.2 * dts.max_hp)) < 2, f"{hp_after:.0f}")
    a3.hp = 1.0
    b.round = 5
    b._fire("round_end", dts)
    hp5 = a3.hp
    a3.hp = 1.0
    b.round = 6
    b._fire("round_end", dts)
    check("大天使: 每5回合结束回最低1位30%生命(≤3次)",
          abs(hp5 - min(a3.max_hp, 1.0 + 0.3 * dts.max_hp)) < 2 and a3.hp == 1.0, f"{hp5:.0f} {a3.hp}")

    print()

# --- 21. 逐只整段建模第 12 批（15 只）---
    batch12 = ["319424", "321815", "320135", "320418", "319738", "320609", "320696",
               "320660", "321658", "320608", "320610", "319774", "320179", "320180", "319740"]
    check("models: 第 12 批已入 models/", all(x in sp for x in batch12))
    check("models: 第 12 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch12))

    def _lognums(logs, key):
        out_ = []
        for l in logs:
            if key in l:
                for tok in l.split(key, 1)[1].split():
                    try:
                        out_.append(float(tok.replace(",", "")))
                        break
                    except ValueError:
                        continue
        return out_

    # 319424 界皇：超杀后[连击]+超杀封印(1次)；克制降1魂；首伤+2魂(1次)
    b = Battle(rules, {}, [(0, "319424"), (1, "320511")], [(4, "321760"), (5, "322380"), (8, "320511")], max_rounds=2)
    jh = [u for u in b.units if u.sid == "319424"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    for u in b.by_side["B"]:
        tank(u)
    sm_a.soul = 0
    sm_b.soul = 10
    b.round = 2
    b._take_turn(jh)
    hits = [l for l in b.logs if "[A0]→" in l]
    sealed = [u for u in b.by_side["B"] if u.flags.get("超杀封印") == 1]
    check("界皇: 超杀后[连击]额外出手1次 + 目标同横排1位得[超杀封印]",
          len(hits) == 2 and len(sealed) == 1, f"{len(hits)} {len(sealed)}")
    b._fire("after_hit", jh, {"elem": 1.5})
    check("界皇: 攻击克制目标后降敌阵1魂", sm_b.soul == 9, str(sm_b.soul))
    b._fire("after_damaged", jh, {"hp_loss": 100.0})
    b._fire("after_damaged", jh, {"hp_loss": 100.0})
    check("界皇: 首次受到伤害后获2魂（仅1次）", sm_a.soul == 2, str(sm_a.soul))
    tg = sealed[0]
    b.logs.clear()
    b.round = 2
    _sk_b = tg.used.get("_supers:2", 0)
    b._take_turn(tg)
    check("界皇: [超杀封印]使目标下次出手只能放普攻",
          any("[超杀封印]" in l for l in b.logs) and tg.flags.get("超杀封印") == 0
          and tg.used.get("_supers:2", 0) == _sk_b,
          f"{tg.flags.get('超杀封印')} {tg.used.get('_supers:2', 0)}")

    # 321815 极：契约分支未建模，仅普攻/超杀
    check("极: 普攻200%/超杀400% + 无契约触发",
          sp["321815"]["super"]["mult"] == 4.0 and sp["321815"]["normal"]["mult"] == 2.0
          and sp["321815"]["triggers"] == [])

    # 320135 帝一鸣：英雄技光环 + 进战1次免疫 + 超杀后免疫(3次)
    b = Battle(rules, {}, [(0, "320135"), (1, "321760")], [(4, "321760")], max_rounds=2)
    dm = [u for u in b.units if u.sid == "320135"][0]
    al = [u for u in b.units if u.sid == "321760"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", dm)
    check("帝一鸣: 英雄技光环(+50000生命/伤害+25%) + 进战[免疫]1次",
          abs(al.max_hp - sp["321760"]["stats"]["life"] - 50000) < 1 and dm.mod_sum("dealt", 1) == 0.25
          and dm.immune == 1, f"{al.max_hp:.0f} {dm.immune}")
    for _ in range(4):
        b._fire("after_act", dm, {"kind": "super", "target": None, "targets": []})
    check("帝一鸣: 超杀后获[免疫]（可触发3次）", dm.immune == 4, str(dm.immune))

    # 320418 奈非利塔：受伤-30% + 1横排2位400% + 50%灵盾 + 未掉血叠战意激增(每回合3次)
    b = Battle(rules, {}, [(0, "320418")], [(4, "321760"), (5, "322380")], max_rounds=2)
    nf = [u for u in b.units if u.sid == "320418"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", nf)
    ok0 = abs(nf.mod_sum("taken", 1) + 0.3) < 1e-6
    b.round = 2
    b._take_turn(nf)
    check("万象奈非利塔: 受伤-30% + 超杀1横排2位 + 50%灵盾",
          ok0 and len([l for l in b.logs if "[A0]→" in l]) == 2 and abs(nf.shield - 0.5 * nf.max_hp) < 1,
          f"{ok0} {nf.shield:.0f}")
    for _ in range(4):
        b._fire("after_hit", nf, {"hp_loss": 0.0, "elem": 1.0, "mult": 2.0})
    check("万象奈非利塔: 目标未掉血→战意激增（每回合3次上限）", nf.flags.get("战意激增") == 3, str(nf.flags))

    # 319738 希罗德：神平衡≥5 全阵3次紧急驰援；超杀后自身与最低血友军30%灵盾(1次)；受击有盾降1魂
    bals = [sid for sid, x in sp.items() if x["role"] == "神平衡"][:5]
    own = [(i, s) for i, s in enumerate(["319738"] + bals)]
    b = Battle(rules, {}, own, [(4, "321760"), (8, "320511")], max_rounds=2)
    xl = [u for u in b.units if u.sid == "319738"][0]
    ally = [u for u in b.units if u.side == "A" and u.sid == bals[0]][0]
    en = b.by_side["B"][0]
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", xl)
    check("希罗德: 英雄技神平衡≥5 全阵3次[紧急驰援] + 受伤降低(自常驻-30%与光环-20%合计-50%)",
          all(u.flags.get("紧急驰援") == 3 for u in b.by_side["A"]) and abs(xl.mod_sum("taken", 1) + 0.5) < 1e-6,
          str([u.flags.get("紧急驰援") for u in b.by_side["A"]]))
    ally.hp = ally.max_hp * 0.1
    b.round = 2
    b._take_turn(xl)
    check("希罗德: 超杀后自身与最低血友军各得30%灵盾(仅1次)",
          abs(xl.shield - 0.3 * xl.max_hp) < 1 and abs(ally.shield - 0.3 * xl.max_hp) < 1,
          f"{xl.shield:.0f} {ally.shield:.0f}")
    ally.shield = 0.0
    ally.hp = ally.max_hp * 0.2
    b._fire("ally_before_damage", xl, {"attacker": en, "defender": ally, "mult": 2.0, "elem": 1.0})
    check("希罗德: [紧急驰援]受击前血量≤30%→获自身40%灵盾并消耗1层",
          abs(ally.shield - 0.4 * ally.max_hp) < 1 and ally.flags.get("紧急驰援") == 2,
          f"{ally.shield:.0f} {ally.flags.get('紧急驰援')}")
    sm_b.soul = 10
    b._fire("after_damaged", xl, {"attacker": en, "hp_loss": 100.0})
    check("希罗德: 受击后自身持有灵盾→降敌阵1魂", sm_b.soul == 9, str(sm_b.soul))

    # 末炎 ×2：超杀后 200% 毁灭伤害 + 下1次受击反 400% 毁灭伤害；莲座祝福回合结束死亡复活 30%/100%
    for sid_mj in ("320609", "320696"):
        b = Battle(rules, {}, [(0, sid_mj)], [(4, "321760"), (5, "322380"), (8, "320511")], max_rounds=2)
        mj = [u for u in b.units if u.sid == sid_mj][0]
        e0 = b.by_side["B"][0]
        e1 = b.by_side["B"][1]
        for u in b.by_side["B"]:
            tank(u)
        b._fire("battle_start", mj)
        check(f"末炎({sid_mj}): 英雄技光环 + 进战2次[莲座祝福]",
              abs(mj.mod_sum("dealt", 1) - 0.25) < 1e-6 and mj.flags.get("莲座祝福") == 2)
        b.logs.clear()
        b.round = 2
        b._take_turn(mj)
        td = _lognums(b.logs, "毁灭伤害→")
        check(f"末炎({sid_mj}): 超杀后目标受200%双攻最大值毁灭伤害 + 下1次受击标记",
              any(abs(x - 2.0 * mj.top_atk()) < 1 for x in td) and mj.flags.get("莲焰反噬") == 1,
              f"{td} {mj.flags}")
        hp0 = e0.hp
        b._fire("after_damaged", mj, {"attacker": e0, "hp_loss": 100.0})
        check(f"末炎({sid_mj}): 下1次受击后攻击者受400%双攻最大值毁灭伤害",
              abs((hp0 - e0.hp) - 4.0 * mj.top_atk()) < 1 and mj.flags.get("莲焰反噬") == 0,
              f"{hp0 - e0.hp:.0f} vs {4.0 * mj.top_atk():.0f}")
        b._kill(mj)
        b.round = 2
        b._round_end()
        ok30 = mj.alive and abs(mj.hp - 0.3 * mj.max_hp) < 1 and mj.flags.get("莲座祝福") == 1
        b._kill(mj)
        e0.stun = 1
        e1.stun = 1
        b.round = 3
        b._round_end()
        ok100 = mj.alive and abs(mj.hp - mj.max_hp) < 1 and mj.flags.get("莲座祝福") == 0
        b._kill(mj)
        b.round = 4
        b._round_end()
        ok_no = not mj.alive
        check(f"末炎({sid_mj}): 完整回合结束死亡复活(2次)：敌无2个无法行动回30% / 有2个回100% / 用尽不复生",
              ok30 and ok100 and ok_no, f"{ok30} {ok100} {ok_no}")

    # 帝释天 ×2：优先可行动目标；超杀第1次枷锁目标、第2次及以上给下1位神攻友军2500破击之力；克制降1魂
    for sid_ds in ("320660", "321658"):
        b = Battle(rules, {}, [(0, sid_ds), (1, "320608")], [(4, "321760"), (5, "322380"), (8, "320511")], max_rounds=2)
        ds = [u for u in b.units if u.sid == sid_ds][0]
        ally = [u for u in b.units if u.sid == "320608" and u.side == "A"][0]
        eA = [u for u in b.by_side["B"] if u.cell == 4][0]
        eB = [u for u in b.by_side["B"] if u.cell == 5][0]
        sm_b = [u for u in b.by_side["B"] if u.sid == "320511"][0]
        for u in b.by_side["B"]:
            tank(u)
        eB.hp = 1.0
        eB.stun = 1
        sm_b.soul = 10
        b.round = 1
        b._take_turn(ds)
        h1 = [l for l in b.logs if "[A0]→" in l]
        check(f"帝释天({sid_ds}): 优先攻击可以行动的目标（跳过无法行动的低血敌）",
              len(h1) == 1 and eA.name in h1[0], str(h1[:1]))
        b.logs.clear()
        b.round = 2
        b._take_turn(ds)
        ok_branch1 = eA.stun == 1 and ally.flags.get("破击之力") is None
        b._take_turn(ds)
        check(f"帝释天({sid_ds}): 超杀第1次→枷锁目标；同大回合第2次→下1位神攻友军2500破击之力",
              ok_branch1 and ally.flags.get("破击之力") == 2500,
              f"{ok_branch1} {eA.stun} {ally.flags.get('破击之力')}")
        b._fire("after_hit", ds, {"elem": 1.5})
        check(f"帝释天({sid_ds}): 攻击克制目标后降敌阵1魂", sm_b.soul == 9, str(sm_b.soul))

    # 湮灭神女 / 龙尊 ×2：首次出手前有无法行动敌→龙息（出手后3位150%毁灭伤害/回合1次）；否则龙怒（目标横排2位枷锁1次）
    for sid_mm in ("320608", "320610"):
        b = Battle(rules, {}, [(0, sid_mm)], [(4, "321760"), (5, "322380")], max_rounds=2)
        mm = [u for u in b.units if u.sid == sid_mm][0]
        for u in b.by_side["B"]:
            tank(u)
        b.round = 1
        b._take_turn(mm)
        stunned_n = sum(1 for u in b.by_side["B"] if u.stun == 1)
        check(f"湮灭({sid_mm}): 无无法行动敌→[湮灭龙怒]出手后枷锁目标横排2位(1次)",
              mm.flags.get("湮灭龙息") is None and mm.flags.get("湮灭龙怒") == 0 and stunned_n == 2,
              f"{mm.flags} {stunned_n}")
        b2 = Battle(rules, {}, [(0, sid_mm)], [(4, "321760"), (5, "322380"), (6, "321943")], max_rounds=2)
        mm2 = [u for u in b2.units if u.sid == sid_mm][0]
        for u in b2.by_side["B"]:
            tank(u)
        b2.by_side["B"][0].stun = 1
        b2.logs.clear()
        b2.round = 1
        b2._take_turn(mm2)
        td = _lognums(b2.logs, "毁灭伤害→")
        exp = 3 * 1.5 * mm2.top_atk()
        check(f"湮灭({sid_mm}): 有无法行动敌→[湮灭龙息]出手后敌阵3位各受150%毁灭伤害",
              mm2.flags.get("湮灭龙息") == 1 and len(td) == 3 and abs(sum(td) - exp) < 3,
              f"{mm2.flags} {td} vs {exp:.0f}")

    # 319774 大天使：光环+60%盾；超杀辅助无伤+全阵600暴击之力；死亡≥2回2位20%(1次)；圣魔护佑；每5回合回30%×3
    b = Battle(rules, {}, [(0, "319774"), (1, "320480"), (2, "319056"), (3, "321813"), (4, "321506")],
               [(4, "321760"), (5, "322380")], max_rounds=6)
    dts = [u for u in b.units if u.sid == "319774"][0]
    e4 = b.by_side["B"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", dts)
    check("曜冥大天使: 英雄技光环 + 60%灵盾 + 神光/神无极≥5 全阵3次圣魔护佑",
          abs(dts.shield - 0.6 * dts.max_hp) < 1 and abs(dts.mod_sum("dealt", 1) - 0.25) < 1e-6
          and all(u.flags.get("圣魔护佑") == 3 for u in b.by_side["A"]),
          f"{dts.shield:.0f}")
    hp_e = {u.uid: u.hp for u in b.by_side["B"]}
    b.round = 2
    b._take_turn(dts)
    check("曜冥大天使: 超杀为辅助无伤害 + 全阵获600点暴击之力",
          all(hp_e[u.uid] == u.hp for u in b.by_side["B"])
          and all(u.flags.get("暴击之力") == 600 for u in b.by_side["A"]),
          str([u.flags.get("暴击之力") for u in b.by_side["A"]]))
    ally1 = [u for u in b.by_side["A"] if u.cell == 1][0]
    ally2 = [u for u in b.by_side["A"] if u.cell == 2][0]
    ally1.hp = 1.0
    ally2.hp = 2.0
    b._fire("ally_before_act", dts, {"actor": ally1, "targets": [e4, e4, e4, e4], "skill": {}, "kind": "super"})
    check("曜冥大天使: 圣魔护佑(目标数≥4)→300万灵盾并消耗1层",
          abs(dts.shield - (0.6 * dts.max_hp + 3000000)) < 1 and dts.flags.get("圣魔护佑") == 2,
          f"{dts.shield:.0f} {dts.flags}")
    b._kill(ally1, e4)
    b._kill(ally2, e4)
    a3 = [u for u in b.by_side["A"] if u.cell == 3][0]
    a3.hp = 1.0
    b.round = 3
    b._take_turn(dts)
    check("曜冥大天使: 己阵死亡≥2→最低2位回20%(1次)",
          abs(a3.hp - min(a3.max_hp, 1.0 + 0.2 * dts.max_hp)) < 2, f"{a3.hp:.0f}")
    a3.hp = 1.0
    b.round = 5
    b._fire("round_end", dts)
    hp5 = a3.hp
    a3.hp = 1.0
    b.round = 6
    b._fire("round_end", dts)
    check("曜冥大天使: 每5回合结束回最低1位30%生命",
          abs(hp5 - min(a3.max_hp, 1.0 + 0.3 * dts.max_hp)) < 2 and a3.hp == 1.0, f"{hp5:.0f}")

    # 炎龙侠 ×2：超杀前自身与下1位同属性友军[焚烬封魔]（倍率100%+原倍率毁灭伤害）；超杀后50%盾×3；站位列效果
    for sid_yl in ("320179", "320180"):
        b = Battle(rules, {}, [(0, sid_yl), (1, "320609")], [(4, "321760")], max_rounds=2)
        yl = [u for u in b.units if u.sid == sid_yl][0]
        ally = [u for u in b.units if u.sid == "320609" and u.side == "A"][0]
        e = b.by_side["B"][0]
        tank(e)
        b.logs.clear()
        b.round = 2
        b._take_turn(yl)
        hits = [l for l in b.logs if "[A0]→" in l]
        td = _lognums(b.logs, "毁灭伤害→")
        check(f"炎龙侠({sid_yl}): 超杀[焚烬封魔]→本次倍率100%命中+原倍率400%毁灭伤害；下1位同属性友军得[焚烬封魔]",
              len(hits) == 1 and " x1 " in hits[0] and any(abs(x - 4.0 * yl.top_atk()) < 1 for x in td)
              and ally.flags.get("焚烬封魔") == 1 and yl.flags.get("焚烬封魔") == 0,
              f"{hits[:1]} {td} {ally.flags.get('焚烬封魔')}")
        check(f"炎龙侠({sid_yl}): 超杀后50%基础生命上限灵盾", abs(yl.shield - 0.5 * yl.max_hp) < 1,
              f"{yl.shield:.0f}")
        b2 = Battle(rules, {}, [(0, sid_yl)], [(4, "321760")], max_rounds=3)
        yl2 = [u for u in b2.units if u.sid == sid_yl][0]
        tank(b2.by_side["B"][0])
        b2.round = 1
        b2._fire("round_start", yl2)
        ok_c0r1 = abs(yl2.mod_sum("taken", 1) + 0.3) < 1e-6 and yl2.flags.get("格挡之力") == 600
        b2.round = 2
        b2._fire("round_start", yl2)
        ok_c0r2 = b2._skill_for(yl2, "super")["mult"] == 7.0
        b3 = Battle(rules, {}, [(2, sid_yl)], [(4, "321760")], max_rounds=3)
        yl3 = [u for u in b3.units if u.sid == sid_yl][0]
        tank(b3.by_side["B"][0])
        b3.round = 1
        b3._fire("round_start", yl3)
        ok_c2r1 = b3._skill_for(yl3, "super")["mult"] == 7.0 and yl3.mod_sum("taken", 1) == 0.0
        b3.round = 2
        b3._fire("round_start", yl3)
        ok_c2r2 = abs(yl3.mod_sum("taken", 2) + 0.3) < 1e-6 and yl3.flags.get("格挡之力") == 600
        check(f"炎龙侠({sid_yl}): 站位第1/2列得受伤-30%+600格挡，第3列超杀倍率永久+300%，第2回合补齐另一项",
              ok_c0r1 and ok_c0r2 and ok_c2r1 and ok_c2r2,
              f"{ok_c0r1} {ok_c0r2} {ok_c2r1} {ok_c2r2}")

    # 319740 时空：普攻2位/超杀3位；免伤(倍率≤300%免疫1次)；满血出手前广域打击+1；时渊之力英雄技
    b = Battle(rules, {}, [(0, "319740")], [(4, "321760"), (5, "322380"), (6, "321943"), (7, "320230")], max_rounds=2)
    sk = [u for u in b.units if u.sid == "319740"][0]
    e = b.by_side["B"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", sk)
    check("时空: 英雄技光环 + 进战1次[免伤]",
          abs(sk.mod_sum("dealt", 1) - 0.25) < 1e-6 and sk.flags.get("免伤") == 1)
    hp0 = sk.hp
    b._hit(e, sk, {"use": "pa", "mult": 4.0, "label": "t"}, "normal")
    ok_hi = sk.hp < hp0 and sk.flags.get("免伤") == 1
    hp1 = sk.hp
    b.logs.clear()
    b._hit(e, sk, {"use": "pa", "mult": 2.0, "label": "t"}, "normal")
    ok_lo = sk.hp == hp1 and sk.flags.get("免伤") == 0
    check("时空: [免伤]仅对倍率≤300%的攻击伤害降为0并消耗", ok_hi and ok_lo, f"{ok_hi} {ok_lo}")
    sk.hp = sk.max_hp
    b.logs.clear()
    b.round = 1
    b._take_turn(sk)
    check("时空: 满血出手前获[广域打击·1]→普攻2位变3位",
          len([l for l in b.logs if "[A0]→" in l]) == 3, str(len([l for l in b.logs if "[A0]→" in l])))

    def _has_soul_op(sid):
        return any(op.get("op") == "soul" for t in (sp[sid].get("triggers") or []) for op in (t.get("do") or []))

    atk_sids = [sid for sid, x in sp.items() if x["role"] == "神攻" and not _has_soul_op(sid)][:3]
    bal_sid = next(sid for sid, x in sp.items() if x["role"] == "神平衡")
    spd_sid = next(sid for sid, x in sp.items() if x["role"] == "神速度")
    own = [(0, "319740")] + [(i + 1, s) for i, s in enumerate(atk_sids + [bal_sid, spd_sid])]
    b2 = Battle(rules, {}, own, [(4, "321760"), (8, "320511")], max_rounds=2)
    sm_b = [u for u in b2.units if u.sid == "320511" and u.side == "B"][0]
    for u in b2.by_side["B"]:
        tank(u)
    sm_b.soul = 10
    b2.round = 1
    b2._round_start()
    atk_units = [u for u in b2.by_side["A"] if u.sid in atk_sids]
    ok_flag = all(u.flags.get("时渊之力") == 2 for u in atk_units) and len(atk_units) == 3
    actor = atk_units[0]
    b2.round = 1
    b2._take_turn(actor)
    check("时空: 英雄技(神攻≥3且基础职业≥3种)每回合给神攻友军2次[时渊之力]；其出手消耗1层并降敌阵1魂",
          ok_flag and actor.flags.get("时渊之力") == 1 and sm_b.soul == 9,
          f"{ok_flag} {actor.flags.get('时渊之力')} {sm_b.soul}")


# --- 22. 逐只整段建模第 13 批（15 只）---
    batch13 = ["320376", "320379", "320181", "319739", "319311", "320765", "319583",
               "319149", "319552", "319561", "320762", "320182", "321902", "321903", "320322"]
    check("models: 第 13 批已入 models/", all(x in sp for x in batch13))
    check("models: 第 13 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch13))

    # 320376 / 320379 盖西瑞：1位200%×2；超杀后250%灵盾/集中/沉梦初醒各3次；有盾受击+1魂；第1回合生命+40%；第2/3回合回40%
    b = Battle(rules, {}, [(0, "320376"), (1, "320511")], [(4, "321760")], max_rounds=3)
    gw = [u for u in b.units if u.sid == "320376"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    for u in b.by_side["B"]:
        tank(u)
    base_life = sp["320376"]["stats"]["life"]
    b.round = 0
    b._fire("battle_start", gw)
    check("盖西瑞: 第1大回合开始生命值与生命上限+40%",
          abs(gw.max_hp - base_life * 1.4) < 1 and abs(gw.hp - base_life * 1.4) < 1,
          f"{gw.max_hp:.0f}")
    for _ in range(5):
        b._fire("after_act", gw, {"kind": "super", "target": None, "targets": []})
    check("盖西瑞: 超杀后250%灵盾+[集中·纵向]+[沉梦初醒]（各限3次）",
          abs(gw.shield - gw.max_hp * 7.5) < 1 and gw.flags.get("沉梦初醒") == 3
          and gw.focus_until is not None,
          f"{gw.shield / gw.max_hp:.2f} {gw.flags.get('沉梦初醒')}")
    b.round = 1
    b._fire("after_damaged", gw, {"hp_loss": 10.0})
    s_has = sm_a.soul
    gw.shield = 0.0
    b._fire("after_damaged", gw, {"hp_loss": 10.0})
    check("盖西瑞: 有灵盾值受击后己阵通灵之魂+1，无盾不回", s_has == 1 and sm_a.soul == 1,
          f"{s_has} {sm_a.soul}")
    gw.hp = 10.0
    b.round = 2
    b._fire("round_start", gw)
    h2 = gw.hp
    gw.hp = 10.0
    b.round = 3
    b._fire("round_start", gw)
    check("盖西瑞: 第2、3大回合开始各恢复40%上限生命",
          abs(h2 - (10.0 + gw.max_hp * 0.4)) < 1 and abs(gw.hp - (10.0 + gw.max_hp * 0.4)) < 1,
          f"{h2:.0f} {gw.hp:.0f}")
    check("盖西瑞: 两款同名技能模型一致", sp["320376"]["triggers"] == sp["320379"]["triggers"])

    # 320181 时空：与 319740 同原文同模型（英雄技光环 + [免伤] + [时渊之力] + [广域打击·1]）
    b = Battle(rules, {}, [(0, "320181"), (1, "321760")], [(4, "321760")], max_rounds=2)
    sk1 = [u for u in b.units if u.sid == "320181"][0]
    ally = [u for u in b.units if u.sid == "321760" and u.side == "A"][0]
    tank(b.by_side["B"][0])
    b._fire("battle_start", sk1)
    check("时空(320181): 英雄技光环(+50000/伤害+25%/受伤-20%) + 进战[免伤]1次",
          abs(ally.max_hp - sp["321760"]["stats"]["life"] - 50000) < 1
          and sk1.mod_sum("dealt", 1) == 0.25 and sk1.flags.get("免伤") == 1
          and sp["320181"]["triggers"] == sp["319740"]["triggers"])
    b.round = 2
    b._fire("before_damage", sk1, {"mult": 3.0, "attacker": b.by_side["B"][0], "defender": sk1, "elem": 1.0})
    check("时空(320181): [免伤]使≤300%倍率攻击伤害降为0并消耗（免疫1次）",
          sk1.immune == 1 and sk1.flags.get("免伤") == 0, f"{sk1.immune} {sk1.flags.get('免伤')}")

    # 319739 女皇：普攻200%/超杀3位220%；克制目标后降敌阵1魂（PVP[竞技专精]分支未建模）
    b = Battle(rules, {}, [(0, "319739")], [(3, "321760"), (4, "321760"), (8, "320511")], max_rounds=2)
    nh = [u for u in b.units if u.sid == "319739"][0]
    for u in b.by_side["B"]:
        tank(u)
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    sm_b.soul = 5
    b.round = 2
    tg = b._pick_targets(nh, b._skill_for(nh, "super"))
    b._fire("after_hit", nh, {"elem": 1.0, "target": tg[0]})
    e1 = sm_b.soul
    b._fire("after_hit", nh, {"elem": 1.5, "target": tg[0]})
    check("女皇: 超杀3位220% + 克制目标后降敌阵1魂（未克制不回）",
          sp["319739"]["super"]["targets"] == 3 and sp["319739"]["super"]["mult"] == 2.2
          and len(tg) == 3 and e1 == 5 and sm_b.soul == 4, f"{len(tg)} {e1} {sm_b.soul}")

    # 319311 速影时空：出手前目标叠3层[崩甲]（每层双防-10%，上限6层）；[时空庇护]己阵首次受击获1次免疫
    b = Battle(rules, {}, [(0, "319311"), (1, "319552")], [(4, "321760")], max_rounds=2)
    sy = [u for u in b.units if u.sid == "319311"][0]
    al = [u for u in b.units if u.sid == "319552" and u.side == "A"][0]
    foe = b.by_side["B"][0]
    tank(foe)
    pd0, md0 = foe.st["pd"], foe.st["md"]
    b.round = 1
    b._fire("before_act", sy, {"target": foe, "targets": [foe], "kind": "normal"})
    check("速影时空: 出手前给目标叠3层[崩甲]（双防各×0.9³）",
          foe.flags.get("崩甲") == 3 and abs(foe.st["pd"] - pd0 * 0.9 ** 3) < 1e-6
          and abs(foe.st["md"] - md0 * 0.9 ** 3) < 1e-6, str(foe.flags.get("崩甲")))
    for _ in range(3):
        b._fire("before_act", sy, {"target": foe, "targets": [foe], "kind": "super"})
    check("速影时空: [崩甲]最多叠6层", foe.flags.get("崩甲") == 6
          and abs(foe.st["pd"] - pd0 * 0.9 ** 6) < 1e-6, str(foe.flags.get("崩甲")))
    b._fire("battle_start", sy)
    b.round = 1
    hp0 = al.hp
    b._hit(foe, al, {"use": "pa", "mult": 1.0, "label": "t"}, "normal")
    hp1 = al.hp
    b._hit(foe, al, {"use": "pa", "mult": 1.0, "label": "t"}, "normal")
    check("速影时空: [时空庇护]令己阵无免疫友军首次受击获1次免疫（抵消该击）",
          hp1 == hp0 and al.hp < hp0 and al.flags.get("时空庇护已用") == 1,
          f"{hp0:.0f} {hp1:.0f} {al.hp:.0f}")

    # 320765 白骑士·寺：打敌阵战力最高300%×2；超杀前目标[受伤提升·80%]；超杀后[连击]；[伤害提升·40%]；
    #  己阵神攻≤1→进战[隐身]+[净邪断魄]；己阵累计出手第6次→[连携]+[回气储备]
    b = Battle(rules, {}, [(0, "320765")], [(4, "321760"), (8, "319740")], max_rounds=2)
    bq = [u for u in b.units if u.sid == "320765"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", bq)
    check("白骑士: [伤害提升·40%] + 己阵神攻≤1进战[隐身]1大回合与[净邪断魄]",
          abs(bq.mod_sum("dealt", 1) - 0.4) < 1e-6 and bq.stealth_until == 1
          and bq.flags.get("净邪断魄") == 1,
          f"{bq.mod_sum('dealt', 1)} {bq.stealth_until} {bq.flags.get('净邪断魄')}")
    tg = b._pick_targets(bq, b._skill_for(bq, "normal"))
    check("白骑士: 目标选敌阵极限战力最高者（319740 战力30900 > 321760 28900）",
          len(tg) == 1 and tg[0].sid == "319740", str([t.sid for t in tg]))
    b.round = 2
    b._fire("before_act", bq, {"kind": "super", "target": tg[0], "targets": tg})
    check("白骑士: 超杀出手前令目标永久[受伤提升·80%]",
          abs(tg[0].mod_sum("taken", 99) - 0.8) < 1e-6, str(tg[0].mod_sum("taken", 99)))
    b._fire("after_act", bq, {"kind": "super", "target": tg[0], "targets": tg})
    check("白骑士: 超杀后获[连击]（额外出手1次）", bq.flags.get("extra_actions") == 1,
          str(bq.flags.get("extra_actions")))
    bq.flags["extra_actions"] = 0
    b.act_count["A"] = 6
    b.round = 2
    b._fire("team_act", bq, {"actor": bq})
    b._fire("team_act", bq, {"actor": bq})
    check("白骑士: 己阵累计出手第6次→[连携]1次+[回气储备]（仅1次）",
          bq.used.get("_links") == 1 and bq.flags.get("回气储备") == 1,
          f"{bq.used.get('_links')} {bq.flags.get('回气储备')}")

    # 319583 满月：200%/400%；超杀后[连击]（[因缘果报]持有者全死→[二段连击]）；
    #  进战[隐身]+给神召唤师/超级英雄等贴[因缘果报]；持有者首次死亡→+1[因缘之力]；[因缘之力]出手前耗1层得400[暴击之力]
    b = Battle(rules, {}, [(0, "319583"), (1, "321159"), (2, "320511")], [(4, "321760")], max_rounds=2)
    my = [u for u in b.units if u.sid == "319583"][0]
    hero = [u for u in b.units if u.sid == "321159"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", my)
    check("满月: 进战[隐身]1大回合 + 给超级英雄友军[因缘果报]（自身神攻不贴）",
          my.stealth_until == 1 and hero.flags.get("因缘果报") == 1
          and my.flags.get("因缘果报") is None,
          f"{my.stealth_until} {hero.flags.get('因缘果报')}")
    b.round = 2
    b._fire("after_act", my, {"kind": "super", "target": None, "targets": []})
    n1 = my.flags.get("extra_actions")
    my.flags["extra_actions"] = 0
    b._kill(hero)
    check("满月: 带[因缘果报]的友军首次死亡→自身+1[因缘之力] + 二段连击上限2",
          my.flags.get("因缘之力") == 1 and sp["319583"].get("extra_action_cap") == 2,
          str(my.flags.get("因缘之力")))
    b._fire("after_act", my, {"kind": "super", "target": None, "targets": []})
    check("满月: 持有者存活时超杀后[连击]1次，全死后强化为[二段连击]2次",
          n1 == 1 and my.flags.get("extra_actions") == 2, f"{n1} {my.flags.get('extra_actions')}")
    b.round = 1
    b._fire("before_act", my, {"kind": "normal", "target": None, "targets": []})
    check("满月: 出手前耗1点[因缘之力]→+400[暴击之力]",
          my.flags.get("因缘之力") == 0 and my.flags.get("暴击之力") == 400,
          f"{my.flags.get('因缘之力')} {my.flags.get('暴击之力')}")

    # 319149 天蛮王：200%×2；超杀后[二段连击]2次（仅1次）；满血[固伤提升·1500]/不满血[固伤降低·1500]
    b = Battle(rules, {}, [(0, "319149")], [(4, "321760")], max_rounds=3)
    tm = [u for u in b.units if u.sid == "319149"][0]
    tank(b.by_side["B"][0])
    b.round = 2
    b._fire("after_act", tm, {"kind": "super", "target": None, "targets": []})
    b._fire("after_act", tm, {"kind": "super", "target": None, "targets": []})
    check("天蛮王: 超杀后[二段连击]额外出手2次（仅触发1次，上限2）",
          tm.flags.get("extra_actions") == 2 and sp["319149"].get("extra_action_cap") == 2,
          str(tm.flags.get("extra_actions")))
    b._fire("before_act", tm, {"kind": "normal", "target": None, "targets": []})
    fd = tm.mod_sum("flat", 2)
    tm.hp = tm.max_hp * 0.5
    b._fire("before_act", tm, {"kind": "normal", "target": None, "targets": []})
    ft = tm.mod_sum("flat_taken", 2)
    check("天蛮王: 满血出手前[固伤提升·1500]，不满血[固伤降低·1500]",
          abs(fd - 1500) < 1e-6 and abs(ft - 1500) < 1e-6, f"{fd} {ft}")

    # 319552 / 319561 以撒：克隆系统未建模，仅常驻[受伤降低·30%]
    b = Battle(rules, {}, [(0, "319552")], [(4, "321760")], max_rounds=2)
    ys2 = [u for u in b.units if u.sid == "319552"][0]
    b._fire("battle_start", ys2)
    check("以撒(319552/319561): 常驻[受伤降低·30%]，克隆效果记 notes 未建模",
          abs(ys2.mod_sum("taken", 1) + 0.3) < 1e-6 and len(sp["319552"]["triggers"]) == 1
          and "克隆" in sp["319552"]["notes"] and "克隆" in sp["319561"]["notes"])

    # 320762 超神：100%/200%；超杀后+2魂 + [免疫]1次攻击（可触发3次）
    b = Battle(rules, {}, [(0, "320762"), (1, "320511")], [(4, "321760")], max_rounds=2)
    cs = [u for u in b.units if u.sid == "320762"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    tank(b.by_side["B"][0])
    sm_a.soul = 0
    b.round = 2
    for _ in range(4):
        b._fire("after_act", cs, {"kind": "super", "target": None, "targets": []})
    check("超神: 超杀后己阵通灵之魂+2且自身获[免疫]1次（限3次）",
          sm_a.soul == 8 and cs.immune == 3, f"{sm_a.soul} {cs.immune}")

    # 320182 以世：200%；超杀400%（自身有[免疫]→600%）；进战[免疫]1次；触发免疫+2魂(2次)；
    #  英雄技光环+免疫累计600%→自身[免疫]1次+战力最高神攻[战意激增·200%](2次)
    b = Battle(rules, {},
               [(0, "320182"), (1, "318908"), (2, "321760"), (3, "319738"), (4, "320511"), (5, "319552")],
               [(8, "321760")], max_rounds=2)
    ysh = [u for u in b.units if u.sid == "320182"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    atk_ally = [u for u in b.units if u.sid == "318908" and u.side == "A"][0]
    hit_ally = [u for u in b.units if u.sid == "319552" and u.side == "A"][0]
    foe = b.by_side["B"][0]
    tank(foe)
    b._fire("battle_start", ysh)
    check("以世: 英雄技光环 + 进战[免疫]1次 + 神灵/神无极≥4触发[流光一刹]",
          abs(atk_ally.mod_sum("dealt", 1) - 0.25) < 1e-6 and ysh.immune == 1
          and ysh.flags.get("流光一刹") == 1, f"{ysh.immune} {ysh.flags.get('流光一刹')}")
    b.round = 2
    m_with = b._skill_for(ysh, "super")["mult"]
    ysh.immune = 0
    m_without = b._skill_for(ysh, "super")["mult"]
    check("以世: 超杀基础400%，自身有[免疫]时强化至600%",
          m_with == 6.0 and m_without == 4.0, f"{m_with} {m_without}")
    ysh.immune = 0
    b._fire("after_act", ysh, {"kind": "super", "target": None, "targets": []})
    check("以世: 超杀后获[免疫]1次受击", ysh.immune == 1, str(ysh.immune))
    ysh.immune = 0
    sm_a.soul = 0
    for _ in range(3):
        b._fire("immune_triggered", ysh, {"attacker": foe, "mult": 1.0})
    check("以世: 受击触发免疫→己阵通灵之魂+2（可触发2次）", sm_a.soul == 4, str(sm_a.soul))
    ysh.immune = 0
    for _ in range(4):
        b._consume_immune(hit_ally, foe, 3.0, "测试")
    check("以世: 己阵受击免疫累计每600%攻击倍率→自身[免疫]1次+战力最高神攻[战意激增·200%]（限2次）",
          ysh.immune == 2 and atk_ally.flags.get("战意激增·200%") == 2,
          f"{ysh.immune} {atk_ally.flags.get('战意激增·200%')}")

    # 321902 / 321903 昆吾：未通灵100%；通灵后打敌阵战力最高150%/200%+[连击]；通灵14魂（进战+5/属性出手+5）
    b = Battle(rules, {}, [(0, "321902"), (1, "321760")], [(4, "321760"), (8, "319740")], max_rounds=2)
    kw = [u for u in b.units if u.sid == "321902"][0]
    for u in b.by_side["B"]:
        tank(u)
    b._fire("battle_start", kw)
    check("昆吾(321902): 进战+5魂 + [受伤降低·30%]；未通灵普攻/超杀100%",
          kw.soul == 5 and abs(kw.mod_sum("taken", 1) + 0.3) < 1e-6
          and b._skill_for(kw, "normal")["mult"] == 1.0 and b._skill_for(kw, "super")["mult"] == 1.0)
    kw.soul = 14
    b.round = 2
    b._gain_soul("A", 0)
    sk_t = b._skill_for(kw, "normal")
    sk_s = b._skill_for(kw, "super")
    check("昆吾(321902): 14魂通灵→变身+30%灵盾+立刻出手；通灵形态150%打战力最高+[连击]",
          kw.transformed and kw.shield >= kw.max_hp * 0.3 - 1
          and sk_t["mult"] == 1.5 and sk_s["mult"] == 1.5
          and sk_s.get("mode") == "highest_power_enemy"
          and kw.flags.get("extra_actions", 0) >= 1,
          f"{kw.transformed} {sk_s['mult']} {kw.flags.get('extra_actions')}")
    check("昆吾(321903): 通灵形态200%打战力最高 + 通灵技魂条件",
          sp["321903"]["transformed_skills"]["super"]["mult"] == 2.0
          and sp["321903"]["soul"]["threshold"] == 14
          and sp["321903"]["soul"]["round_end_if_attr_acted"] == ["神火", "神草", "神水", "神无极"])

    # 320322 诺雅：普攻200%/超杀400%打敌阵最后1位；超杀后全队[免疫]（可触发3次，近似全队）；
    #  克制降敌阵1魂；[连携]出手后+2魂（每回合2次）；[浮光回响]超杀后消耗；英雄技光环+前3大回合各横排最前[浮光回响]
    b = Battle(rules, {}, [(0, "320322"), (1, "320511"), (2, "321760")], [(4, "321760"), (8, "320511")], max_rounds=4)
    ny = [u for u in b.units if u.sid == "320322"][0]
    sm_a = [u for u in b.units if u.sid == "320511" and u.side == "A"][0]
    for u in b.by_side["B"]:
        tank(u)
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    tg = b._pick_targets(ny, b._skill_for(ny, "normal"))
    check("诺雅: 普攻/超杀打敌阵站位最后1位（cell 8）",
          len(tg) == 1 and tg[0].cell == 8, str([t.cell for t in tg]))
    b._fire("battle_start", ny)
    b.round = 1
    b._fire("round_start", ny)
    check("诺雅: 英雄技光环 + 第1大回合开始各横排最前友军获[浮光回响]",
          abs(sm_a.mod_sum("dealt", 1) - 0.25) < 1e-6 and ny.flags.get("浮光回响") == 1
          and sum(u.flags.get("浮光回响", 0) for u in b.by_side["A"]) == 1,
          str([(u.cell, u.flags.get("浮光回响")) for u in b.by_side["A"]]))
    b.round = 4
    b._fire("round_start", ny)
    check("诺雅: [浮光回响]只在前3大回合开始发放", ny.flags.get("浮光回响") == 1,
          str(ny.flags.get("浮光回响")))
    b.round = 2
    b._fire("after_act", ny, {"kind": "super", "target": tg[0], "targets": tg})
    check("诺雅: 超杀后己阵获[免疫]1次（全队近似）",
          all(u.immune >= 1 for u in b.by_side["A"]))
    sm_b.soul = 5
    b._fire("after_hit", ny, {"elem": 1.5, "target": tg[0]})
    check("诺雅: 攻击克制目标后降敌阵1魂", sm_b.soul == 4, str(sm_b.soul))
    sm_a.soul = 0
    b._fire("after_act", ny, {"kind": "normal", "target": tg[0], "targets": tg})
    s0 = sm_a.soul
    ny.used["_link_turn_round"] = 2
    for _ in range(3):
        b._fire("after_act", ny, {"kind": "normal", "target": tg[0], "targets": tg})
    check("诺雅: [连携]触发的出手后己阵+2魂（每大回合至多2次）",
          s0 == 0 and sm_a.soul == 4, f"{s0} {sm_a.soul}")
    ny.flags["浮光回响"] = 1
    b.round = 3
    b._fire("after_act", ny, {"kind": "super", "target": tg[0], "targets": tg})
    check("诺雅: 超杀消耗[浮光回响]（无同名存活友军时只消耗）",
          ny.flags.get("浮光回响") == 0, str(ny.flags.get("浮光回响")))

    # 320323 眠月诺雅：与 320322 同原文/同模型
    m323 = json.load(open(os.path.join(mdir, "320323.json"), encoding="utf-8"))
    m322 = json.load(open(os.path.join(mdir, "320322.json"), encoding="utf-8"))
    check("眠月诺雅(320323): 与柿柿诺雅(320322)整段技能原文与普攻/超杀一致",
          m323["skills"] == m322["skills"]
          and sp["320323"]["normal"] == sp["320322"]["normal"]
          and sp["320323"]["super"] == sp["320322"]["super"])

    # 319495 尤列尔：英雄技条件「神攻+神盾≥5」+ 超杀后连击仅1次 + 前6回合暴击之力
    b = Battle(rules, {},
               [(0, "319495"), (1, "322332"), (2, "322095"), (3, "321943"),
                (4, "321814"), (5, "321760")],
               [(0, "320511")], max_rounds=2)
    yl = [u for u in b.units if u.sid == "319495" and u.side == "A"][0]
    b._fire("battle_start", yl)
    check("尤列尔: 英雄技 TEAM_BUFF + 己阵神攻/神盾≥5 触发全队 5 次[终暗之力]",
          abs(yl.mod_sum("dealt", 1) - 0.25) < 1e-6
          and all(u.flags.get("终暗之力") == 5 for u in b.by_side["A"]),
          str([u.flags.get("终暗之力") for u in b.by_side["A"]]))
    b._fire("after_act", yl, {"kind": "super", "target": None, "targets": []})
    b._fire("after_act", yl, {"kind": "super", "target": None, "targets": []})
    check("尤列尔: 超杀后[连击]仅触发 1 次", yl.flags.get("extra_actions") == 1,
          str(yl.flags.get("extra_actions")))
    b.round = 1
    b._fire("round_end", yl)
    b.round = 7
    b._fire("round_end", yl)
    check("尤列尔: 前 6 个完整回合结束各 +50[暴击之力]，第 7 回合不再增加",
          yl.flags.get("暴击之力") == 50, str(yl.flags.get("暴击之力")))

    # 320229 玄皇：伤害提升40%、进战格挡/免疫 flag、超杀后格挡之力限3次
    b = Battle(rules, {}, [(0, "320229")], [(0, "321760")], max_rounds=2)
    xh = [u for u in b.units if u.sid == "320229"][0]
    b._fire("battle_start", xh)
    for _ in range(4):
        b._fire("after_act", xh, {"kind": "super", "target": None, "targets": []})
    check("玄皇: 伤害提升40% + 进战800格挡之力/免疫之力 + 超杀后400格挡之力（times 3）",
          abs(xh.mod_sum("dealt", 1) - 0.4) < 1e-6
          and xh.flags.get("格挡之力") == 2000 and xh.flags.get("免疫之力") == 1,
          f"{xh.mod_sum('dealt', 1)} {xh.flags.get('格挡之力')} {xh.flags.get('免疫之力')}")

    # 320321 希望：进战[免伤]2次、超杀后吸敌阵2魂
    b = Battle(rules, {}, [(0, "320321")], [(0, "320511")], max_rounds=2)
    xw = [u for u in b.units if u.sid == "320321"][0]
    sm_b = [u for u in b.units if u.sid == "320511"][0]
    b._fire("battle_start", xw)
    sm_b.soul = 5
    b._fire("after_act", xw, {"kind": "super", "target": None, "targets": []})
    check("希望: 进战[免伤]2次 + 超杀后吸收敌阵2点通灵之魂",
          xw.immune == 2 and sm_b.soul == 3, f"{xw.immune} {sm_b.soul}")

    # 319243/320048/320659 无烬：2位100%、1纵列合计300%、不灭复生1次、逆属性不降伤
    check("无烬×3: 普攻2位100% / 超杀纵列合计300% / 1次满血复生 / 逆属性不降伤",
          all(sp[sid]["normal"] == {"label": "曜日天心", "use": "ma", "mult": 1.0, "targets": 2}
              and sp[sid]["super"]["split_total"] == 3.0 and sp[sid]["super"]["mode"] == "col"
              and sp[sid].get("no_disadvantage") is True
              and sp[sid].get("revives") == [{"pct": 1.0, "times": 1}]
              for sid in ("319243", "320048", "320659")))

    # 319148 祭司：受伤降低30%，竞技专精不生效
    b = Battle(rules, {}, [(0, "319148")], [(0, "321760")], max_rounds=2)
    js = [u for u in b.units if u.sid == "319148"][0]
    b._fire("battle_start", js)
    check("祭司: [受伤降低·30%]",
          abs(js.mod_sum("taken", 1) + 0.3) < 1e-6 and "竞技专精" in sp["319148"]["notes"])

    # 319370 伊西多：普通技后[连击]每回合限1次；前3大回合开始[免疫]1次
    b = Battle(rules, {}, [(0, "319370")], [(0, "321760")], max_rounds=2)
    yxd = [u for u in b.units if u.sid == "319370"][0]
    b._fire("after_act", yxd, {"kind": "normal", "target": None, "targets": []})
    b._fire("after_act", yxd, {"kind": "normal", "target": None, "targets": []})
    check("伊西多: 普通技后[连击]（每大回合限 1 次，不叠加）",
          yxd.flags.get("extra_actions") == 1, str(yxd.flags.get("extra_actions")))
    ok_immune = True
    for r in (1, 2, 3):
        b.round = r; yxd.immune = 0
        b._fire("round_start", yxd)
        ok_immune = ok_immune and yxd.immune == 1
    b.round = 4; yxd.immune = 0
    b._fire("round_start", yxd)
    check("伊西多: 前3大回合开始自身获[免疫]1次，第4回合不再获得",
          ok_immune and yxd.immune == 0, f"{ok_immune} {yxd.immune}")

    # 320819/320821/320822 黛安娜：周期通灵（每3回合）、神速出手回魂+2/+6、按消耗魂数分档
    b = Battle(rules, {}, [(0, "320819"), (1, "320762"), (2, "320321")],
               [(0, "320511"), (1, "321760")], max_rounds=5)
    d = [u for u in b.units if u.sid == "320819" and u.side == "A"][0]
    sm_b = [u for u in b.units if u.sid == "320511" and u.side == "B"][0]
    for u in b.units:
        tank(u)
    sm_b.soul = 10
    b._fire("after_act", d, {"kind": "normal", "target": None, "targets": []})
    check("黛安娜: 出手后降敌阵2点通灵之魂", sm_b.soul == 8, str(sm_b.soul))
    sm_b.soul = 10
    for r in (1, 2):
        b.round = r
        for x in b.by_side["A"]:
            if "神速度" in x.role:
                x.acted_round = r
        b._round_end()
    check("黛安娜: 每满3回合周期通灵；第1/2回合 2位神速出手各回6魂（含魂上限14）",
          not d.transformed and d.soul == 12, f"{d.transformed} {d.soul}")
    b.round = 3
    for x in b.by_side["A"]:
        if "神速度" in x.role:
            x.acted_round = 3
    d.heal_decay = [[0.5, 1e6, 1]]
    b._round_end()
    check("黛安娜: 第3回合集满14魂通灵→消耗全部魂+30%灵盾+立刻出手+解除疗愈衰减",
          d.transformed and d.soul == 0 and d.shield >= 0.3 * d.max_hp - 1
          and not d.heal_decay,
          f"{d.transformed} {d.soul} {d.shield} {d.heal_decay}")
    check("黛安娜: 消耗14魂触发全部三档（连携/敌阵通灵师灵力迷惑/敌阵下1位超杀封印）",
          d.used.get("_links", 0) >= 1 and sm_b.confuse >= 1
          and any(u.flags.get("超杀封印", 0) >= 1 for u in b.by_side["B"]),
          f"{d.used.get('_links')} {sm_b.confuse} {[u.flags.get('超杀封印', 0) for u in b.by_side['B']]}")

    b2 = Battle(rules, {}, [(0, "320821")], [(0, "320511")], max_rounds=4)
    d2 = [u for u in b2.units if u.sid == "320821" and u.side == "A"][0]
    sm_b2 = [u for u in b2.units if u.sid == "320511" and u.side == "B"][0]
    for u in b2.units:
        tank(u)
    d2.soul = 4
    for r in (1, 2, 3):
        b2.round = r
        b2._round_end()
    check("黛安娜(320821): 消耗4魂通灵只触发≥4档[连携]，不触发≥8/≥12档",
          d2.transformed and d2.soul == 0 and d2.used.get("_links", 0) >= 1
          and sm_b2.confuse == 0
          and all(u.flags.get("超杀封印", 0) == 0 for u in b2.by_side["B"])
          and sp["320821"]["triggers"][0]["do"][0]["delta"] == -1,
          f"{d2.transformed} {d2.soul} {sm_b2.confuse}")

    # 319144 但丁：生命/上限+100%、受伤-25%；受击回魂（神盾2/其他1）；首次出手后按消耗12魂通灵；
    #   天灾肆虐3次→己阵神盾受击给攻击者50%双攻毁灭伤害
    b = Battle(rules, {}, [(0, "319144"), (1, "322380")],
               [(0, "322332"), (1, "320762")], max_rounds=3)
    dd = [u for u in b.units if u.sid == "319144" and u.side == "A"][0]
    sh = [u for u in b.units if u.sid == "322380" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "322332" and u.side == "B"][0]
    hp0 = dd.max_hp
    b._fire("battle_start", dd)
    check("但丁: 生命值与生命上限+100%、受伤降低25%",
          abs(dd.max_hp - hp0 * 2) < 1 and abs(dd.mod_sum("taken", 1) + 0.25) < 1e-6,
          f"{dd.max_hp}/{hp0} {dd.mod_sum('taken', 1)}")
    for u in b.units:
        tank(u)
    dd.shield = 0; sh.shield = 0
    dd.soul = 0
    b._fire("ally_damaged", dd, {"defender": sh, "attacker": foe})
    s_sh = dd.soul
    b._fire("ally_damaged", dd, {"defender": dd, "attacker": foe})
    check("但丁: 己阵神盾受击 +2 魂、其他己阵精灵受击 +1 魂",
          s_sh == 2 and dd.soul == 3, f"{s_sh} {dd.soul}")
    dd.soul = 11
    b._fire("ally_damaged", dd, {"defender": dd, "attacker": foe})
    check("但丁: check_on 时机下加魂到12不立即通灵", not dd.transformed and dd.soul == 12,
          f"{dd.transformed} {dd.soul}")
    b.round = 2
    dd.heal_decay = [[0.5, 1e6, 1]]
    b._take_turn(dd)
    check("但丁: 首次出手后通灵→消耗12魂+30%灵盾+解除疗愈衰减+立刻出手",
          dd.transformed and dd.soul == 0 and not dd.heal_decay
          and dd.shield >= 0.3 * dd.max_hp + 600000 - 1,
          f"{dd.transformed} {dd.soul} {dd.shield} {dd.heal_decay}")
    check("但丁: 消耗12魂触发3档（前排受伤-60%1次 / 3次天灾肆虐 / 最低血3位60万盾）",
          any(hm[0] == "taken" and abs(hm[1] + 0.6) < 1e-6 and hm[2] == 1 for hm in dd.hit_mods)
          and dd.flags.get("天灾肆虐") == 3 and sh.shield >= 600000,
          f"{dd.hit_mods} {dd.flags.get('天灾肆虐')} {sh.shield}")
    hp0 = foe.hp
    b._fire("ally_damaged", dd, {"defender": sh, "attacker": foe})
    check("但丁: [天灾肆虐]己阵神盾受击→消耗1层令攻击者受50%双攻最大值毁灭伤害",
          dd.flags.get("天灾肆虐") == 2 and abs((hp0 - foe.hp) - 0.5 * dd.top_atk()) < 10,
          f"{dd.flags.get('天灾肆虐')} {hp0 - foe.hp} vs {0.5 * dd.top_atk()}")

    # --- 第 15 批：15 只整段建模 + 新引擎机制 ---
    batch15 = ["320510", "319314", "319313", "319278", "318877", "322426", "321297",
               "321260", "320929", "320767", "320764", "320763", "320700", "320699", "320697"]
    check("models: 第 15 批已入 models/", all(x in sp for x in batch15))
    check("models: 第 15 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch15))

    # 319314 御界次元·龙尊：第 1 回合普攻 2 次，第 2 回合超杀 3 次
    b = Battle(rules, {}, [(0, "319314")], [(0, "321760")], max_rounds=2)
    for u in b.units:
        tank(u)
    lg = [u for u in b.units if u.sid == "319314" and u.side == "A"][0]
    b.round = 1
    b._take_turn(lg)
    n1 = [l for l in b.logs if "御界次元·龙尊" in l and "→" in l and l.startswith("R1 ")]
    b.logs.clear()
    b.round = 2
    b._take_turn(lg)
    n2 = [l for l in b.logs if "御界次元·龙尊" in l and "→" in l and l.startswith("R2 ")]
    check("御界次元·龙尊: 普攻连续 2 次、超杀连续 3 次", len(n1) == 2 and len(n2) == 3,
          f"{len(n1)} {len(n2)}")

    # 龙尊[御界次元]：敌阵死亡获得[连携储备]，下一次出手后转[连携]立刻额外出手1次
    b = Battle(rules, {}, [(0, "319314")], [(4, "321760"), (5, "321760")], max_rounds=1)
    lgx = [u for u in b.units if u.sid == "319314"][0]
    foes_x = b.by_side["B"]
    for u in foes_x:
        tank(u)
    lgx.flags["龙尊权能"] = 1
    b._fire("battle_start", lgx)
    check("御界次元·龙尊: 进战带龙尊权能获得[御界次元]",
          lgx.flags.get("御界次元") == 1, str(lgx.flags))
    b._kill(foes_x[0], lgx)
    check("御界次元·龙尊: 敌阵死亡获得1层[连携储备]",
          lgx.flags.get("连携储备") == 1, str(lgx.flags))
    lgx.flags["回气储备"] = 1
    b.logs.clear()
    b._take_turn(lgx)
    hit_logs = [l for l in b.logs if "[A0]→" in l]
    check("御界次元·龙尊: 超杀3击 + 连携储备触发额外普攻2击 = 5击",
          len(hit_logs) == 5 and lgx.flags.get("连携储备", 0) == 0,
          f"hits={len(hit_logs)} flags={lgx.flags}")

    # 319278 我自不动：英雄技双职业条件、站位最前/最后贴标记、献祭转盾与连携储备
    b = Battle(rules, {},
               [(4, "319278"), (0, "321260"), (1, "320929"), (2, "319314"), (3, "321297")],
               [(4, "320511")], max_rounds=2)
    for u in b.units:
        tank(u)
    wbd = [u for u in b.units if u.sid == "319278"][0]
    sm = [u for u in b.units if u.sid == "321260"][0]
    cs = [u for u in b.units if u.sid == "320929"][0]
    lg2 = [u for u in b.units if u.sid == "319314"][0]
    le2 = [u for u in b.units if u.sid == "321297"][0]
    for u in b.by_side["A"]:
        b._fire("battle_start", u)
    check("我自不动: 神速/神攻各≥2 触发，最前 2 神速获[葬神不息]、最后 2 神攻获[命尽无常]",
          sm.flags.get("葬神不息") == 1 and cs.flags.get("葬神不息") == 1
          and lg2.flags.get("命尽无常") == 1 and le2.flags.get("命尽无常") == 1,
          f"{sm.flags} {cs.flags} {lg2.flags} {le2.flags}")
    check("我自不动: 英雄技属性效果 TEAM_BUFF",
          abs(wbd.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(wbd.mod_sum("taken", 1) + 0.2) < 1e-6)
    hp_sum = sm.hp + cs.hp
    lg2.shield = 0; le2.shield = 0
    b.round = 1
    b._fire("after_act", wbd, {"kind": "normal", "target": None, "targets": []})
    check("我自不动: 完整出手后献祭[葬神不息]转盾给[命尽无常]并给最少连携储备者+1",
          not sm.alive and not cs.alive
          and abs(lg2.shield + le2.shield - hp_sum) < 10
          and (lg2.flags.get("连携储备", 0) + le2.flags.get("连携储备", 0)) == 1
          and len(wbd.used) >= 0,
          f"盾={lg2.shield:.0f}+{le2.shield:.0f} hp={hp_sum:.0f} 储备={lg2.flags.get('连携储备')}/{le2.flags.get('连携储备')}")
    check("我自不动: 献祭前已给[葬神不息]挂了下回合生命补给 20 万",
          len(b.pending_heals_flat) == 2, str(len(b.pending_heals_flat)))

    # 引擎 next_round_heal_flat：下回合开始给带 flag 的存活友军恢复固定值
    b = Battle(rules, {}, [(4, "319278"), (0, "321260"), (1, "320929"), (2, "319314"), (3, "321297")],
               [(4, "320511")], max_rounds=2)
    for u in b.units:
        tank(u)
    wbd = [u for u in b.units if u.sid == "319278"][0]
    sm = [u for u in b.units if u.sid == "321260"][0]
    for u in b.by_side["A"]:
        b._fire("battle_start", u)
    sm.hp = 100.0
    b._do_op({"op": "next_round_heal_flat", "who": "team_flag", "flag": "葬神不息", "v": 200000},
             wbd, {}, "test_heal_flat")
    b.round = 2
    b._round_start()
    check("引擎: next_round_heal_flat 下回合开始恢复固定 20 万",
          abs(sm.hp - 200100.0) < 1, str(sm.hp))

    # 321297 静海聆潮·雷：进战按职业优先贴[决战之敌]，攻击前对带标记者获固伤提升 3000
    b = Battle(rules, {}, [(0, "321297")],
               [(0, "321260"), (1, "319314"), (2, "320511"), (3, "320764")], max_rounds=2)
    for u in b.units:
        tank(u)
    le = [u for u in b.units if u.sid == "321297" and u.side == "A"][0]
    shield_m = [u for u in b.units if u.sid == "320764" and u.side == "B"][0]
    spd_e = [u for u in b.units if u.sid == "321260" and u.side == "B"][0]
    b._fire("battle_start", le)
    check("静海聆潮·雷: 进战优先给敌阵神盾贴[决战之敌]",
          shield_m.flags.get("决战之敌") == 1 and spd_e.flags.get("决战之敌", 0) == 0,
          f"{shield_m.flags} {spd_e.flags}")
    b.round = 1
    b._fire("before_act", le, {"kind": "normal", "target": shield_m, "targets": [shield_m]})
    check("静海聆潮·雷: 攻击带[决战之敌]前获[固伤提升·3000]",
          abs(le.mod_sum("flat", 1) - 3000) < 1e-6, str(le.mod_sum("flat", 1)))

    # 320700 茜茜：有灵初王者龙炎时第 1 回合女仆助力、龙炎受击 3 次→连携+回气储备、首次超杀全阵固伤降低
    rr = {"spirits": dict(sp)}
    rr["spirits"]["320662"] = {
        "name": "[灵初]燎狮王者·龙炎", "attr": "神火", "role": "神攻",
        "stats": dict(sp["319314"]["stats"]), "normal": sp["319314"]["normal"],
        "super": sp["319314"]["super"],
    }
    b = Battle(rr, {}, [(0, "320700"), (1, "320662")], [(4, "320511")], max_rounds=2)
    xx = [u for u in b.units if u.sid == "320700"][0]
    ly = [u for u in b.units if u.sid == "320662"][0]
    foe = [u for u in b.units if u.sid == "320511"][0]
    b.round = 1
    b._fire("battle_start", xx)
    for _ in range(3):
        b._fire("ally_damaged", xx, {"defender": ly, "attacker": foe})
    check("茜茜: 龙炎累计受击 3 次获[连携]+[回气储备]",
          xx.used.get("_links") == 1 and xx.flags.get("回气储备") == 1,
          f"{xx.used.get('_links')} {xx.flags.get('回气储备')}")
    b._fire("after_act", xx, {"kind": "super", "target": None, "targets": []})
    check("茜茜: 首次超杀令己阵获[固伤降低·5000]",
          all(u.mod_sum("flat_taken", 1) == 5000 for u in b.by_side["A"]),
          str([u.mod_sum("flat_taken", 1) for u in b.by_side["A"]]))

    # 320699 女帝：500% 免疫累计回 8 魂
    b = Battle(rules, {}, [(0, "320699")], [(4, "319150")], max_rounds=2)
    nv = [u for u in b.units if u.sid == "320699"][0]
    atk_e = [u for u in b.units if u.sid == "319150"][0]
    b.round = 1
    nv.soul = 0
    nv.immune = 5
    b._consume_immune(nv, atk_e, 2.5, "测试免疫1")
    b._consume_immune(nv, atk_e, 2.5, "测试免疫2")
    check("女帝: 己阵免疫累计满 500% 回 8 点通灵之魂", nv.soul == 8, str(nv.soul))

    # --- 第 16 批：15 只整段建模（同技能组变体 + 新技能组）---
    batch16 = ["318784", "318873", "318952", "319145", "319274", "319312", "319530",
               "319554", "320024", "320049", "320052", "320417", "320419", "320424", "320478"]
    check("models: 第 16 批已入 models/", all(x in sp for x in batch16))
    check("models: 第 16 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch16))

    # 318784 矩阵帝国·暗黑：超杀后获得[连击]（额外出手 1 次）
    b = Battle(rules, {}, [(4, "318784")], [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    ah = [u for u in b.units if u.sid == "318784"][0]
    b.round = 1
    b._fire("after_act", ah, {"kind": "super", "target": None, "targets": []})
    check("矩阵帝国·暗黑: 超杀后获得 1 次额外出手", ah.flags.get("extra_actions") == 1,
          str(ah.flags.get("extra_actions")))

    # 319530/319312 次元：普攻后获得 1 次额外出手（连续出手 2 次近似）
    b = Battle(rules, {}, [(4, "319530")], [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    cy = [u for u in b.units if u.sid == "319530"][0]
    b.round = 1
    b._fire("after_act", cy, {"kind": "normal", "target": None, "targets": []})
    check("最高指令·次元: 普攻后获得额外出手 1 次", cy.flags.get("extra_actions") == 1,
          str(cy.flags.get("extra_actions")))

    # 319554 虚境幻幻·奈非利塔：进战生命×2、受伤降低 60%
    b = Battle(rules, {}, [(4, "319554")], [(4, "319150")], max_rounds=1)
    nf = [u for u in b.units if u.sid == "319554"][0]
    b._fire("battle_start", nf)
    check("虚境奈非利塔: 进战生命×2且受伤降低60%",
          abs(nf.max_hp - sp["319554"]["stats"]["life"] * 2) < 1
          and abs(nf.mod_sum("taken", 1) + 0.6) < 1e-6,
          f"{nf.max_hp} {nf.mod_sum('taken', 1)}")

    # 320024 神预天命·女帝：通灵后普攻/超杀 200%，进战[集中·全体]、12 魂通灵
    b = Battle(rules, {}, [(4, "320024")], [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    nd = [u for u in b.units if u.sid == "320024"][0]
    b._fire("battle_start", nd)
    check("神预天命·女帝: 通灵形态 200% 且进战集中/12魂",
          sp["320024"]["transformed_skills"]["normal"]["mult"] == 2.0
          and sp["320024"]["transformed_skills"]["super"]["mult"] == 2.0
          and nd.focus_until is not None and nd.soul_cfg["threshold"] == 12,
          f"{nd.focus_until} {nd.soul_cfg}")

    # 320417 终愿希望·夏因：超杀 200%（非 321260 的 400%），进战[免伤] 2 次受击
    b = Battle(rules, {}, [(4, "320417")], [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    hx = [u for u in b.units if u.sid == "320417"][0]
    b._fire("battle_start", hx)
    check("终愿希望·夏因: 超杀 200% 且进战获得 2 层免伤",
          sp["320417"]["super"]["mult"] == 2.0 and hx.immune == 2,
          f"{sp['320417']['super']['mult']} {hx.immune}")

    # 320478 终殛之初·战神：进战按职业优先贴[决战之敌]，攻击前获固伤提升 3000
    b = Battle(rules, {}, [(0, "320478")],
               [(0, "321260"), (1, "319314"), (2, "320511")], max_rounds=2)
    for u in b.units:
        tank(u)
    zs = [u for u in b.units if u.sid == "320478" and u.side == "A"][0]
    cy_e = [u for u in b.units if u.sid == "319314" and u.side == "B"][0]
    b._fire("battle_start", zs)
    check("终殛之初·战神: 进战优先给敌阵神攻贴[决战之敌]",
          cy_e.flags.get("决战之敌") == 1, str(cy_e.flags))
    b.round = 1
    b._fire("before_act", zs, {"kind": "normal", "target": cy_e, "targets": [cy_e]})
    check("终殛之初·战神: 攻击带[决战之敌]前获[固伤提升·3000]",
          abs(zs.mod_sum("flat", 1) - 3000) < 1e-6, str(zs.mod_sum("flat", 1)))

    # 320424 破晓魔王·莉莉丝：60% 灵盾、受伤降低 40%+英雄技 20%、超杀 30% 灵盾 3 次、回合结束回 2 魂
    b = Battle(rules, {}, [(0, "320424"), (1, "320024")], [(4, "319150")], max_rounds=2)
    ll = [u for u in b.units if u.sid == "320424"][0]
    nd = [u for u in b.units if u.sid == "320024"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", ll)
    base_hp = sp["320424"]["stats"]["life"] + 50000
    check("破晓魔王·莉莉丝: 进战 60% 灵盾 + 受伤降低 40%（叠加英雄技 20%）",
          abs(ll.shield - 0.6 * base_hp) < 1 and abs(ll.mod_sum("taken", 1) + 0.6) < 1e-6
          and ll.flags.get("因果魔心") == 1,
          f"{ll.shield:.0f}/{0.6 * base_hp:.0f} {ll.mod_sum('taken', 1)} {ll.flags}")
    sh0 = ll.shield
    b.round = 1
    for _ in range(4):
        b._fire("after_act", ll, {"kind": "super", "target": foe, "targets": [foe]})
    check("破晓魔王·莉莉丝: 超杀后 30% 灵盾，至多触发 3 次",
          abs(ll.shield - sh0 - 0.9 * base_hp) < 1, f"{ll.shield - sh0:.0f} vs {0.9 * base_hp:.0f}")
    nd.soul = 0
    b._fire("round_end", ll)
    check("破晓魔王·莉莉丝: [因果魔心]回合结束令己阵通灵之魂+2", nd.soul == 2, str(nd.soul))


    # --- 第 17 批：15 只整段建模（同技能组变体 + 新技能组）---
    batch17 = ["318913", "318951", "319089", "319092", "319277", "319423", "319462",
               "319464", "319497", "319553", "319555", "319557", "319558", "319563", "320023"]
    check("models: 第 17 批已入 models/", all(x in sp for x in batch17))
    check("models: 第 17 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch17))
    check("女帝模型不含技能原文未载的损失生命触发",
          all(tr.get("on") != "loss_pool_full" for sid in ("320023", "320024", "320699")
              for tr in sp[sid].get("triggers", [])))

    # 319563 薄伽丘三形态：受伤降低 30%，超杀后自身 60% 基础生命灵盾（3 次）
    b = Battle(rules, {}, [(4, "319563")], [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    bg = [u for u in b.units if u.sid == "319563"][0]
    b._fire("battle_start", bg)
    check("终骸噬神·薄伽丘: 进战受伤降低 30%", abs(bg.mod_sum("taken", 1) + 0.3) < 1e-6,
          str(bg.mod_sum("taken", 1)))
    hp0 = bg.max_hp
    for _ in range(4):
        b._fire("after_act", bg, {"kind": "super", "target": None, "targets": []})
    check("终骸噬神·薄伽丘: 超杀后 60% 灵盾至多 3 次",
          abs(bg.shield - 0.6 * hp0 * 3) < 1, f"{bg.shield:.0f} vs {0.6 * hp0 * 3:.0f}")

    # 319553 瑟柏娜三形态：固伤降低 2000；首次通灵横排首位各获固伤降低 1000
    b = Battle(rules, {}, [(0, "319553"), (3, "319464"), (6, "319462")],
               [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    sb = [u for u in b.units if u.sid == "319553"][0]
    b._fire("battle_start", sb)
    check("瑟柏娜: 进战固伤降低 2000", sb.mod_sum("flat_taken", 1) == 2000,
          str(sb.mod_sum("flat_taken", 1)))
    a_alls = [u for u in b.by_side["A"] if u.sid in ("319553", "319464", "319462")]
    base_ft = {u.uid: u.mod_sum("flat_taken", 1) for u in a_alls}
    b._fire("after_transmigrate", sb, {"consumed": 12})
    b._fire("after_transmigrate", sb, {"consumed": 12})
    check("瑟柏娜: 首次通灵横排首位各永久固伤降低 1000（不重复叠加）",
          all(u.mod_sum("flat_taken", 1) - base_ft[u.uid] == 1000 for u in a_alls)
          and sb.soul_cfg["threshold"] == 12,
          str([u.mod_sum("flat_taken", 1) - base_ft[u.uid] for u in a_alls]))

    # 319555 圣主：受伤降低 40%，超杀降敌阵 2 魂 + 自身 30% 灵盾（3 次）
    b = Battle(rules, {}, [(0, "319555")], [(0, "320023")], max_rounds=1)
    sz = [u for u in b.units if u.sid == "319555" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "320023" and u.side == "B"][0]
    tank(sz)
    b._fire("battle_start", sz)
    check("咫尺沐光·圣主: 进战受伤降低 40%", abs(sz.mod_sum("taken", 1) + 0.4) < 1e-6,
          str(sz.mod_sum("taken", 1)))
    foe.soul = 6
    hp0 = sz.max_hp
    b._fire("after_act", sz, {"kind": "super", "target": foe, "targets": [foe]})
    check("咫尺沐光·圣主: 超杀降敌阵 2 魂并获 30% 灵盾",
          foe.soul == 4 and abs(sz.shield - 0.3 * hp0) < 1,
          f"{foe.soul} {sz.shield:.0f}")
    for _ in range(3):
        b._fire("after_act", sz, {"kind": "super", "target": foe, "targets": [foe]})
    check("咫尺沐光·圣主: 超杀灵盾至多 3 次", abs(sz.shield - 0.9 * hp0) < 1,
          f"{sz.shield:.0f} vs {0.9 * hp0:.0f}")

    # 319092 希望：超杀后自身回 30% 生命（3 次）；每 4 回合结束回 30% 生命（5 次）
    b = Battle(rules, {}, [(0, "319092")], [(4, "319150")], max_rounds=1)
    xw = [u for u in b.units if u.sid == "319092"][0]
    hp0 = xw.max_hp
    xw.hp = 1.0
    for _ in range(4):
        b._fire("after_act", xw, {"kind": "super", "target": None, "targets": []})
    check("圣绽希望·夏因: 超杀后回 30% 生命至多 3 次",
          abs(xw.hp - (1.0 + 0.9 * hp0)) < 1, f"{xw.hp:.0f}")
    xw.hp = 1.0
    b.round = 3
    b._fire("round_end", xw)
    check("圣绽希望·夏因: 第 3 回合不触发四回合回血", abs(xw.hp - 1.0) < 1e-6, f"{xw.hp:.1f}")
    b.round = 4
    b._fire("round_end", xw)
    check("圣绽希望·夏因: 每 4 回合结束回 30% 生命",
          abs(xw.hp - (1.0 + 0.3 * hp0)) < 1, f"{xw.hp:.0f}")

    # 318951 炼金：进战 200 格挡之力（记录），超杀后令目标超杀封印 1 次出手
    b = Battle(rules, {}, [(0, "318951")], [(4, "319150")], max_rounds=1)
    lj = [u for u in b.units if u.sid == "318951"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", lj)
    check("夺宝之路·炼金: 进战记录 200 点格挡之力", lj.flags.get("格挡之力") == 200,
          str(lj.flags))
    b._fire("after_act", lj, {"kind": "super", "target": foe, "targets": [foe]})
    check("夺宝之路·炼金: 超杀后令目标获得超杀封印",
          foe.flags.get("超杀封印") == 1, str(foe.flags))

    # 319423 女娲：全阵五维/生命 +50000、伤害 +25%、受伤 -20%；5 草/无极触发 5 次生灵赐福；
    # 超杀后二段连击 +2 且仅 1 次；攻击神攻目标前固伤提升 800
    b = Battle(rules, {}, [(0, "319423"), (1, "319277"), (2, "318951"),
                           (3, "319553"), (4, "320764")], [(4, "319314")], max_rounds=1)
    for u in b.units:
        tank(u)
    nw = [u for u in b.units if u.sid == "319423" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "319314" and u.side == "B"][0]
    b._fire("battle_start", nw)
    check("仙女座·女娲: 英雄技全阵五维/生命+50000、伤害+25%、受伤-20%",
          abs(nw.st["pa"] - (sp["319423"]["stats"]["pa"] + 50000)) < 1
          and abs(nw.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(nw.mod_sum("taken", 1) + 0.2) < 1e-6,
          f"{nw.st['pa']} {nw.mod_sum('dealt', 1)} {nw.mod_sum('taken', 1)}")
    check("仙女座·女娲: 己阵神草/神无极≥5 触发 5 次生灵赐福标记",
          sum(u.flags.get("生灵赐福", 0) for u in b.by_side["A"]) == 5,
          str([u.flags.get("生灵赐福", 0) for u in b.by_side["A"]]))
    b.round = 1
    b._fire("before_act", nw, {"kind": "normal", "target": foe, "targets": [foe]})
    check("仙女座·女娲: 攻击神攻目标前固伤提升 800",
          abs(nw.mod_sum("flat", 1) - 800) < 1e-6, str(nw.mod_sum("flat", 1)))
    b._fire("after_act", nw, {"kind": "super", "target": foe, "targets": [foe]})
    b._fire("after_act", nw, {"kind": "super", "target": foe, "targets": [foe]})
    check("仙女座·女娲: 超杀后二段连击额外出手 2 次且仅 1 次",
          nw.flags.get("extra_actions") == 2 and sp["319423"].get("extra_action_cap") == 2,
          str(nw.flags.get("extra_actions")))

    # 320023 女帝：通灵后 200%、进战集中、12 魂、免疫累计 500% 回 8 魂
    b = Battle(rules, {}, [(0, "320023")], [(4, "319150")], max_rounds=1)
    nd = [u for u in b.units if u.sid == "320023"][0]
    b._fire("battle_start", nd)
    check("神寓天命·女帝: 通灵形态 200%、进战集中、12 魂/500% 回 8 魂",
          sp["320023"]["transformed_skills"]["normal"]["mult"] == 2.0
          and sp["320023"]["transformed_skills"]["super"]["mult"] == 2.0
          and nd.focus_until is not None
          and nd.soul_cfg["threshold"] == 12
          and nd.soul_cfg["immune_pool"] == {"threshold": 500, "soul_gain": 8},
          f"{nd.focus_until} {nd.soul_cfg}")


    # --- 第 18 批：15 只整段建模（同技能组变体 + 新技能组）---
    batch18 = ["318827", "318832", "319372", "319532", "319581", "319661",
               "319843", "319846", "320228", "320231", "320324", "320325",
               "320420", "320422", "320425"]
    check("models: 第 18 批已入 models/", all(x in sp for x in batch18))
    check("models: 第 18 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch18))
    check("灵初梦之队标签: 哆啦/炼金已标注",
          all("灵初梦之队" in (sp[x].get("tags") or [])
              for x in ("318832", "318827", "318951", "318913")))

    # 318832 哆啦：英雄技全阵+50000/+25%/-20%，受伤-30%，梦之队≥5 给最后2位幻梦成真；超杀降敌阵伤害30%
    b = Battle(rules, {}, [(0, "318832"), (1, "318792"), (2, "318831"),
                           (3, "318871"), (4, "318875")], [(6, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    dl = [u for u in b.units if u.sid == "318832"][0]
    ally0 = [u for u in b.units if u.sid == "318792"][0]
    tail1 = [u for u in b.units if u.sid == "318871"][0]
    tail2 = [u for u in b.units if u.sid == "318875"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", dl)
    check("极睿知渊·哆啦: 英雄技全阵+50000/+25%/-20%且自身受伤-30%",
          abs(dl.st["pa"] - (sp["318832"]["stats"]["pa"] + 50000)) < 1
          and abs(ally0.st["pa"] - (sp["318792"]["stats"]["pa"] + 50000)) < 1
          and abs(ally0.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(ally0.mod_sum("taken", 1) + 0.2) < 1e-6
          and abs(dl.mod_sum("taken", 1) + 0.5) < 1e-6,
          f"{dl.st['pa']} {ally0.mod_sum('dealt', 1)} {dl.mod_sum('taken', 1)}")
    check("极睿知渊·哆啦: 梦之队≥5 令站位最后2位获[幻梦成真]",
          tail1.flags.get("幻梦成真") == 1 and tail2.flags.get("幻梦成真") == 1
          and not dl.flags.get("幻梦成真"),
          str([u.flags.get("幻梦成真", 0) for u in (dl, ally0, tail1, tail2)]))
    b.round = 1
    b._fire("after_act", dl, {"kind": "super", "target": foe, "targets": [foe]})
    check("极睿知渊·哆啦: 超杀后敌阵获[伤害降低·30%]",
          abs(foe.mod_sum("dealt", 1) + 0.3) < 1e-6, str(foe.mod_sum("dealt", 1)))

    # 哆啦自身在最后 2 位 → 获集中与极睿反制；受击降敌阵 2 魂
    b = Battle(rules, {}, [(0, "318792"), (1, "318831"), (2, "318871"),
                           (3, "318875"), (4, "318832")], [(6, "320023")], max_rounds=1)
    for u in b.units:
        tank(u)
    dl = [u for u in b.units if u.sid == "318832"][0]
    sm = [u for u in b.units if u.sid == "320023"][0]
    b._fire("battle_start", dl)
    check("极睿知渊·哆啦: 自身获[幻梦成真]后得集中4回合与[极睿反制]",
          dl.flags.get("幻梦成真") == 1 and dl.flags.get("极睿反制") == 1
          and dl.focus_until is not None,
          f"{dl.flags} {dl.focus_until}")
    sm.soul = 5
    b._fire("after_damaged", dl, {"attacker": sm, "mult": 1.0})
    check("极睿知渊·哆啦: [极睿反制]受击降敌阵2魂", sm.soul == 3, str(sm.soul))

    # 319581 嬴政：进战同站位敌方获集中/疗愈衰减75%/永久受伤提升40%，攻带负面目标降1魂
    b = Battle(rules, {}, [(4, "319581")], [(4, "320023"), (0, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    yz = [u for u in b.units if u.sid == "319581"][0]
    same = [u for u in b.units if u.sid == "320023"][0]
    other = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", yz)
    check("阎罗判命·嬴政: 进战令同站位敌获集中/疗愈衰减75%/受伤提升40%",
          same.focus_until is not None and len(same.heal_decay) == 1
          and abs(same.mod_sum("taken", 1) - 0.4) < 1e-6
          and same.flags.get("受伤提升") == 1,
          f"{same.focus_until} {same.heal_decay} {same.mod_sum('taken', 1)}")
    same.soul = 5
    b._fire("after_act", yz, {"kind": "normal", "target": same, "targets": [same]})
    check("阎罗判命·嬴政: 攻击带[受伤提升]目标后降敌阵1魂", same.soul == 4, str(same.soul))
    b._fire("before_act", yz, {"kind": "super", "target": other, "targets": [other]})
    b._fire("before_act", yz, {"kind": "super", "target": other, "targets": [other]})
    check("阎罗判命·嬴政: 超杀前给无该状态目标上受伤提升/疗愈衰减（不叠加）",
          abs(other.mod_sum("taken", 1) - 0.4) < 1e-6
          and other.flags.get("受伤提升") == 1 and len(other.heal_decay) == 1,
          f"{other.mod_sum('taken', 1)} {other.heal_decay}")
    check("阎罗判命·嬴政: 超杀倍率 400%", sp["319581"]["super"]["mult"] == 4.0)

    # 319661 音织：英雄技增益、固伤降低2000、前3回合盾+400格挡、超杀2层和鸣、受击反伤
    b = Battle(rules, {}, [(0, "319661"), (1, "320425")], [(4, "319150")], max_rounds=1)
    for u in b.units:
        tank(u)
    yz = [u for u in b.units if u.sid == "319661"][0]
    ally = [u for u in b.units if u.sid == "320425"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", yz)
    check("谧夜琴音·音织: 英雄技+固伤降低2000",
          abs(yz.st["pa"] - (sp["319661"]["stats"]["pa"] + 50000)) < 1
          and abs(ally.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(yz.mod_sum("taken", 1) + 0.2) < 1e-6
          and yz.mod_sum("flat_taken", 1) == 2000,
          f"{yz.st['pa']} {yz.mod_sum('flat_taken', 1)}")
    b.round = 1
    b._fire("round_start", yz)
    hp0 = yz.max_hp
    check("谧夜琴音·音织: 前3回合开始获得30%灵盾+400格挡之力",
          abs(yz.shield - 0.3 * hp0) < 1 and yz.flags.get("格挡之力") == 400,
          f"{yz.shield:.0f} {yz.flags}")
    b._fire("after_act", yz, {"kind": "super", "target": None, "targets": []})
    check("谧夜琴音·音织: 超杀后获得2层和鸣之力", yz.flags.get("和鸣之力") == 2,
          str(yz.flags))
    ally.focus_until = 2
    hp_before = foe.hp
    b._fire("ally_damaged", yz, {"defender": ally, "attacker": foe})
    check("谧夜琴音·音织: 集中友军受击消耗1层和鸣令攻击者受50%双攻毁灭伤害",
          abs((hp_before - foe.hp) - 0.5 * yz.top_atk()) < 1
          and yz.flags.get("和鸣之力") == 1,
          f"{hp_before - foe.hp:.0f} vs {0.5 * yz.top_atk():.0f}")

    # 319846 正理：超杀打最低血2位220%、2层/4层效果、加4魂；死亡+1灵力、满4吸敌2魂；轮回止境降首次回魂
    b = Battle(rules, {}, [(0, "319846"), (1, "320023")],
               [(4, "320023"), (5, "319150"), (6, "319314")], max_rounds=1)
    for u in b.units:
        tank(u)
    zl = [u for u in b.units if u.sid == "319846"][0]
    ams = [u for u in b.units if u.sid == "320023" and u.side == "A"][0]
    sm = [u for u in b.units if u.sid == "320023" and u.side == "B"][0]
    e5 = [u for u in b.units if u.sid == "319150"][0]
    e6 = [u for u in b.units if u.sid == "319314"][0]
    b._fire("battle_start", zl)
    check("无终轮回·正理: 进战令敌阵全体获[轮回止境]",
          all(u.flags.get("轮回止境") == 1 for u in b.by_side["B"]),
          str([u.flags.get("轮回止境") for u in b.by_side["B"]]))
    sm.hp, e5.hp, e6.hp = 100.0, 200.0, 300.0
    ts = b._pick_targets(zl, sp["319846"]["super"])
    check("无终轮回·正理: 超杀选择生命值最少的2位存活精灵",
          [t.sid for t in ts] == ["320023", "319150"], str([t.sid for t in ts]))
    ams.soul = 5
    b._fire("after_act", zl, {"kind": "super", "target": e5, "targets": [e5]})
    check("无终轮回·正理: 超杀后己阵获得4点通灵之魂", ams.soul == 9, str(ams.soul))
    sm.soul = 10
    for _ in range(4):
        b._fire("ally_death", zl, {"dead": e5})
    check("无终轮回·正理: 己阵死亡累计4点轮回灵力后吸敌阵2魂并清零",
          zl.flags.get("轮回灵力", 0) == 0 and sm.soul == 8,
          f"{zl.flags.get('轮回灵力')} {sm.soul}")
    zl.flags["轮回灵力"] = 2
    b._fire("before_act", zl, {"kind": "super", "target": e6, "targets": [e6]})
    check("无终轮回·正理: 2层灵力令目标永久受伤提升20%",
          abs(e6.mod_sum("taken", 1) - 0.2) < 1e-6 and e6.flags.get("受伤提升") == 1,
          str(e6.mod_sum("taken", 1)))
    zl.flags["轮回灵力"] = 4
    b._fire("before_act", zl, {"kind": "super", "target": e6, "targets": [e6]})
    check("无终轮回·正理: 4层灵力令目标获得疗愈衰减45%",
          len(e6.heal_decay) == 1 and abs(e6.heal_decay[0][0] - 0.45) < 1e-6,
          str(e6.heal_decay))

    b2 = Battle(rules, {}, [(0, "319846")], [(4, "320023"), (5, "319150")], max_rounds=1)
    zl2 = [u for u in b2.units if u.sid == "319846"][0]
    sm2 = [u for u in b2.units if u.sid == "320023"][0]
    victim = [u for u in b2.units if u.sid == "319150"][0]
    b2._fire("battle_start", zl2)
    sm2.soul = 0
    victim.revives = []
    b2._kill(victim, zl2)
    check("无终轮回·正理: [轮回止境]令首次死亡回魂 2→0 并消耗",
          sm2.soul == 0 and victim.flags.get("轮回止境", 0) == 0,
          f"{sm2.soul} {victim.flags.get('轮回止境')}")

    # 320231 帝皇侠：受伤-30%、极光盾前3回合600格挡、超杀500%并给自身/三组属性下位友军天道封魔；
    # 自身神光天道封魔→攻击降至100%+4倍双攻毁灭伤害
    b = Battle(rules, {}, [(0, "320231"), (1, "319314"), (2, "319553"),
                           (3, "320422")], [(4, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    dh = [u for u in b.units if u.sid == "320231" and u.side == "A"][0]
    a1 = [u for u in b.units if u.sid == "319314" and u.side == "A"][0]
    a2 = [u for u in b.units if u.sid == "319553" and u.side == "A"][0]
    a3 = [u for u in b.units if u.sid == "320422" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "319150" and u.side == "B"][0]
    b._fire("battle_start", dh)
    check("铠甲勇士·帝皇侠: 进战受伤降低30%并获得极光盾/免疫之力",
          abs(dh.mod_sum("taken", 1) + 0.3) < 1e-6
          and dh.flags.get("极光盾") == 1 and dh.flags.get("免疫之力") == 1,
          f"{dh.mod_sum('taken', 1)} {dh.flags}")
    b.round = 1
    b._fire("round_start", dh)
    check("铠甲勇士·帝皇侠: 前3大回合开始获得600点格挡之力",
          dh.flags.get("格挡之力") == 600, str(dh.flags))
    b.round = 4
    b._fire("round_start", dh)
    check("铠甲勇士·帝皇侠: 第4大回合起不再获得格挡之力",
          dh.flags.get("格挡之力") == 600, str(dh.flags))
    b.round = 2
    b._fire("before_act", dh, {"kind": "super", "target": foe, "targets": [foe]})
    check("铠甲勇士·帝皇侠: 超杀前自身与三组属性下位友军获[天道封魔]",
          dh.flags.get("天道封魔") == 1 and a1.flags.get("天道封魔") == 1
          and a2.flags.get("天道封魔") == 1 and a3.flags.get("天道封魔") == 1,
          str([dh.flags.get("天道封魔"), a1.flags.get("天道封魔"),
               a2.flags.get("天道封魔"), a3.flags.get("天道封魔")]))

    b = Battle(rules, {}, [(0, "320231")], [(4, "319150"), (5, "320023")], max_rounds=2)
    for u in b.units:
        tank(u)
    dh = [u for u in b.units if u.sid == "320231"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    sm = [u for u in b.units if u.sid == "320023"][0]
    b.round = 2
    hp_before = foe.hp
    b._take_turn(dh)
    loss = hp_before - foe.hp
    check("铠甲勇士·帝皇侠: 自身[天道封魔]令500%超杀降至100%+4倍双攻毁灭伤害",
          dh.flags.get("天道封魔", 0) == 0 and loss > 4 * dh.top_atk(),
          f"{loss:.0f} vs {4 * dh.top_atk():.0f}")
    b._fire("battle_start", dh)
    sm.soul = 10
    for _ in range(4):
        b._fire("immune_triggered", dh, {"attacker": sm, "mult": 1.0})
    check("铠甲勇士·帝皇侠: 极光盾触发免疫每回合至多3次降敌阵2魂",
          sm.soul == 4, str(sm.soul))

    # 320422 无限未来：受伤-30%、12魂、未通灵回合结束+5魂；通灵后第二动增伤100%、每回合一次疗愈衰减120%、降敌2魂
    b = Battle(rules, {}, [(0, "320422")], [(4, "320023"), (5, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    wl = [u for u in b.units if u.sid == "320422"][0]
    sm = [u for u in b.units if u.sid == "320023"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", wl)
    check("挚爱永恒·无限未来: 受伤减少30%、通灵前后100%/200%、12魂",
          abs(wl.mod_sum("taken", 1) + 0.3) < 1e-6
          and sp["320422"]["normal"]["mult"] == 1.0
          and sp["320422"]["transformed_skills"]["super"]["mult"] == 2.0
          and wl.soul_cfg["threshold"] == 12,
          f"{wl.mod_sum('taken', 1)} {wl.soul_cfg}")
    b.round = 1
    wl.soul = 0
    b._fire("round_end", wl)
    check("挚爱永恒·无限未来: 未通灵完整回合结束获5点通灵之魂", wl.soul == 5, str(wl.soul))
    wl.transformed = True
    b._fire("round_end", wl)
    check("挚爱永恒·无限未来: 通灵后不再触发回合结束+5魂", wl.soul == 5, str(wl.soul))
    wl.used["_acts:1"] = 1
    b._fire("before_act", wl, {"kind": "normal", "target": foe, "targets": [foe]})
    check("挚爱永恒·无限未来: 本回合第2次出手起增伤100%且每回合疗愈衰减120%一次",
          abs(wl.mod_sum("dealt", 1) - 1.0) < 1e-6
          and len(foe.heal_decay) == 1
          and abs(foe.heal_decay[0][0] - 1.2) < 1e-6,
          f"{wl.mod_sum('dealt', 1)} {foe.heal_decay}")
    b._fire("before_act", wl, {"kind": "normal", "target": foe, "targets": [foe]})
    check("挚爱永恒·无限未来: 疗愈衰减每大回合仅1次",
          len(foe.heal_decay) == 1, str(foe.heal_decay))
    sm.soul = 5
    b._fire("after_act", wl, {"kind": "normal", "target": foe, "targets": [foe]})
    check("挚爱永恒·无限未来: 通灵后出手降低敌阵2魂", sm.soul == 3, str(sm.soul))

    # 320325 星航无限未来：通灵后出手获得2魂并降敌阵4魂
    b = Battle(rules, {}, [(0, "320325")], [(4, "320023"), (5, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    wl = [u for u in b.units if u.sid == "320325"][0]
    sm = [u for u in b.units if u.sid == "320023"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    wl.transformed = True
    wl.soul = 0
    sm.soul = 6
    b._fire("after_act", wl, {"kind": "normal", "target": foe, "targets": [foe]})
    check("星航·无限未来: 通灵后出手获2魂并降敌阵4魂",
          wl.soul == 2 and sm.soul == 2 and wl.soul_cfg["threshold"] == 12,
          f"{wl.soul} {sm.soul}")

    # 320425 青云：前2次出手给目标受伤提升40%+疗愈衰减45%；超杀后隐身3次×6回合；克制目标降1魂
    b = Battle(rules, {}, [(0, "320425")], [(4, "320023"), (5, "319150"), (6, "319314")], max_rounds=2)
    for u in b.units:
        tank(u)
    qy = [u for u in b.units if u.sid == "320425"][0]
    sm = [u for u in b.units if u.sid == "320023"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    foe2 = [u for u in b.units if u.sid == "319314"][0]
    b.round = 1
    b._fire("before_act", qy, {"kind": "normal", "target": foe, "targets": [foe]})
    check("壮志承运·青云: 本回合第1次出手给目标受伤提升40%+疗愈衰减45%",
          abs(foe.mod_sum("taken", 1) - 0.4) < 1e-6
          and foe.flags.get("受伤提升") == 1 and len(foe.heal_decay) == 1,
          f"{foe.mod_sum('taken', 1)} {foe.flags} {foe.heal_decay}")
    b._fire("before_act", qy, {"kind": "normal", "target": foe, "targets": [foe]})
    check("壮志承运·青云: 受伤提升标记不重复叠加",
          abs(foe.mod_sum("taken", 1) - 0.4) < 1e-6,
          str(foe.mod_sum("taken", 1)))
    qy.used["_acts:1"] = 2
    b._fire("before_act", qy, {"kind": "normal", "target": foe2, "targets": [foe2]})
    check("壮志承运·青云: 本回合第3次出手不再附加受伤提升/疗愈衰减",
          foe2.mod_sum("taken", 1) == 0 and len(foe2.heal_decay) == 0,
          f"{foe2.mod_sum('taken', 1)} {foe2.heal_decay}")
    for r in (1, 2, 3, 4):
        b.round = r
        b._fire("after_act", qy, {"kind": "super", "target": foe, "targets": [foe]})
    check("壮志承运·青云: 超杀后隐身6回合至多3次",
          qy.stealth_until == 3 + 6, str(qy.stealth_until))
    sm.soul = 5
    b._fire("after_hit", qy, {"target": foe, "elem": 1.5, "kind": "normal", "skill": {}})
    check("壮志承运·青云: 攻击克制目标后降敌阵1魂", sm.soul == 4, str(sm.soul))

    # 引擎: 本回合出手次数在 _take_turn 中累计（首动 0，额外行动 1）
    b = Battle(rules, {}, [(0, "320425")], [(4, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    qy = [u for u in b.units if u.sid == "320425"][0]
    b.round = 1
    qy.flags["extra_actions"] = 1
    b._take_turn(qy)
    check("引擎: 每大回合出手次数随完整行动/额外行动累计",
          qy.used.get("_acts:1") == 2, str(qy.used.get("_acts:1")))


    # --- 第 19 批：15 只整段建模（尼莫妮/法纳斯/修尔/无敌/昆仑/弥梦离/黄金）---
    batch19 = ["318954", "318955", "319011", "319884", "319885", "319966",
               "319928", "319992", "319697", "319698", "319245", "319246",
               "319968", "320227", "318786"]
    check("models: 第 19 批已入 models/", all(x in sp for x in batch19))
    check("models: 第 19 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch19))

    # 318954 尼莫妮：周期 3 回合通灵；完整回合结束时神平衡增/减伤 buff 回魂；分档 4/8/12
    b = Battle(rules, {}, [(0, "318954"), (1, "319150"), (2, "320229")],
               [(4, "320023")], max_rounds=4)
    for u in b.units:
        tank(u)
    nm = [u for u in b.units if u.sid == "318954"][0]
    bal1 = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    bal2 = [u for u in b.units if u.sid == "320229"][0]
    check("影帆破浪·尼莫妮: 神平衡职业/周期3/14魂配置",
          bal1.role == "神平衡" and nm.soul_cfg["periodic_rounds"] == 3
          and nm.soul_cfg["soul_cap"] == 14,
          f"{bal1.role} {nm.soul_cfg}")
    bal1.mods.append(("dealt", 0.25, None))
    bal2.mods.append(("dealt", 0.25, None))
    bal2.mods.append(("taken", -0.2, None))
    bal1.acted_round = 1
    bal2.acted_round = 1
    b.round = 1
    b._round_end()
    check("影帆破浪·尼莫妮: 神平衡出手且有增/减伤 buff 时完整回合结束回魂（1+2=3）",
          nm.soul == 3, str(nm.soul))
    b.round = 2
    b._round_end()
    check("影帆破浪·尼莫妮: 无神平衡在本完整回合出手则不再回魂",
          nm.soul == 3, str(nm.soul))
    b._fire("after_transmigrate", nm, {"consumed": 10})
    check("影帆破浪·尼莫妮: 通灵消耗≥4获[连击]、≥8获[纵列强击]",
          nm.flags.get("extra_actions") == 1 and nm.flags.get("纵列强击") == 1,
          str(nm.flags))
    am1 = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    am2 = [u for u in b.units if u.sid == "320229"][0]
    am1.hp = 1000.0
    am2.hp = 2000.0
    b._fire("after_transmigrate", nm, {"consumed": 12})
    heals = [u.hp for u in (am1, am2)]
    check("影帆破浪·尼莫妮: 通灵消耗≥12令生命最低2位存活友军回自身30%生命上限",
          abs(am1.hp - (1000.0 + 0.3 * nm.max_hp)) < 1
          and abs(am2.hp - (2000.0 + 0.3 * nm.max_hp)) < 1,
          str(heals))

    # 尼莫妮周期通灵 + 纵列强击引擎行为
    b = Battle(rules, {}, [(0, "318954")], [(0, "319150"), (3, "319314")], max_rounds=4)
    for u in b.units:
        tank(u)
    nm = [u for u in b.units if u.sid == "318954"][0]
    nm.soul = 10
    b.round = 3
    b._round_end()
    check("影帆破浪·尼莫妮: 第3个大回合结束按周期通灵并获30%灵盾",
          nm.transformed and nm.soul == 0
          and abs(nm.shield - 0.3 * nm.max_hp) < 1,
          f"{nm.transformed} {nm.soul} {nm.shield}")

    b = Battle(rules, {}, [(0, "318954")], [(0, "319150"), (3, "319314")], max_rounds=4)
    for u in b.units:
        tank(u)
    nm = [u for u in b.units if u.sid == "318954"][0]
    e0 = [u for u in b.units if u.sid == "319150"][0]
    e3 = [u for u in b.units if u.sid == "319314"][0]
    nm.flags["纵列强击"] = 1
    b.round = 2
    h0, h3 = e0.hp, e3.hp
    b._take_turn(nm)
    check("引擎: [纵列强击]下一次出手打同纵列合计300%（两位各150%）",
          e0.hp < h0 and e3.hp < h3 and nm.flags.get("纵列强击", 0) == 0,
          f"{h0 - e0.hp:.0f} {h3 - e3.hp:.0f} flag={nm.flags.get('纵列强击', 0)}")

    # 319884/319885/319966 法纳斯：未通灵100%，通灵200%；进战战略闪避；通灵后连携站位最后友军
    b = Battle(rules, {}, [(0, "319884"), (8, "319150")], [(4, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    fn = [u for u in b.units if u.sid == "319884"][0]
    ally = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    b._fire("battle_start", fn)
    check("泯灭无生·法纳斯: 进战获得[战略闪避]标记且未通灵/通灵技能倍率100%/200%",
          fn.flags.get("战略闪避") == 1
          and sp["319884"]["normal"]["mult"] == 1.0
          and sp["319884"]["transformed_skills"]["normal"]["mult"] == 2.0
          and sp["319885"]["transformed_skills"]["super"]["mult"] == 2.0,
          str(fn.flags))
    b._fire("after_transmigrate", fn, {"consumed": 12})
    check("泯灭无生·法纳斯: 通灵后令站位最后1位存活友军获得[连携]",
          ally.used.get("_links") == 1 and b.link_gained["A"] == 1,
          f"{ally.used.get('_links')} {b.link_gained['A']}")

    # 319928 修尔：英雄技全阵增益+元素活化神暗+10%/-10%；≥5神暗/神无极前3回合给血月君临；超杀后闪避预备转激活
    b = Battle(rules, {}, [(0, "319928"), (1, "319150"), (2, "319884"), (3, "319968"), (4, "319966"), (5, "319992")],
               [(4, "319150")], max_rounds=4)
    for u in b.units:
        tank(u)
    xiu = [u for u in b.units if u.sid == "319928"][0]
    ally = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "319150" and u.side == "B"][0]
    b._fire("battle_start", xiu)
    check("夜影狼主·修尔: 英雄技全阵+50000/+25%/-20%，神暗元素活化+10%/-10%",
          abs(ally.st["pa"] - (sp["319150"]["stats"]["pa"] + 50000)) < 1
          and abs(xiu.mod_sum("dealt", 1) - 0.35) < 1e-6
          and abs(xiu.mod_sum("taken", 1) + 0.3) < 1e-6,
          f"{ally.st['pa']} {xiu.mod_sum('dealt', 1)} {xiu.mod_sum('taken', 1)}")
    b.round = 1
    b._fire("round_start", xiu)
    check("夜影狼主·修尔: 神暗/神无极≥5 前3大回合开始全阵获2次血月君临",
          xiu.flags.get("血月君临") == 2 and ally.flags.get("血月君临") == 2,
          f"{xiu.flags.get('血月君临')} {ally.flags.get('血月君临')}")
    b.round = 4
    b._fire("round_start", xiu)
    check("夜影狼主·修尔: 第4大回合起不再获得血月君临",
          xiu.flags.get("血月君临") == 2, str(xiu.flags.get("血月君临")))
    b.round = 2
    b._fire("after_act", xiu, {"kind": "super", "target": foe, "targets": [foe]})
    b.round = 3
    b._fire("round_start", xiu)
    check("夜影狼主·修尔: 超杀后预备战略闪避，下1大回合开始转为激活",
          xiu.flags.get("战略闪避预备", 0) == 0
          and xiu.flags.get("战略闪避激活", 0) == 2,
          f"{xiu.flags.get('战略闪避预备', 0)} {xiu.flags.get('战略闪避激活', 0)}")

    # 319992 修尔：超杀前给目标同横排生命上限最低者疗愈衰减60%；超杀后3回合每回合给全阵400闪避灵力
    b = Battle(rules, {}, [(0, "319992"), (1, "319150")],
               [(0, "319314"), (1, "319150"), (2, "320229")], max_rounds=3)
    for u in b.units:
        tank(u)
    xiu = [u for u in b.units if u.sid == "319992"][0]
    ally = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    e0 = [u for u in b.units if u.sid == "319314"][0]
    e1 = [u for u in b.units if u.sid == "319150" and u.side == "B"][0]
    e2 = [u for u in b.units if u.sid == "320229"][0]
    e1.st["life"] = 1.0e6
    e1.hp = 1.0e6
    b._fire("before_act", xiu, {"kind": "super", "target": e0, "targets": [e0]})
    check("弑灭魔神·修尔: 超杀前令目标同横排生命上限最低者获疗愈衰减60%",
          len(e1.heal_decay) == 1 and abs(e1.heal_decay[0][0] - 0.6) < 1e-6
          and len(e0.heal_decay) == 0 and len(e2.heal_decay) == 0,
          f"{e1.heal_decay} {e0.heal_decay}")
    b._fire("after_act", xiu, {"kind": "super", "target": e0, "targets": [e0]})
    for _ in range(3):
        b._fire("round_end", xiu)
    check("弑灭魔神·修尔: 超杀后3个完整回合结束每回合全阵获400闪避灵力",
          xiu.flags.get("闪避灵力补给", 0) == 0
          and xiu.flags.get("闪避灵力") == 1200 and ally.flags.get("闪避灵力") == 1200,
          f"{xiu.flags.get('闪避灵力补给', 0)} {xiu.flags.get('闪避灵力')} {ally.flags.get('闪避灵力')}")

    # 319697/319698 无敌：12魂按出手目标数回魂；超级目标4位合计600%；攻击逆克制不减伤；分支无敌之力
    check("无上鏖锋/绝武·无敌: 超杀4位合计600%且逆克制伤害不减少",
          sp["319697"]["super"]["split_total"] == 6.0
          and sp["319697"]["super"]["targets"] == 4
          and sp["319697"].get("no_disadvantage") is True
          and sp["319698"].get("no_disadvantage") is True,
          str(sp["319697"]["super"]))
    b = Battle(rules, {}, [(0, "319697")],
               [(0, "319150"), (1, "319314"), (2, "319150"), (3, "319314"), (4, "319150")],
               max_rounds=2)
    for u in b.units:
        tank(u)
    wu = [u for u in b.units if u.sid == "319697"][0]
    b.round = 1
    b._take_turn(wu)
    check("无上鏖锋·无敌: 己阵出手目标数1 → 通灵之魂+1",
          wu.soul == 1, str(wu.soul))
    wu.soul = 0
    b.round = 2
    b._take_turn(wu)
    check("无上鏖锋·无敌: 超杀4目标（敌阵5位）→ 4+2=6魂，未全打不加2",
          wu.soul == 6, str(wu.soul))

    b = Battle(rules, {}, [(0, "319698")], [(0, "319150"), (1, "319314"), (2, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    wu = [u for u in b.units if u.sid == "319698"][0]
    b.round = 1
    b._fire("round_start", wu)
    check("无上绝武·无敌: 大回合开始获得2点无敌之力", wu.flags.get("无敌之力") == 2,
          str(wu.flags.get("无敌之力")))
    b._fire("before_act", wu, {"kind": "normal", "target": None, "targets": []})
    check("无上绝武·无敌: 无敌之力分支（无死亡）消耗1点获广域打击2+400暴击之力",
          wu.flags.get("无敌之力") == 1 and wu.flags.get("wide_strike") == 2
          and wu.flags.get("暴击之力") == 450,
          f"{wu.flags}")
    wu.flags["wide_strike"] = 2
    tg = b._pick_targets(wu, sp["319698"]["normal"])
    check("引擎: [广域打击·2]令本次出手目标数+2",
          len(tg) == 3, str(len(tg)))
    b.units[1].alive = False  # 敌阵有死亡精灵
    b.round = 2
    b._fire("round_start", wu)
    wu.flags["wide_strike"] = 0
    b._fire("before_act", wu, {"kind": "normal", "target": None, "targets": []})
    check("无上绝武·无敌: 敌阵有死亡精灵时改获暴伤提升40%与400暴击之力",
          wu.flags.get("无敌之力") == 2 and wu.flags.get("暴伤提升·40%") == 1
          and wu.flags.get("wide_strike", 0) == 0,
          str(wu.flags))

    # 319245/319246 昆仑：14? 12魂按完整回合全阵合计出手次数回魂；昆仑之力连携；超杀二段连击+15%毁灭伤害
    check("创迹清玄/创界神玄·昆仑: 12魂与二段连击额外行动上限2",
          sp["319245"]["soul"]["threshold"] == 12
          and sp["319245"]["soul"]["round_end_team_actions"]["tiers"] == [0, 0, 2, 5, 8, 12]
          and sp["319245"].get("extra_action_cap") == 2,
          str(sp["319245"].get("soul")))
    b = Battle(rules, {}, [(0, "319245"), (1, "319314")], [(0, "320023"), (1, "319150"), (2, "319314")], max_rounds=2)
    for u in b.units:
        tank(u)
    kl = [u for u in b.units if u.sid == "319245"][0]
    b.round = 1
    b._fire("round_start", kl)
    check("创迹清玄·昆仑: 大回合开始获得2点昆仑之力", kl.flags.get("昆仑之力") == 2,
          str(kl.flags.get("昆仑之力")))
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("before_act", kl, {"kind": "normal", "target": foe, "targets": [foe]})
    check("创迹清玄·昆仑: 己阵存活少于敌阵时消耗1点昆仑之力获1次连携（每回合1次）",
          kl.flags.get("昆仑之力") == 1 and kl.used.get("_links") == 1
          and b.link_gained["A"] == 1,
          f"{kl.flags.get('昆仑之力')} {kl.used.get('_links')}")
    b._fire("before_act", kl, {"kind": "normal", "target": foe, "targets": [foe]})
    check("创迹清玄·昆仑: 昆仑之力连携每完整回合仅触发1次",
          kl.flags.get("昆仑之力") == 1, str(kl.flags.get("昆仑之力")))
    b._fire("after_act", kl, {"kind": "super", "target": foe, "targets": [foe]})
    hp_before = foe.hp
    b._fire("after_act", kl, {"kind": "super", "target": foe, "targets": [foe]})
    check("创迹清玄·昆仑: 超杀后获二段连击（extra_actions +2，每回合1次）且攻击后15%毁灭伤害",
          kl.flags.get("extra_actions") == 2 and
          abs((hp_before - foe.hp) - 0.15 * kl.top_atk()) < 1,
          f"{kl.flags.get('extra_actions')} {hp_before - foe.hp:.0f} vs {0.15 * kl.top_atk():.0f}")

    # 昆仑通灵技按完整回合全阵合计出手次数回魂：4 次 = 8 魂；5 次 = 12 魂并通灵
    b = Battle(rules, {}, [(0, "319245")], [(0, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    kl = [u for u in b.units if u.sid == "319245"][0]
    kl.used["_acts:1"] = 4
    b.round = 1
    b._round_end()
    check("创迹清玄·昆仑: 完整回合全阵合计出手4次 → 通灵之魂+8",
          kl.soul == 8, str(kl.soul))
    b = Battle(rules, {}, [(0, "319245")], [(0, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    kl = [u for u in b.units if u.sid == "319245"][0]
    kl.used["_acts:1"] = 5
    b.round = 1
    b._round_end()
    check("创迹清玄·昆仑: 完整回合全阵合计出手5次 → 12魂触发通灵",
          kl.transformed and kl.soul == 0, f"{kl.transformed} {kl.soul}")

    b = Battle(rules, {}, [(0, "319246")], [(0, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    kl = [u for u in b.units if u.sid == "319246"][0]
    b.round = 1
    b._fire("round_start", kl)
    b.round = 2
    b._fire("round_start", kl)
    check("创界神玄·昆仑: 第1回合昆仑之力+2，第2回合起每回合+1",
          kl.flags.get("昆仑之力") == 3, str(kl.flags.get("昆仑之力")))

    # 319968/320227 弥梦离：普攻200%/超杀600%；超杀后降敌阵2魂；战略闪避激活时超杀前400暴击之力（只记flag）
    b = Battle(rules, {}, [(0, "319968")], [(4, "320023"), (5, "319150")], max_rounds=2)
    for u in b.units:
        tank(u)
    mm = [u for u in b.units if u.sid == "319968"][0]
    sm = [u for u in b.units if u.sid == "320023"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    check("幽忆凝愁·弥梦离: 普攻/超杀倍率200%/600%且两形态同模型",
          sp["319968"]["normal"]["mult"] == 2.0 and sp["319968"]["super"]["mult"] == 6.0
          and sp["320227"]["normal"]["mult"] == 2.0 and sp["320227"]["super"]["mult"] == 6.0)
    b._fire("battle_start", mm)
    mm.flags["战略闪避激活"] = 1
    b._fire("before_act", mm, {"kind": "super", "target": foe, "targets": [foe]})
    check("幽忆凝愁·弥梦离: 战略闪避激活时超杀前获400暴击之力（flag 记录）",
          mm.flags.get("暴击之力") == 400, str(mm.flags.get("暴击之力")))
    sm.soul = 5
    b._fire("after_act", mm, {"kind": "super", "target": foe, "targets": [foe]})
    check("幽忆凝愁·弥梦离: 超杀后降低敌阵2点通灵之魂", sm.soul == 3, str(sm.soul))

    # 318786 黄金：超级英雄技全属性+25000/生命+50000/+25%/-20%；受伤-45%；超杀后下1位神攻神攻获连携(3次)
    b = Battle(rules, {}, [(0, "318786"), (1, "319314")], [(4, "319150")], max_rounds=2)
    hj = [u for u in b.units if u.sid == "318786"][0]
    ag = [u for u in b.units if u.sid == "319314"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", hj)
    check("灼灼此夜·黄金: 英雄技全属性+25000/生命+50000/+25%/-20%，自身受伤-45%",
          abs(ag.st["pa"] - (sp["319314"]["stats"]["pa"] + 25000)) < 1
          and abs(ag.st["speed"] - (sp["319314"]["stats"]["speed"] + 25000)) < 1
          and abs(hj.st["life"] - (sp["318786"]["stats"]["life"] + 50000)) < 1
          and abs(ag.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(hj.mod_sum("taken", 1) + 0.65) < 1e-6,
          f"{ag.st['pa']} {hj.mod_sum('taken', 1)}")
    check("灼灼此夜·黄金: 下1位神攻角色存在", "神攻" in ag.role, ag.role)
    b.round = 2
    for _ in range(4):
        b._fire("after_act", hj, {"kind": "super", "target": foe, "targets": [foe]})
    check("灼灼此夜·黄金: 超杀后给下1位神攻连携，至多触发3次",
          ag.used.get("_links") == 3, str(ag.used.get("_links")))


    # --- 第 20 批：11 只整段建模（龙炎/圣皇/以撒/L女士/伊丽莎白/月影王/洛萨/国王/元皇/瑟柏娜/龙炎）---
    batch20 = ["320662", "320508", "320134", "320050", "319991", "319927",
               "319926", "319883", "319809", "319463", "319091"]
    check("models: 第 20 批已入 models/", all(x in sp for x in batch20))
    check("models: 第 20 批都有 normal/super",
          all(sp[x].get("normal") and sp[x].get("super") for x in batch20))

    # 319696 澄辉龙魂·光明王：2位100%/4位220%超魔攻；英雄技；超杀前广域打击+1
    check("models: 澄辉龙魂·光明王已入 models/ 且有 normal/super/notes",
          "319696" in sp and sp["319696"].get("normal") and sp["319696"].get("super") and sp["319696"].get("notes"))
    b = Battle(rules, {}, [(0, "319696"), (1, "319150")],
               [(0, "319150"), (1, "319314"), (2, "320023"), (3, "320229"), (4, "319557")], max_rounds=2)
    gm = [u for u in b.units if u.sid == "319696"][0]
    ally = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    for u in b.units:
        if u.side == "B":
            tank(u)
    b._fire("battle_start", gm)
    check("澄辉龙魂·光明王: 英雄技全阵五维生命+50000/伤害+25%/受伤-20%，超魔攻2位100%/4位220%",
          abs(ally.st["ma"] - (sp["319150"]["stats"]["ma"] + 50000)) < 1
          and abs(ally.st["life"] - (sp["319150"]["stats"]["life"] + 50000)) < 1
          and abs(ally.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(ally.mod_sum("taken", 1) + 0.2) < 1e-6
          and sp["319696"]["normal"]["use"] == "ma" and sp["319696"]["normal"]["targets"] == 2
          and sp["319696"]["normal"]["mult"] == 1.0
          and sp["319696"]["super"]["use"] == "ma" and sp["319696"]["super"]["targets"] == 4
          and abs(sp["319696"]["super"]["mult"] - 2.2) < 1e-6,
          f"{ally.st['ma']} {ally.mod_sum('dealt', 1)} {ally.mod_sum('taken', 1)}")
    b._fire("before_act", gm, {"kind": "super", "target": None, "targets": []})
    tg = b._pick_targets(gm, sp["319696"]["super"])
    check("澄辉龙魂·光明王: 超杀出手前获[广域打击·1]使攻击目标数+1（4+1=5）",
          gm.flags.get("wide_strike") == 1 and len(tg) == 5,
          f"wide={gm.flags.get('wide_strike')} targets={len(tg)}")
    gm.flags["wide_strike"] = 0

    # 320662 燎狮王者·龙炎：生命+60%、受伤-30%+英雄技；超杀灵力枷锁；神火/神无极≥5 时敌阵累计3次无法行动触发集中/减伤/回血
    line = [(0, "320662"), (1, "319091"), (2, "318788"), (3, "320422"), (4, "319557")]
    b = Battle(rules, {}, line, [(4, "319150")], max_rounds=2)
    ly = [u for u in b.units if u.sid == "320662"][0]
    ally = [u for u in b.units if u.sid == "319091"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    tank(foe)
    b._fire("battle_start", ly)
    base_life = sp["320662"]["stats"]["life"]
    check("燎狮王者·龙炎: 进战生命/上限+60%、受伤-30%，英雄技全阵+50000/+25%/-20%",
          abs(ly.st["life"] - (base_life * 1.6 + 50000)) < 1
          and abs(ly.mod_sum("taken", 1) + 0.5) < 1e-6
          and abs(ally.st["pa"] - (sp["319091"]["stats"]["pa"] + 50000)) < 1
          and abs(ally.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(ally.mod_sum("taken", 1) + 0.2) < 1e-6,
          f"{ly.st['life']} {ly.mod_sum('taken', 1)} {ally.st['pa']}")
    for _ in range(3):
        b._fire("after_act", ly, {"kind": "super", "target": foe, "targets": [foe]})
    check("燎狮王者·龙炎: 超杀给目标灵力枷锁（无法行动1次），3次后触发集中/受伤-30%/回基础生命",
          foe.stun == 3 and ly.flags.get("灵力枷锁计数") == 0
          and ly.focus_until is not None and ly.focus_src is None
          and abs(ly.mod_sum("taken", 1) + 0.8) < 1e-6,
          f"{foe.stun} {ly.flags.get('灵力枷锁计数')} {ly.focus_until} {ly.mod_sum('taken', 1)}")

    # 320508 真言冠冕·圣皇：2目标100%/200%，隐身1大回合，超杀后连击每回合1次
    b = Battle(rules, {}, [(0, "320508"), (1, "319150")], [(4, "319314")], max_rounds=2)
    sh = [u for u in b.units if u.sid == "320508"][0]
    ally = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "319314"][0]
    b._fire("battle_start", sh)
    b.round = 1
    vis1 = [u.sid for u in b._visible_foes(foe)]
    b.round = 2
    vis2 = [u.sid for u in b._visible_foes(foe)]
    check("真言冠冕·圣皇: 普通/超杀2位100%/200%，进战隐身1大回合（有非隐身友军时生效）",
          sp["320508"]["normal"]["targets"] == 2 and sp["320508"]["normal"]["mult"] == 1.0
          and sp["320508"]["super"]["targets"] == 2 and sp["320508"]["super"]["mult"] == 2.0
          and "320508" not in vis1 and "319150" in vis1 and "320508" in vis2,
          f"{vis1} {vis2}")
    b.round = 2
    b._fire("after_act", sh, {"kind": "super", "target": foe, "targets": [foe]})
    b._fire("after_act", sh, {"kind": "super", "target": foe, "targets": [foe]})
    check("真言冠冕·圣皇: 超杀后连击额外出手+1，每个大回合至多叠加1次",
          sh.flags.get("extra_actions") == 1, str(sh.flags.get("extra_actions")))

    # 320134 造赋王者·以撒：英雄技+元素活化；前3回合+600格挡之力；免疫之力消耗格挡；超杀复活最高生命上限阵亡友军3次；治疗后给首位通灵师+400格挡
    own5 = [(0, "320134"), (1, "320422"), (2, "319557"), (3, "317791"), (4, "318952")]
    b = Battle(rules, {}, own5, [(4, "319150")], max_rounds=4)
    ys = [u for u in b.units if u.sid == "320134"][0]
    sm = [u for u in b.units if u.sid == "320422"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    tank(foe)
    b._fire("battle_start", ys)
    check("造赋王者·以撒: 英雄技全阵+50000/+25%/-20%，神灵元素活化+10%/-10%",
          abs(ys.mod_sum("dealt", 1) - 0.35) < 1e-6
          and abs(ys.mod_sum("taken", 1) + 0.3) < 1e-6
          and abs(sm.mod_sum("dealt", 1) - 0.25) < 1e-6,
          f"{ys.mod_sum('dealt', 1)} {ys.mod_sum('taken', 1)}")
    for r in (1, 2, 3, 4):
        b.round = r
        b._fire("round_start", ys)
    check("造赋王者·以撒: 前3大回合开始各获600格挡之力，第4回合不再获得",
          ys.flags.get("格挡之力") == 1800, str(ys.flags.get("格挡之力")))
    ys.flags["格挡之力"] = 600
    hp0 = ys.hp
    tank(ys)
    hp0 = ys.hp
    b._hit(foe, ys, {"use": "pa", "mult": 2.0}, "normal")
    check("造赋王者·以撒: 免疫之力受击前消耗400格挡之力（200%×2）获得免疫并挡下本次伤害",
          abs(ys.flags.get("格挡之力", 0) - 200) < 1e-6 and ys.immune == 0
          and ys.hp == hp0, f"{ys.flags.get('格挡之力')} {ys.hp} vs {hp0}")
    b._hit(foe, ys, {"use": "pa", "mult": 2.0}, "normal")
    check("造赋王者·以撒: 格挡之力不足400时无法触发免疫之力，正常受伤",
          ys.hp < hp0, f"{ys.hp} vs {hp0}")
    # 复活：挑生命上限最高的阵亡友军，75% 自身基础生命上限，附 1 层免疫，共3次
    b2 = Battle(rules, {}, [(0, "320134"), (1, "320422"), (2, "319557")], [(4, "319150")], max_rounds=2)
    ys2 = [u for u in b2.units if u.sid == "320134"][0]
    d1 = [u for u in b2.units if u.sid == "320422"][0]
    d2 = [u for u in b2.units if u.sid == "319557"][0]
    foe2 = [u for u in b2.units if u.sid == "319150"][0]
    tank(foe2)
    d1.alive = False
    d1.hp = 0.0
    d2.alive = False
    d2.hp = 0.0
    b2._fire("after_act", ys2, {"kind": "super", "target": foe2, "targets": [foe2]})
    exp_hp = sp["320134"]["stats"]["life"] * 0.75
    top_dead = max([d1, d2], key=lambda x: x.max_hp)
    check("造赋王者·以撒: 超杀后优先复活生命上限最高的1位阵亡友军（75%来源基础生命上限）并给1层免疫",
          top_dead.alive and abs(top_dead.hp - min(top_dead.max_hp, exp_hp)) < 1
          and top_dead.immune == 1,
          f"{top_dead.sid} alive={top_dead.alive} hp={top_dead.hp:.0f} immune={top_dead.immune}")
    revived = top_dead
    for _ in range(3):
        revived.alive = False
        revived.hp = 0.0
        revived.immune = 0
        b2._fire("after_act", ys2, {"kind": "super", "target": foe2, "targets": [foe2]})
    check("造赋王者·以撒: 超杀复活最多触发3次，第4次不再复活",
          not revived.alive, f"alive={revived.alive}")
    # 治疗后给首位神通灵师400格挡之力，每大回合2次
    b.round = 1
    sm.flags["格挡之力"] = 0
    for _ in range(3):
        b._do_op({"op": "heal", "who": "self", "pct": 0.1}, ys, {}, "t")
    b.round = 2
    b._do_op({"op": "heal", "who": "self", "pct": 0.1}, ys, {}, "t")
    check("造赋王者·以撒: 神灵/神无极≥5 时己阵治疗后首位神通灵师+400格挡，每大回合至多2次",
          sm.flags.get("格挡之力") == 1200, str(sm.flags.get("格挡之力")))

    # 320050 斩神使·L女士：最高战力目标；超杀强化消除2层；300%/斩神使命耗尽600%；目标战力≥自身+900降敌阵1魂
    b = Battle(rules, {}, [(0, "320050")], [(0, "319150"), (1, "320023")], max_rounds=2)
    lw = [u for u in b.units if u.sid == "320050"][0]
    foe_hi = [u for u in b.units if u.sid == "319150"][0]
    sm_e = [u for u in b.units if u.sid == "320023"][0]
    foe_hi.power = 99999
    b._fire("battle_start", lw)
    check("斩神使·L女士: 普攻/超杀均攻击敌阵极限战力最高1位；进战3次斩神使命，耗尽时超杀600%",
          b._pick_targets(lw, sp["320050"]["normal"])[0].uid == foe_hi.uid
          and b._pick_targets(lw, sp["320050"]["super"])[0].uid == foe_hi.uid
          and lw.flags.get("斩神使命") == 3
          and b._skill_for(lw, "super")["mult"] == 3.0,
          str(lw.flags.get("斩神使命")))
    lw.flags["斩神使命"] = 0
    check("斩神使·L女士: 斩神使命次数耗尽后超杀强化至600%",
          b._skill_for(lw, "super")["mult"] == 6.0,
          str(b._skill_for(lw, "super")["mult"]))
    lw.flags["斩神使命"] = 3
    foe_hi.mods = [("dealt", 0.25, None), ("dealt", 0.25, None)]
    b._fire("before_act", lw, {"kind": "super", "target": foe_hi, "targets": [foe_hi]})
    check("斩神使·L女士: 超杀出手前令目标获得2次强化消除（移除2层增伤 mod 并记层数）",
          len(foe_hi.mods) == 0 and foe_hi.flags.get("强化消除") == 2,
          f"{foe_hi.mods} {foe_hi.flags.get('强化消除')}")
    sm_e.soul = 5
    lw.power = 30000
    foe_hi.power = 30900
    b._fire("after_hit", lw, {"target": foe_hi, "kind": "normal", "elem": 1.0, "mult": 2.0})
    check("斩神使·L女士: 攻击目标极限战力≥自身+900 时降敌阵1点通灵之魂",
          sm_e.soul == 4, str(sm_e.soul))

    # 319991 拾光闲庭·伊丽莎白：超杀前疗愈衰减60%；战略闪避；队里有319928时女仆助力+首回合超杀给全阵+200闪避灵力
    b = Battle(rules, {}, [(0, "319991"), (1, "319928")], [(4, "319150")], max_rounds=2)
    yl = [u for u in b.units if u.sid == "319991"][0]
    xiu = [u for u in b.units if u.sid == "319928"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    b._fire("battle_start", yl)
    check("拾光闲庭·伊丽莎白: 进战战略闪避，队内有灵初王者修尔（319928）时双方获女仆助力",
          yl.flags.get("战略闪避") == 1 and yl.flags.get("女仆助力·伊丽莎白") == 1
          and xiu.flags.get("女仆助力·伊丽莎白") == 1,
          f"{yl.flags} {xiu.flags.get('女仆助力·伊丽莎白')}")
    b.round = 1
    b._fire("before_act", yl, {"kind": "super", "target": foe, "targets": [foe]})
    check("拾光闲庭·伊丽莎白: 超杀出手前令目标获得疗愈衰减60%",
          len(foe.heal_decay) == 1 and abs(foe.heal_decay[0][0] - 0.6) < 1e-6,
          str(foe.heal_decay))
    b._fire("after_act", yl, {"kind": "super", "target": foe, "targets": [foe]})
    b.round = 2
    b._fire("after_act", yl, {"kind": "super", "target": foe, "targets": [foe]})
    check("拾光闲庭·伊丽莎白: 女仆助力持续第1大回合，伊丽莎白超杀后令己阵获200闪避灵力（仅首回合触发）",
          yl.flags.get("闪避灵力") == 200 and xiu.flags.get("闪避灵力") == 200,
          f"{yl.flags.get('闪避灵力')} {xiu.flags.get('闪避灵力')}")

    # 319927 寂夜御影·月影王：进战全阵+50000/+25%/-20%、战略闪避；超杀400%后集中全体2回合+战略闪避激活(3次)
    b = Battle(rules, {}, [(0, "319927"), (1, "319150")], [(4, "319150")], max_rounds=2)
    yy = [u for u in b.units if u.sid == "319927"][0]
    ally = [u for u in b.units if u.sid == "319150" and u.side == "A"][0]
    foe = [u for u in b.units if u.sid == "319150" and u.side == "B"][0]
    b._fire("battle_start", yy)
    check("寂夜御影·月影王: 召唤英雄技全阵+50000/+25%/-20%，进战战略闪避",
          abs(ally.st["pa"] - (sp["319150"]["stats"]["pa"] + 50000)) < 1
          and abs(ally.mod_sum("dealt", 1) - 0.25) < 1e-6
          and abs(ally.mod_sum("taken", 1) + 0.2) < 1e-6
          and yy.flags.get("战略闪避") == 1,
          f"{ally.st['pa']} {ally.mod_sum('dealt', 1)}")
    b.round = 2
    for _ in range(4):
        b._fire("after_act", yy, {"kind": "super", "target": foe, "targets": [foe]})
    check("寂夜御影·月影王: 超杀400%后获集中·全体2回合，战略闪避激活最多记3次",
          yy.focus_until is not None and yy.flags.get("战略闪避激活") == 3,
          f"{yy.focus_until} {yy.flags.get('战略闪避激活')}")

    # 319926 大漠沙海·洛萨：英雄技；神暗/神无极≥4 第1纵列狂沙敕令+战略闪避激活；超杀3目标永久受伤+40%；首次受击前激活自身战略闪避
    own4 = [(0, "319926"), (1, "319991"), (3, "319927"), (4, "319883")]
    b = Battle(rules, {}, own4, [(0, "319150"), (3, "319314"), (6, "320229")], max_rounds=2)
    ls = [u for u in b.units if u.sid == "319926"][0]
    c1 = [u for u in b.units if u.sid == "319991"][0]
    c3 = [u for u in b.units if u.sid == "319927"][0]
    e0 = [u for u in b.units if u.sid == "319150"][0]
    e3 = [u for u in b.units if u.sid == "319314"][0]
    e6 = [u for u in b.units if u.sid == "320229"][0]
    for u in (e0, e3, e6):
        tank(u)
    b._fire("battle_start", ls)
    check("大漠沙海·洛萨: 英雄技全阵+50000/+25%/-20%，神暗/神无极≥4 令第1纵列（cell0/3）获狂沙敕令与战略闪避激活",
          abs(c1.st["pa"] - (sp["319991"]["stats"]["pa"] + 50000)) < 1
          and ls.flags.get("狂沙敕令") == 1 and c3.flags.get("狂沙敕令") == 1
          and c1.flags.get("狂沙敕令", 0) == 0
          and ls.flags.get("战略闪避激活") == 1 and c3.flags.get("战略闪避激活") == 1
          and ls.flags.get("战略闪避") == 1,
          f"{ls.flags} {c3.flags} {c1.flags}")
    b.round = 2
    tg = b._pick_targets(ls, sp["319926"]["super"])
    b._fire("before_act", ls, {"kind": "super", "target": tg[0], "targets": tg})
    check("大漠沙海·洛萨: 超杀1纵列合计600%，若命中3位不同目标令其永久受伤提升40%",
          len(tg) == 3 and abs(sp["319926"]["super"]["split_total"] - 6.0) < 1e-6
          and all(abs(x.mod_sum("taken", 1) - 0.4) < 1e-6 and x.flags.get("受伤提升") == 1 for x in tg),
          f"{len(tg)} {[x.mod_sum('taken', 1) for x in tg]}")
    # 单独验证未激活时首次受击前激活自身战略闪避（仅1次）
    b3 = Battle(rules, {}, [(2, "319926")], [(4, "319150")], max_rounds=2)
    ls3 = [u for u in b3.units if u.sid == "319926"][0]
    b3._fire("battle_start", ls3)
    act0 = ls3.flags.get("战略闪避激活", 0)
    b3._fire("before_damage", ls3, {"mult": 2.0, "attacker": None})
    b3._fire("before_damage", ls3, {"mult": 2.0, "attacker": None})
    check("大漠沙海·洛萨: 未进第1纵列未激活时，首次受到攻击前激活战略闪避（仅1次）",
          act0 == 0 and ls3.flags.get("战略闪避激活") == 1, f"{act0} {ls3.flags.get('战略闪避激活')}")

    # 319883 幽夜弑权·国王：面板超物攻；超杀200%+二段连击（+2，每回合1次）；克制目标攻击后降敌阵1魂
    b = Battle(rules, {}, [(0, "319883")], [(0, "319150"), (1, "320023")], max_rounds=2)
    gw = [u for u in b.units if u.sid == "319883"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    sm_e = [u for u in b.units if u.sid == "320023"][0]
    check("幽夜弑权·国王: 技能原文超魔攻但按面板超物攻建模，二段连击额外行动上限2",
          sp["319883"]["normal"]["use"] == "pa" and sp["319883"]["super"]["use"] == "pa"
          and sp["319883"].get("extra_action_cap") == 2)
    b.round = 2
    b._fire("after_act", gw, {"kind": "super", "target": foe, "targets": [foe]})
    b._fire("after_act", gw, {"kind": "super", "target": foe, "targets": [foe]})
    check("幽夜弑权·国王: 超杀后获二段连击 extra_actions+2，每大回合至多1次",
          gw.flags.get("extra_actions") == 2, str(gw.flags.get("extra_actions")))
    sm_e.soul = 5
    b._fire("after_hit", gw, {"target": foe, "kind": "normal", "elem": 1.5, "mult": 2.0})
    check("幽夜弑权·国王: 攻击属性克制目标后降敌阵1点通灵之魂",
          sm_e.soul == 4, str(sm_e.soul))

    # 319809 光照圣辉·元皇：超杀后40%灵盾(3次)+目标3次强化消除；首次受击后攻击者隐身8回合+4次强化消除
    b = Battle(rules, {}, [(0, "319809")], [(0, "319150")], max_rounds=2)
    yh = [u for u in b.units if u.sid == "319809"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    tank(yh)
    tank(foe)
    b._fire("battle_start", yh)
    check("光照圣辉·元皇: 常驻受伤降低30%", abs(yh.mod_sum("taken", 1) + 0.3) < 1e-6,
          str(yh.mod_sum("taken", 1)))
    foe.mods = [("dealt", 0.25, None), ("dealt", 0.25, None), ("dealt", 0.25, None)]
    for _ in range(4):
        b._fire("after_act", yh, {"kind": "super", "target": foe, "targets": [foe]})
    check("光照圣辉·元皇: 超杀后获自身40%生命上限灵盾（3次），并令目标获3次强化消除",
          abs(yh.shield - 1.2 * yh.max_hp) < 1 and len(foe.mods) == 0
          and foe.flags.get("强化消除") >= 3,
          f"{yh.shield} / {yh.max_hp} mods={len(foe.mods)} 消除={foe.flags.get('强化消除')}")
    b.round = 1
    yh.shield = 0.0
    hp0 = yh.hp
    disp0 = foe.flags.get("强化消除", 0)
    b._hit(foe, yh, {"use": "pa", "mult": 2.0}, "normal")
    stealth1 = foe.stealth_until
    b._hit(foe, yh, {"use": "pa", "mult": 2.0}, "normal")
    check("光照圣辉·元皇: 首次受到攻击后令攻击者隐身8回合并获得4次强化消除（仅首次）",
          yh.hp < hp0 and stealth1 == 9 and foe.stealth_until == 9
          and foe.flags.get("强化消除") == disp0 + 4,
          f"round={b.round} stealth={stealth1}/{foe.stealth_until} 消除={disp0}->{foe.flags.get('强化消除')}")

    # 319463 蛇心缠缚·瑟柏娜：通灵12魂；普/超各200%且出手前+400格挡；固伤降低1000；首次通灵前排+1000；后续按神盾/神攻数量选结界
    b = Battle(rules, {}, [(0, "319463"), (1, "317791"), (2, "318788")],
               [(4, "319150")], max_rounds=2)
    sb = [u for u in b.units if u.sid == "319463"][0]
    b._fire("battle_start", sb)
    b._fire("before_act", sb, {"kind": "normal", "target": None, "targets": []})
    b._fire("before_act", sb, {"kind": "super", "target": None, "targets": []})
    check("蛇心缠缚·瑟柏娜: 12魂通灵师配置；出手前+400格挡之力（无格挡系统仅记录）；常驻固伤降低1000",
          sp["319463"]["soul"]["threshold"] == 12
          and abs(sp["319463"]["normal"]["mult"] - 2.0) < 1e-6
          and abs(sp["319463"]["super"]["mult"] - 2.0) < 1e-6
          and sb.flags.get("格挡之力") == 800
          and abs(sum(v for k, v, *_ in sb.mods if k == "flat_taken") - 1000) < 1e-6,
          f"{sp['319463']['soul']} {sb.flags.get('格挡之力')}")
    b._fire("after_transmigrate", sb, {"consumed": 12})
    front_flat = sum(v for k, v, *_ in sb.mods if k == "flat_taken")
    check("蛇心缠缚·瑟柏娜: 首次通灵给己阵各横排首位永久固伤降低1000",
          sb.flags.get("首次通灵完成") == 1 and sb.flags.get("逆鳞结界", 0) == 0
          and abs(front_flat - 2000) < 1e-6,
          f"{sb.flags} {front_flat}")
    b._fire("after_transmigrate", sb, {"consumed": 12})
    check("蛇心缠缚·瑟柏娜: 后续通灵且神盾数量>神攻数量时获逆鳞结界",
          sb.flags.get("逆鳞结界") == 1 and sb.flags.get("獠牙结界", 0) == 0,
          f"{sb.flags.get('逆鳞结界')} {sb.flags.get('獠牙结界', 0)}")
    b2 = Battle(rules, {}, [(0, "319463"), (1, "317791"), (2, "318778"), (3, "318908")],
                [(4, "319150")], max_rounds=2)
    sb2 = [u for u in b2.units if u.sid == "319463"][0]
    b2._fire("after_transmigrate", sb2, {"consumed": 12})
    b2._fire("after_transmigrate", sb2, {"consumed": 12})
    check("蛇心缠缚·瑟柏娜: 后续通灵且神盾数量不大于神攻数量时获獠牙结界",
          sb2.flags.get("獠牙结界") == 1 and sb2.flags.get("逆鳞结界", 0) == 0,
          f"{sb2.flags.get('獠牙结界')} {sb2.flags.get('逆鳞结界', 0)}")

    # 319091 炽狱狂神·龙炎：超杀30%灵盾+集中(低于50%移除)+力量试炼；2完整回合后连携，累计受500%获力量之王；攻击前消耗力量之王获瞬杀flag
    b = Battle(rules, {}, [(0, "319091")], [(4, "319150")], max_rounds=4)
    ly2 = [u for u in b.units if u.sid == "319091"][0]
    foe = [u for u in b.units if u.sid == "319150"][0]
    tank(foe)
    b._fire("battle_start", ly2)
    b.round = 2
    b._fire("after_act", ly2, {"kind": "super", "target": foe, "targets": [foe]})
    shield0 = ly2.shield
    b._fire("after_act", ly2, {"kind": "super", "target": foe, "targets": [foe]})
    check("炽狱狂神·龙炎: 常驻受伤降低30%，超杀后获30%生命上限灵盾+集中·全体(低于50%生命移除)+力量试炼，仅触发1次",
          abs(ly2.mod_sum("taken", 1) + 0.3) < 1e-6
          and abs(shield0 - 0.3 * ly2.max_hp) < 1 and ly2.shield == shield0
          and ly2.focus_until is not None and ly2.focus_remove_below == 0.5
          and ly2.flags.get("力量试炼") == 1,
          f"shield={ly2.shield} focus={ly2.focus_until} below={ly2.focus_remove_below} trial={ly2.flags.get('力量试炼')}")
    b._fire("after_damaged", ly2, {"mult": 2.5})
    b._fire("after_damaged", ly2, {"mult": 2.5})
    check("炽狱狂神·龙炎: 力量试炼期间累计受击倍率达到500%",
          ly2.flags.get("力量试炼累计") == 500, str(ly2.flags.get("力量试炼累计")))
    b._fire("round_end", ly2)
    b._fire("round_end", ly2)
    check("炽狱狂神·龙炎: 力量试炼持续2个完整回合结束给1次连携，累计受500%获力量之王并清空试炼",
          b.link_gained["A"] == 1 and ly2.used.get("_links") == 1
          and ly2.flags.get("力量之王") == 1 and ly2.flags.get("力量试炼") == 0,
          f"link={b.link_gained['A']} king={ly2.flags.get('力量之王')} trial={ly2.flags.get('力量试炼')}")
    b._fire("before_act", ly2, {"kind": "normal", "target": foe, "targets": [foe]})
    check("炽狱狂神·龙炎: 攻击前消耗力量之王并记瞬杀（固定+3999999伤害未计入模型）",
          ly2.flags.get("力量之王") == 0 and ly2.flags.get("瞬杀") == 1,
          str(ly2.flags))
    ly2.hp = 0.49 * ly2.max_hp
    b._check_focus_removal(ly2)
    check("引擎: 集中·全体在自身生命值低于50%时移除",
          ly2.focus_until is None and ly2.focus_remove_below is None,
          f"{ly2.focus_until} {ly2.focus_remove_below}")
    # 力量试炼未达到500%时，仅给连携不给力量之王
    b2 = Battle(rules, {}, [(0, "319091")], [(4, "319150")], max_rounds=4)
    ly3 = [u for u in b2.units if u.sid == "319091"][0]
    foe3 = [u for u in b2.units if u.sid == "319150"][0]
    tank(foe3)
    b2.round = 1
    b2._fire("after_act", ly3, {"kind": "super", "target": foe3, "targets": [foe3]})
    b2._fire("round_end", ly3)
    b2._fire("round_end", ly3)
    check("炽狱狂神·龙炎: 力量试炼2回合结束未累计500%受击时只给连携不给力量之王",
          b2.link_gained["A"] == 1 and ly3.flags.get("力量之王", 0) == 0
          and ly3.flags.get("力量试炼") == 0,
          f"link={b2.link_gained['A']} king={ly3.flags.get('力量之王', 0)} trial={ly3.flags.get('力量试炼')}")

    # --- 灵初标准被动（引擎统一基线）---
    pf_std = sp["320662"].get("passive_flags", {})
    pf_implicit = sp["320851"].get("passive_flags", {})
    pf_none = sp["319696"].get("passive_flags", {})
    pf_old = sp["318778"].get("passive_flags", {})
    pf_gold = sp["318786"].get("passive_flags", {})
    pf_316481 = sp["316481"].get("passive_flags", {})
    check("标准被动标记: 显式完整展开句识别为标准被动",
          bool(pf_std.get("standard_passive"))
          and bool(pf_std.get("primary_negative_immune"))
          and bool(pf_std.get("control_immune"))
          and bool(pf_std.get("non_direct_immune")), str(pf_std))
    check("标准被动标记: 拥有[灵初被动]识别为标准被动",
          bool(pf_implicit.get("standard_passive"))
          and bool(pf_implicit.get("non_direct_immune")), str(pf_implicit))
    check("标准被动标记: 原文无被动不获得标准被动",
          not any(bool(v) for v in pf_none.values()), str(pf_none))
    check("标准被动标记: 旧式反弹免疫/免疫无法行动分别记录",
          bool(pf_old.get("primary_negative_immune"))
          and bool(pf_old.get("immune_unstoppable"))
          and not bool(pf_old.get("standard_passive"))
          and not bool(pf_old.get("non_direct_immune")), str(pf_old))
    check("标准被动标记: 标准被动+显式免疫无法行动可同时存在",
          bool(pf_gold.get("standard_passive"))
          and bool(pf_gold.get("immune_unstoppable")), str(pf_gold))
    check("标准被动标记: 「免疫控制技、无法行动效果」识别为免疫无法行动",
          bool(pf_316481.get("control_immune"))
          and bool(pf_316481.get("immune_unstoppable")), str(pf_316481))

    bsp = Battle(rules, {}, [(0, "320509")],
                 [(0, "320662"), (1, "318778"), (2, "318786"), (3, "316481"), (4, "319696")],
                 max_rounds=1)
    atk = [u for u in bsp.units if u.sid == "320509"][0]
    std = [u for u in bsp.units if u.sid == "320662"][0]
    t_dmg = [u for u in bsp.units if u.sid == "319696"][0]
    t_old = [u for u in bsp.units if u.sid == "318778"][0]
    for t in bsp.units:
        t.hp = 3e7
        t.shield = 0.0
        t.alive = True
    # 灵初负面（灵力枷锁/灵力迷惑/超杀封印/受伤提升/疗愈衰减）不应被标准被动免疫
    bsp._do_op({"op": "stun", "who": "target", "turns": 1}, atk, {"target": std}, "t_std_stun")
    check("标准被动: 不免疫灵初负面[灵力枷锁]（无法行动仍生效）",
          std.stun == 1, str(std.stun))
    bsp._do_op({"op": "confuse", "who": "target", "n": 1}, atk, {"target": std}, "t_std_confuse")
    check("标准被动: 不免疫灵初负面[灵力迷惑]", std.confuse == 1, str(std.confuse))
    bsp._do_op({"op": "super_seal", "who": "target", "n": 1}, atk, {"target": std}, "t_std_seal")
    check("标准被动: 不免疫灵初负面[超杀封印]",
          std.flags.get("超杀封印") == 1, str(std.flags))
    bsp._do_op({"op": "mod_taken", "who": "target", "v": 0.4}, atk, {"target": std}, "t_std_taken")
    check("标准被动: 不免疫灵初负面[受伤提升]",
          any(k == "taken" and abs(v - 0.4) < 1e-9 for k, v, _ in std.mods), str(std.mods))
    bsp._do_op({"op": "heal_decay", "who": "target", "pct": 0.45}, atk, {"target": std}, "t_std_healdecay")
    check("标准被动: 不免疫[疗愈衰减]", len(std.heal_decay) == 1, str(std.heal_decay))
    std.mods.append(("dealt", 1.0, None))
    bsp._do_op({"op": "dispel_buff", "who": "target", "n": 1}, atk, {"target": std}, "t_std_dispel")
    check("标准被动: 不免疫灵初负面[强化消除]",
          std.flags.get("强化消除") == 1 and all(k != "dealt" for k, _, _ in std.mods),
          str(std.mods))
    bsp._do_op({"op": "break_armor", "who": "target", "n": 1}, atk, {"target": std}, "t_std_armor")
    check("标准被动: 不免疫高级负面[崩甲]",
          std.flags.get("崩甲") == 1, str(std.flags))
    # 显式「免疫无法行动效果」的模型屏蔽 stun，且不影响标准被动模型
    for sid in ("318778", "318786", "316481"):
        t = [u for u in bsp.units if u.sid == sid][0]
        bsp._do_op({"op": "stun", "who": "target", "turns": 1}, atk, {"target": t}, f"t_imm_{sid}")
        check(f"免疫无法行动: {sid} 屏蔽[灵力枷锁]", t.stun == 0, str(t.stun))
    # 毁灭伤害不属于非直接伤害，标准被动不能把它降为0
    hp0 = std.hp
    bsp._do_op({"op": "true_damage", "who": "target", "v": 1.0}, atk, {"target": std}, "t_std_true")
    check("标准被动: 毁灭伤害 true_damage 不被降为0",
          abs((hp0 - std.hp) - atk.top_atk()) < 1e-6, f"hp0={hp0} hp={std.hp}")
    # non_direct_damage：标准被动/非直接免疫归0，无免疫模型正常受伤
    hp_std = std.hp
    hp_old = t_old.hp
    hp_raw = t_dmg.hp
    for sid, t, tag in (("320662", std, "nd_std"), ("318778", t_old, "nd_old"),
                        ("319696", t_dmg, "nd_raw")):
        bsp._do_op({"op": "non_direct_damage", "who": "target", "v": 1.0}, atk,
                   {"target": t}, tag)
    check("标准被动: 受到的非直接伤害降为0", abs(hp_std - std.hp) < 1e-6, f"{hp_std} vs {std.hp}")
    check("标准被动外: 无[非直接伤害降0]的旧式模型照常受伤",
          abs((hp_old - t_old.hp) - atk.top_atk()) < 1e-6, f"{hp_old} vs {t_old.hp}")
    check("标准被动外: 无标准被动模型照常受非直接伤害",
          abs((hp_raw - t_dmg.hp) - atk.top_atk()) < 1e-6, f"{hp_raw} vs {t_dmg.hp}")

    # --- 16. [灵初]虚构神权·奈非利塔（321581）完整建模 ---
    nf_sp = sp["321581"]
    check("奈非利塔: 显式龙尊标记与[龙尊觉醒]被动识别",
          bool(nf_sp.get("dragon_lord"))
          and bool(nf_sp.get("passive_flags", {}).get("dragon_lord_awakening")),
          str(nf_sp.get("passive_flags")))
    check("奈非利塔: 模型不再保留未建模占位说明",
          "未建模" not in nf_sp.get("notes", ""), nf_sp.get("notes", "")[:80])

    # [龙尊觉醒] 按己阵龙尊极限战力前 2 名分配（奈非利塔 32588、我自不休 32488 高于 3 个龙尊）
    ba = Battle(rules, {},
                [(0, "321581"), (1, "322180"), (2, "321427"), (3, "320934"), (4, "319150")],
                [(4, "319150")], max_rounds=1)
    ba._assign_dragon_lord_authority()
    got = sorted(u.sid for u in ba.by_side["A"] if u.flags.get("龙尊权能"))
    check("奈非利塔: 龙尊觉醒仅给己阵极限战力前2名龙尊[龙尊权能]",
          got == ["319150", "321581"],
          f"{got} {[(u.sid, u.power, u.flags.get('龙尊权能')) for u in ba.by_side['A']]}")

    # 进战[虚构灵力] + 前3大回合开始前 200% 基础生命上限灵盾
    bb = Battle(rules, {}, [(0, "321581")], [(4, "321569")], max_rounds=1)
    nf1 = [u for u in bb.units if u.sid == "321581"][0]
    bb._assign_dragon_lord_authority()
    bb._fire("battle_start", nf1)
    check("奈非利塔: 有权能进战获得[虚构灵力]3层并常驻受伤-30%",
          nf1.flags.get("龙尊权能") == 1 and nf1.flags.get("虚构灵力") == 3
          and nf1.mod_sum("taken", 1) == -0.3, str(nf1.flags))
    for r in (1, 2, 3, 4):
        bb.round = r
        bb._round_start()
    check("奈非利塔: 前3大回合开始前各获得自身200%基础生命值上限灵盾（第4回合不再给）",
          abs(nf1.shield - 3 * 2.0 * nf1.base_life) < 1,
          f"shield={nf1.shield:,.0f} expect={3 * 2.0 * nf1.base_life:,.0f}")

    # 超杀后效果、3 次上限、[集中·全体] 与己阵[虚构神域]
    bc = Battle(rules, {},
                [(0, "321581"), (1, "319314"), (2, "318831"), (3, "321196"), (4, "319150")],
                [(4, "321569")], max_rounds=1)
    nf2 = [u for u in bc.units if u.sid == "321581"][0]
    foe2 = [u for u in bc.units if u.sid == "321569"][0]
    bc._assign_dragon_lord_authority()
    bc.round = 2
    nf2.shield = 0.0
    for _ in range(4):
        bc._fire("after_act", nf2, {"kind": "super", "target": foe2, "targets": [foe2]})
    dom = [u.flags.get("虚构神域") for u in bc.by_side["A"]]
    check("奈非利塔: 超杀后灵盾/400格挡/集中·全体/己阵虚构神域各触发3次，第4次不再给",
          abs(nf2.shield - 3 * 2.0 * nf2.base_life) < 1
          and nf2.flags.get("格挡之力") == 1200
          and nf2.focus_until == 9999 and nf2.focus_remove_shield == 0.0
          and dom == [1, 1, 1, 1, 1],
          f"shield={nf2.shield:,.0f} block={nf2.flags.get('格挡之力')} "
          f"focus={nf2.focus_until}/{nf2.focus_remove_shield} dom={dom}")

    # [虚构神域] 职业分支：神速/神攻（必暴+暴伤）、神平衡/神盾（双方各 50% 基础生命上限灵盾）
    nf2.hp = nf2.base_life
    atk_ally = [u for u in bc.by_side["A"] if u.sid == "319314"][0]   # 神攻
    spd_ally = [u for u in bc.by_side["A"] if u.sid == "318831"][0]   # 神速度
    shd_ally = [u for u in bc.by_side["A"] if u.sid == "321196"][0]   # 神盾
    bal_ally = [u for u in bc.by_side["A"] if u.sid == "319150"][0]   # 神平衡
    for a in (atk_ally, spd_ally):
        a.crit_charge.clear()
        a.crit_dmg_bonus.clear()
        bc._fire("ally_before_act", nf2, {"actor": a, "targets": [], "skill": {}, "kind": "normal"})
        bc._fire("ally_before_act", nf2, {"actor": a, "targets": [], "skill": {}, "kind": "normal"})
        check(f"奈非利塔: 虚构神域给{a.role}[暴击蓄力100%+暴伤提升50%]且每回合仅1次",
              a.crit_charge == [1.0] and a.crit_dmg_bonus == [0.5],
              f"{a.crit_charge} {a.crit_dmg_bonus}")
    for a in (shd_ally, bal_ally):
        nf_sh0, a_sh0 = nf2.shield, a.shield
        bc._fire("ally_before_act", nf2, {"actor": a, "targets": [], "skill": {}, "kind": "normal"})
        sh_after = (nf2.shield - nf_sh0, a.shield - a_sh0)
        bc._fire("ally_before_act", nf2, {"actor": a, "targets": [], "skill": {}, "kind": "normal"})
        exp_sh = 0.5 * a.base_life
        check(f"奈非利塔: 虚构神域给{a.role}与自身各{exp_sh:,.0f}灵盾且每回合仅1次",
              abs(sh_after[0] - exp_sh) < 1 and abs(sh_after[1] - exp_sh) < 1
              and abs((nf2.shield - nf_sh0) - exp_sh) < 1,
              f"first={sh_after} exp={exp_sh:,.0f} after2={nf2.shield - nf_sh0:,.0f}")

    # [虚构神域] 奈非利塔 生命+灵盾 < 基础生命上限 100% 时移除己阵领域
    bd = Battle(rules, {}, [(0, "321581"), (1, "319314")], [(4, "321569")], max_rounds=1)
    nf3 = [u for u in bd.units if u.sid == "321581"][0]
    ally3 = [u for u in bd.by_side["A"] if u.sid == "319314"][0]
    bd._assign_dragon_lord_authority()
    bd.round = 2
    bd._fire("after_act", nf3, {"kind": "super", "target": ally3, "targets": [ally3]})
    nf3.hp = 0.6 * nf3.base_life
    nf3.shield = 0.39 * nf3.base_life   # 0.99 < 1.0 → 失败
    bd._fire("ally_before_act", nf3, {"actor": ally3, "targets": [], "skill": {}, "kind": "normal"})
    check("奈非利塔: 生命+灵盾不足100%基础生命时移除己阵[虚构神域]",
          nf3.flags.get("虚构神域") == 0 and ally3.flags.get("虚构神域") == 0,
          f"{nf3.flags.get('虚构神域')} {ally3.flags.get('虚构神域')}")

    # [集中·全体]：己阵其他精灵受击改打奈非利塔；有[嘲讽]时失效；自身灵盾归0移除
    be = Battle(rules, {}, [(0, "321581"), (1, "319314")], [(4, "319150")], max_rounds=1)
    nf4 = [u for u in be.units if u.sid == "321581"][0]
    ally4 = [u for u in be.by_side["A"] if u.sid == "319314"][0]
    foe4 = [u for u in be.by_side["B"] if u.sid == "319150"][0]
    be._assign_dragon_lord_authority()
    be.round = 2
    be._fire("after_act", nf4, {"kind": "super", "target": foe4, "targets": [foe4]})
    picked = be._pick_targets(foe4, sp["319150"]["normal"])
    ally4.taunt = 1
    picked_taunt = be._pick_targets(foe4, sp["319150"]["normal"])
    check("奈非利塔: [集中·全体]令敌方改打奈非利塔，己阵有[嘲讽]时失效",
          [u.sid for u in picked] == ["321581"] and [u.sid for u in picked_taunt] == ["319314"],
          f"picked={[u.sid for u in picked]} taunt={[u.sid for u in picked_taunt]}")
    nf4.shield = 10.0
    nf4.hp = 1e12
    nf4.mods = []
    be._hit(foe4, nf4, sp["319150"]["normal"], "normal")
    check("奈非利塔: [集中·全体]在自身灵盾值归0时移除",
          nf4.shield == 0.0 and nf4.focus_until is None and nf4.focus_remove_shield is None,
          f"shield={nf4.shield} focus={nf4.focus_until} rm={nf4.focus_remove_shield}")

    # 确定性暴击：暴击蓄力100% + 暴伤提升50% → 本次完整出手 2.5 倍并消耗
    bf = Battle(rules, {}, [(0, "318831")], [(4, "321196")], max_rounds=1)
    act = [u for u in bf.units if u.sid == "318831"][0]
    foe_f = [u for u in bf.units if u.sid == "321196"][0]
    foe_f.st["life"] = 1e9
    foe_f.hp = 1e9
    foe_f.shield = 0.0
    d0 = bf._damage(act, foe_f, bf._skill_for(act, "normal"))
    act.crit_charge.append(1.0)
    act.crit_dmg_bonus.append(0.5)
    bf.round = 1
    bf._take_turn(act)
    check("引擎: 暴击蓄力100%+暴伤提升50%使下一次完整出手伤害×2.5并消耗",
          abs((1e9 - foe_f.hp) - d0 * 2.5) < 1 and not act.crit_charge and not act.crit_dmg_bonus,
          f"loss={(1e9 - foe_f.hp):,.1f} exp={d0 * 2.5:,.1f} left={act.crit_charge}/{act.crit_dmg_bonus}")

    # [格挡之力]：200% 攻击消耗 200 点，伤害减半；400 点可挡 2 次，耗尽后正常；无视格挡不消耗
    bg = Battle(rules, {}, [(0, "321581")], [(4, "319150")], max_rounds=1)
    nf5 = [u for u in bg.units if u.sid == "321581"][0]
    atk5 = [u for u in bg.by_side["B"] if u.sid == "319150"][0]
    sk5 = sp["319150"]["normal"]
    nf5.hp = 1e12
    nf5.shield = 0.0
    nf5.flags["格挡之力"] = 400
    base5 = bg._damage(atk5, nf5, sk5)
    ratios = []
    for _ in range(3):
        hp0 = nf5.hp
        bg._hit(atk5, nf5, sk5, "normal")
        ratios.append((hp0 - nf5.hp) / base5)
    nf5.flags["格挡之力"] = 400
    atk5.flags["无视格挡"] = 1
    hp0 = nf5.hp
    bg._hit(atk5, nf5, sk5, "normal")
    ratio_ignore = (hp0 - nf5.hp) / base5
    check("奈非利塔: 格挡之力按攻击倍率消耗并令本次受击伤害减半，耗尽/被无视格挡时失效",
          abs(ratios[0] - 0.5) < 1e-6 and abs(ratios[1] - 0.5) < 1e-6
          and abs(ratios[2] - 1.0) < 1e-6 and nf5.flags.get("格挡之力") == 400
          and abs(ratio_ignore - 1.0) < 1e-6,
          f"ratios={ratios} ignore={ratio_ignore} flag={nf5.flags.get('格挡之力')}")

    # [虚构灵力]：致命前 +200 万灵盾；完整回合结束回魂并递减 3 回合
    bh = Battle(rules, {}, [(0, "321581"), (1, "318792")], [(4, "319150")], max_rounds=1)
    nf6 = [u for u in bh.units if u.sid == "321581"][0]
    atk6 = [u for u in bh.by_side["B"] if u.sid == "319150"][0]
    nf6.hp = 100.0
    nf6.shield = 0.0
    nf6.mods = []
    nf6.flags["虚构灵力"] = 1
    d_fatal = bh._damage(atk6, nf6, sk5)
    bh._hit(atk6, nf6, sk5, "normal")
    check("奈非利塔: 虚构灵力期间受致命伤害前获得200万灵盾并存活",
          nf6.alive and nf6.hp == 100.0 and abs(nf6.shield - (2000000 - d_fatal)) < 1,
          f"alive={nf6.alive} hp={nf6.hp:,.0f} shield={nf6.shield:,.0f} dmg={d_fatal:,.0f}")
    nf6.flags["虚构灵力"] = 0
    nf6.hp = 100.0
    nf6.shield = 0.0
    bh._hit(atk6, nf6, sk5, "normal")
    check("奈非利塔: 虚构灵力结束后致命伤害正常阵亡", not nf6.alive, f"hp={nf6.hp}")

    bi = Battle(rules, {}, [(0, "321581"), (1, "318792")], [(4, "319150")], max_rounds=1)
    nf7 = [u for u in bi.units if u.sid == "321581"][0]
    sm7 = [u for u in bi.by_side["A"] if u.sid == "318792"][0]
    nf7.hp = nf7.base_life
    nf7.shield = 0.0
    nf7.flags["虚构灵力"] = 3
    sm7.soul = 0
    for r in (1, 2, 3, 4):
        bi.round = r
        bi._fire("round_end", nf7)
    check("奈非利塔: 虚构灵力持续3大回合，每回合结束满额条件回1通灵之魂后递减至0",
          nf7.flags.get("虚构灵力") == 0 and sm7.soul == 3,
          f"flag={nf7.flags.get('虚构灵力')} soul={sm7.soul}")
    nf7.flags["虚构灵力"] = 1
    nf7.hp = 0.5 * nf7.base_life
    nf7.shield = 0.0
    s_before = sm7.soul
    bi.round = 5
    bi._fire("round_end", nf7)
    check("奈非利塔: 虚构灵力结束回魂需生命+灵盾≥100%基础生命，不满足不回魂",
          sm7.soul == s_before and nf7.flags.get("虚构灵力") == 0,
          f"soul={sm7.soul}/{s_before} flag={nf7.flags.get('虚构灵力')}")

    # 317791 神运奈非利塔：龙尊权能、虚构神力、集中与虚构领域
    love = [(0, "318792"), (1, "318875"), (2, "316481"), (3, "316429"),
            (4, "318831"), (5, "316740"), (8, "317791")]
    bj = Battle(rules, {}, love, [(4, "319150")], max_rounds=1)
    nf8 = [u for u in bj.units if u.sid == "317791"][0]
    check("神运奈非利塔: 原文识别龙尊觉醒并标记为龙尊精灵",
          nf8.spec.get("dragon_lord") and
          (nf8.spec.get("passive_flags") or {}).get("dragon_lord_awakening"),
          f"dragon_lord={nf8.spec.get('dragon_lord')} flags={nf8.spec.get('passive_flags')}")
    bj._assign_dragon_lord_authority()
    lords = [u.sid for u in bj.by_side["A"] if u.flags.get("龙尊权能")]
    check("神运奈非利塔: 己阵龙尊精灵按极限战力获得龙尊权能",
          lords == ["317791"], f"lords={lords}")
    for u in bj.units:
        bj._fire("battle_start", u)
    fronts = {u.cell for u in bj.by_side["A"] if u.flags.get("虚构神力")}
    check("神运奈非利塔: 进战令己阵各横排首位（每行最右格）获得虚构神力",
          fronts == {2, 5, 8}, f"fronts={sorted(fronts)}")
    front = [u for u in bj.by_side["A"] if u.cell == 2][0]
    foe = bj.by_side["B"][0]
    front.hp = 1e12
    front.shield = 0.0
    sh0 = front.shield
    bj._hit(foe, front, foe.spec["normal"], "normal")
    gain_taken = front.shield - sh0
    check("神运奈非利塔: 虚构神力持有者受击后存活获自身25%生命上限灵盾",
          abs(gain_taken - front.max_hp * 0.25) < 1.0,
          f"gain={gain_taken:,.0f} exp={front.max_hp * 0.25:,.0f}")
    front.hp = 1e12
    front.shield = 0.0
    bj.round = 1
    dmg_exp = bj._damage(front, foe, front.spec["super"])
    hp_before = foe.hp
    bj._hit(front, foe, front.spec["super"], "super")
    actual = hp_before - foe.hp
    check("神运奈非利塔: 虚构神力持有者攻击后获本次伤害50%灵盾",
          abs(front.shield - actual * 0.5) < 1.0 and actual > 0,
          f"shield={front.shield:,.0f} dmg={actual:,.0f} calc={dmg_exp:,.0f}")
    front.flags.pop("虚构神力", None)
    nf8.flags["龙尊权能"] = 1
    nf8.shield = 0.0
    nf8.hp = nf8.max_hp
    nf8.used.pop("op:after_act:4:0", None)
    bj._fire("after_act", nf8, {"kind": "super"})
    check("神运奈非利塔: 有龙尊权能时超杀后获100%生命上限灵盾与集中·全体",
          abs(nf8.shield - nf8.max_hp) < 1.0 and nf8.focus_until is not None,
          f"shield={nf8.shield:,.0f}/{nf8.max_hp:,.0f} focus={nf8.focus_until}")
    nf8.shield = 0.0
    bj._check_focus_removal(nf8)
    check("神运奈非利塔: 集中·全体在自身灵盾归零时移除",
          nf8.focus_until is None, f"focus={nf8.focus_until}")
    nf8.shield = 0.0
    nf8.used["虚构神力累计"] = 1599999.0
    nf8.used["虚构神力强化"] = 0
    nf8.used.pop("虚构神力累计", None)
    nf8.used["虚构神力累计"] = 1599999.0
    bj._do_op({"op": "fiction_shield", "who": "self", "pct": 0.01}, nf8, {}, "t1")
    check("神运奈非利塔: 虚构神力累计160万触发第1次强化",
          nf8.used.get("虚构神力强化") == 1, f"done={nf8.used.get('虚构神力强化')}")
    nf8.used["虚构神力累计"] = 3200000.0
    nf8.used["虚构神力强化"] = 1
    bj._do_op({"op": "fiction_shield", "who": "self", "pct": 0.01}, nf8, {}, "t2")
    check("神运奈非利塔: 累计320万释放虚构领域（4次80万护盾）",
          nf8.used.get("虚构神力强化") == 2 and nf8.flags.get("虚构领域") == 4,
          f"done={nf8.used.get('虚构神力强化')} domain={nf8.flags.get('虚构领域')}")
    weak = [u for u in bj.by_side["A"] if u.cell == 0][0]
    foe.st["ma"] = 1000.0
    foe.st["pa"] = 1000.0
    weak.hp = 1.0
    weak.shield = 0.0
    bj._hit(foe, weak, foe.spec["normal"], "normal")
    check("神运奈非利塔: 虚构领域在己阵受到致命伤害前给80万灵盾并消耗1次",
          weak.alive and nf8.flags.get("虚构领域") == 3,
          f"alive={weak.alive} shield={weak.shield:,.0f} domain={nf8.flags.get('虚构领域')}")

    # 神运炼金/哆啦：梦想无限被动
    bk = Battle(rules, {}, [(0, "316429"), (2, "316481")], [(4, "318792")], max_rounds=1)
    lj = [u for u in bk.by_side["A"] if u.sid == "316429"][0]
    dl = [u for u in bk.by_side["A"] if u.sid == "316481"][0]
    foe2 = bk.by_side["B"][0]
    bk._fire("battle_start", lj)
    bk._fire("battle_start", dl)
    check("神运炼金: 梦想无限·炼金令生命上限+33%并获得90%双防之和护盾",
          abs(lj.max_hp - lj.base_life * 1.33) < 1.0 and
          abs(lj.shield - 0.9 * (lj.st["pd"] + lj.st["md"])) < 1.0,
          f"life={lj.max_hp:,.0f}/{lj.base_life * 1.33:,.0f} shield={lj.shield:,.0f}")
    dl.hp = 1e12
    dl.shield = 0.0
    d0 = bk._damage(foe2, dl, foe2.spec["normal"])
    hp0 = dl.hp
    foe2.soul = 5
    soul0 = foe2.soul
    bk._hit(foe2, dl, foe2.spec["normal"], "normal")
    loss0 = hp0 - dl.hp
    check("神运哆啦: 梦想无限·哆啦首击减伤90%并降低敌阵2点通灵之魂",
          abs(loss0 - d0 * 0.1) < 1.0 and foe2.soul == soul0 - 2,
          f"loss={loss0:,.0f} base={d0:,.0f} soul={foe2.soul}/{soul0}")

    # 灵初暗黑与爱心：幻梦成真传递链与爱心泉涌
    bl = Battle(rules, {}, [(1, "318792"), (5, "318875"), (2, "316429"),
                            (0, "316481")], [(4, "319150")], max_rounds=1)
    an = [u for u in bl.by_side["A"] if u.sid == "318792"][0]
    ax = [u for u in bl.by_side["A"] if u.sid == "318875"][0]
    lj2 = [u for u in bl.by_side["A"] if u.sid == "316429"][0]
    bl._fire("after_transmigrate", an, {"consumed": 12})
    check("灵初暗黑: 通灵后令站位最前且未持有幻梦成真的灵初梦之队获得幻梦成真",
          ax.flags.get("幻梦成真") == 1 and not an.flags.get("幻梦成真"),
          f"爱心={ax.flags.get('幻梦成真')} 暗黑={an.flags.get('幻梦成真')}")
    an.alive = False
    an.hp = 0.0
    an.shield = 0.0
    lj2.hp = lj2.max_hp * 0.1
    lj2.shield = 0.0
    bl._fire("round_end", ax)
    check("灵初爱心: 有幻梦成真时完整回合结束令最低2位（含阵亡）按爱心20%生命上限回血/复活",
          an.alive and abs(an.hp - ax.max_hp * 0.2) < 1.0 and
          lj2.hp == lj2.max_hp,
          f"暗黑alive={an.alive} hp={an.hp:,.0f} 炼金hp={lj2.hp:,.0f}/{lj2.max_hp:,.0f}")

    # 天兔座：精英狩猎模式与天兔猎鹰累计触发
    bs = Battle(rules, {"modes": ["精英狩猎"]}, [(0, "319244")], [(4, "319150")],
                max_rounds=1)
    tt = bs.by_side["A"][0]
    elite_f = bs.by_side["B"][0]
    elite_f.flags["精英"] = 1
    elite_f.st["ma"] = 1000.0
    elite_f.st["pa"] = 1000.0
    for u in bs.units:
        bs._fire("battle_start", u)
    check("天兔座: 精英狩猎模式开战获得狩猎专精与天兔猎鹰",
          tt.flags.get("狩猎专精") == 1 and tt.flags.get("天兔猎鹰") == 1,
          f"flags={tt.flags}")
    tt.hp = 1e12
    tt.shield = 0.0
    sk2 = dict(elite_f.spec["normal"], mult=2.0)
    bs._hit(elite_f, tt, sk2, "normal")
    bs._hit(elite_f, tt, sk2, "normal")
    check("天兔座: 累计受到精英400%倍率攻击后获30%基础生命灵盾并永久伤害+30%",
          abs(tt.shield - tt.base_life * 0.3) < 1.0 and
          any(k == "dealt" and abs(v - 0.3) < 1e-9 for k, v, _ in tt.mods),
          f"shield={tt.shield:,.0f}/{tt.base_life * 0.3:,.0f} mods={tt.mods}")
    bt = Battle(rules, {"modes": []}, [(0, "319244")], [(4, "319150")], max_rounds=1)
    tt2 = bt.by_side["A"][0]
    for u in bt.units:
        bt._fire("battle_start", u)
    check("天兔座: 非精英玩法不获得狩猎专精/天兔猎鹰",
          not tt2.flags.get("狩猎专精") and not tt2.flags.get("天兔猎鹰"),
          f"flags={tt2.flags}")

    # 王者无限幻梦与超能超级蓄能（关卡 own_flags 表示赋能结果）
    bu = Battle(rules, {"own_flags": {"318877": ["幻梦成真"]}},
                [(0, "318877")], [(4, "319150"), (5, "318792")], max_rounds=1)
    wk = bu.by_side["A"][0]
    for e in bu.by_side["B"]:
        e.hp = 1e9
        e.shield = 0.0
    hps0 = [e.hp for e in bu.by_side["B"]]
    bu._fire("round_end", wk)
    loss_u = [hps0[i] - bu.by_side["B"][i].hp for i in range(2)]
    check("王者: 持有幻梦成真后在首个完整回合结束对4位敌阵造成100%双攻毁灭伤害",
          all(abs(x - wk.top_atk()) < 1.0 for x in loss_u),
          f"loss={loss_u} atk={wk.top_atk():,.0f}")
    hps1 = [e.hp for e in bu.by_side["B"]]
    bu._fire("round_end", wk)
    check("王者: 无限幻梦只触发一次",
          [e.hp for e in bu.by_side["B"]] == hps1,
          f"hp={[e.hp for e in bu.by_side['B']]}")

    bv = Battle(rules, {"own_flags": {"318910": ["幻梦成真"]}},
                [(0, "318910"), (1, "318792")], [(4, "319150")], max_rounds=1)
    cn = [u for u in bv.by_side["A"] if u.sid == "318910"][0]
    ally_cn = [u for u in bv.by_side["A"] if u.sid == "318792"][0]
    for _ in range(5):
        bv._fire("enemy_death", cn, {"dead": bv.by_side["B"][0]})
    check("超能: 幻梦成真后敌阵阵亡累计超能之力并封顶4点",
          cn.flags.get("超能之力") == 4, f"flag={cn.flags.get('超能之力')}")
    bv._fire("team_act", cn, {"actor": ally_cn, "kind": "normal"})
    bv._fire("team_act", cn, {"actor": ally_cn, "kind": "normal"})
    check("超能: 每回合消耗2点超能之力获得1次连携（每回合限1次）",
          cn.flags.get("超能之力") == 2 and cn.flags.get("extra_actions") == 1,
          f"超能之力={cn.flags.get('超能之力')} extra={cn.flags.get('extra_actions')}")
    bv.round = 2
    bv._fire("team_act", cn, {"actor": ally_cn, "kind": "normal"})
    check("超能: 新回合可再次消耗2点超能之力获得连携",
          cn.flags.get("超能之力") == 0 and cn.flags.get("extra_actions") == 2,
          f"超能之力={cn.flags.get('超能之力')} extra={cn.flags.get('extra_actions')}")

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

    # 万化唯心挑战模式：精英狩猎/心象/标记连携/3回合结束
    test_wanghua_heart_elite_rules()
    test_confirm_gate_helpers()
    test_stargod_sim()
    test_stargod_search()
    test_confirm_stargod_plan()
    test_astrolabe_search()
    test_confirm_astrolabe_plan()
    test_joint_loadout_search()
    test_seed_sweep()
    test_verdict_threshold()
    test_loadout_and_chance_stats()
    test_seeded_chance_rolls()

    # 关卡规则：round_start_winner 到指定大回合开始直接判指定方胜（模拟 70062 类规则）
    stage_rs = {"rule": {"type": "newbietraining", "round_start_winner": {"side": "B", "round": 3}}}
    b = Battle(rules, stage_rs, [(0, "318877")], [(4, "321760")], max_rounds=6)
    for u in b.units:
        tank(u)
    r = b.run()
    check("关卡规则: round_start_winner 到回合开始判指定方胜且不被 draw 覆盖",
          r["winner"] == "B" and r["rounds"] == 3 and any("关卡规则判定 B 方胜利" in l for l in b.logs),
          str({k: r.get(k) for k in ("winner", "rounds")}))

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

    print()
    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("全部通过 ✓")
    return 0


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
    # 神攻 150 门槛：气吞山河 +50 仍不足 → 第 1 回合普攻
    b = Battle(tiny, {"own_stargod": {"t2": [{"name": "气吞山河", "level": 8}]}},
               [(0, "t2")], enemy, max_rounds=1)
    u = [x for x in b.units if x.sid == "t2"][0]
    b.round = 1
    b._take_turn(u)
    check("星神: 神攻带气吞山河第1回合仍普攻（130<150）",
          any(" x1 " in l for l in b.logs) and not any(" x2 " in l for l in b.logs), str(b.logs))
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

    # 敌方：按官方 rec 推荐把星神拉满（7213 对应官方 [灵初]煌耀璨金·龙尊）
    def badge_spec():
        return {"name": "[灵初]煌耀璨金·龙尊", "attr": "神无极", "role": "神平衡",
                "stats": {"life": 100000, "pa": 1000, "pd": 1000, "ma": 1000, "md": 1000, "speed": 10},
                "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
                "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
                "notes": "test"}
    erules = {"spirits": {"e": badge_spec()}}
    estage = {"enemy_stargod_mode": "official_max", "enemy_panel": {"e": {"life": 150000, "speed": 20}}}
    b = Battle(erules, estage, [], [(4, "e")], max_rounds=1)
    e = [x for x in b.units if x.sid == "e"][0]
    from official_build import enemy_effects_for_unit, official_enemy_loadout
    loadout = official_enemy_loadout("[灵初]煌耀璨金·龙尊", "神平衡")
    astro = loadout["astrolabe"]
    yh = loadout["yuanhun"]
    eff = enemy_effects_for_unit(estage, "e", "[灵初]煌耀璨金·龙尊", "神平衡")
    exp_pa = 1000 * (1 + eff["rates"]["pa"]) + eff["flat"].get("pa", 0)
    exp_pd = 1000 * (1 + eff["rates"]["pd"]) + eff["flat"].get("pd", 0)
    check("敌方官方推荐: 面板已有生命/速度不重复叠，缺失攻防按星神+星轨+元魂补齐",
          abs(e.st["life"] - 150000) < 1 and abs(e.st["speed"] - 20) < 1
          and abs(e.st["pa"] - exp_pa) < 1e-6
          and abs(e.st["pd"] - exp_pd) < 1e-6, str(e.st))
    check("敌方官方推荐: 星轨按核心+4连结+专属+两条职业星运拉满，元魂取职业最高两等阶",
          astro["coreAllStatRate"] == 0.15 and astro["linkCount"] == 4
          and astro["linkEachAllStatRate"] == 0.03
          and astro["allStatRate"] == 0.36
          and astro["selected"][0]["name"] == "星灵·龙尊圣主"
          and [x["name"] for x in astro["selected"][1:]] == ["星运·格挡Ⅱ", "星运·防暴Ⅱ"]
          and yh["jobRole"] == "神平衡"
          and [j["level"] for j in yh["jobs"]] == [7, 7]
          and yh["flat"]["pa"] == 32400 and yh["flat"]["life"] == 64800,
          f"{astro['selected']} {yh['jobs']}")
    check("敌方官方推荐: 开局气势/星神+星轨+元魂概率属性生效",
          e.flags.get("开局势能") == 80
          and all(abs(e.chance.get(k, 0) - v) < 1e-9 for k, v in eff["chance"].items())
          and abs(e.chance.get("crit_rate", 0)
                  - (0.42 + 0.21)) < 1e-9, f"{e.flags} {e.chance}")
    b_off = Battle(erules, {"enemy_panel": {"e": {"life": 150000, "speed": 20}}}, [], [(4, "e")], max_rounds=1)
    e_off = [x for x in b_off.units if x.sid == "e"][0]
    check("敌方官方推荐: 未开启 enemy_stargod_mode=official_max 时保持关闭",
          abs(e_off.st["pa"] - 1000) < 1 and not e_off.chance and not e_off.flags, str(e_off.chance))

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




def _astro_test_spec(role):
    return {"name": "测试" + role, "attr": "神无极", "role": role,
            "stats": {"life": 100000, "pa": 1000, "pd": 0, "ma": 0, "md": 0, "speed": 10},
            "normal": {"label": "普攻", "use": "pa", "mult": 1.0, "targets": 1},
            "super": {"label": "超杀", "use": "pa", "mult": 2.0, "targets": 1},
            "notes": "test"}


def _astro_test_data():
    astro = {
        "t2": {
            "raw": "0:1|1:1#94:1:1|1:1#70:1:0|298:0:0",
            "breakthrough": False, "canBreakthrough": False,
            "maxTwinkleCount": 1, "twinkleCount": 1,
            "selected": [{
                "defineId": 94, "chainIndex": 1, "slotIndex": 1,
                "name": "星运·生命Ⅰ", "exclusive": False, "basicBuff": "",
                "twinkleBuff": "生命+20%", "twinkleProps": "生命率+0.2",
                "chance": {}, "modeled": [], "unmodeled": [],
            }],
            "candidates": [
                {"defineId": 94, "chainIndex": 1, "slotIndex": 1,
                 "name": "星运·生命Ⅰ", "exclusive": False, "basicBuff": "",
                 "twinkleBuff": "生命+20%", "twinkleProps": "生命率+0.2",
                 "chance": {}, "modeled": [], "unmodeled": [], "isTwinkled": True},
                {"defineId": 70, "chainIndex": 2, "slotIndex": 1,
                 "name": "星运·暴击Ⅱ", "exclusive": False, "basicBuff": "",
                 "twinkleBuff": "暴击率+100%", "twinkleProps": "暴击率+1.0",
                 "chance": {"crit_rate": 1.0}, "modeled": ["暴击率+100%"],
                 "unmodeled": [], "isTwinkled": False},
            ],
            "chance": {},
        }
    }
    effects = {
        "t2": {
            "mods": [["dealt", 0.05]],
            "sources": [{"source": "yuanhun_grade", "slots": [],
                         "chance": {"crit_rate": 0.1}}],
            "chance": {"crit_rate": 0.1},
        }
    }
    return astro, effects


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
          and agg["robustKey"] == [1, 0.0, 10.0, 750.0, 1.5],
          str(agg))
    r_partial = {"res": per[0], "seed_sweep": sw}
    check("多 seed 复评: 部分 seed 可胜不判 solved",
          robust_search_key(r_partial) == (1, 0.0, 10.0, 750.0, 1.5)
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

if __name__ == "__main__":
    raise SystemExit(main())
