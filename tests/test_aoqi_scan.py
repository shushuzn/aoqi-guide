#!/usr/bin/env python3
"""scripts/aoqi-scan.py 候选池刷新回归测试。"""
from __future__ import annotations

import contextlib
import email.message
import importlib.util
import inspect
import io
import json
import os
import sqlite3
import sys
import tempfile
import types
import urllib.error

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
        json.dump({"schema": "aoqi-owned/1", "pets": [{"name": name, "raceId": 1, "bag": "pack"}], "owned": [other_sid]},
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


def test_pool_excludes_contract_pets_and_scan_collects_summoner_fields():
    mod = load_scan()
    assert "_summonerId" in mod.SCAN_JS and "rec.summonerId" in mod.SCAN_JS
    assert "rec.summonedId" in mod.SCAN_JS
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    row0, row1 = idx["rows"][0], idx["rows"][1]
    normal = {"raceId": 1, "id": 101, "name": row0[1], "attr": row0[3] if len(row0) > 3 else "", "bag": "pack"}
    contract = {"raceId": 2, "id": 102, "name": row1[1], "attr": row1[3] if len(row1) > 3 else "",
                "bag": "pack", "summonerId": 101, "summonedId": 0}
    resolver = mod.make_pet_sid_resolver()
    normal_sid, contract_sid = resolver(normal), resolver(contract)
    assert normal_sid and contract_sid, (normal_sid, contract_sid)
    warehouse = {"raceId": 1, "id": 103, "name": row0[1], "attr": row0[3] if len(row0) > 3 else "", "bag": "vip"}
    assert mod.deployable_owned_sids([normal, contract, warehouse]) == sorted([normal_sid], key=int)
    assert mod.warehouse_only_sids([normal, contract, warehouse]) == []
    # 背包 + 仓库全部拥有精灵进入候选池；仓库精灵保留在池中并单独标注需取回
    wh_row = 2 if len(idx["rows"]) > 2 else 1
    warehouse2 = {"raceId": 1, "id": 104, "name": idx["rows"][wh_row][1],
                  "attr": idx["rows"][wh_row][3] if len(idx["rows"][wh_row]) > 3 else "",
                  "bag": "vip"}
    wh_sid = resolver(warehouse2)
    assert wh_sid and wh_sid != normal_sid, (wh_sid, normal_sid)
    assert mod.deployable_owned_sids([normal, contract, warehouse, warehouse2]) == sorted([normal_sid, wh_sid], key=int)
    assert mod.warehouse_only_sids([normal, contract, warehouse, warehouse2]) == [wh_sid]
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        pool_path = os.path.join(td, "aoqi-own-pool.json")
        modeled_path = os.path.join(td, "modeled.json")
        json.dump({"schema": "aoqi-owned/1", "pets": [normal, contract, warehouse2],
                   "owned": sorted({normal_sid, contract_sid, wh_sid}, key=int)},
                  open(owned_path, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"ids": sorted({normal_sid, contract_sid, wh_sid}, key=int)},
                  open(modeled_path, "w", encoding="utf-8"), ensure_ascii=False)
        old_modeled = mod.MODELED_FILE
        mod.MODELED_FILE = modeled_path
        try:
            pool = mod.regen_pool_from_owned(owned_path, pool_path)
        finally:
            mod.MODELED_FILE = old_modeled
        assert pool == sorted([normal_sid, wh_sid], key=int), pool
        assert contract_sid not in pool
        saved = json.load(open(pool_path, encoding="utf-8"))
        assert saved["warehouse"] == [wh_sid] and saved["warehouseNote"] == "仓库，需取回", saved
    print("  ok  账号扫描采集契约召唤师字段，候选池纳入背包+仓库并标注仓库精灵")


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


def test_corrupt_cache_refuses_silent_overwrite():
    mod = load_scan()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        pool = os.path.join(td, "pool.json")
        panels = os.path.join(td, "panels.json")
        modeled = os.path.join(td, "modeled.json")
        for fn, args in ((mod.regen_pool_from_owned, (bad, pool)),
                         (mod.regen_panels_from_owned, (bad, panels)),
                         (mod.load_known_panels, (bad,))):
            try:
                fn(*args)
            except SystemExit as exc:
                assert "读取失败" in str(exc) or "损坏" in str(exc), (fn.__name__, exc)
            else:
                raise AssertionError(f"{fn.__name__} 应拒绝损坏缓存")
        with open(panels, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.write_panels_file([], panels, merge_existing=True)
        except SystemExit:
            pass
        else:
            raise AssertionError("write_panels_file 应拒绝覆盖损坏旧面板")
        assert open(panels, encoding="utf-8").read() == "{broken"
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"schema": "aoqi-owned/1", "owned": ["1"]}, f)
        with open(modeled, "w", encoding="utf-8") as f:
            f.write("{broken")
        old_modeled = mod.MODELED_FILE
        mod.MODELED_FILE = modeled
        try:
            try:
                mod.regen_pool_from_owned(bad, pool)
            except SystemExit as exc:
                assert "读取失败" in str(exc), exc
            else:
                raise AssertionError("应拒绝损坏已建模清单")
        finally:
            mod.MODELED_FILE = old_modeled
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"pets": "bad"}, f)
        try:
            mod.load_known_panels(bad)
        except SystemExit as exc:
            assert "pets 必须是列表" in str(exc), exc
        else:
            raise AssertionError("load_known_panels 应拒绝非列表 pets")
    print("  ok  扫描缓存/已建模清单损坏拒绝静默覆盖")


