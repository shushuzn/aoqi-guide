#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全民挑战·温（lingchuwen，活动 5955）标准接口包装。

只读默认：`--op info` 查询活动状态；`--op fight/restart` 只生成预览计划，不发送写请求。
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动重新读取 `1019_0` 做回读校验。
结果 JSON 默认写到仓库外持久目录（`../aoqi-lingchuwen-artifacts/aoqi-lingchuwen.json`）。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import importlib.util
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA_DIR = os.path.dirname(REPO)
DEFAULT_ARTIFACT_DIR = os.path.join(DATA_DIR, "aoqi-lingchuwen-artifacts")
DEFAULT_OUT = os.path.join(DEFAULT_ARTIFACT_DIR, "aoqi-lingchuwen.json")
DEFAULT_OWN_FILE = os.path.join(DATA_DIR, "aoqi-own-pool.json")
DEFAULT_PANEL_FILE = os.path.join(DATA_DIR, "aoqi-own-panels.json")
DEFAULT_OWNED_FILE = os.path.join(DATA_DIR, "aoqi-owned.json")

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
    "prepare": None,
    "calibrate": None,
}
ACTIVITY_POLICY = {
    "dailyWins": DAILY_WINS,
    "sameLineupMinTries": 1,
    "winStopsStage": True,
    "note": ("全民挑战·温每日普通挑战胜场上限 3 次，且挑战下一阵需先通过上一阵；"
             "同一阵获胜即停，不套用通用同阵至少刷 10 次规则。"),
}


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_lcw", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def affix_info(affix_id):
    """读取 sim/affix.py 的百变阵加成摘要。"""
    path = os.path.join(REPO, "sim", "affix.py")
    spec = importlib.util.spec_from_file_location("aoqi_affix_lcw", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.affix_info(affix_id)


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


def load_owned_contracts_module():
    path = os.path.join(REPO, "sim", "owned_contracts.py")
    spec = importlib.util.spec_from_file_location("owned_contracts_lcw", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read_json_strict(path: str, label: str) -> Any:
    try:
        return load_write_utils().load_json_file(path, label=label)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc


def load_pool_sids(path: str) -> list[str]:
    if not os.path.isfile(path):
        raise RuntimeError(f"找不到候选池：{path}")
    data = _read_json_strict(path, "候选池")
    if isinstance(data, dict):
        for key in ("own_pool", "owned", "sids", "box"):
            if key in data:
                data = data[key]
                break
        else:
            raise RuntimeError(f"{path}: 缺少 own_pool 字段")
    if not isinstance(data, list):
        raise RuntimeError(f"{path}: 需要 sid 列表")
    return [str(x.get("sid") or x.get("id")) if isinstance(x, dict) else str(x) for x in data]


def load_prepare_state(path: str) -> dict[str, Any]:
    """读取 prepare 状态：支持 info 结果 JSON、1019_0 原始回包或已解析状态。"""
    data = _read_json_strict(path, "活动状态文件")
    if isinstance(data, dict) and isinstance(data.get("stateBefore"), dict):
        return data["stateBefore"]
    if isinstance(data, dict) and isinstance(data.get("response"), dict):
        return parse_info_response(data["response"], data.get("gold"))
    if isinstance(data, dict) and "p2" in data:
        return parse_info_response(data, data.get("gold"))
    if isinstance(data, dict) and "passed" in data:
        return data
    raise RuntimeError(f"无法从状态文件解析活动状态：{path}")


def build_prepare_guard(stage: int, state: dict[str, Any] | None) -> dict[str, Any]:
    """prepare 的阶段前置与每日胜场硬限制。"""
    if state is None:
        return {
            "allowed": True,
            "stateChecked": False,
            "blockedReasons": [],
            "passed": None,
            "nextStage": None,
            "remainingWins": None,
        }
    reasons: list[str] = []
    if state.get("complete"):
        reasons.append("普通挑战 15 阵已全部通过")
    elif stage != state.get("nextStage"):
        reasons.append(f"只能准备当前下一阵（第 {state.get('nextStage')} 阵），不能跳到第 {stage} 阵")
    remaining = int(state.get("remainingWins") or 0)
    if remaining <= 0:
        reasons.append("今日 3 次普通挑战胜场已用完")
    return {
        "allowed": not reasons,
        "stateChecked": True,
        "blockedReasons": reasons,
        "passed": state.get("passed"),
        "nextStage": state.get("nextStage"),
        "remainingWins": remaining,
    }


def grid_to_ps_index(cell: int) -> int:
    """模拟器九宫格 cell（行优先）→ 游戏阵型 ps 列表下标（一一对应）。"""
    c = int(cell)
    if c < 0 or c > 8:
        raise ValueError(f"格位必须在 0..8：{cell}")
    return c


def enemy_slots_from_team_config(team: dict[str, Any]) -> list[dict[str, Any]]:
    """官方 ConfigureFormationDefines.ps → 敌方格位（槽位下标即行优先 cell，不转置）。"""
    pets = {int(p["id"]): p for p in (team.get("pets") or [])
            if isinstance(p, dict) and p.get("id") is not None}
    slots = str(team.get("ps") or "").split("#")
    out: list[dict[str, Any]] = []
    for cell, raw in enumerate(slots):
        token = str(raw).strip()
        if token in ("", "-1", "0"):
            continue
        pet = pets.get(int(token))
        if pet is None:
            raise ValueError(f"ps 第 {cell} 槽引用不存在的宠物 id={token}")
        out.append({
            "cell": cell, "petId": int(token),
            "raceId": int(pet["r"]) if pet.get("r") is not None else None,
            "name": str(pet.get("n") or ""),
        })
    return out


def lineup_to_ps(lineup: list, pet_by_sid: dict[str, dict]) -> dict[str, Any]:
    """把 [[cell, sid], ...] 转成游戏 9 槽 ps 串与逐槽实例 id 信息。"""
    slots = ["0"] * 9
    slot_details: list[dict[str, Any]] = []
    missing: list[str] = []
    used_cells: set[int] = set()
    for item in lineup:
        cell, sid = int(item[0]), str(item[1])
        if cell in used_cells:
            raise ValueError(f"布阵格位重复：{cell}")
        used_cells.add(cell)
        idx = grid_to_ps_index(cell)
        pet = (pet_by_sid or {}).get(sid) or {}
        pet_id = pet.get("id")
        if not pet_id:
            missing.append(sid)
            continue
        slots[idx] = str(int(pet_id))
        slot_details.append({
            "cell": cell,
            "psIndex": idx,
            "slot": idx + 1,
            "sid": sid,
            "petId": int(pet_id),
            "name": pet.get("name") or "",
        })
    return {
        "ps": "#".join(slots),
        "slots": sorted(slot_details, key=lambda x: x["psIndex"]),
        "missingPetIds": missing,
    }


def solve_rank_key(entry: dict[str, Any]):
    res = entry.get("res") or {}
    return (
        1 if entry.get("solution_found") else 0,
        1 if int(entry.get("cleanCount") or 0) == int(entry.get("seedCount") or 0) else 0,
        1 if res.get("winner") == "A" else 0,
        int(res.get("alive_a") or 0),
        float(res.get("a_hp_frac") or 0),
        -int(res.get("rounds") or 999),
        float(res.get("damage_dealt_a") or 0),
        float(res.get("score") or 0),
    )


def parse_prepare_battle_seeds(args) -> list[int]:
    """解析 prepare 的多种子复评列表；默认 1,2,3，非法输入直接报错。"""
    raw = str(getattr(args, "battle_seeds", "") or "1,2,3")
    try:
        seeds = [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise RuntimeError(f"--battle-seeds 需要逗号分隔的整数种子，例如 1,2,3：{raw!r}")
    if not seeds:
        raise RuntimeError("--battle-seeds 至少需要一个整数种子")
    return seeds


def choose_best_solve_candidate(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    usable = [c for c in candidates if isinstance(c, dict) and not c.get("error") and c.get("res")]
    if not usable:
        return None
    return max(usable, key=solve_rank_key)


def _model_playable(models_dir: str, sid: str) -> bool:
    path = os.path.join(models_dir, f"{sid}.json")
    if not os.path.isfile(path):
        return False
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool(data.get("normal") and data.get("super"))


def solve_command_timeout(args) -> int:
    """求解子进程超时需覆盖 --solve-time-limit，避免父进程提前杀掉求解器。"""
    return max(30, int(getattr(args, "solve_timeout", 0) or 0),
               int(getattr(args, "solve_time_limit", 0) or 0) + 30)


def build_solve_command(args, *, stage_file: str | None, stage_name: str,
                        profile_flags: list[str], battle_seeds: list[int],
                        seed_top_k: int, stage_slots: int, out_path: str,
                        tag: str, pair: dict[str, Any] | None):
    """构造单次 solve.py 子进程命令与流式进度前缀（供 prepare 与离线断言共用）。"""
    cmd = [
        sys.executable, os.path.join(REPO, "sim", "solve.py"),
        "--own-file", args.own_file, "--panel-file", args.panel_file,
        "--owned-file", args.owned_file, "--pool-top", str(int(args.pool_top)),
        "--restarts", str(int(args.restarts)), "--slots", str(stage_slots), "--quiet",
        "--battle-seeds", ",".join(str(x) for x in battle_seeds),
        "--seed-top-k", str(seed_top_k),
    ] + list(profile_flags)
    solve_max_evals = int(getattr(args, "solve_max_evals", 0) or 0)
    solve_time_limit = int(getattr(args, "solve_time_limit", 0) or 0)
    solve_progress_every = int(getattr(args, "solve_progress_every", 0) or 0)
    solve_max_rounds = int(getattr(args, "solve_max_rounds", 0) or 0)
    if solve_max_evals > 0:
        cmd += ["--max-evals", str(solve_max_evals)]
    if solve_time_limit > 0:
        cmd += ["--time-limit", str(solve_time_limit)]
    if solve_progress_every > 0:
        cmd += ["--progress-every", str(solve_progress_every)]
    if getattr(args, "solve_prune_assumption_uses", False):
        cmd += ["--prune-assumption-uses"]
    if solve_max_rounds > 0:
        cmd += ["--max-rounds", str(solve_max_rounds)]
    policy = str(getattr(args, "policy", "") or "")
    if policy:
        cmd += ["--policy", policy]
    affix = getattr(args, "affix", None)
    if affix is not None:
        cmd += ["--affix", str(int(affix))]
    else:
        cmd += ["--affix-search"]
    if stage_file:
        cmd += ["--stage-file", stage_file]
    else:
        cmd += ["--stage", stage_name]
    cmd += ["--out", out_path]
    if pair and not pair.get("_fromStage"):
        cmd += ["--summon-pair", f"{pair['owner']}:{pair['contract']}"]
    stream_prefix = f"[solve:{tag}] " if solve_progress_every > 0 else ""
    return cmd, stream_prefix


def build_confirm_command(args, *, stage_file: str | None, stage_name: str,
                          profile_flags: list[str], battle_seeds: list[int],
                          stage_slots: int, out_path: str,
                          chosen_pair: dict[str, Any] | None,
                          affix: int | None = None):
    """构造 confirm.py 子进程命令与流式进度前缀。"""
    cmd = [
        sys.executable, os.path.join(REPO, "sim", "confirm.py"),
        "--own-file", args.own_file, "--panel-file", args.panel_file,
        "--owned-file", args.owned_file, "--lineup-file", os.path.join(
            os.path.dirname(out_path), "lineup.json"),
        "--out", out_path, "--quiet",
    ] + list(profile_flags)
    if stage_file:
        cmd += ["--stage-file", stage_file]
    else:
        cmd += ["--stages", stage_name]
    if getattr(args, "replay_file", ""):
        cmd += ["--replay-file", args.replay_file]
    cmd += ["--battle-seeds", ",".join(str(x) for x in battle_seeds),
            "--jobs", str(min(max(1, int(args.solve_jobs or 4)), len(battle_seeds)))]
    solve_max_rounds = int(getattr(args, "solve_max_rounds", 0) or 0)
    if solve_max_rounds > 0:
        cmd += ["--max-rounds", str(solve_max_rounds)]
    confirm_max_evals = int(getattr(args, "confirm_max_evals", 0) or 0)
    confirm_time_limit = int(getattr(args, "confirm_time_limit", 0) or 0)
    confirm_progress_every = int(getattr(args, "confirm_progress_every", 0) or 0)
    if confirm_max_evals > 0:
        cmd += ["--max-evals", str(confirm_max_evals)]
    if confirm_time_limit > 0:
        cmd += ["--time-limit", str(confirm_time_limit)]
    if confirm_progress_every > 0:
        cmd += ["--progress-every", str(confirm_progress_every)]
    policy = str(getattr(args, "policy", "") or "")
    if policy:
        cmd += ["--policy", policy]
    if affix is not None:
        cmd += ["--affix", str(int(affix))]
    if chosen_pair:
        cmd += ["--slots", str(stage_slots),
                "--summon-pair", f"{chosen_pair['owner']}:{chosen_pair['contract']}"]
    stream_prefix = "[confirm] " if confirm_progress_every > 0 else ""
    return cmd, stream_prefix


def prepare_solve_tasks(stage_obj: dict[str, Any], pairs: list[dict[str, Any]]):
    """关卡已有 own_contracts 时只跑关卡固定配对（单配对由 solve 自动读取，不手工注入）；否则 baseline+全部配对。"""
    stage_pairs = _stage_contract_pairs(stage_obj)
    pair_by_key = {(str(x.get("owner")), str(x.get("contract"))): x for x in pairs}
    stage_task_pairs: list[dict[str, Any]] = []
    for idx, (owner, contract) in enumerate(stage_pairs):
        pair = dict(pair_by_key.get((owner, contract)) or {"owner": owner, "contract": contract})
        pair["_fromStage"] = len(stage_pairs) == 1
        stage_task_pairs.append(pair)
    if stage_task_pairs:
        tasks = [(f"stagepair{idx}", pair) for idx, pair in enumerate(stage_task_pairs, 1)]
    else:
        tasks = [("baseline", None)] + [(f"pair{idx}", pair) for idx, pair in enumerate(pairs, 1)]
    return stage_pairs, stage_task_pairs, tasks


def _stage_contract_pairs(stage_obj: dict[str, Any]) -> list[tuple[str, str]]:
    """读取关卡 own_contracts 配对（去重）。"""
    out: list[tuple[str, str]] = []
    for spec in (stage_obj or {}).get("own_contracts") or []:
        if not isinstance(spec, dict):
            continue
        owner, contract = str(spec.get("owner") or ""), str(spec.get("contract") or "")
        if owner and contract and (owner, contract) not in out:
            out.append((owner, contract))
    return out


def valid_summon_pairs(owned_info: dict[str, Any], pool: list[str], models_dir: str) -> list[dict[str, Any]]:
    """筛选可参战且召唤师在候选池里的账号契约配对。"""
    if not owned_info or not owned_info.get("available"):
        return []
    pool_set = set(pool)
    pack_sids = owned_info.get("pack_sids")
    pack_set = set(pack_sids) if isinstance(pack_sids, list) else None
    out = []
    for pair in owned_info.get("pairs") or []:
        owner, contract = str(pair.get("owner")), str(pair.get("contract"))
        if owner not in pool_set:
            continue
        if pack_set is not None and (owner not in pack_set or contract not in pack_set):
            continue
        if not (_model_playable(models_dir, owner) and _model_playable(models_dir, contract)):
            continue
        out.append(dict(pair))
    return out


_STREAM_STDERR_LOCK = threading.Lock()


def _kill_process_group(proc: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        proc.kill()


def _run_json_command(cmd: list[str], out_path: str, timeout: int,
                      stream_prefix: str = "") -> dict[str, Any]:
    if stream_prefix:
        return _run_json_command_streaming(cmd, out_path, timeout, stream_prefix)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=(os.name == "posix"))
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        return {"__error": f"命令超时（{timeout}s）：{' '.join(cmd[:2])}"}
    return _read_command_payload(cmd, out_path, proc.returncode, stderr or "", stdout or "")


def _run_json_command_streaming(cmd: list[str], out_path: str, timeout: int,
                                stream_prefix: str) -> dict[str, Any]:
    """执行子进程并把其 stderr 进度行实时转发到当前 stderr（超时只保留错误摘要）。"""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, bufsize=1, start_new_session=(os.name == "posix"))
    chunks: dict[str, list[str]] = {"stdout": [], "stderr": []}

    def drain(name: str, pipe, forward: bool) -> None:
        try:
            for line in iter(pipe.readline, ""):
                chunks[name].append(line)
                if forward:
                    with _STREAM_STDERR_LOCK:
                        sys.stderr.write(stream_prefix + line)
                        sys.stderr.flush()
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    threads = [threading.Thread(target=drain, args=("stdout", proc.stdout, False), daemon=True),
               threading.Thread(target=drain, args=("stderr", proc.stderr, True), daemon=True)]
    for t in threads:
        t.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        proc.wait()
        for t in threads:
            t.join(timeout=2)
        return {"__error": f"命令超时（{timeout}s）：{' '.join(cmd[:2])}"}
    for t in threads:
        t.join()
    return _read_command_payload(cmd, out_path, proc.returncode,
                                 "".join(chunks["stderr"]), "".join(chunks["stdout"]))


def _read_command_payload(cmd: list[str], out_path: str, returncode: int,
                          stderr_text: str, stdout_text: str) -> dict[str, Any]:
    payload = None
    if os.path.isfile(out_path):
        try:
            payload = json.load(open(out_path, encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"__error": f"读取输出失败：{exc}"}
    if returncode != 0:
        tail = (stderr_text or stdout_text or "").strip()[-500:]
        return {"__error": f"退出码 {returncode}：{tail}", "__payload": payload}
    if payload is None:
        return {"__error": "命令未生成输出 JSON"}
    return payload if isinstance(payload, dict) else {"__error": "输出 JSON 不是对象"}


PANEL_KEYS = ("life", "pa", "pd", "ma", "md", "speed")


def missing_panel_sids(pool: list[str], panel_file: str) -> list[str]:
    """候选池中缺少完整实际六维面板的图鉴 sid（无法安全用图鉴基础值代替）。"""
    try:
        panels = json.load(open(panel_file, encoding="utf-8"))
    except Exception:
        panels = {}
    if not isinstance(panels, dict):
        panels = {}
    missing: list[str] = []
    for sid in pool:
        row = panels.get(str(sid))
        ok = isinstance(row, dict)
        if ok:
            for key in PANEL_KEYS:
                try:
                    val = float(row.get(key) or 0)
                except (TypeError, ValueError):
                    val = 0.0
                if val <= 0:
                    ok = False
                    break
        if not ok:
            missing.append(str(sid))
    return missing


def panel_refresh_command(missing: list[str], args, cache_dir: str | None = None) -> str:
    cdp = getattr(args, "cdp", "") or ""
    parts = [sys.executable, os.path.join(HERE, "aoqi-refresh.py"),
             "--need", "panels", "--panel-sids", ",".join(missing)]
    if cache_dir:
        parts += ["--cache-dir", cache_dir]
    if cdp:
        parts += ["--cdp", cdp]
    elif getattr(args, "headless", False):
        parts += ["--headless"]
        if getattr(args, "chromium", ""):
            parts += ["--chromium", args.chromium]
    return " ".join(shlex.quote(str(x)) for x in parts)


def _sha256_file(path: str | None) -> str:
    if not path or not os.path.isfile(path):
        return "missing"
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sim_solver_digest() -> str:
    h = hashlib.sha256()
    for rel in ("sim/solve.py", "sim/engine.py", "sim/owned_contracts.py"):
        path = os.path.join(REPO, rel)
        h.update(rel.encode() + b"\0" + _sha256_file(path).encode() + b"\0")
    models_dir = os.path.join(REPO, "sim", "models")
    try:
        names = sorted(n for n in os.listdir(models_dir) if n.endswith(".json"))
    except OSError:
        names = []
    for name in names:
        h.update(name.encode() + b"\0" + _sha256_file(os.path.join(models_dir, name)).encode() + b"\0")
    return h.hexdigest()


def solve_payload_cacheable(payload: dict[str, Any]) -> bool:
    """只缓存完整求解结果：错误、预算/时限耗尽或未完成的多 seed 复评均不落缓存。"""
    if not isinstance(payload, dict) or payload.get("__error"):
        return False
    guard = payload.get("evalGuard") if isinstance(payload.get("evalGuard"), dict) else {}
    if guard.get("timedOut") or guard.get("budgetExhausted"):
        return False
    if payload.get("verdict") == "incomplete_seed_sweep":
        return False
    top_sw = payload.get("seed_sweep") if isinstance(payload.get("seed_sweep"), dict) else {}
    if top_sw.get("incomplete"):
        return False
    affix_search = payload.get("affixSearch") if isinstance(payload.get("affixSearch"), dict) else {}
    if affix_search.get("incomplete"):
        return False
    for r in payload.get("results") or []:
        sw = (r or {}).get("seed_sweep") if isinstance((r or {}).get("seed_sweep"), dict) else {}
        if sw.get("incomplete"):
            return False
        r_affix = (r or {}).get("affix_search") if isinstance((r or {}).get("affix_search"), dict) else {}
        if r_affix.get("incomplete"):
            return False
    return True


def classify_prepare_failure(candidates: list[dict[str, Any]],
                             failed_reasons: list[dict[str, Any]]) -> tuple[str, str]:
    """区分未完成求解与无解，避免把预算/时限不足误报成未找到可行解。"""
    verdicts = {str(c.get("verdict")) for c in candidates if not c.get("error")}
    codes = ",".join(sorted({str(x.get("code")) for x in failed_reasons}))
    if "incomplete_seed_sweep" in verdicts or any(
            x.get("code") == "seed_sweep_incomplete" for x in failed_reasons):
        return ("incomplete_seed_sweep",
                "存在候选未在预算/时限内完成多 seed 复评（incomplete_seed_sweep），"
                "不能判定无解；请提高 --solve-max-evals/--solve-time-limit 后重试")
    if "incomplete_model" in verdicts:
        return ("incomplete_model", "候选在多种子复评中触发占位模型（incomplete_model）")
    return ("no_qualifying_lineup",
            f"所有候选（普通阵与契约配对）均未找到可行解（blockReasons={codes}）")


def build_prepare_confirm_summary(payload: dict[str, Any], confirm_out: str) -> dict[str, Any]:
    """提取 prepare 确认阶段的判定、预算审计与敏感性状态，避免只留下临时 confirmFile 路径。"""
    return {
        "confirmed": bool(payload.get("confirmed")),
        "verdict": payload.get("verdict"),
        "policy": payload.get("policy"),
        "ownAffix": payload.get("ownAffix"),
        "threshold": payload.get("threshold"),
        "threshold_source": payload.get("threshold_source"),
        "panels_complete": payload.get("panels_complete"),
        "panel_gaps": payload.get("panel_gaps"),
        "rule_gaps": payload.get("rule_gaps"),
        "model_gaps": payload.get("model_gaps"),
        "replay_ok": payload.get("replay_ok"),
        "replay_issues": payload.get("replay_issues"),
        "enemy_attack_sensitivity": payload.get("enemy_attack_sensitivity"),
        "sensitivity_safe": payload.get("sensitivity_safe"),
        "sensitivity_incomplete": payload.get("sensitivity_incomplete"),
        "sensitivity_skipped_reason": payload.get("sensitivity_skipped_reason"),
        "sensitivity_blockers": payload.get("sensitivity_blockers"),
        "skipped_sensitivity": payload.get("skipped_sensitivity"),
        "seed_sweep": payload.get("seed_sweep"),
        "eval_guard": payload.get("evalGuard"),
        "model_assumptions": payload.get("model_assumptions"),
        "model_assumption_uses": payload.get("model_assumption_uses"),
        "confirmFile": confirm_out,
    }


def prepare_solve_cache_key(args, stage_obj: dict, profile: dict, pair: dict | None) -> str:
    """按关卡、面板、候选池、拥有清单、养成档案与模拟器版本生成求解缓存键。"""
    payload = {
        "schema": "aoqi-lingchuwen-solve-cache/2",
        "stage": stage_obj,
        "ownFile": _sha256_file(args.own_file),
        "panelFile": _sha256_file(args.panel_file),
        "ownedFile": _sha256_file(args.owned_file),
        "profile": {k: _sha256_file((profile.get("files") or {}).get(k))
                    for k in ("stargods", "astrolabe", "yuanhun", "effects")},
        "poolTop": int(args.pool_top),
        "restarts": int(args.restarts),
        "battleSeeds": parse_prepare_battle_seeds(args),
        "seedTopK": int(getattr(args, "seed_top_k", 1) or 1),
        "policy": str(getattr(args, "policy", "") or ""),
        "affix": (int(args.affix) if getattr(args, "affix", None) is not None else "auto"),
        "affixSearch": getattr(args, "affix", None) is None,
        "summonPair": (f"{pair['owner']}:{pair['contract']}" if pair else None),
        "solveLimits": {
            "maxEvals": int(getattr(args, "solve_max_evals", 0) or 0),
            "timeLimit": int(getattr(args, "solve_time_limit", 0) or 0),
            "pruneAssumptionUses": bool(getattr(args, "solve_prune_assumption_uses", False)),
            "maxRounds": int(getattr(args, "solve_max_rounds", 0) or 0),
        },
        "solver": _sim_solver_digest(),
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def resolve_sim_profile(args) -> dict[str, Any]:
    """定位账号养成档案（星神/星轨/元魂/效果/面板），并检查是否落后于拥有清单。"""
    profile_dir = args.sim_profile_dir or os.path.join(
        os.path.dirname(os.path.abspath(args.panel_file)), "aoqi-sim-profile")
    names = {
        "stargods": "stargods.json",
        "astrolabe": "astrolabe.json",
        "yuanhun": "yuanhun.json",
        "effects": "effects.json",
        "panels": "panels.json",
        "meta": "meta.json",
    }
    files = {k: os.path.join(profile_dir, fn) for k, fn in names.items()}
    present = {k: os.path.isfile(path) for k, path in files.items()}
    warnings: list[str] = []
    mtimes = {k: os.path.getmtime(files[k]) for k in files if present[k]}
    owned_mtime = os.path.getmtime(args.owned_file) if os.path.isfile(args.owned_file) else None
    meta_mtime = mtimes.get("meta")
    summary_mtime = max([mtimes[k] for k in ("stargods", "astrolabe", "yuanhun", "effects", "panels")
                         if k in mtimes] or [0.0])
    stale = False
    future_files = sorted(k for k, mtime in mtimes.items() if mtime > time.time() + 300)
    if future_files:
        stale = True
        warnings.append("养成档案文件 mtime 晚于当前时间超过 5 分钟：" + ", ".join(future_files))
    if (owned_mtime is not None and summary_mtime > 0 and owned_mtime > summary_mtime + 1.0) or (
            owned_mtime is not None and meta_mtime is not None and owned_mtime > meta_mtime + 1.0):
        stale = True
        warnings.append("养成档案早于拥有清单（可能有新获得精灵未进档案），建议先刷新 scripts/aoqi-sim-profile.py")
    if not any(present[k] for k in ("stargods", "astrolabe", "yuanhun", "effects")):
        warnings.append(f"未找到账号养成档案：{profile_dir}（求解/确认将退回图鉴面板与模型默认值）")
    missing_pool: list[str] = []
    mismatched_panels: list[str] = []
    if present["panels"]:
        profile_panels = _read_json_strict(files["panels"], "养成档案 panels.json")
        if not isinstance(profile_panels, dict):
            raise RuntimeError(f"养成档案 panels.json 必须是 JSON 对象：{files['panels']}")
        pool = load_pool_sids(args.own_file)
        missing_pool = [sid for sid in pool if sid not in profile_panels]
        own_panels: dict[str, Any] = {}
        if args.panel_file and os.path.isfile(args.panel_file):
            own_panels = _read_json_strict(args.panel_file, "账号面板缓存")
            if not isinstance(own_panels, dict):
                raise RuntimeError(f"账号面板缓存必须是 JSON 对象：{args.panel_file}")
        mismatched_panels = sorted(
            sid for sid, panel in own_panels.items()
            if sid in profile_panels and profile_panels.get(sid) != panel)
    if missing_pool:
        stale = True
        shown = ", ".join(missing_pool[:8])
        more = "" if len(missing_pool) <= 8 else f" 等 {len(missing_pool)} 只"
        warnings.append(f"养成档案缺少候选池精灵的实际面板：{shown}{more}；这些精灵会退回图鉴基础值")
    if mismatched_panels:
        stale = True
        shown = ", ".join(mismatched_panels[:8])
        more = "" if len(mismatched_panels) <= 8 else f" 等 {len(mismatched_panels)} 只"
        warnings.append(f"养成档案 panels.json 与 {os.path.basename(args.panel_file)} 内容不一致：{shown}{more}；"
                        "请运行 scripts/aoqi-refresh.py --need panels --force 同步档案或重整养成档案")
    return {
        "dir": profile_dir,
        "files": files,
        "present": present,
        "stale": stale,
        "warnings": warnings,
        "ownedMtime": owned_mtime,
        "metaMtime": meta_mtime,
        "missingInPanels": missing_pool,
        "mismatchedPanels": mismatched_panels,
    }


def _sim_profile_flags_cli(profile: dict[str, Any]) -> str:
    """把养成档案文件拼成 replay_gate/confirm 共用命令行参数（带 shell 引号）。"""
    parts: list[str] = []
    for key, flag in (("stargods", "--stargod-file"), ("astrolabe", "--astrolabe-file"),
                      ("yuanhun", "--yuanhun-file"), ("effects", "--effects-file")):
        if profile.get("present", {}).get(key):
            parts.extend([flag, shlex.quote(profile["files"][key])])
    return " ".join(parts)


def _active_own_contracts_from_br(br: dict[str, Any], own_obs: dict[str, Any],
                                  owned_info: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """从战报己方实例 id + 拥有清单推导本场生效契约配对（站位自由）。"""
    if not owned_info or not owned_info.get("available"):
        return [], []
    obs_by_pet = {}
    for u in own_obs.get("units") or []:
        if isinstance(u, dict) and u.get("teamPetId") is not None and u.get("cell") is not None:
            try:
                obs_by_pet[int(u["teamPetId"])] = int(u["cell"])
            except (TypeError, ValueError):
                continue
    active: list[dict[str, str]] = []
    issues: list[dict[str, Any]] = []
    for pair in owned_info.get("pairs") or []:
        owner_id, contract_id = pair.get("ownerPetId"), pair.get("contractPetId")
        try:
            owner_pet, contract_pet = int(owner_id), int(contract_id)
        except (TypeError, ValueError):
            continue
        if owner_pet not in obs_by_pet or contract_pet not in obs_by_pet:
            continue
        owner_sid, contract_sid = str(pair.get("owner")), str(pair.get("contract"))
        active.append({"owner": owner_sid, "contract": contract_sid})
    return active, issues


def run_prepare(args, result: dict[str, Any], timings: dict[str, float]) -> None:
    """本地只读预检：普通阵 vs 契约配对求解比较 → confirm → 写阵 ps 预览与下一步命令。"""
    t0 = time.time()
    stage = normalize_stage(args.stage)
    if stage is None:
        raise RuntimeError("--op prepare 需要 --stage 1..15")
    result["stage"] = stage
    result["teamId"] = NORMAL_STAGE_TEAMS[stage - 1]
    stage_name = f"wen{stage}"
    stage_file = args.stage_file or os.path.join(REPO, "sim", "stages", f"{stage_name}.json")
    if not os.path.isfile(stage_file):
        raise RuntimeError(f"找不到关卡文件：{stage_file}")
    stage_obj = _read_json_strict(stage_file, "关卡文件")
    if not isinstance(stage_obj, dict):
        raise RuntimeError(f"关卡文件必须是 JSON 对象：{stage_file}")
    stage_id = str(stage_obj.get("id") or stage_name)
    stage_slots = int((stage_obj.get("constraints") or {}).get("own_slots", 7))
    for label, path in (("候选池", args.own_file), ("面板", args.panel_file), ("拥有清单", args.owned_file)):
        if not os.path.isfile(path):
            raise RuntimeError(f"找不到{label}：{path}")

    state = load_prepare_state(args.state_file) if args.state_file else None
    guard = build_prepare_guard(stage, state)
    policy = dict(ACTIVITY_POLICY, remainingWins=(guard.get("remainingWins") if guard.get("stateChecked") else None))

    if not guard["allowed"]:
        result["ok"] = True
        result["blocked"] = True
        result["prepare"] = {
            "guard": guard,
            "attemptPolicy": policy,
            "stage": stage,
            "stageId": stage_id,
        }
        result["summary"] = {"blockedReasons": guard["blockedReasons"]}
        timings["prepareSec"] = round(time.time() - t0, 2)
        return

    oc = load_owned_contracts_module()
    owned_info = oc.load_owned_contracts(args.owned_file)
    if not owned_info.get("available"):
        raise RuntimeError(f"无法读取账号拥有清单：{args.owned_file}")
    pool = load_pool_sids(args.own_file)
    profile = resolve_sim_profile(args)
    profile_flags: list[str] = []
    for key, flag in (("stargods", "--stargod-file"), ("astrolabe", "--astrolabe-file"),
                      ("yuanhun", "--yuanhun-file"), ("effects", "--effects-file")):
        if profile["present"].get(key):
            profile_flags += [flag, profile["files"][key]]
    models_dir = os.path.join(REPO, "sim", "models")
    cache_dir = os.path.abspath(args.cache_dir or os.path.join(
        os.path.dirname(os.path.abspath(args.panel_file)), "aoqi-lingchuwen-solve-cache"))
    try:
        load_write_utils().assert_outside_repo(cache_dir, label="求解缓存目录", repo_root=REPO)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    panel_missing = missing_panel_sids(pool, args.panel_file)
    panel_gate: dict[str, Any] = {
        "poolCount": len(pool),
        "missingCount": len(panel_missing),
        "missing": panel_missing[:30],
        "refreshCommand": panel_refresh_command(panel_missing, args) if panel_missing else None,
        "refreshAttempt": None,
        "fallbackAllowed": bool(getattr(args, "allow_panel_fallback", False)),
    }
    if panel_missing and getattr(args, "refresh_missing_panels", False) and not args.offline:
        cmd = [sys.executable, os.path.join(HERE, "aoqi-refresh.py"), "--need", "panels",
               "--panel-sids", ",".join(panel_missing),
               "--cache-dir", os.path.dirname(os.path.abspath(args.panel_file))]
        if getattr(args, "cdp", ""):
            cmd += ["--cdp", args.cdp]
        elif getattr(args, "headless", False):
            cmd += ["--headless"]
            if getattr(args, "chromium", ""):
                cmd += ["--chromium", args.chromium]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=max(30, int(args.solve_timeout)))
        panel_missing = missing_panel_sids(pool, args.panel_file)
        panel_gate["refreshAttempt"] = {"command": " ".join(shlex.quote(str(x)) for x in cmd),
                                        "returncode": r.returncode,
                                        "ok": r.returncode == 0 and not panel_missing,
                                        "missingAfter": panel_missing[:30]}
        panel_gate["missingCount"] = len(panel_missing)
        panel_gate["missing"] = panel_missing[:30]
        panel_gate["refreshCommand"] = panel_refresh_command(panel_missing, args) if panel_missing else None
    if panel_missing and not panel_gate["fallbackAllowed"]:
        reasons = [f"候选池缺少实际六维面板：{', '.join(panel_missing[:10])}"
                   + (f" 等 {len(panel_missing)} 只" if len(panel_missing) > 10 else "")]
        block_reasons = [{
            "code": "panel_gaps",
            "message": "候选池缺少实际六维面板，需刷新面板后重试",
            "missing": panel_missing[:30],
            "missingCount": len(panel_missing),
        }]
        result["ok"] = True
        result["blocked"] = True
        result["blockReasons"] = block_reasons
        result["prepare"] = {
            "stage": stage,
            "stageId": stage_id,
            "guard": guard,
            "attemptPolicy": policy,
            "panelGaps": panel_gate,
            "blockReasons": block_reasons,
        }
        result["summary"] = {"blockedReasons": reasons, "panelGaps": panel_gate}
        timings["prepareSec"] = round(time.time() - t0, 2)
        return
    if panel_missing:
        profile.setdefault("warnings", []).append(
            f"已按 --allow-panel-fallback 允许 {len(panel_missing)} 只缺面板候选回退图鉴基础值")
    pairs = valid_summon_pairs(owned_info, pool, models_dir)
    stage_pairs, stage_task_pairs, solve_tasks = prepare_solve_tasks(stage_obj, pairs)
    battle_seeds = parse_prepare_battle_seeds(args)
    seed_top_k = max(1, int(getattr(args, "seed_top_k", 1) or 1))
    work_dir = tempfile.mkdtemp(prefix="aoqi-lingchuwen-prepare-")
    solve_max_evals = int(getattr(args, "solve_max_evals", 0) or 0)
    solve_time_limit = int(getattr(args, "solve_time_limit", 0) or 0)
    solve_progress_every = int(getattr(args, "solve_progress_every", 0) or 0)
    solve_max_rounds = int(getattr(args, "solve_max_rounds", 0) or 0)

    use_cache = not bool(getattr(args, "no_solve_cache", False))
    cache_stats = {"enabled": use_cache, "dir": cache_dir, "hits": 0, "misses": 0}

    def solve_one(tag: str, pair: dict[str, Any] | None) -> dict[str, Any]:
        out_path = os.path.join(work_dir, f"solve-{tag}.json")
        cache_key = prepare_solve_cache_key(args, stage_obj, profile, pair)
        cache_file = os.path.join(cache_dir, f"{cache_key}.json")
        payload = None
        cache_hit = False
        if use_cache and os.path.isfile(cache_file):
            try:
                cached = json.load(open(cache_file, encoding="utf-8"))
                if (isinstance(cached, dict) and cached.get("key") == cache_key
                        and isinstance(cached.get("payload"), dict)
                        and solve_payload_cacheable(cached["payload"])):
                    payload = cached["payload"]
                    cache_hit = True
                    load_write_utils().atomic_write_json(out_path, payload, indent=1)
            except Exception:
                payload = None
        if payload is None:
            cmd, stream_prefix = build_solve_command(
                args, stage_file=stage_file if args.stage_file else None,
                stage_name=stage_name, profile_flags=profile_flags,
                battle_seeds=battle_seeds, seed_top_k=seed_top_k,
                stage_slots=stage_slots, out_path=out_path, tag=tag, pair=pair)
            payload = _run_json_command(cmd, out_path, solve_command_timeout(args),
                                        stream_prefix=stream_prefix)
            if use_cache and solve_payload_cacheable(payload):
                try:
                    os.makedirs(cache_dir, exist_ok=True)
                    load_write_utils().atomic_write_json(cache_file, {
                        "schema": "aoqi-lingchuwen-solve-cache/2",
                        "key": cache_key,
                        "createdAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "payload": payload,
                    }, indent=1)
                except Exception:
                    pass
        entry: dict[str, Any] = {
            "mode": "summon_pair" if pair else "baseline",
            "summonPair": ({"owner": pair["owner"], "contract": pair["contract"]}
                           if pair else None),
            "solveFile": out_path,
            "cacheHit": cache_hit,
            "cacheKey": cache_key,
        }
        if payload.get("__error"):
            entry["error"] = payload["__error"]
            err_text = str(payload["__error"])
            code = "model_assumption_exercised" if "占位假设" in err_text or "预剔除" in err_text else "solve_error"
            entry["blockReasons"] = [{"code": code, "message": err_text}]
            return entry
        results = payload.get("results") or []
        first = results[0] if results else {}
        seed_sweep = first.get("seed_sweep") if isinstance(first.get("seed_sweep"), dict) else {}
        aggregate = seed_sweep.get("aggregate") if isinstance(seed_sweep.get("aggregate"), dict) else {}
        affix_obj = first.get("ownAffix") if isinstance(first.get("ownAffix"), dict) else None
        affix_id = first.get("affix") if first.get("affix") is not None else getattr(args, "affix", None)
        if affix_obj is None and affix_id is not None:
            affix_obj = affix_info(affix_id)
        entry.update({
            "solutionFound": bool(payload.get("solution_found")),
            "verdict": payload.get("verdict"),
            "verdictNote": payload.get("verdict_note"),
            "lineup": first.get("state") or [],
            "res": first.get("res"),
            "affix": (int(affix_id) if affix_id is not None else 0),
            "ownAffix": affix_obj,
            "affixSearch": payload.get("affixSearch") or first.get("affix_search"),
            "poolSize": len(payload.get("pool") or []),
            "slots": payload.get("slots"),
            "summonPair": payload.get("summon_pair"),
            "poolTop": payload.get("pool_top"),
            "poolBeforeTop": payload.get("pool_before_top"),
            "blockReasons": payload.get("blockReasons") or [],
            "candidateStats": payload.get("candidateStats"),
            "assumptionExcluded": payload.get("assumptionExcluded") or [],
            "assumptionRetained": payload.get("assumptionRetained") or [],
            "stageAssumptionRisks": payload.get("stageAssumptionRisks") or [],
            "seedSweep": aggregate,
            "seedCount": int(aggregate.get("count") or len(seed_sweep.get("seeds") or []) or 0),
            "cleanCount": int(aggregate.get("cleanCount") or 0),
            "assumptionCount": int(aggregate.get("assumptionCount") or 0),
            "modelAssumptionUses": [
                {"seed": p.get("seed"), **(u or {})}
                for p in (seed_sweep.get("perSeed") or [])
                for u in (p.get("model_assumption_uses") or [])
            ],
        })
        return entry

    tasks = solve_tasks
    jobs = max(1, min(int(getattr(args, "solve_jobs", 4) or 4), len(tasks)))
    if jobs == 1:
        candidates = [solve_one(tag, pair) for tag, pair in tasks]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool_exec:
            candidates = list(pool_exec.map(lambda item: solve_one(*item), tasks))
    cache_stats["hits"] = sum(1 for c in candidates if c.get("cacheHit"))
    cache_stats["misses"] = sum(1 for c in candidates if not c.get("cacheHit"))
    chosen = choose_best_solve_candidate(candidates)
    comparison = [{
        "mode": c.get("mode"),
        "summonPair": c.get("summonPair"),
        "affix": c.get("affix"),
        "ownAffix": c.get("ownAffix"),
        "affixSearch": c.get("affixSearch"),
        "solutionFound": c.get("solutionFound"),
        "verdict": c.get("verdict"),
        "lineup": c.get("lineup"),
        "res": ({k: (c.get("res") or {}).get(k) for k in
                 ("winner", "alive_a", "alive_b", "rounds", "a_hp_frac", "damage_dealt_a", "score")}
                if c.get("res") else None),
        "seedSweep": c.get("seedSweep"),
        "cleanCount": c.get("cleanCount"),
        "assumptionCount": c.get("assumptionCount"),
        "verdictNote": c.get("verdictNote"),
        "blockReasons": c.get("blockReasons") or [],
        "candidateStats": c.get("candidateStats"),
        "error": c.get("error"),
        "solveFile": c.get("solveFile"),
        "cacheHit": c.get("cacheHit"),
    } for c in candidates]
    prepare = {
        "stage": stage,
        "stageId": stage_id,
        "teamId": NORMAL_STAGE_TEAMS[stage - 1],
        "guard": guard,
        "attemptPolicy": policy,
        "policy": str(getattr(args, "policy", "") or ""),
        "ownAffix": None,
        "validSummonPairs": [{"owner": p["owner"], "contract": p["contract"],
                              "ownerName": p.get("ownerName"), "contractName": p.get("contractName"),
                              "ownerPower": p.get("ownerPower"), "contractPower": p.get("contractPower")}
                             for p in pairs],
        "stageContracts": [{"owner": o, "contract": c} for o, c in stage_pairs],
        "solveLimits": {
            "maxEvals": solve_max_evals or None,
            "timeLimit": solve_time_limit or None,
            "progressEvery": solve_progress_every or None,
            "pruneAssumptionUses": bool(getattr(args, "solve_prune_assumption_uses", False)),
            "maxRounds": solve_max_rounds or None,
            "policy": str(getattr(args, "policy", "") or ""),
            "subprocessTimeout": solve_command_timeout(args),
        },
        "comparison": comparison,
        "simProfile": {
            "dir": profile["dir"],
            "present": profile["present"],
            "stale": profile["stale"],
            "warnings": profile["warnings"],
            "missingInPanels": profile["missingInPanels"][:20],
            "mismatchedPanels": (profile.get("mismatchedPanels") or [])[:20],
            "passedArgs": profile_flags,
        },
        "workDir": work_dir,
        "panelGaps": panel_gate,
        "solveCache": cache_stats,
    }
    result["prepare"] = prepare
    if chosen is None or not chosen.get("solutionFound"):
        assumption_bound = [c for c in candidates if c.get("verdict") == "incomplete_model"]
        failed_reasons = []
        for c in candidates:
            for br in c.get("blockReasons") or []:
                item = dict(br) if isinstance(br, dict) else {"code": "unknown", "message": str(br)}
                item["mode"] = c.get("mode")
                if item not in failed_reasons:
                    failed_reasons.append(item)
        if not failed_reasons:
            failed_reasons.append({
                "code": "no_qualifying_lineup",
                "message": "所有候选（普通阵与契约配对）均未找到可行解",
            })
        prepare["blockReasons"] = failed_reasons
        result["blockReasons"] = failed_reasons
        if assumption_bound:
            names = ", ".join(c.get("mode") or "?" for c in assumption_bound)
            prepare["failureCode"] = "incomplete_model"
            raise RuntimeError(f"候选在多种子复评中触发占位模型（incomplete_model）：{names}")
        failure_code, failure_message = classify_prepare_failure(candidates, failed_reasons)
        prepare["failureCode"] = failure_code
        prepare["retryable"] = failure_code == "incomplete_seed_sweep"
        raise RuntimeError(failure_message)
    chosen_affix = chosen.get("affix")
    if chosen_affix is None:
        chosen_affix = int(args.affix) if getattr(args, "affix", None) is not None else 0
    chosen_affix = int(chosen_affix)
    chosen_own_affix = chosen.get("ownAffix") if isinstance(chosen.get("ownAffix"), dict) else affix_info(chosen_affix)
    prepare["affix"] = chosen_affix
    prepare["ownAffix"] = chosen_own_affix
    prepare["affixSearch"] = chosen.get("affixSearch")
    prepare["chosen"] = {
        "mode": chosen.get("mode"),
        "summonPair": chosen.get("summonPair"),
        "lineup": chosen.get("lineup"),
        "affix": chosen_affix,
        "ownAffix": chosen_own_affix,
        "res": comparison[candidates.index(chosen)]["res"] if chosen in candidates else None,
    }
    if stage_task_pairs:
        baseline_found = False
        pair_found = sum(1 for c in candidates if c.get("solutionFound"))
        pair_candidate_count = len(stage_task_pairs)
    else:
        baseline_found = bool(candidates[0].get("solutionFound"))
        pair_found = sum(1 for c in candidates[1:] if c.get("solutionFound"))
        pair_candidate_count = len(pairs)
    prepare["comparisonSummary"] = {
        "baselineFound": baseline_found,
        "pairCandidates": pair_candidate_count,
        "pairFound": pair_found,
        "chosenMode": chosen.get("mode"),
        "battleSeeds": battle_seeds,
        "selectionOrder": "solutionFound > cleanAllSeeds > winner==A > alive_a > a_hp_frac > -rounds > damage_dealt_a > score",
    }

    lineup_obj = {stage_id: [[int(c), str(s)] for c, s in chosen["lineup"]]}
    lineup_path = os.path.join(work_dir, "lineup.json")
    load_write_utils().atomic_write_json(lineup_path, lineup_obj, indent=2)
    confirm_out = os.path.join(work_dir, "confirm.json")
    confirm_cmd, confirm_prefix = build_confirm_command(
        args, stage_file=stage_file if args.stage_file else None,
        stage_name=stage_name, profile_flags=profile_flags,
        battle_seeds=battle_seeds, stage_slots=stage_slots,
        out_path=confirm_out, chosen_pair=chosen.get("summonPair"),
        affix=chosen_affix)
    confirm_timeout = max(int(args.solve_timeout),
                          int(getattr(args, "confirm_time_limit", 0) or 0) + 30)
    payload = _run_json_command(confirm_cmd, confirm_out, confirm_timeout,
                                stream_prefix=confirm_prefix)
    if payload.get("__error"):
        raise RuntimeError(f"本地确认失败：{payload['__error']}")
    confirmed = bool(payload.get("confirmed"))
    prepare["confirm"] = build_prepare_confirm_summary(payload, confirm_out)
    if not confirmed:
        confirm_reasons = []
        if payload.get("verdict"):
            confirm_reasons.append({
                "code": str(payload.get("verdict")),
                "message": f"本地确认未通过：{payload.get('verdict')}",
                "verdict": payload.get("verdict"),
            })
        if payload.get("replay_issues"):
            confirm_reasons.append({
                "code": "replay_gate_failed",
                "message": "回放门禁结果强校验未通过",
                "issues": payload.get("replay_issues"),
            })
        if payload.get("model_gaps"):
            confirm_reasons.append({
                "code": "model_gaps",
                "message": "模型缺口阻断确认",
                "modelGaps": payload.get("model_gaps"),
            })
        if payload.get("rule_gaps"):
            confirm_reasons.append({
                "code": "rule_gaps",
                "message": "关卡规则缺口阻断确认",
                "ruleGaps": payload.get("rule_gaps"),
            })
        if payload.get("panel_gaps"):
            confirm_reasons.append({
                "code": "panel_gaps",
                "message": "面板缺口阻断确认",
                "panelGaps": payload.get("panel_gaps"),
            })
        if payload.get("sensitivity_safe") is False:
            if payload.get("sensitivity_incomplete"):
                confirm_reasons.append({
                    "code": "sensitivity_incomplete",
                    "message": "敌方攻击敏感性复测未在预算/时限内完成",
                    "skipped": payload.get("skipped_sensitivity"),
                })
            elif not payload.get("sensitivity_skipped_reason"):
                confirm_reasons.append({
                    "code": "sensitivity_failed",
                    "message": "敌方攻击敏感性检查未通过",
                    "sensitivity": payload.get("enemy_attack_sensitivity"),
                })
        if not confirm_reasons:
            confirm_reasons.append({
                "code": "confirm_failed",
                "message": f"本地确认未通过：{payload.get('verdict')}",
                "verdict": payload.get("verdict"),
            })
        prepare["blockReasons"] = confirm_reasons
        result["blockReasons"] = confirm_reasons
        raise RuntimeError(f"本地确认未通过：{payload.get('verdict')}")

    formation = lineup_to_ps(chosen["lineup"], owned_info.get("pet_by_sid") or {})
    prepare["formationPreview"] = formation
    if formation.get("missingPetIds"):
        raise RuntimeError("缺少上阵精灵实例 id，无法生成阵型串：" + ", ".join(formation["missingPetIds"]))
    ps_q = shlex.quote(formation["ps"])
    set_formation_out = os.path.join(DEFAULT_ARTIFACT_DIR, "aoqi-set-formation.json")
    fight_out = os.path.join(DEFAULT_ARTIFACT_DIR, "aoqi-lingchuwen-fight.json")
    affix_q = str(chosen_affix)
    prepare["nextSteps"] = {
        "setFormationPreview": f"python3 scripts/aoqi-newbietraining.py --op set-formation --ps {ps_q} --affix {affix_q} --out {shlex.quote(set_formation_out)}",
        "setFormationApply": f"python3 scripts/aoqi-newbietraining.py --op set-formation --ps {ps_q} --affix {affix_q} --apply --user-said '<用户原话>' --out {shlex.quote(set_formation_out)}",
        "fightPreview": f"python3 scripts/aoqi-lingchuwen.py --op fight --stage {stage} --out {shlex.quote(fight_out)}",
        "fightApply": f"python3 scripts/aoqi-lingchuwen.py --op fight --stage {stage} --apply --user-said '<用户原话>' --out {shlex.quote(fight_out)}",
    }
    result["ok"] = True
    result["summary"] = {
        "stage": stage,
        "mode": chosen.get("mode"),
        "confirmed": True,
        "ps": formation["ps"],
        "affix": chosen_affix,
        "ownAffix": chosen_own_affix,
        "comparisonSummary": prepare["comparisonSummary"],
        "simProfileStale": profile["stale"],
        "simProfileWarnings": profile["warnings"],
        "solveCache": cache_stats,
        "modelAssumptions": payload.get("model_assumptions"),
        "confirmSeedSweep": payload.get("seed_sweep"),
        "confirmEvalGuard": payload.get("evalGuard"),
        "confirmSensitivity": {
            "safe": payload.get("sensitivity_safe"),
            "incomplete": payload.get("sensitivity_incomplete"),
            "skippedReason": payload.get("sensitivity_skipped_reason"),
        },
    }
    timings["prepareSec"] = round(time.time() - t0, 2)


def load_fallback_module():
    path = os.path.join(HERE, "aoqi-newbietraining-fallback.py")
    spec = importlib.util.spec_from_file_location("newbietraining_fallback_lcw", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def enemy_units_for_calibration(stage: dict[str, Any], log_obs: dict[str, Any], models_dir: str) -> tuple[list[dict[str, Any]], list[str]]:
    """把日志敌方观测映射到关卡已有条目（按 raceId/cell），避免同名模型产生重复格位。"""
    fb = load_fallback_module()
    try:
        resolved, _ = fb.enemy_units_from_log_observations(log_obs)
    except Exception as exc:
        raise RuntimeError(f"解析战报敌方观测失败：{type(exc).__name__}: {exc}") from exc
    resolved_by_obs: dict[tuple[Any, Any], dict[str, Any]] = {}
    for u in resolved or []:
        if not isinstance(u, dict):
            continue
        key = (u.get("cell"), str(u.get("raceId")) if u.get("raceId") is not None else None)
        resolved_by_obs.setdefault(key, u)
    entries = [e for e in (stage.get("enemy") or []) if isinstance(e, dict)]
    out: list[dict[str, Any]] = []
    missing: list[str] = []
    seen: set[tuple[int, str]] = set()
    for obs in log_obs.get("units") or []:
        if not isinstance(obs, dict) or obs.get("cell") is None:
            continue
        cell = int(obs["cell"])
        race = str(obs.get("raceId")) if obs.get("raceId") is not None else ""
        match = [e for e in entries if str(e.get("raceId") or "") == race and race]
        exact = [e for e in match if int(e.get("cell", -1)) == cell]
        entry = (exact or match or [e for e in entries if int(e.get("cell", -1)) == cell])[0] if entries else None
        sid = str(entry.get("sid")) if entry and entry.get("sid") else None
        if not sid or not os.path.isfile(os.path.join(models_dir, f"{sid}.json")):
            fallback = resolved_by_obs.get((cell, race)) or resolved_by_obs.get((cell, None))
            if fallback and fallback.get("sid") and os.path.isfile(os.path.join(models_dir, f"{fallback['sid']}.json")):
                sid = str(fallback["sid"])
        if not sid:
            missing.append(f"cell={cell} raceId={race} name={obs.get('name')!r}")
            continue
        key = (cell, sid)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "slot": cell + 1, "cell": cell,
            "raceId": obs.get("raceId") if obs.get("raceId") is not None else (entry or {}).get("raceId"),
            "sid": sid, "name": str(obs.get("name") or ""), "attr": "",
            "job": None, "pos": None, "modelExists": True, "source": "server_br+stage",
        })
    return out, missing


def run_calibrate(args, result: dict[str, Any], timings: dict[str, float]) -> None:
    """本地只读校准：从 fight 输出的 writeResponse.br 反推敌方面板/初始气势并生成本地关卡副本。"""
    t0 = time.time()
    stage = normalize_stage(args.stage)
    if stage is None:
        raise RuntimeError("--op calibrate 需要 --stage 1..15")
    if not args.fight_file:
        raise RuntimeError("--op calibrate 需要 --fight-file（--op fight 的输出 JSON）")
    if not os.path.isfile(args.fight_file):
        raise RuntimeError(f"找不到战斗输出：{args.fight_file}")
    stage_name = f"wen{stage}"
    stage_file = args.stage_file or os.path.join(REPO, "sim", "stages", f"{stage_name}.json")
    if not os.path.isfile(stage_file):
        raise RuntimeError(f"找不到关卡文件：{stage_file}")
    base = _read_json_strict(stage_file, "关卡文件")
    if not isinstance(base, dict):
        raise RuntimeError(f"关卡文件必须是 JSON 对象：{stage_file}")
    fight_doc = _read_json_strict(args.fight_file, "战斗输出文件")
    fb = load_fallback_module()
    br = fb.extract_raw_br(fight_doc)
    if not isinstance(br, dict):
        raise RuntimeError("战斗输出缺少 writeResponse.br，无法校准")
    enemy_obs = fb.extract_enemy_observations(br)
    own_obs = fb.extract_own_observations(br)
    if not enemy_obs.get("found"):
        raise RuntimeError("服务端战报中没有敌方观测数据")
    models_dir = os.path.join(REPO, "sim", "models")
    cal_contracts: list[dict[str, str]] = []
    cal_contract_issues: list[dict[str, Any]] = []
    owned_path = args.owned_file if args.owned_file and os.path.isfile(args.owned_file) else None
    if owned_path:
        oc = load_owned_contracts_module()
        try:
            owned_info = oc.load_owned_contracts(owned_path)
        except Exception as exc:
            raise RuntimeError(f"读取拥有清单契约失败：{owned_path}：{type(exc).__name__}: {exc}") from exc
        if not owned_info.get("available"):
            raise RuntimeError(f"无法解析拥有清单契约：{owned_path}")
        cal_contracts, cal_contract_issues = _active_own_contracts_from_br(br, own_obs, owned_info)
    units, missing = enemy_units_for_calibration(base, enemy_obs, models_dir)

    base_for_fallback = json.loads(json.dumps(base, ensure_ascii=False))
    fb_rule = base_for_fallback.setdefault("rule", {})
    fb_rule.pop("cycle_first_side", None)
    fb_rule["turn_mode"] = "all"
    calibrated, d1 = fb.calibrate_existing_stage(
        base_for_fallback, units, enemy_obs, own_obs=own_obs, log_br=br)
    rule = calibrated.setdefault("rule", {})
    rule.pop("cycle_first_side", None)
    rule["turn_mode"] = "all"
    rule["first_side"] = "B"
    d1 = list(d1 or []) + [
        {"sid": None, "field": "rule.turn_mode", "before": None, "after": "all",
         "source": "服务端 csn 为大回合号，每个大回合全部存活单位按站位各行动一次"},
        {"sid": None, "field": "rule.first_side", "before": None, "after": "B",
         "source": "服务端每个站位槽主行动由敌方 B 方先手"},
    ]
    calibrated, d2 = fb.align_enemy_panel_life_with_battle_start(
        calibrated, enemy_obs, units)
    panel_file = args.panel_file if args.panel_file and os.path.isfile(args.panel_file) else None
    if panel_file:
        profile_dir = args.sim_profile_dir or os.path.join(os.path.dirname(panel_file), "aoqi-sim-profile")
        profile_data: dict[str, Any] = {}
        for name, fname in (("effects", "effects.json"), ("stargods", "stargods.json")):
            path = os.path.join(profile_dir, fname)
            if os.path.isfile(path):
                profile_data[name] = _read_json_strict(path, f"养成档案 {fname}")
        own_chance = fb.build_own_chance_map(profile_data.get("effects"), profile_data.get("stargods"),
                                             affix_id=args.affix)
        if args.affix is not None:
            calibrated["own_affix"] = int(args.affix)
        calibrated, d3 = fb.infer_enemy_build_from_battle_log(
            calibrated, enemy_obs, own_obs, br, own_panel_file=panel_file,
            allow_single_sample=True, own_chance=own_chance)
    else:
        d3 = []
    if cal_contracts:
        calibrated["own_contracts"] = cal_contracts
        calibrated["ownContractsSource"] = "battleLog+owned"
    calibrated["calibratedFrom"] = {
        "fightFile": os.path.abspath(args.fight_file),
        "fightFileSha256": _sha256_file(args.fight_file),
        "stageFile": os.path.abspath(stage_file),
        "battleId": enemy_obs.get("battleId"),
        "serverWin": br.get("win"),
        "note": "账号私有校准副本，禁止提交到公开仓库",
    }
    calibrated_out = args.calibrated_out or os.path.join(
        DEFAULT_ARTIFACT_DIR, f"aoqi-lingchuwen-stage{stage}-calibrated.json")
    wu = load_write_utils()
    calibrated_out = wu.assert_outside_repo(calibrated_out, label="校准关卡", repo_root=REPO)
    wu.atomic_write_json(calibrated_out, calibrated, indent=2)

    state_file_out = ""
    raw_state = fight_doc.get("stateAfter") or fight_doc.get("stateBefore") if isinstance(fight_doc, dict) else None
    if isinstance(raw_state, dict) and "passed" in raw_state:
        state_file_out = wu.assert_outside_repo(
            os.path.splitext(calibrated_out)[0] + ".state.json", label="状态文件", repo_root=REPO)
        wu.atomic_write_json(state_file_out, raw_state, indent=2)

    inference = calibrated.get("enemy_inference") or {}
    inference_summary = {}
    for sid, info in (inference.get("units") or {}).items():
        fields = info.get("fields") or {}
        inference_summary[sid] = {
            "status": info.get("status"),
            "fields": {k: {"value": v.get("value"), "samples": v.get("samples"),
                           "method": v.get("method"), "adopted": v.get("adopted")}
                       for k, v in fields.items() if isinstance(v, dict)},
        }
    enemy_summary = [{"cell": int(e["cell"]), "sid": str(e["sid"]),
                      "raceId": e.get("raceId"), "panelLife": (calibrated.get("enemy_panel") or {}).get(str(e["sid"]), {}).get("life")}
                     for e in calibrated.get("enemy") or [] if isinstance(e, dict)]
    diffs = list(d1 or []) + list(d2 or []) + list(d3 or [])
    state_arg = f" --state-file {shlex.quote(state_file_out)}" if state_file_out else ""
    cal_q = shlex.quote(calibrated_out)
    result["stage"] = stage
    result["teamId"] = NORMAL_STAGE_TEAMS[stage - 1]
    result["calibrate"] = {
        "stageFile": os.path.abspath(stage_file),
        "fightFile": os.path.abspath(args.fight_file),
        "calibratedStageFile": calibrated_out,
        "stateFile": state_file_out or None,
        "battleId": enemy_obs.get("battleId"),
        "serverWin": br.get("win"),
        "enemyCount": len(enemy_summary),
        "enemy": enemy_summary,
        "missingEnemyUnits": missing,
        "enemyInference": inference_summary,
        "ownContracts": cal_contracts,
        "ownContractIssues": cal_contract_issues,
        "opening": calibrated.get("opening"),
        "modelGaps": calibrated.get("model_gaps"),
        "diffs": diffs,
    }
    result["ok"] = True
    result["summary"] = {
        "stage": stage,
        "battleId": enemy_obs.get("battleId"),
        "enemyCount": len(enemy_summary),
        "missingEnemyUnits": len(missing),
        "diffCount": len(diffs),
        "calibratedStageFile": calibrated_out,
        "stateFile": state_file_out or None,
    }
    cal_profile = resolve_sim_profile(args)
    cal_profile_flags = _sim_profile_flags_cli(cal_profile)
    cal_profile_suffix = f" {cal_profile_flags}" if cal_profile_flags else ""
    result["nextSteps"] = {
        "replayGate": (
            f"python3 sim/replay_gate.py --battle-log {shlex.quote(os.path.abspath(args.fight_file))}"
            f" --stage-file {cal_q} --panel-file {shlex.quote(args.panel_file)}"
            f" --owned-file {shlex.quote(args.owned_file)}{cal_profile_suffix}"
            f" --out {shlex.quote(os.path.join(DEFAULT_ARTIFACT_DIR, 'aoqi-replay-gate.json'))}"
        ),
        "preparePreview": (
            f"python3 scripts/aoqi-lingchuwen.py --op prepare --stage {stage}{state_arg}"
            f" --stage-file {cal_q} --replay-file {shlex.quote(os.path.join(DEFAULT_ARTIFACT_DIR, 'aoqi-replay-gate.json'))}"
            f" --own-file {shlex.quote(args.own_file)}"
            f" --panel-file {shlex.quote(args.panel_file)} --owned-file {shlex.quote(args.owned_file)}"
            f" --out {shlex.quote(os.path.join(DEFAULT_ARTIFACT_DIR, 'aoqi-lingchuwen-prepare.json'))}"
        ),
    }
    timings["calibrateSec"] = round(time.time() - t0, 2)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="全民挑战·温（lingchuwen，5955）标准接口包装")
    ap.add_argument("--op", choices=["info", "fight", "restart", "prepare", "calibrate"], default="info",
                    help="操作：info 只读状态（默认）/ fight 挑战普通阵 / restart 重置最近通关普通阵 / prepare 本地求解确认与阵型预览 / calibrate 用战报校准本地关卡")
    ap.add_argument("--fight-file", default="", help="calibrate 必填：--op fight 的输出 JSON（含 writeResponse.br）")
    ap.add_argument("--calibrated-out", default="", help="calibrate 输出校准关卡路径（默认 ../aoqi-lingchuwen-artifacts/aoqi-lingchuwen-stageN-calibrated.json，必须放仓库外）")
    ap.add_argument("--stage", type=int, default=None, help="普通挑战第 1..15 阵（fight/restart/prepare 必填）")
    ap.add_argument("--stage-file", default="", help="prepare 可选：仓库外关卡 JSON 覆盖 sim/stages/wenN.json")
    ap.add_argument("--replay-file", default="", help="prepare 可选：sim/replay_gate.py 输出 JSON（校准关卡必填且需 ok=true）")
    ap.add_argument("--own-file", default=DEFAULT_OWN_FILE, help="prepare 候选池 JSON（默认 ../aoqi-own-pool.json）")
    ap.add_argument("--panel-file", default=DEFAULT_PANEL_FILE, help="prepare 实际面板 JSON（默认 ../aoqi-own-panels.json）")
    ap.add_argument("--owned-file", default=DEFAULT_OWNED_FILE, help="prepare 拥有清单 aoqi-owned.json")
    ap.add_argument("--sim-profile-dir", default="", help="账号养成档案目录（默认取 panel-file 同目录下的 aoqi-sim-profile）")
    ap.add_argument("--pool-top", type=int, default=20, help="prepare 求解候选池按战力预筛前 N 只（默认 20）")
    ap.add_argument("--restarts", type=int, default=8, help="prepare 传给 solve.py 的重启次数（默认 8）")
    ap.add_argument("--battle-seeds", default="1,2,3",
                    help="prepare 多种子复评种子（逗号分隔，默认 1,2,3；求解与确认共用）")
    ap.add_argument("--seed-top-k", type=int, default=1,
                    help="prepare 传给 solve.py 的 --seed-top-k（默认 1）")
    ap.add_argument("--solve-timeout", type=int, default=180, help="prepare 单次求解/确认子进程超时秒数（默认 180）")
    ap.add_argument("--solve-jobs", type=int, default=4, help="prepare 并行求解普通阵/各契约配对的进程数（默认 4）")
    ap.add_argument("--solve-max-evals", type=int, default=0,
                    help="透传 solve.py --max-evals，整轮求解最多模拟场次（0 不限）")
    ap.add_argument("--solve-time-limit", type=int, default=0,
                    help="透传 solve.py --time-limit，整轮墙钟时限秒（0 不限，含多 seed 复评）")
    ap.add_argument("--solve-progress-every", type=int, default=0,
                    help="透传 solve.py --progress-every，并实时转发求解进度到 stderr（0 关闭）")
    ap.add_argument("--solve-prune-assumption-uses", action="store_true",
                    help="透传 solve.py --prune-assumption-uses，首次触发占位假设即剪枝该场")
    ap.add_argument("--solve-max-rounds", type=int, default=0,
                    help="透传 solve.py --max-rounds，清场回合上限（0 用 solve 默认 30）")
    ap.add_argument("--confirm-max-evals", type=int, default=0,
                    help="透传 confirm.py --max-evals，多 stage/seed 确认任务上限（0 不限）")
    ap.add_argument("--confirm-time-limit", type=int, default=0,
                    help="透传 confirm.py --time-limit，多 seed 确认墙钟时限秒（0 不限）")
    ap.add_argument("--confirm-progress-every", type=int, default=0,
                    help="透传 confirm.py --progress-every，并实时转发确认进度到 stderr（0 关闭）")
    ap.add_argument("--policy", default="column", choices=["kill", "threat", "soul", "random", "column"],
                    help="求解与确认共用的目标选择策略（默认 column，与确认服务端日志口径一致）")
    ap.add_argument("--affix", type=int, default=None, choices=list(range(10)),
                    help="百变阵加成 id：0=无，1..9 固定；省略时求解比较 1..9 自动选择并传给确认")
    ap.add_argument("--cache-dir", default="", help="prepare 求解缓存目录（默认 panel-file 同目录 aoqi-lingchuwen-solve-cache，必须仓库外）")
    ap.add_argument("--no-solve-cache", action="store_true", help="prepare 不使用求解缓存（强制重算）")
    ap.add_argument("--refresh-missing-panels", action="store_true", help="prepare 在求解前按缺失候选池 sid 定点刷新实际面板（需已登录浏览器）")
    ap.add_argument("--allow-panel-fallback", action="store_true", help="prepare 允许缺实际面板的候选回退图鉴基础值（默认明确阻断）")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--confirm-file", default="", help="fight --apply 必填：sim/confirm.py 输出 JSON（verdict=confirmed 且含 wen<阵位>）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--offline", action="store_true", help="离线模式：仅加载模拟状态/文件，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（含 p2/ft/po/pg/b0...，可含 gold）")
    ap.add_argument("--owned", default="", help="未使用，保留与其它账号脚本一致的参数位")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 的默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="写回包/状态等待毫秒数")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    for name in ("solve_max_evals", "solve_time_limit", "solve_progress_every", "solve_max_rounds",
                 "confirm_max_evals", "confirm_time_limit", "confirm_progress_every"):
        if int(getattr(args, name, 0) or 0) < 0:
            print(f"错误：--{name.replace('_', '-')} 不能为负数", file=sys.stderr)
            return 2
    wu = load_write_utils()
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and args.op in ("prepare", "calibrate"):
        print(f"错误：--op {args.op} 是只读本地流程，不支持 --apply", file=sys.stderr)
        return 2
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
    local_confirm_summary: dict[str, Any] = {}
    if args.op == "fight" and args.apply:
        want_stage = f"wen{normalize_stage(args.stage)}"
        ok_confirm, confirm_issues, local_confirm_summary = wu.validate_local_confirm_file(args.confirm_file, [want_stage])
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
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
        "localConfirm": local_confirm_summary,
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
        if args.op == "prepare":
            run_prepare(args, result, timings)
            result["ok"] = bool(result.get("ok"))
        elif args.op == "calibrate":
            run_calibrate(args, result, timings)
            result["ok"] = bool(result.get("ok"))
        elif args.offline:
            if not args.state_file:
                result["errors"].append("--offline 需要 --state-file")
                result["ok"] = False
                raise RuntimeError("offline state file missing")
            raw_state = _read_json_strict(args.state_file, "离线状态文件")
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

        if args.op not in ("prepare", "calibrate"):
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
                    result["errors"].append(
                        f"写请求执行异常：{write_eval_error}；结果不确定，已停止，禁止自动重试"
                    )
                wu_status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
                if wu_status["ok"]:
                    result["writeOk"] = 1
                elif wu_status["ambiguous"]:
                    result["ambiguousWrite"] = 1
                # 写请求已可能到达服务端即记为已发，避免回读异常时误判为未写。
                result["applied"] = bool(wu_status["ok"] or wu_status["ambiguous"])

                # 无论回包是否明确，只要发出过写请求就尝试回读一次（不重复发送写请求）。
                after_state = None
                if client is not None:
                    try:
                        t0 = time.time()
                        after_wrap = client.eval(build_state_js(args.wait_ms))
                        timings["stateAfterSec"] = round(time.time() - t0, 2)
                    except Exception as exc:
                        result["readbackError"] = f"{type(exc).__name__}: {exc}"
                        result["errors"].append(
                            f"写后回读异常：{result['readbackError']}；已停止，禁止自动重试"
                        )
                    else:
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
                    result["errors"].append("写后回读失败：客户端不可用")
                result["stateAfter"] = after_state

                if isinstance(after_state, dict):
                    outcome = evaluate_outcome(args.op, int(plan["stage"]), state, after_state, resp)
                    result["won"] = outcome["won"]
                    result["verified"] = outcome["verified"]
                    result["verifiedByReadback"] = outcome["verifiedByReadback"]
                    for err in outcome["errors"]:
                        result["errors"].append(err)
                    result["applied"] = bool(
                        result.get("applied") or outcome["writeResponseOk"] or outcome["verifiedByReadback"]
                    )
                    if outcome["verifiedByReadback"]:
                        result["ambiguousConfirmedWrite"] = 1
                    result["ok"] = bool(outcome["verified"] and not outcome["errors"])
                else:
                    result["verified"] = False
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
    elif args.op == "prepare":
        if result.get("blocked"):
            print("阻断：" + "；".join((result.get("summary") or {}).get("blockedReasons") or []))
        elif result.get("ok"):
            prep = result.get("prepare") or {}
            summary = result.get("summary") or {}
            affix = summary.get("ownAffix") or {}
            print(f"全民挑战·温 第 {summary.get('stage')} 阵本地预检：确认 confirmed，"
                  f"方案 {summary.get('mode')}，阵型串 {summary.get('ps')}，"
                  f"百变阵加成 {affix.get('id', 0)}({affix.get('desc', '')})")
            if prep.get("comparisonSummary"):
                cs = prep["comparisonSummary"]
                print(f"配对比较：普通阵 {'可行' if cs.get('baselineFound') else '未找到'}，"
                      f"契约配对 {cs.get('pairFound')}/{cs.get('pairCandidates')} 可行，"
                      f"选中 {cs.get('chosenMode')}")
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
    elif args.op == "calibrate":
        if result.get("ok"):
            s = result.get("summary") or {}
            print(f"全民挑战·温 第 {s.get('stage')} 阵战报校准：敌方 {s.get('enemyCount')} 只，"
                  f"缺失 {s.get('missingEnemyUnits')} 只，差异 {s.get('diffCount')} 项")
            print(f"校准关卡：{s.get('calibratedStageFile')}")
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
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
    if args.op not in ("prepare", "calibrate") and result.get("errors") and not (args.apply and result.get("ok")):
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
