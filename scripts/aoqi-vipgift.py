#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VIP 每周/每月礼包接口包装（GiftBagExtension `33_3` / `33_2`）。

协议来源（H5 客户端 `VipGiftService` / `VipGiftClient` / `VipGiftConfig`）：
- `GiftBagExtension` `33_3 {ids:[...]}` 批量检查礼包状态，回包 `ids` 与 `r` 为等长数组；
  `r[i] == 1` 表示可领取（客户端 `onGetCheckInfo` 对 weekly/monthly 仅把 `1` 计入可领次数）。
- `33_2 {id, ci}` 领取礼包；`ci` 通过页面 `AQLib.ActUtil.getNewChangeSetId()` 生成。
- 周礼包 id 按 `VipService.myVipLevel`（0..6）查表 `[79, 53, 54, 55, 56, 57, 98]`；
  月礼包 id 查表 `[58, 58, 58, 58, 58, 58, 99]`；月礼包要求 `myVipLevel > 0`。

行为：
- `--op info` 只读查询当前 VIP 等级、周/月礼包 id 与 `33_3` 检查状态；
- `--op claim --gift weekly|monthly|both` 默认只读预览；写操作必须显式
  `--apply --user-said <用户原话>`，写前重读状态并重新生成计划，仅对 `checkResult == 1`
  且满足 VIP 月礼包条件的项目发送 `33_2`；每项写后重新 `33_3` 回读 `r` 不再为 1，
  失败、回读不一致或部分成功均立即停止不重试；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402

REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-vipgift.json")

GIFT_EXT = "GiftBagExtension"
CMD_CHECK_BATCH = "33_3"
CMD_CLAIM_GIFT = "33_2"
WEEKLY_IDS = [79, 53, 54, 55, 56, 57, 98]
MONTHLY_IDS = [58, 58, 58, 58, 58, 58, 99]
GIFT_NAMES = {"weekly": "VIP每周礼包", "monthly": "VIP每月礼包"}


from aoqi.vipgift import (  # noqa: E402,F401
    _as_bool,
    _as_int,
    _chosen_gifts,
    _classify_response,
    _response_error,
    build_parser,
    build_read_js,
    build_xt_js,
    gift_ids_for_level,
    make_claim_plan,
    make_plan,
    normalize_state,
    run_main,  # noqa: E402
    summarize_state,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return run_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
