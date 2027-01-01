#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兑换中心 page7 源兽 / page8 元魂 / page9 精华商店接口包装（默认只读预览）。

官方实现（exchangecenter.js）：
- 只读：`1008_20240301_shop_0`，payload `{ai: <serverId>}`；
- 写入：`1008_20240301_shop_1`，payload `{bi: <itemId>, ci, n: <qty>, ai: <serverId>}`。
  bi 是页签内的商品 id；每个页签有独立 serverId（ai）。
- 限购计数位于回包 `b<itemId>` 内：总限 `tet<itemId>`、年限 `yet<itemId>`、
  季限 `nset<itemId>`、周限 `wet<itemId>`、日限 `det<itemId>`、月限 `nmet<itemId>`。
- 价格与奖励以官方配置快照 `scripts/data/exchangecenter-shop.json` 为准。

安全门禁：默认只读；`--apply` 必须提供已批准 `kind:select` 任务契约与用户确认原话，
逐项写前重读限购/余额、写后轮询回读余额扣减、限购计数增加、目标数量增加；结果只写仓库外。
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
DATA = os.path.join(HERE, "data", "exchangecenter-shop.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-exchangecenter-shop.json")
GUARD = os.path.join(HERE, "aoqi-op-guard.py")

READ_CMD = "1008_20240301_shop_0"
EXCHANGE_CMD = "1008_20240301_shop_1"
LIMIT_FIELDS = {
    1: "det", 2: "wet", 3: "tet", 4: "met", 5: "set", 6: "yet", 7: "nmet", 8: "nset",
}
LIMIT_LABELS = {
    1: "日限", 2: "周限", 3: "总限", 4: "每4周限", 5: "每12周限",
    6: "年限", 7: "月限", 8: "季限",
}
PAGE_CURRENCY = {7: (4, 1359, "源兽碎片"), 8: (4, 1389, "元魂觉醒碎片"), 9: (4, 2077, "聚星结晶")}
PAGE_NAMES = {7: "源兽", 8: "元魂", 9: "精华"}


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402


