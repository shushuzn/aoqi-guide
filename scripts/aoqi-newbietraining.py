"""主线「逐梦之途」活动接口包装（活动 newbietraining，ACT_ID=5545）。

协议来源：H5 客户端 `js/activities/20260618/newbietraining.js` 的
`NT_Client`（继承 AQLib.ClientXT），全部通过 SocketClient 直发 XT 命令：

- 只读查询：`1034_2_0`，payload `{}`
- 写命令：
  - `1034_2_1` 切换地图 `{mapId}`
  - `1034_2_2` 移动节点 `{mapId, node}`
  - `1034_2_3` 普通关卡挑战 `{ci}`
  - `1034_2_4` Boss 关卡挑战 `{ci}`
  - `1034_2_5` 快速通过 `{ci}`
  - `1034_2_6` 开启宝箱 `{ci}`
  - `1034_2_7` 使用通行证挑战 `{ci}`
  - `1034_2_8` 观看视频通过 `{ci}`
  - `1034_2_20` 领取节点通关奖励 `{ci, mi, ni}`（mi=mapId，ni=nodeId）
  - `1034_2_21` 领取任务奖励 `{ci, tk: taskId}`
  - `1034_2_22` 完成引导任务 `{id}`
  - `1034_2_23` 老玩家补偿领取 `{ci, ch}`

安全约束：
1. 默认只读预览，只有显式 `--apply` 才发送写命令；
2. `--apply` 必须同时提供用户明确指令原话 `--user-said`；
3. 写前先读取一次状态并展示，写后重新读取 `1034_2_0` 回读校验；
4. 结果只写仓库外，不提交账号数据。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.newbietraining import *  # noqa: F401,F403
from aoqi.newbietraining import (  # noqa: E402,F401
    _state_int,
)

if __name__ == "__main__":
    raise SystemExit(main())  # noqa: F405
