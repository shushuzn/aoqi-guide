#!/usr/bin/env python3
"""敌方养成审计：只记录关卡面板与战斗日志推断出的有效属性，不做满配假设。"""
from __future__ import annotations

from engine import STAT_KEYS


def enemy_build_config(stage: dict, enemy: list[tuple[int, str]], rules: dict) -> list[dict]:
    """给 solve/confirm 输出敌方采用的属性来源与未建模缺口审计。"""
    out: list[dict] = []
    panels = stage.get("enemy_panel") if isinstance(stage.get("enemy_panel"), dict) else {}
    inference = stage.get("enemy_inference") if isinstance(stage.get("enemy_inference"), dict) else {}
    inferred_units = inference.get("units") if isinstance(inference.get("units"), dict) else {}
    for cell, sid in sorted(enemy):
        sid = str(sid)
        spec = (rules.get("spirits") or {}).get(sid) or {}
        panel = panels.get(sid) if isinstance(panels.get(sid), dict) else {}
        info = inferred_units.get(sid) if isinstance(inferred_units.get(sid), dict) else {}
        fields = info.get("fields") if isinstance(info.get("fields"), dict) else {}
        panel_fields = sorted(k for k in panel if k in STAT_KEYS)
        adopted = []
        for k in panel_fields:
            detail = fields.get(k) if isinstance(fields.get(k), dict) else {}
            adopted_source = (detail.get("method") if detail.get("adopted", True) else None) or "stage.enemy_panel"
            adopted.append({
                "field": k,
                "value": panel.get(k),
                "source": adopted_source,
            })
        lower_bounds = {}
        for k in ("min_pa", "min_ma"):
            if k in panel:
                lower_bounds[k] = panel[k]
                detail = fields.get(k) if isinstance(fields.get(k), dict) else {}
                adopted.append({
                    "field": k,
                    "value": panel[k],
                    "source": detail.get("method") or "stage.enemy_panel",
                    "lowerBound": True,
                })
        unmodeled = list(info.get("unmodeled") or [])
        if not unmodeled:
            missing = [k for k in sorted(STAT_KEYS) if k not in panel_fields]
            if missing:
                unmodeled.append(f"{'/'.join(missing)}: 未观测，保留模型基础值")
            if not info.get("observed", {}).get("outcomes"):
                unmodeled.append("概率属性（暴击/格挡/命中/闪避/破击）未观测，未建模")
        out.append({
            "cell": int(cell),
            "sid": sid,
            "name": spec.get("name") or sid,
            "status": info.get("status") or ("observed_panel" if panel_fields else "model_base"),
            "source": info.get("source") or ("stage.enemy_panel" if panel_fields else "model_stat"),
            "adopted": adopted,
            "inferred": fields,
            "panel": {k: panel[k] for k in panel_fields},
            "panel_fields": panel_fields,
            "lower_bounds": lower_bounds,
            "evidence": info.get("evidence") or {},
            "observed": info.get("observed") or {},
            "unmodeled": unmodeled,
            "chance": {},
            "rate_fill": {},
            "flat_fill": {},
        })
    return out
