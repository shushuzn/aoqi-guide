"""金币天赋与天赋星核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享读写/材料预取依赖 `aoqi.cultivation.cultivate_support`。
"""
from __future__ import annotations

import time

from aoqi.cultivation import cultivation_policy as POLICY

from .cultivate_equipment import equipment_material_entries
from .cultivate_support import (
    TALENT_EXT,
    TALENT_INFO_CMD,
    _batch_read_pet_state,
    _call_ok,
    _r_int_value,
    call_xt,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    read_pet,
    record_write_status,
)

TALENT_GOLD_COST_LIST = POLICY.TALENT_GOLD_COST_LIST
TALENT_HIGHER_GIFT_GOLD_COST = POLICY.TALENT_HIGHER_GIFT_GOLD_COST
TALENT_GOLD_LEVEL_BY = POLICY.TALENT_GOLD_LEVEL_BY
TALENT_DAILY_LIMIT = 999
TALENT_CULTIVATE_CMD = "2_1_14"
TALENT_STAR_CMD = "2_1_27"
TALENT_STAR_EXCHANGE_DIAMOND = 20
TALENT_STAR_RECOMBINE_GOLD = 1000
TALENT_STAR_MAX_LEVEL = 6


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
