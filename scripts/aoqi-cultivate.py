#!/usr/bin/env python3
"""用游戏接口培养单只精灵（支持经验池升级、金币天赋培养、星神槽升级、星轮点亮、源兽神觉、元魂、专精与装备养成）。

默认只读预览：读取精灵当前等级、经验池、目标等级与预计经验消耗；只有用户点名并
显式传入 ``--apply`` 时才调用 ``PetExpPoolService.levelUp`` 写入，并在写入后回读
精灵等级、战力与经验池余额做校验。账号结果只写到仓库外，不提交入库。

用法::

    # 经验池升级只读预览（推荐先跑）
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --headless --chromium /usr/local/bin/chromium

    # 金币天赋培养只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --headless --chromium /usr/local/bin/chromium

    # 星神槽升级只读预览（step=升一级，max=升到该槽上限）
    python3 scripts/aoqi-cultivate.py --pet 184 --op stargod --slot 0 --stargod-mode step \
        --headless --chromium /usr/local/bin/chromium

    # 星轮点亮只读预览（默认第一条仍有未点亮星迹的链）
    python3 scripts/aoqi-cultivate.py --pet 184 --op starwheel \
        --headless --chromium /usr/local/bin/chromium

    # 源兽神觉升星 / 升阶只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op source --source-part star \
        --headless --chromium /usr/local/bin/chromium

    # 元魂升级只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op badge --slot 0 \
        --headless --chromium /usr/local/bin/chromium

    # 专精升级只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op proficient \
        --headless --chromium /usr/local/bin/chromium

    # 装备（源兽）装配只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op equipment --slot 0 --equipment-define-id 1 \
        --headless --chromium /usr/local/bin/chromium

    # 装备（源兽）吸收经验只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op equipment --slot 0 --equipment-action absorb \
        --equipment-materials 1:1,7:1 --headless --chromium /usr/local/bin/chromium

    # 用户点名后执行写入
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --apply \
        --headless --chromium /usr/local/bin/chromium
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --apply \
        --headless --chromium /usr/local/bin/chromium

退出码：0=预览成功或升级已确认，2=前置条件不满足/写入失败，1=参数或连接错误。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_cultivate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_policy():
    path = os.path.join(HERE, "aoqi-cultivation-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivation_policy_for_cultivate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
POLICY = _load_policy()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate.json")
DEFAULT_CDP = "http://127.0.0.1:9333"
UPGRADE_TYPES = POLICY.FLAG_VALUE_CHOICES["--type"]
MAX_LEVEL = 120
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_BLOCKED = 2
TALENT_GOLD_COST_LIST = POLICY.TALENT_GOLD_COST_LIST
TALENT_HIGHER_GIFT_GOLD_COST = POLICY.TALENT_HIGHER_GIFT_GOLD_COST
TALENT_GOLD_LEVEL_BY = POLICY.TALENT_GOLD_LEVEL_BY
TALENT_DAILY_LIMIT = 999
TALENT_INFO_CMD = "2_1_15_0"
TALENT_CULTIVATE_CMD = "2_1_14"
TALENT_EXT = "PJXExtension"
TALENT_STAR_CMD = "2_1_27"
TALENT_STAR_EXCHANGE_DIAMOND = 20
TALENT_STAR_RECOMBINE_GOLD = 1000
TALENT_STAR_MAX_LEVEL = 6
STARGOD_SLOT_UPGRADE_CMD = "2_4_2"
STARGOD_EQUIP_CMD = "2_4_E"
STARGOD_UNLOAD_CMD = "2_4_F"
STARGOD_UNLOCK_PACK_CMD = "2_4_Z"
STARGOD_SLOT_UPGRADE_COST = POLICY.STARGOD_SLOT_UPGRADE_COST
STARGOD_MIN_USABLE_QUALITY = POLICY.STARGOD_MIN_USABLE_QUALITY
STARGOD_EXP_ITEM_ID = 90
STARGOD_EXP_ITEM_NAME = "微灵星元"
STARGOD_UNLOCK_ITEM_ID = 3090
STARGOD_UNLOCK_ITEM_NAME = "摘星神器"
STARGOD_PACK_INIT_SPACE = 4
STARGOD_PACK_UNLOCK_COSTS = (
    (20, 0), (20, 0), (20, 0), (0, 19),
    (0, 29), (0, 29), (0, 29), (0, 29), (0, 29), (0, 29),
    (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39),
    (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39), (0, 39),
)
EXPERIENCE_FRUIT_CATALOG = os.path.join(HERE, "data", "experience-fruits.json")
STARWHEEL_LIGHT_CMD = "2_42_1"
STARWHEEL_TWINKLE_CMD = "2_42_2"
STARWHEEL_BREAKTHROUGH_CMD = "2_42_5"
SOURCE_STAR_UPGRADE_CMD = "2_44_1"
SOURCE_STAGE_UPGRADE_CMD = "2_44_2"
BADGE_UPGRADE_CMD = "2_40_1"
BADGE_ACTIVATE_CMD = "2_40_2"
PROFICIENT_SELECT_CMD = "2_1_U"
PROFICIENT_UPGRADE_CMD = "2_1_V"
PROFICIENT_FRUIT_ID = 1098
PROFICIENT_COST_KEEP = {0: 0, 1: 1, 2: 2, 3: 4, 4: 7, 5: 12, 6: 18, 7: 25, 8: 35, 9: 45, 10: 60}
PROFICIENT_UP_ODDS = [100, 85, 70, 50, 45, 39, 39, 39, 39, 39]
EQUIPMENT_EQUIP_CMD = "2_32_2"
EQUIPMENT_LEVELUP_CMD = "2_32_3"
EQUIPMENT_ABSORB_CMD = "2_32_7"
EQUIPMENT_BREAK_CMD = "2_32_10"
EQUIPMENT_BREAK_STONE_TYPE = 4
EQUIPMENT_BREAK_STONE_ID = 1350
EQUIPMENT_GOLD_BEAN_ID = 33
EQUIPMENT_REPLACE_COST = (
    (500, 100, 100, 100, 100, 100),
    (1000, 500, 100, 100, 100, 100),
    (1500, 1000, 500, 100, 100, 100),
    (2000, 1500, 1000, 500, 100, 100),
    (2500, 2000, 1500, 1000, 500, 100),
    (3000, 2500, 2000, 1500, 1000, 500),
)


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_cultivate", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"找不到接口脚本：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_chromium(explicit: str | None) -> str | None:
    return load_api_module().find_chromium(explicit)


def compute_target_level(current_level: int, upgrade_type: str, max_level: int = MAX_LEVEL) -> int:
    """按 one / ten / max 计算目标等级。"""
    if upgrade_type not in UPGRADE_TYPES:
        raise ValueError(f"不支持的升级类型：{upgrade_type}")
    if upgrade_type == "one":
        return min(current_level + 1, max_level)
    if upgrade_type == "ten":
        return min(current_level + 10, max_level)
    return max_level


def make_plan(pet: dict, upgrade_type: str, exp_pool: int, exp_current: int,
              exp_target: int, max_level: int = MAX_LEVEL) -> dict:
    """把当前状态与经验表整理成只读可核验的升级计划。"""
    current_level = int(pet.get("level") or 0)
    target_level = compute_target_level(current_level, upgrade_type, max_level)
    cost = max(0, int(exp_target) - int(exp_current))
    feasible = current_level < max_level and cost <= int(exp_pool)
    errors = []
    if current_level >= max_level:
        errors.append(f"精灵已满级：{current_level}/{max_level}")
    elif cost > int(exp_pool):
        errors.append(f"经验池不足：需要 {cost}，当前 {int(exp_pool)}")
    return {
        "operation": "levelup",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "upgradeType": upgrade_type,
        "levelBefore": current_level,
        "targetLevel": target_level,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "expPoolBefore": int(exp_pool),
        "expCurrentThreshold": int(exp_current),
        "expTargetThreshold": int(exp_target),
        "expCost": cost,
        "expPoolAfter": int(exp_pool) - cost,
        "feasible": feasible,
        "errors": errors,
    }


def _call_ok(client, service: str, method: str, *args, timeout_ms: int = 20000, **kwargs):
    res = client.call(service, method, *args, timeout_ms=timeout_ms, **kwargs)
    if not isinstance(res, dict) or not res.get("ok"):
        detail = res.get("error") if isinstance(res, dict) else str(res)
        raise RuntimeError(f"{service}.{method} 调用失败：{detail}")
    return res


def read_exp_pool(client, timeout_ms: int = 20000) -> int:
    """先等待经验池服务回调就绪，再读余额。"""
    _call_ok(client, "PetExpPoolService", "getInfo", callback=True, callback_at=0,
             wait_for="callback", timeout_ms=timeout_ms)
    res = _call_ok(client, "PetExpPoolService", "getMyExp", timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError("经验池余额为空，PetExpPoolService 尚未完成初始化")
    return int(value)


def load_experience_fruit_catalog(path: str = EXPERIENCE_FRUIT_CATALOG) -> list[dict]:
    """读取经验果官方目录（含单颗转换到经验池的 switchExp 值）。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = []
    for raw in data.get("items") or []:
        iid = int(raw.get("id") or 0)
        name = str(raw.get("name") or "").strip()
        switch_exp = int(raw.get("switchExp") or 0)
        if iid <= 0 or not name or switch_exp <= 0:
            raise ValueError(f"经验果目录条目缺少 id/name/switchExp：{raw}")
        items.append({"id": iid, "name": name, "switchExp": switch_exp})
    if not items:
        raise ValueError("经验果目录为空")
    return items


