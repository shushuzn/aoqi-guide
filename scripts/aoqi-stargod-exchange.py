#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星神魔盒 / 兑换中心 page11 星神兑换接口包装（默认只读预览）。

官方实现：`exchangecenter` 活动 `stargodbox2505`（兑换中心 → 星神魔盒）：
- 只读：`1008_20240301_shop_0`，payload `{ai: <serverId>}`，回包 `b1` 内
  `det1/wet1/tet1/met1` 为对应周期已兑换次数；
- 写入：`1008_20240301_shop_2`，payload
  `{bi, ci, prizeId, ai, costId, n}`；`bi=1`，`costId` 为 `"星神id:数量,..."`，
  `prizeId` 为自选目标星神 defineId（随机项为 0）。

安全门禁：默认只读；`--apply` 必须提供已批准 `kind:select` 任务契约与用户确认原话，
写前重读限购与材料库存，写后回读目标增加、材料扣减与限购计数；结果只写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-stargod-exchange.json")
GUARD = os.path.join(HERE, "aoqi-op-guard.py")

READ_CMD = "1008_20240301_shop_0"
EXCHANGE_CMD = "1008_20240301_shop_2"
DIAMOND_TYPE = 104
DIAMOND_ID = 1

# 官方 ECP11Config.ArrayAllTabExchangeInfos 对应的四个页签；serverId 即 ai。
TABS: dict[str, dict[str, Any]] = {
    "red-to-red": {
        "key": "red-to-red", "name": "红换红", "serverId": 4832, "bonusId": 1,
        "needQuality": 6, "bonusQuality": 6, "needNum": 1, "needDiamond": 29,
        "limitType": "weekly", "limit": 1, "selectBonus": True, "randomBonus": False,
        "title": "请选择一个红色星神转换成一个指定红色星神",
    },
    "gold-to-red": {
        "key": "gold-to-red", "name": "金换红", "serverId": 5824, "bonusId": 1,
        "needQuality": 5, "bonusQuality": 6, "needNum": 16, "needDiamond": 0,
        "limitType": "all", "limit": 1, "selectBonus": True, "randomBonus": False,
        "title": "请选择十六个金色星神转换成一个指定红色星神",
    },
    "gold-to-gold": {
        "key": "gold-to-gold", "name": "金换金", "serverId": 4834, "bonusId": 1,
        "needQuality": 5, "bonusQuality": 5, "needNum": 3, "needDiamond": 0,
        "limitType": "all", "limit": 0, "selectBonus": True, "randomBonus": False,
        "title": "请选择三个金色星神转换成一个指定金色星神",
    },
    "purple-to-gold": {
        "key": "purple-to-gold", "name": "紫换金", "serverId": 4835, "bonusId": 1,
        "needQuality": 4, "bonusQuality": 5, "needNum": 8, "needDiamond": 0,
        "limitType": "all", "limit": 0, "selectBonus": False, "randomBonus": True,
        "limitBonusKey": "120:200035:1", "title": "请选择八个紫色星神转换成一个随机金色星神",
    },
}
LIMIT_FIELDS = {"daily": "det", "weekly": "wet", "all": "tet", "monthly": "met"}
LIMIT_LABELS = {"daily": "日限", "weekly": "周限", "all": "总限", "monthly": "月限"}


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_stargod_exchange", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_used(raw: Any, tab: dict[str, Any]) -> int:
    """解析指定页签当前周期已兑换次数（回包 b1 内字段）。"""
    if not isinstance(raw, dict):
        return 0
    prefix = LIMIT_FIELDS[tab["limitType"]]
    key = f"{prefix}{tab['bonusId']}"
    box = raw.get(f"b{tab['bonusId']}") or {}
    value = box.get(key, raw.get(key, 0)) if isinstance(box, dict) else raw.get(key, 0)
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def carnival_active(snapshot: dict[str, Any]) -> bool:
    return bool((snapshot.get("carnival") or {}).get("redStar1to1") is True)


def effective_limit(tab: dict[str, Any], snapshot: dict[str, Any]) -> int:
    limit = int(tab.get("limit") or 0)
    if limit > 0 and tab["key"] == "red-to-red" and carnival_active(snapshot):
        limit += 1
    return limit


