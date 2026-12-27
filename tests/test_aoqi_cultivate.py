#!/usr/bin/env python3
"""aoqi-cultivate.py 的目标等级、预览阻断与写入回读逻辑离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-cultivate.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivate_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeClient:
    """最小接口客户端：按方法名返回固定结构，并记录写调用。"""

    def __init__(self, pet=None, exp_pool=1000, exp_table=None, exp_fruits=None):
        self.pet = dict(pet or {})
        self.exp_pool = exp_pool
        self.exp_table = dict(exp_table or {})
        self.exp_fruits = dict(exp_fruits or {})
        self.calls = []

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetExpPoolService", "getInfo"):
            return {"ok": True, "kind": "callback"}
        if (service, method) == ("PetExpPoolService", "getMyExp"):
            return {"ok": True, "value": self.exp_pool}
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [dict(self.pet)]}
        if (service, method) == ("PetDataService", "getPetExpByRaceIdAndLevel"):
            return {"ok": True, "value": self.exp_table.get(args[1], 0)}
        if (service, method) == ("PetExpPoolService", "levelUp"):
            kind = args[1]
            cur = self.exp_table.get(self.pet["level"], 0)
            mod = load_mod()
            target = mod.compute_target_level(self.pet["level"], kind)
            cost = max(0, self.exp_table.get(target, 0) - cur)
            self.pet["level"] = target
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 100
            self.exp_pool -= cost
            return {"ok": True, "kind": "callback", "callbackArgs": [[]]}
        if (service, method) == ("PetExpPoolService", "switchExp"):
            catalog = {x["id"]: x["switchExp"] for x in load_mod().load_experience_fruit_catalog()}
            gain = 0
            for part in str(args[0]).split("#"):
                if not part:
                    continue
                iid, cnt = (int(x) for x in part.split(":", 1))
                if cnt > self.exp_fruits.get(iid, 0):
                    return {"ok": True, "error": "insufficient fruit", "kind": "callback"}
                self.exp_fruits[iid] = self.exp_fruits.get(iid, 0) - cnt
                gain += cnt * catalog[iid]
            self.exp_pool += gain
            return {"ok": True, "kind": "callback", "callbackArgs": [[]]}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "getMyMaterilaById" in js:
            import re
            ids = [int(x) for x in re.findall(r'"id":(\d+)', js)]
            return {"ok": True, "errors": [], "items": [
                {"id": i, "name": "", "count": self.exp_fruits.get(i, 0)} for i in ids]}
        return {"ok": False, "error": "unexpected eval"}


class FakeTalentClient:
    """最小天赋培养接口客户端：模拟只读查询与 XT 天赋培养响应。"""

    def __init__(self, pet=None, gold=20000, dtc=4, reject_code=None):
        self.pet = dict(pet or {})
        self.gold = gold
        self.dtc = dtc
        self.reject_code = reject_code
        self.calls = []
        self.xt_writes = 0

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [dict(self.pet)]}
        if (service, method) == ("MoneyService", "getMoneyByMoneytpye"):
            return {"ok": True, "value": self.gold}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "2_1_15_0" in js:
            return {"ok": True, "params": {"dtc": self.dtc}}
        if "2_1_14" in js:
            self.xt_writes += 1
            if self.reject_code is not None:
                return {"ok": True, "params": {"r": self.reject_code}}
            self.pet["curGiftPower"] = int(self.pet.get("curGiftPower") or 0) + 5
            self.pet["giftDesc"] = "天赋变化后"
            self.gold -= 15000
            self.dtc += 1
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


class FakeStargodClient:
    """最小星神槽升级客户端：模拟只读查询与 2_4_2 响应。"""

    def __init__(self, pet=None, qty=10000, reject=False):
        self.pet = json.loads(json.dumps(pet or {}))
        self.qty = qty
        self.reject = reject
        self.calls = []
        self.xt_writes = 0

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) == ("StarGodItemService", "getMyItemQuantityById"):
            return {"ok": True, "value": self.qty}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "2_4_2" not in js:
            return {"ok": False, "error": "unexpected eval"}
        self.xt_writes += 1
        if self.reject:
            return {"ok": True, "params": {"r": 74}}
        import re
        slot_id = int(re.search(r'"slotId":\s*(\d+)', js).group(1))
        mode_type = int(re.search(r'"type":\s*(\d+)', js).group(1))
        slots = self.pet["starGod"]["slots"]
        slot = next(x for x in slots if x["index"] == slot_id)
        max_level = int(self.pet["dictData"]["stargodSlotMaxLevel"])
        before = int(slot["level"])
        target = max_level if mode_type == 2 else min(before + 1, max_level)
        cost = sum(load_mod().STARGOD_SLOT_UPGRADE_COST[before:target])
        slot["level"] = target
        self.qty -= cost
        self.pet["curStarGodPower"] = int(self.pet.get("curStarGodPower") or 0) + 100
        self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 100
        return {"ok": True, "params": {"r": 1}}


class FakeStargodWearClient:
    """最小星神穿戴/卸下客户端：模拟槽位、星神库存与 2_4_E/2_4_F。"""

    def __init__(self, slots=None, inventory=None, reject=False):
        self.slots = json.loads(json.dumps(slots if slots is not None else [
            {"index": 0, "state": 1, "available": True, "defineId": 10, "level": 2,
             "quality": 3, "changeable": False},
            {"index": 1, "state": 1, "available": True, "defineId": 0, "level": 1,
             "quality": 0, "changeable": False},
            {"index": 2, "state": 1, "available": True, "defineId": 67, "level": 1,
             "quality": 6, "changeable": False},
            {"index": 7, "state": 1, "available": True, "defineId": 79, "level": 1,
             "quality": 5, "changeable": True},
        ]))
        self.inventory = dict(inventory if inventory is not None else {
            10: 1, 79: 1, 66: 1, 67: 2, 68: 1, 70: 1, 71: 1, 75: 1,
        })
        self.infos = {
            10: {"name": "护体", "starGodType": 9, "quality": 3, "changeable": False},
            79: {"name": "万变金星", "starGodType": 24, "quality": 5, "changeable": True},
            66: {"name": "气贯星河", "starGodType": 4, "quality": 6, "changeable": False},
            67: {"name": "气贯星河二", "starGodType": 4, "quality": 6, "changeable": False},
            68: {"name": "低品护体", "starGodType": 9, "quality": 2, "changeable": False},
            70: {"name": "高品护体", "starGodType": 9, "quality": 5, "changeable": False},
            71: {"name": "禁忌星神", "starGodType": 5, "quality": 6, "changeable": False,
                 "jobBlocked": "exclusion", "orgName": "测试精灵"},
            75: {"name": "万变红星", "starGodType": 25, "quality": 6, "changeable": True},
        }
        self.reject = reject
        self.xt_writes = 0

    def _info(self, did):
        info = json.loads(json.dumps(self.infos.get(int(did), {})))
        info["defineId"] = int(did)
        return info

    def _slot(self, idx):
        return next((x for x in self.slots if int(x["index"]) == int(idx)), None)

    def call(self, service, method, *args, **kwargs):
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [{
                "id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 1000,
                "curStarGodPower": 500, "equipmentSlotVec": [], "starGodUniquePack": [],
                "starGod": {"slots": self.slots},
            }]}
        if (service, method) == ("StarGodItemService", "getMyItemQuantityById"):
            return {"ok": True, "value": int(self.inventory.get(int(args[0]), 0))}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        import re
        if "starGod.slots" in js and "getMyPetByPetId" in js and "2_4_" not in js:
            return json.loads(json.dumps(self.slots))
        if "getStarGodItemById" in js and "2_4_" not in js:
            cid = int(re.search(r"const id = (\d+);", js).group(1))
            return self._info(cid) if cid in self.infos else None
        if '"2_4_E"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 74}}
            si = int(re.search(r'"si":\s*(\d+)', js).group(1))
            sl = int(re.search(r'"sl":\s*(\d+)', js).group(1))
            slot = self._slot(sl)
            if slot is None or not slot.get("available") or self.inventory.get(si, 0) <= 0:
                return {"ok": True, "params": {"r": 2}}
            old = int(slot.get("defineId") or 0)
            self.inventory[si] -= 1
            if old > 0:
                self.inventory[old] = self.inventory.get(old, 0) + 1
            info = self.infos[si]
            slot["defineId"] = si
            slot["quality"] = info["quality"]
            slot["changeable"] = info["changeable"]
            slot["level"] = 1
            return {"ok": True, "params": {"r": 1}}
        if '"2_4_F"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 74}}
            sl = int(re.search(r'"sl":\s*(\d+)', js).group(1))
            slot = self._slot(sl)
            if slot is None or int(slot.get("defineId") or 0) <= 0 or slot.get("changeable"):
                return {"ok": True, "params": {"r": 2}}
            old = int(slot["defineId"])
            self.inventory[old] = self.inventory.get(old, 0) + 1
            slot["defineId"] = 0
            slot["quality"] = 0
            slot["level"] = 1
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


class FakeStarwheelClient:
    """最小星轮点亮客户端：模拟只读定义 / 材料查询与 2_42_1 响应。"""

    def __init__(self, pet=None, balances=None, reject=False):
        self.pet = json.loads(json.dumps(pet or {}))
        self.balances = dict(balances or {"8:33": 100000, "4:2076": 1000, "4:2078": 1000})
        self.reject = reject
        self.calls = []
        self.xt_writes = 0
        self.defines = {
            0: {"defineId": 0, "name": "星迹·核心", "lightUpCostMaterials": [], "battlePower": 700,
                "basicBuff": "全属性率+0.15", "twinkleBuff": ""},
            1: {"defineId": 1, "name": "星迹·连结", "lightUpCostMaterials": ["8:33:6000", "4:2076:100"],
                "battlePower": 210, "basicBuff": "全属性率+0.03", "twinkleBuff": ""},
            357: {"defineId": 357, "name": "星灵·生命",
                  "lightUpCostMaterials": ["8:33:4000", "4:2078:100"], "battlePower": 190,
                  "basicBuff": "全属性率+0.02", "twinkleBuff": "生命+20%"},
        }
        self.names = {"8:33": "金豆", "4:2076": "聚星石", "4:2078": "聚星精华"}

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) == ("AstrolabeService", "getTraceDefine"):
            define = self.defines.get(int(args[0]))
            return {"ok": True, "value": dict(define) if define else None}
        if (service, method) in (("MoneyService", "getMoneyByMoneytpye"),
                                 ("ItemService", "getMyItemQuantityById")):
            prefix = "8" if service == "MoneyService" else "4"
            return {"ok": True, "value": self.balances.get(f"{prefix}:{int(args[0])}", 0)}
        if (service, method) in (("MoneyService", "getMaterialById"),
                                 ("ItemService", "getMaterialById")):
            prefix = "8" if service == "MoneyService" else "4"
            key = f"{prefix}:{int(args[0])}"
            return {"ok": True, "value": {"id": int(args[0]), "name": self.names.get(key, "")}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "2_42_1" not in js:
            return {"ok": False, "error": "unexpected eval"}
        import re
        self.xt_writes += 1
        if self.reject:
            return {"ok": True, "params": {"r": 99}}
        chain_index = int(re.search(r'"i":\s*(\d+)', js).group(1))
        chain_parts = str(self.pet["petAstrolabeStr"]).split("|")
        slots = chain_parts[chain_index].split("#")
        lit = False
        for idx, slot in enumerate(slots):
            vals = slot.split(":")
            if len(vals) >= 2 and vals[1] == "0":
                vals[1] = "1"
                if len(vals) > 2:
                    vals[2] = "0"
                slots[idx] = ":".join(vals)
                define_id = int(vals[0])
                define = self.defines[define_id]
                for raw in define["lightUpCostMaterials"]:
                    mtype, mid, need = (int(x) for x in raw.split(":"))
                    self.balances[f"{mtype}:{mid}"] = self.balances.get(f"{mtype}:{mid}", 0) - need
                self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + int(define["battlePower"])
                lit = True
                break
        if not lit:
            return {"ok": True, "params": {"r": 0}}
        chain_parts[chain_index] = "#".join(slots)
        self.pet["petAstrolabeStr"] = "|".join(chain_parts)
        return {"ok": True, "params": {"r": 1}}


class FakeStarwheelExtraClient(FakeStarwheelClient):
    """补充星轮闪耀/突破：模拟 2_42_2 与 2_42_5。"""

    def __init__(self, pet=None, balances=None, reject=False):
        super().__init__(pet=pet, balances=balances or {"8:33": 100000, "4:2076": 1000,
                                                        "4:2078": 1000, "4:3194": 100}, reject=reject)
        self.names["4:3194"] = "星轮突破石"

    def eval(self, js):
        import re
        if '"2_42_2"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            pos = re.search(r'"pos":\s*"([^"]*)"', js).group(1)
            chains = {int(x) for x in pos.split(",") if x.strip()}
            mod = load_mod()
            state = mod.parse_pet_astrolabe_state(self.pet)
            nested = (self.pet.get("petAstrolabe") or {}).get("chains") or []
            senior_idx = {}
            for i, c in enumerate(nested):
                ci = int(c.get("index") if c.get("index") is not None else i)
                for j, tr in enumerate(c.get("slots") or []):
                    lt = ((tr.get("pos") or {}).get("locatedType") or {})
                    if lt.get("isSenior"):
                        senior_idx[ci] = j
                        tr["isTwinkled"] = ci in chains
            parts = []
            for c in state["chains"]:
                ci = int(c["index"])
                slots = c["slots"]
                for j, sl in enumerate(slots):
                    if j == senior_idx.get(ci) and ci in chains:
                        sl["isTwinkled"] = True
                    elif j == senior_idx.get(ci):
                        sl["isTwinkled"] = False
                parts.append("#".join(f"{sl['defineId']}:{1 if sl['isLighted'] else 0}:{1 if sl['isTwinkled'] else 0}" for sl in slots))
            self.pet["petAstrolabeStr"] = "|".join(parts)
            return {"ok": True, "params": {"r": 1}}
        if '"2_42_5"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            if self.balances.get("4:3194", 0) < 60:
                return {"ok": True, "params": {"r": 2}}
            self.balances["4:3194"] -= 60
            self.pet["hasAstrolabeBreakthrough"] = True
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 100
            return {"ok": True, "params": {"r": 1}}
        return super().eval(js)


def starwheel_extra_pet(raw="0:1|1:1#357:1:0|1:1#351:1:0|1:1#355:1:0|1:1#350:1:0"):
    chains = [{"index": 0, "slots": [{"isLighted": True, "isTwinkled": False,
                                       "pos": {"locatedType": {"isSenior": False}}}]}]
    for ci in range(1, 5):
        chains.append({"index": ci, "slots": [
            {"isLighted": True, "isTwinkled": False, "pos": {"locatedType": {"isSenior": False}}},
            {"isLighted": True, "isTwinkled": False, "pos": {"locatedType": {"isSenior": True}}},
        ]})
    return {"id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2480,
            "petAstrolabeStr": raw, "petAstrolabe": {"chains": chains},
            "astrolabeMaxTwinkleCounts": 2, "isCanAstrolabeBreakthrough": True,
            "hasAstrolabeBreakthrough": False,
            "dictData": {"astrolabeTwinkleCounts": 2, "astrolabeBreakCosts": ["4:3194:60"]}}


def starwheel_pet(raw="0:1|1:0#357:0:0|1:0#351:0:0|1:0#355:0:0|1:0#350:0:0"):
    return {"id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2480,
            "petAstrolabeStr": raw}


class FakeSourceClient:
    """最小源兽神觉客户端：模拟定义消耗、源兽库存与 2_44_1/2_44_2 响应。"""

    def __init__(self, pet=None, balances=None, inventory=None, reject=False):
        self.pet = json.loads(json.dumps(pet or {}))
        self.balances = dict(balances or {"4:3091": 65728, "8:33": 1023628, "4:3092": 3482, "4:1098": 9827})
        self.inventory = [dict(x) for x in (inventory if inventory is not None else [])]
        self.reject = reject
        self.calls = []
        self.xt_writes = 0
        self.star_costs = {
            1: ["4:3091:120", "8:33:300"],
            2: ["4:3091:450", "8:33:1500"],
            3: ["4:3091:1200", "8:33:4500"],
            4: ["4:3091:1680", "8:33:10500"],
            5: ["4:3091:2550", "8:33:19200"],
            6: ["4:3091:1500", "8:33:9000"],
            7: ["4:3091:1500", "8:33:9000"],
        }
        self.stage_costs = {
            1: ["24:95:1:1"],
            2: ["24:95:1:1"],
            3: ["24:95:1:1"],
            4: ["4:3092:100", "4:1098:150"],
        }
        self.names = {"4:3091": "神觉源灵", "8:33": "金豆", "4:3092": "神觉水晶",
                      "4:1098": "潜能果", "24:95": "神·星座源兽"}

    def slot(self):
        return self.pet["petSacredEquipment"]["slots"][0]

    def _deduct(self, raw):
        mod = load_mod()
        mtype, mid, num, reserve = mod.parse_source_material(raw)
        if mtype == 24:
            matches = sorted([x for x in self.inventory if x["defineId"] == mid],
                             key=lambda x: (x["level"], x["id"]))
            for item in matches[:num]:
                self.inventory.remove(item)
        else:
            key = f"{mtype}:{mid}"
            self.balances[key] = self.balances.get(key, 0) - num

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) == ("SacredEquipmentService", "getStarUpgradeMaterial"):
            return {"ok": True, "value": list(self.star_costs.get(int(args[1]), []))}
        if (service, method) == ("SacredEquipmentService", "getStageUpgradeMaterial"):
            return {"ok": True, "value": list(self.stage_costs.get(int(args[2]), []))}
        if (service, method) in (("MoneyService", "getMoneyByMoneytpye"),
                                 ("ItemService", "getMyItemQuantityById")):
            prefix = "8" if service == "MoneyService" else "4"
            return {"ok": True, "value": self.balances.get(f"{prefix}:{int(args[0])}", 0)}
        if (service, method) in (("MoneyService", "getMaterialById"),
                                 ("ItemService", "getMaterialById")):
            prefix = "8" if service == "MoneyService" else "4"
            key = f"{prefix}:{int(args[0])}"
            return {"ok": True, "value": {"id": int(args[0]), "name": self.names.get(key, "")}}
        if (service, method) == ("Equipment4PetItemService", "getMaterialById"):
            key = f"24:{int(args[0])}"
            return {"ok": True, "value": {"id": int(args[0]), "name": self.names.get(key, "")}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        import re
        if "getAllEquipmentArr" in js:
            m = re.search(r'new Set\((\[[^\]]*\])\)', js)
            ids = json.loads(m.group(1)) if m else []
            return [dict(x) for x in self.inventory if x["defineId"] in ids]
        if "2_44_1" in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            typ = int(re.search(r'"type":\s*(\d+)', js).group(1))
            slot = self.slot()
            cur = int(slot["starLevel"])
            max_level = int(slot["maxStarLevel"])
            target = max_level if typ == 1 else min(cur + 1, max_level)
            for level in range(cur, target):
                for raw in self.star_costs.get(level, []):
                    self._deduct(raw)
            slot["starLevel"] = target
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 600 * (target - cur)
            return {"ok": True, "params": {"r": 1}}
        if "2_44_2" in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            typ = int(re.search(r'"type":\s*(\d+)', js).group(1))
            slot = self.slot()
            cur = int(slot["stageLevel"])
            max_level = int(slot["maxStageLevel"])
            to_level = int(re.search(r'"toLevel":\s*(\d+)', js).group(1))
            target = max_level if typ == 1 else to_level
            for level in range(cur, target):
                for raw in self.stage_costs.get(level, []):
                    self._deduct(raw)
            slot["stageLevel"] = target
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 300 * (target - cur)
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


def source_pet():
    return {"id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2480,
            "petSacredEquipment": {"slotLength": 1, "slots": [{
                "defineId": 1095, "equipmentName": "神·星座源兽",
                "starUpgradePlanId": 1, "stageUpgradePlanId": 7,
                "starLevel": 1, "stageLevel": 1, "maxStarLevel": 8, "maxStageLevel": 5,
                "sacredEquipmentInfo": {"defineId": 1095, "name": "神·星座源兽",
                                         "sourceId": "95", "maxStarLevel": 8, "maxStageLevel": 5}
            }]}}


def source_inventory(n=2):
    items = [{"id": 11, "defineId": 95, "level": 1}, {"id": 10, "defineId": 95, "level": 2},
             {"id": 12, "defineId": 95, "level": 1}]
    return items[:n]


class FakeBadgeClient:
    """最小元魂客户端：模拟元魂配置、材料余额与 2_40_1/2_40_2 响应。"""

    def __init__(self, pet=None, balances=None, reject=False):
        self.pet = json.loads(json.dumps(pet or badge_pet()))
        self.balances = dict(balances or {"8:1": 3474400, "4:1384": 7037})
        self.reject = reject
        self.calls = []
        self.xt_writes = 0
        self.jobs = {
            "611": {"jobId": 611, "name": "神攻·夯实基础", "maxLevel": 3, "levels": [
                {"level": 1, "battlePower": 200, "materialStrToUpgrade": "", "effectDesc": "1级"},
                {"level": 2, "battlePower": 400, "materialStrToUpgrade": "8:1:3000#4:1384:20", "effectDesc": "2级"},
                {"level": 3, "battlePower": 600, "materialStrToUpgrade": "8:1:6000#4:1384:40", "effectDesc": "3级"},
            ]},
            "612": {"jobId": 612, "name": "神攻·锤炼技巧", "maxLevel": 3, "levels": [
                {"level": 1, "battlePower": 200, "materialStrToUpgrade": "", "effectDesc": "1级"},
                {"level": 2, "battlePower": 400, "materialStrToUpgrade": "8:1:3000#4:1384:20", "effectDesc": "2级"},
                {"level": 3, "battlePower": 600, "materialStrToUpgrade": "8:1:6000#4:1384:40", "effectDesc": "3级"},
            ]},
        }
        self.exclusives = {
            "701": {"exclusiveId": 701, "name": "测试觉醒", "battlePower": 300,
                    "effectDesc": "觉醒", "materialStrToActivate": "8:1:5000#4:1384:10"},
        }

    def slot(self, idx):
        return self.pet["petBadge"]["slots"][idx]

    def _deduct(self, raw_str):
        for raw in str(raw_str or "").split("#"):
            if not raw:
                continue
            mtype, mid, num = (int(x) for x in raw.split(":"))
            key = f"{mtype}:{mid}"
            self.balances[key] = self.balances.get(key, 0) - num

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) in (("MoneyService", "getMoneyByMoneytpye"),
                                 ("ItemService", "getMyItemQuantityById")):
            prefix = "8" if service == "MoneyService" else "4"
            return {"ok": True, "value": self.balances.get(f"{prefix}:{int(args[0])}", 0)}
        if (service, method) in (("MoneyService", "getMaterialById"),
                                 ("ItemService", "getMaterialById")):
            prefix = "8" if service == "MoneyService" else "4"
            mid = int(args[0])
            names = {("8", 1): "金币", ("4", 1384): "经验元魂"}
            return {"ok": True, "value": {"id": mid, "name": names.get((prefix, mid), "")}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        import re
        if "getBadgeJobDefine" in js:
            return {"jobs": json.loads(json.dumps(self.jobs)),
                    "exclusives": json.loads(json.dumps(self.exclusives))}
        if "2_40_1" in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            idx = int(re.search(r'"x":\s*(\d+)', js).group(1))
            slot = self.slot(idx)
            cur = int(slot["jobLevel"])
            job = self.jobs[str(slot["jobId"])]
            if cur >= int(job["maxLevel"]):
                return {"ok": True, "params": {"r": 2}}
            next_level = next(x for x in job["levels"] if int(x["level"]) == cur + 1)
            self._deduct(next_level["materialStrToUpgrade"])
            slot["jobLevel"] = cur + 1
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 200
            return {"ok": True, "params": {"r": 1}}
        if "2_40_2" in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            idx = int(re.search(r'"x":\s*(\d+)', js).group(1))
            slot = self.slot(idx)
            if slot.get("isActivateExclusive") or not int(slot.get("exclusiveId") or 0):
                return {"ok": True, "params": {"r": 2}}
            excl = self.exclusives[str(slot["exclusiveId"])]
            self._deduct(excl["materialStrToActivate"])
            slot["isActivateExclusive"] = True
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + int(excl["battlePower"])
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


def badge_pet():
    return {
        "id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2480,
        "petBadge": {"slotLength": 2, "slots": [
            {"jobId": 611, "jobLevel": 1, "exclusiveId": 0, "isActivateExclusive": False},
            {"jobId": 612, "jobLevel": 1, "exclusiveId": 701, "isActivateExclusive": False},
        ]},
        "petBadgeStr": "611:1|612:1",
    }


class FakeProficientClient:
    """最小专精客户端：模拟配置读取、可选专精列表与 2_1_U/2_1_V 响应。"""

    def __init__(self, pet=None, balances=None, suit=None, reject=False):
        self.pet = json.loads(json.dumps(pet or proficient_pet()))
        self.balances = dict(balances or {"4:1098": 1000, "8:1": 1000000})
        self.suit = list(suit if suit is not None else [1, 2])
        self.reject = reject
        self.calls = []
        self.xt_writes = 0
        self.cost_keep = {0: 0, 1: 1, 2: 2, 3: 4, 4: 7, 5: 12, 6: 18, 7: 25, 8: 35, 9: 45, 10: 60}
        self.configs = {
            1: {"id": 1, "name": "绿毒之伤", "desc": "每级提升中毒伤害",
                "upgrade": "LUC_A", "steady": "LUC_B", "maxLevel": 3,
                "upgradeCosts": {"0": "4:1098:2#8:1:500", "1": "4:1098:6#8:1:500",
                                 "2": "4:1098:10#8:1:500"},
                "steadyCosts": {"0": "4:1098:2#8:1:500", "1": "4:1098:12#8:1:500",
                                "2": "4:1098:20#8:1:500"},
                "powers": {"1": 40, "2": 80, "3": 120}},
            2: {"id": 2, "name": "烈焰之心", "desc": "每级提升火焰伤害",
                "upgrade": "LUC_A", "steady": "LUC_B", "maxLevel": 3,
                "upgradeCosts": {"0": "4:1098:2#8:1:500", "1": "4:1098:6#8:1:500",
                                 "2": "4:1098:10#8:1:500"},
                "steadyCosts": {"0": "4:1098:2#8:1:500", "1": "4:1098:12#8:1:500",
                                "2": "4:1098:20#8:1:500"},
                "powers": {"1": 40, "2": 80, "3": 120}},
        }

    def _deduct(self, raw_str):
        for raw in str(raw_str or "").split("#"):
            if not raw:
                continue
            mtype, mid, num = (int(x) for x in raw.split(":"))
            key = f"{mtype}:{mid}"
            self.balances[key] = self.balances.get(key, 0) - num

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) == ("PetDictionaryDataService", "getDataItemByRaceId"):
            return {"ok": True, "value": {"raceId": int(args[0]),
                                          "suitProficient": ",".join(str(x) for x in self.suit),
                                          "recProficient": self.suit[0] if self.suit else 0}}
        if (service, method) in (("MoneyService", "getMoneyByMoneytpye"),
                                 ("ItemService", "getMyItemQuantityById")):
            prefix = "8" if service == "MoneyService" else "4"
            return {"ok": True, "value": self.balances.get(f"{prefix}:{int(args[0])}", 0)}
        if (service, method) in (("MoneyService", "getMaterialById"),
                                 ("ItemService", "getMaterialById")):
            prefix = "8" if service == "MoneyService" else "4"
            mid = int(args[0])
            names = {("8", 1): "金币", ("4", 1098): "潜能果"}
            return {"ok": True, "value": {"id": mid, "name": names.get((prefix, mid), "")}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        import re
        if "proficientinfo.json" in js:
            m = re.search(r'const id = (\d+);', js)
            cid = int(m.group(1)) if m else 0
            cfg = self.configs.get(cid)
            return json.loads(json.dumps(cfg)) if cfg else None
        if "2_1_U" in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            npi = int(re.search(r'"npi":\s*(\d+)', js).group(1))
            keep = re.search(r'"ut":\s*(true|false)', js).group(1) == "true"
            if npi not in self.suit:
                return {"ok": True, "params": {"r": 2}}
            old_id = int(self.pet.get("proficientId") or 0)
            old_level = int(self.pet.get("proficientLevel") or 0)
            keep = keep and old_id > 0 and old_level > 0
            if keep:
                self._deduct(f"4:1098:{self.cost_keep.get(min(old_level, 10), 0)}")
            new_level = old_level if keep else 0
            self.pet["proficientId"] = npi
            self.pet["proficientLevel"] = new_level
            cfg = self.configs[npi]
            self.pet["proficientPower"] = int(cfg["powers"].get(str(new_level), 0))
            self.pet["maxProficientPower"] = 120
            return {"ok": True, "params": {"r": 1, "ppni": {"ppi": npi, "ppl": new_level}}}
        if "2_1_V" in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            sf = re.search(r'"sf":\s*(true|false)', js).group(1) == "true"
            pid = int(self.pet.get("proficientId") or 0)
            if pid not in self.configs:
                return {"ok": True, "params": {"r": 2}}
            cfg = self.configs[pid]
            cur = int(self.pet.get("proficientLevel") or 0)
            if cur >= int(cfg["maxLevel"]):
                return {"ok": True, "params": {"r": 2}}
            table = cfg["steadyCosts"] if sf else cfg["upgradeCosts"]
            self._deduct(table[str(cur)])
            new_level = cur + 1
            old_power = int(self.pet.get("proficientPower") or 0)
            new_power = int(cfg["powers"].get(str(new_level), 0))
            self.pet["proficientLevel"] = new_level
            self.pet["proficientPower"] = new_power
            self.pet["maxProficientPower"] = 120
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + new_power - old_power
            return {"ok": True, "params": {"r": 1, "ppni": {"ppi": pid, "nppl": new_level, "oppl": cur}}}
        return {"ok": False, "error": "unexpected eval"}


def proficient_pet():
    return {
        "id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2480,
        "proficientId": 0, "proficientLevel": 0,
        "proficientPower": 0, "maxProficientPower": 120,
    }


def test_compute_target_level():
    mod = load_mod()
    assert mod.compute_target_level(1, "one") == 2
    assert mod.compute_target_level(1, "ten") == 11
    assert mod.compute_target_level(1, "max") == 120
    assert mod.compute_target_level(120, "one") == 120
    assert mod.compute_target_level(115, "ten") == 120
    print("  ok  升级目标等级计算（one / ten / max 与满级截断）")


def test_make_plan_blocks_full_and_insufficient_exp():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10}
    plan = mod.make_plan(pet, "one", 1000, 100, 300)
    assert plan["targetLevel"] == 2 and plan["expCost"] == 200 and plan["feasible"] is True
    full = mod.make_plan({**pet, "level": 120}, "max", 1000, 0, 0)
    assert full["feasible"] is False and "满级" in full["errors"][0]
    poor = mod.make_plan(pet, "ten", 50, 100, 600)
    assert poor["feasible"] is False and "经验池不足" in poor["errors"][0]
    print("  ok  预览计划计算与满级 / 经验不足阻断")


def test_preview_does_not_write():
    mod = load_mod()
    client = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                        exp_pool=1000, exp_table={1: 100, 2: 300})
    out = mod.run_task(client, 9, "one", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["expCost"] == 200 and out["plan"]["targetLevel"] == 2
    assert not any(m == "levelUp" for _, m, _, _ in client.calls)
    print("  ok  预览模式不调用写接口")


def test_apply_and_readback():
    mod = load_mod()
    client = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                        exp_pool=1000, exp_table={1: 100, 2: 300})
    out = mod.run_task(client, 9, "one", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["level"] == 2 and out["after"]["expPool"] == 800
    assert out["delta"]["level"] == 1 and out["delta"]["expPool"] == -200
    assert sum(1 for _, m, _, _ in client.calls if m == "levelUp") == 1
    print("  ok  写入一次并回读等级 / 战力 / 经验池变化")


def test_insufficient_exp_blocks_write():
    mod = load_mod()
    client = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                        exp_pool=10, exp_table={1: 100, 2: 300})
    out = mod.run_task(client, 9, "one", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert not any(m == "levelUp" for _, m, _, _ in client.calls)
    print("  ok  经验不足时不调用写接口")


def test_talent_plan_and_blocks():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9, "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    plan = mod.make_talent_plan(pet, 20000, 4)
    assert plan["goldCost"] == 15000 and plan["feasible"] is True
    assert plan["sequence"] == "1#2#3" and plan["talentPower"] == 9
    perfect = mod.make_talent_plan({**pet, "isGiftPerfect": True}, 20000, 4)
    assert perfect["feasible"] is False and "无需继续" in perfect["errors"][0]
    limit = mod.make_talent_plan(pet, 20000, 999)
    assert limit["feasible"] is False and "次数已达上限" in limit["errors"][0]
    poor = mod.make_talent_plan(pet, 100, 4)
    assert poor["feasible"] is False and "金币不足" in poor["errors"][0]
    high = mod.make_talent_plan({**pet, "gift": 6}, 1000, 4)
    assert high["goldCost"] == 1000 and high["feasible"] is True
    print("  ok  天赋培养消耗、满天赋 / 次数 / 金币阻断")


def test_talent_preview_does_not_write():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4)
    out = mod.run_talent_task(client, 9, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["goldCost"] == 15000
    assert client.xt_writes == 0
    print("  ok  天赋只读预览不调用写接口")


def test_talent_apply_and_readback():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["talentPower"] == 14
    assert out["after"]["goldBalance"] == 5000
    assert out["after"]["cultivateCountToday"] == 5
    assert out["delta"]["talentPower"] == 5 and out["delta"]["goldBalance"] == -15000
    assert client.xt_writes == 1
    print("  ok  天赋写入一次并回读天赋战力 / 金币 / 今日次数")


def test_talent_insufficient_gold_blocks_write():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=10, dtc=4)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert client.xt_writes == 0
    print("  ok  天赋金币不足时不调用写接口")


def test_talent_server_reject_no_retry():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4, reject_code=3)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "不重试" in out["errors"][0] and client.xt_writes == 1
    assert client.gold == 20000 and client.dtc == 4
    print("  ok  服务端今日疲惫拒绝时只上报一次且不重试")


class FakeTalentStarClient:
    """最小天赋双星客户端：模拟星能序列、金币/钻石余额与 2_1_27 响应。"""

    def __init__(self, pet=None, gold=5000, diamond=100, reject_code=None):
        self.pet = json.loads(json.dumps(pet or talent_star_pet()))
        self.gold = gold
        self.diamond = diamond
        self.reject_code = reject_code
        self.calls = []
        self.xt_writes = 0

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) == ("MoneyService", "getMoneyByMoneytpye"):
            mid = int(args[0])
            return {"ok": True, "value": self.diamond if mid == 2 else self.gold}
        if (service, method) == ("MoneyService", "getMaterialById"):
            mid = int(args[0])
            return {"ok": True, "value": {"id": mid, "name": "钻石" if mid == 2 else "金币"}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "2_1_27" not in js:
            return {"ok": False, "error": "unexpected eval"}
        import re
        self.xt_writes += 1
        if self.reject_code is not None:
            return {"ok": True, "params": {"r": self.reject_code}}
        ud = re.search(r'"ud":\s*(true|false)', js).group(1) == "true"
        gifted = self.pet["petBuild"]["pro_gifted"]
        seq = [int(x) for x in gifted["starsSequence"].split("#")]
        if ud:
            dp = re.search(r'"dp":\s*"([^"]*)"', js).group(1)
            src, dst = (int(x) for x in dp.split("#"))
            if src == dst or seq[src] < 2 or seq[dst] >= 6:
                return {"ok": True, "params": {"r": 2}}
            seq[src] -= 1
            seq[dst] += 1
            gifted["starsSequence"] = "#".join(str(x) for x in seq)
            self.diamond -= 20
        else:
            seq[0], seq[1] = seq[1], seq[0]
            gifted["starsSequence"] = "#".join(str(x) for x in seq)
            self.gold -= 1000
        self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 30
        return {"ok": True, "params": {"r": 1}}


def talent_star_pet():
    return {
        "id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2000,
        "curGiftPower": 200, "hadOpenHigherGift": True,
        "petBuild": {"pro_gifted": {
            "sequence": "87#0#0#0#0#0#0#120#100#86#78#115",
            "starsSequence": "2#1#1#1#1#1#1#3#2#2#2#3",
        }},
    }


def test_talent_star_plan_and_blocks():
    mod = load_mod()
    pet = talent_star_pet()
    plan = mod.make_talent_star_plan(pet, "star-exchange", 0, 1, 5000, 100)
    assert plan["feasible"] is True and plan["starsBefore"][0] == 2
    no_src = mod.make_talent_star_plan(pet, "star-exchange", 1, 2, 5000, 100)
    assert no_src["feasible"] is False and "没有可分配的星能" in no_src["errors"][0]
    same = mod.make_talent_star_plan(pet, "star-exchange", 0, 0, 5000, 100)
    assert same["feasible"] is False and "不能相同" in same["errors"][0]
    poor = mod.make_talent_star_plan(pet, "star-exchange", 0, 1, 5000, 10)
    assert poor["feasible"] is False and any("钻石" in e for e in poor["errors"])
    recombine = mod.make_talent_star_plan(pet, "star-recombine", None, None, 1000, 0)
    assert recombine["feasible"] is True
    no_gold = mod.make_talent_star_plan(pet, "star-recombine", None, None, 10, 100)
    assert no_gold["feasible"] is False and "金币不足" in no_gold["errors"][0]
    print("  ok  天赋双星星能分配/重组预览与阻断")


def test_talent_star_preview_does_not_write():
    mod = load_mod()
    client = FakeTalentStarClient()
    out = mod.run_talent_star_task(client, 9, "star-exchange", 0, 1, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert client.xt_writes == 0 and client.diamond == 100
    out2 = mod.run_talent_star_task(client, 9, "star-recombine", None, None, apply=False, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is False and client.xt_writes == 0
    print("  ok  天赋双星只读预览不调用 2_1_27 写接口")


def test_talent_star_exchange_apply_and_readback():
    mod = load_mod()
    client = FakeTalentStarClient()
    out = mod.run_talent_star_task(client, 9, "star-exchange", 0, 1, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["after"]["stars"][0] == 1 and out["after"]["stars"][1] == 2
    assert out["delta"]["diamondBalance"] == -20
    assert out["delta"]["stars"][0] == -1 and out["delta"]["stars"][1] == 1
    print("  ok  天赋双星星能分配写入一次并回读星数/钻石变化")


def test_talent_star_recombine_apply_and_readback():
    mod = load_mod()
    client = FakeTalentStarClient()
    out = mod.run_talent_star_task(client, 9, "star-recombine", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["delta"]["goldBalance"] == -1000
    assert out["after"]["starsSequence"] != out["plan"]["starsSequenceBefore"]
    print("  ok  天赋双星星能重组写入一次并回读星能序列/金币变化")


def test_talent_star_reject_no_retry():
    mod = load_mod()
    client = FakeTalentStarClient(reject_code=3)
    out = mod.run_talent_star_task(client, 9, "star-exchange", 0, 1, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False and client.xt_writes == 1
    assert "不重试" in out["errors"][0]
    print("  ok  天赋双星服务端拒绝时只上报一次且不重试")


def stargod_pet():
    slots = [{"index": i, "state": 0, "defineId": 0, "level": 1, "quality": 0, "changeable": False}
             for i in range(8)]
    slots[0] = {"index": 0, "state": 1, "defineId": 10, "level": 1, "quality": 3, "changeable": False}
    slots[7] = {"index": 7, "state": 1, "defineId": 79, "level": 1, "quality": 5, "changeable": True}
    return {"id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 1000,
            "curStarGodPower": 140, "dictData": {"stargodSlotMaxLevel": 8},
            "starGod": {"slots": slots}}


def test_stargod_plan_and_blocks():
    mod = load_mod()
    pet = stargod_pet()
    step = mod.make_stargod_plan(pet, 0, "step", 10000)
    assert step["feasible"] is True and step["targetLevel"] == 2 and step["starItemCost"] == 960
    maxp = mod.make_stargod_plan(pet, 0, "max", 30000)
    assert maxp["targetLevel"] == 8 and maxp["starItemCost"] == 24220
    locked = mod.make_stargod_plan(pet, 1, "step", 10000)
    assert locked["feasible"] is False and "未解锁" in locked["errors"][0]
    poor = mod.make_stargod_plan(pet, 0, "step", 10)
    assert poor["feasible"] is False and "微灵星元不足" in poor["errors"][0]
    full_pet = stargod_pet()
    full_pet["starGod"]["slots"][0]["level"] = 8
    full = mod.make_stargod_plan(full_pet, 0, "step", 10000)
    assert full["feasible"] is False and "已满级" in full["errors"][0]
    print("  ok  星神槽升级计划、锁定 / 满级 / 资源不足阻断")


def test_stargod_preview_does_not_write():
    mod = load_mod()
    client = FakeStargodClient(pet=stargod_pet(), qty=10000)
    out = mod.run_stargod_task(client, 9, 0, "step", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["starItemCost"] == 960 and client.xt_writes == 0
    print("  ok  星神槽只读预览不调用写接口")


def test_stargod_apply_and_readback():
    mod = load_mod()
    client = FakeStargodClient(pet=stargod_pet(), qty=10000)
    out = mod.run_stargod_task(client, 9, 0, "step", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["slot"]["level"] == 2
    assert out["after"]["starItemBalance"] == 9040
    assert out["delta"]["slotLevel"] == 1 and out["delta"]["starItemBalance"] == -960
    assert client.xt_writes == 1
    print("  ok  星神槽写入一次并回读槽等级 / 战力 / 星元变化")


def test_stargod_server_reject():
    mod = load_mod()
    client = FakeStargodClient(pet=stargod_pet(), qty=10000, reject=True)
    out = mod.run_stargod_task(client, 9, 0, "step", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.qty == 10000
    print("  ok  星神槽服务端拒绝时停止且不重试")


def test_starwheel_parse_state():
    mod = load_mod()
    state = mod.parse_pet_astrolabe_state(starwheel_pet())
    assert len(state["chains"]) == 5
    assert state["slotCount"] == 9 and state["lightedCount"] == 1
    chain1 = state["chains"][1]
    assert [s["defineId"] for s in chain1["slots"]] == [1, 357]
    assert all(not s["isLighted"] for s in chain1["slots"])
    print("  ok  星轮状态字符串解析（链 / 星迹 / 点亮数）")


def test_starwheel_plan_and_blocks():
    mod = load_mod()
    pet = starwheel_pet()
    defines = {1: FakeStarwheelClient(pet=pet).defines[1]}
    names = {"8:33": "金豆", "4:2076": "聚星石"}
    plan = mod.make_starwheel_plan(pet, None, {"8:33": 100000, "4:2076": 1000}, defines, names)
    assert plan["feasible"] is True and plan["chainIndex"] == 1 and plan["chainSlotIndex"] == 0
    assert plan["traceDefineId"] == 1 and plan["traceBattlePower"] == 210
    assert plan["materials"][0]["need"] == 6000 and plan["materials"][0]["name"] == "金豆"
    selected = mod.make_starwheel_plan(pet, 2, {"8:33": 100000, "4:2076": 1000}, defines, names)
    assert selected["chainIndex"] == 2 and selected["chainSlotIndex"] == 0
    poor = mod.make_starwheel_plan(pet, None, {"8:33": 5000, "4:2076": 1000}, defines, names)
    assert poor["feasible"] is False and "金豆不足" in poor["errors"][0]
    full = mod.make_starwheel_plan(starwheel_pet("0:1|1:1#357:1:0"), None, {}, {})
    assert full["feasible"] is False and "全部点亮" in full["errors"][0]
    missing = mod.make_starwheel_plan(pet, 9, {}, defines, names)
    assert missing["feasible"] is False and "不存在" in missing["errors"][0]
    print("  ok  星轮计划、链选择与资源不足 / 全亮 / 链不存在阻断")


def test_starwheel_preview_does_not_write():
    mod = load_mod()
    client = FakeStarwheelClient(pet=starwheel_pet())
    out = mod.run_starwheel_task(client, 9, None, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["traceDefineId"] == 1 and client.xt_writes == 0
    print("  ok  星轮只读预览不调用写接口")


def test_starwheel_apply_and_readback():
    mod = load_mod()
    client = FakeStarwheelClient(pet=starwheel_pet())
    out = mod.run_starwheel_task(client, 9, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["lightedCount"] == 2 and out["delta"]["lightedCount"] == 1
    assert out["delta"]["battlePower"] == 210
    assert out["delta"]["materials"] == {"8:33": -6000, "4:2076": -100}
    assert client.xt_writes == 1
    print("  ok  星轮写入一次并回读点亮数 / 战力 / 材料变化")


def test_starwheel_second_step_uses_next_trace_define():
    mod = load_mod()
    pet = starwheel_pet("0:1|1:1#357:0:0|1:0#351:0:0|1:0#355:0:0|1:0#350:0:0")
    client = FakeStarwheelClient(pet=pet)
    preview = mod.run_starwheel_task(client, 9, 1, apply=False, settle_seconds=0)
    assert preview["ok"] is True
    assert preview["plan"]["traceDefineId"] == 357
    assert preview["plan"]["materials"][0]["need"] == 4000
    assert preview["plan"]["materials"][1]["name"] == "聚星精华"
    out = mod.run_starwheel_task(client, 9, 1, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["delta"]["battlePower"] == 190
    assert out["delta"]["materials"] == {"8:33": -4000, "4:2078": -100}
    print("  ok  同链下一条星迹按新的星迹定义与材料扣费")


def test_starwheel_server_reject_no_retry():
    mod = load_mod()
    client = FakeStarwheelClient(pet=starwheel_pet(), reject=True)
    out = mod.run_starwheel_task(client, 9, None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["8:33"] == 100000 and client.balances["4:2076"] == 1000
    print("  ok  星轮服务端拒绝时停止且不重试")


def test_source_plan_and_blocks():
    mod = load_mod()
    pet = source_pet()
    names = {"4:3091": "神觉源灵", "8:33": "金豆", "4:3092": "神觉水晶", "4:1098": "潜能果",
             "24:95": "神·星座源兽"}
    star = mod.make_source_plan(pet, "star", "step", ["4:3091:120", "8:33:300"],
                                {"4:3091": 1000, "8:33": 1000}, names, [])
    assert star["feasible"] is True and star["targetLevel"] == 2
    assert star["materials"][0]["need"] == 120 and star["materials"][0]["name"] == "神觉源灵"
    max_costs = []
    for costs in (["4:3091:120", "8:33:300"], ["4:3091:450", "8:33:1500"],
                  ["4:3091:1200", "8:33:4500"], ["4:3091:1680", "8:33:10500"],
                  ["4:3091:2550", "8:33:19200"], ["4:3091:1500", "8:33:9000"],
                  ["4:3091:1500", "8:33:9000"]):
        max_costs.extend(costs)
    starmax = mod.make_source_plan(pet, "star", "max", max_costs,
                                   {"4:3091": 10000, "8:33": 60000}, names, [])
    assert starmax["feasible"] is True and starmax["targetLevel"] == 8
    assert starmax["materials"][0]["need"] == 9000 and starmax["materials"][1]["need"] == 54000
    poor = mod.make_source_plan(pet, "star", "step", ["4:3091:120", "8:33:300"],
                                {"4:3091": 10, "8:33": 1000}, names, [])
    assert poor["feasible"] is False and "神觉源灵不足" in poor["errors"][0]
    missing = mod.make_source_plan(pet, "stage", "step", ["24:95:1:1"], {}, names, [])
    assert missing["feasible"] is False and "神·星座源兽不足" in missing["errors"][0]
    stage = mod.make_source_plan(pet, "stage", "step", ["24:95:1:1"], {}, names, source_inventory(2))
    assert stage["feasible"] is True and stage["sourceIds"] == ["95:1"]
    stage_max = mod.make_source_plan(pet, "stage", "max",
                                     ["24:95:1:1", "24:95:1:1", "24:95:1:1", "4:3092:100", "4:1098:150"],
                                     {"4:3092": 1000, "4:1098": 1000}, names, source_inventory(3))
    assert stage_max["feasible"] is True and stage_max["targetLevel"] == 5
    assert len(stage_max["sourceIds"]) == 3
    stage_short = mod.make_source_plan(pet, "stage", "max",
                                       ["24:95:1:1", "24:95:1:1", "24:95:1:1", "4:3092:100", "4:1098:150"],
                                       {"4:3092": 1000, "4:1098": 1000}, names, source_inventory(2))
    assert stage_short["feasible"] is False and "神·星座源兽不足" in stage_short["errors"][0]
    print("  ok  源兽升星 / 升阶计划、材料汇总与资源不足阻断")


def test_source_preview_does_not_write():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet())
    out = mod.run_source_task(client, 9, "star", "step", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["targetLevel"] == 2 and client.xt_writes == 0
    print("  ok  源兽只读预览不调用写接口")


def test_source_star_apply_and_readback():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet())
    out = mod.run_source_task(client, 9, "star", "step", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["starLevel"] == 2 and out["delta"]["starLevel"] == 1
    assert out["delta"]["materials"] == {"4:3091": -120, "8:33": -300}
    assert client.xt_writes == 1
    print("  ok  源兽升星写入一次并回读星级 / 战力 / 材料变化")


def test_source_stage_apply_and_readback():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet(), inventory=source_inventory(2))
    out = mod.run_source_task(client, 9, "stage", "step", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["stageLevel"] == 2 and out["delta"]["stageLevel"] == 1
    assert out["delta"]["materials"] == {"24:95": -1}
    assert len(client.inventory) == 1 and client.xt_writes == 1
    print("  ok  源兽升阶消耗一只同名源兽并回读阶数 / 战力变化")


def test_source_stage_max_apply_and_readback():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet(), inventory=source_inventory(3))
    out = mod.run_source_task(client, 9, "stage", "max", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["stageLevel"] == 5 and out["delta"]["stageLevel"] == 4
    assert out["delta"]["materials"] == {"24:95": -3, "4:3092": -100, "4:1098": -150}
    assert len(client.inventory) == 0 and client.xt_writes == 1
    print("  ok  源兽升阶 max 消耗多只源兽与升阶材料并回读")


def test_source_server_reject_no_retry():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet(), reject=True)
    out = mod.run_source_task(client, 9, "star", "step", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["4:3091"] == 65728 and client.balances["8:33"] == 1023628
    print("  ok  源兽服务端拒绝时停止且不重试")


def test_badge_plan_and_blocks():
    mod = load_mod()
    client = FakeBadgeClient()
    pet = client.pet
    defines = client.eval("getBadgeJobDefine")
    plan = mod.make_badge_plan(pet, 0, "upgrade", defines,
                               {"8:1": 3474400, "4:1384": 7037},
                               {"8:1": "金币", "4:1384": "经验元魂"})
    assert plan["feasible"] is True and plan["targetLevel"] == 2
    assert plan["jobName"] == "神攻·夯实基础"
    assert plan["materials"][0]["need"] == 3000 and plan["materials"][1]["need"] == 20
    poor = mod.make_badge_plan(pet, 0, "upgrade", defines,
                               {"8:1": 3474400, "4:1384": 10},
                               {"8:1": "金币", "4:1384": "经验元魂"})
    assert poor["feasible"] is False and "经验元魂不足" in poor["errors"][0]
    no_excl = mod.make_badge_plan(pet, 0, "activate", defines, {"8:1": 3474400, "4:1384": 7037},
                                  {"8:1": "金币", "4:1384": "经验元魂"})
    assert no_excl["feasible"] is False and "没有可觉醒效果" in no_excl["errors"][0]
    act = mod.make_badge_plan(pet, 1, "activate", defines, {"8:1": 3474400, "4:1384": 7037},
                              {"8:1": "金币", "4:1384": "经验元魂"})
    assert act["feasible"] is True and act["exclusiveName"] == "测试觉醒"
    assert act["targetExclusiveActivated"] is True and act["materials"][0]["need"] == 5000
    maxed = json.loads(json.dumps(pet))
    maxed["petBadge"]["slots"][0]["jobLevel"] = 3
    max_plan = mod.make_badge_plan(maxed, 0, "upgrade", defines, {"8:1": 100000, "4:1384": 1000},
                                   {"8:1": "金币", "4:1384": "经验元魂"})
    assert max_plan["feasible"] is False and "元魂已满级" in max_plan["errors"][0]
    bad_slot = mod.make_badge_plan(pet, 9, "upgrade", defines, {}, {})
    assert bad_slot["feasible"] is False and "不存在" in bad_slot["errors"][0]
    print("  ok  元魂升级计划、觉醒计划与满级 / 无觉醒 / 资源不足阻断")


def test_badge_preview_does_not_write():
    mod = load_mod()
    client = FakeBadgeClient()
    out = mod.run_badge_task(client, 9, 0, "upgrade", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["targetLevel"] == 2 and client.xt_writes == 0
    print("  ok  元魂只读预览不调用写接口")


def test_badge_upgrade_apply_and_readback():
    mod = load_mod()
    client = FakeBadgeClient()
    out = mod.run_badge_task(client, 9, 0, "upgrade", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["level"] == 2 and out["delta"]["level"] == 1
    assert out["delta"]["battlePower"] == 200
    assert out["delta"]["materials"] == {"8:1": -3000, "4:1384": -20}
    assert client.slot(0)["jobLevel"] == 2 and client.xt_writes == 1
    print("  ok  元魂升级写入一次并回读等级 / 战力 / 材料变化")


def test_badge_activate_apply_and_readback():
    mod = load_mod()
    client = FakeBadgeClient()
    out = mod.run_badge_task(client, 9, 1, "activate", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["isActivateExclusive"] is True
    assert out["delta"]["battlePower"] == 300
    assert out["delta"]["materials"] == {"8:1": -5000, "4:1384": -10}
    assert client.slot(1)["isActivateExclusive"] is True and client.xt_writes == 1
    print("  ok  元魂觉醒写入一次并回读觉醒状态 / 战力 / 材料变化")


def test_badge_server_reject_no_retry():
    mod = load_mod()
    client = FakeBadgeClient(reject=True)
    out = mod.run_badge_task(client, 9, 0, "upgrade", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["8:1"] == 3474400 and client.balances["4:1384"] == 7037
    print("  ok  元魂服务端拒绝时停止且不重试")


def test_proficient_plan_and_blocks():
    mod = load_mod()
    client = FakeProficientClient()
    pet = client.pet
    cand = client.call("PetDictionaryDataService", "getDataItemByRaceId", 100)["value"]
    cfg = client.eval("config/proficient/proficientinfo.json const id = 1;")
    sel = mod.make_proficient_plan(pet, "select", "normal", 1, False, cfg, cand, {}, {})
    assert sel["feasible"] is True and sel["proficientName"] == "绿毒之伤"
    assert sel["targetLevel"] == 0 and sel["materials"] == []
    bad_id = mod.make_proficient_plan(pet, "select", "normal", 3, False, cfg, cand, {}, {})
    assert bad_id["feasible"] is False and "不在该精灵可选专精列表" in bad_id["errors"][0]
    none_cand = mod.make_proficient_plan(pet, "select", "normal", 1, False, cfg,
                                         {"suitProficient": [], "recProficient": 0}, {}, {})
    assert none_cand["feasible"] is False and "没有配置可选专精" in none_cand["errors"][0]
    switching = json.loads(json.dumps(pet))
    switching["proficientId"] = 1
    switching["proficientLevel"] = 1
    cfg2 = client.eval("config/proficient/proficientinfo.json const id = 2;")
    plain = mod.make_proficient_plan(switching, "select", "normal", 2, False, cfg2, cand, {}, {})
    assert plain["feasible"] is True and plain["targetLevel"] == 0 and plain["materials"] == []
    keep = mod.make_proficient_plan(switching, "select", "normal", 2, True, cfg2, cand,
                                    {"4:1098": 100}, {"4:1098": "潜能果"})
    assert keep["feasible"] is True and keep["targetLevel"] == 1
    assert keep["materials"][0]["key"] == "4:1098" and keep["materials"][0]["need"] == 1
    no_pick = mod.make_proficient_plan(pet, "upgrade", "normal", None, False, cfg, cand, {}, {})
    assert no_pick["feasible"] is False and "尚未选择专精" in no_pick["errors"][0]
    p1 = json.loads(json.dumps(pet))
    p1["proficientId"] = 1
    p1["proficientLevel"] = 1
    normal = mod.make_proficient_plan(p1, "upgrade", "normal", None, False, cfg, cand,
                                      {"4:1098": 100, "8:1": 10000}, {"4:1098": "潜能果", "8:1": "金币"})
    assert normal["feasible"] is True and normal["targetLevel"] == 2 and normal["successRate"] == 85
    assert normal["materials"][0]["need"] == 6 and normal["materials"][1]["need"] == 500
    steady = mod.make_proficient_plan(p1, "upgrade", "steady", None, False, cfg, cand,
                                      {"4:1098": 100, "8:1": 10000}, {"4:1098": "潜能果", "8:1": "金币"})
    assert steady["feasible"] is True and steady["materials"][0]["need"] == 12
    poor = mod.make_proficient_plan(p1, "upgrade", "normal", None, False, cfg, cand,
                                    {"4:1098": 1, "8:1": 10000}, {"4:1098": "潜能果", "8:1": "金币"})
    assert poor["feasible"] is False and "潜能果不足" in poor["errors"][0]
    maxed = json.loads(json.dumps(p1))
    maxed["proficientLevel"] = 3
    max_plan = mod.make_proficient_plan(maxed, "upgrade", "normal", None, False, cfg, cand,
                                        {"4:1098": 100, "8:1": 10000}, {})
    assert max_plan["feasible"] is False and "专精已满级" in max_plan["errors"][0]
    print("  ok  专精选择 / 升级计划、切换保留等级与满级 / 可选列表阻断")


def test_proficient_preview_does_not_write():
    mod = load_mod()
    client = FakeProficientClient()
    out = mod.run_proficient_task(client, 9, "select", "normal", 1, False, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    print("  ok  专精只读预览不调用写接口")


def test_proficient_select_apply_and_readback():
    mod = load_mod()
    client = FakeProficientClient()
    out = mod.run_proficient_task(client, 9, "select", "normal", 1, False, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["proficientId"] == 1 and out["after"]["proficientLevel"] == 0
    assert out["delta"]["proficientId"] == 1 and client.xt_writes == 1
    p = proficient_pet()
    p["proficientId"] = 1
    p["proficientLevel"] = 1
    p["proficientPower"] = 40
    client2 = FakeProficientClient(pet=p)
    out2 = mod.run_proficient_task(client2, 9, "select", "normal", 2, True, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["after"]["proficientId"] == 2
    assert out2["after"]["proficientLevel"] == 1
    assert out2["delta"]["materials"] == {"4:1098": -1}
    print("  ok  专精选择写入一次并回读编号 / 等级 / 保留等级消耗")


def test_proficient_upgrade_apply_and_readback():
    mod = load_mod()
    p = proficient_pet()
    p["proficientId"] = 1
    p["proficientLevel"] = 0
    client = FakeProficientClient(pet=p)
    out = mod.run_proficient_task(client, 9, "upgrade", "normal", None, False, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["proficientId"] == 1 and out["after"]["proficientLevel"] == 1
    assert out["after"]["proficientPower"] == 40
    assert out["delta"]["proficientLevel"] == 1 and out["delta"]["proficientPower"] == 40
    assert out["delta"]["battlePower"] == 40
    assert out["delta"]["materials"] == {"4:1098": -2, "8:1": -500}
    assert client.xt_writes == 1
    print("  ok  专精激活升级写入一次并回读等级 / 专精战力 / 材料变化")


def test_proficient_server_reject_no_retry():
    mod = load_mod()
    p = proficient_pet()
    p["proficientId"] = 1
    client = FakeProficientClient(pet=p, reject=True)
    out = mod.run_proficient_task(client, 9, "upgrade", "normal", None, False, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["4:1098"] == 1000 and client.balances["8:1"] == 1000000
    print("  ok  专精服务端拒绝时停止且不重试")


class FakeEquipmentClient:
    """最小装备（源兽）客户端：模拟仓库库存、装备定义、升星配置与 2_32_2/2_32_3。"""

    COST = (
        (500, 100, 100, 100, 100, 100),
        (1000, 500, 100, 100, 100, 100),
        (1500, 1000, 500, 100, 100, 100),
        (2000, 1500, 1000, 500, 100, 100),
        (2500, 2000, 1500, 1000, 500, 100),
        (3000, 2500, 2000, 1500, 1000, 500),
    )

    def __init__(self, pet=None, inventory=None, balances=None, reject=False):
        self.pet = json.loads(json.dumps(pet or equipment_pet()))
        self.inventory = dict(inventory if inventory is not None else {"1:6": 2, "2:1": 1})
        self.balances = dict(balances if balances is not None else {"8:33": 100000, "4:1350": 50})
        self.reject = reject
        self.xt_writes = 0
        self.infos = {
            1: {"defineId": 1, "name": "杀破狼", "equipable": True, "canEquip": True,
                "canAbsorbed": True, "equipmentType": 0, "maxLevel": 6,
                "idAfterBreak": 11, "breakCostStoneNum": 20, "breakable": True,
                "breakTargetName": "神·杀破狼"},
            2: {"defineId": 2, "name": "灵狐仙", "equipable": True, "canEquip": True,
                "canAbsorbed": True, "equipmentType": 0, "maxLevel": 6,
                "idAfterBreak": 0, "breakCostStoneNum": 0, "breakable": False,
                "breakTargetName": ""},
            7: {"defineId": 7, "name": "小源兽宝宝", "equipable": False, "canEquip": False,
                "canAbsorbed": True, "equipmentType": 1, "maxLevel": 1,
                "idAfterBreak": 0, "breakCostStoneNum": 0, "breakable": False,
                "breakTargetName": ""},
            99: {"defineId": 99, "name": "不可吸收源兽", "equipable": False, "canEquip": False,
                 "canAbsorbed": False, "equipmentType": 0, "maxLevel": 1,
                 "idAfterBreak": 0, "breakCostStoneNum": 0, "breakable": False,
                 "breakTargetName": ""},
            11: {"defineId": 11, "name": "神·杀破狼", "equipable": False, "canEquip": False,
                 "canAbsorbed": False, "equipmentType": 2, "maxLevel": 6,
                 "idAfterBreak": 0, "breakCostStoneNum": 0, "breakable": False,
                 "breakTargetName": ""},
        }
        self.provide_rows = {
            1: [
                {"name": "杀破狼", "level": 1, "provideType": 0, "provideValue": 10},
                {"name": "杀破狼", "level": 2, "provideType": 0, "provideValue": 50},
                {"name": "杀破狼", "level": 3, "provideType": 0, "provideValue": 200},
            ],
            2: [
                {"name": "灵狐仙", "level": 1, "provideType": 0, "provideValue": 10},
                {"name": "灵狐仙", "level": 2, "provideType": 0, "provideValue": 50},
                {"name": "灵狐仙", "level": 3, "provideType": 0, "provideValue": 200},
            ],
            7: [{"name": "小源兽宝宝", "level": 1, "provideType": 0, "provideValue": 100}],
            99: [{"name": "不可吸收源兽", "level": 1, "provideType": 0, "provideValue": 100}],
        }
        self.rows = {
            1: [
                {"name": "杀破狼", "level": 1, "totalExp": 0, "costGoldBeen": ""},
                {"name": "杀破狼", "level": 2, "totalExp": 40, "costGoldBeen": "8:33:100"},
                {"name": "杀破狼", "level": 3, "totalExp": 190, "costGoldBeen": "8:33:500"},
            ],
            2: [
                {"name": "灵狐仙", "level": 1, "totalExp": 0, "costGoldBeen": ""},
                {"name": "灵狐仙", "level": 2, "totalExp": 40, "costGoldBeen": "8:33:100"},
                {"name": "灵狐仙", "level": 3, "totalExp": 190, "costGoldBeen": "8:33:500"},
            ],
        }

    def _deduct(self, raw):
        for seg in str(raw or "").split("#"):
            if not seg:
                continue
            mtype, mid, num = (int(x) for x in seg.split(":"))
            key = f"{mtype}:{mid}"
            self.balances[key] = self.balances.get(key, 0) - num

    def call(self, service, method, *args, **kwargs):
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if service == "MoneyService" and method == "getMoneyByMoneytpye":
            return {"ok": True, "value": self.balances.get(f"8:{int(args[0])}", 0)}
        if service == "MoneyService" and method == "getMaterialById":
            mid = int(args[0])
            return {"ok": True, "value": {"id": mid, "name": "金豆" if mid == 33 else ""}}
        if service == "ItemService" and method == "getMyItemQuantityById":
            mid = int(args[0])
            return {"ok": True, "value": self.balances.get(f"4:{mid}", 0)}
        if service == "ItemService" and method == "getMaterialById":
            mid = int(args[0])
            return {"ok": True, "value": {"id": mid, "name": "突破石" if mid == 1350 else ""}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        import re
        if "getAllEquipmentArr" in js:
            m = re.search(r"const ids = (\[[^\]]*\]);", js)
            ids = json.loads(m.group(1)) if m else []
            out = {}
            for key, cnt in self.inventory.items():
                if cnt > 0 and int(key.split(":", 1)[0]) in ids:
                    out[key] = cnt
            return out
        if "getEquipmentInfoByDefineId" in js:
            cid = int(re.search(r"const id = (\d+);", js).group(1))
            info = self.infos.get(cid)
            return json.loads(json.dumps(info)) if info else None
        if "e4p_needexpinfos" in js:
            cid = int(re.search(r"const id = (\d+);", js).group(1))
            return json.loads(json.dumps(self.rows.get(cid, [])))
        if "e4p_provideexpinfos" in js:
            cid = int(re.search(r"const id = (\d+);", js).group(1))
            return json.loads(json.dumps(self.provide_rows.get(cid, [])))
        if '"2_32_2"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            sti = int(re.search(r'"sti":\s*(\d+)', js).group(1))
            dpi = int(re.search(r'"dpi":\s*(\d+)', js).group(1))
            lvl = int(re.search(r'"lvl":\s*(\d+)', js).group(1))
            slot = self.pet["equipmentSlotVec"][sti]
            key = f"{dpi}:{lvl}"
            if self.inventory.get(key, 0) <= 0:
                return {"ok": True, "params": {"r": 2}}
            old = slot.get("equipment")
            if old:
                cost = self.COST[int(old["level"]) - 1][lvl - 1]
                if self.balances.get("8:33", 0) < cost:
                    return {"ok": True, "params": {"r": 2}}
                self.balances["8:33"] -= cost
                old_key = f"{int(old['defineId'])}:{int(old['level'])}"
                self.inventory[old_key] = self.inventory.get(old_key, 0) + 1
            self.inventory[key] = self.inventory.get(key, 0) - 1
            final_level = max(int(old["level"]), lvl) if old else lvl
            name = self.infos.get(dpi, {}).get("name", "")
            slot["equipment"] = {"defineId": dpi, "level": final_level, "curExp": 0, "name": name}
            return {"ok": True, "params": {"r": 1}}
        if '"2_32_10"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            si = int(re.search(r'"si":\s*(\d+)', js).group(1))
            slot = self.pet["equipmentSlotVec"][si]
            eq = slot.get("equipment")
            if not eq:
                return {"ok": True, "params": {"r": 2}}
            info = self.infos.get(int(eq["defineId"]), {})
            after_id = int(info.get("idAfterBreak") or 0)
            if after_id <= 0 or not info.get("breakable"):
                return {"ok": True, "params": {"r": 2}}
            cost = int(info.get("breakCostStoneNum") or 0)
            if self.balances.get("4:1350", 0) < cost:
                return {"ok": True, "params": {"r": 2}}
            self.balances["4:1350"] -= cost
            target = self.infos.get(after_id, {})
            eq["defineId"] = after_id
            eq["name"] = target.get("name") or info.get("breakTargetName") or ""
            return {"ok": True, "params": {"r": 1}}
        if '"2_32_7"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            sti = int(re.search(r'"sti":\s*(\d+)', js).group(1))
            mm = re.search(r'"eps":\s*(\[[^\]]*\])', js)
            eps = json.loads(mm.group(1)) if mm else []
            slot = self.pet["equipmentSlotVec"][sti]
            eq = slot.get("equipment")
            if not eq or not eps:
                return {"ok": True, "params": {"r": 2}}
            cur_lv = int(eq["level"])
            gain = 0
            for tok in eps:
                did, lv = (int(x) for x in str(tok).split(":"))
                key = f"{did}:{lv}"
                if self.inventory.get(key, 0) <= 0 or lv > cur_lv:
                    return {"ok": True, "params": {"r": 2}}
                info = self.infos.get(did, {})
                if not info.get("canAbsorbed"):
                    return {"ok": True, "params": {"r": 2}}
                prow = next((r for r in self.provide_rows.get(did, []) if r["level"] == lv), None)
                if not prow:
                    return {"ok": True, "params": {"r": 2}}
                self.inventory[key] -= 1
                gain += int(prow["provideValue"])
            max_level = len(self.rows.get(int(eq["defineId"]), []))
            threshold = 0
            if cur_lv < max_level:
                row = next((r for r in self.rows[int(eq["defineId"])] if r["level"] == cur_lv + 1), None)
                threshold = int(row["totalExp"]) if row else 0
            eq["curExp"] = min(threshold, int(eq.get("curExp") or 0) + gain)
            return {"ok": True, "params": {"r": 1}}
        if '"2_32_3"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 99}}
            sti = int(re.search(r'"sti":\s*(\d+)', js).group(1))
            slot = self.pet["equipmentSlotVec"][sti]
            eq = slot.get("equipment")
            if not eq:
                return {"ok": True, "params": {"r": 2}}
            rows = self.rows.get(int(eq["defineId"]), [])
            if int(eq["level"]) >= len(rows):
                return {"ok": True, "params": {"r": 2}}
            row = next((r for r in rows if r["level"] == int(eq["level"]) + 1), None)
            if not row or int(eq.get("curExp") or 0) < int(row["totalExp"]):
                return {"ok": True, "params": {"r": 2}}
            self._deduct(row["costGoldBeen"])
            eq["level"] = int(eq["level"]) + 1
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


def equipment_pet(slot0_equipment=None):
    eq = json.loads(json.dumps(slot0_equipment)) if slot0_equipment else None
    return {
        "id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 2480,
        "equipmentPower": 0, "equipmentMaxPower": 0,
        "equipmentSlotVec": [
            {"slotState": 1 if eq else 0, "equipment": eq},
            {"slotState": 0, "equipment": None},
            {"slotState": 0, "equipment": None},
        ],
    }


def test_equipment_plan_and_blocks():
    mod = load_mod()
    pet = equipment_pet()
    info1 = {"defineId": 1, "name": "杀破狼", "equipable": True, "maxLevel": 6}
    info7 = {"defineId": 7, "name": "小源兽宝宝", "equipable": False, "maxLevel": 1}
    rows = [
        {"name": "杀破狼", "level": 1, "totalExp": 0, "costGoldBeen": ""},
        {"name": "杀破狼", "level": 2, "totalExp": 40, "costGoldBeen": "8:33:100"},
        {"name": "杀破狼", "level": 3, "totalExp": 190, "costGoldBeen": "8:33:500"},
    ]
    plan = mod.make_equipment_plan(pet, 0, "equip", info1, None, {"1:6": 2}, [], {}, {})
    assert plan["feasible"] is True and plan["targetEquipment"]["level"] == 6
    assert plan["inventoryCount"] == 2 and plan["materials"] == []
    missing = mod.make_equipment_plan(pet, 0, "equip", info1, 5, {"1:6": 2}, [], {}, {})
    assert missing["feasible"] is False and "仓库中缺少源兽 1 5 星" in missing["errors"][0]
    exp_item = mod.make_equipment_plan(pet, 0, "equip", info7, 1, {"7:1": 5}, [], {}, {})
    assert exp_item["feasible"] is False and "不可装备" in exp_item["errors"][0]
    bad_slot = mod.make_equipment_plan(pet, 3, "equip", info1, 1, {"1:1": 1}, [], {}, {})
    assert bad_slot["feasible"] is False and "装备槽位不合法" in bad_slot["errors"][0]
    equipped = equipment_pet({"defineId": 1, "level": 5, "curExp": 0, "name": "杀破狼"})
    same = mod.make_equipment_plan(equipped, 0, "equip", info1, 5, {"1:5": 1}, [], {}, {})
    assert same["feasible"] is False and "同种源兽不能替换" in same["errors"][0]
    info2 = {"defineId": 2, "name": "灵狐仙", "equipable": True, "maxLevel": 6}
    replace = mod.make_equipment_plan(equipped, 0, "equip", info2, 1, {"2:1": 1}, [],
                                     {"8:33": 5000}, {"8:33": "金豆"})
    assert replace["feasible"] is True and replace["materials"][0]["need"] == 2500
    poor = mod.make_equipment_plan(equipped, 0, "equip", info2, 1, {"2:1": 1}, [],
                                   {"8:33": 1000}, {"8:33": "金豆"})
    assert poor["feasible"] is False and "金豆不足" in poor["errors"][0]
    no_eq = mod.make_equipment_plan(pet, 0, "levelup", None, None, {}, rows, {}, {})
    assert no_eq["feasible"] is False and "没有装备" in no_eq["errors"][0]
    lv1 = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    not_full = mod.make_equipment_plan(lv1, 0, "levelup", None, None, {}, rows, {}, {})
    assert not_full["feasible"] is False and "经验未满" in not_full["errors"][0]
    ready = equipment_pet({"defineId": 1, "level": 1, "curExp": 40, "name": "杀破狼"})
    up = mod.make_equipment_plan(ready, 0, "levelup", None, None, {}, rows,
                                 {"8:33": 5000}, {"8:33": "金豆"})
    assert up["feasible"] is True and up["targetLevel"] == 2
    assert up["materials"][0]["need"] == 100 and up["requiredExp"] == 40
    lv2 = equipment_pet({"defineId": 1, "level": 2, "curExp": 190, "name": "杀破狼"})
    up2 = mod.make_equipment_plan(lv2, 0, "levelup", None, None, {}, rows,
                                  {"8:33": 5000}, {"8:33": "金豆"})
    assert up2["feasible"] is True and up2["materials"][0]["need"] == 500
    lv3 = equipment_pet({"defineId": 1, "level": 3, "curExp": 190, "name": "杀破狼"})
    maxed = mod.make_equipment_plan(lv3, 0, "levelup", None, None, {}, rows, {}, {})
    assert maxed["feasible"] is False and "已满星" in maxed["errors"][0]
    print("  ok  装备装配 / 替换 / 升星计划、非法槽位、同种降星与资源不足阻断")


def test_equipment_preview_does_not_write():
    mod = load_mod()
    client = FakeEquipmentClient()
    out = mod.run_equipment_task(client, 9, 0, "equip", 1, None, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    print("  ok  装备只读预览不调用写接口")


def test_equipment_equip_apply_and_readback():
    mod = load_mod()
    client = FakeEquipmentClient()
    out = mod.run_equipment_task(client, 9, 0, "equip", 1, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["defineId"] == 1 and out["after"]["equipment"]["level"] == 6
    assert out["delta"]["inventory"]["1:6"] == -1
    assert client.inventory["1:6"] == 1 and client.xt_writes == 1
    print("  ok  装备装配写入一次并回读槽位 / 仓库库存变化")


def test_equipment_levelup_apply_and_readback():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 40, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 1000})
    out = mod.run_equipment_task(client, 9, 0, "levelup", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["defineId"] == 1 and out["after"]["equipment"]["level"] == 2
    assert out["delta"]["equipmentLevel"] == 1
    assert out["delta"]["materials"] == {"8:33": -100}
    assert client.xt_writes == 1
    print("  ok  装备升星写入一次并回读星级 / 金豆扣减")


def test_equipment_server_reject_no_retry():
    mod = load_mod()
    client = FakeEquipmentClient(reject=True)
    out = mod.run_equipment_task(client, 9, 0, "equip", 1, None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.inventory["1:6"] == 2
    print("  ok  装备服务端拒绝时停止且不重试")


def test_equipment_absorb_plan_and_blocks():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    rows = [
        {"name": "杀破狼", "level": 1, "totalExp": 0, "needExp": 40},
        {"name": "杀破狼", "level": 2, "totalExp": 40, "needExp": 150},
        {"name": "杀破狼", "level": 3, "totalExp": 190, "needExp": 400},
    ]
    infos = {1: {"name": "杀破狼", "canAbsorbed": True}, 7: {"name": "小源兽宝宝", "canAbsorbed": True},
             99: {"name": "不可吸收源兽", "canAbsorbed": False}}
    provides = {1: [{"level": 1, "provideType": 0, "provideValue": 10}],
                7: [{"level": 1, "provideType": 0, "provideValue": 100}],
                99: [{"level": 1, "provideType": 0, "provideValue": 100}]}
    specs = [{"defineId": 1, "level": 1, "count": 1}, {"defineId": 7, "level": 1, "count": 1}]
    inv = {"1:1": 3, "7:1": 2}
    plan = mod.make_equipment_plan(pet, 0, "absorb", None, None, inv, rows, {}, {},
                                   absorb_specs=specs, provide_rows_map=provides, material_infos=infos)
    assert plan["feasible"] is True and plan["providedExp"] == 110
    assert plan["remainingExp"] == 40 and plan["expAfterPreview"] == 40
    assert len(plan["absorbMaterials"]) == 2
    partial = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"1:1": 1}, rows, {}, {},
                                      absorb_specs=[{"defineId": 1, "level": 1, "count": 1}],
                                      provide_rows_map=provides, material_infos=infos)
    assert partial["feasible"] is True and partial["providedExp"] == 10
    assert partial["expAfterPreview"] == 10 and partial["remainingExp"] == 40
    high = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"1:3": 1}, rows, {}, {},
                                   absorb_specs=[{"defineId": 1, "level": 3, "count": 1}],
                                   provide_rows_map=provides, material_infos=infos)
    assert high["feasible"] is False and "星级高于当前装备星级" in high["errors"][0]
    non = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"99:1": 1}, rows, {}, {},
                                  absorb_specs=[{"defineId": 99, "level": 1, "count": 1}],
                                  provide_rows_map=provides, material_infos=infos)
    assert non["feasible"] is False and "不可吸收" in non["errors"][0]
    shortage = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"1:1": 0}, rows, {}, {},
                                       absorb_specs=[{"defineId": 1, "level": 1, "count": 2}],
                                       provide_rows_map=provides, material_infos=infos)
    assert shortage["feasible"] is False and "数量不足" in shortage["errors"][0]
    full = equipment_pet({"defineId": 1, "level": 1, "curExp": 40, "name": "杀破狼"})
    full_plan = mod.make_equipment_plan(full, 0, "absorb", None, None, inv, rows, {}, {},
                                        absorb_specs=specs, provide_rows_map=provides, material_infos=infos)
    assert full_plan["feasible"] is False and "经验已满" in full_plan["errors"][0]
    empty = equipment_pet()
    empty_plan = mod.make_equipment_plan(empty, 0, "absorb", None, None, inv, rows, {}, {},
                                         absorb_specs=specs, provide_rows_map=provides, material_infos=infos)
    assert empty_plan["feasible"] is False and "没有装备" in empty_plan["errors"][0]
    print("  ok  装备吸收经验计划、部分吸收、高星 / 不可吸收 / 数量不足 / 满经验 / 空槽阻断")


def test_equipment_absorb_preview_does_not_write():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, inventory={"1:1": 3, "7:1": 2})
    out = mod.run_equipment_task(client, 9, 0, "absorb", None, None, apply=False, settle_seconds=0,
                                 equipment_materials="1:1,7:1")
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["providedExp"] == 110
    print("  ok  装备吸收经验只读预览不调用写接口")


def test_equipment_absorb_apply_and_readback():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, inventory={"1:1": 3, "7:1": 2})
    out = mod.run_equipment_task(client, 9, 0, "absorb", None, None, apply=True, settle_seconds=0,
                                 equipment_materials="1:1,1:1,7:1")
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["curExp"] == 40
    assert out["after"]["equipment"]["level"] == 1
    assert out["delta"]["equipmentCurExp"] == 40
    assert out["delta"]["inventory"] == {"1:1": -2, "7:1": -1}
    assert client.xt_writes == 1
    print("  ok  装备吸收经验写入一次并回读 curExp / 仓库库存变化")


def test_equipment_absorb_reject_no_retry():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, inventory={"1:1": 3}, reject=True)
    out = mod.run_equipment_task(client, 9, 0, "absorb", None, None, apply=True, settle_seconds=0,
                                 equipment_materials="1:1")
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.inventory["1:1"] == 3
    print("  ok  装备吸收经验服务端拒绝时停止且不重试")


def test_equipment_breakthrough_plan_and_blocks():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    info = {"defineId": 1, "name": "杀破狼", "breakable": True, "idAfterBreak": 11,
            "breakCostStoneNum": 20, "breakTargetName": "神·杀破狼"}
    plan = mod.make_equipment_plan(pet, 0, "breakthrough", info, None, {}, [], {"4:1350": 30},
                                   {"4:1350": "突破石"})
    assert plan["feasible"] is True
    assert plan["targetEquipment"]["defineId"] == 11
    assert plan["targetEquipment"]["name"] == "神·杀破狼"
    assert plan["targetLevel"] == 2 and plan["currentExp"] == 5
    assert plan["materials"][0]["key"] == "4:1350" and plan["materials"][0]["need"] == 20
    no_stone = mod.make_equipment_plan(pet, 0, "breakthrough", info, None, {}, [], {"4:1350": 5},
                                       {"4:1350": "突破石"})
    assert no_stone["feasible"] is False and "突破石不足" in no_stone["errors"][0]
    bad_pet = mod.make_equipment_plan(pet, 0, "breakthrough",
                                      {**info, "breakable": False, "idAfterBreak": 11},
                                      None, {}, [], {"4:1350": 30}, {"4:1350": "突破石"})
    assert bad_pet["feasible"] is False and "不满足突破条件" in bad_pet["errors"][0]
    no_target = mod.make_equipment_plan(pet, 0, "breakthrough",
                                        {**info, "idAfterBreak": 0},
                                        None, {}, [], {"4:1350": 30}, {"4:1350": "突破石"})
    assert no_target["feasible"] is False and "不可突破" in no_target["errors"][0]
    empty = mod.make_equipment_plan(equipment_pet(), 0, "breakthrough", info, None, {}, [],
                                    {"4:1350": 30}, {"4:1350": "突破石"})
    assert empty["feasible"] is False and "没有装备" in empty["errors"][0]
    print("  ok  装备突破计划、突破石不足 / 适配不满足 / 无突破目标 / 空槽阻断")


def test_equipment_breakthrough_preview_does_not_write():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 0, "4:1350": 50})
    out = mod.run_equipment_task(client, 9, 0, "breakthrough", None, None, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["targetEquipment"]["defineId"] == 11
    assert client.balances["4:1350"] == 50
    print("  ok  装备突破只读预览不调用写接口")


def test_equipment_breakthrough_apply_and_readback():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 0, "4:1350": 50})
    out = mod.run_equipment_task(client, 9, 0, "breakthrough", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["defineId"] == 11
    assert out["after"]["equipment"]["name"] == "神·杀破狼"
    assert out["after"]["equipment"]["level"] == 2 and out["after"]["equipment"]["curExp"] == 5
    assert out["delta"]["equipmentDefineId"] == 10
    assert out["delta"]["materials"] == {"4:1350": -20}
    assert client.xt_writes == 1
    print("  ok  装备突破写入一次并回读定义变更 / 星级经验保持 / 突破石扣减")


def test_equipment_breakthrough_reject_no_retry():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 0, "4:1350": 50}, reject=True)
    out = mod.run_equipment_task(client, 9, 0, "breakthrough", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["4:1350"] == 50
    print("  ok  装备突破服务端拒绝时停止且不重试")


def test_stargod_wear_plan_and_blocks():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "starGodPowerBefore": 0,
           "curStarGodPower": 500, "battlePower": 1000, "starGodUniquePack": []}
    slots = [
        {"index": 0, "state": 1, "available": True, "defineId": 10, "level": 2, "quality": 3, "changeable": False},
        {"index": 1, "state": 1, "available": True, "defineId": 0, "level": 1, "quality": 0, "changeable": False},
        {"index": 2, "state": 1, "available": True, "defineId": 67, "level": 1, "quality": 6, "changeable": False,
         "itemInfo": {"name": "气贯星河二", "starGodType": 4, "quality": 6, "changeable": False}},
        {"index": 7, "state": 1, "available": True, "defineId": 79, "level": 1, "quality": 5, "changeable": True},
    ]
    info66 = {"defineId": 66, "name": "气贯星河", "starGodType": 4, "quality": 6, "changeable": False}
    info68 = {"defineId": 68, "name": "低品护体", "starGodType": 9, "quality": 2, "changeable": False}
    info75 = {"defineId": 75, "name": "万变红星", "starGodType": 25, "quality": 6, "changeable": True}
    info71 = {"defineId": 71, "name": "禁忌星神", "starGodType": 5, "quality": 6,
              "changeable": False, "jobBlocked": "exclusion", "orgName": "测试精灵"}
    info70 = {"defineId": 70, "name": "高品护体", "starGodType": 9, "quality": 5, "changeable": False}
    cur10 = {"name": "护体", "starGodType": 9, "quality": 3, "changeable": False}
    dup = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info66, 1)
    assert dup["feasible"] is False and "同类的星神" in dup["errors"][0]
    low = mod.make_stargod_wear_plan(pet, slots, 0, "equip", info68, 1, cur10)
    assert low["feasible"] is False and "品质比较高" in low["errors"][0]
    change = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info75, 1)
    assert change["feasible"] is False and "只能装备在万变星神格" in change["errors"][0]
    change2 = mod.make_stargod_wear_plan(pet, slots, 0, "equip",
                                         {"defineId": 79, "name": "万变金星", "starGodType": 24,
                                          "quality": 5, "changeable": True}, 1, cur10)
    assert change2["feasible"] is False and "只能装备在万变星神格" in change2["errors"][0]
    change3 = mod.make_stargod_wear_plan(pet, slots, 7, "equip",
                                         {"defineId": 70, "name": "高品护体", "starGodType": 9,
                                          "quality": 5, "changeable": False}, 1,
                                         {"name": "万变金星", "starGodType": 24, "quality": 5, "changeable": True})
    assert change3["feasible"] is False and "万变格只能装备万变" in change3["errors"][0]
    job = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info71, 1)
    assert job["feasible"] is False and "不适合安装" in job["errors"][0]
    unload_ch = mod.make_stargod_wear_plan(pet, slots, 7, "unload", None, 0,
                                           {"name": "万变金星", "starGodType": 24, "quality": 5, "changeable": True})
    assert unload_ch["feasible"] is False and "万变星神格不支持卸下" in unload_ch["errors"][0]
    unload_empty = mod.make_stargod_wear_plan(pet, slots, 1, "unload", None, 0)
    assert unload_empty["feasible"] is False and "没有星神" in unload_empty["errors"][0]
    ok = mod.make_stargod_wear_plan(pet, slots, 0, "equip", info70, 1, cur10)
    assert ok["feasible"] is True and ok["target"]["defineId"] == 70
    assert ok["slotBefore"]["defineId"] == 10
    print("  ok  星神穿戴计划、同类重复 / 低品质 / 万变格 / 职业限制 / 万变不可卸 / 空槽卸下阻断")


def test_stargod_wear_preview_does_not_write():
    mod = load_mod()
    client = FakeStargodWearClient()
    out = mod.run_stargod_wear_task(client, 9, 0, "equip", 70, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["target"]["defineId"] == 70
    out2 = mod.run_stargod_wear_task(client, 9, 0, "unload", None, apply=False, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is False and client.xt_writes == 0
    print("  ok  星神穿戴/卸下只读预览不调用写接口")


def test_stargod_wear_equip_apply_and_readback():
    mod = load_mod()
    client = FakeStargodWearClient()
    out = mod.run_stargod_wear_task(client, 9, 0, "equip", 70, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["after"]["slot"]["defineId"] == 70
    assert out["after"]["inventory"] == {"70": 0, "10": 2}
    assert out["delta"]["slotDefineId"] == 60
    print("  ok  星神替换写入一次并回读槽位定义 / 目标扣减 / 旧星神回库")


def test_stargod_wear_unload_apply_and_readback():
    mod = load_mod()
    client = FakeStargodWearClient()
    out = mod.run_stargod_wear_task(client, 9, 0, "unload", None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["after"]["slot"]["defineId"] == 0
    assert out["after"]["inventory"] == {"10": 2}
    assert out["delta"]["slotDefineId"] == -10
    print("  ok  星神卸下写入一次并回读槽位清空 / 星神回库")


def test_stargod_wear_reject_no_retry():
    mod = load_mod()
    client = FakeStargodWearClient(reject=True)
    out = mod.run_stargod_wear_task(client, 9, 0, "equip", 70, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    client2 = FakeStargodWearClient(reject=True)
    out2 = mod.run_stargod_wear_task(client2, 9, 0, "unload", None, apply=True, settle_seconds=0)
    assert out2["ok"] is False and out2["applied"] is False and client2.xt_writes == 1
    print("  ok  星神穿戴/卸下服务端拒绝时停止且不重试")


def test_starwheel_twinkle_plan_and_blocks():
    mod = load_mod()
    pet = starwheel_extra_pet()
    plan = mod.make_starwheel_twinkle_plan(pet, [1, 2])
    assert plan["feasible"] is True and plan["twinkleChains"] == [1, 2]
    assert [x["defineId"] for x in plan["twinkleItems"]] == [357, 351]
    unlit = starwheel_extra_pet("0:1|1:1#357:0:0|1:1#351:1:0|1:1#355:1:0|1:1#350:1:0")
    unlit["petAstrolabe"]["chains"][1]["slots"][1]["isLighted"] = False
    p1 = mod.make_starwheel_twinkle_plan(unlit, [1])
    assert p1["feasible"] is False and "尚未点亮" in p1["errors"][0]
    p2 = mod.make_starwheel_twinkle_plan(pet, [0])
    assert p2["feasible"] is False and "没有可闪耀的资深星迹" in p2["errors"][0]
    p3 = mod.make_starwheel_twinkle_plan(pet, [1, 2, 3])
    assert p3["feasible"] is False and "超过上限" in p3["errors"][0]
    tw = starwheel_extra_pet("0:1|1:1#357:1:1|1:1#351:1:0|1:1#355:1:0|1:1#350:1:0")
    # 将嵌套状态也标为已闪耀，模拟真实回读
    tw["petAstrolabe"]["chains"][1]["slots"][1]["isTwinkled"] = True
    p4 = mod.make_starwheel_twinkle_plan(tw, [1])
    assert p4["feasible"] is False and "无需重复设置" in p4["errors"][0]
    p5 = mod.make_starwheel_twinkle_plan(pet, [])
    assert p5["feasible"] is False and "需要 --starwheel-twinkle-chains" in p5["errors"][0]
    print("  ok  星轮闪耀计划、未点亮 / 非资深 / 超上限 / 重复设置 / 空选择阻断")


def test_starwheel_breakthrough_plan_and_blocks():
    mod = load_mod()
    pet = starwheel_extra_pet()
    plan = mod.make_starwheel_breakthrough_plan(pet, {"4:3194": 100}, {"4:3194": "星轮突破石"})
    assert plan["feasible"] is True and plan["materials"][0]["need"] == 60
    unlit = starwheel_extra_pet("0:1|1:0#357:0:0|1:0#351:0:0|1:0#355:0:0|1:0#350:0:0")
    p1 = mod.make_starwheel_breakthrough_plan(unlit, {"4:3194": 100})
    assert p1["feasible"] is False and "需要激活所有非专属星迹" in p1["errors"][0]
    done = starwheel_extra_pet(); done["hasAstrolabeBreakthrough"] = True
    p2 = mod.make_starwheel_breakthrough_plan(done, {"4:3194": 100})
    assert p2["feasible"] is False and "已经突破" in p2["errors"][0]
    no = starwheel_extra_pet(); no["isCanAstrolabeBreakthrough"] = False
    p3 = mod.make_starwheel_breakthrough_plan(no, {"4:3194": 100})
    assert p3["feasible"] is False and "不支持星轮突破" in p3["errors"][0]
    p4 = mod.make_starwheel_breakthrough_plan(pet, {"4:3194": 10}, {"4:3194": "星轮突破石"})
    assert p4["feasible"] is False and "星轮突破石不足" in p4["errors"][0]
    print("  ok  星轮突破计划、未激活 / 已突破 / 不支持 / 突破石不足阻断")


def test_starwheel_twinkle_preview_and_apply():
    mod = load_mod()
    client = FakeStarwheelExtraClient(pet=starwheel_extra_pet())
    out = mod.run_starwheel_twinkle_task(client, 9, "1,2", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    out2 = mod.run_starwheel_twinkle_task(client, 9, "1,2", apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True and client.xt_writes == 1
    assert out2["after"]["twinkledChains"] == [1, 2]
    assert out2["delta"]["twinkledChains"] == [1, 2]
    print("  ok  星轮闪耀只读预览不写入，写入一次并回读闪耀链")


def test_starwheel_breakthrough_preview_and_apply():
    mod = load_mod()
    client = FakeStarwheelExtraClient(pet=starwheel_extra_pet(), balances={"4:3194": 100})
    out = mod.run_starwheel_breakthrough_task(client, 9, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert client.balances["4:3194"] == 100
    out2 = mod.run_starwheel_breakthrough_task(client, 9, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True and client.xt_writes == 1
    assert out2["after"]["hasAstrolabeBreakthrough"] is True
    assert out2["delta"]["materials"] == {"4:3194": -60}
    assert client.balances["4:3194"] == 40
    print("  ok  星轮突破只读预览不写入，写入一次并回读突破状态与材料扣减")


def test_starwheel_twinkle_breakthrough_reject_no_retry():
    mod = load_mod()
    c1 = FakeStarwheelExtraClient(pet=starwheel_extra_pet(), reject=True)
    o1 = mod.run_starwheel_twinkle_task(c1, 9, "1", apply=True, settle_seconds=0)
    assert o1["ok"] is False and o1["applied"] is False and c1.xt_writes == 1
    c2 = FakeStarwheelExtraClient(pet=starwheel_extra_pet(), balances={"4:3194": 100}, reject=True)
    o2 = mod.run_starwheel_breakthrough_task(c2, 9, apply=True, settle_seconds=0)
    assert o2["ok"] is False and o2["applied"] is False and c2.xt_writes == 1
    assert c2.balances["4:3194"] == 100
    print("  ok  星轮闪耀/突破服务端拒绝时停止且不重试")


def test_exp_convert_plan_and_blocks():
    mod = load_mod()
    items = [
        {"id": 177, "name": "20万经验果", "count": 11, "switchExp": 200000},
        {"id": 974, "name": "10万经验果", "count": 44, "switchExp": 100000},
        {"id": 6, "name": "大经验果", "count": 45, "switchExp": 3000},
    ]
    plan = mod.make_exp_convert_plan(603, items, 450000)
    assert plan["feasible"] is True and plan["totalGain"] == 600000
    assert [(x["id"], x["take"]) for x in plan["selected"]] == [(177, 3)]
    assert plan["payload"] == "177:3"
    poor = mod.make_exp_convert_plan(603, items, 99999999)
    assert poor["feasible"] is False and "经验果不足" in poor["errors"][0]
    zero = mod.make_exp_convert_plan(603, items, 0)
    assert zero["feasible"] is False and "必须为正数" in zero["errors"][0]
    print("  ok  经验果转换计划、贪心选择与不足阻断")


def test_exp_convert_preview_apply_and_readback():
    mod = load_mod()
    c1 = FakeClient(exp_pool=603, exp_fruits={177: 11, 974: 44})
    out = mod.run_exp_convert_task(c1, 450000, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert not any(m == "switchExp" for _, m, _, _ in c1.calls)
    c2 = FakeClient(exp_pool=603, exp_fruits={177: 11, 974: 44})
    out2 = mod.run_exp_convert_task(c2, 450000, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True
    assert c2.exp_pool == 600603 and c2.exp_fruits[177] == 8 and c2.exp_fruits[974] == 44
    assert out2["after"]["expPool"] == 600603
    assert out2["delta"]["expPool"] == 600000
    assert sum(1 for _, m, _, _ in c2.calls if m == "switchExp") == 1
    print("  ok  经验果转换预览不写入，写入一次并回读经验池与库存")


def test_exp_convert_read_failure_not_zero():
    mod = load_mod()
    c = FakeClient(exp_pool=603, exp_fruits={177: 11})
    c.eval = lambda js: {"ok": False, "errors": ["读取失败：4:177 20万经验果"]}
    out = mod.run_exp_convert_task(c, 1000, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "读取失败" in out["errors"][0]
    assert not any(m == "switchExp" for _, m, _, _ in c.calls)
    print("  ok  经验果读取失败时阻断并保留错误，不当成 0")


def test_levelup_auto_convert_exp():
    mod = load_mod()
    c = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                   exp_pool=10, exp_table={1: 100, 2: 300}, exp_fruits={177: 1})
    preview = mod.run_task(c, 9, "one", apply=False, settle_seconds=0, auto_convert_exp=True)
    assert preview["ok"] is True and preview["applied"] is False
    assert preview["plan"]["feasible"] is True
    assert preview["expConvert"]["plan"]["totalGain"] == 200000
    assert not any(m in ("switchExp", "levelUp") for _, m, _, _ in c.calls)
    out = mod.run_task(c, 9, "one", apply=True, settle_seconds=0, auto_convert_exp=True)
    assert out["ok"] is True and out["applied"] is True
    assert out["expConvert"]["applied"] is True
    assert out["after"]["level"] == 2 and c.exp_pool == 200010 - 200
    assert c.exp_fruits[177] == 0
    assert sum(1 for _, m, _, _ in c.calls if m == "switchExp") == 1
    assert sum(1 for _, m, _, _ in c.calls if m == "levelUp") == 1
    print("  ok  升级经验池不足时自动转换经验果并完成升级")


def main():
    test_exp_convert_plan_and_blocks()
    test_exp_convert_preview_apply_and_readback()
    test_exp_convert_read_failure_not_zero()
    test_levelup_auto_convert_exp()
    test_compute_target_level()
    test_make_plan_blocks_full_and_insufficient_exp()
    test_preview_does_not_write()
    test_apply_and_readback()
    test_insufficient_exp_blocks_write()
    test_talent_plan_and_blocks()
    test_talent_preview_does_not_write()
    test_talent_apply_and_readback()
    test_talent_insufficient_gold_blocks_write()
    test_talent_server_reject_no_retry()
    test_talent_star_plan_and_blocks()
    test_talent_star_preview_does_not_write()
    test_talent_star_exchange_apply_and_readback()
    test_talent_star_recombine_apply_and_readback()
    test_talent_star_reject_no_retry()
    test_stargod_plan_and_blocks()
    test_stargod_preview_does_not_write()
    test_stargod_apply_and_readback()
    test_stargod_server_reject()
    test_starwheel_parse_state()
    test_starwheel_plan_and_blocks()
    test_starwheel_preview_does_not_write()
    test_starwheel_apply_and_readback()
    test_starwheel_second_step_uses_next_trace_define()
    test_starwheel_server_reject_no_retry()
    test_source_plan_and_blocks()
    test_source_preview_does_not_write()
    test_source_star_apply_and_readback()
    test_source_stage_apply_and_readback()
    test_source_stage_max_apply_and_readback()
    test_source_server_reject_no_retry()
    test_badge_plan_and_blocks()
    test_badge_preview_does_not_write()
    test_badge_upgrade_apply_and_readback()
    test_badge_activate_apply_and_readback()
    test_badge_server_reject_no_retry()
    test_proficient_plan_and_blocks()
    test_proficient_preview_does_not_write()
    test_proficient_select_apply_and_readback()
    test_proficient_upgrade_apply_and_readback()
    test_proficient_server_reject_no_retry()
    test_equipment_plan_and_blocks()
    test_equipment_preview_does_not_write()
    test_equipment_equip_apply_and_readback()
    test_equipment_levelup_apply_and_readback()
    test_equipment_server_reject_no_retry()
    test_equipment_absorb_plan_and_blocks()
    test_equipment_absorb_preview_does_not_write()
    test_equipment_absorb_apply_and_readback()
    test_equipment_absorb_reject_no_retry()
    test_equipment_breakthrough_plan_and_blocks()
    test_equipment_breakthrough_preview_does_not_write()
    test_equipment_breakthrough_apply_and_readback()
    test_equipment_breakthrough_reject_no_retry()
    test_stargod_wear_plan_and_blocks()
    test_stargod_wear_preview_does_not_write()
    test_stargod_wear_equip_apply_and_readback()
    test_stargod_wear_unload_apply_and_readback()
    test_stargod_wear_reject_no_retry()
    test_starwheel_twinkle_plan_and_blocks()
    test_starwheel_breakthrough_plan_and_blocks()
    test_starwheel_twinkle_preview_and_apply()
    test_starwheel_breakthrough_preview_and_apply()
    test_starwheel_twinkle_breakthrough_reject_no_retry()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()