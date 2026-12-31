#!/usr/bin/env python3
"""aoqi-pet-basic.py 精灵基础操作接口包装测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-pet-basic.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_basic_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def raw_pets():
    return [
        {"id": 1, "raceId": 101, "baseName": "精灵一", "name": "精灵一", "customName": "",
         "level": 100, "curHp": 800, "maxHp": 1000, "isRentPet": False},
        {"id": 2, "raceId": 102, "baseName": "精灵二", "name": "老名字", "customName": "老名字",
         "level": 50, "curHp": 0, "maxHp": 2000, "isRentPet": False},
        {"id": 3, "raceId": 103, "baseName": "租借宠", "name": "租借宠", "customName": "",
         "level": 100, "curHp": 1, "maxHp": 1000, "isRentPet": True},
    ]


def raw_state(**over):
    st = {
        "ok": True, "pets": raw_pets(), "followPetId": 2,
        "gold": 100, "isVip": False, "vipAnniversary": False,
    }
    st.update(over)
    return st


def test_cost_and_normalize():
    mod = load_mod()
    assert mod.heal_cost_for_pet(100, 800, 1000) == 8
    assert mod.heal_cost_for_pet(50, 0, 2000) == 20
    assert mod.heal_cost_for_pet(100, 1000, 1000) == 0
    assert mod.heal_cost_for_pet(100, None, 1000) is None
    assert mod.heal_cost_for_pet(100, 0, 0) is None

    st = mod.normalize_state(raw_state())
    assert st["count"] == 3 and st["nonRentCount"] == 2
    assert st["injuredCount"] == 2
    assert [p["id"] for p in st["injured"]] == [1, 2]
    assert st["totalHealCost"] == 28
    assert st["unknownHpIds"] == []
    assert mod._pet_by_id(st, 3)["injured"] is False
    assert st["followPetId"] == 2

    unknown = mod.normalize_state(raw_state(pets=[
        {"id": 9, "raceId": 1, "name": "未知血量", "level": 10, "curHp": None, "maxHp": 100},
    ], followPetId=None))
    assert unknown["unknownHpIds"] == [9] and unknown["followKnown"] is False
    try:
        mod.normalize_state({"ok": False, "error": "boom"})
        raise AssertionError("应当报错")
    except RuntimeError as e:
        assert "boom" in str(e)
    print("  ok  治疗费用公式与状态归一化")


def test_plans():
    mod = load_mod()
    st = mod.normalize_state(raw_state())

    p = mod.make_heal_plan(st)
    assert p["allowed"] is True and p["mode"] == "gold" and p["cost"] == 28
    assert p["request"] == {
        "type": "xt", "ext": "PJXExtension", "cmd": "2_1_17", "payload": None,
    }
    assert len(p["targets"]) == 2

    poor = mod.make_heal_plan(mod.normalize_state(raw_state(gold=10)))
    assert poor["allowed"] is False and any("金币不足" in x for x in poor["blockedReasons"])
    unknown_gold = mod.make_heal_plan(mod.normalize_state(raw_state(gold=None)))
    assert unknown_gold["allowed"] is False and any("金币余额未知" in x for x in unknown_gold["blockedReasons"])

    vip = mod.make_heal_plan(mod.normalize_state(raw_state(isVip=True, gold=0)))
    assert vip["allowed"] is True and vip["mode"] == "vipQiQi"
    assert vip["request"] == {
        "type": "xt", "ext": "QiQiExtension", "cmd": "27_4", "payload": {},
    }
    anniv = mod.make_heal_plan(mod.normalize_state(raw_state(vipAnniversary=True, gold=0)))
    assert anniv["allowed"] is True and anniv["mode"] == "vipAnniversary"
    assert anniv["request"]["cmd"] == "2_1_17"
    unk_vip = mod.make_heal_plan(mod.normalize_state(raw_state(isVip=None, vipAnniversary=False)))
    assert unk_vip["allowed"] is False and any("VIP 状态未知" in x for x in unk_vip["blockedReasons"])

    full_state = mod.normalize_state(raw_state(pets=[
        {"id": 1, "raceId": 1, "name": "满血", "level": 1, "curHp": 10, "maxHp": 10},
    ]))
    full = mod.make_heal_plan(full_state)
    assert full["allowed"] is False and any("满血" in x for x in full["blockedReasons"])
    unk_hp = mod.normalize_state(raw_state(pets=[
        {"id": 9, "raceId": 1, "name": "未知血量", "level": 10, "curHp": None, "maxHp": 100},
    ]))
    assert mod.make_heal_plan(unk_hp)["allowed"] is False

    f = mod.make_follow_plan(st, 1)
    assert f["allowed"] is True and f["request"]["payload"] == {"id": 1}
    assert mod.make_follow_plan(st, 2)["allowed"] is False
    assert mod.make_follow_plan(st, 99)["allowed"] is False
    assert mod.make_follow_plan(st, 3)["allowed"] is False
    cancel = mod.make_follow_plan(st, 0)
    assert cancel["allowed"] is True and cancel["request"]["payload"] == {"id": 0}
    assert mod.make_follow_plan(st, None)["allowed"] is False
    st_no_follow = mod.normalize_state(raw_state(followPetId=0))
    assert mod.make_follow_plan(st_no_follow, 0)["allowed"] is False

    r = mod.make_rename_plan(st, 1, "新名字")
    assert r["allowed"] is True and r["request"]["payload"] == {"petId": 1, "name": "新名字"}
    assert r["nameBefore"] == "精灵一"
    assert mod.make_rename_plan(st, 1, "精灵一")["allowed"] is False
    assert mod.make_rename_plan(st, 2, "老名字")["allowed"] is False
    for bad_name in ("", "   ", "a\nb", "a\tb", " 空格", "x" * 41):
        assert mod.make_rename_plan(st, 1, bad_name)["allowed"] is False, bad_name
    assert mod.make_rename_plan(st, 99, "新名")["allowed"] is False
    assert mod.make_rename_plan(st, 3, "新名")["allowed"] is False
    print("  ok  治疗/跟随/改名计划与阻断条件")


def test_response_error_and_view():
    mod = load_mod()
    assert mod._response_error({"r": 1}, "rename") is None
    assert mod._response_error({}, "rename") is None
    assert "违规字符" in mod._response_error({"r": 6}, "rename")
    assert "改名失败" in mod._response_error({"r": 0}, "rename")
    assert mod._response_error({"r": 1}, "heal") is None
    assert "超时" in mod._response_error({"__timeout": True}, "heal")
    assert mod._response_error({"r": 1}, "follow") is None
    err = mod._response_error({"r": 1, "$": 2}, "heal")
    assert err is not None and "服务端异常" in err
    assert mod._response_error({"r": 1, "$": "3--117"}, "heal") is None
    pet = mod.parse_view_pet({"p": {"id": 1, "n": "base", "customName": "新名", "chp": 100}})
    assert mod.parse_view_pet({"p": {"id": 1, "n": "base"}, "$": "3--117"})["id"] == 1
    try:
        mod.parse_view_pet({"p": {"id": 1}, "$": "1-100"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert mod.pet_display_name(pet) == "新名"
    assert mod.pet_display_name({"n": "base"}) == "base"
    try:
        mod.parse_view_pet({"__timeout": True})
        raise AssertionError("应当报错")
    except RuntimeError as e:
        assert "超时" in str(e)
    print("  ok  回包判定与单只精灵回读解析")


def test_live_heal_follow_rename():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "pet-basic.json")

    class FakeClient:
        state = None
        calls = []
        heal_no_flip = False
        follow_no_change = False
        rename_error = None
        rename_no_flip = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "PetDataService" in js and "getCurFollowPetId" in js:
                self.calls.append(("read",))
                pets = []
                for p in self.state["pets"]:
                    q = dict(p)
                    q["name"] = q.get("customName") or q.get("baseName") or ""
                    pets.append(q)
                return {
                    "ok": True, "pets": pets,
                    "followPetId": self.state["followPetId"],
                    "gold": self.state["gold"],
                    "isVip": self.state["isVip"],
                    "vipAnniversary": self.state["vipAnniversary"],
                }
            m = re.search(r"const cfg = (\{.*?\});\n", js)
            if not m:
                raise AssertionError("无法解析请求: " + js[:200])
            cfg = json.loads(m.group(1))
            cmd, ext, payload = cfg["cmd"], cfg["ext"], cfg["payload"]
            if cmd == "2_1_17":
                self.calls.append(("heal", ext, payload))
                if not self.heal_no_flip:
                    for p in self.state["pets"]:
                        if not p.get("isRentPet"):
                            p["curHp"] = p["maxHp"]
                return {}
            if cmd == "27_4":
                self.calls.append(("heal_vip", ext, payload))
                if not self.heal_no_flip:
                    for p in self.state["pets"]:
                        if not p.get("isRentPet"):
                            p["curHp"] = p["maxHp"]
                return {"r": 1}
            if cmd == "2_1_12":
                self.calls.append(("follow", payload))
                if not self.follow_no_change:
                    self.state["followPetId"] = payload["id"]
                return {"fpid": payload["id"]}
            if cmd == "2_1_30":
                self.calls.append(("rename", payload))
                if self.rename_error is not None:
                    return {"r": self.rename_error}
                if not self.rename_no_flip:
                    for p in self.state["pets"]:
                        if p["id"] == payload["petId"]:
                            p["customName"] = payload["name"]
                return {"r": 1}
            if cmd == "2_1_R":
                self.calls.append(("view", payload["pi"]))
                target = [p for p in self.state["pets"] if p["id"] == payload["pi"]][0]
                return {"p": {
                    "id": target["id"], "n": target["baseName"],
                    "customName": target.get("customName", ""), "chp": target["curHp"],
                }}
            raise AssertionError("unexpected cmd " + cmd)

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, **flags):
        FakeClient.calls = []
        FakeClient.heal_no_flip = flags.get("heal_no_flip", False)
        FakeClient.follow_no_change = flags.get("follow_no_change", False)
        FakeClient.rename_error = flags.get("rename_error")
        FakeClient.rename_no_flip = flags.get("rename_no_flip", False)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    # info
    FakeClient.state = raw_state()
    rc, data = run(["--op", "info"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["injuredCount"] == 2 and data["summary"]["totalHealCost"] == 28

    # heal 预览不发写
    FakeClient.state = raw_state()
    rc, data = run(["--op", "heal"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["wouldWrite"] is True and data["summary"]["cost"] == 28

    # heal 非 VIP 写入：重读 + 2_1_17(null) + 逐只 view + 最终读
    FakeClient.state = raw_state()
    rc, data = run(["--op", "heal", "--apply", "--user-said", "治疗精灵"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",), ("heal", "PJXExtension", None),
        ("view", 1), ("view", 2), ("read",),
    ]
    assert [p["id"] for p in data["verification"]["pets"]] == [1, 2]
    assert all(p["hpAfter"] == p["maxHp"] for p in data["verification"]["pets"])
    assert data["stateAfter"]["injuredCount"] == 0

    # 金币不足阻断不写入
    FakeClient.state = raw_state(gold=5)
    rc, data = run(["--op", "heal", "--apply", "--user-said", "治疗精灵"])
    assert rc == 0 and data.get("blocked") is True and FakeClient.calls == [("read",)]

    # VIP 走 QiQiExtension 27_4
    FakeClient.state = raw_state(isVip=True, gold=0)
    rc, data = run(["--op", "heal", "--apply", "--user-said", "治疗精灵"])
    assert rc == 0 and data["verified"] is True
    assert FakeClient.calls[2] == ("heal_vip", "QiQiExtension", {})
    assert data["verification"]["mode"] == "vipQiQi"

    # VIP 周年非 VIP 直接 2_1_17
    FakeClient.state = raw_state(vipAnniversary=True, gold=0)
    rc, data = run(["--op", "heal", "--apply", "--user-said", "治疗精灵"])
    assert rc == 0 and data["verified"] is True
    assert FakeClient.calls[2] == ("heal", "PJXExtension", None)
    assert data["verification"]["mode"] == "vipAnniversary"

    # 治疗未生效：回读失败
    FakeClient.state = raw_state()
    rc, data = run(["--op", "heal", "--apply", "--user-said", "治疗精灵"], heal_no_flip=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])

    # follow 预览 + 写入 + 取消
    FakeClient.state = raw_state()
    rc, data = run(["--op", "follow", "--pet-id", "1", "--apply", "--user-said", "跟随精灵一"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",), ("follow", {"id": 1}), ("read",),
    ]
    assert data["verification"]["followAfter"] == 1
    FakeClient.state = raw_state()
    rc, data = run(["--op", "follow", "--pet-id", "0", "--apply", "--user-said", "取消跟随"])
    assert rc == 0 and data["verification"]["followAfter"] == 0
    # 回读不一致
    FakeClient.state = raw_state()
    rc, data = run(["--op", "follow", "--pet-id", "1", "--apply", "--user-said", "跟随"],
                   follow_no_change=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])

    # rename 预览 + 写入 + 回读
    FakeClient.state = raw_state()
    rc, data = run(["--op", "rename", "--pet-id", "1", "--name", "新名字"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["wouldWrite"] is True
    FakeClient.state = raw_state()
    rc, data = run(["--op", "rename", "--pet-id", "1", "--name", "新名字",
                    "--apply", "--user-said", "改名"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",), ("rename", {"petId": 1, "name": "新名字"}),
        ("view", 1), ("read",),
    ]
    assert data["verification"]["nameAfter"] == "新名字"
    assert data["stateAfter"]["pets"][0]["name"] == "新名字"

    # 违规名称 r=6：不回读不重试
    FakeClient.state = raw_state()
    rc, data = run(["--op", "rename", "--pet-id", "1", "--name", "坏名字",
                    "--apply", "--user-said", "改名"], rename_error=6)
    assert rc == 1 and data["ok"] is False
    assert any("违规字符" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",), ("rename", {"petId": 1, "name": "坏名字"}),
    ]

    # 回读名称未变化
    FakeClient.state = raw_state()
    rc, data = run(["--op", "rename", "--pet-id", "1", "--name", "新名字",
                    "--apply", "--user-said", "改名"], rename_no_flip=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])
    print("  ok  治疗/跟随/改名实时写入门禁、回读与失败即停")


def test_cli_guards():
    mod = load_mod()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "heal", "--apply"]) == 2
        assert mod.main(["--op", "follow", "--pet-id", "1", "--apply"]) == 2
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


if __name__ == "__main__":
    test_cost_and_normalize()
    test_plans()
    test_response_error_and_view()
    test_live_heal_follow_rename()
    test_cli_guards()
    print("aoqi-pet-basic 测试全部通过")