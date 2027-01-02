#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-password-exchange.py 秘密口令（PV 福利口令）领取接口包装。

官方活动 `passwordexchange`（社区中心「口令&兑换码」左侧）对应的客户端协议：
- `PEClient.exchange` 发送 XT 命令 `1008_20230113_spw_1`，请求体 `{pw: 口令, ci: 新 changeSetId}`；
- 成功回包 `r` 为空或 `1`，服务端通过该 `ci` 推送材料变化；
- 错误码：`-1` 口令错误、`-2` 口令无效、`-4` 已经领取过该礼包。

默认只读预览（只读取当前材料库存，不发送任何写请求）；任何领取都必须显式传
`--apply --user-said <用户原话>`，写前记录库存、写后按 `--expect` 回读库存校验，
失败或超时立即停止且不重试；结果只写仓库外 JSON，不写入仓库。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import api_client  # noqa: E402
from aoqi.password_exchange import (  # noqa: E402,F401
    CMD_EXCHANGE,
    DEFAULT_OUT,
    ERROR_MESSAGES,
    MATERIAL_NAME_FALLBACK,
    PasswordExchangeError,
    _classify_response,
    _verify_items_delta,
    build_exchange_js,
    build_materials_js,
    classify_response,
    fill_item_names,
    format_expect,
    material_label,
    normalize_code,
    parse_args,
    parse_expect,
    response_code,
    response_ok,
    summarize_preview,
    summarize_success,
    verify_exchange_result,
    write_json,
)
from aoqi.password_exchange import main as _core_main  # noqa: E402


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return _core_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
