#!/usr/bin/env python3
"""aoqi-multiform.py 精灵多形态切换接口包装测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-multiform.py")
    spec = importlib.util.spec_from_file_location("aoqi_multiform_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FORM_GROUPS = {
    3095: [3095, 3096],
    3096: [3095, 3096],
    7611: [7611, 7612, 7613, 7614],
    7612: [7611, 7612, 7613, 7614],
    7613: [7611, 7612, 7613, 7614],
    7614: [7611, 7612, 7613, 7614],
}
FORM_NAMES = {
    "3095": "初始形态",
    "3096": "进阶形态",
    "7611": "形态一",
    "7612": "形态二",
    "7613": "形态三",
    "7614": "形态四",
}


def base_pet(pet_id, race_id, name, **over):
    forms = list(FORM_GROUPS.get(race_id, []))
    names = {str(rid): FORM_NAMES.get(str(rid), "") for rid in forms}
    pet = {
        "id": pet_id, "raceId": race_id, "name": name, "baseName": name,
        "customName": "", "level": 100, "isRentPet": False,
        "forms": forms, "formNames": names,
    }
    pet.update(over)
    return pet


def raw_state(**over):
    st = {
        "ok": True,
        "pets": [
            base_pet(1, 3095, "精灵一"),
            base_pet(2, 7611, "精灵二"),
            base_pet(3, 1234, "无多形态"),
            base_pet(4, 3095, "租借精灵", isRentPet=True),
            base_pet(5, 3095, "单形态", forms=[3095], formNames={"3095": "初始形态"}),
        ],
    }
    st.update(over)
    return st


def test_normalize_and_plan():
    mod = load_mod()
    st = mod.normalize_state(raw_state())
    assert st["count"] == 5 and st["multiFormCount"] == 3
    assert mod._pet_by_id(st, 1)["forms"] == [3095, 3096]
    assert mod._pet_by_id(st, 2)["formNames"]["7614"] == "形态四"
    assert mod._pet_by_id(st, 3)["multiForm"] is False

    p = mod.make_switch_plan(st, 1, 3096)
    assert p["allowed"] is True and p["needsWrite"] is True
    assert p["request"] == {
        "type": "xt", "ext": "PetSkinExtension", "cmd": "1020_1_0",
        "payload": {"pi": 1, "ti": 3096},
    }
    assert p["raceIdBefore"] == 3095 and p["targetRaceId"] == 3096
    assert p["targetName"] == "进阶形态" and p["group"] == [3095, 3096]

    assert mod.make_switch_plan(st, None, 3096)["allowed"] is False
    assert mod.make_switch_plan(st, 1, None)["allowed"] is False
    assert mod.make_switch_plan(st, 0, 3096)["allowed"] is False
    assert mod.make_switch_plan(st, 1, 0)["allowed"] is False
    assert mod.make_switch_plan(st, 99, 3096)["allowed"] is False
    assert mod.make_switch_plan(st, 4, 3096)["allowed"] is False
    assert mod.make_switch_plan(st, 3, 3096)["allowed"] is False
    single = mod.make_switch_plan(st, 5, 3096)
    assert single["allowed"] is False and any("没有可切换形态" in x for x in single["blockedReasons"])
    other_group = mod.make_switch_plan(st, 1, 7612)
    assert other_group["allowed"] is False and any("不属于" in x for x in other_group["blockedReasons"])
    current = mod.make_switch_plan(st, 1, 3095)
    assert current["allowed"] is False and any("已是目标形态" in x for x in current["blockedReasons"])
    assert mod.normalize_state(raw_state(pets=[
        {"id": 9, "raceId": 3095, "name": "未知形态配置", "forms": None},
    ]))["pets"][0]["forms"] == []
    try:
        mod.normalize_state({"ok": False, "error": "boom"})
        raise AssertionError("应当报错")
    except RuntimeError as e:
        assert "boom" in str(e)
    print("  ok  状态归一化与切换计划阻断条件")


def test_response_and_view():
    mod = load_mod()
    assert mod._response_error({"r": 1}) is None
    assert mod._response_error({}) is None
    assert mod._response_error({"r": 0}) is None
    assert "r=7" in mod._response_error({"r": 7})
    assert "超时" in mod._response_error({"__timeout": True})
    assert "异常" in mod._response_error({"$": "1-100"})
    assert "异常" in mod._response_error({"r": 1, "$": "1-100"})
    assert mod._response_error({"r": 1, "$": "3--117"}) is None
    view = mod.parse_view_pet({"p": {"id": 1, "r": 3096, "n": "进阶形态", "customName": "改名"}})
    assert mod.pet_view_race_id(view) == 3096
    assert mod.parse_view_pet({"p": {"id": 1, "r": 3096}, "$": "3--117"})["id"] == 1
    try:
        mod.parse_view_pet({"p": {"id": 1}, "$": "1-100"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert mod.pet_view_name(view) == "改名"
    assert mod.pet_view_race_id({"raceId": 7612}) == 7612
    try:
        mod.parse_view_pet({"__timeout": True})
        raise AssertionError("应当报错")
    except RuntimeError as e:
        assert "超时" in str(e)
    print("  ok  回包判定与单只精灵回读解析")


def test_live_switch():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "multiform.json")

    class FakeClient:
        state = None
        calls = []
        switch_no_flip = False
        switch_error = None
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

        def read_result(self):
            self.read_count += 1
            if self.block_on_replan and self.read_count == 2:
                for p in self.state["pets"]:
                    if p["id"] == 1:
                        p["raceId"] = 3096
            return {
                "ok": True,
                "pets": [dict(p, forms=list(p.get("forms") or []),
                              formNames=dict(p.get("formNames") or {}))
                         for p in self.state["pets"]],
            }

        def eval(self, js):
            if "MultipleFormPetService" in js and "getSwitchPetRaceIds" in js:
                self.calls.append(("read",))
                return self.read_result()
            m = re.search(r"const cfg = (\{.*?\});\n", js)
            if not m:
                raise AssertionError("无法解析请求: " + js[:200])
            cfg = json.loads(m.group(1))
            cmd, ext, payload = cfg["cmd"], cfg["ext"], cfg["payload"]
            if cmd == "1020_1_0":
                self.calls.append(("switch", ext, payload))
                if self.switch_error is not None:
                    return {"r": self.switch_error}
                if not self.switch_no_flip:
                    for p in self.state["pets"]:
                        if p["id"] == payload["pi"]:
                            p["raceId"] = payload["ti"]
                            p["forms"] = list(FORM_GROUPS.get(p["raceId"], []))
                            p["formNames"] = {
                                str(rid): FORM_NAMES.get(str(rid), "") for rid in p["forms"]
                            }
                return {"r": 1}
            if cmd == "2_1_R":
                self.calls.append(("view", payload["pi"]))
                target = [p for p in self.state["pets"] if p["id"] == payload["pi"]][0]
                return {"p": {"id": target["id"], "r": target["raceId"], "n": target["name"]}}
            raise AssertionError("unexpected cmd " + cmd)

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, **flags):
        FakeClient.calls = []
        FakeClient.switch_no_flip = flags.get("switch_no_flip", False)
        FakeClient.switch_error = flags.get("switch_error")
        FakeClient.block_on_replan = flags.get("block_on_replan", False)
        FakeClient.read_count = 0
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    FakeClient.state = raw_state()
    rc, data = run(["--op", "info"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["count"] == 5 and data["summary"]["multiFormCount"] == 3

    FakeClient.state = raw_state()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--target-race-id", "3096"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == [("read",)]
    assert data["summary"]["wouldWrite"] is True and data["summary"]["targetName"] == "进阶形态"

    FakeClient.state = raw_state()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--target-race-id", "3096",
                    "--apply", "--user-said", "切换精灵一为进阶形态"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("switch", "PetSkinExtension", {"pi": 1, "ti": 3096}),
        ("view", 1), ("read",),
    ]
    assert data["verification"]["raceIdAfter"] == 3096
    assert data["verification"]["stateRaceIdAfter"] == 3096
    assert data["stateAfter"]["pets"][0]["raceId"] == 3096
    assert data["stateAfter"]["pets"][0]["formNames"]["3096"] == "进阶形态"

    # 阻断条件（租借/不在组/已是当前形态）不发送写请求
    for args in (
        ["--op", "switch", "--pet-id", "4", "--target-race-id", "3096"],
        ["--op", "switch", "--pet-id", "1", "--target-race-id", "7612"],
        ["--op", "switch", "--pet-id", "1", "--target-race-id", "3095"],
    ):
        FakeClient.state = raw_state()
        rc, data = run(args + ["--apply", "--user-said", "切换形态"])
        assert rc == 0 and data.get("blocked") is True
        assert FakeClient.calls == [("read",)]

    # 写前重读阻断：预览时允许，重读时已是目标形态
    FakeClient.state = raw_state()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--target-race-id", "3096",
                    "--apply", "--user-said", "切换形态"], block_on_replan=True)
    assert rc == 1 and any("写前重读阻断" in x for x in data["errors"])
    assert FakeClient.calls == [("read",), ("read",)]

    # 服务端拒绝：不继续回读、不重试
    FakeClient.state = raw_state()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--target-race-id", "3096",
                    "--apply", "--user-said", "切换形态"], switch_error=7)
    assert rc == 1 and data["ok"] is False and data["applied"] is False
    assert any("r=7" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("switch", "PetSkinExtension", {"pi": 1, "ti": 3096}),
    ]

    # 回读未变化：失败即停
    FakeClient.state = raw_state()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--target-race-id", "3096",
                    "--apply", "--user-said", "切换形态"], switch_no_flip=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("switch", "PetSkinExtension", {"pi": 1, "ti": 3096}),
        ("view", 1), ("read",),
    ]
    print("  ok  多形态实时切换门禁、回读与失败即停")


def test_cli_guards():
    mod = load_mod()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "switch", "--pet-id", "1", "--target-race-id", "3096", "--apply"]) == 2
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


if __name__ == "__main__":
    test_normalize_and_plan()
    test_response_and_view()
    test_live_switch()
    test_cli_guards()
    print("aoqi-multiform 测试全部通过")