"""抓取并核对官方活动静态配置（当前用于回归兑换商店 r2026tab4dailytask）。

优先从已登录/无头 H5 页面资源列表定位活动 JS（避免手工翻回包、旧缓存或反复试 URL），
通过页面 fetch 读取整段脚本，解析 `{index, showId, tabId, basicDescription, simpleParams,
daibi, limit, lvFlag}` 商品对象，归一化为商品 index/kind/价格/限购/候选列表/奖励参数。
默认与 `scripts/aoqi-activity.py` 中的回归兑换 lv=4 静态表逐项比对；不一致时 `--check`
返回非零。结果和原始配置只允许写到仓库外；离线复算用 `--js-file`。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
import _bootstrap  # noqa: E402,F401

from aoqi.activity.activity_config import *  # noqa: F401,F403
from aoqi.activity.activity_config import (  # noqa: E402,F401
    _extract_brace_object,
    _field_int,
    _field_str,
    _parse_pair,
)

if __name__ == "__main__":
    sys.exit(main())  # noqa: F405
