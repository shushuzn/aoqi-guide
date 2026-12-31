#!/usr/bin/env python3
"""aoqi-contract.py 精灵契约兽绑定/解绑接口包装测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-contract.py")
    spec = importlib.util.spec_from_file_location("aoqi_contract_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pet(pid, rid, name, level=60, bag="pack", **extra):
    d = {"id": pid, "raceId": rid, "name": name, "level": level, "bag": bag}
    d.update(extra)
    return d


def base_state():
    return {"ok": True, "pets": [
        pet(1001, 6001, "召唤师A", 60),
        pet(1002, 7001, "契约兽A", 55),
        pet(1003, 6002, "其他召唤师", 60),
        pet(1004, 7002, "其他契约兽", 55),
    ], "errs": [], "packCount": 4, "warehouseCount": 0,
        "gold": 100000, "summonInfo": {"list": []}, "summonInfoError": None}


PAIR_OK = {"ok": True, "summonerRaceId": 6001, "summonedRaceId": 7001, "defined": True,
           "def": {"summonerTeamId": 1, "summonedPetTeamId": 2, "isShow": True, "isOnline": True,
                   "price": 50000, "material1PriceGold": 10000, "material2PriceGold": 15000,
                   "material1Price": 20, "material2Price": 30, "totalPrice": 60},
           "reverseDefined": False}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_info_and_plan_bind_unbind():
    mod = load_mod()
    state = base_state()
    assert mod.summarize_state(state)["contractCount"] == 0
    plan = mod.make_plan("bind", state, 1001, 1002, PAIR_OK)
    assert plan["allowed"] is True and plan["needsWrite"] is True
    assert plan["request"] == {
        "type": "xt", "ext": "PJXExtension", "cmd": "2_1_19",
        "payload": {"serid": 1001, "sedid": 1002, "ud": False, "p": "-1#-1"},
    }
    assert plan["contractTerms"]["goldPrice"] == 25000
    assert plan["contractTerms"]["missingMaterials"] == [1, 2]
    assert [x["cmd"] for x in plan["preRequests"]] == ["2_1_28", "2_1_28"]
    assert [x["payload"]["mi"] for x in plan["preRequests"]] == [1, 2]
    assert all(x["payload"]["si"] == 1001 and x["payload"]["ti"] == 1002 for x in plan["preRequests"])
    assert plan["currentRelation"]["bound"] is False

    bound = base_state()
    bound["pets"][0]["summonedId"] = 1002
    bound["pets"][1]["summonerId"] = 1001
    bound["pets"][1]["summonerRaceId"] = 6001
    summary = mod.summarize_state(bound)
    assert summary["contractCount"] == 1
    c = summary["contracts"][0]
    assert c["summonerId"] == 1001 and c["summonedId"] == 1002 and c["mutual"] is True
    assert mod.make_plan("bind", bound, 1001, 1002, PAIR_OK)["allowed"] is False
    unbind = mod.make_plan("unbind", bound, 1001, 1002, PAIR_OK)
    assert unbind["allowed"] is True
    assert unbind["request"]["cmd"] == "2_1_20"
    assert unbind["request"]["payload"] == {"serid": 1001, "sedid": 1002, "ud": False}
    assert mod.make_plan("unbind", base_state(), 1001, 1002, PAIR_OK)["allowed"] is False
    # 等级不足时客户端走失效契约解绑命令 2_1_24
    low_bound = json.loads(json.dumps(bound))
    low_bound["pets"][0]["level"] = 49
    unbind_low = mod.make_plan("unbind", low_bound, 1001, 1002, PAIR_OK)
    assert unbind_low["allowed"] is True
    assert unbind_low["request"]["cmd"] == "2_1_24"
    assert unbind_low["request"]["payload"] == {"serid": 1001, "sedid": 1002}
    # 官方组合未定义时也走失效契约解绑
    undef_bound = mod.make_plan("unbind", bound, 1001, 1002, dict(PAIR_OK, defined=False))
    assert undef_bound["allowed"] is True and undef_bound["request"]["cmd"] == "2_1_24"
    # 离线无法判断解绑命令，阻断
    assert mod.make_plan("unbind", bound, 1001, 1002, None)["allowed"] is False
    print("  ok  契约 info 与 bind/unbind 计划")


def test_bind_blocked_cases():
    mod = load_mod()
    low = base_state()
    low["pets"][0]["level"] = 49
    p = mod.make_plan("bind", low, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("等级 49 < 50" in x for x in p["blockedReasons"])

    reverse = dict(PAIR_OK, defined=False, reverseDefined=True)
    p = mod.make_plan("bind", base_state(), 1002, 1001, reverse)
    assert not p["allowed"] and any("方向写反" in x for x in p["blockedReasons"])

    undefined = dict(PAIR_OK, defined=False, reverseDefined=False)
    p = mod.make_plan("bind", base_state(), 1001, 1002, undefined)
    assert not p["allowed"] and any("未定义该召唤师" in x for x in p["blockedReasons"])

    busy = base_state()
    busy["pets"][0]["summonedId"] = 1004
    busy["pets"][3]["summonerId"] = 1001
    p = mod.make_plan("bind", busy, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("已契约其他精灵 id=1004" in x for x in p["blockedReasons"])

    target_busy = base_state()
    target_busy["pets"][2]["summonedId"] = 1002
    target_busy["pets"][1]["summonerId"] = 1003
    target_busy["pets"][1]["summonerRaceId"] = 6002
    p = mod.make_plan("bind", target_busy, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("已被其他召唤师契约 id=1003" in x for x in p["blockedReasons"])

    # 目标契约兽自身已作为召唤师绑定其他契约兽
    nested = base_state()
    nested["pets"][1]["summonedId"] = 1004
    nested["pets"][3]["summonerId"] = 1002
    nested["pets"][3]["summonerRaceId"] = 7001
    p = mod.make_plan("bind", nested, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("自身已作为召唤师" in x for x in p["blockedReasons"])

    same = mod.make_plan("bind", base_state(), 1001, 1001, PAIR_OK)
    assert not same["allowed"] and any("不能相同" in x for x in same["blockedReasons"])

    # 金币不足时阻断，不走钻石补齐
    poor = base_state()
    poor["gold"] = 24999
    p = mod.make_plan("bind", poor, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("金币不足" in x and "钻石" in x for x in p["blockedReasons"])
    # 金币未知也阻断
    unknown = base_state()
    unknown["gold"] = None
    p = mod.make_plan("bind", unknown, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("未读取到金币余额" in x for x in p["blockedReasons"])
    # 2_1_23 查询失败阻断
    info_err = base_state()
    info_err["summonInfoError"] = "timeout"
    p = mod.make_plan("bind", info_err, 1001, 1002, PAIR_OK)
    assert not p["allowed"] and any("2_1_23 失败" in x for x in p["blockedReasons"])
    print("  ok  bind 阻断条件")


def test_contract_cost_and_material_flow():
    mod = load_mod()
    # 历史契约过：金币 0，不再发材料命令
    done = base_state()
    done["summonInfo"] = {"list": [{"srri": 1, "tri": 2, "putMaterial1": False,
                                    "putMaterial2": False, "hasMakeOnce": True}]}
    p = mod.make_plan("bind", done, 1001, 1002, PAIR_OK)
    assert p["allowed"] is True and p["contractTerms"]["goldPrice"] == 0
    assert p["preRequests"] == []
    # 已放材料1：只补材料2，金币按差额计算
    part = base_state()
    part["summonInfo"] = {"list": [{"srri": 1, "tri": 2, "putMaterial1": True,
                                     "putMaterial2": False, "hasMakeOnce": False}]}
    p = mod.make_plan("bind", part, 1001, 1002, PAIR_OK)
    assert p["allowed"] is True and p["contractTerms"]["goldPrice"] == 35000
    assert p["contractTerms"]["missingMaterials"] == [2]
    assert [x["payload"]["mi"] for x in p["preRequests"]] == [2]

    raw = dict(base_state(), gold=12345)
    raw["summonInfo"] = {"list": [{"srri": 1, "tri": 2, "ps": [True, True], "hmo": False}]}
    norm = mod.normalize_state(raw)
    assert norm["gold"] == 12345
    assert norm["summonInfo"]["list"][0] == {
        "srri": 1, "tri": 2, "putMaterial1": True, "putMaterial2": True, "hasMakeOnce": False,
    }
    print("  ok  契约费用与材料前置流程")


def test_write_response_and_js_contract():
    mod = load_mod()
    assert mod.write_response_ok({})[0] is True
    assert mod.write_response_ok({"r": 1})[0] is True
    assert mod.write_response_ok({"r": 0})[0] is True
    ok, err = mod.write_response_ok({"r": 55})
    assert not ok and "精灵等级不足" in err
    ok, err = mod.write_response_ok({"__timeout": True})
    assert not ok and "超时" in err
    ok, err = mod.write_response_ok({"__error": "socket closed"})
    assert not ok and "socket closed" in err
    ok, err = mod.write_response_ok({"r": 1, "$": 2})
    assert not ok and "服务端异常" in err and "$=2" in err
    js = mod.build_write_js("2_1_19", {"serid": 1001, "sedid": 1002, "ud": False, "p": "-1#-1"})
    assert "PJXExtension" in js and "2_1_19" in js and "sendXtMessage" in js
    state_js = mod.build_state_js()
    assert "_summonedId" in state_js and "viewAllPetInWarehouse" in state_js
    assert "2_1_23" in state_js and "getMoneyByMoneytpye" in state_js
    assert "summonInfoError" in state_js
    assert mod.build_write_js("2_1_19", {"serid": 1001, "sedid": 1002, "ud": False, "p": "-1#-1"}, 0) == mod.build_write_js("2_1_19", {"serid": 1001, "sedid": 1002, "ud": False, "p": "-1#-1"}, 1)
    assert mod.build_state_js(0) == mod.build_state_js(1)
    assert mod.main(["--wait-ms", "0"]) == 2
    pair_js = mod.build_pair_js(6001, 7001)
    assert "getSummonDefine" in pair_js and "reverseDefined" in pair_js
    assert "material1PriceGold" in pair_js and "price" in pair_js
    print("  ok  回包状态与 JS 构造")


def test_live_apply_order_and_pre_failure_stop():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "apply.json")
    raw_before = json.loads(json.dumps(base_state()))
    raw_before["summonInfo"] = {"list": []}

    class FakeClient:
        raw_state = raw_before
        fail_pre = False
        main_response = {"r": 1}
        calls = []
        wrote_main = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "viewAllPetInWarehouse" in js:
                state = json.loads(json.dumps(self.raw_state))
                if self.wrote_main:
                    state["pets"][0]["summonedId"] = 1002
                    state["pets"][1]["summonerId"] = 1001
                    state["pets"][1]["summonerRaceId"] = 6001
                return state
            if "getSummonDefine" in js:
                return PAIR_OK
            if "2_1_28" in js:
                self.calls.append("2_1_28")
                return {"r": 54} if self.fail_pre else {"r": 1}
            if "2_1_19" in js:
                self.calls.append("2_1_19")
                self.wrote_main = True
                return dict(self.main_response)
            raise AssertionError("unexpected eval: " + js[:80])

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(apply_args):
        FakeClient.calls = []
        FakeClient.wrote_main = False
        FakeClient.fail_pre = False
        FakeClient.main_response = {"r": 1}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(apply_args + ["--out", out_path])
        data = json.load(open(out_path, encoding="utf-8"))
        return rc, data

    rc, out = run(["--op", "bind", "--summoner-id", "1001", "--summoned-id", "1002",
                   "--apply", "--user-said", "绑定契约"])
    assert rc == 0 and out["ok"] is True and out["applied"] is True and out["verified"] is True
    assert FakeClient.calls == ["2_1_28", "2_1_28", "2_1_19"]
    assert len(out["preWriteResponses"]) == 2 and out["writeResponse"] == {"r": 1}

    FakeClient.fail_pre = True
    FakeClient.calls = []
    FakeClient.wrote_main = False
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "bind", "--summoner-id", "1001", "--summoned-id", "1002",
                       "--apply", "--user-said", "绑定契约", "--out", out_path])
    out = json.load(open(out_path, encoding="utf-8"))
    assert rc == 1 and out["ok"] is False and out["applied"] is False
    assert FakeClient.calls == ["2_1_28"]
    assert out["writeResponse"] is None and len(out["preWriteResponses"]) == 1
    assert any("2_1_28" in e for e in out["errors"])

    # 主写回包超时：写后状态回读确认绑定成功，并记录不确定写计数
    FakeClient.fail_pre = False
    FakeClient.main_response = {"__timeout": True}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "bind", "--summoner-id", "1001", "--summoned-id", "1002",
                       "--apply", "--user-said", "绑定契约", "--out", out_path])
    out = json.load(open(out_path, encoding="utf-8"))
    assert rc == 0 and out["ok"] is True and out["verified"] is True
    assert out["writeAttempted"] == 3 and out["writeOk"] == 2
    assert out["ambiguousWrite"] == 1 and out["ambiguousConfirmedWrite"] == 1
    assert out["ambiguousPendingWrite"] == 0
    assert out["verifiedByReadback"] is True
    print("  ok  在线绑定先材料后契约、前置失败即停及超时写回读确认")


def test_cli_offline_and_output_guard():
    mod = load_mod()
    td = tempfile.mkdtemp()
    owned = {
        "pets": [
            pet(1001, 6001, "召唤师A", 60, summonerId=None),
            pet(1002, 7001, "契约兽A", 55, summonerId=1001, summonerRaceId=6001),
        ]
    }
    owned["pets"][0]["summonedId"] = 1002
    owned_path = os.path.join(td, "owned.json")
    out_path = os.path.join(td, "out.json")
    write(owned_path, owned)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(["--op", "info", "--offline", "--owned", owned_path, "--out", out_path])
    assert rc == 0
    out = json.load(open(out_path, encoding="utf-8"))
    assert out["mode"] == "offline" and out["readOnly"] is True
    assert out["summary"]["contractCount"] == 1
    assert out["summary"]["contracts"][0]["mutual"] is True

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(["--op", "bind", "--summoner-id", "1001", "--summoned-id", "1002",
                       "--offline", "--owned", owned_path, "--out", out_path])
    assert rc == 0
    out = json.load(open(out_path, encoding="utf-8"))
    assert out["blocked"] is True and out["plan"]["allowed"] is False
    # 离线不能验证官方组合；即使不处于已绑定状态也应提示需要实时校验
    assert any("BattleConfig" in x for x in out["plan"]["blockedReasons"])

    with contextlib.redirect_stdout(io.StringIO()):
        rc = mod.main(["--op", "bind", "--summoner-id", "1001", "--summoned-id", "1002",
                       "--apply", "--user-said", "绑定", "--offline", "--owned", owned_path, "--out", out_path])
    assert rc == 2

    with contextlib.redirect_stdout(io.StringIO()):
        rc = mod.main(["--op", "info", "--offline", "--owned", owned_path,
                       "--out", os.path.join(ROOT, "bad.json")])
    assert rc == 2
    print("  ok  离线 CLI 与输出路径约束")


def test_contract_strict_state_loaders():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "owned.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.load_owned_state(bad)
        except ValueError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏拥有缓存应报错")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"pets": ["bad"]}, f)
        try:
            mod.load_owned_state(bad)
        except ValueError as exc:
            assert "必须是对象" in str(exc), exc
        else:
            raise AssertionError("非对象精灵应报错")
    try:
        mod.normalize_state({"ok": True, "pets": [{"id": 1, "raceId": 0}]})
    except RuntimeError as exc:
        assert "缺少 id/raceId" in str(exc), exc
    else:
        raise AssertionError("缺少 raceId 的精灵应报错")
    print("  ok  契约状态与拥有缓存严格读取")


if __name__ == "__main__":
    test_info_and_plan_bind_unbind()
    test_bind_blocked_cases()
    test_contract_cost_and_material_flow()
    test_write_response_and_js_contract()
    test_live_apply_order_and_pre_failure_stop()
    test_cli_offline_and_output_guard()
    test_contract_strict_state_loaders()
    print("全部通过")
