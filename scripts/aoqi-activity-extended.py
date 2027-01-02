#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-activity-extended.py 最近上线活动统一扩展包装薄 CLI 入口。

清单解析、参数校验、协议 JS、写后核验与输出汇总位于 `aoqi.activity_extended`；
本脚本保留 `load_manifest` 默认清单路径与静态兼容导出。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.activity_extended import (  # noqa: E402,F401
    DEFAULT_MANIFEST,
    DEFAULT_OUT,
    RESULT_SCHEMA,
    SCHEMA,
    ManifestError,
    build_apply_js,
    build_parser,
    build_payload,
    build_read_js,
    cmd_apply,
    cmd_info,
    ensure_outside_repo,
    load_manifest,
    make_client,
    parse_params,
    select_entries,
    summarize_entry,
    verify_apply_result,
)
from aoqi.activity_extended import main as _core_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    return _core_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
