#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-honor-medal.py 荣誉勋章/成就奖励接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-honor-medal.py")
    spec = importlib.util.spec_from_file_location("aoqi_honor_medal_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_raw(config, s=(10, 5, 0, 0), tsgrec=None, pg=None, po=None, overrides=None):
    raw = {
        "r": 1, "s1": s[0], "s2": s[1], "s3": s[2], "s4": s[3],
        "tsgrec": list(tsgrec or []), "pg": list(pg or []), "po": list(po or []),
        "si": [-1, -1, -1, -1], "recent": [],
    }
    for aid, ach in config["achievements"].items():
        if ach["isOnline"]:
            raw[f"t{aid}"] = {"p": 0, "lv": 0}
    for key, val in (overrides or {}).items():
        raw[key] = val
    return raw


def test_config_and_rewards():
    mod = load_mod()
    cfg = mod.load_config()
    assert len(cfg["achievements"]) == 75
    assert len(cfg["levelRewards"]) == 100
    assert cfg["achievements"][53]["name"] == "一路相伴"
    level53 = cfg["levelsByAchievement"][53][0]
    assert level53["targetValue"] == 200 and level53["honorValue"] == 5
    assert level53["rewards"][0]["kind"] == "皮肤"
    assert level53["rewards"][0]["petReward"] is True
    assert level53["rewards"][0]["petRewardId"] == 6470
    assert level53["rewards"][0]["compensation"] == "补偿,113:58:1"
    mat = mod.parse_reward_part("物品,8:1:100000")
    assert mat["kind"] == "物品" and mat["itemType"] == 8 and mat["itemId"] == 1 and mat["num"] == 100000
    assert mat["petReward"] is False
    group = mod.parse_reward_part("物品,113:58:1#113:58:1#113:58:1")
    assert group["itemType"] == 113 and group["itemId"] == 58 and "×3组" in group["summary"]
    assert mod.parse_rewards("") == []
    lv10 = next(x for x in cfg["levelRewards"] if x["level"] == 10)
    assert lv10["valueNeed"] == 55 and lv10["rewards"][0]["petRewardId"] == 4869
    print("  ok  静态配置、奖励解析与皮肤/材料奖励字段")


def test_overview_and_plans():
    mod = load_mod()
    cfg = mod.load_config()
    raw = fake_raw(cfg, overrides={
        "t4": {"p": 5, "lv": 401},
        "t53": {"p": 200, "lv": 0},
    })
    ov = mod.build_overview(cfg, raw)
    assert ov["totalHonorValue"] == 15
    assert ov["currentLevel"] == 2
    assert [x["level"] for x in ov["claimableLevelRewards"]] == [2]
    ach4 = next(x for x in ov["achievements"] if x["id"] == 4)
    assert ach4["claimable"] is True
    assert [x["id"] for x in ach4["claimableLevels"]] == [402, 403]
    assert ach4["claimableLevels"][0]["honorValue"] == 3
    plan = mod.plan_claim_achievement(cfg, ov, 4)
    assert plan["canApply"] is True and plan["payload"] == {"t": 4}
    assert plan["targetLevel"]["id"] == 402
    assert plan["honorAfterExpected"] == 13
    plan53 = mod.plan_claim_achievement(cfg, ov, 53)
    assert plan53["canApply"] is True
    assert plan53["payload"] == {"t": 53, "pi": 6470}
    # 未达成与已领完均阻断
    raw2 = fake_raw(cfg, overrides={"t4": {"p": 5, "lv": 403}})
    ov2 = mod.build_overview(cfg, raw2)
    assert mod.plan_claim_achievement(cfg, ov2, 4)["canApply"] is False
    raw3 = fake_raw(cfg, overrides={"t53": {"p": 29, "lv": 0}})
    plan3 = mod.plan_claim_achievement(cfg, mod.build_overview(cfg, raw3), 53)
    assert plan3["canApply"] is False and "未达成" in "；".join(plan3["errors"])
    assert mod.plan_claim_achievement(cfg, ov, 99999)["canApply"] is False

    raw_lv = fake_raw(cfg, s=(20, 20, 10, 10), tsgrec=[])
    ov_lv = mod.build_overview(cfg, raw_lv)
    assert ov_lv["totalHonorValue"] == 60
    assert [x["level"] for x in ov_lv["claimableLevelRewards"]] == [2, 10]
    lv10 = mod.plan_claim_level(cfg, ov_lv, 10)
    assert lv10["canApply"] is True and lv10["payload"] == {"lv": 10, "pi": 4869}
    lv2 = mod.plan_claim_level(cfg, ov_lv, 2)
    assert lv2["canApply"] is True and lv2["payload"] == {"lv": 2}
    assert mod.plan_claim_level(cfg, ov_lv, 17)["canApply"] is False
    assert mod.plan_claim_level(cfg, ov_lv, 3)["canApply"] is False
    raw_lv_claimed = fake_raw(cfg, s=(20, 20, 10, 10), tsgrec=[10])
    assert mod.plan_claim_level(cfg, mod.build_overview(cfg, raw_lv_claimed), 10)["canApply"] is False
    print("  ok  概览解析、成就/等级领取计划、未达成与已领取阻断")


def test_verify_and_js():
    mod = load_mod()
    cfg = mod.load_config()
    before_raw = fake_raw(cfg, overrides={"t4": {"p": 5, "lv": 401}})
    before = mod.build_overview(cfg, before_raw)
    plan = mod.plan_claim_achievement(cfg, before, 4)
    after_raw = fake_raw(cfg, s=(13, 5, 0, 0), overrides={"t4": {"p": 5, "lv": 402}})
    after = mod.build_overview(cfg, after_raw)
    ok, verify = mod.verify_claim_achievement(plan, before, after)
    assert ok is True and verify["honorDeltaActual"] == 3 and verify["newLevelIds"] == [402]
    bad_raw = fake_raw(cfg, s=(10, 5, 0, 0), overrides={"t4": {"p": 5, "lv": 402}})
    ok2, verify2 = mod.verify_claim_achievement(plan, before, mod.build_overview(cfg, bad_raw))
    assert ok2 is False and "荣誉值增量不符" in verify2["error"]

    before_lv_raw = fake_raw(cfg, s=(20, 20, 10, 10), tsgrec=[])
    before_lv = mod.build_overview(cfg, before_lv_raw)
    plan_lv = mod.plan_claim_level(cfg, before_lv, 10)
    after_lv = mod.build_overview(cfg, fake_raw(cfg, s=(20, 20, 10, 10), tsgrec=[10]))
    ok3, verify3 = mod.verify_claim_level(plan_lv, before_lv, after_lv)
    assert ok3 is True and verify3["level"] == 10 and "warning" in verify3
    bad_lv = mod.build_overview(cfg, fake_raw(cfg, s=(20, 20, 10, 10), tsgrec=[]))
    ok4, verify4 = mod.verify_claim_level(plan_lv, before_lv, bad_lv)
    assert ok4 is False and "tsgrec" in verify4["error"]

    read_js = mod.build_info_js()
    assert "131_1" in read_js and "sendXtMessage" in read_js
    claim_ach_js = mod.build_claim_js("131_2", {"t": 4})
    claim_lv_js = mod.build_claim_js("131_3", {"lv": 10, "pi": 4869})
    assert '"t":4' in claim_ach_js and "131_2" in claim_ach_js
    assert '"lv":10' in claim_lv_js and '"pi":4869' in claim_lv_js
    # 官方 ClientXT.request 在回调接收 (resp, ci) 两参时自动给请求负载追加 ci；
    # 荣誉领取两个写接口都必须通过 ActUtil.getNewChangeSetId() 生成 ci，不能省略。
    for js in (claim_ach_js, claim_lv_js):
        assert "ActUtil.getNewChangeSetId" in js
        assert "payload.ci = A.ActUtil.getNewChangeSetId()" in js
        assert "sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cfg.cmd), cfg.cmd, payload)" in js
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory() as td:
            for name, js in (("read.js", read_js), ("ach.js", claim_ach_js), ("level.js", claim_lv_js)):
                path = os.path.join(td, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(js)
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
                assert proc.returncode == 0, f"{name} 语法错误: {proc.stderr}"
    print("  ok  成就/等级写后回读校验与 JS 语法检查")


def test_state_errors_and_gates():
    mod = load_mod()
    cfg = mod.load_config()
    try:
        mod.build_overview(cfg, {"r": 1, "s1": 1, "s2": 0, "s3": 0, "s4": 0})
    except mod.StateError as e:
        assert "tsgrec" in str(e)
    else:
        raise AssertionError("缺 tsgrec 应报错")
    try:
        mod.build_overview(cfg, {"__timeout": True})
    except mod.StateError as e:
        assert "超时" in str(e)
    else:
        raise AssertionError("超时应报错")
    assert mod.response_error_message({"r": -3}) and "已领取" in mod.response_error_message({"r": -3})
    err = mod.response_error_message({"r": 1, "$": 2})
    assert err is not None and "服务端异常" in err
    assert mod.response_error_message({"__timeout": True}) == "请求超时"
    assert mod.response_error_message({"__error": "boom"}) == "请求异常：boom"
    claim_js = mod.build_claim_js("131_1", {"x": 1})
    assert "function classifyWriteResp" in claim_js and "__WRITE_RESP_CLASSIFIER__" not in claim_js
    try:
        mod.assert_outside_repo(os.path.join(SCRIPTS, "tmp.json"))
    except ValueError:
        pass
    else:
        raise AssertionError("仓库内输出路径应拒绝")
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        cases = [
            (["--apply", "--op", "claim-achievement", "--achievement-id", "4", "--out", out], "--user-said"),
            (["--op", "claim-achievement", "--out", out], "--achievement-id"),
            (["--op", "claim-level", "--out", out], "--level"),
            (["--op", "info", "--apply", "--user-said", "查一下", "--out", out], "只读"),
        ]
        for argv, needle in cases:
            try:
                mod.main(argv)
            except SystemExit as e:
                assert needle in str(e), (argv, str(e))
            else:
                raise AssertionError(f"应拒绝参数：{argv}")
    print("  ok  状态缺字段/超时/输出路径与 CLI 写入门禁")


def main():
    test_config_and_rewards()
    test_overview_and_plans()
    test_verify_and_js()
    test_state_errors_and_gates()
    print("aoqi-honor-medal tests passed")


if __name__ == "__main__":
    main()