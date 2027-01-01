#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 H5 精灵字典中新增的可获取精灵合并进统一图鉴主索引与分桶。

只处理满足以下条件的 H5 字典条目：
- birth（获取方式）有效，排除 NPC / 召唤物 / 皮肤占位等 `??` 条目；
- 名称（按公共名称归一化）未出现在主索引主名/别名中；
- raceId 不小于上次已合并的 H5 补充条目最大 id（默认自动推算，可用 --min-race-id 覆盖）。

默认只读本地 `.spirits-cache/pet-dict.json`；传 --refresh-h5 会先运行 fetch_h5_pet.py 在线刷新。
本脚本只写公开图鉴数据（docs/data），不读写任何账号信息，也不连接游戏。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import spirits_index as SPIRITS_INDEX  # noqa: E402

CST = dt.timezone(dt.timedelta(hours=8))
ERA_RE = re.compile(r"^\[([^\]]+)\]")


def _load_module(filename: str, name: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402


def read_json(path: str, label: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label}读取失败：{path}：{exc}") from exc


def valid_birth(value: Any) -> bool:
    text = str(value or "").strip()
    return bool(text) and not text.startswith("??") and not text.startswith("？？") and text not in ("?", "？")


def infer_era(name: str) -> str:
    match = ERA_RE.match(str(name or "").strip())
    return match.group(1) if match else "历代"


def collect_index_names(rows: list) -> tuple[set[str], set[str]]:
    names: set[str] = set()
    bases: set[str] = set()
    for row in rows:
        if not isinstance(row, list) or len(row) < 2:
            continue
        all_names = [SPIRITS_INDEX.normalize_name(row[1])]
        if len(row) > 8 and row[8]:
            all_names.extend(SPIRITS_INDEX.normalize_name(x) for x in str(row[8]).split("|") if x.strip())
        for name in all_names:
            if not name:
                continue
            names.add(name)
            bases.add(SPIRITS_INDEX.strip_attr_suffix(name))
    return names, bases


def derive_min_race_id(spirits_dir: str) -> int:
    max_id = 0
    if os.path.isdir(spirits_dir):
        for fn in sorted(os.listdir(spirits_dir)):
            if not fn.endswith(".json") or fn == "api-extra.json":
                continue
            try:
                doc = read_json(os.path.join(spirits_dir, fn), "图鉴分桶")
            except ValueError:
                continue
            for item in doc.get("items") or []:
                if isinstance(item, dict) and item.get("source") == "h5-extra":
                    sid = str(item.get("id", ""))
                    if sid.isdigit():
                        max_id = max(max_id, int(sid))
    return max_id + 1 if max_id else 0


def load_pet_dict(path: str) -> list[dict]:
    data = read_json(path, "H5 精灵字典")
    if isinstance(data, dict):
        data = list(data.values())
    if not isinstance(data, list):
        raise ValueError(f"H5 精灵字典格式非法：{path}")
    return [p for p in data if isinstance(p, dict)]


def sync(repo: str, dict_path: str, date: str, min_race_id: int | None = None,
         max_race_id: int | None = None, dry_run: bool = False) -> dict[str, Any]:
    index_path = os.path.join(repo, "docs", "data", "spirits-index.json")
    spirits_dir = os.path.join(repo, "docs", "data", "spirits")
    index = SPIRITS_INDEX.load_index_document(index_path)
    rows = index["rows"]
    bucket_size = int(index.get("bucketSize") or 2500)
    existing_names, existing_bases = collect_index_names(rows)
    existing_ids = {str(r[0]) for r in rows if isinstance(r, list) and r}
    threshold = derive_min_race_id(spirits_dir) if min_race_id is None else min_race_id
    upper_bound = (threshold + 1000) if max_race_id is None else max_race_id

    candidates: list[dict[str, Any]] = []
    skipped = {"invalid_birth": 0, "below_threshold": 0, "above_range": 0, "already_indexed": 0}
    for pet in load_pet_dict(dict_path):
        if not valid_birth(pet.get("birth")):
            skipped["invalid_birth"] += 1
            continue
        raw_id = str(pet.get("raceId", "")).strip()
        if not raw_id.isdigit():
            continue
        rid = int(raw_id)
        if rid < threshold:
            skipped["below_threshold"] += 1
            continue
        if rid > upper_bound:
            skipped["above_range"] += 1
            continue
        name = str(pet.get("name") or "").strip()
        norm = SPIRITS_INDEX.normalize_name(name)
        if not name or rid <= 0:
            continue
        if norm in existing_names or raw_id in existing_ids or SPIRITS_INDEX.strip_attr_suffix(name) in existing_bases:
            skipped["already_indexed"] += 1
            continue
        candidates.append({
            "id": raw_id,
            "name": name,
            "era": infer_era(name),
            "birth": str(pet.get("birth") or "").strip(),
        })

    added_rows = []
    buckets_cache: dict[str, dict[str, Any]] = {}
    for cand in sorted(candidates, key=lambda c: int(c["id"])):
        rid = int(cand["id"])
        era = cand["era"]
        item = {
            "id": cand["id"],
            "name": cand["name"],
            "era": era,
            "attr": "",
            "godAttr": "",
            "role": "",
            "power": 0,
            "release": date,
            "template": "supplement",
            "source": "h5-extra",
            "url": "",
        }
        row = [rid, cand["name"], era, "", "", "", 0, date, ""]
        bid = str(rid // bucket_size)
        if bid not in buckets_cache:
            bpath = os.path.join(spirits_dir, f"{bid}.json")
            if os.path.exists(bpath):
                doc = read_json(bpath, "图鉴分桶")
                if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
                    raise ValueError(f"图鉴分桶格式非法：{bpath}")
            else:
                doc = {"bucket": int(bid), "items": []}
            buckets_cache[bid] = doc
        buckets_cache[bid]["items"].append(item)
        rows.append(row)
        existing_names.add(SPIRITS_INDEX.normalize_name(cand["name"]))
        existing_bases.add(SPIRITS_INDEX.strip_attr_suffix(cand["name"]))
        existing_ids.add(cand["id"])
        added_rows.append(cand)

    if added_rows:
        for doc in buckets_cache.values():
            doc["items"].sort(key=lambda x: int(x.get("id", 0)), reverse=True)
        rows.sort(key=lambda x: int(x[0]), reverse=True)
        index["count"] = len(rows)
        index["updatedAt"] = date
        index["withStats"] = sum(1 for r in rows if len(r) > 5 and r[5])
        if not dry_run:
            os.makedirs(spirits_dir, exist_ok=True)
            for bid, doc in buckets_cache.items():
                WRITE_UTILS.atomic_write_json(
                    os.path.join(spirits_dir, f"{bid}.json"), doc, separators=(",", ":"))
            WRITE_UTILS.atomic_write_json(index_path, index, separators=(",", ":"))

    return {
        "date": date,
        "minRaceId": threshold,
        "maxRaceId": upper_bound,
        "added": len(added_rows),
        "addedIds": [c["id"] for c in added_rows],
        "addedNames": [c["name"] for c in added_rows],
        "skipped": skipped,
        "dryRun": dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把 H5 新增精灵同步进统一图鉴主索引")
    parser.add_argument("--repo", default=REPO, help="仓库根目录")
    parser.add_argument("--dict", dest="dict_path", default=None, help="H5 精灵字典路径")
    parser.add_argument("--date", default=None, help="写入 release/updatedAt 的日期（默认北京时间今天）")
    parser.add_argument("--min-race-id", type=int, default=None, help="只纳入 raceId 不小于该值的条目")
    parser.add_argument("--max-race-id", type=int, default=None, help="只纳入 raceId 不大于该值的条目（默认 min+1000）")
    parser.add_argument("--dry-run", action="store_true", help="只报告不写文件")
    parser.add_argument("--refresh-h5", action="store_true", help="先运行 fetch_h5_pet.py 在线刷新字典")
    args = parser.parse_args(argv)

    repo = os.path.abspath(args.repo)
    date = args.date or dt.datetime.now(CST).date().isoformat()
    dict_path = os.path.abspath(args.dict_path or os.path.join(repo, ".spirits-cache", "pet-dict.json"))
    if args.refresh_h5:
        fetch_script = os.path.join(repo, "scripts", "fetch_h5_pet.py")
        proc = subprocess.run([sys.executable, fetch_script, "--date", date], cwd=repo)
        if proc.returncode != 0:
            print("H5 字典刷新失败，未同步", file=sys.stderr)
            return proc.returncode
    try:
        report = sync(repo, dict_path, date, args.min_race_id, args.max_race_id, args.dry_run)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
