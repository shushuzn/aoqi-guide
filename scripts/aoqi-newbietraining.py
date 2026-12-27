#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主线「逐梦之途」活动接口包装（活动 newbietraining，ACT_ID=5545）。

协议来源：H5 客户端 `js/activities/20260618/newbietraining.js` 的
`NT_Client`（继承 AQLib.ClientXT），全部通过 SocketClient 直发 XT 命令：

- 只读查询：`1034_2_0`，payload `{}`
- 写命令：
  - `1034_2_1` 切换地图 `{mapId}`
  - `1034_2_2` 移动节点 `{mapId, node}`
  - `1034_2_3` 普通关卡挑战 `{ci}`
  - `1034_2_4` Boss 关卡挑战 `{ci}`
  - `1034_2_5` 快速通过 `{ci}`
  - `1034_2_6` 开启宝箱 `{ci}`
  - `1034_2_7` 使用通行证挑战 `{ci}`
  - `1034_2_8` 观看视频通过 `{ci}`
  - `1034_2_20` 领取节点通关奖励 `{ci, mi, ni}`（mi=mapId，ni=nodeId）
  - `1034_2_21` 领取任务奖励 `{ci, tk: taskId}`
  - `1034_2_22` 完成引导任务 `{id}`
  - `1034_2_23` 老玩家补偿领取 `{ci, ch}`

安全约束：
1. 默认只读预览，只有显式 `--apply` 才发送写命令；
2. `--apply` 必须同时提供用户明确指令原话 `--user-said`；
3. 写前先读取一次状态并展示，写后重新读取 `1034_2_0` 回读校验；
4. 结果只写仓库外，不提交账号数据。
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
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-newbietraining.json")
DEFAULT_TASK_CONFIG = os.path.join(HERE, "data", "newbietraining-tasks.json")

ACTIVITY_NAME = "newbietraining"
ACT_ID = 5545

CMD_GET_INFO = "1034_2_0"
CMD_CHANGE_MAP = "1034_2_1"
CMD_MOVE = "1034_2_2"
CMD_CHALLENGE = "1034_2_3"
CMD_CHALLENGE_BOSS = "1034_2_4"
CMD_QUICK_PASS = "1034_2_5"
CMD_OPEN_BOX = "1034_2_6"
CMD_TRY_USE_PASS = "1034_2_7"
CMD_VIDEO = "1034_2_8"
CMD_PASS_NODE_REWARD = "1034_2_20"
CMD_TASK_PRIZE = "1034_2_21"
CMD_FINISH_INTRODUCE_TASK = "1034_2_22"
CMD_OLD_PLAYER_COMPENSATE = "1034_2_23"

COMMANDS = {
    "change-map": CMD_CHANGE_MAP,
    "move": CMD_MOVE,
    "challenge": CMD_CHALLENGE,
    "challenge-boss": CMD_CHALLENGE_BOSS,
    "quick-pass": CMD_QUICK_PASS,
    "open-box": CMD_OPEN_BOX,
    "try-use-pass": CMD_TRY_USE_PASS,
    "video": CMD_VIDEO,
    "pass-reward": CMD_PASS_NODE_REWARD,
    "task-prize": CMD_TASK_PRIZE,
    "finish-introduce": CMD_FINISH_INTRODUCE_TASK,
    "old-player-bonus": CMD_OLD_PLAYER_COMPENSATE,
}

OPS = ["info", "claimable", "claim-tasks", *COMMANDS.keys()]

ERR_MESSAGES = {
    -1: "参数错误",
    -2: "未通过",
    -3: "当前地图ID错误",
    -4: "节点关卡进度错误",
    -5: "任务未通过",
    -6: "BATTLE_FAIL",
    -7: "已领取",
    -8: "UN_SUPPORT",
    -9: "战斗力不达标",
    -10: "非指引任务",
    -11: "TASK_COMPLETE",
}


