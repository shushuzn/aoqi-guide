"""逐梦之途常量、命令映射与默认路径。

由 `aoqi.newbie.newbietraining` 兼容导出，供 JS 构造、编队校验与失败回退等子模块共享。
"""
from __future__ import annotations

import os
from typing import Any

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "scripts")

DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-newbietraining.json")
DEFAULT_STRATEGY_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge-strategy.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_TASK_CONFIG = os.path.join(HERE, "data", "newbietraining-tasks.json")
DEFAULT_STAGE_CONFIG = os.path.join(HERE, "data", "newbietraining-stages.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
REWARD_KIND_LABELS = {
    "PetOpen": "开启进化",
    "PetGain": "直接获得",
    "PetGainNewHand": "新手直接获得",
}
ACTIVITY_NAME = "newbietraining"
ACT_ID = 5545
CMD_GET_INFO = "1034_2_0"
CMD_CHANGE_MAP = "1034_2_1"
CMD_MOVE = "1034_2_2"
CMD_CHALLENGE = "1034_2_3"
CMD_CHALLENGE_BOSS = "1034_2_4"
CMD_QUICK_PASS = "1034_2_5"
CMD_OPEN_BOX = "1034_2_6"
CMD_TRY_USE_PASS = "1034_2_7"
CMD_VIDEO = "1034_2_8"
CMD_PASS_NODE_REWARD = "1034_2_20"
CMD_TASK_PRIZE = "1034_2_21"
CMD_FINISH_INTRODUCE_TASK = "1034_2_22"
CMD_OLD_PLAYER_COMPENSATE = "1034_2_23"
COMMANDS = {
    "change-map": CMD_CHANGE_MAP,
    "move": CMD_MOVE,
    "challenge": CMD_CHALLENGE,
    "challenge-boss": CMD_CHALLENGE_BOSS,
    "quick-pass": CMD_QUICK_PASS,
    "open-box": CMD_OPEN_BOX,
    "try-use-pass": CMD_TRY_USE_PASS,
    "video": CMD_VIDEO,
    "pass-reward": CMD_PASS_NODE_REWARD,
    "task-prize": CMD_TASK_PRIZE,
    "finish-introduce": CMD_FINISH_INTRODUCE_TASK,
    "old-player-bonus": CMD_OLD_PLAYER_COMPENSATE,
}
OPS = ["info", "claimable", "claim-tasks", "auto-challenge", "set-formation", "enemy-team", "strategy", *COMMANDS.keys()]
READ_ONLY_OPS = ("info", "claimable", "enemy-team", "strategy")
BATTLE_OPS = ("challenge", "challenge-boss", "try-use-pass")
ERR_MESSAGES = {
    -1: "参数错误",
    -2: "未通过",
    -3: "当前地图ID错误",
    -4: "节点关卡进度错误",
    -5: "任务未通过",
    -6: "BATTLE_FAIL",
    -7: "已领取",
    -8: "UN_SUPPORT",
    -9: "战斗力不达标",
    -10: "非指引任务",
    -11: "TASK_COMPLETE",
}
MAX_FORMATION_ACTIVE_SLOTS = 7


class ConfigError(RuntimeError):
    """参数或配置错误。"""

def map_node_list(raw: Any, map_id: int) -> list[Any]:
    if not isinstance(raw, dict):
        return []
    val = raw.get(f"m{map_id}")
    return list(val) if isinstance(val, list) else []


def map_progress(raw: Any, map_id: int, node_index: int) -> int:
    if not isinstance(raw, dict):
        return 0
    ps = raw.get("ps")
    if not isinstance(ps, list) or node_index < 0 or node_index >= len(ps):
        return 0
    try:
        return int(ps[node_index] or 0)
    except (TypeError, ValueError):
        return 0
