#!/usr/bin/env python3
"""挑战选目标回归测试：公开候选池导出、JS/Python 评分一致、筛选排序与页面静态约束。"""
from __future__ import annotations

import contextlib
import copy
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
             "power": 31000, "obtain": ["挑战灵初甲获得"], "thumb": "thumbs/1/1001.webp"},
            {"id": "1002", "name": "[灵初]进化乙(神平衡)", "era": "灵初", "attr": "神光", "role": "神盾",
             "power": 30000, "obtain": ["挑战乙灵初进化获得"], "thumb": "thumbs/1/1002.webp"},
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
            {"id": "1010", "name": "[灵初]前置甲(神攻)", "era": "灵初", "attr": "神暗", "role": "神攻",
             "power": 30000, "obtain": ["挑战灵初甲获得"], "thumb": "thumbs/1/1010.webp"},
        ]})
        stages = os.path.join(td, "stages")
        write_json(os.path.join(stages, "stage-1.json"), {"id": "stage-1", "target_sids": ["1001"]})
        modeled = os.path.join(td, "modeled.json")
        write_json(modeled, {"schema": "aoqi-modeled-sids/1", "ids": ["1001", "1002"]})
        evo_config = os.path.join(td, "pet-evo-config.json")
        write_json(evo_config, {"schema": "aoqi-pet-evo-config/1", "entries": {
            "1": {"raceId": 1, "name": "[灵初]进化乙", "requiredNames": ["[灵初]前置甲"], "requiredRaces": [777]},
            "2": {"raceId": 2, "name": "[神运]活动丙", "requiredNames": ["[神运]前置乙"]},
        }})

        payload = mod.build_payload(spirits, stages, modeled, evo_config)
        assert payload["schema"] == "aoqi-challenge-pool/4"
        assert payload["eras"] == ["灵初", "神运"]
        by_id = {item["id"]: item for item in payload["items"]}
        assert sorted(by_id) == ["1001", "1002", "1003", "1004", "1009", "1010"]
        assert by_id["1001"]["acquisitionType"] == "direct_challenge"
        assert by_id["1001"]["localStage"] is True and by_id["1001"]["modeled"] is True
        assert by_id["1001"]["thumb"] == "thumbs/1/1001.webp"
        assert by_id["1002"]["acquisitionType"] == "evolution_challenge"
        assert by_id["1002"]["localStage"] is False and by_id["1002"]["modeled"] is True
        assert by_id["1002"]["prereqKnown"] is True and by_id["1002"]["prereqNames"] == ["[灵初]前置甲"]
        assert by_id["1002"]["prereqRaces"] == [777]
        nodes = payload["prereqNodes"]
        assert by_id["1002"]["prereqChain"] == ["777"]
        assert by_id["1002"].get("prereqChainTruncated") is None
        assert nodes["777"] == {
            "name": "[灵初]前置甲(神攻)", "raceId": 777, "id": "1010", "acquisitionType": "direct_challenge"
        }
        assert by_id["1003"]["acquisitionType"] == "event_evolution"
        assert by_id["1003"]["prereqKnown"] is True and by_id["1003"]["prereqNames"] == ["[神运]前置乙"]
        assert by_id["1003"]["prereqChain"] == ["name:[神运]前置乙"]
        assert nodes["name:[神运]前置乙"] == {"name": "[神运]前置乙", "obtainStatus": "missing"}
        assert by_id["1004"]["acquisitionType"] == "direct_claim"
        assert "prereqNames" not in by_id["1004"]
        assert by_id["1009"]["acquisitionType"] == "direct_challenge"
        assert by_id["1009"]["primaryObtain"] == "挑战神运双路线获得"
        assert all(item["requiresLiveCheck"] is True for item in payload["items"])
        assert payload["scoring"]["priority"] == {"benefit": 0.75, "readiness": 0.25}
        for retired in ("obtain", "release", "acquisitionLabel", "isChallenge", "isDirectClaim",
                        "needsEvolution", "canLocalConfirm"):
            assert all(retired not in item for item in payload["items"]), retired

        # 结构校验：共享节点引用完整、状态枚举合法、链无重复且截断与深度上限一致
        assert mod.validate_challenge_pool(copy.deepcopy(payload))["schema"] == "aoqi-challenge-pool/4"

        def expect_invalid(mutator, fragment):
            sample = copy.deepcopy(payload)
            mutator(sample)
            try:
                mod.validate_challenge_pool(sample)
            except ValueError as exc:
                assert fragment in str(exc), str(exc)
            else:
                raise AssertionError(f"应校验失败：{fragment}")

        def evolution_item(sample):
            return next(item for item in sample["items"] if item["id"] == "1002")

        expect_invalid(lambda s: evolution_item(s)["prereqChain"].append("no-such-node"), "缺失节点")
        expect_invalid(lambda s: s["prereqNodes"]["777"].update({"obtainStatus": "broken"}), "状态非法")
        expect_invalid(lambda s: evolution_item(s)["prereqChain"].append("777"), "重复节点")
        expect_invalid(lambda s: evolution_item(s).update({"prereqChainTruncated": True}), "链深度不一致")
        expect_invalid(lambda s: s.update({"schema": "aoqi-challenge-pool/3"}), "schema")

        out = os.path.join(td, "out", "challenge-pool.json")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                           "--modeled-file", modeled, "--evo-config-file", evo_config, "--out", out])
            assert rc == 0 and os.path.exists(out)
            assert mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                             "--modeled-file", modeled, "--evo-config-file", evo_config, "--out", out, "--check"]) == 0
            write_json(out, {"schema": "broken"})
            assert mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                             "--modeled-file", modeled, "--evo-config-file", evo_config, "--out", out, "--check"]) == 1
            os.unlink(out)
            assert mod.main(["--spirits-dir", spirits, "--stages-dir", stages,
                             "--modeled-file", modeled, "--evo-config-file", evo_config, "--out", out, "--check"]) == 1
    print("  ok  公开候选池过滤时代/下线/付费/无获取方式，并以共享节点字典导出多步前置链")


