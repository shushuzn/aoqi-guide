#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-activity-extended.py 最近上线但原活动包装未覆盖入口的统一扩展包装。

覆盖 2026-12-31 / 2026-12-25 / 2026-12-18 最近三批上线及 allscene 全场景活动（共 35 个入口，含 1 月通行证 novemberpass 与最近但丁/星绛只读入口）：
- 免费可领取入口使用官方活动 JS 实际协议只读查询并按固定档位领取；
- 仅状态类入口只读查询；
- 年费福利、付费抽奖、商城售卖与纯展示入口只登记官方元数据，
  按仓库规则阻断自动读取和写操作，不消耗账号货币。

默认只读；写操作必须 `--apply --user-said <用户原话>`，固定奖励逐项发请求并重读状态；
结果只写仓库外 JSON。清单来源与协议见 `scripts/data/activity-extended.json`。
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
DEFAULT_MANIFEST = os.path.join(HERE, "data", "activity-extended.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity-extended.json")
SCHEMA = "aoqi-activity-extended/1"
RESULT_SCHEMA = "aoqi-activity-extended-result/1"


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_activity_extended", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


class ManifestError(ValueError):
    """活动清单结构非法。"""


def load_manifest(path: str = DEFAULT_MANIFEST) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"无法读取扩展活动清单：{path}：{exc}") from exc
    return validate_manifest(raw)


def _require_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{label} 必须是非空字符串")
    return value.strip()


