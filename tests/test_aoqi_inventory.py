#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-inventory.py 经验果库存目录与只读汇总的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(name, filename):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_catalog_and_selection():
    mod = load_mod("aoqi_inventory_for_test", "aoqi-inventory.py")
    catalog = mod.load_catalog()
    items = catalog["items"]
    assert len(items) == 17 and len({(x["type"], x["id"]) for x in items}) == 17
    by_id = {x["id"]: x["name"] for x in items}
    assert by_id[6] == "大经验果" and by_id[7] == "超级经验果"
    assert by_id[177] == "20万经验果" and by_id[731] == "100万经验果"
    assert by_id[974] == "10万经验果" and by_id[586] == "一万经验果"
    selected, label = mod.select_items(catalog)
    assert label == "经验果" and len(selected) == 17
    one, _ = mod.select_items(catalog, category="100万")
    assert len(one) == 1 and one[0]["id"] == 731
    picked, label = mod.select_items(catalog, item_specs=["4:177", "731", "4:177", "4:9999"])
    assert label == "指定条目"
    assert [(x["id"], x["name"]) for x in picked] == [
        (177, "20万经验果"), (731, "100万经验果"), (9999, "类型4#9999")]
    for bad in (["abc"], ["0"], ["4:0"], ["-1"]):
        try:
            mod.select_items(catalog, item_specs=bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应拒绝非法 --item：{bad}")
    print("  ok  经验果官方目录 17 项、分类/指定条目选择与非法输入拒绝")


def test_read_js_syntax():
    mod = load_mod("aoqi_inventory_for_test", "aoqi-inventory.py")
    items, _ = mod.select_items(mod.load_catalog())
    js = mod.build_read_js(items)
    assert "getMyMaterilaById" in js and "cfg.items" in js and "it.type" in js
    assert "读取失败" in js and "out.ok = out.errors.length === 0" in js
    node = shutil.which("node")
    assert node, "需要 node 做 JS 语法检查"
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
        path = f.name
    try:
        proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
        assert proc.returncode == 0, f"只读 JS 语法错误：{proc.stderr}"
    finally:
        os.unlink(path)
    print("  ok  只读 JS 逐项读取全部经验果且语法通过")


def test_summarize_keeps_failures_visible():
    mod = load_mod("aoqi_inventory_for_test", "aoqi-inventory.py")
    catalog = mod.load_catalog()
    items = catalog["items"][:2]
    ok_snap = {
        "ok": True, "errors": [], "readAt": "2026-12-27T00:00:00Z",
        "items": [{"type": 4, "id": 6, "name": "大经验果", "count": 45},
                  {"type": 4, "id": 7, "name": "超级经验果", "count": 52}],
    }
    res = mod.summarize(ok_snap, items, "经验果")
    assert res["ok"] is True and res["totalCount"] == 97 and res["nonzeroCount"] == 2
    # null / 缺失条目必须报错且保留 count=None，禁止被算作 0 后宣称「没有」
    bad_snap = {
        "ok": False, "errors": ["读取失败：4:7 超级经验果"], "readAt": "2026-12-27T00:00:00Z",
        "items": [{"type": 4, "id": 6, "name": "大经验果", "count": 45},
                  {"type": 4, "id": 7, "name": "超级经验果", "count": None}],
    }
    res_bad = mod.summarize(bad_snap, items, "经验果")
    assert res_bad["ok"] is False
    assert res_bad["items"][1]["count"] is None
    assert res_bad["totalCount"] == 45 and any("4:7" in e for e in res_bad["errors"])
    missing_snap = {"ok": True, "errors": [], "items": [{"type": 4, "id": 6, "name": "大经验果", "count": 1}]}
    res_missing = mod.summarize(missing_snap, items, "经验果")
    assert res_missing["ok"] is False and any("回包缺少条目" in e for e in res_missing["errors"])
    print("  ok  库存汇总：读取失败/缺条目显式报错，不当作 0")


def test_out_path_guard_and_activity_names():
    inv_mod = load_mod("aoqi_inventory_for_test", "aoqi-inventory.py")
    act_mod = load_mod("aoqi_activity_for_inventory_test", "aoqi-activity.py")
    assert inv_mod.ensure_outside_repo(os.path.join("/tmp", "aoqi-inventory-test.json")) == \
        os.path.realpath(os.path.join("/tmp", "aoqi-inventory-test.json"))
    try:
        inv_mod.ensure_outside_repo(os.path.join(ROOT, "aoqi-inventory.json"))
    except ValueError:
        pass
    else:
        raise AssertionError("应拒绝把账号库存写进仓库")
    catalog = inv_mod.load_catalog()
    for it in catalog["items"]:
        key = f"{it['type']}:{it['id']}"
        assert act_mod.FDG_PRIZE_NAMES.get(key) == it["name"], key
    print("  ok  输出路径限制仓库外；活动奖励名称覆盖全部经验果")


def main():
    test_catalog_and_selection()
    test_read_js_syntax()
    test_summarize_keeps_failures_visible()
    test_out_path_guard_and_activity_names()
    print("aoqi-inventory tests passed")


if __name__ == "__main__":
    main()