def test_prereq_chain_depth_and_status():
    mod = load_mod("aoqi_candidates_chain_test", "aoqi-challenge-candidates.py")
    assert mod.MAX_CHAIN_DEPTH >= 10

    def build_deep(depth):
        entries = {}
        catalog = {}
        for i in range(1, depth + 1):
            name = f"[灵初]形态{i}"
            entries[mod.normalize_name(name)] = {
                "name": name, "raceId": 1000 + i,
                "requiredNames": [f"[灵初]形态{i + 1}"] if i < depth else [],
                "requiredRaces": [],
            }
            catalog[mod.normalize_name(name)] = {
                "id": str(500 + i), "name": name, "era": "灵初", "obtain": ["挑战形态获得"],
            }
        entries[mod.normalize_name("[灵初]目标")] = {
            "name": "[灵初]目标", "raceId": 2000,
            "requiredNames": ["[灵初]形态1"], "requiredRaces": [],
        }
        return mod.build_prereq_chain("[灵初]目标", entries, catalog)

    # 10 层链必须完整展开，不能被旧的 6 层上限截断
    chain10, truncated10 = build_deep(10)
    assert len(chain10) == 10 and truncated10 is False
    assert chain10[0]["name"] == "[灵初]形态10" and chain10[-1]["name"] == "[灵初]形态1"

    # 超过上限时返回固定上限长度并标记截断，提示更早形态待核对
    chain_over, truncated_over = build_deep(mod.MAX_CHAIN_DEPTH + 2)
    assert len(chain_over) == mod.MAX_CHAIN_DEPTH and truncated_over is True
    assert chain_over[0]["name"] == f"[灵初]形态{mod.MAX_CHAIN_DEPTH}"

    # 节点获取状态：已归类、旧时代、已下线、付费/商城、未归类、图鉴未找到
    entries = {mod.normalize_name("[测试]目标"): {
        "name": "[测试]目标", "raceId": 9999,
        "requiredNames": ["[灵初]节点现", "[星迹]节点旧", "[灵初]节点下线", "[灵初]节点付费",
                          "[灵初]节点未知", "[灵初]节点缺失"],
        "requiredRaces": [],
    }}
    catalog = {
        mod.normalize_name("[灵初]节点现"): {"id": "1", "name": "[灵初]节点现", "era": "灵初",
                                            "obtain": ["挑战节点现获得"]},
        mod.normalize_name("[星迹]节点旧"): {"id": "2", "name": "[星迹]节点旧", "era": "星迹",
                                            "obtain": ["挑战节点旧获得"]},
        mod.normalize_name("[灵初]节点下线"): {"id": "3", "name": "[灵初]节点下线", "era": "灵初",
                                             "obtain": ["挑战节点下线获得（活动已下线）"]},
        mod.normalize_name("[灵初]节点付费"): {"id": "4", "name": "[灵初]节点付费", "era": "灵初",
                                             "obtain": ["特惠商城购买获得"]},
        mod.normalize_name("[灵初]节点未知"): {"id": "5", "name": "[灵初]节点未知", "era": "灵初",
                                             "obtain": ["神秘方式获得"]},
    }
    nodes, truncated = mod.build_prereq_chain("[测试]目标", entries, catalog)
    by_name = {n["name"]: n for n in nodes}
    assert truncated is False and len(nodes) == 6
    assert by_name["[灵初]节点现"]["acquisitionType"] == "direct_challenge"
    assert "obtainStatus" not in by_name["[灵初]节点现"]
    assert by_name["[星迹]节点旧"]["obtainStatus"] == "old_era"
    assert by_name["[灵初]节点下线"]["obtainStatus"] == "offline"
    assert by_name["[灵初]节点付费"]["obtainStatus"] == "paid"
    assert by_name["[灵初]节点未知"]["obtainStatus"] == "unknown"
    assert by_name["[灵初]节点缺失"]["obtainStatus"] == "missing"
    assert "id" not in by_name["[灵初]节点缺失"]
    assert mod.chain_step_label(by_name["[灵初]节点现"]) == "直接挑战"
    assert mod.chain_step_label(by_name["[星迹]节点旧"]) == "旧时代·直接挑战"
    assert mod.chain_step_label(by_name["[灵初]节点下线"]) == "已下线"
    assert mod.chain_step_label(by_name["[灵初]节点付费"]) == "付费/商城"
    assert mod.chain_step_label(by_name["[灵初]节点未知"]) == "获取方式待核对"
    assert mod.chain_step_label(by_name["[灵初]节点缺失"]) == "图鉴未找到"
    print("  ok  多步前置链支持 10 层展开、超限截断标记与旧时代/下线/付费/未归类/未找到状态")


