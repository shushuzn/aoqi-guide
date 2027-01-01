#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-lingchuwen-loop.py 离线编排测试：预览、写阵/挑战门禁、失败校准→回放→再准备顺序。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-lingchuwen-loop.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_lingchuwen_loop_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cmd_kind(cmd):
    if any("replay_gate.py" in str(x) for x in cmd):
        return "replay"
    if any("aoqi-newbietraining.py" in str(x) for x in cmd):
        return "set-formation"
    for i, x in enumerate(cmd):
        if str(x).endswith("aoqi-lingchuwen.py") and i + 1 < len(cmd) and cmd[i + 1] == "--op":
            return cmd[i + 2]
    return "other"


def test_preview_readonly_runs_info_and_prepare_only():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        json.dump({"response": {"p2": 1, "ft": 1}, "gold": 0},
                  open(state_path, "w", encoding="utf-8"))
        args = mod.build_parser().parse_args([
            "--offline", "--state-file", state_path, "--own-file", os.path.join(td, "pool.json"),
            "--panel-file", os.path.join(td, "panels.json"), "--owned-file", os.path.join(td, "owned.json"),
            "--out-dir", os.path.join(td, "loop"),
        ])
        calls = []

        def runner(cmd, out_path, timeout):
            kind = _cmd_kind(cmd)
            calls.append((kind, cmd))
            if kind == "info":
                return {"ok": True, "stateBefore": {"passed": 1, "total": 15, "complete": False,
                                                    "nextStage": 2, "remainingWins": 2, "usedWins": 1}}
            if kind == "prepare":
                return {"ok": True, "blocked": False,
                        "summary": {"stage": 2, "mode": "baseline", "ps": "1#2#0#0#0#0#0#0#0"},
                        "prepare": {"nextSteps": {"setFormationPreview": "demo"}}}
            raise AssertionError(f"只读预览不应调用 {kind}")

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code, state = mod.run_loop(args, runner=runner)
        assert code == 0 and state["stopReason"] == "preview-ready", state
        assert [k for k, _ in calls] == ["info", "prepare"], calls
        assert state["preview"]["ps"] == "1#2#0#0#0#0#0#0#0"
        assert state["battles"] == 0
        assert "--offline" in calls[1][1] and "--stage" in calls[1][1]
        assert os.path.isfile(os.path.join(args.out_dir, "loop-state.json"))
        print("  ok  loop 只读预览只执行 info+prepare，不写阵不挑战")


def test_apply_failure_calibrate_replay_then_win_until_complete():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        for name in ("pool.json", "panels.json", "owned.json"):
            open(os.path.join(td, name), "w", encoding="utf-8").write("{}")
        args = mod.build_parser().parse_args([
            "--apply", "--user-said", "继续挑战", "--stage", "2", "--max-battles", "3",
            "--own-file", os.path.join(td, "pool.json"), "--panel-file", os.path.join(td, "panels.json"),
            "--owned-file", os.path.join(td, "owned.json"), "--out-dir", os.path.join(td, "loop"),
        ])
        steps = []
        state = {"prep": 0, "fight": 0}
        fight_cmds = []

        def runner(cmd, out_path, timeout):
            kind = _cmd_kind(cmd)
            steps.append(kind)
            if kind == "info":
                return {"ok": True, "stateBefore": {"passed": 1, "total": 15, "complete": False,
                                                    "nextStage": 2, "remainingWins": 2, "usedWins": 1}}
            if kind == "prepare":
                state["prep"] += 1
                assert "--state-file" in cmd
                if state["prep"] == 1:
                    assert "--stage-file" not in cmd and "--replay-file" not in cmd
                else:
                    assert "--stage-file" in cmd and "--replay-file" in cmd
                    sf = cmd[cmd.index("--stage-file") + 1]
                    assert sf.endswith("stage-2-calibrated-1.stage.json"), sf
                ps = "1#2#0#0#0#0#0#0#0" if state["prep"] == 1 else "3#4#0#0#0#0#0#0#0"
                return {"ok": True, "blocked": False,
                        "summary": {"stage": 2, "mode": "baseline", "ps": ps,
                                    "affix": 4, "ownAffix": {"id": 4, "desc": "暴击率+15%"}},
                        "prepare": {"confirm": {"confirmFile": os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "local_confirm.json")}}}
            if kind == "set-formation":
                assert "--apply" in cmd and cmd[cmd.index("--user-said") + 1] == "继续挑战"
                assert cmd[cmd.index("--affix") + 1] == "4", cmd
                return {"ok": True, "applied": True}
            if kind == "fight":
                state["fight"] += 1
                fight_cmds.append(cmd)
                assert "--apply" in cmd and cmd[cmd.index("--user-said") + 1] == "继续挑战"
                if state["fight"] == 1:
                    return {"ok": True, "verified": True, "won": False,
                            "stateAfter": {"passed": 1, "total": 15, "nextStage": 2, "remainingWins": 2}}
                return {"ok": True, "verified": True, "won": True,
                        "stateAfter": {"passed": 15, "total": 15, "complete": True,
                                       "nextStage": None, "remainingWins": 1}}
            if kind == "calibrate":
                return {"ok": True, "summary": {"calibratedStageFile": cmd[cmd.index("--calibrated-out") + 1]}}
            if kind == "replay":
                assert "--battle-log" in cmd and "--stage-file" in cmd
                return {"ok": True, "issues": []}
            raise AssertionError(f"未知步骤 {kind}")

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code, result = mod.run_loop(args, runner=runner)
        assert code == 0 and result["stopReason"] == "complete", result
        assert result["battles"] == 2
        assert steps == ["info", "prepare", "set-formation", "fight", "calibrate", "replay",
                         "info", "prepare", "set-formation", "fight"], steps
        assert len(fight_cmds) == 2
        print("  ok  loop 失败→校准→回放门禁→重新 prepare→再挑战，胜利后推进到 complete")


