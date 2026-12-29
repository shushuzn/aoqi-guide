/* 挑战候选本地评分：与 scripts/aoqi-challenge-candidates.py 的收益/可执行性口径一致。 */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.AOQIChallengeRank = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const ERA_SCORE = { '灵初': 100, '神运': 65 };
  const MODERN_ERAS = ['灵初', '神运'];
  const ACQUISITION_TYPES = ['direct_challenge', 'evolution_challenge', 'event_evolution', 'direct_claim'];
  const ACQUISITION_LABELS = {
    direct_challenge: '直接挑战',
    evolution_challenge: '挑战进化',
    event_evolution: '活动进化',
    direct_claim: '直接领取/参与领取',
  };
  const OBTAIN_STATUS_LABELS = {
    old_era: '旧时代',
    offline: '已下线',
    paid: '付费/商城',
    unknown: '获取方式待核对',
    missing: '图鉴未找到',
  };
  const OBTAIN_STATUS_SUMMARY_LABELS = Object.assign({ available: '已可用' }, OBTAIN_STATUS_LABELS);
  const OBTAIN_STATUS_ORDER = ['available', 'old_era', 'offline', 'paid', 'unknown', 'missing'];
  const PREREQ_FILTER_LABELS = {
    all: '全部前置',
    met: '前置已满足',
    actionable: '前置可补',
    blocked: '前置已断',
    check: '前置待核对',
  };
  const PREREQ_FILTERS = ['all', 'met', 'actionable', 'blocked', 'check'];
  const PREREQ_CATEGORIES = ['met', 'actionable', 'blocked', 'check', 'none'];
  const EVOLUTION_TYPES = new Set(['evolution_challenge', 'event_evolution']);

  function clamp(value, low = 0, high = 100) {
    return Math.max(low, Math.min(high, value));
  }

  function round2(value) {
    const scaled = value * 100;
    const floor = Math.floor(scaled);
    const diff = scaled - floor;
    if (Math.abs(diff - 0.5) < 1e-9) return (floor % 2 === 0 ? floor : floor + 1) / 100;
    return Math.round(scaled) / 100;
  }

  function normalizeName(name) {
    return String(name || '').replace(/[（(][^()（）]*[）)]$/, '').trim();
  }

  function coreName(name) {
    return String(name || '').replace(/^\[[^\]]+\]/, '').trim().split('·').pop().trim();
  }

  function matchesQuery(candidate, query) {
    const tokens = String(query || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!tokens.length) return true;
    const haystack = `${candidate && candidate.name || ''} ${coreName(candidate && candidate.name)}`.toLowerCase();
    return tokens.every((token) => haystack.includes(token));
  }

  function rowEra(row, name) {
    const direct = String(row && row.era || '').trim();
    if (direct) return direct;
    const m = /^\[([^\]]+)\]/.exec(String(name || ''));
    return m ? m[1] : '';
  }

  function buildOwnedStats(ownedRows, powerById, options) {
    const opts = options || {};
    const statsScope = opts.statsScope === 'all' ? 'all' : 'modern';
    const stats = {
      ownedCount: 0,
      matchedCount: 0,
      unmatchedCount: 0,
      scopedCount: 0,
      statsScope,
      maxPower: 0,
      roleCounts: {},
      roleBestPower: {},
      attrCounts: {},
    };
    (ownedRows || []).forEach((row) => {
      if (!row) return;
      stats.matchedCount += 1;
      const id = String(row.id);
      const actual = powerById && powerById[id] != null ? Number(powerById[id]) : 0;
      const power = actual > 0 ? actual : (Number(row.power) || 0);
      stats.maxPower = Math.max(stats.maxPower, power);
      const era = rowEra(row, row.name);
      if (statsScope === 'modern' && era && !MODERN_ERAS.includes(era)) return;
      stats.scopedCount += 1;
      const role = String(row.role || '未知').trim() || '未知';
      const attr = String(row.attr || '未知').trim() || '未知';
      stats.roleCounts[role] = (stats.roleCounts[role] || 0) + 1;
      stats.roleBestPower[role] = Math.max(stats.roleBestPower[role] || 0, power);
      stats.attrCounts[attr] = (stats.attrCounts[attr] || 0) + 1;
    });
    stats.ownedCount = opts.totalOwned != null ? Math.max(0, Number(opts.totalOwned) || 0) : stats.matchedCount;
    stats.unmatchedCount = opts.unmatchedCount != null
      ? Math.max(0, Number(opts.unmatchedCount) || 0)
      : Math.max(0, stats.ownedCount - stats.matchedCount);
    if (opts.totalMaxPower != null) {
      stats.maxPower = Math.max(stats.maxPower, Number(opts.totalMaxPower) || 0);
    }
    return stats;
  }

  function scoreCandidate(candidate, ownedStats) {
    const era = candidate.era || '未知';
    const power = Number(candidate.power) || 0;
    const role = candidate.role || '未知';
    const attr = candidate.attr || '未知';
    const eraScore = ERA_SCORE[era] != null ? ERA_SCORE[era] : 25;
    const maxOwnedPower = Number(ownedStats && ownedStats.maxPower) || 0;
    const powerScore = power > 0 ? clamp(100 * power / Math.max(maxOwnedPower, 1)) : 0;

    const roleCount = Number((ownedStats && ownedStats.roleCounts && ownedStats.roleCounts[role]) || 0);
    const roleBest = Number((ownedStats && ownedStats.roleBestPower && ownedStats.roleBestPower[role]) || 0);
    let roleScore;
    if (role === '未知') roleScore = 30;
    else if (roleCount === 0) roleScore = 100;
    else {
      const scarcity = Math.max(0, 100 - 25 * roleCount);
      const upgrade = power > 0 ? clamp(100 * (power - roleBest) / Math.max(power, 1)) : 0;
      roleScore = 0.6 * scarcity + 0.4 * upgrade;
    }

    const attrCount = Number((ownedStats && ownedStats.attrCounts && ownedStats.attrCounts[attr]) || 0);
    let attrScore;
    if (attr === '未知') attrScore = 30;
    else if (attrCount === 0) attrScore = 100;
    else if (attrCount === 1) attrScore = 60;
    else if (attrCount === 2) attrScore = 35;
    else attrScore = 15;

    const benefit = 0.35 * eraScore + 0.25 * powerScore + 0.25 * roleScore + 0.15 * attrScore;
    const stageScore = candidate.localStage ? 100 : (candidate.modeled ? 60 : 15);
    const entryScore = 100;
    const readiness = 0.7 * stageScore + 0.3 * entryScore;
    const priority = 0.75 * benefit + 0.25 * readiness;

    const reasons = [`时代 ${era}`];
    if (role === '未知') reasons.push('图鉴未收录职业');
    else if (roleCount === 0) reasons.push(`补缺职业 ${role}`);
    else reasons.push(`职业 ${role}（已有 ${roleCount} 只）`);
    if (attr === '未知') reasons.push('图鉴未收录属性');
    else if (attrCount === 0) reasons.push(`补缺属性 ${attr}`);
    else reasons.push(`属性 ${attr}（已有 ${attrCount} 只）`);
    if (power > 0) reasons.push(`图鉴战力 ${Math.round(power)}`);
    else reasons.push('图鉴未收录战力');
    if (candidate.localStage) reasons.push('本地关卡已建模');
    else if (candidate.modeled) reasons.push('仅有技能模型');

    return {
      benefitScore: round2(benefit),
      readinessScore: round2(readiness),
      priorityScore: round2(priority),
      scores: {
        era: round2(eraScore),
        power: round2(powerScore),
        roleGap: round2(roleScore),
        attrGap: round2(attrScore),
        stageModel: round2(stageScore),
        entry: round2(entryScore),
      },
      reasons,
    };
  }

  function chainStepLabel(step) {
    if (!step) return '';
    const parts = [];
    const status = String(step.obtainStatus || '');
    if (OBTAIN_STATUS_LABELS[status]) parts.push(OBTAIN_STATUS_LABELS[status]);
    const acq = String(step.acquisitionType || '');
    if (ACQUISITION_LABELS[acq]) parts.push(ACQUISITION_LABELS[acq]);
    return parts.join('·');
  }

  function chainNodeStatus(node) {
    if (!node || typeof node !== 'object') return 'unknown';
    const status = String(node.obtainStatus || '');
    if (OBTAIN_STATUS_SUMMARY_LABELS[status]) return status;
    if (ACQUISITION_TYPES.includes(String(node.acquisitionType || ''))) return 'available';
    return 'unknown';
  }

  function prereqCategory(candidate) {
    if (!candidate || !EVOLUTION_TYPES.has(candidate.acquisitionType)) return 'none';
    const pre = candidate.prereq || {};
    if (!pre.known) return 'check';
    if (pre.met) return 'met';
    const status = chainNodeStatus(pre.firstMissing || {});
    if (status === 'available') return 'actionable';
    if (status === 'old_era' || status === 'offline' || status === 'missing') return 'blocked';
    return 'check';
  }

  function matchesPrereqFilter(candidate, filterId) {
    const id = String(filterId || 'all');
    if (!PREREQ_FILTER_LABELS[id] || id === 'all') return true;
    return prereqCategory(candidate) === id;
  }

  function summarizePrereq(candidates) {
    const summary = {
      known: 0,
      met: 0,
      missing: 0,
      unknown: 0,
      chainTruncated: 0,
      missingByStatus: {},
      categories: {},
    };
    OBTAIN_STATUS_ORDER.forEach((key) => { summary.missingByStatus[key] = 0; });
    PREREQ_CATEGORIES.forEach((key) => { summary.categories[key] = 0; });
    (candidates || []).forEach((candidate) => {
      if (!candidate) return;
      const cat = prereqCategory(candidate);
      summary.categories[cat] = (summary.categories[cat] || 0) + 1;
      if (candidate.prereqChainTruncated) summary.chainTruncated += 1;
      if (!EVOLUTION_TYPES.has(candidate.acquisitionType)) return;
      const pre = candidate.prereq || {};
      if (!pre.known) {
        summary.unknown += 1;
        return;
      }
      summary.known += 1;
      if (pre.met) {
        summary.met += 1;
        return;
      }
      summary.missing += 1;
      const status = chainNodeStatus(pre.firstMissing || {});
      summary.missingByStatus[status] = (summary.missingByStatus[status] || 0) + 1;
    });
    return summary;
  }

  function prerequisiteState(candidate, ownedNames, ownedRaceIds) {
    if (!candidate || !EVOLUTION_TYPES.has(candidate.acquisitionType)) {
      return { applicable: false, known: false, met: true, missing: [], chain: [], firstMissing: null };
    }
    const reqNames = Array.isArray(candidate.prereqNames) ? candidate.prereqNames : [];
    const reqRaces = Array.isArray(candidate.prereqRaces) ? candidate.prereqRaces : [];
    const rawChain = Array.isArray(candidate.prereqChain) ? candidate.prereqChain : [];
    if (!candidate.prereqKnown || !(reqNames.length || reqRaces.length || rawChain.length)) {
      return { applicable: true, known: false, met: null, missing: [], chain: [], firstMissing: null };
    }
    const ownedSet = new Set(Array.from(ownedNames || []).map(normalizeName));
    const ownedRaceSet = new Set(Array.from(ownedRaceIds || []).map((x) => String(x)));
    const stepOwned = (name, raceId) => Boolean(
      (name && ownedSet.has(normalizeName(name))) ||
      (raceId != null && raceId !== '' && ownedRaceSet.has(String(raceId)))
    );
    let chain = [];
    if (rawChain.length) {
      chain = rawChain.map((step) => {
        const name = String(step && step.name || '');
        const raceId = step && step.raceId != null ? String(step.raceId) : '';
        return {
          name,
          raceId,
          id: step && step.id != null ? String(step.id) : '',
          acquisitionType: step && step.acquisitionType ? String(step.acquisitionType) : '',
          obtainStatus: step && step.obtainStatus ? String(step.obtainStatus) : '',
          owned: stepOwned(name, raceId),
        };
      });
    }
    const directCount = Math.max(reqNames.length, reqRaces.length);
    const missing = [];
    for (let i = 0; i < directCount; i += 1) {
      const name = String(reqNames[i] || '');
      const raceId = reqRaces[i] != null ? String(reqRaces[i]) : '';
      if (!stepOwned(name, raceId)) missing.push(name || `raceId ${raceId}`);
    }
    if (!chain.length) {
      for (let i = 0; i < directCount; i += 1) {
        const name = String(reqNames[i] || '');
        const raceId = reqRaces[i] != null ? String(reqRaces[i]) : '';
        chain.push({
          name: name || `raceId ${raceId}`,
          raceId,
          id: '',
          acquisitionType: '',
          obtainStatus: '',
          owned: stepOwned(name, raceId),
        });
      }
    }
    const chainMet = chain.every((step) => step.owned);
    let met;
    if (directCount > 0) met = missing.length === 0;
    else if (chain.length) met = chainMet;
    else met = null;
    const firstMissing = met === false
      ? (chain.find((step) => !step.owned) ||
        (missing.length ? { name: missing[0], raceId: '', id: '', acquisitionType: '', obtainStatus: '', owned: false } : null))
      : null;
    return { applicable: true, known: true, met, missing, chain, firstMissing };
  }

  function rankCandidates(items, ownedStats, options) {
    const opts = options || {};
    const eras = opts.eras ? new Set(opts.eras) : null;
    const types = opts.types ? new Set(opts.types) : null;
    const owned = opts.excludeIds
      ? (opts.excludeIds instanceof Set ? opts.excludeIds : new Set(Array.from(opts.excludeIds).map(String)))
      : null;
    const ownedNames = opts.ownedNames ? new Set(Array.from(opts.ownedNames).map(normalizeName)) : null;
    const ownedRaceIds = opts.ownedRaceIds || opts.ownedRaces
      ? new Set(Array.from(opts.ownedRaceIds || opts.ownedRaces).map(String))
      : null;
    const localFilter = opts.localFilter || (opts.localOnly ? 'modeled' : 'all');
    const sortBy = opts.sortBy === 'priority' ? 'priority' : 'benefit';
    const query = String(opts.query || '').trim();
    const out = [];
    (items || []).forEach((item) => {
      if (!item) return;
      const id = String(item.id);
      if (owned && owned.has(id)) return;
      if (eras && !eras.has(item.era)) return;
      if (types && !types.has(item.acquisitionType)) return;
      if (localFilter === 'stage' && !item.localStage) return;
      if (localFilter === 'modeled' && !(item.localStage || item.modeled)) return;
      if (query && !matchesQuery(item, query)) return;
      out.push(Object.assign({}, item, scoreCandidate(item, ownedStats || {}), {
        prereq: prerequisiteState(item, ownedNames, ownedRaceIds),
      }));
    });
    const needsPrereq = (item) => (item.prereq && item.prereq.known && item.prereq.met === false ? 1 : 0);
    out.sort((a, b) => {
      const pre = needsPrereq(a) - needsPrereq(b);
      if (pre !== 0) return pre;
      if (sortBy === 'priority') {
        if (b.priorityScore !== a.priorityScore) return b.priorityScore - a.priorityScore;
        if (b.benefitScore !== a.benefitScore) return b.benefitScore - a.benefitScore;
      } else {
        if (b.benefitScore !== a.benefitScore) return b.benefitScore - a.benefitScore;
        if (b.priorityScore !== a.priorityScore) return b.priorityScore - a.priorityScore;
      }
      return (Number(b.power) || 0) - (Number(a.power) || 0) ||
        String(a.name || '').localeCompare(String(b.name || ''), 'zh-Hans-CN');
    });
    return out;
  }

  function nextStep(candidate, prereq) {
    const type = candidate && candidate.acquisitionType;
    const state = prereq || (candidate && candidate.prereq) || prerequisiteState(candidate, []);
    if (EVOLUTION_TYPES.has(type) && state.known && state.met === false) {
      const first = state.firstMissing || { name: (state.missing || []).join(' / '), acquisitionType: '' };
      const label = chainStepLabel(first);
      const how = label ? `（${label}）` : '';
      const cutoff = candidate && candidate.prereqChainTruncated ? '（前置链已截断，更早形态待核对）' : '';
      const missing = `${first.name || ''}${how}${cutoff}`;
      if (type === 'evolution_challenge') {
        return `先获取前置形态：${missing}，再走「精灵图鉴 → 获得方式 → 挑战进化」入口。`;
      }
      return `先获取前置形态：${missing}，再确认活动仍开放并进入对应活动进化入口。`;
    }
    if (type === 'direct_challenge') {
      return '进游戏走「精灵图鉴 → 获得方式 → 挑战」，先确认入口仍开放。';
    }
    if (type === 'evolution_challenge') {
      return state.known && state.met
        ? '前置形态已拥有，走「精灵图鉴 → 获得方式 → 挑战进化」入口。'
        : '先确认前置形态已拥有，再走「精灵图鉴 → 获得方式 → 挑战进化」入口。';
    }
    if (type === 'event_evolution') {
      return state.known && state.met
        ? '前置形态已拥有；先确认活动仍开放，再进入对应活动进化入口。'
        : '先确认活动仍开放、前置形态已拥有，再进入对应活动进化入口。';
    }
    if (type === 'direct_claim') {
      return '先在活动页核对当前是否可领取；离线图鉴记录不等于现在能领。';
    }
    return '先在游戏内图鉴核对获取入口与条件，再决定是否挑战。';
  }

  function buildRecommendationText(candidates, options) {
    const opts = options || {};
    const list = Array.isArray(candidates) ? candidates : [];
    const filterLabel = opts.filterLabel || '挑战优先';
    const ownedText = opts.ownedCount != null ? `，已拥有 ${opts.ownedCount} 只` : '';
    const matchedText = opts.matchedCount != null ? `，图鉴匹配 ${opts.matchedCount} 只` : '';
    const unmatchedText = opts.unmatchedCount != null ? `，未匹配 ${opts.unmatchedCount} 条` : '';
    const scopeText = opts.statsScopeLabel ? `，统计口径：${opts.statsScopeLabel}` : '';
    const scopedText = opts.scopedCount != null ? `，纳入统计 ${opts.scopedCount} 只` : '';
    const header = `我在看《奥奇传说》页游挑战推荐（我的精灵页本地计算${ownedText}${matchedText}${unmatchedText}，筛选：${filterLabel}，${opts.sortLabel || '按收益分'}${scopeText}${scopedText}）。`;
    if (!list.length) return `${header}\n当前筛选下没有可推荐候选。`;
    const lines = [header];
    list.slice(0, opts.limit || 3).forEach((item, index) => {
      const label = ACQUISITION_LABELS[item.acquisitionType] || item.acquisitionType || '未知';
      let line = `${index + 1}. ${item.name}（${label}）｜收益分 ${item.benefitScore} / 综合分 ${item.priorityScore}`;
      if (item.reasons && item.reasons.length) line += `｜理由：${item.reasons.join('、')}`;
      const prereq = item.prereq;
      if (prereq && prereq.known && prereq.met === false) {
        const first = prereq.firstMissing || { name: (prereq.missing || []).join('、'), acquisitionType: '' };
        const label = chainStepLabel(first);
        const how = label ? `（${label}）` : '';
        const cutoff = item.prereqChainTruncated ? '（前置链已截断，更早形态待核对）' : '';
        line += `｜需先补前置：${first.name || ''}${how}${cutoff}`;
      }
      lines.push(line);
      lines.push(`   下一步：${nextStep(item, prereq)}`);
    });
    lines.push('请帮我核对游戏内入口是否开放、按这个顺序继续，或指出需要先补的前置/模型。');
    return lines.join('\n');
  }

  return {
    ERA_SCORE,
    MODERN_ERAS,
    ACQUISITION_TYPES,
    ACQUISITION_LABELS,
    OBTAIN_STATUS_LABELS,
    OBTAIN_STATUS_SUMMARY_LABELS,
    PREREQ_FILTER_LABELS,
    PREREQ_FILTERS,
    clamp,
    normalizeName,
    coreName,
    matchesQuery,
    chainStepLabel,
    chainNodeStatus,
    prereqCategory,
    matchesPrereqFilter,
    summarizePrereq,
    buildOwnedStats,
    scoreCandidate,
    prerequisiteState,
    rankCandidates,
    nextStep,
    buildRecommendationText,
  };
});
