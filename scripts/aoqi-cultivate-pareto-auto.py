"""按帕累托前沿自动培养精灵，直到各项材料不足或培养完成。

流程：只读采集当前培养状态 → 计算帕累托前沿 → 按前沿顺序逐只尝试可执行培养项
（等级 / 星神槽 / 星轮点亮、闪耀与突破 / 源兽神觉升星与升阶 / 元魂升级与觉醒 /
专精选择与升级 / 装备升星与突破），每次写入都复用 `aoqi-cultivate.py` 的预览阻断与
回读校验；某项被材料或条件阻断后停止该项并继续下一项，直到前沿精灵都无可行动作或
达到动作上限。默认只读，只有显式 `--apply` 才真正写入；结果只写仓库外。

装备自动培养只执行升星与突破，不自动吸收仓库源兽、不自动替换装备，避免消耗需要
用户决定的仓库素材。金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币；默认
目标天赋值固定为 900，排在确定性培养项之后执行，且仅在每次重随严格提升天赋战力时
继续，出现回退或持平立即停止并把原因写入跨轮阻断缓存。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.cultivate_pareto_auto import *  # noqa: F401,F403
from aoqi.cultivate_pareto_auto import (  # noqa: E402,F401
    _action_priority_score,
    _active_equipment_slots,
    _apply_balance_delta,
    _arg_value,
    _badge_actions_in_priority_order,
    _badge_activate_preflight_reason,
    _badge_upgrade_preflight_reason,
    _balance_hash,
    _balance_value,
    _block_scores,
    _compatible_equipment_candidates,
    _empty_equipment_slots,
    _equipment_breakthrough_preflight_reason,
    _equipment_level_preflight_reason,
    _equipment_slot_data,
    _equipment_targets_from_snapshot,
    _mark_next_starwheel_slot_lighted,
    _material_balance,
    _merge_scan_states,
    _next_starwheel_slot_define_id,
    _scan_js,
    _slot_action_scores,
    _source_parts_in_priority_order,
    _source_preflight_reason,
    _stargod_level_cost,
    _stargod_slot_scores,
    _stargod_slot_usable,
    _stargod_step_costs,
    _starwheel_preflight_reason,
    _talent_gold_cost,
)

if __name__ == "__main__":
    raise SystemExit(main())  # noqa: F405
