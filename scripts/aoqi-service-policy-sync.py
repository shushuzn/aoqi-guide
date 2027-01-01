#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-service-policy-sync.py AQLib 服务显式策略同步与高风险复核审计。

用途：
- 对比 `docs/data/aqlib-api.json` 与服务策略清单，报告新增/移除/改分类的服务与方法；
- 校验 `policyRules`、`summary` 与策略生成规则一致；
- 校验 `scripts/data/aqlib-service-policy-review.json` 中高风险服务逐方法复核清单
  与策略清单的 writeGuarded+blocked 完全一致；
- `--apply --user-said "<确认原话>"` 时按目录与规则重建策略清单并原子写回，
  写后重新审计；审计报告只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402

DEFAULT_CATALOG = os.path.join(REPO, "docs", "data", "aqlib-api.json")
DEFAULT_POLICY = os.path.join(HERE, "data", "aqlib-service-policies.json")
DEFAULT_REVIEW = os.path.join(HERE, "data", "aqlib-service-policy-review.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-service-policy-sync.json")
REVIEW_SCHEMA = "aoqi-aqlib-service-policy-review/2"
REQUIRED_REVIEW_SERVICES = {
    "RentPetService", "LeagueRentService", "RideService", "RidePetCardService", "RideSealCardService",
    "SuperStarService", "OpenablePackageService", "ClothesService", "NobleScoreService", "BuddyService",
    "ChatService", "TalkService", "TitleService", "PlantSeedService", "RandomGuardStoneService",
    "QuestionBankService", "MaterialUseService",
}


