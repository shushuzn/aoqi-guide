#!/usr/bin/env python3
"""aoqi-challenge-candidates.py 只读候选筛选与收益排序回归测试。"""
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
    path = os.path.join(SCRIPTS, "aoqi-challenge-candidates.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_candidates_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def make_fixtures():
    td = tempfile.mkdtemp()
    state = {"pets": [
        {"raceId": 1001, "name": "[灵初]已拥有·甲", "power": 30000},
        {"raceId": 1999, "name": "无图鉴精灵", "power": 20000},
    ]}
    dictionary = [
        {"raceId": 1001, "name": "[灵初]已拥有·甲", "birth": "挑战甲获得", "send": "arrow_jia"},
        {"raceId": 1002, "name": "[灵初]高分·乙", "birth": "挑战乙获得", "send": "btnNewAct_yichallenge_showMainPanel"},
        {"raceId": 1003, "name": "[灵初]已建模·丙", "birth": "挑战丙获得", "send": "arrow_bingchallenge"},
        {"raceId": 1033, "name": "[灵初]同名异体·丙", "birth": "挑战丙获得", "send": "arrow_bing2"},
        {"raceId": 1004, "name": "[神运]旧时代·丁", "birth": "挑战丁获得", "send": "arrow_ding"},
        {"raceId": 1005, "name": "[灵初]过期·戊", "birth": "挑战活动已下线", "send": "arrow_wu"},
        {"raceId": 1006, "name": "[灵初]活动·己", "birth": "活动获得", "send": "btnNewAct_ji_showMainPanel"},
        {"raceId": 1007, "name": "[灵初]无入口·庚", "birth": "挑战庚获得", "send": ""},
        {"raceId": 1008, "name": "[灵初]直接领取·辛", "birth": "点亮文字得灵初辛", "send": "arrow_lingchuxin"},
        {"raceId": 1009, "name": "[灵初]活动进化·壬", "birth": "活动壬灵初进化获得", "send": "arrow_lingchuren"},
        {"raceId": 1010, "name": "[灵初]挑战进化·癸", "birth": "挑战癸灵初进化获得", "send": "arrow_lingchuigui"},
        {"raceId": 1002, "name": "[灵初]高分·乙", "birth": "挑战乙获得", "send": "btnNewAct_yichallenge_showMainPanel"},
    ]
    docs_dir = os.path.join(td, "spirits")
    write(os.path.join(docs_dir, "1.json"), {"items": [
        {"id": 1, "name": "[灵初]已拥有·甲", "era": "灵初", "role": "神盾", "attr": "神灵", "power": 30000,
         "obtain": ["挑战甲获得"]},
        {"id": 2, "name": "[灵初]高分·乙", "era": "灵初", "role": "神盾", "attr": "神暗", "power": 32000,
         "obtain": ["挑战乙获得"]},
        {"id": 3, "name": "[灵初]已建模·丙", "era": "灵初", "role": "元素", "attr": "灵初", "power": 25000,
         "obtain": ["挑战丙获得"]},
        {"id": 33, "name": "[灵初]同名异体·丙", "era": "灵初", "role": "元素", "attr": "灵初", "power": 26000,
         "obtain": ["挑战丙获得"]},
        {"id": 38, "name": "[灵初]直接领取·辛", "era": "灵初", "role": "元素师", "attr": "神光", "power": 24000,
         "obtain": ["点亮文字得灵初辛"]},
        {"id": 39, "name": "[灵初]活动进化·壬", "era": "灵初", "role": "元素师", "attr": "神光", "power": 24000,
         "obtain": ["活动壬灵初进化获得"]},
        {"id": 40, "name": "[灵初]挑战进化·癸", "era": "灵初", "role": "元素师", "attr": "神光", "power": 24000,
         "obtain": ["挑战癸灵初进化获得"]},
        {"id": 4, "name": "[神运]旧时代·丁", "era": "神运", "role": "神盾", "attr": "神暗", "power": 40000,
         "obtain": ["挑战丁获得"]},
        {"id": 6, "name": "[星迹]旧时代·己", "era": "星迹", "role": "神攻", "attr": "神暗", "power": 45000,
         "obtain": ["挑战己获得"]},
    ]})
    modeled_file = os.path.join(td, "modeled.json")
    write(modeled_file, {"schema": "x", "ids": ["2", "3"]})
    stages_dir = os.path.join(td, "stages")
    write(os.path.join(stages_dir, "stage1.json"), {
        "id": "stage1", "title": "测试关卡", "target_name": "丙", "target_sids": ["3"], "target_race_ids": [1003],
    })
    return td, state, dictionary, docs_dir, modeled_file, stages_dir


def test_filters_and_ranks():
    mod = load_mod()
    td, state, dictionary, docs_dir, modeled_file, stages_dir = make_fixtures()
    docs = mod.load_docs_details(docs_dir)
    cands, summary = mod.build_candidates(
        state, dictionary, docs, mod.load_modeled_ids(modeled_file),
        mod.load_stage_targets(stages_dir), eras=("灵初", "神运"),
    )
    names = [c["name"] for c in cands]
    assert "[灵初]已拥有·甲" not in names  # 已拥有
    assert "[神运]旧时代·丁" in names
    assert "[灵初]过期·戊" not in names  # 已下线
    assert "[灵初]活动·己" not in names  # 无法归入四类获取方式
    assert "[灵初]无入口·庚" not in names  # 无入口
    assert "[灵初]直接领取·辛" in names and "[灵初]活动进化·壬" in names and "[灵初]挑战进化·癸" in names
    assert names.count("[灵初]高分·乙") == 1  # 字典重复只保留一个
    assert summary["excluded"]["alreadyOwned"] == 1
    assert summary["excluded"]["offline"] == 1
    assert summary["excluded"]["notObtainable"] == 1
    assert summary["excluded"]["noEntry"] == 1
    assert summary["excluded"]["duplicate"] == 1
    assert summary["acquisitionSummary"]["direct_claim"] == 1
    assert summary["acquisitionSummary"]["event_evolution"] == 1
    assert summary["acquisitionSummary"]["evolution_challenge"] == 1

    # 默认只筛最新两个时代时，旧时代不进入候选
    only_modern, modern_summary = mod.build_candidates(
        state, dictionary, docs, mod.load_modeled_ids(modeled_file),
        mod.load_stage_targets(stages_dir), eras=("灵初",),
    )
    assert "[神运]旧时代·丁" not in [c["name"] for c in only_modern]
    assert modern_summary["excluded"]["oldEra"] == 1

    top = cands[0]
    assert top["name"] == "[灵初]已建模·丙"
    assert top["canLocalConfirm"] is True and top["stages"] == ["stage1"]
    assert top["nextAction"] == "solve_confirm" and "本地求解" in top["nextActionHint"]
    assert 0 <= top["benefitScore"] <= 100 and 0 <= top["readinessScore"] <= 100
    same_core = next(c for c in cands if c["name"] == "[灵初]同名异体·丙")
    assert same_core["stages"] == [] and same_core["canLocalConfirm"] is False  # 关卡声明 sid 时不按核心名误匹配
    claim = next(c for c in cands if c["name"] == "[灵初]直接领取·辛")
    assert claim["acquisitionType"] == "direct_claim" and claim["isDirectClaim"] is True
    assert claim["isChallenge"] is False and claim["needsEvolution"] is False
    assert claim["nextAction"] == "claim_check" and "aoqi-claim-check.py" in claim["nextActionHint"]
    event_evo = next(c for c in cands if c["name"] == "[灵初]活动进化·壬")
    assert event_evo["acquisitionType"] == "event_evolution" and event_evo["needsEvolution"] is True
    challenge_evo = next(c for c in cands if c["name"] == "[灵初]挑战进化·癸")
    assert challenge_evo["acquisitionType"] == "evolution_challenge" and challenge_evo["needsEvolution"] is True
    assert challenge_evo["isChallenge"] is True
    yi = next(c for c in cands if c["name"] == "[灵初]高分·乙")
    assert yi["entryType"] == "activity" and yi["entryActivity"] == "yichallenge"
    assert yi["entryAction"] == "showMainPanel"
    assert yi["requiresLiveCheck"] is True and yi["canLocalConfirm"] is False
    assert top["priorityScore"] >= yi["priorityScore"] > 0
    mod_cls = mod.classify_acquisition
    assert mod_cls("灵初卡拉全民得") == "direct_claim"
    assert mod_cls("点亮文字得灵初尤列尔") == "direct_claim"
    assert mod_cls("活动壬灵初进化获得") == "event_evolution"
    assert mod_cls("挑战癸灵初进化获得") == "evolution_challenge"
    assert mod_cls("挑战甲获得") == "direct_challenge"
    assert mod_cls("充值VIP赠送或26年费免费领取") == "other"  # 付费/年费赠送不算直接领取
    assert mod_cls("路因加德圣品皮肤获得赠送") == "other"  # 皮肤不算精灵直接领取
    print("  ok  只读筛选排除已拥有/过期/非挑战/无入口，并综合收益与可执行性排序")


def test_outside_repo_and_cli():
    mod = load_mod()
    td, state, dictionary, docs_dir, modeled_file, stages_dir = make_fixtures()
    state_path = os.path.join(td, "state.json")
    dict_path = os.path.join(td, "dict.json")
    out_path = os.path.join(td, "candidates.json")
    write(state_path, state)
    write(dict_path, dictionary)
    try:
        mod.assert_outside_repo(os.path.join(ROOT, "candidates.json"))
    except ValueError:
        pass
    else:
        raise AssertionError("仓库内输出应拒绝")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_path,
            "--eras", "灵初", "--top", "3",
        ])
    assert rc == 0 and os.path.exists(out_path)
    result = json.load(open(out_path, encoding="utf-8"))
    assert result["schema"] == "aoqi-challenge-candidates/2"
    assert result["top"][0]["name"] == "[灵初]已建模·丙"
    assert result["candidateCount"] == len(result["candidates"])
    assert result["inputs"]["sortBy"] == "priority"
    assert result["recommendation"]["name"] == result["top"][0]["name"]
    assert result["recommendation"]["nextAction"] == result["top"][0]["nextAction"]
    assert "下一步：" in buf.getvalue()
    assert "仅本地只读评估" in buf.getvalue()
    # 只看直接领取类时只返回 direct_claim
    out_claims = os.path.join(td, "claims.json")
    with contextlib.redirect_stdout(io.StringIO()):
        rc2 = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_claims,
            "--eras", "灵初", "--claims-only",
        ])
    assert rc2 == 0
    claims = json.load(open(out_claims, encoding="utf-8"))
    assert [c["name"] for c in claims["candidates"]] == ["[灵初]直接领取·辛"]
    assert claims["acquisitionSummary"]["direct_claim"] == 1
    assert claims["recommendation"]["nextAction"] == "claim_check"
    # 只看挑战类排除直接领取；按收益分排序时分数单调递减
    out_ch = os.path.join(td, "challenges.json")
    with contextlib.redirect_stdout(io.StringIO()):
        rc3 = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_ch,
            "--eras", "灵初", "--challenges-only", "--sort", "benefit",
        ])
    assert rc3 == 0
    ch = json.load(open(out_ch, encoding="utf-8"))
    assert ch["inputs"]["sortBy"] == "benefit"
    assert "[灵初]直接领取·辛" not in [c["name"] for c in ch["candidates"]]
    assert all(c["acquisitionType"] in ("direct_challenge", "evolution_challenge") for c in ch["candidates"])
    benefits = [c["benefitScore"] for c in ch["candidates"]]
    assert benefits == sorted(benefits, reverse=True)
    assert ch["recommendation"]["name"] == ch["candidates"][0]["name"]
    # 互斥筛选参数应拒绝
    with contextlib.redirect_stderr(io.StringIO()):
        rc4 = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_ch,
            "--challenges-only", "--claims-only",
        ])
    assert rc4 == 1
    print("  ok  CLI 输出仓库外 JSON、--challenges-only/--sort 与 nextAction/recommendation")


