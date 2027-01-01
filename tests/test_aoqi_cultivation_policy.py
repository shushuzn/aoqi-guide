#!/usr/bin/env python3
"""培养策略共享模块与跨脚本一致性契约回归测试。"""
from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def load_mod(name: str, filename: str):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_pet(pid=1, name="[灵初]契约测试", power=5000, *, gift=(80, 100), unlit=1, stage=(5, 7)):
    return {
        "id": pid, "raceId": 1000 + pid, "sid": "1001", "name": name, "power": power,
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
        "sourceBeast": {"slots": [{"stageLevel": stage[0], "maxStageLevel": stage[1]}]},
        "yuanhun": {"slots": [{"jobId": 1, "exclusiveId": 10, "isActivateExclusive": True}]},
        "stargod": {"slots": [{"state": 1, "index": 0, "level": 6}]},
    }


def test_policy_single_source_and_order(policy, pareto, auto, cultivate, stargod_pareto):
    assert policy.OBJECTIVE_KEYS == ("current_power", "subsystem_gap", "power_gap")
    w = policy.RESOURCE_WEIGHTS
    assert w["sourceStage"] > w["sourceStar"] > w["stargod"] > w["starwheel"] > w["yuanhun"] == w["equipment"]
    assert w["yuanhun"] > w["proficient"] > w["talent"] > w["levelup"]
    assert set(policy.SUBSYSTEM_WEIGHTS) == set(policy.SUBSYSTEM_RESOURCE_KEYS)
    assert len(policy.SUBSYSTEM_WEIGHTS) == 12
    assert set(policy.KNOWN_CULTIVATION_OPS) == set(policy.ACTION_RESOURCE_KEYS) | {"source"}
    assert set(policy.ALLOWED_ARG_FLAGS) == set(policy.KNOWN_CULTIVATION_OPS)
    assert pareto.RESOURCE_WEIGHTS == policy.RESOURCE_WEIGHTS
    assert pareto.SUBSYSTEM_WEIGHTS == policy.SUBSYSTEM_WEIGHTS
    assert pareto.ACTION_RESOURCE_KEYS == policy.ACTION_RESOURCE_KEYS
    assert pareto.OBJECTIVES == policy.OBJECTIVES
    assert auto.POLICY.RESOURCE_WEIGHTS == policy.RESOURCE_WEIGHTS
    assert pareto.sort_bottlenecks is pareto.POLICY.sort_bottlenecks
    assert policy.talent_gold_cost(0) == 1000 and policy.talent_gold_cost(5) == 20000
    assert policy.talent_gold_cost(6) == policy.talent_gold_cost(12) == 1000
    assert cultivate.TALENT_GOLD_COST_LIST == pareto.TALENT_GOLD_COST_LIST == policy.TALENT_GOLD_COST_LIST
    assert pareto.TALENT_GOLD_COST_LIST is pareto.POLICY.TALENT_GOLD_COST_LIST
    assert pareto.STARGOD_UPGRADE_COST is pareto.POLICY.STARGOD_SLOT_UPGRADE_COST
    assert pareto.STARGOD_POWER_BY_QUALITY is pareto.POLICY.STARGOD_POWER_BY_QUALITY
    assert pareto.STARGOD_MIN_USABLE_QUALITY == cultivate.STARGOD_MIN_USABLE_QUALITY == policy.STARGOD_MIN_USABLE_QUALITY == 5
    assert auto._stargod_slot_usable({"quality": 5}) is True
    assert auto._stargod_slot_usable({"quality": 4}) is False
    scan = load_mod("scan_contract_test", "aoqi-cultivation-scan.py")
    scan_js = scan.build_scan_js(["灵初"], 0)
    assert "__STARGOD_MIN_QUALITY__" not in scan_js
    assert f"it.quality < {policy.STARGOD_MIN_USABLE_QUALITY} " in scan_js
    for name in ("aoqi-cultivation-scan.py", "aoqi-pet-organize.py", "aoqi-source-scan.py", "aoqi-stargod-scan.py"):
        mod = load_mod("parse_eras_test_" + name.replace("-", "_").replace(".", "_"), name)
        assert mod.parse_eras is mod.WRITE_UTILS.parse_eras
        assert mod.parse_eras("灵初， 神运") == ["灵初", "神运"]
    assert cultivate.TALENT_GOLD_COST_LIST is cultivate.POLICY.TALENT_GOLD_COST_LIST
    assert cultivate.STARGOD_SLOT_UPGRADE_COST is cultivate.POLICY.STARGOD_SLOT_UPGRADE_COST
    assert stargod_pareto.POWER_BY_QUALITY is stargod_pareto.POLICY.STARGOD_POWER_BY_QUALITY
    assert cultivate.talent_gold_cost(6) == pareto._talent_gold_cost(6) == auto._talent_gold_cost(6) == 1000
    assert cultivate.UPGRADE_TYPES == policy.FLAG_VALUE_CHOICES["--type"]
    parser = cultivate.build_parser()
    actions = {opt: action for action in parser._actions for opt in action.option_strings}
    choice_flags = {flag for flag, action in actions.items() if action.choices} - {"--op", "--talent-action"}
    assert choice_flags == set(policy.FLAG_VALUE_CHOICES)
    for flag, choices in policy.FLAG_VALUE_CHOICES.items():
        assert tuple(actions[flag].choices) == tuple(choices), flag
    for flag in policy.INT_VALUE_FLAGS:
        assert actions[flag].type is int, flag
    assert cultivate.STARGOD_SLOT_UPGRADE_COST == pareto.STARGOD_UPGRADE_COST == policy.STARGOD_SLOT_UPGRADE_COST
    assert stargod_pareto.POWER_BY_QUALITY == pareto.STARGOD_POWER_BY_QUALITY == policy.STARGOD_POWER_BY_QUALITY
    assert policy.stargod_power(6, 8) == policy.stargod_power(6, 99) == 650
    assert policy.stargod_power(6, 1) == 140 and policy.stargod_power(9, 1) == 0
    assert stargod_pareto.battle_power is stargod_pareto.POLICY.stargod_power
    assert stargod_pareto.battle_power(6, 6) == policy.stargod_power(6, 6) == 490
    print("  ok  培养权重、目标、子系统、动作映射与消耗/战力表单一事实源一致")


