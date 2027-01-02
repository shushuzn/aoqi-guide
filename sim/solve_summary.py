#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求解结果摘要与稳定排序键：逐 seed 汇总、门禁前缀与结果格式化。"""
from __future__ import annotations

from solve_verdict import _assumption_count


def _seed_res_summary(res: dict) -> dict:
    uses = list(res.get("model_assumption_uses") or [])
    return {
        "winner": res.get("winner"),
        "score": res.get("score"),
        "survive_a": res.get("survive_a"),
        "alive_a": res.get("alive_a"),
        "alive_b": res.get("alive_b"),
        "rounds": res.get("rounds"),
        "heart": res.get("heart"),
        "damage_dealt_a": res.get("damage_dealt_a"),
        "a_hp_frac": res.get("a_hp_frac"),
        "b_hp_frac": res.get("b_hp_frac"),
        "assumptionCount": len(uses),
        "model_assumption_uses": uses,
    }


def summarize_seed_sweep(seeds: list[int], per_seed: list[dict]) -> dict:
    completed = [p for p in per_seed if not p.get("skipped")]
    skipped = [p for p in per_seed if p.get("skipped")]
    scores = [float(p.get("score") or 0.0) for p in completed]
    damages = [float(p.get("damage_dealt_a") or 0.0) for p in completed]
    hearts = [float(p.get("heart") or 0.0) for p in completed]
    wins = sum(1 for p in completed if p.get("winner") == "A")
    assumption_counts = [int(p.get("assumptionCount", _assumption_count(p))) for p in completed]
    assumption_count = sum(assumption_counts)
    clean_count = sum(1 for c in assumption_counts if c == 0)
    score_mean = round(sum(scores) / len(scores), 6) if scores else 0.0
    damage_mean = round(sum(damages) / len(damages), 6) if damages else 0.0
    heart_mean = round(sum(hearts) / len(hearts), 6) if hearts else 0.0
    score_min = round(min(scores), 6) if scores else 0.0
    score_max = round(max(scores), 6) if scores else 0.0
    aggregate = {
        "count": len(per_seed),
        "completedCount": len(completed),
        "skippedCount": len(skipped),
        "incomplete": bool(skipped),
        "winCount": wins,
        "cleanCount": clean_count,
        "assumptionCount": assumption_count,
        "scoreMean": score_mean,
        "scoreMin": score_min,
        "scoreMax": score_max,
        "damageMean": damage_mean,
        "heartMean": heart_mean,
        "robustKey": [wins, clean_count, -assumption_count, score_min, score_mean,
                      damage_mean, -heart_mean],
    }
    return {"seeds": list(seeds), "perSeed": per_seed, "aggregate": aggregate,
            "incomplete": bool(skipped),
            "skippedSeeds": [{"seed": p.get("seed"), "reason": p.get("reason")} for p in skipped]}


def _gate_rank_prefix(res: dict | None) -> tuple:
    gate = (res or {}).get("gate") if isinstance((res or {}).get("gate"), dict) else None
    if not gate:
        return ()
    return (1 if gate.get("allSafe") else 0,
            int(gate.get("baseClearedCount") or 0),
            int(gate.get("sensitivityCleared") or 0),
            1 if gate.get("complete") else 0)


def robust_search_key(r: dict) -> tuple:
    sweep = r.get("seed_sweep")
    res = r.get("res") or {}
    prefix = _gate_rank_prefix(res)
    if isinstance(sweep, dict):
        agg = sweep.get("aggregate") or {}
        base = (int(agg.get("winCount") or 0), int(agg.get("cleanCount") or 0),
                -int(agg.get("assumptionCount") or 0),
                float(agg.get("scoreMin") or 0.0),
                float(agg.get("scoreMean") or 0.0), float(agg.get("damageMean") or 0.0),
                -float(agg.get("heartMean") or 0.0))
        return prefix + base
    score = float(res.get("score") or 0.0)
    uses = _assumption_count(res)
    base = (1 if res.get("winner") == "A" else 0, 1 if uses == 0 else 0, -uses,
            score, score, float(res.get("damage_dealt_a") or 0.0),
            -float(res.get("heart") or 0.0))
    return prefix + base


def fmt(r: dict) -> str:
    w = {"A": "胜", "B": "负", "draw": "平"}[r["winner"]]
    return (f"{w} | {r['rounds']} 回合 | 己血 {r['a_hp_frac']:.0%} 敌血 {r['b_hp_frac']:.0%} | "
            f"存活 {r['alive_a']}:{r['alive_b']} | 伤害 {r.get('damage_dealt_a', 0):,.0f} | score {r['score']}")
