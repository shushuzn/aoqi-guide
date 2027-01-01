#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-evo.py 通用精灵进化/新获得（1022_1，PetEvoPanelClient.evoPet）接口包装。

默认只读预览；只有显式 `--apply --user-said <用户原话>` 才写入；目标 raceId 已拥有时拒绝规划重复进化或直接新获得：
1. 先实时读取背包 + 仓库并刷新仓库外拥有缓存（`aoqi-preclaim-refresh.py` 门禁），刷新失败零写入中止；
2. 校验目标 `raceId` 的官方进化配置（`docs/data/pet-evo-config.json` 的 `evoType / requiredRaces / cmdEvoId`）：
   - `evoType=2` 仅放入进化：必须有 `requiredRaces` 前置形态，发送 `pi=<前置实例>, ch:1`；
   - `evoType=3` 新获得或进化：有前置时优先放入进化；无前置或显式 `--pi -1` 时发送
     `pi=-1, ch:0` 直接新获得（前提是游戏内该精灵 `PetOpen` 面板已开启，例如逐梦之途节点奖励已领取）；
   - `evoType=1` 仅新获得：只允许 `pi=-1, ch:0`；
3. 前置在仓库时先 `PetDataService.sendPet2Package` 取回背包（直接新获得不需要取回）；
4. 发送 `1022_1 {ci, pi, ri, evi, ch}`，失败不重试；
5. 无论成败都重新读取背包 + 仓库做回读校验，结果只写仓库外 JSON。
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
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-pet-evo.json")
EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
CMD_EVO = "1022_1"


class EvoError(Exception):
    pass


def load_api_module():
    return api_client


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402


def load_evo_config(path: str) -> dict[str, Any]:
    try:
        data = WRITE_UTILS.load_json_object(path, label="官方精灵进化配置")
    except ValueError as exc:
        raise EvoError(f"进化配置无效：{path}：{exc}") from exc
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise EvoError(f"进化配置无效：{path}")
    for key, row in entries.items():
        if not isinstance(row, dict):
            raise EvoError(f"进化配置条目无效：{path} entries[{key!r}] 必须是对象")
    return entries


def wait_ready_js(timeout_ms: int = 15000) -> str:
    return f"""(() => {{
  const deadline = Date.now() + {int(timeout_ms)};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  return (async () => {{
    let lastErr = '';
    while (Date.now() < deadline) {{
      try {{
        const A = window.AQLib;
        const SC = A && A.ServiceContainer;
        if (!A || !SC) throw new Error('AQLib/ServiceContainer 未就绪');
        const sock = A.SocketClient && A.SocketClient.instance;
        const pd = SC.getService('PetDataService');
        const ws = SC.getService('PetWarehouseService');
        const ps = pd && pd.getMyPets(0, false);
        if (sock && ws && Array.isArray(ps)) return {{ ok: true, packCount: ps.length }};
      }} catch (e) {{ lastErr = String(e && e.message || e); }}
      await sleep(200);
    }}
    return {{ ok: false, error: '等待服务就绪超时: ' + lastErr }};
  }})();
}})()"""


