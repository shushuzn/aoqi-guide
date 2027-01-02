"""装备（源兽）装配、升星、突破与吸收经验核心。

由 `aoqi.cultivation.cultivate` 复用并兼容导出，依赖 `aoqi.cultivation.cultivate_support` 的共享读写/材料预取能力。
"""
from __future__ import annotations

import json
import time

from aoqi.core import write_utils as WRITE_UTILS

from .cultivate_support import (
    TALENT_EXT,
    _batch_read_pet_after,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    parse_proficient_cost_strings,
    read_materials,
    read_pet,
    read_plan_materials,
    record_write_status,
)

EQUIPMENT_EQUIP_CMD = "2_32_2"
EQUIPMENT_LEVELUP_CMD = "2_32_3"
EQUIPMENT_ABSORB_CMD = "2_32_7"
EQUIPMENT_BREAK_CMD = "2_32_10"
EQUIPMENT_BREAK_STONE_TYPE = 4
EQUIPMENT_BREAK_STONE_ID = 1350
EQUIPMENT_GOLD_BEAN_ID = 33
EQUIPMENT_REPLACE_COST = (
    (500, 100, 100, 100, 100, 100),
    (1000, 500, 100, 100, 100, 100),
    (1500, 1000, 500, 100, 100, 100),
    (2000, 1500, 1000, 500, 100, 100),
    (2500, 2000, 1500, 1000, 100, 100),
    (3000, 2500, 2000, 1500, 1000, 500),
)
_EQUIPMENT_LEVEL_ROWS_CACHE: dict[int, list[dict]] = {}
_EQUIPMENT_PROVIDE_ROWS_CACHE: dict[int, list[dict]] = {}
_EQUIPMENT_STATIC_INFO_CACHE: dict[int, dict] = {}


def equipment_slot_state(pet: dict, slot: int) -> tuple[bool, dict | None]:
    slots = pet.get("equipmentSlotVec") or []
    if not isinstance(slots, list) or int(slot) < 0 or int(slot) >= len(slots):
        return False, None
    raw = slots[int(slot)]
    if not isinstance(raw, dict):
        return True, None
    eq = raw.get("equipment")
    if not isinstance(eq, dict):
        return True, None
    info = eq.get("info") if isinstance(eq.get("info"), dict) else {}
    return True, {
        "defineId": int(eq.get("defineId") or 0),
        "level": int(eq.get("level") or 0),
        "curExp": int(eq.get("curExp") or 0),
        "name": str(eq.get("equipmentName") or eq.get("name") or info.get("name") or ""),
    }


def read_equipment_inventory(client, define_ids: list[int], timeout_ms: int = 20000) -> dict:
    ids = sorted({int(x) for x in define_ids if int(x or 0) > 0})
    if not ids:
        return {}
    js = f"""async () => {{
      const ids = {json.dumps(ids)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      let svc = null;
      try {{ svc = sc.getService(cfg.Equipment4PetService); }} catch (e) {{}}
      if (!svc) return {{}};
      const arr = svc.getAllEquipmentArr() || [];
      const out = {{}};
      for (const it of arr) {{
        const id = Number(it.defineId || 0), lv = Number(it.level || 0);
        if (!ids.includes(id)) continue;
        const k = id + ':' + lv;
        out[k] = (out[k] || 0) + 1;
      }}
      return out;
    }}"""
    res = client.eval(js)
    if not isinstance(res, dict):
        return {}
    out = {}
    for key, value in res.items():
        try:
            out[str(key)] = int(value or 0)
        except (TypeError, ValueError):
            continue
    return out


