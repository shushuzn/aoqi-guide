#!/usr/bin/env python3
"""sim 自测：`python3 sim/test_sim.py`。

不依赖第三方库。断言：
  - 16 只精灵的规则完整性 + 引擎的机械行为（规则生效、开局触发、沉默、复活）；
  - 全灵初自动翻译（sim/translate.py → rules/lingchu.json）的结构与覆盖率；
  - 求解器支持外部输入我方候选池（--own / --own-file / 大池子池上爬山）。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import solve as solve_mod  # noqa: E402
import translate  # noqa: E402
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

    # --- 8. 全灵初自动翻译（sim/translate.py → sim/rules/lingchu.json）---
    lr = load_rules("lingchu")
    lsp = lr["spirits"]
    cov_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules", "lingchu_coverage.json")
    with open(cov_path, "r", encoding="utf-8") as f:
        cov = json.load(f)
    check("lingchu: 333 只灵初精灵", len(lsp) == 333, str(len(lsp)))
    check("lingchu: coverage total=333", cov["total"] == 333)
    check("lingchu: 有技能 311 只", cov["with_skills"] == 311, str(cov["with_skills"]))
    b = cov["basic_parse"]
    check("lingchu: 普攻+超杀 full ≥ 280", b["full"] >= 280, str(b))
    check("lingchu: basic 三类合计=total", b["full"] + b["partial"] + b["none"] == cov["total"])
    bad = []
    for sid, s in lsp.items():
        if not all(k in s for k in ("name", "attr", "role", "stats")):
            bad.append(sid)
            continue
        if not all(k in s["stats"] for k in ("life", "pa", "pd", "ma", "md", "speed")):
            bad.append(sid)
        if s["parse"]["status"] == "full":
            for kind in ("normal", "super"):
                sk = s.get(kind) or {}
                if sk.get("use") not in ("pa", "ma") or not (0.5 <= sk.get("mult", 0) <= 20) \
                        or not (1 <= sk.get("targets", 0) <= 9):
                    bad.append(sid)
                    break
    check("lingchu: 字段完整 + full 的普攻/超杀合法", not bad, str(bad[:5]))
    sk = translate.parse_attack("攻击1横排2位精灵，造成100%攻击伤害")
    check("translate: 横排2位 100% → targets=2 mode=row mult=1.0",
          bool(sk[0]) and sk[0].get("mode") == "row" and sk[0].get("targets") == 2 and sk[0].get("mult") == 1.0, str(sk))
    sk = translate.parse_attack("攻击3位精灵，造成600%伤害")
    check("translate: 3位 600% → mult=6.0", sk[0] == {"mult": 6.0, "targets": 3}, str(sk))
    check("translate: 敬请期待 → None", translate.parse_attack("敬请期待！")[0] is None)
    xj = lsp.get("322485")
    check("lingchu: 星绛 super mult=6.0", bool(xj) and xj.get("super", {}).get("mult") == 6.0,
          str(xj and xj.get("super")))
    nl = [s for s in lsp.values() if "奈非利塔" in s["name"] and s.get("triggers")]
    check("lingchu: 奈非利塔 抽到 mod_taken -0.6",
          any(any(d.get("op") == "mod_taken" and d.get("v") == -0.6 for t in s["triggers"] for d in t["do"])
              for s in nl), str(len(nl)))
    check("lingchu: 暗黑 318784 soul.threshold=12",
          lsp.get("318784", {}).get("soul", {}).get("threshold") == 12,
          str(lsp.get("318784", {}).get("soul")))
    playable = [sid for sid, s in lsp.items() if s.get("normal") and s.get("super")]
    rr = Battle(lr, {}, [(4, playable[0])], [(4, playable[1])], max_rounds=5).run()
    check("lingchu: 规则能直接跑 Battle", rr["winner"] in ("A", "B", "draw") and rr["rounds"] >= 1, str(rr))

    # --- 9. 求解器：我方候选池来自外部输入（不再写死 8 只）---
    cfg = solve_mod.make_configs(rules, stage)
    check("solve: 默认 8 选 7 → 3 个候选配置", len(cfg) == 3, str(len(cfg)))
    pool7 = [x for x in stage["own_pool"] if x != "321610"]
    cfg7 = solve_mod.make_configs(rules, stage, pool=pool7, slots=7)
    check("solve: 传入 7 只候选池 → 1 个配置", len(cfg7) == 1 and cfg7[0]["sids"] == tuple(pool7), str(len(cfg7)))
    check("solve: parse_enemy", solve_mod.parse_enemy("0:319150, 1:319059") == [(0, "319150"), (1, "319059")])
    try:
        solve_mod.validate_pool(lr, ["319774"], 1)
        unplayed_blocked = False
    except SystemExit:
        unplayed_blocked = True
    check("solve: 缺超杀规则的精灵被拦截", unplayed_blocked)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump({"own_pool": stage["own_pool"]}, tf)
        tmp = tf.name
    rc = solve_mod.main(["--own-file", tmp, "--restarts", "0", "--quiet"])
    os.unlink(tmp)
    check("solve: --own-file 跑通", rc == 0)
    big_pool = playable[:20]
    rc = solve_mod.main(["--rules", "lingchu", "--own", ",".join(big_pool), "--restarts", "1",
                         "--max-rounds", "5", "--quiet"])
    check("solve: 20 只候选池走池上爬山跑通", rc == 0)

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("全部通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())