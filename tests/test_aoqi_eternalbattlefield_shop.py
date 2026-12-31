#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-eternalbattlefield-shop.py 永恒战场商店（serverId=1）离线回归测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-eternalbattlefield-shop.py")
    spec = importlib.util.spec_from_file_location("aoqi_eternalbattlefield_shop_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_chains(eligible=4):
    chains = [
        {"index": 0, "slots": [{"index": 0, "isLighted": True, "isExclusive": False,
                                "isSenior": False, "isJunior": False, "isCenter": True, "isTBD": False}]},
    ]
    for i in range(1, eligible + 1):
        chains.append({"index": i, "slots": [
            {"index": 0, "isLighted": False, "isExclusive": False, "isSenior": False,
             "isJunior": True, "isCenter": False, "isTBD": False},
            {"index": 1, "isLighted": False, "isExclusive": False, "isSenior": True,
             "isJunior": False, "isCenter": False, "isTBD": False},
        ]})
    for i in range(eligible + 1, 5):
        chains.append({"index": i, "slots": [
            {"index": 0, "isLighted": True, "isExclusive": False, "isSenior": False,
             "isJunior": True, "isCenter": False, "isTBD": False},
            {"index": 1, "isLighted": True, "isExclusive": False, "isSenior": True,
             "isJunior": False, "isCenter": False, "isTBD": False},
        ]})
    chains.append({"index": 5, "slots": [
        {"index": 0, "isLighted": False, "isExclusive": True, "isSenior": True,
         "isJunior": False, "isCenter": False, "isTBD": False},
    ]})
    return chains


def fake_pet(pid=306, race=7434, name="[灵初]神剑重锋·龙神", eligible=4, reach_combo=False):
    return {
        "id": pid, "raceId": race, "name": name, "level": 120, "bag": "pack", "power": 22093,
        "sourceStar": 8, "sourceStage": 1, "sourceMaxStar": 8, "sourceMaxStage": 6,
        "yuanhunActive": 0, "yuanhunSlots": 2, "yuanhunSlotList": [
            {"index": 0, "jobId": 609, "jobLevel": 1, "exclusiveId": 501, "isActivateExclusive": False},
            {"index": 1, "jobId": 610, "jobLevel": 1, "exclusiveId": 502, "isActivateExclusive": False},
        ],
        "reachCombo": {"5": False, "7": False, "11-91-31-62-41": reach_combo, "84": False, "92": False, "34": False},
        "astrolabeChains": fake_chains(eligible),
        "stargodSlots": [{"index": 0, "state": 1, "changeable": False}],
    }


def fake_snapshot(currency=1210, pr=2, ulw=1, bi=None, pets=None, shop=True):
    pack = pets if pets is not None else [fake_pet()]
    states = {f"bi{i}": {"pl": 0} for i in (4, 5, 6, 7, 14)}
    states["bi2"] = {"pl": 0, "pv": {"pl": []}}
    if bi:
        states.update(bi)
    shop_obj = {"pr": pr, "ulw": ulw, **states} if shop else None
    return {
        "ok": True, "errors": [], "pack": pack, "warehouse": [],
        "shopRaw": {"si1": shop_obj} if shop_obj is not None else {},
        "currency": currency, "inventory": {},
    }


def test_config():
    mod = load_mod()
    items = mod.load_shop_config()
    assert len(items) == 36
    assert items[5]["kind"] == "CommonEnhancePrize" and items[5]["comboType"] == "11-91-31-62-41"
    assert items[5]["costNum"] == 350 and items[5]["limitKey"] == "pl" and items[5]["limitNum"] == 1
    assert items[7]["kind"] == "CommonEnhancePrize" and items[7]["comboType"] == "84"
    assert items[7]["costNum"] == 50 and items[7]["limitKey"] == "pl" and items[7]["limitNum"] == 4
    assert items[4]["unlockField"] == "pr" and items[4]["unlockThreshold"] == 4
    assert items[6]["unlockField"] == "pr" and items[6]["unlockThreshold"] == 4
    assert items[3]["unlockField"] == "ulw" and items[3]["unlockThreshold"] == 2
    assert items[2]["kind"] == "Choice" and len(items[2]["options"]) == 10
    assert items[2]["options"][0]["ident"] == "petopen:7447"
    assert items[2]["options"][0]["label"] == "[灵初]昼夜引曙·诺雅"
    assert items[13]["kind"] == "BatchMaterial" and items[13]["grant"] == {"type": 19, "id": 4, "num": 1}
    assert {i for i, it in items.items() if it.get("forbiddenReason")} == {0, 9, 10, 11, 12, 27}
    assert "禁止兑换金币" in items[12]["forbiddenReason"]
    assert "禁止兑换永恒战勋" in items[27]["forbiddenReason"]
    for i in range(15):
        assert items[i]["cost"]["type"] == 4 and items[i]["cost"]["id"] == 3237
    assert items[15]["cost"] == {"type": 4, "id": 3132, "num": 32}
    print("  ok  永恒战场商店配置 36 项、限购周期、解锁字段与账号级禁换标记")


def test_parse_picks():
    mod = load_mod()
    p = mod.parse_pick("5:pet=7434")
    assert p["item"] == 5 and p["petRace"] == 7434 and p["qty"] == 1
    p = mod.parse_pick("7:pet=7434:qty=4")
    assert p["item"] == 7 and p["petRace"] == 7434 and p["qty"] == 4
    p = mod.parse_pick("7:petId=306:4")
    assert p["petId"] == 306 and p["qty"] == 4
    p = mod.parse_pick("2:opt=#9")
    assert p["item"] == 2 and p["opt"] == "#9"
    for bad in ("", "abc", "5", "7:qty=0", "7:wat=1", "7:pet=abc"):
        try:
            mod.parse_pick(bad)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"应拒绝非法 pick：{bad}")
    print("  ok  --pick 解析（含 pet 与 qty 组合）与非法输入拒绝")


