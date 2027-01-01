#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全民挑战·温单命令编排闭环：info → prepare → set-formation → fight → calibrate → replay → …。

- 复用 `scripts/aoqi-lingchuwen.py` 的 prepare/fight/calibrate 与 `sim/replay_gate.py` 门禁；
- 每日 3 次普通挑战胜场、只能按 current nextStage 推进，由 prepare 的 guard 与本脚本校验；
- 写操作必须 `--apply --user-said "<用户原话>"`；只读预览（不带 --apply）只跑 info + prepare 并停止；
- 失败场次自动落盘校准关卡与回放门禁，再重新 prepare；回放门禁未通过、prepare 未确认或写阵/挑战回读失败立即停止；
- 状态与每步 JSON 全部写 `--out-dir`（默认仓库外 aoqi-lingchuwen-artifacts/loop/），每步向 stderr 输出 `[progress +Xs]`。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Callable

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA_DIR = os.path.dirname(REPO)
LCW = os.path.join(HERE, "aoqi-lingchuwen.py")
NEWBIE = os.path.join(HERE, "aoqi-newbietraining.py")
REPLAY_GATE = os.path.join(REPO, "sim", "replay_gate.py")
DEFAULT_OUT_DIR = os.path.join(DATA_DIR, "aoqi-lingchuwen-artifacts", "loop")
DEFAULT_OWN_FILE = os.path.join(DATA_DIR, "aoqi-own-pool.json")
DEFAULT_PANEL_FILE = os.path.join(DATA_DIR, "aoqi-own-panels.json")
DEFAULT_OWNED_FILE = os.path.join(DATA_DIR, "aoqi-owned.json")
DEFAULT_SIM_PROFILE = os.path.join(DATA_DIR, "aoqi-sim-profile")


def load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_lcw_loop", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = load_write_utils()


def assert_outside_repo(path: str, label: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label=label, repo_root=REPO)
    except ValueError as exc:
        raise RuntimeError(f"{label} 必须位于仓库外：{path}") from exc


def read_json(path: str) -> dict[str, Any]:
    try:
        return WRITE_UTILS.load_json_file(path, label="JSON 文件")
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc


def write_json(path: str, data: Any) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=2)


def conn_flags(args) -> list[str]:
    if getattr(args, "cdp", ""):
        return ["--cdp", str(args.cdp)]
    if getattr(args, "headless", False):
        out = ["--headless"]
        if getattr(args, "chromium", ""):
            out += ["--chromium", str(args.chromium)]
        return out
    return []


_STREAM_LOCK = threading.Lock()
_PROGRESS_PREFIXES = ("[progress", "[solve", "[confirm")


def _is_progress_line(line: str) -> bool:
    return line.lstrip().startswith(_PROGRESS_PREFIXES)


