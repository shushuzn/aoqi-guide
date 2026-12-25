(function () {
  'use strict';

  const DATA = window.AOQI_DATA;
  const SECTION_IDS = ['beginner', 'spirits', 'pve', 'pvp'];
  const ASK_PROMPT =
    '我在玩奥奇传说页游（灵初时代），帮我配一套新手开荒阵容，说明需要哪些精灵和站位。';
  const THEME_KEY = 'aoqi-guide-theme';

  const state = { tab: 'all', query: '' };
  let toastTimer = 0;

  const $ = (sel, root = document) => root.querySelector(sel);

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function normalize(text) {
    return String(text || '').toLowerCase().replace(/\s+/g, '');
  }

  function chevronEl() {
    const holder = document.createElement('span');
    holder.innerHTML =
      '<svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
    return holder.firstElementChild;
  }

  function totalItems() {
    return SECTION_IDS.reduce((sum, id) => sum + DATA.sections[id].items.length, 0);
  }

  /* ---------- 渲染 ---------- */

  function sourceLink(source, className) {
    const a = make('a', className, `${source.name} · ${source.date} ›`);
    a.href = String(source.url || '').replace(/^http:\/\//, 'https://');
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }

  function renderHighlights() {
    const host = $('#highlights');
    host.textContent = '';
    (DATA.highlights || []).forEach((h) => {
      const card = make('article', 'hl');
      card.appendChild(make('span', 'hl-tag', h.tag));
      card.appendChild(make('p', 'hl-text', h.text));
      card.appendChild(sourceLink(h.source, 'hl-src'));
      host.appendChild(card);
    });
  }

  function renderTabs() {
    const host = $('#tabs');
    host.textContent = '';
    const list = [{ id: 'all', name: '全部', count: totalItems() }].concat(
      DATA.tabs.map((t) => ({ id: t.id, name: t.name, count: DATA.sections[t.id].items.length }))
    );
    list.forEach((t) => {
      const btn = make('button', 'tab');
      btn.type = 'button';
      btn.setAttribute('role', 'tab');
      btn.dataset.tab = t.id;
      btn.setAttribute('aria-selected', String(state.tab === t.id));
      btn.appendChild(document.createTextNode(t.name));
      btn.appendChild(make('span', 'tab-count', String(t.count)));
      btn.addEventListener('click', () => selectTab(t.id));
      host.appendChild(btn);
    });
  }

  function buildAffinity() {
    const a = DATA.affinity;
    const panel = make('div', 'panel');
    panel.dataset.block = 'affinity';
    panel.appendChild(make('h3', 'panel-title', a.title));
    panel.appendChild(make('p', 'panel-note', a.note));

    const grid = make('div', 'affinity-grid');
    a.counters.forEach((c) => {
      const chip = make('div', 'aff');
      chip.appendChild(make('span', '', c.from));
      chip.appendChild(make('span', 'to', '克制'));
      chip.appendChild(make('strong', '', c.to.join(' / ')));
      grid.appendChild(chip);
    });
    panel.appendChild(grid);
    panel.appendChild(make('p', 'aff-neutral', `${a.neutral}　${a.extra}`));

    const foot = make('div', 'panel-foot');
    foot.appendChild(sourceLink(a.source, 'src'));
    panel.appendChild(foot);

    panel.dataset.search = normalize(
      [a.title, a.note, a.neutral, a.extra]
        .concat(a.counters.map((c) => `${c.from}克${c.to.join('')}`))
        .join(' ')
    );
    return panel;
  }

  function buildPowerRank() {
    const r = DATA.powerRank;
    const panel = make('div', 'panel');
    panel.dataset.block = 'powerRank';
    panel.appendChild(make('h3', 'panel-title', r.title));
    panel.appendChild(make('p', 'panel-note', r.note));

    const wrap = make('div', 'table-wrap');
    const table = make('table', 'rank-table');
    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');
    ['#', '精灵', '职业', '极限战力'].forEach((label, i) => {
      const th = make('th', i === 3 ? 'col-power' : i === 0 ? 'col-rank' : '', label);
      th.scope = 'col';
      headRow.appendChild(th);
    });
    thead.appendChild(headRow);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    r.rows.forEach((row) => {
      const tr = document.createElement('tr');
      tr.appendChild(make('td', 'col-rank', String(row.rank)));
      const nameTd = make('td');
      nameTd.appendChild(document.createTextNode(row.name));
      if (row.tag) nameTd.appendChild(make('span', 'rank-tag', row.tag));
      tr.appendChild(nameTd);
      tr.appendChild(make('td', 'col-role', row.role));
      tr.appendChild(make('td', 'col-power', row.power));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    panel.appendChild(wrap);

    const foot = make('div', 'panel-foot');
    foot.appendChild(sourceLink(r.source, 'src'));
    panel.appendChild(foot);

    panel.dataset.search = normalize(
      [r.title, r.note].concat(r.rows.map((row) => `${row.name}${row.role}${row.power}${row.tag || ''}`)).join(' ')
    );
    return panel;
  }

  function lineupSearch(lineup) {
    if (!lineup) return '';
    const parts = [lineup.title, lineup.note];
    (lineup.sides || []).forEach((side) => {
      parts.push(side.label);
      (side.cells || []).forEach((cell) => {
        if (cell) parts.push(cell.name, cell.meta);
      });
    });
    return parts.filter(Boolean).join(' ');
  }

  function buildLineup(lineup) {
    const wrap = make('div', 'lineup');
    if (lineup.title) wrap.appendChild(make('h4', 'lineup-title', lineup.title));
    if (lineup.note) wrap.appendChild(make('p', 'lineup-note', lineup.note));
    const sides = make('div', 'lineup-sides');
    (lineup.sides || []).forEach((side) => {
      const box = make('div', 'lineup-side');
      box.appendChild(make('div', 'lineup-label', side.label));
      const grid = make('div', 'lineup-grid');
      (side.cells || []).forEach((cell) => {
        if (!cell) {
          grid.appendChild(make('div', 'lineup-cell is-empty', '空位'));
          return;
        }
        const a = make('a', 'lineup-cell');
        a.href = `./spirits.html#id=${cell.id}`;
        a.dataset.id = cell.id;
        const img = document.createElement('img');
        img.alt = '';
        img.width = 36;
        img.height = 36;
        img.loading = 'lazy';
        const thumbBase = `./data/thumbs/${Math.floor(Number(cell.id) / 2500)}/${cell.id}.webp`;
        img.src = thumbBase;
        let tries = 0;
        img.addEventListener('error', () => {
          if (tries < 2) {
            tries += 1;
            setTimeout(() => { img.src = `${thumbBase}?r=${tries}`; }, 800 * tries);
          } else {
            img.remove();
          }
        });
        a.appendChild(img);
        const textBox = make('span', 'lineup-text');
        textBox.appendChild(make('span', 'lineup-name', cell.name));
        if (cell.meta) textBox.appendChild(make('span', 'lineup-meta', cell.meta));
        a.appendChild(textBox);
        grid.appendChild(a);
      });
      box.appendChild(grid);
      sides.appendChild(box);
    });
    wrap.appendChild(sides);
    return wrap;
  }

  function buildCard(item, sectionId) {
    const details = make('details', 'card');
    details.dataset.id = item.id;
    details.dataset.section = sectionId;
    details.dataset.search = normalize(
      [item.title, item.lead, (item.tags || []).join(' '), (item.points || []).join(' '), lineupSearch(item.lineup)].join(' ')
    );

    const summary = document.createElement('summary');
    const top = make('div', 'card-top');
    top.appendChild(make('h3', 'card-title', item.title));
    top.appendChild(chevronEl());
    summary.appendChild(top);

    if (item.tags && item.tags.length) {
      const tags = make('div', 'tags');
      item.tags.forEach((t) => tags.appendChild(make('span', 'tag', t)));
      summary.appendChild(tags);
    }
    summary.appendChild(make('p', 'card-lead', item.lead));
    details.appendChild(summary);

    const body = make('div', 'card-body');
    if (item.lineup) body.appendChild(buildLineup(item.lineup));
    const list = make('ul', 'points');
    item.points.forEach((p) => list.appendChild(make('li', '', p)));
    body.appendChild(list);

    const foot = make('div', 'card-foot');
    foot.appendChild(sourceLink(item.source, 'src'));

    const askBtn = make('button', 'btn-soft', '复制提问');
    askBtn.type = 'button';
    askBtn.dataset.copyText = `我在看《奥奇传说页游》攻略，请详细讲讲「${item.title}」，并说说怎么用到我的账号上。`;
    foot.appendChild(askBtn);

    body.appendChild(foot);
    details.appendChild(body);
    return details;
  }

  function renderSections() {
    const host = $('#sections');
    host.textContent = '';
    SECTION_IDS.forEach((id) => {
      const meta = DATA.tabs.find((t) => t.id === id);
      const section = make('section', 'section');
      section.dataset.section = id;

      const head = make('div', 'section-head');
      head.appendChild(make('h2', 'section-title', meta.name));
      head.appendChild(make('span', 'section-desc', meta.desc));
      section.appendChild(head);

      if (id === 'spirits') {
        section.appendChild(buildAffinity());
        section.appendChild(buildPowerRank());
      }

      const cards = make('div', 'cards');
      DATA.sections[id].items.forEach((item) => cards.appendChild(buildCard(item, id)));
      section.appendChild(cards);
      host.appendChild(section);
    });
  }

  function renderFoot() {
    $('#foot-note').textContent = DATA.meta.note;
    $('#foot-meta').textContent = `时代坐标：${DATA.meta.era} · ${DATA.meta.cadence} · 资料更新至 ${DATA.meta.updatedAt}`;
  }

  /* ---------- 交互 ---------- */

  function selectTab(id) {
    state.tab = id;
    document.querySelectorAll('.tab').forEach((btn) => {
      btn.setAttribute('aria-selected', String(btn.dataset.tab === id));
    });
    applyFilter();
  }

  function applyFilter() {
    const q = state.query.trim();
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean).map(normalize);
    let visible = 0;

    document.querySelectorAll('#sections .section').forEach((section) => {
      const id = section.dataset.section;
      if (state.tab !== 'all' && state.tab !== id) {
        section.hidden = true;
        return;
      }
      section.hidden = false;

      let secVisible = 0;
      section.querySelectorAll('.card').forEach((card) => {
        const hit = terms.length === 0 || terms.every((t) => card.dataset.search.includes(t));
        card.hidden = !hit;
        if (hit) {
          secVisible += 1;
          visible += 1;
          if (terms.length && terms.every((t) => normalize(card.querySelector('.card-title').textContent).includes(t))) {
            card.open = true;
          }
        }
      });

      const panels = Array.from(section.querySelectorAll('.panel'));
      panels.forEach((panel) => {
        panel.hidden = terms.length > 0 && !terms.every((t) => (panel.dataset.search || '').includes(t));
      });
      const panelVisible = panels.some((panel) => !panel.hidden);

      const cardsEl = section.querySelector('.cards');
      if (cardsEl) cardsEl.hidden = secVisible === 0;
      section.hidden = secVisible === 0 && !panelVisible;
    });

    let empty = document.getElementById('empty-state');
    if (visible === 0 && terms.length > 0) {
      if (!empty) {
        empty = make('div', 'empty');
        empty.id = 'empty-state';
        $('#sections').appendChild(empty);
      }
      empty.textContent = `没有找到与「${q}」直接匹配的攻略。换个关键词试试，或到 GitHub 提 issue 告诉我。`;
      empty.hidden = false;
    } else if (empty) {
      empty.hidden = true;
    }

    const meta = $('#result-meta');
    if (terms.length > 0) {
      meta.textContent = `搜索「${q}」：找到 ${visible} 条攻略`;
    } else if (state.tab !== 'all') {
      const tabMeta = DATA.tabs.find((t) => t.id === state.tab);
      meta.textContent = `「${tabMeta.name}」${DATA.sections[state.tab].items.length} 条攻略 · 资料更新至 ${DATA.meta.updatedAt}`;
    } else {
      meta.textContent = `共 ${totalItems()} 条攻略 · 4 个板块 · 资料更新至 ${DATA.meta.updatedAt}`;
    }
  }

  function showToast(text, ms = 2600) {
    const el = $('#toast');
    if (!el) return;
    el.textContent = text;
    el.classList.add('is-on');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('is-on'), ms);
  }

  async function copyText(text, okMessage) {
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch (err) {
      ok = false;
    }
    if (!ok) {
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand('copy');
        document.body.removeChild(ta);
      } catch (err) {
        ok = false;
      }
    }
    showToast(ok ? okMessage : '复制失败，请手动选中文字复制');
  }

  function initTheme() {
    const root = document.documentElement;
    let saved = null;
    try {
      saved = localStorage.getItem(THEME_KEY);
    } catch (err) {
      saved = null;
    }
    if (saved === 'light' || saved === 'dark') root.dataset.theme = saved;

    const toggle = $('#theme-toggle');
    const syncIcons = () => {
      const dark = root.dataset.theme === 'dark' ||
        (!root.dataset.theme && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
      const moon = toggle.querySelector('.icon-moon');
      const sun = toggle.querySelector('.icon-sun');
      if (moon) moon.hidden = dark;
      if (sun) sun.hidden = !dark;
    };
    syncIcons();
    toggle.addEventListener('click', () => {
      const darkNow = root.dataset.theme === 'dark' ||
        (!root.dataset.theme && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
      root.dataset.theme = darkNow ? 'light' : 'dark';
      try {
        localStorage.setItem(THEME_KEY, root.dataset.theme);
      } catch (err) { /* 忽略隐私模式下的存储失败 */ }
      syncIcons();
    });
  }

  function bindEvents() {
    const input = $('#search-input');
    const clear = $('#search-clear');
    let debounceTimer = 0;

    input.addEventListener('input', () => {
      state.query = input.value;
      clear.hidden = input.value.length === 0;
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(applyFilter, 60);
    });
    clear.addEventListener('click', () => {
      input.value = '';
      state.query = '';
      clear.hidden = true;
      applyFilter();
      input.focus();
    });

    const copyAsk = $('#copy-ask');
    if (copyAsk) {
      copyAsk.addEventListener('click', () => {
        copyText(ASK_PROMPT, '已复制配阵提问，粘贴到豆包等 AI 助手就能问');
      });
    }

    document.addEventListener('click', (event) => {
      const target = event.target instanceof Element ? event.target.closest('[data-copy-text]') : null;
      if (!target) return;
      copyText(target.dataset.copyText, '已复制提问，粘贴到豆包等 AI 助手就能问');
    });

    const toolbar = $('#toolbar');
    const onScroll = () => toolbar.classList.toggle('is-stuck', toolbar.getBoundingClientRect().top <= 1);
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  function boot() {
    const meta = DATA.meta;
    document.title = `${meta.title} · ${meta.subtitle}`;
    $('#hero-title').textContent = meta.title;
    $('#hero-sub').textContent = meta.subtitle;
    $('#updated-pill').textContent = `更新至 ${meta.updatedAt}`;

    renderHighlights();
    renderTabs();
    renderSections();
    renderFoot();
    applyFilter();
    initTheme();
    bindEvents();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();