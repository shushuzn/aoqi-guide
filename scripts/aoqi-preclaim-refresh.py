#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""领取精灵前的拥有精灵刷新门禁。

任何会领取/进化/兑换精灵的写操作，在发送写请求前必须先从当前登录会话实时读取
背包 + 仓库精灵并刷新 `aoqi-owned.json`，刷新失败时禁止继续写入。

只读数据来自 `PetDataService.getMyPets` 与 `PetWarehouseService.viewAllPetInWarehouse`，
不修改账号状态；缓存只写仓库外（默认 `../aoqi-owned.json`）。
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OWNED_FILE = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_preclaim_refresh", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()

OWNED_READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], pets: [], readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  if (PK_PET !== 0 || !pd) {
    out.errors.push('bad constants: PK_PET=' + PK_PET);
    return out;
  }
  const slim = (p, bag) => {
    const rec = {
      id: Number((p && (p.id || p._nPetId)) || 0),
      raceId: Number((p && (p.raceId) || 0)),
      name: String((p && (p.name || p._sName)) || ''),
      level: Number((p && (p.level) || 0)),
      bag: bag,
    };
    const summonerId = Number((p && (p._summonerId || p.summonerId)) || 0);
    if (Number.isFinite(summonerId) && summonerId > 0) {
      rec.summonerId = summonerId;
      const summonerRaceId = Number((p && (p._summonerRaceId || p.summonerRaceId)) || 0);
      if (Number.isFinite(summonerRaceId) && summonerRaceId > 0) rec.summonerRaceId = summonerRaceId;
    }
    return rec;
  };
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  __PET_DATA_HELPERS__
  let hydration = null;
  try {
    hydration = await ensurePetDataHydrated(pd);
  } catch (e) {
    hydration = {ok: false, error: (e && e.message) || String(e)};
  }
  const deadline = Date.now() + Math.max(cfg.waitMs * 4, 30000);
  let packPets = null;
  let packErr = '';
  while (Date.now() < deadline) {
    try {
      const pack = pd.getMyPets(PK_PET, false) || [];
      const rows = [];
      pack.forEach((p, idx) => {
        const rec = slim(p, 'pack');
        if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
          out.errors.push('pack[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
          return;
        }
        rows.push(rec);
      });
      packPets = rows;
      packErr = '';
      break;
    } catch (e) {
      packErr = (e && e.message) || String(e);
      await sleep(Math.min(150, Math.max(0, deadline - Date.now())));
    }
  }
  if (packPets === null) {
    const hydrationErr = hydration && !hydration.ok ? 'petdata: ' + (hydration.error || 'hydration failed') + '; ' : '';
    out.errors.push('pack: ' + hydrationErr + (packErr || 'getMyPets timeout'));
  } else {
    for (const rec of packPets) out.pets.push(rec);
  }
  try {
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try {
        ws.viewAllPetInWarehouse((list) => finish({list: list}));
      } catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    else if (!Array.isArray(wh.list)) out.errors.push('warehouse 返回不是数组');
    else wh.list.forEach((p, idx) => {
      const rec = slim(p, 'vip');
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('warehouse[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      out.pets.push(rec);
    });
  } catch (e) { out.errors.push('warehouse svc: ' + ((e && e.message) || String(e))); }
  out.ok = out.errors.length === 0;
  return out;
})()
"""


class RefreshError(RuntimeError):
    """拥有精灵刷新失败，领取必须中止。"""


def _now_utc() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_scan_mod():
    path = os.path.join(HERE, "aoqi-scan.py")
    spec = importlib.util.spec_from_file_location("aoqi_scan_for_refresh", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_owned_read_js(wait_ms: int = 8000) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms))}
    return (OWNED_READ_JS_TEMPLATE
            .replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS)
            .replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))))


def snapshot_pets(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """严格提取只读快照中的背包 + 仓库精灵；统一委托共享严格解析实现。"""
    return WRITE_UTILS.strict_snapshot_pets(snapshot, label="拥有精灵快照")

def _read_old_data(path: str) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    try:
        data = WRITE_UTILS.load_json_object(path, label="旧拥有精灵缓存")
    except ValueError as exc:
        raise RefreshError(f"旧拥有精灵缓存损坏，拒绝覆盖：{exc}") from exc
    pets = data.get("pets")
    if pets is not None:
        if not isinstance(pets, list):
            raise RefreshError("旧拥有精灵缓存损坏，拒绝覆盖：pets 必须是数组")
        for idx, p in enumerate(pets):
            if not isinstance(p, dict):
                raise RefreshError(f"旧拥有精灵缓存损坏，拒绝覆盖：pets[{idx}] 必须是对象")
    return data


atomic_write_text = WRITE_UTILS.atomic_write_text


def _read_old_names(path: str) -> tuple[set[str], str | None]:
    data = _read_old_data(path)
    names = {str(p.get("name") or "") for p in data.get("pets") or [] if isinstance(p, dict)}
    names.discard("")
    return names, data.get("scannedAt")


def refresh_owned_from_snapshot(snapshot: dict[str, Any], out_path: str | None = None,
                                source: str = "preclaim", now: str | None = None) -> dict[str, Any]:
    """把当前会话实时读到的精灵写入拥有缓存，并返回刷新摘要。

    快照为空、快照有错误或无法写入时抛 RefreshError，调用方在 --apply 领取前必须中止。
    """
    if not isinstance(snapshot, dict):
        raise RefreshError("拥有精灵快照不是对象")
    errors = [str(x) for x in (snapshot.get("errors") or []) if str(x)]
    if errors:
        raise RefreshError("拥有精灵快照存在读取错误：" + "；".join(errors))
    try:
        pets = snapshot_pets(snapshot)
    except ValueError as exc:
        raise RefreshError(f"拥有精灵快照记录非法：{exc}") from exc
    if not pets:
        raise RefreshError("拥有精灵快照为空（可能登录失效或读取失败）")

    path = os.path.abspath(out_path or os.environ.get("AOQI_OWNED_FILE") or DEFAULT_OWNED_FILE)
    try:
        path = WRITE_UTILS.assert_outside_repo(path, label="拥有缓存路径", repo_root=REPO)
    except ValueError as exc:
        raise RefreshError(str(exc)) from exc
    old_data = _read_old_data(path)
    old_names, old_scanned = _read_old_names(path)
    new_names = {p["name"] for p in pets if p.get("name")}
    added = sorted(new_names - old_names)
    removed = sorted(old_names - new_names)
    ts = now or _now_utc()

    # 只刷新拥有身份字段；未要求刷新的 panel/attr/power 沿用旧缓存，避免顺带清空别的域。
    old_by_key = {}
    for p in old_data.get("pets") or []:
        if not isinstance(p, dict):
            continue
        key = (int(p.get("id") or 0), int(p.get("raceId") or 0))
        if key[0] and key[1]:
            old_by_key[key] = p
    for p in pets:
        old_p = old_by_key.get((int(p.get("id") or 0), int(p.get("raceId") or 0)))
        if not old_p:
            continue
        for k in ("power", "attr", "panel", "summonerId", "summonerRaceId"):
            if k not in p and k in old_p:
                p[k] = old_p[k]

    scan_mod = _load_scan_mod()
    owned, unmatched = scan_mod.match_pets(pets)
    old_nickname = old_data.get("nicknameCards") if isinstance(old_data.get("nicknameCards"), dict) else {}
    old_refresh = old_data.get("refresh") if isinstance(old_data.get("refresh"), dict) else {}
    refresh = dict(old_refresh)
    refresh.update({
        "ownedAt": ts,
        "ownedSource": source,
        "ownedFields": ["id", "raceId", "name", "level", "bag", "summonerId", "summonerRaceId"],
        "ownedBags": ["pack", "vip"],
    })
    out = {
        "schema": "aoqi-owned/1", "at": ts, "importedAt": ts, "scannedAt": ts,
        "pets": pets, "owned": owned, "unmatched": unmatched,
        "nicknameCards": old_nickname,
        "refresh": refresh,
        "errors": [],
        "refreshSource": source,
    }
    try:
        atomic_write_text(path, json.dumps(out, ensure_ascii=False, indent=2))
    except OSError as e:
        raise RefreshError(f"写入拥有精灵缓存失败：{e}") from e
    pool_info: dict[str, Any] = {}
    try:
        pool_path = os.path.join(os.path.dirname(path), "aoqi-own-pool.json")
        modeled_data = WRITE_UTILS.load_json_object(
            os.path.join(REPO, "docs", "data", "modeled-sids.json"), label="已建模清单")
        ids = modeled_data.get("ids")
        if not isinstance(ids, list):
            raise ValueError("已建模清单缺少 ids 列表")
        modeled = {str(x) for x in ids}
        pool = sorted(set(owned) & modeled, key=lambda x: int(x))
        old_pool = None
        if os.path.isfile(pool_path):
            old_doc = WRITE_UTILS.load_json_object(pool_path, label="候选池缓存")
            old_pool = old_doc.get("own_pool")
            if not isinstance(old_pool, list):
                raise ValueError("候选池缓存缺少 own_pool 列表")
            if any(not isinstance(x, str) for x in old_pool):
                raise ValueError("候选池缓存 own_pool 含非字符串条目")
        pool_updated = old_pool != pool or not os.path.isfile(pool_path)
        if pool_updated:
            atomic_write_text(
                pool_path,
                json.dumps({"schema": "aoqi-own-pool/1", "updatedAt": ts, "own_pool": pool},
                           ensure_ascii=False, indent=2),
            )
        pool_info = {"poolPath": pool_path, "poolCount": len(pool), "poolUpdated": pool_updated}
    except Exception as e:
        pool_error = str(e)
        pool_info = {"poolError": pool_error, "warnings": ["候选池刷新失败：" + pool_error]}
    return {
        "ok": True,
        "path": path,
        "source": source,
        "scannedAt": ts,
        "previousScannedAt": old_scanned,
        "petCount": len(pets),
        "ownedCount": len(owned),
        "unmatchedCount": len(unmatched),
        "added": added,
        "removed": removed,
        "refreshedScopes": ["owned"],
        **pool_info,
    }


def read_and_refresh_owned(client: Any, out_path: str | None = None, source: str = "preclaim",
                           wait_ms: int = 8000) -> dict[str, Any]:
    """用现有已连接客户端读取当前背包 + 仓库并刷新拥有缓存。"""
    snapshot = client.eval(build_owned_read_js(wait_ms))
    return refresh_owned_from_snapshot(snapshot, out_path=out_path, source=source)


def require_refresh_ok(info: dict[str, Any] | None, action: str = "领取精灵") -> dict[str, Any]:
    """写请求前的最后一道门禁：刷新记录不完整或失败时拒绝继续。"""
    if not isinstance(info, dict) or info.get("ok") is not True:
        detail = (info or {}).get("error") if isinstance(info, dict) else "缺少拥有精灵刷新记录"
        raise RefreshError(f"{action}前必须刷新拥有精灵；刷新未成功：{detail or '未知错误'}")
    if int(info.get("petCount") or 0) <= 0:
        raise RefreshError(f"{action}前拥有精灵刷新结果为空")
    return info
