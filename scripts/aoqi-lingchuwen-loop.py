#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全民挑战·温单命令编排闭环：info → prepare → set-formation → fight → calibrate → replay → …。

- 复用 `scripts/aoqi-lingchuwen.py` 的 prepare/fight/calibrate 与 `sim/replay_gate.py` 门禁；
- 每日 3 次普通挑战胜场、只能按 current nextStage 推进，由 prepare 的 guard 与本脚本校验；
- 写操作必须 `--apply --user-said "<用户原话>"`；只读预览（不带 --apply）只跑 info + prepare 并停止；
- 失败场次自动落盘校准关卡与回放门禁，再重新 prepare；回放门禁未通过、prepare 未确认或写阵/挑战回读失败立即停止；
- 状态与每步 JSON 全部写 `--out-dir`（默认仓库外 aoqi-lingchuwen-artifacts/loop/），每步向 stderr 输出 `[progress +Xs]`。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import owned_contracts  # noqa: E402,F401
from aoqi.lingchuwen_loop import (  # noqa: E402,F401
    _is_progress_line,
    _loop_stage_file,
    _owned_pair_count,
    _profile_flags,
    assert_outside_repo,
    build_parser,
    conn_flags,
    estimate_prepare_timeout,
    main,
    read_json,
    run_json_command,
    run_loop,
    write_json,
)

if __name__ == "__main__":
    raise SystemExit(main())
