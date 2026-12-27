#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归兑换商店精灵兑换 + 进化接口包装（默认只读预览，--apply 才写入）。

协议：
- 兑换：XT `1008_20260313_es_1`，payload `{esi:11, bi:<商品index>, n:1, ci:<新变更集id>}`
- 开启进化后的进化：XT `1022_1`，payload `{ci, pi:<前置实例id>, ri:<目标raceId>, evi:<cmdEvoId>, ch:1}`

安全约束：
- 默认只读：仅读取兑换商店、背包和仓库，不发送写请求；
- `--apply` 必须同时提供 `--task`（已批准的 kind:select 契约）与 `--user-said`（用户确认原话），
  且 `--items` 必须明确点名要兑换的商品 index；
- 写前先用当前会话刷新 `aoqi-owned.json`（拥有身份字段），刷新失败立即中止且不发任何写请求；
- 只支持 `PetOpen`（兑换后仍需用已拥有前置进化）与 `PetGain`（兑换直接获得），不支持任选 `Choice`；
- 只处理已拥有前置、未兑换、次数与余额足够的商品；目标已拥有或任何校验不通过即阻断；
- 每笔写请求前都调用 `aoqi-op-guard.py step`（surface 含具体精灵名）校验已批准方案；
- 逐只发送，任一失败立即停止且不重试；发送后回读兑换商店、背包与仓库校验；结果写仓库外。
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
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-reback-exchange-apply.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
GUIARD = os.path.join(HERE, "aoqi-op-guard.py")
EXCHANGE_SHOP_ID = 11
EXCHANGE_CMD = "1008_20260313_es_1"
EXCHANGE_READ_CMD = "1008_20260313_es_2"
EVO_CMD = "1022_1"

READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], pets: [], packCount: 0, capacity: 0, exchangeRaw: null, readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  if (PK_PET !== 0 || !pd) { out.errors.push('bad constants: PK_PET=' + PK_PET); return out; }
  const slim = (p, bag) => ({
    id: Number((p && (p.id || p._nPetId)) || 0),
    raceId: Number((p && (p.raceId) || 0)),
    name: String((p && (p.name || p._sName)) || ''),
    level: Number((p && (p.level) || 0)),
    bag: bag,
  });
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      let done = false;
      const cleanup = () => { try { sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
      const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
      const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e)});
      }
    });
  }
  try { out.capacity = Number(pd.getPackCapacity()) || 0; } catch (e) { out.errors.push('capacity: ' + ((e && e.message) || String(e))); }
  try {
    const pack = pd.getMyPets(PK_PET, false) || [];
    out.packCount = pack.length;
    for (const p of pack) {
      const rec = slim(p, 'pack');
      if (rec.id && rec.raceId) out.pets.push(rec);
    }
  } catch (e) { out.errors.push('pack: ' + ((e && e.message) || String(e))); }
  try {
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list || []})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    for (const p of (wh.list || [])) {
      const rec = slim(p, 'vip');
      if (rec.id && rec.raceId) out.pets.push(rec);
    }
  } catch (e) { out.errors.push('warehouse svc: ' + ((e && e.message) || String(e))); }
  out.exchangeRaw = await xt(cfg.exchangeReadCmd, {i: cfg.shopId});
  out.ok = out.errors.length === 0 && !out.exchangeRaw.__timeout && !out.exchangeRaw.__error;
  if (out.exchangeRaw && (out.exchangeRaw.__timeout || out.exchangeRaw.__error)) {
    out.errors.push('exchange getInfo failed: ' + JSON.stringify(out.exchangeRaw));
  }
  return out;
})()
"""

EXCHANGE_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, sent: false, precheckOk: false, errors: [], before: null, after: null, resp: null};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    return A.ActUtil.getNewChangeSetId();
  }
  function respOk(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.r === undefined || r.r === null) return true;
    return Number(r.r) === 1;
  }
  function respErr(r) {
    if (!r) return 'empty response';
    if (r.__timeout) return 'timeout';
    if (r.__error) return String(r.__error);
    if (r.$ !== undefined) return 'server $=' + String(r.$);
    if (r.r !== undefined && r.r !== null && Number(r.r) !== 1) return 'server r=' + String(r.r);
    return 'unknown';
  }
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      let done = false;
      const cleanup = () => { try { sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
      const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
      const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e)});
      }
    });
  }
  function parseCurrencies(raw) {
    const cur = {};
    String((raw || {}).cn || '').split('#').filter(Boolean).forEach((pair) => {
      const p = pair.split(':');
      const id = Number(p[0] || 0), num = Number(p[1] || 0);
      if (id > 0 && Number.isFinite(num)) cur[id] = num;
    });
    return cur;
  }
  function itemState(raw) {
    const st = (raw || {})['bi' + cfg.index] || {};
    const pv = st.pv || {};
    return {claimed: !!(pv.pg || pv.po), pg: !!pv.pg, po: !!pv.po, tl: Number(st.tl || 0)};
  }
  const raw0 = await xt(cfg.exchangeReadCmd, {i: cfg.shopId});
  if (!raw0 || raw0.__timeout || raw0.__error) {
    out.errors.push('兑换前 getInfo 失败：' + respErr(raw0));
    return out;
  }
  const cur0 = parseCurrencies(raw0);
  const st0 = itemState(raw0);
  out.before = {currencies: cur0, item: st0};
  if (st0.claimed) { out.errors.push('商品已兑换/已开启，未发送写请求'); return out; }
  if (st0.tl >= Number(cfg.limit || 1)) { out.errors.push('商品可兑换次数已用尽，未发送写请求'); return out; }
  if (Number(cur0[cfg.daibiId] || 0) < Number(cfg.cost || 0)) {
    out.errors.push('代币余额不足，未发送写请求'); return out;
  }
  out.precheckOk = true;
  let ci;
  try { ci = freshCi(); } catch (e) { out.errors.push((e && e.message) || String(e)); return out; }
  const payload = {esi: Number(cfg.shopId), bi: Number(cfg.index), n: 1, ci: ci};
  const resp = await xt(cfg.exchangeCmd, payload);
  out.sent = true;
  out.resp = resp;
  if (!respOk(resp)) {
    out.errors.push('兑换请求失败：' + respErr(resp));
  }
  if (cfg.throttleMs > 0) await sleep(cfg.throttleMs);
  const raw1 = await xt(cfg.exchangeReadCmd, {i: cfg.shopId});
  if (!raw1 || raw1.__timeout || raw1.__error) {
    out.errors.push('兑换后 getInfo 失败：' + respErr(raw1));
    return out;
  }
  const cur1 = parseCurrencies(raw1);
  const st1 = itemState(raw1);
  out.after = {currencies: cur1, item: st1};
  if (!st1.claimed) out.errors.push('回读兑换商店未看到商品已开启/已兑换');
  const beforeCoin = Number(cur0[cfg.daibiId] || 0), afterCoin = Number(cur1[cfg.daibiId] || 0);
  if (!(afterCoin <= beforeCoin - Number(cfg.cost || 0))) {
    out.errors.push('回读代币未按预期扣减：' + beforeCoin + ' -> ' + afterCoin + '，应扣 ' + cfg.cost);
  }
  out.ok = out.errors.length === 0;
  return out;
})()
"""

