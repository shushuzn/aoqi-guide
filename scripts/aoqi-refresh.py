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
import importlib.util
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


def _load_json(path: str, *, strict: bool = False, label: str = "JSON 缓存"):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        if strict:
            raise SystemExit(f"{label}读取失败：{path}：{type(exc).__name__}: {exc}") from exc
        return None


def _parse_ts(raw) -> dt.datetime | None:
    return load_write_utils().parse_utc_timestamp(raw)


def _freshness(at_raw, now: dt.datetime, max_age_minutes: float | None, exists: bool,
               missing_reason: str = "缓存不存在") -> dict:
    if not exists:
        return {"fresh": False, "at": at_raw, "ageMinutes": None, "reason": missing_reason}
    wu = load_write_utils()
    limit = wu.validate_age_limit(max_age_minutes, allow_none=True, allow_zero=True,
                                  label="max_age_minutes")
    at = wu.parse_utc_timestamp(at_raw)
    if at is None:
        return {"fresh": False, "at": at_raw, "ageMinutes": None, "reason": "缺少刷新时间"}
    raw_age = (now - at).total_seconds() / 60.0
    if raw_age < -5.0:
        return {"fresh": False, "at": at_raw, "ageMinutes": round(raw_age, 2),
                "reason": "刷新时间晚于当前时间超过 5 分钟"}
    age = max(0.0, raw_age)
    if limit is not None and (limit == 0 or age > limit):
        reason = "上限为 0 分钟，必须刷新" if limit == 0 else f"已过 {age:.1f} 分钟，超过上限 {limit:g} 分钟"
        return {"fresh": False, "at": at_raw, "ageMinutes": round(age, 2), "reason": reason}
    return {"fresh": True, "at": at_raw, "ageMinutes": round(age, 2), "reason": ""}



_WRITE_UTILS = None


def load_write_utils():
    global _WRITE_UTILS
    if _WRITE_UTILS is not None:
        return _WRITE_UTILS
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_refresh", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _WRITE_UTILS = mod
    return mod


def _atomic_write_json(path: str, data, indent: int = 2) -> None:
    load_write_utils().atomic_write_json(path, data, indent=indent)


def diff_profile_panels(own_panels, profile_panels) -> dict:
    """比较账号面板与养成档案 panels.json：返回缺失 sid 与内容不一致 sid。"""
    if not isinstance(own_panels, dict):
        own_panels = {}
    if not isinstance(profile_panels, dict):
        profile_panels = {}
    missing = sorted(sid for sid in own_panels if sid not in profile_panels)
    mismatched = sorted(sid for sid in own_panels
                        if sid in profile_panels and profile_panels.get(sid) != own_panels.get(sid))
    return {"missing": missing, "mismatched": mismatched}


def sync_sim_profile_panels(cache_dir: str) -> dict:
    """把 aoqi-own-panels.json 原子同步到 aoqi-sim-profile/panels.json 与 meta.json。"""
    cache_dir = load_write_utils().assert_outside_repo(cache_dir, label="缓存目录", repo_root=REPO)
    own_path = os.path.join(cache_dir, SCOPE_FILES["panels"])
    profile_dir = os.path.join(cache_dir, "aoqi-sim-profile")
    profile_path = os.path.join(profile_dir, "panels.json")
    meta_path = os.path.join(profile_dir, "meta.json")
    if not os.path.isdir(profile_dir):
        return {"synced": False, "reason": "养成档案目录不存在", "profileDir": profile_dir}
    panels = _load_json(own_path, strict=True, label="账号面板缓存")
    if not isinstance(panels, dict):
        return {"synced": False, "reason": "账号面板缓存不存在或格式非法", "ownPanels": own_path}
    meta_loaded = _load_json(meta_path, strict=True, label="养成档案 meta.json")
    if meta_loaded is not None and not isinstance(meta_loaded, dict):
        return {"synced": False, "reason": "养成档案 meta.json 格式非法", "meta": meta_path}
    profile_exists = os.path.isfile(profile_path)
    original_profile = (_load_json(profile_path, strict=True, label="养成档案 panels.json")
                        if profile_exists else None)
    if original_profile is not None and not isinstance(original_profile, dict):
        return {"synced": False, "reason": "养成档案 panels.json 格式非法",
                "profilePanels": profile_path}
    meta = json.loads(json.dumps(meta_loaded)) if meta_loaded is not None else {}
    synced_at = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta["panelsSyncedAt"] = synced_at
    counts = meta.get("counts") if isinstance(meta.get("counts"), dict) else {}
    counts["panels"] = len(panels)
    meta["counts"] = counts
    try:
        _atomic_write_json(profile_path, panels)
        _atomic_write_json(meta_path, meta)
    except Exception as exc:
        try:
            if profile_exists:
                _atomic_write_json(profile_path, original_profile)
            elif os.path.exists(profile_path):
                os.remove(profile_path)
        except Exception as rollback_exc:
            raise RuntimeError(
                "同步养成档案失败且回滚 panels.json 失败："
                f"{type(rollback_exc).__name__}: {rollback_exc}") from exc
        raise
    return {"synced": True, "profilePanels": profile_path, "meta": meta_path,
            "count": len(panels), "syncedAt": synced_at}


def check_freshness(cache_dir: str, scopes: list[str], *, max_age_minutes: float | None = 30,
                    now: dt.datetime | None = None, panel_sids: list[str] | None = None) -> dict:
    """检查各缓存域是否可用/新鲜。只读本地文件，不登录账号。"""
    wu = load_write_utils()
    max_age_minutes = wu.validate_age_limit(max_age_minutes, allow_none=True, allow_zero=True,
                                             label="max_age_minutes")
    now = now or dt.datetime.now(dt.UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.UTC)
    else:
        now = now.astimezone(dt.UTC)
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
            profile_path = os.path.join(cache_dir, "aoqi-sim-profile", "panels.json")
            if exists and os.path.isfile(profile_path):
                profile_panels = _load_json(profile_path)
                diff = diff_profile_panels(panels, profile_panels)
                if diff["missing"] or diff["mismatched"]:
                    detail = []
                    if diff["missing"]:
                        detail.append(f"缺 {len(diff['missing'])} 只（{','.join(diff['missing'][:6])}）")
                    if diff["mismatched"]:
                        detail.append(f"内容不一致 {len(diff['mismatched'])} 只（{','.join(diff['mismatched'][:6])}）")
                    reason = "养成档案 panels.json 未同步：" + "，".join(detail)
                    prev = str(out.get("reason") or "").strip()
                    out.update({"fresh": False,
                                "reason": f"{prev}；{reason}" if prev else reason,
                                "profileMissing": diff["missing"],
                                "profileMismatched": diff["mismatched"]})
                    out.setdefault("profilePath", profile_path)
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
    try:
        args.cache_dir = load_write_utils().assert_outside_repo(
            args.cache_dir, label="--cache-dir", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    needs = parse_scopes(args.need)
    panel_sids = parse_panel_sids(args.panel_sids)
    if panel_sids or args.refresh_panels:
        if "panels" not in needs:
            needs = [s for s in ALL_SCOPES if s in set(needs) | {"panels"}]
    try:
        checks = check_freshness(args.cache_dir, needs, max_age_minutes=args.max_age_minutes,
                                 panel_sids=panel_sids)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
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
    if "panels" in to_refresh:
        synced = sync_sim_profile_panels(args.cache_dir)
        if synced.get("synced"):
            print(f"已同步养成档案面板：{synced['profilePanels']}（{synced['count']} 只）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
