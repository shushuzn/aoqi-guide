#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""宠物获取与 PetOpen 进化公共工具。

集中维护跨脚本共用的：
- 官方 `docs/data/pet-evo-config.json` 读取与缓存；
- `PetOpen`/`PetGain` 获取路线解析（目标已拥有阻断、官方 evoType/cmdEvoId 校验、
  evoType=3 有前置固定继承、无前置直接新获得）；
- `1022_1` 负载不变量校验（ch=0 仅允许 pi=-1；ch=1 要求 pi 为 requiredRaces 内实例）；
- 前置取回背包与进化/直接新获得 JS 模板（写前实时复核、写后按实例集合差异回读）。

本模块只生成/校验请求与回读结果，不直接发起任何写请求；调用方仍需遵守各自的任务契约门禁。
"""
from __future__ import annotations

import importlib.util
import json
import os
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PET_EVO_CONFIG_PATH = os.path.join(REPO, "docs", "data", "pet-evo-config.json")

_WRITE_UTILS: Any = None
_EVO_CACHE: dict[str, dict[str, Any]] = {}


def _load_write_utils() -> Any:
    global _WRITE_UTILS
    if _WRITE_UTILS is None:
        path = os.path.join(HERE, "aoqi-write-utils.py")
        spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_pet_acquire", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _WRITE_UTILS = mod
    return _WRITE_UTILS


def load_pet_evo_config(path: str | None = None) -> dict[str, dict[str, Any]]:
    """读取官方进化配置 entries；缺失/损坏/结构非法直接报错，不返回空映射放行。"""
    path = os.path.abspath(path or PET_EVO_CONFIG_PATH)
    cached = _EVO_CACHE.get(path)
    if cached is not None:
        return cached
    data = _load_write_utils().load_json_object(path, label="官方精灵进化配置")
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise ValueError(f"官方精灵进化配置缺少 entries 对象：{path}")
    out: dict[str, dict[str, Any]] = {}
    for key, row in entries.items():
        if not isinstance(row, dict):
            raise ValueError(f"官方精灵进化配置 entries[{key!r}] 必须是对象：{path}")
        out[str(key)] = row
    _EVO_CACHE[path] = out
    return out


def evo_entry(race_id: int, path: str | None = None) -> dict[str, Any] | None:
    entry = load_pet_evo_config(path).get(str(int(race_id)))
    return entry if isinstance(entry, dict) else None


def _int_or_zero(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _strict_pet_int(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{label} 非法")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
    else:
        raise ValueError(f"{label} 非法")
    if num < 0:
        raise ValueError(f"{label} 不能为负数")
    return num


def _normalize_pets(pets: list[dict[str, Any]] | None, default_bag: str) -> list[dict[str, Any]]:
    if pets is None:
        return []
    if not isinstance(pets, list):
        raise ValueError("拥有精灵必须是数组")
    out: list[dict[str, Any]] = []
    for index, p in enumerate(pets):
        if not isinstance(p, dict):
            raise ValueError(f"拥有精灵第 {index} 项必须是对象")
        rid = _strict_pet_int(p.get("raceId"), f"拥有精灵第 {index} 项 raceId")
        if rid <= 0:
            raise ValueError(f"拥有精灵第 {index} 项 raceId 必须为正整数")
        q = dict(p)
        q["raceId"] = rid
        if p.get("id") is not None:
            q["id"] = _strict_pet_int(p.get("id"), f"拥有精灵第 {index} 项 id")
        for key in ("power", "level"):
            if p.get(key) is not None:
                q[key] = _strict_pet_int(p.get(key), f"拥有精灵第 {index} 项 {key}")
        q["bag"] = str(q.get("bag") or default_bag)
        out.append(q)
    return out


def find_prereq(pets: list[dict[str, Any]], race_id: int) -> dict[str, Any] | None:
    """确定性选择前置实例：背包优先，其次等级最高，再按实例 id 升序。"""
    matches = [p for p in pets if _int_or_zero(p.get("raceId")) == int(race_id)]
    if not matches:
        return None
    matches.sort(key=lambda p: (
        0 if (p.get("bag") or "pack") == "pack" else 1,
        -_int_or_zero(p.get("level")),
        _int_or_zero(p.get("id")),
    ))
    return matches[0]


def resolve_pet_acquisition(kind: str, race_id: int,
                            pack: list[dict[str, Any]] | None = None,
                            warehouse: list[dict[str, Any]] | None = None,
                            *, label: str = "", evo: dict[str, Any] | None = None,
                            config_path: str | None = None,
                            evo_type_fallback: int = 0,
                            direct_new_fallback: bool = False) -> tuple[dict[str, Any] | None, str | None]:
    """解析 Choice 中 PetOpen/PetGain 的获取路线。

    规则：目标精灵已拥有（背包+仓库）一律阻断；PetOpen evoType=1 直接新获得；
    evoType=2 必须拥有 requiredRaces 前置并放入进化；evoType=3 有已拥有前置时固定
    放入前置继承，无前置时直接新获得。返回 (meta, error)。
    """
    kind = str(kind or "")
    if kind not in ("PetOpen", "PetGain"):
        return None, None
    try:
        race = int(race_id)
    except (TypeError, ValueError):
        return None, f"任选精灵缺少有效 raceId：{race_id!r}"
    if race <= 0:
        return None, f"任选精灵缺少有效 raceId：{race_id!r}"
    try:
        pets = _normalize_pets(pack, "pack") + _normalize_pets(warehouse, "vip")
    except ValueError as exc:
        return None, str(exc)
    if any(_int_or_zero(p.get("raceId")) == race for p in pets):
        return None, f"目标精灵已拥有（raceId={race}），禁止重复兑换"
    target_name = label or str(race)
    if kind == "PetGain":
        return {"kind": "PetGain", "raceId": race, "targetName": target_name}, None
    entry = evo if isinstance(evo, dict) else evo_entry(race, config_path)
    if not isinstance(entry, dict):
        return None, f"官方进化配置缺少 raceId={race}"
    try:
        evi = int(entry.get("cmdEvoId") or 0)
    except (TypeError, ValueError):
        return None, f"官方进化配置字段无效：raceId={race}"
    try:
        req = [int(x) for x in (entry.get("requiredRaces") or []) if int(x) > 0]
    except (TypeError, ValueError):
        return None, f"官方进化配置 requiredRaces 无效：raceId={race}"
    raw_evo_type = entry.get("evoType")
    try:
        if raw_evo_type not in (None, ""):
            evo_type = int(raw_evo_type)
        elif evo_type_fallback in (1, 2, 3):
            evo_type = int(evo_type_fallback)
        elif direct_new_fallback:
            evo_type = 3 if req else 1
        else:
            evo_type = 2 if req else 0
    except (TypeError, ValueError):
        return None, f"官方进化配置字段无效：raceId={race}"
    if evo_type not in (1, 2, 3):
        return None, f"不支持的官方 evoType={evo_type}：raceId={race}"
    if evi <= 0:
        return None, f"官方进化配置缺少 cmdEvoId：raceId={race}"
    if evo_type == 2 and not req:
        return None, f"官方进化配置缺少 requiredRaces：raceId={race}"
    pred = None
    direct_new = False
    candidate_ids: list[int] = []
    if evo_type == 1:
        direct_new = True
    elif evo_type == 3:
        for rid in req:
            matches = [p for p in pets if _int_or_zero(p.get("raceId")) == rid]
            candidate_ids.extend(_int_or_zero(p.get("id")) for p in matches)
            pred = find_prereq(pets, rid)
            if pred is not None:
                break
        if pred is None:
            direct_new = True
    elif evo_type == 2:
        for rid in req:
            matches = [p for p in pets if _int_or_zero(p.get("raceId")) == rid]
            candidate_ids.extend(_int_or_zero(p.get("id")) for p in matches)
            pred = find_prereq(pets, rid)
            if pred is not None:
                break
        if pred is None:
            return None, f"未拥有进化前置：raceId={race} 需要 {req}"
    meta: dict[str, Any] = {
        "kind": "PetOpen", "raceId": race, "targetName": target_name,
        "evoType": evo_type, "evi": evi, "prereqRaces": req,
        "directNew": direct_new, "ch": 0 if direct_new else 1,
    }
    if direct_new:
        meta.update({
            "pi": -1, "predId": 0, "predRaceId": 0, "predName": "", "predLevel": 0,
            "predBag": "none", "needsMoveToBag": False,
        })
    else:
        if pred is None:
            return None, f"未拥有进化前置：raceId={race} 需要 {req}"
        pred_race = _int_or_zero(pred.get("raceId"))
        pred_id = _int_or_zero(pred.get("id"))
        if pred_race not in req:
            return None, f"前置实例 raceId={pred_race} 不在官方 requiredRaces={req} 中"
        if pred_id <= 0:
            return None, f"进化前置实例 id 无效：raceId={race}"
        pred_bag = str(pred.get("bag") or "pack")
        meta.update({
            "pi": pred_id, "predId": pred_id, "predRaceId": pred_race,
            "predName": str(pred.get("name") or ""), "predLevel": _int_or_zero(pred.get("level")),
            "predBag": pred_bag, "needsMoveToBag": pred_bag != "pack",
        })
    if len(candidate_ids) > 1:
        meta["candidatePredIds"] = sorted({x for x in candidate_ids if x > 0})
    err = validate_evolve_plan(meta)
    if err:
        return None, err
    return meta, None


def validate_evolve_plan(plan: dict[str, Any] | None) -> str | None:
    """校验 1022_1 负载不变量；返回错误文本或 None。"""
    if not isinstance(plan, dict) or not plan:
        return "缺少 PetOpen 进化计划"
    if plan.get("kind") != "PetOpen":
        return None
    race = _int_or_zero(plan.get("raceId"))
    evi = _int_or_zero(plan.get("evi"))
    ch = _int_or_zero(plan.get("ch"))
    pi = _int_or_zero(plan.get("pi"))
    pred_race = _int_or_zero(plan.get("predRaceId"))
    req = [_int_or_zero(x) for x in (plan.get("prereqRaces") or []) if _int_or_zero(x) > 0]
    if race <= 0:
        return "PetOpen 计划缺少有效 raceId"
    if evi <= 0:
        return "PetOpen 计划缺少有效 evi/cmdEvoId"
    if ch not in (0, 1):
        return f"PetOpen 计划 ch 非法：{ch}"
    if ch == 0:
        if pi != -1 or not plan.get("directNew"):
            return "直接新获得计划必须为 pi=-1 且 directNew=true"
        if pred_race != 0:
            return "直接新获得计划 predRaceId 必须为 0"
        if plan.get("needsMoveToBag"):
            return "直接新获得计划不能包含前置取回步骤"
    else:
        if pi <= 0:
            return "进化计划必须提供有效前置实例 id"
        if not plan.get("directNew") is False:
            return "进化计划 directNew 必须为 false"
        if pred_race <= 0 or pred_race == race:
            return f"进化计划前置 raceId 非法：{pred_race}"
        if not req or pred_race not in req:
            return f"前置 raceId={pred_race} 不在官方 requiredRaces={req} 中"
    return None


def build_move_js(pred_id: int, wait_ms: int, throttle_ms: int,
                  pred_race: int | None = None) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "predPetId": int(pred_id), "predRace": int(pred_race or 0),
    }
    return MOVE_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_evolve_js(pi: int, pred_race: int, ri: int, evi: int, wait_ms: int, throttle_ms: int,
                    ch: int = 1, prereq_races: list[int] | None = None) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)), "throttleMs": max(0, int(throttle_ms)),
        "pi": int(pi), "predRace": int(pred_race), "ri": int(ri), "evi": int(evi),
        "ch": int(ch), "evoCmd": "1022_1",
        "prereqRaces": [int(x) for x in (prereq_races or []) if int(x) > 0],
    }
    js = _load_write_utils().inject_write_resp_classifier(EVOLVE_JS_TEMPLATE)
    return js.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def apply_pet_acquisition(row: dict[str, Any], client: Any, wait_ms: int,
                          throttle_ms: int) -> dict[str, Any]:
    """在购买/领取完成后执行 PetOpen 取回前置与 1022_1，并合并写统计。"""
    pc = row.get("petChoice") or {}
    res: dict[str, Any] = {
        "ok": True, "move": None, "evolution": None, "errors": [],
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0, "ambiguous": False,
    }
    if pc.get("kind") != "PetOpen":
        return res
    err = validate_evolve_plan(pc)
    if err:
        res["ok"] = False
        res["errors"].append(err)
        return res
    if pc.get("needsMoveToBag"):
        pred_id = _int_or_zero(pc.get("predId") or pc.get("pi"))
        pred_race = _int_or_zero(pc.get("predRaceId"))
        if pred_id <= 0 or pred_race <= 0:
            res["ok"] = False
            res["errors"].append("取回前置缺少有效实例 id 或 raceId")
            return res
        mv = client.eval(build_move_js(pred_id, wait_ms, throttle_ms, pred_race=pred_race))
        res["move"] = mv
        if not mv.get("ok"):
            res["errors"].extend(mv.get("errors") or ["前置精灵取回背包失败"])
            res["ok"] = False
            return res
    ch = _int_or_zero(pc.get("ch"))
    pred_race = 0 if ch == 0 else _int_or_zero(pc.get("predRaceId"))
    ev = client.eval(build_evolve_js(
        _int_or_zero(pc.get("pi")), pred_race,
        _int_or_zero(pc.get("raceId")), _int_or_zero(pc.get("evi")),
        wait_ms, throttle_ms, ch=ch,
        prereq_races=[int(x) for x in (pc.get("prereqRaces") or [])],
    ))
    res["evolution"] = ev
    res["errors"].extend(ev.get("errors") or [])
    wu = _load_write_utils()
    counts = wu.summarize_write_counts(
        _int_or_zero(ev.get("writeAttempted")), _int_or_zero(ev.get("writeOk")),
        _int_or_zero(ev.get("ambiguousWrite")), _int_or_zero(ev.get("ambiguousConfirmedWrite")),
    )
    res["writeAttempted"] = counts["writeAttempted"]
    res["writeOk"] = counts["writeOk"]
    res["ambiguousWrite"] = counts["ambiguousWrite"]
    res["ambiguousConfirmedWrite"] = counts["ambiguousConfirmedWrite"]
    res["ambiguousPendingWrite"] = counts["ambiguousPendingWrite"]
    res["warnings"] = wu.write_uncertainty_warnings(counts)
    res["writeUncertain"] = counts["ambiguousWrite"] > 0
    res["verifiedByReadback"] = bool(
        ev.get("verifiedByReadback")
        or (counts["ambiguousWrite"] > 0
            and counts["ambiguousConfirmedWrite"] == counts["ambiguousWrite"])
    )
    res["ambiguous"] = bool(ev.get("ambiguous"))
    res["ok"] = bool(ev.get("ok"))
    if ev.get("blockedBeforeWrite"):
        res["blockedBeforeWrite"] = True
    if not res["ok"] and not res["errors"]:
        res["errors"].append("PetOpen 进化/新获得未通过")
    return res


MOVE_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, moved: false, predInPack: false, predFound: false, errors: [], afterPack: []};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  const evt = A.PetDataEvent && A.PetDataEvent.PACK_SEQUENCE_UPDATE;
  if (PK_PET !== 0 || !pd) { out.errors.push('bad constants: PK_PET=' + PK_PET); return out; }
  const predId = Number(cfg.predPetId);
  const predRace = Number(cfg.predRace || 0);
  if (!Number.isFinite(predId) || predId <= 0) { out.errors.push('前置实例 id 无效：' + cfg.predPetId); return out; }
  const slim = (p) => ({id: Number((p && (p.id || p._nPetId)) || 0), raceId: Number((p && (p.raceId) || 0)),
    name: String((p && (p.name || p._sName)) || ''), level: Number((p && (p.level) || 0))});
  const listPack = () => {
    const raw = pd.getMyPets(PK_PET, false);
    if (!Array.isArray(raw)) { out.errors.push('pack 返回不是数组'); return []; }
    const rows = [];
    raw.forEach((p, idx) => {
      const rec = slim(p);
      if (!Number.isInteger(rec.id) || rec.id <= 0 || !Number.isInteger(rec.raceId) || rec.raceId <= 0 || !Number.isFinite(rec.level) || rec.level < 0) {
        out.errors.push('pack[' + idx + '] 精灵记录非法：id=' + rec.id + ' raceId=' + rec.raceId + ' level=' + rec.level);
        return;
      }
      rows.push(rec);
    });
    return rows;
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let pack = listPack();
  if (out.errors.length) return out;
  let hit = pack.find((p) => p.id === predId);
  if (hit && predRace > 0 && hit.raceId !== predRace) {
    out.errors.push('背包实例 id=' + predId + ' 的 raceId=' + hit.raceId + ' 与预期前置 raceId=' + predRace + ' 不一致');
    return out;
  }
  if (hit) {
    out.predFound = true; out.predInPack = true; out.ok = true; out.afterPack = pack; return out;
  }
  if (predRace <= 0) { out.errors.push('取回前置缺少预期 raceId，拒绝发送取回请求'); return out; }
  const res = await new Promise((resolve) => {
    let done = false;
    const onEvt = () => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} clearTimeout(t); resolve({ok: true}); };
    const t = setTimeout(() => { if (done) return; done = true; try { pd.removeEventListener(evt, onEvt); } catch (e) {} resolve({ok: false, error: 'PACK_SEQUENCE_UPDATE timeout'}); }, cfg.waitMs);
    try {
      if (!evt) throw new Error('missing PACK_SEQUENCE_UPDATE event');
      pd.addEventListener(evt, onEvt);
      pd.sendPet2Package(predId, PK_PET);
    } catch (e) {
      if (done) return; done = true;
      try { pd.removeEventListener(evt, onEvt); } catch (e2) {}
      clearTimeout(t); resolve({ok: false, error: (e && e.message) || String(e)});
    }
  });
  out.moved = true;
  if (!res.ok) out.errors.push('前置取回背包失败：' + (res.error || 'unknown'));
  if (cfg.throttleMs > 0) await sleep(cfg.throttleMs);
  pack = listPack();
  if (out.errors.length) { out.errors.push('取回后背包读取异常，无法确认前置位置'); return out; }
  hit = pack.find((p) => p.id === predId);
  out.predFound = !!hit;
  out.predInPack = !!hit && (predRace <= 0 || hit.raceId === predRace);
  out.afterPack = pack;
  if (hit && predRace > 0 && hit.raceId !== predRace) {
    out.errors.push('取回后实例 id=' + predId + ' 的 raceId=' + hit.raceId + ' 与预期前置 raceId=' + predRace + ' 不一致');
  } else if (!out.predInPack) {
    out.errors.push(predRace > 0 ? '取回后背包未找到匹配的前置实例 id=' + predId + ' raceId=' + predRace
                                 : '取回后背包仍未找到前置精灵');
  }
  out.ok = out.errors.length === 0;
  return out;
})()
"""


