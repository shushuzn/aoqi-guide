#!/usr/bin/env python3
"""scripts/aoqi-scan.py 候选池刷新回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def load_scan():
    spec = importlib.util.spec_from_file_location("aoqi_scan", os.path.join(HERE, "aoqi-scan.py"))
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


def main():
    test_regen_prefers_current_pets_over_stale_owned()
    test_regen_falls_back_to_owned_without_pets()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()