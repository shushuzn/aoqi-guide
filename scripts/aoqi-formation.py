#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阵型方案管理接口包装（PJXExtension FormationClient）。

协议来源：
- `PJXExtension` `2_2_10` `{}`：读取全部阵型与方案（`fis.cfid` 当前阵型、`fis.fl` 常规阵型列表、
  `plan17.cpid` 当前方案与 `plan17.fl` 多方案列表；条目字段 `id/lv/ps/ct/hs/hr/pcs/tsd/p/n/addpi`）；
- `PJXExtension` `2_2_11 {id, p}`：切换当前使用的阵型方案；
- `PJXExtension` `2_2_19 {id, p, n}`：重命名阵型方案；失败 `r=104` 表示名字含敏感文字。

功能：
- `--op list`（默认）：只读列出当前阵型、全部阵型方案（含名称、等级、9 槽 `ps`、是否当前使用）；
- `--op switch`：按 `--formation-id` 与可选 `--plan` 切换当前阵型方案；默认只读预览，
  `--apply --user-said <用户原话>` 才发送 `2_2_11`，写前重读、写后回读当前阵型/当前方案校验；
- `--op rename`：按 `--formation-id`、可选 `--plan` 与 `--name` 重命名方案；默认只读预览，
  `--apply --user-said <用户原话>` 才发送 `2_2_19`，写前重读、写后回读名称校验；
- 只封装阵型方案的读取、切换与改名，不发送改阵/上阵/升级/学习阵型等其它写命令；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402

REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-formation.json")
EXT_NAME = "PJXExtension"
CMD_LOAD = "2_2_10"
CMD_SWITCH = "2_2_11"
CMD_RENAME = "2_2_19"
COMMANDS = {"list": CMD_LOAD, "switch": CMD_SWITCH, "rename": CMD_RENAME}


from aoqi.formation import (  # noqa: E402,F401
    _as_int,
    _parse_entry,
    build_parser,
    build_read_js,
    build_write_js,
    classify_write_response,
    find_target,
    make_plan,
    make_rename_plan,
    make_switch_plan,
    normalize_state,
    response_error,
    run_main,  # noqa: E402
    summarize_state,
    verify_rename,
    verify_switch,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return run_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
