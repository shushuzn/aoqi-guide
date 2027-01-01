#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星神猎取（猎星）接口包装：默认只读预览，--apply 才发送猎取请求。

官方 H5 客户端（`stargodv3` / `StarGodItemService` 所在的星神猎取页）：
- 状态只读：`2_4_A`，返回 `sgms`（5 个境界可用位，2 进制低位起）、`iad`（自动融合）、`sgsd`；
- 单次猎取：`2_4_B`，payload `{mi: 境界序号(1..5), c: changeSetId}`；
  境界消耗见 `GENERATOR_DEFINES`：天之/空之/幻之/光之/神之 = 150/200/300/400/800 金币；
- 50 连猎：`2_4_N`，payload `{c: changeSetId, mi: 倍数}`，倍数 `1/10/25`
  （`MULTIPLE_CONTAINS`），消耗与获得均按 `50 × 倍数` 放大，按当前最高可用境界计金币；
- 神之境界五连猎：`2_4_T`，payload `{ht: 2, c: changeSetId}`（金币 80000；不实现钻石入口）。

金币消耗前必须预览；`--apply` 需已通过 `aoqi-op-guard.py` 的 `kind:nurture` 任务契约与用户原话，
写前重读金币与境界可用性、写后轮询回读金币扣减并汇总奖励；结果只写仓库外。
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
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-stargod-hunt.json")
GUARD = os.path.join(HERE, "aoqi-op-guard.py")

READ_CMD = "2_4_A"
SINGLE_CMD = "2_4_B"
ONEKEY_CMD = "2_4_N"
COMBO_CMD = "2_4_T"
DAILY_TASK_CMD = "1008_20170623_dt_0"
DAILY_TASK_EXT = "TimelinessActExtension"
DAILY_TASK_HUNT_INDEX = 0  # 每日任务第 1 项「猎取星神」

# 官方 Sgsv3Config.GENERATOR_DEFINES / MULTIPLE_CONTAINS / GENERATE_COMBO_WITH_GOLD_COST
GENERATORS: list[dict[str, Any]] = [
    {"index": 0, "mi": 1, "name": "天之境界", "cost": 150},
    {"index": 1, "mi": 2, "name": "空之境界", "cost": 200},
    {"index": 2, "mi": 3, "name": "幻之境界", "cost": 300},
    {"index": 3, "mi": 4, "name": "光之境界", "cost": 400},
    {"index": 4, "mi": 5, "name": "神之境界", "cost": 800},
]
MULTIPLES = (1, 10, 25)
COMBO_COST = 80000
KINDS = ("single", "onekey", "combo")


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_stargod_hunt", path)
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


def generator_states(sgms: Any) -> list[dict[str, Any]]:
    """按官方 toBoolVector(sgms, 5, 2) 解析境界可用性；索引 0 与客户端一致恒可用。"""
    try:
        mask = max(0, int(sgms or 0))
    except (TypeError, ValueError):
        mask = 0
    out = []
    for g in GENERATORS:
        bit = bool((mask >> g["index"]) & 1)
        out.append({
            "index": g["index"], "mi": g["mi"], "name": g["name"], "cost": g["cost"],
            "bit": bit, "available": g["index"] == 0 or bit,
        })
    return out


def highest_available(states: list[dict[str, Any]]) -> dict[str, Any] | None:
    avail = [g for g in states if g.get("available")]
    return avail[-1] if avail else None


