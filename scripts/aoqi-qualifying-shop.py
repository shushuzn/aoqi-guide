#!/usr/bin/env python3
"""排位赛兑换商店（统一商店框架 serverId=3）接口包装。

默认只读预览：读取 1008_20260313_es_2 {i:3} 的商店状态与 4:3247/3248 货币，
按 --picks-file 逐项核对任选/养成目标并输出计划；--apply 才发送 es_1 写请求。

支持商品（index=serverId）：选择 PetOpen 的 Choice（任选英雄），以及
CommonEnhancePrize 的 combo 11/91/31/41/92/34/84（满级、源兽满星、满金星+
万变金星、元魂满级、源兽升1阶、装备1颗红星、满1条星迹）；满1条星迹可按
qty 连续选择多条未点亮普通星迹链。任选选项的 pg/po 只是账号已拥有标记，
只阻断所选选项已占用，不再因其它已拥有选项误阻断。

picks JSON 示例::

    {"picks": [
      {"index": 2, "opt": 7517},
      {"index": 1, "opt": 7434},
      {"index": 10, "pet": 7517}
    ]}

Choice 每项用 opt 指定目标 raceId；CommonEnhancePrize 用 pet（raceId）或 petId
指定背包内目标，可选 qty（默认 1，仅 index=8 满1条星迹可 >1）。
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import importlib.util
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

from aoqi.paths import default_data_dir  # noqa: E402

DEFAULT_SHOP_CONFIG = os.path.join(HERE, "data", "qualifying-shop.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_OUT = str(default_data_dir(REPO) / "qualifying-shop-apply.json")
DEFAULT_OWNED_OUT = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
SHOP_ID = 3
ACT_ID = 1792
CURRENCY_TYPE = 4
CURRENCY_IDS = (3247, 3248)
EXCHANGE_CMD = "1008_20260313_es_1"
EXCHANGE_READ_CMD = "1008_20260313_es_2"
SUPPORTED_COMBOS = ("11", "91", "31", "41", "92", "34", "84")
CONFIG_SCHEMA = "aoqi-qualifying-shop/1"
RESULT_SCHEMA = "aoqi-qualifying-shop-apply/1"


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


REBACK = load_module("aoqi_reback_exchange_apply_for_qualifying", "aoqi-reback-exchange-apply.py")
WRITE_UTILS = load_module("aoqi_write_utils_for_qualifying", "aoqi-write-utils.py")
EXCHANGE_POLICY = load_module("aoqi_exchange_policy_for_qualifying", "aoqi-exchange-policy.py")

# 复用回归兑换包装的读取/执行模板，只把商店 id 指向统一商店的排位商店。
REBACK.EXCHANGE_SHOP_ID = SHOP_ID


def _patch_exchange_template(src: str) -> str:
    """让交换模板适配统一商店：货币从库存接口读取，限购计数读整数 pl。"""
    old = "  function parseCurrencies(raw) {"
    with_cur = """  function withCurrencies(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return raw;
    try {
      let text = '';
      (cfg.currencyIds || []).forEach((id) => {
        const v = A.ActUtil.getMyMaterilaById(4, Number(id));
        if (v === null || v === undefined) throw new Error('currency missing ' + id);
        const x = Number(v);
        if (!Number.isFinite(x) || x < 0 || Math.floor(x) !== x) throw new Error('currency invalid ' + id + '=' + String(v));
        text += (text ? '#' : '') + id + ':' + x;
      });
      return Object.assign({}, raw, {cn: text});
    } catch (e) {
      return Object.assign({}, raw, {__currencyError: (e && e.message) || String(e)});
    }
  }
