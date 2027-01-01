#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精灵契约兽（召唤师/契约兽）绑定与解绑接口包装（PJXExtension）。

协议来源：
- `PJXExtension` `2_1_19` makeContract：`{serid: 召唤师实例id, sedid: 契约兽实例id, ud: false, p: "-1#-1"}`
- `PJXExtension` `2_1_28` 金币放入契约材料：`{si: 召唤师实例id, ti: 契约兽实例id, mi: 1|2}`（仅 `ud=false` 金币路线；绝不调用钻石放入材料 `2_1_22`）
- `PJXExtension` `2_1_20` cancelContract：`{serid: 召唤师实例id, sedid: 契约兽实例id, ud: false}`
- `PJXExtension` `2_1_24` cancelUnavailableContract：`{serid: 召唤师实例id, sedid: 契约兽实例id}`（契约效果失效或等级不足时客户端走此命令）
- `PJXExtension` `2_1_23` getSummonInfo：读取历史上是否契约过（hasMakeOnce）及已放入材料标志；
  客户端错误码 33/51..60 覆盖助阵不可修改、不能订立、材料/等级不足、解除失败等。
- 绑定只走金币路线：按 `BattleConfig.getSummonDefine.price` 扣除已放入材料的金币价后校验金币余额；
  金币不足直接阻断，不自动用钻石补齐（`ud` 恒为 false）。

功能：
- `--op info`：读取背包+仓库精灵的契约关系（summonerId/summonedId），输出当前配对清单；
- `--op bind`：只读预览绑定计划；显式 `--apply --user-said <用户原话>` 才按客户端顺序先发送缺失材料的
  `2_1_28` 金币材料命令，再发送 `2_1_19`；任一请求失败立即停，不重试；
- `--op unbind`：只读预览解绑计划；显式 `--apply --user-said <用户原话>` 才发送 `2_1_20` 或失效契约专用 `2_1_24`；
- 只读预检官方 `BattleConfig.getSummonDefine(召唤师raceId, 契约兽raceId)` 组合与方向、
  等级 >= 50、双方未被其他精灵占用、已绑定/未绑定状态；
- 写前重读状态，写后重读背包/仓库核对双方 `summonedId/summonerId` 是否互相指向，失败立即停不重试；
- 结果只写仓库外 JSON，不写入仓库。`--offline` 可只用拥有缓存做本地预检（不验证官方组合）。

用法：
  python3 scripts/aoqi-contract.py --op info --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-contract.py --op bind --summoner-id 1001 --summoned-id 1002 --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-contract.py --op bind --summoner-id 1001 --summoned-id 1002 --apply --user-said "绑定契约"
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_contract", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
DEFAULT_OWNED = os.path.join(os.path.dirname(HERE), "..", "aoqi-owned.json")
DEFAULT_OUT = os.path.join(os.path.dirname(HERE), "..", "aoqi-contract.json")

