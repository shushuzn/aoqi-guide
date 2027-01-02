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

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity.json")
SUPPORTED = ["fiveday", "bilibili", "reback-login", "reback-collect", "reback-memory", "reback-task", "reback-skin", "qjfk",
             "yp-draw", "yp-forge", "yp-preorder", "yp-preview", "xnb-pass", "star-rank"]


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402,F401
    preclaim,  # noqa: E402,F401
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402,F401
from aoqi.activity_cli import run_main  # noqa: E402
from aoqi.activity_core import (  # noqa: E402,F401
    EXCHANGE_POLICY,
    FDG_PRIZE_NAMES,
    PET_ACQUIRE,
    QJFK_EVO_CONFIG,
    QJFK_PET_POOL,
    QJFK_PET_POOL_BY_RACE,
    QJFK_PET_POOL_PARAMS,
    QJFK_REWARDS,
    REBACK_TASK_RULES_LV4,
    XNB_PASS_FREE,
    XNB_PASS_PAID,
    _load_experience_fruit_prize_names,  # noqa: E402,F401
    attach_fiveday_details,
    build_activity_js,
    build_fdg_task_detail,
    build_reback_skin_draw_config,
    build_reback_skin_progress_select_config,
    build_reback_skin_select_config,
    build_reback_task_rules,
    build_select_config,
    build_xnb_pass_select_config,
    build_yp_preview_plan_config,
    has_successful_activity_write,
    needs_owned_refresh_before_apply,
    parse_activities,
    qjfk_material_grant,
    qjfk_pet_pool_candidate,
    should_refresh_owned_after_activity,
    summarize,
    xnb_pass_material_grant,
)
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


def load_api_module():
    return api_client


def load_preclaim_refresh_module():
    return preclaim


def qjfk_pet_evo_entry(race_id: int) -> dict | None:
    """读取官方 pet-evo-config 中目标的进化配置；配置缺失或损坏直接报错。"""
    return PET_ACQUIRE.evo_entry(int(race_id))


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
    return run_main(
        argv,
        load_api=load_api_module,
        load_preclaim_refresh=load_preclaim_refresh_module,
        build_qjfk_select_config=build_qjfk_select_config,
    )


if __name__ == "__main__":
    raise SystemExit(main())