def test_scan_index_and_account_readers_are_strict():
    mod = load_scan()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        old_index, old_account = mod.INDEX_FILE, mod.ACCOUNT_FILE
        old_migrate = mod.migrate_legacy_login_if_needed
        mod.INDEX_FILE, mod.ACCOUNT_FILE = bad, bad
        mod.migrate_legacy_login_if_needed = lambda: None
        try:
            for fn in (mod.load_index, mod.load_account):
                try:
                    fn()
                except SystemExit as exc:
                    assert "读取失败" in str(exc), (fn.__name__, exc)
                else:
                    raise AssertionError(f"{fn.__name__} 应拒绝损坏 JSON")
            with open(bad, "w", encoding="utf-8") as f:
                json.dump({"rows": "bad"}, f)
            try:
                mod.load_index()
            except SystemExit as exc:
                assert "缺少 rows 列表" in str(exc), exc
            else:
                raise AssertionError("图鉴索引缺少 rows 应报错")
        finally:
            mod.INDEX_FILE, mod.ACCOUNT_FILE = old_index, old_account
            mod.migrate_legacy_login_if_needed = old_migrate
    print("  ok  图鉴索引与账号凭据严格读取")


def test_scan_default_skips_warehouse_panel_detail_crawl():
    import inspect
    mod = load_scan()
    src = open(os.path.join(SCRIPTS, "aoqi-scan.py"), encoding="utf-8").read()
    assert "__aoqiSkipPanels" in src and "panelsSkipped" in src
    assert inspect.signature(mod.collect_scan_from_page).parameters["skip_panels"].default is True
    assert inspect.signature(mod.fetch_scan).parameters["skip_panels"].default is True
    assert inspect.signature(mod.fetch_scan_cdp).parameters["skip_panels"].default is True

    class FakePage:
        def __init__(self):
            self.args = []

        def evaluate(self, script, arg=None):
            if arg is not None:
                self.args.append(arg)
                return None
            assert self.args, "应先设置 skip 标志"
            return {"pets": [{"bag": "vip", "id": 1, "raceId": 2, "name": "测试"}], "packCount": 1, "panelsSkipped": 1}

    pg = FakePage()
    val = mod.collect_scan_from_page(pg, {}, max_attempts=1, skip_panels=True)
    assert pg.args[0]["skip"] is True and val["panelsSkipped"] == 1
    pg2 = FakePage()
    mod.collect_scan_from_page(pg2, {}, max_attempts=1, skip_panels=False)
    assert pg2.args[0]["skip"] is False
    print("  ok  aoqi-scan 默认快速刷新跳过仓库详情补抓，--refresh-panels 才显式补抓")


def test_default_out_dir_is_outside_repo():
    mod = load_scan()
    assert os.path.abspath(mod.DEFAULT_OUT_DIR) == os.path.dirname(ROOT), mod.DEFAULT_OUT_DIR
    print("  ok  aoqi-scan 默认缓存目录在仓库上级（仓库外）")


