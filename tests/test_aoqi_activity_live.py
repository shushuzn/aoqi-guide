#!/usr/bin/env python3
"""aoqi-activity-live.py 离线回归测试：实时状态分流、探测失败不伪造与仓库外输出。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-activity-live.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_activity_live_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fixture_report():
    return {
        "schema": "aoqi-activity-coverage/1",
        "possibleActiveUnwrapped": ["alpha", "beta", "gamma", "delta"],
        "entries": [
            {"key": "alpha", "desc": "入口A", "buckets": ["20261211"], "status": "archived_unwrapped"},
            {"key": "beta", "desc": "入口B", "buckets": ["allscene"], "status": "archived_unwrapped"},
            {"key": "gamma", "desc": "入口C", "buckets": ["20261204"], "status": "archived_unwrapped"},
            {"key": "delta", "desc": "入口D", "buckets": ["20261127"], "status": "archived_unwrapped"},
        ],
    }


def fixture_config():
    return {
        "20261211": [{"name": "alpha", "desc": "入口A", "entryFile": "mod/Alpha.ts"}],
        "allscene": [{"name": "beta", "desc": "入口B", "entryFile": "mod/Beta.ts"}],
        "20261204": [{"name": "gamma", "desc": "入口C", "entryFile": "mod/Gamma.ts"}],
        "20261127": [{"name": "delta", "desc": "入口D", "entryFile": "mod/Delta.ts"}],
    }


def test_classification_and_pending():
    mod = load_mod()
    report, config = fixture_report(), fixture_config()
    # 无实时来源：全部 pending，不伪造 active/inactive
    pending = mod.classify_candidates(report, config)
    assert pending["candidateCount"] == 4 and pending["pendingCount"] == 4
    assert pending["activeCount"] == 0 and pending["inactiveCount"] == 0
    # state-file：bool 与 {available}
    st = mod.normalize_live_input({"entries": {"alpha": True, "beta": {"available": False}}})
    r1 = mod.classify_candidates(report, config, live_raw=st)
    assert [x["key"] for x in r1["activeUnwrapped"]] == ["alpha"]
    assert [x["key"] for x in r1["inactiveUnwrapped"]] == ["beta"]
    assert {x["key"] for x in r1["pendingProbe"]} == {"gamma", "delta"}
    # eval-json：ActivityService 候选字段
    eval_raw = {"ok": True, "candidates": {
        "gamma": {"hasConfig": True, "blocked": False, "desc": ""},
        "delta": {"hasConfig": False, "blocked": False},
    }}
    r2 = mod.classify_candidates(report, config, live_raw=eval_raw)
    assert [x["key"] for x in r2["activeUnwrapped"]] == ["gamma"]
    assert [x["key"] for x in r2["inactiveUnwrapped"]] == ["delta"]
    assert {x["key"] for x in r2["pendingProbe"]} == {"alpha", "beta"}
    blocked = mod.classify_candidates(report, config, live_raw={
        "ok": True, "candidates": {"alpha": {"hasConfig": True, "blocked": True, "desc": "已结束"}}})
    assert blocked["inactiveCount"] == 1 and blocked["activeCount"] == 0
    # 探测失败：全部 pending 并带错误
    failed = mod.classify_candidates(report, config, live_raw={"ok": False, "error": "AQLib 未就绪"})
    assert failed["pendingCount"] == 4 and failed["probeOk"] is False
    assert failed["probeError"] == "AQLib 未就绪"
    js = mod.build_probe_js([{"key": "alpha", "entryFile": "mod/Alpha.ts"}])
    assert "hasActivityConfig" in js and "checkActivityIsBlocked" in js and "ActivityService" in js
    print("  ok  可能仍在期入口按实时状态分流为 active/inactive/pending，探测失败不伪造")


def test_cli_state_and_outside_repo():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        rp, cp, sp = os.path.join(td, "cov.json"), os.path.join(td, "cfg.json"), os.path.join(td, "state.json")
        json.dump(fixture_report(), open(rp, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(fixture_config(), open(cp, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"entries": {"alpha": True, "beta": False}}, open(sp, "w", encoding="utf-8"))
        out = os.path.join(td, "live.json")
        rc = mod.main(["--report", rp, "--config", cp, "--state-file", sp, "--out", out])
        assert rc == 0
        data = json.load(open(out, encoding="utf-8"))
        assert data["activeCount"] == 1 and data["inactiveCount"] == 1 and data["pendingCount"] == 2
        assert data["activeUnwrapped"][0]["key"] == "alpha"
        try:
            mod.main(["--report", rp, "--config", cp, "--state-file", sp,
                      "--out", os.path.join(ROOT, "live-test.json")])
            raise AssertionError("仓库内输出应被拒绝")
        except SystemExit as exc:
            assert "仓库外" in str(exc)
    print("  ok  CLI 状态文件分流、未提供实时来源保持 pending 与仓库外输出限制")


def main():
    test_classification_and_pending()
    test_cli_state_and_outside_repo()
    print("aoqi-activity-live 测试通过")


if __name__ == "__main__":
    main()