APPLY_JS_TEMPLATE = r"""(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const pd = SC && SC.getService('PetDataService');
  const ws = SC && SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const waitMs = Math.max(1000, Number(cfg.waitMs) || 8000);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const out = {ok: false, move: null, response: null, writeResponseClass: null,
               writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, after: null, errors: []};
  if (!A || !SC || !pd || !ws || PK_PET !== 0) {
    out.errors.push('服务或常量未就绪: PK_PET=' + PK_PET);
    return out;
  }
  const slim = (p, bag) => ({
    id: Number((p && (p.id || p._nPetId)) || 0),
    raceId: Number((p && p.raceId) || 0),
    name: String((p && (p.name || p._sName)) || ''),
    level: Number((p && p.level) || 0),
    bag: bag,
  });
__WRITE_RESP_CLASSIFIER__
  const respOk = (r) => classifyWriteResp(r, true).ok;
  const respErr = (r) => classifyWriteResp(r, true).error || 'unknown';
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient.instance;
    let done = false;
    const cleanup = () => { try { sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
    const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
    const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, waitMs);
    try {
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) {
      if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e)});
    }
  });
  const waitSeq = (action) => new Promise((resolve) => {
    const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
    let done = false;
    const onEvt = () => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} clearTimeout(t); resolve({ok: true}); };
    const t = setTimeout(() => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} resolve({ok: false, error: 'PACK_SEQUENCE_UPDATE timeout'}); }, waitMs);
    try {
      if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
      pd.addEventListener(evt, onEvt);
      action();
    } catch (e) { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e2) {} clearTimeout(t); resolve({ok: false, error: (e && e.message) || String(e)}); }
  });
  const mapPetsChecked = (list, bag, label) => {
    const rows = [];
    if (!Array.isArray(list)) { out.errors.push(label + ' 返回不是数组'); return rows; }
    list.forEach((p, idx) => {
      const rec = slim(p, bag);
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push(label + '[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      rows.push(rec);
    });
    return rows;
  };
  const listPack = () => mapPetsChecked(pd.getMyPets(PK_PET, false), 'pack', 'pack');
  const listWarehouse = () => new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
    const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), waitMs);
    try { ws.viewAllPetInWarehouse((list) => finish({list: mapPetsChecked(list, 'vip', 'warehouse')})); }
    catch (e) { finish({__error: (e && e.message) || String(e)}); }
  });
  const ri0 = Number(cfg.ri), pi0 = Number(cfg.pi), evi0 = Number(cfg.evi);
  const ch0 = Number(cfg.ch), predRace0 = Number(cfg.predRace || 0);
  if (!(ri0 > 0) || !(evi0 > 0) || (ch0 !== 0 && ch0 !== 1)) {
    out.errors.push('1022_1 负载参数非法');
  } else if (ch0 === 0 && (pi0 !== -1 || predRace0 !== 0 || cfg.needsMoveToBag)) {
    out.errors.push('直接新获得负载不合法：ch=0 需 pi=-1、无前置 raceId 且无需取回');
  } else if (ch0 === 1 && (!(pi0 > 0) || !(predRace0 > 0) || predRace0 === ri0)) {
    out.errors.push('进化负载不合法：ch=1 需有效前置实例与前置 raceId');
  }
  let predLive = null;
  if (out.errors.length === 0) {
    const pack0 = listPack();
    const wh0 = await listWarehouse();
    if (wh0.__error) out.errors.push('写前读取仓库失败: ' + wh0.__error);
    else {
      const all0 = pack0.concat(wh0.list || []);
      if (all0.some((p) => p.raceId === ri0)) {
        out.errors.push('写前目标精灵已拥有 raceId=' + ri0 + '，拒绝重复发送 1022_1');
      } else if (ch0 === 1) {
        predLive = all0.find((p) => p.id === pi0) || null;
        if (!predLive) out.errors.push('写前未找到前置实例 id=' + pi0);
        else if (predLive.raceId !== predRace0) {
          out.errors.push('写前前置实例 id=' + pi0 + ' raceId=' + predLive.raceId + ' 与预期 ' + predRace0 + ' 不一致');
        } else if (predLive.bag !== 'pack' && !cfg.needsMoveToBag) {
          out.errors.push('写前前置实例在仓库，计划未包含取回背包步骤');
        }
      } else {
        const req = (cfg.prereqRaces || []).map(Number).filter((rid) => rid > 0);
        const stale = req.find((rid) => all0.some((p) => p.raceId === rid));
        if (stale) out.errors.push('写前已拥有前置形态 raceId=' + stale + '，直接新获得计划已过期，拒绝发送 1022_1');
      }
    }
  }
  if (out.errors.length === 0 && ch0 === 1 && cfg.needsMoveToBag && predLive && predLive.bag !== 'pack') {
    const res = await waitSeq(() => pd.sendPet2Package(pi0, PK_PET));
    out.move = {ok: !!res.ok, error: res.error || null};
    if (!res.ok) { out.errors.push('前置取回背包失败: ' + res.error); }
    if (out.errors.length === 0) {
      await sleep(300);
      const moved = listPack().find((p) => p.id === pi0);
      if (!moved) out.errors.push('前置取回背包后仍未在背包找到');
      else if (moved.raceId !== predRace0) out.errors.push('前置取回背包后 raceId=' + moved.raceId + ' 与预期 ' + predRace0 + ' 不一致');
    }
  } else if (out.errors.length === 0 && ch0 === 1 && cfg.needsMoveToBag) {
    out.move = {ok: true, skipped: 'already_in_pack'};
  }
  if (out.errors.length === 0) {
    try {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
      const payload = {ci: A.ActUtil.getNewChangeSetId(), pi: Number(cfg.pi), ri: Number(cfg.ri), evi: Number(cfg.evi), ch: __CH__};
      out.writeAttempted += 1;
      const resp = await xt('1022_1', payload);
      out.response = resp;
      const wc = classifyWriteResp(resp, true);
      out.writeResponseClass = wc;
      if (wc.ok) out.writeOk += 1;
      else if (wc.ambiguous) out.ambiguousWrite += 1;
      if (!wc.ok) out.errors.push('1022_1 写入失败: ' + respErr(resp));
    } catch (e) { out.errors.push('构造/发送 1022_1 失败: ' + ((e && e.message) || String(e))); }
  }
  try {
    await sleep(400);
    const pack = listPack();
    const wh = await listWarehouse();
    if (wh.__error) out.errors.push('回读仓库失败: ' + wh.__error);
    out.after = {pack: pack, warehouse: wh.list || []};
  } catch (e) { out.errors.push('回读失败: ' + ((e && e.message) || String(e))); }
  out.ok = out.errors.length === 0;
  return out;
})()"""


