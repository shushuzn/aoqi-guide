"""奥奇传说账号扫描的前端 JS 模板、缓存解析与面板归一核心。

从 `scripts/aoqi-scan.py` 迁入；脚本保留凭据/会话、索引与已建模清单读取、扫描执行与 CLI `main`。
"""
from __future__ import annotations

import datetime as dt
import os
import shutil
import sqlite3
import tempfile

from aoqi import write_utils as WRITE_UTILS

PANEL_KEYS = ("life", "pa", "pd", "ma", "md", "speed")
NEED_SCOPES = ("owned", "pool", "panels", "cards")


SCAN_JS = r"""
(async () => {
  const A = window.AQLib;
  const out = {pets: [], errs: [], url: location.href};
  if (!A || !A.ServiceContainer) { out.errs.push('no AQLib'); return out; }
  const SC = A.ServiceContainer;
__PET_DATA_HELPERS__
  const known = window.__aoqiKnownPanels || {};
  const panelTargets = Array.isArray(window.__aoqiPanelTargets) && window.__aoqiPanelTargets.length
    ? window.__aoqiPanelTargets.map(x => String(x || '').trim()) : null;
  const seen = {};
  function normalizePanel(raw) {
    if (!raw || typeof raw !== 'object') return null;
    const panel = {};
    for (const k of ['life', 'pa', 'pd', 'ma', 'md', 'speed']) {
      const v = Number(raw[k]);
      if (!Number.isFinite(v) || v < 0) return null;
      panel[k] = v;
    }
    if (!(panel.life > 0)) return null;
    return panel;
  }
  function readPanel(p) {
    try {
      const bp = p && p.battleProperty;
      if (!bp) return null;
      return normalizePanel({
        life: bp.maxHP,
        pa: bp.superPhysicalAttack,
        pd: bp.superPhysicalDefence,
        ma: bp.superMagicAttack,
        md: bp.superMagicDefence,
        speed: bp.speed
      });
    } catch (e) { return null; }
  }
  function readAttr(p) {
    try {
      const d = p && p.dictData;
      if (!d) return '';
      const s = String(d.att1Desc || '');
      return s && s !== 'undefined' && s !== 'null' ? s : '';
    } catch (e) { return ''; }
  }
  function add(p, bag) {
    if (!p) return null;
    try {
      resetPetBuildCache(p);
      const rid = Number(p.raceId), pid = Number(p.id);
      if (!rid || !pid) return null;
      const k = bag + ':' + pid;
      if (seen[k]) return null;
      let name = '', level = 0, power = 0;
      try { name = String(p.name || ''); }
      catch (e) { out.errs.push('pet:' + bag + ':name:' + pid + ':' + ((e && e.message) || e)); }
      try { level = Number(p.level) || 0; }
      catch (e) { out.errs.push('pet:' + bag + ':level:' + pid + ':' + ((e && e.message) || e)); }
      try { power = Number(p.battlePower) || 0; }
      catch (e) { out.errs.push('pet:' + bag + ':power:' + pid + ':' + ((e && e.message) || e)); }
      const rec = {raceId: rid, id: pid, name: name, level: level, power: power, bag: bag};
      try {
        const summonerId = Number(p._summonerId || p.summonerId || 0);
        const summonerRaceId = Number(p._summonerRaceId || p.summonerRaceId || 0);
        const summonedId = Number(p._summonedId || p.summonedId || 0);
        if (Number.isFinite(summonerId) && summonerId > 0) {
          rec.summonerId = summonerId;
          if (Number.isFinite(summonerRaceId) && summonerRaceId > 0) rec.summonerRaceId = summonerRaceId;
        }
        if (Number.isFinite(summonedId) && summonedId > 0) rec.summonedId = summonedId;
      } catch (e) { out.errs.push('pet:' + bag + ':summoner:' + pid + ':' + ((e && e.message) || e)); }
      const attr = readAttr(p);
      if (attr) rec.attr = attr;
      const panel = readPanel(p);
      if (panel) rec.panel = panel;
      seen[k] = 1;
      out.pets.push(rec);
      return rec;
    } catch (e) {
      out.errs.push('pet:' + bag + ':' + ((e && e.message) || e));
      return null;
    }
  }
  try {
    const pd = SC.getService('PetDataService');
    out.petData = await ensurePetDataHydrated(pd);
    if (!out.petData.ok) out.errs.push('petdata:' + out.petData.error);
    const pack = pd.getMyPets(0, false) || [];
    out.packCount = pack.length;
    pack.forEach(p => add(p, 'pack'));
  } catch (e) { out.errs.push('pack: ' + (e && e.message || e)); }
  try {
    const ws = SC.getService('PetWarehouseService');
    await new Promise((resolve) => {
      let done = false;
      const finish = () => { if (done) return; done = true; clearTimeout(timer); resolve(); };
      const timer = setTimeout(() => { out.errs.push('vip: timeout'); finish(); }, 8000);
      try {
        ws.viewAllPetInWarehouse((list) => {
          out.vipCount = (list || []).length;
          (list || []).forEach(p => add(p, 'vip'));
          finish();
        });
      } catch (e) { out.errs.push('vip: ' + (e && e.message || e)); finish(); }
    });
  } catch (e) { out.errs.push('vip svc: ' + (e && e.message || e)); }
  // 仓库列表只返回简略字段；逐只走 viewSinglePet 只读详情，补齐六维面板与战力。
  // 高频连续请求会触发服务端限频（表现为回调超时），按 1s 节流并分批延迟重试。
  try {
    for (const p of out.pets) {
      if (p.bag !== 'vip' || p.panel) continue;
      if (panelTargets && panelTargets.includes(String(p.name || '').trim())) continue;  // 指定刷新目标：不用旧面板
      const k = known[String(p.id)];
      if (!k) continue;
      const kp = normalizePanel(k.panel);
      if (!kp) continue;
      p.panel = kp;
      if (!p.power && Number(k.power)) p.power = Number(k.power);
      if (!p.attr && k.attr) p.attr = String(k.attr);
    }
    const pd = SC.getService('PetDataService');
    const evType = A.PetDataEvent && A.PetDataEvent.VIEW_SINGLE_PET;
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    let pending = out.pets.filter(p => p.bag === 'vip' && (!p.panel || !p.power));
    if (panelTargets) pending = pending.filter(p => panelTargets.includes(String(p.name || '').trim()));
    if (panelTargets) out.panelTargets = panelTargets;
    if (window.__aoqiSkipPanels) {
      out.panelsSkipped = pending.length;
    } else if (pending.length && pd && pd.viewSinglePet && evType) {
      out.panelFetched = 0;
      out.panelFailed = 0;
      let requests = 0;
      const deadline = performance.now() + 300000;
      const fetchDetail = (id) => new Promise((resolve) => {
        let done = false;
        const finish = (v) => {
          if (done) return;
          done = true;
          try { pd.removeEventListener(evType, onEvt); } catch (e3) {}
          clearTimeout(timer);
          resolve(v);
        };
        const onEvt = (e) => finish((e && e.param && e.param.pet) || null);
        const timer = setTimeout(() => finish(null), 6000);
        try {
          pd.addEventListener(evType, onEvt);
          pd.viewSinglePet(id);
        } catch (e2) { finish(null); }
      });
      for (let round = 0; round < 3 && pending.length; round++) {
        if (round > 0) await sleep(round === 1 ? 15000 : 45000);
        const next = [];
        for (const item of pending) {
          if (performance.now() > deadline) { out.errs.push('panels: deadline reached'); pending = []; break; }
          if (requests++ > 0) await sleep(1000);
          try {
            const detail = await fetchDetail(item.id);
            resetPetBuildCache(detail);
            const panel = detail && Number(detail.id) === item.id ? readPanel(detail) : null;
            if (!detail || !panel) { next.push(item); continue; }
            item.panel = panel;
            if (Number(detail.level)) item.level = Number(detail.level);
            if (Number(detail.battlePower)) item.power = Number(detail.battlePower);
            if (detail.name) item.name = String(detail.name);
            const detailSummonerId = Number(detail._summonerId || detail.summonerId || 0);
            if (Number.isFinite(detailSummonerId) && detailSummonerId > 0) {
              item.summonerId = detailSummonerId;
              const detailSummonerRaceId = Number(detail._summonerRaceId || detail.summonerRaceId || 0);
              if (Number.isFinite(detailSummonerRaceId) && detailSummonerRaceId > 0) item.summonerRaceId = detailSummonerRaceId;
            }
            const attr = readAttr(detail);
            if (attr) item.attr = attr;
            out.panelFetched++;
          } catch (e) {
            out.errs.push('panel-item:' + ((item && item.id) || '?') + ':' + ((e && e.message) || e));
            next.push(item);
          }
        }
        pending = next;
      }
      out.panelFailed = pending.length;
      if (pending.length) out.errs.push('panels: ' + pending.length + ' pets failed');
    }
  } catch (e) { out.errs.push('panels: ' + (e && e.message || e)); }
  try {
    delete window.__aoqiKnownPanels; delete window.__aoqiSkipPanels;
    delete window.__aoqiNeedCards; delete window.__aoqiPanelTargets;
  } catch (e) {}
  if (!window.__aoqiNeedCards) {
    out.cardsSkipped = true;
  } else {
  out.nicknameCards = {owned: [], ownedCount: 0, capacity: 0, maxCapacity: 0};
  try {
    const ncs = SC.getService('NNameCardService');
    if (!ncs) {
      out.errs.push('nick: service missing');
    } else {
      const mats = ncs.materialsMap || {};
      const mine = ncs.myMaterialsMap || {};
      const cards = [];
      for (const k of Object.keys(mine)) {
        const e = mine[k] || {};
        const id = Number(e._materialId || k) || 0;
        const def = mats[k] || mats[String(id)] || {};
        const vals = e.values || {};
        const qty = Number(vals.quantity);
        const used = Number(vals.usedUp);
        let gatheredAt = '';
        try {
          if (e._gatherTime) gatheredAt = new Date(Number(e._gatherTime)).toISOString();
        } catch (e3) {}
        cards.push({
          id: id,
          name: String(def._name || ''),
          description: String(def._description || ''),
          quality: String(def._qualityRule || ''),
          quantity: Number.isFinite(qty) ? qty : 0,
          usedUp: Number.isFinite(used) ? used : 0,
          gatheredAt: gatheredAt
        });
      }
      cards.sort((a, b) => a.id - b.id);
      out.nicknameCards.owned = cards;
      out.nicknameCards.ownedCount = cards.length;
      try {
        const ns = SC.getService('NickNameCardService');
        if (ns) {
          out.nicknameCards.capacity = Number(ns.getNickNameCardCapacity()) || 0;
          out.nicknameCards.maxCapacity = Number(ns.getNickNameMaxCardCapacity()) || 0;
        }
      } catch (e2) { out.errs.push('nick caps: ' + (e2 && e2.message || e2)); }
    }
  } catch (e) { out.errs.push('nick: ' + (e && e.message || e)); }
  }
  return out;
})()
"""


