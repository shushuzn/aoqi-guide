# -*- coding: utf-8 -*-
"""账号凭据、QQ H5 登录回调与共享会话 Cookie 换取公共模块。

从 scripts/aoqi-scan.py / scripts/aoqi-session.py 抽出的账号凭据与登录回调核心：
默认凭据位于仓库外 .aoqi-login/account.json；支持旧仓库内目录一次性复制迁移；
换取 h5_auth_sid 时对 429/5xx 与网络异常有限重试，4xx 明确提示重新扫码。
"""
from __future__ import annotations

import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import write_utils as WRITE_UTILS
from .paths import default_login_dir

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LEGACY_LOGIN_DIR = os.path.join(REPO, ".aoqi-login")
DEFAULT_LOGIN_DIR = str(default_login_dir(REPO))
H5_URL = "https://aoqi.100bt.com/h5/index.html?gId=7"
CB_URL = "https://account.100bt.com/qq/h5qqlogincallback.action"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
LOGIN_CALLBACK_ATTEMPTS = 3
LOGIN_CALLBACK_RETRY_DELAY = 0.5
LOGIN_CALLBACK_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_callback_url(url: str) -> dict | None:
    try:
        u = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(u.query)
        game_id = (q.get("gameId") or [""])[0]
        duoduo = (q.get("duoduoId") or [""])[0]
        uu = (q.get("uuId") or [""])[0]
        secret = (q.get("secretCode") or [""])[0]
        if "h5qqlogincallback.action" not in u.path or not (game_id and duoduo and uu and secret):
            return None
        return {"gameId": game_id, "duoduoId": duoduo, "uuId": uu, "secretCode": secret}
    except Exception:
        return None


def callback_url(acc: dict) -> str:
    params = {
        "gameId": acc["gameId"],
        "duoduoId": acc["duoduoId"],
        "uuId": acc["uuId"],
        "secretCode": acc["secretCode"],
        "refer": H5_URL,
    }
    return CB_URL + "?" + urllib.parse.urlencode(params)


def fetch_session_cookie(
    acc: dict,
    *,
    attempts: int = LOGIN_CALLBACK_ATTEMPTS,
    retry_delay: float = LOGIN_CALLBACK_RETRY_DELAY,
    sleep=time.sleep,
    opener_factory=None,
) -> str:
    """调用 QQ 登录回调换取新的 h5_auth_sid（URL 编码值）。

    对 HTTP 429/5xx 与网络异常做有限指数退避重试；仅明确的 4xx 拒绝提示
    重新扫码，重试耗尽时提示登录服务暂时不可用而不是判定凭据失效。
    """
    req = urllib.request.Request(callback_url(acc), headers={"User-Agent": UA})
    total = max(1, int(attempts))
    make_opener = opener_factory or (lambda: urllib.request.build_opener(NoRedirect))
    for attempt in range(1, total + 1):
        try:
            resp = make_opener().open(req, timeout=25)
            sc = resp.headers.get("Set-Cookie") or ""
        except urllib.error.HTTPError as e:
            sc = e.headers.get("Set-Cookie") or ""
            if e.code in (301, 302, 303, 307, 308) and "h5_auth_sid=" in sc:
                pass
            elif e.code in LOGIN_CALLBACK_RETRYABLE_HTTP:
                if attempt < total:
                    if retry_delay > 0:
                        sleep(retry_delay * (2 ** (attempt - 1)))
                    continue
                raise SystemExit(
                    f"登录回调暂时不可用（HTTP {e.code}，已尝试 {attempt} 次）："
                    "未能判定保存的账号凭据失效；可能为登录服务瞬时故障，"
                    "请稍后重试 --check-credential，不要立即重新扫码。"
                )
            else:
                raise SystemExit(f"登录回调失败（HTTP {e.code}）：保存的账号凭据可能已失效，需要重新扫码登录后执行 --bind-history。")
        except Exception as e:
            if attempt < total:
                if retry_delay > 0:
                    sleep(retry_delay * (2 ** (attempt - 1)))
                continue
            raise SystemExit(
                f"登录回调请求失败（已尝试 {attempt} 次，{type(e).__name__}: {e}）："
                "未能判定保存的账号凭据失效；请检查网络或稍后重试 --check-credential。"
            )
        m = re.search(r"h5_auth_sid=([^;]+)", sc)
        if not m:
            raise SystemExit("登录回调未返回 h5_auth_sid；保存的账号凭据可能已失效，需要重新扫码登录后执行 --bind-history。")
        return m.group(1)
    raise SystemExit("登录回调未取得会话：未知状态")


def migrate_legacy_login_if_needed(account_file: str, legacy_account: str, *,
                                   default_login_dir: str, login_dir: str) -> bool:
    """默认凭据目录在仓库外；默认路径缺失而旧仓库内凭据存在时复制迁移（保留旧文件）。"""
    if os.path.exists(account_file):
        return False
    if os.path.realpath(login_dir) != os.path.realpath(default_login_dir):
        return False
    if not os.path.exists(legacy_account):
        return False
    os.makedirs(login_dir, exist_ok=True)
    with open(legacy_account, encoding="utf-8") as fh:
        raw = fh.read()
    WRITE_UTILS.atomic_write_text(account_file, raw, mode=0o600)
    print(f"已将旧账号凭据从仓库内目录复制迁移到仓库外：{account_file}", file=sys.stderr)
    return True


def load_account_file(account_file: str, *, missing_hint: str | None = None) -> dict:
    if not os.path.exists(account_file):
        hint = missing_hint or f"缺少账号凭据：{account_file}；请先执行 python3 aoqi-scan.py --bind-history（或重新扫码登录）。"
        raise SystemExit(hint)
    try:
        acc = WRITE_UTILS.load_json_object(account_file, label="账号凭据")
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    for k in ("gameId", "duoduoId", "uuId", "secretCode"):
        if not acc.get(k):
            raise SystemExit(f"账号凭据字段缺失：{k}")
    return acc


def load_account_for_login_dir(login_dir: str | None = None) -> dict:
    base = str(login_dir or default_login_dir(REPO))
    account_file = os.path.join(base, "account.json")
    migrate_legacy_login_if_needed(
        account_file, os.path.join(LEGACY_LOGIN_DIR, "account.json"),
        default_login_dir=DEFAULT_LOGIN_DIR, login_dir=base,
    )
    return load_account_file(account_file)