def test_plan_composite_and_starchains():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()
    plan = mod.build_plan(items, mod.parse_picks(["5:pet=7434", "7:pet=7434:qty=4"]), snap)
    assert plan["canApply"] is True, plan["errors"]
    assert plan["currencyBefore"] == 1210 and plan["currencyAfter"] == 660
    assert plan["totalCost"] == 550 and plan["ebf"] == {"pr": 2, "ulw": 1}
    assert len(plan["rows"]) == 5
    r0 = plan["rows"][0]
    assert r0["payloadTemplate"] == {"esi": 1, "bi": 5, "n": 1, "ch": 0, "pi": 306}
    assert r0["guardChoice"] == "5:指定精灵神运极品→7434 [灵初]神剑重锋·龙神"
    chains = [r["chainIndex"] for r in plan["rows"][1:]]
    assert chains == [1, 2, 3, 4]
    for i, r in enumerate(plan["rows"][1:], start=1):
        assert r["qty"] == 1 and r["costTotal"] == 50
        assert r["payloadTemplate"] == {"esi": 1, "bi": 7, "n": 1, "ch": 0, "pi": 306, "i": i}
        assert r["guardChoice"].endswith(f"（星迹链{i}）")
    assert len({r["guardChoice"] for r in plan["rows"]}) == 5
    # 没有未点亮普通星迹链的目标必须阻断
    closed = fake_pet(pid=300, race=6974, name="[灵初]神预天命·女帝", eligible=0)
    plan2 = mod.build_plan(items, mod.parse_picks(["7:pet=6974:qty=4"]), fake_snapshot(pets=[closed]))
    assert plan2["canApply"] is False
    assert "没有可激活的普通星迹线" in plan2["rows"][0]["blockedReason"]
    # 可激活链数量不足
    fewer = fake_pet(eligible=2)
    plan3 = mod.build_plan(items, mod.parse_picks(["7:pet=7434:qty=4"]), fake_snapshot(pets=[fewer]))
    assert plan3["canApply"] is False and "仅 2 条" in plan3["rows"][0]["blockedReason"]
    # 神运极品已达成的目标阻断
    maxed = fake_pet(reach_combo=True)
    plan4 = mod.build_plan(items, mod.parse_picks(["5:pet=7434"]), fake_snapshot(pets=[maxed]))
    assert plan4["canApply"] is False and "已达到神运极品组合" in plan4["rows"][0]["blockedReason"]
    print("  ok  神运极品+4 条星迹方案 550 战勋、星迹逐链展开与阻断规则")


