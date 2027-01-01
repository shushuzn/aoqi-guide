#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""活跃福利（universalrewardscenter）TAB1 签到送福利标准接口包装。

协议：`1019_0 {ai:5606}` 读取签到状态、`1019_1 {ai:5606, bi, ch, ci}` 领取/自选；
自选 PetOpen/PetGain 时按官方 `pet-evo-config.json` 串接 `1022_1` 完成实际获得。
默认只读：`info` 查询状态，`select` 只生成预览计划；写操作必须显式
`--apply --user-said "<用户原话>"` 且提供 `kind:select` 任务契约 `--select-task`。
结果 JSON 只写仓库外。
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
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-urc.json")
DEFAULT_OWNED_PATH = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")

URC_ACT_ID = 5606
CMD_INFO = "1019_0"
CMD_GAIN_BONUS = "1019_1"

TAB1_REWARDS: list[dict[str, Any]] = [
    {"day": 1, "index": 0, "kind": "fixed", "desc": "经验*500000，蔚蓝色调昵称卡*1"},
    {"day": 2, "index": 1, "kind": "choice_pet", "desc": "SSS精灵任选（补偿：微灵星元*20000）"},
    {"day": 3, "index": 3, "kind": "fixed", "desc": "金币*20000，微灵星元*10000"},
    {"day": 4, "index": 4, "kind": "fixed", "desc": "金豆*6000，神觉源灵*500"},
    {"day": 5, "index": 5, "kind": "fixed", "desc": "聚星石*60，聚星精华*30"},
    {"day": 6, "index": 6, "kind": "fixed", "desc": "元魂觉醒碎片*25，经验元魂*50"},
    {"day": 7, "index": 7, "kind": "choice_pet", "desc": "SSS精灵任选（补偿：微灵星元*20000）"},
    {"day": 8, "index": 9, "kind": "fixed", "desc": "经验*500000，金币*20000"},
    {"day": 9, "index": 10, "kind": "fixed", "desc": "神·通灵师源兽*1,源兽碎片*25"},
    {"day": 10, "index": 11, "kind": "fixed", "desc": "金币*20000，微灵星元*10000"},
    {"day": 11, "index": 12, "kind": "fixed", "desc": "金豆*6000，神觉源灵*500"},
    {"day": 12, "index": 13, "kind": "fixed", "desc": "聚星石*60，聚星精华*30"},
    {"day": 13, "index": 14, "kind": "fixed", "desc": "元魂觉醒碎片*25，经验元魂*50"},
    {"day": 14, "index": 15, "kind": "choice_skin", "desc": "皮肤任选（补偿：皮肤碎片*100）"},
    {"day": 15, "index": 16, "kind": "fixed", "desc": "经验*500000，金币*20000"},
    {"day": 16, "index": 17, "kind": "fixed", "desc": "神圣命魂*1，金币*20000"},
    {"day": 17, "index": 18, "kind": "fixed", "desc": "金币*20000，微灵星元*10000"},
    {"day": 18, "index": 19, "kind": "fixed", "desc": "金豆*6000，神觉源灵*500"},
    {"day": 19, "index": 20, "kind": "fixed", "desc": "聚星石*60，聚星精华*30"},
    {"day": 20, "index": 21, "kind": "fixed", "desc": "元魂觉醒碎片*25，经验元魂*50"},
    {"day": 21, "index": 22, "kind": "choice_skin", "desc": "皮肤任选（补偿：皮肤碎片*100）"},
]

