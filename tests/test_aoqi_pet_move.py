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


def test_wrapper_calls_main_entrypoint():
    wrapper = open(os.path.join(SCRIPTS, "aoqi-pet-move.py"), encoding="utf-8").read()
    assert "from aoqi.pet_move import main" in wrapper
    assert 'if __name__ == "__main__":' in wrapper and "raise SystemExit(main())" in wrapper


def test_build_move_js():
    mod = load_mod()
    js = mod.build_move_js(261, 6000)
    assert "sendPet2Package" in js and "PACK_SEQUENCE_UPDATE" in js
    assert "const pi = Number(cfg.pi);" in js
    assert '"pi":261' in js and '"waitMs":6000' in js
    assert "PK_PET !== 0" in js
    assert "getPackCapacity()" in js and "backpack_full" not in js
    assert "背包空间已满" in js and "pack_full" in js and "--direction storage" in js


def test_build_move_js_storage():
    mod = load_mod()
    js = mod.build_move_js(237, 5000, "storage")
    assert "sendPet2Storage" in js and "sendPet2Package" in js
    assert '"dir":"storage"' in js and '"pi":237' in js
    assert "放回仓库失败" in js and "already_in_storage" in js


def test_verify_after():
    mod = load_mod()
    plan = {"petId": 261}
    ok, errs = mod.verify_after(plan, {"after": {"pack": [{"id": 261}], "warehouse": []}})
    assert ok and not errs
    ok2, errs2 = mod.verify_after(plan, {"after": {"pack": [], "warehouse": [{"id": 261}]}})
    assert not ok2 and any("未找到实例 261" in x for x in errs2) and any("仓库仍存在" in x for x in errs2)
    ok3, errs3 = mod.verify_after(plan, {"after": None})
    assert not ok3 and len(errs3) == 1
    storage_plan = {"petId": 261, "direction": "storage"}
    ok4, errs4 = mod.verify_after(storage_plan, {"after": {"pack": [], "warehouse": [{"id": 261}]}})
    assert ok4 and not errs4
    ok5, errs5 = mod.verify_after(storage_plan, {"after": {"pack": [{"id": 261}], "warehouse": []}})
    assert not ok5 and any("回读仓库未找到实例 261" in x for x in errs5) and any("回读背包仍存在实例 261" in x for x in errs5)


def test_cli_requires_user_said_with_apply():
    mod = load_mod()
    args = mod.parse_args(["--pet-id", "261", "--apply"])
    assert args.pet_id == 261 and args.apply is True and args.user_said is None
    try:
        mod.main(["--pet-id", "261", "--apply", "--out", os.devnull])
        raise AssertionError("--apply 缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)


def test_apply_move_result_timeout_and_readback():
    mod = load_mod()
    plan = {"petId": 261}
    confirmed_ar = {
        "ok": False,
        "errors": ["取回背包失败: PACK_SEQUENCE_UPDATE timeout"],
        "after": {"pack": [{"id": 261}], "warehouse": []},
    }
    confirmed = {
        "plan": plan,
        "response": {"ok": False, "response": {"ok": False, "error": "PACK_SEQUENCE_UPDATE timeout"},
                     "errors": ["取回背包失败: PACK_SEQUENCE_UPDATE timeout"]},
        "errors": [],
    }
    mod.apply_move_result(confirmed, confirmed_ar)
    assert confirmed["ok"] is True and confirmed["applied"] is True
    assert confirmed["writeAttempted"] == 1 and confirmed["writeOk"] == 0
    assert confirmed["ambiguousWrite"] == 1 and confirmed["ambiguousConfirmedWrite"] == 1
    assert confirmed["ambiguousPendingWrite"] == 0
    assert confirmed["verifiedByReadback"] is True
    assert confirmed["warnings"] and confirmed["verify"]["verified"] is True

    failed_ar = {
        "ok": False,
        "errors": ["取回背包失败: PACK_SEQUENCE_UPDATE timeout",
                   "回读仓库失败: viewAllPetInWarehouse timeout"],
        "after": {"pack": [], "warehouse": [{"id": 261}]},
    }
    failed = {
        "plan": plan,
        "response": {"ok": False, "response": {"ok": False, "error": "PACK_SEQUENCE_UPDATE timeout"},
                     "errors": ["取回背包失败: PACK_SEQUENCE_UPDATE timeout"]},
        "errors": [],
    }
    mod.apply_move_result(failed, failed_ar)
    assert failed["ok"] is False and failed["ambiguousWrite"] == 1
    assert failed["ambiguousConfirmedWrite"] == 0 and failed["ambiguousPendingWrite"] == 1
    assert failed["verifiedByReadback"] is False
    assert any("写后回读未确认成功" in e for e in failed["errors"])
    assert any("回读仓库失败" in e for e in failed["errors"])

    ok_ar = {"ok": True, "errors": [], "after": {"pack": [{"id": 261}], "warehouse": []}}
    ok_res = {
        "plan": plan,
        "response": {"ok": True, "response": {"ok": True}, "errors": []},
        "errors": [],
    }
    mod.apply_move_result(ok_res, ok_ar)
    assert ok_res["ok"] is True and ok_res["writeOk"] == 1 and ok_res["ambiguousWrite"] == 0
    assert ok_res["ambiguousConfirmedWrite"] == 0 and ok_res["ambiguousPendingWrite"] == 0
    assert ok_res["warnings"] == []
    print("  ok  取回背包写超时按回读确认成功，未确认保留读错误，正常回包写统计")


def test_apply_move_result_definite_fail():
    mod = load_mod()
    result = {
        "plan": {"petId": 261},
        "response": {"ok": False, "response": {"ok": False, "skipped": "pack_full", "error": "背包已满"},
                     "errors": ["背包空间已满，未发送取回请求；请先手动放回一只背包精灵"]},
        "errors": [],
    }
    mod.apply_move_result(result, {"ok": False, "errors": ["背包空间已满，未发送取回请求；请先手动放回一只背包精灵"],
                                   "after": {"pack": [], "warehouse": [{"id": 261}]}})
    assert result["ok"] is False and result["ambiguousWrite"] == 1
    assert result["ambiguousConfirmedWrite"] == 0 and result["ambiguousPendingWrite"] == 1
    assert result["verifiedByReadback"] is False
    assert any("背包空间已满" in e for e in result["errors"])
    print("  ok  取回背包跳过（满包）未回读确认保持失败并保留原因")


def test_apply_move_result_storage_timeout_readback():
    mod = load_mod()
    plan = {"petId": 261, "direction": "storage"}
    ar = {
        "ok": False,
        "errors": ["放回仓库失败: PACK_SEQUENCE_UPDATE timeout"],
        "after": {"pack": [], "warehouse": [{"id": 261}]},
    }
    result = {
        "plan": plan,
        "response": {"ok": False, "response": {"ok": False, "error": "PACK_SEQUENCE_UPDATE timeout"},
                     "errors": ["放回仓库失败: PACK_SEQUENCE_UPDATE timeout"]},
        "errors": [],
    }
    mod.apply_move_result(result, ar)
    assert result["ok"] is True and result["applied"] is True
    assert result["ambiguousConfirmedWrite"] == 1 and result["verifiedByReadback"] is True
    assert result["verify"]["verified"] is True
    print("  ok  放回仓库写超时按仓库回读确认成功")


def main():
    test_build_move_js()
    test_build_move_js_storage()
    test_verify_after()
    test_cli_requires_user_said_with_apply()
    test_apply_move_result_timeout_and_readback()
    test_apply_move_result_definite_fail()
    test_apply_move_result_storage_timeout_readback()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
