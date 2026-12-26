#!/usr/bin/env python3
"""星神效果接入（只处理实际六维面板之外的确定性效果）。

口径：
- 星神带来的生命/攻防/速度等属性加成，已经体现在账号实际面板（``--panel-file``）里，
  这里 **绝不重复加属性**；
- 目前只模拟确定性的「开局气势」效果：
  * 气吞山河（金星）：1 级 +25，之后每级 +5，封顶 +50；
  * 气贯星河（红星）：1 级 +30，之后每级 +10，封顶 +80。
- 其余星神（暴击/格挡/闪避/命中/破击以及天煞孤星等）不在确定性引擎里硬猜，
  由上层在 profile 文件里保留原始槽位，后续拿到精确数值再逐项接入。
"""
from __future__ import annotations

START_RAGE_CAP = {"气吞山河": 50, "气贯星河": 80}


def start_rage_of_entry(entry: dict) -> int:
    """单颗星神的开局气势加成；未知星神返回 0。"""
    name = str(entry.get("name") or "").strip()
    try:
        level = max(1, int(entry.get("level") or 1))
    except (TypeError, ValueError):
        level = 1
    if name == "气吞山河":
        val = 20 + 5 * level
    elif name == "气贯星河":
        val = 20 + 10 * level
    else:
        return 0
    return max(0, min(START_RAGE_CAP[name], val))


def star_god_start_rage(entries: list[dict] | None) -> int:
    """多颗槽位中取开局气势加成（同类只生效一次，异类取最大）。"""
    if not entries:
        return 0
    vals = [start_rage_of_entry(e) for e in entries if isinstance(e, dict)]
    return max(vals) if vals else 0


def star_god_flags(entries: list[dict] | None) -> dict[str, int]:
    """把星神槽位转成引擎初始 flag。"""
    out: dict[str, int] = {}
    rage = star_god_start_rage(entries)
    if rage:
        out["开局势能"] = rage
    return out
