#!/usr/bin/env python3
"""基于账号实际培养状态计算精灵培养的帕累托前沿与下一步预览。

输入是 `scripts/aoqi-cultivation-scan.py` 生成的本地培养状态 JSON。只读账号快照，
不调用写接口、不读取攻略推荐；按以下最大化目标求非支配解集：

1. current_power：精灵当前战力；
2. subsystem_gap：按槽位归一化（多槽子系统取槽位比例平均）并按培养资源权重加权的可培养覆盖缺口（等级、天赋、星神、星轮、源兽神觉星级/阶数、元魂等级与专属、专精、装备）；
3. power_gap：powerBreakdown 中各子系统最大战力减当前战力之和。

先求帕累托前沿，再在前沿内按“当前战力、加权覆盖缺口、原始战力缺口”的字典序推荐；同时列出每只前沿精灵
可由 `aoqi-cultivate.py` 只读预览的下一步动作命令，默认不执行写入。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.cultivate_pareto import *  # noqa: F401,F403
from aoqi.cultivate_pareto import (  # noqa: F401
    _action_resource_weight,
    _ancestry_resolver,
    _talent_gold_cost,
    main,
)

if __name__ == "__main__":
    raise SystemExit(main())
