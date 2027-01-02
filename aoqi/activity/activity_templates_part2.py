# -*- coding: utf-8 -*-
"""活动领取 JS 模板片段 2（由 activity_templates.py 拼接）。"""
from __future__ import annotations

TEMPLATE_PART = r"""      const id = Number(p[0] || 0);
      const num = Number(p[1] || 0);
      return (names[String(id)] || ('代币' + id)) + '*' + num;
    });
    return parts.join('、');
  }
  async function rTaskRead() {
    const raw = await xt('1039_3_0', null);
    if (!respOk(raw)) throw new Error('回归每日任务 getInfo 失败: ' + respErr(raw));
    const lv = Number(raw.lv || 0);
    const rules = cfg.rebackTaskRules[String(lv)];
    if (!rules) throw new Error('不支持的回归每日任务档位 lv=' + lv);
    const tl = Array.isArray(raw.tl) ? raw.tl : [];
    const claimable = [];
    let doneCount = 0;
    for (const rule of rules) {
      const st = tl[rule.type] || {};
      const go = Array.isArray(st.go) ? st.go : [];
      const tp = Number(st.tp || 0);
      if (go[rule.index]) doneCount += 1;
      if (!go[rule.index] && tp >= rule.need) {
        claimable.push({
          type: rule.type, index: rule.index, desc: rule.desc, need: rule.need,
          progress: tp, reward: rule.reward, rewardDesc: rTaskRewardDesc(rule.reward),
        });
      }
    }
    const progressMap = {};
    for (const rule of rules) {
      let row = progressMap[rule.type];
      if (!row) {
        const st = tl[rule.type] || {};
        row = progressMap[rule.type] = {
          type: rule.type, name: rule.taskName || String(rule.type), unit: rule.unit || '',
          progress: Number(st.tp || 0), claimedCount: 0, totalCount: 0, claimableIndexes: [],
          nextIndex: null, nextNeed: null, nextRemaining: null,
          nextReward: null, nextRewardDesc: null,
        };
      }
      row.totalCount += 1;
      const st = tl[rule.type] || {};
      const go = Array.isArray(st.go) ? st.go : [];
      if (go[rule.index]) row.claimedCount += 1;
      else if (row.nextIndex === null) {
        row.nextIndex = rule.index;
        row.nextNeed = rule.need;
        row.nextReward = rule.reward;
        row.nextRewardDesc = rTaskRewardDesc(rule.reward);
      }
      if (!go[rule.index] && row.progress >= rule.need) row.claimableIndexes.push(rule.index);
    }
    const taskProgress = Object.keys(progressMap).map((k) => progressMap[k])
      .sort((a, b) => a.type - b.type)
      .map((row) => Object.assign({}, row, {
        allClaimed: row.nextIndex === null,
        nextRemaining: row.nextIndex === null ? null : Math.max(0, row.nextNeed - row.progress),
      }));
    return { raw: raw, lv: lv, claimable: claimable, doneCount: doneCount, taskProgress: taskProgress };
  }
  async function rExchangeRead() {
    const raw = await xt('1008_20260313_es_2', { i: cfg.rebackExchangeShopId });
    if (!respOk(raw)) throw new Error('回归兑换商店 getInfo 失败: ' + respErr(raw));
    const currencies = {};
    String(raw.cn || '').split('#').filter(Boolean).forEach((pair) => {
      const p = pair.split(':');
      const id = Number(p[0] || 0);
      const num = Number(p[1] || 0);
      if (id > 0 && Number.isFinite(num)) currencies[id] = num;
    });
    const pets = [];
    for (const p of (cfg.rebackExchangePets || [])) {
      const st = raw['bi' + p.index] || {};
      const pv = st.pv || {};
      const claimed = !!(pv.pg || pv.po);
      const used = Number(st.tl || 0);
      const left = p.limit > 0 ? Math.max(0, p.limit - used) : 9999;
      const have = Number(currencies[p.daibiId] || 0);
      if (claimed || left <= 0 || have < p.cost) continue;
      pets.push({
        index: p.index, tabId: p.tabId, tabName: (cfg.rebackExchangeTabNames || {})[String(p.tabId)] || '',
        name: p.name, daibiId: p.daibiId, cost: p.cost,
        costText: p.cost + ' ' + ((cfg.rebackDaibiNames || {})[String(p.daibiId)] || '代币'),
        currency: have, remainingTimes: left, choice: !!p.choice,
        raceId: p.raceId || 0, exchangeType: p.exchangeType || 'unknown',
        evoType: p.evoType || 0, directNew: !!p.directNew,
        prereqRaceId: p.prereqRaceId || 0, prereqName: p.prereqName || '',
        options: Array.isArray(p.options) ? p.options : null,
      });
    }
    pets.sort((a, b) => (a.cost - b.cost) || (a.index - b.index));
    const goods = [];
    for (const g of (cfg.rebackExchangeGoods || [])) {
      const st = raw['bi' + g.index] || {};
      const used = Number(st.tl || 0);
      const left = g.limit > 0 ? Math.max(0, g.limit - used) : 9999;
      const have = Number(currencies[g.daibiId] || 0);
      if (g.forbiddenReason) continue;
      if (left <= 0 || have < g.cost) continue;
      goods.push({
        index: g.index, tabId: g.tabId, tabName: '养成与道具',
        name: g.name, kind: g.kind,
        kindLabel: (cfg.rebackExchangeGoodKindLabels || {})[String(g.kind)] || g.kind,
        daibiId: g.daibiId, cost: g.cost,
        costText: g.cost + ' ' + ((cfg.rebackDaibiNames || {})[String(g.daibiId)] || '代币'),
        currency: have, remainingTimes: left, limit: g.limit,
        requiresPet: g.kind === 'CommonEnhancePrize',
        comboType: g.kind === 'CommonEnhancePrize' ? (g.comboType || '') : '',
        candidateCount: Array.isArray(g.candidates) ? g.candidates.length : 0,
        grant: g.grant || null,
        priorityRank: g.priorityRank || 999,
      });
    }
    goods.sort((a, b) => (a.daibiId - b.daibiId) || (a.priorityRank - b.priorityRank) || (a.tabId - b.tabId) || (a.index - b.index));
    return { raw: raw, currencies: currencies, pets: pets, goods: goods };
  }
  function rTaskKey(t) { return t.type + ':' + t.index; }
  async function runRebackTask() {
    const act = {
      activity: 'reback-task', ok: false, initial: null, claimable: [], claimableTasks: [],
      claimed: [], exchangeablePets: [], exchangeableGoods: [], failed: null, final: null,
      note: '回归兑换商店消耗回归养成币/回归精灵币，精灵与非精灵商品均由用户确认后走 aoqi-reback-exchange-apply.py；只读预览不自动兑换、不替用户选择任选精灵或养成目标',
    };
    try {
      const st0 = await rTaskRead();
      const ex0 = await rExchangeRead();
      act.initial = {
        lv: st0.lv, dailyClaimableCount: st0.claimable.length, dailyDoneCount: st0.doneCount,
        taskProgress: st0.taskProgress,
        exchangeCurrencies: ex0.currencies, exchangeablePetCount: ex0.pets.length,
        exchangeablePetIndices: ex0.pets.map((p) => p.index),
        exchangeableGoodCount: ex0.goods.length,
        exchangeableGoodIndices: ex0.goods.map((g) => g.index),
      };
      act.claimable = st0.claimable;
      act.claimableTasks = st0.claimable;
      act.exchangeablePets = ex0.pets;
      act.exchangeableGoods = ex0.goods;
      const done = [];
      if (APPLY) {
        for (const t of st0.claimable) {
          const payload = { type: t.type, index: t.index, ci: freshCi() };
          const resp = await xt('1039_3_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ type: t.type, index: t.index, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { type: t.type, index: t.index, error: respErr(resp), resp: resp };
            break;
          }
          done.push(t);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await rTaskRead();
        const ex1 = await rExchangeRead();
        act.final = {
          lv: st1.lv, dailyClaimableCount: st1.claimable.length, dailyDoneCount: st1.doneCount,
          taskProgress: st1.taskProgress,
          exchangeCurrencies: ex1.currencies, exchangeablePetCount: ex1.pets.length,
          exchangeablePetIndices: ex1.pets.map((p) => p.index),
          exchangeableGoodCount: ex1.goods.length,
          exchangeableGoodIndices: ex1.goods.map((g) => g.index),
        };
        act.exchangeablePets = ex1.pets;
        act.exchangeableGoods = ex1.goods;
        if (!act.failed) {
          const leftKeys = new Set(st1.claimable.map(rTaskKey));
          const left = done.filter((d) => leftKeys.has(rTaskKey(d)));
          if (left.length) act.failed = { type: left[0].type, index: left[0].index, error: '未在重读状态中变为已领' };
        }
        const doneKeys = new Set(done.map(rTaskKey));
        const stillClaimable = new Set(st1.claimable.map(rTaskKey));
        act.claimed = done.filter((d) => doneKeys.has(rTaskKey(d)) && !stillClaimable.has(rTaskKey(d)));
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-task: ' + JSON.stringify(act.failed));
    out.activities['reback-task'] = act;
  }

  // ---------- 年费团队送豪礼（ClientSA 5920） ----------
  async function qjfkRead(allowUnavailable) {
    const raw = await xt('1019_0', { ai: 5920 });
    if (allowUnavailable && activityUnavailable(raw)) return { unavailable: true, raw: raw };
    if (!respOk(raw)) throw new Error('年费团队送豪礼 getInfo 失败: ' + respErr(raw));
    const rewards = cfg.qjfkRewards.map((r) => {
      const buyState = raw['b' + r.index] || {};
      const gainState = raw['b' + (100 + r.index)] || {};
      const buyCount = Number(buyState['b' + r.index] || 0);
      const gained = !!gainState.oo;
      return {
        index: r.index, name: r.name, time: r.time, cost: r.cost,
        opened: buyCount > 0, buyCount: buyCount, gained: gained,
        claimable: buyCount > 0 && !gained,
        options: r.options.map((o) => {
          const optInfo = { index: o.index, serverIndex: o.serverIndex, rewardType: o.rewardType, desc: o.desc, params: o.params };
          if (o.rewardType === 'PetPool') optInfo.petPool = cfg.qjfkPetPool || [];
          return optInfo;
        })
      };
    });
    return { raw: raw, coins: Number(raw.gc0 || 0), dailyGames: Number(raw.t || 0), rewards: rewards };
  }
  function qjfkPetSnap(p) {
    const slot = p && p.petSacredEquipment && p.petSacredEquipment.getSlot ? p.petSacredEquipment.getSlot() : null;
    return {
      id: Number((p && (p.id || p._nPetId)) || 0),
      raceId: Number((p && (p.raceId || p._nRaceId)) || 0),
      name: String((p && (p.name || p._sName)) || ''),
      level: Number((p && (p.level || p._nLevel)) || 0),
      power: Number((p && (p.battlePower || p._nBattlePower)) || 0),
      gift: Number((p && (p.gift || p._nGift)) || 0),
      giftLevel: Number((p && p.petBuild && p.petBuild.pro_gifted && p.petBuild.pro_gifted.level) || 0),
      isGiftMaxMatch: !!(p && p.isGiftMaxMatch),
      isGiftMaxLevel: !!(p && p.isGiftMaxLevel),
      sbStage: slot ? Number(slot.stageLevel || 0) : -1,
      sbMaxStage: slot ? Number(slot.maxStageLevel || 0) : -1,
      sbStar: slot ? Number(slot.starLevel || 0) : -1,
      sbMaxStar: slot ? Number(slot.maxStarLevel || 0) : -1
    };
  }
  function qjfkMaterialQty(grant) {
    if (!A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function') {
      throw new Error('AQLib.ActUtil.getMyMaterilaById 不可用');
    }
    const val = A.ActUtil.getMyMaterilaById(Number(grant.type), Number(grant.id));
    if (val === null || val === undefined) throw new Error('材料库存读取失败：' + grant.type + ':' + grant.id);
    return Number(val);
  }
  async function qjfkOwnedRaceIds() {
    const SC = A.ServiceContainer;
    const pd = SC && SC.getService('PetDataService');
    const ws = SC && SC.getService('PetWarehouseService');
    if (!pd) throw new Error('PetDataService 不可用');
    if (!ws || typeof ws.viewAllPetInWarehouse !== 'function') throw new Error('PetWarehouseService 不可用');
    const ids = new Set();
    const rows = [];
    let packCount = 0;
    let vipCount = 0;
    const add = (p, idx, bag) => {
      if (!p || typeof p !== 'object' || Array.isArray(p)) throw new Error(bag + '[' + idx + '] 精灵记录不是对象');
      const id = Number((p.id || p._nPetId) || 0);
      const rid = Number((p.raceId || p._nRaceId) || 0);
      const level = Number((p.level || p._nLevel) || 0);
      if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(rid) || rid <= 0 || !Number.isFinite(level) || level < 0) {
        throw new Error(bag + '[' + idx + '] 精灵记录非法：id=' + id + ' raceId=' + rid + ' level=' + level);
      }
      ids.add(rid);
      if (bag === 'pack') packCount += 1; else vipCount += 1;
      rows.push({
        id: id, raceId: rid,
        name: String((p.name || p._sName) || ''),
        level: level, bag: bag
      });
    };
    const pack = pd.getMyPets(0, true);
    if (!Array.isArray(pack)) throw new Error('getMyPets 返回不是数组');
    pack.forEach((p, idx) => add(p, idx, 'pack'));
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) throw new Error('读取仓库精灵失败: ' + wh.__error);
    if (!Array.isArray(wh.list)) throw new Error('viewAllPetInWarehouse 返回不是数组');
    wh.list.forEach((p, idx) => add(p, idx, 'vip'));
    return { ids: ids, packCount: packCount, vipCount: vipCount, pets: rows };
  }
  function qjfkPackSequenceWait(pd, action) {
    return new Promise((resolve) => {
      const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
      let done = false;
      let timer = null;
      const cleanup = () => {
        if (evt) { try { pd.removeEventListener(evt, onEvt); } catch (e) {} }
        if (timer) clearTimeout(timer);
      };
      const finish = (v) => { if (done) return; done = true; cleanup(); resolve(v); };
      const onEvt = () => finish({ ok: true });
      try {
        if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
        pd.addEventListener(evt, onEvt);
        timer = setTimeout(() => finish({ ok: false, error: 'PACK_SEQUENCE_UPDATE timeout' }), waitMs);
        action();
      } catch (e) { finish({ ok: false, error: (e && e.message) || String(e) }); }
    });
  }
  function qjfkEvolveNextAction(sel, ctx, extra) {
    extra = extra || {};
    const evi = Number(sel.evolveEvi || 0);
    const petId = Number(extra.petId || 0);
    const directNew = !!extra.directNew;
    const ambiguous = !!extra.ambiguousWrite;
    const args = ['--ri', String(ctx.raceId)];
    if (directNew) args.push('--pi', '-1');
    else if (petId > 0) args.push('--pi', String(petId));
    if (evi > 0) args.push('--evi', String(evi));
    return {
      type: ambiguous ? 'verifyEvolution' : 'evolve',
      action: ambiguous ? 'verifyReadOnly' : 'applyEvolution',
      ambiguousWrite: ambiguous,
      command: 'aoqi-pet-evo.py', targetRace: Number(ctx.raceId),
      prereqRaces: ctx.prereq.slice(), evi: evi, petId: petId,
      directNew: directNew,
      requestedPet: Number(sel.evolvePet || 0),
      retrievedToPack: !!(extra.retrievedToPack),
      args: args,
      applyNote: ambiguous
        ? '写响应不确定：先只读执行上述参数核对目标与前置状态，勿直接重复写；确认未获得且无目标精灵后再加 --apply --user-said <用户原话>'
        : '确认后加 --apply --user-said <用户原话>',
      reason: extra.reason || (directNew
        ? 'PetOpen 无已拥有前置，官方 evoType 支持直接新获得，可执行 1022_1 {pi:-1, ch:0}'
        : 'PetOpen 仅开启进化入口，需使用已拥有前置进入进化面板')
    };
  }
  async function qjfkEvolvePetOpen(sel, ctx, owned1) {
    const evo = {
      ok: false, verified: false, ambiguousWrite: false, verifiedByReadback: false,
      ambiguousConfirmedWrite: 0, ambiguousPendingWrite: 0,
      ri: Number(ctx.raceId), evi: Number(sel.evolveEvi || 0),
      requestedPet: Number(sel.evolvePet || 0), pi: 0, predRace: 0, predName: '', predLevel: 0, predBag: '',
      directNew: false, move: null, payload: null, response: null, writeStatus: null,
      errors: [], warnings: [], after: null
    };
    let owned2 = null;
    try {
      const SC = A.ServiceContainer;
      const pd = SC && SC.getService('PetDataService');
      const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
      if (!pd) { evo.errors.push('PetDataService 不可用'); return evo; }
      const evi = Number(evo.evi || 0);
      if (!(evi > 0)) { evo.errors.push('缺少官方 cmdEvoId，无法执行 PetOpen 进化'); return evo; }
      const evoType = Number(ctx.evoType || sel.evolveType || 0);
      if (evoType && evoType !== 1 && evoType !== 2 && evoType !== 3) {
        evo.errors.push('官方 evoType=' + evoType + ' 非法，拒绝猜测获得路线');
        return evo;
      }
      let live0 = null;
      try {
        live0 = await qjfkOwnedRaceIds();
      } catch (e) {
        evo.errors.push('写前读取背包/仓库失败: ' + ((e && e.message) || String(e)));
        return evo;
      }
      const allPets0 = live0.pets || [];
      if (allPets0.some((p) => Number(p.raceId) === Number(ctx.raceId))) {
        evo.errors.push('写前目标精灵已拥有 raceId=' + ctx.raceId + '，拒绝重复发送 1022_1');
        return evo;
      }
      const rows = allPets0.filter((p) => ctx.prereq.indexOf(Number(p.raceId)) >= 0);
      let useDirectNew = false;
      if (evoType === 1) {
        useDirectNew = true;
      } else if (evoType === 2) {
        if (!rows.length) { evo.errors.push('官方 evoType=2 仅支持放入前置进化，但未找到可放入进化的前置精灵'); return evo; }
      } else if (evoType === 3) {
        useDirectNew = !rows.length;
      } else {
        useDirectNew = !rows.length && !!ctx.directNew;
      }
      let pred = null;
      if (useDirectNew) {
        if (evo.requestedPet > 0) {
          evo.errors.push('当前路线为直接新获得，不允许同时指定前置实例 pet=' + evo.requestedPet);
          return evo;
        }
        evo.directNew = true;
        evo.pi = -1;
        evo.predRace = 0;
        evo.predName = '';
        evo.predLevel = 0;
        evo.predBag = 'none';
      } else if (evo.requestedPet > 0) {
        pred = rows.filter((p) => Number(p.id) === evo.requestedPet)[0] || null;
        if (!pred) {
          const anyPet = allPets0.filter((p) => Number(p.id) === evo.requestedPet)[0];
          if (anyPet) {
            evo.errors.push('指定前置精灵实例 raceId=' + anyPet.raceId + ' 不在官方进化前置范围 '
              + ctx.prereq.join(',') + '：pet=' + evo.requestedPet);
          } else {
            evo.errors.push('未找到指定的前置精灵实例 pet=' + evo.requestedPet);
          }
          return evo;
        }
      } else {
        if (!rows.length) { evo.errors.push('未找到可放入进化的前置精灵'); return evo; }
        rows.sort((a, b) => {
          const ab = a.bag === 'pack' ? 0 : 1;
          const bb = b.bag === 'pack' ? 0 : 1;
          if (ab !== bb) return ab - bb;
          if ((b.level || 0) !== (a.level || 0)) return (b.level || 0) - (a.level || 0);
          return (a.id || 0) - (b.id || 0);
        });
        pred = rows[0];
      }
      if (pred) {
        evo.pi = Number(pred.id);
        evo.predRace = Number(pred.raceId);
        evo.predName = String(pred.name || '');
        evo.predLevel = Number(pred.level || 0);
        evo.predBag = String(pred.bag || '');
      }
      const predBefore = pred ? allPets0.filter((p) => Number(p.raceId) === Number(pred.raceId)).length : 0;
      if (pred && pred.bag !== 'pack') {
        if (PK_PET !== 0) { evo.errors.push('PetDataType.PK_PET 未就绪'); return evo; }
        const mv = await qjfkPackSequenceWait(pd, () => pd.sendPet2Package(Number(pred.id), PK_PET));
        evo.move = { ok: !!mv.ok, error: mv.error || null };
        if (!mv.ok) {
          evo.errors.push('前置取回背包失败: ' + (mv.error || 'unknown'));
          return evo;
        }
        if (throttleMs > 0) await sleep(throttleMs);
      }
      let live1 = null;
      try {
        live1 = await qjfkOwnedRaceIds();
      } catch (e) {
        evo.errors.push('写前复核读取背包/仓库失败: ' + ((e && e.message) || String(e)));
        return evo;
      }
      const allPets1 = live1.pets || [];
      if (allPets1.some((p) => Number(p.raceId) === Number(ctx.raceId))) {
        evo.errors.push('写前复核发现目标精灵已拥有 raceId=' + ctx.raceId + '，拒绝发送 1022_1');
        return evo;
      }
      if (!useDirectNew) {
        const cur = allPets1.filter((p) => Number(p.id) === Number(pred.id))[0] || null;
        if (!cur) {
          evo.errors.push('写前复核未找到前置实例 pet=' + pred.id);
          return evo;
        }
        if (Number(cur.raceId) !== Number(pred.raceId)) {
          evo.errors.push('写前复核前置实例 pet=' + pred.id + ' raceId=' + cur.raceId + ' 与预期 ' + pred.raceId + ' 不一致');
          return evo;
        }
        if (cur.bag !== 'pack') {
          evo.errors.push('写前复核前置实例 pet=' + pred.id + ' 不在背包');
          return evo;
        }
      }
      const payload = useDirectNew
        ? { ci: freshCi(), pi: -1, ri: Number(ctx.raceId), evi: evi, ch: 0 }
        : { ci: freshCi(), pi: Number(pred.id), ri: Number(ctx.raceId), evi: evi, ch: 1 };
      evo.payload = payload;
      const resp = await xt('1022_1', payload);
      evo.response = resp;
      const writeStatus = classifyWriteResp(resp);
      const wroteOk = writeStatus.ok;
      evo.writeStatus = writeStatus;
      evo.ambiguousWrite = writeStatus.ambiguous;
      evo.ambiguousPendingWrite = writeStatus.ambiguous ? 1 : 0;
      if (wroteOk) {
        await sleep(Math.max(400, throttleMs));
      }
      try {
        owned2 = await qjfkOwnedRaceIds();
      } catch (re) {
        evo.errors.push('写后读取背包/仓库失败: ' + ((re && re.message) || String(re)));
      }
      let verifiedByReadback = false;
      if (owned2) {
        const targetRows = (owned2.pets || []).filter((p) => Number(p.raceId) === Number(ctx.raceId));
        const predRows = pred ? (owned2.pets || []).filter((p) => Number(p.raceId) === Number(pred.raceId)) : [];
        const piRow = pred ? ((owned2.pets || []).filter((p) => Number(p.id) === Number(pred.id))[0] || null) : null;
        const piBecameTarget = !!(piRow && Number(piRow.raceId) === Number(ctx.raceId));
        const readbackErrors = [];
        if (!targetRows.length) readbackErrors.push('回读背包与仓库均未找到目标精灵 raceId=' + ctx.raceId);
        if (!useDirectNew && !piBecameTarget && predRows.length >= predBefore) {
          readbackErrors.push('前置精灵数量未减少：before=' + predBefore + ' after=' + predRows.length);
        }
        if (!useDirectNew && piRow && ctx.prereq.indexOf(Number(piRow.raceId)) >= 0) {
          readbackErrors.push('前置实例未消耗 pet=' + pred.id);
        }
        if (!wroteOk && writeStatus.ambiguous && readbackErrors.length === 0) {
          verifiedByReadback = true;
        }
        if (wroteOk || verifiedByReadback) {
          evo.errors.push.apply(evo.errors, readbackErrors);
        }
        if (verifiedByReadback) {
          evo.verifiedByReadback = true;
          evo.ambiguousConfirmedWrite = 1;
          evo.ambiguousPendingWrite = 0;
          const msg = '写响应不确定（' + writeStatus.error
            + '），但写后背包/仓库回读已证明进化完成，已按回读确认成功';
          evo.warnings.push(msg);
          if (out.warnings && out.warnings.indexOf(msg) < 0) out.warnings.push(msg);
          out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;
          out.ambiguousPendingWrite = Math.max(0, Number(out.ambiguousPendingWrite || 0) - 1);
        } else if (!wroteOk) {
          evo.errors.push(writeStatus.ambiguous
            ? '1022_1 写入结果不确定（' + writeStatus.error + '）'
            : '1022_1 写入失败: ' + writeStatus.error);
          if (writeStatus.ambiguous) evo.errors.push.apply(evo.errors, readbackErrors);
        }
        evo.after = {
          targetOwned: targetRows.length > 0, targetCount: targetRows.length,
          prereqCount: predRows.length, packCount: owned2.packCount, vipCount: owned2.vipCount,
          ownedRaceCount: owned2.ids.size
        };
        evo._owned = owned2;
      } else if (!wroteOk) {
        evo.errors.push(writeStatus.ambiguous
          ? '1022_1 写入结果不确定（' + writeStatus.error + '）'
          : '1022_1 写入失败: ' + writeStatus.error);
      }
      evo.verified = (wroteOk || verifiedByReadback) && !!owned2 && evo.errors.length === 0;
      evo.ok = evo.verified;
    } catch (e) {
      evo.errors.push((e && e.message) || String(e));
    }
    return evo;
  }
  async function runQjfkSelect(st0) {
    const sel = cfg.qjfkSelect;
    const res = {
      index: sel.index, option: sel.option, choice: sel.choice, rewardType: sel.rewardType || '',
      petId: sel.pet || 0, raceId: sel.race || 0, poolIndex: sel.poolIndex ?? -1,
      poolKind: sel.poolKind || '', label: sel.label || '',
      ok: false, claimOk: false, claimVerified: false, verified: false, error: null,
      ambiguousWrite: 0, ambiguousConfirmedWrite: 0, ambiguousPendingWrite: 0,
      evolutionRequired: false, evolutionPending: false, nextAction: null
    };
    try {
      const reward = cfg.qjfkRewards[sel.index];
      const opt = reward && reward.options[sel.option];
      if (!reward || !opt) throw new Error('未知奖励档位或选项');
      const rewardType = opt.rewardType;
      if (rewardType !== 'Strengthen' && rewardType !== 'Material' && rewardType !== 'PetPool') {
        throw new Error('仅 Strengthen/Material/PetPool 自选奖励支持接口直接领取，当前为 ' + rewardType);
      }
      const initial = st0.rewards[sel.index];
      if (!initial) throw new Error('未读取到奖励档位 index=' + sel.index);
      if (initial.gained) throw new Error('奖励已领取 index=' + sel.index);
      if (!initial.opened) throw new Error('奖励尚未开启 index=' + sel.index);
      let payload = null;
      let strengthenCtx = null;
      let materialCtx = null;
      let petPoolCtx = null;
      if (rewardType === 'Strengthen') {
        const pd = A.ServiceContainer.getService('PetDataService');
        if (!pd) throw new Error('PetDataService 不可用');
        const pack = pd.getMyPets(0, true) || [];
        const pet = pack.filter((p) => Number((p && (p.id || p._nPetId)) || 0) === sel.pet)[0];
        if (!pet) throw new Error('背包中未找到目标精灵 pet=' + sel.pet);
        const rid = Number(pet.raceId || pet._nRaceId || 0);
        if (cfg.qjfkPutRaceIds.indexOf(rid) < 0) throw new Error('目标精灵 raceId 不在该奖励候选范围: ' + rid);
        if (sel.race && rid !== sel.race) throw new Error('目标精灵 raceId 与确认参数不一致');
        if (res.choice.indexOf(String(pet.name || pet._sName || '')) < 0) throw new Error('目标精灵名称与确认选项不一致');
        res.before = qjfkPetSnap(pet);
        if (sel.option === 0) {
          if (!(res.before.sbStage >= 0 && res.before.sbStage < res.before.sbMaxStage)) throw new Error('目标精灵源兽神觉已满阶');
        } else if (sel.option === 1) {
          if (res.before.isGiftMaxMatch) throw new Error('目标精灵天赋已完美匹配');
        } else {
          throw new Error('不支持的 Strengthen 选项');
        }
        strengthenCtx = { pd: pd };
        payload = { ci: freshCi(), ch: 2 * sel.option, bi: 100 + sel.index, pi: sel.pet, ai: 5920 };
      } else if (rewardType === 'Material') {
        if (sel.pet) throw new Error('Material 选项不使用 --qjfk-pet');
        const grant = sel.grant || {};
        if (!(Number(grant.type) > 0 && Number(grant.id) > 0 && Number(grant.count) > 0)) {
          throw new Error('Material 选项缺少有效 grant 配置');
        }
        const serverIndex = Number(opt.serverIndex);
        if (!Number.isFinite(serverIndex) || serverIndex < 0) {
          throw new Error('Material 选项缺少有效 serverIndex');
        }
        const beforeQty = qjfkMaterialQty(grant);
        materialCtx = { grant: grant, beforeQty: beforeQty };
        res.before = {
          type: Number(grant.type), id: Number(grant.id), name: grant.name || '',
          count: Number(grant.count), quantity: beforeQty
        };
        payload = { ci: freshCi(), ch: serverIndex, bi: 100 + sel.index, ai: 5920 };
      } else {
        if (sel.option !== 0) throw new Error('PetPool 仅支持选项 0');
        if (sel.pet) throw new Error('PetPool 选项不使用 --qjfk-pet');
        const poolIndex = Number(sel.poolIndex);
        const raceId = Number(sel.race);
        const kind = String(sel.poolKind || '');
        const label = String(sel.label || '');
        if (!Number.isInteger(poolIndex) || poolIndex < 0) throw new Error('PetPool 缺少有效 poolIndex');
        if (!(raceId > 0)) throw new Error('PetPool 缺少有效 raceId');
        if (kind !== 'PetOpen' && kind !== 'PetGain') throw new Error('PetPool 缺少有效 poolKind');
        if (!label || res.choice.indexOf(label) < 0) throw new Error('PetPool 选项名与确认候选不一致');
        const prereq = Array.isArray(sel.evolveRequiredRaces) && sel.evolveRequiredRaces.length
          ? sel.evolveRequiredRaces.map(Number).filter((x) => x > 0)
          : (Array.isArray(sel.prereq) ? sel.prereq.map(Number).filter((x) => x > 0) : []);
        if (kind === 'PetOpen' && !prereq.length) throw new Error('PetOpen 缺少官方进化前置配置');
        const evoType = Number(sel.evolveType || 0);
        const directCapable = kind === 'PetOpen' && (!!sel.directNew || evoType === 1 || evoType === 3);
        res.evolutionRequired = kind === 'PetOpen';
        res.evolutionPending = kind === 'PetOpen';
        const owned0 = await qjfkOwnedRaceIds();
        if (owned0.ids.has(raceId)) throw new Error('账号已拥有目标精灵 raceId=' + raceId);
        const missingPrereq = kind === 'PetOpen' ? prereq.filter((id) => !owned0.ids.has(id)) : [];
        const directNewPath = kind === 'PetOpen' && directCapable && missingPrereq.length === prereq.length;
        if (missingPrereq.length && !directNewPath) {
          throw new Error('账号未拥有进化前置 raceId=' + missingPrereq.join(','));
        }
        res.directNew = directNewPath;
        if (kind === 'PetOpen' && sel.evolve && Number(sel.evolvePet || 0) > 0) {
          const wantPet = Number(sel.evolvePet);
          const hitPet = (owned0.pets || []).filter((p) => Number(p.id) === wantPet)[0];
          if (!hitPet) throw new Error('指定的进化前置精灵实例不存在 pet=' + wantPet);
          if (prereq.indexOf(Number(hitPet.raceId)) < 0) {
            throw new Error('指定实例 raceId=' + hitPet.raceId + ' 不在官方进化前置范围 ['
              + prereq.join(',') + ']: pet=' + wantPet);
          }
        }
        res.before = {
          ownedRaceCount: owned0.ids.size, packCount: owned0.packCount, vipCount: owned0.vipCount,
          targetOwned: false,
          prereq: prereq.map((id) => ({ raceId: id, owned: owned0.ids.has(id) }))
        };
        petPoolCtx = {
          poolIndex: poolIndex, raceId: raceId, kind: kind, label: label, prereq: prereq,
          evoType: evoType, directNew: directNewPath
        };
        payload = { ci: freshCi(), ch: poolIndex, bi: 100 + sel.index, ai: 5920 };
      }
      res.payload = payload;
      const resp = await xt('1019_1', payload);
      res.response = resp;
      if (!respOk(resp)) throw new Error('领取接口失败: ' + respErr(resp));
      if (throttleMs > 0) await sleep(throttleMs);
      const st1 = await qjfkRead();
      const final = st1.rewards[sel.index];
      if (!(final && final.gained)) throw new Error('重读状态未变为已领取 index=' + sel.index);
      res.claimOk = true;
      res.claimVerified = true;
      if (rewardType === 'Strengthen') {
        const pd = strengthenCtx.pd;
        const pack2 = pd.getMyPets(0, true) || [];
        const pet2 = pack2.filter((p) => Number((p && (p.id || p._nPetId)) || 0) === sel.pet)[0];
        if (!pet2) throw new Error('领取后未找到目标精灵 pet=' + sel.pet);
        res.after = qjfkPetSnap(pet2);
        if (sel.option === 0) {
          if (!(res.after.sbStage === res.before.sbStage + 1)) throw new Error('领取后源兽神觉阶数未 +1');
        } else if (!res.after.isGiftMaxMatch) {
          throw new Error('领取后天赋仍未完美匹配');
        }
      } else if (rewardType === 'Material') {
        const grant = materialCtx.grant;
        const afterQty = qjfkMaterialQty(grant);
        res.after = {
          type: Number(grant.type), id: Number(grant.id), name: grant.name || '',
          count: Number(grant.count), quantity: afterQty, gained: true
        };
        const delta = afterQty - materialCtx.beforeQty;
        res.inventoryDelta = delta;
        if (delta < Number(grant.count)) {
          throw new Error('领取后' + (grant.name || '材料') + '库存未按预期增加：' + materialCtx.beforeQty + ' → ' + afterQty + '（期望至少 +' + grant.count + '）');
        }
      } else {
        const owned1 = await qjfkOwnedRaceIds();
        res.after = {
          ownedRaceCount: owned1.ids.size, packCount: owned1.packCount, vipCount: owned1.vipCount,
          targetOwned: owned1.ids.has(petPoolCtx.raceId),
          prereq: petPoolCtx.prereq.map((id) => ({ raceId: id, owned: owned1.ids.has(id) }))
        };
        if (petPoolCtx.kind === 'PetGain' && !res.after.targetOwned) {
          throw new Error('领取后未在背包/仓库确认目标精灵入库 raceId=' + petPoolCtx.raceId);
        }
        if (petPoolCtx.kind === 'PetOpen') {
          const missingAfter = petPoolCtx.prereq.filter((id) => !owned1.ids.has(id));
          if (!petPoolCtx.directNew && missingAfter.length) {
            throw new Error('领取后进化前置精灵消失 raceId=' + missingAfter.join(','));
          }
          res.evolutionPending = true;
          res.nextAction = qjfkEvolveNextAction(sel, petPoolCtx, { directNew: petPoolCtx.directNew });
          if (sel.evolve) {
            try {
              const evoRaw = await qjfkEvolvePetOpen(sel, petPoolCtx, owned1);
              const ownedFinal = evoRaw._owned;
              delete evoRaw._owned;
              res.evolution = evoRaw;
              res.verifiedByReadback = !!evoRaw.verifiedByReadback;
              res.ambiguousWrite = evoRaw.ambiguousWrite ? 1 : 0;
              res.ambiguousConfirmedWrite = Number(evoRaw.ambiguousConfirmedWrite || 0);
              res.ambiguousPendingWrite = Number(evoRaw.ambiguousPendingWrite || 0);
              res.warnings = (evoRaw.warnings || []).slice();
              if (ownedFinal) {
                res.after = {
                  ownedRaceCount: ownedFinal.ids.size, packCount: ownedFinal.packCount, vipCount: ownedFinal.vipCount,
                  targetOwned: ownedFinal.ids.has(petPoolCtx.raceId),
                  prereq: petPoolCtx.prereq.map((id) => ({ raceId: id, owned: ownedFinal.ids.has(id) }))
                };
              }
              if (!evoRaw.ok) {
                res.evolutionPending = true;
                res.verified = false;
                res.ok = false;
                const movedNote = (evoRaw.move && evoRaw.move.ok)
                  ? '（前置 pet=' + evoRaw.pi + ' 已取回背包）' : '';
                const errText = (evoRaw.errors || []).join('；');
                res.error = '活动已领取，但 PetOpen 进化失败: ' + errText + movedNote;
                res.nextAction = qjfkEvolveNextAction(sel, petPoolCtx, {
                  petId: Number(evoRaw.pi || sel.evolvePet || 0),
                  directNew: !!petPoolCtx.directNew,
                  retrievedToPack: !!(evoRaw.move && evoRaw.move.ok),
                  ambiguousWrite: !!evoRaw.ambiguousWrite,
                  reason: 'PetOpen ' + (petPoolCtx.directNew ? '直接新获得' : '进化') + '失败：' + errText
                });
                return res;
              }
              res.evolutionPending = false;
              res.nextAction = null;
            } catch (e) {
              const msg = (e && e.message) || String(e);
              res.evolution = {
                ok: false, verified: false, ambiguousWrite: false, verifiedByReadback: false,
                ambiguousConfirmedWrite: 0, ambiguousPendingWrite: 0,
                ri: petPoolCtx.raceId, evi: Number(sel.evolveEvi || 0),
                requestedPet: Number(sel.evolvePet || 0), pi: 0, move: null, payload: null,
                response: null, error: msg, errors: [msg], warnings: []
              };
              res.evolutionPending = true;
              res.verified = false;
              res.ok = false;
              res.error = '活动已领取，但 PetOpen 进化失败: ' + msg;
              res.nextAction = qjfkEvolveNextAction(sel, petPoolCtx, {
                petId: Number(sel.evolvePet || 0),
                directNew: !!petPoolCtx.directNew,
                ambiguousWrite: false,
                reason: 'PetOpen ' + (petPoolCtx.directNew ? '直接新获得' : '进化') + '失败：' + msg
              });
              return res;
            }
          }
        } else {
          res.evolutionPending = false;
          res.nextAction = null;
        }
      }
      res.verified = true;
      res.ok = true;
    } catch (e) {
      res.error = (e && e.message) || String(e);
    }
    return res;
  }
  async function runQjfk() {
    const act = { activity: 'qjfk', ok: false, initial: null, claimable: [], needsSelect: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await qjfkRead(true);
      if (st0.unavailable) {
        markActivityUnavailable(act);
        out.activities.qjfk = act;
        return;
      }
      act.initial = {
        coins: st0.coins, dailyGames: st0.dailyGames,
        openedIndices: st0.rewards.filter((r) => r.opened).map((r) => r.index),
        gainedIndices: st0.rewards.filter((r) => r.gained).map((r) => r.index),
        claimableCount: st0.rewards.filter((r) => r.claimable).length,
        rewards: st0.rewards.map((r) => ({ index: r.index, name: r.name, time: r.time, cost: r.cost, opened: r.opened, gained: r.gained, claimable: r.claimable, options: r.options.map((o) => ({ index: o.index, desc: o.desc, rewardType: o.rewardType })) }))
      };
      act.claimable = st0.rewards.filter((r) => r.claimable).map((r) => r.index);
      act.needsSelect = st0.rewards.filter((r) => r.claimable).map((r) => ({ index: r.index, name: r.name, options: r.options.map((o) => o.desc) }));
      act.petPool = cfg.qjfkPetPool || [];
      const done = new Set();
      if (APPLY) {
        for (const r of st0.rewards) {
          if (!r.claimable || r.options.length !== 1 || r.options[0].rewardType === 'Strengthen' || r.options[0].rewardType === 'PetPool') continue;
          const o = r.options[0];
          const payload = { ci: freshCi(), ch: o.serverIndex, bi: 100 + r.index, ai: 5920 };
          const resp = await xt('1019_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ index: r.index, option: 0, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) { act.failed = { index: r.index, error: respErr(resp), resp: resp }; break; }
          done.add(r.index);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        if (cfg.qjfkSelect && !act.failed) {
          const selRes = await runQjfkSelect(st0);
          act.select = selRes;
          if (selRes.claimOk) done.add(selRes.index);
          if (!selRes.ok) act.failed = { index: selRes.index, error: 'select: ' + selRes.error, select: selRes };
        }
        const st1 = await qjfkRead();
        const leftRewards = st1.rewards.filter((r) => r.claimable);
        act.final = {
          coins: st1.coins, dailyGames: st1.dailyGames,
          openedIndices: st1.rewards.filter((r) => r.opened).map((r) => r.index),
          gainedIndices: st1.rewards.filter((r) => r.gained).map((r) => r.index),
          claimableCount: leftRewards.length,
          claimableIndices: leftRewards.map((r) => r.index),
          needsSelect: leftRewards.map((r) => ({ index: r.index, name: r.name, options: r.options.map((o) => o.desc) }))
        };
        if (!act.failed) {
          const left = st1.rewards.filter((r) => r.claimable && done.has(r.index)).map((r) => r.index);
          if (left.length) act.failed = { index: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
        }
        act.claimed = Array.from(done).filter((i) => st1.rewards[i].gained);
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('qjfk: ' + JSON.stringify(act.failed));
    out.activities.qjfk = act;
  }

  // ---------- 年费福利中心 TAB1 / TAB3 / TAB4（只读预览） ----------
  async function runYpDraw() {
    const act = { activity: 'yp-draw', ok: false, readOnly: true, initial: null, claimable: [], needsSelect: [], claimed: [], failed: null, final: null };
    try {
      const raw = await xt('1019_0', { ai: cfg.ypDrawActId });
      if (activityUnavailable(raw)) {
        markActivityUnavailable(act);
        out.activities['yp-draw'] = act;
        return;
      }
      if (!respOk(raw)) throw new Error('抽年费 getInfo 失败: ' + respErr(raw));
      const e0 = (raw.e && raw.e[0]) || {};
      const al2 = e0.al2 || {};
      const d1 = raw.d1 || {};
      const d4 = raw.d4 || {};
      const pending = Number(d4.dj4 || 0) > 0;
      const totalDraws = Number(raw.t || 0);
      // 对齐官方 YP27T1Model._setBig：b2/b3/b4 为是否已抽中标记，保底剩余按 guarantee - 累计抽数。
      const bigRewards = [
        { index: 2, desc: '源兽碎片(保底)', guarantee: 30, drawn: Number((raw.d2 || {}).b2 || 0) > 0 },
        { index: 3, desc: '突破石(保底)', guarantee: 60, drawn: Number((raw.d3 || {}).b3 || 0) > 0 },
        { index: 4, desc: '指定A/S精灵源兽升1阶(保底)', guarantee: 100, drawn: Number((raw.d4 || {}).b4 || 0) > 0 },
      ].map((x) => Object.assign(x, { drawsUntilGuarantee: Math.max(0, x.guarantee - totalDraws) }));
      act.initial = {
        tokens: Number(raw.c || 0),
        totalDraws: totalDraws,
        weeklyCount: Number(al2.wk || 0),
        weeklyMaxGain: cfg.ypDrawWeekMaxGain,
        koiObtained: Number(d1.b1 || 0) > 0,
        koiWeeklyUsed: Number(d1.w1 || 0),
        koiWeeklyRemaining: Math.max(0, cfg.ypDrawKoiWeekLimit - Number(d1.w1 || 0)),
        pendingClaim: pending,
        bigRewards: bigRewards,
      };
      if (pending) {
        act.claimable = [cfg.ypDrawReceiveBi];
        act.needsSelect.push({
          index: cfg.ypDrawReceiveBi,
          name: '指定A/S精灵源兽升1阶',
          reason: 'pendingClaim',
          bi: cfg.ypDrawReceiveBi,
          strengthenParams: cfg.ypDrawStrengthenParams,
        });
      }
      act.ok = true;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('yp-draw: ' + JSON.stringify(act.failed));
    out.activities['yp-draw'] = act;
  }

  async function runYpForge() {
    const act = { activity: 'yp-forge', ok: false, readOnly: true, initial: null, claimable: [], needsSelect: [], claimed: [], failed: null, final: null };
    try {
      const raw = await xt('1019_0', { ai: cfg.ypForgeActId });
      if (activityUnavailable(raw)) {
        markActivityUnavailable(act);
        out.activities['yp-forge'] = act;
        return;
      }
      if (!respOk(raw)) throw new Error('禁忌的试炼熔炉 getInfo 失败: ' + respErr(raw));
      const high = {};
      for (let i = 1; i <= cfg.ypForgeHighStages; i++) high['p2_' + i] = Number(raw['p2_' + i] || 0);
      const seals = [];
      for (let i = 0; i < cfg.ypForgeTotalSeal; i++) seals.push(String(raw['seal' + i] || ''));
      const perfectPower = [];
      for (let i = 1; i <= cfg.ypForgeTotalSeal; i++) perfectPower.push(Number(raw['zdl2_' + i] || 0));
      const claimed = [];
      for (let i = 1; i <= cfg.ypForgeRewards.length; i++) {
        const st = raw['b' + i];
        if (st && Number(st.oo || 0) > 0) claimed.push(i);
"""
