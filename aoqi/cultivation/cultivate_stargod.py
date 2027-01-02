"""星神槽升级、装备/卸下与星神包解锁核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享读写依赖 `aoqi.cultivation.cultivate_support`，天赋钻石读取复用 `aoqi.cultivation.cultivate_talent`。
"""
from __future__ import annotations

import time

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.cultivation import cultivation_policy as POLICY

from .cultivate_support import (
    _call_ok,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    read_pet,
    record_write_status,
)
from .cultivate_talent import read_diamond

STARGOD_SLOT_UPGRADE_CMD = "2_4_2"
STARGOD_EQUIP_CMD = "2_4_E"
STARGOD_UNLOAD_CMD = "2_4_F"
STARGOD_UNLOCK_PACK_CMD = "2_4_Z"
STARGOD_SLOT_UPGRADE_COST = POLICY.STARGOD_SLOT_UPGRADE_COST
STARGOD_MIN_USABLE_QUALITY = POLICY.STARGOD_MIN_USABLE_QUALITY
STARGOD_EXP_ITEM_ID = 90
STARGOD_EXP_ITEM_NAME = "微灵星元"
STARGOD_UNLOCK_ITEM_ID = 3090
STARGOD_UNLOCK_ITEM_NAME = "摘星神器"
STARGOD_PACK_INIT_SPACE = 4
STARGOD_PACK_UNLOCK_COSTS = (
    (20, 0), (20, 0), (20, 0), (0, 19),
    (0, 29), (0, 29), (0, 29), (0, 29), (0, 29), (0, 29),
    (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39),
    (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39),
)


def read_stargod_exp_item(client, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "StarGodItemService", "getMyItemQuantityById",
                   STARGOD_EXP_ITEM_ID, timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"{STARGOD_EXP_ITEM_NAME}余额为空")
    return int(value)


def stargod_slot_upgrade_cost(level: int, target_level: int) -> int:
    if level < 0 or target_level > len(STARGOD_SLOT_UPGRADE_COST):
        raise ValueError(f"星神槽等级越界：{level} -> {target_level}")
    if target_level <= level:
        return 0
    return sum(STARGOD_SLOT_UPGRADE_COST[level:target_level])


def pet_stargod_slots(pet: dict) -> list[dict]:
    slots = (pet.get("starGod") or {}).get("slots") or []
    return [s for s in slots if isinstance(s, dict)]


def read_stargod_slots_live(client, pet_id: int, timeout_ms: int = 20000) -> list[dict]:
    js = f"""() => {{
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
      if (!pet || !pet.starGod) return [];
      const slots = pet.starGod.slots || [];
      return slots.map((s) => {{
        let did = 0, lv = 1, qual = 0, ch = false, avail = false, st = 0;
        try {{ did = Number(s.defineId || 0) || 0; }} catch (e) {{}}
        try {{ lv = Number(s.level || 0) || 0; }} catch (e) {{}}
        try {{ qual = Number(s.quality || 0) || 0; }} catch (e) {{}}
        try {{ ch = !!s.isChangeable(); }} catch (e) {{ ch = !!s._changeable; }}
        try {{ st = s._state != null ? Number(s._state) : 0; }} catch (e) {{ st = 0; }}
        avail = lv > 0 || st > 0;
        return {{ index: Number(s.index != null ? s.index : s._index), state: st,
                   available: avail, defineId: did, level: lv, quality: qual, changeable: ch }};
      }});
    }}"""
    res = client.eval(js)
    if not isinstance(res, list):
        return []
    out = []
    for item in res:
        if isinstance(item, dict):
            out.append(item)
    return out