EVOLVE_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, sent: false, blockedBeforeWrite: false, resp: null, beforePets: [], afterPets: [],
    targetFound: false, newTargetIds: [], inheritedTargetIds: [], predWasPresent: false, predConsumed: false,
    errors: [], warnings: [], writeAttempted: 0, writeOk: 0, ambiguousWrite: 0, ambiguous: false,
    respError: null, ambiguousConfirmedWrite: 0, verifiedByReadback: false};
  if (!A || !A.ServiceContainer) { out.errors.push('AQLib unavailable'); return out; }
  const SC = A.ServiceContainer;
  const pd = SC.getService('PetDataService');
  const ws = SC.getService('PetWarehouseService');
  const PK_PET = A.PetDataType && Number(A.PetDataType.PK_PET);
  if (PK_PET !== 0 || !pd) { out.errors.push('bad constants: PK_PET=' + PK_PET); return out; }
  const pi = Number(cfg.pi), ri = Number(cfg.ri), evi = Number(cfg.evi), ch = Number(cfg.ch), predRace = Number(cfg.predRace);
  if (!Number.isFinite(ri) || ri <= 0) { out.errors.push('目标 raceId 无效'); return out; }
  if (!Number.isFinite(evi) || evi <= 0) { out.errors.push('进化 evi 无效'); return out; }
  if (ch !== 0 && ch !== 1) { out.errors.push('进化 ch 非法：' + cfg.ch); return out; }
  if (ch === 0 && (pi !== -1 || Number(cfg.predRace || 0) !== 0)) {
    out.errors.push('直接新获得负载不合法：ch=0 必须为 pi=-1 且 predRace=0'); return out;
  }
  if (ch === 1) {
    if (!Number.isFinite(pi) || pi <= 0) { out.errors.push('进化负载不合法：ch=1 需要有效前置实例 id'); return out; }
    if (!Number.isFinite(predRace) || predRace <= 0 || predRace === ri) {
      out.errors.push('进化负载不合法：predRace 无效或与目标 raceId 相同'); return out;
    }
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const slim = (p, bag) => ({id: Number((p && (p.id || p._nPetId)) || 0), raceId: Number((p && (p.raceId) || 0)),
    name: String((p && (p.name || p._sName)) || ''), level: Number((p && (p.level) || 0)), bag: bag});
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    return A.ActUtil.getNewChangeSetId();
  }
