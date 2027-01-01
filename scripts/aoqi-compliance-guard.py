#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号操作/模拟门禁的硬约束代码校验。

覆盖五条项目硬约束：
1. 回合开始必须重读主规则文件并留下可校验摘要（begin / verify）。
2. 只有目标完成或外部条件阻断才允许结束；progress/测试通过/已提交/
   replay-gate-failed/confirm-failed/no-solution-found 等内部状态必须继续。
3. 每次回复前检查 next_action；非终止状态缺 next_action 直接判违规。
4. 不得用临时/无证据参数让门禁变绿：stage 的 enemy_panel 非 life 字段必须
   有 enemy_inference 采用记录且 samples>=2；replay gate 必须 policy=column
   且带校准审计；own_team_stats_add 必须带来源。
5. 以上规则由本脚本与 replay_gate/测试强制执行，不依赖口头约定。
6. 本地模拟无解（local-proven-no-solution）必须提供真实的 sim/solve.py 无解输出，
   verdict=no_solution_found、blockReasons 含 no_qualifying_lineup、实际模拟场次>0
   且预算/时限未耗尽；缺证明或未跑完一律不得以无解退出。
7. 关键节点必须向用户输出可见进展，并以 progress 命令写入回执；stop-check
   必须带 --receipt 且回执含至少一条格式合规的「关键进展：…（耗时 X.XXs）」记录。
   回执中相邻关键进展的时间间隔不得超过 300 秒，防止长时间静默执行。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_compliance_write_utils", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
RULE_FILES = (
    "skills/aoqi-guide/SKILL.md",
    "skills/aoqi-guide/references/newbietraining-challenge.md",
)

# 只有这些外部条件/目标完成允许结束。
TERMINAL_REASONS = {
    "complete",
    "goal-complete",
    "win",
    "offline",
    "shutdown",
    "credential-invalid",
    "user-interrupt",
    "local-proven-no-solution",
}

# 这些内部状态不是终点；没有 next_action 视为违规，有 next_action 也必须继续执行。
INTERNAL_CONTINUE_REASONS = {
    "progress",
    "tests-passed",
    "commit-pushed",
    "replay-gate-failed",
    "confirm-failed",
    "no-solution-found",
    "fallback-blocked",
    "solve-failed",
    "missing-panel",
    "missing-pool",
    "missing-owned",
    "challenge-no-result",
    "challenge-bad-win",
    "panel-refresh-failed",
    "max-attempts",
    "duration-limit",
    "loop-ended",
    "exception",
    "battle-lost",
    "investigation-only",
    "verbal-progress",
}


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rule_paths(repo_root: str) -> dict[str, str]:
    return {rel: os.path.join(repo_root, rel) for rel in RULE_FILES}


def record_rule_read(receipt_path: str, repo_root: str = ROOT) -> dict[str, Any]:
    """真实读取主规则文件并写入带 sha256 的回执（仓库外）。"""
    files = {}
    for rel, path in _rule_paths(repo_root).items():
        if not os.path.isfile(path):
            raise ValueError(f"规则文件不存在：{path}")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if not text.strip():
            raise ValueError(f"规则文件为空：{path}")
        files[rel] = {"sha256": _sha256_file(path), "bytes": len(text.encode("utf-8"))}
    receipt = {
        "schema": "aoqi-rule-read/1",
        "recordedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": files,
    }
    out_path = WRITE_UTILS.assert_outside_repo(
        receipt_path, label="--out", repo_root=repo_root)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, receipt, indent=2)
    return receipt


def verify_rule_read(receipt_path: str, repo_root: str = ROOT) -> dict[str, Any]:
    """校验回合开始重读回执仍与当前规则文件一致。"""
    issues: list[str] = []
    if not os.path.isfile(receipt_path):
        return {"ok": False, "issues": [f"缺少回合开始规则重读回执：{receipt_path}"]}
    try:
        with open(receipt_path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "issues": [f"规则重读回执损坏：{exc}"]}
    if doc.get("schema") != "aoqi-rule-read/1":
        issues.append("规则重读回执 schema 非 aoqi-rule-read/1")
    files = doc.get("files") if isinstance(doc.get("files"), dict) else {}
    for rel, path in _rule_paths(repo_root).items():
        rec = files.get(rel)
        if not isinstance(rec, dict):
            issues.append(f"回执未记录规则文件：{rel}")
            continue
        if not os.path.isfile(path):
            issues.append(f"规则文件缺失：{rel}")
            continue
        cur = _sha256_file(path)
        if rec.get("sha256") != cur:
            issues.append(f"规则文件已变化，必须重新 begin 重读：{rel}")
    return {"ok": not issues, "issues": issues}


