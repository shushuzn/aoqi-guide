#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""灵初正理挑战（lingchuzhengli，活动 5209）标准接口包装。

只读默认：`--op info` 查询活动状态；`--op fight/restart` 只生成预览计划，不发送写请求。
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动重新读取 `1019_0` 做回读校验。
结果 JSON 默认写到仓库外持久目录（`../aoqi-lingchuzhengli-artifacts/aoqi-lingchuzhengli.json`）。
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
DATA_DIR = os.path.dirname(REPO)
DEFAULT_ARTIFACT_DIR = os.path.join(DATA_DIR, "aoqi-lingchuzhengli-artifacts")
DEFAULT_OUT = os.path.join(DEFAULT_ARTIFACT_DIR, "aoqi-lingchuzhengli.json")

ACTIVITY_ID = 5209
TOTAL_STAGES = 6
STAGE_TEAMS = tuple(range(32439, 32445))
RESET_GOLD = 1000
RULES = (
    "1.己阵大回合开始时，站位最靠后的3只未获得过【轮回】的非通灵师精灵会获得【轮回】，己阵已经获得【轮回】的精灵失去【轮回】\n"
    "2.己阵战斗胜利后，己阵除通灵师外所有精灵必须都获得过【轮回】标记才可通关\n"
    "3.敌阵精灵双攻双防提升20万点，减伤50%；敌阵标记精灵第1次阵亡时敌阵所有精灵减伤减少15%\n"
    "4.每个大回合开始时，敌阵1只血量比例最低的精灵恢复500万点生命值并获得1次【连携】（优先敌阵标记精灵）\n"
    "【轮回】：无法攻击"
)

CMD_INFO = "1019_0"
CMD_FIGHT = "1019_1_0"
CMD_RESTART = "1019_1_2"
COMMANDS = {"info": CMD_INFO, "fight": CMD_FIGHT, "restart": CMD_RESTART}


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_lczl", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_lczl", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def normalize_stage(stage: Any) -> int | None:
    try:
        n = int(stage)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= TOTAL_STAGES else None


def parse_info_response(resp: Any, gold: Any = None) -> dict[str, Any]:
    """把 1019_0 回包转成结构化活动状态（纯函数，供离线测试）。"""
    wu = load_write_utils()
    status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
    if not status["ok"]:
        raise RuntimeError(f"读取灵初正理挑战状态失败：{status['error']}")
    if not isinstance(resp, dict):
        raise RuntimeError("读取灵初正理挑战状态失败：回包不是对象")
    passed_raw = [int(bool(resp.get(f"p{i}") or 0)) for i in range(TOTAL_STAGES)]
    passed_count = 0
    while passed_count < TOTAL_STAGES and passed_raw[passed_count]:
        passed_count += 1
    complete = passed_count >= TOTAL_STAGES
    next_stage = None if complete else passed_count + 1
    return {
        "passed": passed_raw,
        "passedCount": passed_count,
        "total": TOTAL_STAGES,
        "complete": complete,
        "nextStage": next_stage,
        "nextTeamId": STAGE_TEAMS[next_stage - 1] if next_stage else None,
        "hasOpenPet": bool((resp.get("po") or [False])[0]),
        "hasGainPet": bool((resp.get("pg") or [False])[0]),
        "cost": int(resp.get("cost") or 0),
        "gold": (int(gold) if isinstance(gold, (int, float)) and not isinstance(gold, bool) else None),
    }


def build_plan(op: str, state: dict[str, Any], stage: int | None) -> dict[str, Any]:
    if op == "info":
        return {"allowed": True, "kind": "info"}
    if op not in ("fight", "restart"):
        return {"allowed": False, "blockedReasons": [f"不支持的操作：{op}"]}
    if stage is None:
        return {"allowed": False, "blockedReasons": ["需要 --stage 1..6"]}
    if op == "fight":
        if state.get("complete"):
            return {"allowed": False, "blockedReasons": ["灵初正理 6 阵已全部通过"]}
        if stage != state.get("nextStage"):
            return {
                "allowed": False,
                "blockedReasons": [f"只能挑战当前下一阵（第 {state.get('nextStage')} 阵），不能挑战第 {stage} 阵"],
            }
        return {
            "allowed": True,
            "kind": "fight",
            "request": {"cmd": CMD_FIGHT, "payload": {"ai": ACTIVITY_ID, "role": str(stage - 1)}},
            "stage": stage,
            "teamId": STAGE_TEAMS[stage - 1],
            "rule": RULES,
        }
    if not (state.get("passed") or [])[stage - 1]:
        return {"allowed": False, "blockedReasons": [f"第 {stage} 阵尚未通过，不能重置"]}
    gold = state.get("gold")
    if gold is not None and int(gold) < RESET_GOLD:
        return {"allowed": False, "blockedReasons": [f"金币不足：需要 {RESET_GOLD}，当前 {gold}"]}
    return {
        "allowed": True,
        "kind": "restart",
        "request": {"cmd": CMD_RESTART, "payload": {"ai": ACTIVITY_ID, "role": str(stage - 1)}},
        "stage": stage,
        "teamId": STAGE_TEAMS[stage - 1],
        "costGold": RESET_GOLD,
    }


