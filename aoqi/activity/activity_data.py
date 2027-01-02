"""活动静态数据、奖励规则表与领取 JS 模板。

从 `scripts/aoqi-activity.py` 下沉的纯静态常量，脚本通过静态导入继续保留全部原有属性。
"""
from __future__ import annotations

# 五日目标任务规则：来自官方 FiveDayGoalConfig（2026-12-25 版本）。
# 只包含普通任务奖励（1-52，不含 46/47 的累计大奖）。
FDG_TASKS = [
    {"id": 1, "need": 1, "tab": 1, "disabled": False},
    {"id": 2, "need": 5, "tab": 1, "disabled": True},
    {"id": 3, "need": 1, "tab": 1, "disabled": False},
    {"id": 4, "need": 100, "tab": 1, "disabled": False},
    {"id": 5, "need": 3, "tab": 1, "disabled": False},
    {"id": 6, "need": 3, "tab": 1, "disabled": False},
    {"id": 7, "need": 50000, "tab": 1, "disabled": False},
    {"id": 8, "need": 8, "tab": 1, "disabled": False},
    {"id": 9, "need": 5, "tab": 1, "disabled": False},
    {"id": 48, "need": 1, "tab": 1, "disabled": False},
    {"id": 10, "need": 1, "tab": 2, "disabled": False},
    {"id": 11, "need": 1, "tab": 2, "disabled": False},
    {"id": 12, "need": 4, "tab": 2, "disabled": False},
    {"id": 13, "need": 3, "tab": 2, "disabled": False},
    {"id": 14, "need": 20, "tab": 2, "disabled": False},
    {"id": 15, "need": 2, "tab": 2, "disabled": False},
    {"id": 16, "need": 5, "tab": 2, "disabled": False},
    {"id": 17, "need": 10, "tab": 2, "disabled": True},
    {"id": 18, "need": 5, "tab": 2, "disabled": False},
    {"id": 49, "need": 2, "tab": 2, "disabled": False},
    {"id": 19, "need": 600, "tab": 3, "disabled": False},
    {"id": 20, "need": 15, "tab": 3, "disabled": False},
    {"id": 21, "need": 15, "tab": 3, "disabled": True},
    {"id": 22, "need": 10, "tab": 3, "disabled": False},
    {"id": 23, "need": 3, "tab": 3, "disabled": False},
    {"id": 24, "need": 1, "tab": 3, "disabled": False},
    {"id": 25, "need": 10, "tab": 3, "disabled": False},
    {"id": 26, "need": 5, "tab": 3, "disabled": False},
    {"id": 27, "need": 200, "tab": 3, "disabled": False},
    {"id": 50, "need": 1, "tab": 3, "disabled": False},
    {"id": 28, "need": 8, "tab": 4, "disabled": False},
    {"id": 29, "need": 1200, "tab": 4, "disabled": False},
    {"id": 30, "need": 1, "tab": 4, "disabled": False},
    {"id": 31, "need": 1, "tab": 4, "disabled": False},
    {"id": 32, "need": 1, "tab": 4, "disabled": False},
    {"id": 33, "need": 1, "tab": 4, "disabled": False},
    {"id": 34, "need": 200000, "tab": 4, "disabled": False},
    {"id": 35, "need": 15, "tab": 4, "disabled": False},
    {"id": 36, "need": 40, "tab": 4, "disabled": False},
    {"id": 37, "need": 13, "tab": 5, "disabled": False},
    {"id": 38, "need": 1, "tab": 5, "disabled": False},
    {"id": 39, "need": 3, "tab": 5, "disabled": False},
    {"id": 40, "need": 1, "tab": 5, "disabled": True},
    {"id": 41, "need": 20, "tab": 5, "disabled": False},
    {"id": 42, "need": 1, "tab": 5, "disabled": False},
    {"id": 43, "need": 200, "tab": 5, "disabled": False},
    {"id": 44, "need": 2, "tab": 5, "disabled": False},
    {"id": 45, "need": 25, "tab": 5, "disabled": True},
    {"id": 51, "need": 2, "tab": 5, "disabled": False},
    {"id": 52, "need": 12, "tab": 5, "disabled": False},
]
FDG_TASK_META = {
    1: {"tab": 1, "desc": "前往精灵王之路获得[星迹]昼夜降神·诺雅", "progress": 1, "prizes": "4:731:1#4:974:2"},
    2: {"tab": 1, "desc": "无尽试炼通过第5层", "progress": 5, "prizes": "113:83:1#4:974:2"},
    3: {"tab": 1, "desc": "添加一个好友", "progress": 1, "prizes": "24:7:2#4:974:2"},
    4: {"tab": 1, "desc": "每日钻石任务累计获得活跃值100点", "progress": 100, "prizes": "24:7:2#4:974:2"},
    5: {"tab": 1, "desc": "强化星神3次", "progress": 3, "prizes": "113:83:1#4:974:2"},
    6: {"tab": 1, "desc": "源兽之门游玩3次", "progress": 3, "prizes": "24:7:2#8:33:3000"},
    7: {"tab": 1, "desc": "累计消耗50000金豆", "progress": 50000, "prizes": "24:7:2#8:33:3000"},
    8: {"tab": 1, "desc": "拥有8只启元精灵", "progress": 8, "prizes": "8:1:10000#8:33:3000"},
    9: {"tab": 1, "desc": "猎星5次", "progress": 5, "prizes": "8:1:20000#8:33:3000"},
    10: {"tab": 2, "desc": "前往精灵王之路获得[星迹]日月引神·诺雅", "progress": 1, "prizes": "24:7:2#120:200048:10"},
    11: {"tab": 2, "desc": "加入一个联盟", "progress": 1, "prizes": "4:731:1#120:200048:10"},
    12: {"tab": 2, "desc": "boss克星训练营通过新手第4关", "progress": 4, "prizes": "24:7:2#120:200048:10"},
    13: {"tab": 2, "desc": "星神魔盒累计金色/红色星神任选兑换3次", "progress": 3, "prizes": "113:83:1#120:200048:10"},
    14: {"tab": 2, "desc": "奥奇故事历史进度达到20", "progress": 20, "prizes": "24:7:2#120:200048:10"},
    15: {"tab": 2, "desc": "联盟签到2次", "progress": 2, "prizes": "4:1384:50#4:1098:20"},
    16: {"tab": 2, "desc": "天赋累计金币培养5次", "progress": 5, "prizes": "24:7:2#4:1098:20"},
    17: {"tab": 2, "desc": "无尽试炼通过第10层", "progress": 10, "prizes": "8:1:20000#4:1098:20"},
    18: {"tab": 2, "desc": "竞技场挑战5次", "progress": 5, "prizes": "120:200048:25#4:1098:20"},
    19: {"tab": 3, "desc": "每周钻石任务累计获得600活跃值", "progress": 600, "prizes": "4:731:1#4:974:2"},
    20: {"tab": 3, "desc": "拥有15只启元精灵", "progress": 15, "prizes": "8:1:20000#4:974:2"},
    21: {"tab": 3, "desc": "无尽试炼通过15层", "progress": 15, "prizes": "24:9:2#4:974:2"},
    22: {"tab": 3, "desc": "竞技场挑战10次", "progress": 10, "prizes": "113:83:1#4:974:2"},
    23: {"tab": 3, "desc": "挑战联盟万兽堂3次", "progress": 3, "prizes": "24:7:2#4:974:2"},
    24: {"tab": 3, "desc": "升级一只灵骑到5级", "progress": 1, "prizes": "4:1384:50#8:33:3000"},
    25: {"tab": 3, "desc": "灵骑破封10次", "progress": 10, "prizes": "113:83:1#8:33:3000"},
    26: {"tab": 3, "desc": "采摘缤纷树5次", "progress": 5, "prizes": "24:7:2#8:33:3000"},
    27: {"tab": 3, "desc": "累计消耗200个潜能果", "progress": 200, "prizes": "24:7:2#8:33:3000"},
    28: {"tab": 4, "desc": "boss克星训练营通过新手第8关", "progress": 8, "prizes": "113:83:1#120:200048:10"},
    29: {"tab": 4, "desc": "每周钻石任务累计获得1200活跃值", "progress": 1200, "prizes": "4:1384:100#120:200048:10"},
    30: {"tab": 4, "desc": "秘宝功能中领取全民奥奇秘宝奖励1次", "progress": 1, "prizes": "24:7:2#120:200048:10"},
    31: {"tab": 4, "desc": "VIP系统红钻银行中领取每日免费红钻奖励1次", "progress": 1, "prizes": "120:200048:25#120:200048:10"},
    32: {"tab": 4, "desc": "联盟灵骑兑换奖励1次", "progress": 1, "prizes": "8:1:20000#120:200048:10"},
    33: {"tab": 4, "desc": "游玩联盟俱乐部玩法1次", "progress": 1, "prizes": "24:7:2#4:1098:30"},
    34: {"tab": 4, "desc": "累计消耗200000金币", "progress": 200000, "prizes": "4:731:1#4:1098:30"},
    35: {"tab": 4, "desc": "传说石强化累计15次", "progress": 15, "prizes": "4:731:1#4:1098:30"},
    36: {"tab": 4, "desc": "奥奇故事历史进度达到40", "progress": 40, "prizes": "24:9:3#4:1098:30"},
    37: {"tab": 5, "desc": "boss克星训练营通关新手训练营", "progress": 13, "prizes": "4:731:2#4:974:2"},
    38: {"tab": 5, "desc": "升级一只灵骑到10级", "progress": 1, "prizes": "113:83:1#4:974:2"},
    39: {"tab": 5, "desc": "游玩联盟俱乐部玩法3次", "progress": 3, "prizes": "4:1098:100#4:974:2"},
    40: {"tab": 5, "desc": "新星竞技场达到第1名", "progress": 1, "prizes": "113:83:2#4:974:2"},
    41: {"tab": 5, "desc": "拥有20只启元精灵", "progress": 20, "prizes": "8:1:100000#4:974:2"},
    42: {"tab": 5, "desc": "源兽商店兑换1次", "progress": 1, "prizes": "24:7:2#8:33:3000"},
    43: {"tab": 5, "desc": "累计消耗200个元魂经验", "progress": 200, "prizes": "4:1384:100#8:33:3000"},
    44: {"tab": 5, "desc": "秘宝功能中领取全民奥奇秘宝奖励2次", "progress": 2, "prizes": "4:1384:100#8:1:10000"},
    45: {"tab": 5, "desc": "无尽试炼通过第25层", "progress": 25, "prizes": "4:1098:100#8:1:10000"},
    48: {"tab": 1, "desc": "问答资源秘境答题1次", "progress": 1, "prizes": "113:83:1#4:974:2"},
    49: {"tab": 2, "desc": "问答资源秘境答题2次", "progress": 2, "prizes": "8:1:20000#4:1098:20"},
    50: {"tab": 3, "desc": "进阶资源秘境完成1轮", "progress": 1, "prizes": "24:9:2#4:974:2"},
    51: {"tab": 5, "desc": "进阶资源秘境完成2轮", "progress": 2, "prizes": "4:1098:100#8:1:10000"},
    52: {"tab": 5, "desc": "竞技场累计挑战12次", "progress": 12, "prizes": "113:83:2#4:974:2"},
}

