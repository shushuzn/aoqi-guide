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
        for name in ("panels.json", "stargods.json", "astrolabe.json", "yuanhun.json",
                     "effects.json", "meta.json"):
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



def test_astrolabe_chance_and_definition():
    mod = load_mod()
    raw = "0:1|1:1#96:1:0|1:1#85:1:1|1:1#70:1:1|1:1#94:1:1|298:0:0"
    slots = mod.parse_astrolabe_raw(raw)
    twinkled = [x["defineId"] for x in slots if x["isTwinkled"]]
    assert twinkled == [85, 70, 94], twinkled
    assert slots[0]["isLighted"] and not slots[0]["isTwinkled"]

    chance, rest = mod.parse_chance_props("暴击率+0.15#格挡率+0.2#抵抗之力+76#生命率+0.2")
    assert chance == {"crit_rate": 0.15, "block_rate": 0.2}, chance
    assert rest == ["抵抗之力+76", "生命率+0.2"], rest

    cfg = mod._normalize_config_map([
        {"defineId": 85, "name": "星运·格挡防暴", "exclusive": "0",
         "twinkleBuff": "格挡率+24%，防暴率+24%",
         "twinkleProps": "格挡率+0.24#防暴率+0.24"},
        {"defineId": 70, "name": "星运·暴击Ⅱ", "exclusive": "0",
         "basicBuff": "全属性率+0.02", "twinkleBuff": "暴击率+45%",
         "twinkleProps": "暴击率+0.45"},
        {"defineId": 94, "name": "星运·生命Ⅰ", "exclusive": "0",
         "basicBuff": "全属性率+0.02", "twinkleBuff": "生命+20%",
         "twinkleProps": "生命率+0.2"},
        {"defineId": 352, "name": "星灵·命中与抵抗", "exclusive": "0",
         "twinkleBuff": "命中率+60%，[抵抗之力]+60点",
         "twinkleProps": "命中率+0.60#抵抗之力+60"},
        {"defineId": 354, "name": "星灵·破击", "exclusive": "0",
         "twinkleBuff": "破击率+60%", "twinkleProps": "破击率+0.60"},
    ])
    state = {"pets": [
        {"id": 1, "astrolabe": {"raw": raw}},
        {"id": 2, "astrolabe": {"raw": "0:1|1:0#357:0:0|1:0#350:0:0|1:0#352:0:0|1:0#354:0:0|370:0:0"}},
    ]}
    out, audit = mod.load_astrolabe(
        state, cfg,
        raw_meta={"1": {"hasAstrolabeBreakthrough": True, "astrolabeMaxTwinkleCounts": 3}},
        keep_sids={"1", "2"},
    )
    a = out["1"]
    assert [t["defineId"] for t in a["selected"]] == [85, 70, 94], a
    # 70 暴击 + 85 格挡/防暴；94 的生命率已在面板里，不进入 chance
    assert a["chance"] == {"block_rate": 0.24, "anti_crit_rate": 0.24, "crit_rate": 0.45}, a["chance"]
    assert a["breakthrough"] is True and a["twinkleCount"] == 3
    assert a["maxTwinkleCount"] == 3
    # 候选集：全部已点亮资深星迹（96 缺定义被跳过），供星轨搜索选择
    assert [c["defineId"] for c in a["candidates"]] == [85, 70, 94], a["candidates"]
    assert all(c.get("chainIndex") is not None and c.get("slotIndex") is not None
               for c in a["candidates"])
    assert "生命率+0.2" in audit["skippedPanelProps"]
    # 未选中的星迹不参与战斗；没有选中星迹的精灵 chance 为空，未点亮星迹也不进候选
    assert out["2"]["selected"] == [] and out["2"]["chance"] == {}
    assert out["2"]["candidates"] == []

    # 星迹专属/抵抗之力：概率属性入 chance，其余进 unmodeled，不臆造数值
    cfg2 = mod._normalize_config_map([
        {"defineId": 352, "name": "星灵·命中与抵抗", "exclusive": "0",
         "twinkleBuff": "命中率+60%，[抵抗之力]+60点",
         "twinkleProps": "命中率+0.60#抵抗之力+60"},
        {"defineId": 354, "name": "星灵·破击", "exclusive": "0",
         "twinkleBuff": "破击率+60%", "twinkleProps": "破击率+0.60"},
    ])
    st2 = {"pets": [{"id": 3, "astrolabe": {"raw": "0:1|1:1#352:1:1|1:1#354:1:1|370:0:0"}}]}
    o2, a2 = mod.load_astrolabe(st2, cfg2, keep_sids={"3"})
    assert o2["3"]["chance"] == {"hit_rate": 0.6, "pierce_rate": 0.6}, o2["3"]
    assert any("抵抗之力+60" in (t.get("unmodeled") or []) for t in o2["3"]["selected"])
    assert "抵抗之力+60" in a2["unmodeledProps"]
    print("  ok  星轨：只取选中星迹、概率属性入 chance、生命率/抵抗之力不重复或臆造")