class ConfigError(RuntimeError):
    """参数或配置错误。"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_newbietraining", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def response_ok(raw: Any) -> bool:
    if not isinstance(raw, dict):
        return False
    if raw.get("__timeout") or raw.get("__error"):
        return False
    r = raw.get("r")
    if r is None:
        return True
    try:
        return int(r) == 1
    except (TypeError, ValueError):
        return False


def response_error(raw: Any) -> str:
    if not isinstance(raw, dict):
        return "empty response"
    if raw.get("__timeout"):
        return "timeout"
    if raw.get("__error"):
        return str(raw.get("__error"))
    if raw.get("$") is not None:
        return f"server $={raw.get('$')}"
    r = raw.get("r")
    if r is not None:
        try:
            code = int(r)
        except (TypeError, ValueError):
            return f"server r={r}"
        if code != 1:
            return f"server r={code}（{ERR_MESSAGES.get(code, '未知错误')}）"
    return "unknown"


def load_task_config(path: str = DEFAULT_TASK_CONFIG) -> dict[int, dict[str, Any]]:
    """读取从 H5 客户端 TASK_CONFIG 归档的任务配置（公开配置，不含账号数据）。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"读取逐梦之途任务配置失败：{e}") from e
    out: dict[int, dict[str, Any]] = {}
    for raw in data.get("tasks") or []:
        tid = int(raw.get("taskId") or 0)
        if tid > 0:
            out[tid] = dict(raw)
    if not out:
        raise ConfigError("逐梦之途任务配置为空")
    return out


def parse_progress(value: Any) -> tuple[int, int]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return 0, 0
    a, b = text.split(":", 1)
    try:
        return int(a), int(b)
    except ValueError:
        return 0, 0


