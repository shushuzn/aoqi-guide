#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""充VIP兑豪礼 / 组队兑钻花钻接口包装（V币商店 + 组队个人花钻档位）。

协议来源（H5 活动脚本）：
- 充VIP兑豪礼 `chargevipexchangegift251031`：
  `1008_20251031_cvg_0 {}` 读状态；`1008_20251031_cvg_1 {id,ch,pi,bi,ci}` 兑换；
  `id` 为商品 index。当前包装支持 index=0「指定精灵金钻极品」
  （`CommonEnhancePrize` 组合 11-62-31-91），需要 `pi` 指定背包精灵实例。
- 组队兑钻花钻 `teamdiamondgaingiftv4`：
  `1008_20200302_hzz_0 {}` 读状态；个人花钻档位 `1008_20200302_hzz_1`
  使用 `{index,ch,pi,ci}`，`index = 配置 index + 1`。
  配置 index=1（100钻档）为「源兽神觉升至满星」，`ch=0, pi=<背包实例>`；
  配置 index=2（200钻档）为三选一，选项顺序为
  `0:[神运]掣电霆凰·诺亚`、`1:[神运]祈月王者·诺雅`、`2:源兽碎片×66`。

行为：默认只读；写操作必须 `--apply --user-said --task`，先刷新实时拥有精灵并
校验目标/余额/限购，再走 `aoqi-op-guard.py` 的 `kind:select` 方案门禁，写后回读
状态与目标养成/持有状态，结果只写仓库外 JSON。V币兑换另走 `check-exchange`。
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
REPO = os.path.realpath(os.path.join(HERE, ".."))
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


def _load_module(name: str, filename: str) -> Any:
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module() -> Any:
    return _load_module("aoqi_api_vipdiamond", "aoqi-api.py")


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402


def load_preclaim_module() -> Any:
    return _load_module("aoqi_preclaim_vipdiamond", "aoqi-preclaim-refresh.py")


WRITE_UTILS = WRITE_UTILS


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


