#!/usr/bin/env python3
"""按帕累托前沿自动培养精灵，直到各项材料不足或培养完成。

流程：只读采集当前培养状态 → 计算帕累托前沿 → 按前沿顺序逐只尝试可执行培养项
（等级 / 天赋金币 / 星神槽 / 星轮点亮与突破 / 源兽神觉升阶 / 元魂升级与觉醒），
每次写入都复用 `aoqi-cultivate.py` 的预览阻断与回读校验；某项被材料或条件阻断后
停止该项并继续下一项，直到前沿精灵都无可行动作或达到动作上限。默认只读，只有
显式 `--apply` 才真正写入；结果只写仓库外。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-pareto-auto.json")
DEFAULT_ERAS = "灵初,神运"


def load_mod(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def compact_result(op: str, pet_id: int, res: dict) -> dict:
    plan = res.get("plan") or {}
    return {
        "op": op,
        "petId": pet_id,
        "ok": bool(res.get("ok")),
        "applied": bool(res.get("applied")),
        "errors": list(res.get("errors") or []),
        "planSummary": {
            k: plan.get(k) for k in (
                "targetLevel", "goldCost", "slot", "chain", "targetStage", "targetLevel",
                "badgeAction", "proficientId", "materials",
            ) if k in plan
        },
        "delta": res.get("delta"),
        "afterBattlePower": (res.get("after") or {}).get("battlePower")
        or (res.get("after") or {}).get("power"),
    }


def run_auto(client, cult, pareto, state: dict, apply: bool = False,
             settle_seconds: float = 0.8, timeout_ms: int = 20000,
             max_actions: int = 150, max_talent_per_pet: int = 5,
             max_loops_per_op: int = 20, log: list | None = None) -> dict:
    actions_log = log if log is not None else []
    result = pareto.analyze(state)
    frontier = result.get("priorityFrontier") or result.get("frontier") or []
    stop_reasons: list[str] = []
    action_count = 0

    def do(op, pet_id, fn):
        nonlocal action_count
        if action_count >= max_actions:
            return None
        try:
            res = fn()
        except Exception as exc:  # 保持循环可继续，记录异常
            actions_log.append({"op": op, "petId": pet_id, "ok": False, "applied": False,
                                "errors": [f"异常：{exc}"]})
            return False
        entry = compact_result(op, pet_id, res)
        actions_log.append(entry)
        if entry["applied"]:
            action_count += 1
        return entry

    for rec in frontier:
        if action_count >= max_actions:
            stop_reasons.append(f"达到动作上限 {max_actions}")
            break
        pid = int(rec["petId"])
        ops = [a.get("op") for a in rec.get("nextActions") or []]
        if "levelup" in ops:
            done = False
            for mode in ("max", "ten", "one"):
                for _ in range(max_loops_per_op):
                    e = do("levelup", pid, lambda m=mode: cult.run_task(
                        client, pid, m, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                    if e is None:
                        done = True; break
                    if not e.get("applied"):
                        break
                    if mode == "max":
                        done = True; break
                if done:
                    break
            if action_count >= max_actions:
                stop_reasons.append(f"达到动作上限 {max_actions}"); break
        if "talent" in ops:
            for _ in range(max_talent_per_pet):
                e = do("talent", pid, lambda: cult.run_talent_task(
                    client, pid, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                if e is None or not e.get("applied"):
                    break
            if action_count >= max_actions:
                stop_reasons.append(f"达到动作上限 {max_actions}"); break
        if "stargod" in ops:
            try:
                live_slots = cult.read_stargod_slots_live(client, pid, timeout_ms=timeout_ms)
            except Exception:
                live_slots = []
            slots = [int(s.get("index") or 0) for s in live_slots if int(s.get("state") or 0) == 1]
            for slot in slots:
                # 先尝试一次 max，材料不足以升满时退回 step 循环
                e = do("stargod", pid, lambda s=slot: cult.run_stargod_task(
                    client, pid, s, "max", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                if e is None:
                    break
                if e.get("applied"):
                    continue
                for _ in range(max_loops_per_op):
                    e = do("stargod", pid, lambda s=slot: cult.run_stargod_task(
                        client, pid, s, "step", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                    if e is None or not e.get("applied"):
                        break
            if action_count >= max_actions:
                stop_reasons.append(f"达到动作上限 {max_actions}"); break
        if "starwheel" in ops:
            for _ in range(max_loops_per_op):
                e = do("starwheel", pid, lambda: cult.run_starwheel_task(
                    client, pid, None, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                if e is None or not e.get("applied"):
                    break
            e = do("starwheel-breakthrough", pid, lambda: cult.run_starwheel_breakthrough_task(
                client, pid, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
            if action_count >= max_actions:
                stop_reasons.append(f"达到动作上限 {max_actions}"); break
        if "source" in ops:
            for _ in range(max_loops_per_op):
                e = do("source", pid, lambda: cult.run_source_task(
                    client, pid, "stage", "step", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                if e is None or not e.get("applied"):
                    break
            if action_count >= max_actions:
                stop_reasons.append(f"达到动作上限 {max_actions}"); break
        if "badge" in ops:
            for slot in (0, 1):
                for _ in range(max_loops_per_op):
                    e = do("badge", pid, lambda s=slot: cult.run_badge_task(
                        client, pid, s, "upgrade", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                    if e is None or not e.get("applied"):
                        break
                e = do("badge-activate", pid, lambda s=slot: cult.run_badge_task(
                    client, pid, s, "activate", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                if e is None:
                    break
            if action_count >= max_actions:
                stop_reasons.append(f"达到动作上限 {max_actions}"); break

    return {
        "ok": True,
        "applied": bool(apply),
        "frontierCount": len(frontier),
        "frontierPetIds": [int(r["petId"]) for r in frontier],
        "actionCount": action_count,
        "actions": actions_log,
        "stopReasons": stop_reasons,
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="按帕累托前沿自动培养精灵（默认只读，显式 --apply 才写入）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="用保存的账号凭据另起无头浏览器")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--eras", default=DEFAULT_ERAS, help=f"采集时代，逗号分隔（默认 {DEFAULT_ERAS}）")
    ap.add_argument("--apply", action="store_true", help="真正调用写接口；不传则只做只读遍历")
    ap.add_argument("--settle", type=float, default=0.8, help="写入后回读等待秒数")
    ap.add_argument("--timeout-ms", type=int, default=20000, help="单次接口等待超时（毫秒）")
    ap.add_argument("--max-actions", type=int, default=150, help="最多写入动作数")
    ap.add_argument("--max-talent-per-pet", type=int, default=5, help="单只精灵最多金币天赋尝试次数")
    ap.add_argument("--max-loops-per-op", type=int, default=20, help="单只精灵单项操作最多连续成功次数")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结果输出路径（默认 {DEFAULT_OUT}；建议放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cult = load_mod("aoqi_cultivate_auto_cult", "aoqi-cultivate.py")
    pareto = load_mod("aoqi_cultivate_auto_pareto", "aoqi-cultivate-pareto.py")
    scan = load_mod("aoqi_cultivate_auto_scan", "aoqi-cultivation-scan.py")
    api = cult.load_api_module()
    chromium = cult.find_chromium(args.chromium) if args.headless else args.chromium
    cdp = args.cdp or os.environ.get("AOQI_CDP") or cult.DEFAULT_CDP
    client = api.AQLibClient(cdp=cdp, headless=bool(args.headless), chromium=chromium,
                             startup_timeout=60, timeout_ms=args.timeout_ms)
    eras = scan.parse_eras(args.eras)
    try:
        with client:
            state = client.eval(scan.build_scan_js(eras, 0))
            state["schema"] = "aoqi-cultivation-state/1"
            state["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            res = run_auto(client, cult, pareto, state, apply=args.apply,
                           settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                           max_actions=args.max_actions,
                           max_talent_per_pet=args.max_talent_per_pet,
                           max_loops_per_op=args.max_loops_per_op)
            res["collectedAt"] = state["collectedAt"]
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps({"frontierCount": res["frontierCount"], "actionCount": res["actionCount"],
                      "out": out_path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
