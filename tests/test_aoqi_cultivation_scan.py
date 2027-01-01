#!/usr/bin/env python3
"""aoqi-cultivation-scan.py 参数、只读范围与汇总逻辑的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-cultivation-scan.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivation_scan_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_eras_and_js():
    mod = load_mod()
    assert mod.parse_eras("灵初,神运") == ["灵初", "神运"]
    assert mod.parse_eras(" 灵初，神运 ") == ["灵初", "神运"]
    js = mod.build_scan_js(["灵初", "神运"], 1000)
    assert 'const eras = ["灵初", "神运"];' in js
    assert "const throttleMs = 1000;" in js
    assert "pd.getMyPets(0, true)" in js
    assert "viewAllPetInWarehouse" in js and "viewSinglePet" in js
    assert "petBuild" in js and "pro_gifted" in js and "pro_stargod" in js
    assert "pro_sacredEquipment" in js and "pro_badge" in js and "pro_astrolabe" in js
    assert "sendPet2Storage" not in js and "sendPet2Package" not in js
    assert "subsystemCounts" in js and "warehouseSkippedOldEra" in js
    assert "hasAstrolabeBreakthrough" in js and "astrolabeMaxTwinkleCounts" in js
    assert "getBadgeJobDefine" in js and "jobMaxLevel" in js
    assert "isGiftPerfect" in js and "isGiftMaxMatch" in js and "isGiftMaxLevel" in js
    assert "hadOpenHigherGift" in js and "gift: n(p.gift)" in js
    assert "defineId = n(field(s, ['defineId', '_defineId'], 0))" in js
    assert "level: n(field(s, ['_level', 'level'], 0))" in js
    assert "isSenior: isSenior" in js and "senior: senior" in js
    assert "readEquipmentCandidates" in js and "candidates: candidates" in js
    assert "maxLevel: n(p.dictData ? field(p.dictData, ['stargodSlotMaxLevel'], 0) : 0)" in js
    assert "changeable: changeable" in js
    assert "stargodCatalog" in js and "readStargodCatalog" in js
    assert "getStarGodItemById" in js and "getStarGodTypeData" in js and "getMyItemQuantityById" in js
    assert "if (it.quality < 5 || it.changeable || it.limited) continue;" in js
    assert "starGodUniquePack" in js and "jobs: safeRead" in js
    assert "level: safeRead" in js and "power: safeRead" in js
    assert "pack:item " in js and "warehouse:list " in js and "warehouse:item " in js
    assert "ensurePetDataHydrated(pd)" in js and "resetPetBuildCache(pet)" in js
    assert "A.PetDataItem" in js and "ItemCtor.create" in js and "config/petdata.json.aqz" in js
    assert "petdata:" in js and "power: safeRead('power', () => n(pet.battlePower" in js
    assert "out.errs.push('pet:' + bag" in js
    assert "if (pet && add(pet, 'vip')) out.warehouseFetched++;" in js
    assert "readBalances" in js and "getMoneyByMoneytpye(33)" in js
    assert "nextUpgradeMaterial" in js and "readBadgeJob" in js and "badgeJobCache" in js
    assert "sourceStarCostCache" in js and "sourceStageCostCache" in js
    assert "getAllEquipmentCached" in js
    assert "defineId: n(e.defineId" in js and "curExp: rawExp === null" in js
    assert "[90, 1350, 1384, 1098, 2076, 2078, 3194]" in js
    assert "if (id === 90 && starGodSvc) outB.items[String(id)] = n(starGodSvc.getMyItemQuantityById(id));" in js
    assert "onlyPetIds" in js and "allowedPid" in js
    js_filtered = mod.build_scan_js(["灵初"], 0, [9, 246])
    assert "const onlyPetIds = [9, 246];" in js_filtered
    assert "allowedPid(pid)" in js_filtered
    assert "matchesTarget(name, pid)" in js_filtered
    assert "const matchesTarget = (name, pid) => onlyPetIds.length > 0 ? allowedPid(pid) : inEra(name);" in js_filtered
    assert "equipmentType: n(info.equipmentType || 0)" in js
    assert "indexEraNames" in js and "诸神禁忌·修伯里斯" in mod.load_index_era_names(["灵初"])
    js_era = mod.build_scan_js(["灵初"], 0, index_era_names=["诸神禁忌·修伯里斯"])
    assert '"诸神禁忌·修伯里斯"' in js_era and "__INDEX_ERA_NAMES__" not in js_era
    print("  ok  培养状态统一查询默认限定时代、只读接口、petIds 过滤与培养子系统字段")


def test_merge_scan_state_keeps_untouched_pets():
    mod = load_mod()
    prev = {"pets": [{"id": 1, "power": 100}, {"id": 2, "power": 200}],
            "balances": {"gold": 1}, "collectedAt": "t1"}
    new = {"pets": [{"id": 2, "power": 250}], "balances": {"gold": 0},
           "stargodCatalog": {"items": []}, "collectedAt": "t2"}
    merged = mod.merge_scan_state(prev, new)
    by_id = {p["id"]: p for p in merged["pets"]}
    assert by_id[1]["power"] == 100 and by_id[2]["power"] == 250
    assert merged["balances"]["gold"] == 0 and merged["collectedAt"] == "t2"
    assert merged["stargodCatalog"] == {"items": []}
    print("  ok  局部重扫只替换目标精灵并合并最新余额/星神目录")


def test_summarize():
    mod = load_mod()
    out = mod.summarize(
        {
            "pets": [{"id": 1}, {"id": 2}],
            "packTargeted": 2,
            "warehouseTargeted": 0,
            "warehouseSkippedOldEra": 5,
            "warehouseFetched": 0,
            "warehouseFailed": 0,
            "subsystemCounts": {"talent": 2, "stargod": 2},
            "stargodCatalog": {"items": [{"id": 1}], "inventory": {"1": 2}},
            "errs": [],
            "elapsedSec": 1.2,
        }
    )
    assert out["pets"] == 2 and out["packTargeted"] == 2
    assert out["warehouseSkippedOldEra"] == 5
    assert out["subsystemCounts"]["talent"] == 2
    assert out["stargodCatalogItems"] == 1 and out["stargodInventoryKinds"] == 1
    assert out["elapsedSec"] == 1.2
    print("  ok  培养状态查询汇总")




def test_merge_scan_state_rejects_malformed_inputs():
    mod = load_mod()
    for prev, new, needle in (
        ("bad", {"pets": []}, "prev 必须是 JSON 对象"),
        ({"pets": []}, [], "new 必须是 JSON 对象"),
        ({"pets": "bad"}, {"pets": []}, "pets必须是列表：prev"),
        ({"pets": []}, {"pets": ["bad"]}, "pets存在非对象条目（第 0 项）：new"),
        ({"pets": [{"id": "bad"}]}, {"pets": []}, "prev pets 第 0 项 id 非法"),
        ({"pets": []}, {"pets": [{"id": 0}]}, "new pets 第 0 项 id 必须为正整数"),
        ({"pets": []}, {"pets": [{"id": True}]}, "new pets 第 0 项 id 非法"),
    ):
        try:
            mod.merge_scan_state(prev, new)
            raise AssertionError(f"畸形局部重扫输入应报错：{prev!r} / {new!r}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    print("  ok  局部重扫合并拒绝非对象/畸形 pets 与非法 id")



def test_scan_result_ok_requires_clean_pet_scan():
    mod = load_mod()
    assert mod.scan_result_ok({"pets": [{"id": 1}], "errs": [], "warehouseFailed": 0}) is True
    assert mod.scan_result_ok({"pets": [], "errs": ["pet:pack:boom"], "warehouseFailed": 0}) is False
    assert mod.scan_result_ok({"pets": [{"id": 1}], "errs": [], "warehouseFailed": 1}) is False
    assert mod.scan_result_ok({"pets": "bad", "errs": []}) is False
    assert mod.scan_result_ok(None) is False
    print("  ok  培养状态扫描失败判定：存在精灵错误或仓库失败时拒绝覆盖主快照")

def main():
    test_eras_and_js()
    test_merge_scan_state_keeps_untouched_pets()
    test_summarize()
    test_merge_scan_state_rejects_malformed_inputs()
    test_scan_result_ok_requires_clean_pet_scan()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()