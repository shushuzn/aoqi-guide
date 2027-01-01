#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""硬约束代码门禁（scripts/aoqi-compliance-guard.py）离线测试。"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD_PATH = os.path.join(ROOT, "scripts", "aoqi-compliance-guard.py")


def load_guard():
    spec = importlib.util.spec_from_file_location("aoqi_compliance_guard_test", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def valid_stage():
    return {
        "enemy_panel": {"100": {"life": 1000, "pa": 500, "min_ma": 700}},
        "enemy_inference": {
            "schema": "aoqi-enemy-inference/1",
            "units": {"100": {"fields": {
                "life": {"value": 1000, "samples": 1, "method": "server_maxHp_battle_start_inverse",
                         "adopted": True},
                "pa": {"value": 500, "samples": 2, "method": "damage_inversion_mean_2", "adopted": True},
                "min_ma": {"value": 700, "samples": 3,
                           "method": "damage_inversion_lethal_lower_bound", "adopted": True},
            }}},
        },
        "own_team_stats_add": {"life": 960000},
        "own_team_stats_add_source": "SS4LevelConfig attrs 第3项经进场maxHp验证",
    }


def test_rule_read_receipt_freshness():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td:
        receipt = os.path.join(td, "rule-read.json")
        assert mod.verify_rule_read(receipt)["ok"] is False
        doc = mod.record_rule_read(receipt)
        assert mod.verify_rule_read(receipt)["ok"] is True
        assert set(doc["files"]) == set(mod.RULE_FILES)
        tampered = copy.deepcopy(doc)
        first = next(iter(tampered["files"]))
        tampered["files"][first]["sha256"] = "0" * 64
        with open(receipt, "w", encoding="utf-8") as fh:
            json.dump(tampered, fh)
        res = mod.verify_rule_read(receipt)
        assert res["ok"] is False and any("已变化" in x for x in res["issues"]), res
    print("  ok  回合开始规则重读回执可验证，摘要被改或缺失即拦截")


def test_stop_classification_forces_continuation():
    mod = load_guard()
    for reason in ("progress", "tests-passed", "commit-pushed", "replay-gate-failed",
                   "confirm-failed", "no-solution-found", "investigation-only", "verbal-progress"):
        bare = mod.classify_stop(reason)
        assert bare["terminal"] is False and bare["allowed"] is False
        assert any("next_action" in x for x in bare["issues"]), bare
        cont = mod.classify_stop(reason, next_action="继续求解/校准", evidence="阶段状态已变化")
        assert cont["terminal"] is False and cont["mustContinue"] is True and cont["allowed"] is False
        assert cont["ok"] is True and not cont["issues"]
    assert mod.classify_stop("complete", goal_complete=True)["terminal"] is True
    assert mod.classify_stop("whatever", external_blocker="offline")["allowed"] is True
    bad = mod.classify_stop("whatever", next_action="继续", evidence="x")
    assert bad["allowed"] is False and any("未知" in x for x in bad["issues"])
    print("  ok  内部状态/测试通过/提交均非终点；缺 next_action 或未知原因直接判违规")


def valid_no_solution_proof():
    return {
        "stage": "seasonpve_tower0_floor40",
        "solution_found": False,
        "verdict": "no_solution_found",
        "candidateStats": {
            "candidateConfigs": 18,
            "simulationCalls": 360,
        },
        "evalGuard": {
            "exhausted": False,
            "budgetExhausted": False,
            "timedOut": False,
        },
        "blockReasons": [{"code": "no_qualifying_lineup", "message": "未找到满足胜利条件的布阵"}],
    }


def test_local_no_solution_requires_valid_solve_proof():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td:
        proof_path = os.path.join(td, "solve.json")
        with open(proof_path, "w", encoding="utf-8") as fh:
            json.dump(valid_no_solution_proof(), fh)
        assert mod.audit_no_solution_proof(proof_path)["ok"] is True
        ok = mod.classify_stop("local-proven-no-solution", no_solution_proof=proof_path)
        assert ok["terminal"] is True and ok["allowed"] is True, ok
        missing = mod.classify_stop("local-proven-no-solution")
        assert missing["allowed"] is False and missing["terminal"] is False and missing["mustContinue"] is True
        assert any("本地模拟无解证明" in x for x in missing["issues"]), missing
        blocker_missing = mod.classify_stop("progress", external_blocker="local-proven-no-solution")
        assert blocker_missing["allowed"] is False and blocker_missing["terminal"] is False
        for mutate, hint in (
            (lambda d: d.__setitem__("solution_found", True), "solution_found"),
            (lambda d: d.__setitem__("verdict", "incomplete_model"), "verdict"),
            (lambda d: d.pop("stage"), "stage"),
            (lambda d: d["candidateStats"].__setitem__("simulationCalls", 0), "simulationCalls"),
            (lambda d: d["candidateStats"].__setitem__("candidateConfigs", 0), "candidateConfigs"),
            (lambda d: d["evalGuard"].__setitem__("budgetExhausted", True), "预算"),
            (lambda d: d["evalGuard"].__setitem__("timedOut", True), "时限"),
            (lambda d: d.__setitem__("blockReasons", [{"code": "threshold_not_met"}]), "no_qualifying_lineup"),
        ):
            bad = valid_no_solution_proof()
            mutate(bad)
            with open(proof_path, "w", encoding="utf-8") as fh:
                json.dump(bad, fh)
            res = mod.audit_no_solution_proof(proof_path)
            assert res["ok"] is False, (hint, res)
            bad_stop = mod.classify_stop("local-proven-no-solution", no_solution_proof=proof_path)
            assert bad_stop["allowed"] is False and bad_stop["terminal"] is False, bad_stop
    print("  ok  本地模拟无解退出必须有真实 solve 无解证明；缺证明/未模拟/预算超时/门槛不足全部拦截")


def test_stage_calibration_blocks_single_sample_and_unsourced_stats():
    mod = load_guard()
    assert mod.audit_stage_calibration(valid_stage())["ok"] is True
    bad_single = valid_stage()
    bad_single["enemy_panel"]["100"]["ma"] = 3114000
    bad_single["enemy_inference"]["units"]["100"]["fields"]["ma"] = {
        "value": 3114000, "samples": 1, "method": "damage_inversion_single_sample", "adopted": True}
    res = mod.audit_stage_calibration(bad_single)
    assert res["ok"] is False and any("样本" in x and "ma" in x for x in res["issues"]), res
    bad_unadopted = valid_stage()
    bad_unadopted["enemy_inference"]["units"]["100"]["fields"]["pa"]["adopted"] = False
    res2 = mod.audit_stage_calibration(bad_unadopted)
    assert res2["ok"] is False and any("adopted" in x for x in res2["issues"]), res2
    bad_value = valid_stage()
    bad_value["enemy_panel"]["100"]["pa"] = 999
    assert mod.audit_stage_calibration(bad_value)["ok"] is False
    bad_missing = valid_stage()
    del bad_missing["enemy_inference"]["units"]["100"]["fields"]["pa"]
    assert mod.audit_stage_calibration(bad_missing)["ok"] is False
    bad_source = valid_stage()
    bad_source["own_team_stats_add_source"] = ""
    assert mod.audit_stage_calibration(bad_source)["ok"] is False
    print("  ok  stage 单样本/未采用/数值不一致/无审计/无来源参数全部拦截")


def test_gate_rejects_random_policy_and_missing_calibration():
    mod = load_guard()
    gate = {
        "schema": "aoqi-replay-gate/1", "ok": True, "policy": "column",
        "checks": {
            "outcomeReplay": {"ok": True, "matchedSeeds": [1]},
            "calibrationEvidence": {"ok": True, "issues": []},
        },
    }
    assert mod.audit_gate_document(gate)["ok"] is True
    for mutate in (
        lambda d: d.__setitem__("policy", "random"),
        lambda d: d.pop("policy"),
        lambda d: d["checks"]["outcomeReplay"].__setitem__("matchedSeeds", []),
        lambda d: d["checks"].pop("calibrationEvidence"),
        lambda d: d.__setitem__("ok", False),
    ):
        bad = copy.deepcopy(gate)
        mutate(bad)
        assert mod.audit_gate_document(bad)["ok"] is False, bad
    print("  ok  gate 强制 column 策略、非空 matchedSeeds 与校准审计")


def test_progress_receipt_requires_visible_formatted_progress():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td:
        receipt = os.path.join(td, "r.json")
        mod.record_rule_read(receipt)
        assert mod.audit_progress_receipt(receipt)["ok"] is False
        with_ctx = contextlib.redirect_stdout(io.StringIO())
        with with_ctx:
            assert mod.main(["progress", "--receipt", receipt, "--message", "已升级"]) == 2
            assert mod.main(["progress", "--receipt", receipt,
                             "--message", "关键进展：圣树等级19→26（耗时 1.5s）"]) == 2
            assert mod.main(["progress", "--receipt", receipt,
                             "--message", "关键进展：圣树等级19→26（耗时 1.5s）",
                             "--visible-in-reply"]) == 0
        assert mod.audit_progress_receipt(receipt)["ok"] is True
        assert mod.audit_progress_receipt(receipt)["validCount"] == 1
        tampered = json.load(open(receipt, encoding="utf-8"))
        tampered["progress"].append({"message": "关键进展：没有耗时"})
        with open(receipt, "w", encoding="utf-8") as fh:
            json.dump(tampered, fh)
        res = mod.audit_progress_receipt(receipt)
        assert res["ok"] is False and any("格式不合规" in x for x in res["issues"]), res
    print("  ok  关键进展必须有合规格式并写入回合回执，缺记录或格式错误即拦截")


def test_progress_receipt_rejects_long_silent_gap():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        receipt = os.path.join(td, "r.json")
        assert mod.main(["begin", "--out", receipt]) == 0
        doc = json.load(open(receipt, encoding="utf-8"))
        doc["recordedAt"] = "2027-01-01T00:00:00Z"
        with open(receipt, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        assert mod.main(["progress", "--receipt", receipt,
                         "--message", "关键进展：长时间操作完成（耗时 600.0s）",
                         "--visible-in-reply"]) == 0
        res = mod.audit_progress_receipt(receipt)
        assert res["ok"] is False and any("间隔超过" in x for x in res["issues"]), res
    print("  ok  相邻关键进展间隔超过 300 秒即判违规，禁止长时间静默")


def test_progress_requires_explicit_reply_visibility_marker():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        receipt = os.path.join(td, "r.json")
        assert mod.main(["begin", "--out", receipt]) == 0
        assert mod.main(["progress", "--receipt", receipt,
                         "--message", "关键进展：只写回执不算输出（耗时 1.0s）"]) == 2
        doc = json.load(open(receipt, encoding="utf-8"))
        assert not doc.get("progress")
        assert mod.main(["progress", "--receipt", receipt,
                         "--message", "关键进展：已写入回话正文（耗时 1.0s）",
                         "--visible-in-reply"]) == 0
        doc = json.load(open(receipt, encoding="utf-8"))
        entry = doc["progress"][0]
        assert entry["channel"] == "reply" and entry["visibleInReply"] is True
    print("  ok  进展落账必须先出现在回话正文并显式标记 visibleInReply")


def test_improvement_check_requires_real_code_or_rule_change():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as logdir:
        log = os.path.join(logdir, "check.log")
        with open(log, "w", encoding="utf-8") as fh:
            fh.write("测试汇总：94/94 通过，并行 8，耗时 1.0s\n")
        subprocess.run(["git", "init", "-q", td], check=True)
        subprocess.run(["git", "-C", td, "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", td, "config", "user.name", "t"], check=True)
        os.makedirs(os.path.join(td, "scripts"))
        os.makedirs(os.path.join(td, "tests"))
        open(os.path.join(td, "scripts", "x.py"), "w", encoding="utf-8").write("print(1)\n")
        open(os.path.join(td, "tests", "test_x.py"), "w", encoding="utf-8").write("print(1)\n")
        subprocess.run(["git", "-C", td, "add", "scripts/x.py", "tests/test_x.py"], check=True)
        subprocess.run(["git", "-C", td, "commit", "-q", "-m", "code change"], check=True)
        sha = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"], text=True,
                             capture_output=True, check=True).stdout.strip()
        # 未推送：失败
        unpushed = mod.audit_improvement_commit(sha, repo_root=td, test_log=log)
        assert unpushed["ok"] is False and any("尚未推送" in x for x in unpushed["issues"]), unpushed
        subprocess.run(["git", "-C", td, "update-ref", "refs/remotes/origin/main", sha], check=True)
        ok = mod.audit_improvement_commit(sha, repo_root=td, test_log=log)
        assert ok["ok"] is True and ok["codeFiles"] and ok["pushed"] and ok["worktreeClean"], ok
        assert ok["terminal"] is False and ok["mustContinue"] is True and ok["nextAction"], ok
        bad = mod.audit_improvement_commit("not-a-real-commit", repo_root=td, test_log=log)
        assert bad["ok"] is False and any("无法读取提交" in x for x in bad["issues"]), bad
        missing_log = mod.audit_improvement_commit(sha, repo_root=td)
        assert missing_log["ok"] is False and any("--test-log" in x for x in missing_log["issues"]), missing_log
        badlog = os.path.join(td, "bad.log")
        with open(badlog, "w", encoding="utf-8") as fh:
            fh.write("测试汇总：93/94 通过\n")
        res_badlog = mod.audit_improvement_commit(sha, repo_root=td, test_log=badlog)
        assert res_badlog["ok"] is False and any("测试未全部通过" in x for x in res_badlog["issues"]), res_badlog
        # 只改无关文件不算改进，且脏工作区被拦截
        open(os.path.join(td, "note.txt"), "w", encoding="utf-8").write("verbal only\n")
        subprocess.run(["git", "-C", td, "add", "note.txt"], check=True)
        subprocess.run(["git", "-C", td, "commit", "-q", "-m", "doc note"], check=True)
        sha2 = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"], text=True,
                              capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "-C", td, "update-ref", "refs/remotes/origin/main", sha2], check=True)
        noncode = mod.audit_improvement_commit(sha2, repo_root=td, test_log=log)
        assert noncode["ok"] is False and any("不能算改进" in x for x in noncode["issues"]), noncode
        open(os.path.join(td, "scripts", "dirty.py"), "w", encoding="utf-8").write("x\n")
        dirty = mod.audit_improvement_commit(sha, repo_root=td, test_log=log)
        assert dirty["ok"] is False and any("工作区不干净" in x for x in dirty["issues"]), dirty
        os.remove(os.path.join(td, "scripts", "dirty.py"))
        open(os.path.join(td, "scripts", "y.py"), "w", encoding="utf-8").write("print(2)\n")
        subprocess.run(["git", "-C", td, "add", "scripts/y.py"], check=True)
        subprocess.run(["git", "-C", td, "commit", "-q", "-m", "code only"], check=True)
        sha3 = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"], text=True,
                              capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "-C", td, "update-ref", "refs/remotes/origin/main", sha3], check=True)
        notest = mod.audit_improvement_commit(sha3, repo_root=td, test_log=log)
        assert notest["ok"] is False and any("tests/" in x for x in notest["issues"]), notest
    print("  ok  改进必须有真实代码/规则/测试提交且已推送、工作区干净、测试全部通过")