def build_plan(snapshot: dict[str, Any], kind: str | None, generator: int | None = None,
               multiple: int = 1) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "kind": kind, "canApply": False, "errors": [], "warnings": [],
        "payloadTemplate": None, "guardSurface": "猎星",
    }
    errors: list[str] = plan["errors"]
    if not snapshot or snapshot.get("ok") is not True:
        errors.append("快照读取失败：" + "；".join((snapshot or {}).get("errors") or ["未知错误"]))
        return plan
    if not kind:
        return plan
    if kind not in KINDS:
        errors.append(f"未知猎星类型：{kind}")
        return plan
    states = generator_states((snapshot.get("starGod") or {}).get("sgms"))
    plan["generators"] = states
    top = highest_available(states)
    gold = int(snapshot.get("gold") or 0)
    plan["goldBefore"] = gold
    if not top:
        errors.append("没有可用猎星境界")
        return plan
    plan["highestAvailable"] = top

    if kind == "single":
        idx = top["index"] if generator is None else int(generator)
        match = next((g for g in states if g["index"] == idx), None)
        if not match:
            errors.append(f"境界序号无效：{idx}（应为 0..4）")
            return plan
        if not match["available"]:
            errors.append(f"境界尚未解锁：{match['name']}（索引 {idx}）")
            return plan
        cost = int(match["cost"])
        plan.update({
            "generator": match, "generatorIndex": idx, "rewardCount": 1,
            "cost": cost, "kindName": "单次猎取", "payloadTemplate": {
                "mi": match["mi"], "c": "<运行时生成>",
            },
        })
        plan["label"] = f"{match['name']} 单次猎取（消耗 {cost} 金币）"
    elif kind == "onekey":
        mult = int(multiple)
        if mult not in MULTIPLES:
            errors.append(f"50连猎倍数无效：{mult}（仅支持 {'/'.join(map(str, MULTIPLES))}）")
            return plan
        count = 50 * mult
        cost = int(top["cost"]) * count
        plan.update({
            "generator": top, "generatorIndex": top["index"], "multiple": mult,
            "rewardCount": count, "cost": cost, "kindName": "50连猎",
            "payloadTemplate": {"c": "<运行时生成>", "mi": mult},
        })
        plan["label"] = f"50连猎×{mult}（{top['name']}，{count} 抽，消耗 {cost} 金币）"
    else:  # combo
        cost = COMBO_COST
        plan.update({
            "generator": next(g for g in states if g["index"] == 4),
            "generatorIndex": 4, "rewardCount": 5, "cost": cost,
            "kindName": "神之境界五连猎", "payloadTemplate": {"ht": 2, "c": "<运行时生成>"},
        })
        plan["label"] = f"神之境界五连猎（消耗 {cost} 金币）"
    if not errors and gold < int(plan["cost"]):
        errors.append(f"金币不足：需要 {plan['cost']}，当前 {gold}")
    if not errors:
        if kind == "single":
            plan["guardSurface"] = f"猎星 {plan['generator']['name']}"
        elif kind == "onekey":
            plan["guardSurface"] = f"猎星 {plan['generator']['name']} 50连猎×{plan['multiple']}"
        else:
            plan["guardSurface"] = "猎星 神之境界五连猎"
    plan["canApply"] = not errors
    return plan


def parse_rewards(resp: Any, catalog: dict[str, Any], multiple: int = 1) -> dict[str, Any]:
    """解析猎取回包中的 pisa/pisan/exp，并关联星神名称（保留原始数组）。"""
    resp = resp if isinstance(resp, dict) else {}
    ids = resp.get("pisa") if isinstance(resp.get("pisa"), list) else []
    qtys = resp.get("pisan") if isinstance(resp.get("pisan"), list) else []
    exp = resp.get("exp")
    items: list[dict[str, Any]] = []
    for i, raw_id in enumerate(ids):
        try:
            did = int(raw_id)
        except (TypeError, ValueError):
            continue
        entry = catalog.get(str(did)) if isinstance(catalog, dict) else None
        qty = 1
        if i < len(qtys):
            try:
                qty = int(qtys[i])
            except (TypeError, ValueError):
                qty = 1
        if qty <= 0:
            qty = 1
        items.append({
            "id": did,
            "name": str((entry or {}).get("name") or ""),
            "quality": int((entry or {}).get("quality") or 0),
            "quantity": qty * max(1, int(multiple or 1)),
        })
    return {
        "pisa": ids, "pisan": qtys, "exp": exp,
        "expQuantity": (int(exp) * max(1, int(multiple or 1))) if isinstance(exp, (int, float)) else exp,
        "items": items,
    }


def build_read_js(wait_ms: int = 8000) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms))}
    js = WRITE_UTILS.inject_write_resp_classifier(READ_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, separators=(",", ":")))


