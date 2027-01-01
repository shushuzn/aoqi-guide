#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""领取「点亮文字」活动精灵：默认只读预览，--apply 才发送 1022_1 领取/进化请求。

当前覆盖在期「点亮文字」活动入口：
- lingchuvictoria（凛霜誓刃·维多利亚）

已结束的旧活动（lingchukala/lingchuuriel/lingchuxi/lingchuzhugeliang）已移除；
旧活动候选由 `aoqi-claim-check.py` 标为 unsupported。

协议（来自 H5 客户端 `PetEvoPanelClient.evoPet`，XT 命令 `1022_1`）：
    {ci: 变更集 id, pi: 前置精灵实例 id 或 -1, ri: 目标 raceId,
     evi: 官方 petevoconfig 的 cmdEvoId, ch: 0 直接领取1级 / 1 放入进化}

安全约束：
- 默认只读：仅调用活动 getInfo、getMyPets、仓库列表，不发送任何写请求；
- `--apply` 必须同时给出 `--user-said` 和明确的 `--activities`（逗号分隔活动名）；
- 只处理显式点名的活动；不领取自选奖励、不购买、不消耗钻石；
- 自动路线（`--mode auto`）优先把已拥有的前置形态放入进化（官方提示：神运继承全部养成，
  非神运继承部分养成），否则直接领取 1 级；前置若在仓库，先调用
  `PetDataService.sendPet2Package` 取回背包再进化；
- 写请求逐只发送，任一失败立即停止且不重试；发送后无论成败都重新读取活动状态与背包/仓库
  做回读校验；结果 JSON 只能写到仓库外。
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
SCRIPTS = HERE
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-claim-apply.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_claim_apply", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
TARGET_ACTIVITY_RACE = {
    "lingchuvictoria": 7758,
    "lingchudiamonddante": 7763,
    "lingchublackdante": 7771,
    "sssxingjiangchallenge": 7752,
}
# 活动 -> (只读探针 key, 探针模式, 判定器, 判定参数)；活动状态必须由服务端 po/pg 等真实字段确认。
ACTIVITY_PROBE = {
    "lingchuvictoria": ("lingchuvictoria", "xt", "token_open", {"requiredTokens": 8}),
    "lingchudiamonddante": ("dante_diamond", "sa", "diamond_dante_diamond", {"costToken": 620}),
    "lingchublackdante": ("dante_black", "sa", "diamond_dante_black", {"costToken": 620}),
    "sssxingjiangchallenge": ("sssxingjiangchallenge", "sa", "xingjiang_open", {}),
}
SUPPORTED = list(TARGET_ACTIVITY_RACE)
REQUIRED_TOKENS = 8
EVO_CMD = "1022_1"

READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], activities: {}, pets: [], readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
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
  const slim = (p, bag) => ({
    id: Number((p && (p.id || p._nPetId)) || 0),
    raceId: Number((p && p.raceId) || 0),
    name: String((p && (p.name || p._sName)) || ''),
    level: Number((p && p.level) || 0),
    bag: bag
  });
  const pushPets = (list, bag, label) => {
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
  if (PK_PET !== 0 || !pd) {
    out.errors.push('bad constants: PK_PET=' + PK_PET);
    return out;
  }
  try { out.capacity = Number(pd.getPackCapacity()) || 0; } catch (e) { out.errors.push('capacity: ' + ((e && e.message) || String(e))); }
  try {
    const pack = pd.getMyPets(PK_PET, false);
    if (!Array.isArray(pack)) throw new Error('getMyPets 返回不是数组');
    out.packCount = pack.length;
    for (const rec of pushPets(pack, 'pack', 'pack')) out.pets.push(rec);
  } catch (e) { out.errors.push('pack: ' + ((e && e.message) || String(e))); }
  try {
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try {
        ws.viewAllPetInWarehouse((list) => finish({list: list}));
      } catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    if (!wh.__error) for (const rec of pushPets(wh.list, 'warehouse', 'warehouse')) out.pets.push(rec);
  } catch (e) { out.errors.push('warehouse svc: ' + ((e && e.message) || String(e))); }
  if (cfg.probes && cfg.probes.length) {
    for (const req of cfg.probes) {
      out.activities[req.key] = await xt(req.cmd, req.payload);
      if (cfg.readThrottleMs > 0) await sleep(cfg.readThrottleMs);
    }
  }
  out.ok = out.errors.length === 0;
  return out;
})()
"""

APPLY_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, applied: true, errors: [], moves: [], claims: [], after: null, writeAttempted: 0, writeOk: 0, ambiguousWrite: 0};
  if (!A || !A.ServiceContainer) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
  const waitMs = Math.max(1000, Number(cfg.waitMs) || 8000);
  const throttleMs = Math.max(0, Number(cfg.throttleMs) || 0);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const slim = (p, bag) => ({
    id: Number((p && (p.id || p._nPetId)) || 0),
    raceId: Number((p && p.raceId) || 0),
    name: String((p && (p.name || p._sName)) || ''),
    level: Number((p && p.level) || 0),
    bag: bag
  });
  const mapPets = (list, bag, label) => {
    const rows = [];
    if (!Array.isArray(list)) throw new Error(label + ' 返回不是数组');
    list.forEach((p, idx) => {
      const rec = slim(p, bag);
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        throw new Error(label + '[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
      }
      rows.push(rec);
    });
    return rows;
  };
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    return A.ActUtil.getNewChangeSetId();
  }
__WRITE_RESP_CLASSIFIER__
  function respOk(r) {
    return classifyWriteResp(r).ok;
  }
  function respErr(r) {
    return classifyWriteResp(r).error || 'unknown';
  }
  function xt(cmd, payload) {
    return new Promise((resolve) => {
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
  }
  function listPack() {
    return mapPets(pd.getMyPets(PK_PET, false), 'pack', 'pack');
  }
  function listWarehouse() {
    return new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), waitMs);
      try {
        ws.viewAllPetInWarehouse((list) => {
          try { finish({list: mapPets(list, 'warehouse', 'warehouse')}); }
          catch (e) { finish({__error: (e && e.message) || String(e)}); }
        });
      } catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
  }
  function waitSeq(action) {
    return new Promise((resolve) => {
      let done = false;
      const onEvt = () => {
        if (done) return;
        done = true;
        try { pd.removeEventListener(evt, onEvt); } catch (e) {}
        clearTimeout(t);
        resolve({ok: true});
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        try { pd.removeEventListener(evt, onEvt); } catch (e) {}
        resolve({ok: false, error: 'PACK_SEQUENCE_UPDATE timeout'});
      }, waitMs);
      try {
        if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
        pd.addEventListener(evt, onEvt);
        action();
      } catch (e) {
        if (done) return;
        done = true;
        try { pd.removeEventListener(evt, onEvt); } catch (e2) {}
        clearTimeout(t);
        resolve({ok: false, error: (e && e.message) || String(e)});
      }
    });
  }
  if (PK_PET !== 0 || !pd) {
    out.errors.push('bad constants: PK_PET=' + PK_PET);
    return out;
  }
  let failed = null;
  for (const t of (cfg.targets || [])) {
    if (failed) break;
    const ri = Number(t.ri);
    const pi = Number(t.pi);
    const evi = Number(t.evi);
    const ch = Number(t.ch);
    const predRace = Number(t.predRace || 0);
    if (!(ri > 0) || !(evi > 0) || (ch !== 0 && ch !== 1)) {
      failed = {activity: t.activity, stage: 'precheck', error: '1022_1 负载参数非法'};
      break;
    }
    if (ch === 0 && (pi !== -1 || predRace !== 0)) {
      failed = {activity: t.activity, stage: 'precheck', error: '直接新获得负载不合法：ch=0 需 pi=-1 且无前置 raceId'};
      break;
    }
    if (ch === 1 && (!(pi > 0) || !(predRace > 0) || predRace === ri)) {
      failed = {activity: t.activity, stage: 'precheck', error: '进化负载不合法：ch=1 需有效前置实例与前置 raceId'};
      break;
    }
    let livePack0;
    try { livePack0 = listPack(); }
    catch (e) {
      failed = {activity: t.activity, stage: 'precheck', error: '写前读取背包失败：' + ((e && e.message) || String(e))};
      break;
    }
    const liveWh0 = await listWarehouse();
    if (liveWh0.__error) {
      failed = {activity: t.activity, stage: 'precheck', error: '写前读取仓库失败：' + liveWh0.__error};
      break;
    }
    const liveAll0 = livePack0.concat(liveWh0.list || []);
    if (liveAll0.some((p) => p.raceId === ri)) {
      failed = {activity: t.activity, stage: 'precheck', error: '写前目标精灵已拥有 raceId=' + ri + '，拒绝重复发送 1022_1'};
      break;
    }
    let predLive = null;
    if (ch === 1) {
      predLive = liveAll0.find((p) => p.id === pi) || null;
      if (!predLive) {
        failed = {activity: t.activity, stage: 'precheck', error: '写前未找到前置实例 id=' + pi};
        break;
      }
      if (predLive.raceId !== predRace) {
        failed = {activity: t.activity, stage: 'precheck', error: '写前前置实例 id=' + pi + ' raceId=' + predLive.raceId + ' 与预期 ' + predRace + ' 不一致'};
        break;
      }
      if (predLive.bag !== 'pack' && !t.needsMoveToBag) {
        failed = {activity: t.activity, stage: 'precheck', error: '写前前置实例在仓库，计划未包含取回背包步骤'};
        break;
      }
    }
    if (t.needsMoveToBag && ch === 1 && predLive && predLive.bag !== 'pack') {
      const res = await waitSeq(() => pd.sendPet2Package(pi, PK_PET));
      if (!res.ok) {
        failed = {activity: t.activity, stage: 'move_predecessor', error: res.error || 'move failed'};
        out.moves.push({activity: t.activity, petId: pi, ok: false, error: failed.error});
        break;
      }
      if (throttleMs > 0) await sleep(throttleMs);
      let afterPack;
      try { afterPack = listPack(); }
      catch (e) {
        failed = {activity: t.activity, stage: 'move_predecessor', error: '取回后读取背包失败：' + ((e && e.message) || String(e))};
        out.moves.push({activity: t.activity, petId: pi, ok: false, error: failed.error});
        break;
      }
      if (!afterPack.some((p) => p.id === pi && p.raceId === predRace)) {
        failed = {activity: t.activity, stage: 'move_predecessor', error: 'predecessor still not in pack with expected raceId'};
        out.moves.push({activity: t.activity, petId: pi, ok: false, error: failed.error});
        break;
      }
      out.moves.push({activity: t.activity, petId: pi, ok: true});
    } else if (t.needsMoveToBag && ch === 1) {
      out.moves.push({activity: t.activity, petId: pi, ok: true, skipped: 'already_in_pack'});
    }
    let payload;
    try {
      payload = {ci: freshCi(), pi: Number(t.pi), ri: Number(t.ri), evi: Number(t.evi), ch: Number(t.ch)};
    } catch (e) {
      failed = {activity: t.activity, stage: 'payload', error: (e && e.message) || String(e)};
      break;
    }
    out.writeAttempted = Number(out.writeAttempted || 0) + 1;
    const resp = await xt('1022_1', payload);
    const status = classifyWriteResp(resp);
    const ok = status.ok;
    if (ok) out.writeOk = Number(out.writeOk || 0) + 1;
    else if (status.ambiguous) out.ambiguousWrite = Number(out.ambiguousWrite || 0) + 1;
    out.claims.push({
      activity: t.activity, label: t.label, path: t.path,
      payload: {pi: payload.pi, ri: payload.ri, evi: payload.evi, ch: payload.ch},
      ok: ok, ambiguous: !!status.ambiguous, error: status.error || null, resp: resp
    });
    if (!ok) {
      failed = {activity: t.activity, stage: '1022_1', error: status.error, ambiguous: !!status.ambiguous, resp: resp};
      break;
    }
    if (throttleMs > 0) await sleep(throttleMs);
  }
  if (failed) out.errors.push('apply stopped: ' + JSON.stringify(failed));
  out.failed = failed;
  // 无论是否中途失败，都回读活动状态、背包和仓库，避免误判“请求超时但实际成功”。
  try {
    let pack;
    try { pack = listPack(); }
    catch (e) { out.errors.push('readback pack: ' + ((e && e.message) || String(e))); pack = []; }
    const whres = await listWarehouse();
    if (whres.__error) out.errors.push('readback warehouse: ' + whres.__error);
    const acts = {};
    for (const req of (cfg.probes || [])) {
      acts[req.key] = await xt(req.cmd, req.payload);
      if (cfg.readThrottleMs > 0) await sleep(cfg.readThrottleMs);
    }
    out.after = {pack: pack, warehouse: whres.list || [], activities: acts, readAt: new Date().toISOString()};
  } catch (e) {
    out.errors.push('readback: ' + ((e && e.message) || String(e)));
  }
  out.ok = !failed && out.errors.length === 0;
  return out;
})()
"""


