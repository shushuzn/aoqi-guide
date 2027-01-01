#!/usr/bin/env python3
"""sim 精灵模型回归 A（批次 1-8）：`python3 tests/test_sim_models_a.py`。"""
from __future__ import annotations

import json
import os
import sys

from sim_test_common import SIM_DIR, check, finish, tank

sys.path.insert(0, SIM_DIR)
from engine import Battle, elem_mult, era_at_least_lingchu, load_rules, unit_era  # noqa: E402


def main() -> int:
    rules = load_rules("wen1")
    sp = rules["spirits"]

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

    # 321765 英雄技[抢占先机]：己阵满足 4 位指定神属性且 3 种属性时，大回合开始立刻普攻1次
    b = Battle(rules, {}, [(0, "321765"), (1, "300676"), (2, "181200"), (3, "301188")],
               [(4, "321760"), (5, "320511")], max_rounds=1)
    for u in b.by_side["A"]:
        tank(u)
    b.round = 1
    b._round_start()
    check("凰临诺亚: 英雄技条件满足时大回合开始触发[抢占先机]立刻普攻1次",
          any("[抢占先机]" in l for l in b.logs)
          and any("[A0]→" in l for l in b.logs)
          and ny.flags.get("抢占先机", 0) == 0,
          f"{[l for l in b.logs if '抢占先机' in l][:2]}")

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

    # 梵天[灵力枷锁]可被目标消耗 264 点[咒缚之力]无效（2027-01-01 灵初正理第1阵 7025 战报）
    b = Battle(rules, {}, [(0, "320766")], [(0, "321760")], max_rounds=2)
    ft2 = [u for u in b.units if u.sid == "320766"][0]
    tg2 = [u for u in b.units if u.sid == "321760"][0]
    tank(tg2)
    tg2.flags["咒缚之力"] = 264
    b._fire("battle_start", ft2)
    check("梵天: 目标咒缚之力≥264 时消耗 264 令[灵力枷锁]无效",
          tg2.stun == 0 and tg2.flags.get("咒缚之力") == 0, f"{tg2.stun} {tg2.flags}")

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

    # 318910 超能：实战战报 106510/206510 为对同一目标连续3段伤害（hits=3 单目标）
    b = Battle(rules, {}, [(0, "318910")], [(0, "319150"), (4, "319666")], max_rounds=1)
    cn = [u for u in b.units if u.sid == "318910"][0]
    check("超能: 普攻/超杀为单目标3段",
          sp["318910"]["normal"].get("hits") == 3
          and sp["318910"]["super"].get("hits") == 3
          and int(sp["318910"]["normal"].get("targets", 1)) == 1
          and int(sp["318910"]["super"].get("targets", 1)) == 1
          and len(b._pick_targets(cn, sp["318910"]["super"])) == 1,
          str({k: (sp["318910"][k].get("targets"), sp["318910"][k].get("hits")) for k in ("normal", "super")}))

    # 7897 诸神禁忌·修伯里斯：正式服词条（config/battleconfig.aqz）全量回归
    m7897 = sp["7897"]
    check("修伯里斯: 普攻/超杀为横排最后1位模式",
          m7897["normal"].get("mode") == "row_last" and m7897["super"].get("mode") == "row_last"
          and int(m7897["normal"].get("targets", 1)) == 1,
          str({k: (m7897[k].get("mode"), m7897[k].get("targets")) for k in ("normal", "super")}))
    b = Battle(rules, {}, [(0, "7897")], [(3, "319150"), (4, "319666"), (5, "320933")], max_rounds=1)
    xb = [u for u in b.units if u.sid == "7897"][0]
    tg = b._pick_targets(xb, m7897["normal"])
    check("修伯里斯: 目标横排最后1位为 B 侧最右格", len(tg) == 1 and tg[0].cell == 5,
          str([(t.cell, t.name) for t in tg]))
    m7897_raw = json.load(open(os.path.join(SIM_DIR, "models", "7897.json"), encoding="utf-8"))
    check("修伯里斯: 技能原文为正式服[生命补给·50%]且含新时代精灵条款",
          "生命补给·50%" in m7897_raw["skills"][1]["effect"]
          and "与新时代精灵同时上阵" in m7897_raw["skills"][2]["effect"]
          and "免疫" not in m7897_raw["skills"][1]["effect"],
          m7897_raw["skills"][1]["effect"])
    check("修伯里斯: 模型无 model_assumptions 占位",
          not m7897_raw.get("model_assumptions"),
          str(m7897_raw.get("model_assumptions")))
    b_xb_solo = Battle(rules, {}, [(0, "7897")], [(4, "319150")], max_rounds=1)
    b_xb_lc = Battle(rules, {}, [(0, "318792"), (8, "7897")], [(4, "319150")], max_rounds=1)
    b_xb_mix = Battle(rules, {}, [(0, "318792"), (1, "318875"), (2, "316481"),
                                  (3, "316429"), (4, "318831"), (5, "315217"),
                                  (8, "7897")], [(4, "319150")], max_rounds=1)
    for b_cur in (b_xb_solo, b_xb_lc, b_xb_mix):
        b_cur._fire_battle_start()
    xb_solo = [u for u in b_xb_solo.units if u.sid == "7897"][0]
    xb_lc = [u for u in b_xb_lc.units if u.sid == "7897"][0]
    xb_mix = [u for u in b_xb_mix.units if u.sid == "7897"][0]
    check("修伯里斯: 生命不随新时代同阵人数放缩（2027-01-01 战报校准）",
          abs(xb_lc.max_hp - xb_solo.max_hp) < 1e-6
          and abs(xb_mix.max_hp - xb_solo.max_hp) < 1e-6,
          f"one={xb_lc.max_hp:,.0f} six={xb_mix.max_hp:,.0f} solo={xb_solo.max_hp:,.0f}")

    # [禁忌领域]来源时代过滤：仅灵初及以上来源的灵盾/治疗/毁灭/通灵之魂效果触发扭转
    b = Battle(rules, {}, [(0, "7897"), (4, "320511")], [(1, "312087")], max_rounds=1)
    xb_era = [u for u in b.units if u.sid == "7897"][0]
    old = [u for u in b.units if u.sid == "312087"][0]
    check("修伯里斯: 模型显式 era=灵初，旧时代来源可区分",
          m7897_raw.get("era") == "灵初" and unit_era(xb_era) == "灵初"
          and era_at_least_lingchu(xb_era)
          and unit_era(old) == "星迹" and not era_at_least_lingchu(old),
          f"xb={unit_era(xb_era)} old={unit_era(old)}")
    b.round = 2
    b.taboo_until["A"] = 5
    a4 = [u for u in b.by_side["A"] if u.cell == 4][0]
    old_sh, a4_sh = old.shield, a4.shield
    b._do_op({"op": "shield", "who": "team", "pct": 0.1}, old, {}, "test")
    check("修伯里斯: 星迹来源的灵盾不触发领域扭转",
          abs(old.shield - old_sh) > 1 and abs(a4.shield - a4_sh) < 1
          and not b.taboo_accum.get("A", {}).get("value"),
          f"old+{old.shield - old_sh:.0f} ally+{a4.shield - a4_sh:.0f} acc={b.taboo_accum}")
    b._gain_soul("B", 2, old)
    check("修伯里斯: 星迹来源的通灵之魂不触发领域扭转",
          not b.taboo_accum.get("A", {}).get("soul"), str(b.taboo_accum))
    b._gain_soul("B", 2, xb_era)
    check("修伯里斯: 灵初来源的通灵之魂触发领域扭转",
          b.taboo_accum.get("A", {}).get("soul") == 2, str(b.taboo_accum))
    hp_xb_era = xb_era.hp
    b._do_op({"op": "true_damage", "who": "enemy_team", "v": 0.01}, old, {}, "test")
    check("修伯里斯: 星迹来源的毁灭伤害不触发领域转移",
          xb_era.hp < hp_xb_era - 1, f"xb hp {hp_xb_era:.0f}->{xb_era.hp:.0f}")
    # 图鉴 era 覆盖无前缀灵初模型（318952 慵懒浮梦·奈非利塔）
    b_era2 = Battle(rules, {}, [(0, "318952")], [(1, "312087")], max_rounds=1)
    nc = [u for u in b_era2.units if u.sid == "318952"][0]
    check("修伯里斯: 无[灵初]前缀模型由图鉴 era 判定为灵初",
          unit_era(nc) == "灵初" and era_at_least_lingchu(nc), unit_era(nc))

    # [禁忌领域]：超杀前释放4回合，每大回合1次；叠乘回合；双方同时持有抵消；通灵之魂扭转与累计
    b = Battle(rules, {}, [(0, "7897"), (4, "320511")], [(4, "320511")], max_rounds=3)
    xb = [u for u in b.units if u.sid == "7897" and u.side == "A"][0]
    xb.flags["龙尊权能"] = 1
    b._fire("battle_start", xb)
    check("修伯里斯: 进入战斗有龙尊权能→获得[圣像现世]", xb.flags.get("圣像现世") == 1, str(xb.flags))
    b.round = 2
    enemy = b.by_side["B"][0]
    b._fire("before_act", xb, {"kind": "super", "skill": m7897["super"], "target": enemy})
    check("修伯里斯: 超杀前释放[禁忌领域]持续4回合（含释放回合）",
          b.taboo_until.get("A") == 5 and b._taboo_active("A"), str(b.taboo_until))
    b.round = 3
    b._fire("before_act", xb, {"kind": "super", "skill": m7897["super"], "target": enemy})
    check("修伯里斯: 重复释放[禁忌领域]叠加4回合",
          b.taboo_until.get("A") == 9, str(b.taboo_until))
    smA, smB = b._soul_master("A"), b._soul_master("B")
    smA.soul, smB.soul = 2, 2
    b._gain_soul("B", 1)
    b._gain_soul("A", -1)
    check("修伯里斯: 敌阵加魂→己阵、己阵减魂→敌阵 + 累计2点",
          smA.soul == 3 and smB.soul == 1
          and b.taboo_accum.get("A", {}).get("soul") == 2,
          f"A={smA.soul} B={smB.soul} acc={b.taboo_accum}")
    b.taboo_until["B"] = 5
    smA.soul, smB.soul = 2, 2
    b._gain_soul("B", 1)
    check("修伯里斯: 双方同时[禁忌领域]时扭转不生效",
          smA.soul == 2 and smB.soul == 3, f"A={smA.soul} B={smB.soul}")
    b.taboo_accum["A"] = {"soul": 16, "value": 0.0}
    b._taboo_check_removal()
    check("修伯里斯: 完整回合结束累计16点魂→移除[禁忌领域]",
          not b._taboo_active("A"), str(b.taboo_until))

    # [禁忌领域]：敌阵灵盾/治疗目标改为己阵同横排首位并累计值；己阵受毁灭伤害改打敌阵同横排首位
    b = Battle(rules, {}, [(0, "7897"), (4, "320511")], [(4, "319150"), (5, "320933")], max_rounds=1)
    xb = [u for u in b.units if u.sid == "7897"][0]
    b.round = 2
    b.taboo_until["A"] = 5
    enemy = b.by_side["B"][0]
    a4 = [u for u in b.by_side["A"] if u.cell == 4][0]
    e_sh, a_sh = enemy.shield, a4.shield
    b._do_op({"op": "shield", "who": "team", "pct": 0.1}, enemy, {}, "test")
    check("修伯里斯: 敌阵灵盾目标改为己阵同横排首位并记累计值",
          abs(enemy.shield - e_sh) < 1 and abs(a4.shield - a_sh) > 1
          and b.taboo_accum.get("A", {}).get("value", 0) > 1,
          f"enemy+{enemy.shield - e_sh:.0f} ally+{a4.shield - a_sh:.0f} acc={b.taboo_accum}")
    b = Battle(rules, {}, [(3, "7897")], [(4, "319150"), (5, "320933")], max_rounds=1)
    xb = [u for u in b.units if u.sid == "7897"][0]
    b.round = 2
    b.taboo_until["A"] = 5
    enemy4 = [u for u in b.by_side["B"] if u.cell == 4][0]
    hp_own, hp_en = xb.hp, enemy4.hp
    b._do_op({"op": "true_damage", "who": "enemy_team", "v": 0.01}, enemy4, {}, "test")
    check("修伯里斯: 己阵受毁灭伤害转移给敌阵同横排首位",
          abs(xb.hp - hp_own) < 1 and enemy4.hp < hp_en - 1
          and b.taboo_accum.get("A", {}).get("value", 0) > 1,
          f"own={xb.hp - hp_own:.0f} enemy={enemy4.hp - hp_en:.0f} acc={b.taboo_accum}")
    b.taboo_accum["A"] = {"soul": 0, "value": 16_000_000.0}
    b._taboo_check_removal()
    check("修伯里斯: 累计1600万点毁灭/生命/灵盾→移除[禁忌领域]",
          not b._taboo_active("A"), str(b.taboo_until))

    # [圣像现世]：每大回合最多3次；暴击/受击/累计通灵达到4次触发；目标可耗480抵抗之力无效
    b = Battle(rules, {}, [(0, "7897")], [(4, "319150"), (5, "320933")], max_rounds=3)
    xb = [u for u in b.units if u.sid == "7897"][0]
    enemy = [u for u in b.by_side["B"] if u.cell == 4][0]
    xb.flags["圣像现世"] = 1
    b.round = 2
    for _ in range(4):
        b._fire("after_hit", xb, {"target": enemy, "crit": True, "kind": "normal"})
    b._fire("after_attacked", xb, {"attacker": enemy, "kind": "normal"})
    check("修伯里斯: [圣像现世]每大回合最多3次",
          len(b.pending_holy_avatar["B"]) == 3, str(b.pending_holy_avatar["B"]))
    b2 = Battle(rules, {}, [(0, "7897")], [(4, "319150")], max_rounds=1)
    xb2 = [u for u in b2.units if u.sid == "7897"][0]
    en2 = b2.by_side["B"][0]
    xb2.flags["圣像现世"] = 1
    b2.round = 3
    b2._trans_counts[3] = 3
    b2._fire("any_transmigrate", xb2, {"round_count": 3})
    check("修伯里斯: 本大回合累计通灵未达到4次不触发[圣像现世]",
          len(b2.pending_holy_avatar["B"]) == 0, str(b2.pending_holy_avatar["B"]))
    b2._trans_counts[3] = 4
    b2._fire("any_transmigrate", xb2, {"round_count": 4})
    b2._trans_counts[3] = 5
    b2._fire("any_transmigrate", xb2, {"round_count": 5})
    check("修伯里斯: 本大回合累计通灵达到4次（含后续通灵）触发[圣像现世]",
          len(b2.pending_holy_avatar["B"]) == 2, str(b2.pending_holy_avatar["B"]))
    en2.flags["抵抗之力"] = 500
    b2._apply_holy_avatar_pending(en2)
    check("修伯里斯: 目标可耗480[抵抗之力]令[圣像附身]无效",
          en2.flags.get("圣像附身", 0) == 0 and en2.flags.get("抵抗之力") == 20,
          str(en2.flags))

    # 实际被攻击后（after_attacked 引擎事件）触发[圣像现世]
    b = Battle(rules, {}, [(0, "7897")], [(4, "319150")], max_rounds=1)
    xb = [u for u in b.units if u.sid == "7897"][0]
    enemy = b.by_side["B"][0]
    xb.flags["圣像现世"] = 1
    b.round = 1
    # 先验证免疫/闪避落空不触发（2027-01-01 第1阵真实战报校准）
    xb.immune = 1
    b._take_turn(enemy, main=True)
    check("修伯里斯: 攻击被免疫时不触发[圣像现世]",
          len(b.pending_holy_avatar["B"]) == 0, str(b.pending_holy_avatar["B"]))
    xb.immune = 0
    xb.chance["dodge_rate"] = 0.0
    enemy.chance["hit_rate"] = 1.0
    b._take_turn(enemy, main=True)
    check("修伯里斯: 实际受到攻击后触发[圣像现世]",
          len(b.pending_holy_avatar["B"]) >= 1, str(b.pending_holy_avatar["B"]))

    # [圣像附身]完整出手：自身350%双攻最大值毁灭伤害（领域转移）；第1/2/3次给暴击率/战意激增400%/恢复50%+连携
    # 修伯里斯与敌阵同横排（0 排），领域转移目标才存在
    b = Battle(rules, {}, [(0, "7897")], [(1, "319150")], max_rounds=3)
    xb = [u for u in b.units if u.sid == "7897"][0]
    enemy = b.by_side["B"][0]
    tank(enemy)
    xb.flags["龙尊权能"] = 1
    b.round = 2
    b._fire("battle_start", xb)
    b._fire("before_act", xb, {"kind": "super", "skill": m7897["super"], "target": enemy})
    b._fire("after_hit", xb, {"target": enemy, "crit": True, "kind": "normal"})
    hp_xb0, hp_en0 = xb.hp, enemy.hp
    b._take_turn(enemy, main=True)
    dmg_expected = xb.top_atk() * 3.5
    check("修伯里斯: [圣像附身]第1次→修伯里斯自身毁灭伤害经领域转移，暴击率+30%，领域延长1回合",
          abs(xb.hp - hp_xb0) < 1
          and abs((hp_en0 - enemy.hp) - dmg_expected) < 2
          and abs(xb.chance.get("crit_rate", 0.0) - 0.30) < 1e-6
          and b.taboo_until.get("A") == 6,
          f"xb-hp={xb.hp - hp_xb0:.0f} en-={hp_en0 - enemy.hp:.0f}/{dmg_expected:.0f} crit={xb.chance.get('crit_rate')} until={b.taboo_until}")
    b.pending_holy_avatar["B"].append({"src": xb.uid, "round": b.round, "resist_cost": 480})
    b._take_turn(enemy, main=True)
    check("修伯里斯: [圣像附身]第2次→获得[战意激增·400%]（下次倍率+4.0）且领域再延长",
          abs(xb.used.get("_inspire_add", 0.0) - 4.0) < 1e-6 and b.taboo_until.get("A") == 7,
          f"insp={xb.used.get('_inspire_add')} until={b.taboo_until}")
    xb.hp = 1000.0
    b.pending_holy_avatar["B"].append({"src": xb.uid, "round": b.round, "resist_cost": 480})
    b._take_turn(enemy, main=True)
    check("修伯里斯: [圣像附身]第3次→恢复50%基础生命+[连携]且领域再延长",
          abs(xb.hp - min(xb.max_hp, 1000.0 + 0.5 * xb.base_life)) < 2
          and xb.used.get("_links") == 1 and b.taboo_until.get("A") == 8,
          f"hp={xb.hp:.0f} links={xb.used.get('_links')} until={b.taboo_until}")

    # 超杀后[生命补给·50%]：下1大回合开始按自身基础生命50%恢复，最多触发3次
    b = Battle(rules, {}, [(0, "7897")], [(4, "319150")], max_rounds=4)
    xb = [u for u in b.units if u.sid == "7897"][0]
    tank(b.by_side["B"][0])
    xb.hp = 1.0
    b.round = 2
    b._fire("after_act", xb, {"kind": "super"})
    check("修伯里斯: 超杀后获得[生命补给·50%]排期下回合",
          len(b.pending_heals) == 1 and bool(b.pending_heals[0][4]),
          str(b.pending_heals))
    b.round = 3
    b._round_start()
    check("修伯里斯: [生命补给·50%]恢复50%基础生命值上限",
          abs(xb.hp - min(xb.max_hp, 1.0 + 0.5 * xb.base_life)) < 2,
          f"{xb.hp:.0f} vs {min(xb.max_hp, 1.0 + 0.5 * xb.base_life):.0f}")
    b = Battle(rules, {}, [(0, "7897")], [(4, "319150")], max_rounds=4)
    xb = [u for u in b.units if u.sid == "7897"][0]
    tank(b.by_side["B"][0])
    b.round = 2
    for _ in range(4):
        b._fire("after_act", xb, {"kind": "super"})
    check("修伯里斯: [生命补给·50%]最多触发3次",
          len(b.pending_heals) == 3, str(len(b.pending_heals)))

    # 连续出手不得同时用 hits 与 after_act extra_actions 双重计数
    sk7025 = sp.get("7025", {})
    check("模型7025: 普攻/超杀无重复hits",
          "hits" not in (sk7025.get("normal") or {}) and "hits" not in (sk7025.get("super") or {}))
    extra_ops = [op for tr in sk7025.get("triggers", []) if tr.get("on") == "after_act"
                 for op in tr.get("do", []) if op.get("op") == "flag" and op.get("name") == "extra_actions"]
    check("模型7025: after_act 赋予额外出手", len(extra_ops) >= 2, str(extra_ops))
    for sid in ("7025", "319314"):
        sk = sp.get(sid, {})
        has_hits = any(int((sk.get(k) or {}).get("hits", 1) or 1) > 1 for k in ("normal", "super"))
        has_extra = any(tr.get("on") == "after_act" for tr in sk.get("triggers", []))
        check(f"模型{sid}: 不同时使用hits与after_act重复计数", not (has_hits and has_extra))

    # 6623：敌方实战使用 106624/206624，普攻/超杀均为150%，出手后二段连击
    sk6623 = sp.get("6623", {})
    check("模型6623: 普攻/超杀均为150%超物攻",
          (sk6623.get("normal") or {}).get("use") == "pa"
          and (sk6623.get("normal") or {}).get("mult") == 1.5
          and (sk6623.get("super") or {}).get("use") == "pa"
          and (sk6623.get("super") or {}).get("mult") == 1.5,
          str(sk6623.get("normal")) + " / " + str(sk6623.get("super")))
    check("模型6623: 二段连击额外出手上限4", sk6623.get("extra_action_cap") == 4)
    _s70 = sp.get("7025", {})
    check("模型6623/7025: 攻击无视闪避(ignore_dodge)已按真实战报校准",
          bool((sk6623.get("normal") or {}).get("ignore_dodge"))
          and bool((sk6623.get("super") or {}).get("ignore_dodge"))
          and bool((_s70.get("normal") or {}).get("ignore_dodge"))
          and bool((_s70.get("super") or {}).get("ignore_dodge")))

    stage2 = json.load(open(os.path.join(SIM_DIR, "stages", "lingchuzhengli-2.json"), encoding="utf-8"))
    check("第2关: 标记精灵为7025", "7025" in stage2.get("rule", {}).get("lingchu_lunhui", {}).get("enemy_marked_sids", []))
    check("第2关: 6623超物攻按战报校准为1566459", stage2.get("enemy_panel", {}).get("6623", {}).get("pa") == 1566459)
    check("第2关: 元皇初始气势50/灵盾1394432已按真实战报校准",
          stage2.get("own_initial_vigour", {}).get("319809") == 50
          and stage2.get("own_initial_shield", {}).get("319809") == 1394432)
    _k6 = sp.get("6623", {})
    _kcombo = [tr for tr in _k6.get("triggers", []) if tr.get("on") == "after_act"
               and any(op.get("op") == "flag" and op.get("name") == "extra_actions" for op in tr.get("do", []))]
    check("模型6623: 超杀后[二段连击]赋予额外出手2次", bool(_kcombo), str(_kcombo))


    # 6777 以撒克隆系统：进战克隆同横排最前1位，落在己阵最靠前空位；超杀支援克隆体
    _b67 = Battle(rules, {}, [(0, "7897")], [(0, "6777")], max_rounds=2)
    _b67._fire_battle_start()
    _c67 = [x for x in _b67.by_side["B"] if x.sid == "6777"][0]
    _clones = [x for x in _b67.by_side["B"] if x.uid != _c67.uid]
    check("模型6777: 进战克隆敌阵同横排最前1位到己阵最靠前空位",
          len(_clones) == 1 and _clones[0].cell == 1 and _clones[0].flags.get("造物之力") == 1,
          str([(x.cell, x.sid, x.name) for x in _b67.by_side["B"]]))
    check("模型6777: 克隆体沿用克隆对象模型与以撒生命面板",
          bool(_clones) and _clones[0].sid == "7897"
          and abs(_clones[0].max_hp - _c67.max_hp) < 1,
          str(_clones[0].max_hp if _clones else None))
    _cl = _clones[0]
    for _ in range(4):
        _b67._fire("after_act", _c67, {"kind": "super"})
    check("模型6777: 超杀给克隆体60%基础生命灵盾（最多3次）+400格挡+集中",
          abs(_cl.shield - 3 * _c67.base_life * 0.6) < 1
          and _cl.flags.get("格挡之力") == 400
          and _cl.focus_until is not None and _cl.focus_remove_below == 0.5,
          f"shield={_cl.shield:.0f} block={_cl.flags.get('格挡之力')} focus={_cl.focus_until}")
    _xb67 = _b67.by_side["A"][0]
    _hp_before = _xb67.hp
    _b67.round = 1
    _b67._fire("after_damaged", _cl, {"attacker": _xb67, "kind": "normal", "hp_loss": 1})
    check("模型6777: 克隆体[造物之力]受击后对克隆对象造成50%双攻最大值毁灭伤害",
          _xb67.hp < _hp_before, f"{_hp_before:.0f} -> {_xb67.hp:.0f}")

    print()
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
