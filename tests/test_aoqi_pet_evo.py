#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-evo.py 精灵进化 1022_1 接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-pet-evo.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_evo_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sample_entry():
    return {
        "raceId": 6547,
        "name": "[灵初]千金铸运·金玉",
        "requiredRaces": [5257],
        "requiredNames": ["[神运]神愿千金·金玉"],
        "cmdEvoId": 701,
    }


def sample_pets():
    return [
        {"id": 27, "raceId": 5257, "name": "[神运]神愿千金·金玉", "level": 8, "bag": "vip"},
        {"id": 246, "raceId": 6575, "name": "诸葛亮", "level": 120, "bag": "pack"},
    ]


def test_constants_and_config():
    mod = load_mod()
    assert mod.CMD_EVO == "1022_1"
    cfg = mod.load_evo_config(os.path.join(ROOT, "docs", "data", "pet-evo-config.json"))
    assert "6547" in cfg or 6547 in cfg
    entry = cfg.get("6547") or cfg.get(6547)
    assert entry and entry.get("cmdEvoId") == 701
    assert 5257 in [int(x) for x in entry.get("requiredRaces") or []]


def test_plan_evolve_auto_and_explicit():
    mod = load_mod()
    plan = mod.plan_evolve(sample_entry(), sample_pets(), 6547, None)
    assert plan["pi"] == 27 and plan["predRace"] == 5257
    assert plan["evi"] == 701 and plan["targetRace"] == 6547
    assert plan["needsMoveToBag"] is True
    assert plan["targetCountBefore"] == 0 and plan["predCountBefore"] == 1
    try:
        mod.plan_evolve(sample_entry(), sample_pets(), 6547, 999)
        raise AssertionError("不存在的实例应报错")
    except mod.EvoError as e:
        assert "未找到精灵实例" in str(e)
    try:
        mod.plan_evolve(sample_entry(), sample_pets(), 6547, None, evi=999)
        raise AssertionError("evi 与官方不一致应报错")
    except mod.EvoError as e:
        assert "cmdEvoId" in str(e)
    bad = sample_entry()
    bad["requiredRaces"] = []
    try:
        mod.plan_evolve(bad, sample_pets(), 6547, 27)
        raise AssertionError("缺少 requiredRaces 应报错")
    except mod.EvoError as e:
        assert "requiredRaces" in str(e)


def test_build_apply_js():
    mod = load_mod()
    plan = mod.plan_evolve(sample_entry(), sample_pets(), 6547, 27)
    js = mod.build_apply_js(plan, 5000)
    assert "1022_1" in js and "sendPet2Package" in js and "PACK_SEQUENCE_UPDATE" in js
    assert '"pi":27' in js and '"ri":6547' in js and '"evi":701' in js
    assert '"waitMs":5000' in js and "ch: 1" in js
    # 统一使用共享写响应分类器：$ 字段/超时/缺失 r 均判为不确定，r=-1 判为明确失败
    assert "classifyWriteResp(r, true)" in js and "r.$ !== undefined" in js and "requireR" in js
    assert "writeAttempted" in js and "ambiguousWrite" in js
    assert '"predRace":5257' in js and "写前前置实例在仓库，计划未包含取回背包步骤" in js
    assert "写前前置实例" in js and "前置取回背包后 raceId=" in js
    src = open(os.path.join(SCRIPTS, "aoqi-pet-evo.py"), encoding="utf-8").read()
    assert "classify_write_resp(resp, require_r=True)" in src
    assert "verifiedByReadback" in src and "ambiguousConfirmedByReadback" in src


def test_verify_after_same_instance_and_new_instance():
    mod = load_mod()
    plan = mod.plan_evolve(sample_entry(), sample_pets(), 6547, 27)
    ok, errs = mod.verify_after(plan, {}, [{"id": 27, "raceId": 6547}])
    assert ok and not errs
    ok2, errs2 = mod.verify_after(
        plan, {},
        [{"id": 261, "raceId": 6547}],
    )
    assert ok2 and not errs2
    ok3, errs3 = mod.verify_after(plan, {}, [{"id": 27, "raceId": 5257}])
    assert not ok3 and any("目标精灵" in x for x in errs3)


