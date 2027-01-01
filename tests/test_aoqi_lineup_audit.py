#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-lineup-audit.py 与拥有状态公共口径回归测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def load_mod(filename, module_name):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def fixtures():
    index_rows = [
        [320425, "[灵初]壮志承运·青云", "灵初", "", "", "", 1, "", ""],
        [315956, "[神运]神谕壮志·青云", "神运", "", "", "", 1, "", ""],
        [320418, "[灵初]万象虚允·奈非利塔", "灵初", "", "", "", 1, "", ""],
        [321581, "[灵初]虚构神权·奈非利塔", "灵初", "", "", "", 1, "", ""],
        [322096, "[灵初]天鹰守域·阿瑞斯", "灵初", "", "", "", 1, "", "天鹰阿瑞斯"],
        [314905, "[星迹]奇迹森辉·阿瑞斯", "星迹", "", "", "", 1, "", ""],
    ]
    evo_entries = {
        "7403": {
            "raceId": 7403, "name": "[灵初]虚构神权·奈非利塔", "evoType": 2,
            "evoTypeLabel": "仅放入进化", "requiredRaces": [5990],
            "requiredNames": ["[神运]虚构之神·奈非利塔"], "cmdEvoId": 834,
        },
        "5990": {
            "raceId": 5990, "name": "[神运]虚构之神·奈非利塔", "evoType": 2,
            "evoTypeLabel": "仅放入进化", "requiredRaces": [], "requiredNames": [], "cmdEvoId": 1,
        },
        "320418": {
            "raceId": 320418, "name": "[灵初]万象虚允·奈非利塔", "evoType": 1,
            "evoTypeLabel": "直接新获得", "requiredRaces": [], "requiredNames": [], "cmdEvoId": 2,
        },
        "7094": {
            "raceId": 7094, "name": "[灵初]壮志承运·青云", "evoType": 1,
            "evoTypeLabel": "直接新获得", "requiredRaces": [], "requiredNames": [], "cmdEvoId": 3,
        },
    }
    owned = {"at": "2026-12-31T00:00:00Z", "pets": [
        {"id": 25, "raceId": 5990, "name": "[神运]虚构之神·奈非利塔", "bag": "pack", "level": 120, "power": 27000},
        {"id": 286, "raceId": 7094, "name": "[灵初]壮志承运·青云", "bag": "vip", "level": 120, "power": 0},
    ]}
    return index_rows, evo_entries, owned


def test_pet_status_utils():
    from aoqi import pet_status as util
    pack = util.classify_instances([{"id": 1, "raceId": 10, "name": "甲", "bag": "pack"}])
    assert pack["availability"] == util.PACK_READY and pack["ownedExact"] is True
    assert pack["formationUsableAfterRetrieve"] is True and pack["warehouseNeedsRetrieve"] is False
    wh = util.classify_instances([{"id": 2, "raceId": 10, "name": "甲", "bag": "vip"}])
    assert wh["availability"] == util.WAREHOUSE_NEEDS_RETRIEVE and wh["ownedExact"] is True
    assert wh["warehouseNeedsRetrieve"] is True and wh["formationUsableAfterRetrieve"] is True
    assert "取回背包" in wh["availabilityMessage"]
    none = util.classify_instances([])
    assert none["availability"] == util.NOT_OWNED_EXACT and none["ownedExact"] is False
    only_no_id = util.classify_instances([{"raceId": 10, "name": "甲", "bag": "vip"}])
    assert only_no_id["availability"] == util.OWNED_NOT_DEPLOYABLE
    print("  ok  拥有状态公共口径区分背包/仓库/未拥有/缺实例")


