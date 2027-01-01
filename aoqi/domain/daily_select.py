# -*- coding: utf-8 -*-
"""每日签到自选奖励的纯规则：选项目录、别名匹配与可选状态标注。

本模块不读取文件、不访问浏览器或网络；evo 配置与拥有 raceId 集合由调用方注入。
"""
from __future__ import annotations

from typing import Any


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


SIGN_COMMON_ENHANCE_COMBO = "11-91-31-62-41"
SIGN_ALL_DAYS = 11
SIGN_REWARD_TYPES = {0: "fixed", 1: "fixed", 2: "select", 3: "select"}
# 官方 SignGetPrize PRIZE_CONFIG 的奖励档位与说明（与活动 JS 保持一致）。
SIGN_REWARDS = [
    {"day": 1, "serverIndex": 1, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 2, "serverIndex": 2, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 3, "serverIndex": 3, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 4, "serverIndex": 4, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 5, "serverIndex": 5, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 6, "serverIndex": 6, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 7, "serverIndex": 7, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 8, "serverIndex": 8, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 9, "serverIndex": 9, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 10, "serverIndex": 10, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 11, "serverIndex": 11, "type": 1, "desc": "万变红星*1"},
]

# 官方 SignGetPrize PRIZE_CONFIG（20220429）中第 1/3/5/7/9 天自选档位的 80 个精灵选项
# 与 ITEMS_SELECT_ONE_IDS 顺序一致；ch 为选项下标（含末尾材料补偿选项 index=80）。
SIGN_PET_OPTION_RAW = (
    "PetOpen:6547|PetOpen:6631|PetOpen:6686|PetOpen:6694|PetOpen:6789|PetOpen:6799|"
    "PetOpen:6821|PetOpen:6898|PetOpen:6909|PetOpen:6974|PetOpen:6995|PetOpen:7006|"
    "PetOpen:7056|PetOpen:7094|PetOpen:7123|PetOpen:7148|PetOpen:7150|PetOpen:7228|"
    "PetOpen:7253|PetOpen:7266|PetOpen:7268|PetOpen:7269|PetOpen:7271|PetOpen:7272|"
    "PetOpen:7495|PetOpen:6481|PetOpen:6496|PetOpen:6558|PetOpen:6567|PetOpen:6603|"
    "PetOpen:6618|PetOpen:6623|PetOpen:6643|PetOpen:6658|PetOpen:6699|PetOpen:6718|"
    "PetOpen:6777|PetGain:6782|PetOpen:6790|PetOpen:6809|PetOpen:6833|PetOpen:6853|"
    "PetOpen:6855|PetOpen:6861|PetOpen:6874|PetOpen:6890|PetOpen:6913|PetOpen:6919|"
    "PetOpen:6924|PetOpen:6964|PetOpen:6996|PetOpen:7001|PetGain:7011|PetOpen:7012|"
    "PetOpen:7067|PetOpen:7090|PetOpen:7115|PetOpen:7131|PetOpen:7136|PetOpen:7152|"
    "PetOpen:7185|PetGain:7210|PetOpen:7217|PetOpen:7434|PetOpen:6471|PetOpen:6486|"
    "PetOpen:6491|PetOpen:6501|PetOpen:6506|PetOpen:6510|PetOpen:6575|PetOpen:6621|"
    "PetGain:6639|PetOpen:6802|PetOpen:6916|PetOpen:6933|PetOpen:7111|PetOpen:7156|"
    "PetOpen:7395|PetOpen:7410"
)
SIGN_PET_OPTION_SPECS = [
    (seg.split(":")[0], int(seg.split(":")[1])) for seg in SIGN_PET_OPTION_RAW.split("|")
]
SIGN_PET_RACE_IDS = [race for _, race in SIGN_PET_OPTION_SPECS]
SIGN_COMMON_ENHANCE_RACES = [
    6547, 6631, 6789, 6799, 6821, 6898, 6909, 6974, 6995, 7006, 7056, 7094, 7123, 7148,
    7150, 7266, 7268, 7269, 7271, 7272, 7495, 6481, 6496, 6558, 6567, 6603, 6618, 6623,
    6643, 6658, 6699, 6718, 6777, 6782, 6790, 6809, 6833, 6853, 6855, 6861, 6874, 6890,
    6913, 6919, 6924, 6964, 6996, 7001, 7011, 7012, 7067, 7090, 7115, 7131, 7136, 7152,
    7185, 7210, 7217, 7434, 6471, 6486, 6491, 6501, 6506, 6510, 6575, 6621, 6639, 6802,
    6916, 6933, 7111, 7156, 7395, 7410,
]
SIGN_MATERIAL_NAMES = {
    "138:90": "微灵星元", "8:33": "金豆", "4:1384": "经验元魂",
    "8:1": "金币", "120:200069": "随机红色星神", "4:1389": "元魂觉醒碎片",
    "4:2076": "聚星石", "4:2078": "聚星精华", "4:3091": "神觉源灵",
}
SIGN_DAY1_MATERIAL_RAW = "138:90:20000#8:33:10000"
SIGN_DAY_EVEN_MATERIAL_RAW = "138:90:20000#4:1384:100"


