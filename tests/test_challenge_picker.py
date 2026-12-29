#!/usr/bin/env python3
"""挑战选目标回归测试：公开候选池导出、JS/Python 评分一致与筛选排序。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(name, filename):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)


def test_export_pool_filters_and_classifies():
    mod = load_mod("export_challenge_pool_for_test", "export_challenge_pool.py")
    with tempfile.TemporaryDirectory() as td:
        spirits = os.path.join(td, "spirits")
        write_json(os.path.join(spirits, "1.json"), {"bucket": "1", "items": [
            {"id": "1001", "name": "[灵初]挑战甲", "era": "灵初", "attr": "神暗", "role": "神攻",
             "power": 31000, "obtain": ["挑战灵初甲获得"]},
            {"id": "1002", "name": "[灵初]进化乙", "era": "灵初", "attr": "神光", "role": "神盾",
             "power": 30000, "obtain": ["挑战乙灵初进化获得"]},
            {"id": "1003", "name": "[神运]活动丙", "era": "神运", "attr": "神灵", "role": "神速度",
             "power": 27000, "obtain": ["活动丙神运进化获得"]},
            {"id": "1004", "name": "[灵初]领取丁", "era": "灵初", "attr": "神草", "role": "神平衡",
             "power": 28000, "obtain": ["点亮文字得灵初丁"]},
            {"id": "1005", "name": "[灵初]下线戊", "era": "灵初", "attr": "神火", "role": "神盾",
             "power": 29000, "obtain": ["挑战戊获得（活动已下线）"]},
            {"id": "1006", "name": "[灵初]付费己", "era": "灵初", "attr": "神水", "role": "神盾",
             "power": 29000, "obtain": ["灵初己特惠商城购买获得"]},
            {"id": "1007", "name": "[星迹]旧庚", "era": "星迹", "attr": "神暗", "role": "神攻",
             "power": 25000, "obtain": ["挑战庚获得"]},
            {"id": "1008", "name": "[灵初]空辛", "era": "灵初", "attr": "神暗", "role": "神攻",
             "power": 25000, "obtain": []},
            {"id": "1009", "name": "[神运]双路线", "era": "神运", "attr": "神暗", "role": "神攻",
             "power": 26000, "obtain": ["挑战双路线获得（活动已下线）", "挑战神运双路线获得"]},
        ]})
        stages = os.path.join(td, "stages")
        write_json(os.path.join(stages, "stage-1.json"), {"id": "stage-1", "target_sids": ["1001"]})
        modeled = os.path.join(td, "modeled.json")
        write_json(modeled, {"schema": "aoqi-modeled-sids/1", "ids": ["1001", "1002"]})

        payload = mod.build_payload(spirits, stages, modeled)
        assert payload["schema"] == "aoqi-challenge-pool/1"
        assert payload["eras"] == ["灵初", "神运"]
        by_id = {item["id"]: item for item in payload["items"]}
        assert sorted(by_id) == ["1001", "1002", "1003", "1004", "1009"]
        assert by_id["1001"]["acquisitionType"] == "direct_challenge"
        assert by_id["1001"]["localStage"] is True and by_id["1001"]["modeled"] is True
        assert by_id["1002"]["acquisitionType"] == "evolution_challenge"
        assert by_id["1002"]["localStage"] is False and by_id["1002"]["modeled"] is True
        assert by_id["1003"]["acquisitionType"] == "event_evolution"
        assert by_id["1004"]["acquisitionType"] == "direct_claim"
        assert by_id["1009"]["acquisitionType"] == "direct_challenge"
        assert by_id["1009"]["primaryObtain"] == "挑战神运双路线获得"
        assert all(item["requiresLiveCheck"] is True for item in payload["items"])
        assert payload["scoring"]["priority"] == {"benefit": 0.75, "readiness": 0.25}

        out = os.path.join(td, "out", "challenge-pool.json")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                           "--modeled-file", modeled, "--out", out])
            assert rc == 0 and os.path.exists(out)
            assert mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                             "--modeled-file", modeled, "--out", out, "--check"]) == 0
            write_json(out, {"schema": "broken"})
            assert mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                             "--modeled-file", modeled, "--out", out, "--check"]) == 1
            os.unlink(out)
            assert mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                             "--modeled-file", modeled, "--out", out, "--check"]) == 1
    print("  ok  公开候选池过滤时代/下线/付费/无获取方式，并标记本地建模与关卡")


def test_js_rank_matches_python_scoring_and_filters():
    candidates_mod = load_mod("aoqi_candidates_for_picker_test", "aoqi-challenge-candidates.py")
    owned_rows = [
        {"id": "1", "name": "甲", "role": "神攻", "attr": "神暗", "power": 30000},
        {"id": "2", "name": "乙", "role": "神盾", "attr": "神光", "power": 28000},
    ]
    power_by_id = {"1": 31000, "2": 28000}
    items = [
        {"id": "10", "name": "A", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 30000,
         "acquisitionType": "direct_challenge", "modeled": True, "localStage": False},
        {"id": "2", "name": "B", "era": "灵初", "attr": "神光", "role": "神盾", "power": 33000,
         "acquisitionType": "direct_challenge", "modeled": False, "localStage": False},
        {"id": "11", "name": "C", "era": "神运", "attr": "神暗", "role": "神攻", "power": 29000,
         "acquisitionType": "evolution_challenge", "modeled": False, "localStage": False},
        {"id": "12", "name": "D", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 30500,
         "acquisitionType": "direct_challenge", "modeled": False, "localStage": True},
        {"id": "13", "name": "E", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 29500,
         "acquisitionType": "event_evolution", "modeled": False, "localStage": True},
    ]
    node_script = (
        "const Rank = require(process.argv[1]);\n"
        "const fs = require('fs');\n"
        "const data = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        "const stats = Rank.buildOwnedStats(data.ownedRows, data.powerById);\n"
        "const ranked = Rank.rankCandidates(data.items, stats, data.options);\n"
        "console.log(JSON.stringify({ stats, ranked, labels: Rank.ACQUISITION_LABELS, next: "
        "data.items.map((x) => Rank.nextStep(x)) }));\n"
    )
    rank_js = os.path.join(ROOT, "docs", "challenge-rank.js")

    def run_js(options):
        payload = {"ownedRows": owned_rows, "powerById": power_by_id, "items": items, "options": options}
        proc = subprocess.run(["node", "-e", node_script, rank_js], input=json.dumps(payload),
                              capture_output=True, text=True, timeout=10)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    all_out = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None})
    stats = all_out["stats"]
    assert stats["ownedCount"] == 2 and stats["maxPower"] == 31000
    assert stats["roleCounts"] == {"神攻": 1, "神盾": 1}
    assert stats["attrCounts"] == {"神暗": 1, "神光": 1}
    assert all_out["labels"]["evolution_challenge"] == "挑战进化"

    py_stats = {
        "ownedCount": 2,
        "maxPower": 31000,
        "roleCounts": {"神攻": 1, "神盾": 1},
        "roleBestPower": {"神攻": 31000, "神盾": 28000},
        "attrCounts": {"神暗": 1, "神光": 1},
    }
    expected = []
    for item in items:
        if item["id"] == "2":
            continue
        cand = dict(item)
        cand.update({
            "stages": ["s1"] if item["localStage"] else [],
            "entryType": "activity",
            "send": "btnNewAct_test_showMainPanel",
            "birth": "测试获取",
        })
        cand.update(candidates_mod.score_candidate(cand, py_stats))
        expected.append(cand)
    expected.sort(key=lambda c: (-c["priorityScore"], -c["benefitScore"], -int(c["power"]), c["name"]))
    assert [c["id"] for c in all_out["ranked"]] == [c["id"] for c in expected]
    for js_item, py_item in zip(all_out["ranked"], expected):
        assert js_item["benefitScore"] == py_item["benefitScore"], (js_item, py_item)
        assert js_item["readinessScore"] == py_item["readinessScore"], (js_item, py_item)
        assert js_item["priorityScore"] == py_item["priorityScore"], (js_item, py_item)

    a = next(c for c in all_out["ranked"] if c["id"] == "10")
    assert "补缺职业 辅助" in a["reasons"] and "补缺属性 神灵" in a["reasons"]
    assert "仅有技能模型" in a["reasons"]
    d = next(c for c in all_out["ranked"] if c["id"] == "12")
    assert "本地关卡已建模" in d["reasons"]

    only_direct = run_js({"eras": ["灵初"], "excludeIds": ["2"], "types": ["direct_challenge"]})
    assert [c["id"] for c in only_direct["ranked"]] == ["12", "10"]
    only_claims = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": ["direct_claim"]})
    assert only_claims["ranked"] == []
    assert "精灵图鉴 → 获得方式 → 挑战" in all_out["next"][0]
    assert "前置形态" in all_out["next"][2]
    assert "活动进化" in all_out["next"][4]
    print("  ok  JS 评分与 Python 候选口径一致，拥有排除/类型/时代筛选与下一步文案正确")


def main():
    test_export_pool_filters_and_classifies()
    test_js_rank_matches_python_scoring_and_filters()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()