# 关注 Bilibili 活动（ClientSA 5157）粉丝数门槛与奖励档位索引（bi=0..4）。
BILI_PRIZES = [
    {"bi": 0, "need": 360000, "desc": "36万粉丝奖励"},
    {"bi": 1, "need": 363000, "desc": "36.3万粉丝奖励"},
    {"bi": 2, "need": 366000, "desc": "36.6万粉丝奖励"},
    {"bi": 3, "need": 369000, "desc": "36.9万粉丝奖励"},
    {"bi": 4, "need": 372000, "desc": "37.2万粉丝奖励"},
]

# 回归豪礼 TAB2 回归签到（1039_0_*）：day 1-14；Choice 奖励不自动领取。
REBACK_LOGIN_RULES = [
    {"index": 0, "day": 1, "desc": "通灵师任选", "choice": True, "rewardDesc": "通灵师任选"},
    {"index": 1, "day": 2, "desc": "随机红色星神", "choice": False, "rewardDesc": "随机红色星神×1"},
    {"index": 2, "day": 3, "desc": "指定精灵神运极品", "choice": True, "rewardDesc": "指定精灵神运极品"},
    {"index": 3, "day": 4, "desc": "养成道具", "choice": False, "rewardDesc": "金豆×100000、神觉源灵×9000"},
    {"index": 4, "day": 5, "desc": "养成道具", "choice": False, "rewardDesc": "聚星石×400、聚星精华×200"},
    {"index": 5, "day": 6, "desc": "养成道具", "choice": False, "rewardDesc": "元魂觉醒碎片×100、经验元魂×800"},
    {"index": 6, "day": 7, "desc": "四大年费任选", "choice": True, "rewardDesc": "四大年费任选"},
    {"index": 7, "day": 8, "desc": "养成道具", "choice": False, "rewardDesc": "经验×20000000、金币×160000"},
    {"index": 8, "day": 9, "desc": "随机红色星神", "choice": False, "rewardDesc": "随机红色星神×1"},
    {"index": 9, "day": 10, "desc": "指定精灵神运极品", "choice": True, "rewardDesc": "指定精灵神运极品"},
    {"index": 10, "day": 11, "desc": "养成道具", "choice": False, "rewardDesc": "金豆×100000、神觉源灵×9000"},
    {"index": 11, "day": 12, "desc": "养成道具", "choice": False, "rewardDesc": "聚星石×400、聚星精华×200"},
    {"index": 12, "day": 13, "desc": "养成道具", "choice": False, "rewardDesc": "元魂觉醒碎片×100、经验元魂×800"},
    {"index": 13, "day": 14, "desc": "红星+神源兽", "choice": False, "rewardDesc": "红星×1、神源兽×4"},
]

# 回归签到第 1 天「通灵师任选」（Choice，index=0）官方 simpleParams 选项。
REBACK_LOGIN_CHOICE_RULES = {
    0: {"day": 1, "desc": "通灵师任选", "options": [
        {"ch": 0, "kind": "PetOpen", "raceId": 7301, "name": "[灵初]万灵圣冕·究"},
        {"ch": 1, "kind": "PetOpen", "raceId": 7115, "name": "[灵初]业火虚无·伏妖"},
        {"ch": 2, "kind": "PetOpen", "raceId": 6964, "name": "[灵初]神寓天命·女帝"},
        {"ch": 3, "kind": "PetOpen", "raceId": 6890, "name": "[灵初]陨灭无生·法纳斯"},
        {"ch": 4, "kind": "PetOpen", "raceId": 6809, "name": "[灵初]无上鏖锋·无敌"},
        {"ch": 5, "kind": "PetOpen", "raceId": 6623, "name": "[灵初]创迹清玄·昆仑"},
        {"ch": 6, "kind": "PetGain", "raceId": 6701, "name": "[灵初]蛇心缠缚·瑟柏娜"},
        {"ch": 7, "kind": "PetOpen", "raceId": 6515, "name": "[灵初]影帆破浪·尼莫妮"},
        {"ch": 8, "kind": "PetOpen", "raceId": 7028, "name": "[灵初]远航·无限未来"},
        {"ch": 9, "kind": "PetOpen", "raceId": 7190, "name": "[灵初]封魔安魂·黛安娜"},
        {"ch": 10, "kind": "Material", "label": "微灵星元×60000", "material": "138:90:60000"},
    ]},
}

# 回归签到「指定精灵神运极品」自选强化组合（CommonEnhancePrize）：
# 11-91-31-62-41 = 满级、源兽神觉满星、满金星+万变金星、完美天赋、满级元魂。
# 当前账号档位 lv=4 下可用的奖励 index 与对应 day；只有这两项是 StrengthenCombo 流程。
REBACK_ENHANCE_COMBO = "11-91-31-62-41"
REBACK_ENHANCE_RULES = {
    2: {"day": 3, "desc": "指定精灵神运极品", "combo": REBACK_ENHANCE_COMBO},
    9: {"day": 10, "desc": "指定精灵神运极品", "combo": REBACK_ENHANCE_COMBO},
}
# 官方 R2026T2LSConfig 中该强化组合允许的候选 raceId（lv=1..4 的 index 2/8/9 均为同一组 93 只）。
REBACK_ENHANCE_CANDIDATES = [
    7272, 7271, 7269, 7268, 7266, 7257, 7253, 7228, 7225, 7217, 7210, 7185,
    7170, 7156, 7152, 7150, 7148, 7136, 7131, 7123, 7115, 7111, 7094, 7090,
    7067, 7061, 7056, 7042, 7028, 7012, 7011, 7006, 7001, 6996, 6995, 6974,
    6964, 6940, 6933, 6924, 6919, 6917, 6916, 6913, 6909, 6898, 6890, 6874,
    6862, 6861, 6855, 6853, 6847, 6840, 6833, 6821, 6809, 6802, 6799, 6790,
    6789, 6782, 6777, 6722, 6718, 6711, 6699, 6694, 6686, 6658, 6645, 6643,
    6639, 6631, 6623, 6621, 6618, 6612, 6603, 6575, 6567, 6558, 6553, 6547,
    6531, 6510, 6506, 6501, 6496, 6491, 6486, 6481, 6471,
]