def _nonempty_source(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return bool(value)
    return False


def _num_equal(a: Any, b: Any, tol: float = 1e-6) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return False


def audit_stage_calibration(stage: dict[str, Any], *, require_audit: bool = True) -> dict[str, Any]:
    """校验 stage 没有单样本/无证据/来源缺失的临时参数。"""
    issues: list[str] = []
    if not isinstance(stage, dict):
        return {"ok": False, "issues": ["stage 不是 JSON 对象"]}
    if stage.get("own_team_stats_add"):
        if not _nonempty_source(stage.get("own_team_stats_add_source")):
            issues.append("own_team_stats_add 缺少 own_team_stats_add_source 来源记录")
    panel = stage.get("enemy_panel") if isinstance(stage.get("enemy_panel"), dict) else {}
    inference = stage.get("enemy_inference") if isinstance(stage.get("enemy_inference"), dict) else {}
    units = inference.get("units") if isinstance(inference.get("units"), dict) else {}
    if require_audit and panel and not units:
        issues.append("enemy_panel 缺少 enemy_inference.units 校准审计")
    for sid, fields in panel.items():
        if not isinstance(fields, dict):
            continue
        audits = ((units.get(str(sid)) or {}).get("fields") or {}) if units else {}
        for field, value in fields.items():
            if not units and not require_audit:
                continue
            rec = audits.get(field)
            if not isinstance(rec, dict):
                issues.append(f"{sid}.{field}: enemy_panel 数值无 enemy_inference 对应审计字段")
                continue
            if rec.get("adopted") is not True:
                issues.append(f"{sid}.{field}: enemy_inference 未标记 adopted=true，不得写入 enemy_panel")
            method = str(rec.get("method") or "")
            samples = rec.get("samples")
            is_server_maxhp = method.startswith("server_maxHp")
            if not is_server_maxhp:
                try:
                    sample_count = int(samples)
                except (TypeError, ValueError):
                    sample_count = 0
                if sample_count < 2:
                    issues.append(
                        f"{sid}.{field}: 非生命字段仅 {sample_count} 个样本（门槛>=2），禁止以此让门禁变绿"
                    )
            if "value" in rec and not _num_equal(rec.get("value"), value):
                issues.append(f"{sid}.{field}: enemy_panel={value} 与审计值 {rec.get('value')} 不一致")
    return {"ok": not issues, "issues": issues}


def audit_gate_document(doc: dict[str, Any], *, require_calibration: bool = True) -> dict[str, Any]:
    """校验回放门禁结果未被随机策略/无证据参数洗绿。"""
    issues: list[str] = []
    if not isinstance(doc, dict):
        return {"ok": False, "issues": ["gate 文档不是 JSON 对象"]}
    if doc.get("schema") != "aoqi-replay-gate/1":
        issues.append("gate schema 非 aoqi-replay-gate/1")
    if doc.get("ok") is not True:
        issues.append("gate.ok 不是 true")
    if doc.get("policy") != "column":
        issues.append(f"gate policy={doc.get('policy')!r} 非强制的 column（禁止 random 挑 seed 过门禁）")
    checks = doc.get("checks") if isinstance(doc.get("checks"), dict) else {}
    outcome = checks.get("outcomeReplay") if isinstance(checks.get("outcomeReplay"), dict) else {}
    if outcome.get("ok") is not True or not outcome.get("matchedSeeds"):
        issues.append("gate outcomeReplay 未 ok 或无 matchedSeeds")
    if require_calibration:
        cal = checks.get("calibrationEvidence")
        if not isinstance(cal, dict) or cal.get("ok") is not True:
            issues.append("gate 缺少通过的 calibrationEvidence 校准证据审计")
    return {"ok": not issues, "issues": issues}


def classify_stop(
    reason: str,
    *,
    goal_complete: bool = False,
    external_blocker: str | None = None,
    next_action: str | None = None,
    evidence: str | None = None,
    no_solution_proof: str | None = None,
) -> dict[str, Any]:
    """判断当前回复能否结束；返回 allowed(可发送)、terminal(真结束)与必须继续标记。"""
    reason = str(reason or "").strip()
    blocker = str(external_blocker or "").strip()
    next_action = str(next_action or "").strip()
    evidence = str(evidence or "").strip()
    wants_local_no_solution = reason == "local-proven-no-solution" or blocker == "local-proven-no-solution"
    terminal = False
    if goal_complete and reason in {"complete", "goal-complete", "win"}:
        terminal = True
    elif blocker in TERMINAL_REASONS - {"complete", "goal-complete", "win"}:
        terminal = True
        reason = blocker
    elif reason in TERMINAL_REASONS:
        terminal = True
    if terminal and wants_local_no_solution:
        proof = audit_no_solution_proof(no_solution_proof)
        if not proof.get("ok"):
            return {
                "ok": False,
                "allowed": False,
                "terminal": False,
                "mustContinue": True,
                "reason": "local-proven-no-solution",
                "nextAction": "补齐真实关卡模型并运行本地 sim/solve.py；仅当输出可校验的无解证明时才能退出",
                "issues": proof.get("issues") or ["本地模拟无解证明未通过校验"],
            }
    if terminal:
        return {
            "ok": True, "allowed": True, "terminal": True,
            "mustContinue": False, "reason": reason, "issues": [],
        }
    issues: list[str] = []
    if reason not in INTERNAL_CONTINUE_REASONS:
        issues.append(f"未知 stopReason={reason!r}，不得以此结束")
    if not next_action:
        issues.append("非终止状态缺少 next_action：回复结尾前必须检查并写出可执行下一步")
    if not evidence:
        issues.append("非终止状态缺少 evidence：进展必须带可核验的关键结果或数值")
    # 非终止状态即使 next_action/evidence 齐全也一律不允许结束：
    # 进展、测试通过、提交推送、确认失败等都只是继续态，必须继续执行。
    return {
        "ok": not issues,
        "allowed": False,
        "terminal": False,
        "mustContinue": True,
        "reason": reason or "progress",
        "nextAction": next_action or None,
        "issues": issues,
    }


PROGRESS_MESSAGE_RE = re.compile(r"^关键进展：.+（耗时 \d+(?:\.\d+)?s）$")


IMPROVEMENT_CHANGE_PREFIXES = ("scripts/", "sim/", "skills/", "tests/", "docs/", "Makefile")


def audit_improvement_commit(commit: str, repo_root: str = ROOT,
                             test_log: str | None = None) -> dict[str, Any]:
    """校验一次“改进”有真实代码/规则/测试改动、已推送、工作区干净且测试通过。"""
    sha = str(commit or "").strip()
    issues: list[str] = []
    if not sha:
        return {"ok": False, "issues": ["improvement-check 必须提供 --commit <提交号>"]}
    proc = subprocess.run(
        ["git", "-C", repo_root, "show", "--name-only", "--pretty=format:", sha],
        text=True, capture_output=True,
    )
    if proc.returncode != 0:
        return {"ok": False, "issues": [f"无法读取提交 {sha}：{(proc.stderr or '').strip() or 'git show 失败'}"]}
    files = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if not files:
        issues.append(f"提交 {sha} 没有任何文件改动")
    touched = [f for f in files if f.startswith(IMPROVEMENT_CHANGE_PREFIXES)]
    if files and not touched:
        issues.append(f"提交 {sha} 只改了非代码/规则/测试文件，不能算改进：{files}")
    if files and not any(f.startswith("tests/") for f in files):
        issues.append(f"提交 {sha} 未包含 tests/ 回归测试改动，改进必须有可重复验证的测试证据")
    pushed = subprocess.run(
        ["git", "-C", repo_root, "merge-base", "--is-ancestor", sha, "origin/main"],
        text=True, capture_output=True,
    )
    if pushed.returncode != 0:
        issues.append(f"提交 {sha} 尚未推送到 origin/main")
    status = subprocess.run(["git", "-C", repo_root, "status", "--porcelain"], text=True, capture_output=True)
    dirty = [x for x in (status.stdout or "").splitlines() if x.strip()]
    if dirty:
        issues.append("工作区不干净：" + "；".join(dirty[:5]))
    log_text = ""
    if test_log:
        try:
            with open(test_log, encoding="utf-8", errors="ignore") as fh:
                log_text = fh.read()
        except OSError as exc:
            issues.append(f"无法读取测试日志 {test_log}：{exc}")
        else:
            matches = re.findall(r"测试汇总：(\d+)/(\d+) 通过", log_text)
            if not matches:
                issues.append("测试日志缺少「测试汇总：N/N 通过」记录")
            else:
                passed, total = map(int, matches[-1])
                if passed <= 0 or passed != total:
                    issues.append(f"测试未全部通过：{passed}/{total}")
    else:
        issues.append("improvement-check 必须提供 --test-log <make check 日志>")
    head = subprocess.run(["git", "-C", repo_root, "rev-parse", "HEAD"], text=True, capture_output=True)
    out = {"ok": not issues, "commit": sha, "files": files, "codeFiles": touched,
           "pushed": pushed.returncode == 0, "worktreeClean": not dirty,
           "testSummary": (matches[-1] if test_log and matches else None),
           "head": (head.stdout or "").strip() or None,
           "terminal": False, "mustContinue": True,
           "nextAction": "改进校验通过仅为中间节点，必须继续执行用户点名的原任务/校准闭环，直到目标完成或 stop-check 允许的外部阻断",
           "issues": issues}
    return out
PROGRESS_MAX_GAP_SEC = 300


def _parse_utc_ts(value: Any) -> float | None:
    """解析回执时间戳（UTC，ISO8601 Z），无法解析返回 None。"""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        import datetime
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def append_progress(receipt_path: str, message: str, *, visible_in_reply: bool = False) -> dict[str, Any]:
    """把一条已在回话正文输出的关键进展追加到回合回执（仓库外）。"""
    text = str(message or "").strip()
    if not PROGRESS_MESSAGE_RE.match(text):
        raise ValueError("关键进展消息格式必须为：关键进展：<结果/关键数值变化>（耗时 X.XXs）")
    if not visible_in_reply:
        raise ValueError("禁止只写回执：必须先把同一句关键进展输出到回话正文，再传 --visible-in-reply 落账")
    if not os.path.isfile(receipt_path):
        raise ValueError(f"缺少回合开始规则重读回执：{receipt_path}")
    with open(receipt_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict):
        raise ValueError("回合回执必须是 JSON 对象")
    entries = doc.get("progress")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise ValueError("回合回执 progress 必须为列表")
    entries.append({"recordedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "channel": "reply", "visibleInReply": True, "message": text})
    doc["progress"] = entries
    out_path = WRITE_UTILS.assert_outside_repo(receipt_path, label="--receipt")
    WRITE_UTILS.atomic_write_json(out_path, doc, indent=2)
    return {"ok": True, "progressCount": len(entries), "message": text}


def audit_progress_receipt(receipt_path: str | None, repo_root: str = ROOT) -> dict[str, Any]:
    """校验回合回执仍匹配规则文件，且至少有一条格式合规的可见关键进展。"""
    if not receipt_path:
        return {"ok": False, "issues": ["stop-check 必须提供 --receipt <回合开始回执>"]}
    base = verify_rule_read(receipt_path, repo_root=repo_root)
    if not base.get("ok"):
        return {"ok": False, "issues": list(base.get("issues") or ["回合回执无效"])}
    try:
        with open(receipt_path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception as exc:
        return {"ok": False, "issues": [f"读取回合回执失败：{exc}"]}
    entries = doc.get("progress") if isinstance(doc, dict) else None
    issues: list[str] = []
    if not isinstance(entries, list) or not entries:
        issues.append("回合回执缺少可见关键进展记录：关键节点须先输出「关键进展：…（耗时 X.XXs）」并执行 progress 记录")
        entries = []
    valid = 0
    last_ts = _parse_utc_ts(doc.get("recordedAt")) if isinstance(doc, dict) else None
    for idx, entry in enumerate(entries):
        msg = entry.get("message") if isinstance(entry, dict) else None
        visible = isinstance(entry, dict) and entry.get("visibleInReply") is True and entry.get("channel") == "reply"
        if not isinstance(msg, str) or not PROGRESS_MESSAGE_RE.match(msg.strip()):
            issues.append(f"关键进展记录第 {idx + 1} 条格式不合规：{msg!r}")
        elif not visible:
            issues.append(f"关键进展记录第 {idx + 1} 条未标记为已写入回话正文（visibleInReply=true, channel=reply）")
        else:
            valid += 1
        ts = _parse_utc_ts(entry.get("recordedAt")) if isinstance(entry, dict) else None
        if ts is not None and last_ts is not None:
            gap = ts - last_ts
            if gap > PROGRESS_MAX_GAP_SEC:
                issues.append(
                    f"关键进展间隔超过 {PROGRESS_MAX_GAP_SEC} 秒：第 {idx + 1} 条记录距上一条 {gap:.0f}s，"
                    "长时间执行期间必须在中途向用户输出可见关键进展"
                )
        if ts is not None:
            last_ts = ts
    return {"ok": not issues, "issues": issues, "progressCount": len(entries), "validCount": valid}


def audit_no_solution_proof(proof_path: str | None) -> dict[str, Any]:
    """校验本地模拟无解证明（sim/solve.py 输出 JSON）。"""
    issues: list[str] = []
    if not proof_path:
        return {
            "ok": False,
            "issues": ["缺少本地模拟无解证明：必须提供 --no-solution-proof <solve.py 输出 JSON>"],
        }
    if not os.path.isfile(proof_path):
        return {"ok": False, "issues": [f"本地模拟无解证明文件不存在：{proof_path}"]}
    try:
        with open(proof_path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception as exc:
        return {"ok": False, "issues": [f"本地模拟无解证明无法读取：{proof_path}: {exc}"]}
    if not isinstance(doc, dict):
        return {"ok": False, "issues": ["本地模拟无解证明必须是 JSON 对象"]}
    if doc.get("solution_found") is not False:
        issues.append("本地模拟无解证明 solution_found 必须为 false")
    if doc.get("verdict") != "no_solution_found":
        issues.append(f"本地模拟无解证明 verdict 必须为 no_solution_found，实际为 {doc.get('verdict')!r}")
    stage = doc.get("stage")
    if not isinstance(stage, str) or not stage.strip():
        issues.append("本地模拟无解证明缺少非空 stage")
    stats = doc.get("candidateStats")
    if not isinstance(stats, dict):
        issues.append("本地模拟无解证明缺少 candidateStats")
    else:
        calls = stats.get("simulationCalls")
        if isinstance(calls, bool) or not isinstance(calls, int) or calls <= 0:
            issues.append("本地模拟无解证明缺少有效模拟场次 candidateStats.simulationCalls>0")
        configs = stats.get("candidateConfigs")
        if isinstance(configs, bool) or not isinstance(configs, int) or configs <= 0:
            issues.append("本地模拟无解证明缺少有效候选配置数 candidateStats.candidateConfigs>0")
    guard = doc.get("evalGuard")
    if not isinstance(guard, dict):
        issues.append("本地模拟无解证明缺少 evalGuard 预算/时限记录")
    else:
        if guard.get("budgetExhausted") is True:
            issues.append("本地模拟因 eval 预算耗尽中止，不能算本地无解证明")
        if guard.get("timedOut") is True:
            issues.append("本地模拟因墙钟时限超时中止，不能算本地无解证明")
        if guard.get("exhausted") is True:
            issues.append("本地模拟仍处于 exhausted 状态，不能算本地无解证明")
    reasons = doc.get("blockReasons")
    codes = [str(x.get("code")) for x in reasons if isinstance(x, dict)] if isinstance(reasons, list) else []
    if "no_qualifying_lineup" not in codes:
        issues.append("本地模拟无解证明 blockReasons 必须包含 no_qualifying_lineup")
    if any(c in {"threshold_not_met", "seed_partial"} for c in codes):
        issues.append("本地模拟结论属于存活门槛不足/多 seed 未复现，不是本轮无解证明，必须继续求解或确认")
    return {
        "ok": not issues,
        "issues": issues,
        "stage": stage if isinstance(stage, str) else None,
        "verdict": doc.get("verdict"),
        "simulationCalls": ((stats or {}).get("simulationCalls") if isinstance(stats, dict) else None),
    }


def audit_solve_result(path: str) -> dict[str, Any]:
    """校验 solve.py 的结果状态；求解结果只是中间节点，永远不得直接据此结束回复。"""
    issues: list[str] = []
    if not os.path.isfile(path):
        return {"ok": False, "allowed": False, "terminal": False, "mustContinue": True,
                "issues": [f"solve 输出文件不存在：{path}"],
                "nextAction": "重新运行 sim/solve.py 并传入真实输出文件"}
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "allowed": False, "terminal": False, "mustContinue": True,
                "issues": [f"solve 输出无法读取：{exc}"],
                "nextAction": "修复 solve 输出后重新校验"}
    if not isinstance(doc, dict):
        return {"ok": False, "allowed": False, "terminal": False, "mustContinue": True,
                "issues": ["solve 输出必须是 JSON 对象"], "nextAction": "重新运行 sim/solve.py"}
    if doc.get("solution_found") is True:
        next_action = "继续本地 replay/confirm，确认通过后真实写阵挑战，禁止把求解成功当通关"
    else:
        proof = audit_no_solution_proof(path)
        issues.extend(proof.get("issues") or [])
        pt, pb = doc.get("pool_top"), doc.get("pool_before_top")
        if isinstance(pt, int) and isinstance(pb, int) and 0 < pt < pb:
            issues.append(f"本轮求解使用候选预筛(pool_top={pt}<pool_before_top={pb})，未覆盖完整候选池，不能作为无解证明，必须扩大候选池继续求解")
        next_action = "本轮求解未完成不等于无解：必须继续扩大候选池/预算重解，只有通过 stop-check 的完整无解证明才可停"
    return {"ok": not issues, "allowed": False, "terminal": False, "mustContinue": True,
            "solutionFound": doc.get("solution_found") is True,
            "verdict": doc.get("verdict"), "issues": issues, "nextAction": next_action}


def audit_clean_worktree(repo_root: str = ROOT) -> dict[str, Any]:
    """终止前检查：不得带着未提交/未清理的工作区擅自退出。"""
    proc = subprocess.run(["git", "-C", repo_root, "status", "--porcelain"],
                          text=True, capture_output=True)
    if proc.returncode != 0:
        return {"ok": False, "dirty": [], "issues": [f"无法读取 git 工作区状态：{(proc.stderr or '').strip()}"]}
    dirty = [line for line in (proc.stdout or "").splitlines() if line.strip()]
    issues = []
    if dirty:
        issues.append("工作区有未提交改动，禁止带未完成改动擅自退出：" + "；".join(dirty[:5]))
    return {"ok": not issues, "dirty": dirty, "issues": issues}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="项目硬约束代码门禁")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("begin", help="回合开始重读规则并写回执")
    p.add_argument("--out", required=True)
    p.add_argument("--repo-root", default=ROOT)
    p = sub.add_parser("verify", help="校验规则重读回执")
    p.add_argument("--receipt", required=True)
    p.add_argument("--repo-root", default=ROOT)
    p = sub.add_parser("stage-check", help="校验 stage 校准证据")
    p.add_argument("--stage-file", required=True)
    p.add_argument("--allow-missing-audit", action="store_true")
    p = sub.add_parser("gate-check", help="校验 replay gate 结果")
    p.add_argument("--gate-file", required=True)
    p = sub.add_parser("improvement-check", help="校验改进已落到真实代码/规则/测试提交且已推送、测试通过")
    p.add_argument("--commit", required=True)
    p.add_argument("--test-log", required=True, help="make check 输出日志路径")
    p.add_argument("--repo-root", default=ROOT)
    p = sub.add_parser("progress", help="记录一条可见关键进展到回合回执")
    p.add_argument("--receipt", required=True)
    p.add_argument("--message", required=True)
    p.add_argument("--visible-in-reply", action="store_true",
                   help="已把同一句关键进展输出到回话正文后才可传此开关落账")
    p = sub.add_parser("solve-check", help="校验求解输出：求解成功/未找到/无解证明都只是中间节点，必须继续")
    p.add_argument("--solve-output", required=True)
    p = sub.add_parser("stop-check", help="校验回复/停止是否合规")
    p.add_argument("--receipt", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--goal-complete", action="store_true")
    p.add_argument("--external-blocker")
    p.add_argument("--next-action")
    p.add_argument("--evidence")
    p.add_argument("--no-solution-proof", help="本地 sim/solve.py 输出的无解证明 JSON（local-proven-no-solution 必填）")
    p.add_argument("--require-clean-worktree", action="store_true",
                   help="终止前校验 git 工作区必须干净：带未提交改动不得擅自退出")
    p.add_argument("--repo-root", default=ROOT)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "begin":
        doc = record_rule_read(args.out, repo_root=args.repo_root)
        print(json.dumps({"ok": True, "receipt": os.path.abspath(args.out),
                          "files": sorted(doc["files"])}, ensure_ascii=False))
        return 0
    if args.cmd == "verify":
        res = verify_rule_read(args.receipt, repo_root=args.repo_root)
    elif args.cmd == "progress":
        try:
            res = append_progress(args.receipt, args.message,
                                  visible_in_reply=bool(getattr(args, "visible_in_reply", False)))
        except ValueError as exc:
            print(json.dumps({"ok": False, "issues": [str(exc)]}, ensure_ascii=False, indent=2))
            return 2
    elif args.cmd == "improvement-check":
        res = audit_improvement_commit(args.commit, repo_root=getattr(args, "repo_root", ROOT),
                                       test_log=args.test_log)
    elif args.cmd == "stage-check":
        with open(args.stage_file, encoding="utf-8") as fh:
            stage = json.load(fh)
        res = audit_stage_calibration(stage, require_audit=not args.allow_missing_audit)
    elif args.cmd == "gate-check":
        with open(args.gate_file, encoding="utf-8") as fh:
            gate = json.load(fh)
        res = audit_gate_document(gate)
    elif args.cmd == "solve-check":
        res = audit_solve_result(args.solve_output)
    else:
        res = classify_stop(
            args.reason, goal_complete=args.goal_complete,
            external_blocker=args.external_blocker,
            next_action=args.next_action, evidence=args.evidence,
            no_solution_proof=args.no_solution_proof,
        )
        if res.get("allowed") or res.get("terminal"):
            pr = audit_progress_receipt(args.receipt, repo_root=getattr(args, "repo_root", ROOT))
            if not pr.get("ok"):
                res = {
                    "ok": False, "allowed": False, "terminal": False,
                    "mustContinue": True, "reason": args.reason,
                    "nextAction": "先向用户输出格式合规的可见关键进展并运行 progress 记录，再重新 stop-check",
                    "issues": pr.get("issues") or ["可见关键进展校验失败"],
                }
            else:
                res["progress"] = {"count": pr.get("progressCount"), "validCount": pr.get("validCount")}
        if args.cmd == "stop-check" and getattr(args, "require_clean_worktree", False) and res.get("allowed"):
            cw = audit_clean_worktree(getattr(args, "repo_root", ROOT))
            if not cw.get("ok"):
                res = {
                    "ok": False, "allowed": False, "terminal": False, "mustContinue": True,
                    "reason": args.reason,
                    "nextAction": "先完成 make check、git commit、git push 使工作区干净，再重新 stop-check",
                    "issues": cw.get("issues") or ["工作区不干净，不得擅自退出"],
                }
            else:
                res["worktreeClean"] = True
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.cmd in {"improvement-check", "solve-check"} and res.get("mustContinue"):
        return 3
    if args.cmd == "stop-check":
        if res["terminal"]:
            return 0
        # 3 = 字段完整但禁止结束、必须继续；2 = 缺 next_action/evidence 等违规
        return 3 if res.get("ok") else 2
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
