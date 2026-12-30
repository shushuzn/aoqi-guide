#!/usr/bin/env python3
"""培养资源权重、目标排序与动作资源映射的单一事实源。

供 `aoqi-cultivate-pareto.py`、`aoqi-cultivate-pareto-auto.py`、`aoqi-challenge-bridge.py`
与 `aoqi-challenge-candidates.py` 共用，避免同一排序/权重规则在各脚本各写一份。模块只做
常量与纯函数校验，不调用账号接口，也不写文件。
"""
from __future__ import annotations

import json
import math

OBJECTIVES = (
    ("current_power", "精灵当前战力"),
    ("subsystem_gap", "归一化加权覆盖缺口：等级/天赋/星神/星轮/源兽/元魂/专精/装备各子系统按槽位比例平均后按 RESOURCE_WEIGHTS 加权求和"),
    ("power_gap", "powerBreakdown 中可量化子系统剩余战力空间之和"),
)
OBJECTIVE_KEYS = tuple(key for key, _ in OBJECTIVES)

# 培养资源权重：按资源稀缺度与不可逆性排序，源兽升阶最高，天赋与等级最低。
RESOURCE_WEIGHTS = {
    "sourceStage": 3.0,
    "sourceStar": 2.0,
    "stargod": 1.5,
    "starwheel": 1.2,
    "yuanhun": 1.0,
    "equipment": 1.0,
    "proficient": 0.8,
    "talent": 0.5,
    "levelup": 0.3,
}

SUBSYSTEM_RESOURCE_KEYS = {
    "level": "levelup",
    "talent": "talent",
    "stargod": "stargod",
    "astrolabeUnlit": "starwheel",
    "astrolabeBreakthrough": "starwheel",
    "astrolabeTwinkle": "starwheel",
    "sourceStar": "sourceStar",
    "sourceStage": "sourceStage",
    "yuanhunJob": "yuanhun",
    "yuanhunExclusive": "yuanhun",
    "proficient": "proficient",
    "equipment": "equipment",
}
SUBSYSTEM_WEIGHTS = {
    subsystem: RESOURCE_WEIGHTS[resource]
    for subsystem, resource in SUBSYSTEM_RESOURCE_KEYS.items()
}

ACTION_RESOURCE_KEYS = {
    "levelup": "levelup",
    "talent": "talent",
    "stargod": "stargod",
    "starwheel": "starwheel",
    "starwheel-breakthrough": "starwheel",
    "starwheel-twinkle": "starwheel",
    "badge": "yuanhun",
    "proficient": "proficient",
    "equipment": "equipment",
}
SOURCE_OPS = ("source",)
KNOWN_CULTIVATION_OPS = frozenset(ACTION_RESOURCE_KEYS) | frozenset(SOURCE_OPS)

