/* 挑战候选本地评分：与 scripts/aoqi-challenge-candidates.py 的收益/可执行性口径一致。 */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.AOQIChallengeRank = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const ERA_SCORE = { '灵初': 100, '神运': 65 };
  const ACQUISITION_TYPES = ['direct_challenge', 'evolution_challenge', 'event_evolution', 'direct_claim'];
  const ACQUISITION_LABELS = {
    direct_challenge: '直接挑战',
    evolution_challenge: '挑战进化',
    event_evolution: '活动进化',
    direct_claim: '直接领取/参与领取',
  };

  function clamp(value, low = 0, high = 100) {
    return Math.max(low, Math.min(high, value));
  }

  function round2(value) {
    return Math.round(value * 100) / 100;
  }

  function buildOwnedStats(ownedRows, powerById) {
    const stats = {
      ownedCount: 0,
      maxPower: 0,
      roleCounts: {},
      roleBestPower: {},
      attrCounts: {},
    };
    (ownedRows || []).forEach((row) => {
      if (!row) return;
      stats.ownedCount += 1;
      const id = String(row.id);
      const actual = powerById && powerById[id] != null ? Number(powerById[id]) : 0;
      const power = actual > 0 ? actual : (Number(row.power) || 0);
      stats.maxPower = Math.max(stats.maxPower, power);
      const role = String(row.role || '未知').trim() || '未知';
      const attr = String(row.attr || '未知').trim() || '未知';
      stats.roleCounts[role] = (stats.roleCounts[role] || 0) + 1;
      stats.roleBestPower[role] = Math.max(stats.roleBestPower[role] || 0, power);
      stats.attrCounts[attr] = (stats.attrCounts[attr] || 0) + 1;
    });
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
    reasons.push(roleCount === 0 ? `补缺职业 ${role}` : `职业 ${role}（已有 ${roleCount} 只）`);
    reasons.push(attrCount === 0 ? `补缺属性 ${attr}` : `属性 ${attr}（已有 ${attrCount} 只）`);
    if (power > 0) reasons.push(`图鉴战力 ${Math.round(power)}`);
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

  function rankCandidates(items, ownedStats, options) {
    const opts = options || {};
    const eras = opts.eras ? new Set(opts.eras) : null;
    const types = opts.types ? new Set(opts.types) : null;
    const owned = opts.excludeIds
      ? (opts.excludeIds instanceof Set ? opts.excludeIds : new Set(Array.from(opts.excludeIds).map(String)))
      : null;
    const out = [];
    (items || []).forEach((item) => {
      if (!item) return;
      const id = String(item.id);
      if (owned && owned.has(id)) return;
      if (eras && !eras.has(item.era)) return;
      if (types && !types.has(item.acquisitionType)) return;
      out.push(Object.assign({}, item, scoreCandidate(item, ownedStats || {})));
    });
    out.sort((a, b) => (
      b.priorityScore - a.priorityScore ||
      b.benefitScore - a.benefitScore ||
      (Number(b.power) || 0) - (Number(a.power) || 0) ||
      String(a.name || '').localeCompare(String(b.name || ''), 'zh-Hans-CN')
    ));
    return out;
  }

  function nextStep(candidate) {
    const type = candidate && candidate.acquisitionType;
    if (type === 'direct_challenge') {
      return '进游戏走「精灵图鉴 → 获得方式 → 挑战」，先确认入口仍开放。';
    }
    if (type === 'evolution_challenge') {
      return '先确认前置形态已拥有，再走「精灵图鉴 → 获得方式 → 挑战进化」入口。';
    }
    if (type === 'event_evolution') {
      return '先确认活动仍开放、前置形态已拥有，再进入对应活动进化入口。';
    }
    if (type === 'direct_claim') {
      return '先在活动页核对当前是否可领取；离线图鉴记录不等于现在能领。';
    }
    return '先在游戏内图鉴核对获取入口与条件，再决定是否挑战。';
  }

  return {
    ERA_SCORE,
    ACQUISITION_TYPES,
    ACQUISITION_LABELS,
    clamp,
    buildOwnedStats,
    scoreCandidate,
    rankCandidates,
    nextStep,
  };
});