def test_build_audit_and_target_isolation():
    mod = load_mod("aoqi-lineup-audit.py", "aoqi_lineup_audit_test")
    index_rows, evo_entries, owned_raw = fixtures()
    owned, meta = owned_raw["pets"], owned_raw
    indexes = [
        {"sid": r[0], "name": r[1], "aliases": [r[8]] if len(r) > 8 and r[8] else []}
        for r in index_rows
    ]
    evo = {str(k): {**v, "raceId": v["raceId"], "name": v["name"]} for k, v in evo_entries.items()}
    items = [
        {"slot": 1, "name": "[灵初]壮志承运·青云", "raceId": None},
        {"slot": 2, "name": "青云", "raceId": None},
        {"slot": 3, "name": "[灵初]万象虚允·奈非利塔", "raceId": None},
        {"slot": 4, "name": "天鹰阿瑞斯", "raceId": None},
        {"slot": 5, "name": "完全不存在的名称", "raceId": None},
    ]
    doc = mod.build_audit(
        owned_pets=owned, evo_entries=evo, index_rows=indexes,
        lineup_items=items, target_race=7403, owned_meta=meta,
    )
    rows = doc["lineup"]
    assert rows[0]["availability"] == "warehouse_needs_retrieve"
    assert rows[0]["officialName"] == "[灵初]壮志承运·青云" and rows[0]["raceId"] == 7094
    assert rows[0]["ownedExact"] is True and rows[0]["ownedInWarehouse"] is True
    assert not rows[0]["ownedInPack"] and "取回背包" in rows[0]["availabilityMessage"]
    assert rows[1]["availability"] == "ambiguous_name" and rows[1]["ownedExact"] is None
    assert len(rows[1]["matchedCandidates"]) == 2
    assert rows[2]["availability"] == "not_owned_exact" and rows[2]["officialName"] == "[灵初]万象虚允·奈非利塔"
    assert rows[3]["resolution"] == "alias" and rows[3]["officialName"] == "[灵初]天鹰守域·阿瑞斯"
    assert rows[3]["availability"] == "not_owned_exact" and rows[3]["raceId"] is None
    assert rows[4]["availability"] == "unverified" and rows[4]["ownedExact"] is None
    target = doc["target"]
    assert target["raceId"] == 7403 and target["configured"] is True
    assert target["requiredRaces"] == [5990]
    assert [r["raceId"] for r in target["requiredPets"]] == [5990]
    assert target["requiredPets"][0]["availability"] == "pack_ready"
    assert target["allRequiredOwned"] is True and target["allRequiredInPack"] is True
    assert 320418 not in target["requiredRaces"]
    assert all(r["raceId"] != 320418 for r in target["requiredPets"])
    assert doc["summary"]["warehouseNeedsRetrieveCount"] == 1
    assert doc["summary"]["ambiguousCount"] == 1
    assert doc["summary"]["notOwnedExactCount"] == 2
    assert doc["summary"]["unverifiedCount"] == 1
    assert doc["summary"]["targetRequiredCount"] == 1
    # 仓库里的前置仍是已拥有（需要取回），不能报成缺失
    owned_wh = [dict(p) for p in owned] + [
        {"id": 26, "raceId": 5990, "name": "[神运]虚构之神·奈非利塔", "bag": "vip", "level": 120, "power": 0}
    ]
    owned_wh = [p for p in owned_wh if p["id"] != 25]
    doc_wh = mod.build_audit(
        owned_pets=owned_wh, evo_entries=evo, index_rows=indexes, lineup_items=[], target_race=7403,
    )
    req = doc_wh["target"]["requiredPets"][0]
    assert req["availability"] == "warehouse_needs_retrieve" and req["ownedExact"] is True
    assert doc_wh["target"]["allRequiredOwned"] is True
    assert doc_wh["target"]["allRequiredInPack"] is False
    assert doc_wh["target"]["warehouseRequiredRaces"] == [5990]
    assert doc_wh["target"]["missingRequiredRaces"] == []
    # 目标不在官方进化配置时不得从攻略阵容推断前置
    doc_unknown = mod.build_audit(
        owned_pets=owned, evo_entries=evo, index_rows=indexes,
        lineup_items=[{"slot": 1, "name": "[灵初]万象虚允·奈非利塔", "raceId": None}],
        target_race=999999,
    )
    assert doc_unknown["target"]["configured"] is False
    assert doc_unknown["target"]["requiredRaces"] == []
    assert doc_unknown["target"]["allRequiredOwned"] is None
    assert "不得用攻略阵容精灵代替目标前置" in doc_unknown["target"]["note"]
    print("  ok  外部名单核对、仓库状态、歧义待核对与目标前置隔离")


