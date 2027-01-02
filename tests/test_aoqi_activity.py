#!/usr/bin/env python3
"""aoqi-activity.py 活动领取包装的规则、开关与汇总逻辑离线回归测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aoqi import activity_core as core_mod  # noqa: E402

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
    assert "reback-skin" in mod.SUPPORTED
    assert "reback-memory" in mod.SUPPORTED
    mem = mod.REBACK_MEMORY_RULES[4]
    assert [r["index"] for r in mem] == [0, 1, 2, 3, 4]
    assert mem[0]["rewardDesc"] == "金币×200000、微灵星元×90000、经验元魂×750"
    assert mem[3]["rewardDesc"] == "潜能果×400、元魂觉醒碎片×90、聚星精华×250、拓星精华×50"
    tasks = mod.REBACK_TASK_RULES_LV4
    assert len(tasks) == 164
    assert [(t["type"], t["index"], t["need"], t["desc"]) for t in tasks if t["type"] == 0][:2] == [
        (0, 0, 1, "登录1天"), (0, 1, 2, "登录2天"),
    ]
    assert next(t for t in tasks if t["type"] == 6 and t["index"] == 19)["desc"] == "获得排位奖章2400个"
    assert next(t for t in tasks if t["type"] == 9 and t["index"] == 19)["need"] == 2000
    assert next(t for t in tasks if t["type"] == 6 and t["index"] == 0)["reward"] == "1:65#2:45"
    pets = {p["index"]: p for p in mod.REBACK_EXCHANGE_PETS_LV4}
    assert len(pets) == 38 and 163 not in pets and 171 not in pets
    assert pets[162]["name"] == "SSS精灵任选" and pets[162]["cost"] == 900 and pets[162]["choice"] is True
    assert pets[156]["cost"] == 420 and pets[195]["cost"] == 200
    assert mod.REBACK_EXCHANGE_SHOP_ID == 11 and mod.REBACK_DAIBI_NAMES[2] == "回归精灵币"
    assert mod.QJFK_ACT_ID == 5920 and len(mod.QJFK_REWARDS) == 6
    assert [r["cost"] for r in mod.QJFK_REWARDS] == [2000] * 6
    for idx in (2, 5):
        assert [o["rewardType"] for o in mod.QJFK_REWARDS[idx]["options"]] == ["Strengthen", "Strengthen"]
    assert [o["rewardType"] for o in mod.QJFK_REWARDS[3]["options"]] == ["Material", "Material"]
    assert [o["serverIndex"] for o in mod.QJFK_REWARDS[3]["options"]] == [0, 1]
    assert [o["desc"] for o in mod.QJFK_REWARDS[3]["options"]] == ["经验元魂×200", "聚星石×200"]
    assert mod.qjfk_material_grant("4:1384:200") == {
        "type": 4, "id": 1384, "count": 200, "name": "经验元魂", "label": "经验元魂×200",
    }
    assert mod.qjfk_material_grant("4:2076:200")["name"] == "聚星石"
    assert mod.qjfk_material_grant("4:2078:200")["name"] == "聚星精华"
    assert mod.qjfk_material_grant("4:3091:2000")["name"] == "神觉源灵"
    assert mod.qjfk_material_grant("bad") is None
    assert len(mod.QJFK_PUT_RACE_IDS) == 79 and len(set(mod.QJFK_PUT_RACE_IDS)) == 79
    assert len(mod.QJFK_PET_POOL) == 73
    assert [p["poolIndex"] for p in mod.QJFK_PET_POOL] == list(range(73))
    assert [p["raceId"] for p in mod.QJFK_PET_POOL if p["kind"] == "PetGain"] == [6782, 7011, 7210, 7602]
    assert mod.qjfk_pet_pool_candidate(7006) == {
        "poolIndex": 6, "kind": "PetOpen", "raceId": 7006,
        "name": "[灵初]造赋王者·以撒", "prereq": [5264],
        "evoType": 3, "directNew": True,
    }
    assert mod.qjfk_pet_pool_candidate(7011) == {
        "poolIndex": 41, "kind": "PetGain", "raceId": 7011,
        "name": "[灵初]玄秘洞微·玄皇", "prereq": [],
        "evoType": 0, "directNew": True,
    }
    assert mod.qjfk_pet_pool_candidate(999999) is None
    assert all(p["prereq"] for p in mod.QJFK_PET_POOL if p["kind"] == "PetOpen")
    for p in mod.QJFK_PET_POOL:
        if p["kind"] != "PetOpen":
            continue
        entry = mod.qjfk_pet_evo_entry(p["raceId"]) or {}
        assert p["evoType"] == int(entry.get("evoType") or 0) and p["directNew"] is True
        assert p["prereq"] == [int(x) for x in entry.get("requiredRaces") or []]
    assert mod.QJFK_REWARDS[1]["options"][0]["params"] == mod.QJFK_PET_POOL_PARAMS
    assert mod.QJFK_REWARDS[4]["options"][0]["params"] == mod.QJFK_PET_POOL_PARAMS
    assert len(mod.QJFK_PET_POOL_PARAMS.split("|")) == 73
    assert mod.REBACK_SKIN_DRAW_COST == 20 and mod.REBACK_SKIN_BIG_PRIZE_PITY == 1300
    assert len(mod.REBACK_SKIN_BIG_PRIZE_OPTIONS) == 16
    skin_opts = {o["index"]: o for o in mod.REBACK_SKIN_BIG_PRIZE_OPTIONS}
    assert skin_opts[11]["id"] == 6869 and skin_opts[11]["name"] == "P92·正理"
    assert skin_opts[15]["kind"] == "Material" and skin_opts[15]["name"] == "皮肤碎片*100"
    assert len(mod.REBACK_SKIN_PROGRESS_RULES_LV4) == 8
    assert [r["kind"] for r in mod.REBACK_SKIN_PROGRESS_RULES_LV4].count("fixed") == 2
    assert next(r for r in mod.REBACK_SKIN_PROGRESS_RULES_LV4 if r["index"] == 1)["need"] == 680
    assert len(mod.REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS) == 57
    assert len(set(mod.REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS)) == 57
    assert 7272 in mod.REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS and 6471 in mod.REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS
    rule0 = mod.REBACK_SKIN_PROGRESS_RULES_LV4[0]
    assert rule0["choiceType"] == "nickname" and [o["name"] for o in rule0["options"]] == ["昵称卡#46", "林踪传奇昵称卡"]
    rule1 = mod.REBACK_SKIN_PROGRESS_RULES_LV4[1]
    assert rule1["choiceType"] == "strengthenCombo" and rule1["combo"] == "83"
    assert [o["name"] for o in rule1["options"]] == ["放入精灵激活专属星迹", "聚星精华*50"]
    assert rule1["options"][0]["raceIds"] is mod.REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS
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
    preview = mod.build_activity_js(["fiveday", "bilibili", "reback-login", "reback-collect", "reback-memory", "reback-task"], False, 1050, 8000)
    assert "isNonFatalDollar(raw.$)" in preview and "__WRITE_RESP_CLASSIFIER__" not in preview
    assert '"apply":false' in preview or '"apply": false' in preview
    for cmd in (
        "1008_20211105_fdt_0", "1008_20211105_fdt_1", "1019_0", "1019_1",
        "1039_0_0", "1039_0_1", "1039_2_0", "1039_2_1",
        "1039_5_0", "1039_5_1",
        "1039_3_0", "1039_3_1", "1008_20260313_es_2",
    ):
        assert cmd in preview
    assert "runRebackMemory" in preview and "rebackMemoryRules" in preview
    assert "runRebackTask" in preview and "rebackExchangePets" in preview
    assert "exchangeablePets" in preview and "rExchangeRead" in preview
    assert "rebackExchangeGoods" in preview and "exchangeableGoods" in preview
    assert "指定精灵满级" in preview and "金币*7000" in preview
    assert "runRebackSkin" in preview and "1039_1_0" in preview and "1039_1_1" in preview
    assert "1039_1_2" in preview and "1039_1_3" in preview and "rebackSkinBigPrizeOptions" in preview
    assert "皮肤任选" in preview and "皮肤碎片*100" in preview
    assert "1019_3" not in preview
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
    old_run = core_mod.subprocess.run
    class R:
        returncode = 0
        stdout = ""
        stderr = ""
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()
    core_mod.subprocess.run = fake_run
    try:
        cfg = mod.build_select_config("/tmp/aoqi-test-select-task.json", 2, "[灵初]业火虚无·伏妖", 7115, ["reback-login"], True)
    finally:
        core_mod.subprocess.run = old_run
    assert cfg["index"] == 2 and cfg["day"] == 3 and cfg["choice"] == "[灵初]业火虚无·伏妖"
    assert cfg["race"] == 7115 and len(cfg["candidates"]) == 93
    assert calls and calls[0][-2:] == ["--surface", "选TA：[灵初]业火虚无·伏妖"]
    js = mod.build_activity_js(["reback-login"], True, 1050, 8000, cfg)
    assert '"select":' in js and "7115" in js and "1039_0_1" in js
    # 回归签到第 1 天「通灵师任选」Choice 配置
    core_mod.subprocess.run = fake_run
    try:
        dcfg = mod.build_select_config(
            "/tmp/aoqi-test-select-task.json", 0, "[灵初]封魔安魂·黛安娜", 7190, ["reback-login"], True)
    finally:
        core_mod.subprocess.run = old_run
    assert dcfg["mode"] == "choice" and dcfg["index"] == 0 and dcfg["option"] == 9
    assert dcfg["kind"] == "PetOpen" and dcfg["race"] == 7190
    assert dcfg["evoType"] == 3 and dcfg["evi"] == 800 and dcfg["prereq"] == [6001]
    assert calls[-1][-2:] == ["--surface", "选TA：[灵初]封魔安魂·黛安娜"]
    djs = mod.build_activity_js(["reback-login"], True, 1050, 8000, dcfg)
    assert "runRebackChoice" in djs and '"kind":"PetOpen"' in djs and '"option":9' in djs
    assert '"evoType":3' in djs and '"evi":800' in djs and '"prereq":[6001]' in djs
    # 年费团队送豪礼 Strengthen 自选配置
    core_mod.subprocess.run = fake_run
    try:
        qcfg = mod.build_qjfk_select_config(
        "/tmp/aoqi-test-select-task.json", 2, 1,
        "指定精灵升至全满超凡入圣天赋*1（[灵初]薄暮夙夜·末炎）", 218, 7067,
            ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert qcfg["index"] == 2 and qcfg["option"] == 1 and qcfg["pet"] == 218 and qcfg["race"] == 7067
    assert qcfg["rewardType"] == "Strengthen" and qcfg["grant"] is None
    assert qcfg["params"] == "62?4:1248:1"
    assert calls[-1][-2:] == ["--surface", "选TA：指定精灵升至全满超凡入圣天赋*1（[灵初]薄暮夙夜·末炎）"]
    qjs = mod.build_activity_js(["qjfk"], True, 1050, 8000, None, qcfg)
    assert '"qjfkSelect":' in qjs and "5920" in qjs and "7067" in qjs
    # 年费团队送豪礼 Material 自选配置（index 3：经验元魂×200 / 聚星石×200）
    core_mod.subprocess.run = fake_run
    try:
        mcfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 3, 1, "聚星石×200", None, None, ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert mcfg["index"] == 3 and mcfg["option"] == 1 and mcfg["pet"] == 0 and mcfg["race"] == 0
    assert mcfg["rewardType"] == "Material" and mcfg["label"] == "聚星石×200"
    assert mcfg["grant"] == {"type": 4, "id": 2076, "count": 200, "name": "聚星石", "label": "聚星石×200"}
    assert mcfg["params"] == "4:2076:200"
    assert calls[-1][-2:] == ["--surface", "选TA：聚星石×200"]
    mjs = mod.build_activity_js(["qjfk"], True, 1050, 8000, None, mcfg)
    assert '"qjfkSelect":' in mjs and '"rewardType":"Material"' in mjs
    assert "getMyMaterilaById" in mjs and "ch: serverIndex" in mjs
    # Material 选项不接受 --qjfk-pet / --qjfk-race，选项名不匹配也拒绝
    for kwargs in (
        dict(index=3, option=0, choice="经验元魂×200", pet=154, race=None),
        dict(index=3, option=0, choice="聚星石×200", pet=None, race=None),
        dict(index=3, option=0, choice="经验元魂×200", pet=None, race=6471),
    ):
        try:
            mod.build_qjfk_select_config("/tmp/aoqi-test-select-task.json", activities=["qjfk"], apply=True, **kwargs)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"Material 非法参数应被拒绝：{kwargs}")
    # 年费团队送豪礼 PetPool 精灵自选配置（官方池内顺序 ch 与前置校验元数据）
    core_mod.subprocess.run = fake_run
    try:
        pcfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 4, 0,
            "指定A/S/SS精灵任选1只（[灵初]造赋王者·以撒）", None, 7006,
            ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert pcfg["index"] == 4 and pcfg["option"] == 0 and pcfg["pet"] == 0 and pcfg["race"] == 7006
    assert pcfg["rewardType"] == "PetPool" and pcfg["label"] == "[灵初]造赋王者·以撒"
    assert pcfg["poolIndex"] == 6 and pcfg["poolKind"] == "PetOpen" and pcfg["prereq"] == [5264]
    assert pcfg["evolve"] is False and pcfg["evolveEvi"] == 769 and pcfg["evolveRequiredRaces"] == [5264]
    assert pcfg["evolvePet"] == 0 and pcfg["evolveType"] == 3
    assert pcfg["choice"] == "指定A/S/SS精灵任选1只（[灵初]造赋王者·以撒）"
    assert calls[-1][-2:] == ["--surface", "选TA：指定A/S/SS精灵任选1只（[灵初]造赋王者·以撒）"]
    pjs = mod.build_activity_js(["qjfk"], True, 1050, 8000, None, pcfg)
    assert '"qjfkSelect":' in pjs and '"rewardType":"PetPool"' in pjs
    assert '"qjfkPetPool":' in pjs and '"poolIndex":6' in pjs
    # PetPool PetGain 候选（直接获得，不需要前置）
    core_mod.subprocess.run = fake_run
    try:
        gcfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 1, 0,
            "[灵初]玄秘洞微·玄皇", None, 7011, ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert gcfg["poolIndex"] == 41 and gcfg["poolKind"] == "PetGain" and gcfg["prereq"] == [] and gcfg["race"] == 7011
    assert gcfg["evolve"] is False and gcfg["evolveEvi"] == 0
    # --qjfk-evolve 只允许 PetOpen；PetGain 直接入库、Material/Strengthen 非精灵池均拒绝
    core_mod.subprocess.run = fake_run
    try:
        ecfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 4, 0,
            "[灵初]造赋王者·以撒", None, 7006, ["qjfk"], True, True,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert ecfg["evolve"] is True and ecfg["evolveEvi"] == 769 and ecfg["evolveRequiredRaces"] == [5264]
    assert ecfg["evolvePet"] == 0 and ecfg["evolveType"] == 3
    ejs = mod.build_activity_js(["qjfk"], True, 1050, 8000, None, ecfg)
    assert '"evolve":true' in ejs and '"evolveEvi":769' in ejs
    core_mod.subprocess.run = fake_run
    try:
        ecfg_pet = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 4, 0,
            "[灵初]造赋王者·以撒", None, 7006, ["qjfk"], True, True, 11,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert ecfg_pet["evolvePet"] == 11
    epjs = mod.build_activity_js(["qjfk"], True, 1050, 8000, None, ecfg_pet)
    assert '"evolvePet":11' in epjs
    for kwargs in (
        dict(index=1, option=0, choice="[灵初]玄秘洞微·玄皇", pet=None, race=7011, evolve=True),
        dict(index=1, option=0, choice="[灵初]玄秘洞微·玄皇", pet=None, race=7011, evolve=True, evolve_pet=11),
        dict(index=3, option=1, choice="聚星石×200", pet=None, race=None, evolve=True),
        dict(index=4, option=0, choice="指定A/S/SS精灵任选1只（[灵初]造赋王者·以撒）", pet=None, race=7006,
             evolve=False, evolve_pet=11),
    ):
        try:
            mod.build_qjfk_select_config("/tmp/aoqi-test-select-task.json", activities=["qjfk"], apply=True, **kwargs)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"--qjfk-evolve 非法组合应被拒绝：{kwargs}")
    # 官方 evoType=1（仅新获得）不允许放入前置进化
    from aoqi import activity_core as ac
    orig_entry = ac.qjfk_pet_evo_entry
    ac.qjfk_pet_evo_entry = lambda race_id: {
        "cmdEvoId": 769, "requiredRaces": [5264], "evoType": 1, "evoTypeLabel": "仅新获得",
    }
    core_mod.subprocess.run = fake_run
    try:
        try:
            mod.build_qjfk_select_config(
                "/tmp/aoqi-test-select-task.json", 4, 0,
                "[灵初]造赋王者·以撒", None, 7006, ["qjfk"], True, True,
            )
        except SystemExit as e:
            assert "evoType=1" in str(e)
        else:
            raise AssertionError("evoType=1 不允许 --qjfk-evolve")
    finally:
        ac.qjfk_pet_evo_entry = orig_entry
        core_mod.subprocess.run = old_run
    # PetPool 非法参数：不接受 --qjfk-pet，必须给候选 raceId 且 choice 包含候选名
    for kwargs in (
        dict(index=4, option=0, choice="[灵初]造赋王者·以撒", pet=154, race=7006),
        dict(index=4, option=0, choice="[灵初]造赋王者·以撒", pet=None, race=None),
        dict(index=4, option=0, choice="指定A/S/SS精灵任选1只", pet=None, race=7006),
        dict(index=4, option=0, choice="[灵初]魅影惑心·曼陀罗", pet=None, race=6471),
    ):
        try:
            mod.build_qjfk_select_config("/tmp/aoqi-test-select-task.json", activities=["qjfk"], apply=True, **kwargs)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"PetPool 非法参数应被拒绝：{kwargs}")
    # 缺少 --apply 应被拒绝
    try:
        mod.build_qjfk_select_config("/tmp/aoqi-test-select-task.json", 2, 1, "x", 218, 7067, ["qjfk"], False)
    except SystemExit:
        pass
    else:
        raise AssertionError("年费自选缺少 --apply 应被拒绝")
    # 非候选 race 应被拒绝
    core_mod.subprocess.run = fake_run
    try:
        try:
            mod.build_select_config("/tmp/aoqi-test-select-task.json", 2, "x", 1234, ["reback-login"], True)
        except SystemExit:
            pass
        else:
            raise AssertionError("非候选 race 应被拒绝")
    finally:
        core_mod.subprocess.run = old_run
    # 回归抽皮肤皮肤任选：已批准 kind:select 配置与门禁
    assert mod.build_reback_skin_draw_config(None, ["reback-skin"], False) == 0
    assert mod.build_reback_skin_draw_config(0, ["reback-skin"], False) == 0
    assert mod.build_reback_skin_draw_config(2, ["reback-skin"], True) == 2
    for args in ((1, ["reback-skin"], False), (1, ["fiveday"], True), (-1, ["reback-skin"], True)):
        try:
            mod.build_reback_skin_draw_config(*args)
        except SystemExit:
            pass
        else:
            raise AssertionError("非法抽皮肤抽奖参数应被拒绝: %r" % (args,))
    assert mod.build_reback_skin_select_config(None, None, None, ["reback-skin"], False) is None
    core_mod.subprocess.run = fake_run
    try:
        scfg = mod.build_reback_skin_select_config(
            "/tmp/aoqi-test-select-task.json", 11, "P92·正理", ["reback-skin"], True)
    finally:
        core_mod.subprocess.run = old_run
    assert scfg["option"] == 11 and scfg["name"] == "P92·正理" and scfg["kind"] == "PetSkin"
    assert calls[-1][-2:] == ["--surface", "选TA：P92·正理"]
    assert mod.build_reback_skin_progress_select_config(
        None, None, None, None, None, None, ["reback-skin"], False) is None
    core_mod.subprocess.run = fake_run
    try:
        pcfg_nick = mod.build_reback_skin_progress_select_config(
            "/tmp/aoqi-test-select-task.json", 0, 1, "林踪传奇昵称卡", None, None, ["reback-skin"], True)
        pcfg_pet = mod.build_reback_skin_progress_select_config(
            "/tmp/aoqi-test-select-task.json", 1, 0, "放入精灵激活专属星迹", 501, None, ["reback-skin"], True)
        pcfg_mat = mod.build_reback_skin_progress_select_config(
            "/tmp/aoqi-test-select-task.json", 1, 1, "聚星精华*50", None, None, ["reback-skin"], True)
    finally:
        core_mod.subprocess.run = old_run
    assert pcfg_nick["kind"] == "Material" and pcfg_nick["choiceType"] == "nickname" and pcfg_nick["material"] == "128:2:1"
    assert pcfg_pet["kind"] == "StrengthenCombo" and pcfg_pet["choiceType"] == "strengthenCombo"
    assert pcfg_pet["pet"] == 501 and pcfg_pet["chain"] == -1 and pcfg_pet["combo"] == "83"
    assert pcfg_mat["kind"] == "Material" and pcfg_mat["material"] == "4:2078:50" and "pet" not in pcfg_mat
    assert calls[-1][-2:] == ["--surface", "选TA：聚星精华*50"]
    for args in (
        ("/tmp/aoqi-test-select-task.json", 0, 1, "林踪传奇昵称卡", None, None, ["reback-skin"], False),
        ("/tmp/aoqi-test-select-task.json", 0, 1, "林踪传奇昵称卡", None, None, ["fiveday"], True),
        ("/tmp/aoqi-test-select-task.json", 0, 1, "错误名称", None, None, ["reback-skin"], True),
        ("/tmp/aoqi-test-select-task.json", 4, 0, "元魂经验*1200", None, None, ["reback-skin"], True),
        ("/tmp/aoqi-test-select-task.json", 1, 0, "放入精灵激活专属星迹", None, None, ["reback-skin"], True),
        ("/tmp/aoqi-test-select-task.json", 1, 1, "聚星精华*50", 501, None, ["reback-skin"], True),
        ("/tmp/aoqi-test-select-task.json", 1, 2, "x", 501, None, ["reback-skin"], True),
    ):
        try:
            mod.build_reback_skin_progress_select_config(*args)
        except SystemExit:
            pass
        else:
            raise AssertionError("非法回归抽皮肤 Choice 进度参数应被拒绝: %r" % (args,))
    sjs = mod.build_activity_js(["reback-skin"], True, 1050, 8000,
                                reback_skin_select=scfg, reback_skin_draw=0)
    assert '"rebackSkinSelect":' in sjs and '"rebackSkinDraw":0' in sjs
    assert "1039_1_2" in sjs and "ch: Number(sel.option)" in sjs
    for args in (
        ("/tmp/aoqi-test-select-task.json", 11, "P92·正理", ["reback-skin"], False),
        ("/tmp/aoqi-test-select-task.json", 11, "P92·正理", ["fiveday"], True),
        ("/tmp/aoqi-test-select-task.json", 11, "错误名称", ["reback-skin"], True),
        ("/tmp/aoqi-test-select-task.json", 16, "x", ["reback-skin"], True),
    ):
        try:
            mod.build_reback_skin_select_config(*args)
        except SystemExit:
            pass
        else:
            raise AssertionError("非法皮肤任选参数应被拒绝: %r" % (args,))
    print("  ok  回归签到自选奖励门禁配置与 JS 注入；回归抽皮肤皮肤任选与抽奖配置")


def test_reback_exchange_goods_metadata():
    mod = load_mod()
    goods = {g["index"]: g for g in mod.REBACK_EXCHANGE_GOODS_LV4}
    assert sorted(goods) == [147, 148, 149, 150, 151, 152, 153, 154, 155, 163]
    assert [goods[i]["comboType"] for i in range(147, 155)] == ["11", "91", "31", "41", "92", "34", "44", "84"]
    assert all(goods[i]["kind"] == "CommonEnhancePrize" and goods[i]["daibiId"] == 1 for i in range(147, 155))
    assert goods[147]["cost"] == 45 and goods[147]["limit"] == 12 and 7266 in goods[147]["candidates"]
    assert goods[155]["kind"] == "BatchMaterial" and goods[155]["grant"] == {"type": 8, "id": 1, "num": 7000}
    assert goods[155]["daibiId"] == 1 and goods[155]["cost"] == 2 and goods[155]["limit"] == 420
    assert len(goods[154]["candidates"]) == 91 and 6547 not in goods[154]["candidates"]
    assert 6567 in goods[154]["candidates"] and 6515 in goods[154]["candidates"] and 6722 not in goods[154]["candidates"]
    assert goods[163]["grant"] == {"type": 4, "id": 3063, "num": 1} and goods[163]["daibiId"] == 2
    assert mod.REBACK_EXCHANGE_GOOD_KIND_LABELS["CommonEnhancePrize"] == "指定精灵养成"
    assert 155 in mod.REBACK_EXCHANGE_FORBIDDEN_GOODS and goods[155]["forbiddenReason"]
    assert 163 in mod.REBACK_EXCHANGE_FORBIDDEN_GOODS and goods[163]["forbiddenReason"]
    assert mod.REBACK_EXCHANGE_GOODS_PRIORITY[0] == 152 and goods[152]["priorityRank"] == 1
    assert 163 not in mod.REBACK_EXCHANGE_GOODS_PRIORITY
    assert "forbiddenReason" in mod.build_activity_js(["reback-task"], False, 1050, 8000)


def test_reback_exchange_metadata():
    mod = load_mod()
    pets = {p["index"]: p for p in mod.REBACK_EXCHANGE_PETS_LV4}
    assert all(p.get("exchangeType") in ("PetOpen", "PetGain", "Choice") for p in pets.values())
    assert pets[164]["exchangeType"] == "PetOpen" and pets[164]["raceId"] == 7190
    assert pets[164]["name"] == "[灵初]封魔安魂·黛安娜"
    assert pets[164]["prereqRaceId"] == 6001 and pets[164]["prereqName"] == "[神运]封魔禁邪·黛安娜"
    assert pets[164]["directNew"] is True
    assert pets[169]["exchangeType"] == "PetGain" and pets[169]["raceId"] == 7210
    assert pets[169]["prereqRaceId"] == 0
    assert pets[195]["raceId"] == 6916 and pets[195]["evoType"] == 3 and pets[195]["directNew"] is True
    assert pets[172]["exchangeType"] == "PetOpen" and pets[172]["prereqRaceId"] == 7115
    assert pets[172]["directNew"] is False and pets[172]["evoType"] == 2
    assert pets[181]["exchangeType"] == "PetOpen" and pets[181]["prereqRaceId"] == 5275
    assert pets[181]["directNew"] is True and pets[181]["evoType"] == 3
    assert pets[185]["exchangeType"] == "PetGain" and pets[185]["raceId"] == 7011
    assert pets[185]["prereqRaceId"] == 0
    choice = pets[162]
    assert choice["exchangeType"] == "Choice" and len(choice["options"]) == 8
    opts = {o["raceId"]: o for o in choice["options"]}
    assert opts[7257]["name"] == "[灵初]撼空龙皇·修尔" and opts[7257]["prereqRaceId"] == 6018
    assert opts[7397]["name"] == "[灵初]辉金龙皇·阿瑞斯" and opts[7397]["directNew"] is True
    assert opts[6780]["exchangeType"] == "PetGain" and opts[6780]["name"] == "[灵初]十字幻梦·妮卡"
    assert all(opts[r]["exchangeType"] == "PetOpen" and opts[r]["directNew"] is False
               for r in (6705, 6521, 7042))
    assert opts[6531]["exchangeType"] == "PetOpen" and opts[6531]["name"] == "[灵初]溯游忆梦·弥梦离"
    assert opts[6531]["directNew"] is True and opts[6531]["evoType"] == 3
    assert opts[6531]["prereqRaceId"] == 5418
    assert opts[6612]["exchangeType"] == "PetOpen" and opts[6612]["directNew"] is True
    assert opts[7042]["prereqRaceId"] == 7028
    # 与仓库内官方配置核对：PetOpen 的 evoType=2 需前置，evoType=3 支持直接新获得。
    evo_path = os.path.join(ROOT, "docs", "data", "pet-evo-config.json")
    with open(evo_path, encoding="utf-8") as f:
        evo = json.load(f)["entries"]
    checked_open = checked_direct_new = 0
    items = list(pets.values()) + list(choice["options"])
    for p in items:
        if p.get("exchangeType") == "Choice":
            continue
        e = evo.get(str(p["raceId"]))
        if not e:
            continue
        assert p["exchangeType"] == "PetOpen", p["name"]
        assert e["requiredRaces"] and e["requiredRaces"][0] == p["prereqRaceId"], p["name"]
        if e.get("evoType") == 2:
            assert p["directNew"] is False, p["name"]
            checked_open += 1
        elif e.get("evoType") == 3:
            assert p["directNew"] is True, p["name"]
            checked_direct_new += 1
    assert checked_open >= 6 and checked_direct_new >= 36
    js = mod.build_activity_js(["reback-task"], False, 1050, 8000)
    assert "evoType: p.evoType || 0, directNew: !!p.directNew" in js
    print("  ok  回归兑换按官方 simpleParams/evoType 区分 PetOpen 需前置与 directNew 直接新获得")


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

    direct_new = mod.annotate_exchange_offer({
        "name": "[灵初]溯游忆梦·弥梦离", "exchangeType": "PetOpen", "raceId": 6531,
        "prereqRaceId": 5418, "prereqName": "[神运]神拾忆梦·弥梦离", "evoType": 3, "directNew": True,
    }, set())
    assert direct_new["directNew"] is True and direct_new["obtainableNow"] is True
    assert direct_new["prereqOwned"] is False and direct_new["exchangeTypeLabel"] == "新获得或进化"
    assert not direct_new["blockedReason"]
    # 回归兑换商店实时回包字段经 JS 透传后，未拥有前置的 evoType=3 精灵必须可获取
    luosa = mod.annotate_exchange_offer({
        "name": "[灵初]大漠沙海·洛萨", "exchangeType": "PetOpen", "raceId": 6916,
        "evoType": 3, "directNew": True, "prereqRaceId": 5918,
        "prereqName": "[神运]沙海怒涛·洛萨", "daibiId": 2, "cost": 200,
    }, {7115})
    assert luosa["directNew"] is True and luosa["obtainableNow"] is True
    assert luosa["prereqOwned"] is False and luosa["exchangeTypeLabel"] == "新获得或进化"
    assert not luosa["blockedReason"]

    inherit = mod.annotate_exchange_offer({
        "name": "[灵初]溯游忆梦·弥梦离", "exchangeType": "PetOpen", "raceId": 6531,
        "prereqRaceId": 5418, "prereqName": "[神运]神拾忆梦·弥梦离", "evoType": 3, "directNew": True,
    }, {5418})
    assert inherit["directNew"] is False and inherit["prereqOwned"] is True
    assert inherit["obtainableNow"] is True and inherit["exchangeTypeLabel"] == "新获得或进化"
    assert not inherit["blockedReason"]

    direct = mod.annotate_exchange_offer({"name": "[灵初]玄秘洞微·玄皇", "exchangeType": "PetGain", "raceId": 7011}, set())
    assert direct["exchangeTypeLabel"] == "直接获得" and direct["obtainableNow"] is True

    owned_target = mod.annotate_exchange_offer({
        "name": "[灵初]溯游忆梦·弥梦离", "exchangeType": "PetOpen", "raceId": 6531,
        "prereqRaceId": 5418, "evoType": 3, "directNew": True,
    }, {6531})
    assert owned_target["targetOwned"] is True and owned_target["obtainableNow"] is False
    assert owned_target["blockedReason"] == "目标精灵已拥有"
    owned_direct = mod.annotate_exchange_offer({
        "name": "[灵初]玄秘洞微·玄皇", "exchangeType": "PetGain", "raceId": 7011,
    }, {7011})
    assert owned_direct["targetOwned"] is True and owned_direct["obtainableNow"] is False
    owned_choice = mod.annotate_exchange_offer({
        "name": "SSS精灵任选", "exchangeType": "Choice",
        "options": [
            {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain"},
            {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen",
             "prereqRaceId": 6701},
        ],
    }, {6780, 6701})
    assert owned_choice["options"][0]["targetOwned"] is True and owned_choice["options"][0]["obtainableNow"] is False
    assert owned_choice["options"][1]["obtainableNow"] is True
    own_summary = mod.summarize_exchange_pets([owned_direct, owned_target])
    assert own_summary["directGain"] == [] and own_summary["directNewGain"] == []
    assert len(own_summary["blocked"]) == 2 and {x["reason"] for x in own_summary["blocked"]} == {"目标精灵已拥有"}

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


def test_reback_task_progress_and_login_details_js():
    mod = load_mod()
    js_text = mod.build_activity_js(["reback-login", "reback-task"], False, 1050, 8000)
    tl = []
    for t in range(10):
        tl.append({"go": [False], "tp": 0})
    tl[0] = {"go": [True, False, False], "tp": 3}
    tl[5] = {"go": [True, True, True], "tp": 450}
    tl[9] = {"go": [], "tp": 0}
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const listeners = {};
const calls = [];
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    calls.push(cmd);
    let resp = { r: 1 };
    if (cmd === '1039_0_0') resp = { r: 1, ld: 3, go: [0] };
    else if (cmd === '1039_3_0') resp = { r: 1, lv: 4, tl: sc.tl };
    else if (cmd === '1008_20260313_es_2') resp = { r: 1, cn: '1:0#2:0' };
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => 1 },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: () => null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        state_path = os.path.join(td, "state.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"tl": tl}, f)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, state_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        payload = json.loads(proc.stdout.strip())
    act_login = payload["out"]["activities"]["reback-login"]
    assert act_login["ok"] is True
    assert act_login["claimable"] == [1]
    assert act_login["claimableDetails"] == [
        {"index": 1, "day": 2, "desc": "随机红色星神", "rewardDesc": "随机红色星神×1"}
    ]
    assert act_login["needsSelect"] == [
        {"index": 2, "day": 3, "desc": "指定精灵神运极品", "rewardDesc": "指定精灵神运极品"}
    ]
    expected_claimed = [{"index": 0, "day": 1, "desc": "通灵师任选", "rewardDesc": "通灵师任选"}]
    assert act_login["initial"]["claimedIndices"] == [0]
    assert act_login["initial"]["claimedDetails"] == expected_claimed
    assert act_login["claimedDetails"] == expected_claimed
    act_task = payload["out"]["activities"]["reback-task"]
    assert act_task["ok"] is True
    tp = {row["type"]: row for row in act_task["initial"]["taskProgress"]}
    assert len(tp) == 10
    assert tp[0]["name"] == "登录" and tp[0]["unit"] == "天" and tp[0]["progress"] == 3
    assert tp[0]["claimedCount"] == 1 and tp[0]["totalCount"] == 14
    assert tp[0]["claimableIndexes"] == [1, 2]
    assert tp[0]["nextIndex"] == 1 and tp[0]["nextNeed"] == 2 and tp[0]["nextRemaining"] == 0
    assert tp[0]["nextRewardDesc"] == "回归养成币*100、回归精灵币*66"
    assert tp[0]["allClaimed"] is False
    assert tp[5]["name"] == "获得竞技金币" and tp[5]["progress"] == 450
    assert tp[5]["nextIndex"] == 3 and tp[5]["nextRemaining"] == 150
    assert tp[9]["name"] == "获得永恒战勋" and tp[9]["nextIndex"] == 0
    assert tp[9]["nextNeed"] == 100 and tp[9]["nextRemaining"] == 100
    assert tp[9]["nextRewardDesc"] == "回归养成币*65、回归精灵币*45"
    print("  ok  回归每日任务逐项进度与回归签到奖励明细 JS 回读")


def test_reback_exchange_js_passthrough_js():
    mod = load_mod()
    js_text = mod.build_activity_js(["reback-task"], False, 0, 8000)
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const listeners = {};
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    let resp = { r: 1 };
    if (cmd === '1039_3_0') resp = { r: 1, lv: 4, tl: [] };
    else if (cmd === '1008_20260313_es_2') resp = { r: 1, cn: '2:233', bi195: { pv: {}, tl: 0 } };
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => 1 },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: () => null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify(out));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path], capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        payload = json.loads(proc.stdout.strip())
    act = payload["activities"]["reback-task"]
    assert act["ok"] is True
    hit = [p for p in act["exchangeablePets"] if p["index"] == 195]
    assert len(hit) == 1
    assert hit[0]["evoType"] == 3 and hit[0]["directNew"] is True
    ann = mod.annotate_exchange_offer(dict(hit[0]), {7115})
    assert ann["obtainableNow"] is True and ann["directNew"] is True
    assert ann["exchangeTypeLabel"] == "新获得或进化"
    print("  ok  回归兑换实时 JS 透传 evoType/directNew 且无前置可获取")


def test_reback_login_apply_final_claimed_details_js():
    mod = load_mod()
    js_text = mod.build_activity_js(["reback-login"], True, 0, 8000)
    assert "claimedDetails: st1.claimedDetails" in js_text
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const listeners = {};
const claimed = [0];
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    let resp = { r: 1 };
    if (cmd === '1039_0_0') resp = { r: 1, ld: 2, go: claimed.slice() };
    else if (cmd === '1039_0_1') { claimed.push(Number(payload.id)); resp = { r: 1 }; }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => 1 },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: () => null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        payload = json.loads(proc.stdout.strip())
    act = payload["out"]["activities"]["reback-login"]
    assert act["ok"] is True and act["claimed"] == [1]
    assert act["initial"]["claimedDetails"] == [
        {"index": 0, "day": 1, "desc": "通灵师任选", "rewardDesc": "通灵师任选"}
    ]
    expected = [
        {"index": 0, "day": 1, "desc": "通灵师任选", "rewardDesc": "通灵师任选"},
        {"index": 1, "day": 2, "desc": "随机红色星神", "rewardDesc": "随机红色星神×1"},
    ]
    assert act["final"]["claimedIndices"] == [0, 1]
    assert act["final"]["claimableCount"] == 0
    assert act["final"]["claimedDetails"] == expected
    assert act["claimedDetails"] == expected
    print("  ok  回归签到 apply 后 final 带 claimedDetails")


def test_reback_login_day1_choice_js_mock_flow():
    mod = load_mod()
    calls = []
    old_run = core_mod.subprocess.run
    class R:
        returncode = 0
        stdout = ""
        stderr = ""
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()
    open("/tmp/aoqi-test-select-task.json", "w").write("{}")
    core_mod.subprocess.run = fake_run
    try:
        cfg = mod.build_select_config(
            "/tmp/aoqi-test-select-task.json", 0, "[灵初]封魔安魂·黛安娜", 7190, ["reback-login"], True)
    finally:
        core_mod.subprocess.run = old_run
    js_text = mod.build_activity_js(["reback-login"], True, 0, 8000, cfg)
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const listeners = {};
const claimed = [];
const warehouse = [];
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    let resp = { r: 1 };
    if (cmd === '1039_0_0') resp = { r: 1, ld: 1, go: claimed.slice() };
    else if (cmd === '1039_0_1') { claimed.push(Number(payload.id)); resp = { r: 1 }; }
    else if (cmd === '1022_1') {
      warehouse.push({ id: 900, raceId: Number(payload.ri), level: 1, name: '[灵初]封魔安魂·黛安娜' });
      resp = { r: 1 };
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
const pd = { getMyPets: () => [{ id: 1, raceId: 6471, level: 120, name: '[灵初]圣佑御魂·暗黑' }] };
const ws = { viewAllPetInWarehouse: (cb) => cb(warehouse) };
const svcs = { PetDataService: pd, PetWarehouseService: ws };
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => 1 },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: (n) => svcs[n] || null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out }));
})();
"""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path], capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        payload = json.loads(proc.stdout.strip())
    act = payload["out"]["activities"]["reback-login"]
    assert act["ok"] is True, act
    sel = act["select"]
    assert sel["ok"] is True and sel["verified"] is True
    assert sel["payload"]["id"] == 0 and sel["payload"]["ch"] == 9
    assert sel["evolutionPayload"]["pi"] == -1 and sel["evolutionPayload"]["ri"] == 7190
    assert sel["evolutionPayload"]["evi"] == 800 and sel["evolutionPayload"]["ch"] == 0
    assert sel["after"]["targetOwned"] is True
    assert payload["out"]["writeAttempted"] == 2
    print("  ok  回归签到第1天通灵师任选 Choice 领取并串接 1022_1 回读")


