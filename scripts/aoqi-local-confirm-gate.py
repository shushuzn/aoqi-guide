#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""所有关卡挑战写请求的本地确认硬门禁（sim/confirm.py 结果校验）。

挑战前必须提供 `sim/confirm.py` 输出 JSON；必须同时满足：
- confirmed=true、verdict=confirmed、policy=column；
- panels_complete=true、models_complete=true、rule_gaps=[]、model_gaps=[]；
- seed_sweep.incomplete=false、sensitivity_safe=true；
- stages 中存在目标 stage（或未指定目标时至少一个）cleared=true 且 lineup 非空。

任一条件失败时调用方必须在连接游戏/发送写请求前退出，零写入。
"""
from __future__ import annotations

import argparse
import json
import os
from typing import Any, Iterable


def _load_write_utils():
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_local_confirm", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate_doc(doc: Any, stage_ids: Iterable[str] | None = None) -> tuple[bool, list[str], dict[str, Any]]:
    issues: list[str] = []
    if not isinstance(doc, dict):
        return False, ["本地确认结果不是 JSON 对象"], {}
    if doc.get("confirmed") is not True:
        issues.append("本地确认结果 confirmed 不是 true")
    if doc.get("verdict") != "confirmed":
        issues.append(f"本地确认 verdict={doc.get('verdict')!r}，必须为 'confirmed'")
    if doc.get("policy") != "column":
        issues.append(f"本地确认 policy={doc.get('policy')!r}，必须为 'column'")
    for key in ("panels_complete", "models_complete"):
        if doc.get(key) is not True:
            issues.append(f"本地确认 {key} 不是 true")
    for key in ("rule_gaps", "model_gaps"):
        if doc.get(key):
            issues.append(f"本地确认仍有缺口 {key}")
    seed_sweep = doc.get("seed_sweep")
    if not isinstance(seed_sweep, dict) or seed_sweep.get("incomplete") is not False:
        issues.append("本地确认 seed_sweep 缺失或 incomplete 不是 false")
    if doc.get("sensitivity_safe") is not True:
        issues.append("本地确认 sensitivity_safe 不是 true")
    rows = doc.get("stages")
    if not isinstance(rows, list):
        rows = []
    wanted = [str(x).strip() for x in (stage_ids or []) if str(x).strip()]
    matched_rows: list[dict[str, Any]] = []
    if wanted:
        by_stage = {str(r.get("stage") or ""): r for r in rows if isinstance(r, dict)}
        for sid in wanted:
            row = by_stage.get(sid)
            if row is None:
                issues.append(f"本地确认结果中没有目标关卡 {sid}")
                continue
            if row.get("cleared") is not True:
                issues.append(f"本地确认关卡 {sid} cleared 不是 true")
            lineup = row.get("lineup")
            if not isinstance(lineup, list) or not lineup:
                issues.append(f"本地确认关卡 {sid} 缺少 lineup")
            matched_rows.append(row)
        require_any = False
    else:
        require_any = True
    if require_any:
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get("cleared") is True and isinstance(row.get("lineup"), list) and row.get("lineup"):
                matched_rows.append(row)
        if not matched_rows:
            issues.append("本地确认结果中没有任何 cleared=true 且带 lineup 的关卡")
    summary = {
        "path": None,
        "stageIds": wanted,
        "verdict": doc.get("verdict"),
        "confirmed": doc.get("confirmed"),
        "policy": doc.get("policy"),
        "matchedStages": [str(r.get("stage") or "") for r in matched_rows],
        "lineups": {str(r.get("stage") or ""): r.get("lineup") for r in matched_rows},
    }
    return not issues, issues, summary


def validate_file(path: str, stage_ids: Iterable[str] | None = None) -> tuple[bool, list[str], dict[str, Any]]:
    if not str(path or "").strip():
        return False, ["缺少本地确认结果 --confirm-file（必须先跑 sim/confirm.py 且 verdict=confirmed）"], {}
    try:
        wu = _load_write_utils()
        doc = wu.load_json_file(path, label="本地确认结果")
    except Exception as exc:  # noqa: BLE001
        return False, [f"本地确认结果读取失败：{exc}"], {}
    ok, issues, summary = validate_doc(doc, stage_ids)
    summary["path"] = os.path.abspath(path)
    return ok, issues, summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验关卡挑战本地确认结果（sim/confirm.py 输出）")
    ap.add_argument("--confirm-file", required=True, help="sim/confirm.py 输出 JSON")
    ap.add_argument("--stage-id", action="append", default=[], help="必须已 cleared=true 的关卡 ID；可重复")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出校验摘要")
    args = ap.parse_args(argv)
    ok, issues, summary = validate_file(args.confirm_file, args.stage_id)
    out = {"ok": ok, "issues": issues, "summary": summary}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(("通过：" if ok else "阻断：") + ("；".join(issues) if issues else "本地确认满足"))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
