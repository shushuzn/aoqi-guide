#!/usr/bin/env python3
"""aoqi-claim-apply.py 计划、写接口门禁与回读校验回归测试（全程离线）。"""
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


def token_open(ho=True, hg=False, i=8):
    return {"r": 1, "ho": ho, "hg": hg, "i": i, "w": [False] * 7, "t": 2, "mt": 13, "cd": 0}


def make_snapshot(pred_bag="warehouse", capacity=100, pack_extra=0, overrides=None):
    pets = [{"id": 34, "raceId": 4368, "name": "[星迹]终神无暗·尤列尔", "level": 100, "bag": pred_bag}]
    for idx in range(pack_extra):
        pets.append({"id": 100 + idx, "raceId": 5990 + idx, "name": "[灵初]测试精灵", "level": 1, "bag": "pack"})
    acts = {k: token_open() for k in MOD.TARGET_ACTIVITY_RACE}
    if overrides:
        acts.update(overrides)
    return {"ok": True, "errors": [], "capacity": capacity, "pets": pets, "activities": acts}


def make_after_snapshot(pred_evolved=False):
    pets = [
        {"id": 34 if not pred_evolved else 135, "raceId": 6718, "name": "[灵初]寂暗神终·尤列尔", "level": 100, "bag": "pack"},
        {"id": 201, "raceId": 7688, "name": "灵初卡拉", "level": 1, "bag": "pack"},
        {"id": 202, "raceId": 7410, "name": "灵初夕", "level": 1, "bag": "pack"},
        {"id": 203, "raceId": 7758, "name": "灵初维多利亚", "level": 1, "bag": "pack"},
        {"id": 204, "raceId": 6575, "name": "[灵初]谋定千算·诸葛亮", "level": 1, "bag": "pack"},
    ]
    return {"ok": True, "errors": [], "capacity": 100, "pets": pets,
            "activities": {k: token_open(ho=True, hg=True, i=0) for k in MOD.TARGET_ACTIVITY_RACE}}


MOD = load_mod("aoqi-claim-apply.py", "aoqi_claim_apply_for_test")
CHECK = load_mod("aoqi-claim-check.py", "aoqi_claim_check_for_apply_test")
TARGETS = MOD.build_target_specs(MOD.SUPPORTED, CHECK.load_evo_config(MOD.DEFAULT_EVO_CONFIG), CHECK)


def test_target_specs_use_official_cmd_evo_id():
    by = {t["activity"]: t for t in TARGETS}
    assert by["lingchukala"]["cmdEvoId"] == 870
    assert by["lingchuuriel"]["cmdEvoId"] == 729
    assert by["lingchuxi"]["cmdEvoId"] == 835
    assert by["lingchuvictoria"]["cmdEvoId"] == 883
    assert by["lingchuzhugeliang"]["cmdEvoId"] == 705
    assert by["lingchuuriel"]["required"][0]["raceId"] == 4368
    assert by["lingchuzhugeliang"]["targetRace"] == 6575
    assert all(t["evolveAvailable"] and t["directAvailable"] for t in TARGETS)


def test_auto_plan_evolves_owned_predecessor_and_direct_claims_rest():
    snap = make_snapshot(pred_bag="warehouse")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    assert plan["canApply"] is True and plan["claimCount"] == 5 and not plan["errors"]
    by = {t["activity"]: t for t in plan["targets"]}
    uriel = by["lingchuuriel"]
    assert uriel["path"] == "evolve_inherit"
    assert uriel["pi"] == 34 and uriel["ri"] == 6718 and uriel["evi"] == 729 and uriel["ch"] == 1
    assert uriel["needsMoveToBag"] is True and uriel["predPetId"] == 34
    assert uriel["predecessor"]["raceId"] == 4368 and uriel["predecessor"]["inherit"] == "partial"
    for act in ("lingchukala", "lingchuxi", "lingchuvictoria", "lingchuzhugeliang"):
        row = by[act]
        assert row["path"] == "direct_one_level"
        assert row["pi"] == -1 and row["ch"] == 0 and row["needsMoveToBag"] is False
    js = MOD.build_apply_js(plan, TARGETS, 1050, 8000)
    assert '"pi":34' in js and '"ch":1' in js and '"pi":-1' in js
    assert '1022_1' in js and 'sendPet2Package' in js and 'getMyPets' in js
    read_js = MOD.build_read_js(TARGETS, 8000)
    assert "1008_20261106_lckl_0" in read_js and "1008_20250718_lczgl_0" in read_js
    assert "sendXtMessage" in read_js and "1022_1" not in read_js


