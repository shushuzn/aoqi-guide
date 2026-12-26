#!/usr/bin/env python3
"""用游戏接口培养单只精灵（支持经验池升级与金币天赋培养）。

默认只读预览：读取精灵当前等级、经验池、目标等级与预计经验消耗；只有用户点名并
显式传入 ``--apply`` 时才调用 ``PetExpPoolService.levelUp`` 写入，并在写入后回读
精灵等级、战力与经验池余额做校验。账号结果只写到仓库外，不提交入库。

用法::

    # 经验池升级只读预览（推荐先跑）
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --headless --chromium /usr/local/bin/chromium

    # 金币天赋培养只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --headless --chromium /usr/local/bin/chromium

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
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate.json")
DEFAULT_CDP = "http://127.0.0.1:9333"
UPGRADE_TYPES = ("one", "ten", "max")
MAX_LEVEL = 120
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_BLOCKED = 2
TALENT_GOLD_COST_LIST = (1000, 2500, 5000, 10000, 15000, 20000)
TALENT_HIGHER_GIFT_GOLD_COST = 1000
TALENT_GOLD_LEVEL_BY = 6
TALENT_DAILY_LIMIT = 999
TALENT_INFO_CMD = "2_1_15_0"
TALENT_CULTIVATE_CMD = "2_1_14"
TALENT_EXT = "PJXExtension"


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_cultivate", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"找不到接口脚本：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_chromium(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    if os.environ.get("AOQI_CHROMIUM"):
        return os.environ["AOQI_CHROMIUM"]
    for cand in ("/usr/local/bin/chromium", shutil.which("chromium"),
                 shutil.which("chromium-browser"), shutil.which("google-chrome")):
        if cand and os.path.exists(cand):
            return cand
    return None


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


def read_pet(client, pet_id: int, timeout_ms: int = 20000) -> dict | None:
    res = _call_ok(client, "PetDataService", "getMyPets", 0, False, timeout_ms=timeout_ms)
    pets = res.get("value") or []
    for p in pets:
        if int(p.get("id") or 0) == int(pet_id):
            return p
    return None


def read_level_exp(client, race_id: int, level: int, timeout_ms: int = 20000) -> int:
    res = _call_ok(client, "PetDataService", "getPetExpByRaceIdAndLevel", race_id, level,
                   timeout_ms=timeout_ms)
    value = res.get("value")
    if value is None:
        raise RuntimeError(f"无法读取 {race_id} 在 {level} 级的经验表")
    return int(value)


def call_xt(client, ext: str, cmd: str, payload: dict, timeout_ms: int = 20000) -> dict:
    """通过页面 SocketClient 发送一条 XT 请求并等待同 cmd 的响应。"""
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
      t = setTimeout(() => finish({{ok: false, error: 'XT timeout'}}), {int(timeout_ms)});
      try {{
        sc.addEventListener(cmd, h);
        sc.sendXtMessage({json.dumps(ext)}, cmd, {json.dumps(payload)});
      }} catch (e) {{
        finish({{ok: false, error: String(e)}});
      }}
    }})"""
    res = client.eval(js)
    if not isinstance(res, dict) or not res.get("ok"):
        detail = res.get("error") if isinstance(res, dict) else str(res)
        raise RuntimeError(f"XT {cmd} 调用失败：{detail}")
    return res.get("params") or {}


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
    if gift_level >= TALENT_GOLD_LEVEL_BY:
        return TALENT_HIGHER_GIFT_GOLD_COST
    if gift_level < 0 or gift_level >= len(TALENT_GOLD_COST_LIST):
        return TALENT_GOLD_COST_LIST[-1]
    return TALENT_GOLD_COST_LIST[gift_level]


