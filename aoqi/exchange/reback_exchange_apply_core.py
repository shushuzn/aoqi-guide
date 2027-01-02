# -*- coding: utf-8 -*-
"""回归兑换商店解析/JS 构造/快照读取辅助核心。

从 reback_exchange_apply.py 拆出；主模块继续导出这里的函数与常量兼容调用方。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from aoqi.activity import activity_config as ACTIVITY_CONFIG
from aoqi.core import write_utils as WRITE_UTILS
from aoqi.pet import pet_acquire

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
