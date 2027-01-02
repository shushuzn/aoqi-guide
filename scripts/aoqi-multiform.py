#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精灵多形态切换接口包装（PetSkinExtension `1020_1_0`）。

协议来源（H5 客户端 `MultipleFormPetService` / `MultipleFormPetController` / `MultipleFormPetClient`）：
- `MultipleFormPetService.getSwitchPetRaceIds(raceId)` 返回该精灵所在多形态组的全部
  `raceId`（`MultipleFormPetConfig.FORM_CONF`，例如 `[3095,3096]`、`[7611,7612,7613,7614]`）。
- `MultipleFormPetClient.switchForm(petId, targetRaceId, callback)` 发送 XT
  `PetSkinExtension` `1020_1_0 {pi:<精灵实例id>, ti:<目标形态 raceId>}`。
- 背包精灵通过 `PetDataService.getMyPets(0,false)` 读取（`id/raceId/name/nameAuto/customName/level/isRentPet`）。
- 写后通过 `PJXExtension` `2_1_R {pi:<id>}` 回读单只精灵 `p.r`（raceId）确认形态已切换。

行为：
- `--op info` 只读列出背包精灵及其多形态组（当前 `raceId` 与可选目标形态 `raceId/名称`）；
- `--op switch --pet-id N --target-race-id R` 默认只读预览；写操作必须显式
  `--apply --user-said <用户原话>`，写前重读状态并重新生成计划，校验精灵存在、非租借、
  目标形态属于同一多形态组且不是当前形态后只发送一次 `1020_1_0`；写后回读 `2_1_R`
  与背包状态，回读不一致或失败立即停止不重试；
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
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-multiform.json")

PET_EXT = "PJXExtension"
FORM_EXT = "PetSkinExtension"
CMD_SWITCH_FORM = "1020_1_0"
CMD_VIEW_SINGLE = "2_1_R"


from aoqi.multiform import (  # noqa: E402,F401
    _as_int,
    _classify_response,
    _normalize_form_names,
    _pet_by_id,
    _response_error,
    build_parser,
    build_read_js,
    build_view_js,
    build_xt_js,
    make_plan,
    make_switch_plan,
    normalize_pet,
    normalize_state,
    parse_view_pet,
    pet_view_name,
    pet_view_race_id,
    run_main,  # noqa: E402
    summarize_state,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return run_main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
