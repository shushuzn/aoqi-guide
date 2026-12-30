#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-acquire-utils.py 公共宠物获取/进化工具离线测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-pet-acquire-utils.py")
NODE = "node"


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_pet_acquire_utils_t", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_resolve_routes_and_validation():
    mod = load_mod()
    evo3 = {"evoType": 3, "cmdEvoId": 756, "requiredRaces": [5918]}
    # 目标已拥有（仓库）阻断
    meta, err = mod.resolve_pet_acquisition(
        "PetOpen", 6916, [], [{"id": 1, "raceId": 6916, "bag": "vip"}], evo=evo3)
    assert meta is None and "目标精灵已拥有" in err
    # evoType=3 有前置固定继承：背包优先、等级最高
    pack = [{"id": 10, "raceId": 5918, "bag": "pack", "level": 100},
            {"id": 11, "raceId": 5918, "bag": "pack", "level": 120},
            {"id": 12, "raceId": 5918, "bag": "vip", "level": 200}]
    meta, err = mod.resolve_pet_acquisition("PetOpen", 6916, pack, [], label="洛萨", evo=evo3)
    assert err is None and meta["directNew"] is False and meta["ch"] == 1 and meta["pi"] == 11
    assert meta["predRaceId"] == 5918 and meta["needsMoveToBag"] is False
    # 唯一前置在仓库时要求取回
    meta, err = mod.resolve_pet_acquisition(
        "PetOpen", 6916, [], [{"id": 12, "raceId": 5918, "bag": "vip", "level": 200}], evo=evo3)
    assert err is None and meta["pi"] == 12 and meta["needsMoveToBag"] is True
    # 无前置直接新获得
    meta, err = mod.resolve_pet_acquisition("PetOpen", 6916, [], [], evo=evo3)
    assert err is None and meta["directNew"] is True and meta["ch"] == 0 and meta["pi"] == -1
    # evoType=2 缺前置阻断
    evo2 = {"evoType": 2, "cmdEvoId": 9, "requiredRaces": [123]}
    meta, err = mod.resolve_pet_acquisition("PetOpen", 456, [], [], evo=evo2)
    assert meta is None and "未拥有进化前置" in err
    # 未知 evoType / 缺 cmdEvoId / 缺 requiredRaces 阻断
    for bad, needle in (
        ({"evoType": 9, "cmdEvoId": 9, "requiredRaces": [1]}, "不支持的官方 evoType"),
        ({"evoType": 2, "cmdEvoId": 0, "requiredRaces": [1]}, "缺少 cmdEvoId"),
        ({"evoType": 2, "cmdEvoId": 9, "requiredRaces": []}, "缺少 requiredRaces"),
    ):
        meta, err = mod.resolve_pet_acquisition("PetOpen", 456, [], [], evo=bad)
        assert meta is None and needle in err, (bad, err)
    # 测试/Fallback：缺 evoType 时按 directNew/requiredRaces 推断
    meta, err = mod.resolve_pet_acquisition(
        "PetOpen", 456, [], [], evo={"cmdEvoId": 9, "requiredRaces": [1]},
        evo_type_fallback=2, direct_new_fallback=False)
    assert meta is None and "未拥有进化前置" in err
    meta, err = mod.resolve_pet_acquisition(
        "PetOpen", 456, [{"id": 2, "raceId": 1, "bag": "pack"}], [],
        evo={"cmdEvoId": 9, "requiredRaces": [1]}, direct_new_fallback=True)
    assert err is None and meta["evoType"] == 3 and meta["pi"] == 2
    # PetGain 直接入库
    meta, err = mod.resolve_pet_acquisition("PetGain", 7011, [], [])
    assert err is None and meta["kind"] == "PetGain" and meta["raceId"] == 7011


def test_validate_evolve_plan_invariants():
    mod = load_mod()
    base = {"kind": "PetOpen", "raceId": 6916, "evi": 756, "prereqRaces": [5918]}
    good_new = dict(base, ch=0, pi=-1, predRaceId=0, directNew=True)
    good_evo = dict(base, ch=1, pi=880, predRaceId=5918, directNew=False)
    assert mod.validate_evolve_plan(good_new) is None
    assert mod.validate_evolve_plan(good_evo) is None
    bad_cases = [
        dict(good_new, pi=880),
        dict(good_new, predRaceId=5918),
        dict(good_new, needsMoveToBag=True),
        dict(good_new, directNew=False),
        dict(good_evo, pi=-1),
        dict(good_evo, pi=0),
        dict(good_evo, directNew=True),
        dict(good_evo, predRaceId=9999),
        dict(good_evo, predRaceId=6916),
        dict(good_evo, ch=2),
        dict(good_evo, evi=0),
    ]
    for bad in bad_cases:
        assert mod.validate_evolve_plan(bad), bad