def material_desc(raw: str) -> str:
    text = str(raw or "").strip()
    if text.endswith(",4"):
        text = text[:-2]
    parts = []
    for seg in text.split("#"):
        kv = seg.split(":")
        if len(kv) < 3:
            continue
        key = f"{kv[0]}:{kv[1]}"
        try:
            count = int(kv[2])
        except ValueError:
            continue
        parts.append(f"{SIGN_MATERIAL_NAMES.get(key, key)}×{count}")
    return "、".join(parts)


def _annotate_pet_option(option: dict, idx: int, kind: str, race: int, *,
                         po: list, pg: list, evo_config: dict,
                         owned_races: set[int] | None) -> dict:
    already_open = bool(po[idx]) if idx < len(po) else None
    already_gain = bool(pg[idx]) if idx < len(pg) else None
    option["alreadyOpen"] = already_open
    option["alreadyGain"] = already_gain
    blocked = None
    if already_gain is True:
        blocked = f"该选项已获得（pg[{idx}]=true）"
    elif already_open is True:
        blocked = f"该选项已开启（po[{idx}]=true）"
    elif already_open is None or already_gain is None:
        blocked = f"po/pg 状态长度不足（po={len(po)}, pg={len(pg)}，需要 index={idx}），无法核验"
    if kind == "PetOpen":
        entry = evo_config.get(str(race)) if isinstance(evo_config, dict) else None
        if not isinstance(entry, dict):
            option.update({"evoType": None, "evoTypeLabel": "", "requiredRaces": [],
                           "requiredNames": [], "requiresPrereq": None, "directNew": None,
                           "prereqOwned": None})
            if blocked is None:
                blocked = f"缺少 raceId={race} 的官方 evo 配置，无法核验 PetOpen 前置"
        else:
            req_races: list[int] = []
            for x in entry.get("requiredRaces") or []:
                try:
                    req_races.append(int(x))
                except (TypeError, ValueError):
                    pass
            req_names = [str(x) for x in (entry.get("requiredNames") or [])]
            evo_type = entry.get("evoType")
            cmd_evi = _as_int(entry.get("cmdEvoId"))
            option.update({
                "evoType": evo_type, "evoTypeLabel": entry.get("evoTypeLabel") or "",
                "requiredRaces": req_races, "requiredNames": req_names,
                "cmdEvoId": cmd_evi,
            })
            if not cmd_evi:
                if blocked is None:
                    blocked = "PetOpen 缺少官方 cmdEvoId，无法生成 1022_1 进化请求"
            if evo_type in (1, 3):
                option.update({"requiresPrereq": False, "directNew": True, "prereqOwned": True})
            elif evo_type == 2:
                option.update({"requiresPrereq": True, "directNew": False})
                prefix = "、".join(
                    f"{req_names[i] if i < len(req_names) else ''}(raceId={rid})".strip()
                    for i, rid in enumerate(req_races)
                ) or "配置缺失"
                if not req_races:
                    option["prereqOwned"] = False
                    if blocked is None:
                        blocked = "PetOpen evoType=2 缺少前置 raceId 配置"
                elif owned_races is None:
                    option["prereqOwned"] = None
                    if blocked is None:
                        blocked = f"PetOpen 需前置 {prefix}；拥有精灵缓存不可用，无法核验前置"
                else:
                    ready = any(rid in owned_races for rid in req_races)
                    option["prereqOwned"] = ready
                    if not ready and blocked is None:
                        blocked = f"PetOpen 前置未拥有：{prefix}"
            else:
                option.update({"requiresPrereq": None, "directNew": None, "prereqOwned": None})
                if blocked is None:
                    blocked = f"未知 PetOpen evoType={evo_type!r}"
    else:  # PetGain：直接获得，无进化前置
        option.update({"requiresPrereq": False, "directNew": True, "prereqOwned": True})
    option["available"] = blocked is None
    if blocked:
        option["blockedReason"] = blocked
        option["state"] = ("already_gain" if already_gain is True else
                           "already_open" if already_open is True else "blocked")
    else:
        option["state"] = "available"
    return option


