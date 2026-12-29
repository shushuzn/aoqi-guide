#!/usr/bin/env python3
"""从账号拥有清单读取契约兽归属，供求解/确认校验与自动配对比较。

`aoqi-owned.json` 记录每只宠物的 `raceId/id/name/attr/power/summonerId/summonerRaceId`；
候选池 `aoqi-own-pool.json` 只有图鉴 sid。本模块把账号实际宠物解析成模型 sid，
输出契约兽→召唤师映射、合法配对与实例 id，只读、不写账号缓存。
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
INDEX_FILE = os.path.join(REPO, "docs", "data", "spirits-index.json")


def _norm(text: object) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _load_index(index_path: str | None = None) -> tuple[dict[str, list[str]], dict[str, str]]:
    path = index_path or INDEX_FILE
    with open(path, "r", encoding="utf-8") as f:
        idx = json.load(f)
    by_name: dict[str, list[str]] = {}
    attr: dict[str, str] = {}
    for row in idx.get("rows") or []:
        sid = str(row[0])
        attr[sid] = str(row[3] or "")
        names = [_norm(row[1])]
        if len(row) > 8 and row[8]:
            names.extend(_norm(x) for x in str(row[8]).split("|") if _norm(x))
        for name in names:
            if name and sid not in by_name.setdefault(name, []):
                by_name[name].append(sid)
    return by_name, attr


def _resolve_pet_sid(pet: dict, by_name: dict[str, list[str]], attr_by_sid: dict[str, str]) -> str | None:
    ids = list(by_name.get(_norm(pet.get("name"))) or [])
    if len(ids) > 1 and pet.get("attr"):
        matched = [sid for sid in ids if attr_by_sid.get(sid) == str(pet.get("attr"))]
        if matched:
            ids = matched
    return str(ids[0]) if len(ids) == 1 else None


def find_owned_file(own_file: str | None = None) -> str | None:
    """优先取候选池同目录的 aoqi-owned.json，其次取仓库上级账号缓存。"""
    if own_file:
        # 显式候选池只认同目录拥有清单；避免离线夹具/测试误用仓库外的真实账号缓存。
        path = os.path.join(os.path.dirname(os.path.abspath(own_file)), "aoqi-owned.json")
        return path if os.path.isfile(path) else None
    path = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
    return path if os.path.isfile(path) else None


def load_owned_contracts(path: str | None, *, index_path: str | None = None) -> dict:
    """读取拥有清单并返回契约关系；文件缺失时返回 available=False 的空结构。"""
    out = {
        "available": False,
        "path": None,
        "pairs": [],
        "contract_to_owner": {},
        "contract_sids": [],
        "unowned_contract_sids": [],
        "pet_by_sid": {},
        "owned_sids": [],
        "pack_sids": [],
    }
    if not path:
        return out
    if not os.path.isfile(path):
        return out
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    pets = data.get("pets") if isinstance(data, dict) else None
    if not isinstance(pets, list):
        return out
    by_name, attr_by_sid = _load_index(index_path)
    resolved: list[tuple[dict, str]] = []
    pet_by_sid: dict[str, dict] = {}
    by_id: dict[int, tuple[dict, str]] = {}
    by_race: dict[int, tuple[dict, str]] = {}
    for pet in pets:
        if not isinstance(pet, dict):
            continue
        sid = _resolve_pet_sid(pet, by_name, attr_by_sid)
        if not sid:
            continue
        resolved.append((pet, sid))
        rec = {
            "sid": sid,
            "id": int(pet.get("id") or 0),
            "raceId": int(pet.get("raceId") or 0),
            "name": str(pet.get("name") or ""),
            "power": int(pet.get("power") or 0),
            "level": int(pet.get("level") or 0),
            "bag": str(pet.get("bag") or ""),
        }
        prev = pet_by_sid.get(sid)
        if prev is None or rec["power"] > prev["power"]:
            pet_by_sid[sid] = rec
        if rec["id"]:
            by_id.setdefault(rec["id"], (pet, sid))
        if rec["raceId"]:
            by_race.setdefault(rec["raceId"], (pet, sid))

    pack_sids = sorted({sid for pet, sid in resolved if str(pet.get("bag") or "") == "pack"},
                       key=lambda x: int(x))
    out["pack_sids"] = pack_sids
    contract_to_owner: dict[str, str] = {}
    pairs_by_key: dict[tuple[str, str], dict] = {}
    unowned_contracts: set[str] = set()
    for pet, sid in resolved:
        try:
            summoner_id = int(pet.get("summonerId") or 0)
        except (TypeError, ValueError):
            summoner_id = 0
        try:
            summoner_race = int(pet.get("summonerRaceId") or 0)
        except (TypeError, ValueError):
            summoner_race = 0
        if summoner_id <= 0 and summoner_race <= 0:
            continue
        owner_pet = by_id.get(summoner_id) or by_race.get(summoner_race)
        if owner_pet is None:
            unowned_contracts.add(sid)
            continue
        owner_sid = owner_pet[1]
        contract_to_owner[sid] = owner_sid
        key = (owner_sid, sid)
        if key in pairs_by_key:
            continue
        owner_rec = pet_by_sid.get(owner_sid) or {}
        contract_rec = pet_by_sid.get(sid) or {}
        pairs_by_key[key] = {
            "owner": owner_sid,
            "contract": sid,
            "ownerName": owner_rec.get("name", ""),
            "contractName": contract_rec.get("name", ""),
            "ownerPetId": owner_rec.get("id"),
            "contractPetId": contract_rec.get("id"),
            "ownerPower": owner_rec.get("power", 0),
            "contractPower": contract_rec.get("power", 0),
        }
    pairs = sorted(pairs_by_key.values(),
                   key=lambda x: (-(int(x["ownerPower"]) + int(x["contractPower"])),
                                  int(x["owner"]), int(x["contract"])))
    out.update({
        "available": True,
        "path": os.path.abspath(path),
        "pairs": pairs,
        "contract_to_owner": contract_to_owner,
        "contract_sids": sorted(set(contract_to_owner) | unowned_contracts, key=lambda x: int(x)),
        "unowned_contract_sids": sorted(unowned_contracts, key=lambda x: int(x)),
        "pet_by_sid": {sid: pet_by_sid[sid] for sid in sorted(pet_by_sid, key=lambda x: int(x))},
        "owned_sids": sorted({sid for _, sid in resolved}, key=lambda x: int(x)),
    })
    return out


def format_contract_owner(contract_sid: str, info: dict) -> str:
    """返回契约兽归属的可读文本，供错误提示使用。"""
    owner = (info.get("contract_to_owner") or {}).get(contract_sid)
    if not owner:
        return "归属未知"
    name = ""
    for pair in info.get("pairs") or []:
        if pair.get("contract") == contract_sid:
            name = pair.get("ownerName") or ""
            break
    return f"契约于 {owner}{(' ' + name) if name else ''}"
