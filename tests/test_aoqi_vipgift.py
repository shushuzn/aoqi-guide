#!/usr/bin/env python3
"""aoqi-vipgift.py VIP 周/月礼包接口包装测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-vipgift.py")
    spec = importlib.util.spec_from_file_location("aoqi_vipgift_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def raw_state(level=2, weekly_r=1, monthly_r=1, is_vip=True):
    weekly_id = [79, 53, 54, 55, 56, 57, 98][level]
    monthly_id = [58, 58, 58, 58, 58, 58, 99][level]
    return {
        "ok": True, "vipLevel": level, "isVip": is_vip,
        "ids": [weekly_id, monthly_id], "r": [weekly_r, monthly_r],
        "raw": {"ids": [weekly_id, monthly_id], "r": [weekly_r, monthly_r]},
    }


def test_gift_ids_and_normalize():
    mod = load_mod()
    assert mod.gift_ids_for_level(0) == (79, 58)
    assert mod.gift_ids_for_level(1) == (53, 58)
    assert mod.gift_ids_for_level(6) == (98, 99)
    for bad in (-1, 7):
        try:
            mod.gift_ids_for_level(bad)
            raise AssertionError("应当报错")
        except ValueError:
            pass

    st = mod.normalize_state(raw_state(level=2, weekly_r=1, monthly_r=0))
    assert st["vipLevel"] == 2 and st["weekly"]["id"] == 54 and st["monthly"]["id"] == 58
    notice = raw_state(level=2, weekly_r=1, monthly_r=0)
    notice["raw"]["$"] = "3--117"
    assert mod.normalize_state(notice)["vipLevel"] == 2
    bad_dollar = raw_state(level=2, weekly_r=1, monthly_r=0)
    bad_dollar["raw"]["$"] = "1-1000"
    try:
        mod.normalize_state(bad_dollar)
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert st["weekly"]["canClaim"] is True and st["monthly"]["canClaim"] is False
    assert st["monthly"]["eligible"] is True
    summary = mod.summarize_state(st)
    assert summary["claimableGifts"] == ["weekly"]

    level0 = mod.normalize_state(raw_state(level=0, weekly_r=1, monthly_r=1, is_vip=False))
    assert level0["weekly"]["id"] == 79 and level0["monthly"]["id"] == 58
    assert level0["monthly"]["eligible"] is False
    assert "未开通 VIP" in level0["monthly"]["blockReason"]
    assert mod.summarize_state(level0)["claimableGifts"] == ["weekly"]

    for bad_raw in (
        {"ok": False, "error": "boom"},
        {"__timeout": True},
        {"ok": True, "vipLevel": 2, "ids": [54], "r": [1, 0]},
        {"ok": True, "vipLevel": 2, "ids": [54, 59], "r": [1, 0]},
        {"ok": True, "vipLevel": 2, "ids": [54, 58], "r": [1]},
        {"ok": True, "vipLevel": 2, "ids": [54, 58], "r": [1, "bad"]},
    ):
        try:
            mod.normalize_state(bad_raw)
            raise AssertionError("应当报错: %r" % (bad_raw,))
        except RuntimeError:
            pass
    print("  ok  VIP 等级礼包表与状态归一化")


def test_plans_and_response():
    mod = load_mod()
    st = mod.normalize_state(raw_state(level=2, weekly_r=1, monthly_r=1))
    info = mod.make_plan("info", st)
    assert info["allowed"] is True and info["needsWrite"] is False

    p = mod.make_plan("claim", st, "weekly")
    assert p["allowed"] is True and len(p["targets"]) == 1
    assert p["targets"][0]["request"] == {
        "type": "xt", "ext": "GiftBagExtension", "cmd": "33_2",
        "payload": {"id": 54}, "withCi": True,
    }
    both = mod.make_plan("claim", st, "both")
    assert both["allowed"] is True
    assert [t["gift"] for t in both["targets"]] == ["weekly", "monthly"]
    assert both["skipped"] == []

    mixed = mod.normalize_state(raw_state(level=2, weekly_r=1, monthly_r=0))
    both_mixed = mod.make_plan("claim", mixed, "both")
    assert both_mixed["allowed"] is True
    assert [t["gift"] for t in both_mixed["targets"]] == ["weekly"]
    assert any("每月礼包" in x for x in both_mixed["skipped"])

    none = mod.normalize_state(raw_state(level=2, weekly_r=0, monthly_r=0))
    assert mod.make_plan("claim", none, "weekly")["allowed"] is False
    assert mod.make_plan("claim", none, "both")["allowed"] is False
    assert mod.make_plan("claim", st, None)["allowed"] is False
    assert mod.make_claim_plan(st, "bad")["allowed"] is False

    lv0 = mod.normalize_state(raw_state(level=0, weekly_r=1, monthly_r=1, is_vip=False))
    m0 = mod.make_plan("claim", lv0, "monthly")
    assert m0["allowed"] is False and any("未开通 VIP" in x for x in m0["blockedReasons"])
    both0 = mod.make_plan("claim", lv0, "both")
    assert both0["allowed"] is True
    assert [t["gift"] for t in both0["targets"]] == ["weekly"]
    assert any("未开通 VIP" in x for x in both0["skipped"])

    assert mod._response_error({"res": 1, "id": 54}) is None
    assert mod._response_error({}) is None
    assert "res=5" in mod._response_error({"res": 5})
    assert "r=9" in mod._response_error({"r": 9})
    assert "超时" in mod._response_error({"__timeout": True})
    assert "异常" in mod._response_error({"$": "1-1000"})
    assert "异常" in mod._response_error({"r": 1, "$": "1-1000"})
    assert mod._response_error({"r": 1, "$": "3--117"}) is None
    print("  ok  VIP 礼包计划、跳过条件与回包判定")


def test_live_claim():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "vipgift.json")

    class FakeClient:
        level = 2
        weekly_r = 1
        monthly_r = 1
        is_vip = True
        calls = []
        claim_error = None
        claim_no_flip = False
        block_on_replan = False
        read_count = 0

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "'33_3'" in js and "myVipLevel" in js:
                self.calls.append(("read",))
                self.read_count += 1
                if self.block_on_replan and self.read_count == 2:
                    self.weekly_r = 0
                return raw_state(self.level, self.weekly_r, self.monthly_r, self.is_vip)
            m = re.search(r"const cfg = (\{.*?\});\n", js)
            if not m:
                raise AssertionError("无法解析请求: " + js[:200])
            cfg = json.loads(m.group(1))
            if cfg["cmd"] != "33_2":
                raise AssertionError("unexpected cmd " + cfg["cmd"])
            payload = cfg["payload"]
            self.calls.append(("claim", cfg["ext"], payload["id"], cfg["withCi"]))
            if self.claim_error is not None:
                return {"res": self.claim_error}
            if not self.claim_no_flip:
                weekly_id = [79, 53, 54, 55, 56, 57, 98][self.level]
                monthly_id = [58, 58, 58, 58, 58, 58, 99][self.level]
                if payload["id"] == weekly_id:
                    self.weekly_r = 0
                if payload["id"] == monthly_id:
                    self.monthly_r = 0
            return {"res": 1, "id": payload["id"]}

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, **flags):
        FakeClient.calls = []
        FakeClient.claim_error = flags.get("claim_error")
        FakeClient.claim_no_flip = flags.get("claim_no_flip", False)
        FakeClient.block_on_replan = flags.get("block_on_replan", False)
        FakeClient.read_count = 0
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "info"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["vipLevel"] == 2 and data["summary"]["claimableGifts"] == ["weekly", "monthly"]

    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "claim", "--gift", "weekly"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["wouldWrite"] is True and data["summary"]["targetGifts"] == ["weekly"]

    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "claim", "--gift", "weekly", "--apply", "--user-said", "领取VIP周礼包"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",), ("claim", "GiftBagExtension", 54, True), ("read",),
    ]
    assert data["verification"]["items"] == [{
        "gift": "weekly", "name": "VIP每周礼包", "giftId": 54,
        "checkBefore": 1, "checkAfter": 0,
    }]
    assert data["stateAfter"]["weekly"]["canClaim"] is False
    assert data["stateAfter"]["monthly"]["canClaim"] is True

    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "claim", "--gift", "both", "--apply", "--user-said", "领取VIP周月礼包"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",),
        ("read",), ("claim", "GiftBagExtension", 54, True), ("read",),
        ("read",), ("claim", "GiftBagExtension", 58, True), ("read",),
    ]
    assert [x["gift"] for x in data["verification"]["items"]] == ["weekly", "monthly"]
    assert data["summary"]["claimedCount"] == 2
    assert data["stateAfter"]["weekly"]["canClaim"] is False
    assert data["stateAfter"]["monthly"]["canClaim"] is False

    # 未开通 VIP：monthly 被阻断，both 只领 weekly
    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 0, 1, 1, False
    rc, data = run(["--op", "claim", "--gift", "monthly", "--apply", "--user-said", "领取VIP月礼包"])
    assert rc == 0 and data.get("blocked") is True and FakeClient.calls == [("read",)]
    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 0, 1, 1, False
    rc, data = run(["--op", "claim", "--gift", "both", "--apply", "--user-said", "领取VIP礼包"])
    assert rc == 0 and data["verified"] is True
    assert [x["gift"] for x in data["verification"]["items"]] == ["weekly"]
    assert FakeClient.calls == [
        ("read",), ("read",), ("claim", "GiftBagExtension", 79, True), ("read",),
    ]

    # 写前重读阻断：预览可领，重读时已不可领
    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "claim", "--gift", "weekly", "--apply", "--user-said", "领取VIP周礼包"],
                   block_on_replan=True)
    assert rc == 1 and any("写前重读阻断" in x for x in data["errors"])
    assert FakeClient.calls == [("read",), ("read",)]

    # 服务端返回 res=5：失败即停，不继续回读、不重试
    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "claim", "--gift", "weekly", "--apply", "--user-said", "领取VIP周礼包"],
                   claim_error=5)
    assert rc == 1 and data["applied"] is False and any("res=5" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",), ("claim", "GiftBagExtension", 54, True),
    ]

    # 回读未变化：失败即停
    FakeClient.level, FakeClient.weekly_r, FakeClient.monthly_r, FakeClient.is_vip = 2, 1, 1, True
    rc, data = run(["--op", "claim", "--gift", "weekly", "--apply", "--user-said", "领取VIP周礼包"],
                   claim_no_flip=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",), ("claim", "GiftBagExtension", 54, True), ("read",),
    ]
    print("  ok  VIP 礼包实时领取门禁、回读与失败即停")


def test_read_js_waits_for_vip_service():
    mod = load_mod()
    js = mod.build_read_js(8000)
    assert "setTimeout(waitVip, 200)" in js
    assert "typeof vs.init === 'function'" in js
    assert "VipService 未就绪或 myVipLevel 未知" in js
    print("  ok  VIP 读取等待 VipService 就绪并尝试 init")


def test_cli_guards():
    mod = load_mod()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "claim", "--gift", "weekly", "--apply"]) == 2
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


if __name__ == "__main__":
    test_gift_ids_and_normalize()
    test_plans_and_response()
    test_live_claim()
    test_read_js_waits_for_vip_service()
    test_cli_guards()
    print("aoqi-vipgift 测试全部通过")