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
        "urc": {
            "schema": "aoqi-urc/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "ok": True,
            "op": "info",
            "summary": {
                "loginDay": 7,
                "claimableDays": [
                    {"day": 1, "index": 0, "kind": "fixed", "desc": "经验*500000"},
                    {"day": 2, "index": 1, "kind": "choice_pet", "desc": "SSS精灵任选"},
                ],
            },
        },
        "ltxl": {
            "schema": "aoqi-longtingxunli/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "ok": True,
            "op": "info",
            "summary": {
                "open": True, "totalScore": 1200, "claimableScoreCount": 1,
                "scoreRewards": [
                    {"serverId": 1, "threshold": 1000, "desc": "龙元*250", "eligible": True, "claimed": False},
                    {"serverId": 2, "threshold": 3000, "desc": "龙元*500", "eligible": False, "claimed": False},
                ],
            },
        },
        "lingchuwen": {
            "schema": "aoqi-lingchuwen/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "ok": True,
            "op": "info",
            "summary": {"passed": 1, "total": 15, "complete": False, "nextStage": 2,
                        "nextTeamId": 34226, "remainingWins": 3},
        },
        "ebf-info": {
            "schema": "aoqi-eternalbattlefield/1",
            "generatedAt": "2026-12-31T09:55:00+00:00",
            "stateBefore": {
                "campaigns": [{"campaignId": 24, "name": "龙魂破晓战役"}],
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
    assert ids == [
        "activity:reback-collect:claim",
        "urc:claim",
        "urc:select",
        "ltxl:claim-score",
        "vipgift:claim",
        "ebf-shop:exchange",
        "lingchuwen:fight:2",
        "ebf:fight:24:2:0",
    ], ids
    assert report["recommended"] == "activity:reback-collect:claim"
    act = next(x for x in report["nextSteps"] if x["id"] == "activity:reback-collect:claim")
    assert "聚星石*400" in act["detail"] and act["requiresUserConfirmation"] is True
    urc_claim = next(x for x in report["nextSteps"] if x["id"] == "urc:claim")
    assert "第1天" in urc_claim["detail"] and "经验*500000" in urc_claim["detail"]
    assert urc_claim["source"] == "urc"
    urc_select = next(x for x in report["nextSteps"] if x["id"] == "urc:select")
    assert "SSS精灵任选" in urc_select["detail"] and "唯一推荐" in urc_select["detail"]
    assert urc_select["action"] == "select"
    ltxl = next(x for x in report["nextSteps"] if x["id"] == "ltxl:claim-score")
    assert "1000分档" in ltxl["detail"] and ltxl["evidence"]["claimableCount"] == 1
    lw = next(x for x in report["nextSteps"] if x["id"] == "lingchuwen:fight:2")
    assert "teamId=34226" in lw["detail"] and "剩余 3 次" in lw["detail"]
    assert lw["action"] == "challenge" and lw["evidence"]["stage"] == 2
    assert report["staleSources"] == [] and report["errorSources"] == []
    assert report["warnings"] == []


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


def test_corrupt_ebf_ledger_blocks_challenge_and_surfaces_warning():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "ledger.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{bad json")
        ledger = mod.load_ledger(bad)
        assert ledger.get("warning")
        report = mod.build_report(make_docs(), ledger, NOW, 30)
        assert "ebf:fight:24:2:0" not in [x["id"] for x in report["nextSteps"]]
        blocked = [x for x in report["blocked"] if x["source"] == "ebf-info"]
        assert len(blocked) == 1
        assert "尝试记录不可用" in blocked[0]["reason"]
        assert "修复尝试记录" in blocked[0]["nextAction"]
        assert report["warnings"] and "无法读取尝试记录" in report["warnings"][0]
        # 缺少 attempts 字段或 attempts 非对象同样阻断
        for payload in ({"schema": "aoqi-ebf-attempts/1"}, {"attempts": []}):
            p = os.path.join(td, "bad-shape.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            led = mod.load_ledger(p)
            rep = mod.build_report(make_docs(), led, NOW, 30)
            assert "ebf:fight:24:2:0" not in [x["id"] for x in rep["nextSteps"]]
            assert "尝试记录格式无效" in rep["warnings"][0]
    # 不存在的记录文件视为尚未尝试，不产生告警
    missing = mod.load_ledger("/tmp/definitely-not-exists-aoqi-ledger.json")
    assert missing["attempts"] == {} and "warning" not in missing


def test_stale_and_invalid_sources_are_excluded():
    mod = load_mod()
    docs = make_docs()
    docs["activity"]["collectedAt"] = "2026-12-31T07:00:00Z"
    docs["vipgift"]["ok"] = False
    report = mod.build_report(docs, {"attempts": {}}, NOW, 30)
    ids = [x["id"] for x in report["nextSteps"]]
    assert "activity:reback-collect:claim" not in ids
    assert "vipgift:claim" not in ids
    assert "activity" in report["staleSources"] and "vipgift" in report["errorSources"]
    assert report["recommended"] == "urc:claim"
    docs2 = make_docs()
    docs2["daily"] = {"schema": "wrong/1", "ok": True}
    report2 = mod.build_report(docs2, {"attempts": {}}, NOW, 30)
    assert "daily" in report2["staleSources"]
    # ok 字段不是 bool true（如字符串 "false" / null）也必须按错误来源剔除
    for bad_ok in ("false", None, 1):
        docs3 = make_docs()
        docs3["urc"]["ok"] = bad_ok
        report3 = mod.build_report(docs3, {"attempts": {}}, NOW, 30)
        assert "urc:claim" not in [x["id"] for x in report3["nextSteps"]]
        assert "urc" in report3["errorSources"]
    docs4 = make_docs()
    docs4["ltxl"]["ok"] = "true"
    report4 = mod.build_report(docs4, {"attempts": {}}, NOW, 30)
    assert "ltxl" in report4["errorSources"]


def test_freshness_rejects_nan_and_nonpositive_window():
    mod = load_mod()
    for bad in (float("nan"), float("inf"), 0, -1, True):
        try:
            mod.build_report(make_docs(), {"attempts": {}}, NOW, bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应拒绝 max_age_minutes={bad!r}")
    docs = make_docs()
    docs["urc"]["generatedAt"] = "2026-12-31T10:06:00Z"
    report = mod.build_report(docs, {"attempts": {}}, NOW, 30)
    assert "urc" in report["staleSources"]
    assert "urc:claim" not in [x["id"] for x in report["nextSteps"]]


def test_missing_and_empty_sources_no_action():
    mod = load_mod()
    report = mod.build_report({}, {"attempts": {}}, NOW, 30)
    assert report["nextSteps"] == [] and report["recommended"] is None
    docs = make_docs()
    docs["activity"]["activities"]["reback-collect"]["claimable"] = 0
    docs["vipgift"]["summary"]["weekly"]["canClaim"] = False
    docs["urc"]["summary"]["claimableDays"] = []
    docs["ltxl"]["summary"]["claimableScoreCount"] = 0
    docs["ltxl"]["summary"]["scoreRewards"] = []
    docs["lingchuwen"]["summary"]["complete"] = True
    docs["ebf-shop"]["snapshot"]["available"] = []
    report2 = mod.build_report(docs, {"attempts": {}}, NOW, 30)
    ids = [x["id"] for x in report2["nextSteps"]]
    assert ids == ["ebf:fight:24:2:0"], ids
    # 无剩余次数、无下一阵、龙庭未开放均不出建议；无分数奖励细节时退回 claimableScoreCount
    docs3 = make_docs()
    docs3["urc"]["summary"]["claimableDays"] = []
    docs3["ltxl"]["summary"]["scoreRewards"] = []
    docs3["lingchuwen"]["summary"]["remainingWins"] = 0
    rep3 = mod.build_report(docs3, {"attempts": {}}, NOW, 30)
    assert "lingchuwen:fight:2" not in [x["id"] for x in rep3["nextSteps"]]
    ltxl = next(x for x in rep3["nextSteps"] if x["id"] == "ltxl:claim-score")
    assert ltxl["detail"] == "可领 1 档积分奖励"
    docs4 = make_docs()
    docs4["ltxl"]["summary"]["open"] = False
    assert "ltxl:claim-score" not in [x["id"] for x in mod.build_report(docs4, {"attempts": {}}, NOW, 30)["nextSteps"]]
    docs5 = make_docs()
    docs5["lingchuwen"]["summary"]["nextStage"] = 16
    assert not any(x["id"].startswith("lingchuwen:") for x in mod.build_report(docs5, {"attempts": {}}, NOW, 30)["nextSteps"])


def test_ebf_campaign_match_and_malformed_nested_data():
    mod = load_mod()
    docs = make_docs()
    docs["ebf-info"]["stateBefore"]["campaigns"] = [
        {"campaignId": 1, "name": "旧战役"},
        {"campaignId": 24, "name": "龙魂破晓战役"},
    ]
    report = mod.build_report(docs, {"attempts": {}}, NOW, 30)
    fight = next(x for x in report["nextSteps"] if x["id"] == "ebf:fight:24:2:0")
    assert "龙魂破晓战役" in fight["title"] and "旧战役" not in fight["title"]
    # 多战役但无匹配：标题不误用其它战役名称
    docs["ebf-info"]["stateBefore"]["campaigns"] = [{"campaignId": 1, "name": "旧战役"}]
    fight2 = next(x for x in mod.build_report(docs, {"attempts": {}}, NOW, 30)["nextSteps"]
                  if x["id"] == "ebf:fight:24:2:0")
    assert "旧战役" not in fight2["title"]
    # 嵌套字段畸形不得抛异常或产生猜测性建议
    docs_bad = make_docs()
    docs_bad["ebf-info"]["stateBefore"]["nextFight"] = {"campaign": "x", "bigLevel": 2, "subLevel": 0}
    docs_bad["daily"]["summary"]["sign"] = {"claimableFixed": {"bad": 1}, "needsSelect": {"bad": 1}}
    docs_bad["daily"]["summary"]["daily"] = {"dayPrizes": "bad", "weekPrizes": {"a": 1}}
    docs_bad["urc"]["summary"]["claimableDays"] = "bad"
    docs_bad["ltxl"]["summary"]["scoreRewards"] = "bad"
    docs_bad["ebf-shop"]["snapshot"]["available"] = ["bad", None]
    docs_bad["activity"]["activities"]["reback-collect"] = {"ok": True, "claimable": -5, "claimableFixed": True}
    rep = mod.build_report(docs_bad, {"attempts": {}}, NOW, 30)
    ids = [x["id"] for x in rep["nextSteps"]]
    assert "daily:claim" not in ids and "daily:select" not in ids
    assert "urc:claim" not in ids and "urc:select" not in ids
    ltxl_bad = next(x for x in rep["nextSteps"] if x["id"] == "ltxl:claim-score")
    assert ltxl_bad["detail"] == "可领 1 档积分奖励"
    assert "ebf-shop:exchange" not in ids and "ebf:fight:24:2:0" not in ids
    assert "activity:reback-collect:claim" not in ids
    # ltxl 明细缺失时 claimableScoreCount 非整数也按 0 忽略
    docs_bad2 = make_docs()
    docs_bad2["ltxl"]["summary"]["scoreRewards"] = []
    docs_bad2["ltxl"]["summary"]["claimableScoreCount"] = "1"
    assert "ltxl:claim-score" not in [x["id"] for x in mod.build_report(docs_bad2, {"attempts": {}}, NOW, 30)["nextSteps"]]


def _write_docs(td, docs):
    paths = {}
    for name in ("activity", "daily", "vipgift", "urc", "ltxl", "lingchuwen", "ebf-info", "ebf-shop"):
        p = os.path.join(td, name.replace("-", "_") + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(docs[name], f, ensure_ascii=False)
        paths[name] = p
    return paths


def test_cli_writes_outside_report():
    with tempfile.TemporaryDirectory() as td:
        docs = make_docs()
        paths = _write_docs(td, docs)
        out = os.path.join(td, "next.json")
        r = subprocess.run([sys.executable, SCRIPT,
                            "--activity", paths["activity"],
                            "--daily", paths["daily"],
                            "--vipgift", paths["vipgift"],
                            "--urc", paths["urc"],
                            "--ltxl", paths["ltxl"],
                            "--lingchuwen", paths["lingchuwen"],
                            "--ebf-info", paths["ebf-info"],
                            "--ebf-shop", paths["ebf-shop"],
                            "--ebf-attempt-ledger", os.path.join(td, "ledger.json"),
                            "--max-age-minutes", "30",
                            "--now", NOW.isoformat(),
                            "--out", out], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, (r.stdout, r.stderr)
        assert "下一步建议：" in r.stdout and "领取回归收集奖励" in r.stdout
        assert "活跃福利有签到自选奖励待确认" in r.stdout
        assert "挑战全民挑战·温第2阵" in r.stdout
        data = json.load(open(out, encoding="utf-8"))
        assert data["schema"] == "aoqi-next-step/1"
        assert data["recommended"] == "activity:reback-collect:claim"
        assert data["missingSources"] == [] and data["warnings"] == []


def test_cli_rejects_bad_window_and_warns_on_bad_ledger():
    with tempfile.TemporaryDirectory() as td:
        docs = make_docs()
        paths = _write_docs(td, docs)
        out = os.path.join(td, "next.json")
        for bad in ("nan", "inf", "0", "-5"):
            r = subprocess.run([sys.executable, SCRIPT,
                                "--daily", paths["daily"], "--max-age-minutes", bad,
                                "--now", NOW.isoformat(), "--out", out],
                               capture_output=True, text=True, timeout=30)
            assert r.returncode == 2, (bad, r.stdout, r.stderr)
            assert "--max-age-minutes 必须为有限正数" in r.stderr
            assert not os.path.exists(out), bad
        bad_ledger = os.path.join(td, "ledger.json")
        with open(bad_ledger, "w", encoding="utf-8") as f:
            f.write("not-json")
        r = subprocess.run([sys.executable, SCRIPT,
                            "--activity", paths["activity"],
                            "--urc", paths["urc"],
                            "--ebf-info", paths["ebf-info"],
                            "--ebf-attempt-ledger", bad_ledger,
                            "--max-age-minutes", "30",
                            "--now", NOW.isoformat(),
                            "--out", out], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, (r.stdout, r.stderr)
        assert "警告：" in r.stderr and "无法读取尝试记录" in r.stderr
        assert "已阻断：挑战永恒战场" in r.stderr
        data = json.load(open(out, encoding="utf-8"))
        assert any(x["source"] == "ebf-info" for x in data["blocked"])
        assert "ebf:fight:24:2:0" not in [x["id"] for x in data["nextSteps"]]
        assert data["warnings"]


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-next-step 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