def test_js_rank_matches_python_scoring_and_filters():
    candidates_mod = load_mod("aoqi_candidates_for_picker_test", "aoqi-challenge-candidates.py")
    owned_rows = [
        {"id": "1", "name": "甲", "role": "神攻", "attr": "神暗", "power": 30000},
        {"id": "2", "name": "乙", "role": "神盾", "attr": "神光", "power": 28000},
        {"id": "3", "name": "[星迹]旧丙", "era": "星迹", "role": "神攻", "attr": "神暗", "power": 32000},
    ]
    power_by_id = {"1": 31000, "2": 28000, "3": 32000}
    items = [
        {"id": "10", "name": "A", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 30000,
         "acquisitionType": "direct_challenge", "modeled": True, "localStage": False},
        {"id": "2", "name": "B", "era": "灵初", "attr": "神光", "role": "神盾", "power": 33000,
         "acquisitionType": "direct_challenge", "modeled": False, "localStage": False},
        {"id": "11", "name": "C", "era": "神运", "attr": "神暗", "role": "神攻", "power": 29000,
         "acquisitionType": "evolution_challenge", "modeled": False, "localStage": False,
         "prereqKnown": True, "prereqNames": ["[神运]前置丙"], "prereqRaces": [9001]},
        {"id": "12", "name": "D", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 30500,
         "acquisitionType": "direct_challenge", "modeled": False, "localStage": True},
        {"id": "13", "name": "E", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 29500,
         "acquisitionType": "event_evolution", "modeled": False, "localStage": True},
        {"id": "20", "name": "F", "era": "灵初", "attr": "神灵", "role": "辅助", "power": 33000,
         "acquisitionType": "evolution_challenge", "modeled": False, "localStage": False,
         "prereqKnown": True, "prereqNames": ["[灵初]前置形态"],
         "prereqChainTruncated": True,
         "prereqChain": [
             {"name": "[灵初]最早形态", "id": "91", "acquisitionType": "direct_challenge",
              "obtainStatus": "old_era"},
             {"name": "[灵初]前置形态", "id": "92", "acquisitionType": "evolution_challenge",
              "obtainStatus": "offline"},
         ]},
    ]
    node_script = (
        "const Rank = require(process.argv[1]);\n"
        "const fs = require('fs');\n"
        "const data = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        "const stats = Rank.buildOwnedStats(data.ownedRows, data.powerById, data.statsOptions || {});\n"
        "const ranked = Rank.rankCandidates(data.items, stats, data.options);\n"
        "console.log(JSON.stringify({ stats, ranked, labels: Rank.ACQUISITION_LABELS, next: "
        "data.items.map((x) => Rank.nextStep(x)), share: "
        "Rank.buildRecommendationText(ranked, data.shareOptions || {}), "
        "core: Rank.coreName('[灵初]无上今绝·无敌'), "
        "matchCore: Rank.matchesQuery({name: '[灵初]无上今绝·无敌'}, '无敌'), "
        "matchToken: Rank.matchesQuery({name: '[灵初]无上今绝·无敌'}, '无上 今绝'), "
        "stepLabel: Rank.chainStepLabel({obtainStatus: 'old_era', acquisitionType: 'direct_challenge'}), "
        "unknown: Rank.scoreCandidate({era: '灵初', power: 0, role: '未知', attr: '未知', entryType: 'activity'}, stats), "
        "preSummary: Rank.summarizePrereq(ranked), "
        "preFilterIds: Rank.PREREQ_FILTERS.reduce((o, f) => { o[f] = ranked.filter((c) => Rank.matchesPrereqFilter(c, f)).map((c) => c.id); return o; }, {}) }));\n"
    )
    rank_js = os.path.join(ROOT, "docs", "challenge-rank.js")

    def run_js(options, share_options=None, stats_options=None):
        payload = {"ownedRows": owned_rows, "powerById": power_by_id, "items": items,
                   "options": options, "shareOptions": share_options or {},
                   "statsOptions": stats_options or {}}
        proc = subprocess.run(["node", "-e", node_script, rank_js], input=json.dumps(payload),
                              capture_output=True, text=True, timeout=10)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    all_out = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None, "sortBy": "priority"})
    stats = all_out["stats"]
    assert stats["ownedCount"] == 3 and stats["matchedCount"] == 3 and stats["unmatchedCount"] == 0
    assert stats["scopedCount"] == 2 and stats["statsScope"] == "modern"
    assert stats["maxPower"] == 32000
    assert stats["roleCounts"] == {"神攻": 1, "神盾": 1}
    assert stats["attrCounts"] == {"神暗": 1, "神光": 1}
    assert all_out["labels"]["evolution_challenge"] == "挑战进化"
    assert all_out["core"] == "无敌" and all_out["matchCore"] and all_out["matchToken"]
    assert all_out["stepLabel"] == "旧时代·直接挑战"
    assert all_out["unknown"]["scores"]["roleGap"] == 30
    assert all_out["unknown"]["scores"]["attrGap"] == 30 and all_out["unknown"]["scores"]["power"] == 0
    assert "图鉴未收录职业" in all_out["unknown"]["reasons"]
    assert "图鉴未收录属性" in all_out["unknown"]["reasons"]
    assert "图鉴未收录战力" in all_out["unknown"]["reasons"]
    assert not any("补缺职业" in r or "补缺属性" in r for r in all_out["unknown"]["reasons"])
    pre_sum = all_out["preSummary"]
    assert pre_sum["known"] == 2 and pre_sum["missing"] == 2 and pre_sum["unknown"] == 1
    assert pre_sum["missingByStatus"]["old_era"] == 1 and pre_sum["missingByStatus"]["unknown"] == 1
    assert pre_sum["categories"]["blocked"] == 1 and pre_sum["categories"]["check"] == 2
    assert pre_sum["categories"]["none"] == 2 and pre_sum["chainTruncated"] == 1
    assert all_out["preFilterIds"]["all"] == [c["id"] for c in all_out["ranked"]]
    assert all_out["preFilterIds"]["blocked"] == ["20"]
    assert sorted(all_out["preFilterIds"]["check"]) == ["11", "13"]
    assert all_out["preFilterIds"]["met"] == [] and all_out["preFilterIds"]["actionable"] == []

    stats_all = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None},
                       stats_options={"statsScope": "all"})["stats"]
    assert stats_all["ownedCount"] == 3 and stats_all["matchedCount"] == 3 and stats_all["unmatchedCount"] == 0
    assert stats_all["scopedCount"] == 3 and stats_all["statsScope"] == "all"
    assert stats_all["maxPower"] == 32000
    assert stats_all["roleCounts"] == {"神攻": 2, "神盾": 1}
    assert stats_all["attrCounts"] == {"神暗": 2, "神光": 1}
    stats_total = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None},
                         stats_options={"statsScope": "modern", "totalOwned": 5,
                                        "unmatchedCount": 2, "totalMaxPower": 40000})["stats"]
    assert stats_total["ownedCount"] == 5 and stats_total["matchedCount"] == 3
    assert stats_total["unmatchedCount"] == 2 and stats_total["scopedCount"] == 2
    assert stats_total["maxPower"] == 40000
    assert stats_total["roleCounts"] == {"神攻": 1, "神盾": 1}

    py_stats = {
        "ownedCount": 3,
        "scopedCount": 2,
        "statsScope": "modern",
        "maxPower": 32000,
        "roleCounts": {"神攻": 1, "神盾": 1},
        "roleBestPower": {"神攻": 31000, "神盾": 28000},
        "attrCounts": {"神暗": 1, "神光": 1},
    }
    py_unknown = candidates_mod.score_candidate(
        {"era": "灵初", "power": 0, "role": "未知", "attr": "未知", "entryType": "activity"}, py_stats)
    assert py_unknown["scores"] == all_out["unknown"]["scores"]
    assert "图鉴未收录职业" in py_unknown["reasons"] and "图鉴未收录属性" in py_unknown["reasons"]
    assert "图鉴未收录战力" in py_unknown["reasons"]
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
    # 前置未知/未满足的候选（C、F）在 Python 侧同样降权，默认无拥有清单时排后
    expected.sort(key=lambda c: (1 if c["id"] in ("11", "20") else 0,
                                 -c["priorityScore"], -c["benefitScore"], -int(c["power"]), c["name"]))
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

    # 网页默认按收益分排序（前置已满足时不触发降权）；本地筛选分两档（仅本地可求解 / 已有本地模型）
    owned_prereqs = ["[灵初]前置形态", "[神运]前置丙"]
    by_benefit = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                         "ownedNames": owned_prereqs})
    benefits = [c["benefitScore"] for c in by_benefit["ranked"]]
    assert benefits == sorted(benefits, reverse=True)
    assert by_benefit["ranked"][0]["id"] == "20"
    assert sorted(by_benefit["preFilterIds"]["met"]) == ["11", "20"]
    assert by_benefit["preFilterIds"]["blocked"] == [] and by_benefit["preFilterIds"]["actionable"] == []
    by_priority = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                          "ownedNames": owned_prereqs, "sortBy": "priority"})
    priorities = [c["priorityScore"] for c in by_priority["ranked"]]
    assert priorities == sorted(priorities, reverse=True)
    assert [c["id"] for c in by_benefit["ranked"]] != [c["id"] for c in by_priority["ranked"]]
    local_only = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                         "localOnly": True, "ownedNames": owned_prereqs})
    assert {c["id"] for c in local_only["ranked"]} == {"10", "12", "13"}
    local_stage = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                          "localFilter": "stage", "ownedNames": owned_prereqs})
    assert {c["id"] for c in local_stage["ranked"]} == {"12", "13"}
    local_modeled = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                            "localFilter": "modeled", "ownedNames": owned_prereqs})
    assert {c["id"] for c in local_modeled["ranked"]} == {"10", "12", "13"}
    found = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                    "query": "a", "ownedNames": owned_prereqs})
    assert [c["id"] for c in found["ranked"]] == ["10"]

    # 进化前置未拥有时标注最早缺失形态并降权；名称或 raceId 任一匹配即满足前置
    missing_pre = run_js({"eras": ["灵初"], "excludeIds": ["2"], "types": None, "ownedNames": []})
    ids_missing = [c["id"] for c in missing_pre["ranked"]]
    assert ids_missing.index("20") > ids_missing.index("10")
    f_missing = next(c for c in missing_pre["ranked"] if c["id"] == "20")
    assert f_missing["prereq"]["known"] is True and f_missing["prereq"]["met"] is False
    assert f_missing["prereq"]["missing"] == ["[灵初]前置形态"]
    assert f_missing["prereq"]["firstMissing"]["name"] == "[灵初]最早形态"
    assert f_missing["prereq"]["firstMissing"]["obtainStatus"] == "old_era"
    assert [s["name"] for s in f_missing["prereq"]["chain"]] == ["[灵初]最早形态", "[灵初]前置形态"]
    assert [s["obtainStatus"] for s in f_missing["prereq"]["chain"]] == ["old_era", "offline"]
    assert all(not s["owned"] for s in f_missing["prereq"]["chain"])
    assert "先获取前置形态：[灵初]最早形态（旧时代·直接挑战）" in missing_pre["next"][5]
    assert "前置链已截断，更早形态待核对" in missing_pre["next"][5]
    has_pre = run_js({"eras": ["灵初"], "excludeIds": ["2"], "types": None,
                      "ownedNames": ["[灵初]前置形态(神平衡)", "[灵初]最早形态"]})
    assert has_pre["ranked"][0]["id"] == "20"
    assert has_pre["ranked"][0]["prereq"]["met"] is True
    assert has_pre["ranked"][0]["prereq"]["firstMissing"] is None
    partial_pre = run_js({"eras": ["灵初"], "excludeIds": ["2"], "types": None,
                          "ownedNames": ["[灵初]前置形态(神平衡)"]})
    f_partial = next(c for c in partial_pre["ranked"] if c["id"] == "20")
    assert f_partial["prereq"]["met"] is True and f_partial["prereq"]["firstMissing"] is None
    assert [s["owned"] for s in f_partial["prereq"]["chain"]] == [False, True]
    race_match = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                         "ownedNames": [], "ownedRaceIds": ["9001"]})
    c_race = next(c for c in race_match["ranked"] if c["id"] == "11")
    assert c_race["prereq"]["met"] is True and c_race["prereq"]["chain"][0]["owned"] is True

    share = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                    "ownedNames": owned_prereqs},
                   {"ownedCount": 2, "filterLabel": "挑战优先", "sortLabel": "按收益分", "limit": 2})
    share_text = share["share"]
    assert "已拥有 2 只" in share_text and "收益分" in share_text and "下一步：" in share_text
    assert "1. F" in share_text and "2. " in share_text
    share_scope = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": None,
                          "ownedNames": owned_prereqs},
                         {"ownedCount": 5, "matchedCount": 3, "unmatchedCount": 2, "scopedCount": 2,
                          "filterLabel": "挑战优先·仅本地可求解·搜索「F」",
                          "sortLabel": "按收益分", "statsScopeLabel": "全部拥有", "limit": 2})
    assert "已拥有 5 只，图鉴匹配 3 只，未匹配 2 条" in share_scope["share"]
    assert "统计口径：全部拥有，纳入统计 2 只" in share_scope["share"]
    assert "挑战优先·仅本地可求解·搜索「F」" in share_scope["share"]
    empty_share = run_js({"eras": ["灵初", "神运"], "excludeIds": ["2"], "types": ["direct_claim"]},
                         {"ownedCount": 2, "filterLabel": "直接领取"})
    assert "没有可推荐候选" in empty_share["share"]
    print("  ok  JS 评分与 Python 候选口径一致，默认收益排序/本地两档筛选/统计口径/搜索/前置链状态与降权/复制文案正确")


