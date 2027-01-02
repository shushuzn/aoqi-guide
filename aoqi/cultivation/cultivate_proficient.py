"""专精选择与升级核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享读写/材料预取依赖 `aoqi.cultivation.cultivate_support`。
"""
from __future__ import annotations

import time

from aoqi.core import write_utils as WRITE_UTILS

from .cultivate_support import (
    TALENT_EXT,
    _batch_read_pet_after,
    _call_ok,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    parse_proficient_cost_strings,
    read_materials,
    read_pet,
    read_plan_materials,
    record_write_status,
)

PROFICIENT_SELECT_CMD = "2_1_U"
PROFICIENT_UPGRADE_CMD = "2_1_V"
PROFICIENT_FRUIT_ID = 1098
PROFICIENT_COST_KEEP = {0: 0, 1: 1, 2: 2, 3: 4, 4: 7, 5: 12, 6: 18, 7: 25, 8: 35, 9: 45, 10: 60}
PROFICIENT_UP_ODDS = [100, 85, 70, 50, 45, 39, 39, 39, 39, 39]
_PROFICIENT_CONFIG_CACHE: dict[int, dict] = {}
_PROFICIENT_CANDIDATES_CACHE: dict[int, dict] = {}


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