def build_sign_select_options(day: int, pet_names: dict | None = None, *,
                              sign_state: dict | None = None,
                              evo_config: dict | None = None,
                              owned_races: set[int] | None = None) -> list[dict]:
    names = pet_names or {}
    if day in (1, 3, 5, 7, 9):
        options = []
        po = (sign_state or {}).get("petOpen") or []
        pg = (sign_state or {}).get("petGet") or []
        evo = evo_config if isinstance(evo_config, dict) else {}
        for idx, (kind, race) in enumerate(SIGN_PET_OPTION_SPECS):
            name = str(names.get(str(race)) or names.get(race) or "").strip()
            label = f"{name}({kind}:{race})" if name else f"{kind}:{race}"
            option = {
                "option": idx, "kind": kind, "raceId": race, "name": name,
                "label": label, "petIndex": idx,
            }
            if sign_state is not None:
                _annotate_pet_option(option, idx, kind, race, po=po, pg=pg,
                                     evo_config=evo, owned_races=owned_races)
            options.append(option)
        options.append({
            "option": len(SIGN_PET_OPTION_SPECS), "kind": "Material", "raceId": 0,
            "name": "", "label": material_desc(SIGN_DAY1_MATERIAL_RAW),
            "materialDesc": material_desc(SIGN_DAY1_MATERIAL_RAW),
        })
        return options
    if day in (2, 4, 6, 8, 10):
        return [
            {
                "option": 0, "kind": "CommonEnhancePrize", "raceId": 0, "name": "",
                "label": "指定A/S/SS精灵神运极品", "itemId": 45784,
                "comboTypes": SIGN_COMMON_ENHANCE_COMBO,
                "candidateRaceIds": list(SIGN_COMMON_ENHANCE_RACES),
                "protocol": "StrengthenCombo", "requiresTargetPet": True,
            },
            {
                "option": 1, "kind": "Material", "raceId": 0, "name": "",
                "label": material_desc(SIGN_DAY_EVEN_MATERIAL_RAW),
                "materialDesc": material_desc(SIGN_DAY_EVEN_MATERIAL_RAW),
                "protocol": "StrengthenComboCompensation", "requiresTargetPet": False,
            },
        ]
    return []


def sign_option_aliases(option: dict) -> list[str]:
    out = [str(option.get("label") or "")]
    if option.get("name"):
        out.append(str(option["name"]))
    if option.get("materialDesc"):
        out.append(str(option["materialDesc"]))
    if option.get("raceId"):
        out.extend([f"{option.get('kind')}:{option['raceId']}", str(option["raceId"])])
    return [x for x in out if x]

