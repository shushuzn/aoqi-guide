#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-s4-shop.py 离线回归：配置/禁换/限购/解锁/余额门禁、协议 JS 与离线 CLI。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-s4-shop.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_s4_shop_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def make_state(mod, cfg, *, hwaf=29, tl=None, materials=None, server_now=1798689600000):
    mat = {str(mid): 0 for mid in mod.state_material_ids(cfg)}
    mat["3307"] = 2520
    mat["3304"] = 0
    if materials:
        mat.update({str(k): v for k, v in materials.items()})
    info = {"hwaf": hwaf, "_cmd": mod.READ_CMD}
    for sid, used in (tl or {}).items():
        info[f"bi{sid}"] = {"tl": used}
    return {"info": info, "materials": mat, "serverNow": server_now}


def test_config_and_state_parse():
    mod = load_mod()
    cfg = mod.load_config()
    assert cfg["shopId"] == 10 and cfg["actId"] == 1792 and len(cfg["items"]) == 58
    item = cfg["items"][143]
    assert item["kind"] == "BatchMaterial" and item["price"] == 500 and item["limit"] == 25
    assert item["grant"] == {"type": 4, "id": 3304, "num": 500}
    assert cfg["items"][133]["unlockFloor"] == 100
    state = mod.parse_state(make_state(mod, cfg), cfg)
    assert state["hwaf"] == 29 and state["materials"][3307] == 2520
    assert state["items"][143]["tl"] == 0 and state["items"][126]["tl"] == 0
    for bad in (
        {"info": {"hwaf": "x"}, "materials": {"3307": 1}},
        {"info": {"hwaf": 29, "bi143": {"tl": -1}}, "materials": {"3307": 1}},
        {"info": {"hwaf": 29}, "materials": {"3307": "bad"}},
    ):
        try:
            mod.parse_state(bad, cfg)
        except mod.StateError:
            pass
        else:
            raise AssertionError("应拒绝畸形状态")


def fully_redeemed_non_material(mod, cfg, cost_id, extra=None):
    tl = {}
    for item in cfg["items"].values():
        if item["costType"] == 4 and item["costId"] == cost_id and not mod.is_material_item(item) and item["kind"] not in mod.NON_EXCHANGEABLE_KINDS:
            tl[item["serverId"]] = item["limit"]
    tl.update(extra or {})
    return tl


def test_plan_gates():
    mod = load_mod()
    cfg = mod.load_config()
    state = mod.parse_state(make_state(mod, cfg), cfg)
    picks = mod.parse_picks(["143:5", "148:1"])
    blocked = mod.build_plan("exchange", state, cfg, picks)
    assert blocked["allowed"] is False and len(blocked["items"]) == 2
    assert blocked["materialLastPolicy"] is True
    assert all(row["material"] is True and row["allowed"] is False for row in blocked["items"])
    assert all(any("材料奖励只能在同货币其他奖励全部兑换完后兑换" in r for r in row["blockedReasons"]) for row in blocked["items"])
    pending143 = {x["serverId"] for x in blocked["items"][0]["pendingNonMaterial"]}
    assert 126 in pending143 and 141 in pending143
    pending148 = {x["serverId"] for x in blocked["items"][1]["pendingNonMaterial"]}
    assert 147 in pending148 and 149 in pending148
    # 聚星石加入全局禁换后，即使同货币其他奖励已兑完也不允许
    s3307_done = mod.parse_state(make_state(mod, cfg, tl=fully_redeemed_non_material(mod, cfg, 3307)), cfg)
    p139 = mod.build_plan("exchange", s3307_done, cfg, mod.parse_picks(["139:1"]))
    assert p139["allowed"] is False and any("禁止兑换聚星石" in e for e in p139["blockedReasons"])
    assert any("禁止兑换聚星石" in e for e in p139["items"][0]["blockedReasons"])

    # 同货币非材料奖励全部兑完后，材料才允许兑换；批量材料不再另设 override 开关
    plan = mod.build_plan("exchange", s3307_done, cfg, mod.parse_picks(["143:5"]))
    assert plan["allowed"] is True and plan["items"][0]["limitAfter"] == 5
    assert plan["items"][0]["costTotal"] == 2500 and plan["balancesAfter"][3307] == 20
    state3304 = mod.parse_state(make_state(mod, cfg, tl=fully_redeemed_non_material(mod, cfg, 3304), materials={3304: 3500}), cfg)
    plan2 = mod.build_plan("exchange", state3304, cfg, mod.parse_picks(["148:1"]))
    assert plan2["allowed"] is True and plan2["items"][0]["costTotal"] == 3000
    assert plan2["balancesAfter"][3304] == 500 and plan2["items"][0]["limitAfter"] == 1

    # 禁换、未解锁、超额、余额不足、自选类型、超过限购
    for raw, needle in (
        ("142:1", "账号规则禁止兑换"),
        ("133:1", "未解锁"),
        ("127:1", "暂不支持商品类型 Choice"),
        ("143:26", "超过限购"),
        ("148:1", "余额不足"),
        ("143:5,150:7", "余额不足"),
    ):
        p = mod.build_plan("exchange", state, cfg, mod.parse_picks(raw.split(",")))
        assert p["allowed"] is False, raw
        assert any(needle in e for e in p["blockedReasons"]), (raw, p["blockedReasons"])
    capped = mod.parse_state(make_state(mod, cfg, tl=fully_redeemed_non_material(mod, cfg, 3307, {143: 23})), cfg)
    p = mod.build_plan("exchange", capped, cfg, mod.parse_picks(["143:3"]))
    assert p["allowed"] is False and any("超过限购" in e for e in p["blockedReasons"])
    locked_ok = mod.parse_state(make_state(mod, cfg, hwaf=280), cfg)
    # 136 圣冕碎片仍属材料（且限购 1），在其他奖励未兑完前同样被材料顺序门禁阻断
    p136 = mod.build_plan("exchange", locked_ok, cfg, mod.parse_picks(["136:1"]))
    assert p136["allowed"] is False and any("材料奖励只能在同货币" in e for e in p136["blockedReasons"])
    lv160 = mod.parse_state(make_state(mod, cfg, hwaf=160), cfg)
    p134 = mod.build_plan("exchange", lv160, cfg, mod.parse_picks(["134:1"]))
    assert p134["allowed"] is False and any("非材料奖励类型 120" in e for e in p134["blockedReasons"])
    info = mod.build_plan("info", state, cfg, [])
    assert info["allowed"] is True and info["materialLastPolicy"] is True
    try:
        mod.parse_picks(["0:1"])
    except ValueError:
        pass
    else:
        raise AssertionError("非法 pick 应报错")
    assert mod.parse_picks(["143:2", "143:3"]) == [(143, 5)]


