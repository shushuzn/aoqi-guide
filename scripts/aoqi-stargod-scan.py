#!/usr/bin/env python3
"""只读采集账号在灵初 / 神运两个时代的星神养成状态与候选算法所需配置。

复用 `aoqi-source-scan.py` 的时代过滤方式：背包精灵直接读 `PetDataService.getMyPets`，
仓库先用 `PetWarehouseService.viewAllPetInWarehouse` 按名字过滤时代，再逐只调用
`PetDataService.viewSinglePet` 只读详情，避免把旧时代仓库精灵全部请求一遍。

同时只读采集：
- 普通槽 / 万变槽的实际星神、品质与等级（规避空槽与万变槽 getter 抛错）；
- 星神条目配置（品质、类型、是否限定）与星神类型职业排除表；
- 每只精灵的官方推荐红星列表（`IdealPetService.getHypotheticalPet`）；
- 账号背包中红星的现有库存。

结果写到仓库外的 JSON，账号数据不入库。

用法::

    python3 scripts/aoqi-stargod-scan.py --cdp http://127.0.0.1:9333
    python3 scripts/aoqi-stargod-scan.py --headless --chromium /path/to/chrome
    python3 scripts/aoqi-stargod-scan.py --eras 灵初,神运 --out ../aoqi-stargod-state.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_stargod_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_spirits_index():
    path = os.path.join(HERE, "aoqi-spirits-index.py")
    spec = importlib.util.spec_from_file_location("aoqi_spirits_index_for_stargod_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-stargod-state.json")
DEFAULT_ERAS = "灵初,神运"

SCAN_JS_TEMPLATE = r"""
(async () => {
  const A = window.AQLib;
__PET_DATA_HELPERS__
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sgs = SC.getService('StarGodItemService');
  const dict = SC.getService('PetDictionaryDataService');
  const ideal = SC.getService('IdealPetService');
  const eras = __ERAS__;
  const indexEraNames = new Set((__INDEX_ERA_NAMES__ || []).map((x) => String(x || '').replace(/\s+/g, '')));
  const throttleMs = __THROTTLE_MS__;
  const out = {
    pets: [],
    items: [],
    typeRestrictions: {},
    inventory: {},
    errs: [],
    eras: eras,
    packCount: 0,
    packTargeted: 0,
    warehouseCount: 0,
    warehouseTargeted: 0,
    warehouseSkippedOldEra: 0,
    warehouseFetched: 0,
    warehouseFailed: 0
  };
  const petDataHydration = await ensurePetDataHydrated(pd);
  out.petData = petDataHydration;
  if (!petDataHydration.ok) out.errs.push('petdata:' + petDataHydration.error);
  const seen = {};
  const itemQuality = {};
  const recCache = {};
  const inEra = (name) => {
    const raw = String(name || '');
    if (indexEraNames.has(raw.replace(/\s+/g, ''))) return true;
    return eras.some((era) => raw.indexOf('[' + era + ']') >= 0);
  };
  function collectItems() {
    const ids = new Set();
    for (let id = 1; id <= 200; id++) ids.add(id);
    for (const key of ['GOLD_STARGOD_IDS', 'RED_STARGOD_IDS', 'RED_STARGOD_LIMITED_IDS', 'GOD_JOB_PET_STARGOD_IDS']) {
      try {
        const arr = sgs[key] || [];
        for (const val of arr) {
          const id = Number((val && (val.id || val.defineId)) || val || 0);
          if (id > 0) ids.add(id);
        }
      } catch (e) { out.errs.push('items:ids:' + key + ':' + (e && e.message || e)); }
    }
    for (const id of Array.from(ids).sort((a, b) => a - b)) {
      let it = null;
      try { it = sgs.getStarGodItemById(id); } catch (e) { continue; }
      if (!it) continue;
      try {
        const typeId = Number(it._starGodType || 0);
        const entry = {
          id: id,
          name: String(it._name || it.name || ''),
          quality: Number(it._quality || 0),
          starGodType: typeId,
          changeable: typeId === 24 || typeId === 25,
          limited: !!it._limited,
          description: String(it._description || '')
        };
        out.items.push(entry);
        itemQuality[id] = entry.quality;
      } catch (e) { out.errs.push('items:entry:' + id + ':' + (e && e.message || e)); }
    }
    out.items.sort((a, b) => a.id - b.id);
  }
  function collectTypes() {
    try {
      const raw = sgs.getStarGodTypeData() || [];
      const list = Array.isArray(raw) ? raw : Object.values(raw);
      for (let i = 0; i < list.length; i++) {
        try {
          const t = list[i];
          const id = Number(t && (t._id || t.id) || 0);
          if (!id) continue;
          out.typeRestrictions[String(id)] = {
            id: id,
            name: String(t._name || t.name || ''),
            limitJobExclusion: (t._limitJobExclusion || []).map(Number)
          };
        } catch (e) { out.errs.push('types:item ' + i + ':' + (e && e.message || e)); }
      }
    } catch (e) { out.errs.push('types:' + (e && e.message || e)); }
  }
  function collectInventory() {
    for (const it of out.items) {
      if (it.quality !== 6 || it.changeable) continue;
      try {
        const qty = Number(sgs.getMyItemQuantityById(it.id) || 0);
        if (qty > 0) out.inventory[String(it.id)] = qty;
      } catch (e) { out.errs.push('qty:' + it.id + ':' + (e && e.message || e)); }
    }
  }
  function recRed(rid) {
    if (Object.prototype.hasOwnProperty.call(recCache, rid)) return recCache[rid];
    let defs = [];
    try {
      if (ideal && ideal.hasConfig(rid)) {
        const terms = (A.IdealPetEraTemplate && A.IdealPetEraTemplate._allValues) || [];
        const term = terms.find((t) => Number(t.dataIndex) === 7)
          || terms.find((t) => String(t.name || '').indexOf('推荐红星') >= 0);
        if (term) {
          const hp = ideal.getHypotheticalPet(rid, [term]);
          const rawDefs = hp && hp.stargod && hp.stargod.getFullDefines ? hp.stargod.getFullDefines() : [];
          defs = Array.from(new Set((rawDefs || []).map(Number).filter(Boolean)));
        }
      }
    } catch (e) {
      out.errs.push('recRed:' + rid + ':' + (e && e.message || e));
    }
    recCache[rid] = defs;
    return defs;
  }
  function slim(p, bag) {
    try {
      if (!p) return false;
      resetPetBuildCache(p);
      const rid = Number(p.raceId || p._nRaceId || 0);
      const pid = Number(p.id || p._nPetId || 0);
      const name = String(p.name || p._sName || '');
      if (!rid || !pid) return false;
      if (!inEra(name)) return false;
      const key = bag + ':' + pid;
      if (seen[key]) return false;
      let jobs = [];
    try {
      const d = dict.getDataItemByRaceId(rid);
      jobs = ((d && d.jobs) || []).map(Number);
    } catch (e) { out.errs.push('jobs:' + rid + ':' + (e && e.message || e)); }
    let sg = null;
    try { sg = p.starGod || null; } catch (e) { out.errs.push('sg:' + name + ':' + (e && e.message || e)); }
    const slots = [];
    try {
      if (sg && sg.slots) {
        for (const s of sg.slots) {
          const st = Number(s.state || 0);
          let quality = 0;
          let isMaxLevel = false;
          let exp = 0;
          if (st) {
            try { quality = Number(s.quality || 0); } catch (e) { quality = 0; }
            try { isMaxLevel = !!s.isMaxLevel; } catch (e) {}
            try { exp = Number(s.exp || 0); } catch (e) {}
          }
          const defineId = Number(s._defineId || 0);
          if (!quality && defineId && itemQuality[defineId]) quality = itemQuality[defineId];
          const changeable = !!s._changeable || Number(s._defineIdSource || 0) === 79
            || Number(s._defineIdSource || 0) === 80;
          slots.push({
            index: Number(s._index),
            state: st,
            defineId: defineId,
            defineIdSource: st ? Number(s._defineIdSource || 0) : 0,
            level: st ? Number(s._level || 0) : 0,
            isMaxLevel: isMaxLevel,
            exp: exp,
            quality: quality,
            changeable: changeable
          });
        }
      }
    } catch (e) { out.errs.push('slots:' + name + ':' + (e && e.message || e)); }
    let uniq = [];
    try { uniq = Array.from(p.starGodUniquePack || []).map(Number); } catch (e) {}
    seen[key] = 1;
    out.pets.push({
      raceId: rid,
      id: pid,
      name: name,
      level: Number(p.level || p._nLevel || 0),
      power: Number(p.battlePower || p._nBattlePower || 0),
      bag: bag,
      place: p.place,
      jobs: jobs.filter((j) => j > 0),
      starGodUniquePack: uniq,
      starGodUnLockPack: Number(p.starGodUnLockPack || 0),
      slots: slots,
      recommendedRed: recRed(rid)
    });
    return true;
    } catch (e) {
      out.errs.push('pet:' + bag + ':' + ((e && e.message) || e));
      return false;
    }
  }
  collectItems();
  collectTypes();
  collectInventory();
  try {
    const pack = pd.getMyPets(0, false) || [];
    out.packCount = pack.length;
    for (let i = 0; i < pack.length; i++) {
      const p = pack[i];
      try {
        if (inEra(p && (p.name || p._sName))) {
          out.packTargeted++;
          slim(p, 'pack');
        }
      } catch (e) { out.errs.push('pack:item ' + i + ':' + ((e && e.message) || e)); }
    }
  } catch (e) { out.errs.push('pack:' + (e && e.message || e)); }
  try {
    const listed = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({timeout: true, list: []}), 8000);
      try {
        ws.viewAllPetInWarehouse((l) => finish({list: l || []}));
      } catch (e) { finish({err: (e && e.message) || String(e), list: []}); }
    });
    if (listed.timeout) out.errs.push('warehouse: timeout');
    if (listed.err) out.errs.push('warehouse: ' + listed.err);
    const wl = Array.isArray(listed.list) ? listed.list : [];
    out.warehouseCount = wl.length;
    const targeted = [];
    for (let i = 0; i < wl.length; i++) {
      try {
        const it = wl[i];
        if (inEra(it && (it._sName || it.name))) targeted.push(it);
      } catch (e) { out.errs.push('warehouse:list ' + i + ':' + ((e && e.message) || e)); }
    }
    out.warehouseTargeted = targeted.length;
    out.warehouseSkippedOldEra = wl.length - targeted.length;
    const evType = A.PetDataEvent && A.PetDataEvent.VIEW_SINGLE_PET;
    if (!evType) out.errs.push('no VIEW_SINGLE_PET event');
    else {
      for (let i = 0; i < targeted.length; i++) {
        try {
          const item = targeted[i];
          const id = Number(item._nPetId || 0);
          if (!id) { out.warehouseFailed++; continue; }
          const pet = await new Promise((resolve) => {
            let done = false;
            const finish = (v) => {
              if (done) return;
              done = true;
              try { pd.removeEventListener(evType, onEvt); } catch (e) {}
              clearTimeout(t);
              resolve(v);
            };
            const onEvt = (e) => finish((e && e.param && e.param.pet) || null);
            const t = setTimeout(() => finish(null), 6000);
            try {
              pd.addEventListener(evType, onEvt);
              pd.viewSinglePet(id);
            } catch (e) { finish(null); }
          });
          if (pet && slim(pet, 'vip')) out.warehouseFetched++;
          else out.warehouseFailed++;
        } catch (e) { out.warehouseFailed++; out.errs.push('warehouse:item ' + i + ':' + ((e && e.message) || e)); }
        if (throttleMs > 0) await new Promise((r) => setTimeout(r, throttleMs));
      }
    }
  } catch (e) { out.errs.push('warehouse outer: ' + (e && e.message || e)); }
  return out;
})()
"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_stargod_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


