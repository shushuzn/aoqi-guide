#!/usr/bin/env python3
"""fetch_h5_evo_config.py 离线回归测试：`python3 tests/test_fetch_h5_evo_config.py`。"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "fetch_h5_evo_config.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("fetch_h5_evo_config_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_entries():
    mod = load_mod()
    evo_config = {
        "7403": [7403, "目标名", 3, "5990#bad#7403", 0, "321581"],
        "100": [100, "新获得", 1, "1", 0, "9"],
        "200": [0, "备用名", 2, "10#11", 0, "77"],
        "300": [300, "无前置", 2, "", 0, "1"],
        "400": [400, "自前置", 3, "400", 0, "2"],
        "bad": "not-list",
    }
    pet_dict = {
        "7403": [7403, "目标名"],
        "5990": [5990, "前置名"],
        "200": [200, "字典名"],
        "10": [10, "前置A"],
        "11": [],
    }
    entries = mod.build_entries(evo_config, pet_dict)
    assert set(entries) == {"7403", "200"}, entries
    e7403 = entries["7403"]
    assert e7403 == {
        "raceId": 7403,
        "name": "目标名",
        "evoType": 3,
        "evoTypeLabel": "新获得或进化",
        "requiredRaces": [5990],
        "requiredNames": ["前置名"],
        "cmdEvoId": 321581,
    }, e7403
    e200 = entries["200"]
    assert e200["raceId"] == 200 and e200["name"] == "字典名"
    assert e200["evoType"] == 2 and e200["evoTypeLabel"] == "仅放入进化"
    assert e200["requiredRaces"] == [10, 11]
    assert e200["requiredNames"] == ["前置A", "raceId 11"]
    assert e200["cmdEvoId"] == 77
    print("  ok  build_entries 过滤 evoType 1、去重自身前置、补全前置/目标名称")


def test_load_pet_dictionary_json_and_aqz():
    mod = load_mod()
    payload = {"1": [1, "测试精灵"]}
    with tempfile.TemporaryDirectory() as td:
        plain = os.path.join(td, "dict.json")
        with open(plain, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        assert mod.load_pet_dictionary(plain) == payload
        aqz = os.path.join(td, "dict.json.aqz")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("petdictionarydata.json", json.dumps(payload, ensure_ascii=False))
        with open(aqz, "wb") as f:
            f.write(b"PK" + buf.getvalue()[2:])
        assert mod.load_pet_dictionary(aqz) == payload
    print("  ok  load_pet_dictionary 支持普通 JSON 与 PK 开头的 aqz zip")


def test_offline_cli_generates_config():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        cfg = os.path.join(td, "petevoconfig.json")
        dic = os.path.join(td, "petdictionarydata.json")
        out = os.path.join(td, "out", "pet-evo-config.json")
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump({"7403": [7403, "目标名", 3, "5990", 0, "321581"]}, f, ensure_ascii=False)
        with open(dic, "w", encoding="utf-8") as f:
            json.dump({"7403": [7403, "目标名"], "5990": [5990, "前置名"]}, f, ensure_ascii=False)
        rc = mod.main(["--config", cfg, "--dictionary", dic, "--out", out])
        assert rc == 0
        with open(out, encoding="utf-8") as f:
            data = json.load(f)
        assert data["schema"] == "aoqi-pet-evo-config/1"
        assert data["source"].endswith("petevoconfig.json + " + mod.PET_DICT_URL)
        assert data["entries"]["7403"]["cmdEvoId"] == 321581
    print("  ok  --config/--dictionary/--out 离线生成配置")


def main():
    test_build_entries()
    test_load_pet_dictionary_json_and_aqz()
    test_offline_cli_generates_config()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
