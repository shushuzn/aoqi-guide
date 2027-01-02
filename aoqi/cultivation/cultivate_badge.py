"""元魂（徽记）升级与觉醒核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享读写/材料预取依赖 `aoqi.cultivation.cultivate_support`。
"""
from __future__ import annotations

import json
import time

from aoqi.core import write_utils as WRITE_UTILS

from .cultivate_support import (
    _batch_read_pet_after,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    read_materials,
    read_pet,
    read_plan_materials,
    record_write_status,
)

BADGE_UPGRADE_CMD = "2_40_1"
BADGE_ACTIVATE_CMD = "2_40_2"
_BADGE_DEFINES_CACHE: dict[tuple[tuple[int, ...], tuple[int, ...]], dict] = {}


def badge_slot_snapshot(pet: dict, slot_index: int) -> tuple[dict | None, str]:
    pb = pet.get("petBadge")
    if not isinstance(pb, dict):
        pb = (((pet.get("petBuild") or {}).get("pro_badge") or {}).get("badge") or {})
    slots = pb.get("slots") or []
    try:
        idx = int(slot_index)
    except (TypeError, ValueError):
        return None, f"元魂槽编号异常：{slot_index}"
    if idx < 0 or idx >= len(slots):
        return None, f"元魂槽 {idx} 不存在（共 {len(slots)} 个槽位）"
    slot = slots[idx] or {}
    info = {
        "index": idx,
        "slotLength": len(slots),
        "jobId": int(slot.get("jobId") or 0),
        "jobLevel": int(slot.get("jobLevel") or 0),
        "exclusiveId": int(slot.get("exclusiveId") or 0),
        "isActivateExclusive": bool(slot.get("isActivateExclusive")),
    }
    return info, ""


def read_badge_defines(client, job_ids: list[int], exclusive_ids: list[int]) -> dict:
    """通过 PetBadgeService 读取元魂职业 / 觉醒配置并压平成普通 JSON。"""
    jids = sorted({int(x) for x in job_ids if int(x or 0) > 0})
    eids = sorted({int(x) for x in exclusive_ids if int(x or 0) > 0})
    cache_key = (tuple(jids), tuple(eids))
    if cache_key in _BADGE_DEFINES_CACHE:
        return _BADGE_DEFINES_CACHE[cache_key]
    js = f"""() => {{
      const svc = AQLib.ServiceContainer.getService('PetBadgeService');
      const jobIds = {json.dumps(jids)};
      const exIds = {json.dumps(eids)};
      const jobs = {{}}, exclusives = {{}};
      for (const id of jobIds) {{
        try {{
          const d = svc.getBadgeJobDefine(Number(id));
          if (!d) {{ jobs[String(id)] = null; continue; }}
          const levels = [];
          const maxLevel = Number(d.maxLevel || 0);
          for (let lv = 1; lv <= maxLevel; lv++) {{
            try {{
              const ld = d.getLevel(lv);
              levels.push({{
                level: Number(ld.level || lv),
                battlePower: Number(ld.battlePower || 0),
                materialStrToUpgrade: String(ld.materialStrToUpgrade || ''),
                effectDesc: String(ld.effectDesc || '')
              }});
            }} catch (e) {{
              levels.push({{level: lv, error: String(e)}});
            }}
          }}
          jobs[String(id)] = {{
            jobId: Number(id), name: String(d.name || ''), maxLevel: maxLevel, levels: levels
          }};
        }} catch (e) {{
          jobs[String(id)] = {{error: String(e)}};
        }}
      }}
      for (const id of exIds) {{
        try {{
          const e = svc.getBadgeExclusiveDefine(Number(id));
          if (!e) {{ exclusives[String(id)] = null; continue; }}
          let mat = '';
          try {{ mat = String(e.materialStrToActivate || ''); }} catch (err) {{}}
          if (!mat) {{
            try {{
              const arr = e.materialArrToActivate;
              if (Array.isArray(arr)) mat = arr.filter(x => x !== undefined && x !== null && String(x) !== '').join('#');
            }} catch (err) {{}}
          }}
          exclusives[String(id)] = {{
            exclusiveId: Number(id), name: String(e.name || ''),
            battlePower: Number(e.battlePower || 0),
            effectDesc: String(e.effectDesc || ''),
            materialStrToActivate: mat
          }};
        }} catch (e) {{
          exclusives[String(id)] = {{error: String(e)}};
        }}
      }}
      return {{jobs: jobs, exclusives: exclusives}};
    }}"""
    res = client.eval(js)
    if not isinstance(res, dict):
        raise RuntimeError(f"读取元魂配置失败：{res}")
    out = {"jobs": res.get("jobs") or {}, "exclusives": res.get("exclusives") or {}}
    _BADGE_DEFINES_CACHE[cache_key] = out
    return out


