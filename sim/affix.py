#!/usr/bin/env python3
"""百变阵加成（阵法属性）定义与读取。

官方 FormationService/active 的 affix 列表（0..9）描述固定写入本模块；
所有效果只作用于己方（side A），不修改敌方数据。
"""

from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.affix import *  # noqa: F401,F403