# 年费福利中心其余在线 TAB 的官方配置（只读预览，不自动抽奖/战斗/投票）：
# TAB1 抽年费 yearpay27tab1（ACT_ID 5906）；TAB3 禁忌的试炼熔炉 shilianronglufgui（ActId 5930）；
# TAB4 2027年费预约 yearpaypreorder2024（ACTIVITY_ID 5942）。
YP_DRAW_ACT_ID = 5906
YP_DRAW_WEEK_MAX_GAIN = 30
YP_DRAW_KOI_WEEK_LIMIT = 10
YP_DRAW_RECEIVE_BI = 4
YP_DRAW_STRENGTHEN_PARAMS = "92$1?4:1359:30"
YP_DRAW_REWARDS = [
    {"index": 1, "desc": "2027年费精灵", "rewardType": "Basic", "params": ""},
    {"index": 2, "desc": "源兽碎片", "rewardType": "Material", "params": "4:1359:30", "guarantee": 30},
    {"index": 3, "desc": "突破石", "rewardType": "Material", "params": "4:1350:38", "guarantee": 60},
    {"index": 4, "desc": "指定A/S精灵源兽升1阶", "rewardType": "Strengthen", "params": "92$1", "guarantee": 100},
    {"index": 5, "desc": "经验", "rewardType": "Material", "params": "140:1:1"},
    {"index": 6, "desc": "金币", "rewardType": "Material", "params": "8:1:1"},
    {"index": 7, "desc": "微灵星元", "rewardType": "Material", "params": "138:90:1"},
]
YP_FORGE_ACT_ID = 5930
YP_FORGE_TOTAL_SEAL = 5
YP_FORGE_LOW_STAGES = 8
YP_FORGE_HIGH_STAGES = 5
YP_FORGE_REWARDS = [
    {"index": 1, "desc": "微灵星元*10000"},
    {"index": 2, "desc": "神觉水晶*50"},
    {"index": 3, "desc": "微灵星元*10000"},
    {"index": 4, "desc": "神觉水晶*50"},
    {"index": 5, "desc": "微灵星元*10000"},
    {"index": 6, "desc": "神觉水晶*100"},
    {"index": 7, "desc": "微灵星元*20000"},
    {"index": 8, "desc": "红星碎片*10"},
]
YP_PREORDER_ACT_ID = 5942
YP_PREORDER_ORDER_PRICE = 48
YP_PREORDER_START_DATE = "20261218"
YP_PREORDER_DEADLINE = "20261231"
YP_PREORDER_ROUNDS = [
    {"round": 1, "startDate": "20261218", "resultDate": "20261224", "bonusIds": [1, 2, 3, 4]},
    {"round": 2, "startDate": "20261225", "resultDate": "20261229", "bonusIds": [5, 6, 7, 8]},
]
YP_PREORDER_NAMES = [
    "断戒成锋兵戈万世 / 神骸铸我不败王冕",
    "龙骨诏令血怒涤世 / 神骸焚灭燃以成昼",
    "铸神冕以龙骸之证 / 许征伐以不败之名",
    "碎龙魂·踏血登神 / 战神座·焚世不败",
]

# 2027年费预热副本「禁忌之下，万古缄默」四期宝库（活动键 yearpaypreview2026）：
# YPPV2026_Client 继承 ClientSA，宝库读取=1019_0 {ai:5919}，兑换=1019_1 {ai:5919}。
# 四币 3299/3300/3301/3302 分别对应四期宝库；16 项商品含 2 项 CommonEnhancePrize
# （组合 43=指定精灵单个元魂满级，组合 34=指定精灵装备1颗红星），其余为批量/固定材料。
YP_PREVIEW_ACT_ID = 5919
YP_PREVIEW_COIN_IDS = [3299, 3300, 3301, 3302]
YP_PREVIEW_COIN_NAMES = ["秘宝库货币", "银棘魔瞳", "无枝妄果", "裂变星核"]
YP_PREVIEW_WEEKS = [
    {"index": 0, "name": "第1周", "openDate": "2026-12-04", "dayMax": 820, "totalMax": 820},
    {"index": 1, "name": "第2周", "openDate": "2026-12-11", "dayMax": 260, "totalMax": 870},
    {"index": 2, "name": "第3周", "openDate": "2026-12-18", "dayMax": 260, "totalMax": 870},
    {"index": 3, "name": "第4周", "openDate": "2026-12-25", "dayMax": 260, "totalMax": 870},
]
YP_PREVIEW_GOODS = [
    {"index": 0, "serverIndex": 1, "tab": 0, "name": "指定精灵单个元魂满级", "kind": "Strengthen", "comboType": "43", "cost": 100, "limit": 2, "tokenType": 0, "openDate": "2026-12-04", "simpleParams": "Choice,|CommonEnhancePrize,-1,1792,43,6471#6482#6486#6491#6496#6501#6506#6510#6547#6558#6567#6575#6603#6618#6621#6623#6631#6639#6643#6658#6686#6694#6699#6718#6777#6782#6789#6790#6799#6802#6809#6821#6833#6853#6855#6861#6874#6890#6898#6909#6913#6916#6919#6924#6933#6964#6974#6995#6996#7001#7006#7011#7012#7056#7067#7090#7094#7111#7115#7123#7131#7136#7148#7150#7152#7156#7185#7210#7217#7228#7253#7266#7268#7269#7271#7272#7346#7434#7395#7410#7495#7505#7516#7517#7523#7537#7549#7602#7616#7618#7664|Material,4:1384:50,45919", "candidates": [
        6471, 6482, 6486, 6491, 6496, 6501, 6506, 6510, 6547, 6558, 6567, 6575, 6603, 6618, 6621, 6623,
        6631, 6639, 6643, 6658, 6686, 6694, 6699, 6718, 6777, 6782, 6789, 6790, 6799, 6802, 6809, 6821,
        6833, 6853, 6855, 6861, 6874, 6890, 6898, 6909, 6913, 6916, 6919, 6924, 6933, 6964, 6974, 6995,
        6996, 7001, 7006, 7011, 7012, 7056, 7067, 7090, 7094, 7111, 7115, 7123, 7131, 7136, 7148, 7150,
        7152, 7156, 7185, 7210, 7217, 7228, 7253, 7266, 7268, 7269, 7271, 7272, 7346, 7434, 7395, 7410,
        7495, 7505, 7516, 7517, 7523, 7537, 7549, 7602, 7616, 7618, 7664,
    ]},
    {"index": 1, "serverIndex": 2, "tab": 0, "name": "神觉水晶*40", "kind": "BatchMaterial", "cost": 40, "limit": 5, "tokenType": 0, "openDate": "2026-12-04", "grantType": 4, "grantId": 3092, "grantCount": 40, "simpleParams": "BatchMaterial,4:3092:40,45919"},
    {"index": 2, "serverIndex": 3, "tab": 0, "name": "拓星精华*20", "kind": "BatchMaterial", "cost": 45, "limit": 4, "tokenType": 0, "openDate": "2026-12-04", "grantType": 4, "grantId": 3194, "grantCount": 20, "simpleParams": "BatchMaterial,4:3194:20,45919"},
    {"index": 3, "serverIndex": 4, "tab": 0, "name": "神觉源灵*500", "kind": "BatchMaterial", "cost": 40, "limit": 6, "tokenType": 0, "openDate": "2026-12-04", "grantType": 4, "grantId": 3091, "grantCount": 500, "simpleParams": "BatchMaterial,4:3091:500,45919"},
    {"index": 4, "serverIndex": 5, "tab": 1, "name": "年费元魂任选礼包", "kind": "Material", "cost": 180, "limit": 1, "tokenType": 1, "openDate": "2025-12-11", "grantType": 139, "grantId": 20, "grantCount": 1, "simpleParams": "Material,139:20:1,45226,ValidAllAndGainWithMail"},
    {"index": 5, "serverIndex": 6, "tab": 1, "name": "微灵星元*5000", "kind": "Material", "cost": 35, "limit": 10, "tokenType": 1, "openDate": "2025-12-11", "grantType": 138, "grantId": 90, "grantCount": 5000, "simpleParams": "Material,138:90:5000,45226,ValidAllAndGainWithMail"},
    {"index": 6, "serverIndex": 7, "tab": 1, "name": "金豆*5000", "kind": "Material", "cost": 20, "limit": 12, "tokenType": 1, "openDate": "2025-12-11", "grantType": 8, "grantId": 33, "grantCount": 5000, "simpleParams": "Material,8:33:5000,45226,ValidAllAndGainWithMail"},
    {"index": 7, "serverIndex": 8, "tab": 1, "name": "聚星石*40", "kind": "Material", "cost": 20, "limit": 5, "tokenType": 1, "openDate": "2025-12-11", "grantType": 4, "grantId": 2076, "grantCount": 40, "simpleParams": "Material,4:2076:40,45226,ValidAllAndGainWithMail"},
    {"index": 8, "serverIndex": 9, "tab": 2, "name": "指定精灵装备1颗红星", "kind": "Strengthen", "comboType": "34", "cost": 200, "limit": 1, "tokenType": 2, "openDate": "2025-12-18", "simpleParams": "Choice,|CommonEnhancePrize,-1,1792,34,6471#6481#6486#6491#6496#6501#6506#6510#6558#6567#6575#6603#6618#6621#6639#6643#6658#6699#6718#6777#6782#6790#6802#6833#6853#6855#6861#6874#6913#6916#6919#6924#6933#6996#7001#7011#7012#7067#7090#7111#7131#7136#7152#7156#7185#7210#7217#7346#7434#7395#7410#7516#7523#7537#7549#7602#7618#7664#7683#7688|Material,138:90:20000,45919", "candidates": [
        6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6558, 6567, 6575, 6603, 6618, 6621, 6639, 6643,
        6658, 6699, 6718, 6777, 6782, 6790, 6802, 6833, 6853, 6855, 6861, 6874, 6913, 6916, 6919, 6924,
        6933, 6996, 7001, 7011, 7012, 7067, 7090, 7111, 7131, 7136, 7152, 7156, 7185, 7210, 7217, 7346,
        7434, 7395, 7410, 7516, 7523, 7537, 7549, 7602, 7618, 7664, 7683, 7688,
    ]},
    {"index": 9, "serverIndex": 10, "tab": 2, "name": "微灵星元*5000", "kind": "Material", "cost": 35, "limit": 10, "tokenType": 2, "openDate": "2025-12-18", "grantType": 138, "grantId": 90, "grantCount": 5000, "simpleParams": "Material,138:90:5000,45226,ValidAllAndGainWithMail"},
    {"index": 10, "serverIndex": 11, "tab": 2, "name": "神觉源灵*500", "kind": "Material", "cost": 35, "limit": 4, "tokenType": 2, "openDate": "2025-12-18", "grantType": 4, "grantId": 3091, "grantCount": 500, "simpleParams": "Material,4:3091:500,45226,ValidAllAndGainWithMail"},
    {"index": 11, "serverIndex": 12, "tab": 2, "name": "聚星石*40", "kind": "Material", "cost": 25, "limit": 5, "tokenType": 2, "openDate": "2025-12-18", "grantType": 4, "grantId": 2076, "grantCount": 40, "simpleParams": "Material,4:2076:40,45226,ValidAllAndGainWithMail"},
    {"index": 12, "serverIndex": 13, "tab": 3, "name": "指定年费神源兽任选1只", "kind": "Material", "cost": 180, "limit": 1, "tokenType": 3, "openDate": "2025-12-25", "grantType": 139, "grantId": 21, "grantCount": 1, "simpleParams": "Material,139:21:1,45226,ValidAllAndGainWithMail"},
    {"index": 13, "serverIndex": 14, "tab": 3, "name": "拓星精华*40", "kind": "Material", "cost": 45, "limit": 2, "tokenType": 3, "openDate": "2025-12-25", "grantType": 4, "grantId": 3194, "grantCount": 40, "simpleParams": "Material,4:3194:40,45226,ValidAllAndGainWithMail"},
    {"index": 14, "serverIndex": 15, "tab": 3, "name": "经验*1000000", "kind": "Material", "cost": 30, "limit": 4, "tokenType": 3, "openDate": "2025-12-25", "grantType": 140, "grantId": 1, "grantCount": 1000000, "simpleParams": "Material,140:1:1000000,45226,ValidAllAndGainWithMail"},
    {"index": 15, "serverIndex": 16, "tab": 3, "name": "聚星石*40", "kind": "Material", "cost": 20, "limit": 5, "tokenType": 3, "openDate": "2025-12-25", "grantType": 4, "grantId": 2076, "grantCount": 40, "simpleParams": "Material,4:2076:40,45226,ValidAllAndGainWithMail"},
]

