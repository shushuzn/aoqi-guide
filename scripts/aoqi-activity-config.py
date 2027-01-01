#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取并核对官方活动静态配置（当前用于回归兑换商店 r2026tab4dailytask）。

优先从已登录/无头 H5 页面资源列表定位活动 JS（避免手工翻回包、旧缓存或反复试 URL），
通过页面 fetch 读取整段脚本，解析 `{index, showId, tabId, basicDescription, simpleParams,
daibi, limit, lvFlag}` 商品对象，归一化为商品 index/kind/价格/限购/候选列表/奖励参数。
默认与 `scripts/aoqi-activity.py` 中的回归兑换 lv=4 静态表逐项比对；不一致时 `--check`
返回非零。结果和原始配置只允许写到仓库外；离线复算用 `--js-file`。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import urllib.request
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_activity_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity-config.json")
DEFAULT_MATCH = "r2026tab4dailytask"

FETCH_JS_TEMPLATE = r"""(async () => {
  const pattern = __PATTERN__;
  const urls = Array.from(performance.getEntriesByType('resource'))
    .map((e) => e.name)
    .filter((u) => u.includes(pattern));
  const files = {};
  for (const u of urls) {
    try {
      const r = await fetch(u);
      files[u] = await r.text();
    } catch (e) {
      files[u] = '';
    }
  }
  return {urls: urls, files: files};
})()"""


def load_activity_module():
    path = os.path.join(HERE, "aoqi-activity.py")
    spec = importlib.util.spec_from_file_location("aoqi_activity_for_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _extract_brace_object(text: str, start: int) -> str:
    depth = 0
    in_str = False
    esc = False
    for pos in range(start, len(text)):
        ch = text[pos]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:pos + 1]
    return text[start:]


def _field_str(raw: str, key: str) -> str:
    m = re.search(r'(?:^|[{,])' + re.escape(key) + r':"((?:[^"\\]|\\.)*)"', raw)
    if not m:
        return ""
    try:
        return json.loads('"' + m.group(1) + '"')
    except Exception:
        return m.group(1)


def _field_int(raw: str, key: str, default: int = 0) -> int:
    m = re.search(r'(?:^|[{,])' + re.escape(key) + r':(\d+)', raw)
    return int(m.group(1)) if m else default


def parse_simple_params(raw: str) -> dict[str, Any]:
    text = str(raw or "")
    parts = text.split(",")
    kind = parts[0].strip() if parts else ""
    out: dict[str, Any] = {"kind": kind}
    if kind in ("PetOpen", "PetGain") and len(parts) > 1 and parts[1].strip().isdigit():
        out["raceId"] = int(parts[1].strip())
    elif kind == "CommonEnhancePrize":
        if len(parts) > 3:
            out["comboType"] = parts[3].strip()
        if len(parts) > 4:
            out["candidates"] = [int(x) for x in parts[4].split("#") if x.strip().isdigit()]
    elif kind == "BatchMaterial" and len(parts) > 1:
        mat = parts[1].split(":")
        if len(mat) >= 3 and all(x.strip().isdigit() for x in mat[:3]):
            out["grant"] = {"type": int(mat[0]), "id": int(mat[1]), "num": int(mat[2])}
    elif kind == "Choice":
        rest = text.split(",", 1)[1] if "," in text else ""
        opts = [seg.strip() for seg in rest.split("|") if seg.strip()]
        out["optionCount"] = len(opts)
        out["options"] = opts
    return out


def _parse_pair(raw: str) -> tuple[int, int]:
    parts = str(raw or "").split(":")
    if len(parts) < 2:
        return 0, 0
    try:
        return int(parts[0] or 0), int(parts[1] or 0)
    except ValueError:
        return 0, 0


