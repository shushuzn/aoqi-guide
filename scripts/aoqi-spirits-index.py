#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容入口：实现已迁移到 aoqi.spirits_index。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.spirits_index import *  # noqa: E402,F401,F403