def load_claim_check():
    path = os.path.join(SCRIPTS, "aoqi-claim-check.py")
    spec = importlib.util.spec_from_file_location("aoqi_claim_check_for_apply", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module():
    path = os.path.join(SCRIPTS, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_claim_apply", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_refresh_module():
    path = os.path.join(SCRIPTS, "aoqi-preclaim-refresh.py")
    spec = importlib.util.spec_from_file_location("aoqi_preclaim_refresh_for_claim_apply", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


refresh_is_stale = WRITE_UTILS.refresh_is_stale
attach_refresh_status = WRITE_UTILS.attach_refresh_status
result_exit_code = WRITE_UTILS.result_exit_code


def read_json(path: str, *, label: str = "JSON 文件") -> Any:
    return WRITE_UTILS.load_json_file(path, label=label)


def parse_activities(value: str | None) -> list[str]:
    if not value:
        return list(SUPPORTED)
    names = [x.strip() for x in str(value).replace("，", ",").split(",") if x.strip()]
    if not names:
        raise SystemExit("--activities 不能为空")
    bad = [x for x in names if x not in TARGET_ACTIVITY_RACE]
    if bad:
        raise SystemExit(f"不支持的活动：{', '.join(bad)}（可选：{', '.join(SUPPORTED)}）")
    out: list[str] = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def build_target_specs(activities: list[str], evo_config: dict[str, Any], check_mod: Any) -> list[dict[str, Any]]:
    """组装每个活动的只读探针与官方获得路线信息。"""
    targets: list[dict[str, Any]] = []
    for activity in activities:
        probe_key, probe_mode, evaluator, evaluator_options = ACTIVITY_PROBE[activity]
        if probe_key not in check_mod.PROBES:
            raise SystemExit(f"缺少活动只读探针：{activity}")
        probe = check_mod.PROBES[probe_key]
        if probe.get("mode") != probe_mode:
            raise SystemExit(f"活动探针模式不一致：{activity} 期望 {probe_mode}，实际 {probe.get('mode')}")
        if probe_mode == "sa":
            probe_cmd = "1019_0"
            probe_payload = {"ai": int(probe["actId"])}
        else:
            probe_cmd = probe.get("cmd")
            probe_payload = probe.get("payload")
        race_id = int(TARGET_ACTIVITY_RACE[activity])
        cfg = evo_config.get(str(race_id))
        if not isinstance(cfg, dict):
            raise SystemExit(f"官方进化配置缺少目标 raceId={race_id}（{activity}）")
        evo_type = int(cfg.get("evoType") or 0)
        cmd_evo_id = int(cfg.get("cmdEvoId") or 0)
        if cmd_evo_id <= 0:
            raise SystemExit(f"官方进化配置缺少 cmdEvoId：raceId={race_id}（{activity}）")
        required = []
        for rid in cfg.get("requiredRaces") or []:
            required.append(int(rid))
        names = [str(x) for x in (cfg.get("requiredNames") or [])]
        req_rows = []
        for idx, rid in enumerate(required):
            name = names[idx] if idx < len(names) and names[idx] else f"raceId {rid}"
            req_rows.append({
                "raceId": rid,
                "name": name,
                "inherit": check_mod.predecessor_inherit(name),
            })
        targets.append({
            "activity": activity,
            "label": probe.get("label") or activity,
            "targetRace": race_id,
            "targetName": cfg.get("name") or "",
            "evoType": evo_type,
            "directAvailable": evo_type in (1, 3),
            "evolveAvailable": evo_type in (2, 3),
            "cmdEvoId": cmd_evo_id,
            "required": req_rows,
            "probeKey": probe_key,
            "probeMode": probe_mode,
            "probeCmd": probe_cmd,
            "probePayload": probe_payload,
            "evaluator": evaluator,
            "evaluatorOptions": dict(evaluator_options),
        })
    return targets


def build_read_js(targets: list[dict[str, Any]], wait_ms: int, read_throttle_ms: int = 300) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)),
        "readThrottleMs": max(0, int(read_throttle_ms)),
        "probes": [
            {"key": t["activity"], "cmd": t["probeCmd"], "payload": t["probePayload"]}
            for t in targets
        ],
    }
    return READ_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def evaluate_activity(raw: Any, check_mod: Any, target: dict[str, Any] | None = None) -> tuple[bool | None, str, str, dict[str, Any]]:
    if target is None:
        return check_mod.evaluate_probe("token_open", raw, {"requiredTokens": REQUIRED_TOKENS})
    evaluator = target.get("evaluator") or "token_open"
    options = target.get("evaluatorOptions") or ({"requiredTokens": REQUIRED_TOKENS} if evaluator == "token_open" else {})
    return check_mod.evaluate_probe(evaluator, raw, options)


