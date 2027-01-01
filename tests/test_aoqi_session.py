#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-session.py 共享登录会话与 AQLibClient 自动复用的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os
import socket
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_paths_port_and_lock():
    mod = load_module("aoqi_session_for_test", "aoqi-session.py")
    paths = mod._paths("/tmp/aoqi-login-test")
    assert paths["profileDir"].endswith("/profile")
    assert paths["sessionFile"].endswith("/session.json")
    assert mod.cdp_port("127.0.0.1:9333") == 9333
    assert mod.cdp_port("http://localhost:9444/") == 9444
    assert mod.is_local_cdp("http://127.0.0.1:9333") is True
    assert mod.is_local_cdp("http://example.com:9222") is False

    with tempfile.TemporaryDirectory() as td:
        h1 = mod.acquire_use_lock(login_dir=td)
        try:
            try:
                mod.acquire_use_lock(login_dir=td, blocking=False)
            except mod.SessionError as exc:
                assert "其他脚本" in str(exc)
            else:
                raise AssertionError("使用锁被占用时应阻断")
        finally:
            mod.release_use_lock(h1)
        h2 = mod.acquire_use_lock(login_dir=td, blocking=False)
        mod.release_use_lock(h2)
    print("  ok  会话路径、CDP 地址解析与跨进程使用锁")


def test_ensure_reuses_ready_and_external():
    mod = load_module("aoqi_session_ensure_test", "aoqi-session.py")
    old_alive = mod.cdp_alive
    old_state = mod._session_state
    try:
        with tempfile.TemporaryDirectory() as td:
            mod.cdp_alive = lambda cdp, timeout=1.5: True
            external = mod.ensure_session("http://127.0.0.1:9333", login_dir=td)
            assert external["ok"] is True and external["external"] is True and external["reused"] is True

            mod._session_state = lambda paths, cdp: {
                "schema": mod.SESSION_SCHEMA, "ok": True, "state": "ready",
                "settled": True, "pid": os.getpid(), "cdp": cdp, "pidAlive": True, "cdpAlive": True,
            }
            reused = mod.ensure_session("http://127.0.0.1:9333", login_dir=td)
            assert reused["ok"] is True and reused.get("settled") is True and reused["reused"] is True

            mod.cdp_alive = lambda cdp, timeout=1.5: False
            mod._session_state = lambda paths, cdp: {}
            try:
                mod.ensure_session("http://example.com:9222", login_dir=td)
            except mod.SessionError as exc:
                assert "外部 CDP 不可用" in str(exc)
            else:
                raise AssertionError("远端 CDP 不可用不得拉起本地会话")
    finally:
        mod.cdp_alive = old_alive
        mod._session_state = old_state
    print("  ok  ensure_session 复用就绪会话/外部会话并拒绝误拉起远端 CDP")


def test_clear_stale_profile_lock():
    mod = load_module("aoqi_session_lock_test", "aoqi-session.py")
    with tempfile.TemporaryDirectory() as td:
        lock = os.path.join(td, "SingletonLock")
        cookie = os.path.join(td, "SingletonCookie")
        socket_file = os.path.join(td, "SingletonSocket")
        os.symlink("old-host-not-current-12345", lock)
        os.symlink("cookie", cookie)
        os.symlink("/tmp/nonexistent-aoqi.sock", socket_file)
        mod._clear_stale_profile_lock(td)
        assert not os.path.lexists(lock) and not os.path.lexists(cookie) and not os.path.lexists(socket_file)

        os.symlink(f"{socket.gethostname()}-{os.getpid()}", lock)
        try:
            try:
                mod._clear_stale_profile_lock(td)
            except mod.SessionError as exc:
                assert "正被本机进程占用" in str(exc)
            else:
                raise AssertionError("同机存活进程占用用户目录时不得清理锁")
        finally:
            os.unlink(lock)
    print("  ok  失效跨主机/已退出 Singleton 锁自动清理，存活本机进程占用拒绝启动")


