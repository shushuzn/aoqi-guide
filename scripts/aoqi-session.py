#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奥奇传说 H5 共享登录会话：一个常驻无头浏览器，所有账号脚本复用同一个 CDP 页面。

设计目标：
- 只启动一次持久化 Chromium（用户目录在仓库外 .aoqi-login/profile），保存 Cookie /
  LocalStorage 等登录状态；
- 启动或重载页面时用已保存账号凭据换取一次 h5_auth_sid，之后所有脚本只连接
  http://127.0.0.1:9333 复用已就绪页面，不再各自启动浏览器、重复换会话；
- 跨进程文件锁保证同一时间只有一个脚本操作共享页面，避免请求监听器串线；
- 浏览器进程异常退出后，下一次 ensure 自动重建。

常用命令（在仓库根目录执行，结果与会话文件只写仓库外 .aoqi-login）：
  python3 scripts/aoqi-session.py ensure     # 确保共享会话就绪，已就绪则直接复用
  python3 scripts/aoqi-session.py status     # 查看会话、CDP 与就绪状态
  python3 scripts/aoqi-session.py stop       # 停止共享会话
  python3 scripts/aoqi-session.py serve      # 前台运行会话守护进程（供 ensure 自动拉起）

所有 AQLibClient 脚本与 aoqi-scan.py 会自动调用 ensure，无需逐个加参数。
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import importlib.util
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_session", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
DEFAULT_LOGIN_DIR = os.path.join(os.path.dirname(REPO), ".aoqi-login")
DEFAULT_CDP = "http://127.0.0.1:9333"
SESSION_SCHEMA = "aoqi-session/1"
SESSION_FILE = "session.json"
SESSION_LOG = "session.log"
START_LOCK = "session.start.lock"
LIFE_LOCK = "session.lock"
USE_LOCK = "session.use.lock"
PROFILE_DIR = "profile"


class SessionError(RuntimeError):
    """共享登录会话无法启动或不可用。"""


def _now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _paths(login_dir: str | None = None) -> dict:
    base = os.path.abspath(login_dir or os.environ.get("AOQI_LOGIN_DIR") or DEFAULT_LOGIN_DIR)
    return {
        "loginDir": base,
        "profileDir": os.path.join(base, PROFILE_DIR),
        "sessionFile": os.path.join(base, SESSION_FILE),
        "logFile": os.path.join(base, SESSION_LOG),
        "startLock": os.path.join(base, START_LOCK),
        "lifeLock": os.path.join(base, LIFE_LOCK),
        "useLock": os.path.join(base, USE_LOCK),
        "activityFile": os.path.join(base, "activity"),
    }


def _ensure_private_dir(path: str) -> None:
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _normalize_cdp(cdp: str | None) -> str:
    raw = str(cdp or os.environ.get("AOQI_CDP") or DEFAULT_CDP).strip().rstrip("/")
    if not raw.startswith(("http://", "https://")):
        raw = "http://" + raw
    return raw


def _cdp_host_port(cdp: str | None = None) -> tuple[str, int]:
    value = _normalize_cdp(cdp)
    host_port = value.split("://", 1)[-1].split("/", 1)[0]
    if host_port.startswith("["):
        host, _, rest = host_port[1:].partition("]")
        port_text = rest.lstrip(":")
    else:
        host, _, port_text = host_port.rpartition(":")
    try:
        port = int(port_text)
    except (TypeError, ValueError) as exc:
        raise SessionError(f"CDP 地址缺少端口：{value}") from exc
    if not (1 <= port <= 65535):
        raise SessionError(f"CDP 端口无效：{port}")
    return host, port


def cdp_port(cdp: str | None = None) -> int:
    return _cdp_host_port(cdp)[1]


def is_local_cdp(cdp: str | None = None) -> bool:
    host, _ = _cdp_host_port(cdp)
    return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0")


