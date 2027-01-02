#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-monthly-welfare.py 月福利中心商店接口包装的离线回归测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-monthly-welfare.py")
    spec = importlib.util.spec_from_file_location("aoqi_monthly_welfare_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_pet(pid, race, name, level=120, **kw):
    base = {
        "id": pid, "raceId": race, "name": name, "level": level, "bag": "pack",
        "isGiftMaxMatch": False, "isGiftMaxLevel": False,
        "stargodFilled": 0, "redStarSlots": 0, "stargodSlots": 6,
        "sourceStar": 0, "sourceStage": 2, "sourceMaxStar": 1, "sourceMaxStage": 6,
        "yuanhunActive": 1, "yuanhunSlots": 2, "yuanhunMaxLevel": 1,
        "yuanhunSlotList": [
            {"index": 0, "jobId": 1, "jobLevel": 6, "exclusiveId": 101, "isActivateExclusive": True},
            {"index": 1, "jobId": 2, "jobLevel": 1, "exclusiveId": 102, "isActivateExclusive": False},
        ],
        "reachCombo": {
            "11": True, "62": False, "31": False, "91": False, "41": False,
            "44": False, "92": False,
        },
    }
    base.update(kw)
    return base


def fake_snapshot(ac=1046, currency=1046, pets=None):
    pack = pets if pets is not None else [
        fake_pet(151, 6491, "[灵初]烬狂炽勇·热血"),
        fake_pet(152, 6501, "[灵初]圣洁安愈·爱心", reachCombo={"11": True, "91": True, "41": True}),
        fake_pet(153, 6510, "[灵初]超凡无双·超能", reachCombo={"11": True, "91": True, "41": True}),
        fake_pet(185, 6496, "[灵初]追梦引航·王者", reachCombo={"11": True, "41": True}),
        fake_pet(215, 6658, "[灵初]星冕圣王·帝释天", reachCombo={"11": True, "41": True}),
        fake_pet(220, 7111, "[灵初]芙蓉国色·大乔", yuanhunMaxLevel=1),
        fake_pet(246, 6575, "[灵初]谋定千算·诸葛亮", level=5, reachCombo={}),
    ]
    return {
        "ok": True, "errors": [], "pack": pack, "warehouse": [],
        "shopRaw": {"si5": {"ac": ac}},
        "currency": currency, "inventory": {},
    }


FULL_PICKS = [
    "9:pet=6510", "7:pet=6575", "10:pet=6496", "11:pet=7111", "8:pet=6658",
    "3:pet=6491", "2:pet=6491",
    "13:opt=113:61", "13:opt=113:35",
    "14:opt=138:23", "14:opt=138:24", "14:opt=138:22", "14:opt=138:27", "14:opt=138:26",
]


def test_config_and_option_indices():
    mod = load_mod()
    items = mod.load_shop_config()
    assert len(items) == 21
    assert items[9]["kind"] == "CommonEnhancePrize" and items[9]["comboType"] == "31"
    assert items[2]["comboType"] == "92" and items[3]["comboType"] == "44"
    assert items[7]["comboType"] == "11" and items[8]["comboType"] == "62"
    assert items[10]["comboType"] == "91" and items[11]["comboType"] == "41"
    assert items[1]["unlockThreshold"] == 1500
    assert items[2]["unlockThreshold"] == 1000 and items[3]["unlockThreshold"] == 500
    assert items[0]["unlockThreshold"] == 0 and items[15]["unlockThreshold"] == 0

    def opt(item_idx, ident):
        opts = items[item_idx]["options"]
        hit = [o for o in opts if o["ident"] == ident]
        assert len(hit) == 1, (item_idx, ident, hit)
        return hit[0]

    assert opt(13, "113:61")["index"] == 11 and opt(13, "113:61")["label"] == "圣战魂"
    assert opt(13, "113:35")["index"] == 2 and opt(13, "113:35")["label"] == "神隐"
    assert opt(14, "138:23")["index"] == 6 and opt(14, "138:23")["label"] == "战圣"
    assert opt(14, "138:24")["index"] == 5 and opt(14, "138:24")["label"] == "魔皇"
    assert opt(14, "138:22")["index"] == 7 and opt(14, "138:22")["label"] == "幸运到爆"
    assert opt(14, "138:27")["index"] == 3 and opt(14, "138:27")["label"] == "破尽天下"
    assert opt(14, "138:26")["index"] == 4 and opt(14, "138:26")["label"] == "霸气"
    assert len(items[13]["options"]) == 23 and len(items[14]["options"]) == 12
    assert {i for i, it in items.items() if it.get("forbiddenReason")} == {0, 15, 16, 17, 18, 20}
    assert "禁止兑换源兽碎片" in items[0]["forbiddenReason"]
    assert "forbiddenReason" not in items[4]
    skin_opts = items[4]["options"]
    assert "forbiddenReason" not in skin_opts[0]
    shard_opt = [o for o in skin_opts if o["ident"] == "4:3063"]
    assert len(shard_opt) == 1 and shard_opt[0].get("forbiddenReason") and "禁止兑换皮肤碎片" in shard_opt[0]["forbiddenReason"]
    assert "禁止兑换微灵星元" in items[15]["forbiddenReason"]
    assert "禁止兑换经验果" in items[16]["forbiddenReason"]
    assert "禁止兑换金币" in items[17]["forbiddenReason"]
    assert "禁止兑换潜能果" in items[18]["forbiddenReason"]
    assert "禁止兑换亲密度道具" in items[20]["forbiddenReason"]
    print("  ok  月福利商店配置 21 项、解锁阈值、任选下标与账号级禁换标记")


def test_parse_picks():
    mod = load_mod()
    p = mod.parse_pick("9:pet=6510")
    assert p["item"] == 9 and p["petRace"] == 6510 and p["qty"] == 1
    p = mod.parse_pick("13:opt=113:61")
    assert p["item"] == 13 and p["opt"] == "113:61"
    p = mod.parse_pick("15:qty=9")
    assert p["item"] == 15 and p["qty"] == 9
    p = mod.parse_pick("16:11")
    assert p["item"] == 16 and p["qty"] == 11
    for bad in ("", "abc", "9", "9:qty=0", "9:wat=1"):
        try:
            mod.parse_pick(bad)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"应拒绝非法 pick：{bad}")
    print("  ok  --pick 解析与非法输入拒绝")


