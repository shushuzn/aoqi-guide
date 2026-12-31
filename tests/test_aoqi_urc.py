#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-urc.py 离线回归：活跃福利签到状态、SSS 自选计划与门禁、写请求载荷与回读判定。"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-urc.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_urc_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def make_raw(*, login_day=7, claimed=None):
    claimed = set(claimed or [])
    raw = {"r": 1, "ld": login_day, "hl": 1}
    for idx in [0, 1, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22]:
        raw[f"b{idx}"] = {"oo": idx in claimed}
    return raw


def make_pets(*race_ids, bag="pack"):
    return [
        {"id": i + 1, "raceId": rid, "name": f"pet-{rid}", "level": 120, "bag": bag}
        for i, rid in enumerate(race_ids)
    ]


def test_normalize_and_summary():
    mod = load_mod()
    state = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6]))
    assert state["loginDay"] == 7 and state["claimedCount"] == 6
    assert [d["day"] for d in state["claimableDays"]] == [7]
    summary = mod.summarize_state(state)
    assert summary["choiceDays"][0]["day"] == 2 and summary["choiceDays"][0]["claimed"] is True
    assert summary["choiceDays"][1]["day"] == 7 and summary["choiceDays"][1]["claimable"] is True
    for bad, needle in [({"r": 0}, "server r"), ({"r": 1}, "ld"), ({"__timeout": True}, "超时")]:
        try:
            mod.normalize_state(bad)
        except RuntimeError as exc:
            assert needle in str(exc)
        else:
            raise AssertionError(f"应拒绝畸形状态：{bad}")


def test_select_plan_payload_and_guards():
    mod = load_mod()
    state = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6]))
    pets = make_pets(6531, 6641, 6711, 6506)
    plan = mod.make_select_plan(
        state, day=7, option=9, race=6847, choice="炎统焚寂·次元龙", pets=pets,
    )
    assert plan["allowed"] is True and plan["blockedReasons"] == []
    target = plan["target"]
    assert target["day"] == 7 and target["serverIndex"] == 7 and target["option"] == 9
    assert target["selectKind"] == "PetOpen" and target["raceId"] == 6847
    assert target["guardChoice"] == "炎统焚寂·次元龙"
    assert target["request"] == {
        "cmd": "1019_1", "payload": {"ai": 5606, "bi": 7, "ch": 9}, "withCi": True,
    }
    assert target["petChoice"]["directNew"] is True and target["petChoice"]["ch"] == 0
    assert target["petChoice"]["pi"] == -1 and target["acquire"]["evoType"] == 3

    mismatched = mod.make_select_plan(state, day=7, option=8, race=6847, pets=pets)
    assert mismatched["allowed"] is False and any("不一致" in x for x in mismatched["blockedReasons"])
    owned = mod.make_select_plan(state, day=7, option=0, race=6531, pets=pets)
    assert owned["allowed"] is False and any("已拥有" in x for x in owned["blockedReasons"])
    material = mod.make_select_plan(state, day=7, option=15, choice="微灵星元*20000", pets=pets)
    assert material["allowed"] is True and material["target"]["selectKind"] == "Material"
    assert material["target"]["request"]["payload"] == {"ai": 5606, "bi": 7, "ch": 15}

    claimed = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6, 7]))
    blocked_claimed = mod.make_select_plan(claimed, day=7, option=9, pets=pets)
    assert blocked_claimed["allowed"] is False and any("已领取" in x for x in blocked_claimed["blockedReasons"])
    locked = mod.make_select_plan(mod.normalize_state(make_raw(login_day=6)), day=7, option=9, pets=pets)
    assert locked["allowed"] is False and any("尚未解锁" in x for x in locked["blockedReasons"])
    fixed_state = mod.normalize_state(make_raw(login_day=9, claimed=[0, 1, 3, 4, 5, 6, 7]))
    fixed = mod.make_select_plan(fixed_state, day=8, option=9, pets=pets)
    assert fixed["allowed"] is False and any("仅支持" in x for x in fixed["blockedReasons"])
    no_owned = mod.make_select_plan(state, day=7, option=9, pets=None, owned_available=False)
    assert no_owned["allowed"] is False and any("拥有精灵缓存不可用" in x for x in no_owned["blockedReasons"])


