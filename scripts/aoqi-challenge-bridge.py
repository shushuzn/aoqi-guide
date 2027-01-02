#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挑战 → 培养只读桥接：把目标关卡/阵容瓶颈映射为当前账号的培养预览计划。

输入账号培养状态、可选本地求解/多 seed 确认结果、战报摘要与关卡/候选目标，
输出 `aoqi-challenge-bridge/1` JSON。脚本只读，不发送任何账号写请求；输出必须位于仓库外。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.challenge_bridge import *  # noqa: F401,F403
from aoqi.challenge_bridge import _int_list, main  # noqa: F401

if __name__ == "__main__":
    raise SystemExit(main())