def test_yuanhun_grades_chance():
    mod = load_mod()
    badge = mod._normalize_config_map([
        {"defineId": 611, "name": "神攻·夯实基础", "type": 0, "l": [
            {"level": 5, "name": "5级神攻·夯实基础",
             "effectDesc": "超物攻、超魔攻+32400，生命+43200",
             "propsStr": "超物攻+32400#超魔攻+32400#生命+43200"}]},
        {"defineId": 612, "name": "神攻·锤炼技巧", "type": 0, "l": [
            {"level": 5, "name": "5级神攻·锤炼技巧",
             "effectDesc": "暴击率+15%，防暴率、命中率、闪避率、破击率、格挡率+20%，[抵抗之力]+76点，[强化之力]+80点",
             "propsStr": "暴击率+0.15#防暴率+0.2#命中率+0.2#闪避率+0.2#破击率+0.2#格挡率+0.2#抵抗之力+76#强化之力+80"}]},
    ])
    state = {"pets": [{"id": 1, "yuanhun": {"raw": "611:5#445:1|612:5#446:1", "slots": [
        {"jobId": 611, "jobLevel": 5, "exclusiveId": 445, "isActivateExclusive": True},
        {"jobId": 612, "jobLevel": 5, "exclusiveId": 446, "isActivateExclusive": True},
    ]}}]}
    out, audit = mod.load_yuanhun_grades(state, badge, keep_sids={"1"})
    y = out["1"]
    assert len(y["slots"]) == 2 and y["slots"][0]["chance"] == {}
    assert y["slots"][1]["jobName"] == "神攻·锤炼技巧" and y["slots"][1]["jobLevel"] == 5
    assert y["chance"] == {"crit_rate": 0.15, "anti_crit_rate": 0.2, "hit_rate": 0.2,
                           "dodge_rate": 0.2, "pierce_rate": 0.2, "block_rate": 0.2}, y["chance"]
    assert "超物攻+32400" in audit["skippedPanelProps"]
    assert "抵抗之力+76" in audit["unmodeledProps"] and "强化之力+80" in audit["unmodeledProps"]
    assert all("抵抗之力" not in "".join(sl["modeled"]) for sl in y["slots"])
    print("  ok  元魂等阶：等阶 chance 入 effects 口径、六维属性跳过、抵抗/强化之力记审计")


