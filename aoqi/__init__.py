# -*- coding: utf-8 -*-
"""aoqi-guide 公共基础包。

当前沉淀跨脚本复用的基础能力：路径配置、原子 JSON 读写、写操作公共工具、
商店包装共享支持与纯业务规则层（`aoqi.domain`）。协议访问与流程编排继续留在
scripts/ 与 sim/，后续按纵向切片迁移，避免一次性重构引入回归。
"""
from .paths import (
    DEFAULT_CDP_URL,
    LoginPaths,
    default_data_dir,
    default_login_dir,
    normalize_cdp_url,
    parse_cdp_host_port,
    resolve_data_dir,
    resolve_login_paths,
)
from .state import StateError, atomic_write_json, atomic_write_text, read_json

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

# 兼容旧平铺导入路径。
def __getattr__(name: str):
    if name == "activity_cli":
        from .cli import activity_cli
        return activity_cli
    if name == "arena_cli":
        from .cli import arena_cli
        return arena_cli
    if name == "daily_cli":
        from .cli import daily_cli
        return daily_cli
    if name == "lingchuwen_cli":
        from .cli import lingchuwen_cli
        return lingchuwen_cli
    if name == "mail_cli":
        from .cli import mail_cli
        return mail_cli
    if name == "pet_basic_cli":
        from .cli import pet_basic_cli
        return pet_basic_cli
    if name == "seasonpves4_cli":
        from .cli import seasonpves4_cli
        return seasonpves4_cli
    if name == "cultivate_badge":
        from .cultivation import cultivate_badge
        return cultivate_badge
    if name == "cultivate_equipment":
        from .cultivation import cultivate_equipment
        return cultivate_equipment
    if name == "cultivate_level":
        from .cultivation import cultivate_level
        return cultivate_level
    if name == "cultivate_pareto":
        from .cultivation import cultivate_pareto
        return cultivate_pareto
    if name == "cultivate_pareto_auto":
        from .cultivation import cultivate_pareto_auto
        return cultivate_pareto_auto
    if name == "cultivate_pareto_auto_run":
        from .cultivation import cultivate_pareto_auto_run
        return cultivate_pareto_auto_run
    if name == "cultivate_proficient":
        from .cultivation import cultivate_proficient
        return cultivate_proficient
    if name == "cultivate_source":
        from .cultivation import cultivate_source
        return cultivate_source
    if name == "cultivate_stargod":
        from .cultivation import cultivate_stargod
        return cultivate_stargod
    if name == "cultivate_starwheel":
        from .cultivation import cultivate_starwheel
        return cultivate_starwheel
    if name == "cultivate_support":
        from .cultivation import cultivate_support
        return cultivate_support
    if name == "cultivate_talent":
        from .cultivation import cultivate_talent
        return cultivate_talent
    if name == "cultivate_unload":
        from .cultivation import cultivate_unload
        return cultivate_unload
    if name == "activity_config":
        from .activity import activity_config
        return activity_config
    if name == "activity_core":
        from .activity import activity_core
        return activity_core
    if name == "activity_data":
        from .activity import activity_data
        return activity_data
    if name == "activity_extended":
        from .activity import activity_extended
        return activity_extended
    if name == "activity_summary":
        from .activity import activity_summary
        return activity_summary
    if name == "activity_templates":
        from .activity import activity_templates
        return activity_templates
    if name == "activity_templates_part1":
        from .activity import activity_templates_part1
        return activity_templates_part1
    if name == "activity_templates_part2":
        from .activity import activity_templates_part2
        return activity_templates_part2
    if name == "activity_templates_part3":
        from .activity import activity_templates_part3
        return activity_templates_part3
    if name == "challenge_bridge":
        from .challenges import challenge_bridge
        return challenge_bridge
    if name == "challenge_candidates":
        from .challenges import challenge_candidates
        return challenge_candidates
    if name == "challenge_policy":
        from .challenges import challenge_policy
        return challenge_policy
    if name == "challenge_strategies":
        from .challenges import challenge_strategies
        return challenge_strategies
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
