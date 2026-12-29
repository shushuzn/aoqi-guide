#!/usr/bin/env python3
"""「全属性」不含速度的模型与关卡规则回归：`python3 tests/test_sim_all_attr.py`。"""
from __future__ import annotations

import glob
import json
import os
import sys

from sim_test_common import SIM_DIR, check, finish

sys.path.insert(0, SIM_DIR)
from engine import Battle, load_rules, load_stage  # noqa: E402


def main() -> int:
    bad = []
    for path in sorted(glob.glob(os.path.join(SIM_DIR, "models", "*.json"))):
        with open(path, encoding="utf-8") as f:
            model = json.load(f)
        skill_text = " ".join(str(s.get("effect") or "") for s in model.get("skills") or [])
        if "全属性" not in skill_text or "速度" in skill_text:
            continue
        for trig in model.get("triggers") or []:
            for op in trig.get("do") or []:
                if (isinstance(op, dict) and op.get("op") == "stat_add"
                        and isinstance(op.get("v"), dict) and "speed" in op["v"]):
                    bad.append((os.path.basename(path), op["v"].get("speed")))
    check("全属性技能模型不加 speed", not bad, str(bad))

    rules = load_rules("wen2")
    stage = load_stage("wen2")
    b = Battle(rules, dict(stage), [(0, "321902")], [(0, "321760")])
    u = b.by_side["A"][0]
    base = dict(u.st)
    b._apply_stage_rule()
    check("关卡规则全属性+600000 不加 speed", u.st["speed"] == base["speed"],
          f'{base["speed"]} -> {u.st["speed"]}')
    check("关卡规则全属性+600000 仍加生命与四维",
          abs(u.st["life"] - (base["life"] + 600000)) < 1
          and abs(u.st["pa"] - (base["pa"] + 600000)) < 1
          and abs(u.st["pd"] - (base["pd"] + 600000)) < 1)
    rules = load_rules()
    b2 = Battle(rules, {
        "enemy": [{"cell": 0, "sid": "6809"}],
        "enemy_chance": {"6809": {"hit_rate": 5.0, "block_rate": 5.0,
                                  "anti_crit_rate": 5.0, "crit_rate": 5.0}},
    }, [(0, "318910")], [(0, "6809")])
    eu = b2.by_side["B"][0]
    check("enemy_chance 注入敌方概率", all(eu.chance.get(k) == 5.0 for k in
          ("hit_rate", "block_rate", "anti_crit_rate", "crit_rate")), str(eu.chance))
    check("enemy_build 记录 chance 字段",
          sorted(b2.enemy_build["6809"].get("chance_fields") or [])
          == ["anti_crit_rate", "block_rate", "crit_rate", "hit_rate"],
          str(b2.enemy_build.get("6809")))
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
