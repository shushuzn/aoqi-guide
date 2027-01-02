# -*- coding: utf-8 -*-
"""aoqi-guide 公共基础包。

当前沉淀跨脚本复用的基础能力：路径配置、原子 JSON 读写、写操作公共工具、
商店包装共享支持与纯业务规则层（`aoqi.domain`）。协议访问与流程编排继续留在
scripts/ 与 sim/，后续按纵向切片迁移，避免一次性重构引入回归。
"""
from .core.paths import (
    DEFAULT_CDP_URL,
    LoginPaths,
    default_data_dir,
    default_login_dir,
    normalize_cdp_url,
    parse_cdp_host_port,
    resolve_data_dir,
    resolve_login_paths,
)
from .core.state import StateError, atomic_write_json, atomic_write_text, read_json

__all__ = [
    "DEFAULT_CDP_URL",
    "LoginPaths",
    "StateError",
    "atomic_write_json",
    "atomic_write_text",
    "default_data_dir",
    "default_login_dir",
    "normalize_cdp_url",
    "parse_cdp_host_port",
    "read_json",
    "resolve_data_dir",
    "resolve_login_paths",
]


# 兼容旧平铺导入路径（懒加载，注册表与引用门禁见 aoqi/compat/__init__.py）。
def __getattr__(name: str):
    from .compat import resolve_legacy_module
    return resolve_legacy_module(name)
