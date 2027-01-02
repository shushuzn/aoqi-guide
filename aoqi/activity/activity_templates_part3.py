# -*- coding: utf-8 -*-
"""活动领取 JS 模板片段 3（由 activity_templates.py 拼接）。"""
from __future__ import annotations

TEMPLATE_PART = r"""      }
      const lowPassed = Math.max(0, Math.min(cfg.ypForgeLowStages, Number(raw.p1 || 0)));
      const highPassed = Object.keys(high).filter((k) => high[k] >= 1).length;
      act.initial = {
        lowPassed: lowPassed,
        lowTotal: cfg.ypForgeLowStages,
        allLowPassed: lowPassed >= cfg.ypForgeLowStages,
        highPassed: highPassed,
        highTotal: cfg.ypForgeHighStages,
        allHighPassed: highPassed >= cfg.ypForgeHighStages,
        highProgressRaw: high,
        seals: seals,
        perfectPowerRaw: perfectPower,
        totalPerfectPowerRaw: Number(raw.mzdl2 || 0),
        myRank: Number(raw.rk || 0),
      };
      act.claimed = claimed;
      act.claimPreviewSupported = false;
      act.note = '试炼熔炉奖励领取需先通关对应关卡并处理 Strengthen 选择，当前只读展示进度与已领标记';
      act.ok = true;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('yp-forge: ' + JSON.stringify(act.failed));
    out.activities['yp-forge'] = act;
  }

  async function runYpPreorder() {
    const act = { activity: 'yp-preorder', ok: false, readOnly: true, initial: null, claimable: [], needsSelect: [], claimed: [], failed: null, final: null };
    try {
      const raw = await xt('1019_0', { ai: cfg.ypPreorderActId });
      if (activityUnavailable(raw)) {
        markActivityUnavailable(act);
        out.activities['yp-preorder'] = act;
        return;
      }
      if (!respOk(raw)) throw new Error('年费预约 getInfo 失败: ' + respErr(raw));
      const tickets = {};
      for (const round of cfg.ypPreorderRounds) {
        for (const id of round.bonusIds) {
          const st = raw['b' + id];
          if (st && st['ticket' + id] !== undefined) tickets[id] = Number(st['ticket' + id] || 0);
        }
      }
      const round = cfg.ypPreorderRounds.slice().reverse().find((r) => r.bonusIds.some((id) => tickets[id] !== undefined)) || cfg.ypPreorderRounds[0];
      const options = round.bonusIds.map((bi, idx) => ({
        index: idx, bi: bi, name: cfg.ypPreorderNames[idx],
        ticket: tickets[bi] !== undefined ? tickets[bi] : null,
      }));
      const hadVote = !!raw.oo;
      const b0 = raw.b0 || {};
      act.initial = {
        hadOrder: !!b0.oo,
        totalOrders: Number(b0.num || 0),
        hadVote: hadVote,
        voteRound: round.round,
        voteStartDate: round.startDate,
        voteResultDate: round.resultDate,
        voteOptions: options,
        orderStartDate: cfg.ypPreorderStartDate,
        orderDeadline: cfg.ypPreorderDeadline,
        orderPrice: cfg.ypPreorderPrice,
      };
      if (!hadVote) {
        act.needsSelect.push({ index: 0, name: '年费预约投票（4选1）', options: options });
      }
      act.note = '年费预约只读展示预约/投票状态；投票与预约消耗需用户点名确认，不自动写入';
      act.ok = true;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('yp-preorder: ' + JSON.stringify(act.failed));
    out.activities['yp-preorder'] = act;
  }

  // ---------- 2027年费预热四期宝库（YPPV2026_Client，1019_0/1019_1 ai=5919） ----------
  const ypNum = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const ypSafe = (fn) => { try { return fn(); } catch (e) { return null; } };
  function ypPreviewCoinBalances() {
    const out = [];
    for (let i = 0; i < cfg.ypPreviewCoinIds.length; i++) {
      const v = ypSafe(() => A.ActUtil.getMyMaterilaById(4, cfg.ypPreviewCoinIds[i]));
      out.push(ypNum(v));
    }
    return out;
  }
  async function ypPreviewReadReward() {
    const raw = await xt('1019_0', { ai: cfg.ypPreviewActId });
    if (!respOk(raw)) throw new Error('年费预热宝库 getInfo 失败: ' + respErr(raw));
    return raw;
  }
  function ypPreviewPackPets() {
    const pd = ypSafe(() => A.ServiceContainer.getService('PetDataService'));
    if (!pd || typeof pd.getMyPets !== 'function') return {pets: [], error: 'PetDataService 不可用'};
    const pack = ypSafe(() => pd.getMyPets(0, true));
    if (!Array.isArray(pack)) return {pets: [], error: '背包精灵读取失败'};
    for (let i = 0; i < pack.length; i++) {
      const p = pack[i];
      if (!p || typeof p !== 'object' || Array.isArray(p)) {
        return {pets: [], error: 'pack[' + i + '] 精灵记录不是对象'};
      }
      const id = ypNum(ypSafe(() => p.id || p._nPetId));
      const raceId = ypNum(ypSafe(() => p.raceId || p._nRaceId));
      const name = String(ypSafe(() => p.name || p._sName) || '');
      const level = ypNum(ypSafe(() => p.level || p._nLevel));
      if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(raceId) || raceId <= 0 || !name.trim() || !Number.isFinite(level) || level < 0) {
        return {pets: [], error: 'pack[' + i + '] 精灵记录非法：id=' + id + ' raceId=' + raceId + ' name=' + name + ' level=' + level};
      }
    }
    return {pets: pack, error: ''};
  }
  function ypPreviewEligiblePets(g, pack) {
    const out = [];
    if (!Array.isArray(pack)) throw new Error('ypPreview 背包精灵不是数组');
    for (let idx = 0; idx < pack.length; idx++) {
      const snap = ypPreviewPetSnap(pack[idx]);
      if (!snap.raceId || !snap.name) throw new Error('ypPreview pack[' + idx + '] 精灵记录非法');
      if (Array.isArray(g.candidates) && g.candidates.length && g.candidates.indexOf(snap.raceId) < 0) continue;
      if (g.kind === 'Strengthen' && g.comboType === '43') {
        const missing = (snap.badgeSlots || []).filter((s) => s.jobId > 0 && s.maxLevel > 0 && s.jobLevel < s.maxLevel);
        if (!missing.length) continue;
        out.push({
          petId: snap.id, raceId: snap.raceId, name: snap.name, level: snap.level,
          missingBadgeSlots: missing.length, badgeSlotIndices: missing.map((s) => s.index),
        });
      } else if (g.kind === 'Strengthen' && g.comboType === '34') {
        if (!snap.redStarPlan) continue;
        out.push({
          petId: snap.id, raceId: snap.raceId, name: snap.name, level: snap.level,
          redStarPlan: {
            slot: snap.redStarPlan.slot, defineId: snap.redStarPlan.defineId,
            starName: snap.redStarPlan.name, gain: snap.redStarPlan.gain,
            replacedSlot: !!snap.redStarPlan.replacedSlot,
          },
        });
      } else {
        out.push({petId: snap.id, raceId: snap.raceId, name: snap.name, level: snap.level});
      }
    }
    out.sort((a, b) => (b.level - a.level) || (a.petId - b.petId));
    return out;
  }
  function ypPreviewState(raw) {
    const tc = Array.isArray(raw.tc) ? raw.tc.map(ypNum) : [];
    const dc = Array.isArray(raw.dc) ? raw.dc.map(ypNum) : [];
    const coins = ypPreviewCoinBalances();
    const packInfo = ypPreviewPackPets();
    const weeks = cfg.ypPreviewWeeks.map((w) => {
      const i = ypNum(w.index);
      const total = ypNum(tc[i]);
      const today = ypNum(dc[i]);
      return {
        index: i, name: w.name, openDate: w.openDate, dayMax: w.dayMax, totalMax: w.totalMax,
        coinTypeId: cfg.ypPreviewCoinIds[i], coinName: cfg.ypPreviewCoinNames[i],
        coinBalance: coins[i] || 0, totalCollected: total, todayCollected: today,
        remainingTotal: Math.max(0, ypNum(w.totalMax) - total),
        remainingToday: Math.max(0, ypNum(w.dayMax) - today),
      };
    });
    const goods = cfg.ypPreviewGoods.map((g) => {
      const st = raw['b' + g.serverIndex] || {};
      const totalTake = ypNum(st['b' + g.serverIndex]);
      const remaining = g.limit > 0 ? Math.max(0, g.limit - totalTake) : null;
      const balance = coins[g.tokenType] || 0;
      const affordableTimes = remaining === null ? Math.floor(balance / g.cost) : Math.min(remaining, Math.floor(balance / g.cost));
      const eligiblePets = g.kind === 'Strengthen' ? ypPreviewEligiblePets(g, packInfo.pets) : [];
      return {
        index: g.index, serverIndex: g.serverIndex, tab: g.tab,
        weekName: (cfg.ypPreviewWeeks[g.tab] || {}).name || '',
        name: g.name, kind: g.kind, comboType: g.comboType || '',
        candidateCount: Array.isArray(g.candidates) ? g.candidates.length : 0,
        cost: g.cost, limit: g.limit, totalTake: totalTake, remainingTimes: remaining,
        tokenType: g.tokenType, tokenName: cfg.ypPreviewCoinNames[g.tokenType] || '',
        tokenBalance: balance, affordable: remaining > 0 && balance >= g.cost,
        affordableTimes: Math.max(0, affordableTimes),
        requiresPet: g.kind === 'Strengthen',
        eligiblePets: eligiblePets,
        eligiblePetCount: eligiblePets.length,
        eligibilityReadError: g.kind === 'Strengthen' ? packInfo.error : '',
        grant: g.grantType ? { type: g.grantType, id: g.grantId, count: g.grantCount } : null,
        simpleParams: g.simpleParams || '', openDate: g.openDate || '',
        forbidden: !!g.forbiddenReason,
        forbiddenReason: g.forbiddenReason || '',
      };
    });
    const exchangeableGoods = goods.filter((g) => g.affordable && g.remainingTimes > 0 && !g.forbiddenReason);
    return { coins: coins, weeks: weeks, goods: goods, exchangeableGoods: exchangeableGoods, tc: tc, dc: dc };
  }
  const YP_RED_POWER = {6:[140,210,280,350,420,490,570,650],5:[100,150,200,250,300,350,425,500],4:[60,90,120,150,180,210,240,260],3:[40,60,80,100,120,140,160,180],2:[20,30,40,50,60,70,80,90],1:[0]};
  const ypRedBp = (q, l) => {
    const t = YP_RED_POWER[ypNum(q)];
    if (!t) return 0;
    const i = Math.max(0, Math.min(t.length, ypNum(l) || 1) - 1);
    return t[i];
  };
  const ypRecRedCache = {};
  function ypRecRedOf(raceId) {
    if (Object.prototype.hasOwnProperty.call(ypRecRedCache, raceId)) return ypRecRedCache[raceId];
    const SC = A.ServiceContainer;
    let defs = [];
    try {
      const ideal = SC.getService('IdealPetService');
      if (ideal && typeof ideal.hasConfig === 'function' && ideal.hasConfig(raceId)) {
        const terms = (A.IdealPetEraTemplate && A.IdealPetEraTemplate._allValues) || [];
        const term = terms.find((t) => ypNum(t.dataIndex) === 7) || terms.find((t) => String(t.name || '').indexOf('推荐红星') >= 0);
        if (term) {
          const hp = ideal.getHypotheticalPet(raceId, [term]);
          const rawDefs = hp && hp.stargod && hp.stargod.getFullDefines ? hp.stargod.getFullDefines() : [];
          defs = Array.from(new Set((rawDefs || []).map(Number).filter(Boolean)));
        }
      }
    } catch (e) {}
    ypRecRedCache[raceId] = defs;
    return defs;
  }
  function ypPickRedStar(p) {
    const SC = A.ServiceContainer;
    const raceId = ypNum(ypSafe(() => p.raceId || p._nRaceId));
    const sgs = SC.getService('StarGodItemService');
    const sgSvc = SC.getService('StarGodService');
    const sg = ypSafe(() => p.starGod);
    const slots = sg && sg.slots ? Array.from(sg.slots) : [];
    const entries = slots.map((s, idx) => {
      const state = ypNum(ypSafe(() => s.state));
      const defineId = ypNum(ypSafe(() => s._defineId));
      let quality = 0;
      if (state) {
        quality = ypNum(ypSafe(() => s.quality));
        if (!quality && defineId) quality = ypNum(ypSafe(() => sgs.getStarGodItemById(defineId)._quality));
      }
      const changeable = !!ypSafe(() => s._changeable) || ypNum(ypSafe(() => s._defineIdSource)) === 79 || ypNum(ypSafe(() => s._defineIdSource)) === 80;
      let prop = null;
      if (state && defineId) {
        const pr = ypSafe(() => sgSvc.getPropertyByDefineId(defineId));
        if (pr !== null && pr !== undefined && Number.isFinite(Number(pr))) prop = Number(pr);
      }
      return {index: idx, state: state, defineId: defineId, quality: quality, level: state ? ypNum(ypSafe(() => s._level)) : 0, changeable: changeable, prop: prop};
    });
    const unique = new Set((ypSafe(() => Array.from(p.starGodUniquePack || []).map(Number)) || []).filter(Boolean));
    for (const cid of ypRecRedOf(raceId)) {
      if (unique.has(cid)) continue;
      const item = ypSafe(() => sgs.getStarGodItemById(cid));
      if (!item || ypNum(ypSafe(() => item._quality)) !== 6 || ypSafe(() => item._limited)) continue;
      if (ypNum(ypSafe(() => sgSvc.checkCanEquipStargodOnPet(cid, raceId))) !== 1) continue;
      const prop = ypSafe(() => sgSvc.getPropertyByDefineId(cid));
      const pv = (prop === null || prop === undefined || !Number.isFinite(Number(prop))) ? null : Number(prop);
      const matching = pv === null ? [] : entries.filter((s) => s.state && s.defineId && s.prop === pv);
      if (matching.length > 1) continue;
      const onlyIndex = matching.length === 1 ? matching[0].index : -1;
      const targets = [];
      for (const s of entries) {
        if (s.changeable) continue;
        if (onlyIndex >= 0 && s.index !== onlyIndex) continue;
        if (s.state === 0) {
          targets.push({index: s.index, gain: ypRedBp(6, 1), state: 0});
        } else if (s.quality > 0 && s.quality < 6) {
          const lv = s.level || 1;
          const gain = ypRedBp(6, lv) - ypRedBp(s.quality, lv);
          if (gain > 0) targets.push({index: s.index, gain: gain, state: 1});
        }
      }
      targets.sort((a, b) => (b.gain - a.gain) || (b.state - a.state) || (a.index - b.index));
      if (!targets.length) continue;
      return {slot: targets[0].index, defineId: cid, name: String(ypSafe(() => item._name) || ''), gain: targets[0].gain, replacedSlot: targets[0].state === 1};
    }
    return null;
  }
  function ypPreviewPetSnap(p) {
    const SC = A.ServiceContainer;
    const pb = ypSafe(() => p.petBadge) || ypSafe(() => p.petBuild && p.petBuild.pro_badge && p.petBuild.pro_badge.badge);
    const slots = pb && pb.slots ? Array.from(pb.slots) : [];
    const badgeSvc = ypSafe(() => SC.getService('PetBadgeService'));
    const badgeSlots = slots.map((s, idx) => {
      const jobId = ypNum(ypSafe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0));
      const jobLevel = ypNum(ypSafe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0));
      let maxLevel = 0;
      if (jobId > 0 && badgeSvc && typeof badgeSvc.getMaxLevel === 'function') {
        maxLevel = ypNum(ypSafe(() => badgeSvc.getMaxLevel(jobId)));
      }
      return {
        index: idx, jobId: jobId, jobLevel: jobLevel, maxLevel: maxLevel,
        exclusiveId: ypNum(ypSafe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!ypSafe(() => s && s.isActivateExclusive),
      };
    });
    const sg = ypSafe(() => p.starGod) || ypSafe(() => p.petBuild && p.petBuild.pro_stargod && p.petBuild.pro_stargod.stargod);
    const starSlots = sg && sg.slots ? Array.from(sg.slots) : [];
    const redStarSlots = starSlots.filter((s) => s && ypNum(ypSafe(() => s._nQuality || s.quality)) === 6).length;
    return {
      id: ypNum(ypSafe(() => p.id || p._nPetId)),
      raceId: ypNum(ypSafe(() => p.raceId || p._nRaceId)),
      name: String(ypSafe(() => p.name || p._sName) || ''),
      level: ypNum(ypSafe(() => p.level || p._nLevel)),
      badgeSlots: badgeSlots,
      badgeSlotCount: slots.length,
      redStarSlots: redStarSlots,
      redStarPlan: ypPickRedStar(p),
    };
  }
  async function runYpPreview() {
    const act = {
      activity: 'yp-preview', ok: false, readOnly: true, initial: null, weeks: [], goods: [],
      exchangeableGoods: [], claimable: [], needsSelect: [], claimed: [], failed: null, final: null,
      note: '四期宝库只读展示四币余额、16项限购及强化项候选目标精灵（eligiblePets）；强化项兑换必须用 --yp-preview-target index:petId[:raceId] 明确到精灵名称/raceId/实例，经用户确认计划后走 --apply 与 kind:select 门禁，不自动兑换',
    };
    try {
      const raw0 = await ypPreviewReadReward();
      const st0 = ypPreviewState(raw0);
      act.initial = {
        coins: st0.coins, tc: st0.tc, dc: st0.dc, weeks: st0.weeks, goods: st0.goods,
        exchangeableGoodCount: st0.exchangeableGoods.length,
        exchangeableIndices: st0.exchangeableGoods.map((g) => g.index),
      };
      act.weeks = st0.weeks;
      act.goods = st0.goods;
      act.exchangeableGoods = st0.exchangeableGoods;
      const rows = Array.isArray(cfg.ypPreviewPlan) ? cfg.ypPreviewPlan : [];
      if (APPLY && rows.length) {
        act.readOnly = false;
        const errors = [];
        const execs = [];
        const packInfo0 = ypPreviewPackPets();
        if (packInfo0.error) errors.push('写前读取背包失败：' + packInfo0.error);
        const pack0 = packInfo0.pets;
        const snapCache = {};
        const snapPet = (petId) => {
          if (!snapCache[petId]) {
            const p = pack0.filter((x) => ypNum(ypSafe(() => x.id || x._nPetId)) === Number(petId))[0];
            if (p) snapCache[petId] = ypPreviewPetSnap(p);
          }
          return snapCache[petId] || null;
        };
        const badgeCursor = {}, badgeSlotsByPet = {};
        const limitSeen = {}, spent = [0, 0, 0, 0];
        for (const row of rows) {
          const g = cfg.ypPreviewGoods.filter((x) => Number(x.index) === Number(row.index))[0];
          const qty = Math.max(1, ypNum(row.qty));
          if (!g) { errors.push('未知商品 index=' + row.index); continue; }
          if (g.forbiddenReason) {
            errors.push('商品 index=' + g.index + ' 禁止兑换：' + g.forbiddenReason);
            continue;
          }
          let prepared = null;
          if (g.kind === 'Strengthen') {
            if (qty !== 1) { errors.push('强化项 index=' + g.index + ' 每次只能兑换 1 件'); continue; }
            const snap = snapPet(row.petId);
            if (!snap) { errors.push('背包中未找到目标精灵实例 id=' + row.petId); continue; }
            if (!Number(row.petRaceId) || !String(row.petName || '').trim()) {
              errors.push('强化商品 index=' + g.index + ' 必须明确目标精灵的 raceId 与名称（不能只写实例编号）');
            } else if (snap.raceId !== Number(row.petRaceId) || snap.name !== String(row.petName).trim()) {
              errors.push('目标精灵身份与计划不一致：计划 ' + row.petRaceId + ' ' + row.petName + '，背包实际 ' + snap.raceId + ' ' + snap.name);
            }
            if (Array.isArray(g.candidates) && g.candidates.indexOf(snap.raceId) < 0) {
              errors.push('目标精灵 raceId=' + snap.raceId + ' 不在商品 index=' + g.index + ' 候选范围');
            } else if (g.comboType === '43') {
              if (!badgeSlotsByPet[snap.id]) {
                badgeSlotsByPet[snap.id] = snap.badgeSlots.filter((s) => s.jobId > 0 && s.maxLevel > 0 && s.jobLevel < s.maxLevel);
                badgeCursor[snap.id] = 0;
              }
              const slots = badgeSlotsByPet[snap.id];
              const cur = badgeCursor[snap.id] || 0;
              if (!slots[cur]) {
                errors.push('目标精灵实例 ' + snap.id + ' 没有足够的未满级元魂槽（已选 ' + cur + ' 个）');
              } else {
                prepared = { petId: snap.id, raceId: snap.raceId, petName: snap.name, slot: slots[cur].index, slotBefore: slots[cur], beforeRedStarSlots: snap.redStarSlots };
                badgeCursor[snap.id] = cur + 1;
              }
            } else if (g.comboType === '34') {
              if (!snap.redStarPlan) {
                errors.push('目标精灵实例 ' + snap.id + ' 未找到可装备的官方推荐红星或可用非万变星神槽');
              } else {
                prepared = { petId: snap.id, raceId: snap.raceId, petName: snap.name, slot: snap.redStarPlan.slot, defineId: snap.redStarPlan.defineId, starName: snap.redStarPlan.name, beforeRedStarSlots: snap.redStarSlots };
              }
            } else {
              errors.push('不支持的强化组合 ' + (g.comboType || ''));
            }
          }
          const prevLimit = limitSeen[g.serverIndex] || 0;
          const g0 = st0.goods.filter((x) => x.serverIndex === g.serverIndex)[0];
          const baseTake = g0 ? g0.totalTake : 0;
          if (g.limit > 0 && baseTake + prevLimit + qty > g.limit) {
            errors.push('商品 index=' + g.index + ' 超过限购：已兑换 ' + baseTake + '，计划 ' + (prevLimit + qty) + '，上限 ' + g.limit);
          }
          limitSeen[g.serverIndex] = prevLimit + qty;
          const cost = g.cost * qty;
          spent[g.tokenType] = (spent[g.tokenType] || 0) + cost;
          if (spent[g.tokenType] > (st0.coins[g.tokenType] || 0)) {
            errors.push((cfg.ypPreviewCoinNames[g.tokenType] || ('代币' + g.tokenType)) + '余额不足：当前 ' + (st0.coins[g.tokenType] || 0) + '，计划花费 ' + spent[g.tokenType]);
          }
          execs.push({
            seq: ypNum(row.seq), index: g.index, serverIndex: g.serverIndex, name: g.name, kind: g.kind,
            comboType: g.comboType || '', qty: qty, cost: g.cost, costTotal: cost, tokenType: g.tokenType,
            tokenName: cfg.ypPreviewCoinNames[g.tokenType] || '', guardChoice: row.guardChoice || '', prepared: prepared,
          });
        }
        if (errors.length) {
          act.failed = { stage: 'preflight', error: errors[0], errors: errors };
        } else {
          act.plan = execs.map((e) => ({
            seq: e.seq, index: e.index, name: e.name, qty: e.qty, cost: e.cost, costTotal: e.costTotal,
            tokenType: e.tokenType, tokenName: e.tokenName, kind: e.kind, comboType: e.comboType,
            guardChoice: e.guardChoice, petId: e.prepared ? e.prepared.petId : 0,
            petRaceId: e.prepared ? e.prepared.raceId : 0, petName: e.prepared ? e.prepared.petName : '',
            slot: e.prepared ? e.prepared.slot : null, defineId: e.prepared && e.prepared.defineId ? e.prepared.defineId : 0,
            starName: e.prepared && e.prepared.starName ? e.prepared.starName : '',
          }));
          const writes = [];
          let failedWrite = null;
          for (const e of execs) {
            const payload = { ci: freshCi(), bi: e.serverIndex, ai: cfg.ypPreviewActId };
            if (e.kind === 'Strengthen') {
              payload.ch = 0;
              payload.pi = e.prepared.petId;
              if (e.comboType === '43') { payload.x = e.prepared.slot; payload.y = 0; }
              else if (e.comboType === '34') { payload.si = e.prepared.slot; payload.di = e.prepared.defineId; }
            } else {
              payload.n = e.qty;
            }
            const resp = await xt('1019_1', payload);
            writes.push({
              seq: e.seq, index: e.index, serverIndex: e.serverIndex, name: e.name, qty: e.qty,
              ok: respOk(resp), resp: resp, payload: payload,
              petId: e.prepared ? e.prepared.petId : 0,
              petRaceId: e.prepared ? e.prepared.raceId : 0,
              petName: e.prepared ? e.prepared.petName : '',
              slot: e.prepared ? e.prepared.slot : null,
              defineId: e.prepared && e.prepared.defineId ? e.prepared.defineId : 0,
              starName: e.prepared && e.prepared.starName ? e.prepared.starName : '',
            });
            if (!respOk(resp)) {
              failedWrite = { seq: e.seq, index: e.index, name: e.name, error: respErr(resp), resp: resp };
              break;
            }
            if (throttleMs > 0) await sleep(throttleMs);
          }
          act.writes = writes;
          if (failedWrite) act.failed = { stage: 'write', error: failedWrite.error, row: failedWrite };
          const raw1 = await ypPreviewReadReward();
          const st1 = ypPreviewState(raw1);
          act.final = {
            coins: st1.coins, tc: st1.tc, dc: st1.dc, weeks: st1.weeks,
            exchangeableGoodCount: st1.exchangeableGoods.length,
            exchangeableIndices: st1.exchangeableGoods.map((g) => g.index),
          };
          act.weeks = st1.weeks;
          act.goods = st1.goods;
          act.exchangeableGoods = st1.exchangeableGoods;
          const verifyErrors = [];
          const okSeqs = {};
          const expTake = {}, expSpend = [0, 0, 0, 0];
          for (const w of writes) {
            if (!w.ok) continue;
            okSeqs[w.seq] = true;
            expTake[w.serverIndex] = (expTake[w.serverIndex] || 0) + w.qty;
          }
          for (const e of execs) {
            if (okSeqs[e.seq]) expSpend[e.tokenType] += e.costTotal;
          }
          for (const serverIndex of Object.keys(expTake)) {
            const g0 = st0.goods.filter((g) => g.serverIndex === Number(serverIndex))[0];
            const g1 = st1.goods.filter((g) => g.serverIndex === Number(serverIndex))[0];
            const delta = (g1 ? g1.totalTake : 0) - (g0 ? g0.totalTake : 0);
            if (delta !== expTake[serverIndex]) {
              verifyErrors.push('商品 ' + (g1 ? g1.name : serverIndex) + ' 累计兑换数未按预期增加：' + (g0 ? g0.totalTake : 0) + ' -> ' + (g1 ? g1.totalTake : 0) + '，期望 +' + expTake[serverIndex]);
            }
          }
          for (let t = 0; t < cfg.ypPreviewCoinIds.length; t++) {
            if (!expSpend[t]) continue;
            const b0 = st0.coins[t] || 0, b1 = st1.coins[t] || 0;
            if (b0 - b1 < expSpend[t]) {
              verifyErrors.push((cfg.ypPreviewCoinNames[t] || ('代币' + t)) + '余额未按预期扣减：' + b0 + ' -> ' + b1 + '，应扣 ' + expSpend[t]);
            }
          }
          const packInfo1 = ypPreviewPackPets();
          if (packInfo1.error) verifyErrors.push('写后读取背包失败：' + packInfo1.error);
          const pack1 = packInfo1.pets;
          const snapAfter = {};
          const getAfter = (pid) => {
            if (!(pid in snapAfter)) {
              const p = pack1.filter((x) => ypNum(ypSafe(() => x.id || x._nPetId)) === Number(pid))[0];
              snapAfter[pid] = p ? ypPreviewPetSnap(p) : null;
            }
            return snapAfter[pid];
          };
          for (const e of execs) {
            if (!okSeqs[e.seq] || e.kind !== 'Strengthen') continue;
            const after = getAfter(e.prepared.petId);
            if (!after) { verifyErrors.push('回读背包未找到目标精灵实例 id=' + e.prepared.petId); continue; }
            if (e.comboType === '43') {
              const slot = (after.badgeSlots || []).filter((s) => s.index === e.prepared.slot)[0];
              if (!slot || !(slot.jobLevel > e.prepared.slotBefore.jobLevel && slot.jobLevel >= e.prepared.slotBefore.maxLevel)) {
                verifyErrors.push('元魂满级未回读生效：实例 ' + e.prepared.petId + ' 槽位 ' + e.prepared.slot + ' 等级 ' + (slot ? slot.jobLevel + '/' + slot.maxLevel : '缺失'));
              }
            } else if (e.comboType === '34') {
              if (!(after.redStarSlots > e.prepared.beforeRedStarSlots)) {
                verifyErrors.push('红星兑换未回读生效：实例 ' + e.prepared.petId + ' 红色星神数 ' + e.prepared.beforeRedStarSlots + ' -> ' + after.redStarSlots);
              }
            }
          }
          act.verify = { ok: verifyErrors.length === 0, errors: verifyErrors };
          if (verifyErrors.length) {
            act.failed = act.failed || { stage: 'verify', error: verifyErrors[0] };
          }
          act.verified = verifyErrors.length === 0 && !act.failed;
          act.claimed = writes.filter((w) => w.ok).map((w) => w.seq);
        }
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { stage: 'exception', error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('yp-preview: ' + JSON.stringify(act.failed));
    out.activities['yp-preview'] = act;
  }


  // ---------- 小诺生日会福利中心 TAB7 小诺生日通行证（anniversarypass@20261127） ----------
  function xnbPassPetStage(p) {
    try {
      const pe = p && (p.petSacredEquipment || p._petSacredEquipment);
      const slot = pe && (typeof pe.getSlot === 'function' ? pe.getSlot() : (pe.slot || pe._slot));
      if (!slot) return { has: false, stageLevel: 0, maxStageLevel: 0, starLevel: 0 };
      const stage = Number(slot.stageLevel != null ? slot.stageLevel : (slot._stageLevel || 0));
      const maxStage = Number(slot.maxStageLevel != null ? slot.maxStageLevel : (slot._maxStageLevel || 0));
      const star = Number(slot.starLevel != null ? slot.starLevel : (slot._starLevel || 0));
      return { has: true, stageLevel: stage, maxStageLevel: maxStage, starLevel: star };
    } catch (e) {
      return { has: false, stageLevel: 0, maxStageLevel: 0, starLevel: 0 };
    }
  }
  async function xnbPassRead(allowUnavailable) {
    const raw = await xt('1019_0', { ai: cfg.xnbPassActId });
    if (allowUnavailable && activityUnavailable(raw)) return { unavailable: true, raw: raw };
    if (!respOk(raw)) throw new Error('小诺生日通行证 getInfo 失败: ' + respErr(raw));
    const c = Number(raw.c || 0);
    const spp = Number(raw.spp || 0);
    const paidAvailable = spp > 0;
    const ext = raw['ext' + cfg.xnbPassSubActId] || {};
    const taskRaw = Array.isArray(ext.e) ? ext.e : [];
    const tasks = (cfg.xnbPassTasks || []).map((t) => {
      const st = taskRaw[t.index] || {};
      const al2 = st.al2 || {};
      return { index: t.index, id: t.id, name: t.name, desc: t.desc, active: t.active,
               daily: Number(al2.rd || 0), weekly: Number(al2.wk || 0), total: Number(al2.lt || 0) };
    });
    const progress = Math.max(0, Math.min(c, cfg.xnbPassMaxProgress));
    const claimable = [];
    const needsSelect = [];
    const paidFixedClaimable = [];
    const rewards = [];
    for (let i = 0; i < cfg.xnbPassFree.length; i++) {
      const f = cfg.xnbPassFree[i];
      const p = cfg.xnbPassPaid[i];
      const fb = raw['b' + f.serverIndex] || {};
      const pb = raw['b' + p.serverIndex] || {};
      const reach = c >= Number(f.need || 0);
      const freeClaimed = !!fb['oo' + f.serverIndex];
      const paidClaimed = !!pb['oo' + p.serverIndex];
      const free = {
        serverIndex: f.serverIndex, kind: f.kind, label: f.label, need: f.need,
        reached: reach, claimed: freeClaimed,
        claimable: reach && !freeClaimed && f.kind === 'Material',
        needsSelect: reach && !freeClaimed && f.kind !== 'Material',
      };
      if (f.kind === 'Strengthen') {
        free.compensation = f.compensation;
        free.options = [
          { option: 0, kind: 'Strengthen', combo: f.combo, label: f.label, petRequired: true },
          { option: 1, kind: 'Material', label: f.compensation.label, grant: f.compensation, compensation: true },
        ];
      } else if (f.grant) free.grant = f.grant;
      const paid = {
        serverIndex: p.serverIndex, kind: p.kind, label: p.kind === 'Material' ? p.label : '任选奖励',
        need: p.need, reached: reach, claimed: paidClaimed,
        needsSelect: reach && !paidClaimed && paidAvailable && p.kind !== 'Material',
        claimable: reach && !paidClaimed && paidAvailable && !!cfg.xnbPassIncludePaid && p.kind === 'Material',
        needsPaidFlag: reach && !paidClaimed && paidAvailable && !cfg.xnbPassIncludePaid && p.kind === 'Material',
        lockedNoPass: reach && !paidClaimed && !paidAvailable,
      };
      if (p.kind === 'Material') paid.grant = p.grant;
      else paid.options = p.options || [];
      const reward = { level: f.level, need: f.need, reached: reach, free: free, paid: paid };
      rewards.push(reward);
      if (free.claimable) claimable.push({ level: reward.level, tier: 'free', serverIndex: free.serverIndex, label: free.label, kind: free.kind, grant: free.grant });
      if (free.needsSelect) needsSelect.push({ level: reward.level, tier: 'free', serverIndex: free.serverIndex, label: free.label, kind: free.kind, options: free.options });
      if (paid.claimable) claimable.push({ level: reward.level, tier: 'paid', serverIndex: paid.serverIndex, label: paid.label, kind: paid.kind, grant: paid.grant });
      if (paid.needsSelect) needsSelect.push({ level: reward.level, tier: 'paid', serverIndex: paid.serverIndex, label: paid.label, kind: paid.kind, options: paid.options });
      if (paid.needsPaidFlag) paidFixedClaimable.push({ level: reward.level, tier: 'paid', serverIndex: paid.serverIndex, label: paid.label, kind: paid.kind, grant: paid.grant });
    }
    return { raw: raw, progress: progress, rawProgress: c, spp: spp, paidAvailable: paidAvailable,
             tasks: tasks, rewards: rewards, claimable: claimable, needsSelect: needsSelect,
             paidFixedClaimable: paidFixedClaimable };
  }
  async function runXnbPass() {
    const act = { activity: 'xnb-pass', ok: false, initial: null, claimable: [], needsSelect: [],
                  paidFixedClaimable: [], claimed: [], writes: [], select: null, failed: null, final: null };
    try {
      const st0 = await xnbPassRead(true);
      if (st0.unavailable) {
        markActivityUnavailable(act);
        out.activities['xnb-pass'] = act;
        return;
      }
      act.initial = {
        progress: st0.progress, rawProgress: st0.rawProgress, spp: st0.spp, paidAvailable: st0.paidAvailable,
        tasks: st0.tasks, rewards: st0.rewards, claimable: st0.claimable,
        needsSelect: st0.needsSelect, paidFixedClaimable: st0.paidFixedClaimable,
      };
      act.claimable = st0.claimable;
      act.needsSelect = st0.needsSelect;
      act.paidFixedClaimable = st0.paidFixedClaimable;
      if (APPLY) {
        for (const item of st0.claimable) {
          const payload = { ai: cfg.xnbPassActId, bi: item.serverIndex, ci: freshCi() };
          const resp = await xt('1019_1', payload);
          act.writes.push({ level: item.level, tier: item.tier, serverIndex: item.serverIndex, label: item.label,
                            payload: payload, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { stage: 'claim', level: item.level, tier: item.tier, error: respErr(resp), resp: resp };
            break;
          }
          if (throttleMs > 0) await sleep(throttleMs);
        }
        let st1 = await xnbPassRead();
        if (!act.failed && cfg.xnbPassSelect) {
          const sel = cfg.xnbPassSelect;
          const selRes = { level: sel.level, tier: sel.tier, option: sel.option, choice: sel.choice,
                           petId: Number(sel.petId || 0), ok: false, verified: false, error: null,
                           payload: null, before: null, after: null };
          try {
            const reward = (st1.rewards || []).filter((r) => r.level === sel.level)[0];
            if (!reward) throw new Error('未找到通行证档位 ' + sel.level);
            const tier = sel.tier === 'paid' ? reward.paid : reward.free;
            if (tier.claimed) throw new Error('该档位奖励已领取');
            if (!reward.reached) throw new Error('通行证进度不足：' + st1.progress + '/' + reward.need);
            if (sel.tier === 'paid' && !st1.paidAvailable) throw new Error('未购买同心臻礼（付费通行证），拒绝领取付费档');
            if (tier.kind === 'Material') throw new Error('固定奖励不走自选领取');
            let payload;
            if (sel.tier === 'free' && tier.kind === 'Strengthen') {
              if (sel.option === 1) {
                payload = { ai: cfg.xnbPassActId, bi: tier.serverIndex, ch: 1, ci: freshCi() };
              } else if (sel.option === 0) {
                if (!sel.petId) throw new Error('选择指定精灵源兽神觉提升1阶必须提供 petId');
                const pd = A.ServiceContainer.getService('PetDataService');
                if (!pd || typeof pd.getMyPets !== 'function') throw new Error('PetDataService 不可用');
                const pack = pd.getMyPets(0, true) || [];
                const pet = pack.filter((p) => Number(p.id || p._nPetId) === Number(sel.petId))[0];
                if (!pet) throw new Error('背包中未找到目标精灵实例 ' + sel.petId);
                const rid = Number(pet.raceId || pet._nRaceId || 0);
                if (sel.raceId && rid !== Number(sel.raceId)) throw new Error('目标精灵 raceId 不一致');
                if (sel.candidates && sel.candidates.length && sel.candidates.indexOf(rid) < 0) {
                  throw new Error('目标精灵 raceId=' + rid + ' 不在官方候选范围');
                }
                const snap = xnbPassPetStage(pet);
                selRes.before = snap;
                if (snap.has && snap.maxStageLevel > 0 && snap.stageLevel >= snap.maxStageLevel) {
                  throw new Error('目标精灵源兽神觉已满阶，不能选择提升1阶');
                }
                payload = { ai: cfg.xnbPassActId, bi: tier.serverIndex, ch: 0, pi: Number(sel.petId), ci: freshCi() };
              } else {
                throw new Error('不支持的免费强化选项 option=' + sel.option);
              }
            } else {
              const opts = tier.options || [];
              const opt = opts.filter((o) => o.option === sel.option)[0];
              if (!opt) throw new Error('档位 ' + sel.level + ' 不支持选项 option=' + sel.option);
              if (opt.kind === 'Strengthen') throw new Error('强化选项需按指定流程处理');
              payload = { ai: cfg.xnbPassActId, bi: tier.serverIndex, ch: sel.option, ci: freshCi() };
            }
            selRes.payload = payload;
            const resp = await xt('1019_1', payload);
            act.writes.push({ select: true, level: sel.level, tier: sel.tier, serverIndex: tier.serverIndex,
                              label: sel.choice, option: sel.option, payload: payload, ok: respOk(resp), resp: resp });
            if (!respOk(resp)) throw new Error('领取接口失败: ' + respErr(resp));
            if (throttleMs > 0) await sleep(throttleMs);
            const st2 = await xnbPassRead();
            const reward2 = (st2.rewards || []).filter((r) => r.level === sel.level)[0];
            const tier2 = sel.tier === 'paid' ? (reward2 ? reward2.paid : null) : (reward2 ? reward2.free : null);
            if (!tier2 || !tier2.claimed) throw new Error('重读状态未变为已领取');
            if (sel.tier === 'free' && sel.option === 0) {
              const pd2 = A.ServiceContainer.getService('PetDataService');
              const pack2 = pd2 && typeof pd2.getMyPets === 'function' ? (pd2.getMyPets(0, true) || []) : [];
              const pet2 = pack2.filter((p) => Number(p.id || p._nPetId) === Number(sel.petId))[0];
              selRes.after = pet2 ? xnbPassPetStage(pet2) : null;
              if (selRes.before && selRes.before.has && selRes.after && selRes.after.has) {
                if (!(selRes.after.stageLevel > selRes.before.stageLevel)) {
                  throw new Error('源兽神觉阶数未回读提升：' + selRes.before.stageLevel + ' -> ' + selRes.after.stageLevel);
                }
              }
            }
            selRes.verified = true;
            selRes.ok = true;
            st1 = st2;
          } catch (e) {
            selRes.error = (e && e.message) || String(e);
          }
          act.select = selRes;
          if (!selRes.ok) {
            act.failed = { stage: 'select', level: sel.level, tier: sel.tier, error: 'select: ' + selRes.error, select: selRes };
          }
        }
        act.final = {
          progress: st1.progress, rawProgress: st1.rawProgress, spp: st1.spp, paidAvailable: st1.paidAvailable,
          tasks: st1.tasks, claimable: st1.claimable, needsSelect: st1.needsSelect,
          paidFixedClaimable: st1.paidFixedClaimable,
        };
        if (!act.failed) {
          const verifyErrors = [];
          for (const w of act.writes) {
            if (!w.ok) continue;
            const rw = (st1.rewards || []).filter((r) => r.level === w.level)[0];
            const tr = rw ? (w.tier === 'paid' ? rw.paid : rw.free) : null;
            if (!tr || !tr.claimed) verifyErrors.push((w.tier === 'paid' ? '付费' : '免费') + '档 Lv.' + w.level + ' 未在重读状态中变为已领');
          }
          if (verifyErrors.length) act.failed = { stage: 'verify', error: verifyErrors[0], verifyErrors: verifyErrors };
        }
        act.claimed = act.writes.filter((w) => w.ok).map((w) => ({
          level: w.level, tier: w.tier, serverIndex: w.serverIndex, label: w.label, option: w.option || null,
        }));
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { stage: 'exception', error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('xnb-pass: ' + JSON.stringify(act.failed));
    out.activities['xnb-pass'] = act;
  }


  // ---------- 奥奇之星（排位之星等） ----------
  async function aqsrRead() {
    const raw = await xt(cfg.starRankGetInfoCmd, null);
    if (!respOk(raw)) throw new Error('奥奇之星 getInfo 失败: ' + respErr(raw));
    const entries = [];
    for (const key of Object.keys(raw || {})) {
      const m = /^act(\d+)$/.exec(key);
      if (!m) continue;
      const id = Number(m[1]);
      const info = raw[key] || {};
      const rc = (cfg.starRankConfig || {})[String(id)];
      if (!rc) {
        out.warnings.push('奥奇之星配置缺少活动 id=' + id);
        continue;
      }
      const score = Number(info.sp || 0);
      const marks = Array.isArray(info.pm) ? info.pm : [];
      const claimable = [];
      for (let i = 0; i < rc.progress.length; i++) {
        const p = rc.progress[i];
        if (score >= Number(p[1]) && marks[i] !== 1 && marks[i] !== true) {
          claimable.push({ progressId: p[0], needScore: p[1], reward: p[2] });
        }
      }
      entries.push({
        id: id, name: rc.name, rankName: rc.rankName, scoreName: rc.scoreName, countName: rc.countName,
        score: score, progress: score, progressMarks: marks,
        claimable: claimable, claimableCount: claimable.length,
        treasureTimes: Math.max(0, Math.floor(Number(info.tt || 0))),
        group: Number(info.g || 0), boxStep: rc.boxStep, boxLimit: rc.boxLimit,
        taskScore: Number(info.s || 0),
      });
    }
    entries.sort((a, b) => a.id - b.id);
    const flatClaims = [];
    const treasure = [];
    for (const e of entries) {
      for (const c of e.claimable) {
        flatClaims.push({ activityId: e.id, starName: e.name, rankName: e.rankName,
                          progressId: c.progressId, needScore: c.needScore, reward: c.reward });
      }
      if (e.treasureTimes > 0) {
        treasure.push({ activityId: e.id, starName: e.name, rankName: e.rankName, treasureTimes: e.treasureTimes });
      }
    }
    return {
      entries: entries, claimable: flatClaims, claimableCount: flatClaims.length,
      treasure: treasure, treasureActivityCount: treasure.length,
      treasureTimesTotal: treasure.reduce((a, x) => a + x.treasureTimes, 0),
    };
  }
  async function runStarRank() {
    const act = { activity: 'star-rank', ok: false, initial: null, claimable: [], treasure: [],
                  claims: [], treasures: [], claimed: [], treasureClaimed: [], failed: null, final: null };
    try {
      const st0 = await aqsrRead();
      act.initial = st0;
      act.claimable = st0.claimable;
      act.treasure = st0.treasure;
      if (APPLY) {
        for (const e of st0.entries) {
          if (!e.claimable.length) continue;
          const resp = await xt(cfg.starRankGetPrizeCmd, { ai: e.id, ci: freshCi() });
          const ok = respOk(resp);
          act.claims.push({ activityId: e.id, starName: e.name, ok: ok, resp: resp,
                            items: e.claimable.map((c) => ({ progressId: c.progressId, needScore: c.needScore, reward: c.reward })) });
          if (!ok) {
            act.failed = { stage: 'claim', activityId: e.id, starName: e.name, error: respErr(resp), resp: resp };
            break;
          }
          if (throttleMs > 0) await sleep(throttleMs);
        }
        if (!act.failed) {
          for (const e of st0.entries) {
            if (!(e.treasureTimes > 0)) continue;
            const resp = await xt(cfg.starRankGetTreasureCmd, { ai: e.id, ci: freshCi() });
            const ok = respOk(resp);
            act.treasures.push({ activityId: e.id, starName: e.name, ok: ok, times: e.treasureTimes, resp: resp });
            if (!ok) {
              act.failed = { stage: 'treasure', activityId: e.id, starName: e.name, error: respErr(resp), resp: resp };
              break;
            }
            if (throttleMs > 0) await sleep(throttleMs);
          }
        }
        const st1 = await aqsrRead();
        act.final = {
          entries: st1.entries, claimableCount: st1.claimableCount,
          treasure: st1.treasure, treasureActivityCount: st1.treasureActivityCount,
          treasureTimesTotal: st1.treasureTimesTotal,
        };
        if (!act.failed) {
          const verifyErrors = [];
          for (const c of act.claims) {
            if (!c.ok) continue;
            const row = st1.entries.filter((e) => e.id === c.activityId)[0];
            if (row && row.claimableCount > 0) {
              verifyErrors.push(c.starName + ' 重读仍有 ' + row.claimableCount + ' 项进度奖励可领');
            }
          }
          for (const t of act.treasures) {
            if (!t.ok) continue;
            const row = st1.entries.filter((e) => e.id === t.activityId)[0];
            if (row && row.treasureTimes > 0) {
              verifyErrors.push(t.starName + ' 重读宝箱次数仍为 ' + row.treasureTimes);
            }
          }
          if (verifyErrors.length) act.failed = { stage: 'verify', error: verifyErrors[0], verifyErrors: verifyErrors };
        }
        act.claimed = [];
        for (const c of act.claims) {
          if (!c.ok) continue;
          for (const it of c.items) act.claimed.push({ activityId: c.activityId, starName: c.starName,
            progressId: it.progressId, needScore: it.needScore, reward: it.reward });
        }
        act.treasureClaimed = act.treasures.filter((t) => t.ok).map((t) => ({
          activityId: t.activityId, starName: t.starName, times: t.times,
        }));
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { stage: 'exception', error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('star-rank: ' + JSON.stringify(act.failed));
    out.activities['star-rank'] = act;
  }


  try {
    if (cfg.activities.indexOf('fiveday') >= 0) await runFiveday();
    if (cfg.activities.indexOf('bilibili') >= 0) await runBilibili();
    if (cfg.activities.indexOf('reback-login') >= 0) await runRebackLogin();
    if (cfg.activities.indexOf('reback-collect') >= 0) await runRebackCollect();
    if (cfg.activities.indexOf('reback-memory') >= 0) await runRebackMemory();
    if (cfg.activities.indexOf('reback-task') >= 0) await runRebackTask();
    if (cfg.activities.indexOf('reback-skin') >= 0) await runRebackSkin();
    if (cfg.activities.indexOf('qjfk') >= 0) await runQjfk();
    if (cfg.activities.indexOf('yp-draw') >= 0) await runYpDraw();
    if (cfg.activities.indexOf('yp-forge') >= 0) await runYpForge();
    if (cfg.activities.indexOf('yp-preorder') >= 0) await runYpPreorder();
    if (cfg.activities.indexOf('yp-preview') >= 0) await runYpPreview();
    if (cfg.activities.indexOf('xnb-pass') >= 0) await runXnbPass();
    if (cfg.activities.indexOf('star-rank') >= 0) await runStarRank();
    out.finishedAt = nowIso();
    out.ok = out.errors.length === 0;
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
"""
