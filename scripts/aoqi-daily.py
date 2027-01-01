#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日签到与每日活跃奖励接口包装（SignGetPrize / TimelinessActExtension）。

协议来源：
- 常驻签到活动 SignGetPrize（ACT_ID=5784，CONFIGURE_KEY="signgetprize"）：
  ClientSA `1019_0 {ai:5784}` 读取签到天数 t、今日是否签到 hs、奖励领取状态 `b<serverIndex>.oo`；
  `1019_4 {ai:5784, name:"sign"}` 今日签到；
  `1019_1 {ai:5784, bi:<serverIndex>, ci}` 领取固定奖励（当前仅第 11 天「万变红星*1」为固定奖励）；
  `1019_1 {ai:5784, bi:<serverIndex>, ch:<choice>, ci}` 领取任选奖励（任选默认只标记 needsSelect，不自动领取）；
  `1019_1` 回包回调接收 `(resp, ci)`，官方 `ClientSA.requestR` 会为全部 1019_1 请求补 `ci`，
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
- 每日活跃/周活跃奖励（TimelinessActExtension，`DiamondTaskClient`）：
  `1008_20170623_dt_0` 读取 `av` 今日活跃、`wav` 本周活跃、`bi` 今日奖励领取状态、`wbi` 本周奖励领取状态；
  `1008_20170623_dt_1 {ci, bi}` 领取今日活跃档位奖励；
  `1008_20170623_dt_2 {ci, bi}` 领取本周活跃档位奖励；
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
  今日活跃阈值为 [10, 20, 30, 60, 100]，本周活跃阈值为 [150, 300, 600, 900, 1200]。

行为：
- 默认只读预览；任何写操作必须显式 `--apply --user-said <用户原话>`；
- `--op info`：只读汇总签到状态、每日/周活跃奖励可领与已领状态，签到状态同时解析 `po`/`pg` 精灵状态数组；
- `--op sign`：今日签到（已签或已满 11 天时阻断；写后回读 hs/t 校验）；
- `--op claim`：只领取固定奖励（签到第 11 天固定奖励 + 今日/本周活跃奖励）；
  任选签到奖励只列出 needsSelect，不发送 `ch`；写前校验、逐笔回读状态，任一失败立即停止且不重试；
- `--op select`：签到任选奖励标准包装；
  第 1/3/5/7/9 天官方面板直接选 `1019_1 {ai:5784, bi:<serverIndex>, ch:<optionIndex>, ci}`（80 精灵选项 + index 80 材料补偿）；
  第 2/4/6/8/10 天官方走 StrengthenCombo 神运极品面板（`ActStrengthenPayment.doPay`）：选中 target 时
  `1019_1 {ai:5784, bi, ch:0, pi:<目标精灵实例 id>, ci}`，材料补偿 `1019_1 {ai:5784, bi, ch:1, pi:-1, ci}`，
  `ci` 由 `AQLib.ActUtil.getNewChangeSetId()` 生成；选项按官方 `SignGetPrize` 配置生成，PetOpen/PetGain 选项按 `po`/`pg`
  标注已开启/已获得并阻断，PetOpen 按 `docs/data/pet-evo-config.json` 的 `evoType`/`cmdEvoId` 区分直接新获得
  （`1022_1 {pi:-1, ch:0}`）与需前置（`evoType=2`，`1022_1 {pi:<前置实例>, ch:1}`）；选择 PetOpen/PetGain 前必须
  实时刷新背包+仓库拥有缓存（`aoqi-preclaim-refresh.py` 门禁，失败零写入中止），PetOpen 写后串接 `1022_1` 完成实际获得，
  最终回读要求签到奖励已领、`pg[petIndex]=true` 且实时背包/仓库出现目标精灵；
  默认只读列出待选档位/选项；`--apply --user-said` 需 `kind:select` 已批准契约与 `--select-task`，
  按 `aoqi-op-guard.py step --surface "选TA：<选项名>"`（神运极品带目标精灵实例）门禁发送，写后回读 `bX.oo`，
  神运极品校验目标精灵 `checkPetIsReachCombo is true`（缺失/未知即阻断，不得跳过）；
  状态输出只保留选项数量，完整选项表仅在 `--op select` 计划/预览按需生成；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_daily", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-daily.json")
DEFAULT_OWNED_PATH = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
PET_EVO_CONFIG_PATH = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_OWNED_MAX_AGE_SEC = 24 * 3600
SIGN_COMMON_ENHANCE_COMBO = "11-91-31-62-41"

SIGN_EXT = "SignGetPrize"
SIGN_ACT_ID = 5784
SIGN_ALL_DAYS = 11
SIGN_CMD_INFO = "1019_0"
SIGN_CMD_BONUS = "1019_1"
SIGN_CMD_SIGN = "1019_4"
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