def test_predecessor_in_pack_needs_no_move():
    snap = make_snapshot(pred_bag="pack")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    uriel = next(t for t in plan["targets"] if t["activity"] == "lingchuuriel")
    assert uriel["path"] == "evolve_inherit" and uriel["needsMoveToBag"] is False
    assert uriel["predPetId"] is None


def test_direct_and_evolve_modes():
    snap = make_snapshot()
    direct = MOD.build_plan(snap, TARGETS, "direct", CHECK)
    assert direct["claimCount"] == 4 and direct["canApply"] is False
    blocked_uriel = next(t for t in direct["targets"] if t["activity"] == "lingchuuriel")
    assert blocked_uriel["action"] == "blocked" and "固定走前置进化" in blocked_uriel["reason"]
    assert all(t["path"] == "direct_one_level" and t["pi"] == -1 and t["ch"] == 0
               for t in direct["targets"] if t["action"] == "claim")
    evolve = MOD.build_plan(snap, TARGETS, "evolve", CHECK)
    assert evolve["claimCount"] == 1 and len(evolve["errors"]) == 4
    assert evolve["canApply"] is False
    only = next(t for t in evolve["targets"] if t["activity"] == "lingchuuriel")
    assert only["path"] == "evolve_inherit"


def test_not_claimable_and_already_obtained_statuses():
    snap = make_snapshot(overrides={"lingchuxi": token_open(ho=False, hg=False, i=7)})
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    xi = next(t for t in plan["targets"] if t["activity"] == "lingchuxi")
    assert xi["action"] == "blocked" and xi["beforeStatus"] == "not_ready"
    assert plan["canApply"] is False and any("lingchuxi" in e for e in plan["errors"])

    snap2 = make_snapshot(overrides={"lingchukala": token_open(ho=True, hg=True, i=0)})
    plan2 = MOD.build_plan(snap2, TARGETS, "auto", CHECK)
    kala = next(t for t in plan2["targets"] if t["activity"] == "lingchukala")
    assert kala["action"] == "skip" and kala["beforeStatus"] == "already_obtained"
    assert plan2["claimCount"] == 4 and plan2["skipCount"] == 1 and plan2["canApply"] is True


def test_warehouse_predecessor_requires_pack_capacity():
    snap = make_snapshot(pred_bag="warehouse", capacity=2, pack_extra=2)
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    uriel = next(t for t in plan["targets"] if t["activity"] == "lingchuuriel")
    assert uriel["action"] == "blocked" and "背包已满" in uriel["reason"]
    assert plan["canApply"] is False


def test_verify_plan_success_and_failure_detection():
    snap = make_snapshot(pred_bag="warehouse")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    claims = []
    for item in plan["targets"]:
        claims.append({"activity": item["activity"], "label": item["label"], "path": item["path"], "ok": True, "resp": {"r": 1}})
    # 写接口回读格式：after 为 {pack, warehouse, activities}，不是统一 pets 数组
    after_readback = make_after_snapshot(pred_evolved=True)
    after_readback["pack"] = after_readback.pop("pets")
    after_readback["warehouse"] = []
    assert "pets" not in after_readback
    apply_result = {"ok": True, "errors": [], "claims": claims, "after": after_readback}
    verify = MOD.verify_plan(plan, apply_result, apply_result["after"], TARGETS, CHECK)
    assert verify["verified"] is True
    assert all(r["verified"] for r in verify["results"] if r["action"] == "claim")
    uriel = next(r for r in verify["results"] if r["activity"] == "lingchuuriel")
    assert uriel["targetInPackAfter"] is True and uriel["targetPetsAfter"] == 1

    # 回包成功但回读背包没有目标精灵：不能算验证通过
    bad_after = json.loads(json.dumps(after_readback))
    bad_after["pack"] = [p for p in bad_after["pack"] if p["raceId"] != 7688]
    verify_bad = MOD.verify_plan(plan, apply_result, bad_after, TARGETS, CHECK)
    assert verify_bad["verified"] is False
    kala = next(r for r in verify_bad["results"] if r["activity"] == "lingchukala")
    assert kala["verified"] is False and "回读背包未找到目标精灵" in kala["notes"]

    # 目标精灵在仓库而不是背包：仍不能算回读通过
    bad_after_wh = json.loads(json.dumps(after_readback))
    moved = [dict(p, bag="warehouse") for p in bad_after_wh["pack"] if p["raceId"] == 7688]
    bad_after_wh["pack"] = [p for p in bad_after_wh["pack"] if p["raceId"] != 7688]
    bad_after_wh["warehouse"] = moved
    verify_bad_wh = MOD.verify_plan(plan, apply_result, bad_after_wh, TARGETS, CHECK)
    assert verify_bad_wh["verified"] is False

    # 活动回读仍可领取：标记未验证
    bad_after2 = json.loads(json.dumps(after_readback))
    bad_after2["activities"]["lingchuxi"] = token_open(ho=True, hg=False, i=8)
    verify_bad2 = MOD.verify_plan(plan, apply_result, bad_after2, TARGETS, CHECK)
    xi = next(r for r in verify_bad2["results"] if r["activity"] == "lingchuxi")
    assert verify_bad2["verified"] is False and xi["afterStatus"] == "claimable"
    assert any("活动回读状态" in n for n in xi["notes"])


