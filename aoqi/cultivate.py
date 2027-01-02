# -*- coding: utf-8 -*-
"""用游戏接口培养单只精灵（支持经验池升级、金币天赋培养、星神槽升级、星轮点亮、源兽神觉、元魂、专精与装备养成）。

默认只读预览：读取精灵当前等级、经验池、目标等级与预计经验消耗；只有用户点名并
显式传入 ``--apply`` 时才调用 ``PetExpPoolService.levelUp`` 写入，并在写入后回读
精灵等级、战力与经验池余额做校验。账号结果只写到仓库外，不提交入库。

用法::

    # 经验池升级只读预览（推荐先跑）
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --headless --chromium /usr/local/bin/chromium

    # 金币天赋培养只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --headless --chromium /usr/local/bin/chromium

    # 星神槽升级只读预览（step=升一级，max=升到该槽上限）
    python3 scripts/aoqi-cultivate.py --pet 184 --op stargod --slot 0 --stargod-mode step \
        --headless --chromium /usr/local/bin/chromium

    # 星轮点亮只读预览（默认第一条仍有未点亮星迹的链）
    python3 scripts/aoqi-cultivate.py --pet 184 --op starwheel \
        --headless --chromium /usr/local/bin/chromium

    # 源兽神觉升星 / 升阶只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op source --source-part star \
        --headless --chromium /usr/local/bin/chromium

    # 元魂升级只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op badge --slot 0 \
        --headless --chromium /usr/local/bin/chromium

    # 专精升级只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op proficient \
        --headless --chromium /usr/local/bin/chromium

    # 装备（源兽）装配只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op equipment --slot 0 --equipment-define-id 1 \
        --headless --chromium /usr/local/bin/chromium

    # 装备（源兽）吸收经验只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op equipment --slot 0 --equipment-action absorb \
        --equipment-materials 1:1,7:1 --headless --chromium /usr/local/bin/chromium

    # 用户点名后执行写入
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --apply \
        --headless --chromium /usr/local/bin/chromium
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --apply \
        --headless --chromium /usr/local/bin/chromium

退出码：0=预览成功或升级已确认，2=前置条件不满足/写入失败，1=参数或连接错误。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import api_client
from . import cultivation_policy as POLICY
from . import write_utils as WRITE_UTILS
from .cultivate_badge import (  # noqa: F401
    _BADGE_DEFINES_CACHE,
    BADGE_ACTIVATE_CMD,
    BADGE_UPGRADE_CMD,
    _badge_define_lookup,
    badge_reject_reason,
    badge_slot_snapshot,
    make_badge_plan,
    parse_badge_cost_strings,
    read_badge_defines,
    resolve_badge_action,
    run_badge_task,
)
from .cultivate_equipment import (  # noqa: F401
    _EQUIPMENT_LEVEL_ROWS_CACHE,
    _EQUIPMENT_PROVIDE_ROWS_CACHE,
    _EQUIPMENT_STATIC_INFO_CACHE,
    EQUIPMENT_ABSORB_CMD,
    EQUIPMENT_BREAK_CMD,
    EQUIPMENT_BREAK_STONE_ID,
    EQUIPMENT_BREAK_STONE_TYPE,
    EQUIPMENT_EQUIP_CMD,
    EQUIPMENT_GOLD_BEAN_ID,
    EQUIPMENT_LEVELUP_CMD,
    EQUIPMENT_REPLACE_COST,
    equipment_material_entries,
    equipment_reject_reason,
    equipment_slot_state,
    make_equipment_plan,
    parse_equipment_materials,
    read_equipment_info,
    read_equipment_inventory,
    read_equipment_level_rows,
    read_equipment_provide_rows,
    read_equipment_static_info,
    run_equipment_task,
)
from .cultivate_proficient import (  # noqa: F401
    _PROFICIENT_CANDIDATES_CACHE,
    _PROFICIENT_CONFIG_CACHE,
    PROFICIENT_COST_KEEP,
    PROFICIENT_FRUIT_ID,
    PROFICIENT_SELECT_CMD,
    PROFICIENT_UP_ODDS,
    PROFICIENT_UPGRADE_CMD,
    make_proficient_plan,
    proficient_pet_snapshot,
    proficient_reject_reason,
    read_proficient_candidates,
    read_proficient_config,
    run_proficient_task,
)
from .cultivate_source import (  # noqa: F401
    SOURCE_STAGE_UPGRADE_CMD,
    SOURCE_STAR_UPGRADE_CMD,
    aggregate_source_cost,
    compute_source_target,
    make_source_plan,
    parse_source_material,
    read_source_cost_materials,
    run_source_task,
    source_reject_reason,
    source_slot_snapshot,
)
from .cultivate_stargod import (  # noqa: F401
    STARGOD_EQUIP_CMD,
    STARGOD_EXP_ITEM_ID,
    STARGOD_EXP_ITEM_NAME,
    STARGOD_MIN_USABLE_QUALITY,
    STARGOD_PACK_INIT_SPACE,
    STARGOD_PACK_UNLOCK_COSTS,
    STARGOD_SLOT_UPGRADE_CMD,
    STARGOD_SLOT_UPGRADE_COST,
    STARGOD_UNLOAD_CMD,
    STARGOD_UNLOCK_ITEM_ID,
    STARGOD_UNLOCK_ITEM_NAME,
    STARGOD_UNLOCK_PACK_CMD,
    _stargod_unique_pack,
    make_stargod_plan,
    make_stargod_unlock_plan,
    make_stargod_wear_plan,
    pet_stargod_slots,
    read_item_qty,
    read_slot_item_type_hint,
    read_stargod_exp_item,
    read_stargod_item_info,
    read_stargod_item_qty,
    read_stargod_slot,
    read_stargod_slots_live,
    run_stargod_task,
    run_stargod_unlock_task,
    run_stargod_wear_task,
    stargod_live_slot,
    stargod_reject_reason,
    stargod_slot_upgrade_cost,
    stargod_unlock_reject_reason,
    stargod_wear_reject_reason,
)
from .cultivate_starwheel import (  # noqa: F401
    _TRACE_DEFINE_CACHE,
    STARWHEEL_BREAKTHROUGH_CMD,
    STARWHEEL_LIGHT_CMD,
    STARWHEEL_TWINKLE_CMD,
    find_starwheel_target,
    make_starwheel_breakthrough_plan,
    make_starwheel_plan,
    make_starwheel_twinkle_plan,
    parse_light_up_cost,
    parse_pet_astrolabe_state,
    parse_starwheel_chains,
    read_trace_define,
    run_starwheel_breakthrough_task,
    run_starwheel_task,
    run_starwheel_twinkle_task,
    starwheel_reject_reason,
    starwheel_twinkle_meta,
)
from .cultivate_support import (  # noqa: F401
    _MATERIAL_NAME_CACHE,
    TALENT_EXT,
    TALENT_INFO_CMD,
    _append_batch_material_requests,
    _batch_read_material_quantities,
    _batch_read_pet_after,
    _batch_read_pet_state,
    _call_batch,
    _call_ok,
    _call_xt_raw,
    _normalize_batch_material_pairs,
    _parse_batch_material_values,
    _plan_balances_from_map,
    _r_int_value,
    _read_material_name,
    _svc_request,
    _xt_request,
    call_xt,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    parse_proficient_cost_strings,
    read_materials,
    read_pet,
    read_plan_materials,
    read_source_inventory,
    record_write_status,
)
from .cultivate_talent import (  # noqa: F401
    TALENT_CULTIVATE_CMD,
    TALENT_DAILY_LIMIT,
    TALENT_GOLD_COST_LIST,
    TALENT_GOLD_LEVEL_BY,
    TALENT_HIGHER_GIFT_GOLD_COST,
    TALENT_STAR_CMD,
    TALENT_STAR_EXCHANGE_DIAMOND,
    TALENT_STAR_MAX_LEVEL,
    TALENT_STAR_RECOMBINE_GOLD,
    make_talent_plan,
    make_talent_star_plan,
    parse_talent_stars_sequence,
    pet_talent_snapshot,
    read_diamond,
    read_gold,
    read_talent_info,
    run_talent_star_task,
    run_talent_task,
    talent_gold_cost,
    talent_reject_reason,
    talent_star_reject_reason,
)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(REPO, "scripts")

DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate.json")
DEFAULT_CDP = "http://127.0.0.1:9333"
UPGRADE_TYPES = POLICY.FLAG_VALUE_CHOICES["--type"]
MAX_LEVEL = 120
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_BLOCKED = 2
EXPERIENCE_FRUIT_CATALOG = os.path.join(HERE, "data", "experience-fruits.json")


def load_api_module():
    return api_client


def find_chromium(explicit: str | None) -> str | None:
    return load_api_module().find_chromium(explicit)


def compute_target_level(current_level: int, upgrade_type: str, max_level: int = MAX_LEVEL) -> int:
    """按 one / ten / max 计算目标等级。"""
    if upgrade_type not in UPGRADE_TYPES:
        raise ValueError(f"不支持的升级类型：{upgrade_type}")
    if upgrade_type == "one":
        return min(current_level + 1, max_level)
    if upgrade_type == "ten":
        return min(current_level + 10, max_level)
    return max_level


def make_plan(pet: dict, upgrade_type: str, exp_pool: int, exp_current: int,
              exp_target: int, max_level: int = MAX_LEVEL) -> dict:
    """把当前状态与经验表整理成只读可核验的升级计划。"""
    current_level = int(pet.get("level") or 0)
    target_level = compute_target_level(current_level, upgrade_type, max_level)
    cost = max(0, int(exp_target) - int(exp_current))
    feasible = current_level < max_level and cost <= int(exp_pool)
    errors = []
    if current_level >= max_level:
        errors.append(f"精灵已满级：{current_level}/{max_level}")
    elif cost > int(exp_pool):
        errors.append(f"经验池不足：需要 {cost}，当前 {int(exp_pool)}")
    return {
        "operation": "levelup",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "upgradeType": upgrade_type,
        "levelBefore": current_level,
        "targetLevel": target_level,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "expPoolBefore": int(exp_pool),
        "expCurrentThreshold": int(exp_current),
        "expTargetThreshold": int(exp_target),
        "expCost": cost,
        "expPoolAfter": int(exp_pool) - cost,
        "feasible": feasible,
        "errors": errors,
    }


def read_exp_pool(client, timeout_ms: int = 20000) -> int:
    """先等待经验池服务回调就绪，再读余额。"""
    _call_ok(client, "PetExpPoolService", "getInfo", callback=True, callback_at=0,
             wait_for="callback", timeout_ms=timeout_ms)
    res = _call_ok(client, "PetExpPoolService", "getMyExp", timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError("经验池余额为空，PetExpPoolService 尚未完成初始化")
    return int(value)


def load_experience_fruit_catalog(path: str = EXPERIENCE_FRUIT_CATALOG) -> list[dict]:
    """读取经验果官方目录（含单颗转换到经验池的 switchExp 值）。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = []
    for raw in data.get("items") or []:
        iid = int(raw.get("id") or 0)
        name = str(raw.get("name") or "").strip()
        switch_exp = int(raw.get("switchExp") or 0)
        if iid <= 0 or not name or switch_exp <= 0:
            raise ValueError(f"经验果目录条目缺少 id/name/switchExp：{raw}")
        items.append({"id": iid, "name": name, "switchExp": switch_exp})
    if not items:
        raise ValueError("经验果目录为空")
    return items


