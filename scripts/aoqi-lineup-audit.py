"""外部攻略精灵名单只读核对与目标进化前置隔离。

输入外部攻略/视频得到的中文精灵名单（完整官方名、简称或 raceId），按本地官方图鉴索引、
官方 `pet-evo-config.json` 与账号拥有快照逐只核对，输出：

- 名称解析结果：`exact` / `base_name` / `alias` / `partial_unique` / `race_id_resolved` /
  `race_id_only` / `ambiguous` / `unresolved` / `race_id_conflict`；
- 拥有状态统一口径：`pack_ready`（背包可用）/ `warehouse_needs_retrieve`
  （仓库已拥有，取回背包即可上阵，不是不能用）/ `not_owned_exact`（快照未找到该官方形态）
  / `ambiguous_name` / `unverified`；
- 目标精灵进化前置：只读取官方 `pet-evo-config.json` 的 `requiredRaces` 并单独列出拥有情况，
  绝不把攻略阵容中的精灵合并为目标前置。

本脚本只读离线数据，不连接游戏、不发送任何写请求；结果只写仓库外 JSON。
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import pet_status as PET_STATUS  # noqa: E402,F401
from aoqi import spirits_index as SPIRITS_INDEX  # noqa: E402,F401
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.lineup_audit import (  # noqa: E402,F401
    DEFAULT_EVO_CONFIG,
    DEFAULT_OUT,
    DEFAULT_OWNED,
    DEFAULT_SPIRITS_INDEX,
    _assert_outside_repo,
    _audit_target,
    _catalog_ambiguous,
    _catalog_view,
    _load_evo_entries,
    _load_owned_snapshot,
    _load_spirits_index,
    _lookup_name_by_race,
    _repo_root,
    _resolve_item,
    base_name,
    build_audit,
    build_catalog,
    match_catalog_name,
    normalize_name,
    parse_lineup_items,
    print_summary,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="外部攻略精灵名单只读核对与目标进化前置隔离")
    ap.add_argument("--lineup-file", help="攻略精灵名单 JSON：字符串数组或 {name,raceId,slot} 对象数组/含 lineup(pets) 的对象")
    ap.add_argument("--names", help="逗号/分号/换行分隔的精灵名称（与 --lineup-file 可同时使用）")
    ap.add_argument("--target-race", type=int, help="目标精灵 raceId；只按官方 pet-evo-config.json 核对 requiredRaces")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help=f"拥有精灵快照（默认 {DEFAULT_OWNED}）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--spirits-index", default=DEFAULT_SPIRITS_INDEX, help="官方图鉴索引 spirits-index.json 路径")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须位于仓库外）")
    return ap.parse_args(argv)

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if not args.lineup_file and not args.names and args.target_race is None:
            raise ValueError("至少提供 --lineup-file、--names 或 --target-race 之一")
        if args.target_race is not None and args.target_race <= 0:
            raise ValueError(f"--target-race 必须为正整数：{args.target_race}")
        out_path = _assert_outside_repo(args.out)
        evo_entries = _load_evo_entries(args.evo_config)
        index_rows = _load_spirits_index(args.spirits_index)
        owned_pets, owned_meta = _load_owned_snapshot(args.owned)
        lineup_items = parse_lineup_items(args.lineup_file, args.names)
        doc = build_audit(
            owned_pets=owned_pets,
            evo_entries=evo_entries,
            index_rows=index_rows,
            lineup_items=lineup_items,
            target_race=args.target_race,
            owned_meta=owned_meta,
            sources={
                "owned": os.path.abspath(args.owned),
                "evoConfig": os.path.abspath(args.evo_config),
                "spiritsIndex": os.path.abspath(args.spirits_index),
                "lineupFile": os.path.abspath(args.lineup_file) if args.lineup_file else None,
            },
        )
        WRITE_UTILS.atomic_write_json(out_path, doc, indent=2)
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    print_summary(doc, out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