__WRITE_RESP_CLASSIFIER__
  function respOk(r) {
    return classifyWriteResp(r).ok;
  }
  function respErr(r) {
    return classifyWriteResp(r).error || 'unknown';
  }
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      let done = false;
      const cleanup = () => { try { sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
      const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
      const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({__timeout: true}); }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return; done = true; cleanup(); resolve({__error: (e && e.message) || String(e)});
      }
    });
  }
  async function listAll() {
    const res = [];
    const rawPack = pd.getMyPets(PK_PET, false);
    if (!Array.isArray(rawPack)) {
      out.errors.push('pack 返回不是数组');
      return res;
    }
    rawPack.forEach((p, idx) => {
      const r = slim(p, 'pack');
      if (!Number.isInteger(r.id) || r.id <= 0 || !Number.isInteger(r.raceId) || r.raceId <= 0 || !Number.isFinite(r.level) || r.level < 0) {
        out.errors.push('pack[' + idx + '] 精灵记录非法：id=' + r.id + ' raceId=' + r.raceId + ' level=' + r.level);
        return;
      }
      res.push(r);
    });
    const wh = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (done) return; done = true; clearTimeout(t); resolve(v); };
      const t = setTimeout(() => finish({__error: 'viewAllPetInWarehouse timeout'}), cfg.waitMs);
      try { ws.viewAllPetInWarehouse((list) => finish({list: list})); }
      catch (e) { finish({__error: (e && e.message) || String(e)}); }
    });
    if (wh.__error) out.errors.push('warehouse: ' + wh.__error);
    if (wh.__error) return res;
    if (!Array.isArray(wh.list)) { out.errors.push('warehouse 返回不是数组'); return res; }
    wh.list.forEach((p, idx) => {
      const r = slim(p, 'vip');
      if (!Number.isInteger(r.id) || r.id <= 0 || !Number.isInteger(r.raceId) || r.raceId <= 0 || !Number.isFinite(r.level) || r.level < 0) {
        out.errors.push('warehouse[' + idx + '] 精灵记录非法：id=' + r.id + ' raceId=' + r.raceId + ' level=' + r.level);
        return;
      }
      res.push(r);
    });
    return res;
  }
  out.beforePets = await listAll();
  if (out.errors.length > 0) {
    out.blockedBeforeWrite = true;
    return out;
  }
  const beforeIds = new Set(out.beforePets.map((p) => p.id));
  if (out.beforePets.some((p) => p.raceId === ri)) {
    out.errors.push('写前目标精灵已拥有（raceId=' + ri + '），拒绝重复发送 1022_1');
    out.blockedBeforeWrite = true;
    return out;
  }
  if (ch === 1) {
    const predNow = out.beforePets.find((p) => p.id === pi);
    if (!predNow) {
      out.errors.push('写前未找到前置实例 id=' + pi + '，拒绝发送 1022_1');
      out.blockedBeforeWrite = true;
      return out;
    }
    if (predNow.raceId !== predRace) {
      out.errors.push('写前前置实例 id=' + pi + ' 的 raceId=' + predNow.raceId + ' 与预期 ' + predRace + ' 不一致');
      out.blockedBeforeWrite = true;
      return out;
    }
    if (predNow.bag !== 'pack') {
      out.errors.push('写前前置实例 id=' + pi + ' 仍在仓库，需先取回背包');
      out.blockedBeforeWrite = true;
      return out;
    }
    out.predWasPresent = true;
  } else {
    const req = (cfg.prereqRaces || []).map(Number).filter((rid) => rid > 0);
    const stale = req.find((rid) => out.beforePets.some((p) => p.raceId === rid));
    if (stale) {
      out.errors.push('写前已拥有前置形态 raceId=' + stale + '，直接新获得计划已过期，拒绝发送 1022_1');
      out.blockedBeforeWrite = true;
      return out;
    }
  }
  let ci;
  try { ci = freshCi(); } catch (e) { out.errors.push((e && e.message) || String(e)); return out; }
  const payload = {ci: ci, pi: pi, ri: ri, evi: evi, ch: ch};
  const resp = await xt(cfg.evoCmd, payload);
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
    out.errors.push('进化请求失败：' + writeStatus.error);
  }
  if (cfg.throttleMs > 0) await sleep(cfg.throttleMs);
  out.afterPets = await listAll();
  const newTargets = out.afterPets.filter((p) => p.raceId === ri && !beforeIds.has(p.id));
  // 1022_1 可能原地把前置实例 raceId 变为目标（保留实例 id），也可能生成新实例 id；
  // 两种结果都必须按写前实例集合精确判定，不能只认新 id 造成成功误报失败。
  const inheritedTargets = ch === 1
    ? out.afterPets.filter((p) => p.id === pi && p.raceId === ri)
    : [];
  out.newTargetIds = newTargets.map((p) => p.id);
  out.inheritedTargetIds = inheritedTargets.map((p) => p.id);
  out.targetFound = newTargets.length > 0 || inheritedTargets.length > 0;
  if (ch === 1) {
    out.predConsumed = !out.afterPets.some((p) => p.id === pi && p.raceId === predRace);
  } else {
    out.predConsumed = true;
  }
  if (!out.targetFound) out.errors.push('回读背包/仓库未发现写后新获得的目标精灵 raceId=' + ri);
  if (ch === 1 && !out.predConsumed) {
    out.errors.push('回读背包/仓库仍存在未进化的前置实例 id=' + pi + ' raceId=' + predRace);
  }
  if (out.ambiguous && out.errors.length > 0) {
    out.errors.push('写请求回包不确定且回读未确认：' + (out.respError || 'unknown'));
  }
  out.ok = out.errors.length === 0;
  if (out.ambiguous && out.ok) {
    out.ambiguousConfirmedWrite = Number(out.ambiguousConfirmedWrite || 0) + 1;
    out.verifiedByReadback = true;
    out.warnings.push('写请求回包不确定（' + (out.respError || 'unknown') + '），但目标精灵与前置实例回读一致，已按回读确认成功');
  }
  return out;
})()
"""