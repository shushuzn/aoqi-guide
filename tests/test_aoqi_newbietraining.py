#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-newbietraining.py 逐梦之途接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from aoqi import newbietraining
    return newbietraining


def load_auto_mod():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from aoqi import newbietraining_auto
    return newbietraining_auto


def load_lineup_mod():
    path = os.path.join(SCRIPTS, "aoqi-newbietraining-lineup.py")
    spec = importlib.util.spec_from_file_location("aoqi_newbietraining_lineup_for_test", path)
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


def test_response_classifier_shared_rules_and_js_injection():
    mod = load_mod()
    assert mod.response_ok({"r": 1}) is True and mod.response_ok({}) is True
    assert mod.response_ok({"r": 0}) is False
    assert mod.response_ok({"r": 1, "$": 2}) is False
    assert mod.response_ok({"__timeout": True}) is False
    assert mod.response_ok({"r": -6, "$": 2, "br": {"win": 0}}) is True
    assert "server $=2" in mod.response_error({"r": -4, "$": 2})
    js = mod.build_js({"cmd": "1_1", "payload": {}}, True, 1000)
    assert "function classifyWriteResp" in js and "__WRITE_RESP_CLASSIFIER__" not in js
    cjs = mod.build_claim_tasks_js([1], 1000)
    assert "function classifyWriteResp" in cjs and "__WRITE_RESP_CLASSIFIER__" not in cjs
    print("  ok  新手训练写响应统一分类并注入 JS 分类器")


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

    progress_events = []
    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        out = mod.run_auto_challenge(
            FakeClient(), stages, [1], apply=True, wait_ms=1000,
            progress_cb=lambda rec: progress_events.append(rec),
        )
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    assert out["ok"] is True, out
    assert calls == ["quick-pass", "challenge", "pass-reward"], calls
    assert out["battleCount"] == 1 and out["battleWinCount"] == 1
    messages = [e["message"] for e in progress_events]
    assert any("完成 地图1 节点1「测试节点」第 1/1 关（challenge）" in m for m in messages), messages
    assert any("并领取通关奖励" in m for m in messages), messages
    assert [e["event"] for e in progress_events] == ["level-cleared", "node-reward"], progress_events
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


def test_battle_response_with_br_and_formation_js():
    mod = load_mod()
    # 真实战斗回包可能同时带 r=-6 / $ 与 br；br.win 才是有效结果，不能误报协议错误。
    lost = {"r": -6, "$": 2, "br": {"win": 1, "bi": 99}}
    won = {"r": -6, "$": 2, "br": {"win": 0, "bi": 100}}
    assert mod.battle_result(lost) == {"win": 1, "bi": 99}
    assert mod.response_ok(lost) is True and mod.response_ok(won) is True
    assert "battle lost" in mod.response_error(lost) and "br.win=1" in mod.response_error(lost)
    assert mod.response_ok({"r": -4, "$": 2}) is False
    assert mod.response_error({"r": -4, "$": 2}) == "server $=2"
    js = mod.build_js(mod.build_action("challenge"), True, 3000)
    assert "r.br && typeof r.br === 'object'" in js
    helper_action = mod.build_action("try-use-pass")
    assert helper_action["helperFormation"] is True and helper_action["requiresCi"] is True
    helper_js = mod.build_js(helper_action, True, 3000)
    assert "toServerObj" in helper_js and "withFsvc" in helper_js and "1034_2_7" in helper_js
    assert '"helperFormation": true' in helper_js
    form_js = mod.build_formation_js("1#2#3#4#5#6#7#8#9", 3000)
    assert "setFormPositionWithPlans" in form_js and "2_2_14" in form_js and "A.forSvc" in form_js
    assert '"ps": "1#2#3#4#5#6#7#8#9"' in form_js
    form_js2 = mod.build_formation_js(
        "1#2#3#4#5#6#7#8#9", 3000, hero_skill=305645, psychics_skill=806471, affix_attribute_id=4
    )
    assert '"heroSkill": 305645' in form_js2 and '"psychicsSkill": 806471' in form_js2
    assert '"affixAttributeId": 4' in form_js2
    assert "cfg.heroSkill !== null" in form_js2 and "cfg.affixAttributeId !== null" in form_js2
    assert "svc_affix: f.affixAttributeId" in form_js2
    form_js3 = mod.build_formation_js("1#2#3#4#5#6#7#8#9", 3000, transform_target=152)
    assert '"transformTarget": 152' in form_js3 and "transform-readback-mismatch" in form_js3
    assert "svc_transform: gotTransform" in form_js3 and "&' + cfg.transformTarget + ':0'" in form_js3
    assert "event_transform: evtTsd" in form_js3 and "extra.params.fl" in form_js3
    for bad_target in (0, -3):
        try:
            mod.build_formation_js("1#2#3#4#5#6#7#8#9", transform_target=bad_target)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"非法赋能目标应被拒绝：{bad_target!r}")
    for bad in ("", "1#2#3", "a#2#3#4#5#6#7#8#9"):
        try:
            mod.build_formation_js(bad)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"非法阵型串应被拒绝：{bad!r}")
    for bad_affix in (-1, 10):
        try:
            mod.build_formation_js("1#2#3#4#5#6#7#8#9", affix_attribute_id=bad_affix)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"非法阵法属性应被拒绝：{bad_affix!r}")
    print("  ok  战斗 br 回包判定与阵型写入 JS")


def test_lineup_planner():
    lp = load_lineup_mod()
    owned_raw = {
        "pets": [
            {"id": 1, "raceId": 101, "name": "[灵初]草盾", "attr": "神草", "power": 12000, "level": 120, "bag": "pack"},
            {"id": 2, "raceId": 102, "name": "[灵初]火攻", "attr": "神火", "power": 11500, "level": 120, "bag": "pack"},
            {"id": 3, "raceId": 103, "name": "[灵初]光攻", "attr": "神光", "power": 12000, "level": 120, "bag": "pack"},
            {"id": 4, "raceId": 104, "name": "[灵初]水盾", "attr": "神水", "power": 11000, "level": 120, "bag": "pack"},
            {"id": 5, "raceId": 105, "name": "[神运]木仓", "attr": "神草", "power": 13000, "level": 120, "bag": "pack"},
            {"id": 6, "raceId": 105, "name": "[神运]木仓", "attr": "神草", "power": 9000, "level": 100, "bag": "pack"},
            {"id": 7, "raceId": 106, "name": "[灵初]仓库大C", "attr": "神火", "power": 99999, "level": 120, "bag": "vip"},
            {"id": 8, "raceId": 107, "name": "[灵初]幻攻", "attr": "神幻", "power": 10500, "level": 120, "bag": "pack"},
            *[
                {"id": 20 + i, "raceId": 120 + i, "name": f"[灵初]神光主力{i}", "attr": "神光", "power": 25000, "level": 120, "bag": "pack"}
                for i in range(6)
            ],
            {"id": 42, "raceId": 201, "name": "[神运]炼金", "attr": "神火", "power": 5000, "level": 120, "bag": "pack"},
            {"id": 43, "raceId": 202, "name": "[神运]哆啦", "attr": "神水", "power": 4000, "level": 120, "bag": "pack"},
        ]
    }
    owned = lp.normalize_owned(owned_raw)
    ids = {p["id"] for p in owned}
    assert 5 in ids and 6 not in ids and 7 not in ids, "应按 raceId 去重取最强且过滤仓库精灵"
    enemy = [{"slot": i, "attr": "神草", "raceId": 900 + i, "name": f"草敌{i}"} for i in range(1, 5)]
    # 属性克制：同战力下 神火 应明显高于 被神草克制的 神水
    s_fire, _ = lp.score_pet(next(p for p in owned if p["id"] == 2), [e["attr"] for e in enemy], lp.PROFILES[0])
    s_water, _ = lp.score_pet(next(p for p in owned if p["id"] == 4), [e["attr"] for e in enemy], lp.PROFILES[0])
    assert s_fire > s_water
    owned_no_pair = [p for p in owned if p["id"] not in (42, 43)]
    cands = lp.rank_lineup_candidates(owned_no_pair, enemy, summon_pair=None, limit=6)
    assert 1 <= len(cands) <= 6
    assert len({c["ps"] for c in cands}) == len(cands)
    for c in cands:
        parts = c["ps"].split("#")
        assert len(parts) == 9 and sum(1 for x in parts if int(x) > 0) == 6
        assert int(parts[1]) != 43 and int(parts[2]) != 43, "无召唤搭档时不应带召唤兽"
        assert "43" not in parts
    # 有召唤搭档：7 人阵同时包含召唤师与召唤兽，站位按分数排序而非固定 2/3 号位
    pair_cands = lp.rank_lineup_candidates(owned, enemy, summon_pair=(42, 43), limit=4)
    assert pair_cands
    for c in pair_cands:
        parts = c["ps"].split("#")
        assert len(parts) == 9 and "42" in parts and "43" in parts
        assert sum(1 for x in parts if int(x) > 0) == 7
    # 敌方主属性 神草 → 克制锁候选应包含神火攻击手（id=2）
    lock = [c for c in cands if c["profile"] == "counter-lock-神火"]
    assert lock and any(u["id"] == 2 for u in lock[0]["units"])
    # 未传召唤搭档时可用 exclude_ids 排除召唤兽，避免 43 单独上阵被服务器清空
    excluded_cands = lp.rank_lineup_candidates(
        owned, enemy, summon_pair=None, exclude_ids={43}, limit=6
    )
    assert excluded_cands
    assert all("43" not in c["ps"].split("#") for c in excluded_cands)
    assert lp.parse_id_list("42, 43") == {42, 43}
    assert lp.parse_attr_requirements("神暗:4,神火:2") == {"神暗": 4, "神火": 2}
    assert lp.parse_attr_requirements("暗:1，火:2") == {"神暗": 1, "神火": 2}
    for bad_req in ("神暗", "神秘:1", "神暗:0", "神暗:x"):
        try:
            lp.parse_attr_requirements(bad_req)
        except lp.ConfigError:
            pass
        else:
            raise AssertionError(f"非法属性人数要求应被拒绝：{bad_req!r}")
    # 强制上阵 + 属性人数下限：低战力精灵也必须进入候选，且人数要求满足
    constrained = lp.rank_lineup_candidates(
        owned, enemy, summon_pair=(42, 43), include_ids={4}, require_attrs={"神光": 2}, limit=3
    )
    assert constrained
    for c in constrained:
        parts = [int(x) for x in c["ps"].split("#")]
        assert 4 in parts
        attrs = [u["attr"] for u in c["units"]]
        assert attrs.count("神光") >= 2
    constrained_plan = lp.build_plan(
        owned, enemy, summon_pair=None, include_ids={4}, require_attrs={"神草": 2}, limit=2
    )
    assert constrained_plan["includeIds"] == [4]
    assert constrained_plan["requireAttrs"] == {"神草": 2}
    # 无法满足或冲突的要求必须报错，不能静默生成不满足条件的阵型
    for kwargs in (
        {"include_ids": {999}},
        {"include_ids": {1}, "exclude_ids": {1}},
        {"require_attrs": {"神暗": 1}},
        {"require_attrs": {"神光": 99}},
        {"include_ids": {4}, "require_attrs": {"神暗": 1}},
    ):
        try:
            lp.rank_lineup_candidates(owned, enemy, **kwargs, limit=2)
        except lp.ConfigError:
            pass
        else:
            raise AssertionError(f"不可满足的阵容约束应被拒绝：{kwargs}")
    # 召唤搭档缺一或与 exclude 冲突必须报错，不能静默退化成普通阵
    for bad_pair, bad_exclude in (((42, 999), None), ((42, 43), {43}), ((42, 42), None)):
        try:
            lp.rank_lineup_candidates(owned, enemy, summon_pair=bad_pair, exclude_ids=bad_exclude, limit=2)
        except lp.ConfigError:
            pass
        else:
            raise AssertionError(f"非法召唤搭档应被拒绝：{bad_pair} exclude={bad_exclude}")
    # 敌方队伍文件解析支持 {value:{pose:[...]}}
    parsed = lp.parse_enemy_team({"value": {"pose": [{"slot": 1, "pet": {"attr": "神草", "raceId": 1, "name": "x"}}]}})
    assert parsed and parsed[0]["attr"] == "神草"
    print("  ok  阵容候选启发式打分、九槽位/召唤搭档与克制锁")


