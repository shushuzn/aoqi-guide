#!/usr/bin/env python3
"""fetch_h5_evo_config.py 离线回归测试：`python3 tests/test_fetch_h5_evo_config.py`。"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import types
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


def test_fetch_h5_pet_via_browser_reuses_shared_launch():
    script = os.path.join(ROOT, "scripts", "fetch_h5_pet.py")
    spec = importlib.util.spec_from_file_location("fetch_h5_pet_for_test", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class FakeBrowser:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    class FakePage:
        def evaluate(self, js):
            if "getPetOrderEvoLink" in js:
                return {"1": [1, 2, 3]}
            return [{"raceId": 1, "name": "测试精灵", "birth": "活动"}]

    class FakeApi:
        def launch_game_page(self, p, sid, **kwargs):
            calls["args"] = (p, sid, kwargs)
            calls["browser"] = FakeBrowser()
            return calls["browser"], FakePage()

    class TimeoutApi:
        def launch_game_page(self, p, sid, **kwargs):
            raise TimeoutError("H5 游戏框架加载超时：AQLib.ServiceContainer 未就绪")

    class FakePW:
        def __enter__(self):
            return "PW"

        def __exit__(self, *exc):
            return False

    fake_sync = types.ModuleType("playwright.sync_api")
    fake_sync.sync_playwright = lambda: FakePW()
    fake_pkg = types.ModuleType("playwright")
    fake_pkg.sync_api = fake_sync
    calls = {"api": FakeApi()}
    saved_modules = {
        name: sys.modules.get(name)
        for name in ("playwright", "playwright.sync_api", "fake_api_for_fetch_test")
    }
    try:
        sys.modules["playwright"] = fake_pkg
        sys.modules["playwright.sync_api"] = fake_sync
        sys.modules["fake_api_for_fetch_test"] = calls["api"]
        with tempfile.TemporaryDirectory() as td:
            fake_repo = os.path.join(td, "repo")
            os.makedirs(os.path.join(fake_repo, "scripts"))
            fake_scan = os.path.join(fake_repo, "scripts", "aoqi-scan.py")
            with open(fake_scan, "w", encoding="utf-8") as f:
                f.write(
                    "import sys\n"
                    "UA = 'UA-Test'\n"
                    "H5_URL = 'https://example.invalid/h5'\n"
                    "def load_account():\n    return {'uin': 1}\n"
                    "def fetch_session_cookie(acc):\n    return 'sid-test'\n"
                    "def _load_api_module():\n    return sys.modules['fake_api_for_fetch_test']\n"
                )
            cache = os.path.join(td, "cache")
            rows, links = mod.fetch_via_browser(fake_repo, cache, os.path.join(td, "login"))
            assert rows == [{"raceId": 1, "name": "测试精灵", "birth": "活动"}]
            assert links == {1: [1, 2, 3]}
            assert json.load(open(os.path.join(cache, "pet-dict.json"), encoding="utf-8")) == rows
            assert json.load(open(os.path.join(cache, "pet-evolinks.json"), encoding="utf-8")) == {"1": [1, 2, 3]}
            p, sid, kwargs = calls["args"]
            assert p == "PW" and sid == "sid-test"
            assert kwargs == {"user_agent": "UA-Test", "url": "https://example.invalid/h5", "settle_sec": 11}
            assert calls["browser"].closed is True

            sys.modules["fake_api_for_fetch_test"] = TimeoutApi()
            try:
                mod.fetch_via_browser(fake_repo, cache, os.path.join(td, "login"))
            except SystemExit as exc:
                assert "自动登录失败" in str(exc)
            else:
                raise AssertionError("共享启动超时应转换为 SystemExit")
    finally:
        for name, value in saved_modules.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
    print("  ok  fetch_via_browser 复用共享 launch_game_page、关闭浏览器与超时提示")


def main():
    test_build_entries()
    test_load_pet_dictionary_json_and_aqz()
    test_offline_cli_generates_config()
    test_fetch_h5_pet_via_browser_reuses_shared_launch()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
