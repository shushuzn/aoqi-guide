#!/usr/bin/env python3
"""aoqi-challenge-bridge.py 只读桥接回归测试。"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(name, filename):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)


def make_pet(pid, name, power, *, sid="1001", gift=(80, 100), unlit=0):
    return {
        "id": pid, "raceId": 1000 + pid, "sid": sid, "name": name, "power": power,
        "level": 120, "bag": "pack",
        "powerBreakdown": {
            "levelPower": 100, "maxLevelPower": 100,
            "giftPower": gift[0], "maxGiftPower": gift[1],
            "stargodPower": 100, "maxStargodPower": 100,
            "proficientPower": 0, "maxProficientPower": 0,
            "equipmentPower": 0, "maxEquipmentPower": 0,
        },
        "astrolabe": {"chainCount": 1, "slotCount": 2, "lightedCount": 2 - unlit,
                      "chains": [{"index": 1, "slots": [
                          {"index": 0, "isLighted": unlit < 1},
                          {"index": 1, "isLighted": unlit < 2}]}]},
        "sourceBeast": {"slots": [{"stageLevel": 7, "maxStageLevel": 7}]},
        "yuanhun": {"slots": [{"jobId": 1, "exclusiveId": 10, "isActivateExclusive": True}]},
        "stargod": {"slots": [{"state": 1, "index": 0, "level": 6}]},
    }


def fresh_state():
    return {
        "collectedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "pets": [make_pet(1, "[灵初]测试甲", 5000, gift=(80, 100), unlit=1)],
    }


def test_confirmed_plan_and_action_preview():
    mod = load_mod("bridge_confirmed_test", "aoqi-challenge-bridge.py")
    state = fresh_state()
    solve = {"solution_found": True, "verdict": "solved", "results": [{"state": [[0, "1001"]]}]}
    plan = mod.build_plan(
        state=state, stage={"id": "s1", "title": "测试关卡", "target_name": "测试目标"},
        stage_id="s1", solve_doc=solve, confirm_doc={"verdict": "confirmed"},
        state_path="/tmp/state.json", sid_index_path="/nonexistent-index.json",
    )
    assert plan["schema"] == "aoqi-challenge-bridge/1" and plan["readOnly"] is True
    assert plan["confirmStatus"] == "confirmed"
    assert plan["target"]["stageId"] == "s1" and plan["target"]["targetName"] == "测试目标"
    assert plan["lineupPets"][0]["petId"] == 1 and plan["lineupPets"][0]["mapped"] is True
    assert plan["bottlenecks"] and plan["recommendedActions"]
    assert plan["nextCommand"]["type"] == "challenge"
    assert all("--apply" not in (a.get("command") or "") for a in plan["recommendedActions"])
    assert plan["recommendedActions"][0]["challengeGoal"] is True
    assert plan["recommendedActions"][0]["challengeRelevance"] == "lineup_bottleneck"
    assert isinstance(plan["recommendedActions"][0].get("resourceWeight"), (int, float))
    assert all(isinstance(a.get("resourceWeight"), (int, float))
               for b in plan["bottlenecks"] for a in b.get("topActions") or [])
    assert "只读" in plan["notes"][0]
    print("  ok  桥接：confirmed 仅提示可进入挑战，培养动作保持只读预览")


def test_failure_plan_with_battle_report():
    mod = load_mod("bridge_failure_test", "aoqi-challenge-bridge.py")
    state = fresh_state()
    plan = mod.build_plan(
        state=state, stage={"id": "s1", "title": "测试关卡"}, stage_id="s1",
        solve_doc={"solution_found": False, "verdict": "no_solution_found",
                   "verdict_note": "启发式未找到", "results": []},
        goal_pet_ids=[1],
        battle_report={"teams": [{"side": "me", "units": [
            {"name": "[灵初]测试甲", "damageDealt": 0, "damageTaken": 12000,
             "deathCount": 1, "deathTurns": [1], "reviveCount": 0, "finalHp": 0,
             "aliveAtEnd": False},
        ]}]},
        sid_index_path="/nonexistent-index.json",
    )
    assert plan["confirmStatus"] == "no_solution_found"
    assert plan["battleReportApplied"] is True
    assert plan["unresolvedSids"] == []
    bottleneck = plan["bottlenecks"][0]
    assert bottleneck["petId"] == 1
    assert bottleneck["battleFlags"] == {"diedEarly": True, "died": True, "zeroDamage": True}
    assert any("早阵亡" in reason for reason in bottleneck["reasons"])
    top = plan["recommendedActions"][0]
    assert plan["nextCommand"]["type"] == "cultivate"
    assert plan["nextCommand"]["command"] == top["command"]
    assert "--apply" not in top["command"]

    provisional = mod.build_plan(
        state=state, stage={"id": "s1"}, stage_id="s1",
        solve_doc={"solution_found": True, "verdict": "solved", "results": [{"state": [[0, "1001"]]}]},
        confirm_doc={"verdict": "provisional"}, sid_index_path="/nonexistent-index.json",
    )
    assert provisional["confirmStatus"] == "provisional"
    assert provisional["nextCommand"]["type"] != "challenge"

    unmodeled = mod.build_plan(
        state=state, stage={"id": "s1"}, stage_id="s1",
        solve_doc={"solution_found": False, "verdict": "incomplete_rule_model",
                   "verdict_note": "缺少规则", "results": []},
        sid_index_path="/nonexistent-index.json",
    )
    assert unmodeled["confirmStatus"] == "unmodeled_rule"
    assert unmodeled["nextCommand"]["type"] == "fix_model"
    print("  ok  桥接：无解/临时确认/规则未建模区分状态，战报瓶颈落为只读培养动作")


def test_freshness_and_refresh_commands():
    mod = load_mod("bridge_fresh_test", "aoqi-challenge-bridge.py")
    stale_state = {"collectedAt": "2020-01-01T00:00:00Z", "pets": [make_pet(1, "[灵初]测试甲", 5000)]}
    plan = mod.build_plan(
        state=stale_state, stage={"id": "s1"}, stage_id="s1", goal_pet_ids=[1],
        sid_index_path="/nonexistent-index.json",
    )
    assert plan["stateStale"] is True and plan["recommendedActions"] == []
    assert "stale-state" in plan["blockers"]
    assert plan["nextCommand"]["type"] == "refresh_state"
    assert "aoqi-cultivation-scan.py" in plan["nextCommand"]["command"]

    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        write(state_path, fresh_state())
        missing_panel = os.path.join(td, "missing-panels.json")
        plan2 = mod.build_plan(
            state=fresh_state(), stage={"id": "s1"}, stage_id="s1",
            state_path=state_path, panel_file=missing_panel, pool_file=os.path.join(td, "pool.json"),
            sid_index_path="/nonexistent-index.json",
        )
        assert plan2["panelFreshness"]["status"] == "missing"
        assert plan2["nextCommand"]["type"] == "refresh_panel"
        assert any(c["type"] == "refresh_panel" for c in plan2["refreshCommands"])
    print("  ok  桥接：过期状态/缺面板阻断动作并给出刷新命令")


def test_candidate_and_cli_roundtrip():
    mod = load_mod("bridge_cli_test", "aoqi-challenge-bridge.py")
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        write(state_path, fresh_state())
        stage_path = os.path.join(td, "stage.json")
        write(stage_path, {"id": "s1", "title": "测试关卡", "target_name": "测试目标"})
        solve_path = os.path.join(td, "solve.json")
        write(solve_path, {"solution_found": True, "verdict": "solved",
                           "results": [{"state": [[0, "1001"]]}]})
        confirm_path = os.path.join(td, "confirm.json")
        write(confirm_path, {"verdict": "confirmed"})
        cand_path = os.path.join(td, "candidates.json")
        write(cand_path, {
            "schema": "aoqi-challenge-candidates/2",
            "candidates": [{"name": "[灵初]测试目标", "dictRaceId": 1001, "modelSid": "1001",
                            "acquisitionType": "direct_challenge", "acquisitionLabel": "直接挑战",
                            "stages": ["s1"], "nextAction": "solve_confirm"}],
        })
        out_path = os.path.join(td, "bridge.json")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = mod.main([
                "--state", state_path, "--stage-file", stage_path,
                "--solve-file", solve_path, "--confirm-file", confirm_path,
                "--candidate-file", cand_path, "--panel-file", os.path.join(td, "panels.json"),
                "--spirits-index", "/nonexistent-index.json", "--out", out_path,
            ])
        assert code == 0 and os.path.exists(out_path)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["schema"] == "aoqi-challenge-bridge/1"
        assert data["confirmStatus"] == "confirmed"
        assert data["target"]["candidateName"] == "[灵初]测试目标"

        bad_out = os.path.join(ROOT, "scripts", "_tmp_bridge_out.json")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code_bad = mod.main([
                "--state", state_path, "--stage-file", stage_path, "--out", bad_out,
                "--spirits-index", "/nonexistent-index.json",
            ])
        assert code_bad == 2 and not os.path.exists(bad_out) and "仓库外" in err.getvalue()
    print("  ok  桥接：CLI 组装候选/关卡/求解/确认并拒绝仓库内输出")


def test_bottleneck_sort_uses_weighted_subsystem_gap_first():
    mod = load_mod("bridge_weighted_sort_test", "aoqi-challenge-bridge.py")
    talent_gap = make_pet(1, "[灵初]天赋缺口", 5000, gift=(0, 100))
    source_gap = make_pet(2, "[灵初]源兽缺口", 5000, gift=(100, 100))
    source_gap["sourceBeast"]["slots"][0].update({"stageLevel": 5, "maxStageLevel": 7})
    state = {"collectedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
             "pets": [talent_gap, source_gap]}
    plan = mod.build_plan(
        state=state, stage={"id": "s1", "title": "测试关卡"}, stage_id="s1",
        goal_pet_ids=[1, 2], sid_index_path="/nonexistent-index.json",
    )
    assert [b["petId"] for b in plan["bottlenecks"]] == [2, 1]
    assert plan["bottlenecks"][0]["subsystemGap"] == 0.8571
    assert plan["bottlenecks"][1]["powerGap"] == 100
    print("  ok  桥接：同战力瓶颈按加权子系统缺口排序，不被原始战力缺口压过")




def test_stage_meta_and_sid_index_strict():
    mod = load_mod("bridge_strict_inputs_test", "aoqi-challenge-bridge.py")
    with tempfile.TemporaryDirectory() as td:
        bad_json = os.path.join(td, "badjson.json")
        with open(bad_json, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        try:
            mod.load_stage_meta(stage_id="badjson", stages_dir=td)
            raise AssertionError("损坏关卡 JSON 应带路径报错")
        except ValueError as exc:
            assert "关卡文件读取失败" in str(exc) and bad_json in str(exc)
        bad_obj = os.path.join(td, "badobj.json")
        with open(bad_obj, "w", encoding="utf-8") as fh:
            json.dump([], fh)
        try:
            mod.load_stage_meta(stage_id="badobj", stages_dir=td)
            raise AssertionError("非对象关卡文件应报错")
        except ValueError as exc:
            assert "关卡文件不是对象" in str(exc) and bad_obj in str(exc)
        assert mod.load_stage_meta(stage_id="missing", stages_dir=td) == (None, None)

        state = {"collectedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                 "pets": [make_pet(1, "[灵初]契约测试", 5000)]}
        from aoqi import challenge_bridge as bridge_pkg
        orig = bridge_pkg.load_stage_meta
        bridge_pkg.load_stage_meta = lambda **kwargs: (_ for _ in ()).throw(ValueError("关卡元数据损坏"))
        try:
            mod.build_plan(state=state, stage_id="broken", goal_pet_ids=[1],
                           sid_index_path="/nonexistent-index.json")
        except ValueError as exc:
            assert "关卡元数据损坏" in str(exc)
        else:
            raise AssertionError("显式关卡加载失败应中止桥接计划")
        finally:
            bridge_pkg.load_stage_meta = orig

        mapping, status = mod.build_sid_pet_map_with_status(
            {"pets": [dict(make_pet(1, "契约映射", 5000), sid=None)]}, "/nonexistent-index.json")
        assert mapping == {} and status["status"] == "missing" and status["provided"] is True

        def expect_index_error(raw, needle):
            path = os.path.join(td, "index.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False))
            try:
                mod.build_sid_pet_map({"pets": [{"id": 1, "name": "契约映射"}]}, path)
                raise AssertionError("损坏精灵索引应报错")
            except ValueError as exc:
                assert needle in str(exc) and path in str(exc), (needle, str(exc))

        expect_index_error("{bad", "精灵索引读取失败")
        expect_index_error([], "含 rows 列表的对象")
        expect_index_error({"rows": "bad"}, "含 rows 列表的对象")
        expect_index_error({"rows": [["only"]]}, "第 0 项格式非法")
        expect_index_error({"rows": [[{}, "name"]]}, "类型非法")
        index_path = os.path.join(td, "valid-index.json")
        with open(index_path, "w", encoding="utf-8") as fh:
            json.dump({"rows": [["1001", "契约映射"], ["1002", "不存在"]]}, fh, ensure_ascii=False)
        pet = {"id": 1, "name": "契约映射", "power": 1234, "sid": None}
        mapping, status = mod.build_sid_pet_map_with_status({"pets": [pet]}, index_path)
        assert mapping == {"1001": pet}
        assert status["status"] == "ok" and status["rowCount"] == 2
        plan = mod.build_plan(state=state, stage={"id": "s1", "title": "测试关卡"}, stage_id="s1",
                              goal_pet_ids=[1], sid_index_path=index_path)
        assert plan["sidIndexStatus"]["status"] == "ok"
    print("  ok  桥接：关卡元数据加载失败中止，精灵索引损坏带路径报错并输出读取状态")




def test_lineup_panel_and_goal_strict():
    mod = load_mod("bridge_lineup_panel_strict_test", "aoqi-challenge-bridge.py")
    assert mod.extract_lineup_sids({"results": [{"state": [[0, "1001"]]}]}) == ([[0, "1001"]], 0)
    for raw, needle in (
        ("bad", "JSON 对象"),
        ({"results": "bad"}, "results 必须是列表"),
        ({"results": ["bad"]}, "results 第 0 项必须是对象"),
        ({"results": [{"state": "bad"}]}, "state 必须是列表"),
        ({"results": [{"state": [["bad", "1001"]]}]}, "cell 必须是整数"),
        ({"results": [{"state": [[0, " "]]}]}, "sid 不能为空"),
    ):
        try:
            mod.extract_lineup_sids(raw)
            raise AssertionError(f"畸形求解结果应报错：{raw}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    for raw, needle in (("bad", "lineup_sids 必须是列表"), ([["bad", "1"]], "cell 必须是整数"),
                        ([[0, ""]], "sid 不能为空")):
        try:
            mod.extract_lineup_sids(None, raw)
            raise AssertionError(f"畸形显式阵型应报错：{raw}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    with tempfile.TemporaryDirectory() as td:
        panel_path = os.path.join(td, "panel.json")
        with open(panel_path, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        fresh = mod.panel_freshness(panel_path, 30, now=dt.datetime.now(dt.timezone.utc))
        assert fresh["status"] == "invalid" and fresh["stale"] is True and "合法 JSON" in fresh["reason"]
        with open(panel_path, "w", encoding="utf-8") as fh:
            json.dump([], fh)
        non_obj = mod.panel_freshness(panel_path, 30, now=dt.datetime.now(dt.timezone.utc))
        assert non_obj["status"] == "invalid" and "JSON 对象" in non_obj["reason"]
        with open(panel_path, "w", encoding="utf-8") as fh:
            json.dump({"teams": []}, fh)
        now_ts = time.time()
        now_dt = dt.datetime.fromtimestamp(now_ts, tz=dt.timezone.utc)
        ok = mod.panel_freshness(panel_path, 30, now=now_dt)
        assert ok["status"] == "ok" and ok["stale"] is False
        # 非法上限（NaN/负数）与超过 5 分钟的未来 mtime 都必须判不可用
        for bad_limit in (float("nan"), float("inf"), -1, "30"):
            bad = mod.panel_freshness(panel_path, bad_limit, now=now_dt)
            assert bad["stale"] is True and bad["status"] == "invalid"
            assert "max_age_minutes" in bad["reason"]
        os.utime(panel_path, (now_ts + 600, now_ts + 600))
        future = mod.panel_freshness(panel_path, 30, now=now_dt)
        assert future["stale"] is True and future["status"] == "stale"
        assert "晚于当前时间" in future["reason"]
        os.utime(panel_path, (now_ts, now_ts))
        assert mod.panel_freshness(panel_path, 0, now=now_dt)["stale"] is False
        try:
            mod.panel_freshness(panel_path, 30, now=now_dt)
        except Exception as exc:
            raise AssertionError(f"合法面板新鲜度不应抛异常：{exc}")
    print("  ok  桥接：求解阵型条目、显式 lineup_sids 与面板文件内容严格校验")




def test_bridge_file_errors_and_goal_ids_strict():
    mod = load_mod("bridge_file_goal_strict_test", "aoqi-challenge-bridge.py")
    assert mod._int_list("1, 2", label="goal_pet_ids") == [1, 2]
    assert mod._int_list([2, 2, 3], label="goal_pet_ids") == [2, 3]
    for raw, needle in (("1,2,bad", "非法整数"), ("1,0", "非正整数"), ([], None), (["bad"], "非法整数"),
                        ([True], "非法整数"), (1.5, "逗号分隔字符串或整数列表")):
        if needle is None:
            assert mod._int_list(raw, label="goal_pet_ids") == []
            continue
        try:
            mod._int_list(raw, label="goal_pet_ids")
            raise AssertionError(f"非法 goal_pet_ids 应报错：{raw!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        for loader, needle in ((mod.load_state, "培养状态读取失败"),
                               (mod.load_stage_meta, "关卡文件读取失败"),
                               (mod.load_candidate_doc, "候选文件读取失败")):
            try:
                if loader is mod.load_stage_meta:
                    loader(stage_file=bad)
                else:
                    loader(bad)
                raise AssertionError(f"损坏文件应带路径报错：{loader.__name__}")
            except ValueError as exc:
                assert needle in str(exc) and bad in str(exc), (loader.__name__, str(exc))
        # 候选 stages 字段非列表时主流程报错且不写输出
        state_path = os.path.join(td, "state.json")
        cand_path = os.path.join(td, "candidate.json")
        out_path = os.path.join(td, "out.json")
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump(fresh_state(), fh, ensure_ascii=False)
        with open(cand_path, "w", encoding="utf-8") as fh:
            json.dump({"schema": "aoqi-challenge-candidates/2", "candidates": [
                {"name": "甲", "dictRaceId": 1, "stages": "bad"}]}, fh, ensure_ascii=False)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = mod.main(["--state", state_path, "--candidate-file", cand_path,
                           "--spirits-index", os.path.join(td, "missing-index.json"),
                           "--out", out_path])
        assert rc == 2 and "stages 必须是列表" in err.getvalue() and not os.path.exists(out_path)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc2 = mod.main(["--state", state_path, "--goal-pet-ids", "1,bad",
                            "--spirits-index", os.path.join(td, "missing-index.json"),
                            "--out", out_path])
        assert rc2 == 2 and "非法整数" in err.getvalue() and not os.path.exists(out_path)
    print("  ok  桥接输入文件损坏带路径报错，goal_pet_ids 与候选 stages 严格校验")


def main():
    test_confirmed_plan_and_action_preview()
    test_failure_plan_with_battle_report()
    test_freshness_and_refresh_commands()
    test_bottleneck_sort_uses_weighted_subsystem_gap_first()
    test_candidate_and_cli_roundtrip()
    test_stage_meta_and_sid_index_strict()
    test_lineup_panel_and_goal_strict()
    test_bridge_file_errors_and_goal_ids_strict()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()