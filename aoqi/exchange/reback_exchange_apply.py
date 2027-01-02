# -*- coding: utf-8 -*-
"""回归兑换商店精灵兑换 + 进化接口包装（默认只读预览，--apply 才写入）。

协议：
- 兑换：XT `1008_20260313_es_1`，payload `{esi:11, bi:<商品index>, n:1, ci:<新变更集id>}`；
  任选 `Choice` 额外带 `ch:<选项下标>`
- 开启 PetOpen 后的领取/进化：XT `1022_1`，payload `{ci, pi:<前置实例id>, ri:<目标raceId>, evi:<cmdEvoId>, ch:1}`；
  官方 evoType=1 或 evoType=3 且未拥有前置时使用 `{pi:-1, ch:0}` 直接新获得

安全约束：
- 默认只读：仅读取兑换商店、背包和仓库，不发送写请求；
- `--apply` 必须同时提供 `--task`（已批准的 kind:select 契约）与 `--user-said`（用户确认原话），
  且 `--items` 必须明确点名要兑换的商品 index；
- 写前先用当前会话刷新 `aoqi-owned.json`（拥有身份字段），刷新失败立即中止且不发任何写请求；
- 支持 `PetOpen`（兑换后开启面板：evoType=1 仅直接新获得；evoType=2 必须用已拥有前置进化；
  evoType=3 有已拥有前置时优先放入前置进化继承，无前置时才直接新获得）、
  `PetGain`（兑换直接获得）、`Choice`（任选，`--choice-race` 指定选项 raceId）、
  `BatchMaterial`（批量材料，`--qty` 数量）与 `CommonEnhancePrize`（指定精灵养成，`--pet-id` 或
  `--pet-race` 指定背包内候选精灵）；
- 只处理已拥有前置（仅 evoType=2 需要）、未兑换、次数与余额足够的商品；目标已拥有或任何校验不通过即阻断；
- 每笔写请求前都调用 `aoqi-op-guard.py step`（surface 含具体精灵名）校验已批准方案；
- 逐只发送，任一失败立即停止且不重试；发送后回读兑换商店、背包与仓库校验；结果写仓库外。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from typing import Any

from .. import activity_config as ACTIVITY_CONFIG
from .. import api_client, pet_acquire, preclaim
from .. import write_utils as WRITE_UTILS
from . import claim_check as claim_check_mod
from . import exchange_policy as EXCHANGE_POLICY
from .reback_exchange import (
    REBACK_EXCHANGE_GOODS_LV4,
    REBACK_EXCHANGE_PETS_LV4,
)
from .reback_exchange_templates import (  # noqa: F401
    EXCHANGE_JS_TEMPLATE,
    READ_JS_TEMPLATE,
)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "scripts")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-reback-exchange-apply.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
GUIARD = os.path.join(HERE, "aoqi-op-guard.py")

PET_ACQUIRE = pet_acquire
EXCHANGE_POLICY = EXCHANGE_POLICY

EXCHANGE_SHOP_ID = 11
EXCHANGE_CMD = "1008_20260313_es_1"
EXCHANGE_READ_CMD = "1008_20260313_es_2"
EVO_CMD = "1022_1"
REBACK_ENHANCE_COMBOS = ["11", "91", "31", "41", "92", "34", "44", "84"]


def read_json(path: str, label: str = "JSON 文件") -> Any:
    try:
        return WRITE_UTILS.load_json_file(path, label=label)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def load_evo_config(path: str) -> dict[str, Any]:
    """读取 docs/data/pet-evo-config.json（entries 结构）或直接 raceId 映射。"""
    data = read_json(path, label="官方精灵进化配置")
    if not isinstance(data, dict):
        raise SystemExit(f"官方精灵进化配置必须是 JSON 对象：{path}")
    if "entries" in data:
        entries = data.get("entries")
        if not isinstance(entries, dict):
            raise SystemExit(f"官方精灵进化配置缺少 entries 对象：{path}")
    else:
        entries = data
    out: dict[str, Any] = {}
    for key, row in entries.items():
        if not isinstance(row, dict):
            raise SystemExit(f"官方精灵进化配置条目非法：{path} entries[{key!r}] 必须是对象")
        out[str(key)] = row
    return out


def load_meta() -> dict[int, dict[str, Any]]:
    meta: dict[int, dict[str, Any]] = {}
    for offer in REBACK_EXCHANGE_PETS_LV4:
        idx = int(offer.get("index") or 0)
        if idx > 0:
            meta[idx] = dict(offer)
    return meta


def load_goods_meta() -> dict[int, dict[str, Any]]:
    meta: dict[int, dict[str, Any]] = {}
    for offer in REBACK_EXCHANGE_GOODS_LV4:
        idx = int(offer.get("index") or 0)
        if idx > 0:
            item = dict(offer)
            EXCHANGE_POLICY.annotate_item(item)
            meta[idx] = item
    return meta


def fetch_official_activity_items(client, activity_js_path: str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """读取当前官方回归活动 JS，防止静态候选表过期导致把不在名单的精灵送入写请求。"""
    if activity_js_path:
        with open(activity_js_path, encoding="utf-8") as f:
            text = f.read()
        info = {"mode": "js-file", "sources": [os.path.abspath(activity_js_path)]}
    else:
        res = client.eval(ACTIVITY_CONFIG.build_fetch_js(ACTIVITY_CONFIG.DEFAULT_MATCH))
        if not isinstance(res, dict) or not isinstance(res.get("files"), dict):
            raise ValueError("未能从当前游戏页读取官方活动资源列表")
        texts: list[str] = []
        sources: list[str] = []
        for url, body in res["files"].items():
            if isinstance(body, str) and body and "ArrayData" in body:
                texts.append(body)
                sources.append(str(url))
        if not texts:
            raise ValueError("当前游戏页资源中未找到回归活动 ArrayData 配置；请确认活动已加载或改用 --activity-js")
        text = "\n".join(texts)
        info = {"mode": "live-h5", "sources": sources}
    items = ACTIVITY_CONFIG.extract_exchange_items(text, tier=4)
    if not items:
        raise ValueError("官方活动 JS 未解析到 tier=4 商品配置")
    return items, dict(info, itemCount=len(items))


def check_official_activity_config(client, requested_items: list[int],
                                   meta_map: dict[int, dict[str, Any]],
                                   goods_map: dict[int, dict[str, Any]],
                                   activity_js_path: str | None = None) -> dict[str, Any]:
    try:
        live_items, info = fetch_official_activity_items(client, activity_js_path)
    except Exception as exc:
        return {"ok": False, "error": f"官方活动配置实时核对失败：{exc}", "requested": list(requested_items)}
    cmp_result = ACTIVITY_CONFIG.compare_items(live_items, meta_map, goods_map, only_indices=requested_items)
    cmp_result.update(info)
    cmp_result["requested"] = list(requested_items)
    if not cmp_result.get("ok"):
        cmp_result["error"] = "官方活动配置已更新，仓库静态商品表与当前官方配置不一致，已阻止预览/兑换；请先用 aoqi-activity-config.py 核对并同步静态表"
    return cmp_result


def parse_currencies(raw: dict[str, Any]) -> dict[int, int]:
    """严格解析商店货币串 `cn="1:0#2:831"`，畸形分段直接抛 ValueError。"""
    if not isinstance(raw, dict):
        raise ValueError(f"兑换商店回包必须是对象：{type(raw).__name__}")
    cn = raw.get("cn")
    if cn is None:
        cn = ""
    if not isinstance(cn, str):
        raise ValueError(f"兑换商店 cn 必须是字符串：{cn!r}")
    out: dict[int, int] = {}
    for pair in cn.split("#"):
        if pair == "":
            continue
        if ":" not in pair:
            raise ValueError(f"兑换商店 cn 分段缺少冒号：{pair!r}")
        key, val = pair.split(":", 1)
        try:
            k, v = int(key), int(val)
        except ValueError as exc:
            raise ValueError(f"兑换商店 cn 分段不是整数：{pair!r}") from exc
        if k <= 0 or v < 0:
            raise ValueError(f"兑换商店 cn 分段非法：{pair!r}")
        if k in out:
            raise ValueError(f"兑换商店 cn 货币重复：{k}")
        out[k] = v
    return out


def _strict_flag(value: Any, label: str) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise ValueError(f"{label} 必须是布尔值或 0/1：{value!r}")


def item_state(raw: dict[str, Any], index: int) -> dict[str, Any]:
    """严格读取单项商店状态；缺失商品键视为未拥有，但出现畸形结构直接报错。"""
    if not isinstance(raw, dict):
        raise ValueError(f"兑换商店回包必须是对象：{type(raw).__name__}")
    key = f"bi{index}"
    st = raw.get(key)
    if st is None:
        st = {}
    if not isinstance(st, dict):
        raise ValueError(f"商店状态 {key} 必须是对象")
    pv = st.get("pv")
    if pv is None:
        pv = {}
    if not isinstance(pv, dict):
        raise ValueError(f"商店状态 {key}.pv 必须是对象")
    raw_pl = pv.get("pl")
    if raw_pl is None:
        raw_pl = []
    if not isinstance(raw_pl, list):
        raise ValueError(f"商店状态 {key}.pv.pl 必须是数组")
    pl = []
    for idx, item in enumerate(raw_pl):
        if not isinstance(item, dict):
            raise ValueError(f"商店状态 {key}.pv.pl[{idx}] 必须是对象")
        pg = _strict_flag(item.get("pg"), f"{key}.pv.pl[{idx}].pg")
        po = _strict_flag(item.get("po"), f"{key}.pv.pl[{idx}].po")
        pl.append({"pg": pg, "po": po, "claimed": bool(pg or po)})
    tl_raw = st.get("tl")
    if tl_raw is None:
        tl = 0
    elif isinstance(tl_raw, bool) or not isinstance(tl_raw, int) or tl_raw < 0:
        raise ValueError(f"商店状态 {key}.tl 必须是非负整数：{tl_raw!r}")
    else:
        tl = tl_raw
    pg = _strict_flag(pv.get("pg"), f"{key}.pv.pg")
    po = _strict_flag(pv.get("po"), f"{key}.pv.po")
    return {
        "pg": pg,
        "po": po,
        "claimed": bool(pg or po),
        "pl": pl,
        "tl": tl,
    }


def parse_items(value: str) -> list[int]:
    out: list[int] = []
    for token in str(value or "").replace("，", ",").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            idx = int(token)
        except ValueError:
            raise SystemExit(f"--items 包含非法商品 index：{token}")
        if idx <= 0:
            raise SystemExit(f"--items 必须为正整数：{token}")
        if idx in out:
            raise SystemExit(f"--items 重复：{idx}")
        out.append(idx)
    if not out:
        raise SystemExit("--items 不能为空")
    return out


def find_prereq(pets: list[dict[str, Any]], race_id: int) -> dict[str, Any] | None:
    return PET_ACQUIRE.find_prereq(pets, race_id)


def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, GUIARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit("任务契约校验未通过：" + msg)


def guard_step(task_path: str, surface: str) -> None:
    cmd = [sys.executable, GUIARD, "step", "--task", os.path.abspath(task_path), "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit(f"操作门禁未通过（{surface}）：{msg}")


def item_target_suffix(row: dict[str, Any]) -> str:
    """CommonEnhancePrize 目标精灵后缀，确保门禁 surface 写明已确认选项名。"""
    if row.get("kind") == "CommonEnhancePrize" and row.get("pet"):
        return f"→{row['pet'].get('name')}[{row['pet'].get('raceId')}]"
    return ""


def build_read_js(wait_ms: int, *, shop_id: int | None = None) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms)), "shopId": EXCHANGE_SHOP_ID if shop_id is None else int(shop_id),
           "exchangeReadCmd": EXCHANGE_READ_CMD, "combos": REBACK_ENHANCE_COMBOS}
    return READ_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def evolve_plan_from_row(row: dict[str, Any]) -> dict[str, Any]:
    """把兑换行还原为 validate_evolve_plan 可校验的 1022_1 计划。"""
    direct_new = bool(row.get("directNew"))
    return {
        "kind": "PetOpen",
        "raceId": int(row.get("ri") or row.get("raceId") or 0),
        "evi": int(row.get("evi") or 0),
        "ch": 0 if direct_new else 1,
        "pi": int(row.get("pi") if row.get("pi") is not None else 0),
        "directNew": direct_new,
        "predRaceId": 0 if direct_new else int(row.get("predRaceId") or row.get("prereqRaceId") or 0),
        "prereqRaces": [int(x) for x in (row.get("prereqRaces") or []) if int(x) > 0],
        "needsMoveToBag": bool(row.get("needsMoveToBag")),
    }


def validate_evolve_row(row: dict[str, Any]) -> str | None:
    return PET_ACQUIRE.validate_evolve_plan(evolve_plan_from_row(row))


def partial_exchange_state(row: dict[str, Any], item_out: dict[str, Any]) -> dict[str, Any] | None:
    """兑换已成功但 PetOpen 进化未完成时，输出结构化部分成功与恢复入口（不自动重试）。"""
    if row.get("action") != "exchange_then_evolve" or item_out.get("verified"):
        return None
    ex = item_out.get("exchange")
    if not isinstance(ex, dict) or ex.get("ok") is not True:
        return None
    ri = int(row.get("ri") or 0)
    recovery_args = ["--ri", str(ri)]
    if not row.get("directNew") and int(row.get("pi") or 0) > 0:
        recovery_args.extend(["--pi", str(int(row.get("pi") or 0))])
    return {
        "stage": "exchange_ok_evolve_pending",
        "raceId": ri,
        "currencySpent": int(row.get("cost") or 0),
        "opened": True,
        "recoveryScript": "scripts/aoqi-pet-evo.py",
        "recoveryArgs": recovery_args,
        "note": "兑换已成功并开启 PetOpen，但进化领取未完成；禁止重复兑换，按恢复脚本补齐领取",
    }


def build_exchange_js(meta: dict[str, Any], wait_ms: int, throttle_ms: int, *,
                      template: str | None = None, shop_id: int | None = None) -> str:
    kind = str(meta.get("kind") or meta.get("exchangeType") or "unknown")
    # 计划行同时带实际路线 directNew 与静态能力 targetDirectNew；实际路线优先，
    # 避免 Choice 目标支持直接新获得但账号已有前置、实际走继承时被当成 directNew。
    direct_new = bool(meta["directNew"]) if "directNew" in meta and meta.get("directNew") is not None else bool(meta.get("targetDirectNew"))
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "shopId": EXCHANGE_SHOP_ID if shop_id is None else int(shop_id),
        "index": int(meta["index"]), "cost": int(meta["cost"]),
        "daibiId": int(meta["daibiId"]), "limit": int(meta.get("limit") or 1),
        "kind": kind, "qty": int(meta.get("qty") or 1),
        "petId": int(meta.get("pet", {}).get("id") or 0),
        "petRace": int(meta.get("pet", {}).get("raceId") or 0),
        "petName": str(meta.get("pet", {}).get("name") or ""),
        "comboType": str(meta.get("comboType") or ""),
        "starSlot": int(((meta.get("pet") or {}).get("redStarPlan") or {}).get("slot", -1)),
        "starDefine": int(((meta.get("pet") or {}).get("redStarPlan") or {}).get("defineId", 0)),
        "chainIndex": int(((meta.get("pet") or {}).get("starChainPlan") or {}).get("chainIndex", -1)),
        "grant": meta.get("grant") if kind == "BatchMaterial" else None,
        "optionIndex": int(meta.get("choiceIndex", -1)),
        "targetKind": str(meta.get("targetExchangeType") or kind),
        "targetRace": int(meta.get("choiceRaceId") or meta.get("ri") or meta.get("raceId") or 0),
        "predId": int(meta.get("pi") or 0) if str(meta.get("targetExchangeType") or kind) == "PetOpen" and not direct_new else 0,
        "predRace": 0 if direct_new else int(meta.get("predRaceId") or meta.get("prereqRaceId") or 0),
        "prereqRaces": [int(x) for x in (meta.get("prereqRaces") or [])],
        "needsMoveToBag": bool(meta.get("needsMoveToBag")),
        "directNew": direct_new,
        "exchangeCmd": EXCHANGE_CMD, "exchangeReadCmd": EXCHANGE_READ_CMD,
    }
    js = WRITE_UTILS.inject_write_resp_classifier(EXCHANGE_JS_TEMPLATE if template is None else template)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_move_js(pred_id: int, wait_ms: int, throttle_ms: int,
                  pred_race: int | None = None) -> str:
    return PET_ACQUIRE.build_move_js(pred_id, wait_ms, throttle_ms, pred_race=pred_race)


def build_evolve_js(pi: int, pred_race: int, ri: int, evi: int, wait_ms: int, throttle_ms: int,
                    ch: int = 1, prereq_races: list[int] | None = None) -> str:
    return PET_ACQUIRE.build_evolve_js(pi, pred_race, ri, evi, wait_ms, throttle_ms, ch=ch,
                                       prereq_races=prereq_races)


def eligible_astrolabe_chains(pet: dict[str, Any]) -> list[int]:
    """返回可激活普通星迹链（内圈与外圈均未点亮且非专属）的 chainIndex 列表。"""
    chains = pet.get("astrolabeChains")
    if not isinstance(chains, list):
        return []
    out: list[int] = []
    for ch in chains:
        if not isinstance(ch, dict):
            continue
        slots = ch.get("slots") or []
        if not isinstance(slots, list) or any(s.get("isExclusive") for s in slots if isinstance(s, dict)):
            continue
        junior = next((s for s in slots if isinstance(s, dict) and s.get("isJunior")), None)
        senior = next((s for s in slots if isinstance(s, dict) and s.get("isSenior")), None)
        if not junior or not senior or junior.get("isTBD") or senior.get("isTBD"):
            continue
        if not junior.get("isLighted") and not senior.get("isLighted"):
            out.append(int(ch.get("index") if ch.get("index") is not None else 0))
    return out


def pick_astrolabe_chain(pet: dict[str, Any]) -> dict[str, Any] | None:
    chains = eligible_astrolabe_chains(pet)
    return {"chainIndex": chains[0]} if chains else None


def strengthen_precheck(pet: dict[str, Any], combo: str) -> str | None:
    reach = pet.get("reachCombo") or {}
    if combo in ("7", "8", "11", "41", "62", "91", "31") and reach.get(combo) is True:
        return "目标精灵已达到该养成组合，禁止重复兑换"
    if combo == "44":
        slots = int(pet.get("yuanhunSlots") or 0)
        active = int(pet.get("yuanhunActive") or 0)
        if slots > 0 and active >= slots:
            return "目标精灵专属元魂已全部觉醒，无法继续兑换"
        slot_list = pet.get("yuanhunSlotList") or []
        if slot_list and not any(
            int(s.get("exclusiveId") or 0) > 0 and not s.get("isActivateExclusive")
            for s in slot_list if isinstance(s, dict)
        ):
            return "目标精灵没有可觉醒的专属元魂槽"
    if combo == "92":
        stage = int(pet.get("sourceStage") or 0)
        max_stage = int(pet.get("sourceMaxStage") or 0)
        if max_stage > 0 and stage >= max_stage:
            return "目标精灵源兽神觉已满阶，无法继续兑换"
    if combo == "34":
        plan = pet.get("redStarPlan") or {}
        slot = plan.get("slot")
        if not plan or int(plan.get("defineId") or 0) <= 0 or slot is None or int(slot) < 0:
            return "未找到可装备的官方推荐红星或可用非万变星神槽"
    if combo == "84":
        if not pick_astrolabe_chain(pet):
            return "目标精灵没有可激活的普通星迹线（需内圈与外圈均未激活）"
    return None


def resolve_enhance_target(pets: list[dict[str, Any]], candidates: list[int],
                           pet_id: int, pet_race: int) -> tuple[str | None, dict[str, Any] | None]:
    pack = [p for p in pets if p.get("bag") == "pack"]
    wh = [p for p in pets if p.get("bag") != "pack"]
    if pet_id > 0:
        hits = [p for p in pack if int(p.get("id") or 0) == pet_id]
        if not hits:
            if any(int(p.get("id") or 0) == pet_id for p in wh):
                return "目标精灵在仓库，需先取回背包", None
            return f"背包中未找到实例 id={pet_id}", None
        pet = hits[0]
        race = int(pet.get("raceId") or 0)
        if pet_race and race != pet_race:
            return f"实例 id={pet_id} 的 raceId={race} 与 --pet-race={pet_race} 不一致", None
        if candidates and race not in candidates:
            return f"精灵 raceId={race} 不在该商品候选列表内", None
        return None, pet
    if pet_race > 0:
        if candidates and pet_race not in candidates:
            return f"精灵 raceId={pet_race} 不在该商品候选列表内", None
        hits = [p for p in pack if int(p.get("raceId") or 0) == pet_race]
        if len(hits) > 1:
            ids = [int(p.get("id") or 0) for p in hits]
            return f"背包中有多个该精灵实例 {ids}，请改用 --pet-id", None
        if not hits:
            if any(int(p.get("raceId") or 0) == pet_race for p in wh):
                return "目标精灵在仓库，需先取回背包", None
            return f"背包中未找到 raceId={pet_race}", None
        return None, hits[0]
    return "强化商品必须指定 --pet-id 或 --pet-race", None


def _strict_snapshot_int(value: Any, label: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} 缺失或类型非法：{value!r}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
    else:
        raise ValueError(f"{label} 必须是整数：{value!r}")
    if positive and num <= 0:
        raise ValueError(f"{label} 必须为正整数：{value!r}")
    if not positive and num < 0:
        raise ValueError(f"{label} 必须为非负整数：{value!r}")
    return num


def snapshot_pets_strict(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """严格解析兑换快照的 pets，保留额外养成字段供强化预检使用。"""
    if not isinstance(snapshot, dict):
        raise ValueError(f"兑换快照不是对象：{type(snapshot).__name__}")
    raw = snapshot.get("pets")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("兑换快照 pets 必须是数组")
    out: list[dict[str, Any]] = []
    for idx, p in enumerate(raw):
        if not isinstance(p, dict):
            raise ValueError(f"兑换快照 pets[{idx}] 必须是对象")
        rec = dict(p)
        rec["id"] = _strict_snapshot_int(p.get("id"), f"pets[{idx}].id", positive=True)
        rec["raceId"] = _strict_snapshot_int(p.get("raceId"), f"pets[{idx}].raceId", positive=True)
        level_raw = p.get("level")
        rec["level"] = 0 if level_raw is None else _strict_snapshot_int(
            level_raw, f"pets[{idx}].level", positive=False)
        rec["name"] = str(p.get("name") or "")
        rec["bag"] = str(p.get("bag") or "pack")
        out.append(rec)
    return out


def snapshot_summary(snapshot: Any, *, include_raw: bool = False) -> dict[str, Any]:
    """生成只读回包摘要；畸形回包不抛异常，把原因写入 errors。"""
    if not isinstance(snapshot, dict):
        return {
            "ok": False, "errors": [f"读取回包不是对象：{type(snapshot).__name__}"],
            "packCount": None, "capacity": None, "petCount": 0, "currencies": {},
            **({"exchangeRaw": None} if include_raw else {}),
        }
    errors = list(snapshot.get("errors")) if isinstance(snapshot.get("errors"), list) else []
    raw_points = snapshot.get("exchangeRaw")
    try:
        currencies = parse_currencies({} if raw_points is None else raw_points)
    except ValueError as exc:
        currencies = {}
        errors.append(f"exchangeRaw 非法：{exc}")
    pets = snapshot.get("pets")
    pet_count = 0
    if pets is not None:
        try:
            pet_count = len(snapshot_pets_strict(snapshot))
        except ValueError as exc:
            errors.append(f"pets 记录非法：{exc}")
            pet_count = None
    out: dict[str, Any] = {
        "ok": snapshot.get("ok") and not errors, "errors": errors,
        "packCount": snapshot.get("packCount"), "capacity": snapshot.get("capacity"),
        "petCount": pet_count,
        "currencies": currencies,
    }
    if include_raw:
        out["exchangeRaw"] = raw_points
    return out


def plan_items(items: list[int], meta_map: dict[int, dict[str, Any]], evo_config: dict[str, Any],
               snapshot: dict[str, Any], goods_map: dict[int, dict[str, Any]] | None = None,
               target_pet_id: int = 0, target_pet_race: int = 0, qty: int = 1,
               choice_race: int = 0, star_trace_count: int = 0) -> dict[str, Any]:
    goods_map = goods_map or {}
    try:
        pets = snapshot_pets_strict(snapshot)
        raw = snapshot.get("exchangeRaw")
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ValueError("兑换商店 exchangeRaw 必须是对象")
        currencies = parse_currencies(raw)
        pack_raw = snapshot.get("packCount")
        pack_count = 0 if pack_raw is None else _strict_snapshot_int(pack_raw, "packCount", positive=False)
        cap_raw = snapshot.get("capacity")
        capacity = 0 if cap_raw is None else _strict_snapshot_int(cap_raw, "capacity", positive=False)
    except ValueError as exc:
        err = f"兑换快照记录非法：{exc}"
        return {
            "canApply": False, "errors": [err],
            "items": [{"index": idx, "action": "blocked", "blockedReason": err, "qty": 1, "name": ""}
                      for idx in items],
            "currencies": {}, "snapshotError": str(exc),
        }
    plan: dict[str, Any] = {"canApply": True, "errors": [], "items": [], "currencies": currencies}
    spent: dict[int, int] = {}
    used_pred_ids: dict[int, int] = {}
    used_target_races: dict[int, int] = {}
    for idx in items:
        pet_meta = meta_map.get(idx)
        good_meta = goods_map.get(idx)
        row: dict[str, Any] = {"index": idx}
        if not pet_meta and not good_meta:
            row["blockedReason"] = "未知商品 index"
            row["action"] = "blocked"
            plan["errors"].append(f"{idx}: 未知商品 index")
            plan["items"].append(row)
            continue
        if good_meta:
            meta = good_meta
            kind = str(meta.get("kind") or "unknown")
            unit_qty = int(qty or 1)
            daibi_id = int(meta.get("daibiId") or 0)
            unit_cost = int(meta.get("cost") or 0)
            row.update({
                "index": idx, "name": meta.get("name"), "kind": kind,
                "cost": unit_cost, "daibiId": daibi_id, "limit": int(meta.get("limit") or 0),
                "qty": unit_qty, "costTotal": unit_cost * unit_qty,
                "exchangeType": kind,
                "exchangeTypeLabel": "批量材料" if kind == "BatchMaterial" else "指定精灵养成",
            })
            if meta.get("priorityRank"):
                row["priorityRank"] = int(meta["priorityRank"])
            blocked = None
            if meta.get("forbiddenReason"):
                blocked = str(meta["forbiddenReason"])
            elif kind not in ("BatchMaterial", "CommonEnhancePrize"):
                blocked = f"不支持的兑换类型：{kind}"
            elif kind != "BatchMaterial" and unit_qty != 1:
                blocked = "指定精灵养成商品每次只能兑换 1 个"
            else:
                st = item_state(raw, idx)
                row["shopState"] = st
                need_cost = unit_cost * unit_qty
                if int(st["tl"]) + unit_qty > int(meta.get("limit") or 0):
                    blocked = f"超过本期限购：已兑换 {st['tl']} + {unit_qty} > {meta.get('limit')}"
                elif (int(currencies.get(daibi_id, 0)) - spent.get(daibi_id, 0)) < need_cost:
                    blocked = "代币余额不足（按本批前序兑换累计计算）"
                elif kind == "BatchMaterial":
                    row["grant"] = meta.get("grant") or {}
                else:
                    combo = str(meta.get("comboType") or "")
                    candidates = [int(x) for x in (meta.get("candidates") or [])]
                    block, pet = resolve_enhance_target(pets, candidates, int(target_pet_id or 0), int(target_pet_race or 0))
                    if block:
                        blocked = block
                    else:
                        row["pet"] = {
                            "id": int(pet.get("id") or 0), "raceId": int(pet.get("raceId") or 0),
                            "name": pet.get("name") or "", "level": int(pet.get("level") or 0),
                        }
                        for extra_key in ("reachCombo", "yuanhunSlots", "yuanhunActive", "yuanhunSlotList",
                                          "sourceStage", "sourceMaxStage", "redStarSlots", "redStarPlan",
                                          "astrolabeChains"):
                            if extra_key in pet:
                                row["pet"][extra_key] = pet.get(extra_key)
                        row["comboType"] = combo
                        row["candidateCount"] = len(candidates)
                        if combo == "84":
                            chain_plan = pick_astrolabe_chain(pet)
                            if chain_plan:
                                row["pet"]["starChainPlan"] = chain_plan
                        blocked = strengthen_precheck(pet, combo)
                        if not blocked and combo == "84" and int(star_trace_count or 0) > 1:
                            repeat = int(star_trace_count)
                            chains = eligible_astrolabe_chains(pet)
                            if repeat > len(chains):
                                blocked = f"目标精灵仅有 {len(chains)} 条可激活普通星迹线，无法兑换 {repeat} 条"
                            elif int(st["tl"]) + repeat > int(meta.get("limit") or 0):
                                blocked = f"超过本期限购：已兑换 {st['tl']} + {repeat} > {meta.get('limit')}"
                            elif (int(currencies.get(daibi_id, 0)) - spent.get(daibi_id, 0)) < unit_cost * repeat:
                                blocked = "代币余额不足（按本批前序兑换累计计算）"
            if blocked:
                row["action"] = "blocked"
                row["blockedReason"] = blocked
                plan["errors"].append(f"{idx} {meta.get('name')}: {blocked}")
                plan["items"].append(row)
            elif kind == "CommonEnhancePrize" and str(meta.get("comboType") or "") == "84" and int(star_trace_count or 0) > 1:
                repeat = int(star_trace_count)
                chains = eligible_astrolabe_chains(pet)
                for ordinal, chain_index in enumerate(chains[:repeat], 1):
                    expanded = json.loads(json.dumps(row, ensure_ascii=False))
                    expanded["pet"]["starChainPlan"] = {"chainIndex": int(chain_index)}
                    expanded["action"] = "exchange"
                    expanded["costTotal"] = unit_cost
                    expanded["starTraceOrdinal"] = ordinal
                    expanded["starTraceTotal"] = repeat
                    plan["items"].append(expanded)
                spent[daibi_id] = spent.get(daibi_id, 0) + unit_cost * repeat
            else:
                row["action"] = "exchange"
                spent[daibi_id] = spent.get(daibi_id, 0) + unit_cost * unit_qty
                plan["items"].append(row)
            continue

        meta = pet_meta
        etype = str(meta.get("exchangeType") or "unknown")
        row.update({
            "index": idx, "name": meta.get("name"), "cost": int(meta.get("cost") or 0),
            "daibiId": int(meta.get("daibiId") or 0), "exchangeType": etype,
            "exchangeTypeLabel": meta.get("exchangeTypeLabel") or activity_type_label(etype),
            "raceId": int(meta.get("raceId") or 0), "prereqRaceId": int(meta.get("prereqRaceId") or 0),
            "prereqName": meta.get("prereqName") or "", "qty": 1,
        })
        target_meta = meta
        target_etype = etype
        option_index: int | None = None
        blocked = None
        if etype == "Choice":
            options = [o for o in (meta.get("options") or []) if isinstance(o, dict)]
            if int(qty or 1) != 1:
                blocked = "任选商品每次只能兑换 1 个"
            elif int(choice_race or 0) <= 0:
                blocked = "任选商品必须指定 --choice-race（选项 raceId）"
            else:
                hits = [(i, o) for i, o in enumerate(options)
                        if int(o.get("raceId") or 0) == int(choice_race)]
                if not hits:
                    opts_text = "、".join(f"{o.get('name')}({o.get('raceId')})" for o in options)
                    blocked = f"任选选项中不存在 raceId={choice_race}（可选：{opts_text}）"
                else:
                    option_index, target_meta = hits[0]
                    target_etype = str(target_meta.get("exchangeType") or "unknown")
                    row.update({
                        "choiceIndex": option_index, "choiceRaceId": int(choice_race),
                        "choiceName": target_meta.get("name") or "",
                        "name": f"{meta.get('name')}→{target_meta.get('name')}",
                        "raceId": int(target_meta.get("raceId") or 0),
                        "prereqRaceId": int(target_meta.get("prereqRaceId") or 0),
                        "prereqName": target_meta.get("prereqName") or "",
                        "targetExchangeType": target_etype,
                        "targetDirectNew": bool(target_meta.get("directNew")),
                        "targetEvoType": int(target_meta.get("evoType") or 0),
                    })
        elif int(qty or 1) != 1:
            blocked = "精灵兑换每次只能兑换 1 个"
        if not blocked and target_etype not in ("PetOpen", "PetGain"):
            blocked = f"不支持的兑换类型：{target_etype}（本脚本仅支持 PetOpen / PetGain / Choice / BatchMaterial / CommonEnhancePrize）"
        if not blocked:
            st = item_state(raw, idx)
            row["shopState"] = st
            target_race = int(target_meta.get("raceId") or 0)
            limit = int(meta.get("limit") or 1)
            daibi_id = int(meta.get("daibiId") or 0)
            cost = int(meta.get("cost") or 0)
            if etype == "Choice":
                if st["claimed"] or any(bool(x.get("claimed")) for x in (st.get("pl") or [])):
                    blocked = "任选商品已选择/已兑换，禁止重复领取"
                elif st["tl"] >= limit:
                    blocked = "商品可兑换次数已用尽"
                elif option_index is not None and option_index < len(st.get("pl") or []) and st["pl"][option_index].get("claimed"):
                    blocked = "任选选项已领取"
            else:
                if st["claimed"]:
                    blocked = "商品已兑换/已开启，禁止重复兑换"
                elif st["tl"] >= limit:
                    blocked = "商品可兑换次数已用尽"
            if not blocked and (int(currencies.get(daibi_id, 0)) - spent.get(daibi_id, 0)) < cost:
                blocked = "代币余额不足（按本批前序兑换累计计算）"
            elif not blocked and any(int(p.get("raceId") or 0) == target_race for p in pets):
                blocked = f"目标精灵已拥有（raceId={target_race}），禁止重复兑换"
        if not blocked and target_etype == "PetOpen":
            target_race = int(target_meta.get("raceId") or 0)
            evo = evo_config.get(str(target_race)) or {}
            row["prereqRaces"] = [int(x) for x in (evo.get("requiredRaces") or []) if int(x) > 0]
            pack_pets = [p for p in pets if (p.get("bag") or "pack") == "pack"]
            wh_pets = [p for p in pets if (p.get("bag") or "pack") != "pack"]
            pet_meta, pet_err = PET_ACQUIRE.resolve_pet_acquisition(
                "PetOpen", target_race, pack_pets, wh_pets,
                label=str(target_meta.get("name") or ""),
                evo=evo if isinstance(evo, dict) else None,
                config_path=DEFAULT_EVO_CONFIG,
                evo_type_fallback=int(target_meta.get("evoType") or 0),
                direct_new_fallback=bool(target_meta.get("directNew")),
            )
            row["ri"] = target_race
            row["targetName"] = target_meta.get("name") or ""
            if pet_err:
                blocked = pet_err
            else:
                evo_type = int(pet_meta.get("evoType") or 0)
                row["evoType"] = evo_type
                row["exchangeTypeLabel"] = {
                    1: "仅新获得", 2: "仅放入进化", 3: "新获得或进化",
                }.get(evo_type, "")
                row["directNew"] = bool(pet_meta.get("directNew"))
                row["evi"] = int(pet_meta.get("evi") or 0)
                if row["directNew"]:
                    row.update({"pi": -1, "predLevel": 0, "predBag": "none",
                                "needsMoveToBag": False, "predRaceId": 0})
                else:
                    row.update({
                        "pi": int(pet_meta.get("pi") or 0),
                        "predLevel": int(pet_meta.get("predLevel") or 0),
                        "predBag": pet_meta.get("predBag") or "pack",
                        "needsMoveToBag": bool(pet_meta.get("needsMoveToBag")),
                        "predRaceId": int(pet_meta.get("predRaceId") or 0),
                    })
                evolve_err = validate_evolve_row(row)
                if evolve_err:
                    blocked = f"进化负载校验失败：{evolve_err}"
                elif row.get("needsMoveToBag"):
                    if capacity > 0 and pack_count >= capacity:
                        blocked = f"背包已满（{pack_count}/{capacity}），无法把前置形态取回背包"
                    else:
                        pack_count += 1
        elif not blocked and target_etype == "PetGain":
            row.update({"ri": int(target_meta.get("raceId") or 0),
                        "targetName": target_meta.get("name") or ""})
        if not blocked and target_etype in ("PetOpen", "PetGain"):
            target_race = int(row.get("ri") or row.get("raceId") or 0)
            pred_id = int(row.get("pi") or 0) if (target_etype == "PetOpen" and not row.get("directNew")) else 0
            if target_race > 0 and target_race in used_target_races:
                blocked = f"目标精灵 raceId={target_race} 已被本批第 {used_target_races[target_race]} 项获取，禁止重复兑换"
            elif pred_id > 0 and pred_id in used_pred_ids:
                blocked = f"前置实例 id={pred_id} 已被本批第 {used_pred_ids[pred_id]} 项消耗，禁止重复使用"
            if blocked and row.get("needsMoveToBag"):
                pack_count = max(0, pack_count - 1)
            if not blocked:
                if target_race > 0:
                    used_target_races[target_race] = idx
                if pred_id > 0:
                    used_pred_ids[pred_id] = idx
        if not blocked:
            row["action"] = "exchange_then_evolve" if target_etype == "PetOpen" else "exchange"
        if blocked:
            row["action"] = "blocked"
            row["blockedReason"] = blocked
            plan["errors"].append(f"{idx} {row.get('name') or meta.get('name')}: {blocked}")
        else:
            spent[int(meta.get("daibiId") or 0)] = spent.get(int(meta.get("daibiId") or 0), 0) + int(meta.get("cost") or 0)
        plan["items"].append(row)
    plan["canApply"] = not plan["errors"] and bool(plan["items"])
    return plan


def activity_type_label(etype: str) -> str:
    return {"PetOpen": "开启进化", "PetGain": "直接获得", "Choice": "任选",
            "BatchMaterial": "批量材料", "CommonEnhancePrize": "指定精灵养成"}.get(etype, "未知")


def dirty_worktree_files(repo_root: str = REPO) -> list[str]:
    """返回仓库内已跟踪但未提交的文件变更（忽略未跟踪文件）。"""
    try:
        proc = subprocess.run(
            ["git", "-C", repo_root, "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, timeout=10,
        )
    except Exception:
        return []
    if proc.returncode != 0:
        return []
    return [line for line in proc.stdout.splitlines() if line.strip()]


def execute_plan_on_snapshot(client, snapshot, items, meta_map, evo_config, goods_map,
                             pet_id, pet_race, qty, args, refresh_mod, out_path,
                             choice_race=0, star_trace_count=0):
    """在当前快照上规划并执行一个目标，返回 (plan, owned_refresh, apply_error, outcomes)。"""
    plan = plan_items(items, meta_map, evo_config, snapshot, goods_map,
                      target_pet_id=pet_id, target_pet_race=pet_race, qty=qty,
                      choice_race=choice_race, star_trace_count=star_trace_count)
    if not isinstance(snapshot, dict):
        plan["canApply"] = False
        plan["errors"].append("snapshot: 兑换快照不是对象")
    elif snapshot.get("errors") or not snapshot.get("ok"):
        plan["canApply"] = False
        snap_errors = snapshot.get("errors")
        if isinstance(snap_errors, list):
            plan["errors"].extend(f"snapshot: {x}" for x in snap_errors)
        elif snap_errors:
            plan["errors"].append(f"snapshot: {snap_errors}")
        else:
            plan["errors"].append("snapshot: exchange getInfo failed")
    owned_refresh = None
    apply_error = None
    if args.apply and plan.get("canApply"):
        try:
            owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                snapshot, out_path=args.owned_out, source="aoqi-reback-exchange-apply prewrite",
            )
            refresh_mod.require_refresh_ok(owned_refresh, "回归兑换/进化")
        except Exception as e:
            owned_refresh = {"ok": False, "error": str(e)}
            plan["canApply"] = False
            apply_error = f"写前拥有精灵刷新失败，未发送任何写请求：{e}"
    elif args.apply and not plan.get("canApply"):
        apply_error = "计划不可执行（存在错误或阻断项），未发送任何写请求"
    outcomes: list[dict[str, Any]] = []

    class _ItemStop(Exception):
        pass

    if args.apply and plan.get("canApply"):
        for row in plan["items"]:
            item_out: dict[str, Any] = {
                "index": row["index"], "name": row.get("name"),
                "action": row.get("action"), "exchange": None, "move": None, "evolve": None,
                "verified": False, "errors": [],
            }
            evolve_js = None
            move_js = None
            direct_new = False
            pred_race = 0
            try:
                if row.get("action") == "exchange_then_evolve":
                    evolve_err = validate_evolve_row(row)
                    if evolve_err:
                        item_out["errors"].append("写前进化负载校验失败：" + evolve_err)
                        raise _ItemStop()
                    direct_new = bool(row.get("directNew"))
                    pred_race = 0 if direct_new else int(row.get("predRaceId") or row.get("prereqRaceId") or 0)
                    try:
                        if row.get("needsMoveToBag"):
                            move_js = build_move_js(int(row["pi"]), args.wait_ms,
                                                    args.throttle_ms, pred_race=pred_race)
                        evolve_js = build_evolve_js(
                            int(row["pi"]), pred_race, int(row["ri"]), int(row["evi"]),
                            args.wait_ms, args.throttle_ms, ch=0 if direct_new else 1,
                            prereq_races=[int(x) for x in (row.get("prereqRaces") or [])])
                    except Exception as exc:
                        item_out["errors"].append("写前进化负载构造失败：" + str(exc))
                        raise _ItemStop()
                target_suffix = item_target_suffix(row)
                surface = f"兑换：{row.get('name')}{target_suffix}"
                if int(row.get("qty") or 1) > 1:
                    surface += f"×{row['qty']}"
                guard_step(args.task, surface)
                ex = client.eval(build_exchange_js(row, args.wait_ms, args.throttle_ms))
                item_out["exchange"] = ex
                item_out["errors"].extend(x for x in (ex.get("errors") or []))
                if not ex.get("ok"):
                    if not item_out["errors"]:
                        item_out["errors"].append("兑换写请求或回读校验未通过")
                    raise _ItemStop()
                if row.get("action") == "exchange_then_evolve":
                    done_surface = f"确定：{row.get('name')}{target_suffix}{'新获得' if direct_new else '进化'}"
                    if row.get("needsMoveToBag"):
                        guard_step(args.task, done_surface)
                        mv = client.eval(move_js)
                        item_out["move"] = mv
                        item_out["errors"].extend(x for x in (mv.get("errors") or []))
                        if not mv.get("ok"):
                            if not item_out["errors"]:
                                item_out["errors"].append("前置精灵取回背包未通过")
                            raise _ItemStop()
                    else:
                        guard_step(args.task, done_surface)
                    ev = client.eval(evolve_js)
                    item_out["evolve"] = ev
                    item_out["errors"].extend(x for x in (ev.get("errors") or []))
                    if not ev.get("ok"):
                        if not item_out["errors"]:
                            item_out["errors"].append("进化写请求或回读校验未通过")
                        raise _ItemStop()
                    item_out["verified"] = True
                elif (row.get("targetExchangeType") or row.get("exchangeType")) == "PetGain":
                    guard_step(args.task, f"确定：{row.get('name')}{target_suffix}兑换完成")
                    verify_snap = client.eval(build_read_js(args.wait_ms))
                    if not isinstance(verify_snap, dict):
                        item_out["verifySnapshot"] = {
                            "ok": False, "errors": [f"回读回包不是对象：{type(verify_snap).__name__}"],
                            "targetOwned": False,
                        }
                        item_out["errors"].append("回读快照不是对象")
                        raise _ItemStop()
                    snap_errors = verify_snap.get("errors")
                    snap_errors_list = list(snap_errors) if isinstance(snap_errors, list) else []
                    if not verify_snap.get("ok") or snap_errors_list:
                        msg = "；".join(str(x) for x in snap_errors_list) or "回读快照 ok=false"
                        item_out["verifySnapshot"] = {
                            "ok": False, "errors": snap_errors_list or [msg], "targetOwned": False,
                        }
                        item_out["errors"].append(f"回读快照失败：{msg}")
                        raise _ItemStop()
                    try:
                        verify_pets = snapshot_pets_strict(verify_snap)
                    except ValueError as exc:
                        item_out["verifySnapshot"] = {
                            "ok": verify_snap.get("ok"),
                            "errors": [f"回读快照精灵记录非法：{exc}"],
                            "targetOwned": False,
                        }
                        item_out["errors"].append(f"回读快照精灵记录非法：{exc}")
                        raise _ItemStop()
                    target_owned = any(
                        p["raceId"] == int(row.get("ri") or 0) for p in verify_pets
                    )
                    item_out["verifySnapshot"] = {
                        "ok": verify_snap.get("ok"),
                        "errors": snap_errors_list,
                        "targetOwned": target_owned,
                    }
                    if target_owned:
                        item_out["verified"] = True
                    else:
                        item_out["errors"].append("回读背包/仓库未找到目标精灵")
                        raise _ItemStop()
                else:
                    guard_step(args.task, f"确定：{row.get('name')}{target_suffix}兑换完成")
                    verify_snap = client.eval(build_read_js(args.wait_ms))
                    if not isinstance(verify_snap, dict):
                        item_out["errors"].append(f"回读回包不是对象：{type(verify_snap).__name__}")
                        raise _ItemStop()
                    snap_errors = verify_snap.get("errors")
                    snap_errors_list = list(snap_errors) if isinstance(snap_errors, list) else []
                    if not verify_snap.get("ok") or snap_errors_list:
                        msg = "；".join(str(x) for x in snap_errors_list) or "回读快照 ok=false"
                        item_out["verifySnapshot"] = {
                            "ok": False, "errors": snap_errors_list or [msg],
                        }
                        item_out["errors"].append(f"回读快照失败：{msg}")
                        raise _ItemStop()
                    raw_after = verify_snap.get("exchangeRaw")
                    if raw_after is None:
                        raw_after = {}
                    if not isinstance(raw_after, dict):
                        item_out["errors"].append("回读兑换数据不是对象")
                        raise _ItemStop()
                    st_after = item_state(raw_after, int(row["index"]))
                    before_tl = int((row.get("shopState") or {}).get("tl") or 0)
                    target_tl = before_tl + int(row.get("qty") or 1)
                    item_out["verifySnapshot"] = {
                        "ok": verify_snap.get("ok"), "errors": snap_errors_list,
                        "shopStateAfter": st_after, "targetTl": target_tl,
                    }
                    if st_after["tl"] >= target_tl:
                        item_out["verified"] = True
                    else:
                        item_out["errors"].append(
                            f"回读商店限购计数未增加：{before_tl} -> {st_after['tl']}，期望至少 {target_tl}")
                        raise _ItemStop()
            except _ItemStop:
                pass
            except (SystemExit, Exception) as exc:
                msg = str(exc) or exc.__class__.__name__
                item_out["errors"].append(f"执行中断：{msg}")
                if apply_error is None:
                    apply_error = f"第 {row['index']} 项执行中断：{msg}"
            partial = partial_exchange_state(row, item_out)
            if partial:
                item_out["partialState"] = partial
            outcomes.append(item_out)
            if item_out["errors"]:
                break
    return plan, owned_refresh, apply_error, outcomes


refresh_is_stale = WRITE_UTILS.refresh_is_stale
attach_refresh_status = WRITE_UTILS.attach_refresh_status
result_exit_code = WRITE_UTILS.result_exit_code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="回归兑换商店精灵兑换+进化接口包装（默认只读预览，--apply 才写入）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--items", required=True, help="要兑换/进化的回归兑换商品 index，逗号分隔（如 165,172 或 147,152；155 金币已禁止兑换）")
    ap.add_argument("--qty", type=int, default=1, help="BatchMaterial 商品兑换数量（默认 1；精灵与 CommonEnhancePrize 只能为 1）")
    ap.add_argument("--choice-race", type=int, default=0, help="Choice 任选商品的目标 raceId（如 SSS精灵任选选弥梦离传 6531）")
    ap.add_argument("--star-trace-count", type=int, default=0, help="商品154指定精灵满1条星迹的连续兑换条数（>1 时按未点亮普通星迹链依次生成）")
    ap.add_argument("--pet-id", type=int, default=0, help="CommonEnhancePrize 目标精灵实例 id（必须在背包）")
    ap.add_argument("--pet-race", type=int, default=0, help="CommonEnhancePrize 目标精灵 raceId（背包唯一实例时可用）")
    ap.add_argument("--pet-ids", default="", help="批量 CommonEnhancePrize 目标精灵实例 id，逗号分隔；同一浏览器会话逐个兑换")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换与进化写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--activity-js", help="官方回归活动 JS 文件（离线核对候选表；默认从当前游戏页资源实时抓取）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="写前刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    claim_check = claim_check_mod
    try:
        out_path = claim_check.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
    items = parse_items(args.items)
    if args.qty < 1:
        raise SystemExit("--qty 必须为正整数")
    if args.star_trace_count < 0:
        raise SystemExit("--star-trace-count 必须为非负整数")
    if args.pet_id and args.pet_race:
        raise SystemExit("--pet-id 与 --pet-race 只能提供其中一个")
    try:
        batch_pet_ids = [int(x.strip()) for x in str(args.pet_ids or "").split(",") if x.strip()]
    except ValueError:
        raise SystemExit("--pet-ids 必须是逗号分隔的精灵实例 id")
    if batch_pet_ids and (args.pet_id or args.pet_race):
        raise SystemExit("--pet-ids 不能与 --pet-id/--pet-race 同时使用")
    if batch_pet_ids and len(items) != 1:
        raise SystemExit("--pet-ids 批量模式一次只能指定一个 --items 商品")
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)
        dirty = dirty_worktree_files()
        if dirty:
            raise SystemExit(
                "仓库存在未提交改动，禁止在同一命令中混合程序改进与兑换写操作；"
                "请先提交推送或清理工作区后再单独执行兑换。未发送任何写请求。"
            )

    meta_map = load_meta()
    goods_map = load_goods_meta()
    evo_config = load_evo_config(args.evo_config)
    api = api_client
    refresh_mod = preclaim
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    started = time.time()
    now = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {
        "schema": "aoqi-reback-exchange-apply/1",
        "collectedAt": now(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "itemsRequested": items,
    }
    final_status = False
    with client:
        activity_check = check_official_activity_config(
            client, items, meta_map, goods_map, args.activity_js)
        result["activityConfigCheck"] = activity_check
        if not activity_check.get("ok"):
            result["ok"] = False
            result["error"] = activity_check.get("error") or "官方活动配置核对失败"
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({
                "ok": False, "applied": bool(args.apply), "out": out_path,
                "error": result["error"], "activityConfigCheck": activity_check,
            }, ensure_ascii=False))
            return 4
        if batch_pet_ids:
            result["batches"] = []
            all_outcomes: list[dict[str, Any]] = []
            batch_ok = True
            for pid in batch_pet_ids:
                snapshot = client.eval(build_read_js(args.wait_ms))
                plan_b, owned_b, apply_err_b, outcomes_b = execute_plan_on_snapshot(
                    client, snapshot, items, meta_map, evo_config, goods_map,
                    pid, 0, args.qty, args, refresh_mod, out_path,
                    choice_race=args.choice_race or 0,
                    star_trace_count=args.star_trace_count or 0)
                batch_entry = {
                    "petId": pid,
                    "snapshot": snapshot_summary(snapshot),
                    "plan": plan_b, "ownedRefresh": owned_b, "outcomes": outcomes_b,
                }
                if apply_err_b:
                    batch_entry["applyError"] = apply_err_b
                result["batches"].append(batch_entry)
                if args.apply and plan_b.get("canApply"):
                    for o in outcomes_b:
                        o["petId"] = pid
                        all_outcomes.append(o)
                    ok_b = bool(outcomes_b) and len(outcomes_b) == len(plan_b["items"]) and all(o.get("verified") for o in outcomes_b)
                else:
                    ok_b = bool(plan_b.get("canApply")) if not args.apply else False
                if not ok_b:
                    batch_ok = False
                    if apply_err_b:
                        result["applyError"] = apply_err_b
                    break
            result["outcomes"] = all_outcomes
            plan = {"canApply": batch_ok}
            outcomes = all_outcomes
        else:
            snapshot = client.eval(build_read_js(args.wait_ms))
            result["snapshot"] = snapshot_summary(snapshot, include_raw=True)
            plan, owned_refresh, apply_error, outcomes = execute_plan_on_snapshot(
                client, snapshot, items, meta_map, evo_config, goods_map,
                args.pet_id or 0, args.pet_race or 0, args.qty, args, refresh_mod, out_path,
                choice_race=args.choice_race or 0,
                star_trace_count=args.star_trace_count or 0)
            result["plan"] = plan
            if apply_error:
                result["applyError"] = apply_error
            result["ownedRefresh"] = owned_refresh
            result["outcomes"] = outcomes

        # 无论中途是否失败，都回读兑换商店与背包/仓库，并刷新拥有缓存避免“超时但实际成功”误判
        after_snapshot = client.eval(build_read_js(args.wait_ms))
        after_summary = snapshot_summary(after_snapshot)
        raw_after = after_snapshot.get("exchangeRaw") if isinstance(after_snapshot, dict) else None
        after_items: dict[str, Any] = {}
        for i in items:
            try:
                after_items[str(i)] = item_state(raw_after or {}, i)
            except ValueError as exc:
                after_summary["errors"].append(f"items[{i}] 非法：{exc}")
                after_items[str(i)] = {"error": str(exc)}
        after_summary["items"] = after_items
        after_summary["readAt"] = after_snapshot.get("readAt") if isinstance(after_snapshot, dict) else None
        result["after"] = after_summary
        if args.apply:
            try:
                result["ownedRefreshAfter"] = refresh_mod.refresh_owned_from_snapshot(
                    after_snapshot, out_path=args.owned_out, source="aoqi-reback-exchange-apply readback",
                )
            except refresh_mod.RefreshError as e:
                result["ownedRefreshAfter"] = {"ok": False, "error": str(e)}

    if batch_pet_ids:
        final_status = bool(plan.get("canApply") and not result.get("applyError"))
    elif args.apply:
        final_status = bool(
            plan.get("canApply") and not result.get("applyError")
            and len(outcomes) == len(plan["items"]) and all(o.get("verified") for o in outcomes)
        )
    else:
        final_status = bool(plan.get("canApply"))
    for o in outcomes:
        ex = o.get("exchange") or {}
        ev = o.get("evolve") or {}
        o["writeAttempted"] = int(ex.get("writeAttempted") or 0) + int(ev.get("writeAttempted") or 0)
        o["writeOk"] = int(ex.get("writeOk") or 0) + int(ev.get("writeOk") or 0)
        o["ambiguousWrite"] = int(ex.get("ambiguousWrite") or 0) + int(ev.get("ambiguousWrite") or 0)
        o["ambiguousConfirmedWrite"] = int(ex.get("ambiguousConfirmedWrite") or 0) + int(ev.get("ambiguousConfirmedWrite") or 0)
        o["verifiedByReadback"] = bool(o["ambiguousWrite"] > 0 and o["ambiguousConfirmedWrite"] == o["ambiguousWrite"])
        o["ambiguous"] = bool(ex.get("ambiguous") or ev.get("ambiguous"))
    write_attempted = sum(int(o.get("writeAttempted") or 0) for o in outcomes)
    write_ok = sum(int(o.get("writeOk") or 0) for o in outcomes)
    write_ambiguous = sum(int(o.get("ambiguousWrite") or 0) for o in outcomes)
    write_confirmed = sum(int(o.get("ambiguousConfirmedWrite") or 0) for o in outcomes)
    write_counts = WRITE_UTILS.summarize_write_counts(
        write_attempted, write_ok, write_ambiguous, write_confirmed)
    result["writeAttempted"] = write_counts["writeAttempted"]
    result["writeOk"] = write_counts["writeOk"]
    result["ambiguousWrite"] = write_counts["ambiguousWrite"]
    result["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    result["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    result["verifiedByReadback"] = bool(write_ambiguous > 0 and write_confirmed == write_ambiguous)
    result["writeUncertain"] = write_ambiguous > 0
    result["ok"] = final_status
    refresh_fields = attach_refresh_status(result, bool(args.apply), bool(args.strict_refresh))
    for msg in WRITE_UTILS.write_uncertainty_warnings(write_counts):
        if msg not in result["warnings"]:
            result["warnings"].append(msg)
    if write_ambiguous > 0:
        refresh_fields["warnings"] = result["warnings"]
    result["elapsedSec"] = round(time.time() - started, 1)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    summary = {
        "ok": final_status, "applied": bool(args.apply), "out": out_path,
        "items": [
            {"index": r["index"], "name": r.get("name"), "action": r.get("action"),
             "kind": r.get("kind") or r.get("exchangeType"), "qty": r.get("qty", 1),
             "blockedReason": r.get("blockedReason"), "cost": r.get("cost"),
             "costTotal": r.get("costTotal")}
            for r in plan.get("items", [])
        ],
        "currenciesBefore": plan.get("currencies"),
        "currenciesAfter": (result.get("after") or {}).get("currencies"),
        "writeAttempted": write_attempted,
        "writeOk": write_ok,
        "ambiguousWrite": write_ambiguous,
        "ambiguousConfirmedWrite": write_counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": write_counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(result.get("verifiedByReadback")),
        "outcomes": [
            {"index": o["index"], "name": o.get("name"), "verified": o.get("verified"),
             "errors": o.get("errors"),
             "warnings": list((o.get("exchange") or {}).get("warnings") or [])
                         + list((o.get("evolve") or {}).get("warnings") or []),
             "writeAttempted": int(o.get("writeAttempted") or 0),
             "writeOk": int(o.get("writeOk") or 0),
             "ambiguousWrite": int(o.get("ambiguousWrite") or 0),
             "ambiguousConfirmedWrite": int(o.get("ambiguousConfirmedWrite") or 0),
             "verifiedByReadback": bool(o.get("verifiedByReadback")),
             "ambiguous": bool(o.get("ambiguous"))} for o in outcomes
        ],
        "errors": list(plan.get("errors") or []) + ([result.get("applyError")] if result.get("applyError") else []),
        "ownedRefresh": result.get("ownedRefresh"),
    }
    summary.update(refresh_fields)
    print(json.dumps(summary, ensure_ascii=False))
    return result_exit_code(final_status, bool(refresh_fields["cacheStale"]), bool(args.strict_refresh))
