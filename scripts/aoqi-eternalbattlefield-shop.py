#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""永恒战场兑换商店（统一商店框架 serverId=1）接口包装。

默认只读预览；写操作必须显式 --apply --task --user-said，
写前重读永恒战场商店/永恒战勋/目标精灵状态，写后回读校验。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-eternalbattlefield-shop.json")
DEFAULT_CONFIG = os.path.join(HERE, "data", "eternalbattlefield-shop.json")
GUARD = os.path.join(HERE, "aoqi-op-guard.py")


def _load_write_utils():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import write_utils
    return write_utils


WRITE_UTILS = _load_write_utils()


def _load_exchange_policy():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import exchange_policy
    return exchange_policy


EXCHANGE_POLICY = _load_exchange_policy()

SHOP_ID = 1
ACT_ID = 1792
SHOP_READ_CMD = "1008_20260313_es_0"
SHOP_BUY_CMD = "1008_20260313_es_1"
CURRENCY_TYPE = 4
CURRENCY_ID = 3237
CURRENCY_NAME = "永恒战勋"

LIMIT_FIELDS = {
    0: ("dl", "日限"),
    1: ("wl", "周限"),
    2: ("ml", "月限"),
    3: ("pl", "期限"),
    4: ("tl", "总限"),
    5: ("sl", "赛季限"),
}
COMBO_LABELS = {
    "34": "装备1颗红星",
    "84": "满1条星迹",
    "92": "源兽神觉升阶",
    "11-91-31-62-41": "神运极品（满级+源兽满星+满金星/万变金星+完美天赋+满级元魂）",
}


class ConfigError(RuntimeError):
    """配置或参数解析错误。"""


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_cost(value: str) -> dict[str, int]:
    parts = str(value or "").split(":")
    if len(parts) != 3:
        raise ConfigError(f"无法解析商品价格：{value!r}")
    try:
        return {"type": int(parts[0]), "id": int(parts[1]), "num": int(parts[2])}
    except ValueError as e:
        raise ConfigError(f"无法解析商品价格：{value!r}") from e


def parse_limit(value: str) -> dict[str, Any]:
    parts = str(value or "").split(":")
    try:
        limit_type = int(parts[0])
        limit_num = int(parts[-1])
    except (ValueError, IndexError) as e:
        raise ConfigError(f"无法解析限购：{value!r}") from e
    if limit_type not in LIMIT_FIELDS:
        raise ConfigError(f"不支持的限购周期类型：{value!r}")
    field, label = LIMIT_FIELDS[limit_type]
    return {"type": limit_type, "num": limit_num, "field": field, "label": label}


def parse_unlock(value: str) -> tuple[str | None, int | None, str]:
    raw = str(value or "").strip()
    if not raw:
        return "", 0, ""
    m = re.fullmatch(r"(EBFLevel|PeriodLogin)\$(\d+)", raw)
    if m:
        threshold = int(m.group(2))
        if m.group(1) == "EBFLevel":
            return "pr", threshold, f"永恒战场通过{threshold}个大关"
        return "ulw", threshold, f"本期累计登录≥{threshold}天"
    return None, None, raw

def parse_material(value: str) -> dict[str, int]:
    parts = str(value or "").split(":")
    if len(parts) != 3:
        raise ConfigError(f"无法解析材料：{value!r}")
    try:
        return {"type": int(parts[0]), "id": int(parts[1]), "num": int(parts[2])}
    except ValueError as e:
        raise ConfigError(f"无法解析材料：{value!r}") from e


def material_label(mtype: int, mid: int) -> str:
    if mtype == 104 and mid == 1:
        return "钻石"
    if mtype == 8 and mid == 1:
        return "金币"
    if mtype == 8 and mid == 33:
        return "金豆"
    return f"材料{mtype}:{mid}"


def parse_simple_params(raw: str, option_labels: dict[str, str] | None = None) -> dict[str, Any]:
    text = str(raw or "")
    labels = option_labels or {}
    if text.startswith("BatchMaterial,") or text.startswith("Material,"):
        parts = text.split(",")
        return {"kind": "BatchMaterial", "grant": parse_material(parts[1])}
    if text.startswith("CommonEnhancePrize,"):
        parts = text.split(",")
        combo_type = str(parts[3] if len(parts) > 3 else "").strip()
        cands = [int(x) for x in str(parts[4] if len(parts) > 4 else "").split("#") if x.strip().isdigit()]
        return {"kind": "CommonEnhancePrize", "comboType": combo_type, "candidates": cands}
    if text.startswith("Choice,"):
        options: list[dict[str, Any]] = []
        for seg in text.split("|")[1:]:
            seg = seg.strip()
            if not seg:
                continue
            parts = seg.split(",")
            kind = parts[0]
            idx = len(options)
            if kind == "Material":
                mat = parse_material(parts[1])
                ident = f"{mat['type']}:{mat['id']}"
                options.append({
                    "index": idx, "kind": "Material", "ident": ident,
                    "type": mat["type"], "id": mat["id"], "num": mat["num"],
                    "label": material_label(mat["type"], mat["id"]), "raw": seg,
                })
            elif kind in ("PetOpen", "PetGain", "PetSkinBuy"):
                ident_val = int(parts[1])
                ident = f"{kind.lower()}:{ident_val}"
                prefix = {"PetOpen": "开启进化", "PetGain": "直接获得", "PetSkinBuy": "皮肤"}[kind]
                label = labels.get(str(ident_val)) or f"{prefix}{ident_val}"
                options.append({
                    "index": idx, "kind": kind, "ident": ident, "raceId": ident_val,
                    "label": label, "raw": seg,
                })
            else:
                options.append({
                    "index": idx, "kind": kind, "ident": f"{kind}:{parts[1] if len(parts) > 1 else ''}",
                    "label": f"{kind}:{parts[1] if len(parts) > 1 else ''}", "raw": seg,
                })
        return {"kind": "Choice", "options": options}
    return {"kind": "Unknown", "simpleParams": text}


def load_shop_config(path: str = DEFAULT_CONFIG) -> dict[int, dict[str, Any]]:
    try:
        data = WRITE_UTILS.load_json_object(path, label="永恒战场商店配置")
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    cur = data.get("currency")
    if not isinstance(cur, dict):
        raise ConfigError(f"永恒战场商店货币配置必须是对象：{cur!r}")
    try:
        cur_type, cur_id = int(cur.get("type") or 0), int(cur.get("id") or 0)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"永恒战场商店货币配置非法：{cur!r}") from exc
    if cur_type != CURRENCY_TYPE or cur_id != CURRENCY_ID:
        raise ConfigError(f"永恒战场商店货币配置与脚本不一致：{cur!r}")
    try:
        shop_id, act_id = int(data.get("shopId") or 0), int(data.get("actId") or 0)
    except (TypeError, ValueError) as exc:
        raise ConfigError("永恒战场商店 shopId/actId 配置非法") from exc
    if shop_id != SHOP_ID or act_id != ACT_ID:
        raise ConfigError("永恒战场商店 shopId/actId 配置与脚本不一致")
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise ConfigError("永恒战场商店配置 items 必须是数组")
    items: dict[int, dict[str, Any]] = {}
    for pos, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise ConfigError(f"永恒战场商店配置 items[{pos}] 必须是对象")
        try:
            idx = int(raw.get("serverId", raw.get("id")))
            if idx < 0:
                raise ValueError(f"商品 index 不能为负数：{idx}")
            cost = parse_cost(raw["cost"])
            limit = parse_limit(raw["limit"])
            unlock_field, unlock_threshold, unlock_desc = parse_unlock(raw.get("unlock") or "")
            option_labels = raw.get("optionLabels") or {}
            if not isinstance(option_labels, dict):
                raise ValueError("optionLabels 必须是对象")
            parsed = parse_simple_params(raw.get("simpleParams") or "", option_labels)
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"永恒战场商店配置 items[{pos}] 条目非法：{exc}") from exc
        item = dict(raw)
        item.update({
            "index": idx, "cost": cost, "costNum": cost["num"],
            "limitType": limit["type"], "limitNum": limit["num"],
            "limitKey": limit["field"], "limitLabel": limit["label"],
            "unlockField": unlock_field, "unlockThreshold": unlock_threshold, "unlockDesc": unlock_desc,
            "kind": parsed["kind"],
        })
        for k in ("grant", "comboType", "candidates", "options"):
            if k in parsed:
                item[k] = parsed[k]
        EXCHANGE_POLICY.annotate_item(item)
        items[idx] = item
    if not items:
        raise ConfigError("永恒战场商店配置为空")
    return items


