#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全民挑战·温（lingchuwen，活动 5955）标准接口包装。

只读默认：`--op info` 查询活动状态；`--op fight/restart` 只生成预览计划，不发送写请求。
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动重新读取 `1019_0` 做回读校验。
结果 JSON 默认写到仓库外（`/tmp/aoqi-lingchuwen.json`）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = "/tmp/aoqi-lingchuwen.json"

ACTIVITY_ID = 5955
PET_RACE_ID = 7779
PET_NAME = "温"
DAILY_WINS = 3
RESET_GOLD = 3000
NORMAL_TOTAL = 15
NORMAL_STAGE_TEAMS = tuple(range(34225, 34240))
NORMAL_RULES = {
    1: "若己阵生效灵初诺雅通灵技，则己阵精灵全属性提高60w点",
    2: "若己阵生效灵初昆吾通灵技，则己阵精灵全属性提高60w点",
    3: "若己阵生效灵初弥娅通灵技，则己阵精灵全属性提高60w点",
}
NORMAL_RULE_SIDS = {
    1: ["321610", "321609"],
    2: ["321902", "321903"],
    3: ["322148", "322149"],
}

CMD_INFO = "1019_0"
CMD_FIGHT = "1019_1_0"
CMD_RESTART = "1019_1_2"
COMMANDS = {
    "info": CMD_INFO,
    "fight": CMD_FIGHT,
    "restart": CMD_RESTART,
}


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_lcw", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_lcw", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def normalize_stage(stage: Any) -> int | None:
    if stage is None:
        return None
    try:
        n = int(stage)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= NORMAL_TOTAL else None


def parse_info_response(resp: Any, gold: Any = None) -> dict[str, Any]:
    """把 1019_0 回包转成结构化活动状态（纯函数，供离线测试）。"""
    wu = load_write_utils()
    status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
    if not status["ok"]:
        raise RuntimeError(f"读取全民挑战·温状态失败：{status['error']}")
    if not isinstance(resp, dict):
        raise RuntimeError("读取全民挑战·温状态失败：回包不是对象")
    try:
        passed = max(0, min(NORMAL_TOTAL, int(resp.get("p2") or 0)))
    except (TypeError, ValueError):
        passed = 0
    try:
        used_wins = max(0, int(resp.get("ft") or 0))
    except (TypeError, ValueError):
        used_wins = 0
    growth: dict[str, bool] = {}
    for key, val in resp.items():
        if isinstance(key, str) and len(key) >= 2 and key[0] == "b" and key[1:].isdigit():
            growth[key] = bool(isinstance(val, dict) and val.get("oo"))
    next_stage = passed + 1 if passed < NORMAL_TOTAL else None
    return {
        "passed": passed,
        "total": NORMAL_TOTAL,
        "complete": passed >= NORMAL_TOTAL,
        "nextStage": next_stage,
        "nextTeamId": NORMAL_STAGE_TEAMS[next_stage - 1] if next_stage else None,
        "usedWins": used_wins,
        "remainingWins": max(0, DAILY_WINS - used_wins),
        "hasOpenPet": bool(resp.get("po")),
        "hasGainPet": bool(resp.get("pg")),
        "growth": growth,
        "gold": (int(gold) if isinstance(gold, (int, float)) and not isinstance(gold, bool) else None),
    }


def build_plan(op: str, state: dict[str, Any], stage: int | None) -> dict[str, Any]:
    """根据只读状态生成写前计划与阻断原因（纯函数）。"""
    if op in ("fight", "restart"):
        if stage is None:
            return {"allowed": False, "blockedReasons": ["需要 --stage 1..15"]}
        if op == "fight":
            if state.get("complete"):
                return {"allowed": False, "blockedReasons": ["普通挑战 15 阵已全部通过"]}
            if stage != state.get("nextStage"):
                return {
                    "allowed": False,
                    "blockedReasons": [f"只能挑战当前下一阵（第 {state.get('nextStage')} 阵），不能挑战第 {stage} 阵"],
                }
            if int(state.get("remainingWins") or 0) <= 0:
                return {"allowed": False, "blockedReasons": ["今日 3 次普通挑战胜场已用完"]}
            return {
                "allowed": True,
                "kind": "fight",
                "request": {
                    "cmd": CMD_FIGHT,
                    "payload": {"ai": ACTIVITY_ID, "role": f"0-{stage - 1}"},
                },
                "stage": stage,
                "teamId": NORMAL_STAGE_TEAMS[stage - 1],
                "rule": NORMAL_RULES.get(stage),
                "ruleSoulSids": NORMAL_RULE_SIDS.get(stage, []),
            }
        if int(state.get("passed") or 0) <= 0:
            return {"allowed": False, "blockedReasons": ["当前没有已通关普通阵可重置"]}
        if stage != int(state.get("passed") or 0):
            return {
                "allowed": False,
                "blockedReasons": [f"只能重置最近通关的第 {state.get('passed')} 阵"],
            }
        gold = state.get("gold")
        if gold is not None and int(gold) < RESET_GOLD:
            return {"allowed": False, "blockedReasons": [f"金币不足：需要 {RESET_GOLD}，当前 {gold}"]}
        return {
            "allowed": True,
            "kind": "restart",
            "request": {
                "cmd": CMD_RESTART,
                "payload": {"ai": ACTIVITY_ID, "role": f"0-{stage - 1}"},
            },
            "stage": stage,
            "teamId": NORMAL_STAGE_TEAMS[stage - 1],
            "costGold": RESET_GOLD,
        }
    return {"allowed": False, "blockedReasons": [f"不支持的操作：{op}"]}


