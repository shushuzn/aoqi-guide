import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-reback-exchange-apply.py")


def load_mod():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from aoqi.exchange import reback_exchange_apply
    return reback_exchange_apply


META = {
    165: {"index": 165, "name": "[灵初]创迹清玄·昆仑", "cost": 300, "daibiId": 2, "limit": 1,
          "exchangeType": "PetOpen", "exchangeTypeLabel": "开启进化", "raceId": 6623,
          "prereqRaceId": 5493, "prereqName": "[神运]创界神机·昆仑"},
    172: {"index": 172, "name": "[灵初]业炎虚无·伏妖", "cost": 420, "daibiId": 2, "limit": 1,
          "exchangeType": "PetOpen", "exchangeTypeLabel": "开启进化", "raceId": 7123,
          "prereqRaceId": 7115, "prereqName": "[灵初]业火虚无·伏妖"},
    185: {"index": 185, "name": "[灵初]玄秘洞微·玄皇", "cost": 300, "daibiId": 2, "limit": 1,
          "exchangeType": "PetGain", "exchangeTypeLabel": "直接获得", "raceId": 7011,
          "prereqRaceId": 0, "prereqName": ""},
    162: {"index": 162, "name": "SSS精灵任选", "cost": 800, "daibiId": 2, "limit": 1,
          "exchangeType": "Choice", "exchangeTypeLabel": "任选", "options": [
              {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen",
               "prereqRaceId": 6701, "prereqName": "[灵初]蛇心缠缚·瑟柏娜", "evoType": 2, "directNew": False},
              {"name": "[灵初]溯游忆梦·弥梦离", "raceId": 6531, "exchangeType": "PetOpen",
               "prereqRaceId": 5418, "prereqName": "[神运]神拾忆梦·弥梦离", "evoType": 3, "directNew": True},
              {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain",
               "prereqRaceId": 0, "prereqName": ""},
          ]},
}
EVO = {
    "6623": {"raceId": 6623, "cmdEvoId": 712, "requiredRaces": [5493]},
    "7123": {"raceId": 7123, "cmdEvoId": 787, "requiredRaces": [7115]},
    "6531": {"raceId": 6531, "cmdEvoId": 700, "requiredRaces": [5418]},
    "7011": {"raceId": 7011, "cmdEvoId": 0, "requiredRaces": []},
}