def test_idle_timeout_releases_resident_login():
    mod = load_module("aoqi_session_idle_test", "aoqi-session.py")
    with tempfile.TemporaryDirectory() as td:
        paths = mod._paths(td)
        mod._touch_activity(paths)
        assert mod._idle_expired(paths, 60.0) is False
        old = 1000000000.0
        os.utime(paths["activityFile"], (old, old))
        assert mod._idle_expired(paths, 60.0) is True
        h = mod.acquire_use_lock(login_dir=td)
        try:
            assert mod._idle_expired(paths, 60.0) is False
        finally:
            mod.release_use_lock(h)
        assert mod._idle_expired(paths, 60.0) is True
        src = open(os.path.join(SCRIPTS, "aoqi-session.py"), encoding="utf-8").read()
        assert "--idle-timeout" in src and "自动关闭常驻登录" in src
    print("  ok  常驻登录空闲超时自动关闭，脚本持锁期间不误关")


def test_serve_healthcheck_uses_full_ready_check():
    src = open(os.path.join(SCRIPTS, "aoqi-session.py"), encoding="utf-8").read()
    assert "page.evaluate(api.READY_CHECK_JS)" in src
    assert 'window.AQLib && window.AQLib.ServiceContainer")' not in src
    print("  ok  共享会话巡检复用完整 READY_CHECK_JS，加载遮罩未消失会触发重建")


def test_api_client_uses_shared_session_even_headless():
    api = load_module("aoqi_api_session_test", "aoqi-api.py")
    calls = {"ensure": [], "locks": 0, "released": 0, "connect_cdp": [], "closed": 0, "stopped": 0}

    class FakeBrowser:
        def __init__(self):
            self.close_calls = 0
            self.contexts = [FakeContext()]

        def close(self):
            self.close_calls += 1

    class FakePage:
        url = "https://aoqi.100bt.com/h5/index.html?gId=7"

        def evaluate(self, js):
            return bool(js)

    class FakeContext:
        pages = [FakePage()]

    class FakeChromium:
        def connect_over_cdp(self, cdp):
            calls["connect_cdp"].append(cdp)
            return FakeBrowser()

    class FakePW:
        def __init__(self):
            self.chromium = FakeChromium()

        def start(self):
            return self

        def stop(self):
            calls["stopped"] += 1

    class FakeSession:
        @staticmethod
        def ensure_session(cdp, **kwargs):
            calls["ensure"].append((cdp, kwargs))
            return {"ok": True, "state": "ready"}

        @staticmethod
        def acquire_use_lock(cdp):
            calls["locks"] += 1
            return object()

        @staticmethod
        def release_use_lock(lock):
            calls["released"] += 1

    class FakePlaywrightModule:
        @staticmethod
        def sync_playwright():
            return FakePW()

    old_sync = sys.modules.get("playwright.sync_api")
    old_loader = api._load_session_module
    saved = sys.modules.get("playwright")
    try:
        fake_sync = FakePlaywrightModule()
        fake_pkg = types.ModuleType("playwright")
        fake_pkg.sync_api = fake_sync
        sys.modules["playwright"] = fake_pkg
        sys.modules["playwright.sync_api"] = fake_sync
        api._load_session_module = lambda: FakeSession
        client = api.AQLibClient(headless=True, chromium="/opt/fake-chromium")
        with client:
            assert client.page is not None and client.page.url.startswith("https://aoqi.100bt.com")
        assert calls["ensure"] and calls["ensure"][0][1]["chromium"] == "/opt/fake-chromium"
        assert calls["connect_cdp"] == [api.DEFAULT_CDP]
        assert calls["locks"] == 1 and calls["released"] == 1
        assert calls["stopped"] == 1
        # 关闭客户端只释放共享页面连接，不能关闭共享浏览器
        assert client._browser is None
    finally:
        api._load_session_module = old_loader
        if old_sync is None:
            sys.modules.pop("playwright.sync_api", None)
        else:
            sys.modules["playwright.sync_api"] = old_sync
        if saved is None:
            sys.modules.pop("playwright", None)
        else:
            sys.modules["playwright"] = saved
    print("  ok  AQLibClient 即使 --headless 也复用共享会话并正确释放使用锁")


if __name__ == "__main__":
    test_paths_port_and_lock()
    test_ensure_reuses_ready_and_external()
    test_clear_stale_profile_lock()
    test_serve_healthcheck_uses_full_ready_check()
    test_idle_timeout_releases_resident_login()
    test_api_client_uses_shared_session_even_headless()
