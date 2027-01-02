#!/usr/bin/env python3
"""奥奇传说 H5 活动奖励只读预览与固定奖励领取接口包装。

默认只做只读查询：接收当前账号的「五日目标 / 关注Bilibili / 回归豪礼签到 /
回归豪礼收集奖励 / 回归回忆奖励 / 回归豪礼每日任务与兑换商店（含回归精灵可兑换项） /
回归豪礼抽皮肤（皮肤任选）/ 年费团队送豪礼 / 年费福利中心抽年费、试炼熔炉、年费预约 /
2027年费预热副本「禁忌之下，万古缄默」四期宝库」状态，
列出可领取项并写入仓库外 JSON。
只有显式 `--apply` 并点名 `--activities` 时才调用对应领取接口，相邻请求节流、
任一步失败即停，最后重新查询状态逐项校验是否真的到账。

硬约束：
- 仅支持固定奖励（Material 类）；遇到 Choice / 任选 / 自选奖励（例如回归签到
  第 3 天「指定精灵神运极品」或年费团队送豪礼 Strengthen / PetPool 档位）只标记为
  `needsSelect`，不自动领取，必须另走 `aoqi-op-guard.py` 的 `kind: select`
  门禁与用户确认流程后再显式传 `--select-*` / `--qjfk-*` / `--reback-skin-*` 参数领取。
- 回归豪礼抽皮肤 `reback-skin`（TAB3 `1039_1_0/1/2/3`）：默认只读预览；固定进度奖励在
  `--apply` 时领取，Choice 进度奖励默认只标记 `needsSelect` 并列出选项及可激活专属星迹的
  背包精灵；领取 Choice 进度奖励必须另走 `kind:select` 已批准契约，通过
  `--reback-skin-progress-task / -index / -option / -choice`（精灵分支另加 `-pet`，多链时加 `-chain`）
  选择并回读验证；抽奖必须显式传 `--reback-skin-draw N` 且 `--apply`（`--apply` 本身不自动抽奖），
  皮肤任选大奖必须另走 `kind:select` 已批准契约，通过 `--reback-skin-task / --reback-skin-option /
  --reback-skin-choice` 选择并回读验证。
- 年费福利中心 TAB1 抽年费 `yp-draw`、TAB3 试炼熔炉 `yp-forge`、TAB4 年费预约
  `yp-preorder` 只做只读状态预览，不自动抽奖、战斗、投票或领取；待领/待投票项
  标记为 `needsSelect` 或只读进度。
- 2027年费预热四期宝库 `yp-preview`（YPPV2026_Client，活动键 yearpaypreview2026，
  协议 1019_0/1019_1 ai=5919）：默认只读读取四币余额、今日/累计获取与 16 项宝库
  限购；只有显式 `--apply` 且提供 `--yp-preview-task`（kind:select 已批准契约）、
  `--yp-preview-plan` 与强化项 `--yp-preview-target` 才按计划逐笔兑换并回读校验。
- 奥奇之星 `star-rank`（排位之星/永恒之星/战力之星等 43 期配置，
  协议 `1008_20260327_aqs_0/1/2`）：单次 `_0` 返回全部 `act<id>` 状态，默认只读解析
  各活动进度奖励与宝箱次数；`--apply` 逐个活动调用 `_1` 领取全部已达进度奖励、
  `_2` 开启已有宝箱并回读校验，不处理排行榜结算奖励（结算后发奖）。
- 小诺生日会福利中心 TAB7「小诺生日通行证」`xnb-pass`（anniversarypass@20261127，
  协议 1019_0/1019_1 ai=5924；奖励 `bi` 按官方 `AnpPrize.serverId` 取 `ACTIVE_DEFINES.idN/idE`，
  免费第 n 档 `n-1`、付费第 n 档 `29+n`）：默认只读读取进度、3 项任务与 30 档免费/付费奖励；
  `--apply` 只自动领取已达成的免费固定材料奖励，付费档固定奖励需另加
  `--xnb-pass-include-paid` 且账号已购买同心臻礼；第 30 档免费强化（指定精灵源兽神觉
  提升1阶或源兽碎片×38 补偿）与付费任选奖励只标记 needsSelect，必须另走 `kind:select`
  已批准契约并通过 `--xnb-pass-task / --xnb-pass-level / --xnb-pass-tier / --xnb-pass-option /
  --xnb-pass-choice`（强化选项另配 `--xnb-pass-pet`）显式领取并回读校验。
- 年费团队送豪礼 `PetOpen` 可加 `--qjfk-evolve`（可选 `--qjfk-evolve-pet` 指定前置实例，
  领取前即校验实例与前置范围）在领取成功后同会话发送官方 `1022_1` 进化并回读；成功写请求或
  超时/不确定写回包后自动刷新拥有缓存，刷新失败写入 `warnings/cacheStale` 与 `refreshFailed`
  待办，`--strict-refresh` 时返回退出码 3。
- 默认走已登录页面的 CDP；`--headless` 会另起登录并可能顶号，仅用户允许时使用。
- 结果只写仓库外，禁止提交账号数据。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity.json")
SUPPORTED = ["fiveday", "bilibili", "reback-login", "reback-collect", "reback-memory", "reback-task", "reback-skin", "qjfk",
             "yp-draw", "yp-forge", "yp-preorder", "yp-preview", "xnb-pass", "star-rank"]


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    preclaim,  # noqa: E402
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.activity_data import (  # noqa: E402,F401
    ACTIVITY_JS_TEMPLATE,
    AQSTAR_CONFIG,
    AQSTAR_GET_INFO_CMD,
    AQSTAR_GET_PRIZE_CMD,
    AQSTAR_GET_TREASURE_CMD,
    BILI_PRIZES,
    FDG_TASK_META,
    FDG_TASKS,
    QJFK_ACT_ID,
    QJFK_MATERIAL_NAMES,
    QJFK_PET_POOL_RAW,
    QJFK_PUT_RACE_IDS,
    REBACK_COLLECT_RULES,
    REBACK_ENHANCE_CANDIDATES,
    REBACK_ENHANCE_COMBO,
    REBACK_ENHANCE_RULES,
    REBACK_LOGIN_CHOICE_RULES,
    REBACK_LOGIN_RULES,
    REBACK_MEMORY_RULES,
    REBACK_SKIN_BIG_PRIZE_INDEX,
    REBACK_SKIN_BIG_PRIZE_LIMIT,
    REBACK_SKIN_BIG_PRIZE_OPTIONS,
    REBACK_SKIN_BIG_PRIZE_PITY,
    REBACK_SKIN_COMPENSATION_MATERIAL,
    REBACK_SKIN_DRAW_COST,
    REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS,
    REBACK_SKIN_LV4,
    REBACK_SKIN_NICKNAME_OPTIONS,
    REBACK_SKIN_PROGRESS_RULES_LV4,
    REBACK_SKIN_STRENGTHEN_COMBO,
    REBACK_SKIN_STRENGTHEN_OPTIONS,
    REBACK_TASK_LV4_TYPES,
    XNB_PASS_ACT_ID,
    XNB_PASS_FREE_RAW,
    XNB_PASS_MAX_PROGRESS,
    XNB_PASS_NAMES,
    XNB_PASS_PAID_RAW,
    XNB_PASS_SUB_ACT_ID,
    XNB_PASS_TASKS,
    YP_DRAW_ACT_ID,
    YP_DRAW_KOI_WEEK_LIMIT,
    YP_DRAW_RECEIVE_BI,
    YP_DRAW_REWARDS,
    YP_DRAW_STRENGTHEN_PARAMS,
    YP_DRAW_WEEK_MAX_GAIN,
    YP_FORGE_ACT_ID,
    YP_FORGE_HIGH_STAGES,
    YP_FORGE_LOW_STAGES,
    YP_FORGE_REWARDS,
    YP_FORGE_TOTAL_SEAL,
    YP_PREORDER_ACT_ID,
    YP_PREORDER_DEADLINE,
    YP_PREORDER_NAMES,
    YP_PREORDER_ORDER_PRICE,
    YP_PREORDER_ROUNDS,
    YP_PREORDER_START_DATE,
    YP_PREVIEW_ACT_ID,
    YP_PREVIEW_COIN_IDS,
    YP_PREVIEW_COIN_NAMES,
    YP_PREVIEW_GOODS,
    YP_PREVIEW_WEEKS,
)


def _load_exchange_policy():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import exchange_policy
    return exchange_policy


EXCHANGE_POLICY = _load_exchange_policy()


def _load_pet_acquire_utils():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import pet_acquire
    return pet_acquire


PET_ACQUIRE = _load_pet_acquire_utils()


for _fdg_rule in FDG_TASKS:
    _fdg_meta = FDG_TASK_META.get(int(_fdg_rule["id"])) or {}
    _fdg_rule["desc"] = _fdg_meta.get("desc") or ""
    _fdg_rule["prizes"] = _fdg_meta.get("prizes") or ""

def _load_experience_fruit_prize_names(path: str | None = None) -> dict[str, str]:
    path = path or os.path.join(HERE, "data", "experience-fruits.json")
    try:
        data = WRITE_UTILS.load_json_object(path, label="经验果配置")
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise RuntimeError("经验果配置 items 必须是数组")
    names: dict[str, str] = {}
    for pos, x in enumerate(raw_items):
        if not isinstance(x, dict):
            raise RuntimeError(f"经验果配置 items[{pos}] 必须是对象")
        try:
            typ = int(x.get("type") if x.get("type") is not None else 4)
            iid = int(x.get("id") or 0)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"经验果配置 items[{pos}] 条目非法：{exc}") from exc
        name = str(x.get("name") or "").strip()
        if typ <= 0 or iid <= 0 or not name:
            raise RuntimeError(f"经验果配置 items[{pos}] 的 type/id/name 非法：{x!r}")
        names[f"{typ}:{iid}"] = name
    if not names:
        raise RuntimeError("经验果配置为空")
    return names


# 官方奖励 material type/id -> 可读名称（来自 H5 materialdata / 经验果目录；未知类型保留原始编号）
FDG_PRIZE_NAMES = {
    **_load_experience_fruit_prize_names(),
    "4:731": "100万经验果", "4:974": "10万经验果",
    "4:1384": "经验元魂", "4:1098": "潜能果",
    "8:1": "金币", "8:33": "金豆",
    "120:200048": "随机1级传说石",
}


def build_fdg_task_detail(task_id: int) -> dict:
    rule = next((r for r in FDG_TASKS if int(r.get("id") or 0) == int(task_id)), None)
    meta = FDG_TASK_META.get(int(task_id)) or {}
    rewards = []
    for seg in str(meta.get("prizes") or "").split("#"):
        parts = seg.split(":")
        if len(parts) != 3:
            continue
        typ, iid, count = parts
        name = FDG_PRIZE_NAMES.get(f"{typ}:{iid}") or f"类型{typ}#{iid}"
        try:
            triples = {"type": int(typ), "id": int(iid), "count": int(count), "name": name}
        except ValueError:
            continue
        rewards.append(triples)
    return {
        "id": int(task_id),
        "tab": meta.get("tab") or (rule or {}).get("tab"),
        "need": (rule or {}).get("need"),
        "desc": meta.get("desc") or "",
        "prizes": meta.get("prizes") or "",
        "rewards": rewards,
    }


def attach_fiveday_details(val: dict) -> None:
    """给五日目标结果附上任务描述与奖励内容，避免只看任务 id 就领取。"""
    acts = val.get("activities") or {}
    act = acts.get("fiveday") if isinstance(acts, dict) else None
    if not isinstance(act, dict):
        return
    act["claimableDetails"] = [build_fdg_task_detail(i) for i in (act.get("claimable") or [])]
    act["claimedDetails"] = [build_fdg_task_detail(i) for i in (act.get("claimed") or [])]
    final = act.get("final") or {}
    act["remainingDetails"] = [build_fdg_task_detail(i) for i in (final.get("claimableIds") or [])]


for _g in YP_PREVIEW_GOODS:
    EXCHANGE_POLICY.annotate_item(_g)


def _parse_qjfk_pet_pool(raw: str) -> list[dict]:
    pool = []
    for idx, line in enumerate(raw.strip().splitlines()):
        parts = line.split(" ", 3)
        if len(parts) != 4:
            raise ValueError(f"bad QJFK_PET_POOL_RAW line {idx}: {line!r}")
        kind, race, prereq_raw, short = parts
        if kind not in ("PetOpen", "PetGain"):
            raise ValueError(f"bad QJFK_PET_POOL kind: {kind}")
        prereq = [] if prereq_raw == "-" else [int(x) for x in prereq_raw.split(",") if x]
        if kind == "PetOpen" and not prereq:
            raise ValueError(f"PetOpen candidate missing prereq: {race}")
        if kind == "PetGain" and prereq:
            raise ValueError(f"PetGain candidate must not have prereq: {race}")
        pool.append({
            "poolIndex": idx,
            "kind": kind,
            "raceId": int(race),
            "name": "[灵初]" + short,
            "prereq": prereq,
        })
    return pool


QJFK_PET_POOL = _parse_qjfk_pet_pool(QJFK_PET_POOL_RAW)
QJFK_PET_POOL_PARAMS = "|".join(f"{p['kind']}:{p['raceId']}" for p in QJFK_PET_POOL)
QJFK_PET_POOL_BY_RACE = {p["raceId"]: p for p in QJFK_PET_POOL}


def qjfk_pet_pool_candidate(race_id: int) -> dict | None:
    """按 raceId 返回年费团队送豪礼精灵池候选；只能匹配官方池内候选。"""
    return QJFK_PET_POOL_BY_RACE.get(int(race_id))


def qjfk_pet_evo_entry(race_id: int) -> dict | None:
    """读取官方 pet-evo-config 中目标的进化配置；配置缺失或损坏直接报错。"""
    return PET_ACQUIRE.evo_entry(int(race_id))


QJFK_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")


def _enrich_qjfk_pet_pool() -> None:
    """补齐官方 evoType/directNew，供 PetOpen 候选判断能否无前置直接新获得。"""
    for p in QJFK_PET_POOL:
        if p["kind"] != "PetOpen":
            p["evoType"] = 0
            p["directNew"] = p["kind"] == "PetGain"
            continue
        entry = qjfk_pet_evo_entry(p["raceId"])
        if not isinstance(entry, dict):
            raise ValueError(f"官方进化配置缺少 raceId={p['raceId']}，拒绝加载候选池")
        raw_type = entry.get("evoType")
        if isinstance(raw_type, bool):
            raise ValueError(f"官方进化配置 evoType 非法：raceId={p['raceId']}")
        try:
            evo_type = int(raw_type)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"官方进化配置 evoType 非法：raceId={p['raceId']}") from exc
        if evo_type not in (1, 2, 3):
            raise ValueError(f"官方进化配置 evoType 不支持：raceId={p['raceId']} evoType={evo_type}")
        p["evoType"] = evo_type
        p["directNew"] = evo_type in (1, 3)


_enrich_qjfk_pet_pool()
QJFK_REWARDS = [
    {"index": 0, "serverIndex": 0, "name": "啾莉亚豪礼2选1", "time": "20261211", "cost": 2000, "options": [
        {"index": 0, "serverIndex": 0, "rewardType": "Material", "desc": "经验×4000000", "params": "140:1:4000000"},
        {"index": 1, "serverIndex": 1, "rewardType": "Material", "desc": "神觉源灵×2000", "params": "4:3091:2000"},
    ]},
    {"index": 1, "serverIndex": 1, "name": "希文豪礼2选1", "time": "20261211", "cost": 2000, "options": [
        {"index": 0, "serverIndex": 0, "rewardType": "PetPool", "desc": "指定A/S/SS精灵任选1只", "params": QJFK_PET_POOL_PARAMS},
        {"index": 1, "serverIndex": 73, "rewardType": "Material", "desc": "聚星精华×200", "params": "4:2078:200"},
    ]},
    {"index": 2, "serverIndex": 2, "name": "露弥安豪礼2选1", "time": "20261211", "cost": 2000, "options": [
        {"index": 0, "serverIndex": 0, "rewardType": "Strengthen", "desc": "指定精灵源兽升阶*1", "params": "92$1?4:1359:38"},
        {"index": 1, "serverIndex": 1, "rewardType": "Strengthen", "desc": "指定精灵升至全满超凡入圣天赋*1", "params": "62?4:1248:1"},
    ]},
    {"index": 3, "serverIndex": 3, "name": "啾莉亚豪礼2选1", "time": "20261218", "cost": 2000, "options": [
        {"index": 0, "serverIndex": 0, "rewardType": "Material", "desc": "经验元魂×200", "params": "4:1384:200"},
        {"index": 1, "serverIndex": 1, "rewardType": "Material", "desc": "聚星石×200", "params": "4:2076:200"},
    ]},
    {"index": 4, "serverIndex": 4, "name": "希文豪礼2选1", "time": "20261218", "cost": 2000, "options": [
        {"index": 0, "serverIndex": 0, "rewardType": "PetPool", "desc": "指定A/S/SS精灵任选1只", "params": QJFK_PET_POOL_PARAMS},
        {"index": 1, "serverIndex": 73, "rewardType": "Material", "desc": "聚星精华×200", "params": "4:2078:200"},
    ]},
    {"index": 5, "serverIndex": 5, "name": "露弥安豪礼2选1", "time": "20261218", "cost": 2000, "options": [
        {"index": 0, "serverIndex": 0, "rewardType": "Strengthen", "desc": "指定精灵源兽升阶*1", "params": "92$1?4:1359:38"},
        {"index": 1, "serverIndex": 1, "rewardType": "Strengthen", "desc": "指定精灵升至全满超凡入圣天赋*1", "params": "62?4:1248:1"},
    ]},
]


def qjfk_material_grant(params: str | None) -> dict | None:
    parts = str(params or "").split(":")
    if len(parts) != 3:
        return None
    try:
        typ, iid, count = (int(x) for x in parts)
    except ValueError:
        return None
    if typ <= 0 or iid <= 0 or count <= 0:
        return None
    key = f"{typ}:{iid}"
    name = QJFK_MATERIAL_NAMES.get(key, f"材料 {key}")
    return {"type": typ, "id": iid, "count": count, "name": name, "label": f"{name}×{count}"}


def build_reback_task_rules() -> list[dict]:
    rules: list[dict] = []
    for t in REBACK_TASK_LV4_TYPES:
        for idx in range(t["count"]):
            need = t["first"] + idx * t["step"]
            rules.append({
                "type": t["type"], "index": idx, "need": need,
                "desc": f"{t['name']}{need}{t['unit']}", "reward": t["reward"],
                "taskName": t["name"], "unit": t["unit"],
            })
    return rules


REBACK_TASK_RULES_LV4 = build_reback_task_rules()

# 回归兑换商店静态表、拥有缓存读取与可获取性标注由 aoqi.reback_exchange 统一提供。
from aoqi.reback_exchange import (  # noqa: E402,F401
    DEFAULT_OWNED_PATH,
    REBACK_DAIBI_NAMES,
    REBACK_EXCHANGE_FORBIDDEN_GOODS,
    REBACK_EXCHANGE_GOOD_KIND_LABELS,
    REBACK_EXCHANGE_GOODS_LV4,
    REBACK_EXCHANGE_GOODS_PRIORITY,
    REBACK_EXCHANGE_PET_META,
    REBACK_EXCHANGE_PETS_LV4,
    REBACK_EXCHANGE_SHOP_ID,
    REBACK_EXCHANGE_TAB_NAMES,
    REBACK_EXCHANGE_TYPE_LABELS,
    annotate_exchange_offer,
    annotate_reback_exchange,
    load_owned_races,
    summarize_exchange_pets,
)


def xnb_pass_material_grant(params: str) -> dict:
    """解析官方 Material 奖励串 type:id:count（忽略尾部附加标记）。"""
    parts = str(params or "").split(",")[0].split(":")
    if len(parts) < 3:
        raise ValueError(f"Material 参数格式错误：{params!r}")
    typ, iid, count = int(parts[0]), int(parts[1]), int(parts[2])
    name = XNB_PASS_NAMES.get(f"{typ}:{iid}")
    if not name and typ == 24:
        name = f"源兽{iid}"
    if not name and typ == 120:
        name = "随机守护石"
    if not name:
        name = f"类型{typ}#{iid}"
    return {"type": typ, "id": iid, "count": count, "name": name, "label": f"{name}×{count}"}


def _build_xnb_pass_levels() -> tuple[list[dict], list[dict]]:
    free_levels: list[dict] = []
    for raw in XNB_PASS_FREE_RAW:
        level, kind, params = int(raw[0]), str(raw[1]), str(raw[2])
        # 官方 AnpPrize.serverId 免费档取 ACTIVE_DEFINES.idN（0..29），即 level - 1。
        rec: dict = {"level": level, "serverIndex": level - 1, "need": level * 100, "kind": kind}
        if kind == "Strengthen":
            rec.update({
                "combo": params,
                "label": "指定精灵源兽神觉提升1阶",
                "candidates": [int(x) for x in raw[4]],
                "compensation": xnb_pass_material_grant(raw[3]),
            })
        else:
            grant = xnb_pass_material_grant(params)
            rec.update({"params": params, "grant": grant, "label": grant["label"]})
        free_levels.append(rec)
    paid_levels: list[dict] = []
    for raw in XNB_PASS_PAID_RAW:
        level, kind, payload = int(raw[0]), str(raw[1]), raw[2]
        # 官方 AnpPrize.serverId 付费档取 ACTIVE_DEFINES.idE（30..59），即 29 + level。
        rec = {"level": level, "serverIndex": 29 + level, "need": level * 100, "kind": kind}
        if kind == "Material":
            grant = xnb_pass_material_grant(payload)
            rec.update({"params": payload, "grant": grant, "label": grant["label"]})
        else:
            options: list[dict] = []
            for idx, code in enumerate(payload):
                code = str(code)
                if code.isdigit():
                    options.append({"option": idx, "kind": "PetSkin", "skinId": int(code), "label": f"皮肤 {code}"})
                else:
                    grant = xnb_pass_material_grant(code)
                    options.append({"option": idx, "kind": "Material", "params": code,
                                    "grant": grant, "label": grant["label"]})
            rec.update({"label": "任选奖励", "options": options})
        paid_levels.append(rec)
    return free_levels, paid_levels


XNB_PASS_FREE, XNB_PASS_PAID = _build_xnb_pass_levels()


def load_api_module():
    return api_client


def load_preclaim_refresh_module():
    return preclaim


def needs_owned_refresh_before_apply(activities: list[str], select: dict | None,
                                     qjfk_select: dict | None,
                                     yp_preview_plan: list[dict] | None = None,
                                     xnb_pass_select: dict | None = None) -> bool:
    """领取/选择精灵相关写操作前必须刷新拥有精灵；固定道具奖励与 qjfk Material 自选不强制。"""
    if select or xnb_pass_select or (qjfk_select and qjfk_select.get("rewardType") in ("Strengthen", "PetPool")):
        return True
    if yp_preview_plan and any(r.get("kind") == "Strengthen" for r in yp_preview_plan):
        return True
    return "reback-task" in (activities or [])


def parse_activities(value: str | None) -> list[str]:
    if not value:
        return list(SUPPORTED)
    names = [x.strip() for x in str(value).replace("，", ",").split(",") if x.strip()]
    if not names:
        raise SystemExit("--activities 不能为空")
    bad = [x for x in names if x not in SUPPORTED]
    if bad:
        raise SystemExit(f"不支持的活动：{', '.join(bad)}（可选：{', '.join(SUPPORTED)}）")
    out: list[str] = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def build_activity_js(activities: list[str], apply: bool, throttle_ms: int, wait_ms: int,
                      select: dict | None = None, qjfk_select: dict | None = None,
                      reback_skin_select: dict | None = None, reback_skin_draw: int = 0,
                      reback_skin_progress_select: dict | None = None,
                      yp_preview_plan: list[dict] | None = None,
                      xnb_pass_include_paid: bool = False,
                      xnb_pass_select: dict | None = None) -> str:
    cfg = {
        "activities": activities,
        "apply": bool(apply),
        "throttleMs": max(0, int(throttle_ms)),
        "waitMs": max(1000, int(wait_ms)),
        "fdgTasks": FDG_TASKS,
        "biliPrizes": BILI_PRIZES,
        "rebackLoginRules": REBACK_LOGIN_RULES,
        "rebackCollectRules": {str(k): v for k, v in REBACK_COLLECT_RULES.items()},
        "rebackMemoryRules": {str(k): v for k, v in REBACK_MEMORY_RULES.items()},
        "rebackTaskRules": {"4": REBACK_TASK_RULES_LV4},
        "rebackExchangeShopId": REBACK_EXCHANGE_SHOP_ID,
        "rebackExchangePets": REBACK_EXCHANGE_PETS_LV4,
        "rebackExchangeGoods": REBACK_EXCHANGE_GOODS_LV4,
        "rebackExchangeGoodKindLabels": REBACK_EXCHANGE_GOOD_KIND_LABELS,
        "rebackDaibiNames": {str(k): v for k, v in REBACK_DAIBI_NAMES.items()},
        "rebackExchangeTabNames": {str(k): v for k, v in REBACK_EXCHANGE_TAB_NAMES.items()},
        "rebackSkinProgressRules": {"4": REBACK_SKIN_PROGRESS_RULES_LV4},
        "rebackSkinExclusiveTraceRaceIds": REBACK_SKIN_EXCLUSIVE_TRACE_RACE_IDS,
        "rebackSkinBigPrizeIndex": REBACK_SKIN_BIG_PRIZE_INDEX,
        "rebackSkinBigPrizeOptions": REBACK_SKIN_BIG_PRIZE_OPTIONS,
        "rebackSkinBigPrizePity": REBACK_SKIN_BIG_PRIZE_PITY,
        "rebackSkinDrawCost": REBACK_SKIN_DRAW_COST,
        "rebackSkinDraw": max(0, int(reback_skin_draw or 0)),
        "qjfkRewards": QJFK_REWARDS,
        "qjfkPutRaceIds": QJFK_PUT_RACE_IDS,
        "qjfkPetPool": QJFK_PET_POOL,
        "ypDrawActId": YP_DRAW_ACT_ID,
        "ypDrawWeekMaxGain": YP_DRAW_WEEK_MAX_GAIN,
        "ypDrawKoiWeekLimit": YP_DRAW_KOI_WEEK_LIMIT,
        "ypDrawReceiveBi": YP_DRAW_RECEIVE_BI,
        "ypDrawStrengthenParams": YP_DRAW_STRENGTHEN_PARAMS,
        "ypForgeActId": YP_FORGE_ACT_ID,
        "ypForgeTotalSeal": YP_FORGE_TOTAL_SEAL,
        "ypForgeLowStages": YP_FORGE_LOW_STAGES,
        "ypForgeHighStages": YP_FORGE_HIGH_STAGES,
        "ypForgeRewards": YP_FORGE_REWARDS,
        "ypPreorderActId": YP_PREORDER_ACT_ID,
        "ypPreorderOrderPrice": YP_PREORDER_ORDER_PRICE,
        "ypPreorderStartDate": YP_PREORDER_START_DATE,
        "ypPreorderDeadline": YP_PREORDER_DEADLINE,
        "ypPreorderRounds": YP_PREORDER_ROUNDS,
        "ypPreorderNames": YP_PREORDER_NAMES,
        "ypPreviewActId": YP_PREVIEW_ACT_ID,
        "ypPreviewCoinIds": YP_PREVIEW_COIN_IDS,
        "ypPreviewCoinNames": YP_PREVIEW_COIN_NAMES,
        "ypPreviewWeeks": YP_PREVIEW_WEEKS,
        "ypPreviewGoods": YP_PREVIEW_GOODS,
        "ypPreviewPlan": yp_preview_plan or [],
        "xnbPassActId": XNB_PASS_ACT_ID,
        "xnbPassSubActId": XNB_PASS_SUB_ACT_ID,
        "xnbPassMaxProgress": XNB_PASS_MAX_PROGRESS,
        "xnbPassTasks": XNB_PASS_TASKS,
        "xnbPassFree": XNB_PASS_FREE,
        "xnbPassPaid": XNB_PASS_PAID,
        "xnbPassIncludePaid": bool(xnb_pass_include_paid),
        "starRankGetInfoCmd": AQSTAR_GET_INFO_CMD,
        "starRankGetPrizeCmd": AQSTAR_GET_PRIZE_CMD,
        "starRankGetTreasureCmd": AQSTAR_GET_TREASURE_CMD,
        "starRankConfig": AQSTAR_CONFIG,
    }
    if xnb_pass_select:
        cfg["xnbPassSelect"] = xnb_pass_select
    if select:
        cfg["select"] = select
    if qjfk_select:
        cfg["qjfkSelect"] = qjfk_select
    if reback_skin_select:
        cfg["rebackSkinSelect"] = reback_skin_select
    if reback_skin_progress_select:
        cfg["rebackSkinProgressSelect"] = reback_skin_progress_select
    js = WRITE_UTILS.inject_write_resp_classifier(ACTIVITY_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def _nonneg_int(value: object) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def summarize(val: dict, active_only: bool = False) -> dict:
    acts = val.get("activities") or {}
    counts = WRITE_UTILS.summarize_write_counts(
        _nonneg_int(val.get("writeAttempted")), _nonneg_int(val.get("writeOk")),
        _nonneg_int(val.get("ambiguousWrite")), _nonneg_int(val.get("ambiguousConfirmedWrite")),
    )
    summary: dict = {
        "ok": bool(val.get("ok")),
        "applied": bool(val.get("applied")),
        "activities": {},
        "errors": val.get("errors") or [],
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
    }
    filtered_unavailable = []
    for name, act in acts.items():
        item: dict = {"ok": act.get("ok"), "failed": act.get("failed")}
        if act.get("unavailable"):
            item["available"] = False
            item["unavailable"] = act.get("unavailable")
        if active_only and item.get("available") is False:
            filtered_unavailable.append(name)
            continue
        if name == "fiveday":
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
            item["claimableDetails"] = act.get("claimableDetails") or [build_fdg_task_detail(i) for i in (act.get("claimable") or [])]
            item["claimedDetails"] = act.get("claimedDetails") or [build_fdg_task_detail(i) for i in (act.get("claimed") or [])]
        elif name == "bilibili":
            item["fans"] = (act.get("initial") or {}).get("fans")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        elif name == "reback-login":
            item["claimableFixed"] = len(act.get("claimable") or [])
            item["claimableDetails"] = act.get("claimableDetails") or []
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = len(act.get("claimed") or [])
            item["claimedDetails"] = (act.get("claimedDetails")
                                      or (act.get("initial") or {}).get("claimedDetails") or [])
            item["remainingFixed"] = ((act.get("final") or {}).get("claimableCount", item["claimableFixed"])
                                      if act.get("final") else item["claimableFixed"])
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "choice": sel.get("choice"),
                    "petId": sel.get("petId"), "verified": sel.get("verified"),
                    "error": sel.get("error"), "before": sel.get("before"), "after": sel.get("after"),
                }
        elif name == "reback-collect":
            item["totalScore"] = (act.get("initial") or {}).get("totalScore")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["items"] = [x.get("desc") for x in (act.get("items") or [])]
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        elif name == "reback-memory":
            ini = act.get("initial") or {}
            item["lv"] = ini.get("lv")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimableDetails"] = act.get("items") or []
            item["items"] = [x.get("rewardDesc") for x in (act.get("items") or []) if isinstance(x, dict)]
            item["claimed"] = len(act.get("claimed") or [])
            item["claimedDetails"] = act.get("claimedDetails") or ini.get("claimedDetails") or []
            item["remaining"] = ((act.get("final") or {}).get("claimableCount", item["claimable"])
                                 if act.get("final") else item["claimable"])
        elif name == "reback-skin":
            ini = act.get("initial") or {}
            item["lv"] = ini.get("lv")
            item["daibiBalance"] = ini.get("daibiBalance")
            item["totalDaibi"] = ini.get("totalDaibi")
            item["progressValue"] = ini.get("progressValue")
            item["bigPrizePending"] = ini.get("pendingSelect")
            item["bigPrizeProgress"] = ini.get("bigPrizeProgress")
            item["bigPrizePityDrawsRemaining"] = ini.get("bigPrizePityDrawsRemaining")
            item["bigPrizeOptions"] = act.get("options") or act.get("initialOptions") or []
            item["progress"] = act.get("progress") or ini.get("progress") or []
            item["eligiblePets"] = act.get("eligiblePets") or []
            if act.get("finalEligiblePets") is not None:
                item["finalEligiblePets"] = act.get("finalEligiblePets")
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = len((act.get("final") or {}).get("fixedClaimable") or []) if act.get("final") else item["claimable"]
            if act.get("draws"):
                item["draws"] = [{"ok": d.get("ok"), "dl": d.get("dl")} for d in (act.get("draws") or [])]
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "choice": sel.get("choice"),
                    "option": (sel.get("option") or {}).get("index"),
                    "verified": sel.get("verified"), "error": sel.get("error"),
                }
            if act.get("progressSelect"):
                ps = act["progressSelect"]
                item["progressSelect"] = {
                    "ok": ps.get("ok"), "index": ps.get("index"), "choice": ps.get("choice"),
                    "optionIndex": (ps.get("option") or {}).get("option"), "kind": ps.get("kind"),
                    "payload": ps.get("payload"), "verified": ps.get("verified"),
                    "petBefore": ps.get("petBefore"), "petAfter": ps.get("petAfter"),
                }
        elif name == "reback-task":
            ini = act.get("initial") or {}
            tasks = act.get("claimableTasks") or act.get("claimable") or []
            pets = act.get("exchangeablePets") or []
            item["lv"] = ini.get("lv")
            item["claimable"] = len(tasks)
            item["claimableTasks"] = tasks
            item["claimed"] = len(act.get("claimed") or [])
            item["claimedTasks"] = act.get("claimed") or []
            item["remaining"] = (act.get("final") or {}).get("dailyClaimableCount", item["claimable"]) if act.get("final") else item["claimable"]
            item["dailyDoneCount"] = (act.get("final") or {}).get("dailyDoneCount", ini.get("dailyDoneCount"))
            item["taskProgress"] = (act.get("final") or {}).get("taskProgress", ini.get("taskProgress"))
            item["exchangeCurrencies"] = (act.get("final") or {}).get("exchangeCurrencies", ini.get("exchangeCurrencies") or {})
            item["exchangeablePets"] = pets
            item["exchangeablePetCount"] = len(pets)
            goods = act.get("exchangeableGoods") or []
            item["exchangeableGoods"] = goods
            item["exchangeableGoodCount"] = len(goods)
            item["exchangeRewardSummary"] = act.get("exchangeRewardSummary") or summarize_exchange_pets(pets)
            item["exchangeOwnedCache"] = act.get("exchangeOwnedCache")
            item["note"] = act.get("note")
        elif name == "yp-draw":
            ini = act.get("initial") or {}
            item["readOnly"] = True
            item["tokens"] = ini.get("tokens")
            item["totalDraws"] = ini.get("totalDraws")
            item["weeklyCount"] = ini.get("weeklyCount")
            item["koiObtained"] = ini.get("koiObtained")
            item["koiWeeklyRemaining"] = ini.get("koiWeeklyRemaining")
            item["bigRewards"] = ini.get("bigRewards") or []
            item["pendingClaim"] = ini.get("pendingClaim")
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = item["claimable"]
        elif name == "yp-forge":
            ini = act.get("initial") or {}
            item["readOnly"] = True
            item["lowPassed"] = ini.get("lowPassed")
            item["lowTotal"] = ini.get("lowTotal")
            item["highPassed"] = ini.get("highPassed")
            item["highTotal"] = ini.get("highTotal")
            item["highProgressRaw"] = ini.get("highProgressRaw")
            item["myRank"] = ini.get("myRank")
            item["claimed"] = act.get("claimed") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["remaining"] = item["claimable"]
            if act.get("note"):
                item["note"] = act["note"]
        elif name == "yp-preorder":
            ini = act.get("initial") or {}
            item["readOnly"] = True
            item["hadOrder"] = ini.get("hadOrder")
            item["totalOrders"] = ini.get("totalOrders")
            item["hadVote"] = ini.get("hadVote")
            item["voteRound"] = ini.get("voteRound")
            item["voteOptions"] = ini.get("voteOptions") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = item["claimable"]
            if act.get("note"):
                item["note"] = act["note"]
        elif name == "yp-preview":
            ini = act.get("initial") or {}
            item["readOnly"] = bool(act.get("readOnly"))
            item["coins"] = act.get("coins") or ini.get("coins")
            item["weeks"] = act.get("weeks") or ini.get("weeks") or []
            all_goods = act.get("goods") or ini.get("goods") or []
            item["exchangeableGoods"] = act.get("exchangeableGoods") or []
            item["exchangeableGoodCount"] = len(item["exchangeableGoods"])
            item["soldOutGoodCount"] = sum(
                1 for g in all_goods
                if isinstance(g, dict) and g.get("remainingTimes") == 0
            )
            item["forbiddenGoodCount"] = sum(
                1 for g in all_goods
                if isinstance(g, dict) and g.get("forbiddenReason")
            )
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = 0
            if act.get("plan") is not None:
                item["plan"] = act.get("plan")
            if act.get("writes") is not None:
                item["writes"] = [
                    {"seq": w.get("seq"), "index": w.get("index"), "name": w.get("name"), "qty": w.get("qty"),
                     "ok": w.get("ok"), "resp": w.get("resp"),
                     "petId": w.get("petId", 0), "petRaceId": w.get("petRaceId", 0),
                     "petName": w.get("petName", ""), "slot": w.get("slot"),
                     "defineId": w.get("defineId", 0), "starName": w.get("starName", "")}
                    for w in (act.get("writes") or [])
                ]
            if act.get("verify") is not None:
                item["verify"] = act.get("verify")
            if act.get("verified") is not None:
                item["verified"] = act.get("verified")
            if act.get("note"):
                item["note"] = act["note"]
        elif name == "star-rank":
            ini = act.get("initial") or {}
            final = act.get("final") if isinstance(act.get("final"), dict) else {}
            state = final or ini
            item["readOnly"] = not bool(val.get("applied"))
            item["entries"] = state.get("entries") or ini.get("entries") or []
            item["claimable"] = act.get("claimable") or []
            item["claimableCount"] = len(item["claimable"])
            item["treasure"] = act.get("treasure") or []
            item["treasureActivityCount"] = len(item["treasure"])
            item["treasureTimesTotal"] = sum(int(x.get("treasureTimes") or 0) for x in item["treasure"])
            item["claimed"] = act.get("claimed") or []
            item["claimedCount"] = len(item["claimed"])
            item["treasureClaimed"] = act.get("treasureClaimed") or []
            item["remaining"] = state.get("claimableCount", item["claimableCount"]) if final else item["claimableCount"]
            item["remainingTreasureActivityCount"] = (state.get("treasureActivityCount", item["treasureActivityCount"])
                                                       if final else item["treasureActivityCount"])
            item["remainingTreasureTimes"] = (state.get("treasureTimesTotal", item["treasureTimesTotal"])
                                              if final else item["treasureTimesTotal"])
        elif name == "xnb-pass":
            ini = act.get("initial") or {}
            final = act.get("final") if isinstance(act.get("final"), dict) else {}
            state = final or ini
            item["readOnly"] = not bool(val.get("applied"))
            item["progress"] = state.get("progress", ini.get("progress"))
            item["rawProgress"] = state.get("rawProgress", ini.get("rawProgress"))
            item["spp"] = state.get("spp", ini.get("spp"))
            item["paidPassAvailable"] = state.get("paidAvailable", ini.get("paidAvailable"))
            item["tasks"] = state.get("tasks") or ini.get("tasks") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["paidFixedClaimable"] = act.get("paidFixedClaimable") or []
            item["claimed"] = act.get("claimed") or []
            item["claimedCount"] = len(item["claimed"])
            item["remaining"] = len(final.get("claimable") or []) if final else item["claimable"]
            item["remainingPaidFixed"] = (len(final.get("paidFixedClaimable") or [])
                                          if final else len(item["paidFixedClaimable"]))
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "level": sel.get("level"), "tier": sel.get("tier"),
                    "option": sel.get("option"), "choice": sel.get("choice"),
                    "verified": sel.get("verified"), "error": sel.get("error"),
                    "petId": sel.get("petId"), "before": sel.get("before"), "after": sel.get("after"),
                }
        elif name == "qjfk":
            final = act.get("final") if isinstance(act.get("final"), dict) else None
            state = final or act.get("initial") or {}
            item["coins"] = state.get("coins")
            item["dailyGames"] = state.get("dailyGames")
            item["opened"] = state.get("openedIndices") or []
            item["gained"] = state.get("gainedIndices") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = (final.get("needsSelect") if final is not None else act.get("needsSelect")) or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = state.get("claimableCount", item["claimable"])
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "claimOk": sel.get("claimOk"), "claimVerified": sel.get("claimVerified"),
                    "choice": sel.get("choice"), "petId": sel.get("petId"),
                    "verified": sel.get("verified"), "error": sel.get("error"),
                    "evolutionRequired": sel.get("evolutionRequired"),
                    "evolutionPending": sel.get("evolutionPending"),
                    "verifiedByReadback": bool(sel.get("verifiedByReadback")),
                    "warnings": sel.get("warnings") or [],
                    "nextAction": sel.get("nextAction"),
                    "evolution": sel.get("evolution"),
                    "before": sel.get("before"), "after": sel.get("after"),
                }
                item["needsEvolution"] = bool(sel.get("evolutionPending"))
                item["nextAction"] = sel.get("nextAction")
        summary["activities"][name] = item
    needs_action = []
    for name, item in summary["activities"].items():
        if item.get("failed"):
            needs_action.append({"activity": name, "type": "failed", "detail": item["failed"]})
            if name == "qjfk" and item.get("needsEvolution"):
                needs_action.append({
                    "activity": name, "type": "needsEvolution", "count": 1,
                    "detail": item.get("nextAction") or {},
                })
            continue
        if name == "star-rank":
            if isinstance(item.get("remaining"), int) and item["remaining"] > 0:
                claim_items = [
                    f"{c.get('starName')}: {c.get('reward')}（需{c.get('needScore')}）"
                    for c in (item.get("claimable") or []) if isinstance(c, dict)
                ]
                needs_action.append({"activity": name, "type": "claimable", "kind": "progress",
                                     "count": item["remaining"], "items": claim_items})
            if isinstance(item.get("remainingTreasureTimes"), int) and item["remainingTreasureTimes"] > 0:
                treasure_items = [
                    f"{t.get('starName')}: 宝箱×{t.get('treasureTimes')}"
                    for t in (item.get("treasure") or []) if isinstance(t, dict)
                ]
                needs_action.append({"activity": name, "type": "claimable", "kind": "treasure",
                                     "count": item["remainingTreasureTimes"], "items": treasure_items})
            continue
        if name == "xnb-pass":
            if isinstance(item.get("remaining"), int) and item["remaining"] > 0:
                needs_action.append({"activity": name, "type": "claimable", "count": item["remaining"]})
            if item.get("needsSelect"):
                items = []
                for x in item["needsSelect"]:
                    if isinstance(x, dict):
                        items.append(f"{x.get('tier')} Lv.{x.get('level')} {x.get('label')}")
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "birthdayPass",
                    "count": len(item["needsSelect"]), "items": items,
                })
            if isinstance(item.get("remainingPaidFixed"), int) and item["remainingPaidFixed"] > 0:
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "paidTier",
                    "count": item["remainingPaidFixed"],
                    "items": ["已购同心臻礼付费档固定奖励需 --xnb-pass-include-paid 显式领取"],
                })
            continue
        if name == "yp-preview":
            goods = item.get("exchangeableGoods") or []
            if goods:
                good_names = [
                    f"{g.get('name')}[{g.get('kind')}]({g.get('cost')} {g.get('tokenName')})"
                    for g in goods if isinstance(g, dict)
                ]
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "exchangeGood",
                    "count": len(goods), "items": good_names,
                })
            continue
        if name == "reback-memory":
            if isinstance(item.get("remaining"), int) and item["remaining"] > 0:
                names = [x.get("rewardDesc") for x in (item.get("claimableDetails") or [])
                         if isinstance(x, dict) and x.get("rewardDesc")]
                needs_action.append({"activity": name, "type": "claimable",
                                     "count": item["remaining"], "items": names})
            continue
        if name == "reback-task":
            pets = item.get("exchangeablePets") or []
            if pets:
                pet_names = []
                for p in pets:
                    if not isinstance(p, dict) or p.get("targetOwned") is True:
                        continue
                    label = p.get("exchangeTypeLabel") or "未知"
                    state = ""
                    if p.get("obtainableNow") is True:
                        state = "·可获取"
                    elif p.get("obtainableNow") is False:
                        state = "·不可获取"
                    pet_names.append(f"{p.get('name')}[{label}{state}]({p.get('costText')})")
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "exchangePet",
                    "count": len(pets), "items": pet_names,
                    "summary": item.get("exchangeRewardSummary"),
                })
            goods = item.get("exchangeableGoods") or []
            if goods:
                good_names = [
                    f"{g.get('name')}[{g.get('kindLabel') or g.get('kind')}]({g.get('costText')})"
                    for g in goods if isinstance(g, dict)
                ]
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "exchangeGood",
                    "count": len(goods), "items": good_names,
                })
            if isinstance(item.get("claimable"), int) and item["claimable"] > 0:
                needs_action.append({"activity": name, "type": "claimable", "count": item["claimable"]})
            continue
        needs_select = item.get("needsSelect") or []
        if needs_select:
            names = []
            for x in needs_select:
                if isinstance(x, dict):
                    names.append(x.get("name") or x.get("desc") or str(x.get("index")))
                else:
                    names.append(str(x))
            needs_action.append({"activity": name, "type": "needsSelect", "count": len(needs_select), "items": names})
            continue
        if item.get("needsEvolution"):
            needs_action.append({
                "activity": name, "type": "needsEvolution", "count": 1,
                "detail": item.get("nextAction") or {},
            })
            continue
        claimable = item.get("remaining") if isinstance(item.get("remaining"), int) else item.get("claimable")
        if isinstance(claimable, int) and claimable > 0:
            needs_action.append({"activity": name, "type": "claimable", "count": claimable})
    warnings = list(val.get("warnings") or [])
    for refresh_info in (val.get("ownedRefresh"), val.get("ownedRefreshAfter")):
        for msg in WRITE_UTILS.refresh_warning_messages(refresh_info):
            if msg not in warnings:
                warnings.append(msg)
    refresh_after = val.get("ownedRefreshAfter")
    cache_stale = bool(val.get("cacheStale")) or (
        isinstance(refresh_after, dict) and refresh_after.get("ok") is not True
    )
    if cache_stale:
        detail = refresh_after.get("error") if isinstance(refresh_after, dict) else None
        msg = "写后拥有缓存刷新失败：" + str(detail or "未知错误")
        if msg not in warnings:
            warnings.append(msg)
        needs_action.append({"activity": "owned-refresh", "type": "refreshFailed", "detail": msg})
    pending_ambiguous = counts["ambiguousPendingWrite"]
    verify_action = "请先只读复核领取/进化结果"
    for msg in WRITE_UTILS.write_uncertainty_warnings(counts, action=verify_action):
        if msg not in warnings:
            warnings.append(msg)
    if pending_ambiguous > 0:
        msg = f"写响应不确定：{pending_ambiguous} 个写请求未确认回包，{verify_action}"
        needs_action.append({
            "activity": "activity-write", "type": "verify",
            "count": pending_ambiguous, "detail": msg,
        })
    summary["cacheStale"] = cache_stale
    summary["warnings"] = warnings
    summary["needsAction"] = needs_action
    summary["hasPendingAction"] = bool(needs_action)
    if active_only:
        summary["activeOnly"] = True
        summary["filteredUnavailable"] = filtered_unavailable
    return summary


def guard_select_step(task_path: str, choice: str, prefix: str = "选TA：") -> None:
    """在调用游戏写接口前，复用项目 kind:select 门禁校验用户确认与最终选项名。"""
    guard = os.path.join(HERE, "aoqi-op-guard.py")
    surface = f"{prefix}{choice}"
    cmd = [sys.executable, guard, "step", "--task", os.path.abspath(task_path), "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit("操作门禁未通过（" + surface + "）：" + msg)


def _load_yp_preview_owned_pets(owned_path: str | None) -> list[dict]:
    """读取拥有缓存，用于把强化项目标解析为明确的精灵 name/raceId/实例。"""
    path = os.path.abspath(owned_path or os.environ.get("AOQI_OWNED_FILE")
                           or os.path.join(os.path.dirname(REPO), "aoqi-owned.json"))
    if not os.path.isfile(path):
        raise SystemExit("强化商品必须明确指定是哪个精灵；缺少拥有缓存 aoqi-owned.json，请先刷新拥有缓存")
    try:
        data = WRITE_UTILS.load_json_object(path, label="拥有缓存")
    except ValueError as e:
        raise SystemExit(f"拥有缓存读取失败（{path}）：{e}")
    pets = data.get("pets")
    if not isinstance(pets, list) or not pets:
        raise SystemExit(f"拥有缓存没有可用的精灵列表（{path}），无法确认强化项目标精灵身份")
    try:
        return WRITE_UTILS.require_pet_snapshot_list(
            pets, label="拥有缓存 pets", source=path)
    except ValueError as e:
        raise SystemExit(f"拥有缓存精灵记录非法（{path}）：{e}")


def _resolve_yp_preview_target(pets: list[dict], idx: int, good: dict, pet_id: int,
                               want_race: int | None) -> dict:
    """解析并校验强化项目标；必须能在拥有缓存中唯一命中且明确写出 name/raceId/实例。"""
    hits = [p for p in pets if int(p.get("id") or 0) == pet_id]
    if not hits:
        raise SystemExit(f"强化商品 index={idx} 指定的精灵实例 {pet_id} 不在拥有缓存中，必须明确指定已拥有的精灵")
    if len(hits) > 1:
        raise SystemExit(f"拥有缓存中精灵实例 {pet_id} 命中多条记录，无法唯一确认目标")
    rec = hits[0]
    bag = str(rec.get("bag") or "").strip()
    if bag and bag != "pack":
        raise SystemExit(f"强化商品 index={idx} 指定的精灵实例 {pet_id} 不在背包（bag={bag}）")
    race = int(rec.get("raceId") or 0)
    name = str(rec.get("name") or "").strip()
    if race <= 0 or not name:
        raise SystemExit(f"强化商品 index={idx} 指定的精灵实例 {pet_id} 缺少明确名称或 raceId")
    if want_race is not None and race != want_race:
        raise SystemExit(f"强化商品 index={idx} 目标精灵 raceId 不一致：拥有缓存为 {race}，参数为 {want_race}")
    candidates = good.get("candidates") or []
    if candidates and race not in candidates:
        raise SystemExit(f"强化商品 index={idx} 的目标精灵「{name}」（raceId={race}）不在官方候选范围内")
    return {"petId": pet_id, "raceId": race, "name": name, "bag": bag or "pack"}


def build_yp_preview_plan_config(task_path: str | None, plan_spec: str | None,
                                  targets: list[str] | None, activities: list[str],
                                  apply: bool, owned_path: str | None = None) -> list[dict] | None:
    """解析四期宝库兑换计划并逐项通过 kind:select 门禁校验；强化项目标必须明确到精灵名称/raceId/实例。"""
    targets = targets or []
    if not any([task_path, plan_spec, targets]):
        return None
    if not apply:
        raise SystemExit("四期宝库兑换必须显式 --apply，并先完成 kind:select 用户确认")
    if not task_path or not plan_spec:
        raise SystemExit("四期宝库兑换需要同时提供 --yp-preview-task 与 --yp-preview-plan")
    if "yp-preview" not in activities:
        raise SystemExit("--yp-preview-* 只能配合 --activities 包含 yp-preview 使用")
    if not os.path.isfile(task_path):
        raise SystemExit(f"任务契约不存在：{task_path}")
    good_map = {g["index"]: g for g in YP_PREVIEW_GOODS}
    planned: list[tuple[int, int]] = []
    seen_idx: set[int] = set()
    for raw in str(plan_spec).replace("，", ",").split(","):
        part = raw.strip()
        if not part:
            continue
        kv = part.split(":", 1)
        try:
            idx = int(kv[0])
            qty = int(kv[1]) if len(kv) > 1 and kv[1] != "" else 1
        except ValueError:
            raise SystemExit(f"--yp-preview-plan 格式错误：{part!r}（应为 index[:qty]）")
        if idx not in good_map:
            raise SystemExit(f"不支持的宝库商品 index={idx}")
        if qty <= 0:
            raise SystemExit(f"宝库兑换数量必须为正：{part!r}")
        if idx in seen_idx:
            raise SystemExit(f"--yp-preview-plan 中商品 index={idx} 重复")
        g = good_map[idx]
        if g.get("forbiddenReason"):
            raise SystemExit(f"商品 index={idx} 禁止兑换：{g['forbiddenReason']}")
        if g["limit"] > 0 and qty > g["limit"]:
            raise SystemExit(f"商品 index={idx} 数量 {qty} 超过总限购 {g['limit']}")
        if g["kind"] == "Strengthen" and qty > 1 and g.get("comboType") != "43":
            raise SystemExit(f"商品 index={idx} 为强化项，当前只支持组合 43 单项多次兑换")
        seen_idx.add(idx)
        planned.append((idx, qty))
    if not planned:
        raise SystemExit("--yp-preview-plan 不能为空")
    raw_targets: dict[int, list[tuple[int, int | None]]] = {}
    for raw in targets:
        part = str(raw).strip()
        if not part:
            continue
        kv = part.split(":")
        if len(kv) not in (2, 3):
            raise SystemExit(f"--yp-preview-target 格式错误：{part!r}（应为 index:petId[:raceId]）")
        try:
            idx = int(kv[0])
            pet_id = int(kv[1])
            want_race = int(kv[2]) if len(kv) == 3 and kv[2] != "" else None
        except ValueError:
            raise SystemExit(f"--yp-preview-target 必须为整数：{part!r}")
        if idx not in good_map or good_map[idx]["kind"] != "Strengthen":
            raise SystemExit(f"--yp-preview-target 只能指向强化类商品 index，收到 {part!r}")
        if pet_id <= 0:
            raise SystemExit(f"--yp-preview-target 的 petId 必须为正整数：{part!r}")
        if want_race is not None and want_race <= 0:
            raise SystemExit(f"--yp-preview-target 的 raceId 必须为正整数：{part!r}")
        raw_targets.setdefault(idx, []).append((pet_id, want_race))
    owned_pets: list[dict] | None = None
    resolved_targets: dict[int, list[dict]] = {}
    for idx, items in raw_targets.items():
        if idx not in seen_idx:
            raise SystemExit(f"--yp-preview-target 指定了未在计划中的商品 index={idx}")
        if owned_pets is None:
            owned_pets = _load_yp_preview_owned_pets(owned_path)
        g = good_map[idx]
        resolved_targets[idx] = [
            _resolve_yp_preview_target(owned_pets, idx, g, pet_id, want_race)
            for pet_id, want_race in items
        ]
    rows: list[dict] = []
    seq = 0
    for idx, qty in planned:
        g = good_map[idx]
        if g["kind"] == "Strengthen":
            resolved = resolved_targets.get(idx) or []
            if len(resolved) != qty:
                raise SystemExit(f"强化商品 index={idx} 计划兑换 {qty} 次，需要提供 {qty} 个 --yp-preview-target '{idx}:petId[:raceId]'（实际 {len(resolved)} 个）；必须明确是哪个精灵")
            for k, pet in enumerate(resolved, start=1):
                seq += 1
                suffix = f"[{k}/{qty}]" if qty > 1 else ""
                guard_choice = f"{idx}:{g['name']}{suffix}→{pet['raceId']} {pet['name']}（实例{pet['petId']}）"
                guard_select_step(task_path, guard_choice, prefix="兑换：")
                rows.append({
                    "seq": seq, "index": idx, "serverIndex": g["serverIndex"], "name": g["name"],
                    "kind": g["kind"], "comboType": g.get("comboType", ""), "qty": 1,
                    "cost": g["cost"], "tokenType": g["tokenType"], "petId": pet["petId"],
                    "petRaceId": pet["raceId"], "petName": pet["name"],
                    "guardChoice": guard_choice,
                })
        else:
            if idx in raw_targets:
                raise SystemExit(f"非强化商品 index={idx} 不接受 --yp-preview-target")
            seq += 1
            guard_choice = f"{idx}:{g['name']}×{qty}"
            guard_select_step(task_path, guard_choice, prefix="兑换：")
            rows.append({
                "seq": seq, "index": idx, "serverIndex": g["serverIndex"], "name": g["name"],
                "kind": g["kind"], "comboType": g.get("comboType", ""), "qty": qty,
                "cost": g["cost"], "tokenType": g["tokenType"], "petId": 0,
                "petRaceId": 0, "petName": "",
                "guardChoice": guard_choice,
            })
    return rows


def build_reback_skin_select_config(task_path: str | None, option: int | None, choice: str | None,
                                    activities: list[str], apply: bool) -> dict | None:
    if not any([task_path, option is not None, choice]):
        return None
    if not apply:
        raise SystemExit("回归皮肤任选领取必须显式 --apply，并先完成 kind:select 用户确认")
    if not task_path or option is None or not choice:
        raise SystemExit("回归皮肤任选需要同时提供 --reback-skin-task、--reback-skin-option、--reback-skin-choice")
    if "reback-skin" not in activities:
        raise SystemExit("--reback-skin-* 只能配合 --activities 包含 reback-skin 使用")
    try:
        opt_idx = int(option)
    except (TypeError, ValueError):
        raise SystemExit("--reback-skin-option 必须为整数")
    if opt_idx < 0 or opt_idx >= len(REBACK_SKIN_BIG_PRIZE_OPTIONS):
        raise SystemExit(f"不支持的皮肤任选 option={opt_idx}（可选 0..{len(REBACK_SKIN_BIG_PRIZE_OPTIONS)-1}）")
    expected = REBACK_SKIN_BIG_PRIZE_OPTIONS[opt_idx]["name"]
    if choice != expected:
        raise SystemExit(f"皮肤任选选项名不匹配：option={opt_idx} 官方名称为「{expected}」")
    if not os.path.isfile(task_path):
        raise SystemExit(f"任务契约不存在：{task_path}")
    guard_select_step(task_path, choice)
    return {
        "task": os.path.abspath(task_path),
        "option": opt_idx,
        "choice": choice,
        "name": expected,
        "kind": REBACK_SKIN_BIG_PRIZE_OPTIONS[opt_idx]["kind"],
    }


def build_reback_skin_progress_select_config(task_path: str | None, index: int | None, option: int | None,
                                             choice: str | None, pet: int | None, chain: int | None,
                                             activities: list[str], apply: bool) -> dict | None:
    if not any([task_path, index is not None, option is not None, choice, pet is not None, chain is not None]):
        return None
    if not apply:
        raise SystemExit("回归抽皮肤 Choice 进度奖励领取必须显式 --apply，并先完成 kind:select 用户确认")
    if not task_path or index is None or option is None or not choice:
        raise SystemExit("回归抽皮肤 Choice 进度奖励需要同时提供 --reback-skin-progress-task、"
                         "--reback-skin-progress-index、--reback-skin-progress-option、--reback-skin-progress-choice")
    if "reback-skin" not in activities:
        raise SystemExit("--reback-skin-progress-* 只能配合 --activities 包含 reback-skin 使用")
    try:
        idx = int(index)
        opt_idx = int(option)
    except (TypeError, ValueError):
        raise SystemExit("--reback-skin-progress-index 与 --reback-skin-progress-option 必须为整数")
    rule = next((r for r in REBACK_SKIN_PROGRESS_RULES_LV4 if r["index"] == idx), None)
    if not rule:
        raise SystemExit(f"不支持的回归抽皮肤进度 index={idx}（可选：{', '.join(str(r['index']) for r in REBACK_SKIN_PROGRESS_RULES_LV4)}）")
    if rule["kind"] != "choice":
        raise SystemExit(f"回归抽皮肤进度 index={idx}「{rule['desc']}」是固定奖励，不走 Choice 选择领取")
    options = rule.get("options") or []
    if opt_idx < 0 or opt_idx >= len(options):
        raise SystemExit(f"不支持的回归抽皮肤进度 option={opt_idx}（可选 0..{len(options)-1}）")
    expected = options[opt_idx]
    if choice != expected["name"]:
        raise SystemExit(f"回归抽皮肤进度选项名不匹配：index={idx} option={opt_idx} 名称为「{expected['name']}」")
    if not os.path.isfile(task_path):
        raise SystemExit(f"任务契约不存在：{task_path}")
    guard_select_step(task_path, choice)
    out = {
        "task": os.path.abspath(task_path), "index": idx, "option": opt_idx,
        "choice": choice, "name": expected["name"], "kind": expected["kind"],
        "choiceType": rule.get("choiceType", ""),
    }
    if expected["kind"] == "StrengthenCombo":
        if pet is None:
            raise SystemExit("选择「放入精灵激活专属星迹」必须提供 --reback-skin-progress-pet")
        try:
            pet_id = int(pet)
        except (TypeError, ValueError):
            raise SystemExit("--reback-skin-progress-pet 必须为正整数精灵实例 id")
        if pet_id <= 0:
            raise SystemExit("--reback-skin-progress-pet 必须为正整数精灵实例 id")
        chain_id = -1
        if chain is not None:
            try:
                chain_id = int(chain)
            except (TypeError, ValueError):
                raise SystemExit("--reback-skin-progress-chain 必须为非负整数")
            if chain_id < 0:
                raise SystemExit("--reback-skin-progress-chain 必须为非负整数")
        out.update({"combo": rule.get("combo") or REBACK_SKIN_STRENGTHEN_COMBO, "pet": pet_id, "chain": chain_id})
    else:
        if pet is not None or chain is not None:
            raise SystemExit("该 Choice 进度选项不需要 --reback-skin-progress-pet / --reback-skin-progress-chain")
        out["material"] = expected.get("material", "")
        if rule.get("choiceType") == "strengthenCombo":
            out["combo"] = rule.get("combo") or REBACK_SKIN_STRENGTHEN_COMBO
    return out


def build_reback_skin_draw_config(draw_count: int | None, activities: list[str], apply: bool) -> int:
    if draw_count is None:
        return 0
    try:
        n = int(draw_count)
    except (TypeError, ValueError):
        raise SystemExit("--reback-skin-draw 必须为非负整数")
    if n < 0:
        raise SystemExit("--reback-skin-draw 必须为非负整数")
    if n > 0:
        if "reback-skin" not in activities:
            raise SystemExit("--reback-skin-draw 只能配合 --activities 包含 reback-skin 使用")
        if not apply:
            raise SystemExit("回归抽皮肤抽奖必须显式 --apply")
    return n


def build_select_config(task_path: str | None, index: int | None, choice: str | None,
                        race: int | None, activities: list[str], apply: bool) -> dict | None:
    if not any([task_path, index is not None, choice, race is not None]):
        return None
    if not apply:
        raise SystemExit("自选奖励领取必须显式 --apply，并先完成 kind:select 用户确认")
    if not task_path or index is None or not choice:
        raise SystemExit("自选奖励需要同时提供 --select-task、--select-index、--select-choice")
    if "reback-login" not in activities:
        raise SystemExit("--select-* 只能配合 --activities 包含 reback-login 使用")
    idx = int(index)
    rule = REBACK_ENHANCE_RULES.get(idx)
    choice_rule = REBACK_LOGIN_CHOICE_RULES.get(idx)
    if not rule and not choice_rule:
        supported = sorted(set(REBACK_ENHANCE_RULES) | set(REBACK_LOGIN_CHOICE_RULES))
        raise SystemExit(f"不支持的回归签到自选奖励 index={index}（当前支持：{', '.join(map(str, supported))}）")
    if choice_rule:
        if race is not None:
            race = int(race)
        text = str(choice).strip()
        opts = choice_rule["options"]
        if race is not None:
            hits = [o for o in opts if o.get("raceId") == race]
            if not hits:
                raise SystemExit(f"raceId={race} 不在「{choice_rule['desc']}」候选范围内")
            opt = hits[0]
            if opt.get("name") and opt["name"] not in text:
                raise SystemExit(f"--select-race={race} 与 --select-choice={choice} 不一致（选项为「{opt['name']}」）")
        else:
            hits = [o for o in opts if o.get("name") and (o["name"] in text or text in o["name"])]
            if len(hits) != 1:
                raise SystemExit(f"--select-choice={choice} 无法在「{choice_rule['desc']}」中唯一匹配候选")
            opt = hits[0]
        if opt.get("kind") not in ("PetOpen", "PetGain"):
            raise SystemExit(f"暂不支持领取 {choice_rule['desc']} 选项：{opt.get('label') or opt.get('name')}")
        race_id = int(opt.get("raceId") or 0)
        evo_entry = None
        evo_type = 0
        evi = 0
        prereq: list[int] = []
        if opt["kind"] == "PetOpen":
            evo_entry = PET_ACQUIRE.evo_entry(race_id)
            if not isinstance(evo_entry, dict):
                raise SystemExit(f"缺少 raceId={race_id} 的官方 evo 配置，无法执行 PetOpen")
            try:
                evo_type = int(evo_entry.get("evoType") or 0)
                evi = int(evo_entry.get("cmdEvoId") or 0)
            except (TypeError, ValueError) as exc:
                raise SystemExit(f"raceId={race_id} 的官方 evo 配置非法") from exc
            if evo_type not in (1, 2, 3) or evi <= 0:
                raise SystemExit(f"raceId={race_id} 的官方 evo 配置不支持 PetOpen：evoType={evo_type} evi={evi}")
            prereq = [int(x) for x in (evo_entry.get("requiredRaces") or []) if int(x) > 0]
        if not os.path.isfile(task_path):
            raise SystemExit(f"任务契约不存在：{task_path}")
        guard_select_step(task_path, choice)
        return {
            "task": os.path.abspath(task_path),
            "mode": "choice",
            "index": idx,
            "day": choice_rule["day"],
            "option": int(opt["ch"]),
            "kind": opt["kind"],
            "choice": choice,
            "race": race_id,
            "evoType": evo_type,
            "evi": evi,
            "prereq": prereq,
        }
    if race is not None:
        race = int(race)
        if race not in REBACK_ENHANCE_CANDIDATES:
            raise SystemExit(f"raceId={race} 不在「指定精灵神运极品」候选范围内")
    if not os.path.isfile(task_path):
        raise SystemExit(f"任务契约不存在：{task_path}")
    guard_select_step(task_path, choice)
    return {
        "task": os.path.abspath(task_path),
        "index": idx,
        "day": rule["day"],
        "combo": rule["combo"],
        "choice": choice,
        "race": race or 0,
        "candidates": REBACK_ENHANCE_CANDIDATES,
    }


def build_qjfk_select_config(task_path: str | None, index: int | None, option: int | None,
                             choice: str | None, pet: int | None, race: int | None,
                             activities: list[str], apply: bool, evolve: bool = False,
                             evolve_pet: int | None = None) -> dict | None:
    if not any([task_path, index is not None, option is not None, choice, pet is not None, race is not None,
                evolve, evolve_pet is not None]):
        return None
    if not apply:
        raise SystemExit("年费团队送豪礼自选领取必须显式 --apply，并先完成 kind:select 用户确认")
    if evolve_pet is not None:
        if not evolve:
            raise SystemExit("--qjfk-evolve-pet 必须配合 --qjfk-evolve 使用")
        if int(evolve_pet) <= 0:
            raise SystemExit("--qjfk-evolve-pet 必须为正整数宠物实例 id")
    if not task_path or index is None or option is None or not choice:
        raise SystemExit("年费团队送豪礼自选需要 --qjfk-task、--qjfk-index、--qjfk-option、--qjfk-choice（Strengthen 还需 --qjfk-pet，PetPool 还需 --qjfk-race）")
    if "qjfk" not in activities:
        raise SystemExit("--qjfk-* 只能配合 --activities 包含 qjfk 使用")
    reward = next((r for r in QJFK_REWARDS if r["index"] == int(index)), None)
    if not reward:
        raise SystemExit(f"不支持的年费团队送豪礼档位 index={index}")
    if not (0 <= int(option) < len(reward["options"])):
        raise SystemExit(f"档位 {index} 不支持选项 option={option}")
    opt = reward["options"][int(option)]
    reward_type = opt["rewardType"]
    if evolve and reward_type != "PetPool":
        raise SystemExit("--qjfk-evolve 仅支持 PetPool 的 PetOpen 候选（PetGain 已直接入库）")
    grant = None
    pool_index = None
    pool_kind = ""
    prereq: list[int] = []
    evolve_evi = 0
    evolve_required_races: list[int] = []
    evolve_type = 0
    evolve_type_label = ""
    label = ""
    if reward_type == "Strengthen":
        if pet is None:
            raise SystemExit("年费团队送豪礼 Strengthen 自选需要 --qjfk-pet")
        if int(pet) <= 0:
            raise SystemExit("--qjfk-pet 必须为正整数宠物实例 id")
        if race is not None:
            race = int(race)
            if race not in QJFK_PUT_RACE_IDS:
                raise SystemExit(f"raceId={race} 不在年费团队送豪礼候选范围内")
        label = opt["desc"]
    elif reward_type == "Material":
        if pet is not None or race is not None:
            raise SystemExit("年费团队送豪礼 Material 选项不使用 --qjfk-pet / --qjfk-race")
        grant = qjfk_material_grant(opt.get("params"))
        if not grant:
            raise SystemExit(f"档位 {index} 选项 {option} 的 Material 参数无法解析：{opt.get('params')}")
        labels = [opt.get("desc") or "", str(opt.get("params") or ""), grant["label"],
                  f"{grant['name']}*{grant['count']}"]
        if not any(lbl and lbl in choice for lbl in labels):
            raise SystemExit(f"--qjfk-choice 与档位 {index} 选项 {option} 不一致，选项为「{opt['desc']}」（{opt['params']}）")
        pet, race = 0, 0
        label = grant["label"]
    elif reward_type == "PetPool":
        if pet is not None:
            raise SystemExit("年费团队送豪礼 PetPool 选项不使用 --qjfk-pet（请用 --qjfk-race 指定候选精灵 raceId）")
        if race is None or int(race) <= 0:
            raise SystemExit("年费团队送豪礼 PetPool 选项需要 --qjfk-race 指定候选精灵 raceId")
        cand = qjfk_pet_pool_candidate(int(race))
        if not cand:
            raise SystemExit(f"raceId={race} 不在年费团队送豪礼精灵池候选范围内")
        if cand["name"] not in choice:
            raise SystemExit(
                f"--qjfk-choice 与候选精灵不一致，应为「{cand['name']}」"
                f"（raceId={cand['raceId']}，{cand['kind']}，池索引 {cand['poolIndex']}）"
            )
        if cand["kind"] == "PetOpen" and not cand["prereq"]:
            raise SystemExit(f"raceId={race} 的 PetOpen 候选缺少官方进化前置配置，拒绝领取")
        if cand["kind"] == "PetOpen" and int(cand.get("evoType") or 0) not in (1, 2, 3):
            raise SystemExit(f"raceId={race} 的 PetOpen 候选缺少有效官方 evoType，拒绝领取")
        pool_index = int(cand["poolIndex"])
        pool_kind = cand["kind"]
        prereq = list(cand["prereq"])
        pet = 0
        race = int(cand["raceId"])
        label = cand["name"]
        evo_entry = qjfk_pet_evo_entry(race) or {}
        try:
            evolve_evi = int(evo_entry.get("cmdEvoId") or 0)
        except (TypeError, ValueError):
            evolve_evi = 0
        evolve_required_races = [int(x) for x in (evo_entry.get("requiredRaces") or []) if int(x) > 0]
        try:
            evolve_type = int(evo_entry.get("evoType") or 0)
        except (TypeError, ValueError):
            evolve_type = 0
        evolve_type_label = str(evo_entry.get("evoTypeLabel") or "")
        if pool_kind == "PetOpen":
            if evolve_evi <= 0:
                raise SystemExit(f"raceId={race} 的 PetOpen 候选缺少官方 cmdEvoId，拒绝领取")
            if not evolve_required_races or set(prereq) != set(evolve_required_races):
                raise SystemExit(f"raceId={race} 的官方 requiredRaces 与候选前置配置不一致，拒绝领取")
        if evolve:
            if pool_kind != "PetOpen":
                raise SystemExit("--qjfk-evolve 仅支持 PetPool 的 PetOpen 候选（PetGain 已直接入库）")
            if not (evolve_type in (2, 3) or "进化" in evolve_type_label):
                raise SystemExit(
                    f"raceId={race} 官方 evoType={evolve_type}（{evolve_type_label or '未知'}）不支持放入前置进化，拒绝执行 --qjfk-evolve"
                )
            if evolve_evi <= 0:
                raise SystemExit(f"raceId={race} 缺少官方 cmdEvoId，无法执行 --qjfk-evolve")
            if not evolve_required_races or not set(prereq).issubset(set(evolve_required_races)):
                raise SystemExit(f"raceId={race} 的官方 requiredRaces 与候选前置配置不一致，拒绝执行 --qjfk-evolve")
    else:
        raise SystemExit("当前仅支持年费团队送豪礼 Strengthen/Material/PetPool 自选档位按契约领取")
    if not os.path.isfile(task_path):
        raise SystemExit(f"任务契约不存在：{task_path}")
    guard_select_step(task_path, choice)
    return {
        "task": os.path.abspath(task_path),
        "index": int(index), "option": int(option), "choice": choice,
        "rewardType": reward_type, "pet": int(pet) if pet is not None else 0,
        "race": int(race) if race is not None else 0,
        "poolIndex": pool_index, "poolKind": pool_kind, "prereq": prereq,
        "evolve": bool(evolve), "evolveEvi": evolve_evi,
        "evolveRequiredRaces": evolve_required_races,
        "evolveType": evolve_type, "evolveTypeLabel": evolve_type_label,
        "directNew": bool(pool_kind == "PetOpen" and evolve_type in (1, 3)),
        "evolvePet": int(evolve_pet) if (evolve and evolve_pet is not None) else 0,
        "grant": grant,
        "desc": opt["desc"], "label": label,
        "params": opt["params"],
    }

def build_xnb_pass_select_config(task_path: str | None, level: int | None, tier: str | None,
                                 option: int | None, choice: str | None, pet: int | None,
                                 race: int | None, activities: list[str], apply: bool) -> dict | None:
    """解析小诺生日通行证自选奖励并校验 kind:select 门禁与选项身份。"""
    if not any([task_path, level is not None, tier, option is not None, choice,
                pet is not None, race is not None]):
        return None
    if not apply:
        raise SystemExit("小诺生日通行证自选奖励必须显式 --apply，并先完成 kind:select 用户确认")
    if "xnb-pass" not in activities:
        raise SystemExit("--xnb-pass-* 只能配合 --activities 包含 xnb-pass 使用")
    if not task_path or level is None or not tier or option is None or not choice:
        raise SystemExit("小诺生日通行证自选需要 --xnb-pass-task、--xnb-pass-level、--xnb-pass-tier、"
                         "--xnb-pass-option、--xnb-pass-choice")
    try:
        lv = int(level)
        opt = int(option)
    except (TypeError, ValueError):
        raise SystemExit("--xnb-pass-level 与 --xnb-pass-option 必须为整数")
    if tier not in ("free", "paid"):
        raise SystemExit("--xnb-pass-tier 只能为 free 或 paid")
    if lv < 1 or lv > 30:
        raise SystemExit("--xnb-pass-level 必须在 1..30 之间")
    free_rec = next((r for r in XNB_PASS_FREE if r["level"] == lv), None)
    paid_rec = next((r for r in XNB_PASS_PAID if r["level"] == lv), None)
    rec = free_rec if tier == "free" else paid_rec
    if not rec:
        raise SystemExit(f"小诺生日通行证缺少第 {lv} 档配置")
    pet_id = 0
    race_id = 0
    combo = ""
    candidates: list[int] = []
    kind = rec["kind"]
    if tier == "free":
        if lv != 30 or kind != "Strengthen":
            raise SystemExit(f"小诺生日通行证第 {lv} 档免费奖励为固定材料，不走自选领取")
        if opt not in (0, 1):
            raise SystemExit("第 30 档免费强化仅支持 option=0（指定精灵源兽神觉提升1阶）或 option=1（源兽碎片×38 补偿）")
        combo = rec.get("combo") or "92"
        candidates = list(rec.get("candidates") or [])
        if opt == 1:
            expected = rec["compensation"]["label"]
            if pet is not None or race is not None:
                raise SystemExit("选择源兽碎片×38 补偿不使用 --xnb-pass-pet / --xnb-pass-race")
            if expected not in choice and "*38" not in choice:
                raise SystemExit(f"--xnb-pass-choice 与第 30 档补偿选项不一致，应为「{expected}」")
            pet_id = 0
        else:
            expected = rec["label"]
            if pet is None or int(pet) <= 0:
                raise SystemExit("选择指定精灵源兽神觉提升1阶必须提供 --xnb-pass-pet（背包精灵实例 id）")
            pet_id = int(pet)
            if race is not None:
                race_id = int(race)
                if race_id not in candidates:
                    raise SystemExit(f"raceId={race_id} 不在第 30 档免费强化候选范围内")
            if expected not in choice:
                raise SystemExit(f"--xnb-pass-choice 与第 30 档强化选项不一致，应为含「{expected}」的选项名")
    else:
        if kind == "Material":
            raise SystemExit(f"小诺生日通行证第 {lv} 档付费奖励为固定材料，不走自选领取")
        opts = rec.get("options") or []
        if opt < 0 or opt >= len(opts):
            raise SystemExit(f"第 {lv} 档付费任选不支持 option={opt}（可选 0..{len(opts)-1}）")
        expected = opts[opt]["label"]
        if pet is not None or race is not None:
            raise SystemExit("付费任选选项不使用 --xnb-pass-pet / --xnb-pass-race")
        if expected not in choice and choice != str(opts[opt].get("params") or ""):
            raise SystemExit(f"--xnb-pass-choice 与第 {lv} 档付费选项 {opt} 不一致，应为「{expected}」")
    if not os.path.isfile(task_path):
        raise SystemExit(f"任务契约不存在：{task_path}")
    guard_select_step(task_path, choice)
    return {
        "task": os.path.abspath(task_path), "level": lv, "tier": tier, "option": opt,
        "choice": choice, "name": expected, "kind": kind, "combo": combo,
        "petId": pet_id, "raceId": race_id, "candidates": candidates,
    }


def has_successful_activity_write(val: dict) -> bool:
    """判断活动执行结果是否真的发生过成功写请求。"""
    try:
        return int((val or {}).get("writeOk") or 0) > 0
    except (TypeError, ValueError):
        return False


def should_refresh_owned_after_activity(val: dict) -> bool:
    """成功写请求或写响应超时/不确定时都要刷新写后拥有缓存，避免服务端已生效而缓存过期。"""
    try:
        return (int((val or {}).get("writeOk") or 0) > 0
                or int((val or {}).get("ambiguousWrite") or 0) > 0)
    except (TypeError, ValueError):
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="活动奖励只读预览与固定奖励领取（默认只读，--apply 才领固定奖励，自选奖励不自动领）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--activities", help=f"要处理的活动，逗号分隔（可选：{', '.join(SUPPORTED)}；默认全部）")
    ap.add_argument("--apply", action="store_true", help="领取固定奖励；不传时只读预览")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    ap.add_argument("--select-task", help="kind:select 已批准任务契约（配合 --apply 领取回归签到指定精灵神运极品）")
    ap.add_argument("--select-index", type=int, help="回归签到自选奖励 index（当前支持 0=第1天通灵师任选、2=第3天、9=第10天）")
    ap.add_argument("--select-choice", help="已确认方案中的具体选项名，如「[灵初]业火虚无·伏妖」")
    ap.add_argument("--select-race", type=int, help="可选：强制校验目标精灵 raceId")
    ap.add_argument("--qjfk-task", help="年费团队送豪礼 kind:select 已批准任务契约")
    ap.add_argument("--qjfk-index", type=int, help="年费团队送豪礼档位 index（Strengthen 2/5、Material 0/1/3/4、PetPool 1/4）")
    ap.add_argument("--qjfk-option", type=int, help="年费团队送豪礼选项 index（0/1；Strengthen 需配合 --qjfk-pet，PetPool 需配合 --qjfk-race，Material 都不需要）")
    ap.add_argument("--qjfk-choice", help="已确认方案中的具体选项名")
    ap.add_argument("--qjfk-pet", type=int, help="Strengthen 目标精灵 pet 实例 id；Material/PetPool 不使用")
    ap.add_argument("--qjfk-race", type=int, help="PetPool 必填：候选精灵 raceId；Strengthen 可选：强制校验目标精灵 raceId")
    ap.add_argument("--qjfk-evolve", action="store_true", help="PetPool 的 PetOpen 候选领取成功后在活动会话内执行官方 1022_1 进化并回读")
    ap.add_argument("--qjfk-evolve-pet", type=int, help="配合 --qjfk-evolve 指定放入进化的前置精灵实例 id；不传时按背包优先/等级/实例自动选择")
    ap.add_argument("--reback-skin-task", help="回归皮肤任选大奖 kind:select 已批准任务契约")
    ap.add_argument("--reback-skin-option", type=int, help="皮肤任选选项 index（0..15，15=皮肤碎片*100）")
    ap.add_argument("--reback-skin-choice", help="已确认方案中的具体选项名，如「P92·正理」")
    ap.add_argument("--reback-skin-draw", type=int, help="回归抽皮肤抽奖次数（每抽消耗 20 代币，必须配合 --apply 且仅用户明确点名时使用）")
    ap.add_argument("--reback-skin-progress-task", help="回归抽皮肤 Choice 进度奖励 kind:select 已批准任务契约")
    ap.add_argument("--reback-skin-progress-index", type=int, help="回归抽皮肤 Choice 进度奖励 index（0/1/2/3/5/7）")
    ap.add_argument("--reback-skin-progress-option", type=int, help="进度奖励选项 index（0=首项，1=次项）")
    ap.add_argument("--reback-skin-progress-choice", help="已确认方案中的具体进度选项名")
    ap.add_argument("--reback-skin-progress-pet", type=int, help="选择「放入精灵激活专属星迹」时的背包精灵实例 id")
    ap.add_argument("--reback-skin-progress-chain", type=int, help="可选：专属星迹链下标；未传时要求该精灵仅有一条未点亮专属星迹链")
    ap.add_argument("--yp-preview-task", help="2027年费预热四期宝库兑换 kind:select 已批准任务契约")
    ap.add_argument("--yp-preview-plan", help="宝库兑换计划：index[:qty] 逗号分隔，如 0:1,1:5,2:4")
    ap.add_argument("--yp-preview-target", action="append", default=[], help="强化商品目标：index:petId，可重复（组合43多次兑换按目标顺序分配元魂槽）")
    ap.add_argument("--xnb-pass-task", help="小诺生日通行证自选奖励 kind:select 已批准任务契约")
    ap.add_argument("--xnb-pass-level", type=int, help="小诺生日通行证档位 1..30（免费自选仅第 30 档）")
    ap.add_argument("--xnb-pass-tier", choices=["free", "paid"], help="通行证档位：free=同游赠礼，paid=同心臻礼（需已购买）")
    ap.add_argument("--xnb-pass-option", type=int, help="选项 index：免费第30档 0=指定精灵源兽神觉提升1阶/1=源兽碎片×38；付费档按预览 options")
    ap.add_argument("--xnb-pass-choice", help="已确认方案中的具体选项名")
    ap.add_argument("--xnb-pass-pet", type=int, help="免费第30档 option=0 的背包精灵实例 id")
    ap.add_argument("--xnb-pass-race", type=int, help="可选：校验免费第30档目标精灵 raceId 在官方候选内")
    ap.add_argument("--xnb-pass-include-paid", action="store_true", help="付费档固定材料奖励随 --apply 一并领取（仅账号已购买同心臻礼时生效）")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻领取请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包的毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    ap.add_argument("--active-only", action="store_true",
                    help="只读摘要过滤 available=false 的已结束/未开放活动（输出 JSON 仍保留原始条目）")
    ap.add_argument("--owned-out", help="预览标注/领取前刷新所使用的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    activities = parse_activities(args.activities)
    select = build_select_config(
        args.select_task, args.select_index, args.select_choice,
        args.select_race, activities, bool(args.apply),
    )
    qjfk_select = build_qjfk_select_config(
        args.qjfk_task, args.qjfk_index, args.qjfk_option, args.qjfk_choice,
        args.qjfk_pet, args.qjfk_race, activities, bool(args.apply), bool(args.qjfk_evolve),
        args.qjfk_evolve_pet,
    )
    reback_skin_draw = build_reback_skin_draw_config(args.reback_skin_draw, activities, bool(args.apply))
    reback_skin_select = build_reback_skin_select_config(
        args.reback_skin_task, args.reback_skin_option, args.reback_skin_choice,
        activities, bool(args.apply),
    )
    reback_skin_progress_select = build_reback_skin_progress_select_config(
        args.reback_skin_progress_task, args.reback_skin_progress_index, args.reback_skin_progress_option,
        args.reback_skin_progress_choice, args.reback_skin_progress_pet, args.reback_skin_progress_chain,
        activities, bool(args.apply),
    )
    if reback_skin_draw > 0 and reback_skin_select:
        raise SystemExit("回归抽皮肤抽奖与皮肤任选不能在同一批执行：先抽奖并重新只读预览后再确认选择")
    if reback_skin_draw > 0 and reback_skin_progress_select:
        raise SystemExit("回归抽皮肤抽奖与 Choice 进度奖励不能在同一批执行：先抽奖并重新只读预览后再确认选择")
    if reback_skin_select and reback_skin_progress_select:
        raise SystemExit("回归抽皮肤皮肤任选与 Choice 进度奖励不能在同一批执行：分批选择并逐次回读确认")
    yp_preview_owned_path = (args.owned_out or os.environ.get("AOQI_OWNED_FILE")
                             or os.path.join(os.path.dirname(REPO), "aoqi-owned.json"))
    yp_preview_plan = build_yp_preview_plan_config(
        args.yp_preview_task, args.yp_preview_plan, args.yp_preview_target,
        activities, bool(args.apply), yp_preview_owned_path,
    )
    xnb_pass_select = build_xnb_pass_select_config(
        args.xnb_pass_task, args.xnb_pass_level, args.xnb_pass_tier, args.xnb_pass_option,
        args.xnb_pass_choice, args.xnb_pass_pet, args.xnb_pass_race,
        activities, bool(args.apply),
    )

    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    owned_refresh = None
    refresh_error = None
    with client:
        if args.apply and needs_owned_refresh_before_apply(activities, select, qjfk_select, yp_preview_plan,
                                                            xnb_pass_select):
            refresh_mod = load_preclaim_refresh_module()
            try:
                owned_refresh = refresh_mod.read_and_refresh_owned(
                    client, out_path=args.owned_out, source="aoqi-activity preclaim", wait_ms=args.wait_ms,
                )
                refresh_mod.require_refresh_ok(owned_refresh, "领取精灵")
            except refresh_mod.RefreshError as e:
                refresh_error = str(e)
                owned_refresh = {"ok": False, "error": refresh_error}
                val = {"ok": False, "applied": False, "activities": {}, "errors": [refresh_error], "ownedRefresh": owned_refresh}
            else:
                val = client.eval(build_activity_js(activities, bool(args.apply), args.throttle_ms, args.wait_ms,
                                                   select, qjfk_select, reback_skin_select, reback_skin_draw,
                                                   reback_skin_progress_select, yp_preview_plan,
                                                   bool(args.xnb_pass_include_paid), xnb_pass_select))
        else:
            val = client.eval(build_activity_js(activities, bool(args.apply), args.throttle_ms, args.wait_ms,
                                               select, qjfk_select, reback_skin_select, reback_skin_draw,
                                               reback_skin_progress_select, yp_preview_plan,
                                               bool(args.xnb_pass_include_paid), xnb_pass_select))
        if args.apply and should_refresh_owned_after_activity(val) and not refresh_error:
            refresh_mod = load_preclaim_refresh_module()
            try:
                owned_refresh_after = refresh_mod.read_and_refresh_owned(
                    client, out_path=args.owned_out, source="aoqi-activity postwrite", wait_ms=args.wait_ms,
                )
            except Exception as e:
                owned_refresh_after = {"ok": False, "error": str(e)}
            val["ownedRefreshAfter"] = owned_refresh_after
            val["cacheStale"] = not (isinstance(owned_refresh_after, dict) and owned_refresh_after.get("ok") is True)
    if owned_refresh is not None:
        val["ownedRefresh"] = owned_refresh
    if refresh_error:
        val["applyError"] = f"领取前拥有精灵刷新失败，未发送任何写请求：{refresh_error}"
    refresh_warnings = []
    for refresh_info in (val.get("ownedRefresh"), val.get("ownedRefreshAfter")):
        refresh_warnings.extend(WRITE_UTILS.refresh_warning_messages(refresh_info))
    if refresh_warnings:
        existing_warnings = list(val.get("warnings") or [])
        for msg in refresh_warnings:
            if msg not in existing_warnings:
                existing_warnings.append(msg)
        val["warnings"] = existing_warnings
    val["schema"] = "aoqi-activity/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    val["activitiesRequested"] = activities
    attach_fiveday_details(val)
    annotate_reback_exchange(val, args.owned_out or DEFAULT_OWNED_PATH)
    WRITE_UTILS.finalize_write_result(val, action="请先只读复核领取/进化结果")
    WRITE_UTILS.atomic_write_json(out_path, val, indent=1)
    summary = summarize(val, active_only=bool(args.active_only))
    summary["out"] = out_path
    summary["elapsedSec"] = val.get("elapsedSec")
    summary["ownedRefresh"] = val.get("ownedRefresh")
    summary["ownedRefreshAfter"] = val.get("ownedRefreshAfter")
    summary["applyError"] = val.get("applyError")
    summary["strictRefresh"] = bool(args.strict_refresh)
    print(json.dumps(summary, ensure_ascii=False))
    if not val.get("ok"):
        return 2
    if args.strict_refresh and summary.get("cacheStale"):
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