def test_ambiguous_write_confirmed_by_readback():
    snap = make_snapshot(pred_bag="warehouse")
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    after_readback = make_after_snapshot(pred_evolved=True)
    after_readback["pack"] = after_readback.pop("pets")
    after_readback["warehouse"] = []
    first = plan["targets"][0]
    claims = []
    for item in plan["targets"]:
        if item["activity"] == first["activity"]:
            claims.append({"activity": item["activity"], "label": item["label"], "path": item["path"],
                           "ok": False, "ambiguous": True, "error": "timeout", "resp": {"__timeout": True}})
        else:
            claims.append({"activity": item["activity"], "label": item["label"], "path": item["path"],
                           "ok": True, "resp": {"r": 1}})
    apply_result = {"ok": False, "errors": ["apply stopped: timeout"], "claims": claims,
                    "failed": {"activity": first["activity"], "stage": "1022_1", "error": "timeout",
                               "ambiguous": True}, "after": after_readback}
    verify = MOD.verify_plan(plan, apply_result, after_readback, TARGETS, CHECK)
    assert verify["verified"] is True
    first_res = next(r for r in verify["results"] if r["activity"] == first["activity"])
    assert first_res["claimRespOk"] is False and first_res["claimAmbiguous"] is True
    assert first_res["verified"] is True and first_res["verifiedByReadback"] is True
    assert first_res["notes"] == []
    bad_after = json.loads(json.dumps(after_readback))
    bad_after["pack"] = [p for p in bad_after["pack"] if p["raceId"] != int(first["targetRace"])]
    verify_bad = MOD.verify_plan(plan, apply_result, bad_after, TARGETS, CHECK)
    assert verify_bad["verified"] is False
    first_bad = next(r for r in verify_bad["results"] if r["activity"] == first["activity"])
    assert first_bad["verified"] is False and first_bad["verifiedByReadback"] is False
    assert any("回包不确定且回读未确认：timeout" in n for n in first_bad["notes"])
    js = MOD.build_apply_js(plan, TARGETS, 1050, 8000)
    assert "classifyWriteResp" in js and "r.$ !== undefined" in js
    assert "writeAttempted" in js and "writeOk" in js and "ambiguousWrite" in js
    print("  ok  不确定写回包由回读确认，未确认时保留明确告警")


def test_apply_cli_gate_and_output_outside_repo():
    for argv in (
        ["--apply", "--activities", "lingchukala"],
        ["--apply", "--user-said", "可以，你去按要求领取"],
        ["--user-said", "可以", "--activities", "lingchukala", "--out", os.path.join(ROOT, "bad.json")],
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
    assert MOD.read_json(os.path.join(ROOT, "docs", "data", "pet-evo-config.json"))["entries"]["6718"]["cmdEvoId"] == 729
    with open(os.path.join(td, "x.json"), "w", encoding="utf-8") as f:
        json.dump({"a": 1}, f)
    assert MOD.read_json(os.path.join(td, "x.json")) == {"a": 1}
    assert out.endswith("out.json")


def test_postwrite_refresh_and_strict_refresh():
    import contextlib
    import io
    import types
    mod = load_mod("aoqi-claim-apply.py", "aoqi_claim_apply_for_postwrite_test")
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "out.json")
    snap = make_snapshot()
    snap["pets"] = []  # direct 模式在无前置时直接领取全部目标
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
        return {"ok": True, "source": source, "petCount": 5}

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
                           "--activities", ",".join(mod.SUPPORTED),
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
                           "--activities", ",".join(mod.SUPPORTED), "--strict-refresh",
                           "--out", out_path, "--throttle-ms", "0"])
        assert rc == 3
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["strictRefresh"] is True and summary["cacheStale"] is True
        # 写后刷新成功：cacheStale=false、无警告、严格模式退出码 0
        state.update({"fail_after": False, "sources": [], "evals": 0})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--mode", "direct", "--apply", "--user-said", "测试领取",
                           "--activities", ",".join(mod.SUPPORTED), "--strict-refresh",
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
    claims = [{"activity": "lingchuuriel", "label": "尤列尔", "path": "evolve_inherit",
               "ok": False, "ambiguous": True, "error": "timeout", "resp": {"__timeout": True}}]

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            if "writeAttempted" in js or "1022_1" in js and "apply" in js.lower() and "claims" in js:
                return {"ok": False, "errors": ["apply stopped: timeout"], "claims": json.loads(json.dumps(claims)),
                        "failed": {"activity": "lingchuuriel", "stage": "1022_1", "error": "timeout",
                                   "ambiguous": True},
                        "after": json.loads(json.dumps(after)),
                        "writeAttempted": 1, "writeOk": 0, "ambiguousWrite": 1, "moves": []}
            return json.loads(json.dumps(snap))

    fake_refresh = types.SimpleNamespace(
        RefreshError=RuntimeError,
        refresh_owned_from_snapshot=lambda snapshot, out_path=None, source="preclaim":
            {"ok": True, "source": source, "petCount": 6},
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
                           "--activities", "lingchuuriel", "--out", out_path, "--throttle-ms", "0"])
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
                            "--activities", "lingchuuriel", "--out", out_pending, "--throttle-ms", "0"])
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



