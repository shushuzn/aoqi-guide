#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-password-exchange.py 秘密口令接口包装的离线回归测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-password-exchange.py")
    spec = importlib.util.spec_from_file_location("aoqi_password_exchange_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.connected = False

    def connect(self):
        self.connected = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def eval(self, js):
        self.calls.append(js)
        if not self.replies:
            raise AssertionError("没有可用的假回包")
        return self.replies.pop(0)


def install_fake_api(mod, replies):
    fake_client = FakeClient(replies)
    fake_api = type("FakeApi", (), {"AQLibClient": lambda **kwargs: fake_client})
    mod.load_api_module = lambda: fake_api
    return fake_client


def run_main(mod, argv):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = mod.main(argv)
    return code, out.getvalue(), err.getvalue()


def test_constants_and_argument_helpers():
    mod = load_mod()
    assert mod.CMD_EXCHANGE == "1008_20230113_spw_1"
    assert mod.ERROR_MESSAGES == {-1: "口令错误", -2: "口令无效", -4: "已经领取过该礼包"}
    assert mod.normalize_code("  天律不言，诸神禁忌 ") == "天律不言，诸神禁忌"
    for bad in ("", "   ", "x" * 201):
        try:
            mod.normalize_code(bad)
        except mod.PasswordExchangeError:
            pass
        else:
            raise AssertionError(f"应拒绝口令：{bad!r}")

    exp = mod.parse_expect("138:90:30000, 8:1:100000，4:1359:38")
    assert exp == [
        {"type": 138, "id": 90, "num": 30000},
        {"type": 8, "id": 1, "num": 100000},
        {"type": 4, "id": 1359, "num": 38},
    ]
    assert mod.format_expect(exp) == "138:90:30000,8:1:100000,4:1359:38"
    assert mod.parse_expect("") == []
    for bad in ("138:90", "138:0:1", "138:90:0", "138:90:30000,138:90:1", "a:b:c"):
        try:
            mod.parse_expect(bad)
        except mod.PasswordExchangeError:
            pass
        else:
            raise AssertionError(f"应拒绝期望奖励：{bad!r}")


def test_classify_response():
    mod = load_mod()
    assert mod.response_ok({"r": 1}) is True
    assert mod.response_ok({}) is True
    assert mod.response_ok({"r": "1"}) is True
    assert mod.response_ok({"r": -4}) is False
    assert mod.response_ok({"r": 0}) is False
    assert mod.response_ok({"r": 1, "$": 2}) is False
    assert mod.response_ok({"__timeout": True}) is False

    assert mod.classify_response({"r": 1})["status"] == "success"
    assert mod.classify_response({})["ok"] is True
    assert mod.classify_response({"r": -1}) == {
        "ok": False, "status": "wrong-code", "errorCode": -1, "message": "口令错误"
    }
    assert mod.classify_response({"r": -2})["status"] == "invalid-code"
    already = mod.classify_response({"r": -4})
    assert already["ok"] is False and already["status"] == "already-claimed"
    assert "已经领取过" in already["message"]
    other = mod.classify_response({"r": 500})
    assert other["ok"] is False and other["status"] == "server-error"
    assert "500" in other["message"]
    assert mod.classify_response(None)["status"] == "bad-response"
    dollar = mod.classify_response({"r": 1, "$": 2})
    assert dollar["ok"] is False and dollar["status"] == "server-error" and "服务端异常" in dollar["message"]


def test_fill_item_names_fallback():
    mod = load_mod()
    items = [
        {"type": 138, "id": 90, "name": ""},
        {"type": 4, "id": 1359, "name": "已有名"},
        {"type": 999, "id": 1, "name": ""},
    ]
    out = mod.fill_item_names(items)
    assert out[0]["name"] == "微灵星元"
    assert out[1]["name"] == "已有名"
    assert out[2]["name"] == ""
    assert mod.material_label(out[0]) == "微灵星元（138:90）"
    assert mod.material_label(out[2]) == "999:1"


def test_build_js_contains_official_protocol_and_no_retry():
    mod = load_mod()
    expect = [{"type": 138, "id": 90, "num": 30000}]
    preview = mod.build_materials_js(expect, 3000)
    assert "getMyMaterilaById" in preview and "138" in preview and "90" in preview
    assert "sendXtMessage" not in preview and "1008_20230113_spw_1" not in preview

    ex = mod.build_exchange_js("天律不言，诸神禁忌", expect, 3000)
    assert "'1008_20230113_spw_1'" in ex
    assert "{ pw: pw, ci: ci }" in ex
    assert "getNewChangeSetId" in ex
    assert "getMyMaterilaById" in ex and "getServerMaterialValue" in ex
    assert "AmountUpdateService" in ex
    assert "Date.now() - waitStart < 3000" in ex
    assert "sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload)" in ex
    assert ex.count("sendXtMessage(") == 1  # 单次发送，不自动重试
    assert "天律不言，诸神禁忌" in ex
    assert mod.build_materials_js(expect, 0) == mod.build_materials_js(expect, 1)
    assert mod.build_exchange_js("天律不言，诸神禁忌", expect, 0) == mod.build_exchange_js("天律不言，诸神禁忌", expect, 1)
    assert mod.main(["--code", "天律不言，诸神禁忌", "--wait-ms", "0"]) == 2


def test_verify_exchange_result():
    mod = load_mod()
    expect = [{"type": 138, "id": 90, "num": 30000}]
    raw = {
        "ok": True,
        "response": {"r": 1},
        "items": [{"type": 138, "id": 90, "name": "微灵星元", "expected": 30000,
                   "before": 100, "after": 30100, "delta": 30000, "matched": True}],
    }
    v = mod.verify_exchange_result(raw, expect)
    assert v["ok"] is True and v["checked"] is True and v["errors"] == []

    raw_bad = json.loads(json.dumps(raw))
    raw_bad["items"][0]["after"] = 100
    raw_bad["items"][0]["delta"] = 0
    v = mod.verify_exchange_result(raw_bad, expect)
    assert v["ok"] is False and any("库存回读不一致" in x for x in v["errors"])

    v = mod.verify_exchange_result({"ok": True, "response": {"r": -4}, "items": []}, expect)
    assert v["ok"] is False and any("已经领取过" in x for x in v["errors"])
    v = mod.verify_exchange_result({"ok": True, "response": {"r": 1}, "items": []}, [])
    assert v["ok"] is True and v["checked"] is False


def test_preview_main_writes_outside_repo():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out_path = os.path.join(td, "preview.json")
        fake_client = install_fake_api(mod, [{
            "ok": True, "readOnly": True,
            "items": [{"type": 138, "id": 90, "name": "微灵星元", "expected": 30000,
                       "before": 50, "after": None, "delta": None, "matched": None}],
        }])
        code, stdout, stderr = run_main(mod, [
            "--code", "口令", "--expect", "138:90:30000", "--out", out_path,
        ])
        assert code == 0 and fake_client.connected
        assert len(fake_client.calls) == 1
        assert "sendXtMessage" not in fake_client.calls[0]
        assert "只读预览" in stdout and "当前 50" in stdout
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["schema"] == "aoqi-password-exchange/1"
        assert data["ok"] is True and data["readOnly"] is True and data["applied"] is False
        assert data["preview"][0]["before"] == 50
        assert "已写入" in stderr


def test_apply_requires_user_said_before_connect():
    mod = load_mod()
    fake_client = install_fake_api(mod, [])
    try:
        run_main(mod, ["--code", "口令", "--apply", "--out", "/tmp/unused.json"])
    except SystemExit as e:
        assert "--user-said" in str(e)
    else:
        raise AssertionError("--apply 缺少 --user-said 应拒绝")
    assert fake_client.connected is False and fake_client.calls == []


def test_apply_success_and_readback():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out_path = os.path.join(td, "apply.json")
        raw = {
            "ok": True, "sent": True, "ci": 7,
            "response": {"r": 1},
            "bonus": ["138:90:30000"],
            "items": [{"type": 138, "id": 90, "name": "微灵星元", "expected": 30000,
                       "before": 50, "after": 30050, "delta": 30000, "matched": True}],
        }
        fake_client = install_fake_api(mod, [raw])
        code, stdout, stderr = run_main(mod, [
            "--code", "口令", "--expect", "138:90:30000", "--apply",
            "--user-said", "领取PV福利口令", "--out", out_path,
        ])
        assert code == 0 and fake_client.connected
        assert "领取成功" in stdout and "30050" in stdout
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["applied"] is True and data["requestSent"] is True
        assert data["verify"]["ok"] is True
        assert data["verdict"]["status"] == "success"
        assert data["userSaid"] == "领取PV福利口令"


def test_apply_already_claimed_and_mismatch_and_timeout_no_retry():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out_path = os.path.join(td, "already.json")
        install_fake_api(mod, [{
            "ok": True, "sent": True, "ci": 8, "response": {"r": -4}, "bonus": None, "items": [],
        }])
        code, stdout, stderr = run_main(mod, [
            "--code", "口令", "--apply", "--user-said", "领取", "--out", out_path,
        ])
        assert code == 2
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is False and data["applied"] is False and data["requestSent"] is True
        assert any("已经领取过" in x for x in data["errors"])

        out_path = os.path.join(td, "mismatch.json")
        install_fake_api(mod, [{
            "ok": True, "sent": True, "ci": 9, "response": {"r": 1}, "bonus": None,
            "items": [{"type": 138, "id": 90, "name": "微灵星元", "expected": 30000,
                       "before": 50, "after": 50, "delta": 0, "matched": False}],
        }])
        code, stdout, stderr = run_main(mod, [
            "--code", "口令", "--expect", "138:90:30000", "--apply",
            "--user-said", "领取", "--out", out_path,
        ])
        assert code == 2
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is False and data["applied"] is True
        assert any("写后回读校验失败" in x for x in data["errors"])

        out_path = os.path.join(td, "timeout.json")
        fake_client = install_fake_api(mod, [{
            "ok": False, "sent": True, "timeout": True, "error": "等待口令回包超时",
        }])
        code, stdout, stderr = run_main(mod, [
            "--code", "口令", "--apply", "--user-said", "领取", "--out", out_path,
        ])
        assert code == 2 and len(fake_client.calls) == 1  # 超时也不自动重试
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is False and data["requestSent"] is True and data["applied"] is False
        assert any("禁止自动重试" in x for x in data["errors"])

        # 超时但同一求值内已轮询到库存增量：回读确认成功并计数
        out_path = os.path.join(td, "timeout-confirmed.json")
        install_fake_api(mod, [{
            "ok": False, "sent": True, "timeout": True, "error": "等待口令回包超时",
            "items": [{"type": 138, "id": 90, "name": "微灵星元", "expected": 30000,
                       "before": 50, "after": 30050, "delta": 30000, "matched": True}],
        }])
        code, stdout, stderr = run_main(mod, [
            "--code", "口令", "--expect", "138:90:30000", "--apply",
            "--user-said", "领取", "--out", out_path,
        ])
        assert code == 0, (code, stdout, stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["applied"] is True
        assert data["writeAttempted"] == 1 and data["writeOk"] == 0
        assert data["ambiguousWrite"] == 1 and data["ambiguousConfirmedWrite"] == 1
        assert data["ambiguousPendingWrite"] == 0
        assert data["verifiedByReadback"] is True and data["verdict"]["status"] == "confirmed-by-readback"


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-password-exchange 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