def test_reback_memory_js_mock_flow():
    mod = load_mod()
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const listeners = {};
const calls = [];
let ci = 100;
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    calls.push({ cmd, payload });
    let resp = { r: 1 };
    if (cmd === '1039_5_0') resp = { r: 1, lv: 4, pb: sc.pb.slice() };
    else if (cmd === '1039_5_1') {
      if (sc.failCmd === cmd) resp = { r: -1 };
      else if (!sc.ignoreWrites) sc.pb[Number(payload.index)] = true;
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => ++ci },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: () => null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls, pb: sc.pb }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        node_path = os.path.join(td, "mock.js")
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        js_preview = mod.build_activity_js(["reback-memory"], False, 0, 8000)
        js_apply = mod.build_activity_js(["reback-memory"], True, 0, 8000)

        def run(js_text, state):
            js_path = os.path.join(td, "run.js")
            state_path = os.path.join(td, "state.json")
            with open(js_path, "w", encoding="utf-8") as f:
                f.write(js_text)
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(state, f)
            proc = subprocess.run(["node", node_path, js_path, state_path],
                                  capture_output=True, text=True, timeout=20)
            if proc.returncode != 0:
                raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
            return json.loads(proc.stdout.strip())

        # 预览：只读 1039_5_0，列出未领回忆奖励及已领历史
        preview = run(js_preview, {"pb": [True, False, False, True, False]})
        act = preview["out"]["activities"]["reback-memory"]
        assert act["ok"] is True and act["claimable"] == [1, 2, 4]
        assert act["items"] == [
            {"index": 1, "rewardDesc": "金豆×100000、神觉源灵×9000、神觉水晶×400"},
            {"index": 2, "rewardDesc": "经验×5000000、微灵星元×45000、聚星石×400"},
            {"index": 4, "rewardDesc": "金币×200000、经验元魂×300、聚星精华×250、神觉水晶×150"},
        ]
        assert [d["index"] for d in act["claimedDetails"]] == [0, 3]
        assert [c["cmd"] for c in preview["calls"]] == ["1039_5_0"]

        # 领取：逐个发送 1039_5_1 {index, ci}，写后重读 pb 全真
        applied = run(js_apply, {"pb": [True, False, False, True, False]})
        act2 = applied["out"]["activities"]["reback-memory"]
        writes = [c for c in applied["calls"] if c["cmd"] == "1039_5_1"]
        assert [w["payload"]["index"] for w in writes] == [1, 2, 4]
        assert all(isinstance(w["payload"]["ci"], int) for w in writes)
        assert act2["ok"] is True and act2["claimed"] == [1, 2, 4]
        assert act2["final"]["claimedIndices"] == [0, 1, 2, 3, 4]
        assert act2["final"]["claimableCount"] == 0
        assert len(act2["claimedDetails"]) == 5
        assert applied["pb"] == [True, True, True, True, True]

        # 写失败：停止后续领取，ok=false，保留 failed
        failed = run(js_apply, {"pb": [False, False, False, True, False], "failCmd": "1039_5_1"})
        act3 = failed["out"]["activities"]["reback-memory"]
        assert act3["ok"] is False and act3["failed"]["index"] == 0
        assert [c["cmd"] for c in failed["calls"]].count("1039_5_1") == 1
        assert failed["out"]["writeAttempted"] == 1 and failed["out"]["writeOk"] == 0

        # 写成功但回读未更新：回读校验失败
        drift = run(js_apply, {"pb": [False, True, True, True, True], "ignoreWrites": True})
        act4 = drift["out"]["activities"]["reback-memory"]
        assert act4["ok"] is False and "未在重读状态中变为已领" in act4["failed"]["error"]
        s = mod.summarize(drift["out"])["activities"]["reback-memory"]
        assert s["ok"] is False and s["failed"]["index"] == 0
    print("  ok  回归回忆奖励（TAB1 1039_5）预览/领取/回读失败 Node mock 流程")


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
                "claimableDetails": [{"index": 1, "day": 2, "desc": "随机红色星神", "rewardDesc": "随机红色星神×1"}],
                "needsSelect": [{"index": 2, "day": 3, "desc": "指定精灵神运极品", "rewardDesc": "指定精灵神运极品"}],
                "claimedDetails": [{"index": 0, "day": 1, "desc": "通灵师任选", "rewardDesc": "通灵师任选"}],
                "final": None,
                "select": {"ok": True, "choice": "[灵初]业火虚无·伏妖", "petId": 217, "verified": True,
                           "error": None, "before": {"reachCombo": False}, "after": {"reachCombo": True}},
            },
            "reback-collect": {
                "ok": True, "claimable": [9, 14], "items": [{"desc": "源兽碎片*200"}, {"desc": "金币*240000"}],
                "initial": {"totalScore": 470}, "claimed": [], "final": None,
            },
            "reback-memory": {
                "ok": True, "claimable": [1, 4],
                "items": [{"index": 1, "rewardDesc": "金豆×100000、神觉源灵×9000、神觉水晶×400"},
                          {"index": 4, "rewardDesc": "金币×200000、经验元魂×300、聚星精华×250、神觉水晶×150"}],
                "claimedDetails": [{"index": 0, "rewardDesc": "金币×200000、微灵星元×90000、经验元魂×750"}],
                "initial": {"lv": 4}, "claimed": [], "final": None,
            },
            "reback-task": {
                "ok": True, "claimable": [], "claimableTasks": [], "claimed": [],
                "initial": {
                    "lv": 4, "dailyClaimableCount": 0, "dailyDoneCount": 80,
                    "taskProgress": [{"type": 0, "name": "登录", "unit": "天", "progress": 3,
                                      "claimedCount": 1, "totalCount": 14, "claimableIndexes": [1, 2, 3],
                                      "nextIndex": 1, "nextNeed": 2, "nextRemaining": 0,
                                      "nextReward": "1:100#2:66",
                                      "nextRewardDesc": "回归养成币*100、回归精灵币*66", "allClaimed": False}],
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
            "reback-skin": {
                "ok": True, "claimable": [], "claimed": [],
                "needsSelect": [{"kind": "skinBigPrize", "index": 0, "name": "皮肤任选", "desc": "皮肤任选"}],
                "options": [{"index": 0, "kind": "PetSkin", "id": 6825, "name": "中二少年·无敌", "owned": False},
                            {"index": 11, "kind": "PetSkin", "id": 6869, "name": "P92·正理", "owned": True}],
                "initial": {"lv": 4, "daibiBalance": 0, "progressValue": 800,
                            "bigPrizeProgress": 800, "bigPrizePityDrawsRemaining": 25,
                            "pendingSelect": False},
                "progress": [{"index": 1, "desc": "放入精灵激活专属星迹", "need": 680,
                              "kind": "choice", "claimed": False, "reached": True}],
                "final": None,
            },
        },
        "errors": [],
    })
    assert preview["applied"] is False and preview["ok"] is True
    assert preview["activities"]["fiveday"]["claimable"] == 2
    assert preview["activities"]["bilibili"]["fans"] == 363169
    assert preview["activities"]["reback-login"]["needsSelect"][0]["desc"] == "指定精灵神运极品"
    assert preview["activities"]["reback-login"]["needsSelect"][0]["rewardDesc"] == "指定精灵神运极品"
    assert preview["activities"]["reback-login"]["claimableDetails"][0]["rewardDesc"] == "随机红色星神×1"
    assert preview["activities"]["reback-login"]["claimedDetails"][0]["day"] == 1
    # 旧结果缺少顶层 claimedDetails 时从 initial 回退展示历史已领明细
    legacy = mod.summarize({"ok": True, "applied": False, "activities": {"reback-login": {
        "ok": True, "claimable": [], "claimed": [],
        "initial": {"claimedDetails": [{"index": 0, "day": 1, "desc": "通灵师任选",
                                         "rewardDesc": "通灵师任选"}]},
    }}})
    assert legacy["activities"]["reback-login"]["claimedDetails"][0]["index"] == 0
    compact = mod.summarize({"ok": True, "applied": True, "activities": {"reback-login": {
        "ok": True, "claimed": [], "initial": {}, "final": {"claimableCount": 0},
        "select": {"ok": True, "choice": "[灵初]封魔安魂·黛安娜", "verified": True,
                   "after": {"targetOwned": True}},
    }}})
    rl = compact["activities"]["reback-login"]
    assert rl["claimableFixed"] == 0 and rl["remainingFixed"] == 0
    assert rl["select"]["verified"] is True and rl["select"]["after"]["targetOwned"] is True
    assert preview["activities"]["reback-task"]["taskProgress"][0]["name"] == "登录"
    assert preview["activities"]["reback-task"]["taskProgress"][0]["nextRemaining"] == 0
    assert preview["activities"]["reback-login"]["select"]["verified"] is True
    assert preview["activities"]["reback-login"]["select"]["after"]["reachCombo"] is True
    assert preview["activities"]["qjfk"]["coins"] == 869
    assert preview["activities"]["qjfk"]["opened"] == [0, 1, 2]
    assert preview["activities"]["qjfk"]["needsSelect"][0]["name"] == "露弥安豪礼2选1"
    assert preview["activities"]["yp-draw"]["readOnly"] is True and preview["activities"]["yp-draw"]["tokens"] == 0
    assert preview["activities"]["yp-forge"]["lowPassed"] == 0 and preview["activities"]["yp-forge"]["lowTotal"] == 8
    assert preview["activities"]["yp-preorder"]["hadOrder"] is True and preview["activities"]["yp-preorder"]["voteRound"] == 2
    assert preview["activities"]["reback-skin"]["bigPrizeOptions"][1]["name"] == "P92·正理"
    assert preview["activities"]["reback-skin"]["bigPrizeOptions"][1]["owned"] is True
    assert preview["activities"]["reback-skin"]["bigPrizePityDrawsRemaining"] == 25
    assert preview["activities"]["reback-skin"]["needsSelect"][0]["kind"] == "skinBigPrize"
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
    assert preview["activities"]["reback-memory"]["lv"] == 4
    assert preview["activities"]["reback-memory"]["claimable"] == 2
    assert preview["activities"]["reback-memory"]["remaining"] == 2
    assert preview["activities"]["reback-memory"]["items"][0] == "金豆×100000、神觉源灵×9000、神觉水晶×400"
    assert any(a["activity"] == "reback-memory" and a["type"] == "claimable" and a["count"] == 2
               for a in preview["needsAction"])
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
    # 年费 post-apply：顶层汇总必须用 final 的已领/剩余状态，不能残留 initial 的 needsSelect
    qapplied = mod.summarize({
        "ok": True,
        "applied": True,
        "activities": {
            "qjfk": {
                "ok": True, "failed": None,
                "initial": {
                    "coins": 946, "dailyGames": 5, "openedIndices": [0, 1, 2, 3, 4],
                    "gainedIndices": [0, 1, 2, 3], "claimableCount": 1,
                },
                "claimable": [4],
                "needsSelect": [{"index": 4, "name": "希文豪礼2选1", "options": ["选项A", "选项B"]}],
                "claimed": [4],
                "final": {
                    "coins": 0, "dailyGames": 5, "openedIndices": [0, 1, 2, 3, 4],
                    "gainedIndices": [0, 1, 2, 3, 4], "claimableCount": 0,
                    "claimableIndices": [], "needsSelect": [],
                },
                "select": {
                    "ok": True, "claimOk": True, "claimVerified": True, "verified": True,
                    "choice": "指定A/S/SS精灵任选1只（[灵初]造赋王者·以撒）", "petId": 0,
                    "error": None, "evolutionRequired": True, "evolutionPending": False,
                    "nextAction": None, "evolution": {"ok": True, "ri": 7006, "evi": 769},
                    "before": {}, "after": {},
                },
            },
        },
        "ownedRefreshAfter": {"ok": True, "source": "aoqi-activity postwrite"},
        "errors": [],
    })
    q = qapplied["activities"]["qjfk"]
    assert q["gained"] == [0, 1, 2, 3, 4] and q["remaining"] == 0 and q["needsSelect"] == []
    assert q["claimed"] == [4] and q["needsEvolution"] is False and q["nextAction"] is None
    assert q["select"]["claimOk"] is True and q["select"]["evolutionPending"] is False
    assert qapplied["hasPendingAction"] is False and qapplied["needsAction"] == []
    assert qapplied["warnings"] == [] and qapplied["cacheStale"] is False
    assert qapplied["writeAttempted"] == 0 and qapplied["writeOk"] == 0 and qapplied["ambiguousWrite"] == 0
    # 写后拥有缓存刷新失败必须进入 warnings、待办与 cacheStale，不能静默通过
    warned = mod.summarize({
        "ok": True, "applied": True, "activities": {},
        "ownedRefreshAfter": {"ok": False, "error": "timeout"},
    })
    assert warned["warnings"] == ["写后拥有缓存刷新失败：timeout"]
    assert warned["cacheStale"] is True
    assert warned["hasPendingAction"] is True
    assert warned["needsAction"] == [{
        "activity": "owned-refresh", "type": "refreshFailed",
        "detail": "写后拥有缓存刷新失败：timeout",
    }]
    # 写响应不确定（即使刷新成功）也必须暴露计数、警告与只读复核待办
    amb = mod.summarize({
        "ok": True, "applied": True, "writeAttempted": 1, "writeOk": 0, "ambiguousWrite": 1,
        "activities": {}, "ownedRefreshAfter": {"ok": True},
    })
    amb_msg = "写响应不确定：1 个写请求未确认回包，请先只读复核领取/进化结果"
    assert amb["writeAttempted"] == 1 and amb["writeOk"] == 0 and amb["ambiguousWrite"] == 1
    assert amb["cacheStale"] is False and amb["warnings"] == [amb_msg]
    assert amb["hasPendingAction"] is True
    assert amb["needsAction"] == [{
        "activity": "activity-write", "type": "verify", "count": 1, "detail": amb_msg,
    }]
    # 已由回读确认的不确定写不再产生 verify 告警/待办
    conf = mod.summarize({
        "ok": True, "applied": True, "writeAttempted": 1, "writeOk": 0,
        "ambiguousWrite": 1, "ambiguousConfirmedWrite": 1,
        "activities": {}, "ownedRefreshAfter": {"ok": True},
    })
    assert conf["ambiguousWrite"] == 1 and conf["ambiguousConfirmedWrite"] == 1
    assert conf["ambiguousPendingWrite"] == 0
    assert conf["needsAction"] == [] and conf["hasPendingAction"] is False
    assert any("回读确认" in w for w in conf["warnings"])
    assert not any("请先只读复核" in w for w in conf["warnings"])
    # 成功写请求或超时/不确定写回包都触发写后刷新；纯预览/明确拒绝不触发
    assert mod.has_successful_activity_write({"writeOk": 0}) is False
    assert mod.has_successful_activity_write({}) is False
    assert mod.has_successful_activity_write({"writeOk": 1}) is True
    assert mod.has_successful_activity_write({"writeOk": 2}) is True
    assert mod.should_refresh_owned_after_activity({"writeOk": 1}) is True
    assert mod.should_refresh_owned_after_activity({"writeOk": 0, "ambiguousWrite": 1}) is True
    assert mod.should_refresh_owned_after_activity({"writeAttempted": 1, "writeOk": 0, "ambiguousWrite": 0}) is False
    assert mod.should_refresh_owned_after_activity({"writeOk": 0}) is False
    print("  ok  预览与执行结果汇总")


