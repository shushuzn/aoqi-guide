#!/usr/bin/env python3
"""aoqi-service-content.py 离线回归测试：`python3 tests/test_aoqi_service_content.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-service-content.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_service_content_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_catalog_list_describe_and_reference_scan():
    mod = load_mod()
    catalog = mod.load_catalog()
    assert len(catalog["services"]) >= 99
    rows = mod.list_services(catalog, unreferenced=True)
    names = {x["service"] for x in rows}
    assert "PlantService" in names and "RideService" in names and "RentPetService" in names
    assert "PackService" in names or "OpenablePackageService" in names
    assert all(not x["referencedInScripts"] for x in rows)
    plant = mod.describe_service(catalog, "PlantService", "getMyFarmInfo")
    assert plant["params"] == [] and plant["readOnlyByPrefix"]
    ride = mod.describe_service(catalog, "RideService")
    assert "ride" in ride["methods"] and "getUserAllPetCardInfos" in ride["methods"]
    pack = mod.describe_service(catalog, "PackService", "useMaterial")
    assert pack["maxParams"] == 3 and not pack["readOnlyByPrefix"]
    print("  ok  接口目录读取、未引用服务筛选与服务/方法描述")


def test_full_policy_coverage():
    mod = load_mod()
    catalog = mod.load_catalog()
    policy = mod.load_policy()
    coverage = mod.validate_policy_coverage(catalog, policy)
    assert coverage["ok"] and not coverage["errors"]
    assert coverage["catalogServices"] == coverage["policyServices"] == 99
    assert coverage["catalogMethods"] == coverage["policyMethods"] == 1909
    assert coverage["uncovered"] == [] and coverage["unknown"] == [] and coverage["duplicated"] == []
    rows = mod.list_services(catalog, policy=policy)
    assert len(rows) == 99 and all(x["policyCovered"] for x in rows)
    assert all(sum(x["policyCounts"].values()) == x["methodCount"] for x in rows)
    referenced = {x["service"] for x in rows if x["referencedInScripts"]}
    assert len(referenced) == 29 and "ActivityService" in referenced, sorted(referenced)
    year = mod.describe_service(catalog, "YearPay", "showMainPanel", policy=policy)
    assert year["policy"] == "blocked" and year["servicePolicy"] == "blocked_write"
    year_read = mod.describe_service(catalog, "YearPay", "isYearPayUser", policy=policy)
    assert year_read["policy"] == "read"
    assert mod.policy_block_reason("YearPay", "showMainPanel", policy=policy)
    assert mod.policy_block_reason("YearPay", "isYearPayUser", policy=policy) is None
    assert mod.policy_block_reason("PlantService", "harvestPlant", policy=policy) is None
    print("  ok  99 服务/1909 方法显式策略全覆盖与目录逐方法一致性")


def test_arg_validation_and_policy_blocks():
    mod = load_mod()
    catalog = mod.load_catalog()
    spec = catalog["services"]["RideService"]["methods"]["getRidePetCardInfoByOwnId"]
    assert mod.validate_call_args(spec, [123], service="RideService", method="getRidePetCardInfoByOwnId") == [123]
    for bad in ([], [1, 2], "x"):
        try:
            mod.validate_call_args(spec, bad, service="RideService", method="getRidePetCardInfoByOwnId")
            raise AssertionError(f"非法参数应拒绝：{bad}")
        except mod.CatalogError:
            pass
    assert mod.is_read_method("getMyFarmInfo") and not mod.is_read_method("harvestPlant")
    assert mod.policy_block_reason("YearPay", "isYearPayUser")
    assert mod.policy_block_reason("WebChargeService", "chargeDiamond")
    assert mod.policy_block_reason("TitleService", "changeNickname")
    assert mod.policy_block_reason("OtherService", "buySomething")
    assert mod.policy_block_reason("PlantService", "harvestPlant") is None
    print("  ok  方法参数个数校验、只读判定与高风险写策略阻断")


def test_js_generation_and_readback_verdict():
    mod = load_mod()
    read_js = mod.build_call_js("RideService", "getUserAllPetCardInfosRideable", [], await_callback=False,
                                verify_method=None, verify_args=[], wait_ms=8000)
    assert "getService" in read_js and "getUserAllPetCardInfosRideable" in read_js
    write_js = mod.build_call_js("PlantService", "harvestPlant", [7], await_callback=True,
                                 verify_method="getMyFarmInfo", verify_args=[], wait_ms=9000)
    assert "harvestPlant" in write_js and "getMyFarmInfo" in write_js
    assert "out.before" in write_js and "out.after" in write_js and "callback timeout" in write_js
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory() as td:
            for name, js in (("read.js", read_js), ("write.js", write_js)):
                path = os.path.join(td, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(js)
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
                assert proc.returncode == 0, f"{name} 语法错误：{proc.stderr}"
    ok = mod.verify_write_call({"n": 1}, {"n": 2})
    assert ok["verifiedByReadback"] and ok["stateChanged"]
    same = mod.verify_write_call({"n": 1}, {"n": 1})
    assert not same["verifiedByReadback"] and "未变化" in same["warning"]
    print("  ok  读写调用 JS 语法、回调超时保护与写后回读判定")


def test_cli_gates_and_repo_out():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "list.json")
        assert mod.main(["--op", "list", "--unreferenced", "--out", out]) == 0
        data = json.load(open(out, encoding="utf-8"))
        assert data["ok"] and data["count"] >= 10
        assert data["coverage"]["ok"] and data["coverage"]["catalogMethods"] == 1909
        assert data["coverage"]["policyMethods"] == 1909 and data["coverage"]["uncovered"] == []
        assert data["policySchema"] == "aoqi-aqlib-service-policies/1"
        assert all(x["servicePolicy"] and x["policyCovered"] for x in data["services"])
        desc_out = os.path.join(td, "desc.json")
        assert mod.main(["--op", "describe", "--service", "PlantService", "--method", "getMyFarmInfo",
                         "--out", desc_out]) == 0
        desc = json.load(open(desc_out, encoding="utf-8"))
        assert desc["service"] == "PlantService" and desc["maxParams"] == 0
        bad_out = os.path.join(td, "bad.json")
        try:
            mod.main(["--op", "call", "--service", "RideService", "--method", "getRidePetCardInfoByOwnId",
                      "--args", "[]", "--out", bad_out])
            raise AssertionError("参数个数不足应拒绝")
        except SystemExit as exc:
            assert "参数个数" in str(exc)
        try:
            mod.main(["--op", "call", "--service", "PlantService", "--method", "harvestPlant",
                      "--args", "[7]", "--out", bad_out])
            raise AssertionError("写方法缺 --apply 应拒绝")
        except SystemExit as exc:
            assert "--apply" in str(exc)
        try:
            mod.main(["--op", "call", "--service", "PlantService", "--method", "harvestPlant",
                      "--args", "[7]", "--apply", "--user-said", "确认", "--out", bad_out])
            raise AssertionError("写方法缺 --task/--verify-method 应拒绝")
        except SystemExit as exc:
            assert "--task" in str(exc) or "契约" in str(exc)
        try:
            mod.main(["--op", "call", "--service", "YearPay", "--method", "showMainPanel",
                      "--apply", "--user-said", "确认", "--task", "/tmp/no-such-task.json", "--out", bad_out])
            raise AssertionError("受保护服务写调用应被策略阻断")
        except SystemExit as exc:
            assert "策略" in str(exc) or "禁止" in str(exc)
        banned = os.path.join(ROOT, "aoqi-service-content-test.json")
        try:
            mod.main(["--op", "list", "--out", banned])
            raise AssertionError("仓库内输出应被拒绝")
        except SystemExit as exc:
            assert "仓库外" in str(exc)
        finally:
            if os.path.exists(banned):
                os.remove(banned)
    print("  ok  CLI 未引用列表、参数/写门禁、策略阻断与仓库外输出")


def main():
    test_catalog_list_describe_and_reference_scan()
    test_full_policy_coverage()
    test_arg_validation_and_policy_blocks()
    test_js_generation_and_readback_verdict()
    test_cli_gates_and_repo_out()
    print("aoqi-service-content 测试通过")


if __name__ == "__main__":
    main()