"""
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 parseCurrencies 入口已变化，无法安全适配排位商店")
    src = src.replace(old, with_cur + old, 1)
    old = "const raw0 = await xt(cfg.exchangeReadCmd, {i: cfg.shopId});"
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 raw0 读取已变化")
    src = src.replace(old, "const raw0 = withCurrencies(await xt(cfg.exchangeReadCmd, {i: cfg.shopId}));", 1)
    old = "  const cur0 = parseCurrencies(raw0);"
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 cur0 解析已变化")
    src = src.replace(
        old,
        "  if (raw0.__currencyError) { out.errors.push('兑换前读取货币失败：' + raw0.__currencyError); return out; }\n" + old,
        1,
    )
    old = "const raw1 = await xt(cfg.exchangeReadCmd, {i: cfg.shopId});"
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 raw1 读取已变化")
    src = src.replace(old, "const raw1 = withCurrencies(await xt(cfg.exchangeReadCmd, {i: cfg.shopId}));", 1)
    old = "  const cur1 = parseCurrencies(raw1);"
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 cur1 解析已变化")
    src = src.replace(
        old,
        "  if (raw1.__currencyError) { out.errors.push('兑换后读取货币失败：' + raw1.__currencyError); return out; }\n" + old,
        1,
    )
    old = "    return {claimed: pg || po, pg: pg, po: po, pl: pl, tl: strictNonneg(st.tl, key + '.tl')};"
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 itemState 限购计数已变化")
    src = src.replace(
        old,
        "    const tlSource = (st.tl === undefined || st.tl === null) ? st.pl : st.tl;\n"
        "    return {claimed: pg || po, pg: pg, po: po, pl: pl, tl: strictNonneg(tlSource, key + '.tl')};",
        1,
    )
    old = "      if (st0.pl.some((x) => x && x.claimed)) { out.errors.push('任选商品已有选项被领取，未发送写请求'); return out; }"
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 Choice 预检已变化")
    src = src.replace(
        old,
        "      if (st0.pl[oi] && st0.pl[oi].claimed) { out.errors.push('所选任选选项已兑换/已拥有，未发送写请求'); return out; }",
        1,
    )
    old = """      if (st1.pl && st1.pl.filter((x) => x && x.claimed).length > 1) {
        out.errors.push('回读任选选项状态异常：多个选项已占用');
      }"""
    if src.count(old) != 1:
        raise RuntimeError("回归兑换模板 Choice 回读断言已变化")
    src = src.replace(
        old,
        """      const claimed0 = st0.pl.filter((x) => x && x.claimed).length;
      const claimed1 = st1.pl.filter((x) => x && x.claimed).length;
      if (!(claimed1 === claimed0 + 1)) {
        out.errors.push('回读任选选项占用数异常：' + claimed0 + ' -> ' + claimed1);
      }""",
        1,
    )
    return src


QUALIFYING_EXCHANGE_TEMPLATE = _patch_exchange_template(REBACK.EXCHANGE_JS_TEMPLATE)


def build_read_js(wait_ms: int) -> str:
    return REBACK.build_read_js(wait_ms)


def build_currency_js(wait_ms: int) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms)), "currencyIds": list(CURRENCY_IDS)}
    tmpl = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, currencies: {}, errors: []};
  if (!A || !A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function') {
    out.errors.push('AQLib.ActUtil unavailable');
    return out;
  }
  try {
    (cfg.currencyIds || []).forEach((id) => {
      const v = A.ActUtil.getMyMaterilaById(4, Number(id));
      if (v === null || v === undefined) throw new Error('库存读取不到 id=' + id);
      const x = Number(v);
      if (!Number.isFinite(x) || x < 0 || Math.floor(x) !== x) throw new Error('库存非法 id=' + id + ' value=' + String(v));
      out.currencies[String(id)] = x;
    });
    out.ok = out.errors.length === 0;
  } catch (e) { out.errors.push((e && e.message) || String(e)); }
  return out;
})()
"""
    return tmpl.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_exchange_js(meta: dict[str, Any], wait_ms: int, throttle_ms: int) -> str:
    old_tmpl = REBACK.EXCHANGE_JS_TEMPLATE
    old_shop = REBACK.EXCHANGE_SHOP_ID
    REBACK.EXCHANGE_JS_TEMPLATE = QUALIFYING_EXCHANGE_TEMPLATE
    REBACK.EXCHANGE_SHOP_ID = SHOP_ID
    try:
        js = REBACK.build_exchange_js(meta, wait_ms, throttle_ms)
        # build_exchange_js 未带 currencyIds，这里注入以读取统一商店货币。
        marker = '"exchangeReadCmd":"1008_20260313_es_2"'
        if marker not in js:
            raise RuntimeError("兑换 JS 缺少 exchangeReadCmd 配置")
        js = js.replace(
            marker,
            marker + ', "currencyIds": [3247, 3248]',
            1,
        )
        return js
    finally:
        REBACK.EXCHANGE_JS_TEMPLATE = old_tmpl
        REBACK.EXCHANGE_SHOP_ID = old_shop


def build_move_js(pred_id: int, wait_ms: int, throttle_ms: int, pred_race: int = 0) -> str:
    return REBACK.build_move_js(pred_id, wait_ms, throttle_ms, pred_race=pred_race or None)


def build_evolve_js(pi: int, pred_race: int, ri: int, evi: int, wait_ms: int,
                    throttle_ms: int, *, ch: int, prereq_races: list[int]) -> str:
    return REBACK.build_evolve_js(pi, pred_race, ri, evi, wait_ms, throttle_ms,
                                  ch=ch, prereq_races=prereq_races)


