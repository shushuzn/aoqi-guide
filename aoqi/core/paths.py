# -*- coding: utf-8 -*-
"""统一路径与运行配置解析。

优先级：显式参数 > 新环境变量 > 兼容旧环境变量 > 默认值。
默认值维持仓库外同级目录（../.aoqi-login 与 ../.aoqi-tmp），不改变现有脚本行为。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CDP_URL = "http://127.0.0.1:9333"


@dataclass(frozen=True)
class LoginPaths:
    """共享登录会话目录布局。"""

    login_dir: Path
    profile_dir: Path
    session_file: Path
    log_file: Path
    start_lock: Path
    life_lock: Path
    use_lock: Path
    activity_file: Path

    def as_dict(self) -> dict[str, str]:
        """返回 aoqi-session.py 既有接口使用的字符串字典。"""
        return {
            "loginDir": str(self.login_dir),
            "profileDir": str(self.profile_dir),
            "sessionFile": str(self.session_file),
            "logFile": str(self.log_file),
            "startLock": str(self.start_lock),
            "lifeLock": str(self.life_lock),
            "useLock": str(self.use_lock),
            "activityFile": str(self.activity_file),
        }


def _package_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _first_env(*names: str) -> str:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return ""


def default_login_dir(repo_root: str | os.PathLike[str] | None = None) -> Path:
    root = Path(repo_root).resolve() if repo_root else _package_repo_root()
    return root.parent / ".aoqi-login"


def default_data_dir(repo_root: str | os.PathLike[str] | None = None) -> Path:
    root = Path(repo_root).resolve() if repo_root else _package_repo_root()
    return root.parent / ".aoqi-tmp"


def resolve_login_paths(
    login_dir: str | os.PathLike[str] | None = None,
    repo_root: str | os.PathLike[str] | None = None,
) -> LoginPaths:
    explicit = str(login_dir).strip() if login_dir is not None else ""
    env_value = _first_env("AQ_LOGIN_DIR", "AOQI_LOGIN_DIR")
    raw = explicit or env_value
    base = Path(raw).expanduser().resolve() if raw else default_login_dir(repo_root)
    return LoginPaths(
        login_dir=base,
        profile_dir=base / "profile",
        session_file=base / "session.json",
        log_file=base / "session.log",
        start_lock=base / "session.start.lock",
        life_lock=base / "session.lock",
        use_lock=base / "session.use.lock",
        activity_file=base / "activity",
    )


def resolve_data_dir(
    data_dir: str | os.PathLike[str] | None = None,
    repo_root: str | os.PathLike[str] | None = None,
) -> Path:
    explicit = str(data_dir).strip() if data_dir is not None else ""
    env_value = _first_env("AQ_DATA_DIR", "AOQI_DATA_DIR")
    raw = explicit or env_value
    return Path(raw).expanduser().resolve() if raw else default_data_dir(repo_root)


def _port_from_env() -> str:
    return _first_env("AQ_CDP_PORT", "AOQI_CDP_PORT")


def normalize_cdp_url(cdp: str | None = None) -> str:
    """规范化 CDP 地址；支持 AOQI_CDP 与 AOQI_CDP_PORT/AQ_CDP_PORT。"""
    raw = str(cdp or _first_env("AOQI_CDP", "AQ_CDP") or "").strip().rstrip("/")
    if not raw:
        port_text = _port_from_env()
        if port_text:
            try:
                port = int(port_text)
            except ValueError as exc:
                raise ValueError(f"CDP 端口无效：{port_text}") from exc
            if not (1 <= port <= 65535):
                raise ValueError(f"CDP 端口无效：{port}")
            raw = f"http://127.0.0.1:{port}"
        else:
            raw = DEFAULT_CDP_URL
    if not raw.startswith(("http://", "https://")):
        raw = "http://" + raw
    return raw.rstrip("/")


def parse_cdp_host_port(cdp: str | None = None) -> tuple[str, int]:
    value = normalize_cdp_url(cdp)
    host_port = value.split("://", 1)[-1].split("/", 1)[0]
    if host_port.startswith("["):
        host, _, rest = host_port[1:].partition("]")
        port_text = rest.lstrip(":")
    else:
        host, _, port_text = host_port.rpartition(":")
    try:
        port = int(port_text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"CDP 地址缺少端口：{value}") from exc
    if not (1 <= port <= 65535):
        raise ValueError(f"CDP 端口无效：{port}")
    return host, port
