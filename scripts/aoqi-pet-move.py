#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-move.py 在仓库与背包之间转移指定精灵（默认取回背包）。

默认取回背包走 `PetDataService.sendPet2Package(pi, 0)`，`--direction storage` 放回仓库走
`PetDataService.sendPet2Storage(pi, 0)`。默认只读预览；只有显式 `--apply --user-said <用户原话>`
才写入：写前实时读取背包 + 仓库确认精灵当前位置，写后重新读取背包 + 仓库回读校验；结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_pet_move", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-pet-move.json")


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wait_ready_js(timeout_ms: int = 15000) -> str:
    return f"""(() => {{
  const deadline = Date.now() + {int(timeout_ms)};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  return (async () => {{
    let lastErr = '';
    while (Date.now() < deadline) {{
      try {{
        const A = window.AQLib;
        const SC = A && A.ServiceContainer;
        if (!A || !SC) throw new Error('AQLib/ServiceContainer 未就绪');
        const pd = SC.getService('PetDataService');
        const ws = SC.getService('PetWarehouseService');
        const ps = pd && pd.getMyPets(0, false);
        if (ws && Array.isArray(ps)) return {{ ok: true, packCount: ps.length }};
      }} catch (e) {{ lastErr = String(e && e.message || e); }}
      await sleep(200);
    }}
    return {{ ok: false, error: '等待服务就绪超时: ' + lastErr }};
  }})();
}})()"""


MOVE_JS_TEMPLATE = r"""(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const pd = SC && SC.getService('PetDataService');
  const ws = SC && SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const waitMs = Math.max(1000, Number(cfg.waitMs) || 8000);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const out = {ok: false, moved: false, response: null, after: null, errors: []};
  if (!A || !SC || !pd || !ws || PK_PET !== 0) {
    out.errors.push('服务或常量未就绪: PK_PET=' + PK_PET);
    return out;
  }
  const slim = (p, bag) => ({
    id: Number((p && (p.id || p._nPetId)) || 0),
    raceId: Number((p && p.raceId) || 0),
    name: String((p && (p.name || p._sName)) || ''),
    level: Number((p && p.level) || 0),
    bag: bag,
  });
  const mapPetsChecked = (list, bag, label) => {
    const rows = [];
    if (!Array.isArray(list)) { out.errors.push(label + ' 返回不是数组'); return rows; }
    list.forEach((p, idx) => {
      const rec = slim(p, bag);
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push(label + '[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      rows.push(rec);
    });
    return rows;
  };
  const listPack = () => mapPetsChecked(pd.getMyPets(PK_PET, false), 'pack', 'pack');
  const listWarehouse = () => new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
    const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), waitMs);
    try { ws.viewAllPetInWarehouse((list) => finish({list: mapPetsChecked(list, 'vip', 'warehouse')})); }
    catch (e) { finish({__error: (e && e.message) || String(e)}); }
  });
  const waitSeq = (action) => new Promise((resolve) => {
    const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
    let done = false;
    const onEvt = () => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} clearTimeout(t); resolve({ok: true}); };
    const t = setTimeout(() => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} resolve({ok: false, error: 'PACK_SEQUENCE_UPDATE timeout'}); }, waitMs);
    try {
      if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
      pd.addEventListener(evt, onEvt);
      action();
    } catch (e) { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e2) {} clearTimeout(t); resolve({ok: false, error: (e && e.message) || String(e)}); }
  });
  const pi = Number(cfg.pi);
  const dir = cfg.dir === 'storage' ? 'storage' : 'pack';
  const packBefore = listPack();
  if (out.errors.length) { out.errors.push('写前背包读取异常，未发送精灵转移请求'); return out; }
  const capacity = Number(pd.getPackCapacity());
  out.packCount = packBefore.length;
  out.capacity = Number.isFinite(capacity) ? capacity : null;
  const inPackBefore = packBefore.some((p) => p.id === pi);
  if (dir === 'storage') {
    if (!inPackBefore) {
      out.response = {ok: true, skipped: 'already_in_storage'};
      out.moved = true;
    } else {
      const res = await waitSeq(() => pd.sendPet2Storage(pi, PK_PET));
      out.response = res;
      out.moved = !!res.ok;
      if (!res.ok) out.errors.push('放回仓库失败: ' + (res.error || 'timeout'));
    }
  } else if (!inPackBefore && Number.isFinite(capacity) && capacity > 0 && packBefore.length >= capacity) {
    out.response = {ok: false, skipped: 'pack_full', error: `背包已满 (${packBefore.length}/${capacity})`};
    out.errors.push('背包空间已满，未发送取回请求；请先用本脚本 --direction storage --pet-id <背包实例id> 放回精灵腾位');
  } else if (!inPackBefore) {
    const res = await waitSeq(() => pd.sendPet2Package(pi, PK_PET));
    out.response = res;
    out.moved = !!res.ok;
    if (!res.ok) out.errors.push('取回背包失败: ' + (res.error || 'timeout'));
  } else {
    out.response = {ok: true, skipped: 'already_in_pack'};
    out.moved = true;
  }
  try {
    await sleep(400);
    const pack = listPack();
    const wh = await listWarehouse();
    if (wh.__error) out.errors.push('回读仓库失败: ' + wh.__error);
    out.after = {pack: pack, warehouse: wh.list || []};
  } catch (e) { out.errors.push('回读失败: ' + ((e && e.message) || String(e))); }
  out.ok = out.errors.length === 0;
  return out;
})()"""