def test_activity_main_postwrite_refresh_flow():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "activity.json")
    state = {"writeOk": 1, "ambiguousWrite": 0, "failAfter": False, "sources": []}

    class FakeClient:
        def __init__(self, cdp=None, headless=False, chromium=None, startup_timeout=60):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def eval(self, js):
            return {
                "ok": True, "applied": True, "writeOk": state["writeOk"],
                "writeAttempted": state.get("writeAttempted", state["writeOk"] + state["ambiguousWrite"]),
                "ambiguousWrite": state["ambiguousWrite"],
                "activities": {
                    "fiveday": {
                        "ok": True, "claimable": 0, "claimed": [], "failed": None,
                        "initial": {"claimableCount": 0}, "final": {"claimableCount": 0},
                    },
                },
            }

    class RefreshError(RuntimeError):
        pass

    fake_refresh = types.SimpleNamespace(
        RefreshError=RefreshError,
        read_and_refresh_owned=lambda client, out_path=None, source="", wait_ms=8000: (
            state["sources"].append(source) or (
                {"ok": False, "error": "timeout", "source": source} if state["failAfter"]
                else {"ok": True, "source": source, "petCount": 2}
            )
        ),
        require_refresh_ok=lambda info, action="": info,
    )
    old_api = mod.load_api_module
    old_refresh = mod.load_preclaim_refresh_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=FakeClient)
    mod.load_preclaim_refresh_module = lambda: fake_refresh
    try:
        # 零写入 --apply 不触发写后刷新
        state.update({"writeOk": 0, "ambiguousWrite": 0, "failAfter": False, "sources": []})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--activities", "fiveday", "--apply", "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0 and state["sources"] == []
        assert json.load(open(out_path, encoding="utf-8")).get("ownedRefreshAfter") is None
        # 写响应超时/不确定（ambiguousWrite）也触发写后刷新，避免缓存与服务端不一致
        state.update({"writeOk": 0, "ambiguousWrite": 1, "failAfter": False, "sources": []})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--activities", "fiveday", "--apply", "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0 and state["sources"] == ["aoqi-activity postwrite"]
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["ownedRefreshAfter"]["ok"] is True and saved["cacheStale"] is False
        assert saved["ambiguousPendingWrite"] == 1 and saved["ambiguousConfirmedWrite"] == 0
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["writeAttempted"] == 1 and summary["writeOk"] == 0 and summary["ambiguousWrite"] == 1
        assert summary["cacheStale"] is False and summary["hasPendingAction"] is True
        assert any(a.get("type") == "verify" and a.get("activity") == "activity-write"
                   for a in summary["needsAction"]), summary
        assert any("写响应不确定" in w for w in summary["warnings"]), summary
        # 成功写请求后触发写后刷新
        state.update({"writeOk": 1, "ambiguousWrite": 0, "failAfter": False, "sources": []})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--activities", "fiveday", "--apply", "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0 and state["sources"] == ["aoqi-activity postwrite"]
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["ownedRefreshAfter"]["ok"] is True and saved["cacheStale"] is False
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["warnings"] == [] and summary["hasPendingAction"] is False
        assert summary["cacheStale"] is False
        # 写后刷新失败必须在汇总里出现 warnings、cacheStale 与 refreshFailed 待办
        state.update({"writeOk": 1, "ambiguousWrite": 0, "failAfter": True, "sources": []})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--activities", "fiveday", "--apply", "--out", out_path, "--throttle-ms", "0"])
        assert rc == 0 and state["sources"] == ["aoqi-activity postwrite"]
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["warnings"] == ["写后拥有缓存刷新失败：timeout"]
        assert summary["cacheStale"] is True and summary["hasPendingAction"] is True
        assert summary["needsAction"][-1]["type"] == "refreshFailed"
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["cacheStale"] is True
        # --strict-refresh：刷新失败返回独立非零退出码 3
        state.update({"writeOk": 1, "ambiguousWrite": 0, "failAfter": True, "sources": []})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--activities", "fiveday", "--apply", "--strict-refresh", "--out", out_path, "--throttle-ms", "0"])
        assert rc == 3
        summary = json.loads(buf.getvalue().strip().splitlines()[-1])
        assert summary["strictRefresh"] is True and summary["cacheStale"] is True
    finally:
        mod.load_api_module = old_api
        mod.load_preclaim_refresh_module = old_refresh
    print("  ok  活动主流程按成功/不确定写请求触发写后刷新并支持严格刷新退出码")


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



def _reback_skin_fixture_state(td=2380, pb=None, cc="", gc="0:1280", tn=40, pl_owned=None):
    pl = []
    for i in range(16):
        if i == 15:
            pl.append(None)
        else:
            pl.append({"sg": bool(pl_owned and i in pl_owned)})
    return {
        "lv": 4, "tn": tn, "tg": 800, "td": td, "cc": cc, "gc": gc, "gbpt": 0,
        "pb": pb if pb is not None else [True, True, True, True, False, True, False, True],
        "ps": [{"pl": pl}], "ep": [1, 30, 70, 110],
    }