def new_gain_entry():
    return {
        "raceId": 6515,
        "name": "[灵初]影帆破浪·尼莫妮",
        "evoType": 3,
        "evoTypeLabel": "新获得或进化",
        "requiredRaces": [5436],
        "requiredNames": ["[神运]伟大航路·尼莫妮"],
        "cmdEvoId": 697,
    }


def test_direct_new_gain_plan_and_js():
    mod = load_mod()
    plan = mod.plan_evolve(new_gain_entry(), [], 6515, None)
    assert plan["mode"] == "new" and plan["pi"] == -1 and plan["ch"] == 0
    assert plan["needsMoveToBag"] is False and plan["predCountBefore"] == 0
    assert plan["evoType"] == 3 and plan["evi"] == 697
    assert "新获得" in plan.get("note", "")
    js = mod.build_apply_js(plan, 5000)
    assert '"pi":-1' in js and '"ri":6515' in js and '"evi":697' in js and '"ch":0' in js
    assert "ch: 0" in js and '"needsMoveToBag":false' in js
    assert "sendPet2Package" in js  # 模板保留取回逻辑，但 needsMoveToBag=false 时不会执行
    assert "写前目标精灵已拥有" in js and '"predRace":0' in js
    assert '"prereqRaces":[5436]' in js and "写前已拥有前置形态 raceId=" in js
    assert "直接新获得负载不合法" in js
    ok, errs = mod.verify_after(plan, {}, [{"id": 1, "raceId": 6515}])
    assert ok and not errs
    ok2, errs2 = mod.verify_after(plan, {}, [])
    assert not ok2 and any("目标精灵" in x for x in errs2)
    # 有前置时固定走前置进化（不保留前置）；--pi -1 也不得强行直接新获得
    pets = [{"id": 27, "raceId": 5436, "name": "[神运]伟大航路·尼莫妮", "level": 120, "bag": "pack"}]
    auto = mod.plan_evolve(new_gain_entry(), pets, 6515, None)
    assert auto["mode"] == "evolve" and auto["ch"] == 1 and auto["pi"] == 27
    try:
        mod.plan_evolve(new_gain_entry(), pets, 6515, -1)
        raise AssertionError("evoType=3 已有前置时不得用 --pet -1 强制直接新获得")
    except mod.EvoError as e:
        assert "固定走前置进化" in str(e)
    # evoType 仅允许 1/2/3；未知类型不得猜测路线
    bad_type = new_gain_entry()
    bad_type["evoType"] = 9
    try:
        mod.plan_evolve(bad_type, [], 6515, None)
        raise AssertionError("未知 evoType 应拒绝")
    except mod.EvoError as e:
        assert "不在 1/2/3 范围" in str(e)
    # evoType=1 仅直接新获得，禁止指定前置实例进化
    only_new = new_gain_entry()
    only_new.update({"evoType": 1, "evoTypeLabel": "仅新获得"})
    plan_new = mod.plan_evolve(only_new, [], 6515, None)
    assert plan_new["mode"] == "new" and plan_new["pi"] == -1 and plan_new["ch"] == 0
    try:
        mod.plan_evolve(only_new, pets, 6515, 27)
        raise AssertionError("evoType=1 不允许指定前置实例进化")
    except mod.EvoError as e:
        assert "仅支持直接新获得" in str(e)
    # 仅放入进化的 evoType=2 仍禁止直接新获得
    old = new_gain_entry()
    old.update({"evoType": 2, "evoTypeLabel": "放入前置进化"})
    try:
        mod.plan_evolve(old, [], 6515, -1)
        raise AssertionError("evoType=2 不应允许直接新获得")
    except mod.EvoError as e:
        assert "不支持直接新获得" in str(e)
    print("  ok  直接新获得 evoType=3 计划、ch:0 请求与回读校验")