def test_replay_failure_stops_without_second_fight():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        for name in ("pool.json", "panels.json", "owned.json"):
            open(os.path.join(td, name), "w", encoding="utf-8").write("{}")
        args = mod.build_parser().parse_args([
            "--apply", "--user-said", "继续挑战", "--stage", "2",
            "--own-file", os.path.join(td, "pool.json"), "--panel-file", os.path.join(td, "panels.json"),
            "--owned-file", os.path.join(td, "owned.json"), "--out-dir", os.path.join(td, "loop"),
        ])
        steps = []

        def runner(cmd, out_path, timeout):
            kind = _cmd_kind(cmd)
            steps.append(kind)
            if kind == "info":
                return {"ok": True, "stateBefore": {"passed": 1, "complete": False,
                                                    "nextStage": 2, "remainingWins": 2}}
            if kind == "prepare":
                return {"ok": True, "blocked": False, "summary": {"stage": 2, "ps": "1#0#0#0#0#0#0#0#0"},
                        "prepare": {"confirm": {"confirmFile": os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "local_confirm.json")}}}
            if kind == "set-formation":
                return {"ok": True}
            if kind == "fight":
                return {"ok": True, "verified": True, "won": False, "stateAfter": {}}
            if kind == "calibrate":
                return {"ok": True, "summary": {"calibratedStageFile": cmd[cmd.index("--calibrated-out") + 1]}}
            if kind == "replay":
                return {"ok": False, "issues": ["主行动序列不一致"]}
            raise AssertionError(kind)

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code, res = mod.run_loop(args, runner=runner)
        assert code == 2 and res["stopReason"] == "replay-gate-failed", res
        assert steps.count("fight") == 1 and steps[-1] == "replay"
        print("  ok  loop 回放门禁失败立即停止，不发送第二次挑战")


def test_cli_requires_user_said_and_rejects_offline_apply():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        out_dir = os.path.join(td, "loop")
        r = mod.main(["--apply", "--stage", "2", "--out-dir", out_dir])
        assert r == 2
        r2 = mod.main(["--apply", "--user-said", "继续挑战", "--offline", "--state-file", "x", "--out-dir", out_dir])
        assert r2 == 2
        state_path = os.path.join(td, "state.json")
        json.dump({"response": {"p2": 15, "ft": 1}, "gold": 0}, open(state_path, "w", encoding="utf-8"))
        r3 = mod.main(["--offline", "--state-file", state_path, "--out-dir", out_dir])
        assert r3 == 0, r3
        print("  ok  loop CLI 要求写操作 --user-said 且拒绝 --offline --apply")


