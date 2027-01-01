#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-service-content.py 未引用 AQLib 服务的统一接入包装。

以 `docs/data/aqlib-api.json` 为单一接口目录，为仓库原先未直接引用的账号相关服务
（礼包/道具、农场/钓鱼/鲜花、骑宠/租宠、商城/付费/年费、资料/称号/管家、龙魂等）
提供统一的标准调用入口：
- `list`/`describe`：离线查看服务、方法参数、属性与脚本引用覆盖；
- `call`：只读方法可直接调用；写方法必须 `--apply --user-said --task <契约>`，
  必须提供只读 `--verify-method` 并在写前/写后回读；
- 年费、充值、商城购买、改名/安全等高风险写方法按账号规则直接阻断；
- 支持 `--await-callback` 以回调最后一个参数方式调用回调式客户端方法；
- 结果只写仓库外 JSON，不发送绕过本包装的临时写请求。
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
DEFAULT_CATALOG = os.path.join(REPO, "docs", "data", "aqlib-api.json")
DEFAULT_POLICY = os.path.join(HERE, "data", "aqlib-service-policies.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-service-content.json")
SCHEMA = "aoqi-service-content/1"
POLICY_SCHEMA = "aoqi-aqlib-service-policies/1"
READ_PREFIXES = ("get", "has", "is", "list", "find", "check", "validate", "can", "query", "calc", "compute")
BLOCKED_WRITE_SERVICES = {
    "WebChargeService", "YearPay", "GoodsService", "WealthManagerService",
    "BuyMaterialService", "BuyOtherClothService", "SecondPasswordService",
    "UserNameManager", "AntiAddictionService", "LoginService",
}
BLOCKED_WRITE_PATTERN = re.compile(
    r"(charge|pay|buy|exchange|recharge|vip|nickname|rename|password|delete|remove|sell|release|abandon|reset)",
    re.I,
)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_service_content", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


class CatalogError(ValueError):
    """接口目录或参数非法。"""


def load_catalog(path: str = DEFAULT_CATALOG) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f"无法读取 AQLib 接口目录：{path}：{exc}") from exc
    services = raw.get("services")
    if not isinstance(services, dict) or not services:
        raise CatalogError("AQLib 接口目录缺少 services")
    return raw


def method_specs(service: dict[str, Any]) -> dict[str, dict[str, Any]]:
    methods = service.get("methods")
    if not isinstance(methods, dict):
        return {}
    return {k: v for k, v in methods.items() if isinstance(v, dict)}


def param_counts(spec: dict[str, Any]) -> tuple[int, int]:
    params = spec.get("params")
    if not isinstance(params, list):
        return 0, 0
    required = sum(1 for p in params if isinstance(p, str) and "=" not in p)
    return required, len(params)


def is_read_method(method: str) -> bool:
    return any(method.startswith(prefix) for prefix in READ_PREFIXES)


def load_policy(path: str = DEFAULT_POLICY) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f"无法读取 AQLib 服务策略清单：{path}：{exc}") from exc
    if raw.get("schema") != POLICY_SCHEMA or not isinstance(raw.get("services"), dict):
        raise CatalogError("AQLib 服务策略清单格式不匹配")
    return raw


