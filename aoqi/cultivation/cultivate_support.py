"""培养核心共享接口读写、批量请求与材料余额预取支持。

由 `aoqi.cultivation.cultivate` 复用并向脚本/测试兼容导出，避免主模块继续堆积底层读写细节。
"""
from __future__ import annotations

import json

from aoqi.core import write_utils as WRITE_UTILS

TALENT_INFO_CMD = "2_1_15_0"
TALENT_EXT = "PJXExtension"
_MATERIAL_NAME_CACHE: dict[tuple[int, int], str] = {}


def _call_ok(client, service: str, method: str, *args, timeout_ms: int = 20000, **kwargs):
    res = client.call(service, method, *args, timeout_ms=timeout_ms, **kwargs)
    if not isinstance(res, dict) or not res.get("ok"):
        detail = res.get("error") if isinstance(res, dict) else str(res)
        raise RuntimeError(f"{service}.{method} 调用失败：{detail}")
    return res


def read_pet(client, pet_id: int, timeout_ms: int = 20000) -> dict | None:
    """优先用 getMyPetByPetId 单只读取，页面或客户端不支持时回退 getMyPets 整包读取。"""
    pid = int(pet_id)
    try:
        res = client.call("PetDataService", "getMyPetByPetId", pid, timeout_ms=timeout_ms)
    except Exception:
        res = None
    if isinstance(res, dict) and res.get("ok"):
        pet = res.get("value")
        if pet is None:
            return None
        if isinstance(pet, dict) and int(pet.get("id") or 0) == pid:
            return pet
    res = _call_ok(client, "PetDataService", "getMyPets", 0, False, timeout_ms=timeout_ms)
    pets = res.get("value") or []
    for p in pets:
        if int(p.get("id") or 0) == pid:
            return p
    return None


def _call_xt_raw(client, ext: str | None, cmd: str, payload: dict, timeout_ms: int = 20000):
    js = f"""() => new Promise((resolve) => {{
      const sc = AQLib.SocketClient.instance;
      const cmd = {json.dumps(cmd)};
      let done = false;
      let t = null;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sc.removeEventListener(cmd, h); }} catch (e) {{}}
        if (t) clearTimeout(t);
        resolve(v);
      }};
      const h = (e) => finish({{ok: true, params: e && e.params}});
      t = setTimeout(() => finish({{ok: false, timedOut: true, error: 'XT timeout'}}), {int(timeout_ms)});
      try {{
        sc.addEventListener(cmd, h);
        sc.sendXtMessage({json.dumps(ext)}, cmd, {json.dumps(payload)});
      }} catch (e) {{
        finish({{ok: false, error: String(e)}});
      }}
    }})"""
    return client.eval(js)


