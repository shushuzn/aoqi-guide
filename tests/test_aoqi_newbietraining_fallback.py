#!/usr/bin/env python3
"""逐梦之途启发式失败后本地模拟回退的离线测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-newbietraining-fallback.py")


_MOD = None


def load_mod():
    global _MOD
    if _MOD is not None:
        return _MOD
    spec = importlib.util.spec_from_file_location("aoqi_newbietraining_fallback", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _MOD = mod
    return mod


def sample_enemy_team():
    return {
        "ok": True,
        "teamId": 33258,
        "pose": [
            {"slot": 1, "raw": "-1", "pet": None},
            {"slot": 2, "raw": "6", "pet": {
                "raceId": 7078, "name": "[灵初]终愿希望·夏因", "attr": "神无极"}},
            {"slot": 4, "raw": "2", "pet": {
                "raceId": 6833, "name": "[灵初]澄辉龙魂·光明王", "attr": "神光"}},
        ],
    }


def sample_raw_br():
    return {
        "bi": 9001,
        "win": 1,
        "or": {"team": [
            {"players": [{"nn": "me", "cts": [{"id": 1, "raceId": 6486, "name": "[灵初]极睿知渊·哆啦", "attr": "神水",
                  "maxHp": 3000000, "hp": 3000000, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [
                {"id": 100002, "raceId": 7078, "name": "[灵初]终愿希望·夏因", "attr": "23",
                 "maxHp": 1234567, "hp": 1234567, "vigour": 130, "x": 1, "y": 0, "bfs": "500073"},
                {"id": 100003, "raceId": 6833, "name": "[灵初]澄辉龙魂·光明王", "attr": "23",
                 "maxHp": 2345678, "hp": 2345678, "vigour": 50, "x": 0, "y": 1, "bfs": ""},
            ]}]},
        ]},
        "fr": [{"rl": [{"csn": 1}, {"csn": 2}]}],
    }


def test_stage_draft_includes_log_only_enemy():
    mod = load_mod()
    units, missing = mod.resolve_enemy_models(mod.normalize_enemy_pose(sample_enemy_team()))
    assert not missing
    br = sample_raw_br()
    br["or"]["team"][1]["players"][0]["cts"].append({
        "id": 100009, "raceId": 6862, "name": "[灵初]无终轮回·正理", "attr": "23",
        "maxHp": 3456789, "hp": 3456789, "vigour": 100, "x": 1, "y": 0, "bfs": "",
    })
    obs = mod.extract_enemy_observations(br)
    merged, extras, extra_missing = mod.merge_log_only_enemies(units, obs)
    assert not extra_missing and len(extras) == 1
    assert extras[0]["sid"] == "6862" and extras[0]["cell"] == 1 and extras[0]["source"] == "server_br"
    assert len(merged) == 3
    ctx = {"stageId": "newbietraining-m6n45l3", "mapId": 6, "nodeId": 45,
           "levelIndex": 3, "nodeName": "精英1-无敌进化", "enemyTeamId": 33258}
    stage, diffs = mod.build_stage_draft(ctx["stageId"], ctx, merged, obs)
    assert len(stage["enemy"]) == 3
    assert sum(1 for e in stage["enemy"] if e["cell"] == 1) == 2, "日志额外单位允许与配置单位同格"
    assert stage["enemy_panel"]["6862"]["life"] == 3456789
    assert stage["enemy_flags"]["6862"]["回气储备"] == 1
    assert stage["enemy_contracts"] == [{"sid": "6862", "owner": "7078"}]
    assert any(d["sid"] == "6862" and d["field"] == "enemy_panel.life" for d in diffs)
    print("  ok  关卡草稿补入服务端日志额外敌方单位")


def test_name_map_prefers_non_enemy_and_opening_super_flag():
    mod = load_mod()
    names = mod.build_model_name_map()
    assert names.get("[灵初]御鼎龙尊·圣主") == "319497"
    assert names.get("[灵初]御界次元·龙尊") == "319314"
    units, missing = mod.resolve_enemy_models(mod.normalize_enemy_pose(sample_enemy_team()))
    assert not missing
    assert [u["sid"] for u in units] == ["7078", "6833"], units
    br = sample_raw_br()
    br["fr"] = [{"rl": [{"pr": 1, "cti": 1, "cci": 100003, "si": 206953}]}]
    obs = mod.extract_enemy_observations(br)
    stage, diffs = mod.build_stage_draft("s", {"stageId": "s"}, units, obs, log_br=br)
    # 初始气势 50 < 100，但日志首次动作是超杀 → 回气储备=1
    assert stage["enemy_flags"]["6833"]["回气储备"] == 1
    assert any(d["sid"] == "6833" and "首次动作超杀" in d["source"] for d in diffs)
    print("  ok  同名模型优先非敌方版本与低气势首动超杀回气储备")


def test_observe_first_actions_uses_main_actions_only():
    mod = load_mod()
    br = sample_raw_br()
    br["fr"] = [{"rl": [
        {"pr": 1, "cti": 1, "cci": 100003, "si": 206953, "seqb": [100002, 100003]},
        {"pr": 2, "cti": 1, "cci": 100002, "si": 106953, "seqb": [100003]},
        {"pr": 3, "cti": 1, "cci": 100003, "si": 106953, "seqb": []},
    ]}]
    first = mod.observe_first_actions(br)
    assert first[1][100002]["kind"] == "normal"
    assert first[1][100003]["kind"] == "normal", "额外的超杀出手不能冒充首次主行动"
    print("  ok  首次行动只统计主行动（排除额外超杀）")


def test_calibrate_existing_stage_and_validation():
    mod = load_mod()
    units, missing = mod.resolve_enemy_models(mod.normalize_enemy_pose(sample_enemy_team()))
    assert not missing
    br_first = sample_raw_br()
    br_first["fr"] = [{"rl": [
        {"pr": 1, "cci": 100002, "si": 206953},
        {"pr": 1, "cci": 1, "si": 106486},
    ]}]
    br_first["or"]["team"][1]["players"][0]["cts"][0]["shp"] = 111222
    obs = mod.extract_enemy_observations(br_first)
    own_obs = mod.extract_own_observations(br_first)
    sid1 = units[0]["sid"]
    existing = {"id": "s", "enemy": [{"cell": 1, "sid": sid1}],
                "enemy_panel": {sid1: {"life": 1, "pa": 999}}, "enemy_flags": {},
                "enemy_stargod_mode": "official_max"}
    stage, diffs = mod.calibrate_existing_stage(existing, units, obs, own_obs, log_br=br_first)
    assert stage["enemy_panel"][sid1]["life"] == 1234567
    assert stage["enemy_panel"][sid1]["pa"] == 999, "日志没有的攻防字段必须保留"
    assert stage["enemy_flags"][sid1]["回气储备"] == 1
    assert "turn_mode" not in stage["rule"] and "cycle_first_side" not in stage["rule"]
    assert "enemy_stargod_mode" not in stage
    assert stage["enemy_initial_vigour"] == {sid1: 130, units[1]["sid"]: 50}
    assert stage["enemy_initial_shield"] == {sid1: 111222}
    assert stage["own_initial_vigour"] == {"318832": 130}
    assert any(d["field"] == "enemy_flags.回气储备" and d["sid"] == sid1 for d in diffs)
    assert any(d["field"] == "enemy.raceId" and d["sid"] == sid1 for d in diffs)
    assert any(d["field"] == "enemy" and d["sid"] == units[1]["sid"] for d in diffs)
    assert any(d["field"] == "enemy_stargod_mode" and d["before"] == "official_max" and d["after"] is None for d in diffs)
    assert any(d["field"] == "own_initial_vigour" and d["sid"] == "318832" for d in diffs)
    # 旧校准写坏的 cycle 口径必须改回默认 all，并移除 pr 推断的 cycle_first_side
    existing_cycle = json.loads(json.dumps(existing, ensure_ascii=False))
    existing_cycle["rule"] = {"type": "newbietraining", "turn_mode": "cycle", "cycle_first_side": "A"}
    stage2, diffs2 = mod.calibrate_existing_stage(existing_cycle, units, obs, own_obs, log_br=br_first)
    assert stage2["rule"]["turn_mode"] == "all" and "cycle_first_side" not in stage2["rule"]
    assert any(d["field"] == "rule.turn_mode" and d["before"] == "cycle" and d["after"] == "all" for d in diffs2)
    assert any(d["field"] == "rule.cycle_first_side" and d["before"] == "A" and d["after"] is None for d in diffs2)
    for bad in ({}, {"pose": []}, {"pose": [{"slot": 1, "pet": None}]}):
        try:
            mod.normalize_enemy_pose(bad)
        except mod.FallbackError:
            pass
        else:
            raise AssertionError(f"非法敌队 JSON 应报错：{bad}")
    print("  ok  已有本地关卡按日志校准并保留未观测字段")


def test_battle_log_enemy_build_inference():
    """伤害反推：按引擎公式与属性/暴击/格挡修正反解敌方攻防，样本不足不写字段。"""
    mod = load_mod()
    sys_path = os.path.join(ROOT, "sim")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    from engine import elem_mult

    own_sid, enemy_sid = "318910", "6809"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    own_panel = {own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                           "ma": 100000, "md": 500000, "speed": 100}}
    fd, panel_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    with open(panel_path, "w", encoding="utf-8") as f:
        json.dump(own_panel, f)
    enemy_def, enemy_atk = 300000.0, 800000.0
    own_atk, own_def = own_panel[own_sid]["pa"], own_panel[own_sid]["pd"]
    own_mult = float(own_model["normal"]["mult"])
    enemy_mult = float(enemy_model["normal"]["mult"])
    own_skill = int(str(own_model["normal"].get("id") or 106510))
    if str(own_skill) != "106510":
        own_skill = 106510
    enemy_skill = 106809
    k_oe = elem_mult(own_model["attr"], enemy_model["attr"])
    k_eo = elem_mult(enemy_model["attr"], own_model["attr"])
    dmg_own = ((own_atk - enemy_def) * own_mult + 0.05 * own_atk) * k_oe
    dmg_enemy = ((enemy_atk - own_def) * enemy_mult + 0.05 * enemy_atk) * k_eo
    br = {
        "bi": 9002, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{
                "id": 1, "raceId": 6510, "name": own_model["name"], "attr": "26",
                "maxHp": 1000000, "hp": 1000000, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{
                "id": 2, "raceId": 6809, "name": enemy_model["name"], "attr": "23",
                "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]},
        "fr": [{"rl": [
            {"cti": 0, "cci": 1, "si": own_skill,
             "trl": [{"tti": 1, "tci": 2, "ishit": True, "isIm": False,
                      "iscr": False, "isbl": False, "tn": {"att_hps": str(-int(dmg_own)), "ahp": 1000000}}]},
            {"cti": 1, "cci": 2, "si": enemy_skill,
             "trl": [{"tti": 0, "tci": 1, "ishit": True, "isIm": False,
                      "iscr": False, "isbl": False, "tn": {"att_hps": str(-int(dmg_enemy)), "ahp": 1000000}}]},
        ]} for _ in range(3)],
    }
    obs = mod.extract_enemy_observations(br)
    own_obs = mod.extract_own_observations(br)
    stage = {"enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 6809}],
             "enemy_panel": {enemy_sid: {"life": 2000000}}}
    out, diffs = mod.infer_enemy_build_from_battle_log(stage, obs, own_obs, br, panel_path)
    os.unlink(panel_path)
    panel = out["enemy_panel"][enemy_sid]
    assert abs(panel["pd"] - enemy_def) <= 2, panel
    assert abs(panel["pa"] - enemy_atk) <= 2, panel
    fields = out["enemy_inference"]["units"][enemy_sid]["fields"]
    assert fields["pd"]["samples"] == 3 and fields["pa"]["samples"] == 3
    assert out["enemy_inference"]["units"][enemy_sid]["status"] == "battle_log_inferred"
    assert any(d["field"] == "enemy_panel.pd" for d in diffs)
    assert any(d["field"] == "enemy_panel.pa" for d in diffs)
    assert any("speed" in x for x in out["enemy_inference"]["units"][enemy_sid]["unmodeled"])
    print("  ok  战斗日志伤害反推敌方攻防并写入 enemy_inference 审计")


def test_infer_enemy_single_sample_opt_in():
    """单次命中样本默认不采纳；显式 allow_single_sample 时以单样本反推并标 method。"""
    mod = load_mod()
    sys_path = os.path.join(ROOT, "sim")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    from engine import elem_mult
    own_sid, enemy_sid = "318910", "6809"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    own_panel = {own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                           "ma": 100000, "md": 500000, "speed": 100}}
    fd, panel_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    json.dump(own_panel, open(panel_path, "w", encoding="utf-8"))
    enemy_def, enemy_atk = 300000.0, 800000.0
    own_atk, own_def = own_panel[own_sid]["pa"], own_panel[own_sid]["pd"]
    own_mult = float(own_model["normal"]["mult"])
    enemy_mult = float(enemy_model["normal"]["mult"])
    dmg_own = ((own_atk - enemy_def) * own_mult + 0.05 * own_atk) * elem_mult(own_model["attr"], enemy_model["attr"])
    dmg_enemy = ((enemy_atk - own_def) * enemy_mult + 0.05 * enemy_atk) * elem_mult(enemy_model["attr"], own_model["attr"])
    br = {
        "bi": 9003, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{"id": 1, "raceId": 6510, "name": own_model["name"], "attr": "26",
                                    "maxHp": 1000000, "hp": 1000000, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 6809, "name": enemy_model["name"], "attr": "23",
                                    "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]},
        "fr": [{"rl": [
            {"cti": 0, "cci": 1, "si": 106510,
             "trl": [{"tti": 1, "tci": 2, "ishit": True, "isIm": False, "iscr": False, "isbl": False,
                      "tn": {"att_hps": str(-int(dmg_own)), "ahp": 1000000}}]},
            {"cti": 1, "cci": 2, "si": 106809,
             "trl": [{"tti": 0, "tci": 1, "ishit": True, "isIm": False, "iscr": False, "isbl": False,
                      "tn": {"att_hps": str(-int(dmg_enemy)), "ahp": 1000000}}]},
        ]}],
    }
    obs = mod.extract_enemy_observations(br)
    own_obs = mod.extract_own_observations(br)
    stage = {"enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 6809}],
             "enemy_panel": {enemy_sid: {"life": 2000000}}}
    strict, _ = mod.infer_enemy_build_from_battle_log(stage, obs, own_obs, br, panel_path)
    assert "pd" not in strict["enemy_panel"][enemy_sid]
    assert "pa" not in strict["enemy_panel"][enemy_sid]
    loose, _ = mod.infer_enemy_build_from_battle_log(
        stage, obs, own_obs, br, panel_path, allow_single_sample=True)
    panel = loose["enemy_panel"][enemy_sid]
    assert abs(panel["pd"] - enemy_def) <= 2 and abs(panel["pa"] - enemy_atk) <= 2, panel
    fields = loose["enemy_inference"]["units"][enemy_sid]["fields"]
    assert fields["pd"]["method"] == "damage_inversion_single_sample"
    assert fields["pa"]["method"] == "damage_inversion_single_sample"
    os.unlink(panel_path)
    print("  ok  单样本伤害反推默认关闭，显式开启后采纳并标 method")


def test_enemy_chance_lower_bounds_from_battle_log():
    """按战报命中/暴击/格挡结果反推敌方概率下界并写入 enemy_chance。"""
    mod = load_mod()
    sys_path = os.path.join(ROOT, "sim")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    own_sid, enemy_sid = "318910", "6809"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    own_panel = {own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                           "ma": 100000, "md": 500000, "speed": 100}}
    fd, panel_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    with open(panel_path, "w", encoding="utf-8") as f:
        json.dump(own_panel, f)
    own_skill = 106510
    enemy_skill = 106809
    br = {
        "bi": 9003, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{
                "id": 1, "raceId": 6510, "name": own_model["name"], "attr": "26",
                "maxHp": 1000000, "hp": 1000000, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{
                "id": 2, "raceId": 6809, "name": enemy_model["name"], "attr": "23",
                "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]},
        "fr": [{"rl": [
            {"cti": 0, "cci": 1, "si": own_skill,
             "trl": [{"tti": 1, "tci": 2, "ishit": True, "isIm": False,
                      "iscr": False, "isbl": True, "tn": {"att_hps": "-100000", "ahp": 1900000}}]},
            {"cti": 1, "cci": 2, "si": enemy_skill,
             "trl": [{"tti": 0, "tci": 1, "ishit": True, "isIm": False,
                      "iscr": True, "isbl": False, "tn": {"att_hps": "-100000", "ahp": 900000}}]},
        ]} for _ in range(3)],
    }
    obs = mod.extract_enemy_observations(br)
    own_obs = mod.extract_own_observations(br)
    own_chance = {own_sid: {"dodge_rate": 0.5, "anti_crit_rate": 0.7,
                            "crit_rate": 0.8, "pierce_rate": 0.9}}
    stage = {"enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 6809}],
             "enemy_panel": {enemy_sid: {"life": 2000000}}}
    out, diffs = mod.infer_enemy_build_from_battle_log(
        stage, obs, own_obs, br, panel_path, own_chance=own_chance)
    os.unlink(panel_path)
    ch = out["enemy_chance"][enemy_sid]
    assert abs(ch["hit_rate"] - 0.51) < 1e-6, ch
    assert abs(ch["crit_rate"] - 0.71) < 1e-6, ch
    assert abs(ch["anti_crit_rate"] - 0.81) < 1e-6, ch
    assert abs(ch["block_rate"] - 0.91) < 1e-6, ch
    fields = out["enemy_inference"]["units"][enemy_sid]["fields"]
    assert fields["chance.hit_rate"]["lowerBound"] is True
    assert any(d["field"] == "enemy_chance.hit_rate" for d in diffs)
    print("  ok  战报结果反推敌方概率下界并写入 enemy_chance 审计")


def test_lethal_damage_infers_attack_lower_bound_and_opening():
    """敌方击杀己方的伤害只反推攻击力下界；进场前变身写入 opening/model_gaps。"""
    mod = load_mod()
    sys_path = os.path.join(ROOT, "sim")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    from engine import elem_mult
    from log_events import extract_opening_actions, opening_model_gaps
    own_sid, enemy_sid = "318910", "6809"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    own_panel = {own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                           "ma": 100000, "md": 500000, "speed": 100}}
    fd, panel_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    json.dump(own_panel, open(panel_path, "w", encoding="utf-8"))
    enemy_atk = 800000.0
    own_def = own_panel[own_sid]["pd"]
    enemy_mult = float(enemy_model["normal"]["mult"])
    k_eo = elem_mult(enemy_model["attr"], own_model["attr"])
    dmg_enemy = ((enemy_atk - own_def) * enemy_mult + 0.05 * enemy_atk) * k_eo
    br = {
        "bi": 9010, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{"id": 153, "raceId": 6510, "name": own_model["name"], "attr": "26",
                                    "maxHp": 1000000, "hp": 0, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 6809, "name": enemy_model["name"], "attr": "23",
                                    "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]},
        "fr": [{"rl": [
            {"orrt": 2, "si": None, "trl": [{"tci": 153, "tpn": own_model["name"],
                                              "tn": {"ahp": 900000, "rl": [
                                                  {"cu": "200713", "or": 6510, "of": 6510,
                                                   "cf": 9999, "cr": 9999, "o": 1, "t": 1}]}}]},
            {"cti": 1, "cci": 2, "si": 106809,
             "trl": [{"tti": 0, "tci": 153, "ishit": True, "isIm": False,
                      "iscr": False, "isbl": False,
                      "tn": {"att_hps": str(-int(dmg_enemy)), "ahp": 0}}]},
        ]}],
    }
    obs = mod.extract_enemy_observations(br)
    own_obs = mod.extract_own_observations(br)
    stage = {"enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 6809}],
             "enemy_panel": {enemy_sid: {"life": 2000000}}}
    out, _diffs = mod.infer_enemy_build_from_battle_log(stage, obs, own_obs, br, panel_path)
    os.unlink(panel_path)
    panel = out["enemy_panel"][enemy_sid]
    assert "pa" not in panel and panel.get("min_pa", 0) >= int(enemy_atk) - 2, panel
    fields = out["enemy_inference"]["units"][enemy_sid]["fields"]
    assert fields["min_pa"]["method"] == "damage_inversion_lethal_lower_bound"
    assert fields["min_pa"]["lowerBound"] is True
    assert any("min_pa" in x for x in out["enemy_inference"]["units"][enemy_sid]["unmodeled"])
    opening = extract_opening_actions(br)
    assert opening["available"] and len(opening["transforms"]) == 1
    assert opening["transforms"][0]["side"] == "A" and str(opening["transforms"][0]["toRace"]) == "9999"
    gaps = opening_model_gaps(opening, os.path.join(ROOT, "sim", "models"))
    assert any(g["kind"] == "opening_transform_model_missing" for g in gaps), gaps
    print("  ok  致死伤害反推 min_pa 下界；orrt=2 进场变身解析为 model_gaps")


def test_lethal_damage_infers_attack_lower_bound_deducts_dealt_bonus():
    """致死伤害反推攻击下界时扣除攻击方 battle_start mod_dealt 增伤（玄皇 +40%）。"""
    mod = load_mod()
    sys_path = os.path.join(ROOT, "sim")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    from engine import elem_mult
    own_sid, enemy_sid = "318910", "320229"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    bonus, sources = mod._model_battle_start_dealt_bonus(enemy_model)
    assert abs(bonus - 0.4) < 1e-9 and any("0.4" in x for x in sources), (bonus, sources)
    own_panel = {own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                           "ma": 100000, "md": 500000, "speed": 100}}
    fd, panel_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    json.dump(own_panel, open(panel_path, "w", encoding="utf-8"))
    enemy_atk = 800000.0
    own_def = own_panel[own_sid]["pd"]
    enemy_mult = float(enemy_model["normal"]["mult"])
    k_eo = elem_mult(enemy_model["attr"], own_model["attr"])
    dmg_enemy = ((enemy_atk - own_def) * enemy_mult + 0.05 * enemy_atk) * k_eo * (1.0 + bonus)
    br = {
        "bi": 9011, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{"id": 153, "raceId": 6510, "name": own_model["name"], "attr": "26",
                                    "maxHp": 1000000, "hp": 0, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 7011, "name": enemy_model["name"], "attr": "23",
                                    "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]},
        "fr": [{"rl": [
            {"cti": 1, "cci": 2, "si": 107011,
             "trl": [{"tti": 0, "tci": 153, "ishit": True, "isIm": False,
                      "iscr": False, "isbl": False,
                      "tn": {"att_hps": str(-int(dmg_enemy)), "ahp": 0}}]},
        ]}],
    }
    obs = mod.extract_enemy_observations(br)
    own_obs = mod.extract_own_observations(br)
    stage = {"enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 7011}],
             "enemy_panel": {enemy_sid: {"life": 2000000}}}
    out, _diffs = mod.infer_enemy_build_from_battle_log(stage, obs, own_obs, br, panel_path)
    os.unlink(panel_path)
    panel = out["enemy_panel"][enemy_sid]
    fields = out["enemy_inference"]["units"][enemy_sid]["fields"]
    assert panel.get("min_pa", 0) <= int(enemy_atk) + 2 and panel.get("min_pa", 0) >= int(enemy_atk) - 2, panel
    assert abs(float(fields["min_pa"].get("attackerDealtBonus") or 0) - 0.4) < 1e-9, fields["min_pa"]
    print("  ok  致死伤害反推 min_pa 时扣除攻击方 mod_dealt 增伤并记录审计字段")


def test_official_rule_parse_and_apply():
    """官方规则文本：回合限制转 round_start_winner；无数值职业强化列入未建模；简单胜利规则无缺口。"""
    mod = load_mod()
    doc = json.load(open(os.path.join(ROOT, "scripts", "data", "newbietraining-stages.json"), encoding="utf-8"))
    node38 = next(n for n in doc["maps"]["5"] if n["nodeId"] == 38)
    raw = node38["levels"][0]["rule"]
    parsed = mod.parse_official_rule_text(raw)
    assert parsed["win_condition"] == {
        "type": "eliminate_all_within_rounds", "rounds": 1,
        "text": parsed["win_condition"]["text"],
    }
    assert [c["kind"] for c in parsed["clauses"]] == ["kill_all_rounds", "role_stat_buff", "recommendation"]
    assert parsed["role_stat_buffs"] == []
    assert len(parsed["unmodeled_effects"]) == 1
    eff = parsed["unmodeled_effects"][0]
    assert eff["kind"] == "role_stat_buff" and eff["role"] == "神平衡"
    assert eff["stats"] == ["pa", "ma", "pd", "md"] and "大幅提升" in eff["text"]

    stage = {"rule": {"turn_mode": "cycle", "cycle_first_side": "B"}}
    diffs = []
    mod.apply_official_rule_to_stage(stage, {"mapId": 5, "nodeId": 38, "levelIndex": 1}, diffs)
    rule = stage["rule"]
    assert rule["turn_mode"] == "all" and "cycle_first_side" not in rule
    assert rule["round_start_winner"] == {"side": "B", "round": 2}
    assert rule["officialRuleStatus"] == "found" and rule["officialRule"]["killAllRounds"] == 1
    assert rule["unmodeled_effects"] == parsed["unmodeled_effects"]
    fields = {d["field"] for d in diffs}
    assert {"rule.turn_mode", "rule.cycle_first_side", "rule.round_start_winner",
            "rule.text", "rule.unmodeled_effects", "rule.officialRule"} <= fields

    # 地图2节点11第4小关：需2个大回合 → 第3大回合开始判 B 胜
    stage2 = {}
    mod.apply_official_rule_to_stage(stage2, {"mapId": 2, "nodeId": 11, "levelIndex": 4}, [])
    assert stage2["rule"]["round_start_winner"] == {"side": "B", "round": 3}
    assert stage2["rule"]["officialRule"]["killAllRounds"] == 2
    assert stage2["rule"]["unmodeled_effects"], "精英血量/伤害条款不能静默忽略"

    # 地图1节点1第1小关：仅“击杀所有敌人即可获胜”，无未建模规则
    stage3 = {}
    mod.apply_official_rule_to_stage(stage3, {"mapId": 1, "nodeId": 1, "levelIndex": 1}, [])
    assert stage3["rule"]["win_condition"]["type"] == "eliminate_all"
    assert stage3["rule"]["unmodeled_effects"] == [] and "round_start_winner" not in stage3["rule"]

    # 复合条款：同一行的回合限制与通灵技加成不能被 kill-all 分支吞掉
    compound = mod.parse_official_rule_text(
        "1.需2个大回合胜利；己阵生效圣佑御魂·暗黑通灵技时，全阵双攻+40万，双防+20万\n2.推荐使用攻略阵容且全队满级")
    assert compound["win_condition"]["rounds"] == 2
    assert compound["unmodeled_effects"] == []
    assert compound["soul_skill_buffs"] == [{
        "soulName": "圣佑御魂·暗黑",
        "statsAdd": {"pa": 400000.0, "ma": 400000.0, "pd": 200000.0, "md": 200000.0},
        "source": "己阵生效圣佑御魂·暗黑通灵技时，全阵双攻+40万，双防+20万",
    }]
    stage_soul = {}
    mod.apply_official_rule_to_stage(stage_soul, {"mapId": 6, "nodeId": 45, "levelIndex": 4}, [])
    assert stage_soul["rule"]["soul_skills_sids"] == ["318792"]
    assert stage_soul["rule"]["stats_add"] == {"pa": 400000, "ma": 400000, "pd": 200000, "md": 200000}
    assert stage_soul["rule"]["unmodeled_effects"] == []
    # 控制特训：我方打出无法行动效果时秒杀对手（地图5节点43第3小关）
    ctrl = mod.parse_official_rule_text(
        "1.需1个大回合击杀所有敌人\n2.我方打出无法行动效果时，秒杀对手\n3.推荐使用伏妖和拥有无法行动效果的精灵出战")
    assert ctrl["stun_kill_sides"] == ["A"]
    assert [c["kind"] for c in ctrl["clauses"]] == ["kill_all_rounds", "stun_kill", "recommendation"]
    assert ctrl["unmodeled_effects"] == []
    stage_ctrl = {}
    mod.apply_official_rule_to_stage(stage_ctrl, {"mapId": 5, "nodeId": 43, "levelIndex": 3}, [])
    assert stage_ctrl["rule"]["stun_kill_sides"] == ["A"]
    assert stage_ctrl["rule"]["unmodeled_effects"] == []
    mixed = mod.parse_official_rule_text("1.敌方血量极高，受到克制伤害后立即死亡，需1个大回合内击杀所有敌人")
    assert mixed["win_condition"]["rounds"] == 1
    assert len(mixed["unmodeled_effects"]) == 1 and "立即死亡" in mixed["unmodeled_effects"][0]["text"]
    # 有明确数值倍率的职业强化才转 role_stat_buffs，不臆造“大幅提升”倍率
    numeric = mod.parse_official_rule_text("1.需1个大回合击杀所有敌人\n2.神平衡职业双攻和双防提升50%")
    assert numeric["role_stat_buffs"] == [{"roles": ["神平衡"], "stats": ["pa", "ma", "pd", "md"],
                                          "mult": 1.5, "source": "神平衡职业双攻和双防提升50%"}]
    assert numeric["unmodeled_effects"] == []
    print("  ok  官方规则文本解析与关卡规则写入（回合限制/职业强化/未建模条款）")


def test_log_only_enemy_pose_when_enemy_team_missing():
    """缺少敌方队伍 JSON 时，从服务端日志快照恢复敌方站位并继续生成草稿。"""
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        log_path = os.path.join(td, "log.json")
        result_path = os.path.join(td, "result.json")
        own_path = os.path.join(td, "own.json")
        panel_path = os.path.join(td, "panels.json")
        stage_path = os.path.join(td, "stage.json")
        out_path = os.path.join(td, "fallback.json")
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump({"raw": sample_raw_br()}, f, ensure_ascii=False)
        with open(own_path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        with open(panel_path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({
                "stopReason": "battle-lost",
                "stopContext": {"mapId": 1, "nodeId": 1, "levelIndex": 1,
                                "stageId": "newbietraining-m1n1l1-logonly"},
                "steps": [{"op": "challenge", "battleLogPath": log_path}],
            }, f, ensure_ascii=False)
        code, summary = mod.run_fallback(mod.build_parser().parse_args([
            "--result", result_path, "--battle-log", log_path,
            "--stage-out", stage_path, "--out", out_path,
            "--own-file", own_path, "--panel-file", panel_path, "--no-solve",
        ]))
        assert code == 0 and summary["ok"] is True, summary
        assert summary["stageSource"] == "server-log-draft"
        stage = json.load(open(stage_path, encoding="utf-8"))
        assert len(stage["enemy"]) == 2, stage["enemy"]
        assert all(e.get("raceId") is not None and e.get("sid") for e in stage["enemy"])
        assert "enemy_inference" in stage
        assert stage.get("enemy_panel") and "enemy_stargod_mode" not in stage
    print("  ok  缺敌方队伍 JSON 时从战报快照恢复敌方站位并生成草稿")


def test_enemy_life_alignment_accounts_battle_start():
    """日志 maxHp 已含进场光环时，校准不能直接把光环写进 enemy_panel.life 再叠一次。"""
    import sys
    sim_dir = os.path.join(ROOT, "sim")
    if sim_dir not in sys.path:
        sys.path.insert(0, sim_dir)
    from engine import Battle, load_rules
    mod = load_mod()
    stage = {
        "id": "align-test", "name": "align-test", "modes": [], "rule": {},
        "enemy": [{"cell": 0, "sid": "317791"}, {"cell": 1, "sid": "311295"}],
        "enemy_panel": {
            "317791": {"life": 100000, "pa": 1000, "pd": 1000, "ma": 1000, "md": 1000, "speed": 100},
            "311295": {"life": 200000, "pa": 1000, "pd": 1000, "ma": 1000, "md": 1000, "speed": 90},
        },
    }
    rules = load_rules()
    b = Battle(rules, stage, [], [(0, "317791"), (1, "311295")], max_rounds=1)
    b._assign_dragon_lord_authority()
    for u in b.units:
        b._fire("battle_start", u)
    full = {u.sid: u.max_hp for u in b.units}
    # 模拟旧行为：calibrate_existing_stage 把战后 maxHp 直接写进 enemy_panel（多写了一次光环）
    dirty = json.loads(json.dumps(stage, ensure_ascii=False))
    for sid, hp in full.items():
        dirty["enemy_panel"][sid]["life"] = hp
    m317 = json.load(open(os.path.join(sim_dir, "models", "317791.json"), encoding="utf-8"))
    m311 = json.load(open(os.path.join(sim_dir, "models", "311295.json"), encoding="utf-8"))
    enemy_units = [
        {"slot": 1, "sid": "317791", "raceId": m317.get("raceId"), "name": m317.get("name")},
        {"slot": 2, "sid": "311295", "raceId": m311.get("raceId"), "name": m311.get("name")},
    ]
    log_obs = {"found": True, "units": [
        {"cell": 0, "raceId": m317.get("raceId"), "name": m317.get("name"), "maxHp": full["317791"]},
        {"cell": 1, "raceId": m311.get("raceId"), "name": m311.get("name"), "maxHp": full["311295"]},
    ]}
    fixed, diffs = mod.align_enemy_panel_life_with_battle_start(dirty, log_obs, enemy_units)
    if not (diffs and fixed["enemy_panel"]["317791"]["life"] == 100000
            and fixed["enemy_panel"]["311295"]["life"] == 200000):
        raise AssertionError((diffs, fixed["enemy_panel"]))
    if len(fixed.get("calibrationDiffs") or []) != len(diffs):
        raise AssertionError(("重复追加 calibrationDiffs", diffs, fixed.get("calibrationDiffs")))
    print("  ok  敌方面板生命按 battle_start 后 max_hp 反推校准（不重复叠加光环）")


def test_observe_initial_shield_from_log():
    mod = load_mod()
    sim_dir = os.path.join(ROOT, "sim")
    m = json.load(open(os.path.join(sim_dir, "models", "317791.json"), encoding="utf-8"))
    observed = mod.observe_initial_shield({"units": [
        {"raceId": m.get("raceId"), "name": m.get("name"), "shp": 4003949},
        {"raceId": 999999, "name": "未知", "shp": 100},
    ]})
    if observed != {"317791": 4003949}:
        raise AssertionError(observed)
    print("  ok  服务端 shp 按模型 sid 汇总为进场灵盾映射")


def test_challenge_normalizes_fr_list_rounds():
    path = os.path.join(ROOT, "scripts", "aoqi-challenge.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_for_fallback_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    log = mod.normalize_battle_log(sample_raw_br())
    assert log["schema"] == "aoqi-battle-log/1" and log["roundCount"] == 2
    assert len(log["rounds"]) == 2 and log["isWin"] is False
    print("  ok  活动 br.fr 分段回合日志归一化")


def test_fallback_strict_panel_and_model_loaders():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "panel.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod._numeric_stat_panel(bad)
        except mod.FallbackError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏己方面板应报错")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"1": {"life": "bad"}}, f)
        try:
            mod._numeric_stat_panel(bad)
        except mod.FallbackError as exc:
            assert "必须是数值" in str(exc), exc
        else:
            raise AssertionError("非数值面板应报错")
        models = os.path.join(td, "models")
        os.makedirs(models)
        with open(os.path.join(models, "999999.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        from aoqi import newbietraining_battle_infer as infer
        from aoqi import newbietraining_fallback as pkg
        orig = pkg.SIM_DIR
        orig_infer = infer.SIM_DIR
        pkg.SIM_DIR = td
        infer.SIM_DIR = td
        try:
            try:
                mod._load_model_json("999999")
            except mod.FallbackError as exc:
                assert "读取失败" in str(exc), exc
            else:
                raise AssertionError("损坏精灵模型应报错")
        finally:
            pkg.SIM_DIR = orig
            infer.SIM_DIR = orig_infer
        assert mod._numeric_stat_panel(os.path.join(td, "missing.json")) == {}
        assert mod._load_model_json(None) is None
    print("  ok  回退校准面板与模型严格读取")


def main():
    test_official_rule_parse_and_apply()
    test_stage_draft_includes_log_only_enemy()
    test_name_map_prefers_non_enemy_and_opening_super_flag()
    test_calibrate_existing_stage_and_validation()
    test_battle_log_enemy_build_inference()
    test_enemy_chance_lower_bounds_from_battle_log()
    test_lethal_damage_infers_attack_lower_bound_and_opening()
    test_lethal_damage_infers_attack_lower_bound_deducts_dealt_bonus()
    test_log_only_enemy_pose_when_enemy_team_missing()
    test_enemy_life_alignment_accounts_battle_start()
    test_observe_initial_shield_from_log()
    test_challenge_normalizes_fr_list_rounds()
    test_fallback_strict_panel_and_model_loaders()
    print("aoqi-newbietraining-fallback tests passed")


if __name__ == "__main__":
    main()