def load_pet_evo_module() -> Any:
    path = os.path.join(HERE, "aoqi-pet-evo.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_evo_for_daily", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_preclaim_module() -> Any:
    path = os.path.join(HERE, "aoqi-preclaim-refresh.py")
    spec = importlib.util.spec_from_file_location("aoqi_preclaim_for_daily", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_PET_ACQUIRE_MOD: Any = None


def _load_pet_acquire_utils() -> Any:
    global _PET_ACQUIRE_MOD
    if _PET_ACQUIRE_MOD is None:
        path = os.path.join(HERE, "aoqi-pet-acquire-utils.py")
        spec = importlib.util.spec_from_file_location("aoqi_pet_acquire_utils_for_daily", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _PET_ACQUIRE_MOD = mod
    return _PET_ACQUIRE_MOD


def load_pet_evo_config(path: str | None = None) -> dict:
    return _load_pet_acquire_utils().load_pet_evo_config(path or PET_EVO_CONFIG_PATH)


def _owned_cache_freshness(scanned_at: Any, *, now: dt.datetime | None = None,
                            max_age_sec: int = DEFAULT_OWNED_MAX_AGE_SEC) -> dict[str, Any]:
    out: dict[str, Any] = {"scannedAt": scanned_at, "ageSec": None, "stale": None}
    limit = WRITE_UTILS.validate_age_limit(max_age_sec, allow_none=False, allow_zero=True,
                                            label="max_age_sec")
    if not isinstance(scanned_at, str) or not scanned_at.strip():
        return out
    ts = WRITE_UTILS.parse_utc_timestamp(scanned_at)
    if ts is None:
        out["stale"] = True
        return out
    ref = now or dt.datetime.now(dt.timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=dt.timezone.utc)
    else:
        ref = ref.astimezone(dt.timezone.utc)
    diff_sec = (ref - ts).total_seconds()
    if diff_sec < -300:
        out["ageSec"] = int(diff_sec)
        out["stale"] = True
        return out
    age = max(0, int(diff_sec))
    out["ageSec"] = age
    out["stale"] = age > limit
    return out


def load_owned_pets(path: str | None = None) -> tuple[list[dict[str, Any]], dict]:
    """读取拥有精灵缓存，保留实例 id/raceId/name/level/bag 供 PetOpen 前置核验。"""
    path = path or DEFAULT_OWNED_PATH
    info: dict[str, Any] = {
        "path": os.path.abspath(path) if path else "",
        "available": False, "petCount": 0, "totalPets": 0,
        "scannedAt": None, "ageSec": None, "stale": None, "error": None,
    }
    if not path or not os.path.isfile(path):
        info["error"] = "拥有精灵缓存不存在"
        return [], info
    try:
        data = WRITE_UTILS.load_json_file(path, label="拥有精灵缓存")
    except ValueError as exc:
        info["error"] = str(exc)
        return [], info
    if isinstance(data, dict):
        raw_pets = data.get("pets")
        if not isinstance(raw_pets, list):
            info["error"] = f"拥有精灵缓存缺少 pets 列表：{path}"
            return [], info
    elif isinstance(data, list):
        raw_pets = data
    else:
        info["error"] = f"拥有精灵缓存必须是对象或数组：{path}"
        return [], info
    pets: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str]] = set()
    for index, p in enumerate(raw_pets):
        if not isinstance(p, dict):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项必须是对象：{path}"
            return [], info
        raw_rid = p.get("raceId", p.get("race"))
        if raw_rid is None or raw_rid == "":
            continue
        if isinstance(raw_rid, bool):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项 raceId 非法：{path}"
            return [], info
        try:
            rid = int(raw_rid)
        except (TypeError, ValueError):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项 raceId 非法：{path}"
            return [], info
        if rid <= 0:
            continue
        pid = _as_int(p.get("id")) or 0
        bag = str(p.get("bag") or "")
        key = (pid, rid, bag)
        if key in seen:
            continue
        seen.add(key)
        pets.append({
            "id": pid, "raceId": rid,
            "name": str(p.get("name") or ""),
            "level": _as_int(p.get("level")) or 0,
            "bag": bag,
        })
    scanned_at = data.get("scannedAt") if isinstance(data, dict) else None
    info.update(_owned_cache_freshness(scanned_at))
    info["available"] = True
    info["petCount"] = len({p["raceId"] for p in pets})
    info["totalPets"] = len(pets)
    return pets, info


def load_owned_races(path: str | None = None) -> tuple[set[int] | None, dict]:
    """读取拥有精灵缓存中的 raceId 集合；缺失或损坏时返回 None。"""
    pets, info = load_owned_pets(path)
    if not info.get("available"):
        return None, info
    return {p["raceId"] for p in pets}, info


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

DAILY_EXT = "TimelinessActExtension"
DAILY_CMD_INFO = "1008_20170623_dt_0"
DAILY_CMD_DAY = "1008_20170623_dt_1"
DAILY_CMD_WEEK = "1008_20170623_dt_2"
DAILY_DAY_THRESHOLDS = [10, 20, 30, 60, 100]
DAILY_WEEK_THRESHOLDS = [150, 300, 600, 900, 1200]
DAILY_ERRORS = {
    -4: "已经获得了这个奖励",
    -2: "参数有误",
    -3: "活跃值不够",
    -12345: "今天有点疲劳，明天再来领取",
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_daily", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_read_js(wait_ms: int = 8000) -> str:
    js = f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const waitMs = {max(1000, int(wait_ms))};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
__PET_DATA_HELPERS__
  function xt(cmd, payload) {{
    return new Promise((res) => {{
      let done = false;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
        clearTimeout(timer);
        res(v);
      }};
      const on = (e) => finish((e && e.params) ? e.params : (e || {{}}));
      const timer = setTimeout(() => finish({{ __timeout: true }}), waitMs);
      try {{
        sock.addEventListener(cmd, on);
        const ext = A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'
          ? A.ExtMap.getExtNameFromCmd(cmd) : '';
        if (!ext) {{ finish({{ __error: '无法解析扩展名: ' + cmd }}); return; }}
        sock.sendXtMessage(ext, cmd, payload || {{}});
      }} catch (err) {{ finish({{ __error: String((err && err.message) || err) }}); }}
    }});
  }}
  (async () => {{
    const sign = await xt('{SIGN_CMD_INFO}', {{ ai: {SIGN_ACT_ID} }});
    const daily = await xt('{DAILY_CMD_INFO}', {{}});
    const petRaces = {json.dumps(SIGN_PET_RACE_IDS)};
    const petNames = {{}};
    const bagPets = [];
    let reachComboError = null;
    let bagPetsError = null;
    try {{
      const dictSvc = A.ServiceContainer && typeof A.ServiceContainer.getService === 'function'
        ? A.ServiceContainer.getService('PetDictionaryDataService') : null;
      if (dictSvc && typeof dictSvc.getDataItemByRaceId === 'function') {{
        for (const rid of petRaces) {{
          try {{
            const item = dictSvc.getDataItemByRaceId(rid);
            if (item) petNames[String(rid)] = String(item.name || item.orgName || '');
          }} catch (e2) {{}}
        }}
      }}
    }} catch (e) {{}}
    try {{
      const petSvc = A.ServiceContainer && typeof A.ServiceContainer.getService === 'function'
        ? A.ServiceContainer.getService('PetDataService') : null;
      const comboSvc = A.ServiceContainer && typeof A.ServiceContainer.getService === 'function'
        ? A.ServiceContainer.getService('StrengthenComboService') : null;
      let comboItem = null;
      try {{
        if (A.StrengthenComboItem && typeof A.StrengthenComboItem.createByString === 'function') {{
          comboItem = A.StrengthenComboItem.createByString({json.dumps(SIGN_COMMON_ENHANCE_COMBO)});
        }}
      }} catch (e3) {{}}
      if (!petSvc || typeof petSvc.getMyPets !== 'function') {{
        throw new Error('PetDataService.getMyPets 不可用');
      }}
      const raceSet = new Set(petRaces);
      let myPets = null;
      let lastPetErr = null;
      const petDeadline = Date.now() + Math.max(waitMs * 4, 30000);
      while (Date.now() <= petDeadline) {{
        try {{
          const list = petSvc.getMyPets(0, false);
          if (Array.isArray(list)) {{ myPets = list; break; }}
          lastPetErr = new Error('PetDataService.getMyPets 返回值不是数组');
        }} catch (ePet) {{
          lastPetErr = ePet;
        }}
        await sleep(250);
      }}
      if (!myPets) {{
        throw new Error((lastPetErr && lastPetErr.message) || '等待 PetDataService 精灵数据超时');
      }}
      await ensurePetDataHydrated(petSvc);
      if (comboSvc && comboItem && typeof comboSvc.checkPetIsReachCombo === 'function') {{
        const comboProbe = myPets.find((p) => Number(p.level || p._nLevel || 0) >= 100
          && raceSet.has(Number(p.raceId || p._nRaceId || 0))) || myPets[0];
        const comboDeadline = Date.now() + Math.max(waitMs * 2, 15000);
        while (comboProbe && Date.now() <= comboDeadline) {{
          try {{
            comboSvc.checkPetIsReachCombo(comboProbe, comboItem);
            break;
          }} catch (eProbe) {{
            await sleep(250);
          }}
        }}
      }}
      for (const p of myPets) {{
        try {{
          const pid = Number(p.id || p._nPetId || 0);
          const rid = Number(p.raceId || p._nRaceId || 0);
          const lvl = Number(p.level || p._nLevel || 0);
          if (!Number.isInteger(pid) || pid <= 0 || !Number.isInteger(rid) || rid <= 0 || !Number.isFinite(lvl) || lvl < 0) {{
            if (!bagPetsError) bagPetsError = '背包精灵记录非法：id=' + pid + ' raceId=' + rid + ' level=' + lvl;
            continue;
          }}
          if (!raceSet.has(rid)) continue;
          const rec = {{
            id: pid, raceId: rid,
            name: String(p.name || p._sName || ''),
            level: lvl,
            bag: 'pack',
          }};
          try {{
            if (!(comboSvc && comboItem && typeof comboSvc.checkPetIsReachCombo === 'function')) {{
              throw new Error('StrengthenCombo 校验服务或配置不可用');
            }}
            rec.reachCombo = !!comboSvc.checkPetIsReachCombo(p, comboItem);
          }} catch (e4) {{
            rec.reachCombo = null;
            rec.reachComboError = String((e4 && e4.message) || e4);
            if (!reachComboError) reachComboError = rec.reachComboError;
          }}
          bagPets.push(rec);
        }} catch (e5) {{
          if (!bagPetsError) bagPetsError = '读取背包精灵失败：' + String((e5 && e5.message) || e5);
        }}
      }}
    }} catch (e) {{
      if (!bagPetsError) bagPetsError = String((e && e.message) || e);
    }}
    resolve({{ ok: !bagPetsError, error: bagPetsError, sign: sign, daily: daily, petNames: petNames,
               bagPets: bagPets, reachComboError: reachComboError }});
  }})();
}}))()"""
    return js.replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS, 1)


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any], wait_ms: int = 8000,
                with_change_set: bool = False) -> str:
    cfg = {
        "ext": ext, "cmd": cmd, "payload": payload,
        "waitMs": max(1000, int(wait_ms)), "withCi": bool(with_change_set),
    }
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = Object.assign({}, cfg.payload);
  if (cfg.withCi) {
    try {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
        throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
      }
      payload.ci = A.ActUtil.getNewChangeSetId();
    } catch (e) {
      resolve({ __error: String((e && e.message) || e) });
      return;
    }
  }
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(cfg.ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    return None


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def _as_bool_list(value: Any) -> list[bool] | None:
    if not isinstance(value, list):
        return None
    out = []
    for item in value:
        b = _as_bool(item)
        if b is None:
            return None
        out.append(bool(b))
    return out


def _strict_pet_int(value: Any, label: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or value is None:
        raise RuntimeError(f"{label} 缺失或类型非法：{value!r}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
    else:
        raise RuntimeError(f"{label} 必须是整数：{value!r}")
    if positive and num <= 0:
        raise RuntimeError(f"{label} 必须为正整数：{value!r}")
    if not positive and num < 0:
        raise RuntimeError(f"{label} 必须为非负整数：{value!r}")
    return num


def normalize_bag_pets(bag_pets: Any) -> list[dict[str, Any]]:
    """严格校验签到背包精灵列表，畸形条目不得静默跳过。"""
    if bag_pets is None:
        return []
    if not isinstance(bag_pets, list):
        raise RuntimeError("签到背包精灵列表必须是数组")
    out: list[dict[str, Any]] = []
    for idx, p in enumerate(bag_pets):
        if not isinstance(p, dict):
            raise RuntimeError(f"签到背包精灵[{idx}] 必须是对象")
        rec = dict(p)
        rec["id"] = _strict_pet_int(p.get("id"), f"签到背包精灵[{idx}].id", positive=True)
        rec["raceId"] = _strict_pet_int(p.get("raceId"), f"签到背包精灵[{idx}].raceId", positive=True)
        level_raw = p.get("level")
        rec["level"] = 0 if level_raw is None else _strict_pet_int(
            level_raw, f"签到背包精灵[{idx}].level", positive=False)
        rec["name"] = str(p.get("name") or "")
        rec["bag"] = str(p.get("bag") or "pack")
        if "reachCombo" in p and p.get("reachCombo") is not None and not isinstance(p.get("reachCombo"), bool):
            raise RuntimeError(f"签到背包精灵[{idx}].reachCombo 必须是布尔值或 null：{p.get('reachCombo')!r}")
        if "reachComboError" in p and p.get("reachComboError") is not None and not isinstance(p.get("reachComboError"), str):
            raise RuntimeError(f"签到背包精灵[{idx}].reachComboError 必须是字符串：{p.get('reachComboError')!r}")
        out.append(rec)
    return out


def normalize_sign_state(raw: Any, pet_names: dict | None = None,
                         bag_pets: list | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"签到查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("签到查询 1019_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"签到查询 1019_0 失败：{raw['__error']}")
    if raw.get("$") is not None and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"签到查询 1019_0 服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"签到查询 1019_0 返回失败：r={raw.get('r')}")
    sign_days = _as_int(raw.get("t"))
    today_signed = _as_bool(raw.get("hs"))
    if sign_days is None or today_signed is None:
        raise RuntimeError(f"签到状态缺少 t/hs：{raw!r}")
    pet_open = _as_bool_list(raw.get("po")) or []
    pet_get = _as_bool_list(raw.get("pg")) or []
    prizes = []
    for rule in SIGN_REWARDS:
        si = int(rule["serverIndex"])
        slot = raw.get(f"b{si}")
        claimed = None
        if isinstance(slot, dict):
            claimed = _as_bool(slot.get("oo"))
        kind = SIGN_REWARD_TYPES.get(int(rule["type"]), "fixed")
        prize = {
            "day": int(rule["day"]),
            "serverIndex": si,
            "type": int(rule["type"]),
            "kind": kind,
            "desc": rule["desc"],
            "claimed": claimed,
            "eligible": sign_days >= int(rule["day"]),
        }
        if kind == "select":
            prize["optionCount"] = (2 if int(rule["day"]) in (2, 4, 6, 8, 10)
                                     else len(SIGN_PET_OPTION_SPECS) + 1)
        prize["claimableFixed"] = bool(prize["eligible"] and kind == "fixed" and claimed is False)
        prize["needsSelect"] = bool(prize["eligible"] and kind == "select" and claimed is False)
        prizes.append(prize)
    return {
        "signDays": sign_days,
        "allSignDays": SIGN_ALL_DAYS,
        "todaySigned": bool(today_signed),
        "prizes": prizes,
        "claimableFixed": [p for p in prizes if p["claimableFixed"]],
        "needsSelect": [p for p in prizes if p["needsSelect"]],
        "unknownFixed": [p["serverIndex"] for p in prizes
                         if p["eligible"] and p["kind"] == "fixed" and p["claimed"] is None],
        "petOpen": pet_open,
        "petGet": pet_get,
        "petNames": dict(pet_names or {}),
        "bagPets": normalize_bag_pets(bag_pets),
    }


def normalize_daily_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"每日活跃查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("每日活跃查询 1008_20170623_dt_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"每日活跃查询失败：{raw['__error']}")
    if raw.get("$") is not None and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"每日活跃查询服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"每日活跃查询返回失败：r={raw.get('r')}")
    day_active = _as_int(raw.get("av"))
    week_active = _as_int(raw.get("wav"))
    if day_active is None or week_active is None:
        raise RuntimeError(f"每日活跃状态缺少 av/wav：{raw!r}")
    bi = raw.get("bi")
    wbi = raw.get("wbi")
    if not isinstance(bi, list) or not isinstance(wbi, list):
        raise RuntimeError("每日活跃状态缺少 bi/wbi 数组")

    def parse_prizes(states: list[Any], thresholds: list[int], prefix: str) -> list[dict[str, Any]]:
        out = []
        for idx, threshold in enumerate(thresholds):
            claimed = bool(states[idx]) if idx < len(states) else False
            out.append({
                "index": idx,
                "threshold": int(threshold),
                "claimed": claimed,
                "eligible": (day_active if prefix == "day" else week_active) >= int(threshold),
                "claimable": bool(
                    not claimed and (day_active if prefix == "day" else week_active) >= int(threshold)
                ),
            })
        return out

    day_prizes = parse_prizes(bi, DAILY_DAY_THRESHOLDS, "day")
    week_prizes = parse_prizes(wbi, DAILY_WEEK_THRESHOLDS, "week")
    return {
        "dayActiveValue": day_active,
        "weekActiveValue": week_active,
        "dayPrizes": day_prizes,
        "weekPrizes": week_prizes,
        "claimableDay": [p for p in day_prizes if p["claimable"]],
        "claimableWeek": [p for p in week_prizes if p["claimable"]],
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取每日/签到状态失败：{error or raw!r}")
    if raw.get("bagPets") is not None and not isinstance(raw.get("bagPets"), list):
        raise RuntimeError("读取每日/签到状态失败：bagPets 必须是数组")
    bag_pets = raw.get("bagPets") or []
    return {
        "sign": normalize_sign_state(
            raw.get("sign"),
            raw.get("petNames") if isinstance(raw.get("petNames"), dict) else None,
            bag_pets,
        ),
        "daily": normalize_daily_state(raw.get("daily")),
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    sign = state["sign"]
    daily = state["daily"]
    return {
        "sign": {
            "signDays": sign["signDays"],
            "allSignDays": sign["allSignDays"],
            "todaySigned": sign["todaySigned"],
            "claimableFixed": sign["claimableFixed"],
            "needsSelect": sign["needsSelect"],
            "unknownFixed": sign["unknownFixed"],
            "prizes": sign["prizes"],
        },
        "daily": {
            "dayActiveValue": daily["dayActiveValue"],
            "weekActiveValue": daily["weekActiveValue"],
            "claimableDay": daily["claimableDay"],
            "claimableWeek": daily["claimableWeek"],
            "dayPrizes": daily["dayPrizes"],
            "weekPrizes": daily["weekPrizes"],
        },
    }


def make_sign_plan(sign_state: dict[str, Any]) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "sign",
        "allowed": False,
        "blockedReasons": [],
        "request": None,
        "needsWrite": False,
        "signDaysBefore": sign_state.get("signDays"),
        "todaySignedBefore": sign_state.get("todaySigned"),
    }
    if sign_state.get("todaySigned") is True:
        plan["blockedReasons"].append("今日已签到，无需重复签到")
    elif int(sign_state.get("signDays") or 0) >= SIGN_ALL_DAYS:
        plan["blockedReasons"].append(f"签到天数已达 {SIGN_ALL_DAYS} 天，无需继续签到")
    else:
        plan["request"] = {
            "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_SIGN,
            "payload": {"ai": SIGN_ACT_ID, "name": "sign"}, "withCi": False,
        }
        plan["needsWrite"] = True
        plan["allowed"] = True
    return plan


def make_claim_plan(sign_state: dict[str, Any], daily_state: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    blocked: list[str] = []
    if sign_state.get("unknownFixed"):
        blocked.append(
            "签到固定奖励领取状态无法确认（缺少 bX.oo）：serverIndex="
            + ",".join(str(x) for x in sign_state["unknownFixed"])
        )
    for prize in daily_state.get("claimableDay") or []:
        items.append({
            "kind": "dailyDay",
            "label": f"今日活跃 {prize['threshold']} 档（index {prize['index']}）",
            "index": int(prize["index"]),
            "threshold": int(prize["threshold"]),
            "request": {
                "type": "xt", "ext": DAILY_EXT, "cmd": DAILY_CMD_DAY,
                "payload": {"bi": int(prize["index"])}, "withCi": True,
            },
        })
    for prize in daily_state.get("claimableWeek") or []:
        items.append({
            "kind": "dailyWeek",
            "label": f"本周活跃 {prize['threshold']} 档（index {prize['index']}）",
            "index": int(prize["index"]),
            "threshold": int(prize["threshold"]),
            "request": {
                "type": "xt", "ext": DAILY_EXT, "cmd": DAILY_CMD_WEEK,
                "payload": {"bi": int(prize["index"])}, "withCi": True,
            },
        })
    for prize in sign_state.get("claimableFixed") or []:
        items.append({
            "kind": "signFixed",
            "label": f"签到第 {prize['day']} 天 {prize['desc']}（bi {prize['serverIndex']}）",
            "index": int(prize["serverIndex"]),
            "day": int(prize["day"]),
            "request": {
                "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_BONUS,
                "payload": {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"])}, "withCi": True,
            },
        })
    pending_select = list(sign_state.get("needsSelect") or [])
    return {
        "op": "claim",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "items": items,
        "needsWrite": bool(items) and not blocked,
        "pendingSelect": [
            {"day": p["day"], "serverIndex": p["serverIndex"], "desc": p["desc"], "kind": "select"}
            for p in pending_select
        ],
        "needsSignToday": not bool(sign_state.get("todaySigned")),
    }


def sign_pet_index(race_id: int) -> int | None:
    try:
        return SIGN_PET_RACE_IDS.index(int(race_id))
    except (ValueError, TypeError):
        return None


def make_select_plan(sign_state: dict[str, Any], *, index: int | None = None,
                     choice: str | None = None, race: int | None = None,
                     option: int | None = None, pet_id: int | None = None,
                     prereq_id: int | None = None,
                     owned_path: str | None = None) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "select", "allowed": False, "blockedReasons": [],
        "needsWrite": False, "pendingSelect": [], "options": [], "target": None,
    }
    pending = [p for p in sign_state.get("prizes") or []
               if p.get("kind") == "select" and p.get("eligible") and p.get("claimed") is False]
    plan["pendingSelect"] = [
        {"day": p["day"], "serverIndex": p["serverIndex"], "desc": p["desc"]} for p in pending
    ]
    if index is None:
        if not pending:
            plan["blockedReasons"].append("当前没有可领取的签到任选奖励")
        else:
            plan["allowed"] = True
        return plan
    prize = next((p for p in (sign_state.get("prizes") or [])
                  if int(p.get("serverIndex", -1)) == int(index)), None)
    if prize is None:
        plan["blockedReasons"].append(f"签到奖励 serverIndex={index} 不存在")
    elif prize.get("kind") != "select":
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天不是任选奖励")
    elif not prize.get("eligible"):
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天尚未达到（当前签到 {sign_state.get('signDays')} 天）")
    elif prize.get("claimed") is True:
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天奖励已领取")
    elif prize.get("claimed") is not False:
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天领取状态无法确认（缺少 b{prize.get('serverIndex')}.oo）")
    if plan["blockedReasons"]:
        return plan
    day = int(prize["day"])
    even_day = day in (2, 4, 6, 8, 10)
    evo_config: dict = {}
    owned_pets: list[dict[str, Any]] = []
    owned_races: set[int] | None = None
    if not even_day:
        evo_config = load_pet_evo_config()
        owned_pets, owned_info = load_owned_pets(owned_path)
        owned_races = ({int(p["raceId"]) for p in owned_pets}
                       if owned_info.get("available") else None)
        plan["ownedCache"] = owned_info
    options = build_sign_select_options(
        day, sign_state.get("petNames"), sign_state=sign_state,
        evo_config=evo_config, owned_races=owned_races,
    )
    plan["options"] = options
    candidate_pets: list[dict] = []
    if even_day:
        allowed_races = set(SIGN_COMMON_ENHANCE_RACES)
        for p in normalize_bag_pets(sign_state.get("bagPets")):
            pid = int(p["id"])
            rid = int(p["raceId"])
            if rid not in allowed_races:
                continue
            reach = p.get("reachCombo")
            rec = {
                "id": pid, "raceId": rid, "name": p["name"],
                "level": int(p["level"]),
                "reachCombo": reach if isinstance(reach, bool) else None,
            }
            if p.get("reachComboError"):
                rec["reachComboError"] = str(p.get("reachComboError"))
            candidate_pets.append(rec)
        plan["candidatePets"] = candidate_pets
        plan["candidatePetCount"] = len(candidate_pets)
    chosen = None
    if race is not None and int(race) <= 0:
        plan["blockedReasons"].append(f"--select-race={race} 必须为正整数 raceId")
        return plan
    if option is not None:
        if 0 <= int(option) < len(options):
            chosen = options[int(option)]
        else:
            plan["blockedReasons"].append(
                f"签到第 {prize['day']} 天选项下标越界：{option}（可选 0..{len(options) - 1}）"
            )
    elif race is not None:
        if even_day and int(race) in SIGN_COMMON_ENHANCE_RACES:
            chosen = options[0]
            plan["selectedRaceId"] = int(race)
        else:
            hits = [o for o in options if o.get("raceId") == int(race)]
            if len(hits) == 1:
                chosen = hits[0]
            else:
                plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项中没有 raceId={race} 的精灵")
    elif choice:
        text = str(choice).strip()
        hits = [o for o in options if text in sign_option_aliases(o)]
        if len(hits) == 1:
            chosen = hits[0]
        elif not hits:
            plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项中未匹配到：{text}")
        else:
            plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项名称不唯一：{text}")
    if race is not None and option is not None and chosen is not None:
        if even_day and chosen.get("kind") == "CommonEnhancePrize":
            if int(race) not in SIGN_COMMON_ENHANCE_RACES:
                plan["blockedReasons"].append(
                    f"--select-race={race} 不在神运极品官方候选 raceId 列表中"
                )
            else:
                plan["selectedRaceId"] = int(race)
        elif chosen.get("raceId") != int(race):
            plan["blockedReasons"].append(
                f"--select-race={race} 与 --select-option={option} 不一致（选项 raceId={chosen.get('raceId')}）"
            )
    if plan["blockedReasons"]:
        return plan
    if chosen is None:
        if choice:
            plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项中未匹配到：{choice}")
        else:
            plan["allowed"] = True
            plan["blockedReasons"] = []
        return plan
    aliases = sign_option_aliases(chosen)
    if choice and str(choice).strip() not in aliases:
        plan["blockedReasons"].append(f"选项名称不匹配：已选 {chosen['label']}，传入 {choice}")
        return plan
    if chosen.get("available") is False:
        plan["blockedReasons"].append(
            f"选项不可选：{chosen.get('blockedReason') or '状态未知'}"
        )
        return plan
    if pet_id is not None and chosen.get("kind") != "CommonEnhancePrize":
        plan["blockedReasons"].append("--select-pet-id 仅适用于神运极品选项（ch=0）")
        return plan
    if prereq_id is not None and not (
        chosen.get("kind") == "PetOpen" and chosen.get("evoType") in (2, 3)
    ):
        plan["blockedReasons"].append("--select-prereq-id 仅适用于 PetOpen evoType=2/3 选项")
        return plan
    choice_out = str(chosen.get("label") or "").strip()
    if not choice_out:
        plan["blockedReasons"].append("缺少 --select-choice 选项名称")
        return plan
    target_pet: dict | None = None
    evo_plan: dict[str, Any] | None = None
    guard_choice = choice_out
    with_ci = True
    if chosen.get("kind") == "CommonEnhancePrize":
        selected_race = plan.get("selectedRaceId")
        sel_pet = None
        if pet_id is not None:
            sel_pet = next((p for p in candidate_pets if int(p["id"]) == int(pet_id)), None)
            if sel_pet is None:
                plan["blockedReasons"].append(
                    f"--select-pet-id={pet_id} 不在背包神运极品候选精灵中"
                    "（仅支持背包精灵；仓库精灵需先取回背包并重扫）"
                )
        elif selected_race is not None:
            matches = [p for p in candidate_pets if int(p["raceId"]) == int(selected_race)]
            if len(matches) == 1:
                sel_pet = matches[0]
            elif not matches:
                plan["blockedReasons"].append(f"背包候选精灵中没有 raceId={selected_race} 的精灵")
            else:
                ids = ",".join(str(p["id"]) for p in matches)
                plan["blockedReasons"].append(
                    f"raceId={selected_race} 在背包候选中有 {len(matches)} 只，"
                    f"请用 --select-pet-id 指定实例（{ids}）"
                )
        else:
            plan["blockedReasons"].append(
                "神运极品选项需用 --select-pet-id 指定背包目标精灵实例（可配合 --select-race 校验）"
            )
        if sel_pet is not None:
            reach = sel_pet.get("reachCombo")
            if reach is True:
                plan["blockedReasons"].append(
                    f"目标精灵 {sel_pet.get('name') or sel_pet['raceId']}(id={sel_pet['id']}) "
                    "已达到神运极品养成，不能再选择神运极品；可改选材料补偿"
                )
            elif reach is not False:
                detail = sel_pet.get("reachComboError")
                plan["blockedReasons"].append(
                    f"目标精灵 {sel_pet.get('name') or sel_pet['raceId']}(id={sel_pet['id']}) "
                    "的神运极品达成状态无法确认（reachCombo="
                    f"{reach!r}{'；' + detail if detail else ''}），禁止写入"
                )
            if selected_race is not None and int(sel_pet["raceId"]) != int(selected_race):
                plan["blockedReasons"].append(
                    f"--select-race={selected_race} 与目标精灵 raceId={sel_pet['raceId']} 不一致"
                )
        if plan["blockedReasons"]:
            return plan
        if sel_pet is None:
            return plan
        target_pet = sel_pet
        pet_name = str(target_pet.get("name") or f"raceId={target_pet['raceId']}")
        payload = {
            "ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]),
            "ch": int(chosen["option"]), "pi": int(target_pet["id"]),
        }
        label = (f"签到第 {day} 天神运极品：{pet_name}"
                 f"(id={target_pet['id']}, raceId={target_pet['raceId']})")
        guard_choice = f"{choice_out}（{pet_name} id={target_pet['id']}）"
        race_id = int(target_pet["raceId"])
        pet_index = None
    elif chosen.get("kind") == "PetOpen":
        race_id = int(chosen.get("raceId") or 0)
        pet_index = sign_pet_index(race_id)
        entry = evo_config.get(str(race_id)) if isinstance(evo_config, dict) else None
        if not isinstance(entry, dict):
            plan["blockedReasons"].append(f"缺少 raceId={race_id} 的官方 evo 配置，无法生成 1022_1 请求")
            return plan
        try:
            pet_evo = load_pet_evo_module()
            evo_type = entry.get("evoType")
            if evo_type == 1:
                evo_arg: int | None = -1
            elif evo_type in (2, 3):
                if prereq_id is not None:
                    pred = next((p for p in owned_pets
                                 if int(p.get("id") or 0) == int(prereq_id)), None)
                    if pred is None:
                        plan["blockedReasons"].append(
                            f"--select-prereq-id={prereq_id} 不在拥有缓存中，无法确认前置实例"
                        )
                        return plan
                    required = [int(x) for x in (entry.get("requiredRaces") or [])]
                    if int(pred.get("raceId") or 0) not in required:
                        plan["blockedReasons"].append(
                            f"--select-prereq-id={prereq_id} 的 raceId={pred.get('raceId')} "
                            f"不在官方 requiredRaces={required} 中"
                        )
                        return plan
                    if int(pred.get("id") or 0) <= 0:
                        plan["blockedReasons"].append(
                            f"--select-prereq-id={prereq_id} 缺少有效实例 id"
                        )
                        return plan
                    evo_arg = int(prereq_id)
                else:
                    evo_arg = None
            else:
                plan["blockedReasons"].append(f"不支持的 PetOpen evoType={evo_type!r}")
                return plan
            evo_plan = pet_evo.plan_evolve(entry, owned_pets, race_id, evo_arg)
            if evo_plan.get("mode") == "evolve" and int(evo_plan.get("pi") or 0) <= 0:
                plan["blockedReasons"].append(
                    "拥有缓存缺少前置实例 id，请用 --select-prereq-id 指定，"
                    "或先刷新拥有缓存后重试"
                )
                return plan
        except Exception as exc:
            plan["blockedReasons"].append(f"PetOpen 进化计划不可用：{exc}")
            return plan
        payload = {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]), "ch": int(chosen["option"])}
        label = f"签到第 {day} 天任选：{choice_out}"
        guard_choice = choice_out
    elif chosen.get("kind") == "Material" and even_day:
        payload = {
            "ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]),
            "ch": int(chosen["option"]), "pi": -1,
        }
        label = f"签到第 {day} 天任选：{choice_out}"
        guard_choice = choice_out
        race_id = 0
        pet_index = None
    else:
        payload = {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]), "ch": int(chosen["option"])}
        label = f"签到第 {day} 天任选：{choice_out}"
        guard_choice = choice_out
        race_id = int(chosen.get("raceId") or 0)
        pet_index = sign_pet_index(race_id)
    item: dict[str, Any] = {
        "kind": "signSelect",
        "index": int(prize["serverIndex"]),
        "day": day,
        "desc": prize["desc"],
        "label": label,
        "choice": choice_out,
        "guardChoice": guard_choice,
        "selectKind": chosen.get("kind"),
        "raceId": race_id,
        "option": int(chosen["option"]),
        "petIndex": pet_index,
        "request": {
            "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_BONUS,
            "payload": payload, "withCi": with_ci,
        },
    }
    if target_pet is not None:
        item["petId"] = int(target_pet["id"])
        item["petName"] = str(target_pet.get("name") or "")
        item["targetPet"] = target_pet
    elif chosen.get("kind") == "PetOpen":
        item["evoType"] = chosen.get("evoType")
        item["evoPlan"] = evo_plan
        item["prereqExplicit"] = bool(prereq_id is not None)
        if evo_plan and evo_plan.get("mode") == "evolve":
            item["prereqId"] = int(evo_plan.get("pi") or 0)
    elif even_day and chosen.get("kind") == "Material":
        item["petId"] = -1
    plan["target"] = item
    plan["allowed"] = True
    plan["needsWrite"] = True
    return plan

def make_plan(op: str, state: dict[str, Any], *, select_index: int | None = None,
              select_choice: str | None = None, select_race: int | None = None,
              select_option: int | None = None, select_pet_id: int | None = None,
              select_prereq_id: int | None = None,
              select_owned_path: str | None = None) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "sign":
        return make_sign_plan(state["sign"])
    if op == "claim":
        return make_claim_plan(state["sign"], state["daily"])
    if op == "select":
        return make_select_plan(
            state["sign"], index=select_index, choice=select_choice,
            race=select_race, option=select_option, pet_id=select_pet_id,
            prereq_id=select_prereq_id, owned_path=select_owned_path,
        )
    raise ValueError(f"未知 op：{op}")


def guard_select_step(task_path: str, choice: str) -> str:
    if not os.path.isfile(task_path):
        raise RuntimeError(f"任务契约文件不存在：{task_path}")
    guard = os.path.join(HERE, "aoqi-op-guard.py")
    surface = str(choice).strip()
    if not surface.startswith("选TA："):
        surface = f"选TA：{surface}"
    cmd = [sys.executable, guard, "step", "--task", task_path, "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"
        raise RuntimeError(f"任务契约 step 校验失败：{detail}")
    return (proc.stdout or "").strip()


def _classify_response(resp: Any, strict_one: bool = False) -> dict[str, Any]:
    # 非 strict 写命令历史兼容 r=0/空串/缺失 r；strict 仅认可 r=1。
    return WRITE_UTILS.classify_write_resp(
        resp, require_r=strict_one, allow_r_zero=not strict_one,
    )


def _response_error(resp: Any, strict_one: bool = False) -> str | None:
    status = _classify_response(resp, strict_one=strict_one)
    if status["ok"]:
        return None

    def _r_text(r: Any) -> str:
        try:
            code = int(r)
        except Exception:
            return f"服务器返回失败 r={r!r}"
        return DAILY_ERRORS.get(code, f"服务器返回失败 r={code}")

    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回失败 r=None", r_formatter=_r_text,
    )


def verify_sign_write(state: dict[str, Any], op: str, before: dict[str, Any]) -> tuple[bool, str | None]:
    if op == "sign":
        if not state["sign"].get("todaySigned"):
            return False, "回读 hs 仍为 false，未确认今日签到成功"
        if int(state["sign"].get("signDays") or 0) <= int(before["sign"].get("signDays") or 0):
            return False, "回读签到天数 t 未增加，未确认签到成功"
        return True, None
    return True, None


def verify_select_claim_opened(state: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str | None]:
    """检查 1019_1 后签到奖励已领取且 PetOpen/PetGain 选项状态已开启或获得。"""
    idx = int(item["index"])
    prize = next((p for p in state["sign"]["prizes"]
                  if int(p["serverIndex"]) == idx), None)
    if prize is None:
        return False, f"回读缺少签到奖励 serverIndex={idx}"
    if prize.get("claimed") is not True:
        return False, "回读签到奖励领取状态仍为未领"
    if item.get("selectKind") in ("PetOpen", "PetGain"):
        pi = item.get("petIndex")
        if pi is not None and int(pi) >= 0:
            pi = int(pi)
            po = state["sign"].get("petOpen") or []
            pg = state["sign"].get("petGet") or []
            open_ok = pi < len(po) and bool(po[pi])
            get_ok = pi < len(pg) and bool(pg[pi])
            if not (open_ok or get_ok):
                return False, f"回读签到奖励已领但 po/pg 未显示目标精灵状态（petIndex={pi}）"
    return True, None


def verify_claim_item(state: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str | None]:
    kind = item["kind"]
    idx = int(item["index"])
    if kind == "dailyDay":
        for prize in state["daily"]["dayPrizes"]:
            if int(prize["index"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] else "回读今日活跃领取状态仍为未领")
        return False, f"回读缺少今日活跃档位 index={idx}"
    if kind == "dailyWeek":
        for prize in state["daily"]["weekPrizes"]:
            if int(prize["index"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] else "回读本周活跃领取状态仍为未领")
        return False, f"回读缺少本周活跃档位 index={idx}"
    if kind == "signFixed":
        for prize in state["sign"]["prizes"]:
            if int(prize["serverIndex"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] is True else "回读签到奖励领取状态仍为未领")
        return False, f"回读缺少签到奖励 serverIndex={idx}"
    if kind == "signSelect":
        opened_ok, opened_err = verify_select_claim_opened(state, item)
        if not opened_ok:
            return False, opened_err
        select_kind = item.get("selectKind")
        pet_index = item.get("petIndex")
        if select_kind in ("PetOpen", "PetGain") and pet_index is not None and int(pet_index) >= 0:
            pi = int(pet_index)
            po = state["sign"].get("petOpen") or []
            pg = state["sign"].get("petGet") or []
            open_ok = pi < len(po) and bool(po[pi])
            get_ok = pi < len(pg) and bool(pg[pi])
            if not get_ok:
                return False, (
                    f"回读签到奖励已领但 pg[{pi}] 仍为 {get_ok}（po={open_ok}），"
                    "目标精灵尚未实际获得"
                )
        if select_kind == "CommonEnhancePrize" and item.get("petId") is not None:
            pid = int(item["petId"])
            pet = next((p for p in (state["sign"].get("bagPets") or [])
                        if int(p.get("id") or 0) == pid), None)
            if pet is None:
                return False, f"回读背包未找到神运极品目标精灵 id={pid}"
            reach = pet.get("reachCombo")
            if reach is not True:
                detail = pet.get("reachComboError")
                return False, (
                    f"回读神运极品目标精灵 id={pid} 的 checkPetIsReachCombo"
                    f" 未确认为 true（值={reach!r}{'；' + str(detail) if detail else ''}）"
                )
        return True, None
    return False, f"未知领取项类型：{kind}"


def verify_live_pet_owned(pets: list[dict[str, Any]], target: dict[str, Any]) -> tuple[bool, str | None]:
    race_id = int(target.get("raceId") or 0)
    if race_id <= 0:
        return True, None
    hits = [p for p in pets if int(p.get("raceId") or 0) == race_id]
    if not hits:
        return False, f"实时背包/仓库未找到目标精灵 raceId={race_id}"
    return True, None

def item_still_claimable(state: dict[str, Any], item: dict[str, Any]) -> bool:
    kind = item["kind"]
    idx = int(item["index"])
    if kind == "dailyDay":
        return any(int(p["index"]) == idx and p["claimable"] for p in state["daily"]["dayPrizes"])
    if kind == "dailyWeek":
        return any(int(p["index"]) == idx and p["claimable"] for p in state["daily"]["weekPrizes"])
    if kind == "signFixed":
        return any(int(p["serverIndex"]) == idx and p["claimableFixed"] for p in state["sign"]["prizes"])
    if kind == "signSelect":
        return any(int(p["serverIndex"]) == idx and p["needsSelect"] for p in state["sign"]["prizes"])
    return False


def validate_live_strengthen_target(state: dict[str, Any], target: dict[str, Any]) -> str | None:
    if target.get("selectKind") != "CommonEnhancePrize":
        return None
    pid = int(target.get("petId") or 0)
    pet = next((p for p in (state["sign"].get("bagPets") or [])
                if int(p.get("id") or 0) == pid), None)
    if pet is None:
        return f"写前重读：神运极品目标精灵 id={pid} 不在背包候选列表"
    reach = pet.get("reachCombo")
    if reach is True:
        return f"写前重读：神运极品目标精灵 id={pid} 已达到神运极品养成"
    if reach is not False:
        detail = pet.get("reachComboError")
        return (
            f"写前重读：神运极品目标精灵 id={pid} 的 checkPetIsReachCombo"
            f" 无法确认为 false（值={reach!r}{'；' + str(detail) if detail else ''}），禁止写入"
        )
    if target.get("raceId") and int(pet.get("raceId") or 0) != int(target["raceId"]):
        return f"写前重读：目标精灵 id={pid} 的 raceId 与计划不一致"
    return None


def read_live_owned_snapshot(client: Any, preclaim: Any, wait_ms: int,
                              timings: dict[str, float], owned_cache: str,
                              *, source: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """实时读取背包+仓库并刷新拥有缓存；快照异常/为空/写入失败直接抛错，调用方须零写入中止。"""
    t0 = time.time()
    snapshot = client.eval(preclaim.build_owned_read_js(wait_ms))
    timings["snapshotSec"] = round(timings.get("snapshotSec", 0.0) + time.time() - t0, 2)
    if not isinstance(snapshot, dict):
        raise RuntimeError("实时拥有精灵快照不是对象")
    errors = [str(x) for x in (snapshot.get("errors") or []) if str(x)]
    if not snapshot.get("ok") or errors:
        raise RuntimeError("；".join(errors) or "实时拥有精灵快照 ok=false")
    pets = preclaim.snapshot_pets(snapshot)
    if not pets:
        raise RuntimeError("实时背包+仓库快照为空")
    refresh = preclaim.refresh_owned_from_snapshot(
        snapshot, out_path=owned_cache, source=source,
    )
    return pets, refresh


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="每日签到与每日活跃奖励接口包装（只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "sign", "claim", "select"], default="info",
                    help="info / sign / claim / select")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--select-task", help="签到自选任务契约 JSON（aoqi-op-guard.py 任务文件，放在仓库外）")
    ap.add_argument("--select-index", type=int, help="签到任选奖励 serverIndex（即第 N 天奖励档位 1..10）")
    ap.add_argument("--select-choice", help="运行契约 step 的界面选项名称（如「选TA：...」中的文字）")
    ap.add_argument("--select-race", type=int, help="目标精灵 raceId（按官方选项表匹配 ch）")
    ap.add_argument("--select-option", type=int, help="官方选项下标 ch（0..80/1，含材料补偿项）")
    ap.add_argument("--select-pet-id", type=int,
                    help="神运极品选项（偶数天 ch=0）的背包目标精灵实例 id（写入 pi）")
    ap.add_argument("--select-prereq-id", type=int,
                    help="PetOpen evoType=2 选项的前置精灵实例 id（1022_1 的 pi）；省略自动选择最优前置")
    ap.add_argument("--owned-cache", default=DEFAULT_OWNED_PATH,
                    help=f"拥有精灵缓存路径（PetOpen 预览校验与写前实时刷新，默认 {DEFAULT_OWNED_PATH}）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="相邻写请求间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    select_args = (args.select_index is not None or args.select_choice is not None
                   or args.select_race is not None or args.select_option is not None
                   or args.select_pet_id is not None or args.select_prereq_id is not None
                   or bool(args.select_task))
    if args.op != "select" and select_args:
        print("错误：--select-* 参数只能配合 --op select 使用", file=sys.stderr)
        return 2
    if args.op == "select":
        if args.select_index is None and (args.select_choice or args.select_race is not None
                                          or args.select_option is not None
                                          or args.select_pet_id is not None
                                          or args.select_prereq_id is not None):
            print("错误：指定 --select-choice/--select-race/--select-option/--select-pet-id/"
                  "--select-prereq-id 时必须同时提供 --select-index", file=sys.stderr)
            return 2
        if args.apply:
            if args.select_index is None:
                print("错误：--op select --apply 必须提供 --select-index", file=sys.stderr)
                return 2
            if not str(args.select_choice or "").strip():
                print("错误：--op select --apply 必须提供 --select-choice（界面选项名）", file=sys.stderr)
                return 2
            if not str(args.select_task or "").strip() or not os.path.isfile(args.select_task):
                print("错误：--op select --apply 必须提供存在的 --select-task 任务契约文件", file=sys.stderr)
                return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-daily/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
        "summary": {},
        "errors": [],
    }

    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp, headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60, settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()

        def read_state() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_read_js(args.wait_ms))
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_state(raw)

        def send_xt(req: dict[str, Any]) -> Any:
            t1 = time.time()
            resp = client.eval(build_xt_js(
                req["ext"], req["cmd"], req.get("payload") or {},
                args.wait_ms, bool(req.get("withCi")),
            ))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        pre_live_entries = None
        pre_live_preclaim = None
        if args.op == "select" and args.apply and args.select_index is not None:
            prize = next((p for p in (state.get("sign", {}).get("prizes") or [])
                          if int(p.get("serverIndex", -1)) == int(args.select_index)), None)
            if prize and int(prize.get("day") or 0) in (1, 3, 5, 7, 9):
                try:
                    pre_live_preclaim = load_preclaim_module()
                    pre_live_entries, pre_refresh = read_live_owned_snapshot(
                        client, pre_live_preclaim, args.wait_ms, timings, args.owned_cache,
                        source="aoqi-daily select preclaim",
                    )
                    result["ownedRefresh"] = pre_refresh
                except Exception as exc:
                    raise RuntimeError(
                        f"写前拥有精灵实时刷新/校验失败，已中止写入：{exc}"
                    ) from exc
        plan = make_plan(
            args.op, state, select_index=args.select_index, select_choice=args.select_choice,
            select_race=args.select_race, select_option=args.select_option,
            select_pet_id=args.select_pet_id, select_prereq_id=args.select_prereq_id,
            select_owned_path=args.owned_cache,
        )
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "items": len(plan.get("items") or []),
                "pendingSelect": plan.get("pendingSelect") or [],
                "target": plan.get("target"),
                "options": plan.get("options") or [],
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {
                "blockedReasons": plan.get("blockedReasons") or [],
                "pendingSelect": plan.get("pendingSelect") or [],
                "options": plan.get("options") or [],
            }
        elif args.op == "sign":
            req = plan["request"]
            resp = send_xt(req)
            result["writes"].append({"request": req, "response": resp})
            result["writeAttempted"] += 1
            status = _classify_response(resp)
            if status["ok"]:
                result["writeOk"] += 1
            elif status["ambiguous"]:
                result["ambiguousWrite"] += 1
            err = _response_error(resp)
            if err and not status["ambiguous"]:
                result["errors"].append(f"签到失败：{err}")
                result["ok"] = False
            else:
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                state_after = read_state()
                result["stateAfter"] = summarize_state(state_after)
                verified, verr = verify_sign_write(state_after, "sign", state)
                result["verified"] = verified
                if not verified:
                    msg = verr or "签到回读校验失败"
                    if status["ambiguous"]:
                        msg = f"写响应不确定且{msg}"
                    result["errors"].append(msg)
                    result["ok"] = False
                else:
                    result["applied"] = True
                    result["summary"] = result["stateAfter"]
                    result["ok"] = True
                    if status["ambiguous"]:
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
        elif args.op == "select":
            target = plan.get("target")
            current = read_state()
            live_reason = validate_live_strengthen_target(current, target) if target else None
            if not target or not item_still_claimable(current, target) or live_reason:
                result["stateAfter"] = summarize_state(current)
                reason = live_reason or "写前重读已不可领取或已领取"
                result["blocked"] = True
                result["blockedReasons"] = [f"写前重读：{reason}"]
                result["summary"] = {"wouldWrite": False, "blockedReasons": result["blockedReasons"]}
                result["ok"] = True
            else:
                preclaim = None
                pet_evo = None
                if target.get("selectKind") in ("PetOpen", "PetGain"):
                    try:
                        preclaim = pre_live_preclaim or load_preclaim_module()
                        pet_evo = load_pet_evo_module()
                        if pre_live_entries is not None:
                            live_entries = pre_live_entries
                        else:
                            live_entries, refresh = read_live_owned_snapshot(
                                client, preclaim, args.wait_ms, timings, args.owned_cache,
                                source="aoqi-daily select preclaim",
                            )
                            result["ownedRefresh"] = refresh
                        if target.get("selectKind") == "PetOpen":
                            entry = load_pet_evo_config().get(str(target.get("raceId")))
                            if not isinstance(entry, dict):
                                raise RuntimeError(f"缺少 raceId={target.get('raceId')} 官方 evo 配置")
                            evo_type = entry.get("evoType")
                            if evo_type == 1:
                                evo_arg: int | None = -1
                            elif evo_type in (2, 3):
                                evo_arg = (int(target["prereqId"])
                                           if target.get("prereqExplicit") else None)
                            else:
                                raise RuntimeError(f"不支持的 PetOpen evoType={evo_type!r}")
                            target["evoPlan"] = pet_evo.plan_evolve(
                                entry, live_entries, int(target["raceId"]), evo_arg,
                            )
                    except Exception as exc:
                        result["errors"].append(
                            f"写前拥有精灵实时刷新/校验失败，已中止写入：{exc}"
                        )
                        result["ok"] = False
                        target = None
                if target is not None:
                    try:
                        guard_select_step(args.select_task, target["guardChoice"])
                    except Exception as exc:
                        result["errors"].append(str(exc))
                        result["ok"] = False
                        target = None
                if target is not None:
                    req = target["request"]
                    t0 = time.time()
                    try:
                        resp = send_xt(req)
                    except Exception as exc:
                        resp = None
                        result["errors"].append(f"{target['label']} 写请求异常：{exc}")
                    timings["writeSec"] = round(time.time() - t0, 2)
                    status = WRITE_UTILS.classify_write_resp(resp, require_r=True)
                    result["writes"].append({
                        "kind": "signSelect", "day": target["day"], "choice": target["choice"],
                        "request": req, "response": resp, "class": status,
                    })
                    sign_write = result["writes"][-1]
                    result["writeAttempted"] += 1
                    result["writeOk"] += 1 if status["ok"] else 0
                    result["ambiguousWrite"] += 1 if status["ambiguous"] else 0
                    if status["ok"]:
                        result["ok"] = True
                    elif status["definiteFail"]:
                        result["errors"].append(
                            f"{target['label']} 写入失败：{status.get('error') or 'server r!=1'}"
                        )
                        result["ok"] = False
                    else:
                        result["warnings"].append(
                            f"{target['label']} 写响应不确定（{status.get('error') or 'unknown'}），继续只读回读确认"
                        )
                    if status["ok"] or status["ambiguous"]:
                        result["verified"] = False
                        time.sleep(max(0, args.throttle_ms) / 1000.0)
                        current = read_state()
                        result["stateAfter"] = summarize_state(current)
                        opened_ok, opened_err = verify_select_claim_opened(current, target)
                        if not opened_ok:
                            prefix = "写响应不确定且" if status["ambiguous"] else ""
                            result["errors"].append(
                                f"{target['label']} {prefix}回读校验失败：{opened_err or '未知原因'}"
                            )
                            result["ok"] = False
                        else:
                            evo_ok = True
                            evo_errs: list[str] = []
                            evo_info: dict[str, Any] | None = None
                            live_pets_after: list[dict[str, Any]] | None = None
                            select_kind = target.get("selectKind")
                            if select_kind == "PetOpen":
                                pi = target.get("petIndex")
                                pg = current["sign"].get("petGet") or []
                                pg_ok = pi is not None and int(pi) < len(pg) and bool(pg[int(pi)])
                                if not pg_ok:
                                    try:
                                        t0 = time.time()
                                        ar = client.eval(pet_evo.build_apply_js(target.get("evoPlan") or {}, args.wait_ms))
                                        timings["evoWriteSec"] = round(time.time() - t0, 2)
                                    except Exception as exc:
                                        ar = None
                                        evo_ok = False
                                        evo_errs.append(f"1022_1 调用失败：{exc}")
                                    if ar is not None:
                                        if not isinstance(ar, dict):
                                            evo_ok = False
                                            evo_errs.append("1022_1 调用返回非对象")
                                        else:
                                            evo_plan = target.get("evoPlan") or {}
                                            js_errors = list(ar.get("errors") or [])
                                            other_errors = [
                                                e for e in js_errors
                                                if not str(e).startswith("1022_1 写入失败: ")
                                                and not str(e).startswith("构造/发送 1022_1 失败: ")
                                            ]
                                            attempted = int(ar.get("writeAttempted") or 0)
                                            writ_ok_n = int(ar.get("writeOk") or 0)
                                            ambiguous = int(ar.get("ambiguousWrite") or 0)
                                            result["writeAttempted"] += attempted
                                            result["writeOk"] += writ_ok_n
                                            result["ambiguousWrite"] += ambiguous
                                            resp_evo = ar.get("response")
                                            resp_evo_class = WRITE_UTILS.classify_write_resp(resp_evo, require_r=True)
                                            after = ar.get("after") if isinstance(ar.get("after"), dict) else {}
                                            after_pets = preclaim.snapshot_pets({
                                                "pack": after.get("pack") or [],
                                                "warehouse": after.get("warehouse") or [],
                                            })
                                            verified_evo, v_errors = pet_evo.verify_after(evo_plan, ar, after_pets)
                                            response_ok = bool(resp_evo_class["ok"])
                                            readback_confirmed = bool(
                                                resp_evo_class["ambiguous"] and ambiguous > 0
                                                and verified_evo and not other_errors
                                            )
                                            evo_ok = bool(
                                                not other_errors
                                                and (response_ok or readback_confirmed)
                                                and verified_evo
                                            )
                                            evo_entry = {
                                                "kind": "petEvo", "day": target["day"],
                                                "raceId": target["raceId"], "choice": target["choice"],
                                                "plan": evo_plan, "response": resp_evo,
                                                "move": ar.get("move"),
                                                "errors": js_errors,
                                                "writeAttempted": attempted, "writeOk": writ_ok_n,
                                                "ambiguousWrite": ambiguous,
                                                "verified": evo_ok,
                                            }
                                            if readback_confirmed:
                                                evo_entry["verifiedByReadback"] = True
                                                result["verifiedByReadback"] = True
                                                result["ambiguousConfirmedWrite"] += 1
                                            result["writes"].append(evo_entry)
                                            if evo_ok:
                                                evo_info = {k: evo_plan.get(k) for k in ("mode", "pi", "targetRace", "evi", "ch")}
                                                ref_after = pet_evo.refresh_owned_after_apply(preclaim, after, args.owned_cache)
                                                result["ownedRefreshAfter"] = ref_after
                                                pet_evo.add_owned_refresh_warning(result, ref_after)
                                                live_pets_after = after_pets
                                                current = read_state()
                                                result["stateAfter"] = summarize_state(current)
                                            else:
                                                if other_errors:
                                                    evo_errs.extend(other_errors)
                                                if not response_ok and not readback_confirmed:
                                                    evo_errs.extend(js_errors or ["1022_1 响应失败"])
                                                if not verified_evo:
                                                    evo_errs.extend(v_errors)
                                if evo_ok and live_pets_after is None:
                                    try:
                                        live_pets_after, ref_after = read_live_owned_snapshot(
                                            client, preclaim, args.wait_ms, timings, args.owned_cache,
                                            source="aoqi-daily select after",
                                        )
                                        result["ownedRefreshAfter"] = ref_after
                                        pet_evo.add_owned_refresh_warning(result, ref_after)
                                    except Exception as exc:
                                        evo_ok = False
                                        evo_errs.append(f"写后拥有精灵实时快照失败：{exc}")
                            elif select_kind == "PetGain":
                                try:
                                    live_pets_after, ref_after = read_live_owned_snapshot(
                                        client, preclaim, args.wait_ms, timings, args.owned_cache,
                                        source="aoqi-daily select after",
                                    )
                                    result["ownedRefreshAfter"] = ref_after
                                    pet_evo.add_owned_refresh_warning(result, ref_after)
                                except Exception as exc:
                                    evo_ok = False
                                    evo_errs.append(f"写后拥有精灵实时快照失败：{exc}")
                            if evo_ok and select_kind in ("PetOpen", "PetGain"):
                                if live_pets_after is None:
                                    evo_ok = False
                                    evo_errs.append("缺少写后实时背包/仓库快照")
                                else:
                                    live_ok, live_err = verify_live_pet_owned(live_pets_after, target)
                                    if not live_ok:
                                        evo_ok = False
                                        evo_errs.append(live_err or "实时背包/仓库未找到目标精灵")
                            if not evo_ok:
                                prefix = "写响应不确定且" if status["ambiguous"] else ""
                                detail = "；".join(x for x in evo_errs if x) or "后续校验失败"
                                result["errors"].append(
                                    f"{target['label']} {prefix}后续校验失败：{detail}"
                                )
                                result["ok"] = False
                            else:
                                verified, verr = verify_claim_item(current, target)
                                if not verified:
                                    prefix = "写响应不确定且" if status["ambiguous"] else ""
                                    result["errors"].append(
                                        f"{target['label']} {prefix}回读校验失败：{verr or '未知原因'}"
                                    )
                                    result["ok"] = False
                                else:
                                    if status["ambiguous"]:
                                        sign_write["verifiedByReadback"] = True
                                        result["verifiedByReadback"] = True
                                        result["ambiguousConfirmedWrite"] += 1
                                    result["applied"] = True
                                    result["verified"] = True
                                    result["ok"] = True
                                    applied_info = {
                                        "kind": target["kind"], "index": target["index"],
                                        "day": target["day"], "label": target["label"],
                                        "selectKind": target.get("selectKind"),
                                        "option": target.get("option"),
                                        "petId": target.get("petId"),
                                        "petIndex": target.get("petIndex"),
                                        "evoType": target.get("evoType"),
                                        "raceId": target.get("raceId"), "choice": target["choice"],
                                        "request": req,
                                    }
                                    if evo_info:
                                        applied_info["evo"] = evo_info
                                        applied_info["evoVerified"] = True
                                    result["summary"]["applied"] = applied_info
                                    result["summary"]["pendingSelect"] = current["sign"].get("needsSelect") or []
        else:  # claim --apply
            items = list(plan.get("items") or [])
            if not items:
                result["ok"] = True
                result["summary"] = {
                    "appliedCount": 0,
                    "pendingSelect": plan.get("pendingSelect") or [],
                    "needsSignToday": plan.get("needsSignToday"),
                    "message": "当前没有可自动领取的固定奖励",
                }
            else:
                current = state
                all_verified = True
                applied_count = 0
                for item in items:
                    # 写前重新读取并校验；若前一笔已顺带领取则跳过，避免重复写。
                    current = read_state()
                    if not item_still_claimable(current, item):
                        result["writes"].append({
                            "kind": item["kind"], "index": item["index"], "label": item["label"],
                            "skipped": True, "reason": "写前重读已不可领取或已领取",
                        })
                        continue
                    req = item["request"]
                    resp = send_xt(req)
                    result["writes"].append({
                        "kind": item["kind"], "index": item["index"], "label": item["label"],
                        "request": req, "response": resp,
                    })
                    strict_one = item["kind"] in ("dailyDay", "dailyWeek")
                    result["writeAttempted"] += 1
                    status = _classify_response(resp, strict_one=strict_one)
                    if status["ok"]:
                        result["writeOk"] += 1
                    elif status["ambiguous"]:
                        result["ambiguousWrite"] += 1
                    err = _response_error(resp, strict_one=strict_one)
                    if err and not status["ambiguous"]:
                        result["errors"].append(f"{item['label']} 领取失败：{err}")
                        all_verified = False
                        break
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    current = read_state()
                    verified, verr = verify_claim_item(current, item)
                    if not verified:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(
                            f"{item['label']} {prefix}回读校验失败：{verr or '未知原因'}"
                        )
                        all_verified = False
                        break
                    applied_count += 1
                    if status["ambiguous"]:
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
                        result["writes"][-1]["verifiedByReadback"] = True
                result["stateAfter"] = summarize_state(current)
                result["verified"] = all_verified
                result["applied"] = applied_count > 0
                result["summary"] = {
                    "appliedCount": applied_count,
                    "pendingSelect": plan.get("pendingSelect") or [],
                    "needsSignToday": plan.get("needsSignToday"),
                }
                result["ok"] = all_verified
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    plan = result.get("plan") if isinstance(result.get("plan"), dict) else {}
    if args.op == "info":
        s = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        sign = s.get("sign") if isinstance(s.get("sign"), dict) else None
        daily = s.get("daily") if isinstance(s.get("daily"), dict) else None
        if sign is None or daily is None:
            print(f"info：失败（{'; '.join(result.get('errors') or ['未取得状态'])}）")
        else:
            print(f"签到：{sign['signDays']}/{sign['allSignDays']} 天，今日已签={sign['todaySigned']}，"
                  f"固定可领={len(sign['claimableFixed'])}，任选待选={len(sign['needsSelect'])}")
            print(f"每日活跃：今日 {daily['dayActiveValue']}（可领 {len(daily['claimableDay'])} 档），"
                  f"本周 {daily['weekActiveValue']}（可领 {len(daily['claimableWeek'])} 档）")
    elif result.get("blocked"):
        print(f"{args.op} 预览：阻断")
        for reason in (plan.get("blockedReasons") or []):
            print(f"  - {reason}")
    elif args.op == "sign" and not args.apply and plan:
        print("签到预览：允许签到（需 --apply --user-said）" if plan.get("allowed") else "签到预览：阻断")
    elif args.op == "claim" and not args.apply and plan:
        print(f"领取预览：固定可领 {len(plan.get('items') or [])} 项，任选待选 {len(plan.get('pendingSelect') or [])} 项"
              + ("" if plan.get("allowed") else "（阻断）"))
        for item in plan.get("items") or []:
            print(f"  - {item['label']}")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.op == "select" and not args.apply and plan:
        pending = plan.get("pendingSelect") or []
        print(f"签到自选预览：待选 {len(pending)} 项")
        for p in pending:
            print(f"  - 第 {p['day']} 天（bi {p['serverIndex']}）：{p['desc']}")
        target = plan.get("target")
        if target:
            print(f"  目标：第 {target['day']} 天 {target['label']}，ch={target['option']}")
        elif plan.get("options"):
            print("  可选操作项：")
            for opt in plan["options"]:
                suffix = ""
                if opt.get("available") is False:
                    suffix = f" [不可选：{opt.get('blockedReason') or '状态未知'}]"
                elif opt.get("state") == "available":
                    suffix = " [可选]"
                if "alreadyOpen" in opt:
                    suffix += f" po={opt.get('alreadyOpen')} pg={opt.get('alreadyGain')}"
                print(f"    ch={opt['option']} {opt['label']}{suffix}")
            cands = plan.get("candidatePets") or []
            if cands:
                print("  背包神运极品候选精灵：")
                for p in cands:
                    reach = "已达" if p.get("reachCombo") is True else (
                        "未知" if p.get("reachCombo") is None else "未达")
                    print(f"    id={p['id']} raceId={p['raceId']} Lv.{p.get('level', 0)} "
                          f"{p.get('name') or ''}（{reach}）")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.apply:
        print(f"{args.op}：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')} "
              f"applied={result.get('applied')}")
        summary = result.get("summary") or {}
        if summary.get("appliedCount") is not None:
            print(f"  已领取 {summary.get('appliedCount')} 项，任选待处理 {len(summary.get('pendingSelect') or [])} 项")
        if summary.get("applied"):
            print(f"  已选：{summary['applied'].get('label')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    elif result.get("errors"):
        print(f"{args.op}：失败（{'; '.join(result.get('errors') or [])}）")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())