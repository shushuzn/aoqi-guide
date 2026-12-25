#!/usr/bin/env python3
"""布阵求解器：在 3×3 九宫格里搜「能赢、还赢得快」的摆法。

用法::

    python3 sim/solve.py                      # 默认搜 wen1 关，8 个随机起点
    python3 sim/solve.py --restarts 12 --policy kill
    python3 sim/solve.py --out sim/results/wen1_solve.json

搜索空间（本关）::

    己阵候选池 8 只 → 选 7 只（只能带 1 名通灵师）→ 7 只放进 9 格（空 2 格）
    诺雅 另带「幻元技」二选一（神暗 / 神灵）→ 3 个候选配置

每场战斗约 3ms，枚举 C(8,7)×P(9,7)≈36 万场要十几分钟，所以用
「爬山 + 多起点随机重启」：从初始阵出发，每次试 35 个邻居（换位 21 + 挪空格 14），
有改进就挪，直到局部最优；换个随机起点再来一遍，取全程最好。
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import time

from engine import Battle, load_rules, load_stage

CELLS = tuple(range(9))


def soul_master_count(rules: dict, sids) -> int:
    return sum(1 for s in sids if "通灵" in rules["spirits"][s]["role"])


def make_configs(rules: dict, stage: dict) -> list[dict]:
    """候选配置：{tag, sids, attr_override}。"""
    out = []
    for combo in itertools.combinations(stage["own_pool"], 7):
        if soul_master_count(rules, combo) > 1:
            continue
        if "321610" in combo:
            for attr in ("神灵", "神暗"):
                out.append({"tag": f"诺雅（幻元→{attr}）", "sids": tuple(combo),
                            "attr_override": {("A", "321610"): attr}})
        else:
            out.append({"tag": "暗黑当通灵师（无诺雅）", "sids": tuple(combo), "attr_override": {}})
    return out


def state_from_sids(sids, cells) -> tuple:
    return tuple(sorted(zip(cells, sids)))


def neighbours(state: tuple) -> list[tuple]:
    """交换两个已占格（21） + 把一个精灵挪到空格（14）。"""
    cells = [c for c, _ in state]
    occ = set(cells)
    free = [c for c in CELLS if c not in occ]
    out = []
    n = len(state)
    for i in range(n):
        for j in range(i + 1, n):
            lst = list(state)
            (ci, si), (cj, sj) = state[i], state[j]
            lst[i], lst[j] = (cj, si), (ci, sj)
            out.append(tuple(sorted(lst)))
    for i in range(n):
        for f in free:
            lst = list(state)
            ci, si = state[i]
            lst[i] = (f, si)
            out.append(tuple(sorted(lst)))
    return out


class Evaluator:
    def __init__(self, rules, stage, enemy, policy="kill", attr_override=None,
                 max_rounds=30):
        self.rules, self.stage, self.enemy = rules, stage, enemy
        self.policy = policy
        self.attr_override = attr_override or {}
        self.max_rounds = max_rounds
        self.calls = 0

    def __call__(self, state) -> dict:
        self.calls += 1
        b = Battle(self.rules, self.stage, list(state), self.enemy,
                   policy=self.policy, max_rounds=self.max_rounds,
                   attr_override=self.attr_override)
        return b.score()


def hill_climb(start: tuple, ev: Evaluator):
    cur = start
    res = ev(cur)
    while True:
        best_state, best_res = None, None
        for nb in neighbours(cur):
            r = ev(nb)
            if r["score"] > res["score"] and (best_res is None or r["score"] > best_res["score"]):
                best_state, best_res = nb, r
        if best_state is None:
            break
        cur, res = best_state, best_res
    return cur, res


def random_state(sids, rng) -> tuple:
    cells = rng.sample(CELLS, len(sids))
    pairs = list(zip(cells, sids))
    rng.shuffle(pairs)
    pairs.sort()
    return tuple(pairs)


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


def main(argv=None):
    ap = argparse.ArgumentParser(description="奥奇传说 布阵求解器")
    ap.add_argument("--stage", default="wen1")
    ap.add_argument("--policy", default="kill", choices=["kill", "threat", "soul"])
    ap.add_argument("--restarts", type=int, default=8)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-rounds", type=int, default=30)
    ap.add_argument("--out", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    rules = load_rules(args.stage)
    stage = load_stage(args.stage)
    enemy = [(e["cell"], e["sid"]) for e in stage["enemy"]]
    default_state = tuple(sorted((e["cell"], e["sid"]) for e in stage["own_default"]))
    rng = random.Random(args.seed)
    t0 = time.time()

    # 0) 基线：截图原阵
    base_ev = Evaluator(rules, stage, enemy, policy=args.policy, max_rounds=args.max_rounds)
    base = base_ev(default_state)
    if not args.quiet:
        print(f"【基线】截图原阵（暗黑通灵师）：{fmt(base)}")

    results = []
    for cfg in make_configs(rules, stage):
        ev = Evaluator(rules, stage, enemy, policy=args.policy,
                       attr_override=cfg["attr_override"], max_rounds=args.max_rounds)
        sids = cfg["sids"]
        # 起点 1：沿用截图站位，只把换掉的精灵放进空出来的格子（如暗黑→诺雅 仍在 6 号格）
        cell_of = {s: c for c, s in default_state}
        free = [c for c in CELLS if c not in cell_of.values()]
        pairs = [(cell_of[s], s) for s in sids if s in cell_of]
        new_sids = [s for s in sids if s not in cell_of]
        pairs += list(zip(free, new_sids))
        start = tuple(sorted(pairs))
        starts = [start]
        for _ in range(args.restarts):
            starts.append(random_state(sids, rng))

        best_state, best_res = None, None
        for st in starts:
            s, r = hill_climb(st, ev)
            if best_res is None or r["score"] > best_res["score"]:
                best_state, best_res = s, r
        results.append({"tag": cfg["tag"], "sids": sids, "state": best_state,
                        "res": best_res, "attr_override": cfg["attr_override"],
                        "calls": ev.calls})
        if not args.quiet:
            print(f"【{cfg['tag']}】最佳 {fmt(best_res)}  (评估 {ev.calls} 场)")

    results.sort(key=lambda x: -x["res"]["score"])
    if not args.quiet:
        print()
        print("=" * 64)
        total_calls = base_ev.calls + sum(r.get("calls", 0) for r in results)
        print(f"搜索完成：{time.time() - t0:.1f}s，累计模拟 {total_calls} 场")
        for i, r in enumerate(results, 1):
            print(f"\n#{i} {r['tag']}  score={r['res']['score']}  {fmt(r['res'])}")
            for line in render_grid(r["state"], rules):
                print("    " + line)

    if args.out:
        out = {
            "stage": args.stage,
            "policy": args.policy,
            "seed": args.seed,
            "restarts": args.restarts,
            "baseline": {"state": [list(x) for x in default_state], "res": base},
            "results": [
                {"tag": r["tag"], "state": [list(x) for x in r["state"]], "res": r["res"]}
                for r in results
            ],
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        if not args.quiet:
            print(f"\n已写出 {args.out}")


def fmt(r: dict) -> str:
    w = {"A": "胜", "B": "负", "draw": "平"}[r["winner"]]
    return (f"{w} | {r['rounds']} 回合 | 己血 {r['a_hp_frac']:.0%} 敌血 {r['b_hp_frac']:.0%} | "
            f"存活 {r['alive_a']}:{r['alive_b']} | score {r['score']}")


if __name__ == "__main__":
    main()