def test_plan_unlock_forbidden_and_cost():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()
    plan = mod.build_plan(items, mod.parse_picks(["4:pet=6974", "6:pet=6631:qty=2", "27:qty=1"]), snap)
    assert plan["canApply"] is False
    assert all("未解锁" in r["blockedReason"] and "2个大关" in r["blockedReason"] for r in plan["rows"][:2])
    assert "禁止兑换永恒战勋" in plan["rows"][2]["blockedReason"]
    # 达到 4 级后解锁，但余额不足
    rich = fake_snapshot(pr=4, currency=450, pets=[
        fake_pet(pid=300, race=6974, name="[灵初]神预天命·女帝"),
    ])
    plan2 = mod.build_plan(items, mod.parse_picks(["4:pet=6974"]), rich)
    assert plan2["canApply"] is True and plan2["currencyAfter"] == 0
    poor = fake_snapshot(pr=4, currency=100, pets=[
        fake_pet(pid=300, race=6974, name="[灵初]神预天命·女帝"),
    ])
    plan3 = mod.build_plan(items, mod.parse_picks(["4:pet=6974"]), poor)
    assert plan3["canApply"] is False and "永恒战勋不足" in plan3["rows"][0]["blockedReason"]
    # 未解锁的 id4 即使有余额也必须阻断
    low = fake_snapshot(pr=2, currency=1210, pets=[
        fake_pet(pid=300, race=6974, name="[灵初]神预天命·女帝"),
    ])
    plan4 = mod.build_plan(items, mod.parse_picks(["4:pet=6974"]), low)
    assert plan4["canApply"] is False and "未解锁" in plan4["rows"][0]["blockedReason"]
    print("  ok  解锁门槛、禁换项与战勋余额阻断")


def test_shop_overview():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()
    by = {r["index"]: r for r in mod.shop_overview(items, snap)}
    assert by[5]["unlocked"] is True and by[7]["unlocked"] is True
    assert by[4]["unlocked"] is False and by[6]["unlocked"] is False and by[14]["unlocked"] is False
    assert by[3]["unlocked"] is False and by[2]["unlocked"] is True
    assert by[27]["forbidden"] is True and "禁止兑换永恒战勋" in by[27]["forbiddenReason"]
    snap_hi = fake_snapshot(pr=5, ulw=2)
    by_hi = {r["index"]: r for r in mod.shop_overview(items, snap_hi)}
    assert by_hi[4]["unlocked"] is True and by_hi[6]["unlocked"] is True
    assert by_hi[3]["unlocked"] is True and by_hi[14]["unlocked"] is True
    print("  ok  商店总览按 pr/ulw 显示解锁与剩余限购")


def test_shop_available_only_actionable():
    mod = load_mod()
    items = mod.load_shop_config()
    owned_s = [{"po": True} for _ in range(5)]
    ss_flags = [{"pg": i not in (0, 7, 9)} for i in range(10)]
    snap = fake_snapshot(currency=860, bi={
        "bi5": {"pl": 1},
        "bi1": {"pl": 0, "pv": {"pl": owned_s}},
        "bi2": {"pl": 0, "pv": {"pl": ss_flags}},
    })
    ov = mod.shop_overview(items, snap)
    by = {r["index"]: r for r in ov}
    assert by[15]["costCurrency"] == "4:3132" and by[5]["costCurrency"] == "4:3237"
    av = mod.shop_available(ov, 860)
    assert [x["index"] for x in av] == [2, 7, 13], av
    av_by = {x["index"]: x for x in av}
    assert av_by[7]["maxAffordableQty"] == 4 and av_by[7]["maxAffordableCost"] == 200
    assert av_by[13]["maxAffordableQty"] == 1 and av_by[13]["maxAffordableCost"] == 200
    assert [o["ident"] for o in av_by[2]["options"]] == ["petopen:7447", "petgain:6701", "petopen:6898"]
    # 余额不足只保留买得起的部分；已拥有全部选项/售罄/锁定/禁换/非战勋商品永远不进入清单
    av100 = mod.shop_available(ov, 100)
    assert [(x["index"], x["maxAffordableQty"], x["maxAffordableCost"]) for x in av100] == [(7, 2, 100)]
    assert mod.shop_available(ov, 0) == [] and mod.shop_available(ov, None) == []
    assert [x["index"] for x in mod.shop_available(ov, 10000)] == [2, 7, 13]
    print("  ok  可兑换清单只含当前可执行项（排除锁定/售罄/禁换/已拥有/非战勋/余额不足）")