def effective_diamond_cost(tab: dict[str, Any], used: int, snapshot: dict[str, Any]) -> int:
    price = int(tab.get("needDiamond") or 0)
    if price <= 0:
        return 0
    if tab["key"] == "red-to-red" and carnival_active(snapshot) and used == 0:
        return 0
    return price


def tab_overview(snapshot: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    tabs = snapshot.get("tabs") if isinstance(snapshot.get("tabs"), dict) else {}
    for key, tab in TABS.items():
        raw = (tabs.get(key) or {}).get("raw") if isinstance(tabs.get(key), dict) else None
        used = parse_used(raw, tab)
        limit = int(tab.get("limit") or 0)
        out[key] = {
            "name": tab["name"], "serverId": tab["serverId"], "needQuality": tab["needQuality"],
            "bonusQuality": tab["bonusQuality"], "needNum": tab["needNum"], "used": used,
            "limit": limit, "limitLabel": LIMIT_LABELS.get(tab["limitType"], tab["limitType"]),
            "remaining": max(0, limit - used) if limit > 0 else None,
            "needDiamond": tab["needDiamond"], "selectBonus": tab["selectBonus"],
            "title": tab["title"], "raw": raw,
        }
    return out


def parse_pick_ids(text: str) -> tuple[list[dict[str, int]], list[str]]:
    """解析 --pick-ids：id:num,id:num。返回 (items, errors)。"""
    items: list[dict[str, int]] = []
    errors: list[str] = []
    raw = str(text or "").strip()
    if not raw:
        return [], ["需要 --pick-ids 指定消耗星神（格式 id:数量,id:数量）"]
    seen: set[int] = set()
    for seg in raw.replace("，", ",").split(","):
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.split(":")
        if len(parts) != 2:
            errors.append(f"材料格式错误：{seg!r}（应为 id:数量）")
            continue
        try:
            mid, num = int(parts[0]), int(parts[1])
        except ValueError:
            errors.append(f"材料格式错误：{seg!r}（应为 id:数量）")
            continue
        if mid <= 0 or num <= 0:
            errors.append(f"材料 id/数量必须为正整数：{seg!r}")
            continue
        if mid in seen:
            errors.append(f"材料 id 重复：{mid}")
            continue
        seen.add(mid)
        items.append({"id": mid, "num": num, "raw": seg})
    if not items and not errors:
        errors.append("需要 --pick-ids 指定消耗星神（格式 id:数量,id:数量）")
    return items, errors


def catalog_entry(snapshot: dict[str, Any], define_id: int) -> dict[str, Any] | None:
    catalog = snapshot.get("catalog") or {}
    entry = catalog.get(str(define_id)) or catalog.get(define_id)
    if isinstance(entry, dict):
        return entry
    return None


def resolve_target(snapshot: dict[str, Any], value: Any, tab: dict[str, Any]) -> tuple[int, str, list[str]]:
    if not tab.get("selectBonus"):
        return 0, "随机金色星神" if tab.get("randomBonus") else "", []
    raw = str(value or "").strip()
    if not raw:
        return 0, "", ["该兑换需要 --target 指定目标星神（defineId 或名称）"]
    catalog = snapshot.get("catalog") or {}
    entry = None
    if raw.isdigit():
        entry = catalog_entry(snapshot, int(raw))
    else:
        matches = [it for it in catalog.values() if isinstance(it, dict) and str(it.get("name") or "") == raw]
        if len(matches) == 1:
            entry = matches[0]
        elif len(matches) > 1:
            return 0, "", [f"目标名称匹配到多个星神：{raw!r}，请改用 defineId"]
    if not isinstance(entry, dict):
        return 0, "", [f"目标星神不存在：{raw!r}"]
    errs: list[str] = []
    did = int(entry.get("id") or 0)
    if int(entry.get("quality") or 0) != int(tab["bonusQuality"]):
        errs.append(f"目标星神品质不符：需要 {tab['bonusQuality']} 星，实际 {entry.get('quality')}")
    if entry.get("limited"):
        errs.append(f"目标星神为限定星神，不可选：{entry.get('name')}({did})")
    if entry.get("changeable"):
        errs.append(f"目标星神为万变星神，不可选作目标：{entry.get('name')}({did})")
    return did, str(entry.get("name") or ""), errs


def build_plan(snapshot: dict[str, Any], tab_key: str | None, target_value: Any = None,
               pick_ids_text: str | None = None, qty: int = 1) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "tab": tab_key, "canApply": False, "errors": [], "warnings": [],
        "qty": int(qty), "payloadTemplate": None, "guardChoice": None, "guardSurface": None,
    }
    errors: list[str] = plan["errors"]
    if not snapshot or snapshot.get("ok") is not True:
        errors.append("快照读取失败：" + "；".join((snapshot or {}).get("errors") or ["未知错误"]))
        return plan
    if not tab_key or tab_key not in TABS:
        errors.append("必须用 --tab 指定兑换页签：" + "/".join(TABS))
        return plan
    tab = TABS[tab_key]
    raw = ((snapshot.get("tabs") or {}).get(tab_key) or {}).get("raw")
    used = parse_used(raw, tab)
    limit = effective_limit(tab, snapshot)
    remaining = max(0, limit - used) if limit > 0 else None
    if int(qty) <= 0:
        errors.append("--qty 必须为正整数")
    if limit > 0 and used + int(qty) > limit:
        errors.append(f"超过限购：已兑换 {used}，计划 +{qty}，上限 {limit}")
    diamond_cost = effective_diamond_cost(tab, used, snapshot)
    plan.update({
        "tabName": tab["name"], "serverId": tab["serverId"], "bonusId": tab["bonusId"],
        "needQuality": tab["needQuality"], "bonusQuality": tab["bonusQuality"],
        "usedBefore": used, "limit": limit, "remainingBefore": remaining,
        "eventBonus": bool(limit > int(tab.get("limit") or 0)),
        "diamondCost": diamond_cost, "diamonds": int((snapshot.get("balances") or {}).get("diamond") or 0),
    })
    if diamond_cost > 0:
        errors.append(f"该兑换需消耗 {diamond_cost} 钻石，按不消耗钻石约束阻断")

    target_id, target_name, tgt_errs = resolve_target(snapshot, target_value, tab)
    errors.extend(tgt_errs)
    plan["targetId"] = target_id
    plan["targetName"] = target_name

    material_items, mat_errs = parse_pick_ids(pick_ids_text or "")
    errors.extend(mat_errs)
    inventory = snapshot.get("inventory") or {}
    materials: list[dict[str, Any]] = []
    total = 0
    for item in material_items:
        mid, num = item["id"], item["num"]
        entry = catalog_entry(snapshot, mid)
        if not isinstance(entry, dict):
            errors.append(f"材料星神不存在：{mid}")
            continue
        if int(entry.get("quality") or 0) != int(tab["needQuality"]):
            errors.append(f"材料星神品质不符：{entry.get('name')}({mid}) 不是 {tab['needQuality']} 星")
        if entry.get("limited"):
            errors.append(f"材料星神为限定星神，不可用作材料：{entry.get('name')}({mid})")
        if entry.get("changeable"):
            errors.append(f"材料星神为万变星神，不可用作材料：{entry.get('name')}({mid})")
        stock = int(inventory.get(str(mid), inventory.get(mid, 0)) or 0)
        if stock < num:
            errors.append(f"材料库存不足：{entry.get('name')}({mid}) 需要 {num}，当前 {stock}")
        if target_id and mid == target_id:
            errors.append(f"不能使用目标星神自身作为材料：{entry.get('name')}({mid})")
        total += num
        materials.append({
            "id": mid, "name": str(entry.get("name") or ""), "num": num,
            "quality": int(entry.get("quality") or 0), "stockBefore": stock,
        })
    required = int(tab["needNum"]) * int(qty)
    if material_items and total != required:
        errors.append(f"材料总数不符：需要 {required} 个，实际 {total} 个")
    plan["materials"] = materials
    plan["requiredNum"] = required
    plan["costString"] = ",".join(f"{m['id']}:{m['num']}" for m in materials) if materials else ""

    if not errors:
        if tab.get("randomBonus"):
            plan["guardChoice"] = f"{tab['name']}→随机金色星神×{qty}"
            plan["guardSurface"] = f"兑换中心 星神魔盒 {tab['name']} 兑换 随机金色星神"
        else:
            plan["guardChoice"] = f"{tab['name']}→{target_id} {target_name}×{qty}"
            plan["guardSurface"] = f"兑换中心 星神魔盒 {tab['name']} 兑换 {target_name}"
        plan["payloadTemplate"] = {
            "bi": int(tab["bonusId"]), "ci": "<运行时生成>", "prizeId": target_id,
            "ai": int(tab["serverId"]), "costId": plan["costString"], "n": int(qty),
        }
    plan["canApply"] = not errors and not tab.get("randomBonus")
    return plan