def cdp_alive(cdp: str | None = None, timeout: float = 1.5) -> bool:
    url = _normalize_cdp(cdp) + "/json/version"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200)) < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _pid_alive(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _read_session(paths: dict) -> dict:
    try:
        with open(paths["sessionFile"], encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _atomic_write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    WRITE_UTILS.atomic_write_json(path, data, indent=2, mode=0o600)


def _session_state(paths: dict, cdp: str) -> dict:
    raw = _read_session(paths)
    if not raw:
        return {}
    raw_cdp = _normalize_cdp(raw.get("cdp")) if raw.get("cdp") else ""
    if raw_cdp and raw_cdp != _normalize_cdp(cdp):
        return {}
    state = str(raw.get("state") or "")
    pid = raw.get("pid")
    pid_alive = _pid_alive(pid if isinstance(pid, int) else None)
    out = dict(raw)
    out["pidAlive"] = pid_alive
    out["state"] = state
    out["cdpAlive"] = cdp_alive(cdp)
    out["ok"] = bool(state == "ready" and pid_alive and out["cdpAlive"])
    return out


def _log_tail(paths: dict, limit: int = 1200) -> str:
    try:
        with open(paths["logFile"], "rb") as fh:
            data = fh.read()
        return data[-limit:].decode("utf-8", "replace").strip()
    except OSError:
        return ""


@contextlib.contextmanager
def _file_lock(path: str):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    fh = os.fdopen(fd, "a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield fh
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def _touch_activity(paths: dict) -> None:
    """记录最近一次账号脚本使用时间，供常驻会话空闲自动关闭。"""
    try:
        os.makedirs(paths["loginDir"], mode=0o700, exist_ok=True)
        fd = os.open(paths["activityFile"], os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(fd)
        os.utime(paths["activityFile"], None)
        os.chmod(paths["activityFile"], 0o600)
    except OSError:
        pass


def _use_lock_active(paths: dict) -> bool:
    """当前是否有脚本持有共享页面使用锁（有则不得按空闲关闭会话）。"""
    try:
        fd = os.open(paths["useLock"], os.O_RDWR)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
    finally:
        os.close(fd)


def _idle_expired(paths: dict, idle_timeout: float) -> bool:
    if idle_timeout <= 0 or _use_lock_active(paths):
        return False
    try:
        last = os.path.getmtime(paths["activityFile"])
    except OSError:
        return False
    return (time.time() - last) >= float(idle_timeout)


def acquire_use_lock(cdp: str | None = None, login_dir: str | None = None, *,
                     blocking: bool = True, timeout: float | None = None):
    """获取共享页面使用锁，返回文件句柄；跨脚本串行访问，避免监听器串线。"""
    paths = _paths(login_dir)
    _ensure_private_dir(paths["loginDir"])
    fd = os.open(paths["useLock"], os.O_RDWR | os.O_CREAT, 0o600)
    fh = os.fdopen(fd, "a+", encoding="utf-8")
    flags = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
    deadline = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
    while True:
        try:
            fcntl.flock(fh.fileno(), flags)
            return fh
        except BlockingIOError:
            if deadline is None or time.monotonic() >= deadline:
                fh.close()
                raise SessionError("共享登录会话正被其他脚本使用，等待超时")
            time.sleep(0.2)


def release_use_lock(handle) -> None:
    if handle is None:
        return
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def _wait_ready(paths: dict, cdp: str, timeout: float, expected_pid: int | None = None) -> dict:
    deadline = time.monotonic() + max(0.1, float(timeout))
    last = {}
    while time.monotonic() < deadline:
        state = _session_state(paths, cdp)
        if state:
            last = state
            if state.get("state") == "ready" and state.get("ok"):
                state["reused"] = bool(expected_pid is None)
                return state
            if state.get("state") == "error":
                msg = state.get("error") or "共享登录会话启动失败"
                raise SessionError(msg)
            if not state.get("pidAlive") and expected_pid is not None:
                tail = _log_tail(paths)
                raise SessionError("共享登录会话进程已退出" + (f"：{tail}" if tail else ""))
        elif cdp_alive(cdp):
            return {"ok": True, "state": "ready", "cdp": _normalize_cdp(cdp),
                    "managed": False, "reused": True, "external": True}
        if expected_pid is not None and not _pid_alive(expected_pid):
            state = _session_state(paths, cdp)
            if state.get("state") == "error":
                raise SessionError(state.get("error") or "共享登录会话启动失败")
            tail = _log_tail(paths)
            raise SessionError("共享登录会话进程已退出" + (f"：{tail}" if tail else ""))
        time.sleep(0.3)
    detail = last.get("state") or "starting"
    tail = _log_tail(paths)
    raise SessionError(f"等待共享登录会话就绪超时（{detail}）" + (f"：{tail}" if tail else ""))


def ensure_session(cdp: str | None = None, login_dir: str | None = None, chromium: str | None = None,
                   timeout: float = 120.0, settle_sec: float = 11.0, *,
                   allow_start: bool = True) -> dict:
    """确保共享 CDP 会话可用；不存在时自动拉起常驻会话进程。"""
    cdp_url = _normalize_cdp(cdp)
    cdp_port(cdp_url)
    if not is_local_cdp(cdp_url) and not cdp_alive(cdp_url):
        raise SessionError(f"外部 CDP 不可用：{cdp_url}")
    paths = _paths(login_dir)
    _ensure_private_dir(paths["loginDir"])

    state = _session_state(paths, cdp_url)
    if state.get("ok"):
        _touch_activity(paths)
        state["reused"] = True
        return state
    if state.get("state") in ("starting", "ready") and state.get("pidAlive"):
        ready = _wait_ready(paths, cdp_url, timeout)
        _touch_activity(paths)
        return ready
    if cdp_alive(cdp_url):
        return {"ok": True, "state": "ready", "cdp": cdp_url, "managed": False,
                "reused": True, "external": True}

    if not allow_start:
        raise SessionError("没有可用的共享登录会话；请先运行 python3 scripts/aoqi-session.py ensure")

    with _file_lock(paths["startLock"]):
        state = _session_state(paths, cdp_url)
        if state.get("ok"):
            _touch_activity(paths)
            state["reused"] = True
            return state
        if state.get("state") in ("starting", "ready") and state.get("pidAlive"):
            wait_pid = None
        elif cdp_alive(cdp_url):
            return {"ok": True, "state": "ready", "cdp": cdp_url, "managed": False,
                    "reused": True, "external": True}
        else:
            _ensure_private_dir(paths["profileDir"])
            os.makedirs(paths["loginDir"], mode=0o700, exist_ok=True)
            log_fh = open(paths["logFile"], "ab")
            cmd = [
                sys.executable, os.path.abspath(__file__), "serve",
                "--cdp", cdp_url, "--login-dir", paths["loginDir"],
                "--timeout", str(max(1.0, float(timeout))),
                "--settle-sec", str(max(0.0, float(settle_sec))),
            ]
            if chromium:
                cmd += ["--chromium", chromium]
            try:
                proc = subprocess.Popen(
                    cmd, stdin=subprocess.DEVNULL, stdout=log_fh, stderr=subprocess.STDOUT,
                    start_new_session=True, close_fds=True,
                )
            except Exception as exc:
                raise SessionError(f"无法启动共享登录会话进程：{exc}") from exc
            finally:
                log_fh.close()
            wait_pid = proc.pid
    return _wait_ready(paths, cdp_url, timeout, expected_pid=wait_pid)


def _status(cdp: str | None = None, login_dir: str | None = None) -> dict:
    cdp_url = _normalize_cdp(cdp)
    paths = _paths(login_dir)
    state = _session_state(paths, cdp_url)
    if state:
        state["managed"] = True
        return state
    alive = cdp_alive(cdp_url)
    return {
        "schema": SESSION_SCHEMA,
        "ok": bool(alive),
        "state": "external" if alive else "stopped",
        "cdp": cdp_url,
        "cdpAlive": alive,
        "managed": False,
        "profileDir": paths["profileDir"],
        "sessionFile": paths["sessionFile"],
    }


def _browser_cookie(sid: str) -> dict:
    return {
        "name": "h5_auth_sid",
        "value": sid,
        "domain": ".100bt.com",
        "path": "/",
        "httpOnly": False,
        "secure": True,
    }


def _clear_stale_profile_lock(profile_dir: str) -> None:
    """清理失效的 Chromium Singleton 锁；同机存活进程占用时拒绝启动。"""
    lock = os.path.join(profile_dir, "SingletonLock")
    if not os.path.lexists(lock):
        return
    stale = True
    try:
        target = os.readlink(lock)
    except OSError:
        target = ""
    if target:
        host, _, pid_text = target.rpartition("-")
        if host and pid_text.isdigit():
            stale = (host != socket.gethostname()) or (not _pid_alive(int(pid_text)))
    if not stale:
        raise SessionError(
            f"浏览器用户目录正被本机进程占用：{profile_dir}（SingletonLock={target}）；"
            "请先停止占用该目录的浏览器或运行 aoqi-session.py stop"
        )
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        path = os.path.join(profile_dir, name)
        try:
            if os.path.lexists(path):
                os.unlink(path)
        except OSError:
            pass


def _find_or_create_page(ctx):
    for page in ctx.pages:
        if "aoqi.100bt.com" in (page.url or ""):
            return page
    if ctx.pages:
        return ctx.pages[0]
    return ctx.new_page()


def serve(cdp: str | None = None, login_dir: str | None = None, chromium: str | None = None,
          timeout: float = 120.0, settle_sec: float = 11.0, idle_timeout: float = 120.0) -> int:
    """常驻守护进程：启动持久化 Chromium 并保持游戏页面就绪。"""
    cdp_url = _normalize_cdp(cdp)
    port = cdp_port(cdp_url)
    paths = _paths(login_dir)
    _ensure_private_dir(paths["loginDir"])
    _ensure_private_dir(paths["profileDir"])

    life_fh = open(paths["lifeLock"], "a+", encoding="utf-8")
    try:
        fcntl.flock(life_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        life_fh.close()
        return 0

    stop = {"flag": False}

    def on_signal(signum, frame):
        stop["flag"] = True

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, on_signal)
        except (ValueError, OSError):
            pass

    base = {
        "schema": SESSION_SCHEMA,
        "pid": os.getpid(),
        "cdp": cdp_url,
        "port": port,
        "loginDir": paths["loginDir"],
        "profileDir": paths["profileDir"],
        "startedAt": _now_utc(),
        "chromium": chromium or os.environ.get("AOQI_CHROMIUM") or "",
    }
    _atomic_write_json(paths["sessionFile"], {**base, "ok": False, "state": "starting"})
    pw = None
    ctx = None
    try:
        api = _load_module("aoqi_api_for_session", "aoqi-api.py")
        scan = _load_module("aoqi_scan_for_session", "aoqi-scan.py")
        account = scan.load_account()
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        launch = api.headless_launch_kwargs(chromium)
        launch.pop("headless", None)
        args = list(launch.get("args") or [])
        args += [f"--remote-debugging-port={port}", "--remote-allow-origins=*",
                 "--no-first-run", "--no-default-browser-check"]
        launch["args"] = args
        launch["timeout"] = int(min(60.0, max(10.0, float(timeout))) * 1000)
        _clear_stale_profile_lock(paths["profileDir"])
        ctx = pw.chromium.launch_persistent_context(paths["profileDir"], headless=True, **launch)
        ctx.set_default_timeout(120000)
        page = _find_or_create_page(ctx)

        def load_game_page():
            sid = scan.fetch_session_cookie(account)
            ctx.add_cookies([_browser_cookie(sid)])
            api._load_headless_game_page(page, api.H5_URL, startup_timeout=float(timeout))
            if settle_sec > 0:
                time.sleep(float(settle_sec))
            check = page.evaluate(api.READY_CHECK_JS)
            if not check:
                raise RuntimeError("游戏页面已加载但 SocketClient 未就绪")

        load_game_page()
        ready_at = _now_utc()
        _touch_activity(paths)
        _atomic_write_json(paths["sessionFile"], {
            **base, "ok": True, "state": "ready", "readyAt": ready_at,
            "ready": True, "check": True,
        })
        print(f"[{ready_at}] 共享登录会话就绪：{cdp_url} pid={os.getpid()}", flush=True)
        while not stop["flag"]:
            for _ in range(10):
                if stop["flag"]:
                    break
                time.sleep(0.2)
            if stop["flag"]:
                break
            if idle_timeout > 0 and _idle_expired(paths, idle_timeout):
                print(f"[{_now_utc()}] 会话空闲超过 {idle_timeout:.0f}s，自动关闭常驻登录", flush=True)
                break
            try:
                if ctx is None or page.is_closed():
                    page = _find_or_create_page(ctx)
                    load_game_page()
                else:
                    # 必须复用完整就绪检查：仅有 AQLib 对象不代表加载遮罩已消失/Socket 已连接；
                    # 旧逻辑会让停在“正在加载游戏 100%”的页面被判健康，后续所有脚本持续失败。
                    if not page.evaluate(api.READY_CHECK_JS):
                        raise RuntimeError("页面未就绪（仍在加载或 Socket 未连接）")
            except Exception as exc:
                if stop["flag"]:
                    break
                print(f"[{_now_utc()}] 页面检查失败，重建游戏页：{type(exc).__name__}: {exc}", flush=True)
                try:
                    if page is not None and not page.is_closed():
                        page.close()
                except Exception:
                    pass
                try:
                    if not ctx.pages:
                        ctx.new_page()
                    page = _find_or_create_page(ctx)
                    load_game_page()
                    _atomic_write_json(paths["sessionFile"], {
                        **base, "ok": True, "state": "ready", "readyAt": _now_utc(),
                        "ready": True, "check": True,
                    })
                except Exception as reload_exc:
                    raise RuntimeError(
                        f"游戏页重建失败：{type(reload_exc).__name__}: {reload_exc}"
                    ) from reload_exc
        return 0
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        print(f"[{_now_utc()}] 共享登录会话启动失败：{err}", flush=True)
        _atomic_write_json(paths["sessionFile"], {
            **base, "ok": False, "state": "error", "error": err,
        })
        return 1
    finally:
        try:
            if ctx is not None:
                ctx.close()
        except Exception:
            pass
        try:
            if pw is not None:
                pw.stop()
        except Exception:
            pass
        try:
            current = _read_session(paths)
            if current.get("pid") == os.getpid():
                os.remove(paths["sessionFile"])
        except OSError:
            pass
        try:
            fcntl.flock(life_fh.fileno(), fcntl.LOCK_UN)
        finally:
            life_fh.close()


def _process_cmdline(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return fh.read().replace(b"\x00", b" ").decode("utf-8", "replace")
    except OSError:
        return ""


def _orphan_browser_pids(profile_dir: str, port: int) -> list[int]:
    pids = []
    try:
        entries = os.listdir("/proc")
    except OSError:
        return pids
    for name in entries:
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == os.getpid():
            continue
        cmd = _process_cmdline(pid)
        if f"--remote-debugging-port={port}" in cmd and profile_dir in cmd:
            pids.append(pid)
    return pids


def stop_session(cdp: str | None = None, login_dir: str | None = None) -> dict:
    cdp_url = _normalize_cdp(cdp)
    port = cdp_port(cdp_url)
    paths = _paths(login_dir)
    state = _session_state(paths, cdp_url)
    stopped = []
    pid = state.get("pid")
    if state.get("pidAlive") and isinstance(pid, int) and pid != os.getpid():
        try:
            os.kill(pid, signal.SIGTERM)
            stopped.append(pid)
        except OSError:
            pass
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and _pid_alive(pid):
            time.sleep(0.2)
        if _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    for bpid in _orphan_browser_pids(paths["profileDir"], port):
        try:
            os.kill(bpid, signal.SIGTERM)
            stopped.append(bpid)
        except OSError:
            pass
    try:
        os.remove(paths["sessionFile"])
    except OSError:
        pass
    return {"ok": True, "stopped": stopped, "cdp": cdp_url}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="奥奇传说 H5 共享登录会话管理")
    ap.add_argument("op", choices=["ensure", "status", "stop", "serve"], help="操作")
    ap.add_argument("--cdp", default=os.environ.get("AOQI_CDP") or DEFAULT_CDP,
                    help=f"CDP 地址（默认环境变量 AOQI_CDP 或 {DEFAULT_CDP}）")
    ap.add_argument("--login-dir", default=os.environ.get("AOQI_LOGIN_DIR") or DEFAULT_LOGIN_DIR,
                    help="凭据与浏览器用户目录（默认仓库上级 .aoqi-login）")
    ap.add_argument("--chromium", default=None, help="Chromium 可执行文件（默认自动查找）")
    ap.add_argument("--timeout", type=float, default=120.0, help="页面就绪等待秒数（默认 120）")
    ap.add_argument("--settle-sec", type=float, default=11.0, help="首次就绪后的稳定等待秒数（默认 11）")
    ap.add_argument("--idle-timeout", type=float, default=120.0,
                    help="无账号脚本使用时自动关闭常驻登录的秒数（默认 120，0=禁用）")
    args = ap.parse_args(argv)

    if args.op == "serve":
        return serve(args.cdp, args.login_dir, args.chromium, args.timeout, args.settle_sec,
                     args.idle_timeout)
    if args.op == "stop":
        print(json.dumps(stop_session(args.cdp, args.login_dir), ensure_ascii=False))
        return 0
    if args.op == "status":
        data = _status(args.cdp, args.login_dir)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0 if data.get("ok") else 1
    try:
        data = ensure_session(args.cdp, args.login_dir, args.chromium, args.timeout, args.settle_sec)
    except SessionError as exc:
        print(f"共享登录会话不可用：{exc}", file=sys.stderr)
        return 1
    mode = "复用" if data.get("reused") else "已启动"
    print(f"{mode}共享登录会话：{data.get('cdp')}（状态 {data.get('state')}，profile={_paths(args.login_dir)['profileDir']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