def _validate_operation(raw: Any, key: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ManifestError(f"{key} 的 operation 必须是对象")
    op = {
        "id": _require_str(raw.get("id"), f"{key}.operation.id"),
        "label": _require_str(raw.get("label"), f"{key}.operation.label"),
        "cmd": _require_str(raw.get("cmd"), f"{key}.operation.cmd"),
        "base": raw.get("base") if isinstance(raw.get("base"), dict) else {},
        "map": raw.get("map") if isinstance(raw.get("map"), dict) else {},
        "ci": bool(raw.get("ci")),
        "params": [],
    }
    params = raw.get("params")
    if not isinstance(params, list):
        raise ManifestError(f"{key}.{op['id']}.params 必须是数组")
    seen = set()
    for pos, p in enumerate(params):
        if not isinstance(p, dict):
            raise ManifestError(f"{key}.{op['id']}.params[{pos}] 必须是对象")
        name = _require_str(p.get("name"), f"{key}.{op['id']}.params[{pos}].name")
        if name in seen:
            raise ManifestError(f"{key}.{op['id']} 参数重复：{name}")
        seen.add(name)
        if p.get("type") != "int":
            raise ManifestError(f"{key}.{op['id']}.{name} 只支持 int 参数")
        lo = p.get("min")
        hi = p.get("max")
        if isinstance(lo, bool) or not isinstance(lo, int) or isinstance(hi, bool) or not isinstance(hi, int) or lo > hi:
            raise ManifestError(f"{key}.{op['id']}.{name} 的 min/max 非法")
        op["params"].append({"name": name, "type": "int", "min": lo, "max": hi})
    return op


def validate_manifest(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        raise ManifestError(f"扩展活动清单 schema 不是 {SCHEMA}")
    raw_acts = raw.get("activities")
    if not isinstance(raw_acts, list) or not raw_acts:
        raise ManifestError("activities 必须是非空数组")
    acts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pos, item in enumerate(raw_acts):
        if not isinstance(item, dict):
            raise ManifestError(f"activities[{pos}] 必须是对象")
        key = _require_str(item.get("key"), f"activities[{pos}].key")
        if key in seen:
            raise ManifestError(f"活动 key 重复：{key}")
        seen.add(key)
        policy = item.get("policy")
        if policy not in ("allowed", "metadata", "blocked"):
            raise ManifestError(f"{key}.policy 非法：{policy!r}")
        protocol = item.get("protocol")
        if protocol not in ("clientsa", "xt", "metadata"):
            raise ManifestError(f"{key}.protocol 非法：{protocol!r}")
        entry = {
            "key": key,
            "title": _require_str(item.get("title"), f"{key}.title"),
            "bucket": _require_str(item.get("bucket"), f"{key}.bucket"),
            "entryFile": str(item.get("entryFile") or ""),
            "protocol": protocol,
            "policy": policy,
            "category": _require_str(item.get("category"), f"{key}.category"),
            "blockedReason": str(item.get("blockedReason") or ""),
            "operations": [],
        }
        if policy != "allowed":
            if protocol != "metadata":
                raise ManifestError(f"{key} 非 allowed 入口必须是 metadata 协议，禁止自动读取或写入")
            if not entry["blockedReason"]:
                raise ManifestError(f"{key} 必须说明 blockedReason")
            acts.append(entry)
            continue
        if protocol == "metadata":
            raise ManifestError(f"{key} 是 allowed 入口，不能使用 metadata 协议")
        if protocol == "clientsa":
            act_id = item.get("actId")
            if isinstance(act_id, bool) or not isinstance(act_id, int) or act_id <= 0:
                raise ManifestError(f"{key}.actId 必须是正整数")
            entry["actId"] = act_id
        entry["readCmd"] = _require_str(item.get("readCmd"), f"{key}.readCmd")
        payload = item.get("readPayload")
        if not isinstance(payload, dict):
            raise ManifestError(f"{key}.readPayload 必须是对象")
        entry["readPayload"] = payload
        ops_raw = item.get("operations")
        if not isinstance(ops_raw, list):
            raise ManifestError(f"{key}.operations 必须是数组")
        names = set()
        for op_raw in ops_raw:
            op = _validate_operation(op_raw, key)
            if op["id"] in names:
                raise ManifestError(f"{key} 操作重复：{op['id']}")
            names.add(op["id"])
            entry["operations"].append(op)
        acts.append(entry)
    return {
        "schema": SCHEMA,
        "generatedAt": str(raw.get("generatedAt") or ""),
        "source": str(raw.get("source") or ""),
        "scope": str(raw.get("scope") or ""),
        "activities": acts,
        "byKey": {a["key"]: a for a in acts},
    }


def select_entries(manifest: dict[str, Any], policy: str | None = None,
                   category: str | None = None) -> list[dict[str, Any]]:
    rows = manifest["activities"]
    if policy:
        rows = [x for x in rows if x["policy"] == policy]
    if category:
        rows = [x for x in rows if x["category"] == category]
    return rows


def summarize_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": entry["key"],
        "title": entry["title"],
        "bucket": entry["bucket"],
        "category": entry["category"],
        "policy": entry["policy"],
        "protocol": entry["protocol"],
        "blockedReason": entry.get("blockedReason") or "",
        "readable": entry["policy"] == "allowed",
        "operations": [{"id": op["id"], "label": op["label"]} for op in entry.get("operations", [])],
    }


def parse_params(op: dict[str, Any], raw_params: list[str]) -> dict[str, int]:
    values: dict[str, int] = {}
    for raw in raw_params:
        if "=" not in raw:
            raise ValueError(f"非法 --param：{raw}（应为 key=int）")
        name, val_raw = raw.split("=", 1)
        name = name.strip()
        if not name:
            raise ValueError(f"非法 --param：{raw}")
        try:
            val = int(val_raw)
        except ValueError as exc:
            raise ValueError(f"参数 {name} 不是整数：{val_raw}") from exc
        values[name] = val
    specs = {p["name"]: p for p in op["params"]}
    unknown = sorted(set(values) - set(specs))
    if unknown:
        raise ValueError(f"操作 {op['id']} 不接受参数：{', '.join(unknown)}")
    for name, spec in specs.items():
        if name not in values:
            raise ValueError(f"操作 {op['id']} 缺少参数：{name}")
        val = values[name]
        if val < spec["min"] or val > spec["max"]:
            raise ValueError(f"参数 {name}={val} 超出范围 {spec['min']}..{spec['max']}")
    return values


def build_payload(op: dict[str, Any], values: dict[str, int]) -> dict[str, Any]:
    payload = dict(op.get("base") or {})
    mapping = op.get("map") or {}
    for name, val in values.items():
        payload[mapping.get(name, name)] = int(val)
    return payload


def build_read_js(entry: dict[str, Any], wait_ms: int = 8000) -> str:
    cfg = {
        "cmd": entry["readCmd"],
        "payload": entry.get("readPayload") or {},
        "waitMs": max(1000, min(30000, int(wait_ms))),
    }
    return r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, cmd: cfg.cmd, response: null, error: null, readAt: new Date().toISOString()};
  try {
    const sock = A && A.SocketClient && A.SocketClient.instance;
    if (!sock || !A.ExtMap || typeof A.ExtMap.getExtNameFromCmd !== 'function') {
      throw new Error('SocketClient 未就绪');
    }
    out.response = await new Promise((resolve) => {
      let done = false;
      const on = (e) => finish((e && e.params) ? e.params : (e || {}));
      const finish = (v) => {
        if (done) return;
        done = true;
        try { sock.removeEventListener(cfg.cmd, on); } catch (err) {}
        clearTimeout(t);
        resolve(v);
      };
      const t = setTimeout(() => finish({__timeout: true}), cfg.waitMs);
      try {
        sock.addEventListener(cfg.cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cfg.cmd), cfg.cmd, cfg.payload);
      } catch (err) {
        finish({__error: (err && err.message) || String(err)});
      }
    });
    out.ok = !!(out.response && !out.response.__timeout && !out.response.__error
      && (out.response.r == null || Number(out.response.r) === 1));
    if (!out.ok) out.error = out.response && (out.response.__timeout ? 'response_timeout'
      : (out.response.__error || ('r=' + out.response.r)));
  } catch (err) {
    out.error = (err && err.message) || String(err);
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))).strip()


