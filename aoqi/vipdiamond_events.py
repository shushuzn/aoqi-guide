"""充VIP兑豪礼 / 组队兑钻花钻协议常量、状态归一、计划与 JS 构造核心。

从 `scripts/aoqi-vipdiamond-events.py` 迁入；脚本保留原始说明、可注入 API/拥有刷新入口、
门禁与实时探测、写入编排、参数解析、CLI `main` 与静态兼容导出。
"""
from __future__ import annotations

import json
import os
from typing import Any

from aoqi import write_utils as WRITE_UTILS

REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-vipdiamond-events.json")
DEFAULT_OWNED_PATH = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")

HZZ_INFO_CMD = "1008_20200302_hzz_0"

HZZ_PERSONAL_CMD = "1008_20200302_hzz_1"

CVG_INFO_CMD = "1008_20251031_cvg_0"

CVG_EXCHANGE_CMD = "1008_20251031_cvg_1"

HZZ_TIER_100_SERVER_ID = 2

HZZ_TIER_200_SERVER_ID = 3

CVG_PACK_COST = 30

CVG_ITEM_INDEX = 0

CVG_COMBO = "11-62-31-91"

PACK_CAPACITY = 84

HZZ_100_EXCLUDED_RACES = {7795}

HZZ_200_CHOICES = {
    0: {"raceId": 5669, "name": "[神运]掣电霆凰·诺亚", "kind": "pet"},
    1: {"raceId": 5763, "name": "[神运]祈月王者·诺雅", "kind": "pet"},
    2: {"raceId": 0, "name": "源兽碎片×66", "kind": "material"},
}

def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

def _as_int_list(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    out: list[int] = []
    for item in value:
        v = _as_int(item)
        if v is not None:
            out.append(v)
    return out

def build_cmd_js(cmd: str, payload: dict[str, Any], wait_ms: int = 8000,
                 with_ci: bool = False) -> str:
    cfg = {"cmd": cmd, "payload": payload, "waitMs": max(1000, int(wait_ms)),
           "withCi": bool(with_ci)}
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = Object.assign({}, cfg.payload);
  if (cfg.withCi) {
    try {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
        throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
      }
      payload.ci = A.ActUtil.getNewChangeSetId();
    } catch (e) {
      resolve({ __error: String((e && e.message) || e) });
      return;
    }
  }
  let done = false;
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    const ext = A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'
      ? A.ExtMap.getExtNameFromCmd(cfg.cmd) : '';
    if (!ext) { finish({ __error: '无法解析扩展名: ' + cfg.cmd }); return; }
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))

def build_pet_probe_js(pet_id: int, wait_ms: int = 8000) -> str:
    cfg = {"petId": int(pet_id), "waitMs": max(1000, int(wait_ms)), "combo": CVG_COMBO}
    template = r"""(async () => {
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const cfg = __CONFIG__;
  if (!A || !SC) return { __error: 'AQLib/ServiceContainer 未就绪' };
  const pd = SC.getService('PetDataService');
  if (!pd) return { __error: 'PetDataService 未就绪' };
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  __PET_DATA_HELPERS__
  let hydration = null;
  try { hydration = await ensurePetDataHydrated(pd); }
  catch (e) { hydration = { ok: false, error: String((e && e.message) || e) }; }
  const deadline = Date.now() + Math.max(cfg.waitMs * 3, 20000);
  while (Date.now() < deadline) {
    try {
      const list = pd.getMyPets(0, false) || [];
      if (Array.isArray(list) && list.length) {
        const p = list.find((x) => Number(x && (x.id || x._nPetId)) === cfg.petId);
        if (!p) return { found: false, count: list.length };
        const se = p.petSacredEquipment || null;
        let comboReach = null;
        let sourceStarComboReach = null;
        try {
          const svc = SC.getService('StrengthenComboService');
          if (svc && A.StrengthenComboItem && typeof A.StrengthenComboItem.createByString === 'function') {
            const item = A.StrengthenComboItem.createByString(cfg.combo);
            comboReach = !!svc.checkPetIsReachCombo(p, item);
            const sourceItem = A.StrengthenComboItem.createByString('91');
            sourceStarComboReach = !!svc.checkPetIsReachCombo(p, sourceItem);
          }
        } catch (e) { comboReach = null; sourceStarComboReach = null; }
        let rawSlots = [];
        try {
          if (se) {
            if (typeof se.getSlots === 'function') rawSlots = se.getSlots() || [];
            else if (Array.isArray(se.slots)) rawSlots = se.slots;
            else if (typeof se.getSlot === 'function') rawSlots = [se.getSlot()];
          }
        } catch (e) { rawSlots = []; }
        rawSlots = Array.isArray(rawSlots) ? rawSlots.filter(Boolean) : [];
        return {
          found: true,
          id: Number(p.id || p._nPetId),
          raceId: Number(p.raceId || p._nRaceId),
          name: String(p.name || p._sName || ''),
          level: Number(p.level || p._nLevel || 0),
          power: Number(p.battlePower || p._nBattlePower || 0),
          slotLength: se ? Number(se.slotLength || rawSlots.length || 0) : 0,
          slots: rawSlots.map((s) => {
            const star = Number(s.starLevel || 0);
            const maxStar = Number(s.maxStarLevel || 0);
            return {
              defineId: Number(s.defineId || 0),
              equipmentName: String(s.equipmentName || ''),
              starLevel: star,
              stageLevel: Number(s.stageLevel || 0),
              maxStarLevel: maxStar,
              maxStageLevel: Number(s.maxStageLevel || 0),
              isStarLevelMax: !!s.isStarLevelMax || (maxStar > 0 && star >= maxStar),
              isStageLevelMax: !!s.isStageLevelMax,
            };
          }),
          comboReach: comboReach,
          sourceStarComboReach: sourceStarComboReach,
        };
      }
    } catch (e) { hydration = { ok: false, error: String((e && e.message) || e) }; }
    await sleep(250);
  }
  const detail = hydration && !hydration.ok ? '；' + (hydration.error || 'hydration failed') : '';
  return { __error: 'PetDataService 精灵列表未就绪或为空' + detail };
})()"""
    return (template
            .replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS)
            .replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))))