def load_shop_config(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or data.get("schema") != CONFIG_SCHEMA:
        raise ValueError(f"商店配置 schema 不是 {CONFIG_SCHEMA}")
    if int(data.get("shopId") or 0) != SHOP_ID:
        raise ValueError(f"商店配置 shopId 不是 {SHOP_ID}")
    if not isinstance(data.get("items"), list):
        raise ValueError("商店配置 items 必须是数组")
    return data


def parse_item_config(raw: dict[str, Any]) -> dict[str, Any]:
    """把官方 SERVER_ID_3_REWARD_CONFIG 单项解析为包装内部结构。"""
    server_id = raw.get("serverId")
    if isinstance(server_id, bool) or not isinstance(server_id, int) or server_id < 0:
        raise ValueError(f"商品 serverId 非法：{server_id!r}")
    name = str(raw.get("name") or raw.get("basicDescription") or "").strip()
    if not name:
        raise ValueError(f"商品 {server_id} 缺少名称")
    cost_parts = str(raw.get("cost") or "").split(":")
    limit_parts = str(raw.get("limit") or "").split(":")
    limit_num = int(limit_parts[1]) if len(limit_parts) == 2 and limit_parts[1].isdigit() else 0
    limit_type = int(limit_parts[0]) if len(limit_parts) == 2 and limit_parts[0].isdigit() else -1
    out: dict[str, Any] = {
        "index": server_id, "serverId": server_id, "id": raw.get("id"), "name": name,
        "tab": raw.get("tab"), "limitType": limit_type, "limitNum": limit_num,
        "limit": str(raw.get("limit") or ""), "limitCount": limit_num,
        "unlock": str(raw.get("unlock") or ""),
        "simpleParams": str(raw.get("simpleParams") or ""),
        "optionLabels": dict(raw.get("optionLabels") or {}),
        "raw": raw,
    }
    if len(cost_parts) == 3 and all(p.strip().isdigit() for p in cost_parts):
        out["costType"] = int(cost_parts[0])
        out["daibiId"] = int(cost_parts[1])
        out["cost"] = int(cost_parts[2])
    else:
        out["costType"] = -1
        out["daibiId"] = 0
        out["cost"] = 0
    sp = out["simpleParams"]
    if sp.startswith("Choice,"):
        out["kind"] = "Choice"
        out["options"] = []
        for seg in sp.split("|")[1:]:
            seg = seg.strip()
            if not seg:
                continue
            p = seg.split(",")
            etype = p[0].strip() if p else ""
            race = int(p[1]) if len(p) >= 2 and p[1].strip().isdigit() else 0
            name = str(out["optionLabels"].get(str(race)) or (race if race else seg))
            out["options"].append({
                "index": len(out["options"]), "exchangeType": etype,
                "raceId": race, "name": name, "raw": seg,
            })
    elif sp.startswith("CommonEnhancePrize,"):
        out["kind"] = "CommonEnhancePrize"
        p = sp.split(",")
        if len(p) < 5:
            raise ValueError(f"商品 {server_id} CommonEnhancePrize 参数不足：{sp!r}")
        out["comboType"] = p[3].strip()
        out["candidates"] = [int(x) for x in p[4].split("#") if x.strip().isdigit()]
    else:
        out["kind"] = "unknown"
    return out


def build_config_map(data: dict[str, Any]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for raw in data.get("items") or []:
        meta = parse_item_config(raw)
        reason = EXCHANGE_POLICY.annotate_item(meta)
        if not reason and raw.get("forbiddenReason"):
            meta["forbiddenReason"] = str(raw["forbiddenReason"])
        out[int(meta["index"])] = meta
    return out


def parse_unlock_threshold(unlock: str) -> tuple[int | None, str | None]:
    text = str(unlock or "").strip()
    if not text:
        return 0, None
    m = re.fullmatch(r"SAStar\$(\d+)", text)
    if not m:
        return None, f"不支持的解锁条件：{text}"
    return int(m.group(1)), None


def _raw_shop_stars(raw: dict[str, Any]) -> int | None:
    st = raw.get("st")
    if isinstance(st, bool):
        return None
    if isinstance(st, int):
        return st if st >= 0 else None
    if isinstance(st, str) and st.strip().isdigit():
        return int(st.strip())
    return None


def normalize_snapshot(snapshot: dict[str, Any], currencies: dict[int, int] | None = None) -> dict[str, Any]:
    """把统一商店裸状态归一成可复用回归兑换解析器的快照。"""
    if not isinstance(snapshot, dict):
        raise ValueError(f"快照不是对象：{type(snapshot).__name__}")
    snap = copy.deepcopy(snapshot)
    raw = snap.get("exchangeRaw")
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("exchangeRaw 必须是对象")
    raw = dict(raw)
    for key, val in list(raw.items()):
        if not (isinstance(key, str) and key.startswith("bi")):
            continue
        if isinstance(val, dict):
            st = dict(val)
            if st.get("tl") is None:
                pl = st.get("pl")
                st["tl"] = pl if isinstance(pl, int) and not isinstance(pl, bool) and pl >= 0 else 0
            raw[key] = st
    cur = currencies if currencies is not None else snap.get("currencies")
    if not isinstance(cur, dict) or not cur:
        raise ValueError("快照缺少 currencies（排位奖章库存）")
    cur_int: dict[int, int] = {}
    for k, v in cur.items():
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError(f"货币库存非法：{k}={v!r}")
        cur_int[int(k)] = v
    raw["cn"] = "#".join(f"{k}:{cur_int[k]}" for k in sorted(cur_int))
    snap["exchangeRaw"] = raw
    snap["currencies"] = cur_int
    return snap


def read_snapshot(client, wait_ms: int) -> dict[str, Any]:
    snap = client.eval(build_read_js(wait_ms))
    if not isinstance(snap, dict):
        raise ValueError(f"商店读取回包不是对象：{type(snap).__name__}")
    cur_resp = client.eval(build_currency_js(wait_ms))
    if not isinstance(cur_resp, dict) or not cur_resp.get("ok"):
        errs = cur_resp.get("errors") if isinstance(cur_resp, dict) else cur_resp
        raise ValueError(f"读取排位奖章库存失败：{errs}")
    cur = cur_resp.get("currencies")
    if not isinstance(cur, dict):
        raise ValueError("读取排位奖章库存回包缺少 currencies")
    cur_int: dict[int, int] = {}
    for k, v in cur.items():
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError(f"货币库存非法：{k}={v!r}")
        cur_int[int(k)] = v
    if snap.get("errors") or not snap.get("ok") is True:
        raise ValueError(f"商店读取失败：{snap.get('errors') or 'ok=false'}")
    return normalize_snapshot(snap, cur_int)


def _strict_pick_qty(value: Any) -> int:
    if value is None:
        return 1
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"qty 必须是正整数：{value!r}")
    return value


def plan_picks(picks: list[dict[str, Any]], config: dict[str, Any],
               snapshot: dict[str, Any], evo_config: dict[str, Any]) -> dict[str, Any]:
    """按 picks 顺序生成可执行计划；任何阻断都不会产生写请求。"""
    errors: list[str] = []
    rows: list[dict[str, Any]] = []
    try:
        config_map = build_config_map(config) if "items" in config else dict(config)
        snap = normalize_snapshot(snapshot)
        pets = REBACK.snapshot_pets_strict(snap)
        raw = snap["exchangeRaw"]
        currencies = REBACK.parse_currencies(raw)
        pack_count = int(snap.get("packCount") or 0)
        capacity = int(snap.get("capacity") or 0)
    except Exception as exc:  # noqa: BLE001 - 规划入口统一返回结构化错误
        return {"canApply": False, "errors": [f"快照/配置非法：{exc}"], "items": [],
                "currenciesBefore": {}, "currenciesAfter": {}, "totalCost": {}}
    if not isinstance(snap.get("errors"), list) or snap.get("errors"):
        errors.extend(f"快照错误：{x}" for x in (snap.get("errors") or []))
    if snap.get("ok") is not True:
        errors.append("快照 ok 不是 true")
    spent: dict[int, int] = {}
    tl_used: dict[int, int] = {}
    used_target_races: dict[int, int] = {}
    used_pred_ids: dict[int, int] = {}
    stars = _raw_shop_stars(raw)
    pack_count_after = pack_count
    for pos, pick in enumerate(picks):
        label_pos = f"picks[{pos}]"
        if not isinstance(pick, dict):
            errors.append(f"{label_pos}: 必须是对象")
            continue
        try:
            idx = int(pick.get("index") if pick.get("index") is not None else -1)
        except (TypeError, ValueError):
            errors.append(f"{label_pos}: index 非法")
            continue
        item = config_map.get(idx)
        if item is None:
            errors.append(f"{label_pos}: 未知商品 index={idx}")
            continue
        if not item["name"]:
            errors.append(f"{label_pos}: 商品 {idx} 缺少名称")
            continue
        if item.get("forbiddenReason"):
            errors.append(f"{idx} {item['name']}: {item['forbiddenReason']}")
            continue
        blocked: str | None = None
        kind = item.get("kind")
        if kind not in ("Choice", "CommonEnhancePrize"):
            blocked = f"不支持的兑换类型：{kind}"
        if item.get("costType") != CURRENCY_TYPE or not item.get("daibiId") or not item.get("cost"):
            blocked = "商品代价配置非法（仅支持 4:货币:价格）"
        if item.get("limitType") != 3:
            blocked = f"限购类型不是按账号次数（limit={item.get('limit')!r}）"
        if item.get("tab") != 1:
            blocked = f"商品不在 tab=1（tab={item.get('tab')!r}）"
        threshold, unlock_err = parse_unlock_threshold(item.get("unlock") or "")
        if blocked is None and unlock_err:
            blocked = unlock_err
        if blocked is None and threshold:
            if stars is None:
                blocked = "商店状态缺少段位星数 st，无法校验解锁条件"
            elif stars < threshold:
                blocked = f"未达解锁条件（需要 SAStar≥{threshold}，当前 {stars}）"
        if blocked:
            errors.append(f"{idx} {item['name']}: {blocked}")
            continue
        try:
            qty = _strict_pick_qty(pick.get("qty"))
        except ValueError as exc:
            errors.append(f"{idx} {item['name']}: {exc}")
            continue
        cost_num = int(item["cost"])
        daibi_id = int(item["daibiId"])
        limit_num = int(item.get("limitCount") or 0)
        try:
            st0 = REBACK.item_state(raw, idx)
        except ValueError as exc:
            errors.append(f"{idx} {item['name']}: 商店状态非法：{exc}")
            continue
        tl_before = int(tl_used.get(idx, int(st0.get("tl") or 0)))
        if kind == "Choice":
            if qty != 1:
                errors.append(f"{idx} {item['name']}: 任选每次只能兑换 1 个")
                continue
            opt_race = pick.get("opt")
            if isinstance(opt_race, str) and opt_race.strip().isdigit():
                opt_race = int(opt_race.strip())
            if isinstance(opt_race, bool) or not isinstance(opt_race, int):
                errors.append(f"{idx} {item['name']}: 任选商品必须用 opt 指定目标 raceId")
                continue
            hits = [(i, o) for i, o in enumerate(item["options"]) if int(o["raceId"]) == opt_race]
            if not hits:
                opts = "、".join(f"{o['name']}({o['raceId']})" for o in item["options"])
                errors.append(f"{idx} {item['name']}: 目标 raceId={opt_race} 不在候选（可选：{opts}）")
                continue
            opt_index, opt_meta = hits[0]
            if opt_meta.get("forbiddenReason"):
                errors.append(f"{idx} {item['name']}: {opt_meta['forbiddenReason']}")
                continue
            etype = str(opt_meta.get("exchangeType") or "")
            if etype not in ("PetOpen", "PetGain"):
                errors.append(f"{idx} {item['name']}: 不支持的选项兑换类型 {etype}")
                continue
            st = st0
            if st.get("claimed"):
                errors.append(f"{idx} {item['name']}: 商品已兑换/已开启")
                continue
            if tl_before + 1 > limit_num:
                errors.append(f"{idx} {item['name']}: 超过限购 {limit_num}")
                continue
            if opt_index < len(st.get("pl") or []) and st["pl"][opt_index].get("claimed"):
                errors.append(f"{idx} {item['name']}: 所选选项 {opt_meta['name']}({opt_race}) 已兑换/已拥有")
                continue
            if opt_race in used_target_races:
                errors.append(f"{idx} {item['name']}: 目标 raceId={opt_race} 已在本批获取")
                continue
            if any(int(p.get("raceId") or 0) == opt_race for p in pets):
                errors.append(f"{idx} {item['name']}: 目标精灵已拥有 raceId={opt_race}")
                continue
            row: dict[str, Any] = {
                "index": idx, "name": f"{item['name']}→{opt_meta['name']}",
                "kind": "Choice", "exchangeType": "Choice", "choiceIndex": opt_index,
                "choiceRaceId": opt_race, "choiceName": opt_meta["name"],
                "targetExchangeType": etype, "targetDirectNew": False,
                "cost": cost_num, "daibiId": daibi_id, "limit": limit_num,
                "qty": 1, "costTotal": cost_num, "shopState": st, "pet": {},
            }
            if etype == "PetOpen":
                evo = evo_config.get(str(opt_race)) or {}
                if not isinstance(evo, dict):
                    errors.append(f"{idx} {item['name']}: 官方进化配置缺失 raceId={opt_race}")
                    continue
                row["prereqRaces"] = [int(x) for x in (evo.get("requiredRaces") or []) if int(x) > 0]
                pack_pets = [p for p in pets if (p.get("bag") or "pack") == "pack"]
                wh_pets = [p for p in pets if (p.get("bag") or "pack") != "pack"]
                pet_meta, pet_err = REBACK.PET_ACQUIRE.resolve_pet_acquisition(
                    "PetOpen", opt_race, pack_pets, wh_pets,
                    label=opt_meta["name"], evo=evo if evo else None,
                    config_path=DEFAULT_EVO_CONFIG, evo_type_fallback=0,
                    direct_new_fallback=False,
                )
                if pet_err:
                    errors.append(f"{idx} {item['name']}: {pet_err}")
                    continue
                evo_type = int(pet_meta.get("evoType") or 0)
                row["ri"] = opt_race
                row["targetName"] = opt_meta["name"]
                row["evoType"] = evo_type
                row["exchangeTypeLabel"] = {1: "仅新获得", 2: "仅放入进化", 3: "新获得或进化"}.get(evo_type, "")
                row["directNew"] = bool(pet_meta.get("directNew"))
                row["evi"] = int(pet_meta.get("evi") or 0)
                if row["directNew"]:
                    row.update({"pi": -1, "predLevel": 0, "predBag": "none",
                                "needsMoveToBag": False, "predRaceId": 0})
                else:
                    row.update({
                        "pi": int(pet_meta.get("pi") or 0),
                        "predLevel": int(pet_meta.get("predLevel") or 0),
                        "predBag": pet_meta.get("predBag") or "pack",
                        "needsMoveToBag": bool(pet_meta.get("needsMoveToBag")),
                        "predRaceId": int(pet_meta.get("predRaceId") or 0),
                    })
                ev_err = REBACK.validate_evolve_row(row)
                if ev_err:
                    errors.append(f"{idx} {item['name']}: 进化负载校验失败：{ev_err}")
                    continue
                if row.get("needsMoveToBag"):
                    if capacity > 0 and pack_count_after >= capacity:
                        errors.append(f"{idx} {item['name']}: 背包已满（{pack_count_after}/{capacity}），无法取回前置")
                        continue
                    pack_count_after += 1
                pred_id = int(row.get("pi") or 0) if not row.get("directNew") else 0
                if pred_id > 0 and pred_id in used_pred_ids:
                    errors.append(f"{idx} {item['name']}: 前置实例 id={pred_id} 已在本批使用")
                    continue
                if pred_id > 0:
                    used_pred_ids[pred_id] = idx
                row["action"] = "exchange_then_evolve"
            else:
                row["ri"] = opt_race
                row["targetName"] = opt_meta["name"]
                row["action"] = "exchange"
            if spent.get(daibi_id, 0) + cost_num > currencies.get(daibi_id, 0):
                errors.append(f"{idx} {item['name']}: 代币余额不足（按本批累计）")
                continue
            spent[daibi_id] = spent.get(daibi_id, 0) + cost_num
            tl_used[idx] = tl_before + 1
            used_target_races[opt_race] = idx
            rows.append(row)
            continue

        # CommonEnhancePrize
        if qty != 1 and idx != 8:
            errors.append(f"{idx} {item['name']}: 该养成商品每次只能兑换 1 个")
            continue
        combo = str(item.get("comboType") or "")
        if combo not in SUPPORTED_COMBOS:
            errors.append(f"{idx} {item['name']}: 不支持的养成组合 {combo!r}")
            continue
        if tl_before + qty > limit_num:
            errors.append(f"{idx} {item['name']}: 超过限购（已用 {tl_before}，本次 {qty}，限购 {limit_num}）")
            continue
        cost_total = cost_num * qty
        if spent.get(daibi_id, 0) + cost_total > currencies.get(daibi_id, 0):
            errors.append(f"{idx} {item['name']}: 代币余额不足（按本批累计）")
            continue
        pet_id = pick.get("petId") or 0
        pet_race = pick.get("pet") or pick.get("petRace") or 0
        try:
            pet_id = int(pet_id)
            pet_race = int(pet_race)
        except (TypeError, ValueError):
            errors.append(f"{idx} {item['name']}: pet/petId 非法")
            continue
        target_err, pet = REBACK.resolve_enhance_target(pets, item.get("candidates") or [], pet_id, pet_race)
        if target_err:
            errors.append(f"{idx} {item['name']}: {target_err}")
            continue
        assert pet is not None
        # 对初始快照做一次组合预检；星迹按条展开后再逐条选链。
        pre = REBACK.strengthen_precheck(pet, combo)
        if pre:
            errors.append(f"{idx} {item['name']}: {pre}")
            continue
        chain_indices: list[int] = []
        if combo == "84":
            chains = REBACK.eligible_astrolabe_chains(pet)
            if qty > len(chains):
                errors.append(f"{idx} {item['name']}: 可激活普通星迹链不足（需要 {qty}，仅 {len(chains)} 条）")
                continue
            chain_indices = chains[:qty]
            if not chain_indices:
                errors.append(f"{idx} {item['name']}: 没有可激活的普通星迹链")
                continue
        else:
            chain_indices = [-1]
        for k, chain_index in enumerate(chain_indices):
            row = {
                "index": idx, "name": item["name"], "kind": "CommonEnhancePrize",
                "exchangeType": "CommonEnhancePrize", "comboType": combo,
                "cost": cost_num, "daibiId": daibi_id, "limit": limit_num,
                "qty": 1, "costTotal": cost_num,
                "pet": copy.deepcopy(pet),
                "shopState": {"tl": tl_before + k, "claimed": bool(st0.get("claimed"))},
                "action": "exchange",
            }
            if combo == "84":
                row["pet"]["starChainPlan"] = {"chainIndex": int(chain_index)}
                row["chainIndex"] = int(chain_index)
            row["exchangeTarget"] = f"{item['name']}→{pet.get('name')}[{pet.get('raceId')}]"
            rows.append(row)
        spent[daibi_id] = spent.get(daibi_id, 0) + cost_total
        tl_used[idx] = tl_before + qty
    currencies_after = dict(currencies)
    for cur_id, used in spent.items():
        currencies_after[cur_id] = int(currencies.get(cur_id, 0)) - int(used)
    total_cost: dict[str, int] = {}
    for cur_id, used in spent.items():
        total_cost[str(cur_id)] = int(used)
    return {
        "canApply": not errors and bool(rows), "errors": errors, "items": rows,
        "currenciesBefore": {str(k): v for k, v in currencies.items()},
        "currenciesAfter": {str(k): v for k, v in currencies_after.items()},
        "totalCost": total_cost,
    }


def plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "canApply": bool(plan.get("canApply")),
        "errors": list(plan.get("errors") or []),
        "currenciesBefore": plan.get("currenciesBefore"),
        "currenciesAfter": plan.get("currenciesAfter"),
        "totalCost": plan.get("totalCost"),
        "items": [
            {
                "index": r.get("index"), "name": r.get("name"), "kind": r.get("kind"),
                "cost": r.get("cost"), "daibiId": r.get("daibiId"), "qty": r.get("qty", 1),
                "costTotal": r.get("costTotal"), "action": r.get("action"),
                "choiceIndex": r.get("choiceIndex"), "choiceRaceId": r.get("choiceRaceId"),
                "comboType": r.get("comboType"), "chainIndex": r.get("chainIndex"),
                "petId": (r.get("pet") or {}).get("id"), "petRace": (r.get("pet") or {}).get("raceId"),
                "petName": (r.get("pet") or {}).get("name"),
                "pi": r.get("pi"), "predRaceId": r.get("predRaceId"),
                "directNew": r.get("directNew"), "needsMoveToBag": r.get("needsMoveToBag"),
                "evi": r.get("evi"), "ri": r.get("ri"),
                "exchangeTarget": r.get("exchangeTarget") or r.get("name"),
                "blockedReason": r.get("blockedReason"),
            }
            for r in (plan.get("items") or [])
        ],
    }