def parse_badge_cost_strings(raw_materials) -> list[tuple[int, int, int]]:
    if isinstance(raw_materials, str):
        raw_list = raw_materials.split("#")
    elif isinstance(raw_materials, list):
        raw_list = []
        for item in raw_materials:
            raw_list.extend(str(item).split("#"))
    else:
        raw_list = []
    out = []
    for raw in raw_list:
        s = str(raw).strip()
        if not s:
            continue
        parts = s.split(":")
        if len(parts) != 3:
            raise ValueError(f"元魂养成消耗格式异常：{s}")
        out.append((int(parts[0]), int(parts[1]), int(parts[2])))
    return out


def _badge_define_lookup(table: dict, define_id: int):
    if not isinstance(table, dict):
        return None
    if str(define_id) in table:
        return table.get(str(define_id))
    return table.get(define_id)


def resolve_badge_action(slot: dict | None, action: str, defines: dict) -> tuple[dict, str]:
    if slot is None:
        return {}, "缺少元魂槽状态"
    if action not in ("upgrade", "activate"):
        return {}, f"不支持的元魂操作：{action}"
    jobs = (defines or {}).get("jobs") or {}
    excls = (defines or {}).get("exclusives") or {}
    job_id = int(slot.get("jobId") or 0)
    job = _badge_define_lookup(jobs, job_id) if job_id > 0 else None
    job_name = str((job or {}).get("name") or "") if isinstance(job, dict) and not (job or {}).get("error") else ""
    max_level = int((job or {}).get("maxLevel") or slot.get("jobLevel") or 0) if isinstance(job, dict) else int(slot.get("jobLevel") or 0)
    level_before = int(slot.get("jobLevel") or 0)
    excl_id = int(slot.get("exclusiveId") or 0)
    excl = _badge_define_lookup(excls, excl_id) if excl_id > 0 else None
    excl_before = bool(slot.get("isActivateExclusive"))
    meta = {
        "jobId": job_id,
        "jobName": job_name,
        "exclusiveId": excl_id,
        "exclusiveName": "",
        "exclusiveBattlePower": 0,
        "levelBefore": level_before,
        "maxLevel": max_level,
        "targetLevel": level_before,
        "jobPowerBefore": 0,
        "nextLevelBattlePower": 0,
        "nextEffectDesc": "",
        "exclusiveActivatedBefore": excl_before,
        "targetExclusiveActivated": excl_before,
        "costStrings": [],
    }
    if action == "upgrade":
        if job_id <= 0:
            return meta, "该槽位没有元魂"
        if not isinstance(job, dict) or job.get("error"):
            return meta, f"缺少元魂 {job_id} 的配置"
        if level_before >= max_level:
            return meta, f"元魂已满级：{level_before}/{max_level}"
        target = level_before + 1
        levels = job.get("levels") or []
        cur_define = next((lv for lv in levels if int(lv.get("level") or 0) == level_before), None)
        next_define = next((lv for lv in levels if int(lv.get("level") or 0) == target), None)
        if next_define is None:
            return meta, f"缺少元魂 {job_id} 等级 {target} 的配置"
        meta["targetLevel"] = target
        meta["jobPowerBefore"] = int((cur_define or {}).get("battlePower") or 0)
        meta["nextLevelBattlePower"] = int(next_define.get("battlePower") or 0)
        meta["nextEffectDesc"] = str(next_define.get("effectDesc") or "")
        meta["costStrings"] = [s for s in str(next_define.get("materialStrToUpgrade") or "").split("#") if s]
        if excl_id > 0 and isinstance(excl, dict) and not excl.get("error"):
            meta["exclusiveName"] = str(excl.get("name") or "")
            meta["exclusiveBattlePower"] = int(excl.get("battlePower") or 0)
        return meta, ""
    if excl_id <= 0:
        return meta, "该元魂槽没有可觉醒效果"
    if excl_before:
        return meta, "元魂已觉醒"
    if not isinstance(excl, dict) or excl.get("error"):
        return meta, f"缺少元魂觉醒 {excl_id} 的配置"
    meta["exclusiveName"] = str(excl.get("name") or "")
    meta["exclusiveBattlePower"] = int(excl.get("battlePower") or 0)
    meta["targetExclusiveActivated"] = True
    meta["costStrings"] = [s for s in str(excl.get("materialStrToActivate") or "").split("#") if s]
    return meta, ""


