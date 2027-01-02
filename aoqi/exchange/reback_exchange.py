# -*- coding: utf-8 -*-
"""回归兑换商店静态配置、拥有精灵读取与可获取性标注（只读规则层）。

从 ``scripts/aoqi-activity.py`` 迁出：供活动预览、官方配置核对与只读规划脚本静态复用，
避免规划/配置脚本为了读取静态表与标注函数而动态加载整套活动脚本。
"""
from __future__ import annotations

import os

from aoqi.core import write_utils as WRITE_UTILS

from . import exchange_policy as EXCHANGE_POLICY

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 回归豪礼 TAB4 兑换商店（1008_20260313_es_2，商店 id=11，lv=4）中的精灵商品。
# 兑换消耗「回归精灵币」，不是免费固定领取；预览只列出当前货币足够且未兑换的精灵，
# 不自动兑换、不替用户选择任选精灵。
REBACK_EXCHANGE_SHOP_ID = 11
REBACK_DAIBI_NAMES = {1: "回归养成币", 2: "回归精灵币"}
REBACK_EXCHANGE_TAB_NAMES = {2: "奇迹阵", 3: "昆仑阵", 4: "伏妖阵", 5: "女帝阵", 6: "法纳斯阵", 7: "SSS精灵"}
REBACK_EXCHANGE_PETS_LV4 = [
    {"index": 156, "tabId": 2, "name": "[灵初]奇迹光衍·诺亚", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 157, "tabId": 2, "name": "[灵初]奇迹黯影·修尔", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 158, "tabId": 2, "name": "[灵初]奇迹炽煌·龙炎", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 159, "tabId": 2, "name": "[灵初]奇迹星枢·帝释天", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 160, "tabId": 2, "name": "[灵初]奇迹繁森·阿瑞斯", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 161, "tabId": 2, "name": "[灵初]奇迹誓愿·蜜蕊可", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 162, "tabId": 7, "name": "SSS精灵任选", "daibiId": 2, "cost": 900, "limit": 1, "choice": True},
    {"index": 164, "tabId": 3, "name": "[灵初]封魔安魂·黛安娜", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 165, "tabId": 3, "name": "[灵初]幻彩画境·缪斯", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 166, "tabId": 3, "name": "[灵初]壮志承运·青云", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 167, "tabId": 3, "name": "[灵初]森域灵汐·卡雅", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 168, "tabId": 3, "name": "[灵初]薄暮夙夜·末炎", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 169, "tabId": 3, "name": "[灵初]迷心咏叹·香颂", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 170, "tabId": 3, "name": "[灵初]星冕圣王·帝释天", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 172, "tabId": 4, "name": "[灵初]业炎虚无·伏妖", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 173, "tabId": 4, "name": "[灵初]业火虚无·伏妖", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 174, "tabId": 4, "name": "[灵初]燎狮王者·龙炎", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 175, "tabId": 4, "name": "[灵初]赤妖劫火·御神", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 176, "tabId": 4, "name": "[灵初]炽心莲座·末炎", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 177, "tabId": 4, "name": "[灵初]御命神冕·梵天", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 178, "tabId": 4, "name": "[灵初]黯轨巡弋·帝释天", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 179, "tabId": 4, "name": "[灵初]谋定千算·诸葛亮", "daibiId": 2, "cost": 200, "limit": 1, "choice": False},
    {"index": 180, "tabId": 5, "name": "[灵初]神预天命·女帝", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 181, "tabId": 5, "name": "[灵初]神寓天命·女帝", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 182, "tabId": 5, "name": "[灵初]鸣戾惊雷·噩礼丝", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 183, "tabId": 5, "name": "[灵初]御命神冕·梵天", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 184, "tabId": 5, "name": "[灵初]薄暮夙夜·末炎", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 185, "tabId": 5, "name": "[灵初]玄秘洞微·玄皇", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 186, "tabId": 5, "name": "[灵初]终答学神·帝一鸣", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 187, "tabId": 5, "name": "[灵初]继承嫡光·以世", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 188, "tabId": 6, "name": "[灵初]泯灭无生·法纳斯", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 189, "tabId": 6, "name": "[灵初]陨灭无生·法纳斯", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 190, "tabId": 6, "name": "[灵初]夜影狼主·修尔", "daibiId": 2, "cost": 420, "limit": 1, "choice": False},
    {"index": 191, "tabId": 6, "name": "[灵初]弑灭魔神·修尔", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 192, "tabId": 6, "name": "[灵初]魔噬血战·冥皇", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 193, "tabId": 6, "name": "[灵初]寂夜御影·月影王", "daibiId": 2, "cost": 300, "limit": 1, "choice": False},
    {"index": 194, "tabId": 6, "name": "[灵初]拾光闲庭·伊丽莎白", "daibiId": 2, "cost": 200, "limit": 1, "choice": False},
    {"index": 195, "tabId": 6, "name": "[灵初]大漠沙海·洛萨", "daibiId": 2, "cost": 200, "limit": 1, "choice": False},
]