MOVE_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, moved: false, predInPack: false, errors: [], afterPack: []};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
  if (PK_PET !== 0 || !pd) { out.errors.push('bad constants: PK_PET=' + PK_PET); return out; }
  const slim = (p) => ({id: Number((p && (p.id || p._nPetId)) || 0), raceId: Number((p && (p.raceId) || 0)),
    name: String((p && (p.name || p._sName)) || ''), level: Number((p && (p.level) || 0))});
  const listPack = () => (pd.getMyPets(PK_PET, false) || []).map(slim).filter((p) => p.id && p.raceId);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let pack = listPack();
  if (pack.some((p) => p.id === Number(cfg.predPetId))) {
    out.predInPack = true; out.ok = true; out.afterPack = pack; return out;
  }
  const res = await new Promise((resolve) => {
    let done = false;
    const onEvt = () => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} clearTimeout(t); resolve({ok: true}); };
    const t = setTimeout(() => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} resolve({ok: false, error: 'PACK_SEQUENCE_UPDATE timeout'}); }, cfg.waitMs);
    try {
      if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
      pd.addEventListener(evt, onEvt);
      pd.sendPet2Package(Number(cfg.predPetId), PK_PET);
    } catch (e) {
      if (done) return; done = true;
      try { pd.removeEventListener(evt, onEvt); } catch (e2) {}
      clearTimeout(t); resolve({ok: false, error: (e && e.message) || String(e)});
    }
  });
  out.moved = true;
  if (!res.ok) out.errors.push('前置取回背包失败：' + (res.error || 'unknown'));
  if (cfg.throttleMs > 0) await sleep(cfg.throttleMs);
  pack = listPack();
  out.predInPack = pack.some((p) => p.id === Number(cfg.predPetId));
  out.afterPack = pack;
  if (!out.predInPack) out.errors.push('取回后背包仍未找到前置精灵');
  out.ok = out.errors.length === 0;
  return out;
})()
"""

EVOLVE_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, sent: false, resp: null, beforePets: [], afterPets: [], targetFound: false, predConsumed: false, errors: []};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  if (PK_PET !== 0 || !pd) { out.errors.push('bad constants: PK_PET=' + PK_PET); return out; }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const slim = (p, bag) => ({id: Number((p && (p.id || p._nPetId)) || 0), raceId: Number((p && (p.raceId) || 0)),
    name: String((p && (p.name || p._sName)) || ''), level: Number((p && (p.level) || 0)), bag: bag});
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    return A.ActUtil.getNewChangeSetId();
  }
  function respOk(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.r === undefined || r.r === null) return true;
    return Number(r.r) === 1;
  }
  function respErr(r) {
    if (!r) return 'empty response';
    if (r.__timeout) return 'timeout';
    if (r.__error) return String(r.__error);
    if (r.$ !== undefined) return 'server $=' + String(r.$);
    if (r.r !== undefined && r.r !== null && Number(r.r) !== 1) return 'server r=' + String(r.r);
    return 'unknown';
  }
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      let done = false;
      const cleanup = () => { try { sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
      const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
      const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
      try { sock.addEventListener(cmd, on); sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload); }
      catch (e) { if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e)}); }
    });
  }
  async function listAll() {
    const res = [];
    for (const p of (pd.getMyPets(PK_PET, false) || [])) { const r = slim(p, 'pack'); if (r.id && r.raceId) res.push(r); }
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list || []})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    for (const p of (wh.list || [])) { const r = slim(p, 'vip'); if (r.id && r.raceId) res.push(r); }
    return res;
  }
  out.beforePets = await listAll();
  let ci;
  try { ci = freshCi(); } catch (e) { out.errors.push((e && e.message) || String(e)); return out; }
  const payload = {ci: ci, pi: Number(cfg.pi), ri: Number(cfg.ri), evi: Number(cfg.evi), ch: 1};
  const resp = await xt(cfg.evoCmd, payload);
  out.sent = true;
  out.resp = resp;
  if (!respOk(resp)) out.errors.push('进化请求失败：' + respErr(resp));
  if (cfg.throttleMs > 0) await sleep(cfg.throttleMs);
  out.afterPets = await listAll();
  out.targetFound = out.afterPets.some((p) => p.raceId === Number(cfg.ri));
  out.predConsumed = !out.afterPets.some((p) => p.id === Number(cfg.pi) && p.raceId === Number(cfg.predRace));
  if (!out.targetFound) out.errors.push('回读背包/仓库未找到目标精灵 raceId=' + cfg.ri);
  if (!out.predConsumed) out.errors.push('回读背包/仓库仍存在未进化的前置实例 id=' + cfg.pi + ' raceId=' + cfg.predRace);
  out.ok = out.errors.length === 0;
  return out;
})()
"""


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_evo_config(path: str) -> dict[str, Any]:
    """读取 docs/data/pet-evo-config.json（entries 结构）或直接 raceId 映射。"""
    data = read_json(path)
    entries = data.get("entries") if isinstance(data, dict) else None
    if isinstance(entries, dict):
        return {str(k): v for k, v in entries.items() if isinstance(v, dict)}
    if not isinstance(data, dict):
        raise SystemExit(f"官方进化配置格式错误：{path}")
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def load_meta() -> dict[int, dict[str, Any]]:
    activity = load_module("aoqi_activity_for_reback_apply", "aoqi-activity.py")
    meta: dict[int, dict[str, Any]] = {}
    for offer in activity.REBACK_EXCHANGE_PETS_LV4:
        idx = int(offer.get("index") or 0)
        if idx > 0:
            meta[idx] = dict(offer)
    return meta


