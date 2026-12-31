#!/usr/bin/env python3
"""aoqi-diamond-task.py 日/周钻石任务与日常任务动作包装测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-diamond-task.py")
    spec = importlib.util.spec_from_file_location("aoqi_diamond_task_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def task_state(av=15, wav=2262, bi=None, wbi=None, ti=None, wti=None, wdti=None):
    return {
        "av": av, "wav": wav,
        "bi": bi if bi is not None else [False] * 5,
        "wbi": wbi if wbi is not None else [True] * 5,
        "ti": ti if ti is not None else [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0],
        "wti": wti if wti is not None else [10, 6, 13, 32, 13, 5, 90, 6, 15, 7, 10, 1, 2],
        "wdti": wdti if wdti is not None else [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0],
    }


def test_task_state_and_claim_plan():
    mod = load_mod()
    st = mod.normalize_task_state(task_state())
    assert st["dailyActive"] == 15 and st["weeklyActive"] == 2262
    assert mod.normalize_task_state(task_state() | {"r": 1, "$": "3--117"})["dailyActive"] == 15
    try:
        mod.normalize_task_state(task_state() | {"r": 1, "$": "1-1000"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert [x["index"] for x in st["claimableDaily"]] == [0]
    assert st["claimableWeekly"] == []
    assert len(st["dailyTasks"]) == 11 and len(st["weeklyTasks"]) == 13
    assert next(t for t in st["dailyTasks"] if t["id"] == 24)["finished"] is True
    assert next(t for t in st["weeklyTasks"] if t["id"] == 39)["progress"] == 2

    plan = mod.make_claim_plan(st, "both")
    assert plan["allowed"] is True and len(plan["targets"]) == 1
    assert plan["targets"][0]["cmd"] == "1008_20170623_dt_1"
    assert plan["targets"][0]["index"] == 0

    full = mod.normalize_task_state(task_state(av=150, bi=[False] * 5, wav=1300, wbi=[False] * 5))
    both = mod.make_claim_plan(full, "both")
    assert len(both["targets"]) == 10
    assert [t["index"] for t in both["targets"] if t["side"] == "weekly"] == [0, 1, 2, 3, 4]
    assert mod.make_claim_plan(st, "weekly")["allowed"] is False

    for bad in (
        {"av": "x", "wav": 0, "bi": [False] * 5, "wbi": [False] * 5, "ti": [0] * 11,
         "wti": [0] * 13, "wdti": [0] * 13},
        {"av": 0, "wav": 0, "bi": [False] * 4, "wbi": [False] * 5, "ti": [0] * 11,
         "wti": [0] * 13, "wdti": [0] * 13},
        {"av": 0, "wav": 0, "bi": [False] * 5, "wbi": [False] * 5, "ti": [0] * 10,
         "wti": [0] * 13, "wdti": [0] * 13},
        {"__timeout": True},
    ):
        try:
            mod.normalize_task_state(bad)
            raise AssertionError("应当报错: %r" % (bad,))
        except RuntimeError:
            pass
    print("  ok  日/周任务状态与活跃奖励计划")


def test_action_plans():
    mod = load_mod()
    assert mod.make_action_plan("league-sign", {"signed": False, "weekSign": 48})["allowed"] is True
    assert mod.make_action_plan("league-sign", {"signed": True, "weekSign": 48})["allowed"] is False

    rb = mod.make_action_plan("redbank", {"signed": False})
    assert rb["requests"][0]["cmd"] == "88_66_2_3"
    assert mod.make_action_plan("redbank", {"signed": True})["allowed"] is False

    sg = mod.make_action_plan("source-gate", {"remain": 1, "playTimes": 0})
    assert sg["requests"][0]["cmd"] == "2_36_8" and sg["requests"][0]["ciMode"] == "amount"
    assert mod.make_action_plan("source-gate", {"remain": 0, "playTimes": 0})["allowed"] is False

    gb = mod.make_action_plan("goldbean", {"leftTimes": 1, "weeklyCompleted": 8, "inPool": False})
    assert gb["requests"][0]["cmd"] == "1008_20190531_gbt_6"
    assert mod.make_action_plan("goldbean", {"leftTimes": 0, "weeklyCompleted": 8, "inPool": False})["allowed"] is False
    assert mod.make_action_plan("goldbean", {"leftTimes": 1, "weeklyCompleted": 8, "inPool": True})["allowed"] is False

    sw = mod.make_action_plan("starwheel", {"leftTimes": 1, "weekPlayed": 13})
    assert sw["requests"][0]["cmd"] == "1008_20220603_swa_0_1"

    ride_state = {"remainChance": 30, "usedChance": 0, "counts": {10000: 0, 10003: 37}}
    rd = mod.make_action_plan("ride", ride_state)
    assert rd["requests"][0]["payload"] == {"i": 10003}
    assert mod.make_action_plan("ride", {**ride_state, "remainChance": 0})["allowed"] is False
    assert mod.make_action_plan("ride", {**ride_state, "counts": {10003: 0}})["allowed"] is False
    assert mod.make_action_plan("ride", ride_state, material_id=10003)["allowed"] is True
    assert mod.make_action_plan("ride", ride_state, material_id=10000)["allowed"] is False

    farm_state = {"farmLevels": [4, 3, 3, 3, 1], "picked": [True, False, False, False, False],
                  "weekPickTimes": 8}
    fh = mod.make_action_plan("farm-harvest", farm_state)
    assert fh["allowed"] is True and fh["farmIndex"] == 1
    assert mod.make_action_plan("farm-harvest", {**farm_state, "picked": [True] * 5})["allowed"] is False

    for action, before, after, plan, ok in (
        ("league-sign", {"signed": False, "weekSign": 48}, {"signed": True, "weekSign": 49}, {}, True),
        ("league-sign", {"signed": False, "weekSign": 48}, {"signed": True, "weekSign": 48}, {}, False),
        ("redbank", {"signed": False}, {"signed": True}, {}, True),
        ("source-gate", {"remain": 1, "playTimes": 0}, {"remain": 0, "playTimes": 1}, {}, True),
        ("goldbean", {"leftTimes": 1, "weeklyCompleted": 8}, {"leftTimes": 0, "weeklyCompleted": 9}, {}, True),
        ("starwheel", {"leftTimes": 1, "weekPlayed": 13}, {"leftTimes": 0, "weekPlayed": 14}, {}, True),
        ("ride", {"remainChance": 30, "usedChance": 0, "counts": {10003: 37}},
         {"remainChance": 29, "usedChance": 1, "counts": {10003: 36}},
         {"preview": {"materialId": 10003}}, True),
        ("farm-harvest", {"picked": [True, False]}, {"picked": [True, True]}, {"farmIndex": 1}, True),
    ):
        errs = mod.verify_action_after(action, before, after, plan)
        assert (not errs) == ok, (action, errs)
    print("  ok  日常任务动作计划与回读校验")


def test_response_error():
    mod = load_mod()
    assert mod.response_error({"r": 1}) == (None, False)
    assert mod.response_error({"r": 0}) == (None, False)
    assert mod.response_error({}) == (None, False)
    err, amb = mod.response_error({"__timeout": True})
    assert err and amb is True
    err, amb = mod.response_error({"r": -3})
    assert "r=-3" in err and amb is False
    err, amb = mod.response_error({"$": "1-1000"})
    assert "服务端异常" in err and amb is True
    assert mod.response_error({"r": 1, "$": "3--117"}) == (None, False)

    class _NoticeClient:
        def eval(self, js):
            return {"r": 1, "$": "3--117", "x": 1}

    assert mod.read_xt(_NoticeClient(), "Ext", "cmd")["x"] == 1
    print("  ok  写回包错误分类")


class FakeClient:
    """用内存状态模拟全部日/周任务与日常活动接口。"""

    def __init__(self, **kwargs):
        self.calls = []
        self.state = {
            "task": task_state(av=15, bi=[False] * 5),
            "league": {"ihs": False, "wsc": 48, "gpis": [True, True, False, False]},
            "redbank": {"is": False, "rtp": 5},
            "pjx": {"t": 1, "cclt": 15, "wpt": 4, "nbpt": 7, "wt": 3},
            "goldbean": {"cd": 0, "ti": 1, "gl": 0, "wp": 15},
            "starwheel": {"wtp": 1, "ti": 1, "wgt": 13, "r": 1},
            "ride": {"uc": [{"i": 10000, "n": 0}, {"i": 10003, "n": 37}],
                     "seal": {"st": 0, "lst": 30, "tt": 0, "dt": 0, "sbt": 0}},
            "farm": {"rft": 16, "pt": 2, "fds": [4, 3, 3, 3, 1], "fus": [1, 0, 0, 0, 0],
                     "wp": 8, "fls": [16, 3, 8, 7, 7, 14, 7, 3, 16]},
        }

    def connect(self):
        pass

    def __enter__(self):
        return self

    def close(self):
        pass

    def eval(self, js):
        m = re.search(r"const cfg = (\{.*?\});", js)
        if not m:
            raise AssertionError("无法解析接口请求: " + js[:200])
        cfg = json.loads(m.group(1))
        cmd = cfg["cmd"]
        self.calls.append((cmd, cfg.get("payload"), cfg.get("ciMode")))
        if cmd == "1008_20170623_dt_0":
            return dict(self.state["task"])
        if cmd in ("1008_20170623_dt_1", "1008_20170623_dt_2"):
            key = "bi" if cmd.endswith("_1") else "wbi"
            thresholds = (10, 20, 30, 60, 100) if key == "bi" else (150, 300, 600, 900, 1200)
            active = self.state["task"]["av" if key == "bi" else "wav"]
            ids = [i for i, threshold in enumerate(thresholds)
                   if active >= threshold and not self.state["task"][key][i]]
            for i in ids:
                self.state["task"][key][i] = True
            return {"r": 1, "ids": ids, "m": 1}
        if cmd == "1015_1_1":
            return dict(self.state["league"])
        if cmd == "1015_1_2":
            self.state["league"]["ihs"] = True
            self.state["league"]["wsc"] += 1
            return {"r": 1, "sv": ["test"]}
        if cmd == "88_66_2_0":
            return dict(self.state["redbank"])
        if cmd == "88_66_2_3":
            self.state["redbank"]["is"] = True
            return {"r": 1}
        if cmd == "2_36_1":
            return dict(self.state["pjx"])
        if cmd == "2_36_8":
            self.state["pjx"]["t"] -= 1
            self.state["pjx"]["cclt"] += 1
            return {"r": 1, "wpt": 4, "nbpt": 7}
        if cmd == "1008_20190531_gbt_1":
            return dict(self.state["goldbean"])
        if cmd == "1008_20190531_gbt_6":
            self.state["goldbean"]["ti"] -= 1
            self.state["goldbean"]["wp"] += 1
            return {"r": 1}
        if cmd == "1008_20220603_swa_0_0":
            return dict(self.state["starwheel"])
        if cmd == "1008_20220603_swa_0_1":
            self.state["starwheel"]["ti"] -= 1
            self.state["starwheel"]["wgt"] += 1
            return {"r": 1}
        if cmd == "129_0":
            return {"uc": [dict(x) for x in self.state["ride"]["uc"]]}
        if cmd == "129_0_0":
            return dict(self.state["ride"]["seal"])
        if cmd == "129_0_1":
            mid = cfg["payload"]["i"]
            self.state["ride"]["seal"]["st"] += 1
            self.state["ride"]["seal"]["lst"] -= 1
            for item in self.state["ride"]["uc"]:
                if item["i"] == mid:
                    item["n"] -= 1
            return {"r": 1}
        if cmd == "1008_20260522_nf_0":
            return {k: v for k, v in self.state["farm"].items() if k != "fls"}
        if cmd == "1008_20260522_nf_2":
            return {"r": 1, "fls": list(self.state["farm"]["fls"])}
        if cmd == "1008_20260522_nf_3":
            self.state["farm"]["fus"][1] = 1
            return {"r": 0, "index": cfg["payload"]["fi"], "chr": 120}
        raise AssertionError("未模拟命令: " + cmd)


def write_task_contract():
    td = tempfile.mkdtemp()
    path = os.path.join(td, "task.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({
            "request": "先完成每日任务和每周任务",
            "kind": "claim",
            "targets": ["日钻石任务", "周钻石任务"],
            "entry": ["月福利中心", "日钻石任务", "周钻石任务"],
            "user_named_pages": ["月福利中心", "日钻石任务", "周钻石任务"],
        }, f, ensure_ascii=False)
    return path, td


def test_cli_apply_all_and_claim():
    mod = load_mod()
    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})
    task_path, td = write_task_contract()
    out = os.path.join(td, "all.json")
    rc = mod.main([
        "--op", "action", "--action", "all-daily", "--apply",
        "--user-said", "先完成每日任务和每周任务", "--task", task_path,
        "--out", out,
    ])
    assert rc == 0
    got = json.load(open(out, encoding="utf-8"))
    assert got["summary"]["appliedCount"] == 7 and got["summary"]["blockedCount"] == 0
    assert got["writeAttempted"] == 7 and got["writeOk"] == 7

    out2 = os.path.join(td, "claim.json")
    rc = mod.main([
        "--op", "claim-active", "--side", "daily", "--apply",
        "--user-said", "先完成每日任务和每周任务", "--task", task_path,
        "--out", out2,
    ])
    assert rc == 0
    got2 = json.load(open(out2, encoding="utf-8"))
    assert got2["ok"] is True and got2["summary"]["claimedCount"] == 1
    assert got2["stateAfter"]["claimableDaily"] == []
    print("  ok  CLI 一键完成日常动作与领取活跃奖励")


def test_claim_active_claims_all_tiers_in_one_write():
    mod = load_mod()
    mod.guard_step = lambda task_path, surface: None
    client = FakeClient()
    client.state["task"] = task_state(av=155, bi=[False] * 5)
    result = {"writes": [], "errors": [], "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0}
    got = mod.apply_claim_active(client, "unused", "先完成每日任务和每周任务", "daily", 0, 0, result)
    assert got["ok"] is True
    assert result["writeAttempted"] == 1 and result["writeOk"] == 1
    assert got["summary"]["claimedCount"] == 5
    assert [x["index"] for x in got["summary"]["claimed"]] == [0, 1, 2, 3, 4]
    assert all(client.state["task"]["bi"])
    assert got["stateAfter"]["claimableDaily"] == []
    print("  ok  活跃奖励回包 ids 一次领取全部档位")


if __name__ == "__main__":
    test_task_state_and_claim_plan()
    test_action_plans()
    test_response_error()
    test_cli_apply_all_and_claim()
    test_claim_active_claims_all_tiers_in_one_write()
    print("all ok")
