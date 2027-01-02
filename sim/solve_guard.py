# -*- coding: utf-8 -*-
"""求解评估预算守卫：评估次数、墙钟时限、分批进度与占位假设剪枝状态。"""
from __future__ import annotations

import sys
import time

from engine import Battle
from solve_verdict import _assumption_count


class EvalGuard:
    """整轮求解共享的模拟预算、墙钟时限、分批进度与占位假设剪枝开关。"""

    def __init__(self, max_evals: int | None = None, progress_every: int = 0,
                 prune_assumption_uses: bool = False, time_limit: float | None = None):
        self.max_evals = max_evals
        self.progress_every = max(0, int(progress_every or 0))
        self.prune_assumption_uses = bool(prune_assumption_uses)
        self.time_limit = float(time_limit) if time_limit else None
        self.used = 0
        self.exhausted = False
        self.budget_stopped = False
        self.timed_out = False
        self.pruned = 0
        self.started = time.time()
        self.deadline = (self.started + self.time_limit) if self.time_limit else None
        self.last = None

    def begin(self) -> bool:
        if self.deadline is not None and time.time() >= self.deadline:
            self.exhausted = True
            self.timed_out = True
            return False
        if self.max_evals is not None and self.used >= int(self.max_evals):
            self.exhausted = True
            self.budget_stopped = True
            return False
        self.used += 1
        if self.max_evals is not None and self.used >= int(self.max_evals):
            self.exhausted = True
            self.budget_stopped = True
        return True

    def release(self, reason: str | None = None) -> None:
        """退回一次已预留但实际跳过（未模拟）的预算。"""
        if self.used > 0:
            self.used -= 1
        if self.max_evals is not None and self.used < int(self.max_evals):
            self.budget_stopped = False
        if reason == "time_limit_exceeded":
            self.timed_out = True
        self.exhausted = bool(self.timed_out or self.budget_stopped)

    def record(self, res: dict) -> None:
        if self.prune_assumption_uses and (res or {}).get("model_assumption_uses"):
            self.pruned += 1
        self.last = {
            "winner": (res or {}).get("winner"),
            "score": (res or {}).get("score"),
            "assumptions": _assumption_count(res),
        }
        if self.progress_every and self.used % self.progress_every == 0:
            last = self.last
            print(f"[solve] 已模拟 {self.used}/{self.max_evals or '∞'} 场，"
                  f"用时 {time.time() - self.started:.1f}s，最近 "
                  f"winner={last['winner']} score={last['score']} assumptions={last['assumptions']}",
                  file=sys.stderr, flush=True)

    def summary(self) -> dict:
        return {
            "maxEvals": self.max_evals,
            "usedEvals": self.used,
            "exhausted": self.exhausted,
            "budgetExhausted": self.budget_stopped,
            "timedOut": self.timed_out,
            "timeLimitSec": self.time_limit,
            "progressEvery": self.progress_every,
            "pruneAssumptionUses": self.prune_assumption_uses,
            "prunedAssumptionUses": self.pruned,
            "elapsedSec": round(time.time() - self.started, 2),
        }


_EVAL_GUARD: EvalGuard | None = None


def _dummy_exhausted_result() -> dict:
    return {
        "winner": None, "score": -1e15, "rounds": 0, "seed": 0,
        "a_hp_frac": 0.0, "b_hp_frac": 1.0, "alive_a": 0, "alive_b": 0,
        "damage_dealt_a": 0.0, "pruned": True, "budget_exhausted": True,
    }


def _guarded_battle_eval(rules, stage, state, enemy, policy="kill", max_rounds=30,
                         attr_override=None, battle_seed=1, guard=None):
    """星神/星轨/联合搜索共享的受守卫单场模拟；预算或时限耗尽返回 None。"""
    g = guard if guard is not None else _EVAL_GUARD
    prune = bool(g and g.prune_assumption_uses)
    if g is not None and not g.begin():
        return None
    b = Battle(rules, stage, list(state), enemy, policy=policy,
               max_rounds=max_rounds, attr_override=attr_override,
               seed=battle_seed, stop_on_assumption=prune,
               deadline=(g.deadline if g is not None else None))
    r = b.score()
    if getattr(b, "deadline_exceeded", False):
        r = dict(r)
        r["deadline_exceeded"] = True
        r["score"] = -1e15
        r["winner"] = None
        if g is not None:
            g.release("time_limit_exceeded")
    elif prune and r.get("model_assumption_uses"):
        r = dict(r)
        r["score"] = -1e15
        r["winner"] = None
        r["pruned"] = True
        r["prune_reason"] = "model_assumption_used"
    if g is not None:
        g.record(r)
    return r
