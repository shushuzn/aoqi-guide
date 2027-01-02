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
    if name == "contract":
        from ..core import contract
        return contract
    if name == "credentials":
        from ..core import credentials
        return credentials
    if name == "op_guard":
        from ..core import op_guard
        return op_guard
    if name == "owned_contracts":
        from ..core import owned_contracts
        return owned_contracts
    if name == "parsing":
        from ..core import parsing
        return parsing
    if name == "relation":
        from ..core import relation
        return relation
    if name == "session":
        from ..core import session
        return session
    if name == "write_utils":
        from ..core import write_utils
        return write_utils
    if name == "xt_js":
        from ..core import xt_js
        return xt_js
    if name == "activity_cli":
        from ..cli import activity_cli
        return activity_cli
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
    if name == "cultivate_badge":
        from ..cultivation import cultivate_badge
        return cultivate_badge
    if name == "cultivate_equipment":
        from ..cultivation import cultivate_equipment
        return cultivate_equipment
    if name == "cultivate_level":
        from ..cultivation import cultivate_level
        return cultivate_level
    if name == "cultivate_pareto":
        from ..cultivation import cultivate_pareto
        return cultivate_pareto
    if name == "cultivate_pareto_auto":
        from ..cultivation import cultivate_pareto_auto
        return cultivate_pareto_auto
    if name == "cultivate_proficient":
        from ..cultivation import cultivate_proficient
        return cultivate_proficient
    if name == "cultivate_source":
        from ..cultivation import cultivate_source
        return cultivate_source
    if name == "cultivate_stargod":
        from ..cultivation import cultivate_stargod
        return cultivate_stargod
    if name == "cultivate_starwheel":
        from ..cultivation import cultivate_starwheel
        return cultivate_starwheel
    if name == "cultivate_support":
        from ..cultivation import cultivate_support
        return cultivate_support
    if name == "cultivate_talent":
        from ..cultivation import cultivate_talent
        return cultivate_talent
    if name == "cultivate_unload":
        from ..cultivation import cultivate_unload
        return cultivate_unload
    if name == "cultivation_policy":
        from ..cultivation import cultivation_policy
        return cultivation_policy
    if name == "cultivation_scan":
        from ..cultivation import cultivation_scan
        return cultivation_scan
    if name == "activity_config":
        from ..activity import activity_config
        return activity_config
    if name == "activity_core":
        from ..activity import activity_core
        return activity_core
    if name == "activity_data":
        from ..activity import activity_data
        return activity_data
    if name == "activity_templates":
        from ..activity import activity_templates
        return activity_templates
    if name == "diamond_task":
        from ..activity import diamond_task
        return diamond_task
    if name == "eternalbattlefield":
        from ..activity import eternalbattlefield
        return eternalbattlefield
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
    if name == "lingchuwen":
        from ..newbie import lingchuwen
        return lingchuwen
    if name == "newbietraining":
        from ..newbie import newbietraining
        return newbietraining
    if name == "newbietraining_auto":
        from ..newbie import newbietraining_auto
        return newbietraining_auto
    if name == "newbietraining_battle_infer":
        from ..newbie import newbietraining_battle_infer
        return newbietraining_battle_infer
    if name == "newbietraining_config":
        from ..newbie import newbietraining_config
        return newbietraining_config
    if name == "newbietraining_direct_failure":
        from ..newbie import newbietraining_direct_failure
        return newbietraining_direct_failure
    if name == "newbietraining_errors":
        from ..newbie import newbietraining_errors
        return newbietraining_errors
    if name == "newbietraining_fallback":
        from ..newbie import newbietraining_fallback
        return newbietraining_fallback
    if name == "newbietraining_formation":
        from ..newbie import newbietraining_formation
        return newbietraining_formation
    if name == "newbietraining_js":
        from ..newbie import newbietraining_js
        return newbietraining_js
    if name == "newbietraining_lineup":
        from ..newbie import newbietraining_lineup
        return newbietraining_lineup
    if name == "newbietraining_loop":
        from ..newbie import newbietraining_loop
        return newbietraining_loop
    if name == "newbietraining_loop_runner":
        from ..newbie import newbietraining_loop_runner
        return newbietraining_loop_runner
    if name == "eternalbattlefield_shop":
        from ..shop import eternalbattlefield_shop
        return eternalbattlefield_shop
    if name == "eternalbattlefield_shop_templates":
        from ..shop import eternalbattlefield_shop_templates
        return eternalbattlefield_shop_templates
    if name == "exchangecenter_shop":
        from ..shop import exchangecenter_shop
        return exchangecenter_shop
    if name == "league_shop":
        from ..shop import league_shop
        return league_shop
    if name == "league_shop_templates":
        from ..shop import league_shop_templates
        return league_shop_templates
    if name == "qualifying_shop":
        from ..shop import qualifying_shop
        return qualifying_shop
    if name == "s4_shop":
        from ..shop import s4_shop
        return s4_shop
    if name == "shop_support":
        from ..shop import shop_support
        return shop_support
    if name == "pet_acquire":
        from ..pet import pet_acquire
        return pet_acquire
    if name == "pet_basic":
        from ..pet import pet_basic
        return pet_basic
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
    if name == "petskin":
        from ..pet import petskin
        return petskin
    if name == "stargod_exchange":
        from ..stargod import stargod_exchange
        return stargod_exchange
    if name == "honor_medal":
        from ..events import honor_medal
        return honor_medal
    if name == "lingchu_challenge":
        from ..events import lingchu_challenge
        return lingchu_challenge
    if name == "longtingxunli":
        from ..events import longtingxunli
        return longtingxunli
    if name == "monthly_welfare":
        from ..events import monthly_welfare
        return monthly_welfare
    if name == "monthly_welfare_templates":
        from ..events import monthly_welfare_templates
        return monthly_welfare_templates
    if name == "qualifying":
        from ..events import qualifying
        return qualifying
    if name == "seasonpves4":
        from ..events import seasonpves4
        return seasonpves4
    if name == "urc":
        from ..events import urc
        return urc
    if name == "vipdiamond_events":
        from ..events import vipdiamond_events
        return vipdiamond_events
    if name == "vipgift":
        from ..events import vipgift
        return vipgift
    if name == "claim_apply_core":
        from ..exchange import claim_apply_core
        return claim_apply_core
    if name == "claim_apply_templates":
        from ..exchange import claim_apply_templates
        return claim_apply_templates
    if name == "claim_check":
        from ..exchange import claim_check
        return claim_check
    if name == "daily_core":
        from ..exchange import daily_core
        return daily_core
    if name == "exchange_policy":
        from ..exchange import exchange_policy
        return exchange_policy
    if name == "preclaim":
        from ..exchange import preclaim
        return preclaim
    if name == "reback_exchange":
        from ..exchange import reback_exchange
        return reback_exchange
    if name == "reback_exchange_apply":
        from ..exchange import reback_exchange_apply
        return reback_exchange_apply
    if name == "reback_exchange_templates":
        from ..exchange import reback_exchange_templates
        return reback_exchange_templates
    if name == "arena":
        from ..lineup import arena
        return arena
    if name == "formation":
        from ..lineup import formation
        return formation
    if name == "lineup_audit":
        from ..lineup import lineup_audit
        return lineup_audit
    if name == "multiform":
        from ..lineup import multiform
        return multiform
    if name == "spirits_archive":
        from ..lineup import spirits_archive
        return spirits_archive
    if name == "spirits_index":
        from ..lineup import spirits_index
        return spirits_index
    if name == "affix":
        from ..tools import affix
        return affix
    if name == "gui":
        from ..tools import gui
        return gui
    if name == "mail":
        from ..tools import mail
        return mail
    if name == "next_step":
        from ..tools import next_step
        return next_step
    if name == "service_content":
        from ..tools import service_content
        return service_content
    if name == "sim_profile":
        from ..tools import sim_profile
        return sim_profile
    if name == "ss4_tree":
        from ..tools import ss4_tree
        return ss4_tree
    if name == "local_confirm_gate":
        from ..events import local_confirm_gate
        return local_confirm_gate
    raise AttributeError(f"module 'aoqi' has no attribute {name!r}")
