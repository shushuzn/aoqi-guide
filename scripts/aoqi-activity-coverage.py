#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-activity-coverage.py 官方活动入口全量归属审计。

输入官方 `activityconfig.json` 快照，对每个唯一活动入口给出唯一归属：
- `extended`：由 `scripts/data/activity-extended.json` 统一包装（读写或阻断）；
- `dedicated`：由已存在的专用脚本覆盖；
- `script_literal`：脚本中已直接引用该配置键；
- `archived_unwrapped`：历史批次/旧全场景入口，仅登记归档，不启用自动读写。
脚本强制校验最近三批日期桶全部有归属；结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
from collections import defaultdict
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_MANIFEST = os.path.join(HERE, "data", "activity-extended.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity-coverage.json")
SCHEMA = "aoqi-activity-coverage/1"


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_activity_coverage", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()

# 未写入扩展清单、但由专用脚本直接覆盖的最近活动入口。
DEDICATED_WRAPPERS = {
    "lingchuwen": "scripts/aoqi-lingchuwen.py",
    "lingchuvictoria": "scripts/aoqi-claim-apply.py",
    "chargevipexchangegift251031": "scripts/aoqi-vipdiamond-events.py",
    "teamdiamondgaingiftv4": "scripts/aoqi-vipdiamond-events.py",
    "seasonpves4": "scripts/aoqi-seasonpves4.py",
    "longtingxunli": "scripts/aoqi-longtingxunli.py",
    "seasonexchangeshop": "scripts/aoqi-s4-shop.py",
}


class CoverageError(ValueError):
    """活动配置或审计参数非法。"""


def load_json(path: str, label: str) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise CoverageError(f"无法读取{label}：{path}：{exc}") from exc


def load_manifest(path: str = DEFAULT_MANIFEST) -> dict[str, dict[str, Any]]:
    raw = load_json(path, "扩展活动清单")
    acts = raw.get("activities") if isinstance(raw, dict) else None
    if not isinstance(acts, list):
        raise CoverageError("扩展活动清单缺少 activities")
    return {str(a["key"]): a for a in acts if isinstance(a, dict) and a.get("key")}


def script_text(scripts_dir: str = HERE) -> str:
    chunks = []
    for name in sorted(os.listdir(scripts_dir)):
        if name.endswith(".py") and name != os.path.basename(__file__):
            with open(os.path.join(scripts_dir, name), encoding="utf-8", errors="ignore") as f:
                chunks.append(f.read())
    return "\n".join(chunks)


def date_buckets(config: dict[str, Any]) -> list[str]:
    return sorted(k for k in config if isinstance(k, str) and k.isdigit() and len(k) == 8)


def collect_entries(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for bucket, items in config.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not str(item.get("name") or "").strip():
                continue
            key = str(item["name"]).strip()
            row = entries.setdefault(key, {"key": key, "buckets": [], "desc": "", "entryFile": ""})
            if bucket not in row["buckets"]:
                row["buckets"].append(bucket)
            row["desc"] = row["desc"] or str(item.get("desc") or "")
            row["entryFile"] = row["entryFile"] or str(item.get("entryFile") or "")
    return entries


def build_report(config: dict[str, Any], manifest: dict[str, dict[str, Any]],
                 scripts_dir: str = HERE) -> dict[str, Any]:
    entries = collect_entries(config)
    if not entries:
        raise CoverageError("活动配置为空")
    buckets = date_buckets(config)
    latest_buckets = buckets[-3:]
    text = script_text(scripts_dir)
    status_counts: dict[str, int] = defaultdict(int)
    rows = []
    latest_uncovered = []
    for key, entry in sorted(entries.items()):
        buckets_for = sorted(entry["buckets"], reverse=True)
        is_recent = any(b in latest_buckets for b in buckets_for)
        in_allscene = "allscene" in buckets_for
        if key in manifest:
            item = manifest[key]
            status = "extended"
            wrapper = "scripts/aoqi-activity-extended.py"
            detail = f"{item.get('policy')}/{item.get('protocol')}/{item.get('category')}"
        elif key in DEDICATED_WRAPPERS:
            status = "dedicated"
            wrapper = DEDICATED_WRAPPERS[key]
            detail = "专用脚本包装"
        elif key in text:
            status = "script_literal"
            wrapper = "scripts/*.py"
            detail = "脚本直接引用配置键"
        else:
            status = "archived_unwrapped"
            wrapper = ""
            detail = ("全场景旧入口仅登记归档" if "allscene" in buckets_for
                      else "早于最近三批日期桶，登记归档，不启用自动读写")
        status_counts[status] += 1
        row = {
            "key": key, "desc": entry["desc"], "entryFile": entry["entryFile"],
            "buckets": buckets_for, "latestBucket": next((b for b in buckets_for if b != "allscene"), "allscene"),
            "recent": is_recent, "allscene": in_allscene, "status": status, "wrapper": wrapper, "detail": detail,
        }
        rows.append(row)
        if is_recent and status == "archived_unwrapped":
            latest_uncovered.append(key)
    return {
        "schema": SCHEMA,
        "collectedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "totalEntries": len(entries),
        "totalBuckets": len(config),
        "latestBuckets": latest_buckets,
        "latestEntryCount": sum(1 for r in rows if r["recent"]),
        "latestUncovered": latest_uncovered,
        "statusCounts": dict(sorted(status_counts.items())),
        "entries": rows,
    }


def ensure_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise CoverageError(f"输出文件必须写到仓库外：{path}") from exc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="官方活动入口全量归属审计")
    p.add_argument("--config", required=True, help="官方 activityconfig.json 快照路径")
    p.add_argument("--manifest", default=DEFAULT_MANIFEST, help="扩展活动清单 JSON")
    p.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON（必须在仓库外）")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out = ensure_outside_repo(args.out)
        config = load_json(args.config, "官方活动配置")
        if not isinstance(config, dict):
            raise CoverageError("官方活动配置必须是对象")
        manifest = load_manifest(args.manifest)
        report = build_report(config, manifest)
        report["configPath"] = os.path.abspath(args.config)
        WRITE_UTILS.atomic_write_json(out, report, indent=2)
    except CoverageError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps({"ok": not report["latestUncovered"], "out": out,
                      "totalEntries": report["totalEntries"], "latestBuckets": report["latestBuckets"],
                      "latestEntryCount": report["latestEntryCount"],
                      "latestUncovered": report["latestUncovered"],
                      "statusCounts": report["statusCounts"]}, ensure_ascii=False))
    return 0 if not report["latestUncovered"] else 1


if __name__ == "__main__":
    sys.exit(main())
