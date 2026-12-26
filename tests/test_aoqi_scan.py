#!/usr/bin/env python3
"""scripts/aoqi-scan.py 候选池刷新回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
REPO = os.path.dirname(HERE)


def load_scan():
    spec = importlib.util.spec_from_file_location("aoqi_scan", os.path.join(SCRIPTS, "aoqi-scan.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_regen_prefers_current_pets_over_stale_owned():
    mod = load_scan()
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    sid = str(idx["rows"][0][0])
    name = idx["rows"][0][1]
    other_sid = str(idx["rows"][1][0]) if len(idx["rows"]) > 1 else sid
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        pool_path = os.path.join(td, "aoqi-own-pool.json")
        modeled_path = os.path.join(td, "modeled.json")
        # 旧缓存 owned 字段里只有过期 id；pets 里才是当前可匹配的完整列表
        json.dump({"schema": "aoqi-owned/1", "pets": [{"name": name, "raceId": 1}], "owned": [other_sid]},
                  open(owned_path, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"ids": [sid, other_sid]}, open(modeled_path, "w", encoding="utf-8"), ensure_ascii=False)
        old_modeled = mod.MODELED_FILE
        mod.MODELED_FILE = modeled_path
        try:
            pool = mod.regen_pool_from_owned(owned_path, pool_path)
        finally:
            mod.MODELED_FILE = old_modeled
        assert pool == [sid], pool
        saved = json.load(open(pool_path, encoding="utf-8"))
        assert saved["own_pool"] == [sid], saved
    print("  ok  regen_pool_from_owned 用 pets 重新匹配，不沿用过期 owned 字段")


def test_regen_falls_back_to_owned_without_pets():
    mod = load_scan()
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        pool_path = os.path.join(td, "aoqi-own-pool.json")
        modeled_path = os.path.join(td, "modeled.json")
        json.dump({"schema": "aoqi-owned/1", "owned": ["123", "456"]},
                  open(owned_path, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"ids": ["123", "789"]}, open(modeled_path, "w", encoding="utf-8"), ensure_ascii=False)
        old_modeled = mod.MODELED_FILE
        mod.MODELED_FILE = modeled_path
        try:
            pool = mod.regen_pool_from_owned(owned_path, pool_path)
        finally:
            mod.MODELED_FILE = old_modeled
        assert pool == ["123"], pool
    print("  ok  regen_pool_from_owned 无 pets 时回退读取 owned 字段")


def test_panels_from_pets_maps_complete_panel_by_sid():
    mod = load_scan()
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    sid = str(idx["rows"][0][0])
    name = idx["rows"][0][1]
    panel = {"life": 100, "pa": 20, "pd": 30, "ma": 40, "md": 50, "speed": 60}
    pets = [
        {"raceId": 1, "id": 2, "name": name, "panel": dict(panel)},
        {"raceId": 3, "id": 4, "name": "查无此精灵XYZ", "panel": dict(panel)},
        {"raceId": 5, "id": 6, "name": name, "panel": {"life": 100, "speed": 1}},
        {"raceId": 7, "id": 8, "name": name},
    ]
    got = mod.panels_from_pets(pets)
    assert got == {sid: panel}, got
    print("  ok  panels_from_pets 按 sid 汇总完整六维面板，跳过未匹配/不完整条目")


def test_panels_from_pets_disambiguates_attr_and_allows_zero_defence():
    mod = load_scan()
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    rows = {r[0]: r for r in idx["rows"]}
    assert 308743 in rows and 308744 in rows
    panel = {"life": 5040, "pa": 4585, "pd": 2548, "ma": 3090, "md": 2405, "speed": 37}
    other = next(r for r in idx["rows"] if r[0] not in (308743, 308744))
    zero_def = {"life": 10, "pa": 1, "pd": 0, "ma": 1, "md": 0, "speed": 1}
    pets = [
        {"raceId": 1, "id": 166, "name": "不灭者·巴兰", "attr": "神光", "panel": panel},
        {"raceId": 2, "id": 200, "name": other[1], "panel": zero_def},
    ]
    got = mod.panels_from_pets(pets)
    assert got.get("308743") == panel, got
    assert got.get(str(other[0])) == zero_def, got
    owned, _unmatched = mod.match_pets([{"raceId": 1, "id": 166, "name": "不灭者·巴兰", "attr": "神光"}])
    assert owned == ["308743"], owned
    print("  ok  panels_from_pets/match_pets 同名多属性按属性消歧，且保留 1 级精灵的 0 防御面板")


def test_regen_panels_from_owned_writes_map():
    mod = load_scan()
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    sid = str(idx["rows"][0][0])
    name = idx["rows"][0][1]
    panel = {"life": 123, "pa": 45, "pd": 67, "ma": 89, "md": 10, "speed": 12}
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        panels_path = os.path.join(td, "aoqi-own-panels.json")
        json.dump({"schema": "aoqi-owned/1", "pets": [{"raceId": 1, "id": 2, "name": name, "panel": panel}]},
                  open(owned_path, "w", encoding="utf-8"), ensure_ascii=False)
        got = mod.regen_panels_from_owned(owned_path, panels_path)
        assert got == {sid: panel}, got
        saved = json.load(open(panels_path, encoding="utf-8"))
        assert saved == {sid: panel}, saved
    print("  ok  regen_panels_from_owned 从缓存面板写出 confirm 可用的 sid 映射")


def main():
    test_regen_prefers_current_pets_over_stale_owned()
    test_regen_falls_back_to_owned_without_pets()
    test_panels_from_pets_maps_complete_panel_by_sid()
    test_panels_from_pets_disambiguates_attr_and_allows_zero_defence()
    test_regen_panels_from_owned_writes_map()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()