# 年费团队送豪礼（活动页「缄默禁庭——年费团队送豪礼」）：
# ClientSA ACT_ID=5920，getInfo=1019_0 {ai:5920}，领取=1019_1；
# 每档消耗 2000 禁庭币，先开启（bi=index），再选择奖励领取（bi=100+index）。
# 年费团队送豪礼「希文豪礼2选1」精灵池（官方 QJFKConfig REWARD_CFG index=1/4 的 params 顺序）：
# 每行依次为 kind raceId 官方进化前置raceId列表(多个用逗号，PetGain 写 -) 名称（省略[灵初]前缀）。
# 顺序即 1019_1 的 ch（PetPool 选项 0 的池内索引），修改前必须与官方活动 JS 对齐。
QJFK_PET_POOL_RAW = """
PetOpen 6547 5257 千金铸运·金玉
PetOpen 6686 5322 紫宸华绶·菲娜娜
PetOpen 6694 5317 玄黑生暗·伊西多
PetOpen 6789 5387 因缘自渡·满月
PetOpen 6799 5633 成仁烛烬·坎德尔
PetOpen 6995 5288 长生济世·药郎
PetOpen 7006 5264 造赋王者·以撒
PetOpen 7056 5763 眠月王者·诺雅
PetOpen 7094 5394 壮志承运·青云
PetOpen 7150 4610 残像美神·玻丽娅
PetOpen 7228 5983 鸣戾惊雷·噩礼丝
PetOpen 7253 6017 幻彩画境·缪斯
PetOpen 7266 6372 奇迹光衍·诺亚
PetOpen 7268 6454 奇迹黯影·修尔
PetOpen 7269 6453 奇迹炽煌·龙炎
PetOpen 7271 6456 奇迹星枢·帝释天
PetOpen 7272 6449 奇迹繁森·阿瑞斯
PetOpen 7495 5801 辰光星钥·启
PetOpen 6481 4498 岩风荒原·泰德
PetOpen 6496 5549 追梦引航·王者
PetOpen 6558 5460 铁舰烽巡·希罗德
PetOpen 6567 5360 炽狱狂神·龙炎
PetOpen 6603 5468 苍啸八荒·天蛮王
PetOpen 6618 5874 堕王残冕·阿洛伊斯
PetOpen 6643 5516 云娲霞身·女娲
PetOpen 6658 5474 星冕圣王·帝释天
PetOpen 6699 4830 创界守域·界皇
PetOpen 6718 4368 寂暗神终·尤列尔
PetOpen 6777 5313 造物铸生·以撒
PetGain 6782 - 魅影惑心·曼陀罗
PetOpen 6790 5517 苍芜灵王·阿瑞斯
PetOpen 6833 5251 澄辉龙魂·光明王
PetOpen 6853 5235 曜冥圣魔·大天使
PetOpen 6855 4813 正序执律·秩序
PetOpen 6861 5131 光照圣辉·元皇
PetOpen 6874 5201 时朔天神·诺亚
PetOpen 6913 5914 寂夜御影·月影王
PetOpen 6919 5190 魔噬血战·冥皇
PetOpen 6924 5933 弑灭魔神·修尔
PetOpen 6996 5299 继承嫡光·以世
PetOpen 7001 5289 终答学神·帝一鸣
PetGain 7011 - 玄秘洞微·玄皇
PetOpen 7012 4383 神昼光冕·拉斐尔
PetOpen 7067 5725 薄暮夙夜·末炎
PetOpen 7090 5748 破晓魔王·莉莉丝
PetOpen 7131 4466 赤妖劫火·御神
PetOpen 7136 5397 炽心莲座·末炎
PetOpen 7152 4468 黯轨巡弋·帝释天
PetOpen 7185 5539 御命神冕·梵天
PetGain 7210 - 迷心咏叹·香颂
PetOpen 7217 5512 森域灵汐·卡雅
PetOpen 7434 5645 神剑重锋·龙神
PetGain 7602 - 赤曜烈阳·龙君焰
PetOpen 6471 5526 圣佑御魂·暗黑
PetOpen 6486 5541 极睿知渊·哆啦
PetOpen 6491 5545 烬狂炽勇·热血
PetOpen 6501 5559 圣洁安愈·爱心
PetOpen 6506 5534 坚毅磐心·炼金
PetOpen 6510 5555 超凡无双·超能
PetOpen 6575 5440 谋定千算·诸葛亮
PetOpen 6621 5416 破竹武圣·熊猫
PetOpen 6802 5258 诛恶神雷·星格
PetOpen 6916 5918 大漠沙海·洛萨
PetOpen 6933 5923 拾光闲庭·伊丽莎白
PetOpen 7111 6050 芙蓉国色·大乔
PetOpen 7156 6009 甜心焦点·茜茜
PetOpen 7395 4344 执辉圣骑士·白起
PetOpen 7410 5807 圣翎启世·夕
PetOpen 7516 5315 五行御玄·乾坤
PetOpen 7537 5358 圣空镇世·斗战胜佛
PetOpen 7549 5986 血烬堕天·路西法
PetOpen 7618 5974 梦蝶华舞·潘多拉
PetOpen 7688 5886 万圣奇境·卡拉
"""

QJFK_ACT_ID = 5920