def now_utc() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _history_urls(path: str) -> list[str]:
    """优先按访问时间倒序读 Chromium History 的 urls 表；数据库被占用时用临时副本。"""
    tmp = None
    try:
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            rows = con.execute(
                "select url from urls where url like '%h5qqlogincallback.action%' order by last_visit_time desc limit 20"
            ).fetchall()
            con.close()
            return [r[0] for r in rows]
        except sqlite3.Error:
            fd, tmp = tempfile.mkstemp(prefix="aoqi-history-", suffix=".sqlite")
            os.close(fd)
            shutil.copy2(path, tmp)
            con = sqlite3.connect(tmp)
            rows = con.execute(
                "select url from urls where url like '%h5qqlogincallback.action%' order by last_visit_time desc limit 20"
            ).fetchall()
            con.close()
            return [r[0] for r in rows]
    except Exception:
        return []
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def normalize_panel(raw) -> dict | None:
    """六维面板接受齐全的 life/pa/pd/ma/md/speed；允许 1 级纪念宠的 0 防御，生命须为正。"""
    if not isinstance(raw, dict):
        return None
    panel: dict[str, int | float] = {}
    for k in PANEL_KEYS:
        try:
            v = float(raw.get(k))
        except (TypeError, ValueError):
            return None
        if not (v >= 0) or v in (float("inf"), float("-inf")):
            return None
        panel[k] = int(v) if v.is_integer() else v
    if float(panel["life"]) <= 0:
        return None
    return panel


