#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-next-step.py 离线回归：新鲜度门禁、来源聚合、内层校验、失败阻断与 CLI。"""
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


def make_ledger(attempts=None, **extra):
    ledger = {"schema": "aoqi-ebf-attempts/1", "attempts": attempts or {}}
    ledger.update(extra)
    return ledger


def make_docs():
    return {
        "activity": {
            "schema": "aoqi-activity/1",
            "collectedAt": "2026-12-31T09:50:00Z",
            "ok": True,
            "activities": {
                # 真实只读快照的 claimable 是数组（索引列表），不是数字
                "reback-collect": {"ok": True, "claimable": [4],
                                   "items": [{"index": 4, "desc": "聚星石*400"}]},
                "reback-login": {"ok": True, "claimable": [], "needsSelect": []},
                "qjfk": {"ok": False, "claimable": [], "needsSelect": []},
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
    report = mod.build_report(make_docs(), make_ledger(), NOW, 30)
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
    assert act["detail"] == "可领 1 项：聚星石*400"
    assert act["requiresUserConfirmation"] is True
    assert act["suggestedCommand"].startswith("python3 scripts/aoqi-activity.py --activities reback-collect")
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
    for step in report["nextSteps"]:
        assert step["suggestedCommand"].startswith("python3 scripts/")
        assert "--apply" not in step["suggestedCommand"]


def test_activity_summary_shape_and_list_claimable():
    mod = load_mod()
    docs = make_docs()
    # 兼容 summarize() 的标量形式与真实快照的数组形式
    docs["activity"]["activities"]["reback-login"] = {
        "ok": True, "claimableFixed": 2, "needsSelect": [{"index": 0, "desc": "通灵师任选"}],
    }
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    login = next(x for x in report["nextSteps"] if x["id"] == "activity:reback-login:claim")
    assert login["detail"] == "可领 2 项"
    assert login["evidence"]["claimable"] == 2
    sel = next(x for x in report["nextSteps"] if x["id"] == "activity:reback-login:select")
    assert sel["evidence"]["needsSelectCount"] == 1
    # ok=false 或 available=false 的 r=-26 活动不产出任何建议
    assert not any("qjfk" in x["id"] for x in report["nextSteps"])
    docs2 = make_docs()
    docs2["activity"]["activities"]["qjfk"] = {
        "ok": True, "available": False, "claimable": [1],
        "unavailable": {"code": -26, "reason": "活动已结束或尚未开放"},
    }
    rep2 = mod.build_report(docs2, make_ledger(), NOW, 30)
    assert not any("qjfk" in x["id"] for x in rep2["nextSteps"])
    assert "activity" not in rep2["errorSources"]
    docs2["activity"]["activities"]["qjfk"]["available"] = "false"
    rep3 = mod.build_report(docs2, make_ledger(), NOW, 30)
    assert "activity" in rep3["errorSources"]


def test_failed_ebf_stage_is_blocked_not_recommended():
    mod = load_mod()
    ledger = make_ledger({"24:2:0": {"lastResult": "failed", "bossHp": 200000000,
                                      "damage": 15260274, "damagePct": 7.63, "damageGap": 184739726}})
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
        # 缺少 attempts 字段、attempts 非对象、缺少 schema 或条目畸形同样阻断
        payloads = [
            {"schema": "aoqi-ebf-attempts/1"},
            {"attempts": []},
            {"attempts": {}},
            {"schema": "aoqi-ebf-attempts/1", "attempts": {"24:2:0": "failed"}},
            {"schema": "aoqi-ebf-attempts/1",
             "attempts": {"24:2:0": {"lastResult": "unknown"}}},
            {"schema": "aoqi-ebf-attempts/1", "attempts": {"bad-key": {"lastResult": "failed"}}},
        ]
        for idx, payload in enumerate(payloads):
            p = os.path.join(td, f"bad-shape-{idx}.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            led = mod.load_ledger(p)
            rep = mod.build_report(make_docs(), led, NOW, 30)
            assert "ebf:fight:24:2:0" not in [x["id"] for x in rep["nextSteps"]], payload
            assert "尝试记录格式无效" in rep["warnings"][0], payload
            # 直接传入未归一化的畸形 ledger 也必须阻断并告警
            direct = mod.build_report(make_docs(), payload, NOW, 30)
            assert "ebf:fight:24:2:0" not in [x["id"] for x in direct["nextSteps"]], payload
            assert direct["warnings"] and "尝试记录" in direct["warnings"][0], payload
    # 不存在的记录文件视为尚未尝试，不产生告警
    missing = mod.load_ledger("/tmp/definitely-not-exists-aoqi-ledger.json")
    assert missing["attempts"] == {} and "warning" not in missing


def test_stale_and_invalid_sources_are_excluded():
    mod = load_mod()
    docs = make_docs()
    docs["activity"]["collectedAt"] = "2026-12-31T07:00:00Z"
    docs["vipgift"]["ok"] = False
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    ids = [x["id"] for x in report["nextSteps"]]
    assert "activity:reback-collect:claim" not in ids
    assert "vipgift:claim" not in ids
    assert "activity" in report["staleSources"] and "vipgift" in report["errorSources"]
    assert report["recommended"] == "urc:claim"
    docs2 = make_docs()
    docs2["daily"] = {"schema": "wrong/1", "ok": True}
    report2 = mod.build_report(docs2, make_ledger(), NOW, 30)
    assert "daily" in report2["staleSources"]
    # ok 字段不是 bool true（如字符串 "false" / null）也必须按错误来源剔除
    for bad_ok in ("false", None, 1):
        docs3 = make_docs()
        docs3["urc"]["ok"] = bad_ok
        report3 = mod.build_report(docs3, make_ledger(), NOW, 30)
        assert "urc:claim" not in [x["id"] for x in report3["nextSteps"]]
        assert "urc" in report3["errorSources"]
    docs4 = make_docs()
    docs4["ltxl"]["ok"] = "true"
    report4 = mod.build_report(docs4, make_ledger(), NOW, 30)
    assert "ltxl" in report4["errorSources"]


def test_freshness_rejects_nan_and_nonpositive_window():
    mod = load_mod()
    for bad in (float("nan"), float("inf"), 0, -1, True):
        try:
            mod.build_report(make_docs(), make_ledger(), NOW, bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应拒绝 max_age_minutes={bad!r}")
    docs = make_docs()
    docs["urc"]["generatedAt"] = "2026-12-31T10:06:00Z"
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    assert "urc" in report["staleSources"]
    assert "urc:claim" not in [x["id"] for x in report["nextSteps"]]


def test_missing_and_empty_sources_no_action():
    mod = load_mod()
    report = mod.build_report({}, make_ledger(), NOW, 30)
    assert report["nextSteps"] == [] and report["recommended"] is None
    docs = make_docs()
    docs["activity"]["activities"]["reback-collect"]["claimable"] = []
    docs["vipgift"]["summary"]["weekly"]["canClaim"] = False
    docs["urc"]["summary"]["claimableDays"] = []
    docs["ltxl"]["summary"]["claimableScoreCount"] = 0
    docs["ltxl"]["summary"]["scoreRewards"] = []
    docs["lingchuwen"]["summary"]["complete"] = True
    docs["ebf-shop"]["snapshot"]["available"] = []
    report2 = mod.build_report(docs, make_ledger(), NOW, 30)
    ids = [x["id"] for x in report2["nextSteps"]]
    assert ids == ["ebf:fight:24:2:0"], ids
    # 无剩余次数、无下一阵、龙庭未开放均不出建议；无分数奖励细节时退回 claimableScoreCount
    docs3 = make_docs()
    docs3["urc"]["summary"]["claimableDays"] = []
    docs3["ltxl"]["summary"]["scoreRewards"] = []
    docs3["lingchuwen"]["summary"]["remainingWins"] = 0
    rep3 = mod.build_report(docs3, make_ledger(), NOW, 30)
    assert "lingchuwen:fight:2" not in [x["id"] for x in rep3["nextSteps"]]
    ltxl = next(x for x in rep3["nextSteps"] if x["id"] == "ltxl:claim-score")
    assert ltxl["detail"] == "可领 1 档积分奖励"
    docs4 = make_docs()
    docs4["ltxl"]["summary"]["open"] = False
    assert "ltxl:claim-score" not in [x["id"] for x in mod.build_report(docs4, make_ledger(), NOW, 30)["nextSteps"]]
    docs5 = make_docs()
    docs5["lingchuwen"]["summary"]["nextStage"] = 16
    assert not any(x["id"].startswith("lingchuwen:") for x in mod.build_report(docs5, make_ledger(), NOW, 30)["nextSteps"])


def test_ebf_campaign_match():
    mod = load_mod()
    docs = make_docs()
    docs["ebf-info"]["stateBefore"]["campaigns"] = [
        {"campaignId": 1, "name": "旧战役"},
        {"campaignId": 24, "name": "龙魂破晓战役"},
    ]
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    fight = next(x for x in report["nextSteps"] if x["id"] == "ebf:fight:24:2:0")
    assert "龙魂破晓战役" in fight["title"] and "旧战役" not in fight["title"]
    # 多战役但无匹配：标题不误用其它战役名称
    docs["ebf-info"]["stateBefore"]["campaigns"] = [{"campaignId": 1, "name": "旧战役"}]
    fight2 = next(x for x in mod.build_report(docs, make_ledger(), NOW, 30)["nextSteps"]
                  if x["id"] == "ebf:fight:24:2:0")
    assert "旧战役" not in fight2["title"]


def test_malformed_nested_sources_fail_closed():
    mod = load_mod()
    cases = []
    docs = make_docs()
    docs["ebf-info"]["stateBefore"]["nextFight"] = {"campaign": "x", "bigLevel": 2, "subLevel": 0}
    cases.append(("ebf-info", docs, "ebf:fight:24:2:0"))
    docs = make_docs()
    docs["daily"]["summary"]["sign"] = {"claimableFixed": {"bad": 1}, "needsSelect": {"bad": 1}}
    cases.append(("daily", docs, "daily:claim"))
    docs = make_docs()
    docs["urc"]["summary"]["claimableDays"] = "bad"
    cases.append(("urc", docs, "urc:claim"))
    docs = make_docs()
    docs["ltxl"]["summary"]["scoreRewards"] = "bad"
    cases.append(("ltxl", docs, "ltxl:claim-score"))
    docs = make_docs()
    docs["ltxl"]["summary"]["scoreRewards"] = []
    docs["ltxl"]["summary"]["claimableScoreCount"] = "1"
    cases.append(("ltxl", docs, "ltxl:claim-score"))
    docs = make_docs()
    docs["ebf-shop"]["snapshot"]["available"] = ["bad", None]
    cases.append(("ebf-shop", docs, "ebf-shop:exchange"))
    docs = make_docs()
    docs["activity"]["activities"]["reback-collect"] = {
        "ok": True, "claimable": -5, "claimableFixed": True,
    }
    cases.append(("activity", docs, "activity:reback-collect:claim"))
    docs = make_docs()
    docs["vipgift"]["summary"]["weekly"]["canClaim"] = "true"
    cases.append(("vipgift", docs, "vipgift:claim"))
    docs = make_docs()
    docs["lingchuwen"]["summary"]["nextStage"] = True
    cases.append(("lingchuwen", docs, "lingchuwen:fight:2"))
    for source, docs, forbidden_id in cases:
        rep = mod.build_report(docs, make_ledger(), NOW, 30)
        assert source in rep["errorSources"], (source, rep["errorSources"])
        assert forbidden_id not in [x["id"] for x in rep["nextSteps"]], (source, forbidden_id)
        assert any(f"来源 {source} 内层结构无效" in w for w in rep["warnings"]), (source, rep["warnings"])
        status = next(x for x in rep["freshness"] if x["source"] == source)
        assert status["usable"] is False and status["error"].startswith("来源 ")
        # 其它无关来源不受牵连
        unrelated = "urc" if source != "urc" else "daily"
        assert unrelated in [x["source"] for x in rep["freshness"] if x["usable"]]


def test_ebf_shop_filters_forbidden_and_stale_available():
    mod = load_mod()
    docs = make_docs()
    docs["ebf-shop"]["snapshot"] = {
        # 旧版快照的 available/shop 未标注禁换，next-step 仍须按当前账号禁换策略过滤
        "shop": [{"index": 13, "name": "永恒誓言*1", "forbidden": False, "unlocked": True}],
        "available": [
            {"index": 2, "name": "SS通灵师任选", "kind": "Choice", "cost": 600,
             "options": [{"index": 0, "ident": "petopen:7447", "label": "昼夜引曙·诺雅"},
                         {"index": 1, "ident": "19:4", "label": "永恒誓言"}]},
            {"index": 13, "name": "永恒誓言*1", "kind": "BatchMaterial", "cost": 200},
            {"index": 14, "name": "普通奖励", "kind": "BatchMaterial", "cost": 10,
             "forbiddenReason": "账号规则禁止兑换"},
        ],
    }
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    step = next(x for x in report["nextSteps"] if x["id"] == "ebf-shop:exchange")
    assert step["detail"] == "可兑换 1 项：SS通灵师任选"
    assert step["evidence"]["availableCount"] == 1


def test_missing_inner_booleans_fail_closed():
    mod = load_mod()
    cases = []
    docs = make_docs()
    docs["ltxl"]["summary"].pop("open")
    cases.append(("ltxl", docs))
    docs = make_docs()
    docs["lingchuwen"]["summary"].pop("complete")
    cases.append(("lingchuwen", docs))
    docs = make_docs()
    docs["daily"]["summary"]["daily"]["dayPrizes"] = [{"claimable": True}]
    docs["daily"]["summary"]["daily"]["dayPrizes"][0].pop("claimable")
    cases.append(("daily", docs))
    docs = make_docs()
    docs["vipgift"]["summary"]["weekly"].pop("canClaim")
    cases.append(("vipgift", docs))
    docs = make_docs()
    docs["ltxl"]["summary"]["scoreRewards"][0].pop("eligible")
    cases.append(("ltxl", docs))
    docs = make_docs()
    docs["ltxl"]["summary"]["scoreRewards"][0].pop("claimed")
    cases.append(("ltxl", docs))
    docs = make_docs()
    docs["daily"]["summary"]["daily"]["weekPrizes"] = [{"claimable": "yes"}]
    cases.append(("daily", docs))
    for source, docs in cases:
        report = mod.build_report(docs, make_ledger(), NOW, 30)
        assert source in report["errorSources"], (source, report["errorSources"])
        assert source not in [x["source"] for x in report["nextSteps"]], (source, report["nextSteps"])
        assert any(f"来源 {source} 内层结构无效" in w for w in report["warnings"]), (source, report["warnings"])
        status = next(x for x in report["freshness"] if x["source"] == source)
        assert status["usable"] is False and status["error"].startswith("来源 "), status


def test_ebf_shop_rechecks_affordability_and_inner_ok():
    mod = load_mod()
    docs = make_docs()
    docs["ebf-shop"]["snapshot"] = {
        "ok": True,
        "currency": 500,
        "shop": [
            {"index": 1, "name": "余额不足", "unlocked": True, "forbidden": False,
             "costCurrency": "4:3237", "cost": 600, "remaining": 1},
            {"index": 2, "name": "已售罄", "unlocked": True, "forbidden": False,
             "costCurrency": "4:3237", "cost": 100, "remaining": 0},
            {"index": 3, "name": "非战勋", "unlocked": True, "forbidden": False,
             "costCurrency": "1:1", "cost": 100, "remaining": 1},
        ],
        "available": [
            {"index": 1, "name": "余额不足", "cost": 600},
            {"index": 2, "name": "已售罄", "cost": 100},
            {"index": 3, "name": "非战勋", "cost": 100},
            {"index": 4, "name": "数量不足", "cost": 100, "remaining": 0},
            {"index": 5, "name": "可支付数零", "cost": 100, "maxAffordableQty": 0},
            {"index": 6, "name": "非战勋条目", "cost": 100, "costCurrency": "1:1"},
            {"index": 7, "name": "无可用选项", "kind": "Choice", "cost": 100,
             "options": [{"index": 0, "ident": "19:4", "label": "永恒誓言"}]},
        ],
    }
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    assert report["errorSources"] == []
    assert "ebf-shop:exchange" not in [x["id"] for x in report["nextSteps"]]

    valid_snapshot = {
        "ok": True,
        "currency": 860,
        "shop": [{"index": 2, "name": "SS通灵师任选", "unlocked": True, "forbidden": False,
                  "costCurrency": "4:3237", "cost": 600, "remaining": 1}],
        "available": [{"index": 2, "name": "SS通灵师任选", "kind": "Choice", "cost": 600,
                       "remaining": 1, "maxAffordableQty": 1,
                       "options": [{"index": 0, "ident": "petopen:7447", "label": "昼夜引曙·诺雅"}]}],
    }
    docs = make_docs()
    docs["ebf-shop"]["snapshot"] = valid_snapshot
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    assert "ebf-shop:exchange" in [x["id"] for x in report["nextSteps"]]

    # 余额不足时即使条目自带 available 也必须过滤
    too_poor = json.loads(json.dumps(valid_snapshot))
    too_poor["currency"] = 500
    docs["ebf-shop"]["snapshot"] = too_poor
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    assert "ebf-shop:exchange" not in [x["id"] for x in report["nextSteps"]]

    # snapshot.ok=false 必须作为内层结构错误阻断来源
    docs["ebf-shop"]["snapshot"] = json.loads(json.dumps(valid_snapshot))
    docs["ebf-shop"]["snapshot"]["ok"] = False
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    assert "ebf-shop" in report["errorSources"]
    assert "ebf-shop:exchange" not in [x["id"] for x in report["nextSteps"]]

    # after.ok=false 时不使用 after 的 available，但有效 snapshot 仍可用
    docs["ebf-shop"]["snapshot"] = json.loads(json.dumps(valid_snapshot))
    docs["ebf-shop"]["after"] = {"ok": False, "available": [{"name": "失败后残留", "cost": 1}]}
    report = mod.build_report(docs, make_ledger(), NOW, 30)
    assert report["errorSources"] == []
    step = next(x for x in report["nextSteps"] if x["id"] == "ebf-shop:exchange")
    assert step["detail"] == "可兑换 1 项：SS通灵师任选"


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
        assert all("suggestedCommand" in x for x in data["nextSteps"])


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