def _run_activity_js_with_mock(mod, js_text, state, draw_queue=None, pets=None):
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let state = JSON.parse(JSON.stringify(sc.state));
let petState = JSON.parse(JSON.stringify(sc.pets || []));
let drawQueue = (sc.drawQueue || []).slice();
let ci = 1000;
const calls = [];
const listeners = {};
function buildPets() {
  return petState.map((p) => ({
    id: p.id, raceId: p.raceId, name: p.name || ('精灵' + p.id), level: p.level || 120,
    petAstrolabe: { chains: (p.chains || []).map((ch, ci) => {
      const idx = ch.index !== undefined ? ch.index : ci;
      return { index: idx, slots: (ch.slots || []).map((s, si) => ({
        chainIndex: idx, isLighted: !!s.lit, _defineId: s.defineId || (1000 + si),
        getTraceDefine: () => ({ isExclusive: !!s.ex, id: s.defineId || (1000 + si) }),
      })) };
    }) },
  }));
}
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    calls.push({ cmd, payload: payload == null ? payload : JSON.parse(JSON.stringify(payload)) });
    let resp = { r: 1 };
    if (cmd === '1019_0' && Array.isArray(state.__offlineAi) &&
        state.__offlineAi.map(Number).includes(Number(payload && payload.ai))) {
      resp = { r: -26 };
    } else if (cmd === '1019_0' && Array.isArray(state.__errorAi) &&
               state.__errorAi.map(Number).includes(Number(payload && payload.ai))) {
      resp = { r: -1 };
    } else if (cmd === '1039_1_0') resp = JSON.parse(JSON.stringify(state));
    else if (cmd === '1039_1_1') {
      const dl = drawQueue.length ? [drawQueue.shift()] : [10];
      state.tn -= 20; state.td += 20;
      let g = 0;
      for (const part of String(state.gc || '').split('#')) {
        const kv = part.split(':');
        if (kv[0] === '0') g = Number(kv[1] || 0);
      }
      g = Math.min(1300, g + 20);
      state.gc = '0:' + g;
      if (dl.indexOf(0) >= 0) state.cc = '0:1';
      resp = { r: 1, dl: dl };
    } else if (cmd === '1039_1_2') {
      if (!state.cc) resp = { r: -1 };
      else {
        state.cc = '';
        state.gbpt = Number(state.gbpt || 0) + 1;
        if (payload.ch !== 15) state.ps[0].pl[payload.ch] = { sg: true };
        resp = { r: 1 };
      }
    } else if (cmd === '1039_1_3') {
      if (state.pb[payload.id]) resp = { r: -1 };
      else if (payload.ch === 0 && payload.pi !== undefined && payload.pi >= 0) {
        const pet = petState.find((p) => p.id === payload.pi);
        let lit = false;
        if (pet) {
          for (let ci = 0; ci < (pet.chains || []).length && !lit; ci++) {
            const chain = pet.chains[ci];
            const idx = chain.index !== undefined ? chain.index : ci;
            if (Number(idx) !== Number(payload.i)) continue;
            for (const slot of (chain.slots || [])) {
              if (slot.ex && !slot.lit) { slot.lit = true; lit = true; break; }
            }
          }
        }
        if (!lit) resp = { r: -2 };
        else { state.pb[payload.id] = true; resp = { r: 1 }; }
      } else { state.pb[payload.id] = true; resp = { r: 1 }; }
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => ++ci },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: (name) => name === 'PetDataService' ? { getMyPets: () => buildPets() } : null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls, state, pets: petState }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        state_path = os.path.join(td, "state.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"state": state, "drawQueue": draw_queue or [], "pets": pets or []}, f)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, state_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip())


def test_offline_activity_responses_are_classified():
    mod = load_mod()
    offline_ai = [5920, 5906, 5930, 5942, 5924]
    state = {"__offlineAi": offline_ai}
    js = mod.build_activity_js(["qjfk", "yp-draw", "yp-forge", "yp-preorder", "xnb-pass"],
                               False, 0, 1000)
    r = _run_activity_js_with_mock(mod, js, state)
    out = r["out"]
    assert out["ok"] is True and out["errors"] == []
    assert out["writeAttempted"] == 0
    for name in ("qjfk", "yp-draw", "yp-forge", "yp-preorder", "xnb-pass"):
        act = out["activities"][name]
        assert act["ok"] is True and act["available"] is False
        assert act["unavailable"] == {"code": -26, "reason": "活动已结束或尚未开放"}
        assert act["failed"] is None and act["initial"] is None
        assert act["claimable"] == [] and act["needsSelect"] == []
    summary = mod.summarize(out)
    assert summary["ok"] is True and summary["errors"] == []
    assert summary["needsAction"] == []
    for name in ("qjfk", "yp-draw", "yp-forge", "yp-preorder", "xnb-pass"):
        assert summary["activities"][name]["available"] is False
        assert summary["activities"][name]["unavailable"]["code"] == -26
    active = mod.summarize(out, active_only=True)
    assert active["activeOnly"] is True
    assert active["activities"] == {}
    assert active["filteredUnavailable"] == [
        "qjfk", "yp-draw", "yp-forge", "yp-preorder", "xnb-pass"]
    assert active["needsAction"] == []
    # 非 -26 的读取错误仍必须保持失败并进入 errors
    bad = _run_activity_js_with_mock(mod, js, {"__errorAi": offline_ai})
    assert bad["out"]["ok"] is False
    assert len(bad["out"]["errors"]) == 5
    print("  ok  活动读取 -26 归类为未开放/已结束，非 -26 错误仍报错")


def test_reback_skin_js_mock_flow():
    mod = load_mod()
    # 只读预览：16 个选项、皮肤已拥有状态、保底抽数与 Choice 进度标记
    state = _reback_skin_fixture_state(pl_owned=[11], pb=[True, False, True, True, False, True, False, True])
    preview = mod.build_activity_js(["reback-skin"], False, 0, 8000)
    r = _run_activity_js_with_mock(mod, preview, state)
    out = r["out"]
    assert out["ok"] is True and out["applied"] is False
    act = out["activities"]["reback-skin"]
    assert act["initial"]["lv"] == 4 and act["initial"]["daibiBalance"] == 40
    assert act["initial"]["bigPrizePityDrawsRemaining"] == 1
    assert len(act["options"]) == 16 and act["options"][11]["owned"] is True
    assert act["options"][0]["owned"] is False
    assert act["needsSelect"][0]["kind"] == "skinProgress"
    assert act["claimable"] == [4, 6]
    assert all(c["cmd"] == "1039_1_0" for c in r["calls"])
    # 显式抽奖 1 次并领取固定进度奖励：读 -> 抽 -> 读 -> 领固定 -> 读
    apply_draw = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_draw=1)
    state = _reback_skin_fixture_state(pl_owned=[11])
    r = _run_activity_js_with_mock(mod, apply_draw, state, draw_queue=[10])
    out = r["out"]
    assert out["ok"] is True
    act = out["activities"]["reback-skin"]
    assert [c["cmd"] for c in r["calls"]] == [
        "1039_1_0", "1039_1_1", "1039_1_0", "1039_1_3", "1039_1_3", "1039_1_0"]
    assert r["calls"][1]["payload"].get("ci")
    assert [c["payload"]["id"] for c in r["calls"] if c["cmd"] == "1039_1_3"] == [4, 6]
    assert act["draws"][0]["ok"] is True and act["draws"][0]["dl"] == [10]
    assert act["final"]["daibiBalance"] == 20 and act["final"]["progressValue"] == 2400
    assert act["final"]["fixedClaimable"] == [] and sorted(act["claimed"]) == [4, 6]
    # 皮肤任选选择：待选状态 -> 发送 ch=option -> 回读确认待选清空且所选皮肤已拥有
    state = _reback_skin_fixture_state(pb=[True] * 8, cc="0:1", pl_owned=[11])
    select_cfg = {"task": "/tmp/x", "option": 0, "choice": "中二少年·无敌", "name": "中二少年·无敌", "kind": "PetSkin"}
    apply_select = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_select=select_cfg)
    r = _run_activity_js_with_mock(mod, apply_select, state)
    out = r["out"]
    assert out["ok"] is True
    act = out["activities"]["reback-skin"]
    assert [c["cmd"] for c in r["calls"]][0:3] == ["1039_1_0", "1039_1_2", "1039_1_0"]
    sel_call = next(c for c in r["calls"] if c["cmd"] == "1039_1_2")
    assert sel_call["payload"]["id"] == 0 and sel_call["payload"]["ch"] == 0
    assert act["select"]["verified"] is True and act["select"]["ok"] is True
    assert act["final"]["pendingSelect"] is False
    assert act["finalOptions"][0]["owned"] is True
    # 已拥有的皮肤不允许重复选择，且不能发送选择写请求
    state = _reback_skin_fixture_state(pb=[True] * 8, cc="0:1", pl_owned=[11])
    owned_cfg = {"task": "/tmp/x", "option": 11, "choice": "P92·正理", "name": "P92·正理", "kind": "PetSkin"}
    apply_owned = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_select=owned_cfg)
    r = _run_activity_js_with_mock(mod, apply_owned, state)
    out = r["out"]
    assert out["ok"] is False and out["activities"]["reback-skin"]["ok"] is False
    assert "已拥有" in out["activities"]["reback-skin"]["failed"]["error"]
    assert [c["cmd"] for c in r["calls"]] == ["1039_1_0"]
    print("  ok  回归抽皮肤只读预览、显式抽奖、固定进度领取与皮肤任选回读（Node mock）")


def _reback_skin_progress_pets():
    return [
        {"id": 501, "raceId": 7272, "name": "候选精灵甲",
         "chains": [{"index": 0, "slots": [{"ex": True, "lit": False, "defineId": 9001}]}]},
        {"id": 502, "raceId": 7272, "name": "候选精灵乙",
         "chains": [{"index": 0, "slots": [{"ex": True, "lit": False, "defineId": 9002}]},
                    {"index": 1, "slots": [{"ex": True, "lit": False, "defineId": 9003}]}]},
        {"id": 503, "raceId": 7272, "name": "已激活精灵",
         "chains": [{"index": 0, "slots": [{"ex": True, "lit": True, "defineId": 9004}]}]},
        {"id": 504, "raceId": 1234, "name": "非候选精灵",
         "chains": [{"index": 0, "slots": [{"ex": True, "lit": False, "defineId": 9005}]}]},
    ]


def test_reback_skin_progress_choice_js_mock_flow():
    mod = load_mod()
    pets = _reback_skin_progress_pets()
    # 只读预览：Choice 进度奖励展开选项与可激活专属星迹的背包候选精灵
    state = _reback_skin_fixture_state(
        td=800, pb=[True, False, True, True, True, True, True, True])
    js = mod.build_activity_js(["reback-skin"], False, 0, 8000)
    r = _run_activity_js_with_mock(mod, js, state, pets=pets)
    out = r["out"]
    assert out["ok"] is True
    act = out["activities"]["reback-skin"]
    assert [p["id"] for p in act["eligiblePets"]] == [501, 502]
    assert act["eligiblePets"][0]["chains"] == [0] and act["eligiblePets"][1]["chains"] == [0, 1]
    assert len(act["needsSelect"]) == 1
    need = act["needsSelect"][0]
    assert need["kind"] == "skinProgress" and need["index"] == 1
    assert need["options"] == ["放入精灵激活专属星迹", "聚星精华*50"]
    assert [o["kind"] for o in need["optionDetails"]] == ["StrengthenCombo", "Material"]
    assert [p["id"] for p in need["eligiblePets"]] == [501, 502]
    assert all(c["cmd"] == "1039_1_0" for c in r["calls"])

    # 昵称卡 Choice：按 FUSION_OR 选项下标发送 ch，写后回读 pb
    state = _reback_skin_fixture_state(
        td=340, pb=[False, True, True, True, True, True, True, True])
    cfg = {"task": "/tmp/x", "index": 0, "option": 1, "choice": "林踪传奇昵称卡",
           "name": "林踪传奇昵称卡", "kind": "Material", "choiceType": "nickname", "material": "128:2:1"}
    js = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_progress_select=cfg)
    r = _run_activity_js_with_mock(mod, js, state, pets=pets)
    out = r["out"]
    assert out["ok"] is True
    act = out["activities"]["reback-skin"]
    assert [c["cmd"] for c in r["calls"]] == ["1039_1_0", "1039_1_3", "1039_1_0", "1039_1_0"]
    payload = r["calls"][1]["payload"]
    assert payload["id"] == 0 and payload["ch"] == 1 and payload.get("ci") and "pi" not in payload and "bi" not in payload
    assert act["progressSelect"]["ok"] is True and act["progressSelect"]["verified"] is True
    assert r["state"]["pb"][0] is True and act["claimed"] == [0]

    # 专属星迹精灵分支：ch=0 + pi + 未点亮专属星迹链 i，写后回读 pb 与该链点亮
    state = _reback_skin_fixture_state(
        td=800, pb=[True, False, True, True, True, True, True, True])
    cfg = {"task": "/tmp/x", "index": 1, "option": 0, "choice": "放入精灵激活专属星迹",
           "name": "放入精灵激活专属星迹", "kind": "StrengthenCombo", "choiceType": "strengthenCombo",
           "combo": "83", "pet": 501, "chain": -1}
    js = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_progress_select=cfg)
    r = _run_activity_js_with_mock(mod, js, state, pets=pets)
    out = r["out"]
    assert out["ok"] is True
    act = out["activities"]["reback-skin"]
    assert [c["cmd"] for c in r["calls"]] == ["1039_1_0", "1039_1_3", "1039_1_0", "1039_1_0"]
    payload = r["calls"][1]["payload"]
    assert payload["id"] == 1 and payload["ch"] == 0 and payload["pi"] == 501 and payload["i"] == 0
    assert payload["bi"] == 0 and payload.get("ci")
    assert act["progressSelect"]["verified"] is True
    assert act["progressSelect"]["petAfter"] == {"id": 501, "remainingUnlitExclusiveChains": []}
    assert r["pets"][0]["chains"][0]["slots"][0]["lit"] is True
    assert [p["id"] for p in act["finalEligiblePets"]] == [502]
    assert act["claimed"] == [1]

    # 专属星迹材料补偿分支：ch=1、pi=-1、bi=0
    state = _reback_skin_fixture_state(
        td=800, pb=[True, False, True, True, True, True, True, True])
    cfg = {"task": "/tmp/x", "index": 1, "option": 1, "choice": "聚星精华*50",
           "name": "聚星精华*50", "kind": "Material", "choiceType": "strengthenCombo",
           "combo": "83", "material": "4:2078:50"}
    js = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_progress_select=cfg)
    r = _run_activity_js_with_mock(mod, js, state, pets=pets)
    out = r["out"]
    assert out["ok"] is True
    act = out["activities"]["reback-skin"]
    payload = next(c["payload"] for c in r["calls"] if c["cmd"] == "1039_1_3")
    assert payload["id"] == 1 and payload["ch"] == 1 and payload["pi"] == -1 and payload["bi"] == 0
    assert act["progressSelect"]["verified"] is True and act["claimed"] == [1]

    # 多条未点亮专属星迹链且未指定 chain：拒绝写请求
    state = _reback_skin_fixture_state(
        td=800, pb=[True, False, True, True, True, True, True, True])
    cfg = {"task": "/tmp/x", "index": 1, "option": 0, "choice": "放入精灵激活专属星迹",
           "name": "放入精灵激活专属星迹", "kind": "StrengthenCombo", "choiceType": "strengthenCombo",
           "combo": "83", "pet": 502, "chain": -1}
    js = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_progress_select=cfg)
    r = _run_activity_js_with_mock(mod, js, state, pets=pets)
    out = r["out"]
    assert out["ok"] is False and "多条未点亮专属星迹链" in out["activities"]["reback-skin"]["failed"]["error"]
    assert [c["cmd"] for c in r["calls"]] == ["1039_1_0"]

    # 已全部激活专属星迹的精灵不可选：拒绝写请求
    state = _reback_skin_fixture_state(
        td=800, pb=[True, False, True, True, True, True, True, True])
    cfg = {"task": "/tmp/x", "index": 1, "option": 0, "choice": "放入精灵激活专属星迹",
           "name": "放入精灵激活专属星迹", "kind": "StrengthenCombo", "choiceType": "strengthenCombo",
           "combo": "83", "pet": 503, "chain": -1}
    js = mod.build_activity_js(["reback-skin"], True, 0, 8000, reback_skin_progress_select=cfg)
    r = _run_activity_js_with_mock(mod, js, state, pets=pets)
    out = r["out"]
    assert out["ok"] is False and "已激活全部专属星迹" in out["activities"]["reback-skin"]["failed"]["error"]
    assert [c["cmd"] for c in r["calls"]] == ["1039_1_0"]
    print("  ok  回归抽皮肤 Choice 进度奖励预览、选项 payload 与回读校验（Node mock）")



def test_yp_preview_rules_and_config():
    mod = load_mod()
    assert mod.YP_PREVIEW_ACT_ID == 5919
    assert mod.YP_PREVIEW_COIN_IDS == [3299, 3300, 3301, 3302]
    assert mod.YP_PREVIEW_COIN_NAMES == ["秘宝库货币", "银棘魔瞳", "无枝妄果", "裂变星核"]
    assert [w["totalMax"] for w in mod.YP_PREVIEW_WEEKS] == [820, 870, 870, 870]
    assert len(mod.YP_PREVIEW_GOODS) == 16
    goods = {g["index"]: g for g in mod.YP_PREVIEW_GOODS}
    assert [g["serverIndex"] for g in mod.YP_PREVIEW_GOODS] == list(range(1, 17))
    assert goods[0]["kind"] == "Strengthen" and goods[0]["comboType"] == "43" and goods[0]["limit"] == 2
    assert 6471 in goods[0]["candidates"] and 7664 in goods[0]["candidates"]
    assert goods[8]["kind"] == "Strengthen" and goods[8]["comboType"] == "34" and goods[8]["limit"] == 1
    assert 6471 in goods[8]["candidates"] and 7688 in goods[8]["candidates"]
    assert goods[1]["kind"] == "BatchMaterial" and goods[1]["grantId"] == 3092 and goods[1]["grantCount"] == 40
    assert goods[4]["kind"] == "Material" and goods[4]["grantType"] == 139 and goods[4]["grantId"] == 20
    assert goods[12]["grantId"] == 21 and goods[14]["grantId"] == 1 and goods[14]["grantCount"] == 1000000
    assert sum(1 for g in mod.YP_PREVIEW_GOODS if g["kind"] == "Strengthen") == 2
    forbidden = {g["index"] for g in mod.YP_PREVIEW_GOODS if g.get("forbiddenReason")}
    assert forbidden == {1, 2, 3, 5, 6, 7, 9, 10, 11, 13, 15}
    for idx in forbidden:
        assert "禁止兑换" in goods[idx]["forbiddenReason"]
    for idx in (0, 4, 8, 12, 14):
        assert "forbiddenReason" not in goods[idx]
    js = mod.build_activity_js(["yp-preview"], False, 1050, 8000)
    assert "g.forbiddenReason" in js and "!g.forbiddenReason" in js
    assert "yp-preview" in mod.SUPPORTED
    print("  ok  四期宝库活动配置与常量（账号级禁换覆盖神觉水晶/神觉源灵/聚星石/金豆/拓星精华/微灵星元）")