QJFK_MATERIAL_NAMES = {
    "140:1": "经验", "4:3091": "神觉源灵", "4:2078": "聚星精华",
    "4:1384": "经验元魂", "4:2076": "聚星石",
}

# 官方 QJFKConfig.PUT_RACE_IDS_0：两档 Strengthen 自选奖励允许选择的精灵 raceId。
QJFK_PUT_RACE_IDS = [
    6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6558, 6567, 6575, 6603,
    6618, 6621, 6623, 6631, 6639, 6643, 6658, 6699, 6718, 6777, 6782, 6790,
    6802, 6809, 6821, 6833, 6853, 6855, 6861, 6874, 6890, 6898, 6909, 6913,
    6916, 6919, 6924, 6933, 6964, 6974, 6996, 7001, 7006, 7011, 7012, 7056,
    7067, 7090, 7111, 7115, 7123, 7131, 7136, 7148, 7152, 7156, 7185, 7210,
    7217, 7268, 7269, 7271, 7272, 7346, 7434, 7395, 7410, 7495, 7516, 7517,
    7523, 7537, 7549, 7602, 7616, 7618, 7688,
]

# 回归豪礼 TAB5 收集奖励（1039_2_*）当前账号档位 lv=4 的阈值与奖励。
REBACK_COLLECT_RULES = {
    4: [
        {"index": 0, "need": 30, "desc": "经验*10000000"},
        {"index": 1, "need": 60, "desc": "金币*240000"},
        {"index": 2, "need": 90, "desc": "元魂觉醒碎片*200"},
        {"index": 3, "need": 120, "desc": "源兽经验*9000"},
        {"index": 4, "need": 150, "desc": "聚星石*400"},
        {"index": 5, "need": 180, "desc": "金豆*100000"},
        {"index": 6, "need": 210, "desc": "源兽碎片*200"},
        {"index": 7, "need": 240, "desc": "星神经验*200000"},
        {"index": 8, "need": 270, "desc": "元魂经验*800"},
        {"index": 9, "need": 300, "desc": "源兽碎片*200"},
        {"index": 10, "need": 330, "desc": "神觉水晶*150"},
        {"index": 11, "need": 360, "desc": "聚星精华*150"},
        {"index": 12, "need": 390, "desc": "聚星结晶*200"},
        {"index": 13, "need": 420, "desc": "拓星精华*50"},
        {"index": 14, "need": 450, "desc": "金币*240000"},
        {"index": 15, "need": 480, "desc": "源兽碎片*200"},
    ],
}

# 回归豪礼 TAB1 回忆奖励（1039_5_*）当前账号档位 lv=4 的官方配置。
REBACK_MEMORY_RULES = {
    4: [
        {"index": 0, "rewardDesc": "金币×200000、微灵星元×90000、经验元魂×750"},
        {"index": 1, "rewardDesc": "金豆×100000、神觉源灵×9000、神觉水晶×400"},
        {"index": 2, "rewardDesc": "经验×5000000、微灵星元×45000、聚星石×400"},
        {"index": 3, "rewardDesc": "潜能果×400、元魂觉醒碎片×90、聚星精华×250、拓星精华×50"},
        {"index": 4, "rewardDesc": "金币×200000、经验元魂×300、聚星精华×250、神觉水晶×150"},
    ],
}

# 回归豪礼 TAB4 每日任务（1039_3_*）当前账号档位 lv=4 的官方配置：
# 每种任务类型一组逐步递增目标，奖励为回归养成币 / 回归精灵币。
REBACK_TASK_LV4_TYPES = [
    {"type": 0, "name": "登录", "unit": "天", "first": 1, "step": 1, "count": 14, "reward": "1:100#2:66"},
    {"type": 1, "name": "参与农场", "unit": "次", "first": 2, "step": 2, "count": 14, "reward": "1:100#2:66"},
    {"type": 2, "name": "参与源兽之门", "unit": "次", "first": 2, "step": 2, "count": 14, "reward": "1:100#2:66"},
    {"type": 3, "name": "参与缤纷树", "unit": "次", "first": 2, "step": 2, "count": 14, "reward": "1:100#2:66"},
    {"type": 4, "name": "参与星轮探险", "unit": "次", "first": 2, "step": 2, "count": 14, "reward": "1:100#2:66"},
    {"type": 5, "name": "获得竞技金币", "unit": "个", "first": 150, "step": 150, "count": 14, "reward": "1:100#2:66"},
    {"type": 6, "name": "获得排位奖章", "unit": "个", "first": 120, "step": 120, "count": 20, "reward": "1:65#2:45"},
    {"type": 7, "name": "获得联盟个人贡献币", "unit": "个", "first": 600, "step": 600, "count": 20, "reward": "1:65#2:45"},
    {"type": 8, "name": "获得奇星碎片", "unit": "个", "first": 25, "step": 25, "count": 20, "reward": "1:65#2:45"},
    {"type": 9, "name": "获得永恒战勋", "unit": "个", "first": 100, "step": 100, "count": 20, "reward": "1:65#2:45"},
]

# 回归豪礼 TAB3 抽皮肤（20260626 r2026tab3lotteryskin，lv=4）静态配置：
# 1039_1_0 查询 / 1039_1_1 抽奖（消耗 20 代币/次） / 1039_1_2 皮肤任选大奖 / 1039_1_3 进度奖励领取。
REBACK_SKIN_LV4 = 4
REBACK_SKIN_DRAW_COST = 20
REBACK_SKIN_BIG_PRIZE_INDEX = 0
REBACK_SKIN_BIG_PRIZE_PITY = 1300
REBACK_SKIN_BIG_PRIZE_LIMIT = 1
REBACK_SKIN_BIG_PRIZE_OPTIONS = [
    {"index": 0, "kind": "PetSkin", "id": 6825, "name": "中二少年·无敌"},
    {"index": 1, "kind": "PetSkin", "id": 6475, "name": "长夜观星·暗黑"},
    {"index": 2, "kind": "PetSkin", "id": 7002, "name": "绝数奥赛·帝一鸣"},
    {"index": 3, "kind": "PetSkin", "id": 7153, "name": "漫城夜行·帝释天"},
    {"index": 4, "kind": "PetSkin", "id": 7071, "name": "重装舰姬·末炎"},
    {"index": 5, "kind": "PetSkin", "id": 6854, "name": "恶魔公爵·大天使"},
    {"index": 6, "kind": "PetSkin", "id": 7186, "name": "笔落生花·梵天"},
    {"index": 7, "kind": "PetSkin", "id": 6571, "name": "极速狂飙·龙炎"},
    {"index": 8, "kind": "PetSkin", "id": 6997, "name": "曜夜花火·以世"},
    {"index": 9, "kind": "PetSkin", "id": 4046, "name": "勿忘花期·弥梦离"},
    {"index": 10, "kind": "PetSkin", "id": 5673, "name": "向日金橙·诺亚"},
    {"index": 11, "kind": "PetSkin", "id": 6869, "name": "P92·正理"},
    {"index": 12, "kind": "PetSkin", "id": 6503, "name": "甜点时间·爱心"},
    {"index": 13, "kind": "PetSkin", "id": 3004, "name": "游戏王·诺亚"},
    {"index": 14, "kind": "PetSkin", "id": 3003, "name": "游戏王·修尔"},
    {"index": 15, "kind": "Material", "id": 3063, "num": 100, "name": "皮肤碎片*100"},
]
REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS = [
    7272, 7271, 7269, 7268, 7266, 7217, 7210, 7185, 7152, 7150, 7148, 7136, 7123, 7115, 7094, 7090,
    7067, 7012, 7006, 7001, 6996, 6995, 6974, 6964, 6924, 6913, 6909, 6898, 6890, 6874, 6855, 6833,
    6821, 6809, 6799, 6790, 6789, 6782, 6777, 6718, 6658, 6643, 6631, 6623, 6618, 6603, 6567, 6558,
    6547, 6510, 6506, 6501, 6496, 6491, 6486, 6481, 6471,
]
REBACK_SKIN_STRENGTHEN_COMBO = "83"
REBACK_SKIN_COMPENSATION_MATERIAL = "4:2078:50"
REBACK_SKIN_STRENGTHEN_OPTIONS = [
    {"option": 0, "kind": "StrengthenCombo", "combo": REBACK_SKIN_STRENGTHEN_COMBO,
     "name": "放入精灵激活专属星迹", "raceIds": REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS},
    {"option": 1, "kind": "Material", "material": REBACK_SKIN_COMPENSATION_MATERIAL, "name": "聚星精华*50"},
]
REBACK_SKIN_NICKNAME_OPTIONS = [
    {"option": 0, "kind": "Material", "material": "128:46:1", "name": "昵称卡#46"},
    {"option": 1, "kind": "Material", "material": "128:2:1", "name": "林踪传奇昵称卡"},
]
REBACK_SKIN_PROGRESS_RULES_LV4 = [
    {"index": 0, "desc": "昵称卡2选1", "need": 340, "kind": "choice", "choiceType": "nickname",
     "options": REBACK_SKIN_NICKNAME_OPTIONS},
    {"index": 1, "desc": "放入精灵激活专属星迹", "need": 680, "kind": "choice", "choiceType": "strengthenCombo",
     "combo": REBACK_SKIN_STRENGTHEN_COMBO, "options": REBACK_SKIN_STRENGTHEN_OPTIONS},
    {"index": 2, "desc": "放入精灵激活专属星迹", "need": 1020, "kind": "choice", "choiceType": "strengthenCombo",
     "combo": REBACK_SKIN_STRENGTHEN_COMBO, "options": REBACK_SKIN_STRENGTHEN_OPTIONS},
    {"index": 3, "desc": "放入精灵激活专属星迹", "need": 1360, "kind": "choice", "choiceType": "strengthenCombo",
     "combo": REBACK_SKIN_STRENGTHEN_COMBO, "options": REBACK_SKIN_STRENGTHEN_OPTIONS},
    {"index": 4, "desc": "元魂经验*1200", "need": 1700, "kind": "fixed"},
    {"index": 5, "desc": "放入精灵激活专属星迹", "need": 2040, "kind": "choice", "choiceType": "strengthenCombo",
     "combo": REBACK_SKIN_STRENGTHEN_COMBO, "options": REBACK_SKIN_STRENGTHEN_OPTIONS},
    {"index": 6, "desc": "拓星精华*50", "need": 2380, "kind": "fixed"},
    {"index": 7, "desc": "放入精灵激活专属星迹", "need": 2800, "kind": "choice", "choiceType": "strengthenCombo",
     "combo": REBACK_SKIN_STRENGTHEN_COMBO, "options": REBACK_SKIN_STRENGTHEN_OPTIONS},
]

