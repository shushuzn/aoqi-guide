#!/usr/bin/env python3
"""aoqi-petskin.py 精灵皮肤接口包装测试。"""
from __future__ import annotations

import contextlib
import copy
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
    path = os.path.join(SCRIPTS, "aoqi-petskin.py")
    spec = importlib.util.spec_from_file_location("aoqi_petskin_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_raw():
    return {
        "ok": True,
        "account": [
            {"g": 1, "owned": False, "trying": False, "shared": False},
            {"g": 2, "owned": True, "trying": False, "shared": False},
        ],
        "skins": [
            {
                "g": 1, "raceId": 1001, "name": "皮肤一", "fusion": False, "show": True,
                "sale": True, "price": 100, "tryingCardId": 5001,
                "exchange": {"type": 4, "id": 3063, "num": 5, "name": "皮肤币"},
                "raceIds": [1001],
            },
            {
                "g": 2, "raceId": 1002, "name": "皮肤二", "fusion": False, "show": True,
                "sale": False, "price": 200, "tryingCardId": -1,
                "exchange": None, "raceIds": [1002],
            },
            {
                "g": 3, "raceId": 1003, "name": "合体海报", "fusion": True, "show": True,
                "sale": False, "price": 0, "tryingCardId": -1,
                "exchange": None, "raceIds": [1003],
            },
            {
                "g": 4, "raceId": 1004, "name": "皮肤四", "fusion": False, "show": True,
                "sale": True, "price": 50, "tryingCardId": -1,
                "exchange": None, "raceIds": [1004],
            },
        ],
        "raceToGroup": {"1001": 1, "1002": 2, "1003": 3, "1004": 4},
        "pets": [
            {
                "id": 1, "raceId": 100, "name": "精灵一", "baseName": "精灵一",
                "customName": "", "isRentPet": False,
                "originalRaceId": 100, "allowedRaceIds": [100, 1001, 1002, 1003, 1004],
            },
            {
                "id": 2, "raceId": 100, "name": "租借精灵", "baseName": "精灵一",
                "customName": "", "isRentPet": True,
                "originalRaceId": 100, "allowedRaceIds": [100, 1001, 1002],
            },
            {
                "id": 3, "raceId": 1002, "name": "皮肤二形态", "baseName": "精灵一",
                "customName": "", "isRentPet": False,
                "originalRaceId": 100, "allowedRaceIds": [100, 1001, 1002],
            },
            {
                "id": 4, "raceId": 200, "name": "无皮肤精灵", "baseName": "无皮肤精灵",
                "customName": "", "isRentPet": False,
                "originalRaceId": 200, "allowedRaceIds": [200],
            },
        ],
        "diamond": 1000,
        "itemQty": {"5001": 2, "3063": 10},
    }


def find_account(raw, g):
    for item in raw["account"]:
        if item["g"] == g:
            return item
    raise AssertionError(f"missing account g={g}")


def ensure_account(raw, g):
    for item in raw["account"]:
        if item["g"] == g:
            return item
    item = {"g": g, "owned": False, "trying": False, "shared": False}
    raw["account"].append(item)
    return item


def find_pet(raw, pet_id):
    for pet in raw["pets"]:
        if pet["id"] == pet_id:
            return pet
    raise AssertionError(f"missing pet id={pet_id}")


def test_normalize_and_summary():
    mod = load_mod()
    st = mod.normalize_state(make_raw())
    assert len(st["skins"]) == 4
    assert st["raceToGroup"][1001] == 1 and st["raceToGroup"][1004] == 4
    pet1 = mod._pet_by_id(st, 1)
    opt1 = mod._option_by_race(pet1, 1001)
    assert opt1["owned"] is False and opt1["trying"] is False
    assert opt1["canTry"] is True and opt1["canBuy"] is True and opt1["canExchange"] is True
    assert opt1["canSwitch"] is False and opt1["canShare"] is False
    opt2 = mod._option_by_race(pet1, 1002)
    assert opt2["owned"] is True and opt2["canSwitch"] is True and opt2["canShare"] is True
    opt4 = mod._option_by_race(pet1, 1004)
    assert opt4["owned"] is False and opt4["canBuy"] is True and opt4["accountPresent"] is False
    opt3 = mod._option_by_race(pet1, 1003)
    assert opt3["fusion"] is True and opt3["canBuy"] is False and opt3["canExchange"] is False
    summary = mod.summarize_state(st)
    assert summary["account"]["ownedCount"] == 1
    assert summary["account"]["ownedSkins"][0]["skinRaceId"] == 1002
    assert summary["account"]["tryingCount"] == 0
    assert summary["petCount"] == 4
    assert summary["petsWithSkinCount"] == 3
    assert summary["diamond"] == 1000
    try:
        mod.normalize_state({"ok": False, "error": "boom"})
        raise AssertionError("应当报错")
    except RuntimeError as exc:
        assert "boom" in str(exc)
    try:
        mod.normalize_state({"ok": True, "account": [], "skins": [{"raceIds": []}],
                             "pets": [], "itemQty": {}})
        raise AssertionError("缺少皮肤配置字段应当报错")
    except RuntimeError:
        pass
    print("  ok  状态归一化、皮肤选项与账号摘要")


def test_plans():
    mod = load_mod()
    st = mod.normalize_state(make_raw())

    p = mod.make_plan("switch", st, 1, 1002)
    assert p["allowed"] is True and p["needsWrite"] is True
    assert p["request"] == {
        "type": "xt", "ext": "PetSkinExtension", "cmd": "1020_1",
        "payload": {"pi": 1, "si": 1002},
    }
    assert p["targetName"] == "皮肤二"
    assert mod.make_plan("switch", st, 1, 1001)["allowed"] is False
    assert mod.make_plan("switch", st, 1, 1003)["allowed"] is False
    assert mod.make_plan("switch", st, 1, 9999)["allowed"] is False
    assert mod.make_plan("switch", st, 1, 100)["allowed"] is False
    assert mod.make_plan("switch", st, 2, 1002)["allowed"] is False
    assert mod.make_plan("switch", st, 3, 100)["allowed"] is True
    assert mod.make_plan("switch", st, 3, 100)["request"]["payload"] == {"pi": 3, "si": 100}
    assert mod.make_plan("switch", st, None, 1002)["allowed"] is False
    assert mod.make_plan("switch", st, 1, None)["allowed"] is False

    p = mod.make_plan("try", st, 1, 1001)
    assert p["allowed"] is True
    assert p["request"]["cmd"] == "1020_3" and p["request"]["payload"] == {"pi": 1, "si": 1001}
    assert p["tryingCardId"] == 5001 and p["tryingCardQtyBefore"] == 2
    assert mod.make_plan("try", st, 1, 1002)["allowed"] is False
    assert mod.make_plan("try", st, 1, 100)["allowed"] is False
    assert mod.make_plan("try", st, 1, 1003)["allowed"] is False

    p = mod.make_plan("buy", st, None, 1004)
    assert p["allowed"] is True and p["canonicalRaceId"] == 1004
    assert p["request"]["cmd"] == "1020_0_0" and p["request"]["payload"] == {"si": 1004}
    p2 = mod.make_plan("buy", st, None, 1001)
    assert p2["allowed"] is True and p2["price"] == 100 and p2["diamondBefore"] == 1000
    assert mod.make_plan("buy", st, None, 1002)["allowed"] is False
    assert mod.make_plan("buy", st, None, 1003)["allowed"] is False
    assert mod.make_plan("buy", st, None, 100)["allowed"] is False

    low = mod.normalize_state(make_raw() | {"diamond": 50})
    assert mod.make_plan("buy", low, None, 1001)["allowed"] is False
    no_dia = mod.normalize_state(make_raw() | {"diamond": None})
    assert mod.make_plan("buy", no_dia, None, 1004)["allowed"] is False

    p = mod.make_plan("exchange", st, None, 1001)
    assert p["allowed"] is True and p["canonicalRaceId"] == 1001
    assert p["request"]["cmd"] == "1020_0_1" and p["request"]["payload"] == {"si": 1001}
    assert p["materialId"] == 3063 and p["materialNum"] == 5 and p["materialQtyBefore"] == 10
    assert mod.make_plan("exchange", st, None, 1004)["allowed"] is False
    short = mod.normalize_state(make_raw() | {"itemQty": {"5001": 2, "3063": 2}})
    assert mod.make_plan("exchange", short, None, 1001)["allowed"] is False
    unknown_qty = mod.normalize_state(make_raw() | {"itemQty": {}})
    assert mod.make_plan("exchange", unknown_qty, None, 1001)["allowed"] is False

    p = mod.make_plan("share", st, None, 1002)
    assert p["allowed"] is True and p["canonicalRaceId"] == 1002
    assert p["request"]["cmd"] == "1020_2" and p["request"]["payload"] == {"si": 1002}
    assert mod.make_plan("share", st, None, 1001)["allowed"] is False
    shared = mod.normalize_state(make_raw() | {
        "account": [
            {"g": 1, "owned": False, "trying": False, "shared": False},
            {"g": 2, "owned": True, "trying": False, "shared": True},
        ]
    })
    assert mod.make_plan("share", shared, None, 1002)["allowed"] is False
    assert mod.make_plan("share", st, None, 1003)["allowed"] is False
    print("  ok  切换/试用/购买/兑换/分享计划与阻断条件")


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
    view = mod.parse_view_pet({"p": {"id": 1, "r": 1002, "n": "皮肤二"}})
    assert mod.pet_view_race_id(view) == 1002
    assert mod.parse_view_pet({"p": {"id": 1, "r": 1002}, "$": "3--117"})["id"] == 1
    rjs = mod.build_read_js()
    assert "isNonFatalDollar" in rjs and "classifyWriteResp" in rjs
    try:
        mod.parse_view_pet({"p": {"id": 1}, "$": "1-100"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert mod.pet_view_race_id({"raceId": 1001}) == 1001
    try:
        mod.parse_view_pet({"__timeout": True})
        raise AssertionError("应当报错")
    except RuntimeError as exc:
        assert "超时" in str(exc)
    print("  ok  回包判定与单只精灵回读解析")


def test_live_ops():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "petskin.json")

    class FakeClient:
        state = None
        calls = []
        fail_write = None
        no_flip = False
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

        def on_read(self):
            self.read_count += 1
            if self.block_on_replan and self.read_count == 2:
                find_pet(self.state, 1)["raceId"] = 1002

        def eval(self, js):
            if "ChangePetSkinService" in js and "getAllPetSkins" in js:
                self.calls.append(("read",))
                self.on_read()
                return copy.deepcopy(self.state)
            m = re.search(r"const cfg = (\{.*?\});\n", js)
            if not m:
                raise AssertionError("无法解析请求: " + js[:200])
            cfg = json.loads(m.group(1))
            cmd, ext, payload = cfg["cmd"], cfg["ext"], cfg["payload"]
            if cmd == "2_1_R":
                self.calls.append(("view", payload["pi"]))
                pet = find_pet(self.state, payload["pi"])
                return {"p": {"id": pet["id"], "r": pet["raceId"], "n": pet["name"]}}
            self.calls.append((cfg["cmd"], ext, payload))
            if self.fail_write == "timeout":
                if cmd == "1020_2":
                    g = self.state["raceToGroup"][str(payload["si"])]
                    ensure_account(self.state, g)["shared"] = True
                return {"__timeout": True}
            if self.fail_write is not None:
                return {"r": self.fail_write}
            if self.no_flip:
                return {"r": 1}
            if cmd == "1020_1":
                find_pet(self.state, payload["pi"])["raceId"] = payload["si"]
                return {"r": 1}
            if cmd == "1020_3":
                find_pet(self.state, payload["pi"])["raceId"] = payload["si"]
                find_account(self.state, 1)["trying"] = True
                self.state["itemQty"]["5001"] -= 1
                return {}
            if cmd == "1020_0_0":
                g = self.state["raceToGroup"][str(payload["si"])]
                ensure_account(self.state, g)["owned"] = True
                price = [s for s in self.state["skins"] if s["g"] == g][0]["price"]
                self.state["diamond"] -= price
                return {"r": 1}
            if cmd == "1020_0_1":
                g = self.state["raceToGroup"][str(payload["si"])]
                ensure_account(self.state, g)["owned"] = True
                self.state["itemQty"]["3063"] -= 5
                return {"r": 1}
            if cmd == "1020_2":
                g = self.state["raceToGroup"][str(payload["si"])]
                ensure_account(self.state, g)["shared"] = True
                return {}
            raise AssertionError("unexpected cmd " + cmd)

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, **flags):
        FakeClient.calls = []
        FakeClient.fail_write = flags.get("fail_write")
        FakeClient.no_flip = flags.get("no_flip", False)
        FakeClient.block_on_replan = flags.get("block_on_replan", False)
        FakeClient.read_count = 0
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    FakeClient.state = make_raw()
    rc, data = run(["--op", "info"])
    assert rc == 0 and data["readOnly"] is True
    assert FakeClient.calls == [("read",)]
    assert data["summary"]["account"]["ownedCount"] == 1
    assert data["summary"]["petsWithSkinCount"] == 3

    # 只读预览不发送写请求
    previews = [
        (["--op", "switch", "--pet-id", "1", "--skin-race-id", "1002"], True),
        (["--op", "try", "--pet-id", "1", "--skin-race-id", "1001"], True),
        (["--op", "buy", "--skin-race-id", "1004"], True),
        (["--op", "exchange", "--skin-race-id", "1001"], True),
        (["--op", "share", "--skin-race-id", "1002"], True),
    ]
    for argv, would in previews:
        FakeClient.state = make_raw()
        rc, data = run(argv)
        assert rc == 0 and data["readOnly"] is True
        assert data["summary"]["wouldWrite"] is would
        assert FakeClient.calls == [("read",)]

    # 切换成功
    FakeClient.state = make_raw()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--skin-race-id", "1002",
                    "--apply", "--user-said", "切换皮肤二"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("1020_1", "PetSkinExtension", {"pi": 1, "si": 1002}),
        ("read",), ("view", 1),
    ]
    assert data["verification"]["raceIdAfter"] == 1002
    assert data["verification"]["stateRaceIdAfter"] == 1002

    # 切换回本体
    FakeClient.state = make_raw()
    rc, data = run(["--op", "switch", "--pet-id", "3", "--skin-race-id", "100",
                    "--apply", "--user-said", "切回本体"])
    assert rc == 0 and data["applied"] is True
    assert data["verification"]["raceIdAfter"] == 100
    assert data["plan"]["isOriginal"] is True

    # 试用成功
    FakeClient.state = make_raw()
    rc, data = run(["--op", "try", "--pet-id", "1", "--skin-race-id", "1001",
                    "--apply", "--user-said", "使用体验卡"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("1020_3", "PetSkinExtension", {"pi": 1, "si": 1001}),
        ("read",), ("view", 1),
    ]
    assert data["verification"]["tryingAfter"] is True
    assert data["verification"]["cardQtyBefore"] == 2
    assert data["verification"]["cardQtyAfter"] == 1

    # 购买成功
    FakeClient.state = make_raw()
    rc, data = run(["--op", "buy", "--skin-race-id", "1004",
                    "--apply", "--user-said", "购买皮肤四"])
    assert rc == 0 and data["applied"] is True
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("1020_0_0", "PetSkinExtension", {"si": 1004}),
        ("read",),
    ]
    assert data["verification"]["ownedAfter"] is True
    assert data["verification"]["diamondAfter"] == 950

    # 兑换成功：必须先有 kind:select 已批准方案与一致的用户确认原话
    exchange_task = {
        "request": "确认兑换皮肤一", "kind": "select", "targets": ["皮肤一"],
        "entry": ["皮肤商店"], "user_named_pages": ["皮肤商店"], "subpages": [],
        "state_check": {"verified": True, "source": "游戏内皮肤兑换面板", "fields": ["代币余额", "库存"]},
        "proposal": {"status": "approved", "choices": [
            {"slot": "皮肤币兑换", "choice": "皮肤一", "basis": "账号皮肤币余额足够且未拥有该皮肤"},
        ], "user_confirmation": "确认兑换皮肤一"},
    }
    with tempfile.TemporaryDirectory() as tmp:
        task_path = os.path.join(tmp, "exchange-task.json")
        with open(task_path, "w", encoding="utf-8") as f:
            json.dump(exchange_task, f, ensure_ascii=False)
        FakeClient.state = make_raw()
        rc, data = run(["--op", "exchange", "--skin-race-id", "1001", "--task", task_path,
                        "--apply", "--user-said", "确认兑换皮肤一"])
        assert rc == 0 and data["applied"] is True
        assert FakeClient.calls == [
            ("read",), ("read",),
            ("1020_0_1", "PetSkinExtension", {"si": 1001}),
            ("read",),
        ]
        assert data["verification"]["ownedAfter"] is True
        assert data["verification"]["materialQtyAfter"] == 5
        # 未确认/泛泛回复在连接前即被拦截
        FakeClient.state = make_raw()
        FakeClient.calls = []
        try:
            mod.main(["--op", "exchange", "--skin-race-id", "1001", "--task", task_path,
                      "--apply", "--user-said", "继续", "--out", out_path])
        except SystemExit as exc:
            assert "确认" in str(exc)
        else:
            raise AssertionError("泛泛回复“继续”必须被兑换门禁拦截")
        assert FakeClient.calls == []

    # 分享奖励成功
    FakeClient.state = make_raw()
    rc, data = run(["--op", "share", "--skin-race-id", "1002",
                    "--apply", "--user-said", "领取皮肤分享奖励"])
    assert rc == 0 and data["applied"] is True
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("1020_2", "PetSkinExtension", {"si": 1002}),
        ("read",),
    ]
    assert data["verification"]["sharedAfter"] is True

    # 写回包超时但回读确认分享奖励已领：按成功处理并计数
    FakeClient.state = make_raw()
    rc, data = run(["--op", "share", "--skin-race-id", "1002",
                    "--apply", "--user-said", "领取皮肤分享奖励"], fail_write="timeout")
    assert rc == 0 and data["ok"] is True and data["verified"] is True
    assert data["writeAttempted"] == 1 and data["writeOk"] == 0
    assert data["ambiguousWrite"] == 1 and data["ambiguousConfirmedWrite"] == 1
    assert data["ambiguousPendingWrite"] == 0
    assert data["verifiedByReadback"] is True

    # 阻断条件不发写请求
    FakeClient.state = make_raw()
    rc, data = run(["--op", "switch", "--pet-id", "2", "--skin-race-id", "1002",
                    "--apply", "--user-said", "切换皮肤"])
    assert rc == 0 and data.get("blocked") is True and FakeClient.calls == [("read",)]
    FakeClient.state = make_raw()
    rc, data = run(["--op", "buy", "--skin-race-id", "1002",
                    "--apply", "--user-said", "购买皮肤"])
    assert rc == 0 and data.get("blocked") is True and FakeClient.calls == [("read",)]

    # 写前重读阻断
    FakeClient.state = make_raw()
    rc, data = run(["--op", "switch", "--pet-id", "1", "--skin-race-id", "1002",
                    "--apply", "--user-said", "切换皮肤"], block_on_replan=True)
    assert rc == 1 and any("写前重读阻断" in x for x in data["errors"])
    assert FakeClient.calls == [("read",), ("read",)]

    # 服务端拒绝：不继续回读、不重试
    FakeClient.state = make_raw()
    rc, data = run(["--op", "buy", "--skin-race-id", "1004",
                    "--apply", "--user-said", "购买皮肤"], fail_write=7)
    assert rc == 1 and data["ok"] is False and data["applied"] is False
    assert any("r=7" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("1020_0_0", "PetSkinExtension", {"si": 1004}),
    ]

    # 回读未变化：失败即停
    FakeClient.state = make_raw()
    rc, data = run(["--op", "share", "--skin-race-id", "1002",
                    "--apply", "--user-said", "领取分享奖励"], no_flip=True)
    assert rc == 1 and data["verified"] is False
    assert any("回读校验失败" in x for x in data["errors"])
    assert FakeClient.calls == [
        ("read",), ("read",),
        ("1020_2", "PetSkinExtension", {"si": 1002}),
        ("read",),
    ]
    print("  ok  皮肤实时操作门禁、回读与失败即停")


def test_read_js_initializes_services_and_waits_pet_data():
    mod = load_mod()
    js = mod.build_read_js(8000)
    assert "typeof svc.init === 'function'" in js
    assert "typeof svc.loadConfig === 'function'" in js
    assert "setTimeout(start, 200)" in js
    assert "PetDataService 精灵数据未就绪" in js
    print("  ok  皮肤读取初始化 ChangePetSkinService 并等待背包数据就绪")


def test_cli_guards():
    mod = load_mod()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "buy", "--skin-race-id", "1004", "--apply"]) == 2
        assert mod.main(["--op", "exchange", "--skin-race-id", "1001",
                         "--apply", "--user-said", "确认兑换皮肤一"]) == 2
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


if __name__ == "__main__":
    test_normalize_and_summary()
    test_plans()
    test_response_and_view()
    test_live_ops()
    test_read_js_initializes_services_and_waits_pet_data()
    test_cli_guards()
    print("aoqi-petskin 测试全部通过")
