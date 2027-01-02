#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/aoqi-pet-organize.py 薄 CLI 包装；核心协议与校验逻辑位于 aoqi.pet_organize。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402,F401
from aoqi.pet_organize import (  # noqa: E402,F401
    DEFAULT_ERAS,
    DEFAULT_OUT,
    ORGANIZE_JS_TEMPLATE,
    build_organize_js,
    parse_eras,
    summarize,
)
from aoqi.pet_organize import main as _core_main  # noqa: E402


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return _core_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
