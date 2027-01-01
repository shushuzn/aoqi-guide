#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-activity-coverage.py 官方活动入口全量归属审计。

输入官方 `activityconfig.json` 快照，对每个唯一活动入口给出唯一归属：
- `extended`：由 `scripts/data/activity-extended.json` 统一包装（读写或阻断）；
- `dedicated`：由 `scripts/data/activity-wrappers.json` 显式登记、且脚本/操作/命令/测试已验证的专用包装；
- `reference_only_unwrapped`：脚本里只出现字面引用（注释、文档串、配置片段），未登记为包装，不计入已覆盖；
- `archived_unwrapped`：历史批次/旧全场景入口，仅登记归档，不启用自动读写。
脚本强制校验最近三批日期桶全部有归属；最近 N 批（默认 6）与全场景旧入口单独列为“可能在期”，
也支持通过 `--state-file` 注入官方实时可参与状态。结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import urllib.request
from collections import defaultdict
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_MANIFEST = os.path.join(HERE, "data", "activity-extended.json")
DEFAULT_WRAPPERS = os.path.join(HERE, "data", "activity-wrappers.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity-coverage.json")
SCHEMA = "aoqi-activity-coverage/1"
WRAPPER_SCHEMA = "aoqi-activity-wrappers/1"


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_activity_coverage", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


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


def load_wrappers(path: str = DEFAULT_WRAPPERS, repo_root: str = REPO) -> dict[str, dict[str, Any]]:
    """加载显式专用包装登记；任何缺字段、脚本/测试不存在都直接报错。"""
    raw = load_json(path, "专用包装登记")
    if not isinstance(raw, dict) or raw.get("schema") != WRAPPER_SCHEMA:
        raise CoverageError(f"专用包装登记 schema 必须为 {WRAPPER_SCHEMA}")
    wrappers = raw.get("wrappers")
    if not isinstance(wrappers, dict):
        raise CoverageError("专用包装登记缺少 wrappers 对象")
    normalized: dict[str, dict[str, Any]] = {}
    for key, item in wrappers.items():
        if not isinstance(item, dict):
            raise CoverageError(f"包装登记 {key} 必须是对象")
        script = str(item.get("script") or "")
        if not script.startswith("scripts/") or ".." in script.split("/"):
            raise CoverageError(f"包装登记 {key} 的 script 必须在 scripts/ 下：{script}")
        if not os.path.isfile(os.path.join(repo_root, script)):
            raise CoverageError(f"包装登记 {key} 的脚本不存在：{script}")
        verified_by = str(item.get("verifiedBy") or "")
        if not verified_by.startswith("tests/") or not os.path.isfile(os.path.join(repo_root, verified_by)):
            raise CoverageError(f"包装登记 {key} 的验证测试不存在：{verified_by}")
        protocol = str(item.get("protocol") or "").strip()
        commands = item.get("commands")
        operations = item.get("operations")
        if not protocol:
            raise CoverageError(f"包装登记 {key} 缺少 protocol")
        if not isinstance(commands, list) or not commands or not all(isinstance(c, str) and c for c in commands):
            raise CoverageError(f"包装登记 {key} 的 commands 必须是非空字符串列表")
        if not isinstance(operations, list) or not operations or not all(isinstance(o, str) and o for o in operations):
            raise CoverageError(f"包装登记 {key} 的 operations 必须是非空字符串列表")
        protocol_evidence = item.get("protocolEvidence")
        if not isinstance(protocol_evidence, list) or not protocol_evidence or not all(
                isinstance(t, str) and t.strip() for t in protocol_evidence):
            raise CoverageError(f"包装登记 {key} 的 protocolEvidence 必须是非空字符串列表")
        with open(os.path.join(repo_root, script), encoding="utf-8", errors="ignore") as f:
            script_source = f.read()
        for token in protocol_evidence:
            if token not in script_source:
                raise CoverageError(f"包装登记 {key} 的协议证据 {token!r} 未在脚本 {script} 中找到")
        with open(os.path.join(repo_root, verified_by), encoding="utf-8", errors="ignore") as f:
            test_source = f.read()
        combined_evidence = script_source + "\n" + test_source
        for cmd in commands:
            if cmd not in combined_evidence:
                raise CoverageError(f"包装登记 {key} 的命令证据 {cmd!r} 未在脚本或验证测试中找到")
        normalized[str(key)] = {
            "script": script,
            "protocol": protocol,
            "protocolEvidence": list(protocol_evidence),
            "commands": list(commands),
            "operations": list(operations),
            "verifiedBy": verified_by,
        }
    return normalized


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


