#!/usr/bin/env python3
"""自动挑战最小闭环：只读预览一场挑战请求，用户确认后只发送一次。

设计约束：
- ``preview`` 只在本地校验计划、输出摘要与计划指纹，不连接游戏、不发送请求；
- ``apply`` 必须同时提供正确的 ``--confirm-hash`` 与用户确认原话 ``--user-said``；
- 同一份计划只允许执行一次，结果写在仓库外，已存在执行记录时直接拒绝，不自动重试；
- 不支持循环刷关、不自动改布阵、不猜测活动入口；入口必须是用户点名的具体页面；
- 不自动重新登录，默认复用已登录 CDP 页面；只有用户明确允许时才使用 ``--headless``。
- ``apply`` 可选 ``--battle-log-out``：保存服务端原始战斗结果 ``br`` 及逐回合解析摘要到仓库外 JSON。

计划文件示例（写到仓库外）::

    {
      "stage": "wanhua1",
      "title": "万化唯心第1关",
      "entry": ["灵初奈非利塔", "万化唯心", "第1关"],
      "user_named_pages": ["万化唯心第1关"],
      "lineup": [
        {"cell": 0, "sid": "318831", "name": "热血"}
      ],
      "request": {
        "type": "xt",
        "ext": "ActivityExt",
        "cmd": "x_x_x",
        "payload": {}
      }
    }

也支持直接调用 ``BattleService`` 的 ``playBattleFlow`` / ``playFlashBattle``::

    "request": {
      "type": "service",
      "service": "BattleService",
      "method": "playBattleFlow",
      "args": [],
      "callback": true
    }

用法::

    python3 scripts/aoqi-challenge.py preview --plan /tmp/aoqi-battle-plan.json
    python3 scripts/aoqi-challenge.py apply --plan /tmp/aoqi-battle-plan.json \\
        --confirm-hash <preview 输出的指纹> --user-said "用户明确确认的原话"

退出码：0=预览成功或请求已发送且返回成功；2=校验拦截或执行失败；1=参数/连接错误。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.challenge import *  # noqa: F401,F403
from aoqi.challenge import _assert_outside_repo, main  # noqa: F401

if __name__ == "__main__":
    raise SystemExit(main())