def test_stop_check_blocks_dirty_worktree_exit():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as outdir:
        subprocess.run(["git", "init", "-q", td], check=True)
        subprocess.run(["git", "-C", td, "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", td, "config", "user.name", "t"], check=True)
        for rel in mod.RULE_FILES:
            dst = os.path.join(td, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as src, open(dst, "w", encoding="utf-8") as out:
                out.write(src.read())
        subprocess.run(["git", "-C", td, "add", "."], check=True)
        subprocess.run(["git", "-C", td, "commit", "-q", "-m", "rules"], check=True)
        receipt = os.path.join(outdir, "receipt.json")
        mod.record_rule_read(receipt, repo_root=td)
        mod.append_progress(receipt, "关键进展：流程门禁测试写入正文（耗时 0.50s）", visible_in_reply=True)
        with contextlib.redirect_stdout(io.StringIO()):
            assert mod.main(["stop-check", "--receipt", receipt, "--reason", "complete",
                             "--goal-complete", "--require-clean-worktree", "--repo-root", td]) == 0
        open(os.path.join(td, "uncommitted.txt"), "w", encoding="utf-8").write("dirty\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["stop-check", "--receipt", receipt, "--reason", "complete",
                           "--goal-complete", "--require-clean-worktree", "--repo-root", td])
        assert rc == 2, rc
        res = json.loads(buf.getvalue())
        assert res["allowed"] is False and res["mustContinue"] is True
        assert any("未提交改动" in x for x in res["issues"]), res
    print("  ok  终止前校验工作区干净：带未提交改动不得擅自退出")