def build_claim_plan(raw_state: Any, tasks: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """按当前 1034_2_0 回包列出已完成且未领取的固定任务奖励。"""
    if not isinstance(raw_state, dict) or not response_ok(raw_state):
        return []
    claimed = {int(x) for x in (raw_state.get("tr") or []) if str(x).isdigit()}
    plan: list[dict[str, Any]] = []
    for raw in sorted(tasks.values(), key=lambda x: int(x["taskId"])):
        tid = int(raw["taskId"])
        reward = str(raw.get("reward") or "").strip()
        if not reward:
            continue
        cur, target = parse_progress(raw_state.get(f"tk{tid}", ""))
        if target <= 0 or cur < target or tid in claimed:
            continue
        plan.append({
            "taskId": tid,
            "desc": raw.get("desc") or "",
            "progress": cur,
            "target": target,
            "progressText": f"{cur}/{target}",
            "reward": reward,
            "rewardText": raw.get("rewardText") or reward,
        })
    return plan


def build_action(
    op: str,
    *,
    map_id: int | None = None,
    node: int | None = None,
    task_id: int | None = None,
    guide_id: int | None = None,
    ch: int | None = None,
    ci: str | None = None,
) -> dict[str, Any]:
    """按客户端 NT_Client 协议生成写命令 payload；只构造不发送。"""
    if op in ("info", "claimable"):
        return {"op": op, "cmd": CMD_GET_INFO, "payload": {}, "requiresCi": False}
    if op == "claim-tasks":
        return {"op": op, "cmd": CMD_TASK_PRIZE, "payload": {}, "requiresCi": True, "batch": True}
    if op not in COMMANDS:
        raise ConfigError(f"不支持的操作：{op}（可选：{', '.join(OPS)}）")
    cmd = COMMANDS[op]
    payload: dict[str, Any] = {}
    requires_ci = False
    if op == "change-map":
        if map_id is None:
            raise ConfigError("change-map 需要 --map-id")
        payload = {"mapId": int(map_id)}
    elif op == "move":
        if map_id is None or node is None:
            raise ConfigError("move 需要 --map-id 和 --node")
        payload = {"mapId": int(map_id), "node": int(node)}
    elif op in ("challenge", "challenge-boss", "quick-pass", "open-box", "try-use-pass", "video"):
        requires_ci = True
    elif op == "pass-reward":
        if map_id is None or node is None:
            raise ConfigError("pass-reward 需要 --map-id 和 --node")
        requires_ci = True
        payload = {"mi": int(map_id), "ni": int(node)}
    elif op == "task-prize":
        if task_id is None:
            raise ConfigError("task-prize 需要 --task-id")
        requires_ci = True
        payload = {"tk": int(task_id)}
    elif op == "finish-introduce":
        if guide_id is None:
            raise ConfigError("finish-introduce 需要 --guide-id")
        payload = {"id": int(guide_id)}
    elif op == "old-player-bonus":
        if ch is None:
            raise ConfigError("old-player-bonus 需要 --ch")
        requires_ci = True
        payload = {"ch": int(ch)}
    if ci:
        text = str(ci).strip()
        payload["ci"] = int(text) if text.isdigit() else ci
        requires_ci = False
    return {
        "op": op,
        "cmd": cmd,
        "payload": payload,
        "requiresCi": requires_ci,
        "activity": ACTIVITY_NAME,
        "actId": ACT_ID,
    }


def parse_state(raw: Any, tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """把 1034_2_0 回包整理成可读状态，同时保留关键原始字段。"""
    if not isinstance(raw, dict):
        return {"ok": False, "error": "empty response", "raw": raw}
    ok = response_ok(raw)
    out: dict[str, Any] = {
        "ok": ok,
        "error": None if ok else response_error(raw),
        "r": raw.get("r"),
        "currentMap": raw.get("curm"),
        "currentNode": raw.get("curn"),
        "nodeLevelProgress": raw.get("ps"),
        "nodePassStates": {},
        "mapNodes": {},
        "newbieFlag": raw.get("nh"),
        "lingchuBattlePower": raw.get("lczdl"),
        "taskRewardClaimed": raw.get("tr") or [],
        "tasks": {},
        "introStates": raw.get("in") or [],
        "currentNodePetOpen": raw.get("curpo") or [],
        "currentNodePetGain": raw.get("curpg") or [],
        "oldPlayerBonus": {},
    }
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("m") and k[1:].isdigit()):
        val = raw.get(key)
        out["mapNodes"][key] = val if isinstance(val, list) else []
        out["nodePassStates"][key] = {
            "total": len(val) if isinstance(val, list) else 0,
            "passed": sum(1 for x in val if x is True),
        }
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("tk") and k[2:].isdigit()):
        out["tasks"][key] = raw.get(key)
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("ohp") and k[3:].isdigit()):
        out["oldPlayerBonus"][key] = raw.get(key)
    if tasks is not None:
        plan = build_claim_plan(raw, tasks)
        out["claimableCount"] = len(plan)
        out["claimableTasks"] = plan
        out["claimableRewardSummary"] = {}
        for item in plan:
            key = item["rewardText"]
            out["claimableRewardSummary"][key] = out["claimableRewardSummary"].get(key, 0) + 1
        out["claimedTaskIds"] = sorted({int(x) for x in (raw.get("tr") or []) if str(x).isdigit()})
    return out


