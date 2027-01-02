# -*- coding: utf-8 -*-
"""关卡校准证据审计：拦截单样本、无来源或值与审计不一致的 enemy_panel 参数。"""
from __future__ import annotations

from typing import Any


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
