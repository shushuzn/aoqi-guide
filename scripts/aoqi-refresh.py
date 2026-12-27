#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奥奇账号缓存按需刷新规划器：只刷新当前操作需要的缓存域。

支持范围：
- owned / pool / panels / cards：拥有精灵、已建模候选池、实际六维面板、昵称卡；
- cultivation / source / stargod：培养快照、源兽状态、星神状态。

示例：
  python3 scripts/aoqi-refresh.py --need owned,pool --check
  python3 scripts/aoqi-refresh.py --need owned,pool --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-refresh.py --need panels --panel-sids 321581 --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-refresh.py --need pool            # 离线重算候选池，不登录账号
  python3 scripts/aoqi-refresh.py --need cultivation --cdp http://127.0.0.1:9333
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_CACHE_DIR = os.path.dirname(REPO)

OWNED_SCOPES = ("owned", "pool", "panels", "cards")
OTHER_SCOPES = ("cultivation", "source", "stargod")
ALL_SCOPES = OWNED_SCOPES + OTHER_SCOPES
SCOPE_FILES = {
    "owned": "aoqi-owned.json",
    "pool": "aoqi-own-pool.json",
    "panels": "aoqi-own-panels.json",
    "cards": "aoqi-owned.json",
    "cultivation": "aoqi-cultivation-state.json",
    "source": "aoqi-source-state.json",
    "stargod": "aoqi-stargod-state.json",
}
OTHER_SCRIPTS = {
    "cultivation": "aoqi-cultivation-scan.py",
    "source": "aoqi-source-scan.py",
    "stargod": "aoqi-stargod-scan.py",
}


def parse_scopes(raw: str | None, default: str = "owned,pool") -> list[str]:
    text = str(raw if raw is not None else default)
    alias = {"all": list(ALL_SCOPES), "card": ["cards"], "nickname-cards": ["cards"]}
    wanted: set[str] = set()
    for item in [x.strip().lower() for x in text.split(",") if x.strip()]:
        if item in alias:
            wanted.update(alias[item])
        elif item in ALL_SCOPES:
            wanted.add(item)
        else:
            raise SystemExit(f"未知刷新范围：{item}（可选 {','.join(ALL_SCOPES)},all）")
    if not wanted:
        raise SystemExit("--need 不能为空")
    return [s for s in ALL_SCOPES if s in wanted]


def parse_panel_sids(raw: str | None) -> list[str]:
    return [x.strip() for x in str(raw or "").split(",") if x.strip()]


def _load_json(path: str):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _parse_ts(raw) -> dt.datetime | None:
    if not raw:
        return None
    try:
        s = str(raw).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        t = dt.datetime.fromisoformat(s)
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.UTC)
        return t.astimezone(dt.UTC)
    except Exception:
        return None


def _freshness(at_raw, now: dt.datetime, max_age_minutes: float | None, exists: bool,
               missing_reason: str = "缓存不存在") -> dict:
    if not exists:
        return {"fresh": False, "at": at_raw, "ageMinutes": None, "reason": missing_reason}
    at = _parse_ts(at_raw)
    if at is None:
        return {"fresh": False, "at": at_raw, "ageMinutes": None, "reason": "缺少刷新时间"}
    age = max(0.0, (now - at).total_seconds() / 60.0)
    if max_age_minutes is not None and age > float(max_age_minutes):
        return {"fresh": False, "at": at_raw, "ageMinutes": round(age, 2),
                "reason": f"已过 {age:.1f} 分钟，超过上限 {float(max_age_minutes):g} 分钟"}
    return {"fresh": True, "at": at_raw, "ageMinutes": round(age, 2), "reason": ""}