def build_apply_js(plan: dict[str, Any], wait_ms: int = 10000) -> str:
    ch = int(plan.get("ch", 0 if plan.get("mode") == "new" else 1))
    cfg = {
        "pi": int(plan["pi"]),
        "ri": int(plan["targetRace"]),
        "evi": int(plan["evi"]),
        "ch": ch,
        "predRace": int(plan.get("predRace") or 0),
        "prereqRaces": [int(x) for x in (plan.get("requiredRaces") or [])],
        "needsMoveToBag": bool(plan.get("needsMoveToBag")),
        "waitMs": max(1000, int(wait_ms)),
    }
    template = WRITE_UTILS.inject_write_resp_classifier(APPLY_JS_TEMPLATE)
    template = template.replace("__CH__", str(ch))
    return template.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def find_pet(pets: list[dict[str, Any]], pet_id: int) -> dict[str, Any] | None:
    for p in pets:
        if int(p.get("id") or 0) == int(pet_id):
            return p
    return None


def resolve_evo_type(entry: dict[str, Any], required: list[int] | None = None) -> int:
    """解析官方 evoType；兼容旧配置/测试夹具缺少 evoType 时按明示标签与前置字段保守推断。"""
    req = required if required is not None else [int(x) for x in (entry.get("requiredRaces") or []) if int(x) > 0]
    raw = entry.get("evoType")
    label = str(entry.get("evoTypeLabel") or "")
    if raw is None or raw == "":
        if "新获得" in label and "进化" in label:
            return 3
        if "新获得" in label:
            return 1
        if req:
            return 2
        raise EvoError("官方配置缺少 evoType、requiredRaces 与可推断的获得路线标签，拒绝猜测进化条件")
    try:
        evo_type = int(raw)
    except (TypeError, ValueError):
        raise EvoError(f"官方配置 evoType={raw!r} 非法，拒绝猜测获得路线")
    if evo_type not in (1, 2, 3):
        raise EvoError(f"官方配置 evoType={evo_type} 不在 1/2/3 范围，拒绝猜测获得路线")
    return evo_type