def validate_policy_coverage(catalog: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """校验每个目录服务、每个方法恰好落入一个显式策略，且与目录完全一致。"""
    errors: list[str] = []
    catalog_services = catalog.get("services", {})
    policy_services = policy.get("services", {})
    missing_services = sorted(set(catalog_services) - set(policy_services))
    extra_services = sorted(set(policy_services) - set(catalog_services))
    uncovered: list[str] = []
    unknown: list[str] = []
    duplicated: list[str] = []
    total_methods = 0
    for service_name in sorted(catalog_services):
        methods = sorted(method_specs(catalog_services[service_name]))
        total_methods += len(methods)
        entry = policy_services.get(service_name)
        if not isinstance(entry, dict):
            continue
        buckets = {k: entry.get(k, []) for k in ("read", "writeGuarded", "blocked")}
        seen: dict[str, str] = {}
        for bucket, names in buckets.items():
            if not isinstance(names, list):
                errors.append(f"{service_name}.{bucket} 不是数组")
                continue
            for method in names:
                if method in seen:
                    duplicated.append(f"{service_name}.{method}（{seen[method]}/{bucket}）")
                seen[method] = bucket
        for method in methods:
            if method not in seen:
                uncovered.append(f"{service_name}.{method}")
                continue
            if seen[method] == "read" and not is_read_method(method):
                errors.append(f"{service_name}.{method} 标记 read 但不符合只读前缀")
            elif seen[method] == "write_guarded" and is_read_method(method):
                errors.append(f"{service_name}.{method} 是只读方法却标记 write_guarded")
            bucket = seen[method]
            if bucket == "blocked" and method in buckets["read"]:
                errors.append(f"{service_name}.{method} 同时标记 blocked/read")
        for method in seen:
            if method not in methods:
                unknown.append(f"{service_name}.{method}")
    rules = policy.get("policyRules")
    if not isinstance(rules, dict):
        errors.append("策略清单缺少 policyRules 对象")
    else:
        if sorted(rules.get("readPrefixes") or []) != sorted(READ_PREFIXES):
            errors.append("policyRules.readPrefixes 与脚本 READ_PREFIXES 不一致")
        if sorted(rules.get("blockedWriteServices") or []) != sorted(BLOCKED_WRITE_SERVICES):
            errors.append("policyRules.blockedWriteServices 与脚本 BLOCKED_WRITE_SERVICES 不一致")
        if str(rules.get("blockedWritePattern") or "") != BLOCKED_WRITE_PATTERN.pattern:
            errors.append("policyRules.blockedWritePattern 与脚本 BLOCKED_WRITE_PATTERN 不一致")
    counts = {"read": 0, "writeGuarded": 0, "blocked": 0}
    for entry in policy_services.values():
        if not isinstance(entry, dict):
            continue
        for bucket in counts:
            names = entry.get(bucket)
            if isinstance(names, list):
                counts[bucket] += len(names)
    summary = policy.get("summary")
    if not isinstance(summary, dict):
        errors.append("策略清单缺少 summary 对象")
    else:
        expected_summary = {"services": len(policy_services), "methods": sum(counts.values()), **counts}
        for field, expected in expected_summary.items():
            if summary.get(field) != expected:
                errors.append(f"summary.{field}={summary.get(field)} 与实际 {expected} 不一致")
    if missing_services:
        errors.append("策略缺少服务：" + ", ".join(missing_services))
    if extra_services:
        errors.append("策略多出目录不存在的服务：" + ", ".join(extra_services))
    if uncovered:
        errors.append(f"有 {len(uncovered)} 个方法未覆盖")
    if unknown:
        errors.append(f"有 {len(unknown)} 个策略方法不在目录中")
    if duplicated:
        errors.append(f"有 {len(duplicated)} 个方法重复归类")
    return {
        "ok": not errors,
        "errors": errors,
        "catalogServices": len(catalog_services),
        "catalogMethods": total_methods,
        "policyServices": len(policy_services),
        "policyMethods": sum(len(v.get(k, [])) for v in policy_services.values() if isinstance(v, dict)
                             for k in ("read", "writeGuarded", "blocked")),
        "uncovered": uncovered,
        "unknown": unknown,
        "duplicated": duplicated,
    }


def method_policy(policy: dict[str, Any], service: str, method: str) -> str:
    entry = policy.get("services", {}).get(service)
    if not isinstance(entry, dict):
        raise CatalogError(f"服务 {service} 缺少显式策略")
    buckets = {"read": entry.get("read", []), "write_guarded": entry.get("writeGuarded", []),
               "blocked": entry.get("blocked", [])}
    hits = [name for name, names in buckets.items() if method in names]
    if len(hits) != 1:
        raise CatalogError(f"服务 {service}.{method} 的策略归类缺失或冲突：{hits}")
    return hits[0]


def script_reference_services(scripts_dir: str | None = None) -> set[str]:
    directory = scripts_dir or HERE
    text = ""
    try:
        for name in os.listdir(directory):
            if not name.endswith(".py") or name in {os.path.basename(__file__), "aoqi-service-policy-sync.py"}:
                continue
            with open(os.path.join(directory, name), encoding="utf-8", errors="ignore") as f:
                text += f.read() + "\n"
    except OSError:
        return set()
    return {token for token in re.findall(r"\b[A-Z][A-Za-z0-9]+Service\b|\bYearPay\b", text)}


def list_services(catalog: dict[str, Any], *, filter_text: str | None = None,
                  unreferenced: bool = False, policy: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    referenced = script_reference_services()
    policy = policy or load_policy()
    rows = []
    needle = (filter_text or "").lower()
    for name, service in sorted(catalog["services"].items()):
        if not isinstance(service, dict):
            continue
        methods = method_specs(service)
        if unreferenced and name in referenced:
            continue
        if needle and needle not in name.lower() and not any(needle in m.lower() for m in methods):
            continue
        props = service.get("properties") if isinstance(service.get("properties"), dict) else {}
        pentry = policy["services"].get(name, {})
        buckets = [set(pentry.get(k, [])) for k in ("read", "writeGuarded", "blocked")]
        covered = {m for m in methods if sum(1 for b in buckets if m in b) == 1}
        rows.append({
            "service": name,
            "referencedInScripts": name in referenced,
            "methodCount": len(methods),
            "propertyCount": len(props),
            "servicePolicy": pentry.get("servicePolicy"),
            "policyCovered": len(covered) == len(methods),
            "policyCounts": {k: len(b) for k, b in zip(("read", "writeGuarded", "blocked"), buckets)},
            "methods": sorted(methods),
        })
    return rows


def describe_service(catalog: dict[str, Any], service_name: str,
                     method_name: str | None = None, *,
                     policy: dict[str, Any] | None = None) -> dict[str, Any]:
    service = catalog["services"].get(service_name)
    if not isinstance(service, dict):
        raise CatalogError(f"未知服务：{service_name}")
    policy = policy or load_policy()
    methods = method_specs(service)
    props = service.get("properties") if isinstance(service.get("properties"), dict) else {}
    pentry = policy["services"].get(service_name, {})
    if method_name:
        if method_name not in methods:
            raise CatalogError(f"服务 {service_name} 没有方法 {method_name}")
        spec = methods[method_name]
        required, maximum = param_counts(spec)
        return {
            "service": service_name, "method": method_name, "params": spec.get("params") or [],
            "requiredParams": required, "maxParams": maximum,
            "readOnlyByPrefix": is_read_method(method_name),
            "policy": method_policy(policy, service_name, method_name),
            "servicePolicy": pentry.get("servicePolicy"),
        }
    return {
        "service": service_name,
        "servicePolicy": pentry.get("servicePolicy"),
        "methods": {name: {"params": spec.get("params") or [],
                           "policy": method_policy(policy, service_name, name)}
                    for name, spec in sorted(methods.items())},
        "properties": props,
    }


def validate_call_args(spec: dict[str, Any], raw_args: Any, *, service: str, method: str) -> list[Any]:
    if raw_args is None:
        args = []
    elif isinstance(raw_args, list):
        args = raw_args
    else:
        raise CatalogError("--args 必须是 JSON 数组")
    required, maximum = param_counts(spec)
    if len(args) < required or len(args) > maximum:
        raise CatalogError(
            f"{service}.{method} 参数个数需在 {required}..{maximum}，实际 {len(args)}；原始参数：{spec.get('params')}"
        )
    return args


def policy_block_reason(service: str, method: str, policy: dict[str, Any] | None = None) -> str | None:
    if policy is not None:
        if method_policy(policy, service, method) == "blocked":
            return f"方法 {service}.{method} 在显式策略清单中标记为 blocked（年费/付费/名称/安全等受保护写），禁止通用调用"
        return None
    if service in BLOCKED_WRITE_SERVICES:
        return f"服务 {service} 属于年费/付费/安全高风险入口，按规则只允许离线查看，禁止通用写调用"
    if BLOCKED_WRITE_PATTERN.search(method):
        return f"方法 {service}.{method} 命中付费/名称/安全等受保护写模式，禁止通用写调用"
    return None


def validate_task_file(path: str | None) -> str:
    if not path:
        raise ValueError("写方法必须提供 --task 操作契约 JSON")
    task_path = os.path.abspath(path)
    if not os.path.isfile(task_path):
        raise ValueError(f"操作契约不存在：{task_path}")
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "aoqi-op-guard.py"), "check", "--task", task_path],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise ValueError("操作契约未通过门禁：" + ((proc.stdout or proc.stderr).strip()))
    return task_path