# 官方培养消耗与星神战力表（与 aoqi-cultivate.py / aoqi-stargod-pareto.py 共用）。
TALENT_GOLD_COST_LIST = (1000, 2500, 5000, 10000, 15000, 20000)
TALENT_HIGHER_GIFT_GOLD_COST = 1000
TALENT_GOLD_LEVEL_BY = 6
STARGOD_SLOT_UPGRADE_COST = (0, 960, 960, 1920, 3840, 3840, 5800, 6900)
STARGOD_MIN_USABLE_QUALITY = 5
STARGOD_POWER_BY_QUALITY = {
    6: (140, 210, 280, 350, 420, 490, 570, 650),
    5: (100, 150, 200, 250, 300, 350, 425, 500),
    4: (60, 90, 120, 150, 180, 210, 240, 260),
    3: (40, 60, 80, 100, 120, 140, 160, 180),
    2: (20, 30, 40, 50, 60, 70, 80, 90),
    1: (0,),
}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def validate_policy() -> None:
    """启动时校验权重表、子系统映射与动作映射自身一致。"""
    if OBJECTIVE_KEYS != ("current_power", "subsystem_gap", "power_gap"):
        raise ValueError(f"培养帕累托目标键不符合预期：{OBJECTIVE_KEYS}")
    for key, weight in RESOURCE_WEIGHTS.items():
        if not _is_number(weight) or float(weight) <= 0:
            raise ValueError(f"资源权重非法：{key}={weight!r}")
    for subsystem, resource in SUBSYSTEM_RESOURCE_KEYS.items():
        if resource not in RESOURCE_WEIGHTS:
            raise ValueError(f"子系统 {subsystem} 引用了未登记资源键：{resource}")
    if set(SUBSYSTEM_WEIGHTS) != set(SUBSYSTEM_RESOURCE_KEYS):
        raise ValueError("SUBSYSTEM_WEIGHTS 与 SUBSYSTEM_RESOURCE_KEYS 不一致")
    for op, resource in ACTION_RESOURCE_KEYS.items():
        if resource not in RESOURCE_WEIGHTS:
            raise ValueError(f"动作 {op} 引用了未登记资源键：{resource}")
    if set(ALLOWED_ARG_FLAGS) != set(KNOWN_CULTIVATION_OPS):
        raise ValueError("动作允许参数表与已登记培养动作不一致")
    if len(STARGOD_SLOT_UPGRADE_COST) != 8 or STARGOD_SLOT_UPGRADE_COST[0] != 0:
        raise ValueError("星神槽升级消耗表长度或首项不符合预期")
    if sorted(STARGOD_POWER_BY_QUALITY) != [1, 2, 3, 4, 5, 6]:
        raise ValueError("星神战力表品质档位不符合预期")
    if STARGOD_MIN_USABLE_QUALITY not in STARGOD_POWER_BY_QUALITY:
        raise ValueError("星神可用最低品质不在战力表档位内")


def stargod_power(quality, level) -> int:
    """星神等级战力：品质/等级缺失或越界时按等级或表长裁剪，未知品质返回 0。"""
    table = STARGOD_POWER_BY_QUALITY.get(int(quality or 0))
    if not table:
        return 0
    idx = max(0, min(len(table), int(level or 1)) - 1)
    return table[idx]


def talent_gold_cost(gift_level) -> int:
    """金币天赋当前等级单次重随消耗；6 级及以上固定 1000 金币。"""
    try:
        lv = int(gift_level or 0)
    except (TypeError, ValueError):
        lv = 0
    if lv >= TALENT_GOLD_LEVEL_BY:
        return TALENT_HIGHER_GIFT_GOLD_COST
    if lv < 0 or lv >= len(TALENT_GOLD_COST_LIST):
        return TALENT_GOLD_COST_LIST[-1]
    return TALENT_GOLD_COST_LIST[lv]


def action_resource_key(action: dict) -> str:
    """返回动作对应的资源键；未知动作或畸形源兽参数直接报错。"""
    if not isinstance(action, dict):
        raise ValueError("培养动作必须是对象")
    op = str(action.get("op") or "")
    if op in SOURCE_OPS:
        args = action.get("args")
        if not isinstance(args, list) or "--source-part" not in args:
            raise ValueError(f"源兽动作缺少 --source-part：{action!r}")
        idx = args.index("--source-part")
        part = args[idx + 1] if idx + 1 < len(args) else None
        if part == "stage":
            return "sourceStage"
        if part == "star":
            return "sourceStar"
        raise ValueError(f"源兽动作 --source-part 非法：{part!r}")
    key = ACTION_RESOURCE_KEYS.get(op)
    if key is None:
        raise ValueError(f"未登记资源权重的培养动作：{op or '<empty>'}")
    return key


def action_resource_weight(action: dict) -> float:
    """返回动作对应的培养资源权重；未登记动作直接报错，禁止静默按 1.0 处理。"""
    return float(RESOURCE_WEIGHTS[action_resource_key(action)])


def action_priority_score(action: dict) -> float:
    """读取加权后的 priorityScore，非法值按 0 处理（仅用于排序/分配预算）。"""
    try:
        score = float(action.get("priorityScore") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, score) if math.isfinite(score) else 0.0