def _snapshot_int(value: Any, label: str, *, positive: bool = False) -> int:
    """严格解析快照整数字段，拒绝布尔、浮点、空值与非数字字符串。"""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} 缺失或类型非法：{value!r}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
    else:
        raise ValueError(f"{label} 必须是整数：{value!r}")
    if positive and num <= 0:
        raise ValueError(f"{label} 必须为正整数：{value!r}")
    if not positive and num < 0:
        raise ValueError(f"{label} 必须为非负整数：{value!r}")
    return num


def snapshot_pets(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """严格读取快照（pets 数组）与写接口回读（pack / warehouse 数组）。

    任何非对象条目、缺失或非法 id/raceId/level 都抛 ValueError，不静默跳过，
    避免拥有判定与写后回读把畸形记录当成“未拥有”而放行重复领取。
    """
    if not isinstance(snapshot, dict):
        raise ValueError(f"精灵快照不是对象：{type(snapshot).__name__}")
    raw_rows: list[tuple[dict[str, Any], str, str]] = []
    for key, bag_name in (("pets", None), ("pack", "pack"), ("warehouse", "warehouse")):
        raw = snapshot.get(key)
        if raw is None:
            continue
        if not isinstance(raw, list):
            raise ValueError(f"快照 {key} 必须是数组")
        for idx, p in enumerate(raw):
            if not isinstance(p, dict):
                raise ValueError(f"快照 {key}[{idx}] 必须是对象")
            raw_rows.append((p, str(p.get("bag") or bag_name or "pack"), f"{key}[{idx}]"))
    pets = []
    seen = set()
    for p, default_bag, where in raw_rows:
        pid = _snapshot_int(p.get("id"), f"{where}.id", positive=True)
        race = _snapshot_int(p.get("raceId"), f"{where}.raceId", positive=True)
        level_raw = p.get("level")
        level = 0 if level_raw is None else _snapshot_int(level_raw, f"{where}.level", positive=False)
        bag = str(p.get("bag") or default_bag)
        key = (bag, pid)
        if key in seen:
            continue
        seen.add(key)
        pets.append({
            "id": pid,
            "raceId": race,
            "name": str(p.get("name") or ""),
            "level": level,
            "bag": bag,
        })
    return pets


def find_predecessor(target: dict[str, Any], pets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """按配置顺序找已拥有的前置形态；优先背包、其次等级高，返回具体精灵实例。"""
    for req in target.get("required") or []:
        rid = int(req.get("raceId") or 0)
        matches = [p for p in pets if p["raceId"] == rid]
        if not matches:
            continue
        matches.sort(key=lambda p: (p["bag"] == "pack", p["level"], p["id"]), reverse=True)
        sel = dict(matches[0])
        sel["expectedName"] = req.get("name") or ""
        sel["inherit"] = req.get("inherit") or "partial"
        sel["candidateCount"] = len(matches)
        return sel
    return None


def build_plan(snapshot: dict[str, Any], targets: list[dict[str, Any]],
               mode: str, check_mod: Any) -> dict[str, Any]:
    """根据只读快照生成领取计划：纯函数，不联网，便于单元测试与审计。"""
    try:
        pets = snapshot_pets(snapshot)
        capacity_raw = snapshot.get("capacity")
        capacity = 0 if capacity_raw is None else _snapshot_int(capacity_raw, "capacity", positive=False)
        raw_activities = snapshot.get("activities")
        if raw_activities is not None and not isinstance(raw_activities, dict):
            raise ValueError("activities 必须是对象")
    except ValueError as exc:
        err = f"快照精灵记录非法：{exc}"
        blocked_targets = []
        for t in targets:
            blocked_targets.append({
                "activity": t["activity"], "label": t["label"],
                "targetRace": t["targetRace"], "targetName": t["targetName"],
                "beforeStatus": "invalid", "beforeClaimable": None,
                "beforeReason": err, "beforeEvidence": {},
                "action": "blocked", "path": None, "reason": err,
            })
        return {
            "mode": mode, "capacity": 0, "packCount": 0,
            "targets": blocked_targets, "canApply": False, "errors": [err],
            "claimCount": 0, "skipCount": 0,
        }
    pack_count = sum(1 for p in pets if p["bag"] == "pack")
    plan = {
        "mode": mode,
        "capacity": capacity,
        "packCount": pack_count,
        "targets": [],
        "canApply": False,
        "errors": [],
    }
    used_pred_ids: dict[int, str] = {}
    used_target_races: dict[int, str] = {}
    for t in targets:
        raw = (raw_activities or {}).get(t["activity"])
        claimable, status, reason, evidence = evaluate_activity(raw, check_mod, t)
        item: dict[str, Any] = {
            "activity": t["activity"],
            "label": t["label"],
            "targetRace": t["targetRace"],
            "targetName": t["targetName"],
            "beforeStatus": status,
            "beforeClaimable": claimable,
            "beforeReason": reason,
            "beforeEvidence": evidence,
            "action": "blocked",
            "path": None,
            "reason": "",
        }
        if status == "already_obtained":
            item["action"] = "skip"
            item["reason"] = "活动状态已为已获得（hg=true），不重复发送领取请求"
            plan["targets"].append(item)
            continue
        if status != "claimable":
            item["reason"] = f"活动当前不可领取：{reason}"
            plan["errors"].append(f"{t['activity']}: {reason}")
            plan["targets"].append(item)
            continue
        target_race = int(t["targetRace"])
        if any(p["raceId"] == target_race for p in pets):
            item["reason"] = f"目标精灵已拥有（raceId={target_race}），禁止重复领取"
            plan["errors"].append(f"{t['activity']}: {item['reason']}")
            plan["targets"].append(item)
            continue
        if target_race in used_target_races:
            item["reason"] = f"目标精灵 raceId={target_race} 已被 {used_target_races[target_race]} 计划获取，禁止重复领取"
            plan["errors"].append(f"{t['activity']}: {item['reason']}")
            plan["targets"].append(item)
            continue
        pred = find_predecessor(t, pets)
        item["predecessor"] = pred
        choose_evolve = False
        if mode == "direct":
            if pred and t["evolveAvailable"]:
                item["reason"] = (
                    f"官方配置支持前置进化且账号已拥有前置实例 id={pred['id']}，"
                    "固定走前置进化（不保留前置），禁止 --mode direct 直接新获得"
                )
                plan["errors"].append(f"{t['activity']}: {item['reason']}")
                plan["targets"].append(item)
                continue
            choose_evolve = False
        elif mode == "evolve":
            choose_evolve = True
        else:
            choose_evolve = bool(pred and t["evolveAvailable"])
        if choose_evolve:
            if not t["evolveAvailable"]:
                item["reason"] = "官方配置不允许放入进化，只能直接领取1级"
                plan["errors"].append(f"{t['activity']}: {item['reason']}")
                plan["targets"].append(item)
                continue
            if not pred:
                item["reason"] = "未拥有可放入进化的前置形态"
                plan["errors"].append(f"{t['activity']}: {item['reason']}")
                plan["targets"].append(item)
                continue
            if pred["id"] in used_pred_ids:
                item["reason"] = f"前置实例 id={pred['id']} 已被 {used_pred_ids[pred['id']]} 计划消耗，禁止重复使用"
                plan["errors"].append(f"{t['activity']}: {item['reason']}")
                plan["targets"].append(item)
                continue
            needs_move = pred["bag"] == "warehouse"
            if needs_move and capacity > 0 and pack_count >= capacity:
                item["reason"] = f"背包已满（{pack_count}/{capacity}），无法把前置形态取回背包"
                plan["errors"].append(f"{t['activity']}: {item['reason']}")
                plan["targets"].append(item)
                continue
            item.update({
                "action": "claim",
                "path": "evolve_inherit",
                "pi": pred["id"],
                "ri": t["targetRace"],
                "evi": t["cmdEvoId"],
                "ch": 1,
                "needsMoveToBag": needs_move,
                "predPetId": pred["id"] if needs_move else None,
                "reason": (
                    f"放入已拥有的前置形态 {pred['name']}（id={pred['id']}，lv={pred['level']}，"
                    f"{'仓库取回背包后' if needs_move else '当前在背包'}）进化，"
                    f"{'继承全部养成' if pred['inherit'] == 'all' else '仅继承部分养成'}"
                ),
            })
            if needs_move:
                pack_count += 1
            used_pred_ids[pred["id"]] = t["activity"]
            used_target_races[target_race] = t["activity"]
        else:
            if not t["directAvailable"]:
                item["reason"] = "官方配置不允许直接领取1级（仅支持放入进化）"
                plan["errors"].append(f"{t['activity']}: {item['reason']}")
                plan["targets"].append(item)
                continue
            item.update({
                "action": "claim",
                "path": "direct_one_level",
                "pi": -1,
                "ri": t["targetRace"],
                "evi": t["cmdEvoId"],
                "ch": 0,
                "needsMoveToBag": False,
                "predPetId": None,
                "reason": "直接领取 1 只 1 级精灵",
            })
            used_target_races[target_race] = t["activity"]
        plan["targets"].append(item)
    claimable_targets = [x for x in plan["targets"] if x["action"] == "claim"]
    plan["claimCount"] = len(claimable_targets)
    plan["skipCount"] = sum(1 for x in plan["targets"] if x["action"] == "skip")
    plan["canApply"] = (not plan["errors"]) and len(claimable_targets) > 0
    return plan


def build_apply_js(plan: dict[str, Any], targets: list[dict[str, Any]],
                   throttle_ms: int, wait_ms: int, read_throttle_ms: int = 300) -> str:
    claim_targets = []
    for item in plan.get("targets") or []:
        if item.get("action") != "claim":
            continue
        claim_targets.append({
            "activity": item["activity"],
            "label": item["label"],
            "path": item["path"],
            "pi": int(item["pi"]),
            "ri": int(item["ri"]),
            "evi": int(item["evi"]),
            "ch": int(item["ch"]),
            "needsMoveToBag": bool(item.get("needsMoveToBag")),
            "predPetId": item.get("predPetId"),
            "predRace": (
                int((item.get("predecessor") or {}).get("raceId") or 0)
                if int(item["ch"]) == 1 else 0
            ),
        })
    cfg = {
        "targets": claim_targets,
        "waitMs": max(1000, int(wait_ms)),
        "throttleMs": max(0, int(throttle_ms)),
        "readThrottleMs": max(0, int(read_throttle_ms)),
        "probes": [
            {"key": t["activity"], "cmd": t["probeCmd"], "payload": t["probePayload"]}
            for t in targets
        ],
    }
    js = WRITE_UTILS.inject_write_resp_classifier(APPLY_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def summarize_response(resp: Any) -> dict[str, Any]:
    """把 XT 回包压缩成便于审计的字段（保留原始响应关键错误码）。"""
    if not isinstance(resp, dict):
        return {"raw": resp}
    keep = {}
    for k in ("r", "$", "ho", "hg", "i", "cd", "mt", "__timeout", "__error"):
        if k in resp:
            keep[k] = resp[k]
    return keep


def activity_specific_post_assertions(activity: str, evidence: dict[str, Any], item: dict[str, Any]) -> tuple[list[str], dict[str, Any] | None]:
    """针对三个新活动的专属写后证据断言；返回 (失败说明, 断言记录)。"""
    ev = evidence if isinstance(evidence, dict) else {}
    if activity == "lingchudiamonddante":
        gained = ev.get("gained") is True
        checks = {"pcGained": gained}
        return ([] if gained else ["钻石但丁专属断言失败：活动回读 pc/pg 未确认 gained=true"]), {
            "kind": "diamond_dante_diamond", "checks": checks}
    if activity == "lingchublackdante":
        states = ev.get("petStates") if isinstance(ev.get("petStates"), dict) else {}
        pg = states.get("pg") if isinstance(states.get("pg"), list) else []
        gained = bool(pg[1]) if len(pg) > 1 else False
        passed = int(ev.get("challengePassed") or 0)
        total = int(ev.get("challengeTotal") or 3)
        checks = {"blackGoldPgIndex1": gained, "challengePassed": passed, "challengeTotal": total,
                  "challengeAllPassed": passed == total}
        notes = []
        if not gained:
            notes.append("黑金但丁专属断言失败：活动回读 pg[1] 未变为 true")
        if passed != total:
            notes.append(f"黑金但丁专属断言失败：挑战进度 {passed}/{total} 未通关")
        return notes, {"kind": "diamond_dante_black", "checks": checks}
    if activity == "sssxingjiangchallenge":
        gained = ev.get("gained") is True
        passed = int(ev.get("challengePassed") or 0)
        total = int(ev.get("challengeTotal") or 6)
        checks = {"petGainPg": gained, "challengePassed": passed, "challengeTotal": total,
                  "challengeAllPassed": passed == total}
        notes = []
        if not gained:
            notes.append("星绛专属断言失败：活动回读 pg 未变为 true")
        if passed != total:
            notes.append(f"星绛专属断言失败：挑战进度 {passed}/{total} 未通关")
        return notes, {"kind": "xingjiang_open", "checks": checks}
    return [], None


def verify_plan(plan: dict[str, Any], apply_result: dict[str, Any],
                after_snapshot: dict[str, Any], targets: list[dict[str, Any]],
                check_mod: Any) -> dict[str, Any]:
    """按回读结果判断每个已发送目标是否真正领取成功。"""
    snapshot_error = None
    if after_snapshot:
        try:
            after_pets = snapshot_pets(after_snapshot)
        except ValueError as exc:
            after_pets = []
            snapshot_error = f"回读快照精灵记录非法：{exc}"
        after_acts = after_snapshot.get("activities") if isinstance(after_snapshot, dict) else None
        if after_acts is None:
            after_acts = {}
        elif not isinstance(after_acts, dict):
            snapshot_error = snapshot_error or "回读快照 activities 必须是对象"
            after_acts = {}
    else:
        after_pets = []
        after_acts = {}
    before_pets = plan.get("beforePets")
    if before_pets is None:
        before_pets = []
    claims_by_activity = {c.get("activity"): c for c in ((apply_result or {}).get("claims") or [])}
    targets_by_activity = {t.get("activity"): t for t in (targets or []) if isinstance(t, dict)}
    results = []
    for item in plan.get("targets") or []:
        activity = item["activity"]
        entry: dict[str, Any] = {
            "activity": activity,
            "label": item["label"],
            "action": item["action"],
            "path": item.get("path"),
            "reason": item.get("reason"),
        }
        if item["action"] in ("skip", "deferred"):
            entry["verified"] = True
            entry["skipped"] = True
            entry["note"] = "已获得，跳过" if item["action"] == "skip" else "本次未发送（--apply-limit 分批）"
            results.append(entry)
            continue
        if item["action"] != "claim":
            entry["verified"] = False
            entry["note"] = "计划阶段被阻止"
            results.append(entry)
            continue
        claim = claims_by_activity.get(activity) or {}
        entry["claimRespOk"] = bool(claim.get("ok"))
        entry["claimAmbiguous"] = bool(claim.get("ambiguous"))
        entry["claimRespError"] = claim.get("error")
        raw = after_acts.get(activity)
        claimable, status, reason, evidence = evaluate_activity(raw, check_mod, targets_by_activity.get(activity))
        entry["afterStatus"] = status
        entry["afterReason"] = reason
        entry["afterEvidence"] = evidence
        race = int(item["targetRace"])
        before_target = [p for p in before_pets if p["raceId"] == race]
        after_target = [p for p in after_pets if p["raceId"] == race]
        entry["targetPetsBefore"] = len(before_target)
        entry["targetPetsAfter"] = len(after_target)
        entry["targetInPackAfter"] = any(p["bag"] == "pack" for p in after_target)
        entry["newTargetPet"] = len(after_target) > len(before_target)
        entry["afterTargetPets"] = after_target
        pred = item.get("predecessor") or {}
        pred_id = int(pred.get("id") or 0)
        pred_race = int(pred.get("raceId") or 0)
        if item.get("path") == "evolve_inherit" and pred_id > 0 and pred_race > 0:
            pi_after = next((p for p in after_pets if int(p["id"]) == pred_id), None)
            before_pred = [p for p in before_pets if int(p["raceId"]) == pred_race]
            after_pred = [p for p in after_pets if int(p["raceId"]) == pred_race]
            if pi_after is not None:
                consumed = int(pi_after["raceId"]) == race
            else:
                consumed = len(after_pred) < len(before_pred)
            entry["predecessorConsumed"] = consumed
        else:
            consumed = True
        notes = []
        if snapshot_error:
            notes.append(snapshot_error)
        if not entry["claimRespOk"] and not entry["claimAmbiguous"]:
            notes.append("1022_1 回包未成功")
        if status != "already_obtained":
            notes.append(f"活动回读状态为 {status}（{reason}）")
        if not entry["targetInPackAfter"]:
            notes.append("回读背包未找到目标精灵")
        if not entry["newTargetPet"]:
            notes.append("回读目标精灵数量未增加")
        if not consumed:
            notes.append("前置实例未确认被消耗或进化为目标")
        specific_notes, assertion = activity_specific_post_assertions(activity, evidence, item)
        notes.extend(specific_notes)
        if assertion is not None:
            entry["postAssertion"] = assertion
        entry["writeAttempts"] = 1
        entry["verified"] = len(notes) == 0
        entry["verifiedByReadback"] = bool(entry["claimAmbiguous"] and entry["verified"])
        if entry["claimAmbiguous"] and not entry["verified"]:
            notes.append("1022_1 回包不确定且回读未确认：" + str(entry.get("claimRespError") or "unknown"))
            entry["retryBlocked"] = True
            entry["retryPolicy"] = "manual_confirmation_required"
        entry["notes"] = notes
        results.append(entry)
    applied = [r for r in results if r.get("action") == "claim"]
    return {
        "verified": all(r.get("verified") for r in applied) and bool(applied),
        "results": results,
    }


def summarize(plan: dict[str, Any], applied: bool, verify: dict[str, Any] | None) -> dict[str, Any]:
    rows = []
    for item in plan.get("targets") or []:
        row = {
            "activity": item["activity"],
            "label": item["label"],
            "action": item["action"],
            "path": item.get("path"),
            "reason": item.get("reason"),
            "beforeStatus": item.get("beforeStatus"),
        }
        pred = item.get("predecessor")
        if pred:
            row["predecessor"] = {
                "raceId": pred["raceId"], "name": pred["name"], "id": pred["id"],
                "level": pred["level"], "bag": pred["bag"], "inherit": pred["inherit"],
            }
        if verify:
            vr = next((r for r in verify.get("results") or [] if r["activity"] == item["activity"]), None)
            if vr:
                row["verified"] = vr.get("verified")
                row["afterStatus"] = vr.get("afterStatus")
                row["targetInPackAfter"] = vr.get("targetInPackAfter")
                if vr.get("notes"):
                    row["notes"] = vr["notes"]
        rows.append(row)
    return {
        "applied": applied,
        "canApply": plan.get("canApply"),
        "claimCount": plan.get("claimCount"),
        "skipCount": plan.get("skipCount"),
        "verified": bool(verify.get("verified")) if verify else None,
        "targets": rows,
        "errors": plan.get("errors") or [],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按官方 1022_1 协议领取活动精灵（默认只读预览，--apply 才写入）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--activities", help=f"要处理的活动，逗号分隔（可选：{', '.join(SUPPORTED)}；默认全部用于预览）")
    ap.add_argument("--mode", choices=("auto", "direct", "evolve"), default="auto",
                    help="路线：auto=有前置走进化否则直接1级（默认）；direct=全部直接1级；evolve=只走放入进化")
    ap.add_argument("--apply", action="store_true", help="实际发送 1022_1 领取/进化请求；不传时只读预览")
    ap.add_argument("--user-said", help="--apply 必填：用户明确要求领取的原话，用于审计门禁")
    ap.add_argument("--apply-limit", type=int, default=0,
                    help="可选：最多实际发送多少个领取请求（0 表示不限，仅用于分批；默认 0）")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包的毫秒数（默认 8000）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="领取前刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    out_path = os.path.abspath(args.out)
    try:
        assert_outside_repo = load_claim_check().assert_outside_repo
        out_path = assert_outside_repo(out_path)
    except ValueError as e:
        raise SystemExit(str(e))
    activities = parse_activities(args.activities)
    if args.apply:
        if not args.user_said or not str(args.user_said).strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确要求领取的原话）")
        if not args.activities:
            raise SystemExit("--apply 必须用 --activities 明确点名要领取的活动")
    if args.apply_limit < 0:
        raise SystemExit("--apply-limit 不能为负数")

    check_mod = load_claim_check()
    evo_config = check_mod.load_evo_config(args.evo_config)
    targets = build_target_specs(activities, evo_config, check_mod)
    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    result: dict[str, Any] = {
        "schema": "aoqi-claim-apply/1",
        "collectedAt": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "activitiesRequested": activities,
        "mode": args.mode,
        "targets": [{k: v for k, v in t.items() if k not in ("probeCmd", "probePayload")} for t in targets],
    }
    with client:
        snapshot = client.eval(build_read_js(targets, args.wait_ms))
        if not isinstance(snapshot, dict):
            snapshot = {
                "ok": False, "errors": [f"读取快照回包不是对象：{type(snapshot).__name__}"],
                "pets": [], "pack": [], "warehouse": [], "activities": {},
                "capacity": 0, "packCount": 0,
            }
        raw_pets = snapshot.get("pets")
        raw_acts = snapshot.get("activities")
        result["snapshot"] = {
            "ok": snapshot.get("ok"),
            "errors": snapshot.get("errors") if isinstance(snapshot.get("errors"), list) else [],
            "capacity": snapshot.get("capacity"),
            "packCount": snapshot.get("packCount"),
            "petCount": len(raw_pets) if isinstance(raw_pets, list) else 0,
            "activities": {
                k: summarize_response(v) for k, v in raw_acts.items()
            } if isinstance(raw_acts, dict) else {},
        }
        plan = build_plan(snapshot, targets, args.mode, check_mod)
        try:
            plan["beforePets"] = snapshot_pets(snapshot)
        except ValueError as exc:
            err = f"快照精灵记录非法：{exc}"
            plan["beforePets"] = []
            plan["canApply"] = False
            if err not in plan["errors"]:
                plan["errors"].append(err)
        result["plan"] = plan
        if snapshot.get("errors"):
            plan["canApply"] = False
            snap_errors = snapshot.get("errors")
            if isinstance(snap_errors, list):
                plan["errors"].extend(f"snapshot: {x}" for x in snap_errors)
            else:
                plan["errors"].append(f"snapshot: {snap_errors}")
        owned_refresh = None
        if args.apply:
            refresh_mod = load_refresh_module()
            try:
                owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                    snapshot, out_path=args.owned_out, source="aoqi-claim-apply preclaim",
                )
                refresh_mod.require_refresh_ok(owned_refresh, "领取精灵")
            except refresh_mod.RefreshError as e:
                owned_refresh = {"ok": False, "error": str(e)}
                plan["canApply"] = False
                result["applyError"] = f"领取前拥有精灵刷新失败，未发送任何写请求：{e}"
            result["ownedRefresh"] = owned_refresh
        apply_result = None
        verify = None
        if args.apply:
            if not plan.get("canApply"):
                result.setdefault("applyError", "计划不可执行（存在错误或没有可领取目标），未发送任何写请求")
            elif args.apply_limit and plan.get("claimCount", 0) > args.apply_limit:
                # 分批：只执行前 limit 个 claim，更新计划中的 targets 状态，其余保留但不发送。
                executed = 0
                for item in plan["targets"]:
                    if item["action"] != "claim":
                        continue
                    if executed >= args.apply_limit:
                        item["action"] = "deferred"
                        item["reason"] = f"达到 --apply-limit={args.apply_limit}，本次不发送"
                    else:
                        executed += 1
                plan["canApply"] = executed > 0 and not plan.get("errors")
                if plan["canApply"]:
                    apply_result = client.eval(build_apply_js(plan, targets, args.throttle_ms, args.wait_ms))
                    result["apply"] = apply_result
                    if apply_result.get("after"):
                        verify = verify_plan(plan, apply_result, apply_result["after"], targets, check_mod)
            else:
                apply_result = client.eval(build_apply_js(plan, targets, args.throttle_ms, args.wait_ms))
                result["apply"] = apply_result
                if apply_result.get("after"):
                    verify = verify_plan(plan, apply_result, apply_result["after"], targets, check_mod)
    result["verify"] = verify
    apply_info = apply_result if isinstance(apply_result, dict) else {}
    write_attempted = int(apply_info.get("writeAttempted") or 0)
    write_ok = int(apply_info.get("writeOk") or 0)
    write_ambiguous = int(apply_info.get("ambiguousWrite") or 0)
    result["writeAttempted"] = write_attempted
    result["writeOk"] = write_ok
    result["ambiguousWrite"] = write_ambiguous
    result["writeUncertain"] = write_ambiguous > 0
    wrote = bool(args.apply and apply_result is not None)
    if wrote:
        refresh_mod = load_refresh_module()
        after_snapshot = apply_result.get("after") if isinstance(apply_result, dict) else None
        if isinstance(after_snapshot, dict):
            try:
                owned_after = refresh_mod.refresh_owned_from_snapshot(
                    after_snapshot, out_path=args.owned_out, source="aoqi-claim-apply postwrite",
                )
            except Exception as e:
                owned_after = {"ok": False, "error": str(e)}
        else:
            owned_after = {"ok": False, "error": "缺少写后回读快照，未刷新拥有缓存"}
        result["ownedRefreshAfter"] = owned_after
    if args.apply:
        verify_ok = isinstance(verify, dict) and verify.get("verified")
        apply_errors = apply_info.get("errors") or []
        failed = apply_info.get("failed")
        claims = apply_info.get("claims") or []
        uncertain_confirmed = bool(
            verify_ok and not plan.get("errors") and not result.get("applyError")
            and write_ambiguous > 0
            and isinstance(failed, dict) and failed.get("stage") == "1022_1"
            and len(apply_errors) == 1 and str(apply_errors[0]).startswith("apply stopped:")
            and claims and all(c.get("ok") is True or c.get("ambiguous") is True for c in claims)
        )
        result["uncertainConfirmedByReadback"] = uncertain_confirmed
        result["ok"] = bool(
            verify_ok and not plan.get("errors") and not result.get("applyError")
            and (not apply_errors or uncertain_confirmed)
        )
    else:
        result["ok"] = bool(not plan.get("errors") and plan.get("claimCount") is not None)
    verify_results = verify.get("results") if isinstance(verify, dict) else None
    confirmed_ambiguous = sum(
        1 for r in (verify_results or [])
        if isinstance(r, dict) and r.get("claimAmbiguous") and r.get("verifiedByReadback")
    ) if args.apply else 0
    write_counts = WRITE_UTILS.summarize_write_counts(
        write_attempted, write_ok, write_ambiguous, confirmed_ambiguous,
    )
    result["writeAttempted"] = write_counts["writeAttempted"]
    result["writeOk"] = write_counts["writeOk"]
    result["ambiguousWrite"] = write_counts["ambiguousWrite"]
    result["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    result["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    result["verifiedByReadback"] = bool(result.get("uncertainConfirmedByReadback"))
    refresh_fields = attach_refresh_status(result, wrote, bool(args.strict_refresh))
    for write_msg in WRITE_UTILS.write_uncertainty_warnings(write_counts):
        if write_msg not in result["warnings"]:
            result["warnings"].append(write_msg)
    if write_ambiguous > 0:
        refresh_fields["warnings"] = result["warnings"]
    result["elapsedSec"] = round(time.time() - started, 1)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    summary = summarize(plan, bool(args.apply), verify)
    summary["out"] = out_path
    summary["ok"] = result["ok"]
    summary["applyError"] = result.get("applyError")
    summary["ownedRefresh"] = result.get("ownedRefresh")
    summary["writeAttempted"] = write_attempted
    summary["writeOk"] = write_ok
    summary["ambiguousWrite"] = write_ambiguous
    summary["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    summary["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    summary["verifiedByReadback"] = bool(result.get("verifiedByReadback"))
    summary["writeUncertain"] = write_ambiguous > 0
    summary["uncertainConfirmedByReadback"] = bool(result.get("uncertainConfirmedByReadback"))
    summary.update(refresh_fields)
    apply_errors = list(result.get("apply", {}).get("errors") or [])
    if result.get("uncertainConfirmedByReadback"):
        summary["applyErrors"] = apply_errors
        summary["errors"] = list(plan.get("errors") or [])
    else:
        summary["errors"] = list(plan.get("errors") or []) + apply_errors
    print(json.dumps(summary, ensure_ascii=False))
    return result_exit_code(bool(result["ok"]), bool(result["cacheStale"]), bool(args.strict_refresh))


if __name__ == "__main__":
    sys.exit(main())