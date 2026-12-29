#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奥奇传说 H5 账号材料库存只读查询（经验果等，按官方材料目录一次查全）。

只读调用 `AQLib.ActUtil.getMyMaterilaById(type, id)`，不发送任何写请求。
默认读取 `scripts/data/experience-fruits.json` 中全部经验果条目，逐项输出数量；
单项读取失败（返回 null/异常）时 `ok=false` 且保留 errors，禁止把读取失败当成 0。

示例：
  python3 scripts/aoqi-inventory.py --headless --chromium /usr/local/bin/chromium \
      --out ../aoqi-inventory.json
  python3 scripts/aoqi-inventory.py --item 4:177 --item 4:731 --out ../aoqi-inventory.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_inventory", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_CATALOG = os.path.join(HERE, "data", "experience-fruits.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-inventory.json")


def load_catalog(path: str = DEFAULT_CATALOG) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = []
    seen: set[tuple[int, int]] = set()
    for raw in data.get("items") or []:
        typ, iid, name = int(raw.get("type") or 4), int(raw.get("id") or 0), str(raw.get("name") or "").strip()
        if iid <= 0 or not name:
            raise ValueError(f"经验果目录条目缺少 id/name：{raw}")
        key = (typ, iid)
        if key in seen:
            raise ValueError(f"经验果目录条目重复：{typ}:{iid}")
        seen.add(key)
        items.append({"type": typ, "id": iid, "name": name})
    if not items:
        raise ValueError("经验果目录为空")
    return {"schema": data.get("schema") or "aoqi-experience-fruits/1",
            "source": data.get("source") or "", "category": data.get("category") or "经验果",
            "items": items}


def select_items(catalog: dict[str, Any], category: str | None = None,
                 item_specs: list[str] | None = None) -> tuple[list[dict[str, Any]], str]:
    """按 `--item type:id` 或分类名选择要查询的条目，返回 (items, 展示名称)。"""
    if item_specs:
        by_key = {(int(x["type"]), int(x["id"])): x for x in catalog["items"]}
        out: list[dict[str, Any]] = []
        seen: set[tuple[int, int]] = set()
        for raw in item_specs:
            spec = str(raw or "").strip()
            if not spec:
                continue
            try:
                if ":" in spec:
                    t_raw, i_raw = spec.split(":", 1)
                    typ, iid = int(t_raw), int(i_raw)
                else:
                    typ, iid = 4, int(spec)
            except ValueError as exc:
                raise ValueError(f"非法 --item：{spec}（应为 type:id 或 id）") from exc
            if typ <= 0 or iid <= 0:
                raise ValueError(f"非法 --item：{spec}（type/id 必须为正整数）")
            key = (typ, iid)
            if key in seen:
                continue
            seen.add(key)
            known = by_key.get(key)
            out.append({"type": typ, "id": iid, "name": known["name"] if known else f"类型{typ}#{iid}"})
        if not out:
            raise ValueError("--item 不能为空")
        return out, "指定条目"
    cat = str(category or catalog.get("category") or "经验果").strip()
    if not cat:
        raise ValueError("--category 不能为空")
    items = [x for x in catalog["items"] if cat in x["name"]]
    if not items:
        raise ValueError(f"目录中没有名称包含「{cat}」的条目")
    return items, cat