def load_known_panels(owned_file: str, refresh: bool = False) -> dict[str, dict]:
    """读取上次缓存里仓库精灵的 panel/power/attr，供扫描跳过已取到的详情。"""
    if refresh or not os.path.exists(owned_file):
        return {}
    data = load_json_dict(owned_file)
    raw_pets = data.get("pets")
    if raw_pets is None:
        return {}
    if not isinstance(raw_pets, list):
        raise SystemExit(f"{owned_file}: pets 必须是列表，拒绝按空缓存继续")
    for index, p in enumerate(raw_pets):
        if not isinstance(p, dict):
            raise SystemExit(f"{owned_file}: pets 第 {index} 项必须是对象")
    known: dict[str, dict] = {}
    for p in raw_pets:
        if p.get("bag") != "vip":
            continue
        panel = normalize_panel(p.get("panel"))
        if not panel:
            continue
        info: dict = {"panel": panel}
        if p.get("power"):
            info["power"] = p["power"]
        if p.get("attr"):
            info["attr"] = p["attr"]
        known[str(p.get("id"))] = info
    return known


def parse_needs(raw: str | None, default: str = "owned,pool") -> list[str]:
    """解析 --need 范围；all 展开为全部，保持固定顺序去重。"""
    text = str(raw if raw is not None else default)
    raw_items = [x.strip().lower() for x in text.split(",") if x.strip()]
    alias = {"all": list(NEED_SCOPES), "card": ["cards"], "nickname-cards": ["cards"]}
    wanted: set[str] = set()
    for item in raw_items:
        if item in alias:
            wanted.update(alias[item])
        elif item in NEED_SCOPES:
            wanted.add(item)
        else:
            raise SystemExit(f"未知刷新范围：{item}（可选 {','.join(NEED_SCOPES)},all）")
    if not wanted:
        raise SystemExit("--need 不能为空")
    return [s for s in NEED_SCOPES if s in wanted]


def load_json_dict(path: str) -> dict:
    if not os.path.isfile(path):
        return {}
    try:
        return WRITE_UTILS.load_json_object(path, label="JSON 缓存")
    except ValueError as exc:
        raise SystemExit(f"{exc}；损坏缓存拒绝按空对象覆盖") from exc


def merge_panels(existing: dict | None, new: dict[str, dict], keep_sids: set[str] | None = None) -> dict[str, dict]:
    """合并面板缓存：只更新本次刷新到的 sid，保留其他仍拥有精灵的旧面板。"""
    merged: dict[str, dict] = {}
    if isinstance(existing, dict):
        for sid, panel in existing.items():
            sid_s = str(sid)
            if keep_sids is not None and sid_s not in keep_sids:
                continue
            norm = normalize_panel(panel)
            if norm:
                merged[sid_s] = norm
    merged.update(new)
    return {sid: merged[sid] for sid in sorted(merged, key=lambda x: int(x))}