# 回归豪礼 TAB4 兑换商店（lv=4 档，商店 id=11）中的非精灵商品（官方 r2026tab4dailytask 静态配置）。
# 147-155 消耗「回归养成币」(daibiId=1)，163 消耗「回归精灵币」(daibiId=2)；
# CommonEnhancePrize 需指定背包内候选精灵实例，BatchMaterial 直接购买。
REBACK_EXCHANGE_GOODS_LV4 = [
    {"index": 147, "tabId": 1, "name": "指定精灵满级", "kind": "CommonEnhancePrize", "comboType": "11", "daibiId": 1, "cost": 45, "limit": 12, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6515, 6521, 6553, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639,
        6643, 6645, 6658, 6686, 6694, 6699, 6711, 6718, 6777, 6782, 6789, 6790, 6799, 6802, 6809, 6821, 6833, 6840, 6847, 6853,
        6855, 6861, 6862, 6874, 6890, 6898, 6909, 6913, 6916, 6917, 6919, 6924, 6933, 6940, 6964, 6974, 6995, 6996, 7001, 7006,
        7011, 7012, 7028, 7042, 7056, 7061, 7067, 7090, 7094, 7111, 7115, 7123, 7131, 7136, 7148, 7150, 7152, 7155, 7156, 7185,
        7210, 7217, 7225, 7228, 7253, 7257, 7266, 7268, 7269, 7271, 7272,
    ]},
    {"index": 148, "tabId": 1, "name": "指定精灵源兽满星级", "kind": "CommonEnhancePrize", "comboType": "91", "daibiId": 1, "cost": 140, "limit": 12, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6515, 6521, 6553, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639,
        6643, 6645, 6658, 6686, 6694, 6699, 6711, 6718, 6777, 6782, 6789, 6790, 6799, 6802, 6809, 6821, 6833, 6840, 6847, 6853,
        6855, 6861, 6862, 6874, 6890, 6898, 6909, 6913, 6916, 6917, 6919, 6924, 6933, 6940, 6964, 6974, 6995, 6996, 7001, 7006,
        7011, 7012, 7028, 7042, 7056, 7061, 7067, 7090, 7094, 7111, 7115, 7123, 7131, 7136, 7148, 7150, 7152, 7155, 7156, 7185,
        7210, 7217, 7225, 7228, 7253, 7257, 7266, 7268, 7269, 7271, 7272,
    ]},
    {"index": 149, "tabId": 1, "name": "指定精灵满金星+万变金星", "kind": "CommonEnhancePrize", "comboType": "31", "daibiId": 1, "cost": 180, "limit": 12, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6515, 6521, 6553, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639,
        6643, 6645, 6658, 6686, 6694, 6699, 6711, 6718, 6777, 6782, 6789, 6790, 6799, 6802, 6809, 6821, 6833, 6840, 6847, 6853,
        6855, 6861, 6862, 6874, 6890, 6898, 6909, 6913, 6916, 6917, 6919, 6924, 6933, 6940, 6964, 6974, 6995, 6996, 7001, 7006,
        7011, 7012, 7028, 7042, 7056, 7061, 7067, 7090, 7094, 7111, 7115, 7123, 7131, 7136, 7148, 7150, 7152, 7155, 7156, 7185,
        7210, 7217, 7225, 7228, 7253, 7257, 7266, 7268, 7269, 7271, 7272,
    ]},
    {"index": 150, "tabId": 1, "name": "指定精灵元魂满级", "kind": "CommonEnhancePrize", "comboType": "41", "daibiId": 1, "cost": 150, "limit": 12, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6515, 6521, 6553, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639,
        6643, 6645, 6658, 6686, 6694, 6699, 6711, 6718, 6777, 6782, 6789, 6790, 6799, 6802, 6809, 6821, 6833, 6840, 6847, 6853,
        6855, 6861, 6862, 6874, 6890, 6898, 6909, 6913, 6916, 6917, 6919, 6924, 6933, 6940, 6964, 6974, 6995, 6996, 7001, 7006,
        7011, 7012, 7028, 7042, 7056, 7061, 7067, 7090, 7094, 7111, 7115, 7123, 7131, 7136, 7148, 7150, 7152, 7155, 7156, 7185,
        7210, 7217, 7225, 7228, 7253, 7257, 7266, 7268, 7269, 7271, 7272,
    ]},
    {"index": 151, "tabId": 1, "name": "指定精灵源兽升1阶", "kind": "CommonEnhancePrize", "comboType": "92", "daibiId": 1, "cost": 100, "limit": 18, "candidates": [
        6471, 6486, 6491, 6496, 6501, 6506, 6510, 6567, 6575, 6603, 6621, 6623, 6631, 6639, 6658, 6699, 6782, 6790, 6802, 6809,
        6821, 6833, 6853, 6861, 6874, 6890, 6898, 6909, 6913, 6916, 6919, 6924, 6933, 6964, 6974, 6996, 7001, 7006, 7011, 7012,
        7028, 7042, 7067, 7090, 7111, 7115, 7123, 7131, 7136, 7148, 7152, 7156, 7185, 7210, 7217, 7266, 7268, 7269, 7271, 7272,
        7346, 7434, 7395, 7410, 7447, 7471, 7516, 7517, 7523, 7537, 7549, 7552, 7560, 7602, 7616, 7618, 7664, 7683, 7688, 7692,
        7704, 7712, 7740, 7748, 7758,
    ]},
    {"index": 152, "tabId": 1, "name": "指定精灵装备1颗红星", "kind": "CommonEnhancePrize", "comboType": "34", "daibiId": 1, "cost": 180, "limit": 7, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639, 6643, 6658, 6699,
        6718, 6777, 6782, 6790, 6802, 6809, 6821, 6833, 6853, 6855, 6861, 6874, 6890, 6898, 6909, 6913, 6916, 6919, 6924, 6933,
        6964, 6974, 6996, 7001, 7006, 7011, 7012, 7067, 7090, 7111, 7115, 7123, 7131, 7136, 7152, 7156, 7185, 7210, 7217, 7266,
        7268, 7269, 7271, 7272, 7346, 7434, 7395, 7410, 7516, 7523, 7537, 7549, 7602, 7618, 7664, 7683, 7688, 7704, 7712, 7740,
        7748, 7758,
    ]},
    {"index": 153, "tabId": 1, "name": "指定精灵装备1个专属元魂", "kind": "CommonEnhancePrize", "comboType": "44", "daibiId": 1, "cost": 180, "limit": 5, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639, 6643, 6658, 6699,
        6718, 6777, 6782, 6790, 6802, 6809, 6821, 6833, 6853, 6855, 6861, 6874, 6890, 6898, 6909, 6913, 6916, 6919, 6924, 6933,
        6964, 6974, 6996, 7001, 7006, 7011, 7012, 7067, 7090, 7111, 7115, 7123, 7131, 7136, 7152, 7156, 7185, 7210, 7217, 7266,
        7268, 7269, 7271, 7272, 7346, 7434, 7395, 7410, 7516, 7523, 7537, 7549, 7602, 7618, 7664, 7683, 7688, 7704, 7712, 7740,
        7748, 7758,
    ]},
    {"index": 154, "tabId": 1, "name": "指定精灵满1条星迹", "kind": "CommonEnhancePrize", "comboType": "84", "daibiId": 1, "cost": 80, "limit": 32, "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6515, 6521, 6553, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639,
        6643, 6645, 6658, 6686, 6694, 6699, 6711, 6718, 6777, 6782, 6789, 6790, 6799, 6802, 6809, 6821, 6833, 6840, 6847, 6853,
        6855, 6861, 6862, 6874, 6890, 6898, 6909, 6913, 6916, 6917, 6919, 6924, 6933, 6940, 6964, 6974, 6995, 6996, 7001, 7006,
        7011, 7012, 7028, 7042, 7056, 7061, 7067, 7090, 7094, 7111, 7115, 7123, 7131, 7136, 7148, 7150, 7152, 7155, 7156, 7185,
        7210, 7217, 7225, 7228, 7253, 7257, 7266, 7268, 7269, 7271, 7272,
    ]},
    {"index": 155, "tabId": 1, "name": "金币*7000", "kind": "BatchMaterial", "grant": {"type": 8, "id": 1, "num": 7000}, "simpleParams": "BatchMaterial,8:1:7000,1806", "daibiId": 1, "cost": 2, "limit": 420},
    {"index": 163, "tabId": 7, "name": "皮肤碎片*1", "kind": "BatchMaterial", "grant": {"type": 4, "id": 3063, "num": 1}, "simpleParams": "BatchMaterial,4:3063:1,1792", "daibiId": 2, "cost": 30, "limit": 100},
]
REBACK_EXCHANGE_GOOD_KIND_LABELS = {"CommonEnhancePrize": "指定精灵养成", "BatchMaterial": "批量材料"}
# 回归兑换商店禁换规则统一由 aoqi.exchange.exchange_policy 提供；红星（index 152）为最高优先兑换项。
# 预览只列出可推荐商品（排除 forbidden），apply 端按同一规则硬阻断。
for _g in REBACK_EXCHANGE_GOODS_LV4:
    EXCHANGE_POLICY.annotate_item(_g)
