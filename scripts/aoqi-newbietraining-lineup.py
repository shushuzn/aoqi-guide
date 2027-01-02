"""逐梦之途离线阵容候选算法（只读、不连接游戏）。

基于账号拥有精灵快照与可选敌方队伍信息，按「基础战力 + 属性克制收益 -
被克制风险」对候选精灵打分，生成多套可直接写入阵型的 `ps` 候选串：

- 九宫格槽位：1..9，和游戏内百变阵一致；逐梦之途实战可用槽位为
  1/2/3/5/6/8/9（4/7 留 0）。
- 召唤搭档：可选 `--summon-pair 召唤师实例id:召唤兽实例id`（例如 42:43），
  两者都在背包时保留 6 个普通位 + 1 个召唤位，按分数与其他精灵一起填入九宫格，
  不强制固定站位；快照中带 `summonerId` 的契约兽未配对时自动排除，禁止单独进入普通位。
- 多档权重：均衡 / 纯战力 / 克制优先，以及针对敌方主属性的克制补充位与替补变体，
  输出按启发式分数排序的候选列表；这只是候选排序，不保证实战必胜，也不替代本地模拟确认。

本脚本只做离线计算，不发送任何游戏写请求；结果写仓库外。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.newbietraining_lineup import (  # noqa: E402,F401
    ATTR_ALIASES,
    DEFAULT_OUT,
    DEFAULT_OWNED,
    NORMAL_SLOT_ORDER,
    PAIR_SLOT_ORDER,
    PROFILES,
    REGULAR_SLOTS,
    ConfigError,
    _build_candidate,
    _select_for_profile,
    _sort_key,
    build_plan,
    elem_mult,
    era_rank,
    extract_warehouse_pets,
    load_enemy_file,
    load_owned_file,
    normalize_attr,
    normalize_owned,
    parse_attr_requirements,
    parse_enemy_team,
    parse_id_list,
    parse_summon_pair,
    rank_lineup_candidates,
    score_pet,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="逐梦之途离线阵容候选算法（只读，不连接游戏）")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help="aoqi-owned.json 路径（仓库外）")
    ap.add_argument("--enemy-team", help="可选：ConfigurationFormationService.getFormationObjByTeamId 的 JSON 输出")
    ap.add_argument("--summon-pair", help="可选：召唤师实例id:召唤兽实例id，例如 42:43；两者都在背包时启用 7 人阵，缺一即报错；未配对契约兽自动排除")
    ap.add_argument("--exclude-ids", help="可选：逗号分隔的实例 id，从普通位排除（例如召唤兽 43 需由 --summon-pair 携带，不能单独上阵）")
    ap.add_argument("--include-ids", help="可选：必须上阵的实例 id（逗号分隔，用于依赖特定机制的低战力精灵）；缺失或与排除冲突直接报错")
    ap.add_argument("--require-attr", help="可选：属性人数下限，如 神暗:4 或 神暗:4,神火:2；不满足直接报错")
    ap.add_argument("--limit", type=int, default=6, help="最多输出候选数（默认 6）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="候选计划输出路径（默认仓库外 aoqi-newbietraining-lineup.json）")
    args = ap.parse_args(argv)
    try:
        owned, warehouse_pets = load_owned_file(args.owned)
        enemy = load_enemy_file(args.enemy_team) if args.enemy_team else []
        pair = parse_summon_pair(args.summon_pair)
        excluded = parse_id_list(args.exclude_ids)
        included = parse_id_list(args.include_ids, flag="--include-ids")
        require_attrs = parse_attr_requirements(args.require_attr)
        plan = build_plan(
            owned, enemy, summon_pair=pair, exclude_ids=excluded,
            include_ids=included, require_attrs=require_attrs, limit=args.limit,
            warehouse_pets=warehouse_pets,
        )
    except ConfigError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    try:
        parent = os.path.dirname(out_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        WRITE_UTILS.atomic_write_json(out_path, plan, indent=2)
    except OSError as e:
        print(f"错误：写入输出失败：{e}", file=sys.stderr)
        return 1
    print(json.dumps({
        "out": out_path,
        "ownedCount": plan["ownedCount"],
        "enemyCount": plan["enemyCount"],
        "candidateCount": len(plan["candidates"]),
        "top": plan["candidates"][0]["ps"] if plan["candidates"] else None,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
