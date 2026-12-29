#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-lingchuwen.py 离线回归：状态解析、计划门禁、请求载荷、回读判定与关卡/模型数据。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-lingchuwen.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_lingchuwen_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def test_parse_info_and_state_summary():
    mod = load_mod()
    raw = {"p2": 1, "ft": 1, "po": 0, "pg": 1, "b0": {"oo": 1}, "b1": {"oo": 0}, "ai": 5955}
    s = mod.parse_info_response(raw, gold=12345)
    assert s["passed"] == 1 and s["total"] == 15 and s["complete"] is False
    assert s["nextStage"] == 2 and s["nextTeamId"] == 34226
    assert s["usedWins"] == 1 and s["remainingWins"] == 2
    assert s["hasGainPet"] is True and s["hasOpenPet"] is False
    assert s["growth"] == {"b0": True, "b1": False}
    assert s["gold"] == 12345
    s_all = mod.parse_info_response({"p2": 15, "ft": 9}, gold=0)
    assert s_all["complete"] is True and s_all["nextStage"] is None and s_all["nextTeamId"] is None


def test_plan_rules_and_payloads():
    mod = load_mod()
    base = mod.parse_info_response({"p2": 1, "ft": 1}, gold=50000)
    p = mod.build_plan("fight", base, 2)
    assert p["allowed"] is True
    assert p["request"]["cmd"] == "1019_1_0"
    assert p["request"]["payload"] == {"ai": 5955, "role": "0-1"}
    assert p["teamId"] == 34226
    assert p["ruleSoulSids"] == ["321902", "321903"]
    assert p["rule"] == mod.NORMAL_RULES[2]
    assert mod.build_plan("fight", base, 1)["allowed"] is False
    assert mod.build_plan("fight", base, 3)["allowed"] is False
    assert mod.build_plan("fight", mod.parse_info_response({"p2": 1, "ft": 3}, gold=50000), 2)["allowed"] is False
    assert mod.build_plan("fight", mod.parse_info_response({"p2": 15, "ft": 0}, gold=50000), 15)["allowed"] is False
    r = mod.build_plan("restart", base, 1)
    assert r["allowed"] is True
    assert r["request"]["cmd"] == "1019_1_2"
    assert r["request"]["payload"] == {"ai": 5955, "role": "0-0"}
    assert r["costGold"] == 3000
    assert mod.build_plan("restart", base, 2)["allowed"] is False
    assert mod.build_plan("restart", mod.parse_info_response({"p2": 1}, gold=2999), 1)["allowed"] is False
    assert mod.build_plan("restart", mod.parse_info_response({"p2": 0}, gold=50000), 1)["allowed"] is False


def test_action_js_and_ai_filter():
    mod = load_mod()
    js = mod.build_action_js("1019_1_0", {"ai": 5955, "role": "0-1"}, 5000)
    assert "1019_1_0" in js and 'Number(p.ai) !== 5955' in js
    assert '"role": "0-1"' in js and "sendXtMessage" in js
    st = mod.build_state_js(5000)
    assert "1019_0" in st and "MoneyService" in st and "5955" in st


def test_outcome_verification():
    mod = load_mod()
    before = mod.parse_info_response({"p2": 1, "ft": 1}, gold=50000)
    after_win = mod.parse_info_response({"p2": 2, "ft": 2}, gold=50000)
    out = mod.evaluate_outcome("fight", 2, before, after_win, {"br": {"win": 0}})
    assert out["won"] is True and out["verified"] is True and out["errors"] == []
    out_loss = mod.evaluate_outcome("fight", 2, before,
                                    mod.parse_info_response({"p2": 1, "ft": 2}, gold=50000),
                                    {"br": {"win": 1}})
    assert out_loss["won"] is False and out_loss["verified"] is True
    out_bad = mod.evaluate_outcome("fight", 2, before, before, {"br": {"win": 0}})
    assert out_bad["won"] is True and out_bad["verified"] is False and out_bad["errors"]
    out_r = mod.evaluate_outcome("restart", 1, before,
                                 mod.parse_info_response({"p2": 0, "ft": 1}, gold=47000), {})
    assert out_r["verified"] is True
    out_r_bad = mod.evaluate_outcome("restart", 1, before, before, {})
    assert out_r_bad["verified"] is False


