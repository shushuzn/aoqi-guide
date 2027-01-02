#!/usr/bin/env python3
"""百变阵加成（阵法属性）定义与读取。

官方 FormationService/active 的 affix 列表（0..9）描述固定写入本模块；
所有效果只作用于己方（side A），不修改敌方数据。
"""

from __future__ import annotations

from typing import Any

AFFIX_OPTIONS: dict[int, dict[str, Any]] = {
    0: {"id": 0, "desc": "无属性加成"},
    1: {"id": 1, "desc": "超物攻+5%", "statMul": {"pa": 1.05}},
    2: {"id": 2, "desc": "超魔攻+5%", "statMul": {"ma": 1.05}},
    3: {"id": 3, "desc": "超物防、超魔防+10%", "statMul": {"pd": 1.10, "md": 1.10}},
    4: {"id": 4, "desc": "暴击率+15%", "chance": {"crit_rate": 0.15}},
    5: {"id": 5, "desc": "防暴率+20%", "chance": {"anti_crit_rate": 0.20}},
    6: {"id": 6, "desc": "命中率+20%，抵抗之力+20",
        "chance": {"hit_rate": 0.20}, "flags": {"抵抗之力": 20}},
    7: {"id": 7, "desc": "闪避率+20%，强化之力+50",
        "chance": {"dodge_rate": 0.20}, "flags": {"强化之力": 50}},
    8: {"id": 8, "desc": "破击率+20%", "chance": {"pierce_rate": 0.20}},
    9: {"id": 9, "desc": "格挡率+20%", "chance": {"block_rate": 0.20}},
}


def normalize_affix_id(value: Any) -> int:
    """把 None/空值归一为 0；其余必须为 0..9 的整数。"""
    if value is None or value == "":
        return 0
    try:
        aid = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"百变阵加成 id 应为 0..9 的整数：{value!r}") from exc
    if aid not in AFFIX_OPTIONS:
        raise ValueError(f"百变阵加成 id 应为 0..9：{value!r}")
    return aid


def get_affix(affix_id: Any) -> dict[str, Any]:
    """返回指定加成的副本；id 校验失败抛 ValueError。"""
    return dict(AFFIX_OPTIONS[normalize_affix_id(affix_id)])


def affix_info(affix_id: Any) -> dict[str, Any]:
    """输出用摘要：只保留 id 与官方描述。"""
    item = get_affix(affix_id)
    return {"id": item["id"], "desc": item["desc"]}