def check_freshness(cache_dir: str, scopes: list[str], *, max_age_minutes: float | None = 30,
                    now: dt.datetime | None = None, panel_sids: list[str] | None = None) -> dict:
    """检查各缓存域是否可用/新鲜。只读本地文件，不登录账号。"""
    now = now or dt.datetime.now(dt.UTC)
    cache_dir = os.path.abspath(cache_dir)
    owned_path = os.path.join(cache_dir, SCOPE_FILES["owned"])
    owned_raw = _load_json(owned_path)
    owned = owned_raw if isinstance(owned_raw, dict) else {}
    refresh = owned.get("refresh") if isinstance(owned.get("refresh"), dict) else {}
    owned_at = refresh.get("ownedAt") or owned.get("scannedAt")

    result: dict[str, dict] = {}
    for scope in scopes:
        path = os.path.join(cache_dir, SCOPE_FILES[scope])
        out: dict = {"path": path}
        if scope == "owned":
            exists = bool(owned.get("pets") or owned.get("owned"))
            out.update(_freshness(owned_at, now, max_age_minutes, exists))
        elif scope == "pool":
            pool = _load_json(path)
            pool_at = pool.get("updatedAt") if isinstance(pool, dict) else None
            exists = isinstance(pool, dict) and isinstance(pool.get("own_pool"), list)
            out.update(_freshness(pool_at, now, max_age_minutes, exists))
            if out["fresh"] and owned_at:
                ot, pt = _parse_ts(owned_at), _parse_ts(pool_at)
                if ot and pt and pt < ot:
                    out.update({"fresh": False, "reason": "拥有精灵缓存比候选池更新"})
        elif scope == "panels":
            panels = _load_json(path)
            exists = isinstance(panels, dict) and len(panels) > 0
            if panel_sids:
                missing = [sid for sid in panel_sids if not (isinstance(panels, dict) and sid in panels)]
                if missing:
                    out.update({"fresh": False, "at": refresh.get("panelsAt"), "ageMinutes": None,
                                "reason": "缺少目标面板 sid：" + ",".join(missing)})
                else:
                    sid_at = refresh.get("panelSidAt") if isinstance(refresh.get("panelSidAt"), dict) else {}
                    times = [sid_at.get(sid) for sid in panel_sids]
                    if any(not t for t in times):
                        out.update({"fresh": False, "at": refresh.get("panelsAt"), "ageMinutes": None,
                                    "reason": "目标面板缺少按 sid 刷新时间"})
                    else:
                        oldest = min(times, key=lambda x: _parse_ts(x) or dt.datetime.min.replace(tzinfo=dt.UTC))
                        out.update(_freshness(oldest, now, max_age_minutes, True))
            else:
                out.update(_freshness(refresh.get("panelsAt"), now, max_age_minutes, exists))
        elif scope == "cards":
            cards = owned.get("nicknameCards") if isinstance(owned.get("nicknameCards"), dict) else {}
            exists = bool(owned) and isinstance(cards.get("owned"), list)
            out.update(_freshness(refresh.get("cardsAt"), now, max_age_minutes, exists))
        else:
            data = _load_json(path)
            exists = isinstance(data, dict)
            out.update(_freshness(data.get("collectedAt") if isinstance(data, dict) else None,
                                  now, max_age_minutes, exists))
        result[scope] = out
    return result


def plan_refresh(checks: dict, needs: list[str], force: bool = False) -> list[str]:
    """按依赖顺序列出确实需要刷新的域；已新鲜且未 force 的跳过。"""
    order = list(OWNED_SCOPES) + list(OTHER_SCOPES)
    return [s for s in order if s in needs and (force or not (checks.get(s) or {}).get("fresh"))]


def build_scan_command(cache_dir: str, scopes: list[str], *, cdp: str | None = None,
                       chromium: str | None = None, panel_sids: list[str] | None = None,
                       refresh_panels: bool = False, python: str | None = None) -> list[str]:
    py = python or sys.executable
    cmd = [py, os.path.join(HERE, "aoqi-scan.py"), "--need", ",".join(scopes), "--out-dir", os.path.abspath(cache_dir)]
    if cdp:
        cmd += ["--cdp", cdp]
    elif chromium and set(scopes) != {"pool"}:
        cmd += ["--chromium", chromium]
    if "panels" in scopes:
        if panel_sids:
            cmd += ["--panel-sids", ",".join(panel_sids)]
        if refresh_panels:
            cmd += ["--refresh-panels"]
    return cmd


def build_other_command(cache_dir: str, scope: str, *, cdp: str | None = None, headless: bool = False,
                        chromium: str | None = None, eras: str | None = None,
                        python: str | None = None) -> list[str]:
    py = python or sys.executable
    script = os.path.join(HERE, OTHER_SCRIPTS[scope])
    out = os.path.join(os.path.abspath(cache_dir), SCOPE_FILES[scope])
    cmd = [py, script, "--out", out]
    if cdp:
        cmd += ["--cdp", cdp]
    elif headless:
        cmd += ["--headless"]
    if chromium:
        cmd += ["--chromium", chromium]
    if eras:
        cmd += ["--eras", eras]
    return cmd


