#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号操作/模拟门禁 CLI 包装；核心实现位于 aoqi.core.compliance_guard。"""
from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import _bootstrap  # noqa: E402,F401

from aoqi.core.compliance_guard import *  # noqa: E402,F401,F403

if __name__ == "__main__":
    sys.exit(main())  # noqa: F405