def test_prereq_and_stats_scope():
    mod = load_mod()
    td, state, dictionary, docs_dir, modeled_file, stages_dir = make_fixtures()
    docs = mod.load_docs_details(docs_dir)
    modeled = mod.load_modeled_ids(modeled_file)
    stages = mod.load_stage_targets(stages_dir)
    evo_index = {
        mod.normalize_name("[灵初]活动进化·壬"): {
            "name": "[灵初]活动进化·壬",
            "requiredNames": ["[灵初]不存在的前置名"],
            "requiredRaces": [1001],  # 账号拥有 raceId 1001，名称不匹配也应满足
        },
        mod.normalize_name("[灵初]挑战进化·癸"): {
            "name": "[灵初]挑战进化·癸",
            "requiredNames": ["[灵初]前置·子"],
            "requiredRaces": [9999],
        },
    }
    cands, summary = mod.build_candidates(
        state, dictionary, docs, modeled, stages, eras=("灵初",),
        evo_index=evo_index,
    )
    event_evo = next(c for c in cands if c["name"] == "[灵初]活动进化·壬")
    assert event_evo["prereqKnown"] is True and event_evo["prereqMet"] is True
    assert event_evo["prereqRaces"] == [1001] and event_evo["prereqMissing"] == []
    assert event_evo["firstMissing"] is None and event_evo["chainTruncated"] is False
    assert len(event_evo["prereqChain"]) == 1
    assert event_evo["prereqChain"][0]["name"] == "[灵初]不存在的前置名"
    assert event_evo["prereqChain"][0]["raceId"] == 1001 and event_evo["prereqChain"][0]["owned"] is True
    assert event_evo["nextAction"] != "get_prerequisite"
    assert "前置形态已拥有" in event_evo["nextActionHint"]
    challenge_evo = next(c for c in cands if c["name"] == "[灵初]挑战进化·癸")
    assert challenge_evo["prereqKnown"] is True and challenge_evo["prereqMet"] is False
    assert challenge_evo["prereqMissing"] == ["[灵初]前置·子"]
    assert challenge_evo["chainTruncated"] is False
    assert len(challenge_evo["prereqChain"]) == 1
    missing_node = challenge_evo["prereqChain"][0]
    assert missing_node["name"] == "[灵初]前置·子" and missing_node["owned"] is False
    assert missing_node["obtainStatus"] == "missing"
    assert challenge_evo["firstMissing"]["name"] == "[灵初]前置·子"
    assert challenge_evo["firstMissing"]["owned"] is False
    assert challenge_evo["nextAction"] == "get_prerequisite"
    assert "先获取前置形态：[灵初]前置·子（图鉴未找到）" in challenge_evo["nextActionHint"]
    assert any("前置形态未拥有" in reason for reason in challenge_evo["reasons"])
    assert any("最早缺失形态：[灵初]前置·子" in reason for reason in challenge_evo["reasons"])
    assert summary["prereqSummary"] == {
        "known": 2, "met": 1, "missing": 1, "unknown": 0, "chainTruncated": 0,
        "missingByStatus": {"available": 0, "old_era": 0, "offline": 0, "paid": 0, "unknown": 0, "missing": 1},
        "categories": {"met": 1, "actionable": 0, "blocked": 1, "check": 0, "none": 4},
    }
    direct = next(c for c in cands if c["name"] == "[灵初]已建模·丙")
    assert direct["prereqChain"] == [] and direct["firstMissing"] is None and direct["chainTruncated"] is False

    # 名称去末尾形态括号后匹配；raceId 单独命中也可满足
    owned_names_norm = {"[灵初]已拥有·甲"}
    owned_race_ids = {"1001"}
    by_name = mod.evaluate_prereq(
        "[测试]目标", {mod.normalize_name("[测试]目标"): {
            "requiredNames": ["[灵初]已拥有·甲(神盾)"], "requiredRaces": []}},
        owned_names_norm, set(),
    )
    assert by_name["prereqKnown"] is True and by_name["prereqMet"] is True
    by_race = mod.evaluate_prereq(
        "[测试]目标", {mod.normalize_name("[测试]目标"): {
            "requiredNames": ["[不存在]前置"], "requiredRaces": [1001]}},
        set(), owned_race_ids,
    )
    assert by_race["prereqMet"] is True
    unknown = mod.evaluate_prereq("[测试]目标", {}, owned_names_norm, owned_race_ids)
    assert unknown["prereqKnown"] is False and unknown["prereqMet"] is None

    # 前置未满足的候选在排序中降权，即使综合分更高也排在已满足之后
    missing = {"name": "缺前置", "priorityScore": 90, "benefitScore": 90, "power": 100,
               "prereqKnown": True, "prereqMet": False}
    ready = {"name": "可确认", "priorityScore": 20, "benefitScore": 20, "power": 100}
    ordered = mod.sort_candidates([dict(missing), dict(ready)], "priority")
    assert [c["name"] for c in ordered] == ["可确认", "缺前置"]
    assert mod.sort_candidates([dict(missing), dict(ready)], "benefit")[0]["name"] == "可确认"

    # 缺官方进化配置时标为待核对，不猜测前置
    no_cfg_cands, no_cfg_summary = mod.build_candidates(
        state, dictionary, docs, modeled, stages, eras=("灵初",), evo_index={},
    )
    no_cfg_evo = next(c for c in no_cfg_cands if c["name"] == "[灵初]挑战进化·癸")
    assert no_cfg_evo["prereqKnown"] is False and no_cfg_evo["prereqMet"] is None
    assert no_cfg_evo["prereqChain"] == [] and no_cfg_evo["firstMissing"] is None and no_cfg_evo["chainTruncated"] is False
    assert no_cfg_evo["nextAction"] != "get_prerequisite"
    assert "前置形态待核对" in no_cfg_evo["nextActionHint"]
    assert no_cfg_summary["prereqSummary"]["unknown"] == 2
    assert no_cfg_summary["prereqSummary"]["categories"]["check"] == 2
    assert mod.prereq_category(event_evo) == "met"
    assert mod.prereq_category(challenge_evo) == "blocked"
    assert mod.prereq_category(direct) == "none"

    # 职业/属性缺口默认只统计灵初/神运；all 统计全部拥有，但战力基准始终取全部拥有最高战力
    state_with_old = {"pets": state["pets"] + [
        {"raceId": 1099, "name": "[星迹]旧时代·己", "power": 50000},
    ]}
    modern_cands, modern_summary = mod.build_candidates(
        state_with_old, dictionary, docs, modeled, stages, eras=("灵初", "神运"),
        stats_scope="modern",
    )
    all_cands, all_summary = mod.build_candidates(
        state_with_old, dictionary, docs, modeled, stages, eras=("灵初", "神运"),
        stats_scope="all",
    )
    m_stats = modern_summary["ownedSummary"]
    a_stats = all_summary["ownedSummary"]
    assert m_stats["ownedCount"] == 3 and m_stats["matchedCount"] == 2 and m_stats["unmatchedCount"] == 1
    assert m_stats["scopedCount"] == 1 and m_stats["statsScope"] == "modern"
    assert m_stats["maxPower"] == 50000
    assert m_stats["roleCounts"] == {"神盾": 1}
    assert m_stats["attrCounts"] == {"神灵": 1}
    assert a_stats["ownedCount"] == 3 and a_stats["matchedCount"] == 2 and a_stats["unmatchedCount"] == 1
    assert a_stats["scopedCount"] == 2 and a_stats["statsScope"] == "all"
    assert a_stats["maxPower"] == 50000
    assert a_stats["roleCounts"] == {"神盾": 1, "神攻": 1}
    assert a_stats["attrCounts"] == {"神灵": 1, "神暗": 1}

    # CLI：--evo-config-file / --stats-scope 透传到输出，前置缺失给出 get_prerequisite
    state_path = os.path.join(td, "state.json")
    dict_path = os.path.join(td, "dict.json")
    evo_path = os.path.join(td, "pet-evo-config.json")
    out_path = os.path.join(td, "out", "candidates-prereq.json")
    write(state_path, state)
    write(dict_path, dictionary)
    write(evo_path, {"schema": "aoqi-pet-evo-config/1", "entries": {
        "1009": {"raceId": 1009, "name": "[灵初]活动进化·壬",
                 "requiredNames": ["[不存在]前置名"], "requiredRaces": [1001]},
        "1010": {"raceId": 1010, "name": "[灵初]挑战进化·癸",
                 "requiredNames": ["[灵初]前置·子"], "requiredRaces": [9999]},
    }})
    with contextlib.redirect_stdout(io.StringIO()):
        rc = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_path,
            "--eras", "灵初", "--evo-config-file", evo_path, "--stats-scope", "all",
        ])
    assert rc == 0
    result = json.load(open(out_path, encoding="utf-8"))
    assert result["inputs"]["evoConfigFile"] == os.path.abspath(evo_path)
    assert result["inputs"]["statsScope"] == "all"
    assert result["ownedSummary"]["statsScope"] == "all"
    assert result["ownedSummary"]["ownedCount"] == 2
    assert result["ownedSummary"]["matchedCount"] == 1 and result["ownedSummary"]["unmatchedCount"] == 1
    assert result["prereqSummary"] == {
        "known": 2, "met": 1, "missing": 1, "unknown": 0, "chainTruncated": 0,
        "missingByStatus": {"available": 0, "old_era": 0, "offline": 0, "paid": 0, "unknown": 0, "missing": 1},
        "categories": {"met": 1, "actionable": 0, "blocked": 1, "check": 0, "none": 4},
    }
    cli_missing = next(c for c in result["candidates"] if c["name"] == "[灵初]挑战进化·癸")
    assert cli_missing["nextAction"] == "get_prerequisite"
    assert cli_missing["prereqMet"] is False
    assert cli_missing["prereqChain"][0]["name"] == "[灵初]前置·子"
    assert cli_missing["firstMissing"]["name"] == "[灵初]前置·子"
    assert cli_missing["chainTruncated"] is False
    assert result["recommendation"]["firstMissing"] is None or isinstance(result["recommendation"]["firstMissing"], dict)
    assert "chainTruncated" in result["recommendation"]
    assert result["inputs"]["prereqFilter"] == "all" and result["inputs"]["prereqFilterLabel"] == "全部前置"

    # --prereq-filter：前置已满足 / 前置已断只保留对应分类并重算汇总
    out_met = os.path.join(td, "out", "candidates-met.json")
    with contextlib.redirect_stdout(io.StringIO()):
        rc_met = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_met,
            "--eras", "灵初", "--evo-config-file", evo_path, "--prereq-filter", "met",
        ])
    assert rc_met == 0
    met_result = json.load(open(out_met, encoding="utf-8"))
    assert [c["name"] for c in met_result["candidates"]] == ["[灵初]活动进化·壬"]
    assert met_result["inputs"]["prereqFilter"] == "met" and met_result["inputs"]["prereqFilterLabel"] == "前置已满足"
    assert met_result["prereqSummary"]["categories"] == {"met": 1, "actionable": 0, "blocked": 0, "check": 0, "none": 0}
    out_blocked = os.path.join(td, "out", "candidates-blocked.json")
    with contextlib.redirect_stdout(io.StringIO()):
        rc_blocked = mod.main([
            "--state", state_path, "--dict-file", dict_path, "--docs-dir", docs_dir,
            "--modeled-file", modeled_file, "--stages-dir", stages_dir, "--out", out_blocked,
            "--eras", "灵初", "--evo-config-file", evo_path, "--prereq-filter", "blocked",
        ])
    assert rc_blocked == 0
    blocked_result = json.load(open(out_blocked, encoding="utf-8"))
    assert [c["name"] for c in blocked_result["candidates"]] == ["[灵初]挑战进化·癸"]
    assert blocked_result["prereqSummary"]["missingByStatus"]["missing"] == 1
    assert blocked_result["prereqSummary"]["categories"]["blocked"] == 1
    print("  ok  进化前置名称+raceId 双匹配、多步链/最早缺失/状态、缺失降权/get_prerequisite、前置筛选汇总与 statsScope 口径")


