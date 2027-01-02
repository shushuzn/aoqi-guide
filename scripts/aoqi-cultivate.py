"""用游戏接口培养单只精灵（支持经验池升级、金币天赋培养、星神槽升级、星轮点亮、源兽神觉、元魂、专精与装备养成）。

默认只读预览：读取精灵当前等级、经验池、目标等级与预计经验消耗；只有用户点名并
显式传入 ``--apply`` 时才调用 ``PetExpPoolService.levelUp`` 写入，并在写入后回读
精灵等级、战力与经验池余额做校验。账号结果只写到仓库外，不提交入库。

用法::

    # 经验池升级只读预览（推荐先跑）
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --headless --chromium /usr/local/bin/chromium

    # 金币天赋培养只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --headless --chromium /usr/local/bin/chromium

    # 星神槽升级只读预览（step=升一级，max=升到该槽上限）
    python3 scripts/aoqi-cultivate.py --pet 184 --op stargod --slot 0 --stargod-mode step \
        --headless --chromium /usr/local/bin/chromium

    # 星轮点亮只读预览（默认第一条仍有未点亮星迹的链）
    python3 scripts/aoqi-cultivate.py --pet 184 --op starwheel \
        --headless --chromium /usr/local/bin/chromium

    # 源兽神觉升星 / 升阶只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op source --source-part star \
        --headless --chromium /usr/local/bin/chromium

    # 元魂升级只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op badge --slot 0 \
        --headless --chromium /usr/local/bin/chromium

    # 专精升级只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op proficient \
        --headless --chromium /usr/local/bin/chromium

    # 装备（源兽）装配只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op equipment --slot 0 --equipment-define-id 1 \
        --headless --chromium /usr/local/bin/chromium

    # 装备（源兽）吸收经验只读预览
    python3 scripts/aoqi-cultivate.py --pet 184 --op equipment --slot 0 --equipment-action absorb \
        --equipment-materials 1:1,7:1 --headless --chromium /usr/local/bin/chromium

    # 用户点名后执行写入
    python3 scripts/aoqi-cultivate.py --pet 184 --op levelup --type one --apply \
        --headless --chromium /usr/local/bin/chromium
    python3 scripts/aoqi-cultivate.py --pet 184 --op talent --apply \
        --headless --chromium /usr/local/bin/chromium

退出码：0=预览成功或升级已确认，2=前置条件不满足/写入失败，1=参数或连接错误。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.cultivate import *  # noqa: F401,F403
from aoqi.cultivate import (  # noqa: E402,F401
    _append_batch_material_requests,
    _badge_define_lookup,
    _batch_read_material_quantities,
    _batch_read_pet_after,
    _batch_read_pet_exp_pool,
    _batch_read_pet_state,
    _call_batch,
    _call_ok,
    _call_xt_raw,
    _extract_server_write_resp,
    _normalize_batch_material_pairs,
    _parse_batch_material_values,
    _plan_balances_from_map,
    _r_int_value,
    _read_material_name,
    _stargod_unique_pack,
    _svc_request,
    _xt_request,
)

if __name__ == "__main__":
    raise SystemExit(main())  # noqa: F405