def normalize_hzz_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError("组队兑钻花钻状态回包不是对象")
    if raw.get("__error") or raw.get("__timeout"):
        raise RuntimeError(f"组队兑钻花钻状态读取失败：{raw.get('__error') or 'timeout'}")
    if raw.get("r") is not None and _as_int(raw.get("r")) != 1:
        raise RuntimeError(f"组队兑钻花钻状态返回失败 r={raw.get('r')!r}")
    cost = _as_int(raw.get("cost"))
    if cost is None:
        raise RuntimeError("组队兑钻花钻状态缺少整数 cost")
    return {
        "cmd": HZZ_INFO_CMD,
        "cost": cost,
        "gt": _as_int_list(raw.get("gt")),
        "tgt": _as_int_list(raw.get("tgt")),
        "ex": bool(raw.get("ex")),
        "raw": raw,
    }

def normalize_cvg_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError("充VIP兑豪礼状态回包不是对象")
    if raw.get("__error") or raw.get("__timeout"):
        raise RuntimeError(f"充VIP兑豪礼状态读取失败：{raw.get('__error') or 'timeout'}")
    if raw.get("r") is not None and _as_int(raw.get("r")) != 1:
        raise RuntimeError(f"充VIP兑豪礼状态返回失败 r={raw.get('r')!r}")
    balance = _as_int(raw.get("c"))
    if balance is None or balance < 0:
        raise RuntimeError("充VIP兑豪礼状态缺少非负整数 V币余额 c")
    li = raw.get("li")
    if not isinstance(li, list):
        raise RuntimeError("充VIP兑豪礼状态缺少列表 li")
    return {
        "cmd": CVG_INFO_CMD,
        "daibi": balance,
        "cl": _as_int(raw.get("cl")),
        "month": _as_int(raw.get("month")),
        "li": [_as_int(x) or 0 for x in li],
        "raw": raw,
    }

def summarize_hzz(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "cost": state["cost"],
        "pendingTier100": state["cost"] >= 100 and HZZ_TIER_100_SERVER_ID not in state["gt"],
        "pendingTier200": state["cost"] >= 200 and HZZ_TIER_200_SERVER_ID not in state["gt"],
        "claimedPersonalServerIds": state["gt"],
        "teamConsumedServerIds": state["tgt"],
    }

def summarize_cvg(state: dict[str, Any]) -> dict[str, Any]:
    times0 = state["li"][0] if state["li"] else 0
    return {
        "daibi": state["daibi"],
        "month": state["month"],
        "item0Times": times0,
        "index0Available": state["daibi"] >= CVG_PACK_COST and times0 < 1,
    }

