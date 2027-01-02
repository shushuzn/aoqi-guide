#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi.core.session 的 CLI 入口；共享会话实现位于公共包 aoqi/core/session.py。"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
import _bootstrap  # noqa: E402,F401

from aoqi.core.session import *  # noqa: F401,F403
from aoqi.core.session import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