def action_sort_key(action: dict) -> tuple[float]:
    return (-action_priority_score(action),)


def sort_actions(actions: list[dict]) -> list[dict]:
    """按加权 priorityScore 降序稳定排序动作。"""
    return sorted(actions, key=action_sort_key)


FLAG_VALUE_CHOICES = {
    "--type": ("one", "ten", "max"),
    "--source-part": ("star", "stage"),
    "--source-mode": ("step", "max"),
    "--badge-action": ("upgrade", "activate"),
    "--proficient-action": ("select", "upgrade"),
    "--proficient-mode": ("normal", "steady"),
    "--equipment-action": ("equip", "levelup", "absorb", "breakthrough"),
    "--stargod-action": ("upgrade", "equip", "unload", "unlock-space"),
    "--stargod-mode": ("step", "max"),
    "--starwheel-action": ("light", "twinkle", "breakthrough"),
}
INT_VALUE_FLAGS = {"--slot", "--chain", "--equipment-define-id", "--equipment-level",
                   "--proficient-id", "--stargod-define-id", "--stargod-unlock-count"}
ALLOWED_ARG_FLAGS = {
    "levelup": ("--type",),
    "talent": (),
    "stargod": ("--slot", "--stargod-action", "--stargod-mode", "--stargod-define-id",
                "--stargod-unlock-count"),
    "starwheel": ("--chain", "--starwheel-action"),
    "starwheel-breakthrough": ("--starwheel-action",),
    "starwheel-twinkle": ("--starwheel-action", "--starwheel-twinkle-chains"),
    "source": ("--source-part", "--source-mode"),
    "badge": ("--slot", "--badge-action"),
    "proficient": ("--proficient-action", "--proficient-mode", "--proficient-id"),
    "equipment": ("--slot", "--equipment-action", "--equipment-define-id",
                  "--equipment-level", "--equipment-materials"),
}
REQUIRED_ARG_FLAGS = {
    "levelup": ("--type",),
    "stargod": ("--slot",),
    "starwheel-breakthrough": ("--starwheel-action",),
    "starwheel-twinkle": ("--starwheel-action", "--starwheel-twinkle-chains"),
    "source": ("--source-part",),
    "badge": ("--slot", "--badge-action"),
    "proficient": ("--proficient-action",),
    "equipment": ("--slot", "--equipment-action"),
}


def _validate_action_args(action: dict) -> None:
    op = str(action.get("op") or "")
    if "args" not in action:
        if op in REQUIRED_ARG_FLAGS:
            raise ValueError(f"动作 {op} 缺少 args 参数列表")
        return
    args = action.get("args")
    if not isinstance(args, list):
        raise ValueError(f"动作 {op} 的 args 必须是列表：{args!r}")
    if any(not isinstance(x, str) or not x for x in args):
        raise ValueError(f"动作 {op} 的 args 必须是非空字符串列表：{args!r}")
    if len(args) % 2 != 0:
        raise ValueError(f"动作 {op} 的 args 必须是成对的参数与值：{args!r}")
    pairs: dict[str, str] = {}
    for i in range(0, len(args), 2):
        flag, value = args[i], args[i + 1]
        if not flag.startswith("--") or value.startswith("--"):
            raise ValueError(f"动作 {op} 的 args 参数格式非法：{args!r}")
        if flag in pairs:
            raise ValueError(f"动作 {op} 的 args 重复参数：{flag}")
        pairs[flag] = value
    allowed = ALLOWED_ARG_FLAGS.get(op)
    if allowed is not None:
        unknown = [flag for flag in pairs if flag not in allowed]
        if unknown:
            raise ValueError(f"动作 {op} 包含不允许的参数：{unknown[0]}")
    for flag in REQUIRED_ARG_FLAGS.get(op, ()):
        if flag not in pairs:
            raise ValueError(f"动作 {op} 缺少必需参数：{flag}")
    if op == "talent" and pairs:
        raise ValueError(f"动作 talent 不应带参数：{args!r}")
    for flag, value in pairs.items():
        choices = FLAG_VALUE_CHOICES.get(flag)
        if choices is not None and value not in choices:
            raise ValueError(f"动作 {op} 参数 {flag} 值非法：{value!r}")
        if flag in INT_VALUE_FLAGS:
            try:
                parsed = int(value)
            except ValueError as exc:
                raise ValueError(f"动作 {op} 参数 {flag} 必须为整数：{value!r}") from exc
            if parsed < 0:
                raise ValueError(f"动作 {op} 参数 {flag} 不能为负数：{value!r}")
    if op == "equipment":
        equipment_action = pairs.get("--equipment-action")
        if equipment_action == "equip":
            for flag in ("--equipment-define-id", "--equipment-level"):
                if flag not in pairs:
                    raise ValueError(f"动作 equipment equip 缺少必需参数：{flag}")
        elif equipment_action == "absorb" and "--equipment-materials" not in pairs:
            raise ValueError("动作 equipment absorb 缺少必需参数：--equipment-materials")
    if op == "stargod":
        stargod_action = pairs.get("--stargod-action")
        if stargod_action == "equip" and "--stargod-define-id" not in pairs:
            raise ValueError("动作 stargod equip 缺少必需参数：--stargod-define-id")
        if stargod_action == "unlock-space" and "--stargod-unlock-count" not in pairs:
            raise ValueError("动作 stargod unlock-space 缺少必需参数：--stargod-unlock-count")