def parse_currencies(raw: dict[str, Any]) -> dict[int, int]:
    out: dict[int, int] = {}
    for pair in str(raw.get("cn") or "").split("#"):
        if ":" not in pair:
            continue
        key, val = pair.split(":", 1)
        try:
            k, v = int(key), int(val)
        except ValueError:
            continue
        if k > 0:
            out[k] = v
    return out


def item_state(raw: dict[str, Any], index: int) -> dict[str, Any]:
    st = raw.get(f"bi{index}") or {}
    pv = st.get("pv") or {}
    return {
        "pg": bool(pv.get("pg")),
        "po": bool(pv.get("po")),
        "claimed": bool(pv.get("pg") or pv.get("po")),
        "tl": int(st.get("tl") or 0),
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
    matches = [p for p in pets if int(p.get("raceId") or 0) == race_id]
    if not matches:
        return None
    # 优先背包中的实例；同 bag 取等级最高
    matches.sort(key=lambda p: (0 if p.get("bag") == "pack" else 1, -int(p.get("level") or 0), int(p.get("id") or 0)))
    return matches[0]


def guard_check(task_path: str) -> None:
    cmd = [sys.executable, GUIARD, "check", "--task", os.path.abspath(task_path)]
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


def build_read_js(wait_ms: int) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms)), "shopId": EXCHANGE_SHOP_ID,
           "exchangeReadCmd": EXCHANGE_READ_CMD}
    return READ_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_exchange_js(meta: dict[str, Any], wait_ms: int, throttle_ms: int) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "shopId": EXCHANGE_SHOP_ID, "index": int(meta["index"]), "cost": int(meta["cost"]),
        "daibiId": int(meta["daibiId"]), "limit": int(meta.get("limit") or 1),
        "exchangeCmd": EXCHANGE_CMD, "exchangeReadCmd": EXCHANGE_READ_CMD,
    }
    return EXCHANGE_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_move_js(pred_id: int, wait_ms: int, throttle_ms: int) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
           "predPetId": int(pred_id)}
    return MOVE_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_evolve_js(pi: int, pred_race: int, ri: int, evi: int, wait_ms: int, throttle_ms: int) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
           "pi": int(pi), "predRace": int(pred_race), "ri": int(ri), "evi": int(evi), "evoCmd": EVO_CMD}
    return EVOLVE_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def plan_items(items: list[int], meta_map: dict[int, dict[str, Any]], evo_config: dict[str, Any],
               snapshot: dict[str, Any]) -> dict[str, Any]:
    pets = snapshot.get("pets") or []
    raw = snapshot.get("exchangeRaw") or {}
    currencies = parse_currencies(raw)
    pack_count = int(snapshot.get("packCount") or 0)
    capacity = int(snapshot.get("capacity") or 0)
    plan: dict[str, Any] = {"canApply": True, "errors": [], "items": [], "currencies": currencies}
    spent: dict[int, int] = {}
    for idx in items:
        meta = meta_map.get(idx)
        row: dict[str, Any] = {"index": idx}
        if not meta:
            row["blockedReason"] = "未知商品 index"
            row["action"] = "blocked"
            plan["errors"].append(f"{idx}: 未知商品 index")
            plan["items"].append(row)
            continue
        etype = str(meta.get("exchangeType") or "unknown")
        row.update({
            "index": idx, "name": meta.get("name"), "cost": int(meta.get("cost") or 0),
            "daibiId": int(meta.get("daibiId") or 0), "exchangeType": etype,
            "exchangeTypeLabel": meta.get("exchangeTypeLabel") or activity_type_label(etype),
            "raceId": int(meta.get("raceId") or 0), "prereqRaceId": int(meta.get("prereqRaceId") or 0),
            "prereqName": meta.get("prereqName") or "",
        })
        blocked = None
        if etype not in ("PetOpen", "PetGain"):
            blocked = f"不支持的兑换类型：{etype}（本脚本仅支持 PetOpen / PetGain）"
        else:
            st = item_state(raw, idx)
            row["shopState"] = st
            if st["claimed"]:
                blocked = "商品已兑换/已开启，禁止重复兑换"
            elif st["tl"] >= int(meta.get("limit") or 1):
                blocked = "商品可兑换次数已用尽"
            elif (int(currencies.get(int(meta.get("daibiId") or 0), 0)) - spent.get(int(meta.get("daibiId") or 0), 0)) < int(meta.get("cost") or 0):
                blocked = "代币余额不足（按本批前序兑换累计计算）"
            elif any(int(p.get("raceId") or 0) == int(meta.get("raceId") or 0) for p in pets):
                blocked = f"目标精灵已拥有（raceId={meta.get('raceId')}），禁止重复兑换"
        if not blocked and etype == "PetOpen":
            pre_race = int(meta.get("prereqRaceId") or 0)
            if pre_race <= 0:
                blocked = "缺少进化前置 raceId 元数据"
            else:
                pred = find_prereq(pets, pre_race)
                if not pred:
                    blocked = f"未拥有进化前置：{meta.get('prereqName') or pre_race}（raceId={pre_race}）"
                else:
                    evo = evo_config.get(str(int(meta.get("raceId") or 0))) or {}
                    evi = int(evo.get("cmdEvoId") or 0)
                    req = [int(x) for x in (evo.get("requiredRaces") or [])]
                    if evi <= 0:
                        blocked = f"官方进化配置缺少 cmdEvoId：raceId={meta.get('raceId')}"
                    elif req and pre_race not in req:
                        blocked = f"官方进化配置前置不匹配：需要 {req}，当前 {pre_race}"
                    row.update({
                        "pi": int(pred["id"]), "predLevel": int(pred.get("level") or 0),
                        "predBag": pred.get("bag") or "pack", "needsMoveToBag": pred.get("bag") != "pack",
                        "ri": int(meta.get("raceId") or 0), "evi": evi,
                    })
                    if pred.get("bag") != "pack" and capacity > 0 and pack_count >= capacity:
                        blocked = f"背包已满（{pack_count}/{capacity}），无法把前置形态取回背包"
                    else:
                        if pred.get("bag") != "pack":
                            pack_count += 1
        if blocked:
            row["action"] = "blocked"
            row["blockedReason"] = blocked
            plan["errors"].append(f"{idx} {meta.get('name')}: {blocked}")
        else:
            row["action"] = "exchange"
            if etype == "PetOpen":
                row["action"] = "exchange_then_evolve"
            spent[int(meta.get("daibiId") or 0)] = spent.get(int(meta.get("daibiId") or 0), 0) + int(meta.get("cost") or 0)
        plan["items"].append(row)
    plan["canApply"] = not plan["errors"] and bool(plan["items"])
    return plan