def test_lineup_warehouse_exclusion_reporting():
    lp = load_lineup_mod()
    raw = {"pets": [
        *[
            {"id": 500 + i, "raceId": 600 + i, "name": f"[灵初]背包宠{i}", "attr": attr,
             "power": 10000 + i, "level": 120, "bag": "pack"}
            for i, attr in enumerate(["神草", "神火", "神水", "神光", "神暗", "神幻"])
        ],
        {"id": 707, "raceId": 7094, "name": "[灵初]壮志承运·青云", "attr": "神水",
         "power": 99999, "level": 120, "bag": "vip"},
    ]}
    owned = lp.normalize_owned(raw)
    warehouse = lp.extract_warehouse_pets(raw)
    assert [p["id"] for p in warehouse] == [707] and warehouse[0]["bag"] == "vip"
    plan = lp.build_plan(owned, [], warehouse_pets=warehouse, limit=1)
    assert plan["warehouseExcludedCount"] == 1
    assert plan["warehouseExcluded"]["raceIds"] == [7094]
    assert "已拥有" in plan["warehouseExcluded"]["note"] and "不是未拥有或不能用" in plan["warehouseExcluded"]["note"]
    try:
        lp.rank_lineup_candidates(owned, [], include_ids={707}, warehouse_ids={707}, limit=1)
    except lp.ConfigError as exc:
        assert "仓库" in str(exc) and "取回背包" in str(exc) and "不是未拥有或不能用" in str(exc), str(exc)
    else:
        raise AssertionError("仓库实例强制上阵应提示取回背包，而不是当作不存在")
    print("  ok  阵容候选显式披露仓库排除项并提示取回背包")


def test_lineup_auto_excludes_contract_beast():
    lp = load_lineup_mod()
    owned_raw = {
        "pets": [
            *[
                {"id": 300 + i, "raceId": 400 + i, "name": f"[灵初]普通{i}", "attr": attr,
                 "power": 10000 + i * 100, "level": 120, "bag": "pack"}
                for i, attr in enumerate(["神草", "神火", "神水", "神光", "神暗", "神幻", "神灵"])
            ],
            {"id": 224, "raceId": 6711, "name": "[灵初]御鼎龙尊·圣主", "attr": "神光",
             "power": 9000, "level": 120, "bag": "pack", "summonedId": 205},
            {"id": 205, "raceId": 6645, "name": "[灵初]御界次元·龙尊", "attr": "神光",
             "power": 30000, "level": 120, "bag": "pack", "summonerId": 224, "summonerRaceId": 6711},
        ]
    }
    owned = lp.normalize_owned(owned_raw)
    c205 = next(p for p in owned if p["id"] == 205)
    assert c205["summonerId"] == 224 and c205["summonerRaceId"] == 6711
    # 未显式配对时，高战契约兽也必须被自动排除，不能进入普通位。
    cands = lp.rank_lineup_candidates(owned, [], summon_pair=None, limit=6)
    assert cands
    assert all("205" not in c["ps"].split("#") for c in cands)
    assert all(sum(1 for x in c["ps"].split("#") if int(x) > 0) == 6 for c in cands)
    try:
        lp.rank_lineup_candidates(owned, [], summon_pair=None, include_ids={205}, limit=2)
    except lp.ConfigError as exc:
        assert "契约兽" in str(exc) and "--summon-pair" in str(exc), str(exc)
    else:
        raise AssertionError("契约兽不得单独强制上阵")
    # 显式配对符合快照关系时，保留 7 人阵并同时上阵，站位按分数排序而非固定 2/3 号位。
    paired = lp.rank_lineup_candidates(owned, [], summon_pair=(224, 205), limit=2)
    assert paired
    for c in paired:
        parts = c["ps"].split("#")
        assert len(parts) == 9 and "224" in parts and "205" in parts
        assert sum(1 for x in parts if int(x) > 0) == 7
    try:
        lp.rank_lineup_candidates(owned, [], summon_pair=(300, 205), limit=2)
    except lp.ConfigError as exc:
        assert "不一致" in str(exc) and "224" in str(exc), str(exc)
    else:
        raise AssertionError("与快照不一致的召唤搭档应被拒绝")
    print("  ok  阵容候选自动排除未配对契约兽，显式召唤搭档校验快照关系")


def test_set_formation_contract_validation():
    import json
    import tempfile
    mod = load_mod()
    pets = [
        {"id": 154, "raceId": 6471, "name": "[灵初]圣佑御魂·暗黑", "bag": "pack"},
        {"id": 224, "raceId": 6711, "name": "[灵初]御鼎龙尊·圣主", "bag": "pack", "summonedId": 205},
        {"id": 205, "raceId": 6645, "name": "[灵初]御界次元·龙尊", "bag": "pack", "summonerId": 224},
    ]
    valid = mod.validate_formation_contracts("154#224#205#0#0#0#0#0#0", pets)
    assert valid == [{"slot": 3, "contractId": 205, "summonerId": 224}]
    assert mod.validate_formation_contracts("0#154#224#205#0#0#0#0#0", pets) == [
        {"slot": 4, "contractId": 205, "summonerId": 224}
    ]
    assert mod.validate_formation_contracts("205#0#0#224#0#0#0#0#0", pets) == [
        {"slot": 1, "contractId": 205, "summonerId": 224}
    ]
    assert mod.validate_formation_contracts("154#0#0#265#210#23#66#0#0", pets) == []
    assert mod.MAX_FORMATION_ACTIVE_SLOTS == 7
    over_cases = [
        "154#224#205#11#12#13#14#15#0",
        "154#224#205#11#12#13#14#15#16",
    ]
    for ps in over_cases:
        try:
            mod.validate_formation_contracts(ps, pets)
        except mod.ConfigError as exc:
            assert "最多只能上阵 7 只" in str(exc) and "服务端只接收 7 只" in str(exc), str(exc)
        else:
            raise AssertionError(f"8/9 人阵应在写前被拒绝：{ps}")
    bad_cases = [
        "154#0#0#265#210#23#66#205#0",
        "154#205#0#0#0#0#0#0#0",
    ]
    for ps in bad_cases:
        try:
            mod.validate_formation_contracts(ps, pets)
        except mod.ConfigError as exc:
            msg = str(exc)
            assert "契约兽实例 205" in msg and "必须同时上阵" in msg, msg
        else:
            raise AssertionError(f"未带召唤师的契约兽阵型应被拒绝：{ps}")
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        out = os.path.join(td, "preview.json")
        json.dump({"schema": "aoqi-owned/1", "pets": pets}, open(owned_path, "w", encoding="utf-8"), ensure_ascii=False)
        try:
            mod.main(["--op", "set-formation", "--ps", bad_cases[0], "--owned", owned_path, "--out", out])
        except SystemExit as exc:
            assert "契约兽校验失败" in str(exc) and "224" in str(exc), str(exc)
        else:
            raise AssertionError("set-formation 应在连接游戏前拦截契约兽单独上阵")
        try:
            mod.main(["--op", "set-formation", "--ps", over_cases[1], "--owned", owned_path, "--out", out])
        except SystemExit as exc:
            assert "最多只能上阵 7 只" in str(exc), str(exc)
        else:
            raise AssertionError("set-formation 应在连接游戏前拦截 9 人阵")
        over_lineup = os.path.join(td, "lineup-over.json")
        json.dump({"candidates": [{"ps": over_cases[0]}]}, open(over_lineup, "w", encoding="utf-8"), ensure_ascii=False)
        try:
            mod.main(["--op", "auto-challenge", "--lineup-file", over_lineup, "--owned", owned_path, "--out", out])
        except SystemExit as exc:
            assert "最多只能上阵 7 只" in str(exc), str(exc)
        else:
            raise AssertionError("auto-challenge 应在连接游戏前拦截 8 人阵候选")
        lineup_file = os.path.join(td, "lineup.json")
        json.dump({"candidates": [{"ps": bad_cases[0]}]}, open(lineup_file, "w", encoding="utf-8"), ensure_ascii=False)
        try:
            mod.main(["--op", "auto-challenge", "--lineup-file", lineup_file, "--owned", owned_path, "--out", out])
        except SystemExit as exc:
            assert "契约兽校验失败" in str(exc) and "224" in str(exc), str(exc)
        else:
            raise AssertionError("auto-challenge 应在连接游戏前拦截含契约兽的阵容候选")
    print("  ok  set-formation 与 auto-challenge 写前拦截契约兽单独上阵")