def test_strict_validation_rejects_inconsistencies(policy, pareto):
    rec = pareto.analyze_pet(make_pet())
    policy.validate_record(rec)
    source_actions = [a for a in rec["nextActions"] if a["op"] == "source"]
    assert source_actions and source_actions[0]["resourceWeight"] == policy.RESOURCE_WEIGHTS["sourceStage"]
    bad = copy.deepcopy(rec)
    bad["nextActions"][0]["resourceWeight"] = 999.0
    try:
        policy.validate_record(bad)
        raise AssertionError("resourceWeight 与策略表不一致应报错")
    except ValueError:
        pass
    bad_action = copy.deepcopy(rec["nextActions"][0])
    bad_action["op"] = "unknown-op"
    try:
        policy.validate_action(bad_action)
        raise AssertionError("未知动作应报错")
    except ValueError:
        pass
    try:
        policy.action_resource_weight({"op": "source", "args": ["--source-part"]})
        raise AssertionError("缺少源兽分项参数应报错")
    except ValueError:
        pass
    good_levelup = {"op": "levelup", "args": ["--type", "max"], "resourceWeight": 0.3, "priorityScore": 1}
    policy.validate_action(good_levelup)
    for bad_args in (["--type", "max", "extra"], ["--type", "bogus"], ["--type"], "not-a-list",
                     ["--type", "max", "--type", "one"]):
        bad_arg_action = dict(good_levelup, args=bad_args)
        try:
            policy.validate_action(bad_arg_action)
            raise AssertionError(f"畸形 args 应报错：{bad_args!r}")
        except ValueError:
            pass
    try:
        policy.validate_action({"op": "badge", "args": ["--badge-action", "upgrade"],
                                "resourceWeight": 1.0, "priorityScore": 1})
        raise AssertionError("badge 缺少 --slot 应报错")
    except ValueError:
        pass
    try:
        policy.validate_action({"op": "talent", "args": ["--type", "max"],
                                "resourceWeight": 0.5, "priorityScore": 1})
        raise AssertionError("talent 不应接受非空参数")
    except ValueError:
        pass
    for bad_action in (
        {"op": "stargod", "args": ["--slot", "0", "--stargod-action", "equip"],
         "resourceWeight": 1.5, "priorityScore": 1},
        {"op": "stargod", "args": ["--slot", "0", "--stargod-action", "unlock-space"],
         "resourceWeight": 1.5, "priorityScore": 1},
        {"op": "equipment", "args": ["--slot", "0", "--equipment-action", "equip", "--equipment-define-id", "9"],
         "resourceWeight": 1.0, "priorityScore": 1},
        {"op": "equipment", "args": ["--slot", "0", "--equipment-action", "absorb"],
         "resourceWeight": 1.0, "priorityScore": 1},
    ):
        try:
            policy.validate_action(bad_action)
            raise AssertionError(f"缺少条件必需参数应报错：{bad_action}")
        except ValueError:
            pass
    policy.validate_action({"op": "stargod", "args": ["--slot", "0", "--stargod-action", "equip",
                                                      "--stargod-define-id", "9"],
                            "resourceWeight": 1.5, "priorityScore": 1})
    policy.validate_action({"op": "equipment", "args": ["--slot", "0", "--equipment-action", "absorb",
                                                        "--equipment-materials", "1:2"],
                            "resourceWeight": 1.0, "priorityScore": 1})
    for bad_flag_action in (
        dict(good_levelup, args=["--type", "max", "--slot", "0"]),
        {"op": "source", "args": ["--source-part", "star", "--slot", "0"],
         "resourceWeight": 3.0, "priorityScore": 1},
        {"op": "stargod", "args": ["--slot", "0", "--type", "max"],
         "resourceWeight": 1.5, "priorityScore": 1},
    ):
        try:
            policy.validate_action(bad_flag_action)
            raise AssertionError(f"动作包含不属于该 op 的参数应报错：{bad_flag_action}")
        except ValueError as exc:
            assert "不允许的参数" in str(exc)
    bad = copy.deepcopy(rec)
    bad["details"]["subsystemGapWeighted"]["sourceStage"] = 9.0
    try:
        policy.validate_record(bad)
        raise AssertionError("加权明细与 subsystem_gap 不一致应报错")
    except ValueError:
        pass
    bad = copy.deepcopy(rec)
    bad["priorityActions"] = bad["priorityActions"][:-1]
    try:
        policy.validate_record(bad)
        raise AssertionError("priorityActions 与 nextActions 集合不一致应报错")
    except ValueError:
        pass
    bad = copy.deepcopy(rec)
    bad["priorityActions"] = list(reversed(bad["priorityActions"]))
    if len(bad["priorityActions"]) > 1 and bad["priorityActions"][0]["priorityScore"] != bad["priorityActions"][1]["priorityScore"]:
        try:
            policy.validate_record(bad)
            raise AssertionError("priorityActions 未按加权分排序应报错")
        except ValueError:
            pass
    print("  ok  严格校验拦截权重不一致、未知动作、畸形源兽参数与加权明细篡改")


