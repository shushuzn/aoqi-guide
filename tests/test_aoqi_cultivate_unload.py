#!/usr/bin/env python3
"""aoqi-cultivate-unload.py 离线回归测试：`python3 tests/test_aoqi_cultivate_unload.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

from cultivate_test_common import SCRIPTS, FakeStargodWearClient, load_mod


def load_unload_mod():
    path = os.path.join(SCRIPTS, "aoqi-cultivate-unload.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivate_unload_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _slot(index, define_id, *, state=1, changeable=False, quality=3, level=1):
    return {
        "index": index, "state": state, "defineId": define_id, "level": level,
        "quality": quality, "changeable": changeable,
    }


def _useless_state_and_analysis():
    pets = [
        {"id": 45, "raceId": 5275, "name": "进化前位", "bag": "pack",
         "stargod": {"slots": [
             _slot(0, 8), _slot(1, 0, state=0), _slot(6, 79, changeable=True, quality=5),
         ]}},
        {"id": 100, "raceId": 5914, "name": "重复实例", "bag": "pack", "stargod": {"slots": []}},
        {"id": 200, "raceId": 5275, "name": "仓库前位", "bag": "vip",
         "stargod": {"slots": [_slot(0, 10)]}},
        {"id": 300, "raceId": 6964, "name": "被支配精灵", "bag": "pack",
         "stargod": {"slots": [_slot(2, 67)]}},
    ]
    analysis = {"allRecords": [
        {"petId": 45, "raceId": 5275, "name": "进化前位",
         "status": "evolutionPredecessor", "statusReason": "账号已拥有进化后代"},
        {"petId": 100, "raceId": 5914, "name": "重复实例",
         "status": "duplicateInstance", "statusReason": "同 raceId 重复实例"},
        {"petId": 200, "raceId": 5275, "name": "仓库前位",
         "status": "duplicateInstance", "statusReason": "同 raceId 重复实例"},
        {"petId": 300, "raceId": 6964, "name": "被支配精灵",
         "status": "dominated", "statusReason": "在帕累托目标向量上被其他候选支配"},
    ]}
    return {"pets": pets}, analysis


def test_plan_selects_useless_and_unloadable_slots():
    mod = load_unload_mod()
    state, analysis = _useless_state_and_analysis()
    plan = mod.plan_unload(state, analysis)
    assert [c["petId"] for c in plan["candidates"]] == [45, 100]
    assert plan["candidateCount"] == 2 and plan["slotCount"] == 1 and plan["lockedSlotCount"] == 1
    cand45 = plan["candidates"][0]
    assert [s["slotIndex"] for s in cand45["unloadableSlots"]] == [0]
    assert [s["slotIndex"] for s in cand45["lockedSlots"]] == [6]
    assert plan["skippedWarehouseCount"] == 1 and plan["skippedWarehouse"][0]["petId"] == 200
    assert "仓库精灵" in plan["skippedWarehouse"][0]["skipReason"]

    with_dominated = mod.plan_unload(state, analysis, include_dominated=True)
    assert [c["petId"] for c in with_dominated["candidates"]] == [45, 100, 300]
    filtered = mod.plan_unload(state, analysis, pet_ids=[45])
    assert [c["petId"] for c in filtered["candidates"]] == [45]
    print("  ok  无用精灵筛选、仓库跳过、万变格单列与范围过滤")


def test_batch_preview_does_not_write():
    mod = load_unload_mod()
    cult = load_mod()
    state, analysis = _useless_state_and_analysis()
    # 用宠物 9 与假客户端槽位匹配，验证逐槽只读预览。
    state["pets"] = [{
        "id": 9, "raceId": 100, "name": "测试精灵", "bag": "pack",
        "stargod": {"slots": [_slot(0, 10), _slot(2, 67), _slot(7, 79, changeable=True, quality=5)]},
    }]
    analysis["allRecords"] = [{"petId": 9, "raceId": 100, "name": "测试精灵",
                               "status": "evolutionPredecessor", "statusReason": "测试"}]
    plan = mod.plan_unload(state, analysis)
    client = FakeStargodWearClient()
    res = mod.run_batch(client, cult, plan["candidates"], apply=False, settle_seconds=0)
    assert res["ok"] is True
    assert res["actionCount"] == 2 and res["appliedCount"] == 0 and res["failedCount"] == 0
    assert client.xt_writes == 0
    assert all(a["plan"]["feasible"] for a in res["actions"])
    print("  ok  无用精灵可卸槽只读预览不调用写接口")


def test_batch_apply_unloads_only_non_changeable_slots():
    mod = load_unload_mod()
    cult = load_mod()
    state, analysis = _useless_state_and_analysis()
    state["pets"] = [{
        "id": 9, "raceId": 100, "name": "测试精灵", "bag": "pack",
        "stargod": {"slots": [_slot(0, 10), _slot(2, 67), _slot(7, 79, changeable=True, quality=5)]},
    }]
    analysis["allRecords"] = [{"petId": 9, "raceId": 100, "name": "测试精灵",
                               "status": "duplicateInstance", "statusReason": "测试"}]
    plan = mod.plan_unload(state, analysis)
    client = FakeStargodWearClient()
    res = mod.run_batch(client, cult, plan["candidates"], apply=True, settle_seconds=0)
    assert res["ok"] is True
    assert res["appliedCount"] == 2 and res["failedCount"] == 0
    assert res["unloadedByDefine"] == {"10": 1, "67": 1}
    assert client.xt_writes == 2
    slots = {s["index"]: s for s in client.slots}
    assert slots[0]["defineId"] == 0 and slots[2]["defineId"] == 0
    assert slots[7]["defineId"] == 79
    print("  ok  批量卸下普通星神并跳过万变星神格")


def test_cli_rejects_stale_state_without_browser():
    mod = load_unload_mod()
    with tempfile.TemporaryDirectory() as tmp:
        state_path = os.path.join(tmp, "state.json")
        out_path = os.path.join(tmp, "out.json")
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump({"collectedAt": "2000-01-01T00:00:00Z", "pets": []}, fh)
        rc = mod.main(["--state", state_path, "--out", out_path,
                       "--cdp", "http://127.0.0.1:1"])
        assert rc == 2
        assert not os.path.exists(out_path)
    print("  ok  过期培养状态在连接浏览器前被拒绝")


if __name__ == "__main__":
    test_plan_selects_useless_and_unloadable_slots()
    test_batch_preview_does_not_write()
    test_batch_apply_unloads_only_non_changeable_slots()
    test_cli_rejects_stale_state_without_browser()
    print("全部通过")