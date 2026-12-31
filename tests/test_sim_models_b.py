#!/usr/bin/env python3
"""sim 精灵模型回归 B（批次 9-19）：`python3 tests/test_sim_models_b.py`。"""
from __future__ import annotations

import json
import os
import sys

from sim_test_common import SIM_DIR, check, finish, tank

sys.path.insert(0, SIM_DIR)
from engine import Battle, elem_mult, load_rules  # noqa: E402


def main() -> int:
    rules = load_rules("wen1")
    sp = rules["spirits"]
    mdir = os.path.join(SIM_DIR, "models")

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

    # 圣佑御魂·暗黑：通灵前普攻/超杀 100%，通灵后 300%；出手前目标受伤提升40%
    b = Battle(rules, {}, [(0, "318792")], [(4, "321760")], max_rounds=2)
    an = [u for u in b.units if u.sid == "318792"][0]
    foe = [u for u in b.by_side["B"] if u.sid == "321760"][0]
    tank(foe)
    an.transformed = True
    b.round = 1
    b._take_turn(an)
    hits1 = [l for l in b.logs if "[A0]→" in l]
    b.logs.clear()
    b.round = 2
    b._take_turn(an)
    hits2 = [l for l in b.logs if "[A0]→" in l]
    tr = sp["318792"].get("transformed_skills") or {}
    check("圣佑御魂·暗黑: 通灵前100% / 通灵后300% + 连击 + 目标受伤提升40%叠加上限150%",
          sp["318792"]["normal"]["mult"] == 1.0 and sp["318792"]["super"]["mult"] == 1.0
          and tr.get("normal", {}).get("mult") == 3.0 and tr.get("super", {}).get("mult") == 3.0
          and len(hits1) == 2 and len(hits2) == 2
          and abs(foe.mod_sum("taken", 2) - 1.5) < 1e-6,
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

    # 321815 极：普攻/超杀固定倍率，契约相关触发全部要求同队存在契约龙炎 319091
    check("极: 普攻200%/超杀400% + 契约触发均要求同队319091",
          sp["321815"]["super"]["mult"] == 4.0 and sp["321815"]["normal"]["mult"] == 2.0
          and bool(sp["321815"]["triggers"])
          and all((t.get("cond") or {}).get("team_has_sid") in ("319091", "6878")
                  for t in sp["321815"]["triggers"]),
          str(sp["321815"]["triggers"]))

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
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