def activity_type_label(etype: str) -> str:
    return {"PetOpen": "开启进化", "PetGain": "直接获得", "Choice": "任选"}.get(etype, "未知")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="回归兑换商店精灵兑换+进化接口包装（默认只读预览，--apply 才写入）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    grp.add_argument("--headless", action="store_true", help="改用保存的账号凭据另起无头浏览器；仅用户允许时使用")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--items", required=True, help="要兑换/进化的回归兑换商品 index，逗号分隔（如 165,172）")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换与进化写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="写前刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    args = ap.parse_args(argv)

    claim_check = load_module("aoqi_claim_check_for_reback_apply", "aoqi-claim-check.py")
    try:
        out_path = claim_check.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
    items = parse_items(args.items)
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task)

    meta_map = load_meta()
    evo_config = load_evo_config(args.evo_config)
    api = load_module("aoqi_api_for_reback_apply", "aoqi-api.py")
    refresh_mod = load_module("aoqi_preclaim_refresh_for_reback_apply", "aoqi-preclaim-refresh.py")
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
        snapshot = client.eval(build_read_js(args.wait_ms))
        result["snapshot"] = {
            "ok": snapshot.get("ok"), "errors": snapshot.get("errors") or [],
            "packCount": snapshot.get("packCount"), "capacity": snapshot.get("capacity"),
            "petCount": len(snapshot.get("pets") or []),
            "currencies": parse_currencies(snapshot.get("exchangeRaw") or {}),
            "exchangeRaw": snapshot.get("exchangeRaw"),
        }
        plan = plan_items(items, meta_map, evo_config, snapshot)
        result["plan"] = plan
        if snapshot.get("errors") or not snapshot.get("ok"):
            plan["canApply"] = False
            plan["errors"].extend(f"snapshot: {x}" for x in (snapshot.get("errors") or ["exchange getInfo failed"]))
        owned_refresh = None
        if args.apply and plan.get("canApply"):
            try:
                owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                    snapshot, out_path=args.owned_out, source="aoqi-reback-exchange-apply prewrite",
                )
                refresh_mod.require_refresh_ok(owned_refresh, "回归兑换/进化")
            except refresh_mod.RefreshError as e:
                owned_refresh = {"ok": False, "error": str(e)}
                plan["canApply"] = False
                result["applyError"] = f"写前拥有精灵刷新失败，未发送任何写请求：{e}"
        elif args.apply and not plan.get("canApply"):
            result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
        result["ownedRefresh"] = owned_refresh

        outcomes: list[dict[str, Any]] = []
        if args.apply and plan.get("canApply"):
            # 具体每步写前仍由 JS 与 gate 校验；发送后逐笔回读校验
            for row in plan["items"]:
                item_out: dict[str, Any] = {
                    "index": row["index"], "name": row.get("name"),
                    "action": row.get("action"), "exchange": None, "move": None, "evolve": None,
                    "verified": False, "errors": [],
                }
                guard_step(args.task, f"兑换：{row.get('name')}")
                ex = client.eval(build_exchange_js(row, args.wait_ms, args.throttle_ms))
                item_out["exchange"] = ex
                item_out["errors"].extend(x for x in (ex.get("errors") or []))
                if not ex.get("ok"):
                    outcomes.append(item_out)
                    break
                if row.get("action") == "exchange_then_evolve":
                    if row.get("needsMoveToBag"):
                        guard_step(args.task, f"确定：{row.get('name')}进化")
                        mv = client.eval(build_move_js(int(row["pi"]), args.wait_ms, args.throttle_ms))
                        item_out["move"] = mv
                        item_out["errors"].extend(x for x in (mv.get("errors") or []))
                        if not mv.get("ok"):
                            outcomes.append(item_out)
                            break
                    else:
                        guard_step(args.task, f"确定：{row.get('name')}进化")
                    ev = client.eval(build_evolve_js(int(row["pi"]), int(row["prereqRaceId"]),
                                                     int(row["ri"]), int(row["evi"]),
                                                     args.wait_ms, args.throttle_ms))
                    item_out["evolve"] = ev
                    item_out["errors"].extend(x for x in (ev.get("errors") or []))
                    if not ev.get("ok"):
                        outcomes.append(item_out)
                        break
                    item_out["verified"] = True
                else:
                    # PetGain：回读目标精灵已出现（兑换后 exchange 已校验 pv.po/pg；这里再确认快照）
                    guard_step(args.task, f"确定：{row.get('name')}兑换完成")
                    verify_snap = client.eval(build_read_js(args.wait_ms))
                    item_out["verifySnapshot"] = {
                        "ok": verify_snap.get("ok"), "errors": verify_snap.get("errors") or [],
                        "targetOwned": any(int(p.get("raceId") or 0) == int(row["ri"])
                                           for p in (verify_snap.get("pets") or [])),
                    }
                    if item_out["verifySnapshot"]["targetOwned"]:
                        item_out["verified"] = True
                    else:
                        item_out["errors"].append("回读背包/仓库未找到目标精灵")
                outcomes.append(item_out)
        result["outcomes"] = outcomes

        # 无论中途是否失败，都回读兑换商店与背包/仓库，并刷新拥有缓存避免“超时但实际成功”误判
        after_snapshot = client.eval(build_read_js(args.wait_ms))
        result["after"] = {
            "ok": after_snapshot.get("ok"), "errors": after_snapshot.get("errors") or [],
            "packCount": after_snapshot.get("packCount"), "capacity": after_snapshot.get("capacity"),
            "petCount": len(after_snapshot.get("pets") or []),
            "currencies": parse_currencies(after_snapshot.get("exchangeRaw") or {}),
            "items": {str(i): item_state(after_snapshot.get("exchangeRaw") or {}, i) for i in items},
            "readAt": after_snapshot.get("readAt"),
        }
        if args.apply:
            try:
                result["ownedRefreshAfter"] = refresh_mod.refresh_owned_from_snapshot(
                    after_snapshot, out_path=args.owned_out, source="aoqi-reback-exchange-apply readback",
                )
            except refresh_mod.RefreshError as e:
                result["ownedRefreshAfter"] = {"ok": False, "error": str(e)}

    if args.apply:
        final_status = bool(
            plan.get("canApply") and not result.get("applyError")
            and len(outcomes) == len(plan["items"]) and all(o.get("verified") for o in outcomes)
        )
    else:
        final_status = bool(plan.get("canApply"))
    result["ok"] = final_status
    result["elapsedSec"] = round(time.time() - started, 1)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
        f.write("\n")
    summary = {
        "ok": final_status, "applied": bool(args.apply), "out": out_path,
        "items": [
            {"index": r["index"], "name": r.get("name"), "action": r.get("action"),
             "blockedReason": r.get("blockedReason"), "cost": r.get("cost")}
            for r in plan.get("items", [])
        ],
        "currenciesBefore": plan.get("currencies"),
        "currenciesAfter": (result.get("after") or {}).get("currencies"),
        "outcomes": [
            {"index": o["index"], "name": o.get("name"), "verified": o.get("verified"),
             "errors": o.get("errors")} for o in outcomes
        ],
        "errors": list(plan.get("errors") or []) + ([result.get("applyError")] if result.get("applyError") else []),
        "ownedRefresh": owned_refresh,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if final_status else 2


if __name__ == "__main__":
    sys.exit(main())
