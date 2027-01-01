#!/usr/bin/env python3
"""CLI：检查账号全部拥有精灵是否建模完整；不完整时 exit 2 并输出缺口清单。"""
from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "sim"))

from owned_model_gate import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
