#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-league-shop.py 联盟商店（serverId=6）接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-league-shop.py")
    spec = importlib.util.spec_from_file_location("aoqi_league_shop_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_moye():
    return {
        "id": 218, "raceId": 7067, "name": "[灵初]薄暮夙夜·末炎", "level": 120,
        "bag": "pack", "power": 19170,
        "sourceStar": 1, "sourceStage": 2, "sourceMaxStar": 8, "sourceMaxStage": 6,
        "yuanhunActive": 0, "yuanhunSlots": 2, "yuanhunMaxLevel": 7,
        "yuanhunSlotList": [
            {"index": 0, "jobId": 7, "jobLevel": 7, "exclusiveId": 413, "isActivateExclusive": False},
            {"index": 1, "jobId": 7, "jobLevel": 7, "exclusiveId": 414, "isActivateExclusive": False},
        ],
        "reachCombo": {"44": False, "92": False},
    }


def fake_snapshot(currency=15323, ulv=7, bi=None, pets=None, in_league=True, shop=True):
    pack = pets if pets is not None else [fake_moye()]
    states = {f"bi{i}": {} for i in range(29)}
    states.update({
        "bi0": {"ml": 1, "pv": {"pl": [
            {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
            {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
        ]}},
        "bi1": {"ml": 1, "pv": {"pl": [{"pg": True, "po": True}, {"pg": True, "po": True}]}},
        "bi2": {"ml": 0},
        "bi3": {"ml": 0},
        "bi4": {"ml": 1},
        "bi5": {"wl": 1},
        "bi6": {"wl": 0},
        "bi7": {"wl": 0},
        "bi10": {"wl": 0},
        "bi21": {"dl": 0},
        "bi23": {"dl": 0},
    })
    if bi:
        states.update(bi)
    shop_obj = {"ulv": ulv, "hu": True, **states} if shop else None
    return {
        "ok": True, "errors": [], "pack": pack, "warehouse": [],
        "shopRaw": {"si6": shop_obj} if shop_obj is not None else {},
        "currency": currency, "inventory": {},
        "inLeague": in_league, "leagueName": "测试联盟", "leagueLv": 7,
    }


def test_config():
    mod = load_mod()
    items = mod.load_shop_config()
    assert len(items) == 29
    assert items[0]["kind"] == "Choice" and len(items[0]["options"]) == 6
    assert items[0]["options"][0]["ident"] == "petopen:7136"
    assert items[0]["options"][0]["label"] == "[灵初]炽心莲座·末炎"
    assert items[1]["kind"] == "Choice" and len(items[1]["options"]) == 2
    assert items[2]["kind"] == "CommonEnhancePrize" and items[2]["comboType"] == "92"
    assert items[2]["candidates"] == [7136, 7067, 7001, 6603, 6833, 6913, 6694]
    assert items[3]["kind"] == "CommonEnhancePrize" and items[3]["comboType"] == "44"
    assert 6694 not in items[3]["candidates"]
    assert items[2]["limitKey"] == "ml" and items[2]["limitNum"] == 1 and items[2]["limitLabel"] == "月限"
    assert items[5]["limitKey"] == "wl" and items[5]["limitNum"] == 1
    assert items[21]["limitKey"] == "dl" and items[21]["limitNum"] == 10
    assert items[14]["limitKey"] == "tl" and items[14]["limitNum"] == 1
    assert items[4]["unlockThreshold"] == 7 and items[2]["unlockThreshold"] == 0
    assert items[2]["costNum"] == 7800 and items[3]["costNum"] == 6800
    for it in items.values():
        assert it["cost"]["type"] == 134 and it["cost"]["id"] == 1
    assert {i for i, it in items.items() if it.get("forbiddenReason")} == {6,7,8,9,10,11,12}
    assert "禁止兑换源兽碎片" in items[6]["forbiddenReason"]
    assert "禁止兑换神觉水晶" in items[7]["forbiddenReason"]
    assert "禁止兑换聚星结晶" in items[8]["forbiddenReason"]
    assert "禁止兑换微灵星元" in items[9]["forbiddenReason"]
    assert "禁止兑换神觉源灵" in items[10]["forbiddenReason"]
    assert "禁止兑换金币" in items[11]["forbiddenReason"]
    assert "禁止兑换金豆" in items[12]["forbiddenReason"]
    print("  ok  联盟商店配置 29 项、限购周期、解锁阈值、任选标签与账号级禁换标记")


def test_parse_picks():
    mod = load_mod()
    p = mod.parse_pick("2:petId=218")
    assert p["item"] == 2 and p["petId"] == 218 and p["qty"] == 1
    p = mod.parse_pick("3:pet=7067")
    assert p["item"] == 3 and p["petRace"] == 7067
    p = mod.parse_pick("0:opt=#3")
    assert p["item"] == 0 and p["opt"] == "#3"
    p = mod.parse_pick("6:qty=2")
    assert p["item"] == 6 and p["qty"] == 2
    p = mod.parse_pick("6:2")
    assert p["qty"] == 2
    for bad in ("", "abc", "2", "2:qty=0", "2:wat=1", "2:pet=abc"):
        try:
            mod.parse_pick(bad)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"应拒绝非法 pick：{bad}")
    print("  ok  --pick 解析与非法输入拒绝")


def test_plan_source_and_yuanhun():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()
    for picks_text in (["2:petId=218", "3:petId=218"], ["2:pet=7067", "3:pet=7067"]):
        plan = mod.build_plan(items, mod.parse_picks(picks_text), snap)
        assert plan["canApply"] is True, plan["errors"]
        assert plan["currencyBefore"] == 15323 and plan["currencyAfter"] == 723
        assert plan["totalCost"] == 14600
        assert plan["league"]["buildingLevel"] == 7
        assert all(r["action"] == "buy" for r in plan["rows"])
        assert plan["rows"][0]["guardChoice"] == "2:指定精灵源兽升1阶→7067 [灵初]薄暮夙夜·末炎"
        assert plan["rows"][1]["guardChoice"] == "3:指定精灵元魂觉醒→7067 [灵初]薄暮夙夜·末炎"
        assert plan["rows"][0]["payloadTemplate"] == {"esi": 6, "bi": 2, "n": 1, "ch": 0, "pi": 218}
        assert plan["rows"][1]["payloadTemplate"] == {"esi": 6, "bi": 3, "n": 1, "ch": 0, "pi": 218}
        assert plan["rows"][0]["pet"]["sourceStage"] == 2
        assert plan["rows"][1]["pet"]["yuanhunActive"] == 0
    # 批量材料与未拥有任选
    snap_choice_open = fake_snapshot(bi={"bi0": {"ml": 0, "pv": {"pl": [
        {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
        {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
    ]}}})
    plan = mod.build_plan(items, mod.parse_picks(["13:qty=2", "0:opt=petopen:7001"]), snap_choice_open)
    assert plan["canApply"] is True, plan["errors"]
    assert plan["rows"][0]["payloadTemplate"] == {"esi": 6, "bi": 13, "n": 2}
    assert plan["rows"][1]["option"]["ident"] == "petopen:7001"
    assert plan["rows"][1]["guardChoice"] == "0:S召唤师→petopen:7001 [灵初]终答学神·帝一鸣"
    assert plan["rows"][1]["payloadTemplate"] == {"esi": 6, "bi": 0, "n": 1, "ch": 2}
    print("  ok  源兽升1阶+元魂觉醒 14600 币方案、guardChoice 与 payload 模板")


def test_plan_block_rules():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()

    # 月限已用
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218"]), fake_snapshot(bi={"bi2": {"ml": 1}}))
    assert plan["canApply"] is False and "超过限购（月限）" in plan["rows"][0]["blockedReason"]
    # 周限累计超过
    plan = mod.build_plan(items, mod.parse_picks(["5:qty=2"]), fake_snapshot(bi={"bi5": {"wl": 0}}))
    assert plan["canApply"] is False and "超过限购（周限）" in plan["rows"][0]["blockedReason"]
    # 余额不足
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218", "3:petId=218"]), fake_snapshot(currency=14000))
    assert plan["canApply"] is False and "个人贡献币不足" in plan["rows"][1]["blockedReason"]
    # 余额读取失败
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218"]), fake_snapshot(currency=None))
    assert plan["canApply"] is False and "余额读取失败" in plan["rows"][0]["blockedReason"]
    # 联盟建筑等级不足（随机红星需 7 级）
    plan = mod.build_plan(items, mod.parse_picks(["4:qty=1"]), fake_snapshot(ulv=6))
    assert plan["canApply"] is False and "未解锁" in plan["rows"][0]["blockedReason"]
    # 未加入联盟 / 无 si6
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218"]), fake_snapshot(in_league=False))
    assert plan["canApply"] is False and "未加入联盟" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218"]), fake_snapshot(shop=False))
    assert plan["canApply"] is False and "未检测到联盟商店数据" in plan["rows"][0]["blockedReason"]
    # 强化状态阻断
    pets = [dict(fake_moye(), sourceStage=6, sourceMaxStage=6)]
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218"]), fake_snapshot(pets=pets))
    assert plan["canApply"] is False and "源兽神觉已满阶" in plan["rows"][0]["blockedReason"]
    pets = [dict(fake_moye(), yuanhunActive=2, yuanhunSlots=2)]
    plan = mod.build_plan(items, mod.parse_picks(["3:petId=218"]), fake_snapshot(pets=pets))
    assert plan["canApply"] is False and "专属元魂已全部觉醒" in plan["rows"][0]["blockedReason"]
    pets = [dict(fake_moye(), yuanhunSlotList=[
        {"index": 0, "jobId": 7, "jobLevel": 7, "exclusiveId": 413, "isActivateExclusive": True},
        {"index": 1, "jobId": 7, "jobLevel": 7, "exclusiveId": 0, "isActivateExclusive": False},
    ])]
    plan = mod.build_plan(items, mod.parse_picks(["3:petId=218"]), fake_snapshot(pets=pets))
    assert plan["canApply"] is False and "没有可觉醒的专属元魂槽" in plan["rows"][0]["blockedReason"]
    # 背包实例校验
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=999"]), snap)
    assert plan["canApply"] is False and "背包中未找到" in plan["rows"][0]["blockedReason"]
    wh = fake_snapshot(pets=[])
    wh["warehouse"] = [{"id": 900, "raceId": 7067, "name": "x", "level": 120, "bag": "vip"}]
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=900"]), wh)
    assert plan["canApply"] is False and "仓库" in plan["rows"][0]["blockedReason"]
    dup = fake_snapshot()
    dup["pack"].append(dict(fake_moye(), id=999, name="[灵初]薄暮夙夜·末炎#2"))
    plan = mod.build_plan(items, mod.parse_picks(["2:pet=7067"]), dup)
    assert plan["canApply"] is False and "多个该精灵实例" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218"]), dup)
    assert plan["canApply"] is True
    # 不在候选 / 参数冲突
    plan = mod.build_plan(items, mod.parse_picks(["2:pet=7274"]), fake_snapshot(
        pets=[dict(fake_moye(), id=236, raceId=7274, name="[灵初]奇迹誓愿·蜜蕊可")]))
    assert plan["canApply"] is False and "不在该商品候选列表内" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218", "3:petId=218"])[:1], snap)
    assert plan["canApply"] is True
    plan = mod.build_plan(items, mod.parse_picks(["2:opt=#1"]), snap)
    assert plan["canApply"] is False and "不接受 opt=" in plan["rows"][0]["blockedReason"]
    # 任选：已拥有 / 非法 / 重复
    plan = mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7067"]),
                          fake_snapshot(bi={"bi0": {"ml": 0, "pv": {"pl": [{"pg": False, "po": False}] * 6}}}))
    # 7067 在配置中为第 2 项，上面给全 false 不代表拥有；换成真实 pv 验证已拥有阻断
    snap_choice = fake_snapshot(bi={"bi0": {"ml": 0, "pv": {"pl": [
        {"pg": False, "po": False}, {"pg": True, "po": True}, {"pg": False, "po": False},
        {"pg": False, "po": False}, {"pg": False, "po": False}, {"pg": False, "po": False},
    ]}}})
    plan = mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7067"]), snap_choice)
    assert plan["canApply"] is False and "已获得/已开启" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["0:opt=不存在"]), snap_choice)
    assert plan["canApply"] is False and "未找到选项" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["2:qty=2"]), snap)
    assert plan["canApply"] is False and "超过限购" in plan["rows"][0]["blockedReason"]
    # 账号级禁换项优先阻断
    plan = mod.build_plan(items, mod.parse_picks(["7:qty=1", "9:qty=1", "11:qty=1"]), snap)
    assert plan["canApply"] is False and len(plan["errors"]) == 3
    assert all("禁止兑换" in r["blockedReason"] for r in plan["rows"])
    assert "禁止兑换神觉水晶" in plan["rows"][0]["blockedReason"]
    assert "禁止兑换微灵星元" in plan["rows"][1]["blockedReason"]
    assert "禁止兑换金币" in plan["rows"][2]["blockedReason"]
    # 空计划不可执行
    plan = mod.build_plan(items, [], snap)
    assert plan["canApply"] is False
    print("  ok  计划阻断：账号禁换、月/周限购、余额、联盟解锁、强化状态、实例/候选、任选与参数")