def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, REBACK.GUIARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = __import__("subprocess").run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("操作门禁未通过：" + (proc.stderr or proc.stdout or "check-exchange failed").strip())


def guard_step(task_path: str, surface: str) -> None:
    cmd = [sys.executable, REBACK.GUIARD, "step", "--task", os.path.abspath(task_path), "--surface", surface]
    proc = __import__("subprocess").run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit(f"操作门禁未通过（{surface}）：{msg}")


def execute_plan(client, plan: dict[str, Any], args, guard_step_fn) -> list[dict[str, Any]]:
    outcomes: list[dict[str, Any]] = []

    class _ItemStop(Exception):
        pass

    for row in plan["items"]:
        item_out: dict[str, Any] = {
            "index": row["index"], "name": row.get("name"), "action": row.get("action"),
            "exchange": None, "move": None, "evolve": None, "verified": False, "errors": [],
        }
        evolve_js = None
        move_js = None
        direct_new = False
        pred_race = 0
        target_suffix = REBACK.item_target_suffix(row)
        try:
            if row.get("action") == "exchange_then_evolve":
                ev_err = REBACK.validate_evolve_row(row)
                if ev_err:
                    item_out["errors"].append("写前进化负载校验失败：" + ev_err)
                    raise _ItemStop()
                direct_new = bool(row.get("directNew"))
                pred_race = 0 if direct_new else int(row.get("predRaceId") or 0)
                if row.get("needsMoveToBag"):
                    move_js = build_move_js(int(row["pi"]), args.wait_ms, args.throttle_ms, pred_race=pred_race)
                evolve_js = build_evolve_js(
                    int(row["pi"]), pred_race, int(row["ri"]), int(row["evi"]),
                    args.wait_ms, args.throttle_ms, ch=0 if direct_new else 1,
                    prereq_races=[int(x) for x in (row.get("prereqRaces") or [])],
                )
            surface = f"兑换：{row.get('name')}{target_suffix}"
            if int(row.get("qty") or 1) > 1:
                surface += f"×{row['qty']}"
            guard_step_fn(args.task, surface)
            ex = client.eval(build_exchange_js(row, args.wait_ms, args.throttle_ms))
            item_out["exchange"] = ex
            for x in (ex.get("errors") or []):
                item_out["errors"].append(x)
            if not ex.get("ok"):
                if not item_out["errors"]:
                    item_out["errors"].append("兑换写请求或回读校验未通过")
                raise _ItemStop()
            if row.get("action") == "exchange_then_evolve":
                done_surface = f"确定：{row.get('name')}{target_suffix}{'新获得' if direct_new else '进化'}"
                guard_step_fn(args.task, done_surface)
                if row.get("needsMoveToBag"):
                    mv = client.eval(move_js)
                    item_out["move"] = mv
                    for x in (mv.get("errors") or []):
                        item_out["errors"].append(x)
                    if not mv.get("ok"):
                        if not item_out["errors"]:
                            item_out["errors"].append("前置精灵取回背包未通过")
                        raise _ItemStop()
                ev = client.eval(evolve_js)
                item_out["evolve"] = ev
                for x in (ev.get("errors") or []):
                    item_out["errors"].append(x)
                if not ev.get("ok"):
                    if not item_out["errors"]:
                        item_out["errors"].append("进化写请求或回读校验未通过")
                    raise _ItemStop()
                item_out["verified"] = True
            else:
                guard_step_fn(args.task, f"确定：{row.get('name')}{target_suffix}兑换完成")
                item_out["verified"] = True
        except _ItemStop:
            pass
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001
            item_out["errors"].append("执行中断：" + (str(exc) or exc.__class__.__name__))
        outcomes.append(item_out)
        if item_out["errors"]:
            break
    return outcomes


