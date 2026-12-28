#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-challenge-strategies.py 官方通用挑战攻略 1036_1 只读解析与缺失精灵判定回归测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-challenge-strategies.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_strategies_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def synthetic_evo_entries():
    return {
        "1000": {"raceId": 1000, "name": "[神运]前置形态", "evoType": 2, "evoTypeLabel": "放入前置进化",
                 "requiredRaces": [999], "requiredNames": ["[神运]更早形态"], "cmdEvoId": 9000},
        "1001": {"raceId": 1001, "name": "[灵初]测试新获得", "evoType": 3, "evoTypeLabel": "新获得或进化",
                 "requiredRaces": [1000], "requiredNames": ["[神运]前置形态"], "cmdEvoId": 9001},
        "1002": {"raceId": 1002, "name": "[灵初]仅能前置进化", "evoType": 2, "evoTypeLabel": "放入前置进化",
                 "requiredRaces": [1003], "requiredNames": ["[灵初]前置甲"], "cmdEvoId": 9002},
        "1003": {"raceId": 1003, "name": "[灵初]前置甲", "evoType": 2, "evoTypeLabel": "放入前置进化",
                 "requiredRaces": [1099], "requiredNames": ["[神运]前置乙"], "cmdEvoId": 9003},
    }


def synthetic_stages():
    return {
        "4": [
            {"nodeId": 30, "nodeIndex": 3, "name": "4-3 测试新获得", "finishBonus": "PetOpen:1001", "levels": []},
            {"nodeId": 31, "nodeIndex": 4, "name": "4-4 直接获得", "finishBonus": "PetGain:1006", "levels": []},
        ],
        "5": [
            {"nodeId": 38, "nodeIndex": 38, "name": "职业特训", "finishBonus": "",
             "levels": [
                 {"levelId": 1, "levelType": "1", "typeParams": "4242"},
                 {"levelId": 2, "levelType": "2", "typeParams": "0#0"},
             ]},
        ],
    }


def test_query_js_read_only_and_protocol():
    mod = load_mod()
    js = mod.build_query_js(4242, 5000)
    assert "1036_1" in js and "teamId: 4242" in js and "waitMs: 5000" in js
    assert "sendXtMessage" in js and "getExtNameFromCmd" in js
    # 只读包装绝不包含上传/点赞/复制阵容等写命令
    for forbidden in ("1036_5", "1036_6", "1036_7"):
        assert forbidden not in js
    assert mod.CMD_STRATEGY == "1036_1"
    try:
        mod.build_query_js(0)
    except ValueError:
        pass
    else:
        raise AssertionError("非正 teamId 应被拒绝")


def test_parse_and_missing_direct_new_gain():
    mod = load_mod()
    raw = {"ok": True, "params": {
        "r": 1, "is": True, "fl": [],
        "ofl": {
            "id": 17, "ps": "1#2#3#0#0#0#0#0#0", "hs": 111, "sp": 222, "zdl": 1000,
            "cl": [
                {"id": 1, "r": 1001, "n": "[灵初]测试新获得", "s": 1},
                {"id": 2, "r": 1002, "n": "[灵初]仅能前置进化", "s": 2},
                {"id": 3, "r": 1004, "n": "[灵初]仓库已拥有", "s": 3},
            ],
        },
    }}
    owned = [
        {"id": 601, "raceId": 1004, "name": "[灵初]仓库已拥有", "bag": "vip", "power": 12000},
        {"id": 602, "raceId": 2099, "name": "[灵初]无关", "bag": "pack", "power": 3000},
    ]
    doc = mod.build_strategy_doc(
        raw, team_id=33230, owned_pets=owned,
        evo_entries=synthetic_evo_entries(), stages=synthetic_stages(),
        state={"m4": [True, True, True, False]},
    )
    assert doc["ok"] is True and doc["applied"] is False
    a = doc["analysis"]
    assert a["officialAvailable"] is True
    by_race = {p["raceId"]: p for p in a["pets"]}
    assert by_race[1004]["owned"] is True and by_race[1004]["formationUsable"] is True
    assert by_race[1004]["warehouseInstanceIds"] == [601]
    # evoType=3 + 已通过 PetOpen 节点：缺失精灵必须判为可直接新获得，而不是阻塞
    missing = a["missingPets"]
    assert {m["raceId"] for m in missing} == {1001, 1002}
    m1001 = next(m for m in missing if m["raceId"] == 1001)
    assert m1001["canDirectNewGain"] is True and m1001["directClaimAvailable"] is True
    assert any(s["kind"] == "pet-evo-new" and s["payloadTemplate"] == {"pi": -1, "ri": 1001, "evi": 9001, "ch": 0}
               for s in m1001["directClaimSources"]), m1001
    assert any(s["kind"] == "newbietraining-node-reward" and s.get("nodeName") == "4-3 测试新获得"
               and s.get("nodePassed") is True for s in m1001["directClaimSources"]), m1001
    m1002 = next(m for m in missing if m["raceId"] == 1002)
    assert m1002["evoType"] == 2 and m1002["directClaimAvailable"] is False
    assert "前置" in str(m1002.get("blockedReason"))
    form = a["accountFormation"]
    assert form["valid"] is False
    assert form["ps"] == "0#0#601#0#0#0#0#0#0"
    assert form["moveToPack"] == [{"slot": 3, "raceId": 1004, "name": "[灵初]仓库已拥有",
                                  "petId": 601, "petName": "[灵初]仓库已拥有"}]
    assert a["summary"]["missingDirectClaimCount"] == 1
    assert mod.analyze_strategy(mod.normalize_strategy(raw), owned_pets=owned,
                                evo_entries=synthetic_evo_entries(), stages=synthetic_stages(),
                                state={"m4": [False, False, False, False]})["missingPets"][0][
        "directClaimAvailable"] is False  # 节点未通过时不能宣称已可直接领取
    print("  ok  解析官方攻略槽位、识别直接新获得与仓库取回")