def pet_talent_snapshot(pet: dict) -> dict:
    pb = pet.get("petBuild") or {}
    gifted = pb.get("pro_gifted") or {}
    return {
        "gift": int(pet.get("gift") or 0),
        "giftDesc": str(pet.get("giftDesc") or ""),
        "talentPower": int(pet.get("curGiftPower") or 0),
        "maxTalentPower": int(pet.get("maxGiftPower") or 0),
        "sequence": str(gifted.get("sequence") or ""),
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


def run_talent_task(client, pet_id: int, apply: bool,
                    settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = {"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
           "after": None, "delta": None, "errors": []}
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    gold_before = read_gold(client, timeout_ms=timeout_ms)
    dtc_before = read_talent_info(client, timeout_ms=timeout_ms)
    plan = make_talent_plan(pet_before, gold_before, dtc_before)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    params = call_xt(client, TALENT_EXT, TALENT_CULTIVATE_CMD, {"id": int(pet_id)},
                     timeout_ms=timeout_ms)
    r = int(params.get("r") or 0)
    if r != 1:
        out["errors"].append(talent_reject_reason(r))
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("培养后回读不到精灵")
        return out
    gold_after = read_gold(client, timeout_ms=timeout_ms)
    dtc_after = read_talent_info(client, timeout_ms=timeout_ms)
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
    out["ok"] = not out["errors"]
    return out


def run_task(client, pet_id: int, upgrade_type: str, apply: bool,
             settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    """执行一次预览或写入；纯逻辑可由测试注入假客户端。"""
    out = {"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
           "after": None, "delta": None, "errors": []}
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    exp_before = read_exp_pool(client, timeout_ms=timeout_ms)
    race_id = int(pet_before.get("raceId") or 0)
    level_before = int(pet_before.get("level") or 0)
    target_level = compute_target_level(level_before, upgrade_type)
    exp_current = read_level_exp(client, race_id, level_before, timeout_ms=timeout_ms)
    exp_target = read_level_exp(client, race_id, target_level, timeout_ms=timeout_ms)
    plan = make_plan(pet_before, upgrade_type, exp_before, exp_current, exp_target)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    _call_ok(client, "PetExpPoolService", "levelUp", pet_id, upgrade_type,
             callback=True, callback_at=2, wait_for="callback", timeout_ms=timeout_ms)
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    exp_after = read_exp_pool(client, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return out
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
    out["ok"] = not out["errors"]
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="用游戏接口培养单只精灵（默认只读预览，显式 --apply 才写入）")
    p.add_argument("--pet", type=int, required=True, help="精灵 id（背包内 pet.id）")
    p.add_argument("--op", choices=("levelup", "talent"), default="levelup",
                   help="培养操作：levelup=经验池升级，talent=金币天赋培养")
    p.add_argument("--type", dest="upgrade_type", choices=UPGRADE_TYPES, default="one",
                   help="升级类型：one=升一级，ten=升十级，max=升到满级")
    p.add_argument("--apply", action="store_true", help="真正调用写接口；不传则只读预览")
    p.add_argument("--cdp", default=None, help=f"已登录页面的 CDP 地址（默认环境变量 AOQI_CDP 或 {DEFAULT_CDP}）")
    p.add_argument("--headless", action="store_true", help="用保存的账号凭据另起无头浏览器（可能顶掉现有会话）")
    p.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    p.add_argument("--timeout-ms", type=int, default=20000, help="单次接口等待超时（毫秒）")
    p.add_argument("--settle", type=float, default=1.0, help="写入后回读前的等待秒数")
    p.add_argument("--out", default=DEFAULT_OUT, help="结果输出路径（仓库外，默认 ../aoqi-cultivate.json）")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    api = load_api_module()
    cdp = args.cdp or os.environ.get("AOQI_CDP") or DEFAULT_CDP
    chromium = find_chromium(args.chromium) if args.headless else args.chromium
    try:
        client = api.AQLibClient(cdp=cdp, headless=args.headless, chromium=chromium,
                                 timeout_ms=args.timeout_ms)
        with client:
            if args.op == "talent":
                result = run_talent_task(client, args.pet, args.apply,
                                         settle_seconds=args.settle, timeout_ms=args.timeout_ms)
            else:
                result = run_task(client, args.pet, args.upgrade_type, args.apply,
                                  settle_seconds=args.settle, timeout_ms=args.timeout_ms)
    except Exception as exc:
        result = {"ok": False, "applied": False, "petId": args.pet, "plan": None,
                  "after": None, "delta": None, "errors": [f"{type(exc).__name__}: {exc}"]}

    try:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except OSError as exc:
        print(f"写结果失败：{exc}", file=sys.stderr)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("ok"):
        return EXIT_OK
    return EXIT_BLOCKED if result.get("plan") is not None or result.get("applied") else EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())