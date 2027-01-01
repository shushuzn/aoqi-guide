#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi.session 的 CLI 入口；共享会话实现位于公共包 aoqi/session.py。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.session import *  # noqa: F401,F403
from aoqi.session import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
