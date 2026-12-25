#!/usr/bin/env python3
"""sim 自测：`python3 sim/test_sim.py`。

不依赖第三方库。断言：
  - sim/models/ 每只精灵一份模型文件（含整段技能原文 + 可执行模型）；
  - 16 只精灵的模型完整度 + 引擎的机械行为（规则生效、开局触发、沉默、复活）；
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

    # --- 1. 规则文件完整性 ---
    check("rules: 23 只精灵", len(sp) == 23, str(len(sp)))
    for sid, s in sp.items():
        for k in ("name", "attr", "role", "stats", "normal", "super"):
            check(f"{sid} has {k}", k in s)
        check(f"{sid} stats 6 项", all(k in s["stats"] for k in
                                          ("life", "pa", "pd", "ma", "md", "speed")))
        check(f"{sid} notes", bool(s.get("notes")))
        if "通灵" in s["role"]:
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
    mdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
    files = sorted(f for f in os.listdir(mdir) if f.endswith(".json"))
    check("models: 23 份独立模型文件", len(files) == 23, str(len(files)))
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

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("全部通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())