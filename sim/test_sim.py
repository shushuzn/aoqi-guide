#!/usr/bin/env python3
"""sim 自测：`python3 sim/test_sim.py`。

不依赖第三方库。断言 16 只精灵的规则完整性 + 第 1/15 阵的 4 条核心结论。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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
    check("rules: 16 只精灵", len(sp) == 16, str(len(sp)))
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
    check("原阵：负", r0["winner"] == "B", str(r0))
    check("原阵：规则未生效", r0["rule_applied"] is False)

    # --- 4. 换诺雅 → 规则生效 → 胜（19 回合，7 只全活）---
    own_nuoya = [x for x in base if x[1] != "318792"] + [(6, "321610")]
    r1 = Battle(rules, stage, own_nuoya, enemy, max_rounds=30,
                attr_override={("A", "321610"): "神灵"}).score()
    check("诺雅：规则生效", r1["rule_applied"] is True)
    check("诺雅：胜", r1["winner"] == "A", str(r1))
    check("诺雅：19 回合", r1["rounds"] == 19, str(r1["rounds"]))
    check("诺雅：7 只全存活", r1["alive_a"] == 7, str(r1["alive_a"]))

    # --- 5. 诺雅放 0 / 6 / 7 号空格同分（站位无所谓）---
    scores = []
    for cell in (0, 6, 7):
        lineup = [x for x in base if x[1] != "318792"] + [(cell, "321610")]
        scores.append(Battle(rules, stage, lineup, enemy, max_rounds=30,
                             attr_override={("A", "321610"): "神灵"}).score()["score"])
    check("诺雅 0/6/7 号格同分", len(set(scores)) == 1, str(scores))

    # --- 6. 开局触发：[集中·全体] 贴到同格（5 号格）的己阵精灵 ---
    b = Battle(rules, stage, base, enemy)
    for u in b.units:
        b._fire("battle_start", u)
    a5 = [u for u in b.by_side["A"] if u.cell == 5][0]
    check("阿瑞斯 [集中] 贴 5 号格", a5.focus_until is not None, a5.name)

    # --- 7. [命运渺远]：第 1 大回合开始，诺雅被沉默 ---
    b2 = Battle(rules, stage, own_nuoya, enemy,
                attr_override={("A", "321610"): "神灵"})
    for u in b2.units:
        b2._fire("battle_start", u)
    b2._apply_stage_rule()
    b2.round = 1
    b2._round_start()
    nuoya = [u for u in b2.by_side["A"] if u.sid == "321610"][0]
    check("命运渺远 压住诺雅通灵", nuoya.silence_until >= 1, str(nuoya.silence_until))

    # --- 8. 我自不休 4 条命（45% × 3 次复活）---
    b3 = Battle(rules, stage, own_nuoya, enemy,
                attr_override={("A", "321610"): "神灵"})
    r3 = b3.run()
    revives = sum(1 for line in b3.logs if "我自不休" in line and "复活" in line)
    check("我自不休 复活 3 次", revives == 3, str(revives))
    check("最终 7:0", r3["alive_a"] == 7 and r3["alive_b"] == 0, str(r3))

    # --- 9. 求解器：从截图阵出发能爬到 100 万+ 的最优解 ---
    from solve import Evaluator, hill_climb  # noqa: E402

    ev = Evaluator(rules, stage, enemy, attr_override={("A", "321610"): "神灵"})
    start = tuple(sorted(own_nuoya))
    st, res = hill_climb(start, ev)
    check("求解器爬到 >= 1009981", res["score"] >= 1009981, f"{res['score']} @ {st}")

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("全部通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())