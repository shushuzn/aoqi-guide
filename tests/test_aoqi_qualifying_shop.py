#!/usr/bin/env python3
"""排位赛兑换商店包装的离线规划与模板适配测试。"""
from __future__ import annotations

import copy
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD_PATH = os.path.join(ROOT, "scripts", "aoqi-qualifying-shop.py")
CONFIG_PATH = os.path.join(ROOT, "scripts", "data", "qualifying-shop.json")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_qualifying_shop_test", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


QM = load_mod()
EVO = {
    "7517": {"evoType": 3, "requiredRaces": [5669], "cmdEvoId": 845},
    "7434": {"evoType": 3, "requiredRaces": [5645], "cmdEvoId": 829},
}


def pet(pid, race, name, level=1, **extra):
    base = {
        "id": pid, "raceId": race, "name": name, "level": level, "bag": "pack",
        "reachCombo": {"11": False, "91": False, "31": False, "41": False, "92": False, "34": False, "84": False},
        "redStarSlots": 0, "sourceStar": 0, "sourceStage": 0,
        "sourceMaxStar": 5, "sourceMaxStage": 5,
        "yuanhunSlots": 5, "yuanhunActive": 0, "yuanhunSlotList": [],
        "astrolabeChains": [
            {
                "index": i,
                "slots": [
                    {"index": 0, "isJunior": True, "isSenior": False, "isLighted": False, "isExclusive": False, "isTBD": False},
                    {"index": 1, "isJunior": False, "isSenior": True, "isLighted": False, "isExclusive": False, "isTBD": False},
                ],
            }
            for i in range(6)
        ],
        "redStarPlan": {"slot": 1, "defineId": 7001},
    }
    base.update(extra)
    return base


def base_snapshot(pets=None, currencies=None, st=19):
    raw = {
        "isk": False, "st": st,
        "bi1": {"pl": 0, "pv": {"pl": [
            {"pg": False, "po": False}, {"pg": False, "po": False},
            {"pg": True, "po": True}, {"pg": False, "po": False},
            {"pg": True, "po": True}, {"pg": True, "po": True},
            {"pg": True, "po": True}, {"pg": True, "po": True},
            {"pg": True, "po": True},
        ]}},
        "bi2": {"pl": 0, "pv": {"pl": [
            {"pg": False, "po": False}, {"pg": True, "po": True},
            {"pg": False, "po": False}, {"pg": True, "po": True},
            {"pg": False, "po": False},
        ]}},
    }
    for idx in range(3, 37):
        raw[f"bi{idx}"] = {"pl": 0}
    return {
        "ok": True, "errors": [], "pets": pets or [], "packCount": len(pets or []),
        "capacity": 84, "exchangeRaw": raw,
        "currencies": dict(currencies or {3247: 5900, 3248: 10}),
    }


def official_config():
    return QM.load_shop_config(CONFIG_PATH)


class TestQualifyingShopConfig(unittest.TestCase):
    def test_official_config_has_all_items_and_expected_indexes(self):
        cfg = official_config()
        self.assertEqual(cfg["schema"], "aoqi-qualifying-shop/1")
        self.assertEqual(cfg["shopId"], 3)
        self.assertEqual(len(cfg["items"]), 37)
        cmap = QM.build_config_map(cfg)
        self.assertEqual(len(cmap), 37)
        self.assertEqual(cmap[1]["name"], "S英雄任选")
        self.assertEqual([o["raceId"] for o in cmap[1]["options"]][:3], [7434, 7217, 6996])
        self.assertEqual(cmap[2]["options"][0]["raceId"], 7517)
        self.assertEqual(cmap[4]["comboType"], "31")
        self.assertEqual(cmap[4]["cost"], 400)
        self.assertEqual(cmap[5]["comboType"], "91")
        self.assertEqual(cmap[6]["comboType"], "34")
        self.assertEqual(cmap[6]["unlock"], "SAStar$19")
        self.assertNotIn(7517, cmap[6]["candidates"])
        self.assertIn(7434, cmap[6]["candidates"])
        self.assertEqual(cmap[7]["comboType"], "92")
        self.assertEqual(cmap[8]["comboType"], "84")
        self.assertEqual(cmap[8]["limitCount"], 4)
        self.assertEqual(cmap[9]["comboType"], "11")
        self.assertEqual(cmap[10]["comboType"], "41")
        self.assertEqual(cmap[36]["name"], "SP英雄任选")
        # 商品 11 的 Choice 含 Material 选项，解析官方全表时不能因非 PetOpen 选项报错。
        self.assertEqual(cmap[11]["kind"], "Choice")
        self.assertEqual(cmap[11]["options"][0]["exchangeType"], "Material")

    def test_normalize_snapshot_adds_tl_and_currency_hint_without_mutating_input(self):
        snap = base_snapshot()
        before = copy.deepcopy(snap)
        norm = QM.normalize_snapshot(snap)
        self.assertEqual(snap, before)
        self.assertEqual(norm["exchangeRaw"]["bi1"]["tl"], 0)
        self.assertEqual(norm["exchangeRaw"]["cn"], "3247:5900#3248:10")
        st = QM.REBACK.item_state(norm["exchangeRaw"], 1)
        self.assertEqual(st["tl"], 0)
        self.assertFalse(st["claimed"])
        self.assertEqual(len(st["pl"]), 9)
        self.assertTrue(st["pl"][2]["claimed"])