def build_exp_fruit_read_js(items: list[dict]) -> str:
    cfg = {"items": [{"id": int(x["id"]), "name": x["name"]} for x in items]}
    return r"""
(() => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], items: []};
  if (!A || !A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function') {
    out.errors.push('AQLib.ActUtil.getMyMaterilaById 不可用');
    return out;
  }
  for (const it of cfg.items) {
    try {
      const v = A.ActUtil.getMyMaterilaById(4, Number(it.id));
      if (v === null || v === undefined) {
        out.items.push({id: it.id, name: it.name, count: null});
        out.errors.push('读取失败：4:' + it.id + ' ' + it.name);
      } else {
        out.items.push({id: it.id, name: it.name, count: Number(v)});
      }
    } catch (e) {
      out.items.push({id: it.id, name: it.name, count: null});
      out.errors.push('读取异常：4:' + it.id + ' ' + ((e && e.message) || String(e)));
    }
  }
  out.ok = out.errors.length === 0;
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))).strip()


def read_exp_fruits(client, timeout_ms: int = 20000) -> list[dict]:
    """读取全部经验果库存并与目录的 switchExp 合并；读取失败直接报错，禁止当作 0。"""
    catalog = load_experience_fruit_catalog()
    res = client.eval(build_exp_fruit_read_js(catalog))
    if not isinstance(res, dict) or not res.get("ok"):
        errors = (res or {}).get("errors") if isinstance(res, dict) else None
        detail = "；".join(errors or []) if errors else str(res)
        raise RuntimeError(f"经验果库存读取失败：{detail}")
    by_id = {}
    for entry in res.get("items") or []:
        if not isinstance(entry, dict):
            continue
        try:
            iid = int(entry.get("id") or 0)
            count = entry.get("count")
            if iid <= 0 or count is None:
                continue
            by_id[iid] = int(count)
        except (TypeError, ValueError):
            continue
    out = []
    for it in catalog:
        if it["id"] not in by_id:
            raise RuntimeError(f"经验果库存缺少条目：4:{it['id']} {it['name']}")
        out.append({**it, "count": by_id[it["id"]]})
    return out


def make_exp_convert_plan(exp_pool: int, exp_items: list[dict], target_gain: int) -> dict:
    """生成经验果转换计划：按单颗经验值从大到小贪心凑够目标经验（只取整颗）。"""
    target_gain = int(target_gain or 0)
    errors = []
    if target_gain <= 0:
        errors.append(f"目标转换经验必须为正数：{target_gain}")
        return {"operation": "exp-convert", "feasible": False, "targetGain": target_gain,
                "totalGain": 0, "expPoolBefore": int(exp_pool), "expPoolAfter": int(exp_pool),
                "selected": [], "payload": "", "errors": errors}
    remaining = target_gain
    selected = []
    for it in sorted(exp_items, key=lambda x: (-int(x["switchExp"]), int(x["id"]))):
        if remaining <= 0:
            break
        stock = int(it.get("count") or 0)
        per = int(it.get("switchExp") or 0)
        if stock <= 0 or per <= 0:
            continue
        take = min(stock, (remaining + per - 1) // per)
        if take <= 0:
            continue
        gain = take * per
        selected.append({
            "id": int(it["id"]),
            "name": it["name"],
            "countBefore": stock,
            "take": take,
            "countAfter": stock - take,
            "switchExp": per,
            "gain": gain,
        })
        remaining -= gain
    total_gain = sum(x["gain"] for x in selected)
    if remaining > 0:
        errors.append(f"经验果不足：还差 {remaining} 经验（可用合计 {total_gain}）")
    payload = "#".join(f"{x['id']}:{x['take']}" for x in selected if x["take"] > 0)
    feasible = remaining <= 0 and bool(selected)
    return {
        "operation": "exp-convert",
        "targetGain": target_gain,
        "totalGain": total_gain,
        "expPoolBefore": int(exp_pool),
        "expPoolAfter": int(exp_pool) + total_gain,
        "selected": selected,
        "payload": payload,
        "feasible": feasible,
        "errors": errors if not feasible else [],
    }


def run_exp_convert_task(client, target_gain: int | None, apply: bool,
                         settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    """预览或执行经验果转经验池；仅显式 apply 才调用 PetExpPoolService.switchExp。"""
    out = init_write_fields({"ok": False, "applied": False, "op": "exp-convert", "plan": None,
                             "after": None, "delta": None, "errors": []})
    try:
        exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
        items_before = read_exp_fruits(client, timeout_ms=timeout_ms)
        available = sum(int(x["count"]) * int(x["switchExp"]) for x in items_before)
        target = int(target_gain) if target_gain is not None else available
        plan = make_exp_convert_plan(exp_before, items_before, target)
    except Exception as exc:
        out["errors"].append(f"{type(exc).__name__}: {exc}")
        return out
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    resp = call_service_write(client, "PetExpPoolService", "switchExp", plan["payload"],
                              callback=True, callback_at=1, wait_for="callback", timeout_ms=timeout_ms)
    status = record_write_status(out, resp, require_r=False)
    if status["definiteFail"]:
        out["errors"].append(f"经验果转换被服务端拒绝（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    try:
        exp_after = read_exp_pool(client, timeout_ms=timeout_ms)
        items_after = read_exp_fruits(client, timeout_ms=timeout_ms)
    except Exception as exc:
        out["errors"].append(f"{type(exc).__name__}: {exc}")
        return finish_after_write(out, status, verified=False)
    after_by_id = {int(x["id"]): int(x["count"]) for x in items_after}
    expected_after = {int(x["id"]): int(x["countBefore"]) - int(x["take"]) for x in plan["selected"]}
    for x in plan["selected"]:
        got = after_by_id.get(int(x["id"]))
        want = expected_after[int(x["id"])]
        if got != want:
            out["errors"].append(
                f"经验果回读不一致：{x['name']}(4:{x['id']}) 期望 {want}，实际 {got}")
    exp_delta = int(exp_after) - int(exp_before)
    if exp_delta != int(plan["totalGain"]):
        out["errors"].append(
            f"经验池回读不一致：期望增加 {plan['totalGain']}，实际增加 {exp_delta}")
    out["after"] = {"expPool": int(exp_after), "fruits": items_after}
    out["delta"] = {
        "expPool": exp_delta,
        "fruits": {str(x["id"]): after_by_id.get(int(x["id"]), 0) - int(x["countBefore"])
                   for x in plan["selected"]},
    }
    return finish_after_write(out, status)


_LEVEL_EXP_CACHE: dict[tuple[int, int], int] = {}


def clear_static_caches() -> None:
    """清空进程内静态配置/名称缓存，供测试隔离与长驻进程主动刷新。"""
    _LEVEL_EXP_CACHE.clear()
    _TRACE_DEFINE_CACHE.clear()
    _BADGE_DEFINES_CACHE.clear()
    _PROFICIENT_CONFIG_CACHE.clear()
    _PROFICIENT_CANDIDATES_CACHE.clear()
    _EQUIPMENT_LEVEL_ROWS_CACHE.clear()
    _EQUIPMENT_PROVIDE_ROWS_CACHE.clear()
    _EQUIPMENT_STATIC_INFO_CACHE.clear()
    _MATERIAL_NAME_CACHE.clear()


def read_level_exp(client, race_id: int, level: int, timeout_ms: int = 20000) -> int:
    key = (int(race_id), int(level))
    if key in _LEVEL_EXP_CACHE:
        return _LEVEL_EXP_CACHE[key]
    res = _call_ok(client, "PetDataService", "getPetExpByRaceIdAndLevel", race_id, level,
                   timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取 {race_id} 在 {level} 级的经验表")
    out = int(value)
    _LEVEL_EXP_CACHE[key] = out
    return out


def _extract_server_write_resp(res: dict) -> dict | None:
    candidates = []
    for key in ("callbackArgs", "events"):
        items = res.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    candidates.append(item)
                elif isinstance(item, list):
                    candidates.extend(x for x in item if isinstance(x, dict))
    value = res.get("value")
    if isinstance(value, dict):
        candidates.append(value)
    for cand in candidates:
        if "r" in cand or "$" in cand:
            return cand
    return None


def call_service_write(client, service: str, method: str, *args,
                       timeout_ms: int = 20000, **kwargs) -> dict:
    """发送服务写请求并归一化为写响应分类器可识别的对象，不因超时/异常提前抛出。"""
    try:
        res = client.call(service, method, *args, timeout_ms=timeout_ms, **kwargs)
    except Exception as exc:
        return {"__error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(res, dict):
        return {"__error": "empty response"}
    if not res.get("ok"):
        detail = str(res.get("error") or "")
        if res.get("timedOut") or "timeout" in detail.lower() or "超时" in detail:
            return {"__timeout": True}
        return {"__error": detail or "service call failed"}
    extracted = _extract_server_write_resp(res)
    return extracted if extracted is not None else {}


def merge_write_fields(out: dict, child: dict | None) -> None:
    if not isinstance(child, dict):
        return
    for key in ("writeAttempted", "writeOk", "ambiguousWrite", "ambiguousConfirmedWrite",
                "ambiguousPendingWrite"):
        out[key] = int(out.get(key) or 0) + int(child.get(key) or 0)
    if child.get("verifiedByReadback"):
        out["verifiedByReadback"] = True
    warnings = out.setdefault("warnings", [])
    for msg in child.get("warnings") or []:
        if msg not in warnings:
            warnings.append(msg)


def _batch_read_pet_exp_pool(client, pet_id: int, timeout_ms: int = 20000) -> dict | None:
    """单次页面调用读取精灵与经验池（含 getInfo 回调就绪等待）。"""
    requests = [
        _svc_request("PetDataService", "getMyPetByPetId", int(pet_id), timeout_ms=timeout_ms),
        {"action": "call", "service": "PetExpPoolService", "method": "getInfo", "args": [],
         "waitFor": "callback", "timeoutMs": int(timeout_ms), "callback": True, "callbackAt": 0},
        _svc_request("PetExpPoolService", "getMyExp", timeout_ms=timeout_ms),
    ]
    values = _call_batch(client, requests)
    if values is None:
        return None
    pet = values[0].get("value")
    if pet is not None and not isinstance(pet, dict):
        return None
    raw_exp = values[2].get("value")
    if raw_exp is None:
        return None
    try:
        exp_pool = int(raw_exp)
    except (TypeError, ValueError):
        return None
    return {"pet": pet, "expPool": exp_pool}


def read_material(client, mtype: int, mid: int, timeout_ms: int = 20000,
                  inventory: list[dict] | None = None) -> tuple[int, str]:
    balances, names = read_materials(client, [(mtype, mid)], timeout_ms=timeout_ms, inventory=inventory)
    key = f"{int(mtype)}:{int(mid)}"
    return int(balances.get(key) or 0), str(names.get(key) or "")


def run_task(client, pet_id: int, upgrade_type: str, apply: bool,
             settle_seconds: float = 1.0, timeout_ms: int = 20000,
             auto_convert_exp: bool = False) -> dict:
    """执行一次预览或写入；auto_convert_exp=True 时经验池不足先转换经验果。"""
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pre = _batch_read_pet_exp_pool(client, pet_id, timeout_ms=timeout_ms)
    if pre is not None:
        pet_before = pre["pet"]
        exp_before = int(pre["expPool"])
    else:
        pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_before is None:
            out["errors"].append(f"背包中找不到精灵 id={pet_id}")
            return out
        exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    race_id = int(pet_before.get("raceId") or 0)
    level_before = int(pet_before.get("level") or 0)
    target_level = compute_target_level(level_before, upgrade_type)
    exp_current = read_level_exp(client, race_id, level_before, timeout_ms=timeout_ms)
    exp_target = read_level_exp(client, race_id, target_level, timeout_ms=timeout_ms)
    plan = make_plan(pet_before, upgrade_type, exp_before, exp_current, exp_target)
    out["plan"] = plan
    if (not plan["feasible"] and auto_convert_exp
            and any("经验池不足" in e for e in plan.get("errors") or [])):
        shortage = max(0, int(plan.get("expCost") or 0) - int(exp_before))
        if shortage > 0:
            conv = run_exp_convert_task(client, shortage, apply=apply,
                                        settle_seconds=settle_seconds, timeout_ms=timeout_ms)
            out["expConvert"] = conv
            merge_write_fields(out, conv)
            if not conv.get("ok"):
                out["errors"].extend(conv.get("errors") or ["经验果转换失败"])
                return out
            if apply:
                exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
                plan = make_plan(pet_before, upgrade_type, exp_before, exp_current, exp_target)
                out["plan"] = plan
            else:
                gain = int(conv["plan"].get("totalGain") or 0)
                plan = make_plan(pet_before, upgrade_type, exp_before + gain, exp_current, exp_target)
                plan["expPoolBefore"] = exp_before
                plan["expConversionGain"] = gain
                plan["expPoolAfter"] = exp_before + gain - int(plan.get("expCost") or 0)
                out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    resp = call_service_write(client, "PetExpPoolService", "levelUp", pet_id, upgrade_type,
                              callback=True, callback_at=2, wait_for="callback", timeout_ms=timeout_ms)
    status = record_write_status(out, resp, require_r=False)
    if status["definiteFail"]:
        out["errors"].append(f"升级被服务端拒绝（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    post = _batch_read_pet_exp_pool(client, pet_id, timeout_ms=timeout_ms)
    if post is not None:
        pet_after = post["pet"]
        exp_after = int(post["expPool"])
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        exp_after = read_exp_pool(client, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    out["after"] = {
        "level": int(pet_after.get("level") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "expPool": int(exp_after),
    }
    out["delta"] = {
        "level": out["after"]["level"] - level_before,
        "battlePower": out["after"]["battlePower"] - int(pet_before.get("battlePower") or 0),
        "expPool": out["after"]["expPool"] - exp_before,
    }
    if out["after"]["level"] != target_level:
        out["errors"].append(
            f"升级回读不一致：期望 {target_level} 级，实际 {out['after']['level']} 级")
    if out["delta"]["expPool"] >= 0:
        out["errors"].append(f"经验池未按预期扣减：delta={out['delta']['expPool']}")
    return finish_after_write(out, status)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="用游戏接口培养单只精灵（默认只读预览，显式 --apply 才写入）")
    p.add_argument("--pet", type=int, default=None, help="精灵 id（背包内 pet.id；--op exp-convert 时不需要）")
    p.add_argument("--op", choices=("levelup", "talent", "stargod", "starwheel", "source", "badge", "proficient", "equipment", "exp-convert"), default="levelup",
                   help="培养操作：levelup=经验池升级，exp-convert=经验果转换到经验池，talent=金币天赋培养/双星星能分配/重组，stargod=星神槽升级/穿戴/卸下，starwheel=星轮点亮/闪耀/突破，source=源兽神觉升级，badge=元魂升级/觉醒，proficient=专精选择/升级，equipment=装备（源兽）装配/升星")
    p.add_argument("--talent-action", choices=("cultivate", "star-exchange", "star-recombine"), default="cultivate",
                   help="天赋操作：cultivate=金币天赋培养（默认），star-exchange=星能分配，star-recombine=星能重组")
    p.add_argument("--talent-from-property", type=int, default=None,
                   help="星能分配来源属性编号（0-11）")
    p.add_argument("--talent-to-property", type=int, default=None,
                   help="星能分配目标属性编号（0-11）")
    p.add_argument("--slot", type=int, default=None, help="槽位编号：星神槽 0-7（--op stargod 时必填）；元魂槽默认 0")
    p.add_argument("--chain", type=int, default=None,
                   help="星轮链编号（--op starwheel 点亮时可选；默认第一条仍有未点亮星迹的链）")
    p.add_argument("--starwheel-action", choices=POLICY.FLAG_VALUE_CHOICES["--starwheel-action"], default="light",
                   help="星轮操作：light=点亮星迹（默认），twinkle=设置星迹闪耀，breakthrough=星轮突破")
    p.add_argument("--starwheel-twinkle-chains", default=None,
                   help="星轮闪耀链编号列表，逗号分隔（--starwheel-action twinkle 时必填）")
    p.add_argument("--source-part", choices=POLICY.FLAG_VALUE_CHOICES["--source-part"], default="star",
                   help="源兽操作：star=升星，stage=升阶")
    p.add_argument("--source-mode", choices=POLICY.FLAG_VALUE_CHOICES["--source-mode"], default="step",
                   help="源兽升级模式：step=升一级/一阶，max=升到上限")
    p.add_argument("--badge-action", choices=POLICY.FLAG_VALUE_CHOICES["--badge-action"], default="upgrade",
                   help="元魂操作：upgrade=升一级，activate=觉醒")
    p.add_argument("--proficient-action", choices=POLICY.FLAG_VALUE_CHOICES["--proficient-action"], default="upgrade",
                   help="专精操作：select=选择专精（需 --proficient-id），upgrade=激活/升级当前专精")
    p.add_argument("--proficient-id", type=int, default=None,
                   help="专精编号（--proficient-action select 时必填）")
    p.add_argument("--proficient-mode", choices=POLICY.FLAG_VALUE_CHOICES["--proficient-mode"], default="normal",
                   help="专精升级模式：normal=普通消耗组，steady=稳定消耗组")
    p.add_argument("--proficient-keep-level", action="store_true",
                   help="切换专精时保留当前等级（消耗 Cost_Keep 对应的潜能果）")
    p.add_argument("--equipment-action", choices=POLICY.FLAG_VALUE_CHOICES["--equipment-action"], default="equip",
                   help="装备操作：equip=装配/替换源兽，absorb=吸收源兽经验，levelup=满经验后升星，breakthrough=突破源兽")
    p.add_argument("--equipment-define-id", type=int, default=None,
                   help="要装配的源兽定义编号（--equipment-action equip 时必填）")
    p.add_argument("--equipment-level", type=int, default=None,
                   help="要装配的源兽星级（省略时选仓库中该源兽可用的最高星级）")
    p.add_argument("--equipment-materials", default=None,
                   help="吸收经验时选择的仓库源兽列表，逗号分隔，格式 defineId:level,...")
    p.add_argument("--stargod-action", choices=POLICY.FLAG_VALUE_CHOICES["--stargod-action"], default="upgrade",
                   help="星神操作：upgrade=星神槽升级（默认），equip=穿戴/替换星神，unload=卸下星神，unlock-space=解锁专用背包空间")
    p.add_argument("--stargod-unlock-count", type=int, default=None,
                   help="解锁星神专用背包空间格数（--stargod-action unlock-space 时必填）")
    p.add_argument("--stargod-define-id", type=int, default=None,
                   help="星神穿戴/替换时指定的星神 defineId")
    p.add_argument("--stargod-mode", choices=POLICY.FLAG_VALUE_CHOICES["--stargod-mode"], default="step",
                   help="星神槽升级模式：step=升一级，max=升到该槽上限")
    p.add_argument("--type", dest="upgrade_type", choices=UPGRADE_TYPES, default="one",
                   help="升级类型：one=升一级，ten=升十级，max=升到满级")
    p.add_argument("--exp-need", type=int, default=None,
                   help="--op exp-convert 要转换出的经验量（省略时转换全部可用经验果）")
    p.add_argument("--auto-convert-exp", action="store_true",
                   help="--op levelup 经验池不足时先自动用经验果转换补足（默认不转换）")
    p.add_argument("--apply", action="store_true", help="真正调用写接口；不传则只读预览")
    p.add_argument("--cdp", default=None, help=f"已登录页面的 CDP 地址（默认环境变量 AOQI_CDP 或 {DEFAULT_CDP}）")
    p.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    p.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    p.add_argument("--timeout-ms", type=int, default=20000, help="单次接口等待超时（毫秒）")
    p.add_argument("--settle", type=float, default=1.0, help="写入后回读前的等待秒数")
    p.add_argument("--out", default=DEFAULT_OUT, help="结果输出路径（仓库外，默认 ../aoqi-cultivate.json）")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.op != "exp-convert" and args.pet is None:
        parser.error("--pet 必填（仅 --op exp-convert 可省略）")
    if args.op == "stargod" and args.slot is None and args.stargod_action != "unlock-space":
        parser.error("--op stargod 需要 --slot <0-7>")
    api = load_api_module()
    cdp = args.cdp or os.environ.get("AOQI_CDP") or DEFAULT_CDP
    chromium = find_chromium(args.chromium) if args.headless else args.chromium
    try:
        client = api.AQLibClient(cdp=cdp, headless=args.headless, chromium=chromium,
                                 timeout_ms=args.timeout_ms)
        with client:
            if args.op == "exp-convert":
                result = run_exp_convert_task(client, args.exp_need, args.apply,
                                              settle_seconds=args.settle,
                                              timeout_ms=args.timeout_ms)
            elif args.op == "talent":
                if args.talent_action in ("star-exchange", "star-recombine"):
                    result = run_talent_star_task(client, args.pet, args.talent_action,
                                                  args.talent_from_property, args.talent_to_property,
                                                  args.apply, settle_seconds=args.settle,
                                                  timeout_ms=args.timeout_ms)
                else:
                    result = run_talent_task(client, args.pet, args.apply,
                                             settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "stargod":
                if args.stargod_action == "unlock-space":
                    result = run_stargod_unlock_task(client, args.pet, args.stargod_unlock_count,
                                                     args.apply, settle_seconds=args.settle,
                                                     timeout_ms=args.timeout_ms)
                elif args.stargod_action in ("equip", "unload"):
                    result = run_stargod_wear_task(client, args.pet, args.slot, args.stargod_action,
                                                   args.stargod_define_id, args.apply,
                                                   settle_seconds=args.settle, timeout_ms=args.timeout_ms)
                else:
                    result = run_stargod_task(client, args.pet, args.slot, args.stargod_mode, args.apply,
                                              settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "starwheel":
                if args.starwheel_action == "twinkle":
                    result = run_starwheel_twinkle_task(client, args.pet, args.starwheel_twinkle_chains,
                                                        args.apply, settle_seconds=args.settle,
                                                        timeout_ms=args.timeout_ms)
                elif args.starwheel_action == "breakthrough":
                    result = run_starwheel_breakthrough_task(client, args.pet, args.apply,
                                                             settle_seconds=args.settle,
                                                             timeout_ms=args.timeout_ms)
                else:
                    result = run_starwheel_task(client, args.pet, args.chain, args.apply,
                                                settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "source":
                result = run_source_task(client, args.pet, args.source_part, args.source_mode, args.apply,
                                         settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "badge":
                badge_slot = 0 if args.slot is None else args.slot
                result = run_badge_task(client, args.pet, badge_slot, args.badge_action, args.apply,
                                        settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "proficient":
                result = run_proficient_task(client, args.pet, args.proficient_action, args.proficient_mode,
                                             args.proficient_id, args.proficient_keep_level, args.apply,
                                             settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "equipment":
                equipment_slot = 0 if args.slot is None else args.slot
                result = run_equipment_task(client, args.pet, equipment_slot, args.equipment_action,
                                            args.equipment_define_id, args.equipment_level, args.apply,
                                            settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                                            equipment_materials=args.equipment_materials)
            else:
                result = run_task(client, args.pet, args.upgrade_type, args.apply,
                                  settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                                  auto_convert_exp=args.auto_convert_exp)
    except Exception as exc:
        result = init_write_fields({"ok": False, "applied": False, "petId": args.pet, "plan": None,
                                    "after": None, "delta": None,
                                    "errors": [f"{type(exc).__name__}: {exc}"]})

    WRITE_UTILS.finalize_write_result(result, action="请先只读复核培养结果")
    write_failed = False
    try:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    except OSError as exc:
        print(f"写结果失败：{exc}", file=sys.stderr)
        write_failed = True
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if write_failed:
        return EXIT_ERROR
    if result.get("ok"):
        return EXIT_OK
    return EXIT_BLOCKED if result.get("plan") is not None or result.get("applied") else EXIT_ERROR
