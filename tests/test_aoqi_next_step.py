#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-next-step.py 离线回归：新鲜度门禁、来源聚合、失败关卡阻断与 CLI。"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-next-step.py")
NOW = dt.datetime(2026, 12, 31, 10, 0, tzinfo=dt.timezone.utc)


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_next_step_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_docs():
    return {
        "activity": {
            "schema": "aoqi-activity/1",
            "collectedAt": "2026-12-31T09:50:00Z",
            "ok": True,
            "activities": {
                "reback-collect": {"ok": True, "claimable": 1, "items": ["聚星石*400"]},
                "reback-login": {"ok": True, "claimableFixed": 0, "needsSelect": []},
            },
        },
        "daily": {
            "schema": "aoqi-daily/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "ok": True,
            "summary": {
                "sign": {"claimableFixed": [], "needsSelect": []},
                "daily": {"dayPrizes": [{"claimable": False}], "weekPrizes": []},
            },
        },
        "vipgift": {
            "schema": "aoqi-vipgift/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "ok": True,
            "summary": {"vipLevel": 6, "weekly": {"canClaim": True}, "monthly": {"canClaim": False}},
        },
        "ebf-info": {
            "schema": "aoqi-eternalbattlefield/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "ok": True,
            "stateBefore": {
                "campaigns": [{"name": "龙魂破晓战役"}],
                "nextFight": {"campaign": 24, "bigLevel": 2, "subLevel": 0,
                              "bossHp": 200000000, "buffIds": [45, 46, 52]},
            },
        },
        "ebf-shop": {
            "schema": "aoqi-eternalbattlefield-shop/1",
            "collectedAt": "2026-12-31T09:55:00Z",
            "ok": True,
            "snapshot": {"available": [{"name": "SS通灵师任选", "cost": 600}]},
        },
    }


def test_report_aggregation_and_order():
    mod = load_mod()
    report = mod.build_report(make_docs(), {"attempts": {}}, NOW, 30)
    ids = [x["id"] for x in report["nextSteps"]]
    assert ids[0] == "activity:reback-collect:claim"
    assert report["recommended"] == ids[0]
    assert "vipgift:claim" in ids and "ebf-shop:exchange" in ids
    assert "ebf:fight:24:2:0" in ids
    assert ids.index("vipgift:claim") < ids.index("ebf-shop:exchange") < ids.index("ebf:fight:24:2:0")
    act = next(x for x in report["nextSteps"] if x["id"] == "activity:reback-collect:claim")
    assert "聚星石*400" in act["detail"] and act["requiresUserConfirmation"] is True
    assert report["staleSources"] == [] and report["errorSources"] == []


def test_failed_ebf_stage_is_blocked_not_recommended():
    mod = load_mod()
    ledger = {"attempts": {"24:2:0": {"lastResult": "failed", "bossHp": 200000000,
                                      "damage": 15260274, "damagePct": 7.63, "damageGap": 184739726}}}
    report = mod.build_report(make_docs(), ledger, NOW, 30)
    ids = [x["id"] for x in report["nextSteps"]]
    assert "ebf:fight:24:2:0" not in ids
    blocked = report["blocked"]
    assert len(blocked) == 1 and blocked[0]["id"] == "ebf:blocked:24:2:0"
    assert blocked[0]["evidence"]["damagePct"] == 7.63
    assert "--allow-retry" in blocked[0]["nextAction"]


def test_stale_and_invalid_sources_are_excluded():
    mod = load_mod()
    docs = make_docs()
    docs["activity"]["collectedAt"] = "2026-12-31T07:00:00Z"
    docs["vipgift"]["ok"] = False
    report = mod.build_report(docs, {"attempts": {}}, NOW, 30)
    ids = [x["id"] for x in report["nextSteps"]]
    assert "activity:reback-collect:claim" not in ids
    assert "activity:reback-collect:claim" not in report["recommended"]
    assert "vipgift:claim" not in ids
    assert "activity" in report["staleSources"] and "vipgift" in report["errorSources"]
    assert "ebf-shop:exchange" in ids
    assert report["recommended"] == "ebf-shop:exchange"
    docs2 = make_docs()
    docs2["daily"] = {"schema": "wrong/1", "ok": True}
    report2 = mod.build_report(docs2, {"attempts": {}}, NOW, 30)
    assert "daily" in report2["staleSources"]


def test_missing_and_empty_sources_no_action():
    mod = load_mod()
    report = mod.build_report({}, {"attempts": {}}, NOW, 30)
    assert report["nextSteps"] == [] and report["recommended"] is None
    docs = make_docs()
    docs["activity"]["activities"]["reback-collect"]["claimable"] = 0
    docs["vipgift"]["summary"]["weekly"]["canClaim"] = False
    docs["ebf-shop"]["snapshot"]["available"] = []
    report2 = mod.build_report(docs, {"attempts": {}}, NOW, 30)
    ids = [x["id"] for x in report2["nextSteps"]]
    assert "activity:reback-collect:claim" not in ids
    assert "vipgift:claim" not in ids and "ebf-shop:exchange" not in ids
    assert "ebf:fight:24:2:0" in ids


def test_cli_writes_outside_report():
    with tempfile.TemporaryDirectory() as td:
        paths = {}
        docs = make_docs()
        for name in ("activity", "daily", "vipgift", "ebf-info", "ebf-shop"):
            p = os.path.join(td, name.replace("-", "_") + ".json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(docs[name], f, ensure_ascii=False)
            paths[name] = p
        out = os.path.join(td, "next.json")
        r = subprocess.run([sys.executable, SCRIPT,
                            "--activity", paths["activity"],
                            "--daily", paths["daily"],
                            "--vipgift", paths["vipgift"],
                            "--ebf-info", paths["ebf-info"],
                            "--ebf-shop", paths["ebf-shop"],
                            "--ebf-attempt-ledger", os.path.join(td, "ledger.json"),
                            "--max-age-minutes", "30",
                            "--now", NOW.isoformat(),
                            "--out", out], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, (r.stdout, r.stderr)
        assert "下一步建议：" in r.stdout and "领取回归收集奖励" in r.stdout
        data = json.load(open(out, encoding="utf-8"))
        assert data["schema"] == "aoqi-next-step/1"
        assert data["recommended"] == "activity:reback-collect:claim"


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-next-step 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