REBACK_EXCHANGE_FORBIDDEN_GOODS = {
    int(_g["index"]): _g["forbiddenReason"]
    for _g in REBACK_EXCHANGE_GOODS_LV4 if _g.get("forbiddenReason")
}
REBACK_EXCHANGE_GOODS_PRIORITY = [152, 153, 154, 151, 150, 148, 149, 147]
for _g in REBACK_EXCHANGE_GOODS_LV4:
    if _g["index"] in REBACK_EXCHANGE_GOODS_PRIORITY:
        _g["priorityRank"] = REBACK_EXCHANGE_GOODS_PRIORITY.index(_g["index"]) + 1

# 官方回归活动脚本（20260626 tab4）中每个兑换项的奖励类型与进化前置：
# exchangeType 使用官方商店 simpleParams 的 PetOpen/PetGain/Choice 口径：
# PetOpen 且官方 pet-evo-config 支持直接新获得（evoType=1/3）时标记 directNew=True；
# 其中 evoType=3「新获得或进化」有已拥有前置时执行包装优先用前置放入进化继承，无前置才通过
# 1022_1(pi=-1, ch=0) 直接新获得；evoType=2「仅放入进化」必须拥有前置并放入进化。
REBACK_EXCHANGE_TYPE_LABELS = {"PetOpen": "开启进化", "PetGain": "直接获得", "Choice": "任选", "unknown": "未知"}
REBACK_EXCHANGE_PET_META = {
    156: {"raceId": 7266, "exchangeType": "PetOpen", "prereqRaceId": 6372, "prereqName": "[神运]奇迹光初·诺亚", "evoType": 3, "directNew": True},
    157: {"raceId": 7268, "exchangeType": "PetOpen", "prereqRaceId": 6454, "prereqName": "[神运]奇迹影冥·修尔", "evoType": 3, "directNew": True},
    158: {"raceId": 7269, "exchangeType": "PetOpen", "prereqRaceId": 6453, "prereqName": "[神运]奇迹灼烬·龙炎", "evoType": 3, "directNew": True},
    159: {"raceId": 7271, "exchangeType": "PetOpen", "prereqRaceId": 6456, "prereqName": "[神运]奇迹星誓·帝释天", "evoType": 3, "directNew": True},
    160: {"raceId": 7272, "exchangeType": "PetOpen", "prereqRaceId": 6449, "prereqName": "[神运]奇迹郁林·阿瑞斯", "evoType": 3, "directNew": True},
    161: {"raceId": 7274, "exchangeType": "PetOpen", "prereqRaceId": 6442, "prereqName": "[神运]奇迹愿主·蜜蕊可", "evoType": 3, "directNew": True},
    162: {"exchangeType": "Choice", "options": [
        {"name": "[灵初]撼空龙皇·修尔", "raceId": 7257, "exchangeType": "PetOpen", "prereqRaceId": 6018, "prereqName": "[神运]御空龙皇·修尔", "evoType": 3, "directNew": True},
        {"name": "[灵初]辉金龙皇·阿瑞斯", "raceId": 7397, "exchangeType": "PetOpen", "prereqRaceId": 6234, "prereqName": "[神运]烁金龙皇·阿瑞斯", "evoType": 3, "directNew": True},
        {"name": "[灵初]蛇心之缚·瑟柏娜", "raceId": 6705, "exchangeType": "PetOpen", "prereqRaceId": 6701, "prereqName": "[灵初]蛇心缠缚·瑟柏娜", "evoType": 2, "directNew": False},
        {"name": "[灵初]影帆启航·尼莫妮", "raceId": 6521, "exchangeType": "PetOpen", "prereqRaceId": 6515, "prereqName": "[灵初]影帆破浪·尼莫妮", "evoType": 2, "directNew": False},
        {"name": "[灵初]星航·无限未来", "raceId": 7042, "exchangeType": "PetOpen", "prereqRaceId": 7028, "prereqName": "[灵初]远航·无限未来", "evoType": 2, "directNew": False},
        {"name": "[灵初]溯游忆梦·弥梦离", "raceId": 6531, "exchangeType": "PetOpen", "prereqRaceId": 5418, "prereqName": "[神运]神拾忆梦·弥梦离", "evoType": 3, "directNew": True},
        {"name": "[灵初]殛魔御厄·安", "raceId": 6612, "exchangeType": "PetOpen", "prereqRaceId": 5455, "prereqName": "[神运]殛魔幻主·安", "evoType": 3, "directNew": True},
        {"name": "[灵初]十字幻梦·妮卡", "raceId": 6780, "exchangeType": "PetGain", "prereqRaceId": 0, "prereqName": ""}
    ]},
    164: {"raceId": 7190, "exchangeType": "PetOpen", "prereqRaceId": 6001, "prereqName": "[神运]封魔禁邪·黛安娜", "evoType": 3, "directNew": True},
    165: {"raceId": 7253, "exchangeType": "PetOpen", "prereqRaceId": 6017, "prereqName": "[神运]画境成神·缪斯", "evoType": 3, "directNew": True},
    166: {"raceId": 7094, "exchangeType": "PetOpen", "prereqRaceId": 5394, "prereqName": "[神运]神谕壮志·青云", "evoType": 3, "directNew": True},
    167: {"raceId": 7217, "exchangeType": "PetOpen", "prereqRaceId": 5512, "prereqName": "[神运]森籁圣灵·卡雅", "evoType": 3, "directNew": True},
    168: {"raceId": 7067, "exchangeType": "PetOpen", "prereqRaceId": 5725, "prereqName": "[神运]沉冥夙夜·末炎", "evoType": 3, "directNew": True},
    169: {"raceId": 7210, "exchangeType": "PetGain", "prereqRaceId": 0, "prereqName": ""},
    170: {"raceId": 6658, "exchangeType": "PetOpen", "prereqRaceId": 5474, "prereqName": "[神运]星穹圣王·帝释天", "evoType": 3, "directNew": True},
    172: {"raceId": 7123, "exchangeType": "PetOpen", "prereqRaceId": 7115, "prereqName": "[灵初]业火虚无·伏妖", "evoType": 2, "directNew": False},
    173: {"raceId": 7115, "exchangeType": "PetOpen", "prereqRaceId": 5952, "prereqName": "[神运]焚灭虚无·伏妖", "evoType": 3, "directNew": True},
    174: {"raceId": 7148, "exchangeType": "PetOpen", "prereqRaceId": 5443, "prereqName": "[神运]烬狮王者·龙炎", "evoType": 3, "directNew": True},
    175: {"raceId": 7131, "exchangeType": "PetOpen", "prereqRaceId": 4466, "prereqName": "[星迹]赤妖原烬·御神", "evoType": 3, "directNew": True},
    176: {"raceId": 7136, "exchangeType": "PetOpen", "prereqRaceId": 5397, "prereqName": "[神运]烈焰莲凰·末炎", "evoType": 3, "directNew": True},
    177: {"raceId": 7185, "exchangeType": "PetOpen", "prereqRaceId": 5539, "prereqName": "[神运]神决御命·梵天", "evoType": 3, "directNew": True},
    178: {"raceId": 7152, "exchangeType": "PetOpen", "prereqRaceId": 4468, "prereqName": "[星迹]孤矢天星·帝释天", "evoType": 3, "directNew": True},
    179: {"raceId": 6575, "exchangeType": "PetOpen", "prereqRaceId": 5440, "prereqName": "[神运]谋定千古·诸葛亮", "evoType": 3, "directNew": True},
    180: {"raceId": 6974, "exchangeType": "PetOpen", "prereqRaceId": 6964, "prereqName": "[灵初]神寓天命·女帝", "evoType": 2, "directNew": False},
    181: {"raceId": 6964, "exchangeType": "PetOpen", "prereqRaceId": 5275, "prereqName": "[神运]神谕命绘·女帝", "evoType": 3, "directNew": True},
    182: {"raceId": 7228, "exchangeType": "PetOpen", "prereqRaceId": 5983, "prereqName": "[神运]戾声雷颂·噩礼丝", "evoType": 3, "directNew": True},
    183: {"raceId": 7185, "exchangeType": "PetOpen", "prereqRaceId": 5539, "prereqName": "[神运]神决御命·梵天", "evoType": 3, "directNew": True},
    184: {"raceId": 7067, "exchangeType": "PetOpen", "prereqRaceId": 5725, "prereqName": "[神运]沉冥夙夜·末炎", "evoType": 3, "directNew": True},
    185: {"raceId": 7011, "exchangeType": "PetGain", "prereqRaceId": 0, "prereqName": ""},
    186: {"raceId": 7001, "exchangeType": "PetOpen", "prereqRaceId": 5289, "prereqName": "[神运]识海学神·帝一鸣", "evoType": 3, "directNew": True},
    187: {"raceId": 6996, "exchangeType": "PetOpen", "prereqRaceId": 5299, "prereqName": "[神运]继承兆示·以世", "evoType": 3, "directNew": True},
    188: {"raceId": 6898, "exchangeType": "PetOpen", "prereqRaceId": 6890, "prereqName": "[灵初]陨灭无生·法纳斯", "evoType": 2, "directNew": False},
    189: {"raceId": 6890, "exchangeType": "PetOpen", "prereqRaceId": 5895, "prereqName": "[神运]寂灭无生·法纳斯", "evoType": 3, "directNew": True},
    190: {"raceId": 6909, "exchangeType": "PetOpen", "prereqRaceId": 5919, "prereqName": "[神运]魇影狼皇·修尔", "evoType": 3, "directNew": True},
    191: {"raceId": 6924, "exchangeType": "PetOpen", "prereqRaceId": 5933, "prereqName": "[神运]冥灭魔神·修尔", "evoType": 3, "directNew": True},
    192: {"raceId": 6919, "exchangeType": "PetOpen", "prereqRaceId": 5190, "prereqName": "[星迹]魔渊血怒·冥皇", "evoType": 3, "directNew": True},
    193: {"raceId": 6913, "exchangeType": "PetOpen", "prereqRaceId": 5914, "prereqName": "[神运]影寂极夜·月影王", "evoType": 3, "directNew": True},
    194: {"raceId": 6933, "exchangeType": "PetOpen", "prereqRaceId": 5923, "prereqName": "[神运]拾光流年·伊丽莎白", "evoType": 3, "directNew": True},
    195: {"raceId": 6916, "exchangeType": "PetOpen", "prereqRaceId": 5918, "prereqName": "[神运]沙海怒涛·洛萨", "evoType": 3, "directNew": True},
}
for _exchange_pet in REBACK_EXCHANGE_PETS_LV4:
    _meta = REBACK_EXCHANGE_PET_META.get(_exchange_pet["index"])
    if _meta:
        _exchange_pet.update(_meta)