def test_js_templates_and_payload():
    mod = load_mod()
    items = mod.load_shop_config()
    plan = mod.build_plan(items, mod.parse_picks(["5:pet=7434", "7:pet=7434:qty=4"]), fake_snapshot())
    js5 = mod.build_buy_js(plan["rows"][0], items)
    m5 = re.search(r"const cfg = (\{.*?\});", js5)
    assert m5
    cfg5 = json.loads(m5.group(1))
    assert cfg5["shopId"] == 1 and cfg5["comboType"] == "11-91-31-62-41"
    assert cfg5["unlockField"] == "" and cfg5["unlockThreshold"] == 0
    assert cfg5["unlockRequired"] is False
    assert "if (!cfg.unlockRequired)" in js5 and "解锁条件未支持" in js5
    js7 = mod.build_buy_js(plan["rows"][1], items)
    m7 = re.search(r"const cfg = (\{.*?\});", js7)
    cfg7 = json.loads(m7.group(1))
    assert cfg7["comboType"] == "84" and cfg7["chainIndex"] == 1 and cfg7["limit"] == 4
    read_js = mod.build_read_js(wait_ms=8000)
    for needle in ("getMyMaterilaById", "astrolabeChains", "checkPetIsReachCombo"):
        assert needle in read_js, needle
    for needle in ("raw.si1", "payload.i = Number(cfg.chainIndex)", "petAfter.reachCombo !== true",
                   "starChainLitAfter", "回读目标星迹链未全部点亮", "cfg.unlockField"):
        assert needle in js7, needle
    assert "si6" not in read_js and "LeagueService" not in read_js and "contributionCoin" not in read_js
    assert "si6" not in js7 and "LeagueService" not in js7 and "contributionCoin" not in js7
    print("  ok  JS 模板：si1 状态、永恒战勋读取、神运极品/星迹链回读校验与 i 负载")


def test_gate_and_config_validation():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        try:
            mod.main(["--apply", "--pick", "5:pet=7434", "--out", out])
        except SystemExit as e:
            assert "--user-said" in str(e)
        else:
            raise AssertionError("--apply 缺 --user-said 应在连接游戏前退出")
        try:
            mod.main(["--apply", "--user-said", "执行", "--pick", "5:pet=7434", "--out", out])
        except SystemExit as e:
            assert "--task" in str(e)
        else:
            raise AssertionError("--apply 缺 --task 应在连接游戏前退出")
    def check_bad(name, content):
        path = os.path.join(tempfile.mkdtemp(), name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            mod.load_shop_config(path)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形配置：{content}")
    check_bad("bad1.json", "[]")
    check_bad("bad2.json", '{"currency": {"type": 4, "id": 3237}, "shopId": 6, "actId": 1792, "items": []}')
    check_bad("bad3.json", '{"currency": {"type": 4, "id": 3237}, "shopId": 1, "actId": 1792, "items": []}')
    check_bad("bad4.json", '{"currency": {"type": 4, "id": 3237}, "shopId": 1, "actId": 1792, "items": [{"serverId": 0, "cost": "bad", "limit": "3:1", "simpleParams": "Material,8:1:1,1792"}]}')
    print("  ok  --apply 写入门禁与配置畸形拒绝")


def main():
    test_config()
    test_parse_picks()
    test_plan_composite_and_starchains()
    test_plan_unlock_forbidden_and_cost()
    test_shop_overview()
    test_shop_available_only_actionable()
    test_js_templates_and_payload()
    test_gate_and_config_validation()
    print("aoqi-eternalbattlefield-shop tests passed")


if __name__ == "__main__":
    main()