def describe_plan(plan: dict[str, Any], op: str) -> str:
    if not plan.get("allowed"):
        return "阻断：" + "；".join(str(x) for x in plan.get("blockedReasons") or [])
    req = plan["request"]
    if op == "fight":
        return f"可挑战第 {plan['stage']} 阵（队伍 {plan['teamId']}），请求 {req['cmd']} {req['payload']}"
    return f"可重置第 {plan['stage']} 阵（消耗 {plan['costGold']} 金币），请求 {req['cmd']} {req['payload']}"


def build_state_js(wait_ms: int = 10000) -> str:
    """读取 1019_0 状态与金币余额；对 1019 回包校验 ai=5955。"""
    cmd_js = json.dumps(CMD_INFO)
    act_js = str(ACTIVITY_ID)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener({cmd_js}, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (p && p.ai !== undefined && Number(p.ai) !== {act_js}) return;
    finish({{ response: p, gold: readGold() }});
  }};
  const readGold = () => {{
    try {{
      const SC = A.ServiceContainer;
      const ms = SC && SC.getService('MoneyService');
      const v = ms && ms.getMoneyByMoneytpye ? Number(ms.getMoneyByMoneytpye(1)) : NaN;
      return Number.isFinite(v) ? v : null;
    }} catch (e) {{ return null; }}
  }};
  const timer = setTimeout(() => finish({{ __timeout: true }}), {int(wait_ms)});
  try {{
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{ ai: {act_js} }});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 15000) -> str:
    """发送单个写命令并等待一次匹配 ai=5955 的回包（不自动重试）。"""
    cmd_js = json.dumps(cmd)
    payload_js = json.dumps(payload, ensure_ascii=False)
    act_js = str(ACTIVITY_ID)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (p && p.ai !== undefined && Number(p.ai) !== {act_js}) return;
    finish(p);
  }};
  const timer = setTimeout(() => finish({{ __timeout: true }}), {int(wait_ms)});
  try {{
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, {payload_js});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def evaluate_outcome(op: str, stage: int, before: dict[str, Any], after: dict[str, Any],
                     action_resp: Any) -> dict[str, Any]:
    """根据写响应与写后回读判断结果与一致性（纯函数）。"""
    wu = load_write_utils()
    status = wu.classify_write_resp(action_resp, require_r=False, allow_r_zero=False)
    out: dict[str, Any] = {
        "writeResponseOk": bool(status["ok"]),
        "writeError": status.get("error") or None,
        "won": None,
        "verified": False,
        "verifiedByReadback": False,
        "errors": [],
    }
    if op == "fight":
        br = action_resp.get("br") if isinstance(action_resp, dict) else None
        if not isinstance(br, dict):
            if status["ok"]:
                out["errors"].append("写回包缺少 br 字段")
            else:
                out["errors"].append(f"写请求失败：{status.get('error')}")
            return out
        won = (br.get("win") == 0)
        out["won"] = won
        before_passed = int(before.get("passed") or 0)
        after_passed = int(after.get("passed") or 0)
        before_used = int(before.get("usedWins") or 0)
        after_used = int(after.get("usedWins") or 0)
        if won:
            verified = (after_passed >= stage and after_passed > before_passed
                        and after_used >= before_used)
            if not verified:
                out["errors"].append(
                    f"写后回读未确认：期望 p2 提升到 ≥{stage}，实际 {before_passed}->{after_passed}，"
                    f"ft {before_used}->{after_used}"
                )
        else:
            verified = (after_passed == before_passed)
            if not verified:
                out["errors"].append(
                    f"战败但 p2 发生变化：{before_passed}->{after_passed}"
                )
        out["verified"] = bool(verified)
        if verified and not status["ok"]:
            out["verifiedByReadback"] = True
        return out
    if op == "restart":
        if status["ok"]:
            after_passed = int(after.get("passed") or 0)
            verified = after_passed < stage
            if not verified:
                out["errors"].append(
                    f"写后回读未确认：重置第 {stage} 阵后期望 p2<{stage}，实际 {after_passed}"
                )
            out["verified"] = bool(verified)
        else:
            out["errors"].append(f"写请求失败：{status.get('error')}")
        return out
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="全民挑战·温（lingchuwen，5955）标准接口包装")
    ap.add_argument("--op", choices=["info", "fight", "restart"], default="info",
                    help="操作：info 只读状态（默认）/ fight 挑战普通阵 / restart 重置最近通关普通阵")
    ap.add_argument("--stage", type=int, default=None, help="普通挑战第 1..15 阵（fight/restart 必填）")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--offline", action="store_true", help="离线模式：仅加载模拟状态/文件，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（含 p2/ft/po/pg/b0...，可含 gold）")
    ap.add_argument("--owned", default="", help="未使用，保留与其它账号脚本一致的参数位")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 的默认值）")
    ap.add_argument("--headless", action="store_true", help="使用无头浏览器（可能切换登录会话）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="写回包/状态等待毫秒数")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    wu = load_write_utils()
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.op in ("fight", "restart"):
        stage = normalize_stage(args.stage)
        if stage is None:
            print("错误：--op fight/restart 必须提供有效的 --stage 1..15", file=sys.stderr)
            return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-lingchuwen/1",
        "generatedAt": started.isoformat(),
        "activityId": ACTIVITY_ID,
        "petName": PET_NAME,
        "petRaceId": PET_RACE_ID,
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "won": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            if not args.state_file:
                result["errors"].append("--offline 需要 --state-file")
                result["ok"] = False
                raise RuntimeError("offline state file missing")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            if isinstance(raw_state, dict) and isinstance(raw_state.get("response"), dict):
                info_resp = raw_state["response"]
                gold = raw_state.get("gold")
            else:
                info_resp = raw_state
                gold = raw_state.get("gold") if isinstance(raw_state, dict) else None
            state = parse_info_response(info_resp, gold)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取活动状态失败：{raw_state!r}")
            state = parse_info_response(raw_state.get("response"), raw_state.get("gold"))

        result["stateBefore"] = state
        stage = normalize_stage(args.stage)
        plan = build_plan(args.op, state, stage)
        result["plan"] = plan
        result["command"] = (plan.get("request") or {}).get("cmd") or COMMANDS[args.op]

        if args.op == "info":
            result["ok"] = True
            result["summary"] = state
        elif not plan["allowed"]:
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan["request"]}
        else:
            req = plan["request"]
            result["payload"] = req["payload"]
            t0 = time.time()
            resp = client.eval(build_action_js(req["cmd"], req["payload"], args.wait_ms))
            timings["writeSec"] = round(time.time() - t0, 2)
            result["writeResponse"] = resp
            result["writeAttempted"] = 1
            wu_status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
            if wu_status["ok"]:
                result["writeOk"] = 1
            elif wu_status["ambiguous"]:
                result["ambiguousWrite"] = 1

            # 无论回包是否明确，只要发出过写请求就尝试回读一次（不重复发送写请求）。
            if client is not None:
                t0 = time.time()
                after_wrap = client.eval(build_state_js(args.wait_ms))
                timings["stateAfterSec"] = round(time.time() - t0, 2)
                if isinstance(after_wrap, dict) and not after_wrap.get("__timeout"):
                    try:
                        after_state = parse_info_response(after_wrap.get("response"), after_wrap.get("gold"))
                    except Exception as exc:
                        after_state = None
                        result["errors"].append(f"写后回读解析失败：{exc}")
                else:
                    after_state = None
                    result["errors"].append(f"写后回读失败：{after_wrap!r}")
            else:
                after_state = None
            result["stateAfter"] = after_state

            if isinstance(after_state, dict):
                outcome = evaluate_outcome(args.op, int(plan["stage"]), state, after_state, resp)
                result["won"] = outcome["won"]
                result["verified"] = outcome["verified"]
                result["verifiedByReadback"] = outcome["verifiedByReadback"]
                for err in outcome["errors"]:
                    result["errors"].append(err)
                result["applied"] = bool(outcome["writeResponseOk"] or outcome["verifiedByReadback"])
                if outcome["verifiedByReadback"]:
                    result["ambiguousConfirmedWrite"] = 1
                result["ok"] = bool(outcome["verified"] and not outcome["errors"])
            else:
                result["applied"] = bool(wu_status["ok"])
                result["ok"] = False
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
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wu.finalize_write_result(result, action="请先只读复核单写结果")
    wu.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        s = result.get("summary") or {}
        print(f"全民挑战·温：普通 {s.get('passed')}/{s.get('total')} 阵，今日已用胜场 "
              f"{s.get('usedWins')}/{DAILY_WINS}，剩余 {s.get('remainingWins')} 次"
              f"{'，下一阵 ' + str(s.get('nextStage')) if s.get('nextStage') else '，已全部通过'}")
        if s.get("gold") is not None:
            print(f"金币：{s.get('gold')}")
    elif result.get("blocked"):
        print(describe_plan(result["plan"], args.op))
    elif args.apply:
        print(f"全民挑战·温 {args.op}：{'成功' if result.get('ok') else '失败'} "
              f"verified={result.get('verified')} won={result.get('won')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    else:
        print("预览：" + describe_plan(result["plan"], args.op))
        print("需 --apply --user-said 才会发送写请求")
    if result.get("errors") and not (args.apply and result.get("ok")):
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    if result.get("ok") and not result.get("blocked"):
        return 0
    if args.op == "info":
        return 0 if result.get("ok") else 2
    if result.get("blocked") and not args.apply:
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
