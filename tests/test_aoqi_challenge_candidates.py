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
        {"id": 1, "name": "[灵初]已拥有·甲", "era": "灵初", "role": "神盾", "attr": "神灵", "power": 30000},
        {"id": 2, "name": "[灵初]高分·乙", "era": "灵初", "role": "神盾", "attr": "神暗", "power": 32000},
        {"id": 3, "name": "[灵初]已建模·丙", "era": "灵初", "role": "元素", "attr": "灵初", "power": 25000},
        {"id": 33, "name": "[灵初]同名异体·丙", "era": "灵初", "role": "元素", "attr": "灵初", "power": 26000},
        {"id": 38, "name": "[灵初]直接领取·辛", "era": "灵初", "role": "元素师", "attr": "神光", "power": 24000},
        {"id": 39, "name": "[灵初]活动进化·壬", "era": "灵初", "role": "元素师", "attr": "神光", "power": 24000},
        {"id": 40, "name": "[灵初]挑战进化·癸", "era": "灵初", "role": "元素师", "attr": "神光", "power": 24000},
        {"id": 4, "name": "[神运]旧时代·丁", "era": "神运", "role": "神盾", "attr": "神暗", "power": 40000},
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
    assert result["schema"] == "aoqi-challenge-candidates/1"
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


def main():
    test_filters_and_ranks()
    test_outside_repo_and_cli()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
