#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""求解结果摘要与稳定排序键：逐 seed 汇总、门禁前缀与结果格式化。"""
from __future__ import annotations

import hashlib
import os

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


def parse_attack_mults(text: str | None) -> tuple[float, ...]:
    """解析 --gate-mults：逗号分隔的正数倍率（如 1.5,2.0）。"""
    if not text:
        return (1.5, 2.0)
    out: list[float] = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            val = float(part)
        except ValueError:
            raise SystemExit(f"--gate-mults 需要逗号分隔的正数倍率：{text!r}")
        if val <= 0:
            raise SystemExit("--gate-mults 倍率必须大于 0")
        if val not in out:
            out.append(val)
    if not out:
        raise SystemExit("--gate-mults 至少需要一个倍率")
    return tuple(out)


def search_key(res: dict) -> tuple:
    """搜索排序键：严格门禁通过优先，其次避开占位模型出手，再看分数与伤害。

    万化唯心的敌阵灵盾会把 ``b_hp_frac`` 顶回 1.0，导致大量阵型同为 -100 分；
    只看 score 的爬山会被卡死在平台期，连「首回合能打掉对面多少血」都分辨不出来。
    占位模型实际出手会被 confirm 判为 ``model_assumption_exercised``，因此同胜负下
    优先选择未触发 ``model_assumptions`` 的阵型，避免搜索只给出必然被确认门禁拦截的候选。
    ``--gate-search`` 开启时，带 ``gate`` 的结果还会把跨 seed 基础通过数与敌方攻击
    敏感性通过数放在基础胜负之前，保证优先收敛到 confirm 可确认的合法候选。
    """
    uses = _assumption_count(res)
    base = (1 if res.get("winner") == "A" else 0,
            1 if uses == 0 else 0, -uses,
            res.get("score", 0.0), res.get("damage_dealt_a", 0.0), -res.get("heart", 0))
    gate = res.get("gate") if isinstance(res.get("gate"), dict) else None
    if gate:
        return (1 if gate.get("allSafe") else 0,
                int(gate.get("baseClearedCount") or 0),
                int(gate.get("sensitivityCleared") or 0),
                1 if gate.get("complete") else 0) + base
    return base


def render_grid(state: tuple, rules: dict) -> list[str]:
    """3×3 文本阵型（0-2 上排 / 3-5 中排 / 6-8 下排）。"""
    by_cell = dict(state)
    rows = []
    for r in range(3):
        cells = []
        for c in range(3):
            idx = r * 3 + c
            sid = by_cell.get(idx)
            if sid is None:
                cells.append(f"[{idx}: 空]")
            else:
                short = rules["spirits"][sid]["name"].split("·")[-1]
                cells.append(f"[{idx}: {short}]")
        rows.append("  ".join(cells))
    return rows



def _file_sha256(path: str | None) -> str | None:
    if not path or not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _profile_meta(args) -> dict:
    return {
        "panelFile": args.panel_file,
        "panelSha256": _file_sha256(args.panel_file),
        "stargodFile": args.stargod_file,
        "stargodSha256": _file_sha256(args.stargod_file),
        "astrolabeFile": args.astrolabe_file,
        "astrolabeSha256": _file_sha256(args.astrolabe_file),
        "yuanhunFile": args.yuanhun_file,
        "yuanhunSha256": _file_sha256(args.yuanhun_file),
        "effectsFile": args.effects_file,
        "effectsSha256": _file_sha256(args.effects_file),
        "stargodModeling": (
            "星神属性已包含在实际面板，不重复叠；当前仅额外模拟开局气势"
            "（气吞山河/气贯星河）与面板外概率属性；star_gods 为本次模拟采用的账号星神配置"
        ),
        "astrolabeSearch": {
            "enabled": bool(getattr(args, "astrolabe_search", False)),
            "maxSteps": getattr(args, "astrolabe_max_steps", None),
            "topK": getattr(args, "astrolabe_top_k", None),
            "evalBudget": getattr(args, "astrolabe_eval_budget", None),
            "yuanhunFixed": True,
        },
        "jointSearch": {
            "enabled": bool(getattr(args, "stargod_search", False)
                            and getattr(args, "astrolabe_search", False)),
            "maxRounds": getattr(args, "joint_max_rounds", None),
            "topK": getattr(args, "joint_top_k", None),
            "evalBudget": getattr(args, "joint_eval_budget", None),
        },
        "seedSweep": {
            "battleSeeds": getattr(args, "battle_seeds", None),
            "topK": getattr(args, "seed_top_k", None),
        },
        "stargodSearch": {
            "enabled": bool(getattr(args, "stargod_search", False)),
            "maxSteps": getattr(args, "stargod_max_steps", None),
            "topK": getattr(args, "stargod_top_k", None),
            "evalBudget": getattr(args, "stargod_eval_budget", None),
            "modeling": (
                "--stargod-search 开启时在固定布阵上搜索星神槽位重分配；"
                "只重分配非万变槽且模拟面板外效果，六维属性率随拆卸变化未建模；"
                "默认 fixed 仍使用 stargod-file 原配置"
            ),
        },
        "astrolabeModeling": (
            "星轨（天迹星轮）属性已含在实际面板；选中星迹的面板外概率属性汇总在 effects.json.chance，"
            "astrolabe 为本次模拟采用的选中星迹/突破状态配置"
        ),
        "yuanhunModeling": (
            "元魂属性与等阶的六维加成已含在实际面板；元魂等阶的面板外概率属性汇总在 effects.json.chance，"
            "yuanhun 为本次模拟采用的元魂槽位/等阶配置"
        ),
        "chanceModeling": (
            "暴击/防暴/命中/闪避/破击/格挡为面板外概率属性，按 battle_seed 固定种子掷骰："
            "暴击率-防暴率、闪避率-命中率、格挡率-破击率均截断到[0,1]；"
            "闪避使本次攻击落空，格挡使本次伤害减半，暴击按(2+暴伤提升)倍结算；"
            "显式[暴击蓄力]必暴不受防暴率抵扣；同种子同输入可复现"
        ),
    }


def _cap_eval_budget(*values):
    ints = [int(v) for v in values if v is not None]
    return min(ints) if ints else None