def build_apply_js(entry: dict[str, Any], op: dict[str, Any], payload: dict[str, Any],
                   wait_ms: int = 8000) -> str:
    cfg = {
        "readCmd": entry["readCmd"],
        "readPayload": entry.get("readPayload") or {},
        "cmd": op["cmd"],
        "payload": payload,
        "ci": bool(op.get("ci")),
        "waitMs": max(1000, min(30000, int(wait_ms))),
    }
    return r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const out = {ok: false, before: null, response: null, after: null, error: null, ciUsed: null};
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!sock || !A.ExtMap || typeof A.ExtMap.getExtNameFromCmd !== 'function') {
    out.error = 'SocketClient 未就绪';
    return out;
  }
  const xt = (cmd, payload) => new Promise((resolve) => {
    let done = false;
    const on = (e) => finish((e && e.params) ? e.params : (e || {}));
    const finish = (v) => {
      if (done) return;
      done = true;
      try { sock.removeEventListener(cmd, on); } catch (err) {}
      clearTimeout(t);
      resolve(v);
    };
    const t = setTimeout(() => finish({__timeout: true}), cfg.waitMs);
    try {
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    } catch (err) {
      finish({__error: (err && err.message) || String(err)});
    }
  });
  try {
    out.before = await xt(cfg.readCmd, cfg.readPayload);
    if (out.before && (out.before.__timeout || out.before.__error)) {
      throw new Error('写前状态读取失败');
    }
    let payload = Object.assign({}, cfg.payload);
    if (cfg.ci) {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
        throw new Error('ActUtil.getNewChangeSetId 不可用');
      }
      payload.ci = A.ActUtil.getNewChangeSetId();
      out.ciUsed = payload.ci;
    }
    out.response = await xt(cfg.cmd, payload);
    out.after = await xt(cfg.readCmd, cfg.readPayload);
    const resp = out.response || {};
    const nonfatalDollar = typeof resp.$ === 'string' && resp.$.indexOf('3-') === 0;
    out.ok = !resp.__timeout && !resp.__error && (resp.r == null || Number(resp.r) === 1 || nonfatalDollar);
    if (!out.ok) out.error = resp.__timeout ? 'response_timeout'
      : (resp.__error || ('r=' + resp.r + (resp.$ != null ? ' $=' + resp.$ : '')));
  } catch (err) {
    out.error = (err && err.message) || String(err);
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))).strip()


def verify_apply_result(entry: dict[str, Any], op: dict[str, Any], before: Any, result: Any) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(result, dict):
        return {"ok": False, "verifiedByReadback": False, "errors": ["执行结果不是对象"]}
    resp = result.get("response")
    status = WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=False)
    if not status.get("ok"):
        errors.append("写回包失败：" + WRITE_UTILS.write_resp_error_text(resp, status))
    after = result.get("after")
    if not isinstance(after, dict) or after.get("__timeout") or after.get("__error"):
        errors.append("写后状态回读失败")
    before_obj = result.get("before")
    changed = before_obj != after if isinstance(before_obj, dict) and isinstance(after, dict) else False
    if status.get("ok") and not changed:
        errors.append("写后状态未发生变化，需人工复核是否已提前领取或请求被忽略")
    return {
        "ok": not errors,
        "verifiedByReadback": bool(status.get("ok") and changed and not errors),
        "stateChanged": bool(changed),
        "writeStatus": status,
        "errors": errors,
    }


def ensure_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def make_client(args):
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_activity_extended", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def cmd_info(args, manifest: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entry = manifest["byKey"].get(args.activity)
    if entry is None:
        raise SystemExit(f"未知活动：{args.activity}")
    base = {
        "schema": RESULT_SCHEMA, "op": "info", "collectedAt": _now(),
        "activity": summarize_entry(entry),
    }
    if entry["policy"] != "allowed":
        base.update({
            "ok": True, "skipped": True, "networkCalled": False,
            "reason": entry["blockedReason"] or "按策略仅登记元数据",
        })
        return 0, base
    client = make_client(args)
    with client:
        snapshot = client.eval(build_read_js(entry, args.wait_ms))
    base.update({
        "ok": bool(snapshot.get("ok")), "skipped": False, "networkCalled": True,
        "cmd": entry["readCmd"], "snapshot": snapshot,
    })
    return (0 if base["ok"] else 1), base