DEFAULT_OWNED_PATH = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")


def load_owned_races(path: str | None) -> tuple[set[int] | None, dict]:
    """读取拥有精灵缓存中的 raceId 集合；缺失或损坏时返回 None，禁止猜测为已拥有。"""
    info = {
        "path": os.path.abspath(path) if path else "",
        "available": False, "petCount": 0, "scannedAt": None, "error": None,
    }
    if not path or not os.path.isfile(path):
        info["error"] = "拥有精灵缓存不存在"
        return None, info
    try:
        data = WRITE_UTILS.load_json_file(path, label="拥有精灵缓存")
    except ValueError as e:
        info["error"] = str(e)
        return None, info
    if isinstance(data, dict):
        raw_pets = data.get("pets")
        if not isinstance(raw_pets, list):
            info["error"] = f"拥有精灵缓存缺少 pets 列表：{path}"
            return None, info
    elif isinstance(data, list):
        raw_pets = data
    else:
        info["error"] = f"拥有精灵缓存必须是对象或数组：{path}"
        return None, info
    races: set[int] = set()
    for index, p in enumerate(raw_pets):
        if not isinstance(p, dict):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项必须是对象：{path}"
            return None, info
        rid = p.get("raceId", p.get("race"))
        if rid is None or rid == "":
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项缺少 raceId：{path}"
            return None, info
        if isinstance(rid, bool):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项 raceId 非法：{path}"
            return None, info
        try:
            rid = int(rid)
        except (TypeError, ValueError):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项 raceId 非法：{path}"
            return None, info
        if rid > 0:
            races.add(rid)
    info["available"] = True
    info["petCount"] = len(races)
    info["scannedAt"] = data.get("scannedAt") if isinstance(data, dict) else None
    return races, info