def test_profile_flags_and_solve_options_passthrough():
    """loop 统一拼接完整养成档案参数，并把求解预算/时限/进度/剪枝/回合上限透传给 prepare。"""
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        for name in ("pool.json", "panels.json", "owned.json"):
            open(os.path.join(td, name), "w", encoding="utf-8").write("{}")
        prof = os.path.join(td, "aoqi-sim-profile")
        os.makedirs(prof)
        for fn in ("stargods.json", "flags.json", "astrolabe.json", "yuanhun.json", "effects.json"):
            json.dump({}, open(os.path.join(prof, fn), "w", encoding="utf-8"))
        state_path = os.path.join(td, "state.json")
        json.dump({"response": {"p2": 1, "ft": 1}, "gold": 0},
                  open(state_path, "w", encoding="utf-8"))
        args = mod.build_parser().parse_args([
            "--offline", "--state-file", state_path,
            "--own-file", os.path.join(td, "pool.json"),
            "--panel-file", os.path.join(td, "panels.json"),
            "--owned-file", os.path.join(td, "owned.json"),
            "--sim-profile-dir", prof, "--out-dir", os.path.join(td, "loop"),
            "--solve-max-evals", "50", "--solve-time-limit", "30",
            "--solve-progress-every", "10", "--solve-prune-assumption-uses",
            "--solve-max-rounds", "4",
            "--confirm-max-evals", "11", "--confirm-time-limit", "12",
            "--confirm-progress-every", "3", "--policy", "kill",
            "--affix", "4",
        ])
        flags = mod._profile_flags(args)
        for flag, fn in (("--stargod-file", "stargods.json"), ("--flags-file", "flags.json"),
                         ("--astrolabe-file", "astrolabe.json"),
                         ("--yuanhun-file", "yuanhun.json"), ("--effects-file", "effects.json")):
            assert flag in flags and os.path.join(prof, fn) in flags, flags
        seen = []

        def runner(cmd, out_path, timeout):
            kind = _cmd_kind(cmd)
            if kind == "info":
                return {"ok": True, "stateBefore": {"passed": 1, "total": 15, "complete": False,
                                                    "nextStage": 2, "remainingWins": 2}}
            if kind == "prepare":
                seen.append((cmd, timeout))
                return {"ok": True, "blocked": False, "summary": {"stage": 2, "mode": "summon_pair",
                                                                  "ps": "1#2#0#0#0#0#0#0#0"}}
            raise AssertionError(kind)

        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            code, state = mod.run_loop(args, runner=runner)
        assert code == 0 and state["stopReason"] == "preview-ready", state
        cmd, timeout = seen[0]
        for flag, val in (("--solve-max-evals", "50"), ("--solve-time-limit", "30"),
                          ("--solve-progress-every", "10"), ("--solve-max-rounds", "4"),
                          ("--confirm-max-evals", "11"), ("--confirm-time-limit", "12"),
                          ("--confirm-progress-every", "3"), ("--policy", "kill"),
                          ("--affix", "4")):
            assert cmd[cmd.index(flag) + 1] == val, (flag, cmd)
        assert "--solve-prune-assumption-uses" in cmd
        assert timeout >= 102, timeout
        print("  ok  loop 完整养成档案参数与求解/确认预算进度参数透传")


def test_prepare_timeout_scales_with_candidates():
    """loop 外层 prepare 超时按候选波次与确认阶段累加，多契约候选串行不会提前被父进程杀掉。"""
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        json.dump({"available": True, "pairs": [
            {"owner": "o1", "contract": "c1"}, {"owner": "o2", "contract": "c2"},
            {"owner": "o3", "contract": "c3"}]}, open(owned, "w", encoding="utf-8"))
        args = mod.build_parser().parse_args([
            "--owned-file", owned, "--solve-jobs", "1", "--solve-timeout", "100",
            "--solve-time-limit", "200", "--confirm-time-limit", "50"])
        assert mod.estimate_prepare_timeout(args) == 1050.0, mod.estimate_prepare_timeout(args)
    print("  ok  loop prepare 外层超时覆盖多候选波次与确认阶段")