def snap(pets=None, cn="1:0#2:831", items=None, pack_count=2, capacity=20):
    raw = {"cn": cn, "items": items or {}}
    for i in (165, 172, 185, 162):
        k = f"bi{i}"
        if k not in raw:
            raw[k] = (items or {}).get(k, {})
    return {"ok": True, "errors": [], "pets": pets or [], "packCount": pack_count,
            "capacity": capacity, "exchangeRaw": raw}


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_mod()
        self.pets = [
            {"id": 101, "raceId": 5493, "name": "[神运]创界神机·昆仑", "level": 120, "bag": "pack"},
            {"id": 202, "raceId": 7115, "name": "[灵初]业火虚无·伏妖", "level": 120, "bag": "vip"},
        ]

    def test_parse_items(self):
        self.assertEqual(self.mod.parse_items("165, 172"), [165, 172])
        with self.assertRaises(SystemExit):
            self.mod.parse_items("165,165")
        with self.assertRaises(SystemExit):
            self.mod.parse_items("abc")

    def test_parse_currencies_and_item_state(self):
        raw = {"cn": "1:0#2:831", "bi165": {"pv": {"po": True}, "tl": 1}, "bi172": {"pv": {}, "tl": 0}}
        self.assertEqual(self.mod.parse_currencies(raw), {1: 0, 2: 831})
        self.assertEqual(self.mod.item_state(raw, 165),
                         {"pg": False, "po": True, "claimed": True, "pl": [], "tl": 1})
        self.assertEqual(self.mod.item_state(raw, 172),
                         {"pg": False, "po": False, "claimed": False, "pl": [], "tl": 0})

    def test_plan_blocks_duplicate_predecessor_across_items(self):
        meta = {k: dict(v) for k, v in META.items()}
        meta[172] = dict(meta[172], prereqRaceId=5493, prereqName="[神运]创界神机·昆仑")
        evo = {k: dict(v) for k, v in EVO.items()}
        evo["7123"] = dict(evo["7123"], requiredRaces=[5493])
        plan = self.mod.plan_items([165, 172], meta, evo, snap(self.pets, cn="2:900"))
        self.assertFalse(plan["canApply"])
        self.assertEqual(plan["items"][0]["action"], "exchange_then_evolve")
        self.assertEqual(plan["items"][1]["action"], "blocked")
        self.assertIn("前置实例 id=101", plan["items"][1]["blockedReason"])

    def test_plan_petopen_ready_with_move(self):
        plan = self.mod.plan_items([165, 172], META, EVO, snap(self.pets))
        self.assertTrue(plan["canApply"])
        self.assertEqual([x["action"] for x in plan["items"]], ["exchange_then_evolve", "exchange_then_evolve"])
        self.assertEqual(plan["items"][0]["pi"], 101)
        self.assertFalse(plan["items"][0]["needsMoveToBag"])
        self.assertEqual(plan["items"][1]["pi"], 202)
        self.assertTrue(plan["items"][1]["needsMoveToBag"])
        self.assertEqual([x["evi"] for x in plan["items"]], [712, 787])

    def test_plan_blocks_missing_prereq_claimed_and_owned_target(self):
        pets = [{"id": 101, "raceId": 5493, "bag": "pack"}]
        raw = snap(pets)
        raw["exchangeRaw"]["bi165"] = {"pv": {"po": True}, "tl": 1}
        plan = self.mod.plan_items([165, 172], META, EVO, raw)
        self.assertFalse(plan["canApply"])
        self.assertEqual([x["action"] for x in plan["items"]], ["blocked", "blocked"])
        self.assertIn("已兑换", plan["items"][0]["blockedReason"])
        self.assertIn("未拥有进化前置", plan["items"][1]["blockedReason"])
        owned_both = self.pets + [{"id": 303, "raceId": 6623, "bag": "vip"}]
        plan2 = self.mod.plan_items([165], META, EVO, snap(owned_both))
        self.assertFalse(plan2["canApply"])
        self.assertIn("目标精灵已拥有", plan2["items"][0]["blockedReason"])

    def test_plan_budget_cumulative_and_choice_requires_race(self):
        plan = self.mod.plan_items([165, 172], META, EVO, snap(self.pets, cn="2:600"))
        self.assertFalse(plan["canApply"])
        self.assertEqual(plan["items"][0]["action"], "exchange_then_evolve")
        self.assertEqual(plan["items"][1]["action"], "blocked")
        self.assertIn("余额不足", plan["items"][1]["blockedReason"])
        raw = snap(self.pets, cn="2:900")
        raw["exchangeRaw"]["bi162"] = {"pv": {"pl": [{}, {}, {}]}, "tl": 0}
        plan_choice = self.mod.plan_items([162], META, EVO, raw)
        self.assertFalse(plan_choice["canApply"])
        self.assertIn("必须指定 --choice-race", plan_choice["items"][0]["blockedReason"])

    def test_plan_choice_direct_new_and_payload(self):
        raw = snap(self.pets, cn="2:1111")
        raw["exchangeRaw"]["bi162"] = {"pv": {"pl": [{}, {}, {}]}, "tl": 0}
        plan = self.mod.plan_items([162], META, EVO, raw, choice_race=6531)
        self.assertTrue(plan["canApply"], plan["errors"])
        row = plan["items"][0]
        self.assertEqual(row["action"], "exchange_then_evolve")
        self.assertEqual(row["exchangeType"], "Choice")
        self.assertEqual(row["choiceIndex"], 1)
        self.assertEqual(row["choiceRaceId"], 6531)
        self.assertIn("弥梦离", row["name"])
        self.assertTrue(row["directNew"])
        self.assertEqual(row["pi"], -1)
        self.assertEqual(row["ri"], 6531)
        self.assertEqual(row["evi"], 700)
        js = self.mod.build_exchange_js(row, 8000, 1050)
        self.assertIn('"kind":"Choice"', js)
        self.assertIn('"optionIndex":1', js)
        self.assertIn('"targetKind":"PetOpen"', js)
        self.assertIn('"targetRace":6531', js)
        self.assertIn('"predId":0', js)
        self.assertIn('"predRace":0', js)
        self.assertIn('"prereqRaces":[5418]', js)
        self.assertIn('"directNew":true', js)
        self.assertIn("写前目标精灵已拥有 raceId=", js)
        self.assertIn("写前已拥有进化前置 raceId=", js)
        self.assertIn("payload.ch = Number(cfg.optionIndex)", js)
        ev = self.mod.build_evolve_js(-1, 0, 6531, 700, 8000, 1050, ch=0)
        self.assertIn('"pi":-1', ev)
        self.assertIn('"ch":0', ev)
        self.assertIn('"predRace":0', ev)
        self.assertIsNone(self.mod.validate_evolve_row(row))
        # 任选已领取/目标已拥有时阻断
        raw_used = snap(self.pets, cn="2:1111")
        raw_used["exchangeRaw"]["bi162"] = {"pv": {"pl": [{}, {"po": True}, {}]}, "tl": 0}
        self.assertIn("已选择/已兑换", self.mod.plan_items([162], META, EVO, raw_used, choice_race=6531)["items"][0]["blockedReason"])
        owned_mi = self.pets + [{"id": 303, "raceId": 6531, "bag": "vip"}]
        raw_owned = snap(owned_mi, cn="2:1111")
        raw_owned["exchangeRaw"]["bi162"] = {"pv": {"pl": [{}, {}, {}]}, "tl": 0}
        self.assertIn("目标精灵已拥有", self.mod.plan_items([162], META, EVO, raw_owned, choice_race=6531)["items"][0]["blockedReason"])
        # 任选 PetGain 选项走直接到账校验
        plan_gain = self.mod.plan_items([162], META, EVO, raw, choice_race=6780)
        self.assertTrue(plan_gain["canApply"])
        self.assertEqual(plan_gain["items"][0]["action"], "exchange")
        self.assertEqual(plan_gain["items"][0]["ri"], 6780)


    def test_plan_star_trace_batch_expands_available_chains(self):
        goods = self.mod.load_goods_meta()
        chains = [{"index": 0, "slots": [{"index": 0, "isCenter": True, "isLighted": True,
                                            "isExclusive": False, "isJunior": False, "isSenior": False}]}]
        for ci in range(1, 5):
            chains.append({"index": ci, "slots": [
                {"index": 0, "isJunior": True, "isLighted": False, "isExclusive": False, "isSenior": False},
                {"index": 1, "isSenior": True, "isLighted": False, "isExclusive": False, "isJunior": False},
            ]})
        pet = {"id": 288, "raceId": 6567, "name": "[灵初]炽狱狂神·龙炎", "level": 1, "bag": "pack",
               "reachCombo": {"84": False}, "astrolabeChains": chains}
        raw = snap([pet], cn="1:1400#2:311")
        raw["exchangeRaw"]["bi154"] = {"tl": 0}
        plan = self.mod.plan_items([154], {}, {}, raw, goods, target_pet_id=288, star_trace_count=4)
        self.assertTrue(plan["canApply"], plan["errors"])
        rows = plan["items"]
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["pet"]["starChainPlan"]["chainIndex"] for r in rows], [1, 2, 3, 4])
        self.assertEqual([r["starTraceOrdinal"] for r in rows], [1, 2, 3, 4])
        js = self.mod.build_exchange_js(rows[1], 8000, 1050)
        self.assertIn('"chainIndex":2', js)
        plan5 = self.mod.plan_items([154], {}, {}, raw, goods, target_pet_id=288, star_trace_count=5)
        self.assertFalse(plan5["canApply"])
        self.assertIn("仅有 4 条可激活普通星迹线", plan5["items"][0]["blockedReason"])

    def test_plan_evotype3_prefers_owned_prereq_inherit(self):
        meta = {165: dict(META[165], evoType=3, directNew=True)}
        plan = self.mod.plan_items([165], meta, EVO, snap(self.pets, cn="2:900"))
        self.assertTrue(plan["canApply"], plan["errors"])
        row = plan["items"][0]
        self.assertEqual(row["action"], "exchange_then_evolve")
        self.assertFalse(row["directNew"])
        self.assertEqual(row["exchangeTypeLabel"], "新获得或进化")
        self.assertEqual(row["pi"], 101)
        self.assertEqual(row["predRaceId"], 5493)
        self.assertEqual(row["ri"], 6623)
        self.assertIn(5493, row.get("prereqRaces") or [])

        pets = self.pets + [{"id": 303, "raceId": 5418, "name": "[神运]神拾忆梦·弥梦离", "level": 1, "bag": "pack"}]
        raw = snap(pets, cn="2:1111")
        raw["exchangeRaw"]["bi162"] = {"pv": {"pl": [{}, {}, {}]}, "tl": 0}
        choice = self.mod.plan_items([162], META, EVO, raw, choice_race=6531)
        self.assertTrue(choice["canApply"], choice["errors"])
        crow = choice["items"][0]
        self.assertFalse(crow["directNew"])
        self.assertEqual(crow["pi"], 303)
        self.assertEqual(crow["ri"], 6531)
        js_inherit = self.mod.build_exchange_js(crow, 8000, 1050)
        self.assertIn('"directNew":false', js_inherit)
        self.assertIn('"predId":303', js_inherit)
        self.assertIn('"predRace":5418', js_inherit)
        self.assertEqual(crow.get("targetDirectNew"), True)
        self.assertIsNone(self.mod.validate_evolve_row(crow))

    def test_plan_petopen_direct_new_without_prereq(self):
        meta = {165: dict(META[165], evoType=3, directNew=True)}
        plan = self.mod.plan_items([165], meta, EVO, snap([], cn="2:900"))
        self.assertTrue(plan["canApply"], plan["errors"])
        row = plan["items"][0]
        self.assertEqual(row["action"], "exchange_then_evolve")
        self.assertTrue(row["directNew"])
        self.assertEqual(row["exchangeTypeLabel"], "新获得或进化")
        self.assertEqual(row["pi"], -1)
        self.assertEqual(row["ri"], 6623)
        self.assertEqual(row["evi"], 712)

    def test_plan_petgain_direct(self):
        plan = self.mod.plan_items([185], META, EVO, snap(self.pets))
        self.assertTrue(plan["canApply"])
        self.assertEqual(plan["items"][0]["action"], "exchange")
        self.assertEqual(plan["items"][0]["raceId"], 7011)

    def test_plan_full_pack_blocks_warehouse_move(self):
        plan = self.mod.plan_items([172], META, EVO, snap(self.pets, pack_count=20, capacity=20))
        self.assertFalse(plan["canApply"])
        self.assertIn("背包已满", plan["items"][0]["blockedReason"])

    def test_load_evo_config_entries_and_plain(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "evo.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"entries": EVO}, f)
            self.assertEqual(self.mod.load_evo_config(p)["6623"]["cmdEvoId"], 712)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(EVO, f)
            self.assertEqual(self.mod.load_evo_config(p)["7123"]["cmdEvoId"], 787)


    def test_plan_goods_batchmaterial_and_limit(self):
        goods = self.mod.load_goods_meta()
        self.assertEqual(sorted(goods), [147, 148, 149, 150, 151, 152, 153, 154, 155, 163])
        self.assertEqual(goods[152]["priorityRank"], 1)
        self.assertIn("禁止兑换金币", goods[155]["forbiddenReason"])
        self.assertIn("禁止兑换皮肤碎片", goods[163]["forbiddenReason"])
        raw = snap(self.pets, cn="1:10#2:90")
        raw["exchangeRaw"]["bi163"] = {"tl": 0}
        plan_skin = self.mod.plan_items([163], META, EVO, raw, goods, qty=2)
        self.assertFalse(plan_skin["canApply"])
        self.assertIn("禁止兑换皮肤碎片", plan_skin["items"][0]["blockedReason"])
        self.assertIn("禁止兑换皮肤碎片", " ".join(plan_skin["errors"]))
        goods_open = {k: dict(v) for k, v in goods.items()}
        goods_open[163].pop("forbiddenReason", None)
        plan = self.mod.plan_items([163], META, EVO, raw, goods_open, qty=2)
        self.assertTrue(plan["canApply"])
        row = plan["items"][0]
        self.assertEqual(row["kind"], "BatchMaterial")
        self.assertEqual(row["qty"], 2)
        self.assertEqual(row["costTotal"], 60)
        self.assertEqual(row["grant"], {"type": 4, "id": 3063, "num": 1})
        raw["exchangeRaw"]["bi163"] = {"tl": 99}
        plan2 = self.mod.plan_items([163], META, EVO, raw, goods_open, qty=2)
        self.assertFalse(plan2["canApply"])
        self.assertIn("超过本期限购", plan2["items"][0]["blockedReason"])
        raw["exchangeRaw"]["bi155"] = {"tl": 0}
        raw["exchangeRaw"]["cn"] = "1:100#2:90"
        plan_gold = self.mod.plan_items([155], META, EVO, raw, goods, qty=3)
        self.assertFalse(plan_gold["canApply"])
        self.assertIn("禁止兑换金币", plan_gold["items"][0]["blockedReason"])
        self.assertIn("禁止兑换金币", " ".join(plan_gold["errors"]))

    def test_plan_common_enhance_requires_target_and_prechecks(self):
        goods = self.mod.load_goods_meta()
        pets = [{"id": 501, "raceId": 7266, "name": "[灵初]奇迹光衍·诺亚", "level": 120, "bag": "pack"}]
        raw = snap(pets, cn="1:1000#2:0")
        raw["exchangeRaw"]["bi147"] = {"tl": 0}
        plan = self.mod.plan_items([147], META, EVO, raw, goods)
        self.assertFalse(plan["canApply"])
        self.assertIn("必须指定 --pet-id 或 --pet-race", plan["items"][0]["blockedReason"])
        plan2 = self.mod.plan_items([147], META, EVO, raw, goods, target_pet_race=7266)
        self.assertTrue(plan2["canApply"])
        row = plan2["items"][0]
        self.assertEqual(row["kind"], "CommonEnhancePrize")
        self.assertEqual(row["comboType"], "11")
        self.assertEqual(row["pet"]["id"], 501)
        plan3 = self.mod.plan_items([147], META, EVO, raw, goods, target_pet_race=9999)
        self.assertFalse(plan3["canApply"])
        self.assertIn("不在该商品候选列表内", plan3["items"][0]["blockedReason"])
        wh = [{"id": 502, "raceId": 7266, "name": "[灵初]奇迹光衍·诺亚", "level": 120, "bag": "vip"}]
        raw_wh = snap(wh, cn="1:1000#2:0")
        raw_wh["exchangeRaw"]["bi147"] = {"tl": 0}
        plan_wh = self.mod.plan_items([147], META, EVO, raw_wh, goods, target_pet_id=502)
        self.assertIn("在仓库", plan_wh["items"][0]["blockedReason"])
        maxed = [{"id": 503, "raceId": 7266, "name": "满配", "level": 120, "bag": "pack",
                  "reachCombo": {"11": True}}]
        raw_max = snap(maxed, cn="1:1000#2:0")
        raw_max["exchangeRaw"]["bi147"] = {"tl": 0}
        plan_max = self.mod.plan_items([147], META, EVO, raw_max, goods, target_pet_id=503)
        self.assertFalse(plan_max["canApply"])
        self.assertIn("已达到该养成组合", plan_max["items"][0]["blockedReason"])
        # 候选列表与官方配置一致，且 Qty 对强化商品只能为 1
        plan_qty = self.mod.plan_items([147], META, EVO, raw, goods, target_pet_race=7266, qty=2)
        self.assertFalse(plan_qty["canApply"])
        self.assertIn("只能兑换 1 个", plan_qty["items"][0]["blockedReason"])

    def test_js_builders_goods_include_payload(self):
        goods = self.mod.load_goods_meta()
        goods_open = {k: dict(v) for k, v in goods.items()}
        goods_open[163].pop("forbiddenReason", None)
        raw = snap(self.pets, cn="1:10#2:60")
        raw["exchangeRaw"]["bi163"] = {"tl": 0}
        row = self.mod.plan_items([163], META, EVO, raw, goods_open, qty=2)["items"][0]
        js = self.mod.build_exchange_js(row, 8000, 1050)
        self.assertIn('"kind":"BatchMaterial"', js)
        self.assertIn('"qty":2', js)
        self.assertIn('"grant":{"type":4,"id":3063,"num":1}', js)
        row2 = self.mod.plan_items([147], META, EVO,
                                   snap([{"id": 501, "raceId": 7266, "name": "诺亚", "bag": "pack"}], cn="1:1000#2:0"),
                                   goods, target_pet_race=7266)["items"][0]
        js2 = self.mod.build_exchange_js(row2, 8000, 1050)
        self.assertIn('"kind":"CommonEnhancePrize"', js2)
        self.assertIn('"comboType":"11"', js2)
        self.assertIn('"petId":501', js2)
        self.assertIn('"petRace":7266', js2)
        read_js = self.mod.build_read_js(8000)
        self.assertIn('"combos":["11","91","31","41","92","34","44","84"]', read_js)

    def test_js_builders_redstar_payload_and_block(self):
        goods = self.mod.load_goods_meta()
        race = int(goods[152]["candidates"][0])
        pet_no_plan = [{"id": 601, "raceId": race, "name": "红星测试", "level": 120, "bag": "pack",
                        "redStarPlan": None}]
        raw0 = snap(pet_no_plan, cn="1:1000#2:0")
        plan0 = self.mod.plan_items([152], META, EVO, raw0, goods, target_pet_id=601)
        self.assertFalse(plan0["canApply"])
        self.assertIn("未找到可装备的官方推荐红星", plan0["items"][0]["blockedReason"])
        self.assertIsNone(self.mod.strengthen_precheck(
            {"redStarPlan": {"slot": 0, "defineId": 66, "name": "气贯星河"}}, "34"))
        self.assertIsNotNone(self.mod.strengthen_precheck({"redStarPlan": {"slot": -1, "defineId": 66}}, "34"))
        pet_ready = [{"id": 602, "raceId": race, "name": "红星就绪", "level": 120, "bag": "pack",
                      "redStarPlan": {"slot": 1, "defineId": 70, "name": "神圣命魂", "gain": 150}}]
        raw1 = snap(pet_ready, cn="1:1000#2:0")
        raw1["exchangeRaw"]["bi152"] = {"tl": 0}
        plan1 = self.mod.plan_items([152], META, EVO, raw1, goods, target_pet_id=602)
        self.assertTrue(plan1["canApply"])
        js = self.mod.build_exchange_js(plan1["items"][0], 8000, 1050)
        self.assertIn('"comboType":"34"', js)
        self.assertIn('"starSlot":1', js)
        self.assertIn('"starDefine":70', js)
        self.assertIn("payload.si = slot", js)
        self.assertIn("payload.di = defineId", js)
        self.assertIn("matching.length === 1 ? matching[0].index : -1", js)
        self.assertIn("onlyIndex >= 0 && s.index !== onlyIndex", js)

    def test_js_builders_astrolabe_chain_payload_and_block(self):
        goods = self.mod.load_goods_meta()
        race = int(goods[154]["candidates"][0])
        chain = lambda idx, junior_lit, senior_lit, exclusive=False: {
            "index": idx,
            "slots": [
                {"index": 0, "defineId": 1, "isLighted": junior_lit, "isExclusive": False,
                 "isJunior": True, "isSenior": False, "isTBD": False},
                {"index": 1, "defineId": 350, "isLighted": senior_lit, "isExclusive": exclusive,
                 "isJunior": False, "isSenior": True, "isTBD": False},
            ] if not exclusive else [
                {"index": 0, "defineId": 391, "isLighted": senior_lit, "isExclusive": True,
                 "isJunior": False, "isSenior": True, "isTBD": False},
            ],
        }
        pet_ready = [{"id": 701, "raceId": race, "name": "星迹测试", "level": 120, "bag": "pack",
                      "astrolabeChains": [{"index": 0, "slots": []}, chain(1, False, False),
                                          chain(5, False, False, exclusive=True)]}]
        raw = snap(pet_ready, cn="1:1000#2:0")
        raw["exchangeRaw"]["bi154"] = {"tl": 0}
        plan = self.mod.plan_items([154], META, EVO, raw, goods, target_pet_id=701)
        self.assertTrue(plan["canApply"])
        row = plan["items"][0]
        self.assertEqual(row["pet"]["starChainPlan"], {"chainIndex": 1})
        js = self.mod.build_exchange_js(row, 8000, 1050)
        self.assertIn('"comboType":"84"', js)
        self.assertIn('"chainIndex":1', js)
        self.assertIn("payload.i = chainIndex", js)
        self.assertIn("astrolabeChainPlan", js)
        read_js = self.mod.build_read_js(8000)
        self.assertIn("astrolabeChains", read_js)
        self.assertIn("isJunior", read_js)
        self.assertEqual(self.mod.pick_astrolabe_chain(pet_ready[0]), {"chainIndex": 1})
        # 只有专属星迹未亮，普通星迹线已全部点亮：不可用 combo84
        pet_lit = [{"id": 702, "raceId": race, "name": "星迹已满", "bag": "pack",
                    "astrolabeChains": [chain(1, True, True), chain(5, False, False, exclusive=True)]}]
        raw_lit = snap(pet_lit, cn="1:1000#2:0")
        raw_lit["exchangeRaw"]["bi154"] = {"tl": 0}
        plan_lit = self.mod.plan_items([154], META, EVO, raw_lit, goods, target_pet_id=702)
        self.assertFalse(plan_lit["canApply"])
        self.assertIn("没有可激活的普通星迹线", plan_lit["items"][0]["blockedReason"])
        self.assertIsNone(self.mod.pick_astrolabe_chain(pet_lit[0]))
        # 内圈已亮、外圈未亮时客户端会走 combo82，不是 combo84
        pet_half = [{"id": 703, "raceId": race, "name": "半条", "bag": "pack",
                     "astrolabeChains": [chain(1, True, False)]}]
        self.assertIsNotNone(self.mod.strengthen_precheck(pet_half[0], "84"))
        self.assertIsNone(self.mod.strengthen_precheck(pet_ready[0], "84"))

    def test_js_builders_include_gate_payload(self):
        ex = self.mod.build_exchange_js(META[165], 8000, 1050)
        self.assertIn('"index":165', ex)
        self.assertIn("1008_20260313_es_1", ex)
        self.assertIn("strictFlag(pv.pg", ex)
        ev = self.mod.build_evolve_js(101, 5493, 6623, 712, 8000, 1050)
        self.assertIn('"predRace":5493', ev)
        self.assertIn('"evi":712', ev)
        self.assertIn("1022_1", ev)

    def test_apply_requires_task_and_user_said(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.json")
            proc = subprocess.run([sys.executable, SCRIPT, "--items", "165", "--apply", "--out", out],
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("--user-said", proc.stderr + proc.stdout)
            proc2 = subprocess.run([sys.executable, SCRIPT, "--items", "165", "--apply",
                                    "--user-said", "可以", "--out", out], capture_output=True, text=True)
            self.assertNotEqual(proc2.returncode, 0)
            self.assertIn("--task", proc2.stderr + proc2.stdout)

    def test_batch_pet_ids_validation(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.json")
            p1 = subprocess.run([sys.executable, SCRIPT, "--items", "154", "--pet-ids", "1,2", "--pet-id", "3", "--out", out],
                                capture_output=True, text=True)
            self.assertNotEqual(p1.returncode, 0)
            self.assertIn("--pet-ids 不能与 --pet-id/--pet-race 同时使用", p1.stderr + p1.stdout)
            p2 = subprocess.run([sys.executable, SCRIPT, "--items", "151,152", "--pet-ids", "1,2", "--out", out],
                                capture_output=True, text=True)
            self.assertNotEqual(p2.returncode, 0)
            self.assertIn("--pet-ids 批量模式一次只能指定一个 --items 商品", p2.stderr + p2.stdout)

    def test_dirty_worktree_files_blocks_mixed_command(self):
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["git", "init", "-q"], cwd=td, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=td, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=td, check=True)
            p = os.path.join(td, "a.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("a\n")
            subprocess.run(["git", "add", "a.txt"], cwd=td, check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=td, check=True)
            self.assertEqual(self.mod.dirty_worktree_files(td), [])
            with open(p, "w", encoding="utf-8") as f:
                f.write("b\n")
            self.assertTrue(any("a.txt" in x for x in self.mod.dirty_worktree_files(td)))

    def test_postwrite_refresh_status_and_strict_exit(self):
        ok_result = {"ownedRefreshAfter": {"ok": True, "source": "postwrite"}}
        fields = self.mod.attach_refresh_status(ok_result, True, True)
        self.assertEqual(fields, {
            "ownedRefreshAfter": {"ok": True, "source": "postwrite"},
            "cacheStale": False, "warnings": [], "strictRefresh": True,
        })
        bad_result = {"ownedRefreshAfter": {"ok": False, "error": "timeout"}}
        fields = self.mod.attach_refresh_status(bad_result, True, True)
        self.assertTrue(fields["cacheStale"])
        self.assertTrue(bad_result["cacheStale"])
        self.assertEqual(fields["warnings"], ["写后拥有缓存刷新失败：timeout"])
        ro_result = {"ownedRefreshAfter": None}
        fields = self.mod.attach_refresh_status(ro_result, False, True)
        self.assertFalse(fields["cacheStale"])
        self.assertEqual(fields["warnings"], [])
        self.assertEqual(self.mod.result_exit_code(True, True, False), 0)
        self.assertEqual(self.mod.result_exit_code(True, True, True), 3)
        self.assertEqual(self.mod.result_exit_code(False, True, True), 2)
        self.assertEqual(self.mod.result_exit_code(True, False, True), 0)

    def test_write_response_classification_and_counts(self):
        ex = self.mod.build_exchange_js(META[165], 8000, 1050)
        ev = self.mod.build_evolve_js(101, 5493, 6623, 712, 8000, 1050)
        for js in (ex, ev):
            self.assertIn("classifyWriteResp", js)
            self.assertIn("r.$ !== undefined", js)
            self.assertIn("writeAttempted", js)
            self.assertIn("writeOk", js)
            self.assertIn("ambiguousWrite", js)
            self.assertIn("写请求回包不确定（", js)
            self.assertIn("out.errors.length > 0", js)
            self.assertNotIn("if (!respOk(resp)) out.errors.push", js)
        with open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_apply.py"), encoding="utf-8") as fh:
            src = fh.read()
        with open(os.path.join(ROOT, "aoqi", "exchange", "reback_exchange_templates.py"), encoding="utf-8") as fh:
            src += fh.read()
        self.assertIn('result["writeAttempted"]', src)
        self.assertIn('result["ambiguousWrite"]', src)
        self.assertIn('"writeAttempted": write_attempted', src)
        self.assertIn('o["ambiguousWrite"]', src)
        self.assertIn('out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;', src)
        self.assertIn('write_uncertainty_warnings(write_counts)', src)
        self.assertIn('result["ambiguousPendingWrite"]', src)
        self.assertIn('result["verifiedByReadback"]', src)

    def test_execute_plan_midway_guard_failure_preserves_outcomes(self):
        from types import SimpleNamespace
        mod = self.mod
        row1 = {"index": 165, "name": "测试商品", "kind": "BatchMaterial",
                "exchangeType": "BatchMaterial", "qty": 1, "shopState": {"tl": 0}, "action": "exchange"}
        row2 = dict(row1, index=166, name="第二商品")
        snapshot = {"ok": True, "errors": [], "pets": [], "packCount": 0, "capacity": 20,
                    "exchangeRaw": {"bi165": {"tl": 0}, "bi166": {"tl": 0}}}

        class FakeClient:
            def eval(self, js):
                if js == "EXCHANGE":
                    return {"ok": True, "errors": []}
                if js == "READ":
                    return {"ok": True, "errors": [], "pets": [],
                            "exchangeRaw": {"bi165": {"tl": 1}, "bi166": {"tl": 0}}}
                raise AssertionError(js)

        guard_calls = []

        def fake_guard(task, surface):
            guard_calls.append(surface)
            if surface.startswith("兑换：第二商品"):
                raise SystemExit("操作门禁未通过（兑换：第二商品）：选项未确认")

        refresh = SimpleNamespace(
            refresh_owned_from_snapshot=lambda *a, **k: {"ok": True},
            require_refresh_ok=lambda *a, **k: None,
            RefreshError=RuntimeError,
        )
        args = SimpleNamespace(apply=True, task="task.json", owned_out="x",
                               wait_ms=1000, throttle_ms=0)
        orig = (mod.plan_items, mod.guard_step, mod.build_exchange_js, mod.build_read_js)
        mod.plan_items = lambda *a, **k: {"canApply": True, "items": [row1, row2]}
        mod.guard_step = fake_guard
        mod.build_exchange_js = lambda *a, **k: "EXCHANGE"
        mod.build_read_js = lambda *a, **k: "READ"
        try:
            _plan, _owned, apply_error, outcomes = mod.execute_plan_on_snapshot(
                FakeClient(), snapshot, [165, 166], {}, {}, {}, 0, 0, 1, args, refresh, "out.json")
        finally:
            (mod.plan_items, mod.guard_step, mod.build_exchange_js, mod.build_read_js) = orig
        self.assertEqual(len(outcomes), 2)
        self.assertTrue(outcomes[0]["verified"])
        self.assertEqual(outcomes[0]["exchange"], {"ok": True, "errors": []})
        self.assertIn("操作门禁未通过", outcomes[1]["errors"][0])
        self.assertIn("执行中断", outcomes[1]["errors"][0])
        self.assertTrue(apply_error and "第 166 项" in apply_error)
        self.assertEqual(guard_calls[:3], ["兑换：测试商品", "确定：测试商品兑换完成", "兑换：第二商品"])

    def test_execute_plan_guard_failure_after_exchange_keeps_write_result(self):
        from types import SimpleNamespace
        mod = self.mod
        row = {"index": 165, "name": "测试商品", "kind": "BatchMaterial",
               "exchangeType": "BatchMaterial", "qty": 1, "shopState": {"tl": 0}, "action": "exchange"}
        snapshot = {"ok": True, "errors": [], "pets": [], "packCount": 0, "capacity": 20,
                    "exchangeRaw": {"bi165": {"tl": 0}}}

        class FakeClient:
            def eval(self, js):
                if js == "EXCHANGE":
                    return {"ok": True, "errors": [], "r": 1}
                raise AssertionError(js)

        def fake_guard(task, surface):
            if surface.startswith("确定："):
                raise SystemExit("操作门禁未通过（确定：测试商品兑换完成）：缺少确认")

        refresh = SimpleNamespace(
            refresh_owned_from_snapshot=lambda *a, **k: {"ok": True},
            require_refresh_ok=lambda *a, **k: None,
            RefreshError=RuntimeError,
        )
        args = SimpleNamespace(apply=True, task="task.json", owned_out="x",
                               wait_ms=1000, throttle_ms=0)
        orig = (mod.plan_items, mod.guard_step, mod.build_exchange_js, mod.build_read_js)
        mod.plan_items = lambda *a, **k: {"canApply": True, "items": [row]}
        mod.guard_step = fake_guard
        mod.build_exchange_js = lambda *a, **k: "EXCHANGE"
        mod.build_read_js = lambda *a, **k: "READ"
        try:
            _plan, _owned, apply_error, outcomes = mod.execute_plan_on_snapshot(
                FakeClient(), snapshot, [165], {}, {}, {}, 0, 0, 1, args, refresh, "out.json")
        finally:
            (mod.plan_items, mod.guard_step, mod.build_exchange_js, mod.build_read_js) = orig
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]["exchange"], {"ok": True, "errors": [], "r": 1})
        self.assertFalse(outcomes[0]["verified"])
        self.assertIn("操作门禁未通过", outcomes[0]["errors"][0])
        self.assertTrue(apply_error and "第 165 项" in apply_error)

    def test_execute_plan_direct_new_forces_pred_race_zero_and_preflight(self):
        from types import SimpleNamespace
        mod = self.mod

        def make_row(**kw):
            row = {"index": 165, "name": "测试直接新获得", "kind": "Choice",
                   "targetExchangeType": "PetOpen", "exchangeType": "Choice",
                   "qty": 1, "cost": 300, "shopState": {"tl": 0},
                   "action": "exchange_then_evolve", "directNew": True, "pi": -1,
                   "ri": 7001, "raceId": 7001, "evi": 1022, "prereqRaces": [5289],
                   "predRaceId": 5289, "prereqRaceId": 5289, "needsMoveToBag": False}
            row.update(kw)
            return row

        snapshot = {"ok": True, "errors": [], "pets": [], "packCount": 0, "capacity": 20,
                    "exchangeRaw": {"bi165": {"tl": 0}}}

        class FakeClient:
            def __init__(self):
                self.calls = []

            def eval(self, js):
                self.calls.append(js)
                if js == "EXCHANGE":
                    return {"ok": True, "errors": []}
                if js == "EVOLVE":
                    return {"ok": True, "errors": []}
                raise AssertionError(js)

        refresh = SimpleNamespace(
            refresh_owned_from_snapshot=lambda *a, **k: {"ok": True},
            require_refresh_ok=lambda *a, **k: None,
            RefreshError=RuntimeError,
        )
        args = SimpleNamespace(apply=True, task="task.json", owned_out="x",
                               wait_ms=1000, throttle_ms=0)
        captured = []
        guards = []
        orig = (mod.plan_items, mod.guard_step, mod.build_exchange_js,
                mod.build_evolve_js, mod.build_move_js, mod.build_read_js)
        try:
            mod.plan_items = lambda *a, **k: {"canApply": True, "items": [make_row()]}
            mod.guard_step = lambda task, surface: guards.append(surface)
            mod.build_exchange_js = lambda *a, **k: "EXCHANGE"
            mod.build_evolve_js = lambda pi, pred_race, ri, evi, wait, thr, **k: (
                captured.append((pi, pred_race, ri, evi, k.get("ch"))) or "EVOLVE")
            mod.build_move_js = lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应取回"))
            mod.build_read_js = lambda *a, **k: "READ"
            client = FakeClient()
            _p, _o, err, outcomes = mod.execute_plan_on_snapshot(
                client, snapshot, [165], {}, {}, {}, 0, 0, 1, args, refresh, "out.json")
            self.assertIsNone(err)
            self.assertEqual(captured, [(-1, 0, 7001, 1022, 0)])
            self.assertEqual(client.calls, ["EXCHANGE", "EVOLVE"])
            self.assertTrue(outcomes[0]["verified"])
            self.assertNotIn("partialState", outcomes[0])

            # 写前校验失败：不得发送兑换，零写入，无部分成功标记
            mod.plan_items = lambda *a, **k: {"canApply": True,
                                               "items": [make_row(evi=0)]}
            mod.build_evolve_js = orig[3]
            client2 = FakeClient()
            guards2 = []
            mod.guard_step = lambda task, surface: guards2.append(surface)
            _p, _o, err2, outcomes2 = mod.execute_plan_on_snapshot(
                client2, snapshot, [165], {}, {}, {}, 0, 0, 1, args, refresh, "out.json")
            self.assertEqual(client2.calls, [])
            self.assertEqual(guards2, [])
            self.assertIn("写前进化负载校验失败", outcomes2[0]["errors"][0])
            self.assertNotIn("partialState", outcomes2[0])

            # 兑换成功但进化前门禁失败：保留兑换结果并结构化提示恢复路径
            mod.plan_items = lambda *a, **k: {"canApply": True, "items": [make_row()]}
            def stop_after_exchange(task, surface):
                if surface.startswith("确定："):
                    raise SystemExit("操作门禁未通过（确定）：缺少确认")
            mod.guard_step = stop_after_exchange
            mod.build_evolve_js = lambda *a, **k: "EVOLVE"
            client3 = FakeClient()
            _p, _o, err3, outcomes3 = mod.execute_plan_on_snapshot(
                client3, snapshot, [165], {}, {}, {}, 0, 0, 1, args, refresh, "out.json")
            self.assertEqual(client3.calls, ["EXCHANGE"])
            partial = outcomes3[0].get("partialState")
            self.assertEqual(partial["stage"], "exchange_ok_evolve_pending")
            self.assertEqual(partial["raceId"], 7001)
            self.assertEqual(partial["recoveryScript"], "scripts/aoqi-pet-evo.py")
            self.assertEqual(partial["recoveryArgs"], ["--ri", "7001"])
            self.assertTrue(err3 and "第 165 项" in err3)
        finally:
            (mod.plan_items, mod.guard_step, mod.build_exchange_js,
             mod.build_evolve_js, mod.build_move_js, mod.build_read_js) = orig

    def test_item_target_suffix_includes_confirmed_target_name(self):
        row = {"kind": "CommonEnhancePrize", "pet": {"name": "[灵初]溯游忆梦·弥梦离", "raceId": 6531}}
        self.assertEqual(self.mod.item_target_suffix(row), "→[灵初]溯游忆梦·弥梦离[6531]")
        self.assertEqual(self.mod.item_target_suffix({"kind": "Choice", "pet": {"name": "x", "raceId": 1}}), "")

    def test_load_evo_config_rejects_corrupt_and_bad_entries(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "evo.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write("{broken")
            with self.assertRaises(SystemExit) as ctx:
                self.mod.load_evo_config(p)
            self.assertIn("读取失败", str(ctx.exception))
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"entries": {"1": "bad"}}, f)
            with self.assertRaises(SystemExit) as ctx:
                self.mod.load_evo_config(p)
            self.assertIn("必须是对象", str(ctx.exception))

    def test_malformed_snapshot_and_shop_payload_rejected(self):
        with self.assertRaises(ValueError):
            self.mod.parse_currencies({"cn": "1:0#bad"})
        with self.assertRaises(ValueError):
            self.mod.parse_currencies({"cn": "1:0#2:x"})
        with self.assertRaises(ValueError):
            self.mod.item_state({"bi165": {"pv": {"pl": ["bad"]}}}, 165)
        with self.assertRaises(ValueError):
            self.mod.item_state({"bi165": {"pv": {"pg": "yes"}}}, 165)
        bad_pets = snap(["bad"])
        plan = self.mod.plan_items([165], META, EVO, bad_pets)
        self.assertFalse(plan["canApply"])
        self.assertIn("兑换快照记录非法", plan["errors"][0])
        plan2 = self.mod.plan_items([165], META, EVO, snap(self.pets, cn="bad"))
        self.assertFalse(plan2["canApply"])
        self.assertIn("兑换快照记录非法", plan2["errors"][0])
        raw = snap(self.pets)
        raw["pets"] = [{"id": 101, "raceId": "bad"}]
        plan3 = self.mod.plan_items([165], META, EVO, raw)
        self.assertFalse(plan3["canApply"])
        self.assertIn("pets[0].raceId", plan3["errors"][0])
        read_js = self.mod.build_read_js(8000)
        self.assertIn("精灵记录非法", read_js)
        self.assertNotIn("if (rec.id && rec.raceId) out.pets.push(rec)", read_js)
        self.assertIn("warehouse 返回不是数组", read_js)
        summary = self.mod.snapshot_summary({"ok": True, "pets": ["bad"], "errors": []})
        self.assertFalse(summary["ok"])
        self.assertIn("pets 记录非法", summary["errors"][0])
        ex_js = self.mod.build_exchange_js(META[165], 8000, 1050)
        self.assertIn("warehouse 返回不是数组", ex_js)
        self.assertIn("pack 返回不是数组", ex_js)
        self.assertIn("strictFlag(pv.pg", ex_js)

    def test_official_activity_config_freshness_gate_blocks_stale_candidate_list(self):
        goods = self.mod.load_goods_meta()
        cands = list(goods[154]["candidates"])

        def make_js(candidate_list):
            simple = "CommonEnhancePrize,-1,1792,84," + "#".join(str(x) for x in candidate_list)
            return ("var l={};l.ArrayData=[{index:154,showId:154,tabId:1,"
                    "basicDescription:\"指定精灵满1条星迹\",simpleParams:\"" + simple + "\","
                    "daibi:\"1:80\",limit:\"6:32\",lvFlag:\"NewBack30Day$4\",flag1:\"\",flag2:\"\"}];")

        with tempfile.TemporaryDirectory() as td:
            fresh = os.path.join(td, "fresh.js")
            with open(fresh, "w", encoding="utf-8") as f:
                f.write(make_js(cands))
            ok = self.mod.check_official_activity_config(None, [154], {}, goods, fresh)
            self.assertTrue(ok["ok"], ok)
            self.assertEqual(ok["checked"], 1)

            # 旧配置曾包含 6547（金玉），当前官方配置已移除；静态表若仍按旧名单必须被拦下。
            stale = os.path.join(td, "stale.js")
            with open(stale, "w", encoding="utf-8") as f:
                f.write(make_js(cands + [6547]))
            bad = self.mod.check_official_activity_config(None, [154], {}, goods, stale)
            self.assertFalse(bad["ok"])
            self.assertTrue(any("154 candidates" in x for x in bad["mismatches"]), bad)
            self.assertIn("已阻止预览/兑换", bad.get("error", ""))

            class FakeClient:
                def eval(self, _js):
                    return {"files": {"https://example.test/r2026tab4dailytask~live.js": make_js(cands)}}
            live = self.mod.check_official_activity_config(FakeClient(), [154], {}, goods, None)
            self.assertTrue(live["ok"], live)
            self.assertEqual(live["mode"], "live-h5")

            missing = self.mod.check_official_activity_config(
                None, [154], {}, {}, fresh)
            self.assertFalse(missing["ok"])
            self.assertTrue(any("未在仓库静态配置中" in x for x in missing["mismatches"]), missing)

    def test_out_must_be_outside_repo(self):
        out = os.path.join(ROOT, "should-not-write.json")
        proc = subprocess.run([sys.executable, SCRIPT, "--items", "165", "--out", out],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
