#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4 赛季商店（统一商店框架 `1008_20260313_es_2/1`，shopId=10）接口包装。

当前仅支持 `BatchMaterial` 直接材料商品（含 4:3307 兑换玩法代币与 4:3304 商店区材料）；
Choice/PetOpen/CommonEnhancePrize/PetSkinBuy 等自选或养成类商品先在预览中阻断，需专用流程处理。
默认只读预览；写操作必须 `--apply --task <契约> --user-said <用户原话>`，
逐项走操作门禁、写前实时读 `es_2` 校验限购/解锁/余额/禁换、写后回读 `es_2` 与货币/奖励数量；
失败或响应不确定立即停止且禁止自动重试；结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path:
    sys.path.insert(0, os.path.dirname(HERE))

from aoqi import api_client  # noqa: E402
from aoqi import exchange_policy as EXCHANGE_POLICY  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402


def _load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GUARD = os.path.join(HERE, "aoqi-op-guard.py")
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-s4-shop.json")
DEFAULT_CONFIG = os.path.join(HERE, "data", "s4-shop.json")
READ_CMD = "1008_20260313_es_2"
EXCHANGE_CMD = "1008_20260313_es_1"
SHOP_ID = 10
ACT_ID = 1792
CONFIG_SCHEMA = "aoqi-s4-shop/1"
SUPPORTED_KINDS = ("BatchMaterial",)


class ConfigError(RuntimeError):
    """静态配置错误。"""


class StateError(RuntimeError):
    """状态无法解析或字段畸形。"""


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def strict_nonneg(value: Any, label: str) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        raise StateError(f"{label} 不是整数：{value!r}")
    num = as_int(value)
    if num is None or (isinstance(value, float) and not value.is_integer()) or num < 0:
        raise StateError(f"{label} 非法：{value!r}")
    return num


def require_int(value: Any, label: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or value is None:
        raise ConfigError(f"{label} 不是整数：{value!r}")
    num = as_int(value)
    if num is None or (isinstance(value, float) and not value.is_integer()):
        raise ConfigError(f"{label} 不是整数：{value!r}")
    if minimum is not None and num < minimum:
        raise ConfigError(f"{label} 小于 {minimum}：{num}")
    return num


def load_config(path: str = DEFAULT_CONFIG) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"无法读取 S4 商店配置：{path}：{e}") from e
    if not isinstance(raw, dict) or raw.get("schema") != CONFIG_SCHEMA:
        raise ConfigError(f"S4 商店配置 schema 不是 {CONFIG_SCHEMA}")
    if require_int(raw.get("shopId"), "shopId", minimum=1) != SHOP_ID:
        raise ConfigError(f"S4 商店配置 shopId 不是 {SHOP_ID}")
    if require_int(raw.get("actId"), "actId", minimum=1) != ACT_ID:
        raise ConfigError(f"S4 商店配置 actId 不是 {ACT_ID}")
    raw_items = raw.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ConfigError("S4 商店配置 items 必须是非空数组")
    items: dict[int, dict[str, Any]] = {}
    for pos, raw_item in enumerate(raw_items):
        if not isinstance(raw_item, dict):
            raise ConfigError(f"items[{pos}] 必须是对象")
        sid = require_int(raw_item.get("serverId"), f"items[{pos}].serverId", minimum=1)
        if sid in items:
            raise ConfigError(f"商品 serverId 重复：{sid}")
        name = raw_item.get("name")
        kind = raw_item.get("kind")
        sp = raw_item.get("simpleParams")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"商品 {sid} 缺少名称")
        if not isinstance(kind, str) or not isinstance(sp, str):
            raise ConfigError(f"商品 {sid} 缺少 kind/simpleParams")
        cost_type = require_int(raw_item.get("costType"), f"商品 {sid} costType", minimum=1)
        cost_id = require_int(raw_item.get("costId"), f"商品 {sid} costId", minimum=1)
        price = require_int(raw_item.get("price"), f"商品 {sid} price", minimum=1)
        limit = require_int(raw_item.get("limit"), f"商品 {sid} limit", minimum=0)
        unlock_floor = require_int(raw_item.get("unlockFloor", 0), f"商品 {sid} unlockFloor", minimum=0)
        grant_raw = raw_item.get("grant")
        grant = None
        if kind in ("BatchMaterial", "Material"):
            if not isinstance(grant_raw, dict):
                raise ConfigError(f"商品 {sid} 缺少 grant")
            grant = {
                "type": require_int(grant_raw.get("type"), f"商品 {sid} grant.type", minimum=1),
                "id": require_int(grant_raw.get("id"), f"商品 {sid} grant.id", minimum=1),
                "num": require_int(grant_raw.get("num"), f"商品 {sid} grant.num", minimum=1),
            }
        items[sid] = {
            "serverId": sid, "id": raw_item.get("id"), "tab": require_int(raw_item.get("tab"), f"商品 {sid} tab", minimum=1),
            "name": name.strip(), "costType": cost_type, "costId": cost_id, "price": price,
            "limit": limit, "limitRaw": raw_item.get("limitRaw") or "", "kind": kind,
            "simpleParams": sp, "grant": grant, "unlock": raw_item.get("unlock") or "",
            "unlockFloor": unlock_floor, "filterCategory": raw_item.get("filterCategory") or "",
        }
    return {"schema": CONFIG_SCHEMA, "shopId": SHOP_ID, "actId": ACT_ID, "items": items}


