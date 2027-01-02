#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-move.py 在仓库与背包之间转移指定精灵（默认取回背包）。

默认取回背包走 `PetDataService.sendPet2Package(pi, 0)`，`--direction storage` 放回仓库走
`PetDataService.sendPet2Storage(pi, 0)`。默认只读预览；只有显式 `--apply --user-said <用户原话>`
才写入：写前实时读取背包 + 仓库确认精灵当前位置，写后重新读取背包 + 仓库回读校验；结果只写仓库外 JSON。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.pet_move import *  # noqa: F401,F403
from aoqi.pet_move import main

if __name__ == "__main__":
    raise SystemExit(main())