def normalize_state(raw: Any) -> dict[str, bool]:
    """把 --state-file 内容转为 key->available 布尔；支持 bool 或 {available/active}。"""
    if raw is None:
        return {}
    source = raw.get("entries", raw) if isinstance(raw, dict) else raw
    out: dict[str, bool] = {}
    if isinstance(source, dict):
        rows = source.items()
    elif isinstance(source, list):
        rows = []
        for item in source:
            if isinstance(item, dict) and item.get("key"):
                rows.append((item["key"], item))
    else:
        raise CoverageError("实时状态文件必须是对象或列表")
    for key, value in rows:
        if isinstance(value, dict):
            if "available" in value:
                out[str(key)] = bool(value["available"])
            elif "active" in value:
                out[str(key)] = bool(value["active"])
        else:
            out[str(key)] = bool(value)
    return out


def load_state_file(path: str) -> dict[str, bool]:
    return normalize_state(load_json(path, "实时状态文件"))


def build_report(config: dict[str, Any], manifest: dict[str, dict[str, Any]],
                 scripts_dir: str = HERE, wrappers: dict[str, dict[str, Any]] | None = None,
                 recent_buckets: int = 6, state: Any = None,
                 repo_root: str = REPO) -> dict[str, Any]:
    entries = collect_entries(config)
    if not entries:
        raise CoverageError("活动配置为空")
    if recent_buckets < 3:
        raise CoverageError("recent_buckets 不能小于 3")
    if wrappers is None:
        wrappers = load_wrappers(repo_root=repo_root)
    state_map = normalize_state(state)
    buckets = date_buckets(config)
    latest_buckets = buckets[-3:]
    window_buckets = buckets[-min(recent_buckets, len(buckets)):]
    text = script_text(scripts_dir)
    status_counts: dict[str, int] = defaultdict(int)
    rows = []
    latest_uncovered = []
    possible_unwrapped = []
    allscene_unwrapped = []
    for key, entry in sorted(entries.items()):
        buckets_for = sorted(entry["buckets"], reverse=True)
        is_recent = any(b in latest_buckets for b in buckets_for)
        in_allscene = "allscene" in buckets_for
        possible_window = any(b.isdigit() and b in window_buckets for b in buckets_for)
        if key in manifest:
            item = manifest[key]
            status = "extended"
            wrapper = "scripts/aoqi-activity-extended.py"
            detail = f"{item.get('policy')}/{item.get('protocol')}/{item.get('category')}"
        elif key in wrappers:
            item = wrappers[key]
            status = "dedicated"
            wrapper = item["script"]
            detail = (f"{item['protocol']} / {','.join(item['operations'])} / "
                      f"{','.join(item['commands'])} / 验证:{item['verifiedBy']}")
        elif key in text:
            status = "reference_only_unwrapped"
            wrapper = ""
            detail = "脚本中仅出现字面引用，未登记为专用包装，不计入已覆盖"
        else:
            status = "archived_unwrapped"
            wrapper = ""
            detail = ("全场景旧入口仅登记归档" if in_allscene
                      else "早于最近三批日期桶，登记归档，不启用自动读写")
        covered = status in ("extended", "dedicated")
        live_available = state_map.get(key)
        possible_active = bool(live_available) if key in state_map else bool(possible_window or in_allscene)
        status_counts[status] += 1
        row = {
            "key": key, "desc": entry["desc"], "entryFile": entry["entryFile"],
            "buckets": buckets_for, "latestBucket": next((b for b in buckets_for if b != "allscene"), "allscene"),
            "recent": is_recent, "allscene": in_allscene, "possibleWindow": possible_window,
            "possibleActive": possible_active, "liveAvailable": live_available,
            "status": status, "wrapper": wrapper, "detail": detail,
        }
        rows.append(row)
        if is_recent and not covered:
            latest_uncovered.append(key)
        if possible_active and not covered:
            possible_unwrapped.append(key)
        if in_allscene and not covered:
            allscene_unwrapped.append(key)
    return {
        "schema": SCHEMA,
        "collectedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "totalEntries": len(entries),
        "totalBuckets": len(config),
        "latestBuckets": latest_buckets,
        "recentWindowSize": int(recent_buckets),
        "recentWindowBuckets": window_buckets,
        "latestEntryCount": sum(1 for r in rows if r["recent"]),
        "latestUncovered": latest_uncovered,
        "possibleActiveEntryCount": sum(1 for r in rows if r["possibleActive"]),
        "possibleActiveUnwrapped": possible_unwrapped,
        "allsceneUnwrapped": allscene_unwrapped,
        "liveStateProvided": state is not None,
        "statusCounts": dict(sorted(status_counts.items())),
        "entries": rows,
    }