def test_js_templates_and_verification():
    mod = load_mod()
    info_js = mod.build_info_js(5000)
    assert "1019_0" in info_js and '"ai":5606' in info_js and "sendXtMessage" in info_js
    write_js = mod.build_xt_js("1019_1", {"ai": 5606, "bi": 7, "ch": 9}, 5000, True)
    assert "1019_1" in write_js and '"bi":7' in write_js and '"ch":9' in write_js
    assert "getNewChangeSetId" in write_js
    state = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6]))
    ok, err = mod.verify_claim_state(state, {"day": 7})
    assert ok is False and "未领取" in err
    state2 = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6, 7]))
    assert mod.verify_claim_state(state2, {"day": 7}) == (True, None)


def test_apply_select_orchestration():
    mod = load_mod()
    state_before = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6]))
    state_after = mod.normalize_state(make_raw(claimed=[0, 1, 3, 4, 5, 6, 7]))
    live_pets = make_pets(6531, 6641, 6711, 6506)
    after_pets = live_pets + [{"id": 99, "raceId": 6847, "name": "[灵初]炎统焚寂·次元龙", "level": 1, "bag": "pack"}]
    calls = {"guard": [], "evo": [], "refresh": []}

    class FakeClient:
        def eval(self, js):
            if "1019_1" in js:
                calls.setdefault("scripts", []).append(js)
                return {"r": 1}
            raise AssertionError("不应执行其他 JS")

    class FakePreclaim:
        @staticmethod
        def snapshot_pets(snapshot):
            return snapshot["pets"]

        @staticmethod
        def refresh_owned_from_snapshot(snapshot, out_path=None, source=""):
            calls["refresh"].append(source)
            return {"ok": True, "added": ["[灵初]炎统焚寂·次元龙"]}

    real_acquire = mod.load_pet_acquire_module()

    class FakeAcquire:
        resolve_pet_acquisition = staticmethod(real_acquire.resolve_pet_acquisition)

        @staticmethod
        def apply_pet_acquisition(row, client, wait_ms, throttle_ms):
            calls["evo"].append(row["petChoice"])
            return {
                "ok": True, "writeAttempted": 1, "writeOk": 1, "ambiguousWrite": 0,
                "ambiguousConfirmedWrite": 0, "errors": [], "evolution": {
                    "resp": {"r": 1}, "afterPets": after_pets, "targetFound": True,
                },
            }

    current = {"state": state_before}

    def read_state():
        return current["state"]

    def fake_guard(path, choice):
        calls["guard"].append(choice)
        return "ok"

    orig = (mod.load_preclaim_module, mod.load_pet_acquire_module,
            mod.read_live_owned_snapshot, mod.guard_select_step)
    try:
        mod.load_preclaim_module = lambda: FakePreclaim
        mod.load_pet_acquire_module = lambda: FakeAcquire
        mod.read_live_owned_snapshot = lambda *a, **k: (live_pets, {"ok": True})
        mod.guard_select_step = fake_guard
        result = {
            "schema": "aoqi-urc/1", "op": "select", "readOnly": False, "applied": False,
            "plan": None, "writes": [], "verified": None, "writeAttempted": 0, "writeOk": 0,
            "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0, "verifiedByReadback": False,
            "warnings": [], "summary": {}, "errors": [], "ok": True,
        }
        args = argparse.Namespace(
            select_day=7, select_option=9, select_race=6847, select_choice="炎统焚寂·次元龙",
            select_task="/tmp/fake-select-task.json", owned_cache="/tmp/owned.json",
            wait_ms=1000, throttle_ms=0,
        )
        # 首次读状态为未领取；1019_1 成功后切到已领取状态
        def fake_eval_then_switch(js):
            resp = FakeClient().eval(js)
            current["state"] = state_after
            return resp
        client = types.SimpleNamespace(eval=fake_eval_then_switch)
        mod.apply_select(result, args, client, read_state)
        mod.WRITE_UTILS.finalize_write_result(result)
        assert result["ok"] is True and result["verified"] is True and result["applied"] is True
        assert result["summary"]["applied"]["raceId"] == 6847
        assert calls["guard"] == ["炎统焚寂·次元龙"]
        assert calls["evo"] and calls["evo"][0]["kind"] == "PetOpen"
        assert calls["refresh"] == ["aoqi-urc select after"]
        assert result["writeAttempted"] == 2 and result["writeOk"] == 2
        assert [w["kind"] for w in result["writes"]] == ["selectClaim", "petOpen"]

        # 写后回读仍为未领：判失败且不发送 1022_1
        calls["evo"].clear()
        current["state"] = state_before
        result2 = {k: ([] if isinstance(v, list) else v) for k, v in result.items()}
        result2.update({
            "writes": [], "errors": [], "warnings": [], "summary": {}, "ok": True,
            "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
            "ambiguousConfirmedWrite": 0, "applied": False, "verified": None,
        })
        def eval_fail(js):
            return {"r": 1}
        mod.apply_select(result2, args, types.SimpleNamespace(eval=eval_fail), read_state)
        assert result2["ok"] is False and not calls["evo"]
        assert any("回读校验失败" in x for x in result2["errors"])
    finally:
        (mod.load_preclaim_module, mod.load_pet_acquire_module,
         mod.read_live_owned_snapshot, mod.guard_select_step) = orig