# 官方 `urctab1loginprize` 第 2/7 天 SSS 精灵任选池（simpleParams 顺序，ch 从 0 开始）。
CHOICE_PET_OPTIONS: list[dict[str, Any]] = [
    {"ch": 0, "kind": "PetOpen", "raceId": 6531, "name": "[灵初]溯游忆梦·弥梦离"},
    {"ch": 1, "kind": "PetOpen", "raceId": 6553, "name": "[灵初]玄冕圣璨·无烬"},
    {"ch": 2, "kind": "PetOpen", "raceId": 6561, "name": "[灵初]圣绽希望·夏因"},
    {"ch": 3, "kind": "PetOpen", "raceId": 6612, "name": "[灵初]殛魔御厄·安"},
    {"ch": 4, "kind": "PetGain", "raceId": 6641, "name": "[灵初]命尽葬神·我自不动"},
    {"ch": 5, "kind": "PetOpen", "raceId": 6711, "name": "[灵初]御鼎龙尊·圣主"},
    {"ch": 6, "kind": "PetOpen", "raceId": 6722, "name": "[灵初]乐律神音·音织"},
    {"ch": 7, "kind": "PetOpen", "raceId": 6780, "name": "[灵初]十字幻梦·妮卡"},
    {"ch": 8, "kind": "PetOpen", "raceId": 6840, "name": "[灵初]时溯王者·时空"},
    {"ch": 9, "kind": "PetOpen", "raceId": 6847, "name": "[灵初]炎统焚寂·次元龙"},
    {"ch": 10, "kind": "PetOpen", "raceId": 6862, "name": "[灵初]无终轮回·正理"},
    {"ch": 11, "kind": "PetOpen", "raceId": 6917, "name": "[灵初]幽忆凝愁·弥梦离"},
    {"ch": 12, "kind": "PetOpen", "raceId": 6940, "name": "[灵初]永夜迷魇·维蕾塔"},
    {"ch": 13, "kind": "PetOpen", "raceId": 7061, "name": "[灵初]绮梦沉沦·盖西瑞"},
    {"ch": 14, "kind": "PetOpen", "raceId": 6989, "name": "[灵初]不移之月·影月"},
    {"ch": 15, "kind": "Material", "raceId": 0, "name": "微灵星元*20000"},
]


def _load_module(name: str, filename: str) -> Any:
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402


def load_api_module():
    return api_client


def load_preclaim_module() -> Any:
    return _load_module("aoqi_preclaim_urc", "aoqi-preclaim-refresh.py")


def load_pet_acquire_module() -> Any:
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import pet_acquire
    return pet_acquire