def test_yp_preview_plan_config():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        task = os.path.join(td, "task.json")
        owned = os.path.join(td, "aoqi-owned.json")
        with open(task, "w", encoding="utf-8") as f:
            f.write("{}")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": [
                {"id": 101, "raceId": 6471, "name": "[灵初]测试精灵甲", "bag": "pack"},
                {"id": 102, "raceId": 6482, "name": "[灵初]测试精灵乙", "bag": "pack"},
                {"id": 103, "raceId": 9999, "name": "[灵初]非候选精灵", "bag": "pack"},
                {"id": 104, "raceId": 6471, "name": "[灵初]仓库精灵", "bag": "storage"},
            ]}, f, ensure_ascii=False)
        assert mod.build_yp_preview_plan_config(None, None, None, ["yp-preview"], False, owned) is None
        try:
            mod.build_yp_preview_plan_config(task, "0:1", ["0:101"], ["yp-preview"], False, owned)
        except SystemExit:
            pass
        else:
            raise AssertionError("缺少 --apply 应被拒绝")
        calls = []
        class R:
            returncode = 0
            stdout = ""; stderr = ""
        old_run = core_mod.subprocess.run
        def fake_run(cmd, **kw):
            calls.append(cmd)
            return R()
        core_mod.subprocess.run = fake_run
        try:
            rows = mod.build_yp_preview_plan_config(
                task, "0:2,4:1,12:1,8:1", ["0:101", "0:101", "8:101"], ["yp-preview"], True, owned,
            )
            assert [r["index"] for r in rows] == [0, 0, 4, 12, 8]
            assert [r["qty"] for r in rows] == [1, 1, 1, 1, 1]
            assert [r["petId"] for r in rows] == [101, 101, 0, 0, 101]
            assert [r["petRaceId"] for r in rows] == [6471, 6471, 0, 0, 6471]
            assert [r["petName"] for r in rows] == ["[灵初]测试精灵甲", "[灵初]测试精灵甲", "", "", "[灵初]测试精灵甲"]
            assert rows[0]["guardChoice"] == "0:指定精灵单个元魂满级[1/2]→6471 [灵初]测试精灵甲（实例101）"
            assert rows[1]["guardChoice"] == "0:指定精灵单个元魂满级[2/2]→6471 [灵初]测试精灵甲（实例101）"
            assert rows[2]["guardChoice"] == "4:年费元魂任选礼包×1"
            assert rows[3]["guardChoice"] == "12:指定年费神源兽任选1只×1"
            assert rows[4]["guardChoice"] == "8:指定精灵装备1颗红星→6471 [灵初]测试精灵甲（实例101）"
            assert all(c[-2:] == ["--surface", "兑换：" + row["guardChoice"]] for c, row in zip(calls, rows))
            assert all("--task" in c for c in calls)
            # 显式 raceId 可校验通过；raceId 不一致/缺失目标/非背包/非候选/重复 index/超限购/未知 index 均拒绝
            rows_race = mod.build_yp_preview_plan_config(
                task, "8:1", ["8:101:6471"], ["yp-preview"], True, owned,
            )
            assert rows_race[0]["petRaceId"] == 6471 and rows_race[0]["petName"] == "[灵初]测试精灵甲"
            for plan, targets, owned_path in [
                ("0:2", ["0:101"], owned),
                ("1:1", [], owned),
                ("1:1,1:2", [], owned),
                ("2:1", [], owned),
                ("3:1", [], owned),
                ("5:1", [], owned),
                ("9:1", [], owned),
                ("10:1", [], owned),
                ("13:1", [], owned),
                ("0:3", ["0:101"] * 3, owned),
                ("8:2", ["8:101", "8:101"], owned),
                ("99:1", [], owned),
                ("0:1", ["0:999"], owned),
                ("0:1", ["0:104"], owned),
                ("8:1", ["8:103"], owned),
                ("8:1", ["8:101:6482"], owned),
                ("0:1", ["0:101"], os.path.join(td, "missing.json")),
            ]:
                try:
                    mod.build_yp_preview_plan_config(task, plan, targets, ["yp-preview"], True, owned_path)
                except SystemExit:
                    pass
                else:
                    raise AssertionError(f"非法计划未被拒绝：{plan} {targets} {owned_path}")
        finally:
            core_mod.subprocess.run = old_run
        assert mod.needs_owned_refresh_before_apply(["yp-preview"], None, None, rows) is True
        assert mod.needs_owned_refresh_before_apply(["yp-preview"], None, None, []) is False
        assert mod.needs_owned_refresh_before_apply(["qjfk"], None, {"rewardType": "Material"}) is False
        assert mod.needs_owned_refresh_before_apply(["qjfk"], None, {"rewardType": "Strengthen"}) is True
        assert mod.needs_owned_refresh_before_apply(["qjfk"], None, {"rewardType": "PetPool"}) is True
    print("  ok  四期宝库计划解析、强化目标精灵身份解析与兑换门禁")


