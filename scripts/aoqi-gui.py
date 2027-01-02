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

import os
import sys
import time  # noqa: F401
from http.server import HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi.gui import (  # noqa: E402,F401
    DEFAULT_LOGIN_DIR,
    H5_URL,
    KICK_LOCK_MSG,
    KICK_MARKERS,
    STATE_JS,
    TREE_JS,
    UA,
    VIEWPORT,
    Handler,
    VisualSession,
    compact_text,
    detect_kickout,
    find_chromium,
    load_api_module,
    load_scan_module,
    ocr_image,
    parse_args,
)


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