def test_resolve_by_race_and_conflict():
    mod = load_mod("aoqi-lineup-audit.py", "aoqi_lineup_audit_test2")
    index_rows, evo_entries, owned_raw = fixtures()
    owned = owned_raw["pets"]
    indexes = [
        {"sid": r[0], "name": r[1], "aliases": [r[8]] if len(r) > 8 and r[8] else []}
        for r in index_rows
    ]
    evo = {str(k): dict(v) for k, v in evo_entries.items()}
    items = [
        {"slot": 1, "name": "奇怪名字", "raceId": 7094},
        {"slot": 2, "name": "奇怪名字", "raceId": 320418},
        {"slot": 3, "name": "[灵初]壮志承运·青云", "raceId": 12345},
        {"slot": 4, "name": None, "raceId": 7094},
        {"slot": 5, "name": None, "raceId": 888888},
    ]
    doc = mod.build_audit(owned_pets=owned, evo_entries=evo, index_rows=indexes, lineup_items=items)
    r0, r1, r2, r3, r4 = doc["lineup"]
    assert r0["resolution"] == "race_id_resolved"
    assert r0["officialName"] == "[灵初]壮志承运·青云" and r0["availability"] == "warehouse_needs_retrieve"
    assert r1["resolution"] == "race_id_resolved"
    assert r1["officialName"] == "[灵初]万象虚允·奈非利塔" and r1["availability"] == "not_owned_exact"
    assert r2["resolution"] == "race_id_conflict" and r2["availability"] == "unverified"
    assert r2["conflict"]["catalogRaceIds"] == [7094]
    assert r3["resolution"] == "race_id_resolved" and r3["availability"] == "warehouse_needs_retrieve"
    assert r3["officialName"] == "[灵初]壮志承运·青云"
    assert r4["resolution"] == "race_id_only" and r4["availability"] == "not_owned_exact"
    print("  ok  raceId 回查官方名、冲突阻断与仅 raceId 核对")


