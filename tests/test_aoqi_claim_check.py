#!/usr/bin/env python3
"""aoqi-claim-check.py 只读领取状态核验回归测试（仅覆盖在期活动/常驻系统探针）。"""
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
    path = os.path.join(SCRIPTS, "aoqi-claim-check.py")
    spec = importlib.util.spec_from_file_location("aoqi_claim_check_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def make_candidates():
    rows = [
        ("[灵初]凛霜誓刃·维多利亚", 7758, "arrow_lingchuvictoria", "点亮文字得维多利亚获得"),
        ("[灵初]永夜帝狱·但丁", 7763, "btnNewAct_lingchudiamonddante_showMainPanel", "灵初钻石但丁全民获得"),
        ("勇登极峰·冰灵王", 6470, "service_HonorMedalService_showMainPanel", "荣誉勋章2025签到成就可得"),
        ("卦语卜道·梵天", 5554, "service_HonorMedalService_showMainPanel", "荣誉勋章2024年签到成就获得"),
    ]
    out = []
    for name, race, send, birth in rows:
        prefix = send.split("_")[0]
        entry_type = "activity" if prefix == "btnNewAct" else ("arrow" if prefix == "arrow" else "service")
        entry_activity = send.split("_")[1] if prefix in ("btnNewAct", "arrow") else "HonorMedalService"
        out.append({
            "name": name, "dictRaceId": race, "birth": birth, "send": send,
            "acquisitionType": "direct_claim", "isDirectClaim": True,
            "entryType": entry_type, "entryActivity": entry_activity,
        })
    return out


def make_probes():
    return {
        "lingchuvictoria": {
            "r": 1, "ho": True, "hg": False, "i": 8,
            "w": [True, True, True, True, True, True, True], "t": 2, "mt": 13, "cd": 0,
        },
        "dante_black": {"r": 1, "po": [False, False], "pg": [False, False], "p1": 0, "p2": 0, "p3": 0},
        "dante_diamond": {"r": 1, "po": False, "pg": False, "gc0": 600, "t": 4, "cd": 0},
        "sssxingjiangchallenge": {"r": 1, "po": False, "pg": False, "p1": 1, "p2": 0, "p3": 0, "p4": 0, "p5": 0, "p6": 0},
        "honor_medal": {
            "r": 1, "t53": {"p": 29, "lv": 0}, "t44": {"p": 0, "lv": 0}, "s1": 31, "s3": 57,
        },
    }


def test_observed_statuses_and_replay_cli():
    mod = load_mod()
    td = tempfile.mkdtemp()
    cand_path = os.path.join(td, "claims.json")
    raw_path = os.path.join(td, "probes.json")
    owned_path = os.path.join(td, "owned.json")
    out_path = os.path.join(td, "check.json")
    write(cand_path, {"candidates": make_candidates()})
    write(raw_path, {"probes": make_probes()})
    write(owned_path, {"pets": [{"raceId": 6264, "name": "[神运]凛霜舞锋·维多利亚"}]})
    try:
        mod.assert_outside_repo(os.path.join(ROOT, "claim-check.json"))
    except ValueError:
        pass
    else:
        raise AssertionError("仓库内输出应拒绝")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(["--candidates", cand_path, "--raw-probes", raw_path,
                       "--owned", owned_path, "--out", out_path])
    assert rc == 0, buf.getvalue()
    result = json.load(open(out_path, encoding="utf-8"))
    assert result["schema"] == "aoqi-claim-check/1"
    assert result["mode"] == "replay" and result["readOnly"] is True
    summary = result["summary"]
    assert summary == {"checked": 4, "claimable": 1, "notReady": 3, "alreadyObtained": 0,
                       "unsupported": 0, "errors": 0}, summary
    assert result["evolutionSummary"] == {
        "checked": 4, "withEvoConfig": 2, "predecessorOwned": 1, "predecessorMissing": 1,
        "unknownOwnership": 0, "directOneLevelAvailable": 2, "canEvolveInheritNow": 1,
    }, result["evolutionSummary"]
    by_name = {c["name"]: c for c in result["candidates"]}
    victoria = by_name["[灵初]凛霜誓刃·维多利亚"]
    assert victoria["claimable"] is True
    assert victoria["evidence"]["hasUnlocked"] is True
    assert "开启进化" in victoria["reason"]
    assert "不是普通奖励的「领取」按钮" in victoria["reason"]
    assert "继承全部养成" in victoria["reason"]
    assert victoria["evolution"]["required"][0]["raceId"] == 6264
    assert victoria["evolution"]["required"][0]["name"] == "[神运]凛霜舞锋·维多利亚"
    assert victoria["evolution"]["required"][0]["owned"] is True
    assert victoria["evolution"]["canEvolveInheritNow"] is True
    dante = by_name["[灵初]永夜帝狱·但丁"]
    assert dante["claimable"] is False and dante["status"] == "not_ready"
    assert dante["evidence"]["diamondTokens"] == 600
    assert "差 20" in dante["reason"]
    assert dante["evolution"]["required"][0]["raceId"] == 6209
    assert dante["evolution"]["predecessorOwned"] is False
    assert by_name["勇登极峰·冰灵王"]["evidence"]["year"] == 2025
    assert by_name["卦语卜道·梵天"]["evidence"]["achievementId"] == 44
    assert "只读核验 4 只" in buf.getvalue()
    print("  ok  只读回放 4 只候选状态（1 可领取 / 3 未达标）")


def test_evaluator_edges_and_unsupported():
    mod = load_mod()
    # 点亮文字：未满、已获得、服务端未开启
    c, st, _, ev = mod.evaluate_probe("token_open", {"r": 1, "ho": False, "hg": False, "i": 3, "w": [False] * 7}, {})
    assert c is False and st == "not_ready" and ev["tokens"] == 3
    c, st, _, _ = mod.evaluate_probe("token_open", {"r": 1, "ho": True, "hg": True, "i": 8, "w": []}, {})
    assert c is False and st == "already_obtained"
    c, st, _, _ = mod.evaluate_probe("token_open", {"r": 1, "ho": False, "hg": False, "i": 8, "w": []}, {})
    assert c is False and st == "not_ready"
    # 钻石但丁：满 620 即达成开启条件
    c, st, _, _ = mod.evaluate_probe(
        "diamond_dante",
        {"__combined__": {"black": {"r": 1, "po": [False, False], "pg": [False, False], "p1": 0, "p2": 0, "p3": 0},
                          "diamond": {"r": 1, "po": False, "pg": False, "gc0": 620}}},
        {"costToken": 620},
    )
    assert c is True and st == "claimable"
    # 钻石版但丁单探针：满 620 不一定服务端已开启；po=true 才可领取
    c, st, _, ev = mod.evaluate_probe("diamond_dante_diamond", {"r": 1, "po": False, "pg": False, "gc0": 600}, {"costToken": 620})
    assert c is False and st == "not_ready" and ev["diamondTokens"] == 600
    c, st, _, _ = mod.evaluate_probe("diamond_dante_diamond", {"r": 1, "po": True, "pg": False, "gc0": 619}, {"costToken": 620})
    assert c is True and st == "claimable"
    c, st, _, _ = mod.evaluate_probe("diamond_dante_diamond", {"r": 1, "po": True, "pg": True, "gc0": 620}, {"costToken": 620})
    assert c is False and st == "already_obtained"
    # 黑金但丁：只看 po[1]/pg[1]，挑战进度仅作证据
    c, st, _, ev = mod.evaluate_probe("diamond_dante_black", {"r": 1, "po": [True, False], "pg": [False, False], "p1": 1, "p2": 0, "p3": 0}, {})
    assert c is False and st == "not_ready" and ev["challengePassed"] == 1
    c, st, _, _ = mod.evaluate_probe("diamond_dante_black", {"r": 1, "po": [True, True], "pg": [False, False], "p1": 1, "p2": 1, "p3": 1}, {})
    assert c is True and st == "claimable"
    c, st, _, _ = mod.evaluate_probe("diamond_dante_black", {"r": 1, "po": [True, True], "pg": [False, True], "p1": 1, "p2": 1, "p3": 1}, {})
    assert c is False and st == "already_obtained"
    # 星绛：6 阵全通/po=true 才可开启
    c, st, _, ev = mod.evaluate_probe("xingjiang_open", {"r": 1, "po": False, "pg": False, "p1": 1, "p2": 1, "p3": 1}, {})
    assert c is False and st == "not_ready" and ev["challengePassed"] == 3
    c, st, _, _ = mod.evaluate_probe("xingjiang_open", {"r": 1, "po": True, "pg": False}, {})
    assert c is True and st == "claimable"
    # 荣誉勋章：达成可领、已领取、服务端错误
    c, st, _, _ = mod.evaluate_probe("honor_achievement", {"r": 1, "t53": {"p": 200, "lv": 0}}, {"achievementId": 53})
    assert c is True and st == "claimable"
    c, st, _, _ = mod.evaluate_probe("honor_achievement", {"r": 1, "t53": {"p": 200, "lv": 5301}}, {"achievementId": 53})
    assert c is False and st == "already_obtained"
    c, st, _, _ = mod.evaluate_probe("token_open", {"r": 35, "msg": "busy"}, {})
    assert c is None and st == "error"
    # 已移除的过期活动入口不得猜测，统一 unsupported
    for expired in ("lingchukala", "lingchuuriel", "lingchuxi", "lingchuzhugeliang",
                    "lingchufreeredstar", "lingchualuoyisi", "perfectsuikonggainfree", "shenyunchiknight"):
        cand = {"name": "旧活动", "dictRaceId": 1, "entryType": "arrow", "entryActivity": expired,
                "send": f"arrow_{expired}", "birth": "点亮文字获得",
                "acquisitionType": "direct_claim", "isDirectClaim": True}
        res = mod.evaluate_candidate(cand, mod.resolve_candidate_spec(cand), {})
        assert res["status"] == "unsupported" and res["claimable"] is None, expired
    assert mod.resolve_candidate_spec({
        "entryActivity": "lingchukala", "send": "arrow_lingchukala", "dictRaceId": 7688, "birth": "",
    }) is None
    # 未内置入口错误不会中断整个回放；错误响应会返回非 0
    td = tempfile.mkdtemp()
    cand_path = os.path.join(td, "claims.json")
    raw_path = os.path.join(td, "probes.json")
    out_path = os.path.join(td, "check.json")
    unknown = {"name": "[灵初]未知·入口", "dictRaceId": 1, "entryType": "arrow", "entryActivity": "unknown_act",
               "send": "arrow_unknown_act", "birth": "点亮文字获得",
               "acquisitionType": "direct_claim", "isDirectClaim": True}
    cands = make_candidates()[:1] + [unknown]
    bad_probes = make_probes()
    bad_probes["lingchuvictoria"] = {"r": 2, "msg": "failed"}
    owned_path = os.path.join(td, "owned.json")
    write(cand_path, {"candidates": cands})
    write(raw_path, {"probes": bad_probes})
    write(owned_path, {"pets": []})
    with contextlib.redirect_stdout(io.StringIO()):
        rc = mod.main(["--candidates", cand_path, "--raw-probes", raw_path,
                       "--owned", owned_path, "--out", out_path])
    assert rc == 2
    res = json.load(open(out_path, encoding="utf-8"))
    assert res["summary"]["errors"] == 1 and res["summary"]["unsupported"] == 1
    print("  ok  覆盖未满/已获得/但丁满进度/成就边界/旧入口不支持/错误处理")


def test_evolution_helpers_and_unknown_ownership():
    mod = load_mod()
    cfg = mod.load_evo_config(mod.DEFAULT_EVO_CONFIG)
    assert cfg["7758"]["requiredRaces"] == [6264]
    cand = {"name": "[灵初]凛霜誓刃·维多利亚", "dictRaceId": 7758, "entryActivity": "lingchuvictoria"}
    # 没有账号缓存：不猜成未拥有，而是 unknown
    unknown = mod.build_evolution_info(cand, cfg, None)
    assert unknown["predecessorOwned"] is None
    assert unknown["required"][0]["owned"] is None
    assert unknown["directOneLevelAvailable"] is True
    assert "若已拥有前置形态" in unknown["recommendedPath"]
    # 已拥有神运前置形态：优先走进化继承全部养成
    owned = mod.build_evolution_info(cand, cfg, {6264})
    assert owned["predecessorOwned"] is True and owned["canEvolveInheritNow"] is True
    assert owned["required"][0]["inherit"] == "all"
    assert "继承全部养成" in owned["recommendedPath"]
    # 仅放入进化（evoType=2）且缺少前置形态：不能直接领取 1 级
    only_evo = mod.build_evolution_info({"dictRaceId": 3229, "entryActivity": "x"}, cfg, set())
    assert only_evo["evoType"] == 2
    assert only_evo["directOneLevelAvailable"] is False
    assert "当前无法进化" in only_evo["recommendedPath"]
    # 账号拥有缓存兼容 aoqi-owned.json 与 raw pets 的 petBuild 结构
    td = tempfile.mkdtemp()
    for payload in (
        {"pets": [{"raceId": 6264}]},
        [{"petBuild": {"raceId": 6209}}, 6264],
    ):
        path = os.path.join(td, "owned.json")
        write(path, payload)
        races = mod.load_owned_races(path)
        assert races is not None and len(races) >= 1
    assert mod.load_owned_races(os.path.join(td, "missing.json")) is None
    print("  ok  进化前置形态核验：神运全继承/非神运部分继承/仅进化/未知拥有状态")


def test_probe_plan_is_read_only():
    mod = load_mod()
    candidates = make_candidates()
    requests, planned = mod.build_probe_requests(candidates)
    keys = [r["key"] for r in requests]
    assert keys == ["lingchuvictoria", "dante_diamond", "honor_medal"], keys
    assert len(keys) == len(set(keys)) == 3
    assert len(planned) == 4
    forbidden = ("draw", "lightup", "clearCd", "buy", "claim", "gain")
    for req in requests:
        assert not any(word in req["cmd"].lower() for word in forbidden)
        if req["cmd"] == "1019_0":
            assert "ai" in req["payload"]
    # 新登记的星绛探针同样必须是只读 getInfo
    xj = {"name": "[灵初]璨境引辰·星绛", "dictRaceId": 7752, "entryType": "activity",
          "entryActivity": "sssxingjiangchallenge", "send": "btnNewAct_sssxingjiangchallenge_showMainPanel",
          "birth": "SSS级星绛挑战获得", "acquisitionType": "direct_claim", "isDirectClaim": True}
    reqs2, planned2 = mod.build_probe_requests(candidates + [xj])
    xj_req = next(r for r in reqs2 if r["key"] == "sssxingjiangchallenge")
    assert xj_req["cmd"] == "1019_0" and xj_req["payload"] == {"ai": 5945}
    assert any(p["spec"] and p["spec"]["probes"] == ["sssxingjiangchallenge"] for p in planned2)
    assert mod.resolve_candidate_spec(xj)["evaluator"] == "xingjiang_open"
    js = mod.build_probe_js(requests)
    assert "1019_0" in js and "1008_20261218_lcvictoria_0" in js and "131_1" in js
    assert "draw" not in js.lower() and "lightup" not in js.lower()
    print("  ok  探针计划去重且全部为只读 getInfo 命令")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-claim-check 测试通过（{len(tests)} 项）")