def test_cli_readonly_and_gates():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"response": {"p2": 0, "ft": 0, "po": 1, "pg": 0, "b0": {"oo": 0}},
                       "gold": 60000}, f)
        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["readOnly"] is True
        assert data["stateBefore"]["nextStage"] == 1
        assert data["writeAttempted"] == 0 and data["applied"] is False
        r2 = run_cli(["--op", "fight", "--stage", "1", "--offline", "--state-file", state_path, "--out", out_path])
        assert r2.returncode == 0, (r2.stdout, r2.stderr)
        d2 = json.load(open(out_path, encoding="utf-8"))
        assert d2["plan"]["allowed"] is True and d2["applied"] is False
        assert d2["payload"] is None and d2["writeAttempted"] == 0
        r3 = run_cli(["--op", "fight", "--stage", "1", "--apply", "--user-said", "打", "--offline",
                      "--state-file", state_path, "--out", out_path])
        assert r3.returncode == 2
        r4 = run_cli(["--op", "fight", "--stage", "2", "--offline", "--state-file", state_path, "--out", out_path])
        assert r4.returncode == 0
        d4 = json.load(open(out_path, encoding="utf-8"))
        assert d4["blocked"] is True and d4["plan"]["allowed"] is False
        r5 = run_cli(["--op", "fight", "--stage", "1", "--apply", "--user-said", "打",
                      "--offline", "--state-file", state_path, "--out", out_path])
        assert r5.returncode == 2


def test_stage_and_model_data_for_first_three():
    mod = load_mod()
    assert mod.NORMAL_STAGE_TEAMS[:3] == (34225, 34226, 34227)
    assert mod.NORMAL_RULE_SIDS[2] == ["321902", "321903"]
    assert mod.NORMAL_RULE_SIDS[3] == ["322148", "322149"]
    expected = {
        "wen1": {"cells": {0: "319150", 1: "319059", 2: "320511", 4: "319201",
                           5: "319582", 6: "320133", 7: "322457", 8: "322147"},
                 "rule": ["321610", "321609"]},
        "wen2": {"cells": {0: "320229", 1: "319059", 2: "318955", 3: "321815",
                           4: "322485", 5: "318877", 6: "319091", 8: "321472"},
                 "rule": ["321902", "321903"]},
        "wen3": {"cells": {0: "320933", 2: "322332", 3: "320135", 4: "319560",
                           5: "320765", 6: "319012", 7: "320229", 8: "319246"},
                 "rule": ["322148", "322149"]},
    }
    for name, exp in expected.items():
        p = os.path.join(ROOT, "sim", "stages", f"{name}.json")
        st = json.load(open(p, encoding="utf-8"))
        cells = {int(e["cell"]): str(e["sid"]) for e in st["enemy"]}
        assert cells == exp["cells"], (name, cells)
        assert st["rule"]["soul_skills_sids"] == exp["rule"]
        assert st["rule"]["stats_add"] == 600000
        assert [int(e["cell"]) for e in st["enemy"]] == sorted(cells)
        for sid in cells.values():
            mp = os.path.join(ROOT, "sim", "models", f"{sid}.json")
            assert os.path.isfile(mp), (name, sid)
    m = json.load(open(os.path.join(ROOT, "sim", "models", "319012.json"), encoding="utf-8"))
    assert m["sid"] == "319012" and m["attr"] == "神光" and m["role"] == "神平衡"
    assert m["super"]["targets"] == 3 and m["super"]["mult"] == 2.2
    assert "灵初被动" in m["skills"][2]["effect"]