def build_apply_js(plan: dict[str, Any], wait_ms: int = 8000, throttle_ms: int = 1200) -> str:
    kind = plan["kind"]
    cmd = {"single": SINGLE_CMD, "onekey": ONEKEY_CMD, "combo": COMBO_CMD}[kind]
    if kind == "single":
        payload = {"mi": int(plan["generator"]["mi"]), "c": "<ci>"}
    elif kind == "onekey":
        payload = {"c": "<ci>", "mi": int(plan["multiple"])}
    else:
        payload = {"ht": 2, "c": "<ci>"}
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "kind": kind, "cmd": cmd, "payload": payload,
        "cost": int(plan.get("cost") or 0),
        "generatorIndex": int(plan.get("generatorIndex") or 0),
        "multiple": int(plan.get("multiple") or 1),
    }
    js = WRITE_UTILS.inject_write_resp_classifier(APPLY_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def evaluate_apply(plan: dict[str, Any], raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    errors: list[str] = [str(x) for x in (raw.get("errors") or []) if str(x)]
    result: dict[str, Any] = {
        "ok": False, "applied": False, "plan": plan, "sent": bool(raw.get("sent")),
        "payload": raw.get("payload"), "response": raw.get("resp"),
        "before": raw.get("before"), "after": raw.get("after"),
        "rewards": parse_rewards(raw.get("resp"), (raw.get("catalog") or {}), int(plan.get("multiple") or 1)),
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
    cost = int(plan.get("cost") or 0)
    if not after or after.get("ok") is not True:
        verify_errors.append("写后回读失败")
    else:
        gold_before = int(before.get("gold") or 0)
        gold_after = int(after.get("gold") or 0)
        gold_delta = gold_after - gold_before
        deltas["gold"] = gold_delta
        if gold_delta != -cost:
            verify_errors.append(f"金币扣减不符：期望 -{cost}，实际 {gold_delta:+d}（{gold_before} → {gold_after}）")
        before_inv = before.get("inventory") if isinstance(before.get("inventory"), dict) else {}
        after_inv = after.get("inventory") if isinstance(after.get("inventory"), dict) else {}
        reward_ids = [str(it["id"]) for it in result["rewards"]["items"]]
        inv_changed = before_inv != after_inv
        reward_ids_changed = any(int(after_inv.get(k) or 0) != int(before_inv.get(k) or 0) for k in reward_ids if k)
        if not inv_changed and not reward_ids_changed and not result["rewards"]["items"]:
            verify_errors.append("写后未观察到星神库存或回包奖励变化")
        deltas["inventoryChanged"] = inv_changed
        if isinstance(before.get("dailyTask"), dict) and isinstance(after.get("dailyTask"), dict):
            bt = before["dailyTask"].get("ti") or []
            at = after["dailyTask"].get("ti") or []
            if len(bt) > DAILY_TASK_HUNT_INDEX and len(at) > DAILY_TASK_HUNT_INDEX:
                deltas["dailyHuntTask"] = [bt[DAILY_TASK_HUNT_INDEX], at[DAILY_TASK_HUNT_INDEX]]
    result["verify"] = {"verified": not verify_errors, "errors": verify_errors, "deltas": deltas}
    errors.extend(verify_errors)
    definite_fail = bool(status.get("definiteFail"))
    verified = not verify_errors
    result["applied"] = bool(raw.get("sent"))
    result["ok"] = bool(verified and not definite_fail and (status.get("ok") or status.get("ambiguous")))
    if status.get("ambiguous") and verified:
        result["ambiguousConfirmedWrite"] = 1
    return WRITE_UTILS.finalize_write_result(result, action="请只读复核后重跑预览")


def guard_check(task_path: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "check", "--task", os.path.abspath(task_path)],
                          capture_output=True, text=True)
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
  const out = {ok: false, errors: [], gold: 0, diamond: 0, starGod: {}, inventory: {},
               inventoryNonZero: {}, catalog: {}, dailyTask: null, readAt: new Date().toISOString()};
  if (!A || !A.ServiceContainer || !A.SocketClient) { out.errors.push('AQLib unavailable'); return out; }
  const sock = A.SocketClient.instance;
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const xt = (cmd, payload, ext) => new Promise((resolve) => {
    let done = false; let t = null;
    const on = (e) => { if (done) return; done = true; clearTimeout(t); try { sock.removeEventListener(cmd, on); } catch (_) {} resolve((e && e.params) ? e.params : (e || {})); };
    t = setTimeout(() => { if (done) return; done = true; try { sock.removeEventListener(cmd, on); } catch (_) {} resolve({__timeout: true, cmd: cmd}); }, cfg.waitMs);
    try {
      if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(ext || A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) { if (done) return; done = true; clearTimeout(t); resolve({__error: (e && e.message) || String(e), cmd: cmd}); }
  });
  try {
    const ms = A.ServiceContainer.getService('MoneyService');
    out.gold = n(ms && ms.getMoneyByMoneytpye(A.MoneyType.NORMAL_JIN_BI));
    out.diamond = n(ms && ms.getMoneyByMoneytpye(A.MoneyType.DIAMOND));
  } catch (e) { out.errors.push('money: ' + ((e && e.message) || e)); }
  const sgs = safe(() => A.ServiceContainer.getService('StarGodItemService'));
  if (sgs) {
    const mats = safe(() => sgs.getMaterialsMap()) || {};
    for (const k of Object.keys(mats)) {
      const it = mats[k]; if (!it) continue;
      const id = n(it.id || k);
      out.catalog[String(id)] = {id: id, name: String(it.name || ''), quality: n(it.quality)};
      const q = safe(() => n(sgs.getMyItemQuantityById(id)));
      if (q !== null) out.inventory[String(id)] = q;
    }
    out.inventoryNonZero = Object.fromEntries(Object.entries(out.inventory).filter(([, v]) => v > 0));
  } else { out.errors.push('StarGodItemService unavailable'); }
  const sg = await xt('2_4_A', {});
  out.starGod = sg;
  const sgOk = !!(sg && !sg.__timeout && !sg.__error
    && (sg['$'] === undefined || isNonFatalDollar(sg['$']))
    && (sg.r === undefined || Number(sg.r) === 1) && sg.sgms !== undefined);
  if (!sgOk) {
    out.errors.push('2_4_A 读取失败');
  }
  const dt = await xt('1008_20170623_dt_0', null, 'TimelinessActExtension');
  out.dailyTask = (dt && dt.__timeout) ? null : dt;
  out.ok = out.errors.length === 0;
  return out;
})()
"""

APPLY_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, sent: false, errors: [], payload: null, resp: null, before: null, after: null,
               catalog: {}, writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, at: new Date().toISOString()};
  if (!A || !A.ServiceContainer || !A.SocketClient) { out.errors.push('AQLib unavailable'); return out; }
  const sock = A.SocketClient.instance;
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  const safe = (fn) => { try { return fn(); } catch (e) { return null; } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const xt = (cmd, payload, ext) => new Promise((resolve) => {
    let done = false; let t = null;
    const on = (e) => { if (done) return; done = true; clearTimeout(t); try { sock.removeEventListener(cmd, on); } catch (_) {} resolve((e && e.params) ? e.params : (e || {})); };
    t = setTimeout(() => { if (done) return; done = true; try { sock.removeEventListener(cmd, on); } catch (_) {} resolve({__timeout: true, cmd: cmd}); }, cfg.waitMs);
    try {
      if (!sock) throw new Error('SocketClient.instance unavailable');
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(ext || A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (e) { if (done) return; done = true; clearTimeout(t); resolve({__error: (e && e.message) || String(e), cmd: cmd}); }
  });
__WRITE_RESP_CLASSIFIER__
  const goldOf = () => n(safe(() => A.ServiceContainer.getService('MoneyService').getMoneyByMoneytpye(A.MoneyType.NORMAL_JIN_BI)));
  const sgs = safe(() => A.ServiceContainer.getService('StarGodItemService'));
  const readInv = () => {
    const inv = {};
    if (!sgs) return inv;
    const mats = safe(() => sgs.getMaterialsMap()) || {};
    for (const k of Object.keys(mats)) {
      const it = mats[k]; if (!it) continue;
      const id = n(it.id || k);
      const q = safe(() => n(sgs.getMyItemQuantityById(id)));
      if (q !== null) inv[String(id)] = q;
    }
    return inv;
  };
  const catalog = {};
  if (sgs) {
    const mats = safe(() => sgs.getMaterialsMap()) || {};
    for (const k of Object.keys(mats)) { const it = mats[k]; if (!it) continue; const id = n(it.id || k);
      out.catalog[String(id)] = {id: id, name: String(it.name || ''), quality: n(it.quality)}; }
  }
  const readState = async () => {
    const sg = await xt('2_4_A', {});
    const dt = await xt('1008_20170623_dt_0', null, 'TimelinessActExtension');
    const sgOk = !!(sg && !sg.__timeout && !sg.__error
      && (sg['$'] === undefined || isNonFatalDollar(sg['$']))
      && (sg.r === undefined || Number(sg.r) === 1) && sg.sgms !== undefined);
    return {ok: sgOk, gold: goldOf(), inventory: readInv(), starGod: sg,
            dailyTask: (dt && dt.__timeout) ? null : dt};
  };
  const before = await readState();
  if (!before.ok) { out.errors.push('写前状态回读失败'); return out; }
  out.before = before;
  const states = [];
  const mask = Math.max(0, n(before.starGod.sgms));
  for (let i = 0; i < 5; i++) states.push(i === 0 || ((mask >> i) & 1) === 1);
  if (cfg.kind === 'single' && !states[cfg.generatorIndex]) { out.errors.push('写前复核：所选境界未解锁'); return out; }
  if (before.gold < cfg.cost) { out.errors.push('写前复核：金币不足（需要 ' + cfg.cost + '，当前 ' + before.gold + '）'); return out; }
  const ci = safe(() => A.ActUtil.getNewChangeSetId());
  if (!ci) { out.errors.push('getNewChangeSetId 返回空'); return out; }
  const payload = Object.assign({}, cfg.payload, {c: ci});
  out.payload = payload;
  const resp = await xt(cfg.cmd, payload);
  out.sent = true; out.resp = resp; out.writeAttempted = 1;
  const st = classifyWriteResp(resp);
  if (st.ok) out.writeOk = 1;
  else if (st.ambiguous) out.ambiguousWrite = 1;
  if (st.definiteFail) out.errors.push('写请求失败：' + st.error);
  await sleep(cfg.throttleMs);
  let after = null;
  for (let i = 0; i < 5; i++) {
    after = await readState();
    if (after.ok && after.gold <= before.gold - cfg.cost) break;
    await sleep(700);
  }
  out.after = after;
  out.ok = out.errors.length === 0;
  return out;
})()
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="星神猎取（猎星）包装：默认只读预览，--apply 才发送猎取请求")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--kind", choices=list(KINDS), help="猎星类型：single=单次 / onekey=50连猎 / combo=神之境界五连猎")
    ap.add_argument("--generator", type=int, help="单次猎取的境界索引 0..4（默认当前最高可用境界）")
    ap.add_argument("--multiple", type=int, default=1, help="50连猎倍数：1/10/25（默认 1）")
    ap.add_argument("--apply", action="store_true", help="实际发送猎取写请求；不传时只读预览")
    ap.add_argument("--task", help="--apply 必填：已批准任务契约路径（仓库外，kind=nurture）")
    ap.add_argument("--user-said", help="--apply 必填：用户明确指令原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1200, help="写后首次回读前等待毫秒数（默认 1200）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(os.path.abspath(args.out))
    except ValueError as e:
        raise SystemExit(str(e))
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said（用户明确指令原话）")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        guard_check(args.task)
        if not args.kind:
            raise SystemExit("--apply 必须提供 --kind")

    api = load_module("aoqi_api_for_stargod_hunt", "aoqi-api.py")
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    result: dict[str, Any] = {
        "schema": "aoqi-stargod-hunt/1", "collectedAt": now_iso(), "applied": bool(args.apply),
        "userSaid": args.user_said if args.apply else None,
        "requested": {"kind": args.kind, "generator": args.generator, "multiple": args.multiple},
    }
    exit_code = 0
    with client:
        read_js = build_read_js(args.wait_ms)
        snapshot = client.eval(read_js)
        sg = snapshot.get("starGod") if isinstance(snapshot.get("starGod"), dict) else {}
        states = generator_states(sg.get("sgms"))
        result["snapshot"] = {
            "ok": snapshot.get("ok"), "errors": snapshot.get("errors") or [], "readAt": snapshot.get("readAt"),
            "gold": snapshot.get("gold"), "diamond": snapshot.get("diamond"),
            "starGod": sg, "generators": states, "highestAvailable": highest_available(states),
            "inventoryNonZero": snapshot.get("inventoryNonZero") or {},
            "catalog": snapshot.get("catalog") or {},
            "dailyTask": snapshot.get("dailyTask"),
            "dailyHuntProgress": ((snapshot.get("dailyTask") or {}).get("ti") or [None])[DAILY_TASK_HUNT_INDEX]
            if isinstance(snapshot.get("dailyTask"), dict) else None,
        }
        plan = build_plan(snapshot, args.kind, args.generator, args.multiple)
        result["plan"] = plan

        if args.apply:
            if snapshot.get("ok") is not True:
                result["applyError"] = "快照读取失败，未发送任何写请求"
            elif not plan.get("canApply"):
                result["applyError"] = "计划不可执行（存在错误或阻断项），未发送任何写请求"
            else:
                guard_step(args.task, plan["guardSurface"])
                apply_raw = client.eval(build_apply_js(plan, args.wait_ms, args.throttle_ms))
                apply_result = evaluate_apply(plan, apply_raw)
                result["applyResult"] = apply_result
                for key in ("writeAttempted", "writeOk", "ambiguousWrite", "ambiguousConfirmedWrite",
                            "ambiguousPendingWrite", "writeUncertain", "verifiedByReadback"):
                    result[key] = apply_result.get(key)
                result["warnings"] = apply_result.get("warnings") or []
                result["ok"] = bool(apply_result.get("ok"))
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
        "out": out_path, "ok": result.get("ok"), "kind": args.kind,
        "canApply": plan.get("canApply"), "label": plan.get("label"),
        "cost": plan.get("cost"), "errors": plan.get("errors") or [],
        "gold": snapshot.get("gold"), "highestAvailable": highest_available(states),
        "dailyHuntProgress": result["snapshot"].get("dailyHuntProgress"),
        "applyResult": result.get("applyResult"),
    }, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