def load_module(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_catalog(path: str = DATA) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        raise ValueError("兑换中心配置格式错误")
    return doc


def _material_key(text: Any) -> tuple[int, int, int]:
    parts = str(text or "").split(":")
    if len(parts) != 3:
        raise ValueError(f"材料格式错误：{text!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def _is_active(item: dict[str, Any], today: dt.date | None = None) -> bool:
    today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    try:
        start = dt.date(*map(int, str(item.get("start") or "").split("-")))
        end = dt.date(*map(int, str(item.get("end") or "").split("-")))
    except Exception:
        return False
    return start <= today <= end


def catalog_tabs(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    tabs: dict[str, dict[str, Any]] = {}
    for pg, page in (catalog.get("pages") or {}).items():
        for tab in page.get("tabs") or []:
            key = f"{pg}:{tab['key']}"
            tabs[key] = {
                "key": key, "page": int(pg), "tab": tab["key"], "serverId": int(tab["serverId"]),
                "name": tab["name"],
            }
    return tabs


def catalog_items(catalog: dict[str, Any]) -> dict[tuple[int, str, int], dict[str, Any]]:
    out: dict[tuple[int, str, int], dict[str, Any]] = {}
    for item in catalog.get("items") or []:
        out[(int(item["page"]), str(item["tab"]), int(item["itemId"]))] = item
    return out


def item_reward(item: dict[str, Any]) -> tuple[int, int, int]:
    return _material_key(item["reward"])


def item_cost(item: dict[str, Any]) -> tuple[int, int, int]:
    return _material_key(item["cost"])


def parse_used(raw: Any, item: dict[str, Any]) -> int:
    """解析单个商品当前对应周期已兑换次数（回包 b<id> 内字段）。"""
    if not isinstance(raw, dict):
        return 0
    lt = int(item.get("limitType") or 0)
    if lt not in LIMIT_FIELDS:
        return 0
    iid = int(item["itemId"])
    field = f"{LIMIT_FIELDS[lt]}{iid}"
    box = raw.get(f"b{iid}") if isinstance(raw.get(f"b{iid}"), dict) else {}
    value = box.get(field, raw.get(field, 0))
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def item_state(snapshot: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    tabs = snapshot.get("tabs") if isinstance(snapshot.get("tabs"), dict) else {}
    tab_key = f"{item['page']}:{item['tab']}"
    raw = ((tabs.get(tab_key) or {}).get("raw")) if isinstance(tabs.get(tab_key), dict) else None
    limit = int(item.get("limit") or 0)
    used = parse_used(raw, item)
    inventory = snapshot.get("inventory") if isinstance(snapshot.get("inventory"), dict) else {}
    _, rid, rqty = item_reward(item)
    return {
        "page": int(item["page"]), "tab": item["tab"], "tabName": item.get("tabName") or "",
        "serverId": int(item["serverId"]), "itemId": int(item["itemId"]), "name": item["name"],
        "cost": item["cost"], "reward": item["reward"], "limitType": item.get("limitType") or 0,
        "limit": limit, "limitLabel": LIMIT_LABELS.get(int(item.get("limitType") or 0), "不限购"),
        "used": used, "remaining": max(0, limit - used) if limit > 0 else None,
        "active": _is_active(item),
        "targetStock": int(inventory.get(f"{item_reward(item)[0]}:{rid}") or 0),
        "rewardQtyEach": rqty,
    }


def page_overview(snapshot: dict[str, Any], catalog: dict[str, Any], page: int | None = None,
                  active_only: bool = True) -> list[dict[str, Any]]:
    rows = []
    for item in catalog.get("items") or []:
        if page is not None and int(item["page"]) != int(page):
            continue
        if active_only and not _is_active(item):
            continue
        rows.append(item_state(snapshot, item))
    return rows


def currency_of_page(page: int) -> tuple[int, int, str]:
    return PAGE_CURRENCY[int(page)]


def balance_of(snapshot: dict[str, Any], currency: tuple[int, int, str]) -> int:
    t, mid, _ = currency
    inv = snapshot.get("inventory") if isinstance(snapshot.get("inventory"), dict) else {}
    return int(inv.get(f"{t}:{mid}") or 0)


def parse_buy_arg(text: str) -> dict[str, Any]:
    parts = str(text or "").strip().split(":")
    if len(parts) != 4:
        raise ValueError(f"--buy 格式应为 page:tab:itemId:qty，实际 {text!r}")
    try:
        return {"page": int(parts[0]), "tab": parts[1], "itemId": int(parts[2]), "qty": int(parts[3])}
    except ValueError as exc:
        raise ValueError(f"--buy 格式应为 page:tab:itemId:qty，实际 {text!r}") from exc


def load_buy_specs(args: argparse.Namespace) -> list[dict[str, Any]]:
    buys: list[dict[str, Any]] = []
    if getattr(args, "plan_file", None):
        path = WRITE_UTILS.assert_outside_repo(os.path.abspath(args.plan_file))
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        raw = doc.get("buys") if isinstance(doc, dict) else doc
        if not isinstance(raw, list):
            raise ValueError("plan-file 必须是 buys 数组或包含 buys 的 JSON 对象")
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("plan-file buys 每项必须是对象")
            buys.append({
                "page": int(item.get("page") or 0), "tab": str(item.get("tab") or ""),
                "itemId": int(item.get("itemId") or 0), "qty": int(item.get("qty") or 0),
            })
    for text in getattr(args, "buy", None) or []:
        buys.append(parse_buy_arg(text))
    return buys


def build_plan(snapshot: dict[str, Any], catalog: dict[str, Any],
               buys: list[dict[str, Any]]) -> dict[str, Any]:
    """构造整批兑换计划：统一校验限购、余额、配置、奖励类型与日期。"""
    plan: dict[str, Any] = {
        "canApply": False, "errors": [], "warnings": [], "buys": [], "totals": {},
    }
    errors: list[str] = plan["errors"]
    if not snapshot or snapshot.get("ok") is not True:
        errors.append("快照读取失败：" + "；".join((snapshot or {}).get("errors") or ["未知错误"]))
        return plan
    if not buys:
        errors.append("未指定兑换项；使用 --buy page:tab:itemId:qty 或 --plan-file <仓库外 JSON>")
        return plan
    items = catalog_items(catalog)
    tabs = catalog_tabs(catalog)
    balances: dict[str, int] = {}
    spends: dict[str, int] = {}
    checked: list[dict[str, Any]] = []
    seen: set[tuple[int, str, int]] = set()
    for idx, buy in enumerate(buys, 1):
        page, tab, iid, qty = int(buy["page"]), str(buy["tab"]), int(buy["itemId"]), int(buy["qty"])
        key = (page, tab, iid)
        if key in seen:
            errors.append(f"第 {idx} 项重复：{page}:{tab}:{iid}")
            continue
        seen.add(key)
        item = items.get(key)
        if not item:
            errors.append(f"第 {idx} 项商品不存在：{page}:{tab}:{iid}")
            continue
        if not _is_active(item):
            errors.append(f"第 {idx} 项不在活动期：{item.get('name')}（{item.get('start')}~{item.get('end')}）")
        if qty <= 0:
            errors.append(f"第 {idx} 项数量必须为正整数：{qty}")
            continue
        rt, rid, each = item_reward(item)
        if rt not in (4, 24):
            errors.append(f"第 {idx} 项为随机/非直接奖励（{item['reward']}），包装不直接兑换：{item['name']}")
        ct, cid, cqty = item_cost(item)
        cur = currency_of_page(page)
        if ct != cur[0] or cid != cur[1]:
            errors.append(f"第 {idx} 项价格币种与页面不符：{item['cost']} != {cur[0]}:{cur[1]}")
        bal = balance_of(snapshot, cur)
        cur_key = f"{ct}:{cid}"
        balances[cur_key] = bal
        spends[cur_key] = spends.get(cur_key, 0) + cqty * qty
        state = {
            "key": f"{page}:{tab}:{iid}", "page": page, "tab": tab, "tabName": tabs.get(f"{page}:{tab}", {}).get("name") or item.get("tabName") or "",
            "serverId": int(item["serverId"]), "itemId": iid, "name": item["name"],
            "qty": qty, "cost": item["cost"], "reward": item["reward"], "rewardType": rt,
            "rewardId": rid, "rewardQtyEach": each, "costType": ct, "costId": cid,
            "costUnit": cqty, "costTotal": cqty * qty,
            "limitType": int(item.get("limitType") or 0), "limit": int(item.get("limit") or 0),
            "limitLabel": LIMIT_LABELS.get(int(item.get("limitType") or 0), "不限购"),
        }
        state["usedBefore"] = parse_used(((snapshot.get("tabs") or {}).get(f"{page}:{tab}") or {}).get("raw"), item)
        if state["limit"] > 0:
            rem = max(0, state["limit"] - state["usedBefore"])
            state["remainingBefore"] = rem
            if qty > rem:
                errors.append(
                    f"第 {idx} 项超过限购：{state['tabName']} {state['name']} 已兑换 {state['usedBefore']}，"
                    f"计划 +{qty}，上限 {state['limit']}（剩 {rem}）"
                )
        else:
            state["remainingBefore"] = None
        state["guardChoice"] = f"{state['tabName']} {state['name']}×{qty}"
        state["guardSurface"] = f"兑换中心 {state['guardChoice']}"
        state["payloadTemplate"] = {
            "bi": iid, "ci": "<运行时生成>", "n": qty, "ai": int(item["serverId"]),
        }
        checked.append(state)
    for cur_key, total in spends.items():
        t, mid = map(int, cur_key.split(":"))
        bal = balances.get(cur_key)
        if bal is None:
            bal = int(((snapshot.get("inventory") or {}).get(cur_key)) or 0)
            balances[cur_key] = bal
        if total > bal:
            errors.append(f"余额不足：{t}:{mid} 需要 {total}，当前 {bal}")
    plan["buys"] = checked
    plan["balances"] = balances
    plan["spends"] = spends
    plan["canApply"] = not errors
    return plan


def build_read_js(catalog: dict[str, Any], wait_ms: int = 8000) -> str:
    tabs = catalog_tabs(catalog)
    material_keys: set[tuple[int, int]] = set()
    for page in PAGE_CURRENCY.values():
        material_keys.add((page[0], page[1]))
    for item in catalog.get("items") or []:
        if not _is_active(item):
            continue
        for text in (item.get("cost"), item.get("reward")):
            try:
                t, mid, _ = _material_key(text)
            except Exception:
                continue
            if t in (4, 24):
                material_keys.add((t, mid))
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "readCmd": READ_CMD,
        "tabs": [{"key": k, "serverId": v["serverId"]} for k, v in tabs.items()],
        "materials": [{"type": t, "id": mid} for t, mid in sorted(material_keys)],
    }
    js = WRITE_UTILS.inject_write_resp_classifier(READ_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_apply_js(plan: dict[str, Any], wait_ms: int = 8000, throttle_ms: int = 1500) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "readCmd": READ_CMD, "exchangeCmd": EXCHANGE_CMD, "buy": plan,
    }
    js = WRITE_UTILS.inject_write_resp_classifier(APPLY_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def evaluate_apply(plan: dict[str, Any], raw: Any) -> dict[str, Any]:
    """把单项写请求 JS 结果归类为统一写统计，并按前后余额/限购/目标库存回读判定是否成功。"""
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
    qty = int(plan.get("qty") or 0)
    if not after or after.get("ok") is not True:
        verify_errors.append("写后回读失败")
    else:
        bal_delta = int(after.get("balance") or 0) - int(before.get("balance") or 0)
        deltas["balance"] = bal_delta
        if bal_delta != -int(plan.get("costTotal") or 0):
            verify_errors.append(
                f"余额未按计划扣减：{plan.get('cost')} 期望 -{plan.get('costTotal')}，实际 {bal_delta:+d}"
            )
        if int(plan.get("limit") or 0) > 0:
            used_delta = int(after.get("used") or 0) - int(before.get("used") or 0)
            deltas["used"] = used_delta
            if used_delta != qty:
                verify_errors.append(
                    f"限购计数未按计划增加：{before.get('used')} → {after.get('used')}（期望 +{qty}）"
                )
        target_delta = int(after.get("targetQty") or 0) - int(before.get("targetQty") or 0)
        deltas["target"] = target_delta
        expected_target = int(plan.get("rewardQtyEach") or 1) * qty
        if target_delta != expected_target:
            verify_errors.append(
                f"目标未按计划增加：{plan.get('name')}({plan.get('reward')}) 期望 +{expected_target}，实际 {target_delta:+d}"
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
  const out = {ok: false, errors: [], inventory: {}, tabs: {},
               readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer || !A.SocketClient) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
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
  const itemSvc = safe(() => SC.getService('ItemService'));
  const equipmentSvc = safe(() => SC.getService('Equipment4PetService'));
  const qtyOf = (t, id) => {
    if (Number(t) === 24 && equipmentSvc && typeof equipmentSvc.getAllEquipmentArr === 'function') {
      const arr = safe(() => equipmentSvc.getAllEquipmentArr()) || [];
      let count = 0;
      for (const it of arr) if (Number(it && it.defineId) === Number(id)) count += 1;
      return count;
    }
    const q = safe(() => itemSvc && itemSvc.getMyItemQuantityById(Number(id)));
    if (q !== null) return n(q);
    return n(safe(() => A.ActUtil.getMyMaterilaById(Number(t), Number(id))));
  };
  for (const m of cfg.materials) out.inventory[m.type + ':' + m.id] = qtyOf(m.type, m.id);
  for (const t of cfg.tabs) {
    const raw = await xt(cfg.readCmd, {ai: t.serverId});
    out.tabs[t.key] = {serverId: t.serverId, raw: raw};
    await sleep(200);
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
  const buy = cfg.buy;
  const out = {ok: false, sent: false, errors: [], payload: null, resp: null, before: null, after: null,
               writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, ambiguous: false, respError: null,
               at: new Date().toISOString()};
  if (!A || !A.ServiceContainer || !A.SocketClient) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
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
  const itemSvc = safe(() => SC.getService('ItemService'));
  const equipmentSvc = safe(() => SC.getService('Equipment4PetService'));
  const qtyOf = (t, id) => {
    if (Number(t) === 24 && equipmentSvc && typeof equipmentSvc.getAllEquipmentArr === 'function') {
      const arr = safe(() => equipmentSvc.getAllEquipmentArr()) || [];
      let count = 0;
      for (const it of arr) if (Number(it && it.defineId) === Number(id)) count += 1;
      return count;
    }
    const q = safe(() => itemSvc && itemSvc.getMyItemQuantityById(Number(id)));
    if (q !== null) return n(q);
    return n(safe(() => A.ActUtil.getMyMaterilaById(Number(t), Number(id))));
  };
  const fieldName = {1:'det',2:'wet',3:'tet',4:'met',5:'set',6:'yet',7:'nmet',8:'nset'}[Number(buy.limitType)];
  const stateUsed = (raw) => {
    if (!fieldName || Number(buy.limit) <= 0) return 0;
    const box = (raw && raw['b' + Number(buy.itemId)]) || {};
    const key = fieldName + Number(buy.itemId);
    const v = box[key] !== undefined ? box[key] : (raw && raw[key]);
    return n(v);
  };
  // 1) 写前重读：限购计数、余额、目标数量
  const raw0 = await xt(cfg.readCmd, {ai: Number(buy.serverId)});
  if (!readOk(raw0)) { out.errors.push('写前商店回读失败'); return out; }
  const used0 = stateUsed(raw0);
  if (Number(buy.limit) > 0 && used0 + Number(buy.qty) > Number(buy.limit)) {
    out.errors.push('写前限购复核失败：已兑换 ' + used0 + ' + ' + buy.qty + ' > ' + buy.limit);
    return out;
  }
  const balance0 = qtyOf(buy.costType, buy.costId);
  if (balance0 < Number(buy.costTotal)) {
    out.errors.push('写前余额不足：' + buy.cost + ' 需要 ' + buy.costTotal + '，当前 ' + balance0);
    return out;
  }
  const target0 = qtyOf(buy.rewardType, buy.rewardId);
  out.before = {used: used0, balance: balance0, targetQty: target0};
  // 2) 发送写请求（ci 每次实时生成）
  const ci = safe(() => A.ActUtil.getNewChangeSetId());
  if (!ci) { out.errors.push('getNewChangeSetId 返回空'); return out; }
  const payload = {bi: Number(buy.itemId), ci: ci, n: Number(buy.qty), ai: Number(buy.serverId)};
  out.payload = payload;
  const resp = await xt(cfg.exchangeCmd, payload);
  out.sent = true; out.resp = resp; out.writeAttempted = 1;
  const st = classifyWriteResp(resp);
  if (st.ok) out.writeOk = 1;
  else if (st.ambiguous) { out.ambiguousWrite = 1; out.ambiguous = true; out.respError = st.error; }
  if (st.definiteFail) out.errors.push('写请求失败：' + st.error);
  await sleep(cfg.throttleMs);
  // 3) 轮询回读：余额扣减、限购计数增加、目标增加
  let lastRaw = null; let lastBalance = balance0; let lastTarget = target0;
  const expectTarget = target0 + Number(buy.rewardQtyEach) * Number(buy.qty);
  const expectBalance = balance0 - Number(buy.costTotal);
  for (let i = 0; i < 5; i++) {
    lastRaw = await xt(cfg.readCmd, {ai: Number(buy.serverId)});
    lastBalance = qtyOf(buy.costType, buy.costId);
    lastTarget = qtyOf(buy.rewardType, buy.rewardId);
    const usedOk = Number(buy.limit) > 0 ? stateUsed(lastRaw) >= used0 + Number(buy.qty) : true;
    if (readOk(lastRaw) && usedOk && lastBalance <= expectBalance && lastTarget >= expectTarget) break;
    await sleep(700);
  }
  out.after = {ok: readOk(lastRaw), used: Number(buy.limit) > 0 ? stateUsed(lastRaw) : 0,
               balance: lastBalance, targetQty: lastTarget};
  out.ok = out.errors.length === 0;
  return out;
})()
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="兑换中心源兽/元魂/精华商店包装：默认只读预览，--apply 才写入")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--page", type=int, choices=[7, 8, 9], help="只读概览指定页面：7 源兽 / 8 元魂 / 9 精华")
    ap.add_argument("--buy", action="append", help="兑换项 page:tab:itemId:qty，可重复")
    ap.add_argument("--plan-file", help="仓库外 JSON 计划文件：buys 数组或 {buys:[...]}，每项含 page/tab/itemId/qty")
    ap.add_argument("--apply", action="store_true", help="实际发送兑换写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准的 kind:select 任务契约路径（仓库外）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确确认方案的原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1500, help="写后首次回读前等待毫秒数（默认 1500）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(os.path.abspath(args.out))
        catalog = load_catalog()
        buys = load_buy_specs(args)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确确认方案的原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task, args.user_said)

    api = load_module("aoqi_api_for_exchangecenter_shop", "aoqi-api.py")
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    result: dict[str, Any] = {
        "schema": "aoqi-exchangecenter-shop/1", "collectedAt": now_iso(),
        "applied": bool(args.apply), "userSaid": args.user_said if args.apply else None,
        "catalogSource": catalog.get("source"), "catalogRetrievedAt": catalog.get("retrievedAt"),
        "requested": {"page": args.page, "buys": buys},
    }
    exit_code = 0
    with client:
        read_js = build_read_js(catalog, args.wait_ms)
        snapshot = client.eval(read_js)
        result["snapshot"] = {
            "ok": snapshot.get("ok"), "errors": snapshot.get("errors") or [],
            "readAt": snapshot.get("readAt"),
            "inventory": snapshot.get("inventory") or {},
            "balances": {
                "source": int((snapshot.get("inventory") or {}).get("4:1359") or 0),
                "yuanhun": int((snapshot.get("inventory") or {}).get("4:1389") or 0),
                "essence": int((snapshot.get("inventory") or {}).get("4:2077") or 0),
            },
            "tabs": {
                key: {"serverId": val.get("serverId"), "raw": val.get("raw")}
                for key, val in (snapshot.get("tabs") or {}).items()
            },
        }
        if args.page or not buys:
            rows = page_overview(snapshot, catalog, page=args.page, active_only=True)
            result["overview"] = {"count": len(rows), "items": rows}
        if buys:
            plan = build_plan(snapshot, catalog, buys)
        else:
            plan = {
                "canApply": False, "errors": ["未指定 --buy/--plan-file；上方为只读概览"],
                "warnings": [], "buys": [], "totals": {},
            }
        result["plan"] = plan

        if args.apply:
            if not snapshot.get("ok"):
                result["applyError"] = "快照读取失败，未发送任何写请求"
            elif not plan.get("canApply"):
                result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            else:
                apply_results: list[dict[str, Any]] = []
                totals = {
                    "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
                    "ambiguousConfirmedWrite": 0, "ambiguousPendingWrite": 0,
                }
                all_ok = True
                for idx, buy in enumerate(plan["buys"], 1):
                    guard_step(args.task, buy["guardSurface"])
                    raw = client.eval(build_apply_js(buy, args.wait_ms, args.throttle_ms))
                    res = evaluate_apply(buy, raw)
                    apply_results.append({"index": idx, "buy": buy, "result": res})
                    for key in totals:
                        totals[key] += int(res.get(key) or 0)
                    if not res.get("ok"):
                        all_ok = False
                        result["applyError"] = (
                            f"第 {idx} 项兑换失败/待复核：{buy['tabName']} {buy['name']}×{buy['qty']}；"
                            "已停止后续写请求，请先只读核对"
                        )
                        break
                # 无论是否全部成功，都补充一次完整只读回读
                after = client.eval(read_js)
                result["after"] = {
                    "ok": after.get("ok"), "errors": after.get("errors") or [],
                    "readAt": after.get("readAt"),
                    "inventory": after.get("inventory") or {},
                    "balances": {
                        "source": int((after.get("inventory") or {}).get("4:1359") or 0),
                        "yuanhun": int((after.get("inventory") or {}).get("4:1389") or 0),
                        "essence": int((after.get("inventory") or {}).get("4:2077") or 0),
                    },
                    "tabs": {
                        key: {"serverId": val.get("serverId"), "raw": val.get("raw")}
                        for key, val in (after.get("tabs") or {}).items()
                    },
                }
                result["applyResults"] = apply_results
                result["summary"] = totals
                result["writeAttempted"] = totals["writeAttempted"]
                result["writeOk"] = totals["writeOk"]
                result["ambiguousWrite"] = totals["ambiguousWrite"]
                result["ambiguousConfirmedWrite"] = totals["ambiguousConfirmedWrite"]
                result["ambiguousPendingWrite"] = totals["ambiguousPendingWrite"]
                result["writeUncertain"] = totals["ambiguousPendingWrite"] > 0
                result["verifiedByReadback"] = bool(apply_results and all_ok)
                result["ok"] = bool(all_ok and len(apply_results) == len(plan["buys"]))
                result["warnings"] = [w for r in apply_results for w in (r["result"].get("warnings") or [])]
                if not result["ok"]:
                    exit_code = 2
            if "ok" not in result:
                result["ok"] = False
                exit_code = 2
        elif snapshot.get("ok") is not True:
            result["ok"] = False
            exit_code = 2
        else:
            result["ok"] = True

    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    print(json.dumps({
        "out": out_path, "ok": result.get("ok"), "canApply": plan.get("canApply"),
        "errors": plan.get("errors") or [], "balances": (result.get("snapshot") or {}).get("balances"),
        "buys": len(plan.get("buys") or []), "spends": plan.get("spends") or {},
        "writeAttempted": result.get("writeAttempted"), "writeOk": result.get("writeOk"),
        "applyError": result.get("applyError"),
        "guardChoices": [b.get("guardChoice") for b in (plan.get("buys") or [])],
    }, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