def test_cross_script_weighted_contract(policy, pareto, bridge, candidates, auto):
    state = {"collectedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
             "pets": [make_pet()]}
    result = pareto.analyze(state)
    keys = [policy.objective_sort_key(r) for r in result["allRecords"]]
    assert keys == sorted(keys)
    plan = bridge.build_plan(
        state=state, stage={"id": "s-contract", "title": "契约关卡"}, stage_id="s-contract",
        goal_pet_ids=[1], sid_index_path="/nonexistent-index.json",
    )
    assert plan["bottlenecks"] == policy.sort_bottlenecks(plan["bottlenecks"])
    assert plan["recommendedActions"]
    for action in plan["recommendedActions"]:
        policy.validate_action(action)
    top = plan["recommendedActions"][0]
    assert top["op"] == "source" and top["resourceWeight"] == policy.RESOURCE_WEIGHTS["sourceStage"]
    scores = [a["priorityScore"] for a in plan["recommendedActions"]]
    assert scores == sorted(scores, reverse=True)
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "bridge.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False)
        index = candidates.load_bridge_index(path)
        indexed = index["s-contract"]["topAction"]
        assert indexed["op"] == top["op"]
        assert indexed["priorityScore"] == top["priorityScore"]
        assert indexed["resourceWeight"] == top["resourceWeight"]
        bad_plan = copy.deepcopy(plan)
        bad_plan["recommendedActions"][0]["resourceWeight"] = 0.5
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(bad_plan, fh, ensure_ascii=False)
        try:
            candidates.load_bridge_index(path)
            raise AssertionError("候选脚本应拒绝权重与动作不匹配的桥接动作")
        except ValueError as exc:
            assert "不符合培养策略" in str(exc)
        bad_schema = copy.deepcopy(plan)
        bad_schema["schema"] = "aoqi-challenge-bridge/2"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(bad_schema, fh, ensure_ascii=False)
        try:
            candidates.load_bridge_index(path)
            raise AssertionError("候选脚本应拒绝未知桥接 schema")
        except ValueError as exc:
            assert "schema" in str(exc)
        try:
            pareto.extract_goal_pet_ids(path)
            raise AssertionError("目标加权文件应拒绝未知桥接 schema")
        except ValueError as exc:
            assert "schema" in str(exc)
        missing_schema = {"lineupPets": [{"petId": 1}]}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(missing_schema, fh, ensure_ascii=False)
        try:
            pareto.extract_goal_pet_ids(path)
            raise AssertionError("目标加权文件应拒绝缺少 schema 的桥接结构")
        except ValueError as exc:
            assert "schema" in str(exc)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"schema": "aoqi-challenge-candidates/1", "candidates": []}, fh, ensure_ascii=False)
        try:
            bridge.load_candidate_doc(path)
            raise AssertionError("桥接脚本应拒绝未知候选文件 schema")
        except ValueError as exc:
            assert "schema" in str(exc)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"foo": []}, fh, ensure_ascii=False)
        try:
            candidates.load_bridge_index(path)
            raise AssertionError("候选脚本应拒绝无法识别的桥接容器结构")
        except ValueError as exc:
            assert "容器结构" in str(exc)
        for bad_container in ({"bridges": ["bad"]}, {"byStage": {"s-contract": "bad"}}):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(bad_container, fh, ensure_ascii=False)
            try:
                candidates.load_bridge_index(path)
                raise AssertionError("候选脚本应拒绝容器内非对象条目")
            except ValueError as exc:
                assert "非对象" in str(exc)
        for bad_container, needle in (
            ({"bridges": [plan], "byStage": {"stage": plan}}, "恰好一个"),
            ({"bridges": [], "results": []}, "恰好一个"),
            ({"bridges": "bad"}, "必须是列表"),
            ({"byStage": "bad"}, "必须是对象"),
        ):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(bad_container, fh, ensure_ascii=False)
            try:
                candidates.load_bridge_index(path)
                raise AssertionError("候选脚本应拒绝混用/类型错误的桥接容器")
            except ValueError as exc:
                assert needle in str(exc), (bad_container, str(exc))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"bridges": []}, fh, ensure_ascii=False)
        assert candidates.load_bridge_index(path) == {}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"schema": "aoqi-challenge-candidates/2", "candidates": ["bad"]}, fh, ensure_ascii=False)
        try:
            bridge.load_candidate_doc(path)
            raise AssertionError("桥接脚本应拒绝候选文件中的非对象条目")
        except ValueError as exc:
            assert "非对象" in str(exc)
        try:
            bridge.select_candidate({"candidates": ["bad"]})
            raise AssertionError("select_candidate 应拒绝候选列表中的非对象条目")
        except ValueError as exc:
            assert "非对象" in str(exc)
        assert bridge.select_candidate(None) is None
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"pets": ["bad"]}, fh, ensure_ascii=False)
        for fn in (bridge.load_state, candidates.load_state_pets):
            try:
                fn(path)
                raise AssertionError("状态文件 pets 中的非对象条目应报错")
            except ValueError as exc:
                assert "非对象" in str(exc) and "第 0 项" in str(exc)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(["bad"], fh, ensure_ascii=False)
        try:
            candidates.load_dictionary(path)
            raise AssertionError("图鉴字典中的非对象条目应报错")
        except ValueError as exc:
            assert "非对象" in str(exc) and "第 0 项" in str(exc)
        for fn in (
            lambda: bridge.build_sid_pet_map({"pets": ["bad"]}),
            lambda: candidates.build_candidates({"pets": ["bad"]}, [], {}, set(),
                                                {"names": {}, "sids": {}, "raceIds": {}}),
        ):
            try:
                fn()
                raise AssertionError("内联状态 pets 中的非对象条目应报错")
            except ValueError as exc:
                assert "非对象" in str(exc)
    rec = result["allRecords"][0]
    assert auto._block_scores(rec)["source"] == max(
        policy.action_priority_score(a) for a in rec["priorityActions"] if a["op"] == "source")
    print("  ok  帕累托→桥接→候选→自动培养跨脚本排序、权重与严格校验一致")


