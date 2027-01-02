"""活跃福利（1019_0/1019_1）奖励目录、状态归一、任选计划与 JS 构造核心。

从 `scripts/aoqi-urc.py` 迁入；脚本保留原始说明、可注入 API/拥有刷新/门禁入口、
写操作编排 `apply_select`、参数解析、CLI `main` 与静态兼容导出。
"""
from __future__ import annotations

import json
import os
from typing import Any

from aoqi import write_utils as WRITE_UTILS

URC_ACT_ID = 5606
CMD_INFO = "1019_0"
CMD_GAIN_BONUS = "1019_1"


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

def load_pet_acquire_module() -> Any:
    from aoqi import pet_acquire
    return pet_acquire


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
