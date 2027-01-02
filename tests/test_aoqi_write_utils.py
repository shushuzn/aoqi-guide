#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi.core.write_utils 公共工具测试：原子写入、写响应分类、刷新状态/退出码与对象列表校验。"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from aoqi.core import write_utils  # noqa: E402


def load_mod():
    return write_utils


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
    compact_path = os.path.join(td, "compact.json")
    mod.atomic_write_json(compact_path, {"a": 1, "b": "中文"}, indent=None, separators=(",", ":"))
    assert open(compact_path, encoding="utf-8").read() == '{"a":1,"b":"中文"}\n'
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
        [None, False, False],
        [{}, False, False],
        [{}, True, False],
        [{"__timeout": True}, False, False],
        [{"__error": "boom"}, False, False],
        [{"r": 1, "$": -1}, False, False],
        [{"r": 1, "$": "3--117"}, False, False],
        [{"r": 1, "$": "3--117#3--106"}, True, False],
        [{"r": 1, "$": "1-1000"}, False, False],
        [{"r": -2, "$": "3--104,-111"}, False, False],
        [{"r": 1}, False, False],
        [{"r": "1"}, False, False],
        [{"r": -1}, False, False],
        [{"r": "abc"}, True, False],
        [{"r": 0}, False, False],
        [{"r": 0}, False, True],
        [{"r": "0"}, False, True],
        [{"r": ""}, False, True],
        [{"r": ""}, False, False],
    ]
    py_out = [mod.classify_write_resp(resp, require_r=req, allow_r_zero=zero)
              for resp, req, zero in cases]
    assert py_out[0]["ambiguous"] is True and py_out[0]["ok"] is False and py_out[0]["kind"] == "empty_response"
    assert py_out[1]["ok"] is True and py_out[1]["ambiguous"] is False and py_out[1]["kind"] == "ok"
    assert py_out[2]["ok"] is False and py_out[2]["ambiguous"] is True and py_out[2]["kind"] == "missing_r"
    assert py_out[3]["error"] == "timeout" and py_out[3]["ambiguous"] is True and py_out[3]["kind"] == "timeout"
    assert py_out[4]["error"] == "boom" and py_out[4]["ambiguous"] is True and py_out[4]["kind"] == "error"
    assert py_out[5]["error"] == "server $=-1" and py_out[5]["ambiguous"] is True and py_out[5]["kind"] == "dollar"
    assert py_out[6]["ok"] is True and py_out[6]["kind"] == "ok"
    assert py_out[7]["ok"] is True and py_out[7]["kind"] == "ok"
    assert py_out[8]["kind"] == "dollar" and py_out[8]["ambiguous"] is True
    assert py_out[9]["kind"] == "dollar" and py_out[9]["ambiguous"] is True
    assert py_out[10]["ok"] is True and py_out[12]["definiteFail"] is True and py_out[12]["kind"] == "r"
    assert py_out[13]["definiteFail"] is True
    assert py_out[14]["ok"] is False and py_out[14]["definiteFail"] is True
    assert py_out[15]["ok"] is True and py_out[16]["ok"] is True and py_out[17]["ok"] is True
    assert py_out[18]["definiteFail"] is True
    node_script = (
        "const fs = require('fs');\n"
        + mod.WRITE_RESP_CLASSIFIER_JS + "\n"
        + "const cases = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        + "console.log(JSON.stringify(cases.map(([r, req, zero]) => classifyWriteResp(r, req, zero))));\n"
    )
    proc = subprocess.run(["node", "-e", node_script], input=json.dumps(cases),
                          capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    js_out = json.loads(proc.stdout)
    assert js_out == py_out, (js_out, py_out)
    print("  ok  Python/JS 写响应分类口径一致（含 require_r/allowRZero/kind）")


def test_inject_error_text_and_refresh_warnings():
    mod = load_mod()
    injected = mod.inject_write_resp_classifier("before __WRITE_RESP_CLASSIFIER__ after")
    assert "function classifyWriteResp" in injected and "allowRZero" in injected
    try:
        mod.inject_write_resp_classifier("missing placeholder")
    except ValueError as e:
        assert "__WRITE_RESP_CLASSIFIER__" in str(e)
    else:
        raise AssertionError("缺少占位符必须报错")
    assert mod.write_resp_error_text({"r": 1}, mod.classify_write_resp({"r": 1})) is None
    assert mod.write_resp_error_text(None, mod.classify_write_resp(None), empty_text="empty response") == "empty response"
    assert mod.write_resp_error_text({"__timeout": True}, mod.classify_write_resp({"__timeout": True}),
                                     timeout_text="超时") == "超时"
    assert mod.write_resp_error_text({"__error": "boom"}, mod.classify_write_resp({"__error": "boom"})) == "boom"
    assert mod.write_resp_error_text({"$": "1-99"}, mod.classify_write_resp({"$": "1-99"}),
                                     dollar_prefix="服务端异常") == "服务端异常 $=1-99"
    assert mod.is_nonfatal_dollar("3--117") is True
    assert mod.is_nonfatal_dollar("3--117#3--106") is True
    assert mod.is_nonfatal_dollar("3--117#2-122") is False
    assert mod.is_nonfatal_dollar("1-1000") is False
    assert mod.is_nonfatal_dollar(-1) is False and mod.is_nonfatal_dollar(None) is False
    assert mod.is_nonfatal_dollar("") is False
    assert mod.write_resp_error_text({}, mod.classify_write_resp({}, require_r=True),
                                     missing_r_text="缺少 r") == "缺少 r"
    assert mod.write_resp_error_text({"r": -7}, mod.classify_write_resp({"r": -7}),
                                     r_formatter=lambda r: f"失败 r={r}") == "失败 r=-7"
    assert mod.refresh_warning_messages(None) == []
    assert mod.refresh_warning_messages({"warnings": ["w1"]}) == ["w1"]
    assert mod.refresh_warning_messages({"poolError": "disk", "warnings": []}) == ["候选池刷新失败：disk"]
    assert mod.refresh_warning_messages({"poolError": "disk", "warnings": ["候选池刷新失败：disk"]}) == [
        "候选池刷新失败：disk"]
    result = {"ownedRefresh": {"ok": True, "warnings": ["候选池刷新失败：disk"]},
              "ownedRefreshAfter": {"ok": True, "poolError": "denied", "warnings": ["候选池刷新失败：disk"]}}
    fields = mod.attach_refresh_status(result, wrote=True)
    assert fields["cacheStale"] is False
    assert result["warnings"] == ["候选池刷新失败：disk", "候选池刷新失败：denied"], result["warnings"]
    print("  ok  JS 模板注入、错误文案生成与候选池告警汇总")


def test_result_json_atomic_write_and_js_injection_static_guard():
    import re
    problems = []
    for path in sorted(os.listdir(SCRIPTS)):
        if not path.endswith(".py"):
            continue
        src = open(os.path.join(SCRIPTS, path), encoding="utf-8").read()
        if path == "aoqi-exchangecenter-shop.py":
            src += "\n" + open(os.path.join(ROOT, "aoqi", "shop", "exchangecenter_shop.py"), encoding="utf-8").read()
        if path == "aoqi-stargod-exchange.py":
            src += "\n" + open(os.path.join(ROOT, "aoqi", "stargod", "stargod_exchange.py"), encoding="utf-8").read()
        if re.search(r'open\(\s*(?:out_path|args\.out)\s*,\s*["\']w', src):
            problems.append(f"{path}: 直接写 out_path/args.out")
        if re.search(r'open\([^\n]*?,\s*["\'](?:w|a)["\']', src):
            problems.append(f"{path}: 存在 open(..., 'w'/'a') 非原子文本写")
        if re.search(r'\bjson\.dump\s*\(', src):
            problems.append(f"{path}: 存在 json.dump 非原子写")
        for m in re.finditer(r'(?ms)^def\s+(?:write_json|write_json_atomic|_write_json)\b.*?(?=^\S|\Z)', src):
            block = m.group(0)
            if "open(" in block or "json.dump(" in block:
                problems.append(f"{path}: 本地 JSON 写助手仍直接写文件")
        if "classifyWriteResp" in src:
            if "__WRITE_RESP_CLASSIFIER__" not in src or "inject_write_resp_classifier" not in src:
                problems.append(f"{path}: JS 模板缺少分类器占位符注入校验")
        public_data_builders = {"fetch_h5_pet.py", "fetch_h5_evo_config.py", "export_challenge_pool.py"}
        if (path not in public_data_builders
                and 'add_argument("--out' in src and "assert_outside_repo" not in src):
            problems.append(f"{path}: 声明输出路径参数但未调用共享 assert_outside_repo")
        secondary_paths = re.findall(
            r'add_argument\(\s*["\'](--(?:owned-out|blocked-cache|stage-out|battle-log-out|battle-log-dir))',
            src)
        if secondary_paths and path not in public_data_builders:
            if "assert_outside_repo" not in src:
                problems.append(f"{path}: 次级写路径参数 {secondary_paths} 未调用共享 assert_outside_repo")
            for arg in secondary_paths:
                if arg == "--owned-out":
                    if "args.owned_out" not in src or not (
                            "refresh_owned_from_snapshot" in src or "read_and_refresh_owned" in src):
                        problems.append(f"{path}: --owned-out 未接入拥有刷新路径校验")
                elif arg == "--blocked-cache":
                    if 'label="--blocked-cache"' not in src:
                        problems.append(f"{path}: --blocked-cache 未显式走仓库外校验")
                elif arg == "--stage-out":
                    if "args.stage_out" not in src:
                        problems.append(f"{path}: --stage-out 未显式走仓库外校验")
                elif arg == "--battle-log-out":
                    if "battle_log_out" not in src:
                        problems.append(f"{path}: --battle-log-out 未显式走仓库外校验")
                elif arg == "--battle-log-dir":
                    if 'label="--battle-log-dir"' not in src:
                        problems.append(f"{path}: --battle-log-dir 未显式走仓库外校验")
        if "ambiguousConfirmedWrite" in src:
            if "finalize_write_result" not in src and "write_uncertainty_warnings" not in src:
                problems.append(f"{path}: 不确定写告警未收口到公共助手")
            if "finalize_write_result" not in src and "ambiguousPendingWrite" not in src:
                problems.append(f"{path}: 不确定写结果缺少 ambiguousPendingWrite 两态字段")
        for m in re.finditer(r'if\s*\([^)\n]*(?:\.id\s*&&[^)\n]*\.raceId|\.raceId\s*&&[^)\n]*\.id)\s*\)', src):
            problems.append(f"{path}: 存在静默跳过缺 id/raceId 精灵的条件：{m.group(0)}")
        for m in re.finditer(r'\.filter\s*\(\s*\(?[A-Za-z_$][\w$]*\)?\s*=>\s*[A-Za-z_$][\w$]*\.id\s*&&\s*[A-Za-z_$][\w$]*\.raceId\s*\)', src):
            problems.append(f"{path}: 存在 .filter 静默过滤缺 id/raceId 精灵：{m.group(0)}")
        for m in re.finditer(r'viewAllPetInWarehouse[^\n]*list\s*\|\|\s*\[\]', src):
            problems.append(f"{path}: 仓库回调将非数组降级为空数组：{m.group(0)}")
        for m in re.finditer(r'\((?:wh|whres)\.list\s*\|\|\s*\[\]\)', src):
            problems.append(f"{path}: 仓库列表读取静默降级为空数组：{m.group(0)}")
    preclaim_src = open(os.path.join(ROOT, "aoqi", "exchange", "preclaim.py"), encoding="utf-8").read()
    if 'WRITE_UTILS.assert_outside_repo(path, label="拥有缓存路径", repo_root=REPO)' not in preclaim_src:
        problems.append("aoqi/exchange/preclaim.py: 拥有缓存写入缺少共享仓库外校验")
    assert not problems, problems
    print("  ok  静态护栏：全部脚本 JSON 均走原子写，JS 分类器统一占位符注入，次级写路径逐参数校验与不确定写统一收口")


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


def test_summarize_write_counts_and_uncertainty_warnings():
    mod = load_mod()
    counts = mod.summarize_write_counts(3, 2, 2, 1)
    assert counts == {
        "writeAttempted": 3, "writeOk": 2, "ambiguousWrite": 2,
        "ambiguousConfirmedWrite": 1, "ambiguousPendingWrite": 1,
    }, counts
    assert mod.summarize_write_counts(-1, "x", None, "") == {
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0, "ambiguousPendingWrite": 0,
    }
    clamped = mod.summarize_write_counts(1, 0, 1, 5)
    assert clamped["ambiguousConfirmedWrite"] == 1 and clamped["ambiguousPendingWrite"] == 0
    pending_clamped = mod.summarize_write_counts(2, 0, 2, -3)
    assert pending_clamped["ambiguousConfirmedWrite"] == 0 and pending_clamped["ambiguousPendingWrite"] == 2
    assert mod.write_uncertainty_warnings({}) == []
    assert mod.write_uncertainty_warnings(counts) == [
        "写响应不确定：1 个写请求已通过回读确认成功",
        "写响应不确定：1 个写请求未确认回包，请只读复核",
    ]
    assert mod.write_uncertainty_warnings(
        {"ambiguousConfirmedWrite": 2, "ambiguousPendingWrite": 0}) == [
        "写响应不确定：2 个写请求已通过回读确认成功",
    ]
    assert mod.write_uncertainty_warnings(
        {"ambiguousConfirmedWrite": 0, "ambiguousPendingWrite": 3}, action="请人工核对") == [
        "写响应不确定：3 个写请求未确认回包，请人工核对",
    ]
    print("  ok  写统计拆分为回读已确认/待确认并生成对应告警")


def test_finalize_write_result_unifies_pending_fields_and_warnings():
    mod = load_mod()
    result = {"writeAttempted": 2, "writeOk": 1, "ambiguousWrite": 1, "warnings": []}
    mod.finalize_write_result(result, action="请人工核对")
    assert result["ambiguousConfirmedWrite"] == 0 and result["ambiguousPendingWrite"] == 1
    assert result["writeUncertain"] is True and result["verifiedByReadback"] is False
    assert result["warnings"] == ["写响应不确定：1 个写请求未确认回包，请人工核对"]
    mod.finalize_write_result(result, action="请人工核对")
    assert result["warnings"] == ["写响应不确定：1 个写请求未确认回包，请人工核对"]
    confirmed = mod.finalize_write_result({"ambiguousWrite": 1, "ambiguousConfirmedWrite": 1})
    assert confirmed["ambiguousPendingWrite"] == 0 and confirmed["verifiedByReadback"] is True
    assert confirmed["warnings"] == ["写响应不确定：1 个写请求已通过回读确认成功"]
    clean = mod.finalize_write_result({"writeAttempted": 1, "writeOk": 1})
    assert clean["writeUncertain"] is False and clean["ambiguousPendingWrite"] == 0 and clean["warnings"] == []
    preserved = mod.finalize_write_result({
        "verifiedByReadback": True, "writeAttempted": 1, "writeOk": 1,
    })
    assert preserved["verifiedByReadback"] is True
    overridden = mod.finalize_write_result({
        "ambiguousWrite": 1, "ambiguousConfirmedWrite": 1,
    }, verified_by_readback=False)
    assert overridden["verifiedByReadback"] is False
    explicit_true = mod.finalize_write_result({
        "writeAttempted": 2, "writeOk": 1, "ambiguousWrite": 1,
    }, verified_by_readback=True)
    assert explicit_true["verifiedByReadback"] is True
    print("  ok  finalize_write_result 统一补齐两态字段/回读确认标记并幂等追加告警")


def test_assert_outside_repo():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        outside = os.path.join(td, "ok.json")
        assert mod.assert_outside_repo(outside) == os.path.realpath(outside)
        assert mod.assert_outside_repo("~/aoqi-outside.json") == os.path.realpath(
            os.path.expanduser("~/aoqi-outside.json"))
        inside = os.path.join(ROOT, "inside-output.json")
        try:
            mod.assert_outside_repo(inside, label="结果 JSON")
        except ValueError as exc:
            assert str(exc) == f"结果 JSON必须位于仓库外：{inside}"
        else:
            raise AssertionError("仓库内路径必须拒绝")
        repo_root = os.path.join(ROOT, "scripts")
        try:
            mod.assert_outside_repo(os.path.join(repo_root, "x.json"), repo_root=repo_root)
        except ValueError as exc:
            assert "必须位于仓库外" in str(exc)
        else:
            raise AssertionError("自定义 repo_root 内部路径必须拒绝")
        link = os.path.join(td, "repo-link")
        os.symlink(ROOT, link)
        try:
            mod.assert_outside_repo(os.path.join(link, "via-link.json"))
        except ValueError as exc:
            assert "必须位于仓库外" in str(exc)
        else:
            raise AssertionError("经符号链接指向仓库内的路径必须拒绝")
    print("  ok  共享仓库外路径校验拒绝仓库内/符号链接目标并返回 realpath")


def test_parse_eras_and_require_object_list():
    mod = load_mod()
    assert mod.parse_eras("灵初,神运") == ["灵初", "神运"]
    assert mod.parse_eras(" 灵初，神运 ") == ["灵初", "神运"]
    for bad in ("", " , "):
        try:
            mod.parse_eras(bad)
        except SystemExit as exc:
            assert "--eras 不能为空" in str(exc)
        else:
            raise AssertionError(f"空时代列表应报错：{bad!r}")
    rows = [{"id": 1}]
    assert mod.require_object_list(rows, label="测试列表") is rows
    try:
        mod.require_object_list([{"id": 1}, "bad"], label="测试列表", source="x.json")
    except ValueError as exc:
        assert "第 1 项" in str(exc) and "x.json" in str(exc)
    else:
        raise AssertionError("对象列表中的非对象条目应报错")
    try:
        mod.require_object_list({"id": 1}, label="测试列表")
    except ValueError as exc:
        assert "必须是列表" in str(exc)
    else:
        raise AssertionError("非列表值应报错")
    print("  ok  parse_eras 空值报错与 require_object_list 严格校验带下标/来源")




def test_strict_json_list_and_merge_helpers():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "data.json")
        try:
            mod.load_json_file(os.path.join(td, "missing.json"), label="配置")
            raise AssertionError("缺失 JSON 应带路径报错")
        except ValueError as exc:
            assert "配置读取失败" in str(exc) and "missing.json" in str(exc)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        for loader, label, needle in ((mod.load_json_file, "配置", "配置读取失败"),
                                      (mod.load_json_object, "配置对象", "配置对象读取失败")):
            try:
                loader(path, label=label)
                raise AssertionError("损坏 JSON 应带路径报错")
            except ValueError as exc:
                assert needle in str(exc) and path in str(exc), str(exc)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump([], fh)
        try:
            mod.load_json_object(path, label="配置对象")
            raise AssertionError("非对象 JSON 应报错")
        except ValueError as exc:
            assert "必须是 JSON 对象" in str(exc) and path in str(exc)
    assert mod.parse_positive_int_list(None, label="ids") == []
    assert mod.parse_positive_int_list(4, label="ids") == [4]
    assert mod.parse_positive_int_list("1，2, 2", label="ids") == [1, 2]
    assert mod.parse_positive_int_list([3, "2", 3], label="ids") == [3, 2]
    for raw, needle in ((True, "非法整数"), (0, "非正整数"), ("1,bad", "非法整数"),
                        ("1,0", "非正整数"), ([True], "非法整数"), ([1.5], "非法整数"),
                        (1.5, "逗号分隔字符串或整数列表")):
        try:
            mod.parse_positive_int_list(raw, label="ids")
            raise AssertionError(f"非法整数输入应报错：{raw!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    assert mod.parse_int_list(["1", 2], label="races", positive=True) == [1, 2]
    assert mod.parse_int_list(None, label="races", allow_none=True) == []
    for raw, needle in (("1", "必须是列表"), (None, "必须是列表"),
                        ([True], "非法值"), (["bad"], "存在非法值"), ([0], "必须为正整数")):
        try:
            mod.parse_int_list(raw, label="races", positive=True)
            raise AssertionError(f"非法整数列表应报错：{raw!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    try:
        mod.require_pet_records([{"id": True}], label="pets", source="s")
        raise AssertionError("bool id 应被拒绝")
    except ValueError as exc:
        assert "pets 第 0 项 id 非法" in str(exc) and "：s" in str(exc)
    try:
        mod.require_pet_records([{"id": 0}], label="pets", source="s")
        raise AssertionError("非正整数 id 应被拒绝")
    except ValueError as exc:
        assert "必须为正整数" in str(exc)
    assert mod.merge_pet_scan_states(None, {"pets": [{"id": 1, "v": 2}]}) == {"pets": [{"id": 1, "v": 2}]}
    merged = mod.merge_pet_scan_states(
        {"pets": [{"id": 1, "v": 1}], "collectedAt": "t1", "balances": {"gold": 1}},
        {"pets": [{"id": 1, "v": 2}, {"id": 2, "v": 3}], "collectedAt": "t2", "balances": {"gold": 2}},
    )
    assert merged["collectedAt"] == "t2" and merged["balances"] == {"gold": 2}
    assert {p["id"]: p["v"] for p in merged["pets"]} == {1: 2, 2: 3}
    for prev, new, needle in (("bad", {}, "prev 必须是 JSON 对象"),
                              ({}, [], "new 必须是 JSON 对象"),
                              ({"pets": [{"id": "bad"}]}, {"pets": []}, "prev pets 第 0 项 id 非法")):
        try:
            mod.merge_pet_scan_states(prev, new)
            raise AssertionError(f"畸形扫描合并输入应报错：{prev!r}/{new!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    print("  ok  共享严格 JSON 读取、整数列表解析、精灵记录校验与局部重扫合并")


def test_strict_snapshot_and_flag_helpers():
    mod = load_mod()
    assert mod.parse_strict_int("12", label="n") == 12
    assert mod.parse_strict_int(None, label="n", allow_none=True) is None
    for raw, needle in ((True, "必须是整数"), (1.5, "必须是整数"), ("x", "必须是整数"),
                        (-1, "必须为非负整数"), (0, "必须为正整数")):
        try:
            mod.parse_strict_int(raw, label="n", positive=raw == 0)
            raise AssertionError(f"非法整数应报错：{raw!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    assert mod.require_optional_bool_flag(None, label="b") is False
    assert mod.require_optional_bool_flag(1, label="b") is True
    assert mod.require_optional_bool_flag(False, label="b") is False
    for raw in ("yes", 2, [], True and 3):
        try:
            mod.require_optional_bool_flag(raw, label="b")
            raise AssertionError(f"非法布尔标志应报错：{raw!r}")
        except ValueError as exc:
            assert "必须是布尔值或 0/1" in str(exc)
    try:
        mod.require_dict_value([], label="配置")
        raise AssertionError("非对象应报错")
    except ValueError as exc:
        assert "配置必须是对象" in str(exc)
    assert mod.require_dict_value(None, label="配置", allow_none=True) is None
    rows = mod.require_pet_snapshot_list(
        [{"id": "7", "raceId": 9, "name": "x", "level": None, "extra": 1}], label="pets")
    assert rows == [{"id": 7, "raceId": 9, "name": "x", "level": 0, "extra": 1}]
    for raw, needle in (([{"id": 0, "raceId": 9}], "pets[0].id"),
                        ([{"id": 1, "raceId": "bad"}], "pets[0].raceId"),
                        ([{"id": 1, "raceId": 2, "name": 3}], "pets[0].name"),
                        ([{"id": 1, "raceId": 2, "bag": 3}], "pets[0].bag")):
        try:
            mod.require_pet_snapshot_list(raw, label="pets", require_bag="vip")
            raise AssertionError(f"畸形精灵快照应报错：{raw!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    pets = mod.strict_snapshot_pets({
        "pack": [{"id": 1, "raceId": 10, "name": "a", "level": 1, "bag": "pack"}],
        "warehouse": [{"id": 2, "raceId": 20, "name": "b", "level": 2, "bag": "warehouse"}],
    })
    assert [p["bag"] for p in pets] == ["pack", "vip"]
    try:
        mod.strict_snapshot_pets({"pets": ["bad"]})
        raise AssertionError("畸形快照应报错")
    except ValueError as exc:
        assert "快照 pets[0] 必须是对象" in str(exc)
    try:
        mod.strict_snapshot_pets({"pack": "bad"})
        raise AssertionError("非数组快照应报错")
    except ValueError as exc:
        assert "快照 pack 必须是数组" in str(exc)
    print("  ok  共享严格整数/布尔/快照精灵校验助手")



def test_write_scan_snapshot_preserves_main_on_failure():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "state.json")
        mod.atomic_write_json(out, {"pets": [{"id": 1}], "errs": []})
        old = open(out, encoding="utf-8").read()
        res = mod.write_scan_snapshot(out, {"pets": [], "errs": ["pet:1:bad"]}, ok=False)
        assert res["ok"] is False and res["outPreserved"] is True
        assert res["failedOut"] == os.path.join(td, "state.failed.json")
        assert open(out, encoding="utf-8").read() == old
        assert json.load(open(res["failedOut"], encoding="utf-8"))["errs"] == ["pet:1:bad"]
        res2 = mod.write_scan_snapshot(out, {"pets": [{"id": 2}], "errs": []}, ok=True)
        assert res2["ok"] is True and json.load(open(out, encoding="utf-8"))["pets"] == [{"id": 2}]
        res3 = mod.write_scan_snapshot(out, "not-json-object", ok=True)
        assert res3["ok"] is False and res3["failedOut"] is None and res3["error"] == "扫描结果不是 JSON 对象"
        assert json.load(open(out, encoding="utf-8"))["pets"] == [{"id": 2}]
    print("  ok  扫描失败写独立失败文件且不覆盖有效主快照")

def test_pet_data_hydration_js_helper():
    mod = load_mod()
    js = mod.PET_DATA_HYDRATION_JS
    for needle in ("ensurePetDataHydrated", "resetPetBuildCache", "A.PetDataItem", "ItemCtor.create",
                   "config/petdata.json.aqz", "JSZip.loadAsync", "anyChanged()",
                   "pd._petData[item.raceId] = item"):
        assert needle in js, needle
    print("  ok  精灵配置补载与 petBuild 缓存重置 JS 助手")


def test_timestamp_and_age_limit_helpers():
    mod = load_mod()
    z = mod.parse_utc_timestamp("2026-12-27T08:00:00Z")
    assert z == dt.datetime(2026, 12, 27, 8, 0, tzinfo=dt.timezone.utc)
    naive = mod.parse_utc_timestamp("2026-12-27T08:00:00")
    assert naive == z
    off = mod.parse_utc_timestamp("2026-12-27T16:00:00+08:00")
    assert off == z
    for bad in ("", "  ", None, 123, "not-a-time", "2026-13-40T99:00:00Z"):
        assert mod.parse_utc_timestamp(bad) is None, bad
    assert mod.validate_age_limit(None) is None
    assert mod.validate_age_limit(0) == 0.0
    assert mod.validate_age_limit(30) == 30.0
    assert mod.validate_age_limit(1.5, allow_zero=False) == 1.5
    for bad in (float("nan"), float("inf"), float("-inf"), -1, True, "30", [], 0):
        try:
            mod.validate_age_limit(bad, allow_zero=bad != 0)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应拒绝 age limit={bad!r}")
    try:
        mod.validate_age_limit(None, allow_none=False)
    except ValueError:
        pass
    else:
        raise AssertionError("allow_none=False 应拒绝 None")
    print("  ok  UTC 时间戳解析与新鲜度上限校验助手")


def main():
    test_atomic_write_text_and_json()
    test_classify_write_resp_python_and_js_parity()
    test_inject_error_text_and_refresh_warnings()
    test_result_json_atomic_write_and_js_injection_static_guard()
    test_refresh_status_and_exit_code()
    test_summarize_write_counts_and_uncertainty_warnings()
    test_finalize_write_result_unifies_pending_fields_and_warnings()
    test_assert_outside_repo()
    test_parse_eras_and_require_object_list()
    test_write_scan_snapshot_preserves_main_on_failure()
    test_pet_data_hydration_js_helper()
    test_strict_json_list_and_merge_helpers()
    test_strict_snapshot_and_flag_helpers()
    test_timestamp_and_age_limit_helpers()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
