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
EXTRA_INDEX_FILENAME = "spirits-h5-extra.json"
_PUNCT_TRANS = str.maketrans({"（": "(", "）": ")", "•": "·", "・": "·", "‧": "·"})


def _norm(text: object) -> str:
    return re.sub(r"\s+", "", str(text or "")).translate(_PUNCT_TRANS)


def _strict_int(value: object, *, label: str, path: str, positive: bool = False) -> int:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"拥有精灵缓存 {label} 非法：{path}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
    else:
        raise ValueError(f"拥有精灵缓存 {label} 非法：{path}")
    if positive and num <= 0:
        raise ValueError(f"拥有精灵缓存 {label} 必须为正整数：{path}")
    if num < 0:
        raise ValueError(f"拥有精灵缓存 {label} 不能为负数：{path}")
    return num


def _load_index_file(path: str) -> list:
    try:
        with open(path, "r", encoding="utf-8") as f:
            idx = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"图鉴索引读取失败：{path}：{exc}") from exc
    if not isinstance(idx, dict) or not isinstance(idx.get("rows"), list):
        raise ValueError(f"图鉴索引缺少 rows 列表：{path}")
    return idx["rows"]


def _load_index(index_path: str | None = None) -> tuple[dict[str, list[str]], dict[str, str]]:
    path = index_path or INDEX_FILE
    rows = list(_load_index_file(path))
    extra_path = os.path.join(os.path.dirname(os.path.abspath(path)), EXTRA_INDEX_FILENAME)
    if os.path.isfile(extra_path):
        rows.extend(_load_index_file(extra_path))
    by_name: dict[str, list[str]] = {}
    attr: dict[str, str] = {}
    seen_sids: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) < 4:
            raise ValueError(f"图鉴索引第 {index} 行格式非法：{path}")
        sid = str(row[0])
        if sid in seen_sids:
            continue
        seen_sids.add(sid)
        attr[sid] = str(row[3] or "")
        names = [_norm(row[1])]
        if len(row) > 8 and row[8]:
            names.extend(_norm(x) for x in str(row[8]).split("|") if _norm(x))
        for name in names:
            if name and sid not in by_name.setdefault(name, []):
                by_name[name].append(sid)
    return by_name, attr


def _resolve_pet_sid(pet: dict, by_name: dict[str, list[str]], attr_by_sid: dict[str, str]) -> str | None:
    name = _norm(pet.get("name"))
    ids = list(by_name.get(name) or [])
    if not ids:
        # 图鉴归档会把双形态精灵写成「本体名(属性)」，拥有清单只记本体名；
        # 按去掉尾部括号属性后的本体名回退，再用拥有实例属性消除歧义。
        suffix_re = re.compile(r"\([^()]*\)$")
        for key, sids in by_name.items():
            match = suffix_re.search(key)
            if match and key[:match.start()] == name:
                for sid in sids:
                    if sid not in ids:
                        ids.append(sid)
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
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"拥有精灵缓存读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"拥有精灵缓存必须是 JSON 对象：{path}")
    pets = data.get("pets")
    if not isinstance(pets, list):
        raise ValueError(f"拥有精灵缓存缺少 pets 列表：{path}")
    by_name, attr_by_sid = _load_index(index_path)
    resolved: list[tuple[dict, str]] = []
    pet_by_sid: dict[str, dict] = {}
    by_id: dict[int, tuple[dict, str]] = {}
    by_race: dict[int, tuple[dict, str]] = {}
    raw_by_id: dict[int, dict] = {}
    raw_by_race: dict[int, dict] = {}
    validated: list[tuple[int, dict, int, int, int, int, str | None]] = []
    for index, pet in enumerate(pets):
        if not isinstance(pet, dict):
            raise ValueError(f"拥有精灵缓存 pets 第 {index} 项必须是对象：{path}")
        pid = _strict_int(pet.get("id"), label=f"pets[{index}].id", path=path, positive=True)
        rid = _strict_int(pet.get("raceId"), label=f"pets[{index}].raceId", path=path, positive=True)
        power = _strict_int(pet.get("power") if pet.get("power") is not None else 0,
                            label=f"pets[{index}].power", path=path)
        level = _strict_int(pet.get("level") if pet.get("level") is not None else 0,
                            label=f"pets[{index}].level", path=path)
        summoner_id = 0
        summoner_race = 0
        for key in ("summonerId", "summonerRaceId"):
            raw = pet.get(key)
            if raw in (None, "", 0, "0"):
                continue
            val = _strict_int(raw, label=f"pets[{index}].{key}", path=path)
            if key == "summonerId":
                summoner_id = val
            else:
                summoner_race = val
        if summoner_id <= 0 and summoner_race <= 0:
            summoner_id = summoner_race = 0
        else:
            if (pet.get("summonerId") not in (None, "", 0, "0") and summoner_id <= 0) or \
               (pet.get("summonerRaceId") not in (None, "", 0, "0") and summoner_race <= 0):
                raise ValueError(f"拥有精灵缓存 pets 第 {index} 项契约归属字段非法：{path}")
        raw_by_id.setdefault(pid, pet)
        raw_by_race.setdefault(rid, pet)
        sid = _resolve_pet_sid(pet, by_name, attr_by_sid)
        if sid is None and (summoner_id > 0 or summoner_race > 0):
            raise ValueError(
                f"拥有精灵缓存 pets 第 {index} 项契约兽无法解析模型 sid：name={pet.get('name')!r}：{path}")
        validated.append((index, pet, pid, rid, power, level, sid))
        if sid is None:
            continue
        resolved.append((pet, sid))
        rec = {
            "sid": sid,
            "id": pid,
            "raceId": rid,
            "name": str(pet.get("name") or ""),
            "power": power,
            "level": level,
            "bag": str(pet.get("bag") or ""),
        }
        prev = pet_by_sid.get(sid)
        if prev is None or rec["power"] > prev["power"]:
            pet_by_sid[sid] = rec
        by_id.setdefault(pid, (pet, sid))
        by_race.setdefault(rid, (pet, sid))

    pack_sids = sorted({sid for pet, sid in resolved if str(pet.get("bag") or "") == "pack"},
                       key=lambda x: int(x))
    out["pack_sids"] = pack_sids
    contract_to_owner: dict[str, str] = {}
    pairs_by_key: dict[tuple[str, str], dict] = {}
    unowned_contracts: set[str] = set()
    for index, pet, pid, rid, power, level, sid in validated:
        if sid is None:
            continue
        summoner_id = 0
        summoner_race = 0
        raw_summoner_id = pet.get("summonerId")
        raw_summoner_race = pet.get("summonerRaceId")
        if raw_summoner_id not in (None, "", 0, "0"):
            summoner_id = _strict_int(raw_summoner_id, label=f"pets[{index}].summonerId", path=path)
        if raw_summoner_race not in (None, "", 0, "0"):
            summoner_race = _strict_int(raw_summoner_race, label=f"pets[{index}].summonerRaceId", path=path)
        if summoner_id <= 0 and summoner_race <= 0:
            continue
        owner_pet = by_id.get(summoner_id) or by_race.get(summoner_race)
        if owner_pet is None:
            owner_raw = raw_by_id.get(summoner_id) or raw_by_race.get(summoner_race)
            if owner_raw is not None:
                raise ValueError(
                    f"拥有精灵缓存 pets[{index}] 的召唤师存在但无法解析模型 sid：{path}")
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
