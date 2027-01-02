# -*- coding: utf-8 -*-
"""脚本共享仓库路径引导：让 `python3 scripts/<name>.py` 与测试加载器都能静态导入 `aoqi`/`sim`。"""
from __future__ import annotations

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_DIR = os.path.join(REPO_ROOT, "sim")
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
if SIM_DIR not in sys.path:
    sys.path.insert(1, SIM_DIR)