def state_material_ids(cfg: dict[str, Any]) -> list[int]:
    ids = {item["costId"] for item in cfg["items"].values() if item["costType"] == 4}
    for item in cfg["items"].values():
        if item.get("grant") and item["grant"]["type"] == 4:
            ids.add(item["grant"]["id"])
    return sorted(ids)


def parse_state(raw: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise StateError("状态根节点不是对象")
    if isinstance(raw.get("info"), dict):
        info = raw["info"]
        materials_raw = raw.get("materials")
        server_now = raw.get("serverNow")
    else:
        info = raw
        materials_raw = raw.get("materials")
        server_now = raw.get("serverNow")
    r = as_int(info.get("r"))
    if r is not None and r != 1:
        raise StateError(f"S4 商店读取失败：r={r}")
    hwaf = strict_nonneg(info.get("hwaf"), "hwaf")
    item_states: dict[int, dict[str, Any]] = {}
    for sid in cfg["items"]:
        key = f"bi{sid}"
        st = info.get(key)
        if st is None:
            st = {}
        if not isinstance(st, dict) or isinstance(st, list):
            raise StateError(f"商店状态 {key} 不是对象")
        item_states[sid] = {"tl": strict_nonneg(st.get("tl"), f"{key}.tl"), "raw": st}
    if not isinstance(materials_raw, dict):
        raise StateError("状态缺少 materials 对象")
    materials: dict[int, int] = {}
    for key, val in materials_raw.items():
        mid = as_int(key)
        if mid is None or mid <= 0:
            raise StateError(f"materials 键非法：{key!r}")
        materials[mid] = strict_nonneg(val, f"materials[{mid}]")
    for sid in cfg["items"]:
        item = cfg["items"][sid]
        if item["costType"] == 4 and item["costId"] not in materials:
            raise StateError(f"materials 缺少代币 {item['costId']}")
        if item.get("grant") and item["grant"]["type"] == 4 and item["grant"]["id"] not in materials:
            raise StateError(f"materials 缺少奖励材料 {item['grant']['id']}")
    server_now_int = as_int(server_now) or 0
    return {
        "hwaf": hwaf, "materials": materials, "items": item_states,
        "serverNow": server_now_int,
        "today": today_from_server_now(server_now_int),
    }


def today_from_server_now(server_now_ms: int) -> str:
    if server_now_ms > 0:
        tz = dt.timezone(dt.timedelta(hours=8))
        return dt.datetime.fromtimestamp(server_now_ms / 1000, tz).strftime("%Y%m%d")
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y%m%d")


def parse_picks(pick_args: list[str]) -> list[tuple[int, int]]:
    if not pick_args:
        raise ValueError("--op exchange 需要至少一个 --pick serverId[:qty]")
    merged: list[tuple[int, int]] = []
    index: dict[int, int] = {}
    for raw in pick_args:
        text = str(raw or "").strip()
        if ":" in text:
            sid_text, qty_text = text.split(":", 1)
        else:
            sid_text, qty_text = text, "1"
        sid = as_int(sid_text)
        qty = as_int(qty_text)
        if sid is None or sid <= 0 or qty is None or qty <= 0:
            raise ValueError(f"--pick 格式须为 serverId[:正整数]：{raw!r}")
        if sid in index:
            merged[index[sid]] = (sid, merged[index[sid]][1] + qty)
        else:
            index[sid] = len(merged)
            merged.append((sid, qty))
    return merged


MATERIAL_KINDS = ("BatchMaterial", "Material")
NON_EXCHANGEABLE_KINDS = ("DisplayOnly",)


def is_material_item(item: dict[str, Any]) -> bool:
    return item.get("kind") in MATERIAL_KINDS


def pending_non_material(cfg: dict[str, Any], state: dict[str, Any], item: dict[str, Any]) -> list[dict[str, Any]]:
    """同货币下尚未兑完的非材料奖励（精灵/养成等）；材料必须等其他奖励全部兑完才能兑换。"""
    pending: list[dict[str, Any]] = []
    for other in cfg["items"].values():
        sid = int(other["serverId"])
        if sid == int(item["serverId"]):
            continue
        if is_material_item(other) or other["kind"] in NON_EXCHANGEABLE_KINDS:
            continue
        if other["costType"] != item["costType"] or other["costId"] != item["costId"]:
            continue
        used = int(state["items"][sid]["tl"])
        limit = int(other["limit"])
        if used < limit:
            pending.append({
                "serverId": sid, "name": other["name"], "kind": other["kind"],
                "used": used, "limit": limit,
            })
    return pending


def build_plan(op: str, state: dict[str, Any], cfg: dict[str, Any], picks: list[tuple[int, int]]) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": op, "kind": op, "allowed": True, "blockedReasons": [], "items": [],
        "materialLastPolicy": True,
    }
    if op == "info":
        return plan
    if op != "exchange":
        plan["allowed"] = False
        plan["blockedReasons"].append(f"不支持的操作：{op}")
        return plan
    balances: dict[int, int] = dict(state["materials"])
    for sid, qty in picks:
        item = cfg["items"].get(sid)
        row: dict[str, Any] = {
            "serverId": sid, "qty": qty, "allowed": True, "blockedReasons": [],
        }
        if item is None:
            row["allowed"] = False
            row["blockedReasons"].append(f"未知商品 serverId={sid}")
            plan["items"].append(row)
            continue
        row.update({
            "name": item["name"], "kind": item["kind"], "price": item["price"],
            "costType": item["costType"], "costId": item["costId"],
            "costTotal": item["price"] * qty, "limit": item["limit"],
            "limitUsed": state["items"][sid]["tl"],
            "limitAfter": state["items"][sid]["tl"] + qty,
            "unlockFloor": item["unlockFloor"],
        })
        if item["kind"] not in SUPPORTED_KINDS:
            row["allowed"] = False
            row["blockedReasons"].append(f"暂不支持商品类型 {item['kind']}（需专用流程）")
        grant = item.get("grant")
        if grant is None or grant["type"] != 4:
            row["allowed"] = False
            row["blockedReasons"].append(f"暂不支持非材料奖励类型 {None if grant is None else grant['type']}")
        reason = EXCHANGE_POLICY.forbidden_reason(
            item["name"], kind=item["kind"], simple_params=item["simpleParams"],
        )
        if reason:
            row["forbiddenReason"] = reason
            row["allowed"] = False
            row["blockedReasons"].append(reason)
        if is_material_item(item):
            row["material"] = True
            pending = pending_non_material(cfg, state, item)
            if pending:
                row["pendingNonMaterial"] = pending
                row["allowed"] = False
                text = "、".join(f"{x['name']}({x['used']}/{x['limit']})" for x in pending)
                row["blockedReasons"].append(
                    f"材料奖励只能在同货币其他奖励全部兑换完后兑换：尚未兑完 {text}"
                )
        if item["costType"] != 4:
            row["allowed"] = False
            row["blockedReasons"].append(f"暂不支持非材料代币类型 {item['costType']}")
        if item["unlockFloor"] > state["hwaf"]:
            row["allowed"] = False
            row["blockedReasons"].append(
                f"未解锁：需神裁探秘层数 {item['unlockFloor']}，当前 {state['hwaf']}"
            )
        if state["items"][sid]["tl"] + qty > item["limit"]:
            row["allowed"] = False
            row["blockedReasons"].append(
                f"超过限购：已兑 {state['items'][sid]['tl']} + {qty} > {item['limit']}"
            )
        balance = balances.get(item["costId"], 0)
        need = item["price"] * qty
        if balance < need:
            row["allowed"] = False
            row["blockedReasons"].append(f"代币 4:{item['costId']} 余额不足：{balance} < {need}")
        if row["allowed"]:
            balances[item["costId"]] = balance - need
            grant = item.get("grant")
            if grant and grant["type"] == 4:
                balances[grant["id"]] = balances.get(grant["id"], 0) + grant["num"] * qty
        if not row["allowed"]:
            plan["allowed"] = False
            for reason in row["blockedReasons"]:
                plan["blockedReasons"].append(f"{item['name']}×{qty}：{reason}")
        plan["items"].append(row)
    plan["balancesAfter"] = balances
    return plan