def test_catalog_forms_and_unknown_fields():
    mod = load_mod()
    td = tempfile.mkdtemp()
    state = {"pets": [
        {"raceId": 9001, "name": "[灵初]已拥有形态·丙（神光）", "power": 30000},
    ]}
    dictionary = [
        {"raceId": 8001, "name": "[灵初]已拥有形态·丙", "birth": "挑战丙获得", "send": "arrow_ownform"},
        {"raceId": 8002, "name": "[灵初]多形态·壬", "birth": "挑战壬获得", "send": "arrow_duo"},
        {"raceId": 8003, "name": "[灵初]旧名形态·癸", "birth": "挑战癸获得", "send": "arrow_old"},
        {"raceId": 8004, "name": "[灵初]旧名形态·癸（旧）", "birth": "挑战癸获得", "send": "arrow_old2"},
        {"raceId": 8006, "name": "[灵初]涤穹·龙尊", "birth": "挑战龙尊获得", "send": "arrow_typo2"},
        {"raceId": 8007, "name": "[灵初]无档形态·丑", "birth": "挑战丑获得", "send": "arrow_missing"},
        {"raceId": 8008, "name": "[灵初]空档形态·寅", "birth": "挑战寅获得", "send": "arrow_empty"},
        {"raceId": 8009, "name": "[灵初]缺字段·卯", "birth": "挑战卯获得", "send": "arrow_unknown"},
    ]
    docs_dir = os.path.join(td, "spirits")
    write(os.path.join(docs_dir, "1.json"), {"items": [
        {"id": 61, "name": "[灵初]已拥有形态·丙（神光）", "era": "灵初", "role": "神盾", "attr": "神灵",
         "power": 32000, "obtain": ["挑战丙获得"]},
        {"id": 62, "name": "[灵初]已拥有形态·丙（神暗）", "era": "灵初", "role": "神攻", "attr": "神暗",
         "power": 31000, "obtain": ["挑战丙获得"]},
        {"id": 70, "name": "[灵初]多形态·壬（神光）", "era": "灵初", "role": "神盾", "attr": "神光",
         "power": 30000, "obtain": ["挑战壬获得"], "thumb": "thumbs/70.webp"},
        {"id": 71, "name": "[灵初]多形态·壬（神暗）", "era": "灵初", "role": "神攻", "attr": "神暗",
         "power": 30000, "obtain": ["挑战壬获得"], "thumb": "thumbs/71.webp"},
        {"id": 80, "name": "[灵初]旧名形态·癸", "era": "灵初", "role": "神速度", "attr": "神灵",
         "power": 29000, "obtain": ["挑战癸获得"]},
        {"id": 95, "name": "[灵初]净穹·龙尊", "era": "灵初", "role": "神攻", "attr": "神光",
         "power": 30900, "obtain": ["挑战龙尊获得"], "thumb": "thumbs/95.webp"},
        {"id": 96, "name": "[灵初]空档形态·寅", "era": "灵初", "role": "神盾", "attr": "神暗",
         "power": 28000, "obtain": None},
        {"id": 97, "name": "[灵初]缺字段·卯", "era": "灵初", "role": "", "attr": "", "power": 0,
         "obtain": ["挑战卯获得"]},
    ]})
    modeled = os.path.join(td, "modeled.json")
    write(modeled, {"ids": []})
    stages = os.path.join(td, "stages")
    os.makedirs(stages, exist_ok=True)
    docs = mod.load_docs_details(docs_dir)
    cands, summary = mod.build_candidates(
        state, dictionary, docs, set(), mod.load_stage_targets(stages), eras=("灵初",),
    )
    by_id = {c["id"]: c for c in cands}
    assert sorted(by_id) == ["62", "70", "71", "80", "95", "97"], sorted(by_id)
    assert by_id["62"]["name"] == "[灵初]已拥有形态·丙（神暗）"
    assert by_id["70"]["name"] == "[灵初]多形态·壬（神光）" and by_id["70"]["thumb"] == "thumbs/70.webp"
    assert by_id["71"]["name"] == "[灵初]多形态·壬（神暗）"
    assert sum(1 for c in cands if c["id"] in ("70", "71")) == 2
    assert by_id["80"]["name"] == "[灵初]旧名形态·癸"
    assert by_id["95"]["name"] == "[灵初]净穹·龙尊" and by_id["95"]["dictName"] == "[灵初]涤穹·龙尊"
    unknown = by_id["97"]
    assert unknown["role"] == "未知" and unknown["attr"] == "未知" and unknown["power"] == 0
    assert "图鉴未收录职业" in unknown["reasons"] and "图鉴未收录属性" in unknown["reasons"]
    assert "图鉴未收录战力" in unknown["reasons"]
    assert not any("补缺职业" in r or "补缺属性" in r for r in unknown["reasons"])
    assert unknown["scores"]["roleGap"] == 30 and unknown["scores"]["attrGap"] == 30 and unknown["scores"]["power"] == 0
    assert summary["excluded"]["alreadyOwned"] == 1
    assert summary["excluded"]["duplicate"] == 1
    assert summary["excluded"]["notInPublicCatalog"] == 1
    assert summary["excluded"]["publicCatalogUnavailable"] == 1
    assert summary["acquisitionSummary"]["direct_challenge"] == len(cands)
    assert all(c["id"] for c in cands)
    print("  ok  图鉴多形态拆分、旧后缀/错字归并、图鉴 id 去重与已拥有排除、缺字段理由修正")


