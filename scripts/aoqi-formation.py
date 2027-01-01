#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阵型方案管理接口包装（PJXExtension FormationClient）。

协议来源：
- `PJXExtension` `2_2_10` `{}`：读取全部阵型与方案（`fis.cfid` 当前阵型、`fis.fl` 常规阵型列表、
  `plan17.cpid` 当前方案与 `plan17.fl` 多方案列表；条目字段 `id/lv/ps/ct/hs/hr/pcs/tsd/p/n/addpi`）；
- `PJXExtension` `2_2_11 {id, p}`：切换当前使用的阵型方案；
- `PJXExtension` `2_2_19 {id, p, n}`：重命名阵型方案；失败 `r=104` 表示名字含敏感文字。

功能：
- `--op list`（默认）：只读列出当前阵型、全部阵型方案（含名称、等级、9 槽 `ps`、是否当前使用）；
- `--op switch`：按 `--formation-id` 与可选 `--plan` 切换当前阵型方案；默认只读预览，
  `--apply --user-said <用户原话>` 才发送 `2_2_11`，写前重读、写后回读当前阵型/当前方案校验；
- `--op rename`：按 `--formation-id`、可选 `--plan` 与 `--name` 重命名方案；默认只读预览，
  `--apply --user-said <用户原话>` 才发送 `2_2_19`，写前重读、写后回读名称校验；
- 只封装阵型方案的读取、切换与改名，不发送改阵/上阵/升级/学习阵型等其它写命令；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_formation", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-formation.json")

