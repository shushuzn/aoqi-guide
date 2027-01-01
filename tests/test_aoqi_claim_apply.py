#!/usr/bin/env python3
"""aoqi-claim-apply.py 计划、写接口门禁与回读校验回归测试（全程离线，默认夹具针对 lingchuvictoria，另含三个新活动规格测试）。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(filename, name):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = load_mod("aoqi-claim-apply.py", "aoqi_claim_apply_for_test")
CHECK = load_mod("aoqi-claim-check.py", "aoqi_claim_check_for_apply_test")
TARGETS = MOD.build_target_specs(["lingchuvictoria"], CHECK.load_evo_config(MOD.DEFAULT_EVO_CONFIG), CHECK)
VICTORIA_RACE = 7758
PRED_RACE = 6264
PRED_ID = 34


def token_open(ho=True, hg=False, i=8):
    return {"r": 1, "ho": ho, "hg": hg, "i": i, "w": [False] * 7, "t": 2, "mt": 13, "cd": 0}


def make_snapshot(pred_bag="warehouse", capacity=100, pack_extra=0, overrides=None):
    pets = [{"id": PRED_ID, "raceId": PRED_RACE, "name": "[神运]凛霜舞锋·维多利亚", "level": 100, "bag": pred_bag}]
    for idx in range(pack_extra):
        pets.append({"id": 100 + idx, "raceId": 5990 + idx, "name": "[灵初]测试精灵", "level": 1, "bag": "pack"})
    acts = {k: token_open() for k in MOD.TARGET_ACTIVITY_RACE}
    if overrides:
        acts.update(overrides)
    return {"ok": True, "errors": [], "capacity": capacity, "pets": pets, "activities": acts}


def make_after_snapshot(pred_evolved=False):
    pets = []
    if pred_evolved:
        pets.append({"id": 135, "raceId": VICTORIA_RACE, "name": "[灵初]凛霜誓刃·维多利亚",
                     "level": 100, "bag": "pack"})
    else:
        pets.append({"id": 201, "raceId": VICTORIA_RACE, "name": "灵初维多利亚", "level": 1, "bag": "pack"})
    return {
        "ok": True, "errors": [], "capacity": 100, "pets": pets,
        "activities": {k: token_open(ho=True, hg=True, i=0) for k in MOD.TARGET_ACTIVITY_RACE},
    }


def test_target_specs_use_official_cmd_evo_id():
    assert MOD.SUPPORTED == ["lingchuvictoria", "lingchudiamonddante", "lingchublackdante", "sssxingjiangchallenge"]
    assert "lingchukala" not in MOD.TARGET_ACTIVITY_RACE and "lingchuuriel" not in MOD.TARGET_ACTIVITY_RACE
    by = {t["activity"]: t for t in TARGETS}
    assert by["lingchuvictoria"]["cmdEvoId"] == 883
    assert by["lingchuvictoria"]["targetRace"] == VICTORIA_RACE
    assert by["lingchuvictoria"]["required"][0]["raceId"] == PRED_RACE
    assert by["lingchuvictoria"]["required"][0]["inherit"] == "all"
    assert all(t["evolveAvailable"] and t["directAvailable"] for t in TARGETS)
    all_targets = MOD.build_target_specs(MOD.SUPPORTED, CHECK.load_evo_config(MOD.DEFAULT_EVO_CONFIG), CHECK)
    all_by = {t["activity"]: t for t in all_targets}
    assert all_by["lingchudiamonddante"]["targetRace"] == 7763 and all_by["lingchudiamonddante"]["cmdEvoId"] == 884
    assert all_by["lingchudiamonddante"]["probeCmd"] == "1019_0" and all_by["lingchudiamonddante"]["probePayload"] == {"ai": 5954}
    assert all_by["lingchudiamonddante"]["evaluator"] == "diamond_dante_diamond"
    assert all_by["lingchublackdante"]["targetRace"] == 7771 and all_by["lingchublackdante"]["cmdEvoId"] == 885
    assert all_by["lingchublackdante"]["directAvailable"] is False and all_by["lingchublackdante"]["evolveAvailable"] is True
    assert all_by["lingchublackdante"]["required"][0]["raceId"] == 7763
    assert all_by["lingchublackdante"]["probePayload"] == {"ai": 5963}
    assert all_by["sssxingjiangchallenge"]["targetRace"] == 7752 and all_by["sssxingjiangchallenge"]["cmdEvoId"] == 882
    assert all_by["sssxingjiangchallenge"]["probeCmd"] == "1019_0" and all_by["sssxingjiangchallenge"]["probePayload"] == {"ai": 5945}
    assert all_by["sssxingjiangchallenge"]["evaluator"] == "xingjiang_open"


def test_auto_plan_evolves_owned_predecessor():
    snap = make_snapshot(pred_bag="warehouse")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    assert plan["canApply"] is True and plan["claimCount"] == 1 and not plan["errors"]
    row = plan["targets"][0]
    assert row["activity"] == "lingchuvictoria"
    assert row["path"] == "evolve_inherit"
    assert row["pi"] == PRED_ID and row["ri"] == VICTORIA_RACE and row["evi"] == 883 and row["ch"] == 1
    assert row["needsMoveToBag"] is True and row["predPetId"] == PRED_ID
    assert row["predecessor"]["raceId"] == PRED_RACE and row["predecessor"]["inherit"] == "all"
    js = MOD.build_apply_js(plan, TARGETS, 1050, 8000)
    assert '"pi":34' in js and '"ch":1' in js and '"pi":-1' not in js
    assert '1022_1' in js and 'sendPet2Package' in js and 'getMyPets' in js
    read_js = MOD.build_read_js(TARGETS, 8000)
    assert "1008_20261218_lcvictoria_0" in read_js
    assert "sendXtMessage" in read_js and "1022_1" not in read_js


def test_no_predecessor_direct_and_direct_mode_blocked():
    snap = make_snapshot()
    snap["pets"] = []
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    row = plan["targets"][0]
    assert row["path"] == "direct_one_level"
    assert row["pi"] == -1 and row["ch"] == 0 and row["needsMoveToBag"] is False

    snap_pred = make_snapshot(pred_bag="pack")
    direct = MOD.build_plan(snap_pred, TARGETS, "direct", CHECK)
    assert direct["claimCount"] == 0 and direct["canApply"] is False
    blocked = direct["targets"][0]
    assert blocked["action"] == "blocked" and "固定走前置进化" in blocked["reason"]
    evolve = MOD.build_plan(snap_pred, TARGETS, "evolve", CHECK)
    assert evolve["claimCount"] == 1 and not evolve["errors"]
    assert evolve["targets"][0]["path"] == "evolve_inherit"


def test_predecessor_in_pack_needs_no_move():
    snap = make_snapshot(pred_bag="pack")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    row = plan["targets"][0]
    assert row["path"] == "evolve_inherit" and row["needsMoveToBag"] is False
    assert row["predPetId"] is None


def test_not_claimable_and_already_obtained_statuses():
    snap = make_snapshot(overrides={"lingchuvictoria": token_open(ho=False, hg=False, i=7)})
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    row = plan["targets"][0]
    assert row["action"] == "blocked" and row["beforeStatus"] == "not_ready"
    assert plan["canApply"] is False and any("lingchuvictoria" in e for e in plan["errors"])

    snap2 = make_snapshot(overrides={"lingchuvictoria": token_open(ho=True, hg=True, i=0)})
    plan2 = MOD.build_plan(snap2, TARGETS, "auto", CHECK)
    row2 = plan2["targets"][0]
    assert row2["action"] == "skip" and row2["beforeStatus"] == "already_obtained"
    assert plan2["claimCount"] == 0 and plan2["skipCount"] == 1 and plan2["canApply"] is False


def test_warehouse_predecessor_requires_pack_capacity():
    snap = make_snapshot(pred_bag="warehouse", capacity=2, pack_extra=2)
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    row = plan["targets"][0]
    assert row["action"] == "blocked" and "背包已满" in row["reason"]
    assert plan["canApply"] is False


def test_verify_plan_success_and_failure_detection():
    snap = make_snapshot(pred_bag="warehouse")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    claims = [{"activity": item["activity"], "label": item["label"], "path": item["path"],
               "ok": True, "resp": {"r": 1}} for item in plan["targets"]]
    after_readback = make_after_snapshot(pred_evolved=True)
    after_readback["pack"] = after_readback.pop("pets")
    after_readback["warehouse"] = []
    apply_result = {"ok": True, "errors": [], "claims": claims, "after": after_readback}
    verify = MOD.verify_plan(plan, apply_result, apply_result["after"], TARGETS, CHECK)
    assert verify["verified"] is True
    row = next(r for r in verify["results"] if r["activity"] == "lingchuvictoria")
    assert row["targetInPackAfter"] is True and row["targetPetsAfter"] == 1
    assert row["predecessorConsumed"] is True

    # 回包成功但回读背包没有目标精灵：不能算验证通过
    bad_after = json.loads(json.dumps(after_readback))
    bad_after["pack"] = [p for p in bad_after["pack"] if p["raceId"] != VICTORIA_RACE]
    verify_bad = MOD.verify_plan(plan, apply_result, bad_after, TARGETS, CHECK)
    assert verify_bad["verified"] is False
    row_bad = verify_bad["results"][0]
    assert row_bad["verified"] is False and "回读背包未找到目标精灵" in row_bad["notes"]

    # 目标精灵在仓库而不是背包：仍不能算回读通过
    bad_after_wh = json.loads(json.dumps(after_readback))
    moved = [dict(p, bag="warehouse") for p in bad_after_wh["pack"] if p["raceId"] == VICTORIA_RACE]
    bad_after_wh["pack"] = [p for p in bad_after_wh["pack"] if p["raceId"] != VICTORIA_RACE]
    bad_after_wh["warehouse"] = moved
    verify_bad_wh = MOD.verify_plan(plan, apply_result, bad_after_wh, TARGETS, CHECK)
    assert verify_bad_wh["verified"] is False

    # 活动回读仍可领取：标记未验证
    bad_after2 = json.loads(json.dumps(after_readback))
    bad_after2["activities"]["lingchuvictoria"] = token_open(ho=True, hg=False, i=8)
    verify_bad2 = MOD.verify_plan(plan, apply_result, bad_after2, TARGETS, CHECK)
    row2 = verify_bad2["results"][0]
    assert verify_bad2["verified"] is False and row2["afterStatus"] == "claimable"
    assert any("活动回读状态" in n for n in row2["notes"])
    print("  ok  回读校验：成功/缺目标/在仓库/活动仍可领均正确判定")


def test_ambiguous_write_confirmed_by_readback():
    snap = make_snapshot(pred_bag="warehouse")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    after_readback = make_after_snapshot(pred_evolved=True)
    after_readback["pack"] = after_readback.pop("pets")
    after_readback["warehouse"] = []
    first = plan["targets"][0]
    claims = [{"activity": first["activity"], "label": first["label"], "path": first["path"],
               "ok": False, "ambiguous": True, "error": "timeout", "resp": {"__timeout": True}}]
    apply_result = {"ok": False, "errors": ["apply stopped: timeout"], "claims": claims,
                    "failed": {"activity": first["activity"], "stage": "1022_1", "error": "timeout",
                               "ambiguous": True}, "after": after_readback}
    verify = MOD.verify_plan(plan, apply_result, after_readback, TARGETS, CHECK)
    assert verify["verified"] is True
    first_res = verify["results"][0]
    assert first_res["claimRespOk"] is False and first_res["claimAmbiguous"] is True
    assert first_res["verified"] is True and first_res["verifiedByReadback"] is True
    assert first_res["notes"] == []
    bad_after = json.loads(json.dumps(after_readback))
    bad_after["pack"] = [p for p in bad_after["pack"] if p["raceId"] != int(first["targetRace"])]
    verify_bad = MOD.verify_plan(plan, apply_result, bad_after, TARGETS, CHECK)
    assert verify_bad["verified"] is False
    first_bad = verify_bad["results"][0]
    assert first_bad["verified"] is False and first_bad["verifiedByReadback"] is False
    assert any("回包不确定且回读未确认：timeout" in n for n in first_bad["notes"])
    js = MOD.build_apply_js(plan, TARGETS, 1050, 8000)
    assert "classifyWriteResp" in js and "r.$ !== undefined" in js
    assert "writeAttempted" in js and "writeOk" in js and "ambiguousWrite" in js
    print("  ok  不确定写回包由回读确认，未确认时保留明确告警")


def test_apply_cli_gate_and_output_outside_repo():
    for argv in (
        ["--apply", "--activities", "lingchuvictoria"],
        ["--apply", "--user-said", "可以，你去按要求领取"],
        ["--user-said", "可以", "--activities", "lingchuvictoria", "--out", os.path.join(ROOT, "bad.json")],
        ["--activities", "lingchukala"],
        ["--activities", "lingchuuriel"],
        ["--activities", "not-an-activity"],
    ):
        try:
            MOD.main(argv)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"应拒绝参数：{argv}")
    td = tempfile.mkdtemp()
    out = os.path.join(td, "out.json")
    assert MOD.read_json(os.path.join(ROOT, "docs", "data", "pet-evo-config.json"))["entries"]["7758"]["cmdEvoId"] == 883
    with open(os.path.join(td, "x.json"), "w", encoding="utf-8") as f:
        json.dump({"a": 1}, f)
    assert MOD.read_json(os.path.join(td, "x.json")) == {"a": 1}
    assert out.endswith("out.json")
    print("  ok  CLI 参数门禁与输出路径校验")


def test_postwrite_refresh_and_strict_refresh():
    import contextlib
    import io
    import types
    mod = load_mod("aoqi-claim-apply.py", "aoqi_claim_apply_for_postwrite_test")
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "out.json")
    snap = make_snapshot()
    snap["pets"] = []  # direct 模式在无前置时直接领取唯一目标
    after = make_after_snapshot(pred_evolved=True)
    after["pack"] = after.pop("pets")
    after["warehouse"] = []
    claims = [{"activity": a, "label": a, "path": "direct_one_level", "ok": True, "resp": {"r": 1}}
              for a in mod.SUPPORTED]
    state = {"fail_after": True, "sources": [], "evals": 0}

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            state["evals"] += 1
            if state["evals"] == 1:
                return json.loads(json.dumps(snap))
            return {"ok": True, "errors": [], "claims": json.loads(json.dumps(claims)),
                    "after": json.loads(json.dumps(after)), "moves": []}

    class RefreshError(RuntimeError):
        pass

    def fake_refresh_from_snapshot(snapshot, out_path=None, source="preclaim"):
        state["sources"].append(source)
        if state["fail_after"] and "postwrite" in source:
            return {"ok": False, "error": "disk full"}
        return {"ok": True, "source": source, "petCount": 1}

    fake_refresh = types.SimpleNamespace(
        RefreshError=RefreshError,
        refresh_owned_from_snapshot=fake_refresh_from_snapshot,
        require_refresh_ok=lambda info, action="": info,
    )
    old_api = mod.load_api_module
    old_refresh = mod.load_refresh_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=FakeClient)
    mod.load_refresh_module = lambda: fake_refresh
    try:
        state.update({"fail_after": True, "sources": [], "evals": 0})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--mode", "direct", "--apply", "--user-said", "测试领取",
                           "--activities", "lingchuvictoria",
                           "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0, buf.getvalue()
        assert state["sources"] == ["aoqi-claim-apply preclaim", "aoqi-claim-apply postwrite"], state
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["ok"] is True and saved["cacheStale"] is True
        assert saved["ownedRefreshAfter"]["ok"] is False
        assert saved["warnings"] == ["写后拥有缓存刷新失败：disk full"]
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["ok"] is True and summary["cacheStale"] is True
        assert summary["warnings"] == ["写后拥有缓存刷新失败：disk full"]
        assert summary["strictRefresh"] is False and summary["ownedRefreshAfter"]["ok"] is False
        # --strict-refresh：写后刷新失败返回独立退出码 3
        state.update({"fail_after": True, "sources": [], "evals": 0})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--mode", "direct", "--apply", "--user-said", "测试领取",
                           "--activities", "lingchuvictoria", "--strict-refresh",
                           "--out", out_path, "--throttle-ms", "0"])
        assert rc == 3
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["strictRefresh"] is True and summary["cacheStale"] is True
        # 写后刷新成功：cacheStale=false、无警告、严格模式退出码 0
        state.update({"fail_after": False, "sources": [], "evals": 0})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--mode", "direct", "--apply", "--user-said", "测试领取",
                           "--activities", "lingchuvictoria", "--strict-refresh",
                           "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["cacheStale"] is False and summary["warnings"] == []
        assert summary["ownedRefreshAfter"]["source"] == "aoqi-claim-apply postwrite"
        # 工具函数边界：失败优先返回 2，成功且严格刷新陈旧返回 3
        assert mod.result_exit_code(True, True, False) == 0
        assert mod.result_exit_code(True, True, True) == 3
        assert mod.result_exit_code(False, True, True) == 2
        assert mod.result_exit_code(True, False, True) == 0
    finally:
        mod.load_api_module = old_api
        mod.load_refresh_module = old_refresh
    print("  ok  claim-apply 写后刷新、cacheStale 警告与严格退出码")


def test_uncertain_claim_apply_exit_and_summary():
    import contextlib
    import io
    import types
    mod = load_mod("aoqi-claim-apply.py", "aoqi_claim_apply_for_ambiguous_test")
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "out.json")
    snap = make_snapshot(pred_bag="warehouse")
    after = make_after_snapshot(pred_evolved=True)
    after["pack"] = after.pop("pets")
    after["warehouse"] = []
    claims = [{"activity": "lingchuvictoria", "label": "凛霜誓刃·维多利亚", "path": "evolve_inherit",
               "ok": False, "ambiguous": True, "error": "timeout", "resp": {"__timeout": True}}]

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            if "writeAttempted" in js or ("1022_1" in js and "apply" in js.lower() and "claims" in js):
                return {"ok": False, "errors": ["apply stopped: timeout"], "claims": json.loads(json.dumps(claims)),
                        "failed": {"activity": "lingchuvictoria", "stage": "1022_1", "error": "timeout",
                                   "ambiguous": True},
                        "after": json.loads(json.dumps(after)),
                        "writeAttempted": 1, "writeOk": 0, "ambiguousWrite": 1, "moves": []}
            return json.loads(json.dumps(snap))

    fake_refresh = types.SimpleNamespace(
        RefreshError=RuntimeError,
        refresh_owned_from_snapshot=lambda snapshot, out_path=None, source="preclaim":
            {"ok": True, "source": source, "petCount": 1},
        require_refresh_ok=lambda info, action="": info,
    )
    old_api = mod.load_api_module
    old_refresh = mod.load_refresh_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=FakeClient)
    mod.load_refresh_module = lambda: fake_refresh
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--mode", "auto", "--apply", "--user-said", "测试领取",
                           "--activities", "lingchuvictoria", "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0, buf.getvalue()
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["ok"] is True and saved["uncertainConfirmedByReadback"] is True
        assert saved["writeAttempted"] == 1 and saved["writeOk"] == 0 and saved["ambiguousWrite"] == 1
        assert saved["ambiguousConfirmedWrite"] == 1 and saved["ambiguousPendingWrite"] == 0
        assert saved["verifiedByReadback"] is True
        assert saved["writeUncertain"] is True
        assert any("已通过回读确认成功" in w for w in saved["warnings"]), saved["warnings"]
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["ok"] is True and summary["ambiguousWrite"] == 1
        assert summary["ambiguousConfirmedWrite"] == 1 and summary["ambiguousPendingWrite"] == 0
        assert summary["verifiedByReadback"] is True
        assert summary["writeAttempted"] == 1 and summary["writeUncertain"] is True
        assert summary["uncertainConfirmedByReadback"] is True
        assert summary["errors"] == []
        assert summary["applyErrors"] == ["apply stopped: timeout"]
        # 回读未确认成功：不确定写应保留为待确认，不能因已尝试写就当成成功
        after["pack"] = []
        after["warehouse"] = []
        out_pending = os.path.join(td, "out-pending.json")
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = mod.main(["--mode", "auto", "--apply", "--user-said", "测试领取",
                            "--activities", "lingchuvictoria", "--out", out_pending, "--throttle-ms", "0"])
        assert rc2 == 2, buf2.getvalue()
        saved2 = json.load(open(out_pending, encoding="utf-8"))
        assert saved2["ok"] is False and saved2["ambiguousWrite"] == 1
        assert saved2["ambiguousConfirmedWrite"] == 0 and saved2["ambiguousPendingWrite"] == 1
        assert saved2["verifiedByReadback"] is False
        assert any("未确认回包" in w for w in saved2["warnings"]), saved2["warnings"]
        summary2 = json.loads(buf2.getvalue().strip().splitlines()[-1])
        assert summary2["ambiguousConfirmedWrite"] == 0 and summary2["ambiguousPendingWrite"] == 1
    finally:
        mod.load_api_module = old_api
        mod.load_refresh_module = old_refresh
    print("  ok  claim-apply 不确定写回读确认/待确认两态计数、告警与退出码")


def test_plan_blocks_owned_target_duplicate_target_and_readback_count():
    snap = make_snapshot(pred_bag="pack")
    snap_owned = json.loads(json.dumps(snap))
    snap_owned["pets"].append({"id": 300, "raceId": VICTORIA_RACE, "name": "灵初维多利亚", "level": 1, "bag": "pack"})
    plan_owned = MOD.build_plan(snap_owned, TARGETS, "auto", CHECK)
    row = plan_owned["targets"][0]
    assert row["action"] == "blocked" and "目标精灵已拥有" in row["reason"]
    assert plan_owned["canApply"] is False

    # 同目标 raceId 重复计划：第二项必须阻断
    snap_dup = json.loads(json.dumps(snap))
    snap_dup["activities"]["lingchuvictoria_dup"] = token_open()
    duplicate_targets = json.loads(json.dumps(TARGETS))
    second = json.loads(json.dumps(TARGETS[0]))
    second["activity"] = "lingchuvictoria_dup"
    duplicate_targets.append(second)
    plan_dup = MOD.build_plan(snap_dup, duplicate_targets, "auto", CHECK)
    rows = {t["activity"]: t for t in plan_dup["targets"]}
    assert rows["lingchuvictoria"]["action"] == "claim"
    assert rows["lingchuvictoria_dup"]["action"] == "blocked"
    assert "禁止重复领取" in rows["lingchuvictoria_dup"]["reason"] or "禁止重复使用" in rows["lingchuvictoria_dup"]["reason"]
    assert plan_dup["canApply"] is False

    # 同前置实例重复消耗：第二项必须阻断
    snap_preddup = json.loads(json.dumps(snap))
    snap_preddup["activities"]["lingchuvictoria_other"] = token_open()
    dup_pred_targets = json.loads(json.dumps(TARGETS))
    other = json.loads(json.dumps(TARGETS[0]))
    other["activity"] = "lingchuvictoria_other"
    other["targetRace"] = 6575
    other["targetName"] = "[灵初]谋定千算·诸葛亮"
    dup_pred_targets.append(other)
    plan_pred = MOD.build_plan(snap_preddup, dup_pred_targets, "auto", CHECK)
    rows2 = {t["activity"]: t for t in plan_pred["targets"]}
    assert rows2["lingchuvictoria"]["action"] == "claim"
    assert rows2["lingchuvictoria_other"]["action"] == "blocked"
    assert "前置实例 id=34" in rows2["lingchuvictoria_other"]["reason"]

    js = MOD.build_apply_js(MOD.build_plan(snap, TARGETS, "auto", CHECK), TARGETS, 1050, 8000)
    assert "写前目标精灵已拥有" in js and "predRace" in js and '"predRace":6264' in js
    assert "前置实例在仓库，计划未包含取回背包步骤" in js

    # 回读目标数量未增加（即使目标在写前已存在）也不得判为领取成功
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    plan["beforePets"].append({"id": 300, "raceId": VICTORIA_RACE, "name": "灵初维多利亚", "level": 1, "bag": "pack"})
    after_readback = make_after_snapshot(pred_evolved=True)
    after_readback["pack"] = after_readback.pop("pets")
    after_readback["warehouse"] = []
    claims = [{"activity": x["activity"], "ok": True} for x in plan["targets"]]
    verify = MOD.verify_plan(plan, {"claims": claims}, after_readback, TARGETS, CHECK)
    row_v = verify["results"][0]
    assert row_v["newTargetPet"] is False and row_v["verified"] is False
    assert "回读目标精灵数量未增加" in row_v["notes"]
    # 前置实例仍在且未变为目标时，即使目标数量增加也不能判进化成功
    bad_pred = json.loads(json.dumps(after_readback))
    bad_pred["pack"].append({"id": PRED_ID, "raceId": PRED_RACE, "name": "[神运]凛霜舞锋·维多利亚",
                             "level": 100, "bag": "pack"})
    verify_pred = MOD.verify_plan(plan, {"claims": claims}, bad_pred, TARGETS, CHECK)
    row_pred = verify_pred["results"][0]
    assert row_pred["predecessorConsumed"] is False and row_pred["verified"] is False
    assert any("前置实例未确认被消耗" in x for x in row_pred["notes"])
    print("  ok  claim-apply 计划阻断已拥有目标/重复前置并严格校验回读数量")


def test_malformed_snapshot_pets_block_plan_and_verify():
    snap = make_snapshot()
    snap["pets"].append("bad")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    assert plan["canApply"] is False and plan["claimCount"] == 0
    assert "快照精灵记录非法" in plan["errors"][0]
    assert all(t["action"] == "blocked" for t in plan["targets"])

    snap2 = make_snapshot()
    snap2["pets"][0]["id"] = 0
    plan2 = MOD.build_plan(snap2, TARGETS, "auto", CHECK)
    assert plan2["canApply"] is False and "快照精灵记录非法" in plan2["errors"][0]

    snap3 = make_snapshot()
    snap3["pets"] = "bad"
    try:
        MOD.snapshot_pets(snap3)
    except ValueError as exc:
        assert "pets 必须是数组" in str(exc)
    else:
        raise AssertionError("非数组 pets 应抛 ValueError")

    good = make_snapshot()
    plan_good = MOD.build_plan(good, TARGETS, "auto", CHECK)
    plan_good["beforePets"] = MOD.snapshot_pets(good)
    after = make_after_snapshot(pred_evolved=True)
    after["pets"].append({"id": 0, "raceId": VICTORIA_RACE, "name": "bad", "level": 1, "bag": "pack"})
    claims = [{"activity": x["activity"], "ok": True} for x in plan_good["targets"]]
    verify = MOD.verify_plan(plan_good, {"claims": claims}, after, TARGETS, CHECK)
    assert verify["verified"] is False
    notes = [n for r in verify["results"] for n in (r.get("notes") or [])]
    assert any("回读快照精灵记录非法" in n for n in notes), notes
    read_js = MOD.build_read_js(TARGETS, 8000)
    assert "精灵记录非法" in read_js and ".filter((p) => p.id && p.raceId)" not in read_js
    apply_js = MOD.build_apply_js(plan_good, TARGETS, 1050, 8000)
    assert "写前读取背包失败" in apply_js and "readback pack" in apply_js
    print("  ok  claim-apply 严格拒绝畸形快照并阻断写前计划与写后回读")


def test_new_activity_specs_and_read_probes():
    evo = CHECK.load_evo_config(MOD.DEFAULT_EVO_CONFIG)
    all_targets = MOD.build_target_specs(MOD.SUPPORTED, evo, CHECK)
    by = {t["activity"]: t for t in all_targets}
    # 钻石但丁：po=true 可领取，直接领取 1 级；不发送 188 钻一键开启
    diamond = by["lingchudiamonddante"]
    snap_d = {"ok": True, "errors": [], "capacity": 100, "pets": [],
              "activities": {"lingchudiamonddante": {"r": 1, "po": True, "pg": False, "gc0": 620}}}
    plan_d = MOD.build_plan(snap_d, [diamond], "auto", CHECK)
    assert plan_d["canApply"] is True and plan_d["claimCount"] == 1, plan_d
    assert plan_d["targets"][0]["path"] == "direct_one_level"
    read_d = MOD.build_read_js([diamond], 8000)
    assert '"ai":5954' in read_d or '"ai": 5954' in read_d
    # 黑金但丁：必须已有 7763 前置，走进化路径，evi=885；po[1]=false 时阻断
    black = by["lingchublackdante"]
    snap_b = {"ok": True, "errors": [], "capacity": 100,
              "pets": [{"id": 77, "raceId": 7763, "name": "[灵初]永夜帝狱·但丁", "level": 100, "bag": "pack"}],
              "activities": {"lingchublackdante": {"r": 1, "po": [True, True], "pg": [False, False],
                                                    "p1": 1, "p2": 1, "p3": 1}}}
    plan_b = MOD.build_plan(snap_b, [black], "evolve", CHECK)
    assert plan_b["canApply"] is True and plan_b["claimCount"] == 1, plan_b
    assert plan_b["targets"][0]["path"] == "evolve_inherit" and plan_b["targets"][0]["evi"] == 885
    snap_b2 = json.loads(json.dumps(snap_b))
    snap_b2["activities"]["lingchublackdante"]["po"] = [True, False]
    plan_b2 = MOD.build_plan(snap_b2, [black], "evolve", CHECK)
    assert plan_b2["canApply"] is False and plan_b2["claimCount"] == 0
    # 星绛：po=true 可领取；写前只读探针为 5945
    xj = by["sssxingjiangchallenge"]
    snap_x = {"ok": True, "errors": [], "capacity": 100, "pets": [],
              "activities": {"sssxingjiangchallenge": {"r": 1, "po": True, "pg": False}}}
    plan_x = MOD.build_plan(snap_x, [xj], "auto", CHECK)
    assert plan_x["canApply"] is True and plan_x["claimCount"] == 1, plan_x
    read_x = MOD.build_read_js([xj], 8000)
    assert '"ai":5945' in read_x or '"ai": 5945' in read_x
    print("  ok  三个新活动规格：只读探针与计划门禁均按服务端 po/pg 判定")


def test_new_activity_post_assertions_and_ambiguous_retry_block():
    evo = CHECK.load_evo_config(MOD.DEFAULT_EVO_CONFIG)
    specs = {t["activity"]: t for t in MOD.build_target_specs(MOD.SUPPORTED, evo, CHECK)}

    def run_case(activity, before_act, after_act, pred_race, target_race, path_mode="auto"):
        pets = ([{"id": 77, "raceId": pred_race, "name": "[灵初]前置形态", "level": 100, "bag": "pack"}]
                if pred_race else [])
        snap = {"ok": True, "errors": [], "capacity": 100, "pets": pets,
                "activities": {activity: before_act}}
        plan = MOD.build_plan(snap, [specs[activity]], path_mode, CHECK)
        assert plan["canApply"] is True, plan
        plan["beforePets"] = MOD.snapshot_pets(snap)
        after_pets = [p for p in pets if p["raceId"] != pred_race] + \
                     [{"id": 88, "raceId": target_race, "name": "[灵初]目标", "level": 1, "bag": "pack"}]
        after = {"ok": True, "errors": [], "capacity": 100, "pets": after_pets,
                 "activities": {activity: after_act}}
        claims = [{"activity": activity, "label": plan["targets"][0]["label"], "path": plan["targets"][0]["path"],
                   "ok": True, "resp": {"r": 1}}]
        verify = MOD.verify_plan(plan, {"claims": claims}, after, [specs[activity]], CHECK)
        return verify

    # 黑金但丁：专属断言要求 pg[1]=true 且 p1..p3 全通关
    before_b = {"r": 1, "po": [True, True], "pg": [False, False], "p1": 1, "p2": 1, "p3": 1}
    after_b = {"r": 1, "po": [True, True], "pg": [False, True], "p1": 1, "p2": 1, "p3": 1}
    ok_b = run_case("lingchublackdante", before_b, after_b, 7763, 7771, "evolve")
    row_b = ok_b["results"][0]
    assert ok_b["verified"] is True and row_b["postAssertion"]["checks"]["blackGoldPgIndex1"] is True, row_b
    bad_b_act = dict(after_b, pg=[False, False])
    bad_b = run_case("lingchublackdante", {"r": 1, "po": [True, True], "pg": [False, False], "p1": 1, "p2": 1, "p3": 1},
                     bad_b_act, 7763, 7771, "evolve")
    assert bad_b["verified"] is False and any("黑金但丁专属断言" in n for n in bad_b["results"][0]["notes"])

    # 星绛：专属断言要求 pg=true 且 p1..p6 全通关
    before_x = {"r": 1, "po": True, "pg": False, **{f"p{i}": 1 for i in range(1, 7)}}
    after_x = {"r": 1, "po": True, "pg": True, **{f"p{i}": 1 for i in range(1, 7)}}
    ok_x = run_case("sssxingjiangchallenge", before_x, after_x, 0, 7752, "auto")
    row_x = ok_x["results"][0]
    assert ok_x["verified"] is True and row_x["postAssertion"]["checks"]["challengeAllPassed"] is True, row_x
    bad_x_act = dict(after_x, p6=0)
    bad_x = run_case("sssxingjiangchallenge", before_x, bad_x_act, 0, 7752, "auto")
    assert bad_x["verified"] is False and any("星绛专属断言" in n for n in bad_x["results"][0]["notes"])

    # 回包不确定且回读未确认：禁止自动重试，要求人工确认
    snap = {"ok": True, "errors": [], "capacity": 100, "pets": [],
            "activities": {"lingchudiamonddante": {"r": 1, "po": True, "pg": False, "gc0": 620}}}
    plan = MOD.build_plan(snap, [specs["lingchudiamonddante"]], "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    after = {"ok": True, "errors": [], "capacity": 100, "pets": [], "activities": {
        "lingchudiamonddante": {"r": 1, "po": True, "pg": False, "gc0": 620}}}
    claims = [{"activity": "lingchudiamonddante", "label": "钻石但丁", "path": "direct_one_level",
               "ok": False, "ambiguous": True, "error": "timeout", "resp": {"__timeout": True}}]
    v = MOD.verify_plan(plan, {"claims": claims}, after, [specs["lingchudiamonddante"]], CHECK)
    row = v["results"][0]
    assert v["verified"] is False and row["retryBlocked"] is True
    assert row["retryPolicy"] == "manual_confirmation_required" and row["writeAttempts"] == 1
    print("  ok  三个新活动专属写后断言与不确定写禁止自动重试")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-claim-apply 测试通过：{len(tests)} 项")
