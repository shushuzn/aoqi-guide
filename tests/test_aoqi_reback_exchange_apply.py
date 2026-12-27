import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-reback-exchange-apply.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_reback_exchange_apply_t", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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
          "exchangeType": "Choice", "exchangeTypeLabel": "任选", "options": []},
}
EVO = {
    "6623": {"raceId": 6623, "cmdEvoId": 712, "requiredRaces": [5493]},
    "7123": {"raceId": 7123, "cmdEvoId": 787, "requiredRaces": [7115]},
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
        self.assertEqual(self.mod.item_state(raw, 165), {"pg": False, "po": True, "claimed": True, "tl": 1})
        self.assertEqual(self.mod.item_state(raw, 172), {"pg": False, "po": False, "claimed": False, "tl": 0})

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

    def test_plan_budget_cumulative_and_choice_unsupported(self):
        plan = self.mod.plan_items([165, 172], META, EVO, snap(self.pets, cn="2:600"))
        self.assertFalse(plan["canApply"])
        self.assertEqual(plan["items"][0]["action"], "exchange_then_evolve")
        self.assertEqual(plan["items"][1]["action"], "blocked")
        self.assertIn("余额不足", plan["items"][1]["blockedReason"])
        plan_choice = self.mod.plan_items([162], META, EVO, snap(self.pets))
        self.assertFalse(plan_choice["canApply"])
        self.assertIn("不支持的兑换类型", plan_choice["items"][0]["blockedReason"])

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

    def test_js_builders_include_gate_payload(self):
        ex = self.mod.build_exchange_js(META[165], 8000, 1050)
        self.assertIn('"index":165', ex)
        self.assertIn("1008_20260313_es_1", ex)
        self.assertIn("pv.pg || pv.po", ex)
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

    def test_out_must_be_outside_repo(self):
        out = os.path.join(ROOT, "should-not-write.json")
        proc = subprocess.run([sys.executable, SCRIPT, "--items", "165", "--out", out],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