def describe_plan(plan: dict[str, Any], op: str) -> str:
    if not plan.get("allowed"):
        return "阻断：" + "；".join(str(x) for x in plan.get("blockedReasons") or [])
    if op == "info":
        return "只读查询灵初正理挑战状态"
    req = plan["request"]
    if op == "fight":
        return f"可挑战第 {plan['stage']} 阵（队伍 {plan['teamId']}），请求 {req['cmd']} {req['payload']}"
    return f"可重置第 {plan['stage']} 阵（消耗 {plan['costGold']} 金币），请求 {req['cmd']} {req['payload']}"


def build_state_js(wait_ms: int = 10000) -> str:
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
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{ ai: {act_js} }});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 15000) -> str:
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
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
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
        "legalPass": None,
        "verified": False,
        "verifiedByReadback": False,
        "errors": [],
    }
    br = action_resp.get("br") if isinstance(action_resp, dict) else None
    if op == "fight":
        if not isinstance(br, dict):
            out["errors"].append("写回包缺少 br 字段" if status["ok"] else f"写请求失败：{status.get('error')}")
            return out
        out["won"] = (br.get("win") == 0)
        before_pass = int((before.get("passed") or [])[stage - 1] or 0)
        after_pass = int((after.get("passed") or [])[stage - 1] or 0)
        before_count = int(before.get("passedCount") or 0)
        after_count = int(after.get("passedCount") or 0)
        out["legalPass"] = bool(after_pass == 1 and before_pass == 0)
        if out["won"]:
            verified = out["legalPass"] and after_count >= before_count
            if not verified:
                out["errors"].append(
                    f"战报胜利但写后回读第 {stage} 阵未通过（p{stage - 1} {before_pass}->{after_pass}，"
                    f"passedCount {before_count}->{after_count}）；多为己阵有非通灵师未获得过【轮回】"
                )
        else:
            verified = (after_pass == before_pass)
            if not verified:
                out["errors"].append(f"战败但 p{stage - 1} 发生变化：{before_pass}->{after_pass}")
        out["verified"] = bool(verified)
        if verified:
            out["verifiedByReadback"] = True
        return out
    if op == "restart":
        if status["ok"]:
            after_pass = int((after.get("passed") or [])[stage - 1] or 0)
            verified = after_pass == 0
            if not verified:
                out["errors"].append(f"写后回读未确认：重置第 {stage} 阵后期望 p{stage - 1}=0，实际 {after_pass}")
            out["verified"] = bool(verified)
            if verified:
                out["verifiedByReadback"] = True
        else:
            out["errors"].append(f"写请求失败：{status.get('error')}")
        return out
    return out



def expected_stage_id(stage: int) -> str:
    return f"lingchuzhengli-{int(stage)}"


