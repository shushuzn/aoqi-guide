/* 奥奇传说页游 · 精灵图鉴（官网全量存档） */
(function () {
  'use strict';

  const INDEX_URL = './data/spirits-index.json';
  const BUCKET_URL = (b) => `./data/spirits/${b}.json`;
  const EXTRA_URL = './data/spirits/api-extra.json';
  const THEME_KEY = 'aoqi-guide-theme';
  const OWNED_KEY = 'aoqi-guide-owned';
  const PAGE_SIZE = 60;
  const BUCKET_SIZE = 2500;
  const THUMB_RETRY = 2;     // GitHub Pages 短时间并发小图偶发 503：头图失败延迟重试次数

  const $ = (sel, root = document) => root.querySelector(sel);
  const state = {
    rows: [],
    filtered: [],
    shown: 0,
    era: 'all',
    attr: '',
    role: '',
    sort: 'power',
    query: '',
    buckets: new Map(),
    loading: false,
    owned: new Set(),
    ownedOnly: false,
  };
  let toastTimer = 0;

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function normalize(text) {
    return String(text || '').toLowerCase().replace(/\s+/g, '');
  }

  function fmtPower(n) {
    const num = Number(n) || 0;
    return num ? num.toLocaleString('en-US') : '—';
  }

  /* 官网图床（七牛）支持图片处理参数，详情缩略图用 320×300 省流量；失败时回退原图 */
  function thumbUrl(url) {
    if (!url) return '';
    return `${url}${url.includes('?') ? '&' : '?'}imageMogr2/thumbnail/320x300!`;
  }

  /* 技能名常带换行副标题：如「龙皇绝刃\n（超物攻）」「刚毅之梦·炼金\n契约特效」 */
  function splitSkillName(sk) {
    const lines = String(sk.name || '').split(/\n+/).map((s) => s.trim()).filter(Boolean);
    const main = lines.shift() || String(sk.name || '').trim();
    let sub = String(sk.type || '').trim();
    if (lines.length) {
      const extra = lines.join(' ');
      const m = /^[（(]\s*(.+?)\s*[）)]$/.exec(extra);
      sub = sub || (m ? `（${m[1]}）` : extra);
    }
    if (sub && !/^[（(]/.test(sub)) sub = `（${sub}）`;
    return { main, sub };
  }

  function showToast(msg) {
    const el = $('#sp-toast');
    el.textContent = msg;
    el.classList.add('is-on');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('is-on'), 1800);
  }

  /* ---------- 主题 ---------- */
  function initTheme() {
    const root = document.documentElement;
    let saved = null;
    try { saved = localStorage.getItem(THEME_KEY); } catch (err) { /* ignore */ }
    if (saved === 'light' || saved === 'dark') root.dataset.theme = saved;

    const toggle = $('#sp-theme-toggle');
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

  /* ---------- 索引 ---------- */
  async function loadIndex() {
    const res = await fetch(INDEX_URL);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.rows = data.rows.map((r) => ({
      id: String(r[0]),
      name: r[1],
      era: r[2] || '',
      attr: r[3] || '',
      godAttr: r[4] || '',
      role: r[5] || '',
      power: Number(r[6]) || 0,
      release: r[7] || '',
      aliases: r[8] || '',
    }));
    state.indexMeta = data;
    return data;
  }

  /* ---------- 我拥有的精灵（「我的精灵」页导入后存在本机 localStorage） ---------- */
  function loadOwned() {
    state.owned = new Set();
    try {
      const raw = localStorage.getItem(OWNED_KEY);
      if (raw) {
        const data = JSON.parse(raw);
        if (data && data.schema === 'aoqi-owned/1' && Array.isArray(data.owned)) {
          data.owned.forEach((sid) => state.owned.add(String(sid)));
        }
      }
    } catch (err) { /* ignore */ }
    const count = $('#sp-owned-count');
    if (count) count.textContent = state.owned.size ? `（${state.owned.size}）` : '（未导入）';
  }

  function countBy(field) {
    const map = new Map();
    state.rows.forEach((r) => {
      const k = r[field];
      if (!k) return;
      map.set(k, (map.get(k) || 0) + 1);
    });
    return [...map.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh-Hans-CN'));
  }

  function renderStats() {
    const host = $('#sp-stats');
    host.textContent = '';
    const m = state.indexMeta;
    const eraCount = (e) => state.rows.filter((r) => r.era === e).length;
    const items = [
      [m.count.toLocaleString('en-US'), '只精灵（图鉴页存档）'],
      [eraCount('灵初').toLocaleString('en-US'), '只灵初时代'],
      [eraCount('神运').toLocaleString('en-US'), '只神运时代'],
      [eraCount('星迹').toLocaleString('en-US'), '只星迹时代'],
      [(m.withStats || 0).toLocaleString('en-US'), '只有职业 / 战力数据'],
      [String(m.extraCount || 0), '条官方接口额外记录'],
    ];
    items.forEach(([num, label]) => {
      const box = make('div', 'sp-stat');
      box.appendChild(make('b', '', num));
      box.appendChild(make('span', '', label));
      host.appendChild(box);
    });
  }

  function renderEraTabs() {
    const host = $('#sp-era-tabs');
    host.textContent = '';
    const eraOrder = ['灵初', '神运', '星迹', '炫彩', '历代'];
    const counts = new Map(countBy('era'));
    const tabs = [{ id: 'all', name: '全部', count: state.rows.length }];
    eraOrder.forEach((e) => tabs.push({ id: e, name: e, count: counts.get(e) || 0 }));
    tabs.forEach((t) => {
      const btn = make('button', 'tab');
      btn.type = 'button';
      btn.setAttribute('role', 'tab');
      btn.dataset.era = t.id;
      btn.setAttribute('aria-selected', String(state.era === t.id));
      btn.appendChild(document.createTextNode(t.name));
      btn.appendChild(make('span', 'tab-count', String(t.count)));
      btn.addEventListener('click', () => {
        state.era = t.id;
        host.querySelectorAll('.tab').forEach((el) => {
          el.setAttribute('aria-selected', String(el.dataset.era === state.era));
        });
        applyFilters();
      });
      host.appendChild(btn);
    });
  }

  function fillSelect(select, entries, labelAll) {
    select.textContent = '';
    select.appendChild(new Option(labelAll, ''));
    entries.forEach(([name, count]) => {
      select.appendChild(new Option(`${name}（${count}）`, name));
    });
  }

  /* ---------- 筛选 / 列表 ---------- */
  function applyFilters() {
    const q = normalize(state.query);
    let list = state.rows.filter((r) => {
      if (state.era !== 'all' && r.era !== state.era) return false;
      if (state.ownedOnly && !state.owned.has(r.id)) return false;
      if (state.attr && r.attr !== state.attr) return false;
      if (state.role && r.role !== state.role) return false;
      if (q) {
        const hay = normalize(`${r.name}${r.aliases}${r.attr}${r.godAttr}${r.role}${r.release}`);
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const byPower = (a, b) => (b.power || 0) - (a.power || 0);
    if (state.sort === 'power') list.sort((a, b) => byPower(a, b) || b.id.localeCompare(a.id));
    else if (state.sort === 'release') list.sort((a, b) => (b.release || '').localeCompare(a.release || '') || b.id.localeCompare(a.id));
    else if (state.sort === 'id') list.sort((a, b) => Number(b.id) - Number(a.id));
    else if (state.sort === 'name') list.sort((a, b) => a.name.localeCompare(b.name, 'zh-Hans-CN'));

    state.filtered = list;
    state.shown = 0;
    $('#sp-grid').textContent = '';
    $('#sp-empty').hidden = list.length > 0;
    renderNext();
  }

  function renderNext() {
    const grid = $('#sp-grid');
    const frag = document.createDocumentFragment();
    const end = Math.min(state.shown + PAGE_SIZE, state.filtered.length);
    for (let i = state.shown; i < end; i += 1) {
      frag.appendChild(buildCard(state.filtered[i]));
    }
    grid.appendChild(frag);
    state.shown = end;

    const more = $('#sp-more');
    const rest = state.filtered.length - state.shown;
    more.hidden = rest <= 0;
    if (rest > 0) more.textContent = `加载更多（还有 ${rest} 只）`;

    const meta = $('#sp-meta');
    meta.textContent = state.filtered.length
      ? `命中 ${state.filtered.length} 只 / 共 ${state.rows.length} 只，已显示 ${state.shown} 只`
      : `共 ${state.rows.length} 只，无命中`;
  }

  /* 本库存档的官方头图（140×130 WebP）：docs/data/thumbs/<桶>/<id>.webp */
  function localThumbUrl(id) {
    return `./data/thumbs/${Math.floor(Number(id) / BUCKET_SIZE)}/${id}.webp`;
  }

  function buildCard(r) {
    const btn = make('button', 'sp-card');
    btn.type = 'button';
    btn.dataset.id = r.id;

    const thumb = document.createElement('img');
    thumb.className = 'sp-card-thumb';
    thumb.width = 52;
    thumb.height = 48;
    thumb.loading = 'lazy';
    thumb.decoding = 'async';
    thumb.alt = '';
    thumb.src = localThumbUrl(r.id);
    let thumbTries = 0;
    thumb.addEventListener('error', () => {
      if (thumbTries < THUMB_RETRY) {
        thumbTries += 1;
        const base = localThumbUrl(r.id);
        setTimeout(() => { thumb.src = `${base}?r=${thumbTries}`; }, 800 * thumbTries);
      } else {
        thumb.remove();
      }
    });
    btn.appendChild(thumb);

    const body = make('span', 'sp-card-body');
    body.appendChild(make('h3', 'sp-card-name', r.name));

    const row = make('div', 'sp-card-row');
    if (state.owned.has(r.id)) {
      btn.classList.add('is-owned');
      row.appendChild(make('span', 'sp-chip sp-owned-badge', '已拥有'));
    }
    if (r.era && r.era !== '历代') {
      row.appendChild(make('span', 'sp-chip ' + (r.era === '灵初' ? 'sp-chip-lingchu' : 'sp-chip-era'), r.era));
    }
    if (r.attr) row.appendChild(make('span', 'sp-chip', r.attr));
    if (r.godAttr && r.godAttr !== r.attr) row.appendChild(make('span', 'sp-chip', r.godAttr));
    if (r.role) row.appendChild(make('span', 'sp-chip', r.role));

    const power = make('span', 'sp-card-power');
    power.appendChild(document.createTextNode('战力 '));
    power.appendChild(make('b', '', r.power ? fmtPower(r.power) : '—'));
    row.appendChild(power);
    body.appendChild(row);
    btn.appendChild(body);

    btn.addEventListener('click', () => openDetail(r.id));
    return btn;
  }

  /* ---------- 详情 ---------- */
  function bucketOf(id) {
    return Math.floor(Number(id) / BUCKET_SIZE);
  }

  function getBucket(b) {
    if (!state.buckets.has(b)) {
      state.buckets.set(
        b,
        fetch(BUCKET_URL(b))
          .then((res) => {
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.json();
          })
          .then((data) => {
            const map = new Map();
            (data.items || []).forEach((it) => map.set(String(it.id), it));
            return map;
          })
          .catch((err) => {
            state.buckets.delete(b);
            throw err;
          })
      );
    }
    return state.buckets.get(b);
  }

  async function openDetail(id) {
    const dialog = $('#sp-dialog');
    const title = $('#sp-dialog-title');
    const tags = $('#sp-dialog-tags');
    const body = $('#sp-dialog-body');
    title.textContent = '加载中…';
    tags.textContent = '';
    body.textContent = '';
    body.appendChild(make('p', 'sp-loading', '正在读取存档…'));
    if (!dialog.open) dialog.showModal();
    try {
      history.replaceState(null, '', `#id=${id}`);
    } catch (err) { /* ignore */ }

    try {
      const map = await getBucket(bucketOf(id));
      const rec = map.get(String(id));
      if (!rec) throw new Error('not found');
      renderDetail(rec);
    } catch (err) {
      title.textContent = '读取失败';
      body.textContent = '';
      const p = make('p', 'sp-loading sp-err', '该精灵的存档读取失败，请稍后再试。');
      body.appendChild(p);
    }
  }

  function factBox(label, value) {
    const box = make('div', 'sp-fact');
    box.appendChild(document.createTextNode(label));
    box.appendChild(make('b', '', value));
    return box;
  }

  function renderDetail(rec) {
    const title = $('#sp-dialog-title');
    const tags = $('#sp-dialog-tags');
    const body = $('#sp-dialog-body');
    title.textContent = rec.name;
    tags.textContent = '';
    body.textContent = '';
    const evoPath = Array.isArray(rec.evoPath)
      ? rec.evoPath.map((n) => String(n || '').trim()).filter(Boolean)
      : [];
    const obtain = Array.isArray(rec.obtain)
      ? rec.obtain.map((n) => String(n || '').trim()).filter(Boolean)
      : [];

    ['era', 'attr', 'godAttr', 'role'].forEach((k) => {
      if (rec[k]) tags.appendChild(make('span', 'tag', rec[k]));
    });
    if (state.owned.has(String(rec.id))) {
      tags.appendChild(make('span', 'tag sp-owned-badge', '已拥有'));
    }
    const evoKeys = new Set(evoPath.map((n) => normalize(n)));
    const otherAliases = (Array.isArray(rec.aliases) ? rec.aliases : [])
      .map((n) => String(n || '').trim())
      .filter((n) => n && !evoKeys.has(normalize(n)));
    if (otherAliases.length) {
      tags.appendChild(make('span', 'tag', `其他名称：${otherAliases.join(' / ')}`));
    }

    const top = make('div', 'sp-detail-top');
    if (rec.thumb || rec.img) {
      const img = document.createElement('img');
      img.className = 'sp-portrait';
      img.src = rec.thumb ? `./data/${rec.thumb}` : thumbUrl(rec.img);
      img.alt = rec.name;
      img.loading = 'lazy';
      img.decoding = 'async';
      if (!rec.thumb) img.referrerPolicy = 'no-referrer';
      /* 本地存档头图失败 → 先延迟重试（GitHub Pages 偶发 503）→ 回退官网图床缩略图 → 再失败隐藏 */
      let thumbTries = 0;
      img.addEventListener('error', () => {
        const step = img.dataset.fallback || '0';
        if (step === '0' && rec.thumb && thumbTries < THUMB_RETRY) {
          thumbTries += 1;
          setTimeout(() => { img.src = `./data/${rec.thumb}?r=${thumbTries}`; }, 800 * thumbTries);
          return;
        }
        if (step === '0' && rec.thumb && rec.img) {
          img.dataset.fallback = '1';
          img.referrerPolicy = 'no-referrer';
          img.src = thumbUrl(rec.img);
        } else if (step !== '2') {
          img.dataset.fallback = '2';
          img.hidden = true;
        }
      });
      top.appendChild(img);
    }
    const facts = make('div', 'sp-detail-facts');
    const grid = make('div', 'sp-fact-grid');
    grid.appendChild(factBox('极限战力', fmtPower(rec.power)));
    grid.appendChild(factBox('职业', rec.role || '—'));
    grid.appendChild(factBox('属性', rec.attr || '—'));
    if (rec.godAttr) grid.appendChild(factBox('神属性', rec.godAttr));
    grid.appendChild(factBox('上线时间', rec.release || '—'));
    grid.appendChild(factBox('图鉴编号', rec.id));
    facts.appendChild(grid);

    const links = make('p', 'sp-links');
    const official = make('a', '', '官网图鉴页 ↗');
    official.href = rec.url;
    official.target = '_blank';
    official.rel = 'noopener noreferrer';
    links.appendChild(official);
    const jsonLink = make('a', '', '存档 JSON ↗');
    jsonLink.href = `https://github.com/shushuzn/aoqi-guide/blob/main/docs/data/spirits/${bucketOf(rec.id)}.json`;
    jsonLink.target = '_blank';
    jsonLink.rel = 'noopener noreferrer';
    links.appendChild(jsonLink);
    facts.appendChild(links);
    top.appendChild(facts);
    body.appendChild(top);

    if (evoPath.length > 1) {
      const block = make('section', 'sp-block sp-evo-block');
      block.appendChild(make('h3', 'sp-block-title', '进化路径'));
      const list = make('div', 'sp-evo-path');
      list.setAttribute('role', 'list');
      let currentIdx = evoPath.findIndex((n) => normalize(n) === normalize(rec.name));
      if (currentIdx < 0) currentIdx = evoPath.length - 1;
      evoPath.forEach((name, idx) => {
        if (idx) {
          const arrow = make('span', 'sp-evo-arrow', '→');
          arrow.setAttribute('aria-hidden', 'true');
          list.appendChild(arrow);
        }
        const current = idx === currentIdx;
        const step = make('div', `sp-evo-step${current ? ' is-current' : ''}`);
        step.setAttribute('role', 'listitem');
        step.appendChild(make('span', 'sp-evo-num', String(idx + 1)));
        step.appendChild(make('span', 'sp-evo-name', name));
        if (current) {
          step.setAttribute('aria-current', 'true');
          step.appendChild(make('span', 'sp-evo-current', '当前'));
        }
        list.appendChild(step);
      });
      block.appendChild(list);
      const evoNote = rec.evoSource === 'h5'
        ? '按游戏内精灵进化链配置顺序整理，当前形态高亮。'
        : '按官方图鉴页标题的进化链整理；官网把整条进化链合并为这一条图鉴记录。';
      block.appendChild(make('p', 'sp-text sp-muted sp-evo-note', evoNote));
      body.appendChild(block);
    }

    if (obtain.length) {
      const block = make('section', 'sp-block sp-obtain-block');
      block.appendChild(make('h3', 'sp-block-title', '获取方式'));
      if (obtain.length === 1) {
        block.appendChild(make('p', 'sp-text sp-obtain-text', obtain[0]));
      } else {
        const list = make('ul', 'sp-obtain-list');
        obtain.forEach((text) => list.appendChild(make('li', '', text)));
        block.appendChild(list);
      }
      block.appendChild(make('p', 'sp-text sp-muted sp-obtain-note', '来自游戏内精灵图鉴记录；标注「活动已下线」的为历史途径。'));
      body.appendChild(block);
    }

    if (rec.stats) {
      const s = rec.stats;
      const block = make('section', 'sp-block');
      block.appendChild(make('h3', 'sp-block-title', '极限属性（官方数值接口）'));
      const kv = make('dl', 'sp-kv');
      [
        ['生命', s.life],
        ['超物攻', s.pa],
        ['超物防', s.pd],
        ['超魔攻', s.ma],
        ['超魔防', s.md],
        ['速度', s.speed],
      ].forEach(([label, v]) => {
        if (!v) return;
        kv.appendChild(make('dt', '', label));
        kv.appendChild(make('dd', '', fmtPower(v)));
      });
      block.appendChild(kv);
      body.appendChild(block);
    }

    if (Array.isArray(rec.skills) && rec.skills.length) {
      const block = make('section', 'sp-block');
      const placeholder = rec.skills.length === 1 && String(rec.skills[0].name || '').trim() === '敬请期待！';
      block.appendChild(make('h3', 'sp-block-title', `技能表（${rec.skills.length}）`));
      if (placeholder) {
        block.appendChild(make('p', 'sp-text sp-muted', '官网该页技能表暂为占位内容「敬请期待！」，通常是刚上线的新精灵，官网更新后会补上。'));
      } else {
        const table = make('table', 'sp-skill-table');
        const thead = document.createElement('thead');
        const hr = document.createElement('tr');
        ['分类', '技能', '特效'].forEach((h) => hr.appendChild(make('th', '', h)));
        thead.appendChild(hr);
        table.appendChild(thead);
        const tbody = document.createElement('tbody');
        rec.skills.forEach((sk) => {
          const tr = document.createElement('tr');
          tr.appendChild(make('td', 'sp-skill-cat', String(sk.cat || '').replace(/\s*\n\s*/g, ' ')));
          const nameTd = make('td', 'sp-skill-name');
          const parts = splitSkillName(sk);
          nameTd.appendChild(document.createTextNode(parts.main));
          if (parts.sub) {
            nameTd.appendChild(document.createElement('br'));
            nameTd.appendChild(make('span', 'sp-skill-type', parts.sub));
          }
          tr.appendChild(nameTd);
          tr.appendChild(make('td', '', sk.effect || ''));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        block.appendChild(table);
      }
      body.appendChild(block);
    } else if (rec.template === 'tujian') {
      const block = make('section', 'sp-block');
      block.appendChild(make('h3', 'sp-block-title', '技能表'));
      block.appendChild(make('p', 'sp-text sp-muted', '官网图鉴页的技能表为空（通常是皮肤 / 形态页），页面只记载了成长故事等资料。'));
      body.appendChild(block);
    }

    if (rec.rec && Object.keys(rec.rec).length) {
      const block = make('section', 'sp-block');
      block.appendChild(make('h3', 'sp-block-title', '强化推荐'));
      const kv = make('dl', 'sp-kv');
      Object.entries(rec.rec).forEach(([k, v]) => {
        kv.appendChild(make('dt', '', k));
        kv.appendChild(make('dd', '', String(v)));
      });
      block.appendChild(kv);
      body.appendChild(block);
    }

    const textBlocks = [
      ['成长故事', rec.story],
      ['神属材料', rec.evo],
      ['BOSS 打法', rec.boss && rec.boss !== '敬请期待！' ? rec.boss : ''],
    ];
    textBlocks.forEach(([label, text]) => {
      if (!text) return;
      const block = make('section', 'sp-block');
      block.appendChild(make('h3', 'sp-block-title', label));
      block.appendChild(make('p', 'sp-text', text));
      body.appendChild(block);
    });

    if (rec.template === 'article') {
      const block = make('section', 'sp-block');
      block.appendChild(make('h3', 'sp-block-title', '官网图鉴文章'));
      const metaParts = [];
      if (rec.articleTitle) metaParts.push(rec.articleTitle);
      if (rec.articleTime) metaParts.push(`（${rec.articleTime}）`);
      if (metaParts.length) block.appendChild(make('p', 'sp-text sp-muted', metaParts.join(' ')));
      if (rec.desc) block.appendChild(make('p', 'sp-text', rec.desc));
      if (rec.article) block.appendChild(make('p', 'sp-text', rec.article));
      body.appendChild(block);
    }
  }

  function closeDialog() {
    const dialog = $('#sp-dialog');
    if (dialog.open) dialog.close();
    try {
      history.replaceState(null, '', location.pathname + location.search);
    } catch (err) { /* ignore */ }
  }

  /* ---------- 额外接口记录 ---------- */
  async function loadExtras() {
    const host = $('#sp-extra-body');
    if (host.dataset.loaded) return;
    host.textContent = '';
    host.appendChild(make('p', 'sp-loading', '正在加载…'));
    try {
      const res = await fetch(EXTRA_URL);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      host.textContent = '';
      const wrap = make('div', 'sp-extra-wrap');
      const table = make('table', 'rank-table');
      const thead = document.createElement('thead');
      const hr = document.createElement('tr');
      ['精灵', '职业', '属性', '极限战力', '上线时间', '备注'].forEach((h) => hr.appendChild(make('th', '', h)));
      thead.appendChild(hr);
      table.appendChild(thead);
      const tbody = document.createElement('tbody');
      (data.items || []).forEach((it) => {
        const tr = document.createElement('tr');
        tr.appendChild(make('td', '', it.name));
        tr.appendChild(make('td', 'col-role', it.role || '—'));
        tr.appendChild(make('td', 'col-role', it.attr || '—'));
        tr.appendChild(make('td', 'col-power', fmtPower(it.power)));
        tr.appendChild(make('td', 'col-role', it.release || '—'));
        const noteTd = make('td');
        if (it.url) {
          const a = make('a', '', '图鉴页 ↗');
          a.href = it.url;
          a.target = '_blank';
          a.rel = 'noopener noreferrer';
          noteTd.appendChild(a);
        } else {
          noteTd.textContent = '官方接口记录';
        }
        tr.appendChild(noteTd);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      host.appendChild(wrap);
      host.dataset.loaded = '1';
    } catch (err) {
      host.textContent = '';
      host.appendChild(make('p', 'sp-loading sp-err', '额外记录加载失败。'));
    }
  }

  /* ---------- 事件 ---------- */
  function bindEvents() {
    const search = $('#sp-search');
    const clear = $('#sp-clear');
    search.addEventListener('input', () => {
      state.query = search.value.trim();
      clear.hidden = !state.query;
      applyFilters();
    });
    clear.addEventListener('click', () => {
      search.value = '';
      state.query = '';
      clear.hidden = true;
      applyFilters();
      search.focus();
    });
    $('#sp-attr').addEventListener('change', (e) => { state.attr = e.target.value; applyFilters(); });
    $('#sp-role').addEventListener('change', (e) => { state.role = e.target.value; applyFilters(); });
    $('#sp-sort').addEventListener('change', (e) => { state.sort = e.target.value; applyFilters(); });
    $('#sp-owned').addEventListener('change', (e) => {
      if (e.target.checked && !state.owned.size) {
        e.target.checked = false;
        showToast('还没有导入拥有清单：先到「我的精灵」页扫描并导入');
        return;
      }
      state.ownedOnly = e.target.checked;
      applyFilters();
    });
    $('#sp-more').addEventListener('click', () => renderNext());

    const dialog = $('#sp-dialog');
    $('#sp-dialog-close').addEventListener('click', closeDialog);
    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) closeDialog();
    });
    dialog.addEventListener('close', () => {
      if (location.hash.startsWith('#id=')) {
        try { history.replaceState(null, '', location.pathname + location.search); } catch (err) { /* ignore */ }
      }
    });
    $('#sp-extra').addEventListener('toggle', (e) => {
      if (e.target.open) loadExtras();
    });
    window.addEventListener('hashchange', () => {
      const m = /^#id=(\d+)$/.exec(location.hash);
      if (m) openDetail(m[1]);
    });
  }

  async function init() {
    initTheme();
    bindEvents();
    loadOwned();
    const ownedParam = new URLSearchParams(location.search).get('owned');
    if (ownedParam === '1' && state.owned.size) {
      const box = $('#sp-owned');
      if (box) box.checked = true;
      state.ownedOnly = true;
    } else if (ownedParam === '1') {
      setTimeout(() => showToast('还没有导入拥有清单：先到「我的精灵」页扫描并导入'), 300);
    }
    try {
      await loadIndex();
    } catch (err) {
      $('#sp-meta').textContent = '图鉴索引加载失败，请刷新重试或访问 GitHub 仓库查看 JSON 存档。';
      return;
    }
    renderStats();
    renderEraTabs();
    fillSelect($('#sp-attr'), countBy('attr'), '全部属性');
    fillSelect($('#sp-role'), countBy('role'), '全部职业');
    $('#sp-updated').textContent = `存档于 ${state.indexMeta.updatedAt || '2026-12-26'}`;
    $('#sp-sub').textContent = `百田奥奇传说官网「精灵大全」逐只存档 · ${state.indexMeta.count} 只精灵`;
    applyFilters();

    const m = /^#id=(\d+)$/.exec(location.hash);
    if (m) openDetail(m[1]);
  }

  init();
})();