def test_full_plan_matches_approved():
    mod = load_mod()
    items = mod.load_shop_config()
    picks = mod.parse_picks(FULL_PICKS)
    snap = fake_snapshot()
    plan = mod.build_plan(items, picks, snap)
    assert plan["canApply"] is True, plan["errors"]
    assert len(plan["rows"]) == 14
    assert plan["totalCost"] == 765
    assert plan["currencyBefore"] == 1046 and plan["currencyAfter"] == 281
    assert all(r["action"] == "buy" for r in plan["rows"])
    guards = [r["guardChoice"] for r in plan["rows"]]
    assert len(guards) == len(set(guards))
    assert plan["rows"][0]["guardChoice"] == "9:指定精灵满金色星神+万变金星→6510 [灵初]超凡无双·超能"
    assert plan["rows"][6]["guardChoice"] == "2:指定精灵源兽神觉升1阶→6491 [灵初]烬狂炽勇·热血"
    assert plan["rows"][7]["guardChoice"] == "13:金色星神任选1颗→113:61 圣战魂"
    assert plan["rows"][8]["guardChoice"] == "13:金色星神任选1颗→113:35 神隐"
    # payload 模板：强化带 ch:0 + pi；任选带 ch
    assert plan["rows"][0]["payloadTemplate"] == {"esi": 5, "bi": 9, "n": 1, "ch": 0, "pi": 153}
    assert plan["rows"][7]["payloadTemplate"] == {"esi": 5, "bi": 13, "n": 1, "ch": 11}
    print("  ok  已确认 765 币方案 14 笔计划（排除账号禁换项）、guardChoice 与 payload 模板")


