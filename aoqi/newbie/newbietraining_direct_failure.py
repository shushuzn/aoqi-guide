"""逐梦之途直接挑战失败后的本地回退编排。

由 `aoqi.newbie.newbietraining` 兼容导出，供挑战闭环在失败后触发校准与求解。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import Any

from .newbietraining_config import HERE, REPO, ConfigError, map_progress


def time_budget_exhausted(started_at: float, limit_sec: float, now: float | None = None) -> bool:
    """判断是否达到单批次时间上限；limit_sec<=0 表示不限制。"""
    limit = max(0.0, float(limit_sec or 0))
    if limit <= 0:
        return False
    return ((time.time() if now is None else float(now)) - float(started_at)) >= limit


def derive_direct_failure_context(state_raw: Any, stages: dict[int, list[dict[str, Any]]]) -> dict[str, Any]:
    """按挑战前状态与关卡配置定位直接单次挑战失败的关卡，供本地模拟校准使用。"""
    if not isinstance(state_raw, dict):
        raise ConfigError("挑战前状态为空，无法定位失败关卡")
    try:
        map_id = int(state_raw.get("curm"))
        node_id = int(state_raw.get("curn"))
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"挑战前状态缺少 curm/curn：{state_raw.get('curm')!r}/{state_raw.get('curn')!r}") from exc
    nodes = stages.get(map_id)
    if not nodes:
        raise ConfigError(f"不存在地图 {map_id} 的关卡配置")
    node = next((n for n in nodes if int(n.get("nodeId") or 0) == node_id), None)
    if node is None:
        raise ConfigError(f"地图 {map_id} 不存在节点 {node_id}")
    node_index = int(node.get("nodeIndex") or 0) - 1
    levels = list(node.get("levels") or [])
    prog = map_progress(state_raw, map_id, node_index)
    if prog < 0 or prog >= len(levels):
        raise ConfigError(f"地图 {map_id} 节点 {node_id} 当前进度无法定位待挑战小关：progress={prog}, levels={len(levels)}")
    lvl = levels[prog] or {}
    level_type = int(lvl.get("levelType") or 0)
    params = str(lvl.get("typeParams") or "").strip()
    enemy_team_id = int(params) if level_type in (1, 5) and params.isdigit() and int(params) > 0 else None
    return {
        "mapId": map_id,
        "nodeId": node_id,
        "nodeName": node.get("name") or "",
        "levelIndex": prog + 1,
        "levelId": lvl.get("levelId"),
        "levelType": level_type,
        "typeParams": params,
        "enemyTeamId": enemy_team_id,
        "stageId": f"newbietraining-m{map_id}n{node_id}l{prog + 1}",
    }


def direct_failure_paths(out_path: str, battle_log_dir: str | None = None) -> dict[str, str]:
    """生成直接单次挑战失败后的仓库外日志/敌队/回退输出路径。"""
    base_dir = os.path.dirname(os.path.abspath(out_path))
    if os.path.commonpath([REPO, base_dir]) == REPO:
        base_dir = os.path.dirname(REPO)
    stem = os.path.splitext(os.path.basename(out_path))[0]
    log_dir = os.path.abspath(battle_log_dir) if battle_log_dir else os.path.join(base_dir, f"{stem}-battlelogs")
    if os.path.commonpath([REPO, log_dir]) == REPO:
        log_dir = os.path.join(base_dir, f"{stem}-battlelogs")
    return {
        "baseDir": base_dir,
        "logDir": log_dir,
        "enemyTeamPath": os.path.join(base_dir, f"{stem}-enemy.json"),
        "fallbackOut": os.path.join(base_dir, f"{stem}-fallback.json"),
        "fallbackStage": os.path.join(base_dir, f"{stem}.stage.json"),
    }


def direct_failure_fallback_command(
    result_path: str,
    paths: dict[str, str],
    *,
    enemy_team_path: str | None = None,
    battle_log_path: str | None = None,
) -> list[str]:
    """构造直接单次挑战失败后的本地模拟校准命令。"""
    script = os.path.join(HERE, "aoqi-newbietraining-fallback.py")
    cmd = [
        sys.executable, script,
        "--result", result_path,
        "--out", paths["fallbackOut"],
        "--stage-out", paths["fallbackStage"],
    ]
    if enemy_team_path:
        cmd.extend(["--enemy-team", enemy_team_path])
    if battle_log_path:
        cmd.extend(["--battle-log", battle_log_path])
    return cmd


def start_direct_failure_fallback(
    result_path: str,
    paths: dict[str, str],
    *,
    enemy_team_path: str | None = None,
    battle_log_path: str | None = None,
) -> dict[str, Any]:
    """挑战失败后异步启动本地回退，立即返回让外层进程在战斗结果落盘后退出。"""
    cmd = direct_failure_fallback_command(
        result_path, paths, enemy_team_path=enemy_team_path, battle_log_path=battle_log_path)
    log_path = paths["fallbackOut"] + ".log"
    out: dict[str, Any] = {
        "triggered": True,
        "status": "running",
        "mode": "background",
        "out": paths["fallbackOut"],
        "stagePath": paths["fallbackStage"],
        "enemyTeamPath": enemy_team_path,
        "battleLogPath": battle_log_path,
        "command": cmd,
        "logPath": log_path,
    }
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        log_file = open(log_path, "ab")
        try:
            proc = subprocess.Popen(
                cmd, cwd=REPO, stdin=subprocess.DEVNULL, stdout=log_file,
                stderr=subprocess.STDOUT, start_new_session=True,
            )
        finally:
            log_file.close()
    except OSError as exc:
        out.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        return out
    out["pid"] = proc.pid
    return out


def run_direct_failure_fallback(
    result_path: str,
    paths: dict[str, str],
    *,
    enemy_team_path: str | None = None,
    battle_log_path: str | None = None,
    timeout: float = 240.0,
) -> dict[str, Any]:
    """直接单次挑战失败后自动调用本地模拟校准回退，只读账号数据、不发游戏写请求。"""
    cmd = direct_failure_fallback_command(
        result_path, paths, enemy_team_path=enemy_team_path, battle_log_path=battle_log_path)
    out: dict[str, Any] = {
        "triggered": True,
        "out": paths["fallbackOut"],
        "stagePath": paths["fallbackStage"],
        "enemyTeamPath": enemy_team_path,
        "battleLogPath": battle_log_path,
        "command": cmd,
    }
    try:
        proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=float(timeout))
    except subprocess.TimeoutExpired as exc:
        out.update({
            "status": "timeout",
            "error": f"本地模拟校准超过 {timeout}s",
            "stdoutTail": str(exc.stdout or "")[-1000:],
            "stderrTail": str(exc.stderr or "")[-1000:],
        })
        return out
    except OSError as exc:
        out.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        return out
    out["returncode"] = proc.returncode
    out["stdoutTail"] = (proc.stdout or "")[-1000:]
    out["stderrTail"] = (proc.stderr or "")[-1000:]
    fallback_doc: dict[str, Any] = {}
    if os.path.exists(paths["fallbackOut"]):
        try:
            with open(paths["fallbackOut"], encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                fallback_doc = loaded
        except (OSError, json.JSONDecodeError) as exc:
            out["parseError"] = f"{type(exc).__name__}: {exc}"
    if fallback_doc:
        sim = fallback_doc.get("sim") if isinstance(fallback_doc.get("sim"), dict) else {}
        out.update({
            "stageSource": fallback_doc.get("stageSource"),
            "sim": {
                "status": sim.get("status"),
                "outPath": sim.get("outPath"),
                "reason": sim.get("reason"),
                "error": sim.get("error"),
                "command": sim.get("command"),
            },
            "missingModels": fallback_doc.get("missingModels") or [],
            "missingLocalInputs": fallback_doc.get("missingLocalInputs") or [],
            "calibrationDiffs": fallback_doc.get("calibrationDiffs") or [],
            "errors": fallback_doc.get("errors") or [],
        })
        if fallback_doc.get("ok"):
            out["status"] = "ok"
        elif sim.get("status") == "blocked-missing-data":
            out["status"] = "blocked-missing-data"
        else:
            out["status"] = "blocked"
    elif proc.returncode == 0:
        out["status"] = "ok"
    elif proc.returncode == 3:
        out["status"] = "blocked-missing-data"
    else:
        out["status"] = "failed"
        try:
            err_doc = json.loads((proc.stdout or "").strip() or "{}")
            if isinstance(err_doc, dict) and err_doc.get("error"):
                out["error"] = err_doc["error"]
        except json.JSONDecodeError:
            pass
    return out
