# -*- coding: utf-8 -*-
"""aoqi 旧平铺导入路径兼容注册表。

仅保留仍有调用方使用的别名；未引用别名在架构收敛中删除，
新增旧别名必须同步通过 tests/test_architecture_guard.py 的引用检查。
"""
from __future__ import annotations


def resolve_legacy_module(name: str):
    """按旧平铺模块名懒加载对应子包模块；未知名称抛出 AttributeError。"""
    if name == "api_client":
        from ..core import api_client
        return api_client
    if name == "credentials":
        from ..core import credentials
        return credentials
    if name == "op_guard":
        from ..core import op_guard
        return op_guard
    if name == "owned_contracts":
        from ..core import owned_contracts
        return owned_contracts
    if name == "session":
        from ..core import session
        return session
    if name == "write_utils":
        from ..core import write_utils
        return write_utils
    if name == "xt_js":
        from ..core import xt_js
        return xt_js
    if name == "arena_cli":
        from ..cli import arena_cli
        return arena_cli
    if name == "mail_cli":
        from ..cli import mail_cli
        return mail_cli
    if name == "pet_basic_cli":
        from ..cli import pet_basic_cli
        return pet_basic_cli
    if name == "cultivate":
        from ..cultivation import cultivate
        return cultivate
    if name == "cultivation_policy":
        from ..cultivation import cultivation_policy
        return cultivation_policy
    if name == "cultivation_scan":
        from ..cultivation import cultivation_scan
        return cultivation_scan
    if name == "activity_config":
        from ..activity import activity_config
        return activity_config
    if name == "challenge":
        from ..challenges import challenge
        return challenge
    if name == "challenge_bridge":
        from ..challenges import challenge_bridge
        return challenge_bridge
    if name == "challenge_candidates":
        from ..challenges import challenge_candidates
        return challenge_candidates
    if name == "challenge_policy":
        from ..challenges import challenge_policy
        return challenge_policy
    if name == "challenge_strategies":
        from ..challenges import challenge_strategies
        return challenge_strategies
    if name == "newbietraining":
        from ..newbie import newbietraining
        return newbietraining
    if name == "newbietraining_fallback":
        from ..newbie import newbietraining_fallback
        return newbietraining_fallback
    if name == "shop_support":
        from ..shop import shop_support
        return shop_support
    if name == "pet_acquire":
        from ..pet import pet_acquire
        return pet_acquire
    if name == "pet_common":
        from ..pet import pet_common
        return pet_common
    if name == "pet_evo":
        from ..pet import pet_evo
        return pet_evo
    if name == "pet_matching":
        from ..pet import pet_matching
        return pet_matching
    if name == "pet_move":
        from ..pet import pet_move
        return pet_move
    if name == "pet_status":
        from ..pet import pet_status
        return pet_status
    if name == "claim_check":
        from ..exchange import claim_check
        return claim_check
    if name == "exchange_policy":
        from ..exchange import exchange_policy
        return exchange_policy
    if name == "preclaim":
        from ..exchange import preclaim
        return preclaim
    if name == "reback_exchange_apply":
        from ..exchange import reback_exchange_apply
        return reback_exchange_apply
    if name == "spirits_index":
        from ..lineup import spirits_index
        return spirits_index
    if name == "affix":
        from ..tools import affix
        return affix
    if name == "service_content":
        from ..tools import service_content
        return service_content
    if name == "local_confirm_gate":
        from ..events import local_confirm_gate
        return local_confirm_gate
    raise AttributeError(f"module 'aoqi' has no attribute {name!r}")