def ensure_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise CoverageError(f"输出文件必须写到仓库外：{path}") from exc


def fetch_config_json(url: str, timeout: int = 30) -> dict[str, Any]:
    """从官方地址下载 activityconfig.json；仅允许 http/https，返回对象。"""
    if not str(url).startswith(("http://", "https://")):
        raise CoverageError(f"活动配置地址必须是 http(s)：{url}")
    req = urllib.request.Request(url, headers={"User-Agent": "aoqi-guide/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=max(1, int(timeout))) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise CoverageError(f"刷新活动配置失败：{url}：{exc}") from exc
    if not isinstance(raw, dict) or not collect_entries(raw):
        raise CoverageError("刷新后的活动配置不是有效对象或不含任何入口")
    return raw


def refresh_config_file(path: str, url: str, timeout: int = 30) -> dict[str, Any]:
    """下载并校验活动配置后原子覆盖快照；入口数骤降超过 20% 视为异常拒绝覆盖。"""
    ensure_outside_repo(path)
    refreshed = fetch_config_json(url, timeout=timeout)
    new_count = len(collect_entries(refreshed))
    old_count = 0
    if os.path.exists(path):
        try:
            old = load_json(path, "旧活动配置")
            if isinstance(old, dict):
                old_count = len(collect_entries(old))
        except CoverageError:
            old_count = 0
    if old_count and new_count < max(1, int(old_count * 0.8)):
        raise CoverageError(f"刷新后的活动入口数骤降：{old_count} -> {new_count}，拒绝覆盖")
    WRITE_UTILS.atomic_write_json(path, refreshed, indent=2)
    return {"path": os.path.abspath(path), "url": url, "entryCountBefore": old_count,
            "entryCountAfter": new_count, "refreshed": True}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="官方活动入口全量归属审计")
    p.add_argument("--config", required=True, help="官方 activityconfig.json 快照路径")
    p.add_argument("--refresh-config", action="store_true", help="先下载官方最新 activityconfig.json 再审计")
    p.add_argument("--config-url", default="https://aoqi.100bt.com/h5/config/activity/activityconfig.json",
                   help="配合 --refresh-config 的官方配置地址")
    p.add_argument("--refresh-timeout", type=int, default=30, help="配置刷新超时秒数")
    p.add_argument("--manifest", default=DEFAULT_MANIFEST, help="扩展活动清单 JSON")
    p.add_argument("--wrappers", default=DEFAULT_WRAPPERS, help="显式专用包装登记 JSON")
    p.add_argument("--recent-buckets", type=int, default=6, help="可能仍在期窗口的日期批次数（默认 6）")
    p.add_argument("--state-file", help="可选实时可参与状态 JSON（key->available）")
    p.add_argument("--strict-possible-active", action="store_true",
                   help="可能仍在期未包装入口非空时也返回非 0")
    p.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON（必须在仓库外）")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out = ensure_outside_repo(args.out)
        refresh_meta = None
        if args.refresh_config:
            refresh_meta = refresh_config_file(args.config, args.config_url, timeout=args.refresh_timeout)
        config = load_json(args.config, "官方活动配置")
        if not isinstance(config, dict):
            raise CoverageError("官方活动配置必须是对象")
        manifest = load_manifest(args.manifest)
        wrappers = load_wrappers(args.wrappers)
        state = load_state_file(args.state_file) if args.state_file else None
        report = build_report(config, manifest, wrappers=wrappers, recent_buckets=args.recent_buckets, state=state)
        report["configPath"] = os.path.abspath(args.config)
        report["configRefreshed"] = bool(refresh_meta)
        report["configRefresh"] = refresh_meta
        WRITE_UTILS.atomic_write_json(out, report, indent=2)
    except CoverageError as exc:
        raise SystemExit(str(exc)) from exc
    ok = not report["latestUncovered"] and not (args.strict_possible_active and report["possibleActiveUnwrapped"])
    print(json.dumps({"ok": ok, "out": out,
                      "totalEntries": report["totalEntries"], "latestBuckets": report["latestBuckets"],
                      "latestEntryCount": report["latestEntryCount"],
                      "latestUncovered": report["latestUncovered"],
                      "possibleActiveEntryCount": report["possibleActiveEntryCount"],
                      "possibleActiveUnwrapped": report["possibleActiveUnwrapped"],
                      "statusCounts": report["statusCounts"]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