def build_js(action: dict[str, Any] | None, apply: bool, wait_ms: int) -> str:
    cfg = {
        "command": action.get("cmd") if action else None,
        "payload": (action or {}).get("payload") or {},
        "requiresCi": bool((action or {}).get("requiresCi")),
        "fixedCi": ((action or {}).get("payload") or {}).get("ci") or None,
        "apply": bool(apply),
        "waitMs": max(1000, int(wait_ms)),
    }
    return r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  const out = {
    ok: false,
    applied: !!cfg.apply,
    infoCmd: '1034_2_0',
    command: cfg.command || null,
    payload: cfg.payload || null,
    requiresCi: !!cfg.requiresCi,
    before: null,
    response: null,
    after: null,
    errors: [],
  };
  const sock = A && A.SocketClient && A.SocketClient.instance;
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      let done = false;
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function ok(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.r === undefined || r.r === null) return true;
    return Number(r.r) === 1;
  }
  try {
    if (!sock) throw new Error('SocketClient 未就绪');
    out.before = await xt('1034_2_0', {});
    out.beforeOk = ok(out.before);
    if (!out.beforeOk) out.errors.push('getInfo 失败：' + JSON.stringify(out.before).slice(0, 300));
    if (cfg.apply && cfg.command) {
      if (out.beforeOk) {
        const payload = Object.assign({}, cfg.payload || {});
        if (cfg.requiresCi && !payload.ci) payload.ci = freshCi();
        out.payload = payload;
        out.response = await xt(cfg.command, payload);
        out.responseOk = ok(out.response);
        if (!out.responseOk) out.errors.push('写命令失败：' + JSON.stringify(out.response).slice(0, 300));
        out.after = await xt('1034_2_0', {});
        out.afterOk = ok(out.after);
        if (!out.afterOk) out.errors.push('写后回读失败：' + JSON.stringify(out.after).slice(0, 300));
      } else {
        out.errors.push('写前状态读取失败，已拒绝发送写请求');
      }
    }
    out.ok = out.errors.length === 0 && out.beforeOk && (!cfg.apply || !!out.responseOk);
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def build_claim_tasks_js(task_ids: list[int], wait_ms: int) -> str:
    cfg = {"taskIds": [int(x) for x in task_ids], "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  const out = { ok: false, applied: true, command: '1034_2_21', taskIds: cfg.taskIds, claims: [], after: null, errors: [] };
  const sock = A && A.SocketClient && A.SocketClient.instance;
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      let done = false;
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function ok(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.r === undefined || r.r === null) return true;
    return Number(r.r) === 1;
  }
  try {
    if (!sock) throw new Error('SocketClient 未就绪');
    if (!Array.isArray(cfg.taskIds) || cfg.taskIds.length === 0) {
      throw new Error('没有可领取任务');
    }
    for (const taskId of cfg.taskIds) {
      const response = await xt('1034_2_21', { ci: freshCi(), tk: taskId });
      const passed = ok(response);
      out.claims.push({ taskId: taskId, ok: passed, response: response });
      if (!passed) {
        out.errors.push('任务 ' + taskId + ' 领取失败：' + JSON.stringify(response).slice(0, 300));
        break;
      }
    }
    out.after = await xt('1034_2_0', {});
    out.afterOk = ok(out.after);
    if (!out.afterOk) out.errors.push('写后回读失败：' + JSON.stringify(out.after).slice(0, 300));
    out.ok = out.errors.length === 0 && out.afterOk && out.claims.every((x) => x.ok);
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))