def test_apply_pet_acquisition_guard_and_stats():
    mod = load_mod()
    calls = []

    class Client:
        def eval(self, js):
            calls.append(js)
            if "sendPet2Package" in js:
                return {"ok": True, "moved": True, "predInPack": True, "errors": []}
            return {"ok": True, "sent": True, "errors": [], "writeAttempted": 1, "writeOk": 1,
                    "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0, "ambiguous": False}

    # 非法计划零写入
    bad_row = {"petChoice": {"kind": "PetOpen", "raceId": 6916, "evi": 756, "ch": 0,
                             "pi": 880, "predRaceId": 0, "directNew": True,
                             "prereqRaces": [5918], "needsMoveToBag": False}}
    out = mod.apply_pet_acquisition(bad_row, Client(), 1000, 0)
    assert out["ok"] is False and out["writeAttempted"] == 0 and not calls
    bad_pred = {"petChoice": {"kind": "PetOpen", "raceId": 6916, "evi": 756, "ch": 0,
                              "pi": -1, "predRaceId": 5918, "directNew": True,
                              "prereqRaces": [5918], "needsMoveToBag": False}}
    out = mod.apply_pet_acquisition(bad_pred, Client(), 1000, 0)
    assert out["ok"] is False and out["writeAttempted"] == 0 and not calls
    assert any("predRaceId 必须为 0" in e for e in out["errors"])
    # 合法直接新获得
    row = {"petChoice": {"kind": "PetOpen", "raceId": 6916, "evi": 756, "ch": 0,
                         "pi": -1, "predRaceId": 0, "directNew": True,
                         "prereqRaces": [5918], "needsMoveToBag": False}}
    out = mod.apply_pet_acquisition(row, Client(), 1000, 0)
    assert out["ok"] is True and len(calls) == 1
    cfg = json.loads(calls[0].split("const cfg = ", 1)[1].split(";\n", 1)[0])
    assert cfg["pi"] == -1 and cfg["ch"] == 0 and cfg["predRace"] == 0 and cfg["ri"] == 6916
    # 仓库前置：先取回（带 predRace 校验）再进化；取回失败不发 1022_1
    calls.clear()
    row2 = {"petChoice": {"kind": "PetOpen", "raceId": 6916, "evi": 756, "ch": 1,
                          "pi": 880, "predId": 880, "predRaceId": 5918, "directNew": False,
                          "prereqRaces": [5918], "needsMoveToBag": True}}

    class MoveFail(Client):
        def eval(self, js):
            calls.append(js)
            return {"ok": False, "errors": ["取回超时"]}

    out = mod.apply_pet_acquisition(row2, MoveFail(), 1000, 0)
    assert out["ok"] is False and len(calls) == 1 and "sendPet2Package" in calls[0]
    cfg = json.loads(calls[0].split("const cfg = ", 1)[1].split(";\n", 1)[0])
    assert cfg["predPetId"] == 880 and cfg["predRace"] == 5918
    calls.clear()
    out = mod.apply_pet_acquisition(row2, Client(), 1000, 0)
    assert out["ok"] is True and len(calls) == 2
    cfg = json.loads(calls[1].split("const cfg = ", 1)[1].split(";\n", 1)[0])
    assert cfg["pi"] == 880 and cfg["predRace"] == 5918 and cfg["ch"] == 1


NODE_HARNESS = r"""
const fs = require('fs');
const cfg = JSON.parse(process.argv[process.argv.length - 1]);
const js = fs.readFileSync(cfg.jsPath, 'utf8');
const state = {pack: cfg.pack || [], warehouse: cfg.warehouse || [], sends: [], resp: cfg.resp || {r: 1}, addPack: cfg.addPack || [], clearPack: !!cfg.clearPack, removeId: cfg.removeId || 0, transform: cfg.transform || null};
const listeners = {};
const pd = {
  getMyPets: () => state.pack.slice(),
  addEventListener: (cmd, fn) => { listeners[cmd] = fn; },
  removeEventListener: (cmd, fn) => { if (listeners[cmd] === fn) delete listeners[cmd]; },
  sendPet2Package: () => {},
};
const ws = {viewAllPetInWarehouse: (cb) => cb(state.warehouse.slice())};
const sock = {
  addEventListener: (cmd, fn) => { listeners[cmd] = fn; },
  removeEventListener: (cmd, fn) => { if (listeners[cmd] === fn) delete listeners[cmd]; },
  sendXtMessage: (ext, cmd, payload) => {
    state.sends.push(payload);
    if (state.removeId) state.pack = state.pack.filter((p) => p.id !== state.removeId);
    if (state.clearPack) state.pack = [];
    if (state.transform) {
      const tp = state.pack.find((p) => p.id === state.transform.id);
      if (tp) tp.raceId = state.transform.raceId;
    }
    for (const p of state.addPack) state.pack.push(p);
    setTimeout(() => { const fn = listeners[cmd]; if (fn) fn({params: state.resp}); }, 0);
  },
};
global.window = {AQLib: {
  ServiceContainer: {getService: (name) => name === 'PetDataService' ? pd : (name === 'PetWarehouseService' ? ws : null)},
  PetDataType: {PK_PET: 0},
  PetDataEvent: {PACK_SEQUENCE_UPDATE: 'evt'},
  ActUtil: {getNewChangeSetId: () => 7},
  ExtMap: {getExtNameFromCmd: (cmd) => 'ext'},
  SocketClient: {instance: sock},
}};
(async () => {
  const out = await eval(js);
  out.__sends = state.sends;
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run_js(js, **kwargs):
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "case.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js)
        payload = json.dumps({"jsPath": js_path, **kwargs})
        proc = subprocess.run([NODE, "-e", NODE_HARNESS, payload], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)


def test_evolve_js_runtime_precheck_and_readback():
    mod = load_mod()
    direct = mod.build_evolve_js(-1, 0, 6916, 756, 1000, 0, ch=0)
    # 写前已拥有目标：零写入阻断
    res = run_js(direct, pack=[{"id": 99, "raceId": 6916, "level": 1}], warehouse=[])
    assert res["blockedBeforeWrite"] is True and res["sent"] is False and res["__sends"] == []
    assert any("写前目标精灵已拥有" in e for e in res["errors"])
    # 直接新获得成功：按实例集合差异确认新目标
    res = run_js(direct, pack=[], warehouse=[], addPack=[{"id": 100, "raceId": 6916, "level": 1}])
    assert res["ok"] is True and res["targetFound"] is True and res["newTargetIds"] == [100]
    assert len(res["__sends"]) == 1 and res["__sends"][0]["pi"] == -1 and res["__sends"][0]["ch"] == 0
    # 写前发现已拥有前置形态时，直接新获得计划过期，必须零写入阻断
    stale_direct = mod.build_evolve_js(-1, 0, 6916, 756, 1000, 0, ch=0, prereq_races=[5918])
    res = run_js(stale_direct, pack=[{"id": 880, "raceId": 5918, "level": 120}], warehouse=[])
    assert res["ok"] is False and res["sent"] is False and res["blockedBeforeWrite"] is True
    assert any("写前已拥有前置形态 raceId=5918" in e for e in res["errors"])
    # 回包不确定且回读无新目标：不得误报 confirmed
    res = run_js(direct, pack=[], warehouse=[], resp={"__timeout": True})
    assert res["ok"] is False and res["verifiedByReadback"] is False and res["ambiguousWrite"] == 1
    # 进化：前置在仓库 -> 写前阻断；前置在背包 -> 成功后前置消失且新目标出现
    evolve = mod.build_evolve_js(880, 5918, 6916, 756, 1000, 0, ch=1)
    res = run_js(evolve, pack=[], warehouse=[{"id": 880, "raceId": 5918, "level": 120}])
    assert res["blockedBeforeWrite"] is True and res["sent"] is False and res["__sends"] == []
    assert any("仍在仓库" in e for e in res["errors"])
    res = run_js(evolve, pack=[{"id": 880, "raceId": 5918, "level": 120}], warehouse=[],
                 removeId=880, addPack=[{"id": 101, "raceId": 6916, "level": 1}])
    assert res["ok"] is True and res["predWasPresent"] is True and res["predConsumed"] is True
    assert res["newTargetIds"] == [101] and res["__sends"][0]["ch"] == 1
    # 原地进化：前置实例 id 不变、raceId 变为目标，也必须按回读确认成功
    res = run_js(evolve, pack=[{"id": 880, "raceId": 5918, "level": 120}], warehouse=[],
                 transform={"id": 880, "raceId": 6916})
    assert res["ok"] is True and res["predWasPresent"] is True and res["predConsumed"] is True
    assert res["targetFound"] is True and res["inheritedTargetIds"] == [880]
    assert res["newTargetIds"] == [] and res["__sends"][0]["ch"] == 1
    # 前置 race 不一致：写前阻断
    res = run_js(evolve, pack=[{"id": 880, "raceId": 9999, "level": 120}], warehouse=[])
    assert res["blockedBeforeWrite"] is True and res["sent"] is False and res["__sends"] == []
    # 负载不变量：ch=0 配 pi>0 或 ch=1 配 pi=-1 在 JS 层零写入拒绝
    res = run_js(mod.build_evolve_js(880, 0, 6916, 756, 1000, 0, ch=0), pack=[], warehouse=[])
    assert res["sent"] is False and res["__sends"] == []
    res = run_js(mod.build_evolve_js(-1, 5918, 6916, 756, 1000, 0, ch=1), pack=[], warehouse=[])
    assert res["sent"] is False and res["__sends"] == []


def test_move_js_runtime_race_guard():
    mod = load_mod()
    js = mod.build_move_js(880, 1000, 0, pred_race=5918)
    res = run_js(js, pack=[{"id": 880, "raceId": 9999}], warehouse=[])
    assert res["ok"] is False and not res.get("moved") and any("不一致" in e for e in res["errors"])
    res = run_js(js, pack=[{"id": 880, "raceId": 5918}], warehouse=[])
    assert res["ok"] is True and res["predInPack"] is True and res["predFound"] is True


def test_evo_config_loader_strict():
    mod = load_mod()
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "evo.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.load_pet_evo_config(bad)
        except ValueError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏进化配置应报错")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"entries": {"1": "bad"}}, f)
        try:
            mod.load_pet_evo_config(bad)
        except ValueError as exc:
            assert "必须是对象" in str(exc), exc
        else:
            raise AssertionError("非对象进化配置条目应报错")
    assert mod.load_pet_evo_config().get("6631", {}).get("evoType") == 2
    print("  ok  官方进化配置严格读取")


def test_resolve_rejects_malformed_owned_pet_records():
    mod = load_mod()
    evo3 = {"evoType": 3, "cmdEvoId": 756, "requiredRaces": [5918]}
    cases = [
        ([{"id": 1, "raceId": 6916, "bag": "pack"}, "bad"], "必须是对象"),
        ([{"id": 1, "raceId": "bad", "bag": "pack"}], "raceId 非法"),
        ([{"id": 1, "raceId": 0, "bag": "pack"}], "raceId 必须为正整数"),
        ([{"id": "bad", "raceId": 6916, "bag": "pack"}], "id 非法"),
        ([{"id": 1, "raceId": 6916, "bag": "pack", "level": True}], "level 非法"),
    ]
    for pack, needle in cases:
        meta, err = mod.resolve_pet_acquisition("PetOpen", 456, pack, [], evo=evo3)
        assert meta is None and needle in err, (pack, err)
    meta, err = mod.resolve_pet_acquisition("PetOpen", 456, "bad", [], evo=evo3)
    assert meta is None and "必须是数组" in err, err
    print("  ok  获取路线解析拒绝畸形拥有精灵记录，禁止误判目标未拥有/缺前置")


def main():
    test_resolve_routes_and_validation()
    test_resolve_rejects_malformed_owned_pet_records()
    print("  ok  PetOpen/PetGain 路线解析、前置固定继承与配置阻断")
    test_validate_evolve_plan_invariants()
    print("  ok  1022_1 负载不变量校验")
    test_apply_pet_acquisition_guard_and_stats()
    print("  ok  获取执行器：非法计划零写入、仓库取回失败不进化、写统计")
    test_evolve_js_runtime_precheck_and_readback()
    print("  ok  1022_1 JS 写前实时复核与按实例差异回读（Node mock）")
    test_move_js_runtime_race_guard()
    print("  ok  前置取回 JS 实例/raceId 校验（Node mock）")
    test_evo_config_loader_strict()
    print("aoqi-pet-acquire-utils tests passed")


if __name__ == "__main__":
    main()