#!/usr/bin/env python3
"""aoqi-claim-check.py 只读领取状态核验回归测试。"""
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
        ("[灵初]万圣奇境·卡拉", 7688, "arrow_lingchukala", "灵初卡拉全民得"),
        ("[灵初]寂暗神终·尤列尔", 6718, "arrow_lingchuuriel", "点亮文字得灵初尤列尔"),
        ("[灵初]辉金龙皇·阿瑞斯", 7397, "btnNewAct_lingchufreeredstar_showMainPanel", "灵初黄金阿瑞斯活动签到获得"),
        ("[灵初]堕王残冕·阿洛伊斯", 6618, "arrow_lingchualuoyisi", "全民活跃得灵初阿洛伊斯"),
        ("[灵初]圣翎启世·夕", 7410, "btnNewAct_lingchuxi_showMainPanel", "点亮文字得灵初夕获得"),
        ("[灵初]凛霜誓刃·维多利亚", 7758, "arrow_lingchuvictoria", "点亮文字得维多利亚获得"),
        ("[灵初]湮星天翼·碎空", 7683, "arrow_perfectsuikonggainfree", "灵初碎空全民得"),
        ("[灵初]谋定千算·诸葛亮", 7363, "arrow_lingchuzhugeliang", "点亮文字得灵初诸葛亮"),
        ("[灵初]永夜帝狱·但丁", 7763, "btnNewAct_lingchublackdante_showMainPanel", "灵初钻石但丁全民获得"),
        ("勇登极峰·冰灵王", 6470, "service_HonorMedalService_showMainPanel", "荣誉勋章2025签到成就可得"),
        ("[神运]熔骨赤骑士·薇科诺", 6457, "arrow_shenyunchiknight", "集齐拼图获得神运赤骑士"),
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
    token_open = lambda ho=True, hg=False, i=8, w=None: {  # noqa: E731
        "r": 1, "ho": ho, "hg": hg, "i": i, "w": w or [False] * 7, "t": 2, "mt": 13, "cd": 0,
    }
    return {
        "lingchukala": token_open(),
        "lingchuuriel": token_open(w=[False, False, True, False, False, False, False]),
        "lingchufreeredstar": {
            "r": 1, "po": False, "pg": False, "c": 3, "wk": 3,
            "b": [False, False, False, False, False, False],
        },
        "lingchualuoyisi": {"r": 1, "po": False, "pg": False, "p": [0] * 9, "t0": 1, "t1": 1, "t2": 1, "t3": 0},
        "lingchuxi": token_open(w=[False, False, False, True, False, True, True]),
        "lingchuvictoria": token_open(),
        "perfectsuikonggainfree": {"r": 1, "po": False, "pg": False, "bt": 0, "b0": 0, "b1": 0, "b2": 0},
        "lingchuzhugeliang": token_open(w=[True, False, False, False, False, False, False]),
        "dante_black": {"r": 1, "po": [False, False], "pg": [False, False], "p1": 0, "p2": 0, "p3": 0},
        "dante_diamond": {"r": 1, "po": False, "pg": False, "gc0": 600, "t": 4, "cd": 0},
        "wujinqskinfreeget": {"r": 1, "po": False, "pg": False, "p": [0] * 9, "t0": 0},
        "honor_medal": {"r": 1, "t53": {"p": 29, "lv": 0}, "t44": {"p": 0, "lv": 0}, "s1": 31, "s3": 57},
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
    write(owned_path, {"pets": [{"raceId": 4368, "name": "[星迹]终神无暗·尤列尔"}]})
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
    assert rc == 0
    result = json.load(open(out_path, encoding="utf-8"))
    assert result["schema"] == "aoqi-claim-check/1"
    assert result["mode"] == "replay" and result["readOnly"] is True
    summary = result["summary"]
    assert summary == {"checked": 12, "claimable": 5, "notReady": 7, "alreadyObtained": 0,
                       "unsupported": 0, "errors": 0}, summary
    assert result["evolutionSummary"] == {
        "checked": 12, "withEvoConfig": 10, "predecessorOwned": 1, "predecessorMissing": 9,
        "unknownOwnership": 0, "directOneLevelAvailable": 10, "canEvolveInheritNow": 1,
    }, result["evolutionSummary"]
    by_name = {c["name"]: c for c in result["candidates"]}
    kala = by_name["[灵初]万圣奇境·卡拉"]
    assert kala["claimable"] is True
    assert kala["evidence"]["hasUnlocked"] is True
    assert "开启进化" in kala["reason"]
    assert "不是普通奖励的「领取」按钮" in kala["reason"]
    assert "直接领取1只1级" in kala["reason"] and "未拥有前置形态" in kala["reason"]
    assert kala["evolution"]["required"][0]["raceId"] == 5886
    assert kala["evolution"]["required"][0]["name"] == "[神运]万圣绮夜·卡拉"
    assert kala["evolution"]["required"][0]["owned"] is False
    assert kala["evolution"]["canEvolveInheritNow"] is False
    assert kala["evolution"]["directOneLevelAvailable"] is True
    uriel = by_name["[灵初]寂暗神终·尤列尔"]
    assert uriel["evolution"]["predecessorOwned"] is True
    assert uriel["evolution"]["canEvolveInheritNow"] is True
    assert uriel["evolution"]["required"][0]["inherit"] == "partial"
    assert "放入 [星迹]终神无暗·尤列尔 进化（仅继承部分养成）" in uriel["evolution"]["recommendedPath"]
    assert "也可直接领取1只1级" in uriel["evolution"]["recommendedPath"]
    zhuge = by_name["[灵初]谋定千算·诸葛亮"]
    assert zhuge["evolution"]["targetRace"] == 6575
    assert zhuge["evolution"]["required"][0]["name"] == "[神运]谋定千古·诸葛亮"
    assert zhuge["evolution"]["predecessorOwned"] is False
    assert by_name["[灵初]辉金龙皇·阿瑞斯"]["claimable"] is False
    assert by_name["[灵初]辉金龙皇·阿瑞斯"]["evidence"]["materialRewardsClaimable"] == 3
    assert "精灵为第 6 档奖励" in by_name["[灵初]辉金龙皇·阿瑞斯"]["reason"]
    assert by_name["[灵初]永夜帝狱·但丁"]["evidence"]["diamondTokens"] == 600
    assert "差 20" in by_name["[灵初]永夜帝狱·但丁"]["reason"]
    assert by_name["勇登极峰·冰灵王"]["evidence"]["year"] == 2025
    assert by_name["卦语卜道·梵天"]["evidence"]["achievementId"] == 44
    assert "只读核验 12 只" in buf.getvalue()
    print("  ok  只读回放 12 只候选状态（5 可领取 / 7 未达标）")


def test_evaluator_edges_and_unsupported():
    mod = load_mod()
    # 点亮文字：未满、已获得、服务端未开启
    c, st, _, ev = mod.evaluate_probe("token_open", {"r": 1, "ho": False, "hg": False, "i": 3, "w": [False] * 7}, {})
    assert c is False and st == "not_ready" and ev["tokens"] == 3
    c, st, _, _ = mod.evaluate_probe("token_open", {"r": 1, "ho": True, "hg": True, "i": 8, "w": []}, {})
    assert c is False and st == "already_obtained"
    c, st, _, _ = mod.evaluate_probe("token_open", {"r": 1, "ho": False, "hg": False, "i": 8, "w": []}, {})
    assert c is False and st == "not_ready"
    # 拼图：集齐才待领取；po=true 只是开启进化资格，不能当成可直接领取
    c, st, _, ev = mod.evaluate_probe("fragments", {"r": 1, "po": False, "pg": False, "p": [1] * 9}, {"total": 9})
    assert c is True and st == "claimable" and ev["collected"] == 9
    c, st, reason, ev = mod.evaluate_probe("fragments", {"r": 1, "po": True, "pg": False, "p": [0] * 9}, {"total": 9})
    assert c is False and st == "not_ready" and ev["collected"] == 0 and ev["opened"] is True
    assert "已开启进化资格" in reason and "不等同于可直接领取" in reason
    c, st, _, _ = mod.evaluate_probe("fragments", {"r": 1, "po": True, "pg": False, "p": [1] * 8 + [0]}, {"total": 9})
    assert c is False and st == "not_ready"
    c, st, _, _ = mod.evaluate_probe("fragments", {"r": 1, "po": True, "pg": True, "p": [1] * 9}, {"total": 9})
    assert c is False and st == "already_obtained"
    # 钻石但丁：满 620 即达成开启条件
    c, st, _, _ = mod.evaluate_probe(
        "diamond_dante",
        {"__combined__": {"black": {"r": 1, "po": [False, False], "pg": [False, False], "p1": 0, "p2": 0, "p3": 0},
                          "diamond": {"r": 1, "po": False, "pg": False, "gc0": 620}}},
        {"costToken": 620},
    )
    assert c is True and st == "claimable"
    # 荣誉勋章：达成可领、已领取、服务端错误
    c, st, _, _ = mod.evaluate_probe("honor_achievement", {"r": 1, "t53": {"p": 200, "lv": 0}}, {"achievementId": 53})
    assert c is True and st == "claimable"
    c, st, _, _ = mod.evaluate_probe("honor_achievement", {"r": 1, "t53": {"p": 200, "lv": 5301}}, {"achievementId": 53})
    assert c is False and st == "already_obtained"
    c, st, _, _ = mod.evaluate_probe("token_open", {"r": 35, "msg": "busy"}, {})
    assert c is None and st == "error"
    # 未内置入口不得猜测
    cand = {"name": "[灵初]未知·入口", "dictRaceId": 1, "entryType": "arrow", "entryActivity": "unknown_act",
            "send": "arrow_unknown_act", "birth": "点亮文字获得",
            "acquisitionType": "direct_claim", "isDirectClaim": True}
    res = mod.evaluate_candidate(cand, None, {})
    assert res["status"] == "unsupported" and res["claimable"] is None
    # 未内置入口错误不会中断整个回放；错误响应会返回非 0
    td = tempfile.mkdtemp()
    cand_path = os.path.join(td, "claims.json")
    raw_path = os.path.join(td, "probes.json")
    out_path = os.path.join(td, "check.json")
    cands = make_candidates()[:1] + [cand]
    bad_probes = make_probes()
    bad_probes["lingchukala"] = {"r": 2, "msg": "failed"}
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
    print("  ok  覆盖未满/已获得/拼图集齐/但丁满进度/成就边界/错误与未知入口")


def test_evolution_helpers_and_unknown_ownership():
    mod = load_mod()
    cfg = mod.load_evo_config(mod.DEFAULT_EVO_CONFIG)
    assert cfg["7688"]["requiredRaces"] == [5886]
    assert cfg["6575"]["requiredNames"] == ["[神运]谋定千古·诸葛亮"]
    cand = {"name": "[灵初]万圣奇境·卡拉", "dictRaceId": 7688, "entryActivity": "lingchukala"}
    # 没有账号缓存：不猜成未拥有，而是 unknown
    unknown = mod.build_evolution_info(cand, cfg, None)
    assert unknown["predecessorOwned"] is None
    assert unknown["required"][0]["owned"] is None
    assert unknown["directOneLevelAvailable"] is True
    assert "若已拥有前置形态" in unknown["recommendedPath"]
    # 已拥有神运前置形态：优先走进化继承全部养成
    owned = mod.build_evolution_info(cand, cfg, {5886})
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
        {"pets": [{"raceId": 5886}]},
        [{"petBuild": {"raceId": 4368}}, 5807],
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
    assert len(keys) == len(set(keys)) == 12
    assert len(planned) == 12
    forbidden = ("draw", "lightup", "clearCd", "buy", "claim", "gain")
    for req in requests:
        assert not any(word in req["cmd"].lower() for word in forbidden)
        if req["key"].startswith("dante_") is False and req["cmd"] == "1019_0":
            assert "ai" in req["payload"]
    js = mod.build_probe_js(requests)
    assert "1019_0" in js and "1008_20261106_lckl_0" in js and "131_1" in js
    assert "draw" not in js.lower() and "lightup" not in js.lower()
    # 构建的 JS 只包含 getInfo 状态命令
    print("  ok  探针计划去重且全部为只读 getInfo 命令")




def test_claim_check_input_loaders_strict():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        for loader, needle in ((mod.load_direct_claim_candidates, "候选文件读取失败"),
                               (mod.load_owned_races, "拥有精灵缓存读取失败"),
                               (mod.load_evo_config, "进化配置读取失败")):
            try:
                loader(bad)
                raise AssertionError(f"损坏配置应带路径报错：{loader.__name__}")
            except ValueError as exc:
                assert needle in str(exc) and bad in str(exc), (loader.__name__, str(exc))
        cand_path = os.path.join(td, "cand.json")
        write(cand_path, {"candidates": [{"name": "甲", "isDirectClaim": True}, "bad"]})
        try:
            mod.load_direct_claim_candidates(cand_path)
            raise AssertionError("候选文件非对象条目应报错")
        except ValueError as exc:
            assert "非对象条目" in str(exc) and cand_path in str(exc)
        evo_path = os.path.join(td, "evo.json")
        for raw, needle in (({"entries": {"1": "bad"}}, "必须是对象"),
                            ({"entries": {"1": {"requiredRaces": [0]}}}, "requiredRaces 非法"),
                            ({"entries": {"1": {"requiredNames": "bad"}}}, "requiredNames")):
            write(evo_path, raw)
            try:
                mod.load_evo_config(evo_path)
                raise AssertionError(f"畸形进化配置应报错：{raw}")
            except ValueError as exc:
                assert needle in str(exc), (needle, str(exc))
        owned_path = os.path.join(td, "owned.json")
        for raw, needle in (({"pets": "bad"}, "缺少 pets/items/value 列表"),
                            ({"pets": ["bad"]}, "存在非法 raceId"),
                            ({"pets": [{"raceId": "bad"}]}, "存在非法 raceId")):
            write(owned_path, raw)
            try:
                mod.load_owned_races(owned_path)
                raise AssertionError(f"畸形拥有缓存应报错：{raw}")
            except ValueError as exc:
                assert needle in str(exc), (needle, str(exc))
    print("  ok  领取核验：候选/进化配置/拥有缓存损坏与畸形条目带路径报错")


def main():
    test_observed_statuses_and_replay_cli()
    test_evaluator_edges_and_unsupported()
    test_evolution_helpers_and_unknown_ownership()
    test_probe_plan_is_read_only()
    test_claim_check_input_loaders_strict()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