def build_exp_fruit_read_js(items: list[dict]) -> str:
    cfg = {"items": [{"id": int(x["id"]), "name": x["name"]} for x in items]}
    return r"""
(() => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], items: []};
  if (!A || !A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function') {
    out.errors.push('AQLib.ActUtil.getMyMaterilaById 不可用');
    return out;
  }
  for (const it of cfg.items) {
    try {
      const v = A.ActUtil.getMyMaterilaById(4, Number(it.id));
      if (v === null || v === undefined) {
        out.items.push({id: it.id, name: it.name, count: null});
        out.errors.push('读取失败：4:' + it.id + ' ' + it.name);
      } else {
        out.items.push({id: it.id, name: it.name, count: Number(v)});
      }
    } catch (e) {
      out.items.push({id: it.id, name: it.name, count: null});
      out.errors.push('读取异常：4:' + it.id + ' ' + ((e && e.message) || String(e)));
    }
  }
  out.ok = out.errors.length === 0;
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))).strip()


def read_exp_fruits(client, timeout_ms: int = 20000) -> list[dict]:
    """读取全部经验果库存并与目录的 switchExp 合并；读取失败直接报错，禁止当作 0。"""
    catalog = load_experience_fruit_catalog()
    res = client.eval(build_exp_fruit_read_js(catalog))
    if not isinstance(res, dict) or not res.get("ok"):
        errors = (res or {}).get("errors") if isinstance(res, dict) else None
        detail = "；".join(errors or []) if errors else str(res)
        raise RuntimeError(f"经验果库存读取失败：{detail}")
    by_id = {}
    for entry in res.get("items") or []:
        if not isinstance(entry, dict):
            continue
        try:
            iid = int(entry.get("id") or 0)
            count = entry.get("count")
            if iid <= 0 or count is None:
                continue
            by_id[iid] = int(count)
        except (TypeError, ValueError):
            continue
    out = []
    for it in catalog:
        if it["id"] not in by_id:
            raise RuntimeError(f"经验果库存缺少条目：4:{it['id']} {it['name']}")
        out.append({**it, "count": by_id[it["id"]]})
    return out


def make_exp_convert_plan(exp_pool: int, exp_items: list[dict], target_gain: int) -> dict:
    """生成经验果转换计划：按单颗经验值从大到小贪心凑够目标经验（只取整颗）。"""
    target_gain = int(target_gain or 0)
    errors = []
    if target_gain <= 0:
        errors.append(f"目标转换经验必须为正数：{target_gain}")
        return {"operation": "exp-convert", "feasible": False, "targetGain": target_gain,
                "totalGain": 0, "expPoolBefore": int(exp_pool), "expPoolAfter": int(exp_pool),
                "selected": [], "payload": "", "errors": errors}
    remaining = target_gain
    selected = []
    for it in sorted(exp_items, key=lambda x: (-int(x["switchExp"]), int(x["id"]))):
        if remaining <= 0:
            break
        stock = int(it.get("count") or 0)
        per = int(it.get("switchExp") or 0)
        if stock <= 0 or per <= 0:
            continue
        take = min(stock, (remaining + per - 1) // per)
        if take <= 0:
            continue
        gain = take * per
        selected.append({
            "id": int(it["id"]),
            "name": it["name"],
            "countBefore": stock,
            "take": take,
            "countAfter": stock - take,
            "switchExp": per,
            "gain": gain,
        })
        remaining -= gain
    total_gain = sum(x["gain"] for x in selected)
    if remaining > 0:
        errors.append(f"经验果不足：还差 {remaining} 经验（可用合计 {total_gain}）")
    payload = "#".join(f"{x['id']}:{x['take']}" for x in selected if x["take"] > 0)
    feasible = remaining <= 0 and bool(selected)
    return {
        "operation": "exp-convert",
        "targetGain": target_gain,
        "totalGain": total_gain,
        "expPoolBefore": int(exp_pool),
        "expPoolAfter": int(exp_pool) + total_gain,
        "selected": selected,
        "payload": payload,
        "feasible": feasible,
        "errors": errors if not feasible else [],
    }


def run_exp_convert_task(client, target_gain: int | None, apply: bool,
                         settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    """预览或执行经验果转经验池；仅显式 apply 才调用 PetExpPoolService.switchExp。"""
    out = init_write_fields({"ok": False, "applied": False, "op": "exp-convert", "plan": None,
                             "after": None, "delta": None, "errors": []})
    try:
        exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
        items_before = read_exp_fruits(client, timeout_ms=timeout_ms)
        available = sum(int(x["count"]) * int(x["switchExp"]) for x in items_before)
        target = int(target_gain) if target_gain is not None else available
        plan = make_exp_convert_plan(exp_before, items_before, target)
    except Exception as exc:
        out["errors"].append(f"{type(exc).__name__}: {exc}")
        return out
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    resp = call_service_write(client, "PetExpPoolService", "switchExp", plan["payload"],
                              callback=True, callback_at=1, wait_for="callback", timeout_ms=timeout_ms)
    status = record_write_status(out, resp, require_r=False)
    if status["definiteFail"]:
        out["errors"].append(f"经验果转换被服务端拒绝（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    try:
        exp_after = read_exp_pool(client, timeout_ms=timeout_ms)
        items_after = read_exp_fruits(client, timeout_ms=timeout_ms)
    except Exception as exc:
        out["errors"].append(f"{type(exc).__name__}: {exc}")
        return finish_after_write(out, status, verified=False)
    after_by_id = {int(x["id"]): int(x["count"]) for x in items_after}
    expected_after = {int(x["id"]): int(x["countBefore"]) - int(x["take"]) for x in plan["selected"]}
    for x in plan["selected"]:
        got = after_by_id.get(int(x["id"]))
        want = expected_after[int(x["id"])]
        if got != want:
            out["errors"].append(
                f"经验果回读不一致：{x['name']}(4:{x['id']}) 期望 {want}，实际 {got}")
    exp_delta = int(exp_after) - int(exp_before)
    if exp_delta != int(plan["totalGain"]):
        out["errors"].append(
            f"经验池回读不一致：期望增加 {plan['totalGain']}，实际增加 {exp_delta}")
    out["after"] = {"expPool": int(exp_after), "fruits": items_after}
    out["delta"] = {
        "expPool": exp_delta,
        "fruits": {str(x["id"]): after_by_id.get(int(x["id"]), 0) - int(x["countBefore"])
                   for x in plan["selected"]},
    }
    return finish_after_write(out, status)


def read_pet(client, pet_id: int, timeout_ms: int = 20000) -> dict | None:
    """优先用 getMyPetByPetId 单只读取，页面或客户端不支持时回退 getMyPets 整包读取。"""
    pid = int(pet_id)
    try:
        res = client.call("PetDataService", "getMyPetByPetId", pid, timeout_ms=timeout_ms)
    except Exception:
        res = None
    if isinstance(res, dict) and res.get("ok"):
        pet = res.get("value")
        if pet is None:
            return None
        if isinstance(pet, dict) and int(pet.get("id") or 0) == pid:
            return pet
    res = _call_ok(client, "PetDataService", "getMyPets", 0, False, timeout_ms=timeout_ms)
    pets = res.get("value") or []
    for p in pets:
        if int(p.get("id") or 0) == pid:
            return p
    return None


_LEVEL_EXP_CACHE: dict[tuple[int, int], int] = {}
_TRACE_DEFINE_CACHE: dict[int, dict] = {}
_BADGE_DEFINES_CACHE: dict[tuple[tuple[int, ...], tuple[int, ...]], dict] = {}
_PROFICIENT_CONFIG_CACHE: dict[int, dict] = {}
_PROFICIENT_CANDIDATES_CACHE: dict[int, dict] = {}
_EQUIPMENT_LEVEL_ROWS_CACHE: dict[int, list[dict]] = {}
_EQUIPMENT_PROVIDE_ROWS_CACHE: dict[int, list[dict]] = {}
_EQUIPMENT_STATIC_INFO_CACHE: dict[int, dict] = {}


def clear_static_caches() -> None:
    """清空进程内静态配置/名称缓存，供测试隔离与长驻进程主动刷新。"""
    _LEVEL_EXP_CACHE.clear()
    _TRACE_DEFINE_CACHE.clear()
    _BADGE_DEFINES_CACHE.clear()
    _PROFICIENT_CONFIG_CACHE.clear()
    _PROFICIENT_CANDIDATES_CACHE.clear()
    _EQUIPMENT_LEVEL_ROWS_CACHE.clear()
    _EQUIPMENT_PROVIDE_ROWS_CACHE.clear()
    _EQUIPMENT_STATIC_INFO_CACHE.clear()
    _MATERIAL_NAME_CACHE.clear()


def read_level_exp(client, race_id: int, level: int, timeout_ms: int = 20000) -> int:
    key = (int(race_id), int(level))
    if key in _LEVEL_EXP_CACHE:
        return _LEVEL_EXP_CACHE[key]
    res = _call_ok(client, "PetDataService", "getPetExpByRaceIdAndLevel", race_id, level,
                   timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取 {race_id} 在 {level} 级的经验表")
    out = int(value)
    _LEVEL_EXP_CACHE[key] = out
    return out


def _call_xt_raw(client, ext: str | None, cmd: str, payload: dict, timeout_ms: int = 20000):
    js = f"""() => new Promise((resolve) => {{
      const sc = AQLib.SocketClient.instance;
      const cmd = {json.dumps(cmd)};
      let done = false;
      let t = null;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sc.removeEventListener(cmd, h); }} catch (e) {{}}
        if (t) clearTimeout(t);
        resolve(v);
      }};
      const h = (e) => finish({{ok: true, params: e && e.params}});
      t = setTimeout(() => finish({{ok: false, timedOut: true, error: 'XT timeout'}}), {int(timeout_ms)});
      try {{
        sc.addEventListener(cmd, h);
        sc.sendXtMessage({json.dumps(ext)}, cmd, {json.dumps(payload)});
      }} catch (e) {{
        finish({{ok: false, error: String(e)}});
      }}
    }})"""
    return client.eval(js)


def call_xt(client, ext: str | None, cmd: str, payload: dict, timeout_ms: int = 20000) -> dict:
    """通过页面 SocketClient 发送一条 XT 请求并等待同 cmd 的响应（只读调用）。"""
    res = _call_xt_raw(client, ext, cmd, payload, timeout_ms)
    if not isinstance(res, dict) or not res.get("ok"):
        detail = res.get("error") if isinstance(res, dict) else str(res)
        raise RuntimeError(f"XT {cmd} 调用失败：{detail}")
    return res.get("params") or {}


def call_xt_write(client, ext: str | None, cmd: str, payload: dict,
                  timeout_ms: int = 20000) -> dict:
    """发送 XT 写请求并归一化为写响应分类器可识别的对象，不因超时/异常提前抛出。"""
    try:
        res = _call_xt_raw(client, ext, cmd, payload, timeout_ms)
    except Exception as exc:
        return {"__error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(res, dict):
        return {"__error": "empty response"}
    if not res.get("ok"):
        detail = str(res.get("error") or "")
        if res.get("timedOut") or "timeout" in detail.lower() or "超时" in detail:
            return {"__timeout": True}
        return {"__error": detail or "XT 调用失败"}
    params = res.get("params")
    return params if isinstance(params, dict) else {}


def _extract_server_write_resp(res: dict) -> dict | None:
    candidates = []
    for key in ("callbackArgs", "events"):
        items = res.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    candidates.append(item)
                elif isinstance(item, list):
                    candidates.extend(x for x in item if isinstance(x, dict))
    value = res.get("value")
    if isinstance(value, dict):
        candidates.append(value)
    for cand in candidates:
        if "r" in cand or "$" in cand:
            return cand
    return None


def call_service_write(client, service: str, method: str, *args,
                       timeout_ms: int = 20000, **kwargs) -> dict:
    """发送服务写请求并归一化为写响应分类器可识别的对象，不因超时/异常提前抛出。"""
    try:
        res = client.call(service, method, *args, timeout_ms=timeout_ms, **kwargs)
    except Exception as exc:
        return {"__error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(res, dict):
        return {"__error": "empty response"}
    if not res.get("ok"):
        detail = str(res.get("error") or "")
        if res.get("timedOut") or "timeout" in detail.lower() or "超时" in detail:
            return {"__timeout": True}
        return {"__error": detail or "service call failed"}
    extracted = _extract_server_write_resp(res)
    return extracted if extracted is not None else {}


def init_write_fields(out: dict) -> dict:
    out.setdefault("writeAttempted", 0)
    out.setdefault("writeOk", 0)
    out.setdefault("ambiguousWrite", 0)
    out.setdefault("ambiguousConfirmedWrite", 0)
    out.setdefault("ambiguousPendingWrite", 0)
    out.setdefault("verifiedByReadback", False)
    out.setdefault("warnings", [])
    return out


def merge_write_fields(out: dict, child: dict | None) -> None:
    if not isinstance(child, dict):
        return
    for key in ("writeAttempted", "writeOk", "ambiguousWrite", "ambiguousConfirmedWrite",
                "ambiguousPendingWrite"):
        out[key] = int(out.get(key) or 0) + int(child.get(key) or 0)
    if child.get("verifiedByReadback"):
        out["verifiedByReadback"] = True
    warnings = out.setdefault("warnings", [])
    for msg in child.get("warnings") or []:
        if msg not in warnings:
            warnings.append(msg)


def record_write_status(out: dict, resp: dict, *, require_r: bool = True) -> dict:
    status = WRITE_UTILS.classify_write_resp(resp, require_r=require_r)
    out["writeAttempted"] = int(out.get("writeAttempted") or 0) + 1
    if status["ok"]:
        out["writeOk"] = int(out.get("writeOk") or 0) + 1
    elif status["ambiguous"]:
        out["ambiguousWrite"] = int(out.get("ambiguousWrite") or 0) + 1
        out["ambiguousPendingWrite"] = int(out.get("ambiguousPendingWrite") or 0) + 1
    return status


def finish_after_write(out: dict, status: dict, *, verified: bool | None = None) -> dict:
    """写后回读收口：不确定写只有回读校验通过才确认成功并计数。"""
    if verified is None:
        verified = not (out.get("errors") or [])
    errors = out.setdefault("errors", [])
    if status and status.get("ambiguous") and not status.get("ok"):
        if verified:
            out["ambiguousConfirmedWrite"] = int(out.get("ambiguousConfirmedWrite") or 0) + 1
            out["ambiguousPendingWrite"] = max(0, int(out.get("ambiguousPendingWrite") or 0) - 1)
            out["verifiedByReadback"] = True
            msg = "写响应不确定（" + str(status.get("error") or "unknown") + "），但写后回读已确认成功"
            warnings = out.setdefault("warnings", [])
            if msg not in warnings:
                warnings.append(msg)
        else:
            msg = "写响应不确定（" + str(status.get("error") or "unknown") + "）且写后回读未确认成功"
            if msg not in errors:
                errors.insert(0, msg)
    out["ok"] = bool(verified) and not errors
    return out


def _r_int_value(resp: dict) -> int | None:
    raw = resp.get("r") if isinstance(resp, dict) else None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def read_gold(client, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "MoneyService", "getMoneyByMoneytpye", 1, timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError("金币余额为空")
    return int(value)


def read_talent_info(client, timeout_ms: int = 20000) -> int:
    params = call_xt(client, TALENT_EXT, TALENT_INFO_CMD, {}, timeout_ms=timeout_ms)
    if "dtc" not in params:
        raise RuntimeError(f"天赋信息缺少 dtc：{params}")
    return int(params["dtc"])


def talent_gold_cost(gift_level: int) -> int:
    return POLICY.talent_gold_cost(gift_level)


def pet_talent_snapshot(pet: dict) -> dict:
    pb = pet.get("petBuild") or {}
    gifted = pb.get("pro_gifted") or {}
    return {
        "gift": int(pet.get("gift") or 0),
        "giftDesc": str(pet.get("giftDesc") or ""),
        "talentPower": int(pet.get("curGiftPower") or 0),
        "maxTalentPower": int(pet.get("maxGiftPower") or 0),
        "sequence": str(gifted.get("sequence") or ""),
        "starsSequence": str(gifted.get("starsSequence") or ""),
        "isGiftPerfect": bool(pet.get("isGiftPerfect")),
        "isGiftMaxMatch": bool(pet.get("isGiftMaxMatch")),
        "isGiftMaxLevel": bool(pet.get("isGiftMaxLevel")),
        "hadOpenHigherGift": bool(pet.get("hadOpenHigherGift")),
    }


def make_talent_plan(pet: dict, gold_balance: int, cultivate_cnt_today: int) -> dict:
    snap = pet_talent_snapshot(pet)
    cost = talent_gold_cost(snap["gift"])
    errors = []
    if snap["isGiftPerfect"]:
        errors.append("天赋已满/已极品，无需继续金币培养")
    if cultivate_cnt_today >= TALENT_DAILY_LIMIT:
        errors.append(f"今日金币培养次数已达上限：{cultivate_cnt_today}/{TALENT_DAILY_LIMIT}")
    if gold_balance < cost:
        errors.append(f"金币不足：需要 {cost}，当前 {gold_balance}")
    return {
        "operation": "talent",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "goldBalanceBefore": int(gold_balance),
        "goldCost": int(cost),
        "goldBalanceAfter": int(gold_balance) - int(cost),
        "cultivateCountTodayBefore": int(cultivate_cnt_today),
        "cultivateDailyLimit": TALENT_DAILY_LIMIT,
        **snap,
        "feasible": not errors,
        "errors": errors,
    }


def talent_reject_reason(code: int) -> str:
    if code == 35:
        return "今日钻石消费已达上限（r=35）"
    if code in (2, 3):
        return f"服务端判定今日不能再进行天赋培养/已疲惫（r={code}），不重试"
    return f"天赋培养失败（r={code}）"


def read_diamond(client, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "MoneyService", "getMoneyByMoneytpye", 2, timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError("钻石余额为空")
    return int(value)


def parse_talent_stars_sequence(pet: dict) -> list[int]:
    raw = pet_talent_snapshot(pet).get("starsSequence") or ""
    if not str(raw).strip():
        return []
    seq = []
    for tok in str(raw).replace(" ", "#").split("#"):
        t = tok.strip()
        if t == "":
            continue
        if not t.lstrip("-").isdigit():
            raise ValueError(f"天赋双星序列格式异常：{raw}")
        seq.append(int(t))
    return seq


def make_talent_star_plan(pet: dict, action: str, from_prop: int | None, to_prop: int | None,
                          gold_balance: int, diamond_balance: int) -> dict:
    errors = []
    try:
        seq_before = parse_talent_stars_sequence(pet)
    except ValueError as exc:
        seq_before = []
        errors.append(str(exc))
    if not seq_before:
        errors.append("精灵缺少天赋双星星能序列 starsSequence")
    materials = []
    if action == "star-exchange":
        if len(seq_before) < 12:
            errors.append(f"天赋双星序列长度不足：{len(seq_before)}")
        src = int(from_prop) if from_prop is not None else -1
        dst = int(to_prop) if to_prop is not None else -1
        if src < 0 or dst < 0:
            errors.append("星能分配需要 --talent-from-property 和 --talent-to-property")
        elif src >= len(seq_before) or dst >= len(seq_before):
            errors.append(f"星能属性编号越界：{src}->{dst}")
        elif src == dst:
            errors.append("星能分配的来源与目标属性不能相同")
        else:
            if seq_before[src] < 2:
                errors.append(f"来源属性 {src} 没有可分配的星能（星数 {seq_before[src]}）")
            if seq_before[dst] >= TALENT_STAR_MAX_LEVEL:
                errors.append(f"目标属性 {dst} 星能已满（星数 {seq_before[dst]}）")
        materials, mat_errs = equipment_material_entries(
            [(8, 2, TALENT_STAR_EXCHANGE_DIAMOND)], {"8:2": diamond_balance},
            {"8:2": "钻石"})
        errors.extend(mat_errs)
    elif action == "star-recombine":
        if gold_balance < TALENT_STAR_RECOMBINE_GOLD:
            errors.append(f"金币不足：需要 {TALENT_STAR_RECOMBINE_GOLD}，当前 {gold_balance}")
        materials, mat_errs = equipment_material_entries(
            [(8, 1, TALENT_STAR_RECOMBINE_GOLD)], {"8:1": gold_balance},
            {"8:1": "金币"})
        errors.extend(mat_errs)
    else:
        errors.append(f"不支持的天赋双星操作：{action}")
    return {
        "operation": "talent",
        "talentAction": action,
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "starsSequenceBefore": "#".join(str(x) for x in seq_before) if seq_before else "",
        "starsBefore": seq_before,
        "fromProperty": int(from_prop) if from_prop is not None else None,
        "toProperty": int(to_prop) if to_prop is not None else None,
        "goldBalanceBefore": int(gold_balance),
        "diamondBalanceBefore": int(diamond_balance),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def talent_star_reject_reason(code: int, action: str) -> str:
    if code == 35:
        return "今日钻石消费已达上限（r=35）"
    if code in (2, 3):
        return f"服务端判定今日不能再进行星能分配/重组，或条件不满足（r={code}），不重试"
    return f"{action} 失败（r={code}）"


def run_talent_star_task(client, pet_id: int, action: str, from_prop: int | None,
                         to_prop: int | None, apply: bool,
                         settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    if action not in ("star-exchange", "star-recombine"):
        out["errors"].append(f"不支持的天赋双星操作：{action}")
        return out
    pre = _batch_read_pet_state(client, pet_id, [], timeout_ms=timeout_ms,
                                include_gold=True, include_diamond=True,
                                include_names=False)
    if pre is not None:
        pet_before = pre["pet"]
        gold_before = int(pre["gold"])
        diamond_before = int(pre["diamond"])
    else:
        pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_before is None:
            out["errors"].append(f"背包中找不到精灵 id={pet_id}")
            return out
        gold_before = read_gold(client, timeout_ms=timeout_ms)
        diamond_before = read_diamond(client, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    plan = make_talent_star_plan(pet_before, action, from_prop, to_prop, gold_before, diamond_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    if action == "star-exchange":
        payload = {"pi": int(pet_id), "ud": True,
                   "dp": f"{int(from_prop)}#{int(to_prop)}"}
    else:
        payload = {"pi": int(pet_id), "ud": False}
    params = call_xt_write(client, TALENT_EXT, TALENT_STAR_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        r_code = _r_int_value(params)
        reason = (talent_star_reject_reason(r_code, action) if r_code is not None
                  else f"天赋双星操作被服务端拒绝（{status['error']}）")
        out["errors"].append(reason)
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    post = _batch_read_pet_state(client, pet_id, [], timeout_ms=timeout_ms,
                                 include_gold=True, include_diamond=True,
                                 include_names=False)
    if post is not None:
        pet_after = post["pet"]
        gold_after = int(post["gold"])
        diamond_after = int(post["diamond"])
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("天赋双星操作后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        gold_after = read_gold(client, timeout_ms=timeout_ms)
        diamond_after = read_diamond(client, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("天赋双星操作后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    try:
        seq_after = parse_talent_stars_sequence(pet_after)
    except ValueError as exc:
        seq_after = []
        out["errors"].append(str(exc))
    seq_b = plan["starsBefore"]
    out["after"] = {
        "starsSequence": "#".join(str(x) for x in seq_after) if seq_after else "",
        "stars": seq_after,
        "goldBalance": int(gold_after),
        "diamondBalance": int(diamond_after),
        "talentPower": int(pet_after.get("curGiftPower") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
    }
    out["delta"] = {
        "stars": [seq_after[i] - seq_b[i] for i in range(min(len(seq_after), len(seq_b)))],
        "goldBalance": int(gold_after) - int(gold_before),
        "diamondBalance": int(diamond_after) - int(diamond_before),
        "talentPower": int(pet_after.get("curGiftPower") or 0) - int(pet_before.get("curGiftPower") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0) - int(pet_before.get("battlePower") or 0),
    }
    if action == "star-exchange":
        if len(seq_after) != len(seq_b):
            out["errors"].append(f"星能序列长度变化异常：before={len(seq_b)}，after={len(seq_after)}")
        else:
            expect = list(seq_b)
            src, dst = int(from_prop), int(to_prop)
            expect[src] -= 1
            expect[dst] += 1
            if seq_after != expect:
                out["errors"].append(
                    f"星能分配回读不一致：期望 {expect}，实际 {seq_after}")
        if int(diamond_after) != int(diamond_before) - TALENT_STAR_EXCHANGE_DIAMOND:
            out["errors"].append(
                f"钻石未按预期扣减：before={diamond_before}，after={diamond_after}")
    else:
        if int(gold_after) > int(gold_before) - TALENT_STAR_RECOMBINE_GOLD:
            out["errors"].append(
                f"金币未按预期扣减：before={gold_before}，after={gold_after}")
    return finish_after_write(out, status)


def run_talent_task(client, pet_id: int, apply: bool,
                    settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pre = _batch_read_pet_state(client, pet_id, [], timeout_ms=timeout_ms,
                                include_gold=True, include_talent_dtc=True,
                                include_names=False)
    if pre is not None:
        pet_before = pre["pet"]
        gold_before = int(pre["gold"])
        dtc_before = int(pre["talentDtc"])
    else:
        pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_before is None:
            out["errors"].append(f"背包中找不到精灵 id={pet_id}")
            return out
        gold_before = read_gold(client, timeout_ms=timeout_ms)
        dtc_before = read_talent_info(client, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    plan = make_talent_plan(pet_before, gold_before, dtc_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    params = call_xt_write(client, TALENT_EXT, TALENT_CULTIVATE_CMD, {"id": int(pet_id)},
                           timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        r_code = _r_int_value(params)
        out["errors"].append(talent_reject_reason(r_code) if r_code is not None
                             else f"天赋培养失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    post = _batch_read_pet_state(client, pet_id, [], timeout_ms=timeout_ms,
                                 include_gold=True, include_talent_dtc=True,
                                 include_names=False)
    if post is not None:
        pet_after = post["pet"]
        gold_after = int(post["gold"])
        dtc_after = int(post["talentDtc"])
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("培养后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        gold_after = read_gold(client, timeout_ms=timeout_ms)
        dtc_after = read_talent_info(client, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("培养后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    snap_before = pet_talent_snapshot(pet_before)
    snap_after = pet_talent_snapshot(pet_after)
    out["after"] = {
        **snap_after,
        "goldBalance": int(gold_after),
        "cultivateCountToday": int(dtc_after),
    }
    out["delta"] = {
        "talentPower": snap_after["talentPower"] - snap_before["talentPower"],
        "goldBalance": int(gold_after) - int(gold_before),
        "cultivateCountToday": int(dtc_after) - int(dtc_before),
    }
    if out["delta"]["cultivateCountToday"] != 1:
        out["errors"].append(
            f"今日培养次数未按预期 +1：before={dtc_before}, after={dtc_after}")
    if out["delta"]["goldBalance"] >= 0:
        out["errors"].append(f"金币未按预期扣减：delta={out['delta']['goldBalance']}")
    return finish_after_write(out, status)


def read_stargod_exp_item(client, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "StarGodItemService", "getMyItemQuantityById",
                   STARGOD_EXP_ITEM_ID, timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"{STARGOD_EXP_ITEM_NAME}余额为空")
    return int(value)


def stargod_slot_upgrade_cost(level: int, target_level: int) -> int:
    if level < 0 or target_level > len(STARGOD_SLOT_UPGRADE_COST):
        raise ValueError(f"星神槽等级越界：{level} -> {target_level}")
    if target_level <= level:
        return 0
    return sum(STARGOD_SLOT_UPGRADE_COST[level:target_level])


def pet_stargod_slots(pet: dict) -> list[dict]:
    slots = (pet.get("starGod") or {}).get("slots") or []
    return [s for s in slots if isinstance(s, dict)]


def read_stargod_slots_live(client, pet_id: int, timeout_ms: int = 20000) -> list[dict]:
    js = f"""() => {{
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
      if (!pet || !pet.starGod) return [];
      const slots = pet.starGod.slots || [];
      return slots.map((s) => {{
        let did = 0, lv = 1, qual = 0, ch = false, avail = false, st = 0;
        try {{ did = Number(s.defineId || 0) || 0; }} catch (e) {{}}
        try {{ lv = Number(s.level || 0) || 0; }} catch (e) {{}}
        try {{ qual = Number(s.quality || 0) || 0; }} catch (e) {{}}
        try {{ ch = !!s.isChangeable(); }} catch (e) {{ ch = !!s._changeable; }}
        try {{ st = s._state != null ? Number(s._state) : 0; }} catch (e) {{ st = 0; }}
        avail = lv > 0 || st > 0;
        return {{ index: Number(s.index != null ? s.index : s._index), state: st,
                   available: avail, defineId: did, level: lv, quality: qual, changeable: ch }};
      }});
    }}"""
    res = client.eval(js)
    if not isinstance(res, list):
        return []
    out = []
    for item in res:
        if isinstance(item, dict):
            out.append(item)
    return out


def read_stargod_item_info(client, define_id: int, pet_id: int, timeout_ms: int = 20000) -> dict:
    js = f"""() => {{
      const id = {int(define_id)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      const svc = sc.getService(cfg.StarGodItemService);
      let m = null;
      try {{ m = svc.getStarGodItemById(id); }} catch (e) {{ return {{error: String(e)}}; }}
      if (!m) return null;
      let jobMode = '', jobName = '';
      try {{
        const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
        const jobs = (pet && pet.dictData && pet.dictData.jobs) || [];
        const td = svc.getStarGodTypeData()[m.starGodType];
        const excl = Array.from((td && td.limitJobExclusion) || []);
        const noAdd = Array.from((td && td.limitJobNoAddZdl) || []);
        for (const j of jobs) {{
          if (excl.indexOf(j) >= 0) {{ jobMode = 'exclusion'; break; }}
          if (noAdd.indexOf(j) >= 0) {{ jobMode = 'noAdd'; break; }}
        }}
        try {{ jobName = String((pet && pet.dictData && pet.dictData.orgName) || ''); }} catch (e) {{}}
      }} catch (e) {{}}
      return {{ defineId: id, name: String(m.name || ''), starGodType: Number(m.starGodType || 0),
               quality: Number(m.quality || 0), changeable: !!m.changeable,
               limited: !!m.limited, jobBlocked: jobMode, orgName: jobName }};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取星神定义 {define_id} 失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    return res


def read_stargod_item_qty(client, define_id: int, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "StarGodItemService", "getMyItemQuantityById",
                   int(define_id), timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取星神 {define_id} 库存")
    return int(value)


def read_item_qty(client, item_id: int, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "ItemService", "getMyItemQuantityById",
                   int(item_id), timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取道具 {item_id} 库存")
    return int(value)


def stargod_live_slot(slots: list[dict], slot_index: int) -> dict | None:
    for s in slots or []:
        try:
            idx = int(s.get("index") if s.get("index") is not None else -1)
        except (TypeError, ValueError):
            continue
        if idx == int(slot_index):
            return s
    return None


def make_stargod_wear_plan(pet: dict, slots_live: list[dict], slot_index: int, action: str,
                           target_info: dict | None, target_qty: int,
                           replace_info: dict | None = None) -> dict:
    """星神穿戴/替换/卸下计划。"""
    errors = []
    slot = stargod_live_slot(slots_live, slot_index)
    if slot is None:
        errors.append(f"找不到星神槽位 {slot_index}")
        slot = {}
    available = bool(slot.get("available", bool(slot.get("state"))))
    cur_define = int(slot.get("defineId") or 0)
    cur_quality = int(slot.get("quality") or 0)
    slot_changeable = bool(slot.get("changeable"))
    cur_info = replace_info if isinstance(replace_info, dict) else {}
    if not available:
        errors.append(f"星神槽 {slot_index} 未解锁")
    # 将宠物 JSON 槽位与 live 槽位合并，保证 read_pet 回退时也能解析
    slots = []
    raw_slots = pet_stargod_slots(pet)
    if slots_live:
        for s in slots_live:
            slots.append(dict(s))
    elif raw_slots:
        slots = [dict(s) for s in raw_slots]
    if action == "equip":
        info = target_info if isinstance(target_info, dict) else {}
        if not info:
            errors.append("缺少目标星神定义")
        elif int(info.get("quality") or 0) < STARGOD_MIN_USABLE_QUALITY:
            errors.append(
                f"只允许装备金色及以上星神：{info.get('name') or int(info.get('defineId') or 0)} 品质 {int(info.get('quality') or 0)}"
            )
        item_changeable = bool(info.get("changeable"))
        if target_qty <= 0:
            errors.append(f"星神 {int(info.get('defineId') or 0)}「{info.get('name') or ''}」库存不足")
        if int(info.get("defineId") or 0) > 0 and int(info.get("defineId") or 0) == cur_define:
            errors.append("槽位已装备同种星神，无需替换")
        unique_pack = pet.get("starGodUniquePack") or []
        if int(info.get("defineId") or 0) > 0 and int(info.get("defineId") or 0) in [int(x) for x in unique_pack if str(x).lstrip("-").isdigit()]:
            errors.append(f"该精灵专用背包中已有{info.get('name') or ''}（{info.get('defineId')}）")
        if item_changeable != slot_changeable:
            if slot_changeable and not item_changeable:
                errors.append("万变格只能装备万变金星或万变红星")
            elif item_changeable and not slot_changeable:
                errors.append(f"{info.get('name') or ''}只能装备在万变星神格")
        dup_types = []
        for s in slots or []:
            try:
                idx = int(s.get("index") if s.get("index") is not None else -1)
                sdef = int(s.get("defineId") or 0)
                sav = bool(s.get("available", bool(s.get("state"))))
            except (TypeError, ValueError):
                continue
            sch = bool(s.get("changeable"))
            if not sav or sch or sdef <= 0:
                continue
            sinfo = read_slot_item_type_hint(s, cur_define, cur_info, info, idx, slot_index)
            if int(sinfo.get("starGodType") or 0) > 0:
                dup_types.append((idx, sdef, int(sinfo.get("starGodType") or 0)))
        item_type = int(info.get("starGodType") or 0)
        same_type_here = cur_define > 0 and int(info.get("starGodType") or 0) > 0 and (
            (cur_info.get("starGodType") is not None and int(cur_info.get("starGodType") or 0) == item_type)
            or cur_define == int(info.get("defineId") or 0)
        )
        if item_type > 0 and any(t == item_type for _, _, t in dup_types) and not same_type_here:
            errors.append("精灵身上已经装备了一个同类的星神，不能装备第二个")
        if cur_define > 0 and cur_quality > int(info.get("quality") or 0):
            errors.append("原来的星神品质比较高，不能替换为低品质星神")
        if info.get("jobBlocked"):
            if info.get("jobBlocked") == "noAdd":
                errors.append(f"{info.get('orgName') or ''}安装{info.get('name') or ''}提升不了战斗力")
            else:
                errors.append(f"{info.get('orgName') or ''}不适合安装{info.get('name') or ''}")
    elif action == "unload":
        if cur_define <= 0:
            errors.append(f"星神槽 {slot_index} 当前没有星神，无法卸下")
        if slot_changeable:
            errors.append("万变星神格不支持卸下")
        if cur_define > 0 and not slot_changeable:
            unique_pack = _stargod_unique_pack(pet)
            capacity = STARGOD_PACK_INIT_SPACE + int(pet.get("starGodUnLockPack") or 0)
            if len(unique_pack) >= capacity:
                errors.append(f"星神专用背包已满（{len(unique_pack)}/{capacity}），请先解锁专用背包空间")
    else:
        errors.append(f"不支持的星神操作：{action}")
    unique_pack_before = _stargod_unique_pack(pet)
    return {
        "operation": "stargod",
        "stargodAction": action,
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "slotIndex": int(slot_index),
        "slotAvailable": available,
        "slotChangeable": slot_changeable,
        "slotBefore": {
            "defineId": cur_define, "level": int(slot.get("level") or 0),
            "quality": cur_quality, "changeable": slot_changeable,
            "name": str(cur_info.get("name") or ""),
            "starGodType": int(cur_info.get("starGodType") or 0),
        },
        "target": (
            {"defineId": int((target_info or {}).get("defineId") or 0),
             "name": str((target_info or {}).get("name") or ""),
             "starGodType": int((target_info or {}).get("starGodType") or 0),
             "quality": int((target_info or {}).get("quality") or 0),
             "changeable": bool((target_info or {}).get("changeable"))}
            if action == "equip" else None
        ),
        "inventoryBefore": int(target_qty) if action == "equip" else 0,
        "starGodPowerBefore": int(pet.get("curStarGodPower") or 0),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "uniquePackBefore": unique_pack_before,
        "uniquePackCapacity": STARGOD_PACK_INIT_SPACE + int(pet.get("starGodUnLockPack") or 0),
        "feasible": not errors,
        "errors": errors,
    }


def _stargod_unique_pack(pet: dict) -> list[int]:
    out = []
    for raw in pet.get("starGodUniquePack") or []:
        try:
            out.append(int(raw))
        except (TypeError, ValueError):
            continue
    return out


def read_slot_item_type_hint(slot: dict, cur_define: int, cur_info: dict, target_info: dict,
                             idx: int, slot_index: int) -> dict:
    """仅靠 target/当前槽信息推断同类型；其他槽由调用方补充 info 后判断。"""
    if idx == slot_index:
        return cur_info if cur_define > 0 else target_info
    return slot.get("itemInfo") if isinstance(slot.get("itemInfo"), dict) else {}


def stargod_wear_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"星神操作被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"星神操作被服务端拒绝（r={r}）"
    return ""


def make_stargod_plan(pet: dict, slot_index: int, mode: str, item_qty: int) -> dict:
    slots = pet_stargod_slots(pet)
    max_level = int((pet.get("dictData") or {}).get("stargodSlotMaxLevel") or 0)
    errors = []
    slot = None
    for s in slots:
        if int(s.get("index") if s.get("index") is not None else -1) == int(slot_index):
            slot = s
            break
    if slot is None:
        errors.append(f"找不到星神槽位 {slot_index}")
    if max_level <= 0:
        errors.append("精灵缺少星神槽等级上限")
    level = int((slot or {}).get("level") or 0)
    target = level
    cost = 0
    if slot is not None and max_level > 0:
        if not bool(slot.get("state")):
            errors.append(f"星神槽 {slot_index} 未解锁")
        elif int(slot.get("quality") or 0) < STARGOD_MIN_USABLE_QUALITY:
            errors.append(
                f"只允许培养金色及以上星神：星神槽 {slot_index} 当前品质 {int(slot.get('quality') or 0)}"
            )
        elif level >= max_level:
            errors.append(f"星神槽 {slot_index} 已满级：{level}/{max_level}")
        else:
            target = max_level if mode == "max" else min(level + 1, max_level)
            cost = stargod_slot_upgrade_cost(level, target)
            if item_qty < cost:
                errors.append(f"{STARGOD_EXP_ITEM_NAME}不足：需要 {cost}，当前 {item_qty}")
    return {
        "operation": "stargod",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "slotIndex": int(slot_index),
        "upgradeMode": mode,
        "slotLevelBefore": level,
        "targetLevel": target,
        "slotMaxLevel": max_level,
        "slotDefineIdBefore": int((slot or {}).get("defineId") or 0),
        "slotQualityBefore": int((slot or {}).get("quality") or 0),
        "slotChangeableBefore": bool((slot or {}).get("changeable")),
        "starGodPowerBefore": int(pet.get("curStarGodPower") or 0),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "starItemId": STARGOD_EXP_ITEM_ID,
        "starItemName": STARGOD_EXP_ITEM_NAME,
        "starItemBalanceBefore": int(item_qty),
        "starItemCost": int(cost),
        "starItemBalanceAfter": int(item_qty) - int(cost),
        "feasible": not errors,
        "errors": errors,
    }


def stargod_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"星神槽升级被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"星神槽升级被服务端拒绝（r={r}）"
    return ""


def read_stargod_slot(pet: dict, slot_index: int) -> dict:
    for s in pet_stargod_slots(pet):
        idx = s.get("index")
        if int(idx if idx is not None else -1) == int(slot_index):
            return {
                "index": int(idx),
                "state": int(s.get("state") or 0),
                "defineId": int(s.get("defineId") or 0),
                "level": int(s.get("level") or 0),
                "quality": int(s.get("quality") or 0),
                "changeable": bool(s.get("changeable")),
                "changeableLevel": int(s.get("changeableLevel") or 0),
            }
    return {}


def run_stargod_task(client, pet_id: int, slot_index: int, mode: str, apply: bool,
                     settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    qty_before = read_stargod_exp_item(client, timeout_ms=timeout_ms)
    plan = make_stargod_plan(pet_before, slot_index, mode, qty_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    payload = {"pi": int(pet_id), "slotId": int(slot_index),
               "type": 2 if mode == "max" else 1}
    params = call_xt_write(client, None, STARGOD_SLOT_UPGRADE_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(stargod_reject_reason(params) or f"星神槽升级失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    qty_after = read_stargod_exp_item(client, timeout_ms=timeout_ms)
    slot_after = read_stargod_slot(pet_after, slot_index)
    out["after"] = {
        "slot": slot_after,
        "starGodPower": int(pet_after.get("curStarGodPower") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "starItemBalance": int(qty_after),
    }
    out["delta"] = {
        "slotLevel": slot_after.get("level", 0) - plan["slotLevelBefore"],
        "starGodPower": out["after"]["starGodPower"] - plan["starGodPowerBefore"],
        "battlePower": out["after"]["battlePower"] - plan["battlePowerBefore"],
        "starItemBalance": int(qty_after) - int(qty_before),
    }
    if slot_after.get("level") != plan["targetLevel"]:
        out["errors"].append(
            f"星神槽等级回读不一致：期望 {plan['targetLevel']}，实际 {slot_after.get('level')}")
    if out["delta"]["starItemBalance"] >= 0:
        out["errors"].append(f"{STARGOD_EXP_ITEM_NAME}未按预期扣减：delta={out['delta']['starItemBalance']}")
    return finish_after_write(out, status)


def make_stargod_unlock_plan(pet: dict, unlock_count: int | None,
                              item_qty: int, diamond_qty: int) -> dict:
    errors = []
    current = int(pet.get("starGodUnLockPack") or 0)
    count = int(unlock_count) if unlock_count is not None else 0
    max_count = max(0, len(STARGOD_PACK_UNLOCK_COSTS) - current)
    item_cost = 0
    diamond_cost = 0
    if count <= 0:
        errors.append("解锁专用背包空间需要 --stargod-unlock-count >= 1")
    elif count > max_count:
        errors.append(f"解锁数量超过上限：当前已解锁 {current} 格，最多还可解锁 {max_count} 格")
    else:
        for item_cost_i, diamond_cost_i in STARGOD_PACK_UNLOCK_COSTS[current:current + count]:
            item_cost += int(item_cost_i)
            diamond_cost += int(diamond_cost_i)
    if item_qty < item_cost:
        errors.append(f"{STARGOD_UNLOCK_ITEM_NAME}不足：需要 {item_cost}，当前 {item_qty}")
    if diamond_qty < diamond_cost:
        errors.append(f"钻石不足：需要 {diamond_cost}，当前 {diamond_qty}")
    return {
        "operation": "stargod",
        "stargodAction": "unlock-space",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "unlockBefore": current,
        "unlockAfter": current + count if count > 0 and count <= max_count else current,
        "unlockCount": count,
        "capacityBefore": STARGOD_PACK_INIT_SPACE + current,
        "capacityAfter": STARGOD_PACK_INIT_SPACE + current + (count if count > 0 and count <= max_count else 0),
        "itemId": STARGOD_UNLOCK_ITEM_ID,
        "itemName": STARGOD_UNLOCK_ITEM_NAME,
        "itemBalanceBefore": int(item_qty),
        "itemCost": int(item_cost),
        "itemBalanceAfter": int(item_qty) - int(item_cost),
        "diamondBalanceBefore": int(diamond_qty),
        "diamondCost": int(diamond_cost),
        "diamondBalanceAfter": int(diamond_qty) - int(diamond_cost),
        "feasible": not errors,
        "errors": errors,
    }


def stargod_unlock_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"解锁专用背包空间被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"解锁专用背包空间被服务端拒绝（r={r}）"
    return ""


def run_stargod_unlock_task(client, pet_id: int, unlock_count: int | None, apply: bool,
                            settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    item_before = read_item_qty(client, STARGOD_UNLOCK_ITEM_ID, timeout_ms=timeout_ms)
    diamond_before = read_diamond(client, timeout_ms=timeout_ms)
    plan = make_stargod_unlock_plan(pet_before, unlock_count, item_before, diamond_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    payload = {"pi": int(pet_id), "uln": int(plan["unlockCount"])}
    params = call_xt_write(client, None, STARGOD_UNLOCK_PACK_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(
            stargod_unlock_reject_reason(params) or f"解锁专用背包空间失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("解锁后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    item_after = read_item_qty(client, STARGOD_UNLOCK_ITEM_ID, timeout_ms=timeout_ms)
    diamond_after = read_diamond(client, timeout_ms=timeout_ms)
    unlock_after = int(pet_after.get("starGodUnLockPack") or 0)
    out["after"] = {
        "unlockPack": unlock_after,
        "capacity": STARGOD_PACK_INIT_SPACE + unlock_after,
        "starGodUniquePack": _stargod_unique_pack(pet_after),
        "itemBalance": int(item_after),
        "diamondBalance": int(diamond_after),
    }
    out["delta"] = {
        "unlockPack": unlock_after - int(plan["unlockBefore"]),
        "itemBalance": int(item_after) - int(item_before),
        "diamondBalance": int(diamond_after) - int(diamond_before),
    }
    if unlock_after != int(plan["unlockAfter"]):
        out["errors"].append(
            f"专用背包解锁数回读不一致：期望 {plan['unlockAfter']}，实际 {unlock_after}")
    if int(item_after) != int(plan["itemBalanceAfter"]):
        out["errors"].append(
            f"{STARGOD_UNLOCK_ITEM_NAME}未按预期扣减：期望 {plan['itemBalanceAfter']}，实际 {item_after}")
    if int(diamond_after) != int(plan["diamondBalanceAfter"]):
        out["errors"].append(
            f"钻石未按预期扣减：期望 {plan['diamondBalanceAfter']}，实际 {diamond_after}")
    return finish_after_write(out, status)


def run_stargod_wear_task(client, pet_id: int, slot_index: int, action: str,
                          define_id: int | None, apply: bool, settle_seconds: float = 1.0,
                          timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    if action not in ("equip", "unload"):
        out["errors"].append(f"不支持的星神操作：{action}")
        return out
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slots_live = read_stargod_slots_live(client, pet_id, timeout_ms=timeout_ms)
    cur_slot = stargod_live_slot(slots_live, slot_index) or {}
    cur_define = int(cur_slot.get("defineId") or 0)
    cur_info = read_stargod_item_info(client, cur_define, pet_id, timeout_ms=timeout_ms) if cur_define > 0 else {}
    target_info = {}
    target_qty = 0
    if action == "equip":
        if not define_id or int(define_id) <= 0:
            plan = make_stargod_wear_plan(pet_before, slots_live, slot_index, action, {}, 0)
            out["plan"] = plan
            out["errors"].extend(plan["errors"])
            return out
        target_info = read_stargod_item_info(client, int(define_id), pet_id, timeout_ms=timeout_ms)
        target_qty = read_stargod_item_qty(client, int(define_id), timeout_ms=timeout_ms)
    # 为其他已装备槽位补充类型信息，用于同类型重复检查
    info_cache = {}
    for s in slots_live:
        try:
            d = int(s.get("defineId") or 0)
            idx = int(s.get("index"))
        except (TypeError, ValueError):
            continue
        if d <= 0 or idx == int(slot_index):
            continue
        if d not in info_cache:
            info_cache[d] = read_stargod_item_info(client, d, pet_id, timeout_ms=timeout_ms)
        s["itemInfo"] = info_cache[d]
    plan = make_stargod_wear_plan(pet_before, slots_live, slot_index, action, target_info,
                                  target_qty, cur_info)
    old_qty_before = 0
    if cur_define > 0:
        old_qty_before = read_stargod_item_qty(client, cur_define, timeout_ms=timeout_ms)
        if action == "equip":
            plan["replacedInventoryBefore"] = int(old_qty_before)
        else:
            plan["globalInventoryBefore"] = int(old_qty_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    if action == "equip":
        cmd = STARGOD_EQUIP_CMD
        payload = {"pi": int(pet_id), "si": int(define_id), "sl": int(slot_index)}
    else:
        cmd = STARGOD_UNLOAD_CMD
        payload = {"pi": int(pet_id), "sl": int(slot_index)}
    params = call_xt_write(client, None, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(stargod_wear_reject_reason(params) or f"星神操作失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("星神操作后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    slots_after = read_stargod_slots_live(client, pet_id, timeout_ms=timeout_ms)
    slot_after = stargod_live_slot(slots_after, slot_index) or {}
    after_def = int(slot_after.get("defineId") or 0)
    inv_after = {}
    if action == "equip":
        new_qty = read_stargod_item_qty(client, int(define_id), timeout_ms=timeout_ms)
        inv_after[str(int(define_id))] = int(new_qty)
        if new_qty != int(target_qty) - 1:
            out["errors"].append(
                f"目标星神库存未按预期 -1：before={target_qty}，after={new_qty}")
        if cur_define > 0:
            old_qty_after = read_stargod_item_qty(client, cur_define, timeout_ms=timeout_ms)
            inv_after[str(cur_define)] = int(old_qty_after)
            if old_qty_after != int(old_qty_before) + 1:
                out["errors"].append(
                    f"被替换星神库存未按预期 +1：define={cur_define}，before={old_qty_before}，after={old_qty_after}")
        if after_def != int(define_id):
            out["errors"].append(
                f"星神槽回读不一致：期望 {int(define_id)}，实际 {after_def}")
    else:
        old_qty_after = read_stargod_item_qty(client, cur_define, timeout_ms=timeout_ms) if cur_define > 0 else 0
        inv_after[str(cur_define)] = int(old_qty_after)
        if after_def != 0:
            out["errors"].append(
                f"卸下后星神槽未清空：期望 0，实际 {after_def}")
        if cur_define > 0:
            global_delta = int(old_qty_after) - int(old_qty_before)
            unique_before = _stargod_unique_pack(pet_before)
            unique_after = _stargod_unique_pack(pet_after)
            unique_delta = unique_after.count(cur_define) - unique_before.count(cur_define)
            if unique_delta < 1 and global_delta < 1:
                out["errors"].append(
                    f"卸下星神未回到专用背包或库存：define={cur_define}，"
                    f"uniqueDelta={unique_delta}，globalDelta={global_delta}")
    unique_pack_after = _stargod_unique_pack(pet_after)
    unique_pack_before = _stargod_unique_pack(pet_before)
    out["after"] = {
        "slot": slot_after,
        "starGodPower": int(pet_after.get("curStarGodPower") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "inventory": inv_after,
        "starGodUniquePack": unique_pack_after,
    }
    out["delta"] = {
        "slotDefineId": after_def - cur_define,
        "starGodPower": out["after"]["starGodPower"] - int(plan["starGodPowerBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "uniquePackCount": len(unique_pack_after) - len(unique_pack_before),
    }
    return finish_after_write(out, status)


def parse_pet_astrolabe_state(pet: dict) -> dict:
    """解析 petAstrolabeStr：链之间用 | 分隔，链内星迹用 # 分隔，字段为 defineId:lighted[:twinkled]。"""
    raw = pet.get("petAstrolabeStr")
    if raw is None or str(raw).strip() == "":
        return {"chains": [], "lightedCount": 0, "slotCount": 0}
    text = str(raw).strip()
    chains = []
    for chain_index, chain_text in enumerate(text.split("|")):
        slots = []
        if chain_text.strip():
            for slot_text in chain_text.split("#"):
                parts = slot_text.split(":")
                if len(parts) < 2:
                    raise ValueError(f"星轮状态字符串格式异常：{raw}")
                slots.append({
                    "defineId": int(parts[0]),
                    "isLighted": bool(int(parts[1])),
                    "isTwinkled": bool(int(parts[2])) if len(parts) > 2 else False,
                })
        chains.append({"index": chain_index, "slots": slots})
    slot_count = sum(len(c["slots"]) for c in chains)
    lighted_count = sum(1 for c in chains for s in c["slots"] if s["isLighted"])
    return {"chains": chains, "lightedCount": lighted_count, "slotCount": slot_count}


def find_starwheel_target(state: dict, chain_index: int | None) -> tuple[dict | None, int | None, dict | None, str]:
    """定位下一条待点亮星迹；未指定链时按链顺序取第一条仍有未点亮星迹的链。"""
    chains = state.get("chains") or []
    if not chains:
        return None, None, None, "精灵未开启星轮或缺少 petAstrolabeStr"
    if chain_index is not None:
        chain = next((c for c in chains if int(c.get("index") if c.get("index") is not None else -1) == int(chain_index)), None)
        if chain is None:
            return None, None, None, f"星轮链 {chain_index} 不存在"
        for slot_index, slot in enumerate(chain.get("slots") or []):
            if not slot.get("isLighted"):
                return chain, slot_index, slot, ""
        return None, None, None, f"星轮链 {chain_index} 已全部点亮"
    for chain in chains:
        for slot_index, slot in enumerate(chain.get("slots") or []):
            if not slot.get("isLighted"):
                return chain, slot_index, slot, ""
    return None, None, None, "星轮所有星迹已全部点亮"


def parse_light_up_cost(define: dict) -> list[tuple[int, int, int]]:
    materials = define.get("lightUpCostMaterials")
    if materials is None:
        materials = [x for x in str(define.get("lightUpCost") or "").split("#") if x]
    out = []
    for raw in materials or []:
        parts = str(raw).split(":")
        if len(parts) != 3:
            raise ValueError(f"星迹点亮消耗格式异常：{raw}")
        out.append((int(parts[0]), int(parts[1]), int(parts[2])))
    return out


def make_starwheel_plan(pet: dict, chain_index: int | None, material_balances: dict,
                        trace_defines: dict, material_names: dict | None = None) -> dict:
    errors = []
    try:
        state = parse_pet_astrolabe_state(pet)
    except ValueError as exc:
        state = {"chains": [], "lightedCount": 0, "slotCount": 0}
        errors.append(str(exc))
    chain, slot_index, slot, target_error = find_starwheel_target(state, chain_index)
    if target_error:
        errors.append(target_error)
    define_id = int((slot or {}).get("defineId") or 0)
    define = (trace_defines or {}).get(define_id) or (trace_defines or {}).get(str(define_id)) or {}
    materials = []
    if slot is not None and not define:
        errors.append(f"缺少星迹 {define_id} 的定义")
    elif slot is not None:
        for mtype, mid, need in parse_light_up_cost(define):
            key = f"{mtype}:{mid}"
            balance = int((material_balances or {}).get(key) or 0)
            name = str((material_names or {}).get(key) or "")
            sufficient = balance >= need
            materials.append({
                "key": key,
                "type": mtype,
                "id": mid,
                "name": name,
                "need": need,
                "balanceBefore": balance,
                "balanceAfter": balance - need,
                "sufficient": sufficient,
            })
            if not sufficient:
                errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    return {
        "operation": "starwheel",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "chainIndex": int(chain.get("index")) if chain is not None else (int(chain_index) if chain_index is not None else None),
        "chainSlotIndex": slot_index,
        "traceDefineId": define_id if slot is not None else None,
        "traceName": str(define.get("name") or ""),
        "traceBasicBuff": str(define.get("basicBuff") or ""),
        "traceBattlePower": int(define.get("battlePower") or 0),
        "traceTwinkleBuff": str(define.get("twinkleBuff") or ""),
        "lightedCountBefore": int(state.get("lightedCount") or 0),
        "slotCount": int(state.get("slotCount") or 0),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def read_trace_define(client, define_id: int, timeout_ms: int = 20000) -> dict:
    did = int(define_id)
    if did in _TRACE_DEFINE_CACHE:
        return _TRACE_DEFINE_CACHE[did]
    res = _call_ok(client, "AstrolabeService", "getTraceDefine", did, timeout_ms=timeout_ms)
    value = res.get("value")
    if not isinstance(value, dict):
        raise RuntimeError(f"无法读取星迹 {define_id} 的定义")
    _TRACE_DEFINE_CACHE[did] = value
    return value


_MATERIAL_NAME_CACHE: dict[tuple[int, int], str] = {}


def _batch_read_material_quantities(client, pairs: list[tuple[int, int]],
                                    timeout_ms: int = 20000) -> dict[str, int]:
    """单次页面调用批量读取金币/道具余额；页面不支持时返回空字典由调用方回退逐项读取。"""
    uniq: list[list[int]] = []
    seen = set()
    for mtype, mid in pairs:
        key = f"{int(mtype)}:{int(mid)}"
        if key in seen:
            continue
        seen.add(key)
        uniq.append([int(mtype), int(mid)])
    if not uniq:
        return {}
    js = f"""() => {{
      const pairs = {json.dumps(uniq)};
      const A = window.AQLib;
      const sc = A && A.ServiceContainer;
      if (!sc) return {{ok: false, error: 'AQLib 未就绪', items: {{}}}};
      const items = {{}};
      const errors = [];
      const svcCache = {{}};
      const getSvc = (name) => {{
        if (!svcCache[name]) svcCache[name] = sc.getService(name);
        return svcCache[name];
      }};
      for (const [mtype, mid] of pairs) {{
        try {{
          const svc = getSvc(mtype === 8 ? 'MoneyService' : 'ItemService');
          const raw = mtype === 8 ? svc.getMoneyByMoneytpye(mid) : svc.getMyItemQuantityById(mid);
          const n = Number(raw);
          if (!Number.isFinite(n)) throw new Error('bad value');
          items[mtype + ':' + mid] = n;
        }} catch (e) {{
          errors.push(mtype + ':' + mid + ':' + String((e && e.message) || e));
        }}
      }}
      return {{ok: errors.length === 0, items: items, errors: errors}};
    }}"""
    try:
        res = client.eval(js)
    except Exception:
        return {}
    if not isinstance(res, dict):
        return {}
    raw_items = res.get("items")
    if not isinstance(raw_items, dict):
        return {}
    out: dict[str, int] = {}
    for key, val in raw_items.items():
        try:
            out[str(key)] = int(val)
        except (TypeError, ValueError):
            continue
    return out


def _read_material_name(client, mtype: int, mid: int, timeout_ms: int = 20000) -> str:
    """读取材料名称并在进程内缓存；静态名称不需要每次写前/写后重复查询。"""
    cache_key = (int(mtype), int(mid))
    if cache_key in _MATERIAL_NAME_CACHE:
        return _MATERIAL_NAME_CACHE[cache_key]
    if int(mtype) == 8:
        service = "MoneyService"
    elif int(mtype) == 4:
        service = "ItemService"
    elif int(mtype) == 24:
        service = "Equipment4PetItemService"
    else:
        raise RuntimeError(f"不支持的材料类型：{mtype}")
    name = ""
    try:
        info = _call_ok(client, service, "getMaterialById", int(mid), timeout_ms=timeout_ms)
        info_value = info.get("value")
        if isinstance(info_value, dict):
            name = str(info_value.get("name") or "")
    except Exception:
        name = ""
    if name:
        _MATERIAL_NAME_CACHE[cache_key] = name
    return name


def read_materials(client, specs, timeout_ms: int = 20000,
                   inventory: list[dict] | None = None) -> tuple[dict[str, int], dict[str, str]]:
    """批量读取材料余额与名称，返回 (balances, names)；键均为 "type:id"。"""
    pairs: list[tuple[int, int]] = []
    seen = set()
    for item in specs or []:
        if isinstance(item, dict):
            mtype, mid = int(item.get("type") or 0), int(item.get("id") or 0)
        else:
            mtype, mid = int(item[0]), int(item[1])
        if mtype not in (4, 8, 24):
            raise RuntimeError(f"不支持的材料类型：{mtype}")
        key = f"{mtype}:{mid}"
        if key in seen:
            continue
        seen.add(key)
        pairs.append((mtype, mid))
    balances: dict[str, int] = {}
    money_pairs = [(t, i) for t, i in pairs if t in (4, 8)]
    if money_pairs:
        batch = _batch_read_material_quantities(client, money_pairs, timeout_ms=timeout_ms)
        for mtype, mid in money_pairs:
            key = f"{mtype}:{mid}"
            if key in batch:
                balances[key] = int(batch[key])
                continue
            service, qty_method = (("MoneyService", "getMoneyByMoneytpye") if mtype == 8
                                   else ("ItemService", "getMyItemQuantityById"))
            res = _call_ok(client, service, qty_method, int(mid), timeout_ms=timeout_ms)
            value = res.get("value")
            if value is None:
                raise RuntimeError(f"无法读取材料 {mtype}:{mid} 余额")
            balances[key] = int(value)
    source_ids = [mid for mtype, mid in pairs if mtype == 24]
    if source_ids:
        items = inventory if inventory is not None else read_source_inventory(
            client, source_ids, timeout_ms=timeout_ms)
        for mid in source_ids:
            balances[f"24:{mid}"] = sum(1 for it in items if int(it.get("defineId") or 0) == int(mid))
    names: dict[str, str] = {}
    for mtype, mid in pairs:
        name = _read_material_name(client, mtype, mid, timeout_ms=timeout_ms)
        if name:
            names[f"{mtype}:{mid}"] = name
    return balances, names


def read_plan_materials(client, materials: list[dict], timeout_ms: int = 20000,
                        inventory: list[dict] | None = None) -> dict[str, int]:
    """按 plan['materials'] 批量读取当前余额，返回 key -> 余额。"""
    specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in (materials or [])]
    balances, _ = read_materials(client, specs, timeout_ms=timeout_ms, inventory=inventory)
    out: dict[str, int] = {}
    for mat in materials or []:
        key = str(mat.get("key") or f"{int(mat.get('type') or 0)}:{int(mat.get('id') or 0)}")
        out[key] = int(balances.get(key) or 0)
    return out


def _svc_request(service: str, method: str, *args, timeout_ms: int = 20000) -> dict:
    return {"action": "call", "service": service, "method": method, "args": list(args),
            "waitFor": "return", "timeoutMs": int(timeout_ms)}


def _xt_request(ext: str, cmd: str, payload: dict | None = None, timeout_ms: int = 20000) -> dict:
    return {"action": "xt", "ext": str(ext or ""), "cmd": str(cmd or ""),
            "payload": dict(payload or {}), "timeoutMs": int(timeout_ms)}


def _call_batch(client, requests: list[dict]) -> list[dict] | None:
    """一次页面调用执行子请求；客户端不支持或任一子请求失败时返回 None 走逐项回退。"""
    fn = getattr(client, "call_batch", None)
    if not callable(fn):
        return None
    try:
        res = fn(requests)
    except Exception:
        return None
    if not isinstance(res, dict) or not res.get("ok"):
        return None
    values = res.get("value")
    if not isinstance(values, list) or len(values) != len(requests):
        return None
    for sub in values:
        if not isinstance(sub, dict) or not sub.get("ok"):
            return None
    return values


def _normalize_batch_material_pairs(specs) -> list[tuple[int, int]] | None:
    pairs: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for item in specs or []:
        if isinstance(item, dict):
            mtype, mid = int(item.get("type") or 0), int(item.get("id") or 0)
        else:
            try:
                mtype, mid = int(item[0]), int(item[1])
            except (TypeError, ValueError, IndexError):
                return None
        if mtype not in (4, 8):
            return None
        key = (mtype, mid)
        if key in seen:
            continue
        seen.add(key)
        pairs.append(key)
    return pairs


def _append_batch_material_requests(requests: list[dict], pairs: list[tuple[int, int]],
                                    timeout_ms: int, include_names: bool) -> dict:
    layout: dict[str, dict] = {"qty": {}, "name": {}}
    for mtype, mid in pairs:
        if mtype == 8:
            requests.append(_svc_request("MoneyService", "getMoneyByMoneytpye", mid,
                                         timeout_ms=timeout_ms))
        else:
            requests.append(_svc_request("ItemService", "getMyItemQuantityById", mid,
                                         timeout_ms=timeout_ms))
        layout["qty"][f"{mtype}:{mid}"] = len(requests) - 1
    if include_names:
        for mtype, mid in pairs:
            if (mtype, mid) in _MATERIAL_NAME_CACHE:
                continue
            svc = "MoneyService" if mtype == 8 else "ItemService"
            requests.append(_svc_request(svc, "getMaterialById", mid, timeout_ms=timeout_ms))
            layout["name"][f"{mtype}:{mid}"] = len(requests) - 1
    return layout


def _parse_batch_material_values(values: list[dict], pairs: list[tuple[int, int]],
                                 layout: dict) -> tuple[dict[str, int], dict[str, str]] | None:
    balances: dict[str, int] = {}
    names: dict[str, str] = {}
    for mtype, mid in pairs:
        key = f"{mtype}:{mid}"
        try:
            raw = values[layout["qty"][key]].get("value")
            if raw is None:
                return None
            balances[key] = int(raw)
        except (KeyError, TypeError, ValueError):
            return None
    for mtype, mid in pairs:
        key = f"{mtype}:{mid}"
        name = _MATERIAL_NAME_CACHE.get((mtype, mid), "")
        if not name and key in layout["name"]:
            raw_info = values[layout["name"][key]].get("value")
            if isinstance(raw_info, dict):
                name = str(raw_info.get("name") or "")
                if name:
                    _MATERIAL_NAME_CACHE[(mtype, mid)] = name
        if name:
            names[key] = name
    return balances, names


def _batch_read_pet_state(client, pet_id: int, specs=None, timeout_ms: int = 20000,
                          *, include_gold: bool = False, include_diamond: bool = False,
                          include_talent_dtc: bool = False,
                          include_names: bool = True) -> dict | None:
    """组合读取精灵、金币/钻石、道具余额、材料名与天赋次数；不支持时返回 None。"""
    pairs = _normalize_batch_material_pairs(specs or [])
    if pairs is None:
        return None
    requests = [_svc_request("PetDataService", "getMyPetByPetId", int(pet_id),
                             timeout_ms=timeout_ms)]
    gold_at = diamond_at = dtc_at = None
    if include_gold:
        requests.append(_svc_request("MoneyService", "getMoneyByMoneytpye", 1,
                                     timeout_ms=timeout_ms))
        gold_at = len(requests) - 1
    if include_diamond:
        requests.append(_svc_request("MoneyService", "getMoneyByMoneytpye", 2,
                                     timeout_ms=timeout_ms))
        diamond_at = len(requests) - 1
    layout = _append_batch_material_requests(requests, pairs, timeout_ms, include_names)
    if include_talent_dtc:
        requests.append(_xt_request(TALENT_EXT, TALENT_INFO_CMD, {}, timeout_ms=timeout_ms))
        dtc_at = len(requests) - 1
    values = _call_batch(client, requests)
    if values is None:
        return None
    pet = values[0].get("value")
    if pet is not None and not isinstance(pet, dict):
        return None
    parsed = _parse_batch_material_values(values, pairs, layout)
    if parsed is None:
        return None
    balances, names = parsed
    out = {"pet": pet, "balances": balances, "names": names}
    if include_gold:
        raw_gold = values[gold_at].get("value")
        if raw_gold is None:
            return None
        try:
            out["gold"] = int(raw_gold)
        except (TypeError, ValueError):
            return None
    if include_diamond:
        raw_diamond = values[diamond_at].get("value")
        if raw_diamond is None:
            return None
        try:
            out["diamond"] = int(raw_diamond)
        except (TypeError, ValueError):
            return None
    if include_talent_dtc:
        params = values[dtc_at].get("value")
        if not isinstance(params, dict) or "dtc" not in params:
            return None
        try:
            out["talentDtc"] = int(params["dtc"])
        except (TypeError, ValueError):
            return None
    return out


def _plan_balances_from_map(balances: dict[str, int], materials: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for mat in materials or []:
        key = str(mat.get("key") or f"{int(mat.get('type') or 0)}:{int(mat.get('id') or 0)}")
        out[key] = int((balances or {}).get(key) or 0)
    return out


def _batch_read_pet_exp_pool(client, pet_id: int, timeout_ms: int = 20000) -> dict | None:
    """单次页面调用读取精灵与经验池（含 getInfo 回调就绪等待）。"""
    requests = [
        _svc_request("PetDataService", "getMyPetByPetId", int(pet_id), timeout_ms=timeout_ms),
        {"action": "call", "service": "PetExpPoolService", "method": "getInfo", "args": [],
         "waitFor": "callback", "timeoutMs": int(timeout_ms), "callback": True, "callbackAt": 0},
        _svc_request("PetExpPoolService", "getMyExp", timeout_ms=timeout_ms),
    ]
    values = _call_batch(client, requests)
    if values is None:
        return None
    pet = values[0].get("value")
    if pet is not None and not isinstance(pet, dict):
        return None
    raw_exp = values[2].get("value")
    if raw_exp is None:
        return None
    try:
        exp_pool = int(raw_exp)
    except (TypeError, ValueError):
        return None
    return {"pet": pet, "expPool": exp_pool}


def _batch_read_pet_after(client, pet_id: int, materials: list[dict], timeout_ms: int = 20000):
    """写入后组合读取精灵与计划材料余额；客户端不支持/类型不合适时返回 None。"""
    specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in (materials or [])]
    bundle = _batch_read_pet_state(client, pet_id, specs, timeout_ms=timeout_ms,
                                   include_names=False)
    if bundle is None:
        return None
    if bundle["pet"] is None:
        return None
    return bundle["pet"], _plan_balances_from_map(bundle["balances"], materials)


def read_material(client, mtype: int, mid: int, timeout_ms: int = 20000,
                  inventory: list[dict] | None = None) -> tuple[int, str]:
    balances, names = read_materials(client, [(mtype, mid)], timeout_ms=timeout_ms, inventory=inventory)
    key = f"{int(mtype)}:{int(mid)}"
    return int(balances.get(key) or 0), str(names.get(key) or "")


def starwheel_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"星轮点亮被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"星轮点亮被服务端拒绝（r={r}）"
    return ""


def parse_starwheel_chains(raw: str | None) -> list[int]:
    if not raw or not str(raw).strip():
        return []
    out = []
    for tok in str(raw).replace(" ", ",").split(","):
        t = tok.strip()
        if not t:
            continue
        if not t.isdigit():
            raise ValueError(f"星轮闪耀链编号格式异常：{t}")
        val = int(t)
        if val not in out:
            out.append(val)
    return out


def starwheel_twinkle_meta(pet: dict) -> dict:
    """提取每条链的资深星迹（可闪耀）状态与闪耀上限。"""
    try:
        state = parse_pet_astrolabe_state(pet)
    except ValueError:
        state = {"chains": []}
    raw_chains = {int(c.get("index") if c.get("index") is not None else i): c
                  for i, c in enumerate(state.get("chains") or [])}
    astro = pet.get("petAstrolabe") if isinstance(pet.get("petAstrolabe"), dict) else {}
    nested = astro.get("chains") or astro.get("_chains") or []
    senior = {}
    for i, chain in enumerate(nested):
        if not isinstance(chain, dict):
            continue
        ci_val = chain.get("index") if chain.get("index") is not None else chain.get("_index")
        ci = int(ci_val if ci_val is not None else i)
        raw_slots = (raw_chains.get(ci) or {}).get("slots") or []
        chain_slots = chain.get("slots") or chain.get("_slots") or []
        for j, trace in enumerate(chain_slots):
            if not isinstance(trace, dict):
                continue
            pos = trace.get("pos") if isinstance(trace.get("pos"), dict) else {}
            lt = pos.get("locatedType") if isinstance(pos.get("locatedType"), dict) else {}
            if not lt:
                lt = pos.get("_locatedType") if isinstance(pos.get("_locatedType"), dict) else {}
            loc_id = lt.get("id") if lt.get("id") is not None else lt.get("_id")
            is_senior = bool(lt.get("isSenior")) or (loc_id is not None and int(loc_id) == 2)
            if not is_senior:
                continue
            raw = raw_slots[j] if j < len(raw_slots) else {}
            t_def = trace.get("defineId") if trace.get("defineId") is not None else trace.get("_defineId")
            t_light = trace.get("isLighted") if trace.get("isLighted") is not None else trace.get("_isLighted")
            t_tw = trace.get("isTwinkled") if trace.get("isTwinkled") is not None else trace.get("_isTwinkled")
            senior[ci] = {
                "chainIndex": ci,
                "slotIndex": j,
                "defineId": int(t_def if t_def is not None else (raw.get("defineId") or 0)),
                "isLighted": bool(t_light if t_light is not None else raw.get("isLighted")),
                "isTwinkled": bool(t_tw if t_tw is not None else raw.get("isTwinkled")),
                "isSenior": True,
            }
    # 真实账号序列化后的 petAstrolabe 可能不含 locatedType，只保留原始槽位；
    # 星轮链结构里每条多槽链的最后一个槽位即资深星迹。
    for ci, chain in raw_chains.items():
        slots = chain.get("slots") or []
        if ci not in senior and len(slots) >= 2:
            j = len(slots) - 1
            raw = slots[j]
            senior[ci] = {
                "chainIndex": ci,
                "slotIndex": j,
                "defineId": int(raw.get("defineId") or 0),
                "isLighted": bool(raw.get("isLighted")),
                "isTwinkled": bool(raw.get("isTwinkled")),
                "isSenior": True,
            }
    max_count = pet.get("astrolabeMaxTwinkleCounts")
    if max_count is None:
        max_count = (pet.get("dictData") or {}).get("astrolabeTwinkleCounts")
    twinkled = sorted(ci for ci, meta in senior.items() if meta.get("isTwinkled"))
    return {"senior": senior, "maxCount": int(max_count or 0), "twinkledChains": twinkled,
            "hasStructure": bool(nested) or bool(raw_chains)}


def make_starwheel_breakthrough_plan(pet: dict, material_balances: dict,
                                     material_names: dict | None = None) -> dict:
    errors = []
    state = parse_pet_astrolabe_state(pet)
    if pet.get("hasAstrolabeBreakthrough"):
        errors.append("星轮已经突破")
    if not pet.get("isCanAstrolabeBreakthrough"):
        errors.append("当前精灵不支持星轮突破")
    unlighted = [s.get("defineId") for c in state.get("chains") or []
                 for s in c.get("slots") or [] if not s.get("isLighted")]
    if unlighted:
        errors.append(f"需要激活所有非专属星迹后方可进行星轮突破（未点亮 {len(unlighted)} 条）")
    costs = (pet.get("dictData") or {}).get("astrolabeBreakCosts") or []
    cost_items = []
    if isinstance(costs, list):
        cost_items = parse_light_up_cost({"lightUpCostMaterials": [x for x in costs if x]})
    elif isinstance(costs, str):
        cost_items = parse_light_up_cost({"lightUpCostMaterials": [x for x in costs.split("#") if x]})
    materials, mat_errors = equipment_material_entries(cost_items, material_balances, material_names)
    return {
        "operation": "starwheel",
        "starwheelAction": "breakthrough",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "hasAstrolabeBreakthroughBefore": bool(pet.get("hasAstrolabeBreakthrough")),
        "isCanAstrolabeBreakthrough": bool(pet.get("isCanAstrolabeBreakthrough")),
        "unlightedCount": len(unlighted),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors and not mat_errors,
        "errors": errors + mat_errors,
    }


def make_starwheel_twinkle_plan(pet: dict, chains: list[int], material_balances: dict | None = None,
                                material_names: dict | None = None) -> dict:
    errors = []
    meta = starwheel_twinkle_meta(pet)
    senior = meta["senior"]
    selected = sorted({int(x) for x in (chains or [])})
    if not selected:
        errors.append("需要 --starwheel-twinkle-chains 指定要闪耀的星轮链（逗号分隔）")
    if not meta["hasStructure"]:
        errors.append("精灵缺少星轮星迹结构 petAstrolabe")
    max_count = int(meta["maxCount"])
    if max_count <= 0:
        errors.append("精灵缺少星轮闪耀上限")
    elif len(selected) > max_count:
        errors.append(f"闪耀数量超过上限：选择 {len(selected)}，上限 {max_count}")
    twinkle_items = []
    for ci in selected:
        info = senior.get(ci)
        if info is None:
            errors.append(f"星轮链 {ci} 没有可闪耀的资深星迹")
            continue
        if not info.get("isLighted"):
            errors.append(f"星轮链 {ci} 的资深星迹尚未点亮，不能闪耀")
        twinkle_items.append({
            "chainIndex": ci,
            "defineId": int(info.get("defineId") or 0),
            "isLighted": bool(info.get("isLighted")),
            "isTwinkled": bool(info.get("isTwinkled")),
        })
    if selected and not errors and sorted(meta["twinkledChains"]) == selected:
        errors.append("所选星轮链已处于闪耀状态，无需重复设置")
    return {
        "operation": "starwheel",
        "starwheelAction": "twinkle",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "twinkleChains": selected,
        "twinkleItems": twinkle_items,
        "twinkledChainsBefore": meta["twinkledChains"],
        "maxTwinkleCount": max_count,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": [],
        "feasible": not errors,
        "errors": errors,
    }


def run_starwheel_twinkle_task(client, pet_id: int, chains_raw: str | None, apply: bool,
                               settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    try:
        chains = parse_starwheel_chains(chains_raw)
    except ValueError as exc:
        out["errors"].append(str(exc))
        return out
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    plan = make_starwheel_twinkle_plan(pet_before, chains)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    payload = {"pi": int(pet_id), "pos": ",".join(str(x) for x in plan["twinkleChains"])}
    params = call_xt_write(client, None, STARWHEEL_TWINKLE_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(starwheel_reject_reason(params) or f"星轮闪耀失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("闪耀后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    meta_after = starwheel_twinkle_meta(pet_after)
    after_chains = meta_after["twinkledChains"]
    out["after"] = {
        "twinkledChains": after_chains,
        "maxTwinkleCounts": int(meta_after["maxCount"]),
        "senior": sorted(meta_after["senior"].values(),
                         key=lambda x: int(x.get("chainIndex") or 0)),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "starWheelPower": int(pet_after.get("curStarWheelPower") or 0),
    }
    out["delta"] = {
        "twinkledChains": sorted(set(after_chains) - set(plan["twinkledChainsBefore"])),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
    }
    if sorted(after_chains) != sorted(plan["twinkleChains"]):
        out["errors"].append(
            f"星轮闪耀回读不一致：期望 {plan['twinkleChains']}，实际 {after_chains}")
    return finish_after_write(out, status)


def run_starwheel_breakthrough_task(client, pet_id: int, apply: bool,
                                    settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    costs = (pet_before.get("dictData") or {}).get("astrolabeBreakCosts") or []
    cost_items = parse_light_up_cost({"lightUpCostMaterials": [x for x in costs if x]}) if isinstance(costs, list) else []
    cost_specs = [(mtype, mid) for mtype, mid, _need in cost_items]
    balances, names = read_materials(client, cost_specs, timeout_ms=timeout_ms)
    plan = make_starwheel_breakthrough_plan(pet_before, balances, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    params = call_xt_write(client, None, STARWHEEL_BREAKTHROUGH_CMD, {"pi": int(pet_id)}, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(starwheel_reject_reason(params) or f"星轮突破失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("突破后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("突破后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    after_mats = []
    mat_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_mats.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        mat_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "hasAstrolabeBreakthrough": bool(pet_after.get("hasAstrolabeBreakthrough")),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "starWheelPower": int(pet_after.get("curStarWheelPower") or 0),
        "materials": after_mats,
    }
    out["delta"] = {
        "hasAstrolabeBreakthrough": int(bool(pet_after.get("hasAstrolabeBreakthrough"))) - int(bool(pet_before.get("hasAstrolabeBreakthrough"))),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": mat_deltas,
    }
    if not pet_after.get("hasAstrolabeBreakthrough"):
        out["errors"].append("星轮突破后回读 hasAstrolabeBreakthrough 仍为 false")
    return finish_after_write(out, status)


def run_starwheel_task(client, pet_id: int, chain_index: int | None, apply: bool,
                       settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    try:
        state_before = parse_pet_astrolabe_state(pet_before)
    except ValueError as exc:
        state_before = {"chains": [], "lightedCount": 0, "slotCount": 0}
        out["errors"].append(str(exc))
        out["plan"] = make_starwheel_plan(pet_before, chain_index, {}, {})
        return out
    chain, slot_index, slot, target_error = find_starwheel_target(state_before, chain_index)
    if target_error:
        out["plan"] = make_starwheel_plan(pet_before, chain_index, {}, {})
        out["errors"].extend(out["plan"].get("errors") or [target_error])
        return out

    define_id = int(slot.get("defineId") or 0)
    define = read_trace_define(client, define_id, timeout_ms=timeout_ms)
    cost_items = parse_light_up_cost(define)
    cost_specs = [(mtype, mid) for mtype, mid, _need in cost_items]
    balances, names = read_materials(client, cost_specs, timeout_ms=timeout_ms)
    plan = make_starwheel_plan(pet_before, chain_index, balances, {define_id: define}, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    params = call_xt_write(client, None, STARWHEEL_LIGHT_CMD,
                           {"pi": int(pet_id), "i": int(plan["chainIndex"])}, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(starwheel_reject_reason(params) or f"星轮点亮失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("点亮后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("点亮后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    state_after = parse_pet_astrolabe_state(pet_after)
    meta_after = starwheel_twinkle_meta(pet_after)
    chain_after = next((c for c in state_after["chains"] if c["index"] == plan["chainIndex"]), None)
    slots_after = (chain_after or {}).get("slots") or []
    target_after = slots_after[plan["chainSlotIndex"]] if plan["chainSlotIndex"] < len(slots_after) else {}
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "lightedCount": int(state_after["lightedCount"]),
        "slotCount": int(state_after["slotCount"]),
        "chainSlots": slots_after,
        "maxTwinkleCounts": int(meta_after["maxCount"]),
        "twinkledChains": meta_after["twinkledChains"],
        "senior": sorted(meta_after["senior"].values(),
                         key=lambda x: int(x.get("chainIndex") or 0)),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "lightedCount": int(state_after["lightedCount"]) - int(state_before["lightedCount"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    if not target_after or not target_after.get("isLighted"):
        out["errors"].append(
            f"星迹回读未点亮：chain={plan['chainIndex']}, slot={plan['chainSlotIndex']}")
    elif int(target_after.get("defineId") or 0) != int(plan["traceDefineId"]):
        out["errors"].append(
            f"星迹回读不一致：期望 define={plan['traceDefineId']}，实际 {target_after.get('defineId')}")
    if out["delta"]["lightedCount"] != 1:
        out["errors"].append(
            f"已点亮星迹数量未按预期 +1：delta={out['delta']['lightedCount']}")
    return finish_after_write(out, status)


def source_slot_snapshot(pet: dict) -> dict | None:
    se = pet.get("petSacredEquipment") or {}
    slots = se.get("slots") or []
    if not slots:
        return None
    s = slots[0] or {}
    info = s.get("sacredEquipmentInfo") or {}
    return {
        "defineId": int(s.get("defineId") or info.get("defineId") or 0),
        "name": str(s.get("equipmentName") or info.get("name") or ""),
        "sourceId": str(info.get("sourceId") or ""),
        "starLevel": int(s.get("starLevel") or 0),
        "stageLevel": int(s.get("stageLevel") or 0),
        "maxStarLevel": int(s.get("maxStarLevel") or info.get("maxStarLevel") or 0),
        "maxStageLevel": int(s.get("maxStageLevel") or info.get("maxStageLevel") or 0),
        "starUpgradePlanId": int(s.get("starUpgradePlanId") or 0),
        "stageUpgradePlanId": int(s.get("stageUpgradePlanId") or 0),
    }


def parse_source_material(raw: str) -> tuple[int, int, int, int | None]:
    """解析源兽升级消耗串：普通材料 type:id:num；源兽材料 type:id:level:num。"""
    parts = str(raw).split(":")
    if len(parts) == 3:
        return int(parts[0]), int(parts[1]), int(parts[2]), None
    if len(parts) == 4 and int(parts[0]) == 24:
        return 24, int(parts[1]), int(parts[3]), int(parts[2])
    raise ValueError(f"源兽升级消耗格式异常：{raw}")


def aggregate_source_cost(cost_materials: list[str]) -> list[dict]:
    out = {}
    order = []
    for raw in cost_materials or []:
        mtype, mid, num, reserve = parse_source_material(raw)
        key = f"{mtype}:{mid}"
        if key not in out:
            out[key] = {"key": key, "type": mtype, "id": mid, "need": 0, "reserveLevels": []}
            order.append(key)
        out[key]["need"] += num
        if reserve is not None and reserve not in out[key]["reserveLevels"]:
            out[key]["reserveLevels"].append(reserve)
    return [out[k] for k in order]


def compute_source_target(slot: dict, part: str, mode: str) -> tuple[int, str]:
    if part not in ("star", "stage"):
        return 0, f"不支持的源兽操作：{part}"
    if part == "star":
        cur, max_level, label = int(slot.get("starLevel") or 0), int(slot.get("maxStarLevel") or 0), "星级"
    else:
        cur, max_level, label = int(slot.get("stageLevel") or 0), int(slot.get("maxStageLevel") or 0), "阶数"
    if max_level <= 0:
        return cur, "源兽缺少等级上限"
    if cur >= max_level:
        return cur, f"源兽{label}已满：{cur}/{max_level}"
    return (max_level if mode == "max" else min(cur + 1, max_level)), ""


def make_source_plan(pet: dict, part: str, mode: str, cost_materials: list[str],
                     material_balances: dict, material_names: dict | None = None,
                     inventory: list[dict] | None = None) -> dict:
    errors = []
    slot = source_slot_snapshot(pet)
    target = 0
    if slot is None:
        errors.append("精灵未装备源兽或未开启源兽神觉")
    elif part not in ("star", "stage"):
        errors.append(f"不支持的源兽操作：{part}")
    else:
        target, target_error = compute_source_target(slot, part, mode)
        if target_error:
            errors.append(target_error)
    materials = []
    source_ids = []
    if slot is not None and part in ("star", "stage") and target > 0 and not errors:
        for spec in aggregate_source_cost(cost_materials):
            mtype, mid, need = int(spec["type"]), int(spec["id"]), int(spec["need"])
            key = spec["key"]
            name = str((material_names or {}).get(key) or "")
            entry = {
                "key": key,
                "type": mtype,
                "id": mid,
                "name": name,
                "need": need,
                "balanceBefore": 0,
                "balanceAfter": 0,
                "sufficient": False,
            }
            if mtype == 24:
                available_items = sorted(
                    [it for it in (inventory or []) if int(it.get("defineId") or 0) == mid],
                    key=lambda it: (int(it.get("level") or 0), int(it.get("id") or 0)),
                )
                balance = len(available_items)
                selected = available_items[:need]
                selected_ids = [int(it.get("id") or 0) for it in selected]
                source_ids.extend(f"{mid}:{int(it.get('level') or 0)}" for it in selected)
                entry["balanceBefore"] = balance
                entry["balanceAfter"] = balance - need
                entry["sufficient"] = balance >= need
                entry["sourceItemIds"] = selected_ids
                if not entry["sufficient"]:
                    errors.append(f"{name or key}不足：需要 {need} 个，当前 {balance} 个")
            else:
                balance = int((material_balances or {}).get(key) or 0)
                entry["balanceBefore"] = balance
                entry["balanceAfter"] = balance - need
                entry["sufficient"] = balance >= need
                if not entry["sufficient"]:
                    errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
            materials.append(entry)
        if not materials and target > int(slot.get("starLevel" if part == "star" else "stageLevel") or 0):
            errors.append("精灵缺少源兽升级材料配置")
    return {
        "operation": "source",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "part": part,
        "mode": mode,
        "sourceDefineId": int((slot or {}).get("defineId") or 0),
        "sourceName": str((slot or {}).get("name") or ""),
        "sourceId": str((slot or {}).get("sourceId") or ""),
        "starLevelBefore": int((slot or {}).get("starLevel") or 0),
        "stageLevelBefore": int((slot or {}).get("stageLevel") or 0),
        "maxStarLevel": int((slot or {}).get("maxStarLevel") or 0),
        "maxStageLevel": int((slot or {}).get("maxStageLevel") or 0),
        "targetLevel": int(target),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "sourceIds": source_ids,
        "feasible": not errors,
        "errors": errors,
    }


def read_source_inventory(client, define_ids: list[int], timeout_ms: int = 20000) -> list[dict]:
    """按源兽 defineId 过滤读取源兽背包，避免接口桥接侧数组截断。"""
    ids = sorted({int(x) for x in define_ids})
    js = f"""() => {{
      const arr = AQLib.ServiceContainer.getService('Equipment4PetService').getAllEquipmentArr() || [];
      const ids = new Set({json.dumps(ids)});
      return arr.filter(e => ids.has(Number(e.defineId))).map(e => ({{
        id: Number(e.id), defineId: Number(e.defineId), level: Number(e.level)
      }}));
    }}"""
    res = client.eval(js)
    if not isinstance(res, list):
        raise RuntimeError(f"读取源兽背包失败：{res}")
    return [{
        "id": int(it.get("id") or 0),
        "defineId": int(it.get("defineId") or 0),
        "level": int(it.get("level") or 0),
    } for it in res if isinstance(it, dict)]


def read_source_cost_materials(client, slot: dict, part: str, target: int,
                               timeout_ms: int = 20000) -> list[str]:
    out = []
    if part == "star":
        for level in range(int(slot.get("starLevel") or 0), int(target)):
            res = _call_ok(client, "SacredEquipmentService", "getStarUpgradeMaterial",
                           int(slot.get("starUpgradePlanId") or 0), level, timeout_ms=timeout_ms)
            value = res.get("value") or []
            out.extend(str(x) for x in value if x)
    else:
        for level in range(int(slot.get("stageLevel") or 0), int(target)):
            res = _call_ok(client, "SacredEquipmentService", "getStageUpgradeMaterial",
                           int(slot.get("defineId") or 0), int(slot.get("stageUpgradePlanId") or 0),
                           level, timeout_ms=timeout_ms)
            value = res.get("value") or []
            out.extend(str(x) for x in value if x)
    return out


def source_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"源兽升级被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"源兽升级被服务端拒绝（r={r}）"
    return ""


def run_source_task(client, pet_id: int, part: str, mode: str, apply: bool,
                    settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slot = source_slot_snapshot(pet_before)
    if slot is None:
        out["plan"] = make_source_plan(pet_before, part, mode, [], {}, {}, [])
        out["errors"].extend(out["plan"].get("errors") or ["精灵未装备源兽或未开启源兽神觉"])
        return out
    target, target_error = compute_source_target(slot, part, mode)
    if target_error:
        out["plan"] = make_source_plan(pet_before, part, mode, [], {}, {}, [])
        out["errors"].extend(out["plan"].get("errors") or [target_error])
        return out
    cost_materials = read_source_cost_materials(client, slot, part, target, timeout_ms=timeout_ms)
    specs = aggregate_source_cost(cost_materials)
    source_define_ids = sorted({int(sp["id"]) for sp in specs if int(sp["type"]) == 24})
    inventory = read_source_inventory(client, source_define_ids, timeout_ms=timeout_ms) if source_define_ids else []
    balances, names = read_materials(client, specs, timeout_ms=timeout_ms,
                                     inventory=inventory if source_define_ids else None)
    plan = make_source_plan(pet_before, part, mode, cost_materials, balances, names, inventory)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    if part == "star":
        cmd = SOURCE_STAR_UPGRADE_CMD
        payload = {"petId": int(pet_id), "type": 1 if mode == "max" else 0, "toLevel": 0}
    else:
        cmd = SOURCE_STAGE_UPGRADE_CMD
        full = int(plan["targetLevel"]) >= int(plan["maxStageLevel"])
        payload = {
            "petId": int(pet_id),
            "type": 1 if full else 2,
            "sourceIds": plan["sourceIds"],
            "toLevel": 0 if full else int(plan["targetLevel"]),
        }
    params = call_xt_write(client, None, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(source_reject_reason(params) or f"源兽升级失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    slot_after = source_slot_snapshot(pet_after) or {}
    remaining_ids = sorted({int(m.get("id") or 0) for m in plan["materials"] if int(m.get("type") or 0) == 24})
    inventory_after = read_source_inventory(client, remaining_ids, timeout_ms=timeout_ms) if remaining_ids else []

    after_materials = []
    material_deltas = {}
    after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms,
                                         inventory=inventory_after)
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "sourceName": str(slot_after.get("name") or ""),
        "starLevel": int(slot_after.get("starLevel") or 0),
        "stageLevel": int(slot_after.get("stageLevel") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "starLevel": out["after"]["starLevel"] - int(plan["starLevelBefore"]),
        "stageLevel": out["after"]["stageLevel"] - int(plan["stageLevelBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    actual_level = out["after"]["starLevel"] if part == "star" else out["after"]["stageLevel"]
    if actual_level != int(plan["targetLevel"]):
        label = "星级" if part == "star" else "阶数"
        out["errors"].append(
            f"源兽{label}回读不一致：期望 {plan['targetLevel']}，实际 {actual_level}")
    return finish_after_write(out, status)


def badge_slot_snapshot(pet: dict, slot_index: int) -> tuple[dict | None, str]:
    pb = pet.get("petBadge")
    if not isinstance(pb, dict):
        pb = (((pet.get("petBuild") or {}).get("pro_badge") or {}).get("badge") or {})
    slots = pb.get("slots") or []
    try:
        idx = int(slot_index)
    except (TypeError, ValueError):
        return None, f"元魂槽编号异常：{slot_index}"
    if idx < 0 or idx >= len(slots):
        return None, f"元魂槽 {idx} 不存在（共 {len(slots)} 个槽位）"
    slot = slots[idx] or {}
    info = {
        "index": idx,
        "slotLength": len(slots),
        "jobId": int(slot.get("jobId") or 0),
        "jobLevel": int(slot.get("jobLevel") or 0),
        "exclusiveId": int(slot.get("exclusiveId") or 0),
        "isActivateExclusive": bool(slot.get("isActivateExclusive")),
    }
    return info, ""


def read_badge_defines(client, job_ids: list[int], exclusive_ids: list[int]) -> dict:
    """通过 PetBadgeService 读取元魂职业 / 觉醒配置并压平成普通 JSON。"""
    jids = sorted({int(x) for x in job_ids if int(x or 0) > 0})
    eids = sorted({int(x) for x in exclusive_ids if int(x or 0) > 0})
    cache_key = (tuple(jids), tuple(eids))
    if cache_key in _BADGE_DEFINES_CACHE:
        return _BADGE_DEFINES_CACHE[cache_key]
    js = f"""() => {{
      const svc = AQLib.ServiceContainer.getService('PetBadgeService');
      const jobIds = {json.dumps(jids)};
      const exIds = {json.dumps(eids)};
      const jobs = {{}}, exclusives = {{}};
      for (const id of jobIds) {{
        try {{
          const d = svc.getBadgeJobDefine(Number(id));
          if (!d) {{ jobs[String(id)] = null; continue; }}
          const levels = [];
          const maxLevel = Number(d.maxLevel || 0);
          for (let lv = 1; lv <= maxLevel; lv++) {{
            try {{
              const ld = d.getLevel(lv);
              levels.push({{
                level: Number(ld.level || lv),
                battlePower: Number(ld.battlePower || 0),
                materialStrToUpgrade: String(ld.materialStrToUpgrade || ''),
                effectDesc: String(ld.effectDesc || '')
              }});
            }} catch (e) {{
              levels.push({{level: lv, error: String(e)}});
            }}
          }}
          jobs[String(id)] = {{
            jobId: Number(id), name: String(d.name || ''), maxLevel: maxLevel, levels: levels
          }};
        }} catch (e) {{
          jobs[String(id)] = {{error: String(e)}};
        }}
      }}
      for (const id of exIds) {{
        try {{
          const e = svc.getBadgeExclusiveDefine(Number(id));
          if (!e) {{ exclusives[String(id)] = null; continue; }}
          let mat = '';
          try {{ mat = String(e.materialStrToActivate || ''); }} catch (err) {{}}
          if (!mat) {{
            try {{
              const arr = e.materialArrToActivate;
              if (Array.isArray(arr)) mat = arr.filter(x => x !== undefined && x !== null && String(x) !== '').join('#');
            }} catch (err) {{}}
          }}
          exclusives[String(id)] = {{
            exclusiveId: Number(id), name: String(e.name || ''),
            battlePower: Number(e.battlePower || 0),
            effectDesc: String(e.effectDesc || ''),
            materialStrToActivate: mat
          }};
        }} catch (e) {{
          exclusives[String(id)] = {{error: String(e)}};
        }}
      }}
      return {{jobs: jobs, exclusives: exclusives}};
    }}"""
    res = client.eval(js)
    if not isinstance(res, dict):
        raise RuntimeError(f"读取元魂配置失败：{res}")
    out = {"jobs": res.get("jobs") or {}, "exclusives": res.get("exclusives") or {}}
    _BADGE_DEFINES_CACHE[cache_key] = out
    return out


def parse_badge_cost_strings(raw_materials) -> list[tuple[int, int, int]]:
    if isinstance(raw_materials, str):
        raw_list = raw_materials.split("#")
    elif isinstance(raw_materials, list):
        raw_list = []
        for item in raw_materials:
            raw_list.extend(str(item).split("#"))
    else:
        raw_list = []
    out = []
    for raw in raw_list:
        s = str(raw).strip()
        if not s:
            continue
        parts = s.split(":")
        if len(parts) != 3:
            raise ValueError(f"元魂养成消耗格式异常：{s}")
        out.append((int(parts[0]), int(parts[1]), int(parts[2])))
    return out


def _badge_define_lookup(table: dict, define_id: int):
    if not isinstance(table, dict):
        return None
    if str(define_id) in table:
        return table.get(str(define_id))
    return table.get(define_id)


def resolve_badge_action(slot: dict | None, action: str, defines: dict) -> tuple[dict, str]:
    if slot is None:
        return {}, "缺少元魂槽状态"
    if action not in ("upgrade", "activate"):
        return {}, f"不支持的元魂操作：{action}"
    jobs = (defines or {}).get("jobs") or {}
    excls = (defines or {}).get("exclusives") or {}
    job_id = int(slot.get("jobId") or 0)
    job = _badge_define_lookup(jobs, job_id) if job_id > 0 else None
    job_name = str((job or {}).get("name") or "") if isinstance(job, dict) and not (job or {}).get("error") else ""
    max_level = int((job or {}).get("maxLevel") or slot.get("jobLevel") or 0) if isinstance(job, dict) else int(slot.get("jobLevel") or 0)
    level_before = int(slot.get("jobLevel") or 0)
    excl_id = int(slot.get("exclusiveId") or 0)
    excl = _badge_define_lookup(excls, excl_id) if excl_id > 0 else None
    excl_before = bool(slot.get("isActivateExclusive"))
    meta = {
        "jobId": job_id,
        "jobName": job_name,
        "exclusiveId": excl_id,
        "exclusiveName": "",
        "exclusiveBattlePower": 0,
        "levelBefore": level_before,
        "maxLevel": max_level,
        "targetLevel": level_before,
        "jobPowerBefore": 0,
        "nextLevelBattlePower": 0,
        "nextEffectDesc": "",
        "exclusiveActivatedBefore": excl_before,
        "targetExclusiveActivated": excl_before,
        "costStrings": [],
    }
    if action == "upgrade":
        if job_id <= 0:
            return meta, "该槽位没有元魂"
        if not isinstance(job, dict) or job.get("error"):
            return meta, f"缺少元魂 {job_id} 的配置"
        if level_before >= max_level:
            return meta, f"元魂已满级：{level_before}/{max_level}"
        target = level_before + 1
        levels = job.get("levels") or []
        cur_define = next((lv for lv in levels if int(lv.get("level") or 0) == level_before), None)
        next_define = next((lv for lv in levels if int(lv.get("level") or 0) == target), None)
        if next_define is None:
            return meta, f"缺少元魂 {job_id} 等级 {target} 的配置"
        meta["targetLevel"] = target
        meta["jobPowerBefore"] = int((cur_define or {}).get("battlePower") or 0)
        meta["nextLevelBattlePower"] = int(next_define.get("battlePower") or 0)
        meta["nextEffectDesc"] = str(next_define.get("effectDesc") or "")
        meta["costStrings"] = [s for s in str(next_define.get("materialStrToUpgrade") or "").split("#") if s]
        if excl_id > 0 and isinstance(excl, dict) and not excl.get("error"):
            meta["exclusiveName"] = str(excl.get("name") or "")
            meta["exclusiveBattlePower"] = int(excl.get("battlePower") or 0)
        return meta, ""
    if excl_id <= 0:
        return meta, "该元魂槽没有可觉醒效果"
    if excl_before:
        return meta, "元魂已觉醒"
    if not isinstance(excl, dict) or excl.get("error"):
        return meta, f"缺少元魂觉醒 {excl_id} 的配置"
    meta["exclusiveName"] = str(excl.get("name") or "")
    meta["exclusiveBattlePower"] = int(excl.get("battlePower") or 0)
    meta["targetExclusiveActivated"] = True
    meta["costStrings"] = [s for s in str(excl.get("materialStrToActivate") or "").split("#") if s]
    return meta, ""


def make_badge_plan(pet: dict, slot_index: int, action: str, defines: dict,
                    material_balances: dict, material_names: dict | None = None) -> dict:
    errors = []
    slot, slot_error = badge_slot_snapshot(pet, slot_index)
    if slot_error:
        errors.append(slot_error)
    meta, action_error = resolve_badge_action(slot, action, defines)
    if action_error:
        errors.append(action_error)
    materials = []
    if slot is not None and not action_error:
        try:
            cost_items = parse_badge_cost_strings(meta.get("costStrings") or [])
        except ValueError as exc:
            cost_items = []
            errors.append(str(exc))
        agg = {}
        order = []
        for mtype, mid, need in cost_items:
            key = f"{mtype}:{mid}"
            if key not in agg:
                agg[key] = {"key": key, "type": mtype, "id": mid, "need": 0}
                order.append(key)
            agg[key]["need"] += need
        for key in order:
            spec = agg[key]
            balance = int((material_balances or {}).get(key) or 0)
            need = int(spec["need"])
            name = str((material_names or {}).get(key) or "")
            sufficient = balance >= need
            materials.append({
                "key": key,
                "type": int(spec["type"]),
                "id": int(spec["id"]),
                "name": name,
                "need": need,
                "balanceBefore": balance,
                "balanceAfter": balance - need,
                "sufficient": sufficient,
            })
            if not sufficient:
                errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    return {
        "operation": "badge",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "slot": int(slot_index) if str(slot_index).lstrip("-").isdigit() else slot_index,
        "slotLength": int((slot or {}).get("slotLength") or 0),
        "action": action,
        "jobId": int(meta.get("jobId") or 0),
        "jobName": str(meta.get("jobName") or ""),
        "exclusiveId": int(meta.get("exclusiveId") or 0),
        "exclusiveName": str(meta.get("exclusiveName") or ""),
        "exclusiveBattlePower": int(meta.get("exclusiveBattlePower") or 0),
        "levelBefore": int(meta.get("levelBefore") or 0),
        "maxLevel": int(meta.get("maxLevel") or 0),
        "targetLevel": int(meta.get("targetLevel") or 0),
        "jobPowerBefore": int(meta.get("jobPowerBefore") or 0),
        "nextLevelBattlePower": int(meta.get("nextLevelBattlePower") or 0),
        "nextEffectDesc": str(meta.get("nextEffectDesc") or ""),
        "exclusiveActivatedBefore": bool(meta.get("exclusiveActivatedBefore")),
        "targetExclusiveActivated": bool(meta.get("targetExclusiveActivated")),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def badge_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"元魂养成被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"元魂养成被服务端拒绝（r={r}）"
    return ""


def run_badge_task(client, pet_id: int, slot_index: int, action: str, apply: bool,
                   settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slot, slot_error = badge_slot_snapshot(pet_before, slot_index)
    if slot_error:
        out["plan"] = make_badge_plan(pet_before, slot_index, action, {}, {})
        out["errors"].extend(out["plan"].get("errors") or [slot_error])
        return out
    defines = read_badge_defines(
        client,
        [int(slot.get("jobId") or 0)],
        [int(slot.get("exclusiveId") or 0)],
    )
    meta, action_error = resolve_badge_action(slot, action, defines)
    if action_error:
        out["plan"] = make_badge_plan(pet_before, slot_index, action, defines, {})
        out["errors"].extend(out["plan"].get("errors") or [action_error])
        return out
    cost_items = parse_badge_cost_strings(meta.get("costStrings") or [])
    cost_specs = [(mtype, mid) for mtype, mid, _need in cost_items]
    balances, names = read_materials(client, cost_specs, timeout_ms=timeout_ms)
    plan = make_badge_plan(pet_before, slot_index, action, defines, balances, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    cmd = BADGE_UPGRADE_CMD if action == "upgrade" else BADGE_ACTIVATE_CMD
    payload = {"x": int(slot_index), "y": 0 if action == "upgrade" else 1, "pi": int(pet_id)}
    params = call_xt_write(client, None, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(badge_reject_reason(params) or f"元魂养成失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("元魂养成后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("元魂养成后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    slot_after, after_slot_error = badge_slot_snapshot(pet_after, slot_index)
    slot_after = slot_after or {}
    if after_slot_error:
        out["errors"].append(after_slot_error)
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "slot": int(slot_index),
        "jobId": int(slot_after.get("jobId") or 0),
        "jobName": plan["jobName"],
        "level": int(slot_after.get("jobLevel") or 0),
        "exclusiveId": int(slot_after.get("exclusiveId") or 0),
        "isActivateExclusive": bool(slot_after.get("isActivateExclusive")),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "level": out["after"]["level"] - int(plan["levelBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    if action == "upgrade" and out["after"]["level"] != int(plan["targetLevel"]):
        out["errors"].append(
            f"元魂等级回读不一致：期望 {plan['targetLevel']}，实际 {out['after']['level']}")
    if action == "activate" and not out["after"]["isActivateExclusive"]:
        out["errors"].append("元魂觉醒状态回读仍为未觉醒")
    return finish_after_write(out, status)


def parse_proficient_cost_strings(raw_materials) -> list[tuple[int, int, int]]:
    if isinstance(raw_materials, str):
        raw_list = raw_materials.split("#")
    elif isinstance(raw_materials, list):
        raw_list = []
        for item in raw_materials:
            raw_list.extend(str(item).split("#"))
    else:
        raw_list = []
    out = []
    for raw in raw_list:
        s = str(raw).strip()
        if not s:
            continue
        parts = s.split(":")
        if len(parts) != 3:
            raise ValueError(f"专精养成消耗格式异常：{s}")
        out.append((int(parts[0]), int(parts[1]), int(parts[2])))
    return out


def read_proficient_config(client, proficient_id: int) -> dict:
    """从页面同源配置读取专精信息、升级消耗与战力表，返回普通 JSON。"""
    if int(proficient_id or 0) <= 0:
        return {}
    pid = int(proficient_id)
    if pid in _PROFICIENT_CONFIG_CACHE:
        return _PROFICIENT_CONFIG_CACHE[pid]
    js = f"""async () => {{
      const id = {int(proficient_id)};
      let url = '';
      try {{ url = Laya.URL.formatURL('config/proficient/proficientinfo.json'); }}
      catch (e) {{ return {{error: '无法定位专精配置：' + String(e)}}; }}
      let cfg = null;
      try {{
        const res = await fetch(url, {{credentials: 'include'}});
        cfg = await res.json();
      }} catch (e) {{ return {{error: '读取专精配置失败：' + String(e)}}; }}
      const p = (cfg.proinfos || []).find(x => Number(x.id) === id);
      if (!p) return null;
      const conv = (gid) => {{
        const out = {{}};
        const g = (cfg.consumes || []).find(x => String(x.id) === String(gid));
        for (const row of ((g && g.info) || [])) {{
          out[String(Number(row.level))] = String(row.cost || '');
        }}
        return out;
      }};
      const powers = {{}};
      const pg = (cfg.zdls || []).find(x => String(x.id) === String(p.power));
      for (const row of ((pg && pg.info) || [])) {{
        powers[String(Number(row.level))] = Number(row.power || 0);
      }}
      const chars = Array.isArray(p.character) ? p.character : [];
      return {{
        id: Number(p.id), name: String(p.name || ''), attr: Number(p.attr || 0),
        desc: String(p.desc || ''),
        upgrade: String(p.upgrade || ''), steady: String(p.steady || ''),
        maxLevel: chars.length,
        upgradeCosts: conv(p.upgrade), steadyCosts: conv(p.steady), powers: powers
      }};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取专精配置失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    out = dict(res)
    _PROFICIENT_CONFIG_CACHE[pid] = out
    return out


def read_proficient_candidates(client, race_id: int, timeout_ms: int = 20000) -> dict:
    rid = int(race_id)
    if rid in _PROFICIENT_CANDIDATES_CACHE:
        return _PROFICIENT_CANDIDATES_CACHE[rid]
    res = _call_ok(client, "PetDictionaryDataService", "getDataItemByRaceId", rid,
                   timeout_ms=timeout_ms)
    value = res.get("value")
    out = {"raceId": rid, "recProficient": 0, "suitProficient": []}
    if not isinstance(value, dict):
        return out
    out["recProficient"] = int(value.get("recProficient") or 0)
    raw = value.get("suitProficient")
    suit = []
    if isinstance(raw, str):
        for token in raw.split(","):
            t = token.strip()
            if t.isdigit():
                suit.append(int(t))
    elif isinstance(raw, list):
        for token in raw:
            try:
                if int(token or 0) > 0:
                    suit.append(int(token))
            except (TypeError, ValueError):
                continue
    out["suitProficient"] = sorted(set(suit))
    _PROFICIENT_CANDIDATES_CACHE[rid] = out
    return out


def proficient_pet_snapshot(pet: dict) -> dict:
    return {
        "proficientId": int(pet.get("proficientId") or 0),
        "proficientLevel": int(pet.get("proficientLevel") or 0),
        "proficientPower": int(pet.get("proficientPower") or 0),
        "maxProficientPower": int(pet.get("maxProficientPower") or 0),
    }


def make_proficient_plan(pet: dict, action: str, mode: str, proficient_id: int | None,
                         keep_level: bool, config: dict | None, candidates: dict | None,
                         material_balances: dict, material_names: dict | None = None) -> dict:
    errors = []
    state = proficient_pet_snapshot(pet)
    cur_id = int(state["proficientId"])
    cur_level = int(state["proficientLevel"])
    cfg = config if isinstance(config, dict) else {}
    cand = candidates if isinstance(candidates, dict) else {}
    raw_suit = cand.get("suitProficient")
    if isinstance(raw_suit, str):
        suit = [int(x) for x in raw_suit.split(",") if x.strip().isdigit()]
    elif isinstance(raw_suit, list):
        suit = [int(x) for x in raw_suit if str(x).strip().lstrip("-").isdigit()]
    else:
        suit = []
    rec_id = int(cand.get("recProficient") or 0)
    if action not in ("select", "upgrade"):
        errors.append(f"不支持的专精操作：{action}")
    if action == "select":
        target_id = int(proficient_id or 0)
        mode = "normal"
        if target_id <= 0:
            errors.append("选择专精需要 --proficient-id")
        elif not suit:
            errors.append("该精灵没有配置可选专精（suitProficient 为空）")
        elif target_id not in suit:
            errors.append(f"专精 {target_id} 不在该精灵可选专精列表中：{suit}")
        if target_id > 0 and target_id == cur_id:
            errors.append(f"精灵已选择专精 {target_id}")
        if target_id > 0 and cfg and int(cfg.get("id") or 0) not in (0, target_id):
            errors.append(f"专精配置不匹配：期望 {target_id}，实际 {cfg.get('id')}")
        if target_id > 0 and not cfg and not any("专精配置" in e for e in errors):
            errors.append(f"缺少专精 {target_id} 的配置")
        keep_need = 0
        if keep_level and cur_id > 0 and cur_level > 0:
            keep_need = int(PROFICIENT_COST_KEEP.get(min(cur_level, 10), 0))
        target_level = cur_level if (keep_level and cur_id > 0) else 0
        effective_id = target_id
    else:
        target_id = cur_id
        effective_id = cur_id
        if cur_id <= 0:
            errors.append("精灵尚未选择专精（proficientId=0），请先执行 select")
            cfg = {}
        elif not cfg:
            errors.append(f"缺少专精 {cur_id} 的配置")
        elif int(cfg.get("id") or 0) not in (0, cur_id):
            errors.append(f"专精配置不匹配：期望 {cur_id}，实际 {cfg.get('id')}")
        if mode not in ("normal", "steady"):
            errors.append(f"不支持的专精升级模式：{mode}")
        max_level = int(cfg.get("maxLevel") or 0)
        if cur_id > 0 and max_level > 0 and cur_level >= max_level:
            errors.append(f"专精已满级：{cur_level}/{max_level}")
        target_level = min(cur_level + 1, max_level) if max_level > 0 else cur_level + 1
        keep_need = 0
    materials = []
    if not errors or (action == "upgrade" and cur_id > 0 and cfg and cur_level < int(cfg.get("maxLevel") or 0)
                      and mode in ("normal", "steady")):
        cost_items = []
        if action == "select":
            if keep_need > 0:
                cost_items = [(4, PROFICIENT_FRUIT_ID, keep_need)]
        else:
            table = cfg.get("upgradeCosts" if mode == "normal" else "steadyCosts") or {}
            raw_cost = table.get(str(cur_level), table.get(cur_level, "")) if isinstance(table, dict) else ""
            try:
                cost_items = parse_proficient_cost_strings(raw_cost)
            except ValueError as exc:
                errors.append(str(exc))
        agg = {}
        order = []
        for mtype, mid, need in cost_items:
            key = f"{mtype}:{mid}"
            if key not in agg:
                agg[key] = {"key": key, "type": mtype, "id": mid, "need": 0}
                order.append(key)
            agg[key]["need"] += need
        for key in order:
            spec = agg[key]
            balance = int((material_balances or {}).get(key) or 0)
            need = int(spec["need"])
            name = str((material_names or {}).get(key) or "")
            sufficient = balance >= need
            materials.append({
                "key": key, "type": int(spec["type"]), "id": int(spec["id"]),
                "name": name, "need": need, "balanceBefore": balance,
                "balanceAfter": balance - need, "sufficient": sufficient,
            })
            if not sufficient:
                errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    max_level = int(cfg.get("maxLevel") or 0) if cfg else 0
    powers = (cfg.get("powers") or {}) if cfg else {}
    next_power = 0
    if action == "upgrade" and powers:
        next_power = int(powers.get(str(target_level), powers.get(target_level, 0)) or 0)
    success_rate = None
    if action == "upgrade" and 0 <= cur_level < len(PROFICIENT_UP_ODDS):
        success_rate = int(PROFICIENT_UP_ODDS[cur_level])
    return {
        "operation": "proficient",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "action": action,
        "mode": mode,
        "keepLevel": bool(keep_level),
        "proficientId": int(effective_id or 0),
        "proficientName": str(cfg.get("name") or ""),
        "proficientDesc": str(cfg.get("desc") or ""),
        "currentProficientId": cur_id,
        "currentLevel": cur_level,
        "maxLevel": max_level,
        "targetLevel": int(target_level if action == "select" else (min(cur_level + 1, max_level) if max_level > 0 else cur_level + 1)),
        "proficientPowerBefore": int(state["proficientPower"]),
        "maxProficientPower": int(state["maxProficientPower"]),
        "nextLevelPower": next_power,
        "successRate": success_rate,
        "raceRecProficient": rec_id,
        "raceSuitProficient": suit,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def proficient_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"专精养成被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"专精养成被服务端拒绝（r={r}）"
    return ""


def run_proficient_task(client, pet_id: int, action: str, mode: str,
                        proficient_id: int | None, keep_level: bool, apply: bool,
                        settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    candidates = read_proficient_candidates(client, int(pet_before.get("raceId") or 0),
                                            timeout_ms=timeout_ms)
    config_id = int(proficient_id or 0) if action == "select" else int(pet_before.get("proficientId") or 0)
    config = {}
    if config_id > 0:
        config = read_proficient_config(client, config_id)
    draft = make_proficient_plan(pet_before, action, mode, proficient_id, keep_level,
                                 config, candidates, {}, {})
    draft_specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in draft.get("materials") or []]
    balances, names = read_materials(client, draft_specs, timeout_ms=timeout_ms)
    plan = make_proficient_plan(pet_before, action, mode, proficient_id, keep_level,
                                config, candidates, balances, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    if action == "select":
        cmd = PROFICIENT_SELECT_CMD
        payload = {"pi": int(pet_id), "npi": int(proficient_id), "ut": bool(keep_level)}
    else:
        cmd = PROFICIENT_UPGRADE_CMD
        payload = {"pi": int(pet_id), "sf": mode == "steady"}
    params = call_xt_write(client, TALENT_EXT, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(proficient_reject_reason(params) or f"专精养成失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("专精养成后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("专精养成后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    state_after = proficient_pet_snapshot(pet_after)
    out["after"] = {
        "proficientId": int(state_after["proficientId"]),
        "proficientName": plan["proficientName"],
        "proficientLevel": int(state_after["proficientLevel"]),
        "proficientPower": int(state_after["proficientPower"]),
        "maxProficientPower": int(state_after["maxProficientPower"]),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "proficientId": out["after"]["proficientId"] - int(plan["currentProficientId"]),
        "proficientLevel": out["after"]["proficientLevel"] - int(plan["currentLevel"]),
        "proficientPower": out["after"]["proficientPower"] - int(plan["proficientPowerBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    if action == "select" and out["after"]["proficientId"] != int(plan["proficientId"]):
        out["errors"].append(
            f"专精回读不一致：期望 {plan['proficientId']}，实际 {out['after']['proficientId']}")
    if action == "upgrade" and out["after"]["proficientId"] != int(plan["currentProficientId"]):
        out["errors"].append(
            f"专精升级后编号变化异常：before={plan['currentProficientId']}，after={out['after']['proficientId']}")
    return finish_after_write(out, status)


def equipment_slot_state(pet: dict, slot: int) -> tuple[bool, dict | None]:
    slots = pet.get("equipmentSlotVec") or []
    if not isinstance(slots, list) or int(slot) < 0 or int(slot) >= len(slots):
        return False, None
    raw = slots[int(slot)]
    if not isinstance(raw, dict):
        return True, None
    eq = raw.get("equipment")
    if not isinstance(eq, dict):
        return True, None
    info = eq.get("info") if isinstance(eq.get("info"), dict) else {}
    return True, {
        "defineId": int(eq.get("defineId") or 0),
        "level": int(eq.get("level") or 0),
        "curExp": int(eq.get("curExp") or 0),
        "name": str(eq.get("equipmentName") or eq.get("name") or info.get("name") or ""),
    }


def read_equipment_inventory(client, define_ids: list[int], timeout_ms: int = 20000) -> dict:
    ids = sorted({int(x) for x in define_ids if int(x or 0) > 0})
    if not ids:
        return {}
    js = f"""async () => {{
      const ids = {json.dumps(ids)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      let svc = null;
      try {{ svc = sc.getService(cfg.Equipment4PetService); }} catch (e) {{}}
      if (!svc) return {{}};
      const arr = svc.getAllEquipmentArr() || [];
      const out = {{}};
      for (const it of arr) {{
        const id = Number(it.defineId || 0), lv = Number(it.level || 0);
        if (!ids.includes(id)) continue;
        const k = id + ':' + lv;
        out[k] = (out[k] || 0) + 1;
      }}
      return out;
    }}"""
    res = client.eval(js)
    if not isinstance(res, dict):
        return {}
    out = {}
    for key, value in res.items():
        try:
            out[str(key)] = int(value or 0)
        except (TypeError, ValueError):
            continue
    return out


def read_equipment_static_info(client, define_id: int, timeout_ms: int = 20000) -> dict:
    """读取装备/源兽静态定义（不含宠物专属适配与可突破判定），按 defineId 缓存成功结果。"""
    did = int(define_id)
    if did in _EQUIPMENT_STATIC_INFO_CACHE:
        return _EQUIPMENT_STATIC_INFO_CACHE[did]
    js = f"""async () => {{
      const id = {int(define_id)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      let svc = null;
      try {{ svc = sc.getService(cfg.Equipment4PetService); }} catch (e) {{}}
      if (!svc) return {{error: 'Equipment4PetService 未就绪'}};
      let info = null;
      try {{ info = svc.getEquipmentInfoByDefineId(id); }} catch (e) {{ return {{error: String(e)}}; }}
      if (!info) return null;
      let exclusive = false;
      try {{ exclusive = !!info.isExclusive(); }} catch (e) {{}}
      let maxLevel = 0;
      try {{ maxLevel = Number(svc.getTopLevelByDefineId(id) || 0); }} catch (e) {{}}
      let idAfterBreak = 0, breakCostStoneNum = 0, breakTargetName = '';
      try {{ idAfterBreak = Number(info.idAfterBreak || 0); }} catch (e) {{}}
      try {{ breakCostStoneNum = Number(info.breakCostStoneNum || 0); }} catch (e) {{}}
      if (idAfterBreak > 0) {{
        try {{
          const ti = svc.getEquipmentInfoByDefineId(idAfterBreak);
          breakTargetName = String(ti && ti.name || '');
        }} catch (e) {{}}
      }}
      return {{
        defineId: id, name: String(info.name || ''), desc: String(info.desc || ''),
        canEquip: !!info.canEquip, canAbsorbed: !!info.canAbsorbed,
        equipmentType: Number(info.equipmentType || 0), exclusive: exclusive,
        maxLevel: maxLevel, idAfterBreak: idAfterBreak,
        breakCostStoneNum: breakCostStoneNum, breakTargetName: breakTargetName
      }};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取源兽定义 {define_id} 失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    _EQUIPMENT_STATIC_INFO_CACHE[did] = res
    return res


def read_equipment_info(client, define_id: int, pet_id: int, timeout_ms: int = 20000) -> dict:
    """读取装备/源兽完整定义：静态配置来自缓存，仅专属适配与可突破判定实时查询宠物。"""
    static = read_equipment_static_info(client, define_id, timeout_ms=timeout_ms)
    if not static:
        return {}
    out = dict(static)
    out["exclusiveOk"] = True
    out["equipable"] = bool(static.get("canEquip"))
    out["breakable"] = False
    if not static.get("exclusive") and int(static.get("idAfterBreak") or 0) <= 0:
        return out
    js = f"""async () => {{
      const id = {int(define_id)};
      const sc = AQLib.ServiceContainer, cfg = AQLib.ServiceConfig;
      let svc = null;
      try {{ svc = sc.getService(cfg.Equipment4PetService); }} catch (e) {{}}
      if (!svc) return {{error: 'Equipment4PetService 未就绪'}};
      let info = null;
      try {{ info = svc.getEquipmentInfoByDefineId(id); }} catch (e) {{ return {{error: String(e)}}; }}
      if (!info) return null;
      let exclusiveOk = true, breakable = false;
      try {{
        if (info.isExclusive()) {{
          const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
          exclusiveOk = !!info.validateExclusiveByRace(pet.dictData);
        }}
      }} catch (e) {{ exclusiveOk = false; }}
      let idAfterBreak = 0;
      try {{ idAfterBreak = Number(info.idAfterBreak || 0); }} catch (e) {{}}
      if (idAfterBreak > 0) {{
        try {{
          const pet = sc.getService(cfg.PetDataService).getMyPetByPetId({int(pet_id)});
          breakable = !!(pet && info.canBreakThrough(pet));
        }} catch (e) {{ breakable = false; }}
      }}
      return {{exclusiveOk: exclusiveOk, breakable: breakable}};
    }}"""
    res = client.eval(js)
    if res is None:
        return {}
    if not isinstance(res, dict):
        raise RuntimeError(f"读取源兽定义 {define_id} 失败：{res}")
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    out["exclusiveOk"] = bool(res.get("exclusiveOk", True))
    out["breakable"] = bool(res.get("breakable", False))
    out["equipable"] = bool(static.get("canEquip")) and out["exclusiveOk"]
    return out


def read_equipment_level_rows(client, define_id: int) -> list[dict]:
    did = int(define_id)
    if did in _EQUIPMENT_LEVEL_ROWS_CACHE:
        return _EQUIPMENT_LEVEL_ROWS_CACHE[did]
    js = f"""async () => {{
      const id = {int(define_id)};
      let url = '';
      try {{ url = Laya.URL.formatURL('config/equipment4pet/e4p_needexpinfos.json'); }}
      catch (e) {{ return {{error: '无法定位装备升级配置：' + String(e)}}; }}
      let cfg = null;
      try {{
        const res = await fetch(url, {{credentials: 'include'}});
        cfg = await res.json();
      }} catch (e) {{ return {{error: '读取装备升级配置失败：' + String(e)}}; }}
      const raw = cfg[String(id)];
      if (!Array.isArray(raw)) return [];
      return raw.map((r) => ({{
        name: String(r[0] || ''), defineId: Number(r[1] || 0), level: Number(r[2] || 0),
        needExp: Number(r[3] || 0), totalExp: Number(r[4] || 0),
        costGoldBeen: String(r[5] || ''), costOneKeyFullLevel: String(r[6] || '')
      }}));
    }}"""
    res = client.eval(js)
    if not isinstance(res, dict):
        if isinstance(res, list):
            out = [x for x in res if isinstance(x, dict)]
            if out:
                _EQUIPMENT_LEVEL_ROWS_CACHE[did] = out
            return out
        return []
    if res.get("error"):
        raise RuntimeError(str(res.get("error")))
    if not isinstance(res, list):
        return []
    out = [x for x in res if isinstance(x, dict)]
    if out:
        _EQUIPMENT_LEVEL_ROWS_CACHE[did] = out
    return out


def read_equipment_provide_rows(client, define_id: int) -> list[dict]:
    did = int(define_id)
    if did in _EQUIPMENT_PROVIDE_ROWS_CACHE:
        return _EQUIPMENT_PROVIDE_ROWS_CACHE[did]
    js = f"""async () => {{
      const id = {int(define_id)};
      let url = '';
      try {{ url = Laya.URL.formatURL('config/equipment4pet/e4p_provideexpinfos.json'); }}
      catch (e) {{ return {{error: '无法定位源兽经验配置：' + String(e)}}; }}
      let cfg = null;
      try {{
        const res = await fetch(url, {{credentials: 'include'}});
        cfg = await res.json();
      }} catch (e) {{ return {{error: '读取源兽经验配置失败：' + String(e)}}; }}
      const raw = cfg[String(id)];
      if (!Array.isArray(raw)) return [];
      return raw.map((r) => ({{
        name: String(r[0] || ''), defineId: Number(r[1] || 0), level: Number(r[2] || 0),
        provideType: Number(r[3] || 0), provideValue: Number(r[4] || 0)
      }}));
    }}"""
    res = client.eval(js)
    if isinstance(res, dict):
        if res.get("error"):
            raise RuntimeError(str(res.get("error")))
        return []
    if not isinstance(res, list):
        return []
    out = [x for x in res if isinstance(x, dict)]
    if out:
        _EQUIPMENT_PROVIDE_ROWS_CACHE[did] = out
    return out


def parse_equipment_materials(raw: str | None) -> list[tuple[int, int]]:
    if not raw or not str(raw).strip():
        return []
    out = []
    for token in str(raw).replace(" ", ",").split(","):
        t = token.strip()
        if not t:
            continue
        parts = t.split(":")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            raise ValueError(f"源兽吸收材料格式异常：{t}（应为 defineId:level）")
        d, lv = int(parts[0]), int(parts[1])
        if d <= 0 or lv <= 0:
            raise ValueError(f"源兽吸收材料编号/星级必须为正：{t}")
        out.append((d, lv))
    return out


def equipment_material_entries(cost_items, material_balances: dict, material_names: dict | None) -> tuple[list[dict], list[str]]:
    materials = []
    errors = []
    agg = {}
    order = []
    for mtype, mid, need in cost_items:
        key = f"{mtype}:{mid}"
        if key not in agg:
            agg[key] = {"key": key, "type": int(mtype), "id": int(mid), "need": 0}
            order.append(key)
        agg[key]["need"] += int(need)
    for key in order:
        spec = agg[key]
        balance = int((material_balances or {}).get(key) or 0)
        need = int(spec["need"])
        name = str((material_names or {}).get(key) or "")
        sufficient = balance >= need
        materials.append({
            "key": key, "type": int(spec["type"]), "id": int(spec["id"]),
            "name": name, "need": need, "balanceBefore": balance,
            "balanceAfter": balance - need, "sufficient": sufficient,
        })
        if not sufficient:
            errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    return materials, errors


def make_equipment_plan(pet: dict, slot: int, action: str, info: dict | None,
                        level: int | None, inventory: dict | None,
                        level_rows: list[dict] | None, material_balances: dict,
                        material_names: dict | None = None,
                        absorb_specs: list[dict] | None = None,
                        provide_rows_map: dict | None = None,
                        material_infos: dict | None = None) -> dict:
    errors = []
    slot_ok, current = equipment_slot_state(pet, slot)
    slots = pet.get("equipmentSlotVec") or []
    slot_count = len(slots) if isinstance(slots, list) else 0
    if not slot_ok:
        errors.append(f"装备槽位不合法：{slot}（可用范围 0-{max(slot_count - 1, 0)}）")
    inv = {}
    if isinstance(inventory, dict):
        for k, v in inventory.items():
            try:
                inv[str(k)] = int(v or 0)
            except (TypeError, ValueError):
                continue
    cfg_info = info if isinstance(info, dict) else {}
    rows = [r for r in (level_rows or []) if isinstance(r, dict)]
    materials = []
    target = None
    materials_error = []
    provided_exp = 0
    remaining_exp = None
    exp_after_preview = None
    absorb_preview = []
    if action == "equip":
        target_define = int(cfg_info.get("defineId") or 0)
        if target_define <= 0:
            errors.append("选择装备需要 --equipment-define-id")
            target_define = 0
        elif not cfg_info:
            errors.append(f"缺少源兽定义 {target_define} 的配置")
        elif not cfg_info.get("equipable"):
            errors.append(
                f"源兽 {target_define}「{cfg_info.get('name') or ''}」不可装备到该精灵")
        chosen_level = int(level) if level is not None else 0
        if chosen_level <= 0 and target_define > 0:
            levels = []
            for k, cnt in inv.items():
                if ':' not in k:
                    continue
                try:
                    did, lv = (int(x) for x in k.split(':', 1))
                except ValueError:
                    continue
                if did == target_define and cnt > 0:
                    levels.append(lv)
            chosen_level = max(levels) if levels else 0
        if chosen_level <= 0:
            chosen_level = int(level or 0)
        inv_count = int(inv.get(f"{target_define}:{chosen_level}", 0)) if target_define > 0 and chosen_level > 0 else 0
        if target_define > 0 and chosen_level > 0 and inv_count <= 0:
            avail = sorted(int(k.split(':', 1)[1]) for k, v in inv.items()
                           if ':' in k and v > 0 and k.split(':', 1)[0].isdigit()
                           and int(k.split(':', 1)[0]) == target_define)
            errors.append(f"仓库中缺少源兽 {target_define} {chosen_level} 星"
                          + (f"（可用星级：{avail}）" if avail else ""))
        if target_define > 0 and chosen_level > 0 and cfg_info.get("equipable"):
            if current is not None:
                cur_def, cur_lv = int(current["defineId"]), int(current["level"])
                if cur_def == target_define and chosen_level <= cur_lv:
                    errors.append(
                        f"同种源兽不能替换为不高于当前星级：当前 {cur_def}:{cur_lv}，目标 {target_define}:{chosen_level}")
                elif not (1 <= cur_lv <= 6 and 1 <= chosen_level <= 6):
                    errors.append(f"替换消耗不支持当前星级/目标星级：{cur_lv}->{chosen_level}")
                else:
                    cost = int(EQUIPMENT_REPLACE_COST[cur_lv - 1][chosen_level - 1])
                    materials, materials_error = equipment_material_entries(
                        [(8, EQUIPMENT_GOLD_BEAN_ID, cost)], material_balances, material_names)
            target = {
                "defineId": target_define,
                "level": chosen_level,
                "name": str(cfg_info.get("name") or ""),
                "maxLevel": int(cfg_info.get("maxLevel") or 0),
            }
        elif target_define > 0 and chosen_level > 0:
            target = {
                "defineId": target_define, "level": chosen_level,
                "name": str(cfg_info.get("name") or ""),
                "maxLevel": int(cfg_info.get("maxLevel") or 0),
            }
        target_level = chosen_level
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
    elif action == "levelup":
        target_level = int(current["level"]) + 1 if current else 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
        if current is None:
            errors.append("该槽位没有装备，不能升星")
            max_level = 0
        elif not rows:
            errors.append(f"缺少装备 {current['defineId']} 的升星配置")
            max_level = 0
        else:
            max_level = max(int(r.get("level") or 0) for r in rows)
            cur_level = int(current["level"])
            cur_define = int(current["defineId"])
            if cur_level >= max_level:
                errors.append(f"源兽已满星：{cur_level}/{max_level}")
            else:
                row = next((r for r in rows if int(r.get("level") or 0) == cur_level + 1), None)
                if row is None:
                    errors.append(f"缺少装备 {cur_define} 从 {cur_level} 星升到 {cur_level + 1} 星的配置")
                else:
                    required_exp = int(row.get("totalExp") or 0)
                    if current_exp < required_exp:
                        errors.append(
                            f"源兽经验未满：{current_exp}/{required_exp}，需先吸收到满经验再升星")
                    raw_cost = str(row.get("costGoldBeen") or "")
                    if not raw_cost:
                        errors.append(f"未配置装备 {cur_define} {cur_level}->{cur_level + 1} 星的金豆消耗")
                    else:
                        try:
                            cost_items = parse_proficient_cost_strings(raw_cost)
                        except ValueError as exc:
                            errors.append(str(exc))
                            cost_items = []
                        materials, materials_error = equipment_material_entries(
                            cost_items, material_balances, material_names)
            target = {
                "defineId": cur_define,
                "level": target_level,
                "name": current.get("name") or (
                    str(rows[0].get("name") or "") if rows else ""),
                "maxLevel": max_level,
            }
    elif action == "absorb":
        target_level = int(current["level"]) if current else 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
        specs = absorb_specs or []
        if current is None:
            errors.append("该槽位没有装备，不能吸收源兽经验")
        elif not rows:
            errors.append(f"缺少装备 {current['defineId']} 的星级配置")
        else:
            cur_level = int(current["level"])
            cur_define = int(current["defineId"])
            max_level = max(int(r.get("level") or 0) for r in rows)
            if cur_level >= max_level:
                errors.append(f"源兽已满星：{cur_level}/{max_level}，无需吸收经验")
            else:
                row = next((r for r in rows if int(r.get("level") or 0) == cur_level + 1), None)
                current_row = next((r for r in rows if int(r.get("level") or 0) == cur_level), None)
                if row is None or current_row is None:
                    errors.append(f"缺少装备 {cur_define} {cur_level} 星的升星经验配置")
                else:
                    required_exp = int(row.get("totalExp") or 0)
                    need_exp_current = int(current_row.get("needExp") or 0)
                    if current_exp >= required_exp:
                        errors.append(
                            f"源兽经验已满：{current_exp}/{required_exp}，无需继续吸收，可直接升星")
                    if not specs:
                        errors.append("需要 --equipment-materials 指定要吸收的源兽（格式 defineId:level,...）")
                    calc = {}
                    for spec in specs:
                        did = int(spec.get("defineId") or 0)
                        lv = int(spec.get("level") or 0)
                        cnt = int(spec.get("count") or 0)
                        key = f"{did}:{lv}"
                        m_info = (material_infos or {}).get(str(did)) or (material_infos or {}).get(did) or {}
                        m_name = str(m_info.get("name") or "")
                        owned = int(inv.get(key, 0))
                        per = 0
                        if not m_info:
                            errors.append(f"缺少源兽定义 {did} 的配置")
                        elif not m_info.get("canAbsorbed"):
                            errors.append(f"源兽 {did}「{m_name}」不可吸收")
                        elif owned < cnt:
                            errors.append(f"仓库中源兽 {key} 数量不足：需要 {cnt}，当前 {owned}")
                        elif lv > cur_level:
                            errors.append(
                                f"待吸收源兽星级高于当前装备星级：{key} > {cur_level}，无法提供经验")
                        elif lv < 1 or lv > 6:
                            errors.append(f"源兽经验配置不支持星级：{key}")
                        else:
                            pp = (provide_rows_map or {}).get(str(did)) or (provide_rows_map or {}).get(did) or []
                            prow = next((r for r in pp if int(r.get("level") or 0) == lv), None)
                            if prow is None:
                                errors.append(f"缺少源兽 {key} 的经验提供配置")
                            else:
                                ptype = int(prow.get("provideType") or 0)
                                pval = int(prow.get("provideValue") or 0)
                                if ptype == 0:
                                    per = pval
                                elif ptype == 1:
                                    per = int(need_exp_current * pval / 100)
                                elif ptype == 2:
                                    fixed_row = next((r for r in rows if int(r.get("level") or 0) == pval), None)
                                    per = max(int(fixed_row.get("needExp") or 0) - current_exp, 0) if fixed_row else 0
                                else:
                                    errors.append(f"未处理的源兽经验提供类型：{ptype}（{key}）")
                        if per <= 0:
                            if m_info and m_info.get("canAbsorbed") and owned >= cnt and lv <= cur_level and not any(key in e for e in errors):
                                errors.append(f"源兽 {key} 不能提供有效经验")
                        calc[key] = {
                            "key": key, "defineId": did, "level": lv, "name": m_name,
                            "count": cnt, "owned": owned, "canAbsorbed": bool(m_info.get("canAbsorbed")),
                            "provideExpPerUnit": int(per), "providedExp": int(per) * cnt,
                        }
                    for spec in specs:
                        key = f"{int(spec.get('defineId') or 0)}:{int(spec.get('level') or 0)}"
                        absorb_preview.append(calc.get(key, {
                            "key": key, "defineId": int(spec.get("defineId") or 0),
                            "level": int(spec.get("level") or 0), "name": "", "count": int(spec.get("count") or 0),
                            "owned": int(inv.get(key, 0)), "canAbsorbed": False,
                            "provideExpPerUnit": 0, "providedExp": 0,
                        }))
                    provided_exp = sum(int(item.get("providedExp") or 0) for item in absorb_preview)
                    remaining_exp = max(required_exp - current_exp, 0)
                    exp_after_preview = min(required_exp, current_exp + provided_exp)
                    if specs and provided_exp <= 0 and not errors:
                        errors.append("所选源兽不能提供有效经验")
            target = {
                "defineId": cur_define,
                "level": cur_level,
                "name": current.get("name") or (str(rows[0].get("name") or "") if rows else ""),
                "maxLevel": max_level,
            }
    elif action == "breakthrough":
        target_level = int(current["level"]) if current else 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
        if current is None:
            errors.append("该槽位没有装备，不能突破")
        elif not cfg_info:
            errors.append(f"缺少当前装备 {current['defineId']} 的配置")
        else:
            after_id = int(cfg_info.get("idAfterBreak") or 0)
            stone_cost = int(cfg_info.get("breakCostStoneNum") or 0)
            if after_id <= 0:
                errors.append(f"源兽 {current['defineId']}「{current.get('name') or ''}」不可突破")
            elif not cfg_info.get("breakable"):
                errors.append(
                    f"当前源兽 {current['defineId']} 不满足突破条件（目标 {after_id} 的专属适配不成立）")
            if stone_cost > 0:
                materials, materials_error = equipment_material_entries(
                    [(EQUIPMENT_BREAK_STONE_TYPE, EQUIPMENT_BREAK_STONE_ID, stone_cost)],
                    material_balances, material_names)
            target = {
                "defineId": after_id,
                "level": target_level,
                "name": str(cfg_info.get("breakTargetName") or ""),
                "maxLevel": int(cfg_info.get("maxLevel") or 0),
            }
    else:
        errors.append(f"不支持的装备操作：{action}")
        target_level = 0
        required_exp = None
        current_exp = int(current["curExp"]) if current else 0
    errors.extend(materials_error)
    inventory_count = 0
    if target is not None and action == "equip":
        inventory_count = int(inv.get(f"{target['defineId']}:{target['level']}", 0))
    return {
        "operation": "equipment",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "action": action,
        "slot": int(slot),
        "slotCount": int(slot_count),
        "currentEquipment": (
            {"defineId": int(current["defineId"]), "level": int(current["level"]),
             "curExp": int(current["curExp"]), "name": current["name"]}
            if current else None
        ),
        "targetEquipment": target,
        "targetLevel": int(target_level),
        "inventoryCount": int(inventory_count),
        "requiredExp": required_exp,
        "currentExp": int(current_exp),
        "remainingExp": remaining_exp,
        "providedExp": int(provided_exp),
        "expAfterPreview": exp_after_preview,
        "absorbMaterials": absorb_preview,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "equipmentPowerBefore": int(pet.get("equipmentPower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def equipment_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"装备操作被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"装备操作被服务端拒绝（r={r}）"
    return ""


def run_equipment_task(client, pet_id: int, slot: int, action: str, define_id: int | None,
                       level: int | None, apply: bool, settle_seconds: float = 1.0,
                       timeout_ms: int = 20000, equipment_materials: str | None = None) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slot_ok, current = equipment_slot_state(pet_before, slot)
    if not slot_ok:
        plan = make_equipment_plan(pet_before, slot, action, None, level, {}, [], {}, {})
        out["plan"] = plan
        out["errors"].extend(plan["errors"])
        return out
    info = {}
    inventory = {}
    rows = []
    absorb_tokens = []
    absorb_specs = []
    provide_rows_map = {}
    material_infos = {}
    if action == "equip":
        if not define_id or int(define_id) <= 0:
            plan = make_equipment_plan(pet_before, slot, action, None, level, {}, [], {}, {})
            out["plan"] = plan
            out["errors"].extend(plan["errors"])
            return out
        info = read_equipment_info(client, int(define_id), pet_id, timeout_ms=timeout_ms)
        inventory = read_equipment_inventory(client, [int(define_id)], timeout_ms=timeout_ms)
    elif action == "levelup":
        if current is not None:
            rows = read_equipment_level_rows(client, int(current["defineId"]))
    elif action == "breakthrough":
        if current is not None:
            info = read_equipment_info(client, int(current["defineId"]), pet_id, timeout_ms=timeout_ms)
            rows = read_equipment_level_rows(client, int(current["defineId"]))
    elif action == "absorb":
        try:
            pairs = parse_equipment_materials(equipment_materials)
        except ValueError as exc:
            out["errors"].append(str(exc))
            plan = make_equipment_plan(pet_before, slot, action, None, level, {}, [], {}, {})
            out["plan"] = plan
            out["errors"].extend(plan["errors"])
            return out
        absorb_tokens = [f"{d}:{lv}" for d, lv in pairs]
        counts = {}
        for d, lv in pairs:
            key = f"{d}:{lv}"
            counts[key] = counts.get(key, 0) + 1
        for key, cnt in counts.items():
            d, lv = (int(x) for x in key.split(":", 1))
            absorb_specs.append({"defineId": d, "level": lv, "count": cnt})
        if current is not None:
            rows = read_equipment_level_rows(client, int(current["defineId"]))
        ids = sorted({d for d, _ in pairs})
        if ids:
            inventory = read_equipment_inventory(client, ids, timeout_ms=timeout_ms)
            for did in ids:
                material_infos[did] = read_equipment_info(client, did, pet_id, timeout_ms=timeout_ms)
                provide_rows_map[did] = read_equipment_provide_rows(client, did)
    draft = make_equipment_plan(pet_before, slot, action, info, level, inventory, rows, {}, {},
                               absorb_specs=absorb_specs, provide_rows_map=provide_rows_map,
                               material_infos=material_infos)
    draft_specs = [(int(m.get("type") or 0), int(m.get("id") or 0)) for m in draft.get("materials") or []]
    balances, names = read_materials(client, draft_specs, timeout_ms=timeout_ms)
    plan = make_equipment_plan(pet_before, slot, action, info, level, inventory, rows, balances, names,
                               absorb_specs=absorb_specs, provide_rows_map=provide_rows_map,
                               material_infos=material_infos)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    if action == "equip":
        cmd = EQUIPMENT_EQUIP_CMD
        target = plan["targetEquipment"] or {}
        payload = {"pi": int(pet_id), "sti": int(slot),
                   "dpi": int(target.get("defineId") or 0), "lvl": int(target.get("level") or 0)}
    elif action == "absorb":
        cmd = EQUIPMENT_ABSORB_CMD
        payload = {"pi": int(pet_id), "sti": int(slot), "eps": absorb_tokens}
    elif action == "breakthrough":
        cmd = EQUIPMENT_BREAK_CMD
        payload = {"pi": int(pet_id), "si": int(slot), "oks": False}
    else:
        cmd = EQUIPMENT_LEVELUP_CMD
        payload = {"pi": int(pet_id), "sti": int(slot)}
    params = call_xt_write(client, TALENT_EXT, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(equipment_reject_reason(params) or f"装备操作失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("装备操作后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("装备操作后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    _, eq_after = equipment_slot_state(pet_after, slot)
    target = plan["targetEquipment"] or {}
    current_before = plan["currentEquipment"]
    inventory_after = {}
    if action == "equip":
        ids = [int(target.get("defineId") or 0)]
        if current_before:
            ids.append(int(current_before["defineId"]))
        inventory_after = read_equipment_inventory(client, ids, timeout_ms=timeout_ms)
        key = f"{int(target.get('defineId') or 0)}:{int(target.get('level') or 0)}"
        expected_inv = int(plan["inventoryCount"]) - 1
        actual_inv = int(inventory_after.get(key, 0))
        if actual_inv != expected_inv:
            out["errors"].append(
                f"仓库目标源兽数量不一致：期望 {expected_inv}，实际 {actual_inv}")
    elif action == "absorb":
        ids = sorted({int(d) for d, _ in parse_equipment_materials(equipment_materials)})
        inventory_after = read_equipment_inventory(client, ids, timeout_ms=timeout_ms)
        for spec in absorb_specs:
            key = f"{int(spec['defineId'])}:{int(spec['level'])}"
            expected_inv = int(inventory.get(key, 0)) - int(spec["count"])
            actual_inv = int(inventory_after.get(key, 0))
            if actual_inv != expected_inv:
                out["errors"].append(
                    f"仓库吸收材料 {key} 数量不一致：期望 {expected_inv}，实际 {actual_inv}")
    out["after"] = {
        "equipment": (
            {"defineId": int(eq_after["defineId"]), "level": int(eq_after["level"]),
             "curExp": int(eq_after["curExp"]), "name": eq_after["name"]}
            if eq_after else None
        ),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "equipmentPower": int(pet_after.get("equipmentPower") or 0),
        "equipmentMaxPower": int(pet_after.get("equipmentMaxPower") or 0),
        "materials": after_materials,
        "inventory": inventory_after,
    }
    out["delta"] = {
        "equipmentDefineId": (
            int(eq_after["defineId"]) - (int(current_before["defineId"]) if current_before else 0)
            if eq_after else 0
        ),
        "equipmentLevel": (
            int(eq_after["level"]) - (int(current_before["level"]) if current_before else 0)
            if eq_after else 0
        ),
        "equipmentCurExp": (
            int(eq_after["curExp"]) - (int(current_before["curExp"]) if current_before else 0)
            if eq_after else 0
        ),
        "battlePower": int(pet_after.get("battlePower") or 0) - int(plan["battlePowerBefore"]),
        "equipmentPower": int(pet_after.get("equipmentPower") or 0) - int(plan["equipmentPowerBefore"]),
        "materials": material_deltas,
        "inventory": (
            {key: int(inventory_after.get(key, 0)) - int(inventory.get(key, 0))
             for key in sorted(set(inventory) | set(inventory_after))}
            if action in ("equip", "absorb") else {}
        ),
    }
    if action == "equip":
        if eq_after is None or int(eq_after["defineId"]) != int(target.get("defineId") or 0):
            out["errors"].append(
                f"装备回读不一致：期望 {target.get('defineId')}，实际 "
                f"{eq_after['defineId'] if eq_after else None}")
        elif current_before is None and int(eq_after["level"]) != int(target.get("level") or 0):
            out["errors"].append(
                f"装备星级回读不一致：期望 {target.get('level')}，实际 {eq_after['level']}")
    elif action == "breakthrough":
        if eq_after is None:
            out["errors"].append("突破后回读不到装备")
        else:
            expected_after = int(target.get("defineId") or 0)
            if int(eq_after["defineId"]) != expected_after:
                out["errors"].append(
                    f"突破后源兽定义回读不一致：期望 {expected_after}，实际 {eq_after['defineId']}")
            if int(eq_after["level"]) != int(current_before["level"]):
                out["errors"].append(
                    f"突破后星级不应变化：before={current_before['level']}，after={eq_after['level']}")
            if int(eq_after["curExp"]) != int(current_before["curExp"]):
                out["errors"].append(
                    f"突破后经验不应变化：before={current_before['curExp']}，after={eq_after['curExp']}")
    elif action == "absorb":
        if eq_after is None:
            out["errors"].append("吸收经验后回读不到装备")
        else:
            if int(eq_after["defineId"]) != int(current_before["defineId"]):
                out["errors"].append(
                    f"吸收经验后源兽种类变化异常：before={current_before['defineId']}，after={eq_after['defineId']}")
            if int(eq_after["level"]) != int(current_before["level"]):
                out["errors"].append(
                    f"吸收经验后星级不应变化：before={current_before['level']}，after={eq_after['level']}")
            if int(plan.get("providedExp") or 0) > 0 and int(eq_after["curExp"]) <= int(current_before["curExp"]):
                out["errors"].append(
                    f"吸收经验后 curExp 未增加：before={current_before['curExp']}，after={eq_after['curExp']}")
    else:
        if eq_after is None:
            out["errors"].append("升星后回读不到装备")
        else:
            if int(eq_after["defineId"]) != int(current_before["defineId"]):
                out["errors"].append(
                    f"升星后源兽种类变化异常：before={current_before['defineId']}，after={eq_after['defineId']}")
            if int(eq_after["level"]) != int(plan["targetLevel"]):
                out["errors"].append(
                    f"升星后星级回读不一致：期望 {plan['targetLevel']}，实际 {eq_after['level']}")
    return finish_after_write(out, status)


def run_task(client, pet_id: int, upgrade_type: str, apply: bool,
             settle_seconds: float = 1.0, timeout_ms: int = 20000,
             auto_convert_exp: bool = False) -> dict:
    """执行一次预览或写入；auto_convert_exp=True 时经验池不足先转换经验果。"""
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pre = _batch_read_pet_exp_pool(client, pet_id, timeout_ms=timeout_ms)
    if pre is not None:
        pet_before = pre["pet"]
        exp_before = int(pre["expPool"])
    else:
        pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_before is None:
            out["errors"].append(f"背包中找不到精灵 id={pet_id}")
            return out
        exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    race_id = int(pet_before.get("raceId") or 0)
    level_before = int(pet_before.get("level") or 0)
    target_level = compute_target_level(level_before, upgrade_type)
    exp_current = read_level_exp(client, race_id, level_before, timeout_ms=timeout_ms)
    exp_target = read_level_exp(client, race_id, target_level, timeout_ms=timeout_ms)
    plan = make_plan(pet_before, upgrade_type, exp_before, exp_current, exp_target)
    out["plan"] = plan
    if (not plan["feasible"] and auto_convert_exp
            and any("经验池不足" in e for e in plan.get("errors") or [])):
        shortage = max(0, int(plan.get("expCost") or 0) - int(exp_before))
        if shortage > 0:
            conv = run_exp_convert_task(client, shortage, apply=apply,
                                        settle_seconds=settle_seconds, timeout_ms=timeout_ms)
            out["expConvert"] = conv
            merge_write_fields(out, conv)
            if not conv.get("ok"):
                out["errors"].extend(conv.get("errors") or ["经验果转换失败"])
                return out
            if apply:
                exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
                plan = make_plan(pet_before, upgrade_type, exp_before, exp_current, exp_target)
                out["plan"] = plan
            else:
                gain = int(conv["plan"].get("totalGain") or 0)
                plan = make_plan(pet_before, upgrade_type, exp_before + gain, exp_current, exp_target)
                plan["expPoolBefore"] = exp_before
                plan["expConversionGain"] = gain
                plan["expPoolAfter"] = exp_before + gain - int(plan.get("expCost") or 0)
                out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    resp = call_service_write(client, "PetExpPoolService", "levelUp", pet_id, upgrade_type,
                              callback=True, callback_at=2, wait_for="callback", timeout_ms=timeout_ms)
    status = record_write_status(out, resp, require_r=False)
    if status["definiteFail"]:
        out["errors"].append(f"升级被服务端拒绝（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    post = _batch_read_pet_exp_pool(client, pet_id, timeout_ms=timeout_ms)
    if post is not None:
        pet_after = post["pet"]
        exp_after = int(post["expPool"])
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        exp_after = read_exp_pool(client, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    out["after"] = {
        "level": int(pet_after.get("level") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "expPool": int(exp_after),
    }
    out["delta"] = {
        "level": out["after"]["level"] - level_before,
        "battlePower": out["after"]["battlePower"] - int(pet_before.get("battlePower") or 0),
        "expPool": out["after"]["expPool"] - exp_before,
    }
    if out["after"]["level"] != target_level:
        out["errors"].append(
            f"升级回读不一致：期望 {target_level} 级，实际 {out['after']['level']} 级")
    if out["delta"]["expPool"] >= 0:
        out["errors"].append(f"经验池未按预期扣减：delta={out['delta']['expPool']}")
    return finish_after_write(out, status)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="用游戏接口培养单只精灵（默认只读预览，显式 --apply 才写入）")
    p.add_argument("--pet", type=int, default=None, help="精灵 id（背包内 pet.id；--op exp-convert 时不需要）")
    p.add_argument("--op", choices=("levelup", "talent", "stargod", "starwheel", "source", "badge", "proficient", "equipment", "exp-convert"), default="levelup",
                   help="培养操作：levelup=经验池升级，exp-convert=经验果转换到经验池，talent=金币天赋培养/双星星能分配/重组，stargod=星神槽升级/穿戴/卸下，starwheel=星轮点亮/闪耀/突破，source=源兽神觉升级，badge=元魂升级/觉醒，proficient=专精选择/升级，equipment=装备（源兽）装配/升星")
    p.add_argument("--talent-action", choices=("cultivate", "star-exchange", "star-recombine"), default="cultivate",
                   help="天赋操作：cultivate=金币天赋培养（默认），star-exchange=星能分配，star-recombine=星能重组")
    p.add_argument("--talent-from-property", type=int, default=None,
                   help="星能分配来源属性编号（0-11）")
    p.add_argument("--talent-to-property", type=int, default=None,
                   help="星能分配目标属性编号（0-11）")
    p.add_argument("--slot", type=int, default=None, help="槽位编号：星神槽 0-7（--op stargod 时必填）；元魂槽默认 0")
    p.add_argument("--chain", type=int, default=None,
                   help="星轮链编号（--op starwheel 点亮时可选；默认第一条仍有未点亮星迹的链）")
    p.add_argument("--starwheel-action", choices=POLICY.FLAG_VALUE_CHOICES["--starwheel-action"], default="light",
                   help="星轮操作：light=点亮星迹（默认），twinkle=设置星迹闪耀，breakthrough=星轮突破")
    p.add_argument("--starwheel-twinkle-chains", default=None,
                   help="星轮闪耀链编号列表，逗号分隔（--starwheel-action twinkle 时必填）")
    p.add_argument("--source-part", choices=POLICY.FLAG_VALUE_CHOICES["--source-part"], default="star",
                   help="源兽操作：star=升星，stage=升阶")
    p.add_argument("--source-mode", choices=POLICY.FLAG_VALUE_CHOICES["--source-mode"], default="step",
                   help="源兽升级模式：step=升一级/一阶，max=升到上限")
    p.add_argument("--badge-action", choices=POLICY.FLAG_VALUE_CHOICES["--badge-action"], default="upgrade",
                   help="元魂操作：upgrade=升一级，activate=觉醒")
    p.add_argument("--proficient-action", choices=POLICY.FLAG_VALUE_CHOICES["--proficient-action"], default="upgrade",
                   help="专精操作：select=选择专精（需 --proficient-id），upgrade=激活/升级当前专精")
    p.add_argument("--proficient-id", type=int, default=None,
                   help="专精编号（--proficient-action select 时必填）")
    p.add_argument("--proficient-mode", choices=POLICY.FLAG_VALUE_CHOICES["--proficient-mode"], default="normal",
                   help="专精升级模式：normal=普通消耗组，steady=稳定消耗组")
    p.add_argument("--proficient-keep-level", action="store_true",
                   help="切换专精时保留当前等级（消耗 Cost_Keep 对应的潜能果）")
    p.add_argument("--equipment-action", choices=POLICY.FLAG_VALUE_CHOICES["--equipment-action"], default="equip",
                   help="装备操作：equip=装配/替换源兽，absorb=吸收源兽经验，levelup=满经验后升星，breakthrough=突破源兽")
    p.add_argument("--equipment-define-id", type=int, default=None,
                   help="要装配的源兽定义编号（--equipment-action equip 时必填）")
    p.add_argument("--equipment-level", type=int, default=None,
                   help="要装配的源兽星级（省略时选仓库中该源兽可用的最高星级）")
    p.add_argument("--equipment-materials", default=None,
                   help="吸收经验时选择的仓库源兽列表，逗号分隔，格式 defineId:level,...")
    p.add_argument("--stargod-action", choices=POLICY.FLAG_VALUE_CHOICES["--stargod-action"], default="upgrade",
                   help="星神操作：upgrade=星神槽升级（默认），equip=穿戴/替换星神，unload=卸下星神，unlock-space=解锁专用背包空间")
    p.add_argument("--stargod-unlock-count", type=int, default=None,
                   help="解锁星神专用背包空间格数（--stargod-action unlock-space 时必填）")
    p.add_argument("--stargod-define-id", type=int, default=None,
                   help="星神穿戴/替换时指定的星神 defineId")
    p.add_argument("--stargod-mode", choices=POLICY.FLAG_VALUE_CHOICES["--stargod-mode"], default="step",
                   help="星神槽升级模式：step=升一级，max=升到该槽上限")
    p.add_argument("--type", dest="upgrade_type", choices=UPGRADE_TYPES, default="one",
                   help="升级类型：one=升一级，ten=升十级，max=升到满级")
    p.add_argument("--exp-need", type=int, default=None,
                   help="--op exp-convert 要转换出的经验量（省略时转换全部可用经验果）")
    p.add_argument("--auto-convert-exp", action="store_true",
                   help="--op levelup 经验池不足时先自动用经验果转换补足（默认不转换）")
    p.add_argument("--apply", action="store_true", help="真正调用写接口；不传则只读预览")
    p.add_argument("--cdp", default=None, help=f"已登录页面的 CDP 地址（默认环境变量 AOQI_CDP 或 {DEFAULT_CDP}）")
    p.add_argument("--headless", action="store_true", help="用保存的账号凭据另起无头浏览器（可能顶掉现有会话）")
    p.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    p.add_argument("--timeout-ms", type=int, default=20000, help="单次接口等待超时（毫秒）")
    p.add_argument("--settle", type=float, default=1.0, help="写入后回读前的等待秒数")
    p.add_argument("--out", default=DEFAULT_OUT, help="结果输出路径（仓库外，默认 ../aoqi-cultivate.json）")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.op != "exp-convert" and args.pet is None:
        parser.error("--pet 必填（仅 --op exp-convert 可省略）")
    if args.op == "stargod" and args.slot is None and args.stargod_action != "unlock-space":
        parser.error("--op stargod 需要 --slot <0-7>")
    api = load_api_module()
    cdp = args.cdp or os.environ.get("AOQI_CDP") or DEFAULT_CDP
    chromium = find_chromium(args.chromium) if args.headless else args.chromium
    try:
        client = api.AQLibClient(cdp=cdp, headless=args.headless, chromium=chromium,
                                 timeout_ms=args.timeout_ms)
        with client:
            if args.op == "exp-convert":
                result = run_exp_convert_task(client, args.exp_need, args.apply,
                                              settle_seconds=args.settle,
                                              timeout_ms=args.timeout_ms)
            elif args.op == "talent":
                if args.talent_action in ("star-exchange", "star-recombine"):
                    result = run_talent_star_task(client, args.pet, args.talent_action,
                                                  args.talent_from_property, args.talent_to_property,
                                                  args.apply, settle_seconds=args.settle,
                                                  timeout_ms=args.timeout_ms)
                else:
                    result = run_talent_task(client, args.pet, args.apply,
                                             settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "stargod":
                if args.stargod_action == "unlock-space":
                    result = run_stargod_unlock_task(client, args.pet, args.stargod_unlock_count,
                                                     args.apply, settle_seconds=args.settle,
                                                     timeout_ms=args.timeout_ms)
                elif args.stargod_action in ("equip", "unload"):
                    result = run_stargod_wear_task(client, args.pet, args.slot, args.stargod_action,
                                                   args.stargod_define_id, args.apply,
                                                   settle_seconds=args.settle, timeout_ms=args.timeout_ms)
                else:
                    result = run_stargod_task(client, args.pet, args.slot, args.stargod_mode, args.apply,
                                              settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "starwheel":
                if args.starwheel_action == "twinkle":
                    result = run_starwheel_twinkle_task(client, args.pet, args.starwheel_twinkle_chains,
                                                        args.apply, settle_seconds=args.settle,
                                                        timeout_ms=args.timeout_ms)
                elif args.starwheel_action == "breakthrough":
                    result = run_starwheel_breakthrough_task(client, args.pet, args.apply,
                                                             settle_seconds=args.settle,
                                                             timeout_ms=args.timeout_ms)
                else:
                    result = run_starwheel_task(client, args.pet, args.chain, args.apply,
                                                settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "source":
                result = run_source_task(client, args.pet, args.source_part, args.source_mode, args.apply,
                                         settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "badge":
                badge_slot = 0 if args.slot is None else args.slot
                result = run_badge_task(client, args.pet, badge_slot, args.badge_action, args.apply,
                                        settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "proficient":
                result = run_proficient_task(client, args.pet, args.proficient_action, args.proficient_mode,
                                             args.proficient_id, args.proficient_keep_level, args.apply,
                                             settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            elif args.op == "equipment":
                equipment_slot = 0 if args.slot is None else args.slot
                result = run_equipment_task(client, args.pet, equipment_slot, args.equipment_action,
                                            args.equipment_define_id, args.equipment_level, args.apply,
                                            settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                                            equipment_materials=args.equipment_materials)
            else:
                result = run_task(client, args.pet, args.upgrade_type, args.apply,
                                  settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                                  auto_convert_exp=args.auto_convert_exp)
    except Exception as exc:
        result = init_write_fields({"ok": False, "applied": False, "petId": args.pet, "plan": None,
                                    "after": None, "delta": None,
                                    "errors": [f"{type(exc).__name__}: {exc}"]})

    WRITE_UTILS.finalize_write_result(result, action="请先只读复核培养结果")
    write_failed = False
    try:
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    except OSError as exc:
        print(f"写结果失败：{exc}", file=sys.stderr)
        write_failed = True
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if write_failed:
        return EXIT_ERROR
    if result.get("ok"):
        return EXIT_OK
    return EXIT_BLOCKED if result.get("plan") is not None or result.get("applied") else EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())