def make_badge_plan(pet: dict, slot_index: int, action: str, defines: dict,
                    material_balances: dict, material_names: dict | None = None) -> dict:
    errors = []
    slot, slot_error = badge_slot_snapshot(pet, slot_index)
    if slot_error:
        errors.append(slot_error)
    meta, action_error = resolve_badge_action(slot, action, defines)
    if action_error:
        errors.append(action_error)
    materials = []
    if slot is not None and not action_error:
        try:
            cost_items = parse_badge_cost_strings(meta.get("costStrings") or [])
        except ValueError as exc:
            cost_items = []
            errors.append(str(exc))
        agg = {}
        order = []
        for mtype, mid, need in cost_items:
            key = f"{mtype}:{mid}"
            if key not in agg:
                agg[key] = {"key": key, "type": mtype, "id": mid, "need": 0}
                order.append(key)
            agg[key]["need"] += need
        for key in order:
            spec = agg[key]
            balance = int((material_balances or {}).get(key) or 0)
            need = int(spec["need"])
            name = str((material_names or {}).get(key) or "")
            sufficient = balance >= need
            materials.append({
                "key": key,
                "type": int(spec["type"]),
                "id": int(spec["id"]),
                "name": name,
                "need": need,
                "balanceBefore": balance,
                "balanceAfter": balance - need,
                "sufficient": sufficient,
            })
            if not sufficient:
                errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    return {
        "operation": "badge",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "slot": int(slot_index) if str(slot_index).lstrip("-").isdigit() else slot_index,
        "slotLength": int((slot or {}).get("slotLength") or 0),
        "action": action,
        "jobId": int(meta.get("jobId") or 0),
        "jobName": str(meta.get("jobName") or ""),
        "exclusiveId": int(meta.get("exclusiveId") or 0),
        "exclusiveName": str(meta.get("exclusiveName") or ""),
        "exclusiveBattlePower": int(meta.get("exclusiveBattlePower") or 0),
        "levelBefore": int(meta.get("levelBefore") or 0),
        "maxLevel": int(meta.get("maxLevel") or 0),
        "targetLevel": int(meta.get("targetLevel") or 0),
        "jobPowerBefore": int(meta.get("jobPowerBefore") or 0),
        "nextLevelBattlePower": int(meta.get("nextLevelBattlePower") or 0),
        "nextEffectDesc": str(meta.get("nextEffectDesc") or ""),
        "exclusiveActivatedBefore": bool(meta.get("exclusiveActivatedBefore")),
        "targetExclusiveActivated": bool(meta.get("targetExclusiveActivated")),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def badge_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"元魂养成被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"元魂养成被服务端拒绝（r={r}）"
    return ""


def run_badge_task(client, pet_id: int, slot_index: int, action: str, apply: bool,
                   settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slot, slot_error = badge_slot_snapshot(pet_before, slot_index)
    if slot_error:
        out["plan"] = make_badge_plan(pet_before, slot_index, action, {}, {})
        out["errors"].extend(out["plan"].get("errors") or [slot_error])
        return out
    defines = read_badge_defines(
        client,
        [int(slot.get("jobId") or 0)],
        [int(slot.get("exclusiveId") or 0)],
    )
    meta, action_error = resolve_badge_action(slot, action, defines)
    if action_error:
        out["plan"] = make_badge_plan(pet_before, slot_index, action, defines, {})
        out["errors"].extend(out["plan"].get("errors") or [action_error])
        return out
    cost_items = parse_badge_cost_strings(meta.get("costStrings") or [])
    cost_specs = [(mtype, mid) for mtype, mid, _need in cost_items]
    balances, names = read_materials(client, cost_specs, timeout_ms=timeout_ms)
    plan = make_badge_plan(pet_before, slot_index, action, defines, balances, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    cmd = BADGE_UPGRADE_CMD if action == "upgrade" else BADGE_ACTIVATE_CMD
    payload = {"x": int(slot_index), "y": 0 if action == "upgrade" else 1, "pi": int(pet_id)}
    params = call_xt_write(client, None, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(badge_reject_reason(params) or f"元魂养成失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("元魂养成后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("元魂养成后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    slot_after, after_slot_error = badge_slot_snapshot(pet_after, slot_index)
    slot_after = slot_after or {}
    if after_slot_error:
        out["errors"].append(after_slot_error)
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "slot": int(slot_index),
        "jobId": int(slot_after.get("jobId") or 0),
        "jobName": plan["jobName"],
        "level": int(slot_after.get("jobLevel") or 0),
        "exclusiveId": int(slot_after.get("exclusiveId") or 0),
        "isActivateExclusive": bool(slot_after.get("isActivateExclusive")),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "level": out["after"]["level"] - int(plan["levelBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    if action == "upgrade" and out["after"]["level"] != int(plan["targetLevel"]):
        out["errors"].append(
            f"元魂等级回读不一致：期望 {plan['targetLevel']}，实际 {out['after']['level']}")
    if action == "activate" and not out["after"]["isActivateExclusive"]:
        out["errors"].append("元魂觉醒状态回读仍为未觉醒")
    return finish_after_write(out, status)
