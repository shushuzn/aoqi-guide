"""精灵基础操作接口包装（PJXExtension：治疗、跟随、改名）。

协议来源（H5 客户端 pet 数据服务、背包/精灵面板、PetClient）：
- `2_1_10 {}`：读取背包精灵列表（`pl/pps/fpid/ppc`）；客户端 `PetDataService` 提供精灵
  `curHp/maxHp/level/name/nameAuto/customName/isRentPet`，对应 `2_1_10` 原始 `chp` 与 `PetBuild` 计算出的血量上限。
- `2_1_17`（payload `null`）：非 VIP 一键治疗全部非租借背包精灵，金币费用按客户端公式
  `sum(ceil(0.4 * level * (maxHp - curHp) / maxHp))` 计算；VIP 客户端改用 `QiQiExtension` `27_4 {}` 免费治疗；
  VIP 周年期间非 VIP 也可直接发 `2_1_17` 免费治疗。
- `2_1_12 {id}`：设置跟随精灵（`id=0` 取消跟随），回包含 `fpid`，客户端 `PetDataService.getCurFollowPetId()` 随之更新。
- `2_1_30 {petId, name}`：修改精灵名；回包 `r` 缺省或为 1 表示成功，`r=6` 表示名字有违规字符。
- `2_1_R {pi:<id>}`：读取单只精灵详情，回包 `p` 含 `chp` 与 `customName/n`，用于写后回读。

行为：
- `--op info` 只读列出背包精灵血量、受伤数、治疗金币费用、跟随精灵与金币余额；
- `--op heal` 默认只读预览，写操作必须显式 `--apply --user-said <用户原话>`；
  非 VIP 校验金币余额足够，写后逐只 `2_1_R` 回读 `chp >= maxHp`，失败即停不重试；
- `--op follow --pet-id N` 设置跟随（0 取消跟随），写后回读 `fpid` 与客户端状态；
- `--op rename --pet-id N --name 新名字` 改名，写后 `2_1_R` 回读名称；
- 结果只写仓库外 JSON。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    pet_basic_cli,  # noqa: E402
)
from aoqi.pet_basic import (  # noqa: E402,F401
    CMD_CHANGE_NAME,
    CMD_HEAL_BATCH,
    CMD_LOAD_PACK,
    CMD_QQ_VIP_HEAL,
    CMD_SET_FOLLOW,
    CMD_VIEW_SINGLE,
    DEFAULT_OUT,
    NAME_CONFLICT_CODE,
    PET_EXT,
    QQ_EXT,
    _as_bool,
    _as_int,
    _classify_response,
    _pet_by_id,
    _response_error,
    build_parser,
    build_read_js,
    build_view_js,
    build_xt_js,
    heal_cost_for_pet,
    make_follow_plan,
    make_heal_plan,
    make_plan,
    make_rename_plan,
    normalize_pet,
    normalize_state,
    parse_view_pet,
    pet_display_name,
    summarize_state,
    validate_pet_name,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return pet_basic_cli.main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
