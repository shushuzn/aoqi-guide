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
        "金币", "金豆", "皮肤碎片", "高级皮肤碎片", "神觉水晶", "神觉源灵", "聚星石", "聚星结晶", "聚星精华", "源兽碎片", "炫彩喇叭", "经验元魂", "元魂觉醒碎片", "经验果", "潜能果", "微灵星元", "拓星精华", "永恒战勋", "亲密度道具",
    }
    for name in mod.FORBIDDEN_NAMES:
        assert mod.forbidden_reason(f"{name}*10") and f"禁止兑换{name}" in mod.forbidden_reason(f"{name}*10")
    print("  ok  全局禁换清单覆盖 19 类奖励")


def test_name_and_material_key_matching():
    mod = load_policy()
    cases = [
        ("金币*5000", "Material,8:1:5000,1792", "", "金币"),
        ("金豆*5000", "BatchMaterial,8:33:5000,1792", "BatchMaterial", "金豆"),
        ("皮肤碎片*1", "BatchMaterial,4:3063:1,1792", "BatchMaterial", "皮肤碎片"),
        ("高级皮肤碎片*5", "BatchMaterial,4:3262:5,1792", "BatchMaterial", "高级皮肤碎片"),
        ("神觉水晶*40", "BatchMaterial,4:3092:40,45919", "BatchMaterial", "神觉水晶"),
        ("神觉源灵*200", "BatchMaterial,4:3091:200,1792", "BatchMaterial", "神觉源灵"),
        ("聚星石*10", "BatchMaterial,4:2076:10,1792", "BatchMaterial", "聚星石"),
        ("聚星结晶*30", "BatchMaterial,4:2077:30,1792", "BatchMaterial", "聚星结晶"),
        ("聚星精华*30", "BatchMaterial,4:2078:30,1792", "BatchMaterial", "聚星精华"),
        ("源兽碎片*10", "BatchMaterial,4:1359:10,1792", "BatchMaterial", "源兽碎片"),
        ("炫彩喇叭*1", "BatchMaterial,4:718:1,1792", "BatchMaterial", "炫彩喇叭"),
        ("经验元魂*50", "BatchMaterial,4:1384:50,1792", "BatchMaterial", "经验元魂"),
        ("元魂觉醒碎片*10", "BatchMaterial,4:1389:10,1792", "BatchMaterial", "元魂觉醒碎片"),
        ("20万经验果*1", "BatchMaterial,4:177:1,1792", "BatchMaterial", "经验果"),
        ("100万经验果*1", "BatchMaterial,4:731:1,1792", "BatchMaterial", "经验果"),
        ("潜能果*50", "BatchMaterial,4:1098:50,1792", "BatchMaterial", "潜能果"),
        ("微灵星元*5000", "Material,138:90:5000,45226", "Material", "微灵星元"),
        ("拓星精华*20", "BatchMaterial,4:3194:20,1792", "BatchMaterial", "拓星精华"),
        ("永恒战勋*40", "BatchMaterial,4:3237:40,1792", "BatchMaterial", "永恒战勋"),
        ("永恒誓言*1", "Material,19:4:1,1792", "Material", "亲密度道具"),
        ("心之花语*1", "BatchMaterial,19:3:1,1792", "BatchMaterial", "亲密度道具"),
        ("谢谢你鲜花*1", "BatchMaterial,19:7:1,1792", "BatchMaterial", "亲密度道具"),
        ("倾世玫瑰*1", "BatchMaterial,19:21:1,1792", "BatchMaterial", "亲密度道具"),
        ("绝世流星*1", "BatchMaterial,19:22:1,1792", "BatchMaterial", "亲密度道具"),
        ("蓝羽鲜花*2", "BatchMaterial,19:43:2,1792", "BatchMaterial", "亲密度道具"),
        # 名称不同但材料 key 命中时仍应拦截；19: 前缀覆盖尚未枚举的新鲜花道具
        ("测试金币礼包", "BatchMaterial,8:1:10,1792", "BatchMaterial", "金币"),
        ("未知道具", "BatchMaterial,19:999:1,1792", "BatchMaterial", "亲密度道具"),
    ]
    for name, simple_params, kind, reward in cases:
        reason = mod.forbidden_reason(name, kind=kind or "BatchMaterial", simple_params=simple_params)
        assert reason and f"禁止兑换{reward}" in reason, (name, reason)
    print("  ok  名称与材料 key 双通道匹配")