def test_run_auto_challenge_quick_pass_progress_error_falls_back():
    """快速通过返回 r=-4（节点关卡进度错误）时也应回退到实战而不是直接停止。"""
    mod = load_mod()
    stages = {
        1: [{
            "nodeId": 1, "name": "测试关", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "", "preTask": 0,
            "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}],
        }]
    }
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    calls = []

    class FakeClient:
        def eval(self, spec):
            nonlocal state
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None):
                return {"ok": True, "before": dict(state)}
            act = spec["action"]
            before = dict(state)
            calls.append(act["op"])
            if act["op"] == "quick-pass":
                return {"ok": False, "applied": True, "payload": act.get("payload"), "before": before,
                        "response": {"r": -4}, "after": dict(state), "errors": ["write failed"]}
            if act["op"] == "challenge":
                state["m1"] = [True]
                state["ps"] = [1]
                return {"ok": True, "applied": True, "payload": act.get("payload"), "before": before,
                        "response": {"r": 1, "br": {"win": 0, "bi": 1}}, "after": dict(state), "errors": []}
            return {"ok": True, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": {"r": 1}, "after": dict(state), "errors": []}

    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        out = mod.run_auto_challenge(FakeClient(), stages, [1], apply=True, wait_ms=1000)
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    assert out["ok"] is True, out
    assert calls == ["quick-pass", "challenge"], calls
    assert out["after"]["m1"] == [True]


def test_run_auto_challenge_lineup_rotation():
    mod = load_mod()
    stages = {
        1: [{
            "nodeId": 1, "name": "测试Boss", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "", "preTask": 0,
            "levels": [{"levelId": 1, "levelType": "5", "preTask": 0, "typeParams": ""}],
        }]
    }
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    cand_a = "1#2#3#0#5#6#0#8#9"
    cand_b = "11#12#13#0#15#16#0#18#19"
    applied = []
    calls = []

    class FakeClient:
        active_ps = None

        def eval(self, spec):
            nonlocal state
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None and "formation_ps" not in spec):
                return {"ok": True, "before": dict(state)}
            if isinstance(spec, dict) and "formation_ps" in spec:
                ps = spec["formation_ps"]
                self.active_ps = ps
                applied.append(ps)
                return {"ok": True, "svc_ps": ps, "svc_power": 123}
            act = spec["action"]
            before = dict(state)
            op = act["op"]
            calls.append((op, self.active_ps))
            if op == "quick-pass":
                resp = {"r": -9}
                ok = False
            elif op == "challenge-boss":
                if self.active_ps == cand_a:
                    # 同时带 $ 与 r=-6 的失败战斗回包；应识别为有效战斗结果而不是协议错误
                    resp = {"r": -6, "$": 2, "br": {"win": 1, "bi": 1}}
                    ok = True
                else:
                    resp = {"r": -6, "$": 2, "br": {"win": 0, "bi": 2}}
                    ok = True
                    state["m1"] = [True]
                    state["ps"] = [1]
            else:
                resp = {"r": 1}
                ok = True
            return {"ok": ok, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": resp, "after": dict(state), "errors": [] if ok else ["write failed"]}

    old_build_js = mod.build_js
    old_build_formation_js = mod.build_formation_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    mod.build_formation_js = load_auto_mod().build_formation_js = lambda ps, wait=10000: {"formation_ps": ps}
    try:
        out = mod.run_auto_challenge(
            FakeClient(), stages, [1], apply=True, wait_ms=1000,
            lineup_candidates=[cand_a, cand_b], same_lineup_tries=10,
        )
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
        mod.build_formation_js = load_auto_mod().build_formation_js = old_build_formation_js
    assert out["ok"] is True, out
    assert applied == [cand_a, cand_b], applied
    assert calls == [("quick-pass", None)] + [("challenge-boss", cand_a)] * 10 + [("challenge-boss", cand_b)], calls
    assert out["battleCount"] == 11 and out["battleWinCount"] == 1 and out["battleLossCount"] == 10
    assert out["after"]["m1"] == [True]
    lost_steps = [st for st in out["steps"] if st.get("op") == "challenge-boss" and st.get("battleWin") == 1]
    assert lost_steps and lost_steps[0]["ok"] is True and lost_steps[0]["error"] is None
    assert out["stepCounts"].get("set-formation") == 2
    assert any(e.get("event") == "battle-lost" and "切换阵容候选 2/2" in e.get("message", "") for e in out["progress"])
    # 单候选失败后必须停住并报告 battle-lost，不能误报 challenge-failed / server $。
    state2 = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}

    class AlwaysLoseClient:
        active_ps = None

        def eval(self, spec):
            nonlocal state2
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None and "formation_ps" not in spec):
                return {"ok": True, "before": dict(state2)}
            if isinstance(spec, dict) and "formation_ps" in spec:
                self.active_ps = spec["formation_ps"]
                return {"ok": True, "svc_ps": spec["formation_ps"], "svc_power": 123}
            act = spec["action"]
            if act["op"] == "quick-pass":
                return {"ok": False, "applied": True, "payload": {}, "before": dict(state2),
                        "response": {"r": -9}, "after": dict(state2), "errors": ["write failed"]}
            if act["op"] == "challenge-boss":
                return {"ok": True, "applied": True, "payload": {}, "before": dict(state2),
                        "response": {"r": -6, "$": 2, "br": {"win": 1, "bi": 3}},
                        "after": dict(state2), "errors": []}
            return {"ok": True, "applied": True, "payload": {}, "before": dict(state2),
                    "response": {"r": 1}, "after": dict(state2), "errors": []}

    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    mod.build_formation_js = load_auto_mod().build_formation_js = lambda ps, wait=10000: {"formation_ps": ps}
    try:
        out2 = mod.run_auto_challenge(
            AlwaysLoseClient(), stages, [1], apply=True, wait_ms=1000,
            lineup_candidates=[cand_a], same_lineup_tries=10,
        )
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
        mod.build_formation_js = load_auto_mod().build_formation_js = old_build_formation_js
    assert out2["ok"] is False and out2["stopReason"] == "battle-lost", out2
    assert "br.win=1" in out2["errors"][0] and "server $" not in out2["errors"][0]
    # 回包缺 br（例如挑战过频未结算）时不得误轮换阵容：同阵重试直到拿到真实 br。
    state3 = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    applied3 = []
    battle_calls = []

    class NotSettledThenWinClient:
        active_ps = None

        def eval(self, spec):
            nonlocal state3
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None and "formation_ps" not in spec):
                return {"ok": True, "before": dict(state3)}
            if isinstance(spec, dict) and "formation_ps" in spec:
                self.active_ps = spec["formation_ps"]
                applied3.append(spec["formation_ps"])
                return {"ok": True, "svc_ps": spec["formation_ps"], "svc_power": 123}
            act = spec["action"]
            op = act["op"]
            if op == "quick-pass":
                return {"ok": False, "applied": True, "payload": {}, "before": dict(state3),
                        "response": {"r": -9}, "after": dict(state3), "errors": ["write failed"]}
            if op == "challenge-boss":
                battle_calls.append(self.active_ps)
                if len(battle_calls) == 1:
                    return {"ok": False, "applied": True, "payload": {}, "before": dict(state3),
                            "response": {"r": -6, "$": 2}, "after": dict(state3), "errors": ["write failed"]}
                state3["m1"] = [True]
                state3["ps"] = [1]
                return {"ok": True, "applied": True, "payload": {}, "before": dict(state3),
                        "response": {"r": -6, "$": 2, "br": {"win": 0, "bi": 4}},
                        "after": dict(state3), "errors": []}
            return {"ok": True, "applied": True, "payload": {}, "before": dict(state3),
                    "response": {"r": 1}, "after": dict(state3), "errors": []}

    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    mod.build_formation_js = load_auto_mod().build_formation_js = lambda ps, wait=10000: {"formation_ps": ps}
    try:
        out3 = mod.run_auto_challenge(
            NotSettledThenWinClient(), stages, [1], apply=True, wait_ms=1000,
            lineup_candidates=[cand_a, cand_b], battle_retry_limit=2,
        )
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
        mod.build_formation_js = load_auto_mod().build_formation_js = old_build_formation_js
    assert out3["ok"] is True, out3
    assert applied3 == [cand_a], applied3
    assert battle_calls == [cand_a, cand_a], battle_calls
    assert out3["battleWinCount"] == 1
    print("  ok  自动挑战按候选阵轮换重试与失败战斗识别")


