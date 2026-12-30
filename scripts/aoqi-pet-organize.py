#!/usr/bin/env python3
"""按时代整理账号精灵背包与仓库。

默认只做只读预览：统计背包与仓库里各时代精灵，给出计划与容量预检；只有
用户点名要求整理并显式传入 ``--apply`` 时才调用接口执行转移：

1. 把背包中非目标时代的精灵放回仓库（``PetDataService.sendPet2Storage``）；
2. 再把仓库中目标时代的精灵取回背包（``PetDataService.sendPet2Package``）。

目标时代默认是最新两个时代（``灵初,神运``）。转移不使用会替换背包精灵的
``PetWarehouseService.sendPetToPackageWithNoPanel``，容量不足时直接拒绝；相邻
请求保持节流，任一步失败即停。账号结果只写到仓库外，不提交入库。

用法::

    python3 scripts/aoqi-pet-organize.py --cdp http://127.0.0.1:9333
    python3 scripts/aoqi-pet-organize.py --cdp http://127.0.0.1:9333 --apply
    python3 scripts/aoqi-pet-organize.py --headless --chromium /path/to/chrome --eras 灵初,神运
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_pet_organize", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-pet-organize.json")
DEFAULT_ERAS = "灵初,神运"

ORGANIZE_JS_TEMPLATE = r"""
(async () => {
  const A = window.AQLib;
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
  const eras = __ERAS__;
  const APPLY = __APPLY__;
  const throttleMs = __THROTTLE_MS__;
  const waitMs = __WAIT_MS__;
  const capacity = Number(pd.getPackCapacity());
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
__WRITE_RESP_CLASSIFIER__
  function classifyMoveResp(res) {
    if (!res) return classifyWriteResp(null, true, false);
    if (res.ok) return classifyWriteResp({r: 1}, true, false);
    const errorText = String(res.error || '');
    if (/timeout|超时/i.test(errorText) || res.timedOut) {
      return classifyWriteResp({__timeout: true}, true, false);
    }
    return classifyWriteResp({__error: errorText || 'move failed'}, true, false);
  }
  const isTargetEra = (name) => {
    const n = String(name || '');
    return eras.some((era) => n.indexOf('[' + era + ']') >= 0);
  };
  const slim = (p) => {
    if (!p || typeof p !== 'object' || Array.isArray(p)) return null;
    return {
      id: Number(p.id || p._nPetId || 0),
      raceId: Number(p.raceId || p._nRaceId || 0),
      name: String(p.name || p._sName || ''),
      level: Number(p.level || p._nLevel || 0),
      isRentPet: !!p.isRentPet
    };
  };
  const out = {
    applied: APPLY,
    eras: eras,
    capacity: capacity,
    packType: PK_PET,
    errors: [],
    initial: {},
    plan: null,
    phaseA: { attempted: 0, moved: [], failed: null },
    phaseB: { attempted: 0, fetched: [], failed: null },
    writeAttempted: 0,
    writeOk: 0,
    ambiguousWrite: 0,
    ambiguousConfirmedWrite: 0,
    ambiguousPendingWrite: 0,
    verifiedByReadback: false,
    warnings: [],
    final: null,
    ok: false
  };

  function mapPetsChecked(list, label) {
    const rows = [];
    if (!Array.isArray(list)) {
      out.errors.push(label + ' 返回不是数组');
      return rows;
    }
    list.forEach((p, idx) => {
      const rec = slim(p);
      if (!rec || !Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !rec.name.trim() || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push(label + '[' + idx + '] 精灵记录非法：' + JSON.stringify(rec));
        return;
      }
      rows.push(rec);
    });
    return rows;
  }
  function listPack() {
    return mapPetsChecked(pd.getMyPets(PK_PET, true), 'pack');
  }
  function listWarehouse() {
    return new Promise((resolve) => {
      let done = false;
      const finish = (v) => {
        if (done) return;
        done = true;
        clearTimeout(t);
        resolve(v);
      };
      const t = setTimeout(() => finish({ timeout: true, list: [], error: 'viewAllPetInWarehouse timeout' }), waitMs);
      try {
        ws.viewAllPetInWarehouse((list) => finish({ list: mapPetsChecked(list, 'warehouse') }));
      } catch (e) {
        finish({ list: [], error: (e && e.message) || String(e) });
      }
    });
  }
  function describe(pack, warehouse) {
    const packNew = pack.filter((p) => isTargetEra(p.name));
    const packOld = pack.filter((p) => !isTargetEra(p.name));
    const whNew = warehouse.filter((p) => isTargetEra(p.name));
    const whOld = warehouse.filter((p) => !isTargetEra(p.name));
    return {
      packCount: pack.length,
      packTargetEraCount: packNew.length,
      packOtherEraCount: packOld.length,
      packRentCount: pack.filter((p) => p.isRentPet).length,
      warehouseCount: warehouse.length,
      warehouseTargetEraCount: whNew.length,
      warehouseOtherEraCount: whOld.length,
      packOtherEra: packOld,
      warehouseTargetEra: whNew,
      packTargetEraIds: packNew.map((p) => p.id)
    };
  }
  function waitSeq(action) {
    return new Promise((resolve) => {
      let done = false;
      const cleanup = () => {
        if (evt) {
          try { pd.removeEventListener(evt, onEvt); } catch (e) {}
        }
        clearTimeout(t);
      };
      const onEvt = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ ok: true, param: (e && e.param) || null });
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ ok: false, error: 'PACK_SEQUENCE_UPDATE timeout' });
      }, waitMs);
      try {
        if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
        pd.addEventListener(evt, onEvt);
        action();
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ ok: false, error: (e && e.message) || String(e) });
      }
    });
  }

  if (PK_PET !== 0 || !evt || !Number.isFinite(capacity) || capacity <= 0) {
    out.errors.push('bad constants: PK_PET=' + PK_PET + ', evt=' + evt + ', capacity=' + capacity);
    return out;
  }

  const pack0 = listPack();
  const wh0res = await listWarehouse();
  if (wh0res.error) out.errors.push('initial warehouse: ' + wh0res.error);
  if (out.errors.length) return out;
  const wh0 = wh0res.list || [];
  const d0 = describe(pack0, wh0);
  out.initial = {
    packCount: d0.packCount,
    packTargetEraCount: d0.packTargetEraCount,
    packOtherEraCount: d0.packOtherEraCount,
    packRentCount: d0.packRentCount,
    warehouseCount: d0.warehouseCount,
    warehouseTargetEraCount: d0.warehouseTargetEraCount,
    warehouseOtherEraCount: d0.warehouseOtherEraCount,
    packOtherEraIds: d0.packOtherEra.map((p) => p.id),
    packTargetEraIds: d0.packTargetEraIds,
    warehouseTargetEraIds: d0.warehouseTargetEra.map((p) => p.id)
  };
  const projectedPackCount = d0.packTargetEraCount + d0.warehouseTargetEraCount;
  out.plan = {
    toStorageCount: d0.packOtherEra.length,
    toBagCount: d0.warehouseTargetEra.length,
    stayInPackCount: d0.packTargetEraCount,
    projectedPackCount: projectedPackCount,
    capacity: capacity,
    toStorage: d0.packOtherEra,
    toBag: d0.warehouseTargetEra
  };

  if (d0.packRentCount > 0) out.errors.push('pack contains rent pets: ' + d0.packRentCount);
  if (projectedPackCount > capacity) {
    out.errors.push('final pack would exceed capacity: ' + projectedPackCount + ' > ' + capacity);
  }
  if (out.errors.length) return out;
  if (!APPLY) {
    out.ok = true;
    return out;
  }

  for (const pet of d0.packOtherEra) {
    out.phaseA.attempted++;
    const packCheck = listPack();
    if (out.errors.length) {
      out.phaseA.failed = { id: pet.id, name: pet.name, error: 'pack 读取异常' };
      break;
    }
    if (!packCheck.some((p) => p.id === pet.id)) {
      out.phaseA.failed = { id: pet.id, name: pet.name, error: 'not in pack before move' };
      break;
    }
    const res = await waitSeq(() => pd.sendPet2Storage(pet.id, PK_PET));
    out.writeAttempted++;
    const wst = classifyMoveResp(res);
    if (wst.ok) out.writeOk++;
    else if (wst.ambiguous) { out.ambiguousWrite++; out.ambiguousPendingWrite++; }
    if (!res.ok) {
      let confirmed = false;
      if (wst.ambiguous) {
        await sleep(300);
        const afterPack = listPack();
        if (out.errors.length) {
          out.phaseA.failed = { id: pet.id, name: pet.name, error: '写后 pack 读取异常' };
          break;
        }
        if (!afterPack.some((p) => p.id === pet.id)) {
          confirmed = true;
          out.ambiguousConfirmedWrite++;
          out.ambiguousPendingWrite = Math.max(0, Number(out.ambiguousPendingWrite || 0) - 1);
          out.verifiedByReadback = true;
          out.warnings.push('写响应不确定（' + String(wst.error || res.error || 'unknown') + '），但写后回读已确认成功');
        }
      }
      if (!confirmed) {
        out.phaseA.failed = { id: pet.id, name: pet.name, error: res.error };
        break;
      }
    }
    if (throttleMs > 0) await sleep(throttleMs);
    const afterMovePack = listPack();
    if (out.errors.length) {
      out.phaseA.failed = { id: pet.id, name: pet.name, error: '写后 pack 读取异常' };
      break;
    }
    if (afterMovePack.some((p) => p.id === pet.id)) {
      out.phaseA.failed = { id: pet.id, name: pet.name, error: 'still in pack after move' };
      break;
    }
    out.phaseA.moved.push(pet);
  }
  if (out.phaseA.failed) {
    out.errors.push('phaseA stopped: ' + JSON.stringify(out.phaseA.failed));
    return out;
  }

  const wh1res = await listWarehouse();
  if (wh1res.error) {
    out.errors.push('warehouse after phaseA: ' + wh1res.error);
    return out;
  }
  if (out.errors.length) return out;
  const wh1 = wh1res.list || [];
  const packAfterA = listPack();
  if (out.errors.length) return out;
  const packIds = new Set(packAfterA.map((p) => p.id));
  const fetchList = wh1.filter((p) => isTargetEra(p.name) && !packIds.has(p.id));
  for (const pet of fetchList) {
    out.phaseB.attempted++;
    const packBeforeFetch = listPack();
    if (out.errors.length) {
      out.phaseB.failed = { id: pet.id, name: pet.name, error: 'pack 读取异常' };
      break;
    }
    if (packBeforeFetch.length >= capacity) {
      out.phaseB.failed = { id: pet.id, name: pet.name, error: 'pack full before fetch' };
      break;
    }
    const res = await waitSeq(() => pd.sendPet2Package(pet.id, PK_PET));
    out.writeAttempted++;
    const wst = classifyMoveResp(res);
    if (wst.ok) out.writeOk++;
    else if (wst.ambiguous) { out.ambiguousWrite++; out.ambiguousPendingWrite++; }
    if (!res.ok) {
      let confirmed = false;
      if (wst.ambiguous) {
        await sleep(300);
        const afterFetch = listPack();
        if (out.errors.length) {
          out.phaseB.failed = { id: pet.id, name: pet.name, error: '写后 pack 读取异常' };
          break;
        }
        if (afterFetch.some((p) => p.id === pet.id)) {
          confirmed = true;
          out.ambiguousConfirmedWrite++;
          out.ambiguousPendingWrite = Math.max(0, Number(out.ambiguousPendingWrite || 0) - 1);
          out.verifiedByReadback = true;
          out.warnings.push('写响应不确定（' + String(wst.error || res.error || 'unknown') + '），但写后回读已确认成功');
        }
      }
      if (!confirmed) {
        out.phaseB.failed = { id: pet.id, name: pet.name, error: res.error };
        break;
      }
    }
    if (throttleMs > 0) await sleep(throttleMs);
    const fetchPack = listPack();
    if (out.errors.length) {
      out.phaseB.failed = { id: pet.id, name: pet.name, error: '写后 pack 读取异常' };
      break;
    }
    if (!fetchPack.some((p) => p.id === pet.id)) {
      out.phaseB.failed = { id: pet.id, name: pet.name, error: 'not in pack after fetch' };
      break;
    }
    packIds.add(pet.id);
    out.phaseB.fetched.push(pet);
  }
  if (out.phaseB.failed) out.errors.push('phaseB stopped: ' + JSON.stringify(out.phaseB.failed));

  const packFinal = listPack();
  const whFinalRes = await listWarehouse();
  if (whFinalRes.error) out.errors.push('final warehouse: ' + whFinalRes.error);
  const whFinal = whFinalRes.list || [];
  const df = describe(packFinal, whFinal);
  out.final = {
    packCount: df.packCount,
    packTargetEraCount: df.packTargetEraCount,
    packOtherEraCount: df.packOtherEraCount,
    warehouseCount: df.warehouseCount,
    warehouseTargetEraCount: df.warehouseTargetEraCount,
    warehouseOtherEraCount: df.warehouseOtherEraCount,
    remainingPackOtherEraIds: df.packOtherEra.map((p) => p.id),
    remainingWarehouseTargetEraIds: df.warehouseTargetEra.map((p) => p.id)
  };
  if (out.final.packOtherEraCount !== 0) {
    out.errors.push('final pack still has non-target-era pets: ' + out.final.packOtherEraCount);
  }
  if (out.final.warehouseTargetEraCount !== 0) {
    out.errors.push('final warehouse still has target-era pets: ' + out.final.warehouseTargetEraCount);
  }
  out.ok = out.errors.length === 0 && !out.phaseA.failed && !out.phaseB.failed;
  return out;
})()
"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_pet_organize", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


