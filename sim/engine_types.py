# -*- coding: utf-8 -*-
"""战斗基础类型：属性克制表、属性键与 Unit 数据类。"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Optional

ATTR_COUNTERS: dict[str, tuple[str, ...]] = {
    "神草": ("神水",),
    "神水": ("神火",),
    "神火": ("神草", "神灵"),
    "神灵": ("神光", "神暗"),
    "神光": ("神暗", "神幻"),
    "神暗": ("神光", "神幻"),
    "神幻": ("神火", "神灵"),
    "神无极": (),
}


STAT_KEYS = ("life", "pa", "pd", "ma", "md", "speed")


def counter_attr(target_attr: str) -> Optional[str]:
    """能克制 target_attr 的属性；没有可克制属性时返回 None。"""
    for a, cs in ATTR_COUNTERS.items():
        if target_attr in cs:
            return a
    return None


@dataclass
class Unit:
    uid: int
    sid: str
    side: str            # "A" 己阵 / "B" 敌阵
    cell: int            # 0..8，上排左→下排右（row = cell // 3, col = cell % 3）
    name: str
    attr: str
    role: str
    power: int
    st: dict             # life / pa / pd / ma / md / speed（当前值，含光环/战前加成）
    base_life: float = 0.0  # 基础生命值上限（含面板覆盖，不含战斗内 stat_add/stat_mul）
    hp: float = 0.0
    shield: float = 0.0
    alive: bool = True
    # 状态
    stun: int = 0
    confuse: int = 0
    immune: int = 0
    taunt: int = 0
    focus_until: Optional[int] = None
    focus_src: Optional[int] = None
    focus_remove_below: Optional[float] = None
    focus_remove_shield: Optional[float] = None
    stealth_until: int = -1
    silence_until: int = -1
    mods: list = field(default_factory=list)   # [(kind, value, until_round|None)] kind: dealt / taken
    chance: dict = field(default_factory=dict)  # 面板外概率属性：crit_rate/anti_crit_rate/hit_rate/dodge_rate/pierce_rate/block_rate
    hit_mods: list = field(default_factory=list)  # [[kind, value, hits_left]] 按受击次数计数的增减伤
    hit_guards: list = field(default_factory=list)  # [{"reduce": 比例, "hits": 次数, "soul_drain": 降敌魂}] 一次性受击守卫
    # 显式必暴/暴伤提升（持续 1 次完整出手，_take_turn 快照后清空；与 chance 的随机暴击分别结算）
    crit_charge: list = field(default_factory=list)     # 暴击蓄力百分比（100 = 下次完整出手必暴）
    crit_dmg_bonus: list = field(default_factory=list)  # 暴伤提升（小数，0.5 = 暴伤倍率 +50%）
    heal_decay: list = field(default_factory=list)  # [[pct, src_max_hp, times]] [疗愈衰减]：下次回血减少 pct*来源生命上限
    dots: list = field(default_factory=list)   # [{"owner": uid, "ratio": 0.75, "until": round}]
    revives: list = field(default_factory=list)  # [{"pct": 0.45, "times": 3}]
    flags: dict = field(default_factory=dict)
    used: dict = field(default_factory=dict)
    # 通灵
    soul: int = 0
    soul_master: bool = False
    soul_cfg: Optional[dict] = None
    transformed: bool = False
    acted_round: int = -1
    first_death: bool = False
    in_trans_turn: bool = False
    # 共享被动（由 load_models 从官方原文固定条款识别）
    standard_passive: bool = False
    round_start_full_vigour: bool = False
    primary_negative_immune: bool = False
    control_immune: bool = False
    non_direct_immune: bool = False
    immune_unstoppable: bool = False
    untargetable: bool = False   # 神使/契约等不可被选中的伴随单位
    contract_owner_uid: Optional[int] = None  # 契约伴随单位所属召唤师的 uid

    # ---- 派生 ----
    @property
    def max_hp(self) -> float:
        return self.st["life"]

    def hp_frac(self) -> float:
        if not self.alive:
            return 0.0
        return max(0.0, min(1.0, self.hp / max(1.0, self.max_hp)))

    def eff(self) -> float:
        """当前有效生命（血 + 盾）。"""
        return self.hp + self.shield if self.alive else 0.0

    def mod_sum(self, kind: str, rnd: int) -> float:
        s = 0.0
        for k, v, until in self.mods:
            if k == kind and (until is None or rnd <= until):
                s += v
        return s

    def atk(self, use: str) -> float:
        return self.st[use]

    def top_atk(self) -> float:
        return max(self.st["pa"], self.st["ma"])



ERA_RANK = {"星迹": 1, "神运": 2, "灵初": 3}
_ERA_BY_SID: Optional[dict] = None


def _era_map() -> dict:
    global _ERA_BY_SID
    if _ERA_BY_SID is not None:
        return _ERA_BY_SID
    out: dict[str, str] = {}
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "data", "spirits")
    if os.path.isdir(base):
        for fn in os.listdir(base):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(base, fn), "r", encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue
            for item in (data.get("items") or []) if isinstance(data, dict) else []:
                if isinstance(item, dict) and item.get("id") is not None and item.get("era"):
                    out[str(item["id"])] = str(item["era"])
    _ERA_BY_SID = out
    return out


def unit_era(u) -> str:
    spec = getattr(u, "spec", None) or {}
    era = str(spec.get("era") or "").strip()
    if era:
        return era
    era = _era_map().get(str(getattr(u, "sid", "")), "")
    if era:
        return era
    name = str(getattr(u, "name", ""))
    m = re.match(r"^\[([^\]]+)\]", name)
    return m.group(1) if m else ""


def era_at_least_lingchu(u) -> bool:
    era = unit_era(u)
    if era == "灵初":
        return True
    return ERA_RANK.get(era, 0) >= ERA_RANK["灵初"]


def elem_mult(att_attr: str, def_attr: str) -> float:
    """克制倍率：1.5 克制 / 0.5 被克 / 1 平。"""
    if att_attr == "神无极" or def_attr == "神无极":
        return 1.0
    if def_attr in ATTR_COUNTERS.get(att_attr, ()):
        return 1.5
    if att_attr in ATTR_COUNTERS.get(def_attr, ()):
        return 0.5
    return 1.0