def test_bridge_top_actions_filters_infeasible_before_limit(policy, pareto, bridge):
    pet = make_pet(gift=(80, 100), unlit=1, stage=(5, 7))
    pet["powerBreakdown"].update(levelPower=50, stargodPower=100, maxStargodPower=200, maxProficientPower=100)
    pet["stargod"]["slots"][0].update(quality=6, level=6)
    pet["stargod"]["maxLevel"] = 8
    record = pareto.analyze_pet(pet)
    assert len(record["priorityActions"]) >= 5
    for action in record["priorityActions"][:3]:
        action["feasible"] = False
    policy.validate_record(record)
    expected = [a["op"] for a in record["priorityActions"] if a.get("feasible") is not False][:3]

    class FakePareto:
        state_freshness = staticmethod(pareto.state_freshness)
        validate_record = staticmethod(pareto.validate_record)
        validate_action = staticmethod(pareto.validate_action)
        sort_bottlenecks = staticmethod(pareto.sort_bottlenecks)

        @staticmethod
        def analyze_pet(_pet, catalog=None, balances=None):
            return copy.deepcopy(record)

    state = {"collectedAt": dt.datetime.now(dt.timezone.utc).isoformat(), "pets": [pet]}
    plan = bridge.build_plan(
        state=state, stage={"id": "s-top3", "title": "top3"}, stage_id="s-top3",
        goal_pet_ids=[1], sid_index_path="/nonexistent-index.json", pareto_mod=FakePareto,
    )
    top = plan["bottlenecks"][0]["topActions"]
    assert [a["op"] for a in top] == expected
    print("  ok  桥接 topActions 先过滤不可行动作再截取 3 条")


def main():
    from aoqi import cultivation_policy as policy
    pareto = load_mod("pareto_contract_test", "aoqi-cultivate-pareto.py")
    auto = load_mod("auto_contract_test", "aoqi-cultivate-pareto-auto.py")
    bridge = load_mod("bridge_contract_test", "aoqi-challenge-bridge.py")
    candidates = load_mod("candidates_contract_test", "aoqi-challenge-candidates.py")
    cultivate = load_mod("cultivate_contract_test", "aoqi-cultivate.py")
    stargod_pareto = load_mod("stargod_pareto_contract_test", "aoqi-stargod-pareto.py")
    test_policy_single_source_and_order(policy, pareto, auto, cultivate, stargod_pareto)
    test_strict_validation_rejects_inconsistencies(policy, pareto)
    test_cross_script_weighted_contract(policy, pareto, bridge, candidates, auto)
    test_bridge_top_actions_filters_infeasible_before_limit(policy, pareto, bridge)
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