def test_similar_names_and_non_forbidden_keys_not_blocked():
    mod = load_policy()
    non_banned = [
        ("圣冕碎片*25", "BatchMaterial,4:3254:25,1792", "BatchMaterial"),
        ("神裁徽记*1", "BatchMaterial,4:3132:1,1792", "BatchMaterial"),
        ("经验*1000000", "Material,140:1:1000000,45226", "Material"),
        ("光刃圣翼", "BatchMaterial,1:2709:1,1792", "BatchMaterial"),
    ]
    for name, simple_params, kind in non_banned:
        assert mod.forbidden_reason(name, kind=kind, simple_params=simple_params) is None, name
    print("  ok  近似名称（圣冕碎片/神裁徽记/经验）不误伤")


def test_choice_material_option_policy_and_strengthen_fallback():
    mod = load_policy()
    # 混合 Choice：皮肤允许，仅皮肤碎片选项带 forbiddenReason，不整项阻断
    item = {
        "name": "皮肤/皮肤碎片多选1", "kind": "Choice",
        "simpleParams": "Choice,|PetSkinBuy,3002|PetSkinBuy,2956|Material,4:3063:20,1792",
        "options": [
            {"index": 0, "kind": "PetSkinBuy", "ident": "petskinbuy:3002", "label": "皮肤3002"},
            {"index": 1, "kind": "PetSkinBuy", "ident": "petskinbuy:2956", "label": "皮肤2956"},
            {"index": 2, "kind": "Material", "ident": "4:3063", "type": 4, "id": 3063, "label": "材料4:3063"},
        ],
    }
    assert mod.forbidden_reason(
        item["name"], kind="Choice", simple_params=item["simpleParams"], options=item["options"],
    ) is None
    assert mod.annotate_item(item) is None
    assert "forbiddenReason" not in item
    assert "forbiddenReason" not in item["options"][0]
    assert "forbiddenReason" not in item["options"][1]
    assert "禁止兑换皮肤碎片" in item["options"][2]["forbiddenReason"]
    # 只有全部选项都禁换时，Choice 商品级才整项阻断
    only_shard = {
        "name": "皮肤碎片任选", "kind": "Choice",
        "simpleParams": "Choice,|Material,4:3063:20,1792",
        "options": [{"index": 0, "kind": "Material", "ident": "4:3063", "label": "皮肤碎片"}],
    }
    assert mod.annotate_item(only_shard) and "禁止兑换皮肤碎片" in only_shard["forbiddenReason"]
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
    # Choice 中的亲密度道具只禁换对应选项
    flower_item = {
        "name": "皮肤/鲜花多选1", "kind": "Choice",
        "simpleParams": "Choice,|PetSkinBuy,3002|Material,19:4:1,1792",
        "options": [
            {"index": 0, "kind": "PetSkinBuy", "ident": "petskinbuy:3002", "label": "皮肤3002"},
            {"index": 1, "kind": "Material", "ident": "19:4", "label": "永恒誓言*1"},
        ],
    }
    assert mod.annotate_item(flower_item) is None
    assert "forbiddenReason" not in flower_item["options"][0]
    assert "禁止兑换亲密度道具" in flower_item["options"][1]["forbiddenReason"]
    print("  ok  Choice 仅禁换选项级阻断并保留皮肤选项，且不误伤强化商品兜底选项")


def test_annotate_item_sets_and_clears_reason():
    mod = load_policy()
    item = {"name": "金币*50000", "kind": "BatchMaterial", "simpleParams": "BatchMaterial,8:1:50000,1792"}
    assert mod.annotate_item(item) and "禁止兑换金币" in item["forbiddenReason"]
    ok_item = {"name": "随机红星*1", "kind": "BatchMaterial", "simpleParams": "BatchMaterial,120:200069:1,1792"}
    assert mod.annotate_item(ok_item) is None and "forbiddenReason" not in ok_item
    fruit = {"name": "100万经验果*1", "kind": "BatchMaterial", "simpleParams": "BatchMaterial,4:731:1,1792"}
    assert mod.annotate_item(fruit) and "禁止兑换经验果" in fruit["forbiddenReason"]
    stale = {"name": "神裁徽记*1", "kind": "BatchMaterial",
             "simpleParams": "BatchMaterial,4:3132:1,1792", "forbiddenReason": "旧规则"}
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