def validate_action(action: dict) -> None:
    """严格校验单个动作：op/args 已登记，args 结构合法，resourceWeight 与权重表一致，priorityScore 为有限数。"""
    _validate_action_args(action)
    expected = action_resource_weight(action)
    weight = action.get("resourceWeight")
    if not _is_number(weight) or not math.isclose(float(weight), expected, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError(f"动作 {action.get('op')} 的 resourceWeight={weight!r} 与权重表 {expected} 不一致")
    if not _is_number(action.get("priorityScore")):
        raise ValueError(f"动作 {action.get('op')} 的 priorityScore 非有限数值：{action.get('priorityScore')!r}")
    feasible = action.get("feasible")
    if feasible is not None and not isinstance(feasible, bool):
        raise ValueError(f"动作 {action.get('op')} 的 feasible 非布尔值：{feasible!r}")


def validate_objectives(objectives: dict) -> None:
    if not isinstance(objectives, dict) or set(objectives) != set(OBJECTIVE_KEYS):
        raise ValueError(f"objectives 键不符合策略：{sorted(objectives) if isinstance(objectives, dict) else objectives!r}")
    for key in OBJECTIVE_KEYS:
        if not _is_number(objectives.get(key)):
            raise ValueError(f"objectives.{key} 非有限数值：{objectives.get(key)!r}")


def objective_sort_key(record: dict) -> tuple[float, float, float, int]:
    """帕累托目标统一排序键：战力降序、加权缺口降序、原始缺口降序、petId 升序。"""
    objectives = (record or {}).get("objectives")
    validate_objectives(objectives)
    return (
        -float(objectives["current_power"]),
        -float(objectives["subsystem_gap"]),
        -float(objectives["power_gap"]),
        int((record or {}).get("petId") or 0),
    )


def validate_record(record: dict) -> None:
    """严格校验帕累托记录及动作、子系统加权明细的一致性；不一致直接报错。"""
    if not isinstance(record, dict):
        raise ValueError("培养记录必须是对象")
    pet_id = record.get("petId")
    if not isinstance(pet_id, int) or isinstance(pet_id, bool) or pet_id <= 0:
        raise ValueError(f"培养记录 petId 非法：{pet_id!r}")
    objectives = record.get("objectives")
    validate_objectives(objectives)
    actions = record.get("nextActions")
    priority_actions = record.get("priorityActions")
    if not isinstance(actions, list) or not isinstance(priority_actions, list):
        raise ValueError(f"精灵 {pet_id} 缺少 nextActions/priorityActions 列表")
    for action in actions + priority_actions:
        validate_action(action)
    signatures = [json.dumps(action, sort_keys=True, ensure_ascii=False) for action in actions]
    priority_signatures = [json.dumps(action, sort_keys=True, ensure_ascii=False) for action in priority_actions]
    if sorted(signatures) != sorted(priority_signatures):
        raise ValueError(f"精灵 {pet_id} 的 priorityActions 与 nextActions 动作集合不一致")
    expected_order = sorted(priority_actions, key=action_sort_key)
    if [id(a) for a in priority_actions] != [id(a) for a in expected_order]:
        raise ValueError(f"精灵 {pet_id} 的 priorityActions 未按加权 priorityScore 降序")
    details = record.get("details")
    if details is None:
        return
    if not isinstance(details, dict):
        raise ValueError(f"精灵 {pet_id} 的 details 非对象")
    ratios = details.get("subsystemGapRatios")
    weighted = details.get("subsystemGapWeighted")
    expected_subsystems = set(SUBSYSTEM_WEIGHTS)
    if not isinstance(ratios, dict) or set(ratios) != expected_subsystems:
        raise ValueError(f"精灵 {pet_id} 的 subsystemGapRatios 与子系统表不一致")
    if not isinstance(weighted, dict) or set(weighted) != expected_subsystems:
        raise ValueError(f"精灵 {pet_id} 的 subsystemGapWeighted 与子系统表不一致")
    for key, weight in SUBSYSTEM_WEIGHTS.items():
        ratio = ratios.get(key)
        if not _is_number(ratio) or float(ratio) < 0:
            raise ValueError(f"精灵 {pet_id} 的子系统比例非法：{key}={ratio!r}")
        expected_weighted = round(float(ratio) * weight, 4)
        actual_weighted = weighted.get(key)
        if not _is_number(actual_weighted) or not math.isclose(
                float(actual_weighted), expected_weighted, rel_tol=0.0, abs_tol=1e-4):
            raise ValueError(f"精灵 {pet_id} 的 {key} 加权缺口 {actual_weighted!r} != {expected_weighted}")
    total = round(sum(float(weighted[key]) for key in SUBSYSTEM_WEIGHTS), 4)
    if not math.isclose(total, float(objectives["subsystem_gap"]), rel_tol=0.0, abs_tol=1e-4):
        raise ValueError(f"精灵 {pet_id} 的 subsystem_gap={objectives['subsystem_gap']} 与加权明细合计 {total} 不一致")
    if details.get("resourceWeights") != RESOURCE_WEIGHTS:
        raise ValueError(f"精灵 {pet_id} 的 resourceWeights 与策略表不一致")
    if details.get("subsystemWeights") != SUBSYSTEM_WEIGHTS:
        raise ValueError(f"精灵 {pet_id} 的 subsystemWeights 与策略表不一致")


def bottleneck_sort_key(entry: dict) -> tuple[int, float, float, int]:
    """挑战桥接瓶颈统一排序键：严重度升序、加权缺口降序、原始缺口降序、petId 升序。"""
    if not isinstance(entry, dict):
        raise ValueError("瓶颈条目必须是对象")
    severity = entry.get("severity")
    subsystem_gap = entry.get("subsystemGap")
    power_gap = entry.get("powerGap")
    pet_id = entry.get("petId")
    if not isinstance(severity, int) or isinstance(severity, bool):
        raise ValueError(f"瓶颈 severity 非法：{severity!r}")
    if not _is_number(subsystem_gap) or not _is_number(power_gap):
        raise ValueError(f"瓶颈缺口非有限数值：subsystemGap={subsystem_gap!r}, powerGap={power_gap!r}")
    if not isinstance(pet_id, int) or isinstance(pet_id, bool):
        raise ValueError(f"瓶颈 petId 非法：{pet_id!r}")
    return (severity, -float(subsystem_gap), -float(power_gap), pet_id)


def sort_bottlenecks(entries: list[dict]) -> list[dict]:
    return sorted(entries, key=bottleneck_sort_key)


validate_policy()