class TestQualifyingShopPlanning(unittest.TestCase):
    def setUp(self):
        self.cfg = official_config()
        self.cur = {3247: 5900, 3248: 10}

    def test_choice_stage1_ignores_other_owned_options(self):
        snap = base_snapshot(pets=[
            pet(28, 5669, "[神运]掣电霆凰·诺亚"),
            pet(150, 5645, "[神运]神剑万钧·龙神", 120),
        ], currencies=self.cur)
        picks = [{"index": 2, "opt": 7517}, {"index": 1, "opt": 7434}]
        plan = QM.plan_picks(picks, self.cfg, snap, EVO)
        self.assertTrue(plan["canApply"], plan["errors"])
        self.assertEqual(plan["totalCost"], {"3247": 900})
        self.assertEqual(plan["currenciesAfter"], {"3247": 5000, "3248": 10})
        a, b = plan["items"]
        self.assertEqual((a["index"], a["choiceIndex"], a["choiceRaceId"], a["ri"]), (2, 0, 7517, 7517))
        self.assertEqual((a["pi"], a["predRaceId"], a["evi"], a["action"]), (28, 5669, 845, "exchange_then_evolve"))
        self.assertFalse(a["directNew"])
        self.assertEqual((b["index"], b["choiceIndex"], b["choiceRaceId"], b["ri"]), (1, 0, 7434, 7434))
        self.assertEqual((b["pi"], b["predRaceId"], b["evi"], b["action"]), (150, 5645, 829, "exchange_then_evolve"))
        summary = QM.plan_summary(plan)
        self.assertEqual([x["name"] for x in summary["items"]], [
            "SS英雄任选→[灵初]擎穹凰临·诺亚", "S英雄任选→[灵初]神剑重锋·龙神",
        ])

    def test_choice_target_claimed_is_blocked(self):
        snap = base_snapshot(pets=[pet(28, 5669, "前置")], currencies=self.cur)
        # 目标 7434（index 0）已在其它账号状态中标记为已拥有/已兑换。
        snap["exchangeRaw"]["bi1"]["pv"]["pl"][0] = {"pg": True, "po": True}
        plan = QM.plan_picks([{"index": 1, "opt": 7434}], self.cfg, snap, EVO)
        self.assertFalse(plan["canApply"])
        self.assertEqual(plan["items"], [])
        self.assertIn("已兑换/已拥有", "；".join(plan["errors"]))

    def test_choice_requires_prefix_and_blocks_owned_target(self):
        snap = base_snapshot(pets=[pet(28, 7517, "已拥有")], currencies=self.cur)
        plan = QM.plan_picks([{"index": 2, "opt": 7517}], self.cfg, snap, EVO)
        self.assertFalse(plan["canApply"])
        self.assertIn("已拥有", "；".join(plan["errors"]))
        evo2 = {"7517": {"evoType": 2, "requiredRaces": [5669], "cmdEvoId": 845}}
        plan2 = QM.plan_picks([{"index": 2, "opt": 7517}], self.cfg, base_snapshot(), evo2)
        self.assertFalse(plan2["canApply"])
        self.assertIn("未拥有进化前置", "；".join(plan2["errors"]))

    def test_enhance_all_target_combos_and_star_trace_repeat(self):
        pets = [
            pet(501, 7517, "[灵初]擎穹凰临·诺亚"),
            pet(502, 7434, "[灵初]神剑重锋·龙神", redStarPlan={"slot": 2, "defineId": 7002}),
        ]
        snap = base_snapshot(pets=pets, currencies=self.cur)
        picks = [
            {"index": 4, "pet": 7517},
            {"index": 5, "pet": 7517},
            {"index": 6, "pet": 7434},
            {"index": 7, "pet": 7517},
            {"index": 8, "pet": 7517, "qty": 4},
            {"index": 9, "pet": 7517},
            {"index": 10, "pet": 7517},
        ]
        plan = QM.plan_picks(picks, self.cfg, snap, EVO)
        self.assertTrue(plan["canApply"], plan["errors"])
        self.assertEqual(plan["totalCost"], {"3247": 2130})
        self.assertEqual(plan["currenciesAfter"]["3247"], 3770)
        rows = plan["items"]
        self.assertEqual(len(rows), 10)
        self.assertEqual([r["comboType"] for r in rows[:5]], ["31", "91", "34", "92", "84"])
        self.assertEqual([r["chainIndex"] for r in rows[4:8]], [0, 1, 2, 3])
        self.assertEqual(rows[2]["pet"]["redStarPlan"], {"slot": 2, "defineId": 7002})
        self.assertEqual(rows[8]["comboType"], "11")
        self.assertEqual(rows[9]["comboType"], "41")
        self.assertTrue(all(r["qty"] == 1 and r["action"] == "exchange" for r in rows))
        self.assertEqual(rows[2]["exchangeTarget"], "指定精灵装备1颗红星→[灵初]神剑重锋·龙神[7434]")

    def test_enhance_blocks_wrong_target_unlock_and_balance(self):
        pets = [pet(501, 7517, "[灵初]擎穹凰临·诺亚", reachCombo={"11": True})]
        # 7517 不在红星商品候选。
        plan = QM.plan_picks([{"index": 6, "pet": 7517}], self.cfg,
                             base_snapshot(pets=pets, currencies={3247: 5900, 3248: 10}), EVO)
        self.assertFalse(plan["canApply"])
        self.assertIn("不在该商品候选列表内", "；".join(plan["errors"]))
        # 满级组合已达成阻断。
        plan = QM.plan_picks([{"index": 9, "pet": 7517}], self.cfg,
                             base_snapshot(pets=pets, currencies={3247: 5900, 3248: 10}), EVO)
        self.assertFalse(plan["canApply"])
        self.assertIn("已达到该养成组合", "；".join(plan["errors"]))
        # 星数不足阻断源兽升1阶（SAStar≥10）。
        plan = QM.plan_picks([{"index": 7, "pet": 7517}], self.cfg,
                             base_snapshot(pets=pets, currencies={3247: 5900, 3248: 10}, st=9), EVO)
        self.assertFalse(plan["canApply"])
        self.assertIn("未达解锁条件", "；".join(plan["errors"]))
        # 余额不足阻断满金星兑换。
        plan = QM.plan_picks([{"index": 4, "pet": 7517}], self.cfg,
                             base_snapshot(pets=pets, currencies={3247: 100, 3248: 10}), EVO)
        self.assertFalse(plan["canApply"])
        self.assertIn("代币余额不足", "；".join(plan["errors"]))
        self.assertEqual(plan["items"], [])

    def test_enhance_blocks_over_limit_and_insufficient_balance(self):
        pets = [pet(501, 7517, "[灵初]擎穹凰临·诺亚")]
        snap = base_snapshot(pets=pets, currencies={3247: 100, 3248: 10})
        plan = QM.plan_picks([
            {"index": 8, "pet": 7517, "qty": 5},
            {"index": 4, "pet": 7517},
        ], self.cfg, snap, EVO)
        self.assertFalse(plan["canApply"])
        text = "；".join(plan["errors"])
        self.assertIn("超过限购", text)
        self.assertIn("代币余额不足", text)
        self.assertEqual(plan["items"], [])

    def test_existing_limit_usage_blocks_repeat(self):
        pets = [pet(501, 7517, "[灵初]擎穹凰临·诺亚")]
        snap = base_snapshot(pets=pets, currencies={3247: 5900, 3248: 10})
        snap["exchangeRaw"]["bi4"]["pl"] = 1
        snap["exchangeRaw"]["bi1"]["pl"] = 1
        plan = QM.plan_picks([
            {"index": 4, "pet": 7517},
            {"index": 1, "opt": 7434},
            {"index": 8, "pet": 7517, "qty": 1},
        ], self.cfg, snap, EVO)
        # bi8 未使用仍可规划（1 条）；已用尽 / 超限购的项均应阻断。
        self.assertIn("超过限购", "；".join(plan["errors"]))
        blocked_idx = {x.split(" ")[0] for x in plan["errors"]}
        self.assertEqual(blocked_idx, {"4", "1"})
        self.assertEqual([r["index"] for r in plan["items"]], [8])

    def test_forbidden_material_items_are_blocked_before_type_checks(self):
        cmap = QM.build_config_map(self.cfg)
        expected = {0, 12, 13, 14, 15, 16, 17}
        actual = {idx for idx, meta in cmap.items() if meta.get("forbiddenReason")}
        self.assertEqual(actual, expected)
        for idx in expected:
            self.assertIn("禁止兑换", cmap[idx].get("forbiddenReason") or "")
        self.assertIsNone(cmap[11].get("forbiddenReason"))
        self.assertIsNone(cmap[18].get("forbiddenReason"))
        snap = base_snapshot(currencies={3247: 5900, 3248: 10})
        picks = [{"index": idx} for idx in range(12, 18)]
        plan = QM.plan_picks(picks, self.cfg, snap, EVO)
        self.assertFalse(plan["canApply"])
        self.assertEqual(plan["items"], [])
        self.assertEqual(len(plan["errors"]), 6)
        for idx, err in zip(range(12, 18), plan["errors"]):
            self.assertTrue(err.startswith(f"{idx} "), err)
            self.assertIn("禁止兑换", err)
        plan0 = QM.plan_picks([{"index": 0}], self.cfg, snap, EVO)
        self.assertFalse(plan0["canApply"])
        self.assertIn("禁止兑换金币", plan0["errors"][0])

    def test_unpriced_or_unknown_items_are_blocked(self):
        cfg = copy.deepcopy(self.cfg)
        raw0 = next(x for x in cfg["items"] if x["serverId"] == 0)
        raw0["name"] = "测试无价商品"
        raw0["simpleParams"] = "Material,104:1:1"
        snap = base_snapshot(currencies={3247: 100, 3248: 10})
        plan = QM.plan_picks([
            {"index": 0}, {"index": 99}, {"index": 1, "opt": 7434},
        ], cfg, snap, EVO)
        self.assertFalse(plan["canApply"])
        text = "；".join(plan["errors"])
        self.assertIn("商品代价配置非法", text)
        self.assertIn("未知商品 index=99", text)
        self.assertIn("代币余额不足", text)

    def test_build_exchange_js_contains_unified_shop_adaptation(self):
        row = {
            "index": 2, "name": "SS英雄任选→[灵初]擎穹凰临·诺亚", "kind": "Choice",
            "choiceIndex": 0, "choiceRaceId": 7517, "targetExchangeType": "PetOpen",
            "cost": 600, "daibiId": 3247, "limit": 1, "qty": 1, "pet": {},
            "ri": 7517, "targetName": "诺亚", "evi": 845, "directNew": False,
            "pi": 28, "predRaceId": 5669, "prereqRaces": [5669], "needsMoveToBag": False,
        }
        js = QM.build_exchange_js(row, 8000, 1050)
        self.assertIn('"currencyIds": [3247, 3248]', js)
        self.assertIn('"shopId":3', js)
        self.assertIn("function withCurrencies", js)
        self.assertIn("所选任选选项已兑换/已拥有", js)
        self.assertIn("回读任选选项占用数异常", js)
        self.assertNotIn("任选商品已有选项被领取", js)
        self.assertIn("const tlSource =", js)


if __name__ == "__main__":
    unittest.main()