def annotate_exchange_offer(offer: dict, owned_races: set[int] | None) -> dict:
    """为兑换商品补充奖励类型、进化前置拥有状态与当前是否可获取。

    PetOpen 是兑换后开启 PetOpen 面板：官方 evoType=1/3 支持直接新获得（directNew），
    不要求已拥有前置；只有 evoType=2「仅放入进化」才必须拥有前置形态并放入进化。
    PetGain 兑换后直接获得；拥有缓存缺失、类型未知或任选元数据缺失时不得当作可领取。
    """
    etype = str(offer.get("exchangeType") or "unknown").strip()
    if etype not in ("PetOpen", "PetGain", "Choice"):
        etype = "unknown"
    offer["exchangeType"] = etype
    offer["exchangeTypeLabel"] = REBACK_EXCHANGE_TYPE_LABELS.get(etype, "未知")
    offer["obtainableNow"] = None
    offer["blockedReason"] = ""
    offer["targetOwned"] = False
    if etype == "PetOpen":
        offer["requiresEvolution"] = True
        try:
            pre = int(offer.get("prereqRaceId") or 0)
        except (TypeError, ValueError):
            pre = 0
        offer["prereqRaceId"] = pre
        evo_type = int(offer.get("evoType") or 0)
        direct_new_capable = bool(offer.get("directNew")) or evo_type in (1, 3)
        if evo_type == 3:
            offer["exchangeTypeLabel"] = "新获得或进化"
            direct_new = not (owned_races is not None and pre > 0 and pre in owned_races)
        else:
            direct_new = direct_new_capable and evo_type in (0, 1)
        offer["directNew"] = direct_new
        rid = int(offer.get("raceId") or 0)
        target_owned = bool(owned_races is not None and rid > 0 and rid in owned_races)
        offer["targetOwned"] = target_owned
        if target_owned:
            offer["obtainableNow"] = False
            offer["blockedReason"] = "目标精灵已拥有"
            if evo_type != 3:
                offer["exchangeTypeLabel"] = "新获得或进化"
            offer["prereqOwned"] = (pre in owned_races) if (owned_races is not None and pre > 0) else None
        elif direct_new:
            if evo_type != 3:
                offer["exchangeTypeLabel"] = "新获得或进化"
            offer["prereqOwned"] = (pre in owned_races) if (owned_races is not None and pre > 0) else None
            offer["obtainableNow"] = True
        elif owned_races is None:
            offer["prereqOwned"] = None
            offer["blockedReason"] = "拥有精灵缓存不可用，无法确认进化前置"
        elif pre <= 0:
            offer["prereqOwned"] = None
            offer["blockedReason"] = "缺少进化前置元数据"
        else:
            owned = pre in owned_races
            offer["prereqOwned"] = owned
            offer["obtainableNow"] = owned
            if not owned:
                pre_name = offer.get("prereqName") or f"raceId={pre}"
                offer["blockedReason"] = f"缺少进化前置：{pre_name}（raceId={pre}）"
    elif etype == "PetGain":
        offer["requiresEvolution"] = False
        offer["prereqOwned"] = None
        rid = int(offer.get("raceId") or 0)
        offer["targetOwned"] = bool(owned_races is not None and rid > 0 and rid in owned_races)
        offer["obtainableNow"] = not offer["targetOwned"]
        if offer["targetOwned"]:
            offer["blockedReason"] = "目标精灵已拥有"
    elif etype == "Choice":
        offer["requiresEvolution"] = None
        opts = [annotate_exchange_offer(dict(o), owned_races) for o in (offer.get("options") or []) if isinstance(o, dict)]
        offer["options"] = opts
        vals = [o.get("obtainableNow") for o in opts]
        if opts and all(o.get("targetOwned") is True for o in opts):
            offer["targetOwned"] = True
        if any(v is True for v in vals):
            offer["obtainableNow"] = True
        elif not opts or all(v is None for v in vals):
            offer["obtainableNow"] = None
        else:
            offer["obtainableNow"] = False
        if offer["obtainableNow"] is False:
            offer["blockedReason"] = ("目标精灵已拥有" if offer.get("targetOwned") is True
                                      else "任选内没有当前可直接获得或开启进化的选项")
        elif offer["obtainableNow"] is None:
            offer["blockedReason"] = "任选元数据或拥有缓存不可用"
    else:
        offer["requiresEvolution"] = None
        offer["prereqOwned"] = None
        offer["blockedReason"] = "缺少兑换奖励类型元数据，禁止按直接领取推荐"
    return offer


