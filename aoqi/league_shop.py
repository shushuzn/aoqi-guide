"""联盟商店配置、快照、计划、协议 JS 与写后刷新状态核心。

从 `scripts/aoqi-league-shop.py` 迁入；脚本保留原始说明、写操作门禁、
`--apply --user-said` 写入编排、CLI `main`、可注入 API 入口与静态兼容导出。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(REPO, "scripts")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-league-shop.json")
DEFAULT_CONFIG = os.path.join(HERE, "data", "league-shop.json")

from aoqi import exchange_policy as EXCHANGE_POLICY  # noqa: E402
from aoqi import shop_support  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.league_shop_templates import (  # noqa: E402,F401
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

DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-league-shop.json")

DEFAULT_CONFIG = os.path.join(HERE, "data", "league-shop.json")

SHOP_ID = 6

ACT_ID = 1792

SHOP_READ_CMD = "1008_20260313_es_0"

SHOP_BUY_CMD = "1008_20260313_es_1"

CURRENCY_TYPE = 134

CURRENCY_ID = 1

CURRENCY_NAME = "个人贡献币"

LIMIT_FIELDS = {
    0: ("dl", "日限"),
    1: ("wl", "周限"),
    2: ("ml", "月限"),
    3: ("pl", "期限"),
    4: ("tl", "总限"),
    5: ("sl", "赛季限"),
}

COMBO_LABELS = {
    "44": "觉醒专属元魂",
    "92": "源兽神觉升阶",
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

def parse_unlock(value: str) -> tuple[int | None, str]:
    raw = str(value or "").strip()
    if not raw:
        return 0, ""
    m = re.fullmatch(r"UnionBuildingLv(?:\$(\d+))?", raw)
    if m:
        threshold = int(m.group(1) or 0)
        return threshold, (f"联盟建筑等级≥{threshold}" if threshold > 0 else "已加入联盟")
    return None, raw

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
    if text.startswith("BatchMaterial,"):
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
        data = WRITE_UTILS.load_json_object(path, label="联盟商店配置")
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    cur = data.get("currency")
    if not isinstance(cur, dict):
        raise ConfigError(f"联盟商店货币配置必须是对象：{cur!r}")
    try:
        cur_type, cur_id = int(cur.get("type") or 0), int(cur.get("id") or 0)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"联盟商店货币配置非法：{cur!r}") from exc
    if cur_type != CURRENCY_TYPE or cur_id != CURRENCY_ID:
        raise ConfigError(f"联盟商店货币配置与脚本不一致：{cur!r}")
    try:
        shop_id, act_id = int(data.get("shopId") or 0), int(data.get("actId") or 0)
    except (TypeError, ValueError) as exc:
        raise ConfigError("联盟商店 shopId/actId 配置非法") from exc
    if shop_id != SHOP_ID or act_id != ACT_ID:
        raise ConfigError("联盟商店 shopId/actId 配置与脚本不一致")
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise ConfigError("联盟商店配置 items 必须是数组")
    items: dict[int, dict[str, Any]] = {}
    for pos, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise ConfigError(f"联盟商店配置 items[{pos}] 必须是对象")
        try:
            idx = int(raw.get("serverId", raw.get("id")))
            if idx < 0:
                raise ValueError(f"商品 index 不能为负数：{idx}")
            cost = parse_cost(raw["cost"])
            limit = parse_limit(raw["limit"])
            unlock_threshold, unlock_desc = parse_unlock(raw.get("unlock") or "")
            option_labels = raw.get("optionLabels") or {}
            if not isinstance(option_labels, dict):
                raise ValueError("optionLabels 必须是对象")
            parsed = parse_simple_params(raw.get("simpleParams") or "", option_labels)
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"联盟商店配置 items[{pos}] 条目非法：{exc}") from exc
        item = dict(raw)
        item.update({
            "index": idx, "cost": cost, "costNum": cost["num"],
            "limitType": limit["type"], "limitNum": limit["num"],
            "limitKey": limit["field"], "limitLabel": limit["label"],
            "unlockThreshold": unlock_threshold, "unlockDesc": unlock_desc,
            "kind": parsed["kind"],
        })
        for k in ("grant", "comboType", "candidates", "options"):
            if k in parsed:
                item[k] = parsed[k]
        EXCHANGE_POLICY.annotate_item(item)
        items[idx] = item
    if not items:
        raise ConfigError("联盟商店配置为空")
    return items

def parse_pick(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        raise ConfigError("空的 --pick")
    head, sep, rest = raw.partition(":")
    if not sep or not head.strip().isdigit():
        raise ConfigError(f"--pick 格式错误：{text!r}（应为 商品index:pet=raceId / :petId=id / :opt=选项 / :qty=数量）")
    spec: dict[str, Any] = {
        "item": int(head), "qty": 1, "petRace": 0, "petId": 0, "opt": None, "raw": raw,
    }
    rest = rest.strip()
    if not rest:
        return spec
    try:
        if rest.startswith("pet="):
            spec["petRace"] = int(rest[4:])
        elif rest.startswith("petId="):
            spec["petId"] = int(rest[6:])
        elif rest.startswith("opt="):
            spec["opt"] = rest[4:].strip()
        elif rest.startswith("qty="):
            spec["qty"] = int(rest[4:])
        elif rest.isdigit():
            spec["qty"] = int(rest)
        elif re.fullmatch(r"\d+:\d+", rest):
            spec["opt"] = rest
        elif re.fullmatch(r"#\d+", rest):
            spec["opt"] = rest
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
    shop = raw.get("si6")
    if shop is None:
        return None
    if not isinstance(shop, dict):
        raise ValueError(f"商店回包 si6 必须是对象：{type(shop).__name__}")
    return shop if shop else None

def shop_level(raw: dict[str, Any] | None) -> int:
    shop = shop_state(raw) or {}
    return _strict_count(shop.get("ulv"), "联盟商店 ulv")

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
    """严格解析联盟商店读取快照；畸形结构直接抛 ValueError。"""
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
    ulv = shop_level(raw)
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
    in_league = snapshot.get("inLeague")
    if in_league is not None and not isinstance(in_league, bool):
        raise ValueError(f"快照 inLeague 必须是布尔值：{in_league!r}")
    league_name = snapshot.get("leagueName")
    if league_name is None:
        league_name = ""
    if not isinstance(league_name, str):
        raise ValueError("快照 leagueName 必须是字符串")
    return {
        "errors": errors, "raw": raw, "shop": shop, "ulv": ulv,
        "coins": coins, "pack": pack, "warehouse": warehouse,
        "inventory": normalized_inventory, "inLeague": in_league,
        "leagueName": league_name,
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
        "waitMs": max(1000, int(wait_ms)), "shopId": SHOP_ID, "actId": ACT_ID, "shopKey": "si6",
        "readCmd": SHOP_READ_CMD, "currency": {"type": CURRENCY_TYPE, "id": CURRENCY_ID},
        "inventoryKeys": list(inventory_keys or []),
        "combos": list(COMBO_LABELS.keys()),
    }
    _ = config_path
    return READ_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))

def strengthen_precheck(pet: dict[str, Any], combo: str) -> str | None:
    if combo == "44":
        slots = int(pet.get("yuanhunSlots") or 0)
        active = int(pet.get("yuanhunActive") or 0)
        if slots > 0 and active >= slots:
            return "目标精灵专属元魂已全部觉醒，无法继续兑换"
        slot_list = pet.get("yuanhunSlotList") or []
        if slot_list and not any(
            int(s.get("exclusiveId") or 0) > 0 and not s.get("isActivateExclusive")
            for s in slot_list if isinstance(s, dict)
        ):
            return "目标精灵没有可觉醒的专属元魂槽"
    if combo == "92":
        stage = int(pet.get("sourceStage") or 0)
        max_stage = int(pet.get("sourceMaxStage") or 0)
        if max_stage > 0 and stage >= max_stage:
            return "目标精灵源兽神觉已满阶，无法继续兑换"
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
            "league": {"inLeague": None, "name": "", "buildingLevel": 0},
            "shop": {}, "inventoryBefore": {}, "snapshotError": str(exc),
        }
    raw = parsed["raw"]
    shop = parsed["shop"]
    coins = parsed["coins"]
    pack = parsed["pack"]
    warehouse = parsed["warehouse"]
    inventory = parsed["inventory"]
    in_league = parsed["inLeague"]
    ulv = parsed["ulv"]
    plan: dict[str, Any] = {
        "canApply": True, "errors": [], "warnings": [], "rows": [],
        "currencyBefore": coins, "currencyAfter": coins,
        "totalCost": 0,
        "league": {
            "inLeague": in_league, "name": parsed["leagueName"],
            "buildingLevel": ulv,
        },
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
        plan["errors"].append("未检测到联盟商店数据 si6（可能未加入联盟）")
    if in_league is False:
        plan["errors"].append("当前未加入联盟")
    if coins is None:
        plan["errors"].append("个人贡献币余额读取失败")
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
        threshold = item.get("unlockThreshold")
        if item.get("forbiddenReason"):
            blocked = item["forbiddenReason"]
        elif not shop:
            blocked = "未检测到联盟商店数据 si6（可能未加入联盟）"
        elif in_league is False:
            blocked = "当前未加入联盟"
        elif coins is None:
            blocked = "个人贡献币余额读取失败"
        elif threshold is None:
            blocked = f"解锁条件未支持：{item.get('unlockDesc') or item.get('unlock') or '未知'}"
        elif ulv < int(threshold):
            row["unlocked"] = False
            blocked = f"未解锁：{item.get('unlockDesc')}，当前联盟建筑等级 {ulv}"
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
                if qty != 1:
                    blocked = "强化商品每次只能兑换 1 个"
                elif pick.get("opt"):
                    blocked = "强化商品不接受 opt= 参数"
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
                        combo = str(item.get("comboType") or "")
                        row["comboType"] = combo
                        row["comboLabel"] = COMBO_LABELS.get(combo, combo)
                        blocked = strengthen_precheck(pet, combo)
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
        else:
            if row.get("action") != "buy_then_evolve":
                row["action"] = "buy"
            spent += cost_total
            planned_used[idx] = planned_used.get(idx, 0) + qty
            if row["kind"] == "BatchMaterial":
                row["payloadTemplate"] = {"esi": SHOP_ID, "bi": idx, "n": qty}
            elif row["kind"] == "Choice":
                row["payloadTemplate"] = {"esi": SHOP_ID, "bi": idx, "n": 1, "ch": int(row["option"]["index"])}
            elif row["kind"] == "CommonEnhancePrize":
                row["payloadTemplate"] = {
                    "esi": SHOP_ID, "bi": idx, "n": 1, "ch": 0, "pi": int(row["pet"]["id"]),
                }
        plan["rows"].append(row)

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
        "unlockThreshold": item.get("unlockThreshold"),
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
    ulv = shop_level(raw)
    in_league = snapshot.get("inLeague")
    if in_league is not None and not isinstance(in_league, bool):
        raise ValueError(f"快照 inLeague 必须是布尔值：{in_league!r}")
    rows = []
    for idx, it in sorted(items.items()):
        st = item_state(raw, it)
        unlocked = (bool(shop) and in_league is not False
                    and it.get("unlockThreshold") is not None
                    and ulv >= int(it["unlockThreshold"]))
        row = {
            "index": idx, "name": it["name"], "kind": it["kind"], "cost": int(it["costNum"]),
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

refresh_is_stale = WRITE_UTILS.refresh_is_stale

attach_refresh_status = WRITE_UTILS.attach_refresh_status

result_exit_code = WRITE_UTILS.result_exit_code