def test_js_and_offline_cli():
    mod = load_mod()
    cfg = mod.load_config()
    js = mod.build_state_js(mod.state_material_ids(cfg), 5000)
    assert "1008_20260313_es_2" in js and "i: 10" in js and "ItemService" in js and "getMyItemQuantityById" in js
    item = cfg["items"][143]
    ej = mod.build_exchange_js(item, 5, 5000, 100)
    assert "1008_20260313_es_1" in ej and "esi: cfg.shopId" in ej
    assert '"index": 143' in ej and '"qty": 5' in ej and "getNewChangeSetId" in ej
    assert "回读代币未按预期扣减" in ej and "回读奖励材料未增加" in ej and "ItemService" in ej
    assert mod.build_state_js([3307], 0) == mod.build_state_js([3307], 1)
    assert mod.build_exchange_js(item, 1, 0, 0) == mod.build_exchange_js(item, 1, 1, 0)

    fd, state_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(make_state(mod, cfg), f, ensure_ascii=False)
    out_path = os.path.join(tempfile.mkdtemp(), "out.json")
    try:
        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "S4 商店" in r.stdout and "代币3307=2520" in r.stdout
        r = run_cli(["--op", "exchange", "--pick", "143:5", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "阻断" in r.stdout and "材料奖励只能在同货币其他奖励全部兑换完后兑换" in r.stdout
        r = run_cli(["--op", "exchange", "--pick", "139:1", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "禁止兑换聚星石" in r.stdout
        fd2, state_path2 = tempfile.mkstemp(suffix=".json")
        os.close(fd2)
        with open(state_path2, "w", encoding="utf-8") as f:
            json.dump(make_state(mod, cfg, tl=fully_redeemed_non_material(mod, cfg, 3307)), f, ensure_ascii=False)
        try:
            r = run_cli(["--op", "exchange", "--pick", "143:5", "--offline", "--state-file", state_path2, "--out", out_path])
            assert r.returncode == 0 and "玩法1代币" in r.stdout
        finally:
            try:
                os.unlink(state_path2)
            except OSError:
                pass
        r = run_cli(["--op", "exchange", "--pick", "142:1", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "阻断" in r.stdout
        r = run_cli(["--op", "exchange", "--pick", "143:5", "--apply", "--offline",
                     "--state-file", state_path, "--out", out_path])
        assert r.returncode == 2
        r = run_cli(["--op", "exchange", "--pick", "143:5", "--apply", "--user-said", "测试",
                     "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 2
        r = run_cli(["--op", "info", "--offline", "--state-file", state_path,
                     "--out", os.path.join(ROOT, "tmp-s4-shop.json")])
        assert r.returncode == 2 and "仓库外" in r.stderr
        r = run_cli(["--op", "info", "--wait-ms", "0", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 2
    finally:
        for p in (state_path, out_path):
            try:
                os.unlink(p)
            except OSError:
                pass
