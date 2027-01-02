#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""官方通用挑战攻略（normalchallengestrategies / XT 1036_1）只读包装与可获取性判定。

协议来源：H5 活动 `normalchallengestrategies` 客户端 `NCSClient extends AQLib.ClientXT`：
- `1036_1 {id: teamId}`：读取该关卡官方攻略阵容 `{r, ofl, fl, is}`（本脚本只读调用）；
- `ofl.ps` 的 9 段数字是槽位到 `ofl.cl` 中 `id`（1 基）的映射，不是 raceId；
- 官方客户端用 `PetDataService.getPetRelatives(ori)` 检查背包+仓库是否拥有同进化链任意形态；
- 缺失精灵若 `docs/data/pet-evo-config.json` 的 `evoType` 为 3（新获得或进化）且逐梦之途对应
  `PetOpen:<raceId>` 节点已通过并已领取节点奖励开启 `PetOpen`，可通过 `1022_1 {pi:-1, ch:0}` 直接新获得；
  节点仅通关但 `PetOpen` 未开启（curpo=false）或已领取过（curpg=true/已进化为后续形态）时不得判为可直接领取。

约束：
1. 仅发送只读 `1036_1`，不发送 `1036_5/6/7`（上传模式/点赞/复制阵容）等写命令；
2. 结果只写仓库外 JSON，不提交账号或攻略阵容数据；
3. 缺失精灵只给出可领取来源与命令提示，不代发领取/进化写请求。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.challenge_strategies import *  # noqa: F401,F403
from aoqi.challenge_strategies import main

if __name__ == "__main__":
    raise SystemExit(main())
