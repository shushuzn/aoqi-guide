# -*- coding: utf-8 -*-
"""sim 目录共享路径引导：集中维护 sim 自身与仓库根路径，业务模块不再各自修改 sys.path。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def ensure_sim_path() -> None:
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    if REPO not in sys.path:
        sys.path.insert(1, REPO)


ensure_paths = ensure_sim_path


# 顶层 `_sim_bootstrap` 与包内 `sim._sim_bootstrap` 统一为同一个模块对象，
# 避免两条导入路径各自执行模块级状态。
_SELF = sys.modules[__name__]
sys.modules.setdefault("_sim_bootstrap", _SELF)
sys.modules.setdefault("sim._sim_bootstrap", _SELF)
