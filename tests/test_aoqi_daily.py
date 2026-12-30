#!/usr/bin/env python3
"""aoqi-daily.py 每日签到与每日活跃奖励接口包装测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-daily.py")
    spec = importlib.util.spec_from_file_location("aoqi_daily_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sign_raw(days=3, today=False, claimed=None):
    claimed = claimed or {}
    raw = {"t": days, "hs": today, "po": [], "pg": [], "so": []}
    for si in range(1, 12):
        raw[f"b{si}"] = {"oo": bool(claimed.get(si, False)), "v": False}
    return raw


def daily_raw(av=0, wav=0, bi=None, wbi=None):
    return {
        "av": av, "wav": wav,
        "bi": list(bi if bi is not None else [False] * 5),
        "wbi": list(wbi if wbi is not None else [False] * 5),
    }


def test_state_normalization_and_plans():
    mod = load_mod()
    raw_sign = sign_raw(days=3, today=False, claimed={1: True})
    raw_daily = daily_raw(av=25, wav=350, bi=[True, False, False, False, False],
                          wbi=[True, False, False, False, False])
    state = mod.normalize_state({"ok": True, "sign": raw_sign, "daily": raw_daily})
    sign = state["sign"]
    assert sign["signDays"] == 3 and sign["todaySigned"] is False
    assert [p["day"] for p in sign["needsSelect"]] == [2, 3]
    assert sign["claimableFixed"] == []
    daily = state["daily"]
    assert [p["index"] for p in daily["claimableDay"]] == [1]
    assert [p["index"] for p in daily["claimableWeek"]] == [1]

    plan = mod.make_claim_plan(sign, daily)
    assert plan["allowed"] is True and len(plan["items"]) == 2
    assert [x["kind"] for x in plan["items"]] == ["dailyDay", "dailyWeek"]
    assert plan["items"][0]["request"]["ext"] == "TimelinessActExtension"
    assert plan["items"][0]["request"]["cmd"] == "1008_20170623_dt_1"
    assert plan["items"][0]["request"]["payload"] == {"bi": 1}
    assert plan["items"][0]["request"]["withCi"] is True
    assert plan["items"][1]["request"]["cmd"] == "1008_20170623_dt_2"
    assert plan["needsSignToday"] is True
    assert [p["day"] for p in plan["pendingSelect"]] == [2, 3]

    sp = mod.make_sign_plan(sign)
    assert sp["allowed"] is True
    assert sp["request"]["ext"] == "SignGetPrize"
    assert sp["request"]["cmd"] == "1019_4"
    assert sp["request"]["payload"] == {"ai": 5784, "name": "sign"}
    assert mod.make_sign_plan(mod.normalize_sign_state(sign_raw(days=3, today=True)))["allowed"] is False
    assert mod.make_sign_plan(mod.normalize_sign_state(sign_raw(days=11, today=False)))["allowed"] is False
    print("  ok  状态归一化与签到/领取计划")


def test_fixed_reward_only_and_unknown_block():
    mod = load_mod()
    # 第 11 天固定万变红星：已签到 11 天时可自动领取；1..10 天任选只标记 needsSelect。
    sign = mod.normalize_sign_state(sign_raw(days=11, today=True, claimed={1: True, 2: True}))
    daily = mod.normalize_daily_state(daily_raw())
    plan = mod.make_claim_plan(sign, daily)
    assert plan["allowed"] is True
    assert len(plan["items"]) == 1
    item = plan["items"][0]
    assert item["kind"] == "signFixed" and item["index"] == 11
    assert item["request"] == {
        "type": "xt", "ext": "SignGetPrize", "cmd": "1019_1",
        "payload": {"ai": 5784, "bi": 11}, "withCi": False,
    }
    assert "ch" not in item["request"]["payload"]
    assert [p["day"] for p in plan["pendingSelect"]] == [3, 4, 5, 6, 7, 8, 9, 10]

    # 缺少 b11.oo 时不能猜测，阻断整个固定奖励领取计划。
    broken = sign_raw(days=11, today=True)
    del broken["b11"]
    sign2 = mod.normalize_sign_state(broken)
    assert sign2["unknownFixed"] == [11]
    plan2 = mod.make_claim_plan(sign2, daily)
    assert plan2["allowed"] is False and plan2["items"] == []
    assert any("bX.oo" in x for x in plan2["blockedReasons"])
    print("  ok  固定奖励与任选隔离、状态未知阻断")


def test_response_error_and_js_contract():
    mod = load_mod()
    assert mod._response_error({"r": 1}) is None
    assert mod._response_error({}) is None
    err = mod._response_error({"r": -3}, strict_one=True)
    assert err == "活跃值不够"
    assert mod._response_error({"r": -3}) == "活跃值不够"
    assert mod._response_error({"__timeout": True}) == "等待服务器回包超时"
    err = mod._response_error({"r": 1, "$": 2})
    assert err is not None and "服务端异常" in err and "$=2" in err
    assert mod._response_error({"r": 0}) is None
    assert mod._response_error({"r": 0}, strict_one=True) is not None
    assert mod._response_error({}, strict_one=True) is not None
    js = mod.build_read_js()
    assert "1019_0" in js and "1008_20170623_dt_0" in js and "ExtMap" in js
    assert "bagPets" in js and "checkPetIsReachCombo" in js and "StrengthenComboItem" in js
    wjs = mod.build_xt_js("TimelinessActExtension", "1008_20170623_dt_1", {"bi": 1}, with_change_set=True)
    assert "TimelinessActExtension" in wjs and "getNewChangeSetId" in wjs and '"withCi": true' in wjs
    sjs = mod.build_xt_js("SignGetPrize", "1019_1", {"ai": 5784, "bi": 11})
    assert '"withCi": false' in sjs and "5784" in sjs
    print("  ok  回包判定与 JS 构造")


def test_live_sign_and_claim_apply():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "daily.json")

    class FakeClient:
        sign_state = None
        daily_state = None
        calls = []
        fail_dt = False
        skip_flip = False
        sign_timeout = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "1019_0" in js and "1008_20170623_dt_0" in js:
                return {"ok": True, "sign": json.loads(json.dumps(self.sign_state)),
                        "daily": json.loads(json.dumps(self.daily_state))}
            if "1008_20170623_dt_1" in js:
                self.calls.append("dt_1")
                if self.fail_dt:
                    return {"r": -3}
                if not self.skip_flip:
                    self.daily_state["bi"][1] = True
                return {"r": 1}
            if "1008_20170623_dt_2" in js:
                self.calls.append("dt_2")
                if not self.skip_flip:
                    self.daily_state["wbi"][1] = True
                return {"r": 1}
            if "1019_4" in js:
                self.calls.append("sign")
                self.sign_state["hs"] = True
                self.sign_state["t"] += 1
                return {"__timeout": True} if self.sign_timeout else {"r": 1}
            if "1019_1" in js:
                self.calls.append("sign_bonus")
                if not self.skip_flip:
                    self.sign_state["b11"]["oo"] = True
                return {"r": 1}
            raise AssertionError("unexpected eval: " + js[:120])

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, fail_dt=False, skip_flip=False, sign_timeout=False):
        FakeClient.calls = []
        FakeClient.fail_dt = fail_dt
        FakeClient.skip_flip = skip_flip
        FakeClient.sign_timeout = sign_timeout
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    # 只读 info 不发写请求
    FakeClient.sign_state = sign_raw(days=3, today=False)
    FakeClient.daily_state = daily_raw(av=25, wav=350, bi=[True, False, False, False, False],
                                      wbi=[True, False, False, False, False])
    rc, data = run(["--op", "info"])
    assert rc == 0 and data["op"] == "info" and FakeClient.calls == []
    assert data["summary"]["daily"]["dayActiveValue"] == 25

    # 签到写：发送一次 1019_4，回读 hs=true 与 t+1
    FakeClient.sign_state = sign_raw(days=3, today=False)
    rc, data = run(["--op", "sign", "--apply", "--user-said", "今日签到"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["sign"]
    assert data["writes"][0]["request"]["payload"] == {"ai": 5784, "name": "sign"}
    assert data["stateAfter"]["sign"]["todaySigned"] is True and data["stateAfter"]["sign"]["signDays"] == 4

    # 签到回包超时：回读状态确认成功并计数
    FakeClient.sign_state = sign_raw(days=3, today=False)
    rc, data = run(["--op", "sign", "--apply", "--user-said", "今日签到"], sign_timeout=True)
    assert rc == 0 and data["ok"] is True and data["verified"] is True
    assert data["writeAttempted"] == 1 and data["writeOk"] == 0
    assert data["ambiguousWrite"] == 1 and data["ambiguousConfirmedWrite"] == 1
    assert data["ambiguousPendingWrite"] == 0
    assert data["verifiedByReadback"] is True

    # 预览不发送写请求
    FakeClient.sign_state = sign_raw(days=11, today=True)
    FakeClient.daily_state = daily_raw(av=25, wav=350, bi=[True, False, False, False, False],
                                      wbi=[True, False, False, False, False])
    rc, data = run(["--op", "claim"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == []
    assert len(data["plan"]["items"]) == 3

    # 领取固定奖励：今日活跃 1 档、本周活跃 1 档、签到第 11 天万变红星；不含任选 ch
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["dt_1", "dt_2", "sign_bonus"]
    assert data["summary"]["appliedCount"] == 3
    assert data["stateAfter"]["daily"]["dayPrizes"][1]["claimed"] is True
    assert data["stateAfter"]["daily"]["weekPrizes"][1]["claimed"] is True
    assert data["stateAfter"]["sign"]["prizes"][10]["claimed"] is True
    assert all("ch" not in (w.get("request") or {}).get("payload", {}) for w in data["writes"])

    # 失败即停且不重试：dt_1 返回 -3 后不再发后续请求
    FakeClient.sign_state = sign_raw(days=11, today=True)
    FakeClient.daily_state = daily_raw(av=25, wav=350, bi=[True, False, False, False, False],
                                      wbi=[True, False, False, False, False])
    FakeClient.fail_dt = True
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取"], fail_dt=True)
    assert rc == 1 and data["ok"] is False and FakeClient.calls == ["dt_1"]
    assert any("活跃值不够" in x for x in data["errors"])

    # 回读不一致：写成功但状态未变，阻断并停止后续写入
    FakeClient.sign_state = sign_raw(days=11, today=True)
    FakeClient.daily_state = daily_raw(av=25, wav=350, bi=[True, False, False, False, False],
                                      wbi=[True, False, False, False, False])
    FakeClient.skip_flip = True
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取"], skip_flip=True)
    assert rc == 1 and data["verified"] is False and FakeClient.calls == ["dt_1"]
    assert any("回读" in x for x in data["errors"])
    print("  ok  签到/领取实时写入门禁、回读与失败即停")


def test_sign_select_options_state_and_size():
    mod = load_mod()
    raw = sign_raw(days=3, claimed={1: True})
    raw["po"] = [False] * 80
    raw["pg"] = [False] * 80
    state = mod.normalize_state({"ok": True, "sign": raw, "daily": daily_raw()})
    sign = state["sign"]
    select_prizes = [p for p in sign["prizes"] if p["kind"] == "select"]
    assert all("selectOptions" not in p for p in select_prizes)
    assert select_prizes[0]["optionCount"] == 81 and select_prizes[1]["optionCount"] == 2
    payload = json.dumps(mod.summarize_state(state), ensure_ascii=False)
    assert len(payload) < 20000, len(payload)

    evo = mod.load_pet_evo_config()
    assert evo.get("6631", {}).get("evoType") == 2
    idx_open = mod.SIGN_PET_RACE_IDS.index(6631)
    evo_opts = mod.build_sign_select_options(1, {}, sign_state=sign, evo_config=evo, owned_races=None)
    opt = evo_opts[idx_open]
    assert opt["requiresPrereq"] is True and opt["prereqOwned"] is None
    assert opt["available"] is False and "拥有精灵缓存不可用" in opt["blockedReason"]

    td = tempfile.mkdtemp()
    owned_ok = os.path.join(td, "owned_ok.json")
    with open(owned_ok, "w", encoding="utf-8") as f:
        json.dump({"pets": [{"raceId": 6623}]}, f)
    races, info = mod.load_owned_races(owned_ok)
    assert races == {6623} and info["available"] is True
    evo_opts = mod.build_sign_select_options(1, {}, sign_state=sign, evo_config=evo, owned_races=races)
    assert evo_opts[idx_open]["available"] is True and evo_opts[idx_open]["prereqOwned"] is True
    owned_miss = os.path.join(td, "owned_miss.json")
    with open(owned_miss, "w", encoding="utf-8") as f:
        json.dump({"pets": [{"raceId": 1}]}, f)
    races2, _ = mod.load_owned_races(owned_miss)
    evo_opts2 = mod.build_sign_select_options(1, {}, sign_state=sign, evo_config=evo, owned_races=races2)
    assert evo_opts2[idx_open]["available"] is False and "前置未拥有" in evo_opts2[idx_open]["blockedReason"]

    # po/pg 已开启/已获得选项阻断
    raw_state = sign_raw(days=1)
    raw_state["po"] = [False] * 80
    raw_state["pg"] = [False] * 80
    raw_state["po"][idx_open] = True
    idx_gain = mod.SIGN_PET_RACE_IDS.index(6782)
    raw_state["pg"][idx_gain] = True
    sign_state = mod.normalize_sign_state(raw_state)
    p_open = mod.make_select_plan(sign_state, index=1, choice="PetOpen:6631", owned_path=owned_ok)
    assert p_open["allowed"] is False and any("已开启" in x for x in p_open["blockedReasons"])
    p_gain = mod.make_select_plan(sign_state, index=1, choice="PetGain:6782")
    assert p_gain["allowed"] is False and any("已获得" in x for x in p_gain["blockedReasons"])
    raw_state2 = sign_raw(days=1)
    raw_state2["po"] = [False] * 80
    raw_state2["pg"] = [False] * 80
    sign_state2 = mod.normalize_sign_state(raw_state2)
    p_prereq = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6631",
                                    owned_path=os.path.join(td, "missing.json"))
    assert p_prereq["allowed"] is False and any("拥有精灵缓存不可用" in x for x in p_prereq["blockedReasons"])
    print("  ok  签到自选状态瘦身、po/pg 占位与 PetOpen 前置校验")


def test_sign_select_options_and_apply():
    mod = load_mod()
    # 选项表：奇数天 80 精灵 + 1 材料补偿；偶数天 2 项（神运极品 + 材料）
    opts = mod.build_sign_select_options(1)
    assert len(opts) == 81
    assert opts[0]["kind"] == "PetOpen" and opts[0]["raceId"] == 6547 and opts[0]["option"] == 0
    assert opts[37]["kind"] == "PetGain" and opts[37]["raceId"] == 6782
    assert opts[80]["kind"] == "Material" and opts[80]["label"] == "微灵星元×20000、金豆×10000"
    even = mod.build_sign_select_options(2)
    assert len(even) == 2 and even[0]["kind"] == "CommonEnhancePrize"
    assert even[0]["label"] == "指定A/S/SS精灵神运极品" and even[1]["label"] == "微灵星元×20000、经验元魂×100"
    assert even[0]["protocol"] == "StrengthenCombo" and even[0]["requiresTargetPet"] is True
    assert even[1]["protocol"] == "StrengthenComboCompensation"
    raw = sign_raw(days=2, claimed={1: True})
    raw["po"] = [True] + [False] * 79
    raw["pg"] = [False] * 80
    bag = [{"id": 123, "raceId": 6547, "name": "[灵初]测试精灵", "level": 100, "bag": "pack"},
           {"id": 124, "raceId": 6631, "name": "[灵初]创界神玄·昆仑", "level": 100, "bag": "pack"}]
    sign = mod.normalize_sign_state(raw, None, bag)
    assert sign["needsSelect"][0]["day"] == 2
    assert sign["petOpen"][0] is True and sign["petGet"][0] is False
    daily = mod.normalize_daily_state(daily_raw())
    # 预览与选项匹配
    p = mod.make_plan("select", {"sign": sign, "daily": daily})
    assert p["allowed"] is True and p["pendingSelect"][0]["day"] == 2
    p_no_pet = mod.make_plan("select", {"sign": sign, "daily": daily},
                             select_index=2, select_option=0, select_choice="指定A/S/SS精灵神运极品")
    assert p_no_pet["allowed"] is False and any("select-pet-id" in x for x in p_no_pet["blockedReasons"])
    p = mod.make_plan("select", {"sign": sign, "daily": daily},
                      select_index=2, select_option=0, select_choice="指定A/S/SS精灵神运极品",
                      select_pet_id=123)
    assert p["allowed"] is True
    assert p["target"]["request"]["payload"] == {"ai": 5784, "bi": 2, "ch": 0, "pi": 123}
    assert p["target"]["request"]["withCi"] is True
    assert p["target"]["selectKind"] == "CommonEnhancePrize" and p["target"]["raceId"] == 6547
    assert p["target"]["petId"] == 123 and p["target"]["guardChoice"].endswith("id=123）")
    assert len(p["candidatePets"]) == 2
    p_mat = mod.make_plan("select", {"sign": sign, "daily": daily},
                          select_index=2, select_option=1)
    assert p_mat["allowed"] is True
    assert p_mat["target"]["request"]["payload"] == {"ai": 5784, "bi": 2, "ch": 1, "pi": -1}
    assert p_mat["target"]["request"]["withCi"] is True
    p_bad_pet = mod.make_plan("select", {"sign": sign, "daily": daily},
                              select_index=2, select_option=0, select_pet_id=9999)
    assert p_bad_pet["allowed"] is False and any("不在背包" in x for x in p_bad_pet["blockedReasons"])
    p_bad = mod.make_plan("select", {"sign": sign, "daily": daily},
                          select_index=2, select_race=9999)
    assert p_bad["allowed"] is False and any("raceId=9999" in x for x in p_bad["blockedReasons"])
    # 目标精灵已达神运极品时阻断
    bag_reached = [dict(bag[0], reachCombo=True)]
    sign_reached = mod.normalize_sign_state(raw, None, bag_reached)
    p_reached = mod.make_select_plan(sign_reached, index=2, option=0, pet_id=123)
    assert p_reached["allowed"] is False and any("已达到神运极品" in x for x in p_reached["blockedReasons"])
    # 已领/未达到/固定档位阻断
    raw_claimed = sign_raw(days=2, claimed={1: True, 2: True})
    s_claimed = mod.normalize_sign_state(raw_claimed)
    p_claimed = mod.make_select_plan(s_claimed, index=2, choice="PetOpen:6547")
    assert p_claimed["allowed"] is False and any("已领取" in x for x in p_claimed["blockedReasons"])
    s_unreached = mod.normalize_sign_state(sign_raw(days=1))
    p_unreached = mod.make_select_plan(s_unreached, index=2, choice="PetOpen:6547")
    assert p_unreached["allowed"] is False and any("尚未达到" in x for x in p_unreached["blockedReasons"])

    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "daily-select.json")
    task_path = os.path.join(td, "task.json")
    with open(task_path, "w", encoding="utf-8") as f:
        json.dump({"task": "test"}, f)

    class FakeClient:
        sign_state = None
        daily_state = None
        calls = []
        skip_po = False
        even_target = False
        skip_reach = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "1019_0" in js and "1008_20170623_dt_0" in js:
                return {"ok": True, "sign": json.loads(json.dumps(self.sign_state)),
                        "daily": json.loads(json.dumps(self.daily_state)),
                        "petNames": {"6547": "[灵初]测试精灵", "6631": "[灵初]创界神玄·昆仑"},
                        "bagPets": [{"id": 123, "raceId": 6547, "name": "[灵初]测试精灵", "level": 100,
                                     "reachCombo": self.even_target and not self.skip_reach}]}
            if "1019_1" in js:
                self.calls.append("sign_bonus")
                # 从 JS 配置中解析 payload，校验 ch/pi 透传
                import re
                m = re.search(r'"payload": (\{[^}]*\})', js)
                payload = json.loads(m.group(1))
                self.calls.append(payload)
                if payload["bi"] == 1 and payload["ch"] == 0:
                    self.sign_state["b1"]["oo"] = True
                    if not self.skip_po:
                        self.sign_state["po"][0] = True
                if payload["bi"] == 2 and payload["ch"] == 0 and payload.get("pi") == 123:
                    self.sign_state["b2"]["oo"] = True
                    if not self.skip_reach:
                        self.even_target = True
                if payload["bi"] == 2 and payload["ch"] == 1 and payload.get("pi") == -1:
                    self.sign_state["b2"]["oo"] = True
                return {"r": 1}
            raise AssertionError("unexpected eval: " + js[:120])

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})
    guard_calls = []
    mod.guard_select_step = lambda path, choice: guard_calls.append((path, choice)) or "ok"

    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.daily_state = daily_raw()
    FakeClient.calls = []
    FakeClient.even_target = False
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--out", out_path, "--throttle-ms", "0"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == []
    assert data["plan"]["pendingSelect"][0]["day"] == 1
    assert len(data["plan"]["pendingSelect"]) == 1

    # 自定义选项名也匹配到带游戏名的 label
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--select-index", "1", "--select-race", "6547",
                       "--select-choice", "PetOpen:6547", "--out", out_path])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["plan"]["target"]["label"] == "签到第 1 天任选：[灵初]测试精灵(PetOpen:6547)"

    FakeClient.calls = []
    guard_calls.clear()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--select-index", "1", "--select-race", "6547",
                       "--select-choice", "PetOpen:6547", "--select-task", task_path,
                       "--apply", "--user-said", "选TA：PetOpen:6547", "--out", out_path,
                       "--throttle-ms", "0"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert guard_calls == [(task_path, "[灵初]测试精灵(PetOpen:6547)")]
    assert data["plan"]["target"]["choice"] == "[灵初]测试精灵(PetOpen:6547)"
    assert FakeClient.calls == ["sign_bonus", {"ai": 5784, "bi": 1, "ch": 0}]
    assert data["summary"]["applied"]["option"] == 0 and data["summary"]["applied"]["raceId"] == 6547
    assert data["stateAfter"]["sign"]["prizes"][0]["claimed"] is True
    assert data["summary"]["pendingSelect"] == []

    # 偶数天神运极品：目标实例 pi 与 ci 透传、契约 surface 带目标精灵、回读 reachCombo
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.daily_state = daily_raw()
    FakeClient.calls = []
    FakeClient.even_target = False
    guard_calls.clear()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--select-index", "2", "--select-option", "0",
                       "--select-choice", "指定A/S/SS精灵神运极品", "--select-pet-id", "123",
                       "--select-task", task_path, "--apply", "--user-said", "选TA：神运极品",
                       "--out", out_path, "--throttle-ms", "0"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["sign_bonus", {"ai": 5784, "bi": 2, "ch": 0, "pi": 123}]
    assert guard_calls == [(task_path, "指定A/S/SS精灵神运极品（[灵初]测试精灵 id=123）")]
    assert data["writes"][0]["request"]["withCi"] is True
    assert data["summary"]["applied"]["petId"] == 123
    # 神运极品写后 reachCombo 未回读确认 -> 失败
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.calls = []
    FakeClient.even_target = False
    FakeClient.skip_reach = True
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--select-index", "2", "--select-option", "0",
                       "--select-choice", "指定A/S/SS精灵神运极品", "--select-pet-id", "123",
                       "--select-task", task_path, "--apply", "--user-said", "选TA：神运极品",
                       "--out", out_path, "--throttle-ms", "0"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 1 and data["verified"] is False and any("checkPetIsReachCombo" in x for x in data["errors"])
    FakeClient.skip_reach = False
    # 偶数天材料补偿：ch=1, pi=-1, withCi
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.calls = []
    guard_calls.clear()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--select-index", "2", "--select-option", "1",
                       "--select-choice", "微灵星元×20000、经验元魂×100", "--select-task", task_path,
                       "--apply", "--user-said", "选材料补偿", "--out", out_path, "--throttle-ms", "0"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["sign_bonus", {"ai": 5784, "bi": 2, "ch": 1, "pi": -1}]
    assert guard_calls == [(task_path, "微灵星元×20000、经验元魂×100")]
    assert data["writes"][0]["request"]["withCi"] is True

    # po/pg 未反映目标精灵状态时回读失败
    class SkipClient(FakeClient):
        skip_po = True
    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": SkipClient})
    SkipClient.sign_state = sign_raw(days=1, claimed={})
    SkipClient.sign_state["po"] = [False] * 80
    SkipClient.sign_state["pg"] = [False] * 80
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "select", "--select-index", "1", "--select-race", "6547",
                       "--select-choice", "PetOpen:6547", "--select-task", task_path,
                       "--apply", "--user-said", "选TA：PetOpen:6547", "--out", out_path,
                       "--throttle-ms", "0"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 1 and data["verified"] is False
    assert any("po/pg" in x for x in data["errors"])

    # CLI 门禁：select 参数互斥/写操作必填契约与选项
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "info", "--select-index", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "info", "--select-pet-id", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--select-pet-id", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--apply", "--user-said", "选TA", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--select-index", "1", "--apply",
                         "--user-said", "选TA", "--out", out_path]) == 2
    print("  ok  签到自选选项表、神运极品 StrengthenCombo 协议、po/pg 回读、契约步骤与 CLI 门禁")


def test_cli_guards():
    mod = load_mod()
    td = tempfile.mkdtemp()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "sign", "--apply"]) == 2
        assert mod.main(["--op", "claim", "--apply", "--out", os.path.join(td, "x.json")]) == 2
        # 结果禁止写回仓库内
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


if __name__ == "__main__":
    test_state_normalization_and_plans()
    test_fixed_reward_only_and_unknown_block()
    test_response_error_and_js_contract()
    test_live_sign_and_claim_apply()
    test_sign_select_options_state_and_size()
    test_sign_select_options_and_apply()
    test_cli_guards()
    print("aoqi-daily 测试全部通过")