def test_run_auto_challenge_same_lineup_grind():
    """auto-challenge 默认同一小关同一阵容刷满 10 次，中途获胜才停，不提前轮换/报 battle-lost。"""
    mod = load_mod()
    stages = {
        1: [{
            "nodeId": 1, "name": "刷关测试", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "", "preTask": 0,
            "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}],
        }]
    }
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    cand_a = "1#2#3#0#5#6#0#8#9"
    cand_b = "11#12#13#0#15#16#0#18#19"
    battles = []
    applied = []

    class GrindClient:
        active_ps = None

        def eval(self, spec):
            nonlocal state
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None and "formation_ps" not in spec):
                return {"ok": True, "before": dict(state)}
            if isinstance(spec, dict) and "formation_ps" in spec:
                self.active_ps = spec["formation_ps"]
                applied.append(spec["formation_ps"])
                return {"ok": True, "svc_ps": spec["formation_ps"], "svc_power": 123}
            act = spec["action"]
            before = dict(state)
            op = act["op"]
            if op == "quick-pass":
                return {"ok": False, "applied": True, "payload": {}, "before": before,
                        "response": {"r": -9}, "after": dict(state), "errors": ["write failed"]}
            if op == "challenge":
                battles.append(self.active_ps)
                if len(battles) < 10:
                    return {"ok": True, "applied": True, "payload": {}, "before": before,
                            "response": {"r": -6, "br": {"win": 1, "bi": len(battles)}},
                            "after": dict(state), "errors": []}
                state["m1"] = [True]
                state["ps"] = [1]
                return {"ok": True, "applied": True, "payload": {}, "before": before,
                        "response": {"r": -6, "br": {"win": 0, "bi": 10}},
                        "after": dict(state), "errors": []}
            return {"ok": True, "applied": True, "payload": {}, "before": before,
                    "response": {"r": 1}, "after": dict(state), "errors": []}

    events = []
    old_build_js, old_build_formation_js = mod.build_js, mod.build_formation_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    mod.build_formation_js = load_auto_mod().build_formation_js = lambda ps, wait=10000: {"formation_ps": ps}
    try:
        out = mod.run_auto_challenge(
            GrindClient(), stages, [1], apply=True, wait_ms=1000,
            lineup_candidates=[cand_a, cand_b],
            progress_cb=lambda rec: events.append(rec),
        )
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
        mod.build_formation_js = load_auto_mod().build_formation_js = old_build_formation_js
    assert out["ok"] is True, out
    assert out["sameLineupTries"] == 10 and out["battleCount"] == 10, out
    assert out["battleLossCount"] == 9 and out["battleWinCount"] == 1, out
    assert battles == [cand_a] * 10 and applied == [cand_a], (battles, applied)
    assert any(e.get("event") == "battle-retry" and "同阵刷关 9/10" in e.get("message", "") for e in events)
    assert not any(e.get("event") == "battle-lost" for e in events)
    print("  ok  auto-challenge 同关同阵默认刷关 10 次且中途获胜即停")


def test_set_formation_preview():
    import json
    import tempfile
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "formation-preview.json")
        rc = mod.main(["--op", "set-formation", "--ps", "1#2#3#0#5#6#0#8#9", "--out", out])
        assert rc == 0
        with open(out, encoding="utf-8") as f:
            val = json.load(f)
        assert val["ok"] is True and val["applied"] is False and val["ps"] == "1#2#3#0#5#6#0#8#9"
        assert val["transformTarget"] is None and val["note"].startswith("只读预览")
        rc = mod.main(["--op", "set-formation", "--ps", "1#2#3#0#5#6#0#8#9", "--transform-target", "152", "--out", out])
        assert rc == 0
        with open(out, encoding="utf-8") as f:
            val = json.load(f)
        assert val["transformTarget"] == 152
    try:
        mod.main(["--op", "set-formation", "--ps", "1#2#3", "--out", "/tmp/should-not-write.json"])
    except SystemExit as e:
        assert "9 段数字" in str(e)
    else:
        raise AssertionError("非法阵型串应被拒绝")
    print("  ok  set-formation 只读预览与格式校验")


def test_set_formation_result_reports_readback_diff():
    mod = load_mod()
    requested = "154#205#0#265#210#23#66#0#0"
    actual = "154#0#0#265#210#23#66#0#0"
    out = mod.build_set_formation_result(
        requested,
        {"ok": False, "svc_ps": actual, "error": "readback-mismatch", "event": True},
    )
    assert out["ok"] is False and out["applied"] is True
    assert out["formationDiff"]["dropped"] == [{"slot": 2, "requested": 205, "actual": 0}]
    assert out["formationDiff"]["unexpected"] == []
    joined = " ".join(out["errors"])
    assert "回读丢弃" in joined and "槽位2的205" in joined and "部分变更" in joined, joined
    good = mod.build_set_formation_result(requested, {"ok": True, "svc_ps": requested})
    assert good["ok"] is True and good["verifiedByReadback"] is True
    assert good["ok"] is True and good["errors"] == [] and good["formationDiff"] is None
    timeout = mod.build_set_formation_result(requested, {"ok": False, "error": "timeout"})
    assert timeout["ok"] is False and timeout["formationDiff"] is None
    assert timeout["errors"] == ["阵型写入失败：timeout"]
    extra = mod.build_set_formation_result("1#0#0#0#0#0#0#0#0", {"ok": False, "svc_ps": "1#2#0#0#0#0#0#0#0"})
    assert extra["formationDiff"]["unexpected"] == [{"slot": 2, "requested": 0, "actual": 2}]
    print("  ok  set-formation 回读不一致输出槽位差异与部分变更提示")


def test_auto_challenge_helper_level_fallback():
    mod = load_mod()
    stages = {
        1: [{
            "nodeId": 1, "name": "测试助力关", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "", "preTask": 0,
            "levels": [{"levelId": 1, "levelType": "3", "preTask": 0, "typeParams": ""}],
        }]
    }
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    calls = []

    class FakeClient:
        def eval(self, spec):
            nonlocal state
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None):
                return {"ok": True, "before": dict(state)}
            act = spec["action"]
            before = dict(state)
            op = act["op"]
            calls.append(op)
            if op == "quick-pass":
                resp = {"r": -8}
                ok = False
            elif op == "try-use-pass":
                state["m1"] = [True]
                state["ps"] = [1]
                resp = {"r": 1, "br": {"win": 0, "bi": 7}}
                ok = True
            else:
                resp = {"r": 1}
                ok = True
            return {"ok": ok, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": resp, "after": dict(state), "errors": [] if ok else ["write failed"]}

    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        out = mod.run_auto_challenge(FakeClient(), stages, [1], apply=True, wait_ms=1000)
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    assert out["ok"] is True, out
    assert calls == ["quick-pass", "try-use-pass"], calls
    assert out["after"]["m1"] == [True] and out["after"]["ps"] == [1]
    assert out["battleCount"] == 1 and out["battleWinCount"] == 1
    assert out["stepCounts"].get("try-use-pass") == 1
    print("  ok  助力关快速通过失败后走 1034_2_7 实战并回读")


def test_auto_challenge_max_nodes_and_formation_options():
    mod = load_mod()
    stages = {
        1: [
            {"nodeId": 1, "name": "节点一", "nodeIndex": 1, "nodeType": 1, "finishBonus": "", "preTask": 0,
             "levels": [{"levelId": 1, "levelType": "5", "preTask": 0, "typeParams": ""}]},
            {"nodeId": 2, "name": "节点二", "nodeIndex": 2, "nodeType": 1, "finishBonus": "", "preTask": 0,
             "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}]},
        ]
    }
    state = {"r": 1, "curm": 1, "curn": 99, "lczdl": 100, "ps": [0, 0], "m1": [False, False]}
    cand = "1#2#3#0#5#6#0#8#9"
    calls = []
    form_specs = []

    class FakeClient:
        active_ps = None

        def eval(self, spec):
            nonlocal state
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None and "formation_ps" not in spec):
                return {"ok": True, "before": dict(state)}
            if isinstance(spec, dict) and "formation_ps" in spec:
                self.active_ps = spec["formation_ps"]
                form_specs.append(spec)
                return {
                    "ok": True,
                    "svc_ps": spec["formation_ps"],
                    "svc_power": 273187,
                    "svc_hero_skill": 305541,
                    "svc_psychics_skill": 807301,
                    "svc_affix": 4,
                }
            act = spec["action"]
            before = dict(state)
            op = act["op"]
            calls.append((op, self.active_ps))
            if op == "move":
                state["curn"] = int(act["payload"]["node"])
                resp, ok = {"r": 1}, True
            elif op == "quick-pass":
                resp, ok = {"r": -9}, False
            elif op == "challenge-boss":
                state["ps"][0] = 1
                state["m1"][0] = True
                resp, ok = {"r": 1, "br": {"win": 0, "bi": 1}}, True
            elif op == "challenge":
                state["ps"][1] = 1
                resp, ok = {"r": 1, "br": {"win": 0, "bi": 2}}, True
            else:
                resp, ok = {"r": 1}, True
            return {"ok": ok, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": resp, "after": dict(state), "errors": [] if ok else ["write failed"]}

    old_build_js = mod.build_js
    old_build_formation_js = mod.build_formation_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}

    def fake_build_formation_js(ps, wait=10000, **kwargs):
        return {"formation_ps": ps, "opts": kwargs}

    mod.build_formation_js = load_auto_mod().build_formation_js = fake_build_formation_js
    try:
        out = mod.run_auto_challenge(
            FakeClient(), stages, [1], apply=True, wait_ms=1000,
            lineup_candidates=[cand], max_nodes=1,
            hero_skill=305541, psychics_skill=807301, affix_attribute_id=4,
        )
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
        mod.build_formation_js = load_auto_mod().build_formation_js = old_build_formation_js
    assert out["ok"] is True, out
    assert out["batchLimitReached"] is True, out
    assert state["ps"] == [1, 0], state
    assert calls == [("move", None), ("quick-pass", None), ("challenge-boss", cand)], calls
    assert form_specs and form_specs[0]["opts"] == {
        "hero_skill": 305541, "psychics_skill": 807301, "affix_attribute_id": 4
    }, form_specs
    form_steps = [st for st in out["steps"] if st.get("op") == "set-formation"]
    assert form_steps and form_steps[0]["payload"].get("affix_attribute_id") == 4, form_steps
    assert form_steps[0]["svc_hero_skill"] == 305541 and form_steps[0]["svc_affix"] == 4, form_steps[0]
    print("  ok  --max-nodes 节点批次与阵容英雄技/阵法属性透传")


def test_load_lineup_candidates_validation():
    import json
    import tempfile
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        good = os.path.join(td, "good.json")
        with open(good, "w", encoding="utf-8") as f:
            json.dump({"candidates": [{"ps": "1#0#0#0#0#0#0#0#0"}, {"ps": "2#0#0#0#0#0#0#0#0"}, {"ps": "1#0#0#0#0#0#0#0#0"}]}, f)
        assert mod.load_lineup_candidates(good) == ["1#0#0#0#0#0#0#0#0", "2#0#0#0#0#0#0#0#0"]
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"candidates": [{"ps": "1#2#3"}]}, f)
        try:
            mod.load_lineup_candidates(bad)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError("非法候选文件应被拒绝")
    print("  ok  阵容候选文件读取与格式校验")