def test_prepare_helpers_and_gates():
    mod = load_mod()
    assert [mod.grid_to_ps_index(c) for c in range(9)] == [0, 3, 6, 1, 4, 7, 2, 5, 8]
    plan = mod.lineup_to_ps(
        [[0, "a"], [1, "b"], [3, "c"]],
        {"a": {"id": 11, "name": "A"}, "b": {"id": 22, "name": "B"}, "c": {"id": 33, "name": "C"}})
    assert plan["ps"] == "11#33#0#22#0#0#0#0#0", plan
    assert plan["missingPetIds"] == []
    plan_missing = mod.lineup_to_ps([[4, "z"]], {})
    assert plan_missing["ps"] == "0#0#0#0#0#0#0#0#0" and plan_missing["missingPetIds"] == ["z"]

    base = {"mode": "baseline", "solution_found": True, "res": {"winner": "A", "alive_a": 4, "rounds": 8}}
    pair = {"mode": "summon_pair", "solution_found": True, "res": {"winner": "A", "alive_a": 6, "rounds": 8}}
    loss = {"mode": "summon_pair", "solution_found": False, "res": {"winner": "B", "alive_a": 7, "rounds": 2}}
    assert mod.choose_best_solve_candidate([base, loss, pair]) is pair

    state_ok = mod.parse_info_response({"p2": 0, "ft": 0}, gold=0)
    g_ok = mod.build_prepare_guard(1, state_ok)
    assert g_ok["allowed"] is True and g_ok["remainingWins"] == 3
    g_stage = mod.build_prepare_guard(2, state_ok)
    assert g_stage["allowed"] is False and "下一阵" in g_stage["blockedReasons"][0]
    g_used = mod.build_prepare_guard(1, mod.parse_info_response({"p2": 0, "ft": 3}, gold=0))
    assert g_used["allowed"] is False and "胜场" in g_used["blockedReasons"][0]

    with tempfile.TemporaryDirectory() as td:
        models = os.path.join(td, "models")
        os.makedirs(models)
        for sid in ("o", "c"):
            json.dump({"normal": {"mult": 1}, "super": {"mult": 2}},
                      open(os.path.join(models, f"{sid}.json"), "w", encoding="utf-8"))
        info = {"available": True, "pairs": [
            {"owner": "o", "contract": "c"},
            {"owner": "x", "contract": "c"},
        ]}
        assert mod.valid_summon_pairs(info, ["o", "a"], models) == [{"owner": "o", "contract": "c"}]

        oc = mod.load_owned_contracts_module()
        idx = os.path.join(td, "index.json")
        json.dump({"rows": [["100", "[灵初]甲", "灵初", "神草"],
                            ["101", "[灵初]乙", "灵初", "神水"]]},
                  open(idx, "w", encoding="utf-8"))
        owned = os.path.join(td, "owned.json")
        json.dump({"pets": [
            {"id": 1, "raceId": 10, "name": "[灵初]甲", "attr": "神草", "power": 500, "bag": "pack"},
            {"id": 2, "raceId": 11, "name": "[灵初]乙", "attr": "神水", "power": 400,
             "bag": "pack", "summonerId": 1, "summonerRaceId": 10},
        ]}, open(owned, "w", encoding="utf-8"))
        loaded = oc.load_owned_contracts(owned, index_path=idx)
        assert loaded["available"] is True and loaded["contract_to_owner"] == {"101": "100"}
        assert loaded["pairs"][0]["owner"] == "100" and loaded["pairs"][0]["contract"] == "101"
        assert loaded["pet_by_sid"]["101"]["id"] == 2

        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        json.dump({"response": {"p2": 0, "ft": 0}, "gold": 0},
                  open(state_path, "w", encoding="utf-8"))
        r = run_cli(["--op", "prepare", "--stage", "2", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["blocked"] is True and data["prepare"]["attemptPolicy"]["dailyWins"] == 3
        assert data["prepare"]["attemptPolicy"]["sameLineupMinTries"] == 1
        r2 = run_cli(["--op", "prepare", "--stage", "1", "--apply", "--user-said", "x", "--out", out_path])
        assert r2.returncode == 2


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-lingchuwen 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