def build_commands(cache_dir: str, scopes: list[str], *, cdp: str | None = None,
                   chromium: str | None = None, panel_sids: list[str] | None = None,
                   refresh_panels: bool = False, headless: bool = False,
                   eras: str | None = None, python: str | None = None) -> list[list[str]]:
    cmds: list[list[str]] = []
    scan_scopes = [s for s in OWNED_SCOPES if s in scopes]
    if scan_scopes:
        cmds.append(build_scan_command(cache_dir, scan_scopes, cdp=cdp, chromium=chromium,
                                       panel_sids=panel_sids, refresh_panels=refresh_panels, python=python))
    for scope in OTHER_SCOPES:
        if scope in scopes:
            cmds.append(build_other_command(cache_dir, scope, cdp=cdp, headless=headless,
                                            chromium=chromium, eras=eras, python=python))
    return cmds


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="奥奇账号缓存按需刷新：只刷新指定/过期的域")
    ap.add_argument("--need", default="owned,pool",
                    help="需要的缓存域（逗号分隔）：owned,pool,panels,cards,cultivation,source,stargod 或 all")
    ap.add_argument("--cache-dir", default=os.environ.get("AOQI_OUT_DIR") or DEFAULT_CACHE_DIR,
                    help=f"账号缓存目录（默认仓库上级目录 {DEFAULT_CACHE_DIR}）")
    ap.add_argument("--max-age-minutes", type=float, default=30,
                    help="缓存最大有效期分钟数（默认 30；0 表示必须刷新）")
    ap.add_argument("--force", action="store_true", help="忽略新鲜度，强制刷新所选域")
    ap.add_argument("--check", action="store_true", help="只检查所选域是否新鲜，不执行刷新")
    ap.add_argument("--dry-run", action="store_true", help="打印将要执行的刷新命令，不执行")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出检查/计划结果")
    ap.add_argument("--cdp", help="已登录浏览器 CDP 地址（只有需要登录的域才使用）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径（配合无头扫描）")
    ap.add_argument("--headless", action="store_true", help="其他扫描使用保存凭据另起无头浏览器（仅用户允许时）")
    ap.add_argument("--eras", help="采集中间状态时的时代过滤（默认沿用各扫描脚本默认值）")
    ap.add_argument("--panel-sids", help="只刷新这些图鉴 sid 的面板（逗号分隔；自动把 panels 加入范围）")
    ap.add_argument("--refresh-panels", action="store_true", help="全量补抓仓库详情面板（自动把 panels 加入范围）")
    args = ap.parse_args(argv)

    needs = parse_scopes(args.need)
    panel_sids = parse_panel_sids(args.panel_sids)
    if panel_sids or args.refresh_panels:
        if "panels" not in needs:
            needs = [s for s in ALL_SCOPES if s in set(needs) | {"panels"}]
    checks = check_freshness(args.cache_dir, needs, max_age_minutes=args.max_age_minutes, panel_sids=panel_sids)
    to_refresh = plan_refresh(checks, needs, force=bool(args.force))
    cmds = build_commands(args.cache_dir, to_refresh, cdp=args.cdp, chromium=args.chromium,
                          panel_sids=panel_sids, refresh_panels=args.refresh_panels,
                          headless=args.headless, eras=args.eras)

    if args.json:
        print(json.dumps({"needs": needs, "checks": checks, "toRefresh": to_refresh,
                          "commands": cmds}, ensure_ascii=False, indent=2))
    else:
        print("按需刷新检查：")
        for scope in needs:
            c = checks[scope]
            state = "可复用" if c["fresh"] else "需要刷新"
            extra = f"（{c['reason']}）" if c.get("reason") else ""
            print(f"  {scope}: {state} {extra} → {c['path']}")
        if to_refresh:
            print("需要刷新：" + ",".join(to_refresh))
        else:
            print("所选缓存均可用，无需刷新。")
    if args.check or args.dry_run:
        for cmd in cmds:
            print("$ " + " ".join(cmd))
        return 0
    if not cmds:
        return 0
    for cmd in cmds:
        print("$ " + " ".join(cmd), flush=True)
        rc = subprocess.run(cmd).returncode
        if rc != 0:
            print(f"刷新失败（退出码 {rc}）：{cmd[1]}", file=sys.stderr)
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
