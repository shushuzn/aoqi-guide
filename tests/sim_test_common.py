#!/usr/bin/env python3
"""sim 测试共用路径、断言与辅助函数。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM_DIR = os.path.join(ROOT, "sim")
if SIM_DIR not in sys.path:
    sys.path.insert(0, SIM_DIR)

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ok  " if cond else " FAIL ") + name + (f"  {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def tank(u, life=3e7):
    u.st["life"] = life
    u.hp = life


def finish() -> int:
    print()
    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("全部通过 ✓")
    return 0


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
