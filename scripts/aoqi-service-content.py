#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-service-content.py 未引用 AQLib 服务的统一接入包装。

以 `docs/data/aqlib-api.json` 为单一接口目录，为仓库原先未直接引用的账号相关服务
（礼包/道具、农场/钓鱼/鲜花、骑宠/租宠、商城/付费/年费、资料/称号/管家、龙魂等）
提供统一的标准调用入口：
- `list`/`describe`：离线查看服务、方法参数、属性与脚本引用覆盖；
- `call`：只读方法可直接调用；写方法必须 `--apply --user-said --task <契约>`，
  必须提供只读 `--verify-method` 并在写前/写后回读；
- 年费、充值、商城购买、改名/安全等高风险写方法按账号规则直接阻断；
- 支持 `--await-callback` 以回调最后一个参数方式调用回调式客户端方法；
- 结果只写仓库外 JSON，不发送绕过本包装的临时写请求。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.service_content import *  # noqa: F401,F403
from aoqi.service_content import main

if __name__ == "__main__":
    raise SystemExit(main())
