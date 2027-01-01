#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精灵皮肤接口包装（ChangePetSkinService，PetSkinExtension `1020_*`）。

协议来源（H5 客户端 `ChangePetSkinService` / `Cpsv3Client` / `Cpsv3Controller`）：
- `1020_0`（payload null）返回 `gs` 数组：每项 `{g, tr, hg, hs}`，`g` 为配置皮肤组
  索引（1 基，客户端 `valueOfId(g)` 对应 `getAllPetSkins()[g-1]`），字段分别表示
  试用中、已拥有、已领取分享奖励；
- 客户端通过 `ChangePetSkinService.getSwitchSkinPetRaceIds(raceId, true)` 判断精灵
  可切换的 raceId（首项为本体 raceId，其余为同组皮肤 raceId），用皮肤配置的
  `price`、`tryingCardId`、`exchangingMaterial` 与 `ItemService.getMyItemQuantityById`
  校验购买/体验卡/兑换材料数量；
- 写命令：
  - `1020_1 {pi,si}` 切换已拥有/试用中的皮肤（`si` 为目标 raceId，可切回本体）；
  - `1020_3 {pi,si}` 使用体验卡试用皮肤；
  - `1020_0_0 {si}` 钻石购买皮肤（`si` 用皮肤组 canonical `raceId`）；
  - `1020_0_1 {si}` 皮肤币兑换皮肤（`si` 用皮肤组 canonical `raceId`）；
  - `1020_2 {si}` 领取皮肤分享奖励（`si` 用皮肤组 canonical `raceId`）。

行为：
- `--op info` 只读读取 `1020_0` 与皮肤配置/背包精灵，列出已拥有、试用中与已领分享
  奖励的皮肤及每个精灵可切换/可试用/可购买/可兑换的皮肤；
- `switch|try|buy|exchange|share` 默认只读预览；写操作必须显式
  `--apply --user-said <用户原话>`，写前重读 `1020_0` 并重新生成计划，逐项校验
  精灵/皮肤组/拥有状态/余额/材料/钻石，写后重新读取 `1020_0` 并用 `2_1_R {pi}`
  回读当前皮肤，回读不一致或失败立即停止不重试；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_petskin", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-petskin.json")
GUARD = os.path.join(HERE, "aoqi-op-guard.py")


