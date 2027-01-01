# -*- coding: utf-8 -*-
"""灵初正理挑战标准包装的离线回归。"""
import importlib.util
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-lingchuzhengli.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_lingchuzhengli", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_parse_info_and_next_stage():
    mod = load_mod()
    st = mod.parse_info_response({"p0": 1, "p1": 1, "p2": 0, "p3": 0, "p4": 0, "p5": 0,
                                  "po": [False], "pg": [False], "r": 1, "ai": 5209}, 123456)
    assert st["passed"] == [1, 1, 0, 0, 0, 0]
    assert st["passedCount"] == 2
    assert st["complete"] is False
    assert st["nextStage"] == 3
    assert st["nextTeamId"] == 32441
    assert st["gold"] == 123456


def test_parse_info_complete():
    mod = load_mod()
    st = mod.parse_info_response({"p0": 1, "p1": 1, "p2": 1, "p3": 1, "p4": 1, "p5": 1,
                                  "po": [True], "pg": [True], "r": 1, "ai": 5209})
    assert st["complete"] is True
    assert st["nextStage"] is None and st["nextTeamId"] is None
    assert mod.build_plan("fight", st, 1)["allowed"] is False


def test_fight_plan_only_next_stage_and_role_mapping():
    mod = load_mod()
    st = mod.parse_info_response({"p0": 1, "p1": 0, "p2": 0, "p3": 0, "p4": 0, "p5": 0,
                                  "r": 1, "ai": 5209})
    assert mod.build_plan("fight", st, 1)["allowed"] is False
    p = mod.build_plan("fight", st, 2)
    assert p["allowed"] is True
    assert p["teamId"] == 32440
    assert p["request"] == {"cmd": "1019_1_0", "payload": {"ai": 5209, "role": "1"}}


def test_restart_requires_passed_stage_and_gold():
    mod = load_mod()
    st = mod.parse_info_response({"p0": 0, "p1": 0, "p2": 0, "p3": 0, "p4": 0, "p5": 0,
                                  "r": 1, "ai": 5209}, 999)
    assert mod.build_plan("restart", st, 1)["allowed"] is False
    st["passed"][0] = 1
    assert mod.build_plan("restart", st, 1)["blockedReasons"] == ["金币不足：需要 1000，当前 999"]
    st["gold"] = 1000
    p = mod.build_plan("restart", st, 1)
    assert p["allowed"] is True and p["request"]["cmd"] == "1019_1_2"


def test_build_action_js_checks_ai_and_payload():
    mod = load_mod()
    js = mod.build_action_js("1019_1_0", {"ai": 5209, "role": "0"}, 5000)
    assert "1019_1_0" in js and 'Number(p.ai) !== 5209' in js and '"role": "0"' in js
    assert "5209" in mod.build_state_js(1000)


def test_evaluate_outcome_win_but_illegal_not_verified():
    mod = load_mod()
    before = {"passed": [0, 0, 0, 0, 0, 0], "passedCount": 0}
    after = {"passed": [0, 0, 0, 0, 0, 0], "passedCount": 0}
    resp = {"r": 1, "ai": 5209, "br": {"win": 0}}
    out = mod.evaluate_outcome("fight", 1, before, after, resp)
    assert out["won"] is True and out["legalPass"] is False
    assert out["verified"] is False and out["verifiedByReadback"] is False
    after2 = {"passed": [1, 0, 0, 0, 0, 0], "passedCount": 1}
    out2 = mod.evaluate_outcome("fight", 1, before, after2, resp)
    assert out2["verified"] is True and out2["verifiedByReadback"] is True


def test_offline_cli_requires_outside_repo_and_writes(tmp_path):
    stfile = tmp_path / "state.json"
    stfile.write_text(json.dumps({"p0": 0, "p1": 0, "p2": 0, "p3": 0, "p4": 0, "p5": 0,
                                  "r": 1, "ai": 5209, "gold": 2000}), encoding="utf-8")
    out = tmp_path / "out.json"
    r = subprocess.run([sys.executable, SCRIPT, "--op", "info", "--offline",
                        "--state-file", str(stfile), "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["ok"] is True and data["readOnly"] is True
    assert data["summary"]["nextStage"] == 1


def test_local_confirm_gate_requires_confirmed_and_matching_stage(tmp_path):
    mod = load_mod()
    good = {
        "verdict": "confirmed", "confirmed": True, "policy": "column",
        "panels_complete": True, "models_complete": True,
        "rule_gaps": [], "model_gaps": [],
        "seed_sweep": {"incomplete": False}, "sensitivity_safe": True,
        "stages": [{"stage": "lingchuzhengli-1", "cleared": True, "lineup": [[0, "319314"]]}],
    }
    p = tmp_path / "confirm.json"
    p.write_text(json.dumps(good), encoding="utf-8")
    ok, issues, summary = mod.validate_local_confirm(str(p), 1)
    assert ok is True and issues == [] and summary["expectedStageId"] == "lingchuzhengli-1"
    # 阵位不匹配
    ok2, issues2, _ = mod.validate_local_confirm(str(p), 2)
    assert ok2 is False and any("lingchuzhengli-2" in x for x in issues2)
    # 未 confirmed / 规则缺口 / 模型缺口均拒绝
    for patch in ({"confirmed": False}, {"verdict": "failed"},
                  {"rule_gaps": ["x"]}, {"model_gaps": ["x"]},
                  {"panels_complete": False}, {"sensitivity_safe": False},
                  {"seed_sweep": {"incomplete": True}}):
        bad = dict(good); bad.update(patch)
        q = tmp_path / "bad.json"; q.write_text(json.dumps(bad), encoding="utf-8")
        ok3, _, _ = mod.validate_local_confirm(str(q), 1)
        assert ok3 is False, patch


def test_fight_apply_without_confirm_file_blocks_before_network(tmp_path):
    out = tmp_path / "out.json"
    r = subprocess.run([sys.executable, SCRIPT, "--op", "fight", "--stage", "1",
                        "--apply", "--user-said", "挑战灵初正理", "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert "本地模拟确认门禁未通过" in r.stderr
    assert not out.exists()