def guard_step(task_path: str, choice: str) -> str:
    if not task_path or not os.path.isfile(task_path):
        raise RuntimeError("写操作必须提供存在的 --task 任务契约文件")
    surface = str(choice).strip()
    if not surface.startswith("选TA："):
        surface = "选TA：" + surface
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "aoqi-op-guard.py"),
         "step", "--task", task_path, "--surface", surface],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("任务契约 step 校验失败：" + ((proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"))
    return (proc.stdout or "").strip()


def guard_exchange(task_path: str, user_said: str) -> str:
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "aoqi-op-guard.py"),
         "check-exchange", "--task", task_path, "--user-said", user_said],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError("兑换任务契约 check-exchange 校验失败：" + ((proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"))
    return (proc.stdout or "").strip()


def read_live_owned_snapshot(client: Any, preclaim: Any, wait_ms: int,
                             owned_cache: str, source: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    snapshot = client.eval(preclaim.build_owned_read_js(wait_ms))
    if not isinstance(snapshot, dict):
        raise RuntimeError("实时拥有精灵快照不是对象")
    errors = [str(x) for x in (snapshot.get("errors") or []) if str(x)]
    if not snapshot.get("ok") or errors:
        raise RuntimeError("；".join(errors) or "实时拥有精灵快照 ok=false")
    pets = preclaim.snapshot_pets(snapshot)
    if not pets:
        raise RuntimeError("实时背包+仓库快照为空")
    refresh = preclaim.refresh_owned_from_snapshot(snapshot, out_path=owned_cache, source=source)
    return pets, refresh


def response_error(resp: Any, status: dict[str, Any]) -> str | None:
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回缺少 r",
        r_formatter=lambda r: f"服务器返回失败 r={r!r}",
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="充VIP兑豪礼 / 组队兑钻花钻接口包装（默认只读；写操作需 --apply --user-said --task）")
    ap.add_argument("--op", choices=["info", "hzz-personal", "cvg-exchange"], default="info")
    ap.add_argument("--tier", type=int, choices=[100, 200], help="组队个人花钻档位")
    ap.add_argument("--pet-id", type=int, default=0, help="目标背包精灵实例 id")
    ap.add_argument("--choice-race", type=int, default=0, help="200 钻档目标精灵 raceId（5669/5763）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said 与 --task）")
    ap.add_argument("--user-said", help="用户明确确认原话")
    ap.add_argument("--task", help="aoqi-op-guard.py kind:select 任务契约 JSON（仓库外）")
    ap.add_argument("--owned-cache", default=DEFAULT_OWNED_PATH, help="拥有精灵缓存路径（仓库外）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="接口等待毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结果 JSON 路径（默认 {DEFAULT_OUT}）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确确认原话 --user-said", file=sys.stderr)
        return 2
    if args.op == "hzz-personal" and args.tier is None:
        print("错误：--op hzz-personal 必须提供 --tier 100|200", file=sys.stderr)
        return 2
    if args.apply and not str(args.task or "").strip():
        print("错误：--apply 必须提供 --task 任务契约文件", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
        owned_path = WRITE_UTILS.assert_outside_repo(args.owned_cache, label="拥有缓存路径", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    result: dict[str, Any] = {
        "schema": "aoqi-vipdiamond-events/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "stateAfter": None,
        "petProbeBefore": None,
        "petProbeAfter": None,
        "verified": None,
        "verifiedByReadback": False,
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0,
        "warnings": [], "summary": {}, "errors": [],
    }
    client = None
    timings: dict[str, float] = {}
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

        def eval_cmd(cmd: str, payload: dict[str, Any] | None = None, *, with_ci: bool = False) -> dict[str, Any]:
            t1 = time.time()
            resp = client.eval(build_cmd_js(cmd, payload or {}, args.wait_ms, with_ci=with_ci))
            key = "writeSec" if with_ci else "readSec"
            timings[key] = round(timings.get(key, 0.0) + time.time() - t1, 2)
            return resp if isinstance(resp, dict) else {"__error": "回包不是对象"}

        def read_hzz() -> dict[str, Any]:
            return normalize_hzz_state(eval_cmd(HZZ_INFO_CMD))

        def read_cvg() -> dict[str, Any]:
            return normalize_cvg_state(eval_cmd(CVG_INFO_CMD))

        def probe(pet_id: int) -> dict[str, Any]:
            raw = client.eval(build_pet_probe_js(pet_id, args.wait_ms))
            if not isinstance(raw, dict) or raw.get("__error"):
                raise RuntimeError("目标精灵探测失败：" + str((raw or {}).get("__error") if isinstance(raw, dict) else raw))
            return raw

        if args.op == "info":
            hzz = read_hzz()
            cvg = read_cvg()
            result["ok"] = True
            result["summary"] = {"hzz": summarize_hzz(hzz), "cvg": summarize_cvg(cvg)}
            result["plan"] = {"allowed": True, "needsWrite": False, "blockedReasons": []}
            print("充VIP兑豪礼：V币余额 %d，指定精灵金钻极品可兑=%s" % (
                result["summary"]["cvg"]["daibi"], result["summary"]["cvg"]["index0Available"]))
            print("组队兑钻花钻：个人花钻 %d，100档可领=%s，200档可领=%s" % (
                result["summary"]["hzz"]["cost"], result["summary"]["hzz"]["pendingTier100"],
                result["summary"]["hzz"]["pendingTier200"]))
        else:
            preclaim = load_preclaim_module()
            pets: list[dict[str, Any]] | None = None
            bag_count: int | None = None
            if args.op == "hzz-personal" and args.tier == 200:
                pets, refresh = read_live_owned_snapshot(
                    client, preclaim, args.wait_ms, owned_path, "aoqi-vipdiamond preclaim")
                result["ownedRefreshBefore"] = refresh
                bag_count = sum(1 for p in pets if p.get("bag") == "pack")
            pet_probe = None
            if args.op == "cvg-exchange" or (args.op == "hzz-personal" and args.tier == 100):
                if args.pet_id <= 0:
                    raise RuntimeError("该操作必须提供正整数 --pet-id")
                pet_probe = probe(args.pet_id)
            result["petProbeBefore"] = pet_probe

            if args.op == "hzz-personal":
                state = read_hzz()
                result["stateBefore"] = summarize_hzz(state)
                plan = plan_hzz_personal(
                    state, args.tier, pet_id=args.pet_id, pet_probe=pet_probe,
                    choice_race=args.choice_race, pets=pets, bag_count=bag_count)
            else:
                state = read_cvg()
                result["stateBefore"] = summarize_cvg(state)
                plan = plan_cvg_exchange(state, pet_id=args.pet_id, pet_probe=pet_probe)
            result["plan"] = plan
            if args.apply:
                if not plan["allowed"]:
                    result["ok"] = True
                    result["blocked"] = True
                    result["blockedReasons"] = plan["blockedReasons"]
                    result["summary"] = {"blockedReasons": plan["blockedReasons"]}
                else:
                    guard_step(args.task, plan["guardChoice"])
                    if args.op == "cvg-exchange":
                        guard_exchange(args.task, args.user_said)
                    if args.op == "hzz-personal":
                        write_cmd = HZZ_PERSONAL_CMD
                        write_payload = dict(plan["payload"])
                    else:
                        write_cmd = CVG_EXCHANGE_CMD
                        write_payload = dict(plan["payload"])
                    result["writeAttempted"] = 1
                    resp = eval_cmd(write_cmd, write_payload, with_ci=True)
                    status = WRITE_UTILS.classify_write_resp(resp, require_r=True)
                    result["writes"].append({
                        "cmd": write_cmd, "payload": write_payload,
                        "response": resp, "status": status,
                    })
                    if status["ok"]:
                        result["writeOk"] = 1
                    elif status["ambiguous"]:
                        result["ambiguousWrite"] = 1
                    else:
                        result["errors"].append(response_error(resp, status) or "写请求失败")
                    # 无论回包是否明确成功都读回一次，区分已生效/未生效。
                    if args.op == "hzz-personal":
                        state_after = read_hzz()
                        result["stateAfter"] = summarize_hzz(state_after)
                        if args.tier == 100:
                            pet_after = probe(args.pet_id)
                            result["petProbeAfter"] = pet_after
                            slots = pet_after.get("slots") if pet_after.get("found") else []
                            verified = bool(slots) and all(bool(s.get("isStarLevelMax")) for s in slots)
                        else:
                            race = int(plan["target"].get("raceId") or 0)
                            after_pets, refresh = read_live_owned_snapshot(
                                client, preclaim, args.wait_ms, owned_path,
                                "aoqi-vipdiamond after")
                            result["ownedRefreshAfter"] = refresh
                            verified = any(_as_int(p.get("raceId")) == race for p in after_pets)
                            result["afterOwnedRaceFound"] = verified
                        verified = verified and plan["payload"]["index"] in state_after["gt"]
                    else:
                        state_after = read_cvg()
                        result["stateAfter"] = summarize_cvg(state_after)
                        pet_after = probe(args.pet_id)
                        result["petProbeAfter"] = pet_after
                        times_after = state_after["li"][0] if state_after["li"] else 0
                        verified = (times_after >= 1 and pet_after.get("comboReach") is True
                                    and state_after["daibi"] == state["daibi"] - CVG_PACK_COST)
                    result["verified"] = bool(verified)
                    if verified:
                        result["applied"] = True
                        result["ok"] = True
                        result["verifiedByReadback"] = True
                        if result["ambiguousWrite"] == 1:
                            result["ambiguousConfirmedWrite"] = 1
                        result["summary"] = {"applied": plan["target"], "verifiedByReadback": True}
                    else:
                        result["ok"] = False
                        result["errors"].append("写后回读未确认目标状态生效，禁止自动重试")
            else:
                result["ok"] = True
                result["summary"] = {
                    "wouldWrite": bool(plan["allowed"]),
                    "blockedReasons": plan["blockedReasons"],
                    "target": plan.get("target"),
                }
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    WRITE_UTILS.finalize_write_result(result, action="请只读复核目标状态")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if result["ok"] and result["applied"]:
        print(f"写入成功并回读确认：{args.op} tier={args.tier or '-'} target={result['plan']['guardChoice']}")
    elif result["ok"] and not args.apply and args.op != "info":
        plan = result.get("plan") or {}
        print(("预览可写：" if plan.get("allowed") else "预览阻断：") + str(plan.get("guardChoice")))
        for reason in plan.get("blockedReasons") or []:
            print("  - " + reason)
    elif not result["ok"]:
        print("失败：" + "；".join(result.get("errors") or ["未知错误"]), file=sys.stderr)
        return 1
    print(f"已写入 {out_path}（totalSec={result['timings'].get('totalSec')}s）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