def evaluate_evolve_state(entry: dict[str, Any], pets: list[dict[str, Any]], target_race: int,
                          pet_id: int | None = None) -> dict[str, Any]:
    """只读判定目标是否已进化：供写响应不确定后的复核使用，不发送任何写请求。"""
    required = [int(x) for x in (entry.get("requiredRaces") or []) if int(x) > 0]
    try:
        evo_type = resolve_evo_type(entry, required)
    except EvoError:
        evo_type = 0
    can_new = evo_type in (1, 3)
    target_count = sum(1 for p in pets if int(p.get("raceId") or 0) == int(target_race))
    target_owned = target_count > 0
    explicit_pi = int(pet_id) if pet_id is not None and int(pet_id) >= 0 else None
    found = find_pet(pets, explicit_pi) if explicit_pi is not None else None
    pi_race = int(found.get("raceId") or 0) if found else None
    cands = [p for p in pets if int(p.get("raceId") or 0) in required]
    state: dict[str, Any] = {
        "targetRace": int(target_race),
        "targetOwned": target_owned,
        "targetCount": target_count,
        "pi": explicit_pi if explicit_pi is not None else (int(pet_id) if pet_id is not None else None),
        "piFound": bool(found),
        "piRaceId": pi_race,
        "requiredRaces": required,
        "requiredFoundCount": len(cands),
        "canNew": can_new,
        "verdict": "unknown",
        "confidence": "low",
        "reason": "只读快照不足以判断目标是否已进化",
    }
    if explicit_pi is not None:
        if found:
            if pi_race == int(target_race):
                state.update({
                    "verdict": "already_evolved",
                    "confidence": "high",
                    "reason": f"前置实例 {explicit_pi} 当前 raceId={pi_race}，已变为目标精灵",
                })
            elif pi_race in required:
                if target_owned:
                    state.update({
                        "verdict": "target_owned",
                        "confidence": "high",
                        "reason": (
                            f"目标 raceId={target_race} 已拥有 {target_count} 只，且前置实例 {explicit_pi} "
                            f"仍为 raceId={pi_race}；不再重复规划进化"
                        ),
                    })
                else:
                    state.update({
                        "verdict": "not_evolved",
                        "confidence": "high",
                        "reason": f"前置实例 {explicit_pi} 仍为 requiredRaces 中的 raceId={pi_race}，尚未进化",
                    })
            else:
                state.update({
                    "verdict": "unknown",
                    "confidence": "low",
                    "reason": f"实例 {explicit_pi} 当前 raceId={pi_race}，既不是目标 {target_race} 也不在 requiredRaces={required} 中",
                })
        elif target_owned:
            state.update({
                "verdict": "already_evolved",
                "confidence": "medium",
                "reason": f"未找到前置实例 {explicit_pi}，但目标 raceId={target_race} 已拥有 {target_count} 只，可能已完成进化",
            })
        else:
            state.update({
                "verdict": "unknown",
                "confidence": "low",
                "reason": f"未找到前置实例 {explicit_pi} 且未拥有目标 raceId={target_race}，无法确认是否已进化",
            })
    elif pet_id is not None and int(pet_id) == -1:
        if target_owned:
            state.update({
                "verdict": "already_evolved",
                "confidence": "medium",
                "reason": f"直接新获得目标 raceId={target_race} 已拥有 {target_count} 只，可能已完成",
            })
        else:
            state.update({
                "verdict": "not_evolved",
                "confidence": "medium",
                "reason": f"未拥有目标 raceId={target_race}，直接新获得尚未生效",
            })
    elif cands:
        state.update({
            "verdict": "not_evolved",
            "confidence": "high",
            "reason": f"仍拥有 requiredRaces={required} 的前置精灵 {len(cands)} 只，尚未检测到进化消耗",
        })
    elif target_owned:
        state.update({
            "verdict": "already_evolved",
            "confidence": "medium",
            "reason": f"未找到 requiredRaces={required} 的前置精灵，且已拥有目标 raceId={target_race} {target_count} 只，可能已完成进化",
        })
    elif can_new:
        state.update({
            "verdict": "not_evolved",
            "confidence": "medium",
            "reason": f"未拥有目标 raceId={target_race} 且支持直接新获得，目标尚未获得",
        })
    return state