parse_eras = WRITE_UTILS.parse_eras


def load_index_era_names(eras: list[str]) -> list[str]:
    return _load_spirits_index().index_names_for_eras(eras)


def build_scan_js(eras: list[str], throttle_ms: int,
                  index_era_names: list[str] | None = None) -> str:
    era_names = sorted({str(x) for x in (index_era_names or []) if str(x)})
    return SCAN_JS_TEMPLATE.replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS).replace(
        "__ERAS__", json.dumps(eras, ensure_ascii=False)).replace(
        "__INDEX_ERA_NAMES__", json.dumps(era_names, ensure_ascii=False)).replace(
        "__THROTTLE_MS__", str(max(0, int(throttle_ms)))
    )


def scan_result_ok(val) -> bool:
    return (isinstance(val, dict) and isinstance(val.get("pets"), list)
            and not (val.get("errs") or []) and not val.get("warehouseFailed"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="只读采集灵初 / 神运精灵的星神养成状态与官方推荐红星")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument(
        "--headless",
        action="store_true",
        help="复用共享无头登录会话（首次自动启动，不重复登录）",
    )
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--eras", default=DEFAULT_ERAS, help=f"只采集这些时代的精灵，逗号分隔（默认 {DEFAULT_ERAS}）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="仓库逐只 viewSinglePet 的间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    eras = parse_eras(args.eras)
    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    with client:
        val = client.eval(build_scan_js(eras, args.throttle_ms, index_era_names=load_index_era_names(eras)))
    if not isinstance(val, dict):
        print(json.dumps({"ok": False, "error": "扫描结果不是 JSON 对象", "out": out_path,
                          "outPreserved": os.path.exists(out_path)}, ensure_ascii=False))
        return 2
    val["schema"] = "aoqi-stargod-state/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    ok = scan_result_ok(val)
    persisted = WRITE_UTILS.write_scan_snapshot(out_path, val, ok=ok)
    summary = {
        "out": out_path,
        "pets": len(val.get("pets") or []),
        "items": len(val.get("items") or []),
        "typeRestrictions": len(val.get("typeRestrictions") or {}),
        "inventoryKinds": len(val.get("inventory") or {}),
        "packTargeted": val.get("packTargeted"),
        "warehouseTargeted": val.get("warehouseTargeted"),
        "warehouseSkippedOldEra": val.get("warehouseSkippedOldEra"),
        "warehouseFetched": val.get("warehouseFetched"),
        "warehouseFailed": val.get("warehouseFailed"),
        "errs": val.get("errs"),
        "elapsedSec": val.get("elapsedSec"),
    }
    summary["ok"] = ok
    if persisted.get("failedOut"):
        summary["failedOut"] = persisted["failedOut"]
    if not ok:
        summary["outPreserved"] = persisted["outPreserved"]
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())