def extract_exchange_items(text: str, tier: int = 4) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for m in re.finditer(r"\{index:\d+,showId:", text):
        raw = _extract_brace_object(text, m.start())
        lv_flag = _field_str(raw, "lvFlag")
        if tier and lv_flag and not lv_flag.endswith("$" + str(tier)):
            continue
        idx = _field_int(raw, "index")
        tab_id = _field_int(raw, "tabId")
        simple = _field_str(raw, "simpleParams")
        daibi_id, cost = _parse_pair(_field_str(raw, "daibi"))
        _, limit = _parse_pair(_field_str(raw, "limit"))
        parsed = parse_simple_params(simple)
        item: dict[str, Any] = {
            "index": idx, "showId": _field_int(raw, "showId"), "tabId": tab_id,
            "name": _field_str(raw, "basicDescription"), "simpleParams": simple,
            "kind": parsed.pop("kind", ""), "daibiId": daibi_id, "cost": cost, "limit": limit,
            "lvFlag": lv_flag, "flag1": _field_str(raw, "flag1"), "flag2": _field_str(raw, "flag2"),
        }
        item.update(parsed)
        items.append(item)
    items.sort(key=lambda x: int(x.get("index") or 0))
    return items


def compare_items(items: list[dict[str, Any]], pets_meta: dict[int, dict[str, Any]],
                  goods_meta: dict[int, dict[str, Any]],
                  only_indices: list[int] | set[int] | None = None) -> dict[str, Any]:
    if only_indices is not None:
        wanted = {int(x) for x in only_indices}
        items = [x for x in items if int(x.get("index") or 0) in wanted]
        pets_meta = {k: v for k, v in pets_meta.items() if int(k) in wanted}
        goods_meta = {k: v for k, v in goods_meta.items() if int(k) in wanted}
    mismatches: list[str] = []
    seen: set[int] = set()
    for item in items:
        idx = int(item.get("index") or 0)
        seen.add(idx)
        if idx in goods_meta:
            meta = goods_meta[idx]
            kind = str(meta.get("kind") or "")
            checks = {
                "tabId": meta.get("tabId"), "name": meta.get("name"), "kind": kind,
                "daibiId": meta.get("daibiId"), "cost": meta.get("cost"), "limit": meta.get("limit"),
            }
            if kind == "CommonEnhancePrize":
                checks["comboType"] = meta.get("comboType")
            elif kind == "BatchMaterial":
                checks["grant"] = meta.get("grant")
            for field, expected in checks.items():
                if item.get(field) != expected:
                    mismatches.append(f"{idx} {field}: 官方={item.get(field)!r} 仓库={expected!r}")
            if kind == "CommonEnhancePrize":
                expected_cands = [int(x) for x in (meta.get("candidates") or [])]
                if [int(x) for x in (item.get("candidates") or [])] != expected_cands:
                    mismatches.append(f"{idx} candidates: 官方与仓库候选 raceId 列表不一致")
        elif idx in pets_meta:
            meta = pets_meta[idx]
            etype = str(meta.get("exchangeType") or "unknown")
            checks = {
                "tabId": meta.get("tabId"), "name": meta.get("name"), "kind": etype,
                "daibiId": meta.get("daibiId"), "cost": meta.get("cost"), "limit": meta.get("limit"),
            }
            for field, expected in checks.items():
                if item.get(field) != expected:
                    mismatches.append(f"{idx} {field}: 官方={item.get(field)!r} 仓库={expected!r}")
            if etype in ("PetOpen", "PetGain"):
                expected_race = int(meta.get("raceId") or 0)
                if int(item.get("raceId") or 0) != expected_race:
                    mismatches.append(f"{idx} raceId: 官方={item.get('raceId')!r} 仓库={expected_race!r}")
            elif etype == "Choice":
                expected_count = len(meta.get("options") or [])
                if int(item.get("optionCount") or 0) != expected_count:
                    mismatches.append(f"{idx} optionCount: 官方={item.get('optionCount')!r} 仓库={expected_count!r}")
        else:
            mismatches.append(f"{idx}: 官方商品未在仓库静态配置中")
    expected_indices = set(goods_meta) | set(pets_meta)
    for idx in sorted(expected_indices - seen):
        mismatches.append(f"{idx}: 仓库静态配置商品不在官方 tier 数据中")
    return {"ok": not mismatches, "checked": len(items), "expectedCount": len(expected_indices),
            "mismatches": mismatches}