def test_export_profile_with_astrolabe_and_yuanhun():
    mod = load_mod()
    state = {"collectedAt": "2026-02-01T00:00:00Z", "pets": [{
        "id": 1, "name": "[灵初]甲",
        "panel": {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6},
        "astrolabe": {"raw": "0:1|1:1#70:1:1|1:1#94:1:1|298:0:0"},
        "yuanhun": {"raw": "611:5#445:1|612:5#446:0", "slots": [
            {"jobId": 611, "jobLevel": 5, "exclusiveId": 445, "isActivateExclusive": True,
             "exclusive": {"name": "增伤", "effectDesc": "伤害+5%，速度+10", "propsStr": "速度+10"}},
            {"jobId": 612, "jobLevel": 5, "exclusiveId": 446, "isActivateExclusive": False,
             "exclusive": {"name": "未激活", "effectDesc": "减伤+5%"}},
        ]},
    }]}
    astro_cfg = mod._normalize_config_map([
        {"defineId": 70, "name": "星运·暴击Ⅱ", "exclusive": "0", "twinkleBuff": "暴击率+45%",
         "twinkleProps": "暴击率+0.45"},
        {"defineId": 94, "name": "星运·生命Ⅰ", "exclusive": "0", "twinkleBuff": "生命+20%",
         "twinkleProps": "生命率+0.2"},
    ])
    badge_cfg = mod._normalize_config_map([
        {"defineId": 611, "name": "神攻·夯实基础", "type": 0, "l": [
            {"level": 5, "effectDesc": "超物攻+32400", "propsStr": "超物攻+32400"}]},
        {"defineId": 612, "name": "神攻·锤炼技巧", "type": 0, "l": [
            {"level": 5, "effectDesc": "暴击率+15%", "propsStr": "暴击率+0.15#抵抗之力+76"}]},
    ])
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        raw_path = os.path.join(td, "raw.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump({"value": [{"id": 1, "hasAstrolabeBreakthrough": False,
                                  "astrolabeMaxTwinkleCounts": 2}]}, f)
        out_dir = os.path.join(td, "profile")
        res = mod.export_profile(state_path, None, out_dir, eras=["灵初"],
                                 astrolabe_config=astro_cfg, badge_config=badge_cfg,
                                 raw_pets_path=raw_path)
        assert res["astrolabe"] == 1 and res["yuanhun"] == 1 and res["effects"] == 1, res
        eff = json.load(open(os.path.join(out_dir, "effects.json"), encoding="utf-8"))["1"]
        assert eff["mods"] == [["dealt", 0.05]], eff
        assert eff["chance"] == {"crit_rate": 0.6}, eff  # 星迹 45% + 元魂等阶 15%，不含生命率/六维
        assert eff["flags"] == {"抵抗之力": 76}, eff  # 元魂等阶明示的抵抗之力原值导出为 flag
        astro = json.load(open(os.path.join(out_dir, "astrolabe.json"), encoding="utf-8"))["1"]
        assert len(astro["selected"]) == 2 and astro["chance"] == {"crit_rate": 0.45}, astro
        assert [c["defineId"] for c in astro["candidates"]] == [70, 94], astro["candidates"]
        yh = json.load(open(os.path.join(out_dir, "yuanhun.json"), encoding="utf-8"))["1"]
        assert yh["slots"][1]["jobLevel"] == 5 and yh["chance"] == {"crit_rate": 0.15}, yh
        meta = json.load(open(os.path.join(out_dir, "meta.json"), encoding="utf-8"))
        assert meta["counts"]["astrolabe"] == 1 and meta["counts"]["yuanhun"] == 1
        assert any("chance" in x for x in meta["cultivationAudit"]["nonPanelModeled"]["astrolabe"])
        assert meta["cultivationAudit"]["astrolabeAudit"]["selectedTraceCount"] == 2
    print("  ok  profile 导出星轨/元魂等阶与 chance 汇总，且不与面板属性重复")

    # 账号实例 id 映射到模型/图鉴 sid：真实精灵名应输出 317791，而不是实例 id 25
    state2 = {"pets": [{
        "id": 25, "name": "[神运]虚构之神·奈非利塔", "attr": "神无极",
        "panel": {"life": 100, "pa": 2, "pd": 3, "ma": 4, "md": 5, "speed": 6},
        "astrolabe": {"raw": "0:1|1:1#70:1:1|1:1#94:1:1|298:0:0"},
        "yuanhun": {"raw": "611:5#445:1|612:5#446:0", "slots": [
            {"jobId": 611, "jobLevel": 5, "exclusiveId": 445, "isActivateExclusive": True,
             "exclusive": {"name": "增伤", "effectDesc": "伤害+5%", "propsStr": "生命+10"}},
            {"jobId": 612, "jobLevel": 5, "exclusiveId": 446, "isActivateExclusive": False,
             "exclusive": {"name": "未激活", "effectDesc": "减伤+5%"}},
        ]},
    }]}
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state2, f, ensure_ascii=False)
        out_dir = os.path.join(td, "profile2")
        res = mod.export_profile(state_path, None, out_dir, eras=["神运"],
                                 astrolabe_config=astro_cfg, badge_config=badge_cfg)
        panels2 = json.load(open(os.path.join(out_dir, "panels.json"), encoding="utf-8"))
        astro2 = json.load(open(os.path.join(out_dir, "astrolabe.json"), encoding="utf-8"))
        yh2 = json.load(open(os.path.join(out_dir, "yuanhun.json"), encoding="utf-8"))
        meta2 = json.load(open(os.path.join(out_dir, "meta.json"), encoding="utf-8"))
        assert set(panels2) == {"317791"} and set(astro2) == {"317791"} and set(yh2) == {"317791"}, res
        assert meta2["sidMapping"]["mappedCount"] == 1 and meta2["sidMapping"]["unmapped"] == []
    print("  ok  profile 把账号宠物实例 id 映射为模型 sid（非实例 id）")

def main():
    test_panels_filter_and_completeness()
    test_stargods_export_and_files()
    test_effects_only_non_panel_and_dedup()
    test_astrolabe_chance_and_definition()
    test_yuanhun_grades_chance()
    test_export_profile_with_astrolabe_and_yuanhun()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