def summarize_exchange_pets(pets: list) -> dict:
    out = {"total": 0, "directGain": [], "directNewGain": [], "evolutionReady": [], "choicesReady": [],
           "blocked": [], "unknown": []}
    for p in pets:
        if not isinstance(p, dict):
            continue
        out["total"] += 1
        name = p.get("name") or f"index={p.get('index')}"
        etype = p.get("exchangeType") or "unknown"
        if etype == "PetGain":
            if p.get("obtainableNow") is True:
                out["directGain"].append(name)
            elif p.get("obtainableNow") is False:
                out["blocked"].append({"name": name, "exchangeType": etype,
                                       "reason": p.get("blockedReason") or "不可获取"})
            else:
                out["unknown"].append({"name": name, "reason": p.get("blockedReason") or "状态未知"})
        elif etype == "PetOpen":
            if p.get("obtainableNow") is True:
                key = "directNewGain" if p.get("directNew") else "evolutionReady"
                out[key].append(name)
            elif p.get("obtainableNow") is False:
                out["blocked"].append({"name": name, "exchangeType": etype,
                                       "reason": p.get("blockedReason") or "缺少进化前置"})
            else:
                out["unknown"].append({"name": name, "reason": p.get("blockedReason") or "状态未知"})
        elif etype == "Choice":
            if p.get("obtainableNow") is True:
                out["choicesReady"].append(name)
            elif p.get("obtainableNow") is False:
                out["blocked"].append({"name": name, "exchangeType": etype,
                                       "reason": p.get("blockedReason") or "任选内无可用选项"})
            else:
                out["unknown"].append({"name": name, "reason": p.get("blockedReason") or "状态未知"})
        else:
            out["unknown"].append({"name": name, "reason": p.get("blockedReason") or "缺少兑换奖励类型元数据"})
    return out


def annotate_reback_exchange(val: dict, owned_path: str | None = None) -> dict | None:
    """在写入结果与汇总前，为 reback-task 可兑换精灵补充奖励类型和前置拥有状态。"""
    act = (val.get("activities") or {}).get("reback-task")
    if not isinstance(act, dict):
        return None
    pets = act.get("exchangeablePets") or []
    owned_races, info = load_owned_races(owned_path or DEFAULT_OWNED_PATH)
    for p in pets:
        if isinstance(p, dict):
            annotate_exchange_offer(p, owned_races)
    summary = summarize_exchange_pets(pets)
    act["exchangeOwnedCache"] = info
    act["exchangeRewardSummary"] = summary
    return summary