def build_read_js(wait_ms: int = 8000) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)),
        "readCmd": READ_CMD,
        "tabs": [{"key": k, "serverId": v["serverId"]} for k, v in TABS.items()],
    }
    js = WRITE_UTILS.inject_write_resp_classifier(READ_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_apply_js(plan: dict[str, Any], wait_ms: int = 8000, throttle_ms: int = 1500) -> str:
    tab = TABS[plan["tab"]]
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "readCmd": READ_CMD, "exchangeCmd": EXCHANGE_CMD,
        "tab": plan["tab"], "tabName": plan["tabName"], "serverId": int(tab["serverId"]),
        "bonusId": int(tab["bonusId"]), "usedField": f"{LIMIT_FIELDS[tab['limitType']]}{tab['bonusId']}",
        "limit": int(plan.get("limit") or 0), "qty": int(plan.get("qty") or 1),
        "targetId": int(plan.get("targetId") or 0), "targetName": plan.get("targetName") or "",
        "costString": plan.get("costString") or "",
        "materials": [{"id": int(m["id"]), "num": int(m["num"])} for m in (plan.get("materials") or [])],
        "diamondCost": int(plan.get("diamondCost") or 0),
    }
    js = WRITE_UTILS.inject_write_resp_classifier(APPLY_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def evaluate_apply(plan: dict[str, Any], raw: Any) -> dict[str, Any]:
    """把写请求 JS 结果归类为统一写统计，并按前后库存/限购回读判定是否成功。"""
    raw = raw if isinstance(raw, dict) else {}
    errors: list[str] = [str(x) for x in (raw.get("errors") or []) if str(x)]
    result: dict[str, Any] = {
        "ok": False, "applied": False, "plan": plan,
        "sent": bool(raw.get("sent")), "payload": raw.get("payload"), "response": raw.get("resp"),
        "before": raw.get("before"), "after": raw.get("after"),
        "verify": {"verified": False, "errors": [], "deltas": {}},
        "errors": errors, "warnings": [],
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0,
    }
    if not raw.get("sent"):
        if not errors:
            errors.append("未发送写请求")
        return WRITE_UTILS.finalize_write_result(result, action="请只读复核后重跑预览")

    status = WRITE_UTILS.classify_write_resp(raw.get("resp"))
    result["writeAttempted"] = 1
    result["writeStatus"] = status
    if status.get("ok"):
        result["writeOk"] = 1
    elif status.get("ambiguous"):
        result["ambiguousWrite"] = 1
    else:
        errors.append(f"写请求失败：{status.get('error')}")

    before = raw.get("before") if isinstance(raw.get("before"), dict) else {}
    after = raw.get("after") if isinstance(raw.get("after"), dict) else {}
    verify_errors: list[str] = []
    deltas: dict[str, Any] = {}
    if not after or after.get("ok") is not True:
        verify_errors.append("写后回读失败")
    else:
        used_delta = int(after.get("used") or 0) - int(before.get("used") or 0)
        deltas["used"] = used_delta
        if used_delta < int(plan.get("qty") or 1):
            verify_errors.append(f"限购计数未增加：{before.get('used')} → {after.get('used')}（期望 +{plan.get('qty')}）")
        binv = before.get("inventory") if isinstance(before.get("inventory"), dict) else {}
        ainv = after.get("inventory") if isinstance(after.get("inventory"), dict) else {}
        material_deltas: dict[str, int] = {}
        for m in plan.get("materials") or []:
            mid = str(m["id"])
            delta = int(ainv.get(mid) or 0) - int(binv.get(mid) or 0)
            material_deltas[mid] = delta
            if delta != -int(m["num"]):
                verify_errors.append(
                    f"材料未按计划扣减：{m.get('name')}({mid}) 期望 -{m['num']}，实际 {delta:+d}"
                )
        deltas["materials"] = material_deltas
        if int(plan.get("targetId") or 0) > 0:
            target_id = str(plan["targetId"])
            target_delta = int(after.get("targetQty") or 0) - int(before.get("targetQty") or 0)
            deltas["target"] = target_delta
            if target_delta != int(plan.get("qty") or 1):
                verify_errors.append(
                    f"目标星神未按计划增加：{plan.get('targetName')}({target_id}) 期望 +{plan.get('qty')}，实际 {target_delta:+d}"
                )
    result["verify"] = {"verified": not verify_errors, "errors": verify_errors, "deltas": deltas}
    errors.extend(verify_errors)
    definite_fail = bool(status.get("definiteFail"))
    verified = not verify_errors
    result["applied"] = bool(raw.get("sent"))
    result["ok"] = bool(verified and not definite_fail and (status.get("ok") or status.get("ambiguous")))
    if status.get("ambiguous") and verified:
        result["ambiguousConfirmedWrite"] = 1
    return WRITE_UTILS.finalize_write_result(result, action="请只读复核后重跑预览")


def guard_check(task_path: str, user_said: str = "") -> None:
    cmd = [sys.executable, GUARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("任务契约校验未通过：" + (proc.stderr or proc.stdout or "gate failed").strip())


def guard_step(task_path: str, surface: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "step", "--task", os.path.abspath(task_path), "--surface", surface],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"操作门禁未通过（{surface}）：" + (proc.stderr or proc.stdout or "gate failed").strip())


READ_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
__WRITE_RESP_CLASSIFIER__
  const out = {ok: false, errors: [], catalog: {}, inventory: {}, balances: {}, carnival: {}, tabs: {},
               readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const sgs = SC.getService('StarGodItemService');
  if (!sgs) { out.errors.push('StarGodItemService unavailable'); return out; }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient && A.SocketClient.instance;
    let done = false; let t = null;
    const cleanup = () => { try { sock && sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
    const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
    t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true, cmd: cmd}); }, cfg.waitMs);
    try { if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) { if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e), cmd: cmd}); }
  });
  let rawMats = {};
  try { rawMats = sgs.getMaterialsMap() || {}; } catch (e) { out.errors.push('catalog: ' + ((e && e.message) || e)); }
  for (const k of Object.keys(rawMats)) {
    const it = rawMats[k]; if (!it) continue;
    const id = n(it.id || k);
    out.catalog[String(id)] = {id: id, name: String(it.name || ''), quality: n(it.quality),
      starGodType: n(it.starGodType), limited: !!it.limited, changeable: !!it.changeable};
  }
  for (const k of Object.keys(out.catalog)) {
    const q = safe(() => n(sgs.getMyItemQuantityById(n(k))));
    if (q !== null) out.inventory[k] = q;
  }
  try { out.balances.diamond = n(safe(() => A.ActUtil.getMyMaterilaById(104, 1))); } catch (e) {}
  try {
    const crs = SC.getService('CarnivalRunService');
    const act = A.CarnivalRunActName || {};
    out.carnival.redStar1to1 = !!safe(() => crs.isThisActRunningNow(act.RED_STAR_GOD_1_TO_1));
  } catch (e) { out.carnival.error = (e && e.message) || String(e); }
  for (const t of cfg.tabs) {
    const raw = await xt(cfg.readCmd, {ai: t.serverId});
    out.tabs[t.key] = {serverId: t.serverId, raw: raw};
    await sleep(150);
  }
  for (const t of cfg.tabs) {
    const raw = out.tabs[t.key] && out.tabs[t.key].raw;
    if (!raw || raw.__timeout || raw.__error
        || (raw['$'] !== undefined && !isNonFatalDollar(raw['$'])) || Number(raw.r) !== 1) {
      out.errors.push('shop ' + t.key + ' read failed');
    }
  }
  out.ok = out.errors.length === 0;
  return out;
})()
"""

APPLY_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, sent: false, errors: [], payload: null, resp: null, before: null, after: null,
               writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, ambiguous: false, respError: null,
               at: new Date().toISOString()};
  if (!A || !A.ServiceContainer || !A.SocketClient) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const sgs = SC.getService('StarGodItemService');
  if (!sgs) { out.errors.push('StarGodItemService unavailable'); return out; }
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload) => new Promise((resolve) => {
    const sock = A.SocketClient && A.SocketClient.instance;
    let done = false; let t = null;
    const cleanup = () => { try { sock && sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
    const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
    t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true, cmd: cmd}); }, cfg.waitMs);
    try { if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) { if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e), cmd: cmd}); }
  });
__WRITE_RESP_CLASSIFIER__
  const readOk = (r) => !!(r && !r.__timeout && !r.__error
    && (r['$'] === undefined || isNonFatalDollar(r['$'])) && Number(r.r) === 1);
  const qtyOf = (id) => n(safe(() => sgs.getMyItemQuantityById(Number(id))));
  const stateUsed = (raw) => {
    const box = (raw && raw['b' + cfg.bonusId]) || {};
    const v = box[cfg.usedField] !== undefined ? box[cfg.usedField] : (raw && raw[cfg.usedField]);
    return n(v);
  };
  const diamondOf = () => n(safe(() => A.ActUtil.getMyMaterilaById(104, 1)));
  // 1) 写前重读：限购计数与材料库存必须仍满足计划
  const raw0 = await xt(cfg.readCmd, {ai: cfg.serverId});
  if (!readOk(raw0)) { out.errors.push('写前商店回读失败'); return out; }
  if (cfg.diamondCost > 0) { out.errors.push('计划需消耗钻石，禁止写入'); return out; }
  const used0 = stateUsed(raw0);
  if (cfg.limit > 0 && used0 + cfg.qty > cfg.limit) {
    out.errors.push('写前限购复核失败：已兑换 ' + used0 + ' + ' + cfg.qty + ' > ' + cfg.limit);
    return out;
  }
  const inv0 = {};
  for (const m of cfg.materials) {
    inv0[String(m.id)] = qtyOf(m.id);
    if (inv0[String(m.id)] < m.num) {
      out.errors.push('写前材料库存不足：' + m.id + ' 需要 ' + m.num + '，当前 ' + inv0[String(m.id)]);
    }
  }
  if (out.errors.length) return out;
  const targetBefore = cfg.targetId > 0 ? qtyOf(cfg.targetId) : null;
  out.before = {used: used0, inventory: inv0, targetQty: targetBefore, diamond: diamondOf()};
  // 2) 发送写请求（ci 每次实时生成）
  const ci = safe(() => A.ActUtil.getNewChangeSetId());
  if (!ci) { out.errors.push('getNewChangeSetId 返回空'); return out; }
  const payload = {bi: Number(cfg.bonusId), ci: ci, prizeId: Number(cfg.targetId || 0),
                   ai: Number(cfg.serverId), costId: String(cfg.costString), n: Number(cfg.qty)};
  out.payload = payload;
  const resp = await xt(cfg.exchangeCmd, payload);
  out.sent = true; out.resp = resp; out.writeAttempted = 1;
  const st = classifyWriteResp(resp);
  if (st.ok) out.writeOk = 1;
  else if (st.ambiguous) { out.ambiguousWrite = 1; out.ambiguous = true; out.respError = st.error; }
  if (st.definiteFail) out.errors.push('写请求失败：' + st.error);
  await sleep(cfg.throttleMs);
  // 3) 轮询回读：材料扣减、目标增加、限购计数增加
  let lastRaw = null; let lastInv = {};
  for (let i = 0; i < 5; i++) {
    lastRaw = await xt(cfg.readCmd, {ai: cfg.serverId});
    lastInv = {};
    let ok = readOk(lastRaw) && stateUsed(lastRaw) >= used0 + cfg.qty;
    for (const m of cfg.materials) {
      lastInv[String(m.id)] = qtyOf(m.id);
      if (lastInv[String(m.id)] > inv0[String(m.id)] - m.num) ok = false;
    }
    if (cfg.targetId > 0 && qtyOf(cfg.targetId) < targetBefore + cfg.qty) ok = false;
    if (ok) break;
    await sleep(700);
  }
  out.after = {ok: readOk(lastRaw), used: stateUsed(lastRaw), inventory: lastInv,
               targetQty: cfg.targetId > 0 ? qtyOf(cfg.targetId) : null, diamond: diamondOf()};
  out.ok = out.errors.length === 0;
  return out;
})()
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="星神魔盒兑换（兑换中心 page11）包装：默认只读预览，--apply 才写入")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--tab", choices=list(TABS), help="兑换页签：red-to-red / gold-to-red / gold-to-gold / purple-to-gold")
    ap.add_argument("--target", help="目标星神 defineId 或名称（自选页签必填）")
    ap.add_argument("--pick-ids", help="消耗星神：id:数量,id:数量（总数需满足需求）")
    ap.add_argument("--qty", type=int, default=1, help="兑换次数（默认 1）")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1500, help="写后首次回读前等待毫秒数（默认 1500）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)

    api = load_module("aoqi_api_for_stargod_exchange", "aoqi-api.py")
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    result: dict[str, Any] = {
        "schema": "aoqi-stargod-exchange/1", "collectedAt": now_iso(),
        "applied": bool(args.apply), "userSaid": args.user_said if args.apply else None,
        "requested": {"tab": args.tab, "target": args.target, "pickIds": args.pick_ids, "qty": args.qty},
    }
    exit_code = 0
    with client:
        read_js = build_read_js(args.wait_ms)
        snapshot = client.eval(read_js)
        result["snapshot"] = {
            "ok": snapshot.get("ok"), "errors": snapshot.get("errors") or [],
            "readAt": snapshot.get("readAt"), "balances": snapshot.get("balances") or {},
            "inventory": snapshot.get("inventory") or {},
            "inventoryNonZero": {k: v for k, v in (snapshot.get("inventory") or {}).items() if int(v or 0) > 0},
            "carnival": snapshot.get("carnival") or {}, "tabs": tab_overview(snapshot),
        }
        if args.tab:
            plan = build_plan(snapshot, args.tab, args.target, args.pick_ids, args.qty)
        else:
            plan = {
                "tab": None, "canApply": False, "errors": ["未指定 --tab；上方为四个页签只读概览"],
                "warnings": [], "payloadTemplate": None, "guardChoice": None, "guardSurface": None,
            }
        result["plan"] = plan

        if args.apply:
            if not snapshot.get("ok"):
                result["applyError"] = "快照读取失败，未发送任何写请求"
            elif not plan.get("canApply"):
                result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            else:
                guard_step(args.task, plan["guardSurface"])
                apply_raw = client.eval(build_apply_js(plan, args.wait_ms, args.throttle_ms))
                apply_result = evaluate_apply(plan, apply_raw)
                result["applyResult"] = apply_result
                result["writeAttempted"] = apply_result.get("writeAttempted", 0)
                result["writeOk"] = apply_result.get("writeOk", 0)
                result["ambiguousWrite"] = apply_result.get("ambiguousWrite", 0)
                result["ambiguousConfirmedWrite"] = apply_result.get("ambiguousConfirmedWrite", 0)
                result["ambiguousPendingWrite"] = apply_result.get("ambiguousPendingWrite", 0)
                result["writeUncertain"] = apply_result.get("writeUncertain", False)
                result["verifiedByReadback"] = apply_result.get("verifiedByReadback", False)
                result["warnings"] = apply_result.get("warnings") or []
                result["ok"] = bool(apply_result.get("ok"))
                if not result["ok"]:
                    exit_code = 2
            if "ok" not in result:
                result["ok"] = False
                exit_code = 2
            # 无论是否写入，都补充一次完整只读回读供后续核验
            after = client.eval(read_js)
            result["after"] = {
                "ok": after.get("ok"), "errors": after.get("errors") or [],
                "readAt": after.get("readAt"), "balances": after.get("balances") or {},
                "inventory": after.get("inventory") or {},
                "inventoryNonZero": {k: v for k, v in (after.get("inventory") or {}).items() if int(v or 0) > 0},
                "carnival": after.get("carnival") or {}, "tabs": tab_overview(after),
            }
        elif snapshot.get("ok") is not True:
            result["ok"] = False
            exit_code = 2
        else:
            result["ok"] = True

    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    print(json.dumps({
        "out": out_path, "ok": result.get("ok"), "tab": args.tab,
        "canApply": plan.get("canApply"), "errors": plan.get("errors") or [],
        "target": plan.get("targetName"), "targetId": plan.get("targetId"),
        "guardChoice": plan.get("guardChoice"), "payloadTemplate": plan.get("payloadTemplate"),
        "applyResult": result.get("applyResult"),
    }, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