def test_reward_label_resolution():
    mod = load_mod()
    names = mod.load_pet_name_index()
    a = mod.describe_reward_code("PetOpen:7111", names)
    assert a["raw"] == "PetOpen:7111"
    assert a["names"] == ["[灵初]芙蓉国色·大乔"], a
    assert "开启进化" in a["label"] and "大乔" in a["label"], a
    b = mod.describe_reward_code("PetOpen:6643", names)
    assert b["names"] == ["[灵初]云娲霞身·女娲"], b
    assert "女娲" in b["label"], b
    unknown = mod.describe_reward_code("PetOpen:99999999", names)
    assert unknown["label"] == "PetOpen:99999999", unknown
    # evoType=3（新获得或进化）的 PetOpen 必须提示可直接新获得，不能只写“开启进化”被当成缺精灵阻塞
    direct = mod.describe_reward_code("PetOpen:6515", names)
    assert direct["directNewGain"] is True, direct
    assert "可直接新获得" in direct["label"] and "开启进化" in direct["label"], direct
    assert any("尼莫妮" in x for x in direct["names"]), direct
    assert direct["items"][0]["evoType"] == 3
    reward = mod.describe_reward_code("PetGain:6515", names)
    assert reward["directNewGain"] is False and "直接获得" in reward["label"], reward
    stages = {
        1: [{
            "nodeId": 24, "name": "3-5大乔", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "PetOpen:7111", "preTask": 0,
            "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}],
        }]
    }
    plan = mod.build_auto_plan({"r": 1, "curm": 1, "ps": [0], "m1": [False]}, stages, [1])
    assert plan and "芙蓉国色·大乔" in plan[0]["finishBonusLabel"], plan
    # 节点奖励事件必须直接展示可读名称，而不是只抛编号
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}

    class FakeClient:
        def eval(self, spec):
            nonlocal state
            if spec is None or spec.get("action") is None:
                return {"ok": True, "before": dict(state)}
            act = spec["action"]
            before = dict(state)
            op = act["op"]
            if op == "quick-pass":
                resp, ok = {"r": -9}, False
            elif op == "challenge":
                state["ps"] = [1]
                resp, ok = {"r": 1, "br": {"win": 0}}, True
            elif op == "pass-reward":
                state["m1"] = [True]
                resp, ok = {"r": 1}, True
            else:
                resp, ok = {"r": 1}, True
            return {"ok": ok, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": resp, "after": dict(state), "errors": [] if ok else ["write failed"]}

    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        events = []
        out = mod.run_auto_challenge(FakeClient(), stages, [1], apply=True, wait_ms=1000,
                                     progress_cb=lambda rec: events.append(rec))
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    assert out["ok"] is True, out
    reward_ev = [e for e in events if e.get("event") == "node-reward"][0]
    assert "芙蓉国色·大乔" in reward_ev["message"], reward_ev
    assert reward_ev["finishBonus"] == "PetOpen:7111" and reward_ev["finishBonusNames"] == ["[灵初]芙蓉国色·大乔"], reward_ev
    assert out["steps"][-1]["rewardLabel"] == reward_ev["finishBonusLabel"], out["steps"][-1]
    print("  ok 节点通关奖励编号自动翻译为精灵名称")


def test_auto_challenge_time_budget_stops_at_boundary():
    mod = load_mod()
    assert mod.time_budget_exhausted(100.0, 0, now=1000.0) is False
    assert mod.time_budget_exhausted(100.0, 120.0, now=219.9) is False
    assert mod.time_budget_exhausted(100.0, 120.0, now=220.0) is True
    stages = {1: [{"nodeId": 1, "name": "节点一", "nodeIndex": 1, "nodeType": 1, "finishBonus": "",
                   "preTask": 0, "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}]}]}
    state = {"r": 1, "curm": 1, "curn": 99, "lczdl": 100, "ps": [0], "m1": [False]}
    calls = []

    class FakeClient:
        def eval(self, spec):
            calls.append(spec)
            return {"ok": True, "before": dict(state)}

    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        out = mod.run_auto_challenge(FakeClient(), stages, [1], apply=True, wait_ms=1000, max_duration_sec=1e-9)
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    assert out["stopReason"] == "time-budget", out
    assert out["timeBudgetReached"] is True and out["maxDurationSec"] == 1e-9, out
    assert out["steps"] == [] and out["errors"] and "批次时间上限" in out["errors"][0], out
    print("  ok 批次数时间上限在关卡边界停止")


def test_enemy_team_resolution_and_js():
    import json
    import tempfile
    mod = load_mod()
    assert "enemy-team" in mod.OPS and "enemy-team" not in mod.COMMANDS
    stages = {
        6: [{
            "nodeId": 45, "name": "精英1-无敌进化", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "", "preTask": 0,
            "levels": [
                {"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": "33256"},
                {"levelId": 2, "levelType": "5", "preTask": 0, "typeParams": "33260"},
                {"levelId": 3, "levelType": "2", "preTask": 0, "typeParams": "1:6#2:5"},
            ],
        }]
    }
    assert mod.resolve_stage_level_team_id(stages, 6, 45, 1) == 33256
    assert mod.resolve_stage_level_team_id(stages, 6, 45, 2) == 33260
    for args in ((7, 45, 1), (6, 46, 1), (6, 45, 0), (6, 45, 4), (6, 45, 3)):
        try:
            mod.resolve_stage_level_team_id(stages, *args)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"无效关卡定位应报错：{args}")
    js = mod.build_enemy_team_js(33258)
    assert "ConfigureFormation" in js and "getFormationObjByTeamId" in js
    assert "PetDictionaryDataService" in js and "33258" in js and "pose" in js
    try:
        mod.build_enemy_team_js(0)
    except mod.ConfigError:
        pass
    else:
        raise AssertionError("非正 team id 应被拒绝")
    with tempfile.TemporaryDirectory() as td:
        stages_file = os.path.join(td, "stages.json")
        with open(stages_file, "w", encoding="utf-8") as f:
            json.dump({"maps": {"6": stages[6]}}, f, ensure_ascii=False)
        loaded = mod.load_stage_config(stages_file)
        assert mod.resolve_stage_level_team_id(loaded, 6, 45, 1) == 33256
    try:
        mod.main(["--op", "enemy-team", "--out", "/tmp/should-not-write.json"])
    except SystemExit as e:
        assert "--team-id" in str(e) and "--level-index" in str(e)
    else:
        raise AssertionError("enemy-team 缺参数应被拒绝")
    print("  ok  enemy-team 关卡敌队解析与 JS 构造")


def test_auto_challenge_battle_log_dir_and_stop_context():
    import json
    import tempfile
    mod = load_mod()
    stages = {
        6: [{
            "nodeId": 45, "name": "精英1-无敌进化", "nodeIndex": 1, "nodeType": 1,
            "finishBonus": "", "preTask": 0,
            "levels": [{"levelId": 3, "levelType": "1", "preTask": 0, "typeParams": "33258"}],
        }]
    }
    state = {"r": 1, "curm": 6, "curn": 45, "ps": [0], "m6": [False], "lczdl": 100}
    class FakeClient:
        def eval(self, spec):
            if spec is None or spec.get("action") is None:
                return {"ok": True, "before": dict(state)}
            act = spec["action"]
            op = act["op"]
            if op == "quick-pass":
                return {"ok": False, "applied": True, "payload": act.get("payload"), "before": dict(state),
                        "response": {"r": -4}, "after": dict(state), "errors": ["quick pass fail"]}
            if op == "challenge":
                br = {"win": 1, "bi": 777, "fr": [{"rl": [{"csn": 1}, {"csn": 2}]}]}
                return {"ok": True, "applied": True, "payload": act.get("payload"), "before": dict(state),
                        "response": {"r": -6, "br": br}, "after": dict(state), "errors": []}
            return {"ok": True, "applied": True, "payload": act.get("payload"), "before": dict(state),
                    "response": {"r": 1}, "after": dict(state), "errors": []}
    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        with tempfile.TemporaryDirectory() as td:
            out = mod.run_auto_challenge(
                FakeClient(), stages, [6], apply=True, wait_ms=1000, battle_log_dir=td,
            )
            assert out["stopReason"] == "battle-lost", out
            ctx = out["stopContext"]
            assert ctx["mapId"] == 6 and ctx["nodeId"] == 45 and ctx["levelIndex"] == 1
            assert ctx["enemyTeamId"] == 33258 and ctx["stageId"] == "newbietraining-m6n45l1"
            steps = [st for st in out["steps"] if st.get("op") == "challenge"]
            assert steps and steps[0]["battleLogPath"] and os.path.exists(steps[0]["battleLogPath"])
            assert steps[0]["battleLogSummary"]["roundCount"] == 2
            saved = json.load(open(steps[0]["battleLogPath"], encoding="utf-8"))
            assert saved["raw"]["bi"] == 777 and saved["roundCount"] == 2
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    print("  ok  auto-challenge 服务端战斗日志落盘与失败上下文")


def test_direct_challenge_failure_triggers_local_calibration():
    import json
    import tempfile
    mod = load_mod()
    stages = mod.load_stage_config()
    state = {"r": 1, "curm": 6, "curn": 46, "ps": [5, 2, 0, 0, 0, 0, 0], "m6": [False] * 7}
    ctx = mod.derive_direct_failure_context(state, stages)
    assert ctx == {
        "mapId": 6, "nodeId": 46, "nodeName": "精英2-昆仑进化", "levelIndex": 3,
        "levelId": 3, "levelType": 1, "typeParams": "33263", "enemyTeamId": 33263,
        "stageId": "newbietraining-m6n46l3",
    }, ctx
    br = {
        "bi": 987654, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{"id": 1, "raceId": 318832, "name": "[灵初]极睿知渊·哆啦",
                                    "maxHp": 4485486, "hp": 4485486, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 33236, "name": "[灵初]终愿希望·夏因",
                                    "maxHp": 3957285, "hp": 3957285, "vigour": 100, "x": 1, "y": 0}]}]},
        ]},
        "fr": [{"rl": [{"csn": 1}, {"csn": 2}]}],
    }
    enemy_doc = {"ok": True, "teamId": 33263, "pose": [
        {"slot": 2, "pet": {"raceId": 33236, "name": "[灵初]终愿希望·夏因", "attr": "神光"}},
    ]}
    calls = []

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def eval(self, spec):
            calls.append(spec)
            if isinstance(spec, dict) and spec.get("enemyTeamQuery"):
                return dict(enemy_doc)
            if isinstance(spec, dict) and spec.get("directBattle"):
                return {
                    "ok": True, "applied": True, "payload": spec["action"]["payload"],
                    "before": dict(state), "after": dict(state),
                    "response": {"r": -6, "br": br}, "errors": [],
                }
            return {}

    class FakeApi:
        @staticmethod
        def AQLibClient(**kwargs):
            return FakeClient()

    seen = {}

    def fake_fallback(result_path, paths, *, enemy_team_path=None, battle_log_path=None, timeout=240.0):
        assert os.path.exists(result_path) and os.path.exists(battle_log_path) and os.path.exists(enemy_team_path)
        result_doc = json.load(open(result_path, encoding="utf-8"))
        seen.update({
            "result": result_doc, "enemyTeamPath": enemy_team_path,
            "battleLogPath": battle_log_path, "paths": paths,
        })
        return {"triggered": True, "status": "ok", "out": paths["fallbackOut"], "stagePath": paths["fallbackStage"]}

    old_build_js, old_enemy_js = mod.build_js, mod.build_enemy_team_js
    old_api, old_fallback = mod.load_api_module, mod.run_direct_failure_fallback
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"directBattle": True, "action": action, "apply": apply}
    mod.build_enemy_team_js = lambda tid: {"enemyTeamQuery": tid}
    mod.load_api_module = lambda: FakeApi
    mod.run_direct_failure_fallback = fake_fallback
    try:
        with tempfile.TemporaryDirectory() as td:
            out_path = os.path.join(td, "aoqi-newbietraining-m6n46l3.json")
            log_dir = os.path.join(td, "battlelogs")
            rc = mod.main([
                "--op", "challenge", "--apply", "--user-said", "继续挑战",
                "--confirm-file", os.path.join(ROOT, "tests", "fixtures", "local_confirm.json"),
                "--out", out_path, "--battle-log-dir", log_dir, "--fallback-mode", "sync",
                "--battle-interval-ms", "0",
            ])
            assert rc == 0, rc
            doc = json.load(open(out_path, encoding="utf-8"))
            assert doc["battleLost"] is True and doc["battleWin"] == 1
            assert doc["stopReason"] == "battle-lost" and doc["stopContext"] == ctx
            assert os.path.exists(doc["battleLogPath"]) and doc["battleLogPath"].startswith(log_dir)
            assert doc["battleLogSummary"]["battleId"] == 987654 and doc["battleLogSummary"]["roundCount"] == 2
            assert doc["steps"][0]["op"] == "challenge" and doc["steps"][0]["battleWin"] == 1
            assert len(doc.get("battleAttempts") or []) == 10 and doc.get("sameLineupTries") == 10
            assert sum(1 for a in doc["battleAttempts"] if a.get("battleWin") == 1) == 10
            assert doc["steps"][0]["battleLogPath"] == doc["battleLogPath"]
            assert os.path.exists(doc["enemyTeamPath"])
            assert doc["fallback"]["triggered"] is True and doc["fallback"]["status"] == "ok"
            assert any(isinstance(c, dict) and c.get("enemyTeamQuery") == 33263 for c in calls)
            assert seen["result"]["stopReason"] == "battle-lost"
            assert seen["result"]["stopContext"]["enemyTeamId"] == 33263
            assert seen["enemyTeamPath"] == doc["enemyTeamPath"]
            assert seen["battleLogPath"] == doc["battleLogPath"]
    finally:
        mod.build_js, mod.build_enemy_team_js = old_build_js, old_enemy_js
        mod.load_api_module, mod.run_direct_failure_fallback = old_api, old_fallback
    print("  ok  直接单次挑战失败自动落盘日志并调用本地模拟校准")