def plan_hzz_personal(state: dict[str, Any], tier: int, *, pet_id: int = 0,
                      pet_probe: dict[str, Any] | None = None,
                      choice_race: int = 0, pets: list[dict[str, Any]] | None = None,
                      bag_count: int | None = None) -> dict[str, Any]:
    reasons: list[str] = []
    if tier not in (100, 200):
        raise ValueError("tier 只支持 100 或 200")
    if tier == 100:
        server_id = HZZ_TIER_100_SERVER_ID
        if state["cost"] < 100:
            reasons.append("个人花钻未达到 100 钻档")
        if server_id in state["gt"]:
            reasons.append("个人 100 钻档已领取")
        if pet_id <= 0:
            reasons.append("100 钻档必须用 --pet-id 指定背包精灵实例")
        if not pet_probe or not pet_probe.get("found"):
            reasons.append("背包未找到目标精灵实例")
        else:
            rid = _as_int(pet_probe.get("raceId")) or 0
            if rid in HZZ_100_EXCLUDED_RACES:
                reasons.append(f"目标精灵 raceId={rid} 在 putPetFilter 排除名单内")
            slots = pet_probe.get("slots") if isinstance(pet_probe.get("slots"), list) else []
            if not slots:
                reasons.append("目标精灵没有可读取的源兽槽位")
            elif all(bool(s.get("isStarLevelMax")) for s in slots) or pet_probe.get("sourceStarComboReach") is True:
                reasons.append("目标精灵源兽神觉已达到满星，不能重复领取")
        payload = {"index": server_id, "ch": 0, "pi": int(pet_id or 0)}
        guard_choice = f"源兽神觉升至满星·{pet_probe.get('name') if pet_probe else ''}（id={pet_id}）"
        target = {
            "tier": 100, "serverId": server_id, "petId": pet_id,
            "pet": ({k: pet_probe.get(k) for k in ("id", "raceId", "name", "level", "power", "slots")}
                    if pet_probe and pet_probe.get("found") else None),
        }
    else:
        server_id = HZZ_TIER_200_SERVER_ID
        if state["cost"] < 200:
            reasons.append("个人花钻未达到 200 钻档")
        if server_id in state["gt"]:
            reasons.append("个人 200 钻档已领取")
        choice = next((item for item in HZZ_200_CHOICES.values()
                       if item["kind"] == "pet" and item["raceId"] == int(choice_race or 0)), None)
        if choice is None:
            reasons.append("200 钻档必须用 --choice-race 指定 5669（诺亚）或 5763（诺雅）")
        ch = next((k for k, item in HZZ_200_CHOICES.items() if item is choice), 0)
        if pets is not None and choice is not None:
            if any(_as_int(p.get("raceId")) == choice["raceId"] for p in pets):
                reasons.append(f"目标精灵 {choice['name']}（raceId={choice['raceId']}）已拥有")
        if bag_count is not None and bag_count >= PACK_CAPACITY:
            reasons.append(f"背包已满 {bag_count}/{PACK_CAPACITY}，需先放回一只精灵")
        payload = {"index": server_id, "ch": ch}
        guard_choice = f"{choice['name'] if choice else choice_race}（raceId={choice_race}）"
        target = {
            "tier": 200, "serverId": server_id, "ch": ch,
            "raceId": choice["raceId"] if choice else 0,
            "name": choice["name"] if choice else "",
            "bagCount": bag_count,
        }
    return {
        "kind": "hzz-personal", "tier": tier, "allowed": not reasons,
        "blockedReasons": reasons, "payload": payload,
        "guardChoice": guard_choice, "target": target,
    }

def plan_cvg_exchange(state: dict[str, Any], *, pet_id: int = 0,
                      pet_probe: dict[str, Any] | None = None) -> dict[str, Any]:
    reasons: list[str] = []
    times0 = state["li"][0] if state["li"] else 0
    if state["daibi"] < CVG_PACK_COST:
        reasons.append(f"V币余额不足：当前 {state['daibi']}，需要 {CVG_PACK_COST}")
    if times0 >= 1:
        reasons.append("指定精灵金钻极品已达到限购 1 次")
    if pet_id <= 0:
        reasons.append("必须用 --pet-id 指定背包精灵实例")
    if not pet_probe or not pet_probe.get("found"):
        reasons.append("背包未找到目标精灵实例")
    elif pet_probe.get("comboReach") is not False:
        reasons.append(f"目标精灵金钻极品达成状态为 {pet_probe.get('comboReach')!r}，必须明确为 false")
    payload = {"id": CVG_ITEM_INDEX, "ch": 0, "pi": int(pet_id or 0), "bi": 0}
    choice = f"指定精灵金钻极品·{pet_probe.get('name') if pet_probe else ''}（id={pet_id}）"
    return {
        "kind": "cvg-exchange", "allowed": not reasons, "blockedReasons": reasons,
        "payload": payload, "guardChoice": choice,
        "target": {
            "index": CVG_ITEM_INDEX, "petId": pet_id,
            "pet": ({k: pet_probe.get(k) for k in ("id", "raceId", "name", "level", "power", "comboReach")}
                    if pet_probe and pet_probe.get("found") else None),
            "cost": CVG_PACK_COST,
        },
    }