XNB_PASS_ACT_ID = 5924
XNB_PASS_SUB_ACT_ID = 5925
XNB_PASS_MAX_PROGRESS = 3000
XNB_PASS_NAMES = {
    '4:731': '100万经验果',
    '4:1098': '潜能果',
    '4:1359': '源兽碎片',
    '4:1384': '经验元魂',
    '4:1389': '元魂觉醒碎片',
    '4:1391': '希望之神元魂',
    '4:1401': '正理元魂',
    '4:1404': '双生元魂',
    '4:1406': '秩序元魂',
    '4:1408': '终湮神元魂',
    '4:1410': '极元魂',
    '4:1412': '艾希元魂',
    '4:1414': '蜜蕊可元魂',
    '4:1415': '雷女元魂',
    '4:1419': '安元魂',
    '4:1422': '归墟噬神元魂',
    '4:1424': '盖西瑞元魂',
    '4:1425': '黛安娜元魂',
    '4:1426': '璨金之王元魂',
    '4:1428': '但丁元魂',
    '4:1432': '命运神元魂',
    '4:1433': '乐律之神元魂',
    '4:1434': '尼莫妮元魂',
    '4:1437': '小亚咪元魂',
    '4:1438': '虚构之神元魂',
    '4:1439': '勇者小队元魂',
    '4:1440': '不灭末日元魂',
    '4:1442': '死令元魂',
    '4:1443': '瑟柏娜元魂',
    '4:1445': '戒神小队元魂',
    '4:1448': '七虹御龙元魂',
    '4:2076': '聚星石',
    '4:2080': '雷女精华',
    '4:2084': '正理精华',
    '4:2085': '希望精华',
    '4:2092': '安精华',
    '4:2093': '弥娅精华',
    '4:2097': '薄伽丘精华',
    '4:2099': '记忆精华',
    '4:2100': '路因加德精华',
    '4:2103': '盖西瑞精华',
    '4:2105': '极精华',
    '4:2107': '黛安娜精华',
    '4:2108': '秩序精华',
    '4:2109': '璨金精华',
    '4:2110': '双生精华',
    '4:2113': '星绛精华',
    '4:2116': '未来精华',
    '4:2117': '维蕾塔精华',
    '4:2118': '艾希精华',
    '4:2119': '但丁精华',
    '4:2121': '蜜蕊可精华',
    '4:2124': '命运精华',
    '4:2125': '音织精华',
    '4:2126': '尼莫妮精华',
    '4:2128': '龙尊圣主精华',
    '4:2129': '亚咪精华',
    '4:2130': '虚构之神精华',
    '4:2131': '勇者小队精华',
    '4:2132': '不灭末日精华',
    '4:2134': '死令精华',
    '4:2135': '瑟柏娜精华',
    '4:2137': '戒神小队精华',
    '4:2140': '七虹御龙精华',
    '4:3063': '皮肤碎片',
    '4:3091': '神觉源灵',
    '4:3092': '神觉水晶',
    '8:1': '金币',
    '8:33': '金豆',
    '138:90': '微灵星元',
}
XNB_PASS_TASKS = [
    {'index': 0, 'id': 1, 'name': '每日登录', 'desc': '每日登录可使小诺前进125米', 'active': 125, 'maxDaily': 1, 'maxWeekly': 0, 'maxTotal': 0},
    {'index': 1, 'id': 2, 'name': '每日签到领红钻', 'desc': '每领取一次红钻可使小诺前进125米', 'active': 125, 'maxDaily': 1, 'maxWeekly': 0, 'maxTotal': 0},
    {'index': 2, 'id': 3, 'name': 'VIP周礼包', 'desc': '每领取一次VIP周礼包可使小诺前进250米', 'active': 250, 'maxDaily': 1, 'maxWeekly': 1, 'maxTotal': 0},
]
XNB_PASS_FREE_RAW = [
    (1, 'Material', '8:1:40000'),
    (2, 'Material', '4:731:1'),
    (3, 'Material', '138:90:8000'),
    (4, 'Material', '4:3091:400'),
    (5, 'Material', '4:1384:40'),
    (6, 'Material', '8:33:4000'),
    (7, 'Material', '4:2076:50'),
    (8, 'Material', '8:1:40000'),
    (9, 'Material', '4:3092:40'),
    (10, 'Material', '4:3063:20'),
    (11, 'Material', '8:1:40000'),
    (12, 'Material', '4:731:1'),
    (13, 'Material', '138:90:8000'),
    (14, 'Material', '4:3091:400'),
    (15, 'Material', '4:1384:40'),
    (16, 'Material', '8:33:4000'),
    (17, 'Material', '4:2076:50'),
    (18, 'Material', '8:1:40000'),
    (19, 'Material', '4:3092:40'),
    (20, 'Material', '4:3063:20'),
    (21, 'Material', '8:1:40000'),
    (22, 'Material', '4:731:1'),
    (23, 'Material', '138:90:8000'),
    (24, 'Material', '4:3091:400'),
    (25, 'Material', '4:1384:40'),
    (26, 'Material', '8:33:4000'),
    (27, 'Material', '4:2076:50'),
    (28, 'Material', '8:1:40000'),
    (29, 'Material', '4:3092:40'),
    (30, 'Strengthen', '92', '4:1359:38', [6471, 6481, 6486, 6491, 6496, 6501, 6506, 6510, 6553, 6558, 6567, 6575, 6603, 6618, 6621, 6623, 6631, 6639, 6643, 6645, 6658, 6699, 6718, 6777, 6782, 6790, 6802, 6809, 6821, 6833, 6840, 6847, 6853, 6855, 6861, 6874, 6890, 6898, 6909, 6913, 6916, 6919, 6924, 6933, 6964, 6974, 6996, 7001, 7011, 7012, 7028, 7042, 7056, 7067, 7090, 7111, 7115, 7123, 7131, 7134, 7136, 7148, 7152, 7156, 7170, 7185, 7210, 7217, 7225, 7257, 7266, 7268, 7269, 7271, 7272, 7346, 7434, 7395, 7397, 7410, 7447, 7471, 7516, 7517, 7523, 7537, 7549, 7552, 7560, 7602, 7616, 7618, 7664, 5237, 5261, 5291, 5306, 5307, 5388, 5367, 5395, 5412, 5430, 5466, 5513, 5524, 5553, 5675, 5757, 5767, 5773, 5780, 5792, 5810, 5864, 5873, 5930, 5931, 5966, 5967, 5987, 6024, 6220, 6225, 6312, 6360, 6457, 6469]),
]
XNB_PASS_PAID_RAW = [
    (1, 'Choice', ['24:51:1', '24:106:1', '24:105:1', '24:103:1', '24:108:1', '24:54:1', '24:56:1', '24:57:1', '24:59:1', '24:64:1', '24:71:1', '24:74:1', '24:77:1', '24:79:1', '24:80:1', '24:81:1', '24:83:1', '24:85:1', '24:89:1', '24:91:1', '24:90:1', '24:92:1', '24:87:1', '24:97:1', '24:100:1', '24:96:1', '24:102:1', '24:98:1', '24:101:1', '24:111:1']),
    (2, 'Material', '4:1359:2'),
    (3, 'Material', '4:1389:2'),
    (4, 'Material', '4:1359:2'),
    (5, 'Material', '4:1389:2'),
    (6, 'Material', '4:1359:2'),
    (7, 'Material', '4:1389:2'),
    (8, 'Material', '4:1359:2'),
    (9, 'Material', '4:1389:2'),
    (10, 'Choice', ['4:2080:70', '4:2084:70', '4:2092:70', '4:2099:70', '4:2103:70', '4:2105:70', '4:2109:70', '4:2113:70', '4:2116:70', '4:2108:70', '4:2110:70', '4:2117:70', '4:2118:70', '4:2125:70', '4:2093:70', '4:2128:70', '4:2129:70', '4:2131:70', '4:2085:70', '4:2121:70', '4:2107:70', '4:2119:70', '4:2126:70', '4:2132:70', '4:2137:70', '4:2100:70', '4:2097:70', '4:2124:70', '4:2130:70', '4:2134:70', '4:2135:70', '4:2140:70']),
    (11, 'Material', '4:1359:2'),
    (12, 'Material', '4:1389:2'),
    (13, 'Material', '4:1359:2'),
    (14, 'Material', '4:1389:2'),
    (15, 'Material', '4:1359:2'),
    (16, 'Material', '4:1389:2'),
    (17, 'Material', '4:1359:2'),
    (18, 'Material', '4:1389:2'),
    (19, 'Material', '4:1359:2'),
    (20, 'Choice', ['4:1391:1', '4:1401:1', '4:1404:1', '4:1406:1', '4:1408:1', '4:1410:1', '4:1412:1', '4:1414:1', '4:1415:1', '4:1419:1', '4:1424:1', '4:1426:1', '4:1433:1', '4:1422:1', '4:1437:1', '4:1439:1', '4:1425:1', '4:1432:1', '4:1428:1', '4:1434:1', '4:1438:1', '4:1440:1', '4:1445:1', '4:1442:1', '4:1443:1', '4:1448:1']),
    (21, 'Material', '4:1359:2'),
    (22, 'Material', '4:1389:2'),
    (23, 'Material', '4:1359:2'),
    (24, 'Material', '4:1389:2'),
    (25, 'Material', '4:1359:2'),
    (26, 'Material', '4:1389:2'),
    (27, 'Material', '4:1359:2'),
    (28, 'Material', '4:1389:2'),
    (29, 'Material', '4:1359:2'),
    (30, 'ChoiceCompensate', ['5453', '5464', '5467', '120:200069:2']),
]