EXT_NAME = "PJXExtension"
CMD_LOAD = "2_2_10"
CMD_SWITCH = "2_2_11"
CMD_RENAME = "2_2_19"
COMMANDS = {"list": CMD_LOAD, "switch": CMD_SWITCH, "rename": CMD_RENAME}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_formation", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_read_js(wait_ms: int = 8000) -> str:
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = '{CMD_LOAD}';
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => finish((e && e.params) ? e.params : (e || {{}}));
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1000, int(wait_ms))});
  try {{
    sock.addEventListener(cmd, on);
    sock.sendXtMessage('{EXT_NAME}', cmd, {{}});
  }} catch (err) {{
    finish({{ __error: String((err && err.message) || err) }});
  }}
}}))()"""


def build_write_js(cmd: str, payload: dict[str, Any], wait_ms: int = 8000) -> str:
    cfg = {"ext": EXT_NAME, "cmd": cmd, "payload": payload, "waitMs": max(1000, int(wait_ms))}
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(cfg.ext, cfg.cmd, cfg.payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def _as_int(value: Any, default: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except Exception:
        return default


def _parse_entry(entry: dict[str, Any], source: str, group_key: int | None) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    fid = _as_int(entry.get("id"))
    if fid is None:
        return None
    plan = _as_int(entry.get("p"), 0)
    if plan is None:
        plan = 0
    return {
        "formationId": fid,
        "plan": plan,
        "name": str(entry.get("n") or ""),
        "level": _as_int(entry.get("lv"), 0) or 0,
        "ps": str(entry.get("ps") or ""),
        "source": source,
        "groupKey": group_key,
        "coolTime": entry.get("ct"),
        "heroSkill": entry.get("hs"),
        "psychicsSkill": entry.get("pcs"),
        "affix": entry.get("addpi"),
        "current": False,
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"阵型查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("阵型查询 2_2_10 超时")
    if raw.get("__error"):
        raise RuntimeError(f"阵型查询 2_2_10 失败：{raw['__error']}")
    if raw.get("$") is not None and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"阵型查询 2_2_10 服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"阵型查询 2_2_10 返回失败：r={raw.get('r')}")
    fis = raw.get("fis")
    if not isinstance(fis, dict) or not isinstance(fis.get("fl"), list):
        raise RuntimeError(f"阵型查询缺少 fis.fl：{raw!r}")
    current_id = _as_int(fis.get("cfid"))
    if current_id is None:
        raise RuntimeError("阵型查询缺少 fis.cfid")
    groups: dict[int, dict[str, Any]] = {}
    for key in sorted(raw.keys()):
        m = re.fullmatch(r"plan(\d+)", str(key))
        if not m:
            continue
        group = raw.get(key)
        if not isinstance(group, dict) or not isinstance(group.get("fl"), list):
            continue
        gkey = int(m.group(1))
        groups[gkey] = {
            "groupKey": gkey,
            "currentPlan": _as_int(group.get("cpid"), 0) or 0,
            "fl": group.get("fl") or [],
        }
    current_group = groups.get(current_id)
    current_plan = int(current_group["currentPlan"]) if current_group else 0
    formations: list[dict[str, Any]] = []
    for e in fis.get("fl") or []:
        item = _parse_entry(e, "normal", None)
        if item is None:
            continue
        if item["formationId"] == current_id and current_group is None:
            item["current"] = True
        formations.append(item)
    for gkey in sorted(groups):
        group = groups[gkey]
        for e in group["fl"]:
            item = _parse_entry(e, "plan", gkey)
            if item is None:
                continue
            if item["formationId"] == current_id and item["plan"] == current_plan:
                item["current"] = True
            formations.append(item)
    return {
        "currentFormationId": current_id,
        "currentPlan": current_plan,
        "currentGroup": current_id if current_group else None,
        "formations": formations,
        "groups": {str(k): {"currentPlan": v["currentPlan"], "count": len(v["fl"])} for k, v in groups.items()},
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    current = next((f for f in state["formations"] if f.get("current")), None)
    return {
        "currentFormationId": state["currentFormationId"],
        "currentPlan": state["currentPlan"],
        "current": current,
        "count": len(state["formations"]),
        "normalCount": sum(1 for f in state["formations"] if f["source"] == "normal"),
        "planCount": sum(1 for f in state["formations"] if f["source"] == "plan"),
        "groups": state.get("groups") or {},
        "formations": state["formations"],
    }


def find_target(state: dict[str, Any], formation_id: int | None,
                plan: int | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    if formation_id is None:
        errors.append("必须提供 --formation-id")
        return None, [], errors
    matches = [f for f in state["formations"] if int(f["formationId"]) == int(formation_id)]
    if plan is not None:
        matches = [f for f in matches if int(f["plan"]) == int(plan)]
    if not matches:
        suffix = f"，plan={plan}" if plan is not None else ""
        errors.append(f"找不到阵型方案 formationId={formation_id}{suffix}")
        return None, [], errors
    if len(matches) > 1:
        plans = ",".join(str(f["plan"]) for f in matches)
        errors.append(f"formationId={formation_id} 存在多个方案（plan={plans}），必须用 --plan 指定")
        return None, matches, errors
    return matches[0], matches, errors


def make_switch_plan(state: dict[str, Any], formation_id: int | None,
                     plan: int | None) -> dict[str, Any]:
    target, matches, errors = find_target(state, formation_id, plan)
    result: dict[str, Any] = {
        "op": "switch", "allowed": False, "blockedReasons": errors, "target": target,
        "needsWrite": False, "request": None,
    }
    if target is not None and not errors:
        if target.get("current"):
            result["blockedReasons"].append("目标阵型方案已是当前使用方案")
        else:
            result["request"] = {
                "type": "xt", "ext": EXT_NAME, "cmd": CMD_SWITCH,
                "payload": {"id": int(target["formationId"]), "p": int(target["plan"])},
            }
            result["needsWrite"] = True
            result["allowed"] = True
    elif len(matches) > 1:
        result["candidates"] = [{"formationId": f["formationId"], "plan": f["plan"], "name": f["name"]}
                                for f in matches]
    return result


def make_rename_plan(state: dict[str, Any], formation_id: int | None,
                     plan: int | None, name: str | None) -> dict[str, Any]:
    target, matches, errors = find_target(state, formation_id, plan)
    new_name = str(name or "").strip()
    result: dict[str, Any] = {
        "op": "rename", "allowed": False, "blockedReasons": errors, "target": target,
        "needsWrite": False, "request": None, "newName": new_name,
    }
    if target is not None and not errors:
        if not new_name:
            result["blockedReasons"].append("--name 不能为空")
        elif "\n" in new_name or "\r" in new_name:
            result["blockedReasons"].append("--name 不能包含换行")
        else:
            result["request"] = {
                "type": "xt", "ext": EXT_NAME, "cmd": CMD_RENAME,
                "payload": {
                    "id": int(target["formationId"]),
                    "p": int(target["plan"]),
                    "n": new_name,
                },
            }
            result["needsWrite"] = True
            result["allowed"] = not result["blockedReasons"]
    elif len(matches) > 1:
        result["candidates"] = [{"formationId": f["formationId"], "plan": f["plan"], "name": f["name"]}
                                for f in matches]
    return result


def make_plan(op: str, state: dict[str, Any], formation_id: int | None = None,
              plan: int | None = None, name: str | None = None) -> dict[str, Any]:
    if op == "list":
        return {"op": "list", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "switch":
        return make_switch_plan(state, formation_id, plan)
    if op == "rename":
        return make_rename_plan(state, formation_id, plan, name)
    raise ValueError(f"未知 op：{op}")


def classify_write_response(resp: Any, op: str) -> dict[str, Any]:
    # switch 历史兼容 r=0/空串/缺失 r；rename 只认可 r=1。
    return WRITE_UTILS.classify_write_resp(
        resp, require_r=(op == "rename"), allow_r_zero=(op != "rename"),
    )


def response_error(resp: Any, op: str) -> str | None:
    status = classify_write_response(resp, op)
    if status["ok"]:
        return None

    def _r_text(r: Any) -> str:
        if r == 104 or r == "104":
            return "名字中含有敏感文字，请重新命名"
        if op == "rename":
            return f"改名失败 r={r!r}"
        return f"服务器返回失败 r={r!r}"

    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="改名失败 r=None" if op == "rename" else "回包缺少 r",
        r_formatter=_r_text,
    )


def verify_switch(state: dict[str, Any], target: dict[str, Any]) -> tuple[bool, str | None]:
    if int(state["currentFormationId"]) != int(target["formationId"]):
        return False, (
            f"回读当前阵型 id={state['currentFormationId']}，期望 {target['formationId']}"
        )
    if int(state["currentPlan"]) != int(target["plan"]):
        return False, f"回读当前方案 plan={state['currentPlan']}，期望 {target['plan']}"
    found = next((f for f in state["formations"]
                  if f["formationId"] == target["formationId"] and f["plan"] == target["plan"]), None)
    if not found:
        return False, "回读状态中找不到目标阵型方案"
    return True, None


def verify_rename(state: dict[str, Any], target: dict[str, Any], name: str) -> tuple[bool, str | None]:
    found = next((f for f in state["formations"]
                  if f["formationId"] == target["formationId"] and f["plan"] == target["plan"]), None)
    if not found:
        return False, "回读状态中找不到目标阵型方案"
    if found.get("name") != name:
        return False, f"回读方案名称为 {found.get('name')!r}，期望 {name!r}"
    return True, None


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="阵型方案管理接口包装（只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["list", "switch", "rename"], default="list", help="list / switch / rename")
    ap.add_argument("--formation-id", type=int, help="阵型 id（switch/rename 必填）")
    ap.add_argument("--plan", type=int, help="方案下标 p（同 formationId 多方案时必填）")
    ap.add_argument("--name", help="新方案名称（rename 必填）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "list":
        print("提示：--op list 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.op in ("switch", "rename") and args.formation_id is None:
        print(f"错误：--op {args.op} 必须提供 --formation-id", file=sys.stderr)
        return 2
    if args.op == "rename" and not str(args.name or "").strip():
        print("错误：--op rename 必须提供非空 --name", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-formation/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp, headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60, settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()

        def read_state() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_read_js(args.wait_ms))
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_state(raw)

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        plan = make_plan(args.op, state, args.formation_id, args.plan, args.name)
        result["plan"] = plan

        if args.op == "list":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {
                "blockedReasons": plan.get("blockedReasons") or [],
                "candidates": plan.get("candidates") or [],
            }
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {
                "wouldWrite": True,
                "target": plan.get("target"),
                "request": plan.get("request"),
            }
        else:
            # 写前重读状态并再次校验目标，避免使用过期方案。
            fresh = read_state()
            fresh_plan = make_plan(args.op, fresh, args.formation_id, args.plan, args.name)
            result["plan"]["preWriteCheck"] = {
                "allowed": bool(fresh_plan.get("allowed")),
                "blockedReasons": fresh_plan.get("blockedReasons") or [],
                "target": fresh_plan.get("target"),
            }
            if not fresh_plan.get("allowed"):
                result["blocked"] = True
                result["errors"].append(
                    "写前重读阻断：" + "；".join(fresh_plan.get("blockedReasons") or ["目标不可用"])
                )
                result["ok"] = True
                result["summary"] = {"blockedReasons": fresh_plan.get("blockedReasons") or []}
            else:
                target = fresh_plan["target"]
                req = fresh_plan["request"]
                t1 = time.time()
                resp = client.eval(build_write_js(req["cmd"], req["payload"], args.wait_ms))
                timings["writeSec"] = round(time.time() - t1, 2)
                result["writeResponse"] = resp
                result["writeAttempted"] += 1
                status = classify_write_response(resp, args.op)
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                err = response_error(resp, args.op)
                if err and not status["ambiguous"]:
                    result["errors"].append(err)
                    result["ok"] = False
                else:
                    state_after = read_state()
                    result["stateAfter"] = summarize_state(state_after)
                    if args.op == "switch":
                        verified, verr = verify_switch(state_after, target)
                    else:
                        verified, verr = verify_rename(state_after, target, fresh_plan["newName"])
                    result["verified"] = verified
                    if not verified:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(prefix + (verr or "写后回读校验失败"))
                        result["ok"] = False
                    else:
                        result["applied"] = True
                        result["ok"] = True
                        result["summary"] = result["stateAfter"]
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核阵型设置结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if args.op == "list":
        summary = result["summary"]
        cur = summary.get("current") or {}
        print(f"阵型方案：共 {summary['count']} 个（常规 {summary['normalCount']}，多方案 {summary['planCount']}）")
        print(f"当前：formationId={summary['currentFormationId']} plan={summary['currentPlan']} "
              f"name={cur.get('name')!r}")
        for f in summary["formations"]:
            mark = "*" if f.get("current") else " "
            print(f" {mark} id={f['formationId']} plan={f['plan']} lv={f['level']} name={f['name']!r} "
                  f"source={f['source']}")
    elif result.get("blocked") and not args.apply:
        print(f"{args.op} 预览：阻断")
        for reason in result["plan"].get("blockedReasons") or []:
            print(f"  - {reason}")
    elif args.apply and result.get("blocked"):
        print(f"{args.op}：阻断，未发送写请求")
        for reason in result["errors"]:
            print(f"  - {reason}")
    elif not args.apply:
        target = result["plan"].get("target") or {}
        print(f"{args.op} 预览：允许写入（需 --apply --user-said）")
        print(f"  目标：id={target.get('formationId')} plan={target.get('plan')} name={target.get('name')!r}")
        if args.op == "rename":
            print(f"  新名称：{result['plan'].get('newName')!r}")
        print(f"  请求：{result['plan'].get('request')}")
    else:
        print(f"{args.op}：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())