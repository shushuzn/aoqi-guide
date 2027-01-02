"""回归兑换商店读写 JS 模板。

从 `aoqi/exchange/reback_exchange_apply.py` 拆出的静态模板，包模块静态兼容导出，
供回归兑换与排位商店等共享调用。
"""
from __future__ import annotations

READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], pets: [], packCount: 0, capacity: 0, exchangeRaw: null, readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sc = SC.getService('StrengthenComboService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  if (PK_PET !== 0 || !pd) { out.errors.push('bad constants: PK_PET=' + PK_PET); return out; }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  let comboItems = [];
  const RED_POWER = {6:[140,210,280,350,420,490,570,650],5:[100,150,200,250,300,350,425,500],4:[60,90,120,150,180,210,240,260],3:[40,60,80,100,120,140,160,180],2:[20,30,40,50,60,70,80,90],1:[0]};
  const redBp = (q, l) => { const t = RED_POWER[Number(q) || 0]; if (!t) return 0; const i = Math.max(0, Math.min(t.length, Number(l) || 1) - 1); return t[i]; };
  const recRedCache = {};
  const recRedOf = (raceId) => {
    if (Object.prototype.hasOwnProperty.call(recRedCache, raceId)) return recRedCache[raceId];
    let defs = [];
    try {
      const ideal = SC.getService('IdealPetService');
      if (ideal && ideal.hasConfig && ideal.hasConfig(raceId)) {
        const terms = (A.IdealPetEraTemplate && A.IdealPetEraTemplate._allValues) || [];
        const term = terms.find((t) => Number(t.dataIndex) === 7) || terms.find((t) => String(t.name || '').indexOf('推荐红星') >= 0);
        if (term) {
          const hp = ideal.getHypotheticalPet(raceId, [term]);
          const rawDefs = hp && hp.stargod && hp.stargod.getFullDefines ? hp.stargod.getFullDefines() : [];
          defs = Array.from(new Set((rawDefs || []).map(Number).filter(Boolean)));
        }
      }
    } catch (e) {}
    recRedCache[raceId] = defs;
    return defs;
  };
  const pickRedStar = (p) => {
    const raceId = n(safe(() => p.raceId || p._nRaceId));
    const sgs = SC.getService('StarGodItemService');
    const sgSvc = SC.getService('StarGodService');
    const sg = safe(() => p.starGod);
    const slots = sg && sg.slots ? Array.from(sg.slots) : [];
    const entries = slots.map((s, idx) => {
      const state = n(safe(() => s.state));
      const defineId = n(safe(() => s._defineId));
      let quality = 0;
      if (state) {
        quality = n(safe(() => s.quality));
        if (!quality && defineId) quality = n(safe(() => sgs.getStarGodItemById(defineId)._quality));
      }
      const changeable = !!safe(() => s._changeable) || n(safe(() => s._defineIdSource)) === 79 || n(safe(() => s._defineIdSource)) === 80;
      let prop = null;
      if (state && defineId) {
        const pr = safe(() => sgSvc.getPropertyByDefineId(defineId));
        if (pr !== null && pr !== undefined && Number.isFinite(Number(pr))) prop = Number(pr);
      }
      return {index: idx, state: state, defineId: defineId, quality: quality, level: state ? n(safe(() => s._level)) : 0, changeable: changeable, prop: prop};
    });
    const unique = new Set((safe(() => Array.from(p.starGodUniquePack || []).map(Number)) || []).filter(Boolean));
    for (const cid of recRedOf(raceId)) {
      if (unique.has(cid)) continue;
      const item = safe(() => sgs.getStarGodItemById(cid));
      if (!item || n(safe(() => item._quality)) !== 6 || safe(() => item._limited)) continue;
      if (Number(safe(() => sgSvc.checkCanEquipStargodOnPet(cid, raceId))) !== 1) continue;
      const prop = safe(() => sgSvc.getPropertyByDefineId(cid));
      const pv = (prop === null || prop === undefined || !Number.isFinite(Number(prop))) ? null : Number(prop);
      const matching = pv === null ? [] : entries.filter((s) => s.state && s.defineId && s.prop === pv);
      if (matching.length > 1) continue;
      const onlyIndex = matching.length === 1 ? matching[0].index : -1;
      const targets = [];
      for (const s of entries) {
        if (s.changeable) continue;
        if (onlyIndex >= 0 && s.index !== onlyIndex) continue;
        if (s.state === 0) {
          targets.push({index: s.index, gain: redBp(6, 1), state: 0});
        } else if (s.quality > 0 && s.quality < 6) {
          const lv = s.level || 1;
          const gain = redBp(6, lv) - redBp(s.quality, lv);
          if (gain > 0) targets.push({index: s.index, gain: gain, state: 1});
        }
      }
      targets.sort((a, b) => (b.gain - a.gain) || (b.state - a.state) || (a.index - b.index));
      if (!targets.length) continue;
      return {slot: targets[0].index, defineId: cid, name: String(safe(() => item._name) || ''), gain: targets[0].gain, replacedSlot: targets[0].state === 1};
    }
    return null;
  };
  try {
    comboItems = (cfg.combos || []).map((c) => {
      try { return [String(c), A.StrengthenComboItem.createByString(String(c))]; }
      catch (e) { return [String(c), null]; }
    });
  } catch (e) {}
  const slim = (p, bag) => {
    const rec = {
      id: n(safe(() => p.id || p._nPetId)), raceId: n(safe(() => p.raceId || p._nRaceId)),
      name: String(safe(() => p.name || p._sName) || ''), level: n(safe(() => p.level || p._nLevel)),
      bag: bag,
      isGiftMaxMatch: !!safe(() => (typeof p.isGiftMaxMatch === 'function' ? p.isGiftMaxMatch() : p.isGiftMaxMatch)),
      isGiftMaxLevel: !!safe(() => (typeof p.isGiftMaxLevel === 'function' ? p.isGiftMaxLevel() : p.isGiftMaxLevel)),
      redStarSlots: 0, sourceStar: 0, sourceStage: 0, sourceMaxStar: 0, sourceMaxStage: 0,
      yuanhunSlots: 0, yuanhunActive: 0, yuanhunSlotList: [], astrolabeChains: [], reachCombo: {}, redStarPlan: null,
    };
    if (bag !== 'pack') return rec;
    try {
      const sg = safe(() => p.starGod) || safe(() => p.petBuild && p.petBuild.pro_stargod && p.petBuild.pro_stargod.stargod);
      const slots = sg && sg.slots ? Array.from(sg.slots) : [];
      rec.redStarSlots = slots.filter((s) => s && n(safe(() => s._nQuality || s.quality)) === 6).length;
    } catch (e) {}
    try {
      const se = safe(() => p.petSacredEquipment) || safe(() => p.petBuild && p.petBuild.pro_sacredEquipment && p.petBuild.pro_sacredEquipment.sacredEquipment);
      const slot = (se && se.slots && se.slots[0]) || (se && se.getSlot ? se.getSlot() : null);
      if (slot) {
        rec.sourceStar = n(safe(() => slot._nStarLevel || slot.starLevel || slot._nLevel));
        rec.sourceStage = n(safe(() => slot._nStageLevel || slot.stageLevel || slot._nStage));
        rec.sourceMaxStar = n(safe(() => slot._nMaxStarLevel || slot.maxStarLevel || slot._nMaxLevel));
        rec.sourceMaxStage = n(safe(() => slot._nMaxStageLevel || slot.maxStageLevel || slot._nMaxStage));
      }
    } catch (e) {}
    try {
      const pb = safe(() => p.petBadge) || safe(() => p.petBuild && p.petBuild.pro_badge && p.petBuild.pro_badge.badge);
      const slots = pb && pb.slots ? Array.from(pb.slots) : [];
      rec.yuanhunSlots = slots.length;
      rec.yuanhunActive = slots.filter((s) => s && s.isActivateExclusive).length;
      rec.yuanhunSlotList = slots.map((s, idx) => ({
        index: idx,
        jobId: n(safe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0)),
        jobLevel: n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0)),
        exclusiveId: n(safe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!safe(() => s && s.isActivateExclusive),
      }));
    } catch (e) {}
    try {
      const astro = safe(() => p.petAstrolabe) || safe(() => p.petBuild && p.petBuild.pro_astrolabe && p.petBuild.pro_astrolabe.astrolabe);
      const chains = astro && Array.isArray(astro.chains) ? astro.chains : [];
      rec.astrolabeChains = chains.map((ch, ci) => {
        const slots = Array.isArray(ch && ch.slots) ? ch.slots : [];
        return {
          index: n(safe(() => ch.index)) || ci,
          slots: slots.map((sl, si) => {
            const def = safe(() => sl.getTraceDefine()) || {};
            const loc = def.locatedType || {};
            return {
              index: si,
              defineId: n(safe(() => sl.defineId || sl._defineId || def.defineId)),
              isLighted: !!safe(() => sl.isLighted),
              isExclusive: !!safe(() => def.isExclusive),
              isSenior: !!safe(() => loc.isSenior),
              isJunior: !!safe(() => loc.isJunior),
              isCenter: !!safe(() => loc.isCenter),
              isTBD: !!safe(() => def.isTBD),
              battlePower: n(safe(() => def.battlePower)),
            };
          }),
        };
      });
    } catch (e) {}
    for (const pair of comboItems) {
      const c = pair[0], it = pair[1];
      if (it && sc) rec.reachCombo[c] = !!safe(() => sc.checkPetIsReachCombo(p, it));
    }
    rec.redStarPlan = pickRedStar(p);
    return rec;
  };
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
    const pack = pd.getMyPets(PK_PET, true);
    if (!Array.isArray(pack)) throw new Error('getMyPets 返回不是数组');
    out.packCount = pack.length;
    pack.forEach((p, idx) => {
      const rec = slim(p, 'pack');
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('pack[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
      }
      out.pets.push(rec);
    });
  } catch (e) { out.errors.push('pack: ' + ((e && e.message) || String(e))); }
  try {
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    else if (!Array.isArray(wh.list)) out.errors.push('warehouse 返回不是数组');
    else wh.list.forEach((p, idx) => {
      const rec = slim(p, 'vip');
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('warehouse[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
      }
      out.pets.push(rec);
    });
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
  const out = {ok: false, sent: false, precheckOk: false, errors: [], warnings: [], before: null, after: null, resp: null, payload: null, writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, ambiguous: false, respError: null, ambiguousConfirmedWrite: 0, verifiedByReadback: false};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sc = SC.getService('StrengthenComboService');
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const RED_POWER = {6:[140,210,280,350,420,490,570,650],5:[100,150,200,250,300,350,425,500],4:[60,90,120,150,180,210,240,260],3:[40,60,80,100,120,140,160,180],2:[20,30,40,50,60,70,80,90],1:[0]};
  const redBp = (q, l) => { const t = RED_POWER[Number(q) || 0]; if (!t) return 0; const i = Math.max(0, Math.min(t.length, Number(l) || 1) - 1); return t[i]; };
  const recRedCache = {};
  const recRedOf = (raceId) => {
    if (Object.prototype.hasOwnProperty.call(recRedCache, raceId)) return recRedCache[raceId];
    let defs = [];
    try {
      const ideal = SC.getService('IdealPetService');
      if (ideal && ideal.hasConfig && ideal.hasConfig(raceId)) {
        const terms = (A.IdealPetEraTemplate && A.IdealPetEraTemplate._allValues) || [];
        const term = terms.find((t) => Number(t.dataIndex) === 7) || terms.find((t) => String(t.name || '').indexOf('推荐红星') >= 0);
        if (term) {
          const hp = ideal.getHypotheticalPet(raceId, [term]);
          const rawDefs = hp && hp.stargod && hp.stargod.getFullDefines ? hp.stargod.getFullDefines() : [];
          defs = Array.from(new Set((rawDefs || []).map(Number).filter(Boolean)));
        }
      }
    } catch (e) {}
    recRedCache[raceId] = defs;
    return defs;
  };
  const pickRedStar = (p) => {
    const raceId = n(safe(() => p.raceId || p._nRaceId));
    const sgs = SC.getService('StarGodItemService');
    const sgSvc = SC.getService('StarGodService');
    const sg = safe(() => p.starGod);
    const slots = sg && sg.slots ? Array.from(sg.slots) : [];
    const entries = slots.map((s, idx) => {
      const state = n(safe(() => s.state));
      const defineId = n(safe(() => s._defineId));
      let quality = 0;
      if (state) {
        quality = n(safe(() => s.quality));
        if (!quality && defineId) quality = n(safe(() => sgs.getStarGodItemById(defineId)._quality));
      }
      const changeable = !!safe(() => s._changeable) || n(safe(() => s._defineIdSource)) === 79 || n(safe(() => s._defineIdSource)) === 80;
      let prop = null;
      if (state && defineId) {
        const pr = safe(() => sgSvc.getPropertyByDefineId(defineId));
        if (pr !== null && pr !== undefined && Number.isFinite(Number(pr))) prop = Number(pr);
      }
      return {index: idx, state: state, defineId: defineId, quality: quality, level: state ? n(safe(() => s._level)) : 0, changeable: changeable, prop: prop};
    });
    const unique = new Set((safe(() => Array.from(p.starGodUniquePack || []).map(Number)) || []).filter(Boolean));
    for (const cid of recRedOf(raceId)) {
      if (unique.has(cid)) continue;
      const item = safe(() => sgs.getStarGodItemById(cid));
      if (!item || n(safe(() => item._quality)) !== 6 || safe(() => item._limited)) continue;
      if (Number(safe(() => sgSvc.checkCanEquipStargodOnPet(cid, raceId))) !== 1) continue;
      const prop = safe(() => sgSvc.getPropertyByDefineId(cid));
      const pv = (prop === null || prop === undefined || !Number.isFinite(Number(prop))) ? null : Number(prop);
      const matching = pv === null ? [] : entries.filter((s) => s.state && s.defineId && s.prop === pv);
      if (matching.length > 1) continue;
      const onlyIndex = matching.length === 1 ? matching[0].index : -1;
      const targets = [];
      for (const s of entries) {
        if (s.changeable) continue;
        if (onlyIndex >= 0 && s.index !== onlyIndex) continue;
        if (s.state === 0) {
          targets.push({index: s.index, gain: redBp(6, 1), state: 0});
        } else if (s.quality > 0 && s.quality < 6) {
          const lv = s.level || 1;
          const gain = redBp(6, lv) - redBp(s.quality, lv);
          if (gain > 0) targets.push({index: s.index, gain: gain, state: 1});
        }
      }
      targets.sort((a, b) => (b.gain - a.gain) || (b.state - a.state) || (a.index - b.index));
      if (!targets.length) continue;
      return {slot: targets[0].index, defineId: cid, name: String(safe(() => item._name) || ''), gain: targets[0].gain, replacedSlot: targets[0].state === 1};
    }
    return null;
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
      const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e)});
      }
    });
  }
  function strictNonneg(v, label) {
    if (v === undefined || v === null) return 0;
    const x = Number(v);
    if (!Number.isFinite(x) || x < 0 || Math.floor(x) !== x) throw new Error(label + ' 非法：' + String(v));
    return x;
  }
  function strictFlag(v, label) {
    if (v === undefined || v === null) return false;
    if (v === true || v === false) return v;
    if (v === 0 || v === 1) return !!v;
    throw new Error(label + ' 必须是布尔值或 0/1：' + String(v));
  }
  function parseCurrencies(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('商店回包不是对象');
    const cur = {};
    let text = raw.cn;
    if (text === undefined || text === null) text = '';
    if (typeof text !== 'string') throw new Error('商店回包 cn 必须是字符串');
    if (text === '') return cur;
    text.split('#').forEach((pair) => {
      if (!pair) return;
      const p = pair.split(':');
      if (p.length !== 2) throw new Error('商店回包 cn 条目非法：' + pair);
      const id = Number(p[0]), num = Number(p[1]);
      if (!Number.isInteger(id) || id <= 0 || !Number.isFinite(num) || num < 0 || Math.floor(num) !== num) {
        throw new Error('商店回包 cn 条目非法：' + pair);
      }
      if (Object.prototype.hasOwnProperty.call(cur, id)) throw new Error('商店回包 cn 代币重复：' + id);
      cur[id] = num;
    });
    return cur;
  }
  function itemState(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('商店回包不是对象');
    const key = 'bi' + cfg.index;
    let st = raw[key];
    if (st === undefined || st === null) st = {};
    if (typeof st !== 'object' || Array.isArray(st)) throw new Error('商店状态 ' + key + ' 不是对象');
    let pv = st.pv;
    if (pv === undefined || pv === null) pv = {};
    if (typeof pv !== 'object' || Array.isArray(pv)) throw new Error('商店状态 ' + key + '.pv 不是对象');
    let rawPl = pv.pl;
    if (rawPl === undefined || rawPl === null) rawPl = [];
    if (!Array.isArray(rawPl)) throw new Error('商店状态 ' + key + '.pv.pl 必须是数组');
    const pl = rawPl.map((x, idx) => {
      if (!x || typeof x !== 'object' || Array.isArray(x)) throw new Error('商店状态 ' + key + '.pv.pl[' + idx + '] 不是对象');
      const pg = strictFlag(x.pg, key + '.pv.pl[' + idx + '].pg');
      const po = strictFlag(x.po, key + '.pv.pl[' + idx + '].po');
      return {pg: pg, po: po, claimed: pg || po};
    });
    const pg = strictFlag(pv.pg, key + '.pv.pg');
    const po = strictFlag(pv.po, key + '.pv.po');
    return {claimed: pg || po, pg: pg, po: po, pl: pl, tl: strictNonneg(st.tl, key + '.tl')};
  }
  let comboItem = null;
  if (cfg.comboType) {
    try { comboItem = A.StrengthenComboItem.createByString(String(cfg.comboType)); } catch (e) {}
  }
  const invOf = (grant) => {
    if (!grant) return null;
    const v = A.ActUtil.getMyMaterilaById(Number(grant.type), Number(grant.id));
    if (v === null || v === undefined) return null;
    return strictNonneg(v, '养成材料库存');
  };
  const petSnap = (p) => {
    const rec = {
      id: n(safe(() => p.id || p._nPetId)), raceId: n(safe(() => p.raceId || p._nRaceId)),
      name: String(safe(() => p.name || p._sName) || ''), level: n(safe(() => p.level || p._nLevel)),
      isGiftMaxMatch: !!safe(() => (typeof p.isGiftMaxMatch === 'function' ? p.isGiftMaxMatch() : p.isGiftMaxMatch)),
      isGiftMaxLevel: !!safe(() => (typeof p.isGiftMaxLevel === 'function' ? p.isGiftMaxLevel() : p.isGiftMaxLevel)),
      redStarSlots: 0, sourceStar: 0, sourceStage: 0, sourceMaxStar: 0, sourceMaxStage: 0,
      yuanhunSlots: 0, yuanhunActive: 0, yuanhunSlotList: [], astrolabeChains: [], reachCombo: false, redStarPlan: null,
    };
    try {
      const sg = safe(() => p.starGod) || safe(() => p.petBuild && p.petBuild.pro_stargod && p.petBuild.pro_stargod.stargod);
      const slots = sg && sg.slots ? Array.from(sg.slots) : [];
      rec.redStarSlots = slots.filter((s) => s && n(safe(() => s._nQuality || s.quality)) === 6).length;
    } catch (e) {}
    try {
      const se = safe(() => p.petSacredEquipment) || safe(() => p.petBuild && p.petBuild.pro_sacredEquipment && p.petBuild.pro_sacredEquipment.sacredEquipment);
      const slot = (se && se.slots && se.slots[0]) || (se && se.getSlot ? se.getSlot() : null);
      if (slot) {
        rec.sourceStar = n(safe(() => slot._nStarLevel || slot.starLevel || slot._nLevel));
        rec.sourceStage = n(safe(() => slot._nStageLevel || slot.stageLevel || slot._nStage));
        rec.sourceMaxStar = n(safe(() => slot._nMaxStarLevel || slot.maxStarLevel || slot._nMaxLevel));
        rec.sourceMaxStage = n(safe(() => slot._nMaxStageLevel || slot.maxStageLevel || slot._nMaxStage));
      }
    } catch (e) {}
    try {
      const pb = safe(() => p.petBadge) || safe(() => p.petBuild && p.petBuild.pro_badge && p.petBuild.pro_badge.badge);
      const slots = pb && pb.slots ? Array.from(pb.slots) : [];
      rec.yuanhunSlots = slots.length;
      rec.yuanhunActive = slots.filter((s) => s && s.isActivateExclusive).length;
      rec.yuanhunSlotList = slots.map((s, idx) => ({
        index: idx,
        jobId: n(safe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0)),
        jobLevel: n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0)),
        exclusiveId: n(safe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!safe(() => s && s.isActivateExclusive),
      }));
    } catch (e) {}
    try {
      const astro = safe(() => p.petAstrolabe) || safe(() => p.petBuild && p.petBuild.pro_astrolabe && p.petBuild.pro_astrolabe.astrolabe);
      const chains = astro && Array.isArray(astro.chains) ? astro.chains : [];
      rec.astrolabeChains = chains.map((ch, ci) => {
        const slots = Array.isArray(ch && ch.slots) ? ch.slots : [];
        return {
          index: n(safe(() => ch.index)) || ci,
          slots: slots.map((sl, si) => {
            const def = safe(() => sl.getTraceDefine()) || {};
            const loc = def.locatedType || {};
            return {
              index: si,
              defineId: n(safe(() => sl.defineId || sl._defineId || def.defineId)),
              isLighted: !!safe(() => sl.isLighted),
              isExclusive: !!safe(() => def.isExclusive),
              isSenior: !!safe(() => loc.isSenior),
              isJunior: !!safe(() => loc.isJunior),
              isCenter: !!safe(() => loc.isCenter),
              isTBD: !!safe(() => def.isTBD),
              battlePower: n(safe(() => def.battlePower)),
            };
          }),
        };
      });
    } catch (e) {}
    if (comboItem && sc) rec.reachCombo = !!safe(() => sc.checkPetIsReachCombo(p, comboItem));
    rec.redStarPlan = pickRedStar(p);
    return rec;
  };
  const livePackPets = () => {
    if (!pd) throw new Error('PetDataService unavailable');
    const list = pd.getMyPets(0, true);
    if (!Array.isArray(list)) throw new Error('pack 返回不是数组');
    list.forEach((p, idx) => {
      const id = n(safe(() => p.id || p._nPetId));
      const raceId = n(safe(() => p.raceId || p._nRaceId));
      const level = n(safe(() => p.level || p._nLevel));
      if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(raceId) || raceId <= 0 || !Number.isFinite(level) || level < 0) {
        throw new Error('pack[' + idx + '] 精灵记录非法：id=' + id + ' raceId=' + raceId + ' level=' + level);
      }
    });
    return list;
  };
  const readPet = (pid) => {
    for (const p of livePackPets()) {
      if (n(safe(() => p.id || p._nPetId)) === Number(pid)) return petSnap(p);
    }
    return null;
  };
  const listAllPetsLive = async () => {
    const rows = [];
    for (const p of livePackPets()) {
      rows.push({
        id: n(safe(() => p.id || p._nPetId)),
        raceId: n(safe(() => p.raceId || p._nRaceId)),
        bag: 'pack',
      });
    }
    if (!ws || typeof ws.viewAllPetInWarehouse !== 'function') throw new Error('PetWarehouseService unavailable');
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) throw new Error(wh.__error);
    if (!Array.isArray(wh.list)) throw new Error('warehouse 返回不是数组');
    wh.list.forEach((p, idx) => {
      const id = n(safe(() => p.id || p._nPetId));
      const raceId = n(safe(() => p.raceId || p._nRaceId));
      if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(raceId) || raceId <= 0) {
        throw new Error('warehouse[' + idx + '] 精灵记录非法：id=' + id + ' raceId=' + raceId);
      }
      rows.push({id: id, raceId: raceId, bag: 'vip'});
    });
    return rows;
  };
  const astrolabeChainPlan = (pet) => {
    const chains = Array.isArray(pet && pet.astrolabeChains) ? pet.astrolabeChains : [];
    for (const ch of chains) {
      const slots = Array.isArray(ch && ch.slots) ? ch.slots : [];
      if (slots.some((s) => s && s.isExclusive)) continue;
      const junior = slots.find((s) => s && s.isJunior);
      const senior = slots.find((s) => s && s.isSenior);
      if (!junior || !senior || junior.isTBD || senior.isTBD) continue;
      if (!junior.isLighted && !senior.isLighted) return {chainIndex: Number(ch.index)};
    }
    return null;
  };
  const comboBlocked = (pet) => {
    if (!pet) return '目标精灵不在背包';
    const c = String(cfg.comboType || '');
    if (['7', '8', '11', '41', '62', '91', '31'].includes(c) && pet.reachCombo === true) {
      return '目标精灵已达到该养成组合';
    }
    if (c === '84' && !astrolabeChainPlan(pet)) {
      return '目标精灵没有可激活的普通星迹线（需内圈与外圈均未激活）';
    }
    if (c === '44' && pet.yuanhunSlots > 0 && pet.yuanhunActive >= pet.yuanhunSlots) {
      return '目标精灵专属元魂已全部觉醒';
    }
    if (c === '44' && Array.isArray(pet.yuanhunSlotList) && pet.yuanhunSlotList.length && !pet.yuanhunSlotList.some((s) => s && Number(s.exclusiveId) > 0 && !s.isActivateExclusive)) {
      return '目标精灵没有可觉醒的专属元魂槽';
    }
    if (c === '92' && pet.sourceMaxStage > 0 && pet.sourceStage >= pet.sourceMaxStage) {
      return '目标精灵源兽神觉已满阶';
    }
    return null;
  };
  const raw0 = await xt(cfg.exchangeReadCmd, {i: cfg.shopId});
  if (!raw0 || raw0.__timeout || raw0.__error) {
    out.errors.push('兑换前 getInfo 失败：' + respErr(raw0));
    return out;
  }
  const cur0 = parseCurrencies(raw0);
  const st0 = itemState(raw0);
  const isPet = cfg.kind === 'PetOpen' || cfg.kind === 'PetGain' || cfg.kind === 'Choice';
  const qty = isPet ? 1 : Number(cfg.qty || 1);
  const need = Number(cfg.cost || 0) * qty;
  out.before = {currencies: cur0, item: st0, kind: cfg.kind, qty: qty};
  if (isPet) {
    if (st0.claimed) { out.errors.push('商品已兑换/已开启，未发送写请求'); return out; }
    if (st0.tl >= Number(cfg.limit || 1)) { out.errors.push('商品可兑换次数已用尽，未发送写请求'); return out; }
    if (cfg.kind === 'Choice') {
      const oi = Number(cfg.optionIndex);
      if (!(oi >= 0) || !st0.pl || !st0.pl[oi]) { out.errors.push('任选商品缺少有效选项索引，未发送写请求'); return out; }
      if (st0.pl.some((x) => x && x.claimed)) { out.errors.push('任选商品已有选项被领取，未发送写请求'); return out; }
    }
  } else {
    if (st0.tl + qty > Number(cfg.limit || 0)) { out.errors.push('超过本期限购，未发送写请求'); return out; }
  }
  if (Number(cur0[cfg.daibiId] || 0) < need) {
    out.errors.push('代币余额不足，未发送写请求'); return out;
  }
  if (isPet) {
    const targetKind = String(cfg.targetKind || cfg.kind || '');
    const targetRace = Number(cfg.targetRace || 0);
    if (!(targetRace > 0)) {
      out.errors.push('缺少目标精灵 raceId，未发送写请求'); return out;
    }
    let all0;
    try { all0 = await listAllPetsLive(); }
    catch (e) { out.errors.push('写前读取背包/仓库失败：' + ((e && e.message) || String(e))); return out; }
    if (all0.some((p) => p.raceId === targetRace)) {
      out.errors.push('写前目标精灵已拥有 raceId=' + targetRace + '，未发送写请求'); return out;
    }
    if (targetKind === 'PetOpen') {
      const directNew = !!cfg.directNew;
      const predId = Number(cfg.predId || 0);
      const predRace = Number(cfg.predRace || 0);
      if (directNew) {
        const req = (Array.isArray(cfg.prereqRaces) && cfg.prereqRaces.length
          ? cfg.prereqRaces : (predRace > 0 ? [predRace] : [])).map(Number).filter((rid) => rid > 0);
        const stale = req.find((rid) => all0.some((p) => p.raceId === rid));
        if (stale) {
          out.errors.push('写前已拥有进化前置 raceId=' + stale + '，直接新获得计划已过期，未发送写请求'); return out;
        }
      } else {
        if (!(predId > 0) || !(predRace > 0)) {
          out.errors.push('进化计划缺少前置实例信息，未发送写请求'); return out;
        }
        const pred = all0.find((p) => p.id === predId);
        if (!pred) {
          out.errors.push('写前未找到进化前置实例 id=' + predId + '，未发送写请求'); return out;
        }
        if (pred.raceId !== predRace) {
          out.errors.push('写前进化前置 raceId 不一致：' + pred.raceId + ' != ' + predRace + '，未发送写请求'); return out;
        }
        if (!cfg.needsMoveToBag && pred.bag !== 'pack') {
          out.errors.push('写前进化前置不在背包且计划未包含取回步骤，未发送写请求'); return out;
        }
      }
    }
  }
  let petBefore = null;
  if (cfg.kind === 'CommonEnhancePrize') {
    petBefore = readPet(cfg.petId);
    if (!petBefore) {
      out.errors.push('背包中未找到目标精灵实例 id=' + cfg.petId); return out;
    }
    if (Number(petBefore.raceId) !== Number(cfg.petRace)) {
      out.errors.push('目标精灵 raceId 不一致：' + petBefore.raceId + ' != ' + cfg.petRace); return out;
    }
    const block = comboBlocked(petBefore);
    if (block) { out.errors.push(block); return out; }
  }
  const grantBefore = cfg.kind === 'BatchMaterial' ? invOf(cfg.grant) : null;
  out.precheckOk = true;
  let ci;
  try { ci = freshCi(); } catch (e) { out.errors.push((e && e.message) || String(e)); return out; }
  const payload = {esi: Number(cfg.shopId), bi: Number(cfg.index), n: qty, ci: ci};
  if (cfg.kind === 'Choice') payload.ch = Number(cfg.optionIndex);
  if (cfg.kind === 'CommonEnhancePrize') {
    payload.ch = 0;
    payload.pi = Number(cfg.petId);
    if (cfg.comboType === '44') {
      const cand = (petBefore.yuanhunSlotList || []).filter((s) => s && Number(s.exclusiveId) > 0 && !s.isActivateExclusive);
      if (!cand.length) { out.errors.push('未找到可觉醒的专属元魂槽'); return out; }
      out.badgeSlot = cand[0];
      payload.x = Number(cand[0].index);
      payload.y = 1;
    }
    if (cfg.comboType === '34') {
      const slot = Number(cfg.starSlot), defineId = Number(cfg.starDefine);
      if (!(slot >= 0) || !(defineId > 0)) { out.errors.push('红星兑换缺少槽位 si 或星神配置 di'); return out; }
      if (!petBefore.redStarPlan || Number(petBefore.redStarPlan.slot) !== slot || Number(petBefore.redStarPlan.defineId) !== defineId) {
        out.errors.push('目标精灵红星槽位/星神配置在校验时发生变化'); return out;
      }
      payload.si = slot;
      payload.di = defineId;
    }
    if (cfg.comboType === '84') {
      const chainIndex = Number(cfg.chainIndex);
      const chainPlan = astrolabeChainPlan(petBefore);
      if (!(chainIndex >= 0) || !chainPlan) { out.errors.push('星迹兑换缺少可激活的星迹链索引 i'); return out; }
      if (Number(chainPlan.chainIndex) !== chainIndex) {
        out.errors.push('目标精灵星迹链状态在校验时发生变化'); return out;
      }
      payload.i = chainIndex;
    }
  }
  out.payload = payload;
  const resp = await xt(cfg.exchangeCmd, payload);
  out.sent = true;
  out.resp = resp;
  out.writeAttempted = Number(out.writeAttempted || 0) + 1;
  const writeStatus = classifyWriteResp(resp);
  if (writeStatus.ok) {
    out.writeOk = Number(out.writeOk || 0) + 1;
  } else if (writeStatus.ambiguous) {
    out.ambiguousWrite = Number(out.ambiguousWrite || 0) + 1;
    out.ambiguous = true;
    out.respError = writeStatus.error;
  } else {
    out.errors.push('兑换请求失败：' + writeStatus.error);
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
  if (isPet) {
    if (cfg.kind === 'Choice') {
      const oi = Number(cfg.optionIndex);
      if (!(st1.pl && st1.pl[oi] && st1.pl[oi].claimed)) {
        out.errors.push('回读兑换商店未看到任选选项已开启/已兑换');
      }
      if (st1.pl && st1.pl.filter((x) => x && x.claimed).length > 1) {
        out.errors.push('回读任选选项状态异常：多个选项已占用');
      }
    } else if (!st1.claimed) {
      out.errors.push('回读兑换商店未看到商品已开启/已兑换');
    }
  } else if (!(st1.tl >= st0.tl + qty)) {
    out.errors.push('回读兑换商店限购计数未增加：' + st0.tl + ' -> ' + st1.tl + '（期望 +' + qty + '）');
  }
  const beforeCoin = Number(cur0[cfg.daibiId] || 0), afterCoin = Number(cur1[cfg.daibiId] || 0);
  if (!(afterCoin <= beforeCoin - need)) {
    out.errors.push('回读代币未按预期扣减：' + beforeCoin + ' -> ' + afterCoin + '，应扣 ' + need);
  }
  if (cfg.kind === 'CommonEnhancePrize') {
    const petAfter = readPet(cfg.petId);
    out.verify = {petBefore: petBefore, petAfter: petAfter};
    if (!petAfter) {
      out.errors.push('回读背包未找到目标精灵实例 id=' + cfg.petId);
    } else {
      const c = String(cfg.comboType || '');
      if (c === '11' || c === '7') {
        if (!(petAfter.level > petBefore.level || petAfter.reachCombo === true)) {
          out.errors.push('回读未检测到等级提升（Lv' + petBefore.level + ' -> Lv' + petAfter.level + '）');
        }
      } else if (c === '31' || c === '91' || c === '41') {
        if (!(petAfter.reachCombo === true)) out.errors.push('回读未检测到目标养成组合达成');
      } else if (c === '44') {
        const slotBefore = out.badgeSlot || null;
        const slotAfter = slotBefore ? ((petAfter.yuanhunSlotList || []).find((s) => s && Number(s.index) === Number(slotBefore.index)) || null) : null;
        out.verify.badgeSlotBefore = slotBefore;
        out.verify.badgeSlotAfter = slotAfter;
        if (!(petAfter.yuanhunActive > petBefore.yuanhunActive)) {
          out.errors.push('回读未检测到专属元魂觉醒数增加（' + petBefore.yuanhunActive + ' -> ' + petAfter.yuanhunActive + '）');
        }
        if (slotAfter && !slotAfter.isActivateExclusive) {
          out.errors.push('回读目标专属元魂槽仍未觉醒（槽位 ' + slotBefore.index + '）');
        }
      } else if (c === '92') {
        if (!(petAfter.sourceStage > petBefore.sourceStage)) {
          out.errors.push('回读未检测到源兽神觉阶数增加（' + petBefore.sourceStage + ' -> ' + petAfter.sourceStage + '）');
        }
      } else if (c === '34') {
        if (!(petAfter.redStarSlots > petBefore.redStarSlots)) {
          out.errors.push('回读未检测到红色星神数量增加');
        }
      } else if (c === '84') {
        const chainIndex = Number(cfg.chainIndex);
        const chainBefore = (petBefore.astrolabeChains || []).find((ch) => Number(ch.index) === chainIndex) || null;
        const chainAfter = (petAfter.astrolabeChains || []).find((ch) => Number(ch.index) === chainIndex) || null;
        out.verify.starChainBefore = chainBefore;
        out.verify.starChainAfter = chainAfter;
        if (!chainBefore || !chainAfter) {
          out.errors.push('回读未找到目标星迹链 index=' + chainIndex);
        } else {
          const litBefore = (chainBefore.slots || []).filter((s) => s && s.isLighted).length;
          const litAfter = (chainAfter.slots || []).filter((s) => s && s.isLighted).length;
          if (!(litAfter > litBefore)) out.errors.push('回读未检测到星迹链点亮数增加（' + litBefore + ' -> ' + litAfter + '）');
          if ((chainAfter.slots || []).some((s) => s && !s.isLighted)) out.errors.push('回读目标星迹链仍有未点亮星迹');
        }
      } else {
        out.warnings.push('未配置该强化类型专属回读字段，已通过限购计数+代币扣除校验');
      }
    }
  } else if (cfg.kind === 'BatchMaterial') {
    const grantAfter = invOf(cfg.grant);
    out.verify = {inventoryBefore: grantBefore, inventoryAfter: grantAfter};
    if (grantBefore !== null && grantAfter !== null && grantAfter - grantBefore < Number((cfg.grant || {}).num || 1) * qty) {
      out.warnings.push('库存增量小于期望（' + (grantAfter - grantBefore) + ' < ' + (Number((cfg.grant || {}).num || 1) * qty) + '），以商店限购计数与余额扣减为准');
    }
  }
  if (out.ambiguous && out.errors.length > 0) {
    out.errors.push('写请求回包不确定且回读未确认：' + (out.respError || 'unknown'));
  }
  out.ok = out.errors.length === 0;
  if (out.ambiguous && out.ok) {
    out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;
    out.verifiedByReadback = true;
    out.warnings.push('写请求回包不确定（' + (out.respError || 'unknown') + '），但兑换商店与背包/货币回读一致，已按回读确认成功');
  }
  return out;
})()
"""