def test_build_js_and_payload_rules():
    mod = load_mod()
    items = mod.load_shop_config()
    plan = mod.build_plan(items, mod.parse_picks(["2:petId=218", "3:petId=218"]), fake_snapshot())
    read_js = mod.build_read_js(inventory_keys=["4:1359"])
    assert "1008_20260313_es_0" in read_js and "1008_20260313_es_1" not in read_js
    assert "'readCmd': '1008_20260313_es_0'" in read_js or '"readCmd":"1008_20260313_es_0"' in read_js
    assert "SocketClient.instance" in read_js and "sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload)" in read_js
    assert "LeagueService" in read_js and "_contributionCoin" in read_js and "si6" in read_js
    assert "getMyMaterilaById" in read_js and "A.NetworkUtil" not in read_js
    js_source = mod.build_buy_js(plan["rows"][0], items)
    assert '"shopId":6' in js_source and '"itemIndex":2' in js_source
    assert '"currency":{"type":134,"id":1,"name":"个人贡献币"}' in js_source
    assert '"kind":"CommonEnhancePrize"' in js_source and '"comboType":"92"' in js_source
    assert '"petId":218' in js_source and '"petRace":7067' in js_source
    assert '"limitKey":"ml"' in js_source and '"unlockThreshold":0' in js_source
    assert "raw.si6" in js_source and "_contributionCoin" in js_source
    assert "payload.ch = 0" in js_source and "payload.pi = Number(cfg.petId)" in js_source
    assert "hasLeague" in js_source and "个人贡献币不足" in js_source and "超过限购" in js_source
    assert "getNewChangeSetId" in js_source and "usedDelta" in js_source
    assert "pre-read shop failed" in js_source and "post-read shop failed" in js_source
    assert "classifyWriteResp" in js_source and "r.$ !== undefined" in js_source
    assert "writeAttempted" in js_source and "writeOk" in js_source and "ambiguousWrite" in js_source
    assert "写请求回包不确定（" in js_source and "out.errors.length > 0" in js_source
    assert "out.errors.push('写请求失败/超时：'" not in js_source
    js_badge = mod.build_buy_js(plan["rows"][1], items)
    assert '"comboType":"44"' in js_badge
    assert "payload.x = Number(cand[0].index)" in js_badge and "payload.y = 1" in js_badge
    assert "未找到可觉醒的专属元魂槽" in js_badge and "badgeSlotBefore" in js_badge
    js_batch = mod.build_buy_js(mod.build_plan(items, mod.parse_picks(["6:qty=2"]), fake_snapshot())["rows"][0], items)
    assert '"kind":"BatchMaterial"' in js_batch and '"qty":2' in js_batch
    assert '"grant":{"type":4,"id":1359,"num":10}' in js_batch and "payload.ch = Number(cfg.optionIndex)" in js_batch
    snap_choice_open = fake_snapshot(bi={"bi0": {"ml": 0, "pv": {"pl": [
        {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
        {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
    ]}}})
    js_choice = mod.build_buy_js(
        mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7001"]), snap_choice_open)["rows"][0], items)
    assert '"kind":"Choice"' in js_choice and '"optionIndex":2' in js_choice
    assert '"optionIdent":"petopen:7001"' in js_choice and "任选精灵已获得/已开启" in js_choice
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory() as td:
            for name, js in (("read.js", read_js), ("source.js", js_source), ("badge.js", js_badge),
                             ("batch.js", js_batch), ("choice.js", js_choice)):
                path = os.path.join(td, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(js)
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
                assert proc.returncode == 0, f"{name} 语法错误: {proc.stderr}"
    print("  ok  只读/三类写入 JS：si6、个人贡献币、payload 字段与语法检查")


def test_shop_overview_and_option_resolve():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()
    rows = mod.shop_overview(items, snap)
    assert len(rows) == 29
    by = {r["index"]: r for r in rows}
    assert by[0]["remaining"] == 0 and by[0]["unlocked"] is True
    assert by[2]["remaining"] == 1 and by[3]["remaining"] == 1
    assert by[4]["unlocked"] is True and by[5]["remaining"] == 0
    assert by[0]["options"][1]["ident"] == "petopen:7067" and by[0]["options"][1]["owned"] is True
    assert by[0]["options"][2]["owned"] is False
    assert by[7]["forbidden"] is True and "禁止兑换" in by[7]["forbiddenReason"]
    assert by[9]["forbidden"] is True and by[11]["forbidden"] is True and by[12]["forbidden"] is True
    assert by[6]["forbidden"] is True and by[8]["forbidden"] is True and by[10]["forbidden"] is True
    assert by[5]["forbidden"] is False and by[13]["forbidden"] is False
    snap_low = fake_snapshot(ulv=6)
    rows_low = {r["index"]: r for r in mod.shop_overview(items, snap_low)}
    assert rows_low[4]["unlocked"] is False and rows_low[2]["unlocked"] is True
    opt, err = mod.resolve_option(items[0], "#3")
    assert err is None and opt["ident"] == "petopen:7001"
    opt, err = mod.resolve_option(items[0], "[灵初]薄暮夙夜·末炎")
    assert err is None and opt["ident"] == "petopen:7067"
    opt, err = mod.resolve_option(items[0], "#99")
    assert opt is None and "越界" in err
    print("  ok  商店总览、剩余限购、联盟解锁与任选解析")


def test_apply_gate_offline():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        try:
            mod.main(["--apply", "--pick", "2:petId=218", "--out", out])
        except SystemExit as e:
            assert "--user-said" in str(e)
        else:
            raise AssertionError("--apply 缺少 --user-said 应在连接游戏前退出")
        try:
            mod.main(["--apply", "--user-said", "去换", "--pick", "2:petId=218", "--out", out])
        except SystemExit as e:
            assert "--task" in str(e)
        else:
            raise AssertionError("--apply 缺少 --task 应在连接游戏前退出")
    print("  ok  --apply 写入门禁：缺 --user-said / --task 在连接游戏前拒绝")


def test_guard_wrappers_call_package_directly():
    mod = load_mod()
    from aoqi import op_guard
    calls = []
    orig_load = op_guard.load_task
    orig_validate = op_guard.validate_exchange_confirmation
    orig_step = op_guard.check_surface
    op_guard.load_task = lambda path: calls.append(("load", path)) or {"kind": "select"}
    op_guard.validate_exchange_confirmation = lambda task, said: calls.append(("validate", task, said))
    op_guard.check_surface = lambda task, surface: calls.append(("step", task, surface))
    try:
        mod.guard_check("/tmp/task.json", "确认兑换2:测试")
        mod.guard_step("/tmp/task.json", "联盟商店兑换：2:测试")
        try:
            def reject(task, surface):
                raise op_guard.GuardError("选项未确认")
            op_guard.check_surface = reject
            try:
                mod.guard_step("/tmp/task.json", "联盟商店兑换：2:测试")
            except SystemExit as exc:
                assert "操作门禁未通过（联盟商店兑换：2:测试）：门禁拦截：选项未确认" in str(exc)
            else:
                raise AssertionError("门禁拒绝必须以 SystemExit 中止")
        finally:
            op_guard.check_surface = orig_step
    finally:
        op_guard.load_task = orig_load
        op_guard.validate_exchange_confirmation = orig_validate
        op_guard.check_surface = orig_step
    assert calls[0] == ("load", "/tmp/task.json")
    assert calls[1][0] == "validate" and calls[1][2] == "确认兑换2:测试"
    assert calls[2] == ("load", "/tmp/task.json")
    assert calls[3][0] == "step" and calls[3][2] == "联盟商店兑换：2:测试"
    print("  ok  guard_check/guard_step 直接复用 aoqi.op_guard")


def test_postwrite_refresh_status_and_strict_exit():
    mod = load_mod()
    ok_result = {"ownedRefreshAfter": {"ok": True, "source": "postwrite"}}
    fields = mod.attach_refresh_status(ok_result, True, True)
    assert fields == {
        "ownedRefreshAfter": {"ok": True, "source": "postwrite"},
        "cacheStale": False, "warnings": [], "strictRefresh": True,
    }
    assert ok_result["cacheStale"] is False and ok_result["warnings"] == []
    bad_result = {"ownedRefreshAfter": {"ok": False, "error": "timeout"}}
    fields = mod.attach_refresh_status(bad_result, True, True)
    assert fields["cacheStale"] is True and fields["strictRefresh"] is True
    assert fields["warnings"] == ["写后拥有缓存刷新失败：timeout"]
    assert bad_result["cacheStale"] is True
    # 只读预览未尝试写后刷新：不能误报 cacheStale
    ro_result = {"ownedRefreshAfter": None}
    fields = mod.attach_refresh_status(ro_result, False, True)
    assert fields["cacheStale"] is False and fields["warnings"] == []
    assert mod.result_exit_code(True, True, False) == 0
    assert mod.result_exit_code(True, True, True) == 3
    assert mod.result_exit_code(False, True, True) == 2
    assert mod.result_exit_code(True, False, True) == 0
    src = open(os.path.join(ROOT, "scripts", "aoqi-league-shop.py"), encoding="utf-8").read()
    src += open(os.path.join(ROOT, "aoqi", "league_shop_templates.py"), encoding="utf-8").read()
    assert 'result["writeAttempted"]' in src and 'result["ambiguousWrite"]' in src
    assert '"writeAttempted": write_attempted' in src and '"ambiguousWrite": write_ambiguous' in src
    assert 'row_out["ambiguousWrite"]' in src and 'row_out["ambiguous"]' in src
    assert 'if (out.ambiguous && out.ok)' in src
    assert 'out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;' in src
    assert 'write_uncertainty_warnings(write_counts)' in src
    assert 'result["ambiguousPendingWrite"]' in src and 'result["verifiedByReadback"]' in src
    print("  ok  写后拥有缓存刷新失败汇总、cacheStale 与 --strict-refresh 退出码")


def test_plan_blocks_duplicate_predecessor_instance():
    mod = load_mod()
    from aoqi import league_shop as lg_pkg
    items = mod.load_shop_config()
    bi0 = {"ml": 0, "pv": {"pl": [{"pg": False, "po": False}] * 6}}
    bi1 = {"ml": 0, "pv": {"pl": [{"pg": False, "po": False}] * 2}}
    snap = fake_snapshot(bi={"bi0": bi0, "bi1": bi1})
    orig = lg_pkg.shop_pet_choice_meta

    def shared_pred(opt, pack, warehouse):
        race = int(opt.get("raceId") or 0)
        return ({"kind": "PetOpen", "raceId": race, "targetName": opt.get("label") or str(race),
                 "evoType": 3, "evi": 768, "prereqRaces": [5289], "directNew": False, "ch": 1,
                 "pi": 881, "predId": 881, "predRaceId": 5289, "predName": "识海学神·帝一鸣",
                 "predLevel": 120, "predBag": "pack", "needsMoveToBag": False}, None)

    lg_pkg.shop_pet_choice_meta = shared_pred
    try:
        plan = mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7001", "1:opt=petopen:7274"]), snap)
        assert plan["rows"][0].get("blockedReason") is None
        assert "前置实例 id=881" in plan["rows"][1]["blockedReason"]
        assert plan["canApply"] is False
    finally:
        lg_pkg.shop_pet_choice_meta = orig
    print("  ok  联盟商店计划拒绝两项共用同一前置实例")


def test_plan_blocks_duplicate_target_race():
    mod = load_mod()
    from aoqi import league_shop as lg_pkg
    items = mod.load_shop_config()
    bi0 = {"ml": 0, "pv": {"pl": [{"pg": False, "po": False}] * 6}}
    bi1 = {"ml": 0, "pv": {"pl": [{"pg": False, "po": False}] * 2}}
    snap = fake_snapshot(bi={"bi0": bi0, "bi1": bi1})
    orig = lg_pkg.shop_pet_choice_meta
    counter = {"n": 881}

    def duplicate_target(opt, pack, warehouse):
        counter["n"] += 1
        return ({"kind": "PetOpen", "raceId": 7001, "targetName": "终答学神·帝一鸣",
                 "evoType": 3, "evi": 768, "prereqRaces": [5289], "directNew": False, "ch": 1,
                 "pi": counter["n"], "predId": counter["n"], "predRaceId": 5289,
                 "predName": "识海学神·帝一鸣", "predLevel": 120, "predBag": "pack",
                 "needsMoveToBag": False}, None)

    lg_pkg.shop_pet_choice_meta = duplicate_target
    try:
        plan = mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7001", "1:opt=petopen:7274"]), snap)
        assert plan["rows"][0].get("blockedReason") is None
        assert "目标精灵 raceId=7001" in plan["rows"][1]["blockedReason"]
        assert plan["canApply"] is False
    finally:
        lg_pkg.shop_pet_choice_meta = orig
    print("  ok  联盟商店计划拒绝两项重复获取同一目标精灵")


def test_choice_pet_plan_and_apply_chains_evolution():
    mod = load_mod()
    items = mod.load_shop_config()
    bi0 = {"ml": 0, "pv": {"pl": [
        {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
        {"pg": True, "po": True}, {"pg": True, "po": True}, {"pg": False, "po": False},
    ]}}
    snap = fake_snapshot(bi={"bi0": bi0})
    plan = mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7001"]), snap)
    assert plan["canApply"] is True and plan["rows"][0]["action"] == "buy_then_evolve"
    pc = plan["rows"][0]["petChoice"]
    assert pc["raceId"] == 7001 and pc["directNew"] is True and pc["pi"] == -1 and pc["evi"] == 768
    js = mod.build_buy_js(plan["rows"][0], items)
    assert '"optionKind":"PetOpen"' in js and '"choicePetRace":7001' in js
    assert '"choiceDirectNew":true' in js and "写前目标精灵已拥有 raceId=" in js
    assert "写前已拥有进化前置 raceId=" in js

    class FakeClient:
        def __init__(self):
            self.calls = []

        def eval(self, js):
            m = re.search(r"const cfg = (\{.*?\});", js)
            assert m, js[:200]
            cfg = json.loads(m.group(1))
            if "sendPet2Package" in js:
                return {"ok": True, "moved": True, "predInPack": True, "errors": []}
            if "1022_1" in js:
                self.calls.append(cfg)
                return {"ok": True, "sent": True, "response": {"r": 1}, "errors": [], "warnings": [],
                        "writeAttempted": 1, "writeOk": 1, "ambiguousWrite": 0,
                        "ambiguousConfirmedWrite": 0, "verifiedByReadback": False,
                        "targetFound": True, "predConsumed": True}
            raise AssertionError("unexpected js: " + js[:120])

    fc = FakeClient()
    out = mod.shop_apply_pet_choice(plan["rows"][0], fc, 1000, 0)
    assert out["ok"] is True and out["writeAttempted"] == 1
    assert fc.calls[0]["pi"] == -1 and fc.calls[0]["ch"] == 0 and fc.calls[0]["ri"] == 7001
    # 目标已拥有则阻断
    snap_own = fake_snapshot(bi={"bi0": bi0}, pets=[{"id": 901, "raceId": 7001, "name": "终答学神·帝一鸣", "level": 100, "bag": "pack"}])
    plan_own = mod.build_plan(items, mod.parse_picks(["0:opt=petopen:7001"]), snap_own)
    assert plan_own["canApply"] is False and "目标精灵已拥有" in plan_own["rows"][0]["blockedReason"]
    print("  ok  联盟商店任选 PetOpen 计划校验与购买后 1022_1 串接")


def test_config_strict_validation():
    mod = load_mod()
    td = tempfile.mkdtemp()
    def check_bad(filename, content):
        path = os.path.join(td, filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            mod.load_shop_config(path)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形配置：{filename}: {content}")
    check_bad("bad1.json", "[]")
    check_bad("bad2.json", '{"currency": "bad", "shopId": 6, "actId": 1792}')
    check_bad("bad3.json", '{"currency": {"type": 134, "id": 1}, "shopId": 6, "actId": 1792, "items": "bad"}')
    check_bad("bad4.json", '{"currency": {"type": 134, "id": 1}, "shopId": 6, "actId": 1792, "items": ["bad"]}')
    check_bad("bad5.json", '{"currency": {"type": 134, "id": 1}, "shopId": 6, "actId": 1792, "items": [{"serverId": 0, "cost": "bad", "limit": "2:1", "simpleParams": "Choice,|PetGain,1"}]}')
    check_bad("bad6.json", '{"currency": {"type": 134, "id": 1}, "shopId": 6, "actId": 1792, "items": [{"serverId": 0, "cost": "134:1:1", "limit": "2:1", "simpleParams": "Choice,|PetGain,1", "optionLabels": "bad"}]}')
    print("  ok  联盟商店配置畸形结构严格拒绝")


def test_malformed_snapshot_blocks_plan_and_js_strict():
    mod = load_mod()
    items = mod.load_shop_config()
    for key, value, needle in (("pack", [{"id": "bad", "raceId": 0}], "快照 pack[0].id"),
                               ("pack", [{"id": 1, "raceId": "bad"}], "快照 pack[0].raceId"),
                               ("warehouse", "bad", "快照 warehouse必须是列表")):
        snap = fake_snapshot()
        snap[key] = value
        plan = mod.build_plan(items, ["2:petId=218"], snap)
        assert plan["canApply"] is False and plan["rows"] == []
        assert any(needle in e for e in plan["errors"]), (needle, plan["errors"])
    read_js = mod.build_read_js(8000)
    assert "pack[' + idx + '] 精灵记录非法" in read_js
    assert ".filter((p) => p.id && p.raceId)" not in read_js
    assert "warehouse 返回不是数组" in read_js
    print("  ok  联盟商店畸形快照阻断计划与 JS 严格读取")


def main():
    test_config()
    test_parse_picks()
    test_config_strict_validation()
    test_malformed_snapshot_blocks_plan_and_js_strict()
    test_plan_source_and_yuanhun()
    test_plan_block_rules()
    test_build_js_and_payload_rules()
    test_shop_overview_and_option_resolve()
    test_plan_blocks_duplicate_predecessor_instance()
    test_plan_blocks_duplicate_target_race()
    test_choice_pet_plan_and_apply_chains_evolution()
    test_apply_gate_offline()
    test_guard_wrappers_call_package_directly()
    test_postwrite_refresh_status_and_strict_exit()
    print("aoqi-league-shop tests passed")


if __name__ == "__main__":
    main()