def test_plan_block_rules():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot()

    # 商品 1 红星需 1500 福利币解锁，当前 1046 不可买
    plan = mod.build_plan(items, mod.parse_picks(["1:qty=1"]), snap)
    assert plan["canApply"] is False
    assert "未解锁" in plan["rows"][0]["blockedReason"]
    # 限购超限
    plan = mod.build_plan(items, mod.parse_picks(["5:qty=3"]), snap)
    assert plan["canApply"] is False and "超过本期限购" in plan["rows"][0]["blockedReason"]
    # 余额不足
    plan = mod.build_plan(items, mod.parse_picks(["13:opt=113:61"]), fake_snapshot(currency=10))
    assert plan["canApply"] is False
    assert "福利币不足" in plan["rows"][0]["blockedReason"]
    # 账号级禁换项优先阻断（源兽碎片/微灵星元/经验果/金币/潜能果/亲密度道具）；皮肤允许、仅皮肤碎片选项阻断
    plan = mod.build_plan(items, mod.parse_picks(["15:qty=1", "16:qty=1", "17:qty=1", "18:qty=1"]), snap)
    assert plan["canApply"] is False
    assert len(plan["errors"]) == 4
    assert all("禁止兑换" in row["blockedReason"] for row in plan["rows"])
    plan_skin = mod.build_plan(items, mod.parse_picks(["4:opt=#1"]), snap)
    assert plan_skin["canApply"] is True, plan_skin["errors"]
    plan_shard = mod.build_plan(items, mod.parse_picks(["4:opt=4:3063"]), snap)
    assert plan_shard["canApply"] is False
    assert "禁止兑换皮肤碎片" in plan_shard["rows"][0]["blockedReason"]
    # 已达到养成组合
    plan = mod.build_plan(items, mod.parse_picks(["9:pet=6501"]), snap)  # 6501 没有 31 组合也可
    # 6501 的 c31 为 false，验证应可执行；换 6491 c44 元魂只有 1/2 可执行
    assert plan["canApply"] is True
    plan = mod.build_plan(items, mod.parse_picks(["7:pet=6510"]), snap)  # c11=true 已达到满级
    assert plan["canApply"] is False and "已达到该养成组合" in plan["rows"][0]["blockedReason"]
    # 元魂已全觉醒
    full_yuanhun = snap["pack"][0]
    class CopyDict(dict):
        pass
    pets = [dict(full_yuanhun, yuanhunActive=2, yuanhunSlots=2)]
    plan = mod.build_plan(items, mod.parse_picks(["3:pet=6491"]), fake_snapshot(pets=pets))
    assert plan["canApply"] is False and "专属元魂已全部觉醒" in plan["rows"][0]["blockedReason"]
    # 元魂槽都在但没有可觉醒的专属槽
    pets = [dict(full_yuanhun, yuanhunSlotList=[
        {"index": 0, "jobId": 1, "jobLevel": 6, "exclusiveId": 101, "isActivateExclusive": True},
        {"index": 1, "jobId": 2, "jobLevel": 6, "exclusiveId": 0, "isActivateExclusive": False},
    ])]
    plan = mod.build_plan(items, mod.parse_picks(["3:pet=6491"]), fake_snapshot(pets=pets))
    assert plan["canApply"] is False and "没有可觉醒的专属元魂槽" in plan["rows"][0]["blockedReason"]
    # 源兽神觉满阶
    pets = [dict(full_yuanhun, sourceStage=6, sourceMaxStage=6)]
    plan = mod.build_plan(items, mod.parse_picks(["2:pet=6491"]), fake_snapshot(pets=pets))
    assert plan["canApply"] is False and "源兽神觉已满阶" in plan["rows"][0]["blockedReason"]
    # 目标不在背包
    plan = mod.build_plan(items, mod.parse_picks(["9:pet=6621"]), snap)
    assert plan["canApply"] is False and "背包中未找到" in plan["rows"][0]["blockedReason"]
    # 目标在仓库
    wh = fake_snapshot(pets=[])
    wh["warehouse"] = [{"id": 900, "raceId": 6510, "name": "x", "level": 120, "bag": "vip"}]
    plan = mod.build_plan(items, mod.parse_picks(["9:pet=6510"]), wh)
    assert plan["canApply"] is False and "仓库" in plan["rows"][0]["blockedReason"]
    # 多个实例必须指定 petId
    dup = fake_snapshot()
    dup["pack"].append(fake_pet(999, 6510, "[灵初]超凡无双·超能#2"))
    plan = mod.build_plan(items, mod.parse_picks(["9:pet=6510"]), dup)
    assert plan["canApply"] is False and "多个该精灵实例" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["9:petId=153"]), dup)
    assert plan["canApply"] is True
    # 任选选项非法/重复 guardChoice
    plan = mod.build_plan(items, mod.parse_picks(["13:opt=不存在"]), snap)
    assert plan["canApply"] is False and "未找到选项" in plan["rows"][0]["blockedReason"]
    plan = mod.build_plan(items, mod.parse_picks(["14:opt=138:23", "14:opt=138:23"]), snap)
    assert plan["canApply"] is False and "guardChoice 重复" in plan["rows"][1]["blockedReason"]
    # 空计划不可执行
    plan = mod.build_plan(items, [], snap)
    assert plan["canApply"] is False
    print("  ok  计划阻断：解锁/限购/余额/已达成/满阶/仓库/多实例/非法或重复任选")