def parse_pick(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        raise ConfigError("空的 --pick")
    head, sep, rest = raw.partition(":")
    if not sep or not head.strip().isdigit():
        raise ConfigError(f"--pick 格式错误：{text!r}（应为 商品index:pet=raceId / :petId=id / :opt=选项 / :qty=数量，可用冒号组合多项）")
    spec: dict[str, Any] = {
        "item": int(head), "qty": 1, "petRace": 0, "petId": 0, "opt": None, "raw": raw,
    }
    rest = rest.strip()
    if not rest:
        return spec
    try:
        for token in rest.split(":"):
            token = token.strip()
            if not token:
                continue
            if token.startswith("pet="):
                spec["petRace"] = int(token[4:])
            elif token.startswith("petId="):
                spec["petId"] = int(token[6:])
            elif token.startswith("opt="):
                spec["opt"] = token[4:].strip()
            elif token.startswith("qty="):
                spec["qty"] = int(token[4:])
            elif token.isdigit():
                spec["qty"] = int(token)
            elif re.fullmatch(r"\d+:\d+", token):
                spec["opt"] = token
            elif re.fullmatch(r"#\d+", token):
                spec["opt"] = token
            else:
                raise ConfigError(f"--pick 参数无法识别：{text!r}")
    except ValueError as e:
        raise ConfigError(f"--pick 参数无法解析：{text!r}") from e
    if spec["qty"] <= 0:
        raise ConfigError(f"--pick 数量必须为正：{text!r}")
    return spec


def parse_picks(values: list[str] | None) -> list[dict[str, Any]]:
    return [parse_pick(x) for x in (values or [])]


def resolve_option(item: dict[str, Any], value: str) -> tuple[dict[str, Any] | None, str | None]:
    options = item.get("options") or []
    text = str(value).strip()
    if text.startswith("#") and text[1:].isdigit():
        idx = int(text[1:]) - 1
        if 0 <= idx < len(options):
            return options[idx], None
        return None, f"选项序号越界：{value}（共 {len(options)} 项）"
    if text.isdigit():
        idx = int(text)
        if 0 <= idx < len(options):
            return options[idx], None
        return None, f"选项下标越界：{value}（0 基，共 {len(options)} 项）"
    exact_ident = [o for o in options if o.get("ident") == text]
    if len(exact_ident) == 1:
        return exact_ident[0], None
    exact_label = [o for o in options if o.get("label") == text]
    if len(exact_label) == 1:
        return exact_label[0], None
    named = [o for o in options if text and text in f"{o.get('ident','')} {o.get('label','')}"]
    if len(named) == 1:
        return named[0], None
    if len(named) > 1:
        return None, f"选项匹配到多个：{value} → {[o.get('ident') for o in named]}"
    return None, f"未找到选项：{value}"


def _strict_count(value: Any, label: str) -> int:
    if value is None:
        return 0
    return int(WRITE_UTILS.parse_strict_int(value, label=label, positive=False))


def shop_state(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"商店回包必须是对象：{type(raw).__name__}")
    shop = raw.get("si1")
    if shop is None:
        return None
    if not isinstance(shop, dict):
        raise ValueError(f"商店回包 si1 必须是对象：{type(shop).__name__}")
    return shop if shop else None


def shop_progress(raw: dict[str, Any] | None) -> dict[str, int]:
    shop = shop_state(raw) or {}
    return {
        "pr": _strict_count(shop.get("pr"), "永恒战场商店 pr"),
        "ulw": _strict_count(shop.get("ulw"), "永恒战场商店 ulw"),
    }


def item_state(raw: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    shop = shop_state(raw) or {}
    key = f"bi{item['index']}"
    st = shop.get(key)
    if st is None:
        st = {}
    if not isinstance(st, dict):
        raise ValueError(f"商店状态 {key} 必须是对象")
    return {
        "used": _strict_count(st.get(item["limitKey"]), f"商店状态 {key}.{item['limitKey']}"),
        "raw": st,
    }


def option_owned(st: dict[str, Any], opt_idx: int) -> bool:
    if not isinstance(st, dict):
        raise ValueError("商品状态必须是对象")
    raw = st.get("raw")
    if not isinstance(raw, dict):
        raise ValueError("商品状态 raw 必须是对象")
    pv = raw.get("pv")
    if pv is None:
        pv = {}
    if not isinstance(pv, dict):
        raise ValueError("商品状态 pv 必须是对象")
    pl = pv.get("pl")
    if pl is None:
        pl = []
    if not isinstance(pl, list):
        raise ValueError("商品状态 pv.pl 必须是数组")
    flags: list[bool] = []
    for idx, entry in enumerate(pl):
        if not isinstance(entry, dict):
            raise ValueError(f"商品状态 pv.pl[{idx}] 必须是对象")
        flags.append(any(WRITE_UTILS.require_optional_bool_flag(entry.get(k), label=f"pv.pl[{idx}].{k}")
                         for k in ("pg", "po")))
    return flags[opt_idx] if 0 <= opt_idx < len(flags) else False


def _parse_snapshot(snapshot: Any) -> dict[str, Any]:
    """严格解析永恒战场商店读取快照；畸形结构直接抛 ValueError。"""
    if not isinstance(snapshot, dict):
        raise ValueError(f"读取快照不是对象：{type(snapshot).__name__}")
    raw_errors = snapshot.get("errors")
    if raw_errors is None:
        raw_errors = []
    if not isinstance(raw_errors, list):
        raise ValueError("快照 errors 必须是数组")
    errors: list[str] = []
    for idx, msg in enumerate(raw_errors):
        if not isinstance(msg, str):
            raise ValueError(f"快照 errors[{idx}] 必须是字符串")
        errors.append(msg)
    raw = snapshot.get("shopRaw")
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError(f"快照 shopRaw 必须是对象：{type(raw).__name__}")
    shop = shop_state(raw)
    progress = shop_progress(raw)
    coins_raw = snapshot.get("currency")
    coins = None if coins_raw is None else int(WRITE_UTILS.parse_strict_int(
        coins_raw, label="快照 currency", positive=False))
    pack = WRITE_UTILS.require_pet_snapshot_list(
        snapshot.get("pack"), label="快照 pack", source="读取快照", require_bag="pack")
    warehouse = WRITE_UTILS.require_pet_snapshot_list(
        snapshot.get("warehouse"), label="快照 warehouse", source="读取快照", require_bag="vip")
    inventory = snapshot.get("inventory")
    if inventory is None:
        inventory = {}
    if not isinstance(inventory, dict):
        raise ValueError("快照 inventory 必须是对象")
    normalized_inventory: dict[str, Any] = {}
    for key, value in inventory.items():
        if not isinstance(key, str):
            raise ValueError(f"快照 inventory 键必须是字符串：{key!r}")
        normalized_inventory[key] = (
            None if value is None else int(WRITE_UTILS.parse_strict_int(
                value, label=f"快照 inventory[{key!r}]", positive=False)))
    return {
        "errors": errors, "raw": raw, "shop": shop,
        "pr": progress["pr"], "ulw": progress["ulw"],
        "coins": coins, "pack": pack, "warehouse": warehouse,
        "inventory": normalized_inventory,
    }


_PET_ACQUIRE_MOD: Any = None


def _pet_acquire() -> Any:
    global _PET_ACQUIRE_MOD
    if _PET_ACQUIRE_MOD is None:
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if repo not in sys.path:
            sys.path.insert(0, repo)
        from aoqi import pet_acquire
        _PET_ACQUIRE_MOD = pet_acquire
    return _PET_ACQUIRE_MOD


def shop_evo_entry(race_id: int) -> dict[str, Any] | None:
    return _pet_acquire().evo_entry(race_id)


def _find_shop_prereq(pets: list[dict[str, Any]], race_id: int) -> dict[str, Any] | None:
    return _pet_acquire().find_prereq(pets, race_id)


def shop_pet_choice_meta(opt: dict[str, Any], pack: list[dict[str, Any]],
                         warehouse: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """校验 Choice 中 PetOpen/PetGain 选项并生成购买后的进化/入库计划。"""
    return _pet_acquire().resolve_pet_acquisition(
        opt.get("kind"), opt.get("raceId"), pack, warehouse,
        label=str(opt.get("label") or opt.get("raceId") or ""),
    )


def shop_apply_pet_choice(row: dict[str, Any], client: Any, wait_ms: int,
                          throttle_ms: int) -> dict[str, Any]:
    """PetOpen 购买成功后串接取回前置（如需）与 1022_1 进化/新获得。"""
    return _pet_acquire().apply_pet_acquisition(row, client, wait_ms, throttle_ms)


def pick_inventory_keys(picks: list[dict[str, Any]], items: dict[int, dict[str, Any]]) -> list[str]:
    keys: list[str] = []
    for pick in picks:
        item = items.get(int(pick["item"]))
        if not item:
            continue
        if item.get("kind") == "BatchMaterial":
            grant = item.get("grant") or {}
            keys.append(f"{int(grant.get('type') or 0)}:{int(grant.get('id') or 0)}")
        elif item.get("kind") == "Choice" and pick.get("opt"):
            opt, err = resolve_option(item, str(pick["opt"]))
            if not err and opt and opt.get("kind") == "Material":
                keys.append(f"{int(opt.get('type') or 0)}:{int(opt.get('id') or 0)}")
    return sorted(set(keys), key=lambda x: tuple(int(t) for t in x.split(":")))


def build_read_js(config_path: str = DEFAULT_CONFIG, inventory_keys: list[str] | None = None,
                  wait_ms: int = 8000) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "shopId": SHOP_ID, "actId": ACT_ID, "shopKey": "si1",
        "readCmd": SHOP_READ_CMD, "currency": {"type": CURRENCY_TYPE, "id": CURRENCY_ID},
        "inventoryKeys": list(inventory_keys or []),
        "combos": list(COMBO_LABELS.keys()),
    }
    _ = config_path
    return READ_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def eligible_astrolabe_chains(pet: dict[str, Any]) -> list[int]:
    """返回可激活普通星迹链（内圈与外圈均未点亮且非专属）的 chainIndex 列表。"""
    chains = pet.get("astrolabeChains")
    if not isinstance(chains, list):
        return []
    out: list[int] = []
    for ch in chains:
        if not isinstance(ch, dict):
            continue
        slots = ch.get("slots") or []
        if not isinstance(slots, list) or any(
                isinstance(x, dict) and x.get("isExclusive") for x in slots):
            continue
        junior = next((x for x in slots if isinstance(x, dict) and x.get("isJunior")), None)
        senior = next((x for x in slots if isinstance(x, dict) and x.get("isSenior")), None)
        if not junior or not senior or junior.get("isTBD") or senior.get("isTBD"):
            continue
        if not junior.get("isLighted") and not senior.get("isLighted"):
            out.append(int(ch.get("index") if ch.get("index") is not None else 0))
    return out


def strengthen_precheck(pet: dict[str, Any], combo: str) -> str | None:
    reach = pet.get("reachCombo") or {}
    if not isinstance(reach, dict):
        reach = {}
    if combo == "11-91-31-62-41" and reach.get(combo) is True:
        return "目标精灵已达到神运极品组合，禁止重复兑换"
    if combo == "84":
        if not eligible_astrolabe_chains(pet):
            return "目标精灵没有可激活的普通星迹线（需内圈与外圈均未激活）"
    if combo == "92":
        stage = int(pet.get("sourceStage") or 0)
        max_stage = int(pet.get("sourceMaxStage") or 0)
        if max_stage > 0 and stage >= max_stage:
            return "目标精灵源兽神觉已满阶，无法继续兑换"
    if combo == "34":
        # 指定通灵师装备1颗红星：至少需要一个已装备金色星神的非万变槽位
        slots = pet.get("stargodSlots")
        if isinstance(slots, list) and slots and not any(
                s.get("state") == 1 and not s.get("changeable") for s in slots if isinstance(s, dict)):
            return "目标精灵没有可用于装备红星的星神槽"
    if combo not in COMBO_LABELS:
        return f"暂不支持的强化组合：{combo}"
    return None


def build_plan(items: dict[int, dict[str, Any]], picks: list[dict[str, Any]],
               snapshot: dict[str, Any], inventory_keys: list[str] | None = None) -> dict[str, Any]:
    try:
        parsed = _parse_snapshot(snapshot)
    except ValueError as exc:
        err = f"读取快照记录非法：{exc}"
        return {
            "canApply": False, "errors": [err], "warnings": [], "rows": [],
            "currencyBefore": None, "currencyAfter": None, "totalCost": 0,
            "ebf": {"pr": None, "ulw": None},
            "shop": {}, "inventoryBefore": {}, "snapshotError": str(exc),
        }
    raw = parsed["raw"]
    shop = parsed["shop"]
    coins = parsed["coins"]
    pack = parsed["pack"]
    warehouse = parsed["warehouse"]
    inventory = parsed["inventory"]
    pr = parsed["pr"]
    ulw = parsed["ulw"]
    plan: dict[str, Any] = {
        "canApply": True, "errors": [], "warnings": [], "rows": [],
        "currencyBefore": coins, "currencyAfter": coins,
        "totalCost": 0,
        "ebf": {"pr": pr, "ulw": ulw},
        "shop": {
            str(i): {
                "name": it["name"], "cost": it["costNum"], "limit": it["limitNum"],
                "limitLabel": it["limitLabel"], "unlock": it.get("unlockDesc") or "",
                "kind": it["kind"], "used": item_state(raw, it)["used"],
                **({"forbiddenReason": it["forbiddenReason"]} if it.get("forbiddenReason") else {}),
            }
            for i, it in sorted(items.items())
        },
        "inventoryBefore": {k: inventory.get(k) for k in (inventory_keys or [])},
    }
    if not shop:
        plan["errors"].append("未检测到永恒战场商店数据 si1")
    if coins is None:
        plan["errors"].append("永恒战勋余额读取失败")
    spent = 0
    planned_used: dict[int, int] = {}
    seen_choices: dict[str, int] = {}
    used_pred_ids: dict[int, int] = {}
    used_target_races: dict[int, int] = {}

    for seq, pick in enumerate(picks, 1):
        idx = int(pick["item"])
        item = items.get(idx)
        row: dict[str, Any] = {
            "seq": seq, "index": idx, "rawPick": pick.get("raw"),
            "qty": int(pick.get("qty") or 1), "action": "blocked",
        }
        if not item:
            row["blockedReason"] = f"未知商品 index：{idx}"
            plan["errors"].append(f"#{seq} {row['blockedReason']}")
            plan["rows"].append(row)
            continue
        qty = row["qty"]
        cost_total = int(item["costNum"]) * qty
        st = item_state(raw, item)
        row.update({
            "name": item["name"], "kind": item["kind"], "cost": int(item["costNum"]),
            "costTotal": cost_total, "limit": int(item["limitNum"]),
            "limitLabel": item["limitLabel"], "usedBefore": st["used"], "unlocked": True,
            "unlockDesc": item.get("unlockDesc") or "",
        })
        if item.get("forbiddenReason"):
            row["forbiddenReason"] = item["forbiddenReason"]
        blocked: str | None = None
        field = item.get("unlockField")
        threshold = item.get("unlockThreshold")
        if item.get("forbiddenReason"):
            blocked = item["forbiddenReason"]
        elif not shop:
            blocked = "未检测到永恒战场商店数据 si1"
        elif coins is None:
            blocked = "永恒战勋余额读取失败"
        elif field is None or threshold is None:
            blocked = f"解锁条件未支持：{item.get('unlockDesc') or item.get('unlock') or '未知'}"
        elif int(parsed.get(field, 0)) < int(threshold):
            row["unlocked"] = False
            cur_val = parsed.get(field, 0)
            unit = "个大关" if field == "pr" else "天"
            blocked = f"未解锁：{item.get('unlockDesc')}，当前 {cur_val}{unit}"
        elif st["used"] + planned_used.get(idx, 0) + qty > int(item["limitNum"]):
            blocked = (f"超过限购（{row['limitLabel']}）：已兑换 {st['used']}，"
                       f"计划累计 {planned_used.get(idx, 0) + qty}，上限 {item['limitNum']}")
        elif int(item["cost"]["type"]) != CURRENCY_TYPE or int(item["cost"]["id"]) != CURRENCY_ID:
            blocked = f"价格货币不是{CURRENCY_NAME}：{item['cost']}"
        elif coins - spent - cost_total < 0:
            blocked = f"{CURRENCY_NAME}不足：余额 {coins}，已计划花费 {spent}，本次需要 {cost_total}"
        else:
            kind = item["kind"]
            if kind == "BatchMaterial":
                if pick.get("petRace") or pick.get("petId") or pick.get("opt"):
                    blocked = "批量材料商品不接受 pet=/opt= 参数"
            elif kind == "Choice":
                if qty != 1:
                    blocked = "任选商品每次只能兑换 1 个"
                elif not pick.get("opt"):
                    blocked = "任选商品必须指定 opt=选项下标/类型:id/名称"
                else:
                    opt, err = resolve_option(item, str(pick["opt"]))
                    if err:
                        blocked = err
                    elif opt.get("forbiddenReason"):
                        row["optionForbiddenReason"] = opt["forbiddenReason"]
                        blocked = opt["forbiddenReason"]
                    elif opt["kind"] in ("PetOpen", "PetGain", "PetSkinBuy") and option_owned(st, int(opt["index"])):
                        blocked = f"任选精灵在商店状态中已获得/已开启：{opt['ident']} {opt['label']}"
                    else:
                        row["option"] = {
                            "index": opt["index"], "ident": opt["ident"], "label": opt["label"],
                            "kind": opt["kind"], "type": opt.get("type"), "id": opt.get("id"),
                            "num": opt.get("num"), "raw": opt["raw"],
                        }
                        row["guardChoice"] = f"{idx}:{item['name']}→{opt['ident']} {opt['label']}"
                        if opt["kind"] in ("PetOpen", "PetGain"):
                            pet_meta, pet_err = shop_pet_choice_meta(opt, pack, warehouse)
                            if pet_err:
                                blocked = pet_err
                            else:
                                row["petChoice"] = pet_meta
                                if pet_meta["kind"] == "PetOpen":
                                    row["action"] = "buy_then_evolve"
            elif kind == "CommonEnhancePrize":
                combo = str(item.get("comboType") or "")
                if pick.get("opt"):
                    blocked = "强化商品不接受 opt= 参数"
                elif qty != 1 and combo != "84":
                    blocked = "该强化商品每次只能兑换 1 个"
                else:
                    race = int(pick.get("petRace") or 0)
                    pid = int(pick.get("petId") or 0)
                    candidates = [int(x) for x in (item.get("candidates") or [])]
                    pack_hit: list[dict[str, Any]] = []
                    if pid:
                        pack_hit = [p for p in pack if int(p.get("id") or 0) == pid]
                        if not pack_hit:
                            wh_hit = [p for p in warehouse if int(p.get("id") or 0) == pid]
                            blocked = "目标精灵在仓库，需先取回背包" if wh_hit else f"背包中未找到实例 id={pid}"
                        else:
                            pet = pack_hit[0]
                            if race and int(pet.get("raceId") or 0) != race:
                                blocked = f"实例 id={pid} 的 raceId={pet.get('raceId')} 与 pet={race} 不一致"
                            elif candidates and int(pet.get("raceId") or 0) not in candidates:
                                blocked = f"精灵 raceId={pet.get('raceId')} 不在该商品候选列表内"
                    elif race:
                        if candidates and race not in candidates:
                            blocked = f"精灵 raceId={race} 不在该商品候选列表内"
                        else:
                            matches = [p for p in pack if int(p.get("raceId") or 0) == race]
                            if len(matches) > 1:
                                ids = [int(p.get("id") or 0) for p in matches]
                                blocked = f"背包中有多个该精灵实例 {ids}，请改用 petId="
                            elif not matches:
                                wh_matches = [p for p in warehouse if int(p.get("raceId") or 0) == race]
                                blocked = "目标精灵在仓库，需先取回背包" if wh_matches else f"背包中未找到 raceId={race}"
                            else:
                                pack_hit = matches
                    else:
                        blocked = "强化商品必须指定 pet=raceId 或 petId=实例id"
                    if not blocked and pack_hit:
                        pet = pack_hit[0]
                        row["pet"] = {
                            "id": int(pet.get("id") or 0), "raceId": int(pet.get("raceId") or 0),
                            "name": pet.get("name") or "", "level": int(pet.get("level") or 0),
                        }
                        for extra_key in ("yuanhunSlots", "yuanhunActive", "yuanhunSlotList",
                                          "sourceStar", "sourceStage", "sourceMaxStar", "sourceMaxStage"):
                            if extra_key in pet:
                                row["pet"][extra_key] = pet.get(extra_key)
                        row["comboType"] = combo
                        row["comboLabel"] = COMBO_LABELS.get(combo, combo)
                        blocked = strengthen_precheck(pet, combo)
                        if not blocked and combo == "84":
                            chains = eligible_astrolabe_chains(pet)
                            row["eligibleChains"] = chains
                            if qty > len(chains):
                                blocked = f"可激活普通星迹链不足：需要 {qty}，仅 {len(chains)} 条"
                            else:
                                row["chainIndices"] = chains[:qty]
                        row["guardChoice"] = (
                            f"{idx}:{item['name']}→{int(pet.get('raceId') or 0)} {pet.get('name') or ''}".strip()
                        )
            else:
                blocked = f"暂不支持的商品类型：{kind}"

        if not blocked:
            pc = row.get("petChoice") or {}
            target_race = int(pc.get("raceId") or 0)
            pred_id = int(pc.get("predId") or 0)
            if target_race > 0 and target_race in used_target_races:
                blocked = f"目标精灵 raceId={target_race} 已被第 {used_target_races[target_race]} 项计划获取，禁止重复兑换"
            elif pred_id > 0 and pred_id in used_pred_ids:
                blocked = f"前置实例 id={pred_id} 已被第 {used_pred_ids[pred_id]} 项计划消耗，禁止重复使用"
            else:
                if target_race > 0:
                    used_target_races[target_race] = seq
                if pred_id > 0:
                    used_pred_ids[pred_id] = seq
        if not blocked:
            choice = row.get("guardChoice")
            if not choice:
                if row["kind"] == "BatchMaterial":
                    row["guardChoice"] = f"{idx}:{item['name']}×{qty}"
                else:
                    blocked = "无法生成 guardChoice"
                choice = row.get("guardChoice")
            if not blocked and choice in seen_choices:
                blocked = f"与第 {seen_choices[choice]} 项 guardChoice 重复：{choice}"
            if not blocked and choice:
                seen_choices[choice] = seq

        if blocked:
            row["blockedReason"] = blocked
            plan["errors"].append(f"#{seq} {idx} {row.get('name') or ''}: {blocked}".strip())
            plan["rows"].append(row)
            continue
        row["action"] = "buy_then_evolve" if row.get("action") == "buy_then_evolve" else "buy"
        chain_indices = row.pop("chainIndices", None)
        if row["kind"] == "CommonEnhancePrize" and chain_indices:
            base_guard = row.get("guardChoice") or ""
            for k, ci in enumerate(chain_indices):
                sub = dict(row)
                sub["seq"] = len(plan["rows"]) + 1
                sub["qty"] = 1
                sub["costTotal"] = int(item["costNum"])
                sub["usedBefore"] = st["used"] + k
                sub["chainIndex"] = int(ci)
                sub["guardChoice"] = f"{base_guard}（星迹链{int(ci)}）"
                sub["payloadTemplate"] = {
                    "esi": SHOP_ID, "bi": idx, "n": 1, "ch": 0,
                    "pi": int(sub["pet"]["id"]), "i": int(ci),
                }
                plan["rows"].append(sub)
                spent += int(item["costNum"])
                planned_used[idx] = planned_used.get(idx, 0) + 1
        else:
            if row["kind"] == "BatchMaterial":
                row["payloadTemplate"] = {"esi": SHOP_ID, "bi": idx, "n": qty}
            elif row["kind"] == "Choice":
                row["payloadTemplate"] = {"esi": SHOP_ID, "bi": idx, "n": 1, "ch": int(row["option"]["index"])}
            elif row["kind"] == "CommonEnhancePrize":
                row["payloadTemplate"] = {
                    "esi": SHOP_ID, "bi": idx, "n": 1, "ch": 0, "pi": int(row["pet"]["id"]),
                }
                if row.get("comboType") == "84":
                    row["chainIndex"] = int((row.get("eligibleChains") or [0])[0])
                    row["guardChoice"] = f"{row.get('guardChoice') or ''}（星迹链{row['chainIndex']}）"
                    row["payloadTemplate"]["i"] = row["chainIndex"]
            plan["rows"].append(row)
            spent += cost_total
            planned_used[idx] = planned_used.get(idx, 0) + qty

    plan["totalCost"] = spent
    plan["currencyAfter"] = (coins - spent) if coins is not None else None
    plan["canApply"] = bool(plan["rows"]) and not plan["errors"] and all(
        r.get("action") in ("buy", "buy_then_evolve") for r in plan["rows"])
    return plan

def build_buy_js(row: dict[str, Any], items: dict[int, dict[str, Any]], wait_ms: int = 8000,
                 throttle_ms: int = 1050) -> str:
    item = items[int(row["index"])]
    kind = row["kind"]
    cfg: dict[str, Any] = {
        "shopId": SHOP_ID, "actId": ACT_ID,
        "readCmd": SHOP_READ_CMD, "buyCmd": SHOP_BUY_CMD,
        "currency": {"type": CURRENCY_TYPE, "id": CURRENCY_ID, "name": CURRENCY_NAME},
        "itemIndex": int(row["index"]), "itemName": row.get("name") or item["name"],
        "kind": kind, "qty": int(row.get("qty") or 1),
        "cost": int(item["costNum"]),
        "limitType": int(item["limitType"]), "limitKey": item["limitKey"],
        "limit": int(item["limitNum"]),
        "unlockField": item.get("unlockField"),
        "unlockThreshold": item.get("unlockThreshold"),
        "unlockRequired": bool(item.get("unlockField")),
        "chainIndex": int(row.get("chainIndex", -1)),
        "comboType": None, "combo": None,
        "petId": 0, "petRace": 0,
        "optionKind": None, "optionIndex": 0, "optionIdent": None,
        "optionType": 0, "optionId": 0, "optionNum": 0,
        "choicePetRace": 0, "choiceDirectNew": False, "choicePredId": 0,
        "choicePredRace": 0, "choicePrereqRaces": [], "choiceNeedsMoveToBag": False,
        "grant": None,
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
    }
    if kind == "CommonEnhancePrize":
        pet = row.get("pet") or {}
        combo = str(item.get("comboType") or "")
        cfg.update({
            "comboType": combo, "combo": combo,
            "petId": int(pet.get("id") or 0), "petRace": int(pet.get("raceId") or 0),
        })
    elif kind == "Choice":
        opt = row.get("option") or {}
        pc = row.get("petChoice") or {}
        cfg.update({
            "optionKind": opt.get("kind"), "optionIndex": int(opt.get("index") or 0),
            "optionIdent": opt.get("ident"), "optionType": int(opt.get("type") or 0),
            "optionId": int(opt.get("id") or 0), "optionNum": int(opt.get("num") or 0),
            "choicePetRace": int(pc.get("raceId") or opt.get("raceId") or 0),
            "choiceDirectNew": bool(pc.get("directNew")),
            "choicePredId": int(pc.get("predId") or 0),
            "choicePredRace": int(pc.get("predRaceId") or 0),
            "choicePrereqRaces": [int(x) for x in (pc.get("prereqRaces") or [])],
            "choiceNeedsMoveToBag": bool(pc.get("needsMoveToBag")),
        })
    elif kind == "BatchMaterial":
        cfg["grant"] = item.get("grant")
    js = WRITE_UTILS.inject_write_resp_classifier(BUY_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, GUARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit("任务契约校验未通过：" + msg)


def guard_step(task_path: str, surface: str) -> None:
    cmd = [sys.executable, GUARD, "step", "--task", os.path.abspath(task_path), "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit(f"操作门禁未通过（{surface}）：{msg}")


def shop_overview(items: dict[int, dict[str, Any]], snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(snapshot, dict):
        raise ValueError(f"读取快照不是对象：{type(snapshot).__name__}")
    raw = snapshot.get("shopRaw")
    if raw is None:
        raw = {}
    shop = shop_state(raw)
    progress = shop_progress(raw)
    rows = []
    for idx, it in sorted(items.items()):
        st = item_state(raw, it)
        field = it.get("unlockField")
        threshold = it.get("unlockThreshold")
        unlocked = (bool(shop) and field is not None and threshold is not None
                    and int(progress.get(field, 0)) >= int(threshold))
        row = {
            "index": idx, "name": it["name"], "kind": it["kind"], "cost": int(it["costNum"]),
            "costCurrency": f"{int(it['cost']['type'])}:{int(it['cost']['id'])}",
            "limit": int(it["limitNum"]), "limitLabel": it["limitLabel"], "used": st["used"],
            "remaining": max(0, int(it["limitNum"]) - st["used"]),
            "unlocked": unlocked, "unlock": it.get("unlockDesc") or "",
            "forbidden": bool(it.get("forbiddenReason")),
        }
        if it.get("forbiddenReason"):
            row["forbiddenReason"] = it["forbiddenReason"]
        if it["kind"] == "Choice":
            row["options"] = [
                {
                    "index": o["index"], "ident": o["ident"], "label": o["label"],
                    "kind": o["kind"], "owned": option_owned(st, int(o["index"])),
                    **({"forbiddenReason": o["forbiddenReason"]} if o.get("forbiddenReason") else {}),
                }
                for o in (it.get("options") or [])
            ]
        rows.append(row)
    return rows


def shop_available(overview: list[dict[str, Any]], coins: Any) -> list[dict[str, Any]]:
    """只返回当前真正可兑换的商品：已解锁、未禁换、有余量、战勋计价、买得起且 Choice 有可选项。

    输出清单不包含锁定、售罄、禁换、非战勋计价、余额不足或候选全部已拥有的商品。
    """
    try:
        balance = int(coins)
    except (TypeError, ValueError):
        return []
    if balance < 0:
        return []
    wanted_currency = f"{CURRENCY_TYPE}:{CURRENCY_ID}"
    out: list[dict[str, Any]] = []
    for row in overview or []:
        if not isinstance(row, dict):
            continue
        if not row.get("unlocked") or row.get("forbidden"):
            continue
        if row.get("costCurrency") != wanted_currency:
            continue
        try:
            remaining = int(row.get("remaining") or 0)
            cost = int(row.get("cost") or 0)
        except (TypeError, ValueError):
            continue
        if remaining <= 0 or cost < 0:
            continue
        max_qty = min(remaining, balance // cost) if cost > 0 else remaining
        if max_qty <= 0:
            continue
        entry: dict[str, Any] = {
            "index": row.get("index"), "name": row.get("name"), "kind": row.get("kind"),
            "cost": cost, "limitLabel": row.get("limitLabel"), "remaining": remaining,
            "maxAffordableQty": max_qty, "maxAffordableCost": max_qty * cost,
        }
        if row.get("kind") == "Choice":
            options = [
                {"index": o.get("index"), "ident": o.get("ident"), "label": o.get("label"), "kind": o.get("kind")}
                for o in (row.get("options") or [])
                if isinstance(o, dict) and not o.get("owned") and not o.get("forbiddenReason")
            ]
            if not options:
                continue
            entry["options"] = options
        out.append(entry)
    return out


READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {
    ok: false, errors: [], pack: [], warehouse: [], shopRaw: null,
    currency: null, inventory: {}, readAt: new Date().toISOString(),
  };
  if (!A || !A.ServiceContainer) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sc = SC.getService('StrengthenComboService');
  if (!pd || !ws) {
    out.errors.push('PetDataService/PetWarehouseService unavailable');
    return out;
  }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient && A.SocketClient.instance;
    let done = false;
    let t = null;
    const cleanup = () => {
      try { sock && sock.removeEventListener(cmd, on); } catch (e) {}
      clearTimeout(t);
    };
    const on = (e) => {
      if (done) return;
      done = true;
      cleanup();
      resolve((e && e.params) ? e.params : (e || {}));
    };
    t = setTimeout(() => {
      if (done) return;
      done = true;
      cleanup();
      resolve({__timeout: true, cmd: cmd});
    }, cfg.waitMs);
    try {
      if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) {
      if (done) return;
      done = true;
      cleanup();
      resolve({__error: (e && e.message) || String(e), cmd: cmd});
    }
  });
  let comboItems = [];
  try {
    comboItems = (cfg.combos || []).map((c) => {
      try {
        return [String(c), A.StrengthenComboItem.createByString(String(c))];
      } catch (e) {
        return [String(c), null];
      }
    });
  } catch (e) { out.errors.push('combo init: ' + ((e && e.message) || String(e))); }
  const petSnap = (p, bag) => {
    const rid = n(safe(() => p.raceId || p._nRaceId));
    const pid = n(safe(() => p.id || p._nPetId));
    const rec = {
      id: pid, raceId: rid, bag: bag,
      name: String(safe(() => p.name || p._sName) || ''),
      level: n(safe(() => p.level || p._nLevel)),
      power: n(safe(() => p.battlePower || p._nBattlePower)),
      sourceStar: 0, sourceStage: 0, sourceMaxStar: 0, sourceMaxStage: 0,
      yuanhunActive: 0, yuanhunSlots: 0, yuanhunMaxLevel: 0, yuanhunSlotList: [],
      reachCombo: {},
    };
    try {
      const se = safe(() => p.petSacredEquipment) || safe(() => p.petBuild && p.petBuild.pro_sacredEquipment && p.petBuild.pro_sacredEquipment.sacredEquipment);
      const slot = (se && se.slots && se.slots[0]) || (se && se.getSlot ? se.getSlot() : null);
      if (slot) {
        rec.sourceStar = n(safe(() => slot._nStarLevel || slot.starLevel || slot._nLevel));
        rec.sourceStage = n(safe(() => slot._nStageLevel || slot.stageLevel || slot._nStage));
        rec.sourceMaxStar = n(safe(() => slot._nMaxStarLevel || slot.maxStarLevel || slot._nMaxLevel));
        rec.sourceMaxStage = n(safe(() => slot._nMaxStageLevel || slot.maxStageLevel || slot._nMaxStage));
      }
    } catch (e) {}
    try {
      const pb = safe(() => p.petBadge) || safe(() => p.petBuild && p.petBuild.pro_badge && p.petBuild.pro_badge.badge);
      const slots = pb && pb.slots ? Array.from(pb.slots) : [];
      rec.yuanhunSlots = slots.length;
      rec.yuanhunActive = slots.filter((s) => s && s.isActivateExclusive).length;
      rec.yuanhunMaxLevel = slots.reduce((m, s) => Math.max(m, n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0))), 0);
      rec.yuanhunSlotList = slots.map((s, idx) => ({
        index: idx,
        jobId: n(safe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0)),
        jobLevel: n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0)),
        exclusiveId: n(safe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!safe(() => s && s.isActivateExclusive),
      }));
    } catch (e) {}
    rec.stargodSlots = [];
    try {
      const sg = safe(() => p.starGod) || safe(() => p.petStarGod) || safe(() => p.petBuild && p.petBuild.pro_starGod && p.petBuild.pro_starGod.starGod);
      const slots = sg && (Array.isArray(sg.slots) ? sg.slots : (sg._slots && Array.from(sg._slots)));
      if (slots) rec.stargodSlots = slots.map((sl, si) => ({
        index: si,
        state: n(safe(() => sl.state)),
        changeable: !!safe(() => sl.changeable),
      }));
    } catch (e) {}
    rec.astrolabeChains = [];
    try {
      const astro = safe(() => p.petAstrolabe) || safe(() => p.petBuild && p.petBuild.pro_astrolabe && p.petBuild.pro_astrolabe.astrolabe);
      const chains = astro && Array.isArray(astro.chains) ? astro.chains : [];
      rec.astrolabeChains = chains.map((ch, ci) => {
        const slots = Array.isArray(ch && ch.slots) ? ch.slots : [];
        return {
          index: n(safe(() => ch.index)) || ci,
          slots: slots.map((sl, si) => {
            const def = safe(() => sl.getTraceDefine()) || {};
            const loc = def.locatedType || {};
            return {
              index: si,
              defineId: n(safe(() => sl.defineId || sl._defineId || def.defineId)),
              isLighted: !!safe(() => sl.isLighted),
              isExclusive: !!safe(() => def.isExclusive),
              isSenior: !!safe(() => loc.isSenior),
              isJunior: !!safe(() => loc.isJunior),
              isCenter: !!safe(() => loc.isCenter),
              isTBD: !!safe(() => def.isTBD),
            };
          }),
        };
      });
    } catch (e) {}
    for (const pair of comboItems) {
      const c = pair[0];
      const it = pair[1];
      if (!it || !sc) continue;
      rec.reachCombo[c] = !!safe(() => sc.checkPetIsReachCombo(p, it));
    }
    rec.isSourceStarMax = rec.sourceMaxStar > 0 && rec.sourceStar >= rec.sourceMaxStar;
    rec.isSourceStageMax = rec.sourceMaxStage > 0 && rec.sourceStage >= rec.sourceMaxStage;
    return rec;
  };
  try {
    const pack = pd.getMyPets(0, true);
    if (!Array.isArray(pack)) throw new Error('getMyPets 返回不是数组');
    pack.forEach((p, idx) => {
      const rec = petSnap(p, 'pack');
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('pack[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      out.pack.push(rec);
    });
  } catch (e) {
    out.errors.push('pack: ' + ((e && e.message) || String(e)));
  }
  try {
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try {
        ws.viewAllPetInWarehouse((list) => finish({list: list}));
      } catch (e) {
        finish({__error: (e && e.message) || String(e)});
      }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    const whList = Array.isArray(wh.list) ? wh.list : [];
    if (!Array.isArray(wh.list) && !wh.__error) out.errors.push('warehouse 返回不是数组');
    whList.forEach((p, idx) => {
      const rec = {
        id: n(safe(() => p.id || p._nPetId)),
        raceId: n(safe(() => p.raceId || p._nRaceId)),
        name: String(safe(() => p.name || p._sName) || ''),
        level: n(safe(() => p.level || p._nLevel)),
        bag: 'vip',
      };
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('warehouse[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      out.warehouse.push(rec);
    });
  } catch (e) {
    out.errors.push('warehouse svc: ' + ((e && e.message) || String(e)));
  }
  try {
    const raw = await xt(cfg.readCmd, {});
    if (!raw || raw.__timeout || raw.__error) {
      out.errors.push('shop read failed: ' + ((raw && (raw.__error || 'timeout')) || 'empty'));
    } else {
      out.shopRaw = raw;
    }
  } catch (e) {
    out.errors.push('shop read exception: ' + ((e && e.message) || String(e)));
  }
  try {
    const rawCoin = A.ActUtil.getMyMaterilaById(Number(cfg.currency.type), Number(cfg.currency.id));
    out.currency = rawCoin === null || rawCoin === undefined ? null : n(rawCoin);
  } catch (e) {
    out.currency = null;
  }
  for (const key of (cfg.inventoryKeys || [])) {
    const parts = String(key).split(':');
    try {
      const v = A.ActUtil.getMyMaterilaById(Number(parts[0]), Number(parts[1]));
      out.inventory[key] = v === null || v === undefined ? null : n(v);
    } catch (e) {
      out.inventory[key] = null;
    }
  }
  out.ok = out.errors.length === 0 && !!out.shopRaw;
  return out;
})()
"""


BUY_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {
    ok: false, sent: false, errors: [], warnings: [], itemIndex: cfg.itemIndex,
    itemName: cfg.itemName, kind: cfg.kind, qty: cfg.qty,
    payload: null, resp: null, before: null, after: null, verify: {},
    writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, ambiguous: false, respError: null,
    ambiguousConfirmedWrite: 0, verifiedByReadback: false,
    at: new Date().toISOString(),
  };
  if (!A || !A.ServiceContainer || !A.SocketClient) {
    out.errors.push('AQLib unavailable');
    return out;
  }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const sc = SC.getService('StrengthenComboService');
  if (!pd) {
    out.errors.push('PetDataService unavailable');
    return out;
  }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient && A.SocketClient.instance;
    let done = false;
    let t = null;
    const cleanup = () => {
      try { sock && sock.removeEventListener(cmd, on); } catch (e) {}
      clearTimeout(t);
    };
    const on = (e) => {
      if (done) return;
      done = true;
      cleanup();
      resolve((e && e.params) ? e.params : (e || {}));
    };
    t = setTimeout(() => {
      if (done) return;
      done = true;
      cleanup();
      resolve({__timeout: true, cmd: cmd});
    }, cfg.waitMs);
    try {
      if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) {
      if (done) return;
      done = true;
      cleanup();
      resolve({__error: (e && e.message) || String(e), cmd: cmd});
    }
  });
__WRITE_RESP_CLASSIFIER__
  const respOk = (r) => classifyWriteResp(r).ok;
  const strictNonneg = (v, label) => {
    const x = Number(v);
    if (v === null || v === undefined || !Number.isFinite(x) || x < 0 || Math.floor(x) !== x) {
      throw new Error(label + ' 非法：' + String(v));
    }
    return x;
  };
  const shopOf = (raw) => {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('商店回包不是对象');
    const shop = raw.si1;
    if (!shop || typeof shop !== 'object' || Array.isArray(shop)) throw new Error('商店回包 si1 不是对象');
    return shop;
  };
  const stateOf = (raw) => {
    const shop = shopOf(raw);
    const key = 'bi' + cfg.itemIndex;
    const st0 = shop[key];
    if (st0 !== undefined && st0 !== null && (typeof st0 !== 'object' || Array.isArray(st0))) {
      throw new Error('商店状态 ' + key + ' 不是对象');
    }
    const st = st0 || {};
    const used = st[cfg.limitKey] === undefined || st[cfg.limitKey] === null
      ? 0 : strictNonneg(st[cfg.limitKey], '商店状态 ' + key + '.' + cfg.limitKey);
    const pr = shop.pr === undefined || shop.pr === null ? 0 : strictNonneg(shop.pr, '商店 si1.pr');
    const ulw = shop.ulw === undefined || shop.ulw === null ? 0 : strictNonneg(shop.ulw, '商店 si1.ulw');
    return {used: used, raw: st, pr: pr, ulw: ulw};
  };
  const coinOf = () => {
    const v = A.ActUtil.getMyMaterilaById(Number(cfg.currency.type), Number(cfg.currency.id));
    if (v === null || v === undefined) return null;
    return strictNonneg(v, '永恒战勋余额');
  };
  const invOf = (t, i) => {
    const v = A.ActUtil.getMyMaterilaById(Number(t), Number(i));
    if (v === null || v === undefined) return null;
    return strictNonneg(v, '养成材料库存');
  };
  let comboItem = null;
  if (cfg.combo) {
    try { comboItem = A.StrengthenComboItem.createByString(String(cfg.combo)); } catch (e) {}
  }
  const petSnap = (p) => {
    const rec = {
      id: n(safe(() => p.id || p._nPetId)),
      raceId: n(safe(() => p.raceId || p._nRaceId)),
      name: String(safe(() => p.name || p._sName) || ''),
      level: n(safe(() => p.level || p._nLevel)),
      sourceStar: 0, sourceStage: 0, sourceMaxStar: 0, sourceMaxStage: 0,
      yuanhunActive: 0, yuanhunSlots: 0, yuanhunMaxLevel: 0, yuanhunSlotList: [],
      reachCombo: false,
    };
    try {
      const se = safe(() => p.petSacredEquipment) || safe(() => p.petBuild && p.petBuild.pro_sacredEquipment && p.petBuild.pro_sacredEquipment.sacredEquipment);
      const slot = (se && se.slots && se.slots[0]) || (se && se.getSlot ? se.getSlot() : null);
      if (slot) {
        rec.sourceStar = n(safe(() => slot._nStarLevel || slot.starLevel || slot._nLevel));
        rec.sourceStage = n(safe(() => slot._nStageLevel || slot.stageLevel || slot._nStage));
        rec.sourceMaxStar = n(safe(() => slot._nMaxStarLevel || slot.maxStarLevel || slot._nMaxLevel));
        rec.sourceMaxStage = n(safe(() => slot._nMaxStageLevel || slot.maxStageLevel || slot._nMaxStage));
      }
    } catch (e) {}
    try {
      const pb = safe(() => p.petBadge) || safe(() => p.petBuild && p.petBuild.pro_badge && p.petBuild.pro_badge.badge);
      const slots = pb && pb.slots ? Array.from(pb.slots) : [];
      rec.yuanhunSlots = slots.length;
      rec.yuanhunActive = slots.filter((s) => s && s.isActivateExclusive).length;
      rec.yuanhunMaxLevel = slots.reduce((m, s) => Math.max(m, n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0))), 0);
      rec.yuanhunSlotList = slots.map((s, idx) => ({
        index: idx,
        jobId: n(safe(() => (s && (typeof s.getJobId === 'function' ? s.getJobId() : s.jobId)) || 0)),
        jobLevel: n(safe(() => (s && typeof s.getJobLevel === 'function' ? s.getJobLevel() : (s && s.jobLevel)) || 0)),
        exclusiveId: n(safe(() => (s && (typeof s.getExclusiveId === 'function' ? s.getExclusiveId() : s.exclusiveId)) || 0)),
        isActivateExclusive: !!safe(() => s && s.isActivateExclusive),
      }));
    } catch (e) {}
    rec.stargodSlots = [];
    try {
      const sg = safe(() => p.starGod) || safe(() => p.petStarGod) || safe(() => p.petBuild && p.petBuild.pro_starGod && p.petBuild.pro_starGod.starGod);
      const slots = sg && (Array.isArray(sg.slots) ? sg.slots : (sg._slots && Array.from(sg._slots)));
      if (slots) rec.stargodSlots = slots.map((sl, si) => ({
        index: si,
        state: n(safe(() => sl.state)),
        changeable: !!safe(() => sl.changeable),
      }));
    } catch (e) {}
    rec.astrolabeChains = [];
    try {
      const astro = safe(() => p.petAstrolabe) || safe(() => p.petBuild && p.petBuild.pro_astrolabe && p.petBuild.pro_astrolabe.astrolabe);
      const chains = astro && Array.isArray(astro.chains) ? astro.chains : [];
      rec.astrolabeChains = chains.map((ch, ci) => {
        const slots = Array.isArray(ch && ch.slots) ? ch.slots : [];
        return {
          index: n(safe(() => ch.index)) || ci,
          slots: slots.map((sl, si) => {
            const def = safe(() => sl.getTraceDefine()) || {};
            const loc = def.locatedType || {};
            return {
              index: si,
              defineId: n(safe(() => sl.defineId || sl._defineId || def.defineId)),
              isLighted: !!safe(() => sl.isLighted),
              isExclusive: !!safe(() => def.isExclusive),
              isSenior: !!safe(() => loc.isSenior),
              isJunior: !!safe(() => loc.isJunior),
              isCenter: !!safe(() => loc.isCenter),
              isTBD: !!safe(() => def.isTBD),
            };
          }),
        };
      });
    } catch (e) {}
    if (comboItem && sc) rec.reachCombo = !!safe(() => sc.checkPetIsReachCombo(p, comboItem));
    rec.isSourceStarMax = rec.sourceMaxStar > 0 && rec.sourceStar >= rec.sourceMaxStar;
    rec.isSourceStageMax = rec.sourceMaxStage > 0 && rec.sourceStage >= rec.sourceMaxStage;
    return rec;
  };
  const livePackPets = () => {
    if (!pd) throw new Error('PetDataService unavailable');
    const list = pd.getMyPets(0, true);
    if (!Array.isArray(list)) throw new Error('pack 返回不是数组');
    list.forEach((p, idx) => {
      const id = n(safe(() => p.id || p._nPetId));
      const raceId = n(safe(() => p.raceId || p._nRaceId));
      const level = n(safe(() => p.level || p._nLevel));
      if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(raceId) || raceId <= 0 || !Number.isFinite(level) || level < 0) {
        throw new Error('pack[' + idx + '] 精灵记录非法：id=' + id + ' raceId=' + raceId + ' level=' + level);
      }
    });
    return list;
  };
  const readPet = (pid) => {
    const pack = livePackPets();
    for (const p of pack) {
      if (n(safe(() => p.id || p._nPetId)) === Number(pid)) return petSnap(p);
    }
    return null;
  };
  const listAllPetsLive = async () => {
    const rows = [];
    for (const p of livePackPets()) {
      rows.push({
        id: n(safe(() => p.id || p._nPetId)),
        raceId: n(safe(() => p.raceId || p._nRaceId)),
        bag: 'pack',
      });
    }
    if (!ws || typeof ws.viewAllPetInWarehouse !== 'function') throw new Error('PetWarehouseService unavailable');
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) throw new Error(wh.__error);
    if (!Array.isArray(wh.list)) throw new Error('warehouse 返回不是数组');
    wh.list.forEach((p, idx) => {
      const id = n(safe(() => p.id || p._nPetId));
      const raceId = n(safe(() => p.raceId || p._nRaceId));
      if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(raceId) || raceId <= 0) {
        throw new Error('warehouse[' + idx + '] 精灵记录非法：id=' + id + ' raceId=' + raceId);
      }
      rows.push({id: id, raceId: raceId, bag: 'vip'});
    });
    return rows;
  };
  const readShop = async () => {
    const raw = await xt(cfg.readCmd, {});
    if (!respOk(raw)) return {ok: false, error: (raw && (raw.__error || (raw.__timeout ? 'timeout' : 'bad response'))) || 'empty', raw: raw};
    return {ok: true, raw: raw};
  };
  const eligibleChains = (pet) => {
    const out = [];
    const chains = (pet && Array.isArray(pet.astrolabeChains)) ? pet.astrolabeChains : [];
    for (const ch of chains) {
      if (!ch || !Array.isArray(ch.slots)) continue;
      if (ch.slots.some((x) => x && x.isExclusive)) continue;
      const junior = ch.slots.find((x) => x && x.isJunior);
      const senior = ch.slots.find((x) => x && x.isSenior);
      if (!junior || !senior || junior.isTBD || senior.isTBD) continue;
      if (!junior.isLighted && !senior.isLighted) out.push(Number(ch.index) || 0);
    }
    return out;
  };
  const comboBlocked = (pet) => {
    if (!pet) return '目标精灵不在背包';
    const c = cfg.comboType;
    if (c === '11-91-31-62-41' && pet.reachCombo === true) {
      return '目标精灵已达到神运极品组合';
    }
    if (c === '92' && pet.sourceMaxStage > 0 && pet.sourceStage >= pet.sourceMaxStage) {
      return '目标精灵源兽神觉已满阶';
    }
    if (c === '34' && Array.isArray(pet.stargodSlots) && pet.stargodSlots.length && !pet.stargodSlots.some((s) => s && Number(s.state) === 1 && !s.changeable)) {
      return '目标精灵没有可用于装备红星的星神槽';
    }
    if (c === '84') {
      const chains = eligibleChains(pet);
      if (!chains.length) return '目标精灵没有可激活的普通星迹线';
      if (!(Number(cfg.chainIndex) >= 0)) return '星迹兑换缺少可激活的星迹链索引 i';
      if (Number(cfg.chainIndex) !== Number(chains[0])) {
        return '可激活星迹链已变化：计划 i=' + cfg.chainIndex + '，当前首条=' + chains[0];
      }
    }
    return null;
  };

  // 1) 请求前重新读取：永恒战场商店限购/解锁、永恒战勋、强化目标精灵状态
  const s0 = await readShop();
  if (!s0.ok) {
    out.errors.push('pre-read shop failed: ' + s0.error);
    return out;
  }
  const raw0 = s0.raw;
  const st0 = stateOf(raw0);
  const coins0 = coinOf();
  out.before = {used: st0.used, pr: st0.pr, ulw: st0.ulw, currency: coins0, shopRaw: raw0};
  if (!cfg.unlockRequired) {
    // 该商品没有永恒战场等级/登录天数门槛
  } else if (cfg.unlockField === null || cfg.unlockField === undefined || cfg.unlockField === '' ||
             cfg.unlockThreshold === null || cfg.unlockThreshold === undefined) {
    out.errors.push('解锁条件未支持');
  } else if (Number(st0[cfg.unlockField] || 0) < Number(cfg.unlockThreshold)) {
    out.errors.push('商品未解锁：当前 ' + cfg.unlockField + '=' + Number(st0[cfg.unlockField] || 0) + ' 低于 ' + cfg.unlockThreshold);
  }
  if (st0.used + cfg.qty > cfg.limit) {
    out.errors.push('超过限购：已兑换 ' + st0.used + ' + ' + cfg.qty + ' > ' + cfg.limit);
  }
  const needCoins = Number(cfg.cost) * Number(cfg.qty);
  if (coins0 === null) {
    out.errors.push('永恒战勋余额读取失败');
  } else if (coins0 < needCoins) {
    out.errors.push('永恒战勋不足：余额 ' + coins0 + ' < 需要 ' + needCoins);
  }
  let petBefore = null;
  if (cfg.kind === 'CommonEnhancePrize') {
    petBefore = readPet(cfg.petId);
    if (!petBefore) {
      out.errors.push('背包中未找到目标精灵实例 id=' + cfg.petId);
    } else {
      if (cfg.petRace && petBefore.raceId !== Number(cfg.petRace)) {
        out.errors.push('目标精灵 raceId 不一致：' + petBefore.raceId + ' != ' + cfg.petRace);
      }
      const block = comboBlocked(petBefore);
      if (block) out.errors.push(block);
    }
  }
  if (cfg.kind === 'Choice') {
    const pv = (st0.raw.pv && st0.raw.pv.pl) || [];
    const entry = pv[Number(cfg.optionIndex)];
    if (entry && (entry.pg || entry.po)) {
      out.errors.push('任选精灵已获得/已开启，禁止重复兑换');
    }
  }
  if (cfg.kind === 'Choice' && (cfg.optionKind === 'PetOpen' || cfg.optionKind === 'PetGain')) {
    const targetRace = Number(cfg.choicePetRace || 0);
    if (!(targetRace > 0)) {
      out.errors.push('任选精灵缺少目标 raceId');
    } else {
      let all0 = null;
      try { all0 = await listAllPetsLive(); }
      catch (e) { out.errors.push('写前读取背包/仓库失败：' + ((e && e.message) || String(e))); }
      if (all0) {
        if (all0.some((p) => p.raceId === targetRace)) {
          out.errors.push('写前目标精灵已拥有 raceId=' + targetRace + '，禁止兑换');
        } else if (cfg.optionKind === 'PetOpen') {
          if (cfg.choiceDirectNew) {
            const req = (cfg.choicePrereqRaces || []).map(Number).filter((x) => x > 0);
            const stale = req.find((rid) => all0.some((p) => p.raceId === rid));
            if (stale) out.errors.push('写前已拥有进化前置 raceId=' + stale + '，直接新获得计划已过期，禁止兑换');
          } else {
            const predId = Number(cfg.choicePredId || 0);
            const predRace = Number(cfg.choicePredRace || 0);
            const pred = predId > 0 ? all0.find((p) => p.id === predId) : null;
            if (!(predId > 0) || !(predRace > 0)) {
              out.errors.push('任选进化计划缺少前置实例信息，禁止兑换');
            } else if (!pred) {
              out.errors.push('写前未找到任选进化前置实例 id=' + predId + '，禁止兑换');
            } else if (pred.raceId !== predRace) {
              out.errors.push('写前任选进化前置 raceId 不一致：' + pred.raceId + ' != ' + predRace + '，禁止兑换');
            } else if (!cfg.choiceNeedsMoveToBag && pred.bag !== 'pack') {
              out.errors.push('写前任选进化前置不在背包且计划未包含取回步骤，禁止兑换');
            }
          }
        }
      }
    }
  }
  if (out.errors.length) return out;

  // 2) 组装并发送写请求：ci 每次实时生成
  const ci = safe(() => A.ActUtil.getNewChangeSetId());
  if (!ci) {
    out.errors.push('getNewChangeSetId 返回空');
    return out;
  }
  const payload = {bi: Number(cfg.itemIndex), ci: ci, esi: Number(cfg.shopId), n: Number(cfg.qty)};
  if (cfg.kind === 'Choice') {
    payload.ch = Number(cfg.optionIndex);
  } else if (cfg.kind === 'CommonEnhancePrize') {
    payload.ch = 0;
    payload.pi = Number(cfg.petId);
    if (cfg.comboType === '84') {
      payload.i = Number(cfg.chainIndex);
    }
    if (cfg.comboType === '44') {
      // 客户端 PetBadgeActivate.onClickActivate 发送 {pi, x: 槽位下标, y: 1}
      const cand = (petBefore.yuanhunSlotList || []).filter((s) => s && Number(s.exclusiveId) > 0 && !s.isActivateExclusive);
      if (!cand.length) {
        out.errors.push('未找到可觉醒的专属元魂槽');
        return out;
      }
      out.badgeSlot = cand[0];
      payload.x = Number(cand[0].index);
      payload.y = 1;
    }
  }
  out.payload = payload;
  const resp = await xt(cfg.buyCmd, payload);
  out.sent = true;
  out.resp = resp;
  out.writeAttempted = Number(out.writeAttempted || 0) + 1;
  const writeStatus = classifyWriteResp(resp);
  if (writeStatus.ok) {
    out.writeOk = Number(out.writeOk || 0) + 1;
  } else if (writeStatus.ambiguous) {
    out.ambiguousWrite = Number(out.ambiguousWrite || 0) + 1;
    out.ambiguous = true;
    out.respError = writeStatus.error;
  } else {
    out.errors.push('写请求失败：' + writeStatus.error);
  }
  await sleep(Math.max(0, Number(cfg.throttleMs) || 0));

  // 3) 写后回读校验
  const s1 = await readShop();
  if (!s1.ok) {
    out.errors.push('post-read shop failed: ' + s1.error);
    return out;
  }
  const raw1 = s1.raw;
  const st1 = stateOf(raw1);
  const coins1 = coinOf();
  const verify = {
    usedDelta: st1.used - st0.used,
    currencyDelta: coins0 === null || coins1 === null ? null : coins0 - coins1,
    expectedUsedDelta: cfg.qty,
    expectedCurrencyDelta: needCoins,
  };
  if (st1.used < st0.used + cfg.qty) {
    out.errors.push('回读限购计数未增加：' + st0.used + ' → ' + st1.used + '（期望 +' + cfg.qty + '）');
  }
  if (coins0 === null || coins1 === null || coins0 - coins1 < needCoins) {
    out.errors.push('回读永恒战勋未扣除：' + coins0 + ' → ' + coins1 + '（期望至少 -' + needCoins + '）');
  }
  out.after = {used: st1.used, pr: st1.pr, ulw: st1.ulw, currency: coins1, shopRaw: raw1};
  if (cfg.kind === 'CommonEnhancePrize') {
    const petAfter = readPet(cfg.petId);
    out.verify.petBefore = petBefore;
    out.verify.petAfter = petAfter;
    if (!petAfter) {
      out.errors.push('写后回读未找到目标精灵实例 id=' + cfg.petId);
    } else {
      const combo = cfg.comboType;
      if (combo === '92') {
        if (!(petAfter.sourceStage > petBefore.sourceStage)) {
          out.errors.push('回读未检测到源兽神觉阶数增加（' + petBefore.sourceStage + ' → ' + petAfter.sourceStage + '）');
        }
      } else if (combo === '11-91-31-62-41') {
        if (petAfter.reachCombo !== true) {
          out.errors.push('回读神运极品 checkPetIsReachCombo 未变为 true');
        }
      } else if (combo === '84') {
        const ci = Number(cfg.chainIndex);
        const beforeChain = (petBefore.astrolabeChains || []).find((ch) => ch && Number(ch.index) === ci) || null;
        const afterChain = (petAfter.astrolabeChains || []).find((ch) => ch && Number(ch.index) === ci) || null;
        out.verify.starChainBefore = beforeChain;
        out.verify.starChainAfter = afterChain;
        if (!beforeChain || !afterChain) {
          out.errors.push('回读未找到目标星迹链 index=' + ci);
        } else {
          const litBefore = (beforeChain.slots || []).filter((s) => s && s.isLighted).length;
          const litAfter = (afterChain.slots || []).filter((s) => s && s.isLighted).length;
          out.verify.starChainLitBefore = litBefore;
          out.verify.starChainLitAfter = litAfter;
          if (litAfter <= litBefore || (afterChain.slots || []).some((s) => s && !s.isLighted)) {
            out.errors.push('回读目标星迹链未全部点亮（点亮 ' + litBefore + ' → ' + litAfter + '）');
          }
        }
      } else {
        out.warnings.push('未配置该强化类型专属回读字段，已通过限购计数+永恒战勋扣除校验');
      }
    }
  } else if (cfg.kind === 'Choice') {
    const pv = (st1.raw.pv && st1.raw.pv.pl) || [];
    const entry = pv[Number(cfg.optionIndex)];
    out.verify.choiceState = entry || null;
    if (cfg.optionKind === 'Material') {
      const beforeInv = invOf(cfg.optionType, cfg.optionId);
      const afterInv = invOf(cfg.optionType, cfg.optionId);
      out.verify.inventoryBefore = beforeInv;
      out.verify.inventoryAfter = afterInv;
      if (beforeInv !== null && afterInv !== null) {
        const delta = Number(afterInv) - Number(beforeInv);
        verify.inventoryDelta = delta;
        if (delta < Number(cfg.optionNum || 1)) {
          out.warnings.push('材料库存增量小于期望（' + delta + ' < ' + (cfg.optionNum || 1) + '），以商店状态与余额为准');
        }
      }
    } else if (!entry || !(entry.pg || entry.po)) {
      out.warnings.push('任选精灵拥有状态未在 pv 中变化，请人工确认到账');
    }
  } else if (cfg.kind === 'BatchMaterial' && cfg.grant) {
    const g = cfg.grant;
    const beforeInv = invOf(g.type, g.id);
    const afterInv = invOf(g.type, g.id);
    out.verify.inventoryBefore = beforeInv;
    out.verify.inventoryAfter = afterInv;
    if (beforeInv !== null && afterInv !== null) {
      const delta = Number(afterInv) - Number(beforeInv);
      verify.inventoryDelta = delta;
      const expectDelta = Number(g.num) * Number(cfg.qty);
      if (delta < expectDelta) {
        out.warnings.push('材料库存增量小于期望（' + delta + ' < ' + expectDelta + '），以商店状态与余额为准');
      }
    }
  }
  out.verify.summary = verify;
  if (out.ambiguous && out.errors.length > 0) {
    out.errors.push('写请求回包不确定且回读未确认：' + (out.respError || 'unknown'));
  }
  out.ok = out.errors.length === 0;
  if (out.ambiguous && out.ok) {
    out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;
    out.verifiedByReadback = true;
    out.warnings.push('写请求回包不确定（' + (out.respError || 'unknown') + '），但商店扣费与限购计数回读一致，已按回读确认成功');
  }
  return out;
})()
"""


