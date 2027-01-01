#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-activity-live.py 可能仍在期未包装活动入口的官方实时状态分流。

输入 `activity-coverage-report.json` 与官方 `activityconfig.json` 快照，对
`possibleActiveUnwrapped` 中的每个入口读取官方实时状态并分流：
- `activeUnwrapped`：官方 ActivityService 明确存在且未封锁（需要补包装或专用操作）；
- `inactiveUnwrapped`：官方明确屏蔽/无配置或实时状态文件判定不可参与；
- `pendingProbe`：未拿到实时结果，保留待核实，不猜测可参与或已结束。

实时状态优先来源：
1. `--state-file` / `--eval-json` 离线回放（key -> bool 或 {available,blocked,hasConfig}）；
2. `--cdp` 显式传入时通过 `aoqi-api.py eval` 调用官方 ActivityService
   `hasActivityConfig/checkActivityIsBlocked/getBlockedActivityDesc` 只读探测；
3. 未提供实时来源时仅按离线输入输出 `pendingProbe`，不会伪造状态。
结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_REPORT = os.path.join(os.path.dirname(REPO), ".aoqi-tmp", "activity-coverage-report.json")
DEFAULT_CONFIG = os.path.join(os.path.dirname(REPO), ".aoqi-tmp", "activityconfig.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), ".aoqi-tmp", "activity-live-report.json")
SCHEMA = "aoqi-activity-live/1"


class LiveError(ValueError):
    """实时状态输入或输出非法。"""


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_activity_live", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


def load_json(path: str, label: str) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise LiveError(f"无法读取{label}：{path}：{exc}") from exc


def ensure_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise LiveError(f"输出文件必须写到仓库外：{path}") from exc


def collect_entry_meta(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(config, dict):
        return out
    for bucket, items in config.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not str(item.get("name") or "").strip():
                continue
            key = str(item["name"]).strip()
            row = out.setdefault(key, {"key": key, "desc": "", "entryFile": "", "buckets": []})
            if bucket not in row["buckets"]:
                row["buckets"].append(bucket)
            row["desc"] = row["desc"] or str(item.get("desc") or "")
            row["entryFile"] = row["entryFile"] or str(item.get("entryFile") or "")
    return out


def normalize_live_input(raw: Any) -> dict[str, dict[str, Any]]:
    """统一离线状态输入：支持 bool、{available/active}、{hasConfig,blocked,desc}。"""
    if raw is None:
        return {}
    source = raw.get("entries", raw.get("candidates", raw)) if isinstance(raw, dict) else raw
    if isinstance(source, dict):
        rows = list(source.items())
    elif isinstance(source, list):
        rows = [(x.get("key") or x.get("name"), x) for x in source if isinstance(x, dict)]
    else:
        raise LiveError("实时状态输入必须是对象或列表")
    out: dict[str, dict[str, Any]] = {}
    for key, value in rows:
        if not key:
            continue
        row: dict[str, Any] = {}
        if isinstance(value, dict):
            if "available" in value:
                row["available"] = bool(value["available"])
            elif "active" in value:
                row["available"] = bool(value["active"])
            if "blocked" in value:
                row["blocked"] = bool(value["blocked"])
            if "hasConfig" in value:
                row["hasConfig"] = bool(value["hasConfig"])
            if "has" in value:
                row["hasConfig"] = bool(value["has"])
            if value.get("desc"):
                row["desc"] = str(value["desc"])
            if value.get("error"):
                row["error"] = str(value["error"])
        else:
            row["available"] = bool(value)
        out[str(key)] = row
    return out


def build_probe_js(candidates: list[dict[str, Any]]) -> str:
    cfg = {"candidates": [{"key": c["key"], "actName": c.get("actName") or "",
                           "entryFile": c.get("entryFile") or ""} for c in candidates]}
    return r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  if (!A) return { ok: false, error: 'AQLib 未就绪' };
  let svc = null;
  try {
    if (typeof A.forSvc === 'function' && A.ServiceConfig && A.ServiceConfig.ActivityService) {
      await new Promise((resolve) => {
        let done = false;
        const fin = () => { if (!done) { done = true; resolve(); } };
        setTimeout(fin, 1500);
        try { A.forSvc(A.ServiceConfig.ActivityService, (s) => { svc = s; fin(); }); } catch (e) { fin(); }
      });
    }
  } catch (e) {}
  if (!svc) {
    try {
      const C = A.ServiceContainer;
      if (C && typeof C.getService === 'function') {
        svc = C.getService('ActivityService') || C.getService(A.ServiceConfig.ActivityService);
      }
    } catch (e) {}
  }
  if (!svc) return { ok: false, error: 'ActivityService 不可用' };
  const out = { ok: true, candidates: {} };
  for (const c of cfg.candidates) {
    const names = [c.key, c.actName, c.entryFile].filter((x) => !!x);
    const row = { hasConfig: null, blocked: null, desc: '' };
    for (const n of names) {
      try {
        if (typeof svc.hasActivityConfig === 'function') {
          const h = !!svc.hasActivityConfig(n);
          if (h || row.hasConfig === null) row.hasConfig = h;
        }
      } catch (e) {}
      try {
        if (typeof svc.checkActivityIsBlocked === 'function') {
          const b = !!svc.checkActivityIsBlocked(n);
          if (b || row.blocked === null) row.blocked = b;
        }
      } catch (e) {}
      try {
        if (typeof svc.getBlockedActivityDesc === 'function') {
          const d = svc.getBlockedActivityDesc(n);
          if (d) row.desc = String(d);
        }
      } catch (e) {}
    }
    out.candidates[c.key] = row;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def run_probe_via_cdp(js: str, cdp: str, timeout: int = 45) -> dict[str, Any]:
    api = os.path.join(HERE, "aoqi-api.py")
    fd, tmp = tempfile.mkstemp(prefix="aoqi-activity-live-", suffix=".json")
    os.close(fd)
    try:
        proc = subprocess.run(
            [sys.executable, api, "--cdp", cdp, "eval", js, "--out", tmp],
            capture_output=True, text=True, timeout=max(5, int(timeout)),
        )
        raw = load_json(tmp, "CDP 探测结果")
        if isinstance(raw, dict) and isinstance(raw.get("value"), dict):
            raw = raw["value"]
        if isinstance(raw, dict):
            return raw
        return {"ok": False, "error": f"CDP 返回非对象（rc={proc.returncode}）"}
    except Exception as exc:  # noqa: BLE001 - 探测失败只作为未知状态，不影响离线审计
        return {"ok": False, "error": str(exc)}
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def classify_candidates(report: dict[str, Any], config: dict[str, Any],
                        live_raw: Any = None, probe_error: str | None = None) -> dict[str, Any]:
    entries = collect_entry_meta(config)
    by_key = {str(r.get("key")): r for r in (report.get("entries") or []) if isinstance(r, dict)}
    candidates = list(report.get("possibleActiveUnwrapped") or [])
    live_raw = live_raw if isinstance(live_raw, dict) else {}
    probe_failed = bool(live_raw) and live_raw.get("ok") is False
    probe_map: dict[str, dict[str, Any]] = {}
    if isinstance(live_raw.get("candidates"), dict):
        probe_map = {str(k): (v if isinstance(v, dict) else {}) for k, v in live_raw["candidates"].items()}
    else:
        probe_map = normalize_live_input(live_raw)
    active: list[dict[str, Any]] = []
    inactive: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for key in candidates:
        rep = by_key.get(key, {})
        meta = entries.get(key, {})
        row = probe_map.get(key)
        desc = rep.get("desc") or meta.get("desc") or ""
        base = {"key": key, "desc": desc, "buckets": rep.get("buckets") or meta.get("buckets") or [],
                "statusInCoverage": rep.get("status"), "entryFile": meta.get("entryFile") or rep.get("entryFile") or ""}
        outcome = "unknown"
        evidence: dict[str, Any] = {}
        source = "none"
        if row is not None:
            source = "probe"
            evidence = dict(row)
            if row.get("error"):
                outcome = "unknown"
            elif row.get("available") is True:
                outcome = "active"
            elif row.get("available") is False:
                outcome = "inactive"
            elif row.get("blocked") is True:
                outcome = "inactive"
            elif row.get("hasConfig") is False:
                outcome = "inactive"
            elif row.get("hasConfig") is True and row.get("blocked") is not True:
                outcome = "active"
        elif probe_failed:
            evidence = {"error": live_raw.get("error") or probe_error or "probe failed"}
        item = dict(base, outcome=outcome, source=source, evidence=evidence)
        if outcome == "active":
            item["route"] = "needsWrapperOrLiveOperation"
            active.append(item)
        elif outcome == "inactive":
            item["route"] = "inactiveNoAction"
            inactive.append(item)
        else:
            item["route"] = "needsLiveProbe"
            pending.append(item)
    return {
        "schema": SCHEMA,
        "generatedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "candidateCount": len(candidates),
        "probeOk": None if not live_raw else bool(live_raw.get("ok")),
        "probeError": probe_error or (live_raw.get("error") if isinstance(live_raw, dict) else None),
        "activeCount": len(active),
        "inactiveCount": len(inactive),
        "pendingCount": len(pending),
        "activeUnwrapped": active,
        "inactiveUnwrapped": inactive,
        "pendingProbe": pending,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="可能仍在期未包装活动入口的官方实时状态分流")
    p.add_argument("--report", default=DEFAULT_REPORT, help="activity-coverage-report.json 路径")
    p.add_argument("--config", default=DEFAULT_CONFIG, help="官方 activityconfig.json 快照路径")
    p.add_argument("--state-file", help="离线实时状态文件（key -> bool 或 {available/blocked/hasConfig/desc}）")
    p.add_argument("--eval-json", help="离线回放的 ActivityService 探测结果 JSON")
    p.add_argument("--cdp", help="已登录 H5 浏览器 CDP 地址；提供时才执行只读探测")
    p.add_argument("--timeout", type=int, default=45, help="CDP 探测超时秒数")
    p.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON（必须在仓库外）")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out = ensure_outside_repo(args.out)
        report = load_json(args.report, "覆盖审计报告")
        config = load_json(args.config, "官方活动配置")
        if not isinstance(report, dict):
            raise LiveError("覆盖审计报告必须是对象")
        live_raw: Any = None
        probe_error: str | None = None
        if args.state_file:
            live_raw = normalize_live_input(load_json(args.state_file, "实时状态文件"))
        elif args.eval_json:
            live_raw = load_json(args.eval_json, "离线探测回放")
        elif args.cdp:
            entries = collect_entry_meta(config)
            keys = list(report.get("possibleActiveUnwrapped") or [])
            cands = [dict(entries.get(k, {"key": k}), key=k) for k in keys]
            js = build_probe_js(cands)
            live_raw = run_probe_via_cdp(js, args.cdp, timeout=args.timeout)
            if isinstance(live_raw, dict) and live_raw.get("ok") is False:
                probe_error = str(live_raw.get("error") or "CDP 探测失败")
        result = classify_candidates(report, config, live_raw=live_raw, probe_error=probe_error)
        result["reportPath"] = os.path.abspath(args.report)
        result["configPath"] = os.path.abspath(args.config)
        WRITE_UTILS.atomic_write_json(out, result, indent=2)
    except LiveError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps({"ok": True, "out": out, "candidateCount": result["candidateCount"],
                      "activeCount": result["activeCount"], "inactiveCount": result["inactiveCount"],
                      "pendingCount": result["pendingCount"],
                      "activeUnwrapped": [x["key"] for x in result["activeUnwrapped"]],
                      "pendingProbe": [x["key"] for x in result["pendingProbe"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
