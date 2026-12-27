#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-evo.py 精灵进化 1022_1 接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-pet-evo.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_evo_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sample_entry():
    return {
        "raceId": 6547,
        "name": "[灵初]千金铸运·金玉",
        "requiredRaces": [5257],
        "requiredNames": ["[神运]神愿千金·金玉"],
        "cmdEvoId": 701,
    }


def sample_pets():
    return [
        {"id": 27, "raceId": 5257, "name": "[神运]神愿千金·金玉", "level": 8, "bag": "vip"},
        {"id": 246, "raceId": 6575, "name": "诸葛亮", "level": 120, "bag": "pack"},
    ]


def test_constants_and_config():
    mod = load_mod()
    assert mod.CMD_EVO == "1022_1"
    cfg = mod.load_evo_config(os.path.join(ROOT, "docs", "data", "pet-evo-config.json"))
    assert "6547" in cfg or 6547 in cfg
    entry = cfg.get("6547") or cfg.get(6547)
    assert entry and entry.get("cmdEvoId") == 701
    assert 5257 in [int(x) for x in entry.get("requiredRaces") or []]


def test_plan_evolve_auto_and_explicit():
    mod = load_mod()
    plan = mod.plan_evolve(sample_entry(), sample_pets(), 6547, None)
    assert plan["pi"] == 27 and plan["predRace"] == 5257
    assert plan["evi"] == 701 and plan["targetRace"] == 6547
    assert plan["needsMoveToBag"] is True
    assert plan["targetCountBefore"] == 0 and plan["predCountBefore"] == 1
    try:
        mod.plan_evolve(sample_entry(), sample_pets(), 6547, 999)
        raise AssertionError("不存在的实例应报错")
    except mod.EvoError as e:
        assert "未找到精灵实例" in str(e)
    try:
        mod.plan_evolve(sample_entry(), sample_pets(), 6547, None, evi=999)
        raise AssertionError("evi 与官方不一致应报错")
    except mod.EvoError as e:
        assert "cmdEvoId" in str(e)
    bad = sample_entry()
    bad["requiredRaces"] = []
    try:
        mod.plan_evolve(bad, sample_pets(), 6547, 27)
        raise AssertionError("缺少 requiredRaces 应报错")
    except mod.EvoError as e:
        assert "requiredRaces" in str(e)


def test_build_apply_js():
    mod = load_mod()
    plan = mod.plan_evolve(sample_entry(), sample_pets(), 6547, 27)
    js = mod.build_apply_js(plan, 5000)
    assert "1022_1" in js and "sendPet2Package" in js and "PACK_SEQUENCE_UPDATE" in js
    assert '"pi":27' in js and '"ri":6547' in js and '"evi":701' in js
    assert '"waitMs":5000' in js and "ch: 1" in js


def test_verify_after_same_instance_and_new_instance():
    mod = load_mod()
    plan = mod.plan_evolve(sample_entry(), sample_pets(), 6547, 27)
    ok, errs = mod.verify_after(plan, {}, [{"id": 27, "raceId": 6547}])
    assert ok and not errs
    ok2, errs2 = mod.verify_after(
        plan, {},
        [{"id": 261, "raceId": 6547}],
    )
    assert ok2 and not errs2
    ok3, errs3 = mod.verify_after(plan, {}, [{"id": 27, "raceId": 5257}])
    assert not ok3 and any("目标精灵" in x for x in errs3)


def test_cli_requires_user_said_with_apply():
    mod = load_mod()
    args = mod.parse_args(["--ri", "6547", "--apply"])
    assert args.ri == 6547 and args.apply is True and args.user_said is None
    try:
        mod.main(["--ri", "6547", "--apply", "--out", os.devnull])
        raise AssertionError("--apply 缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)


def main():
    test_constants_and_config()
    test_plan_evolve_auto_and_explicit()
    test_build_apply_js()
    test_verify_after_same_instance_and_new_instance()
    test_cli_requires_user_said_with_apply()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()