def build_fetch_js(pattern: str) -> str:
    return FETCH_JS_TEMPLATE.replace("__PATTERN__", json.dumps(str(pattern), ensure_ascii=False))


def fetch_live_js(pattern: str, cdp: str | None = None, headless: bool = False,
                  chromium: str | None = None) -> tuple[str, list[str]]:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_activity_config", path)
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    client = api.AQLibClient(cdp=cdp, headless=bool(headless),
                             chromium=chromium or os.environ.get("AOQI_CHROMIUM"),
                             startup_timeout=60)
    with client:
        res = client.eval(build_fetch_js(pattern))
    if not isinstance(res, dict) or not res.get("files"):
        raise SystemExit(f"当前页面资源列表未找到匹配 {pattern!r} 的活动 JS；请确认活动已加载或改用 --js-file/--url")
    urls: list[str] = []
    texts: list[str] = []
    for url, text in (res.get("files") or {}).items():
        if text and "ArrayData" in text:
            urls.append(str(url))
            texts.append(str(text))
    if not texts:
        raise SystemExit(f"匹配 {pattern!r} 的资源中未找到 ArrayData 配置：{res.get('urls')}")
    return "\n".join(texts), urls


def fetch_url_js(url: str) -> tuple[str, list[str]]:
    req = urllib.request.Request(url, headers={"User-Agent": "aoqi-guide/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode("utf-8", "replace")
    return text, [url]


def write_json(path: str, data: dict[str, Any]) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="抓取并核对官方活动静态配置（默认回归兑换商店 r2026tab4dailytask）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--js-file", help="离线 JS 文件路径（跳过浏览器与网络）")
    ap.add_argument("--url", help="直接抓取活动 JS URL（跳过浏览器；受网络策略限制时用 --js-file）")
    ap.add_argument("--match", default=DEFAULT_MATCH, help=f"活动 JS 资源名匹配子串（默认 {DEFAULT_MATCH}）")
    ap.add_argument("--tier", type=int, default=4, help="按 lvFlag 末尾 $N 过滤档位（默认 4；0 表示全部）")
    ap.add_argument("--check", action="store_true", help="与仓库静态配置不一致时返回非零")
    ap.add_argument("--no-compare", action="store_true", help="只导出官方配置，不与仓库静态配置比对")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须在仓库外）")
    args = ap.parse_args(argv)

    try:
        WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        raise SystemExit("--out 必须写到仓库外，禁止把运行结果或官方配置快照写入版本库") from exc

    if args.js_file:
        with open(args.js_file, encoding="utf-8") as f:
            text = f.read()
        sources = [os.path.abspath(args.js_file)]
        mode = "js-file"
    elif args.url:
        text, sources = fetch_url_js(args.url)
        mode = "url"
    else:
        text, sources = fetch_live_js(args.match, cdp=args.cdp, headless=bool(args.headless),
                                      chromium=args.chromium)
        mode = "live-h5"
    items = extract_exchange_items(text, tier=args.tier)
    if not items:
        raise SystemExit("未解析到商品对象（ArrayData 的 {index,showId,...} 结构）")
    cmp_result = None
    if not args.no_compare:
        activity = load_activity_module()
        pets_meta = {int(p["index"]): p for p in activity.REBACK_EXCHANGE_PETS_LV4}
        goods_meta = {int(g["index"]): g for g in activity.REBACK_EXCHANGE_GOODS_LV4}
        cmp_result = compare_items(items, pets_meta, goods_meta)
    result = {
        "schema": "aoqi-activity-config/1",
        "collectedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "mode": mode, "match": args.match, "tier": args.tier, "sources": sources,
        "itemCount": len(items), "items": items,
    }
    if cmp_result is not None:
        result["compare"] = cmp_result
    write_json(args.out, result)
    summary = {"ok": cmp_result is None or bool(cmp_result["ok"]), "mode": mode, "out": args.out,
               "tier": args.tier, "itemCount": len(items), "sources": sources,
               "compare": cmp_result}
    print(json.dumps(summary, ensure_ascii=False))
    if args.check and cmp_result is not None and not cmp_result["ok"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
