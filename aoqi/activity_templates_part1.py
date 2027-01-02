# -*- coding: utf-8 -*-
"""活动领取 JS 模板片段 1（由 activity_templates.py 拼接）。"""
from __future__ import annotations

TEMPLATE_PART = r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  const APPLY = !!cfg.apply;
  const throttleMs = Math.max(0, Number(cfg.throttleMs) || 0);
  const waitMs = Math.max(1000, Number(cfg.waitMs) || 8000);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const out = { applied: APPLY, writeOk: 0, writeAttempted: 0, ambiguousWrite: 0,
                ambiguousConfirmedWrite: 0, ambiguousPendingWrite: 0,
                warnings: [], activities: {}, errors: [] };
  const WRITE_CMDS = new Set([
    '1008_20211105_fdt_1', '1019_1', '1039_0_1', '1039_2_1', '1039_5_1', '1039_1_1',
    '1039_1_2', '1039_1_3', '1039_3_1', '1022_1',
    '1008_20260327_aqs_1', '1008_20260327_aqs_2'
  ]);

  function nowIso() { return new Date().toISOString(); }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
__WRITE_RESP_CLASSIFIER__
  function respOk(r) {
    return classifyWriteResp(r).ok;
  }
  function respErr(r) {
    return classifyWriteResp(r).error || 'unknown';
  }
  function activityUnavailable(raw) {
    return !!raw && !raw.__timeout && !raw.__error &&
      (raw.$ === undefined || isNonFatalDollar(raw.$)) &&
      raw.r !== undefined && raw.r !== null && Number(raw.r) === -26;
  }
  function markActivityUnavailable(act) {
    act.available = false;
    act.unavailable = { code: -26, reason: '活动已结束或尚未开放' };
    act.initial = null;
    act.claimable = [];
    act.needsSelect = [];
    act.claimed = [];
    act.failed = null;
    act.ok = true;
  }
  function noteWriteAttempt(cmd) {
    if (WRITE_CMDS.has(cmd)) out.writeAttempted = Number(out.writeAttempted || 0) + 1;
  }
  function noteWriteResp(cmd, resp) {
    if (!WRITE_CMDS.has(cmd)) return;
    const status = classifyWriteResp(resp);
    if (status.ok) {
      out.writeOk = Number(out.writeOk || 0) + 1;
      return;
    }
    if (!status.definiteFail) {
      out.ambiguousWrite = Number(out.ambiguousWrite || 0) + 1;
      out.ambiguousPendingWrite = Number(out.ambiguousPendingWrite || 0) + 1;
    }
  }
  // 直接监听 socket 回包，避免错误响应不触发回调导致一直等待。
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      const wantAi = (payload && payload.ai != null) ? String(payload.ai) : '';
      let done = false;
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const on = (e) => {
        if (done) return;
        const resp = (e && e.params) ? e.params : (e || {});
        if (wantAi && resp.ai != null && String(resp.ai) !== wantAi) return;
        done = true;
        cleanup();
        noteWriteResp(cmd, resp);
        resolve(resp);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        const resp = { __timeout: true };
        noteWriteResp(cmd, resp);
        resolve(resp);
      }, waitMs);
      try {
        sock.addEventListener(cmd, on);
        noteWriteAttempt(cmd);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        const resp = { __error: (e && e.message) || String(e) };
        noteWriteResp(cmd, resp);
        resolve(resp);
      }
    });
  }

  // ---------- 五日目标 ----------
  async function fdgRead() {
    const raw = await xt('1008_20211105_fdt_0', null);
    if (!respOk(raw)) throw new Error('五日目标 getInfo 失败: ' + respErr(raw));
    const rules = cfg.fdgTasks;
    const claimable = [];
    for (const rule of rules) {
      const st = raw['p' + rule.id] || {};
      const cp = Number(st.cp || 0);
      if (!rule.disabled && !st.hg && cp >= rule.need) claimable.push(rule.id);
    }
    return { raw: raw, claimable: claimable };
  }
  async function runFiveday() {
    const act = { activity: 'fiveday', ok: false, initial: null, claimable: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await fdgRead();
      act.initial = { claimableCount: st0.claimable.length, claimableIds: st0.claimable };
      act.claimable = st0.claimable;
      const done = new Set();
      if (APPLY) {
        for (const pid of st0.claimable) {
          const taskRule = (rules || []).find((r) => Number(r.id) === Number(pid));
          if (!taskRule || !taskRule.desc || !taskRule.prizes) {
            act.failed = { id: pid, error: '任务描述或奖励信息未解析，拒绝领取' };
            break;
          }
          const payload = { id: pid, ci: freshCi(), ch: 0 };
          const resp = await xt('1008_20211105_fdt_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ id: pid, desc: taskRule.desc, prizes: taskRule.prizes, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { id: pid, error: respErr(resp), resp: resp };
            break;
          }
          done.add(pid);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        if (!act.failed) {
          const st1 = await fdgRead();
          const left = st1.claimable.filter((id) => done.has(id));
          act.final = { claimableCount: st1.claimable.length, claimableIds: st1.claimable };
          if (left.length) {
            act.failed = { id: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
          }
          act.claimed = Array.from(done).filter((id) => !st1.claimable.includes(id));
        } else {
          const st1 = await fdgRead();
          act.final = { claimableCount: st1.claimable.length, claimableIds: st1.claimable };
          act.claimed = Array.from(done).filter((id) => !st1.claimable.includes(id));
        }
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('fiveday: ' + JSON.stringify(act.failed));
    out.activities.fiveday = act;
  }

  // ---------- 关注 Bilibili（ClientSA 5157） ----------
  async function biliRead() {
    const raw = await xt('1019_0', { ai: 5157 });
    if (!respOk(raw)) throw new Error('Bilibili getInfo 失败: ' + respErr(raw));
    const fans = Number(raw.bilibil || 0);
    const claimable = [];
    for (const p of cfg.biliPrizes) {
      const st = raw['b' + p.bi] || {};
      if (fans >= p.need && !st.oo) claimable.push(p.bi);
    }
    return { raw: raw, fans: fans, claimable: claimable };
  }
  async function runBilibili() {
    const act = { activity: 'bilibili', ok: false, initial: null, claimable: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await biliRead();
      act.initial = { fans: st0.fans, claimableCount: st0.claimable.length, claimableIndices: st0.claimable };
      act.claimable = st0.claimable;
      const done = new Set();
      if (APPLY) {
        for (const bi of st0.claimable) {
          const payload = { bi: bi, ci: freshCi(), ai: 5157 };
          const resp = await xt('1019_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ bi: bi, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { bi: bi, error: respErr(resp), resp: resp };
            break;
          }
          done.add(bi);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await biliRead();
        act.final = { fans: st1.fans, claimableCount: st1.claimable.length, claimableIndices: st1.claimable };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { bi: left[0], error: '未在重读状态中变为已领' };
        }
        act.claimed = Array.from(done).filter((i) => !st1.claimable.includes(i));
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('bilibili: ' + JSON.stringify(act.failed));
    out.activities.bilibili = act;
  }

  // ---------- 回归豪礼 TAB2 回归签到 ----------
  function selectPetSnap(p, svc, item) {
    return {
      level: Number(p.level || p._nLevel || 0),
      power: Number(p.battlePower || p._nBattlePower || 0),
      gift: Number(p.gift || p._nGift || 0),
      isGiftMaxMatch: !!p.isGiftMaxMatch,
      reachCombo: !!svc.checkPetIsReachCombo(p, item)
    };
  }
  async function runRebackSelect(st0) {
    const sel = cfg.select;
    const res = { index: sel.index, day: sel.day, combo: sel.combo, choice: sel.choice, ok: false, verified: false, error: null };
    try {
      if (st0.go.indexOf(sel.index) >= 0) throw new Error('回归签到自选奖励已领取 index=' + sel.index);
      if (st0.ld < sel.day) throw new Error('回归签到天数不足 ld=' + st0.ld + ' < ' + sel.day);
      const pd = A.ServiceContainer.getService('PetDataService');
      const svc = A.ServiceContainer.getService('StrengthenComboService');
      if (!pd || !svc) throw new Error('PetDataService / StrengthenComboService 不可用');
      if (!A.StrengthenComboItem || typeof A.StrengthenComboItem.createByString !== 'function') {
        throw new Error('AQLib.StrengthenComboItem.createByString 不可用');
      }
      const item = A.StrengthenComboItem.createByString(sel.combo);
      const pack = pd.getMyPets(0, true) || [];
      const matches = pack.filter((p) => {
        const nm = String((p && (p.name || p._sName)) || '');
        const rid = Number((p && (p.raceId || p._nRaceId)) || 0);
        if (nm !== sel.choice) return false;
        if (sel.race && rid !== sel.race) return false;
        return sel.candidates.indexOf(rid) >= 0;
      });
      if (matches.length !== 1) throw new Error('背包中匹配「' + sel.choice + '」的候选精灵数量为 ' + matches.length);
      const pet = matches[0];
      const pi = Number(pet.id || pet._nPetId || 0);
      const rid = Number(pet.raceId || pet._nRaceId || 0);
      if (!pi || !rid) throw new Error('精灵实例缺少 id 或 raceId');
      res.petId = pi;
      res.raceId = rid;
      res.before = selectPetSnap(pet, svc, item);
      if (res.before.reachCombo) throw new Error('精灵已达到该养成组合，不应重复领取: pet=' + pi);
      const payload = { id: sel.index, ch: 0, pi: pi, ci: freshCi(), bi: sel.index };
      res.payload = payload;
      const resp = await xt('1039_0_1', payload);
      res.response = resp;
      if (!respOk(resp)) throw new Error('领取接口失败: ' + respErr(resp));
      if (throttleMs > 0) await sleep(throttleMs);
      const st1 = await rLoginRead();
      res.afterClaimedIndices = st1.go;
      if (st1.go.indexOf(sel.index) < 0) throw new Error('重读状态未出现已领取 index=' + sel.index);
      const pack2 = pd.getMyPets(0, true) || [];
      const pet2 = pack2.filter((p) => Number((p && (p.id || p._nPetId)) || 0) === pi)[0];
      if (!pet2) throw new Error('领取后未找到精灵 pet=' + pi);
      res.after = selectPetSnap(pet2, svc, item);
      if (!res.after.reachCombo) throw new Error('领取后 checkPetIsReachCombo 仍为 false');
      res.verified = true;
      res.ok = true;
    } catch (e) {
      res.error = (e && e.message) || String(e);
    }
    return res;
  }
  async function runRebackChoice(st0) {
    const sel = cfg.select;
    const res = { index: sel.index, day: sel.day, choice: sel.choice, option: sel.option, kind: sel.kind,
                  raceId: sel.race, ok: false, verified: false, error: null };
    try {
      if (st0.go.indexOf(sel.index) >= 0) throw new Error('回归签到自选奖励已领取 index=' + sel.index);
      if (st0.ld < sel.day) throw new Error('回归签到天数不足 ld=' + st0.ld + ' < ' + sel.day);
      if (sel.kind !== 'PetOpen' && sel.kind !== 'PetGain') {
        throw new Error('通灵师任选当前仅支持 PetOpen/PetGain 精灵选项: kind=' + sel.kind);
      }
      const owned0 = await qjfkOwnedRaceIds();
      if (owned0.ids.has(Number(sel.race))) {
        throw new Error('账号已拥有目标精灵 raceId=' + sel.race + '，禁止重复领取');
      }
      let useDirectNew = sel.kind === 'PetGain';
      if (sel.kind === 'PetOpen') {
        if (!(Number(sel.evi) > 0)) throw new Error('缺少官方 cmdEvoId，无法执行 PetOpen 开启进化');
        const evoType = Number(sel.evoType || 0);
        if (evoType === 1) useDirectNew = true;
        else if (evoType === 3) {
          const prereqOwned = (sel.prereq || []).filter((rid) => owned0.ids.has(Number(rid)));
          useDirectNew = prereqOwned.length === 0;
        }
        if (!useDirectNew) throw new Error('PetOpen 需放入已拥有前置进化，当前包装仅支持直接新获得: raceId=' + sel.race);
      }
      res.directNew = !!useDirectNew;
      const payload = { id: sel.index, ch: sel.option, ci: freshCi() };
      res.payload = payload;
      const resp = await xt('1039_0_1', payload);
      res.response = resp;
      if (!respOk(resp)) throw new Error('领取接口失败: ' + respErr(resp));
      res.claimOk = true;
      if (throttleMs > 0) await sleep(throttleMs);
      const st1 = await rLoginRead();
      res.afterClaimedIndices = st1.go;
      if (st1.go.indexOf(sel.index) < 0) throw new Error('重读状态未出现已领取 index=' + sel.index);
      if (sel.kind === 'PetOpen') {
        const evoPayload = { ci: freshCi(), pi: -1, ri: Number(sel.race), evi: Number(sel.evi), ch: 0 };
        res.evolutionPayload = evoPayload;
        const evoResp = await xt('1022_1', evoPayload);
        res.evolutionResponse = evoResp;
        if (!respOk(evoResp)) throw new Error('1022_1 开启进化失败: ' + respErr(evoResp));
        if (throttleMs > 0) await sleep(throttleMs);
      }
      const owned1 = await qjfkOwnedRaceIds();
      res.after = { targetOwned: owned1.ids.has(Number(sel.race)), packCount: owned1.packCount, vipCount: owned1.vipCount };
      if (!res.after.targetOwned) throw new Error('回读背包与仓库未找到目标精灵 raceId=' + sel.race);
      res.verified = true;
      res.ok = true;
    } catch (e) {
      res.error = (e && e.message) || String(e);
    }
    return res;
  }
  async function rLoginRead() {
    const raw = await xt('1039_0_0', null);
    if (!respOk(raw)) throw new Error('回归签到 getInfo 失败: ' + respErr(raw));
    const ld = Number(raw.ld || 0);
    const go = Array.isArray(raw.go) ? raw.go.map(Number) : [];
    const claimable = [];
    const claimableDetails = [];
    const claimedDetails = [];
    const needsSelect = [];
    const ruleByIndex = {};
    for (const r of (cfg.rebackLoginRules || [])) {
      ruleByIndex[r.index] = r;
      const detail = { index: r.index, day: r.day, desc: r.desc, rewardDesc: r.rewardDesc || r.desc };
      if (go.indexOf(r.index) >= 0) claimedDetails.push(detail);
      else if (r.day <= ld) {
        if (r.choice) needsSelect.push(detail);
        else { claimable.push(r.index); claimableDetails.push(detail); }
      }
    }
    return { raw: raw, ld: ld, go: go, claimable: claimable, claimableDetails: claimableDetails,
             claimedDetails: claimedDetails, needsSelect: needsSelect, ruleByIndex: ruleByIndex };
  }
  async function runRebackLogin() {
    const act = { activity: 'reback-login', ok: false, initial: null, claimable: [], needsSelect: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await rLoginRead();
      act.initial = { ld: st0.ld, claimedIndices: st0.go, claimableCount: st0.claimable.length,
                      claimableDetails: st0.claimableDetails, claimedDetails: st0.claimedDetails,
                      needsSelectCount: st0.needsSelect.length };
      act.claimable = st0.claimable;
      act.claimableDetails = st0.claimableDetails;
      act.claimedDetails = st0.claimedDetails;
      act.needsSelect = st0.needsSelect;
      const done = new Set();
      if (APPLY) {
        for (const idx of st0.claimable) {
          const payload = { id: idx, ci: freshCi() };
          const resp = await xt('1039_0_1', payload);
          const rule = st0.ruleByIndex[idx] || {};
          const detail = { id: idx, day: rule.day, desc: rule.desc, rewardDesc: rule.rewardDesc || rule.desc };
          act.claims = act.claims || [];
          act.claims.push(Object.assign({}, detail, { ok: respOk(resp), resp: resp }));
          if (!respOk(resp)) {
            act.failed = Object.assign({}, detail, { error: respErr(resp), resp: resp });
            break;
          }
          done.add(idx);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await rLoginRead();
        act.final = { ld: st1.ld, claimedIndices: st1.go, claimableCount: st1.claimable.length,
                      claimableDetails: st1.claimableDetails,
                      claimedDetails: st1.claimedDetails,
                      needsSelectCount: st1.needsSelect.length };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { id: left[0], error: '未在重读状态中变为已领' };
        }
        act.claimed = Array.from(done).filter((i) => st1.go.indexOf(i) >= 0);
        act.claimedDetails = st1.claimedDetails;
        if (cfg.select && !act.failed) {
          const selRes = cfg.select.mode === 'choice'
            ? await runRebackChoice(st1)
            : await runRebackSelect(st1);
          act.select = selRes;
          if (!selRes.ok) act.failed = { id: selRes.index, error: 'select: ' + selRes.error, select: selRes };
        }
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-login: ' + JSON.stringify(act.failed));
    out.activities['reback-login'] = act;
  }

  // ---------- 回归豪礼 TAB5 收集奖励 ----------
  async function rCollectRead() {
    const raw = await xt('1039_2_0', null);
    if (!respOk(raw)) throw new Error('回归收集奖励 getInfo 失败: ' + respErr(raw));
    const lv = Number(raw.lv || 0);
    const sl = Array.isArray(raw.sl) ? raw.sl.map(Number) : [];
    const total = sl.reduce((a, b) => a + (Number.isFinite(b) ? b : 0), 0);
    const pb = Array.isArray(raw.pb) ? raw.pb.map(Boolean) : [];
    const rules = cfg.rebackCollectRules[String(lv)];
    if (!rules) throw new Error('不支持的回归收集奖励档位 lv=' + lv);
    const claimable = [];
    for (const r of rules) {
      if (!pb[r.index] && total >= r.need) claimable.push(r.index);
    }
    return { raw: raw, lv: lv, total: total, pb: pb, claimable: claimable, rules: rules };
  }
  async function runRebackCollect() {
    const act = { activity: 'reback-collect', ok: false, initial: null, claimable: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await rCollectRead();
      act.initial = { lv: st0.lv, totalScore: st0.total, claimedIndices: st0.pb.map((x, i) => x ? i : -1).filter((i) => i >= 0), claimableCount: st0.claimable.length, claimableIndices: st0.claimable };
      act.claimable = st0.claimable;
      act.items = st0.rules.filter((r) => st0.claimable.includes(r.index)).map((r) => ({ index: r.index, desc: r.desc, need: r.need }));
      const done = new Set();
      if (APPLY) {
        for (const idx of st0.claimable) {
          const payload = { id: idx, ci: freshCi() };
          const resp = await xt('1039_2_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ id: idx, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { id: idx, error: respErr(resp), resp: resp };
            break;
          }
          done.add(idx);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await rCollectRead();
        act.final = { lv: st1.lv, totalScore: st1.total, claimedIndices: st1.pb.map((x, i) => x ? i : -1).filter((i) => i >= 0), claimableCount: st1.claimable.length, claimableIndices: st1.claimable };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { id: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
        }
        act.claimed = Array.from(done).filter((i) => st1.pb[i]);
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-collect: ' + JSON.stringify(act.failed));
    out.activities['reback-collect'] = act;
  }

  // ---------- 回归豪礼 TAB1 回忆奖励（1039_5_0/1） ----------
  async function rMemoryRead() {
    const raw = await xt('1039_5_0', null);
    if (!respOk(raw)) throw new Error('回归回忆奖励 getInfo 失败: ' + respErr(raw));
    const lv = Number(raw.lv || 0);
    const pb = Array.isArray(raw.pb) ? raw.pb.map(Boolean) : [];
    const rules = cfg.rebackMemoryRules[String(lv)];
    if (!rules) throw new Error('不支持的回归回忆奖励档位 lv=' + lv);
    const claimable = [];
    for (const r of rules) {
      if (!pb[r.index]) claimable.push(r.index);
    }
    const detail = (r) => ({ index: r.index, rewardDesc: r.rewardDesc });
    return { raw: raw, lv: lv, pb: pb, claimable: claimable, rules: rules,
      claimedDetails: rules.filter((r) => pb[r.index]).map(detail),
      items: rules.filter((r) => claimable.indexOf(r.index) >= 0).map(detail) };
  }
  async function runRebackMemory() {
    const act = { activity: 'reback-memory', ok: false, initial: null, claimable: [], claimed: [],
      items: [], claimedDetails: [], failed: null, final: null };
    try {
      const st0 = await rMemoryRead();
      act.initial = { lv: st0.lv, claimedIndices: st0.rules.filter((r) => st0.pb[r.index]).map((r) => r.index),
        claimableCount: st0.claimable.length, claimableIndices: st0.claimable,
        claimedDetails: st0.claimedDetails };
      act.claimable = st0.claimable;
      act.items = st0.items;
      act.claimedDetails = st0.claimedDetails;
      const done = new Set();
      if (APPLY) {
        for (const idx of st0.claimable) {
          const payload = { index: idx, ci: freshCi() };
          const resp = await xt('1039_5_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ index: idx, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { index: idx, error: respErr(resp), resp: resp };
            break;
          }
          done.add(idx);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await rMemoryRead();
        act.final = { lv: st1.lv, claimedIndices: st1.rules.filter((r) => st1.pb[r.index]).map((r) => r.index),
          claimableCount: st1.claimable.length, claimableIndices: st1.claimable,
          claimedDetails: st1.claimedDetails };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { index: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
        }
        act.claimed = Array.from(done).filter((i) => st1.pb[i]);
        act.claimedDetails = st1.claimedDetails;
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-memory: ' + JSON.stringify(act.failed));
    out.activities['reback-memory'] = act;
  }

  // ---------- 回归豪礼 TAB3 抽皮肤（1039_1_0/1/2/3） ----------
  function rSkinPairMap(s) {
    const m = {};
    const txt = String(s || '');
    if (!txt) return m;
    for (const part of txt.split('#')) {
      if (!part) continue;
      const kv = part.split(':');
      if (kv.length >= 2) m[String(kv[0])] = Number(kv[1] || 0);
    }
    return m;
  }
  function rSkinOwned(pl, opt) {
    if (opt.kind !== 'PetSkin') return false;
    const st = pl && pl[opt.index];
    return !!(st && (st.so || st.sg));
  }
  function rSkinUnlitExclusiveChains(pet) {
    const astro = pet && pet.petAstrolabe;
    if (!astro || !Array.isArray(astro.chains)) return null;
    const out = [];
    for (let ci = 0; ci < astro.chains.length; ci++) {
      const chain = astro.chains[ci];
      const chainIndex = Number(chain && chain.index !== undefined ? chain.index : ci);
      const slots = (chain && chain.slots) || [];
      for (let si = 0; si < slots.length; si++) {
        const slot = slots[si];
        let def = null;
        try { def = slot && typeof slot.getTraceDefine === 'function' ? slot.getTraceDefine() : null; } catch (e) { def = null; }
        if (!def || !def.isExclusive || slot.isLighted) continue;
        out.push({ chainIndex: chainIndex, slotIndex: si, defineId: Number((slot && slot._defineId) || def.id || 0) });
      }
    }
    return out;
  }
  function rSkinRaceAllowed(rid, allowed) {
    const wanted = (allowed || []).map(Number);
    const raceId = Number(rid);
    if (wanted.indexOf(raceId) >= 0) return true;
    try {
      if (A.PetRaceUtil && typeof A.PetRaceUtil.findOriginal === 'function') {
        return wanted.indexOf(Number(A.PetRaceUtil.findOriginal(raceId))) >= 0;
      }
    } catch (e) {}
    return false;
  }
  function rSkinPetPackService() {
    try {
      if (A.ServiceContainer && typeof A.ServiceContainer.getService === 'function') {
        return A.ServiceContainer.getService('PetDataService');
      }
    } catch (e) {}
    return null;
  }
  function rSkinPackPetById(petId) {
    const pd = rSkinPetPackService();
    if (!pd || typeof pd.getMyPets !== 'function') return null;
    let pack = [];
    try { pack = pd.getMyPets(0, true) || []; } catch (e) { return null; }
    return pack.filter((p) => Number((p && (p.id || p._nPetId)) || 0) === Number(petId))[0] || null;
  }
  function rSkinEligiblePets(raceIds) {
    const pd = rSkinPetPackService();
    if (!pd || typeof pd.getMyPets !== 'function') return [];
    let pack = [];
    try { pack = pd.getMyPets(0, true) || []; } catch (e) { return []; }
    const wanted = (raceIds || []).map(Number);
    const out = [];
    for (const p of pack) {
      const pi = Number((p && (p.id || p._nPetId)) || 0);
      const rid = Number((p && (p.raceId || p._nRaceId)) || 0);
      if (!pi || !rid || !rSkinRaceAllowed(rid, wanted)) continue;
      const chains = rSkinUnlitExclusiveChains(p);
      if (!chains || !chains.length) continue;
      out.push({
        id: pi, raceId: rid, name: String((p && (p.name || p._sName)) || ''),
        level: Number((p && (p.level || p._nLevel)) || 0),
        chains: chains.map((c) => Number(c.chainIndex)), chainDetails: chains,
      });
    }
    out.sort((a, b) => a.id - b.id);
    return out;
  }
  async function rSkinRead() {
    const raw = await xt('1039_1_0', null);
    if (!respOk(raw)) throw new Error('回归抽皮肤 getInfo 失败: ' + respErr(raw));
    const lv = Number(raw.lv || 0);
    const rules = cfg.rebackSkinProgressRules && cfg.rebackSkinProgressRules[String(lv)];
    if (!rules) throw new Error('不支持的回归抽皮肤档位 lv=' + lv);
    const cc = rSkinPairMap(raw.cc);
    const gc = rSkinPairMap(raw.gc);
    const bigPrizeLeftTimes = Number(cc[String(cfg.rebackSkinBigPrizeIndex)] || 0);
    const bigPrizeProgress = Number(gc[String(cfg.rebackSkinBigPrizeIndex)] || 0);
    const pb = Array.isArray(raw.pb) ? raw.pb.map(Boolean) : [];
    const ps = Array.isArray(raw.ps) ? raw.ps[cfg.rebackSkinBigPrizeIndex] : null;
    const pl = ps && Array.isArray(ps.pl) ? ps.pl : [];
    const eligiblePets = rSkinEligiblePets(cfg.rebackSkinExclusiveTraceRaceIds || []);
    const options = cfg.rebackSkinBigPrizeOptions.map((o) => ({
      index: Number(o.index), kind: o.kind, id: Number(o.id), name: o.name,
      num: Number(o.num || 0), owned: rSkinOwned(pl, o),
    }));
    const progress = rules.map((r) => {
      const claimed = !!pb[r.index];
      const reached = Number(raw.td || 0) >= Number(r.need || 0);
      const row = { index: r.index, desc: r.desc, need: r.need, kind: r.kind, claimed: claimed, reached: reached };
      if (r.choiceType) row.choiceType = r.choiceType;
      if (Array.isArray(r.options)) {
        row.options = r.options.map((o) => ({
          option: Number(o.option), kind: o.kind, name: o.name,
          material: o.material || '', combo: o.combo || '',
        }));
      }
      return row;
    });
    const fixedClaimable = progress.filter((r) => r.kind === 'fixed' && r.reached && !r.claimed).map((r) => r.index);
    const choiceClaimable = progress.filter((r) => r.kind === 'choice' && r.reached && !r.claimed);
    const needsSelect = [];
    if (bigPrizeLeftTimes > 0) {
      needsSelect.push({ kind: 'skinBigPrize', index: cfg.rebackSkinBigPrizeIndex, name: '皮肤任选', desc: '皮肤任选', optionsCount: options.length });
    }
    for (const r of choiceClaimable) {
      const details = (r.options || []).map((o) => ({
        option: Number(o.option), kind: o.kind, name: o.name,
        material: o.material || '', combo: o.combo || '',
      }));
      const item = {
        kind: 'skinProgress', index: r.index, name: r.desc, desc: r.desc, need: r.need,
        choiceType: r.choiceType || '', options: details.map((o) => o.name), optionDetails: details,
      };
      if (r.choiceType === 'strengthenCombo') item.eligiblePets = eligiblePets;
      needsSelect.push(item);
    }
    return {
      raw: raw, lv: lv, daibiBalance: Number(raw.tn || 0), totalDaibi: Number(raw.tg || 0),
      progressValue: Number(raw.td || 0), bigPrizeLeftTimes: bigPrizeLeftTimes,
      bigPrizeProgress: bigPrizeProgress, bigPrizeFinishGainTimes: Number(raw.gbpt || 0),
      pb: pb, options: options, progress: progress, fixedClaimable: fixedClaimable,
      choiceClaimable: choiceClaimable, needsSelect: needsSelect, eligiblePets: eligiblePets,
    };
  }
  function rSkinSnap(st) {
    const pityValue = Number(cfg.rebackSkinBigPrizePity || 0);
    return {
      lv: st.lv, daibiBalance: st.daibiBalance, totalDaibi: st.totalDaibi, progressValue: st.progressValue,
      bigPrizeLeftTimes: st.bigPrizeLeftTimes, bigPrizeProgress: st.bigPrizeProgress,
      bigPrizePityValue: pityValue,
      bigPrizePityDrawsRemaining: Math.max(0, Math.ceil(Math.max(0, pityValue - st.bigPrizeProgress) / Number(cfg.rebackSkinDrawCost || 1))),
      bigPrizeFinishGainTimes: st.bigPrizeFinishGainTimes,
      pendingSelect: st.bigPrizeLeftTimes > 0,
      fixedClaimable: st.fixedClaimable,
      choiceClaimable: st.choiceClaimable.map((r) => ({ index: r.index, desc: r.desc, need: r.need })),
      progress: st.progress.map((r) => {
        const row = { index: r.index, desc: r.desc, need: r.need, kind: r.kind, claimed: r.claimed, reached: r.reached };
        if (r.choiceType) row.choiceType = r.choiceType;
        if (r.options) row.choiceOptions = r.options.map((o) => o.name);
        return row;
      }),
      eligiblePetCount: (st.eligiblePets || []).length,
    };
  }
  async function runRebackSkin() {
    const act = { activity: 'reback-skin', ok: false, initial: null, claimable: [], needsSelect: [], options: [], progress: [], eligiblePets: [], claimed: [], draws: [], select: null, progressSelect: null, failed: null, final: null };
    try {
      let st = await rSkinRead();
      act.initial = rSkinSnap(st);
      act.initialOptions = st.options;
      act.options = st.options;
      act.progress = st.progress;
      act.needsSelect = st.needsSelect;
      act.eligiblePets = st.eligiblePets || [];
      act.claimable = st.fixedClaimable;
      const done = new Set();
      if (APPLY) {
        const drawCount = Number(cfg.rebackSkinDraw || 0);
        if (drawCount > 0) {
          if (st.bigPrizeLeftTimes > 0) throw new Error('存在待选择的皮肤任选大奖，先完成选择再抽奖');
          const unit = Number(cfg.rebackSkinDrawCost || 0);
          const cost = unit * drawCount;
          if (!(unit > 0) || st.daibiBalance < cost) throw new Error('抽奖代币不足：需要 ' + cost + '，当前 ' + st.daibiBalance);
          const dlAll = [];
          let okCount = 0;
          for (let i = 0; i < drawCount; i++) {
            const resp = await xt('1039_1_1', { ci: freshCi() });
            const dl = Array.isArray(resp.dl) ? resp.dl.map(Number) : [];
            act.draws.push({ index: i, ok: respOk(resp), dl: dl, resp: resp });
            if (!respOk(resp)) {
              act.failed = { stage: 'draw', index: i, error: respErr(resp), resp: resp };
              break;
            }
            okCount += 1;
            for (const x of dl) dlAll.push(x);
            if (throttleMs > 0) await sleep(throttleMs);
          }
          const stDraw = await rSkinRead();
          act.drawFinal = rSkinSnap(stDraw);
          if (!act.failed) {
            const step = unit * okCount;
            const usedOk = stDraw.progressValue - st.progressValue;
            const balOk = st.daibiBalance - stDraw.daibiBalance;
            if (usedOk !== step || balOk !== step) {
              act.failed = { stage: 'draw', error: '抽奖回读校验失败：progressDelta=' + usedOk + ' balanceDelta=' + balOk + ' expect=' + step };
            } else if (dlAll.indexOf(cfg.rebackSkinBigPrizeIndex) >= 0 && stDraw.bigPrizeLeftTimes <= 0) {
              act.failed = { stage: 'draw', error: '抽中皮肤大奖但回读未出现待选择次数' };
            }
          }
          if (!act.failed) {
            act.drawnIndices = dlAll;
            st = stDraw;
          }
        }
        if (cfg.rebackSkinSelect && !act.failed) {
          const sel = cfg.rebackSkinSelect;
          if (st.bigPrizeLeftTimes <= 0) throw new Error('当前没有待选择的皮肤任选奖励');
          const opt = st.options.filter((o) => Number(o.index) === Number(sel.option))[0];
          if (!opt) throw new Error('皮肤任选选项不存在: option=' + sel.option);
          if (opt.name !== sel.choice) throw new Error('皮肤选项名称不匹配: 期望「' + opt.name + '」，收到「' + sel.choice + '」');
          if (opt.owned) throw new Error('所选皮肤已拥有，禁止重复选择: ' + opt.name);
          const payload = { id: cfg.rebackSkinBigPrizeIndex, ch: Number(sel.option), ci: freshCi() };
          const resp = await xt('1039_1_2', payload);
          act.select = { option: opt, choice: sel.choice, payload: payload, resp: resp, ok: false, verified: false };
          if (!respOk(resp)) throw new Error('选择皮肤接口失败: ' + respErr(resp));
          if (throttleMs > 0) await sleep(throttleMs);
          const stSel = await rSkinRead();
          act.select.after = rSkinSnap(stSel);
          const afterOpt = stSel.options.filter((o) => Number(o.index) === Number(sel.option))[0];
          if (!(stSel.bigPrizeLeftTimes < st.bigPrizeLeftTimes)) throw new Error('回读仍存在待选择的皮肤任选大奖');
          if (opt.kind === 'PetSkin' && !(afterOpt && afterOpt.owned)) throw new Error('回读未确认所选皮肤已获得: ' + opt.name);
          act.select.ok = true;
          act.select.verified = true;
          st = stSel;
        }
        if (cfg.rebackSkinProgressSelect && !act.failed) {
          const sel = cfg.rebackSkinProgressSelect;
          const idx = Number(sel.index);
          const rules = (cfg.rebackSkinProgressRules || {})[String(st.lv)] || [];
          const rule = rules.filter((r) => Number(r.index) === idx)[0];
          if (!rule) throw new Error('回归抽皮肤进度规则不存在: index=' + idx);
          if (rule.kind !== 'choice' || !Array.isArray(rule.options)) throw new Error('该进度奖励不是可选择奖励: index=' + idx);
          const opt = rule.options.filter((o) => Number(o.option) === Number(sel.option))[0];
          if (!opt) throw new Error('回归抽皮肤进度选项不存在: option=' + sel.option);
          if (String(opt.name) !== String(sel.choice)) throw new Error('进度选项名称不匹配: 期望「' + opt.name + '」，收到「' + sel.choice + '」');
          if (st.pb && st.pb[idx]) throw new Error('该 Choice 进度奖励已领取: index=' + idx);
          const pending = (st.choiceClaimable || []).filter((r) => Number(r.index) === idx)[0];
          if (!pending) throw new Error('当前 Choice 进度奖励不可领取: index=' + idx);
          let payload = { id: idx, ci: freshCi() };
          let petBefore = null;
          if (rule.choiceType !== 'strengthenCombo') {
            payload.ch = Number(sel.option);
          } else if (opt.kind === 'Material') {
            if (Number(sel.option) !== 1) throw new Error('回归抽皮肤进度材料选项下标异常: option=' + sel.option);
            payload.ch = 1;
            payload.pi = -1;
            payload.bi = 0;
          } else {
            if (Number(sel.option) !== 0) throw new Error('回归抽皮肤进度精灵选项下标异常: option=' + sel.option);
            const petId = Number(sel.pet || 0);
            if (!(petId > 0)) throw new Error('选择「' + opt.name + '」必须通过 --reback-skin-progress-pet 指定背包精灵实例 id');
            const pet = rSkinPackPetById(petId);
            if (!pet) throw new Error('背包中不存在指定精灵: pet=' + petId);
            const rid = Number((pet.raceId || pet._nRaceId) || 0);
            const allowed = (opt.raceIds || []).map(Number);
            if (!rSkinRaceAllowed(rid, allowed)) throw new Error('精灵 raceId=' + rid + ' 不在专属星迹候选范围内');
            const chains = rSkinUnlitExclusiveChains(pet);
            if (!chains) throw new Error('精灵缺少星轮星迹结构，无法确认专属星迹: pet=' + petId);
            if (!chains.length) throw new Error('精灵已激活全部专属星迹，不应选择该奖励: pet=' + petId);
            const wantChain = (sel.chain === undefined || sel.chain === null) ? -1 : Number(sel.chain);
            let chainIndex = -1;
            if (wantChain >= 0) {
              if (!chains.some((c) => Number(c.chainIndex) === wantChain)) {
                throw new Error('精灵 pet=' + petId + ' 的未点亮专属星迹链不含 chain=' + wantChain + '（可选：' + chains.map((c) => c.chainIndex).join(',') + '）');
              }
              chainIndex = wantChain;
            } else {
              if (chains.length !== 1) {
                throw new Error('精灵 pet=' + petId + ' 存在多条未点亮专属星迹链（' + chains.map((c) => c.chainIndex).join(',') + '），请通过 --reback-skin-progress-chain 指定');
              }
              chainIndex = Number(chains[0].chainIndex);
            }
            payload.ch = 0;
            payload.pi = petId;
            payload.i = chainIndex;
            payload.bi = 0;
            petBefore = {
              id: petId, raceId: rid, name: String(pet.name || pet._sName || ''),
              chainIndex: chainIndex, chains: chains.map((c) => Number(c.chainIndex)),
            };
          }
          const resp = await xt('1039_1_3', payload);
          act.progressSelect = {
            index: idx,
            option: { option: Number(opt.option), kind: opt.kind, name: opt.name, material: opt.material || '', combo: opt.combo || '' },
            choice: sel.choice, kind: opt.kind, payload: payload, resp: resp,
            ok: false, verified: false, petBefore: petBefore,
          };
          if (!respOk(resp)) throw new Error('Choice 进度奖励领取失败: ' + respErr(resp));
          if (throttleMs > 0) await sleep(throttleMs);
          const stSel = await rSkinRead();
          act.progressSelect.after = rSkinSnap(stSel);
          if (!(stSel.pb && stSel.pb[idx])) throw new Error('回读未确认 Choice 进度奖励已领取: index=' + idx);
          if ((stSel.choiceClaimable || []).some((r) => Number(r.index) === idx)) throw new Error('回读仍标记待选择: index=' + idx);
          if (petBefore) {
            let pet2 = rSkinPackPetById(petBefore.id);
            if (!pet2) throw new Error('领取后背包中未找到精灵 pet=' + petBefore.id);
            let chains2 = rSkinUnlitExclusiveChains(pet2);
            if (chains2 && chains2.some((c) => Number(c.chainIndex) === Number(petBefore.chainIndex))) {
              await sleep(400);
              pet2 = rSkinPackPetById(petBefore.id);
              chains2 = pet2 ? rSkinUnlitExclusiveChains(pet2) : null;
            }
            if (!chains2 || chains2.some((c) => Number(c.chainIndex) === Number(petBefore.chainIndex))) {
              throw new Error('回读未确认专属星迹已激活: pet=' + petBefore.id + ' chain=' + petBefore.chainIndex);
            }
            act.progressSelect.petAfter = { id: petBefore.id, remainingUnlitExclusiveChains: chains2.map((c) => Number(c.chainIndex)) };
          }
          act.progressSelect.ok = true;
          act.progressSelect.verified = true;
          done.add(idx);
          st = stSel;
        }
        if (!act.failed) {
          for (const idx of st.fixedClaimable) {
            const payload = { id: idx, ci: freshCi() };
            const resp = await xt('1039_1_3', payload);
            act.claims = act.claims || [];
            act.claims.push({ id: idx, ok: respOk(resp), resp: resp });
            if (!respOk(resp)) {
              act.failed = { id: idx, error: respErr(resp), resp: resp };
              break;
            }
            done.add(idx);
            if (throttleMs > 0) await sleep(throttleMs);
          }
        }
        const st1 = await rSkinRead();
        act.final = rSkinSnap(st1);
        act.finalOptions = st1.options;
        act.finalEligiblePets = st1.eligiblePets || [];
        act.needsSelect = st1.needsSelect;
        if (!act.failed) {
          const left = st1.fixedClaimable.filter((i) => done.has(i));
          if (left.length) act.failed = { id: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
          for (const idx of Array.from(done)) {
            if (act.failed) break;
            if (!st1.pb[idx]) act.failed = { id: idx, error: '回读未确认已领取: ' + idx };
            else if ((st1.choiceClaimable || []).some((r) => Number(r.index) === Number(idx))) {
              act.failed = { id: idx, error: '回读仍标记 Choice 待选择: ' + idx };
            }
          }
        }
        act.claimed = Array.from(done).filter((i) => st1.pb[i]);
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-skin: ' + JSON.stringify(act.failed));
    out.activities['reback-skin'] = act;
  }

  // ---------- 回归豪礼 TAB4：每日任务 + 兑换商店（含可兑换精灵） ----------
  function rTaskRewardDesc(raw) {
    const names = cfg.rebackDaibiNames || {};
    const parts = String(raw || '').split('#').filter(Boolean).map((pair) => {
      const p = pair.split(':');
"""
