"""每日签到与每日活跃奖励接口包装（SignGetPrize / TimelinessActExtension）。

协议来源：
- 常驻签到活动 SignGetPrize（ACT_ID=5784，CONFIGURE_KEY="signgetprize"）：
  ClientSA `1019_0 {ai:5784}` 读取签到天数 t、今日是否签到 hs、奖励领取状态 `b<serverIndex>.oo`；
  `1019_4 {ai:5784, name:"sign"}` 今日签到；
  `1019_1 {ai:5784, bi:<serverIndex>, ci}` 领取固定奖励（当前仅第 11 天「万变红星*1」为固定奖励）；
  `1019_1 {ai:5784, bi:<serverIndex>, ch:<choice>, ci}` 领取任选奖励（任选默认只标记 needsSelect，不自动领取）；
  `1019_1` 回包回调接收 `(resp, ci)`，官方 `ClientSA.requestR` 会为全部 1019_1 请求补 `ci`，
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
- 每日活跃/周活跃奖励（TimelinessActExtension，`DiamondTaskClient`）：
  `1008_20170623_dt_0` 读取 `av` 今日活跃、`wav` 本周活跃、`bi` 今日奖励领取状态、`wbi` 本周奖励领取状态；
  `1008_20170623_dt_1 {ci, bi}` 领取今日活跃档位奖励；
  `1008_20170623_dt_2 {ci, bi}` 领取本周活跃档位奖励；
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
  今日活跃阈值为 [10, 20, 30, 60, 100]，本周活跃阈值为 [150, 300, 600, 900, 1200]。

行为：
- 默认只读预览；任何写操作必须显式 `--apply --user-said <用户原话>`；
- `--op info`：只读汇总签到状态、每日/周活跃奖励可领与已领状态，签到状态同时解析 `po`/`pg` 精灵状态数组；
- `--op sign`：今日签到（已签或已满 11 天时阻断；写后回读 hs/t 校验）；
- `--op claim`：只领取固定奖励（签到第 11 天固定奖励 + 今日/本周活跃奖励）；
  任选签到奖励只列出 needsSelect，不发送 `ch`；写前校验、逐笔回读状态，任一失败立即停止且不重试；
- `--op select`：签到任选奖励标准包装；
  第 1/3/5/7/9 天官方面板直接选 `1019_1 {ai:5784, bi:<serverIndex>, ch:<optionIndex>, ci}`（80 精灵选项 + index 80 材料补偿）；
  第 2/4/6/8/10 天官方走 StrengthenCombo 神运极品面板（`ActStrengthenPayment.doPay`）：选中 target 时
  `1019_1 {ai:5784, bi, ch:0, pi:<目标精灵实例 id>, ci}`，材料补偿 `1019_1 {ai:5784, bi, ch:1, pi:-1, ci}`，
  `ci` 由 `AQLib.ActUtil.getNewChangeSetId()` 生成；选项按官方 `SignGetPrize` 配置生成，PetOpen/PetGain 选项按 `po`/`pg`
  标注已开启/已获得并阻断，PetOpen 按 `docs/data/pet-evo-config.json` 的 `evoType`/`cmdEvoId` 区分直接新获得
  （`1022_1 {pi:-1, ch:0}`）与需前置（`evoType=2`，`1022_1 {pi:<前置实例>, ch:1}`）；选择 PetOpen/PetGain 前必须
  实时刷新背包+仓库拥有缓存（`aoqi-preclaim-refresh.py` 门禁，失败零写入中止），PetOpen 写后串接 `1022_1` 完成实际获得，
  最终回读要求签到奖励已领、`pg[petIndex]=true` 且实时背包/仓库出现目标精灵；
  默认只读列出待选档位/选项；`--apply --user-said` 需 `kind:select` 已批准契约与 `--select-task`，
  按 `aoqi-op-guard.py step --surface "选TA：<选项名>"`（神运极品带目标精灵实例）门禁发送，写后回读 `bX.oo`，
  神运极品校验目标精灵 `checkPetIsReachCombo is true`（缺失/未知即阻断，不得跳过）；
  状态输出只保留选项数量，完整选项表仅在 `--op select` 计划/预览按需生成；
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
from aoqi.daily_cli import run_main  # noqa: E402
from aoqi.daily_core import (  # noqa: E402,F401
    _PET_ACQUIRE_MOD,
    DAILY_CMD_INFO,
    DAILY_ERRORS,
    DEFAULT_OUT,
    DEFAULT_OWNED_MAX_AGE_SEC,
    DEFAULT_OWNED_PATH,
    PET_EVO_CONFIG_PATH,
    REPO,
    SIGN_ACT_ID,
    SIGN_CMD_BONUS,
    SIGN_CMD_INFO,
    SIGN_COMMON_ENHANCE_COMBO,
    SIGN_COMMON_ENHANCE_RACES,
    SIGN_EXT,
    SIGN_PET_RACE_IDS,
    _as_int,
    _classify_response,
    _load_pet_acquire_utils,
    _owned_cache_freshness,
    _response_error,
    build_parser,
    build_read_js,
    build_sign_select_options,
    build_xt_js,
    guard_select_step,
    item_still_claimable,
    load_owned_pets,
    load_owned_races,
    load_pet_evo_config,
    load_pet_evo_module,
    load_preclaim_module,
    make_claim_plan,
    make_plan,
    make_select_plan,
    make_sign_plan,
    normalize_bag_pets,
    normalize_daily_state,
    normalize_sign_state,
    normalize_state,
    read_live_owned_snapshot,
    sign_option_aliases,
    sign_pet_index,
    summarize_state,
    validate_live_strengthen_target,
    verify_claim_item,
    verify_live_pet_owned,
    verify_select_claim_opened,
    verify_sign_write,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return run_main(argv, load_api=load_api_module, guard_select=guard_select_step)


if __name__ == "__main__":
    raise SystemExit(main())
