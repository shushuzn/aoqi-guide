"""联盟商店读写 JS 模板。

从 `scripts/aoqi-league-shop.py` 下沉的静态模板，脚本通过静态导入继续保留原有属性。
"""
from __future__ import annotations

READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {
    ok: false, errors: [], pack: [], warehouse: [], shopRaw: null,
    currency: null, inLeague: null, leagueName: "", leagueLv: null,
    inventory: {}, readAt: new Date().toISOString(),
  };
  if (!A || !A.ServiceContainer) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sc = SC.getService('StrengthenComboService');
  const ls = SC.getService('LeagueService');
  if (!pd || !ws) {
    out.errors.push('PetDataService/PetWarehouseService unavailable');
    return out;
  }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient && A.SocketClient.instance;
    let done = false;
    let t = null;
    const cleanup = () => {
      try { sock && sock.removeEventListener(cmd, on); } catch (e) {}
      clearTimeout(t);
    };
    const on = (e) => {
      if (done) return;
      done = true;
      cleanup();
      resolve((e && e.params) ? e.params : (e || {}));
    };
    t = setTimeout(() => {
      if (done) return;
      done = true;
      cleanup();
      resolve({__timeout: true, cmd: cmd});
    }, cfg.waitMs);
    try {
      if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) {
      if (done) return;
      done = true;
      cleanup();
      resolve({__error: (e && e.message) || String(e), cmd: cmd});
    }
  });
  let comboItems = [];
  try {
    comboItems = (cfg.combos || []).map((c) => {
      try {
        return [String(c), A.StrengthenComboItem.createByString(String(c))];
      } catch (e) {
        return [String(c), null];
      }
    });
  } catch (e) { out.errors.push('combo init: ' + ((e && e.message) || String(e))); }
  const petSnap = (p, bag) => {
    const rid = n(safe(() => p.raceId || p._nRaceId));
    const pid = n(safe(() => p.id || p._nPetId));
    const rec = {
      id: pid, raceId: rid, bag: bag,
      name: String(safe(() => p.name || p._sName) || ''),
      level: n(safe(() => p.level || p._nLevel)),
      power: n(safe(() => p.battlePower || p._nBattlePower)),
      sourceStar: 0, sourceStage: 0, sourceMaxStar: 0, sourceMaxStage: 0,
      yuanhunActive: 0, yuanhunSlots: 0, yuanhunMaxLevel: 0, yuanhunSlotList: [],
      reachCombo: {},
    };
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
      rec.yuanhunMaxLevel = slots.reduce((m, s) => Math.max(m, n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0))), 0);
      rec.yuanhunSlotList = slots.map((s, idx) => ({
        index: idx,
        jobId: n(safe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0)),
        jobLevel: n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0)),
        exclusiveId: n(safe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!safe(() => s && s.isActivateExclusive),
      }));
    } catch (e) {}
    for (const pair of comboItems) {
      const c = pair[0];
      const it = pair[1];
      if (!it || !sc) continue;
      rec.reachCombo[c] = !!safe(() => sc.checkPetIsReachCombo(p, it));
    }
    rec.isSourceStarMax = rec.sourceMaxStar > 0 && rec.sourceStar >= rec.sourceMaxStar;
    rec.isSourceStageMax = rec.sourceMaxStage > 0 && rec.sourceStage >= rec.sourceMaxStage;
    return rec;
  };
  try {
    const pack = pd.getMyPets(0, true);
    if (!Array.isArray(pack)) throw new Error('getMyPets 返回不是数组');
    pack.forEach((p, idx) => {
      const rec = petSnap(p, 'pack');
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('pack[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      out.pack.push(rec);
    });
  } catch (e) {
    out.errors.push('pack: ' + ((e && e.message) || String(e)));
  }
  try {
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try {
        ws.viewAllPetInWarehouse((list) => finish({list: list}));
      } catch (e) {
        finish({__error: (e && e.message) || String(e)});
      }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    const whList = Array.isArray(wh.list) ? wh.list : [];
    if (!Array.isArray(wh.list) && !wh.__error) out.errors.push('warehouse 返回不是数组');
    whList.forEach((p, idx) => {
      const rec = {
        id: n(safe(() => p.id || p._nPetId)),
        raceId: n(safe(() => p.raceId || p._nRaceId)),
        name: String(safe(() => p.name || p._sName) || ''),
        level: n(safe(() => p.level || p._nLevel)),
        bag: 'vip',
      };
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('warehouse[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      out.warehouse.push(rec);
    });
  } catch (e) {
    out.errors.push('warehouse svc: ' + ((e && e.message) || String(e)));
  }
  try {
    const raw = await xt(cfg.readCmd, {});
    if (!raw || raw.__timeout || raw.__error) {
      out.errors.push('shop read failed: ' + ((raw && (raw.__error || 'timeout')) || 'empty'));
    } else {
      out.shopRaw = raw;
    }
  } catch (e) {
    out.errors.push('shop read exception: ' + ((e && e.message) || String(e)));
  }
  if (!ls) {
    out.errors.push('LeagueService unavailable');
  } else {
    out.inLeague = !!safe(() => (typeof ls.hasLeague === 'function' ? ls.hasLeague() : ls.hasLeague));
    out.leagueName = String(safe(() => ls.myLeagueBriefInfo && ls.myLeagueBriefInfo._name) || '');
    const lv = safe(() => ls.myLeagueBriefInfo && ls.myLeagueBriefInfo._lv);
    out.leagueLv = lv === null || lv === undefined ? null : n(lv);
    const rawCoin = safe(() => ls.myMemberInfo && (ls.myMemberInfo._contributionCoin !== undefined ? ls.myMemberInfo._contributionCoin : ls.myMemberInfo.contributionCoin));
    out.currency = rawCoin === null || rawCoin === undefined ? null : n(rawCoin);
  }
  for (const key of (cfg.inventoryKeys || [])) {
    const parts = String(key).split(':');
    try {
      const v = A.ActUtil.getMyMaterilaById(Number(parts[0]), Number(parts[1]));
      out.inventory[key] = v === null || v === undefined ? null : n(v);
    } catch (e) {
      out.inventory[key] = null;
    }
  }
  out.ok = out.errors.length === 0 && !!out.shopRaw;
  return out;
})()
"""


BUY_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {
    ok: false, sent: false, errors: [], warnings: [], itemIndex: cfg.itemIndex,
    itemName: cfg.itemName, kind: cfg.kind, qty: cfg.qty,
    payload: null, resp: null, before: null, after: null, verify: {},
    writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, ambiguous: false, respError: null,
    ambiguousConfirmedWrite: 0, verifiedByReadback: false,
    at: new Date().toISOString(),
  };
  if (!A || !A.ServiceContainer || !A.SocketClient) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sc = SC.getService('StrengthenComboService');
  const ls = SC.getService('LeagueService');
  if (!pd) {
    out.errors.push('PetDataService unavailable');
    return out;
  }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient && A.SocketClient.instance;
    let done = false;
    let t = null;
    const cleanup = () => {
      try { sock && sock.removeEventListener(cmd, on); } catch (e) {}
      clearTimeout(t);
    };
    const on = (e) => {
      if (done) return;
      done = true;
      cleanup();
      resolve((e && e.params) ? e.params : (e || {}));
    };
    t = setTimeout(() => {
      if (done) return;
      done = true;
      cleanup();
      resolve({__timeout: true, cmd: cmd});
    }, cfg.waitMs);
    try {
      if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) {
      if (done) return;
      done = true;
      cleanup();
      resolve({__error: (e && e.message) || String(e), cmd: cmd});
    }
  });
__WRITE_RESP_CLASSIFIER__
  const respOk = (r) => classifyWriteResp(r).ok;
  const strictNonneg = (v, label) => {
    const x = Number(v);
    if (v === null || v === undefined || !Number.isFinite(x) || x < 0 || Math.floor(x) !== x) {
      throw new Error(label + ' 非法：' + String(v));
    }
    return x;
  };
  const shopOf = (raw) => {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('商店回包不是对象');
    const shop = raw.si6;
    if (!shop || typeof shop !== 'object' || Array.isArray(shop)) throw new Error('商店回包 si6 不是对象');
    return shop;
  };
  const stateOf = (raw) => {
    const shop = shopOf(raw);
    const key = 'bi' + cfg.itemIndex;
    const st0 = shop[key];
    if (st0 !== undefined && st0 !== null && (typeof st0 !== 'object' || Array.isArray(st0))) {
      throw new Error('商店状态 ' + key + ' 不是对象');
    }
    const st = st0 || {};
    const used = st[cfg.limitKey] === undefined || st[cfg.limitKey] === null
      ? 0 : strictNonneg(st[cfg.limitKey], '商店状态 ' + key + '.' + cfg.limitKey);
    const ulv = shop.ulv === undefined || shop.ulv === null ? 0 : strictNonneg(shop.ulv, '商店 si6.ulv');
    return {used: used, raw: st, ulv: ulv};
  };
  const coinOf = () => {
    if (!ls || !ls.myMemberInfo) return null;
    const v = ls.myMemberInfo._contributionCoin !== undefined ? ls.myMemberInfo._contributionCoin : ls.myMemberInfo.contributionCoin;
    if (v === null || v === undefined) return null;
    return strictNonneg(v, '个人贡献币余额');
  };
  const hasLeague = () => {
    if (!ls) return false;
    return !!safe(() => (typeof ls.hasLeague === 'function' ? ls.hasLeague() : ls.hasLeague));
  };
  const invOf = (t, i) => {
    const v = A.ActUtil.getMyMaterilaById(Number(t), Number(i));
    if (v === null || v === undefined) return null;
    return strictNonneg(v, '养成材料库存');
  };
  let comboItem = null;
  if (cfg.combo) {
    try { comboItem = A.StrengthenComboItem.createByString(String(cfg.combo)); } catch (e) {}
  }
  const petSnap = (p) => {
    const rec = {
      id: n(safe(() => p.id || p._nPetId)),
      raceId: n(safe(() => p.raceId || p._nRaceId)),
      name: String(safe(() => p.name || p._sName) || ''),
      level: n(safe(() => p.level || p._nLevel)),
      sourceStar: 0, sourceStage: 0, sourceMaxStar: 0, sourceMaxStage: 0,
      yuanhunActive: 0, yuanhunSlots: 0, yuanhunMaxLevel: 0, yuanhunSlotList: [],
      reachCombo: false,
    };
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
      rec.yuanhunMaxLevel = slots.reduce((m, s) => Math.max(m, n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0))), 0);
      rec.yuanhunSlotList = slots.map((s, idx) => ({
        index: idx,
        jobId: n(safe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0)),
        jobLevel: n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0)),
        exclusiveId: n(safe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!safe(() => s && s.isActivateExclusive),
      }));
    } catch (e) {}
    if (comboItem && sc) rec.reachCombo = !!safe(() => sc.checkPetIsReachCombo(p, comboItem));
    rec.isSourceStarMax = rec.sourceMaxStar > 0 && rec.sourceStar >= rec.sourceMaxStar;
    rec.isSourceStageMax = rec.sourceMaxStage > 0 && rec.sourceStage >= rec.sourceMaxStage;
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
    const pack = livePackPets();
    for (const p of pack) {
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
  const readShop = async () => {
    const raw = await xt(cfg.readCmd, {});
    if (!respOk(raw)) return {ok: false, error: (raw && (raw.__error || (raw.__timeout ? 'timeout' : 'bad response'))) || 'empty', raw: raw};
    return {ok: true, raw: raw};
  };
  const comboBlocked = (pet) => {
    if (!pet) return '目标精灵不在背包';
    const c = cfg.comboType;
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

  // 1) 请求前重新读取：联盟商店限购/解锁、个人贡献币、强化目标精灵状态
  const s0 = await readShop();
  if (!s0.ok) {
    out.errors.push('pre-read shop failed: ' + s0.error);
    return out;
  }
  const raw0 = s0.raw;
  const st0 = stateOf(raw0);
  const coins0 = coinOf();
  out.before = {used: st0.used, buildingLevel: st0.ulv, currency: coins0, shopRaw: raw0};
  if (!hasLeague()) {
    out.errors.push('当前未加入联盟');
  }
  if (cfg.unlockThreshold === null || cfg.unlockThreshold === undefined) {
    out.errors.push('解锁条件未支持');
  } else if (st0.ulv < Number(cfg.unlockThreshold)) {
    out.errors.push('商品未解锁：当前联盟建筑等级 ' + st0.ulv + ' 低于 ' + cfg.unlockThreshold);
  }
  if (st0.used + cfg.qty > cfg.limit) {
    out.errors.push('超过限购：已兑换 ' + st0.used + ' + ' + cfg.qty + ' > ' + cfg.limit);
  }
  const needCoins = Number(cfg.cost) * Number(cfg.qty);
  if (coins0 === null) {
    out.errors.push('个人贡献币余额读取失败');
  } else if (coins0 < needCoins) {
    out.errors.push('个人贡献币不足：余额 ' + coins0 + ' < 需要 ' + needCoins);
  }
  let petBefore = null;
  if (cfg.kind === 'CommonEnhancePrize') {
    petBefore = readPet(cfg.petId);
    if (!petBefore) {
      out.errors.push('背包中未找到目标精灵实例 id=' + cfg.petId);
    } else {
      if (cfg.petRace && petBefore.raceId !== Number(cfg.petRace)) {
        out.errors.push('目标精灵 raceId 不一致：' + petBefore.raceId + ' != ' + cfg.petRace);
      }
      const block = comboBlocked(petBefore);
      if (block) out.errors.push(block);
    }
  }
  if (cfg.kind === 'Choice') {
    const pv = (st0.raw.pv && st0.raw.pv.pl) || [];
    const entry = pv[Number(cfg.optionIndex)];
    if (entry && (entry.pg || entry.po)) {
      out.errors.push('任选精灵已获得/已开启，禁止重复兑换');
    }
  }
  if (cfg.kind === 'Choice' && (cfg.optionKind === 'PetOpen' || cfg.optionKind === 'PetGain')) {
    const targetRace = Number(cfg.choicePetRace || 0);
    if (!(targetRace > 0)) {
      out.errors.push('任选精灵缺少目标 raceId');
    } else {
      let all0 = null;
      try { all0 = await listAllPetsLive(); }
      catch (e) { out.errors.push('写前读取背包/仓库失败：' + ((e && e.message) || String(e))); }
      if (all0) {
        if (all0.some((p) => p.raceId === targetRace)) {
          out.errors.push('写前目标精灵已拥有 raceId=' + targetRace + '，禁止兑换');
        } else if (cfg.optionKind === 'PetOpen') {
          if (cfg.choiceDirectNew) {
            const req = (cfg.choicePrereqRaces || []).map(Number).filter((x) => x > 0);
            const stale = req.find((rid) => all0.some((p) => p.raceId === rid));
            if (stale) out.errors.push('写前已拥有进化前置 raceId=' + stale + '，直接新获得计划已过期，禁止兑换');
          } else {
            const predId = Number(cfg.choicePredId || 0);
            const predRace = Number(cfg.choicePredRace || 0);
            const pred = predId > 0 ? all0.find((p) => p.id === predId) : null;
            if (!(predId > 0) || !(predRace > 0)) {
              out.errors.push('任选进化计划缺少前置实例信息，禁止兑换');
            } else if (!pred) {
              out.errors.push('写前未找到任选进化前置实例 id=' + predId + '，禁止兑换');
            } else if (pred.raceId !== predRace) {
              out.errors.push('写前任选进化前置 raceId 不一致：' + pred.raceId + ' != ' + predRace + '，禁止兑换');
            } else if (!cfg.choiceNeedsMoveToBag && pred.bag !== 'pack') {
              out.errors.push('写前任选进化前置不在背包且计划未包含取回步骤，禁止兑换');
            }
          }
        }
      }
    }
  }
  if (out.errors.length) return out;

  // 2) 组装并发送写请求：ci 每次实时生成
  const ci = safe(() => A.ActUtil.getNewChangeSetId());
  if (!ci) {
    out.errors.push('getNewChangeSetId 返回空');
    return out;
  }
  const payload = {bi: Number(cfg.itemIndex), ci: ci, esi: Number(cfg.shopId), n: Number(cfg.qty)};
  if (cfg.kind === 'Choice') {
    payload.ch = Number(cfg.optionIndex);
  } else if (cfg.kind === 'CommonEnhancePrize') {
    payload.ch = 0;
    payload.pi = Number(cfg.petId);
    if (cfg.comboType === '44') {
      // 客户端 PetBadgeActivate.onClickActivate 发送 {pi, x: 槽位下标, y: 1}
      const cand = (petBefore.yuanhunSlotList || []).filter((s) => s && Number(s.exclusiveId) > 0 && !s.isActivateExclusive);
      if (!cand.length) {
        out.errors.push('未找到可觉醒的专属元魂槽');
        return out;
      }
      out.badgeSlot = cand[0];
      payload.x = Number(cand[0].index);
      payload.y = 1;
    }
  }
  out.payload = payload;
  const resp = await xt(cfg.buyCmd, payload);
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
    out.errors.push('写请求失败：' + writeStatus.error);
  }
  await sleep(Math.max(0, Number(cfg.throttleMs) || 0));

  // 3) 写后回读校验
  const s1 = await readShop();
  if (!s1.ok) {
    out.errors.push('post-read shop failed: ' + s1.error);
    return out;
  }
  const raw1 = s1.raw;
  const st1 = stateOf(raw1);
  const coins1 = coinOf();
  const verify = {
    usedDelta: st1.used - st0.used,
    currencyDelta: coins0 === null || coins1 === null ? null : coins0 - coins1,
    expectedUsedDelta: cfg.qty,
    expectedCurrencyDelta: needCoins,
  };
  if (st1.used < st0.used + cfg.qty) {
    out.errors.push('回读限购计数未增加：' + st0.used + ' → ' + st1.used + '（期望 +' + cfg.qty + '）');
  }
  if (coins0 === null || coins1 === null || coins0 - coins1 < needCoins) {
    out.errors.push('回读个人贡献币未扣除：' + coins0 + ' → ' + coins1 + '（期望至少 -' + needCoins + '）');
  }
  out.after = {used: st1.used, buildingLevel: st1.ulv, currency: coins1, shopRaw: raw1};
  if (cfg.kind === 'CommonEnhancePrize') {
    const petAfter = readPet(cfg.petId);
    out.verify.petBefore = petBefore;
    out.verify.petAfter = petAfter;
    if (!petAfter) {
      out.errors.push('写后回读未找到目标精灵实例 id=' + cfg.petId);
    } else {
      const combo = cfg.comboType;
      if (combo === '44') {
        const slotBefore = out.badgeSlot || null;
        const slotAfter = slotBefore ? ((petAfter.yuanhunSlotList || []).find((s) => s && Number(s.index) === Number(slotBefore.index)) || null) : null;
        out.verify.badgeSlotBefore = slotBefore;
        out.verify.badgeSlotAfter = slotAfter;
        if (!(petAfter.yuanhunActive > petBefore.yuanhunActive)) {
          out.errors.push('回读未检测到专属元魂觉醒数增加（' + petBefore.yuanhunActive + ' → ' + petAfter.yuanhunActive + '）');
        }
        if (slotAfter && !slotAfter.isActivateExclusive) {
          out.errors.push('回读目标专属元魂槽仍未觉醒（槽位 ' + slotBefore.index + '）');
        }
      } else if (combo === '92') {
        if (!(petAfter.sourceStage > petBefore.sourceStage)) {
          out.errors.push('回读未检测到源兽神觉阶数增加（' + petBefore.sourceStage + ' → ' + petAfter.sourceStage + '）');
        }
      } else {
        out.warnings.push('未配置该强化类型专属回读字段，已通过限购计数+个人贡献币扣除校验');
      }
    }
  } else if (cfg.kind === 'Choice') {
    const pv = (st1.raw.pv && st1.raw.pv.pl) || [];
    const entry = pv[Number(cfg.optionIndex)];
    out.verify.choiceState = entry || null;
    if (cfg.optionKind === 'Material') {
      const beforeInv = invOf(cfg.optionType, cfg.optionId);
      const afterInv = invOf(cfg.optionType, cfg.optionId);
      out.verify.inventoryBefore = beforeInv;
      out.verify.inventoryAfter = afterInv;
      if (beforeInv !== null && afterInv !== null) {
        const delta = Number(afterInv) - Number(beforeInv);
        verify.inventoryDelta = delta;
        if (delta < Number(cfg.optionNum || 1)) {
          out.warnings.push('材料库存增量小于期望（' + delta + ' < ' + (cfg.optionNum || 1) + '），以商店状态与余额为准');
        }
      }
    } else if (!entry || !(entry.pg || entry.po)) {
      out.warnings.push('任选精灵拥有状态未在 pv 中变化，请人工确认到账');
    }
  } else if (cfg.kind === 'BatchMaterial' && cfg.grant) {
    const g = cfg.grant;
    const beforeInv = invOf(g.type, g.id);
    const afterInv = invOf(g.type, g.id);
    out.verify.inventoryBefore = beforeInv;
    out.verify.inventoryAfter = afterInv;
    if (beforeInv !== null && afterInv !== null) {
      const delta = Number(afterInv) - Number(beforeInv);
      verify.inventoryDelta = delta;
      const expectDelta = Number(g.num) * Number(cfg.qty);
      if (delta < expectDelta) {
        out.warnings.push('材料库存增量小于期望（' + delta + ' < ' + expectDelta + '），以商店状态与余额为准');
      }
    }
  }
  out.verify.summary = verify;
  if (out.ambiguous && out.errors.length > 0) {
    out.errors.push('写请求回包不确定且回读未确认：' + (out.respError || 'unknown'));
  }
  out.ok = out.errors.length === 0;
  if (out.ambiguous && out.ok) {
    out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;
    out.verifiedByReadback = true;
    out.warnings.push('写请求回包不确定（' + (out.respError || 'unknown') + '），但商店扣费与限购计数回读一致，已按回读确认成功');
  }
  return out;
})()
"""
