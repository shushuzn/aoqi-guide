#!/usr/bin/env python3
"""战报回放门禁回归：`python3 tests/test_sim_replay_gate.py`。"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile

from sim_test_common import SIM_DIR, check, finish

sys.path.insert(0, SIM_DIR)
import replay_gate as rg  # noqa: E402
from engine import Battle, load_rules  # noqa: E402

SID = "317791"
STATS = {"life": 1000000, "pa": 100000, "pd": 100000,
         "ma": 100000, "md": 100000, "speed": 1000}


def make_stage():
    return {
        "id": "replay-gate-test",
        "name": "replay-gate-test",
        "modes": [],
        "enemy": [{"cell": 0, "sid": SID}],
        "enemy_panel": {SID: {**STATS, "life": 1000}},
        "own_initial_vigour": {SID: 100},
        "enemy_initial_vigour": {SID: 100},
        "enemy_flags": {},
        "rule": {},
    }


def make_log_from_sim(stage, panels):
    rules = load_rules()
    st = copy.deepcopy(stage)
    st["own_panel"] = copy.deepcopy(panels)
    b = Battle(rules, st, [(0, SID)], [(0, SID)], max_rounds=3, seed=1, policy="column")
    b._assign_dragon_lord_authority()
    for u in b.units:
        b._fire("battle_start", u)
    own_max = [u.max_hp for u in b.by_side["A"]][0]
    enemy_max = [u.max_hp for u in b.by_side["B"]][0]
    # 重新构造一场同 seed 对战并记录主行动 trace
    b2 = Battle(rules, copy.deepcopy(st), [(0, SID)], [(0, SID)], max_rounds=30, seed=1, policy="column")
    res = b2.run()
    model = rg.load_json(os.path.join(SIM_DIR, "models", f"{SID}.json"))
    name = model.get("name")
    race = model.get("raceId")
    br = {
        "bi": 123456,
        "win": 0 if res["winner"] == "A" else 1,
        "or": {"team": [
            {"players": [{"cts": [{"id": 151, "raceId": race, "name": name, "x": 0, "y": 0,
                                    "maxHp": own_max, "hp": own_max, "vigour": 100, "shp": 0}]}]},
            {"players": [{"cts": [{"id": 25, "raceId": race, "name": name, "x": 0, "y": 0,
                                    "maxHp": enemy_max, "hp": enemy_max, "vigour": 100, "shp": 0}]}]},
        ]},
        "fr": [{"rl": []}],
    }
    # 按引擎主行动 trace 造服务端 rl；同一 pr 每方只保留第一次主行动
    rl = []
    seen = set()
    for i, a in enumerate(b2.action_trace):
        cti = 0 if a["side"] == "A" else 1
        key = (a["round"], cti)
        if key in seen:
            continue
        seen.add(key)
        uid = 151 if cti == 0 else 25
        rl.append({
            "pr": len(seen), "cti": cti, "cci": uid,
            "si": 206491 if a["kind"] == "super" else 106472,
        })
        if len(rl) >= 6:
            break
    br["fr"][0]["rl"] = rl
    log = {"schema": "aoqi-server-battlelog/1", "raw": br}
    return log, res, b2.action_trace


def test_extract_actions_and_vigour():
    br = {
        "or": {"team": [
            {"players": [{"cts": [{"id": 10, "x": 1, "y": 0, "vigour": 130, "maxHp": 100}]}]},
            {"players": [{"cts": [{"id": 20, "x": 2, "y": 1, "vigour": 80, "maxHp": 200}]}]},
        ]},
        "fr": [{"rl": [
            {"pr": 1, "cti": 0, "cci": 10, "si": 206491},
            {"pr": 1, "cti": 0, "cci": 10, "si": 106472},
            {"pr": 1, "cti": 1, "cci": 20, "si": 106472},
        ]}],
    }
    actions = rg.extract_main_actions(br)
    check("动作提取: 每方每 pr 只取首个主行动并映射站位/普超",
          len(actions) == 2 and actions[0]["cell"] == 1 and actions[0]["kind"] == "super"
          and actions[1]["cell"] == 5 and actions[1]["kind"] == "normal", str(actions))
    own = rg.extract_team_obs(br, 0)
    enemy = rg.extract_team_obs(br, 1)
    stage = {"own_initial_vigour": {}, "enemy": [{"cell": 5, "sid": "20"}],
             "enemy_initial_vigour": {}, "enemy_flags": {}}
    mis, _ = rg.check_initial_vigour(stage, own, enemy, [(1, "10")])
    fields = {(m["field"], m["sid"], m["stage"]) for m in mis}
    check("初始气势: 己方缺显式条目与敌方<100无回气储备均报错",
          ("own_initial_vigour", "10", None) in fields
          and ("enemy_initial_vigour", "20", None) in fields, str(mis))
    stage["own_initial_vigour"] = {"10": 130}
    stage["enemy_initial_vigour"] = {"20": 80}
    mis2, _ = rg.check_initial_vigour(stage, own, enemy, [(1, "10")])
    check("初始气势: 显式匹配通过", mis2 == [], str(mis2))


def test_extract_actions_uses_seq_queue_and_duplicate_cells():
    # 己方 10 主行动、11 是额外通灵出手（seqa 仍含 11）；敌方 20 为主行动、21 为伴随单位（不在 seqb）
    br = {
        "or": {"team": [
            {"players": [{"cts": [
                {"id": 10, "x": 0, "y": 0, "vigour": 130},
                {"id": 11, "x": 1, "y": 0, "vigour": 50},
            ]}]},
            {"players": [{"cts": [
                {"id": 20, "x": 0, "y": 0, "raceId": 9001, "vigour": 50},
                {"id": 21, "x": 0, "y": 0, "raceId": 9002, "vigour": 0},
            ]}]},
        ]},
        "fr": [{"rl": [
            {"pr": 1, "cti": 0, "cci": 10, "si": 106472, "seqa": [11]},
            {"pr": 2, "cti": 0, "cci": 11, "si": 206472, "seqa": [10, 11]},
            {"pr": 3, "cti": 0, "cci": 11, "si": 106472, "seqa": [10]},
            {"pr": 1, "cti": 1, "cci": 20, "si": 206472, "seqb": []},
            {"pr": 2, "cti": 1, "cci": 21, "si": 106472, "seqb": [20]},
            {"pr": 3, "cti": 1, "cci": 20, "si": 106472, "seqb": []},
        ]}],
    }
    actions = rg.extract_main_actions(br)
    got = [(a["pr"], a["side"], a["cell"], a["uid"]) for a in actions]
    assert got == [(1, "A", 0, 10), (3, "A", 1, 11), (1, "B", 0, 20), (3, "B", 0, 20)], got
    # 同格 owner + 伴随：按 raceId 匹配各自初始气势
    stage = {
        "own_initial_vigour": {"10": 130, "11": 50},
        "enemy": [{"cell": 0, "sid": "9001", "raceId": 9001},
                  {"cell": 0, "sid": "9002", "raceId": 9002}],
        "enemy_initial_vigour": {"9001": 50, "9002": 0},
        "enemy_flags": {"9002": {"回气储备": 1}},
    }
    own = rg.extract_team_obs(br, 0)
    enemy = rg.extract_team_obs(br, 1)
    mis, _ = rg.check_initial_vigour(stage, own, enemy, [(0, "10"), (1, "11")])
    check("动作提取: seqa/seqb 余队列排除额外/伴随动作且同格气势按 raceId 匹配",
          mis == [], str(mis))


def test_contract_revive_audit():
    with tempfile.TemporaryDirectory() as td:
        model = {
            "sid": "100", "name": "带契约复生测试",
            "revives": [{"pct": 1.0}],
            "triggers": [{"on": "battle_start", "do": [
                {"op": "grant_revive", "sid": "200", "times": 1}]}],
        }
        with open(os.path.join(td, "100.json"), "w", encoding="utf-8") as f:
            json.dump(model, f, ensure_ascii=False)
        issues = rg.audit_contract_revive([(0, "100")], td)
        check("契约复生: 未带契约目标时无条件 revives 被拦截",
              len(issues) == 1 and issues[0]["missingContracts"] == ["200"], str(issues))
        ok = rg.audit_contract_revive([(0, "100"), (1, "200")], td)
        check("契约复生: 契约目标在阵时放行", ok == [], str(ok))


def test_owned_contracts_injection():
    owned = {"available": True, "pairs": [
        {"owner": "318913", "contract": "318832"},
        {"owner": "9001", "contract": "9002"},
    ]}
    contracts = rg.resolve_lineup_contracts([(3, "318913"), (6, "318832"), (0, "318910")], owned)
    check("契约注入: 只取双方都在本阵的配对",
          contracts == [{"owner": "318913", "contract": "318832"}], str(contracts))
    st = rg.apply_owned_contracts({"id": "x"}, contracts)
    check("契约注入: 写入 own_contracts 且不修改原关卡",
          st.get("own_contracts") == contracts and "own_contracts" not in {"id": "x"}, str(st))
    check("契约注入: 未传拥有清单时不生成 own_contracts",
          rg.resolve_lineup_contracts([(3, "318913"), (6, "318832")], {}) == [])


def test_replay_gate_cli_roundtrip():
    stage = make_stage()
    panels = {SID: dict(STATS)}
    log, res, trace = make_log_from_sim(stage, panels)
    check("回放门禁夹具: 引擎产出主行动 trace", len(trace) > 0, str(trace))
    with tempfile.TemporaryDirectory() as td:
        stage_path = os.path.join(td, "stage.json")
        log_path = os.path.join(td, "log.json")
        panel_path = os.path.join(td, "panels.json")
        out_path = os.path.join(td, "gate.json")
        with open(stage_path, "w", encoding="utf-8") as f:
            json.dump(stage, f)
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(log, f)
        with open(panel_path, "w", encoding="utf-8") as f:
            json.dump(panels, f)
        flags_path = os.path.join(td, "flags.json")
        with open(flags_path, "w", encoding="utf-8") as f:
            json.dump({SID: {"强化之力": 50}}, f)
        rc = rg.main([
            "--battle-log", log_path, "--stage-file", stage_path,
            "--panel-file", panel_path, "--flags-file", flags_path, "--seeds", "1",
            "--max-rounds", "30", "--out", out_path, "--quiet",
        ])
        doc = json.load(open(out_path, encoding="utf-8"))
        log_sha = hashlib.sha256(open(log_path, "rb").read()).hexdigest()
        check("回放门禁: 与引擎同源战报通过四类核对",
              rc == 0 and doc.get("ok") is True
              and doc.get("schema") == "aoqi-replay-gate/1"
              and doc.get("stage") == "replay-gate-test"
              and doc.get("battleLogSha256") == log_sha
              and all(doc["checks"][k]["ok"] for k in
                      ("initialVigour", "contractRevive", "maxHp", "initialShield",
                       "openingActions", "outcomeReplay"))
              and doc["profileFiles"]["flags"] == os.path.abspath(flags_path)
              and doc["profileFiles"]["panelCount"] == 1, str(doc))

        # 初始气势缺项必须拦截
        bad_stage = copy.deepcopy(stage)
        bad_stage["own_initial_vigour"] = {}
        with open(stage_path, "w", encoding="utf-8") as f:
            json.dump(bad_stage, f)
        rc2 = rg.main([
            "--battle-log", log_path, "--stage-file", stage_path,
            "--panel-file", panel_path, "--seeds", "1",
            "--max-rounds", "30", "--out", out_path, "--quiet",
        ])
        doc2 = json.load(open(out_path, encoding="utf-8"))
        check("回放门禁: 初始气势缺项返回 2 并列出 mismatch",
              rc2 == 2 and doc2.get("ok") is False
              and any(m.get("field") == "own_initial_vigour"
                      for m in doc2["checks"]["initialVigour"]["mismatches"]), str(doc2))

        # 进场前变身未建模必须拦截
        opening_log = copy.deepcopy(log)
        opening_log["raw"]["fr"][0]["rl"].insert(0, {
            "orrt": 2, "si": None,
            "trl": [{"tci": 151, "tn": {"rl": [{"cf": 317791, "cr": 9999, "o": 1, "t": 1}]}}],
        })
        with open(stage_path, "w", encoding="utf-8") as f:
            json.dump(stage, f)
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(opening_log, f)
        rc3 = rg.main([
            "--battle-log", log_path, "--stage-file", stage_path,
            "--panel-file", panel_path, "--seeds", "1",
            "--max-rounds", "30", "--out", out_path, "--quiet",
        ])
        doc3 = json.load(open(out_path, encoding="utf-8"))
        check("回放门禁: 开场变身未建模阻断 ok",
              rc3 == 2 and doc3.get("ok") is False
              and doc3["checks"]["openingActions"]["ok"] is False
              and any(g["kind"] == "opening_transform_model_missing"
                      for g in doc3["checks"]["openingActions"]["gaps"]), str(doc3))


def test_log_lineup_resolution_and_opening():
    br = {
        "or": {"team": [{"players": [{"cts": [{
            "id": 224, "raceId": 6711, "name": "[灵初]御鼎龙尊·圣主", "x": 1, "y": 0}]}]}]},
        "fr": [{"rl": [
            {"orrt": 2, "si": None, "trl": [{"tci": 224, "tpn": "[灵初]御鼎龙尊·圣主",
                                              "tn": {"rl": [{"cf": 6711, "cr": 9001, "o": 1, "t": 1}]}}]},
            {"orrt": 1, "si": 106711, "cti": 0, "cci": 224, "trl": []},
            {"orrt": 2, "si": None, "trl": [{"tci": 224, "tpn": "[灵初]御鼎龙尊·圣主",
                                              "tn": {"rl": [{"cf": 9001, "cr": 8888, "o": 1, "t": 1}]}}]},
        ]}],
    }
    models_dir = os.path.join(SIM_DIR, "models")
    res_no_owned = rg.derive_lineup_from_log(br, models_dir)
    check("日志阵容解析: 同名模型按 raceId 排除别名 sid",
          len(res_no_owned) == 1 and res_no_owned[0][1] == "319497", str(res_no_owned))
    owned = {"available": True, "pet_by_sid": {"319497": {"id": 224}}}
    res_owned = rg.derive_lineup_from_log(br, models_dir, owned=owned)
    check("日志阵容解析: 拥有清单实例 id 优先映射规范 sid",
          res_owned == res_no_owned, str(res_owned))
    from log_events import extract_opening_actions, opening_model_gaps
    op = extract_opening_actions(br)
    gaps = opening_model_gaps(op, models_dir)
    check("开场动作解析: 只解析首条主行动前变身并转成模型缺口",
          op.get("available") and op["actionCount"] == 1 and len(op["transforms"]) == 1
          and op["transforms"][0]["side"] == "A"
          and any(g["kind"] == "opening_transform_model_missing" for g in gaps),
          str(gaps))


def test_compare_trace():
    real = [{"side": "A", "cell": 0, "kind": "super"},
            {"side": "B", "cell": 0, "kind": "normal"},
            {"side": "A", "cell": 1, "kind": "normal"}]
    same = rg.compare_trace(real, [dict(x) for x in real])
    check("trace 对比: 前3主行动一致通过", same["passed"] and same["matchedPrefix"] == 3, str(same))
    drift = rg.compare_trace(real, [real[0], {"side": "B", "cell": 0, "kind": "super"}])
    check("trace 对比: 类型漂移在第三项前即失败", not drift["passed"], str(drift))


def test_initial_shield_check():
    stage = make_stage()
    stage["enemy_initial_shield"] = {SID: 500}
    rules = load_rules()
    own = [{"cell": 0, "shp": 0}]
    enemy = [{"cell": 0, "shp": 500}]
    ok = rg.check_initial_shield(stage, own, enemy, [(0, SID)], {}, {}, {}, rules)
    bad = rg.check_initial_shield(stage, own, [{"cell": 0, "shp": 900}],
                                  [(0, SID)], {}, {}, {}, rules)
    check("回放门禁: 进场灵盾 shp 与关卡初始灵盾一致通过、不一致报错",
          ok == [] and len(bad) == 1 and bad[0]["sid"] == SID,
          f"ok={ok} bad={bad}")
    br = {"or": {"team": [{"players": [{"cts": [
        {"id": 1, "raceId": 1, "name": "x", "x": 0, "y": 0, "shp": 123}]}]}]}}
    # 关卡全队固定属性（如赛季养成加成）必须先于进场生命比对生效
    st_add = copy.deepcopy(stage)
    st_add["rule"] = {"type": "newbietraining"}
    st_add["own_team_stats_add"] = {"pa": 1000, "ma": 1000, "pd": 1000, "md": 1000, "life": 200000}
    panels = {SID: dict(STATS)}
    hp_bad = rg.check_max_hp(st_add, [{"cell": 0, "maxHp": 2000000}], [], [(0, SID)],
                             panels, None, None, rules)
    hp_ok = rg.check_max_hp(st_add, [{"cell": 0, "maxHp": 2200000}], [], [(0, SID)],
                            panels, None, None, rules)
    check("回放门禁: own_team_stats_add 计入进场 maxHp 核对",
          len(hp_bad) == 1 and hp_ok == []
          and abs(hp_bad[0]["simulated"] - 2200000) < 1e-6,
          f"hp_bad={hp_bad} hp_ok={hp_ok}")
    check("回放门禁: extract_team_obs 提取 shp",
          rg.extract_team_obs(br, 0)[0].get("shp") == 123, str(rg.extract_team_obs(br, 0)))


def test_stage_contract_issues():
    stage = {"own_contracts": [{"owner": "o", "contract": "c"}]}
    check("回放门禁: stage own_contracts 任意站位通过",
          rg.stage_contract_issues(stage, [(1, "o"), (2, "c")]) == []
          and rg.stage_contract_issues(stage, [(1, "c"), (2, "o")]) == []
          and rg.stage_contract_issues(stage, [(0, "c"), (8, "o")]) == [], "")
    issues2 = rg.stage_contract_issues(stage, [(2, "c"), (5, "x")])
    check("回放门禁: stage own_contracts 契约兽缺召唤师报错",
          len(issues2) == 1 and "缺少召唤师" in issues2[0]["reason"], str(issues2))
    check("回放门禁: stage own_contracts 仅召唤师上阵不强制契约兽",
          rg.stage_contract_issues(stage, [(1, "o")]) == [], "")


def main() -> int:
    test_extract_actions_and_vigour()
    test_extract_actions_uses_seq_queue_and_duplicate_cells()
    test_contract_revive_audit()
    test_owned_contracts_injection()
    test_replay_gate_cli_roundtrip()
    test_stage_contract_issues()
    test_log_lineup_resolution_and_opening()
    test_compare_trace()
    test_initial_shield_check()
    print("sim replay_gate tests passed")
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