def build_read_js(items: list[dict[str, Any]]) -> str:
    cfg = {"items": [{"type": int(x["type"]), "id": int(x["id"]), "name": x["name"]} for x in items]}
    return r"""
(() => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, errors: [], readAt: new Date().toISOString(), items: []};
  const n = (v) => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
  if (!A || !A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function') {
    out.errors.push('AQLib.ActUtil.getMyMaterilaById 不可用');
    return out;
  }
  for (const it of cfg.items) {
    try {
      const v = A.ActUtil.getMyMaterilaById(Number(it.type), Number(it.id));
      if (v === null || v === undefined) {
        out.items.push({type: it.type, id: it.id, name: it.name, count: null});
        out.errors.push('读取失败：' + it.type + ':' + it.id + ' ' + it.name);
      } else {
        out.items.push({type: it.type, id: it.id, name: it.name, count: n(v)});
      }
    } catch (e) {
      out.items.push({type: it.type, id: it.id, name: it.name, count: null});
      out.errors.push('读取异常：' + it.type + ':' + it.id + ' ' + ((e && e.message) || String(e)));
    }
  }
  out.totalCount = out.items.reduce((s, x) => s + (x.count === null ? 0 : Number(x.count)), 0);
  out.nonzero = out.items.filter((x) => x.count !== null && Number(x.count) > 0);
  out.nonzeroCount = out.nonzero.length;
  out.ok = out.errors.length === 0;
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))).strip()


def summarize(snapshot: dict[str, Any], items: list[dict[str, Any]], label: str) -> dict[str, Any]:
    raw_items = snapshot.get("items")
    if not isinstance(raw_items, list):
        raw_items = []
    by_key = {(int(x.get("type") or 0), int(x.get("id") or 0)): x for x in raw_items if isinstance(x, dict)}
    merged: list[dict[str, Any]] = []
    errors = [str(x) for x in (snapshot.get("errors") or [])]
    for it in items:
        key = (int(it["type"]), int(it["id"]))
        got = by_key.get(key)
        if got is None:
            merged.append({**it, "count": None})
            errors.append(f"回包缺少条目：{key[0]}:{key[1]} {it['name']}")
            continue
        count = got.get("count")
        try:
            count = int(count) if count is not None else None
        except (TypeError, ValueError):
            count = None
        merged.append({**it, "count": count})
    nonzero = [x for x in merged if x["count"] is not None and x["count"] > 0]
    return {
        "ok": bool(snapshot.get("ok")) and not errors,
        "errors": errors,
        "collectedAt": snapshot.get("readAt") or dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "label": label,
        "items": merged,
        "nonzero": nonzero,
        "nonzeroCount": len(nonzero),
        "totalCount": sum(x["count"] for x in merged if x["count"] is not None),
    }


def ensure_outside_repo(path: str) -> str:
    resolved = os.path.realpath(path)
    repo = os.path.realpath(REPO)
    if resolved == repo or resolved.startswith(repo + os.sep):
        raise ValueError(f"输出路径不能在仓库内：{path}")
    return resolved


def make_client(args):
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_inventory", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="奥奇传说账号材料库存只读查询（经验果按官方目录一次查全）")
    parser.add_argument("--cdp", default=None, help="已登录 H5 浏览器 CDP 地址（默认复用 127.0.0.1:9333）")
    parser.add_argument("--headless", action="store_true", help="改用保存的凭据另起无头浏览器；仅用户允许时使用")
    parser.add_argument("--chromium", default=None, help="配合 --headless 指定 Chromium 可执行文件")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG, help="经验果目录 JSON 路径")
    parser.add_argument("--category", default=None, help="按目录条目名称包含的关键词筛选（默认「经验果」）")
    parser.add_argument("--item", action="append", default=[], help="只查询指定条目，可重复：type:id 或 id（默认 type=4）")
    parser.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON 路径（必须在仓库外）")
    args = parser.parse_args(argv)
    try:
        out_path = ensure_outside_repo(os.path.abspath(args.out))
        catalog = load_catalog(args.catalog)
        items, label = select_items(catalog, args.category, args.item)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc))

    client = make_client(args)
    with client:
        snapshot = client.eval(build_read_js(items))
    result = {
        "schema": "aoqi-inventory/1",
        "catalogSchema": catalog.get("schema"),
        "catalogSource": catalog.get("source"),
        **summarize(snapshot, items, label),
    }
    result["out"] = out_path
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    print(json.dumps({"ok": result["ok"], "out": out_path, "label": label,
                      "totalCount": result["totalCount"], "nonzeroCount": result["nonzeroCount"],
                      "items": result["items"], "errors": result["errors"]}, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
