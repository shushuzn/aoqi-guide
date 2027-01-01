#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精灵基础操作接口包装（PJXExtension：治疗、跟随、改名）。

协议来源（H5 客户端 pet 数据服务、背包/精灵面板、PetClient）：
- `2_1_10 {}`：读取背包精灵列表（`pl/pps/fpid/ppc`）；客户端 `PetDataService` 提供精灵
  `curHp/maxHp/level/name/nameAuto/customName/isRentPet`，对应 `2_1_10` 原始 `chp` 与 `PetBuild` 计算出的血量上限。
- `2_1_17`（payload `null`）：非 VIP 一键治疗全部非租借背包精灵，金币费用按客户端公式
  `sum(ceil(0.4 * level * (maxHp - curHp) / maxHp))` 计算；VIP 客户端改用 `QiQiExtension` `27_4 {}` 免费治疗；
  VIP 周年期间非 VIP 也可直接发 `2_1_17` 免费治疗。
- `2_1_12 {id}`：设置跟随精灵（`id=0` 取消跟随），回包含 `fpid`，客户端 `PetDataService.getCurFollowPetId()` 随之更新。
- `2_1_30 {petId, name}`：修改精灵名；回包 `r` 缺省或为 1 表示成功，`r=6` 表示名字有违规字符。
- `2_1_R {pi:<id>}`：读取单只精灵详情，回包 `p` 含 `chp` 与 `customName/n`，用于写后回读。

行为：
- `--op info` 只读列出背包精灵血量、受伤数、治疗金币费用、跟随精灵与金币余额；
- `--op heal` 默认只读预览，写操作必须显式 `--apply --user-said <用户原话>`；
  非 VIP 校验金币余额足够，写后逐只 `2_1_R` 回读 `chp >= maxHp`，失败即停不重试；
- `--op follow --pet-id N` 设置跟随（0 取消跟随），写后回读 `fpid` 与客户端状态；
- `--op rename --pet-id N --name 新名字` 改名，写后 `2_1_R` 回读名称；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import math
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_pet_basic", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-pet-basic.json")

PET_EXT = "PJXExtension"
QQ_EXT = "QiQiExtension"
CMD_LOAD_PACK = "2_1_10"
CMD_SET_FOLLOW = "2_1_12"
CMD_HEAL_BATCH = "2_1_17"
CMD_VIEW_SINGLE = "2_1_R"
CMD_CHANGE_NAME = "2_1_30"
CMD_QQ_VIP_HEAL = "27_4"
NAME_CONFLICT_CODE = 6


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_pet_basic", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_read_js() -> str:
    return """(() => new Promise((resolve) => {
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  if (!A || !SC) { resolve({ __error: 'AQLib ServiceContainer 未就绪' }); return; }
  try {
    const pd = SC.getService('PetDataService');
    if (!pd || typeof pd.getMyPets !== 'function') {
      resolve({ __error: 'PetDataService 未就绪' }); return;
    }
    const list = pd.getMyPets(0, false) || [];
    const pets = list.map((p) => {
      let curHp = null, maxHp = null, level = null;
      try { const v = Number(p.curHp); if (Number.isFinite(v)) curHp = v; } catch (e) {}
      try { const v = Number(p.maxHp); if (Number.isFinite(v)) maxHp = v; } catch (e) {}
      try { const v = Number(p.level); if (Number.isFinite(v)) level = v; } catch (e) {}
      return {
        id: Number(p.id) || 0,
        raceId: Number(p.raceId) || 0,
        name: String(p.nameAuto || p.name || ''),
        baseName: String(p.name || ''),
        customName: String(p.customName || ''),
        level: level, curHp: curHp, maxHp: maxHp,
        isRentPet: !!p.isRentPet,
      };
    });
    let followPetId = null;
    try {
      if (typeof pd.getCurFollowPetId === 'function') {
        const v = Number(pd.getCurFollowPetId());
        if (Number.isFinite(v)) followPetId = v;
      }
    } catch (e) {}
    let gold = null;
    try {
      const ms = SC.getService('MoneyService');
      if (ms && typeof ms.getMoneyByMoneytpye === 'function') {
        const v = Number(ms.getMoneyByMoneytpye(1));
        if (Number.isFinite(v)) gold = v;
      }
    } catch (e) {}
    let isVip = null, vipAnniversary = null;
    try {
      const vs = SC.getService('VipService');
      if (vs && typeof vs.isVip === 'function') isVip = !!vs.isVip();
      if (vs && typeof vs.isVipAnniversaryNow === 'function') vipAnniversary = !!vs.isVipAnniversaryNow();
    } catch (e) {}
    resolve({
      ok: true, pets: pets, followPetId: followPetId,
      gold: gold, isVip: isVip, vipAnniversary: vipAnniversary,
    });
  } catch (err) {
    resolve({ __error: String((err && err.message) || err) });
  }
}))()"""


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


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    return None


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def heal_cost_for_pet(level: int | None, cur_hp: int | None, max_hp: int | None) -> int | None:
    if level is None or cur_hp is None or max_hp is None or max_hp <= 0:
        return None
    if cur_hp >= max_hp:
        return 0
    return int(math.ceil(0.4 * level * (max_hp - cur_hp) / max_hp))


