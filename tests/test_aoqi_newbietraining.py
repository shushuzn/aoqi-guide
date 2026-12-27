#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-newbietraining.py 逐梦之途接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-newbietraining.py")
    spec = importlib.util.spec_from_file_location("aoqi_newbietraining_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SAMPLE_RAW = {
    "r": 1,
    "curm": 1,
    "curn": 4,
    "nh": False,
    "lczdl": 676189,
    "ps": [2, 3, 1, 1, 0, 0, 0, 0],
    "m1": [True, True, True, False, False, False, False, False],
    "m2": [False] * 9,
    "m6": [False] * 7,
    "tr": [],
    "tk4": "1:1",
    "tk43": "66750:60000",
    "in": [False, True, True],
    "curpo": [True, True, None],
    "curpg": [True, False, None],
    "ohp0": {"ohp": True, "po": True, "pg": True},
}


def test_constants_and_commands():
    mod = load_mod()
    assert mod.ACTIVITY_NAME == "newbietraining"
    assert mod.ACT_ID == 5545
    assert mod.CMD_GET_INFO == "1034_2_0"
    assert mod.COMMANDS == {
        "change-map": "1034_2_1",
        "move": "1034_2_2",
        "challenge": "1034_2_3",
        "challenge-boss": "1034_2_4",
        "quick-pass": "1034_2_5",
        "open-box": "1034_2_6",
        "try-use-pass": "1034_2_7",
        "video": "1034_2_8",
        "pass-reward": "1034_2_20",
        "task-prize": "1034_2_21",
        "finish-introduce": "1034_2_22",
        "old-player-bonus": "1034_2_23",
    }
    print("  ok  活动 ID 与 13 条逐梦之途命令常量")


def test_build_action_payloads():
    mod = load_mod()
    assert mod.build_action("info")["payload"] == {}
    assert mod.build_action("change-map", map_id=2)["payload"] == {"mapId": 2}
    assert mod.build_action("move", map_id=1, node=4)["payload"] == {"mapId": 1, "node": 4}
    for op in ("challenge", "challenge-boss", "quick-pass", "open-box", "try-use-pass", "video"):
        a = mod.build_action(op)
        assert a["payload"] == {} and a["requiresCi"] is True
    assert mod.build_action("challenge", ci="123")["payload"] == {"ci": 123}
    assert mod.build_action("challenge", ci="123")["requiresCi"] is False
    assert mod.build_action("pass-reward", map_id=1, node=4)["payload"] == {"mi": 1, "ni": 4}
    assert mod.build_action("task-prize", task_id=4)["payload"] == {"tk": 4}
    assert mod.build_action("finish-introduce", guide_id=7)["payload"] == {"id": 7}
    assert mod.build_action("old-player-bonus", ch=1)["payload"] == {"ch": 1}
    for op, kw in [
        ("change-map", {}), ("move", {"map_id": 1}), ("move", {"node": 2}),
        ("pass-reward", {"map_id": 1}), ("task-prize", {}),
        ("finish-introduce", {}), ("old-player-bonus", {}),
    ]:
        try:
            mod.build_action(op, **kw)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"缺少参数应报错：{op} {kw}")
    try:
        mod.build_action("unknown")
    except mod.ConfigError:
        pass
    else:
        raise AssertionError("未知操作应报错")
    print("  ok  写命令 payload 与参数校验")


def test_parse_state_and_errors():
    mod = load_mod()
    st = mod.parse_state(SAMPLE_RAW)
    assert st["ok"] is True and st["error"] is None
    assert st["currentMap"] == 1 and st["currentNode"] == 4
    assert st["newbieFlag"] is False and st["lingchuBattlePower"] == 676189
    assert st["nodePassStates"]["m1"] == {"total": 8, "passed": 3}
    assert st["nodePassStates"]["m2"]["passed"] == 0
    assert st["tasks"]["tk4"] == "1:1"
    assert st["taskRewardClaimed"] == []
    assert st["oldPlayerBonus"]["ohp0"]["ohp"] is True
    assert mod.parse_state({"__timeout": True})["ok"] is False
    assert mod.parse_state({"r": -9})["error"] == "server r=-9（战斗力不达标）"
    assert mod.response_ok({"r": 1}) and not mod.response_ok({"r": 2})
    print("  ok  状态解析与错误码映射")


def test_task_config_and_claim_plan():
    mod = load_mod()
    tasks = mod.load_task_config()
    assert len(tasks) == 47
    assert tasks[3]["desc"] == "2只精灵达到120级"
    assert tasks[3]["rewardText"] == "经验*1000000"
    plan = mod.build_claim_plan(SAMPLE_RAW, tasks)
    ids = [x["taskId"] for x in plan]
    assert ids == [4, 43], ids
    assert plan[0]["rewardText"] == "经验*1000000"
    assert plan[0]["progressText"] == "1/1"
    # 已领取和未达标都不应进入计划
    claimed = dict(SAMPLE_RAW, tr=[4])
    assert [x["taskId"] for x in mod.build_claim_plan(claimed, tasks)] == [43]
    incomplete = dict(SAMPLE_RAW, tk4="0:1")
    assert [x["taskId"] for x in mod.build_claim_plan(incomplete, tasks)] == [43]
    st = mod.parse_state(SAMPLE_RAW, tasks)
    assert st["claimableCount"] == 2
    assert st["claimableRewardSummary"] == {"经验*1000000": 2}
    assert st["claimedTaskIds"] == []
    assert mod.build_action("claimable")["cmd"] == "1034_2_0"
    assert mod.build_action("claim-tasks")["batch"] is True
    print("  ok  任务配置、可领奖励计划与汇总")