def test_run_json_command_forwards_progress_lines():
    """loop 子进程执行器实时转发 [progress]/[solve]/[confirm] 行，不转发普通 stderr 噪音并读回 JSON。"""
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        script = os.path.join(td, "emit.py")
        out_path = os.path.join(td, "out.json")
        open(script, "w", encoding="utf-8").write(
            "import json, sys\n"
            "print('[progress] 1/2', file=sys.stderr, flush=True)\n"
            "print('[solve:p1] 已模拟 1/2 场', file=sys.stderr, flush=True)\n"
            "print('[confirm] 已处理 1/2', file=sys.stderr, flush=True)\n"
            "print('noise line', file=sys.stderr, flush=True)\n"
            "json.dump({'ok': True}, open(sys.argv[1], 'w', encoding='utf-8'))\n")
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            payload = mod.run_json_command([sys.executable, script, out_path], out_path, 10)
        err = buf.getvalue()
        assert payload.get("ok") is True, payload
        assert "[progress] 1/2" in err and "[solve:p1] 已模拟 1/2 场" in err, err
        assert "[confirm] 已处理 1/2" in err and "noise line" not in err, err
        print("  ok  loop 子进程求解/确认进度行实时转发")


def test_run_json_command_timeout_kills_process_group():
    """loop 子进程超时 kill 整个进程组，不留下 prepare 派生的子进程。"""
    mod = load_mod()
    import time
    with tempfile.TemporaryDirectory() as td:
        script = os.path.join(td, "spawn.py")
        pid_file = os.path.join(td, "child.pid")
        out_path = os.path.join(td, "out.json")
        open(script, "w", encoding="utf-8").write(
            "import subprocess, sys, time\n"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            "open(sys.argv[2], 'w', encoding='utf-8').write(str(p.pid))\n"
            "time.sleep(30)\n")
        payload = mod.run_json_command(
            [sys.executable, script, out_path, pid_file], out_path, 0.4)
        assert payload.get("__timeout") is True, payload
        child_pid = int(open(pid_file, encoding="utf-8").read())
        alive = True
        deadline = time.time() + 3.0
        while time.time() < deadline:
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                alive = False
                break
            time.sleep(0.05)
        assert alive is False, f"子进程 {child_pid} 仍存活"
        print("  ok  loop 超时清理整棵子进程树")


def test_owned_pair_count_rejects_corrupt_and_reads_real_pairs():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "owned.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod._owned_pair_count(bad)
        except RuntimeError as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏拥有缓存应报错")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"pets": [{"name": "坏", "raceId": "x"}]}, f)
        try:
            mod._owned_pair_count(bad)
        except RuntimeError as exc:
            assert "非法" in str(exc), exc
        else:
            raise AssertionError("非法精灵记录应报错")
        idx = json.load(open(os.path.join(ROOT, "docs", "data", "spirits-index.json"), encoding="utf-8"))
        owner_name, contract_name = idx["rows"][0][1], idx["rows"][1][1]
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"pets": [
                {"id": 101, "raceId": 1, "name": owner_name, "bag": "pack"},
                {"id": 102, "raceId": 2, "name": contract_name, "bag": "pack",
                 "summonerId": 101, "summonerRaceId": 1},
            ]}, f, ensure_ascii=False)
        assert mod._owned_pair_count(bad) == 1
    print("  ok  loop 拥有缓存契约配对计数与损坏拒绝")


def test_cli_rejects_nonpositive_wait_ms():
    mod = load_mod()
    assert mod.main(["--wait-ms", "0"]) == 2
    print("  ok  loop 拒绝非正 --wait-ms")


def main():
    test_preview_readonly_runs_info_and_prepare_only()
    test_cli_rejects_nonpositive_wait_ms()
    test_apply_failure_calibrate_replay_then_win_until_complete()
    test_replay_failure_stops_without_second_fight()
    test_cli_requires_user_said_and_rejects_offline_apply()
    test_profile_flags_and_solve_options_passthrough()
    test_prepare_timeout_scales_with_candidates()
    test_owned_pair_count_rejects_corrupt_and_reads_real_pairs()
    test_run_json_command_forwards_progress_lines()
    test_run_json_command_timeout_kills_process_group()
    print("aoqi-lingchuwen-loop tests passed")


if __name__ == "__main__":
    main()
