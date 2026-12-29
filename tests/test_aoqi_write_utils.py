#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-write-utils.py 公共写工具测试：原子写入、写响应分类与刷新状态/退出码。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_atomic_write_text_and_json():
    mod = load_mod()
    td = tempfile.mkdtemp()
    path = os.path.join(td, "cache.json")
    mod.atomic_write_text(path, '{"old": true}\n', mode=0o600)
    assert open(path, encoding="utf-8").read() == '{"old": true}\n'
    assert os.stat(path).st_mode & 0o777 == 0o600
    mod.atomic_write_text(path, '{"new": true}\n')
    assert os.stat(path).st_mode & 0o777 == 0o600
    json_path = os.path.join(td, "result.json")
    mod.atomic_write_json(json_path, {"ok": True, "msg": "中文"}, indent=1)
    raw = open(json_path, encoding="utf-8").read()
    assert raw.endswith("\n") and json.loads(raw) == {"ok": True, "msg": "中文"}
    orig_replace = mod.os.replace
    mod.os.replace = lambda src, dst: (_ for _ in ()).throw(OSError("disk full"))
    try:
        for fn in (
            lambda: mod.atomic_write_text(path, '{"broken": true}\n'),
            lambda: mod.atomic_write_json(json_path, {"broken": True}),
        ):
            try:
                fn()
            except OSError as e:
                assert "disk full" in str(e)
            else:
                raise AssertionError("替换失败必须抛错")
    finally:
        mod.os.replace = orig_replace
    assert open(path, encoding="utf-8").read() == '{"new": true}\n'
    assert json.loads(open(json_path, encoding="utf-8").read()) == {"ok": True, "msg": "中文"}
    leftovers = [f for f in os.listdir(td) if f.endswith(".tmp")]
    assert leftovers == [], leftovers
    print("  ok  原子写入与 JSON 原子写入保留旧文件/权限并清理临时文件")


def test_classify_write_resp_python_and_js_parity():
    mod = load_mod()
    cases = [
        [None, False],
        [{}, False],
        [{}, True],
        [{"__timeout": True}, False],
        [{"__error": "boom"}, False],
        [{"r": 1, "$": -1}, False],
        [{"r": 1}, False],
        [{"r": "1"}, False],
        [{"r": -1}, False],
        [{"r": "abc"}, True],
    ]
    py_out = [mod.classify_write_resp(resp, require_r=req) for resp, req in cases]
    assert py_out[0]["ambiguous"] is True and py_out[0]["ok"] is False
    assert py_out[1]["ok"] is True and py_out[1]["ambiguous"] is False
    assert py_out[2]["ok"] is False and py_out[2]["ambiguous"] is True
    assert py_out[3]["error"] == "timeout" and py_out[3]["ambiguous"] is True
    assert py_out[4]["error"] == "boom" and py_out[4]["ambiguous"] is True
    assert py_out[5]["error"] == "server $=-1" and py_out[5]["ambiguous"] is True
    assert py_out[6]["ok"] is True and py_out[8]["definiteFail"] is True
    assert py_out[9]["definiteFail"] is True
    node_script = (
        "const fs = require('fs');\n"
        + mod.WRITE_RESP_CLASSIFIER_JS + "\n"
        + "const cases = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        + "console.log(JSON.stringify(cases.map(([r, req]) => classifyWriteResp(r, req))));\n"
    )
    proc = subprocess.run(["node", "-e", node_script], input=json.dumps(cases),
                          capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    js_out = json.loads(proc.stdout)
    assert js_out == py_out, (js_out, py_out)
    print("  ok  Python/JS 写响应分类口径一致（含 require_r）")


def test_refresh_status_and_exit_code():
    mod = load_mod()
    assert mod.refresh_is_stale({"ok": True}) is False
    assert mod.refresh_is_stale({"ok": False}) is True
    assert mod.refresh_is_stale({"ok": 1}) is True
    assert mod.refresh_is_stale(None) is True
    ok_result = {"ownedRefreshAfter": {"ok": True}}
    fields = mod.attach_refresh_status(ok_result, wrote=False, strict_refresh=True)
    assert fields["cacheStale"] is False and fields["warnings"] == [] and fields["strictRefresh"] is True
    assert ok_result["cacheStale"] is False and ok_result["warnings"] == []
    bad_result = {"ownedRefreshAfter": {"ok": False, "error": "timeout"}}
    fields2 = mod.attach_refresh_status(bad_result, wrote=True, strict_refresh=True)
    assert fields2["cacheStale"] is True
    assert fields2["warnings"] == ["写后拥有缓存刷新失败：timeout"]
    assert bad_result["cacheStale"] is True and bad_result["warnings"] == fields2["warnings"]
    missing_result = {}
    fields3 = mod.attach_refresh_status(missing_result, wrote=False)
    assert fields3["cacheStale"] is False and fields3["warnings"] == []
    fields4 = mod.attach_refresh_status({}, wrote=True)
    assert fields4["cacheStale"] is True and "缺少写后拥有缓存刷新记录" in fields4["warnings"][0]
    assert mod.result_exit_code(False, True, True) == 2
    assert mod.result_exit_code(True, True, False) == 0
    assert mod.result_exit_code(True, True, True) == 3
    assert mod.result_exit_code(True, False, True) == 0
    print("  ok  刷新状态汇总与严格退出码")


def main():
    test_atomic_write_text_and_json()
    test_classify_write_resp_python_and_js_parity()
    test_refresh_status_and_exit_code()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