def test_solve_result_is_never_terminal():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td:
        partial = os.path.join(td, "partial.json")
        json.dump({"solution_found": False, "verdict": "no_solution_found",
                   "stage": "lingchuzhengli-2", "candidateStats": {"simulationCalls": 4634, "candidateConfigs": 4},
                   "evalGuard": {"timedOut": False, "budgetExhausted": False},
                   "blockReasons": [{"code": "no_qualifying_lineup"}], "pool_top": 10, "pool_before_top": 236}, open(partial, "w"))
        res = mod.audit_solve_result(partial)
        assert res["mustContinue"] is True and res["allowed"] is False and res["terminal"] is False
        assert any("pool_top" in x for x in res["issues"]), res
        found = os.path.join(td, "found.json")
        json.dump({"solution_found": True, "verdict": "ok"}, open(found, "w"))
        res2 = mod.audit_solve_result(found)
        assert res2["mustContinue"] is True and res2["allowed"] is False and res2["terminal"] is False
        assert "confirm" in res2["nextAction"]
    print("  ok  solve-check：求解成功/未找到/无解证明均非终态，禁止直接结束")


def test_cli_exit_codes():
    mod = load_guard()
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        receipt = os.path.join(td, "r.json")
        assert mod.main(["begin", "--out", receipt]) == 0
        assert mod.main(["verify", "--receipt", receipt]) == 0
        stage_path = os.path.join(td, "s.json")
        with open(stage_path, "w", encoding="utf-8") as fh:
            json.dump(valid_stage(), fh)
        assert mod.main(["stage-check", "--stage-file", stage_path]) == 0
        assert mod.main(["stop-check", "--receipt", receipt, "--reason", "progress"]) == 2
        assert mod.main(["stop-check", "--receipt", receipt, "--reason", "progress",
                         "--next-action", "继续", "--evidence", "ok"]) == 3
        assert mod.main(["progress", "--receipt", receipt,
                         "--message", "关键进展：阶段完成，数值+1（耗时 0.50s）"]) == 2
        assert mod.main(["progress", "--receipt", receipt,
                         "--message", "关键进展：阶段完成，数值+1（耗时 0.50s）",
                         "--visible-in-reply"]) == 0
        assert mod.main(["stop-check", "--receipt", receipt, "--reason", "progress",
                         "--next-action", "继续", "--evidence", "ok"]) == 3
        assert mod.main(["stop-check", "--receipt", receipt,
                         "--reason", "complete", "--goal-complete"]) == 0
        assert mod.main(["stop-check", "--receipt", receipt,
                         "--reason", "local-proven-no-solution"]) == 2
        proof_path = os.path.join(td, "no-solution.json")
        with open(proof_path, "w", encoding="utf-8") as fh:
            json.dump(valid_no_solution_proof(), fh)
        assert mod.main(["stop-check", "--receipt", receipt,
                         "--reason", "local-proven-no-solution",
                         "--no-solution-proof", proof_path]) == 0
    print("  ok  CLI 退出码：终止 0、非终止状态即使字段完整也禁止结束(3)、违规 2")


def main() -> int:
    test_rule_read_receipt_freshness()
    test_stop_classification_forces_continuation()
    test_local_no_solution_requires_valid_solve_proof()
    test_stage_calibration_blocks_single_sample_and_unsourced_stats()
    test_gate_rejects_random_policy_and_missing_calibration()
    test_progress_receipt_requires_visible_formatted_progress()
    test_progress_receipt_rejects_long_silent_gap()
    test_progress_requires_explicit_reply_visibility_marker()
    test_solve_result_is_never_terminal()
    test_improvement_check_requires_real_code_or_rule_change()
    test_stop_check_blocks_dirty_worktree_exit()
    test_cli_exit_codes()
    print("aoqi compliance guard tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