def read_equipment_static_info(client, define_id: int, timeout_ms: int = 20000) -> dict:
    """读取装备/源兽静态定义（不含宠物专属适配与可突破判定），按 defineId 缓存成功结果。"""
    did = int(define_id)
    if did in _EQUIPMENT_STATIC_INFO_CACHE:
        return _EQUIPMENT_STATIC_INFO_CACHE[did]
    js = f"""async () => {{
      const id = {int(define_id)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      let svc = null;
      try {{ svc = sc.getService(cfg.Equipment4PetService); }} catch (e) {{}}
      if (!svc) return {{error: 'Equipment4PetService 未就绪'}};
      let info = null;
      try {{ info = svc.getEquipmentInfoByDefineId(id); }} catch (e) {{ return {{error: String(e)}}; }}
      if (!info) return null;
      let exclusive = false;
      try {{ exclusive = !!info.isExclusive(); }} catch (e) {{}}
      let maxLevel = 0;
      try {{ maxLevel = Number(svc.getTopLevelByDefineId(id) || 0); }} catch (e) {{}}
      let idAfterBreak = 0, breakCostStoneNum = 0, breakTargetName = '';
      try {{ idAfterBreak = Number(info.idAfterBreak || 0); }} catch (e) {{}}
      try {{ breakCostStoneNum = Number(info.breakCostStoneNum || 0); }} catch (e) {{}}
      if (idAfterBreak > 0) {{
        try {{
          const ti = svc.getEquipmentInfoByDefineId(idAfterBreak);
          breakTargetName = String(ti && ti.name || '');
        }} catch (e) {{}}
      }}
      return {{
        defineId: id, name: String(info.name || ''), desc: String(info.desc || ''),
        canEquip: !!info.canEquip, canAbsorbed: !!info.canAbsorbed,
        equipmentType: Number(info.equipmentType || 0), exclusive: exclusive,
        maxLevel: maxLevel, idAfterBreak: idAfterBreak,
        breakCostStoneNum: breakCostStoneNum, breakTargetName: breakTargetName
      }};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取源兽定义 {define_id} 失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    _EQUIPMENT_STATIC_INFO_CACHE[did] = res
    return res


def read_equipment_info(client, define_id: int, pet_id: int, timeout_ms: int = 20000) -> dict:
    """读取装备/源兽完整定义：静态配置来自缓存，仅专属适配与可突破判定实时查询宠物。"""
    static = read_equipment_static_info(client, define_id, timeout_ms=timeout_ms)
    if not static:
        return {}
    out = dict(static)
    out["exclusiveOk"] = True
    out["equipable"] = bool(static.get("canEquip"))
    out["breakable"] = False
    if not static.get("exclusive") and int(static.get("idAfterBreak") or 0) <= 0:
        return out
    js = f"""async () => {{
      const id = {int(define_id)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      let svc = null;
      try {{ svc = sc.getService(cfg.Equipment4PetService); }} catch (e) {{}}
      if (!svc) return {{error: 'Equipment4PetService 未就绪'}};
      let info = null;
      try {{ info = svc.getEquipmentInfoByDefineId(id); }} catch (e) {{ return {{error: String(e)}}; }}
      if (!info) return null;
      let exclusiveOk = true, breakable = false;
      try {{
        if (info.isExclusive()) {{
          const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
          exclusiveOk = !!info.validateExclusiveByRace(pet.dictData);
        }}
      }} catch (e) {{ exclusiveOk = false; }}
      let idAfterBreak = 0;
      try {{ idAfterBreak = Number(info.idAfterBreak || 0); }} catch (e) {{}}
      if (idAfterBreak > 0) {{
        try {{
          const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
          breakable = !!(pet && info.canBreakThrough(pet));
        }} catch (e) {{ breakable = false; }}
      }}
      return {{exclusiveOk: exclusiveOk, breakable: breakable}};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取源兽定义 {define_id} 失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    out["exclusiveOk"] = bool(res.get("exclusiveOk", True))
    out["breakable"] = bool(res.get("breakable", False))
    out["equipable"] = bool(static.get("canEquip")) and out["exclusiveOk"]
    return out


def read_equipment_level_rows(client, define_id: int) -> list[dict]:
    did = int(define_id)
    if did in _EQUIPMENT_LEVEL_ROWS_CACHE:
        return _EQUIPMENT_LEVEL_ROWS_CACHE[did]
    js = f"""async () => {{
      const id = {int(define_id)};
      let url = '';
      try {{ url = Laya.URL.formatURL('config/equipment4pet/e4p_needexpinfos.json'); }}
      catch (e) {{ return {{error: '无法定位装备升级配置：' + String(e)}}; }}
      let cfg = null;
      try {{
        const res = await fetch(url, {{credentials: 'include'}});
        cfg = await res.json();
      }} catch (e) {{ return {{error: '读取装备升级配置失败：' + String(e)}}; }}
      const raw = cfg[String(id)];
      if (!Array.isArray(raw)) return [];
      return raw.map((r) => ({{
        name: String(r[0] || ''), defineId: Number(r[1] || 0), level: Number(r[2] || 0),
        needExp: Number(r[3] || 0), totalExp: Number(r[4] || 0),
        costGoldBeen: String(r[5] || ''), costOneKeyFullLevel: String(r[6] || '')
      }}));
    }}"""
    res = client.eval(js)
    if not isinstance(res, dict):
        if isinstance(res, list):
            out = [x for x in res if isinstance(x, dict)]
            if out:
                _EQUIPMENT_LEVEL_ROWS_CACHE[did] = out
            return out
        return []
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    if not isinstance(res, list):
        return []
    out = [x for x in res if isinstance(x, dict)]
    if out:
        _EQUIPMENT_LEVEL_ROWS_CACHE[did] = out
    return out


def read_equipment_provide_rows(client, define_id: int) -> list[dict]:
    did = int(define_id)
    if did in _EQUIPMENT_PROVIDE_ROWS_CACHE:
        return _EQUIPMENT_PROVIDE_ROWS_CACHE[did]
    js = f"""async () => {{
      const id = {int(define_id)};
      let url = '';
      try {{ url = Laya.URL.formatURL('config/equipment4pet/e4p_provideexpinfos.json'); }}
      catch (e) {{ return {{error: '无法定位源兽经验配置：' + String(e)}}; }}
      let cfg = null;
      try {{
        const res = await fetch(url, {{credentials: 'include'}});
        cfg = await res.json();
      }} catch (e) {{ return {{error: '读取源兽经验配置失败：' + String(e)}}; }}
      const raw = cfg[String(id)];
      if (!Array.isArray(raw)) return [];
      return raw.map((r) => ({{
        name: String(r[0] || ''), defineId: Number(r[1] || 0), level: Number(r[2] || 0),
        provideType: Number(r[3] || 0), provideValue: Number(r[4] || 0)
      }}));
    }}"""
    res = client.eval(js)
    if isinstance(res, dict):
        if res.get("error"):
            raise RuntimeError(str(res.get("error")))
        return []
    if not isinstance(res, list):
        return []
    out = [x for x in res if isinstance(x, dict)]
    if out:
        _EQUIPMENT_PROVIDE_ROWS_CACHE[did] = out
    return out


def parse_equipment_materials(raw: str | None) -> list[tuple[int, int]]:
    if not raw or not str(raw).strip():
        return []
    out = []
    for token in str(raw).replace(" ", ",").split(","):
        t = token.strip()
        if not t:
            continue
        parts = t.split(":")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            raise ValueError(f"源兽吸收材料格式异常：{t}（应为 defineId:level）")
        d, lv = int(parts[0]), int(parts[1])
        if d <= 0 or lv <= 0:
            raise ValueError(f"源兽吸收材料编号/星级必须为正：{t}")
        out.append((d, lv))
    return out


def equipment_material_entries(cost_items, material_balances: dict, material_names: dict | None) -> tuple[list[dict], list[str]]:
    materials = []
    errors = []
    agg = {}
    order = []
    for mtype, mid, need in cost_items:
        key = f"{mtype}:{mid}"
        if key not in agg:
            agg[key] = {"key": key, "type": int(mtype), "id": int(mid), "need": 0}
            order.append(key)
        agg[key]["need"] += int(need)
    for key in order:
        spec = agg[key]
        balance = int((material_balances or {}).get(key) or 0)
        need = int(spec["need"])
        name = str((material_names or {}).get(key) or "")
        sufficient = balance >= need
        materials.append({
            "key": key, "type": int(spec["type"]), "id": int(spec["id"]),
            "name": name, "need": need, "balanceBefore": balance,
            "balanceAfter": balance - need, "sufficient": sufficient,
        })
        if not sufficient:
            errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    return materials, errors


def make_equipment_plan(pet: dict, slot: int, action: str, info: dict | None,
                        level: int | None, inventory: dict | None,
                        level_rows: list[dict] | None, material_balances: dict,
                        material_names: dict | None = None,
                        absorb_specs: list[dict] | None = None,
                        provide_rows_map: dict | None = None,
                        material_infos: dict | None = None) -> dict:
    errors = []
    slot_ok, current = equipment_slot_state(pet, slot)
    slots = pet.get("equipmentSlotVec") or []
    slot_count = len(slots) if isinstance(slots, list) else 0
    if not slot_ok:
        errors.append(f"装备槽位不合法：{slot}（可用范围 0-{max(slot_count - 1, 0)}）")
    inv = {}
    if isinstance(inventory, dict):
        for k, v in inventory.items():
            try:
                inv[str(k)] = int(v or 0)
            except (TypeError, ValueError):
                continue
    cfg_info = info if isinstance(info, dict) else {}
    rows = [r for r in (level_rows or []) if isinstance(r, dict)]
    materials = []
    target = None
    materials_error = []
    provided_exp = 0
    remaining_exp = None
    exp_after_preview = None
    absorb_preview = []
    if action == "equip":
        target_define = int(cfg_info.get("defineId") or 0)
        if target_define <= 0:
            errors.append("选择装备需要 --equipment-define-id")
            target_define = 0
        elif not cfg_info:
            errors.append(f"缺少源兽定义 {target_define} 的配置")
        elif not cfg_info.get("equipable"):
            errors.append(
                f"源兽 {target_define}「{cfg_info.get('name') or ''}」不可装备到该精灵")
        chosen_level = int(level) if level is not None else 0
        if chosen_level <= 0 and target_define > 0:
            levels = []
            for k, cnt in inv.items():
                if ':' not in k:
                    continue
                try:
                    did, lv = (int(x) for x in k.split(':', 1))
                except ValueError:
                    continue
                if did == target_define and cnt > 0:
                    levels.append(lv)
            chosen_level = max(levels) if levels else 0
        if chosen_level <= 0:
            chosen_level = int(level or 0)
        inv_count = int(inv.get(f"{target_define}:{chosen_level}", 0)) if target_define > 0 and chosen_level > 0 else 0
        if target_define > 0 and chosen_level > 0 and inv_count <= 0:
            avail = sorted(int(k.split(':', 1)[1]) for k, v in inv.items()
                           if ':' in k and v > 0 and k.split(':', 1)[0].isdigit()
                           and int(k.split(':', 1)[0]) == target_define)
            errors.append(f"仓库中缺少源兽 {target_define} {chosen_level} 星"
                          + (f"（可用星级：{avail}）" if avail else ""))
        if target_define > 0 and chosen_level > 0 and cfg_info.get("equipable"):
            if current is not None:
                cur_def, cur_lv = int(current["defineId"]), int(current["level"])
                if cur_def == target_define and chosen_level <= cur_lv:
                    errors.append(
                        f"同种源兽不能替换为不高于当前星级：当前 {cur_def}:{cur_lv}，目标 {target_define}:{chosen_level}")
                elif not (1 <= cur_lv <= 6 and 1 <= chosen_level <= 6):
                    errors.append(f"替换消耗不支持当前星级/目标星级：{cur_lv}->{chosen_level}")
                else:
                    cost = int(EQUIPMENT_REPLACE_COST[cur_lv - 1][chosen_level - 1])
                    materials, materials_error = equipment_material_entries(
                        [(8, EQUIPMENT_GOLD_BEAN_ID, cost)], material_balances, material_names)
            target = {
                "defineId": target_define,
                "level": chosen_level,
                "name": str(cfg_info.get("name") or ""),
                "maxLevel": int(cfg_info.get("maxLevel") or 0),
            }
        elif target_define > 0 and chosen_level > 0:
            target = {
                "defineId": target_define, "level": chosen_level,
                "name": str(cfg_info.get("name") or ""),
                "maxLevel": int(cfg_info.get("maxLevel") or 0),
            }
        target_level = chosen_level
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
    elif action == "levelup":
        target_level = int(current["level"]) + 1 if current else 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
        if current is None:
            errors.append("该槽位没有装备，不能升星")
            max_level = 0
        elif not rows:
            errors.append(f"缺少装备 {current['defineId']} 的升星配置")
            max_level = 0
        else:
            max_level = max(int(r.get("level") or 0) for r in rows)
            cur_level = int(current["level"])
            cur_define = int(current["defineId"])
            if cur_level >= max_level:
                errors.append(f"源兽已满星：{cur_level}/{max_level}")
            else:
                row = next((r for r in rows if int(r.get("level") or 0) == cur_level + 1), None)
                if row is None:
                    errors.append(f"缺少装备 {cur_define} 从 {cur_level} 星升到 {cur_level + 1} 星的配置")
                else:
                    required_exp = int(row.get("totalExp") or 0)
                    if current_exp < required_exp:
                        errors.append(
                            f"源兽经验未满：{current_exp}/{required_exp}，需先吸收到满经验再升星")
                    raw_cost = str(row.get("costGoldBeen") or "")
                    if not raw_cost:
                        errors.append(f"未配置装备 {cur_define} {cur_level}->{cur_level + 1} 星的金豆消耗")
                    else:
                        try:
                            cost_items = parse_proficient_cost_strings(raw_cost)
                        except ValueError as exc:
                            errors.append(str(exc))
                            cost_items = []
                        materials, materials_error = equipment_material_entries(
                            cost_items, material_balances, material_names)
            target = {
                "defineId": cur_define,
                "level": target_level,
                "name": current.get("name") or (
                    str(rows[0].get("name") or "") if rows else ""),
                "maxLevel": max_level,
            }
    elif action == "absorb":
        target_level = int(current["level"]) if current else 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
        specs = absorb_specs or []
        if current is None:
            errors.append("该槽位没有装备，不能吸收源兽经验")
        elif not rows:
            errors.append(f"缺少装备 {current['defineId']} 的星级配置")
        else:
            cur_level = int(current["level"])
            cur_define = int(current["defineId"])
            max_level = max(int(r.get("level") or 0) for r in rows)
            if cur_level >= max_level:
                errors.append(f"源兽已满星：{cur_level}/{max_level}，无需吸收经验")
            else:
                row = next((r for r in rows if int(r.get("level") or 0) == cur_level + 1), None)
                current_row = next((r for r in rows if int(r.get("level") or 0) == cur_level), None)
                if row is None or current_row is None:
                    errors.append(f"缺少装备 {cur_define} {cur_level} 星的升星经验配置")
                else:
                    required_exp = int(row.get("totalExp") or 0)
                    need_exp_current = int(current_row.get("needExp") or 0)
                    if current_exp >= required_exp:
                        errors.append(
                            f"源兽经验已满：{current_exp}/{required_exp}，无需继续吸收，可直接升星")
                    if not specs:
                        errors.append("需要 --equipment-materials 指定要吸收的源兽（格式 defineId:level,...）")
                    calc = {}
                    for spec in specs:
                        did = int(spec.get("defineId") or 0)
                        lv = int(spec.get("level") or 0)
                        cnt = int(spec.get("count") or 0)
                        key = f"{did}:{lv}"
                        m_info = (material_infos or {}).get(str(did)) or (material_infos or {}).get(did) or {}
                        m_name = str(m_info.get("name") or "")
                        owned = int(inv.get(key, 0))
                        per = 0
                        if not m_info:
                            errors.append(f"缺少源兽定义 {did} 的配置")
                        elif not m_info.get("canAbsorbed"):
                            errors.append(f"源兽 {did}「{m_name}」不可吸收")
                        elif owned < cnt:
                            errors.append(f"仓库中源兽 {key} 数量不足：需要 {cnt}，当前 {owned}")
                        elif lv > cur_level:
                            errors.append(
                                f"待吸收源兽星级高于当前装备星级：{key} > {cur_level}，无法提供经验")
                        elif lv < 1 or lv > 6:
                            errors.append(f"源兽经验配置不支持星级：{key}")
                        else:
                            pp = (provide_rows_map or {}).get(str(did)) or (provide_rows_map or {}).get(did) or []
                            prow = next((r for r in pp if int(r.get("level") or 0) == lv), None)
                            if prow is None:
                                errors.append(f"缺少源兽 {key} 的经验提供配置")
                            else:
                                ptype = int(prow.get("provideType") or 0)
                                pval = int(prow.get("provideValue") or 0)
                                if ptype == 0:
                                    per = pval
                                elif ptype == 1:
                                    per = int(need_exp_current * pval / 100)
                                elif ptype == 2:
                                    fixed_row = next((r for r in rows if int(r.get("level") or 0) == pval), None)
                                    per = max(int(fixed_row.get("needExp") or 0) - current_exp, 0) if fixed_row else 0
                                else:
                                    errors.append(f"未处理的源兽经验提供类型：{ptype}（{key}）")
                        if per <= 0:
                            if m_info and m_info.get("canAbsorbed") and owned >= cnt and lv <= cur_level and not any(key in e for e in errors):
                                errors.append(f"源兽 {key} 不能提供有效经验")
                        calc[key] = {
                            "key": key, "defineId": did, "level": lv, "name": m_name,
                            "count": cnt, "owned": owned, "canAbsorbed": bool(m_info.get("canAbsorbed")),
                            "provideExpPerUnit": int(per), "providedExp": int(per) * cnt,
                        }
                    for spec in specs:
                        key = f"{int(spec.get('defineId') or 0)}:{int(spec.get('level') or 0)}"
                        absorb_preview.append(calc.get(key, {
                            "key": key, "defineId": int(spec.get("defineId") or 0),
                            "level": int(spec.get("level") or 0), "name": "", "count": int(spec.get("count") or 0),
                            "owned": int(inv.get(key, 0)), "canAbsorbed": False,
                            "provideExpPerUnit": 0, "providedExp": 0,
                        }))
                    provided_exp = sum(int(item.get("providedExp") or 0) for item in absorb_preview)
                    remaining_exp = max(required_exp - current_exp, 0)
                    exp_after_preview = min(required_exp, current_exp + provided_exp)
                    if specs and provided_exp <= 0 and not errors:
                        errors.append("所选源兽不能提供有效经验")
            target = {
                "defineId": cur_define,
                "level": cur_level,
                "name": current.get("name") or (str(rows[0].get("name") or "") if rows else ""),
                "maxLevel": max_level,
            }
    elif action == "breakthrough":
        target_level = int(current["level"]) if current else 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
        if current is None:
            errors.append("该槽位没有装备，不能突破")
        elif not cfg_info:
            errors.append(f"缺少当前装备 {current['defineId']} 的配置")
        else:
            after_id = int(cfg_info.get("idAfterBreak") or 0)
            stone_cost = int(cfg_info.get("breakCostStoneNum") or 0)
            if after_id <= 0:
                errors.append(f"源兽 {current['defineId']}「{current.get('name') or ''}」不可突破")
            elif not cfg_info.get("breakable"):
                errors.append(
                    f"当前源兽 {current['defineId']} 不满足突破条件（目标 {after_id} 的专属适配不成立）")
            if stone_cost > 0:
                materials, materials_error = equipment_material_entries(
                    [(EQUIPMENT_BREAK_STONE_TYPE, EQUIPMENT_BREAK_STONE_ID, stone_cost)],
                    material_balances, material_names)
            target = {
                "defineId": after_id,
                "level": target_level,
                "name": str(cfg_info.get("breakTargetName") or ""),
                "maxLevel": int(cfg_info.get("maxLevel") or 0),
            }
    else:
        errors.append(f"不支持的装备操作：{action}")
        target_level = 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
    errors.extend(materials_error)
    inventory_count = 0
    if target is not None and action == "equip":
        inventory_count = int(inv.get(f"{target['defineId']}:{target['level']}", 0))
    return {
        "operation": "equipment",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "action": action,
        "slot": int(slot),
        "slotCount": int(slot_count),
        "currentEquipment": (
            {"defineId": int(current["defineId"]), "level": int(current["level"]),
             "curExp": int(current["curExp"]), "name": current["name"]}
            if current else None
        ),
        "targetEquipment": target,
        "targetLevel": int(target_level),
        "inventoryCount": int(inventory_count),
        "requiredExp": required_exp,
        "currentExp": int(current_exp),
        "remainingExp": remaining_exp,
        "providedExp": int(provided_exp),
        "expAfterPreview": exp_after_preview,
        "absorbMaterials": absorb_preview,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "equipmentPowerBefore": int(pet.get("equipmentPower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def equipment_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"装备操作被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"装备操作被服务端拒绝（r={r}）"
    return ""


def run_equipment_task(client, pet_id: int, slot: int, action: str, define_id: int | None,
                       level: int | None, apply: bool, settle_seconds: float = 1.0,
                       timeout_ms: int = 20000, equipment_materials: str | None = None) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slot_ok, current = equipment_slot_state(pet_before, slot)
    if not slot_ok:
        plan = make_equipment_plan(pet_before, slot, action, None, level, {}, [], {}, {})
        out["plan"] = plan
        out["errors"].extend(plan["errors"])
        return out
    info = {}
    inventory = {}
    rows = []
    absorb_tokens = []
    absorb_specs = []
    provide_rows_map = {}
    material_infos = {}
    if action == "equip":
        if not define_id or int(define_id) <= 0:
            plan = make_equipment_plan(pet_before, slot, action, None, level, {}, [], {}, {})
            out["plan"] = plan
            out["errors"].extend(plan["errors"])
            return out
        info = read_equipment_info(client, int(define_id), pet_id, timeout_ms=timeout_ms)
        inventory = read_equipment_inventory(client, [int(define_id)], timeout_ms=timeout_ms)
    elif action == "levelup":
        if current is not None:
            rows = read_equipment_level_rows(client, int(current["defineId"]))
    elif action == "breakthrough":
        if current is not None:
            info = read_equipment_info(client, int(current["defineId"]), pet_id, timeout_ms=timeout_ms)
            rows = read_equipment_level_rows(client, int(current["defineId"]))
    elif action == "absorb":
        try:
            pairs = parse_equipment_materials(equipment_materials)
        except ValueError as exc:
            out["errors"].append(str(exc))
            plan = make_equipment_plan(pet_before, slot, action, None, level, {}, [], {}, {})
            out["plan"] = plan
            out["errors"].extend(plan["errors"])
            return out
        absorb_tokens = [f"{d}:{lv}" for d, lv in pairs]
        counts = {}
        for d, lv in pairs:
            key = f"{d}:{lv}"
            counts[key] = counts.get(key, 0) + 1
        for key, cnt in counts.items():
            d, lv = (int(x) for x in key.split(":", 1))
            absorb_specs.append({"defineId": d, "level": lv, "count": cnt})
        if current is not None:
            rows = read_equipment_level_rows(client, int(current["defineId"]))
        ids = sorted({d for d, _ in pairs})
        if ids:
            inventory = read_equipment_inventory(client, ids, timeout_ms=timeout_ms)
            for did in ids:
                material_infos[did] = read_equipment_info(client, did, pet_id, timeout_ms=timeout_ms)
                provide_rows_map[did] = read_equipment_provide_rows(client, did)
    draft = make_equipment_plan(pet_before, slot, action, info, level, inventory, rows, {}, {},
                               absorb_specs=absorb_specs, provide_rows_map=provide_rows_map,
                               material_infos=material_infos)
    draft_specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in draft.get("materials") or []]
    balances, names = read_materials(client, draft_specs, timeout_ms=timeout_ms)
    plan = make_equipment_plan(pet_before, slot, action, info, level, inventory, rows, balances, names,
                               absorb_specs=absorb_specs, provide_rows_map=provide_rows_map,
                               material_infos=material_infos)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    if action == "equip":
        cmd = EQUIPMENT_EQUIP_CMD
        target = plan["targetEquipment"] or {}
        payload = {"pi": int(pet_id), "sti": int(slot),
                   "dpi": int(target.get("defineId") or 0), "lvl": int(target.get("level") or 0)}
    elif action == "absorb":
        cmd = EQUIPMENT_ABSORB_CMD
        payload = {"pi": int(pet_id), "sti": int(slot), "eps": absorb_tokens}
    elif action == "breakthrough":
        cmd = EQUIPMENT_BREAK_CMD
        payload = {"pi": int(pet_id), "si": int(slot), "oks": False}
    else:
        cmd = EQUIPMENT_LEVELUP_CMD
        payload = {"pi": int(pet_id), "sti": int(slot)}
    params = call_xt_write(client, TALENT_EXT, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(equipment_reject_reason(params) or f"装备操作失败（{status['error']}）")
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
            out["errors"].append("装备操作后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("装备操作后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    _, eq_after = equipment_slot_state(pet_after, slot)
    target = plan["targetEquipment"] or {}
    current_before = plan["currentEquipment"]
    inventory_after = {}
    if action == "equip":
        ids = [int(target.get("defineId") or 0)]
        if current_before:
            ids.append(int(current_before["defineId"]))
        inventory_after = read_equipment_inventory(client, ids, timeout_ms=timeout_ms)
        key = f"{int(target.get('defineId') or 0)}:{int(target.get('level') or 0)}"
        expected_inv = int(plan["inventoryCount"]) - 1
        actual_inv = int(inventory_after.get(key, 0))
        if actual_inv != expected_inv:
            out["errors"].append(
                f"仓库目标源兽数量不一致：期望 {expected_inv}，实际 {actual_inv}")
    elif action == "absorb":
        ids = sorted({int(d) for d, _ in parse_equipment_materials(equipment_materials)})
        inventory_after = read_equipment_inventory(client, ids, timeout_ms=timeout_ms)
        for spec in absorb_specs:
            key = f"{int(spec['defineId'])}:{int(spec['level'])}"
            expected_inv = int(inventory.get(key, 0)) - int(spec["count"])
            actual_inv = int(inventory_after.get(key, 0))
            if actual_inv != expected_inv:
                out["errors"].append(
                    f"仓库吸收材料 {key} 数量不一致：期望 {expected_inv}，实际 {actual_inv}")
    out["after"] = {
        "equipment": (
            {"defineId": int(eq_after["defineId"]), "level": int(eq_after["level"]),
             "curExp": int(eq_after["curExp"]), "name": eq_after["name"]}
            if eq_after else None
        ),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "equipmentPower": int(pet_after.get("equipmentPower") or 0),
        "equipmentMaxPower": int(pet_after.get("equipmentMaxPower") or 0),
        "materials": after_materials,
        "inventory": inventory_after,
    }
    out["delta"] = {
        "equipmentDefineId": (
            int(eq_after["defineId"]) - (int(current_before["defineId"]) if current_before else 0)
            if eq_after else 0
        ),
        "equipmentLevel": (
            int(eq_after["level"]) - (int(current_before["level"]) if current_before else 0)
            if eq_after else 0
        ),
        "equipmentCurExp": (
            int(eq_after["curExp"]) - (int(current_before["curExp"]) if current_before else 0)
            if eq_after else 0
        ),
        "battlePower": int(pet_after.get("battlePower") or 0) - int(plan["battlePowerBefore"]),
        "equipmentPower": int(pet_after.get("equipmentPower") or 0) - int(plan["equipmentPowerBefore"]),
        "materials": material_deltas,
        "inventory": (
            {key: int(inventory_after.get(key, 0)) - int(inventory.get(key, 0))
             for key in sorted(set(inventory) | set(inventory_after))}
            if action in ("equip", "absorb") else {}
        ),
    }
    if action == "equip":
        if eq_after is None or int(eq_after["defineId"]) != int(target.get("defineId") or 0):
            out["errors"].append(
                f"装备回读不一致：期望 {target.get('defineId')}，实际 "
                f"{eq_after['defineId'] if eq_after else None}")
        elif current_before is None and int(eq_after["level"]) != int(target.get("level") or 0):
            out["errors"].append(
                f"装备星级回读不一致：期望 {target.get('level')}，实际 {eq_after['level']}")
    elif action == "breakthrough":
        if eq_after is None:
            out["errors"].append("突破后回读不到装备")
        else:
            expected_after = int(target.get("defineId") or 0)
            if int(eq_after["defineId"]) != expected_after:
                out["errors"].append(
                    f"突破后源兽定义回读不一致：期望 {expected_after}，实际 {eq_after['defineId']}")
            if int(eq_after["level"]) != int(current_before["level"]):
                out["errors"].append(
                    f"突破后星级不应变化：before={current_before['level']}，after={eq_after['level']}")
            if int(eq_after["curExp"]) != int(current_before["curExp"]):
                out["errors"].append(
                    f"突破后经验不应变化：before={current_before['curExp']}，after={eq_after['curExp']}")
    elif action == "absorb":
        if eq_after is None:
            out["errors"].append("吸收经验后回读不到装备")
        else:
            if int(eq_after["defineId"]) != int(current_before["defineId"]):
                out["errors"].append(
                    f"吸收经验后源兽种类变化异常：before={current_before['defineId']}，after={eq_after['defineId']}")
            if int(eq_after["level"]) != int(current_before["level"]):
                out["errors"].append(
                    f"吸收经验后星级不应变化：before={current_before['level']}，after={eq_after['level']}")
            if int(plan.get("providedExp") or 0) > 0 and int(eq_after["curExp"]) <= int(current_before["curExp"]):
                out["errors"].append(
                    f"吸收经验后 curExp 未增加：before={current_before['curExp']}，after={eq_after['curExp']}")
    else:
        if eq_after is None:
            out["errors"].append("升星后回读不到装备")
        else:
            if int(eq_after["defineId"]) != int(current_before["defineId"]):
                out["errors"].append(
                    f"升星后源兽种类变化异常：before={current_before['defineId']}，after={eq_after['defineId']}")
            if int(eq_after["level"]) != int(plan["targetLevel"]):
                out["errors"].append(
                    f"升星后星级回读不一致：期望 {plan['targetLevel']}，实际 {eq_after['level']}")
    return finish_after_write(out, status)
