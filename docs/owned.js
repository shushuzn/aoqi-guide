/* 我的精灵：在已登录的官方 H5 游戏页扫描账号拥有的精灵 → 导入 → 图鉴标记 / 求解器候选池导出 */
(function () {
  'use strict';

  const STORAGE_KEY = 'aoqi-guide-owned';
  const THEME_KEY = 'aoqi-guide-theme';
  const INDEX_URL = './data/spirits-index.json';
  const MODELED_URL = './data/modeled-sids.json';
  const POOL_URL = './data/challenge-pool.json';
  const CHALLENGE_FILTERS = [
    { id: 'challenge', label: '挑战优先', types: ['direct_challenge', 'evolution_challenge'] },
    { id: 'direct_challenge', label: '直接挑战', types: ['direct_challenge'] },
    { id: 'evolution_challenge', label: '挑战进化', types: ['evolution_challenge'] },
    { id: 'event_evolution', label: '活动进化', types: ['event_evolution'] },
    { id: 'direct_claim', label: '直接领取', types: ['direct_claim'] },
    { id: 'all', label: '全部可获取', types: null },
  ];
  const CHALLENGE_SORTS = [
    { id: 'benefit', label: '按收益分' },
    { id: 'priority', label: '按综合分' },
  ];
  const CHALLENGE_LOCAL_FILTERS = {
    all: '全部候选',
    stage: '仅本地可求解',
    modeled: '已有本地模型',
  };
  const CHALLENGE_STATS_SCOPES = {
    modern: '仅灵初/神运',
    all: '全部拥有',
  };
  const REC_LIMIT = 10;

  const $ = (sel, root = document) => root.querySelector(sel);
  const state = {
    index: null,        // { rows: [...], byName: Map, byBase: Map, eras: Map }
    modeled: new Set(),
    pool: null,         // 公开挑战候选池（docs/data/challenge-pool.json）
    saved: null,        // { schema, importedAt, scannedAt, pets, owned, unmatched }
    challengeFilter: 'challenge',
    challengeSort: 'benefit',
    challengeLocalFilter: 'all',
    challengeStatsScope: 'modern',
    challengePrereqFilter: 'all',
    challengeVisibleLimit: REC_LIMIT,
    challengeCopyLimit: '3',
    challengeSearch: '',
    challengeRanked: [],
    challengeView: [],
    challengeOwnedCount: 0,
    challengeFilterLabel: '',
    challengeStats: {},
    challengeOwnedSet: null,
    challengeOwnedNames: null,
    challengeOwnedRaces: null,
    challengeOwnedRows: [],
    challengePowerById: {},
    challengeTotalOwned: 0,
    challengeUnmatchedCount: 0,
    challengeTotalMaxPower: 0,
    challengeEras: ['灵初', '神运'],
    toastTimer: 0,
  };

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function showToast(msg) {
    const el = $('#ow-toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('is-on');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.remove('is-on'), 2000);
  }

  /* ---------- 主题 ---------- */
  function initTheme() {
    const root = document.documentElement;
    const toggle = $('#ow-theme-toggle');
    if (!toggle) return;
    const isDark = () => root.dataset.theme === 'dark' ||
      (!root.dataset.theme && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
    const sync = () => {
      const dark = isDark();
      const moon = toggle.querySelector('.icon-moon');
      const sun = toggle.querySelector('.icon-sun');
      if (moon) moon.hidden = dark;
      if (sun) sun.hidden = !dark;
    };
    sync();
    toggle.addEventListener('click', () => {
      root.dataset.theme = isDark() ? 'light' : 'dark';
      try { localStorage.setItem(THEME_KEY, root.dataset.theme); } catch (err) { /* ignore */ }
      sync();
    });
  }

  /* ---------- 名字匹配 ---------- */
  function normName(s) {
    return String(s || '')
      .trim()
      .replace(/\s+/g, '')
      .replace(/（/g, '(')
      .replace(/）/g, ')')
      .replace(/[•・．‧]/g, '·');
  }

  function stripEra(s) {
    return s.replace(/^\[[^\]]*\]/, '');
  }

  function levenshtein(a, b) {
    const m = a.length;
    const n = b.length;
    if (!m) return n;
    if (!n) return m;
    let prev = new Array(n + 1);
    for (let j = 0; j <= n; j += 1) prev[j] = j;
    for (let i = 1; i <= m; i += 1) {
      const cur = new Array(n + 1);
      cur[0] = i;
      for (let j = 1; j <= n; j += 1) {
        const cost = a[i - 1] === b[j - 1] ? 0 : 1;
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      }
      prev = cur;
    }
    return prev[n];
  }

  function buildIndex(data) {
    const rows = data.rows.map((r) => ({
      id: String(r[0]),
      name: r[1] || '',
      era: r[2] || '',
      attr: r[3] || '',
      role: r[5] || '',
      power: Number(r[6]) || 0,
      aliases: String(r[8] || '').split('|').map((x) => x.trim()).filter(Boolean),
    }));
    const byName = new Map();
    const byAlias = new Map();
    const bySuffixBase = new Map();
    const byEra = new Map();
    const addUnique = (map, key, id) => {
      if (!key) return;
      if (!map.has(key)) map.set(key, []);
      const arr = map.get(key);
      if (!arr.includes(id)) arr.push(id);
    };
    rows.forEach((r) => {
      const key = normName(r.name);
      addUnique(byName, key, r.id);
      const matchNames = [key];
      r.aliases.forEach((alias) => {
        const ak = normName(alias);
        if (!ak) return;
        addUnique(byAlias, ak, r.id);
        matchNames.push(ak);
      });
      matchNames.forEach((nk) => {
        const base = nk.replace(/\([^()]*\)$/, '');
        if (base && base !== nk) addUnique(bySuffixBase, base, r.id);
      });
      if (!byEra.has(r.era)) byEra.set(r.era, []);
      byEra.get(r.era).push({ id: r.id, base: stripEra(key) });
    });
    return { rows, byName, byAlias, bySuffixBase, byEra };
  }

  function eraOfName(name) {
    const m = /^\[([^\]]+)\]/.exec(normName(name));
    return m ? m[1] : '';
  }

  /* 把扫描到的精灵实例匹配到图鉴存档 id（按名字；处理 (旧) 后缀、异体字、同 Era 错字） */
  function matchPets(pets) {
    const idx = state.index;
    if (!idx) return { owned: [], unmatched: [] };
    const owned = new Set();
    const powerById = {};
    const unmatched = [];
    const cache = new Map();

    function lookup(name) {
      const key = normName(name);
      if (cache.has(key)) return cache.get(key);
      let ids = null;
      const exact = (k) => {
        if (idx.byName.has(k)) return idx.byName.get(k).slice();
        if (idx.byAlias.has(k)) return idx.byAlias.get(k).slice();
        return null;
      };
      // 1) 精确同名 / 图鉴别名（如进化链前身名）
      ids = exact(key);
      // 2) 去掉 (旧) / （旧） 后缀
      const stripped = key.replace(/\(旧\)$/, '');
      if (!ids && stripped !== key) ids = exact(stripped);
      // 3) 官方名末尾括号形态（如 不灭者·巴兰 → 不灭者·巴兰(神光)/(神暗)）
      if (!ids && idx.bySuffixBase.has(stripped)) ids = idx.bySuffixBase.get(stripped).slice();
      // 4) 同时代内，去掉 [时代] 前缀后编辑距离 ≤ 1 且唯一
      if (!ids) {
        const era = eraOfName(stripped) || '历代';
        const base = stripEra(stripped);
        const cands = (idx.byEra.get(era) || []).filter((c) => levenshtein(base, c.base) <= 1);
        if (cands.length === 1) ids = [cands[0].id];
        else if (cands.length > 1) ids = null;
      }
      cache.set(key, ids);
      return ids;
    }

    (pets || []).forEach((p) => {
      const name = String(p && p.name || '');
      const ids = lookup(name);
      if (!ids || !ids.length) {
        unmatched.push({
          raceId: Number(p && p.raceId) || 0,
          id: Number(p && p.id) || 0,
          name,
          level: Number(p && p.level) || 0,
          bag: String(p && p.bag || ''),
        });
        return;
      }
      ids.forEach((sid) => {
        owned.add(sid);
        const power = Number(p && p.power) || 0;
        if (power > (powerById[sid] || 0)) powerById[sid] = power;
      });
    });

    const ownedList = [...owned].sort((a, b) => Number(a) - Number(b));
    return { owned: ownedList, unmatched, powerById };
  }

  /* ---------- 存储 ---------- */
  function readSaved() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const data = JSON.parse(raw);
      if (!data || data.schema !== 'aoqi-owned/1' || !Array.isArray(data.pets)) return null;
      return data;
    } catch (err) {
      return null;
    }
  }

  function writeSaved(data) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
      return true;
    } catch (err) {
      return false;
    }
  }

  /* ---------- 扫描脚本（在 aoqi.100bt.com/h5 页内运行） ---------- */
  function scanOwnedInGame() {
    var A = window.AQLib;
    function fail(msg) { window.alert(msg); }
    if (!A || !A.ServiceContainer) {
      return fail('没找到游戏数据接口。\n请先在电脑浏览器打开 https://aoqi.100bt.com/h5/ 登录并进入游戏主界面，再运行本工具。');
    }
    var SC = A.ServiceContainer;
    var pets = [];
    var seen = {};
    var errs = [];
    function why(e) {
      var m = (e && e.message) || String(e || '');
      if (/myPetArr|undefined|null/i.test(m)) return '还没登录进游戏或精灵数据未加载';
      return m;
    }
    function add(p, bag) {
      if (!p) return;
      var rid = Number(p.raceId);
      var pid = Number(p.id);
      if (!rid || !pid) return;
      var key = bag + ':' + pid;
      if (seen[key]) return;
      seen[key] = 1;
      pets.push({
        raceId: rid,
        id: pid,
        name: String(p.name || ''),
        level: Number(p.level) || 0,
        power: Number(p.battlePower) || 0,
        bag: bag
      });
    }
    try {
      var pd = SC.getService('PetDataService');
      if (!pd || typeof pd.getMyPets !== 'function') throw new Error('PetDataService 未就绪');
      var pack = pd.getMyPets(0, false) || [];
      for (var i = 0; i < pack.length; i++) add(pack[i], 'pack');
    } catch (e) {
      errs.push('精灵背包：' + why(e));
    }
    var finished = false;
    function finish() {
      if (finished) return;
      finished = true;
      var packN = 0, vipN = 0;
      for (var i = 0; i < pets.length; i++) { if (pets[i].bag === 'pack') packN++; else vipN++; }
      if (!pets.length) errs.push('没有读到任何精灵：请确认已登录并进入游戏主界面（能看到地图/精灵界面）后再试');
      var out = { schema: 'aoqi-owned/1', at: new Date().toISOString(), pets: pets, errors: errs };
      var text = JSON.stringify(out, null, 1);
      var downloaded = false;
      try {
        var blob = new Blob([text], { type: 'application/json' });
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'aoqi-owned.json';
        document.body.appendChild(a);
        a.click();
        setTimeout(function () { try { URL.revokeObjectURL(a.href); a.remove(); } catch (x) {} }, 4000);
        downloaded = true;
      } catch (e2) { errs.push('触发下载失败：' + ((e2 && e2.message) || e2)); }
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text);
      } catch (e3) {}
      fail('扫描完成：精灵背包 ' + packN + ' 只，精灵仓库 ' + vipN + ' 只。\n' +
        (downloaded ? '已下载 aoqi-owned.json（同时尝试复制到剪贴板）。\n' : '') +
        '回到攻略站「我的精灵」页导入这个文件即可。' +
        (errs.length ? '\n\n注意：' + errs.join('；') : ''));
    }
    var ws = null;
    try { ws = SC.getService('PetWarehouseService'); } catch (e4) {}
    if (ws && typeof ws.viewAllPetInWarehouse === 'function') {
      var timer = setTimeout(function () { errs.push('精灵仓库：等待超时已跳过'); finish(); }, 5000);
      try {
        ws.viewAllPetInWarehouse(function (list) {
          clearTimeout(timer);
          try {
            for (var j = 0; j < (list || []).length; j++) add(list[j], 'vip');
          } catch (e5) { errs.push('精灵仓库解析：' + why(e5)); }
          finish();
        });
      } catch (e6) {
        clearTimeout(timer);
        errs.push('精灵仓库：' + why(e6));
        finish();
      }
    } else {
      finish();
    }
  }

  function setupBookmarklet() {
    const code = '(' + scanOwnedInGame.toString() + ')()';
    const link = $('#ow-bookmarklet');
    const pre = $('#ow-code');
    if (link) link.href = 'javascript:' + encodeURIComponent(code);
    if (pre) pre.textContent = code;
    const copyBtn = $('#ow-copy-code');
    if (copyBtn) {
      copyBtn.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(code);
          showToast('代码已复制，去游戏页按 F12 → Console 粘贴回车');
        } catch (err) {
          showToast('复制失败，请手动全选下面的代码复制');
        }
      });
    }
  }

  /* ---------- 导入 ---------- */
  function parseScanPayload(text) {
    let data;
    try {
      data = JSON.parse(text);
    } catch (err) {
      throw new Error('不是有效的 JSON 文件');
    }
    if (!data || typeof data !== 'object' || !Array.isArray(data.pets)) {
      throw new Error('文件里没有 pets 列表，不是本站「我的精灵」扫描导出文件');
    }
    const pets = [];
    data.pets.forEach((p) => {
      if (!p || typeof p !== 'object') return;
      const name = String(p.name || '');
      const raceId = Number(p.raceId) || 0;
      const id = Number(p.id) || 0;
      if (!name && !raceId) return;
      pets.push({
        raceId,
        id,
        name,
        level: Number(p.level) || 0,
        power: Number(p.power) || 0,
        bag: String(p.bag || ''),
      });
    });
    if (!pets.length) throw new Error('文件里的 pets 是空的，先在游戏页扫描一次');
    return { schema: 'aoqi-owned/1', at: String(data.at || ''), pets };
  }

  function applyPayload(payload) {
    const matched = matchPets(payload.pets);
    const saved = {
      schema: 'aoqi-owned/1',
      importedAt: new Date().toISOString(),
      scannedAt: payload.at || '',
      pets: payload.pets,
      owned: matched.owned,
      unmatched: matched.unmatched,
    };
    if (!writeSaved(saved)) {
      throw new Error('浏览器不允许写入本地存储，换个浏览器或关闭无痕模式再试');
    }
    state.saved = saved;
    renderResult();
    renderBookmarkletHint();
    setStatus(`已导入 ${payload.pets.length} 条精灵记录：匹配图鉴 ${matched.owned.length} 只，未匹配 ${matched.unmatched.length} 只。`, false);
    showToast(`已导入 ${payload.pets.length} 条精灵记录`);
  }

  function handleImportText(text) {
    try {
      const payload = parseScanPayload(text);
      applyPayload(payload);
      const box = $('#ow-paste');
      if (box) box.value = '';
    } catch (err) {
      showToast(err.message || '导入失败');
      setStatus(err.message || '导入失败', true);
    }
  }

  function setStatus(msg, isError) {
    const el = $('#ow-status');
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle('is-err', !!isError);
  }

  /* ---------- 渲染结果 ---------- */
  function rerunMatching() {
    const saved = state.saved;
    if (!saved || !state.index) return;
    const matched = matchPets(saved.pets);
    const changed = JSON.stringify(matched.owned) !== JSON.stringify(saved.owned) ||
      JSON.stringify(matched.unmatched) !== JSON.stringify(saved.unmatched);
    if (changed) {
      saved.owned = matched.owned;
      saved.unmatched = matched.unmatched;
      writeSaved(saved);
    }
  }

  function renderBookmarkletHint() {
    const link = $('#ow-bookmarklet');
    if (!link) return;
    link.classList.toggle('is-ready', true);
  }

  /* ---------- 挑战推荐（本机计算，不上传） ---------- */
  function challengeFilter() {
    return CHALLENGE_FILTERS.find((f) => f.id === state.challengeFilter) || CHALLENGE_FILTERS[0];
  }

  function candidateObtain(c) {
    return String(c.primaryObtain || (Array.isArray(c.obtain) ? c.obtain.join('；') : '') || '见游戏内图鉴');
  }

  function computeChallengeRanked() {
    const Rank = window.AOQIChallengeRank;
    state.challengeRanked = Rank.rankCandidates(state.pool.items, state.challengeStats, {
      eras: state.challengeEras,
      excludeIds: state.challengeOwnedSet,
      ownedNames: state.challengeOwnedNames,
      ownedRaceIds: state.challengeOwnedRaces,
      sortBy: state.challengeSort,
      types: null,
    });
  }

  function rebuildChallengeStats(shouldRender) {
    const Rank = window.AOQIChallengeRank;
    state.challengeStats = Rank.buildOwnedStats(
      state.challengeOwnedRows || [],
      state.challengePowerById || {},
      {
        statsScope: state.challengeStatsScope,
        totalOwned: state.challengeTotalOwned,
        unmatchedCount: state.challengeUnmatchedCount,
        totalMaxPower: state.challengeTotalMaxPower,
      },
    );
    state.challengeOwnedCount = state.challengeStats.ownedCount;
    computeChallengeRanked();
    if (shouldRender) renderRecommendView(false);
  }

  function renderRecommendations(saved, ownedRows) {
    const Rank = window.AOQIChallengeRank;
    if (!Rank || !state.pool || !Array.isArray(state.pool.items)) {
      state.challengeRanked = [];
      state.challengeView = [];
      renderRecommendView(true);
      return;
    }
    const matched = matchPets(saved.pets || []);
    const powerById = matched.powerById || {};
    state.challengeOwnedRows = ownedRows || [];
    state.challengePowerById = powerById;
    state.challengeTotalOwned = (saved.pets || []).length;
    state.challengeUnmatchedCount = (matched.unmatched || []).length;
    state.challengeTotalMaxPower = (saved.pets || []).reduce(
      (mx, p) => Math.max(mx, Number(p && p.power) || 0), 0,
    );
    state.challengeOwnedSet = new Set((saved.owned || []).map(String));
    state.challengeOwnedNames = new Set((ownedRows || []).map((r) => Rank.normalizeName(r && r.name)));
    state.challengeOwnedRaces = new Set((saved.pets || [])
      .map((p) => (p && p.raceId != null ? String(p.raceId) : ''))
      .filter((x) => x && x !== 'undefined' && x !== 'NaN'));
    state.challengeEras = Array.isArray(state.pool.eras) ? state.pool.eras : ['灵初', '神运'];
    state.challengeVisibleLimit = REC_LIMIT;
    rebuildChallengeStats(false);
    renderRecommendView(false);
  }

  function appendPrereqLink(parent, step, className) {
    const name = String(step && step.name || '未知前置');
    if (step && step.id) {
      const link = make('a', className || 'ow-rec-chain-link', name);
      link.href = `./spirits.html#id=${step.id}`;
      parent.appendChild(link);
    } else {
      parent.appendChild(document.createTextNode(name));
    }
  }

  function renderPrereqInfo(c, Rank) {
    const pre = c && c.prereq;
    if (!pre || !pre.applicable) return null;
    const p = make('p', 'ow-rec-prereq');
    if (!pre.known) {
      p.textContent = '前置形态暂未核对（官方进化配置未匹配，进游戏前先确认）';
      return p;
    }
    if (pre.met === false) {
      p.classList.add('is-warn');
      p.appendChild(document.createTextNode('需先补前置：'));
      const first = pre.firstMissing;
      if (first) {
        appendPrereqLink(p, first);
        const label = Rank.chainStepLabel(first);
        if (label) p.appendChild(document.createTextNode(`（${label}）`));
      } else {
        p.appendChild(document.createTextNode((pre.missing || []).join(' / ')));
      }
    } else {
      p.appendChild(document.createTextNode('前置形态已拥有'));
      if (Array.isArray(pre.chain) && pre.chain.length === 1) {
        p.appendChild(document.createTextNode('：'));
        appendPrereqLink(p, pre.chain[0]);
      }
    }
    if (Array.isArray(pre.chain) && pre.chain.length > 1) {
      const chain = make('span', 'ow-rec-chain');
      chain.appendChild(document.createTextNode(pre.met === false ? '；获取链：' : '：'));
      pre.chain.forEach((step, idx) => {
        if (idx) chain.appendChild(document.createTextNode(' → '));
        const stepEl = make('span', `ow-rec-chain-step${step.owned ? ' is-owned' : ' is-missing'}`);
        appendPrereqLink(stepEl, step);
        const label = Rank.chainStepLabel(step);
        const status = `${step.owned ? '已拥有' : '缺失'}${label ? `·${label}` : ''}`;
        stepEl.appendChild(document.createTextNode(`（${status}）`));
        chain.appendChild(stepEl);
      });
      chain.appendChild(document.createTextNode(' → 本精灵'));
      p.appendChild(chain);
    }
    if (c && c.prereqChainTruncated) {
      p.appendChild(make('span', 'ow-rec-chain-truncated', '（前置链已截断，更早形态待核对）'));
    }
    return p;
  }

  function copyRecommendation() {
    const Rank = window.AOQIChallengeRank;
    const list = state.challengeView || [];
    if (!Rank || !list.length) {
      showToast('当前没有可复制的推荐');
      return;
    }
    const sortLabel = state.challengeSort === 'priority' ? '按综合分' : '按收益分';
    const filterParts = [state.challengeFilterLabel];
    if (state.challengePrereqFilter !== 'all') {
      filterParts.push(Rank.PREREQ_FILTER_LABELS[state.challengePrereqFilter] || Rank.PREREQ_FILTER_LABELS.all);
    }
    if (state.challengeLocalFilter !== 'all') filterParts.push(CHALLENGE_LOCAL_FILTERS[state.challengeLocalFilter]);
    if (state.challengeSearch) filterParts.push(`搜索「${state.challengeSearch}」`);
    const stats = state.challengeStats || {};
    const rawLimit = String(state.challengeCopyLimit || '3');
    const limit = rawLimit === 'all' ? list.length : Math.max(1, parseInt(rawLimit, 10) || 3);
    const text = Rank.buildRecommendationText(list, {
      ownedCount: state.challengeOwnedCount,
      matchedCount: stats.matchedCount,
      unmatchedCount: stats.unmatchedCount,
      scopedCount: stats.scopedCount,
      filterLabel: filterParts.join('·'),
      sortLabel,
      statsScopeLabel: CHALLENGE_STATS_SCOPES[state.challengeStatsScope],
      limit,
    });
    copyText(text, '已复制推荐给助手');
  }

  function renderRecommendView(poolFailed) {
    const host = $('#ow-recommend');
    const filtersBox = $('#ow-rec-filters');
    const sortsBox = $('#ow-rec-sorts');
    const localFilterSel = $('#ow-rec-local-filter');
    const statsScopeSel = $('#ow-rec-stats-scope');
    const prereqFilterSel = $('#ow-rec-prereq-filter');
    const copyLimitSel = $('#ow-rec-copy-limit');
    const prereqSummaryEl = $('#ow-rec-prereq-summary');
    const searchInput = $('#ow-rec-search');
    const searchHint = $('#ow-rec-search-hint');
    const copyBtn = $('#ow-rec-copy');
    const summary = $('#ow-rec-summary');
    const topBox = $('#ow-rec-top');
    const listBox = $('#ow-rec-list');
    const emptyBox = $('#ow-rec-empty');
    if (!host || !filtersBox || !sortsBox || !summary || !topBox || !listBox || !emptyBox) return;
    filtersBox.textContent = '';
    sortsBox.textContent = '';
    topBox.textContent = '';
    listBox.textContent = '';
    state.challengeView = [];
    if (localFilterSel) localFilterSel.value = state.challengeLocalFilter;
    if (statsScopeSel) statsScopeSel.value = state.challengeStatsScope;
    if (prereqFilterSel) prereqFilterSel.value = state.challengePrereqFilter;
    if (copyLimitSel) copyLimitSel.value = String(state.challengeCopyLimit || '3');
    if (searchInput && searchInput.value.trim() !== state.challengeSearch) searchInput.value = state.challengeSearch;
    if (copyBtn) copyBtn.disabled = true;
    if (poolFailed) {
      summary.textContent = '';
      emptyBox.hidden = false;
      emptyBox.textContent = '挑战候选池未加载：请刷新页面重试；不影响下方已拥有清单与候选池导出。';
      return;
    }

    const Rank = window.AOQIChallengeRank;
    const all = state.challengeRanked || [];
    const def = challengeFilter();
    state.challengeFilterLabel = def.label;
    let list = def.types ? all.filter((c) => def.types.includes(c.acquisitionType)) : all.slice();
    if (state.challengePrereqFilter !== 'all') {
      list = list.filter((c) => Rank.matchesPrereqFilter(c, state.challengePrereqFilter));
    }
    if (state.challengeLocalFilter === 'stage') list = list.filter((c) => c.localStage);
    else if (state.challengeLocalFilter === 'modeled') list = list.filter((c) => c.localStage || c.modeled);
    if (state.challengeSearch) list = list.filter((c) => Rank.matchesQuery(c, state.challengeSearch));
    state.challengeView = list;

    CHALLENGE_FILTERS.forEach((f) => {
      const count = f.types ? all.filter((c) => f.types.includes(c.acquisitionType)).length : all.length;
      const btn = make('button', 'ow-rec-filter', `${f.label} ${count}`);
      btn.type = 'button';
      btn.setAttribute('role', 'tab');
      btn.setAttribute('aria-selected', String(def.id === f.id));
      if (def.id === f.id) btn.classList.add('is-active');
      btn.addEventListener('click', () => {
        state.challengeFilter = f.id;
        state.challengeVisibleLimit = REC_LIMIT;
        renderRecommendView(false);
      });
      filtersBox.appendChild(btn);
    });

    CHALLENGE_SORTS.forEach((s) => {
      const btn = make('button', 'ow-rec-filter', s.label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.challengeSort === s.id));
      if (state.challengeSort === s.id) btn.classList.add('is-active');
      btn.addEventListener('click', () => {
        if (state.challengeSort === s.id) return;
        state.challengeSort = s.id;
        state.challengeVisibleLimit = REC_LIMIT;
        computeChallengeRanked();
        renderRecommendView(false);
      });
      sortsBox.appendChild(btn);
    });

    const localNote = state.challengeLocalFilter === 'stage'
      ? '（仅本地可求解）'
      : (state.challengeLocalFilter === 'modeled' ? '（已有本地模型）' : '');
    const prereqLabel = Rank.PREREQ_FILTER_LABELS[state.challengePrereqFilter] || Rank.PREREQ_FILTER_LABELS.all;
    const prereqNote = state.challengePrereqFilter !== 'all' ? `（${prereqLabel}）` : '';
    const searchNote = state.challengeSearch ? `，搜索「${state.challengeSearch}」` : '';
    const scopeLabel = CHALLENGE_STATS_SCOPES[state.challengeStatsScope] || CHALLENGE_STATS_SCOPES.modern;
    const stats = state.challengeStats || {};
    const matchNote = `已拥有 ${stats.ownedCount != null ? stats.ownedCount : state.challengeOwnedCount} 只`
      + `（图鉴匹配 ${stats.matchedCount != null ? stats.matchedCount : 0} 只`
      + `，未匹配 ${stats.unmatchedCount != null ? stats.unmatchedCount : 0} 条`
      + `；职业/属性按${scopeLabel}统计，纳入 ${stats.scopedCount != null ? stats.scopedCount : 0} 只）`;
    summary.textContent = `${matchNote}；共 ${all.length} 只可获取候选，当前筛选 ${list.length} 只${prereqNote}${localNote}${searchNote}。`;
    if (prereqSummaryEl) {
      const preSummary = Rank.summarizePrereq(all);
      const byStatus = preSummary.missingByStatus || {};
      const evoCount = preSummary.known + preSummary.unknown;
      prereqSummaryEl.textContent = `前置统计：进化类 ${evoCount} 只（已满足 ${preSummary.met} / 待补 ${preSummary.missing} / 待核对 ${preSummary.unknown}）；`
        + `待补中可补 ${byStatus.available || 0} · 旧时代 ${byStatus.old_era || 0} · 已下线 ${byStatus.offline || 0}`
        + ` · 付费/商城 ${byStatus.paid || 0} · 获取方式待核对 ${byStatus.unknown || 0} · 图鉴未找到 ${byStatus.missing || 0}。`;
    }
    if (searchHint) searchHint.textContent = state.challengeSearch ? `匹配 ${list.length} 只` : '';
    if (!list.length) {
      emptyBox.hidden = false;
      if (state.challengeSearch) {
        emptyBox.textContent = `没有匹配「${state.challengeSearch}」且符合当前筛选的候选，可清空搜索或调整筛选。`;
      } else {
        emptyBox.textContent = all.length
          ? '当前筛选下没有候选，可调整前置/本地模型筛选或切换其他类型 / 「全部可获取」。'
          : '公开图鉴里暂无可供该账号评估的可获取候选（可能都已拥有，或获取方式未归类）；仍可在游戏内图鉴逐个核对。';
      }
      return;
    }
    emptyBox.hidden = true;
    emptyBox.textContent = '';
    if (copyBtn) copyBtn.disabled = false;

    const top = list[0];
    const card = make('div', 'ow-rec-topcard');
    const topMain = make('div', 'ow-rec-top-main');
    if (top.thumb) {
      const thumb = make('img', 'ow-rec-thumb');
      thumb.src = `./data/${top.thumb}`;
      thumb.alt = '';
      thumb.loading = 'lazy';
      thumb.addEventListener('error', () => thumb.remove());
      topMain.appendChild(thumb);
    }
    const topBody = make('div', 'ow-rec-top-body');
    topBody.appendChild(make('div', 'ow-rec-kicker', state.challengeSearch ? '匹配候选' : '优先看这只'));
    const headline = make('div', 'ow-rec-headline');
    const nameLink = make('a', 'ow-rec-name', top.name);
    nameLink.href = `./spirits.html#id=${top.id}`;
    headline.appendChild(nameLink);
    const mainScore = state.challengeSort === 'priority'
      ? `综合分 ${top.priorityScore}`
      : `收益分 ${top.benefitScore}`;
    headline.appendChild(make('span', 'ow-rec-score', mainScore));
    topBody.appendChild(headline);

    const tags = make('div', 'ow-rec-tags');
    [top.era, top.role, top.attr, Rank.ACQUISITION_LABELS[top.acquisitionType] || ''].forEach((t, i) => {
      if (t) tags.appendChild(make('span', `ow-rec-tag${i === 3 ? ' is-type' : ''}`, t));
    });
    topBody.appendChild(tags);
    topBody.appendChild(make('p', 'ow-rec-obtain', `获取方式：${candidateObtain(top)}`));
    const preNode = renderPrereqInfo(top, Rank);
    if (preNode) topBody.appendChild(preNode);

    const reasons = make('div', 'ow-rec-reasons');
    (top.reasons || []).forEach((r) => reasons.appendChild(make('span', 'ow-rec-reason', r)));
    topBody.appendChild(reasons);
    topBody.appendChild(make('p', 'ow-rec-step', `下一步：${Rank.nextStep(top, top.prereq)}`));

    const foot = make('div', 'ow-rec-card-foot');
    const detail = make('a', 'btn', '打开图鉴详情 →');
    detail.href = `./spirits.html#id=${top.id}`;
    foot.appendChild(detail);
    const altScore = state.challengeSort === 'priority'
      ? `收益分 ${top.benefitScore}`
      : `综合分 ${top.priorityScore}`;
    foot.appendChild(make('span', 'ow-rec-score-note', `${altScore} · 本地可执行分 ${top.readinessScore}`));
    topBody.appendChild(foot);
    topMain.appendChild(topBody);
    card.appendChild(topMain);
    topBox.appendChild(card);

    const visible = list.slice(0, state.challengeVisibleLimit);
    visible.forEach((c, idx) => {
      const li = make('li', 'ow-rec-row');
      li.appendChild(make('span', 'ow-rec-rank', String(idx + 1)));
      if (c.thumb) {
        const thumb = make('img', 'ow-rec-row-thumb');
        thumb.src = `./data/${c.thumb}`;
        thumb.alt = '';
        thumb.loading = 'lazy';
        thumb.addEventListener('error', () => thumb.remove());
        li.appendChild(thumb);
      }
      const info = make('div', 'ow-rec-info');
      const head = make('div', 'ow-rec-row-head');
      const link = make('a', 'ow-rec-row-name', c.name);
      link.href = `./spirits.html#id=${c.id}`;
      head.appendChild(link);
      head.appendChild(make('span', 'ow-rec-row-score', `收益 ${c.benefitScore} · 综合 ${c.priorityScore}`));
      info.appendChild(head);
      const rowTags = make('div', 'ow-rec-row-tags');
      const tagTexts = [
        Rank.ACQUISITION_LABELS[c.acquisitionType] || '',
        `${c.era} · ${c.role} · ${c.attr}`,
        c.localStage ? '本地关卡已建模' : (c.modeled ? '仅有技能模型' : '无本地模型'),
      ];
      const pre = c.prereq;
      let preTag = '';
      if (pre && pre.applicable) {
        if (pre.known && pre.met === false) preTag = '需补前置';
        else if (pre.known && pre.met === true) preTag = '前置已拥有';
        else preTag = '前置待核对';
      }
      tagTexts.forEach((t) => {
        if (t) rowTags.appendChild(make('span', 'ow-rec-mini-tag', t));
      });
      if (preTag) {
        const warn = pre && pre.known && pre.met === false;
        rowTags.appendChild(make('span', `ow-rec-mini-tag${warn ? ' is-warn' : ''}`, preTag));
      }
      info.appendChild(rowTags);
      info.appendChild(make('div', 'ow-rec-row-reasons', (c.reasons || []).slice(0, 4).join(' · ')));
      li.appendChild(info);
      listBox.appendChild(li);
    });
    if (list.length > visible.length) {
      const more = make('li', 'ow-rec-more');
      const moreBtn = make('button', 'btn ow-rec-more-btn', `显示更多（剩余 ${list.length - visible.length} 只）`);
      moreBtn.type = 'button';
      moreBtn.addEventListener('click', () => {
        state.challengeVisibleLimit += REC_LIMIT;
        renderRecommendView(false);
      });
      more.appendChild(moreBtn);
      listBox.appendChild(more);
    } else if (state.challengeVisibleLimit > REC_LIMIT && list.length > REC_LIMIT) {
      const more = make('li', 'ow-rec-more');
      const lessBtn = make('button', 'btn ow-rec-more-btn', '收起列表');
      lessBtn.type = 'button';
      lessBtn.addEventListener('click', () => {
        state.challengeVisibleLimit = REC_LIMIT;
        renderRecommendView(false);
      });
      more.appendChild(lessBtn);
      listBox.appendChild(more);
    }
  }

  function downloadJson(filename, data) {
    try {
      const blob = new Blob([JSON.stringify(data, null, 1) + '\n'], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { try { URL.revokeObjectURL(a.href); a.remove(); } catch (err) { /* ignore */ } }, 3000);
    } catch (err) {
      showToast('下载失败，请换浏览器重试');
    }
  }

  async function copyText(text, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(okMsg || '已复制');
    } catch (err) {
      showToast('复制失败，请手动复制');
    }
  }

  function renderResult() {
    const host = $('#ow-result');
    const empty = $('#ow-empty');
    const saved = state.saved;
    if (!saved) {
      if (host) host.hidden = true;
      if (empty) empty.hidden = false;
      return;
    }
    if (host) host.hidden = false;
    if (empty) empty.hidden = true;

    const pets = saved.pets || [];
    const packCount = pets.filter((p) => p.bag === 'pack').length;
    const vipCount = pets.length - packCount;
    const owned = saved.owned || [];
    const unmatched = saved.unmatched || [];
    const modeledOwned = owned.filter((sid) => state.modeled.has(sid));
    const ownedSet = new Set(owned);
    // 按图鉴顺序列出已拥有的精灵
    const ownedRows = state.index ? state.index.rows.filter((r) => ownedSet.has(r.id)) : [];
    const ownedByEra = new Map();
    ownedRows.forEach((r) => {
      const k = r.era || '其他';
      if (!ownedByEra.has(k)) ownedByEra.set(k, []);
      ownedByEra.get(k).push(r);
    });

    const stats = $('#ow-stats');
    stats.textContent = '';
    const items = [
      [String(pets.length), `条拥有记录（背包 ${packCount} · 仓库 ${vipCount}）`],
      [String(owned.length), '只匹配到图鉴'],
      [String(unmatched.length), '只未匹配图鉴'],
      [String(modeledOwned.length), '只已建模可进求解器'],
    ];
    items.forEach(([num, label]) => {
      const box = make('div', 'ow-stat');
      box.appendChild(make('b', '', num));
      box.appendChild(make('span', '', label));
      stats.appendChild(box);
    });

    const scanAt = $('#ow-scan-at');
    if (scanAt) {
      const parts = [];
      if (saved.scannedAt) {
        try { parts.push('扫描于 ' + new Date(saved.scannedAt).toLocaleString('zh-CN')); } catch (err) { /* ignore */ }
      }
      parts.push('导入于 ' + new Date(saved.importedAt).toLocaleString('zh-CN'));
      scanAt.textContent = parts.join(' · ');
    }

    renderRecommendations(saved, ownedRows);

    const unmatchedBox = $('#ow-unmatched');
    unmatchedBox.textContent = '';
    if (unmatched.length) {
      unmatchedBox.hidden = false;
      const summary = make('summary', 'ow-unmatched-summary', `未匹配到图鉴的 ${unmatched.length} 条（可能是新精灵 / 图鉴未收录 / 改名）`);
      unmatchedBox.appendChild(summary);
      const list = make('ul', 'ow-unmatched-list');
      unmatched.forEach((u) => {
        const li = make('li');
        li.appendChild(make('b', '', u.name || '（无名字）'));
        li.appendChild(make('span', 'ow-muted', ` · raceId ${u.raceId} · ${u.bag === 'vip' ? '仓库' : '背包'}${u.level ? ` · Lv.${u.level}` : ''}`));
        list.appendChild(li);
      });
      unmatchedBox.appendChild(list);
    } else {
      unmatchedBox.hidden = true;
      unmatchedBox.textContent = '';
    }

    const ownedBox = $('#ow-owned-list');
    ownedBox.textContent = '';
    const eraOrder = ['灵初', '神运', '星迹', '炫彩', '历代', '其他'];
    [...ownedByEra.keys()].sort((a, b) => {
      const ia = eraOrder.indexOf(a);
      const ib = eraOrder.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b, 'zh-Hans-CN');
    }).forEach((era) => {
      const group = make('details', 'ow-owned-group');
      group.open = era === '灵初';
      group.appendChild(make('summary', '', `${era}（${ownedByEra.get(era).length} 只）`));
      const wrap = make('div', 'ow-owned-chips');
      ownedByEra.get(era).forEach((r) => {
        const a = make('a', 'ow-owned-chip', r.name);
        a.href = `./spirits.html#id=${r.id}`;
        if (!state.modeled.has(r.id)) a.classList.add('is-unmodeled');
        a.title = state.modeled.has(r.id) ? '已建模，可进求解器' : '尚未建模，求解器暂不可用';
        wrap.appendChild(a);
      });
      group.appendChild(wrap);
      ownedBox.appendChild(group);
    });
  }

  function downloadOwned() {
    const saved = state.saved;
    if (!saved) return;
    downloadJson('aoqi-owned.json', {
      schema: 'aoqi-owned/1',
      importedAt: saved.importedAt,
      scannedAt: saved.scannedAt || '',
      owned: saved.owned || [],
      pets: saved.pets || [],
      unmatched: saved.unmatched || [],
    });
    showToast('已下载已拥有清单 aoqi-owned.json');
  }

  function downloadPool() {
    const saved = state.saved;
    if (!saved) return;
    const pool = (saved.owned || []).filter((sid) => state.modeled.has(sid));
    if (!pool.length) {
      showToast('没有已建模的已拥有精灵，暂不能生成求解器候选池');
      return;
    }
    downloadJson('aoqi-own-pool.json', {
      schema: 'aoqi-own-pool/1',
      updatedAt: new Date().toISOString(),
      own_pool: pool,
    });
    showToast(`已下载求解器候选池（${pool.length} 只已建模）`);
  }

  function copyPoolText() {
    const saved = state.saved;
    if (!saved) return;
    const pool = (saved.owned || []).filter((sid) => state.modeled.has(sid));
    if (!pool.length) {
      showToast('没有已建模的已拥有精灵');
      return;
    }
    copyText(pool.join(','), '已复制已建模精灵 id，可直接接在 --own 后面');
  }

  function clearSaved() {
    state.saved = null;
    try { localStorage.removeItem(STORAGE_KEY); } catch (err) { /* ignore */ }
    renderResult();
    setStatus('已清空本机保存的拥有清单。', false);
  }

  /* ---------- 事件 ---------- */
  function bindEvents() {
    const pick = $('#ow-pick');
    const fileInput = $('#ow-file');
    const drop = $('#ow-drop');
    if (pick && fileInput) {
      pick.addEventListener('click', () => fileInput.click());
      fileInput.addEventListener('change', () => {
        const f = fileInput.files && fileInput.files[0];
        if (!f) return;
        f.text().then(handleImportText).catch(() => showToast('读取文件失败'));
        fileInput.value = '';
      });
    }
    if (drop) {
      ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => {
        e.preventDefault();
        drop.classList.add('is-drag');
      }));
      ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => {
        e.preventDefault();
        drop.classList.remove('is-drag');
      }));
      drop.addEventListener('drop', (e) => {
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f) f.text().then(handleImportText).catch(() => showToast('读取文件失败'));
      });
    }
    const importBtn = $('#ow-import');
    if (importBtn) {
      importBtn.addEventListener('click', () => {
        const box = $('#ow-paste');
        const text = box ? box.value.trim() : '';
        if (!text) {
          showToast('先粘贴扫描得到的 aoqi-owned.json 内容');
          return;
        }
        handleImportText(text);
      });
    }
    const dlOwned = $('#ow-dl-owned');
    if (dlOwned) dlOwned.addEventListener('click', downloadOwned);
    const dlPool = $('#ow-dl-pool');
    if (dlPool) dlPool.addEventListener('click', downloadPool);
    const copyPool = $('#ow-copy-pool');
    if (copyPool) copyPool.addEventListener('click', copyPoolText);
    const copyRec = $('#ow-rec-copy');
    if (copyRec) copyRec.addEventListener('click', copyRecommendation);
    const localFilterSel = $('#ow-rec-local-filter');
    if (localFilterSel) {
      localFilterSel.addEventListener('change', () => {
        state.challengeLocalFilter = CHALLENGE_LOCAL_FILTERS[localFilterSel.value] ? localFilterSel.value : 'all';
        state.challengeVisibleLimit = REC_LIMIT;
        renderRecommendView(false);
      });
    }
    const prereqFilterSel = $('#ow-rec-prereq-filter');
    if (prereqFilterSel) {
      prereqFilterSel.addEventListener('change', () => {
        const value = prereqFilterSel.value;
        state.challengePrereqFilter = (window.AOQIChallengeRank && window.AOQIChallengeRank.PREREQ_FILTERS.includes(value))
          ? value : 'all';
        state.challengeVisibleLimit = REC_LIMIT;
        renderRecommendView(false);
      });
    }
    const copyLimitSel = $('#ow-rec-copy-limit');
    if (copyLimitSel) {
      copyLimitSel.addEventListener('change', () => {
        const value = copyLimitSel.value;
        state.challengeCopyLimit = (value === 'all' || ['3', '5', '10'].includes(value)) ? value : '3';
      });
    }
    const statsScopeSel = $('#ow-rec-stats-scope');
    if (statsScopeSel) {
      statsScopeSel.addEventListener('change', () => {
        state.challengeStatsScope = statsScopeSel.value === 'all' ? 'all' : 'modern';
        rebuildChallengeStats(true);
      });
    }
    const searchInput = $('#ow-rec-search');
    if (searchInput) {
      searchInput.addEventListener('input', () => {
        state.challengeSearch = searchInput.value.trim();
        state.challengeVisibleLimit = REC_LIMIT;
        renderRecommendView(false);
      });
    }
    const clear = $('#ow-clear');
    if (clear) clear.addEventListener('click', clearSaved);
    const link = $('#ow-bookmarklet');
    if (link) {
      link.addEventListener('click', (e) => {
        e.preventDefault();
        showToast('把「扫描拥有的精灵」拖到书签栏；打开官方 H5 游戏登录后再点书签');
      });
    }
  }

  async function init() {
    initTheme();
    setupBookmarklet();
    bindEvents();

    try {
      const [idxRes, modelRes, poolRes] = await Promise.all([
        fetch(INDEX_URL),
        fetch(MODELED_URL).catch(() => null),
        fetch(POOL_URL).catch(() => null),
      ]);
      if (!idxRes.ok) throw new Error(`HTTP ${idxRes.status}`);
      state.index = buildIndex(await idxRes.json());
      if (modelRes && modelRes.ok) {
        const m = await modelRes.json();
        state.modeled = new Set((m.ids || []).map(String));
      }
      if (poolRes && poolRes.ok) {
        try {
          const pool = await poolRes.json();
          if (pool && pool.schema === 'aoqi-challenge-pool/4' && Array.isArray(pool.items)) {
            const nodes = pool.prereqNodes && typeof pool.prereqNodes === 'object' ? pool.prereqNodes : {};
            pool.items = pool.items.map((item) => {
              if (!item || !Array.isArray(item.prereqChain)) return item;
              const chain = item.prereqChain
                .map((ref) => (typeof ref === 'string' ? nodes[ref] : ref))
                .filter((x) => x && typeof x === 'object');
              return Object.assign({}, item, { prereqChain: chain });
            });
            state.pool = pool;
          }
        } catch (err) { /* 候选池异常不影响清单展示 */ }
      }
    } catch (err) {
      setStatus('图鉴索引加载失败：请刷新重试。', true);
    }

    state.saved = readSaved();
    if (state.saved) {
      rerunMatching();
      renderResult();
    } else {
      renderResult();
    }
    renderBookmarkletHint();
    setStatus(state.saved ? '已读取本机保存的拥有清单。' : '还没有导入清单：先按上面三步扫描，再回来导入。', false);
    if (state.saved && window.location && window.location.hash === '#ow-recommend') {
      const rec = $('#ow-recommend');
      if (rec) setTimeout(() => rec.scrollIntoView({ block: 'start' }), 50);
    }
  }

  init();
})();