def _load_content():
    path = os.path.join(HERE, "aoqi-service-content.py")
    spec = importlib.util.spec_from_file_location("aoqi_service_content_for_policy_sync", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SC = _load_content()


class SyncError(ValueError):
    """策略同步输入或复核清单非法。"""


def load_review(path: str = DEFAULT_REVIEW) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise SyncError(f"无法读取高风险复核清单：{path}：{exc}") from exc
    if not isinstance(raw, dict) or raw.get("schema") != REVIEW_SCHEMA or not isinstance(raw.get("services"), dict):
        raise SyncError("高风险复核清单 schema 或 services 不合法")
    return raw


def classify_method(service: str, method: str) -> str:
    if SC.is_read_method(method):
        return "read"
    if service in SC.BLOCKED_WRITE_SERVICES or SC.BLOCKED_WRITE_PATTERN.search(method):
        return "blocked"
    return "write_guarded"


def service_policy_name(service: str, buckets: dict[str, list[str]]) -> str:
    guarded, blocked = buckets["writeGuarded"], buckets["blocked"]
    if service in SC.BLOCKED_WRITE_SERVICES:
        return "blocked_write"
    if not guarded and not blocked:
        return "read_only"
    return "write_guarded"


def build_policy_from_catalog(catalog: dict[str, Any], generated_at: str, source: str | None = None) -> dict[str, Any]:
    services: dict[str, Any] = {}
    counts = {"read": 0, "writeGuarded": 0, "blocked": 0}
    for service_name in sorted(catalog["services"]):
        service = catalog["services"][service_name]
        methods = sorted(SC.method_specs(service))
        buckets = {"read": [], "writeGuarded": [], "blocked": []}
        for method in methods:
            bucket = classify_method(service_name, method)
            key = "writeGuarded" if bucket == "write_guarded" else bucket
            buckets[key].append(method)
            counts[key] += 1
        services[service_name] = {
            "servicePolicy": service_policy_name(service_name, buckets),
            "read": buckets["read"],
            "writeGuarded": buckets["writeGuarded"],
            "blocked": buckets["blocked"],
        }
    return {
        "schema": SC.POLICY_SCHEMA,
        "generatedAt": generated_at,
        "source": source or "docs/data/aqlib-api.json + aoqi-service-content.py policy rules",
        "policyRules": {
            "readPrefixes": list(SC.READ_PREFIXES),
            "blockedWriteServices": sorted(SC.BLOCKED_WRITE_SERVICES),
            "blockedWritePattern": SC.BLOCKED_WRITE_PATTERN.pattern,
        },
        "summary": {
            "services": len(services),
            "methods": sum(counts.values()),
            "read": counts["read"],
            "writeGuarded": counts["writeGuarded"],
            "blocked": counts["blocked"],
        },
        "services": services,
    }


def diff_policy_services(current: dict[str, Any], generated: dict[str, Any]) -> dict[str, Any]:
    cur_s = current.get("services") if isinstance(current.get("services"), dict) else {}
    gen_s = generated["services"]
    added_services = sorted(set(gen_s) - set(cur_s))
    removed_services = sorted(set(cur_s) - set(gen_s))
    changed_services: list[dict[str, Any]] = []
    for name in sorted(set(gen_s) & set(cur_s)):
        a, b = cur_s.get(name) or {}, gen_s.get(name) or {}
        if a == b:
            continue
        item: dict[str, Any] = {"service": name}
        for bucket in ("read", "writeGuarded", "blocked"):
            old_m, new_m = set(a.get(bucket) or []), set(b.get(bucket) or [])
            if old_m != new_m:
                item[bucket] = {
                    "added": sorted(new_m - old_m),
                    "removed": sorted(old_m - new_m),
                }
        if a.get("servicePolicy") != b.get("servicePolicy"):
            item["servicePolicy"] = {"from": a.get("servicePolicy"), "to": b.get("servicePolicy")}
        changed_services.append(item)
    return {
        "addedServices": added_services,
        "removedServices": removed_services,
        "changedServices": changed_services,
    }


def validate_review(catalog: dict[str, Any], policy: dict[str, Any], review: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    services = review.get("services") or {}
    if not isinstance(services, dict):
        return ["复核清单 services 必须是对象"]
    missing_required = sorted(REQUIRED_REVIEW_SERVICES - set(services))
    if missing_required:
        errors.append("高风险复核清单缺少服务：" + ", ".join(missing_required))
    policy_services = policy.get("services") or {}
    for name, item in sorted(services.items()):
        if name not in policy_services:
            errors.append(f"复核清单服务不在策略中：{name}")
            continue
        if not isinstance(item, dict):
            errors.append(f"复核清单 {name} 必须是对象")
            continue
        entry = policy_services[name]
        expected_decision = entry.get("servicePolicy")
        if item.get("decision") != expected_decision:
            errors.append(f"复核清单 {name} decision={item.get('decision')} 与策略 {expected_decision} 不一致")
        expected_methods = sorted(set(entry.get("writeGuarded") or []) | set(entry.get("blocked") or []))
        actual_methods = item.get("reviewedMethods")
        if not isinstance(actual_methods, dict):
            errors.append(f"复核清单 {name} 的 reviewedMethods 必须是逐方法对象映射")
            continue
        if sorted(actual_methods) != expected_methods:
            missing = sorted(set(expected_methods) - set(actual_methods))
            extra = sorted(set(actual_methods) - set(expected_methods))
            errors.append(f"复核清单 {name} 复核方法不一致：缺少 {missing}，多出 {extra}")
        blocked_set = set(entry.get("blocked") or [])
        guarded_set = set(entry.get("writeGuarded") or [])
        read_set = set(entry.get("read") or [])
        blocked_in_policy = sorted(entry.get("blocked") or [])
        if sorted(item.get("blockedMethods") or []) != blocked_in_policy:
            errors.append(f"复核清单 {name} blockedMethods 与策略 blocked 不一致")
        if not str(item.get("note") or "").strip():
            errors.append(f"复核清单 {name} 缺少复核说明")
        for method, rec in sorted(actual_methods.items()):
            label = f"复核清单 {name}.{method}"
            if not isinstance(rec, dict):
                errors.append(f"{label} 必须是逐方法决策对象")
                continue
            expected_decision = "blocked" if method in blocked_set else "guarded"
            if rec.get("decision") != expected_decision:
                errors.append(f"{label} decision={rec.get('decision')} 与策略分类 {expected_decision} 不一致")
            if not str(rec.get("risk") or "").strip():
                errors.append(f"{label} 缺少风险类型 risk")
            if not str(rec.get("reason") or "").strip():
                errors.append(f"{label} 缺少放行/阻断理由 reason")
            rb = rec.get("readbackMethods")
            if not isinstance(rb, list) or any(not isinstance(x, str) or not x for x in rb):
                errors.append(f"{label} 的 readbackMethods 必须是字符串列表")
                continue
            bad_rb = sorted(set(rb) - read_set)
            if bad_rb:
                errors.append(f"{label} 的回读方法不在同服务只读方法中：{bad_rb}")
            if method in guarded_set and not rb:
                errors.append(f"{label} 为 writeGuarded 但未配置必填只读回读方法")
    return errors


def audit(catalog: dict[str, Any], policy: dict[str, Any], review: dict[str, Any], review_path: str = "") -> dict[str, Any]:
    generated_at = str(policy.get("generatedAt") or "")
    source = policy.get("source")
    generated = build_policy_from_catalog(catalog, generated_at, source)
    diff = diff_policy_services(policy, generated)
    coverage = SC.validate_policy_coverage(catalog, policy)
    structural_tokens = ("策略缺少服务", "策略多出目录不存在的服务", "个方法未覆盖",
                         "个策略方法不在目录中", "个方法重复归类")
    structural_errors = [e for e in coverage["errors"] if not any(tok in e for tok in structural_tokens)]
    meta_errors = []
    current_rules = policy.get("policyRules")
    if current_rules != generated["policyRules"]:
        meta_errors.append("policyRules 与脚本规则不一致")
    if policy.get("summary") != generated["summary"]:
        meta_errors.append(f"summary 与实际不一致：{policy.get('summary')} != {generated['summary']}")
    if not generated_at:
        meta_errors.append("generatedAt 为空")
    review_errors = validate_review(catalog, policy, review)
    errors = list(structural_errors) + meta_errors + review_errors
    ok = not (diff["addedServices"] or diff["removedServices"] or diff["changedServices"] or errors)
    return {
        "schema": "aoqi-service-policy-sync/1",
        "ok": ok,
        "catalogPath": os.path.abspath(SC.DEFAULT_CATALOG),
        "policyPath": os.path.abspath(DEFAULT_POLICY),
        "reviewPath": os.path.abspath(review_path) if review_path else "",
        "summary": generated["summary"],
        "drift": diff,
        "metaErrors": meta_errors,
        "structuralErrors": structural_errors,
        "reviewErrors": review_errors,
        "coverage": {k: coverage[k] for k in ("ok", "catalogServices", "catalogMethods", "policyServices", "policyMethods")},
        "reviewServiceCount": len(review.get("services") or {}),
        "reviewMethodCount": sum(len((v or {}).get("reviewedMethods") or {})
                                 for v in (review.get("services") or {}).values()),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="AQLib 服务显式策略同步与高风险复核审计")
    p.add_argument("--catalog", default=DEFAULT_CATALOG, help="AQLib 接口目录 JSON")
    p.add_argument("--policy", default=DEFAULT_POLICY, help="服务策略清单 JSON")
    p.add_argument("--review", default=DEFAULT_REVIEW, help="高风险服务逐方法复核清单 JSON")
    p.add_argument("--out", default=DEFAULT_OUT, help="审计报告 JSON（必须在仓库外）")
    p.add_argument("--apply", action="store_true", help="按目录与规则重建并写回策略清单")
    p.add_argument("--user-said", default=None, help="--apply 必填的用户确认原话")
    return p


def _ensure_outside(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(os.path.abspath(path), label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise SyncError(f"输出文件必须写到仓库外：{path}") from exc


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out = _ensure_outside(args.out)
        catalog = SC.load_catalog(args.catalog)
        policy = SC.load_policy(args.policy)
        review = load_review(args.review)
        report = audit(catalog, policy, review, args.review)
        report["policyPath"] = os.path.abspath(args.policy)
        report["catalogPath"] = os.path.abspath(args.catalog)
        if args.apply:
            if not str(args.user_said or "").strip():
                raise SyncError("--apply 必须同时提供 --user-said \"<用户确认原话>\"")
            now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
            generated = build_policy_from_catalog(catalog, now, policy.get("source"))
            WRITE_UTILS.atomic_write_json(os.path.abspath(args.policy), generated, indent=2)
            reloaded = SC.load_policy(args.policy)
            report = audit(catalog, reloaded, review, args.review)
            report["policyPath"] = os.path.abspath(args.policy)
            report["catalogPath"] = os.path.abspath(args.catalog)
            report["applied"] = True
            report["appliedAt"] = now
        report["auditedAt"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        WRITE_UTILS.atomic_write_json(out, report, indent=2)
    except (SyncError, SC.CatalogError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps({"ok": report["ok"], "out": out, "applied": bool(report.get("applied")),
                      "summary": report["summary"],
                      "addedServices": report["drift"]["addedServices"],
                      "removedServices": report["drift"]["removedServices"],
                      "changedServiceCount": len(report["drift"]["changedServices"]),
                      "reviewServiceCount": report["reviewServiceCount"],
                      "reviewMethodCount": report["reviewMethodCount"],
                      "metaErrors": report["metaErrors"], "reviewErrors": report["reviewErrors"]},
                     ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
