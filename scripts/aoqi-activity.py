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

from aoqi import api_client  # noqa: E402,F401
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



from aoqi.activity_core import (  # noqa: E402,F401
    build_activity_js,
    build_reback_skin_draw_config,
    build_reback_skin_progress_select_config,
    build_reback_skin_select_config,
    build_select_config,
    build_xnb_pass_select_config,
    build_yp_preview_plan_config,
    has_successful_activity_write,
    load_api_module,
    load_preclaim_refresh_module,
    needs_owned_refresh_before_apply,
    parse_activities,
    should_refresh_owned_after_activity,
    summarize,
)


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


def guard_select_step(task_path: str, choice: str, prefix: str = "选TA：") -> None:
    """在调用游戏写接口前，复用项目 kind:select 门禁校验用户确认与最终选项名。"""
    guard = os.path.join(HERE, "aoqi-op-guard.py")
    surface = f"{prefix}{choice}"
    cmd = [sys.executable, guard, "step", "--task", os.path.abspath(task_path), "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit("操作门禁未通过（" + surface + "）：" + msg)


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
