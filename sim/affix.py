#!/usr/bin/env python3
"""百变阵加成（阵法属性）定义与读取。

官方 FormationService/active 的 affix 列表（0..9）描述固定写入本模块；
所有效果只作用于己方（side A），不修改敌方数据。
"""

from __future__ import annotations

try:
    from _sim_bootstrap import ensure_paths
except ImportError:  # 作为 sim 包子模块导入时
    from ._sim_bootstrap import ensure_paths

ensure_paths()


from aoqi.tools.affix import *  # noqa: F401,F403
