#!/usr/bin/env python3
"""奥奇传说 H5 本地可视化操作服务：常驻 Chromium 会话 + 鼠标/键盘动作 + 画面文本断言。

账号操作前必须先通过 scripts/aoqi-op-guard.py 的任务契约与入口门禁；本服务只负责
已授权任务的可视化执行，不提供探索式点击或入口寻找。

动作仍全部是可视化操作（鼠标 / 键盘），但文字断言默认读 Laya 画面节点的文本树，
不再每次动作后跑全屏 OCR（OCR 单张截图可能耗时十几秒，仅保留为显式可选）。
账号凭据复用 aoqi-scan.py 保存在仓库上级 .aoqi-login/account.json 的 QQ 登录回调（兼容旧仓库内 .aoqi-login），
不把 h5_auth_sid 写入磁盘，也不写入仓库。

默认依赖：playwright、Chromium。显示文本断言不需要 tesseract；只有显式请求
OCR 区域（"ocr": [[x,y,w,h], ...]）时才需要 Pillow + tesseract（chi_sim）。

用法：
  python3 scripts/aoqi-gui.py
  python3 scripts/aoqi-gui.py --port 8765 --login-dir ../.aoqi-login

HTTP 接口（默认仅监听 127.0.0.1）：
  GET  /health   -> {ok, locked, idle, kick_check, text_ok, state_ms, kicked}
  GET  /state    -> {ok, locked, texts: [{text, x, y, w, h, order}, ...]}
  POST /do       -> {"acts": [...], "shot": path?, "expect": ["文字断言", ...],
                     "expect_absent": ["不应出现的文字", ...],
                     "check_kick": true?, "texts": true?, "ocr": [[x,y,w,h], ...]?}
  POST /relogin  -> 重建会话；被安全锁定时需 {"force": true} 才允许

动作格式 acts：
  [x, y, wait?]                    点击
  ["click_text", "文本", wait?, timeout?, options?]
                                    按可见文本定位并点击中心（精确优先，其次是包含该文本的最上层节点）；
                                    options 可传 {"within":[x,y,w,h], "index":0, "dx":0, "dy":0}：
                                    within 限定区域，index 选同文第几个匹配，dx/dy 在文本中心基础上偏移点击
  ["wait_text", "文本", timeout?, interval?]  轮询等待文本出现，默认最多等 5 秒
  ["wait_absent", "文本", timeout?, interval?]  轮询等待文本消失，默认最多等 5 秒
  ["wheel", x, y, dy, wait?]       滚轮
  ["move", x, y, wait?]            移动鼠标
  ["key", "Enter", wait?]          按键
  ["type", "文本", wait?]          输入文本（搜索框优先用拼音/英文，中文可能被游戏输入框忽略）
  ["search", x, y, "文本", wait?, options?]
                                    连点两次聚焦搜索框、全选、输入、再点一次聚焦并回车；options 可传 {"clear_only": true}
  ["drag", x1, y1, x2, y2, wait?, options?]
                                    拖拽（默认单次分步移动，可传 {"steps": 12}；per_step:true 逐帧移动）
  ["wait", seconds]                等待
  ["shot", path, wait?]            截图
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_LOGIN_DIR = os.path.join(os.path.dirname(REPO), ".aoqi-login")
H5_URL = "https://aoqi.100bt.com/h5/index.html?gId=7"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
VIEWPORT = {"width": 1400, "height": 900}
KICK_MARKERS = ("其他地方登录", "连接被断开", "神秘的力量", "带出了奥奇世界")
KICK_LOCK_MSG = "检测到其他登录或掉线提示，已锁定会话并停止操作；确认账号空闲后再手动重登"

# 只读取 Laya 画面树里已渲染文本节点及其屏幕位置，不调用任何游戏业务服务或活动接口。
STATE_JS = r"""
() => {
  const out = [];
  const seen = {};
  const L = window.Laya;
  if (!L || !L.stage) return {nodes: out, no_laya: true};
  const P = L.Point;
  const st = L.stage;
  const sw = Number(st.width) || 0;
  const sh = Number(st.height) || 0;
  const canvas = (st._canvas && st._canvas.getBoundingClientRect) ? st._canvas : document.querySelector('canvas');
  const rect = canvas && canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : null;
  const vw = window.innerWidth || (rect ? rect.width : 0) || 1400;
  const vh = window.innerHeight || (rect ? rect.height : 0) || 900;
  const sx = (rect && sw) ? rect.width / sw : 1;
  const sy = (rect && sh) ? rect.height / sh : 1;
  const ox = rect ? rect.left : 0;
  const oy = rect ? rect.top : 0;
  const walk = (n, depth, parentVisible, parentAlpha, path) => {
    if (!n || depth > 50) return;
    const alpha = parentAlpha * (typeof n.alpha === 'number' ? n.alpha : 1);
    const visible = parentVisible && n.visible !== false && alpha > 0.01;
    if (!visible) return;
    try {
      const tx = typeof n.text === 'string' ? n.text.trim() : '';
      if (tx) {
        let gp = null;
        try {
          if (P && n.localToGlobal) {
            const p = n.localToGlobal(new P(0, 0));
            gp = [Math.round(ox + p.x * sx), Math.round(oy + p.y * sy),
                  Math.round((n.width || 0) * sx), Math.round((n.height || 0) * sy)];
          }
        } catch (e) {}
        if (gp && gp[2] > 0 && gp[3] > 0) {
          const cx = gp[0] + gp[2] / 2;
          const cy = gp[1] + gp[3] / 2;
          if (cx >= 0 && cx <= vw && cy >= 0 && cy <= vh) {
            const key = path + '|' + tx;
            if (!seen[key]) {
              seen[key] = 1;
              out.push({text: tx.slice(0, 240), x: gp[0], y: gp[1], w: gp[2], h: gp[3], order: out.length});
            }
          }
        }
      }
      const cnt = n.numChildren || 0;
      for (let i = 0; i < cnt; i++) {
        const c = n.getChildAt ? n.getChildAt(i) : (n._childs && n._childs[i]);
        walk(c, depth + 1, visible, alpha, path + '.' + i);
      }
    } catch (e) {}
  };
  try { walk(st, 0, true, 1, '0'); } catch (e) { return {nodes: out, error: String(e)}; }
  return {nodes: out, meta: {stageW: sw, stageH: sh, viewport: [vw, vh], rect: rect ? [rect.left, rect.top, rect.width, rect.height] : null}};
}
"""

# 只读 UI 树节点名与屏幕位置，用于定位没有文本标签的图标/按钮（依然不调用任何业务接口）。
TREE_JS = r"""
(re) => {
  const out = [];
  const seen = {};
  const L = window.Laya;
  if (!L || !L.stage) return {nodes: out, no_laya: true};
  const P = L.Point;
  const st = L.stage;
  const sw = Number(st.width) || 0;
  const sh = Number(st.height) || 0;
  const canvas = (st._canvas && st._canvas.getBoundingClientRect) ? st._canvas : document.querySelector('canvas');
  const rect = canvas && canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : null;
  const vw = window.innerWidth || (rect ? rect.width : 0) || 1400;
  const vh = window.innerHeight || (rect ? rect.height : 0) || 900;
  const sx = (rect && sw) ? rect.width / sw : 1;
  const sy = (rect && sh) ? rect.height / sh : 1;
  const ox = rect ? rect.left : 0;
  const oy = rect ? rect.top : 0;
  let rx = null;
  try { rx = re ? new RegExp(re, 'i') : null; } catch (e) { rx = null; }
  const walk = (n, depth, parentVisible, parentAlpha, path) => {
    if (!n || depth > 50 || out.length >= 600) return;
    const alpha = parentAlpha * (typeof n.alpha === 'number' ? n.alpha : 1);
    const visible = parentVisible && n.visible !== false && alpha > 0.01 && n.renderable !== false;
    if (!visible) return;
    try {
      const nm = String(n.name || '').trim();
      if (nm && (!rx || rx.test(nm))) {
        let gp = null;
        try {
          if (P && n.localToGlobal) {
            const p = n.localToGlobal(new P(0, 0));
            gp = [Math.round(ox + p.x * sx), Math.round(oy + p.y * sy),
                  Math.round((n.width || 0) * sx), Math.round((n.height || 0) * sy)];
          }
        } catch (e) {}
        if (gp && gp[2] > 0 && gp[3] > 0) {
          const cx = gp[0] + gp[2] / 2;
          const cy = gp[1] + gp[3] / 2;
          if (cx >= 0 && cx <= vw && cy >= 0 && cy <= vh) {
            const key = nm + '|' + gp.join(',');
            if (!seen[key]) {
              seen[key] = 1;
              out.push({name: nm.slice(0, 120), cls: (n && n.constructor && n.constructor.name) || '',
                        x: gp[0], y: gp[1], w: gp[2], h: gp[3], depth, order: out.length});
            }
          }
        }
      }
      const cnt = n.numChildren || 0;
      for (let i = 0; i < cnt; i++) {
        const c = n.getChildAt ? n.getChildAt(i) : (n._childs && n._childs[i]);
        walk(c, depth + 1, visible, alpha, path + '.' + i);
      }
    } catch (e) {}
  };
  try { walk(st, 0, true, 1, '0'); } catch (e) { return {nodes: out, error: String(e)}; }
  return {nodes: out};
}
"""

def load_scan_module(login_dir: str):
    """复用 aoqi-scan.py 的凭据加载与换新会话函数（脚本名带连字符，动态加载）。"""
    path = os.path.join(HERE, "aoqi-scan.py")
    spec = importlib.util.spec_from_file_location("aoqi_scan_for_gui", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"找不到账号扫描脚本：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.LOGIN_DIR = login_dir
    mod.ACCOUNT_FILE = os.path.join(login_dir, "account.json")
    return mod


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_gui", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"找不到接口脚本：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_chromium(explicit: str | None) -> str | None:
    return load_api_module().find_chromium(explicit)


def compact_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def detect_kickout(text: str) -> bool:
    """判断 OCR 文本里是否出现单点登录被顶下线 / 被带出奥奇世界的提示。"""
    compact = compact_text(text)
    return any(marker in compact for marker in KICK_MARKERS)


def ocr_image(
    image_path: str,
    box: list[float] | None = None,
    lang: str = "chi_sim+eng",
    psm: int = 6,
    tesseract: str = "tesseract",
) -> str:
    """对截图全图或指定区域做 OCR；区域格式 [x, y, w, h]。"""
    from PIL import Image, ImageOps

    im = Image.open(image_path).convert("RGB")
    if box is not None:
        if len(box) != 4:
            raise ValueError("ocr box 必须是 [x, y, w, h]")
        x, y, w, h = (float(v) for v in box)
        im = im.crop((int(x), int(y), int(x + w), int(y + h)))
        gray = ImageOps.autocontrast(ImageOps.grayscale(im))
        gray = gray.resize((max(1, gray.width * 3), max(1, gray.height * 3)))
    else:
        gray = ImageOps.grayscale(im)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
        tmp = fh.name
    try:
        gray.save(tmp)
        proc = subprocess.run(
            [tesseract, tmp, "stdout", "-l", lang, "--psm", str(psm)],
            capture_output=True,
            text=True,
            timeout=25,
        )
        out = proc.stdout or ""
    except Exception:
        out = ""
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return re.sub(r"\s+", " ", out).strip()


class VisualSession:
    def __init__(self, args, scan_mod):
        self.args = args
        self.scan_mod = scan_mod
        self.api_mod = load_api_module()
        self.chromium = self.api_mod.find_chromium(args.chromium)
        self.tesseract = shutil.which(args.tesseract) if not os.path.isabs(args.tesseract) else (
            args.tesseract if os.path.exists(args.tesseract) else None
        )
        self.kick_check = not args.no_kick_check
        self.pw = None
        self.browser = None
        self.ctx = None
        self.pg = None
        self.locked = False
        self.last = time.time()
        self.last_state_meta = None
        self.last_state_ms = 0.0

    def start(self) -> None:
        from playwright.sync_api import sync_playwright

        self.pw = sync_playwright().start()
        self.login()

    def close_browser(self) -> None:
        for name in ("ctx", "browser"):
            obj = getattr(self, name)
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
                setattr(self, name, None)
        self.pg = None

    def shutdown(self) -> None:
        self.close_browser()
        if self.pw is not None:
            try:
                self.pw.stop()
            except Exception:
                pass
            self.pw = None

    def login(self) -> None:
        if self.locked:
            raise RuntimeError(KICK_LOCK_MSG)
        if self.pw is None:
            raise RuntimeError("Playwright 尚未启动")
        acc = self.scan_mod.load_account()
        sid = self.scan_mod.fetch_session_cookie(acc)
        if self.browser is None:
            self.browser = self.pw.chromium.launch(**self.api_mod.headless_launch_kwargs(self.chromium))
        if self.ctx is not None:
            try:
                self.ctx.close()
            except Exception:
                pass
        self.ctx = self.browser.new_context(viewport=VIEWPORT, locale="zh-CN", user_agent=UA)
        self.ctx.add_cookies([{
            "name": "h5_auth_sid",
            "value": sid,
            "domain": ".100bt.com",
            "path": "/",
            "httpOnly": False,
            "secure": True,
        }])
        pg = self.ctx.new_page()
        if self.api_mod.probe_webgl(pg) is False:
            raise RuntimeError(
                "无头浏览器 WebGL 不可用，无法初始化游戏；需启用 SwiftShader 或使用支持 WebGL 的 Chromium"
            )
        pg.goto(H5_URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(max(0.0, self.args.boot_wait))
        # 关闭进入游戏后的前两个浮层；坐标以默认 1400×900 视口为准。
        pg.mouse.click(1290, 105)
        time.sleep(1.6)
        pg.mouse.click(1290, 105)
        time.sleep(1.6)
        self.pg = pg
        self.last = time.time()

    def state_nodes(self) -> tuple[list[dict], bool]:
        """读取当前画面可见文本节点（只读 UI 树，毫秒级；已过滤屏外与透明节点）。"""
        if self.pg is None:
            return [], False
        t0 = time.perf_counter()
        try:
            val = self.pg.evaluate(STATE_JS) or {}
        except Exception:
            self.last_state_ms = round((time.perf_counter() - t0) * 1000, 1)
            return [], False
        self.last_state_ms = round((time.perf_counter() - t0) * 1000, 1)
        self.last_state_meta = val.get("meta")
        nodes = [n for n in (val.get("nodes") or []) if isinstance(n, dict) and n.get("text")]
        return nodes, not bool(val.get("no_laya"))

    def state_tree(self, pattern: str = "") -> list[dict]:
        """读取可见 UI 节点名（可选正则过滤），用于定位没有文本标签的图标按钮。"""
        if self.pg is None:
            return []
        try:
            val = self.pg.evaluate(TREE_JS, pattern or "") or {}
        except Exception:
            return []
        return [n for n in (val.get("nodes") or []) if isinstance(n, dict)]

    def screen_text(self, nodes: list[dict] | None = None) -> str:
        if nodes is None:
            nodes, _ = self.state_nodes()
        return " ".join(str(n.get("text") or "") for n in nodes)

    @staticmethod
    def node_in_region(node: dict, within) -> bool:
        if not within:
            return True
        if not isinstance(within, (list, tuple)) or len(within) != 4:
            raise ValueError("within 必须是 [x, y, w, h]")
        rx, ry, rw, rh = (float(v) for v in within)
        cx = float(node.get("x") or 0) + float(node.get("w") or 0) / 2.0
        cy = float(node.get("y") or 0) + float(node.get("h") or 0) / 2.0
        return rx <= cx <= rx + rw and ry <= cy <= ry + rh

    def find_text_node(self, query: str, nodes: list[dict] | None = None,
                       within=None, index: int = 0) -> dict | None:
        if nodes is None:
            nodes, _ = self.state_nodes()
        q = str(query or "").strip()
        if not q:
            return None
        pool = [n for n in nodes if self.node_in_region(n, within)]
        exact = [n for n in pool if str(n.get("text") or "").strip() == q]
        part = [n for n in pool if q in str(n.get("text") or "")]
        matches = exact or part
        if not matches:
            return None
        if exact:
            # 画面树后绘制的节点在上层，多个同名文本默认先选最上层；可用 within/index 消歧
            matches.sort(key=lambda n: int(n.get("order") or 0), reverse=True)
        else:
            # 文本越短越可能是目标按钮本身，其次取最上层节点
            matches.sort(key=lambda n: (len(str(n.get("text") or "")),
                                        -int(n.get("order") or 0),
                                        int(n.get("y") or 0), int(n.get("x") or 0)))
        try:
            idx = int(index)
        except (TypeError, ValueError):
            idx = 0
        if idx < 0 or idx >= len(matches):
            return None
        return matches[idx]

    def check_kick(self, nodes: list[dict] | None = None) -> bool:
        """只读检测掉线提示；命中后锁定会话，拒绝后续动作与自动重登。"""
        if self.locked:
            return True
        if not self.kick_check:
            return False
        if nodes is None:
            nodes, _ = self.state_nodes()
        if detect_kickout(self.screen_text(nodes)):
            self.locked = True
            return True
        return False

    def wait_for_text(self, query: str, timeout: float = 5.0, interval: float = 0.05,
                      absent: bool = False, within=None, index: int = 0):
        """轮询画面文本树，直到文本出现（或消失）；超时抛 TimeoutError。"""
        q = str(query or "").strip()
        if not q:
            raise ValueError("等待文本不能为空")
        deadline = time.time() + max(0.0, float(timeout))
        step = max(0.02, float(interval))
        while True:
            nodes, _ = self.state_nodes()
            if self.check_kick(nodes):
                raise RuntimeError(KICK_LOCK_MSG)
            if absent:
                present = any(q in str(n.get("text") or "") and self.node_in_region(n, within)
                              for n in nodes)
                if not present:
                    return True
            else:
                target = self.find_text_node(q, nodes, within=within, index=index)
                if target is not None:
                    return target
            if time.time() >= deadline:
                action = "消失" if absent else "出现"
                raise TimeoutError(f"等待文本{action}超时：{q!r}（{float(timeout):.1f}s）")
            time.sleep(step)

    def run_acts(self, acts) -> None:
        pg = self.pg
        if pg is None:
            raise RuntimeError("游戏页面尚未登录")
        for act in acts or []:
            if not isinstance(act, (list, tuple)) or not act:
                raise ValueError(f"无效动作：{act!r}")
            kind = act[0]
            if isinstance(kind, (int, float)):
                pg.mouse.click(kind, act[1])
                time.sleep(act[2] if len(act) > 2 else 0.8)
            elif kind == "click_text":
                text = str(act[1])
                timeout = float(act[3]) if len(act) > 3 else 0.0
                opts = act[4] if len(act) > 4 and isinstance(act[4], dict) else {}
                within = opts.get("within")
                index = int(opts.get("index", 0) or 0)
                dx = float(opts.get("dx", 0) or 0)
                dy = float(opts.get("dy", 0) or 0)
                if timeout > 0:
                    target = self.wait_for_text(text, timeout=timeout, within=within, index=index)
                else:
                    nodes, _ = self.state_nodes()
                    if self.check_kick(nodes):
                        raise RuntimeError(KICK_LOCK_MSG)
                    target = self.find_text_node(text, nodes, within=within, index=index)
                if target is None:
                    raise ValueError(f"画面里没找到文本：{text!r}（within={within}, index={index}）")
                x = float(target["x"]) + float(target["w"]) / 2.0 + dx
                y = float(target["y"]) + float(target["h"]) / 2.0 + dy
                pg.mouse.click(x, y)
                time.sleep(act[2] if len(act) > 2 else 0.8)
            elif kind == "wait_text":
                opts = act[4] if len(act) > 4 and isinstance(act[4], dict) else {}
                self.wait_for_text(str(act[1]),
                                   timeout=float(act[2]) if len(act) > 2 else 5.0,
                                   interval=float(act[3]) if len(act) > 3 else 0.05,
                                   within=opts.get("within"), index=int(opts.get("index", 0) or 0))
            elif kind == "wait_absent":
                opts = act[4] if len(act) > 4 and isinstance(act[4], dict) else {}
                self.wait_for_text(str(act[1]),
                                   timeout=float(act[2]) if len(act) > 2 else 5.0,
                                   interval=float(act[3]) if len(act) > 3 else 0.05,
                                   absent=True, within=opts.get("within"))
            elif kind == "wheel":
                pg.mouse.move(act[1], act[2])
                pg.mouse.wheel(0, act[3])
                time.sleep(act[4] if len(act) > 4 else 0.6)
            elif kind == "move":
                pg.mouse.move(act[1], act[2])
                time.sleep(act[3] if len(act) > 3 else 0.3)
            elif kind == "key":
                pg.keyboard.press(str(act[1]))
                time.sleep(act[2] if len(act) > 2 else 0.4)
            elif kind == "type":
                pg.keyboard.type(str(act[1]))
                time.sleep(act[2] if len(act) > 2 else 0.4)
            elif kind == "search":
                x, y = float(act[1]), float(act[2])
                text = str(act[3]) if len(act) > 3 else ""
                opts = act[5] if len(act) > 5 and isinstance(act[5], dict) else {}
                # 游戏内搜索框是覆盖在画布上的输入层，首次点击只用于激活，需点第二次才能聚焦
                pg.mouse.click(x, y)
                time.sleep(float(opts.get("first_click_wait", 0.18)))
                pg.mouse.click(x, y)
                time.sleep(float(opts.get("click_wait", 0.2)))
                pg.keyboard.press("Control+A")
                time.sleep(0.08)
                if not opts.get("clear_only") and text:
                    pg.keyboard.type(text, delay=int(opts.get("key_delay", 15)))
                    time.sleep(float(opts.get("type_settle", 0.15)))
                if opts.get("enter", True):
                    # 游戏在输入后会失焦，回车前需再次单击输入框恢复焦点
                    if opts.get("submit_click", True):
                        pg.mouse.click(x, y)
                        time.sleep(float(opts.get("submit_wait", 0.35)))
                    pg.keyboard.press("Enter")
                time.sleep(act[4] if len(act) > 4 else 0.6)
            elif kind == "drag":
                x1, y1, x2, y2 = (float(v) for v in act[1:5])
                opts = act[6] if len(act) > 6 and isinstance(act[6], dict) else {}
                steps = max(1, int(opts.get("steps", 12)))
                pg.mouse.move(x1, y1)
                time.sleep(float(opts.get("hover_wait", 0.1)))
                pg.mouse.down()
                time.sleep(float(opts.get("down_wait", 0.12)))
                if opts.get("per_step"):
                    interval = max(0.0, float(opts.get("interval", 0.02)))
                    for i in range(1, steps + 1):
                        pg.mouse.move(x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps)
                        if interval > 0:
                            time.sleep(interval)
                else:
                    pg.mouse.move(x2, y2, steps=steps)
                    time.sleep(float(opts.get("settle_wait", 0.15)))
                time.sleep(float(opts.get("drop_wait", 0.12)))
                pg.mouse.up()
                time.sleep(act[5] if len(act) > 5 else 0.8)
            elif kind == "wait":
                time.sleep(float(act[1]))
            elif kind == "shot":
                pg.screenshot(path=str(act[1]))
                time.sleep(act[2] if len(act) > 2 else 0.2)
            else:
                raise ValueError(f"不支持的动作：{kind!r}")

    def do(self, data: dict) -> dict:
        if self.locked:
            return {"ok": False, "locked": True, "kicked": True, "error": KICK_LOCK_MSG}
        if self.pg is None:
            return {"ok": False, "error": "游戏页面尚未登录"}
        t0 = time.perf_counter()
        try:
            self.run_acts(data.get("acts") or [])
        except Exception as exc:
            actions_ms = round((time.perf_counter() - t0) * 1000, 1)
            self.last = time.time()
            nodes, text_ok = self.state_nodes()
            return {
                "ok": False,
                "error": str(exc),
                "locked": self.locked,
                "kicked": self.locked,
                "text_ok": text_ok,
                "actions_ms": actions_ms,
                "state_ms": self.last_state_ms,
                "total_ms": round((time.perf_counter() - t0) * 1000, 1),
                "visible_texts": [str(n.get("text") or "") for n in nodes[:60]],
            }
        actions_ms = round((time.perf_counter() - t0) * 1000, 1)
        self.last = time.time()
        shot = data.get("shot")
        if shot:
            self.pg.screenshot(path=str(shot))

        # 快速路径：读画面文本树，默认用于掉线检测与文字断言，不跑 OCR。
        t_state = time.perf_counter()
        nodes, text_ok = self.state_nodes()
        state_ms = round((time.perf_counter() - t_state) * 1000, 1)
        combined = self.screen_text(nodes)
        check_kick = bool(data.get("check_kick", True))
        kicked = self.kick_check and check_kick and detect_kickout(combined)
        if kicked:
            self.locked = True
            return {
                "ok": False,
                "shot": shot,
                "kicked": True,
                "locked": True,
                "text_ok": text_ok,
                "actions_ms": actions_ms,
                "state_ms": state_ms,
                "total_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error": KICK_LOCK_MSG,
            }

        haystack = compact_text(combined)
        expects = data.get("expect") or []
        expects_absent = data.get("expect_absent") or []
        assert_results = []
        for expected in expects:
            ok = compact_text(str(expected)) in haystack
            assert_results.append({"text": str(expected), "ok": ok})
        for expected in expects_absent:
            ok = compact_text(str(expected)) not in haystack
            assert_results.append({"text": str(expected), "ok": ok, "absent": True})
        assert_ok = all(x["ok"] for x in assert_results) if assert_results else True

        # OCR 仅仅在调用方显式传入 ocr 区域时才运行（慢，属于兜底手段）。
        ocr_texts = []
        ocr_ms = 0.0
        boxes = data.get("ocr")
        if isinstance(boxes, list) and boxes:
            if not shot:
                fd, shot = tempfile.mkstemp(prefix="aoqi-gui-", suffix=".png")
                os.close(fd)
                self.pg.screenshot(path=shot)
            t_ocr = time.perf_counter()
            try:
                ocr_texts = [
                    ocr_image(shot, box, data.get("lang", "chi_sim+eng"),
                              int(data.get("psm", 6)), self.tesseract or "tesseract")
                    for box in boxes
                ]
            except Exception as exc:
                return {"ok": False, "shot": shot, "error": f"OCR 失败：{exc!r}",
                        "locked": False, "text_ok": text_ok}
            ocr_ms = round((time.perf_counter() - t_ocr) * 1000, 1)

        result = {
            "ok": assert_ok,
            "shot": shot,
            "ocr": ocr_texts,
            "assert_ok": assert_ok,
            "asserts": assert_results,
            "assertion_failed": not assert_ok,
            "locked": False,
            "text_ok": text_ok,
            "actions_ms": actions_ms,
            "state_ms": state_ms,
            "ocr_ms": ocr_ms,
            "total_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
        if data.get("texts"):
            result["texts"] = nodes
        return result

    def relogin(self, force: bool = False) -> dict:
        if self.locked and not force:
            return {"ok": False, "locked": True, "error": KICK_LOCK_MSG + "；确认空闲后传 {\"force\": true} 重登"}
        self.locked = False
        self.login()
        return {"ok": True, "locked": False}

    def health(self) -> dict:
        if self.pg is None:
            return {
                "ok": False,
                "locked": self.locked,
                "idle": round(time.time() - self.last, 1),
                "kick_check": self.kick_check,
                "text_ok": False,
                "state_ms": self.last_state_ms,
                "kicked": self.locked,
            }
        nodes, text_ok = self.state_nodes()
        kicked = self.check_kick(nodes) if text_ok else self.locked
        return {
            "ok": True,
            "locked": self.locked,
            "idle": round(time.time() - self.last, 1),
            "kick_check": self.kick_check,
            "text_ok": text_ok,
            "state_ms": self.last_state_ms,
            "kicked": bool(kicked),
        }

    def state(self) -> dict:
        nodes, text_ok = self.state_nodes()
        kicked = self.check_kick(nodes) if text_ok else self.locked
        return {"ok": text_ok, "locked": self.locked, "kicked": bool(kicked),
                "text_ok": text_ok, "texts": nodes, "meta": self.last_state_meta,
                "state_ms": self.last_state_ms}

    def keepalive(self) -> None:
        if self.pg is None or self.locked:
            return
        if time.time() - self.last <= self.args.keepalive_idle:
            return
        nodes, _ = self.state_nodes()
        if self.check_kick(nodes):
            return
        try:
            self.pg.keyboard.press("Shift")
            self.pg.mouse.move(35, 892)
            self.last = time.time()
        except Exception:
            pass


class Handler(BaseHTTPRequestHandler):
    session: VisualSession | None = None

    def log_message(self, *args):
        pass

    def _send(self, obj: dict, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        n = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def do_GET(self):
        if self.path == "/health":
            return self._send(self.session.health())
        if self.path == "/state":
            return self._send(self.session.state())
        if self.path.startswith("/tree"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            pattern = (q.get("re") or [""])[0]
            nodes = self.session.state_tree(pattern)
            return self._send({"ok": True, "locked": self.session.locked,
                               "kicked": self.session.locked, "nodes": nodes})
        return self._send({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        try:
            data = self._read_json()
            if self.path == "/relogin":
                result = self.session.relogin(force=bool(data.get("force")))
                return self._send(result, 200 if result.get("ok") else 409)
            if self.path == "/do":
                try:
                    result = self.session.do(data)
                except Exception as exc:
                    return self._send({"ok": False, "error": repr(exc)}, 500)
                return self._send(result, 200)
            return self._send({"ok": False, "error": "not found"}, 404)
        except Exception as exc:
            return self._send({"ok": False, "error": repr(exc)}, 400)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="奥奇传说 H5 本地可视化操作服务（Playwright + 画面文本树）")
    ap.add_argument("--host", default=os.environ.get("AOQI_GUI_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("AOQI_GUI_PORT", "8765")))
    ap.add_argument("--login-dir", default=os.environ.get("AOQI_LOGIN_DIR", DEFAULT_LOGIN_DIR),
                    help="cookie 凭据目录（默认仓库上级 .aoqi-login，兼容旧仓库内 .aoqi-login）")
    ap.add_argument("--chromium", default=os.environ.get("AOQI_CHROMIUM"),
                    help="Chromium 可执行文件路径")
    ap.add_argument("--tesseract", default=os.environ.get("AOQI_TESSERACT", "tesseract"))
    ap.add_argument("--boot-wait", type=float, default=19.0, help="进入 H5 后的加载等待秒数")
    ap.add_argument("--keepalive-idle", type=float, default=45.0,
                    help="空闲超过该秒数后发送 Shift/移动鼠标保活")
    ap.add_argument("--no-kick-check", action="store_true",
                    help="关闭每次动作后的 OCR 掉线提示检测（不推荐）")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    scan_mod = load_scan_module(args.login_dir)
    session = VisualSession(args, scan_mod)
    try:
        session.start()
    except Exception as exc:
        print(f"启动 H5 会话失败：{exc}", file=sys.stderr)
        session.shutdown()
        return 1
    Handler.session = session
    srv = HTTPServer((args.host, args.port), Handler)
    srv.timeout = 1
    print(f"aoqi-gui 已启动：http://{args.host}:{args.port}（kick_check={session.kick_check}）", flush=True)
    try:
        while True:
            srv.handle_request()
            session.keepalive()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        session.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())