refresh_is_stale = WRITE_UTILS.refresh_is_stale
attach_refresh_status = WRITE_UTILS.attach_refresh_status
result_exit_code = WRITE_UTILS.result_exit_code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="永恒战场商店接口包装（默认只读预览；--apply 才写入）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--pick", action="append", default=[],
                    help="兑换项，可重复：商品index:pet=raceId / :petId=id / :opt=选项 / :qty=数量")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="写前刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help=f"永恒战场商店静态配置路径（默认 {DEFAULT_CONFIG}）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    claim_check = load_module("aoqi_claim_check_for_eternalbattlefield_shop", "aoqi-claim-check.py")
    try:
        out_path = claim_check.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
    items = load_shop_config(args.config)
    picks = parse_picks(args.pick)
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)

    inv_keys = pick_inventory_keys(picks, items)
    api = load_module("aoqi_api_for_eternalbattlefield_shop", "aoqi-api.py")
    refresh_mod = load_module("aoqi_preclaim_refresh_for_eternalbattlefield_shop", "aoqi-preclaim-refresh.py")
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    started = time.time()
    now = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {
        "schema": "aoqi-eternalbattlefield-shop/1",
        "collectedAt": now(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "picks": [p["raw"] for p in picks],
    }
    final_status = False
    outcomes: list[dict[str, Any]] = []
    plan: dict[str, Any] = {"canApply": False, "errors": [], "rows": []}
    owned_refresh = None

    with client:
        read_js = build_read_js(args.config, inv_keys, args.wait_ms)
        snapshot = client.eval(read_js)
        if not isinstance(snapshot, dict):
            snapshot = {"ok": False, "errors": [f"读取回包不是对象：{type(snapshot).__name__}"]}
        try:
            parsed_snapshot = _parse_snapshot(snapshot)
            snapshot_parse_error = None
        except ValueError as exc:
            parsed_snapshot = None
            snapshot_parse_error = str(exc)
        snapshot_errors = list(snapshot.get("errors") or []) if isinstance(snapshot.get("errors"), list) else []
        if snapshot_parse_error:
            snapshot_errors.append(f"快照记录非法：{snapshot_parse_error}")
        snapshot_ok = bool(snapshot.get("ok")) and not snapshot_errors
        try:
            overview = shop_overview(items, snapshot) if parsed_snapshot is not None else []
        except ValueError as exc:
            snapshot_ok = False
            snapshot_errors.append(f"商店状态非法：{exc}")
            overview = []
        snapshot_currency = parsed_snapshot["coins"] if parsed_snapshot else snapshot.get("currency")
        result["snapshot"] = {
            "ok": snapshot_ok, "errors": snapshot_errors,
            "readAt": snapshot.get("readAt"),
            "packCount": len(parsed_snapshot["pack"]) if parsed_snapshot else None,
            "warehouseCount": len(parsed_snapshot["warehouse"]) if parsed_snapshot else None,
            "currency": snapshot_currency,
            "pr": parsed_snapshot["pr"] if parsed_snapshot else None,
            "ulw": parsed_snapshot["ulw"] if parsed_snapshot else None,
            "inventory": parsed_snapshot["inventory"] if parsed_snapshot else {},
            "shop": overview,
            "available": shop_available(overview, snapshot_currency) if snapshot_ok else [],
            "shopRaw": parsed_snapshot["raw"] if parsed_snapshot else None,
        }
        plan = build_plan(items, picks, snapshot, inv_keys)
        result["plan"] = plan
        if not snapshot_ok:
            plan["canApply"] = False
            plan["errors"].append("快照读取失败：" + "；".join(snapshot_errors or ["未知错误"]))
        elif not picks:
            plan["canApply"] = False

        if args.apply and plan.get("canApply"):
            try:
                owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                    {
                        "pack": parsed_snapshot["pack"],
                        "warehouse": parsed_snapshot["warehouse"],
                        "errors": [],
                    },
                    out_path=args.owned_out,
                    source="aoqi-eternalbattlefield-shop prewrite",
                )
                refresh_mod.require_refresh_ok(owned_refresh, "永恒战场商店兑换")
            except refresh_mod.RefreshError as e:
                owned_refresh = {"ok": False, "error": str(e)}
                plan["canApply"] = False
                result["applyError"] = f"写前拥有精灵刷新失败，未发送任何写请求：{e}"
        elif args.apply and not plan.get("canApply"):
            result["applyError"] = "计划不可执行（存在错误或阻断项，或未提供兑换项），未发送任何写请求"
        result["ownedRefresh"] = owned_refresh

        if args.apply and plan.get("canApply"):
            for row in plan["rows"]:
                surface = f"永恒战场商店兑换：{row['guardChoice']}"
                guard_step(args.task, surface)
                row_out: dict[str, Any] = {
                    "seq": row.get("seq"), "index": row["index"], "name": row.get("name"),
                    "guardChoice": row["guardChoice"], "guardSurface": surface,
                    "action": row.get("action"), "buy": None, "verified": False, "errors": [],
                }
                try:
                    buy = client.eval(build_buy_js(row, items, args.wait_ms, args.throttle_ms))
                except Exception as e:  # noqa: BLE001
                    buy = {"ok": False, "sent": False, "errors": [f"eval exception: {e}"]}
                row_out["buy"] = buy
                row_out["writeAttempted"] = int((buy or {}).get("writeAttempted") or 0)
                row_out["writeOk"] = int((buy or {}).get("writeOk") or 0)
                row_out["ambiguousWrite"] = int((buy or {}).get("ambiguousWrite") or 0)
                row_out["ambiguousConfirmedWrite"] = int((buy or {}).get("ambiguousConfirmedWrite") or 0)
                row_out["verifiedByReadback"] = bool((buy or {}).get("verifiedByReadback"))
                row_out["ambiguous"] = bool((buy or {}).get("ambiguous"))
                row_out["errors"].extend(x for x in (buy.get("errors") or []))
                row_out["verified"] = bool(buy.get("ok"))
                if row_out["verified"] and (row.get("petChoice") or {}).get("kind") == "PetOpen":
                    pet_out = shop_apply_pet_choice(row, client, args.wait_ms, args.throttle_ms)
                    row_out["petChoiceResult"] = pet_out
                    if pet_out.get("move") is not None:
                        row_out["move"] = pet_out.get("move")
                    if pet_out.get("evolution") is not None:
                        row_out["evolution"] = pet_out.get("evolution")
                    row_out["writeAttempted"] += int(pet_out.get("writeAttempted") or 0)
                    row_out["writeOk"] += int(pet_out.get("writeOk") or 0)
                    row_out["ambiguousWrite"] += int(pet_out.get("ambiguousWrite") or 0)
                    row_out["ambiguousConfirmedWrite"] += int(pet_out.get("ambiguousConfirmedWrite") or 0)
                    row_out["ambiguous"] = bool(row_out["ambiguous"]) or bool(pet_out.get("ambiguous"))
                    row_out["errors"].extend(pet_out.get("errors") or [])
                    row_out["verified"] = bool(row_out["verified"] and pet_out.get("ok"))
                    row_out["verifiedByReadback"] = bool(
                        row_out.get("verifiedByReadback")
                        or (pet_out.get("evolution") or {}).get("verifiedByReadback"))
                outcomes.append(row_out)
                if not row_out["verified"]:
                    break
        result["outcomes"] = outcomes

        after_snapshot = client.eval(read_js)
        if not isinstance(after_snapshot, dict):
            after_snapshot = {"ok": False, "errors": [f"回读回包不是对象：{type(after_snapshot).__name__}"]}
        try:
            parsed_after = _parse_snapshot(after_snapshot)
            after_parse_error = None
        except ValueError as exc:
            parsed_after = None
            after_parse_error = str(exc)
        after_errors = list(after_snapshot.get("errors") or []) if isinstance(after_snapshot.get("errors"), list) else []
        if after_parse_error:
            after_errors.append(f"快照记录非法：{after_parse_error}")
        after_ok = bool(after_snapshot.get("ok")) and not after_errors
        try:
            after_overview = shop_overview(items, after_snapshot) if parsed_after is not None else []
        except ValueError as exc:
            after_ok = False
            after_errors.append(f"商店状态非法：{exc}")
            after_overview = []
        after_currency = parsed_after["coins"] if parsed_after else after_snapshot.get("currency")
        result["after"] = {
            "ok": after_ok, "errors": after_errors,
            "readAt": after_snapshot.get("readAt"),
            "currency": after_currency,
            "pr": parsed_after["pr"] if parsed_after else None,
            "ulw": parsed_after["ulw"] if parsed_after else None,
            "inventory": parsed_after["inventory"] if parsed_after else {},
            "shop": after_overview,
            "available": shop_available(after_overview, after_currency) if after_ok else [],
            "shopRaw": parsed_after["raw"] if parsed_after else None,
            "packCount": len(parsed_after["pack"]) if parsed_after else None,
            "warehouseCount": len(parsed_after["warehouse"]) if parsed_after else None,
        }
        after_pets = (parsed_after["pack"] + parsed_after["warehouse"]) if parsed_after else []
        for row_out, row in zip(outcomes, plan.get("rows") or []):
            pc = row.get("petChoice") or {}
            if not pc or not row_out.get("verified"):
                continue
            if not after_ok:
                row_out["verified"] = False
                row_out["errors"].append("兑换后回读快照异常：" + "；".join(after_errors or ["未知错误"]))
            elif not any(p.get("raceId") == pc.get("raceId") for p in after_pets):
                row_out["verified"] = False
                row_out["errors"].append(f"兑换后回读未找到目标精灵 raceId={pc.get('raceId')}")
        if args.apply:
            try:
                if parsed_after is None:
                    raise refresh_mod.RefreshError("写后回读快照记录非法：" + (after_parse_error or "未知错误"))
                result["ownedRefreshAfter"] = refresh_mod.refresh_owned_from_snapshot(
                    {
                        "pack": parsed_after["pack"],
                        "warehouse": parsed_after["warehouse"],
                        "errors": [],
                    },
                    out_path=args.owned_out,
                    source="aoqi-eternalbattlefield-shop readback",
                )
            except refresh_mod.RefreshError as e:
                result["ownedRefreshAfter"] = {"ok": False, "error": str(e)}

    if args.apply:
        final_status = bool(
            plan.get("canApply") and not result.get("applyError")
            and len(outcomes) == len(plan["rows"]) and all(o.get("verified") for o in outcomes)
        )
        if final_status and not (result.get("after") or {}).get("ok"):
            final_status = False
    else:
        final_status = snapshot_ok and (bool(plan.get("canApply")) if picks else True)
    write_attempted = sum(int(o.get("writeAttempted") or 0) for o in outcomes)
    write_ok = sum(int(o.get("writeOk") or 0) for o in outcomes)
    write_ambiguous = sum(int(o.get("ambiguousWrite") or 0) for o in outcomes)
    write_confirmed = sum(int(o.get("ambiguousConfirmedWrite") or 0) for o in outcomes)
    write_counts = WRITE_UTILS.summarize_write_counts(
        write_attempted, write_ok, write_ambiguous, write_confirmed)
    result["writeAttempted"] = write_counts["writeAttempted"]
    result["writeOk"] = write_counts["writeOk"]
    result["ambiguousWrite"] = write_counts["ambiguousWrite"]
    result["ambiguousConfirmedWrite"] = write_counts["ambiguousConfirmedWrite"]
    result["ambiguousPendingWrite"] = write_counts["ambiguousPendingWrite"]
    result["verifiedByReadback"] = bool(write_ambiguous > 0 and write_confirmed == write_ambiguous)
    result["writeUncertain"] = write_ambiguous > 0
    result["ok"] = final_status
    refresh_fields = attach_refresh_status(result, bool(args.apply), bool(args.strict_refresh))
    for msg in WRITE_UTILS.write_uncertainty_warnings(write_counts):
        if msg not in result["warnings"]:
            result["warnings"].append(msg)
    if write_ambiguous > 0:
        refresh_fields["warnings"] = result["warnings"]
    result["elapsedSec"] = round(time.time() - started, 1)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    summary = {
        "ok": final_status, "applied": bool(args.apply), "out": out_path,
        "currencyBefore": plan.get("currencyBefore"),
        "currencyAfter": plan.get("currencyAfter"),
        "totalCost": plan.get("totalCost"),
        "ebf": plan.get("ebf"),
        "available": list((result.get("snapshot") or {}).get("available") or []),
        **({"availableAfter": list((result.get("after") or {}).get("available") or [])} if args.apply else {}),
        "rows": [
            {"seq": r.get("seq"), "index": r["index"], "name": r.get("name"),
             "guardChoice": r.get("guardChoice"), "cost": r.get("costTotal"),
             "blockedReason": r.get("blockedReason")}
            for r in plan.get("rows", [])
        ],
        "writeAttempted": write_attempted,
        "writeOk": write_ok,
        "ambiguousWrite": write_ambiguous,
        "ambiguousConfirmedWrite": write_counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": write_counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(result.get("verifiedByReadback")),
        "outcomes": [
            {"seq": o["seq"], "index": o["index"], "name": o["name"], "verified": o["verified"],
             "sent": (o.get("buy") or {}).get("sent"), "errors": o["errors"],
             "warnings": (o.get("buy") or {}).get("warnings"),
             "writeAttempted": int(o.get("writeAttempted") or 0),
             "writeOk": int(o.get("writeOk") or 0),
             "ambiguousWrite": int(o.get("ambiguousWrite") or 0),
             "ambiguousConfirmedWrite": int(o.get("ambiguousConfirmedWrite") or 0),
             "verifiedByReadback": bool(o.get("verifiedByReadback")),
             "ambiguous": bool(o.get("ambiguous")),
             "petChoiceResult": o.get("petChoiceResult")}
            for o in outcomes
        ],
        "errors": list(plan.get("errors") or []) + ([result.get("applyError")] if result.get("applyError") else []),
        "ownedRefresh": owned_refresh,
    }
    summary.update(refresh_fields)
    print(json.dumps(summary, ensure_ascii=False))
    return result_exit_code(final_status, bool(refresh_fields["cacheStale"]), bool(args.strict_refresh))


if __name__ == "__main__":
    sys.exit(main())