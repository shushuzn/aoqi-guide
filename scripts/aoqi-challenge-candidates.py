#!/usr/bin/env python3
"""基于账号拥有精灵，对可获取精灵做只读收益排序（挑战 / 挑战进化 / 活动进化 / 直接领取）。

数据来源（全部本地只读）：
- 账号培养快照（默认仓库外 ../aoqi-cultivation-state.json）：已拥有精灵、战力；
- H5 图鉴字典缓存（.spirits-cache/pet-dict.json）：获得方式文字 birth 与入口按钮 send；
  按 birth 区分 `direct_challenge`（直接挑战）、`evolution_challenge`（挑战进化）、
  `event_evolution`（活动进化）、`direct_claim`（可直接领取/参与领取）四类；
- 图鉴归档 docs/data/spirits/*.json：时代 / 职业 / 属性 / 图鉴战力；
- docs/data/modeled-sids.json 与 sim/stages/*.json：本地模型和关卡建模情况。

排序口径（透明可复算，不代表官方强度结论）：
- benefitScore（收益）= 35% 时代 + 25% 图鉴战力 + 25% 职业缺口 + 15% 属性覆盖；
  - 时代：灵初 100，神运 65；默认只筛这两个时代；
  - 图鉴战力：相对账号当前最高战力归一；
  - 职业缺口：账号同职业数量越少、相对同职业最高战力越高，得分越高；
  - 属性覆盖：账号同属性越少得分越高；
- readinessScore（可执行性）= 70% 本地关卡建模 + 30% 入口识别；
- priorityScore = 75% benefitScore + 25% readinessScore。
- 职业/属性缺口默认只统计灵初/神运已拥有精灵（`--stats-scope modern`），`--stats-scope all` 改为统计全部拥有；战力基准仍取账号最高战力。

默认按 priorityScore 排序；传 `--sort benefit` 可改按 benefitScore 排序，`--challenges-only`
只看直接挑战与挑战进化。每个候选附带 nextAction / nextActionHint，结果顶层附 recommendation，
明确下一步是可本地确认、补关卡模型、补前置/核入口还是走直接领取核验。进化类候选按官方
`pet-evo-config.json` 输出 prereqKnown / prereqNames / prereqRaces / prereqMet / prereqMissing，
并用名称与 raceId 双匹配拥有清单；同时递归展开多步前置链（prereqChain / firstMissing /
chainTruncated），标记每个节点的获取状态，前置未满足时 nextAction=get_prerequisite 并降权。

注意：本脚本只做本地只读评估，不验证活动入口当前是否在线，也不发送挑战请求。
即使排第一，也只有 canLocalConfirm=true 且属于挑战类（direct_challenge / evolution_challenge）
的候选才可继续走 solve/confirm；入口是否仍开放、活动进化的具体规则与领取条件需在已登录游戏页面只读核对。
`direct_claim` 候选可用 `scripts/aoqi-claim-check.py` 调用活动只读 getInfo 协议核验真实领取状态。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.challenge_candidates import *  # noqa: F401,F403
from aoqi.challenge_candidates import main

if __name__ == "__main__":
    raise SystemExit(main())
