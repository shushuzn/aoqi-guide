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
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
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
) -> dict[str, Any]:
    """判断当前回复能否结束；返回 allowed(可发送)、terminal(真结束)与必须继续标记。"""
    reason = str(reason or "").strip()
    blocker = str(external_blocker or "").strip()
    next_action = str(next_action or "").strip()
    evidence = str(evidence or "").strip()
    terminal = False
    if goal_complete and reason in {"complete", "goal-complete", "win"}:
        terminal = True
    elif blocker in TERMINAL_REASONS - {"complete", "goal-complete", "win"}:
        terminal = True
        reason = blocker
    elif reason in TERMINAL_REASONS:
        terminal = True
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
    allowed = not issues
    return {
        "ok": allowed,
        "allowed": allowed,
        "terminal": False,
        "mustContinue": True,
        "reason": reason or "progress",
        "nextAction": next_action or None,
        "issues": issues,
    }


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
    p = sub.add_parser("stop-check", help="校验回复/停止是否合规")
    p.add_argument("--reason", required=True)
    p.add_argument("--goal-complete", action="store_true")
    p.add_argument("--external-blocker")
    p.add_argument("--next-action")
    p.add_argument("--evidence")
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
    elif args.cmd == "stage-check":
        with open(args.stage_file, encoding="utf-8") as fh:
            stage = json.load(fh)
        res = audit_stage_calibration(stage, require_audit=not args.allow_missing_audit)
    elif args.cmd == "gate-check":
        with open(args.gate_file, encoding="utf-8") as fh:
            gate = json.load(fh)
        res = audit_gate_document(gate)
    else:
        res = classify_stop(
            args.reason, goal_complete=args.goal_complete,
            external_blocker=args.external_blocker,
            next_action=args.next_action, evidence=args.evidence,
        )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.cmd == "stop-check":
        if res["terminal"]:
            return 0
        return 3 if res["allowed"] else 2
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
