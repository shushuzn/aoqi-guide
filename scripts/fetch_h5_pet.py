#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 H5 游戏精灵字典提取获取方式与现代精灵进化链，生成 docs/data/spirits-h5.json。

数据来源（H5 客户端内已登录后的公开游戏配置）：
- PetDictionaryDataService._birthPlace：游戏内图鉴记载的精灵获取方式
- PetDataService.getPetOrderEvoLink(raceId)：游戏内配置的精灵进化链顺序（内部 raceId）

默认用缓存的 `.spirits-cache/pet-dict.json` 与 `.spirits-cache/pet-evolinks.json` 重建；
传 `--offline` 只读缓存，不访问网络、不需要登录。
"""
from __future__ import annotations

import argparse
import collections
import datetime
import importlib.util
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_fetch_h5_pet", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
CST = datetime.timezone(datetime.timedelta(hours=8))


def norm_name(s: str) -> str:
    s = re.sub(r"\s+", "", str(s or ""))
    return s.replace("（", "(").replace("）", ")").replace("・", "·").replace("•", "·")


def valid_birth(s: str) -> bool:
    s = (s or "").strip()
    return bool(s) and not s.startswith("??") and not s.startswith("？？") and s not in ("?", "？")


def strip_offline_suffix(s: str) -> str:
    return re.sub(r"[（(](?:活动)?已下线[）)]\s*$", "", s.strip()).strip()


def collapse_methods(values: list[str]) -> list[str]:
    """同一获取途径的「已下线 / 仍可做」版本去重，优先保留未标注已下线的版本。"""
    groups: dict[str, str] = {}
    for v in values:
        v = v.strip()
        if not valid_birth(v):
            continue
        key = strip_offline_suffix(v)
        if key not in groups:
            groups[key] = v
        elif "已下线" in groups[key] and "已下线" not in v:
            groups[key] = v
    return sorted(groups.values(), key=lambda x: ("已下线" in x, len(x)))


def build_items(dict_rows: list[dict], links: dict[int, list[int]], index_rows: list[list]) -> dict:
    by_name: dict[str, list[dict]] = collections.defaultdict(list)
    for x in dict_rows:
        by_name[norm_name(x.get("name", ""))].append(x)
    by_id = {int(x["raceId"]): x for x in dict_rows if x.get("raceId") is not None}

    items: dict[str, dict] = {}
    for row in index_rows:
        sid, name = str(row[0]), str(row[1]).strip()
        key = norm_name(name)
        exact = by_name.get(key, [])
        base_key = re.sub(r"\([^()]*\)$", "", key)
        base = by_name.get(base_key, []) if base_key != key else []

        # 获取方式：优先精确同名；形态页带「（神光）」等后缀时回退到本体名
        methods = collapse_methods([str(x.get("birth", "")) for x in exact])
        if not methods and base:
            methods = collapse_methods([str(x.get("birth", "")) for x in base])

        # 进化链：只在精确同名且链里确实包含该形态时采用，避免把本体链套给皮肤页
        evo_path: list[str] = []
        exact_ids = {int(x["raceId"]) for x in exact if x.get("raceId") is not None}
        for rid in exact_ids:
            chain = links.get(rid) or []
            if rid not in chain:
                continue
            names: list[str] = []
            for cid in chain:
                nm = str((by_id.get(int(cid)) or {}).get("name", "")).strip()
                if not nm or re.fullmatch(r"\d+", nm):
                    continue
                if nm not in names:
                    names.append(nm)
            if len(names) >= 2 and any(norm_name(n) == key for n in names):
                if len(names) > len(evo_path):
                    evo_path = names

        item: dict = {}
        if methods:
            item["obtain"] = methods
        if evo_path:
            item["evoPath"] = evo_path
        if item:
            items[sid] = item
    return items


def write_output(out_path: str, items: dict, updated_at: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    data = {
        "schema": "aoqi-h5/1",
        "source": "H5 PetDictionaryDataService._birthPlace + PetDataService.getPetOrderEvoLink",
        "updatedAt": updated_at,
        "items": items,
    }
    WRITE_UTILS.atomic_write_json(out_path, data, indent=None, separators=(",", ":"))


def fetch_via_browser(repo: str, cache: str, login_dir: str) -> tuple[list[dict], dict[int, list[int]]]:
    scan_path = os.path.join(repo, "scripts", "aoqi-scan.py")
    spec = importlib.util.spec_from_file_location("aoqi_scan", scan_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.LOGIN_DIR = os.path.abspath(login_dir)
    mod.ACCOUNT_FILE = os.path.join(mod.LOGIN_DIR, "account.json")
    acc = mod.load_account()
    sid = mod.fetch_session_cookie(acc)

    from playwright.sync_api import sync_playwright

    exe = next((c for c in ("/usr/local/bin/chromium", shutil.which("chromium"),
                            shutil.which("chromium-browser"), shutil.which("google-chrome"))
                if c and os.path.exists(c)), None)
    with sync_playwright() as p:
        kw = {"headless": True}
        if exe:
            kw["executable_path"] = exe
        browser = p.chromium.launch(**kw)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN", user_agent=mod.UA)
        ctx.add_cookies([{"name": "h5_auth_sid", "value": sid, "domain": ".100bt.com",
                          "path": "/", "httpOnly": False, "secure": True}])
        pg = ctx.new_page()
        pg.goto(mod.H5_URL, wait_until="domcontentloaded", timeout=60000)
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                if pg.evaluate("() => !!(window.AQLib && window.AQLib.ServiceContainer)"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        time.sleep(11)
        dict_rows = pg.evaluate("""() => {
          const SC = window.AQLib.ServiceContainer;
          const d = SC.getService('PetDictionaryDataService');
          const all = d.getAllDatas() || {};
          const out = [];
          for (const k of Object.keys(all)) {
            const it = all[k] || {};
            out.push({raceId: Number(it._raceId || k), name: String(it._orgName || ''),
                      birth: String(it._birthPlace || ''), send: String(it._sendPlace || ''),
                      evoInfo: String(it._evolutionInfo || ''), tool: String(it._evolutionTool || '')});
          }
          return out;
        }""")
        links_raw = pg.evaluate("""() => {
          const SC = window.AQLib.ServiceContainer;
          const s = SC.getService('PetDataService');
          const d = SC.getService('PetDictionaryDataService');
          const all = d.getAllDatas() || {};
          const out = {};
          for (const k of Object.keys(all)) {
            let order = [];
            try { order = s.getPetOrderEvoLink(Number(k)) || []; } catch (e) {}
            if (Array.isArray(order) && order.length > 1) out[k] = order;
          }
          return out;
        }""")
        browser.close()

    links = {int(k): [int(x) for x in v] for k, v in links_raw.items()}
    os.makedirs(cache, exist_ok=True)
    WRITE_UTILS.atomic_write_json(os.path.join(cache, "pet-dict.json"), dict_rows, indent=None)
    WRITE_UTILS.atomic_write_json(os.path.join(cache, "pet-evolinks.json"),
                                  {str(k): v for k, v in links.items()}, indent=None)
    return dict_rows, links


def main() -> int:
    ap = argparse.ArgumentParser(description="从 H5 精灵字典生成获取方式与现代进化链数据")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--cache", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--login-dir", default=None)
    ap.add_argument("--offline", action="store_true", help="只读缓存，不访问 H5、不需要登录")
    ap.add_argument("--date", default=None, help="输出 updatedAt 日期（默认北京时间今天）")
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    cache = os.path.abspath(args.cache or os.path.join(repo, ".spirits-cache"))
    out_path = os.path.abspath(args.out or os.path.join(repo, "docs", "data", "spirits-h5.json"))
    dict_path = os.path.join(cache, "pet-dict.json")
    links_path = os.path.join(cache, "pet-evolinks.json")
    index_path = os.path.join(repo, "docs", "data", "spirits-index.json")
    if not os.path.exists(index_path):
        print(f"缺少图鉴索引：{index_path}", file=sys.stderr)
        return 1

    if args.offline:
        if not (os.path.exists(dict_path) and os.path.exists(links_path)):
            print("离线模式缺少 H5 精灵字典缓存（.spirits-cache/pet-dict.json / pet-evolinks.json）", file=sys.stderr)
            return 1
        with open(dict_path, encoding="utf-8") as fh:
            dict_rows = json.load(fh)
        with open(links_path, encoding="utf-8") as fh:
            links = {int(k): [int(x) for x in v] for k, v in json.load(fh).items() if str(k).isdigit()}
    else:
        login_dir = args.login_dir or os.environ.get("AOQI_LOGIN_DIR")
        if not login_dir:
            sibling = os.path.join(os.path.dirname(repo), ".aoqi-login")
            legacy = os.path.join(repo, ".aoqi-login")
            if os.path.exists(os.path.join(sibling, "account.json")):
                login_dir = sibling
            elif os.path.exists(os.path.join(legacy, "account.json")):
                login_dir = legacy
            else:
                login_dir = sibling
        dict_rows, links = fetch_via_browser(repo, cache, login_dir)

    with open(index_path, encoding="utf-8") as fh:
        index_rows = json.load(fh).get("rows", [])
    items = build_items(dict_rows, links, index_rows)
    updated_at = args.date or datetime.datetime.now(CST).strftime("%Y-%m-%d")
    write_output(out_path, items, updated_at)
    n_obtain = sum(1 for v in items.values() if v.get("obtain"))
    n_evo = sum(1 for v in items.values() if v.get("evoPath"))
    print(f"写出 {out_path}：{len(items)} 条（获取方式 {n_obtain}，H5 进化链 {n_evo}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())