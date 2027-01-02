#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""永恒战场兑换商店（统一商店框架 serverId=1）接口包装。

默认只读预览；写操作必须显式 --apply --task --user-said，
写前重读永恒战场商店/永恒战勋/目标精灵状态，写后回读校验。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import (
    api_client,  # noqa: E402
    preclaim,  # noqa: E402
    shop_support,  # noqa: E402
)
from aoqi import claim_check as claim_check_mod  # noqa: E402
from aoqi import exchange_policy as EXCHANGE_POLICY  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.eternalbattlefield_shop_templates import (  # noqa: E402,F401
    BUY_JS_TEMPLATE,
    READ_JS_TEMPLATE,
)

ConfigError = shop_support.ShopConfigError
parse_cost = shop_support.parse_cost
resolve_option = shop_support.resolve_option
_strict_count = shop_support.strict_count
shop_pet_choice_meta = shop_support.shop_pet_choice_meta
shop_apply_pet_choice = shop_support.shop_apply_pet_choice
guard_check = shop_support.guard_check
guard_step = shop_support.guard_step

DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-eternalbattlefield-shop.json")
DEFAULT_CONFIG = os.path.join(HERE, "data", "eternalbattlefield-shop.json")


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

    claim_check = claim_check_mod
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
    api = api_client
    refresh_mod = preclaim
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
