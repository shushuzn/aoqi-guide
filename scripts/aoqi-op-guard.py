#!/usr/bin/env python3
"""账号操作任务契约、养成状态核验与方案确认门禁。

用途：任何账号 GUI / computer use 操作前，先按用户点名的目标写任务契约，
并用本脚本检查入口是否符合项目硬约束；每进入一个新页面前再做一次 surface 检查。
任选自选奖励（kind=select）还必须先核验账号实际养成状态、记录方案，并在用户
明确确认后才能点击带具体选项名的「选TA」「确定」等最终按钮。

脚本只做本地校验，不连接游戏、不读写账号数据。

用法::

    python3 scripts/aoqi-op-guard.py check --task /tmp/aoqi-task.json
    python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json --surface "精灵图鉴"
    python3 scripts/aoqi-op-guard.py propose --task /tmp/aoqi-task.json \
        --slot "奖励槽位" --choice "候选名称" --basis "账号实际状态依据"
    python3 scripts/aoqi-op-guard.py approve --task /tmp/aoqi-task.json \
        --user-said "用户明确确认方案的原话"
    python3 scripts/aoqi-op-guard.py check-exchange --task /tmp/aoqi-task.json \
        --user-said "用户明确确认兑换方案的原话"
    python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json \
        --surface "选TA：候选名称"

普通任务契约示例::

    {
      "request": "领取截图中的进化资格",
      "kind": "evolve",
      "targets": ["目标精灵"],
      "entry": ["精灵图鉴", "获得方式", "挑战"],
      "user_named_pages": []
    }

自选奖励契约示例（账号数据与最终选项不写入仓库）::

    {
      "request": "从当前自选奖励中按账号选择",
      "kind": "select",
      "targets": ["任选奖励槽位"],
      "entry": ["用户点名的活动页"],
      "user_named_pages": ["用户点名的活动页"],
      "subpages": ["奖励任选1"],
      "state_check": {
        "verified": true,
        "source": "游戏内精灵实际面板",
        "fields": ["源兽等级", "源兽阶数", "已装备源兽", "槽位缺口"]
      },
      "proposal": {
        "status": "pending",
        "choices": [
          {"slot": "奖励槽位", "choice": "候选名称", "basis": "账号实际状态依据"}
        ],
        "user_confirmation": ""
      }
    }
"""


from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.op_guard import *  # noqa: F401,F403
from aoqi.op_guard import GuardError, main  # noqa: E402,F401

if __name__ == "__main__":
    raise SystemExit(main())