EXT_NAME = "PJXExtension"
CMD_BIND = "2_1_19"
CMD_UNBIND = "2_1_20"
CMD_UNBIND_UNAVAILABLE = "2_1_24"
CMD_GET_INFO = "2_1_23"
CMD_PUT_MATERIAL_GOLD = "2_1_28"
COMMANDS = {"info": CMD_GET_INFO, "bind": CMD_BIND, "unbind": CMD_UNBIND}
MIN_CONTRACT_LEVEL = 50
SUMMON_ERRORS = {
    33: "助阵精灵无法修改契约兽",
    51: "不能订立契约",
    52: "已拥有契约宠",
    53: "已拥有召唤师",
    54: "材料不足",
    55: "精灵等级不足",
    56: "钻石不足",
    57: "解除契约失败",
    58: "已经放入材料",
    59: "订立契约失败",
    60: "无法解除契约",
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_contract", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_state_js(timeout_ms: int = 10000) -> str:
    return f"""(() => {{
  const A = window.AQLib;
  const timeoutMs = {max(1, int(timeout_ms))};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const SC = A && (A.ServiceContainer || A.ServiceCenter || window.ServiceContainer || window.ServiceCenter);
  if (!A || !SC) return Promise.resolve({{ ok: false, error: 'AQLib/ServiceContainer 未就绪' }});
  return (async () => {{
    const deadline = Date.now() + Math.max(timeoutMs, 12000);
    let pd = null;
    while (Date.now() < deadline) {{
      try {{
        const svc = SC.getService('PetDataService');
        if (svc && Array.isArray(svc.getMyPets(0, false))) {{ pd = svc; break; }}
      }} catch (e) {{}}
      await sleep(200);
    }}
    if (!pd) return {{ ok: false, error: 'PetDataService 未就绪' }};
    const out = {{ ok: true, pets: [], errs: [], packCount: 0, warehouseCount: 0 }};
    const seen = {{}};
    function add(p, bag) {{
      if (!p) return;
      const id = Number(p.id), raceId = Number(p.raceId);
      if (!id || !raceId) return;
      const key = String(id);
      if (seen[key]) return;
      seen[key] = 1;
      const rec = {{
        id, raceId,
        name: String(p.name || ''),
        level: Number(p.level) || 0,
        bag: String(bag || ''),
      }};
      const sm = Number(p._summonerId ?? p.summonerId ?? 0) || 0;
      const smr = Number(p._summonerRaceId ?? p.summonerRaceId ?? 0) || 0;
      const sd = Number(p._summonedId ?? p.summonedId ?? p._summonedPetId ?? p.summonedPetId ?? 0) || 0;
      if (sm > 0) rec.summonerId = sm;
      if (smr > 0) rec.summonerRaceId = smr;
      if (sd > 0) rec.summonedId = sd;
      out.pets.push(rec);
    }}
    try {{
      const pack = pd.getMyPets(0, false) || [];
      out.packCount = pack.length;
      pack.forEach((p) => add(p, 'pack'));
    }} catch (e) {{ out.errs.push('pack: ' + String(e && e.message || e)); }}
    try {{
      const ws = SC.getService('PetWarehouseService');
      if (ws && ws.viewAllPetInWarehouse) {{
        await new Promise((resolve) => {{
          let done = false;
          const finish = () => {{ if (done) return; done = true; clearTimeout(timer); resolve(); }};
          const timer = setTimeout(() => {{ out.errs.push('warehouse: timeout'); finish(); }}, 8000);
          try {{
            ws.viewAllPetInWarehouse((list) => {{
              const arr = Array.isArray(list) ? list : [];
              out.warehouseCount = arr.length;
              arr.forEach((p) => add(p, 'warehouse'));
              finish();
            }});
          }} catch (e) {{ out.errs.push('warehouse: ' + String(e && e.message || e)); finish(); }}
        }});
      }}
    }} catch (e) {{ out.errs.push('warehouse svc: ' + String(e && e.message || e)); }}
    try {{
      const ms = SC.getService('MoneyService');
      if (ms && ms.getMoneyByMoneytpye) {{
        const v = Number(ms.getMoneyByMoneytpye(1));
        out.gold = Number.isFinite(v) ? v : null;
      }}
    }} catch (e) {{ out.errs.push('money: ' + String(e && e.message || e)); }}
    try {{
      const sock = A.SocketClient && A.SocketClient.instance;
      if (!sock) {{
        out.summonInfoError = 'SocketClient 未就绪';
      }} else {{
        const resp = await new Promise((resolve) => {{
          let done = false;
          const finish = (v) => {{ if (done) return; done = true; try {{ sock.removeEventListener('2_1_23', on); }} catch (e) {{}} clearTimeout(timer); resolve(v); }};
          const on = (e) => finish((e && e.params) ? e.params : e);
          const timer = setTimeout(() => finish({{ __timeout: true }}), 6000);
          try {{
            sock.addEventListener('2_1_23', on);
            sock.sendXtMessage('PJXExtension', '2_1_23', {{}});
          }} catch (err) {{ finish({{ __error: String(err && err.message || err) }}); }}
        }});
        if (resp && resp.__timeout) out.summonInfoError = 'timeout';
        else if (resp && resp.__error) out.summonInfoError = String(resp.__error);
        else if (resp && resp.info && Array.isArray(resp.info.list)) {{
          out.summonInfo = {{
            list: resp.info.list.map((x) => ({{
              srri: Number(x && x.srri) || 0,
              tri: Number(x && x.tri) || 0,
              ps: Array.isArray(x && x.ps) ? [!!x.ps[0], !!x.ps[1]] : [false, false],
              hmo: !!(x && x.hmo),
            }})),
            wwc: resp.info.wwc === undefined ? null : resp.info.wwc,
            ct: resp.ct === undefined ? null : resp.ct,
            r: resp.r === undefined ? null : resp.r,
          }};
        }} else {{
          out.summonInfoError = '响应缺少 info.list: ' + JSON.stringify(resp);
        }}
      }}
    }} catch (e) {{ out.summonInfoError = String(e && e.message || e); }}
    out.ok = out.pets.length > 0 || out.errs.length === 0;
    return out;
  }})();
}})()"""


def build_pair_js(summoner_race_id: int, summoned_race_id: int) -> str:
    a = int(summoner_race_id)
    b = int(summoned_race_id)
    return f"""(() => {{
  const A = window.AQLib;
  const SC = A && (A.ServiceContainer || A.ServiceCenter || window.ServiceContainer || window.ServiceCenter);
  if (!A || !SC) return {{ ok: false, error: 'AQLib/ServiceContainer 未就绪' }};
  const pick = (...vals) => {{
    for (const v of vals) if (v !== undefined && v !== null && v !== '') return v;
    return null;
  }};
  const num = (...vals) => {{
    const v = pick(...vals);
    if (v === null) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }};
  const readDef = (bc, sa, sb) => {{
    try {{
      const d = bc.getSummonDefine(sa, sb);
      if (!d) return null;
      return {{
        summonerTeamId: pick(d.summonerTeamId, d._summonerTeamId),
        summonedPetTeamId: pick(d.summonedPetTeamId, d._summonedPetTeamId),
        isShow: d.isShow === undefined ? null : !!d.isShow,
        isOnline: d.isOnline === undefined ? null : !!d.isOnline,
        price: num(d.price, d._price),
        material1PriceGold: num(d.material1PriceGold, d._material1PriceGold),
        material2PriceGold: num(d.material2PriceGold, d._material2PriceGold),
        material1Price: num(d.material1Price, d._material1Price),
        material2Price: num(d.material2Price, d._material2Price),
        totalPrice: num(d.totalPrice, d._totalPrice),
      }};
    }} catch (e) {{ return null; }}
  }};
  try {{
    const bc = SC.getService('BattleConfig');
    if (!bc || !bc.getSummonDefine) return {{ ok: false, error: 'BattleConfig 未就绪' }};
    const def = readDef(bc, {a}, {b});
    const reverse = readDef(bc, {b}, {a});
    return {{ ok: true, summonerRaceId: {a}, summonedRaceId: {b}, defined: !!def, def, reverseDefined: !!reverse }};
  }} catch (e) {{
    return {{ ok: false, error: String(e && e.message || e) }};
  }}
}})()"""


def build_write_js(cmd: str, payload: dict[str, Any], wait_ms: int = 10000) -> str:
    cmd_js = json.dumps(cmd, ensure_ascii=False)
    ext_js = json.dumps(EXT_NAME, ensure_ascii=False)
    payload_js = json.dumps(payload, ensure_ascii=False)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  const ext = {ext_js};
  const payload = {payload_js};
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(ext, cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def load_owned_state(path: str) -> dict[str, Any]:
    try:
        data = WRITE_UTILS.load_json_file(path, label="拥有精灵缓存")
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    pets = data.get("pets") if isinstance(data, dict) else data
    if not isinstance(pets, list):
        raise ValueError(f"拥有缓存没有 pets 列表：{path}")
    out: list[dict[str, Any]] = []
    for index, p in enumerate(pets):
        if not isinstance(p, dict):
            raise ValueError(f"拥有缓存 pets 第 {index} 项必须是对象：{path}")
        try:
            pid = int(p.get("id") or p.get("petId") or 0)
            rid = int(p.get("raceId") or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"拥有缓存 pets 第 {index} 项 id/raceId 非法：{path}") from exc
        if not pid or not rid:
            raise ValueError(f"拥有缓存 pets 第 {index} 项缺少 id/raceId：{path}")
        rec: dict[str, Any] = {
            "id": pid, "raceId": rid, "name": str(p.get("name") or ""),
            "level": int(p.get("level") or 0),
            "bag": str(p.get("bag") or "pack"),
        }
        sm = int(p.get("summonerId") or p.get("_summonerId") or 0)
        smr = int(p.get("summonerRaceId") or p.get("_summonerRaceId") or 0)
        sd = int(p.get("summonedId") or p.get("_summonedId") or p.get("summonedPetId") or 0)
        if sm > 0:
            rec["summonerId"] = sm
            if smr > 0:
                rec["summonerRaceId"] = smr
        if sd > 0:
            rec["summonedId"] = sd
        out.append(rec)
    return {"ok": True, "pets": out, "errs": [],
            "packCount": sum(1 for p in out if p["bag"] != "warehouse"),
            "warehouseCount": sum(1 for p in out if p["bag"] == "warehouse"),
            "gold": None, "summonInfo": None, "summonInfoError": "offline", "source": "offline"}


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        err = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取契约状态失败：{err or raw!r}")
    raw_pets = raw.get("pets")
    if not isinstance(raw_pets, list):
        raise RuntimeError("读取契约状态失败：缺少 pets 列表")
    pets = []
    for index, p in enumerate(raw_pets):
        if not isinstance(p, dict):
            raise RuntimeError(f"读取契约状态失败：pets 第 {index} 项必须是对象")
        try:
            pid, rid = int(p.get("id") or 0), int(p.get("raceId") or 0)
        except Exception as exc:
            raise RuntimeError(f"读取契约状态失败：pets 第 {index} 项 id/raceId 非法") from exc
        if not pid or not rid:
            raise RuntimeError(f"读取契约状态失败：pets 第 {index} 项缺少 id/raceId")
        rec = {
            "id": pid, "raceId": rid, "name": str(p.get("name") or ""),
            "level": int(p.get("level") or 0), "bag": str(p.get("bag") or ""),
        }
        sm = int(p.get("summonerId") or 0)
        smr = int(p.get("summonerRaceId") or 0)
        sd = int(p.get("summonedId") or 0)
        if sm > 0:
            rec["summonerId"] = sm
            if smr > 0:
                rec["summonerRaceId"] = smr
        if sd > 0:
            rec["summonedId"] = sd
        pets.append(rec)
    gold_raw = raw.get("gold")
    try:
        gold = int(gold_raw) if gold_raw is not None else None
    except Exception:
        gold = None
    summon_info = None
    si_raw = raw.get("summonInfo")
    if isinstance(si_raw, dict):
        items = []
        for item in si_raw.get("list") or []:
            if not isinstance(item, dict):
                continue
            try:
                srri = int(item.get("srri") or 0)
                tri = int(item.get("tri") or 0)
            except Exception:
                continue
            ps = item.get("ps") if isinstance(item.get("ps"), list) else []
            items.append({
                "srri": srri, "tri": tri,
                "putMaterial1": bool(ps[0]) if len(ps) > 0 else False,
                "putMaterial2": bool(ps[1]) if len(ps) > 1 else False,
                "hasMakeOnce": bool(item.get("hmo")),
            })
        summon_info = {
            "list": items,
            "wwc": si_raw.get("wwc"),
            "ct": si_raw.get("ct"),
        }
    return {
        "ok": True, "pets": pets, "errs": list(raw.get("errs") or []),
        "packCount": int(raw.get("packCount") or 0), "warehouseCount": int(raw.get("warehouseCount") or 0),
        "gold": gold, "summonInfo": summon_info,
        "summonInfoError": raw.get("summonInfoError"),
    }


def pet_by_id(state: dict[str, Any], pet_id: int) -> dict[str, Any] | None:
    for p in state.get("pets") or []:
        if int(p.get("id") or 0) == int(pet_id):
            return p
    return None


def extract_contracts(state: dict[str, Any]) -> list[dict[str, Any]]:
    pets = state.get("pets") or []
    by_id = {int(p["id"]): p for p in pets}
    contracts = []
    seen: set[tuple[int, int]] = set()
    for p in pets:
        sid = int(p.get("id") or 0)
        tid = int(p.get("summonedId") or 0)
        if not sid or not tid:
            continue
        target = by_id.get(tid)
        if not target:
            continue
        key = (sid, tid)
        if key in seen:
            continue
        seen.add(key)
        contracts.append({
            "summonerId": sid, "summonerRaceId": int(p.get("raceId") or 0),
            "summonerName": p.get("name") or "", "summonerLevel": int(p.get("level") or 0),
            "summonerBag": p.get("bag") or "",
            "summonedId": tid, "summonedRaceId": int(target.get("raceId") or 0),
            "summonedName": target.get("name") or "", "summonedLevel": int(target.get("level") or 0),
            "summonedBag": target.get("bag") or "",
            "mutual": int(target.get("summonerId") or 0) == sid,
        })
    # 反向侧（summoned.summonerId 有值但 summoner.summonedId 缺失）也列出，便于发现异常/仓库省略字段
    for p in pets:
        tid = int(p.get("id") or 0)
        sid = int(p.get("summonerId") or 0)
        if not sid or not tid or (sid, tid) in seen:
            continue
        source = by_id.get(sid)
        contracts.append({
            "summonerId": sid, "summonerRaceId": int((source or {}).get("raceId") or 0),
            "summonerName": (source or {}).get("name") or "", "summonerLevel": int((source or {}).get("level") or 0),
            "summonerBag": (source or {}).get("bag") or "",
            "summonedId": tid, "summonedRaceId": int(p.get("raceId") or 0),
            "summonedName": p.get("name") or "", "summonedLevel": int(p.get("level") or 0),
            "summonedBag": p.get("bag") or "",
            "mutual": False, "onlySummonedSide": True,
        })
    return contracts


def pair_status(state: dict[str, Any], summoner_id: int, summoned_id: int) -> dict[str, Any]:
    s = pet_by_id(state, summoner_id)
    t = pet_by_id(state, summoned_id)
    if not s or not t:
        return {
            "summonerFound": bool(s), "summonedFound": bool(t),
            "summonerPointsToSummoned": bool(s and int(s.get("summonedId") or 0) == summoned_id),
            "summonedPointsToSummoner": bool(t and int(t.get("summonerId") or 0) == summoner_id),
            "bound": False,
        }
    sm_ok = int(s.get("summonedId") or 0) == summoned_id
    tm_ok = int(t.get("summonerId") or 0) == summoner_id
    return {
        "summonerFound": True, "summonedFound": True,
        "summonerPointsToSummoned": sm_ok,
        "summonedPointsToSummoner": tm_ok,
        "bound": sm_ok and tm_ok,
        "partiallyBound": (sm_ok or tm_ok) and not (sm_ok and tm_ok),
    }


def _as_int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def contract_terms(state: dict[str, Any], pair: dict[str, Any] | None) -> dict[str, Any] | None:
    """按官方配置和 2_1_23 信息计算金币契约材料缺失项与金币价格（不含钻石路线）。"""
    if not isinstance(pair, dict) or not pair.get("ok") or not pair.get("defined"):
        return None
    defn = pair.get("def") or {}
    price = _as_int_or_none(defn.get("price"))
    if price is None:
        return {"error": "契约组合配置缺少 price，无法计算金币价格"}
    srri = _as_int_or_none(defn.get("summonerTeamId"))
    tri = _as_int_or_none(defn.get("summonedPetTeamId"))
    mat1_gold = _as_int_or_none(defn.get("material1PriceGold"))
    mat2_gold = _as_int_or_none(defn.get("material2PriceGold"))
    mat1_gold = mat1_gold if mat1_gold is not None else 0
    mat2_gold = mat2_gold if mat2_gold is not None else 0
    info = None
    si = state.get("summonInfo")
    if isinstance(si, dict):
        for item in si.get("list") or []:
            if not isinstance(item, dict):
                continue
            if srri is not None and tri is not None and item.get("srri") == srri and item.get("tri") == tri:
                info = item
                break
    has_make_once = bool(info and info.get("hasMakeOnce"))
    put1 = bool(info and info.get("putMaterial1"))
    put2 = bool(info and info.get("putMaterial2"))
    if has_make_once:
        gold_price = 0
        missing_materials: list[int] = []
    else:
        missing_materials = []
        if not put1:
            missing_materials.append(1)
        if not put2:
            missing_materials.append(2)
        gold_price = max(0, price - (0 if put1 else mat1_gold) - (0 if put2 else mat2_gold))
    return {
        "price": price,
        "material1PriceGold": mat1_gold,
        "material2PriceGold": mat2_gold,
        "hasMakeOnce": has_make_once,
        "putMaterial1": put1,
        "putMaterial2": put2,
        "missingMaterials": missing_materials,
        "goldPrice": gold_price,
        "goldBefore": state.get("gold"),
    }


def validate_pets(state: dict[str, Any], summoner_id: int, summoned_id: int, op: str,
                  pair: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    s = pet_by_id(state, summoner_id)
    t = pet_by_id(state, summoned_id)
    if not s:
        errors.append(f"找不到召唤师实例 id={summoner_id}（背包+仓库均无）")
    if not t:
        errors.append(f"找不到契约兽实例 id={summoned_id}（背包+仓库均无）")
    if summoner_id == summoned_id:
        errors.append("召唤师实例与契约兽实例不能相同")
    if s and t:
        if s.get("raceId") == t.get("raceId"):
            errors.append("同一 raceId 的精灵不能作为契约双方（需不同 raceId）")
    if op == "bind" and not errors:
        assert s and t
        if int(s.get("level") or 0) < MIN_CONTRACT_LEVEL:
            errors.append(f"召唤师等级 {s.get('level')} < {MIN_CONTRACT_LEVEL}，无法订立契约")
        if int(t.get("level") or 0) < MIN_CONTRACT_LEVEL:
            errors.append(f"契约兽等级 {t.get('level')} < {MIN_CONTRACT_LEVEL}，无法订立契约")
        if pair is None:
            errors.append("未取得官方 BattleConfig 契约组合配置，无法校验配对（请勿离线执行写操作）")
        elif not pair.get("ok"):
            errors.append(f"校验契约组合失败：{pair.get('error') or '未知错误'}")
        elif not pair.get("defined"):
            if pair.get("reverseDefined"):
                errors.append("契约方向写反：按官方组合应把 --summoner-id 与 --summoned-id 对调")
            else:
                errors.append("官方 BattleConfig 未定义该召唤师 raceId + 契约兽 raceId 组合")
        else:
            if state.get("summonInfoError"):
                errors.append(f"读取契约信息 2_1_23 失败（{state.get('summonInfoError')}），无法确认是否已契约及材料状态")
            else:
                terms = contract_terms(state, pair)
                if terms is None or terms.get("error"):
                    errors.append(f"无法计算契约金币费用：{(terms or {}).get('error') or '配置缺失'}")
                else:
                    need_gold = int(terms.get("goldPrice") or 0)
                    gold = state.get("gold")
                    if need_gold > 0:
                        if gold is None:
                            errors.append("未读取到金币余额，禁止自动用钻石支付契约费用")
                        elif int(gold) < need_gold:
                            errors.append(
                                f"金币不足：需要 {need_gold}，当前 {gold}；不会自动用钻石补齐"
                            )
        cur = pair_status(state, summoner_id, summoned_id)
        if cur.get("bound") or cur.get("partiallyBound"):
            errors.append("双方已经处于契约关系，无需重复绑定")
        s_busy = int(s.get("summonedId") or 0)
        if s_busy and s_busy != summoned_id:
            other = pet_by_id(state, s_busy)
            errors.append(f"召唤师已契约其他精灵 id={s_busy}" + (f"（{other.get('name')}）" if other else ""))
        t_owner = int(t.get("summonerId") or 0)
        if t_owner and t_owner != summoner_id:
            other = pet_by_id(state, t_owner)
            errors.append(f"契约兽已被其他召唤师契约 id={t_owner}" + (f"（{other.get('name')}）" if other else ""))
        if int(t.get("summonedId") or 0):
            errors.append("目标契约兽自身已作为召唤师绑定了其他契约兽，不能同时作为契约兽")
    if op == "unbind" and not errors:
        if pair is None:
            errors.append("未取得官方 BattleConfig 契约组合配置，无法判断解绑命令（请勿离线执行写操作）")
        elif not pair.get("ok"):
            errors.append(f"校验契约组合失败：{pair.get('error') or '未知错误'}")
        cur = pair_status(state, summoner_id, summoned_id)
        if not cur.get("bound") and not cur.get("partiallyBound"):
            errors.append("双方当前未绑定契约，无需解绑")
    return errors


def make_plan(op: str, state: dict[str, Any], summoner_id: int | None, summoned_id: int | None,
              pair: dict[str, Any] | None = None) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": op, "command": COMMANDS.get(op), "summonerId": summoner_id, "summonedId": summoned_id,
        "allowed": False, "blockedReasons": [], "needsWrite": False, "request": None,
        "preRequests": [], "contractTerms": None, "gold": state.get("gold"),
    }
    if op == "info":
        plan["allowed"] = True
        return plan
    if summoner_id is None or summoned_id is None:
        plan["blockedReasons"] = ["--op bind/unbind 必须同时提供 --summoner-id 与 --summoned-id"]
        return plan
    errors = validate_pets(state, int(summoner_id), int(summoned_id), op, pair)
    s = pet_by_id(state, int(summoner_id))
    t = pet_by_id(state, int(summoned_id))
    plan["summoner"] = s
    plan["summoned"] = t
    plan["pair"] = pair
    plan["contractTerms"] = contract_terms(state, pair)
    plan["currentRelation"] = pair_status(state, int(summoner_id), int(summoned_id))
    plan["blockedReasons"] = errors
    plan["allowed"] = not errors
    if op == "bind":
        cmd = CMD_BIND
        payload = {"serid": int(summoner_id), "sedid": int(summoned_id), "ud": False, "p": "-1#-1"}
        terms = plan["contractTerms"]
        if isinstance(terms, dict) and not terms.get("error"):
            if not terms.get("hasMakeOnce"):
                for material_idx in terms.get("missingMaterials") or []:
                    plan["preRequests"].append({
                        "type": "xt", "ext": EXT_NAME, "cmd": CMD_PUT_MATERIAL_GOLD,
                        "payload": {"si": int(summoner_id), "ti": int(summoned_id), "mi": int(material_idx)},
                    })
    else:
        pair_defined = bool(pair and pair.get("ok") and pair.get("defined"))
        levels_ok = bool(s and t and int(s.get("level") or 0) >= MIN_CONTRACT_LEVEL
                         and int(t.get("level") or 0) >= MIN_CONTRACT_LEVEL)
        if pair_defined and levels_ok:
            cmd = CMD_UNBIND
            payload = {"serid": int(summoner_id), "sedid": int(summoned_id), "ud": False}
        else:
            cmd = CMD_UNBIND_UNAVAILABLE
            payload = {"serid": int(summoner_id), "sedid": int(summoned_id)}
    plan["command"] = cmd
    plan["request"] = {"type": "xt", "ext": EXT_NAME, "cmd": cmd, "payload": payload}
    plan["needsWrite"] = plan["allowed"]
    return plan


def classify_write_response(resp: Any) -> dict[str, Any]:
    # 契约命令历史兼容 r=0 / 缺失 r，仍在共享分类器中显式声明。
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)


def write_response_ok(resp: Any) -> tuple[bool, str | None]:
    status = classify_write_response(resp)
    if status["ok"]:
        return True, None

    def _r_text(r: Any) -> str:
        try:
            code = int(r)
        except Exception:
            return f"服务器返回失败 r={r!r}"
        return SUMMON_ERRORS.get(code, f"服务器返回失败 r={code}")

    return False, WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", r_formatter=_r_text,
    )


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    contracts = extract_contracts(state)
    records = []
    si = state.get("summonInfo")
    if isinstance(si, dict):
        for item in si.get("list") or []:
            if isinstance(item, dict):
                records.append({
                    "summonerTeamId": int(item.get("srri") or 0),
                    "summonedPetTeamId": int(item.get("tri") or 0),
                    "hasMakeOnce": bool(item.get("hasMakeOnce")),
                    "putMaterial1": bool(item.get("putMaterial1")),
                    "putMaterial2": bool(item.get("putMaterial2")),
                })
    return {
        "petCount": len(state.get("pets") or []),
        "packCount": state.get("packCount", 0),
        "warehouseCount": state.get("warehouseCount", 0),
        "gold": state.get("gold"),
        "summonInfoError": state.get("summonInfoError"),
        "contractRecords": records,
        "contractCount": len(contracts),
        "contracts": contracts,
        "errors": list(state.get("errs") or []),
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="精灵契约兽绑定/解绑接口包装（只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=list(COMMANDS), default="info", help="info / bind / unbind")
    ap.add_argument("--summoner-id", type=int, help="召唤师精灵实例 id（bind/unbind 必填）")
    ap.add_argument("--summoned-id", type=int, help="契约兽精灵实例 id（bind/unbind 必填）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--offline", action="store_true", help="只用拥有缓存做本地预检（不连接游戏，不校验官方组合）")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help=f"离线拥有缓存（默认 {DEFAULT_OWNED}）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=10000, help="等待接口回包毫秒数（默认 10000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.op in ("bind", "unbind") and (args.summoner_id is None or args.summoned_id is None):
        print(f"错误：--op {args.op} 必须提供 --summoner-id 与 --summoned-id", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-contract/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "stateBefore": None,
        "preWriteResponses": [],
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            state = load_owned_state(args.owned)
            raw_state = None
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            state = normalize_state(raw_state)

        before_summary = summarize_state(state)
        result["stateBefore"] = before_summary

        pair = None
        if args.op in ("bind", "unbind") and not args.offline:
            s = pet_by_id(state, int(args.summoner_id or 0))
            t = pet_by_id(state, int(args.summoned_id or 0))
            if s and t:
                t0 = time.time()
                pair = client.eval(build_pair_js(int(s["raceId"]), int(t["raceId"])))
                timings["pairSec"] = round(time.time() - t0, 2)
            else:
                pair = {"ok": False, "error": "实例不在当前背包/仓库，无法读取 raceId"}
        plan = make_plan(args.op, state, args.summoner_id, args.summoned_id, pair)
        result["plan"] = plan
        result["command"] = plan.get("command") or COMMANDS[args.op]

        if args.op == "info":
            result["ok"] = True
            result["summary"] = before_summary
        elif not plan["allowed"]:
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan["request"]}
        else:
            pre_failed = False
            for pre in plan.get("preRequests") or []:
                t0 = time.time()
                pre_resp = client.eval(build_write_js(pre["cmd"], pre["payload"], args.wait_ms))
                timings.setdefault("preWriteSec", 0.0)
                timings["preWriteSec"] = round(timings["preWriteSec"] + time.time() - t0, 2)
                result["preWriteResponses"].append(pre_resp)
                result["writeAttempted"] += 1
                pre_status = classify_write_response(pre_resp)
                if pre_status["ok"]:
                    result["writeOk"] += 1
                elif pre_status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                ok_pre, err_pre = write_response_ok(pre_resp)
                if not ok_pre:
                    result["errors"].append(f"材料准备命令 {pre['cmd']} 失败：{err_pre or '未知错误'}")
                    pre_failed = True
                    break
            if pre_failed:
                result["ok"] = False
            else:
                t0 = time.time()
                resp = client.eval(build_write_js(plan["request"]["cmd"], plan["request"]["payload"], args.wait_ms))
                timings["writeSec"] = round(time.time() - t0, 2)
                result["writeResponse"] = resp
                result["writeAttempted"] += 1
                write_status = classify_write_response(resp)
                if write_status["ok"]:
                    result["writeOk"] += 1
                elif write_status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                ok_write, err = write_response_ok(resp)
                if not ok_write and not write_status["ambiguous"]:
                    result["errors"].append(err or "写请求失败")
                    result["ok"] = False
                else:
                    result["applied"] = True
                    result["payload"] = plan["request"]["payload"]
                    t0 = time.time()
                    state_after_raw = client.eval(build_state_js(args.wait_ms))
                    timings["stateAfterSec"] = round(time.time() - t0, 2)
                    state_after = normalize_state(state_after_raw)
                    result["stateAfter"] = summarize_state(state_after)
                    rel = pair_status(state_after, int(args.summoner_id), int(args.summoned_id))
                    want_bound = args.op == "bind"
                    result["verified"] = bool(rel.get("bound") == want_bound)
                    if not result["verified"]:
                        prefix = "写响应不确定且写后回读未确认" if write_status["ambiguous"] else "写后回读未确认"
                        result["errors"].append(
                            f"{prefix}：期望 bound={want_bound}，实际 {rel}"
                        )
                        result["ok"] = False
                    else:
                        result["ok"] = True
                        if write_status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                        elif not write_status["ok"]:
                            result["verifiedByReadback"] = True
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        summary = result.get("summary") or {}
        print(f"契约信息：精灵 {summary.get('petCount', 0)} 只，当前契约 {summary.get('contractCount', 0)} 对")
        for c in summary.get("contracts") or []:
            print(f"  - 召唤师 {c.get('summonerName')}({c.get('summonerId')}) -> "
                  f"契约兽 {c.get('summonedName')}({c.get('summonedId')}) mutual={c.get('mutual')}")
    elif result.get("blocked"):
        print(f"契约{args.op}预览：阻断")
        for reason in result["plan"].get("blockedReasons") or []:
            print(f"  - {reason}")
    elif args.apply:
        print(f"契约{args.op}：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    else:
        print(f"契约{args.op}预览：允许写入（需 --apply --user-said）")
        terms = result["plan"].get("contractTerms")
        if isinstance(terms, dict):
            print(f"  金币：当前 {result['plan'].get('gold')}，本次契约金币 {terms.get('goldPrice')}，"
                  f"已契约过={terms.get('hasMakeOnce')}，缺失材料={terms.get('missingMaterials')}")
        for pre in result["plan"].get("preRequests") or []:
            print(f"  前置请求：{pre}")
        print(f"  请求：{result['plan']['request']}")
    if result.get("errors"):
        for err in result["errors"]:
            print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
