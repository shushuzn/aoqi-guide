# -*- coding: utf-8 -*-
"""账号扫描结果落盘：按需刷新 owned/pool/panels/cards 与离线候选池重建。"""
from __future__ import annotations

import json
import os

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.pet import pet_matching

from ..core.parsing import now_utc_iso as now_utc
from . import plan as scan_plan
from .core import load_json_dict, merge_panels, normalize_panel

NEED_SCOPES = ("owned", "pool", "panels", "cards")


def _index_rows(index_file: str) -> list:
    return pet_matching.load_index(index_file)["rows"]


def panels_from_pets(pets: list[dict], index_file: str) -> dict[str, dict]:
    lookup = pet_matching.make_lookup(index_file)
    return scan_plan.panels_from_pets(pets, lookup, _index_rows(index_file), normalize_panel)


def load_modeled_ids(modeled_file: str) -> set[str]:
    try:
        data = WRITE_UTILS.load_json_object(modeled_file, label="已建模清单")
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    ids = data.get("ids")
    if not isinstance(ids, list):
        raise SystemExit(f"已建模清单缺少 ids 列表：{modeled_file}")
    if any(isinstance(x, bool) or not isinstance(x, (str, int)) or not str(x).strip() for x in ids):
        raise SystemExit(f"已建模清单 ids 含非法条目：{modeled_file}")
    return {str(x) for x in ids}


def write_panels_file(pets: list[dict], panels_file: str, index_file: str,
                      merge_existing: bool = False, keep_sids: set[str] | None = None) -> dict[str, dict]:
    panels = panels_from_pets(pets, index_file)
    if merge_existing:
        panels = merge_panels(load_json_dict(panels_file), panels, keep_sids=keep_sids)
    WRITE_UTILS.atomic_write_text(panels_file, json.dumps(panels, ensure_ascii=False, indent=2))
    return panels


def apply_scan_result(scan: dict, needs: list[str] | set[str], *, owned_file: str, pool_file: str,
                      panels_file: str, index_file: str, modeled_file: str,
                      panel_targets: list[str] | None = None,
                      refresh_panels_all: bool = False, ts: str | None = None) -> dict:
    """按需把一次账号扫描结果写入对应缓存，未要求刷新的域保持原样。"""
    needs_set = set(needs)
    ts = ts or now_utc()
    old = load_json_dict(owned_file)
    old_refresh = old.get("refresh") if isinstance(old.get("refresh"), dict) else {}
    refresh = dict(old_refresh)
    scan_pets = scan.get("pets") if isinstance(scan.get("pets"), list) else []
    scan_owned, scan_unmatched = (
        pet_matching.match_pets(scan_pets, index_file) if scan_pets else ([], [])
    )
    summary: dict = {"scopes": [s for s in NEED_SCOPES if s in needs_set], "ts": ts}

    if "owned" in needs_set:
        enum_errs = [str(e) for e in (scan.get("errs") or [])
                     if str(e).startswith(("pack:", "vip:", "pet:"))]
        if enum_errs:
            raise SystemExit("扫描精灵枚举存在错误，拒绝覆盖已有拥有精灵缓存：" + "；".join(enum_errs[:5]))
        if not scan_pets:
            raise SystemExit("扫描结果为空：登录可能失败，请重新绑定账号。")
        pets = scan_pets
        prev_names = {p.get("name", "") for p in old.get("pets", []) if isinstance(p, dict)}
        cur_names = {p.get("name", "") for p in pets if isinstance(p, dict)}
        added = sorted(cur_names - prev_names)
        removed = sorted(prev_names - cur_names)
        out = {
            "schema": "aoqi-owned/1", "at": ts, "importedAt": ts, "scannedAt": ts,
            "pets": pets, "owned": scan_owned, "unmatched": scan_unmatched,
            "nicknameCards": old.get("nicknameCards") if isinstance(old.get("nicknameCards"), dict)
            else {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0},
            "errors": scan.get("errs", []),
        }
        refresh["ownedAt"] = ts
        refresh["ownedSource"] = "scan"
        summary.update({"added": added, "removed": removed, "petCount": len(pets),
                        "ownedCount": len(scan_owned), "unmatchedCount": len(scan_unmatched)})
    else:
        out = dict(old) if old else {
            "schema": "aoqi-owned/1", "pets": [], "owned": [], "unmatched": [],
            "nicknameCards": {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0},
        }
        added, removed = [], []

    out_owned = [str(x) for x in (out.get("owned") or [])]
    if "pool" in needs_set:
        out_pets = out.get("pets") if isinstance(out.get("pets"), list) else []
        resolver = pet_matching.make_pet_sid_resolver(index_file)
        pool_source = scan_plan.deployable_owned_sids(out_pets, resolver) if out_pets else out_owned
        if not out_owned and not pool_source:
            raise SystemExit(f"{owned_file}: 没有 owned/pets 数据，无法刷新候选池")
        modeled = load_modeled_ids(modeled_file)
        pool = sorted(set(pool_source) & modeled, key=lambda x: int(x))
        warehouse = (sorted(set(scan_plan.warehouse_only_sids(out_pets, resolver)) & set(pool),
                            key=lambda x: int(x)) if out_pets else [])
        WRITE_UTILS.atomic_write_text(
            pool_file,
            json.dumps({"schema": "aoqi-own-pool/1", "updatedAt": ts, "own_pool": pool,
                        "warehouse": warehouse, "warehouseNote": "仓库，需取回"},
                       ensure_ascii=False, indent=2),
        )
        refresh["poolAt"] = ts
        summary["poolCount"] = len(pool)
        summary["warehouseCount"] = len(warehouse)

    if "panels" in needs_set:
        keep_sids = set(out_owned) if out_owned else None
        refreshed_panels = panels_from_pets(scan_pets, index_file)
        panels = write_panels_file(scan_pets, panels_file, index_file,
                                   merge_existing=True, keep_sids=keep_sids)
        panel_sid_at = dict(refresh.get("panelSidAt") or {})
        for sid in refreshed_panels:
            panel_sid_at[str(sid)] = ts
        refresh["panelSidAt"] = panel_sid_at
        refresh["panelsAt"] = ts
        if panel_targets:
            refresh["panelsScope"] = "targeted:" + ",".join(panel_targets)
        elif refresh_panels_all:
            refresh["panelsScope"] = "all"
        else:
            refresh["panelsScope"] = "list"
        summary["panelCount"] = len(panels)
        summary["panelsSkipped"] = scan.get("panelsSkipped", 0)
        summary["panelFetched"] = scan.get("panelFetched", 0)

    if "cards" in needs_set:
        cards_info = scan.get("nicknameCards")
        if not isinstance(cards_info, dict):
            cards_info = {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0}
        if not isinstance(cards_info.get("owned"), list):
            cards_info["owned"] = []
        cards_info["ownedCount"] = len(cards_info["owned"])
        out["nicknameCards"] = cards_info
        refresh["cardsAt"] = ts
        summary["cardCount"] = cards_info["ownedCount"]

    out["refresh"] = refresh
    if "owned" in needs_set:
        out["refreshSource"] = "scan"
    if needs_set - {"pool"}:
        WRITE_UTILS.atomic_write_text(owned_file, json.dumps(out, ensure_ascii=False, indent=2))
    summary["refresh"] = refresh
    summary["nicknameCards"] = out.get("nicknameCards") if isinstance(out.get("nicknameCards"), dict) else {}
    summary["unmatched"] = out.get("unmatched") or []
    return summary


def regen_pool_from_owned(owned_file: str, pool_file: str, index_file: str, modeled_file: str) -> list[str]:
    """只读本地 aoqi-owned.json + 已建模清单刷新候选池，不重新登录账号。"""
    if not os.path.exists(owned_file):
        raise SystemExit(f"找不到拥有精灵缓存：{owned_file}；先运行一次 python3 scripts/aoqi-scan.py")
    data = load_json_dict(owned_file)
    pets = data.get("pets")
    if pets is not None and not isinstance(pets, list):
        raise SystemExit(f"{owned_file}: pets 必须是列表")
    if pets:
        try:
            WRITE_UTILS.require_object_list(pets, label="拥有精灵 pets", source=owned_file)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        owned = scan_plan.deployable_owned_sids(pets, pet_matching.make_pet_sid_resolver(index_file))
    else:
        owned = data.get("owned")
    if not owned and not pets:
        raise SystemExit(f"{owned_file}: 没有 owned/pets 数据，无法刷新候选池")
    modeled = load_modeled_ids(modeled_file)
    pool = sorted({str(x) for x in (owned or [])} & modeled, key=lambda x: int(x))
    resolver = pet_matching.make_pet_sid_resolver(index_file)
    warehouse = (sorted(set(scan_plan.warehouse_only_sids(pets, resolver)) & set(pool),
                        key=lambda x: int(x)) if pets else [])
    WRITE_UTILS.atomic_write_text(
        pool_file,
        json.dumps({"schema": "aoqi-own-pool/1", "updatedAt": now_utc(), "own_pool": pool,
                    "warehouse": warehouse, "warehouseNote": "仓库，需取回"},
                   ensure_ascii=False, indent=2),
    )
    return pool
