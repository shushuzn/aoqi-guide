#!/usr/bin/env python3
"""逐梦之途回退离线测试（日志观测/关卡草稿与 CLI 门禁）：`python3 tests/test_aoqi_newbietraining_fallback_cli.py`。"""
from __future__ import annotations

import json
import os
import tempfile

from test_aoqi_newbietraining_fallback import load_mod, sample_enemy_team, sample_raw_br


def test_battle_log_observation_and_stage_draft():
    mod = load_mod()
    units = mod.normalize_enemy_pose(sample_enemy_team())
    assert [(u["slot"], u["cell"], u["raceId"]) for u in units] == [(2, 1, 7078), (4, 3, 6833)]
    resolved, missing = mod.resolve_enemy_models(units)
    assert not missing and all(u["modelExists"] for u in resolved), resolved
    obs = mod.extract_enemy_observations(sample_raw_br())
    own_obs = mod.extract_own_observations(sample_raw_br())
    assert obs["found"] is True and obs["battleId"] == 9001 and obs["roundCount"] == 2
    by_race = {str(u["raceId"]): u for u in obs["units"]}
    assert by_race["7078"]["cell"] == 1 and by_race["7078"]["maxHp"] == 1234567
    assert by_race["6833"]["cell"] == 3 and by_race["6833"]["vigour"] == 50
    assert own_obs["found"] is True and own_obs["units"][0]["vigour"] == 130
    ctx = {"stageId": "newbietraining-m6n45l3", "mapId": 6, "nodeId": 45,
           "levelIndex": 3, "nodeName": "精英1-无敌进化", "enemyTeamId": 33258}
    br_first = sample_raw_br()
    br_first["fr"] = [{"rl": [
        {"pr": 1, "cci": 100002, "si": 206953},
        {"pr": 1, "cci": 1, "si": 106486},
    ]}]
    stage, diffs = mod.build_stage_draft(ctx["stageId"], ctx, resolved, obs, own_obs,
                                         log_br=br_first)
    assert stage["id"] == "newbietraining-m6n45l3"
    assert stage["rule"]["turn_mode"] == "all" and "cycle_first_side" not in stage["rule"]
    assert stage["rule"]["officialRuleStatus"] == "found"
    assert stage["rule"]["officialRule"]["nodeName"] == "精英1-无敌进化"
    official_text = mod.clean_rule_text("1.己阵生效圣佑御魂·暗黑通灵技时，全阵双攻+40万，双防+20万\n2.推荐使用攻略阵容且全阵满级+满星神+满星源兽")
    assert stage["rule"]["text"] == official_text
    assert stage["rule"]["unmodeled_effects"] == []
    assert stage["rule"]["soul_skills_sids"] == ["318792"]
    assert stage["rule"]["stats_add"] == {"pa": 400000, "ma": 400000, "pd": 200000, "md": 200000}
    assert "enemy_stargod_mode" not in stage
    assert any(d["field"] == "rule.officialRuleStatus" and d["after"] == "found" for d in diffs)
    assert any(d["field"] == "rule.text" and "圣佑御魂" in d["after"] for d in diffs)
    assert not any(d["field"] == "enemy_stargod_mode" for d in diffs)
    sid1, sid2 = resolved[0]["sid"], resolved[1]["sid"]
    assert stage["enemy"] == [
        {"cell": 1, "sid": sid1, "raceId": 7078},
        {"cell": 3, "sid": sid2, "raceId": 6833},
    ]
    assert stage["enemy_panel"][sid1]["life"] == 1234567
    assert stage["enemy_panel"][sid2]["life"] == 2345678
    assert stage["enemy_flags"][sid1]["回气储备"] == 1
    assert "回气储备" not in stage["enemy_flags"].get(sid2, {})
    assert stage["rule"]["turn_mode"] == "all"
    assert stage["enemy_initial_vigour"] == {sid1: 130, sid2: 50}
    assert stage["own_initial_vigour"] == {"318832": 130}
    assert stage["battleLogEvidence"]["found"] is True and stage["battleLogEvidence"]["roundCount"] == 2
    assert stage["battleLogEvidence"]["observedOwnCount"] == 1
    assert any(d["field"] == "enemy_panel.life" and d["sid"] == sid1 for d in diffs)
    assert any(d["field"] == "own_initial_vigour" and d["sid"] == "318832" for d in diffs)
    stage_pair, _ = mod.build_stage_draft(ctx["stageId"], ctx, resolved, obs, own_obs,
                                          log_br=br_first, summon_pair="318913:318832")
    assert stage_pair["own_contracts"] == [{"owner": "318913", "contract": "318832"}]
    print("  ok  服务端日志敌阵观测与关卡草稿生成")


