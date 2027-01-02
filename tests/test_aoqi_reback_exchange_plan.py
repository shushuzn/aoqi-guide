#!/usr/bin/env python3
"""回归兑换商店只读可行组合规划脚本的离线回归测试。"""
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


def load_mod(name, filename):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_candidates_and_solve():
    act = load_mod("aoqi_activity_for_plan_test", "aoqi-activity.py")
    plan = load_mod("aoqi_reback_plan_for_test", "aoqi-reback-exchange-plan.py")
    owned = {7115, 5275}
    pets = [
        act.annotate_exchange_offer({
            "index": 171, "name": "[灵初]甜心焦点·茜茜", "cost": 200, "costText": "200 回归精灵币",
            "exchangeType": "PetOpen", "raceId": 7156, "prereqRaceId": 6009, "prereqName": "[神运]甜心派对·茜茜",
        }, owned),
        act.annotate_exchange_offer({
            "index": 172, "name": "[灵初]业炎虚无·伏妖", "cost": 420, "costText": "420 回归精灵币",
            "exchangeType": "PetOpen", "raceId": 7123, "prereqRaceId": 7115, "prereqName": "[灵初]业火虚无·伏妖",
        }, owned),
        act.annotate_exchange_offer({
            "index": 185, "name": "[灵初]玄秘洞微·玄皇", "cost": 300, "costText": "300 回归精灵币",
            "exchangeType": "PetGain", "raceId": 7011,
        }, owned),
        act.annotate_exchange_offer({
            "index": 162, "name": "SSS精灵任选", "cost": 800, "costText": "800 回归精灵币", "choice": True,
            "exchangeType": "Choice",
            "options": [
                {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen",
                 "prereqRaceId": 6701, "prereqName": "[灵初]蛇心缠缚·瑟柏娜"},
                {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain", "prereqRaceId": 0},
            ],
        }, owned),
        act.annotate_exchange_offer({"index": 999, "name": "未知商品", "cost": 100}, owned),
    ]
    power = {"[灵初]业炎虚无·伏妖": 32000, "[灵初]玄秘洞微·玄皇": 29000,
             "[灵初]甜心焦点·茜茜": 28000, "[灵初]十字幻梦·妮卡": 31000}
    offers, blocked, unknown = plan.build_candidates(pets, power)
    assert [b["shopIndex"] for b in blocked] == [171]
    assert "甜心派对" in blocked[0]["reason"]
    assert [u["shopIndex"] for u in unknown] == [999]
    # 172/185/162 共 3 个 offer；Choice 只保留可获取的直接获得选项。
    assert len(offers) == 3
    cands = [c for o in offers for c in o["choices"]]
    assert any(c["shopIndex"] == 172 and c["action"].startswith("开启进化") for c in cands)
    assert any(c["shopIndex"] == 185 and c["action"] == "直接获得" for c in cands)
    choice_opts = [c for c in cands if c["shopIndex"] == 162]
    assert len(choice_opts) == 1 and choice_opts[0]["name"] == "[灵初]十字幻梦·妮卡"
    assert choice_opts[0]["action"] == "任选直接获得"

    # 预算 831：最优组合为 172(420)+185(300)，剩余 111；任选 800 单买数量更少。
    plans = plan.solve_plans(offers, 831, top_n=3)
    assert plans and plans[0]["totalCost"] == 720 and plans[0]["petCount"] == 2
    assert plans[0]["remaining"] == 111
    assert {i["shopIndex"] for i in plans[0]["items"]} == {172, 185}
    # 预算不足时不会超支，只选一个可行项。
    plans2 = plan.solve_plans(offers, 500, top_n=2)
    assert plans2 and plans2[0]["totalCost"] <= 500 and plans2[0]["petCount"] == 1
    # 预算只够一项时按图鉴评分选最高项，不因 PetGain 无需前置而优先低评分项。
    assert {i["shopIndex"] for i in plans2[0]["items"]} == {172}
    assert plan.solve_plans(offers, 50) == []
    print("  ok  兑换规划排除阻断/未知项并按预算求可行组合")


def test_build_candidates_excludes_owned_targets():
    act = load_mod("aoqi_activity_for_owned_plan_test", "aoqi-activity.py")
    plan = load_mod("aoqi_reback_plan_for_owned_test", "aoqi-reback-exchange-plan.py")
    owned = {7011, 6780, 6705, 7115}
    pets = [
        act.annotate_exchange_offer({
            "index": 185, "name": "[灵初]玄秘洞微·玄皇", "cost": 300,
            "exchangeType": "PetGain", "raceId": 7011,
        }, owned),
        act.annotate_exchange_offer({
            "index": 172, "name": "[灵初]业炎虚无·伏妖", "cost": 420,
            "exchangeType": "PetOpen", "raceId": 7123,
            "prereqRaceId": 7115, "prereqName": "[灵初]业火虚无·伏妖",
        }, owned),
        act.annotate_exchange_offer({
            "index": 162, "name": "SSS精灵任选", "cost": 800, "choice": True,
            "exchangeType": "Choice",
            "options": [
                {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain"},
                {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen",
                 "prereqRaceId": 6701},
            ],
        }, owned),
    ]
    power = {"[灵初]业炎虚无·伏妖": 32000, "[灵初]十字幻梦·妮卡": 31000}
    offers, blocked, unknown = plan.build_candidates(pets, power, owned)
    candidates = [c for o in offers for c in o["choices"]]
    assert [c["shopIndex"] for c in candidates] == [172]
    assert blocked and any("目标精灵已拥有" in b["reason"] for b in blocked)
    assert {b["shopIndex"] for b in blocked} == {185, 162}
    assert all(b["reason"] == "目标精灵已拥有" for b in blocked)
    # 任选仅保留未拥有且可获取的选项；已拥有目标被过滤后若仍有可用选项则不阻断。
    owned2 = {6780, 6701}
    choice_pet = act.annotate_exchange_offer({
        "index": 162, "name": "SSS精灵任选", "cost": 800, "choice": True,
        "exchangeType": "Choice",
        "options": [
            {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain"},
            {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen",
             "prereqRaceId": 6701},
        ],
    }, owned2)
    offers2, blocked2, _ = plan.build_candidates([choice_pet], power, owned2)
    choice2 = [c for o in offers2 for c in o["choices"]]
    assert [c["raceId"] for c in choice2] == [6705]
    assert blocked2 == []
    print("  ok  兑换规划排除已拥有目标与任选已拥有选项")


def test_cli_marks_unknown_and_blocked():
    act = load_mod("aoqi_activity_for_plan_cli_test", "aoqi-activity.py")
    plan = load_mod("aoqi_reback_plan_for_cli_test", "aoqi-reback-exchange-plan.py")
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "owned.json")
        with open(owned_path, "w", encoding="utf-8") as f:
            json.dump({"scannedAt": "2026-12-27T07:32:43Z", "pets": [{"raceId": 7115}]}, f)
        preview_path = os.path.join(td, "preview.json")
        out_path = os.path.join(td, "plan.json")
        preview = {"collectedAt": "2026-12-27T08:00:00Z", "activities": {"reback-task": {
            "initial": {"exchangeCurrencies": {1: 0, 2: 831}},
            "exchangeablePets": [
                act.annotate_exchange_offer({
                    "index": 171, "name": "[灵初]甜心焦点·茜茜", "cost": 200, "exchangeType": "PetOpen",
                    "raceId": 7156, "prereqRaceId": 6009, "prereqName": "[神运]甜心派对·茜茜",
                }, {7115}),
                act.annotate_exchange_offer({
                    "index": 172, "name": "[灵初]业炎虚无·伏妖", "cost": 420, "exchangeType": "PetOpen",
                    "raceId": 7123, "prereqRaceId": 7115, "prereqName": "[灵初]业火虚无·伏妖",
                }, {7115}),
                act.annotate_exchange_offer({
                    "index": 185, "name": "[灵初]玄秘洞微·玄皇", "cost": 300, "exchangeType": "PetGain",
                    "raceId": 7011,
                }, {7115}),
            ],
        }}}
        with open(preview_path, "w", encoding="utf-8") as f:
            json.dump(preview, f, ensure_ascii=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = plan.main(["--preview", preview_path, "--owned", owned_path, "--out", out_path])
        assert rc == 0
        with open(out_path, encoding="utf-8") as f:
            result = json.load(f)
        assert result["ok"] is True and result["readOnly"] is True
        assert result["budget"] == 831
        assert [b["shopIndex"] for b in result["blocked"]] == [171]
        assert result["unknown"] == []
        assert result["bestPlan"]["totalCost"] == 720
        assert {i["shopIndex"] for i in result["bestPlan"]["items"]} == {172, 185}
        # 未知类型（预览缺 exchangeType）不得进入可行组合。
        preview["activities"]["reback-task"]["exchangeablePets"] = [
            {"index": 999, "name": "未知商品", "cost": 100}]
        with open(preview_path, "w", encoding="utf-8") as f:
            json.dump(preview, f, ensure_ascii=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = plan.main(["--preview", preview_path, "--owned", owned_path, "--out", out_path])
        assert rc == 0
        with open(out_path, encoding="utf-8") as f:
            result = json.load(f)
        assert result["candidateCount"] == 0 and result["bestPlan"] is None
        assert len(result["unknown"]) == 1
    print("  ok  兑换规划 CLI 只读输出，未知类型不进入推荐")




def test_plan_loaders_strict():
    plan = load_mod("aoqi_reback_plan_strict_test", "aoqi-reback-exchange-plan.py")
    with tempfile.TemporaryDirectory() as td:
        assert plan.load_power_map(os.path.join(td, "missing.json")) == {}
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        try:
            plan.load_power_map(bad)
            raise AssertionError("损坏精灵索引应带路径报错")
        except ValueError as exc:
            assert "精灵图鉴索引读取失败" in str(exc) and bad in str(exc)
        for raw, needle in (
            ({"cols": ["name"], "rows": []}, "缺少 name/power 列"),
            ({"cols": "bad", "rows": []}, "cols/rows 必须是列表"),
            ({"cols": ["name", "power"], "rows": [["甲"]]}, "rows 第 0 项格式非法"),
            ({"cols": ["name", "power"], "rows": [["甲", "bad"]]}, "power 非法"),
            ({"cols": ["name", "power"], "rows": [["甲", True]]}, "power 非法"),
        ):
            with open(bad, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, ensure_ascii=False)
            try:
                plan.load_power_map(bad)
                raise AssertionError(f"畸形精灵索引应报错：{raw}")
            except ValueError as exc:
                assert needle in str(exc), (needle, str(exc))
        out_path = os.path.join(td, "out.json")
        preview_bad = os.path.join(td, "preview-bad.json")
        with open(preview_bad, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = plan.main(["--preview", preview_bad, "--out", out_path])
        assert rc == 2 and "回归兑换预览读取失败" in buf.getvalue() and not os.path.exists(out_path)
        # 预览正常但精灵索引损坏时同样拒绝输出规划
        preview = {"activities": {"reback-task": {"exchangeablePets": [], "initial": {
            "exchangeCurrencies": {"2": 100}}}}}
        preview_path = os.path.join(td, "preview.json")
        with open(preview_path, "w", encoding="utf-8") as fh:
            json.dump(preview, fh, ensure_ascii=False)
        owned_path = os.path.join(td, "owned.json")
        with open(owned_path, "w", encoding="utf-8") as fh:
            json.dump({"pets": []}, fh)
        with open(bad, "w", encoding="utf-8") as fh:
            json.dump({"cols": ["name", "power"], "rows": "bad"}, fh)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc2 = plan.main(["--preview", preview_path, "--owned", owned_path,
                             "--spirits-index", bad, "--out", out_path])
        assert rc2 == 2 and "精灵图鉴索引" in buf.getvalue() and not os.path.exists(out_path)
    print("  ok  兑换规划：预览/精灵索引损坏与畸形行带路径报错且不写输出")


def test_skill_rule_requires_concrete_enhance_goods_targets():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill = open(os.path.join(root, "skills", "aoqi-guide", "SKILL.md"), encoding="utf-8").read()
    account = open(os.path.join(root, "skills", "aoqi-guide", "references", "account-operations.md"),
                   encoding="utf-8").read()
    for phrase in (
        "回归兑换必须写到具体目标",
        "禁止只报“指定精灵满级×N、源兽满星×N、金星×N、元魂满级×N”",
        "只有商品类别没有具体精灵对象",
        "兑换后使用",
    ):
        assert phrase in skill, phrase
    for phrase in (
        "具体给哪只精灵",
        "不得只给“满星×N/满级×N”等类别与次数",
        "没有具体精灵对象的养成币汇报视为违规",
    ):
        assert phrase in account, phrase
    print("  ok  回归养成币兑换规则强制逐项列出具体精灵与缺口")


def test_skill_rules_require_concrete_claim_contents():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill = open(os.path.join(root, "skills", "aoqi-guide", "SKILL.md"), encoding="utf-8").read()
    account = open(os.path.join(root, "skills", "aoqi-guide", "references", "account-operations.md"),
                   encoding="utf-8").read()
    for phrase in (
        "领取内容必须逐项写具体奖励",
        "自选奖励必须列全所有可选分支",
        "随机奖励必须列全奖池物品或明确逐项为随机",
        "禁止用“礼包 / 自选礼包 / 通用养成 / 以弹窗为准 / 等”等笼统名称代替具体内容",
        "写“以领取弹窗为准”按违规处理",
    ):
        assert phrase in skill, phrase
    for phrase in (
        "领取内容禁止笼统命名",
        "逐项解析为“物品全名×数量”",
        "禁止只写“通用养成”“自选礼包”“成团奖励”“以领取弹窗为准”",
    ):
        assert phrase in account, phrase
    print("  ok  规则强制领取内容逐项展开具体物品、自选分支与随机奖池")


def test_skill_rules_scope_and_pack_warehouse():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill = open(os.path.join(root, "skills", "aoqi-guide", "SKILL.md"), encoding="utf-8").read()
    account = open(os.path.join(root, "skills", "aoqi-guide", "references", "account-operations.md"),
                   encoding="utf-8").read()
    refs_dir = os.path.join(root, "skills", "aoqi-guide", "references")
    index = "\n".join(
        open(os.path.join(refs_dir, name), encoding="utf-8").read()
        for name in sorted(os.listdir(refs_dir))
        if name == "scripts-index.md" or (name.startswith("index-") and name.endswith(".md"))
    )
    for phrase in (
        "禁止擅自把未领取任务奖励、未达成进度或未来可领数量加进可用余额",
        "禁止只筛背包、禁止把“仓库已拥有”排除在数量/目标之外",
        "必须同时纳入背包（bag=pack）与仓库（bag=vip）",
        "scripts/aoqi-pet-move.py",
        "不得写“需手动腾位”",
    ):
        assert phrase in skill, phrase
    for phrase in (
        "不得擅自把未领取任务奖励计入可用余额",
        "必须合并背包（`bag=pack`）与仓库（`bag=vip`）",
        "满包先 `--direction storage` 腾位再 `--direction pack` 取回",
    ):
        assert phrase in account, phrase
    assert "计算拥有/兑换/养成目标必须同时统计背包与仓库，不得只算背包" in index
    print("  ok  规则强制按当前口径计算且合并背包/仓库，互转走 pet-move 包装")


def test_owned_races_includes_warehouse():
    act = load_mod("aoqi_activity_for_vip_owned_test", "aoqi-activity.py")
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "owned.json")
        with open(owned_path, "w", encoding="utf-8") as f:
            json.dump({"pets": [
                {"raceId": 7123, "bag": "pack"},
                {"raceId": 7200, "bag": "vip"},
            ]}, f)
        races, info = act.load_owned_races(owned_path)
        assert races == {7123, 7200} and info["petCount"] == 2
    print("  ok  拥有缓存统计同时包含背包与仓库精灵")


def main():
    test_build_candidates_and_solve()
    test_build_candidates_excludes_owned_targets()
    test_cli_marks_unknown_and_blocked()
    test_plan_loaders_strict()
    test_skill_rule_requires_concrete_enhance_goods_targets()
    test_skill_rules_scope_and_pack_warehouse()
    test_owned_races_includes_warehouse()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()