def guard_check_exchange(task_path: str, user_said: str) -> None:
    """皮肤币兑换必须先通过已确认方案与本次用户确认原话硬门禁。"""
    cmd = [sys.executable, GUARD, "check-exchange", "--task", os.path.abspath(task_path),
           "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("兑换确认门禁未通过：" + (proc.stderr or proc.stdout or "check-exchange failed").strip())


def guard_exchange_step(task_path: str, surface: str) -> None:
    cmd = [sys.executable, GUARD, "step", "--task", os.path.abspath(task_path), "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("兑换确认门禁未通过：" + (proc.stderr or proc.stdout or "step failed").strip())

SKIN_EXT = "PetSkinExtension"
PET_EXT = "PJXExtension"
CMD_INFO = "1020_0"
CMD_SWITCH = "1020_1"
CMD_SHARE = "1020_2"
CMD_TRY = "1020_3"
CMD_BUY = "1020_0_0"
CMD_EXCHANGE = "1020_0_1"
CMD_VIEW_SINGLE = "2_1_R"


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_petskin", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_read_js(wait_ms: int = 8000) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms))}
    js = WRITE_UTILS.inject_write_resp_classifier(r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
__WRITE_RESP_CLASSIFIER__
  const SC = A && A.ServiceContainer;
  if (!A || !SC) { resolve({ __error: 'AQLib ServiceContainer 未就绪' }); return; }
  const sock = A.SocketClient && A.SocketClient.instance;
  if (!sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  let pd, svc, dict;
  try { pd = SC.getService('PetDataService'); } catch (e) {}
  try { svc = SC.getService('ChangePetSkinService'); } catch (e) {}
  try { dict = SC.getService('PetDictionaryDataService'); } catch (e) {}
  if (svc && typeof svc.init === 'function') { try { svc.init(); } catch (e) {} }
  if (svc && typeof svc.loadConfig === 'function') { try { svc.loadConfig(); } catch (e) {} }
  if (!pd || typeof pd.getMyPets !== 'function') {
    resolve({ __error: 'PetDataService 未就绪' }); return;
  }
  if (!svc || typeof svc.getAllPetSkins !== 'function'
      || typeof svc.getSwitchSkinPetRaceIds !== 'function') {
    resolve({ __error: 'ChangePetSkinService 未就绪' }); return;
  }
  const cfg = __CONFIG__;
  let done = false;
  let timer = null;
  let on = null;
  const finish = (v) => {
    if (done) return;
    done = true;
    if (timer) clearTimeout(timer);
    if (on) { try { sock.removeEventListener('1020_0', on); } catch (e) {} }
    resolve(v);
  };
  const numOrNull = (v) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const flag = (v) => (v === true || v === 1) ? true : ((v === false || v === 0) ? false : null);
  const nameOf = (raceId) => {
    if (!dict || typeof dict.getDataItemByRaceId !== 'function') return '';
    try {
      const d = dict.getDataItemByRaceId(Number(raceId));
      if (!d) return '';
      return String(d.orgName || d._orgName || d.name || '');
    } catch (e) { return ''; }
  };

  function processInfo(resp) {
    try {
      if (!resp || typeof resp !== 'object') { finish({ __error: '1020_0 回包不是对象' }); return; }
      if (resp.$ !== undefined && resp.$ !== null && String(resp.$) !== ''
          && !isNonFatalDollar(resp.$)) {
        finish({ __error: '服务端异常 $=' + String(resp.$) }); return;
      }
      const rr = resp.r;
      if (rr !== undefined && rr !== null && String(rr) !== '' && String(rr) !== '0' && String(rr) !== '1') {
        finish({ __error: '读取皮肤信息失败 r=' + String(rr) }); return;
      }
      if (!Array.isArray(resp.gs)) { finish({ __error: '1020_0 回包缺少 gs 数组' }); return; }

      const account = [];
      for (const it of resp.gs) {
        const g = numOrNull(it && it.g);
        if (g === null || g <= 0 || Math.floor(g) !== g) {
          finish({ __error: '1020_0 回包 gs.g 无效：' + JSON.stringify(it) }); return;
        }
        account.push({
          g: g,
          owned: flag(it && it.hg),
          trying: flag(it && it.tr),
          shared: flag(it && it.hs),
        });
      }

      const allSkins = svc.getAllPetSkins() || [];
      const skins = [];
      const raceToGroup = {};
      const itemIds = new Set();
      for (let idx = 0; idx < allSkins.length; idx++) {
        const s = allSkins[idx];
        if (!s) { finish({ __error: '皮肤配置第 ' + (idx + 1) + ' 项为空' }); return; }
        const g = idx + 1;
        let canonical = null;
        try { canonical = numOrNull(s.raceId); } catch (e) {}
        let name = '';
        try { name = String(s.name || ''); } catch (e) {}
        let fusion = false;
        try { fusion = !!s.isFusionPoster(); } catch (e) {}
        let show = false;
        try { show = !!s.isShow(); } catch (e) {}
        let sale = false;
        try { sale = !!s.isSale(); } catch (e) {}
        let price = null;
        try { price = numOrNull(s.price); } catch (e) {}
        let tryingCardId = null;
        try { tryingCardId = numOrNull(s.tryingCardId); } catch (e) {}
        let exchange = null;
        let exchangeError = '';
        try {
          const m = s.exchangingMaterial;
          if (m) {
            let mname = '';
            try { mname = String(m.name || ''); } catch (e) {}
            exchange = {
              type: numOrNull(m.type), id: numOrNull(m.id),
              num: numOrNull(m.num), name: mname,
            };
          }
        } catch (e) {
          exchangeError = String((e && e.message) || e);
        }
        const rec = {
          g: g, raceId: canonical, name: name, fusion: fusion, show: show,
          sale: sale, price: price, tryingCardId: tryingCardId,
          exchange: exchange, exchangeError: exchangeError, raceIds: [],
        };
        const addRace = (rid) => {
          const r = Number(rid);
          if (!Number.isFinite(r) || r <= 0) return;
          if (!rec.raceIds.includes(r)) rec.raceIds.push(r);
          raceToGroup[String(r)] = g;
        };
        if (canonical !== null && canonical > 0) addRace(canonical);
        let available = [];
        try { available = s.availablePets || []; } catch (e) { available = []; }
        const needs = new Set();
        for (const ap of available) {
          if (ap) addRace(ap.raceId);
          if (ap && numOrNull(ap.raceIdNeed) > 0) needs.add(Number(ap.raceIdNeed));
        }
        for (const need of needs) {
          try {
            const arr = (typeof s.getXChangeableRaceIds === 'function')
              ? (s.getXChangeableRaceIds(need) || []) : [];
            for (let k = 1; k < arr.length; k++) addRace(arr[k]);
          } catch (e) {}
        }
        try {
          const cr = s.changeableRaceIds;
          if (Array.isArray(cr)) for (const rid of cr) addRace(rid);
        } catch (e) {}
        if (tryingCardId !== null && tryingCardId > 0) itemIds.add(tryingCardId);
        if (exchange && exchange.id !== null && exchange.id > 0) itemIds.add(exchange.id);
        skins.push(rec);
      }

      const itemQty = {};
      let itemSvc = null;
      try { itemSvc = SC.getService('ItemService'); } catch (e) {}
      for (const id of itemIds) {
        let q = null;
        if (itemSvc && typeof itemSvc.getMyItemQuantityById === 'function') {
          try { q = numOrNull(itemSvc.getMyItemQuantityById(id)); } catch (e) {}
        }
        itemQty[String(id)] = q;
      }
      let diamond = null;
      try {
        if (A.ActUtil && typeof A.ActUtil.getMyDiamond === 'function') {
          diamond = numOrNull(A.ActUtil.getMyDiamond());
        }
      } catch (e) {}
      if (diamond === null) {
        try {
          const ms = SC.getService('MoneyService');
          if (ms && typeof ms.getMoneyByMoneytpye === 'function') {
            const r = ms.getMoneyByMoneytpye(2);
            diamond = numOrNull(r && r.value !== undefined ? r.value : r);
          }
        } catch (e) {}
      }

      const list = pd.getMyPets(0, false) || [];
      const pets = [];
      for (const p of list) {
        const id = numOrNull(p && p.id);
        const raceId = numOrNull(p && p.raceId);
        if (id === null || id <= 0 || raceId === null || raceId <= 0) {
          finish({ __error: '背包装备精灵缺少 id/raceId：' + JSON.stringify(p) }); return;
        }
        let allowedRaw = [];
        try {
          allowedRaw = svc.getSwitchSkinPetRaceIds(raceId, true) || [];
        } catch (e) {
          finish({ __error: '读取皮肤可切换 raceId 失败：' + String((e && e.message) || e) }); return;
        }
        const allowed = [];
        for (const x of allowedRaw) {
          const rid = numOrNull(x);
          if (rid !== null && rid > 0 && !allowed.includes(rid)) allowed.push(rid);
        }
        let original = raceId;
        if (allowed.length) original = allowed[0];
        if (!allowed.includes(raceId)) allowed.unshift(raceId);
        if (!allowed.includes(original)) allowed.unshift(original);
        let baseName = '';
        try { baseName = String(p.nameAuto || p.name || ''); } catch (e) {}
        pets.push({
          id: id, raceId: raceId, name: nameOf(raceId) || baseName,
          baseName: baseName, customName: String(p.customName || ''),
          isRentPet: !!p.isRentPet,
          originalRaceId: original, allowedRaceIds: allowed,
        });
      }

      finish({
        ok: true, account: account, skins: skins, raceToGroup: raceToGroup,
        pets: pets, diamond: diamond, itemQty: itemQty,
      });
    } catch (err) {
      finish({ __error: String((err && err.message) || err) });
    }
  }

  const deadline = Date.now() + cfg.waitMs;
  const ready = () => {
    try { return Array.isArray(pd.getMyPets(0, false)); } catch (e) { return false; }
  };
  const start = () => {
    if (done) return;
    if (!ready()) {
      if (Date.now() >= deadline) { finish({ __error: 'PetDataService 精灵数据未就绪' }); return; }
      setTimeout(start, 200);
      return;
    }
    on = (e) => {
      if (done) return;
      const resp = (e && e.params) ? e.params : (e || {});
      processInfo(resp);
    };
    timer = setTimeout(() => finish({ __timeout: true, stage: '1020_0' }), cfg.waitMs);
    try {
      sock.addEventListener('1020_0', on);
      sock.sendXtMessage('PetSkinExtension', '1020_0', null);
    } catch (err) {
      finish({ __error: String((err && err.message) || err) });
    }
  };
  start();
}))()""")
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any] | None, wait_ms: int = 8000) -> str:
    cfg = {"ext": ext, "cmd": cmd, "payload": payload, "waitMs": max(1000, int(wait_ms))}
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = cfg.payload === null ? null : Object.assign({}, cfg.payload || {});
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(cfg.ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def build_view_js(pet_id: int, wait_ms: int = 8000) -> str:
    return build_xt_js(PET_EXT, CMD_VIEW_SINGLE, {"pi": int(pet_id)}, wait_ms)


def _as_int(value: Any) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        return int(value)
    except Exception:
        return None


def _as_flag(value: Any) -> bool | None:
    if value is True or value == 1:
        return True
    if value is False or value == 0:
        return False
    return None


def normalize_skin(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise RuntimeError(f"皮肤配置条目不是对象：{item!r}")
    g = _as_int(item.get("g"))
    if not g or g <= 0:
        raise RuntimeError(f"皮肤配置缺少 g：{item!r}")
    race_ids_raw = item.get("raceIds")
    if race_ids_raw is None:
        race_ids_raw = []
    if not isinstance(race_ids_raw, list):
        raise RuntimeError(f"皮肤 g={g} 的 raceIds 不是数组：{item!r}")
    race_ids: list[int] = []
    for raw in race_ids_raw:
        rid = _as_int(raw)
        if rid is not None and rid > 0 and rid not in race_ids:
            race_ids.append(rid)
    canonical = _as_int(item.get("raceId"))
    if canonical is not None and canonical > 0 and canonical not in race_ids:
        race_ids.append(canonical)
    ex_raw = item.get("exchange")
    exchange = None
    if isinstance(ex_raw, dict):
        exchange = {
            "type": _as_int(ex_raw.get("type")),
            "id": _as_int(ex_raw.get("id")),
            "num": _as_int(ex_raw.get("num")),
            "name": str(ex_raw.get("name") or ""),
        }
    return {
        "g": g,
        "raceId": canonical,
        "name": str(item.get("name") or ""),
        "fusion": bool(item.get("fusion")),
        "show": bool(item.get("show")),
        "sale": bool(item.get("sale")),
        "price": _as_int(item.get("price")),
        "tryingCardId": _as_int(item.get("tryingCardId")),
        "exchange": exchange,
        "exchangeError": str(item.get("exchangeError") or ""),
        "raceIds": race_ids,
    }


def normalize_option(rid: int, pet: dict[str, Any], state_raw: dict[str, Any],
                     state: dict[str, Any]) -> dict[str, Any]:
    original = int(pet["originalRaceId"])
    is_original = rid == original
    current = rid == int(pet["raceId"])
    if is_original:
        return {
            "raceId": rid,
            "name": pet.get("originalName") or pet.get("name") or "",
            "isOriginal": True,
            "isCurrent": current,
            "groupIndex": None,
            "owned": True,
            "trying": False,
            "shared": None,
            "fusion": False,
            "price": None,
            "tryingCardId": None,
            "exchange": None,
            "tryingCardQty": None,
            "diamondBalance": state.get("diamond"),
            "canSwitch": not current,
            "canTry": False,
            "canBuy": False,
            "canExchange": False,
            "canShare": False,
            "unknown": False,
        }

    race_to_group = state["raceToGroup"]
    g = race_to_group.get(rid)
    meta = state["skinsByGroup"].get(g) if g is not None else None
    if meta is None:
        return {
            "raceId": rid,
            "name": pet.get("allowedNames", {}).get(str(rid), ""),
            "isOriginal": False,
            "isCurrent": current,
            "groupIndex": g,
            "owned": None,
            "trying": None,
            "shared": None,
            "fusion": False,
            "price": None,
            "tryingCardId": None,
            "exchange": None,
            "tryingCardQty": None,
            "diamondBalance": state.get("diamond"),
            "canSwitch": False,
            "canTry": False,
            "canBuy": False,
            "canExchange": False,
            "canShare": False,
            "unknown": True,
        }

    acct = state["account"].get(int(g))
    if acct is None:
        owned: bool | None = False
        trying: bool | None = False
        shared: bool | None = False
        account_present = False
    else:
        owned = acct["owned"]
        trying = acct["trying"]
        shared = acct["shared"]
        account_present = True
    flags_known = owned is not None and trying is not None and shared is not None
    fusion = bool(meta["fusion"])
    tcid = meta["tryingCardId"]
    card_qty = None
    if tcid is not None and tcid > 0:
        card_qty = state["itemQty"].get(str(tcid))
    exchange = None
    if meta["exchange"]:
        exchange = dict(meta["exchange"])
        ex_id = exchange.get("id")
        exchange["balance"] = state["itemQty"].get(str(ex_id)) if ex_id else None
        exchange["affordable"] = (
            exchange.get("id") is not None
            and exchange.get("num") is not None
            and exchange.get("num") > 0
            and exchange.get("balance") is not None
            and exchange["balance"] >= exchange["num"]
        )
    price = meta["price"]
    diamond = state.get("diamond")
    can_switch = (not fusion) and flags_known and (owned is True or trying is True)
    can_try = (
        (not fusion) and flags_known and owned is False and trying is False
        and tcid is not None and tcid > 0 and card_qty is not None and card_qty > 0
    )
    can_buy = (
        (not fusion) and flags_known and owned is False and meta["sale"] is True
        and price is not None and price >= 0
        and diamond is not None and diamond >= price
    )
    can_exchange = (
        (not fusion) and flags_known and owned is False
        and exchange is not None and bool(exchange["affordable"])
    )
    can_share = (
        (not fusion) and flags_known and owned is True and shared is False
    )
    return {
        "raceId": rid,
        "name": meta["name"] or pet.get("allowedNames", {}).get(str(rid), ""),
        "isOriginal": False,
        "isCurrent": current,
        "groupIndex": g,
        "accountPresent": account_present,
        "owned": owned,
        "trying": trying,
        "shared": shared,
        "fusion": fusion,
        "sale": meta["sale"],
        "price": price,
        "tryingCardId": tcid,
        "exchange": exchange,
        "tryingCardQty": card_qty,
        "diamondBalance": diamond,
        "canSwitch": can_switch,
        "canTry": can_try,
        "canBuy": can_buy,
        "canExchange": can_exchange,
        "canShare": can_share,
        "unknown": False,
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        if isinstance(raw, dict):
            if raw.get("__timeout"):
                detail = f"读取皮肤信息超时（{raw.get('stage') or '1020_0'}）"
            else:
                detail = raw.get("__error") or raw.get("error") or repr(raw)
        else:
            detail = repr(raw)
        raise RuntimeError(f"读取皮肤状态失败：{detail}")
    skins_raw = raw.get("skins")
    if not isinstance(skins_raw, list):
        raise RuntimeError("皮肤配置列表不是数组")
    skins = [normalize_skin(x) for x in skins_raw]
    skins_by_group: dict[int, dict[str, Any]] = {}
    race_to_group: dict[int, int] = {}
    for meta in skins:
        g = int(meta["g"])
        if g in skins_by_group:
            raise RuntimeError(f"皮肤配置 g={g} 重复")
        skins_by_group[g] = meta
        for rid in meta["raceIds"]:
            race_to_group[int(rid)] = g
    raw_map = raw.get("raceToGroup")
    if isinstance(raw_map, dict):
        for key, value in raw_map.items():
            rid = _as_int(key)
            g = _as_int(value)
            if rid is not None and g is not None and g in skins_by_group:
                race_to_group[rid] = g

    account_raw = raw.get("account")
    if not isinstance(account_raw, list):
        raise RuntimeError("1020_0 account 不是数组")
    account: dict[int, dict[str, Any]] = {}
    for item in account_raw:
        if not isinstance(item, dict):
            continue
        g = _as_int(item.get("g"))
        if g is None or g <= 0:
            continue
        account[g] = {
            "g": g,
            "owned": _as_flag(item.get("owned")),
            "trying": _as_flag(item.get("trying")),
            "shared": _as_flag(item.get("shared")),
        }

    item_qty_raw = raw.get("itemQty")
    item_qty: dict[str, int | None] = {}
    if isinstance(item_qty_raw, dict):
        for key, value in item_qty_raw.items():
            item_qty[str(key)] = _as_int(value)
    diamond = _as_int(raw.get("diamond"))

    pets_raw = raw.get("pets")
    if not isinstance(pets_raw, list):
        raise RuntimeError("精灵列表不是数组")
    state_base = {
        "skins": skins,
        "skinsByGroup": skins_by_group,
        "raceToGroup": race_to_group,
        "account": account,
        "itemQty": item_qty,
        "diamond": diamond,
    }
    pets: list[dict[str, Any]] = []
    for item in pets_raw:
        if not isinstance(item, dict):
            raise RuntimeError(f"精灵条目不是对象：{item!r}")
        pet_id = _as_int(item.get("id"))
        race_id = _as_int(item.get("raceId"))
        if not pet_id or pet_id <= 0:
            raise RuntimeError(f"精灵缺少 id：{item!r}")
        if race_id is None or race_id <= 0:
            raise RuntimeError(f"精灵 id={pet_id} 缺少 raceId：{item!r}")
        allowed_raw = item.get("allowedRaceIds")
        allowed: list[int] = []
        if isinstance(allowed_raw, list):
            for x in allowed_raw:
                rid = _as_int(x)
                if rid is not None and rid > 0 and rid not in allowed:
                    allowed.append(rid)
        original = _as_int(item.get("originalRaceId"))
        if original is None or original <= 0:
            original = allowed[0] if allowed else race_id
        if original not in allowed:
            allowed.insert(0, original)
        if race_id not in allowed:
            allowed.insert(0, race_id)
        pet = {
            "id": pet_id,
            "raceId": race_id,
            "name": str(item.get("name") or item.get("baseName") or ""),
            "originalName": str(item.get("baseName") or item.get("name") or ""),
            "customName": str(item.get("customName") or ""),
            "isRentPet": bool(item.get("isRentPet")),
            "originalRaceId": original,
            "allowedRaceIds": allowed,
        }
        options = [normalize_option(rid, pet, raw, state_base) for rid in allowed]
        if not any(opt["raceId"] == race_id for opt in options):
            options.insert(0, normalize_option(race_id, pet, raw, state_base))
        pet["options"] = options
        pets.append(pet)
    state_base["pets"] = pets
    return state_base


def _pet_by_id(state: dict[str, Any], pet_id: int) -> dict[str, Any] | None:
    for pet in state.get("pets") or []:
        if int(pet["id"]) == int(pet_id):
            return pet
    return None


def _option_by_race(pet: dict[str, Any], race_id: int) -> dict[str, Any] | None:
    for opt in pet.get("options") or []:
        if int(opt["raceId"]) == int(race_id):
            return opt
    return None


def _group_flags(state: dict[str, Any], g: int) -> tuple[bool | None, bool | None, bool | None, bool]:
    acct = state["account"].get(int(g))
    if acct is None:
        return False, False, False, False
    return acct["owned"], acct["trying"], acct["shared"], True


def _skin_meta_by_race(state: dict[str, Any], race_id: int) -> tuple[int | None, dict[str, Any] | None]:
    g = state["raceToGroup"].get(int(race_id))
    if g is None:
        return None, None
    return g, state["skinsByGroup"].get(g)


def _canonical_race(meta: dict[str, Any], fallback: int) -> int:
    rid = _as_int(meta.get("raceId"))
    if rid is not None and rid > 0:
        return rid
    race_ids = meta.get("raceIds") or []
    if race_ids:
        return int(race_ids[0])
    return int(fallback)


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    skins_by_group = state["skinsByGroup"]
    owned: list[dict[str, Any]] = []
    trying: list[dict[str, Any]] = []
    shared: list[dict[str, Any]] = []
    for g in sorted(state["account"].keys()):
        acct = state["account"][g]
        meta = skins_by_group.get(g) or {}
        entry = {
            "groupIndex": g,
            "skinRaceId": meta.get("raceId"),
            "name": meta.get("name") or "",
        }
        if acct["owned"] is True:
            owned.append(entry)
        if acct["trying"] is True:
            trying.append(entry)
        if acct["shared"] is True:
            shared.append(entry)
    pet_entries: list[dict[str, Any]] = []
    for pet in state.get("pets") or []:
        non_original = [opt for opt in pet.get("options") or [] if not opt.get("isOriginal")]
        if not non_original:
            continue
        pet_entries.append({
            "id": pet["id"],
            "raceId": pet["raceId"],
            "name": pet["name"],
            "originalRaceId": pet["originalRaceId"],
            "isRentPet": pet["isRentPet"],
            "options": pet.get("options") or [],
        })
    return {
        "account": {
            "presentGroups": len(state["account"]),
            "ownedCount": len(owned),
            "tryingCount": len(trying),
            "sharedPrizeCount": len(shared),
            "ownedSkins": owned,
            "tryingSkins": trying,
            "sharedPrizeSkins": shared,
        },
        "petCount": len(state.get("pets") or []),
        "petsWithSkinCount": len(pet_entries),
        "pets": pet_entries,
        "diamond": state.get("diamond"),
        "itemQty": state.get("itemQty"),
        "skinGroupCount": len(state.get("skins") or []),
        "visibleSkinCount": sum(1 for s in state.get("skins") or [] if s.get("show") and not s.get("fusion")),
        "fusionPosterCount": sum(1 for s in state.get("skins") or [] if s.get("fusion")),
    }


def make_plan(op: str, state: dict[str, Any], pet_id: int | None = None,
              skin_race_id: int | None = None) -> dict[str, Any]:
    base = {"op": op, "allowed": False, "blockedReasons": [], "needsWrite": False,
            "petId": pet_id, "skinRaceId": skin_race_id, "request": None}
    if op == "info":
        base["allowed"] = True
        return base
    blocked: list[str] = []
    if op not in ("switch", "try", "buy", "exchange", "share"):
        raise ValueError(f"未知 op：{op}")
    if skin_race_id is None:
        blocked.append("缺少 --skin-race-id")
    elif skin_race_id <= 0:
        blocked.append("--skin-race-id 必须为正整数")

    if op in ("switch", "try"):
        pet = None
        if pet_id is None:
            blocked.append("缺少 --pet-id")
        elif pet_id <= 0:
            blocked.append("--pet-id 必须为正整数")
        else:
            pet = _pet_by_id(state, pet_id)
            if pet is None:
                blocked.append(f"背包中找不到精灵 id={pet_id}")
            elif pet["isRentPet"]:
                blocked.append(f"精灵 id={pet_id} 为租借精灵，不能操作皮肤")
        if pet is not None and skin_race_id is not None and skin_race_id > 0:
            opt = _option_by_race(pet, skin_race_id)
            if opt is None:
                allowed_ids = ",".join(str(x["raceId"]) for x in pet.get("options") or [])
                blocked.append(
                    f"目标皮肤 raceId={skin_race_id} 不适用于精灵 id={pet_id}（可选：{allowed_ids or '无'}）"
                )
            elif op == "switch":
                if opt.get("isCurrent"):
                    blocked.append(f"精灵 id={pet_id} 当前已是 raceId={skin_race_id}")
                elif opt.get("isOriginal"):
                    pass
                elif opt.get("unknown"):
                    blocked.append(f"目标皮肤 raceId={skin_race_id} 不在皮肤配置中")
                elif opt.get("fusion"):
                    blocked.append(f"目标皮肤 raceId={skin_race_id} 是合体海报，不能直接切换")
                elif opt.get("owned") is None or opt.get("trying") is None:
                    blocked.append(f"目标皮肤 raceId={skin_race_id} 拥有/试用状态未知")
                elif not (opt.get("owned") is True or opt.get("trying") is True):
                    blocked.append(f"未拥有且未在试用皮肤 raceId={skin_race_id}，不能切换")
            elif op == "try":
                if opt.get("isOriginal"):
                    blocked.append("本体形态无需使用体验卡")
                elif opt.get("unknown"):
                    blocked.append(f"目标皮肤 raceId={skin_race_id} 不在皮肤配置中")
                elif opt.get("fusion"):
                    blocked.append(f"目标皮肤 raceId={skin_race_id} 是合体海报，不能使用体验卡")
                elif opt.get("owned") is True:
                    blocked.append(f"皮肤 raceId={skin_race_id} 已拥有，不需要体验卡")
                elif opt.get("trying") is True:
                    blocked.append(f"皮肤 raceId={skin_race_id} 已在试用中")
                elif opt.get("owned") is None or opt.get("trying") is None:
                    blocked.append(f"目标皮肤 raceId={skin_race_id} 拥有/试用状态未知")
                elif opt.get("tryingCardId") is None or opt.get("tryingCardId") <= 0:
                    blocked.append(f"皮肤 raceId={skin_race_id} 不可使用体验卡")
                elif opt.get("tryingCardQty") is None:
                    blocked.append(f"体验卡库存未知（id={opt.get('tryingCardId')}）")
                elif opt.get("tryingCardQty") <= 0:
                    blocked.append(f"体验卡不足（id={opt.get('tryingCardId')}，库存 0）")
        if blocked:
            base["blockedReasons"] = blocked
            return base
        assert pet is not None and skin_race_id is not None
        opt = _option_by_race(pet, skin_race_id)
        assert opt is not None
        base.update({
            "allowed": True,
            "needsWrite": True,
            "petName": pet["name"],
            "raceIdBefore": pet["raceId"],
            "targetName": opt.get("name") or "",
            "isOriginal": bool(opt.get("isOriginal")),
            "target": opt,
            "targetRaceId": int(skin_race_id),
        })
        if op == "switch":
            base["request"] = {
                "type": "xt", "ext": SKIN_EXT, "cmd": CMD_SWITCH,
                "payload": {"pi": int(pet_id or 0), "si": int(skin_race_id)},
            }
        else:
            base["tryingCardId"] = opt.get("tryingCardId")
            base["tryingCardQtyBefore"] = opt.get("tryingCardQty")
            base["request"] = {
                "type": "xt", "ext": SKIN_EXT, "cmd": CMD_TRY,
                "payload": {"pi": int(pet_id or 0), "si": int(skin_race_id)},
            }
        return base

    assert skin_race_id is not None
    g, meta = _skin_meta_by_race(state, skin_race_id)
    if meta is None or g is None:
        blocked.append(f"皮肤 raceId={skin_race_id} 不在皮肤配置中")
        base["blockedReasons"] = blocked
        return base
    canonical = _canonical_race(meta, skin_race_id)
    owned, trying, shared, present = _group_flags(state, g)
    if meta.get("fusion"):
        blocked.append(f"皮肤 raceId={skin_race_id} 是合体海报，不能直接执行该操作")
    if op == "buy":
        if owned is True:
            blocked.append(f"皮肤 raceId={skin_race_id} 已拥有")
        elif owned is None:
            blocked.append(f"皮肤 raceId={skin_race_id} 拥有状态未知")
        if meta.get("sale") is not True:
            blocked.append(f"皮肤 raceId={skin_race_id} 当前不可购买（sale=false）")
        price = meta.get("price")
        diamond = state.get("diamond")
        if price is None or price < 0:
            blocked.append(f"皮肤 raceId={skin_race_id} 价格未知或无效")
        elif diamond is None:
            blocked.append("钻石余额未知，不能购买皮肤")
        elif diamond < price:
            blocked.append(f"钻石不足（余额 {diamond}，价格 {price}）")
    elif op == "exchange":
        if owned is True:
            blocked.append(f"皮肤 raceId={skin_race_id} 已拥有")
        elif owned is None:
            blocked.append(f"皮肤 raceId={skin_race_id} 拥有状态未知")
        ex = meta.get("exchange")
        if not ex or ex.get("id") is None or ex.get("num") is None or ex.get("num") <= 0:
            blocked.append(f"皮肤 raceId={skin_race_id} 缺少兑换材料配置")
        else:
            balance = state["itemQty"].get(str(ex["id"]))
            if balance is None:
                blocked.append(f"兑换材料库存未知（id={ex['id']}）")
            elif balance < ex["num"]:
                blocked.append(
                    f"兑换材料不足（{ex.get('name') or ex['id']} 需要 {ex['num']}，余额 {balance}）"
                )
    elif op == "share":
        if owned is not True:
            blocked.append(f"皮肤 raceId={skin_race_id} 未拥有，不能领取分享奖励")
        if shared is True:
            blocked.append(f"皮肤 raceId={skin_race_id} 分享奖励已领取")
        elif shared is None:
            blocked.append(f"皮肤 raceId={skin_race_id} 分享奖励状态未知")
    if blocked:
        base["blockedReasons"] = blocked
        return base
    base.update({
        "allowed": True,
        "needsWrite": True,
        "targetName": meta.get("name") or "",
        "canonicalRaceId": canonical,
        "target": {
            "groupIndex": g,
            "raceId": skin_race_id,
            "canonicalRaceId": canonical,
            "name": meta.get("name") or "",
            "owned": owned,
            "trying": trying,
            "shared": shared,
            "accountPresent": present,
            "price": meta.get("price"),
            "sale": meta.get("sale"),
            "exchange": meta.get("exchange"),
            "diamondBalance": state.get("diamond"),
        },
    })
    if op == "buy":
        base["price"] = meta.get("price")
        base["diamondBefore"] = state.get("diamond")
        base["request"] = {
            "type": "xt", "ext": SKIN_EXT, "cmd": CMD_BUY,
            "payload": {"si": canonical},
        }
    elif op == "exchange":
        ex = meta["exchange"]
        base["materialId"] = ex["id"]
        base["materialNum"] = ex["num"]
        base["materialQtyBefore"] = state["itemQty"].get(str(ex["id"]))
        base["request"] = {
            "type": "xt", "ext": SKIN_EXT, "cmd": CMD_EXCHANGE,
            "payload": {"si": canonical},
        }
    elif op == "share":
        base["ownedBefore"] = owned
        base["request"] = {
            "type": "xt", "ext": SKIN_EXT, "cmd": CMD_SHARE,
            "payload": {"si": canonical},
        }
    return base


def _classify_response(resp: Any) -> dict[str, Any]:
    # 皮肤写命令历史接受缺失 r/空串/0/1。
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)


def _response_error(resp: Any) -> str | None:
    status = _classify_response(resp)
    if status["ok"]:
        return None
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r",
        r_formatter=lambda r: f"服务端返回失败 r={r!r}",
    )


def parse_view_pet(resp: Any) -> dict[str, Any]:
    if not isinstance(resp, dict):
        raise RuntimeError(f"单只精灵回包不是对象：{resp!r}")
    if resp.get("__timeout"):
        raise RuntimeError("读取单只精灵详情超时")
    if resp.get("__error"):
        raise RuntimeError(f"读取单只精灵详情失败：{resp['__error']}")
    if (resp.get("$") is not None and str(resp.get("$")) != ""
            and not WRITE_UTILS.is_nonfatal_dollar(resp.get("$"))):
        raise RuntimeError(f"读取单只精灵详情服务端异常：$={resp['$']}")
    p = resp.get("p")
    if not isinstance(p, dict):
        raise RuntimeError(f"单只精灵回包缺少 p：{resp!r}")
    return p


def pet_view_race_id(raw: dict[str, Any]) -> int | None:
    if "r" in raw:
        return _as_int(raw.get("r"))
    return _as_int(raw.get("raceId"))


def compact_plan(plan: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "op", "allowed", "blockedReasons", "needsWrite", "petId", "petName",
        "raceIdBefore", "skinRaceId", "canonicalRaceId", "targetName",
        "isOriginal", "price", "diamondBefore", "materialId", "materialNum",
        "materialQtyBefore", "tryingCardId", "tryingCardQtyBefore", "ownedBefore",
    )
    return {k: plan[k] for k in keys if k in plan}


def _verify_common(errors: list[str], checks: list[str]) -> None:
    if checks:
        errors.append("皮肤操作回读校验失败：" + "；".join(checks))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="精灵皮肤接口包装（1020_*；默认只读预览，写操作须 --apply --user-said）"
    )
    ap.add_argument(
        "--op", choices=["info", "switch", "try", "buy", "exchange", "share"],
        default="info", help="info / switch / try / buy / exchange / share",
    )
    ap.add_argument("--pet-id", type=int, help="目标精灵实例 id（switch/try 必填）")
    ap.add_argument("--skin-race-id", type=int, help="目标皮肤 raceId（写操作必填）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确确认方案的原话（兑换必须与任务契约一致）")
    ap.add_argument("--task", help="皮肤币兑换必填：kind:select 已批准任务契约路径（仓库外）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="写请求后等待回读毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply and args.op == "exchange":
        if not args.task or not os.path.isfile(args.task):
            print("错误：皮肤币兑换必须提供已存在的 --task 任务契约（kind:select 已批准，仓库外）", file=sys.stderr)
            return 2
        try:
            WRITE_UTILS.assert_outside_repo(args.task, label="任务契约", repo_root=REPO)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        guard_check_exchange(args.task, args.user_said)

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-petskin/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "verification": {},
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp, headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60, settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()

        def read_state() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_read_js(args.wait_ms))
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_state(raw)

        def send_xt(req: dict[str, Any]) -> Any:
            t1 = time.time()
            resp = client.eval(build_xt_js(req["ext"], req["cmd"], req.get("payload"), args.wait_ms))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        def view_pet(pet_id: int) -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_view_js(pet_id, args.wait_ms))
            timings["viewSec"] = round(timings.get("viewSec", 0.0) + time.time() - t1, 2)
            return parse_view_pet(raw)

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        plan = make_plan(args.op, state, args.pet_id, args.skin_race_id)
        result["plan"] = compact_plan(plan)

        if args.op == "info":
            result["ok"] = True
            result["summary"] = {
                "account": result["stateBefore"]["account"],
                "petCount": result["stateBefore"]["petCount"],
                "petsWithSkinCount": result["stateBefore"]["petsWithSkinCount"],
                "diamond": result["stateBefore"]["diamond"],
                "skinGroupCount": result["stateBefore"]["skinGroupCount"],
                "visibleSkinCount": result["stateBefore"]["visibleSkinCount"],
            }
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "petId": plan.get("petId"),
                "targetRaceId": plan.get("skinRaceId"),
                "canonicalRaceId": plan.get("canonicalRaceId"),
                "targetName": plan.get("targetName"),
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        else:
            current = read_state()
            replan = make_plan(args.op, current, args.pet_id, args.skin_race_id)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法执行皮肤操作"])
                )
                result["ok"] = False
            else:
                if args.op == "exchange":
                    target_name = str(replan.get("targetName") or replan.get("skinRaceId") or "").strip()
                    guard_exchange_step(args.task, f"兑换：{target_name}")
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp)
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp)
                if err and not status["ambiguous"]:
                    result["errors"].append(f"皮肤操作失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    checks: list[str] = []
                    state_after = read_state()
                    result["stateAfter"] = summarize_state(state_after)
                    if args.op == "switch":
                        raw_pet = view_pet(int(args.pet_id or 0))
                        race_after = pet_view_race_id(raw_pet)
                        state_pet = _pet_by_id(state_after, int(args.pet_id or 0))
                        state_race = state_pet["raceId"] if state_pet else None
                        if race_after is None:
                            checks.append("2_1_R 回读缺少 r")
                        elif race_after != int(args.skin_race_id or 0):
                            checks.append(
                                f"2_1_R 回读 raceId={race_after} 与目标 {args.skin_race_id} 不一致"
                            )
                        if state_pet is None:
                            checks.append(f"状态回读找不到精灵 id={args.pet_id}")
                        elif state_race != int(args.skin_race_id or 0):
                            checks.append(
                                f"背包状态 raceId={state_race} 与目标 {args.skin_race_id} 不一致"
                            )
                        result["verification"] = {
                            "petId": int(args.pet_id or 0),
                            "raceIdBefore": replan.get("raceIdBefore"),
                            "raceIdAfter": race_after,
                            "stateRaceIdAfter": state_race,
                            "targetRaceId": int(args.skin_race_id or 0),
                            "targetName": replan.get("targetName"),
                            "isOriginal": replan.get("isOriginal"),
                        }
                    elif args.op == "try":
                        raw_pet = view_pet(int(args.pet_id or 0))
                        race_after = pet_view_race_id(raw_pet)
                        state_pet = _pet_by_id(state_after, int(args.pet_id or 0))
                        state_race = state_pet["raceId"] if state_pet else None
                        opt_after = _option_by_race(state_pet, int(args.skin_race_id or 0)) if state_pet else None
                        trying_after = opt_after.get("trying") if opt_after else None
                        card_id = replan.get("tryingCardId")
                        card_before = replan.get("tryingCardQtyBefore")
                        card_after = state_after["itemQty"].get(str(card_id)) if card_id else None
                        if race_after is None:
                            checks.append("2_1_R 回读缺少 r")
                        elif race_after != int(args.skin_race_id or 0):
                            checks.append(
                                f"2_1_R 回读 raceId={race_after} 与体验目标 {args.skin_race_id} 不一致"
                            )
                        if state_pet is None:
                            checks.append(f"状态回读找不到精灵 id={args.pet_id}")
                        elif state_race != int(args.skin_race_id or 0):
                            checks.append(
                                f"背包状态 raceId={state_race} 与体验目标 {args.skin_race_id} 不一致"
                            )
                        if trying_after is not True:
                            checks.append(f"1020_0 回读 trying={trying_after!r}，未标记试用中")
                        if card_before is None or card_after is None:
                            checks.append(f"体验卡库存回读缺失（id={card_id}）")
                        elif card_after != card_before - 1:
                            checks.append(
                                f"体验卡库存 before={card_before} after={card_after}，未按预期减 1"
                            )
                        result["verification"] = {
                            "petId": int(args.pet_id or 0),
                            "raceIdBefore": replan.get("raceIdBefore"),
                            "raceIdAfter": race_after,
                            "stateRaceIdAfter": state_race,
                            "targetRaceId": int(args.skin_race_id or 0),
                            "tryingAfter": trying_after,
                            "tryingCardId": card_id,
                            "cardQtyBefore": card_before,
                            "cardQtyAfter": card_after,
                        }
                    elif args.op == "buy":
                        g = replan["target"]["groupIndex"]
                        owned_after, trying_after, shared_after, _ = _group_flags(state_after, int(g))
                        diamond_after = state_after.get("diamond")
                        price = replan.get("price")
                        if owned_after is not True:
                            checks.append(f"1020_0 回读 owned={owned_after!r}，未标记已拥有")
                        if diamond_after is None or price is None:
                            checks.append("钻石余额或价格回读缺失")
                        elif diamond_after != int(replan.get("diamondBefore") or 0) - int(price):
                            checks.append(
                                f"钻石余额 before={replan.get('diamondBefore')} after={diamond_after}，"
                                f"未按价格 {price} 扣减"
                            )
                        result["verification"] = {
                            "targetRaceId": replan.get("canonicalRaceId"),
                            "ownedAfter": owned_after,
                            "price": price,
                            "diamondBefore": replan.get("diamondBefore"),
                            "diamondAfter": diamond_after,
                        }
                    elif args.op == "exchange":
                        g = replan["target"]["groupIndex"]
                        owned_after, trying_after, shared_after, _ = _group_flags(state_after, int(g))
                        mat_id = replan.get("materialId")
                        mat_num = replan.get("materialNum")
                        mat_before = replan.get("materialQtyBefore")
                        mat_after = state_after["itemQty"].get(str(mat_id)) if mat_id else None
                        if owned_after is not True:
                            checks.append(f"1020_0 回读 owned={owned_after!r}，未标记已拥有")
                        if mat_before is None or mat_after is None:
                            checks.append(f"兑换材料库存回读缺失（id={mat_id}）")
                        elif mat_after != int(mat_before) - int(mat_num or 0):
                            checks.append(
                                f"兑换材料库存 before={mat_before} after={mat_after}，"
                                f"未按数量 {mat_num} 扣减"
                            )
                        result["verification"] = {
                            "targetRaceId": replan.get("canonicalRaceId"),
                            "ownedAfter": owned_after,
                            "materialId": mat_id,
                            "materialNum": mat_num,
                            "materialQtyBefore": mat_before,
                            "materialQtyAfter": mat_after,
                        }
                    elif args.op == "share":
                        g = replan["target"]["groupIndex"]
                        owned_after, trying_after, shared_after, _ = _group_flags(state_after, int(g))
                        if shared_after is not True:
                            checks.append(f"1020_0 回读 shared={shared_after!r}，分享奖励未标记已领")
                        result["verification"] = {
                            "targetRaceId": replan.get("canonicalRaceId"),
                            "ownedBefore": replan.get("ownedBefore"),
                            "sharedAfter": shared_after,
                        }
                    _verify_common(result["errors"], checks)
                    if checks:
                        if status["ambiguous"]:
                            result["errors"].append("写响应不确定且回读校验未通过")
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        result["ok"] = True
                        result["summary"] = compact_plan(replan) | {
                            "verified": True,
                        }
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True

    except Exception as exc:
        result["ok"] = False
        result["errors"].append(str(exc))
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    result["timings"] = timings
    result["finishedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
    result.setdefault("ok", False)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    status = "OK" if result.get("ok") else "FAILED"
    print(f"{status} op={args.op} out={out_path}")
    if result.get("summary") and isinstance(result["summary"], dict):
        for key in (
            "ownedCount", "tryingCount", "sharedPrizeCount", "petCount",
            "petsWithSkinCount", "wouldWrite", "petId", "targetRaceId",
            "canonicalRaceId", "targetName", "blockedReasons",
        ):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