def build_call_js(service: str, method: str, args: list[Any], *, await_callback: bool,
                  verify_method: str | None, verify_args: list[Any], wait_ms: int) -> str:
    cfg = {
        "service": service, "method": method, "args": args, "awaitCallback": bool(await_callback),
        "verifyMethod": verify_method, "verifyArgs": verify_args,
        "waitMs": max(1000, min(60000, int(wait_ms))),
    }
    return r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const out = {ok: false, service: cfg.service, method: cfg.method, result: null,
               before: null, after: null, callback: false, error: null};
  const safe = (value, depth = 0) => {
    if (depth > 5) return '[depth-limit]';
    if (value === null || value === undefined) return value === undefined ? null : null;
    const t = typeof value;
    if (t === 'string' || t === 'number' || t === 'boolean') return value;
    if (t === 'function') return '[function]';
    if (Array.isArray(value)) return value.slice(0, 200).map((v) => safe(v, depth + 1));
    if (t === 'object') {
      const row = {};
      let count = 0;
      for (const key of Object.keys(value)) {
        if (count++ >= 100) break;
        try { row[key] = safe(value[key], depth + 1); } catch (err) { row[key] = '[unreadable]'; }
      }
      return row;
    }
    return String(value);
  };
  try {
    if (!A || !SC || typeof SC.getService !== 'function') throw new Error('ServiceContainer 未就绪');
    const svc = SC.getService(cfg.service);
    if (!svc) throw new Error('服务不存在或尚未初始化：' + cfg.service);
    const invoke = (method, args, awaitCallback) => new Promise((resolve, reject) => {
      if (typeof svc[method] !== 'function') {
        reject(new Error('方法不存在：' + cfg.service + '.' + method));
        return;
      }
      if (!awaitCallback) {
        try { Promise.resolve(svc[method].apply(svc, args)).then(resolve, reject); }
        catch (err) { reject(err); }
        return;
      }
      let done = false;
      const callback = (...cbArgs) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        resolve(cbArgs.length <= 1 ? cbArgs[0] : cbArgs);
      };
      const timer = setTimeout(() => {
        if (done) return;
        done = true;
        reject(new Error('callback timeout'));
      }, cfg.waitMs);
      try {
        const maybe = svc[method].apply(svc, args.concat([callback]));
        if (maybe && typeof maybe.then === 'function') {
          maybe.then((v) => { if (!done) { done = true; clearTimeout(timer); resolve(v); } }, reject);
        }
      } catch (err) {
        if (!done) { done = true; clearTimeout(timer); reject(err); }
      }
    });
    if (cfg.verifyMethod) out.before = safe(await invoke(cfg.verifyMethod, cfg.verifyArgs, false));
    out.callback = !!cfg.awaitCallback;
    out.result = safe(await invoke(cfg.method, cfg.args, cfg.awaitCallback));
    if (cfg.verifyMethod) out.after = safe(await invoke(cfg.verifyMethod, cfg.verifyArgs, false));
    out.ok = true;
  } catch (err) {
    out.error = (err && err.message) || String(err);
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))).strip()