def test_direct_challenge_failure_background_fallback_exits_fast():
    import json
    import tempfile
    mod = load_mod()
    br = {
        "bi": 987655, "win": 1,
        "or": {"team": [
            {"players": [{"cts": [{"id": 1, "raceId": 318832, "name": "[灵初]极睿知渊·哆啦",
                                    "maxHp": 4485486, "hp": 4485486, "vigour": 130, "x": 0, "y": 0}]}]},
            {"players": [{"cts": [{"id": 2, "raceId": 33236, "name": "[灵初]终愿希望·夏因",
                                    "maxHp": 3957285, "hp": 3957285, "vigour": 100, "x": 1, "y": 0}]}]},
        ]},
        "fr": [{"rl": [{"csn": 1}, {"csn": 2}]}],
    }
    state = {
        "curm": 6, "curn": 46, "ps": [5, 2, 0, 0, 0, 0, 0],
        "nodePassStates": {"m6": {"total": 7, "passed": 1}},
        "mapNodes": {"m6": [True, False, False, False, False, False, False]},
    }
    class FakeClient:
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def eval(self, spec):
            if isinstance(spec, dict) and spec.get("enemyTeamQuery"):
                return {"ok": True, "teamId": 33263, "pose": []}
            return {
                "ok": True, "applied": True, "payload": spec["action"]["payload"],
                "before": dict(state), "after": dict(state),
                "response": {"r": -6, "br": br}, "errors": [],
            }
    class FakeApi:
        @staticmethod
        def AQLibClient(**kwargs):
            return FakeClient()
    seen = {}
    def fake_start(result_path, paths, *, enemy_team_path=None, battle_log_path=None):
        seen["result"] = json.load(open(result_path, encoding="utf-8"))
        seen["paths"] = paths
        return {"triggered": True, "status": "running", "mode": "background",
                "pid": 4242, "out": paths["fallbackOut"], "stagePath": paths["fallbackStage"]}
    old_build_js, old_enemy_js = mod.build_js, mod.build_enemy_team_js
    old_api, old_start, old_sync = mod.load_api_module, mod.start_direct_failure_fallback, mod.run_direct_failure_fallback
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"directBattle": True, "action": action, "apply": apply}
    mod.build_enemy_team_js = lambda tid: {"enemyTeamQuery": tid}
    mod.load_api_module = lambda: FakeApi
    mod.start_direct_failure_fallback = fake_start
    mod.run_direct_failure_fallback = lambda *a, **k: (_ for _ in ()).throw(AssertionError("默认不应阻塞同步回退"))
    try:
        with tempfile.TemporaryDirectory() as td:
            out_path = os.path.join(td, "aoqi-newbietraining-m6n46l3.json")
            rc = mod.main([
                "--op", "challenge", "--apply", "--user-said", "继续挑战",
                "--confirm-file", os.path.join(ROOT, "tests", "fixtures", "local_confirm.json"),
                "--out", out_path, "--battle-interval-ms", "0",
            ])
            assert rc == 0, rc
            doc = json.load(open(out_path, encoding="utf-8"))
            assert doc["battleLost"] is True and doc["stopReason"] == "battle-lost"
            assert doc["fallback"]["triggered"] is True and doc["fallback"]["status"] == "running"
            assert doc["fallback"]["mode"] == "background" and doc["fallback"]["pid"] == 4242
            assert seen["result"]["stopReason"] == "battle-lost" and seen["result"]["fallback"]["status"] == "pending"
    finally:
        mod.build_js, mod.build_enemy_team_js = old_build_js, old_enemy_js
        mod.load_api_module, mod.start_direct_failure_fallback, mod.run_direct_failure_fallback = old_api, old_start, old_sync
    print("  ok  默认后台回退启动后立即退出")


