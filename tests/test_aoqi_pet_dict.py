#!/usr/bin/env python3
"""aoqi-pet-dict.py 精灵图鉴获得方式只读查询与入口在线核验测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-pet-dict.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_dict_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def make_fixtures(td):
    dictionary = [
        {
            "raceId": 3924, "name": "启元黄金·龙尊", "birth": "活动黄金龙启元进化获得",
            "send": "arrow_qiyuangolddragon", "dictId": 3438,
        },
        {
            "raceId": 7688, "name": "[灵初]万圣奇境·卡拉", "birth": "灵初卡拉全民得",
            "send": "arrow_lingchukala",
        },
        {
            "raceId": 9001, "name": "无入口测试精灵", "birth": "活动获得", "send": "",
        },
        {
            "raceId": 9002, "name": "服务入口测试精灵", "birth": "荣誉勋章获得",
            "send": "service_HonorMedalService_showMainPanel",
        },
    ]
    evo = {"entries": {"3924": {
        "name": "启元黄金·龙尊", "evoType": 3, "evoTypeLabel": "新获得或进化",
        "requiredRaces": [3423], "requiredNames": ["天启黄金·龙尊"],
    }}}
    owned = {"pets": []}
    dict_path = os.path.join(td, "pet-dict.json")
    evo_path = os.path.join(td, "pet-evo-config.json")
    owned_path = os.path.join(td, "owned.json")
    write(dict_path, dictionary)
    write(evo_path, evo)
    write(owned_path, owned)
    return dict_path, evo_path, owned_path


def make_probe(send="arrow_qiyuangolddragon", online=False, birth="活动黄金龙启元进化获得"):
    return {
        "ok": True, "raceId": 3924,
        "dict": {"raceId": 3924, "name": "启元黄金·龙尊", "birth": birth, "send": send},
        "entryActivity": "qiyuangolddragon", "activityOnline": online,
    }


def test_offline_local_lookup_and_evolution_semantics():
    mod = load_mod()
    td = tempfile.mkdtemp()
    dict_path, evo_path, owned_path = make_fixtures(td)
    out_path = os.path.join(td, "out.json")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(["--name", "启元黄金·龙尊", "--dict", dict_path, "--pet-evo-config", evo_path,
                       "--owned", owned_path, "--out", out_path])
    assert rc == 0
    result = json.load(open(out_path, encoding="utf-8"))
    assert result["schema"] == "aoqi-pet-dict/1"
    assert result["mode"] == "local" and result["readOnly"] is True
    pet = result["pet"]
    assert pet["raceId"] == 3924 and pet["owned"] is False
    assert pet["acquisitionType"] == "event_evolution"
    assert pet["entry"]["entryType"] == "arrow"
    assert pet["entry"]["entryActivity"] == "qiyuangolddragon"
    assert pet["entry"]["entryAction"] == "showEvolvePanel"
    assert "toShowNewAct" in pet["entry"]["clientRoute"]
    evo = pet["evolution"]
    assert evo["evoType"] == 3
    assert evo["required"][0]["raceId"] == 3423 and evo["required"][0]["owned"] is False
    assert evo["petOpenRequiredForDirectNewGain"] is True
    assert evo["petOpenVerified"] is False
    assert evo["directNewGainReady"] is None
    assert "PetOpen 已开启" in evo["recommendedPath"]
    assert evo["options"][0]["requiresPetOpen"] is True
    assert pet["status"] == "unverified_local" and pet["claimable"] is None
    assert "未连接游戏核验入口是否在线" in pet["reason"]
    print("  ok  本地图鉴查询与 PetOpen 语义")


def test_replay_entry_offline_online_and_drift():
    mod = load_mod()
    td = tempfile.mkdtemp()
    dict_path, evo_path, owned_path = make_fixtures(td)
    offline_probe = os.path.join(td, "probe-offline.json")
    online_probe = os.path.join(td, "probe-online.json")
    drift_probe = os.path.join(td, "probe-drift.json")
    write(offline_probe, make_probe(online=False))
    write(online_probe, make_probe(online=True))
    write(drift_probe, make_probe(send="arrow_other", online=False))
    out_path = os.path.join(td, "out.json")

    def run(probe_path):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = mod.main(["--race-id", "3924", "--dict", dict_path, "--pet-evo-config", evo_path,
                           "--owned", owned_path, "--raw-probe", probe_path, "--out", out_path])
        assert rc == 0
        return json.load(open(out_path, encoding="utf-8"))["pet"]

    offline = run(offline_probe)
    assert offline["status"] == "entry_offline" and offline["claimable"] is False
    assert "qiyuangolddragon" in offline["reason"] and "不在线" in offline["reason"]
    assert offline["probe"]["activityOnline"] is False

    online = run(online_probe)
    assert online["status"] == "entry_online_unverified" and online["claimable"] is None
    assert "不能仅凭图鉴入口判定可领取" in online["reason"]
    assert online["probe"]["activityOnline"] is True

    drift = run(drift_probe)
    assert drift["status"] == "entry_offline"
    assert drift["dictDrift"]["send"] == {"local": "arrow_qiyuangolddragon", "live": "arrow_other"}
    print("  ok  图鉴入口不在线/在线待核验与字典漂移")


def test_owned_no_entry_service_entry_and_probe_error():
    mod = load_mod()
    td = tempfile.mkdtemp()
    dict_path, evo_path, owned_path = make_fixtures(td)
    rows = mod.load_dictionary(dict_path)
    cand = mod.load_module("aoqi_candidates_for_pet_dict_test", "aoqi-challenge-candidates.py")
    claim = mod.load_module("aoqi_claim_check_for_pet_dict_test", "aoqi-claim-check.py")
    evo_config = claim.load_evo_config(evo_path)

    # 已拥有优先于入口状态
    pet_row = mod.lookup_dictionary(rows, 3924, None)
    entry = mod.build_entry_info(pet_row, cand)
    evo = mod.build_evolution_info(3924, claim, evo_config, {3924})
    pet = mod.evaluate_pet(pet_row, entry, "event_evolution", evo, {3924}, make_probe(online=True), "replay")
    assert pet["status"] == "already_owned" and pet["claimable"] is False

    # 无入口
    row = mod.lookup_dictionary(rows, None, "无入口测试精灵")
    entry = mod.build_entry_info(row, cand)
    pet = mod.evaluate_pet(row, entry, "other", None, set(), make_probe(online=False), "replay")
    assert pet["status"] == "no_entry" and pet["claimable"] is False

    # 服务入口未包装
    row = mod.lookup_dictionary(rows, 9002, None)
    entry = mod.build_entry_info(row, cand)
    pet = mod.evaluate_pet(row, entry, "other", None, set(), make_probe(online=True), "replay")
    assert pet["status"] == "entry_unwrapped" and pet["claimable"] is None

    # 探针失败与异常
    row = mod.lookup_dictionary(rows, 3924, None)
    entry = mod.build_entry_info(row, cand)
    pet = mod.evaluate_pet(row, entry, "event_evolution", evo, set(), {"ok": False, "error": "timeout"}, "replay")
    assert pet["status"] == "probe_error" and pet["claimable"] is None
    pet = mod.evaluate_pet(row, entry, "event_evolution", evo, set(),
                           {"ok": True, "dict": {}, "entryActivity": "qiyuangolddragon",
                            "activityOnline": None, "activityError": "boom"}, "replay")
    assert pet["status"] == "probe_error" and "boom" in pet["reason"]

    # 名称歧义拒绝
    try:
        mod.lookup_dictionary(rows + [{"raceId": 9999, "name": "无入口测试精灵", "birth": "", "send": ""}],
                              None, "无入口测试精灵")
    except ValueError as exc:
        assert "命中多个 raceId" in str(exc)
    else:
        raise AssertionError("重名应拒绝")
    print("  ok  已拥有/无入口/服务入口/探针错误分支")


def test_js_builder_is_read_only_and_output_outside_repo():
    mod = load_mod()
    js = mod.build_entry_js(3924, "qiyuangolddragon")
    assert "getDataItemByRaceId" in js
    assert "actIsOnline" in js
    assert "qiyuangolddragon" in js
    for forbidden in ("sendXtMessage", "evoPet", "1019_1", "1022_1", "draw", "lightUp"):
        assert forbidden not in js
    try:
        mod.assert_outside_repo(os.path.join(ROOT, "pet-dict.json"))
    except ValueError:
        pass
    else:
        raise AssertionError("仓库内输出应拒绝")
    print("  ok  在线探针只读与输出仓库外校验")


def test_pet_dict_strict_loaders():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "dict.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.load_dictionary(bad)
        except ValueError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏图鉴字典应报错")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump([{"raceId": 1}, "bad"], f)
        try:
            mod.load_dictionary(bad)
        except ValueError as exc:
            assert "必须是对象" in str(exc), exc
        else:
            raise AssertionError("非对象图鉴行应报错")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.read_json(bad, "探针结果")
        except ValueError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏探针应报错")
    print("  ok  图鉴字典与探针严格读取")


if __name__ == "__main__":
    test_offline_local_lookup_and_evolution_semantics()
    test_replay_entry_offline_online_and_drift()
    test_owned_no_entry_service_entry_and_probe_error()
    test_js_builder_is_read_only_and_output_outside_repo()
    test_pet_dict_strict_loaders()
    print("全部通过")
