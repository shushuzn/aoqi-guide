"""活动领取 JS 模板。

从 `aoqi/activity_data.py` 拆出的静态宏模板，活动数据模块静态再导出以保持兼容。
"""
from __future__ import annotations

ACTIVITY_JS_TEMPLATE = r"""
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
      const id = Number(p[0] || 0);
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
      }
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
