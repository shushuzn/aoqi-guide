#!/usr/bin/env python3
"""aoqi-activity-extended.py 离线回归测试：`python3 tests/test_aoqi_activity_extended.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-activity-extended.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_activity_extended_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_manifest_coverage_and_protocols():
    mod = load_mod()
    manifest = mod.load_manifest()
    keys = {x["key"] for x in manifest["activities"]}
    assert len(keys) == 35
    assert manifest["byKey"]["seasonpass"]["actId"] == 5846
    np = manifest["byKey"]["novemberpass"]
    assert np["bucket"] == "allscene" and np["title"] == "1月通行证"
    assert np["readCmd"] == "1008_20230928_txz_1" and np["readPayload"] == {}
    assert np["operations"][0]["cmd"] == "1019_4" and np["operations"][0]["ci"] is True
    assert np["operations"][0]["base"] == {"ai": 5983, "name": "oneKeyGet"}
    assert np["operations"][1]["cmd"] == "1019_1"
    assert np["operations"][1]["params"][0] == {"name": "bi", "type": "int", "min": 0, "max": 49}
    sp = manifest["byKey"]["seasonpass"]
    assert sp["readCmd"] == "1019_0" and sp["readPayload"] == {"ai": 5846}
    assert sp["operations"][0]["cmd"] == "1019_4" and sp["operations"][0]["ci"] is True
    assert manifest["byKey"]["perfecttulusigainfree"]["actId"] == 5965
    assert manifest["byKey"]["yunshenathleticbenefits"]["actId"] == 5958
    assert manifest["byKey"]["wargoddebut"]["actId"] == 5952
    rb = manifest["byKey"]["rebackpass"]
    assert rb["readCmd"] == "1039_8_0" and rb["operations"][0]["cmd"] == "1039_8_2"
    assert rb["operations"][0]["map"] == {"group": "type"}
    mm = manifest["byKey"]["mymemoryof2024"]
    assert {x["cmd"] for x in mm["operations"]} == {"1008_20201225_rb_1", "1008_20201225_rb_2"}
    assert manifest["byKey"]["skinselectionwithpvv3"]["readPayload"] == {"aid": 29}
    assert manifest["byKey"]["seasonhonorscenters4"]["operations"] == []
    assert manifest["byKey"]["seasonhonorscenters4"]["readCmd"] == "1008_20261231_sh_0"
    for key, act_id in (("lingchudiamonddante", 5954), ("lingchublackdante", 5963),
                        ("sssxingjiangchallenge", 5945)):
        recent = manifest["byKey"][key]
        assert recent["policy"] == "allowed" and recent["category"] == "readonly_status"
        assert recent["protocol"] == "clientsa" and recent["actId"] == act_id
        assert recent["readCmd"] == "1019_0" and recent["readPayload"] == {"ai": act_id}
        assert recent["operations"] == []
    for key in ("yearpay27tab2", "yearpaywalfarecenter27tab5", "holidaygoldencard2026",
                "commonpetsale", "skinbiglottery", "s4guideboard"):
        entry = manifest["byKey"][key]
        assert entry["protocol"] == "metadata" and entry["policy"] in ("blocked", "metadata")
        assert entry["operations"] == [] and entry["blockedReason"]
    counts = {p: sum(1 for x in manifest["activities"] if x["policy"] == p) for p in ("allowed", "metadata", "blocked")}
    assert counts == {"allowed": 13, "metadata": 1, "blocked": 21}, counts
    print("  ok  35 个活动清单、协议命令与策略分类")


def test_params_and_payload():
    mod = load_mod()
    manifest = mod.load_manifest()
    rb = next(x for x in manifest["byKey"]["rebackpass"]["operations"] if x["id"] == "one_key")
    vals = mod.parse_params(rb, ["group=3"])
    assert vals == {"group": 3}
    assert mod.build_payload(rb, vals) == {"type": 3}
    for bad in (["group=0"], ["group=5"], ["group=x"], ["other=1"], []):
        try:
            mod.parse_params(rb, bad)
            raise AssertionError(f"非法参数应拒绝：{bad}")
        except ValueError:
            pass
    op = manifest["byKey"]["perfecttulusigainfree"]["operations"][0]
    vals = mod.parse_params(op, ["bi=2"])
    assert mod.build_payload(op, vals) == {"ai": 5965, "bi": 2}
    np_free = manifest["byKey"]["novemberpass"]["operations"][1]
    vals = mod.parse_params(np_free, ["bi=12"])
    assert mod.build_payload(np_free, vals) == {"ai": 5983, "bi": 12}
    for bad in (["bi=-1"], ["bi=50"], []):
        try:
            mod.parse_params(np_free, bad)
            raise AssertionError(f"1月通行证免费档非法参数应拒绝：{bad}")
        except ValueError:
            pass
    print("  ok  固定档位参数校验与官方负载映射")


def test_js_syntax_and_apply_verification():
    mod = load_mod()
    manifest = mod.load_manifest()
    sp = manifest["byKey"]["seasonpass"]
    read_js = mod.build_read_js(sp)
    assert "1019_0" in read_js and '"ai":5846' in read_js and "sendXtMessage" in read_js
    apply_js = mod.build_apply_js(sp, sp["operations"][0], {"ai": 5846, "name": "oneKeyGet"})
    assert "1019_4" in apply_js and "oneKeyGet" in apply_js
    assert "getNewChangeSetId" in apply_js and "out.before" in apply_js and "out.after" in apply_js
    mm = manifest["byKey"]["mymemoryof2024"]
    js2 = mod.build_apply_js(mm, mm["operations"][0], {"index": 1})
    assert "1008_20201225_rb_2" in js2 and "ciUsed" in js2
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory() as td:
            for name, js in (("read.js", read_js), ("apply.js", apply_js), ("memory.js", js2)):
                path = os.path.join(td, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(js)
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
                assert proc.returncode == 0, f"{name} 语法错误：{proc.stderr}"
    ok = mod.verify_apply_result(sp, sp["operations"][0], {"c": 1}, {
        "before": {"c": 1}, "after": {"c": 2}, "response": {"r": 1}})
    assert ok["ok"] and ok["verifiedByReadback"] and ok["stateChanged"]
    bad = mod.verify_apply_result(sp, sp["operations"][0], {"c": 1}, {
        "before": {"c": 1}, "after": {"c": 1}, "response": {"r": 1}})
    assert not bad["ok"] and not bad["verifiedByReadback"] and any("未发生变化" in x for x in bad["errors"])
    fail = mod.verify_apply_result(sp, sp["operations"][0], {"c": 1}, {
        "before": {"c": 1}, "after": {"c": 1}, "response": {"r": -1, "$": "1-2"}})
    assert not fail["ok"] and any("写回包失败" in x for x in fail["errors"])
    print("  ok  读写 JS 语法、ci 生成、写后变化校验与失败回包阻断")


def test_cli_preview_and_policy_block():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "list.json")
        assert mod.main(["--op", "list", "--out", out]) == 0
        data = json.load(open(out, encoding="utf-8"))
        assert data["count"] == 35 and data["policyCounts"] == {"allowed": 13, "metadata": 1, "blocked": 21}
        preview_out = os.path.join(td, "preview.json")
        assert mod.main(["--op", "apply", "--activity", "seasonpass", "--action", "one_key",
                         "--out", preview_out]) == 0
        preview = json.load(open(preview_out, encoding="utf-8"))
        assert preview["preview"] and not preview["applied"] and not preview["writeSent"]
        blocked_out = os.path.join(td, "blocked.json")
        assert mod.main(["--op", "info", "--activity", "yearpay27tab2", "--out", blocked_out]) == 0
        blocked = json.load(open(blocked_out, encoding="utf-8"))
        assert blocked["skipped"] and not blocked["networkCalled"] and "年费" in blocked["reason"]
        try:
            mod.main(["--op", "apply", "--activity", "commonpetsale", "--action", "buy",
                      "--apply", "--user-said", "确认", "--out", os.path.join(td, "x.json")])
            raise AssertionError("被策略阻断的活动应拒绝写操作")
        except SystemExit as exc:
            assert "策略阻断" in str(exc)
        banned = os.path.join(ROOT, "aoqi-activity-extended-test.json")
        try:
            mod.main(["--op", "list", "--out", banned])
            raise AssertionError("仓库内输出应被拒绝")
        except SystemExit as exc:
            assert "仓库外" in str(exc)
        finally:
            if os.path.exists(banned):
                os.remove(banned)
    print("  ok  CLI 列表/预览/策略阻断与仓库外输出门禁")


def main():
    test_manifest_coverage_and_protocols()
    test_params_and_payload()
    test_js_syntax_and_apply_verification()
    test_cli_preview_and_policy_block()
    print("aoqi-activity-extended 测试通过")


if __name__ == "__main__":
    main()
