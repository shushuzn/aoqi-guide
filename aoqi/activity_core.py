"""奥奇传说 H5 活动奖励只读预览、固定奖励领取与选择契约配置核心。

从 `scripts/aoqi-activity.py` 迁入；脚本保留原始使用说明、静态兼容导入与 CLI 编排 `main`。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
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



# 官方奖励 material type/id -> 可读名称（来自 H5 materialdata / 经验果目录；未知类型保留原始编号）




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
from aoqi.activity_summary import (  # noqa: E402,F401
    FDG_PRIZE_NAMES,
    _load_experience_fruit_prize_names,
    _nonneg_int,
    build_fdg_task_detail,
    summarize,
)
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
