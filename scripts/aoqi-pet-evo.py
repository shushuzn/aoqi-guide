#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-pet-evo.py 通用精灵进化/新获得（1022_1，PetEvoPanelClient.evoPet）接口包装。

默认只读预览；只有显式 `--apply --user-said <用户原话>` 才写入；目标 raceId 已拥有时拒绝规划重复进化或直接新获得：
1. 先实时读取背包 + 仓库并刷新仓库外拥有缓存（`aoqi-preclaim-refresh.py` 门禁），刷新失败零写入中止；
2. 校验目标 `raceId` 的官方进化配置（`docs/data/pet-evo-config.json` 的 `evoType / requiredRaces / cmdEvoId`）：
   - `evoType=2` 仅放入进化：必须有 `requiredRaces` 前置形态，发送 `pi=<前置实例>, ch:1`；
   - `evoType=3` 新获得或进化：有前置时优先放入进化；无前置或显式 `--pi -1` 时发送
     `pi=-1, ch:0` 直接新获得（前提是游戏内该精灵 `PetOpen` 面板已开启，例如逐梦之途节点奖励已领取）；
   - `evoType=1` 仅新获得：只允许 `pi=-1, ch:0`；
3. 前置在仓库时先 `PetDataService.sendPet2Package` 取回背包（直接新获得不需要取回）；
4. 发送 `1022_1 {ci, pi, ri, evi, ch}`，失败不重试；
5. 无论成败都重新读取背包 + 仓库做回读校验，结果只写仓库外 JSON。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.pet_evo import *  # noqa: F401,F403
from aoqi.pet_evo import main

if __name__ == "__main__":
    raise SystemExit(main())