def call_xt_write(client, ext: str | None, cmd: str, payload: dict,
                  timeout_ms: int = 20000) -> dict:
    """发送 XT 写请求并归一化为写响应分类器可识别的对象，不因超时/异常提前抛出。"""
    try:
        res = _call_xt_raw(client, ext, cmd, payload, timeout_ms)
    except Exception as exc:
        return {"__error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(res, dict):
        return {"__error": "empty response"}
    if not res.get("ok"):
        detail = str(res.get("error") or "")
        if res.get("timedOut") or "timeout" in detail.lower() or "超时" in detail:
            return {"__timeout": True}
        return {"__error": detail or "XT 调用失败"}
    params = res.get("params")
    return params if isinstance(params, dict) else {}


def init_write_fields(out: dict) -> dict:
    out.setdefault("writeAttempted", 0)
    out.setdefault("writeOk", 0)
    out.setdefault("ambiguousWrite", 0)
    out.setdefault("ambiguousConfirmedWrite", 0)
    out.setdefault("ambiguousPendingWrite", 0)
    out.setdefault("verifiedByReadback", False)
    out.setdefault("warnings", [])
    return out


def record_write_status(out: dict, resp: dict, *, require_r: bool = True) -> dict:
    status = WRITE_UTILS.classify_write_resp(resp, require_r=require_r)
    out["writeAttempted"] = int(out.get("writeAttempted") or 0) + 1
    if status["ok"]:
        out["writeOk"] = int(out.get("writeOk") or 0) + 1
    elif status["ambiguous"]:
        out["ambiguousWrite"] = int(out.get("ambiguousWrite") or 0) + 1
        out["ambiguousPendingWrite"] = int(out.get("ambiguousPendingWrite") or 0) + 1
    return status


def finish_after_write(out: dict, status: dict, *, verified: bool | None = None) -> dict:
    """写后回读收口：不确定写只有回读校验通过才确认成功并计数。"""
    if verified is None:
        verified = not (out.get("errors") or [])
    errors = out.setdefault("errors", [])
    if status and status.get("ambiguous") and not status.get("ok"):
        if verified:
            out["ambiguousConfirmedWrite"] = int(out.get("ambiguousConfirmedWrite") or 0) + 1
            out["ambiguousPendingWrite"] = max(0, int(out.get("ambiguousPendingWrite") or 0) - 1)
            out["verifiedByReadback"] = True
            msg = "写响应不确定（" + str(status.get("error") or "unknown") + "），但写后回读已确认成功"
            warnings = out.setdefault("warnings", [])
            if msg not in warnings:
                warnings.append(msg)
        else:
            msg = "写响应不确定（" + str(status.get("error") or "unknown") + "）且写后回读未确认成功"
            if msg not in errors:
                errors.insert(0, msg)
    out["ok"] = bool(verified) and not errors
    return out


def _batch_read_material_quantities(client, pairs: list[tuple[int, int]],
                                    timeout_ms: int = 20000) -> dict[str, int]:
    """单次页面调用批量读取金币/道具余额；页面不支持时返回空字典由调用方回退逐项读取。"""
    uniq: list[list[int]] = []
    seen = set()
    for mtype, mid in pairs:
        key = f"{int(mtype)}:{int(mid)}"
        if key in seen:
            continue
        seen.add(key)
        uniq.append([int(mtype), int(mid)])
    if not uniq:
        return {}
    js = f"""() => {{
      const pairs = {json.dumps(uniq)};
      const A = window.AQLib;
      const sc = A && A.ServiceContainer;
      if (!sc) return {{ok: false, error: 'AQLib 未就绪', items: {{}}}};
      const items = {{}};
      const errors = [];
      const svcCache = {{}};
      const getSvc = (name) => {{
        if (!svcCache[name]) svcCache[name] = sc.getService(name);
        return svcCache[name];
      }};
      for (const [mtype, mid] of pairs) {{
        try {{
          const svc = getSvc(mtype === 8 ? 'MoneyService' : 'ItemService');
          const raw = mtype === 8 ? svc.getMoneyByMoneytpye(mid) : svc.getMyItemQuantityById(mid);
          const n = Number(raw);
          if (!Number.isFinite(n)) throw new Error('bad value');
          items[mtype + ':' + mid] = n;
        }} catch (e) {{
          errors.push(mtype + ':' + mid + ':' + String((e && e.message) || e));
        }}
      }}
      return {{ok: errors.length === 0, items: items, errors: errors}};
    }}"""
    try:
        res = client.eval(js)
    except Exception:
        return {}
    if not isinstance(res, dict):
        return {}
    raw_items = res.get("items")
    if not isinstance(raw_items, dict):
        return {}
    out: dict[str, int] = {}
    for key, val in raw_items.items():
        try:
            out[str(key)] = int(val)
        except (TypeError, ValueError):
            continue
    return out


def _read_material_name(client, mtype: int, mid: int, timeout_ms: int = 20000) -> str:
    """读取材料名称并在进程内缓存；静态名称不需要每次写前/写后重复查询。"""
    cache_key = (int(mtype), int(mid))
    if cache_key in _MATERIAL_NAME_CACHE:
        return _MATERIAL_NAME_CACHE[cache_key]
    if int(mtype) == 8:
        service = "MoneyService"
    elif int(mtype) == 4:
        service = "ItemService"
    elif int(mtype) == 24:
        service = "Equipment4PetItemService"
    else:
        raise RuntimeError(f"不支持的材料类型：{mtype}")
    name = ""
    try:
        info = _call_ok(client, service, "getMaterialById", int(mid), timeout_ms=timeout_ms)
        info_value = info.get("value")
        if isinstance(info_value, dict):
            name = str(info_value.get("name") or "")
    except Exception:
        name = ""
    if name:
        _MATERIAL_NAME_CACHE[cache_key] = name
    return name


def read_materials(client, specs, timeout_ms: int = 20000,
                   inventory: list[dict] | None = None) -> tuple[dict[str, int], dict[str, str]]:
    """批量读取材料余额与名称，返回 (balances, names)；键均为 "type:id"。"""
    pairs: list[tuple[int, int]] = []
    seen = set()
    for item in specs or []:
        if isinstance(item, dict):
            mtype, mid = int(item.get("type") or 0), int(item.get("id") or 0)
        else:
            mtype, mid = int(item[0]), int(item[1])
        if mtype not in (4, 8, 24):
            raise RuntimeError(f"不支持的材料类型：{mtype}")
        key = f"{mtype}:{mid}"
        if key in seen:
            continue
        seen.add(key)
        pairs.append((mtype, mid))
    balances: dict[str, int] = {}
    money_pairs = [(t, i) for t, i in pairs if t in (4, 8)]
    if money_pairs:
        batch = _batch_read_material_quantities(client, money_pairs, timeout_ms=timeout_ms)
        for mtype, mid in money_pairs:
            key = f"{mtype}:{mid}"
            if key in batch:
                balances[key] = int(batch[key])
                continue
            service, qty_method = (("MoneyService", "getMoneyByMoneytpye") if mtype == 8
                                   else ("ItemService", "getMyItemQuantityById"))
            res = _call_ok(client, service, qty_method, int(mid), timeout_ms=timeout_ms)
            value = res.get("value")
            if value is None:
                raise RuntimeError(f"无法读取材料 {mtype}:{mid} 余额")
            balances[key] = int(value)
    source_ids = [mid for mtype, mid in pairs if mtype == 24]
    if source_ids:
        items = inventory if inventory is not None else read_source_inventory(
            client, source_ids, timeout_ms=timeout_ms)
        for mid in source_ids:
            balances[f"24:{mid}"] = sum(1 for it in items if int(it.get("defineId") or 0) == int(mid))
    names: dict[str, str] = {}
    for mtype, mid in pairs:
        name = _read_material_name(client, mtype, mid, timeout_ms=timeout_ms)
        if name:
            names[f"{mtype}:{mid}"] = name
    return balances, names


def read_plan_materials(client, materials: list[dict], timeout_ms: int = 20000,
                        inventory: list[dict] | None = None) -> dict[str, int]:
    """按 plan['materials'] 批量读取当前余额，返回 key -> 余额。"""
    specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in (materials or [])]
    balances, _ = read_materials(client, specs, timeout_ms=timeout_ms, inventory=inventory)
    out: dict[str, int] = {}
    for mat in materials or []:
        key = str(mat.get("key") or f"{int(mat.get('type') or 0)}:{int(mat.get('id') or 0)}")
        out[key] = int(balances.get(key) or 0)
    return out


