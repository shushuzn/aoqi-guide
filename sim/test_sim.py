#!/usr/bin/env python3
"""sim 自测：`python3 sim/test_sim.py`。

不依赖第三方库。断言：
  - sim/models/ 每只精灵一份模型文件（含整段技能原文 + 可执行模型）；
  - 模型完整度 + 引擎的机械行为（规则生效、开局触发、沉默、复活、连携、受击次数增减伤）；
  - 求解器支持外部输入我方候选池（--own / --own-file / 大池子池上爬山）。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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

    mdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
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
    old_limit = solve_mod.ENUM_LIMIT
    solve_mod.ENUM_LIMIT = 0
    try:
        rc = solve_mod.main(["--restarts", "1", "--max-rounds", "8", "--quiet"])
    finally:
        solve_mod.ENUM_LIMIT = old_limit
    check("solve: 池上爬山路径跑通（ENUM_LIMIT=0 强制）", rc == 0)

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

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("全部通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())