def test_site_static_constraints():
    html = open(os.path.join(ROOT, "docs", "owned.html"), encoding="utf-8").read()
    index_html = open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
    owned_js = open(os.path.join(ROOT, "docs", "owned.js"), encoding="utf-8").read()
    assert html.index("./challenge-rank.js") < html.index("./owned.js")
    for dom_id in ("ow-recommend", "ow-rec-filters", "ow-rec-sorts", "ow-rec-local-filter",
                   "ow-rec-stats-scope", "ow-rec-prereq-filter", "ow-rec-prereq-summary",
                   "ow-rec-copy-limit", "ow-rec-search", "ow-rec-search-hint", "ow-rec-copy",
                   "ow-rec-summary", "ow-rec-top", "ow-rec-list", "ow-rec-empty"):
        assert f'id="{dom_id}"' in html, dom_id
    assert 'id="ow-rec-local-only"' not in html
    for label in ("全部候选", "仅本地可求解", "已有本地模型", "仅灵初/神运", "全部拥有",
                  "全部前置", "前置已满足", "前置可补", "前置已断", "前置待核对",
                  "复制前 3 条", "复制前 5 条", "复制前 10 条", "复制当前全部",
                  'type="search"', "旧时代", "已下线", "付费/商城", "获取方式待核对", "图鉴未找到"):
        assert label in html, label
    assert "./owned.html#ow-recommend" in index_html
    assert "aoqi-challenge-pool/4" in owned_js
    assert "challengeLocalOnly" not in owned_js
    for token in ("challengeLocalFilter", "challengeStatsScope", "challengeSearch",
                  "challengePrereqFilter", "challengeVisibleLimit", "challengeCopyLimit",
                  "renderPrereqInfo", "./spirits.html#id=", "prereqNodes",
                  "chainStepLabel", "prereqChainTruncated", "matchedCount",
                  "matchesPrereqFilter", "summarizePrereq", "PREREQ_FILTER_LABELS",
                  "ow-rec-more-btn", "显示更多"):
        assert token in owned_js, token

    pool = json.load(open(os.path.join(ROOT, "docs", "data", "challenge-pool.json"), encoding="utf-8"))
    assert pool["schema"] == "aoqi-challenge-pool/4"
    assert pool["items"]
    prereq_nodes = pool.get("prereqNodes")
    assert isinstance(prereq_nodes, dict) and prereq_nodes
    required = {"id", "name", "era", "attr", "role", "power", "primaryObtain",
                "acquisitionType", "modeled", "localStage", "requiresLiveCheck"}
    optional = {"thumb", "prereqKnown", "prereqNames", "prereqRaces", "prereqChain",
                "prereqChainTruncated"}
    node_optional = {"name", "raceId", "id", "acquisitionType", "obtainStatus"}
    retired = {"obtain", "release", "acquisitionLabel", "isChallenge", "isDirectClaim",
               "needsEvolution", "canLocalConfirm"}
    acq_types = {"direct_challenge", "evolution_challenge", "event_evolution", "direct_claim"}
    status_types = {"old_era", "offline", "paid", "unknown", "missing"}
    evo_total = evo_known = evo_unknown = chain_multi = max_chain = ref_count = 0
    status_seen = set()
    for node in prereq_nodes.values():
        nkeys = set(node)
        assert "name" in nkeys and nkeys <= node_optional, (node, nkeys - node_optional)
        if node.get("id") is not None:
            assert isinstance(node["id"], str) and node["id"], node
        if node.get("acquisitionType") is not None:
            assert node["acquisitionType"] in acq_types, node
        if node.get("obtainStatus") is not None:
            assert node["obtainStatus"] in status_types, node
            status_seen.add(node["obtainStatus"])
    for item in pool["items"]:
        keys = set(item)
        assert required <= keys, (item.get("id"), required - keys)
        assert keys <= (required | optional), (item.get("id"), keys - required - optional)
        assert not (keys & retired), (item.get("id"), keys & retired)
        if item.get("thumb"):
            assert os.path.exists(os.path.join(ROOT, "docs", "data", item["thumb"])), item["thumb"]
        if item["acquisitionType"] in ("evolution_challenge", "event_evolution"):
            evo_total += 1
            assert isinstance(item.get("prereqKnown"), bool), item.get("id")
            if item["prereqKnown"]:
                evo_known += 1
                assert isinstance(item.get("prereqNames"), list), item.get("id")
                assert item["prereqNames"] or item.get("prereqRaces") or item.get("prereqChain"), item.get("id")
                if item.get("prereqRaces") is not None:
                    assert isinstance(item["prereqRaces"], list) and all(isinstance(x, int) for x in item["prereqRaces"])
                if item.get("prereqChain") is not None:
                    chain = item["prereqChain"]
                    assert isinstance(chain, list) and chain, item.get("id")
                    max_chain = max(max_chain, len(chain))
                    if len(chain) > 1:
                        chain_multi += 1
                    for ref in chain:
                        assert isinstance(ref, str) and ref in prereq_nodes, (item.get("id"), ref)
                        ref_count += 1
                if item.get("prereqChainTruncated") is not None:
                    assert item["prereqChainTruncated"] is True, item.get("id")
            else:
                evo_unknown += 1
                assert "prereqChain" not in item and "prereqRaces" not in item, item.get("id")
                assert item.get("prereqNames") == [], item.get("id")
    assert evo_total > 0 and evo_known > 0 and chain_multi > 0
    assert evo_total == evo_known + evo_unknown
    assert max_chain > 6, "候选池应包含超过旧 6 层上限的完整前置链"
    assert ref_count > len(prereq_nodes), "前置链节点应通过共享字典去重"
    assert {"old_era", "offline", "missing"} <= status_seen, status_seen
    print("  ok  页面静态约束：脚本顺序、推荐面板控件、共享前置节点字典 /4、超 6 层链、状态与缩略图路径")


def main():
    test_export_pool_filters_and_classifies()
    test_prereq_chain_depth_and_status()
    test_js_rank_matches_python_scoring_and_filters()
    test_site_static_constraints()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()