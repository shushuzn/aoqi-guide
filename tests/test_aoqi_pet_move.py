#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-move.py 仓库精灵取回背包接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-pet-move.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_move_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_move_js():
    mod = load_mod()
    js = mod.build_move_js(261, 6000)
    assert "sendPet2Package" in js and "PACK_SEQUENCE_UPDATE" in js
    assert "const pi = Number(cfg.pi);" in js
    assert '"pi":261' in js and '"waitMs":6000' in js
    assert "PK_PET !== 0" in js
    assert "getPackCapacity()" in js and "backpack_full" not in js
    assert "背包空间已满" in js and "pack_full" in js


def test_verify_after():
    mod = load_mod()
    plan = {"petId": 261}
    ok, errs = mod.verify_after(plan, {"after": {"pack": [{"id": 261}], "warehouse": []}})
    assert ok and not errs
    ok2, errs2 = mod.verify_after(plan, {"after": {"pack": [], "warehouse": [{"id": 261}]}})
    assert not ok2 and any("未找到实例 261" in x for x in errs2) and any("仓库仍存在" in x for x in errs2)
    ok3, errs3 = mod.verify_after(plan, {"after": None})
    assert not ok3 and len(errs3) == 1


def test_cli_requires_user_said_with_apply():
    mod = load_mod()
    args = mod.parse_args(["--pet-id", "261", "--apply"])
    assert args.pet_id == 261 and args.apply is True and args.user_said is None
    try:
        mod.main(["--pet-id", "261", "--apply", "--out", os.devnull])
        raise AssertionError("--apply 缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)


def main():
    test_build_move_js()
    test_verify_after()
    test_cli_requires_user_said_with_apply()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