def test_refresh_owned_after_apply_snapshot():
    mod = load_mod()
    preclaim = mod.load_module("aoqi_preclaim_for_evo_posttest", "aoqi-preclaim-refresh.py")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"schema": "aoqi-owned/1", "pets": [
            {"id": 11, "raceId": 5264, "name": "[神运]造灵王者·以撒", "level": 120, "bag": "pack"}
        ]}, f, ensure_ascii=False)
    after = {
        "pack": [
            {"id": 11, "raceId": 7006, "name": "[灵初]造赋王者·以撒", "level": 120, "bag": "pack"},
        ],
        "warehouse": [
            {"id": 12, "raceId": 6547, "name": "[灵初]千金铸运·金玉", "level": 1, "bag": "vip"},
        ],
    }
    info = mod.refresh_owned_after_apply(preclaim, after, path)
    assert info["ok"] is True and info["source"] == "aoqi-pet-evo postwrite", info
    assert " ".join(info["added"]) and info["removed"] == ["[神运]造灵王者·以撒"], info
    data = json.load(open(path, encoding="utf-8"))
    assert data["refreshSource"] == "aoqi-pet-evo postwrite"
    assert any(int(p["raceId"]) == 7006 and p["bag"] == "pack" for p in data["pets"])
    assert any(int(p["raceId"]) == 6547 and p["bag"] == "vip" for p in data["pets"])
    bad = mod.refresh_owned_after_apply(preclaim, {"pack": [], "warehouse": []}, path)
    assert bad["ok"] is False and "为空" in bad["error"]
    assert mod.refresh_owned_after_apply(preclaim, None, path)["ok"] is False
    result = {"warnings": [], "cacheStale": False}
    mod.add_owned_refresh_warning(result, bad)
    assert result["warnings"] == ["写后拥有缓存刷新失败：写后快照为空，未刷新拥有缓存"]
    assert result["cacheStale"] is True
    ok_result = {"warnings": [], "cacheStale": False}
    mod.add_owned_refresh_warning(ok_result, info)
    assert ok_result["warnings"] == [] and ok_result["cacheStale"] is False
    assert mod.result_exit_code({"ok": True, "cacheStale": True}, False) == 0
    assert mod.result_exit_code({"ok": True, "cacheStale": True}, True) == 3
    assert mod.result_exit_code({"ok": False, "cacheStale": True}, True) == 2
    assert mod.result_exit_code({"ok": True, "cacheStale": False}, True) == 0
    print("  ok  进化写后拥有缓存自动刷新、失败警告与严格退出码")