def normalize_pet(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise RuntimeError(f"精灵条目不是对象：{item!r}")
    pet_id = _as_int(item.get("id"))
    if not pet_id or pet_id <= 0:
        raise RuntimeError(f"精灵缺少 id：{item!r}")
    level = _as_int(item.get("level"))
    cur_hp = _as_int(item.get("curHp"))
    max_hp = _as_int(item.get("maxHp"))
    is_rent = bool(item.get("isRentPet"))
    injured = bool(not is_rent and cur_hp is not None and max_hp is not None and cur_hp < max_hp)
    return {
        "id": pet_id,
        "raceId": _as_int(item.get("raceId")) or 0,
        "name": str(item.get("name") or ""),
        "baseName": str(item.get("baseName") or ""),
        "customName": str(item.get("customName") or ""),
        "level": level,
        "curHp": cur_hp,
        "maxHp": max_hp,
        "isRentPet": is_rent,
        "injured": injured,
        "healCost": heal_cost_for_pet(level, cur_hp, max_hp) if not is_rent else 0,
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取精灵基础状态失败：{error or raw!r}")
    pets_raw = raw.get("pets")
    if not isinstance(pets_raw, list):
        raise RuntimeError("精灵列表不是数组")
    pets = [normalize_pet(x) for x in pets_raw]
    follow = _as_int(raw.get("followPetId"))
    gold = _as_int(raw.get("gold"))
    is_vip = _as_bool(raw.get("isVip"))
    vip_anniversary = _as_bool(raw.get("vipAnniversary"))
    non_rent = [p for p in pets if not p["isRentPet"]]
    unknown_hp = [p["id"] for p in non_rent if p["curHp"] is None or p["maxHp"] is None or p["maxHp"] <= 0]
    injured = [p for p in non_rent if p["injured"]]
    return {
        "pets": pets,
        "count": len(pets),
        "nonRentCount": len(non_rent),
        "injured": injured,
        "injuredCount": len(injured),
        "unknownHpIds": unknown_hp,
        "totalHealCost": sum(int(p["healCost"] or 0) for p in injured),
        "followPetId": follow if follow is not None else 0,
        "followKnown": follow is not None,
        "gold": gold,
        "isVip": is_vip,
        "vipAnniversary": vip_anniversary,
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "count": state["count"],
        "nonRentCount": state["nonRentCount"],
        "injuredCount": state["injuredCount"],
        "unknownHpIds": state["unknownHpIds"],
        "totalHealCost": state["totalHealCost"],
        "followPetId": state["followPetId"],
        "followKnown": state["followKnown"],
        "gold": state["gold"],
        "isVip": state["isVip"],
        "vipAnniversary": state["vipAnniversary"],
        "pets": state["pets"],
    }


def _pet_by_id(state: dict[str, Any], pet_id: int) -> dict[str, Any] | None:
    for pet in state.get("pets") or []:
        if int(pet["id"]) == int(pet_id):
            return pet
    return None


def make_heal_plan(state: dict[str, Any]) -> dict[str, Any]:
    blocked: list[str] = []
    if state.get("unknownHpIds"):
        blocked.append(
            "以下背包精灵血量/上限未知，无法核算治疗费用："
            + ",".join(str(x) for x in state["unknownHpIds"])
        )
    injured = list(state.get("injured") or [])
    if not injured and not blocked:
        blocked.append("背包精灵已满血，无需治疗")
    cost = int(state.get("totalHealCost") or 0)
    request: dict[str, Any] | None = None
    mode = None
    if not blocked:
        if state.get("isVip") is True:
            mode = "vipQiQi"
            request = {
                "type": "xt", "ext": QQ_EXT, "cmd": CMD_QQ_VIP_HEAL, "payload": {},
            }
        elif state.get("vipAnniversary") is True:
            mode = "vipAnniversary"
            request = {
                "type": "xt", "ext": PET_EXT, "cmd": CMD_HEAL_BATCH, "payload": None,
            }
        elif state.get("isVip") is False:
            mode = "gold"
            gold = state.get("gold")
            if gold is None:
                blocked.append("金币余额未知，无法确认治疗费用")
            elif int(gold) < cost:
                blocked.append(f"金币不足：需要 {cost}，当前 {gold}")
            else:
                request = {
                    "type": "xt", "ext": PET_EXT, "cmd": CMD_HEAL_BATCH, "payload": None,
                }
        else:
            blocked.append("VIP 状态未知，无法确定治疗方式")
    return {
        "op": "heal",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "needsWrite": request is not None and not blocked,
        "mode": mode,
        "cost": cost,
        "goldBefore": state.get("gold"),
        "targets": [
            {
                "id": p["id"], "name": p["name"], "level": p["level"],
                "curHp": p["curHp"], "maxHp": p["maxHp"], "healCost": p["healCost"],
            }
            for p in injured
        ],
        "request": request,
    }


def make_follow_plan(state: dict[str, Any], pet_id: int | None) -> dict[str, Any]:
    blocked: list[str] = []
    request: dict[str, Any] | None = None
    if pet_id is None:
        blocked.append("缺少 --pet-id")
    elif pet_id < 0:
        blocked.append("--pet-id 必须为非负整数（0 表示取消跟随）")
    elif not state.get("followKnown"):
        blocked.append("当前跟随精灵状态未知")
    elif int(state.get("followPetId") or 0) == pet_id:
        blocked.append("已是当前跟随精灵" if pet_id > 0 else "当前没有跟随精灵")
    else:
        target = None
        if pet_id > 0:
            target = _pet_by_id(state, pet_id)
            if target is None:
                blocked.append(f"背包中找不到精灵 id={pet_id}")
            elif target["isRentPet"]:
                blocked.append(f"精灵 id={pet_id} 为租借精灵，不能设为跟随")
        if not blocked:
            request = {
                "type": "xt", "ext": PET_EXT, "cmd": CMD_SET_FOLLOW,
                "payload": {"id": int(pet_id)},
            }
            return {
                "op": "follow",
                "allowed": True,
                "blockedReasons": [],
                "needsWrite": True,
                "target": (
                    {"id": target["id"], "name": target["name"]} if target is not None else {"id": 0, "name": "取消跟随"}
                ),
                "followBefore": state.get("followPetId"),
                "request": request,
            }
    return {
        "op": "follow",
        "allowed": False,
        "blockedReasons": blocked,
        "needsWrite": False,
        "target": None,
        "followBefore": state.get("followPetId"),
        "request": None,
    }


def validate_pet_name(name: str | None) -> str | None:
    if name is None:
        return "缺少 --name"
    if not isinstance(name, str):
        return "--name 必须是字符串"
    if name.strip() == "":
        return "新名字不能为空"
    if any(ch in name for ch in "\r\n\t"):
        return "新名字不能包含换行或制表符"
    if any(ord(ch) < 32 for ch in name):
        return "新名字不能包含控制字符"
    if name != name.strip():
        return "新名字不能以空白开头或结尾"
    if len(name) > 40:
        return "新名字过长（最多 40 字符）"
    return None


def make_rename_plan(state: dict[str, Any], pet_id: int | None, name: str | None) -> dict[str, Any]:
    blocked: list[str] = []
    name_err = validate_pet_name(name)
    if name_err:
        blocked.append(name_err)
    target = None
    if pet_id is None:
        blocked.append("缺少 --pet-id")
    elif pet_id <= 0:
        blocked.append("--pet-id 必须为正整数")
    else:
        target = _pet_by_id(state, pet_id)
        if target is None:
            blocked.append(f"背包中找不到精灵 id={pet_id}")
        elif target["isRentPet"]:
            blocked.append(f"精灵 id={pet_id} 为租借精灵，不能改名")
        elif name is not None and target["name"] == name:
            blocked.append("新名字与当前名字相同")
    if blocked:
        return {
            "op": "rename",
            "allowed": False,
            "blockedReasons": blocked,
            "needsWrite": False,
            "nameBefore": target["name"] if target else None,
            "request": None,
        }
    assert pet_id is not None and name is not None
    return {
        "op": "rename",
        "allowed": True,
        "blockedReasons": [],
        "needsWrite": True,
        "nameBefore": target["name"],
        "request": {
            "type": "xt", "ext": PET_EXT, "cmd": CMD_CHANGE_NAME,
            "payload": {"petId": int(pet_id), "name": name},
        },
    }


def make_plan(op: str, state: dict[str, Any], pet_id: int | None = None,
              name: str | None = None) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "heal":
        return make_heal_plan(state)
    if op == "follow":
        return make_follow_plan(state, pet_id)
    if op == "rename":
        return make_rename_plan(state, pet_id, name)
    raise ValueError(f"未知 op：{op}")


def _classify_response(resp: Any, mode: str) -> dict[str, Any]:
    # rename 兼容缺失 r 但 r=0 视为失败；heal/follow 历史兼容 r=0/空串/缺失 r。
    return WRITE_UTILS.classify_write_resp(
        resp, require_r=False, allow_r_zero=(mode in ("heal", "follow")),
    )


def _response_error(resp: Any, mode: str) -> str | None:
    if mode not in ("rename", "heal", "follow"):
        return None
    status = _classify_response(resp, mode)
    if status["ok"]:
        return None

    def _r_text(r: Any) -> str:
        if mode == "rename":
            if _as_int(r) == NAME_CONFLICT_CODE:
                return "名字有违规字符，无法使用"
            return f"改名失败：r={r!r}"
        return f"操作失败：r={r!r}"

    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r", r_formatter=_r_text,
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


def pet_display_name(raw: dict[str, Any]) -> str:
    custom = str(raw.get("customName") or "").strip()
    if custom:
        return custom
    return str(raw.get("n") or raw.get("name") or "")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="精灵基础操作接口包装（治疗/跟随/改名；默认只读预览，写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "heal", "follow", "rename"], default="info",
                    help="info / heal / follow / rename")
    ap.add_argument("--pet-id", type=int, help="目标精灵 id（follow 可用 0 取消跟随）")
    ap.add_argument("--name", help="rename 的新名字")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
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

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-pet-basic/1",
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
            raw = client.eval(build_read_js())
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
        plan = make_plan(args.op, state, args.pet_id, args.name)
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "mode": plan.get("mode"),
                "cost": plan.get("cost"),
                "targets": len(plan.get("targets") or []),
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif args.op == "heal":
            current = read_state()
            replan = make_heal_plan(current)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法治疗"])
                )
                result["ok"] = False
            else:
                planned_targets = list(replan.get("targets") or [])
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "heal")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "heal")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"精灵治疗失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    bad = []
                    verified_pets = []
                    for target in planned_targets:
                        raw_pet = view_pet(int(target["id"]))
                        hp_after = _as_int(raw_pet.get("chp"))
                        max_hp = int(target["maxHp"])
                        if hp_after is None:
                            bad.append(f"id={target['id']} 回读缺少 chp")
                        elif hp_after < max_hp:
                            bad.append(f"id={target['id']} 回读 chp={hp_after} < maxHp={max_hp}")
                        else:
                            verified_pets.append({
                                "id": target["id"], "name": target["name"],
                                "hpBefore": target["curHp"], "hpAfter": hp_after, "maxHp": max_hp,
                            })
                    result["verification"] = {"mode": replan.get("mode"), "pets": verified_pets}
                    if bad:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(f"{prefix}精灵治疗回读校验失败：" + "；".join(bad))
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True
                        try:
                            result["stateAfter"] = summarize_state(read_state())
                        except Exception as exc:
                            result["stateAfterError"] = str(exc)
                        result["summary"] = {
                            "mode": replan.get("mode"),
                            "cost": replan.get("cost"),
                            "healedCount": len(verified_pets),
                            "pets": verified_pets,
                        }
                        result["ok"] = True
        elif args.op == "follow":
            current = read_state()
            replan = make_follow_plan(current, args.pet_id)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法设置跟随"])
                )
                result["ok"] = False
            else:
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "follow")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "follow")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"设置跟随失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    state_after = read_state()
                    target_id = int(args.pet_id or 0)
                    fpid_resp = _as_int(resp.get("fpid")) if isinstance(resp, dict) else None
                    follow_after = state_after.get("followPetId")
                    checks = []
                    if fpid_resp is not None and fpid_resp != target_id:
                        checks.append(f"回包 fpid={fpid_resp} 与目标 {target_id} 不一致")
                    if not state_after.get("followKnown"):
                        checks.append("回读跟随状态未知")
                    elif int(follow_after or 0) != target_id:
                        checks.append(f"回读 followPetId={follow_after} 与目标 {target_id} 不一致")
                    result["verification"] = {
                        "targetId": target_id, "followBefore": plan.get("followBefore"),
                        "responseFpid": fpid_resp, "followAfter": follow_after,
                    }
                    result["stateAfter"] = summarize_state(state_after)
                    if checks:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(f"{prefix}设置跟随回读校验失败：" + "；".join(checks))
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True
                        result["summary"] = {
                            "targetId": target_id, "followBefore": plan.get("followBefore"),
                            "followAfter": follow_after,
                        }
                        result["ok"] = True
        else:  # rename
            current = read_state()
            replan = make_rename_plan(current, args.pet_id, args.name)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法改名"])
                )
                result["ok"] = False
            else:
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "rename")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "rename")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"精灵改名失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    raw_pet = view_pet(int(args.pet_id or 0))
                    name_after = pet_display_name(raw_pet)
                    result["verification"] = {
                        "petId": int(args.pet_id or 0), "nameBefore": plan.get("nameBefore"),
                        "nameAfter": name_after, "targetName": args.name,
                    }
                    if name_after != args.name:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(
                            f"{prefix}精灵改名回读校验失败：回读名称 {name_after!r} 与目标 {args.name!r} 不一致"
                        )
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True
                        try:
                            result["stateAfter"] = summarize_state(read_state())
                        except Exception as exc:
                            result["stateAfterError"] = str(exc)
                        result["summary"] = {
                            "petId": int(args.pet_id or 0),
                            "nameBefore": plan.get("nameBefore"), "nameAfter": name_after,
                        }
                        result["ok"] = True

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
        for key in ("count", "injuredCount", "totalHealCost", "followPetId", "cost", "healedCount", "blockedReasons"):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())