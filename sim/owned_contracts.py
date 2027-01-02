#!/usr/bin/env python3
"""从账号拥有清单读取契约兽归属，供求解/确认校验与自动配对比较。

`aoqi-owned.json` 记录每只宠物的 `raceId/id/name/attr/power/summonerId/summonerRaceId`；
候选池 `aoqi-own-pool.json` 只有图鉴 sid。本模块把账号实际宠物解析成模型 sid，
输出契约兽→召唤师映射、合法配对与实例 id，只读、不写账号缓存。
"""

from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.owned_contracts import *  # noqa: F401,F403
from aoqi.owned_contracts import (  # noqa: F401
    _load_index,
    _norm,
    _resolve_pet_sid,
    _strict_int,
)