def verify_write_call(before: Any, after: Any) -> dict[str, Any]:
    changed = before != after
    return {
        "verifiedByReadback": bool(changed),
        "stateChanged": bool(changed),
        "warning": "" if changed else "写后回读状态未变化，需人工只读复核",
    }


def ensure_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def make_client(args):
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_service_content", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_json_list(text: str | None, label: str) -> list[Any]:
    if text is None:
        return []
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CatalogError(f"{label} 不是合法 JSON：{exc}") from exc
    if not isinstance(value, list):
        raise CatalogError(f"{label} 必须是 JSON 数组")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="奥奇传说未引用 AQLib 服务统一接入包装")
    parser.add_argument("--op", choices=["list", "describe", "call"], required=True)
    parser.add_argument("--service", default=None, help="服务名（describe/call 必填）")
    parser.add_argument("--method", default=None, help="方法名（call 必填，describe 可选）")
    parser.add_argument("--filter", default=None, help="list 过滤关键词")
    parser.add_argument("--unreferenced", action="store_true", help="list 只显示脚本未出现的服务")
    parser.add_argument("--args", dest="args_json", default=None, help="调用参数 JSON 数组")
    parser.add_argument("--await-callback", action="store_true", help="把回调函数追加为最后一个参数")
    parser.add_argument("--apply", action="store_true", help="显式执行写方法")
    parser.add_argument("--user-said", default=None, help="用户确认原话（写方法必填）")
    parser.add_argument("--task", default=None, help="操作契约 JSON 路径（写方法必填）")
    parser.add_argument("--verify-method", default=None, help="写方法写前/写后回读的只读方法")
    parser.add_argument("--verify-args", dest="verify_args_json", default=None, help="回读方法参数 JSON 数组，默认 []")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG, help="AQLib 接口目录 JSON")
    parser.add_argument("--policy", default=DEFAULT_POLICY, help="AQLib 服务显式策略清单 JSON")
    parser.add_argument("--cdp", default=None, help="已登录 H5 浏览器 CDP 地址")
    parser.add_argument("--headless", action="store_true", help="复用共享无头登录会话")
    parser.add_argument("--chromium", default=None, help="配合 --headless 指定 Chromium 可执行文件")
    parser.add_argument("--wait-ms", type=int, default=8000, help="单次调用等待毫秒（1000-60000）")
    parser.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON 路径（必须在仓库外）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1000 or args.wait_ms > 60000:
        raise SystemExit("--wait-ms 必须在 1000..60000")
    try:
        out_path = ensure_outside_repo(os.path.abspath(args.out))
        catalog = load_catalog(args.catalog)
        policy = load_policy(args.policy)
        coverage = validate_policy_coverage(catalog, policy)
        if not coverage["ok"]:
            raise CatalogError("AQLib 服务策略校验失败：" + "；".join(coverage["errors"]))
    except (ValueError, CatalogError) as exc:
        raise SystemExit(str(exc)) from exc
    if args.op == "list":
        rows = list_services(catalog, filter_text=args.filter, unreferenced=args.unreferenced, policy=policy)
        result = {"schema": SCHEMA, "op": "list", "collectedAt": _now(), "ok": True,
                  "count": len(rows), "policySchema": policy["schema"], "coverage": coverage,
                  "services": rows}
        WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
        print(json.dumps({"ok": True, "out": out_path, "count": len(rows),
                          "coverage": {k: coverage[k] for k in
                                       ("ok", "catalogServices", "catalogMethods", "policyServices",
                                        "policyMethods")},
                          "services": [{"service": x["service"], "referenced": x["referencedInScripts"],
                                        "methodCount": x["methodCount"],
                                        "servicePolicy": x["servicePolicy"]} for x in rows]}, ensure_ascii=False))
        return 0
    if not args.service:
        raise SystemExit(f"--op {args.op} 必须提供 --service")
    try:
        if args.op == "describe":
            described = describe_service(catalog, args.service, args.method, policy=policy)
            result = {"schema": SCHEMA, "op": "describe", "collectedAt": _now(), "ok": True, **described}
            WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
            print(json.dumps({"ok": True, "out": out_path, "service": args.service, "method": args.method,
                              "policy": described.get("policy")}, ensure_ascii=False))
            return 0
        if not args.method:
            raise CatalogError("--op call 必须提供 --method")
        described = describe_service(catalog, args.service, args.method, policy=policy)
        spec = method_specs(catalog["services"][args.service])[args.method]
        raw_args = parse_json_list(args.args_json, "--args")
        call_args = validate_call_args(spec, raw_args, service=args.service, method=args.method)
        mode = method_policy(policy, args.service, args.method)
        read_only = mode == "read"
        verify_method = args.verify_method
        if not read_only:
            if not args.apply:
                raise CatalogError("写方法必须显式 --apply")
            if not str(args.user_said or "").strip():
                raise CatalogError("写方法必须提供 --user-said 用户确认原话")
            blocked = policy_block_reason(args.service, args.method, policy=policy)
            if blocked:
                raise CatalogError(blocked)
            validate_task_file(args.task)
            if not verify_method:
                raise CatalogError("写方法必须提供只读 --verify-method 做写前/写后回读")
            if verify_method not in method_specs(catalog["services"][args.service]):
                raise CatalogError(f"回读方法不存在：{verify_method}")
            if not is_read_method(verify_method):
                raise CatalogError("--verify-method 必须是只读方法")
        elif verify_method:
            raise CatalogError("只读调用不需要 --verify-method")
        verify_args = parse_json_list(args.verify_args_json, "--verify-args")
        if verify_method:
            v_spec = method_specs(catalog["services"][args.service])[verify_method]
            verify_args = validate_call_args(v_spec, verify_args, service=args.service, method=verify_method)
        js = build_call_js(args.service, args.method, call_args, await_callback=args.await_callback,
                           verify_method=verify_method, verify_args=verify_args, wait_ms=args.wait_ms)
        client = make_client(args)
        with client:
            snapshot = client.eval(js)
        result = {
            "schema": SCHEMA, "op": "call", "collectedAt": _now(),
            "service": args.service, "method": args.method, "args": call_args,
            "readOnly": read_only, "published": bool(described),
            "awaitCallback": bool(args.await_callback), "userSaid": args.user_said,
            "ok": bool(snapshot.get("ok")), "snapshot": snapshot,
        }
        if not read_only:
            result["verification"] = verify_write_call(snapshot.get("before"), snapshot.get("after"))
            if result["verification"]["verifiedByReadback"] is False:
                result["warning"] = result["verification"]["warning"]
        result["out"] = out_path
        WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
        print(json.dumps({"ok": result["ok"], "out": out_path, "service": args.service,
                          "method": args.method, "readOnly": read_only,
                          "error": snapshot.get("error"), "verification": result.get("verification")},
                         ensure_ascii=False))
        return 0 if result["ok"] else 1
    except (CatalogError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    sys.exit(main())