def validate_local_confirm(path: str, stage: int) -> tuple[bool, list[str], dict[str, Any]]:
    """挑战写前硬门禁：必须提供 sim/confirm.py 的 confirmed 结果且关卡 ID 匹配。"""
    issues: list[str] = []
    if not str(path or "").strip():
        return False, ["缺少本地确认结果 --confirm-file（必须先跑 sim/confirm.py 且 verdict=confirmed）"], {}
    try:
        doc = load_write_utils().load_json_file(path, label="本地确认结果")
    except Exception as exc:
        return False, [f"本地确认结果读取失败：{exc}"], {}
    if not isinstance(doc, dict):
        return False, ["本地确认结果不是 JSON 对象"], {}
    if doc.get("confirmed") is not True:
        issues.append("本地确认结果 confirmed 不是 true")
    if doc.get("verdict") != "confirmed":
        issues.append(f"本地确认 verdict={doc.get('verdict')!r}，必须为 'confirmed'")
    if doc.get("policy") != "column":
        issues.append(f"本地确认 policy={doc.get('policy')!r}，必须为 'column'")
    for key in ("panels_complete", "models_complete"):
        if doc.get(key) is not True:
            issues.append(f"本地确认 {key} 不是 true")
    if doc.get("rule_gaps"):
        issues.append("本地确认仍有规则缺口 rule_gaps")
    if doc.get("model_gaps"):
        issues.append("本地确认仍有模型缺口 model_gaps")
    seed_sweep = doc.get("seed_sweep")
    if not isinstance(seed_sweep, dict) or seed_sweep.get("incomplete") is not False:
        issues.append("本地确认 seed_sweep 缺失或 incomplete 不是 false")
    if doc.get("sensitivity_safe") is not True:
        issues.append("本地确认 sensitivity_safe 不是 true")
    want = expected_stage_id(stage)
    rows = doc.get("stages")
    matched = None
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and str(row.get("stage") or "") == want:
                matched = row
                break
    if matched is None:
        issues.append(f"本地确认结果中没有关卡 {want}（stage IDs 必须为 lingchuzhengli-<阵位>）")
    elif matched.get("cleared") is not True:
        issues.append(f"本地确认关卡 {want} cleared 不是 true")
    elif not isinstance(matched.get("lineup"), list) or not matched.get("lineup"):
        issues.append(f"本地确认关卡 {want} 缺少 lineup")
    summary = {
        "path": os.path.abspath(path),
        "stage": stage,
        "expectedStageId": want,
        "verdict": doc.get("verdict"),
        "confirmed": doc.get("confirmed"),
        "policy": doc.get("policy"),
        "lineup": (matched or {}).get("lineup"),
    }
    return not issues, issues, summary

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="灵初正理挑战（活动 5209）标准包装")
    ap.add_argument("--op", choices=["info", "fight", "restart"], default="info")
    ap.add_argument("--stage", type=int, default=None, help="第 1..6 阵（fight/restart 必填）")
    ap.add_argument("--confirm-file", default="", help="fight --apply 必填：sim/confirm.py 输出 JSON（verdict=confirmed 且含 lingchuzhengli-<阵位>）")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--offline", action="store_true", help="离线模式：仅加载状态文件，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 的默认值）")
    ap.add_argument("--headless", action="store_true", help="使用无头浏览器（可能切换登录会话）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="写回包/状态等待毫秒数")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    wu = load_write_utils()
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用", file=sys.stderr)
        return 2
    if args.op in ("fight", "restart") and normalize_stage(args.stage) is None:
        print("错误：--op fight/restart 必须提供有效的 --stage 1..6", file=sys.stderr)
        return 2
    local_confirm_summary: dict[str, Any] = {}
    if args.op == "fight" and args.apply:
        ok_confirm, confirm_issues, local_confirm_summary = validate_local_confirm(args.confirm_file, normalize_stage(args.stage))
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    try:
        wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-lingchuzhengli/1",
        "generatedAt": started.isoformat(),
        "activityId": ACTIVITY_ID,
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "localConfirm": local_confirm_summary,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "won": None,
        "legalPass": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }
    client = None
    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            data = wu.load_json_file(args.state_file, label="离线状态文件")
            if isinstance(data, dict) and isinstance(data.get("response"), dict):
                info_resp, gold = data["response"], data.get("gold")
            else:
                info_resp = data
                gold = data.get("gold") if isinstance(data, dict) else None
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
            write_eval_error = None
            try:
                resp = client.eval(build_action_js(req["cmd"], req["payload"], args.wait_ms))
            except Exception as exc:
                write_eval_error = f"{type(exc).__name__}: {exc}"
                resp = {"__error": write_eval_error}
            timings["writeSec"] = round(time.time() - t0, 2)
            result["writeResponse"] = resp
            result["writeAttempted"] = 1
            if write_eval_error:
                result["writeEvalError"] = write_eval_error
                result["errors"].append(f"写请求执行异常：{write_eval_error}；结果不确定，已停止，禁止自动重试")
            wu_status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
            if wu_status["ok"]:
                result["writeOk"] = 1
            elif wu_status["ambiguous"]:
                result["ambiguousWrite"] = 1
            result["applied"] = bool(wu_status["ok"] or wu_status["ambiguous"])
            after_state = None
            try:
                t0 = time.time()
                after_wrap = client.eval(build_state_js(args.wait_ms))
                timings["stateAfterSec"] = round(time.time() - t0, 2)
                if isinstance(after_wrap, dict) and isinstance(after_wrap.get("response"), dict):
                    after_state = parse_info_response(after_wrap.get("response"), after_wrap.get("gold"))
                    result["stateAfter"] = after_state
                else:
                    result["readbackError"] = f"回读响应异常：{after_wrap!r}"
            except Exception as exc:
                result["readbackError"] = f"{type(exc).__name__}: {exc}"
            outcome = evaluate_outcome(args.op, stage, state, after_state or state, resp)
            result["writeResponseOk"] = outcome["writeResponseOk"]
            result["writeError"] = outcome["writeError"]
            result["won"] = outcome["won"]
            result["legalPass"] = outcome["legalPass"]
            result["verified"] = outcome["verified"]
            result["verifiedByReadback"] = outcome["verifiedByReadback"]
            result["errors"].extend(outcome["errors"])
            result["ok"] = bool(outcome["verified"] and not result["errors"])
            result["summary"] = {
                "stage": stage,
                "before": state.get("passed"),
                "after": (after_state or {}).get("passed"),
                "won": outcome["won"],
                "legalPass": outcome["legalPass"],
                "verified": outcome["verified"],
            }
    except Exception as exc:
        result["ok"] = False
        result["errors"].append(f"{type(exc).__name__}: {exc}")
    finally:
        if client is not None:
            try:
                client.__exit__(None, None, None)
            except Exception:
                pass
        result["timings"] = timings
        try:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            wu.atomic_write_json(args.out, result)
        except Exception as exc:
            print(f"错误：写入结果 JSON 失败：{exc}", file=sys.stderr)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1
    print(args.out)
    if not result.get("ok"):
        print("失败：" + "；".join(result.get("errors") or []), file=sys.stderr)
        return 1
    if result.get("blocked"):
        print("阻断：" + "；".join((result.get("summary") or {}).get("blockedReasons") or []))
        return 0
    if result.get("summary"):
        print(json.dumps(result["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