def test_bridge_merge_and_next_action():
    mod = load_mod()
    td, state, dictionary, docs_dir, modeled_file, stages_dir = make_fixtures()
    docs = mod.load_docs_details(docs_dir)
    bridge_path = os.path.join(td, "bridge.json")
    write(bridge_path, {
        "schema": "aoqi-challenge-bridge/1",
        "stageId": "stage1",
        "confirmStatus": "no_solution_found",
        "solveVerdict": "no_solution_found",
        "lineupPets": [{"petId": 1, "name": "[灵初]已建模·丙"}],
        "bottlenecks": [{"petId": 1, "name": "[灵初]已建模·丙", "severity": 0}],
        "recommendedActions": [{
            "petId": 1, "name": "[灵初]已建模·丙", "op": "talent",
            "command": "python3 scripts/aoqi-cultivate.py --pet 1 --op talent",
            "priorityScore": 10, "resourceWeight": 0.5, "expectedPowerGain": 20,
        }],
        "nextCommand": {"type": "cultivate", "command": "python3 scripts/aoqi-cultivate.py --pet 1 --op talent",
                        "hint": "先培养瓶颈精灵"},
        "readOnly": True,
    })
    bridge_index = mod.load_bridge_index(bridge_path)
    assert "stage1" in bridge_index and bridge_index["stage1"]["topAction"]["op"] == "talent"
    assert bridge_index["stage1"]["topAction"]["resourceWeight"] == 0.5
    cands, summary = mod.build_candidates(
        state, dictionary, docs, mod.load_modeled_ids(modeled_file),
        mod.load_stage_targets(stages_dir), eras=("灵初", "神运"),
        bridge_index=bridge_index,
    )
    c = next(x for x in cands if x["name"] == "[灵初]已建模·丙")
    assert c["cultivationBridge"]["confirmStatus"] == "no_solution_found"
    assert c["nextAction"] == "cultivate_for_stage"
    assert "aoqi-cultivate.py --pet 1 --op talent" in c["nextActionHint"]
    assert summary["bridgeAppliedCount"] == 1
    unchanged = next(x for x in cands if x["name"] == "[灵初]高分·乙")
    assert "cultivationBridge" not in unchanged and unchanged["nextAction"] == "add_stage_model"

    write(bridge_path, {
        "schema": "aoqi-challenge-bridge/1", "stageId": "stage1",
        "confirmStatus": "confirmed", "readOnly": True,
        "lineupPets": [], "bottlenecks": [], "recommendedActions": [],
        "nextCommand": {"type": "challenge", "command": None, "hint": "本地确认已通过"},
    })
    cands2, _ = mod.build_candidates(
        state, dictionary, docs, mod.load_modeled_ids(modeled_file),
        mod.load_stage_targets(stages_dir), eras=("灵初", "神运"),
        bridge_index=mod.load_bridge_index(bridge_path),
    )
    c2 = next(x for x in cands2 if x["name"] == "[灵初]已建模·丙")
    assert c2["nextAction"] == "ready_to_challenge"
    assert "本地确认已通过" in c2["nextActionHint"]
    print("  ok  桥接合并：候选附 cultivationBridge，未确认细化为 cultivate_for_stage，confirmed 才提示可挑战")




