#!/usr/bin/env python3
"""回归兑换商店只读可行组合规划（不发送任何游戏写请求）。

读取 `aoqi-activity.py` 生成的回归兑换只读预览和拥有精灵缓存，严格按兑换奖励类型筛选：
- PetGain：兑换后直接获得，可进入候选；
- PetOpen：兑换后开启 PetOpen 面板；evoType=3「新获得或进化」有已拥有前置时优先放入前置继承，
  无前置可直接新获得并标注 `directNew`；evoType=1 仅直接新获得；evoType=2 要求 `prereqOwned == true`；
- Choice：只在任选选项中存在 `obtainableNow == true` 的选项时进入候选，并展开具体选项；
- unknown / 状态未知：一律排除并列出原因，禁止按直接领取推荐。

输出只包含仓库外的规划 JSON，不自动兑换；调用方必须把结果交给用户确认后再走领取门禁。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_reback_exchange_plan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_PREVIEW = os.path.join(os.path.dirname(REPO), "aoqi-activity-reback-task-preview.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-reback-exchange-plan.json")
DEFAULT_SPIRITS = os.path.join(REPO, "docs", "data", "spirits-index.json")


def load_activity_module():
    path = os.path.join(HERE, "aoqi-activity.py")
    spec = importlib.util.spec_from_file_location("aoqi_activity_for_plan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_power_map(path: str | None) -> dict[str, int]:
    if not path or not os.path.isfile(path):
        return {}
    data = WRITE_UTILS.load_json_object(path, label="精灵图鉴索引")
    cols = data.get("cols") or []
    rows = data.get("rows") or []
    if not isinstance(cols, list) or not isinstance(rows, list):
        raise ValueError(f"精灵图鉴索引 cols/rows 必须是列表：{path}")
    if "name" not in cols or "power" not in cols:
        raise ValueError(f"精灵图鉴索引缺少 name/power 列：{path}")
    ni, pi = cols.index("name"), cols.index("power")
    out: dict[str, int] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) <= max(ni, pi):
            raise ValueError(f"精灵图鉴索引 rows 第 {index} 项格式非法：{path}")
        raw_power = row[pi]
        if isinstance(raw_power, bool):
            raise ValueError(f"精灵图鉴索引 rows 第 {index} 项 power 非法：{path}")
        try:
            out[str(row[ni])] = int(raw_power or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"精灵图鉴索引 rows 第 {index} 项 power 非法：{path}") from exc
    return out


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def build_candidates(pets: list, power_map: dict[str, int],
                     owned_races: set[int] | None = None) -> tuple[list, list, list]:
    """把已标注的预览商品拆成可购买项（含任选选项）与阻断/未知项。

    `owned_races` 非空时，目标 raceId 已拥有的商品/任选选项不得进入推荐，按阻断项处理。
    """
    owned = {int(x) for x in (owned_races or set()) if _int(x) > 0}
    offers: list[dict] = []
    blocked: list[dict] = []
    unknown: list[dict] = []
    seen_races: set[int] = set()
    for p in sorted((x for x in pets if isinstance(x, dict)), key=lambda x: (_int(x.get("cost")), _int(x.get("index")))):
        shop_index = _int(p.get("index"))
        cost = _int(p.get("cost"))
        etype = p.get("exchangeType") or "unknown"
        obtainable = p.get("obtainableNow")
        target_owned = p.get("targetOwned") is True or _int(p.get("raceId")) in owned
        if obtainable is not True or target_owned:
            rec = {
                "shopIndex": shop_index, "name": p.get("name"), "cost": cost,
                "exchangeType": etype, "exchangeTypeLabel": p.get("exchangeTypeLabel") or "未知",
                "prereqRaceId": _int(p.get("prereqRaceId")),
                "prereqName": p.get("prereqName") or "",
                "prereqOwned": p.get("prereqOwned"),
                "targetOwned": bool(target_owned),
                "reason": "目标精灵已拥有" if target_owned else (p.get("blockedReason") or "状态未知，禁止推荐"),
            }
            if target_owned:
                blocked.append(rec)
            elif obtainable is None or etype == "unknown":
                unknown.append(rec)
            else:
                blocked.append(rec)
            continue

        choices: list[dict] = []
        if etype == "Choice":
            for o in p.get("options") or []:
                if not isinstance(o, dict) or o.get("obtainableNow") is not True:
                    continue
                rid = _int(o.get("raceId"))
                if not rid or rid in seen_races or rid in owned or o.get("targetOwned") is True:
                    continue
                otype = o.get("exchangeType") or "unknown"
                direct_new = bool(o.get("directNew"))
                if otype == "PetGain":
                    action = "任选直接获得"
                elif direct_new:
                    action = "任选新获得或进化（无前置直接新获得）"
                else:
                    action = "任选开启进化（使用已拥有前置继承）"
                choices.append({
                    "shopIndex": shop_index, "name": o.get("name"), "cost": cost,
                    "raceId": rid, "exchangeType": otype, "exchangeTypeLabel": o.get("exchangeTypeLabel") or "",
                    "prereqRaceId": _int(o.get("prereqRaceId")), "prereqName": o.get("prereqName") or "",
                    "prereqOwned": o.get("prereqOwned"), "directNew": direct_new,
                    "evoType": _int(o.get("evoType")), "action": action,
                    "power": int(power_map.get(str(o.get("name")), 0)),
                })
                seen_races.add(rid)
            if not choices:
                blocked.append({
                    "shopIndex": shop_index, "name": p.get("name"), "cost": cost,
                    "exchangeType": etype, "exchangeTypeLabel": p.get("exchangeTypeLabel") or "未知",
                    "prereqRaceId": _int(p.get("prereqRaceId")), "prereqName": p.get("prereqName") or "",
                    "prereqOwned": p.get("prereqOwned"), "targetOwned": True,
                    "reason": "任选选项均已拥有或不可获取",
                })
                continue
        elif etype in ("PetGain", "PetOpen"):
            rid = _int(p.get("raceId"))
            if rid and (rid in seen_races or rid in owned):
                if rid in owned:
                    blocked.append({
                        "shopIndex": shop_index, "name": p.get("name"), "cost": cost,
                        "exchangeType": etype, "exchangeTypeLabel": p.get("exchangeTypeLabel") or "未知",
                        "prereqRaceId": _int(p.get("prereqRaceId")), "prereqName": p.get("prereqName") or "",
                        "prereqOwned": p.get("prereqOwned"), "targetOwned": True,
                        "reason": "目标精灵已拥有",
                    })
                continue
            direct_new = bool(p.get("directNew"))
            if etype == "PetGain":
                action = "直接获得"
            elif direct_new:
                action = "新获得或进化（无前置直接新获得）"
            else:
                action = "开启进化（使用已拥有前置继承）"
            choices.append({
                "shopIndex": shop_index, "name": p.get("name"), "cost": cost,
                "raceId": rid, "exchangeType": etype, "exchangeTypeLabel": p.get("exchangeTypeLabel") or "",
                "prereqRaceId": _int(p.get("prereqRaceId")), "prereqName": p.get("prereqName") or "",
                "prereqOwned": p.get("prereqOwned"), "directNew": direct_new,
                "evoType": _int(p.get("evoType")), "action": action,
                "power": int(power_map.get(str(p.get("name")), 0)),
            })
            if rid:
                seen_races.add(rid)
        if choices:
            offers.append({"shopIndex": shop_index, "cost": cost, "choices": choices})
    return offers, blocked, unknown


def solve_plans(offers: list[dict], budget: int, top_n: int = 5) -> list[dict]:
    """枚举不超过预算的可行组合；同一商品只选一个选项。"""
    if budget <= 0 or not offers:
        return []
    best_per_offer = []
    for offer in offers:
        if offer["cost"] <= budget and offer["choices"]:
            # 同一商品内选择战力最高的可行选项作为最优组合候选项；其他选项仍在 candidates 中完整展示。
            best = max(offer["choices"], key=lambda c: (int(c.get("power") or 0), -int(c.get("raceId") or 0)))
            best_per_offer.append({"shopIndex": offer["shopIndex"], "cost": offer["cost"], "choice": best})
    best_per_offer.sort(key=lambda x: (int(x["choice"].get("power") or 0), x["cost"]), reverse=True)
    if not best_per_offer:
        return []
    if len(best_per_offer) > 18:
        # 极端情况下用 0/1 背包保留最优方案，避免组合爆炸。
        states = {0: (0, 0, [])}
        for offer in best_per_offer:
            cost = offer["cost"]
            val = int(offer["choice"].get("power") or 0)
            nxt = dict(states)
            for used, (cnt, power, items) in states.items():
                nc = used + cost
                if nc > budget:
                    continue
                cand = (cnt + 1, power + val, items + [offer])
                old = nxt.get(nc)
                if old is None or (cand[0], cand[1]) > (old[0], old[1]):
                    nxt[nc] = cand
            states = nxt
        best_state = max(states.items(), key=lambda kv: (kv[1][0], kv[1][1], kv[0]))
        return [format_plan(best_state[0], [o["choice"] for o in best_state[1][2]], budget)]
    results: list[tuple] = []

    def dfs(i: int, spent: int, chosen: list[dict]):
        if i == len(best_per_offer):
            results.append((len(chosen), sum(int(c.get("power") or 0) for c in chosen), spent, list(chosen)))
            return
        dfs(i + 1, spent, chosen)
        offer = best_per_offer[i]
        if spent + offer["cost"] <= budget:
            chosen.append(offer["choice"])
            dfs(i + 1, spent + offer["cost"], chosen)
            chosen.pop()

    dfs(0, 0, [])
    results.sort(key=lambda r: (r[0], r[1], r[2]), reverse=True)
    plans = []
    seen = set()
    for count, power, spent, chosen in results:
        key = tuple(sorted(int(c.get("raceId") or 0) for c in chosen))
        if key in seen:
            continue
        seen.add(key)
        plans.append(format_plan(spent, chosen, budget))
        if len(plans) >= top_n:
            break
    return plans


def format_plan(spent: int, chosen: list[dict], budget: int) -> dict:
    items = sorted(chosen, key=lambda c: (-int(c.get("cost") or 0), int(c.get("shopIndex") or 0)))
    return {
        "petCount": len(items),
        "totalPower": sum(int(c.get("power") or 0) for c in items),
        "totalCost": spent,
        "remaining": budget - spent,
        "items": items,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="回归兑换商店只读可行组合规划（不发送游戏写请求）")
    ap.add_argument("--preview", default=DEFAULT_PREVIEW, help=f"aoqi-activity.py 回归兑换只读预览 JSON（默认 {DEFAULT_PREVIEW}）")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help=f"拥有精灵缓存（默认 {DEFAULT_OWNED}）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出规划 JSON（默认 {DEFAULT_OUT}；只写仓库外）")
    ap.add_argument("--budget", type=int, default=0, help="回归精灵币预算；不传则读取预览中的 exchangeCurrencies[2]")
    ap.add_argument("--top", type=int, default=5, help="输出前 N 个可行组合（默认 5）")
    ap.add_argument("--spirits-index", default=DEFAULT_SPIRITS, help="精灵图鉴索引（用于补偿战力排序）")
    args = ap.parse_args(argv)

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if not os.path.isfile(args.preview):
        print(json.dumps({"ok": False, "error": f"预览文件不存在：{args.preview}"}, ensure_ascii=False))
        return 2

    try:
        preview = WRITE_UTILS.load_json_object(args.preview, label="回归兑换预览")
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    act = (preview.get("activities") or {}).get("reback-task")
    if not isinstance(act, dict):
        print(json.dumps({"ok": False, "error": "预览中缺少 activities.reback-task"}, ensure_ascii=False))
        return 2

    activity_mod = load_activity_module()
    owned_races, owned_info = activity_mod.load_owned_races(args.owned)
    if owned_races is None:
        print(json.dumps({"ok": False, "error": f"拥有精灵缓存不可用：{owned_info.get('error')}"}, ensure_ascii=False))
        return 2

    pets = act.get("exchangeablePets") or []
    meta_by_index = activity_mod.REBACK_EXCHANGE_PET_META
    for p in pets:
        if not isinstance(p, dict):
            continue
        if not p.get("exchangeType") and p.get("index") in meta_by_index:
            p.update(meta_by_index[p["index"]])
        activity_mod.annotate_exchange_offer(p, owned_races)

    budget = int(args.budget or ((act.get("initial") or {}).get("exchangeCurrencies") or {}).get("2") or 0)
    if budget <= 0:
        print(json.dumps({"ok": False, "error": "预览中没有可用的回归精灵币余额，请重新预览或传 --budget"}, ensure_ascii=False))
        return 2

    try:
        power_map = load_power_map(args.spirits_index)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    offers, blocked, unknown = build_candidates(pets, power_map, owned_races)
    candidates = [c for o in offers for c in o["choices"]]
    plans = solve_plans(offers, budget, max(1, int(args.top)))
    result = {
        "ok": True,
        "schema": "aoqi-reback-exchange-plan/1",
        "readOnly": True,
        "budget": budget,
        "budgetCurrency": "回归精灵币",
        "ownedCache": owned_info,
        "previewCollectedAt": preview.get("collectedAt"),
        "candidateCount": len(candidates),
        "candidates": candidates,
        "blocked": blocked,
        "unknown": unknown,
        "bestPlan": plans[0] if plans else None,
        "plans": plans,
        "note": "只读规划，不发送任何游戏请求；PetOpen 的 evoType=3 有已拥有前置时优先放入前置继承，无前置才直接新获得，evoType=1 直接新获得，evoType=2 必须使用已拥有前置精灵进入进化面板；unknown/状态未知项一律排除。执行兑换仍需用户确认并走既有门禁。",
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    print(json.dumps({
        "ok": True, "out": out_path, "budget": budget,
        "candidateCount": len(candidates), "blockedCount": len(blocked), "unknownCount": len(unknown),
        "bestPlan": plans[0] if plans else None,
        "note": result["note"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())