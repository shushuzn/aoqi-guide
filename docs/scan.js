/* 奥奇传说页游 · 截图识精灵
 * 上传截图 → 框选精灵方形头像 → 与 1305 只精灵半身像指纹（8×8 RGB × 6 个候选裁剪）比对 → 候选列表
 * 指纹由 scripts/archive_avatars.py 离线生成（docs/data/spirits-avatars.json）
 */
(function () {
  'use strict';

  const INDEX_URL = './data/spirits-index.json';
  const FP_URL = './data/spirits-avatars.json';
  const THEME_KEY = 'aoqi-guide-theme';
  const BUCKET_SIZE = 2500;
  const MAX_CANVAS_W = 1600;   // 大截图先缩到 1600 宽再画，选区与计算都在这张画布上
  const MID_W = 64;            // 先把选区画到 64×64，再按 8×8 方块取平均 → 8×8 指纹
  const TOP_N = 8;
  const CLICK_BOX = 0.075;     // 点击头像时自动框的方框边长（占画布宽度）
  const TAP_MOVE = 8;          // 按下→松开移动超过这么多像素算“拖框”，否则算“点击”
  const THUMB_RETRY = 2;       // GitHub Pages 短时间并发小图偶发 503：候选缩略图失败延迟重试次数

  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    index: null,
    rowsById: new Map(),
    fp: null,          // { n, inner, crops, vecBytes, items: [{id, vec:Uint8Array}] }
    img: null,
    sel: null,         // { x, y, s }（画布像素坐标，正方形）
    results: [],
    busy: false,
    pending: null,
  };

  const canvas = $('#sc-canvas');
  const ctx = canvas.getContext('2d');
  const selEl = $('#sc-sel');
  const tmp = document.createElement('canvas');
  tmp.width = MID_W;
  tmp.height = MID_W;
  const tctx = tmp.getContext('2d', { willReadFrequently: true });

  /* ---------- 工具 ---------- */
  function setStatus(text, isErr) {
    const el = $('#sc-status');
    el.textContent = text;
    el.classList.toggle('is-err', !!isErr);
  }

  function b64ToBytes(s) {
    const bin = atob(s);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
    return out;
  }

  function clampSquare(sq) {
    let s = Math.max(8, Math.round(sq.s));
    s = Math.min(s, canvas.width, canvas.height);
    let x = Math.round(sq.x);
    let y = Math.round(sq.y);
    if (x < 0) x = 0;
    if (y < 0) y = 0;
    if (x + s > canvas.width) x = canvas.width - s;
    if (y + s > canvas.height) y = canvas.height - s;
    return { x, y, s };
  }

  /* ---------- 主题 ---------- */
  function initTheme() {
    const root = document.documentElement;
    let saved = null;
    try { saved = localStorage.getItem(THEME_KEY); } catch (err) { /* ignore */ }
    if (saved === 'light' || saved === 'dark') root.dataset.theme = saved;
    const toggle = $('#sc-theme-toggle');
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

  /* ---------- 精灵库 ---------- */
  async function loadLib() {
    const [idxRes, fpRes] = await Promise.all([fetch(INDEX_URL), fetch(FP_URL)]);
    if (!idxRes.ok) throw new Error(`索引 HTTP ${idxRes.status}`);
    if (!fpRes.ok) throw new Error(`指纹 HTTP ${fpRes.status}`);
    const idx = await idxRes.json();
    const fp = await fpRes.json();
    state.index = idx;
    idx.rows.forEach((r) => {
      state.rowsById.set(String(r[0]), {
        id: String(r[0]),
        name: r[1],
        era: r[2] || '',
        attr: r[3] || '',
        godAttr: r[4] || '',
        role: r[5] || '',
        power: Number(r[6]) || 0,
        release: r[7] || '',
        aliases: r[8] || '',
      });
    });
    state.fp = {
      n: fp.n,
      inner: fp.inner,
      crops: fp.crops || [],
      vecBytes: fp.vecBytes || fp.n * fp.n * 3,
      items: (fp.items || []).map((it) => ({ id: String(it.id), vec: b64ToBytes(it.fp) })),
    };
    $('#sc-lib-state').textContent = `精灵库已就绪：${state.fp.items.length} 只精灵头像指纹`;
  }

  /* ---------- 选区画像：中心 72% → 64×64 → 8×8 方块平均 ---------- */
  function vecFromRect(sq) {
    const inner = state.fp.inner || 0.72;
    const n = state.fp.n || 8;
    const c = Math.floor(sq.s * inner);
    const off = Math.floor((sq.s - c) / 2);
    tctx.imageSmoothingEnabled = true;
    tctx.imageSmoothingQuality = 'high';
    tctx.clearRect(0, 0, MID_W, MID_W);
    tctx.drawImage(canvas, sq.x + off, sq.y + off, c, c, 0, 0, MID_W, MID_W);
    const data = tctx.getImageData(0, 0, MID_W, MID_W).data;
    const step = MID_W / n;
    const out = new Float32Array(n * n * 3);
    for (let by = 0; by < n; by += 1) {
      for (let bx = 0; bx < n; bx += 1) {
        let r = 0;
        let g = 0;
        let b = 0;
        for (let yy = 0; yy < step; yy += 1) {
          const rowBase = ((by * step + yy) * MID_W + bx * step) * 4;
          for (let xx = 0; xx < step; xx += 1) {
            const i = rowBase + xx * 4;
            r += data[i];
            g += data[i + 1];
            b += data[i + 2];
          }
        }
        const cnt = step * step;
        const k = (by * n + bx) * 3;
        out[k] = r / cnt;
        out[k + 1] = g / cnt;
        out[k + 2] = b / cnt;
      }
    }
    return out;
  }

  /* ---------- 比对：每只精灵 6 个候选裁剪，取最高相似度 ---------- */
  function matchVec(vec) {
    const { items, vecBytes } = state.fp;
    const cap = vecBytes * 255;
    const out = [];
    for (let i = 0; i < items.length; i += 1) {
      const v = items[i].vec;
      let best = -1;
      for (let o = 0; o < v.length; o += vecBytes) {
        let sum = 0;
        for (let k = 0; k < vecBytes; k += 1) {
          const d = vec[k] - v[o + k];
          sum += d < 0 ? -d : d;
        }
        const sim = 1 - sum / cap;
        if (sim > best) best = sim;
      }
      out.push({ id: items[i].id, sim: best });
    }
    out.sort((a, b) => b.sim - a.sim);
    return out.slice(0, TOP_N);
  }

  /* ---------- 渲染 ---------- */
  function confidence(sim) {
    if (sim >= 0.9) return '很像';
    if (sim >= 0.86) return '较像';
    return '不确定';
  }

  function renderResults(list, ms) {
    const host = $('#sc-cands');
    host.textContent = '';
    list.forEach((r, i) => {
      const row = state.rowsById.get(r.id) || { id: r.id, name: `#${r.id}` };
      const a = document.createElement('a');
      a.className = 'sc-cand' + (i === 0 ? ' is-top' : '');
      a.href = `./spirits.html#id=${r.id}`;
      a.dataset.id = r.id;

      const rank = document.createElement('span');
      rank.className = 'sc-cand-rank';
      rank.textContent = String(i + 1);
      a.appendChild(rank);

      const img = document.createElement('img');
      img.className = 'sc-cand-thumb';
      img.width = 56;
      img.height = 52;
      img.loading = 'lazy';
      img.alt = '';
      const thumbBase = `./data/thumbs/${Math.floor(Number(r.id) / BUCKET_SIZE)}/${r.id}.webp`;
      img.src = thumbBase;
      let thumbTries = 0;
      img.addEventListener('error', () => {
        if (thumbTries < THUMB_RETRY) {
          thumbTries += 1;
          setTimeout(() => { img.src = `${thumbBase}?r=${thumbTries}`; }, 800 * thumbTries);
        } else {
          img.remove();
        }
      });
      a.appendChild(img);

      const body = document.createElement('span');
      body.className = 'sc-cand-body';
      const name = document.createElement('span');
      name.className = 'sc-cand-name';
      name.textContent = row.name;
      body.appendChild(name);

      const meta = document.createElement('span');
      meta.className = 'sc-cand-meta';
      if (row.era && row.era !== '历代') {
        const c = document.createElement('span');
        c.className = 'sp-chip ' + (row.era === '灵初' ? 'sp-chip-lingchu' : 'sp-chip-era');
        c.textContent = row.era;
        meta.appendChild(c);
      }
      [row.attr, row.godAttr && row.godAttr !== row.attr ? row.godAttr : '', row.role].forEach((t) => {
        if (!t) return;
        const c = document.createElement('span');
        c.className = 'sp-chip';
        c.textContent = t;
        meta.appendChild(c);
      });
      body.appendChild(meta);
      a.appendChild(body);

      const score = document.createElement('span');
      score.className = 'sc-score';
      const b = document.createElement('b');
      b.textContent = `${Math.round(r.sim * 100)}%`;
      const s = document.createElement('span');
      s.textContent = confidence(r.sim);
      score.appendChild(b);
      score.appendChild(s);
      a.appendChild(score);

      host.appendChild(a);
    });

    const top = list[0];
    if (top) {
      const row = state.rowsById.get(top.id);
      const pct = Math.round(top.sim * 100);
      if (top.sim < 0.84) {
        setStatus(`识别完成（${ms} ms）：最高相似度只有 ${pct}%，可能没框准头像，或这只精灵不在指纹库里（多为老精灵）。可以重新框小一点再试。`);
      } else {
        setStatus(`识别完成（${ms} ms）：最可能是「${row ? row.name : top.id}」（相似度 ${pct}%）。点候选进图鉴；可继续框下一只。`);
      }
    }
  }

  /* ---------- 选区显示 ---------- */
  function showSel(sq, done) {
    selEl.hidden = false;
    selEl.style.left = `${(sq.x / canvas.width) * 100}%`;
    selEl.style.top = `${(sq.y / canvas.height) * 100}%`;
    selEl.style.width = `${(sq.s / canvas.width) * 100}%`;
    selEl.style.height = `${(sq.s / canvas.height) * 100}%`;
    selEl.classList.toggle('is-done', !!done);
  }

  function clearSel() {
    state.sel = null;
    state.results = [];
    selEl.hidden = true;
    $('#sc-cands').textContent = '';
    $('#sc-clear-sel').hidden = true;
    if (state.img) setStatus('在截图上点一下精灵头像，或拖一个方框把头像框住。');
  }

  /* ---------- 识别入口 ---------- */
  function runBox(sq) {
    if (!state.fp || !state.img) return;
    const box = clampSquare(sq);
    state.sel = box;
    showSel(box, false);
    $('#sc-clear-sel').hidden = false;
    const t0 = performance.now();
    const vec = vecFromRect(box);
    const list = matchVec(vec);
    state.results = list;
    const ms = Math.max(0, Math.round(performance.now() - t0));
    showSel(box, true);
    renderResults(list, ms);
  }

  /* ---------- 载入图片 ---------- */
  function setImage(img) {
    state.img = img;
    const scale = Math.min(1, MAX_CANVAS_W / img.naturalWidth);
    canvas.width = Math.max(16, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(16, Math.round(img.naturalHeight * scale));
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    $('#sc-drop').hidden = true;
    $('#sc-stage-wrap').hidden = false;
    selEl.hidden = true;
    state.sel = null;
    state.results = [];
    $('#sc-cands').textContent = '';
    $('#sc-clear-sel').hidden = true;
    $('#sc-change').hidden = false;
    setStatus(`图片已载入（画布 ${canvas.width}×${canvas.height}）：在截图上点一下精灵头像，或拖一个方框把头像框住。`);
    canvas.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  function loadImageFile(file) {
    if (!file) return;
    if (file.type && !file.type.startsWith('image/')) {
      setStatus('这个文件不是图片，请选择 PNG / JPG / WebP 截图。', true);
      return;
    }
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      setImage(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      setStatus('这张图片读不出来，换一张试试。', true);
    };
    img.src = url;
  }

  /* ---------- 鼠标 / 触屏选区 ---------- */
  let drag = null;

  function eventPos(e) {
    const r = canvas.getBoundingClientRect();
    return {
      x: (e.clientX - r.left) * (canvas.width / r.width),
      y: (e.clientY - r.top) * (canvas.height / r.height),
    };
  }

  function squareFromDrag(d) {
    const dx = d.x - d.x0;
    const dy = d.y - d.y0;
    const s = Math.max(Math.abs(dx), Math.abs(dy));
    return clampSquare({ x: dx >= 0 ? d.x0 : d.x0 - s, y: dy >= 0 ? d.y0 : d.y0 - s, s });
  }

  function bindCanvas() {
    canvas.addEventListener('pointerdown', (e) => {
      if (!state.img || !state.fp) return;
      if (e.button !== undefined && e.button !== 0) return;
      e.preventDefault();
      try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      const p = eventPos(e);
      drag = { x0: p.x, y0: p.y, x: p.x, y: p.y, moved: false };
    });
    canvas.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const p = eventPos(e);
      drag.x = p.x;
      drag.y = p.y;
      if (Math.hypot(drag.x - drag.x0, drag.y - drag.y0) > TAP_MOVE) drag.moved = true;
      if (drag.moved) showSel(squareFromDrag(drag), true);
    });
    const finish = (e) => {
      if (!drag) return;
      const d = drag;
      drag = null;
      if (e && e.type === 'pointercancel') {
        if (state.sel) showSel(state.sel, true);
        return;
      }
      if (d.moved) {
        runBox(squareFromDrag(d));
      } else {
        const s = Math.round(canvas.width * CLICK_BOX);
        runBox({ x: d.x0 - s / 2, y: d.y0 - s / 2, s });
      }
    };
    canvas.addEventListener('pointerup', finish);
    canvas.addEventListener('pointercancel', finish);
  }

  /* ---------- 事件 ---------- */
  function bindEvents() {
    const fileInput = $('#sc-file');
    $('#sc-pick').addEventListener('click', () => fileInput.click());
    $('#sc-change').addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', () => {
      const f = fileInput.files && fileInput.files[0];
      if (f) loadImageFile(f);
      fileInput.value = '';
    });
    $('#sc-clear-sel').addEventListener('click', clearSel);

    const drop = $('#sc-drop');
    ['dragenter', 'dragover'].forEach((ev) => {
      drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('is-drag'); });
    });
    ['dragleave', 'dragend'].forEach((ev) => {
      drop.addEventListener(ev, () => drop.classList.remove('is-drag'));
    });
    drop.addEventListener('drop', (e) => {
      e.preventDefault();
      drop.classList.remove('is-drag');
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) loadImageFile(f);
    });
    document.addEventListener('dragover', (e) => e.preventDefault());
    document.addEventListener('drop', (e) => {
      e.preventDefault();
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) loadImageFile(f);
    });

    document.addEventListener('paste', (e) => {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      for (let i = 0; i < items.length; i += 1) {
        if (items[i].type && items[i].type.startsWith('image/')) {
          const f = items[i].getAsFile();
          if (f) { e.preventDefault(); loadImageFile(f); break; }
        }
      }
    });

    bindCanvas();
  }

  /* ---------- 启动 ---------- */
  let readyResolve;
  const ready = new Promise((res) => { readyResolve = res; });

  async function init() {
    initTheme();
    bindEvents();
    try {
      await loadLib();
    } catch (err) {
      setStatus('精灵库加载失败，请刷新重试。', true);
      $('#sc-lib-state').textContent = '精灵库加载失败';
      readyResolve(false);
      return;
    }
    setStatus('在截图上点一下精灵头像，或拖一个方框把头像框住。');
    readyResolve(true);
  }

  /* 供自动化校验用：按“原图像素坐标”框选一只精灵（x,y 左上角，s 边长），返回候选数组 */
  window.__aoqiScan = {
    ready,
    recognizeNatural(x, y, s) {
      if (!state.img) throw new Error('image not loaded');
      const k = canvas.width / state.img.naturalWidth;
      runBox({ x: x * k, y: y * k, s: s * k });
      return state.results.slice();
    },
    results: () => state.results.slice(),
  };

  init();
})();