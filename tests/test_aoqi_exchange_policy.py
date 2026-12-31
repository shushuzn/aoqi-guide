#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号级禁换策略（scripts/aoqi-exchange-policy.py）离线测试。"""
from __future__ import annotations

import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD_PATH = os.path.join(ROOT, "scripts", "aoqi-exchange-policy.py")


def load_policy():
    spec = importlib.util.spec_from_file_location("aoqi_exchange_policy_test", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rule_set_covers_global_ban_list():
    mod = load_policy()
    assert set(mod.FORBIDDEN_NAMES) == {
        "金币", "皮肤碎片", "神觉水晶", "聚星精华", "经验元魂", "微灵星元", "拓星精华",
    }
    for name in mod.FORBIDDEN_NAMES:
        assert mod.forbidden_reason(f"{name}*10") and f"禁止兑换{name}" in mod.forbidden_reason(f"{name}*10")
    print("  ok  全局禁换清单覆盖 7 类奖励")


def test_name_and_material_key_matching():
    mod = load_policy()
    cases = [
        ("金币*5000", "Material,8:1:5000,1792", "", "金币"),
        ("皮肤碎片*1", "BatchMaterial,4:3063:1,1792", "BatchMaterial", "皮肤碎片"),
        ("神觉水晶*40", "BatchMaterial,4:3092:40,45919", "BatchMaterial", "神觉水晶"),
        ("聚星精华*30", "BatchMaterial,4:2078:30,1792", "BatchMaterial", "聚星精华"),
        ("经验元魂*50", "BatchMaterial,4:1384:50,1792", "BatchMaterial", "经验元魂"),
        ("微灵星元*5000", "Material,138:90:5000,45226", "Material", "微灵星元"),
        ("拓星精华*20", "BatchMaterial,4:3194:20,1792", "BatchMaterial", "拓星精华"),
        # 名称不同但材料 key 命中时仍应拦截
        ("测试金币礼包", "BatchMaterial,8:1:10,1792", "BatchMaterial", "金币"),
    ]
    for name, simple_params, kind, reward in cases:
        reason = mod.forbidden_reason(name, kind=kind or "BatchMaterial", simple_params=simple_params)
        assert reason and f"禁止兑换{reward}" in reason, (name, reason)
    print("  ok  名称与材料 key 双通道匹配")


def test_similar_names_and_non_forbidden_keys_not_blocked():
    mod = load_policy()
    non_banned = [
        ("金豆*5000", "BatchMaterial,8:33:5000,1792", "BatchMaterial"),
        ("神觉源灵*500", "BatchMaterial,4:3091:500:1792", "BatchMaterial"),
        ("聚星结晶*30", "BatchMaterial,4:2077:30,1792", "BatchMaterial"),
        ("聚星石*40", "Material,4:2076:40,45226", "Material"),
        ("经验*1000000", "Material,140:1:1000000,45226", "Material"),
        ("20万经验果*1", "BatchMaterial,4:177:1,1792", "BatchMaterial"),
        ("光刃圣翼", "BatchMaterial,1:2709:1,1792", "BatchMaterial"),
    ]
    for name, simple_params, kind in non_banned:
        assert mod.forbidden_reason(name, kind=kind, simple_params=simple_params) is None, name
    print("  ok  近似名称（金豆/神觉源灵/聚星结晶/聚星石/经验）不误伤")


def test_choice_material_option_policy_and_strengthen_fallback():
    mod = load_policy()
    # Choice 含禁换材料选项：整项阻断（月福利 皮肤/皮肤碎片多选1）
    reason = mod.forbidden_reason(
        "皮肤/皮肤碎片多选1",
        kind="Choice",
        simple_params="Choice,|PetSkinBuy,3002|PetSkinBuy,2956|Material,4:3063:20,1792",
    )
    assert reason and "禁止兑换皮肤碎片" in reason
    # 强化类商品的 Choice simpleParams 可能带可选材料兜底，不得因此误伤强化商品
    assert mod.forbidden_reason(
        "指定精灵单个元魂满级",
        kind="Strengthen",
        simple_params="Choice,|CommonEnhancePrize,-1,1792,43,6471#6482|Material,4:1384:50,45919",
    ) is None
    assert mod.forbidden_reason(
        "指定精灵装备1颗红星",
        kind="Strengthen",
        simple_params="Choice,|CommonEnhancePrize,-1,1792,34,6471#6482|Material,138:90:20000,45919",
    ) is None
    # 直接材料授予仍按 key 拦截
    assert mod.forbidden_reason(
        "测试礼包",
        kind="BatchMaterial",
        simple_params="BatchMaterial,4:1384:50,1792",
    )
    print("  ok  Choice 禁换材料整项阻断且不误伤强化商品兜底选项")


def test_annotate_item_sets_and_clears_reason():
    mod = load_policy()
    item = {"name": "金币*50000", "kind": "BatchMaterial", "simpleParams": "BatchMaterial,8:1:50000,1792"}
    assert mod.annotate_item(item) and "禁止兑换金币" in item["forbiddenReason"]
    ok_item = {"name": "随机红星*1", "kind": "BatchMaterial", "simpleParams": "BatchMaterial,120:200069:1,1792"}
    assert mod.annotate_item(ok_item) is None and "forbiddenReason" not in ok_item
    stale = {"name": "金豆*5000", "kind": "BatchMaterial",
             "simpleParams": "BatchMaterial,8:33:5000,1792", "forbiddenReason": "旧规则"}
    assert mod.annotate_item(stale) is None and "forbiddenReason" not in stale
    print("  ok  annotate_item 写入与清除 forbiddenReason")


def main():
    test_rule_set_covers_global_ban_list()
    test_name_and_material_key_matching()
    test_similar_names_and_non_forbidden_keys_not_blocked()
    test_choice_material_option_policy_and_strengthen_fallback()
    test_annotate_item_sets_and_clears_reason()
    print("aoqi-exchange-policy tests passed")


if __name__ == "__main__":
    main()
