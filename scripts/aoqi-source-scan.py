#!/usr/bin/env python3
"""只读采集账号在灵初 / 神运两个时代的源兽神觉养成状态。

默认只查询最新两个时代（`[灵初]`、`[神运]`）的精灵：背包精灵直接读
`PetDataService.getMyPets` 的 `petSacredEquipment`；仓库先用
`PetWarehouseService.viewAllPetInWarehouse` 按名字过滤时代，再逐只调用
`PetDataService.viewSinglePet` 只读详情，避免把旧时代仓库精灵全部请求一遍。
结果写到仓库外的 JSON，账号数据不入库。

用法::

    python3 scripts/aoqi-source-scan.py --cdp http://127.0.0.1:9333
    python3 scripts/aoqi-source-scan.py --headless --chromium /path/to/chrome
    python3 scripts/aoqi-source-scan.py --eras 灵初,神运 --out ../aoqi-source-state.json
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_source_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-source-state.json")
DEFAULT_ERAS = "灵初,神运"

SCAN_JS_TEMPLATE = r"""
(async () => {
  const A = window.AQLib;
__PET_DATA_HELPERS__
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const ss = SC.getService('SacredEquipmentService');
  const eras = __ERAS__;
  const throttleMs = __THROTTLE_MS__;
  const out = {
    pets: [],
    errs: [],
    eras: eras,
    packCount: 0,
    packTargeted: 0,
    packSkippedOldEra: 0,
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
  const inEra = (name) => {
    const n = String(name || '');
    return eras.some((era) => n.indexOf('[' + era + ']') >= 0);
  };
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
      const se = p.petSacredEquipment || null;
    let slots = [];
    if (se && se.slots) {
      slots = se.slots.map((s) => {
        const info = s.sacredEquipmentInfo || {};
        let curPower = null;
        let nextPowerGain = null;
        let maxPower = null;
        try {
          const cur = ss.getStageLevelDefineBySlot(s, s.stageLevel);
          const nxt = ss.getStageLevelDefineBySlot(s, Math.min(s.stageLevel + 1, s.maxStageLevel));
          const mx = ss.getStageLevelDefineBySlot(s, s.maxStageLevel);
          curPower = Number(cur._battlePower);
          nextPowerGain = Number(nxt._battlePower) - Number(cur._battlePower);
          maxPower = Number(mx._battlePower);
        } catch (e) {
          out.errs.push('stagePower:' + (e && e.message || e));
        }
        return {
          defineId: s.defineId || info.defineId,
          equipmentName: s.equipmentName || info.name || '',
          sourceId: info.sourceId || (info.itemInfo && info.itemInfo.sourceId) || '',
          desc: info.desc || (info.itemInfo && info.itemInfo.desc) || '',
          starLevel: s.starLevel,
          stageLevel: s.stageLevel,
          maxStarLevel: s.maxStarLevel || info.maxStarLevel,
          maxStageLevel: s.maxStageLevel || info.maxStageLevel,
          starUpgradePlanId: s.starUpgradePlanId,
          stageUpgradePlanId: s.stageUpgradePlanId,
          isStarLevelMax: s.isStarLevelMax,
          isStageLevelMax: s.isStageLevelMax,
          stageCurPower: curPower,
          stageNextPowerGain: nextPowerGain,
          stageMaxPower: maxPower
        };
      });
    }
    seen[key] = 1;
    out.pets.push({
      raceId: rid,
      id: pid,
      name: name,
      level: Number(p.level || p._nLevel || 0),
      power: Number(p.battlePower || p._nBattlePower || 0),
      bag: bag,
      place: p.place,
      sacredStr: String(p.petSacredEquipmentStr || ''),
      slotLength: se ? Number(se.slotLength || 0) : 0,
      slots: slots
    });
    return true;
    } catch (e) {
      out.errs.push('pet:' + bag + ':' + ((e && e.message) || e));
      return false;
    }
  }
  try {
    const pack = pd.getMyPets(0, false) || [];
    out.packCount = pack.length;
    for (let i = 0; i < pack.length; i++) {
      const p = pack[i];
      try {
        if (inEra(p && (p.name || p._sName))) {
          out.packTargeted++;
          slim(p, 'pack');
        } else {
          out.packSkippedOldEra++;
        }
      } catch (e) { out.errs.push('pack:item ' + i + ':' + ((e && e.message) || e)); }
    }
  } catch (e) { out.errs.push('pack: ' + (e && e.message || e)); }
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
    out.viewSinglePetEvent = String(evType);
    if (evType) {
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
  try {
    const items = ss.getSacredEquipmentItemInfos() || [];
    out.items = items.map((it) => ({
      defineId: it._defineId,
      name: it._name,
      isOnline: it._isOnline,
      desc: it._desc,
      sourceId: it._sourceId
    }));
  } catch (e) { out.errs.push('items: ' + (e && e.message || e)); }
  return out;
})()
"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_source_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


parse_eras = WRITE_UTILS.parse_eras


def build_scan_js(eras: list[str], throttle_ms: int) -> str:
    return SCAN_JS_TEMPLATE.replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS).replace(
        "__ERAS__", json.dumps(eras, ensure_ascii=False)).replace(
        "__THROTTLE_MS__", str(max(0, int(throttle_ms)))
    )


def scan_result_ok(val) -> bool:
    return (isinstance(val, dict) and isinstance(val.get("pets"), list)
            and not (val.get("errs") or []) and not val.get("warehouseFailed"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="只读采集灵初 / 神运精灵的源兽神觉养成状态")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument(
        "--headless",
        action="store_true",
        help="改用保存的账号凭据另起无头浏览器；会重新换会话，仅用户允许时使用",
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
        val = client.eval(build_scan_js(eras, args.throttle_ms))
    if not isinstance(val, dict):
        print(json.dumps({"ok": False, "error": "扫描结果不是 JSON 对象", "out": out_path,
                          "outPreserved": os.path.exists(out_path)}, ensure_ascii=False))
        return 2
    val["schema"] = "aoqi-source-state/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    ok = scan_result_ok(val)
    persisted = WRITE_UTILS.write_scan_snapshot(out_path, val, ok=ok)
    summary = {
        "out": out_path,
        "pets": len(val.get("pets") or []),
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