# 奥奇之星（排位之星 / 永恒之星等）协议与官方配置（2026-12-24 H5 静态资源
# js/activities/20260327/aoqistarrank.js，活动 1008_20260327_aqs；配置含 1..43 期）。
AQSTAR_GET_INFO_CMD = "1008_20260327_aqs_0"
AQSTAR_GET_PRIZE_CMD = "1008_20260327_aqs_1"
AQSTAR_GET_TREASURE_CMD = "1008_20260327_aqs_2"
AQSTAR_CONFIG = {1: {'name': '竞技之星',
     'rankName': '竞技场',
     'scoreName': '当前积分',
     'countName': '分',
     'boxStep': 10000,
     'boxLimit': 20,
     'progress': [(1, 1500, '经验元魂*50'), (2, 4500, '元魂觉醒碎片*5'), (3, 9000, '奇星碎片*20'), (4, 13500, '经验元魂*50'),
                  (5, 18000, '元魂觉醒碎片*5'), (6, 24000, '奇星碎片*20'), (7, 30000, '经验元魂*50'), (8, 36000, '元魂觉醒碎片*10'),
                  (9, 42000, '奇星碎片*20'), (10, 48000, '经验元魂*100'), (11, 54000, '元魂觉醒碎片*10'), (12, 60000, '奇星碎片*20')]},
 2: {'name': '排位之星',
     'rankName': '排位赛',
     'scoreName': '当前次数',
     'countName': '次',
     'boxStep': 2,
     'boxLimit': 20,
     'progress': [(1, 1, '聚星石*20'), (2, 2, '聚星精华*10'), (3, 3, '奇星碎片*50'), (4, 4, '聚星石*20'), (5, 5, '聚星精华*10'),
                  (6, 6, '奇星碎片*50'), (7, 7, '聚星石*20'), (8, 8, '聚星精华*10'), (9, 10, '奇星碎片*50'), (10, 12, '聚星石*20'),
                  (11, 14, '聚星精华*10'), (12, 16, '奇星碎片*60')]},
 3: {'name': '战力之星',
     'rankName': '战斗力',
     'scoreName': '当前积分',
     'countName': '分',
     'boxStep': 10000,
     'boxLimit': 20,
     'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                  (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                  (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                  (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                  (16, 130000, '奇星碎片*90')]},
 4: {'name': '战场之星',
     'rankName': '永恒战场',
     'scoreName': '当前积分',
     'countName': '分',
     'boxStep': 73500000,
     'boxLimit': 20,
     'progress': [(1, 2000000, '金币*10000'), (2, 10000000, '微灵星元*5000'), (3, 30000000, '奇星碎片*50'),
                  (4, 40000000, '金币*10000'), (5, 50000000, '微灵星元*5000'), (6, 60000000, '奇星碎片*50'),
                  (7, 80000000, '金币*20000'), (8, 100000000, '微灵星元*5000'), (9, 120000000, '奇星碎片*50'),
                  (10, 140000000, '金币*20000'), (11, 160000000, '微灵星元*5000'), (12, 180000000, '奇星碎片*60')]},
 5: {'name': '斗技之星',
     'rankName': '全民斗技',
     'scoreName': '战斗场次',
     'countName': '次',
     'boxStep': 2,
     'boxLimit': 20,
     'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                  (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'), (10, 12, '10万经验果*5'),
                  (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 6: {'name': '送花之星',
     'rankName': '送花',
     'scoreName': '当前积分',
     'countName': '分',
     'boxStep': 900,
     'boxLimit': 20,
     'progress': [(1, 100, '奇星碎片*50'), (2, 200, '金币*10000'), (3, 400, '经验元魂*20'), (4, 700, '奇星碎片*50'),
                  (5, 1000, '金币*10000'), (6, 1500, '经验元魂*20'), (7, 2000, '奇星碎片*50'), (8, 2500, '金币*10000'),
                  (9, 3000, '经验元魂*20'), (10, 4000, '奇星碎片*60'), (11, 5000, '金币*10000'), (12, 6000, '奇星徽章*5')]},
 7: {'name': '竞技之星',
     'rankName': '竞技场',
     'scoreName': '战斗场次',
     'countName': '次',
     'boxStep': 2,
     'boxLimit': 20,
     'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                  (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'), (10, 24, '经验元魂*40'),
                  (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 8: {'name': '排位之星',
     'rankName': '排位赛',
     'scoreName': '战斗场次',
     'countName': '次',
     'boxStep': 2,
     'boxLimit': 20,
     'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                  (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                  (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 9: {'name': '战力之星',
     'rankName': '战斗力',
     'scoreName': '当前积分',
     'countName': '分',
     'boxStep': 10000,
     'boxLimit': 20,
     'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                  (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                  (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                  (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                  (16, 130000, '奇星碎片*90')]},
 10: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 11: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 100000, '金币*10000'), (2, 20000000, '微灵星元*5000'), (3, 60000000, '奇星碎片*50'),
                   (4, 120000000, '金币*10000'), (5, 200000000, '微灵星元*5000'), (6, 280000000, '奇星碎片*50'),
                   (7, 320000000, '金币*20000'), (8, 360000000, '微灵星元*5000'), (9, 400000000, '奇星碎片*50'),
                   (10, 500000000, '金币*20000'), (11, 600000000, '微灵星元*5000'), (12, 700000000, '奇星碎片*60')]},
 12: {'name': '竞技之星',
      'rankName': '竞技场',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                   (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'),
                   (10, 24, '经验元魂*40'), (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 13: {'name': '排位之星',
      'rankName': '排位赛',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                   (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                   (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 14: {'name': '战力之星',
      'rankName': '战斗力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 10000,
      'boxLimit': 20,
      'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                   (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                   (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                   (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                   (16, 130000, '奇星碎片*90')]},
 15: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 16: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 200000, '金币*10000'), (2, 80000000, '微灵星元*5000'), (3, 160000000, '奇星碎片*50'),
                   (4, 220000000, '金币*10000'), (5, 300000000, '微灵星元*5000'), (6, 380000000, '奇星碎片*50'),
                   (7, 420000000, '金币*20000'), (8, 460000000, '微灵星元*5000'), (9, 500000000, '奇星碎片*50'),
                   (10, 600000000, '金币*20000'), (11, 700000000, '微灵星元*5000'), (12, 850000000, '奇星碎片*60')]},
 17: {'name': '竞技之星',
      'rankName': '竞技场',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                   (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'),
                   (10, 24, '经验元魂*40'), (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 18: {'name': '排位之星',
      'rankName': '排位赛',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                   (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                   (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 19: {'name': '战力之星',
      'rankName': '战斗力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 10000,
      'boxLimit': 20,
      'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                   (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                   (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                   (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                   (16, 130000, '奇星碎片*90')]},
 20: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 21: {'name': '魅力之星',
      'rankName': '魅力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 900,
      'boxLimit': 20,
      'progress': [(1, 50, '奇星碎片*25'), (2, 100, '金币*10000'), (3, 250, '经验元魂*20'), (4, 500, '奇星碎片*25'),
                   (5, 750, '金币*10000'), (6, 1000, '经验元魂*20'), (7, 1200, '奇星碎片*25'), (8, 1500, '金币*10000'),
                   (9, 2000, '经验元魂*20'), (10, 2500, '奇星碎片*30'), (11, 3000, '金币*10000'), (12, 4000, '服装单件')]},
 22: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 200000, '金币*10000'), (2, 80000000, '微灵星元*5000'), (3, 160000000, '奇星碎片*50'),
                   (4, 220000000, '金币*10000'), (5, 300000000, '微灵星元*5000'), (6, 380000000, '奇星碎片*50'),
                   (7, 420000000, '金币*20000'), (8, 460000000, '微灵星元*5000'), (9, 500000000, '奇星碎片*50'),
                   (10, 600000000, '金币*20000'), (11, 700000000, '微灵星元*5000'), (12, 850000000, '奇星碎片*60')]},
 23: {'name': '送花之星',
      'rankName': '送花',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 900,
      'boxLimit': 20,
      'progress': [(1, 100, '奇星碎片*25'), (2, 200, '金币*10000'), (3, 400, '经验元魂*20'), (4, 700, '奇星碎片*25'),
                   (5, 1000, '金币*10000'), (6, 1500, '经验元魂*20'), (7, 2000, '奇星碎片*25'), (8, 2500, '金币*10000'),
                   (9, 3000, '经验元魂*20'), (10, 4000, '奇星碎片*30'), (11, 5000, '金币*10000'), (12, 6000, '服装单件')]},
 24: {'name': '竞技之星',
      'rankName': '竞技场',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                   (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'),
                   (10, 24, '经验元魂*40'), (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 25: {'name': '排位之星',
      'rankName': '排位赛',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                   (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                   (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 26: {'name': '战力之星',
      'rankName': '战斗力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 10000,
      'boxLimit': 20,
      'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                   (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                   (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                   (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                   (16, 130000, '奇星碎片*90')]},
 27: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 28: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 200000, '金币*10000'), (2, 80000000, '微灵星元*5000'), (3, 160000000, '奇星碎片*50'),
                   (4, 220000000, '金币*10000'), (5, 300000000, '微灵星元*5000'), (6, 380000000, '奇星碎片*50'),
                   (7, 420000000, '金币*20000'), (8, 460000000, '微灵星元*5000'), (9, 500000000, '奇星碎片*50'),
                   (10, 600000000, '金币*20000'), (11, 700000000, '微灵星元*5000'), (12, 850000000, '奇星碎片*60')]},
 29: {'name': '竞技之星',
      'rankName': '竞技场',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                   (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'),
                   (10, 24, '经验元魂*40'), (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 30: {'name': '排位之星',
      'rankName': '排位赛',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                   (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                   (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 31: {'name': '战力之星',
      'rankName': '战斗力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 10000,
      'boxLimit': 20,
      'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                   (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                   (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                   (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                   (16, 130000, '奇星碎片*90')]},
 32: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 33: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 200000, '金币*10000'), (2, 80000000, '微灵星元*5000'), (3, 160000000, '奇星碎片*50'),
                   (4, 220000000, '金币*10000'), (5, 260000000, '微灵星元*5000'), (6, 300000000, '奇星碎片*50'),
                   (7, 350000000, '金币*20000'), (8, 380000000, '微灵星元*5000'), (9, 400000000, '奇星碎片*50'),
                   (10, 420000000, '金币*20000'), (11, 460000000, '微灵星元*5000'), (12, 500000000, '奇星碎片*60')]},
 34: {'name': '竞技之星',
      'rankName': '竞技场',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                   (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'),
                   (10, 24, '经验元魂*40'), (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 35: {'name': '排位之星',
      'rankName': '排位赛',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                   (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                   (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 36: {'name': '战力之星',
      'rankName': '战斗力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 10000,
      'boxLimit': 20,
      'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                   (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                   (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                   (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                   (16, 130000, '奇星碎片*90')]},
 37: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 38: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 200000, '金币*10000'), (2, 80000000, '微灵星元*5000'), (3, 160000000, '奇星碎片*50'),
                   (4, 220000000, '金币*10000'), (5, 260000000, '微灵星元*5000'), (6, 300000000, '奇星碎片*50'),
                   (7, 350000000, '金币*20000'), (8, 380000000, '微灵星元*5000'), (9, 400000000, '奇星碎片*50'),
                   (10, 420000000, '金币*20000'), (11, 460000000, '微灵星元*5000'), (12, 500000000, '奇星碎片*60')]},
 39: {'name': '竞技之星',
      'rankName': '竞技场',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 4, '经验元魂*40'), (3, 6, '元魂觉醒碎片*4'), (4, 8, '经验元魂*40'), (5, 10, '元魂觉醒碎片*4'),
                   (6, 12, '经验元魂*40'), (7, 14, '元魂觉醒碎片*4'), (8, 16, '经验元魂*40'), (9, 20, '元魂觉醒碎片*4'),
                   (10, 24, '经验元魂*40'), (11, 28, '元魂觉醒碎片*4'), (12, 32, '奇星徽章*5')]},
 40: {'name': '排位之星',
      'rankName': '排位赛',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '聚星精华*8'), (3, 3, '聚星石*15'), (4, 4, '聚星精华*8'), (5, 5, '聚星石*15'),
                   (6, 6, '聚星精华*8'), (7, 7, '聚星石*15'), (8, 8, '聚星精华*8'), (9, 10, '聚星石*15'), (10, 12, '聚星精华*8'),
                   (11, 14, '聚星石*15'), (12, 16, '奇星徽章*5')]},
 41: {'name': '战力之星',
      'rankName': '战斗力',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 10000,
      'boxLimit': 20,
      'progress': [(1, 5000, '微灵星元*10000'), (2, 10000, '神觉源灵*800'), (3, 15000, '聚星精华*15'), (4, 20000, '奇星碎片*75'),
                   (5, 25000, '微灵星元*10000'), (6, 30000, '神觉源灵*800'), (7, 40000, '聚星精华*15'), (8, 50000, '奇星碎片*75'),
                   (9, 60000, '微灵星元*10000'), (10, 70000, '神觉源灵*800'), (11, 80000, '聚星精华*15'), (12, 90000, '奇星碎片*75'),
                   (13, 100000, '微灵星元*10000'), (14, 110000, '神觉源灵*800'), (15, 120000, '聚星精华*15'),
                   (16, 130000, '奇星碎片*90')]},
 42: {'name': '斗技之星',
      'rankName': '全民斗技',
      'scoreName': '战斗场次',
      'countName': '次',
      'boxStep': 2,
      'boxLimit': 20,
      'progress': [(1, 1, '奇星碎片*210'), (2, 2, '10万经验果*5'), (3, 3, '神觉源灵*400'), (4, 4, '10万经验果*5'), (5, 5, '神觉源灵*400'),
                   (6, 6, '10万经验果*5'), (7, 7, '神觉源灵*400'), (8, 8, '10万经验果*5'), (9, 10, '神觉源灵*400'),
                   (10, 12, '10万经验果*5'), (11, 14, '神觉源灵*400'), (12, 16, '奇星徽章*5')]},
 43: {'name': '战场之星',
      'rankName': '永恒战场',
      'scoreName': '当前积分',
      'countName': '分',
      'boxStep': 73500000,
      'boxLimit': 20,
      'progress': [(1, 200000, '金币*10000'), (2, 80000000, '微灵星元*5000'), (3, 160000000, '奇星碎片*50'),
                   (4, 220000000, '金币*10000'), (5, 260000000, '微灵星元*5000'), (6, 300000000, '奇星碎片*50'),
                   (7, 350000000, '金币*20000'), (8, 380000000, '微灵星元*5000'), (9, 400000000, '奇星碎片*50'),
                   (10, 420000000, '金币*20000'), (11, 460000000, '微灵星元*5000'), (12, 500000000, '奇星碎片*60')]}}


from aoqi.activity.activity_templates import ACTIVITY_JS_TEMPLATE  # noqa: F401