def run_json_command(cmd: list[str], out_path: str, timeout: float) -> dict[str, Any]:
    """执行只读/写命令并读取其 JSON 输出；实时转发子进程进度行，超时或崩溃返回 __error 对象。"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    try:
        os.unlink(out_path)
    except FileNotFoundError:
        pass
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, bufsize=1, start_new_session=(os.name == "posix"))
    chunks: dict[str, list[str]] = {"stdout": [], "stderr": []}

    def drain(name: str, pipe, forward: bool) -> None:
        try:
            for line in iter(pipe.readline, ""):
                chunks[name].append(line)
                if forward and _is_progress_line(line):
                    with _STREAM_LOCK:
                        sys.stderr.write(line if line.endswith("\n") else line + "\n")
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
        proc.wait(timeout=float(timeout))
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            proc.kill()
        proc.wait()
        for t in threads:
            t.join(timeout=2)
        return {"__error": f"命令超时（{timeout}s）", "__timeout": True, "__returncode": None}
    for t in threads:
        t.join()
    stdout_text = "".join(chunks["stdout"])
    stderr_text = "".join(chunks["stderr"])
    payload: dict[str, Any] = {}
    if os.path.isfile(out_path):
        try:
            loaded = read_json(out_path)
            if isinstance(loaded, dict):
                payload = loaded
        except Exception as exc:
            payload = {"__error": f"读取输出失败：{type(exc).__name__}: {exc}"}
    if not payload:
        payload = {"__error": f"命令无 JSON 输出（rc={proc.returncode}）：{(stderr_text or stdout_text)[-400:]}"}
    payload.setdefault("__returncode", proc.returncode)
    payload["__outPath"] = out_path
    if proc.returncode != 0:
        payload.setdefault("__stderrTail", stderr_text[-400:])
    return payload


def _profile_flags(args) -> list[str]:
    profile_dir = args.sim_profile_dir or os.path.join(
        os.path.dirname(os.path.abspath(args.panel_file)), "aoqi-sim-profile")
    flags: list[str] = []
    for key, name, flag in (("stargods", "stargods.json", "--stargod-file"),
                            ("flags", "flags.json", "--flags-file"),
                            ("astrolabe", "astrolabe.json", "--astrolabe-file"),
                            ("yuanhun", "yuanhun.json", "--yuanhun-file"),
                            ("effects", "effects.json", "--effects-file")):
        path = os.path.join(profile_dir, name)
        if os.path.isfile(path):
            flags += [flag, path]
    return flags


def _owned_pair_count(path: str) -> int:
    if not path or not os.path.isfile(path):
        return 0
    doc = read_json(path)
    if not isinstance(doc, dict):
        raise RuntimeError(f"拥有精灵缓存必须是 JSON 对象：{path}")
    pairs = doc.get("pairs")
    if isinstance(pairs, list):
        for index, pair in enumerate(pairs):
            if not isinstance(pair, dict):
                raise RuntimeError(f"拥有精灵配对第 {index} 项必须是对象：{path}")
        return len(pairs)
    pets = doc.get("pets")
    if pets is None:
        return 0
    if not isinstance(pets, list):
        raise RuntimeError(f"拥有精灵缓存 pets 必须是列表：{path}")
    for index, pet in enumerate(pets):
        if not isinstance(pet, dict):
            raise RuntimeError(f"拥有精灵缓存 pets 第 {index} 项必须是对象：{path}")
        for key in ("id", "raceId"):
            raw = pet.get(key)
            if isinstance(raw, bool):
                raise RuntimeError(f"拥有精灵缓存 pets 第 {index} 项 {key} 非法：{path}")
            try:
                value = int(raw)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(f"拥有精灵缓存 pets 第 {index} 项 {key} 非法：{path}") from exc
            if value <= 0:
                raise RuntimeError(f"拥有精灵缓存 pets 第 {index} 项 {key} 非正整数：{path}")
    if not pets:
        return 0
    mod_path = os.path.join(REPO, "sim", "owned_contracts.py")
    spec = importlib.util.spec_from_file_location("owned_contracts_lcw_loop", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        info = mod.load_owned_contracts(path)
    except Exception as exc:
        raise RuntimeError(f"解析拥有精灵契约失败：{path}：{type(exc).__name__}: {exc}") from exc
    if not info.get("available"):
        raise RuntimeError(f"无法解析拥有精灵契约：{path}")
    return len(info.get("pairs") or [])


def estimate_prepare_timeout(args) -> float:
    """按候选数/并行度覆盖求解各波次与确认阶段，避免多候选串行时外层提前杀父进程。"""
    pairs = _owned_pair_count(getattr(args, "owned_file", ""))
    solve_candidates = 1 + max(0, pairs)
    jobs = max(1, int(getattr(args, "solve_jobs", 1) or 1))
    waves = (solve_candidates + jobs - 1) // jobs
    solve_per = max(float(getattr(args, "solve_timeout", 0) or 0),
                    float(getattr(args, "solve_time_limit", 0) or 0) + 30.0)
    confirm_per = max(float(getattr(args, "solve_timeout", 0) or 0),
                      float(getattr(args, "confirm_time_limit", 0) or 0) + 30.0)
    return max(120.0, solve_per * waves + confirm_per + 30.0)


def _loop_stage_file(args, stage: int) -> str:
    if getattr(args, "stage_file", ""):
        return args.stage_file
    return os.path.join(REPO, "sim", "stages", f"wen{stage}.json")


def run_loop(args, runner: Callable[[list[str], str, float], dict[str, Any]] | None = None) -> tuple[int, dict[str, Any]]:
    runner = runner or run_json_command
    started = time.time()
    out_dir = assert_outside_repo(os.path.abspath(args.out_dir), "--out-dir")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "loop-state.json")
    seq = 0

    state_doc: dict[str, Any] = {
        "schema": "aoqi-lingchuwen-loop/1",
        "startedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": "apply" if args.apply else "preview",
        "offline": bool(args.offline),
        "history": [],
        "battles": 0,
        "stopReason": None,
        "message": "",
        "elapsedSec": 0,
    }

    def progress(msg: str) -> None:
        elapsed = round(time.time() - started, 1)
        print(f"[progress +{elapsed}s] {msg}", file=sys.stderr, flush=True)

    def save() -> None:
        state_doc["elapsedSec"] = round(time.time() - started, 1)
        write_json(state_path, state_doc)

    def record(step: str, ok: bool, **extra: Any) -> None:
        state_doc["history"].append({"step": step, "ok": bool(ok), "atSec": round(time.time() - started, 1), **extra})
        save()

    def finish(code: int, reason: str, message: str, **extra: Any) -> tuple[int, dict[str, Any]]:
        state_doc.update({"stopReason": reason, "message": message, **extra})
        state_doc["code"] = code
        save()
        progress(f"停止：{reason}：{message}")
        return code, state_doc

    def next_out(prefix: str) -> str:
        nonlocal seq
        seq += 1
        return os.path.join(out_dir, f"{seq:02d}-{prefix}.json")

    def query_info() -> tuple[dict[str, Any] | None, str | None]:
        out = next_out("info")
        cmd = [sys.executable, LCW, "--op", "info", "--out", out, "--wait-ms", str(args.wait_ms)]
        if args.offline:
            cmd += ["--offline", "--state-file", args.state_file]
        else:
            cmd += conn_flags(args)
        payload = runner(cmd, out, args.command_timeout)
        record("info", bool(not payload.get("__error") and payload.get("ok")), out=out,
               returncode=payload.get("__returncode"))
        if payload.get("__error") or not payload.get("ok"):
            return None, f"读取活动状态失败：{payload.get('__error') or payload.get('errors')}"
        return payload, out

    def run_prepare(stage: int, stage_file: str | None, replay_file: str | None,
                    info_path: str) -> dict[str, Any]:
        out = next_out(f"prepare-stage{stage}")
        cmd = [
            sys.executable, LCW, "--op", "prepare", "--stage", str(stage),
            "--state-file", info_path,
            "--own-file", args.own_file, "--panel-file", args.panel_file,
            "--owned-file", args.owned_file, "--pool-top", str(args.pool_top),
            "--restarts", str(args.restarts), "--solve-timeout", str(args.solve_timeout),
            "--solve-jobs", str(args.solve_jobs),
            "--out", out,
        ]
        if args.sim_profile_dir:
            cmd += ["--sim-profile-dir", args.sim_profile_dir]
        if getattr(args, "solve_max_evals", 0):
            cmd += ["--solve-max-evals", str(int(args.solve_max_evals))]
        if getattr(args, "solve_time_limit", 0):
            cmd += ["--solve-time-limit", str(int(args.solve_time_limit))]
        if getattr(args, "solve_progress_every", 0):
            cmd += ["--solve-progress-every", str(int(args.solve_progress_every))]
        if getattr(args, "solve_prune_assumption_uses", False):
            cmd += ["--solve-prune-assumption-uses"]
        if getattr(args, "solve_max_rounds", 0):
            cmd += ["--solve-max-rounds", str(int(args.solve_max_rounds))]
        if getattr(args, "confirm_max_evals", 0):
            cmd += ["--confirm-max-evals", str(int(args.confirm_max_evals))]
        if getattr(args, "confirm_time_limit", 0):
            cmd += ["--confirm-time-limit", str(int(args.confirm_time_limit))]
        if getattr(args, "confirm_progress_every", 0):
            cmd += ["--confirm-progress-every", str(int(args.confirm_progress_every))]
        if getattr(args, "policy", ""):
            cmd += ["--policy", str(args.policy)]
        if getattr(args, "affix", None) is not None:
            cmd += ["--affix", str(int(args.affix))]
        if stage_file:
            cmd += ["--stage-file", stage_file]
        if replay_file:
            cmd += ["--replay-file", replay_file]
        if args.offline:
            cmd += ["--offline"]
        else:
            if args.refresh_missing_panels:
                cmd += ["--refresh-missing-panels"]
            cmd += conn_flags(args)
        prep_timeout = estimate_prepare_timeout(args)
        payload = runner(cmd, out, prep_timeout)
        record("prepare", bool(not payload.get("__error") and payload.get("ok") and not payload.get("blocked")),
               out=out, returncode=payload.get("__returncode"),
               blocked=bool(payload.get("blocked")), verdict=(payload.get("prepare") or {}).get("confirm", {}).get("verdict"))
        return payload

    def run_set_formation(ps: str, stage: int, affix: int | None = None) -> dict[str, Any]:
        out = next_out(f"set-formation-stage{stage}")
        cmd = [
            sys.executable, NEWBIE, "--op", "set-formation", "--ps", ps,
            "--apply", "--user-said", str(args.user_said), "--out", out,
            "--wait-ms", str(args.wait_ms),
        ] + conn_flags(args)
        if args.hero_skill is not None:
            cmd += ["--hero-skill", str(args.hero_skill)]
        if args.psychics_skill is not None:
            cmd += ["--psychics-skill", str(args.psychics_skill)]
        chosen_affix = affix if affix is not None else args.affix
        if chosen_affix is not None:
            cmd += ["--affix", str(int(chosen_affix))]
        payload = runner(cmd, out, args.command_timeout)
        record("set-formation", bool(not payload.get("__error") and payload.get("ok")), out=out,
               returncode=payload.get("__returncode"), errors=payload.get("errors"))
        return payload

    def run_fight(stage: int, attempt: int, confirm_file: str) -> tuple[dict[str, Any], str]:
        out = next_out(f"fight-stage{stage}-attempt{attempt}")
        cmd = [
            sys.executable, LCW, "--op", "fight", "--stage", str(stage),
            "--apply", "--user-said", str(args.user_said), "--confirm-file", str(confirm_file),
            "--out", out, "--wait-ms", str(args.wait_ms),
        ] + conn_flags(args)
        payload = runner(cmd, out, args.command_timeout)
        record("fight", bool(not payload.get("__error") and payload.get("verified")),
               out=out, returncode=payload.get("__returncode"),
               won=payload.get("won"), verified=payload.get("verified"), errors=payload.get("errors"))
        return payload, out

    def run_calibrate(stage: int, fight_file: str, base_stage: str, attempt: int) -> tuple[dict[str, Any], str]:
        out = next_out(f"calibrate-stage{stage}-attempt{attempt}")
        cal_stage = os.path.join(out_dir, f"stage-{stage}-calibrated-{attempt}.stage.json")
        cmd = [
            sys.executable, LCW, "--op", "calibrate", "--stage", str(stage),
            "--fight-file", fight_file, "--stage-file", base_stage,
            "--panel-file", args.panel_file, "--owned-file", args.owned_file,
            "--calibrated-out", cal_stage, "--out", out,
        ]
        payload = runner(cmd, out, args.command_timeout)
        record("calibrate", bool(not payload.get("__error") and payload.get("ok")), out=out,
               returncode=payload.get("__returncode"), calibratedOut=cal_stage)
        return payload, cal_stage

    def run_replay(fight_file: str, stage_file: str, stage: int, attempt: int) -> tuple[dict[str, Any], str]:
        out = next_out(f"replay-stage{stage}-attempt{attempt}")
        cmd = [
            sys.executable, REPLAY_GATE,
            "--battle-log", fight_file, "--stage-file", stage_file,
            "--panel-file", args.panel_file, "--owned-file", args.owned_file,
            "--seeds", args.replay_seeds, "--out", out, "--quiet",
        ] + _profile_flags(args)
        payload = runner(cmd, out, args.replay_timeout)
        record("replay", bool(not payload.get("__error") and payload.get("ok")), out=out,
               returncode=payload.get("__returncode"), issues=payload.get("issues"))
        return payload, out

    if args.apply and args.offline:
        return finish(2, "invalid-args", "--apply 不能与 --offline 同用")
    if not args.offline and not os.path.isfile(args.own_file):
        return finish(2, "missing-input", f"找不到候选池：{args.own_file}")
    save()
    try:
        info, info_path = query_info()
        if info is None:
            return finish(2, "info-failed", info_path or "读取活动状态失败")
        state = info.get("stateBefore") or info.get("summary") or {}
        if state.get("complete"):
            return finish(0, "complete", "普通挑战 15 阵已全部通过")
        remaining = int(state.get("remainingWins") or 0)
        if remaining <= 0:
            return finish(0, "wins-exhausted", "今日 3 次普通挑战胜场已用完")
        stage = int(args.stage or state.get("nextStage") or 0)
        if stage < 1 or stage > 15:
            return finish(2, "no-next-stage", f"无法确定下一阵：{args.stage!r}/nextStage={state.get('nextStage')!r}")
        state_doc["stage"] = stage
        state_doc["remainingWinsBefore"] = remaining
        state_doc["passedBefore"] = state.get("passed")
        current_stage_file = args.stage_file or None
        current_replay_file = args.replay_file or None
        progress(f"第 {stage} 阵开始：普通 {state.get('passed')}/15，今日剩余胜场 {remaining}")
        if args.offline and current_stage_file and not os.path.isfile(current_stage_file):
            return finish(2, "missing-input", f"找不到关卡文件：{current_stage_file}")

        battles = 0
        while battles < int(args.max_battles):
            if args.offline and args.stage_file and not os.path.isfile(args.stage_file):
                return finish(2, "missing-input", f"找不到关卡文件：{args.stage_file}")
            prep = run_prepare(stage, current_stage_file, current_replay_file, info_path)
            if prep.get("__error"):
                return finish(2, "prepare-failed", str(prep.get("__error")))
            if not prep.get("ok"):
                return finish(2, "prepare-failed", "；".join(prep.get("errors") or []) or "prepare 返回失败")
            if prep.get("blocked"):
                reasons = (prep.get("summary") or {}).get("blockedReasons") or []
                return finish(0, "prepare-blocked", "；".join(reasons) or "prepare 门禁阻断", prepare=prep.get("prepare"))
            summary = prep.get("summary") or {}
            ps = str(summary.get("ps") or "")
            if not ps:
                return finish(2, "prepare-no-formation", "prepare 未返回阵型串 ps")
            chosen_affix = summary.get("affix")
            if chosen_affix is None:
                chosen_affix = args.affix
            if not args.apply:
                return finish(0, "preview-ready", f"第 {stage} 阵本地确认通过，可写阵 ps={ps}",
                              preview={"stage": stage, "ps": ps, "mode": summary.get("mode"),
                                       "affix": chosen_affix,
                                       "ownAffix": summary.get("ownAffix"),
                                       "prepareFile": prep.get("__outPath"),
                                       "nextSteps": (prep.get("prepare") or {}).get("nextSteps")})
            progress(f"第 {stage} 阵本地确认通过（{summary.get('mode')}），写入阵型并挑战")
            form = run_set_formation(ps, stage, chosen_affix)
            if form.get("__error") or not form.get("ok"):
                return finish(2, "set-formation-failed",
                              str(form.get("__error") or "；".join(form.get("errors") or []) or "写阵回读失败"))
            battles += 1
            state_doc["battles"] = battles
            confirm_file = str((((prep.get("prepare") or {}).get("confirm") or {}).get("confirmFile") or ""))
            if not confirm_file:
                return finish(2, "missing-confirm-file", "prepare 未返回本地确认文件 confirmFile，已阻断挑战",
                              prepare=prep.get("prepare"))
            fight, fight_path = run_fight(stage, battles, confirm_file)
            if fight.get("__error") or not fight.get("verified"):
                return finish(2, "fight-unverified",
                              str(fight.get("__error") or "；".join(fight.get("errors") or []) or "挑战结果未通过回读验证"),
                              fightFile=fight_path)
            won = bool(fight.get("won"))
            progress(f"第 {stage} 阵第 {battles} 次挑战结果：{'胜' if won else '负'}（已记录耗时）")
            if won:
                after = fight.get("stateAfter") or {}
                if after.get("complete"):
                    return finish(0, "complete", "普通挑战 15 阵已全部通过", fightFile=fight_path)
                if int(after.get("remainingWins") or 0) <= 0:
                    return finish(0, "wins-exhausted", "今日 3 次普通挑战胜场已用完", fightFile=fight_path)
                next_stage = int(after.get("nextStage") or 0)
                if next_stage == stage:
                    return finish(2, "state-not-advanced", f"挑战胜利但状态未推进：nextStage={after.get('nextStage')!r}",
                                  fightFile=fight_path)
                # 推进到下一阵，重新读取状态与关卡
                info, info_path = query_info()
                if info is None:
                    return finish(2, "info-failed", info_path or "胜利后读取状态失败")
                state = info.get("stateBefore") or info.get("summary") or {}
                stage = int(args.stage or state.get("nextStage") or next_stage)
                current_stage_file = args.stage_file if (args.stage_file and int(args.stage or 0) == stage) else None
                current_replay_file = None
                state_doc["stage"] = stage
                if state.get("complete"):
                    return finish(0, "complete", "普通挑战 15 阵已全部通过")
                if int(state.get("remainingWins") or 0) <= 0:
                    return finish(0, "wins-exhausted", "今日 3 次普通挑战胜场已用完")
                progress(f"进入第 {stage} 阵：普通 {state.get('passed')}/15，剩余胜场 {state.get('remainingWins')}")
                continue
            # 失败：校准 → 回放门禁 → 再 prepare/挑战（不重复发送未经验证的挑战）
            base_stage = current_stage_file or _loop_stage_file(args, stage)
            cal, calibrated = run_calibrate(stage, fight_path, base_stage, battles)
            if cal.get("__error") or not cal.get("ok"):
                return finish(2, "calibrate-failed",
                              str(cal.get("__error") or "；".join(cal.get("errors") or []) or "战报校准失败"),
                              fightFile=fight_path)
            calibrated = (cal.get("summary") or {}).get("calibratedStageFile") or calibrated
            replay, replay_path = run_replay(fight_path, calibrated, stage, battles)
            if replay.get("__error") or not replay.get("ok"):
                return finish(2, "replay-gate-failed",
                              str(replay.get("__error") or "；".join(str(x) for x in (replay.get("issues") or [])) or "回放门禁未通过"),
                              fightFile=fight_path, replayFile=replay_path)
            current_stage_file = calibrated
            current_replay_file = replay_path
            info, info_path = query_info()
            if info is None:
                return finish(2, "info-failed", info_path or "失败后读取状态失败")
            state = info.get("stateBefore") or info.get("summary") or {}
            if state.get("complete"):
                return finish(0, "complete", "普通挑战 15 阵已全部通过")
            if int(state.get("remainingWins") or 0) <= 0:
                return finish(0, "wins-exhausted", "今日 3 次普通挑战胜场已用完")
            progress(f"第 {stage} 阵已校准并回放通过，重新求解确认第 {battles + 1} 次尝试")
        return finish(0 if battles >= int(args.max_battles) else 2, "max-battles-reached",
                      f"达到本次最大挑战次数 {args.max_battles}，待下一批继续")
    except Exception as exc:
        return finish(2, "exception", f"{type(exc).__name__}: {exc}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="全民挑战·温单命令编排闭环")
    ap.add_argument("--apply", action="store_true", help="真正写阵并挑战（需 --user-said；默认只读预览）")
    ap.add_argument("--user-said", default="", help="用户明确要求继续挑战的原话（--apply 必填）")
    ap.add_argument("--stage", type=int, default=None, help="指定当前阵（默认按账号 nextStage）")
    ap.add_argument("--stage-file", default="", help="初始仓库外校准关卡 JSON（可选）")
    ap.add_argument("--replay-file", default="", help="初始回放门禁结果 JSON（配合 --stage-file）")
    ap.add_argument("--own-file", default=DEFAULT_OWN_FILE, help="候选池 JSON")
    ap.add_argument("--panel-file", default=DEFAULT_PANEL_FILE, help="实际面板 JSON")
    ap.add_argument("--owned-file", default=DEFAULT_OWNED_FILE, help="账号拥有清单 aoqi-owned.json")
    ap.add_argument("--sim-profile-dir", default="", help="养成档案目录（默认走准备脚本同目录解析）")
    ap.add_argument("--pool-top", type=int, default=20)
    ap.add_argument("--restarts", type=int, default=8)
    ap.add_argument("--solve-jobs", type=int, default=4)
    ap.add_argument("--solve-timeout", type=float, default=180.0)
    ap.add_argument("--solve-max-evals", type=int, default=0, help="透传 prepare/solve 最大模拟场次（0 不限）")
    ap.add_argument("--solve-time-limit", type=int, default=0, help="透传 prepare/solve 墙钟时限秒（0 不限）")
    ap.add_argument("--solve-progress-every", type=int, default=0, help="透传 prepare/solve 进度间隔（0 关闭）")
    ap.add_argument("--solve-prune-assumption-uses", action="store_true", help="透传 prepare/solve 占位假设剪枝")
    ap.add_argument("--solve-max-rounds", type=int, default=0, help="透传 prepare/solve 清场回合上限（0 默认）")
    ap.add_argument("--confirm-max-evals", type=int, default=0, help="透传 prepare/confirm 确认任务上限（0 不限）")
    ap.add_argument("--confirm-time-limit", type=int, default=0, help="透传 prepare/confirm 确认墙钟时限秒（0 不限）")
    ap.add_argument("--confirm-progress-every", type=int, default=0, help="透传 prepare/confirm 确认进度间隔（0 关闭）")
    ap.add_argument("--policy", default="column", choices=["kill", "threat", "soul", "random", "column"],
                    help="透传 prepare/solve/confirm 共用的目标选择策略（默认 column）")
    ap.add_argument("--replay-seeds", default="1,2,3")
    ap.add_argument("--replay-timeout", type=float, default=180.0)
    ap.add_argument("--command-timeout", type=float, default=120.0, help="info/fight/set-formation/calibrate 子进程超时秒数")
    ap.add_argument("--max-battles", type=int, default=3, help="本批最多发送几次已通过门禁的挑战（默认 3）")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="闭环状态/中间输出目录（必须在仓库外）")
    ap.add_argument("--out", default="", help="最终摘要 JSON（默认 out-dir/loop-result.json）")
    ap.add_argument("--offline", action="store_true", help="离线只读预览（需 --state-file，不能 --apply）")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（--offline 必填）")
    ap.add_argument("--refresh-missing-panels", action="store_true", help="prepare 前定点刷新缺失候选池面板")
    ap.add_argument("--cdp", default="", help="已登录浏览器 CDP 地址")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000)
    ap.add_argument("--hero-skill", type=int, default=None, help="写阵时可选更新英雄技 id（省略沿用当前）")
    ap.add_argument("--psychics-skill", type=int, default=None, help="写阵时可选更新通灵/战术技 id（省略沿用当前）")
    ap.add_argument("--affix", type=int, default=None, choices=list(range(10)),
                    help="百变阵加成 id（省略由 prepare 自动比较 1..9 选择并用于写阵）")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用", file=sys.stderr)
        return 2
    if args.offline and not args.state_file:
        print("错误：--offline 需要 --state-file", file=sys.stderr)
        return 2
    for name in ("solve_max_evals", "solve_time_limit", "solve_progress_every", "solve_max_rounds",
                 "confirm_max_evals", "confirm_time_limit", "confirm_progress_every"):
        if int(getattr(args, name, 0) or 0) < 0:
            print(f"错误：--{name.replace('_', '-')} 不能为负数", file=sys.stderr)
            return 2
    out_dir = args.out_dir
    try:
        assert_outside_repo(os.path.abspath(out_dir), "--out-dir")
        out_path = assert_outside_repo(os.path.abspath(args.out or os.path.join(out_dir, "loop-result.json")), "--out")
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    code, state = run_loop(args)
    write_json(out_path, state)
    print(json.dumps({
        "ok": code == 0, "code": code, "stopReason": state.get("stopReason"),
        "message": state.get("message"), "battles": state.get("battles"),
        "elapsedSec": state.get("elapsedSec"), "out": out_path,
        "state": os.path.join(os.path.abspath(out_dir), "loop-state.json"),
    }, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