def _svc_request(service: str, method: str, *args, timeout_ms: int = 20000) -> dict:
    return {"action": "call", "service": service, "method": method, "args": list(args),
            "waitFor": "return", "timeoutMs": int(timeout_ms)}


def _xt_request(ext: str, cmd: str, payload: dict | None = None, timeout_ms: int = 20000) -> dict:
    return {"action": "xt", "ext": str(ext or ""), "cmd": str(cmd or ""),
            "payload": dict(payload or {}), "timeoutMs": int(timeout_ms)}


def _call_batch(client, requests: list[dict]) -> list[dict] | None:
    """一次页面调用执行子请求；客户端不支持或任一子请求失败时返回 None 走逐项回退。"""
    fn = getattr(client, "call_batch", None)
    if not callable(fn):
        return None
    try:
        res = fn(requests)
    except Exception:
        return None
    if not isinstance(res, dict) or not res.get("ok"):
        return None
    values = res.get("value")
    if not isinstance(values, list) or len(values) != len(requests):
        return None
    for sub in values:
        if not isinstance(sub, dict) or not sub.get("ok"):
            return None
    return values


def _normalize_batch_material_pairs(specs) -> list[tuple[int, int]] | None:
    pairs: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for item in specs or []:
        if isinstance(item, dict):
            mtype, mid = int(item.get("type") or 0), int(item.get("id") or 0)
        else:
            try:
                mtype, mid = int(item[0]), int(item[1])
            except (TypeError, ValueError, IndexError):
                return None
        if mtype not in (4, 8):
            return None
        key = (mtype, mid)
        if key in seen:
            continue
        seen.add(key)
        pairs.append(key)
    return pairs


