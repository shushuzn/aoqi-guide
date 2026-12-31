#!/usr/bin/env python3
"""aoqi-mail.py 邮件/离线附件接口包装测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-mail.py")
    spec = importlib.util.spec_from_file_location("aoqi_mail_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def raw_mail(li, *, rd=False, gt=False, gf="4:974:1", title=None, sn="系统"):
    return {
        "li": li, "sn": sn, "tt": title if title is not None else f"邮件{li}",
        "ct": "正文", "st": 1767000000000 + li, "rd": rd, "gt": gt, "gf": gf,
    }


def raw_state(mails=None):
    if mails is None:
        mails = [
            raw_mail(1, rd=False, gt=False, title="补偿邮件"),
            raw_mail(2, rd=True, gt=False, gf="138:90:1500?8:2:1_8:3:5", title="更新补偿"),
            raw_mail(3, rd=True, gt=False, gf="", title="公告"),
            raw_mail(4, rd=False, gt=True, title="已领附件"),
        ]
    return {"al": mails}


def test_parse_gift_and_normalize():
    mod = load_mod()
    g = mod.parse_gift("4:974:1#138:90:1500?8:2:1_8:3:5")
    assert g["raw"].startswith("4:974:1#")
    assert g["unparsed"] == []
    assert len(g["items"]) == 4
    assert g["items"][0] == {"type": 4, "id": 974, "num": 1, "raw": "4:974:1"}
    assert g["items"][2]["compensation"] is True
    assert mod.parse_gift("")["items"] == []
    bad = mod.parse_gift("4:974:1#oops#1:x:2")
    assert len(bad["items"]) == 1 and bad["unparsed"] == ["oops", "1:x:2"]

    st = mod.normalize_mail_state(raw_state())
    assert st["count"] == 4
    assert st["unreadCount"] == 2
    assert st["claimableCount"] == 2
    assert st["unclaimedGiftCount"] == 2
    assert st["deletableCount"] == 1  # 仅 li=3 已读且无附件
    m1 = mod._mail_by_id(st, 1)
    assert m1["claimable"] is True and m1["hasUnclaimedGift"] is True
    m2 = mod._mail_by_id(st, 2)
    assert m2["giftItems"][1]["compensation"] is True
    assert mod._mail_by_id(st, 3)["deletable"] is True
    assert mod._mail_by_id(st, 4)["claimable"] is False

    # 缺 al 视为空邮箱；未知字段状态标 unknown
    assert mod.normalize_mail_state({})["count"] == 0
    unk = mod.normalize_mail_state({"al": [{"li": 9, "gf": "4:1:1"}]})
    assert unk["mails"][0]["gotten"] is None and unk["unknownStateCount"] == 1
    bad_mail = mod.normalize_mail_state({"al": [raw_mail(5, gf="bad")]})
    assert bad_mail["mails"][0]["giftUnparsed"] == ["bad"]
    try:
        mod.normalize_mail_state({"al": [{"tt": "无编号"}]})
        raise AssertionError("应当报错")
    except RuntimeError as e:
        assert "li" in str(e)
    print("  ok  附件解析与邮件状态归一化")


def test_plans():
    mod = load_mod()
    st = mod.normalize_mail_state(raw_state())

    p = mod.make_claim_plan(st)
    assert p["allowed"] is True and p["needsWrite"] is True
    assert [x["letterId"] for x in p["targets"]] == [1, 2]
    assert len(p["chunks"]) == 1
    assert p["chunks"][0]["payload"] == {"lis": "1,2"}
    assert p["chunks"][0]["withCi"] is True

    explicit = mod.make_claim_plan(st, [2])
    assert explicit["allowed"] is True and [x["letterId"] for x in explicit["targets"]] == [2]
    for ids, needle in (([99], "找不到"), ([3], "没有附件"), ([4], "已领取")):
        bad = mod.make_claim_plan(st, ids)
        assert bad["allowed"] is False and any(needle in x for x in bad["blockedReasons"])

    # 状态未知/附件格式无法解析时阻断默认领取
    unk_state = mod.normalize_mail_state({"al": [{"li": 9, "gf": "4:1:1"}]})
    p_unk = mod.make_claim_plan(unk_state)
    assert p_unk["allowed"] is False and any("状态未知" in x for x in p_unk["blockedReasons"])
    bad_state = mod.normalize_mail_state({"al": [raw_mail(5, gf="bad")]})
    p_bad = mod.make_claim_plan(bad_state)
    assert p_bad["allowed"] is False and any("无法解析" in x for x in p_bad["blockedReasons"])
    empty = mod.make_claim_plan(mod.normalize_mail_state({"al": []}))
    assert empty["allowed"] is False and any("没有可领取" in x for x in empty["blockedReasons"])

    # 超过 100 封拆批
    many = mod.normalize_mail_state({"al": [raw_mail(i) for i in range(1, 102)]})
    pmany = mod.make_claim_plan(many)
    assert [len(c["mailIds"]) for c in pmany["chunks"]] == [100, 1]

    pr = mod.make_read_plan(st)
    assert pr["allowed"] is True and [x["letterId"] for x in pr["items"]] == [1, 4]
    assert mod.make_read_plan(st, [2])["allowed"] is False
    assert mod.make_read_plan(st, [1])["allowed"] is True

    pd = mod.make_delete_plan(st)
    assert pd["allowed"] is True and [x["letterId"] for x in pd["targets"]] == [3]
    assert any("未读" in x for x in mod.make_delete_plan(st, [1])["blockedReasons"])
    assert any("未领取" in x for x in mod.make_delete_plan(st, [2])["blockedReasons"])
    assert mod.make_delete_plan(st, [3])["allowed"] is True
    # 删除超过 40 封拆批
    del_many = mod.normalize_mail_state({"al": [raw_mail(i, rd=True, gt=True) for i in range(1, 43)]})
    pdel = mod.make_delete_plan(del_many)
    assert [len(c["mailIds"]) for c in pdel["chunks"]] == [40, 2]
    print("  ok  领取/已读/删除计划、阻断与分批")


def test_response_error_and_js():
    mod = load_mod()
    assert mod._response_error({"r": 1}, "claim") is None
    assert mod._response_error({}, "claim") is None
    assert "黑暗力量" in mod._response_error({"$": "1-1000"}, "claim")
    assert "最大拥有量" in mod._response_error({"r": 13}, "claim")
    assert "昵称卡" in mod._response_error({"r": 17}, "claim")
    assert "没有奖励" in mod._response_error({"r": 10}, "claim")
    assert "r=0" in mod._response_error({"r": 0}, "claim")
    assert "超时" in mod._response_error({"__timeout": True}, "claim")
    err = mod._response_error({"r": 1, "$": 2}, "claim")
    assert err is not None and "服务端异常" in err
    assert mod._response_error({"r": 1, "$": "3--117"}, "claim") is None
    assert mod._response_error({"r": 1}, "delete") is None
    assert mod._response_error({"r": 0}, "delete") is not None
    assert mod._response_error({"r": 0}, "read") is None
    assert mod.normalize_mail_state({"al": [], "r": 1, "$": "3--117"})["mails"] == []
    try:
        mod.normalize_mail_state({"al": [], "r": 1, "$": "1-1000"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    js = mod.build_read_js()
    assert "62_2" in js and "MailBoxExtension" in js
    wjs = mod.build_xt_js(mod.MAIL_EXT, "62_6", {"lis": "1,2"}, with_change_set=True)
    assert "62_6" in wjs and '"withCi": true' in wjs and "getNewChangeSetId" in wjs
    print("  ok  回包判定与 JS 构造")


def test_live_claim_read_delete():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "mail.json")

    class FakeClient:
        state = None
        calls = []
        claim_partial = False
        claim_error = None
        claim_no_flip = False
        claim_dollar_flip = False
        delete_no_remove = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "xt('62_2'" in js:
                self.calls.append(("read",))
                return {"ok": True, "mail": json.loads(json.dumps(self.state))}
            m = re.search(r"const cfg = (\{.*?\});\n", js)
            if not m:
                raise AssertionError("无法解析写请求: " + js[:200])
            cfg = json.loads(m.group(1))
            cmd = cfg["cmd"]
            payload = cfg["payload"]
            if cmd == "62_6":
                ids = [int(x) for x in str(payload["lis"]).split(",")]
                self.calls.append(("claim", ids, bool(cfg["withCi"])))
                if self.claim_error is not None:
                    if self.claim_error == "$" and self.claim_dollar_flip:
                        for mail in self.state["al"]:
                            if mail["li"] in ids:
                                mail["gt"] = True
                    return {"r": self.claim_error} if self.claim_error != "$" else {"$": "1-1000"}
                done = ids[:1] if self.claim_partial else ids
                if not self.claim_no_flip:
                    for mail in self.state["al"]:
                        if mail["li"] in done:
                            mail["gt"] = True
                return {"lis": ",".join(str(x) for x in done), "ra": not self.claim_partial}
            if cmd == "62_4":
                self.calls.append(("read_mark", payload["li"]))
                for mail in self.state["al"]:
                    if mail["li"] == payload["li"]:
                        mail["rd"] = True
                return {"r": 1}
            if cmd == "62_3":
                ids = [int(x) for x in str(payload["lis"]).split(",")]
                self.calls.append(("delete", ids))
                if not self.delete_no_remove:
                    self.state["al"] = [m for m in self.state["al"] if m["li"] not in ids]
                return {"r": 1, "lis": ",".join(str(x) for x in ids)}
            raise AssertionError("unexpected cmd " + cmd)

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, **flags):
        FakeClient.calls = []
        FakeClient.claim_partial = flags.get("claim_partial", False)
        FakeClient.claim_error = flags.get("claim_error")
        FakeClient.claim_no_flip = flags.get("claim_no_flip", False)
        FakeClient.claim_dollar_flip = flags.get("claim_dollar_flip", False)
        FakeClient.delete_no_remove = flags.get("delete_no_remove", False)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    # info 只读
    FakeClient.state = raw_state()
    rc, data = run(["--op", "info"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["count"] == 4 and data["summary"]["claimableCount"] == 2

    # claim 预览
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["targets"] == 2 and data["summary"]["wouldWrite"] is True

    # claim 写入：初始读 + 写前重读 + 62_6(ci) + 回读
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取邮件"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [("read",), ("read",), ("claim", [1, 2], True), ("read",)]
    assert data["verifiedClaimedIds"] == [1, 2]
    assert all(m["gotten"] for m in data["stateAfter"]["mails"] if m["letterId"] in (1, 2))

    # 指定单封
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim", "--mail-ids", "2", "--apply", "--user-said", "领2"])
    assert rc == 0 and data["verifiedClaimedIds"] == [2]
    assert FakeClient.calls[2][1] == [2]

    # 部分领取（物品上限）：明确失败停，不重试
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取邮件"], claim_partial=True)
    assert rc == 1 and data["ok"] is False and data["partial"] is True
    assert data["verified"] is False and data["verifiedClaimedIds"] == [1]
    assert any("仅领取部分" in x for x in data["errors"])
    assert sum(1 for c in FakeClient.calls if c[0] == "claim") == 1

    # 服务端错误 r=13：不回读、不重试
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取邮件"], claim_error=13)
    assert rc == 1 and data["ok"] is False
    assert any("最大拥有量" in x for x in data["errors"])
    assert FakeClient.calls == [("read",), ("read",), ("claim", [1, 2], True)]

    # 回包带 $ 但写后状态已领取：回读确认成功并计数
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取邮件"],
                   claim_error="$", claim_dollar_flip=True)
    assert rc == 0 and data["ok"] is True and data["verified"] is True
    assert data["writeAttempted"] == 1 and data["writeOk"] == 0
    assert data["ambiguousWrite"] == 1 and data["ambiguousConfirmedWrite"] == 1
    assert data["ambiguousPendingWrite"] == 0
    assert data["verifiedByReadback"] is True
    assert data["writes"][0]["verifiedByReadback"] is True

    # 回读不一致
    FakeClient.state = raw_state()
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取邮件"], claim_no_flip=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])

    # read 预览 + 写入
    FakeClient.state = raw_state()
    rc, data = run(["--op", "read", "--apply", "--user-said", "标已读"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert data["verifiedReadIds"] == [1, 4]
    assert [c for c in FakeClient.calls if c[0] == "read_mark"] == [("read_mark", 1), ("read_mark", 4)]
    assert all(m["read"] for m in data["stateAfter"]["mails"])
    # 指定已读邮件阻断不写入
    FakeClient.state = raw_state()
    rc, data = run(["--op", "read", "--mail-ids", "2", "--apply", "--user-said", "标已读"])
    assert rc == 0 and data.get("blocked") is True
    assert FakeClient.calls == [("read",)]

    # delete 预览 + 写入
    FakeClient.state = raw_state()
    rc, data = run(["--op", "delete"])
    assert rc == 0 and data["summary"]["targets"] == 1
    FakeClient.state = raw_state()
    rc, data = run(["--op", "delete", "--apply", "--user-said", "删除已处理邮件"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert data["verifiedDeletedIds"] == [3]
    assert FakeClient.calls == [("read",), ("read",), ("delete", [3]), ("read",)]
    assert all(m["letterId"] != 3 for m in data["stateAfter"]["mails"])
    # 未读/未领附件阻断
    for ids, needle in (("1", "未读"), ("4", "未读"), ("2", "未领取")):
        FakeClient.state = raw_state()
        rc, data = run(["--op", "delete", "--mail-ids", ids, "--apply", "--user-said", "删除"])
        assert rc == 0 and data.get("blocked") is True
        assert any(needle in x for x in data["plan"]["blockedReasons"]), data["plan"]
    # 回读仍存在
    FakeClient.state = raw_state()
    rc, data = run(["--op", "delete", "--apply", "--user-said", "删除"], delete_no_remove=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])
    print("  ok  领取/已读/删除实时写入门禁、回读与失败即停")


def test_cli_guards():
    mod = load_mod()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "claim", "--apply"]) == 2
        assert mod.main(["--op", "claim", "--mail-ids", "abc"]) == 2
        assert mod.main(["--op", "claim", "--mail-ids", "0"]) == 2
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁、编号校验与仓库外输出约束")


if __name__ == "__main__":
    test_parse_gift_and_normalize()
    test_plans()
    test_response_error_and_js()
    test_live_claim_read_delete()
    test_cli_guards()
    print("aoqi-mail 测试全部通过")
