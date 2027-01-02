"""全民挑战·温协议层：信息解析、计划构造、JS 模板与结算评估。"""
from __future__ import annotations

import json
from typing import Any

from ..core import write_utils as WRITE_UTILS
from ..tools import affix as AFFIX

ACTIVITY_ID = 5955
PET_RACE_ID = 7779
DAILY_WINS = 3
NORMAL_TOTAL = 15
CMD_INFO = "1019_0"
CMD_FIGHT = "1019_1_0"
CMD_RESTART = "1019_1_2"
RESET_GOLD = 3000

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



def affix_info(affix_id):
    """读取 aoqi.tools.affix 的百变阵加成摘要。"""
    return AFFIX.affix_info(affix_id)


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
    wu = WRITE_UTILS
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
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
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
    wu = WRITE_UTILS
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
        if verified:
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
            if verified:
                out["verifiedByReadback"] = True
        else:
            out["errors"].append(f"写请求失败：{status.get('error')}")
        return out
    return out
