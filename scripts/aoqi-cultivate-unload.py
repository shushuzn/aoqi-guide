"""批量卸下无用精灵身上可卸的养成本。

“无用精灵”沿用 `aoqi-cultivate-pareto.py` 的官方进化链口径：默认只选
`evolutionPredecessor`（账号已拥有进化后代而被淘汰的前位形态）与
`duplicateInstance`（同 raceId 只保留养成度最优实例后的重复实例）；显式加
`--include-dominated` 才额外纳入 `dominated`（在帕累托目标向量上被支配）。
只处理背包内精灵；仓库精灵需要先取回背包，本次跳过并在结果中列出。

当前 H5 客户端只暴露星神卸下协议 `2_4_F`：脚本卸下这些精灵所有已装备且非万变格的
普通星神，万变星神格不可卸。装备/源兽、元魂、专精、星轮未发现卸下协议，不在此脚本
处理范围。默认只读预览，只有显式 `--apply` 才写入；结果只写仓库外。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.cultivate_unload import *  # noqa: F401,F403
from aoqi.cultivate_unload import (  # noqa: E402,F401
    _int,
    _slot_available,
)

if __name__ == "__main__":
    raise SystemExit(main())  # noqa: F405
