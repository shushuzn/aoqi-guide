"""每日签到与每日活跃奖励接口核心实现。

从 `scripts/aoqi-daily.py` 迁入的只读、计划、JS 构造与筛选逻辑；
写操作 CLI 与可注入 `load_api_module` 仍留在脚本入口。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from typing import Any

REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
HERE = os.path.join(REPO, "scripts")

from aoqi import (  # noqa: E402,F401
    api_client,
    pet_evo,
    preclaim,
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402,F401

REPO = os.path.realpath(os.path.join(HERE, ".."))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.domain.daily import (  # noqa: E402,F401
    DAILY_CMD_INFO,
    SIGN_ACT_ID,
    SIGN_CMD_BONUS,
    SIGN_CMD_INFO,
    SIGN_EXT,
    make_claim_plan,
    make_sign_plan,
    normalize_bag_pets,
    normalize_state,
    summarize_state,
)
from aoqi.domain.daily import (  # noqa: E402,F401
    normalize_daily_state as normalize_daily_state,
)
from aoqi.domain.daily import (  # noqa: E402,F401
    normalize_sign_state as normalize_sign_state,
)
from aoqi.domain.daily_select import (  # noqa: E402,F401
    SIGN_COMMON_ENHANCE_COMBO,
    SIGN_COMMON_ENHANCE_RACES,
    SIGN_PET_RACE_IDS,
    build_sign_select_options,
    sign_option_aliases,
)
from aoqi.domain.daily_verify import (  # noqa: E402,F401
    item_still_claimable,
    validate_live_strengthen_target,
    verify_claim_item,
    verify_live_pet_owned,
    verify_select_claim_opened,
    verify_sign_write,
)

DAILY_ERRORS = {
    -4: "已经获得了这个奖励",
    -2: "参数有误",
    -3: "活跃值不够",
    -12345: "今天有点疲劳，明天再来领取",
}

def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None

DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-daily.json")

DEFAULT_OWNED_PATH = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")

PET_EVO_CONFIG_PATH = os.path.join(REPO, "docs", "data", "pet-evo-config.json")

DEFAULT_OWNED_MAX_AGE_SEC = 24 * 3600

def load_pet_evo_module() -> Any:
    return pet_evo

def load_preclaim_module() -> Any:
    return preclaim

_PET_ACQUIRE_MOD: Any = None

def _load_pet_acquire_utils() -> Any:
    global _PET_ACQUIRE_MOD
    if _PET_ACQUIRE_MOD is None:
        repo = REPO
        if repo not in sys.path:
            sys.path.insert(0, repo)
        from aoqi import pet_acquire
        _PET_ACQUIRE_MOD = pet_acquire
    return _PET_ACQUIRE_MOD

def load_pet_evo_config(path: str | None = None) -> dict:
    return _load_pet_acquire_utils().load_pet_evo_config(path or PET_EVO_CONFIG_PATH)

def _owned_cache_freshness(scanned_at: Any, *, now: dt.datetime | None = None,
                            max_age_sec: int = DEFAULT_OWNED_MAX_AGE_SEC) -> dict[str, Any]:
    out: dict[str, Any] = {"scannedAt": scanned_at, "ageSec": None, "stale": None}
    limit = WRITE_UTILS.validate_age_limit(max_age_sec, allow_none=False, allow_zero=True,
                                            label="max_age_sec")
    if not isinstance(scanned_at, str) or not scanned_at.strip():
        return out
    ts = WRITE_UTILS.parse_utc_timestamp(scanned_at)
    if ts is None:
        out["stale"] = True
        return out
    ref = now or dt.datetime.now(dt.timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=dt.timezone.utc)
    else:
        ref = ref.astimezone(dt.timezone.utc)
    diff_sec = (ref - ts).total_seconds()
    if diff_sec < -300:
        out["ageSec"] = int(diff_sec)
        out["stale"] = True
        return out
    age = max(0, int(diff_sec))
    out["ageSec"] = age
    out["stale"] = age > limit
    return out

def load_owned_pets(path: str | None = None) -> tuple[list[dict[str, Any]], dict]:
    """读取拥有精灵缓存，保留实例 id/raceId/name/level/bag 供 PetOpen 前置核验。"""
    path = path or DEFAULT_OWNED_PATH
    info: dict[str, Any] = {
        "path": os.path.abspath(path) if path else "",
        "available": False, "petCount": 0, "totalPets": 0,
        "scannedAt": None, "ageSec": None, "stale": None, "error": None,
    }
    if not path or not os.path.isfile(path):
        info["error"] = "拥有精灵缓存不存在"
        return [], info
    try:
        data = WRITE_UTILS.load_json_file(path, label="拥有精灵缓存")
    except ValueError as exc:
        info["error"] = str(exc)
        return [], info
    if isinstance(data, dict):
        raw_pets = data.get("pets")
        if not isinstance(raw_pets, list):
            info["error"] = f"拥有精灵缓存缺少 pets 列表：{path}"
            return [], info
    elif isinstance(data, list):
        raw_pets = data
    else:
        info["error"] = f"拥有精灵缓存必须是对象或数组：{path}"
        return [], info
    pets: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str]] = set()
    for index, p in enumerate(raw_pets):
        if not isinstance(p, dict):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项必须是对象：{path}"
            return [], info
        raw_rid = p.get("raceId", p.get("race"))
        if raw_rid is None or raw_rid == "":
            continue
        if isinstance(raw_rid, bool):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项 raceId 非法：{path}"
            return [], info
        try:
            rid = int(raw_rid)
        except (TypeError, ValueError):
            info["error"] = f"拥有精灵缓存 pets 第 {index} 项 raceId 非法：{path}"
            return [], info
        if rid <= 0:
            continue
        pid = _as_int(p.get("id")) or 0
        bag = str(p.get("bag") or "")
        key = (pid, rid, bag)
        if key in seen:
            continue
        seen.add(key)
        pets.append({
            "id": pid, "raceId": rid,
            "name": str(p.get("name") or ""),
            "level": _as_int(p.get("level")) or 0,
            "bag": bag,
        })
    scanned_at = data.get("scannedAt") if isinstance(data, dict) else None
    info.update(_owned_cache_freshness(scanned_at))
    info["available"] = True
    info["petCount"] = len({p["raceId"] for p in pets})
    info["totalPets"] = len(pets)
    return pets, info

def load_owned_races(path: str | None = None) -> tuple[set[int] | None, dict]:
    """读取拥有精灵缓存中的 raceId 集合；缺失或损坏时返回 None。"""
    pets, info = load_owned_pets(path)
    if not info.get("available"):
        return None, info
    return {p["raceId"] for p in pets}, info

def build_read_js(wait_ms: int = 8000) -> str:
    js = f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const waitMs = {max(1000, int(wait_ms))};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
__PET_DATA_HELPERS__
  function xt(cmd, payload) {{
    return new Promise((res) => {{
      let done = false;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
        clearTimeout(timer);
        res(v);
      }};
      const on = (e) => finish((e && e.params) ? e.params : (e || {{}}));
      const timer = setTimeout(() => finish({{ __timeout: true }}), waitMs);
      try {{
        sock.addEventListener(cmd, on);
        const ext = A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'
          ? A.ExtMap.getExtNameFromCmd(cmd) : '';
        if (!ext) {{ finish({{ __error: '无法解析扩展名: ' + cmd }}); return; }}
        sock.sendXtMessage(ext, cmd, payload || {{}});
      }} catch (err) {{ finish({{ __error: String((err && err.message) || err) }}); }}
    }});
  }}
  (async () => {{
    const sign = await xt('{SIGN_CMD_INFO}', {{ ai: {SIGN_ACT_ID} }});
    const daily = await xt('{DAILY_CMD_INFO}', {{}});
    const petRaces = {json.dumps(SIGN_PET_RACE_IDS)};
    const petNames = {{}};
    const bagPets = [];
    let reachComboError = null;
    let bagPetsError = null;
    try {{
      const dictSvc = A.ServiceContainer && typeof A.ServiceContainer.getService === 'function'
        ? A.ServiceContainer.getService('PetDictionaryDataService') : null;
      if (dictSvc && typeof dictSvc.getDataItemByRaceId === 'function') {{
        for (const rid of petRaces) {{
          try {{
            const item = dictSvc.getDataItemByRaceId(rid);
            if (item) petNames[String(rid)] = String(item.name || item.orgName || '');
          }} catch (e2) {{}}
        }}
      }}
    }} catch (e) {{}}
    try {{
      const petSvc = A.ServiceContainer && typeof A.ServiceContainer.getService === 'function'
        ? A.ServiceContainer.getService('PetDataService') : null;
      const comboSvc = A.ServiceContainer && typeof A.ServiceContainer.getService === 'function'
        ? A.ServiceContainer.getService('StrengthenComboService') : null;
      let comboItem = null;
      try {{
        if (A.StrengthenComboItem && typeof A.StrengthenComboItem.createByString === 'function') {{
          comboItem = A.StrengthenComboItem.createByString({json.dumps(SIGN_COMMON_ENHANCE_COMBO)});
        }}
      }} catch (e3) {{}}
      if (!petSvc || typeof petSvc.getMyPets !== 'function') {{
        throw new Error('PetDataService.getMyPets 不可用');
      }}
      const raceSet = new Set(petRaces);
      let myPets = null;
      let lastPetErr = null;
      const petDeadline = Date.now() + Math.max(waitMs * 4, 30000);
      while (Date.now() <= petDeadline) {{
        try {{
          const list = petSvc.getMyPets(0, false);
          if (Array.isArray(list)) {{ myPets = list; break; }}
          lastPetErr = new Error('PetDataService.getMyPets 返回值不是数组');
        }} catch (ePet) {{
          lastPetErr = ePet;
        }}
        await sleep(250);
      }}
      if (!myPets) {{
        throw new Error((lastPetErr && lastPetErr.message) || '等待 PetDataService 精灵数据超时');
      }}
      await ensurePetDataHydrated(petSvc);
      if (comboSvc && comboItem && typeof comboSvc.checkPetIsReachCombo === 'function') {{
        const comboProbe = myPets.find((p) => Number(p.level || p._nLevel || 0) >= 100
          && raceSet.has(Number(p.raceId || p._nRaceId || 0))) || myPets[0];
        const comboDeadline = Date.now() + Math.max(waitMs * 2, 15000);
        while (comboProbe && Date.now() <= comboDeadline) {{
          try {{
            comboSvc.checkPetIsReachCombo(comboProbe, comboItem);
            break;
          }} catch (eProbe) {{
            await sleep(250);
          }}
        }}
      }}
      for (const p of myPets) {{
        try {{
          const pid = Number(p.id || p._nPetId || 0);
          const rid = Number(p.raceId || p._nRaceId || 0);
          const lvl = Number(p.level || p._nLevel || 0);
          if (!Number.isInteger(pid) || pid <= 0 || !Number.isInteger(rid) || rid <= 0 || !Number.isFinite(lvl) || lvl < 0) {{
            if (!bagPetsError) bagPetsError = '背包精灵记录非法：id=' + pid + ' raceId=' + rid + ' level=' + lvl;
            continue;
          }}
          if (!raceSet.has(rid)) continue;
          const rec = {{
            id: pid, raceId: rid,
            name: String(p.name || p._sName || ''),
            level: lvl,
            bag: 'pack',
          }};
          try {{
            if (!(comboSvc && comboItem && typeof comboSvc.checkPetIsReachCombo === 'function')) {{
              throw new Error('StrengthenCombo 校验服务或配置不可用');
            }}
            rec.reachCombo = !!comboSvc.checkPetIsReachCombo(p, comboItem);
          }} catch (e4) {{
            rec.reachCombo = null;
            rec.reachComboError = String((e4 && e4.message) || e4);
            if (!reachComboError) reachComboError = rec.reachComboError;
          }}
          bagPets.push(rec);
        }} catch (e5) {{
          if (!bagPetsError) bagPetsError = '读取背包精灵失败：' + String((e5 && e5.message) || e5);
        }}
      }}
    }} catch (e) {{
      if (!bagPetsError) bagPetsError = String((e && e.message) || e);
    }}
    resolve({{ ok: !bagPetsError, error: bagPetsError, sign: sign, daily: daily, petNames: petNames,
               bagPets: bagPets, reachComboError: reachComboError }});
  }})();
}}))()"""
    return js.replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS, 1)

