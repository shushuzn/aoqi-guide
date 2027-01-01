#!/usr/bin/env python3
"""批量卸下无用精灵身上可卸的养成本。

“无用精灵”沿用 `aoqi-cultivate-pareto.py` 的官方进化链口径：默认只选
`evolutionPredecessor`（账号已拥有进化后代而被淘汰的前位形态）与
`duplicateInstance`（同 raceId 只保留养成度最优实例后的重复实例）；显式加
`--include-dominated` 才额外纳入 `dominated`（在帕累托目标向量上被支配）。
只处理背包内精灵；仓库精灵需要先取回背包，本次跳过并在结果中列出。

当前 H5 客户端只暴露星神卸下协议 `2_4_F`：脚本卸下这些精灵所有已装备且非万变格的
普通星神，万变星神格不可卸。装备/源兽、元魂、专精、星轮未发现卸下协议，不在此脚本
处理范围。默认只读预览，只有显式 `--apply` 才写入；结果只写仓库外。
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_cultivate_unload", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-unload.json")
USELESS_STATUSES = ("evolutionPredecessor", "duplicateInstance")
UNLOADABLE_SCOPES = ("stargod",)
UNSUPPORTED_SCOPES = ("equipment", "sourceBeast", "yuanhun", "proficient", "astrolabe")


def load_mod(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _slot_available(slot: dict) -> bool:
    if "available" in slot:
        return bool(slot.get("available"))
    return _int(slot.get("state")) == 1


def snapshot_unloadable_slots(pet: dict) -> tuple[list[dict], list[dict]]:
    """从培养快照提取可卸普通星神槽，并单列不可卸的万变星神格。"""
    unloadable: list[dict] = []
    locked: list[dict] = []
    stargod = pet.get("stargod") if isinstance(pet.get("stargod"), dict) else {}
    slots = stargod.get("slots") if isinstance(stargod.get("slots"), list) else []
    for raw in slots:
        if not isinstance(raw, dict):
            continue
        define_id = _int(raw.get("defineId"))
        if define_id <= 0 or not _slot_available(raw):
            continue
        slot_index = _int(raw.get("index") if raw.get("index") is not None else -1)
        info = {
            "slotIndex": slot_index,
            "defineId": define_id,
            "level": _int(raw.get("level")),
            "quality": _int(raw.get("quality")),
            "changeable": bool(raw.get("changeable")),
        }
        if info["changeable"]:
            info["reason"] = "万变星神格不支持卸下"
            locked.append(info)
        else:
            unloadable.append(info)
    unloadable.sort(key=lambda s: s["slotIndex"])
    locked.sort(key=lambda s: s["slotIndex"])
    return unloadable, locked


def wanted_statuses(include_dominated: bool = False) -> set[str]:
    statuses = set(USELESS_STATUSES)
    if include_dominated:
        statuses.add("dominated")
    return statuses


def plan_unload(state: dict, analysis: dict, include_dominated: bool = False,
                pet_ids: list[int] | None = None) -> dict:
    """按无用精灵口径生成卸下计划；仓库精灵跳过并单独列出。"""
    pets = {_int(p.get("id")): p for p in (state.get("pets") or []) if isinstance(p, dict)}
    wanted = wanted_statuses(include_dominated)
    pet_id_set = set(pet_ids) if pet_ids else None
    candidates: list[dict] = []
    skipped_warehouse: list[dict] = []
    records = analysis.get("allRecords") if isinstance(analysis.get("allRecords"), list) else []
    for rec in sorted(records, key=lambda r: _int(r.get("petId"))):
        if not isinstance(rec, dict):
            continue
        status = str(rec.get("status") or "")
        if status not in wanted:
            continue
        pid = _int(rec.get("petId"))
        if pet_id_set is not None and pid not in pet_id_set:
            continue
        pet = pets.get(pid) or {}
        bag = str(pet.get("bag") or rec.get("bag") or "")
        unloadable, locked = snapshot_unloadable_slots(pet)
        row = {
            "petId": pid,
            "raceId": _int(rec.get("raceId") or pet.get("raceId")),
            "name": str(rec.get("name") or pet.get("name") or ""),
            "status": status,
            "statusReason": str(rec.get("statusReason") or ""),
            "bag": bag,
            "unloadableSlots": unloadable,
            "lockedSlots": locked,
        }
        if bag != "pack":
            row["skipReason"] = "仓库精灵需先取回背包后才能卸下"
            skipped_warehouse.append(row)
            continue
        candidates.append(row)
    slot_count = sum(len(c.get("unloadableSlots") or []) for c in candidates)
    locked_count = sum(len(c.get("lockedSlots") or []) for c in candidates)
    return {
        "candidates": candidates,
        "skippedWarehouse": skipped_warehouse,
        "slotCount": slot_count,
        "lockedSlotCount": locked_count,
        "candidateCount": len(candidates),
        "skippedWarehouseCount": len(skipped_warehouse),
    }


def run_batch(client, cult, candidates: list[dict], apply: bool = False,
              settle_seconds: float = 0.8, timeout_ms: int = 20000,
              progress=None) -> dict:
    """对候选精灵逐槽执行星神卸下；默认只读预览，--apply 才写入。"""
    actions: list[dict] = []
    errors: list[str] = []
    unloaded_by_define: dict[str, int] = {}
    for cand in candidates:
        pid = _int(cand.get("petId"))
        for slot in cand.get("unloadableSlots") or []:
            slot_index = _int(slot.get("slotIndex"))
            res = cult.run_stargod_wear_task(
                client, pid, slot_index, "unload", None, apply=apply,
                settle_seconds=settle_seconds, timeout_ms=timeout_ms)
            entry = {
                "petId": pid,
                "raceId": _int(cand.get("raceId")),
                "name": str(cand.get("name") or ""),
                "slotIndex": slot_index,
                "ok": bool(res.get("ok")),
                "applied": bool(res.get("applied")),
                "errors": list(res.get("errors") or []),
                "plan": res.get("plan"),
                "after": res.get("after"),
                "delta": res.get("delta"),
            }
            actions.append(entry)
            if res.get("ok"):
                if apply and res.get("applied"):
                    plan = res.get("plan") or {}
                    define_id = _int((plan.get("slotBefore") or {}).get("defineId"))
                    if define_id > 0:
                        key = str(define_id)
                        unloaded_by_define[key] = unloaded_by_define.get(key, 0) + 1
            else:
                errors.append(
                    f"petId={pid} slot={slot_index}: " + "；".join(str(x) for x in (res.get("errors") or ["未知错误"])))
            if progress:
                progress(entry)
    applied_count = sum(1 for a in actions if a.get("applied"))
    failed_count = sum(1 for a in actions if not a.get("ok"))
    return {
        "actions": actions,
        "actionCount": len(actions),
        "appliedCount": applied_count,
        "failedCount": failed_count,
        "unloadedByDefine": unloaded_by_define,
        "errors": errors,
        "ok": not errors,
    }


def build_result(state: dict, plan: dict, batch: dict, freshness: dict,
                 apply: bool, include_dominated: bool, pet_ids: list[int] | None = None) -> dict:
    return {
        "schema": "aoqi-cultivate-unload/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stateCollectedAt": state.get("collectedAt"),
        "stateFreshness": freshness,
        "apply": bool(apply),
        "includeDominated": bool(include_dominated),
        "petIds": list(pet_ids or []),
        "unloadableScopes": list(UNLOADABLE_SCOPES),
        "unsupportedScopes": list(UNSUPPORTED_SCOPES),
        "candidateCount": plan["candidateCount"],
        "slotCount": plan["slotCount"],
        "lockedSlotCount": plan["lockedSlotCount"],
        "skippedWarehouseCount": plan["skippedWarehouseCount"],
        "candidates": plan["candidates"],
        "skippedWarehouse": plan["skippedWarehouse"],
        "actionCount": batch["actionCount"],
        "appliedCount": batch["appliedCount"],
        "failedCount": batch["failedCount"],
        "unloadedByDefine": batch["unloadedByDefine"],
        "actions": batch["actions"],
        "errors": batch["errors"],
        "ok": bool(batch["ok"]),
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="卸下无用精灵的可卸星神（默认只读预览，显式 --apply 才写入）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"培养状态 JSON 路径（默认 {DEFAULT_STATE}）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结果输出路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    ap.add_argument("--include-dominated", action="store_true",
                    help="除进化前位/重复实例外，额外纳入帕累托被支配（dominated）精灵")
    ap.add_argument("--pet-ids", help="只用指定精灵实例 id（逗号分隔）过滤无用精灵集合")
    ap.add_argument("--max-state-age-minutes", type=float, default=30,
                    help="培养状态缓存有效期（分钟，默认 30）；过期时拒绝执行")
    ap.add_argument("--allow-stale", action="store_true", help="显式允许使用已过期的培养状态缓存")
    ap.add_argument("--apply", action="store_true", help="真正调用 2_4_F 卸下星神；不传则只做只读预览")
    ap.add_argument("--settle", type=float, default=0.8, help="写入后回读等待秒数")
    ap.add_argument("--timeout-ms", type=int, default=20000, help="单次接口等待超时（毫秒）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    pet_ids = None
    if args.pet_ids:
        try:
            pet_ids = [int(x.strip()) for x in args.pet_ids.replace("，", ",").split(",") if x.strip()]
        except ValueError:
            print("错误：--pet-ids 必须是逗号分隔的整数实例 id", file=sys.stderr)
            return 2
        if not pet_ids:
            print("错误：--pet-ids 不能为空", file=sys.stderr)
            return 2
    try:
        with open(os.path.abspath(args.state), "r", encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"错误：无法读取培养状态文件：{exc}", file=sys.stderr)
        return 2
    pareto = load_mod("aoqi_cultivate_unload_pareto", "aoqi-cultivate-pareto.py")
    fresh = pareto.state_freshness(state, args.max_state_age_minutes)
    if not args.allow_stale and fresh["stale"]:
        print(
            f"错误：培养状态缓存不可用（{fresh['reason']}）；请重新运行 "
            "scripts/aoqi-cultivation-scan.py 刷新，或显式加 --allow-stale 忽略。",
            file=sys.stderr,
        )
        return 2
    try:
        analysis = pareto.analyze(state)
    except (RuntimeError, ValueError) as exc:
        print(f"错误：帕累托分析失败：{exc}", file=sys.stderr)
        return 2
    plan = plan_unload(state, analysis, include_dominated=args.include_dominated, pet_ids=pet_ids)
    for skipped in plan["skippedWarehouse"]:
        print(
            f"跳过仓库精灵：petId={skipped['petId']} {skipped['name']}（{skipped['skipReason']}）",
            file=sys.stderr,
        )
    cult = load_mod("aoqi_cultivate_unload_cult", "aoqi-cultivate.py")
    api = cult.load_api_module()
    chromium = cult.find_chromium(args.chromium) if args.headless else args.chromium
    cdp = args.cdp or os.environ.get("AOQI_CDP") or cult.DEFAULT_CDP
    client = api.AQLibClient(cdp=cdp, headless=bool(args.headless), chromium=chromium,
                             startup_timeout=60, timeout_ms=args.timeout_ms)
    started = time.monotonic()

    def _progress(entry: dict):
        if entry.get("applied"):
            status = "写入成功"
        elif entry.get("ok"):
            status = "预览可卸"
        else:
            status = "阻断"
        err = "；".join(str(x) for x in (entry.get("errors") or []))[:160]
        line = (
            f"[进度 +{time.monotonic() - started:.1f}s] petId={entry['petId']} "
            f"slot={entry['slotIndex']} {status}"
        )
        if err:
            line += f" | {err}"
        print(line, file=sys.stderr, flush=True)

    try:
        with client:
            batch = run_batch(
                client, cult, plan["candidates"], apply=args.apply,
                settle_seconds=args.settle, timeout_ms=args.timeout_ms, progress=_progress)
    except (RuntimeError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    result = build_result(state, plan, batch, fresh, args.apply, args.include_dominated, pet_ids)
    result["elapsedSec"] = round(time.monotonic() - started, 2)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    print(json.dumps({
        "candidateCount": result["candidateCount"],
        "slotCount": result["slotCount"],
        "lockedSlotCount": result["lockedSlotCount"],
        "skippedWarehouseCount": result["skippedWarehouseCount"],
        "actionCount": result["actionCount"],
        "appliedCount": result["appliedCount"],
        "failedCount": result["failedCount"],
        "unloadedByDefine": result["unloadedByDefine"],
        "out": out_path,
    }, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())