def test_strategy_op_and_resolution():
    mod = load_mod()
    assert "strategy" in mod.OPS and "strategy" in mod.READ_ONLY_OPS
    smod = mod.load_strategy_module()
    assert "1036_1" in smod.build_query_js(33230, 1000)
    stages = {
        5: [{"nodeId": 38, "name": "职业特训", "nodeIndex": 38, "finishBonus": "",
             "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": "33230"}]}]
    }
    assert mod.resolve_stage_level_team_id(stages, 5, 38, 1) == 33230
    try:
        mod.main(["--op", "strategy", "--out", "/tmp/should-not-write.json"])
    except SystemExit as e:
        assert "--team-id" in str(e) and "--level-index" in str(e)
    else:
        raise AssertionError("strategy 缺参数应被拒绝")
    print("  ok  strategy 只读操作登记、官方攻略 JS 与关卡 teamId 解析")


def test_stage_config_official_rules_archived():
    """newbietraining-stages.json 必须保留官方 LEVEL_CONFIG.rule 文本（含职业特训节点38）。"""
    path = os.path.join(SCRIPTS, "data", "newbietraining-stages.json")
    doc = json.load(open(path, encoding="utf-8"))
    assert doc["schema"] == "aoqi-newbietraining-stages/2"
    levels = [lv for nodes in doc["maps"].values() for n in nodes for lv in n["levels"]]
    assert len(levels) == 184 and all("rule" in lv for lv in levels)
    assert sum(1 for lv in levels if lv.get("rule")) == 181
    node38 = next(n for n in doc["maps"]["5"] if n["nodeId"] == 38)
    assert node38["name"] == "职业特训" and len(node38["levels"]) == 3
    for lv in node38["levels"]:
        assert "需1个大回合" in lv["rule"] and "神平衡职业" in lv["rule"] and "尼莫妮" in lv["rule"]
        assert lv["bonus"] and lv["strategy"] == "0#2"
    print("  ok  逐梦之途关卡官方规则文本已归档（含职业特训 3 小关）")


def test_formation_timeout_confirmed_and_unconfirmed():
    mod = load_mod()
    ps = "154#205#0#265#210#23#66#0#0"
    ev = mod.evaluate_formation_write(ps, {"ok": False, "timeout": True, "svc_ps": ps, "error": "timeout"})
    assert ev["ok"] is True and ev["writeAttempted"] == 1 and ev["writeOk"] == 0
    assert ev["ambiguousWrite"] == 1 and ev["ambiguousConfirmedWrite"] == 1
    assert ev["ambiguousPendingWrite"] == 0
    assert ev["verifiedByReadback"] is True and ev["warnings"]
    assert ev["errors"] == [] and ev["diff"] is None
    res = mod.build_set_formation_result(ps, {"ok": False, "timeout": True, "svc_ps": ps, "error": "timeout"})
    assert res["ok"] is True and res["errors"] == []
    assert res["ambiguousConfirmedWrite"] == 1 and res["verifiedByReadback"] is True
    assert res["after"] == {"r": 1, "ps": ps}

    unconfirmed = mod.build_set_formation_result(ps, {"ok": False, "timeout": True, "error": "timeout"})
    assert unconfirmed["ok"] is False and unconfirmed["errors"] == ["阵型写入失败：timeout"]
    assert unconfirmed["ambiguousWrite"] == 1 and unconfirmed["ambiguousConfirmedWrite"] == 0
    assert unconfirmed["ambiguousPendingWrite"] == 1
    assert unconfirmed["verifiedByReadback"] is False
    print("  ok  阵型写超时在回读阵型匹配时确认成功，无回读保持失败")


def test_verify_op_effect_by_state_cases():
    mod = load_mod()
    base = {"r": 1, "curm": 1, "curn": 4, "ps": [0, 0], "m1": [False, False],
            "tr": [], "in": [False, False], "ohp1": {"ohp": False}}
    assert mod.verify_op_effect_by_state("change-map", {"mapId": 2}, base, {**base, "curm": 2}) is True
    assert mod.verify_op_effect_by_state("change-map", {"mapId": 3}, base, {**base, "curm": 2}) is False
    assert mod.verify_op_effect_by_state("move", {"mapId": 2, "node": 7}, base,
                                         {**base, "curm": 2, "curn": 7}) is True
    assert mod.verify_op_effect_by_state("move", {"mapId": 2, "node": 7}, base,
                                         {**base, "curm": 2, "curn": 8}) is False
    assert mod.verify_op_effect_by_state("pass-reward", {"mi": 1, "ni": 2}, base,
                                         {**base, "m1": [False, True]}) is True
    assert mod.verify_op_effect_by_state("pass-reward", {"mi": 1, "ni": 2}, base,
                                         {**base, "m1": [False, False]}) is False
    assert mod.verify_op_effect_by_state("task-prize", {"tk": 4}, base, {**base, "tr": [4]}) is True
    assert mod.verify_op_effect_by_state("task-prize", {"tk": 5}, base, {**base, "tr": [4]}) is False
    assert mod.verify_op_effect_by_state("finish-introduce", {"id": 1}, base, {**base, "in": [False, True]}) is True
    assert mod.verify_op_effect_by_state("finish-introduce", {"id": 0}, base, {**base, "in": [False, True]}) is False
    assert mod.verify_op_effect_by_state("quick-pass", {}, base, {**base, "ps": [1, 0]}) is True
    assert mod.verify_op_effect_by_state("challenge-boss", {}, base,
                                         {**base, "m1": [True, False]}) is True
    assert mod.verify_op_effect_by_state("open-box", {}, base, base) is False
    assert mod.verify_op_effect_by_state("old-player-bonus", {"ch": 1}, base,
                                         {**base, "ohp1": {"ohp": True}}) is True
    assert mod.verify_op_effect_by_state("old-player-bonus", {"ch": 1}, base, base) is False
    print("  ok  写后状态确认覆盖地图/移动/节点奖励/任务/引导/关卡/老玩家补偿")


def test_annotate_generic_write_result_ambiguous_confirm():
    mod = load_mod()
    before = {"r": 1, "tr": []}
    after_ok = {"r": 1, "tr": [4]}
    action = {"payload": {"tk": 4}}
    val = {
        "ok": False, "before": before, "after": after_ok, "payload": {"tk": 4},
        "response": {"__timeout": True}, "errors": ["写命令失败：timeout"], "applied": True,
    }
    mod.annotate_generic_write_result(val, "task-prize", action)
    assert val["ok"] is True and val["errors"] == []
    assert val["ambiguousWrite"] == 1 and val["ambiguousConfirmedWrite"] == 1
    assert val["ambiguousPendingWrite"] == 0
    assert val["verifiedByReadback"] is True and val["warnings"]
    val_bad = {
        "ok": False, "before": before, "after": before, "payload": {"tk": 4},
        "response": {"__timeout": True}, "errors": ["写命令失败：timeout"], "applied": True,
    }
    mod.annotate_generic_write_result(val_bad, "task-prize", action)
    assert val_bad["ok"] is False and val_bad["ambiguousConfirmedWrite"] == 0
    assert val_bad["ambiguousPendingWrite"] == 1
    assert val_bad["verifiedByReadback"] is False
    print("  ok  普通写命令超时按写后状态确认，未生效保持失败")


def test_claim_tasks_timeout_confirmed_by_after_state():
    import tempfile
    mod = load_mod()
    before = {"r": 1, "curm": 1, "curn": 4, "tr": [], "tk4": "1:1", "tk43": "0:60000",
              "m1": [False, False]}
    cases = [
        (True, {"r": 1, "curm": 1, "curn": 4, "tr": [4], "tk4": "1:1", "tk43": "0:60000",
                "m1": [True, False]}, True),
        (False, dict(before), False),
    ]
    for confirmed, after_raw, expect_ok in cases:
        class FakeClient:
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def eval(self, spec):
                if isinstance(spec, dict) and spec.get("pre"):
                    return {"ok": True, "before": dict(before), "errors": []}
                return {
                    "ok": expect_ok, "applied": True,
                    "claims": [{"taskId": 4, "ok": False, "response": {"__timeout": True}}],
                    "after": dict(after_raw), "afterOk": True,
                    "errors": ["任务 4 领取失败：{\"__timeout\": true}"],
                }
        class FakeApi:
            @staticmethod
            def AQLibClient(**kwargs):
                return FakeClient()
        old_build_js, old_claim_js, old_api = mod.build_js, mod.build_claim_tasks_js, mod.load_api_module
        mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"pre": True}
        mod.build_claim_tasks_js = lambda ids, wait: {"claim": ids}
        mod.load_api_module = lambda: FakeApi
        try:
            with tempfile.TemporaryDirectory() as td:
                out_path = os.path.join(td, "claim.json")
                rc = mod.main(["--op", "claim-tasks", "--apply", "--user-said", "领取奖励", "--out", out_path])
                doc = json.load(open(out_path, encoding="utf-8"))
                assert rc == (0 if expect_ok else 2), (rc, doc)
                assert doc["ok"] is expect_ok, doc
                assert doc["claims"][0]["ok"] is expect_ok
                assert doc["writeAttempted"] == 1 and doc["writeOk"] == 0
                assert doc["ambiguousWrite"] == 1
                assert doc["ambiguousConfirmedWrite"] == (1 if confirmed else 0)
                assert doc["verifiedByReadback"] is confirmed
                if confirmed:
                    assert doc["errors"] == [] and doc["warnings"]
                else:
                    assert any("任务 4 领取失败" in e for e in doc["errors"])
        finally:
            mod.build_js, mod.build_claim_tasks_js, mod.load_api_module = old_build_js, old_claim_js, old_api
    print("  ok  批量领取不确定写按写后 tr 确认，未到账保持失败")