def test_bridge_index_strict_fields():
    mod = load_mod()
    td = tempfile.mkdtemp()
    path = os.path.join(td, "bridge.json")
    base = {
        "schema": "aoqi-challenge-bridge/1", "stageId": "stage1",
        "lineupPets": [], "bottlenecks": [], "recommendedActions": [],
        "nextCommand": {"type": "challenge", "command": None, "hint": "ok"},
    }
    write(path, {"bridges": [base]})
    assert "stage1" in mod.load_bridge_index(path)

    def expect_error(payload, needle):
        write(path, payload)
        try:
            mod.load_bridge_index(path)
            raise AssertionError(f"应拒绝畸形桥接文件：{payload}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))

    bad = dict(base)
    bad.pop("stageId")
    expect_error({"bridges": [bad]}, "缺少 stageId")
    expect_error({"bridges": [base, dict(base)]}, "stageId 重复")
    for field, needle in (("recommendedActions", "必须是列表"), ("bottlenecks", "必须是列表"),
                          ("lineupPets", "必须是列表")):
        expect_error({"bridges": [dict(base, **{field: "bad"})]}, needle)
        expect_error({"bridges": [dict(base, **{field: ["bad"]})]}, "非对象")
    for field in ("target", "stage", "nextCommand"):
        expect_error({"bridges": [dict(base, **{field: "bad"})]}, "必须是对象")
    print("  ok  桥接索引拒绝缺 stageId、重复 stageId 与畸形容器字段/条目")


def test_reference_loaders_strict():
    mod = load_mod()
    td = tempfile.mkdtemp()

    def docs_case(name, raw):
        d = os.path.join(td, name)
        os.makedirs(d)
        with open(os.path.join(d, "x.json"), "w", encoding="utf-8") as fh:
            fh.write(raw)
        return d

    def expect_error(fn, needle):
        try:
            fn()
            raise AssertionError("应拒绝损坏的参考数据")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))

    expect_error(lambda: mod.load_docs_details(docs_case("docs_bad", "{bad")), "读取失败")
    expect_error(lambda: mod.load_docs_details(docs_case("docs_type", '{"items": "bad"}')), "数组或含 items")
    expect_error(lambda: mod.load_docs_details(docs_case("docs_item", '{"items": ["bad"]}')), "非对象")
    assert mod.load_docs_details(os.path.join(td, "missing-docs")) == {}

    modeled = os.path.join(td, "modeled.json")
    write(modeled, {"ids": "bad"})
    expect_error(lambda: mod.load_modeled_ids(modeled), "ids 列表")
    write(modeled, {"ids": ["1", {"bad": True}]})
    expect_error(lambda: mod.load_modeled_ids(modeled), "非字符串/整数")
    assert mod.load_modeled_ids(os.path.join(td, "missing-modeled.json")) == set()

    stages_bad = os.path.join(td, "stages_bad")
    os.makedirs(stages_bad)
    with open(os.path.join(stages_bad, "x.json"), "w", encoding="utf-8") as fh:
        fh.write("{bad")
    expect_error(lambda: mod.load_stage_targets(stages_bad), "关卡文件读取失败")
    stages = os.path.join(td, "stages")
    os.makedirs(stages)
    write(os.path.join(stages, "a.json"), [])
    expect_error(lambda: mod.load_stage_targets(stages), "根节点必须是对象")
    write(os.path.join(stages, "a.json"), {"target_sids": "bad"})
    expect_error(lambda: mod.load_stage_targets(stages), "target_sids 必须是列表")
    write(os.path.join(stages, "a.json"), {"target_sids": [{}]})
    expect_error(lambda: mod.load_stage_targets(stages), "非法条目")
    assert mod.load_stage_targets(os.path.join(td, "missing-stages")) == {"names": {}, "sids": {}, "raceIds": {}}
    print("  ok  本地图鉴/建模/关卡数据加载对损坏内容带路径报错")




