#!/usr/bin/env python3
"""只读采集账号在灵初 / 神运两个时代的星神养成状态与候选算法所需配置。

复用 `aoqi-source-scan.py` 的时代过滤方式：背包精灵直接读 `PetDataService.getMyPets`，
仓库先用 `PetWarehouseService.viewAllPetInWarehouse` 按名字过滤时代，再逐只调用
`PetDataService.viewSinglePet` 只读详情，避免把旧时代仓库精灵全部请求一遍。

同时只读采集：
- 普通槽 / 万变槽的实际星神、品质与等级（规避空槽与万变槽 getter 抛错）；
- 星神条目配置（品质、类型、是否限定）与星神类型职业排除表；
- 每只精灵的官方推荐红星列表（`IdealPetService.getHypotheticalPet`）；
- 账号背包中红星的现有库存。

结果写到仓库外的 JSON，账号数据不入库。

用法::

    python3 scripts/aoqi-stargod-scan.py --cdp http://127.0.0.1:9333
    python3 scripts/aoqi-stargod-scan.py --headless --chromium /path/to/chrome
    python3 scripts/aoqi-stargod-scan.py --eras 灵初,神运 --out ../aoqi-stargod-state.json
"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import _bootstrap  # noqa: E402,F401

from aoqi.core import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.lineup import spirits_index as SPIRITS_INDEX  # noqa: E402,F401
from aoqi.stargod.stargod_scan_cli import (  # noqa: E402
    build_scan_js as build_scan_js,
)
from aoqi.stargod.stargod_scan_cli import (
    load_index_era_names as load_index_era_names,
)
from aoqi.stargod.stargod_scan_cli import (
    main as main,
)
from aoqi.stargod.stargod_scan_cli import (
    scan_result_ok as scan_result_ok,
)

REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-stargod-state.json")
DEFAULT_ERAS = "灵初,神运"




parse_eras = WRITE_UTILS.parse_eras


if __name__ == "__main__":
    raise SystemExit(main())