def cmd_apply(args, manifest: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entry = manifest["byKey"].get(args.activity)
    if entry is None:
        raise SystemExit(f"未知活动：{args.activity}")
    if entry["policy"] != "allowed":
        raise SystemExit(f"活动 {entry['key']} 被策略阻断：{entry.get('blockedReason') or '禁止自动操作'}")
    op = next((x for x in entry["operations"] if x["id"] == args.action), None)
    if op is None:
        available = ", ".join(x["id"] for x in entry["operations"]) or "无"
        raise SystemExit(f"活动 {entry['key']} 不支持操作 {args.action}（可用：{available}）")
    values = parse_params(op, args.param)
    payload = build_payload(op, values)
    base = {
        "schema": RESULT_SCHEMA, "op": "apply", "collectedAt": _now(),
        "activity": summarize_entry(entry),
        "action": {"id": op["id"], "label": op["label"], "params": values, "payload": payload},
        "userSaid": args.user_said,
    }
    if not args.apply:
        base.update({"ok": True, "preview": True, "applied": False, "writeSent": False,
                     "message": "仅预览；写操作需显式 --apply --user-said"})
        return 0, base
    if not str(args.user_said or "").strip():
        raise SystemExit("写操作必须提供 --user-said 用户确认原话")
    client = make_client(args)
    with client:
        result = client.eval(build_apply_js(entry, op, payload, args.wait_ms))
    verdict = verify_apply_result(entry, op, result.get("before") if isinstance(result, dict) else None, result)
    base.update({
        "ok": verdict["ok"], "preview": False, "applied": True, "writeSent": True,
        "result": result, "verification": verdict,
    })
    return (0 if verdict["ok"] else 1), base


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="奥奇传说最近上线未包装活动统一扩展包装（默认只读）")
    parser.add_argument("--op", choices=["list", "info", "apply"], default="list")
    parser.add_argument("--activity", default=None, help="活动键（--op info/apply 必填）")
    parser.add_argument("--action", default=None, help="操作 id（--op apply 必填）")
    parser.add_argument("--param", action="append", default=[], help="操作参数，格式 key=int，可重复")
    parser.add_argument("--apply", action="store_true", help="显式执行写操作（需同时提供 --user-said）")
    parser.add_argument("--user-said", default=None, help="用户确认原话（写操作必填）")
    parser.add_argument("--policy", choices=["allowed", "metadata", "blocked"], default=None, help="列表按策略筛选")
    parser.add_argument("--category", default=None, help="列表按类别筛选")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST, help="扩展活动清单 JSON")
    parser.add_argument("--cdp", default=None, help="已登录 H5 浏览器 CDP 地址（默认复用 127.0.0.1:9333）")
    parser.add_argument("--headless", action="store_true", help="复用共享无头登录会话")
    parser.add_argument("--chromium", default=None, help="配合 --headless 指定 Chromium 可执行文件")
    parser.add_argument("--wait-ms", type=int, default=8000, help="单次请求等待毫秒（1000-30000）")
    parser.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON 路径（必须在仓库外）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1000 or args.wait_ms > 30000:
        raise SystemExit("--wait-ms 必须在 1000..30000")
    try:
        out_path = ensure_outside_repo(os.path.abspath(args.out))
        manifest = load_manifest(args.manifest)
    except (ValueError, ManifestError) as exc:
        raise SystemExit(str(exc)) from exc
    if args.op == "list":
        rows = [summarize_entry(x) for x in select_entries(manifest, args.policy, args.category)]
        result = {
            "schema": RESULT_SCHEMA, "op": "list", "collectedAt": _now(),
            "ok": True, "count": len(rows), "activities": rows,
            "policyCounts": {
                policy: sum(1 for x in manifest["activities"] if x["policy"] == policy)
                for policy in ("allowed", "metadata", "blocked")
            },
        }
        WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
        print(json.dumps({"ok": True, "out": out_path, "count": len(rows),
                          "policyCounts": result["policyCounts"], "activities": [
                              {"key": x["key"], "title": x["title"], "policy": x["policy"],
                               "operations": [op["id"] for op in x["operations"]]} for x in rows]},
                         ensure_ascii=False))
        return 0
    if not args.activity:
        raise SystemExit("--op info/apply 必须提供 --activity")
    if args.op == "info":
        code, result = cmd_info(args, manifest)
    else:
        if not args.action:
            raise SystemExit("--op apply 必须提供 --action")
        code, result = cmd_apply(args, manifest)
    result["out"] = out_path
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    print(json.dumps({"ok": result.get("ok"), "out": out_path, "activity": args.activity,
                      "op": args.op, "skipped": result.get("skipped"),
                      "reason": result.get("reason"), "error": result.get("error")},
                     ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