def _append_batch_material_requests(requests: list[dict], pairs: list[tuple[int, int]],
                                    timeout_ms: int, include_names: bool) -> dict:
    layout: dict[str, dict] = {"qty": {}, "name": {}}
    for mtype, mid in pairs:
        if mtype == 8:
            requests.append(_svc_request("MoneyService", "getMoneyByMoneytpye", mid,
                                         timeout_ms=timeout_ms))
        else:
            requests.append(_svc_request("ItemService", "getMyItemQuantityById", mid,
                                         timeout_ms=timeout_ms))
        layout["qty"][f"{mtype}:{mid}"] = len(requests) - 1
    if include_names:
        for mtype, mid in pairs:
            if (mtype, mid) in _MATERIAL_NAME_CACHE:
                continue
            svc = "MoneyService" if mtype == 8 else "ItemService"
            requests.append(_svc_request(svc, "getMaterialById", mid, timeout_ms=timeout_ms))
            layout["name"][f"{mtype}:{mid}"] = len(requests) - 1
    return layout


def _parse_batch_material_values(values: list[dict], pairs: list[tuple[int, int]],
                                 layout: dict) -> tuple[dict[str, int], dict[str, str]] | None:
    balances: dict[str, int] = {}
    names: dict[str, str] = {}
    for mtype, mid in pairs:
        key = f"{mtype}:{mid}"
        try:
            raw = values[layout["qty"][key]].get("value")
            if raw is None:
                return None
            balances[key] = int(raw)
        except (KeyError, TypeError, ValueError):
            return None
    for mtype, mid in pairs:
        key = f"{mtype}:{mid}"
        name = _MATERIAL_NAME_CACHE.get((mtype, mid), "")
        if not name and key in layout["name"]:
            raw_info = values[layout["name"][key]].get("value")
            if isinstance(raw_info, dict):
                name = str(raw_info.get("name") or "")
                if name:
                    _MATERIAL_NAME_CACHE[(mtype, mid)] = name
        if name:
            names[key] = name
    return balances, names