WRITE_UTILS = WRITE_UTILS


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def build_info_js(wait_ms: int = 8000) -> str:
    cfg = {"waitMs": max(1000, int(wait_ms)), "ai": URC_ACT_ID, "cmd": CMD_INFO}
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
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
    const ext = A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'
      ? A.ExtMap.getExtNameFromCmd(cfg.cmd) : '';
    if (!ext) { finish({ __error: '无法解析扩展名: ' + cfg.cmd }); return; }
    sock.sendXtMessage(ext, cfg.cmd, { ai: cfg.ai });
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def build_xt_js(cmd: str, payload: dict[str, Any], wait_ms: int = 8000, with_ci: bool = False) -> str:
    cfg = {
        "cmd": cmd, "payload": payload,
        "waitMs": max(1000, int(wait_ms)), "withCi": bool(with_ci),
    }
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
    const ext = A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'
      ? A.ExtMap.getExtNameFromCmd(cfg.cmd) : '';
    if (!ext) { finish({ __error: '无法解析扩展名: ' + cfg.cmd }); return; }
    sock.sendXtMessage(ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError("活跃福利状态回包不是对象")
    if raw.get("__error"):
        raise RuntimeError(f"活跃福利状态读取失败：{raw.get('__error')}")
    if raw.get("__timeout"):
        raise RuntimeError("活跃福利状态读取超时")
    if _as_int(raw.get("r")) != 1:
        raise RuntimeError(f"活跃福利状态读取失败：server r={raw.get('r')!r}")
    login_day = _as_int(raw.get("ld"))
    if login_day is None or login_day < 0:
        raise RuntimeError(f"活跃福利状态缺少合法登录天数 ld={raw.get('ld')!r}")
    days: list[dict[str, Any]] = []
    for cfg in TAB1_REWARDS:
        block = raw.get(f"b{cfg['index']}")
        if block is not None and not isinstance(block, dict):
            raise RuntimeError(f"活跃福利 b{cfg['index']} 不是对象")
        claimed = bool(isinstance(block, dict) and block.get("oo") is True)
        unlocked = int(cfg["day"]) <= login_day
        days.append({
            "day": int(cfg["day"]), "index": int(cfg["index"]), "kind": cfg["kind"],
            "desc": cfg["desc"], "claimed": claimed, "unlocked": unlocked,
            "claimable": bool(unlocked and not claimed),
        })
    return {
        "activity": "活跃福利", "tab": "签到送福利", "actId": URC_ACT_ID,
        "loginDay": login_day,
        "days": days,
        "claimedCount": sum(1 for d in days if d["claimed"]),
        "claimableDays": [
            {"day": d["day"], "index": d["index"], "kind": d["kind"], "desc": d["desc"]}
            for d in days if d["claimable"]
        ],
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "activity": state["activity"], "tab": state["tab"],
        "loginDay": state["loginDay"],
        "claimedCount": state["claimedCount"],
        "claimableDays": state["claimableDays"],
        "choiceDays": [
            {"day": d["day"], "index": d["index"], "desc": d["desc"],
             "claimed": d["claimed"], "claimable": d["claimable"]}
            for d in state["days"] if d["kind"] == "choice_pet"
        ],
    }


def load_owned_cache(path: str) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {"available": False, "error": f"拥有精灵缓存不存在：{path}", "pets": []}
    try:
        data = WRITE_UTILS.load_json_object(path, label="拥有精灵缓存")
        pets = data.get("pets")
        if not isinstance(pets, list):
            raise ValueError("pets 必须是数组")
        out: list[dict[str, Any]] = []
        for idx, p in enumerate(pets):
            if not isinstance(p, dict):
                raise ValueError(f"pets[{idx}] 必须是对象")
            rid = _as_int(p.get("raceId"))
            if rid is None or rid <= 0:
                continue
            pid = _as_int(p.get("id")) or 0
            out.append({
                "id": pid, "raceId": rid, "name": str(p.get("name") or ""),
                "level": _as_int(p.get("level")) or 0, "bag": str(p.get("bag") or ""),
            })
        return {"available": True, "error": None, "pets": out, "path": path}
    except Exception as exc:
        return {"available": False, "error": str(exc), "pets": [], "path": path}


def split_owned(pets: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pack = [p for p in pets if str(p.get("bag") or "") != "vip"]
    warehouse = [p for p in pets if str(p.get("bag") or "") == "vip"]
    return pack, warehouse


def option_aliases(opt: dict[str, Any]) -> list[str]:
    name = str(opt.get("name") or "")
    stripped = name
    if stripped.startswith("[") and "]" in stripped:
        stripped = stripped.split("]", 1)[1].strip()
    out = [name, stripped]
    race = int(opt.get("raceId") or 0)
    if race > 0:
        out.extend([f"{opt['kind']}:{race}", str(race)])
    return [x for x in out if x]


def select_options(pets: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    owned_races = {int(p["raceId"]) for p in (pets or []) if _as_int(p.get("raceId"))}
    out: list[dict[str, Any]] = []
    for opt in CHOICE_PET_OPTIONS:
        o = dict(opt)
        race = int(o.get("raceId") or 0)
        o["label"] = str(o.get("name") or "")
        o["owned"] = bool(race and race in owned_races) if pets is not None else None
        out.append(o)
    return out


def make_select_plan(state: dict[str, Any], *, day: int | None, option: int | None = None,
                     race: int | None = None, choice: str | None = None,
                     pets: list[dict[str, Any]] | None = None,
                     owned_available: bool | None = None) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "select", "allowed": False, "blockedReasons": [], "needsWrite": False,
        "options": select_options(pets),
    }
    if day is None:
        plan["blockedReasons"].append("--op select 必须提供 --select-day（SSS 精灵任选为第 2/7 天）")
        return plan
    reward = next((d for d in state["days"] if int(d["day"]) == int(day)), None)
    if reward is None:
        plan["blockedReasons"].append(f"签到第 {day} 天不存在")
        return plan
    plan["reward"] = {k: reward[k] for k in ("day", "index", "kind", "desc", "claimed", "unlocked")}
    if reward["claimed"]:
        plan["blockedReasons"].append(f"签到第 {day} 天奖励已领取")
        return plan
    if not reward["unlocked"]:
        plan["blockedReasons"].append(
            f"签到第 {day} 天尚未解锁（当前登录第 {state['loginDay']} 天）"
        )
        return plan
    if reward["kind"] != "choice_pet":
        plan["blockedReasons"].append(f"当前包装仅支持第 2/7 天 SSS 精灵任选，不支持第 {day} 天 {reward['kind']}")
        return plan

    chosen: dict[str, Any] | None = None
    if option is not None:
        hit = next((o for o in CHOICE_PET_OPTIONS if int(o["ch"]) == int(option)), None)
        if hit is None:
            plan["blockedReasons"].append(f"选项下标越界：ch={option}（可选 0..{len(CHOICE_PET_OPTIONS) - 1}）")
            return plan
        chosen = hit
    elif race is not None:
        hits = [o for o in CHOICE_PET_OPTIONS if int(o.get("raceId") or 0) == int(race)]
        if len(hits) != 1:
            plan["blockedReasons"].append(f"选项中未匹配到唯一 raceId={race}")
            return plan
        chosen = hits[0]
    elif choice:
        hits = [o for o in CHOICE_PET_OPTIONS if str(choice).strip() in option_aliases(o)]
        if len(hits) != 1:
            plan["blockedReasons"].append(f"选项中未匹配到唯一选项名称：{choice}")
            return plan
        chosen = hits[0]
    else:
        plan["blockedReasons"].append("选择领取必须提供 --select-option / --select-race / --select-choice")
        return plan
    if race is not None and option is not None and int(chosen.get("raceId") or 0) != int(race):
        plan["blockedReasons"].append(
            f"--select-race={race} 与 --select-option={option} 不一致（选项 raceId={chosen.get('raceId')}）"
        )
        return plan
    if choice and str(choice).strip() not in option_aliases(chosen):
        plan["blockedReasons"].append(f"选项名称不匹配：已选 {chosen.get('name')}，传入 {choice}")
        return plan
    kind = str(chosen["kind"])
    race_id = int(chosen.get("raceId") or 0)
    if owned_available is False and pets is None:
        plan["blockedReasons"].append("拥有精灵缓存不可用，无法核验目标精灵是否已拥有")
        return plan
    if pets is not None:
        owned_hit = next((p for p in pets if int(p.get("raceId") or 0) == race_id), None) if race_id else None
        if kind in ("PetOpen", "PetGain") and owned_hit is not None:
            plan["blockedReasons"].append(
                f"目标精灵已拥有（raceId={race_id}，{owned_hit.get('name') or ''}），禁止重复选择"
            )
            return plan

    pet_meta: dict[str, Any] | None = None
    if kind in ("PetOpen", "PetGain"):
        pack, warehouse = split_owned(pets or [])
        pet_acquire = load_pet_acquire_module()
        pet_meta, err = pet_acquire.resolve_pet_acquisition(
            kind, race_id, pack, warehouse, label=str(chosen.get("name") or ""),
        )
        if err:
            plan["blockedReasons"].append(err)
            return plan
    elif kind != "Material":
        plan["blockedReasons"].append(f"不支持的选项类型：{kind}")
        return plan

    guard_choice = str(choice or chosen.get("name") or "").strip()
    if guard_choice.startswith("选TA："):
        guard_choice = guard_choice[4:].strip()
    target = {
        "kind": "select",
        "slot": f"活跃福利签到第{day}天SSS精灵任选",
        "day": int(day), "serverIndex": int(reward["index"]),
        "desc": reward["desc"], "label": str(chosen.get("name") or ""),
        "choice": str(chosen.get("name") or ""), "guardChoice": guard_choice,
        "selectKind": kind, "raceId": race_id, "option": int(chosen["ch"]),
        "request": {
            "cmd": CMD_GAIN_BONUS,
            "payload": {"ai": URC_ACT_ID, "bi": int(reward["index"]), "ch": int(chosen["ch"])},
            "withCi": True,
        },
        "petChoice": pet_meta,
    }
    if pet_meta:
        target["acquire"] = {
            "kind": pet_meta.get("kind"), "evoType": pet_meta.get("evoType"),
            "directNew": pet_meta.get("directNew"), "ch": pet_meta.get("ch"),
            "pi": pet_meta.get("pi"), "evi": pet_meta.get("evi"),
        }
    plan["target"] = target
    plan["allowed"] = True
    plan["needsWrite"] = True
    return plan


def verify_claim_state(state: dict[str, Any], target: dict[str, Any]) -> tuple[bool, str | None]:
    day = int(target.get("day") or 0)
    reward = next((d for d in state["days"] if int(d["day"]) == day), None)
    if reward is None:
        return False, f"回读缺少签到第 {day} 天奖励状态"
    if reward.get("claimed") is not True:
        return False, f"回读签到第 {day} 天奖励仍为未领取"
    return True, None


def guard_select_step(task_path: str, choice: str) -> str:
    if not os.path.isfile(task_path):
        raise RuntimeError(f"任务契约文件不存在：{task_path}")
    guard = os.path.join(HERE, "aoqi-op-guard.py")
    surface = str(choice).strip()
    if not surface.startswith("选TA："):
        surface = f"选TA：{surface}"
    proc = subprocess.run(
        [sys.executable, guard, "step", "--task", task_path, "--surface", surface],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"
        raise RuntimeError(f"任务契约 step 校验失败：{detail}")
    return (proc.stdout or "").strip()


def read_live_owned_snapshot(client: Any, preclaim: Any, wait_ms: int,
                              owned_cache: str, *, source: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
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


def _classify(resp: Any) -> dict[str, Any]:
    return WRITE_UTILS.classify_write_resp(resp, require_r=True)


def _response_error(resp: Any, status: dict[str, Any]) -> str:
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回失败 r=None",
        r_formatter=lambda r: f"服务器返回失败 r={r}",
    )


def apply_select(result: dict[str, Any], args: argparse.Namespace, client: Any,
                 read_state: Any) -> None:
    preclaim = load_preclaim_module()
    pet_acquire = load_pet_acquire_module()
    try:
        live_pets, refresh = read_live_owned_snapshot(
            client, preclaim, args.wait_ms, args.owned_cache, source="aoqi-urc select preclaim",
        )
        result["ownedRefresh"] = refresh
    except Exception as exc:
        result["errors"].append(f"写前拥有精灵实时刷新/校验失败，已中止写入：{exc}")
        result["ok"] = False
        return

    current = read_state()
    plan = make_select_plan(
        current, day=args.select_day, option=args.select_option, race=args.select_race,
        choice=args.select_choice, pets=live_pets, owned_available=True,
    )
    result["plan"] = plan
    if not plan.get("allowed"):
        result["blocked"] = True
        result["blockedReasons"] = plan.get("blockedReasons") or []
        result["ok"] = True
        return
    target = plan["target"]
    try:
        guard_select_step(args.select_task, target["guardChoice"])
    except Exception as exc:
        result["errors"].append(str(exc))
        result["ok"] = False
        return

    req = target["request"]
    resp = client.eval(build_xt_js(req["cmd"], req["payload"], args.wait_ms, bool(req.get("withCi"))))
    status = _classify(resp)
    result["writes"].append({
        "kind": "selectClaim", "day": target["day"], "option": target["option"],
        "choice": target["choice"], "request": req, "response": resp, "class": status,
    })
    result["writeAttempted"] += 1
    if status["ok"]:
        result["writeOk"] += 1
    elif status["ambiguous"]:
        result["ambiguousWrite"] += 1
    if status.get("definiteFail"):
        result["errors"].append(f"{target['label']} 写请求失败：{_response_error(resp, status)}")
        result["ok"] = False
        return

    time.sleep(max(0, args.throttle_ms) / 1000.0)
    state_after = read_state()
    result["stateAfter"] = summarize_state(state_after)
    claim_ok, claim_err = verify_claim_state(state_after, target)
    if not claim_ok:
        prefix = "写响应不确定且" if status["ambiguous"] else ""
        result["errors"].append(f"{target['label']} {prefix}回读校验失败：{claim_err}")
        result["ok"] = False
        return
    if status["ambiguous"]:
        result["ambiguousConfirmedWrite"] += 1

    kind = target["selectKind"]
    evo_ok = True
    if kind == "PetOpen":
        try:
            acc = pet_acquire.apply_pet_acquisition(
                {"petChoice": target.get("petChoice")}, client, args.wait_ms, args.throttle_ms,
            )
        except Exception as exc:
            acc = {"ok": False, "errors": [f"1022_1 调用异常：{exc}"], "writeAttempted": 0,
                   "writeOk": 0, "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0, "evolution": None}
        evo = acc.get("evolution") if isinstance(acc, dict) else None
        result["writes"].append({
            "kind": "petOpen", "raceId": target["raceId"], "plan": target.get("petChoice"),
            "response": (evo or {}).get("resp") if isinstance(evo, dict) else None,
            "errors": list(acc.get("errors") or []),
            "writeAttempted": int(acc.get("writeAttempted") or 0),
            "writeOk": int(acc.get("writeOk") or 0),
            "ambiguousWrite": int(acc.get("ambiguousWrite") or 0),
            "ambiguousConfirmedWrite": int(acc.get("ambiguousConfirmedWrite") or 0),
            "verified": bool(acc.get("ok")),
        })
        result["writeAttempted"] += int(acc.get("writeAttempted") or 0)
        result["writeOk"] += int(acc.get("writeOk") or 0)
        result["ambiguousWrite"] += int(acc.get("ambiguousWrite") or 0)
        result["ambiguousConfirmedWrite"] += int(acc.get("ambiguousConfirmedWrite") or 0)
        if not acc.get("ok"):
            evo_ok = False
            result["errors"].append(
                "目标精灵 1022_1 后续校验失败：" + "；".join(acc.get("errors") or ["未知原因"])
            )
        else:
            after_pets = (evo or {}).get("afterPets") if isinstance(evo, dict) else None
            if not isinstance(after_pets, list) or not any(
                _as_int(p.get("raceId")) == int(target["raceId"]) for p in after_pets if isinstance(p, dict)
            ):
                evo_ok = False
                result["errors"].append(f"写后背包/仓库未找到目标精灵 raceId={target['raceId']}")
            else:
                try:
                    after_refresh = preclaim.refresh_owned_from_snapshot(
                        {"ok": True, "errors": [], "pets": after_pets},
                        out_path=args.owned_cache, source="aoqi-urc select after",
                    )
                    result["ownedRefreshAfter"] = after_refresh
                except Exception as exc:
                    result["warnings"].append(f"写后拥有缓存刷新失败：{exc}")
                    result["cacheStale"] = True
    elif kind == "PetGain":
        try:
            after_pets, after_refresh = read_live_owned_snapshot(
                client, preclaim, args.wait_ms, args.owned_cache, source="aoqi-urc select after",
            )
            result["ownedRefreshAfter"] = after_refresh
            if not any(_as_int(p.get("raceId")) == int(target["raceId"]) for p in after_pets):
                evo_ok = False
                result["errors"].append(f"写后实时背包/仓库未找到目标精灵 raceId={target['raceId']}")
        except Exception as exc:
            evo_ok = False
            result["errors"].append(f"写后拥有精灵实时快照失败：{exc}")
    elif kind == "Material":
        try:
            after_pets, after_refresh = read_live_owned_snapshot(
                client, preclaim, args.wait_ms, args.owned_cache, source="aoqi-urc select after",
            )
            result["ownedRefreshAfter"] = after_refresh
        except Exception as exc:
            result["warnings"].append(f"写后拥有缓存刷新失败：{exc}")
            result["cacheStale"] = True

    if evo_ok:
        result["verified"] = True
        result["applied"] = True
        result["ok"] = True
        result["summary"] = {
            "applied": {"day": target["day"], "label": target["label"],
                        "raceId": target["raceId"], "selectKind": kind,
                        "option": target["option"]},
            "choice": target["choice"],
        }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="活跃福利 TAB1 签到送福利接口包装（默认只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "select"], default="info", help="info / select")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--select-day", type=int, help="签到自选奖励的天数（SSS 精灵任选为第 2/7 天）")
    ap.add_argument("--select-choice", help="界面选项名称（如「选TA：...」中的文字）")
    ap.add_argument("--select-race", type=int, help="目标精灵 raceId")
    ap.add_argument("--select-option", type=int, help="官方选项下标 ch（0..15，15 为材料补偿）")
    ap.add_argument("--select-task", help="自选任务契约 JSON（aoqi-op-guard.py 任务文件，放在仓库外）")
    ap.add_argument("--owned-cache", default=DEFAULT_OWNED_PATH,
                    help=f"拥有精灵缓存路径（默认 {DEFAULT_OWNED_PATH}）")
    ap.add_argument("--offline", action="store_true", help="离线读取 --state-file 仅做只读预览")
    ap.add_argument("--state-file", help="离线状态 JSON（1019_0 原始回包）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="相邻写请求间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.op == "select":
        if args.select_day is None:
            print("错误：--op select 必须提供 --select-day", file=sys.stderr)
            return 2
        if args.apply:
            if not str(args.select_choice or "").strip():
                print("错误：--op select --apply 必须提供 --select-choice（界面选项名）", file=sys.stderr)
                return 2
            if not str(args.select_task or "").strip() or not os.path.isfile(args.select_task):
                print("错误：--op select --apply 必须提供存在的 --select-task 任务契约文件", file=sys.stderr)
                return 2
    if args.offline and args.apply:
        print("错误：--offline 离线模式仅支持只读预览，不能 --apply", file=sys.stderr)
        return 2
    if args.offline and not args.state_file:
        print("错误：--offline 必须提供 --state-file", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
        owned_path = WRITE_UTILS.assert_outside_repo(args.owned_cache, label="拥有缓存路径", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-urc/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
        "summary": {},
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            with open(args.state_file, encoding="utf-8") as f:
                raw = json.load(f)
            state = normalize_state(raw)
        else:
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
                raw = client.eval(build_info_js(args.wait_ms))
                timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
                return normalize_state(raw)

            state = read_state()

        result["stateBefore"] = summarize_state(state)
        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
            result["plan"] = {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
        else:
            owned = load_owned_cache(owned_path)
            pets = owned["pets"] if owned.get("available") else None
            plan = make_select_plan(
                state, day=args.select_day, option=args.select_option, race=args.select_race,
                choice=args.select_choice, pets=pets, owned_available=bool(owned.get("available")),
            )
            result["plan"] = plan
            result["ownedCache"] = {
                "available": bool(owned.get("available")), "error": owned.get("error"),
                "petCount": len(pets or []),
            }
            if not args.apply:
                result["ok"] = True
                if plan.get("blockedReasons"):
                    result["blocked"] = True
                result["summary"] = {
                    "wouldWrite": bool(plan.get("needsWrite")),
                    "blockedReasons": plan.get("blockedReasons") or [],
                    "target": plan.get("target"),
                    "options": plan.get("options") or [],
                }
            elif not plan.get("allowed"):
                result["ok"] = True
                result["blocked"] = True
                result["blockedReasons"] = plan.get("blockedReasons") or []
                result["summary"] = {"blockedReasons": result["blockedReasons"]}
            else:
                apply_select(result, args, client, read_state)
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
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        s = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        if "loginDay" not in s:
            print(f"info：失败（{'; '.join(result.get('errors') or ['未取得状态'])}）")
        else:
            print(f"活跃福利签到：登录第 {s['loginDay']} 天，已领 {s['claimedCount']} 项，"
                  f"可领 {len(s.get('claimableDays') or [])} 项")
            for d in s.get("claimableDays") or []:
                print(f"  - 第 {d['day']} 天（bi={d['index']}）：{d['desc']}")
    elif args.op == "select" and not args.apply:
        plan = result.get("plan") or {}
        target = plan.get("target")
        if target:
            print(f"活跃福利自选预览：第 {target['day']} 天 {target['label']}，ch={target['option']}")
        else:
            print("活跃福利自选预览：阻断")
        for opt in plan.get("options") or []:
            suffix = ""
            if opt.get("owned") is True:
                suffix = " [已拥有]"
            print(f"  ch={opt['ch']} {opt['kind']} {opt['raceId']} {opt['name']}{suffix}")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.apply:
        print(f"活跃福利领取：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')} "
              f"applied={result.get('applied')}")
        if (result.get("summary") or {}).get("applied"):
            print(f"  已选：{result['summary']['applied'].get('label')} "
                  f"(raceId={result['summary']['applied'].get('raceId')})")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    elif result.get("errors"):
        print(f"{args.op}：失败（{'; '.join(result.get('errors') or [])}）")
    for msg in result.get("warnings") or []:
        print(f"警告：{msg}", file=sys.stderr)
    return WRITE_UTILS.result_exit_code(bool(result.get("ok")), bool(result.get("cacheStale")), False)


if __name__ == "__main__":
    raise SystemExit(main())
