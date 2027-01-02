"""回归兑换商店精灵兑换 + 进化接口包装（默认只读预览，--apply 才写入）。

协议：
- 兑换：XT `1008_20260313_es_1`，payload `{esi:11, bi:<商品index>, n:1, ci:<新变更集id>}`；
  任选 `Choice` 额外带 `ch:<选项下标>`
- 开启 PetOpen 后的领取/进化：XT `1022_1`，payload `{ci, pi:<前置实例id>, ri:<目标raceId>, evi:<cmdEvoId>, ch:1}`；
  官方 evoType=1 或 evoType=3 且未拥有前置时使用 `{pi:-1, ch:0}` 直接新获得

安全约束：
- 默认只读：仅读取兑换商店、背包和仓库，不发送写请求；
- `--apply` 必须同时提供 `--task`（已批准的 kind:select 契约）与 `--user-said`（用户确认原话），
  且 `--items` 必须明确点名要兑换的商品 index；
- 写前先用当前会话刷新 `aoqi-owned.json`（拥有身份字段），刷新失败立即中止且不发任何写请求；
- 支持 `PetOpen`（兑换后开启面板：evoType=1 仅直接新获得；evoType=2 必须用已拥有前置进化；
  evoType=3 有已拥有前置时优先放入前置进化继承，无前置时才直接新获得）、
  `PetGain`（兑换直接获得）、`Choice`（任选，`--choice-race` 指定选项 raceId）、
  `BatchMaterial`（批量材料，`--qty` 数量）与 `CommonEnhancePrize`（指定精灵养成，`--pet-id` 或
  `--pet-race` 指定背包内候选精灵）；
- 只处理已拥有前置（仅 evoType=2 需要）、未兑换、次数与余额足够的商品；目标已拥有或任何校验不通过即阻断；
- 每笔写请求前都调用 `aoqi-op-guard.py step`（surface 含具体精灵名）校验已批准方案；
- 逐只发送，任一失败立即停止且不重试；发送后回读兑换商店、背包与仓库校验；结果写仓库外。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.reback_exchange_apply import *  # noqa: F401,F403
from aoqi.reback_exchange_apply import (  # noqa: E402,F401
    _strict_flag,
    _strict_snapshot_int,
)

if __name__ == "__main__":
    raise SystemExit(main())  # noqa: F405