def test_candidate_config_loaders_strict():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        index_path = os.path.join(td, "spirits-index.json")
        assert mod.load_spirits_index(os.path.join(td, "missing-index.json")) is None
        with open(index_path, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        try:
            mod.load_spirits_index(index_path)
            raise AssertionError("损坏公开索引应报错")
        except ValueError as exc:
            assert "公开图鉴索引读取失败" in str(exc) and index_path in str(exc)
        for raw, needle in (({"rows": "bad"}, "rows 列表"), ({"rows": [["only"]]}, "第 0 项格式非法"),
                            ({"rows": [[1, "名", "灵初", "神暗", "", "职业", "bad"]]}, "power 非法"),
                            ({"rows": [[None, "名", "灵初", "神暗", "", "职业", 1]]}, "id 非法")):
            with open(index_path, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, ensure_ascii=False)
            try:
                mod.load_spirits_index(index_path)
                raise AssertionError(f"非法公开索引应报错：{raw}")
            except ValueError as exc:
                assert needle in str(exc)
        with open(index_path, "w", encoding="utf-8") as fh:
            json.dump({"rows": [[1001, "名", "灵初", "神暗", "", "神盾", 100, "d", "别名A|别名B"]]}, fh,
                      ensure_ascii=False)
        rows = mod.load_spirits_index(index_path)
        assert rows and rows[0]["id"] == "1001" and rows[0]["aliases"] == ["别名A", "别名B"]

        evo_path = os.path.join(td, "pet-evo-config.json")
        try:
            mod.load_evo_config(os.path.join(td, "missing-evo.json"))
            raise AssertionError("缺失进化配置应报错")
        except ValueError as exc:
            assert "不存在" in str(exc)
        with open(evo_path, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        try:
            mod.load_evo_config(evo_path)
            raise AssertionError("损坏进化配置应报错")
        except ValueError as exc:
            assert "读取失败" in str(exc) and evo_path in str(exc)
        bad_entries = (
            ({"entries": "bad"}, "entries 对象"),
            ({"entries": {"1": "bad"}}, "必须是对象"),
            ({"entries": {"1": {"name": "x", "requiredNames": "bad"}}}, "requiredNames"),
            ({"entries": {"1": {"name": "x", "requiredRaces": "bad"}}}, "requiredRaces 必须是列表"),
            ({"entries": {"1": {"name": "x", "requiredRaces": ["bad"]}}}, "requiredRaces 存在非法值"),
            ({"entries": {"1": {"name": "x", "requiredRaces": [1], "raceId": "bad"}}}, "raceId 非法"),
        )
        for raw, needle in bad_entries:
            with open(evo_path, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, ensure_ascii=False)
            try:
                mod.load_evo_config(evo_path)
                raise AssertionError(f"非法进化配置应报错：{raw}")
            except ValueError as exc:
                assert needle in str(exc), (needle, str(exc))
        with open(evo_path, "w", encoding="utf-8") as fh:
            json.dump({"entries": {"1": {"raceId": 2, "name": "目标", "requiredRaces": [1],
                                         "requiredNames": ["前置"]}}}, fh, ensure_ascii=False)
        idx = mod.load_evo_config(evo_path)
        assert idx["目标"]["raceId"] == 2 and idx["目标"]["requiredRaces"] == [1]
    print("  ok  公开图鉴索引与官方进化配置损坏/结构非法带路径报错")




def test_candidate_core_loaders_path_errors():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        for loader, needle in ((mod.load_state_pets, "账号状态文件读取失败"),
                               (mod.load_dictionary, "图鉴字典读取失败"),
                               (mod.load_bridge_index, "桥接文件读取失败")):
            try:
                loader(bad)
                raise AssertionError(f"损坏文件应带路径报错：{loader.__name__}")
            except ValueError as exc:
                assert needle in str(exc) and bad in str(exc), (loader.__name__, str(exc))
    print("  ok  账号状态/图鉴字典/桥接文件损坏读取失败带路径报错")


def main():
    test_filters_and_ranks()
    test_outside_repo_and_cli()
    test_prereq_and_stats_scope()
    test_catalog_forms_and_unknown_fields()
    test_bridge_merge_and_next_action()
    test_bridge_index_strict_fields()
    test_reference_loaders_strict()
    test_candidate_config_loaders_strict()
    test_candidate_core_loaders_path_errors()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