def test_cli_offline_and_output_guard():
    mod = load_mod("aoqi-lineup-audit.py", "aoqi_lineup_audit_cli_test")
    _, evo_entries, owned = fixtures()
    index_rows, _, _ = fixtures()
    with tempfile.TemporaryDirectory() as td:
        index_path = os.path.join(td, "spirits-index.json")
        evo_path = os.path.join(td, "pet-evo-config.json")
        owned_path = os.path.join(td, "owned.json")
        lineup_path = os.path.join(td, "lineup.json")
        out_path = os.path.join(td, "audit.json")
        write(index_path, {"rows": index_rows})
        write(evo_path, {"entries": evo_entries})
        write(owned_path, owned)
        write(lineup_path, {
            "lineup": [
                "[灵初]壮志承运·青云",
                "青云",
                {"name": "[灵初]万象虚允·奈非利塔"},
                {"raceId": 5990},
            ]
        })
        try:
            mod._assert_outside_repo(os.path.join(ROOT, "lineup-audit.json"))
        except ValueError:
            pass
        else:
            raise AssertionError("仓库内输出应被拒绝")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main([
                "--lineup-file", lineup_path, "--target-race", "7403",
                "--owned", owned_path, "--evo-config", evo_path,
                "--spirits-index", index_path, "--out", out_path,
            ])
        assert rc == 0 and os.path.exists(out_path), buf.getvalue()
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["schema"] == "aoqi-lineup-audit/1"
        assert saved["readOnly"] is True and saved["applied"] is False
        assert saved["sources"]["ownedAt"] == "2026-12-31T00:00:00Z"
        assert saved["summary"]["totalLineupEntries"] == 4
        assert saved["summary"]["warehouseNeedsRetrieveCount"] == 1
        assert saved["summary"]["ambiguousCount"] == 1
        assert saved["target"]["requiredRaces"] == [5990]
        printed = json.loads(buf.getvalue())
        assert printed["out"] == out_path
        assert printed["target"]["allRequiredOwned"] is True
        # --names 与 --target-race 可单独使用
        out2 = os.path.join(td, "audit2.json")
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = mod.main([
                "--names", "青云，万象虚允·奈非利塔", "--target-race", "7403",
                "--owned", owned_path, "--evo-config", evo_path,
                "--spirits-index", index_path, "--out", out2,
            ])
        assert rc2 == 0 and os.path.exists(out2)
        saved2 = json.load(open(out2, encoding="utf-8"))
        assert saved2["lineup"][1]["resolution"] == "base_name"
        assert saved2["lineup"][1]["officialName"] == "[灵初]万象虚允·奈非利塔"
        # 输出仓库内返回码 2
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc3 = mod.main([
                "--names", "青云", "--owned", owned_path, "--evo-config", evo_path,
                "--spirits-index", index_path, "--out", os.path.join(ROOT, "bad.json"),
            ])
        assert rc3 == 2 and "仓库外" in err.getvalue()
    print("  ok  CLI 离线核对、--names 入口与仓库外输出门禁")


def test_strict_loaders_and_skill_rule_text():
    mod = load_mod("aoqi-lineup-audit.py", "aoqi_lineup_audit_loader_test")
    _, _, owned = fixtures()
    with tempfile.TemporaryDirectory() as td:
        bad_index = os.path.join(td, "kind.json")
        write(bad_index, {"rows": [["bad-id", "名字"]]})
        try:
            mod._load_spirits_index(bad_index)
        except ValueError as exc:
            assert "sid" in str(exc)
        else:
            raise AssertionError("非法 sid 应报错")
        bad_owned = os.path.join(td, "owned.json")
        write(bad_owned, {"pets": [{"id": 1, "raceId": 0, "name": "甲", "bag": "pack"}]})
        try:
            mod._load_owned_snapshot(bad_owned)
        except ValueError as exc:
            assert "raceId" in str(exc)
        else:
            raise AssertionError("非法 raceId 应报错")
        write(bad_owned, {"pets": [{"id": True, "raceId": 10, "name": "甲", "bag": "pack"}]})
        try:
            mod._load_owned_snapshot(bad_owned)
        except ValueError as exc:
            assert "id" in str(exc)
        else:
            raise AssertionError("非法 id 应报错")
    skill = open(os.path.join(ROOT, "skills", "aoqi-guide", "SKILL.md"), encoding="utf-8").read()
    account = open(os.path.join(ROOT, "skills", "aoqi-guide", "references", "account-operations.md"),
                   encoding="utf-8").read()
    for phrase in (
        "scripts/aoqi-lineup-audit.py",
        "仓库已拥有需取回",
        "目标进化前置只从官方 `pet-evo-config.json` 的 `requiredRaces` 读取",
        "攻略阵容里的精灵不得当作目标前置",
    ):
        assert phrase in skill, phrase
    assert "不是未拥有或不能用" in account
    print("  ok  严格读取与 SKILL 硬性事实汇报规则文本")


def main():
    test_pet_status_utils()
    test_build_audit_and_target_isolation()
    test_resolve_by_race_and_conflict()
    test_cli_offline_and_output_guard()
    test_strict_loaders_and_skill_rule_text()
    print("aoqi-lineup-audit tests passed")


if __name__ == "__main__":
    main()
