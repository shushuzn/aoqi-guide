#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/aoqi-stargod-hunt.py 薄 CLI 包装；核心协议与校验逻辑位于 aoqi.stargod.stargod_hunt。"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
import _bootstrap  # noqa: E402,F401

from aoqi.core import api_client  # noqa: E402
from aoqi.stargod.stargod_hunt import (  # noqa: E402,F401
    COMBO_CMD,
    COMBO_COST,
    DAILY_TASK_CMD,
    DAILY_TASK_EXT,
    DAILY_TASK_HUNT_INDEX,
    DEFAULT_OUT,
    GENERATORS,
    GUARD,
    KINDS,
    MULTIPLES,
    ONEKEY_CMD,
    READ_CMD,
    SINGLE_CMD,
    build_apply_js,
    build_plan,
    build_read_js,
    evaluate_apply,
    generator_states,
    guard_check,
    guard_step,
    highest_available,
    now_iso,
    parse_rewards,
)
from aoqi.stargod.stargod_hunt import main as _core_main  # noqa: E402


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return _core_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
