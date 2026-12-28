#!/usr/bin/env python3
"""aoqi-activity.py 活动领取包装的规则、开关与汇总逻辑离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-activity.py")
    spec = importlib.util.spec_from_file_location("aoqi_activity_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rules_sanity():
    mod = load_mod()
    ids = [t["id"] for t in mod.FDG_TASKS]
    assert len(ids) == 50 and len(set(ids)) == 50
    assert set(ids) == set(range(1, 53)) - {46, 47}
    assert sorted(t["id"] for t in mod.FDG_TASKS if t["disabled"]) == [2, 17, 21, 40, 45]
    assert sorted(set(t["tab"] for t in mod.FDG_TASKS)) == [1, 2, 3, 4, 5]
    assert [p["bi"] for p in mod.BILI_PRIZES] == [0, 1, 2, 3, 4]
    assert [p["need"] for p in mod.BILI_PRIZES] == [360000, 363000, 366000, 369000, 372000]
    login = {r["day"]: r for r in mod.REBACK_LOGIN_RULES}
    assert len(login) == 14
    assert login[3]["choice"] is True and login[3]["desc"] == "指定精灵神运极品"
    assert login[2]["choice"] is False and login[8]["choice"] is False
    collect = mod.REBACK_COLLECT_RULES[4]
    assert len(collect) == 16
    assert collect[9]["need"] == 300 and collect[14]["need"] == 450 and collect[15]["need"] == 480
    assert "reback-task" in mod.SUPPORTED
    tasks = mod.REBACK_TASK_RULES_LV4
    assert len(tasks) == 164
    assert [(t["type"], t["index"], t["need"], t["desc"]) for t in tasks if t["type"] == 0][:2] == [
        (0, 0, 1, "登录1天"), (0, 1, 2, "登录2天"),
    ]
    assert next(t for t in tasks if t["type"] == 6 and t["index"] == 19)["desc"] == "获得排位奖章2400个"
    assert next(t for t in tasks if t["type"] == 9 and t["index"] == 19)["need"] == 2000
    assert next(t for t in tasks if t["type"] == 6 and t["index"] == 0)["reward"] == "1:65#2:45"
    pets = {p["index"]: p for p in mod.REBACK_EXCHANGE_PETS_LV4}
    assert len(pets) == 39 and 163 not in pets
    assert pets[162]["name"] == "SSS精灵任选" and pets[162]["cost"] == 800 and pets[162]["choice"] is True
    assert pets[156]["cost"] == 420 and pets[195]["cost"] == 200
    assert mod.REBACK_EXCHANGE_SHOP_ID == 11 and mod.REBACK_DAIBI_NAMES[2] == "回归精灵币"
    assert mod.QJFK_ACT_ID == 5920 and len(mod.QJFK_REWARDS) == 6
    assert [r["cost"] for r in mod.QJFK_REWARDS] == [2000] * 6
    for idx in (2, 5):
        assert [o["rewardType"] for o in mod.QJFK_REWARDS[idx]["options"]] == ["Strengthen", "Strengthen"]
    assert len(mod.QJFK_PUT_RACE_IDS) == 79 and len(set(mod.QJFK_PUT_RACE_IDS)) == 79
    assert 7067 in mod.QJFK_PUT_RACE_IDS and 7115 in mod.QJFK_PUT_RACE_IDS
    assert mod.YP_DRAW_ACT_ID == 5906 and mod.YP_DRAW_RECEIVE_BI == 4
    assert [r["index"] for r in mod.YP_DRAW_REWARDS] == list(range(1, 8))
    assert mod.YP_FORGE_ACT_ID == 5930 and len(mod.YP_FORGE_REWARDS) == 8
    assert mod.YP_PREORDER_ACT_ID == 5942 and len(mod.YP_PREORDER_ROUNDS) == 2
    assert mod.YP_PREORDER_ROUNDS[1]["bonusIds"] == [5, 6, 7, 8]
    assert len(mod.YP_PREORDER_NAMES) == 4
    for name in ("yp-draw", "yp-forge", "yp-preorder"):
        assert name in mod.SUPPORTED
    print("  ok  活动规则常量与红点快照一致")


def test_build_js_switches():
    mod = load_mod()
    preview = mod.build_activity_js(["fiveday", "bilibili", "reback-login", "reback-collect", "reback-task"], False, 1050, 8000)
    assert '"apply":false' in preview or '"apply": false' in preview
    for cmd in (
        "1008_20211105_fdt_0", "1008_20211105_fdt_1", "1019_0", "1019_1",
        "1039_0_0", "1039_0_1", "1039_2_0", "1039_2_1",
        "1039_3_0", "1039_3_1", "1008_20260313_es_2",
    ):
        assert cmd in preview
    assert "runRebackTask" in preview and "rebackExchangePets" in preview
    assert "exchangeablePets" in preview and "rExchangeRead" in preview
    assert "rebackExchangeGoods" in preview and "exchangeableGoods" in preview
    assert "指定精灵满级" in preview and "金币*7000" in preview
    assert "1039_1_" not in preview and "1019_3" not in preview
    assert "needsSelect" in preview and "A.ActUtil.getNewChangeSetId" in preview
    assert "throttleMs" in preview and "const APPLY = !!cfg.apply" in preview
    assert "runRebackSelect" in preview and "checkPetIsReachCombo" in preview
    assert "StrengthenComboItem" in preview
    assert "runQjfk" in preview and "runQjfkSelect" in preview
    assert "5920" in preview and "qjfkRewards" in preview
    assert "runYpDraw" in preview and "runYpForge" in preview and "runYpPreorder" in preview
    assert "5906" in preview and "5930" in preview and "5942" in preview
    apply = mod.build_activity_js(["bilibili"], True, 1200, 9000)
    assert '"apply":true' in apply or '"apply": true' in apply
    assert '"activities":["bilibili"]' in apply or '"activities": ["bilibili"]' in apply
    assert "1200" in apply and "9000" in apply
    print("  ok  默认只读、显式 --apply、只包含固定奖励领取命令")


def test_parse_activities():
    mod = load_mod()
    assert mod.parse_activities(None) == mod.SUPPORTED
    assert mod.parse_activities("bilibili, fiveday，bilibili") == ["bilibili", "fiveday"]
    try:
        mod.parse_activities("draw")
    except SystemExit:
        pass
    else:
        raise AssertionError("未知活动应被拒绝")
    print("  ok  活动名解析与未知活动拒绝")


def test_select_constants_and_config():
    mod = load_mod()
    assert mod.REBACK_ENHANCE_COMBO == "11-91-31-62-41"
    assert set(mod.REBACK_ENHANCE_RULES) == {2, 9}
    assert mod.REBACK_ENHANCE_RULES[2]["day"] == 3 and mod.REBACK_ENHANCE_RULES[9]["day"] == 10
    assert len(mod.REBACK_ENHANCE_CANDIDATES) == 93
    assert len(set(mod.REBACK_ENHANCE_CANDIDATES)) == 93
    assert 7115 in mod.REBACK_ENHANCE_CANDIDATES
    # 未提供任何自选参数时不受影响
    assert mod.build_select_config(None, None, None, None, ["reback-login"], False) is None
    # 自选参数必须显式 --apply
    try:
        mod.build_select_config("/tmp/x.json", 2, "[灵初]业火虚无·伏妖", None, ["reback-login"], False)
    except SystemExit:
        pass
    else:
        raise AssertionError("自选参数缺少 --apply 应被拒绝")
    # 必须包含 reback-login
    try:
        mod.build_select_config("/tmp/x.json", 2, "[灵初]业火虚无·伏妖", None, ["fiveday"], True)
    except SystemExit:
        pass
    else:
        raise AssertionError("未包含 reback-login 应被拒绝")
    # 不支持的 index 应被拒绝
    open("/tmp/aoqi-test-select-task.json", "w").write("{}")
    try:
        mod.build_select_config("/tmp/aoqi-test-select-task.json", 1, "x", None, ["reback-login"], True)
    except SystemExit:
        pass
    else:
        raise AssertionError("未知自选 index 应被拒绝")
    # 门禁通过时生成配置（mock guard 调用）
    calls = []
    old_run = mod.subprocess.run
    class R:
        returncode = 0
        stdout = ""
        stderr = ""
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()
    mod.subprocess.run = fake_run
    try:
        cfg = mod.build_select_config("/tmp/aoqi-test-select-task.json", 2, "[灵初]业火虚无·伏妖", 7115, ["reback-login"], True)
    finally:
        mod.subprocess.run = old_run
    assert cfg["index"] == 2 and cfg["day"] == 3 and cfg["choice"] == "[灵初]业火虚无·伏妖"
    assert cfg["race"] == 7115 and len(cfg["candidates"]) == 93
    assert calls and calls[0][-2:] == ["--surface", "选TA：[灵初]业火虚无·伏妖"]
    js = mod.build_activity_js(["reback-login"], True, 1050, 8000, cfg)
    assert '"select":' in js and "7115" in js and "1039_0_1" in js
    # 年费团队送豪礼 Strengthen 自选配置
    mod.subprocess.run = fake_run
    try:
        qcfg = mod.build_qjfk_select_config(
        "/tmp/aoqi-test-select-task.json", 2, 1,
        "指定精灵升至全满超凡入圣天赋*1（[灵初]薄暮夙夜·末炎）", 218, 7067,
            ["qjfk"], True,
        )
    finally:
        mod.subprocess.run = old_run
    assert qcfg["index"] == 2 and qcfg["option"] == 1 and qcfg["pet"] == 218 and qcfg["race"] == 7067
    assert qcfg["params"] == "62?4:1248:1"
    assert calls[-1][-2:] == ["--surface", "选TA：指定精灵升至全满超凡入圣天赋*1（[灵初]薄暮夙夜·末炎）"]
    qjs = mod.build_activity_js(["qjfk"], True, 1050, 8000, None, qcfg)
    assert '"qjfkSelect":' in qjs and "5920" in qjs and "7067" in qjs
    # 非 Strengthen 档位不允许走该接口
    try:
        mod.build_qjfk_select_config("/tmp/aoqi-test-select-task.json", 0, 0, "x", 154, 6471, ["qjfk"], True)
    except SystemExit:
        pass
    else:
        raise AssertionError("非 Strengthen 档位应被拒绝")
    # 缺少 --apply 应被拒绝
    try:
        mod.build_qjfk_select_config("/tmp/aoqi-test-select-task.json", 2, 1, "x", 218, 7067, ["qjfk"], False)
    except SystemExit:
        pass
    else:
        raise AssertionError("年费自选缺少 --apply 应被拒绝")
    # 非候选 race 应被拒绝
    mod.subprocess.run = fake_run
    try:
        try:
            mod.build_select_config("/tmp/aoqi-test-select-task.json", 2, "x", 1234, ["reback-login"], True)
        except SystemExit:
            pass
        else:
            raise AssertionError("非候选 race 应被拒绝")
    finally:
        mod.subprocess.run = old_run
    print("  ok  回归签到自选奖励门禁配置与 JS 注入")


def test_reback_exchange_goods_metadata():
    mod = load_mod()
    goods = {g["index"]: g for g in mod.REBACK_EXCHANGE_GOODS_LV4}
    assert sorted(goods) == [147, 148, 149, 150, 151, 152, 153, 154, 155, 163]
    assert [goods[i]["comboType"] for i in range(147, 155)] == ["11", "91", "31", "41", "92", "34", "44", "84"]
    assert all(goods[i]["kind"] == "CommonEnhancePrize" and goods[i]["daibiId"] == 1 for i in range(147, 155))
    assert goods[147]["cost"] == 45 and goods[147]["limit"] == 12 and 7266 in goods[147]["candidates"]
    assert goods[155]["kind"] == "BatchMaterial" and goods[155]["grant"] == {"type": 8, "id": 1, "num": 7000}
    assert goods[155]["daibiId"] == 1 and goods[155]["cost"] == 2 and goods[155]["limit"] == 270
    assert goods[163]["grant"] == {"type": 4, "id": 3063, "num": 1} and goods[163]["daibiId"] == 2
    assert mod.REBACK_EXCHANGE_GOOD_KIND_LABELS["CommonEnhancePrize"] == "指定精灵养成"
    assert 155 in mod.REBACK_EXCHANGE_FORBIDDEN_GOODS and goods[155]["forbiddenReason"]
    assert mod.REBACK_EXCHANGE_GOODS_PRIORITY[0] == 152 and goods[152]["priorityRank"] == 1
    assert "forbiddenReason" in mod.build_activity_js(["reback-task"], False, 1050, 8000)


def test_reback_exchange_metadata():
    mod = load_mod()
    pets = {p["index"]: p for p in mod.REBACK_EXCHANGE_PETS_LV4}
    assert all(p.get("exchangeType") in ("PetOpen", "PetGain", "Choice") for p in pets.values())
    assert pets[164]["exchangeType"] == "PetOpen" and pets[164]["raceId"] == 6631
    assert pets[164]["prereqRaceId"] == 6623 and pets[164]["prereqName"] == "[灵初]创迹清玄·昆仑"
    assert pets[171]["exchangeType"] == "PetOpen" and pets[171]["prereqRaceId"] == 6009
    assert pets[172]["exchangeType"] == "PetOpen" and pets[172]["prereqRaceId"] == 7115
    assert pets[181]["exchangeType"] == "PetOpen" and pets[181]["prereqRaceId"] == 5275
    assert pets[185]["exchangeType"] == "PetGain" and pets[185]["raceId"] == 7011
    assert pets[185]["prereqRaceId"] == 0
    choice = pets[162]
    assert choice["exchangeType"] == "Choice" and len(choice["options"]) == 6
    opts = {o["raceId"]: o for o in choice["options"]}
    assert opts[6780]["exchangeType"] == "PetGain" and opts[6780]["name"] == "[灵初]十字幻梦·妮卡"
    assert all(opts[r]["exchangeType"] == "PetOpen" for r in (6705, 6521, 7042, 6531, 6612))
    assert opts[7042]["prereqRaceId"] == 7028 and opts[6612]["prereqRaceId"] == 5455
    # 与仓库内官方进化配置核对已覆盖项的前置 raceId，防止手工元数据漂移。
    evo_path = os.path.join(ROOT, "docs", "data", "pet-evo-config.json")
    with open(evo_path, encoding="utf-8") as f:
        evo = json.load(f)["entries"]
    checked = 0
    for p in pets.values():
        if p["exchangeType"] != "PetOpen":
            continue
        e = evo.get(str(p["raceId"]))
        if not e:
            continue
        assert e["requiredRaces"] and e["requiredRaces"][0] == p["prereqRaceId"], p["name"]
        checked += 1
    assert checked >= 30
    print("  ok  回归兑换商品携带 PetOpen/PetGain/Choice 元数据并与官方前置配置一致")


def test_annotate_reback_exchange():
    mod = load_mod()
    offer = {"name": "[灵初]甜心焦点·茜茜", "exchangeType": "PetOpen", "raceId": 7156,
             "prereqRaceId": 6009, "prereqName": "[神运]甜心派对·茜茜"}
    mod.annotate_exchange_offer(offer, {7115})
    assert offer["exchangeTypeLabel"] == "开启进化" and offer["requiresEvolution"] is True
    assert offer["prereqOwned"] is False and offer["obtainableNow"] is False
    assert "甜心派对" in offer["blockedReason"]

    ready = mod.annotate_exchange_offer({
        "name": "[灵初]业炎虚无·伏妖", "exchangeType": "PetOpen", "raceId": 7123,
        "prereqRaceId": 7115, "prereqName": "[灵初]业火虚无·伏妖",
    }, {7115})
    assert ready["prereqOwned"] is True and ready["obtainableNow"] is True and not ready["blockedReason"]

    direct = mod.annotate_exchange_offer({"name": "[灵初]玄秘洞微·玄皇", "exchangeType": "PetGain", "raceId": 7011}, set())
    assert direct["exchangeTypeLabel"] == "直接获得" and direct["obtainableNow"] is True

    choice = mod.annotate_exchange_offer({
        "name": "SSS精灵任选", "exchangeType": "Choice",
        "options": [
            {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen",
             "prereqRaceId": 6701, "prereqName": "[灵初]蛇心缠缚·瑟柏娜"},
            {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain",
             "prereqRaceId": 0, "prereqName": ""},
        ],
    }, set())
    assert choice["obtainableNow"] is True and choice["options"][1]["obtainableNow"] is True
    assert choice["options"][0]["obtainableNow"] is False

    blocked_choice = mod.annotate_exchange_offer({
        "name": "SSS精灵任选", "exchangeType": "Choice",
        "options": [{"name": "x", "raceId": 6705, "exchangeType": "PetOpen",
                     "prereqRaceId": 6701, "prereqName": "y"}],
    }, set())
    assert blocked_choice["obtainableNow"] is False

    unknown = mod.annotate_exchange_offer({"name": "未知商品", "index": 999}, {7115})
    assert unknown["exchangeType"] == "unknown" and unknown["obtainableNow"] is None
    assert "禁止" in unknown["blockedReason"]

    # 拥有缓存缺失时，PetOpen 不得被推断为可开启。
    missing = mod.annotate_exchange_offer(dict(offer), None)
    assert missing["prereqOwned"] is None and missing["obtainableNow"] is None

    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "owned.json")
        with open(owned_path, "w", encoding="utf-8") as f:
            json.dump({"scannedAt": "2026-12-27T07:32:43Z", "pets": [{"raceId": 7115}, {"raceId": 5275}]}, f)
        val = {"ok": True, "applied": False, "activities": {"reback-task": {
            "ok": True, "claimable": [], "exchangeablePets": [dict(offer), dict(ready), dict(direct)],
        }}}
        summary_x = mod.annotate_reback_exchange(val, owned_path)
        act = val["activities"]["reback-task"]
        assert act["exchangeOwnedCache"]["available"] is True
        assert act["exchangeOwnedCache"]["petCount"] == 2
        assert summary_x["directGain"] == ["[灵初]玄秘洞微·玄皇"]
        assert summary_x["evolutionReady"] == ["[灵初]业炎虚无·伏妖"]
        assert summary_x["blocked"][0]["name"] == "[灵初]甜心焦点·茜茜"
        summary = mod.summarize(val)
        rt = summary["activities"]["reback-task"]
        assert rt["exchangeRewardSummary"]["unknown"] == []
        assert any("[开启进化·可获取]" in x for x in summary["needsAction"][0]["items"])
        assert any("[开启进化·不可获取]" in x for x in summary["needsAction"][0]["items"])
    print("  ok  回归兑换预览区分直接获得/开启进化/任选，并按拥有缓存标注前置状态")


def test_summarize():
    mod = load_mod()
    preview = mod.summarize({
        "ok": True,
        "applied": False,
        "activities": {
            "fiveday": {"ok": True, "claimable": [1, 4], "claimed": [], "failed": None, "final": None},
            "bilibili": {"ok": True, "claimable": [0, 1], "claimed": [], "initial": {"fans": 363169}, "final": None},
            "reback-login": {
                "ok": True, "claimable": [], "claimed": [],
                "needsSelect": [{"index": 2, "day": 3, "desc": "指定精灵神运极品"}], "final": None,
                "select": {"ok": True, "choice": "[灵初]业火虚无·伏妖", "petId": 217, "verified": True,
                           "error": None, "before": {"reachCombo": False}, "after": {"reachCombo": True}},
            },
            "reback-collect": {
                "ok": True, "claimable": [9, 14], "items": [{"desc": "源兽碎片*200"}, {"desc": "金币*240000"}],
                "initial": {"totalScore": 470}, "claimed": [], "final": None,
            },
            "reback-task": {
                "ok": True, "claimable": [], "claimableTasks": [], "claimed": [],
                "initial": {
                    "lv": 4, "dailyClaimableCount": 0, "dailyDoneCount": 80,
                    "exchangeCurrencies": {1: 4985, 2: 831}, "exchangeablePetCount": 2,
                    "exchangeablePetIndices": [162, 194],
                },
                "exchangeablePets": [
                    {"index": 162, "name": "SSS精灵任选", "cost": 800, "costText": "800 回归精灵币", "choice": True},
                    {"index": 194, "name": "[灵初]拾光闲庭·伊丽莎白", "cost": 200, "costText": "200 回归精灵币", "choice": False},
                ],
                "final": None,
                "note": "兑换商店只读列出可兑换精灵，不自动兑换",
            },
            "qjfk": {
                "ok": True, "claimable": [2], "claimed": [],
                "needsSelect": [{"index": 2, "name": "露弥安豪礼2选1", "options": ["指定精灵源兽升阶*1", "指定精灵升至全满超凡入圣天赋*1"]}],
                "initial": {"coins": 869, "dailyGames": 4, "openedIndices": [0, 1, 2], "gainedIndices": [0, 1]},
                "final": None,
            },
            "yp-draw": {
                "ok": True, "claimable": [], "claimed": [], "needsSelect": [],
                "initial": {"tokens": 0, "totalDraws": 30, "weeklyCount": 30, "koiObtained": False, "pendingClaim": False},
            },
            "yp-forge": {
                "ok": True, "claimable": [], "claimed": [], "needsSelect": [],
                "initial": {"lowPassed": 0, "lowTotal": 8, "highPassed": 0, "highTotal": 5, "highProgressRaw": {"p2_1": 0}, "myRank": 0},
                "note": "试炼熔炉奖励领取需先通关对应关卡并处理 Strengthen 选择，当前只读展示进度与已领标记",
            },
            "yp-preorder": {
                "ok": True, "claimable": [], "claimed": [], "needsSelect": [],
                "initial": {"hadOrder": True, "totalOrders": 50915, "hadVote": True, "voteRound": 2,
                            "voteOptions": [{"index": 0, "bi": 5, "name": "A", "ticket": 67406}]},
            },
        },
        "errors": [],
    })
    assert preview["applied"] is False and preview["ok"] is True
    assert preview["activities"]["fiveday"]["claimable"] == 2
    assert preview["activities"]["bilibili"]["fans"] == 363169
    assert preview["activities"]["reback-login"]["needsSelect"][0]["desc"] == "指定精灵神运极品"
    assert preview["activities"]["reback-login"]["select"]["verified"] is True
    assert preview["activities"]["reback-login"]["select"]["after"]["reachCombo"] is True
    assert preview["activities"]["qjfk"]["coins"] == 869
    assert preview["activities"]["qjfk"]["opened"] == [0, 1, 2]
    assert preview["activities"]["qjfk"]["needsSelect"][0]["name"] == "露弥安豪礼2选1"
    assert preview["activities"]["yp-draw"]["readOnly"] is True and preview["activities"]["yp-draw"]["tokens"] == 0
    assert preview["activities"]["yp-forge"]["lowPassed"] == 0 and preview["activities"]["yp-forge"]["lowTotal"] == 8
    assert preview["activities"]["yp-preorder"]["hadOrder"] is True and preview["activities"]["yp-preorder"]["voteRound"] == 2
    assert preview["activities"]["reback-task"]["exchangeCurrencies"] == {1: 4985, 2: 831}
    assert preview["activities"]["reback-task"]["exchangeablePetCount"] == 2
    assert preview["activities"]["reback-task"]["exchangeablePets"][0]["name"] == "SSS精灵任选"
    assert preview["activities"]["reback-task"]["claimable"] == 0
    assert preview["hasPendingAction"] is True
    action_map = {a["activity"]: a for a in preview["needsAction"]}
    assert action_map["qjfk"]["type"] == "needsSelect"
    assert action_map["reback-login"]["type"] == "needsSelect"
    assert action_map["reback-task"]["type"] == "needsSelect"
    assert action_map["reback-task"]["kind"] == "exchangePet"
    assert action_map["reback-task"]["count"] == 2
    assert any("SSS精灵任选" in x for x in action_map["reback-task"]["items"])
    assert all("[未知" in x for x in action_map["reback-task"]["items"])
    assert preview["activities"]["reback-task"]["exchangeRewardSummary"]["unknown"]
    assert any(a["activity"] == "fiveday" and a["type"] == "claimable" and a["count"] == 2 for a in preview["needsAction"])
    assert preview["activities"]["reback-collect"]["remaining"] == 2
    applied = mod.summarize({
        "ok": False,
        "applied": True,
        "activities": {
            "fiveday": {"ok": False, "claimable": [1, 4], "claimed": [1], "failed": {"id": 4, "error": "server r=-1"}, "final": {"claimableCount": 1}},
        },
        "errors": ["fiveday: failed"],
    })
    assert applied["ok"] is False and applied["activities"]["fiveday"]["claimed"] == 1
    assert applied["activities"]["fiveday"]["remaining"] == 1
    assert applied["activities"]["fiveday"]["failed"]["error"] == "server r=-1"
    assert applied["hasPendingAction"] is True and applied["needsAction"][0]["type"] == "failed"
    print("  ok  预览与执行结果汇总")


def test_fiveday_task_details_and_post_claim_summary():
    mod = load_mod()
    detail = mod.build_fdg_task_detail(11)
    assert detail["tab"] == 2 and detail["desc"] == "加入一个联盟"
    assert detail["prizes"] == "4:731:1#120:200048:10"
    assert [(r["name"], r["count"]) for r in detail["rewards"]] == [
        ("100万经验果", 1), ("随机1级传说石", 10)]
    assert all(r.get("desc") and r.get("prizes") for r in mod.FDG_TASKS)
    val = {
        "ok": True, "applied": True,
        "activities": {"fiveday": {
            "ok": True, "claimable": [11], "claimed": [11], "failed": None,
            "final": {"claimableCount": 0, "claimableIds": []},
        }},
    }
    mod.attach_fiveday_details(val)
    summary = mod.summarize(val)
    assert summary["activities"]["fiveday"]["remaining"] == 0
    assert summary["activities"]["fiveday"]["claimedDetails"][0]["desc"] == "加入一个联盟"
    assert summary["activities"]["fiveday"]["claimedDetails"][0]["rewards"][0]["name"] == "100万经验果"
    assert summary["needsAction"] == [] and summary["hasPendingAction"] is False
    print("  ok  五日目标展示任务描述与奖励明细，领取后不再误报待领取")


def main():
    test_rules_sanity()
    test_build_js_switches()
    test_parse_activities()
    test_select_constants_and_config()
    test_reback_exchange_goods_metadata()
    test_reback_exchange_metadata()
    test_annotate_reback_exchange()
    test_summarize()
    test_fiveday_task_details_and_post_claim_summary()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()