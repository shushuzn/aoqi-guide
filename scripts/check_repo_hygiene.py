#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仓库卫生与项目管理门禁 CLI 包装；核心实现位于 aoqi.tools.repo_hygiene。"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: E402,F401

from aoqi.tools.repo_hygiene import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    sys.exit(main())  # noqa: F405