def test_need_refresh_only_requested_scopes():
    mod = load_scan()
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    r0, r1 = idx["rows"][0], idx["rows"][1]
    sid0, sid1 = str(r0[0]), str(r1[0])
    name0, name1 = r0[1], r1[1]
    panel_old = {"life": 100, "pa": 1, "pd": 2, "ma": 3, "md": 4, "speed": 5}
    panel_new = {"life": 200, "pa": 6, "pd": 7, "ma": 8, "md": 9, "speed": 10}
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        pool_path = os.path.join(td, "aoqi-own-pool.json")
        panels_path = os.path.join(td, "aoqi-own-panels.json")
        json.dump({
            "schema": "aoqi-owned/1", "scannedAt": "2026-12-26T00:00:00Z",
            "pets": [{"raceId": 1, "id": 2, "name": name0, "bag": "pack"}],
            "owned": [sid0], "unmatched": [],
            "nicknameCards": {"owned": [{"id": 1, "name": "旧卡"}], "ownedCount": 1},
            "refresh": {"ownedAt": "2026-12-26T00:00:00Z", "cardsAt": "2026-12-26T00:00:00Z",
                        "panelsAt": "2026-12-26T00:00:00Z", "panelSidAt": {sid0: "2026-12-26T00:00:00Z"}},
        }, open(owned_path, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({sid0: panel_old, sid1: panel_old}, open(panels_path, "w", encoding="utf-8"), ensure_ascii=False)
        modeled_path = os.path.join(td, "modeled.json")
        json.dump({"ids": [sid0, sid1]}, open(modeled_path, "w", encoding="utf-8"), ensure_ascii=False)
        old_modeled = mod.MODELED_FILE
        mod.MODELED_FILE = modeled_path
        try:
            # 只刷新 owned+pool：昵称卡保留旧缓存，面板文件不动（面板时间也保留）
            scan = {"pets": [
                {"raceId": 1, "id": 2, "name": name0, "bag": "pack", "panel": panel_new},
                {"raceId": 3, "id": 4, "name": name1, "bag": "vip"},
            ], "nicknameCards": {"owned": [{"id": 2, "name": "新卡"}], "ownedCount": 1}}
            summary = mod.apply_scan_result(scan, ["owned", "pool"], owned_file=owned_path,
                                            pool_file=pool_path, panels_file=panels_path,
                                            ts="2026-12-27T00:00:00Z")
            data = json.load(open(owned_path, encoding="utf-8"))
            assert sorted(data["owned"]) == sorted([sid0, sid1]) and summary["poolCount"] == 2
            saved_pool = json.load(open(pool_path, encoding="utf-8"))
            assert saved_pool["own_pool"] == sorted([sid0, sid1], key=int)
            assert saved_pool["warehouse"] == [sid1] and saved_pool["warehouseNote"] == "仓库，需取回"
            assert data["nicknameCards"]["owned"][0]["name"] == "旧卡"
            assert data["refresh"]["ownedAt"] == "2026-12-27T00:00:00Z"
            assert data["refresh"]["panelsAt"] == "2026-12-26T00:00:00Z"
            assert data["refresh"]["cardsAt"] == "2026-12-26T00:00:00Z"
            assert json.load(open(panels_path, encoding="utf-8")) == {sid0: panel_old, sid1: panel_old}

            # 只刷新 cards：不覆盖拥有清单/刷新时间
            scan_cards = {"pets": scan["pets"], "nicknameCards": {"owned": [{"id": 2, "name": "新卡"}],
                                                                   "ownedCount": 1, "capacity": 5}}
            mod.apply_scan_result(scan_cards, ["cards"], owned_file=owned_path, pool_file=pool_path,
                                  panels_file=panels_path, ts="2026-12-27T01:00:00Z")
            data = json.load(open(owned_path, encoding="utf-8"))
            assert data["refresh"]["ownedAt"] == "2026-12-27T00:00:00Z"
            assert data["refresh"]["cardsAt"] == "2026-12-27T01:00:00Z"
            assert data["nicknameCards"]["owned"][0]["name"] == "新卡"

            # 只刷新 panels：合并更新当前拥有 sid 的新面板，保留另一个仍拥有 sid 的旧面板
            mod.apply_scan_result(scan, ["panels"], owned_file=owned_path, pool_file=pool_path,
                                  panels_file=panels_path, ts="2026-12-27T02:00:00Z")
            saved = json.load(open(panels_path, encoding="utf-8"))
            assert saved == {sid0: panel_new, sid1: panel_old}, saved
            data = json.load(open(owned_path, encoding="utf-8"))
            assert data["refresh"]["panelSidAt"] == {sid0: "2026-12-27T02:00:00Z"}
        finally:
            mod.MODELED_FILE = old_modeled
    print("  ok  apply_scan_result 按需只刷新指定域，未请求的域保留旧缓存且面板合并")


def test_parse_needs_and_resolve_panel_targets():
    mod = load_scan()
    assert mod.parse_needs("all") == ["owned", "pool", "panels", "cards"]
    assert mod.parse_needs("cards") == ["cards"]
    try:
        mod.parse_needs("bad-scope")
    except SystemExit:
        pass
    else:
        raise AssertionError("未知范围应报错")
    idx = json.load(open(mod.INDEX_FILE, encoding="utf-8"))
    sid, name = str(idx["rows"][0][0]), idx["rows"][0][1]
    targets = mod.resolve_panel_targets(sid, None)
    assert name in targets, targets
    print("  ok  --need 范围解析与 --panel-sids 目标解析")


def test_fetch_session_cookie_retries_transient_5xx_and_network_errors():
    mod = load_scan()
    acc = {"gameId": "7", "duoduoId": "12345678", "uuId": "u", "secretCode": "s"}

    class FakeResp:
        status = 302

        def __init__(self, cookie):
            self.headers = email.message.Message()
            self.headers["Set-Cookie"] = cookie

    class FakeOpener:
        def __init__(self, results):
            self.results = list(results)
            self.calls = 0

        def open(self, req, timeout=25):
            item = self.results[min(self.calls, len(self.results) - 1)]
            self.calls += 1
            if isinstance(item, BaseException):
                raise item
            return item

    hdr = email.message.Message()
    err503 = urllib.error.HTTPError("https://cb", 503, "Unavailable", hdr, io.BytesIO(b""))
    opener = FakeOpener([err503, err503, FakeResp("h5_auth_sid=abc%2B; Path=/")])
    sleeps = []
    sid = mod.fetch_session_cookie(acc, opener_factory=lambda: opener, sleep=sleeps.append)
    assert sid == "abc%2B", sid
    assert opener.calls == 3 and sleeps == [0.5, 1.0], (opener.calls, sleeps)

    opener2 = FakeOpener([TimeoutError("timed out"), FakeResp("h5_auth_sid=ok; Path=/")])
    sleeps2 = []
    assert mod.fetch_session_cookie(acc, opener_factory=lambda: opener2, sleep=sleeps2.append) == "ok"
    assert opener2.calls == 2 and sleeps2 == [0.5]

    opener3 = FakeOpener([err503, err503, err503])
    sleeps3 = []
    try:
        mod.fetch_session_cookie(acc, opener_factory=lambda: opener3, sleep=sleeps3.append)
    except SystemExit as exc:
        msg = str(exc)
        assert "暂时不可用" in msg and "HTTP 503" in msg and "不要立即重新扫码" in msg, msg
    else:
        raise AssertionError("持续 503 应报错")
    assert opener3.calls == 3 and sleeps3 == [0.5, 1.0], (opener3.calls, sleeps3)

    hdr403 = email.message.Message()
    err403 = urllib.error.HTTPError("https://cb", 403, "Forbidden", hdr403, io.BytesIO(b""))
    opener4 = FakeOpener([err403])
    sleeps4 = []
    try:
        mod.fetch_session_cookie(acc, opener_factory=lambda: opener4, sleep=sleeps4.append)
    except SystemExit as exc:
        msg = str(exc)
        assert "保存的账号凭据可能已失效" in msg and "重新扫码" in msg, msg
    else:
        raise AssertionError("403 应报错")
    assert opener4.calls == 1 and sleeps4 == []
    print("  ok  fetch_session_cookie 对 5xx/网络异常有限重试，4xx 不重试且不误报失效")


def test_atomic_write_helper_preserves_old_file_and_credential_mode():
    mod = load_scan()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "account.json")
        old = '{"keep": true}'
        mod.atomic_write_text(path, old, mode=0o600)
        assert open(path, encoding="utf-8").read() == old
        assert (os.stat(path).st_mode & 0o777) == 0o600
        orig_replace = mod.os.replace
        mod.os.replace = lambda src, dst: (_ for _ in ()).throw(OSError("disk full"))
        try:
            try:
                mod.atomic_write_text(path, '{"keep": false}', mode=0o600)
            except OSError as e:
                assert "disk full" in str(e)
            else:
                raise AssertionError("原子替换失败应抛 OSError")
        finally:
            mod.os.replace = orig_replace
        assert open(path, encoding="utf-8").read() == old
        assert (os.stat(path).st_mode & 0o777) == 0o600
        assert not [f for f in os.listdir(td) if f.startswith(".account.json.")]
    src = open(os.path.join(SCRIPTS, "aoqi-scan.py"), encoding="utf-8").read()
    assert 'with open(ACCOUNT_FILE, "w"' not in src
    assert 'atomic_write_text(ACCOUNT_FILE, json.dumps(account, ensure_ascii=False, indent=2), mode=0o600)' in src
    assert "from aoqi import write_utils" in src and "WRITE_UTILS.atomic_write_text" in src
    utils_src = open(os.path.join(ROOT, "aoqi", "write_utils.py"), encoding="utf-8").read()
    assert "from .state import" in utils_src
    state_src = open(os.path.join(ROOT, "aoqi", "state.py"), encoding="utf-8").read()
    assert "os.replace(tmp_path, target)" in state_src and "os.fsync(fh.fileno())" in state_src
    print("  ok  扫描缓存/凭据原子写入：失败保留旧文件，凭据保持 600 权限")


def test_check_credentials_reads_file_and_never_prints_secret():
    mod = load_scan()
    with tempfile.TemporaryDirectory() as td:
        account_file = os.path.join(td, "account.json")
        json.dump({"schema": "aoqi-account/1", "gameId": "7", "duoduoId": "12345678",
                   "uuId": "secret-uuid", "secretCode": "secret-code",
                   "savedAt": "2026-12-26T02:20:37Z", "source": "qq-h5-callback"},
                  open(account_file, "w", encoding="utf-8"))
        os.chmod(account_file, 0o600)
        old_account, old_fetch = mod.ACCOUNT_FILE, mod.fetch_session_cookie
        mod.ACCOUNT_FILE = account_file
        mod.fetch_session_cookie = lambda acc: "fake-sid"
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                out = mod.check_credentials()
        finally:
            mod.ACCOUNT_FILE, mod.fetch_session_cookie = old_account, old_fetch
        text = buf.getvalue()
        assert out["ok"] is True and out["sessionCookie"] is True and out["wroteCache"] is False
        assert "***78" in text and "12345678" not in text, text
        assert "secret-uuid" not in text and "secret-code" not in text and "fake-sid" not in text, text
        assert "凭据有效" in text, text
    print("  ok  --check-credential 只读校验凭据并脱敏输出，不写缓存")


def test_default_login_dir_outside_repo_and_legacy_migration():
    mod = load_scan()
    assert os.path.realpath(mod.DEFAULT_LOGIN_DIR) == os.path.realpath(
        os.path.join(os.path.dirname(mod.REPO), ".aoqi-login"))
    with tempfile.TemporaryDirectory() as td:
        new_dir = os.path.join(td, "outside", ".aoqi-login")
        old_dir = os.path.join(td, "repo", ".aoqi-login")
        os.makedirs(old_dir)
        legacy_file = os.path.join(old_dir, "account.json")
        cred = {"schema": "aoqi-account/1", "gameId": "7", "duoduoId": "12345678",
                "uuId": "u", "secretCode": "s", "savedAt": "t", "source": "qq-h5-callback"}
        with open(legacy_file, "w", encoding="utf-8") as fh:
            json.dump(cred, fh)
        old = (mod.DEFAULT_LOGIN_DIR, mod.LEGACY_LOGIN_DIR, mod.LOGIN_DIR, mod.ACCOUNT_FILE)
        mod.DEFAULT_LOGIN_DIR = new_dir
        mod.LEGACY_LOGIN_DIR = old_dir
        mod.LOGIN_DIR = new_dir
        mod.ACCOUNT_FILE = os.path.join(new_dir, "account.json")
        try:
            loaded = mod.load_account()
            assert loaded["duoduoId"] == "12345678"
            assert os.path.exists(mod.ACCOUNT_FILE)
            assert (os.stat(mod.ACCOUNT_FILE).st_mode & 0o777) == 0o600
            assert open(mod.ACCOUNT_FILE, encoding="utf-8").read() == open(legacy_file, encoding="utf-8").read()
            assert os.path.exists(legacy_file), "迁移必须保留旧文件"
        finally:
            mod.DEFAULT_LOGIN_DIR, mod.LEGACY_LOGIN_DIR, mod.LOGIN_DIR, mod.ACCOUNT_FILE = old
    print("  ok  默认登录目录位于仓库外，旧仓库内凭据自动复制迁移且保留旧文件")


def test_bind_history_falls_back_to_legacy_profile_when_default_empty():
    mod = load_scan()
    with tempfile.TemporaryDirectory() as td:
        new_dir = os.path.join(td, "outside", ".aoqi-login")
        old_dir = os.path.join(td, "repo", ".aoqi-login")
        hist_dir = os.path.join(old_dir, "profile", "Default")
        os.makedirs(hist_dir)
        hist_path = os.path.join(hist_dir, "History")
        cred = {"gameId": "7", "duoduoId": "12345678", "uuId": "u", "secretCode": "s"}
        con = sqlite3.connect(hist_path)
        con.execute("create table urls(url text, last_visit_time integer)")
        con.execute("insert into urls values (?, ?)", (mod.callback_url(cred), 1))
        con.commit()
        con.close()
        old = (mod.DEFAULT_LOGIN_DIR, mod.LEGACY_LOGIN_DIR, mod.LOGIN_DIR,
               mod.ACCOUNT_FILE, mod.fetch_session_cookie)
        mod.DEFAULT_LOGIN_DIR = new_dir
        mod.LEGACY_LOGIN_DIR = old_dir
        mod.LOGIN_DIR = new_dir
        mod.ACCOUNT_FILE = os.path.join(new_dir, "account.json")
        mod.fetch_session_cookie = lambda acc: "fake-sid"
        try:
            account = mod.bind_from_history()
            assert account["duoduoId"] == "12345678", account
            assert os.path.exists(mod.ACCOUNT_FILE)
            assert (os.stat(mod.ACCOUNT_FILE).st_mode & 0o777) == 0o600
        finally:
            (mod.DEFAULT_LOGIN_DIR, mod.LEGACY_LOGIN_DIR, mod.LOGIN_DIR,
             mod.ACCOUNT_FILE, mod.fetch_session_cookie) = old
    print("  ok  --bind-history 默认路径无历史时回退读取旧仓库内 profile/Default/History")


def test_fetch_scan_uses_shared_session_and_lock():
    mod = load_scan()
    calls = {"ensure": [], "acquire": 0, "release": 0, "connect": 0}

    class FakeSession:
        @staticmethod
        def ensure_session(cdp, **kwargs):
            calls["ensure"].append((cdp, kwargs))
            return {"ok": True, "state": "ready", "cdp": cdp}

        @staticmethod
        def acquire_use_lock(cdp):
            calls["acquire"] += 1
            return "LOCK"

        @staticmethod
        def release_use_lock(lock):
            assert lock == "LOCK"
            calls["release"] += 1

    class FakePage:
        url = "https://aoqi.100bt.com/h5/index.html?gId=7"

        def evaluate(self, js):
            return "AQLib" in js

    class FakeContext:
        pages = [FakePage()]

    class FakeBrowser:
        contexts = [FakeContext()]

    class FakeChromium:
        @staticmethod
        def connect_over_cdp(cdp):
            calls["connect"] += 1
            assert cdp == "http://127.0.0.1:9333"
            return FakeBrowser()

    class FakePW:
        chromius = None

        def __enter__(self):
            self.chromium = FakeChromium()
            return self

        def __exit__(self, *exc):
            return False

    fake_sync = types.ModuleType("playwright.sync_api")
    fake_sync.sync_playwright = lambda: FakePW()
    fake_pkg = types.ModuleType("playwright")
    fake_pkg.sync_api = fake_sync
    saved_modules = {name: sys.modules.get(name) for name in ("playwright", "playwright.sync_api")}
    old_loader = mod._load_session_module
    old_collect = mod.collect_scan_from_page
    try:
        sys.modules["playwright"] = fake_pkg
        sys.modules["playwright.sync_api"] = fake_sync
        mod._load_session_module = lambda: FakeSession
        mod.collect_scan_from_page = lambda pg, known_panels, **kw: {
            "page": pg, "skip_panels": kw["skip_panels"],
            "max_attempts": kw["max_attempts"],
        }
        val = mod.fetch_scan({"uin": 1}, chromium="/opt/fake-chromium", skip_panels=False)
        assert val["skip_panels"] is False and val["max_attempts"] == 20
        cdp, kwargs = calls["ensure"][0]
        assert cdp == "http://127.0.0.1:9333"
        assert kwargs["chromium"] == "/opt/fake-chromium"
        assert kwargs["timeout"] == 120.0
        assert calls["acquire"] == 1 and calls["release"] == 1 and calls["connect"] == 1

        calls["ensure"].clear()
        val = mod.fetch_scan({"uin": 1}, chromium="/opt/fake-chromium", skip_panels=False,
                             ready_timeout=150.0)
        assert val["max_attempts"] == 20
        assert calls["ensure"][0][1]["timeout"] == 150.0

        class BadSession:
            @staticmethod
            def ensure_session(*a, **kw):
                raise RuntimeError("等待共享登录会话就绪超时：starting")

        mod._load_session_module = lambda: BadSession
        try:
            mod.fetch_scan({"uin": 1}, skip_panels=False)
        except SystemExit as exc:
            assert "自动登录失败" in str(exc) and "共享登录会话" in str(exc)
        else:
            raise AssertionError("共享会话启动失败应转换为 SystemExit")
    finally:
        mod._load_session_module = old_loader
        mod.collect_scan_from_page = old_collect
        for name, value in saved_modules.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
    print("  ok  fetch_scan 确保并复用共享会话、串行锁包裹扫描、启动失败转 SystemExit")



def test_scan_js_isolates_bad_pet_and_refuses_partial_owned_overwrite():
    mod = load_scan()
    js = mod.SCAN_JS
    assert "catch (e) { return null; }" in js
    assert "__PET_DATA_HELPERS__" in js and "ensurePetDataHydrated(pd)" in js
    assert "resetPetBuildCache(p)" in js and "resetPetBuildCache(detail)" in js
    assert "A.PetDataItem" in mod.WRITE_UTILS.PET_DATA_HYDRATION_JS and "ItemCtor.create" in mod.WRITE_UTILS.PET_DATA_HYDRATION_JS
    assert "SCAN_JS.replace(\"__PET_DATA_HELPERS__\", WRITE_UTILS.PET_DATA_HYDRATION_JS)" in inspect.getsource(mod.collect_scan_from_page)
    assert "out.errs.push('pet:' + bag" in js
    assert "panel-item:" in js
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        pool = os.path.join(td, "pool.json")
        panels = os.path.join(td, "panels.json")
        old = {"schema": "aoqi-owned/1", "pets": [{"raceId": 1, "id": 2, "name": "旧宠", "bag": "pack"}],
               "owned": ["1"], "unmatched": [], "refresh": {}}
        json.dump(old, open(owned, "w", encoding="utf-8"), ensure_ascii=False)
        original = open(owned, encoding="utf-8").read()
        try:
            mod.apply_scan_result({"pets": [{"raceId": 1, "id": 2, "name": "旧宠", "bag": "pack"}],
                                   "errs": ["pet:vip:power:9:bad"]},
                                  ["owned", "pool"], owned_file=owned, pool_file=pool, panels_file=panels)
            raise AssertionError("存在精灵枚举错误时不应覆盖拥有精灵缓存")
        except SystemExit as exc:
            assert "拒绝覆盖已有拥有精灵缓存" in str(exc)
        assert open(owned, encoding="utf-8").read() == original
    print("  ok  拥有精灵扫描单宠异常隔离且枚举错误时拒绝覆盖缓存")

def main():
    test_regen_prefers_current_pets_over_stale_owned()
    test_pool_excludes_contract_pets_and_scan_collects_summoner_fields()
    test_regen_falls_back_to_owned_without_pets()
    test_panels_from_pets_maps_complete_panel_by_sid()
    test_panels_from_pets_disambiguates_attr_and_allows_zero_defence()
    test_regen_panels_from_owned_writes_map()
    test_corrupt_cache_refuses_silent_overwrite()
    test_scan_index_and_account_readers_are_strict()
    test_scan_default_skips_warehouse_panel_detail_crawl()
    test_default_out_dir_is_outside_repo()
    test_need_refresh_only_requested_scopes()
    test_parse_needs_and_resolve_panel_targets()
    test_fetch_session_cookie_retries_transient_5xx_and_network_errors()
    test_check_credentials_reads_file_and_never_prints_secret()
    test_atomic_write_helper_preserves_old_file_and_credential_mode()
    test_default_login_dir_outside_repo_and_legacy_migration()
    test_bind_history_falls_back_to_legacy_profile_when_default_empty()
    test_fetch_scan_uses_shared_session_and_lock()
    test_scan_js_isolates_bad_pet_and_refuses_partial_owned_overwrite()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()