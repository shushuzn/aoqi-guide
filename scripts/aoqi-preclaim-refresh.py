#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""领取精灵前的拥有精灵刷新门禁。

任何会领取/进化/兑换精灵的写操作，在发送写请求前必须先从当前登录会话实时读取
背包 + 仓库精灵并刷新 `aoqi-owned.json`，刷新失败时禁止继续写入。

只读数据来自 `PetDataService.getMyPets` 与 `PetWarehouseService.viewAllPetInWarehouse`，
不修改账号状态；缓存只写仓库外（默认 `../aoqi-owned.json`）。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.preclaim import *  # noqa: F401,F403