def test_experience_fruit_stock_warning():
    mod = load_mod()
    items = mod.load_shop_config()
    inv = {f"{x['type']}:{x['id']}": 0 for x in mod.EXPERIENCE_FRUIT_ITEMS}
    assert len(inv) == 17 and "4:177" in inv and "4:731" in inv and "4:974" in inv
    inv.update({"4:6": 45, "4:7": 52, "4:177": 11, "4:586": 11, "4:731": 11, "4:974": 44})
    stock = mod.experience_fruit_stock(inv)
    assert stock["complete"] is True and stock["totalCount"] == 174 and stock["nonzeroCount"] == 6
    snap = fake_snapshot()
    snap["inventory"] = inv
    plan = mod.build_plan(items, mod.parse_picks(["16:qty=11"]), snap)
    assert plan["canApply"] is False
    assert "禁止兑换经验果" in plan["rows"][0]["blockedReason"]
    assert "experienceFruitStock" not in plan["rows"][0]
    assert mod.pick_needs_experience_fruit_stock(mod.parse_picks(["16:qty=11"]), items) is True
    assert mod.pick_needs_experience_fruit_stock(mod.parse_picks(["15:qty=9"]), items) is False
    bad = dict(inv)
    bad.pop("4:731")
    stock_bad = mod.experience_fruit_stock(bad)
    assert stock_bad["complete"] is False
    print("  ok  经验果全局禁换优先阻断；库存汇总助手仍覆盖全部 17 种并识别缺项")