parse_eras = WRITE_UTILS.parse_eras


def build_organize_js(eras: list[str], apply: bool, throttle_ms: int, wait_ms: int) -> str:
    template = WRITE_UTILS.inject_write_resp_classifier(ORGANIZE_JS_TEMPLATE)
    return (
        template.replace("__ERAS__", json.dumps(eras, ensure_ascii=False))
        .replace("__APPLY__", "true" if apply else "false")
        .replace("__THROTTLE_MS__", str(max(0, int(throttle_ms))))
        .replace("__WAIT_MS__", str(max(1000, int(wait_ms))))
    )


def summarize(val: dict) -> dict:
    counts = WRITE_UTILS.summarize_write_counts(
        val.get("writeAttempted"), val.get("writeOk"),
        val.get("ambiguousWrite"), val.get("ambiguousConfirmedWrite"),
    )
    if val.get("applied"):
        return {
            "ok": val.get("ok"),
            "applied": True,
            "movedToStorage": len((val.get("phaseA") or {}).get("moved") or []),
            "fetchedToBag": len((val.get("phaseB") or {}).get("fetched") or []),
            "failed": (val.get("phaseA") or {}).get("failed") or (val.get("phaseB") or {}).get("failed"),
            "final": val.get("final"),
            "writeAttempted": counts["writeAttempted"],
            "writeOk": counts["writeOk"],
            "ambiguousWrite": counts["ambiguousWrite"],
            "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
            "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
            "verifiedByReadback": bool(val.get("verifiedByReadback")),
            "warnings": val.get("warnings") or [],
            "errors": val.get("errors") or [],
        }
    plan = val.get("plan") or {}
    return {
        "ok": val.get("ok"),
        "applied": False,
        "toStorage": plan.get("toStorageCount"),
        "toBag": plan.get("toBagCount"),
        "stayInPack": plan.get("stayInPackCount"),
        "projectedPackCount": plan.get("projectedPackCount"),
        "capacity": val.get("capacity"),
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(val.get("verifiedByReadback")),
        "warnings": val.get("warnings") or [],
        "errors": val.get("errors") or [],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按时代整理精灵背包与仓库（默认只读预览，--apply 才执行转移）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument(
        "--headless",
        action="store_true",
        help="改用保存的账号凭据另起无头浏览器；会重新换会话，仅用户允许时使用",
    )
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--eras", default=DEFAULT_ERAS, help=f"保留在背包的目标时代，逗号分隔（默认 {DEFAULT_ERAS}）")
    ap.add_argument("--apply", action="store_true", help="执行转移；不传时只读预览计划，不改账号")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻转移请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待仓库列表与转移事件回包的毫秒数（默认 8000）")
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
        val = client.eval(build_organize_js(eras, bool(args.apply), args.throttle_ms, args.wait_ms))
    val["schema"] = "aoqi-pet-organize/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    WRITE_UTILS.finalize_write_result(val, action="请先只读复核整理结果")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, val, indent=1)
    summary = summarize(val)
    summary["out"] = out_path
    summary["elapsedSec"] = val.get("elapsedSec")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if val.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())