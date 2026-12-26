#!/usr/bin/env python3
"""aoqi-sim-profile.py：账号快照 → 模拟器面板/星神输入（仓库外）回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-sim-profile.py")
    spec = importlib.util.spec_from_file_location("aoqi_sim_profile_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_panels_filter_and_completeness():
    mod = load_mod()
    state = {"pets": [
        {"id": 1, "name": "[灵初]甲", "panel": {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6}},
        {"id": 2, "name": "[神运]乙", "panel": {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5}},
        {"id": 3, "name": "[星迹]丙", "panel": {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6}},
        {"id": 4, "name": "[灵初]丁", "panel": {"life": 0, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6}},
    ]}
    allp = mod.load_panels(state)
    assert set(allp) == {"1", "3"}, allp
    filt = mod.load_panels(state, ["灵初"])
    assert set(filt) == {"1"}, filt
    assert filt["1"] == {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6}
    print("  ok  实际面板导出：六维完整才导出、时代过滤、缺字段/0 值跳过")


def test_stargods_export_and_files():
    mod = load_mod()
    sg = {
        "collectedAt": "2026-01-01T00:00:00Z",
        "items": [
            {"id": 51, "name": "气吞山河", "starGodType": 4, "description": "增加初始气势"},
            {"id": 87, "name": "诛敌不息", "starGodType": 22, "description": "增加攻击伤害"},
        ],
        "pets": [
            {"id": 1, "slots": [
                {"index": 0, "state": 1, "defineId": 51, "level": 8, "quality": 5, "changeable": False},
                {"index": 1, "state": 0, "defineId": 87, "level": 6, "quality": 5},
            ]},
            {"id": 9, "slots": [{"index": 0, "state": 1, "defineId": 51, "level": 6, "quality": 5}]},
        ],
    }
    out = mod.load_stargods(sg, {"1"})
    assert set(out) == {"1"} and len(out["1"]) == 1, out
    sl = out["1"][0]
    assert sl["name"] == "气吞山河" and sl["defineId"] == 51 and sl["level"] == 8
    assert sl["starGodType"] == 4 and sl["description"] == "增加初始气势"

    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        sg_path = os.path.join(td, "sg.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"collectedAt": "2026-02-01T00:00:00Z", "pets": [
                {"id": 1, "name": "[灵初]甲", "panel": {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6}}
            ]}, f, ensure_ascii=False)
        with open(sg_path, "w", encoding="utf-8") as f:
            json.dump(sg, f, ensure_ascii=False)
        out_dir = os.path.join(td, "profile")
        res = mod.export_profile(state_path, sg_path, out_dir)
        assert res["panels"] == 1 and res["stargods"] == 1, res
        for name in ("panels.json", "stargods.json", "effects.json", "meta.json"):
            assert os.path.exists(os.path.join(out_dir, name)), name
        meta = json.load(open(os.path.join(out_dir, "meta.json"), encoding="utf-8"))
        assert meta["schema"] == "aoqi-sim-profile/1"
        ca = meta["cultivationAudit"]
        assert ca["panelSource"].startswith("battleProperty")
        assert "星轮属性" in ca["panelIncludes"] and ca["nonPanelUnmodeled"]
        assert "yuanhun" in ca["nonPanelModeled"]
    print("  ok  星神槽位导出与 profile 文件落盘")


def test_effects_only_non_panel_and_dedup():
    mod = load_mod()
    mods, skipped = mod.parse_nonstat_effects("伤害+5%，速度+10")
    assert mods == [("dealt", "伤害+5%", 0.05)], mods
    assert skipped == ["速度+10"], skipped
    mods, skipped = mod.parse_nonstat_effects("减伤+5%，超物攻、超魔攻+7200，超物防、超魔防+3600")
    assert mods == [("taken", "减伤+5%", -0.05)], mods
    assert "超物攻、超魔攻+7200" in skipped and "超物防、超魔防+3600" in skipped
    mods, skipped = mod.parse_nonstat_effects("超物攻+10000，速度+10")
    assert mods == [] and len(skipped) == 2, (mods, skipped)

    state = {"pets": [
        {"id": 1, "yuanhun": {"slots": [
            {"isActivateExclusive": True, "exclusiveId": 445,
             "exclusive": {"name": "增伤", "effectDesc": "伤害+5%，速度+10"}},
            {"isActivateExclusive": False, "exclusiveId": 999,
             "exclusive": {"name": "未激活", "effectDesc": "减伤+5%，速度+10"}},
        ]}},
        {"id": 2, "yuanhun": {"slots": [
            {"isActivateExclusive": True, "exclusiveId": 1,
             "exclusive": {"name": "纯属性", "effectDesc": "超物攻、超魔攻+7200，超物防、超魔防+3600"}},
        ]}},
    ]}
    eff, audit = mod.load_effects(state, {"1", "2"})
    assert set(eff) == {"1"}, eff
    assert eff["1"]["mods"] == [["dealt", 0.05]], eff
    assert all(m[0] != "speed" for m in eff["1"]["mods"])
    assert audit["activeYuanhunExclusives"] == 2
    assert "超物攻、超魔攻+7200" in audit["skippedStatLines"]
    print("  ok  非面板效果只导伤害/减伤，属性行跳过，未激活与重复不导出")


def main():
    test_panels_filter_and_completeness()
    test_stargods_export_and_files()
    test_effects_only_non_panel_and_dedup()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
