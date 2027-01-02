#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐梦之途启发式失败后的本地模拟回退入口（只读账号数据，不连接游戏）。

触发条件：auto-challenge 结果 ``stopReason == "battle-lost"``。
流程：
1. 从结果 ``stopContext`` 定位地图/节点/关卡与敌方队伍 id；
2. 优先加载已有本地关卡 ``sim/stages/<stageId>.json``；
3. 缺少本地关卡时，用敌方队伍 JSON（缺失时从失败战报 `or.team[1]` 快照恢复站位）+ 失败场次的服务端战斗日志生成关卡草稿：
   - 敌阵站位/模型 sid 来自敌方队伍配置；
   - 敌方生命、起始气势来自服务端 ``br`` 中的敌方队伍快照；
   - 战斗日志可观测字段用于校准草稿，不臆造未观测的攻防/规则字段；
4. 本地模型/账号面板齐全时调用 ``sim/solve.py --stage-file`` 做本地布阵求解；
   缺模型或缺少账号面板等数据时，在输出中列出缺失项；返回码 3 不是流程终点，缺模型按官方技能原文整段补充建模并导出后再求解，缺面板先刷新面板，草稿不写回仓库。

结果 JSON 只写仓库外；不修改账号，不发送任何游戏写请求。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.newbietraining_fallback import *  # noqa: F401,F403
from aoqi.newbietraining_fallback import (  # noqa: E402,F401
    _MODEL_NAME_INDEX,
    _MODEL_NAME_MAP,
    _REPLAY_GATE,
    _SID_RESOLVER,
    _load_model_json,
    _load_replay_gate,
    _model_battle_start_dealt_bonus,
    _model_battle_start_mods_by_scope,
    _model_name_index,
    _numeric_stat_panel,
    _stage_enemy_stat_add,
    _stage_enemy_taken_mod,
    main,
)

if __name__ == "__main__":
    raise SystemExit(main())