def test_cli_offline_readonly_and_gates():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        owned_path = os.path.join(td, "owned.json")
        out_path = os.path.join(td, "out.json")
        json.dump(make_raw(claimed=[0, 1, 3, 4, 5, 6]), open(state_path, "w", encoding="utf-8"))
        json.dump({"pets": make_pets(6531, 6641, 6711, 6506)}, open(owned_path, "w", encoding="utf-8"))

        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["readOnly"] is True and data["writeAttempted"] == 0
        assert data["summary"]["claimableDays"][0]["day"] == 7

        r2 = run_cli(["--op", "select", "--select-day", "7", "--select-race", "6847",
                      "--select-option", "9", "--select-choice", "炎统焚寂·次元龙",
                      "--offline", "--state-file", state_path, "--owned-cache", owned_path,
                      "--out", out_path])
        assert r2.returncode == 0, (r2.stdout, r2.stderr)
        d2 = json.load(open(out_path, encoding="utf-8"))
        assert d2["plan"]["allowed"] is True and d2["plan"]["target"]["raceId"] == 6847
        assert d2["summary"]["wouldWrite"] is True

        r3 = run_cli(["--op", "select", "--select-day", "7", "--select-option", "0",
                      "--select-choice", "溯游忆梦·弥梦离", "--offline", "--state-file", state_path,
                      "--owned-cache", owned_path, "--out", out_path])
        assert r3.returncode == 0
        d3 = json.load(open(out_path, encoding="utf-8"))
        assert d3["blocked"] is True and any("已拥有" in x for x in d3["plan"]["blockedReasons"])

        r4 = run_cli(["--op", "select", "--select-day", "7", "--select-option", "9",
                      "--select-choice", "炎统焚寂·次元龙", "--apply", "--user-said", "领取",
                      "--select-task", state_path, "--offline", "--state-file", state_path,
                      "--owned-cache", owned_path, "--out", out_path])
        assert r4.returncode == 2 and "离线模式" in r4.stderr
        r5 = run_cli(["--op", "select", "--select-day", "7", "--select-option", "9",
                      "--select-choice", "炎统焚寂·次元龙", "--apply", "--user-said", "领取",
                      "--out", out_path])
        assert r5.returncode == 2 and "select-task" in r5.stderr
        assert mod.TAB1_REWARDS[6]["day"] == 7 and mod.TAB1_REWARDS[6]["index"] == 7


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-urc 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
