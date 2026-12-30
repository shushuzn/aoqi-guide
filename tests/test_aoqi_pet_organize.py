#!/usr/bin/env python3
"""aoqi-pet-organize.py 参数、安全开关与汇总逻辑的离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-pet-organize.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_organize_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_parse_eras():
    mod = load_mod()
    assert mod.parse_eras("灵初,神运") == ["灵初", "神运"]
    assert mod.parse_eras(" 灵初，神运 ") == ["灵初", "神运"]
    print("  ok  按时代整理脚本解析目标时代")


def test_js_dry_run_and_apply_switch():
    mod = load_mod()
    dry = mod.build_organize_js(["灵初", "神运"], False, 1050, 8000)
    assert 'const eras = ["灵初", "神运"];' in dry
    assert "const APPLY = false;" in dry
    assert "const throttleMs = 1050;" in dry
    assert "const waitMs = 8000;" in dry
    assert "sendPet2Storage" in dry and "sendPet2Package" in dry
    assert "PACK_SEQUENCE_UPDATE" in dry
    assert "sendPetToPackageWithNoPanel" not in dry
    assert "final pack would exceed capacity" in dry
    assert "remainingPackOtherEraIds" in dry
    assert "!APPLY" in dry
    apply = mod.build_organize_js(["灵初", "神运"], True, 1200, 9000)
    assert "const APPLY = true;" in apply
    assert "const throttleMs = 1200;" in apply
    assert "const waitMs = 9000;" in apply
    assert "function classifyWriteResp" in apply and "__WRITE_RESP_CLASSIFIER__" not in apply
    assert "classifyMoveResp" in apply and "ambiguousConfirmedWrite" in apply
    print("  ok  默认只读预览、显式 --apply、共享 JS 分类器注入与不满包替换的安全开关")


def test_js_ambiguous_write_confirm_by_readback():
    mod = load_mod()
    js = mod.build_organize_js(["灵初"], True, 0, 1500)
    runner = r"""
const fs = require('fs');
const js = fs.readFileSync(0, 'utf8');
let pack = [{id: 1, raceId: 1001, name: '[神运]旧宠', level: 100, isRentPet: false}];
const wh = [{id: 2, raceId: 1002, name: '[灵初]新宠', level: 100, isRentPet: false}];
const pd = {
  getPackCapacity: () => 10,
  getMyPets: () => pack.map((p) => Object.assign({}, p)),
  addEventListener: () => {},
  removeEventListener: () => {},
  sendPet2Storage: (id) => {
    pack = pack.filter((p) => p.id !== id);
    wh.push({id: 1, raceId: 1001, name: '[神运]旧宠', level: 100, isRentPet: false});
    throw new Error('post-storage disconnect');
  },
  sendPet2Package: (id) => {
    const idx = wh.findIndex((p) => p.id === id);
    if (idx >= 0) pack.push(wh.splice(idx, 1)[0]);
    throw new Error('post-package disconnect');
  },
};
const ws = { viewAllPetInWarehouse: (cb) => cb(wh.map((p) => Object.assign({}, p))) };
global.window = { AQLib: {
  ServiceContainer: { getService: (name) => (name === 'PetDataService' ? pd : ws) },
  PetDataType: { PK_PET: 0 },
  PetDataEvent: { PACK_SEQUENCE_UPDATE: 'evt' },
} };
Promise.resolve(eval(js)).then((out) => console.log(JSON.stringify(out)));
"""
    proc = subprocess.run(["node", "-e", runner], input=js, text=True,
                          capture_output=True, timeout=15, check=True)
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["ok"] is True, out
    assert out["writeAttempted"] == 2 and out["writeOk"] == 0, out
    assert out["ambiguousWrite"] == 2 and out["ambiguousConfirmedWrite"] == 2, out
    assert out["ambiguousPendingWrite"] == 0, out
    assert out["verifiedByReadback"] is True and len(out["warnings"]) == 2, out
    assert len(out["phaseA"]["moved"]) == 1 and len(out["phaseB"]["fetched"]) == 1, out
    summary = mod.summarize(out)
    assert summary["ambiguousConfirmedWrite"] == 2 and summary["ambiguousPendingWrite"] == 0
    assert summary["verifiedByReadback"] is True
    assert len(summary["warnings"]) == 2
    print("  ok  整理背包写后异常按状态回读确认并累计写统计")


def test_summarize():
    mod = load_mod()
    dry = mod.summarize(
        {
            "applied": False,
            "ok": True,
            "capacity": 84,
            "plan": {
                "toStorageCount": 2,
                "toBagCount": 3,
                "stayInPackCount": 4,
                "projectedPackCount": 7,
            },
            "errors": [],
        }
    )
    assert dry["applied"] is False
    assert dry["toStorage"] == 2 and dry["toBag"] == 3
    assert dry["projectedPackCount"] == 7 and dry["capacity"] == 84
    applied = mod.summarize(
        {
            "applied": True,
            "ok": False,
            "phaseA": {"moved": [{"id": 1}], "failed": None},
            "phaseB": {"fetched": [], "failed": {"id": 9, "error": "timeout"}},
            "final": {"packCount": 1},
            "errors": ["phaseB stopped"],
        }
    )
    assert applied["applied"] is True
    assert applied["movedToStorage"] == 1 and applied["fetchedToBag"] == 0
    assert applied["failed"] == {"id": 9, "error": "timeout"}
    assert applied["ok"] is False
    print("  ok  预览与执行结果汇总")


def main():
    test_parse_eras()
    test_js_dry_run_and_apply_switch()
    test_js_ambiguous_write_confirm_by_readback()
    test_summarize()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()