def read_stargod_item_info(client, define_id: int, pet_id: int, timeout_ms: int = 20000) -> dict:
    js = f"""() => {{
      const id = {int(define_id)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      const svc = sc.getService(cfg.StarGodItemService);
      let m = null;
      try {{ m = svc.getStarGodItemById(id); }} catch (e) {{ return {{error: String(e)}}; }}
      if (!m) return null;
      let jobMode = '', jobName = '';
      try {{
        const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
        const jobs = (pet && pet.dictData && pet.dictData.jobs) || [];
        const td = svc.getStarGodTypeData()[m.starGodType];
        const excl = Array.from((td && td.limitJobExclusion) || []);
        const noAdd = Array.from((td && td.limitJobNoAddZdl) || []);
        for (const j of jobs) {{
          if (excl.indexOf(j) >= 0) {{ jobMode = 'exclusion'; break; }}
          if (noAdd.indexOf(j) >= 0) {{ jobMode = 'noAdd'; break; }}
        }}
        try {{ jobName = String((pet && pet.dictData && pet.dictData.orgName) || ''); }} catch (e) {{}}
      }} catch (e) {{}}
      return {{ defineId: id, name: String(m.name || ''), starGodType: Number(m.starGodType || 0),
               quality: Number(m.quality || 0), changeable: !!m.changeable,
               limited: !!m.limited, jobBlocked: jobMode, orgName: jobName }};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取星神定义 {define_id} 失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    return res


def read_stargod_item_qty(client, define_id: int, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "StarGodItemService", "getMyItemQuantityById",
                   int(define_id), timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取星神 {define_id} 库存")
    return int(value)


def read_item_qty(client, item_id: int, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "ItemService", "getMyItemQuantityById",
                   int(item_id), timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取道具 {item_id} 库存")
    return int(value)


def stargod_live_slot(slots: list[dict], slot_index: int) -> dict | None:
    for s in slots or []:
        try:
            idx = int(s.get("index") if s.get("index") is not None else -1)
        except (TypeError, ValueError):
            continue
        if idx == int(slot_index):
            return s
    return None


def make_stargod_wear_plan(pet: dict, slots_live: list[dict], slot_index: int, action: str,
                           target_info: dict | None, target_qty: int,
                           replace_info: dict | None = None) -> dict:
    """星神穿戴/替换/卸下计划。"""
    errors = []
    slot = stargod_live_slot(slots_live, slot_index)
    if slot is None:
        errors.append(f"找不到星神槽位 {slot_index}")
        slot = {}
    available = bool(slot.get("available", bool(slot.get("state"))))
    cur_define = int(slot.get("defineId") or 0)
    cur_quality = int(slot.get("quality") or 0)
    slot_changeable = bool(slot.get("changeable"))
    cur_info = replace_info if isinstance(replace_info, dict) else {}
    if not available:
        errors.append(f"星神槽 {slot_index} 未解锁")
    # 将宠物 JSON 槽位与 live 槽位合并，保证 read_pet 回退时也能解析
    slots = []
    raw_slots = pet_stargod_slots(pet)
    if slots_live:
        for s in slots_live:
            slots.append(dict(s))
    elif raw_slots:
        slots = [dict(s) for s in raw_slots]
    if action == "equip":
        info = target_info if isinstance(target_info, dict) else {}
        if not info:
            errors.append("缺少目标星神定义")
        elif int(info.get("quality") or 0) < STARGOD_MIN_USABLE_QUALITY:
            errors.append(
                f"只允许装备金色及以上星神：{info.get('name') or int(info.get('defineId') or 0)} 品质 {int(info.get('quality') or 0)}"
            )
        item_changeable = bool(info.get("changeable"))
        if target_qty <= 0:
            errors.append(f"星神 {int(info.get('defineId') or 0)}「{info.get('name') or ''}」库存不足")
        if int(info.get("defineId") or 0) > 0 and int(info.get("defineId") or 0) == cur_define:
            errors.append("槽位已装备同种星神，无需替换")
        unique_pack = pet.get("starGodUniquePack") or []
        if int(info.get("defineId") or 0) > 0 and int(info.get("defineId") or 0) in [int(x) for x in unique_pack if str(x).lstrip("-").isdigit()]:
            errors.append(f"该精灵专用背包中已有{info.get('name') or ''}（{info.get('defineId')}）")
        if item_changeable != slot_changeable:
            if slot_changeable and not item_changeable:
                errors.append("万变格只能装备万变金星或万变红星")
            elif item_changeable and not slot_changeable:
                errors.append(f"{info.get('name') or ''}只能装备在万变星神格")
        dup_types = []
        for s in slots or []:
            try:
                idx = int(s.get("index") if s.get("index") is not None else -1)
                sdef = int(s.get("defineId") or 0)
                sav = bool(s.get("available", bool(s.get("state"))))
            except (TypeError, ValueError):
                continue
            sch = bool(s.get("changeable"))
            if not sav or sch or sdef <= 0:
                continue
            sinfo = read_slot_item_type_hint(s, cur_define, cur_info, info, idx, slot_index)
            if int(sinfo.get("starGodType") or 0) > 0:
                dup_types.append((idx, sdef, int(sinfo.get("starGodType") or 0)))
        item_type = int(info.get("starGodType") or 0)
        same_type_here = cur_define > 0 and int(info.get("starGodType") or 0) > 0 and (
            (cur_info.get("starGodType") is not None and int(cur_info.get("starGodType") or 0) == item_type)
            or cur_define == int(info.get("defineId") or 0)
        )
        if item_type > 0 and any(t == item_type for _, _, t in dup_types) and not same_type_here:
            errors.append("精灵身上已经装备了一个同类的星神，不能装备第二个")
        if cur_define > 0 and cur_quality > int(info.get("quality") or 0):
            errors.append("原来的星神品质比较高，不能替换为低品质星神")
        if info.get("jobBlocked"):
            if info.get("jobBlocked") == "noAdd":
                errors.append(f"{info.get('orgName') or ''}安装{info.get('name') or ''}提升不了战斗力")
            else:
                errors.append(f"{info.get('orgName') or ''}不适合安装{info.get('name') or ''}")
    elif action == "unload":
        if cur_define <= 0:
            errors.append(f"星神槽 {slot_index} 当前没有星神，无法卸下")
        if slot_changeable:
            errors.append("万变星神格不支持卸下")
        if cur_define > 0 and not slot_changeable:
            unique_pack = _stargod_unique_pack(pet)
            capacity = STARGOD_PACK_INIT_SPACE + int(pet.get("starGodUnLockPack") or 0)
            if len(unique_pack) >= capacity:
                errors.append(f"星神专用背包已满（{len(unique_pack)}/{capacity}），请先解锁专用背包空间")
    else:
        errors.append(f"不支持的星神操作：{action}")
    unique_pack_before = _stargod_unique_pack(pet)
    return {
        "operation": "stargod",
        "stargodAction": action,
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "slotIndex": int(slot_index),
        "slotAvailable": available,
        "slotChangeable": slot_changeable,
        "slotBefore": {
            "defineId": cur_define, "level": int(slot.get("level") or 0),
            "quality": cur_quality, "changeable": slot_changeable,
            "name": str(cur_info.get("name") or ""),
            "starGodType": int(cur_info.get("starGodType") or 0),
        },
        "target": (
            {"defineId": int((target_info or {}).get("defineId") or 0),
             "name": str((target_info or {}).get("name") or ""),
             "starGodType": int((target_info or {}).get("starGodType") or 0),
             "quality": int((target_info or {}).get("quality") or 0),
             "changeable": bool((target_info or {}).get("changeable"))}
            if action == "equip" else None
        ),
        "inventoryBefore": int(target_qty) if action == "equip" else 0,
        "starGodPowerBefore": int(pet.get("curStarGodPower") or 0),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "uniquePackBefore": unique_pack_before,
        "uniquePackCapacity": STARGOD_PACK_INIT_SPACE + int(pet.get("starGodUnLockPack") or 0),
        "feasible": not errors,
        "errors": errors,
    }


def _stargod_unique_pack(pet: dict) -> list[int]:
    out = []
    for raw in pet.get("starGodUniquePack") or []:
        try:
            out.append(int(raw))
        except (TypeError, ValueError):
            continue
    return out


def read_slot_item_type_hint(slot: dict, cur_define: int, cur_info: dict, target_info: dict,
                             idx: int, slot_index: int) -> dict:
    """仅靠 target/当前槽信息推断同类型；其他槽由调用方补充 info 后判断。"""
    if idx == slot_index:
        return cur_info if cur_define > 0 else target_info
    return slot.get("itemInfo") if isinstance(slot.get("itemInfo"), dict) else {}


def stargod_wear_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"星神操作被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"星神操作被服务端拒绝（r={r}）"
    return ""


def make_stargod_plan(pet: dict, slot_index: int, mode: str, item_qty: int) -> dict:
    slots = pet_stargod_slots(pet)
    max_level = int((pet.get("dictData") or {}).get("stargodSlotMaxLevel") or 0)
    errors = []
    slot = None
    for s in slots:
        if int(s.get("index") if s.get("index") is not None else -1) == int(slot_index):
            slot = s
            break
    if slot is None:
        errors.append(f"找不到星神槽位 {slot_index}")
    if max_level <= 0:
        errors.append("精灵缺少星神槽等级上限")
    level = int((slot or {}).get("level") or 0)
    target = level
    cost = 0
    if slot is not None and max_level > 0:
        if not bool(slot.get("state")):
            errors.append(f"星神槽 {slot_index} 未解锁")
        elif int(slot.get("quality") or 0) < STARGOD_MIN_USABLE_QUALITY:
            errors.append(
                f"只允许培养金色及以上星神：星神槽 {slot_index} 当前品质 {int(slot.get('quality') or 0)}"
            )
        elif level >= max_level:
            errors.append(f"星神槽 {slot_index} 已满级：{level}/{max_level}")
        else:
            target = max_level if mode == "max" else min(level + 1, max_level)
            cost = stargod_slot_upgrade_cost(level, target)
            if item_qty < cost:
                errors.append(f"{STARGOD_EXP_ITEM_NAME}不足：需要 {cost}，当前 {item_qty}")
    return {
        "operation": "stargod",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "slotIndex": int(slot_index),
        "upgradeMode": mode,
        "slotLevelBefore": level,
        "targetLevel": target,
        "slotMaxLevel": max_level,
        "slotDefineIdBefore": int((slot or {}).get("defineId") or 0),
        "slotQualityBefore": int((slot or {}).get("quality") or 0),
        "slotChangeableBefore": bool((slot or {}).get("changeable")),
        "starGodPowerBefore": int(pet.get("curStarGodPower") or 0),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "starItemId": STARGOD_EXP_ITEM_ID,
        "starItemName": STARGOD_EXP_ITEM_NAME,
        "starItemBalanceBefore": int(item_qty),
        "starItemCost": int(cost),
        "starItemBalanceAfter": int(item_qty) - int(cost),
        "feasible": not errors,
        "errors": errors,
    }


def stargod_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"星神槽升级被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"星神槽升级被服务端拒绝（r={r}）"
    return ""


def read_stargod_slot(pet: dict, slot_index: int) -> dict:
    for s in pet_stargod_slots(pet):
        idx = s.get("index")
        if int(idx if idx is not None else -1) == int(slot_index):
            return {
                "index": int(idx),
                "state": int(s.get("state") or 0),
                "defineId": int(s.get("defineId") or 0),
                "level": int(s.get("level") or 0),
                "quality": int(s.get("quality") or 0),
                "changeable": bool(s.get("changeable")),
                "changeableLevel": int(s.get("changeableLevel") or 0),
            }
    return {}


def run_stargod_task(client, pet_id: int, slot_index: int, mode: str, apply: bool,
                     settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    qty_before = read_stargod_exp_item(client, timeout_ms=timeout_ms)
    plan = make_stargod_plan(pet_before, slot_index, mode, qty_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    payload = {"pi": int(pet_id), "slotId": int(slot_index),
               "type": 2 if mode == "max" else 1}
    params = call_xt_write(client, None, STARGOD_SLOT_UPGRADE_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(stargod_reject_reason(params) or f"星神槽升级失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    qty_after = read_stargod_exp_item(client, timeout_ms=timeout_ms)
    slot_after = read_stargod_slot(pet_after, slot_index)
    out["after"] = {
        "slot": slot_after,
        "starGodPower": int(pet_after.get("curStarGodPower") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "starItemBalance": int(qty_after),
    }
    out["delta"] = {
        "slotLevel": slot_after.get("level", 0) - plan["slotLevelBefore"],
        "starGodPower": out["after"]["starGodPower"] - plan["starGodPowerBefore"],
        "battlePower": out["after"]["battlePower"] - plan["battlePowerBefore"],
        "starItemBalance": int(qty_after) - int(qty_before),
    }
    if slot_after.get("level") != plan["targetLevel"]:
        out["errors"].append(
            f"星神槽等级回读不一致：期望 {plan['targetLevel']}，实际 {slot_after.get('level')}")
    if out["delta"]["starItemBalance"] >= 0:
        out["errors"].append(f"{STARGOD_EXP_ITEM_NAME}未按预期扣减：delta={out['delta']['starItemBalance']}")
    return finish_after_write(out, status)


def make_stargod_unlock_plan(pet: dict, unlock_count: int | None,
                              item_qty: int, diamond_qty: int) -> dict:
    errors = []
    current = int(pet.get("starGodUnLockPack") or 0)
    count = int(unlock_count) if unlock_count is not None else 0
    max_count = max(0, len(STARGOD_PACK_UNLOCK_COSTS) - current)
    item_cost = 0
    diamond_cost = 0
    if count <= 0:
        errors.append("解锁专用背包空间需要 --stargod-unlock-count >= 1")
    elif count > max_count:
        errors.append(f"解锁数量超过上限：当前已解锁 {current} 格，最多还可解锁 {max_count} 格")
    else:
        for item_cost_i, diamond_cost_i in STARGOD_PACK_UNLOCK_COSTS[current:current + count]:
            item_cost += int(item_cost_i)
            diamond_cost += int(diamond_cost_i)
    if item_qty < item_cost:
        errors.append(f"{STARGOD_UNLOCK_ITEM_NAME}不足：需要 {item_cost}，当前 {item_qty}")
    if diamond_qty < diamond_cost:
        errors.append(f"钻石不足：需要 {diamond_cost}，当前 {diamond_qty}")
    return {
        "operation": "stargod",
        "stargodAction": "unlock-space",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "unlockBefore": current,
        "unlockAfter": current + count if count > 0 and count <= max_count else current,
        "unlockCount": count,
        "capacityBefore": STARGOD_PACK_INIT_SPACE + current,
        "capacityAfter": STARGOD_PACK_INIT_SPACE + current + (count if count > 0 and count <= max_count else 0),
        "itemId": STARGOD_UNLOCK_ITEM_ID,
        "itemName": STARGOD_UNLOCK_ITEM_NAME,
        "itemBalanceBefore": int(item_qty),
        "itemCost": int(item_cost),
        "itemBalanceAfter": int(item_qty) - int(item_cost),
        "diamondBalanceBefore": int(diamond_qty),
        "diamondCost": int(diamond_cost),
        "diamondBalanceAfter": int(diamond_qty) - int(diamond_cost),
        "feasible": not errors,
        "errors": errors,
    }


def stargod_unlock_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"解锁专用背包空间被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"解锁专用背包空间被服务端拒绝（r={r}）"
    return ""


def run_stargod_unlock_task(client, pet_id: int, unlock_count: int | None, apply: bool,
                            settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    item_before = read_item_qty(client, STARGOD_UNLOCK_ITEM_ID, timeout_ms=timeout_ms)
    diamond_before = read_diamond(client, timeout_ms=timeout_ms)
    plan = make_stargod_unlock_plan(pet_before, unlock_count, item_before, diamond_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    payload = {"pi": int(pet_id), "uln": int(plan["unlockCount"])}
    params = call_xt_write(client, None, STARGOD_UNLOCK_PACK_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(
            stargod_unlock_reject_reason(params) or f"解锁专用背包空间失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("解锁后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    item_after = read_item_qty(client, STARGOD_UNLOCK_ITEM_ID, timeout_ms=timeout_ms)
    diamond_after = read_diamond(client, timeout_ms=timeout_ms)
    unlock_after = int(pet_after.get("starGodUnLockPack") or 0)
    out["after"] = {
        "unlockPack": unlock_after,
        "capacity": STARGOD_PACK_INIT_SPACE + unlock_after,
        "starGodUniquePack": _stargod_unique_pack(pet_after),
        "itemBalance": int(item_after),
        "diamondBalance": int(diamond_after),
    }
    out["delta"] = {
        "unlockPack": unlock_after - int(plan["unlockBefore"]),
        "itemBalance": int(item_after) - int(item_before),
        "diamondBalance": int(diamond_after) - int(diamond_before),
    }
    if unlock_after != int(plan["unlockAfter"]):
        out["errors"].append(
            f"专用背包解锁数回读不一致：期望 {plan['unlockAfter']}，实际 {unlock_after}")
    if int(item_after) != int(plan["itemBalanceAfter"]):
        out["errors"].append(
            f"{STARGOD_UNLOCK_ITEM_NAME}未按预期扣减：期望 {plan['itemBalanceAfter']}，实际 {item_after}")
    if int(diamond_after) != int(plan["diamondBalanceAfter"]):
        out["errors"].append(
            f"钻石未按预期扣减：期望 {plan['diamondBalanceAfter']}，实际 {diamond_after}")
    return finish_after_write(out, status)


def run_stargod_wear_task(client, pet_id: int, slot_index: int, action: str,
                          define_id: int | None, apply: bool, settle_seconds: float = 1.0,
                          timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    if action not in ("equip", "unload"):
        out["errors"].append(f"不支持的星神操作：{action}")
        return out
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slots_live = read_stargod_slots_live(client, pet_id, timeout_ms=timeout_ms)
    cur_slot = stargod_live_slot(slots_live, slot_index) or {}
    cur_define = int(cur_slot.get("defineId") or 0)
    cur_info = read_stargod_item_info(client, cur_define, pet_id, timeout_ms=timeout_ms) if cur_define > 0 else {}
    target_info = {}
    target_qty = 0
    if action == "equip":
        if not define_id or int(define_id) <= 0:
            plan = make_stargod_wear_plan(pet_before, slots_live, slot_index, action, {}, 0)
            out["plan"] = plan
            out["errors"].extend(plan["errors"])
            return out
        target_info = read_stargod_item_info(client, int(define_id), pet_id, timeout_ms=timeout_ms)
        target_qty = read_stargod_item_qty(client, int(define_id), timeout_ms=timeout_ms)
    # 为其他已装备槽位补充类型信息，用于同类型重复检查
    info_cache = {}
    for s in slots_live:
        try:
            d = int(s.get("defineId") or 0)
            idx = int(s.get("index"))
        except (TypeError, ValueError):
            continue
        if d <= 0 or idx == int(slot_index):
            continue
        if d not in info_cache:
            info_cache[d] = read_stargod_item_info(client, d, pet_id, timeout_ms=timeout_ms)
        s["itemInfo"] = info_cache[d]
    plan = make_stargod_wear_plan(pet_before, slots_live, slot_index, action, target_info,
                                  target_qty, cur_info)
    old_qty_before = 0
    if cur_define > 0:
        old_qty_before = read_stargod_item_qty(client, cur_define, timeout_ms=timeout_ms)
        if action == "equip":
            plan["replacedInventoryBefore"] = int(old_qty_before)
        else:
            plan["globalInventoryBefore"] = int(old_qty_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    if action == "equip":
        cmd = STARGOD_EQUIP_CMD
        payload = {"pi": int(pet_id), "si": int(define_id), "sl": int(slot_index)}
    else:
        cmd = STARGOD_UNLOAD_CMD
        payload = {"pi": int(pet_id), "sl": int(slot_index)}
    params = call_xt_write(client, None, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(stargod_wear_reject_reason(params) or f"星神操作失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("星神操作后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    slots_after = read_stargod_slots_live(client, pet_id, timeout_ms=timeout_ms)
    slot_after = stargod_live_slot(slots_after, slot_index) or {}
    after_def = int(slot_after.get("defineId") or 0)
    inv_after = {}
    if action == "equip":
        new_qty = read_stargod_item_qty(client, int(define_id), timeout_ms=timeout_ms)
        inv_after[str(int(define_id))] = int(new_qty)
        if new_qty != int(target_qty) - 1:
            out["errors"].append(
                f"目标星神库存未按预期 -1：before={target_qty}，after={new_qty}")
        if cur_define > 0:
            old_qty_after = read_stargod_item_qty(client, cur_define, timeout_ms=timeout_ms)
            inv_after[str(cur_define)] = int(old_qty_after)
            if old_qty_after != int(old_qty_before) + 1:
                out["errors"].append(
                    f"被替换星神库存未按预期 +1：define={cur_define}，before={old_qty_before}，after={old_qty_after}")
        if after_def != int(define_id):
            out["errors"].append(
                f"星神槽回读不一致：期望 {int(define_id)}，实际 {after_def}")
    else:
        old_qty_after = read_stargod_item_qty(client, cur_define, timeout_ms=timeout_ms) if cur_define > 0 else 0
        inv_after[str(cur_define)] = int(old_qty_after)
        if after_def != 0:
            out["errors"].append(
                f"卸下后星神槽未清空：期望 0，实际 {after_def}")
        if cur_define > 0:
            global_delta = int(old_qty_after) - int(old_qty_before)
            unique_before = _stargod_unique_pack(pet_before)
            unique_after = _stargod_unique_pack(pet_after)
            unique_delta = unique_after.count(cur_define) - unique_before.count(cur_define)
            if unique_delta < 1 and global_delta < 1:
                out["errors"].append(
                    f"卸下星神未回到专用背包或库存：define={cur_define}，"
                    f"uniqueDelta={unique_delta}，globalDelta={global_delta}")
    unique_pack_after = _stargod_unique_pack(pet_after)
    unique_pack_before = _stargod_unique_pack(pet_before)
    out["after"] = {
        "slot": slot_after,
        "starGodPower": int(pet_after.get("curStarGodPower") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "inventory": inv_after,
        "starGodUniquePack": unique_pack_after,
    }
    out["delta"] = {
        "slotDefineId": after_def - cur_define,
        "starGodPower": out["after"]["starGodPower"] - int(plan["starGodPowerBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "uniquePackCount": len(unique_pack_after) - len(unique_pack_before),
    }
    return finish_after_write(out, status)
