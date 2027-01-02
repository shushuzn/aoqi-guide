"""一次只读接口调用采集账号精灵的完整培养状态。

`PetDataService.getMyPets` 返回的背包精灵对象已带 `petBuild` 与各培养系统字段，
无需逐只 `viewSinglePet` 或逐页读取界面。默认只采集最新两个时代（`[灵初]`、
`[神运]`）的精灵；仓库列表只读一次简略列表，仅当仓库里仍有目标时代精灵时再逐只
调用 `viewSinglePet` 补齐详情（相邻请求约 1 秒节流）。

采集内容：等级、战力、六维面板、天赋、星神槽位、星轮、源兽、元魂、专精、装备。
结果写到仓库外 JSON，账号数据不入库。

用法::

    python3 scripts/aoqi-cultivation-scan.py --cdp http://127.0.0.1:9333
    python3 scripts/aoqi-cultivation-scan.py --headless --chromium /path/to/chrome
    python3 scripts/aoqi-cultivation-scan.py --eras 灵初,神运 --out ../aoqi-cultivation-state.json
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.cultivation_scan import *  # noqa: F401,F403

if __name__ == "__main__":
    raise SystemExit(main())  # noqa: F405