def test_apply_timeout_confirmed_by_readback_and_unconfirmed_failure():
    import contextlib
    import io
    mod = load_mod()
    td = tempfile.mkdtemp()
    out = os.path.join(td, "out.json")
    owned = os.path.join(td, "aoqi-owned.json")
    real_loader = mod.load_module
    before = [{"id": 27, "raceId": 5257, "name": "[神运]神愿千金·金玉", "level": 8, "bag": "vip"}]
    state = {
        "after": {"pack": [{"id": 27, "raceId": 6547, "name": "[灵初]千金铸运·金玉", "level": 8, "bag": "pack"}], "warehouse": []},
        "resp": {"__timeout": True},
        "errors": ["1022_1 写入失败: timeout"],
        "writeAttempted": 1, "writeOk": 0, "ambiguousWrite": 1,
    }

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60, settle_sec=0):
            pass

        def connect(self):
            return None

        def close(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            if "等待服务就绪超时" in js:
                return {"ok": True, "packCount": 1}
            if "1022_1" in js:
                return {
                    "ok": False, "move": {"ok": True}, "response": state["resp"],
                    "writeResponseClass": mod.WRITE_UTILS.classify_write_resp(state["resp"], require_r=True),
                    "writeAttempted": state["writeAttempted"], "writeOk": state["writeOk"],
                    "ambiguousWrite": state["ambiguousWrite"], "after": state["after"],
                    "errors": list(state["errors"]),
                }
            return {"ok": True, "errors": [], "pets": json.loads(json.dumps(before))}

    class FakeAPI:
        AQLibClient = FakeClient

    def fake_loader(name, filename):
        if filename == "aoqi-api.py":
            return FakeAPI
        return real_loader(name, filename)

    mod.load_module = fake_loader
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(["--ri", "6547", "--pi", "27", "--evi", "701", "--apply",
                           "--user-said", "测试", "--owned-out", owned, "--out", out])
        assert rc == 0
        saved = json.load(open(out, encoding="utf-8"))
        assert saved["ok"] is True and saved["applied"] is True, saved
        assert saved["writeAttempted"] == 1 and saved["writeOk"] == 0 and saved["ambiguousWrite"] == 1
        assert saved["verifiedByReadback"] is True and saved["ambiguousConfirmedByReadback"] is True
        assert saved["ambiguousPendingWrite"] == 0 and saved["ambiguousConfirmedWrite"] == 1
        assert saved["verify"]["verified"] is True and saved["errors"] == []
        assert any("回读确认成功" in w for w in saved["warnings"]), saved["warnings"]
        assert saved["writeResponse"]["class"]["ambiguous"] is True
        assert saved["writeResponse"]["confirmedByReadback"] is True
        assert saved["writeResponse"]["effectiveOk"] is True

        # 超时但回读快照未证明进化成功：保持失败并要求只读复核
        state["after"] = {"pack": [{"id": 27, "raceId": 5257, "name": "[神运]神愿千金·金玉", "level": 8, "bag": "pack"}], "warehouse": []}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc2 = mod.main(["--ri", "6547", "--pi", "27", "--evi", "701", "--apply",
                            "--user-said", "测试", "--owned-out", owned, "--out", out])
        assert rc2 == 2
        saved2 = json.load(open(out, encoding="utf-8"))
        assert saved2["ok"] is False and saved2["verifiedByReadback"] is False
        assert saved2["ambiguousWrite"] == 1 and saved2["ambiguousConfirmedByReadback"] is False
        assert saved2["ambiguousPendingWrite"] == 1 and saved2["ambiguousConfirmedWrite"] == 0
        assert saved2["writeResponse"]["confirmedByReadback"] is False
        assert saved2["writeResponse"]["effectiveOk"] is False
        assert any("timeout" in e for e in saved2["errors"]) and any("目标精灵" in e for e in saved2["errors"])

        # 明确失败（r=-1）即使快照已出现目标也不按"不确定写"回读确认
        state["resp"] = {"r": -1}
        state["errors"] = ["1022_1 写入失败: server r=-1"]
        state["writeOk"] = 0
        state["ambiguousWrite"] = 0
        state["after"] = {"pack": [{"id": 27, "raceId": 6547, "name": "[灵初]千金铸运·金玉", "level": 8, "bag": "pack"}], "warehouse": []}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc3 = mod.main(["--ri", "6547", "--pi", "27", "--evi", "701", "--apply",
                            "--user-said", "测试", "--owned-out", owned, "--out", out])
        assert rc3 == 2
        saved3 = json.load(open(out, encoding="utf-8"))
        assert saved3["ok"] is False and saved3["verifiedByReadback"] is False
        assert any("server r=-1" in e for e in saved3["errors"])
    finally:
        mod.load_module = real_loader
    print("  ok  pet-evo 超时不确定写回读确认成功、未确认失败与明确失败不误判")


def test_owned_refresh_pool_warning_exposed():
    mod = load_mod()
    result = {}
    info = {"ok": True, "poolError": "permission denied",
            "warnings": ["候选池刷新失败：permission denied"]}
    mod.add_owned_refresh_warning(result, info)
    assert result["warnings"] == ["候选池刷新失败：permission denied"]
    assert "cacheStale" not in result
    print("  ok  进化结果暴露候选池刷新告警且不误标缓存过期")


def test_evaluate_evolve_state_verdicts():
    mod = load_mod()
    entry = sample_entry()
    evolved = mod.evaluate_evolve_state(entry, [{"id": 27, "raceId": 6547, "bag": "pack"}], 6547, 27)
    assert evolved["verdict"] == "already_evolved" and evolved["confidence"] == "high"
    assert evolved["targetOwned"] is True and evolved["piRaceId"] == 6547 and evolved["piFound"] is True
    pending = mod.evaluate_evolve_state(entry, sample_pets(), 6547, 27)
    assert pending["verdict"] == "not_evolved" and pending["piRaceId"] == 5257
    assert pending["targetOwned"] is False and pending["confidence"] == "high"
    missing = mod.evaluate_evolve_state(entry, [{"id": 99, "raceId": 6547}], 6547, 27)
    assert missing["verdict"] == "already_evolved" and missing["confidence"] == "medium"
    assert missing["piFound"] is False and missing["piRaceId"] is None and missing["targetOwned"] is True
    unknown = mod.evaluate_evolve_state(entry, [], 6547, 27)
    assert unknown["verdict"] == "unknown" and unknown["targetOwned"] is False
    assert "无法确认" in unknown["reason"]
    direct_done = mod.evaluate_evolve_state(new_gain_entry(), [{"id": 1, "raceId": 6515}], 6515, -1)
    assert direct_done["verdict"] == "already_evolved" and direct_done["targetOwned"] is True
    direct_todo = mod.evaluate_evolve_state(new_gain_entry(), [], 6515, -1)
    assert direct_todo["verdict"] == "not_evolved"
    auto_pending = mod.evaluate_evolve_state(new_gain_entry(), sample_pets(), 6515, None)
    assert auto_pending["verdict"] == "not_evolved" and auto_pending["requiredFoundCount"] == 0
    owned_conflict = mod.evaluate_evolve_state(
        entry,
        [{"id": 27, "raceId": 5257}, {"id": 300, "raceId": 6547}],
        6547,
        27,
    )
    assert owned_conflict["verdict"] == "target_owned" and owned_conflict["targetOwned"] is True
    assert owned_conflict["piRaceId"] == 5257 and "不再重复规划进化" in owned_conflict["reason"]
    print("  ok  只读状态判定区分 already_evolved / target_owned / not_evolved / unknown 并输出 piRaceId")


def test_readonly_recheck_reports_already_evolved():
    import contextlib
    import io
    mod = load_mod()
    td = tempfile.mkdtemp()
    out = os.path.join(td, "out.json")
    real_loader = mod.load_module
    state = {"pets": [{"id": 27, "raceId": 6547, "name": "[灵初]千金铸运·金玉", "level": 8, "bag": "pack"}]}

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60, settle_sec=0):
            pass

        def connect(self):
            return None

        def close(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            if "wait_ready" in js or "AQLib/ServiceContainer" in js:
                return {"ok": True, "packCount": 1}
            return {"ok": True, "errors": [], "pets": json.loads(json.dumps(state["pets"]))}

    class FakeAPI:
        AQLibClient = FakeClient

    def fake_loader(name, filename):
        if filename == "aoqi-api.py":
            return FakeAPI
        return real_loader(name, filename)

    mod.load_module = fake_loader
    try:
        for stderr_buf in (io.StringIO(),):
            with contextlib.redirect_stderr(stderr_buf):
                rc = mod.main(["--ri", "6547", "--pi", "27", "--evi", "701", "--out", out])
        assert rc == 0
        saved = json.load(open(out, encoding="utf-8"))
        assert saved["ok"] is True and saved["alreadyEvolved"] is True
        assert saved["state"]["verdict"] == "already_evolved" and saved["state"]["piRaceId"] == 6547
        assert saved["plan"] is None and saved["errors"] == []
        # 未找到前置且目标不存在：明确报 unknown，不退化为通用错误
        state["pets"] = []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc2 = mod.main(["--ri", "6547", "--pi", "27", "--evi", "701", "--out", out])
        assert rc2 == 2
        saved2 = json.load(open(out, encoding="utf-8"))
        assert saved2["ok"] is False and saved2["state"]["verdict"] == "unknown"
        assert any("只读状态判定 verdict=unknown" in e for e in saved2["errors"])
    finally:
        mod.load_module = real_loader
    print("  ok  1022_1 超时后只读复核直接给出已进化/未知结论")


def test_plan_evolve_rejects_owned_target():
    mod = load_mod()
    pets = sample_pets() + [{"id": 300, "raceId": 6547, "name": "[灵初]千金铸运·金玉", "level": 1, "bag": "vip"}]
    for pet_id in (27, None, -1):
        try:
            mod.plan_evolve(sample_entry(), pets, 6547, pet_id)
            raise AssertionError("目标已拥有时不应生成重复进化或新获得计划")
        except mod.EvoError as e:
            assert "已拥有" in str(e)
    print("  ok  pet-evo 目标已拥有时拒绝重复规划进化或直接新获得")


def test_main_rejects_owned_target_without_write():
    import contextlib
    import io
    mod = load_mod()
    td = tempfile.mkdtemp()
    out = os.path.join(td, "out.json")
    real_loader = mod.load_module
    writes = []
    pets = [
        {"id": 27, "raceId": 5257, "name": "[神运]神愿千金·金玉", "level": 8, "bag": "pack"},
        {"id": 300, "raceId": 6547, "name": "[灵初]千金铸运·金玉", "level": 1, "bag": "vip"},
    ]

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60, settle_sec=0):
            pass

        def connect(self):
            return None

        def close(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            if "wait_ready" in js or "AQLib/ServiceContainer" in js:
                return {"ok": True, "packCount": 1}
            if "xt('1022_1'" in js:
                writes.append(js)
                return {"ok": True, "response": {"r": 0}}
            return {"ok": True, "errors": [], "pets": json.loads(json.dumps(pets))}

    class FakeAPI:
        AQLibClient = FakeClient

    def fake_loader(name, filename):
        if filename == "aoqi-api.py":
            return FakeAPI
        return real_loader(name, filename)

    mod.load_module = fake_loader
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(["--ri", "6547", "--pi", "27", "--evi", "701", "--apply", "--user-said", "尝试", "--out", out])
        assert rc == 2
        assert writes == []
        saved = json.load(open(out, encoding="utf-8"))
        assert saved["plan"] is None and saved["writeAttempted"] == 0
        assert saved["state"]["verdict"] == "target_owned"
        assert any("已拥有" in e for e in saved["errors"])
    finally:
        mod.load_module = real_loader
    print("  ok  pet-evo 目标已拥有时 apply 被阻断且零写入")


def test_cli_requires_user_said_with_apply():
    mod = load_mod()
    args = mod.parse_args(["--ri", "6547", "--apply"])
    assert args.ri == 6547 and args.apply is True and args.user_said is None
    assert mod.parse_args(["--ri", "6547", "--strict-refresh"]).strict_refresh is True
    try:
        mod.main(["--ri", "6547", "--apply", "--out", os.devnull])
        raise AssertionError("--apply 缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)


def test_load_evo_config_rejects_corrupt_and_bad_entries():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "evo.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.load_evo_config(bad)
        except mod.EvoError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏进化配置应抛 EvoError")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"entries": {"1": "bad"}}, f)
        try:
            mod.load_evo_config(bad)
        except mod.EvoError as exc:
            assert "必须是对象" in str(exc), exc
        else:
            raise AssertionError("非对象进化配置条目应抛 EvoError")
    print("  ok  进化配置损坏/非法条目统一转为 EvoError")



def main():
    test_constants_and_config()
    test_plan_evolve_auto_and_explicit()
    test_build_apply_js()
    test_verify_after_same_instance_and_new_instance()
    test_direct_new_gain_plan_and_js()
    test_refresh_owned_after_apply_snapshot()
    test_apply_timeout_confirmed_by_readback_and_unconfirmed_failure()
    test_owned_refresh_pool_warning_exposed()
    test_evaluate_evolve_state_verdicts()
    test_readonly_recheck_reports_already_evolved()
    test_plan_evolve_rejects_owned_target()
    test_main_rejects_owned_target_without_write()
    test_cli_requires_user_said_with_apply()
    test_load_evo_config_rejects_corrupt_and_bad_entries()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()