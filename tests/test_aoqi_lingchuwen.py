#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-lingchuwen.py 离线回归：状态解析、计划门禁、请求载荷、回读判定与关卡/模型数据。"""
from __future__ import annotations

import copy
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import types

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
    assert mod.build_state_js(0) == mod.build_state_js(1)
    assert mod.build_action_js("1019_1_0", {"ai": 5955, "role": "0-1"}, 0) == mod.build_action_js("1019_1_0", {"ai": 5955, "role": "0-1"}, 1)
    assert mod.main(["--wait-ms", "0"]) == 2


def test_outcome_verification():
    mod = load_mod()
    before = mod.parse_info_response({"p2": 1, "ft": 1}, gold=50000)
    after_win = mod.parse_info_response({"p2": 2, "ft": 2}, gold=50000)
    out = mod.evaluate_outcome("fight", 2, before, after_win, {"br": {"win": 0}})
    assert out["won"] is True and out["verified"] is True and out["errors"] == []
    assert out["verifiedByReadback"] is True
    out_loss = mod.evaluate_outcome("fight", 2, before,
                                    mod.parse_info_response({"p2": 1, "ft": 2}, gold=50000),
                                    {"br": {"win": 1}})
    assert out_loss["won"] is False and out_loss["verified"] is True
    out_bad = mod.evaluate_outcome("fight", 2, before, before, {"br": {"win": 0}})
    assert out_bad["won"] is True and out_bad["verified"] is False and out_bad["errors"]
    out_r = mod.evaluate_outcome("restart", 1, before,
                                 mod.parse_info_response({"p2": 0, "ft": 1}, gold=47000), {})
    assert out_r["verified"] is True and out_r["verifiedByReadback"] is True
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
        "wen1": {"cells": {0: "319150", 2: "320133", 3: "319059", 4: "319201",
                           5: "322457", 6: "320511", 7: "319582", 8: "322147"},
                 "rule": ["321610", "321609"]},
        "wen2": {"cells": {0: "320229", 1: "321815", 2: "319091", 3: "319059",
                           4: "322485", 6: "318955", 7: "318877", 8: "321472"},
                 "rule": ["321902", "321903"]},
        "wen3": {"cells": {0: "320933", 1: "320135", 2: "319012", 4: "319560",
                           5: "320229", 6: "322332", 7: "320765", 8: "319246"},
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
    assert [mod.grid_to_ps_index(c) for c in range(9)] == list(range(9))
    plan = mod.lineup_to_ps(
        [[0, "a"], [1, "b"], [3, "c"]],
        {"a": {"id": 11, "name": "A"}, "b": {"id": 22, "name": "B"}, "c": {"id": 33, "name": "C"}})
    assert plan["ps"] == "11#22#0#33#0#0#0#0#0", plan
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
        info_pack = {"available": True, "pairs": [{"owner": "o", "contract": "c"}],
                     "pack_sids": ["o"]}
        assert mod.valid_summon_pairs(info_pack, ["o", "a"], models) == []
        info_all_pack = dict(info_pack, pack_sids=["o", "c"])
        assert mod.valid_summon_pairs(info_all_pack, ["o", "a"], models) == [{"owner": "o", "contract": "c"}]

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
        assert loaded["pack_sids"] == ["100", "101"], loaded["pack_sids"]

        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        pool_path = os.path.join(td, "pool.json")
        panel_path = os.path.join(td, "panel.json")
        json.dump({"response": {"p2": 0, "ft": 0}, "gold": 0},
                  open(state_path, "w", encoding="utf-8"))
        json.dump({"own_pool": []}, open(pool_path, "w", encoding="utf-8"))
        json.dump({}, open(panel_path, "w", encoding="utf-8"))
        fixture_args = ["--state-file", state_path, "--own-file", pool_path,
                        "--panel-file", panel_path, "--owned-file", owned]
        r = run_cli(["--op", "prepare", "--stage", "2", *fixture_args, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["blocked"] is True and data["prepare"]["attemptPolicy"]["dailyWins"] == 3
        assert data["prepare"]["attemptPolicy"]["sameLineupMinTries"] == 1
        r2 = run_cli(["--op", "prepare", "--stage", "1", "--apply", "--user-said", "x",
                      *fixture_args, "--out", out_path])
        assert r2.returncode == 2


def test_official_team_fixture_matches_stage_enemy_cells():
    """官方 ConfigureFormationDefines 到模拟器 enemy 格位：cell 直接映射且与三关数据一致。"""
    mod = load_mod()
    fixture_path = os.path.join(ROOT, "tests", "fixtures", "lingchuwen_normal_teams.json")
    fixture = json.load(open(fixture_path, encoding="utf-8"))
    for stage_no, team_id in ((1, "34225"), (2, "34226"), (3, "34227")):
        team = fixture[team_id]
        official = mod.enemy_slots_from_team_config(team)
        stage = json.load(open(os.path.join(ROOT, "sim", "stages", f"wen{stage_no}.json"), encoding="utf-8"))
        enemies = sorted(stage["enemy"], key=lambda e: int(e["cell"]))
        got = [(int(e["cell"]), int(e["raceId"]), str(e["sid"])) for e in enemies]
        want = [(int(e["cell"]), int(e["raceId"]), None) for e in official]
        assert [(a, b) for a, b, _ in got] == [(a, b) for a, b, _ in want], (stage_no, got, want)
        assert all(sid for _, _, sid in got)
        assert stage["rule"].get("turn_mode") == "all"
        assert stage["rule"].get("first_side") == "B"
        assert "cycle_first_side" not in stage["rule"]
    # 反例：转置映射会把 cell1 精灵写进 cell3
    team = fixture["34226"]
    assert mod.enemy_slots_from_team_config(team)[1]["cell"] == 1
    assert "1#2#3#4#5#-1#6#7#8" == team["ps"]
    print("  ok  官方阵型 ps 与三关敌方格位/raceId 一致，且固定 all/first_side=B")


def test_sim_profile_resolution_warns_stale_and_missing_panel():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        panel_file = os.path.join(td, "aoqi-own-panels.json")
        own_file = os.path.join(td, "aoqi-own-pool.json")
        owned_file = os.path.join(td, "aoqi-owned.json")
        json.dump({"a": {}}, open(panel_file, "w", encoding="utf-8"))
        json.dump([{"sid": "a"}, {"sid": "b"}], open(own_file, "w", encoding="utf-8"))
        json.dump({"pets": []}, open(owned_file, "w", encoding="utf-8"))
        pdir = os.path.join(td, "aoqi-sim-profile")
        os.makedirs(pdir)
        json.dump({"a": {"life": 1}}, open(os.path.join(pdir, "panels.json"), "w", encoding="utf-8"))
        for fn in ("stargods.json", "astrolabe.json", "yuanhun.json", "effects.json", "meta.json"):
            json.dump({}, open(os.path.join(pdir, fn), "w", encoding="utf-8"))
        os.utime(os.path.join(pdir, "meta.json"), (1000, 1000))
        os.utime(os.path.join(pdir, "panels.json"), (1000, 1000))
        os.utime(owned_file, (2000, 2000))
        class Args:
            pass
        args = Args()
        args.sim_profile_dir = ""
        args.panel_file = panel_file
        args.own_file = own_file
        args.owned_file = owned_file
        info = mod.resolve_sim_profile(args)
        assert info["present"]["stargods"] and info["present"]["panels"]
        assert info["stale"] is True
        assert info["missingInPanels"] == ["b"]
        assert any("缺少候选池精灵" in w for w in info["warnings"])
        # 内容差异（同一 sid 面板值不同）单独报 mismatchedPanels 并提示刷新同步
        json.dump({"a": {"life": 2}}, open(panel_file, "w", encoding="utf-8"))
        info2 = mod.resolve_sim_profile(args)
        assert info2["mismatchedPanels"] == ["a"]
        assert any("内容不一致" in w and "aoqi-refresh.py --need panels --force" in w
                   for w in info2["warnings"]), info2["warnings"]
        # 档案文件 mtime 晚于当前时间超过 5 分钟必须判过期，不能当作最新档案
        future = int(time.time()) + 600
        for fn in ("stargods.json", "astrolabe.json", "yuanhun.json", "effects.json", "panels.json", "meta.json"):
            os.utime(os.path.join(pdir, fn), (future, future))
        info3 = mod.resolve_sim_profile(args)
        assert info3["stale"] is True
        assert any("mtime 晚于当前时间" in w for w in info3["warnings"]), info3["warnings"]
        # 默认输出目录在仓库外持久目录，不在 /tmp
        assert mod.DEFAULT_ARTIFACT_DIR.endswith("aoqi-lingchuwen-artifacts")
        assert mod.DEFAULT_ARTIFACT_DIR.startswith(mod.DATA_DIR)
        assert mod.DEFAULT_OUT.startswith(mod.DEFAULT_ARTIFACT_DIR)
        assert not mod.DEFAULT_OUT.startswith("/tmp")
        print("  ok  prepare 自动解析养成档案并提示过期/缺面板/内容不一致")


def test_prepare_panel_gap_gate_and_solve_cache_key():
    mod = load_mod()
    import argparse
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        json.dump({"response": {"p2": 0, "ft": 0}, "gold": 0},
                  open(state_path, "w", encoding="utf-8"))
        pool_path = os.path.join(td, "own-pool.json")
        json.dump([{"sid": "a"}, {"sid": "b"}], open(pool_path, "w", encoding="utf-8"))
        owned_path = os.path.join(td, "owned.json")
        json.dump({"pets": []}, open(owned_path, "w", encoding="utf-8"))
        panel_path = os.path.join(td, "panels.json")
        complete = {"life": 1, "pa": 1, "pd": 1, "ma": 1, "md": 1, "speed": 1}
        json.dump({"a": complete}, open(panel_path, "w", encoding="utf-8"))
        assert mod.missing_panel_sids(["a", "b"], panel_path) == ["b"]
        out_path = os.path.join(td, "out.json")
        r = run_cli(["--op", "prepare", "--stage", "1", "--state-file", state_path,
                     "--own-file", pool_path, "--panel-file", panel_path,
                     "--owned-file", owned_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data.get("blocked") is True, data.get("summary")
        gaps = data["prepare"]["panelGaps"]
        assert gaps["missing"] == ["b"] and gaps["missingCount"] == 1
        assert "--panel-sids b" in (gaps.get("refreshCommand") or "")
        assert data["blockReasons"][0]["code"] == "panel_gaps"
        assert data["prepare"]["blockReasons"][0]["code"] == "panel_gaps"
        assert data["blockReasons"][0]["missing"] == ["b"]
        # 面板补全后可以通过门禁（只测 helper，不启动真实求解）
        json.dump({"a": complete, "b": complete}, open(panel_path, "w", encoding="utf-8"))
        assert mod.missing_panel_sids(["a", "b"], panel_path) == []

        # 求解缓存键：输入不变则稳定；面板/契约配对/关卡变化则换键
        args = argparse.Namespace(own_file=pool_path, panel_file=panel_path,
                                  owned_file=owned_path, pool_top=20, restarts=8)
        stage_obj = {"id": "wen1", "enemy": [], "rule": {}}
        profile = {"files": {"stargods": os.path.join(td, "none1"),
                             "astrolabe": os.path.join(td, "none2"),
                             "yuanhun": os.path.join(td, "none3"),
                             "effects": os.path.join(td, "none4")}}
        k1 = mod.prepare_solve_cache_key(args, stage_obj, profile, None)
        k2 = mod.prepare_solve_cache_key(args, stage_obj, profile, None)
        assert k1 == k2
        kp = mod.prepare_solve_cache_key(args, stage_obj, profile, {"owner": "o", "contract": "c"})
        assert kp != k1
        json.dump({"a": complete, "b": dict(complete, pa=2)}, open(panel_path, "w", encoding="utf-8"))
        k3 = mod.prepare_solve_cache_key(args, stage_obj, profile, None)
        assert k3 != k1
        assert mod.prepare_solve_cache_key(args, dict(stage_obj, id="wen2"), profile, None) !=             mod.prepare_solve_cache_key(args, stage_obj, profile, None)
        print("  ok  prepare 缺实际面板明确阻断并给刷新命令；求解缓存键随输入变化")


def test_prepare_multiseed_ranking_and_cache():
    """prepare 多种子：默认种子列表/非法拒绝，无占位模型候选优先，缓存键随种子变化。"""
    mod = load_mod()
    import argparse
    class Args:
        pass
    a = Args()
    assert mod.parse_prepare_battle_seeds(a) == [1, 2, 3]
    a.battle_seeds = "2,4"
    assert mod.parse_prepare_battle_seeds(a) == [2, 4]
    a.battle_seeds = "1,x"
    raised = ""
    try:
        mod.parse_prepare_battle_seeds(a)
    except RuntimeError as exc:
        raised = str(exc)
    assert "--battle-seeds" in raised, raised

    clean = {"solution_found": True, "seedCount": 3, "cleanCount": 3, "assumptionCount": 0,
             "res": {"winner": "A", "alive_a": 6, "a_hp_frac": 1.0, "rounds": 1}}
    dirty = {"solution_found": False, "seedCount": 3, "cleanCount": 2, "assumptionCount": 1,
             "verdict": "incomplete_model",
             "res": {"winner": "A", "alive_a": 7, "a_hp_frac": 1.0, "rounds": 1}}
    chosen = mod.choose_best_solve_candidate([dirty, clean])
    assert chosen is clean and chosen.get("cleanCount") == 3

    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "x")
        json.dump({}, open(p, "w", encoding="utf-8"))
        stage_obj = {"id": "wen1", "enemy": [], "rule": {}}
        profile = {"files": {k: p for k in ("stargods", "astrolabe", "yuanhun", "effects")}}
        base = argparse.Namespace(own_file=p, panel_file=p, owned_file=p, pool_top=20,
                                  restarts=8, battle_seeds="1,2,3", seed_top_k=1)
        k1 = mod.prepare_solve_cache_key(base, stage_obj, profile, None)
        base.battle_seeds = "1,2,3,4"
        k2 = mod.prepare_solve_cache_key(base, stage_obj, profile, None)
        assert k1 != k2
        base.battle_seeds = "1,2,3"
        base.seed_top_k = 2
        assert mod.prepare_solve_cache_key(base, stage_obj, profile, None) != k1

        # 求解预算/剪枝/回合上限透传参数进入缓存键
        base.seed_top_k = 1
        k_base = mod.prepare_solve_cache_key(base, stage_obj, profile, None)
        base.solve_max_evals = 100
        assert mod.prepare_solve_cache_key(base, stage_obj, profile, None) != k_base
        base.solve_max_evals = 0
        base.solve_time_limit = 30
        assert mod.prepare_solve_cache_key(base, stage_obj, profile, None) != k_base
        base.solve_time_limit = 0
        base.solve_prune_assumption_uses = True
        assert mod.prepare_solve_cache_key(base, stage_obj, profile, None) != k_base
        base.solve_prune_assumption_uses = False
        base.solve_max_rounds = 4
        assert mod.prepare_solve_cache_key(base, stage_obj, profile, None) != k_base
        base.solve_max_rounds = 0
        assert mod.prepare_solve_cache_key(base, stage_obj, profile, None) == k_base
    assert mod._stage_contract_pairs({"own_contracts": [{"owner": "o", "contract": "c"}]}) == [("o", "c")]
    assert mod._stage_contract_pairs({}) == []
    pairs_fixture = [{"owner": "o", "contract": "c", "ownerName": "甲"}]
    sp, task_pairs, tasks = mod.prepare_solve_tasks(
        {"own_contracts": [{"owner": "o", "contract": "c"}]}, pairs_fixture)
    assert sp == [("o", "c")] and len(task_pairs) == 1 and tasks[0][0] == "stagepair1"
    assert tasks[0][1]["_fromStage"] is True and tasks[0][1]["ownerName"] == "甲"
    sp2, tp2, tasks2 = mod.prepare_solve_tasks({}, pairs_fixture)
    assert sp2 == [] and tp2 == [] and tasks2 == [("baseline", None), ("pair1", pairs_fixture[0])]
    print("  ok  prepare 多种子参数/解析/候选排序/缓存键/求解限制透传")


def test_calibrate_cli_from_write_response_br():
    mod = load_mod()
    own_sid, enemy_sid = "318910", "6809"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        stage_file = os.path.join(td, "stage.json")
        fight_file = os.path.join(td, "fight.json")
        panel_file = os.path.join(td, "panels.json")
        out_file = os.path.join(td, "calibrate.json")
        cal_file = os.path.join(td, "calibrated.json")
        json.dump({"id": "wen2", "enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 6809}],
                   "enemy_panel": {}, "rule": {"turn_mode": "cycle", "cycle_first_side": "B"}},
                  open(stage_file, "w", encoding="utf-8"))
        json.dump({own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                             "ma": 100000, "md": 500000, "speed": 100}},
                  open(panel_file, "w", encoding="utf-8"))
        br = {"bi": 777, "win": 1, "or": {"team": [
            {"players": [{"cts": [{"id": 1, "raceId": 6510, "name": own_model["name"], "attr": "26",
                                    "maxHp": 1000000, "hp": 1000000, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 6809, "name": enemy_model["name"], "attr": "23",
                                    "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]}, "fr": []}
        json.dump({"writeResponse": {"br": br},
                   "stateAfter": {"passed": 1, "total": 15, "nextStage": 2,
                                  "remainingWins": 2, "usedWins": 1}},
                  open(fight_file, "w", encoding="utf-8"))
        r = run_cli(["--op", "calibrate", "--stage", "2", "--stage-file", stage_file,
                     "--fight-file", fight_file, "--panel-file", panel_file,
                     "--out", out_file, "--calibrated-out", cal_file])
        assert r.returncode == 0, (r.stdout, r.stderr)
        result = json.load(open(out_file, encoding="utf-8"))
        cal = json.load(open(cal_file, encoding="utf-8"))
        assert result["ok"] is True and result["calibrate"]["enemyCount"] == 1
        assert result["calibrate"]["missingEnemyUnits"] == []
        assert cal["rule"]["turn_mode"] == "all" and cal["rule"]["first_side"] == "B"
        assert "cycle_first_side" not in cal["rule"]
        assert cal["enemy_panel"][enemy_sid]["life"] > 0
        assert cal["own_initial_vigour"][own_sid] == 130
        assert "state-file" in result["nextSteps"]["preparePreview"]
        assert os.path.isfile(result["calibrate"]["stateFile"])
        print("  ok  calibrate 从 fight 的 writeResponse.br 生成仓库外校准关卡并固定 all/B 先手")
        # enemy 日志格位映射到 stage 已有 sid，不因同名模型另起重复 cell
        fb = mod.load_fallback_module()
        log_obs = fb.extract_enemy_observations(br)
        models_dir = os.path.join(ROOT, "sim", "models")
        units, missing = mod.enemy_units_for_calibration(cal, log_obs, models_dir)
        assert len(units) == 1 and units[0]["sid"] == enemy_sid and missing == []


def test_sim_profile_flags_and_own_contracts():
    """档案参数统一拼接；战报推导 own_contracts 固化到校准关卡并校验站位。"""
    mod = load_mod()
    profile = {"files": {k: f"/tmp/{k}.json" for k in ("stargods", "astrolabe", "yuanhun", "effects")},
               "present": {k: True for k in ("stargods", "astrolabe", "yuanhun", "effects")}}
    cmd = mod._sim_profile_flags_cli(profile)
    assert all(flag in cmd for flag in ("--stargod-file", "--astrolabe-file",
                                        "--yuanhun-file", "--effects-file")), cmd
    owned_info = {"available": True, "pairs": [
        {"ownerPetId": 224, "contractPetId": 205, "owner": "319497", "contract": "319314"}]}
    obs_ok = {"units": [{"teamPetId": 224, "cell": 1}, {"teamPetId": 205, "cell": 2}]}
    active, issues = mod._active_own_contracts_from_br({}, obs_ok, owned_info)
    assert active == [{"owner": "319497", "contract": "319314"}] and issues == [], (active, issues)
    obs_free = {"units": [{"teamPetId": 224, "cell": 3}, {"teamPetId": 205, "cell": 7}]}
    active2, issues2 = mod._active_own_contracts_from_br({}, obs_free, owned_info)
    assert active2 == [{"owner": "319497", "contract": "319314"}] and issues2 == [], (active2, issues2)

    own_sid, enemy_sid = "318910", "6809"
    own_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{own_sid}.json"), encoding="utf-8"))
    enemy_model = json.load(open(os.path.join(ROOT, "sim", "models", f"{enemy_sid}.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        stage_file = os.path.join(td, "stage.json")
        fight_file = os.path.join(td, "fight.json")
        panel_file = os.path.join(td, "panels.json")
        out_file = os.path.join(td, "calibrate.json")
        cal_file = os.path.join(td, "calibrated.json")
        owned_file = os.path.join(td, "owned.json")
        profile_dir = os.path.join(td, "aoqi-sim-profile")
        os.makedirs(profile_dir, exist_ok=True)
        for fn in ("stargods.json", "astrolabe.json", "yuanhun.json", "effects.json"):
            json.dump({}, open(os.path.join(profile_dir, fn), "w", encoding="utf-8"))
        json.dump({"pets": [
            {"id": 224, "raceId": 6711, "name": "[灵初]御鼎龙尊·圣主", "attr": "神光", "bag": "pack", "power": 28200},
            {"id": 205, "raceId": 6645, "name": "[灵初]御界次元·龙尊", "attr": "神光", "bag": "pack",
             "power": 29488, "summonerId": 224, "summonerRaceId": 6711},
        ]}, open(owned_file, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"id": "wen2", "enemy": [{"cell": 0, "sid": enemy_sid, "raceId": 6809}],
                   "enemy_panel": {}, "rule": {"turn_mode": "cycle", "cycle_first_side": "B"}},
                  open(stage_file, "w", encoding="utf-8"))
        json.dump({own_sid: {"life": 1000000, "pa": 1000000, "pd": 500000,
                             "ma": 100000, "md": 500000, "speed": 100}},
                  open(panel_file, "w", encoding="utf-8"))
        br = {"bi": 778, "win": 1, "or": {"team": [
            {"players": [{"cts": [
                {"id": 1, "raceId": 6510, "name": own_model["name"], "attr": "26",
                 "maxHp": 1000000, "hp": 1000000, "vigour": 130, "x": 0, "y": 0},
                {"id": 224, "raceId": 6711, "name": "[灵初]御鼎龙尊·圣主", "attr": "神光",
                 "maxHp": 3761912, "hp": 3761912, "vigour": 130, "x": 1, "y": 0},
                {"id": 205, "raceId": 6645, "name": "[灵初]御界次元·龙尊", "attr": "神光",
                 "maxHp": 3851533, "hp": 3851533, "vigour": 50, "x": 2, "y": 0},
            ]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 6809, "name": enemy_model["name"], "attr": "23",
                                    "maxHp": 2000000, "hp": 2000000, "vigour": 100, "x": 0, "y": 0}]}]},
        ]}, "fr": []}
        json.dump({"writeResponse": {"br": br},
                   "stateAfter": {"passed": 1, "total": 15, "nextStage": 2,
                                  "remainingWins": 2, "usedWins": 1}},
                  open(fight_file, "w", encoding="utf-8"))
        r = run_cli(["--op", "calibrate", "--stage", "2", "--stage-file", stage_file,
                     "--fight-file", fight_file, "--panel-file", panel_file,
                     "--owned-file", owned_file, "--out", out_file, "--calibrated-out", cal_file])
        assert r.returncode == 0, (r.stdout, r.stderr)
        result = json.load(open(out_file, encoding="utf-8"))
        cal = json.load(open(cal_file, encoding="utf-8"))
        assert cal.get("own_contracts") == [{"owner": "319497", "contract": "319314"}], cal.get("own_contracts")
        assert cal.get("ownContractsSource") == "battleLog+owned"
        assert result["calibrate"]["ownContracts"] == cal["own_contracts"]
        assert result["calibrate"]["ownContractIssues"] == []
        replay = result["nextSteps"]["replayGate"]
        assert all(flag in replay for flag in ("--stargod-file", "--astrolabe-file",
                                              "--yuanhun-file", "--effects-file")), replay
        print("  ok  校准固化 own_contracts 且 replayGate 自动命令带完整养成档案参数")


def test_solve_command_stream_and_prepare_parser():
    """_run_json_command 流式模式实时转发 stderr 且正常读回 JSON；prepare 解析求解限制参数。"""
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        script = os.path.join(td, "emit.py")
        out_path = os.path.join(td, "out.json")
        open(script, "w", encoding="utf-8").write(
            "import json, sys\n"
            "print('[solve] 已模拟 1/2 场', file=sys.stderr, flush=True)\n"
            "json.dump({'ok': True}, open(sys.argv[1], 'w', encoding='utf-8'))\n")
        buf = io.StringIO()
        old_err = sys.stderr
        try:
            sys.stderr = buf
            payload = mod._run_json_command(
                [sys.executable, script, out_path], out_path, 10, stream_prefix="[test] ")
        finally:
            sys.stderr = old_err
        assert payload.get("ok") is True, payload
        assert "[test] [solve] 已模拟 1/2 场" in buf.getvalue(), buf.getvalue()

    args = mod.build_parser().parse_args([
        "--op", "prepare", "--stage", "2",
        "--solve-max-evals", "50", "--solve-time-limit", "30",
        "--solve-progress-every", "10", "--solve-prune-assumption-uses",
        "--solve-max-rounds", "4",
    ])
    assert args.solve_max_evals == 50 and args.solve_time_limit == 30
    assert args.solve_progress_every == 10 and args.solve_prune_assumption_uses is True
    assert args.solve_max_rounds == 4
    print("  ok  prepare 求解子进程流式进度/限制参数解析")


def test_solve_cacheable_and_confirm_summary():
    """不缓存超时/预算不足/未完成复评结果；prepare 确认摘要保留 seed_sweep/evalGuard/敏感性状态。"""
    mod = load_mod()
    ok_payload = {"solution_found": True, "results": [{"seed_sweep": {"incomplete": False}}],
                  "evalGuard": {"timedOut": False, "budgetExhausted": False}}
    assert mod.solve_payload_cacheable(ok_payload) is True
    for bad in (
        {"__error": "timeout"},
        {"verdict": "incomplete_seed_sweep"},
        {"evalGuard": {"timedOut": True}},
        {"evalGuard": {"budgetExhausted": True}},
        {"seed_sweep": {"incomplete": True}},
        {"results": [{"seed_sweep": {"incomplete": True}}]},
    ):
        assert mod.solve_payload_cacheable(bad) is False, bad
    payload = {
        "confirmed": False, "verdict": "incomplete_sensitivity",
        "seed_sweep": {"incomplete": False, "skippedCount": 0},
        "evalGuard": {"usedEvals": 2, "timedOut": False, "budgetExhausted": True},
        "sensitivity_safe": False, "sensitivity_incomplete": True,
        "sensitivity_skipped_reason": None,
        "skipped_sensitivity": [{"stage": "s", "attackMult": 1.5,
                                 "reason": "eval_budget_exhausted"}],
    }
    payload["sensitivity_blockers"] = ["incomplete_seed_sweep"]
    payload["policy"] = "column"
    summary = mod.build_prepare_confirm_summary(payload, "/tmp/confirm.json")
    assert summary["seed_sweep"] == payload["seed_sweep"], summary
    assert summary["eval_guard"] == payload["evalGuard"], summary
    assert summary["sensitivity_incomplete"] is True and summary["confirmed"] is False
    assert summary["skipped_sensitivity"] == payload["skipped_sensitivity"], summary
    assert summary["sensitivity_blockers"] == ["incomplete_seed_sweep"], summary
    assert summary["policy"] == "column", summary
    args_to = mod.build_parser().parse_args([
        "--op", "prepare", "--stage", "2", "--solve-timeout", "180", "--solve-time-limit", "600"])
    assert mod.solve_command_timeout(args_to) == 630, mod.solve_command_timeout(args_to)
    with tempfile.TemporaryDirectory() as td:
        args_a = mod.build_parser().parse_args([
            "--op", "prepare", "--stage", "2", "--policy", "column",
            "--own-file", os.path.join(td, "own"), "--panel-file", os.path.join(td, "panel"),
            "--owned-file", os.path.join(td, "owned")])
        args_b = mod.build_parser().parse_args([
            "--op", "prepare", "--stage", "2", "--policy", "kill",
            "--own-file", os.path.join(td, "own"), "--panel-file", os.path.join(td, "panel"),
            "--owned-file", os.path.join(td, "owned")])
        key_a = mod.prepare_solve_cache_key(args_a, {}, {"files": {}}, None)
        key_b = mod.prepare_solve_cache_key(args_b, {}, {"files": {}}, None)
        assert key_a != key_b, (key_a, key_b)
    code, msg = mod.classify_prepare_failure(
        [{"verdict": "incomplete_seed_sweep"}], [{"code": "seed_sweep_incomplete"}])
    assert code == "incomplete_seed_sweep" and "不能判定无解" in msg and "重试" in msg, (code, msg)
    code2, msg2 = mod.classify_prepare_failure(
        [{"verdict": "no_solution_found"}], [{"code": "no_qualifying_lineup"}])
    assert code2 == "no_qualifying_lineup" and "未找到可行解" in msg2, (code2, msg2)
    print("  ok  求解缓存拒绝不完整结果；prepare 确认摘要/失败分类保留预算与未完成语义")


def test_non_streaming_timeout_kills_process_group():
    """prepare 非流式子进程超时同样按进程组清理，不遗留 solve/confirm 子进程。"""
    mod = load_mod()
    import time
    with tempfile.TemporaryDirectory() as td:
        script = os.path.join(td, "spawn.py")
        pid_file = os.path.join(td, "child.pid")
        out_path = os.path.join(td, "out.json")
        open(script, "w", encoding="utf-8").write(
            "import os, subprocess, sys, time\n"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            "fd = os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)\n"
            "os.write(fd, str(p.pid).encode('ascii'))\n"
            "os.fsync(fd)\n"
            "os.close(fd)\n"
            "time.sleep(30)\n")
        payload = mod._run_json_command(
            [sys.executable, script, out_path, pid_file], out_path, 2.0)
        assert "命令超时" in str(payload.get("__error")), payload
        child_pid = int(open(pid_file, encoding="utf-8").read())
        alive = True
        deadline = time.time() + 3.0
        while time.time() < deadline:
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                alive = False
                break
            time.sleep(0.05)
        assert alive is False, f"子进程 {child_pid} 仍存活"
        print("  ok  prepare 非流式超时清理整棵子进程树")


def test_build_solve_and_confirm_commands():
    """prepare 实际子进程命令构造：关卡单配对不手工传 --summon-pair、显式配对传参、confirm 限制与进度前缀。"""
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out_path = os.path.join(td, "solve.json")
        args = mod.build_parser().parse_args([
            "--op", "prepare", "--stage", "2",
            "--own-file", os.path.join(td, "own.json"),
            "--panel-file", os.path.join(td, "panels.json"),
            "--owned-file", os.path.join(td, "owned.json"),
            "--replay-file", os.path.join(td, "replay.json"),
            "--solve-max-evals", "40", "--solve-time-limit", "20",
            "--solve-progress-every", "5", "--solve-prune-assumption-uses",
            "--solve-max-rounds", "4",
            "--confirm-max-evals", "12", "--confirm-time-limit", "9",
            "--confirm-progress-every", "2", "--policy", "kill",
        ])
        for attr, val in (("confirm_max_evals", 12), ("confirm_time_limit", 9),
                          ("confirm_progress_every", 2)):
            assert getattr(args, attr) == val, (attr, getattr(args, attr))
        stage_pair = {"owner": "319497", "contract": "319314", "_fromStage": True}
        cmd, prefix = mod.build_solve_command(
            args, stage_file=os.path.join(td, "stage.json"), stage_name="wen2",
            profile_flags=["--stargod-file", "sg.json"], battle_seeds=[1, 2],
            seed_top_k=1, stage_slots=7, out_path=out_path, tag="stagepair1",
            pair=stage_pair)
        assert "--summon-pair" not in cmd, cmd
        assert cmd[cmd.index("--slots") + 1] == "7", cmd
        assert cmd[cmd.index("--stage-file") + 1] == os.path.join(td, "stage.json")
        assert cmd[cmd.index("--max-evals") + 1] == "40"
        assert cmd[cmd.index("--time-limit") + 1] == "20"
        assert cmd[cmd.index("--progress-every") + 1] == "5"
        assert cmd[cmd.index("--max-rounds") + 1] == "4"
        assert "--prune-assumption-uses" in cmd and "--quiet" in cmd
        assert cmd[cmd.index("--policy") + 1] == "kill", cmd
        assert "--affix-search" in cmd and "--affix" not in cmd, cmd
        assert prefix == "[solve:stagepair1] ", prefix
        explicit_pair = {"owner": "319497", "contract": "319314"}
        cmd2, _ = mod.build_solve_command(
            args, stage_file=None, stage_name="2", profile_flags=[],
            battle_seeds=[1], seed_top_k=1, stage_slots=6, out_path=out_path,
            tag="pair1", pair=explicit_pair)
        assert cmd2[cmd2.index("--stage") + 1] == "2", cmd2
        assert cmd2[cmd2.index("--summon-pair") + 1] == "319497:319314", cmd2
        confirm_out = os.path.join(td, "confirm.json")
        ccmd, cprefix = mod.build_confirm_command(
            args, stage_file=os.path.join(td, "stage.json"), stage_name="wen2",
            profile_flags=["--stargod-file", "sg.json"], battle_seeds=[1, 2],
            stage_slots=7, out_path=confirm_out, chosen_pair=explicit_pair)
        assert ccmd[ccmd.index("--lineup-file") + 1] == os.path.join(td, "lineup.json"), ccmd
        assert ccmd[ccmd.index("--stage-file") + 1] == os.path.join(td, "stage.json")
        assert ccmd[ccmd.index("--replay-file") + 1] == os.path.join(td, "replay.json")
        assert ccmd[ccmd.index("--max-evals") + 1] == "12"
        assert ccmd[ccmd.index("--time-limit") + 1] == "9"
        assert ccmd[ccmd.index("--progress-every") + 1] == "2"
        assert ccmd[ccmd.index("--max-rounds") + 1] == "4"
        assert ccmd[ccmd.index("--slots") + 1] == "7"
        assert ccmd[ccmd.index("--summon-pair") + 1] == "319497:319314"
        assert ccmd[ccmd.index("--policy") + 1] == "kill", ccmd
        assert cprefix == "[confirm] ", cprefix
        ccmd2, _ = mod.build_confirm_command(
            args, stage_file=None, stage_name="2", profile_flags=[],
            battle_seeds=[1], stage_slots=6, out_path=confirm_out, chosen_pair=None)
        assert ccmd2[ccmd2.index("--stages") + 1] == "2", ccmd2
        assert "--slots" not in ccmd2 and "--summon-pair" not in ccmd2, ccmd2
        args.affix = 4
        acmd, _ = mod.build_solve_command(
            args, stage_file=None, stage_name="2", profile_flags=[],
            battle_seeds=[1], seed_top_k=1, stage_slots=6, out_path=out_path,
            tag="pair1", pair=explicit_pair)
        assert acmd[acmd.index("--affix") + 1] == "4" and "--affix-search" not in acmd, acmd
        ccmd3, _ = mod.build_confirm_command(
            args, stage_file=None, stage_name="2", profile_flags=[],
            battle_seeds=[1], stage_slots=6, out_path=confirm_out,
            chosen_pair=None, affix=4)
        assert ccmd3[ccmd3.index("--affix") + 1] == "4", ccmd3
    default_args = mod.build_parser().parse_args(["--op", "prepare", "--stage", "2"])
    assert default_args.policy == "column" and default_args.affix is None, default_args
    print("  ok  prepare solve/confirm 命令构造与参数前缀")


def test_prepare_offline_e2e_policy_and_timeout():
    """prepare 离线端到端：policy 同时传给 solve/confirm，求解子进程超时覆盖 --solve-time-limit。"""
    with tempfile.TemporaryDirectory() as td:
        stage = os.path.join(td, "stage.json")
        own = os.path.join(td, "own.json")
        panel = os.path.join(td, "panel.json")
        owned = os.path.join(td, "owned.json")
        out = os.path.join(td, "out.json")
        json.dump({"id": "prep-e2e",
                   "enemy": [{"cell": 4, "sid": "319666"}],
                   "constraints": {"own_slots": 1, "max_soul_masters": 1},
                   "rule": {"round_start_winner": {"side": "A", "round": 1}}},
                  open(stage, "w", encoding="utf-8"))
        json.dump({"own_pool": ["321299"]}, open(own, "w", encoding="utf-8"))
        json.dump({"321299": {"life": 10000000, "pa": 10000000, "pd": 10000000,
                              "ma": 10000000, "md": 10000000, "speed": 9999}},
                  open(panel, "w", encoding="utf-8"))
        json.dump({"pets": [{"id": 1, "raceId": 321299, "name": "[灵初]万灵圣冕·究",
                             "attr": "神无极", "bag": "pack", "power": 1000}]},
                  open(owned, "w", encoding="utf-8"), ensure_ascii=False)
        r = run_cli([
            "--op", "prepare", "--stage", "2", "--stage-file", stage,
            "--own-file", own, "--panel-file", panel, "--owned-file", owned,
            "--solve-jobs", "1", "--restarts", "1", "--seed-top-k", "1",
            "--battle-seeds", "1", "--solve-max-rounds", "3", "--policy", "kill",
            "--solve-time-limit", "600", "--no-solve-cache", "--out", out,
        ])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out, encoding="utf-8"))
        prep = data.get("prepare") or {}
        confirm = prep.get("confirm") or {}
        assert data.get("ok") is True and data.get("blocked") is not True, data
        assert prep.get("policy") == "kill" and confirm.get("policy") == "kill", (prep.get("policy"), confirm.get("policy"))
        limits = prep.get("solveLimits") or {}
        assert limits.get("policy") == "kill" and limits.get("subprocessTimeout") == 630, limits
        assert confirm.get("confirmed") is True and confirm.get("verdict") == "confirmed", confirm
        affix = prep.get("ownAffix") or {}
        assert 1 <= int(affix.get("id") or 0) <= 9, prep.get("ownAffix")
        assert prep.get("affix") == affix.get("id") and confirm.get("ownAffix") == affix, (prep, confirm)
        assert data.get("summary", {}).get("ownAffix") == affix, data.get("summary")
        steps = prep.get("nextSteps") or {}
        assert f"--affix {affix['id']}" in steps.get("setFormationPreview", ""), steps
        assert f"--affix {affix['id']}" in steps.get("setFormationApply", ""), steps
        print("  ok  prepare 离线端到端覆盖 policy 透传、求解超时与百变阵加成选择")


def test_strict_input_loaders_reject_corrupt_files():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        for fn in (mod.load_pool_sids, mod.load_prepare_state):
            try:
                fn(bad)
            except RuntimeError as exc:
                assert "读取失败" in str(exc), (fn.__name__, exc)
            else:
                raise AssertionError(f"{fn.__name__} 应拒绝损坏 JSON")
        try:
            mod.load_prepare_state(os.path.join(td, "missing.json"))
        except RuntimeError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("缺失状态文件应报错")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"own_pool": "bad"}, f)
        try:
            mod.load_pool_sids(bad)
        except RuntimeError as exc:
            assert "需要 sid 列表" in str(exc), exc
        else:
            raise AssertionError("非列表候选池应报错")
        orig = mod.load_fallback_module
        class BadFb:
            def enemy_units_from_log_observations(self, log_obs):
                raise ValueError("bad observations")
        mod.load_fallback_module = lambda: BadFb()
        try:
            try:
                mod.enemy_units_for_calibration({}, {}, "")
            except RuntimeError as exc:
                assert "解析战报敌方观测失败" in str(exc), exc
            else:
                raise AssertionError("观测解析异常应向上抛出")
        finally:
            mod.load_fallback_module = orig
        print("  ok  候选池与状态文件严格读取，观测解析异常不静默降级")


def test_owned_contracts_reject_malformed_cache_entries():
    mod = load_mod()
    oc = mod.load_owned_contracts_module()
    with tempfile.TemporaryDirectory() as td:
        idx = os.path.join(td, "index.json")
        json.dump({"rows": [["100", "[灵初]甲", "灵初", "神草"],
                            ["101", "[灵初]乙", "灵初", "神水"]]},
                  open(idx, "w", encoding="utf-8"))
        owned = os.path.join(td, "owned.json")
        with open(owned, "w", encoding="utf-8") as f:
            f.write("{bad")
        try:
            oc.load_owned_contracts(owned, index_path=idx)
        except ValueError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏拥有缓存应报错")
        cases = [
            ({"pets": ["bad"]}, "必须是对象"),
            ({"pets": [{"id": 1, "raceId": 10, "name": "[灵初]甲"},
                        {"id": "x", "raceId": 11, "name": "[灵初]乙"}]}, "id 非法"),
            ({"pets": [{"id": 1, "raceId": 10, "name": "[灵初]甲"},
                        {"id": 2, "raceId": 11, "name": "[灵初]乙",
                         "summonerId": "bad", "summonerRaceId": 10}]}, "summonerId 非法"),
            ({"pets": [{"id": 1, "raceId": 10, "name": "[灵初]甲"},
                        {"id": 2, "raceId": 11, "name": "未知契约兽",
                         "summonerId": 1, "summonerRaceId": 10}]}, "无法解析模型 sid"),
            ({"pets": [{"id": 1, "raceId": 10, "name": "未知召唤师"},
                        {"id": 2, "raceId": 11, "name": "[灵初]乙",
                         "summonerId": 1, "summonerRaceId": 10}]}, "召唤师存在但无法解析模型 sid"),
        ]
        for payload, needle in cases:
            with open(owned, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            try:
                oc.load_owned_contracts(owned, index_path=idx)
            except ValueError as exc:
                assert needle in str(exc), (payload, exc)
            else:
                raise AssertionError(f"应拒绝畸形拥有缓存：{payload}")
        with open(idx, "w", encoding="utf-8") as f:
            f.write("{bad")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": []}, f)
        try:
            oc.load_owned_contracts(owned, index_path=idx)
        except ValueError as exc:
            assert "图鉴索引读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏图鉴索引应报错")
    print("  ok  契约拥有缓存拒绝损坏、畸形归属与无法解析的契约条目")



class FakeClient:
    def __init__(self, mod, state, resp, *, fail_state_calls=()):
        self.mod = mod
        self.state = copy.deepcopy(state)
        self.resp = copy.deepcopy(resp)
        self.fail_state_calls = set(fail_state_calls)
        self.state_calls = 0
        self.action_calls = []

    def connect(self):
        return None

    def __enter__(self):
        return self

    def close(self):
        return None

    def eval(self, js):
        if self.mod.CMD_INFO in js:
            self.state_calls += 1
            if self.state_calls in self.fail_state_calls:
                raise RuntimeError("state boom")
            return copy.deepcopy(self.state)
        self.action_calls.append(js)
        return copy.deepcopy(self.resp)


def test_main_readback_exception_preserves_applied():
    mod = load_mod()
    state = {
        "response": {"p2": 0, "ft": 0, "po": 1, "pg": 0, "b0": {"oo": 0}},
        "gold": 60000,
    }
    fake = FakeClient(mod, state, {"r": 1}, fail_state_calls={2})
    orig = mod.load_api_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=lambda *a, **k: fake)
    try:
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.json")
            rc = mod.main([
                "--op", "fight", "--stage", "1", "--apply", "--user-said", "打",
                "--confirm-file", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "local_confirm.json"),
                "--out", out, "--wait-ms", "100",
            ])
            data = json.load(open(out, encoding="utf-8"))
    finally:
        mod.load_api_module = orig
    assert rc == 2
    assert data["applied"] is True and data["verified"] is False
    assert data["writeAttempted"] == 1 and data["writeOk"] == 1
    assert data["stateAfter"] is None
    assert "state boom" in (data["readbackError"] or "")
    assert any("写后回读异常" in x and "禁止自动重试" in x for x in data["errors"])
    assert len(fake.action_calls) == 1


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-lingchuwen 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