def _batch_read_pet_state(client, pet_id: int, specs=None, timeout_ms: int = 20000,
                          *, include_gold: bool = False, include_diamond: bool = False,
                          include_talent_dtc: bool = False,
                          include_names: bool = True) -> dict | None:
    """组合读取精灵、金币/钻石、道具余额、材料名与天赋次数；不支持时返回 None。"""
    pairs = _normalize_batch_material_pairs(specs or [])
    if pairs is None:
        return None
    requests = [_svc_request("PetDataService", "getMyPetByPetId", int(pet_id),
                             timeout_ms=timeout_ms)]
    gold_at = diamond_at = dtc_at = None
    if include_gold:
        requests.append(_svc_request("MoneyService", "getMoneyByMoneytpye", 1,
                                     timeout_ms=timeout_ms))
        gold_at = len(requests) - 1
    if include_diamond:
        requests.append(_svc_request("MoneyService", "getMoneyByMoneytpye", 2,
                                     timeout_ms=timeout_ms))
        diamond_at = len(requests) - 1
    layout = _append_batch_material_requests(requests, pairs, timeout_ms, include_names)
    if include_talent_dtc:
        requests.append(_xt_request(TALENT_EXT, TALENT_INFO_CMD, {}, timeout_ms=timeout_ms))
        dtc_at = len(requests) - 1
    values = _call_batch(client, requests)
    if values is None:
        return None
    pet = values[0].get("value")
    if pet is not None and not isinstance(pet, dict):
        return None
    parsed = _parse_batch_material_values(values, pairs, layout)
    if parsed is None:
        return None
    balances, names = parsed
    out = {"pet": pet, "balances": balances, "names": names}
    if include_gold:
        raw_gold = values[gold_at].get("value")
        if raw_gold is None:
            return None
        try:
            out["gold"] = int(raw_gold)
        except (TypeError, ValueError):
            return None
    if include_diamond:
        raw_diamond = values[diamond_at].get("value")
        if raw_diamond is None:
            return None
        try:
            out["diamond"] = int(raw_diamond)
        except (TypeError, ValueError):
            return None
    if include_talent_dtc:
        params = values[dtc_at].get("value")
        if not isinstance(params, dict) or "dtc" not in params:
            return None
        try:
            out["talentDtc"] = int(params["dtc"])
        except (TypeError, ValueError):
            return None
    return out


def _plan_balances_from_map(balances: dict[str, int], materials: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for mat in materials or []:
        key = str(mat.get("key") or f"{int(mat.get('type') or 0)}:{int(mat.get('id') or 0)}")
        out[key] = int((balances or {}).get(key) or 0)
    return out


def _batch_read_pet_after(client, pet_id: int, materials: list[dict], timeout_ms: int = 20000):
    """写入后组合读取精灵与计划材料余额；客户端不支持/类型不合适时返回 None。"""
    specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in (materials or [])]
    bundle = _batch_read_pet_state(client, pet_id, specs, timeout_ms=timeout_ms,
                                   include_names=False)
    if bundle is None:
        return None
    if bundle["pet"] is None:
        return None
    return bundle["pet"], _plan_balances_from_map(bundle["balances"], materials)


def read_source_inventory(client, define_ids: list[int], timeout_ms: int = 20000) -> list[dict]:
    """按源兽 defineId 过滤读取源兽背包，避免接口桥接侧数组截断。"""
    ids = sorted({int(x) for x in define_ids})
    js = f"""() => {{
      const arr = AQLib.ServiceContainer.getService('Equipment4PetService').getAllEquipmentArr() || [];
      const ids = new Set({json.dumps(ids)});
      return arr.filter(e => ids.has(Number(e.defineId))).map(e => ({{
        id: Number(e.id), defineId: Number(e.defineId), level: Number(e.level)
      }}));
    }}"""
    res = client.eval(js)
    if not isinstance(res, list):
        raise RuntimeError(f"读取源兽背包失败：{res}")
    return [{
        "id": int(it.get("id") or 0),
        "defineId": int(it.get("defineId") or 0),
        "level": int(it.get("level") or 0),
    } for it in res if isinstance(it, dict)]


def parse_proficient_cost_strings(raw_materials) -> list[tuple[int, int, int]]:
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
            raise ValueError(f"专精养成消耗格式异常：{s}")
        out.append((int(parts[0]), int(parts[1]), int(parts[2])))
    return out


def call_xt(client, ext: str | None, cmd: str, payload: dict, timeout_ms: int = 20000) -> dict:
    """通过页面 SocketClient 发送一条 XT 请求并等待同 cmd 的响应（只读调用）。"""
    res = _call_xt_raw(client, ext, cmd, payload, timeout_ms)
    if not isinstance(res, dict) or not res.get("ok"):
        detail = res.get("error") if isinstance(res, dict) else str(res)
        raise RuntimeError(f"XT {cmd} 调用失败：{detail}")
    return res.get("params") or {}


def _r_int_value(resp: dict) -> int | None:
    raw = resp.get("r") if isinstance(resp, dict) else None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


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