def build_xt_js(ext: str, cmd: str, payload: dict[str, Any], wait_ms: int = 8000,
                with_change_set: bool = False) -> str:
    cfg = {
        "ext": ext, "cmd": cmd, "payload": payload,
        "waitMs": max(1000, int(wait_ms)), "withCi": bool(with_change_set),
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
    sock.sendXtMessage(cfg.ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))

def sign_pet_index(race_id: int) -> int | None:
    try:
        return SIGN_PET_RACE_IDS.index(int(race_id))
    except (ValueError, TypeError):
        return None

def make_select_plan(sign_state: dict[str, Any], *, index: int | None = None,
                     choice: str | None = None, race: int | None = None,
                     option: int | None = None, pet_id: int | None = None,
                     prereq_id: int | None = None,
                     owned_path: str | None = None) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "select", "allowed": False, "blockedReasons": [],
        "needsWrite": False, "pendingSelect": [], "options": [], "target": None,
    }
    pending = [p for p in sign_state.get("prizes") or []
               if p.get("kind") == "select" and p.get("eligible") and p.get("claimed") is False]
    plan["pendingSelect"] = [
        {"day": p["day"], "serverIndex": p["serverIndex"], "desc": p["desc"]} for p in pending
    ]
    if index is None:
        if not pending:
            plan["blockedReasons"].append("当前没有可领取的签到任选奖励")
        else:
            plan["allowed"] = True
        return plan
    prize = next((p for p in (sign_state.get("prizes") or [])
                  if int(p.get("serverIndex", -1)) == int(index)), None)
    if prize is None:
        plan["blockedReasons"].append(f"签到奖励 serverIndex={index} 不存在")
    elif prize.get("kind") != "select":
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天不是任选奖励")
    elif not prize.get("eligible"):
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天尚未达到（当前签到 {sign_state.get('signDays')} 天）")
    elif prize.get("claimed") is True:
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天奖励已领取")
    elif prize.get("claimed") is not False:
        plan["blockedReasons"].append(f"签到第 {prize.get('day')} 天领取状态无法确认（缺少 b{prize.get('serverIndex')}.oo）")
    if plan["blockedReasons"]:
        return plan
    day = int(prize["day"])
    even_day = day in (2, 4, 6, 8, 10)
    evo_config: dict = {}
    owned_pets: list[dict[str, Any]] = []
    owned_races: set[int] | None = None
    if not even_day:
        evo_config = load_pet_evo_config()
        owned_pets, owned_info = load_owned_pets(owned_path)
        owned_races = ({int(p["raceId"]) for p in owned_pets}
                       if owned_info.get("available") else None)
        plan["ownedCache"] = owned_info
    options = build_sign_select_options(
        day, sign_state.get("petNames"), sign_state=sign_state,
        evo_config=evo_config, owned_races=owned_races,
    )
    plan["options"] = options
    candidate_pets: list[dict] = []
    if even_day:
        allowed_races = set(SIGN_COMMON_ENHANCE_RACES)
        for p in normalize_bag_pets(sign_state.get("bagPets")):
            pid = int(p["id"])
            rid = int(p["raceId"])
            if rid not in allowed_races:
                continue
            reach = p.get("reachCombo")
            rec = {
                "id": pid, "raceId": rid, "name": p["name"],
                "level": int(p["level"]),
                "reachCombo": reach if isinstance(reach, bool) else None,
            }
            if p.get("reachComboError"):
                rec["reachComboError"] = str(p.get("reachComboError"))
            candidate_pets.append(rec)
        plan["candidatePets"] = candidate_pets
        plan["candidatePetCount"] = len(candidate_pets)
    chosen = None
    if race is not None and int(race) <= 0:
        plan["blockedReasons"].append(f"--select-race={race} 必须为正整数 raceId")
        return plan
    if option is not None:
        if 0 <= int(option) < len(options):
            chosen = options[int(option)]
        else:
            plan["blockedReasons"].append(
                f"签到第 {prize['day']} 天选项下标越界：{option}（可选 0..{len(options) - 1}）"
            )
    elif race is not None:
        if even_day and int(race) in SIGN_COMMON_ENHANCE_RACES:
            chosen = options[0]
            plan["selectedRaceId"] = int(race)
        else:
            hits = [o for o in options if o.get("raceId") == int(race)]
            if len(hits) == 1:
                chosen = hits[0]
            else:
                plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项中没有 raceId={race} 的精灵")
    elif choice:
        text = str(choice).strip()
        hits = [o for o in options if text in sign_option_aliases(o)]
        if len(hits) == 1:
            chosen = hits[0]
        elif not hits:
            plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项中未匹配到：{text}")
        else:
            plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项名称不唯一：{text}")
    if race is not None and option is not None and chosen is not None:
        if even_day and chosen.get("kind") == "CommonEnhancePrize":
            if int(race) not in SIGN_COMMON_ENHANCE_RACES:
                plan["blockedReasons"].append(
                    f"--select-race={race} 不在神运极品官方候选 raceId 列表中"
                )
            else:
                plan["selectedRaceId"] = int(race)
        elif chosen.get("raceId") != int(race):
            plan["blockedReasons"].append(
                f"--select-race={race} 与 --select-option={option} 不一致（选项 raceId={chosen.get('raceId')}）"
            )
    if plan["blockedReasons"]:
        return plan
    if chosen is None:
        if choice:
            plan["blockedReasons"].append(f"签到第 {prize['day']} 天选项中未匹配到：{choice}")
        else:
            plan["allowed"] = True
            plan["blockedReasons"] = []
        return plan
    aliases = sign_option_aliases(chosen)
    if choice and str(choice).strip() not in aliases:
        plan["blockedReasons"].append(f"选项名称不匹配：已选 {chosen['label']}，传入 {choice}")
        return plan
    if chosen.get("available") is False:
        plan["blockedReasons"].append(
            f"选项不可选：{chosen.get('blockedReason') or '状态未知'}"
        )
        return plan
    if pet_id is not None and chosen.get("kind") != "CommonEnhancePrize":
        plan["blockedReasons"].append("--select-pet-id 仅适用于神运极品选项（ch=0）")
        return plan
    if prereq_id is not None and not (
        chosen.get("kind") == "PetOpen" and chosen.get("evoType") in (2, 3)
    ):
        plan["blockedReasons"].append("--select-prereq-id 仅适用于 PetOpen evoType=2/3 选项")
        return plan
    choice_out = str(chosen.get("label") or "").strip()
    if not choice_out:
        plan["blockedReasons"].append("缺少 --select-choice 选项名称")
        return plan
    target_pet: dict | None = None
    evo_plan: dict[str, Any] | None = None
    guard_choice = choice_out
    with_ci = True
    if chosen.get("kind") == "CommonEnhancePrize":
        selected_race = plan.get("selectedRaceId")
        sel_pet = None
        if pet_id is not None:
            sel_pet = next((p for p in candidate_pets if int(p["id"]) == int(pet_id)), None)
            if sel_pet is None:
                plan["blockedReasons"].append(
                    f"--select-pet-id={pet_id} 不在背包神运极品候选精灵中"
                    "（仅支持背包精灵；仓库精灵需先取回背包并重扫）"
                )
        elif selected_race is not None:
            matches = [p for p in candidate_pets if int(p["raceId"]) == int(selected_race)]
            if len(matches) == 1:
                sel_pet = matches[0]
            elif not matches:
                plan["blockedReasons"].append(f"背包候选精灵中没有 raceId={selected_race} 的精灵")
            else:
                ids = ",".join(str(p["id"]) for p in matches)
                plan["blockedReasons"].append(
                    f"raceId={selected_race} 在背包候选中有 {len(matches)} 只，"
                    f"请用 --select-pet-id 指定实例（{ids}）"
                )
        else:
            plan["blockedReasons"].append(
                "神运极品选项需用 --select-pet-id 指定背包目标精灵实例（可配合 --select-race 校验）"
            )
        if sel_pet is not None:
            reach = sel_pet.get("reachCombo")
            if reach is True:
                plan["blockedReasons"].append(
                    f"目标精灵 {sel_pet.get('name') or sel_pet['raceId']}(id={sel_pet['id']}) "
                    "已达到神运极品养成，不能再选择神运极品；可改选材料补偿"
                )
            elif reach is not False:
                detail = sel_pet.get("reachComboError")
                plan["blockedReasons"].append(
                    f"目标精灵 {sel_pet.get('name') or sel_pet['raceId']}(id={sel_pet['id']}) "
                    "的神运极品达成状态无法确认（reachCombo="
                    f"{reach!r}{'；' + detail if detail else ''}），禁止写入"
                )
            if selected_race is not None and int(sel_pet["raceId"]) != int(selected_race):
                plan["blockedReasons"].append(
                    f"--select-race={selected_race} 与目标精灵 raceId={sel_pet['raceId']} 不一致"
                )
        if plan["blockedReasons"]:
            return plan
        if sel_pet is None:
            return plan
        target_pet = sel_pet
        pet_name = str(target_pet.get("name") or f"raceId={target_pet['raceId']}")
        payload = {
            "ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]),
            "ch": int(chosen["option"]), "pi": int(target_pet["id"]),
        }
        label = (f"签到第 {day} 天神运极品：{pet_name}"
                 f"(id={target_pet['id']}, raceId={target_pet['raceId']})")
        guard_choice = f"{choice_out}（{pet_name} id={target_pet['id']}）"
        race_id = int(target_pet["raceId"])
        pet_index = None
    elif chosen.get("kind") == "PetOpen":
        race_id = int(chosen.get("raceId") or 0)
        pet_index = sign_pet_index(race_id)
        entry = evo_config.get(str(race_id)) if isinstance(evo_config, dict) else None
        if not isinstance(entry, dict):
            plan["blockedReasons"].append(f"缺少 raceId={race_id} 的官方 evo 配置，无法生成 1022_1 请求")
            return plan
        try:
            pet_evo = load_pet_evo_module()
            evo_type = entry.get("evoType")
            if evo_type == 1:
                evo_arg: int | None = -1
            elif evo_type in (2, 3):
                if prereq_id is not None:
                    pred = next((p for p in owned_pets
                                 if int(p.get("id") or 0) == int(prereq_id)), None)
                    if pred is None:
                        plan["blockedReasons"].append(
                            f"--select-prereq-id={prereq_id} 不在拥有缓存中，无法确认前置实例"
                        )
                        return plan
                    required = [int(x) for x in (entry.get("requiredRaces") or [])]
                    if int(pred.get("raceId") or 0) not in required:
                        plan["blockedReasons"].append(
                            f"--select-prereq-id={prereq_id} 的 raceId={pred.get('raceId')} "
                            f"不在官方 requiredRaces={required} 中"
                        )
                        return plan
                    if int(pred.get("id") or 0) <= 0:
                        plan["blockedReasons"].append(
                            f"--select-prereq-id={prereq_id} 缺少有效实例 id"
                        )
                        return plan
                    evo_arg = int(prereq_id)
                else:
                    evo_arg = None
            else:
                plan["blockedReasons"].append(f"不支持的 PetOpen evoType={evo_type!r}")
                return plan
            evo_plan = pet_evo.plan_evolve(entry, owned_pets, race_id, evo_arg)
            if evo_plan.get("mode") == "evolve" and int(evo_plan.get("pi") or 0) <= 0:
                plan["blockedReasons"].append(
                    "拥有缓存缺少前置实例 id，请用 --select-prereq-id 指定，"
                    "或先刷新拥有缓存后重试"
                )
                return plan
        except Exception as exc:
            plan["blockedReasons"].append(f"PetOpen 进化计划不可用：{exc}")
            return plan
        payload = {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]), "ch": int(chosen["option"])}
        label = f"签到第 {day} 天任选：{choice_out}"
        guard_choice = choice_out
    elif chosen.get("kind") == "Material" and even_day:
        payload = {
            "ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]),
            "ch": int(chosen["option"]), "pi": -1,
        }
        label = f"签到第 {day} 天任选：{choice_out}"
        guard_choice = choice_out
        race_id = 0
        pet_index = None
    else:
        payload = {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"]), "ch": int(chosen["option"])}
        label = f"签到第 {day} 天任选：{choice_out}"
        guard_choice = choice_out
        race_id = int(chosen.get("raceId") or 0)
        pet_index = sign_pet_index(race_id)
    item: dict[str, Any] = {
        "kind": "signSelect",
        "index": int(prize["serverIndex"]),
        "day": day,
        "desc": prize["desc"],
        "label": label,
        "choice": choice_out,
        "guardChoice": guard_choice,
        "selectKind": chosen.get("kind"),
        "raceId": race_id,
        "option": int(chosen["option"]),
        "petIndex": pet_index,
        "request": {
            "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_BONUS,
            "payload": payload, "withCi": with_ci,
        },
    }
    if target_pet is not None:
        item["petId"] = int(target_pet["id"])
        item["petName"] = str(target_pet.get("name") or "")
        item["targetPet"] = target_pet
    elif chosen.get("kind") == "PetOpen":
        item["evoType"] = chosen.get("evoType")
        item["evoPlan"] = evo_plan
        item["prereqExplicit"] = bool(prereq_id is not None)
        if evo_plan and evo_plan.get("mode") == "evolve":
            item["prereqId"] = int(evo_plan.get("pi") or 0)
    elif even_day and chosen.get("kind") == "Material":
        item["petId"] = -1
    plan["target"] = item
    plan["allowed"] = True
    plan["needsWrite"] = True
    return plan

def make_plan(op: str, state: dict[str, Any], *, select_index: int | None = None,
              select_choice: str | None = None, select_race: int | None = None,
              select_option: int | None = None, select_pet_id: int | None = None,
              select_prereq_id: int | None = None,
              select_owned_path: str | None = None) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "sign":
        return make_sign_plan(state["sign"])
    if op == "claim":
        return make_claim_plan(state["sign"], state["daily"])
    if op == "select":
        return make_select_plan(
            state["sign"], index=select_index, choice=select_choice,
            race=select_race, option=select_option, pet_id=select_pet_id,
            prereq_id=select_prereq_id, owned_path=select_owned_path,
        )
    raise ValueError(f"未知 op：{op}")

def guard_select_step(task_path: str, choice: str) -> str:
    if not os.path.isfile(task_path):
        raise RuntimeError(f"任务契约文件不存在：{task_path}")
    guard = os.path.join(HERE, "aoqi-op-guard.py")
    surface = str(choice).strip()
    if not surface.startswith("选TA："):
        surface = f"选TA：{surface}"
    cmd = [sys.executable, guard, "step", "--task", task_path, "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"
        raise RuntimeError(f"任务契约 step 校验失败：{detail}")
    return (proc.stdout or "").strip()

def _classify_response(resp: Any, strict_one: bool = False) -> dict[str, Any]:
    # 非 strict 写命令历史兼容 r=0/空串/缺失 r；strict 仅认可 r=1。
    return WRITE_UTILS.classify_write_resp(
        resp, require_r=strict_one, allow_r_zero=not strict_one,
    )

def _response_error(resp: Any, strict_one: bool = False) -> str | None:
    status = _classify_response(resp, strict_one=strict_one)
    if status["ok"]:
        return None

    def _r_text(r: Any) -> str:
        try:
            code = int(r)
        except Exception:
            return f"服务器返回失败 r={r!r}"
        return DAILY_ERRORS.get(code, f"服务器返回失败 r={code}")

    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回失败 r=None", r_formatter=_r_text,
    )

def read_live_owned_snapshot(client: Any, preclaim: Any, wait_ms: int,
                              timings: dict[str, float], owned_cache: str,
                              *, source: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """实时读取背包+仓库并刷新拥有缓存；快照异常/为空/写入失败直接抛错，调用方须零写入中止。"""
    t0 = time.time()
    snapshot = client.eval(preclaim.build_owned_read_js(wait_ms))
    timings["snapshotSec"] = round(timings.get("snapshotSec", 0.0) + time.time() - t0, 2)
    if not isinstance(snapshot, dict):
        raise RuntimeError("实时拥有精灵快照不是对象")
    errors = [str(x) for x in (snapshot.get("errors") or []) if str(x)]
    if not snapshot.get("ok") or errors:
        raise RuntimeError("；".join(errors) or "实时拥有精灵快照 ok=false")
    pets = preclaim.snapshot_pets(snapshot)
    if not pets:
        raise RuntimeError("实时背包+仓库快照为空")
    refresh = preclaim.refresh_owned_from_snapshot(
        snapshot, out_path=owned_cache, source=source,
    )
    return pets, refresh

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="每日签到与每日活跃奖励接口包装（只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "sign", "claim", "select"], default="info",
                    help="info / sign / claim / select")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--select-task", help="签到自选任务契约 JSON（aoqi-op-guard.py 任务文件，放在仓库外）")
    ap.add_argument("--select-index", type=int, help="签到任选奖励 serverIndex（即第 N 天奖励档位 1..10）")
    ap.add_argument("--select-choice", help="运行契约 step 的界面选项名称（如「选TA：...」中的文字）")
    ap.add_argument("--select-race", type=int, help="目标精灵 raceId（按官方选项表匹配 ch）")
    ap.add_argument("--select-option", type=int, help="官方选项下标 ch（0..80/1，含材料补偿项）")
    ap.add_argument("--select-pet-id", type=int,
                    help="神运极品选项（偶数天 ch=0）的背包目标精灵实例 id（写入 pi）")
    ap.add_argument("--select-prereq-id", type=int,
                    help="PetOpen evoType=2 选项的前置精灵实例 id（1022_1 的 pi）；省略自动选择最优前置")
    ap.add_argument("--owned-cache", default=DEFAULT_OWNED_PATH,
                    help=f"拥有精灵缓存路径（PetOpen 预览校验与写前实时刷新，默认 {DEFAULT_OWNED_PATH}）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="相邻写请求间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap

