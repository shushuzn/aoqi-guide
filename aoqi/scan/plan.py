# -*- coding: utf-8 -*-
"""账号精灵扫描结果的纯规划 helper：拥有候选、仓库标注与面板目标解析。"""
from __future__ import annotations

from typing import Any, Callable


def summoner_id_of(pet: dict) -> int:
    """读取账号精灵的契约召唤师实例 id；普通精灵返回 0。"""
    if not isinstance(pet, dict):
        return 0
    try:
        return int(pet.get("summonerId") or pet.get("_summonerId") or 0)
    except (TypeError, ValueError):
        return 0


def deployable_owned_sids(pets: list[dict], resolver: Callable[[dict], Any]) -> list[str]:
    """返回全部已拥有图鉴 sid：背包（bag=pack）与仓库（bag=vip）一起纳入，排除契约兽。"""
    sids = set()
    for pet in pets or []:
        if not isinstance(pet, dict):
            continue
        if str(pet.get("bag") or "") not in ("pack", "vip"):
            continue
        if summoner_id_of(pet) > 0:
            continue
        sid = resolver(pet)
        if sid:
            sids.add(str(sid))
    return sorted(sids, key=lambda x: int(x))


def warehouse_only_sids(pets: list[dict], resolver: Callable[[dict], Any]) -> list[str]:
    """返回仅在仓库（bag=vip）拥有的图鉴 sid，供候选池标注“仓库，需取回”。"""
    pack: set[str] = set()
    vip: set[str] = set()
    for pet in pets or []:
        if not isinstance(pet, dict) or summoner_id_of(pet) > 0:
            continue
        sid = resolver(pet)
        if not sid:
            continue
        bag = str(pet.get("bag") or "")
        if bag == "pack":
            pack.add(str(sid))
        elif bag == "vip":
            vip.add(str(sid))
    return sorted(vip - pack, key=lambda x: int(x))


def panels_from_pets(pets: list[dict], lookup: Callable[[str], Any], idx_rows: list,
                     normalize_panel: Callable[[Any], Any]) -> dict[str, dict]:
    """把账号精灵的实际六维面板按图鉴 sid 汇总；同名多形态用属性区分，仍不唯一的跳过。"""
    idx_attr = {str(r[0]): str(r[3] or "") for r in idx_rows}
    panels: dict[str, dict] = {}
    for p in pets:
        panel = normalize_panel(p.get("panel"))
        if not panel:
            continue
        ids = lookup(p.get("name", "")) or []
        if len(ids) > 1:
            attr = str(p.get("attr") or "")
            if attr:
                matched = [sid for sid in ids if idx_attr.get(str(sid), "") == attr]
                if len(matched) == 1:
                    ids = matched
        if len(ids) != 1:
            continue
        panels[str(ids[0])] = panel
    return {sid: panels[sid] for sid in sorted(panels, key=lambda x: int(x))}


def resolve_panel_targets(sids: str | None, names: str | None,
                          load_index: Callable[[], dict]) -> list[str]:
    """把 --panel-sids（图鉴 sid，兼容别名）解析成游戏内精灵名列表；--panel-names 直接使用。"""
    targets: list[str] = []
    if sids:
        idx = load_index()
        by_sid = {str(r[0]): r for r in idx.get("rows") or []}
        unknown = []
        for raw in str(sids).split(","):
            sid = raw.strip()
            if not sid:
                continue
            row = by_sid.get(sid)
            if not row:
                unknown.append(sid)
                continue
            targets.append(str(row[1]))
            if len(row) > 8 and row[8]:
                targets.extend(str(a).strip() for a in str(row[8]).split("|") if str(a).strip())
        if unknown:
            raise SystemExit("未知图鉴 sid：" + ",".join(unknown))
    if names:
        targets.extend(x.strip() for x in str(names).split(",") if x.strip())
    return list(dict.fromkeys(targets))