def build_state_js(material_ids: list[int], wait_ms: int = 15000) -> str:
    read_cmd = json.dumps(READ_CMD)
    ids_js = json.dumps(material_ids)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {read_cmd};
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
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, {{ i: {SHOP_ID} }});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))().then((info) => {{
  if (!info || info.__error || info.__timeout) return info;
  const A = window.AQLib;
  const out = {{ info, materials: {{}}, serverNow: 0 }};
  try {{
    out.serverNow = (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function')
      ? Number(A.DateUtil.getServerTimeInMS()) : Date.now();
  }} catch (e) {{ out.serverNow = Date.now(); }}
  return (async () => {{
    const SC = A.ServiceContainer;
    let isvc = null;
    for (let attempt = 0; attempt < 30; attempt++) {{
      try {{
        isvc = SC && SC.getService ? SC.getService('ItemService') : null;
        if (isvc && typeof isvc.getItemById === 'function' && typeof isvc.getMyItemQuantityById === 'function') break;
      }} catch (e) {{ isvc = null; }}
      isvc = null;
      await new Promise((r) => setTimeout(r, 300));
    }}
    if (!isvc) return Object.assign(out, {{ __error: 'ItemService 未就绪' }});
    for (const rawId of {ids_js}) {{
      const id = Number(rawId);
      let found = false;
      for (let attempt = 0; attempt < 30; attempt++) {{
        try {{
          if (isvc.getItemById(id)) {{ found = true; break; }}
        }} catch (e) {{}}
        await new Promise((r) => setTimeout(r, 300));
      }}
      if (!found) return Object.assign(out, {{ __error: '读取材料失败 4:' + id }});
      let val = null;
      try {{ val = isvc.getMyItemQuantityById(id); }} catch (e) {{ val = null; }}
      if (val === null || val === undefined) return Object.assign(out, {{ __error: '读取材料失败 4:' + id }});
      const num = Number(val);
      if (!Number.isFinite(num) || num < 0 || Math.floor(num) !== num) {{
        return Object.assign(out, {{ __error: '材料数量非法 4:' + id + '=' + String(val) }});
      }}
      out.materials[String(id)] = num;
    }}
    return out;
  }})();
}})"""


def build_exchange_js(item: dict[str, Any], qty: int, wait_ms: int = 15000, throttle_ms: int = 300) -> str:
    cfg = {
        "shopId": SHOP_ID, "readCmd": READ_CMD, "exchangeCmd": EXCHANGE_CMD,
        "index": int(item["serverId"]), "qty": int(qty), "kind": item["kind"],
        "costType": int(item["costType"]), "costId": int(item["costId"]),
        "price": int(item["price"]), "limit": int(item["limit"]),
        "unlockFloor": int(item.get("unlockFloor") or 0),
        "grant": item.get("grant"), "name": item["name"],
        "waitMs": max(1, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
    }
    cfg_js = json.dumps(cfg, ensure_ascii=False)
    return f"""(() => {{
const cfg = {cfg_js};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
return (async () => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return {{ ok: false, sent: false, errors: ['SocketClient 未就绪'] }};
  const out = {{ ok: false, sent: false, errors: [], before: null, after: null, payload: null, resp: null }};
  const xt = (cmd, payload) => new Promise((resolve) => {{
    let done = false;
    const finish = (v) => {{
      if (done) return;
      done = true;
      try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
      clearTimeout(timer);
      resolve(v);
    }};
    const on = (e) => finish((e && e.params) ? e.params : e);
    const timer = setTimeout(() => finish({{ __timeout: true }}), cfg.waitMs);
    try {{
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    }} catch (err) {{
      finish({{ __error: String(err && err.message || err) }});
    }}
  }});
  const errText = (r) => (r && r.__timeout) ? '等待回包超时' : ((r && r.__error) ? String(r.__error) : String(r));
  const inv = async (type, id, label) => {{
    try {{
      const SC = A.ServiceContainer;
      let isvc = null;
      for (let attempt = 0; attempt < 30; attempt++) {{
        try {{
          isvc = SC && SC.getService ? SC.getService('ItemService') : null;
          if (isvc && typeof isvc.getItemById === 'function' && typeof isvc.getMyItemQuantityById === 'function' && isvc.getItemById(Number(id))) break;
        }} catch (e) {{ isvc = null; }}
        isvc = null;
        await sleep(300);
      }}
      if (!isvc) throw new Error('ItemService 未就绪或缺少物品');
      const v = isvc.getMyItemQuantityById(Number(id));
      if (v === null || v === undefined) throw new Error('缺失');
      const num = Number(v);
      if (!Number.isFinite(num) || num < 0 || Math.floor(num) !== num) throw new Error('非法值 ' + String(v));
      return num;
    }} catch (e) {{
      out.errors.push(label + '读取失败 ' + type + ':' + id + '：' + ((e && e.message) || String(e)));
      return null;
    }}
  }};
  const itemState = (raw) => {{
    const key = 'bi' + cfg.index;
    let st = raw[key];
    if (st === undefined || st === null) st = {{}};
    if (typeof st !== 'object' || Array.isArray(st)) throw new Error('商店状态 ' + key + ' 不是对象');
    let v = st.tl;
    if (v === undefined || v === null) v = 0;
    const x = Number(v);
    if (!Number.isFinite(x) || x < 0 || Math.floor(x) !== x) throw new Error('商店状态 ' + key + '.tl 非法：' + String(v));
    return x;
  }};
  const hwafOf = (raw) => {{
    let v = raw.hwaf;
    if (v === undefined || v === null) throw new Error('商店回包缺少 hwaf');
    const x = Number(v);
    if (!Number.isFinite(x) || x < 0 || Math.floor(x) !== x) throw new Error('hwaf 非法：' + String(v));
    return x;
  }};
  const raw0 = await xt(cfg.readCmd, {{ i: cfg.shopId }});
  if (!raw0 || raw0.__timeout || raw0.__error) {{ out.errors.push('兑换前读取商店失败：' + errText(raw0)); return out; }}
  let tl0, cur0, grant0, hwaf;
  try {{
    tl0 = itemState(raw0);
    hwaf = hwafOf(raw0);
    const rr = raw0.r;
    if (rr !== undefined && rr !== null && Number(rr) !== 1) throw new Error('r=' + String(rr));
  }} catch (e) {{ out.errors.push('兑换前状态非法：' + ((e && e.message) || String(e))); return out; }}
  cur0 = await inv(cfg.costType, cfg.costId, '兑换前代币');
  grant0 = await inv(cfg.grant.type, cfg.grant.id, '兑换前奖励材料');
  out.before = {{ tl: tl0, currency: cur0, grant: grant0, hwaf: hwaf }};
  if (out.errors.length) return out;
  const need = cfg.price * cfg.qty;
  const grantNeed = cfg.grant.num * cfg.qty;
  if (cfg.unlockFloor > 0 && hwaf < cfg.unlockFloor) {{ out.errors.push('未解锁：需层数 ' + cfg.unlockFloor + '，当前 ' + hwaf); return out; }}
  if (tl0 + cfg.qty > cfg.limit) {{ out.errors.push('超过限购：' + tl0 + '+' + cfg.qty + '>' + cfg.limit); return out; }}
  if (cur0 < need) {{ out.errors.push('代币余额不足：' + cur0 + '<' + need); return out; }}
  let ci = null;
  try {{
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') throw new Error('getNewChangeSetId 不可用');
    ci = A.ActUtil.getNewChangeSetId();
    if (!ci) throw new Error('返回空');
  }} catch (e) {{ out.errors.push('生成变更集失败：' + ((e && e.message) || String(e))); return out; }}
  const payload = {{ esi: cfg.shopId, bi: cfg.index, n: cfg.qty, ci: ci }};
  out.payload = payload;
  out.sent = true;
  const resp = await xt(cfg.exchangeCmd, payload);
  out.resp = resp;
  if (!resp || resp.__timeout || resp.__error) {{ out.errors.push('兑换写请求结果不确定：' + errText(resp)); return out; }}
  const r = Number(resp.r);
  if (!(r === 1)) {{ out.errors.push('兑换写请求失败：r=' + String(resp.r) + (resp.$ ? ' $=' + String(resp.$) : '')); return out; }}
  if (cfg.throttleMs > 0) await sleep(cfg.throttleMs);
  const raw1 = await xt(cfg.readCmd, {{ i: cfg.shopId }});
  if (!raw1 || raw1.__timeout || raw1.__error) {{ out.errors.push('兑换后读取商店失败：' + errText(raw1)); return out; }}
  let tl1, cur1, grant1;
  try {{ tl1 = itemState(raw1); }} catch (e) {{ out.errors.push('兑换后状态非法：' + ((e && e.message) || String(e))); return out; }}
  cur1 = await inv(cfg.costType, cfg.costId, '兑换后代币');
  grant1 = await inv(cfg.grant.type, cfg.grant.id, '兑换后奖励材料');
  if (out.errors.length) return out;
  out.after = {{ tl: tl1, currency: cur1, grant: grant1 }};
  if (!(tl1 >= tl0 + cfg.qty)) out.errors.push('回读限购计数未增加：' + tl0 + '->' + tl1 + '，期望 +' + cfg.qty);
  if (!(cur1 <= cur0 - need)) out.errors.push('回读代币未按预期扣减：' + cur0 + '->' + cur1 + '，应扣 ' + need);
  if (!(grant1 >= grant0 + grantNeed)) out.errors.push('回读奖励材料未增加：' + grant0 + '->' + grant1 + '，期望 +' + grantNeed);
  out.ok = out.errors.length === 0;
  return out;
}})();
}})()"""


def load_api_module():
    return api_client


def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, GUARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("操作门禁未通过：" + (proc.stderr or proc.stdout or "check-exchange failed").strip())


def guard_step(task_path: str, surface: str) -> None:
    proc = subprocess.run(
        [sys.executable, GUARD, "step", "--task", os.path.abspath(task_path), "--surface", surface],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit(f"操作门禁未通过（{surface}）：{msg}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="S4 赛季商店标准接口包装（默认只读）")
    ap.add_argument("--op", choices=["info", "exchange"], default="info")
    ap.add_argument("--pick", action="append", default=[], help="exchange 商品 serverId[:数量]，可重复")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换请求（需 --task 与 --user-said）")
    ap.add_argument("--task", default="", help="--apply 必填：已批准的任务契约路径（仓库外）")
    ap.add_argument("--user-said", default="", help="--apply 必填：用户明确指令原话")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（es_2 回包或含 info/materials/serverNow）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON 路径（必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="等待回包毫秒数（>=1）")
    ap.add_argument("--throttle-ms", type=int, default=300, help="相邻请求间隔毫秒数（>=0）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须 >= 1", file=sys.stderr)
        return 2
    if args.throttle_ms < 0:
        print("错误：--throttle-ms 必须 >= 0", file=sys.stderr)
        return 2
    try:
        out_path = assert_outside_repo(args.out)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply:
        if not str(args.user_said or "").strip():
            print("错误：写操作必须提供 --user-said <用户原话>", file=sys.stderr)
            return 2
        if not args.task or not os.path.isfile(args.task):
            print("错误：写操作必须提供已存在的 --task 任务契约（仓库外）", file=sys.stderr)
            return 2
        try:
            assert_outside_repo(args.task)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        guard_check(args.task, args.user_said)
    if args.offline and args.apply:
        print("错误：离线模式不能执行 --apply", file=sys.stderr)
        return 2
    if args.op == "exchange":
        try:
            picks = parse_picks(args.pick)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
    else:
        picks = []
        if args.pick:
            print("错误：--op info 不接受 --pick", file=sys.stderr)
            return 2
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "op": args.op, "ok": False, "errors": [], "timings": timings,
        "userSaid": args.user_said if args.apply else None, "task": args.task if args.apply else None,
    }
    client = None
    try:
        material_ids = state_material_ids(cfg)
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            state = parse_state(raw_state, cfg)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(material_ids, args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取 S4 商店状态失败：{raw_state!r}")
            state = parse_state(raw_state, cfg)
        result["stateBefore"] = state
        plan = build_plan(args.op, state, cfg, picks)
        result["plan"] = plan
        if args.op == "info":
            result["ok"] = True
            result["summary"] = {
                "hwaf": state["hwaf"],
                "currencies": {f"4:{k}": v for k, v in state["materials"].items() if k in (3304, 3307)},
                "goodsCount": len(cfg["items"]),
            }
        elif not plan["allowed"]:
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "items": plan["items"], "balancesAfter": plan["balancesAfter"]}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            outcomes: list[dict[str, Any]] = []
            for row in plan["items"]:
                sid = row["serverId"]
                qty = row["qty"]
                item = cfg["items"][sid]
                surface = f"S4赛季商店：兑换 {item['name']}×{qty}"
                guard_step(args.task, surface)
                t0 = time.time()
                try:
                    ex = client.eval(build_exchange_js(item, qty, args.wait_ms, args.throttle_ms))
                except Exception as exc:
                    ex = {"ok": False, "sent": True, "errors": [f"执行异常：{type(exc).__name__}: {exc}"]}
                outcomes.append({"serverId": sid, "name": item["name"], "qty": qty, "result": ex})
                if isinstance(ex, dict) and ex.get("sent"):
                    result["applied"] = True
                if not isinstance(ex, dict) or not ex.get("ok"):
                    errs = ex.get("errors") if isinstance(ex, dict) else [f"回包畸形：{ex!r}"]
                    result["errors"].extend(f"{item['name']}×{qty}：{e}" for e in (errs or ["兑换失败"]))
                    break
                if args.throttle_ms > 0:
                    time.sleep(args.throttle_ms / 1000.0)
            timings["writeSec"] = round(time.time() - t0, 2) if plan["items"] else 0.0
            result["outcomes"] = outcomes
            result["ok"] = len(outcomes) == len(plan["items"]) and not result["errors"]
            result["verified"] = result["ok"]
            result["verifiedByReadback"] = result["ok"]
            t0 = time.time()
            try:
                after_wrap = client.eval(build_state_js(material_ids, args.wait_ms))
            except Exception as exc:
                after_wrap = {"__error": f"{type(exc).__name__}: {exc}"}
            timings["stateAfterSec"] = round(time.time() - t0, 2)
            if not isinstance(after_wrap, dict) or after_wrap.get("__error") or after_wrap.get("__timeout"):
                result["errors"].append(f"最终回读失败：{after_wrap!r}")
                result["ok"] = False
                result["verified"] = False
            else:
                result["stateAfter"] = parse_state(after_wrap, cfg)
    except SystemExit as exc:
        result["errors"].append(str(exc))
        result["ok"] = False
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
    timings["totalSec"] = round((ended - started).total_seconds(), 2)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核兑换结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    if args.op == "info":
        print(f"S4 商店：hwaf={state['hwaf']}，代币3307={state['materials'].get(3307)}，代币3304={state['materials'].get(3304)}")
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif not args.apply:
        print("预览：" + "；".join(
            f"{r.get('name')}×{r['qty']} 需4:{r.get('costId')}×{r.get('costTotal')}"
            for r in (result.get("summary") or {}).get("items") or []
        ))
    else:
        print(f"执行结果：ok={result.get('ok')} verified={result.get('verified')} errors={result.get('errors')}")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