def test_plan_blocks_owned_target_duplicate_pred_and_readback_count():
    snap = make_snapshot(pred_bag="pack")
    snap_owned = json.loads(json.dumps(snap))
    snap_owned["pets"].append({"id": 300, "raceId": 6718, "name": "[灵初]寂暗神终·尤列尔", "level": 1, "bag": "pack"})
    plan_owned = MOD.build_plan(snap_owned, TARGETS, "auto", CHECK)
    uriel = next(t for t in plan_owned["targets"] if t["activity"] == "lingchuuriel")
    assert uriel["action"] == "blocked" and "目标精灵已拥有" in uriel["reason"]
    assert plan_owned["canApply"] is False

    dup_targets = json.loads(json.dumps(TARGETS))
    for t in dup_targets:
        if t["activity"] in ("lingchukala", "lingchuxi"):
            t["required"] = [{"raceId": 4368, "name": "[星迹]终神无暗·尤列尔", "inherit": "partial"}]
            t["evolveAvailable"] = True
    plan_dup = MOD.build_plan(snap, dup_targets, "auto", CHECK)
    rows = {t["activity"]: t for t in plan_dup["targets"]}
    assert rows["lingchukala"]["action"] == "claim" and rows["lingchuxi"]["action"] == "blocked"
    assert "前置实例 id=34" in rows["lingchuxi"]["reason"]
    assert plan_dup["canApply"] is False

    js = MOD.build_apply_js(MOD.build_plan(snap, TARGETS, "auto", CHECK), TARGETS, 1050, 8000)
    assert "写前目标精灵已拥有" in js and "predRace" in js and '"predRace":4368' in js
    assert "前置实例在仓库，计划未包含取回背包步骤" in js

    # 回读目标数量未增加（即使目标在写前已存在）也不得判为领取成功
    plan = MOD.build_plan(snap, TARGETS, "auto", CHECK)
    plan["beforePets"] = MOD.snapshot_pets(snap)
    plan["beforePets"].append({"id": 300, "raceId": 7688, "name": "灵初卡拉", "level": 1, "bag": "pack"})
    after_readback = make_after_snapshot(pred_evolved=True)
    after_readback["pack"] = after_readback.pop("pets")
    after_readback["warehouse"] = []
    claims = [{"activity": x["activity"], "ok": True} for x in plan["targets"]]
    verify = MOD.verify_plan(plan, {"claims": claims}, after_readback, TARGETS, CHECK)
    kala = next(r for r in verify["results"] if r["activity"] == "lingchukala")
    assert kala["newTargetPet"] is False and kala["verified"] is False
    assert "回读目标精灵数量未增加" in kala["notes"]
    # 前置实例仍在且未变为目标时，即使目标数量增加也不能判进化成功
    bad_pred = json.loads(json.dumps(after_readback))
    bad_pred["pack"].append({"id": 34, "raceId": 4368, "name": "[星迹]终神无暗·尤列尔", "level": 100, "bag": "pack"})
    verify_pred = MOD.verify_plan(plan, {"claims": claims}, bad_pred, TARGETS, CHECK)
    uriel = next(r for r in verify_pred["results"] if r["activity"] == "lingchuuriel")
    assert uriel["predecessorConsumed"] is False and uriel["verified"] is False
    assert any("前置实例未确认被消耗" in x for x in uriel["notes"])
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
    after["pets"].append({"id": 0, "raceId": 7688, "name": "bad", "level": 1, "bag": "pack"})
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


def run():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-claim-apply 测试通过：{len(tests)} 项")


if __name__ == "__main__":
    run()