def test_claim_tasks_js_and_gate():
    mod = load_mod()
    js = mod.build_claim_tasks_js([3, 4, 43], 5000)
    assert "1034_2_21" in js and '"taskIds": [3, 4, 43]' in js
    assert "1034_2_0" in js and "freshCi" in js
    assert "String(A.ActUtil.getNewChangeSetId())" not in js
    try:
        mod.main(["--op", "claim-tasks", "--apply"])
    except SystemExit as e:
        assert "--user-said" in str(e)
    else:
        raise AssertionError("批量领取缺少 --user-said 应拒绝执行")
    print("  ok  批量领取 JS 模板与写入门禁")


def test_build_js_and_safety():
    mod = load_mod()
    a = mod.build_action("pass-reward", map_id=1, node=4, ci="777")
    js = mod.build_js(a, True, 5000)
    assert "1034_2_0" in js and "1034_2_20" in js
    assert '"mi": 1' in js and '"ni": 4' in js and '"ci": 777' in js
    assert '"apply": true' in js
    preview = mod.build_js(mod.build_action("challenge"), False, 8000)
    assert '"apply": false' in preview and '"requiresCi": true' in preview
    # --apply 缺少用户原话时应在连接游戏前直接拒绝
    try:
        mod.main(["--op", "move", "--map-id", "1", "--node", "2", "--apply"])
    except SystemExit as e:
        assert "--user-said" in str(e)
    else:
        raise AssertionError("缺少 --user-said 应拒绝执行")
    # 参数错误同样在连接前拒绝
    try:
        mod.main(["--op", "change-map"])
    except SystemExit as e:
        assert "--map-id" in str(e)
    else:
        raise AssertionError("缺少 --map-id 应拒绝执行")
    print("  ok  JS 预览/执行模板与写入安全门禁")


def test_stage_config_and_auto_plan():
    mod = load_mod()
    stages = mod.load_stage_config()
    assert sorted(stages) == [1, 2, 3, 4, 5, 6]
    assert len(stages[1]) == 8 and len(stages[2]) == 9
    assert stages[1][3]["nodeId"] == 4 and len(stages[1][3]["levels"]) == 3
    assert stages[1][3]["finishBonus"] == "PetGainNewHand:6471:100"
    assert mod.parse_maps("1,2,3") == [1, 2, 3]
    assert mod.parse_maps(None) == [1, 2, 3, 4, 5, 6]
    raw = dict(SAMPLE_RAW, ps=[2, 3, 1, 1, 0, 0, 0, 0])
    plan = mod.build_auto_plan(raw, stages, [1, 2])
    # 节点 4 未领通关奖励，仍应出现在计划里；非当前地图不能套用当前地图 ps。
    assert plan[0]["mapId"] == 1 and plan[0]["nodeId"] == 4
    map2 = [x for x in plan if x["mapId"] == 2]
    assert map2 and all(x["doneLevels"] == 0 for x in map2)
    print("  ok  关卡结构配置与自动挑战只读计划")


def test_run_auto_challenge_fallback_and_pass_reward():
    mod = load_mod()
    stages = {
        1: [{
            "nodeId": 1, "name": "测试节点", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "PetGainNewHand:1:1", "preTask": 0,
            "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}],
        }]
    }
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    calls = []

    class FakeClient:
        def eval(self, spec):
            nonlocal state
            if spec is None or spec.get("action") is None:
                return {"ok": True, "before": dict(state)}
            act = spec["action"]
            before = dict(state)
            op = act["op"]
            calls.append(op)
            if op == "quick-pass":
                resp = {"r": -9}
                ok = False
            elif op == "challenge":
                state["ps"] = [1]
                resp = {"r": 1, "br": {"win": 0}}
                ok = True
            elif op == "pass-reward":
                state["m1"] = [True]
                resp = {"r": 1}
                ok = True
            else:
                resp = {"r": 1}
                ok = True
            return {"ok": ok, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": resp, "after": dict(state), "errors": [] if ok else ["write failed"]}

    old_build_js = mod.build_js
    mod.build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        out = mod.run_auto_challenge(FakeClient(), stages, [1], apply=True, wait_ms=1000)
    finally:
        mod.build_js = old_build_js
    assert out["ok"] is True, out
    assert calls == ["quick-pass", "challenge", "pass-reward"], calls
    assert out["battleCount"] == 1 and out["battleWinCount"] == 1
    assert out["after"]["m1"] == [True] and out["after"]["ps"] == [1]
    # 预览不得发出任何写请求
    class NoWriteClient:
        def eval(self, spec):
            if isinstance(spec, str):
                assert '"apply": false' in spec and '"command": null' in spec, "预览只能发送只读 JS"
            else:
                assert spec is None or spec.get("action") is None, "预览不应执行写命令"
            return {"ok": True, "before": {"r": 1, "curm": 1, "curn": 1, "ps": [0], "m1": [False]}}
    preview = mod.run_auto_challenge(NoWriteClient(), stages, [1], apply=False, wait_ms=1000)
    assert preview["ok"] is True and preview["stopReason"] == "preview" and preview["steps"] == []
    print("  ok  自动挑战快速通过回退实战、领节点奖励与预览只读门禁")


def main():
    test_constants_and_commands()
    test_build_action_payloads()
    test_parse_state_and_errors()
    test_task_config_and_claim_plan()
    test_claim_tasks_js_and_gate()
    test_build_js_and_safety()
    test_stage_config_and_auto_plan()
    test_run_auto_challenge_fallback_and_pass_reward()
    print("aoqi-newbietraining tests passed")


if __name__ == "__main__":
    main()