def _run_yp_preview_js_with_mock(mod, js_text, state):
    meta = {}
    coin_ids = {}
    for g in mod.YP_PREVIEW_GOODS:
        meta[str(g["serverIndex"])] = {
            "index": g["index"], "cost": g["cost"], "tokenType": g["tokenType"],
            "limit": g["limit"], "kind": g["kind"], "comboType": g.get("comboType", ""),
        }
    for i, cid in enumerate(mod.YP_PREVIEW_COIN_IDS):
        coin_ids[str(i)] = cid
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const state = sc.state;
const meta = sc.meta;
const coinIds = sc.coinIds;
const calls = [];
let ci = 2000;
const listeners = {};
const MAX_BADGE = 100;
function buildPets() {
  return state.pets.map((p) => ({
    id: p.id, raceId: p.raceId, name: p.name || ('精灵' + p.id), level: p.level || 120,
    petBadge: { slots: (p.badgeSlots || []).map((s) => ({ jobId: s.jobId, jobLevel: s.jobLevel, exclusiveId: s.exclusiveId || 0, isActivateExclusive: !!s.isActivateExclusive })) },
    starGod: { slots: (p.starGodSlots || []).map((s) => ({ state: s.state, _defineId: s._defineId, quality: s.quality || 0, _level: s._level || 0, _defineIdSource: s._defineIdSource || 0 })) },
    starGodUniquePack: p.starGodUniquePack || [],
  }));
}
function rewardRaw() {
  const raw = { tc: state.tc.slice(), dc: state.dc.slice() };
  for (let i = 1; i <= 16; i++) raw['b' + i] = { ['b' + i]: Number(state.counts[String(i)] || 0) };
  return raw;
}
const services = {
  PetDataService: { getMyPets: () => buildPets() },
  PetBadgeService: { getMaxLevel: (jobId) => Number(jobId) > 0 ? MAX_BADGE : 0 },
  IdealPetService: { hasConfig: () => true, getHypotheticalPet: () => ({ stargod: { getFullDefines: () => [5001] } }) },
  StarGodItemService: { getStarGodItemById: (id) => Number(id) === 5001 ? { _quality: 6, _name: '红命', _limited: false } : (Number(id) === 9002 ? { _quality: 6, _name: '旧红', _limited: false } : null) },
  StarGodService: {
    getPropertyByDefineId: (id) => Number(id) === 5001 ? 1 : (Number(id) === 9002 ? 2 : 0),
    checkCanEquipStargodOnPet: () => 1,
  },
};
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    calls.push({ cmd, payload: payload == null ? payload : JSON.parse(JSON.stringify(payload)) });
    let resp = { r: 1 };
    if (cmd === '1019_0') {
      resp = payload && Number(payload.ai) === 5919 ? rewardRaw() : { r: -26 };
    } else if (cmd === '1019_1') {
      const m = meta[String(payload.bi)];
      if (!m || Number(payload.ai) !== 5919) resp = { r: -26 };
      else if (m.kind === 'Strengthen') {
        if (Number(payload.ch) !== 0) resp = { r: -1 };
        else if (m.comboType === '43') {
          const pet = state.pets.find((p) => p.id === Number(payload.pi));
          const slot = pet && pet.badgeSlots[Number(payload.x)];
          if (!slot || payload.y !== 0 || slot.jobLevel >= MAX_BADGE) resp = { r: -1 };
          else {
            slot.jobLevel = MAX_BADGE;
            state.counts[String(payload.bi)] = Number(state.counts[String(payload.bi)] || 0) + 1;
            state.coins[String(coinIds[m.tokenType])] -= m.cost;
            resp = { r: 1 };
          }
        } else if (m.comboType === '34') {
          const pet = state.pets.find((p) => p.id === Number(payload.pi));
          const slot = pet && pet.starGodSlots[Number(payload.si)];
          if (!slot || !(Number(payload.di) > 0) || slot.state !== 0) resp = { r: -1 };
          else {
            pet.starGodSlots[Number(payload.si)] = { state: 1, _defineId: Number(payload.di), quality: 6, _level: 1 };
            state.counts[String(payload.bi)] = Number(state.counts[String(payload.bi)] || 0) + 1;
            state.coins[String(coinIds[m.tokenType])] -= m.cost;
            resp = { r: 1 };
          }
        } else resp = { r: -1 };
      } else {
        const n = Number(payload.n || 0);
        const used = Number(state.counts[String(payload.bi)] || 0);
        const need = m.cost * n;
        if (!(n > 0) || (m.limit > 0 && used + n > m.limit) || Number(state.coins[String(coinIds[m.tokenType])] || 0) < need) resp = { r: -1 };
        else {
          state.counts[String(payload.bi)] = used + n;
          state.coins[String(coinIds[m.tokenType])] -= need;
          resp = { r: 1 };
        }
      }
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => ++ci, getMyMaterilaById: (type, id) => Number(state.coins[String(id)] || 0) },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: (name) => services[name] || null },
  IdealPetEraTemplate: { _allValues: [{ dataIndex: 7 }] },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls, state }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        state_path = os.path.join(td, "state.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"state": state, "meta": meta, "coinIds": coin_ids}, f)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, state_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip())


def _yp_preview_fixture_state():
    return {
        "tc": [750, 870, 460, 260],
        "dc": [0, 210, 260, 260],
        "coins": {"3299": 750, "3300": 870, "3301": 460, "3302": 260},
        "counts": {str(i): 0 for i in range(1, 17)},
        "pets": [
            {"id": 101, "raceId": 6471, "name": "测试精灵甲",
             "badgeSlots": [{"jobId": 11, "jobLevel": 10}, {"jobId": 12, "jobLevel": 60}, {"jobId": 0, "jobLevel": 0}],
             "starGodSlots": [
                 {"state": 0, "_defineId": 0, "quality": 0, "_level": 0},
                 {"state": 1, "_defineId": 9002, "quality": 6, "_level": 1},
                 {"state": 1, "_defineId": 9002, "quality": 6, "_level": 1},
                 {"state": 1, "_defineId": 9002, "quality": 6, "_level": 1},
                 {"state": 1, "_defineId": 9002, "quality": 6, "_level": 1},
                 {"state": 1, "_defineId": 9002, "quality": 6, "_level": 1},
             ]},
            {"id": 102, "raceId": 6482, "name": "测试精灵乙",
             "badgeSlots": [{"jobId": 11, "jobLevel": 5}],
             "starGodSlots": [{"state": 0, "_defineId": 0, "quality": 0, "_level": 0}]},
        ],
    }


def test_yp_preview_js_mock_flow():
    mod = load_mod()
    state = _yp_preview_fixture_state()
    js = mod.build_activity_js(["yp-preview"], False, 0, 4000)
    r = _run_yp_preview_js_with_mock(mod, js, state)
    out = r["out"]
    assert out["ok"] is True and out["applied"] is False
    act = out["activities"]["yp-preview"]
    assert act["readOnly"] is True and act["ok"] is True
    assert act["initial"]["coins"] == [750, 870, 460, 260]
    assert [w["coinBalance"] for w in act["weeks"]] == [750, 870, 460, 260]
    assert [w["totalMax"] for w in act["weeks"]] == [820, 870, 870, 870]
    assert len(act["goods"]) == 16
    assert act["goods"][0]["kind"] == "Strengthen" and act["goods"][0]["requiresPet"] is True
    assert act["goods"][0]["comboType"] == "43" and act["goods"][0]["remainingTimes"] == 2
    assert act["goods"][0]["affordableTimes"] == 2
    assert act["goods"][0]["eligiblePetCount"] == 2 and act["goods"][0]["eligibilityReadError"] == ""
    ep43 = act["goods"][0]["eligiblePets"]
    assert [(p["petId"], p["raceId"], p["name"], p["missingBadgeSlots"]) for p in ep43] == [
        (101, 6471, "测试精灵甲", 2), (102, 6482, "测试精灵乙", 1),
    ]
    assert act["goods"][8]["comboType"] == "34" and act["goods"][8]["affordableTimes"] == 1
    ep34 = act["goods"][8]["eligiblePets"]
    assert act["goods"][8]["eligiblePetCount"] == 1
    assert [(p["petId"], p["raceId"], p["name"], p["redStarPlan"]["defineId"], p["redStarPlan"]["slot"]) for p in ep34] == [
        (101, 6471, "测试精灵甲", 5001, 0),
    ]
    assert act["goods"][1]["name"] == "神觉水晶*40" and act["goods"][1]["grant"] == {"type": 4, "id": 3092, "count": 40}
    assert act["goods"][1]["eligiblePets"] == [] and act["goods"][1]["eligiblePetCount"] == 0
    assert act["goods"][1]["forbidden"] is True and "禁止兑换神觉水晶" in act["goods"][1]["forbiddenReason"]
    assert 0 in act["initial"]["exchangeableIndices"]
    assert set(act["initial"]["exchangeableIndices"]) == set(range(16)) - {1, 2, 3, 5, 6, 7, 9, 10, 11, 13, 15}
    assert len(act["exchangeableGoods"]) == 5
    assert [c["cmd"] for c in r["calls"]] == ["1019_0"]
    assert r["calls"][0]["payload"] == {"ai": 5919}

    # 显式计划执行：组合43连续两次（槽0/槽1）+ 批量材料 + 组合34红星；写后回读校验
    state = _yp_preview_fixture_state()
    rows = [
        {"seq": 1, "index": 0, "serverIndex": 1, "name": "指定精灵单个元魂满级", "kind": "Strengthen", "comboType": "43", "qty": 1, "cost": 100, "tokenType": 0, "petId": 101, "petRaceId": 6471, "petName": "测试精灵甲", "guardChoice": "0:指定精灵单个元魂满级[1/2]→6471 测试精灵甲（实例101）"},
        {"seq": 2, "index": 0, "serverIndex": 1, "name": "指定精灵单个元魂满级", "kind": "Strengthen", "comboType": "43", "qty": 1, "cost": 100, "tokenType": 0, "petId": 101, "petRaceId": 6471, "petName": "测试精灵甲", "guardChoice": "0:指定精灵单个元魂满级[2/2]→6471 测试精灵甲（实例101）"},
        {"seq": 3, "index": 4, "serverIndex": 5, "name": "年费元魂任选礼包", "kind": "Material", "comboType": "", "qty": 1, "cost": 180, "tokenType": 1, "petId": 0, "petRaceId": 0, "petName": "", "guardChoice": "4:年费元魂任选礼包×1"},
        {"seq": 4, "index": 8, "serverIndex": 9, "name": "指定精灵装备1颗红星", "kind": "Strengthen", "comboType": "34", "qty": 1, "cost": 200, "tokenType": 2, "petId": 101, "petRaceId": 6471, "petName": "测试精灵甲", "guardChoice": "8:指定精灵装备1颗红星→6471 测试精灵甲（实例101）"},
    ]
    js = mod.build_activity_js(["yp-preview"], True, 0, 4000, yp_preview_plan=rows)
    r = _run_yp_preview_js_with_mock(mod, js, state)
    out = r["out"]
    assert out["ok"] is True and out["applied"] is True, out
    act = out["activities"]["yp-preview"]
    assert act["ok"] is True and act["verified"] is True and act["failed"] is None
    assert [c["cmd"] for c in r["calls"]] == ["1019_0", "1019_1", "1019_1", "1019_1", "1019_1", "1019_0"]
    writes = [c["payload"] for c in r["calls"] if c["cmd"] == "1019_1"]
    assert writes[0]["ai"] == 5919 and writes[0]["bi"] == 1 and writes[0]["ch"] == 0 and writes[0]["pi"] == 101
    assert writes[0]["x"] == 0 and writes[0]["y"] == 0 and writes[0].get("ci")
    assert writes[1]["x"] == 1 and writes[1]["y"] == 0 and writes[1]["pi"] == 101
    assert writes[2]["bi"] == 5 and writes[2]["n"] == 1 and "ch" not in writes[2]
    assert writes[3]["bi"] == 9 and writes[3]["si"] == 0 and writes[3]["di"] == 5001 and writes[3]["pi"] == 101
    final_state = r["state"]
    assert final_state["coins"]["3299"] == 550 and final_state["coins"]["3300"] == 690 and final_state["coins"]["3301"] == 260
    assert final_state["pets"][0]["badgeSlots"][0]["jobLevel"] == 100
    assert final_state["pets"][0]["badgeSlots"][1]["jobLevel"] == 100
    assert final_state["pets"][0]["starGodSlots"][0]["quality"] == 6
    assert act["final"]["coins"] == [550, 690, 260, 260]
    goods_after = {g["serverIndex"]: g for g in act["goods"]}
    assert goods_after[1]["totalTake"] == 2 and goods_after[1]["remainingTimes"] == 0
    assert goods_after[5]["totalTake"] == 1 and goods_after[5]["remainingTimes"] == 0
    assert goods_after[9]["totalTake"] == 1 and goods_after[9]["remainingTimes"] == 0
    assert [w["seq"] for w in act["writes"]] == [1, 2, 3, 4]
    assert act["plan"][0]["petRaceId"] == 6471 and act["plan"][0]["petName"] == "测试精灵甲"
    assert act["writes"][0]["petRaceId"] == 6471 and act["writes"][0]["petName"] == "测试精灵甲"
    assert act["writes"][3]["starName"] == "红命" and act["writes"][3]["slot"] == 0
    # 预检失败：目标精灵只剩 1 个未满元魂槽，但计划兑换 2 次，不得发送任何写请求
    state = _yp_preview_fixture_state()
    state["pets"][1]["badgeSlots"] = [{"jobId": 11, "jobLevel": 5}]
    rows_bad = [
        {"seq": 1, "index": 0, "serverIndex": 1, "name": "指定精灵单个元魂满级", "kind": "Strengthen", "comboType": "43", "qty": 1, "cost": 100, "tokenType": 0, "petId": 102, "petRaceId": 6482, "petName": "测试精灵乙", "guardChoice": "0:指定精灵单个元魂满级[1/2]→6482 测试精灵乙（实例102）"},
        {"seq": 2, "index": 0, "serverIndex": 1, "name": "指定精灵单个元魂满级", "kind": "Strengthen", "comboType": "43", "qty": 1, "cost": 100, "tokenType": 0, "petId": 102, "petRaceId": 6482, "petName": "测试精灵乙", "guardChoice": "0:指定精灵单个元魂满级[2/2]→6482 测试精灵乙（实例102）"},
    ]
    js = mod.build_activity_js(["yp-preview"], True, 0, 4000, yp_preview_plan=rows_bad)
    r = _run_yp_preview_js_with_mock(mod, js, state)
    out = r["out"]
    assert out["ok"] is False and out["activities"]["yp-preview"]["failed"]["stage"] == "preflight"
    assert "没有足够的未满级元魂槽" in out["activities"]["yp-preview"]["failed"]["error"]
    assert [c["cmd"] for c in r["calls"]] == ["1019_0"]
    # 强化项目标缺少名称或与背包实际不一致时，预检直接阻断，不发送写请求
    state = _yp_preview_fixture_state()
    rows_identity = [
        {"seq": 1, "index": 0, "serverIndex": 1, "name": "指定精灵单个元魂满级", "kind": "Strengthen", "comboType": "43", "qty": 1, "cost": 100, "tokenType": 0, "petId": 101, "petRaceId": 6471, "petName": "", "guardChoice": "0:指定精灵单个元魂满级→6471 （实例101）"},
        {"seq": 2, "index": 8, "serverIndex": 9, "name": "指定精灵装备1颗红星", "kind": "Strengthen", "comboType": "34", "qty": 1, "cost": 200, "tokenType": 2, "petId": 101, "petRaceId": 6471, "petName": "错误名字", "guardChoice": "8:指定精灵装备1颗红星→6471 错误名字（实例101）"},
    ]
    js = mod.build_activity_js(["yp-preview"], True, 0, 4000, yp_preview_plan=rows_identity)
    r = _run_yp_preview_js_with_mock(mod, js, state)
    out = r["out"]
    assert out["ok"] is False and out["activities"]["yp-preview"]["failed"]["stage"] == "preflight"
    assert "必须明确目标精灵" in out["activities"]["yp-preview"]["failed"]["error"] or "与计划不一致" in out["activities"]["yp-preview"]["failed"]["error"]
    assert [c["cmd"] for c in r["calls"]] == ["1019_0"]
    # 计划中的账号级禁换商品必须在预检阶段阻断，不发送写请求
    state = _yp_preview_fixture_state()
    rows_forbidden = [
        {"seq": 1, "index": 1, "serverIndex": 2, "name": "神觉水晶*40", "kind": "BatchMaterial", "comboType": "", "qty": 1, "cost": 40, "tokenType": 0, "petId": 0, "petRaceId": 0, "petName": "", "guardChoice": "1:神觉水晶*40×1"},
    ]
    js = mod.build_activity_js(["yp-preview"], True, 0, 4000, yp_preview_plan=rows_forbidden)
    r = _run_yp_preview_js_with_mock(mod, js, state)
    out = r["out"]
    assert out["ok"] is False and out["activities"]["yp-preview"]["failed"]["stage"] == "preflight"
    assert "禁止兑换神觉水晶" in out["activities"]["yp-preview"]["failed"]["error"]
    assert [c["cmd"] for c in r["calls"]] == ["1019_0"]
    # 汇总输出保留宝库字段，但不输出全量 goods（避免把已换完/售罄商品当成待兑换项）
    summary = mod.summarize(out)
    yp = summary["activities"]["yp-preview"]
    assert yp["ok"] is False and yp["failed"]["stage"] == "preflight"
    assert "goods" not in yp and yp["exchangeableGoodCount"] == len(yp["exchangeableGoods"])
    assert yp["soldOutGoodCount"] == 0
    sold_out = mod.summarize({"ok": True, "activities": {"yp-preview": {
        "ok": True,
        "goods": [{"name": "已换完", "remainingTimes": 0},
                  {"name": "禁换品", "remainingTimes": 1, "forbiddenReason": "账号规则禁止兑换测试材料"}],
        "exchangeableGoods": [],
    }}})
    assert "goods" not in sold_out["activities"]["yp-preview"]
    assert sold_out["activities"]["yp-preview"]["soldOutGoodCount"] == 1
    assert sold_out["activities"]["yp-preview"]["forbiddenGoodCount"] == 1
    assert sold_out["needsAction"] == []
    print("  ok  四期宝库只读预览、批量/强化 plan 执行与写后回读（Node mock）")


def _qjfk_mock_state(opened_index: int, material_key: str, initial_qty: int,
                     expected_bi: int, expected_ch: int, delta: int):
    raw = {"_cmd": "1019_0", "ai": 5920, "r": 1, "gc0": 1, "t": 0}
    for r in mod_qjfk_rewards():
        idx = r["index"]
        raw[f"b{idx}"] = {f"b{idx}": 1 if idx == opened_index else 0}
        raw[f"b{100 + idx}"] = {"oo": False}
    return {
        "raw": raw,
        "materials": {material_key: initial_qty},
        "expect": {"bi": expected_bi, "ch": expected_ch, "key": material_key, "delta": delta},
    }


def mod_qjfk_rewards():
    return load_mod().QJFK_REWARDS


def _run_qjfk_material_js_with_mock(js_text, state):
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let state = JSON.parse(JSON.stringify(sc));
let ci = 100;
const calls = [];
const listeners = {};
const petListeners = {};
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    calls.push({ cmd, payload: payload == null ? payload : JSON.parse(JSON.stringify(payload)) });
    let resp = { r: 1 };
    if (cmd === '1019_0') resp = JSON.parse(JSON.stringify(state.raw));
    else if (cmd === '1019_1') {
      const exp = state.expect;
      if (exp.ambiguousWrite) {
        resp = { __timeout: true };
      } else {
        const ok = payload && payload.bi === exp.bi && payload.ch === exp.ch &&
          payload.ai === 5920 && payload.ci && !Object.prototype.hasOwnProperty.call(payload, 'pi');
        if (!ok) resp = { r: -1 };
        else {
          state.raw['b' + exp.bi].oo = true;
          if (exp.key) state.materials[exp.key] = Number(state.materials[exp.key] || 0) + exp.delta;
          if (exp.addPet) {
            if (!Array.isArray(state.pets)) state.pets = [];
            state.pets.push(exp.addPet);
          }
          resp = { r: 1, _cmd: '1019_1' };
        }
      }
    } else if (cmd === '1022_1') {
      const ev = state.expect.evolve || {};
      if (state.expect.evolveAmbiguous) {
        resp = { __timeout: true };
        if (state.expect.evolveAmbiguousApplied) {
          const ev = state.expect.evolve || {};
          const pet = (state.pets || []).find((p) => p.id === ev.pi);
          if (pet) pet.raceId = ev.ri;
        }
      } else if (state.expect.evolveDollar) {
        resp = { r: 1, $: -1 };
      } else {
        const ok = !state.expect.evolveFail && payload && payload.pi === ev.pi && payload.ri === ev.ri &&
          payload.evi === ev.evi && payload.ch === (ev.ch ?? 1) && payload.ci &&
          !Object.prototype.hasOwnProperty.call(payload, 'bi');
        if (!ok) resp = { r: -1 };
        else {
          if (payload.pi === -1) {
            if (ev.addPet) {
              if (!Array.isArray(state.pets)) state.pets = [];
              state.pets.push(ev.addPet);
            }
          } else {
            const pet = (state.pets || []).find((p) => p.id === payload.pi);
            if (pet) pet.raceId = payload.ri;
          }
          resp = { r: 1, _cmd: '1022_1' };
        }
      }
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
const petData = {
  getMyPets: () => (state.pets || []).filter((p) => p.bag === 'pack'),
  addEventListener: (cmd, fn) => { (petListeners[cmd] = petListeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (petListeners[cmd]) petListeners[cmd].delete(fn); },
  sendPet2Package: (id, pk) => {
    const pet = (state.pets || []).find((p) => p.id === id);
    if (!pet || pk !== 0) return;
    pet.bag = 'pack';
    const fns = petListeners['PACK_SEQUENCE_UPDATE'] ? Array.from(petListeners['PACK_SEQUENCE_UPDATE']) : [];
    setImmediate(() => fns.forEach((fn) => fn({})));
  },
};
global.window = { AQLib: {
  ActUtil: {
    getNewChangeSetId: () => ++ci,
    getMyMaterilaById: (type, id) => {
      const key = type + ':' + id;
      return Object.prototype.hasOwnProperty.call(state.materials, key) ? state.materials[key] : 0;
    },
  },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  PetDataType: { PK_PET: 0 },
  PetDataEvent: { PACK_SEQUENCE_UPDATE: 'PACK_SEQUENCE_UPDATE' },
  ServiceContainer: { getService: (name) => {
    if (name === 'PetDataService') return petData;
    if (name === 'PetWarehouseService') {
      return { viewAllPetInWarehouse: (cb) => setImmediate(() => cb((state.pets || []).filter((p) => p.bag === 'vip'))) };
    }
    return null;
  } },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls, raw: state.raw, materials: state.materials }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        state_path = os.path.join(td, "state.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, state_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip())


def test_qjfk_material_js_mock_flow():
    mod = load_mod()
    open("/tmp/aoqi-test-select-task.json", "w").write("{}")
    calls = []
    old_run = core_mod.subprocess.run

    class R:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()

    core_mod.subprocess.run = fake_run
    try:
        cfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 3, 1, "聚星石×200", None, None, ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    js = mod.build_activity_js(["qjfk"], True, 0, 4000, None, cfg)
    state = _qjfk_mock_state(3, "4:2076", 846, 103, 1, 200)
    r = _run_qjfk_material_js_with_mock(js, state)
    out = r["out"]
    assert out["ok"] is True and out["applied"] is True and out["writeOk"] == 1, out
    act = out["activities"]["qjfk"]
    assert act["ok"] is True and act["failed"] is None and act["claimed"] == [3], act
    sel = act["select"]
    assert sel["ok"] is True and sel["verified"] is True and sel["rewardType"] == "Material", sel
    assert sel["payload"] == {"ci": sel["payload"]["ci"], "ch": 1, "bi": 103, "ai": 5920}
    assert "pi" not in sel["payload"]
    assert sel["before"]["quantity"] == 846 and sel["after"]["quantity"] == 1046
    assert sel["inventoryDelta"] == 200
    writes = [c for c in r["calls"] if c["cmd"] == "1019_1"]
    assert len(writes) == 1 and writes[0]["payload"]["ch"] == 1 and writes[0]["payload"]["bi"] == 103
    assert r["raw"]["b103"]["oo"] is True and r["materials"]["4:2076"] == 1046
    # index 1 选项 1 的 Material serverIndex=73，ch 必须取选项 serverIndex 而不是 option index
    core_mod.subprocess.run = fake_run
    try:
        cfg2 = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 1, 1, "聚星精华×200", None, None, ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    js2 = mod.build_activity_js(["qjfk"], True, 0, 4000, None, cfg2)
    state2 = _qjfk_mock_state(1, "4:2078", 193, 101, 73, 200)
    r2 = _run_qjfk_material_js_with_mock(js2, state2)
    act2 = r2["out"]["activities"]["qjfk"]
    assert act2["ok"] is True and act2["select"]["verified"] is True, act2
    assert act2["select"]["payload"]["ch"] == 73 and act2["select"]["payload"]["bi"] == 101
    assert "pi" not in act2["select"]["payload"]
    assert r2["materials"]["4:2078"] == 393 and r2["raw"]["b101"]["oo"] is True
    # 写响应超时：无法确认服务端是否已处理，计入 ambiguousWrite 并触发写后刷新判定
    state_amb = _qjfk_mock_state(3, "4:2076", 846, 103, 1, 200)
    state_amb["expect"]["ambiguousWrite"] = True
    r_amb = _run_qjfk_material_js_with_mock(js, state_amb)
    out_amb = r_amb["out"]
    assert out_amb["ok"] is False and out_amb["writeAttempted"] == 1
    assert out_amb["writeOk"] == 0 and out_amb["ambiguousWrite"] == 1, out_amb
    assert mod.has_successful_activity_write(out_amb) is False
    assert mod.should_refresh_owned_after_activity(out_amb) is True
    print("  ok  年费团队送豪礼 Material 自选领取协议与写后回读（Node mock）")


def _qjfk_petpool_mock_state(opened_index: int, pets: list[dict],
                             expected_bi: int, expected_ch: int,
                             add_pet: dict | None = None):
    state = _qjfk_mock_state(opened_index, "4:2078", 0, expected_bi, expected_ch, 0)
    state["pets"] = pets
    state["expect"]["addPet"] = add_pet
    return state


def test_qjfk_petpool_js_mock_flow():
    mod = load_mod()
    open("/tmp/aoqi-test-select-task.json", "w").write("{}")
    calls = []
    old_run = core_mod.subprocess.run

    class R:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()

    core_mod.subprocess.run = fake_run
    try:
        cfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 4, 0,
            "[灵初]造赋王者·以撒", None, 7006, ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    js = mod.build_activity_js(["qjfk"], True, 0, 4000, None, cfg)
    # PetOpen：拥有前置 5264，写入 ch=官方池索引 6、bi=104，回读已领取
    state = _qjfk_petpool_mock_state(4, [{"raceId": 5264, "id": 11, "bag": "pack"}], 104, 6)
    r = _run_qjfk_material_js_with_mock(js, state)
    out = r["out"]
    act = out["activities"]["qjfk"]
    assert out["ok"] is True and out["applied"] is True and out["writeOk"] == 1, out
    assert act["ok"] is True and act["failed"] is None and act["claimed"] == [4], act
    sel = act["select"]
    assert sel["ok"] is True and sel["verified"] is True and sel["rewardType"] == "PetPool", sel
    assert sel["poolKind"] == "PetOpen" and sel["poolIndex"] == 6 and sel["raceId"] == 7006
    assert sel["payload"] == {"ci": sel["payload"]["ci"], "ch": 6, "bi": 104, "ai": 5920}
    assert "pi" not in sel["payload"]
    assert sel["before"]["prereq"] == [{"raceId": 5264, "owned": True}]
    assert sel["after"]["targetOwned"] is False and sel["after"]["prereq"] == [{"raceId": 5264, "owned": True}]
    assert sel["claimOk"] is True and sel["claimVerified"] is True
    assert sel["evolutionRequired"] is True and sel["evolutionPending"] is True
    assert sel["nextAction"]["type"] == "evolve" and sel["nextAction"]["targetRace"] == 7006
    assert sel["nextAction"]["prereqRaces"] == [5264] and sel["nextAction"]["evi"] == 769
    assert "1022_1" not in [c["cmd"] for c in r["calls"]]
    summary = mod.summarize(out)
    q = summary["activities"]["qjfk"]
    assert q["gained"] == [4] and q["remaining"] == 0 and q["needsSelect"] == []
    assert q["claimed"] == [4] and q["needsEvolution"] is True
    assert q["nextAction"]["command"] == "aoqi-pet-evo.py"
    assert q["nextAction"]["args"] == ["--ri", "7006", "--evi", "769"]
    assert q["nextAction"]["petId"] == 0 and q["nextAction"]["retrievedToPack"] is False
    assert summary["hasPendingAction"] is True
    assert [a for a in summary["needsAction"] if a["activity"] == "qjfk"][0]["type"] == "needsEvolution"
    assert r["raw"]["b104"]["oo"] is True
    # PetOpen evoType=3：未拥有前置时官方允许直接新获得，领取后给出 --pi -1 的 1022_1 待办
    state_bad = _qjfk_petpool_mock_state(4, [{"raceId": 6547, "id": 12, "bag": "vip"}], 104, 6)
    r_bad = _run_qjfk_material_js_with_mock(js, state_bad)
    out_bad = r_bad["out"]
    act_bad = out_bad["activities"]["qjfk"]
    assert out_bad["ok"] is True and act_bad["ok"] is True and act_bad["claimed"] == [4], out_bad
    sel_bad = act_bad["select"]
    assert sel_bad["directNew"] is True and sel_bad["evolutionPending"] is True
    assert sel_bad["before"]["prereq"] == [{"raceId": 5264, "owned": False}]
    assert sel_bad["after"]["targetOwned"] is False
    assert sel_bad["nextAction"]["directNew"] is True
    assert sel_bad["nextAction"]["args"] == ["--ri", "7006", "--pi", "-1", "--evi", "769"]
    assert r_bad["raw"]["b104"]["oo"] is True
    assert not [c for c in r_bad["calls"] if c["cmd"] == "1022_1"]
    # 同上但显式 --qjfk-evolve：无前置时串接 1022_1 {pi:-1, ch:0} 直接新获得并回读目标
    core_mod.subprocess.run = fake_run
    try:
        dcfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 4, 0,
            "[灵初]造赋王者·以撒", None, 7006, ["qjfk"], True, True, None,
        )
    finally:
        core_mod.subprocess.run = old_run
    djs = mod.build_activity_js(["qjfk"], True, 0, 4000, None, dcfg)
    dstate = _qjfk_petpool_mock_state(4, [{"raceId": 6547, "id": 12, "bag": "vip"}], 104, 6)
    dstate["expect"]["evolve"] = {
        "pi": -1, "ri": 7006, "evi": 769, "ch": 0,
        "addPet": {"raceId": 7006, "id": 9906, "bag": "pack"},
    }
    dr = _run_qjfk_material_js_with_mock(djs, dstate)
    dout = dr["out"]
    dact = dout["activities"]["qjfk"]
    assert dout["ok"] is True and dout["applied"] is True and dout["writeOk"] == 2, dout
    dsel = dact["select"]
    assert dsel["ok"] is True and dsel["verified"] is True and dsel["directNew"] is True
    assert dsel["evolution"]["ok"] is True and dsel["evolution"]["directNew"] is True
    assert dsel["evolution"]["payload"]["pi"] == -1 and dsel["evolution"]["payload"]["ch"] == 0
    assert dsel["evolutionPending"] is False and dsel["nextAction"] is None
    assert dsel["after"]["targetOwned"] is True
    evo_calls = [c for c in dr["calls"] if c["cmd"] == "1022_1"]
    assert len(evo_calls) == 1 and evo_calls[0]["payload"]["pi"] == -1 and evo_calls[0]["payload"]["ch"] == 0
    # 已拥有目标精灵时禁止重复领取
    state_own = _qjfk_petpool_mock_state(
        4, [{"raceId": 5264, "id": 11, "bag": "pack"}, {"raceId": 7006, "id": 13, "bag": "vip"}], 104, 6,
    )
    r_own = _run_qjfk_material_js_with_mock(js, state_own)
    act_own = r_own["out"]["activities"]["qjfk"]
    assert act_own["ok"] is False and "已拥有目标精灵" in act_own["select"]["error"]
    assert not [c for c in r_own["calls"] if c["cmd"] == "1019_1"]
    # PetGain：直接获得候选（池索引 41，bi=101），写后确认目标进入背包
    core_mod.subprocess.run = fake_run
    try:
        gcfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 1, 0,
            "[灵初]玄秘洞微·玄皇", None, 7011, ["qjfk"], True,
        )
    finally:
        core_mod.subprocess.run = old_run
    gjs = mod.build_activity_js(["qjfk"], True, 0, 4000, None, gcfg)
    gstate = _qjfk_petpool_mock_state(
        1, [{"raceId": 6547, "id": 12, "bag": "vip"}], 101, 41,
        add_pet={"raceId": 7011, "id": 9901, "bag": "pack"},
    )
    gr = _run_qjfk_material_js_with_mock(gjs, gstate)
    gact = gr["out"]["activities"]["qjfk"]
    assert gr["out"]["ok"] is True and gact["ok"] is True and gact["claimed"] == [1], gr["out"]
    gsel = gact["select"]
    assert gsel["verified"] is True and gsel["poolKind"] == "PetGain" and gsel["poolIndex"] == 41
    assert gsel["before"]["prereq"] == [] and gsel["after"]["targetOwned"] is True
    assert gsel["payload"] == {"ci": gsel["payload"]["ci"], "ch": 41, "bi": 101, "ai": 5920}
    assert gsel["evolutionRequired"] is False and gsel["evolutionPending"] is False
    assert gr["raw"]["b101"]["oo"] is True
    gsum = mod.summarize(gr["out"])
    assert gsum["activities"]["qjfk"]["remaining"] == 0 and gsum["activities"]["qjfk"]["needsSelect"] == []
    assert gsum["hasPendingAction"] is False and gsum["needsAction"] == []
    print("  ok  年费团队送豪礼 PetPool 精灵自选领取、前置校验与写后回读（Node mock）")


def test_qjfk_petopen_evolve_js_mock_flow():
    mod = load_mod()
    open("/tmp/aoqi-test-select-task.json", "w").write("{}")
    calls = []
    old_run = core_mod.subprocess.run

    class R:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()

    core_mod.subprocess.run = fake_run
    try:
        cfg = mod.build_qjfk_select_config(
            "/tmp/aoqi-test-select-task.json", 4, 0,
            "[灵初]造赋王者·以撒", None, 7006, ["qjfk"], True, True, 12,
        )
    finally:
        core_mod.subprocess.run = old_run
    assert cfg["evolvePet"] == 12
    js = mod.build_activity_js(["qjfk"], True, 0, 4000, None, cfg)
    # 指定实例不存在 / race 非前置：必须在 1019_1 领取前拒绝，零写入
    for bad_pets, err_part in (
        ([{"raceId": 5264, "id": 11, "bag": "pack"}], "指定的进化前置精灵实例不存在"),
        ([{"raceId": 5264, "id": 11, "bag": "pack"}, {"raceId": 6547, "id": 12, "bag": "vip"}],
         "不在官方进化前置范围"),
    ):
        state_pre = _qjfk_petpool_mock_state(4, bad_pets, 104, 6)
        r_pre = _run_qjfk_material_js_with_mock(js, state_pre)
        act_pre = r_pre["out"]["activities"]["qjfk"]
        assert r_pre["out"]["ok"] is False and act_pre["select"]["claimOk"] is False
        assert err_part in act_pre["select"]["error"], act_pre["select"]
        assert not [c for c in r_pre["calls"] if c["cmd"] == "1019_1"]
        assert r_pre["out"]["writeAttempted"] == 0 and r_pre["out"]["writeOk"] == 0
        assert r_pre["raw"]["b104"]["oo"] is False
    # PetOpen + --qjfk-evolve --qjfk-evolve-pet 12：背包有 11 仍必须指定仓库 12，先取回再 1022_1 进化并回读
    state = _qjfk_petpool_mock_state(
        4, [
            {"raceId": 5264, "id": 11, "name": "[神运]造灵王者·以撒", "level": 1, "bag": "pack"},
            {"raceId": 5264, "id": 12, "name": "[神运]造灵王者·以撒", "level": 120, "bag": "vip"},
        ],
        104, 6,
    )
    state["expect"]["evolve"] = {"pi": 12, "ri": 7006, "evi": 769, "ch": 1}
    r = _run_qjfk_material_js_with_mock(js, state)
    out = r["out"]
    assert out["ok"] is True and out["applied"] is True and out["writeOk"] == 2, out
    act = out["activities"]["qjfk"]
    assert act["ok"] is True and act["failed"] is None and act["claimed"] == [4], act
    sel = act["select"]
    assert sel["claimOk"] is True and sel["claimVerified"] is True and sel["verified"] is True
    assert sel["evolutionRequired"] is True and sel["evolutionPending"] is False
    assert sel["nextAction"] is None and sel["evolution"]["ok"] is True
    assert sel["evolution"]["evi"] == 769 and sel["evolution"]["move"]["ok"] is True
    assert sel["evolution"]["pi"] == 12 and sel["evolution"]["requestedPet"] == 12
    assert sel["after"]["targetOwned"] is True and sel["after"]["prereq"] == [{"raceId": 5264, "owned": True}]
    cmds = [c["cmd"] for c in r["calls"]]
    assert cmds.count("1019_1") == 1 and cmds.count("1022_1") == 1
    evo_call = [c for c in r["calls"] if c["cmd"] == "1022_1"][0]["payload"]
    assert evo_call["pi"] == 12 and evo_call["ri"] == 7006 and evo_call["evi"] == 769 and evo_call["ch"] == 1
    assert [p for p in r["out"]["activities"]["qjfk"]["select"].get("evolution", {}).get("errors", [])] == []
    summary = mod.summarize(out)
    q = summary["activities"]["qjfk"]
    assert q["gained"] == [4] and q["remaining"] == 0 and q["needsSelect"] == []
    assert q["needsEvolution"] is False and q["nextAction"] is None
    assert summary["hasPendingAction"] is False and summary["needsAction"] == []
    # PetOpen + --qjfk-evolve：进化接口失败时保留“活动已领取”、前置取回动作与待进化/失败双待办
    state_fail = _qjfk_petpool_mock_state(
        4, [
            {"raceId": 5264, "id": 11, "name": "[神运]造灵王者·以撒", "level": 1, "bag": "pack"},
            {"raceId": 5264, "id": 12, "name": "[神运]造灵王者·以撒", "level": 120, "bag": "vip"},
        ],
        104, 6,
    )
    state_fail["expect"]["evolve"] = {"pi": 12, "ri": 7006, "evi": 769, "ch": 1}
    state_fail["expect"]["evolveFail"] = True
    rf = _run_qjfk_material_js_with_mock(js, state_fail)
    outf = rf["out"]
    actf = outf["activities"]["qjfk"]
    self_ = actf["select"]
    assert outf["ok"] is False and actf["ok"] is False and actf["claimed"] == [4], actf
    assert self_["claimOk"] is True and self_["claimVerified"] is True
    assert self_["ok"] is False and self_["verified"] is False and self_["evolutionPending"] is True
    assert "活动已领取" in self_["error"] and "1022_1" in self_["error"]
    assert "已取回背包" in self_["error"] and "pet=12" in self_["error"]
    assert self_["evolution"]["ok"] is False
    assert self_["evolution"]["move"]["ok"] is True and self_["evolution"]["pi"] == 12
    assert self_["evolution"]["predBag"] == "vip"
    na = self_["nextAction"]
    assert na["petId"] == 12 and na["requestedPet"] == 12 and na["retrievedToPack"] is True
    assert na["args"] == ["--ri", "7006", "--pi", "12", "--evi", "769"], na
    assert "PetOpen 进化失败" in na["reason"] and "1022_1" in na["reason"]
    fsum = mod.summarize(outf)
    qf = fsum["activities"]["qjfk"]
    assert qf["gained"] == [4] and qf["remaining"] == 0 and qf["needsSelect"] == []
    assert qf["claimed"] == [4] and qf["needsEvolution"] is True
    q_actions = [a["type"] for a in fsum["needsAction"] if a["activity"] == "qjfk"]
    assert q_actions == ["failed", "needsEvolution"], fsum["needsAction"]
    # 1022_1 超时 / 带 $ 不确定回包：计入 ambiguousWrite，nextAction 必须改为只读复核而非直接重试
    for flag, err_fragment in (("evolveAmbiguous", "写入结果不确定（timeout）"),
                               ("evolveDollar", "写入结果不确定（server $=-1）")):
        state_amb = _qjfk_petpool_mock_state(
            4, [
                {"raceId": 5264, "id": 11, "name": "[神运]造灵王者·以撒", "level": 1, "bag": "pack"},
                {"raceId": 5264, "id": 12, "name": "[神运]造灵王者·以撒", "level": 120, "bag": "vip"},
            ],
            104, 6,
        )
        state_amb["expect"]["evolve"] = {"pi": 12, "ri": 7006, "evi": 769, "ch": 1}
        state_amb["expect"][flag] = True
        ramb = _run_qjfk_material_js_with_mock(js, state_amb)
        outamb = ramb["out"]
        actamb = outamb["activities"]["qjfk"]
        selamb = actamb["select"]
        assert outamb["ok"] is False and actamb["ok"] is False and actamb["claimed"] == [4], actamb
        assert outamb["writeAttempted"] == 2 and outamb["writeOk"] == 1 and outamb["ambiguousWrite"] == 1, outamb
        assert outamb["ambiguousConfirmedWrite"] == 0 and outamb["ambiguousPendingWrite"] == 1, outamb
        assert selamb["claimOk"] is True and selamb["claimVerified"] is True
        assert selamb["evolutionPending"] is True and selamb["verified"] is False
        assert selamb["evolution"]["ok"] is False and selamb["evolution"]["ambiguousWrite"] is True
        assert selamb["evolution"]["ambiguousPendingWrite"] == 1 and selamb["ambiguousPendingWrite"] == 1
        assert err_fragment in selamb["error"], selamb
        na_amb = selamb["nextAction"]
        assert na_amb["type"] == "verifyEvolution" and na_amb["action"] == "verifyReadOnly", na_amb
        assert na_amb["ambiguousWrite"] is True and na_amb["petId"] == 12
        assert na_amb["args"] == ["--ri", "7006", "--pi", "12", "--evi", "769"], na_amb
        assert "先只读" in na_amb["applyNote"] and "勿直接重复写" in na_amb["applyNote"], na_amb
        asum = mod.summarize(outamb)
        assert asum["ambiguousWrite"] == 1 and asum["hasPendingAction"] is True
        assert any(a.get("activity") == "activity-write" and a.get("type") == "verify" for a in asum["needsAction"])
        assert any("写响应不确定" in w for w in asum["warnings"])
    # 1022_1 超时但写后背包/仓库回读已证明进化成功：按回读确认成功，不再生成 verify 待办
    state_ok = _qjfk_petpool_mock_state(
        4, [
            {"raceId": 5264, "id": 11, "name": "[神运]造灵王者·以撒", "level": 1, "bag": "pack"},
            {"raceId": 5264, "id": 12, "name": "[神运]造灵王者·以撒", "level": 120, "bag": "vip"},
        ],
        104, 6,
    )
    state_ok["expect"]["evolve"] = {"pi": 12, "ri": 7006, "evi": 769, "ch": 1}
    state_ok["expect"]["evolveAmbiguous"] = True
    state_ok["expect"]["evolveAmbiguousApplied"] = True
    rok = _run_qjfk_material_js_with_mock(js, state_ok)
    outok = rok["out"]
    actok = outok["activities"]["qjfk"]
    selok = actok["select"]
    assert outok["ok"] is True and actok["ok"] is True and actok["claimed"] == [4], outok
    assert outok["writeAttempted"] == 2 and outok["writeOk"] == 1, outok
    assert outok["ambiguousWrite"] == 1 and outok["ambiguousConfirmedWrite"] == 1, outok
    assert outok["ambiguousPendingWrite"] == 0, outok
    assert selok["ambiguousConfirmedWrite"] == 1 and selok["ambiguousPendingWrite"] == 0
    assert selok["ok"] is True and selok["verified"] is True and selok["evolutionPending"] is False
    assert selok["verifiedByReadback"] is True and selok["nextAction"] is None
    evo_ok = selok["evolution"]
    assert evo_ok["ok"] is True and evo_ok["verifiedByReadback"] is True
    assert evo_ok["ambiguousWrite"] is True and evo_ok["errors"] == []
    assert evo_ok["ambiguousConfirmedWrite"] == 1 and evo_ok["ambiguousPendingWrite"] == 0
    assert evo_ok["warnings"] and "回读确认成功" in evo_ok["warnings"][0]
    assert any("回读确认成功" in w for w in outok["warnings"])
    sumok = mod.summarize(outok)
    assert sumok["ok"] is True
    assert sumok["ambiguousWrite"] == 1 and sumok["ambiguousConfirmedWrite"] == 1
    assert sumok["ambiguousPendingWrite"] == 0
    assert sumok["hasPendingAction"] is False and sumok["needsAction"] == []
    assert any("回读确认成功" in w for w in sumok["warnings"])
    assert not any("请先只读复核" in w for w in sumok["warnings"])
    print("  ok  年费团队送豪礼 PetOpen 领取后同会话进化、失败保留领取状态与汇总（Node mock）")


def _run_xnb_pass_js_with_mock(js_text, state):
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let state = JSON.parse(JSON.stringify(sc));
let ci = 500;
const calls = [];
const listeners = {};
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    const p = payload == null ? payload : JSON.parse(JSON.stringify(payload));
    calls.push({ cmd, payload: p });
    let resp = { r: 1 };
    if (cmd === '1019_0') {
      if (payload.ai !== 5924) resp = { r: -1 };
      else resp = JSON.parse(JSON.stringify(state.raw));
    } else if (cmd === '1019_1') {
      const exp = state.expect || {};
      const key = 'b' + p.bi;
      if (p.ai !== 5924) resp = { r: -1 };
      else if (exp.select && p.bi === exp.select.bi && p.ch === exp.select.ch &&
               (exp.select.pi === undefined || p.pi === exp.select.pi) &&
               (exp.select.pi === undefined || !Object.prototype.hasOwnProperty.call(p, 'ch2'))) {
        if (state.raw[key] && state.raw[key]['oo' + p.bi]) resp = { r: -2 };
        else {
          state.raw[key] = state.raw[key] || {};
          state.raw[key]['oo' + p.bi] = true;
          if (exp.select.pi !== undefined) {
            const pet = (state.pets || []).find((x) => x.id === exp.select.pi);
            if (pet) pet.stageLevel = Number(pet.stageLevel || 0) + 1;
          }
          resp = { r: 1 };
        }
      } else if (exp.fixedBi && exp.fixedBi.indexOf(p.bi) >= 0) {
        if (state.raw[key] && state.raw[key]['oo' + p.bi]) resp = { r: -2 };
        else {
          state.raw[key] = state.raw[key] || {};
          state.raw[key]['oo' + p.bi] = true;
          resp = { r: 1 };
        }
      } else resp = { r: -9 };
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
const petData = { getMyPets: () => (state.pets || []).map((p) => ({
  id: p.id, raceId: p.raceId, name: p.name || ('精灵' + p.id),
  petSacredEquipment: { getSlot: () => ({ stageLevel: p.stageLevel, maxStageLevel: p.maxStageLevel || 5, starLevel: 1 }) },
})) };
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => ++ci },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: (name) => name === 'PetDataService' ? petData : null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls, raw: state.raw, pets: state.pets }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        state_path = os.path.join(td, "state.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, state_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip())


def test_xnb_pass_rules_and_config():
    mod = load_mod()
    assert "xnb-pass" in mod.SUPPORTED
    assert mod.XNB_PASS_ACT_ID == 5924 and mod.XNB_PASS_SUB_ACT_ID == 5925
    assert len(mod.XNB_PASS_FREE) == 30 and len(mod.XNB_PASS_PAID) == 30
    assert [x["level"] for x in mod.XNB_PASS_FREE] == list(range(1, 31))
    assert [x["serverIndex"] for x in mod.XNB_PASS_FREE] == list(range(0, 30))
    assert [x["serverIndex"] for x in mod.XNB_PASS_PAID] == list(range(30, 60))
    assert [x["need"] for x in mod.XNB_PASS_FREE] == [i * 100 for i in range(1, 31)]
    assert mod.XNB_PASS_FREE[29]["kind"] == "Strengthen"
    assert mod.XNB_PASS_FREE[29]["compensation"]["label"] == "源兽碎片×38"
    assert len(mod.XNB_PASS_FREE[29]["candidates"]) == 128
    assert mod.XNB_PASS_PAID[0]["kind"] == "Choice" and len(mod.XNB_PASS_PAID[0]["options"]) == 30
    assert mod.XNB_PASS_PAID[9]["kind"] == "Choice" and len(mod.XNB_PASS_PAID[9]["options"]) == 32
    assert mod.XNB_PASS_PAID[19]["kind"] == "Choice" and len(mod.XNB_PASS_PAID[19]["options"]) == 26
    assert mod.XNB_PASS_PAID[29]["kind"] == "ChoiceCompensate"
    assert [o["kind"] for o in mod.XNB_PASS_PAID[29]["options"]] == ["PetSkin", "PetSkin", "PetSkin", "Material"]
    assert mod.XNB_PASS_PAID[29]["options"][3]["grant"]["label"] == "随机守护石×2"
    assert sum(1 for x in mod.XNB_PASS_FREE if x["kind"] == "Material") == 29
    assert sum(1 for x in mod.XNB_PASS_PAID if x["kind"] == "Material") == 26
    assert [t["name"] for t in mod.XNB_PASS_TASKS] == ["每日登录", "每日签到领红钻", "VIP周礼包"]
    js = mod.build_activity_js(["xnb-pass"], False, 1050, 8000)
    for key in ('"xnbPassActId":5924', '"xnbPassSubActId":5925', '"xnbPassMaxProgress":3000',
                '"xnbPassFree":', '"xnbPassPaid":', '"xnbPassIncludePaid":false'):
        assert key in js, key
    assert mod.needs_owned_refresh_before_apply(["xnb-pass"], None, None, None, {"level": 30}) is True
    assert mod.needs_owned_refresh_before_apply(["xnb-pass"], None, None, None, None) is False
    # 自选配置必须显式 --apply、kind:select 门禁、校验档位与选项
    assert "/tmp/aoqi-test-xnb-task.json" not in mod.build_activity_js(["xnb-pass"], False, 1050, 8000)
    open("/tmp/aoqi-test-xnb-task.json", "w").write("{}")
    for kw in (
        dict(task_path="/tmp/aoqi-test-xnb-task.json", level=30, tier="free", option=1,
             choice="源兽碎片×38", pet=None, race=None, activities=["xnb-pass"], apply=False),
        dict(task_path="/tmp/aoqi-test-xnb-task.json", level=1, tier="free", option=0,
             choice="x", pet=1, race=None, activities=["xnb-pass"], apply=True),
        dict(task_path="/tmp/aoqi-test-xnb-task.json", level=30, tier="free", option=0,
             choice="指定精灵源兽神觉提升1阶", pet=None, race=None, activities=["xnb-pass"], apply=True),
        dict(task_path="/tmp/aoqi-test-xnb-task.json", level=30, tier="free", option=0,
             choice="指定精灵源兽神觉提升1阶", pet=7, race=1, activities=["xnb-pass"], apply=True),
        dict(task_path="/tmp/aoqi-test-xnb-task.json", level=2, tier="paid", option=0,
             choice="x", pet=None, race=None, activities=["xnb-pass"], apply=True),
        dict(task_path="/tmp/aoqi-test-xnb-task.json", level=1, tier="paid", option=99,
             choice="x", pet=None, race=None, activities=["xnb-pass"], apply=True),
    ):
        try:
            mod.build_xnb_pass_select_config(**kw)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"应被拒绝: {kw}")
    calls = []
    old_run = core_mod.subprocess.run
    class R:
        returncode = 0
        stdout = ""
        stderr = ""
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()
    core_mod.subprocess.run = fake_run
    try:
        c1 = mod.build_xnb_pass_select_config(
            "/tmp/aoqi-test-xnb-task.json", 30, "free", 0,
            "指定精灵源兽神觉提升1阶", 55, 6471, ["xnb-pass"], True)
        c2 = mod.build_xnb_pass_select_config(
            "/tmp/aoqi-test-xnb-task.json", 30, "free", 1,
            "源兽碎片×38", None, None, ["xnb-pass"], True)
        c3 = mod.build_xnb_pass_select_config(
            "/tmp/aoqi-test-xnb-task.json", 1, "paid", 0,
            "源兽51×1", None, None, ["xnb-pass"], True)
    finally:
        core_mod.subprocess.run = old_run
    assert c1["petId"] == 55 and c1["raceId"] == 6471 and c1["combo"] == "92" and len(c1["candidates"]) == 128
    assert c2["option"] == 1 and c2["petId"] == 0 and c2["choice"] == "源兽碎片×38"
    assert c3["level"] == 1 and c3["option"] == 0 and c3["tier"] == "paid" and c3["choice"] == "源兽51×1"
    assert calls and all(c[-2] == "--surface" for c in calls)
    js2 = mod.build_activity_js(["xnb-pass"], True, 1050, 8000, None, None, None, 0, None, None, True, c1)
    assert '"xnbPassSelect":' in js2 and '"xnbPassIncludePaid":true' in js2


def test_xnb_pass_js_mock_flow():
    mod = load_mod()
    # 1) 只读预览：进度 500 未购付费通行证，免费前 5 档固定材料可领，付费档全部锁定
    raw = {"r": 1, "c": 500, "spp": 0, "ext5925": {"e": [
        {"al2": {"rd": 1, "wk": 2, "lt": 3}}, {"al2": {"rd": 1, "wk": 1, "lt": 2}}, {"al2": {"rd": 0, "wk": 1, "lt": 1}},
    ]}}
    st = {"raw": raw, "pets": [], "expect": {}, "wrongAiFirst": True}
    js = mod.build_activity_js(["xnb-pass"], False, 0, 1000)
    r = _run_xnb_pass_js_with_mock(js, st)
    out = r["out"]; act = out["activities"]["xnb-pass"]
    assert out["ok"] is True and act["ok"] is True and act["initial"]["progress"] == 500
    assert len(act["claimable"]) == 5 and all(x["tier"] == "free" for x in act["claimable"])
    assert act["needsSelect"] == [] and act["paidFixedClaimable"] == []
    assert act["initial"]["paidAvailable"] is False
    assert act["initial"]["tasks"] == [
        {"index": 0, "id": 1, "name": "每日登录", "desc": "每日登录可使小诺前进125米", "active": 125,
         "daily": 1, "weekly": 2, "total": 3},
        {"index": 1, "id": 2, "name": "每日签到领红钻", "desc": "每领取一次红钻可使小诺前进125米", "active": 125,
         "daily": 1, "weekly": 1, "total": 2},
        {"index": 2, "id": 3, "name": "VIP周礼包", "desc": "每领取一次VIP周礼包可使小诺前进250米", "active": 250,
         "daily": 0, "weekly": 1, "total": 1},
    ]
    assert not any(c["cmd"] == "1019_1" for c in r["calls"])
    sm = mod.summarize(out)["activities"]["xnb-pass"]
    assert sm["readOnly"] is True and sm["progress"] == 500 and sm["claimable"] == 5 and sm["remaining"] == 5
    assert sm["needsSelect"] == [] and sm["paidFixedClaimable"] == []
    na = mod.summarize(out)["needsAction"]
    assert na == [{"activity": "xnb-pass", "type": "claimable", "count": 5}]
    # 2) --apply 未带 include-paid：只领免费固定材料，付费固定与付费自选保留待办
    raw2 = {"r": 1, "c": 300, "spp": 1, "ext5925": {"e": []}}
    st2 = {"raw": raw2, "pets": [], "expect": {"fixedBi": [0, 1, 2]}}
    js2 = mod.build_activity_js(["xnb-pass"], True, 0, 1000)
    r2 = _run_xnb_pass_js_with_mock(js2, st2)
    out2 = r2["out"]; act2 = out2["activities"]["xnb-pass"]
    assert out2["ok"] is True and act2["ok"] is True
    writes = [c for c in r2["calls"] if c["cmd"] == "1019_1"]
    assert [w["payload"]["bi"] for w in writes] == [0, 1, 2]
    assert [w["payload"]["ci"] for w in writes] == sorted(set(w["payload"]["ci"] for w in writes))
    assert act2["final"]["paidFixedClaimable"] and len(act2["final"]["paidFixedClaimable"]) == 2
    assert len(act2["final"]["needsSelect"]) == 1 and act2["final"]["needsSelect"][0]["level"] == 1
    assert act2["final"]["needsSelect"][0]["tier"] == "paid"
    assert act2["final"]["claimable"] == []
    s2 = mod.summarize(out2); sm2 = s2["activities"]["xnb-pass"]
    assert sm2["claimedCount"] == 3 and sm2["remaining"] == 0 and sm2["remainingPaidFixed"] == 2
    assert any(a.get("kind") == "paidTier" and a.get("count") == 2 for a in s2["needsAction"])
    assert any(a.get("kind") == "birthdayPass" and a.get("count") == 1 for a in s2["needsAction"])
    # 3) --apply + --xnb-pass-include-paid：已购付费通行证时固定材料一起领
    st3 = {"raw": {"r": 1, "c": 300, "spp": 1, "ext5925": {"e": []}}, "pets": [],
           "expect": {"fixedBi": [0, 1, 2, 31, 32]}}
    js3 = mod.build_activity_js(["xnb-pass"], True, 0, 1000, None, None, None, 0, None, None, True)
    r3 = _run_xnb_pass_js_with_mock(js3, st3)
    out3 = r3["out"]; act3 = out3["activities"]["xnb-pass"]
    assert out3["ok"] is True and act3["ok"] is True
    assert sorted(w["payload"]["bi"] for w in (c for c in r3["calls"] if c["cmd"] == "1019_1")) == [0, 1, 2, 31, 32]
    assert act3["final"]["paidFixedClaimable"] == [] and act3["final"]["claimable"] == []
    # 4) 免费第 30 档选择源兽神觉提升1阶：自动先领免费固定材料，再写强化并校验阶数 +1
    raw4 = {"r": 1, "c": 3000, "spp": 0, "ext5925": {"e": []}}
    for i in range(0, 29):
        raw4["b" + str(i)] = {"oo" + str(i): True}
    st4 = {"raw": raw4, "pets": [{"id": 55, "raceId": 6471, "stageLevel": 1, "maxStageLevel": 5}],
           "expect": {"select": {"bi": 29, "ch": 0, "pi": 55}}}
    sel4 = {"level": 30, "tier": "free", "option": 0, "choice": "指定精灵源兽神觉提升1阶",
            "kind": "Strengthen", "combo": "92", "petId": 55, "raceId": 6471,
            "candidates": mod.XNB_PASS_FREE[29]["candidates"]}
    js4 = mod.build_activity_js(["xnb-pass"], True, 0, 1000, None, None, None, 0, None, None, False, sel4)
    r4 = _run_xnb_pass_js_with_mock(js4, st4)
    out4 = r4["out"]; act4 = out4["activities"]["xnb-pass"]
    assert out4["ok"] is True and act4["ok"] is True and act4["select"]["ok"] is True
    assert act4["select"]["verified"] is True and act4["select"]["before"]["stageLevel"] == 1
    assert act4["select"]["after"]["stageLevel"] == 2
    sel_calls = [c for c in r4["calls"] if c["cmd"] == "1019_1" and c["payload"]["bi"] == 29]
    assert len(sel_calls) == 1 and sel_calls[0]["payload"]["ch"] == 0 and sel_calls[0]["payload"]["pi"] == 55
    assert act4["claimable"] == [] and act4["final"]["claimable"] == []
    s4 = mod.summarize(out4); sm4 = s4["activities"]["xnb-pass"]
    assert sm4["select"]["verified"] is True and sm4["select"]["option"] == 0 and sm4["select"]["petId"] == 55
    assert sm4["remaining"] == 0 and not any(a.get("type") == "claimable" for a in s4["needsAction"])
    # 5) 免费第 30 档选择源兽碎片×38 补偿：不需要 pet，写 bi=29/ch=1
    st5 = {"raw": json.loads(json.dumps(raw4)), "pets": [],
           "expect": {"select": {"bi": 29, "ch": 1}}}
    sel5 = {"level": 30, "tier": "free", "option": 1, "choice": "源兽碎片×38",
            "kind": "Strengthen", "combo": "92", "petId": 0, "raceId": 0, "candidates": []}
    js5 = mod.build_activity_js(["xnb-pass"], True, 0, 1000, None, None, None, 0, None, None, False, sel5)
    r5 = _run_xnb_pass_js_with_mock(js5, st5)
    out5 = r5["out"]; act5 = out5["activities"]["xnb-pass"]
    assert out5["ok"] is True and act5["ok"] is True and act5["select"]["verified"] is True
    sel5_calls = [c for c in r5["calls"] if c["cmd"] == "1019_1" and c["payload"]["bi"] == 29]
    assert len(sel5_calls) == 1 and sel5_calls[0]["payload"]["ch"] == 1
    assert "pi" not in sel5_calls[0]["payload"]
    # 6) 免费第 30 档目标源兽已满阶：拒绝写入
    st6 = {"raw": json.loads(json.dumps(raw4)),
           "pets": [{"id": 55, "raceId": 6471, "stageLevel": 5, "maxStageLevel": 5}],
           "expect": {}}
    js6 = mod.build_activity_js(["xnb-pass"], True, 0, 1000, None, None, None, 0, None, None, False, sel4)
    r6 = _run_xnb_pass_js_with_mock(js6, st6)
    act6 = r6["out"]["activities"]["xnb-pass"]
    assert r6["out"]["ok"] is False and act6["ok"] is False and act6["select"]["ok"] is False
    assert "满阶" in act6["select"]["error"]
    assert not any(c["cmd"] == "1019_1" and c["payload"]["bi"] == 29 for c in r6["calls"])
    # 7) 付费第 1 档 Choice：已购通行证时写 bi=30/ch=0 并回读校验
    raw7 = {"r": 1, "c": 100, "spp": 1, "ext5925": {"e": []}, "b0": {"oo0": True}}
    st7 = {"raw": raw7, "pets": [], "expect": {"select": {"bi": 30, "ch": 0}}}
    sel7 = {"level": 1, "tier": "paid", "option": 0, "choice": "源兽51×1",
            "kind": "Choice", "combo": "", "petId": 0, "raceId": 0, "candidates": []}
    js7 = mod.build_activity_js(["xnb-pass"], True, 0, 1000, None, None, None, 0, None, None, False, sel7)
    r7 = _run_xnb_pass_js_with_mock(js7, st7)
    out7 = r7["out"]; act7 = out7["activities"]["xnb-pass"]
    assert out7["ok"] is True and act7["ok"] is True and act7["select"]["verified"] is True
    w7 = [c for c in r7["calls"] if c["cmd"] == "1019_1"]
    assert len(w7) == 1 and w7[0]["payload"]["bi"] == 30 and w7[0]["payload"]["ch"] == 0
    assert "pi" not in w7[0]["payload"]
    # 8) 未购买通行证却尝试付费档：拒绝写入
    st8 = {"raw": {"r": 1, "c": 100, "spp": 0, "ext5925": {"e": []}, "b0": {"oo0": True}},
           "pets": [], "expect": {}}
    r8 = _run_xnb_pass_js_with_mock(js7, st8)
    act8 = r8["out"]["activities"]["xnb-pass"]
    assert r8["out"]["ok"] is False and "未购买同心臻礼" in act8["select"]["error"]
    assert not any(c["cmd"] == "1019_1" for c in r8["calls"])
    print("  ok  小诺生日通行证规则、配置与 Node mock 只读/固定领取/免费强化/付费任选/满阶与未购拒绝校验")


def _run_star_rank_js_with_mock(js_text, state):
    node_script = r"""
const fs = require('fs');
const code = fs.readFileSync(process.argv[2], 'utf8');
let state = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let ci = 700;
const calls = [];
const listeners = {};
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    const p = payload == null ? payload : JSON.parse(JSON.stringify(payload));
    calls.push({ cmd, payload: p });
    let resp = { r: 1 };
    if (cmd === '1008_20260327_aqs_0') {
      resp = JSON.parse(JSON.stringify(state.raw));
    } else if (cmd === '1008_20260327_aqs_1') {
      if (state.failCmd === cmd || !p || !p.ci) resp = { r: -110 };
      else if (state.ignoreWrites) resp = { r: 1 };
      else {
        const key = 'act' + p.ai;
        const info = state.raw[key] || {};
        const cfgList = (state.progress || {})[String(p.ai)] || [];
        const sp = Number(info.sp || 0);
        const marks = Array.isArray(info.pm) ? info.pm.slice() : [];
        for (let i = 0; i < cfgList.length; i++) {
          while (marks.length <= i) marks.push(0);
          if (sp >= cfgList[i][1]) marks[i] = 1;
        }
        info.pm = marks;
        state.raw[key] = info;
        resp = { r: 1 };
      }
    } else if (cmd === '1008_20260327_aqs_2') {
      if (state.failCmd === cmd || !p || !p.ci) resp = { r: -110 };
      else if (state.ignoreWrites) resp = { r: 1 };
      else {
        const key = 'act' + p.ai;
        const info = state.raw[key] || {};
        info.tt = 0;
        state.raw[key] = info;
        resp = { r: 1 };
      }
    }
    const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
    if (cmd === '1019_0' && state.wrongAiFirst) {
      setImmediate(() => fns.forEach((fn) => fn({ params: { r: 1, _cmd: cmd, ai: 999999, c: 9999 } })));
    }
    setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(resp)) })));
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => ++ci },
  ExtMap: { getExtNameFromCmd: (c) => c },
  SocketClient: { instance: sock },
  ServiceContainer: { getService: () => null },
} };
(async () => {
  const out = await eval(code);
  console.log(JSON.stringify({ out, calls, raw: state.raw }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "run.js")
        state_path = os.path.join(td, "state.json")
        node_path = os.path.join(td, "mock.js")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(js_text)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, js_path, state_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip())


def test_star_rank_rules_and_config():
    mod = load_mod()
    assert "star-rank" in mod.SUPPORTED
    assert mod.AQSTAR_GET_INFO_CMD == "1008_20260327_aqs_0"
    assert mod.AQSTAR_GET_PRIZE_CMD == "1008_20260327_aqs_1"
    assert mod.AQSTAR_GET_TREASURE_CMD == "1008_20260327_aqs_2"
    assert len(mod.AQSTAR_CONFIG) == 43
    assert mod.AQSTAR_CONFIG[40]["name"] == "排位之星"
    assert mod.AQSTAR_CONFIG[40]["rankName"] == "排位赛"
    assert mod.AQSTAR_CONFIG[40]["boxStep"] == 2 and mod.AQSTAR_CONFIG[40]["boxLimit"] == 20
    assert len(mod.AQSTAR_CONFIG[40]["progress"]) == 12
    assert mod.AQSTAR_CONFIG[40]["progress"][0] == (1, 1, "奇星碎片*210")
    assert mod.AQSTAR_CONFIG[40]["progress"][11] == (12, 16, "奇星徽章*5")
    assert mod.AQSTAR_CONFIG[43]["name"] == "战场之星" and mod.AQSTAR_CONFIG[43]["rankName"] == "永恒战场"
    js = mod.build_activity_js(["star-rank"], False, 1050, 8000)
    for key in ('"starRankGetInfoCmd":"1008_20260327_aqs_0"',
                '"starRankGetPrizeCmd":"1008_20260327_aqs_1"',
                '"starRankGetTreasureCmd":"1008_20260327_aqs_2"',
                '"starRankConfig":'):
        assert key in js, key
    print("  ok  奥奇之星（排位之星/永恒之星等）规则与配置校验")


def test_star_rank_js_mock_flow():
    mod = load_mod()
    prog = {str(k): [(p[0], p[1]) for p in v["progress"]] for k, v in mod.AQSTAR_CONFIG.items()}
    # 1) 只读预览：排位之星 5 次参与 + 2 个宝箱；前 1 档已领，余 4 档进度可领
    raw1 = {"act40": {"sp": 5, "pm": [1, 0, 0, 0], "tt": 2, "g": 1, "s": 6}}
    js1 = mod.build_activity_js(["star-rank"], False, 0, 1000)
    r1 = _run_star_rank_js_with_mock(js1, {"raw": raw1, "progress": prog})
    out1 = r1["out"]; act1 = out1["activities"]["star-rank"]
    assert out1["ok"] is True and act1["ok"] is True
    assert act1["initial"]["claimableCount"] == 4 and act1["initial"]["treasureTimesTotal"] == 2
    assert [c["progressId"] for c in act1["claimable"]] == [2, 3, 4, 5]
    assert act1["claimable"][0]["starName"] == "排位之星" and act1["claimable"][0]["reward"] == "聚星精华*8"
    assert act1["treasure"] == [{"activityId": 40, "starName": "排位之星", "rankName": "排位赛", "treasureTimes": 2}]
    assert [c["cmd"] for c in r1["calls"]] == ["1008_20260327_aqs_0"]
    s1 = mod.summarize(out1); sm1 = s1["activities"]["star-rank"]
    assert sm1["readOnly"] is True and sm1["claimableCount"] == 4 and sm1["remaining"] == 4
    assert sm1["treasureTimesTotal"] == 2 and sm1["remainingTreasureTimes"] == 2
    assert sm1["entries"][0]["name"] == "排位之星" and sm1["entries"][0]["score"] == 5
    assert {"activity": "star-rank", "type": "claimable", "kind": "progress", "count": 4,
            "items": ["排位之星: 聚星精华*8（需2）", "排位之星: 聚星石*15（需3）",
                      "排位之星: 聚星精华*8（需4）", "排位之星: 聚星石*15（需5）"]} in s1["needsAction"]
    assert any(a.get("activity") == "star-rank" and a.get("kind") == "treasure" and a.get("count") == 2
               for a in s1["needsAction"])
    # 2) --apply：领取排位之星进度奖励 + 开启宝箱，回读后均清零
    raw2 = {"act40": {"sp": 5, "pm": [1, 0, 0, 0], "tt": 2, "g": 1, "s": 6},
            "act43": {"sp": 300000000, "pm": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "tt": 0, "g": 2, "s": 9}}
    js2 = mod.build_activity_js(["star-rank"], True, 0, 1000)
    r2 = _run_star_rank_js_with_mock(js2, {"raw": raw2, "progress": prog})
    out2 = r2["out"]; act2 = out2["activities"]["star-rank"]
    assert out2["ok"] is True and act2["ok"] is True and act2["failed"] is None
    writes = [c for c in r2["calls"] if c["cmd"] != "1008_20260327_aqs_0"]
    assert [(w["cmd"], w["payload"]["ai"]) for w in writes] == [
        ("1008_20260327_aqs_1", 40), ("1008_20260327_aqs_1", 43), ("1008_20260327_aqs_2", 40)]
    assert all(isinstance(w["payload"]["ci"], int) for w in writes)
    assert len(act2["claimed"]) == 4 + 6
    assert act2["final"]["claimableCount"] == 0 and act2["final"]["treasureTimesTotal"] == 0
    assert act2["treasureClaimed"] == [{"activityId": 40, "starName": "排位之星", "times": 2}]
    assert out2["writeAttempted"] == 3 and out2["writeOk"] == 3
    s2 = mod.summarize(out2); sm2 = s2["activities"]["star-rank"]
    assert sm2["remaining"] == 0 and sm2["remainingTreasureTimes"] == 0 and sm2["claimedCount"] == 10
    assert not any(a.get("activity") == "star-rank" for a in s2["needsAction"])
    # 3) --apply 但无可领进度与宝箱：只读一次，不发送写请求
    st3 = {"raw": {"act43": {"sp": 100000, "pm": [1, 0, 0, 0, 0, 0], "tt": 0, "g": 2, "s": 9}}, "progress": prog}
    r3 = _run_star_rank_js_with_mock(js2, st3)
    assert r3["out"]["ok"] is True and r3["out"]["writeAttempted"] == 0
    assert len(r3["out"]["activities"]["star-rank"]["claimed"]) == 0
    # 4) 领取响应失败：记录 failed，不再开宝箱，保留错误
    st4 = {"raw": json.loads(json.dumps(raw1)), "progress": prog, "failCmd": "1008_20260327_aqs_1"}
    r4 = _run_star_rank_js_with_mock(js2, st4)
    out4 = r4["out"]; act4 = out4["activities"]["star-rank"]
    assert out4["ok"] is False and act4["ok"] is False
    assert act4["failed"]["stage"] == "claim" and act4["failed"]["activityId"] == 40
    assert [c["cmd"] for c in r4["calls"]].count("1008_20260327_aqs_2") == 0
    assert out4["writeAttempted"] == 1 and out4["writeOk"] == 0
    # 5) 写成功但重读未变化：verify 阶段失败
    st5 = {"raw": json.loads(json.dumps(raw1)), "progress": prog, "ignoreWrites": True}
    r5 = _run_star_rank_js_with_mock(js2, st5)
    act5 = r5["out"]["activities"]["star-rank"]
    assert r5["out"]["ok"] is False and act5["failed"]["stage"] == "verify"
    assert "重读仍有 4 项进度奖励可领" in act5["failed"]["error"]
    print("  ok  奥奇之星（排位之星/永恒之星）Node mock 只读/进度+宝箱领取/失败与回读校验")


def test_owned_cache_loader_strict():
    mod = load_mod()
    td = tempfile.mkdtemp()
    bad = os.path.join(td, "owned.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{broken")
    races, info = mod.load_owned_races(bad)
    assert races is None and info["available"] is False and "读取失败" in info["error"]
    with open(bad, "w", encoding="utf-8") as f:
        json.dump({"pets": [{"raceId": "bad"}]}, f)
    races, info = mod.load_owned_races(bad)
    assert races is None and info["available"] is False and "raceId 非法" in info["error"]
    with open(bad, "w", encoding="utf-8") as f:
        json.dump({"pets": ["bad"]}, f)
    races, info = mod.load_owned_races(bad)
    assert races is None and info["available"] is False and "必须是对象" in info["error"]
    print("  ok  活动拥有精灵缓存严格读取")


def test_qjfk_enrich_rejects_missing_or_invalid_evo_entries():
    mod = load_mod()
    from aoqi import activity_core as ac
    orig = ac.qjfk_pet_evo_entry
    try:
        for ret, needle in ((None, "官方进化配置缺少"), ({"evoType": "bad"}, "evoType 非法"),
                            ({"evoType": 9}, "evoType 不支持")):
            ac.qjfk_pet_evo_entry = lambda race_id, _ret=ret: _ret
            try:
                mod._enrich_qjfk_pet_pool()
            except ValueError as exc:
                assert needle in str(exc), exc
            else:
                raise AssertionError(f"应拒绝异常 QJFK 进化配置：{ret}")
    finally:
        ac.qjfk_pet_evo_entry = orig
        mod._enrich_qjfk_pet_pool()
    print("  ok  年费自选候选池拒绝缺失/非法 evoType，不再静默默认 0")


def main():

    test_rules_sanity()
    test_build_js_switches()
    test_parse_activities()
    test_select_constants_and_config()
    test_reback_exchange_goods_metadata()
    test_reback_exchange_metadata()
    test_annotate_reback_exchange()
    test_reback_task_progress_and_login_details_js()
    test_reback_exchange_js_passthrough_js()
    test_reback_memory_js_mock_flow()
    test_summarize()
    test_offline_activity_responses_are_classified()
    test_reback_skin_js_mock_flow()
    test_reback_skin_progress_choice_js_mock_flow()
    test_yp_preview_rules_and_config()
    test_yp_preview_plan_config()
    test_yp_preview_js_mock_flow()
    test_qjfk_material_js_mock_flow()
    test_qjfk_petpool_js_mock_flow()
    test_qjfk_petopen_evolve_js_mock_flow()
    test_xnb_pass_rules_and_config()
    test_xnb_pass_js_mock_flow()
    test_star_rank_rules_and_config()
    test_star_rank_js_mock_flow()
    test_activity_main_postwrite_refresh_flow()
    test_fiveday_task_details_and_post_claim_summary()
    test_owned_cache_loader_strict()
    test_qjfk_enrich_rejects_missing_or_invalid_evo_entries()
    # 经验果配置损坏时禁止静默回退为空名称表
    mod = load_mod()
    td = tempfile.mkdtemp()
    for name, content in (("bad1.json", "{broken"), ("bad2.json", "[]"),
                          ("bad3.json", '{"items": "bad"}'),
                          ("bad4.json", '{"items": [{"id": 0, "name": ""}]}')):
        path = os.path.join(td, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            mod._load_experience_fruit_prize_names(path)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形经验果配置：{name}")
    print("全部通过 ✓")


if __name__ == "__main__":
    main()