def summarize(val: dict[str, Any], tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    before = parse_state(val.get("before"), tasks) if val.get("before") is not None else None
    after = parse_state(val.get("after"), tasks) if val.get("after") is not None else None
    response = val.get("response") if isinstance(val.get("response"), dict) else None
    battle = None
    if isinstance(response, dict) and isinstance(response.get("br"), dict):
        br = response["br"]
        battle = {
            "win": br.get("win"),
            "battleId": br.get("bi"),
            "roundCount": br.get("rc"),
            "keys": sorted(br.keys()),
        }
    return {
        "ok": val.get("ok"),
        "applied": val.get("applied"),
        "command": val.get("command"),
        "payload": val.get("payload"),
        "before": {
            "ok": before and before.get("ok"),
            "currentMap": before and before.get("currentMap"),
            "currentNode": before and before.get("currentNode"),
            "nodePassStates": before and before.get("nodePassStates"),
            "tasks": before and before.get("tasks"),
            "taskRewardClaimed": before and before.get("taskRewardClaimed"),
            "newbieFlag": before and before.get("newbieFlag"),
            "lingchuBattlePower": before and before.get("lingchuBattlePower"),
            "claimableCount": before and before.get("claimableCount"),
            "claimableRewardSummary": before and before.get("claimableRewardSummary"),
            "claimableTasks": before and before.get("claimableTasks"),
            "claimedTaskIds": before and before.get("claimedTaskIds"),
        } if before else None,
        "after": {
            "ok": after and after.get("ok"),
            "currentMap": after and after.get("currentMap"),
            "currentNode": after and after.get("currentNode"),
            "nodePassStates": after and after.get("nodePassStates"),
            "tasks": after and after.get("tasks"),
            "taskRewardClaimed": after and after.get("taskRewardClaimed"),
            "claimableCount": after and after.get("claimableCount"),
            "claimableRewardSummary": after and after.get("claimableRewardSummary"),
            "claimableTasks": after and after.get("claimableTasks"),
            "claimedTaskIds": after and after.get("claimedTaskIds"),
        } if after else None,
        "response": {
            "r": response.get("r"),
            "error": response_error(response) if response is not None and not response_ok(response) else None,
            "battle": battle,
        } if response is not None else None,
        "claimPlan": val.get("claimPlan"),
        "claims": [
            {
                "taskId": c.get("taskId"),
                "ok": c.get("ok"),
                "r": (c.get("response") or {}).get("r") if isinstance(c.get("response"), dict) else None,
            }
            for c in (val.get("claims") or []) if isinstance(c, dict)
        ],
        "errors": val.get("errors") or [],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="主线「逐梦之途」（newbietraining）接口包装：默认只读预览，--apply 才发送写命令",
    )
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="改用保存的账号凭据另起无头浏览器（会顶掉现有会话）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--op", default="info", choices=OPS, help="操作（默认 info 只读查询）")
    ap.add_argument("--map-id", type=int, help="地图 id（change-map / move / pass-reward）")
    ap.add_argument("--node", type=int, help="节点 id（move / pass-reward）")
    ap.add_argument("--task-id", type=int, help="任务 id（task-prize）")
    ap.add_argument("--guide-id", type=int, help="引导任务 id（finish-introduce）")
    ap.add_argument("--ch", type=int, help="老玩家补偿选项（old-player-bonus）")
    ap.add_argument("--ci", help="可选：指定 changeSetId；省略时 --apply 现场生成")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，建议放仓库外）")
    args = ap.parse_args(argv)

    if args.apply and args.op in ("info", "claimable"):
        print(f"提示：--op {args.op} 是只读查询，不需要 --apply。", file=sys.stderr)
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")
    try:
        action = build_action(
            args.op,
            map_id=args.map_id,
            node=args.node,
            task_id=args.task_id,
            guide_id=args.guide_id,
            ch=args.ch,
            ci=args.ci,
        )
        tasks = load_task_config()
    except ConfigError as e:
        raise SystemExit(str(e))

    out_path = os.path.abspath(args.out)
    if os.path.commonpath([REPO, out_path]) == REPO:
        print("提示：输出在仓库目录内，请确认该文件已被 .gitignore 忽略，禁止提交账号数据。", file=sys.stderr)

    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    with client:
        if args.op == "claim-tasks":
            val = dict(client.eval(build_js(action, False, args.wait_ms)))
            plan = build_claim_plan(val.get("before"), tasks) if val.get("ok") else []
            val["claimPlan"] = plan
            val["claims"] = []
            val["applied"] = False
            val["after"] = None
            val["payload"] = None
            if args.apply and val.get("ok") and plan:
                batch = client.eval(build_claim_tasks_js([x["taskId"] for x in plan], args.wait_ms))
                val["applied"] = True
                val["payload"] = {"taskIds": [x["taskId"] for x in plan]}
                val["claims"] = batch.get("claims") or []
                val["after"] = batch.get("after")
                val["afterOk"] = batch.get("afterOk")
                val["errors"] = list(val.get("errors") or []) + list(batch.get("errors") or [])
                val["ok"] = bool(val.get("ok")) and bool(batch.get("ok"))
            elif args.apply and val.get("ok") and not plan:
                val["ok"] = True
                val["errors"] = []
            else:
                val["ok"] = bool(val.get("ok"))
        else:
            write_apply = bool(args.apply) and args.op not in ("info", "claimable")
            val = client.eval(build_js(action, write_apply, args.wait_ms))
    val["schema"] = "aoqi-newbietraining/1"
    val["activity"] = ACTIVITY_NAME
    val["actId"] = ACT_ID
    val["op"] = args.op
    val["userSaid"] = args.user_said
    val["collectedAt"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    val["elapsedSec"] = round(time.time() - started, 1)
    val["stateBefore"] = parse_state(val.get("before"), tasks)
    if val.get("after") is not None:
        val["stateAfter"] = parse_state(val.get("after"), tasks)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(val, f, ensure_ascii=False, indent=1)
        f.write("\n")
    summary = summarize(val, tasks)
    summary["out"] = out_path
    summary["elapsedSec"] = val.get("elapsedSec")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if summary["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())