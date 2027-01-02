# -*- coding: utf-8 -*-
"""全民挑战·温准备阶段辅助：路径常量、求解/确认命令构造、缓存与面板刷新。

从 lingchuwen.py 拆出；lingchuwen.py 继续导出这里定义的名称以保持调用兼容。
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from typing import Any

from aoqi.core import owned_contracts as OWNED_CONTRACTS
from aoqi.core import write_utils as WRITE_UTILS

from .lingchuwen_protocol import parse_info_response

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "scripts")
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


def load_owned_contracts_module():
    return OWNED_CONTRACTS


def _read_json_strict(path: str, label: str) -> Any:
    try:
        return WRITE_UTILS.load_json_file(path, label=label)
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
    for rel in ("sim/solve.py", "sim/engine.py", "sim/owned_contracts.py",
                "sim/affix.py", "aoqi/core/owned_contracts.py", "aoqi/tools/affix.py"):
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