def plan_evolve(entry: dict[str, Any], pets: list[dict[str, Any]], target_race: int,
                pet_id: int | None, evi: int | None = None) -> dict[str, Any]:
    required = [int(x) for x in (entry.get("requiredRaces") or []) if int(x) > 0]
    evo_type = resolve_evo_type(entry, required)
    evo_label = str(entry.get("evoTypeLabel") or "")
    can_new = evo_type in (1, 3)
    can_evolve = evo_type in (2, 3)
    if not required and not can_new:
        raise EvoError("官方配置缺少 requiredRaces，拒绝猜测进化条件")
    cfg_evi = int(entry.get("cmdEvoId") or 0)
    if not cfg_evi:
        raise EvoError("官方配置缺少 cmdEvoId，拒绝猜测进化命令")
    if evi is not None and int(evi) != cfg_evi:
        raise EvoError(f"--evi={evi} 与官方 cmdEvoId={cfg_evi} 不一致")
    target_before = sum(1 for p in pets if int(p.get("raceId") or 0) == int(target_race))
    if target_before > 0:
        raise EvoError(
            f"目标精灵 raceId={target_race} 已拥有 {target_before} 只，拒绝重复规划进化或直接新获得"
        )
    pred: dict[str, Any] | None = None
    cands = [p for p in pets if int(p.get("raceId") or 0) in required]
    direct_new = False
    if evo_type == 1:
        if pet_id is not None and int(pet_id) != -1:
            raise EvoError(f"官方 evoType=1 仅支持直接新获得，禁止指定实例 {pet_id} 放入进化")
        direct_new = True
    elif pet_id is not None and int(pet_id) == -1:
        if not can_new:
            raise EvoError(
                f"目标 {target_race} 的官方 evoType={evo_type}（{evo_label or '未知'}）不支持直接新获得，"
                f"必须使用 requiredRaces={required} 的前置形态放入进化"
            )
        if evo_type == 3 and cands:
            raise EvoError(
                f"官方 evoType=3 且账号已拥有前置形态 raceId={required}，固定走前置进化（不保留前置），"
                "禁止用 --pet -1 强行直接新获得"
            )
        direct_new = True
    elif pet_id is not None:
        if not can_evolve:
            raise EvoError(f"官方 evoType={evo_type} 不允许放入前置进化")
        pred = find_pet(pets, int(pet_id))
        if not pred:
            raise EvoError(f"背包/仓库未找到精灵实例 {pet_id}（可能缓存过期或实例不存在）")
        if int(pred.get("raceId") or 0) not in required:
            raise EvoError(f"实例 {pet_id} 的 raceId={pred.get('raceId')} 不在官方 requiredRaces={required} 中")
    elif evo_type == 1:
        direct_new = True
    elif cands:
        cands.sort(key=lambda p: (0 if p.get("bag") == "pack" else 1, -int(p.get("level") or 0), int(p.get("id") or 0)))
        pred = cands[0]
    elif can_new:
        direct_new = True
    else:
        raise EvoError(f"未拥有可放入进化的前置形态 requiredRaces={required}")
    base = {
        "targetRace": int(target_race),
        "targetName": str(entry.get("name") or ""),
        "evi": cfg_evi,
        "evoType": evo_type,
        "evoTypeLabel": evo_label,
        "requiredRaces": required,
        "requiredNames": entry.get("requiredNames") or [],
        "targetCountBefore": target_before,
    }
    if direct_new:
        base.update({
            "mode": "new",
            "ch": 0,
            "pi": -1,
            "predRace": 0,
            "predName": "",
            "predLevel": 0,
            "predBag": "",
            "needsMoveToBag": False,
            "predCountBefore": 0,
            "note": "官方 evoType 支持直接新获得（pi=-1, ch=0）；需游戏内 PetOpen 面板已开启",
        })
        return base
    assert pred is not None
    base.update({
        "mode": "evolve",
        "ch": 1,
        "pi": int(pred["id"]),
        "predRace": int(pred.get("raceId") or 0),
        "predName": str(pred.get("name") or ""),
        "predLevel": int(pred.get("level") or 0),
        "predBag": str(pred.get("bag") or ""),
        "needsMoveToBag": str(pred.get("bag") or "") != "pack",
        "predCountBefore": sum(1 for p in pets if int(p.get("raceId") or 0) == int(pred.get("raceId") or 0)),
    })
    return base