def build_move_js(pet_id: int, wait_ms: int = 10000, direction: str = "pack") -> str:
    cfg = {"pi": int(pet_id), "waitMs": max(1000, int(wait_ms)),
           "dir": "storage" if direction == "storage" else "pack"}
    return MOVE_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def _verify_pets(value: Any, label: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{label} 必须是数组")
    rows: list[dict[str, Any]] = []
    for idx, rec in enumerate(value):
        if not isinstance(rec, dict):
            raise ValueError(f"{label}[{idx}] 必须是对象")
        pet_id = WRITE_UTILS.parse_strict_int(
            rec.get("id"), label=f"{label}[{idx}].id", positive=True)
        if rec.get("raceId") is not None:
            WRITE_UTILS.parse_strict_int(
                rec.get("raceId"), label=f"{label}[{idx}].raceId", positive=True)
        if rec.get("level") is not None:
            WRITE_UTILS.parse_strict_int(
                rec.get("level"), label=f"{label}[{idx}].level", positive=False)
        item = dict(rec)
        item["id"] = pet_id
        rows.append(item)
    return rows


def verify_after(plan: dict[str, Any], ar: dict[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    after = ar.get("after") if isinstance(ar, dict) else None
    if not isinstance(after, dict):
        return False, ["写后回读快照缺失或不是对象"]
    try:
        pack = _verify_pets(after.get("pack"), "回读 pack")
        wh = _verify_pets(after.get("warehouse"), "回读 warehouse")
    except ValueError as exc:
        return False, [f"写后回读快照记录非法：{exc}"]
    pi = int(plan.get("petId") or 0)
    in_pack = any(p["id"] == pi for p in pack)
    in_wh = any(p["id"] == pi for p in wh)
    if plan.get("direction") == "storage":
        if not in_wh:
            errors.append(f"回读仓库未找到实例 {pi}（背包中存在={in_pack}）")
        if in_pack:
            errors.append(f"回读背包仍存在实例 {pi}")
        return (len(errors) == 0), errors
    if not in_pack:
        errors.append(f"回读背包未找到实例 {pi}（仓库中存在={in_wh}）")
    if in_wh:
        errors.append(f"回读仓库仍存在实例 {pi}")
    return (len(errors) == 0), errors


def classify_move_response(response: Any) -> dict[str, Any]:
    if not isinstance(response, dict):
        return {"__error": "empty response"}
    if response.get("ok"):
        return {"r": 1}
    detail = str(response.get("error") or "")
    if response.get("timedOut") or "timeout" in detail.lower() or "超时" in detail:
        return {"__timeout": True}
    if response.get("skipped"):
        return {"__error": f"{response.get('skipped')}: {detail}" if detail else str(response.get("skipped"))}
    return {"__error": detail or "精灵转移失败"}


def apply_move_result(result: dict[str, Any], ar: dict[str, Any]) -> dict[str, Any]:
    """按共享写响应分类器收口取回结果；超时但写后回读已进背包时视为回读确认成功。"""
    result.setdefault("writeAttempted", 0)
    result.setdefault("writeOk", 0)
    result.setdefault("ambiguousWrite", 0)
    result.setdefault("ambiguousConfirmedWrite", 0)
    result.setdefault("ambiguousPendingWrite", 0)
    result.setdefault("verifiedByReadback", False)
    warnings = result.setdefault("warnings", [])
    response = result.get("response") if isinstance(result.get("response"), dict) else {}
    raw_response = response.get("response") if isinstance(response.get("response"), dict) else response
    status = WRITE_UTILS.classify_write_resp(classify_move_response(raw_response), require_r=True)
    result["writeAttempted"] = int(result.get("writeAttempted") or 0) + 1
    if status["ok"]:
        result["writeOk"] = int(result.get("writeOk") or 0) + 1
    elif status["ambiguous"]:
        result["ambiguousWrite"] = int(result.get("ambiguousWrite") or 0) + 1
        result["ambiguousPendingWrite"] = int(result.get("ambiguousPendingWrite") or 0) + 1
    result["applied"] = True
    ok, errs = verify_after(result.get("plan") or {}, ar if isinstance(ar, dict) else {})
    result["verify"] = {"verified": ok, "errors": errs}
    raw_errors = ar.get("errors") if isinstance(ar, dict) else ["empty result"]
    if not isinstance(raw_errors, list):
        raw_errors = [f"写后回读 errors 非法：{raw_errors!r}"]
    read_errors = [str(e) for e in (raw_errors or [])
                   if not (str(e).startswith("取回背包失败:") or str(e).startswith("放回仓库失败:"))]

    if status["ok"]:
        if not response.get("ok"):
            if ok and not read_errors:
                result["ok"] = True
                result["errors"] = []
            else:
                result["ok"] = False
                result["errors"] = (list(response.get("errors") or []) + read_errors) or errs or ["取回失败"]
            return result
        if not ok:
            result["ok"] = False
            result["errors"] = errs
            return result
        result["ok"] = True
        result["errors"] = []
        return result

    if response.get("ok") and ok and not status["ambiguous"]:
        result["ok"] = True
        result["errors"] = []
        return result

    if status["ambiguous"]:
        if ok and not read_errors:
            result["ambiguousConfirmedWrite"] = int(result.get("ambiguousConfirmedWrite") or 0) + 1
            result["ambiguousPendingWrite"] = max(0, int(result.get("ambiguousPendingWrite") or 0) - 1)
            result["verifiedByReadback"] = True
            msg = f"写响应不确定（{status.get('error') or 'unknown'}），但写后回读已确认成功"
            if msg not in warnings:
                warnings.append(msg)
            result["ok"] = True
            result["errors"] = []
            return result
        msg = f"写响应不确定（{status.get('error') or 'unknown'}）且写后回读未确认成功"
        result["ok"] = False
        result["errors"] = [msg] + read_errors + errs
        return result

    if status["definiteFail"]:
        detail = response.get("errors") or [f"sendPet2Package 被服务端拒绝（{status.get('error') or 'unknown'}）"]
        result["ok"] = False
        result["errors"] = list(detail)
        return result

    # 写响应成功但外层脚本超时/异常时，仍要求回读校验通过且无额外读错误。
    if ok and not read_errors:
        result["ok"] = True
        result["errors"] = []
    else:
        result["ok"] = False
        result["errors"] = read_errors + errs or ["取回失败"]
    return result


def write_json(path: str, data: dict[str, Any]) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=1)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="奥奇传说精灵背包/仓库互转（默认取回背包，默认只读预览）")
    ap.add_argument("--pet-id", type=int, required=True, help="要转移的精灵实例 id")
    ap.add_argument("--direction", choices=("pack", "storage"), default="pack",
                    help="转移方向：pack=取回背包（默认），storage=放回仓库")
    ap.add_argument("--apply", action="store_true", help="发送转移请求（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=10000, help="等待事件/接口回包毫秒数（默认 10000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    api = load_module("aoqi_api_for_pet_move", "aoqi-api.py")
    preclaim = load_module("aoqi_preclaim_for_pet_move", "aoqi-preclaim-refresh.py")
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "ok": False, "op": "move-to-storage" if args.direction == "storage" else "move-to-pack",
        "applied": False, "petId": args.pet_id,
        "before": None, "response": None, "after": None, "verify": None, "errors": [],
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0, "ambiguousPendingWrite": 0,
        "verifiedByReadback": False, "warnings": [],
        "schema": "aoqi-pet-move/1",
    }
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60, settle_sec=0,
    )
    try:
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        with client:
            t0 = time.time()
            ready = client.eval(wait_ready_js(args.wait_ms))
            if not isinstance(ready, dict) or not ready.get("ok"):
                raise RuntimeError(f"服务未就绪：{(ready or {}).get('error') if isinstance(ready, dict) else ready}")
            timings["readySec"] = round(time.time() - t0, 2)
            t0 = time.time()
            snap = client.eval(preclaim.build_owned_read_js(args.wait_ms))
            timings["snapshotSec"] = round(time.time() - t0, 2)
            if not isinstance(snap, dict) or not snap.get("ok"):
                raise RuntimeError(f"读取背包/仓库失败：{(snap or {}).get('errors') if isinstance(snap, dict) else snap}")
            before_pets = preclaim.snapshot_pets(snap)
            pet = next((p for p in before_pets if int(p.get("id") or 0) == args.pet_id), None)
            if not pet:
                raise RuntimeError(f"背包/仓库未找到精灵实例 {args.pet_id}")
            result["before"] = pet
            plan = {"petId": args.pet_id, "raceId": pet.get("raceId"), "name": pet.get("name"),
                    "bag": pet.get("bag"), "direction": args.direction}
            result["plan"] = plan
            already_at_target = (pet.get("bag") == "pack") if args.direction == "pack" else (pet.get("bag") != "pack")
            if already_at_target:
                result["ok"] = True
                result["verify"] = {
                    "verified": True,
                    "skipped": "already_in_pack" if args.direction == "pack" else "already_in_storage",
                }
            elif not args.apply:
                result["ok"] = True
            else:
                t0 = time.time()
                ar = client.eval(build_move_js(args.pet_id, args.wait_ms, args.direction))
                timings["applySec"] = round(time.time() - t0, 2)
                result["response"] = {
                    "ok": bool(isinstance(ar, dict) and ar.get("ok")),
                    "response": (ar or {}).get("response") if isinstance(ar, dict) else None,
                    "errors": (ar or {}).get("errors") if isinstance(ar, dict) else ["empty result"],
                    "packCount": (ar or {}).get("packCount") if isinstance(ar, dict) else None,
                    "capacity": (ar or {}).get("capacity") if isinstance(ar, dict) else None,
                }
                after = (ar or {}).get("after") if isinstance(ar, dict) else None
                if isinstance(after, dict):
                    after_pets = preclaim.snapshot_pets(
                        {"pack": after.get("pack"), "warehouse": after.get("warehouse")})
                    result["after"] = {"pet": next((p for p in after_pets if int(p.get("id") or 0) == args.pet_id), None)}
                else:
                    result["after"] = None
                apply_move_result(result, ar if isinstance(ar, dict) else {})
    except Exception as e:
        result["errors"] = [str(e)]
    finally:
        try:
            client.close()
        except Exception:
            pass
    result["userSaid"] = args.user_said
    result["elapsedSec"] = round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 2)
    timings["totalSec"] = result["elapsedSec"]
    result["timings"] = timings
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核移动结果")
    write_json(out_path, result)
    if result.get("ok"):
        b = result.get("before") or {}
        verify = result.get("verify") or {}
        dest = "背包" if args.direction == "pack" else "仓库"
        if result.get("applied"):
            state = f"已放回{dest}并回读通过" if args.direction == "storage" else f"已取回{dest}并回读通过"
        elif verify.get("skipped"):
            state = f"已在{dest}，无需移动"
        else:
            state = f"在{'仓库' if args.direction == 'pack' else '背包'}，预览未写入"
        print(f"实例 {args.pet_id} {b.get('name')}（raceId={b.get('raceId')}）：{state}")
    else:
        print("失败：" + "；".join(result.get("errors") or []), file=sys.stderr)
    if result.get("warnings"):
        print("写告警：" + "；".join(str(w) for w in result["warnings"]), file=sys.stderr)
    timing_text = " ".join(f"{k}={v}s" for k, v in timings.items())
    print(f"已写入 {out_path}（{timing_text}）", file=sys.stderr)
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())