def test_all_owned_formation_and_relatives():
    mod = load_mod()
    raw = {"ok": True, "params": {
        "r": 1, "fl": [], "ofl": {
            "id": 9, "ps": "1#2#0#0#0#0#0#0#0",
            "cl": [{"id": 1, "r": 2001, "n": "本体甲", "s": 11},
                   {"id": 2, "r": 2002, "n": "本体乙", "s": 12}],
        },
    }}
    evo = {"2001": {"raceId": 2001, "name": "本体甲", "evoType": 3, "requiredRaces": [2000], "cmdEvoId": 1}}
    owned = [
        {"id": 501, "raceId": 2001, "name": "本体甲", "bag": "pack", "power": 1000},
        {"id": 601, "raceId": 2002, "name": "本体乙", "bag": "vip", "power": 2000},
        {"id": 701, "raceId": 2000, "name": "前置形态", "bag": "vip", "power": 500},
    ]
    a = mod.analyze_strategy(mod.normalize_strategy(raw), owned_pets=owned, evo_entries=evo)
    form = a["accountFormation"]
    assert form["valid"] is True and form["ps"] == "501#601#0#0#0#0#0#0#0"
    assert [x["petId"] for x in form["moveToPack"]] == [601]
    assert a["summary"] == {"totalPets": 2, "ownedCount": 2, "missingCount": 0,
                            "missingDirectClaimCount": 0, "formationValid": True,
                            "moveToPackCount": 1}
    # 同进化链有其它形态时不算缺精灵，但无目标形态背包实例时不能直接写入阵型
    owned_rel = [
        {"id": 701, "raceId": 2000, "name": "前置形态", "bag": "pack", "power": 500},
        {"id": 601, "raceId": 2002, "name": "本体乙", "bag": "pack", "power": 2000},
    ]
    b = mod.analyze_strategy(mod.normalize_strategy(raw), owned_pets=owned_rel, evo_entries=evo)
    row = next(p for p in b["pets"] if p["raceId"] == 2001)
    assert row["owned"] is True and row["ownedExact"] is False
    assert row["ownedViaRelatives"] == [2000] and row["formationUsable"] is False
    assert b["missingPets"] == [] and b["accountFormation"]["valid"] is False
    print("  ok  完整阵容映射、仓库精灵待取回与进化链拥有判定")


def test_cli_raw_offline_and_repo_guard():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        raw_path = os.path.join(td, "raw.json")
        owned_path = os.path.join(td, "owned.json")
        evo_path = os.path.join(td, "evo.json")
        stages_path = os.path.join(td, "stages.json")
        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        raw = {"ok": True, "params": {
            "r": 1, "fl": [], "ofl": {
                "id": 1, "ps": "1#0#0#0#0#0#0#0#0",
                "cl": [{"id": 1, "r": 1001, "n": "[灵初]测试新获得", "s": 1}],
            },
        }}
        write(raw_path, raw)
        write(owned_path, {"pets": []})
        write(evo_path, {"entries": synthetic_evo_entries()})
        write(stages_path, {"maps": synthetic_stages()})
        write(state_path, {"m4": [True, True, True, False]})
        try:
            mod.assert_outside_repo(os.path.join(ROOT, "strategy.json"))
        except ValueError:
            pass
        else:
            raise AssertionError("仓库内输出应被拒绝")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main([
                "--raw", raw_path, "--team-id", "4242", "--owned", owned_path,
                "--evo-config", evo_path, "--stages", stages_path, "--state", state_path,
                "--out", out_path,
            ])
        assert rc == 0 and os.path.exists(out_path)
        result = json.load(open(out_path, encoding="utf-8"))
        assert result["schema"] == "aoqi-challenge-strategy/1"
        assert result["ok"] is True and result["applied"] is False
        assert result["teamId"] == 4242
        summary = json.loads(buf.getvalue())
        assert summary["missingDirectClaimCount"] == 1
        assert summary["missingPets"][0]["raceId"] == 1001
        assert summary["missingPets"][0]["directClaimAvailable"] is True
        assert "可直接新获得" in summary["missingPets"][0]["sources"][0]["note"] or \
            summary["missingPets"][0]["sources"][0]["applyHint"].endswith("--pi -1")
        # 按地图/节点/小关解析 teamId
        stages = mod.load_stages(stages_path)
        assert mod.resolve_stage_level_team_id(stages, 5, 38, 1) == 4242
        try:
            mod.resolve_stage_level_team_id(stages, 5, 38, 2)
        except ValueError:
            pass
        else:
            raise AssertionError("非实战关卡不应解析 teamId")
    print("  ok  离线回放 CLI、关卡 teamId 解析与仓库外输出门禁")


def main():
    test_query_js_read_only_and_protocol()
    test_parse_and_missing_direct_new_gain()
    test_all_owned_formation_and_relatives()
    test_cli_raw_offline_and_repo_guard()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()