def verify_after(plan: dict[str, Any], apply_result: dict[str, Any],
                 after_pets: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    pi = int(plan.get("pi") or 0)
    ri = int(plan.get("targetRace") or 0)
    pred_race = int(plan.get("predRace") or 0)
    target_after = [p for p in after_pets if int(p.get("raceId") or 0) == ri]
    pi_now = find_pet(after_pets, pi)
    pred_after = sum(1 for p in after_pets if int(p.get("raceId") or 0) == pred_race)
    target_before = int(plan.get("targetCountBefore") or 0)
    pred_before = int(plan.get("predCountBefore") or 0)
    if not target_after:
        errors.append(f"回读背包与仓库均未找到目标精灵 raceId={ri}")
    if plan.get("mode") == "new":
        if len(target_after) <= target_before:
            errors.append(f"直接新获得后目标精灵数量未增加：before={target_before} after={len(target_after)}")
        return (len(errors) == 0), errors
    pi_became_target = bool(pi_now and int(pi_now.get("raceId") or 0) == ri)
    if not pi_became_target and len(target_after) <= target_before:
        errors.append(f"目标精灵数量未增加：before={target_before} after={len(target_after)}")
    if not pi_became_target and pred_before > 0 and pred_after >= pred_before:
        errors.append(f"前置精灵数量未减少：before={pred_before} after={pred_after}")
    return (len(errors) == 0), errors


def refresh_owned_after_apply(preclaim: Any, after: Any, out_path: str | None = None) -> dict[str, Any]:
    """把 1022_1 写后回读到的背包/仓库快照写回拥有缓存，避免缓存停留在进化前。"""
    if not isinstance(after, dict):
        return {"ok": False, "error": "缺少写后背包/仓库快照，未刷新拥有缓存"}
    snapshot = {"pack": after.get("pack"), "warehouse": after.get("warehouse")}
    try:
        pets = preclaim.snapshot_pets(snapshot)
        if not pets:
            return {"ok": False, "error": "写后快照为空，未刷新拥有缓存"}
        return preclaim.refresh_owned_from_snapshot(
            snapshot, out_path=out_path, source="aoqi-pet-evo postwrite"
        )
    except Exception as e:
        return {"ok": False, "error": str(e)}


def add_owned_refresh_warning(result: dict[str, Any], info: Any) -> dict[str, Any]:
    """写后拥有缓存刷新失败或候选池刷新失败时记录警告；缓存失败额外标记 cacheStale。"""
    warnings = result.setdefault("warnings", [])
    for msg in WRITE_UTILS.refresh_warning_messages(info):
        if msg not in warnings:
            warnings.append(msg)
    if isinstance(info, dict) and info.get("ok") is True:
        return result
    detail = info.get("error") if isinstance(info, dict) else "缺少写后刷新结果"
    msg = "写后拥有缓存刷新失败：" + str(detail or "未知错误")
    if msg not in warnings:
        warnings.append(msg)
    result["cacheStale"] = True
    return result


def result_exit_code(result: dict[str, Any], strict_refresh: bool = False) -> int:
    return WRITE_UTILS.result_exit_code(bool(result.get("ok")), bool(result.get("cacheStale")), bool(strict_refresh))


def write_json(path: str, data: dict[str, Any]) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=1)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="奥奇传说精灵进化 1022_1 接口包装（默认只读预览）")
    ap.add_argument("--ri", type=int, required=True, help="目标进化后精灵 raceId，例如 6547")
    ap.add_argument("--pi", type=int, help="放入进化的前置精灵实例 id；省略自动匹配 requiredRaces（无前置且 evoType 支持时直接新获得）；-1 强制直接新获得（pi=-1, ch=0）")
    ap.add_argument("--evi", type=int, help="官方 pet-evo-config 的 cmdEvoId；省略时按目标 raceId 自动读取")
    ap.add_argument("--apply", action="store_true", help="发送 1022_1 写入（必须同时提供 --user-said）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--owned-out", default=os.path.join(os.path.dirname(REPO), "aoqi-owned.json"),
                    help="写前刷新拥有缓存的输出路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--wait-ms", type=int, default=10000, help="等待接口回包毫秒数（默认 10000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")
    api = load_api_module()
    preclaim = load_module("aoqi_preclaim_for_pet_evo", "aoqi-preclaim-refresh.py")
    try:
        entries = load_evo_config(EVO_CONFIG)
    except Exception as e:
        raise SystemExit(str(e))
    entry = entries.get(str(args.ri))
    if not isinstance(entry, dict):
        raise SystemExit(f"官方 pet-evo-config 中没有目标 raceId={args.ri}")

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "ok": False, "op": "evolve", "command": CMD_EVO, "applied": False,
        "targetRace": args.ri, "targetName": entry.get("name"), "plan": None,
        "ownedRefresh": None, "ownedRefreshAfter": None, "writeResponse": None, "after": None, "verify": None,
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0, "ambiguousPendingWrite": 0,
        "verifiedByReadback": False, "ambiguousConfirmedByReadback": False,
        "errors": [], "warnings": [], "cacheStale": False, "schema": "aoqi-pet-evo/1",
    }
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60, settle_sec=0,
    )
    try:
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        with client:
            t0 = time.time()
            ready = client.eval(wait_ready_js(args.wait_ms))
            if not isinstance(ready, dict) or not ready.get("ok"):
                raise EvoError(f"服务未就绪：{(ready or {}).get('error') if isinstance(ready, dict) else ready}")
            timings["readySec"] = round(time.time() - t0, 2)
            t0 = time.time()
            snapshot = client.eval(preclaim.build_owned_read_js(args.wait_ms))
            timings["snapshotSec"] = round(time.time() - t0, 2)
            if not isinstance(snapshot, dict) or not snapshot.get("ok"):
                raise EvoError(f"读取背包/仓库失败：{(snapshot or {}).get('errors') if isinstance(snapshot, dict) else snapshot}")
            before_pets = preclaim.snapshot_pets(snapshot)
            state = evaluate_evolve_state(entry, before_pets, args.ri, args.pi)
            result["state"] = state
            plan = None
            try:
                plan = plan_evolve(entry, before_pets, args.ri, args.pi, args.evi)
            except EvoError as e:
                evi_bad = args.evi is not None and int(args.evi) != int(entry.get("cmdEvoId") or 0)
                if state.get("verdict") == "already_evolved" and not evi_bad:
                    result["alreadyEvolved"] = True
                    result["note"] = state.get("reason")
                    if not args.apply:
                        result["ok"] = True
                    else:
                        result["errors"] = [
                            f"{e}；只读状态判定：{state.get('reason')}（目标已处于进化后状态，未发送写请求，勿重复写）"
                        ]
                else:
                    raise EvoError(
                        f"{e}；只读状态判定 verdict={state.get('verdict')}：{state.get('reason')}"
                    )
            result["plan"] = plan
            if plan is not None:
                result["before"] = {
                    "matchedPet": find_pet(before_pets, plan["pi"]),
                    "targetCount": plan["targetCountBefore"],
                    "predCount": plan["predCountBefore"],
                }
            if plan is None:
                pass
            elif not args.apply:
                result["ok"] = True
            else:
                refresh = preclaim.refresh_owned_from_snapshot(
                    snapshot, out_path=args.owned_out, source="aoqi-pet-evo preclaim"
                )
                result["ownedRefresh"] = refresh
                add_owned_refresh_warning(result, refresh)
                preclaim.require_refresh_ok(refresh, action="精灵进化")
                t0 = time.time()
                ar = client.eval(build_apply_js(plan, args.wait_ms))
                timings["applySec"] = round(time.time() - t0, 2)
                result["writeResponse"] = {
                    "ok": bool(isinstance(ar, dict) and ar.get("ok")),
                    "response": (ar or {}).get("response") if isinstance(ar, dict) else None,
                    "move": (ar or {}).get("move") if isinstance(ar, dict) else None,
                    "errors": (ar or {}).get("errors") if isinstance(ar, dict) else ["empty result"],
                }
                after = (ar or {}).get("after") if isinstance(ar, dict) else None
                after_pets = []
                after_parse_error = None
                if isinstance(after, dict):
                    try:
                        after_pets = preclaim.snapshot_pets(
                            {"pack": after.get("pack"), "warehouse": after.get("warehouse")})
                    except Exception as exc:  # noqa: BLE001
                        after_parse_error = str(exc)
                        if isinstance(result["writeResponse"].get("errors"), list):
                            result["writeResponse"]["errors"].append(f"写后回读快照记录非法：{exc}")
                result["after"] = {"pets": after_pets}
                if after_parse_error:
                    result["after"]["error"] = after_parse_error
                result["stateAfter"] = evaluate_evolve_state(entry, after_pets, args.ri, plan["pi"])
                resp = result["writeResponse"].get("response") if isinstance(result["writeResponse"], dict) else None
                resp_class = WRITE_UTILS.classify_write_resp(resp, require_r=True)
                if isinstance(ar, dict) and "writeAttempted" in ar:
                    write_attempted = int(ar.get("writeAttempted") or 0)
                    write_ok = int(ar.get("writeOk") or 0)
                    ambiguous_write = int(ar.get("ambiguousWrite") or 0)
                else:
                    write_attempted = 1 if resp is not None else 0
                    write_ok = 1 if (resp is not None and resp_class["ok"]) else 0
                    ambiguous_write = 1 if (resp is not None and resp_class["ambiguous"]) else 0
                result["writeAttempted"] = write_attempted
                result["writeOk"] = write_ok
                result["ambiguousWrite"] = ambiguous_write
                write_resp = result["writeResponse"]
                write_resp["class"] = resp_class
                write_resp["writeAttempted"] = write_attempted
                write_resp["writeOk"] = write_ok
                write_resp["ambiguousWrite"] = ambiguous_write
                js_errors = list(write_resp.get("errors") or [])
                other_errors = [
                    e for e in js_errors
                    if not str(e).startswith("1022_1 写入失败: ") and not str(e).startswith("构造/发送 1022_1 失败: ")
                ]
                verified, v_errors = verify_after(plan, ar if isinstance(ar, dict) else {}, after_pets)
                response_ok = bool(resp_class["ok"])
                readback_confirmed = bool(resp_class["ambiguous"] and ambiguous_write > 0 and verified and not other_errors)
                consumed_ok = bool(not other_errors and (response_ok or readback_confirmed) and verified)
                result["verifiedByReadback"] = readback_confirmed
                result["ambiguousConfirmedByReadback"] = readback_confirmed
                result["ambiguousConfirmedWrite"] = 1 if readback_confirmed else 0
                write_resp["confirmedByReadback"] = readback_confirmed
                write_resp["effectiveOk"] = consumed_ok
                result["verify"] = {"verified": consumed_ok, "errors": v_errors}
                result["applied"] = True
                if readback_confirmed:
                    msg = ("写响应不确定（" + str(resp_class.get("error") or "unknown")
                           + "），但写后背包/仓库回读已证明进化完成，已按回读确认成功")
                    if msg not in result["warnings"]:
                        result["warnings"].append(msg)
                result["ownedRefreshAfter"] = refresh_owned_after_apply(preclaim, after, args.owned_out)
                add_owned_refresh_warning(result, result["ownedRefreshAfter"])
                if consumed_ok:
                    result["ok"] = True
                else:
                    errs: list[str] = []
                    if other_errors:
                        errs.extend(other_errors)
                    if not response_ok and not readback_confirmed:
                        errs.extend(list(js_errors or ["1022_1 响应失败"]))
                    if not verified:
                        errs.extend(v_errors)
                    result["errors"] = errs or ["1022_1 响应失败"]
    except EvoError as e:
        result["errors"] = [str(e)]
    except Exception as e:
        result["errors"] = [f"unexpected: {e}"]
    finally:
        try:
            client.close()
        except Exception:
            pass
    result["userSaid"] = args.user_said
    result["elapsedSec"] = round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 2)
    timings["totalSec"] = result["elapsedSec"]
    result["timings"] = timings
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核进化结果")
    result["ambiguousConfirmedByReadback"] = result["verifiedByReadback"]
    write_json(out_path, result)
    if result.get("ok"):
        p = result.get("plan") or {}
        if result.get("alreadyEvolved") and not p:
            print(f"只读复核：目标 {args.ri} {entry.get('name')} 已处于目标状态：{result.get('note')}")
        else:
            if p.get("mode") == "new":
                mode_text = f"直接新获得 pi=-1 ch=0（PetOpen 需已开启） -> evi={p.get('evi')}"
            else:
                mode_text = (f"前置实例 {p.get('pi')}（{p.get('predName')} Lv{p.get('predLevel')}，{p.get('predBag')}）"
                             f" -> evi={p.get('evi')}")
            print(f"目标 {p.get('targetRace')} {p.get('targetName')}：{mode_text}，"
                  f"{'已执行并回读通过' if result.get('applied') else '只读预览，未写入'}")
    else:
        print("失败：" + "；".join(result.get("errors") or []), file=sys.stderr)
    if result.get("warnings"):
        print("警告：" + "；".join(str(w) for w in result["warnings"]), file=sys.stderr)
    timing_text = " ".join(f"{k}={v}s" for k, v in timings.items())
    print(f"已写入 {out_path}（{timing_text}）", file=sys.stderr)
    return result_exit_code(result, bool(args.strict_refresh))


if __name__ == "__main__":
    raise SystemExit(main())