def test_cli_no_solve_and_missing_model_status():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        enemy_path = os.path.join(td, "enemy.json")
        log_path = os.path.join(td, "log.json")
        result_path = os.path.join(td, "result.json")
        own_path = os.path.join(td, "own.json")
        panel_path = os.path.join(td, "panels.json")
        out_path = os.path.join(td, "fallback.json")
        stage_path = os.path.join(td, "stage.json")
        with open(enemy_path, "w", encoding="utf-8") as f:
            json.dump(sample_enemy_team(), f, ensure_ascii=False)
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump({"raw": sample_raw_br()}, f, ensure_ascii=False)
        with open(own_path, "w", encoding="utf-8") as f:
            json.dump({"own_pool": ["7078", "6833"]}, f)
        with open(panel_path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({
                "stopReason": "battle-lost",
                "stopContext": {"mapId": 1, "nodeId": 1, "nodeIndex": 1,
                                "nodeName": "启程试炼", "levelIndex": 1,
                                "enemyTeamId": 33258,
                                "stageId": "newbietraining-m1n1l1"},
                "steps": [{"op": "challenge", "battleWin": 1, "battleLogPath": log_path}],
            }, f, ensure_ascii=False)
        code, summary = mod.run_fallback(mod.build_parser().parse_args([
            "--result", result_path, "--enemy-team", enemy_path,
            "--battle-log", log_path, "--stage-out", stage_path, "--out", out_path,
            "--own-file", own_path, "--panel-file", panel_path, "--no-solve",
        ]))
        assert code == 0 and summary["ok"] is True, summary
        assert summary["stageSource"] == "server-log-draft" and summary["battleLogFound"] is True
        assert summary["sim"]["status"] == "skipped"
        assert summary["ruleUnmodeledEffects"] == []
        simple_stage = json.load(open(stage_path, encoding="utf-8"))
        assert simple_stage["rule"]["turn_mode"] == "all" and simple_stage["rule"]["win_condition"]["type"] == "eliminate_all"
        assert os.path.exists(stage_path) and os.path.exists(out_path)

        # 节点38第1小关：官方规则“需1个大回合击杀所有敌人 + 神平衡职业双攻双防大幅提升”
        # 回合限制可建模；职业强化无数值倍率未建模 → 阻断求解而不是给出 no_solution_found
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({
                "stopReason": "battle-lost",
                "stopContext": {"mapId": 5, "nodeId": 38, "nodeIndex": 3,
                                "nodeName": "职业特训", "levelIndex": 1,
                                "enemyTeamId": 33230, "stageId": "newbietraining-m5n38l1"},
                "steps": [{"op": "challenge", "battleWin": 1, "battleLogPath": log_path}],
            }, f, ensure_ascii=False)
        code_gate, summary_gate = mod.run_fallback(mod.build_parser().parse_args([
            "--result", result_path, "--enemy-team", enemy_path,
            "--battle-log", log_path, "--stage-out", os.path.join(td, "stage38.json"),
            "--out", os.path.join(td, "out38.json"),
            "--own-file", own_path, "--panel-file", panel_path, "--no-solve",
        ]))
        assert code_gate == 3 and summary_gate["ok"] is False
        assert summary_gate["sim"]["status"] == "blocked-unmodeled-rule"
        assert any("unmodeledRule" in e for e in summary_gate["errors"])
        assert any(e["kind"] == "role_stat_buff" and e["role"] == "神平衡"
                   for e in summary_gate["ruleUnmodeledEffects"])
        stage38 = json.load(open(os.path.join(td, "stage38.json"), encoding="utf-8"))
        assert stage38["rule"]["round_start_winner"] == {"side": "B", "round": 2}
        assert stage38["rule"]["officialRule"]["killAllRounds"] == 1
        assert "神平衡职业" in stage38["rule"]["text"]

        # 非 battle-lost 不应进入回退
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({"stopReason": "quick-pass-failed"}, f)
        try:
            mod.run_fallback(mod.build_parser().parse_args(["--result", result_path, "--out", out_path]))
        except mod.FallbackError as e:
            assert "battle-lost" in str(e)
        else:
            raise AssertionError("非 battle-lost 应被拒绝")

        # 缺模型时列出 missingModels，不执行求解
        bad_enemy = {"pose": [{"slot": 2, "pet": {
            "raceId": 999999, "name": "[灵初]不存在测试精灵", "attr": "神光"}}]}
        enemy_path2 = os.path.join(td, "enemy2.json")
        with open(enemy_path2, "w", encoding="utf-8") as f:
            json.dump(bad_enemy, f, ensure_ascii=False)
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({
                "stopReason": "battle-lost",
                "stopContext": {"mapId": 6, "nodeId": 45, "nodeName": "x", "levelIndex": 3,
                                "enemyTeamId": 1, "stageId": "newbietraining-m6n45l3b"},
                "steps": [],
            }, f, ensure_ascii=False)
        code2, summary2 = mod.run_fallback(mod.build_parser().parse_args([
            "--result", result_path, "--enemy-team", enemy_path2,
            "--stage-out", os.path.join(td, "stage2.json"), "--out", os.path.join(td, "out2.json"),
            "--own-file", own_path, "--panel-file", panel_path, "--no-solve",
        ]))
        assert code2 == 3 and summary2["ok"] is False
        assert summary2["missingModels"] and summary2["sim"]["status"] == "blocked-missing-data"
    print("  ok  CLI 无求解模式、门禁与缺失模型拦截")




def main():
    test_battle_log_observation_and_stage_draft()
    test_cli_no_solve_and_missing_model_status()
    print("aoqi-newbietraining-fallback cli tests passed")


if __name__ == "__main__":
    main()
