"""通用活动精灵领取/进化读写 JS 模板。

从 `scripts/aoqi-claim-apply.py` 下沉的静态模板，脚本通过静态导入继续保留原有属性。
"""
from __future__ import annotations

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
