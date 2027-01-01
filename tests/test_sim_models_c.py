#!/usr/bin/env python3
"""sim 精灵模型回归 C（批次 20 及后续）：`python3 tests/test_sim_models_c.py`。"""
from __future__ import annotations

import sys

from sim_test_common import SIM_DIR, check, finish, tank

sys.path.insert(0, SIM_DIR)
from engine import Battle, load_rules  # noqa: E402


def main() -> int:
    rules = load_rules("wen1")
    sp = rules["spirits"]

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

    # 龙尊[御界次元]：敌阵死亡获得[连携储备]，自身出手结束才转[连携]，
    # 必须等下一次己阵精灵出手后触发，不能在同一次出手末尾自我连携。
    b = Battle(rules, {}, [(0, "319314"), (1, "321760")], [(4, "321760"), (5, "321760")], max_rounds=1)
    lgx = [u for u in b.units if u.sid == "319314"][0]
    ally_x = [u for u in b.by_side["A"] if u.sid == "321760"][0]
    foes_x = b.by_side["B"]
    for u in b.units:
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
    check("御界次元·龙尊: 超杀3击后只获得[连携]，同次出手不立刻额外出手",
          len(hit_logs) == 3 and lgx.flags.get("连携储备", 0) == 0
          and lgx.used.get("_links") == 1,
          f"hits={len(hit_logs)} flags={lgx.flags} used={lgx.used}")
    b.logs.clear()
    b._take_turn(ally_x)
    hit_logs2 = [l for l in b.logs if "[A0]→" in l]
    check("御界次元·龙尊: 下一次己阵精灵出手后触发[连携]额外普攻2击",
          len(hit_logs2) == 2 and lgx.used.get("_links") == 0,
          f"hits={len(hit_logs2)} used={lgx.used}")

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
    check("灼灼此夜·黄金: 英雄技四维+25000(不含速度)/生命+50000/+25%/-20%，自身受伤-45%",
          abs(ag.st["pa"] - (sp["319314"]["stats"]["pa"] + 25000)) < 1
          and abs(ag.st["speed"] - sp["319314"]["stats"]["speed"]) < 1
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
    check("神运奈非利塔: 进战令己阵各纵列最前（前排整行 0/1/2）获得虚构神力",
          fronts == {0, 1, 2}, f"fronts={sorted(fronts)}")
    b_solo = Battle(rules, {}, [(8, "317791")], [(4, "319150")], max_rounds=1)
    b_lc = Battle(rules, {}, [(0, "318792"), (8, "317791")], [(4, "319150")], max_rounds=1)
    b_mix = Battle(rules, {}, [(0, "318792"), (1, "318875"), (2, "316481"),
                               (3, "316429"), (4, "318831"), (5, "315217"),
                               (8, "317791")], [(4, "319150")], max_rounds=1)
    for b_cur in (b_solo, b_lc, b_mix):
        b_cur._fire_battle_start()
    nf_solo = [u for u in b_solo.by_side["A"] if u.sid == "317791"][0]
    nf_lc = [u for u in b_lc.by_side["A"] if u.sid == "317791"][0]
    nf_mix = [u for u in b_mix.by_side["A"] if u.sid == "317791"][0]
    check("神运奈非利塔: 每有1名灵初/神运友军生命乘区+6.24%",
          abs(nf_lc.max_hp / nf_solo.max_hp - 1.0624) < 1e-6
          and abs(nf_mix.max_hp / nf_solo.max_hp - (1 + 6 * 0.0624)) < 1e-6,
          f"one={nf_lc.max_hp:,.0f} six={nf_mix.max_hp:,.0f} solo={nf_solo.max_hp:,.0f}")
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
    check("神运奈非利塔: 虚构神力累计160万触发第1次强化并回收虚构神力",
          nf8.used.get("虚构神力强化") == 1
          and not any(u.flags.get("虚构神力") for u in bj.by_side["A"]),
          f"done={nf8.used.get('虚构神力强化')} flags={[u.flags.get('虚构神力') for u in bj.by_side['A']]}")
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

    # 321815 极：复制契约龙炎神运技减伤/前3回合生命补给；超杀变身+100%基础生命盾
    # +1连携，额外出手结束时解锁变身且保留自身六维。
    bj = Battle(rules, {}, [(0, "321815"), (1, "319091")], [(4, "321760")], max_rounds=3)
    for u in bj.units:
        tank(u)
    ji = [u for u in bj.by_side["A"] if u.sid == "321815"][0]
    dr = [u for u in bj.by_side["A"] if u.sid == "319091"][0]
    bj._fire("battle_start", ji)
    check("极: 复制契约龙炎神运技获得[受伤降低·30%]",
          abs(ji.mod_sum("taken", 2) + 0.3) < 1e-6, str(ji.mods))
    bj._fire("battle_start", dr)
    # 人为拉开 max_hp 与 base_life，验证灵盾与生命补给按各自基础生命上限结算
    ji.st["life"] = ji.base_life + 50000
    ji.hp = 1.0
    dr.hp = 1.0
    bj.round = 1
    bj._round_start()
    check("极: 前3大回合开始自身与契约龙炎各获25%基础生命上限生命补给",
          abs(ji.hp - (1.0 + 0.25 * ji.base_life)) < 2
          and abs(dr.hp - (1.0 + 0.25 * dr.base_life)) < 2,
          f"极={ji.hp:.0f}/{ji.base_life:.0f} 龙炎={dr.hp:.0f}/{dr.base_life:.0f}")
    before_st = dict(ji.st)
    bj.logs.clear()
    bj.round = 2
    bj._take_turn(ji)
    # 极超杀：100% base_life 盾 + 变身为龙炎立刻额外出手1次（extra_actions；本回合因回气储备打超杀，
    # 龙炎超杀后+30% max_hp 盾）+ 1次[连携]留待下一次己阵精灵出手后触发。
    exp_shield = ji.base_life + 0.3 * ji.max_hp
    check("极: 超杀后变身龙炎立刻额外出手1次，随后恢复原形态且保留自身六维与[连携]",
          ji.spec is sp["321815"] and ji.st == before_st
          and ji.flags.get("契约超杀次数") == 1 and ji.used.get("_links") == 1
          and ji.used.get("_supers:2") == 2,
          f"spec={ji.spec.get('sid')} flags={ji.flags} used={ji.used}")
    check("极: 超杀灵盾按自身100%基础生命上限（另加龙炎超杀30%最大生命盾）",
          abs(ji.shield - exp_shield) < 2,
          f"shield={ji.shield:.0f} exp={exp_shield:.0f} base={ji.base_life:.0f} max={ji.max_hp:.0f}")

    # 318243 图鲁斯：战报校准入场生命上限 ×1.04
    bt = Battle(rules, {}, [(0, "318243")], [(0, "321760")])
    tu = [u for u in bt.by_side["A"] if u.sid == "318243"][0]
    base_life = tu.base_life
    bt._fire_battle_start()
    check("图鲁斯: 入场生命上限为面板×1.04",
          abs(tu.max_hp - base_life * 1.04) < 1e-6,
          f"max_hp={tu.max_hp:.1f} base={base_life:.1f}")
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
