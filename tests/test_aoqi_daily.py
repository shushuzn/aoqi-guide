#!/usr/bin/env python3
"""aoqi-daily.py 每日签到与每日活跃奖励接口包装测试。"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import importlib.util
import io
import json
import os
import subprocess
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
    assert mod.normalize_sign_state(raw_sign | {"r": 1, "$": "3--117"})["signDays"] == 3
    assert mod.normalize_daily_state(raw_daily | {"r": 1, "$": "3--117"})["dayActiveValue"] == 25
    try:
        mod.normalize_sign_state(raw_sign | {"r": 1, "$": "1-1000"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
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
        "payload": {"ai": 5784, "bi": 11}, "withCi": True,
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
    assert mod._response_error({"r": 1, "$": "3--117"}) is None
    assert mod._response_error({"r": 0}) is None
    assert mod._response_error({"r": 0}, strict_one=True) is not None
    assert mod._response_error({}, strict_one=True) is not None
    js = mod.build_read_js()
    assert "1019_0" in js and "1008_20170623_dt_0" in js and "ExtMap" in js
    assert "bagPets" in js and "checkPetIsReachCombo" in js and "StrengthenComboItem" in js
    assert "await ensurePetDataHydrated(petSvc)" in js and "getMyPets(0, false)" in js
    assert "petDeadline" in js and "等待 PetDataService 精灵数据超时" in js
    wjs = mod.build_xt_js("TimelinessActExtension", "1008_20170623_dt_1", {"bi": 1}, with_change_set=True)
    assert "TimelinessActExtension" in wjs and "getNewChangeSetId" in wjs and '"withCi": true' in wjs
    sjs = mod.build_xt_js("SignGetPrize", "1019_1", {"ai": 5784, "bi": 11}, with_change_set=True)
    assert '"withCi": true' in sjs and "getNewChangeSetId" in sjs and "5784" in sjs
    print("  ok  回包判定与 JS 构造")


def test_read_js_retries_until_pet_data_ready():
    mod = load_mod()
    js = mod.build_read_js(1200)
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const cfg = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const listeners = {};
let petCalls = 0;
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    let resp = { r: 1 };
    if (cmd === '1019_0') resp = { r: 1, t: 2, hs: false };
    else if (cmd === '1008_20170623_dt_0') resp = { r: 1, av: 10, wav: 20, bi: [false], wbi: [false] };
    setImmediate(() => (listeners[cmd] || []).forEach((fn) => fn({ params: resp })));
  },
};
const pd = {
  getMyPets: () => {
    petCalls += 1;
    if (petCalls < 3) throw new Error("Cannot read properties of undefined (reading 'myPetArr')");
    return [{ id: 101, raceId: cfg.raceId, name: '测试精灵', level: 120 }];
  },
};
global.window = { AQLib: {
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: (name) => {
    if (name === 'PetDataService') return pd;
    if (name === 'StrengthenComboService') return { checkPetIsReachCombo: () => true };
    return null;
  } },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, petCalls }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "read.js")
        cfg_path = os.path.join(td, "cfg.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"raceId": mod.SIGN_PET_RACE_IDS[0]}, f)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, cfg_path],
                              capture_output=True, text=True, timeout=20)
        assert proc.returncode == 0, proc.stderr
        r = json.loads(proc.stdout.strip())
    assert r["petCalls"] == 3
    assert r["out"]["ok"] is True and r["out"]["error"] is None
    assert [p["id"] for p in r["out"]["bagPets"]] == [101]
    print("  ok  每日读取 JS 在 myPetArr 未就绪时重试并成功读取精灵")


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
        fail_read = False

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
                if self.fail_read:
                    raise RuntimeError("读取每日/签到状态失败：Cannot read properties of undefined (reading 'myPetArr')")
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
                assert '"withCi": true' in js and "getNewChangeSetId" in js
                self.calls.append("sign_bonus")
                if not self.skip_flip:
                    self.sign_state["b11"]["oo"] = True
                return {"r": 1}
            raise AssertionError("unexpected eval: " + js[:120])

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, fail_dt=False, skip_flip=False, sign_timeout=False, fail_read=False):
        FakeClient.calls = []
        FakeClient.fail_dt = fail_dt
        FakeClient.skip_flip = skip_flip
        FakeClient.sign_timeout = sign_timeout
        FakeClient.fail_read = fail_read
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
    assert all((w.get("request") or {}).get("withCi") is True for w in data["writes"])

    # 失败即停且不重试：dt_1 返回 -3 后不再发后续请求
    FakeClient.sign_state = sign_raw(days=11, today=True)
    FakeClient.daily_state = daily_raw(av=25, wav=350, bi=[True, False, False, False, False],
                                      wbi=[True, False, False, False, False])
    FakeClient.fail_dt = True
    rc, data = run(["--op", "claim", "--apply", "--user-said", "领取"], fail_dt=True)
    assert rc == 1 and data["ok"] is False and FakeClient.calls == ["dt_1"]
    assert any("活跃值不够" in x for x in data["errors"])

    # 读取状态失败时 CLI 必须只报错误并退出 1，不能在 plan 为空时抛 AttributeError
    rc, data = run(["--op", "claim"], fail_read=True)
    assert rc == 1 and data["ok"] is False and data["plan"] is None
    assert any("myPetArr" in x for x in data["errors"])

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
    owned_full = os.path.join(td, "owned_full.json")
    with open(owned_full, "w", encoding="utf-8") as f:
        json.dump({"scannedAt": "2026-12-29T12:00:00Z", "pets": [
            {"id": 700, "raceId": 6623, "name": "前置精灵", "level": 100, "bag": "pack"},
            {"id": 701, "raceId": 6623, "name": "仓库前置", "level": 120, "bag": "vip"},
        ]}, f)
    pets_full, info_full = mod.load_owned_pets(owned_full)
    assert len(pets_full) == 2 and info_full["totalPets"] == 2 and info_full["petCount"] == 1
    assert info_full["stale"] in (True, False) and info_full["ageSec"] is not None
    owned_bad = os.path.join(td, "owned_bad.json")
    with open(owned_bad, "w", encoding="utf-8") as f:
        f.write("{broken")
    pets_bad, info_bad = mod.load_owned_pets(owned_bad)
    assert pets_bad == [] and info_bad["available"] is False and "读取失败" in info_bad["error"]
    with open(owned_bad, "w", encoding="utf-8") as f:
        json.dump({"pets": [{"raceId": "bad"}]}, f)
    pets_bad2, info_bad2 = mod.load_owned_pets(owned_bad)
    assert pets_bad2 == [] and info_bad2["available"] is False and "raceId 非法" in info_bad2["error"]
    p_evo = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6631", owned_path=owned_full)
    assert p_evo["allowed"] is True
    ep = p_evo["target"]["evoPlan"]
    assert p_evo["target"]["evoType"] == 2 and ep["mode"] == "evolve"
    assert ep["pi"] == 700 and ep["ch"] == 1 and ep["evi"] == 713 and p_evo["target"]["prereqId"] == 700
    p_evo_pin = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6631",
                                     prereq_id=701, owned_path=owned_full)
    assert p_evo_pin["allowed"] is True and p_evo_pin["target"]["evoPlan"]["pi"] == 701
    assert p_evo_pin["target"]["evoPlan"]["needsMoveToBag"] is True
    p_evo_bad = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6631",
                                     prereq_id=999, owned_path=owned_full)
    assert p_evo_bad["allowed"] is False and any("select-prereq-id=999" in x for x in p_evo_bad["blockedReasons"])
    p_direct = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6547", owned_path=owned_full)
    assert p_direct["allowed"] is True
    assert p_direct["target"]["evoPlan"]["mode"] == "new"
    assert p_direct["target"]["evoPlan"]["pi"] == -1 and p_direct["target"]["evoPlan"]["ch"] == 0
    assert p_direct["target"]["evoPlan"]["evi"] == 701
    # evoType=3 且已拥有官方前置 5257 时必须优先继承，不能固定走直接新获得
    owned_req = os.path.join(td, "owned_req.json")
    with open(owned_req, "w", encoding="utf-8") as f:
        json.dump({"scannedAt": "2026-12-29T12:00:00Z", "pets": [
            {"id": 702, "raceId": 5257, "name": "灵初前置", "level": 120, "bag": "pack"},
            {"id": 703, "raceId": 5257, "name": "仓库前置", "level": 100, "bag": "vip"},
        ]}, f)
    p_inherit = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6547", owned_path=owned_req)
    assert p_inherit["allowed"] is True
    eip = p_inherit["target"]["evoPlan"]
    assert eip["mode"] == "evolve" and eip["pi"] == 702 and eip["ch"] == 1 and eip["evi"] == 701
    assert p_inherit["target"]["prereqId"] == 702
    p_inherit_pin = mod.make_select_plan(sign_state2, index=1, choice="PetOpen:6547",
                                         prereq_id=703, owned_path=owned_req)
    assert p_inherit_pin["allowed"] is True
    assert p_inherit_pin["target"]["evoPlan"]["pi"] == 703
    assert p_inherit_pin["target"]["evoPlan"]["needsMoveToBag"] is True
    print("  ok  签到自选状态瘦身、po/pg 占位、PetOpen 前置实例与 cmdEvoId 校验")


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
    bag = [{"id": 123, "raceId": 6547, "name": "[灵初]测试精灵", "level": 100, "bag": "pack",
            "reachCombo": False},
           {"id": 124, "raceId": 6631, "name": "[灵初]创界神玄·昆仑", "level": 100, "bag": "pack",
            "reachCombo": False}]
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
    # option+race 组合与单独 race 一致：唯一匹配时自动补全 selectedRaceId 并选中目标实例
    p_opt_race = mod.make_select_plan(sign, index=2, option=0, race=6547)
    assert p_opt_race["allowed"] is True
    assert p_opt_race["target"]["petId"] == 123 and p_opt_race["selectedRaceId"] == 6547
    # 神运极品目标 reachCombo 缺失/None 时必须写前阻断，不能当作未达
    bag_unknown = [{"id": 123, "raceId": 6547, "name": "[灵初]测试精灵", "level": 100, "bag": "pack"}]
    sign_unknown = mod.normalize_sign_state(raw, None, bag_unknown)
    p_unknown = mod.make_select_plan(sign_unknown, index=2, option=0, pet_id=123)
    assert p_unknown["allowed"] is False
    assert any("无法确认" in x and "reachCombo" in x for x in p_unknown["blockedReasons"])
    bag_unknown2 = [dict(bag[0], reachCombo=None, reachComboError="mock error")]
    sign_unknown2 = mod.normalize_sign_state(raw, None, bag_unknown2)
    p_unknown2 = mod.make_select_plan(sign_unknown2, index=2, option=0, pet_id=123)
    assert p_unknown2["allowed"] is False and any("mock error" in x for x in p_unknown2["blockedReasons"])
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

    opt_by_race = {int(o["raceId"]): int(o["option"]) for o in opts if o.get("raceId")}
    owned_cache = os.path.join(td, "owned.json")

    class FakeClient:
        sign_state = None
        daily_state = None
        calls = []
        skip_po = False
        even_target = False
        skip_reach = False
        omit_reach_after = False
        snapshot_pets = []
        snapshot_ok = True
        snapshot_errors = []
        select_kind = "PetOpen"
        skip_pg_after_evo = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            import re
            if "1022_1" in js:
                m = re.search(r"const cfg = (\{.*?\});", js)
                assert m, "1022_1 cfg missing"
                cfg = json.loads(m.group(1))
                self.calls.append("pet_evo")
                self.calls.append(cfg)
                target_race = int(cfg["ri"])
                if not self.skip_pg_after_evo:
                    idx = self.option_by_race.get(target_race)
                    if idx is not None:
                        self.sign_state["pg"][idx] = True
                if int(cfg["pi"]) > 0:
                    self.snapshot_pets = [p for p in self.snapshot_pets if int(p.get("id") or 0) != int(cfg["pi"])]
                if not any(int(p.get("raceId") or 0) == target_race for p in self.snapshot_pets):
                    self.snapshot_pets.append({
                        "id": 900 + target_race % 50, "raceId": target_race,
                        "name": "获得精灵", "level": 100, "bag": "pack",
                    })
                after_pack = copy.deepcopy(self.snapshot_pets)
                return {
                    "ok": True, "writeAttempted": 1, "writeOk": 1, "ambiguousWrite": 0,
                    "response": {"r": 1}, "move": None, "errors": [],
                    "after": {"pack": after_pack, "warehouse": []},
                }
            if "viewAllPetInWarehouse" in js:
                return {
                    "ok": self.snapshot_ok,
                    "errors": list(self.snapshot_errors),
                    "pets": copy.deepcopy(self.snapshot_pets),
                    "readAt": "2026-12-30T00:00:00Z",
                }
            if "1019_0" in js and "1008_20170623_dt_0" in js:
                pet = {"id": 123, "raceId": 6547, "name": "[灵初]测试精灵", "level": 100}
                omit_reach = self.omit_reach_after and self.sign_state.get("b2", {}).get("oo")
                if not omit_reach:
                    pet["reachCombo"] = self.even_target and not self.skip_reach
                else:
                    pet["reachComboError"] = "mock reachCombo missing"
                return {
                    "ok": True, "sign": json.loads(json.dumps(self.sign_state)),
                    "daily": json.loads(json.dumps(self.daily_state)),
                    "petNames": {"6547": "[灵初]测试精灵", "6631": "[灵初]创界神玄·昆仑"},
                    "bagPets": [pet],
                    "reachComboError": pet.get("reachComboError"),
                }
            if "1019_1" in js:
                assert '"withCi": true' in js and "getNewChangeSetId" in js
                self.calls.append("sign_bonus")
                m = re.search(r'"payload": (\{[^}]*\})', js)
                payload = json.loads(m.group(1))
                self.calls.append(payload)
                if "pi" not in payload:
                    ch = int(payload["ch"])
                    self.sign_state[f"b{int(payload['bi'])}"]["oo"] = True
                    if self.select_kind == "PetGain":
                        self.sign_state["pg"][ch] = True
                        target_race = next((r for r, i in self.option_by_race.items() if i == ch), None)
                        if target_race and not any(int(p.get("raceId") or 0) == target_race for p in self.snapshot_pets):
                            self.snapshot_pets.append({
                                "id": 900 + target_race % 50, "raceId": target_race,
                                "name": "直接获得", "level": 100, "bag": "pack",
                            })
                    elif not self.skip_po:
                        self.sign_state["po"][ch] = True
                if payload["bi"] == 2 and payload["ch"] == 0 and payload.get("pi") == 123:
                    self.sign_state["b2"]["oo"] = True
                    if not self.skip_reach:
                        self.even_target = True
                if payload["bi"] == 2 and payload["ch"] == 1 and payload.get("pi") == -1:
                    self.sign_state["b2"]["oo"] = True
                return {"r": 1}
            raise AssertionError("unexpected eval: " + js[:120])

    FakeClient.option_by_race = opt_by_race
    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})
    guard_calls = []
    mod.guard_select_step = lambda path, choice: guard_calls.append((path, choice)) or "ok"

    def reset_fake(kind="PetOpen"):
        FakeClient.skip_po = False
        FakeClient.even_target = False
        FakeClient.skip_reach = False
        FakeClient.omit_reach_after = False
        FakeClient.snapshot_ok = True
        FakeClient.snapshot_errors = []
        FakeClient.select_kind = kind
        FakeClient.skip_pg_after_evo = False
        FakeClient.snapshot_pets = [
            {"id": 500, "raceId": 5000, "name": "占位精灵", "level": 100, "bag": "pack"},
        ]

    def run_cli(extra):
        cmd = list(extra)
        if "--owned-cache" not in cmd:
            cmd += ["--owned-cache", owned_cache]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(cmd + ["--out", out_path, "--throttle-ms", "0"])
        with open(out_path, encoding="utf-8") as f:
            data = json.load(f)
        return rc, data

    reset_fake()
    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.daily_state = daily_raw()
    FakeClient.calls = []
    rc, data = run_cli(["--op", "select"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == []
    assert data["plan"]["pendingSelect"][0]["day"] == 1
    assert len(data["plan"]["pendingSelect"]) == 1

    # 自定义选项名也匹配到带游戏名的 label
    rc, data = run_cli(["--op", "select", "--select-index", "1", "--select-race", "6547",
                        "--select-choice", "PetOpen:6547"])
    assert rc == 0 and data["plan"]["target"]["label"] == "签到第 1 天任选：[灵初]测试精灵(PetOpen:6547)"

    # PetOpen evoType=3：1019_1 开启后串接 1022_1 直接新获得，写后回读 pg 与实时精灵
    FakeClient.calls = []
    guard_calls.clear()
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-race", "6547",
        "--select-choice", "PetOpen:6547", "--select-task", task_path,
        "--owned-cache", owned_cache, "--apply", "--user-said", "选TA：PetOpen:6547",
    ])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert guard_calls == [(task_path, "[灵初]测试精灵(PetOpen:6547)")]
    assert data["plan"]["target"]["choice"] == "[灵初]测试精灵(PetOpen:6547)"
    assert FakeClient.calls[:2] == ["sign_bonus", {"ai": 5784, "bi": 1, "ch": 0}]
    assert FakeClient.calls[2] == "pet_evo"
    evo_cfg = FakeClient.calls[3]
    assert evo_cfg["pi"] == -1 and evo_cfg["ch"] == 0 and evo_cfg["ri"] == 6547 and evo_cfg["evi"] == 701
    assert data["writes"][0]["request"]["withCi"] is True
    assert len(data["writes"]) == 2 and data["writes"][1]["kind"] == "petEvo"
    assert data["summary"]["applied"]["option"] == 0 and data["summary"]["applied"]["raceId"] == 6547
    assert data["summary"]["applied"]["evoVerified"] is True
    assert data["summary"]["applied"]["evo"]["mode"] == "new"
    assert data["stateAfter"]["sign"]["prizes"][0]["claimed"] is True
    assert data["writes"][1]["verified"] is True
    assert data["summary"]["pendingSelect"] == []
    with open(owned_cache, encoding="utf-8") as f:
        cache_after = json.load(f)
    assert any(int(p.get("raceId") or 0) == 6547 for p in cache_after["pets"])

    # PetOpen evoType=2：实时快照自动选前置实例并发送 pi=<前置>, ch=1
    reset_fake()
    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.snapshot_pets.append(
        {"id": 700, "raceId": 6623, "name": "前置精灵", "level": 100, "bag": "pack"})
    FakeClient.calls = []
    guard_calls.clear()
    idx_6631 = opt_by_race[6631]
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-option", str(idx_6631),
        "--select-choice", "PetOpen:6631", "--select-task", task_path,
        "--owned-cache", owned_cache, "--apply", "--user-said", "选TA：PetOpen:6631",
    ])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls[:2] == ["sign_bonus", {"ai": 5784, "bi": 1, "ch": idx_6631}]
    assert FakeClient.calls[2] == "pet_evo"
    evo_cfg = FakeClient.calls[3]
    assert evo_cfg["pi"] == 700 and evo_cfg["ch"] == 1 and evo_cfg["ri"] == 6631 and evo_cfg["evi"] == 713
    assert data["summary"]["applied"]["evo"]["mode"] == "evolve"
    assert data["summary"]["applied"]["evo"]["pi"] == 700
    assert data["writes"][1]["verified"] is True
    with open(owned_cache, encoding="utf-8") as f:
        cache_after = json.load(f)
    assert any(int(p.get("raceId") or 0) == 6631 for p in cache_after["pets"])
    assert not any(int(p.get("id") or 0) == 700 for p in cache_after["pets"])

    # PetOpen 前置不在实时快照：零写入中止
    reset_fake()
    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.calls = []
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-option", str(idx_6631),
        "--select-choice", "PetOpen:6631", "--select-task", task_path,
        "--owned-cache", owned_cache, "--apply", "--user-said", "选TA：PetOpen:6631",
    ])
    assert rc == 0 and data["applied"] is False and data["blocked"] is True
    assert FakeClient.calls == [] and data["writeAttempted"] == 0
    assert any("前置" in x for x in data["plan"]["blockedReasons"])

    # 实时快照读取失败：零写入中止
    reset_fake()
    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.snapshot_ok = False
    FakeClient.snapshot_errors = ["warehouse timeout"]
    FakeClient.calls = []
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-choice", "PetOpen:6547",
        "--select-task", task_path, "--owned-cache", owned_cache, "--apply",
        "--user-said", "选TA：PetOpen:6547",
    ])
    assert rc == 1 and data["applied"] is False and FakeClient.calls == []
    assert data["writeAttempted"] == 0
    assert any("已中止写入" in x and "warehouse timeout" in x for x in data["errors"])

    # PetGain：1019_1 直接获得，不回发 1022_1；回读 pg 与实时精灵
    reset_fake(kind="PetGain")
    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.calls = []
    idx_6782 = opt_by_race[6782]
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-option", str(idx_6782),
        "--select-choice", "PetGain:6782", "--select-task", task_path,
        "--owned-cache", owned_cache, "--apply", "--user-said", "选TA：PetGain:6782",
    ])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["sign_bonus", {"ai": 5784, "bi": 1, "ch": idx_6782}]
    assert len(data["writes"]) == 1 and data["verified"] is True
    assert data["writes"][0]["request"]["withCi"] is True
    assert "evo" not in (data["summary"]["applied"] or {})

    # PetOpen 串接 1022_1 后 pg 仍未置位 -> 回读失败
    reset_fake()
    FakeClient.sign_state = sign_raw(days=1, claimed={})
    FakeClient.sign_state["po"] = [False] * 80
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.skip_pg_after_evo = True
    FakeClient.calls = []
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-choice", "PetOpen:6547",
        "--select-task", task_path, "--owned-cache", owned_cache, "--apply",
        "--user-said", "选TA：PetOpen:6547",
    ])
    assert rc == 1 and data["verified"] is False
    assert any("pg[0]" in x and "尚未实际获得" in x for x in data["errors"])

    # 偶数天神运极品：目标实例 pi 与 ci 透传、契约 surface 带目标精灵、回读 reachCombo
    reset_fake()
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.daily_state = daily_raw()
    FakeClient.calls = []
    guard_calls.clear()
    rc, data = run_cli([
        "--op", "select", "--select-index", "2", "--select-option", "0",
        "--select-choice", "指定A/S/SS精灵神运极品", "--select-pet-id", "123",
        "--select-task", task_path, "--apply", "--user-said", "选TA：神运极品",
    ])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["sign_bonus", {"ai": 5784, "bi": 2, "ch": 0, "pi": 123}]
    assert guard_calls == [(task_path, "指定A/S/SS精灵神运极品（[灵初]测试精灵 id=123）")]
    assert data["writes"][0]["request"]["withCi"] is True
    assert data["summary"]["applied"]["petId"] == 123

    # 神运极品写后 reachCombo 未回读确认 -> 失败
    reset_fake()
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.skip_reach = True
    FakeClient.calls = []
    rc, data = run_cli([
        "--op", "select", "--select-index", "2", "--select-option", "0",
        "--select-choice", "指定A/S/SS精灵神运极品", "--select-pet-id", "123",
        "--select-task", task_path, "--apply", "--user-said", "选TA：神运极品",
    ])
    assert rc == 1 and data["verified"] is False and any("checkPetIsReachCombo" in x for x in data["errors"])

    # 神运极品写后 reachCombo 字段缺失 -> 不能因缺少 key 跳过校验
    reset_fake()
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.omit_reach_after = True
    FakeClient.calls = []
    rc, data = run_cli([
        "--op", "select", "--select-index", "2", "--select-option", "0",
        "--select-choice", "指定A/S/SS精灵神运极品", "--select-pet-id", "123",
        "--select-task", task_path, "--apply", "--user-said", "选TA：神运极品",
    ])
    assert rc == 1 and data["verified"] is False
    assert any("checkPetIsReachCombo" in x and "未确认为 true" in x for x in data["errors"])

    # 偶数天材料补偿：ch=1, pi=-1, withCi
    reset_fake()
    FakeClient.sign_state = sign_raw(days=2, claimed={1: True})
    FakeClient.sign_state["po"] = [True] + [False] * 79
    FakeClient.sign_state["pg"] = [False] * 80
    FakeClient.calls = []
    guard_calls.clear()
    rc, data = run_cli([
        "--op", "select", "--select-index", "2", "--select-option", "1",
        "--select-choice", "微灵星元×20000、经验元魂×100", "--select-task", task_path,
        "--apply", "--user-said", "选材料补偿",
    ])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["sign_bonus", {"ai": 5784, "bi": 2, "ch": 1, "pi": -1}]
    assert guard_calls == [(task_path, "微灵星元×20000、经验元魂×100")]
    assert data["writes"][0]["request"]["withCi"] is True

    # po/pg 未反映目标精灵状态时回读失败
    class SkipClient(FakeClient):
        skip_po = True
    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": SkipClient})
    reset_fake()
    SkipClient.sign_state = sign_raw(days=1, claimed={})
    SkipClient.sign_state["po"] = [False] * 80
    SkipClient.sign_state["pg"] = [False] * 80
    SkipClient.calls = []
    rc, data = run_cli([
        "--op", "select", "--select-index", "1", "--select-race", "6547",
        "--select-choice", "PetOpen:6547", "--select-task", task_path,
        "--owned-cache", owned_cache, "--apply", "--user-said", "选TA：PetOpen:6547",
    ])
    assert rc == 1 and data["verified"] is False
    assert any("po/pg" in x for x in data["errors"])
    assert "pet_evo" not in SkipClient.calls

    # CLI 门禁：select 参数互斥/写操作必填契约与选项
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "info", "--select-index", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "info", "--select-pet-id", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "info", "--select-prereq-id", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--select-pet-id", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--select-prereq-id", "1", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--apply", "--user-said", "选TA", "--out", out_path]) == 2
        assert mod.main(["--op", "select", "--select-index", "1", "--apply",
                         "--user-said", "选TA", "--out", out_path]) == 2
    print("  ok  签到自选选项表、神运极品 StrengthenCombo 协议、po/pg 回读、契约步骤与 CLI 门禁")


def test_malformed_sign_bag_pets_rejected():
    mod = load_mod()
    raw = sign_raw(days=2, claimed={1: True})
    bad_bags = [
        "bad",
        ["bad"],
        [{"id": 0, "raceId": 6547}],
        [{"id": 123, "raceId": "bad"}],
        [{"id": 123, "raceId": 6547, "level": "bad"}],
        [{"id": 123, "raceId": 6547, "reachCombo": "yes"}],
    ]
    for bad in bad_bags:
        try:
            mod.normalize_sign_state(raw, None, bad)
        except RuntimeError as exc:
            assert "签到背包精灵" in str(exc), exc
        else:
            raise AssertionError(f"应拒绝畸形签到背包精灵：{bad}")
    try:
        mod.normalize_state({"ok": True, "sign": raw, "daily": daily_raw(), "bagPets": "bad"})
    except RuntimeError as exc:
        assert "bagPets" in str(exc)
    else:
        raise AssertionError("bagPets 非数组应拒绝")
    print("  ok  签到快照 bagPets 畸形条目与非法结构严格拒绝")


def test_cli_guards():
    mod = load_mod()
    td = tempfile.mkdtemp()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "sign", "--apply"]) == 2
        assert mod.main(["--op", "claim", "--apply", "--out", os.path.join(td, "x.json")]) == 2
        # 结果禁止写回仓库内
        assert mod.main(["--op", "info", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


def test_owned_cache_freshness_rejects_future_and_bad_limit():
    mod = load_mod()
    now = dt.datetime(2026, 12, 31, 10, 0, tzinfo=dt.timezone.utc)
    future = mod._owned_cache_freshness("2026-12-31T10:10:00Z", now=now)
    assert future["stale"] is True and future["ageSec"] == -600, future
    skew = mod._owned_cache_freshness("2026-12-31T10:04:00Z", now=now)
    assert skew["stale"] is False and skew["ageSec"] == 0, skew
    fresh = mod._owned_cache_freshness("2026-12-31T09:50:00Z", now=now)
    assert fresh["stale"] is False and fresh["ageSec"] == 600, fresh
    bad_time = mod._owned_cache_freshness("not-a-time", now=now)
    assert bad_time["stale"] is True, bad_time
    try:
        mod._owned_cache_freshness("2026-12-31T09:50:00Z", now=now, max_age_sec=-1)
    except ValueError as exc:
        assert "max_age_sec" in str(exc)
    else:
        raise AssertionError("负数 max_age_sec 应报错")
    print("  ok  拥有缓存新鲜度拒绝未来时间戳与非法上限")


if __name__ == "__main__":
    test_state_normalization_and_plans()
    test_fixed_reward_only_and_unknown_block()
    test_response_error_and_js_contract()
    test_read_js_retries_until_pet_data_ready()
    test_live_sign_and_claim_apply()
    test_sign_select_options_state_and_size()
    test_sign_select_options_and_apply()
    test_malformed_sign_bag_pets_rejected()
    test_owned_cache_freshness_rejects_future_and_bad_limit()
    test_cli_guards()
    print("aoqi-daily 测试全部通过")