def test_auto_challenge_exec_op_and_formation_readback_stats():
    mod = load_mod()
    stages = {1: [{"nodeId": 1, "name": "测试节点", "nodeIndex": 1, "nodeType": 1,
                   "finishBonus": "", "preTask": 0,
                   "levels": [{"levelId": 1, "levelType": "1", "preTask": 0, "typeParams": ""}]}]}
    state = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}

    class TimeoutExecClient:
        def eval(self, spec):
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None):
                return {"ok": True, "before": dict(state)}
            act = spec["action"]
            before = dict(state)
            state["ps"] = [1]
            state["m1"] = [True]
            return {"ok": False, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": {"__timeout": True}, "after": dict(state),
                    "errors": ["写命令失败：timeout"]}

    old_build_js = mod.build_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    try:
        out = mod.run_auto_challenge(TimeoutExecClient(), stages, [1], apply=True, wait_ms=1000)
    finally:
        mod.build_js = load_auto_mod().build_js = old_build_js
    assert out["ok"] is True, out
    assert out["writeAttempted"] == 1 and out["ambiguousWrite"] == 1
    assert out["ambiguousConfirmedWrite"] == 1 and out["ambiguousPendingWrite"] == 0
    assert out["verifiedByReadback"] is True
    step = out["steps"][0]
    assert step["ok"] is True and step["ambiguousConfirmedWrite"] is True
    assert step["verifiedByReadback"] is True and step["error"] is None

    # 阵型写超时但回读 svc_ps 已匹配：apply_lineup 复用回读确认并累计 out 统计。
    state2 = {"r": 1, "curm": 1, "curn": 1, "lczdl": 100, "ps": [0], "m1": [False]}
    cand = "1#2#3#0#5#6#0#8#9"

    class FormationTimeoutClient:
        active_ps = None
        def eval(self, spec):
            nonlocal state2
            if spec is None or (isinstance(spec, dict) and spec.get("action") is None and "formation_ps" not in spec):
                return {"ok": True, "before": dict(state2)}
            if isinstance(spec, dict) and "formation_ps" in spec:
                ps = spec["formation_ps"]
                self.active_ps = ps
                return {"ok": False, "timeout": True, "svc_ps": ps, "error": "timeout"}
            act = spec["action"]
            before = dict(state2)
            if act["op"] == "quick-pass":
                return {"ok": False, "applied": True, "payload": act.get("payload"), "before": before,
                        "response": {"r": -9}, "after": dict(state2), "errors": ["write failed"]}
            state2["ps"] = [1]
            state2["m1"] = [True]
            return {"ok": True, "applied": True, "payload": act.get("payload"), "before": before,
                    "response": {"r": 1, "br": {"win": 0, "bi": 9}}, "after": dict(state2), "errors": []}

    old_build_js, old_form = mod.build_js, mod.build_formation_js
    mod.build_js = load_auto_mod().build_js = lambda action, apply, wait: {"action": action, "apply": apply}
    mod.build_formation_js = load_auto_mod().build_formation_js = lambda ps, wait=10000: {"formation_ps": ps}
    try:
        out2 = mod.run_auto_challenge(
            FormationTimeoutClient(), stages, [1], apply=True, wait_ms=1000,
            lineup_candidates=[cand], same_lineup_tries=10)
    finally:
        mod.build_js = old_build_js
        load_auto_mod().build_js = old_build_js
        mod.build_formation_js = old_form
        load_auto_mod().build_formation_js = old_form
    assert out2["ok"] is True, out2
    assert out2["writeAttempted"] == 3 and out2["writeOk"] == 1, out2["steps"]
    assert out2["ambiguousWrite"] == 1 and out2["ambiguousConfirmedWrite"] == 1
    assert out2["ambiguousPendingWrite"] == 0
    assert out2["verifiedByReadback"] is True and out2["warnings"]
    form_step = next(st for st in out2["steps"] if st.get("op") == "set-formation")
    assert form_step["ok"] is True and form_step["ambiguousConfirmedWrite"] == 1
    assert form_step["verifiedByReadback"] is True and form_step["warnings"]
    print("  ok  auto-challenge 不确定写与阵型回读确认计入统计")

def test_config_and_snapshot_loaders_strict():
    mod = load_mod()
    td = tempfile.mkdtemp()
    bad = os.path.join(td, "bad.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{broken")
    for loader in (mod.load_task_config, mod.load_stage_config, mod.load_pet_name_index,
                   mod.load_evo_entries, mod.load_owned_pets):
        try:
            loader(bad)
        except mod.ConfigError as exc:
            assert "读取失败" in str(exc), (loader.__name__, exc)
        else:
            raise AssertionError(f"{loader.__name__} 应拒绝损坏 JSON")
    wrong = os.path.join(td, "wrong.json")
    with open(wrong, "w", encoding="utf-8") as f:
        json.dump({"tasks": [{"taskId": True}]}, f)
    try:
        mod.load_task_config(wrong)
    except mod.ConfigError as exc:
        assert "taskId 非法" in str(exc), exc
    else:
        raise AssertionError("load_task_config 应拒绝 bool taskId")
    with open(wrong, "w", encoding="utf-8") as f:
        json.dump({"maps": {"1": "bad"}}, f)
    try:
        mod.load_stage_config(wrong)
    except mod.ConfigError as exc:
        assert "必须是列表" in str(exc), exc
    else:
        raise AssertionError("load_stage_config 应拒绝非列表节点")
    with open(wrong, "w", encoding="utf-8") as f:
        json.dump({"entries": {"1": "bad"}}, f)
    for loader in (mod.load_pet_name_index, mod.load_evo_entries):
        try:
            loader(wrong)
        except mod.ConfigError as exc:
            assert "必须是对象" in str(exc), (loader.__name__, exc)
        else:
            raise AssertionError(f"{loader.__name__} 应拒绝非对象 entry")
    with open(wrong, "w", encoding="utf-8") as f:
        json.dump({"pets": ["bad"]}, f)
    try:
        mod.load_owned_pets(wrong)
    except mod.ConfigError as exc:
        assert "非对象条目" in str(exc), exc
    else:
        raise AssertionError("load_owned_pets 应拒绝非对象精灵")
    missing = os.path.join(td, "missing.json")
    assert mod.load_owned_pets(missing) == []
    print("  ok  逐梦之途配置与拥有快照严格读取")


def test_same_lineup_core_rejects_below_ten():
    mod = load_mod()
    for bad in (1, 9):
        try:
            mod.run_auto_challenge(None, {}, [1], apply=False, wait_ms=1, same_lineup_tries=bad)
        except ValueError as exc:
            assert "same_lineup_tries" in str(exc) and "不得低于 10" in str(exc), exc
        else:
            raise AssertionError(f"run_auto_challenge 应拒绝同阵刷关次数 {bad}")
    print("  ok  auto-challenge 核心函数拒绝低于 10 的同阵刷关次数")



def main():
    test_constants_and_commands()
    test_build_action_payloads()
    test_parse_state_and_errors()
    test_task_config_and_claim_plan()
    test_claim_tasks_js_and_gate()
    test_response_classifier_shared_rules_and_js_injection()
    test_build_js_and_safety()
    test_stage_config_and_auto_plan()
    test_run_auto_challenge_fallback_and_pass_reward()
    test_battle_response_with_br_and_formation_js()
    test_lineup_planner()
    test_lineup_auto_excludes_contract_beast()
    test_lineup_warehouse_exclusion_reporting()
    test_set_formation_contract_validation()
    test_run_auto_challenge_lineup_rotation()
    test_run_auto_challenge_same_lineup_grind()
    test_same_lineup_core_rejects_below_ten()
    test_auto_challenge_max_nodes_and_formation_options()
    test_load_lineup_candidates_validation()
    test_auto_challenge_helper_level_fallback()
    test_set_formation_preview()
    test_set_formation_result_reports_readback_diff()
    test_reward_label_resolution()
    test_auto_challenge_time_budget_stops_at_boundary()
    test_enemy_team_resolution_and_js()
    test_auto_challenge_battle_log_dir_and_stop_context()
    test_direct_challenge_failure_triggers_local_calibration()
    test_direct_challenge_failure_background_fallback_exits_fast()
    test_strategy_op_and_resolution()
    test_stage_config_official_rules_archived()
    test_formation_timeout_confirmed_and_unconfirmed()
    test_verify_op_effect_by_state_cases()
    test_annotate_generic_write_result_ambiguous_confirm()
    test_claim_tasks_timeout_confirmed_by_after_state()
    test_auto_challenge_exec_op_and_formation_readback_stats()
    test_config_and_snapshot_loaders_strict()
    print("aoqi-newbietraining tests passed")


if __name__ == "__main__":
    main()