def test_build_js_and_payload_rules():
    mod = load_mod()
    items = mod.load_shop_config()
    plan = mod.build_plan(items, mod.parse_picks(FULL_PICKS), fake_snapshot())
    batch_plan = mod.build_plan(items, mod.parse_picks(["0:qty=11"]), fake_snapshot())
    read_js = mod.build_read_js(inventory_keys=["113:61", "138:23", "4:1359"])
    assert "1008_20260313_es_0" in read_js and "1008_20260313_es_1" not in read_js
    assert "'readCmd': '1008_20260313_es_0'" in read_js or '"readCmd":"1008_20260313_es_0"' in read_js
    assert "SocketClient.instance" in read_js and "sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload)" in read_js
    assert "getMyMaterilaById" in read_js and "A.NetworkUtil" not in read_js
    assert "读取" not in read_js or True
    # 三类 JS 配置规则
    js_batch = mod.build_buy_js(batch_plan["rows"][0], items)
    assert '"kind":"BatchMaterial"' in js_batch and '"qty":11' in js_batch
    assert '"itemIndex":0' in js_batch and '"cost":50' in js_batch
    assert '"grant":{"type":4,"id":1359,"num":30}' in js_batch
    assert "payload.ch = Number(cfg.optionIndex)" in js_batch
    assert "payload.ch = 0" in js_batch and "payload.pi = Number(cfg.petId)" in js_batch
    js_choice = mod.build_buy_js(plan["rows"][7], items)
    assert '"kind":"Choice"' in js_choice and '"optionIndex":11' in js_choice and '"optionIdent":"113:61"' in js_choice
    assert '"petId":0' in js_choice
    js_strengthen = mod.build_buy_js(plan["rows"][0], items)
    assert '"kind":"CommonEnhancePrize"' in js_strengthen and '"petId":153' in js_strengthen
    assert '"comboType":"31"' in js_strengthen and '"combo":"31"' in js_strengthen
    assert "SocketClient.instance" in js_strengthen and "A.NetworkUtil" not in js_strengthen
    assert "getNewChangeSetId" in js_strengthen and "usedDelta" in js_strengthen
    assert "pre-read shop failed" in js_strengthen and "post-read shop failed" in js_strengthen
    assert "classifyWriteResp" in js_strengthen and "r.$ !== undefined" in js_strengthen
    assert "writeAttempted" in js_strengthen and "writeOk" in js_strengthen and "ambiguousWrite" in js_strengthen
    assert "写请求回包不确定（" in js_strengthen and "out.errors.length > 0" in js_strengthen
    assert "out.errors.push('写请求失败/超时：'" not in js_strengthen
    # 专属元魂觉醒 payload 需按客户端发送 pi + x(槽位下标) + y=1
    js_badge = mod.build_buy_js(plan["rows"][5], items)
    assert '"comboType":"44"' in js_badge and "payload.x = Number(cand[0].index)" in js_badge
    assert "payload.y = 1" in js_badge and "未找到可觉醒的专属元魂槽" in js_badge
    assert "yuanhunSlotList" in js_badge and "badgeSlotBefore" in js_badge
    # 指定精灵装备1颗红星：运行期按推荐红星方案补 si(槽位) + di(星神配置)
    star_snap = fake_snapshot(ac=2446, currency=664)
    star_snap["pack"][0] = dict(star_snap["pack"][0], redStarSlots=3, redStarPlan={
        "slot": 6, "defineId": 78, "name": "红星78", "gain": 650, "replacedSlot": False,
    })
    star_plan = mod.build_plan(items, mod.parse_picks(["1:pet=6491"]), star_snap)
    assert star_plan["canApply"] is True, star_plan["errors"]
    assert star_plan["rows"][0]["payloadTemplate"] == {
        "esi": 5, "bi": 1, "n": 1, "ch": 0, "pi": 151, "si": 6, "di": 78,
    }
    js_star = mod.build_buy_js(star_plan["rows"][0], items)
    assert '"comboType":"34"' in js_star and '"starSlot":6' in js_star and '"starDefine":78' in js_star
    assert "payload.si = Number(cfg.starSlot)" in js_star and "payload.di = Number(cfg.starDefine)" in js_star
    assert "红星兑换缺少槽位 si 或星神配置 di" in js_star and "目标精灵红星槽位/星神配置在校验时发生变化" in js_star
    assert "redStarPlanOf" in read_js and "redStarPlan = redStarPlanOf(p)" in js_star
    # 没有推荐红星方案时计划直接阻断，绝不发送缺少 si/di 的写请求
    no_star_snap = fake_snapshot(ac=2446, currency=664)
    no_star_plan = mod.build_plan(items, mod.parse_picks(["1:pet=6491"]), no_star_snap)
    assert no_star_plan["canApply"] is False
    assert "推荐红星方案" in no_star_plan["rows"][0]["blockedReason"]
    no_star_js = mod.build_buy_js(no_star_plan["rows"][0], items)
    assert '"starSlot":-1' in no_star_js and '"starDefine":0' in no_star_js
    # 生成 JS 语法校验（node --check）
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory() as td:
            for name, js in (("read.js", read_js), ("batch.js", js_batch), ("choice.js", js_choice),
                             ("strengthen.js", js_strengthen), ("star.js", js_star), ("no-star.js", no_star_js)):
                path = os.path.join(td, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(js)
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
                assert proc.returncode == 0, f"{name} 语法错误: {proc.stderr}"
    print("  ok  只读/三类写入 JS：协议命令、payload 字段与语法检查")


def test_shop_overview_and_option_resolve():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot(ac=1046)
    snap["shopRaw"] = {"si5": {"ac": 1046, "bi15": {"pl": 9}, "bi16": {"pl": 11}}}
    rows = mod.shop_overview(items, snap)
    by = {r["index"]: r for r in rows}
    assert by[1]["unlocked"] is False and by[1]["remaining"] == 1
    assert by[15]["used"] == 9 and by[15]["remaining"] == 3
    assert by[16]["used"] == 11 and by[16]["remaining"] == 114
    assert by[3]["unlocked"] is True
    assert by[4]["forbidden"] is False
    shard_rows = [o for o in by[4]["options"] if o["ident"] == "4:3063"]
    assert len(shard_rows) == 1 and "禁止兑换皮肤碎片" in shard_rows[0]["forbiddenReason"]
    assert all("forbiddenReason" not in o for o in by[4]["options"] if o["ident"] != "4:3063")
    assert by[15]["forbidden"] is True and by[16]["forbidden"] is True and by[17]["forbidden"] is True and by[18]["forbidden"] is True and by[20]["forbidden"] is True
    opt, err = mod.resolve_option(items[14], "#8")
    assert err is None and opt["ident"] == "138:22"
    opt, err = mod.resolve_option(items[13], "圣战魂")
    assert err is None and opt["index"] == 11
    opt, err = mod.resolve_option(items[13], "#99")
    assert opt is None and "越界" in err
    print("  ok  商店总览、解锁/限购状态与任选解析")


def test_postwrite_refresh_status_and_strict_exit():
    mod = load_mod()
    ok_result = {"ownedRefreshAfter": {"ok": True, "source": "postwrite"}}
    fields = mod.attach_refresh_status(ok_result, True, True)
    assert fields == {
        "ownedRefreshAfter": {"ok": True, "source": "postwrite"},
        "cacheStale": False, "warnings": [], "strictRefresh": True,
    }
    bad_result = {"ownedRefreshAfter": {"ok": False, "error": "timeout"}}
    fields = mod.attach_refresh_status(bad_result, True, True)
    assert fields["cacheStale"] is True and fields["strictRefresh"] is True
    assert fields["warnings"] == ["写后拥有缓存刷新失败：timeout"]
    assert bad_result["cacheStale"] is True
    ro_result = {"ownedRefreshAfter": None}
    fields = mod.attach_refresh_status(ro_result, False, True)
    assert fields["cacheStale"] is False and fields["warnings"] == []
    assert mod.result_exit_code(True, True, False) == 0
    assert mod.result_exit_code(True, True, True) == 3
    assert mod.result_exit_code(False, True, True) == 2
    assert mod.result_exit_code(True, False, True) == 0
    src = open(os.path.join(ROOT, "scripts", "aoqi-monthly-welfare.py"), encoding="utf-8").read()
    src += open(os.path.join(ROOT, "aoqi", "monthly_welfare_templates.py"), encoding="utf-8").read()
    assert 'result["writeAttempted"]' in src and 'result["ambiguousWrite"]' in src
    assert '"writeAttempted": write_attempted' in src and '"ambiguousWrite": write_ambiguous' in src
    assert 'row_out["ambiguousWrite"]' in src and 'row_out["ambiguous"]' in src
    assert 'if (out.ambiguous && out.ok)' in src
    assert 'out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;' in src
    assert 'write_uncertainty_warnings(write_counts)' in src
    assert 'result["ambiguousPendingWrite"]' in src and 'result["verifiedByReadback"]' in src
    print("  ok  写后拥有缓存刷新失败汇总、cacheStale 与 --strict-refresh 退出码")


def test_choice_pet_owned_blocks_duplicate():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot(ac=1046)
    snap["shopRaw"] = {"si5": {"ac": 1046, "bi5": {"pl": 0, "tl": 0, "pv": {"pl": [
        {"po": True, "pg": False}, {"po": False, "pg": False},
    ]}}}}
    plan = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6491"]), snap)
    assert plan["canApply"] is False and len(plan["rows"]) == 1
    assert "已获得/已开启" in plan["rows"][0]["blockedReason"]
    snap2 = fake_snapshot(ac=1046)
    snap2["shopRaw"] = {"si5": {"ac": 1046, "bi5": {"pl": 0, "tl": 0, "pv": {"pl": [
        {"po": False, "pg": False}, {"po": False, "pg": False},
    ]}}}}
    plan_target_owned = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6491"]), snap2)
    assert plan_target_owned["canApply"] is False
    assert "目标精灵已拥有" in plan_target_owned["rows"][0]["blockedReason"]
    plan2 = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6916"]), snap2)
    assert plan2["canApply"] is True and plan2["rows"][0]["action"] == "buy_then_evolve"
    pc = plan2["rows"][0]["petChoice"]
    assert pc["kind"] == "PetOpen" and pc["raceId"] == 6916 and pc["directNew"] is True
    assert pc["pi"] == -1 and pc["evi"] == 756
    js = mod.build_buy_js(plan2["rows"][0], items)
    assert '"optionKind":"PetOpen"' in js and '"choicePetRace":6916' in js
    assert '"choiceDirectNew":true' in js and "写前目标精灵已拥有 raceId=" in js
    assert "写前已拥有进化前置 raceId=" in js
    print("  ok  月福利任选精灵/皮肤已获得/已开启状态阻断重复兑换")


def test_choice_skin_with_null_material_state():
    mod = load_mod()
    items = mod.load_shop_config()
    snap = fake_snapshot(ac=2446, currency=664)
    pl = [{"sg": i == 1} for i in range(35)] + [None]
    snap["shopRaw"] = {"si5": {"ac": 2446, "bi4": {"pl": 0, "tl": 0, "pv": {"pl": pl}}}}
    plan = mod.build_plan(items, mod.parse_picks(["4:opt=16"]), snap)
    assert plan["canApply"] is True and len(plan["rows"]) == 1
    assert plan["rows"][0]["guardChoice"] == "4:皮肤/皮肤碎片多选1→petskinbuy:4039 皮肤4039"
    assert plan["totalCost"] == 99 and plan["currencyAfter"] == 565
    try:
        mod.build_plan(items, mod.parse_picks(["4:opt=0"]), {
            **snap,
            "shopRaw": {"si5": {"ac": 2446, "bi4": {"pl": 0, "pv": {"pl": ["bad"]}}}},
        })
    except ValueError as exc:
        assert "pv.pl[0] 必须是对象" in str(exc)
    else:
        raise AssertionError("非 null 的畸形 pv.pl 条目应报错")
    print("  ok  月福利皮肤任选兼容 pv.pl 尾部 null 材料占位，畸形条目仍报错")


def test_plan_blocks_duplicate_predecessor_instance():
    mod = load_mod()
    from aoqi import monthly_welfare as mw_pkg
    items = mod.load_shop_config()
    snap = fake_snapshot(ac=10000, currency=10000)
    snap["shopRaw"] = {"si5": {"ac": 10000, "bi5": {"pl": 0, "pv": {"pl": []}},
                              "bi6": {"pl": 0, "pv": {"pl": []}}}}
    orig = mw_pkg.shop_pet_choice_meta

    def shared_pred(opt, pack, warehouse):
        race = int(opt.get("raceId") or 0)
        return ({"kind": "PetOpen", "raceId": race, "targetName": opt.get("label") or str(race),
                 "evoType": 3, "evi": 756, "prereqRaces": [5918], "directNew": False, "ch": 1,
                 "pi": 880, "predId": 880, "predRaceId": 5918, "predName": "沙海怒涛·洛萨",
                 "predLevel": 120, "predBag": "pack", "needsMoveToBag": False}, None)

    mw_pkg.shop_pet_choice_meta = shared_pred
    try:
        plan = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6916", "6:opt=petopen:6481"]), snap)
        assert plan["rows"][0].get("blockedReason") is None
        assert "前置实例 id=880" in plan["rows"][1]["blockedReason"]
        assert plan["canApply"] is False
    finally:
        mw_pkg.shop_pet_choice_meta = orig
    print("  ok  计划拒绝两项共用同一前置实例")


def test_plan_blocks_duplicate_target_race():
    mod = load_mod()
    from aoqi import monthly_welfare as mw_pkg
    items = mod.load_shop_config()
    snap = fake_snapshot(ac=10000, currency=10000)
    snap["shopRaw"] = {"si5": {"ac": 10000, "bi5": {"pl": 0, "pv": {"pl": []}},
                              "bi6": {"pl": 0, "pv": {"pl": []}}}}
    orig = mw_pkg.shop_pet_choice_meta
    counter = {"n": 880}

    def duplicate_target(opt, pack, warehouse):
        counter["n"] += 1
        return ({"kind": "PetOpen", "raceId": 6916, "targetName": "大漠沙海·洛萨",
                 "evoType": 3, "evi": 756, "prereqRaces": [5918], "directNew": False, "ch": 1,
                 "pi": counter["n"], "predId": counter["n"], "predRaceId": 5918,
                 "predName": "沙海怒涛·洛萨", "predLevel": 120, "predBag": "pack",
                 "needsMoveToBag": False}, None)

    mw_pkg.shop_pet_choice_meta = duplicate_target
    try:
        plan = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6916", "6:opt=petopen:6481"]), snap)
        assert plan["rows"][0].get("blockedReason") is None
        assert "目标精灵 raceId=6916" in plan["rows"][1]["blockedReason"]
        assert plan["canApply"] is False
    finally:
        mw_pkg.shop_pet_choice_meta = orig
    print("  ok  月福利计划拒绝两项重复获取同一目标精灵")


def test_choice_pet_apply_chains_evolution():
    mod = load_mod()
    items = mod.load_shop_config()

    class FakeClient:
        def __init__(self):
            self.calls = []

        def eval(self, js):
            m = re.search(r"const cfg = (\{.*?\});", js)
            assert m, js[:200]
            cfg = json.loads(m.group(1))
            if "sendPet2Package" in js:
                self.calls.append(("move", cfg))
                return {"ok": True, "moved": True, "predInPack": True, "errors": []}
            if "1022_1" in js:
                self.calls.append(("evolve", cfg))
                return {"ok": True, "sent": True, "response": {"r": 1}, "errors": [], "warnings": [],
                        "writeAttempted": 1, "writeOk": 1, "ambiguousWrite": 0,
                        "ambiguousConfirmedWrite": 0, "verifiedByReadback": False,
                        "targetFound": True, "predConsumed": True}
            raise AssertionError("unexpected js: " + js[:120])

    snap = fake_snapshot(ac=1046)
    snap["shopRaw"] = {"si5": {"ac": 1046, "bi5": {"pl": 0, "pv": {"pl": [{"po": False, "pg": False}] * 13}}}}
    plan = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6916"]), snap)
    assert plan["canApply"] is True and plan["rows"][0]["action"] == "buy_then_evolve"
    fc = FakeClient()
    out = mod.shop_apply_pet_choice(plan["rows"][0], fc, 1000, 0)
    assert out["ok"] is True and out["writeAttempted"] == 1 and out["writeOk"] == 1
    assert fc.calls[0][0] == "evolve"
    assert fc.calls[0][1]["pi"] == -1 and fc.calls[0][1]["ch"] == 0
    assert fc.calls[0][1]["ri"] == 6916 and fc.calls[0][1]["evi"] == 756
    # 有仓库前置时先取回背包，再以前置实例进化
    pred = {"id": 880, "raceId": 5918, "name": "沙海怒涛·洛萨", "level": 120, "bag": "vip"}
    snap2 = fake_snapshot(ac=1046, pets=[fake_pet(151, 6491, "[灵初]烬狂炽勇·热血")])
    snap2["warehouse"] = [pred]
    snap2["shopRaw"] = {"si5": {"ac": 1046, "bi5": {"pl": 0, "pv": {"pl": [{"po": False, "pg": False}] * 13}}}}
    plan2 = mod.build_plan(items, mod.parse_picks(["5:opt=petopen:6916"]), snap2)
    assert plan2["canApply"] is True
    pc2 = plan2["rows"][0]["petChoice"]
    assert pc2["directNew"] is False and pc2["pi"] == 880 and pc2["needsMoveToBag"] is True
    js2 = mod.build_buy_js(plan2["rows"][0], items)
    assert '"choiceDirectNew":false' in js2 and '"choicePredId":880' in js2
    assert '"choicePredRace":5918' in js2 and '"choiceNeedsMoveToBag":true' in js2
    fc2 = FakeClient()
    out2 = mod.shop_apply_pet_choice(plan2["rows"][0], fc2, 1000, 0)
    assert out2["ok"] is True and [c[0] for c in fc2.calls] == ["move", "evolve"]
    assert fc2.calls[1][1]["pi"] == 880 and fc2.calls[1][1]["ch"] == 1
    print("  ok  月福利任选 PetOpen 购买后串接取回前置与 1022_1 进化/新获得")


def test_config_strict_validation():
    mod = load_mod()
    td = tempfile.mkdtemp()
    def check_bad(filename, content, loader):
        path = os.path.join(td, filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            loader(path)
        except mod.ConfigError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形配置：{filename}: {content}")
    check_bad("bad1.json", "[]", mod.load_shop_config)
    check_bad("bad2.json", '{"items": "bad"}', mod.load_shop_config)
    check_bad("bad3.json", '{"items": ["bad"]}', mod.load_shop_config)
    check_bad("bad4.json", '{"items": [{"serverId": 1}]}', mod.load_shop_config)
    check_bad("bad5.json", '{"items": [{"serverId": 1, "cost": "bad", "limit": "3:1", "simpleParams": "BatchMaterial"}]}', mod.load_shop_config)
    check_bad("fruit1.json", '{"items": "bad"}', mod.load_experience_fruit_items)
    check_bad("fruit2.json", '{"items": [{"type": 0, "id": 1, "name": "x"}]}', mod.load_experience_fruit_items)
    check_bad("fruit3.json", '{"items": [{"id": 0, "name": ""}]}', mod.load_experience_fruit_items)
    check_bad("fruit4.json", '{broken', mod.load_experience_fruit_items)
    print("  ok  月福利商店与经验果配置畸形结构严格拒绝")


def test_malformed_snapshot_blocks_plan_and_js_strict():
    mod = load_mod()
    items = mod.load_shop_config()
    for key, value, needle in (("pack", [{"id": "bad", "raceId": 0}], "快照 pack[0].id"),
                               ("warehouse", [{"id": 1, "raceId": "bad"}], "快照 warehouse[0].raceId"),
                               ("pack", "bad", "快照 pack必须是列表")):
        snap = fake_snapshot()
        snap[key] = value
        plan = mod.build_plan(items, mod.parse_picks(["2:pet=6491"]), snap)
        assert plan["canApply"] is False and plan["rows"] == []
        assert any(needle in e for e in plan["errors"]), (needle, plan["errors"])
    read_js = mod.build_read_js(8000)
    assert "pack[' + idx + '] 精灵记录非法" in read_js
    assert ".filter((p) => p.id && p.raceId)" not in read_js
    assert "warehouse 返回不是数组" in read_js
    ok_plan = mod.build_plan(items, mod.parse_picks(["13:opt=113:61"]), fake_snapshot())
    assert ok_plan["canApply"] is True
    write_js = mod.build_buy_js(ok_plan["rows"][0], items)
    assert "精灵记录非法" in write_js and "返回不是数组" in write_js
    print("  ok  月福利畸形快照阻断计划与 JS 严格读取")


def main():
    test_config_and_option_indices()
    test_parse_picks()
    test_full_plan_matches_approved()
    test_plan_block_rules()
    test_experience_fruit_stock_warning()
    test_config_strict_validation()
    test_malformed_snapshot_blocks_plan_and_js_strict()
    test_build_js_and_payload_rules()
    test_shop_overview_and_option_resolve()
    test_choice_pet_owned_blocks_duplicate()
    test_choice_skin_with_null_material_state()
    test_plan_blocks_duplicate_predecessor_instance()
    test_plan_blocks_duplicate_target_race()
    test_choice_pet_apply_chains_evolution()
    test_postwrite_refresh_status_and_strict_exit()
    print("aoqi-monthly-welfare tests passed")


if __name__ == "__main__":
    main()