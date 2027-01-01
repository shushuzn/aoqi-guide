#!/usr/bin/env python3
"""aoqi-vipdiamond-events.py 充VIP兑豪礼/组队兑钻花钻接口包装测试。"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-vipdiamond-events.py")
    spec = importlib.util.spec_from_file_location("aoqi_vipdiamond_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hzz_state(cost=276, gt=None):
    return {
        "cmd": "1008_20200302_hzz_0", "cost": cost,
        "gt": list(gt if gt is not None else [1]),
        "tgt": [1, 2, 3, 4, 5], "ex": True,
        "raw": {"r": 1, "cost": cost, "gt": list(gt if gt is not None else [1])},
    }


def cvg_state(balance=30, li0=0):
    return {
        "cmd": "1008_20251031_cvg_0", "daibi": balance, "cl": 30, "month": 1,
        "li": [li0] + [0] * 16,
        "raw": {"r": 1, "c": balance, "cl": 30, "month": 1, "li": [li0] + [0] * 16},
    }


def test_normalize_states_and_info_summary():
    mod = load_mod()
    hzz = mod.normalize_hzz_state({"r": 1, "cost": 276, "gt": [1], "tgt": [1, 2, 3, 4, 5], "ex": True})
    assert hzz["cost"] == 276
    s = mod.summarize_hzz(hzz)
    assert s["pendingTier100"] is True and s["pendingTier200"] is True
    done = mod.summarize_hzz(mod.normalize_hzz_state({"r": 1, "cost": 276, "gt": [1, 2, 3]}))
    assert done["pendingTier100"] is False and done["pendingTier200"] is False
    cvg = mod.normalize_cvg_state({"r": 1, "c": 30, "cl": 30, "month": 1, "li": [0] * 17})
    assert mod.summarize_cvg(cvg)["index0Available"] is True
    for bad in ({"__timeout": True}, {"r": 0, "cost": 1}, {"r": 1, "cost": "bad"}):
        try:
            mod.normalize_hzz_state(bad)
            raise AssertionError("非法 hzz 状态应报错")
        except RuntimeError:
            pass
    for bad in ({"__error": "x"}, {"r": 1, "c": -1, "li": []}, {"r": 1, "c": 30}):
        try:
            mod.normalize_cvg_state(bad)
            raise AssertionError("非法 cvg 状态应报错")
        except RuntimeError:
            pass


def test_hzz_personal_100_plan():
    mod = load_mod()
    probe = {
        "found": True, "id": 221, "raceId": 6984, "name": "[灵初]殛灭战神·雷",
        "level": 120, "power": 22228,
        "slots": [{"starLevel": 1, "stageLevel": 2, "maxStarLevel": 8,
                   "isStarLevelMax": False, "isStageLevelMax": False}],
    }
    plan = mod.plan_hzz_personal(hzz_state(), 100, pet_id=221, pet_probe=probe)
    assert plan["allowed"] is True
    assert plan["payload"] == {"index": 2, "ch": 0, "pi": 221}
    assert "源兽神觉升至满星" in plan["guardChoice"] and "雷" in plan["guardChoice"]

    excluded = dict(probe, raceId=7795)
    assert mod.plan_hzz_personal(hzz_state(), 100, pet_id=221, pet_probe=excluded)["allowed"] is False
    maxed = dict(probe, slots=[dict(probe["slots"][0], isStarLevelMax=True)])
    assert mod.plan_hzz_personal(hzz_state(), 100, pet_id=221, pet_probe=maxed)["allowed"] is False
    claimed = mod.plan_hzz_personal(hzz_state(gt=[1, 2]), 100, pet_id=221, pet_probe=probe)
    assert claimed["allowed"] is False and "已领取" in claimed["blockedReasons"][0]
    assert mod.plan_hzz_personal(hzz_state(cost=99), 100, pet_id=221, pet_probe=probe)["allowed"] is False
    assert mod.plan_hzz_personal(hzz_state(), 100)["allowed"] is False


def test_hzz_personal_200_plan_and_bag_capacity():
    mod = load_mod()
    plan = mod.plan_hzz_personal(hzz_state(), 200, choice_race=5763, pets=[], bag_count=83)
    assert plan["allowed"] is True
    assert plan["payload"] == {"index": 3, "ch": 1}
    assert "祈月王者·诺雅" in plan["guardChoice"]
    no = mod.plan_hzz_personal(hzz_state(), 200, choice_race=5669, pets=[], bag_count=83)
    assert no["payload"] == {"index": 3, "ch": 0}
    assert mod.plan_hzz_personal(hzz_state(), 200, choice_race=5763, pets=[], bag_count=84)["allowed"] is False
    owned = mod.plan_hzz_personal(hzz_state(), 200, choice_race=5763,
                                  pets=[{"raceId": 5763, "bag": "vip"}], bag_count=83)
    assert owned["allowed"] is False and "已拥有" in owned["blockedReasons"][0]
    assert mod.plan_hzz_personal(hzz_state(), 200, choice_race=0, pets=[], bag_count=83)["allowed"] is False
    assert mod.plan_hzz_personal(hzz_state(gt=[1, 3]), 200, choice_race=5763,
                                 pets=[], bag_count=83)["allowed"] is False


def test_cvg_exchange_plan():
    mod = load_mod()
    probe = {"found": True, "id": 185, "raceId": 6496, "name": "[灵初]追梦引航·王者",
             "level": 120, "power": 29081, "comboReach": False}
    plan = mod.plan_cvg_exchange(cvg_state(), pet_id=185, pet_probe=probe)
    assert plan["allowed"] is True
    assert plan["payload"] == {"id": 0, "ch": 0, "pi": 185, "bi": 0}
    assert "指定精灵金钻极品" in plan["guardChoice"] and "追梦引航·王者" in plan["guardChoice"]
    reached = dict(probe, comboReach=True)
    assert mod.plan_cvg_exchange(cvg_state(), pet_id=185, pet_probe=reached)["allowed"] is False
    unknown = dict(probe, comboReach=None)
    assert mod.plan_cvg_exchange(cvg_state(), pet_id=185, pet_probe=unknown)["allowed"] is False
    assert mod.plan_cvg_exchange(cvg_state(balance=29), pet_id=185, pet_probe=probe)["allowed"] is False
    assert mod.plan_cvg_exchange(cvg_state(li0=1), pet_id=185, pet_probe=probe)["allowed"] is False
    assert mod.plan_cvg_exchange(cvg_state(), pet_id=0, pet_probe=None)["allowed"] is False


def test_js_syntax_and_cli_gates():
    mod = load_mod()
    if shutil.which("node"):
        with tempfile.TemporaryDirectory() as tmp:
            for name, js in (
                ("cmd.js", mod.build_cmd_js("1008_20251031_cvg_1", {"id": 0, "ch": 0, "pi": 185}, 1000, with_ci=True)),
                ("probe.js", mod.build_pet_probe_js(185, 1000)),
            ):
                path = os.path.join(tmp, name)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(js)
                proc = subprocess.run(["node", "--check", path], capture_output=True, text=True)
                assert proc.returncode == 0, proc.stderr or proc.stdout
    assert mod.parse_args(["--op", "info"]).op == "info"
    assert mod.main(["--op", "hzz-personal", "--tier", "100", "--apply"]) == 2
    assert mod.main(["--op", "hzz-personal", "--tier", "100", "--apply", "--user-said", "确认"]) == 2
    assert mod.main(["--op", "hzz-personal", "--apply", "--user-said", "确认"]) == 2


if __name__ == "__main__":
    test_normalize_states_and_info_summary()
    test_hzz_personal_100_plan()
    test_hzz_personal_200_plan_and_bag_capacity()
    test_cvg_exchange_plan()
    test_js_syntax_and_cli_gates()
    print("aoqi-vipdiamond-events tests passed")
