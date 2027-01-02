"""精灵等级/经验池升级与经验果转换核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享请求与写响应收口依赖 `aoqi.cultivation.cultivate_support`。
"""
from __future__ import annotations

import json
import os
import time

from aoqi.cultivation import cultivation_policy as POLICY

from .cultivate_support import (
    _call_batch,
    _call_ok,
    _svc_request,
    call_service_write,
    finish_after_write,
    init_write_fields,
    read_materials,
    record_write_status,
)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UPGRADE_TYPES = POLICY.FLAG_VALUE_CHOICES["--type"]
HERE = os.path.join(REPO, "scripts")

MAX_LEVEL = 120
EXPERIENCE_FRUIT_CATALOG = os.path.join(HERE, "data", "experience-fruits.json")
_LEVEL_EXP_CACHE: dict[tuple[int, int], int] = {}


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
