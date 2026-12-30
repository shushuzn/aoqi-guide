#!/usr/bin/env python3
"""aoqi-cultivate.py 测试共用的加载器与假客户端。"""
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

    def __init__(self, slots=None, inventory=None, reject=False, unique_pack=None, unlock_pack=0):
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
        self.unique_pack = list(unique_pack if unique_pack is not None else [])
        self.unlock_pack = int(unlock_pack or 0)
        self.items = {}
        self.diamond = 0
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
        if (service, method) in (("PetDataService", "getMyPets"),
                                 ("PetDataService", "getMyPetByPetId")):
            pet = {
                "id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 1000,
                "curStarGodPower": 500, "equipmentSlotVec": [],
                "starGodUniquePack": list(self.unique_pack), "starGodUnLockPack": self.unlock_pack,
                "starGod": {"slots": json.loads(json.dumps(self.slots))},
            }
            return {"ok": True, "value": [pet] if method == "getMyPets" else pet}
        if (service, method) == ("ItemService", "getMyItemQuantityById"):
            return {"ok": True, "value": int(self.items.get(int(args[0]), 0))}
        if (service, method) == ("MoneyService", "getMoneyByMoneytpye"):
            return {"ok": True, "value": int(self.diamond)}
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
            if len(self.unique_pack) >= 4 + self.unlock_pack:
                return {"ok": True, "params": {"r": 307}}
            old = int(slot["defineId"])
            self.unique_pack.append(old)
            slot["defineId"] = 0
            slot["quality"] = 0
            slot["level"] = 1
            return {"ok": True, "params": {"r": 1}}
        if '"2_4_Z"' in js:
            self.xt_writes += 1
            if self.reject:
                return {"ok": True, "params": {"r": 74}}
            uln = int(re.search(r'"uln":\s*(\d+)', js).group(1))
            costs = load_mod().STARGOD_PACK_UNLOCK_COSTS[self.unlock_pack:self.unlock_pack + uln]
            if uln <= 0 or len(costs) != uln:
                return {"ok": True, "params": {"r": 2}}
            item_cost = sum(c[0] for c in costs)
            diamond_cost = sum(c[1] for c in costs)
            if self.items.get(3090, 0) < item_cost or self.diamond < diamond_cost:
                return {"ok": True, "params": {"r": 2}}
            self.items[3090] = self.items.get(3090, 0) - item_cost
            self.diamond -= diamond_cost
            self.unlock_pack += uln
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


def stargod_pet():
    slots = [{"index": i, "state": 0, "defineId": 0, "level": 1, "quality": 0, "changeable": False}
             for i in range(8)]
    slots[0] = {"index": 0, "state": 1, "defineId": 10, "level": 1, "quality": 5, "changeable": False}
    slots[7] = {"index": 7, "state": 1, "defineId": 79, "level": 1, "quality": 5, "changeable": True}
    return {"id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 1000,
            "curStarGodPower": 140, "dictData": {"stargodSlotMaxLevel": 8},
            "starGod": {"slots": slots}}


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