def parse_picks_file(path: str) -> list[dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    picks = data.get("picks") if isinstance(data, dict) else data
    if not isinstance(picks, list) or not picks:
        raise SystemExit("picks 文件必须是非空数组或 {\"picks\": [...]}")
    return picks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="排位赛兑换商店接口包装（默认只读预览，--apply 才写入）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--picks-file", required=True, help="要执行的兑换列表 JSON（仓库外）")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换与进化写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻写请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--shop-config", default=DEFAULT_SHOP_CONFIG, help="官方商店配置 JSON 路径")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    ap.add_argument("--owned-out", help="写前/写后刷新的拥有精灵缓存路径（默认仓库上级 aoqi-owned.json）")
    ap.add_argument("--strict-refresh", action="store_true", help="写后拥有缓存刷新失败时返回独立非零退出码 3")
    args = ap.parse_args(argv)

    claim_check = load_module("aoqi_claim_check_for_qualifying", "aoqi-claim-check.py")
    try:
        out_path = claim_check.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as exc:
        raise SystemExit(str(exc))
    picks = parse_picks_file(args.picks_file)
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)
        dirty = REBACK.dirty_worktree_files()
        if dirty:
            raise SystemExit(
                "仓库存在未提交改动，禁止在同一命令中混合程序改进与兑换写操作；"
                "请先提交推送或清理工作区后再单独执行兑换。未发送任何写请求。"
            )

    config = load_shop_config(args.shop_config)
    evo_config = REBACK.load_evo_config(args.evo_config)
    api = load_module("aoqi_api_for_qualifying", "aoqi-api.py")
    refresh_mod = load_module("aoqi_preclaim_refresh_for_qualifying", "aoqi-preclaim-refresh.py")
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    started = time.time()
    now = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    result: dict[str, Any] = {
        "schema": RESULT_SCHEMA, "collectedAt": now(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None, "picksFile": os.path.abspath(args.picks_file),
    }
    final_status = False
    owned_refresh = None
    with client:
        try:
            snapshot = read_snapshot(client, args.wait_ms)
        except Exception as exc:  # noqa: BLE001
            result.update({"ok": False, "error": f"读取失败：{exc}", "elapsedSec": round(time.time() - started, 1)})
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({"ok": False, "error": result["error"], "out": out_path}, ensure_ascii=False))
            return 2
        plan = plan_picks(picks, config, snapshot, evo_config)
        result["snapshotSummary"] = REBACK.snapshot_summary(snapshot)
        result["plan"] = plan
        plan_ok = bool(plan.get("canApply"))
        if not args.apply:
            result["ok"] = plan_ok
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            summary = {"ok": plan_ok, "applied": False, "out": out_path, "plan": plan_summary(plan)}
            print(json.dumps(summary, ensure_ascii=False))
            return 0 if plan_ok else 1
        if not plan_ok:
            result["ok"] = False
            result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({"ok": False, "error": result["applyError"], "out": out_path,
                              "plan": plan_summary(plan)}, ensure_ascii=False))
            return 1
        try:
            owned_refresh = refresh_mod.refresh_owned_from_snapshot(
                snapshot, out_path=args.owned_out, source="aoqi-qualifying-shop prewrite",
            )
            refresh_mod.require_refresh_ok(owned_refresh, "排位商店兑换")
        except Exception as exc:  # noqa: BLE001
            result["ok"] = False
            result["ownedRefresh"] = {"ok": False, "error": str(exc)}
            result["applyError"] = f"写前拥有精灵刷新失败，未发送任何写请求：{exc}"
            result["elapsedSec"] = round(time.time() - started, 1)
            WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
            print(json.dumps({"ok": False, "error": result["applyError"], "out": out_path}, ensure_ascii=False))
            return 1
        result["ownedRefreshBefore"] = owned_refresh
        outcomes = execute_plan(client, plan, args, guard_step)
        result["outcomes"] = outcomes
        write_attempted = sum(int((o.get("exchange") or {}).get("writeAttempted") or 0)
                              + int((o.get("move") or {}).get("writeAttempted") or 0)
                              + int((o.get("evolve") or {}).get("writeAttempted") or 0) for o in outcomes)
        write_ok = sum(int((o.get("exchange") or {}).get("writeOk") or 0)
                       + int((o.get("move") or {}).get("writeOk") or 0)
                       + int((o.get("evolve") or {}).get("writeOk") or 0) for o in outcomes)
        write_amb = sum(int((o.get("exchange") or {}).get("ambiguousWrite") or 0)
                        + int((o.get("move") or {}).get("ambiguousWrite") or 0)
                        + int((o.get("evolve") or {}).get("ambiguousWrite") or 0) for o in outcomes)
        result["writeAttempted"] = write_attempted
        result["writeOk"] = write_ok
        result["ambiguousWrite"] = write_amb
        result["writeUncertain"] = write_amb > 0
        all_verified = bool(outcomes) and len(outcomes) == len(plan["items"]) and all(o.get("verified") for o in outcomes)
        result["allVerified"] = all_verified
        # 写后重新读最新快照并刷新拥有缓存（即使某步失败也尝试读回）。
        try:
            after_snapshot = read_snapshot(client, args.wait_ms)
            result["afterSummary"] = REBACK.snapshot_summary(after_snapshot)
            after_plan_state = plan_picks(picks, config, after_snapshot, evo_config)
            result["afterPlanPreview"] = plan_summary(after_plan_state)
        except Exception as exc:  # noqa: BLE001
            after_snapshot = None
            result["afterSummary"] = {"ok": False, "error": str(exc)}
        if after_snapshot is not None:
            try:
                result["ownedRefreshAfter"] = refresh_mod.refresh_owned_from_snapshot(
                    after_snapshot, out_path=args.owned_out, source="aoqi-qualifying-shop readback",
                )
            except Exception as exc:  # noqa: BLE001
                result["ownedRefreshAfter"] = {"ok": False, "error": str(exc)}
        result["ok"] = bool(all_verified and write_amb == 0)
        final_status = result["ok"]
        result["elapsedSec"] = round(time.time() - started, 1)
        WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
        summary = {
            "ok": final_status, "applied": True, "out": out_path,
            "writeAttempted": write_attempted, "writeOk": write_ok, "ambiguousWrite": write_amb,
            "allVerified": all_verified,
            "currenciesBefore": plan.get("currenciesBefore"),
            "currenciesAfter": (result.get("afterSummary") or {}).get("currencies"),
            "outcomes": [
                {"index": o["index"], "name": o.get("name"), "verified": o.get("verified"),
                 "errors": o.get("errors"),
                 "writeAttempted": int((o.get("exchange") or {}).get("writeAttempted") or 0)
                                    + int((o.get("evolve") or {}).get("writeAttempted") or 0)}
                for o in outcomes
            ],
        }
        print(json.dumps(summary, ensure_ascii=False))
    return 0 if final_status else 1


if __name__ == "__main__":
    raise SystemExit(main())
