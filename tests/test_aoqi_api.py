#!/usr/bin/env python3
"""scripts/aoqi-api.py 接口目录、参数解析与请求构造的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_api():
    spec = importlib.util.spec_from_file_location("aoqi_api_for_test", os.path.join(SCRIPTS, "aoqi-api.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_catalog_contains_core_interfaces():
    mod = load_api()
    cat = mod.load_catalog()
    assert cat["schema"] == "aqlib-api/1"
    pds = cat["services"]["PetDataService"]["methods"]
    for name in ("getMyPets", "viewSinglePet", "getMyPetByPetId"):
        assert name in pds, name
    assert "e" in pds["viewSinglePet"]["params"]
    assert "viewAllPetInWarehouse" in cat["services"]["PetWarehouseService"]["methods"]
    assert "formationBattlePower" in cat["services"]["FormationService"]["properties"]
    assert cat["events"]["PetDataEvent"]["VIEW_SINGLE_PET"] == "view_single_pet"
    meta = mod.catalog_describe(cat, "PetDataService", "viewSinglePet")
    assert meta["kind"] == "method" and meta["name"] == "viewSinglePet"
    prop = mod.catalog_describe(cat, "FormationService", "formationBattlePower")
    assert prop["kind"] == "property" and prop["type"] == "getter"
    for name in ("PetDataService", "FormationService"):
        assert name in cat["declared"]
    try:
        mod.catalog_describe(cat, "NoSuchService")
    except SystemExit:
        pass
    else:
        raise AssertionError("未知服务应抛 SystemExit")
    print("  ok  接口目录包含核心服务、属性与事件常量")


def test_parse_cli_arg():
    mod = load_api()
    assert mod.parse_cli_arg("0") == 0
    assert mod.parse_cli_arg("false") is False
    assert mod.parse_cli_arg("null") is None
    assert mod.parse_cli_arg('"123"') == "123"
    assert mod.parse_cli_arg("abc") == "abc"
    assert mod.parse_cli_arg('{"a": [1, 2]}') == {"a": [1, 2]}
    assert mod.parse_cli_arg("[]") == []
    print("  ok  parse_cli_arg 优先按 JSON 字面量解析，失败回退字符串")


def test_parse_target():
    mod = load_api()
    assert mod.parse_target("PetDataService.getMyPets") == ("PetDataService", "getMyPets")
    try:
        mod.parse_target("PetDataService")
    except SystemExit:
        pass
    else:
        raise AssertionError("缺少点号应抛 SystemExit")
    print("  ok  parse_target 拆分服务与方法")


def test_build_request_modes():
    mod = load_api()
    req = mod.build_request("PetDataService", "getMyPets", [0, False])
    assert req == {
        "action": "call", "service": "PetDataService", "method": "getMyPets",
        "args": [0, False], "waitFor": "return", "timeoutMs": 10000,
    }, req
    req = mod.build_request("PetWarehouseService", "viewAllPetInWarehouse", [], callback=True)
    assert req["waitFor"] == "callback" and req["callback"] is True and "callbackAt" not in req
    req = mod.build_request("SomeService", "m", [1], callback=True, callback_at=0, event="evt")
    assert req["waitFor"] == "any" and req["callbackAt"] == 0 and req["event"] == "evt"
    req = mod.build_request("PetDataService", "viewSinglePet", [314092], event="view_single_pet",
                            timeout_ms=15000, max_depth=3, max_keys=80)
    assert req["waitFor"] == "event" and req["timeoutMs"] == 15000 and req["maxDepth"] == 3 and req["maxKeys"] == 80
    req = mod.build_request("FormationService", "formationBattlePower", action="get")
    assert req == {"action": "get", "service": "FormationService", "name": "formationBattlePower"}
    req = mod.build_request("FormationService", "formationBattlePower", action="get",
                            include_private=True, max_depth=2)
    assert req["includePrivate"] is True and req["maxDepth"] == 2
    print("  ok  build_request 构造 return/callback/event/get 请求")


def test_events_filter_and_offline_client():
    mod = load_api()
    cat = mod.load_catalog()
    ev = mod.catalog_events(cat)
    assert "PetDataEvent" in ev
    filtered = mod.catalog_events(cat, None, "view_single")
    assert filtered["PetDataEvent"] == {"VIEW_SINGLE_PET": "view_single_pet"}
    assert mod.catalog_events(cat, "PetDataEvent") == {"PetDataEvent": ev["PetDataEvent"]}
    client = mod.AQLibClient()
    assert "viewSinglePet" in client.catalog_methods("PetDataService")
    meta = client.describe("PetDataService", "getMyPets")
    assert meta["kind"] == "method" and meta["params"]
    proxy = client.service("PetDataService")
    assert proxy.name == "PetDataService"
    assert "getMyPets" in dir(proxy)
    try:
        proxy.getMyPets(0, False)
    except RuntimeError as exc:
        assert "尚未连接" in str(exc)
    else:
        raise AssertionError("未连接时调用应抛 RuntimeError")
    print("  ok  events 过滤与离线客户端接口元数据")


def test_detect_maintenance_message():
    import datetime as dt
    mod = load_api()
    text = "夜已经很深了！小奥奇们好好休息，明天才有充足的体力继续探险哦！探险时间：6:00—24:00 周四：6:00—22:00"
    msg = mod.detect_maintenance_message(text)
    assert msg and "停服" in msg and "02:00" in msg
    loading = "100% 正在加载游戏，请稍候..."
    assert mod.detect_maintenance_message(loading) is None
    assert mod.detect_maintenance_message("") is None
    tz = dt.timezone(dt.timedelta(hours=8))
    before = mod.diagnose_loading_stall(loading, dt.datetime(2026, 12, 28, 1, 8, tzinfo=tz))
    assert before and "02:00" in before and "不是停服" in before, before
    after = mod.diagnose_loading_stall(loading, dt.datetime(2026, 12, 28, 2, 10, tzinfo=tz))
    assert after and "02:00" in after and "停服" in after, after
    assert mod.diagnose_loading_stall(text, dt.datetime(2026, 12, 28, 1, 8, tzinfo=tz)) is None
    assert mod.diagnose_loading_stall("正常游戏画面", dt.datetime(2026, 12, 28, 1, 8, tzinfo=tz)) is None
    no_webgl = mod.diagnose_loading_stall(
        "20% 正在加载游戏，请稍候...", dt.datetime(2026, 12, 28, 1, 8, tzinfo=tz), webgl_available=False
    )
    assert no_webgl and "WebGL" in no_webgl and "--disable-gpu" in no_webgl
    with_webgl = mod.diagnose_loading_stall(
        loading, dt.datetime(2026, 12, 28, 1, 8, tzinfo=tz), webgl_available=True
    )
    assert with_webgl and "WebGL" not in with_webgl
    assert mod.diagnose_page_readiness({"aqLib": True, "socket": True, "connected": False})
    assert "SocketClient 未连接" in mod.diagnose_page_readiness(
        {"aqLib": True, "socket": True, "connected": False}
    )
    assert mod.diagnose_page_readiness({"aqLib": True, "socket": True, "connected": True}) is None
    assert mod.diagnose_page_readiness(None) is None
    assert "ExtMap" in mod.READY_CHECK_JS and "sendXtMessage" in mod.READY_CHECK_JS
    assert "_socketServerClient" in mod.READY_CHECK_JS and "isConnected" in mod.READY_CHECK_JS
    assert "querySelector('.page')" in mod.READY_CHECK_JS and "opacity" in mod.READY_CHECK_JS
    assert "webgl" in mod.WEBGL_CHECK_JS and "experimental-webgl" in mod.WEBGL_CHECK_JS
    assert "_socketServerClient" in mod.PAGE_STATE_JS
    urls = ["https://aoqi.100bt.com/h5/js/main~1.js",
            "https://aoqi.100bt.com/h5/closed/closed~20211126.mix"]
    assert "停服" in (mod.detect_maintenance_assets(urls) or "")
    assert mod.detect_maintenance_assets(["https://aoqi.100bt.com/h5/js/main~1.js"]) is None
    print("  ok  识别夜间停服文案与 closed 停服资源，02:00 前加载卡住不判停服")


def test_find_chromium_and_headless_launch_kwargs():
    mod = load_api()
    old_env = os.environ.pop("AOQI_CHROMIUM", None)
    old_exists = os.path.exists
    old_which = mod.shutil.which
    try:
        mod.shutil.which = lambda name: None
        mod.os.path.exists = lambda path: path == "/usr/local/bin/chromium"
        kwargs = mod.headless_launch_kwargs()
        assert kwargs["headless"] is True and kwargs["executable_path"] == "/usr/local/bin/chromium"
        assert "--enable-unsafe-swiftshader" in kwargs["args"]
        assert "--use-angle=swiftshader" in kwargs["args"] and "--ignore-gpu-blocklist" in kwargs["args"]
        assert mod.headless_launch_kwargs("/opt/custom/chrome")["executable_path"] == "/opt/custom/chrome"
        os.environ["AOQI_CHROMIUM"] = "/opt/env/chromium"
        assert mod.headless_launch_kwargs()["executable_path"] == "/opt/env/chromium"
        assert mod.find_chromium("/opt/explicit/chrome") == "/opt/explicit/chrome"
    finally:
        mod.os.path.exists = old_exists
        mod.shutil.which = old_which
        if old_env is None:
            os.environ.pop("AOQI_CHROMIUM", None)
        else:
            os.environ["AOQI_CHROMIUM"] = old_env
    print("  ok  Chromium 路径回退与无头启动参数")


def test_connect_error_message_and_webgl_probe():
    mod = load_api()
    err = ValueError("launch failed")
    headless = mod.connect_error_message(True, "http://127.0.0.1:9333", err)
    assert headless.startswith("无头浏览器启动/加载失败：") and "127.0.0.1:9333" not in headless
    cdp = mod.connect_error_message(False, "http://127.0.0.1:9333", err)
    assert cdp.startswith("连接 http://127.0.0.1:9333 失败：")

    class Page:
        def __init__(self, value=None, exc=None):
            self.value = value
            self.exc = exc

        def evaluate(self, script):
            if self.exc:
                raise self.exc
            return self.value

    assert mod.probe_webgl(Page(True)) is True
    assert mod.probe_webgl(Page(False)) is False
    assert mod.probe_webgl(Page(None)) is None
    assert mod.probe_webgl(Page(exc=RuntimeError("boom"))) is None
    print("  ok  连接错误分类与 WebGL 探测")


def test_headless_page_load_retry_and_diagnostics():
    mod = load_api()
    fallback = "1.您的浏览器版本较低无法运行游戏，建议升级或使用最新版本的QQ浏览器\n2.如有问题，请联系客服"
    assert mod.detect_page_init_failure(fallback) and "浏览器版本较低" in mod.detect_page_init_failure(fallback)
    assert mod.detect_page_init_failure("正常游戏画面") is None

    summary = mod.summarize_page_load_failures(
        [(503, "https://aoqi.100bt.com/h5/js/TweenMax.min.js", "script")],
        [("https://service.100bt.com/PubTimeNow.action?callback=x", "net::ERR_ABORTED")],
    )
    assert "HTTP 503" in summary and "TweenMax.min.js" in summary and "PubTimeNow.action" in summary

    class FakeRequest:
        def __init__(self, resource_type):
            self.resource_type = resource_type
            self.failure = "net::ERR_ABORTED"

    class FakeResponse:
        def __init__(self, status, url, resource_type="document"):
            self.status = status
            self.url = url
            self.request = FakeRequest(resource_type)

    class FakePage:
        def __init__(self, fail_attempts=0, *, mode="fallback", maintenance=False):
            self.fail_attempts = fail_attempts
            self.mode = mode
            self.maintenance = maintenance
            self.attempt = 0
            self.goto_calls = 0
            self.ready = False
            self.body = ""
            self.handlers = {}

        def on(self, event, handler):
            self.handlers[event] = handler

        def goto(self, url, **kwargs):
            self.goto_calls += 1
            self.attempt += 1
            if self.maintenance:
                self.body = "夜已经很深了！小奥奇们好好休息，探险时间：6:00—24:00"
                self.ready = False
            elif self.attempt <= self.fail_attempts:
                self.handlers["response"](
                    FakeResponse(503, "https://aoqi.100bt.com/h5/js/TweenMax.min.js", "script")
                )
                self.body = fallback if self.mode == "fallback" else "10%\n正在加载游戏，请稍候..."
                self.ready = False
            else:
                self.body = "游戏主界面"
                self.ready = True
            return FakeResponse(200, url, "document")

        def evaluate(self, script):
            if "window.AQLib" in script:
                return self.ready
            if "innerText" in script:
                return self.body
            if "performance.getEntriesByType" in script:
                return []
            return None

    page = FakePage(fail_attempts=1)
    sleeps = []
    mod._load_headless_game_page(
        page, mod.H5_URL, startup_timeout=1, attempts=2, retry_delay=0,
        sleep=lambda sec: sleeps.append(sec),
    )
    assert page.goto_calls == 2 and page.ready

    page = FakePage(fail_attempts=99)
    try:
        mod._load_headless_game_page(
            page, mod.H5_URL, startup_timeout=1, attempts=2, retry_delay=0,
            sleep=lambda sec: None,
        )
    except RuntimeError as exc:
        text = str(exc)
        assert "已尝试 2 次" in text and "浏览器版本较低" in text, text
        assert "HTTP 503" in text and "TweenMax.min.js" in text, text
    else:
        raise AssertionError("连续加载失败应抛 RuntimeError")
    assert page.goto_calls == 2

    page = FakePage(maintenance=True)
    try:
        mod._load_headless_game_page(
            page, mod.H5_URL, startup_timeout=1, attempts=3, retry_delay=0,
            sleep=lambda sec: None,
        )
    except RuntimeError as exc:
        assert "停服" in str(exc), str(exc)
    else:
        raise AssertionError("夜间停服应直接报错")
    assert page.goto_calls == 1, "停服不得自动重启页面"
    print("  ok  无头页面关键资源 503 自动重载重试，停服不重试并输出资源错误诊断")


def test_batch_and_xt_bridge_requests():
    mod = load_api()
    assert "handleOne" in mod.BRIDGE_JS and "req.batch" in mod.BRIDGE_JS
    xt = mod.build_xt_request("PJXExtension", "2_1_15_0", {}, timeout_ms=1234)
    call = mod.build_request("MoneyService", "getMoneyByMoneytpye", [1])
    batch = mod.build_batch_request([xt, call])
    assert batch["batch"][0] == {
        "action": "xt", "ext": "PJXExtension", "cmd": "2_1_15_0",
        "payload": {}, "timeoutMs": 1234,
    }
    assert batch["batch"][1]["action"] == "call" and batch["batch"][1]["service"] == "MoneyService"

    class Page:
        def __init__(self):
            self.requests = []

        def evaluate(self, js, req):
            self.requests.append((js, req))
            return {"ok": True, "kind": "batch", "value": [
                {"ok": True, "kind": "xt", "value": {"dtc": 4}},
                {"ok": True, "kind": "return", "value": 100},
            ]}

    client = mod.AQLibClient()
    page = Page()
    client.page = page
    res = client.call_batch([xt, call])
    assert res["ok"] is True and len(res["value"]) == 2
    assert page.requests and page.requests[0][0] == mod.BRIDGE_JS
    assert page.requests[0][1] == {"batch": [xt, call]}
    print("  ok  批量/XT 请求构造与 call_batch 单次页面调用")


def test_open_game_page_helper():
    mod = load_api()

    class Ctx:
        def __init__(self, page):
            self.page = page
            self.cookies = []
            self.closed = False

        def add_cookies(self, cookies):
            self.cookies.extend(cookies)

        def new_page(self):
            return self.page

        def close(self):
            self.closed = True

    class Page:
        def __init__(self, webgl):
            self.webgl = webgl
            self.evals = []

        def evaluate(self, js):
            self.evals.append(js)
            return self.webgl

    class Browser:
        def __init__(self, page):
            self.page = page
            self.calls = []
            self.ctx = None

        def new_context(self, **kwargs):
            self.calls.append(kwargs)
            self.ctx = Ctx(self.page)
            return self.ctx

    page = Page(True)
    browser = Browser(page)
    ctx, opened = mod.open_game_page(
        browser, "sid-test", viewport={"width": 1400, "height": 900}, user_agent="UA-Test"
    )
    assert opened is page and ctx is browser.ctx and ctx.closed is False
    assert browser.calls == [{
        "viewport": {"width": 1400, "height": 900},
        "locale": "zh-CN",
        "user_agent": "UA-Test",
    }]
    assert ctx.cookies == [{
        "name": "h5_auth_sid", "value": "sid-test", "domain": ".100bt.com", "path": "/",
        "httpOnly": False, "secure": True,
    }]
    assert page.evals == [mod.WEBGL_CHECK_JS]

    bad_page = Page(False)
    bad_browser = Browser(bad_page)
    try:
        mod.open_game_page(
            bad_browser, "sid-test", viewport={"width": 1280, "height": 800}, user_agent="UA"
        )
    except RuntimeError as exc:
        assert "WebGL 不可用" in str(exc)
    else:
        raise AssertionError("WebGL 不可用应抛错")
    assert bad_browser.ctx.closed is True
    print("  ok  共享游戏登录上下文与 WebGL 预检 helper")


def test_launch_game_page_helper_and_timeout():
    mod = load_api()

    class Ctx:
        def __init__(self, page):
            self.page = page
            self.cookies = []
            self.closed = False

        def add_cookies(self, cookies):
            self.cookies.extend(cookies)

        def new_page(self):
            return self.page

        def close(self):
            self.closed = True

    class Page:
        def __init__(self, webgl=True, ready=True):
            self.webgl = webgl
            self.ready = ready
            self.evals = []
            self.goto_calls = []

        def evaluate(self, js):
            self.evals.append(js)
            if js == mod.WEBGL_CHECK_JS:
                return self.webgl
            if js == mod.AQLIB_READY_JS:
                return self.ready
            return None

        def goto(self, url, **kwargs):
            self.goto_calls.append((url, kwargs))

    class Browser:
        def __init__(self, page):
            self.page = page
            self.contexts = []
            self.closed = False

        def new_context(self, **kwargs):
            ctx = Ctx(self.page)
            self.contexts.append((kwargs, ctx))
            return ctx

        def close(self):
            self.closed = True

    class PW:
        def __init__(self, page):
            self.page = page
            self.chromium = self
            self.launch_calls = []

        def launch(self, **kwargs):
            self.launch_calls.append(kwargs)
            self.browser = Browser(self.page)
            return self.browser

    page = Page()
    pw = PW(page)
    sleeps = []
    browser, opened = mod.launch_game_page(
        pw, "sid-test", user_agent="UA-Test", chromium="/opt/fake-chromium",
        settle_sec=3, sleep=sleeps.append, ready_timeout=10,
    )
    assert opened is page and browser.closed is False
    assert sleeps == [3]
    assert pw.launch_calls[0]["headless"] is True
    assert pw.launch_calls[0]["executable_path"] == "/opt/fake-chromium"
    assert "--use-angle=swiftshader" in pw.launch_calls[0]["args"]
    assert "--enable-unsafe-swiftshader" in pw.launch_calls[0]["args"]
    ctx_kwargs, ctx = browser.contexts[0]
    assert ctx_kwargs["viewport"] == {"width": 1280, "height": 800}
    assert ctx_kwargs["user_agent"] == "UA-Test"
    assert ctx.cookies[0]["name"] == "h5_auth_sid" and ctx.cookies[0]["value"] == "sid-test"
    assert page.goto_calls == [(mod.H5_URL, {"wait_until": "domcontentloaded", "timeout": 60000})]
    assert mod.AQLIB_READY_JS in page.evals

    bad_page = Page(ready=False)
    bad_pw = PW(bad_page)
    try:
        mod.launch_game_page(bad_pw, "sid-test", user_agent="UA", ready_timeout=0)
    except TimeoutError as exc:
        assert "加载超时" in str(exc)
    else:
        raise AssertionError("AQLib 等待超时应抛 TimeoutError")
    assert bad_pw.browser.closed is True

    webgl_page = Page(webgl=False)
    webgl_pw = PW(webgl_page)
    try:
        mod.launch_game_page(webgl_pw, "sid-test", user_agent="UA")
    except RuntimeError as exc:
        assert "WebGL 不可用" in str(exc)
    else:
        raise AssertionError("WebGL 不可用应抛 RuntimeError")
    assert webgl_pw.browser.closed is True and webgl_pw.browser.contexts[0][1].closed is True
    print("  ok  共享 launch_game_page 复用启动/Cookie/WebGL 预检、就绪等待与超时清理")


def main():
    test_catalog_contains_core_interfaces()
    test_parse_cli_arg()
    test_parse_target()
    test_build_request_modes()
    test_events_filter_and_offline_client()
    test_detect_maintenance_message()
    test_find_chromium_and_headless_launch_kwargs()
    test_connect_error_message_and_webgl_probe()
    test_open_game_page_helper()
    test_launch_game_page_helper_and_timeout()
    test_headless_page_load_retry_and_diagnostics()
    test_batch_and_xt_bridge_requests()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
