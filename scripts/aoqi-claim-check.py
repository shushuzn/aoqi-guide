#!/usr/bin/env python3
"""对 challenge-candidates 产出的「直接领取/参与领取」候选做只读实时领取状态核验。

功能：
- 读取 `aoqi-challenge-candidates.py` 输出的候选 JSON（默认只看 `direct_claim`）；
- 通过 H5 页面只读协议查询各候选活动的真实状态（只调用各活动的 getInfo，不抽字、
  不点亮、不购买、不领取、不点付费/进化）；
- 按活动状态字段给出 `claimable / not_ready / already_obtained / unsupported / error`
  五类结论及证据，结果只写仓库外；
- 读取官方 `docs/data/pet-evo-config.json` 与账号拥有缓存，输出目标精灵的前置形态、
  账号是否拥有前置形态，以及活动面板的获取路线（直接领取1只1级 / 放入前置形态进化继承）。

当前内置只读探针仅保留在期活动与常驻系统：
- 点亮文字类：lingchuvictoria（灵初维多利亚）；
- 挑战/钻石版类：lingchublackdante（永夜帝狱·但丁，联动 lingchudiamonddante）；
- 荣誉勋章签到成就：HonorMedalService（冰灵王 2025、梵天 2024）。
已结束的旧全民获得活动探针已移除；旧候选入口标记 unsupported，不猜测可领取。

说明：
- 默认复用已登录页面 CDP；`--headless` 会另起登录并可能顶号，仅用户允许时使用；
- 支持 `--raw-probes <JSON>` 离线回放已保存的只读响应，便于审计与回归测试；
- 未内置探针的入口只标记 `unsupported`，不会凭离线图鉴猜测“可领取”。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.claim_check import *  # noqa: F401,F403
from aoqi.claim_check import main

if __name__ == "__main__":
    raise SystemExit(main())
