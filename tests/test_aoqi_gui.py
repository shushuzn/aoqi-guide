#!/usr/bin/env python3
"""aoqi-gui.py 文本定位与掉线检测的轻量回归测试。"""
from __future__ import annotations

import importlib.util
import os
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_gui_module():
    path = os.path.join(SCRIPTS, "aoqi-gui.py")
    spec = importlib.util.spec_from_file_location("aoqi_gui_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_text_selection(mod):
    nodes = [
        {"text": "升级", "x": 65, "y": 196, "w": 203, "h": 41, "order": 67},
        {"text": "升级", "x": 982, "y": 705, "w": 290, "h": 53, "order": 63},
        {"text": "元魂", "x": 1147, "y": 815, "w": 88, "h": 41, "order": 51},
    ]
    sess = object.__new__(mod.VisualSession)
    # 默认取最上层同名节点；同名歧义可用 within 限定到右侧面板
    assert sess.find_text_node("升级", nodes)["x"] == 65
    assert sess.find_text_node("升级", nodes, within=[900, 650, 400, 200])["x"] == 982
    # index 取同名匹配中的第二个
    assert sess.find_text_node("升级", nodes, index=1)["x"] == 982
    # 部分匹配同样受区域约束
    assert sess.find_text_node("魂", nodes, within=[1100, 780, 200, 100])["x"] == 1147
    assert sess.find_text_node("魂", nodes, within=[0, 0, 100, 100]) is None
    assert sess.find_text_node("不存在", nodes) is None


def test_helpers(mod):
    assert mod.compact_text(" 星 神\n槽 ") == "星神槽"
    assert mod.detect_kickout("你的账号在其他地方登录")
    assert mod.detect_kickout("你被一股神秘的力量带出了奥奇世界")
    assert not mod.detect_kickout("星神槽全满级")


class FakeMouse:
    def __init__(self):
        self.events = []

    def click(self, x, y):
        self.events.append(("click", x, y))

    def move(self, x, y, steps=1):
        self.events.append(("move", round(x, 1), round(y, 1), steps))

    def down(self):
        self.events.append(("down",))

    def up(self):
        self.events.append(("up",))


class FakeKeyboard:
    def __init__(self):
        self.events = []

    def press(self, key):
        self.events.append(("press", key))

    def type(self, text, delay=0):
        self.events.append(("type", text, delay))


class FakePage:
    def __init__(self):
        self.mouse = FakeMouse()
        self.keyboard = FakeKeyboard()


def test_search_and_drag_actions(mod):
    sess = object.__new__(mod.VisualSession)
    pg = FakePage()
    sess.pg = pg
    orig_sleep = mod.time.sleep
    mod.time.sleep = lambda _: None
    try:
        sess.run_acts([["search", 1000, 126, "longshen", 0]])
        assert pg.mouse.events == [("click", 1000, 126), ("click", 1000, 126), ("click", 1000, 126)]
        assert pg.keyboard.events == [
            ("press", "Control+A"), ("type", "longshen", 15), ("press", "Enter")
        ]
        pg.mouse.events.clear()
        sess.run_acts([["drag", 10, 20, 30, 40, 0, {"steps": 5}]])
        assert pg.mouse.events[0] == ("move", 10.0, 20.0, 1)
        assert pg.mouse.events[1] == ("down",)
        assert pg.mouse.events[-1] == ("up",)
        moves = [e for e in pg.mouse.events if e[0] == "move"]
        assert len(moves) == 2
        assert moves[-1] == ("move", 30.0, 40.0, 5)
    finally:
        mod.time.sleep = orig_sleep


def test_login_uses_shared_swiftshader_and_webgl_probe(mod):
    assert mod.find_chromium("/opt/x") == "/opt/x"
    class LoginPage(FakePage):
        def __init__(self, webgl=True):
            super().__init__()
            self.webgl = webgl
            self.goto_calls = []
            self.evaluate_calls = []

        def evaluate(self, script):
            self.evaluate_calls.append(script)
            return self.webgl

        def goto(self, url, **kwargs):
            self.goto_calls.append((url, kwargs))

    class LoginCtx:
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

    class LoginBrowser:
        def __init__(self):
            self.page = LoginPage()
            self.contexts = []

        def new_context(self, **kwargs):
            ctx = LoginCtx(self.page)
            self.contexts.append((kwargs, ctx))
            return ctx

    class LoginPW:
        def __init__(self):
            self.chromium = SimpleNamespace(launch=self._launch)
            self.launches = []
            self.browser = LoginBrowser()

        def _launch(self, **kwargs):
            self.launches.append(kwargs)
            return self.browser

    class LoginScan:
        def load_account(self):
            return {"uin": 1}

        def fetch_session_cookie(self, acc):
            return "sid-test"

    args = SimpleNamespace(chromium="/opt/fake-chromium", tesseract="/bin/false",
                           no_kick_check=True, boot_wait=0)
    sess = mod.VisualSession(args, LoginScan())
    pw = LoginPW()
    sess.pw = pw
    orig_sleep = mod.time.sleep
    mod.time.sleep = lambda _: None
    try:
        sess.login()
        assert len(pw.launches) == 1
        kwargs = pw.launches[0]
        assert kwargs["headless"] is True and kwargs["executable_path"] == "/opt/fake-chromium"
        assert "--use-angle=swiftshader" in kwargs["args"]
        assert "--enable-unsafe-swiftshader" in kwargs["args"]
        page = pw.browser.page
        assert page.evaluate_calls and "webgl" in page.evaluate_calls[0].lower()
        assert page.goto_calls and page.goto_calls[0][0] == mod.H5_URL
        assert page.mouse.events == [("click", 1290, 105), ("click", 1290, 105)]
        assert sess.pg is page
        ctx0 = pw.browser.contexts[0][1]
        assert ctx0.cookies == [{
            "name": "h5_auth_sid", "value": "sid-test", "domain": ".100bt.com", "path": "/",
            "httpOnly": False, "secure": True,
        }]
        assert ctx0.closed is False
        # WebGL 不可用时在加载页面前直接报错并关闭上下文
        sess2 = mod.VisualSession(args, LoginScan())
        pw2 = LoginPW()
        pw2.browser.page = LoginPage(webgl=False)
        sess2.pw = pw2
        try:
            sess2.login()
            raise AssertionError("WebGL 不可用应报错")
        except RuntimeError as exc:
            assert "WebGL 不可用" in str(exc)
        assert pw2.browser.page.goto_calls == []
        assert pw2.browser.contexts[0][1].closed is True
    finally:
        mod.time.sleep = orig_sleep


def main():
    mod = load_gui_module()
    test_text_selection(mod)
    test_helpers(mod)
    test_search_and_drag_actions(mod)
    test_login_uses_shared_swiftshader_and_webgl_probe(mod)
    print("aoqi-gui tests ok")


if __name__ == "__main__":
    main()
