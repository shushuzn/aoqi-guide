"""奥奇传说（灵初时代）固定种子概率战斗规则引擎 v0。

设计目标：**每只精灵单独一份模型**（``sim/models/<sid>.json``）——整段技能原文逐只手工翻译成
可执行规则，
给布阵求解器（``sim/solve.py``）提供可重复的对战模拟，从而让程序算出
「这一关怎么摆才能赢」。

模型边界（看结论前请先看这几条假设）：

* 伤害 = 倍率 × (攻 − 防) + 5% 攻，再乘 克制(1.5 / 1 / 0.5) × (1 + 伤害提升) × (1 − 受伤降低)
  —— 俗称「奥奇伤害公式」，倍率、加成、减伤均为叠乘；见 sources.md 的两条 B 站数值帖。
* **概率属性按固定种子掷骰**：面板外的暴击/防暴/命中/闪避/破击/格挡从 ``chance`` 读取，
  每场战斗用传入的整数种子初始化独立 RNG（同种子同布阵可复现）；未配置概率属性时不产生随机效果。
* 气势：第 1 大回合普攻，第 2 大回合起每大回合超杀（对应「大回合开始时恢复满气势，第 1 大回合除外」）。
* 出手顺序：默认 `all` 模式为每大回合场内所有存活单位按站位顺序各行动 1 次；关卡 `rule.turn_mode: "cycle"` 为显式可选的轮转模式（按站位轮转，每回合双方各 1 个主行动单位，额外出手/连携/通灵仍在该回合内立即结算；`rule.cycle_first_side` 为 `"A"` 默认或 `"B"`）；服务端 `pr` 是跨大回合累计主行动序号、`csn` 才是大回合号，回退校准不再按 `pr` 推断 cycle。
* 通灵：按通灵技写的魂来源累计，满魂即通灵（被 [命运渺远] 压制时不通灵）；存活时通灵给 30% 生命上限灵盾并立刻出手 1 次，阵亡满魂则改为恢复 20% 生命值并立刻出手。
* 目标：默认「血最少优先」（斩杀），可换 policy（threat / soul / column；column 按服务端日志口径优先同列最前、同列无目标随机）。
* 每只精灵只翻译**写死的数值与状态**；模型技能原文里的概率类条件与需要临场选人的效果
  （契约召唤、幻梦成真、星月同辉等）逐条记在模型文件的 ``notes`` 里，不自动生成。
  养成来源的面板外概率属性走 ``chance``，按固定种子掷骰。
"""

from __future__ import annotations

import copy
import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from affix import get_affix
from stargod import star_god_effects

# ---------------------------------------------------------------------------
# 属性克制（与 docs/data.js 的 affinity.counters 同源；神无极不克不被克）
# ---------------------------------------------------------------------------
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

# 「龙尊精灵」= 年费/龙尊系精灵；模型可显式写 "dragon_lord": true，否则按名称识别
DRAGON_LORD_NAME_HINTS = ("龙尊", "奈非利塔", "我自不休", "我自不动", "薄伽丘", "夏因", "敖九", "阿波尼德")

# 来源时代判定：[禁忌领域] 等词条只对「灵初及以上」战斗效果生效。
# 优先读取模型显式 era，其次按 sid 读取 docs/data/spirits 图鉴 era，最后回退名称前缀。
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


def counter_attr(target_attr: str) -> Optional[str]:
    """能克制 target_attr 的属性；没有可克制属性时返回 None。"""
    for a, cs in ATTR_COUNTERS.items():
        if target_attr in cs:
            return a
    return None


def elem_mult(att_attr: str, def_attr: str) -> float:
    """克制倍率：1.5 克制 / 0.5 被克 / 1 平。"""
    if att_attr == "神无极" or def_attr == "神无极":
        return 1.0
    if def_attr in ATTR_COUNTERS.get(att_attr, ()):
        return 1.5
    if att_attr in ATTR_COUNTERS.get(def_attr, ()):
        return 0.5
    return 1.0


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def sim_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _passive_flags_from_skills(skills: list) -> dict:
    """从官方技能原文识别共享的「灵初被动 / 标准被动」标记。

    只识别原文中固定的被动条款（不抽取任何数值、不做自动翻译）：
    - `拥有[灵初被动]` 按官方释义展开为完整标准被动；
    - 完整展开句「免疫初级负面效果、控制技，受到的非直接伤害降为0」；
    - 旧式/特殊被动分别保留「免疫初级负面」「免疫控制技」「非直接伤害降为0」「免疫无法行动」标记。
    注意：灵初负面（[灵力枷锁]/[灵力迷惑]/[超杀封印]/[受伤提升]/[强化消除]等）、
    高级负面（[崩甲]）与毁灭伤害（true_damage / 持续毁灭伤害 dot）不在标准被动免疫范围内。
    """
    text = "\n".join(str(sk.get("effect") or "") for sk in skills or [])
    implicit = "拥有[灵初被动]" in text
    full_clause = "免疫初级负面效果、控制技，受到的非直接伤害降为0" in text
    recover_vigour = any(
        key in text for key in (
            "大回合开始时自身恢复满气势",
            "大回合开始时恢复满气势",
            "大回合开始恢复满气势",
        )
    )
    return {
        "standard_passive": bool(implicit or full_clause),
        "round_start_full_vigour": bool(recover_vigour),
        "primary_negative_immune": bool(implicit or "免疫初级负面效果" in text),
        "control_immune": bool(implicit or "免疫控制技" in text
                               or "免疫初级负面效果、控制技" in text),
        "non_direct_immune": bool(implicit or "受到的非直接伤害降为0" in text),
        "immune_unstoppable": ("免疫无法行动效果" in text
                               or "免疫无法行动" in text
                               or "免疫控制技、无法行动效果" in text),
        "dragon_lord_awakening": ("龙尊觉醒" in text
                                  or "极限战力最高的2位获得[龙尊权能]" in text),
    }


def load_models() -> dict:
    """读 sim/models/ 下「每只精灵一份」的模型文件，合成引擎用的 rules 结构。

    每只精灵一个文件（sim/models/<sid>.json），内含整段技能原文 + 逐只人工翻译的可执行模型；
    不再有自动翻译或批量规则包。标准被动标记从原文固定条款识别，写入 spec 的 passive_flags 字段。
    """
    d = os.path.join(sim_dir(), "models")
    spirits: dict = {}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        m = load_json(os.path.join(d, fn))
        sid = str(m.get("sid") or fn[:-5])
        spec = dict(m)
        spec["passive_flags"] = _passive_flags_from_skills(m.get("skills") or [])
        spec.pop("skills", None)      # 原文留作对照，不进引擎
        spec.pop("sid", None)
        spec["_model_sid"] = sid
        spirits[sid] = spec
    return {"schema": "aoqi-sim-models/1", "spirits": spirits}


def load_rules(name: str | None = None) -> dict:
    """兼容旧调用名：现在统一读 sim/models/（一只精灵一份）。"""
    return load_models()


def load_stage(name: str = "wen1") -> dict:
    return load_json(os.path.join(sim_dir(), "stages", f"{name}.json"))


# ---------------------------------------------------------------------------
# 单位
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# 战斗
# ---------------------------------------------------------------------------
class Battle:
    """一场固定种子概率对战。

    own / enemy: [(cell, sid), ...]
    """

    def __init__(self, rules: dict, stage: dict, own, enemy,
                 policy: str = "kill", max_rounds: int = 20,
                 attr_override: Optional[dict] = None, verbose: bool = False,
                 seed: int = 1, stop_on_assumption: bool = False,
                 deadline: float | None = None):
        self.rules = rules
        self.stage = stage
        rule = stage.get("rule") if isinstance(stage.get("rule"), dict) else {}
        self.turn_mode = str(rule.get("turn_mode") or stage.get("turn_mode") or "all")
        if self.turn_mode not in ("all", "cycle"):
            raise ValueError(f"未知 turn_mode: {self.turn_mode!r}")
        self.cycle_first_side = str(
            rule.get("cycle_first_side") or stage.get("cycle_first_side") or "A").upper()
        if self.cycle_first_side not in ("A", "B"):
            raise ValueError(f"未知 cycle_first_side: {self.cycle_first_side!r}")
        self.policy = policy
        self.max_rounds = max_rounds
        self.verbose = verbose
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.chance_rolls = {"crit": [0, 0], "dodge": [0, 0], "block": [0, 0]}
        self.round = 0
        self.logs: list[str] = []
        self.action_trace: list[dict] = []
        self.units: list[Unit] = []
        self.attr_override = attr_override or {}
        self._uid = 0

        for side, lineup in (("A", own), ("B", enemy)):
            for cell, sid in sorted(lineup):
                self.units.append(self._make_unit(side, cell, sid))
        self.by_side = {
            "A": [u for u in self.units if u.side == "A"],
            "B": [u for u in self.units if u.side == "B"],
        }
        # 契约兽是正常上阵单位：保持可选中、进入常规行动队列，不额外跟随拥有者出手；
        # 拥有者阵亡时契约兽随主人阵亡（服务端战报：契约兽计入 seqa 主行动队列，
        # 可被敌方技能命中，主人阵亡时同时 ahp=0）。
        self.contracts_by_owner: dict = {}
        self.contract_uids: set[int] = set()
        for side, contracts_key, sid_key in (("A", "own_contracts", "contract"),
                                             ("B", "enemy_contracts", "sid")):
            for spec in (self.stage.get(contracts_key) or []):
                csid = str(spec.get(sid_key, ""))
                osid = str(spec.get("owner", ""))
                if csid and osid:
                    cu = next((x for x in self.by_side[side] if x.sid == csid), None)
                    if cu is not None:
                        owner = next((x for x in self.by_side[side] if x.sid == osid), None)
                        cu.contract_owner_uid = owner.uid if owner is not None else None
                        self.contract_uids.add(cu.uid)
                        self.contracts_by_owner.setdefault(osid, []).append(cu)
        # 己方契约兽生命倍率只按关卡显式配置生效（lifeMult/life_mult，缺省 1.0）。
        # 不能把所有契约兽默认 ×1.3：战报中不同契约兽口径不同，泛化倍率会造成进场 maxHp 虚高。
        for spec in (self.stage.get("own_contracts") or []):
            csid = str(spec.get("contract", ""))
            if not csid:
                continue
            raw_mult = spec.get("lifeMult", spec.get("life_mult", 1.0))
            try:
                mult = float(raw_mult)
            except (TypeError, ValueError):
                mult = 1.0
            if mult <= 0 or abs(mult - 1.0) < 1e-9:
                continue
            for cu in self.by_side["A"]:
                if cu.sid == csid:
                    cu.st["life"] = cu.st["life"] * mult
                    cu.base_life = cu.st["life"]
                    cu.hp = cu.st["life"]
        for side, skey in (("A", "own_flags"), ("B", "enemy_flags")):
            for u in self.by_side[side]:
                spec = (stage.get(skey) or {}).get(u.sid) or {}
                if isinstance(spec, list):
                    spec = {f: 1 for f in spec}
                for fname, fv in spec.items():
                    u.flags[fname] = int(fv)
        # 星神：开局气势/概率属性按官方等级表接入；己方六维已在面板里，不重复加属性。
        # 灵初 2.0 口径：增加命中率的星神同时等额增加[抵抗之力]，增加闪避率的星神等额增加[强化之力]。
        derived_flags: dict[str, dict[str, int]] = {}
        for u in self.by_side["A"]:
            entries = (stage.get("own_stargod") or {}).get(u.sid)
            if entries:
                sg = star_god_effects(entries)
                for fname, fv in (sg.get("flags") or {}).items():
                    u.flags[fname] = max(int(u.flags.get(fname, 0)), int(fv))
                for k, v in (sg.get("chance") or {}).items():
                    u.chance[k] = round(float(u.chance.get(k, 0.0)) + float(v), 6)
                sg_flags = derived_flags.setdefault(u.sid, {})
                if sg["chance"].get("hit_rate"):
                    sg_flags["抵抗之力"] = int(round(float(sg["chance"]["hit_rate"]) * 100))
                if sg["chance"].get("dodge_rate"):
                    sg_flags["强化之力"] = int(round(float(sg["chance"]["dodge_rate"]) * 100))
        # 敌方属性只来自关卡面板（含战斗日志推断并写入的字段）；未采集字段保留模型基础值，
        # 不再按官方推荐/满配模板叠加任何星神、星轨、元魂属性率或固定属性。
        enemy_panel = stage.get("enemy_panel") if isinstance(stage.get("enemy_panel"), dict) else {}
        enemy_chance = stage.get("enemy_chance") if isinstance(stage.get("enemy_chance"), dict) else {}
        enemy_inference = stage.get("enemy_inference") if isinstance(stage.get("enemy_inference"), dict) else {}
        infer_units = enemy_inference.get("units") if isinstance(enemy_inference.get("units"), dict) else {}
        self.enemy_build = {}
        for u in self.by_side["B"]:
            panel_fields = sorted(k for k in (enemy_panel.get(u.sid) or {}) if k in u.st)
            chance_spec = enemy_chance.get(u.sid) if isinstance(enemy_chance.get(u.sid), dict) else {}
            for k, v in chance_spec.items():
                try:
                    u.chance[str(k)] = round(float(u.chance.get(str(k), 0.0)) + float(v), 6)
                except (TypeError, ValueError):
                    continue
            info = infer_units.get(u.sid) if isinstance(infer_units.get(u.sid), dict) else {}
            self.enemy_build[u.sid] = {
                "status": info.get("status") or ("observed_panel" if (panel_fields or chance_spec) else "model_base"),
                "source": info.get("source") or ("stage.enemy_panel" if panel_fields else "model_stat"),
                "panel_fields": panel_fields,
                "chance_fields": sorted(chance_spec),
                "unmodeled": list(info.get("unmodeled") or []),
            }
        # 其他养成的非面板战斗效果；只改增减伤/概率配置，不改六维
        for u in self.by_side["A"]:
            eff = (stage.get("own_effects") or {}).get(u.sid) or {}
            for item in eff.get("mods") or []:
                if isinstance(item, (list, tuple)) and len(item) == 2 and item[0] in ("dealt", "taken"):
                    u.mods.append((str(item[0]), float(item[1]), None))
            # 星轨选中星迹 + 元魂等阶的面板外概率属性（来自 effects.json.chance），
            # 由 Battle.rng 按固定种子在命中/暴击/格挡时掷骰。
            for k, v in (eff.get("chance") or {}).items():
                try:
                    u.chance[str(k)] = round(float(u.chance.get(str(k), 0.0)) + float(v), 6)
                except (TypeError, ValueError):
                    continue
            # 星轨/元魂等养成档案中已明示的[抵抗之力]/[强化之力]（非由 chance 反推，避免重复计算）。
            flag_add = dict(derived_flags.get(u.sid) or {})
            for fname, fv in (eff.get("flags") or {}).items():
                if fname in ("抵抗之力", "强化之力"):
                    try:
                        flag_add[fname] = flag_add.get(fname, 0) + int(fv)
                    except (TypeError, ValueError):
                        continue
            for fname, fv in flag_add.items():
                if fv:
                    u.flags[fname] = max(int(u.flags.get(fname, 0)), int(fv))
        # 百变阵加成（阵法属性）：只作用于己方 A 侧，面板/星神/养成效果之后叠加。
        affix = get_affix(stage.get("own_affix"))
        self.own_affix = int(affix["id"])
        if self.own_affix:
            for u in self.by_side["A"]:
                for stat, mult in (affix.get("statMul") or {}).items():
                    if stat in u.st:
                        u.st[stat] = float(u.st[stat]) * float(mult)
                for key, value in (affix.get("chance") or {}).items():
                    u.chance[key] = round(float(u.chance.get(key, 0.0)) + float(value), 6)
                for fname, value in (affix.get("flags") or {}).items():
                    u.flags[fname] = int(u.flags.get(fname, 0)) + int(value)
        # 服务端战斗日志观测到的进场实际气势（优先于星神/flag 近似，按需只在关卡草稿/校准中写入）
        for side, key in (("A", "own_initial_vigour"), ("B", "enemy_initial_vigour")):
            vmap = stage.get(key) if isinstance(stage.get(key), dict) else {}
            for u in self.by_side[side]:
                val = vmap.get(u.sid)
                if val is None:
                    continue
                try:
                    u.flags["初始气势"] = max(0, int(float(val)))
                except (TypeError, ValueError):
                    continue
        self._stage_rule_applied = False
        self._lczl_rule = None
        self._lczl_reduction_released = False
        self.counter_pool = {"A": 0.0, "B": 0.0}   # 属性克制的攻击伤害累计（% 倍率）
        self.link_gained = {"A": 0, "B": 0}        # [连携] 每大回合全阵最多合计获得 4 次
        self._link_depth = 0
        self.pending_revives: list = []              # [uid, pct, round] 延迟复活（[时光回溯]）
        self.pending_heals: list = []                # [src_uid, tgt_uid, pct, round, use_base] 下回合开始按来源/自身基础生命上限恢复（[复生]）
        self.pending_heals_flat: list = []           # [src_uid, tgt_uid, amount, round] 下回合开始恢复固定值（[生命补给·N]）
        # [禁忌领域]：side -> 领域生效到的最后大回合（含该回合）；[圣像现世]：side -> 待附身来源队列
        self.taboo_until: dict = {}
        self.taboo_accum: dict = {}                  # side -> {"soul": 扭转魂点数, "value": 扭转毁灭/生命/灵盾合计}
        self.pending_holy_avatar: dict = {"A": [], "B": []}
        self.holy_avatar_counts: dict = {"A": 0, "B": 0}  # 各侧化身为无面圣像的次数
        self._trans_counts: dict = {}
        self._transmigrate_ctx: bool = False
        self.act_count = {"A": 0, "B": 0}            # 两侧累计出手次数（含连击/连携/通灵出手）
        self.immune_pool = {"A": 0.0, "B": 0.0}      # 因免疫而挡下的攻击倍率累计（%），满 600 触发一次
        self.soul_immune_pool = {"A": 0.0, "B": 0.0}  # 通灵师 immune_pool 配置的独立免疫累计（%）
        # 万化唯心挑战模式：[精英狩猎] + [心象]
        self.wanhua = ("心象" in (stage.get("modes") or [])
                       or "精英狩猎" in (stage.get("modes") or []))
        self.heart = 0
        # 搜索平台的平滑信号：按阵营累计「实际造成的伤害」（含被灵盾吸收的部分）。
        # 万化唯心里的敌阵灵盾会把 b_hp_frac 顶回 1.0，仅靠血量占比无法区分「零输出」和「打掉几百万」。
        self.damage_dealt = {"A": 0.0, "B": 0.0}
        self._wanhua_link_round = 0
        self._hero_aura_applied = {"A": False, "B": False}
        self.turn_cursor = {"A": 0, "B": 0}
        # 实际出手时使用到 ``model_assumptions``（占位倍率等）的单位记录；
        # confirm 会将其升级为模型缺口，避免静默用占位倍率确认通过。
        self.assumption_uses: list = []
        self.stop_on_assumption = bool(stop_on_assumption)
        self._stopped_on_assumption = False
        self.deadline = float(deadline) if deadline else None
        self.deadline_exceeded = False
        self.elite = next((u for u in self.by_side["B"]
                           if u.flags.get("精英", 0) > 0), None)

    def _deadline_hit(self) -> bool:
        """墙钟时限在回合/主行动及出手内部连携/额外出手边界检查，超时后标记中止。"""
        if self.deadline_exceeded:
            return True
        if self.deadline is not None and time.time() >= self.deadline:
            self.deadline_exceeded = True
            return True
        return False

    # ---------------- 构建 ----------------
    def _make_unit(self, side: str, cell: int, sid: str) -> Unit:
        spec = self.rules["spirits"][sid]
        if spec.get("transform_only"):
            raise ValueError(f"模型 {sid} 是变身模板，不能直接上阵")
        st = {k: float(spec["stats"][k]) for k in STAT_KEYS}
        # 面板覆盖（截图读到的 生命 / 速度）
        panel = None
        if side == "B":
            panel = (self.stage.get("enemy_panel") or {}).get(sid)
        else:
            panel = (self.stage.get("own_panel") or {}).get(sid)
        if panel:
            for k, v in panel.items():
                if k in st:
                    st[k] = float(v)
        # 关卡专属的面板倍率（如职业特训只对己方某职业生效的生命/属性倍率），
        # 在面板覆盖后、battle_start 团队光环前生效；只写关卡草稿，不写模型。
        if side == "A":
            mults = (self.stage.get("own_panel_mult") or {}).get(sid)
            if isinstance(mults, dict):
                for k, m in mults.items():
                    if k in st:
                        st[k] = st[k] * float(m)
        else:
            # 敏感性测试/关卡倍率：只对外推敌方属性，不改模型基础值。
            mults = (self.stage.get("enemy_panel_mult") or {}).get(sid)
            if isinstance(mults, dict):
                for k, m in mults.items():
                    if k in st:
                        st[k] = st[k] * float(m)
            # 致死伤害只能反推出攻击力下界；显式覆盖 min_pa/min_ma，避免模型低估必杀伤害。
            mults = mults if isinstance(mults, dict) else {}
            for k in ("pa", "ma"):
                try:
                    lb = float((panel or {}).get(f"min_{k}"))
                except (TypeError, ValueError):
                    continue
                lb *= float(mults.get(k, 1.0) or 1.0)
                if lb > st[k]:
                    st[k] = lb
        attr = self.attr_override.get((side, sid), spec["attr"])
        pf = spec.get("passive_flags") or {}
        u = Unit(
            uid=self._uid, sid=sid, side=side, cell=cell, name=spec["name"],
            attr=attr, role=spec["role"], power=spec.get("power", 0), st=st,
            standard_passive=bool(pf.get("standard_passive")),
            round_start_full_vigour=bool(pf.get("round_start_full_vigour")),
            primary_negative_immune=bool(pf.get("primary_negative_immune")),
            control_immune=bool(pf.get("control_immune")),
            non_direct_immune=bool(pf.get("non_direct_immune")),
            immune_unstoppable=bool(pf.get("immune_unstoppable")),
        )
        _cp = float(spec.get("curse_power", 0) or 0)
        if _cp > 0:
            u.flags["咒缚之力"] = _cp
        self._uid += 1
        u.base_life = u.st["life"]
        u.hp = u.st["life"]
        if "通灵" in spec["role"] and spec.get("soul"):
            u.soul_master = True
            u.soul_cfg = spec["soul"]
        for rv in spec.get("revives", []):
            u.revives.append(dict(rv))
        u.spec = spec  # type: ignore[attr-defined]
        return u

    # ---------------- 工具 ----------------
    def _log(self, msg: str) -> None:
        self.logs.append(msg)
        if self.verbose:
            print(msg)

    def _record_damage(self, side: str, dmg: float) -> None:
        if dmg > 0:
            self.damage_dealt[side] += dmg

    def foes(self, u: Unit) -> list[Unit]:
        return [x for x in self.units if x.side != u.side and x.alive]

    def allies(self, u: Unit) -> list[Unit]:
        return [x for x in self.units if x.side == u.side and x.alive]

    def _soul_master(self, side: str) -> Optional[Unit]:
        for u in self.by_side[side]:
            if u.soul_master:
                return u
        return None

    def _row_fronts(self, side: str) -> list[Unit]:
        """某侧各横排首位（己方 A 前排为每行最右格，敌方 B 前排为每行最左格）。"""
        out = []
        for r in range(3):
            row = [u for u in self.by_side[side] if u.alive and u.cell // 3 == r]
            if row:
                out.append(max(row, key=lambda x: x.cell) if side == "A"
                           else min(row, key=lambda x: x.cell))
        return out

    # ---------------- [禁忌领域] / [圣像现世] ----------------
    def _taboo_active(self, side: str) -> bool:
        return int(self.taboo_until.get(side, 0)) >= self.round

    def _taboo_owner(self) -> Optional[str]:
        """当前唯一生效[禁忌领域]的一侧；双方同时持有则互相抵消不扭转。"""
        a, b = self._taboo_active("A"), self._taboo_active("B")
        if a and not b:
            return "A"
        if b and not a:
            return "B"
        return None

    def _row_front_unit(self, side: str, row: int) -> Optional[Unit]:
        cand = [u for u in self.by_side[side] if u.alive and u.cell // 3 == row]
        if not cand:
            return None
        return max(cand, key=lambda x: x.cell) if side == "A" else min(cand, key=lambda x: x.cell)

    def _taboo_accum_add(self, owner: str, key: str, amount: float) -> None:
        if amount <= 0:
            return
        acc = self.taboo_accum.setdefault(owner, {"soul": 0, "value": 0.0})
        if key == "soul":
            acc["soul"] = int(acc.get("soul", 0)) + int(amount)
        else:
            acc["value"] = float(acc.get("value", 0.0)) + float(amount)

    def _taboo_check_removal(self) -> None:
        """双方完整回合结束后，按累计扭转点数提前移除[禁忌领域]。"""
        for side in ("A", "B"):
            if not self._taboo_active(side):
                continue
            acc = self.taboo_accum.get(side) or {"soul": 0, "value": 0.0}
            if int(acc.get("soul", 0)) >= 16 or float(acc.get("value", 0.0)) >= 16_000_000:
                self.taboo_until.pop(side, None)
                self.taboo_accum.pop(side, None)
                self._log(f"R{self.round} {side} 方[禁忌领域]达到累计阈值（魂{int(acc.get('soul', 0))} / 值{float(acc.get('value', 0.0)):,.0f}），移除")

    def _taboo_redirect_targets(self, targets: list[Unit], source: Optional[Unit] = None) -> list[Unit]:
        """敌阵获得灵盾/恢复生命时，将目标改为领域持有侧同横排首位（保留多目标各自映射）。

        source 为产生该战斗效果的单位；词条限定仅对灵初及以上来源的战斗效果生效。
        """
        owner = self._taboo_owner()
        if not owner or self._transmigrate_ctx:
            return targets
        if source is not None and not era_at_least_lingchu(source):
            return targets
        out = []
        for t in targets:
            if t.side == owner:
                mapped = t
            else:
                mapped = self._row_front_unit(owner, t.cell // 3)
                if mapped is None:
                    continue
            out.append(mapped)
        if out != targets:
            self._log(f"R{self.round} [禁忌领域]扭转目标：{[t.name for t in targets]} → {[t.name for t in out]}")
        return out

    def _taboo_true_damage_target(self, t: Unit, source: Optional[Unit] = None) -> Optional[Unit]:
        """己阵受到毁灭伤害时改打敌阵同横排首位存活精灵（无可改目标则仍打原目标）。

        source 为造成该毁灭伤害的单位；词条限定仅对灵初及以上来源的战斗效果生效。
        """
        owner = self._taboo_owner()
        if not owner or t.side != owner:
            return t
        if source is not None and not era_at_least_lingchu(source):
            return t
        foe_side = "B" if owner == "A" else "A"
        f = self._row_front_unit(foe_side, t.cell // 3)
        if f is None:
            return t
        self._log(f"R{self.round} [禁忌领域]毁灭伤害转移：{t.name} → {f.name}")
        return f

    def _wanhua_add_heart(self, n: int) -> None:
        """万化唯心：累计[心象]，每满 3 点触发一次敌阵横排首位灵盾与随机1只连携/回气。"""
        if not self.wanhua:
            return
        self.heart += int(n)
        self._log(f"R{self.round} 敌阵[心象] +{n} → {self.heart}")
        while self.heart >= 3:
            self.heart -= 3
            fronts = self._row_fronts("B")
            for f in fronts:
                f.shield += f.max_hp
                self._log(f"R{self.round} 心象触发：{f.name}[{f.side}] 获得 100% 生命上限灵盾")
            alive = [u for u in self.by_side["B"] if u.alive]
            if alive:
                # 随机 1 只的确定性代理：存活敌阵中双攻最高者（同值取 cell 小者）
                t = max(alive, key=lambda x: (x.top_atk(), -x.cell))
                if self.link_gained["B"] < 4:
                    self.link_gained["B"] += 1
                    t.used["_links"] = t.used.get("_links", 0) + 1
                t.flags["回气储备"] = t.flags.get("回气储备", 0) + 1
                self._log(f"R{self.round} 心象触发：{t.name}[{t.side}] 获得[连携]+[回气储备]")

    # ---------------- 条件 / 效果 ----------------
    def _cond_ok(self, cond: Optional[dict], unit: Unit, ctx: dict) -> bool:
        if not cond:
            return True
        if "round_le" in cond and self.round > cond["round_le"]:
            return False
        if "round_ge" in cond and self.round < cond["round_ge"]:
            return False
        if "round_eq" in cond and self.round != int(cond["round_eq"]):
            return False
        if "has_shield" in cond and (unit.shield > 0) != cond["has_shield"]:
            return False
        if "alive" in cond and unit.alive != cond["alive"]:
            return False
        if "mult_gte" in cond and ctx.get("mult", 0.0) < cond["mult_gte"]:
            return False
        if "mult_le" in cond and ctx.get("mult", 0.0) > cond["mult_le"]:
            return False
        if "crit" in cond and bool(ctx.get("crit")) != bool(cond["crit"]):
            return False
        if "any_transmigrate_round_eq" in cond:
            if int(self._trans_counts.get(self.round, 0)) != int(cond["any_transmigrate_round_eq"]):
                return False
        if "any_transmigrate_round_gte" in cond:
            if int(self._trans_counts.get(self.round, 0)) < int(cond["any_transmigrate_round_gte"]):
                return False
        if "hp_below" in cond and unit.hp > unit.max_hp * cond["hp_below"]:
            return False
        if "flag_unset" in cond and unit.flags.get(cond["flag_unset"]):
            return False
        if "target_flag_unset" in cond:
            t = ctx.get("target")
            if t is None or t.flags.get(cond["target_flag_unset"], 0) > 0:
                return False
        if "flag_pos" in cond and unit.flags.get(cond["flag_pos"], 0) <= 0:
            return False
        if "eff_gte_base_pct" in cond:
            # 当前生命值 + 灵盾值 ≥ 基础生命值上限 × pct
            if unit.hp + unit.shield + 1e-6 < unit.base_life * float(cond["eff_gte_base_pct"]):
                return False
        if "eff_lt_base_pct" in cond:
            if unit.hp + unit.shield + 1e-6 >= unit.base_life * float(cond["eff_lt_base_pct"]):
                return False
        if "actor_not_self" in cond:
            actor = ctx.get("actor")
            if actor is None or actor.uid == unit.uid:
                return False
        if "actor_flag_pos" in cond:
            actor = ctx.get("actor")
            if actor is None or actor.flags.get(cond["actor_flag_pos"], 0) <= 0:
                return False
        if "actor_role_in" in cond:
            actor = ctx.get("actor")
            roles = cond["actor_role_in"]
            roles = [roles] if isinstance(roles, str) else list(roles)
            if actor is None or not any(r in actor.role for r in roles):
                return False
        if "actor_flag_pos" in cond:
            actor = ctx.get("actor")
            if actor is None or actor.flags.get(cond["actor_flag_pos"], 0) <= 0:
                return False
        if "defender_flag_pos" in cond:
            d = ctx.get("defender")
            if d is None or d.flags.get(cond["defender_flag_pos"], 0) <= 0:
                return False
        if "attacker_flag_pos" in cond:
            att = ctx.get("attacker")
            if att is None or att.flags.get(cond["attacker_flag_pos"], 0) <= 0:
                return False
        if "attacker_flag" in cond:
            att = ctx.get("attacker")
            if att is None or att.flags.get(cond["attacker_flag"], 0) <= 0:
                return False
        if "stage_mode" in cond:
            if cond["stage_mode"] not in (self.stage.get("modes") or []):
                return False
        if "target_flag_pos" in cond:
            t = ctx.get("target")
            if t is None or t.flags.get(cond["target_flag_pos"], 0) <= 0:
                return False
        if "dead_flag_pos" in cond:
            d = ctx.get("dead")
            if d is None or d.flags.get(cond["dead_flag_pos"], 0) <= 0:
                return False
        if "killer_flag_pos" in cond:
            k = ctx.get("killer")
            if k is None or k.flags.get(cond["killer_flag_pos"], 0) <= 0:
                return False
        if "defender_sid_in" in cond:
            d = ctx.get("defender")
            want = cond["defender_sid_in"]
            want = [want] if isinstance(want, str) else list(want)
            if d is None or d.sid not in want:
                return False
        if "defender_hp_below" in cond:
            d = ctx.get("defender")
            if d is None or d.hp > d.max_hp * float(cond["defender_hp_below"]):
                return False
        if "defender_role_in" in cond:
            d = ctx.get("defender")
            if d is None or not any(r in d.role for r in cond["defender_role_in"]):
                return False
        if "defender_role_not_in" in cond:
            d = ctx.get("defender")
            if d is not None and any(r in d.role for r in cond["defender_role_not_in"]):
                return False
        if "defender_has_focus" in cond:
            d = ctx.get("defender")
            has = d is not None and d.focus_until is not None and self.round <= d.focus_until
            if has != bool(cond["defender_has_focus"]):
                return False
        if "consumed_soul_gte" in cond:
            if int(ctx.get("consumed", 0)) < int(cond["consumed_soul_gte"]):
                return False
        if "transformed" in cond and unit.transformed != cond["transformed"]:
            return False
        if "kind" in cond and ctx.get("kind") != cond["kind"]:
            return False
        if "elem_le" in cond and ctx.get("elem", 1.0) > cond["elem_le"]:
            return False
        if "elem_gte" in cond and ctx.get("elem", 1.0) < cond["elem_gte"]:
            return False
        if "hp_gte_v" in cond and unit.hp < cond["hp_gte_v"]:
            return False
        if "hp_lt_v" in cond and unit.hp >= cond["hp_lt_v"]:
            return False
        if "flag_gte" in cond:
            pairs = cond["flag_gte"]
            if pairs and isinstance(pairs[0], str):
                pairs = [pairs]
            for name, v in pairs:
                if unit.flags.get(name, 0) < v:
                    return False
        if "team_attr_kinds_gte" in cond:
            if len({x.attr for x in self.by_side[unit.side]}) < cond["team_attr_kinds_gte"]:
                return False
        if "team_same_attr_others_gte" in cond:
            n = sum(1 for x in self.by_side[unit.side]
                    if x.uid != unit.uid and x.attr == unit.attr)
            if n < cond["team_same_attr_others_gte"]:
                return False
        if "team_has_sid" in cond:
            want = cond["team_has_sid"]
            if isinstance(want, str):
                want = [want]
            if not any(x.sid in want for x in self.by_side[unit.side]):
                return False
        if "col" in cond and unit.cell % 3 != cond["col"]:
            return False
        if "col_in" in cond and unit.cell % 3 not in cond["col_in"]:
            return False
        if "target_lingchu_negative" in cond:
            t = ctx.get("target")
            neg = bool(t is not None and (
                t.dots or t.heal_decay or t.stun > 0
                or t.flags.get("灵力枷锁", 0) > 0
                or t.flags.get("超杀封印", 0) > 0
                or any(k == "taken" and v > 0 for k, v, _ in t.mods)))
            if neg != bool(cond["target_lingchu_negative"]):
                return False
        if "target_role_in" in cond:
            t = ctx.get("target")
            if t is None or not any(r in t.role for r in cond["target_role_in"]):
                return False
        if "target_role_not_in" in cond:
            t = ctx.get("target")
            if t is not None and any(r in t.role for r in cond["target_role_not_in"]):
                return False
        if "col_ne" in cond and unit.cell % 3 == cond["col_ne"]:
            return False
        if "target_dead" in cond:
            t = ctx.get("target")
            dead = t is not None and not t.alive
            if bool(cond["target_dead"]) != dead:
                return False
        if "any_ally_dead" in cond:
            has = any(not x.alive for x in self.by_side[unit.side])
            if has != bool(cond["any_ally_dead"]):
                return False
        if "no_ally_focus" in cond and cond["no_ally_focus"]:
            if any(a.alive and a.focus_until is not None and self.round <= a.focus_until
                   for a in self.by_side[unit.side]):
                return False
        if "row_speed_gt" in cond and cond["row_speed_gt"]:
            r = unit.cell // 3
            foe_side = "B" if unit.side == "A" else "A"
            mine = sum(x.st["speed"] for x in self.by_side[unit.side]
                       if x.alive and x.cell // 3 == r)
            theirs = sum(x.st["speed"] for x in self.by_side[foe_side]
                         if x.alive and x.cell // 3 == r)
            if not (mine > theirs):
                return False
        if "team_role_count_gte" in cond:
            role, nr = cond["team_role_count_gte"]
            if sum(1 for x in self.by_side[unit.side] if role in x.role) < int(nr):
                return False
        if "team_role_counts_gte" in cond:
            for role, nr in cond["team_role_counts_gte"]:
                if sum(1 for x in self.by_side[unit.side] if role in x.role) < int(nr):
                    return False
        if "team_roles_count_gte" in cond:
            roles, nr = cond["team_roles_count_gte"]
            roles = [roles] if isinstance(roles, str) else list(roles)
            if sum(1 for x in self.by_side[unit.side]
                   if any(r in x.role for r in roles)) < int(nr):
                return False
        if "hp_loss_zero" in cond:
            if (float(ctx.get("hp_loss", 0.0)) == 0.0) != bool(cond["hp_loss_zero"]):
                return False
        if "team_attr_count_gte" in cond:
            attrs, n = cond["team_attr_count_gte"]
            if sum(1 for x in self.by_side[unit.side] if x.alive and x.attr in attrs) < int(n):
                return False
        if "first_power_gt" in cond:
            mine = min((x for x in self.by_side[unit.side] if x.alive), key=lambda x: x.cell, default=None)
            other = "B" if unit.side == "A" else "A"
            theirs = min((x for x in self.by_side[other] if x.alive), key=lambda x: x.cell, default=None)
            if mine is not None and theirs is not None:
                if (mine.power > theirs.power) != bool(cond["first_power_gt"]):
                    return False
        if "hp_gte_pct" in cond and unit.hp < unit.max_hp * float(cond["hp_gte_pct"]):
            return False
        if "row_attr_kinds_gte" in cond:
            r = unit.cell // 3
            attrs = {x.attr for x in self.units if x.alive and x.cell // 3 == r}
            if len(attrs) < int(cond["row_attr_kinds_gte"]):
                return False
        if "enemy_dead_max" in cond or "enemy_dead_min" in cond:
            other = "B" if unit.side == "A" else "A"
            nd = sum(1 for x in self.by_side[other] if not x.alive)
            if "enemy_dead_max" in cond and nd > int(cond["enemy_dead_max"]):
                return False
            if "enemy_dead_min" in cond and nd < int(cond["enemy_dead_min"]):
                return False
        if "team_full" in cond:
            full = sum(1 for x in self.by_side[unit.side] if x.alive) >= 9
            if full != bool(cond["team_full"]):
                return False
        if "round_mult_of" in cond:
            if self.round % int(cond["round_mult_of"]) != 0:
                return False
        if "targets_count_gte" in cond:
            ts = ctx.get("targets") or []
            if len(ts) < int(cond["targets_count_gte"]):
                return False
        if "stunned_same_row" in cond:
            st = ctx.get("stunned")
            if st is not None:
                same = st.cell // 3 == unit.cell // 3
                if same != bool(cond["stunned_same_row"]):
                    return False
            elif cond["stunned_same_row"]:
                return False
        if "dead_ally_count_gte" in cond:
            nd = sum(1 for x in self.by_side[unit.side] if not x.alive)
            if nd < int(cond["dead_ally_count_gte"]):
                return False
        if "ally_alive_lt_enemy" in cond:
            other = "B" if unit.side == "A" else "A"
            mine = sum(1 for x in self.by_side[unit.side] if x.alive)
            theirs = sum(1 for x in self.by_side[other] if x.alive)
            if (mine < theirs) != bool(cond["ally_alive_lt_enemy"]):
                return False
        if "target_row_count_gte" in cond:
            t = ctx.get("target")
            if t is None:
                return False
            if sum(1 for x in self.foes(unit) if x.cell // 3 == t.cell // 3) < int(cond["target_row_count_gte"]):
                return False
        if "enemy_same_row_empty" in cond:
            empty = not any(x.cell // 3 == unit.cell // 3 for x in self.foes(unit))
            if empty != bool(cond["enemy_same_row_empty"]):
                return False
        if "enemy_same_row_count_gte" in cond:
            r = unit.cell // 3
            if sum(1 for x in self.foes(unit) if x.cell // 3 == r) < int(cond["enemy_same_row_count_gte"]):
                return False
        if "enemy_stunned_count_gte" in cond:
            if sum(1 for x in self.foes(unit) if x.stun > 0) < int(cond["enemy_stunned_count_gte"]):
                return False
        if "enemy_stunned_max" in cond:
            if sum(1 for x in self.foes(unit) if x.stun > 0) > int(cond["enemy_stunned_max"]):
                return False
        if "team_base_role_kinds_gte" in cond:
            base_roles = {"神攻", "神平衡", "神速度", "神盾"}
            if len({x.role for x in self.by_side[unit.side] if x.role in base_roles}) < int(cond["team_base_role_kinds_gte"]):
                return False
        if "hp_full" in cond:
            if (unit.hp >= unit.max_hp - 1e-6) != bool(cond["hp_full"]):
                return False
        if "self_stunned" in cond:
            if (unit.stun > 0) != bool(cond["self_stunned"]):
                return False
        if "target_has_dot" in cond:
            t = ctx.get("target")
            has = bool(t is not None and t.dots)
            if has != bool(cond["target_has_dot"]):
                return False
        if "any_target_has_shield" in cond:
            ts = ctx.get("targets")
            if ts is None:
                ts = [ctx["target"]] if ctx.get("target") is not None else []
            has = any(t.shield > 0 for t in ts)
            if has != bool(cond["any_target_has_shield"]):
                return False
        if "super_count_eq" in cond:
            if unit.used.get(f"_supers:{self.round}", 0) != int(cond["super_count_eq"]):
                return False
        if "super_count_gte" in cond:
            if unit.used.get(f"_supers:{self.round}", 0) < int(cond["super_count_gte"]):
                return False
        if "team_tag_count_gte" in cond:
            tag, nt = cond["team_tag_count_gte"]
            if sum(1 for x in self.by_side[unit.side]
                   if tag in x.spec.get("tags", [])) < int(nt):
                return False
        if "team_tag_back_n" in cond:
            tag, nb = cond["team_tag_back_n"]
            al = sorted([x for x in self.by_side[unit.side]
                         if x.alive and tag in x.spec.get("tags", [])],
                        key=lambda x: -x.cell)[:int(nb)]
            if unit.uid not in {x.uid for x in al}:
                return False
        if "team_role_count_lte" in cond:
            role, nr = cond["team_role_count_lte"]
            if sum(1 for x in self.by_side[unit.side] if role in x.role) > int(nr):
                return False
        if "team_act_count_eq" in cond:
            if self.act_count.get(unit.side, 0) != int(cond["team_act_count_eq"]):
                return False
        if "own_act_count_eq" in cond:
            if int(unit.used.get(f"_acts:{self.round}", 0)) != int(cond["own_act_count_eq"]):
                return False
        if "own_act_count_gte" in cond:
            if int(unit.used.get(f"_acts:{self.round}", 0)) < int(cond["own_act_count_gte"]):
                return False
        if "own_act_count_lte" in cond:
            if int(unit.used.get(f"_acts:{self.round}", 0)) > int(cond["own_act_count_lte"]):
                return False
        if "all_flagholders_dead" in cond:
            name = cond["all_flagholders_dead"]
            holders = [x for x in self.by_side[unit.side] if x.flags.get(name, 0) > 0]
            if not (bool(holders) and all(not x.alive for x in holders)):
                return False
        if "not_all_flagholders_dead" in cond:
            name = cond["not_all_flagholders_dead"]
            holders = [x for x in self.by_side[unit.side] if x.flags.get(name, 0) > 0]
            if bool(holders) and all(not x.alive for x in holders):
                return False
        if "immune_gt" in cond:
            if unit.immune <= int(cond["immune_gt"]):
                return False
        if "defender_immune_eq" in cond:
            d = ctx.get("defender")
            if d is None or d.immune != int(cond["defender_immune_eq"]):
                return False
        if "defender_flag_unset" in cond:
            d = ctx.get("defender")
            if d is not None and d.flags.get(cond["defender_flag_unset"]):
                return False
        if "acted_via_link" in cond:
            # 本次（当前大回合）的这次出手是由[连携]触发的
            if (unit.used.get("_link_turn_round") == self.round) != bool(cond["acted_via_link"]):
                return False
        if "has_ally_named" in cond:
            names = cond["has_ally_named"]
            names = [names] if isinstance(names, str) else list(names)
            if not any(x.alive and any(w in x.name for w in names) for x in self.by_side[unit.side]):
                return False
        if "ally_named_absent" in cond:
            names = cond["ally_named_absent"]
            names = [names] if isinstance(names, str) else list(names)
            if any(x.alive and any(w in x.name for w in names) for x in self.by_side[unit.side]):
                return False
        if "flag_lte" in cond:
            pairs = cond["flag_lte"]
            if pairs and isinstance(pairs[0], str):
                pairs = [pairs]
            for name, v in pairs:
                if unit.flags.get(name, 0) > v:
                    return False
        if "target_power_gte_self_plus" in cond:
            t = ctx.get("target") or ctx.get("defender")
            if t is None or t.power < unit.power + int(cond["target_power_gte_self_plus"]):
                return False
        if "team_role_count_gt" in cond:
            ra, rb = cond["team_role_count_gt"]
            ca = sum(1 for x in self.by_side[unit.side] if ra in x.role)
            cb = sum(1 for x in self.by_side[unit.side] if rb in x.role)
            if not (ca > cb):
                return False
        if "team_role_count_le_other" in cond:
            ra, rb = cond["team_role_count_le_other"]
            ca = sum(1 for x in self.by_side[unit.side] if ra in x.role)
            cb = sum(1 for x in self.by_side[unit.side] if rb in x.role)
            if not (ca <= cb):
                return False
        # ---- 有副作用的次数限制条件放最后：前面的纯条件都通过才计数 ----
        if "per_round_actor_max" in cond:
            name, n = cond["per_round_actor_max"]
            actor = ctx.get("actor")
            key = f"prma:{name}:{self.round}:{actor.uid if actor is not None else '-'}"
            if unit.used.get(key, 0) >= int(n):
                return False
            unit.used[key] = unit.used.get(key, 0) + 1
        if "per_round_max" in cond:
            name, n = cond["per_round_max"]
            k = f"prm:{name}:{self.round}"
            if unit.used.get(k, 0) >= n:
                return False
            unit.used[k] = unit.used.get(k, 0) + 1
        if "once_per_round" in cond:
            d = ctx.get("defender")
            key = f"pr:{cond['once_per_round']}:{self.round}:{d.uid if d is not None else '-'}"
            if unit.used.get(key):
                return False
            unit.used[key] = 1
        if "once" in cond:
            key = "once:" + cond["once"]
            if unit.used.get(key):
                return False
            unit.used[key] = 1
        return True

    def _resolve_who(self, who: str, unit: Unit, ctx: dict, op: Optional[dict] = None) -> list[Unit]:
        n = int((op or {}).get("n", 1))
        if who == "self":
            return [unit] if unit.alive else []
        if who == "team":
            return self.allies(unit)
        if who == "target":
            t = ctx.get("target")
            return [t] if t is not None and t.alive else []
        if who == "attacker":
            a = ctx.get("attacker")
            return [a] if a is not None and a.alive else []
        if who == "defender":
            d = ctx.get("defender")
            return [d] if d is not None and d.alive else []
        if who == "actor":
            a = ctx.get("actor")
            return [a] if a is not None and a.alive else []
        if who == "lowest_ally":
            al = sorted(self.allies(unit), key=lambda x: (x.hp_frac(), x.cell))
            return al[:n]
        if who == "top_hp_ally":
            al = sorted(self.allies(unit), key=lambda x: (-x.max_hp, x.cell))
            return al[:n]
        if who == "lowest_ally_same_col":
            al = [x for x in self.allies(unit) if x.cell % 3 == unit.cell % 3]
            al.sort(key=lambda x: (x.hp_frac(), x.cell))
            return al[:n]
        if who == "ally_sid":
            return [x for x in self.allies(unit) if x.sid == str((op or {}).get("sid", ""))]
        if who == "ally_last":
            al = sorted(self.allies(unit), key=lambda x: -x.cell)
            return al[:n]
        if who == "team_attr":
            attrs = (op or {}).get("attrs") or []
            xs = [x for x in self.allies(unit) if x.attr in attrs]
            return xs[:n] if (op or {}).get("n") is not None else xs
        if who == "allies_same_sid":
            return [x for x in self.allies(unit) if x.sid == unit.sid]
        if who == "next_role_ally":
            role = (op or {}).get("role", "神攻")
            al = [x for x in self.allies(unit) if x.uid != unit.uid and role in x.role]
            al.sort(key=lambda x: (x.acted_round == self.round, -x.st["speed"], x.cell))
            return al[:n]
        if who == "next_attr_ally":
            al = [x for x in self.allies(unit) if x.uid != unit.uid and x.attr == unit.attr]
            al.sort(key=lambda x: (x.acted_round == self.round, -x.st["speed"], x.cell))
            return al[:n]
        if who == "next_attr_in_ally":
            attrs = (op or {}).get("attrs") or []
            attrs = [attrs] if isinstance(attrs, str) else list(attrs)
            al = [x for x in self.allies(unit) if x.uid != unit.uid and x.attr in attrs]
            al.sort(key=lambda x: (x.acted_round == self.round, -x.st["speed"], x.cell))
            return al[:n]
        if who == "top_hp_enemy":
            foes = sorted(self.foes(unit), key=lambda x: (-x.max_hp, x.cell))
            return foes[:n]
        if who == "enemy_first":
            fs = sorted(self.foes(unit), key=lambda x: x.cell)
            return fs[:n]
        if who == "enemy_prefer_unstunned":
            fs = sorted(self.foes(unit), key=lambda x: (0 if x.stun == 0 else 1, x.cell))
            return fs[:n]
        if who == "stunned_enemies":
            return [x for x in self.foes(unit) if x.stun > 0][:n]
        if who == "lowest_hp_enemy":
            foes = sorted(self.foes(unit), key=lambda x: (x.hp, x.cell))
            return foes[:n]
        if who == "same_row_top_hp_ally":
            al = [x for x in self.allies(unit) if x.cell // 3 == unit.cell // 3]
            al.sort(key=lambda x: (-x.max_hp, x.cell))
            return al[:n]
        if who == "ally_sid_any":
            sids = [str(x) for x in ((op or {}).get("sids") or [])]
            al = [x for x in self.allies(unit) if x.sid in sids]
            al.sort(key=lambda x: x.cell)
            return al[:n] if (op or {}).get("n") is not None else al
        if who == "lowest_row_ally":
            al = [x for x in self.allies(unit)
                  if x.uid != unit.uid and x.cell // 3 == unit.cell // 3]
            al.sort(key=lambda x: (x.hp_frac(), x.cell))
            return al[:n]
        if who == "target_row":
            t = ctx.get("target")
            if t is None:
                return []
            row = sorted([x for x in self.foes(unit) if x.cell // 3 == t.cell // 3],
                         key=lambda x: x.cell)
            if t in row:
                row.remove(t)
                row.insert(0, t)
            if (op or {}).get("n") is not None:
                return row[:n]
            return row
        if who == "enemy_same_row_ends":
            row = [x for x in self.foes(unit) if x.cell // 3 == unit.cell // 3]
            if not row:
                return []
            row.sort(key=lambda x: x.cell)
            ends = [row[0]]
            if row[-1].uid != row[0].uid:
                ends.append(row[-1])
            return ends
        if who == "row_ally_front":
            attrs = op.get("attrs") if op else None
            role = op.get("role") if op else None
            al = [x for x in self.allies(unit)
                  if x.uid != unit.uid and x.cell // 3 == unit.cell // 3
                  and (not attrs or x.attr in attrs)
                  and (not role or role in x.role)]
            al.sort(key=lambda x: x.cell)
            return al[:n]
        if who == "enemy_front_each_row":
            out = []
            for r in range(3):
                row = [x for x in self.foes(unit) if x.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda x: x.cell))
            return out
        if who == "clone_target":
            tgt_uid = unit.used.get("_clone_target_uid")
            if tgt_uid is None:
                return []
            return [x for x in self.units if x.uid == tgt_uid and x.alive]
        if who == "enemy_same_cell":
            for x in self.units:
                if x.side != unit.side and x.cell == unit.cell and x.alive:
                    return [x]
            return []
        if who == "enemy_team":
            return self.foes(unit)
        if who == "enemy_soulmaster":
            sm = self._soul_master("B" if unit.side == "A" else "A")
            return [sm] if sm and sm.alive else []
        if who == "top_power_ally":
            al = sorted(self.allies(unit), key=lambda x: (-x.power, x.cell))
            return al[:n]
        if who == "team_tag":
            tag = (op or {}).get("tag", "")
            al = [x for x in self.allies(unit) if tag in x.spec.get("tags", [])]
            if (op or {}).get("order") == "back":
                al.sort(key=lambda x: -x.cell)
            else:
                al.sort(key=lambda x: x.cell)
            return al if (op or {}).get("n") is None else al[:n]
        if who == "team_role":
            role = (op or {}).get("role", "")
            al = [x for x in self.allies(unit) if role in x.role]
            if (op or {}).get("order") == "back":
                al.sort(key=lambda x: -x.cell)
            else:
                al.sort(key=lambda x: x.cell)
            return al if (op or {}).get("n") is None else al[:n]
        if who == "team_flag":
            fname = (op or {}).get("flag", "")
            al = [x for x in self.allies(unit) if x.flags.get(fname, 0) > 0]
            if (op or {}).get("order") == "back":
                al.sort(key=lambda x: -x.cell)
            else:
                al.sort(key=lambda x: x.cell)
            return al if (op or {}).get("n") is None else al[:n]
        if who == "team_flag_min":
            fname = (op or {}).get("flag", "")
            by = (op or {}).get("by_flag", "")
            al = [x for x in self.allies(unit) if x.flags.get(fname, 0) > 0]
            al.sort(key=lambda x: (x.flags.get(by, 0), x.cell))
            return al[:n]
        if who == "enemy_top_power_role_priority":
            roles = (op or {}).get("roles") or []
            fs = self.foes(unit)
            for role in roles:
                in_role = [x for x in fs if role in x.role]
                if in_role:
                    in_role.sort(key=lambda x: (-x.power, x.cell))
                    return in_role[:n]
            fs = sorted(fs, key=lambda x: (-x.power, x.cell))
            return fs[:n]
        if who == "enemy_front_same_row":
            row = [x for x in self.foes(unit) if x.cell // 3 == unit.cell // 3]
            row.sort(key=lambda x: x.cell)
            return row[:1]
        if who == "ally_same_row_or_col":
            return [x for x in self.allies(unit)
                    if x.cell // 3 == unit.cell // 3 or x.cell % 3 == unit.cell % 3]
        if who == "target_row_top_atk":
            t = ctx.get("target")
            if t is None:
                return []
            row = [x for x in self.foes(unit) if x.cell // 3 == t.cell // 3]
            row.sort(key=lambda x: (-x.top_atk(), x.cell))
            return row[:n]
        if who == "lowest_power_enemy":
            fs = sorted(self.foes(unit), key=lambda x: (x.power, x.cell))
            return fs[:n]
        if who == "same_col_ally":
            return [x for x in self.allies(unit) if x.cell % 3 == unit.cell % 3]
        if who == "top_power_role_ally":
            role = (op or {}).get("role", "")
            al = [x for x in self.allies(unit) if role in x.role]
            al.sort(key=lambda x: (-x.power, x.cell))
            return al[:n]
        if who == "adjacent_ally":
            al = [x for x in self.allies(unit) if x.uid != unit.uid]
            front = [x for x in al if x.cell == unit.cell - 3]
            if front:
                return front[:n]
            ur, uc = divmod(unit.cell, 3)
            near = [x for x in al if abs(x.cell // 3 - ur) + abs(x.cell % 3 - uc) == 1]
            near.sort(key=lambda x: x.cell)
            return near[:n]
        if who == "team_named":
            names = (op or {}).get("names") or ((op or {}).get("names_str") or [])
            names = [names] if isinstance(names, str) else list(names)
            return [x for x in self.allies(unit) if any(w in x.name for w in names)]
        if who == "ally_named":
            names = (op or {}).get("names") or []
            names = [names] if isinstance(names, str) else list(names)
            return [x for x in self.allies(unit) if any(w in x.name for w in names)]
        if who == "ally_named_any":
            names = (op or {}).get("names") or []
            names = [names] if isinstance(names, str) else list(names)
            return [x for x in self.by_side[unit.side] if any(w in x.name for w in names)]
        if who == "front_ally_each_row":
            out = []
            for r in range(3):
                row = [x for x in self.allies(unit) if x.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda x: x.cell))
            return out
        if who == "targets_last":
            ts = [t for t in (ctx.get("targets") or []) if t.alive]
            ts.sort(key=lambda x: -x.cell)
            return ts[:n]
        if who == "targets":
            return [t for t in (ctx.get("targets") or []) if t.alive]
        if who == "next_enemy":
            fs = [x for x in self.foes(unit) if x.acted_round != self.round]
            if not fs:
                fs = self.foes(unit)
            fs.sort(key=lambda x: (-x.st["speed"], x.cell))
            return fs[:n]
        if who == "enemy_same_row_top_atk":
            row = [x for x in self.foes(unit) if x.cell // 3 == unit.cell // 3]
            row.sort(key=lambda x: (-x.top_atk(), x.cell))
            return row[:n]
        if who == "last4_balance_ally":
            # 站位最后的 4 位神平衡精灵（不含自己）
            al = [x for x in self.allies(unit)
                  if x.role == "神平衡" and x.uid != unit.uid]
            al.sort(key=lambda x: -x.cell)
            return al[:4]
        if who == "team_back":
            # 站位最后的 n 位存活友军（含自己；用于无气势条时近似「气势最高且站位最后」）
            al = sorted(self.allies(unit), key=lambda x: -x.cell)
            return al[:n]
        if who == "target_row_lowest_life":
            # 与当前目标同横排、生命上限最低的 n 位存活敌阵精灵
            t = ctx.get("target")
            if t is None:
                return []
            row = [x for x in self.foes(unit) if x.cell // 3 == t.cell // 3]
            row.sort(key=lambda x: (x.max_hp, x.cell))
            return row[:n]
        if who == "team_col":
            # 己阵指定纵列（col=0 即各横排首位所在的第 1 纵列）
            c = int((op or {}).get("col", 0))
            return [x for x in self.allies(unit) if x.cell % 3 == c]
        if who == "top_hp_dead_ally":
            # 己阵阵亡精灵中生命上限最高的 n 位；契约伴随单位不进入普通复活目标
            al = [x for x in self.by_side[unit.side]
                  if not x.alive and x.uid not in self.contract_uids]
            al.sort(key=lambda x: (-x.max_hp, x.cell))
            return al[:n]
        if who == "enemy_top_eff":
            fs = sorted(self.foes(unit), key=lambda x: (-x.eff(), x.cell))
            return fs[:n]
        if who == "front_tag_without_flag":
            tag = (op or {}).get("tag")
            flag = (op or {}).get("flag")
            al = [x for x in self.allies(unit)
                  if x.uid != unit.uid
                  and tag in x.spec.get("tags", []) and x.flags.get(flag, 0) <= 0]
            al.sort(key=lambda x: -x.cell if unit.side == "A" else x.cell)
            return al[:n]
        if who == "front_each_row_team":
            # 各横排首位 = 每个纵列最靠前（y 最小）的存活单位；A/B 均以 y=0 为前排。
            out = []
            for col in range(3):
                colu = [x for x in self.allies(unit) if x.cell % 3 == col]
                if colu:
                    out.append(min(colu, key=lambda x: x.cell))
            return out
        if who == "front_each_row_foes":
            out = []
            for r in range(3):
                row = [x for x in self.foes(unit) if x.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda x: x.cell) if unit.side == "A"
                               else max(row, key=lambda x: x.cell))
            return out
        raise ValueError(f"unknown who: {who}")

    def _op_clone_enemy_row_front(self, unit: Unit) -> None:
        """以撒天命技3：进战克隆敌阵同横排最前1位，克隆体落在己阵最靠前空位。

        面板沿用克隆发起者（以撒）当前六维（含关卡面板覆盖），模型/技能沿用被克隆对象；
        克隆体获得[造物之力]：受击后以自身双攻最大值 50% 对克隆对象造成毁灭伤害。
        同时上阵多位以撒仅极限战力最高者执行克隆。
        """
        if unit.used.get("_clone_uid") is not None:
            return
        same = [x for x in self.by_side[unit.side] if x.alive and x.sid == unit.sid]
        if any(x.power > unit.power for x in same):
            return
        opp = "A" if unit.side == "B" else "B"
        target = self._row_front_unit(opp, unit.cell // 3)
        if target is None:
            return
        occupied = {x.cell for x in self.by_side[unit.side]}
        cell = next((c for c in range(9) if c not in occupied), None)
        if cell is None:
            return
        clone = self._make_unit(unit.side, cell, target.sid)
        clone.st = dict(unit.st)
        clone.base_life = clone.st["life"]
        clone.hp = clone.st["life"]
        clone.name = unit.name
        clone.spec = copy.deepcopy(target.spec)
        clone.spec.setdefault("triggers", []).append({
            "on": "after_damaged",
            "cond": {"flag_pos": "造物之力"},
            "do": [{"op": "true_damage", "who": "clone_target", "v": 0.5}],
        })
        clone.flags["造物之力"] = 1
        clone.used["_clone_target_uid"] = target.uid
        clone.used["_clone_owner_uid"] = unit.uid
        unit.used["_clone_uid"] = clone.uid
        self.units.append(clone)
        self.by_side[unit.side].append(clone)
        self._log(f"R{self.round} {unit.name}[{unit.side}{unit.cell}] 克隆 {target.name}[{target.side}{target.cell}] → [{clone.side}{cell}]")

    def _op_clone_support(self, unit: Unit, op: dict) -> None:
        """以撒超杀后支援克隆体：60% 基础生命灵盾、400 格挡之力、[集中·全体]。"""
        clone = next((x for x in self.units
                      if x.uid == unit.used.get("_clone_uid") and x.alive), None)
        amt = unit.base_life * float(op.get("shield_pct", 0.6))
        if clone is not None:
            clone.shield += amt
            if op.get("block") and not unit.used.get("_clone_block_given"):
                clone.flags["格挡之力"] = clone.flags.get("格挡之力", 0) + float(op["block"])
                unit.used["_clone_block_given"] = 1
            if op.get("focus") and not unit.used.get("_clone_focus_given"):
                clone.focus_until = 9999
                clone.focus_src = unit.uid
                clone.focus_remove_below = 0.5
                unit.used["_clone_focus_given"] = 1
        else:
            unit.shield += amt

    def _do_op(self, op: dict, unit: Unit, ctx: dict, tag: str) -> None:
        kind = op["op"]
        times = op.get("times")
        if times is not None:
            key = f"op:{tag}"
            n = unit.used.get(key, 0)
            if n >= times:
                return
            unit.used[key] = n + 1

        if kind == "clone_enemy_row_front":
            self._op_clone_enemy_row_front(unit)
            return
        if kind == "clone_support":
            self._op_clone_support(unit, op)
            return

        who = op.get("who", "self")
        targets = self._resolve_who(who, unit, ctx, op)
        taboo_owner = None
        taboo_redirected = False
        if kind in ("shield", "shield_src", "shield_src_split", "shield_actor_src",
                    "shield_flat", "defense_shield", "fiction_shield",
                    "heal", "heal_flat", "heal_lowest_incl_dead"):
            taboo_owner = self._taboo_owner()
            mapped_targets = self._taboo_redirect_targets(targets, unit)
            taboo_redirected = (mapped_targets != targets) and taboo_owner is not None
            targets = mapped_targets

        if kind == "mod_dealt":
            for t in targets:
                t.mods.append(("dealt", float(op["v"]), self._until(op)))
        elif kind == "mod_taken":
            for t in targets:
                v = float(op["v"])
                if "cap" in op and v > 0:
                    cap = float(op["cap"])
                    cur = sum(vv for k, vv, until in t.mods
                              if k == "taken" and vv > 0
                              and (until is None or until >= self.round))
                    v = min(v, max(0.0, cap - cur))
                    if v <= 0:
                        continue
                t.mods.append(("taken", v, self._until(op)))
        elif kind == "stat_add":
            for t in targets:
                for k, v in op["v"].items():
                    t.st[k] += float(v)
                    if k == "life":
                        t.hp += float(v)
        elif kind == "stat_mul":
            for t in targets:
                for k, v in op["v"].items():
                    old = t.st[k]
                    t.st[k] = old * float(v)
                    if k == "life":
                        t.hp = t.hp * float(v) if t.hp > 0 else t.st[k]
        elif kind == "stat_mul_ally_named":
            # 按己方存活友军（不含自身）中名称匹配的只数计算乘区：1 + per * count。
            names = op.get("names") or []
            names = [names] if isinstance(names, str) else list(names)
            per = op.get("per") or {}
            cnt = sum(1 for x in self.by_side[unit.side]
                      if x.alive and x.uid != unit.uid
                      and any(w in x.name for w in names))
            for t in targets:
                for k, v in per.items():
                    factor = 1.0 + float(v) * cnt
                    old = t.st[k]
                    t.st[k] = old * factor
                    if k == "life":
                        t.hp = t.hp * factor if t.hp > 0 else t.st[k]
        elif kind == "hunt_accumulate":
            if not (ctx.get("attacker") and ctx["attacker"].flags.get("精英", 0) > 0):
                return
            per = float(op.get("per", 400))
            cap = int(op.get("times", 3))
            acc = float(unit.used.get("狩猎累计", 0.0)) + float(ctx.get("mult", 0.0)) * 100.0
            done = int(unit.used.get("狩猎触发", 0))
            while acc + 1e-9 >= per and done < cap:
                acc -= per
                done += 1
                unit.shield += unit.base_life * float(op.get("shield_pct", 0.3))
                unit.mods.append(("dealt", float(op.get("dealt", 0.3)), None))
                self._log(f"R{self.round} [天兔猎鹰]{unit.name}[{unit.side}] 第{done}次：+{float(op.get('shield_pct', 0.3)):.0%}生命上限灵盾，伤害提升+{float(op.get('dealt', 0.3)):.0%}")
            unit.used["狩猎累计"] = acc
            unit.used["狩猎触发"] = done
        elif kind == "defense_shield":
            for t in targets:
                if not t.alive:
                    continue
                amt = (t.st["pd"] + t.st["md"]) * float(op.get("frac", 0.0))
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
                self._log(f"R{self.round} {t.name}[{t.side}] 护盾·Ⅲ +{amt:,.0f}")
        elif kind == "hit_guard":
            for t in targets:
                t.hit_guards.append({"reduce": float(op.get("reduce", 0.0)),
                                     "hits": int(op.get("hits", 1)),
                                     "soul_drain": int(op.get("soul_drain", 0))})
                self._log(f"R{self.round} {t.name}[{t.side}] 获得受击守卫：减伤{float(op.get('reduce', 0.0)):.0%}×{int(op.get('hits', 1))}次")
        elif kind == "shield":
            for t in targets:
                amt = t.max_hp * float(op["pct"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "shield_src_split":
            if targets:
                each = unit.max_hp * float(op["pct"]) / len(targets)
                for t in targets:
                    t.shield += each
                    if taboo_redirected and taboo_owner:
                        self._taboo_accum_add(taboo_owner, "value", each)
        elif kind == "shield_src":
            # 灵盾值按「效果来源精灵」的生命上限算（原文：获得自身 x% 基础生命值上限的灵盾值）
            # base=true 时用基础生命值上限（不含战斗内加成）
            src_life = unit.base_life if op.get("base") else unit.max_hp
            for t in targets:
                amt = src_life * float(op["pct"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "shield_actor_src":
            # 按 ctx.actor（本次出手友军）的基础生命值上限给目标灵盾
            actor = ctx.get("actor") or unit
            src_life = actor.base_life if op.get("base", True) else actor.max_hp
            for t in targets:
                amt = src_life * float(op["pct"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "consume_block":
            # [格挡之力]：受击前消耗等于本次攻击伤害倍率×100 的点数，令本次受击伤害减半
            # _fire 会复制 ctx，所以用受击者 used 上的本次受击标记传回 _hit
            att = ctx.get("attacker")
            if att is not None and att.flags.get("无视格挡", 0) > 0:
                return
            cost = float(ctx.get("mult", 0.0)) * 100.0
            if cost <= 0:
                return
            for t in targets:
                if t.used.get("_blocked_this_hit"):
                    continue
                have = float(t.flags.get("格挡之力", 0))
                if have + 1e-6 >= cost:
                    t.flags["格挡之力"] = have - cost
                    t.used["_blocked_this_hit"] = 1
                    self._log(f"R{self.round} {t.name}[{t.side}] 消耗 {cost:g} 点[格挡之力]触发格挡")
                    break
        elif kind == "crit_charge":
            # [暴击蓄力·N%]：持续 1 次完整出手，由 _take_turn 快照并清空
            for t in targets:
                t.crit_charge.append(float(op.get("v", 1.0)))
        elif kind == "crit_dmg_up":
            # [暴伤提升·N%]：持续 1 次完整出手，由 _take_turn 快照并清空
            for t in targets:
                t.crit_dmg_bonus.append(float(op.get("v", 0.5)))
        elif kind == "fiction_shield":
            pct = op.get("pct")
            hp_loss_pct = op.get("hp_loss_pct")
            for t in targets:
                if not t.alive:
                    continue
                amt = (float(ctx.get("hp_loss", 0.0) or 0.0) * float(hp_loss_pct)
                       if hp_loss_pct is not None else t.max_hp * float(pct or 0.0))
                if amt <= 0:
                    continue
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
                unit.used["虚构神力累计"] = float(unit.used.get("虚构神力累计", 0.0)) + amt
                self._log(f"R{self.round} [虚构神力]{t.name}[{t.side}] 灵盾+{amt:,.0f}（累计 {unit.used['虚构神力累计']:,.0f}）")
                self._fiction_upgrade(unit)
        elif kind == "fiction_domain_save":
            if unit.flags.get("虚构领域", 0) <= 0:
                return
            t = ctx.get("defender")
            if t is None or not t.alive:
                return
            key = f"_domain:{self.round}:{t.uid}:{int(unit.used.get('_domain_seq', 0)) + 1}"
            if t.used.get(key):
                return
            unit.flags["虚构领域"] = unit.flags.get("虚构领域", 0) - 1
            t.shield += 800000.0
            unit.used["_domain_seq"] = int(unit.used.get("_domain_seq", 0)) + 1
            self._log(f"R{self.round} [虚构领域]{t.name}[{t.side}] 致命前获 800,000 灵盾（剩 {unit.flags['虚构领域']} 次）")
        elif kind == "log":
            self._log(f"R{self.round} {unit.name}[{unit.side}] {op.get('msg', '')}")
        elif kind == "stun":
            # `n` 在 who 选择里是目标个数；`turns` 为每个目标叠加的无法行动次数（不写按 n）
            # [灵力枷锁] 属灵初负面，标准被动不免疫；仅原文明确「免疫无法行动效果」的精灵免疫。
            kill_sides = {str(x).upper() for x in ((self.stage.get("rule") or {}).get("stun_kill_sides") or [])}
            curse_cost = float(op.get("curse_cost", 0) or 0)
            for t in targets:
                if t.immune_unstoppable:
                    self._log(f"R{self.round} {t.name}[{t.side}] 免疫无法行动")
                    continue
                curse_have = float(t.flags.get("咒缚之力", 0) or 0)
                if curse_cost > 0 and curse_have >= curse_cost:
                    t.flags["咒缚之力"] = curse_have - curse_cost
                    self._log(f"R{self.round} {t.name}[{t.side}] 消耗 {curse_cost:,.0f} 点[咒缚之力]令无法行动无效（剩 {curse_have - curse_cost:,.0f}）")
                    continue
                t.stun += int(op.get("turns", op.get("n", 1)))
                self._on_stunned(t)
                if t.alive and t.side != unit.side and unit.side in kill_sides:
                    self._log(f"R{self.round} 关卡规则：{unit.name}[{unit.side}] 打出无法行动，秒杀 {t.name}[{t.side}]")
                    self._kill(t, killer=unit)
        elif kind == "break_armor":
            # [崩甲]：每层超物防、超魔防 -10%，最多 6 层（永久）
            add = int(op.get("add", op.get("n", 1)))
            for t in targets:
                for _ in range(add):
                    if t.flags.get("崩甲", 0) >= 6:
                        break
                    t.flags["崩甲"] = t.flags.get("崩甲", 0) + 1
                    t.st["pd"] *= 0.9
                    t.st["md"] *= 0.9
        elif kind == "flag_set":
            for t in targets:
                t.flags[op["name"]] = int(op.get("v", 0))
        elif kind == "revive_flat":
            # 阵亡精灵原地复活并恢复固定生命值（不超过生命上限）；契约伴随单位不参与普通复活
            for t in targets:
                if t.alive or t.uid in self.contract_uids:
                    continue
                t.alive = True
                t.hp = min(t.max_hp, float(op.get("v", 1.0)))
                t.shield = 0.0
                t.dots.clear()
                t.focus_until = None
                t.focus_src = None
                t.focus_remove_below = None
                t.focus_remove_shield = None
                t.taunt = 0
                t.stun = 0
                t.confuse = 0
                self._log(f"R{self.round} {t.name}[{t.side}] 复活 ({t.hp:,.0f})")
                self._fire("after_revive", t)
        elif kind == "revive_from_src":
            # 复活阵亡目标并按「效果来源」生命上限的 pct 恢复生命，可同时给目标免疫次数；
            # 契约伴随单位随主人阵亡后不可被普通复活变成不可选中的存活单位
            for t in targets:
                if t.alive or t.uid in self.contract_uids:
                    continue
                t.alive = True
                base_life = float((getattr(unit, "spec", {}) or {}).get("stats", {}).get("life", unit.max_hp))
                t.hp = min(t.max_hp, base_life * float(op.get("pct", 1.0)))
                t.shield = 0.0
                t.dots.clear()
                t.focus_until = None
                t.focus_src = None
                t.focus_remove_below = None
                t.focus_remove_shield = None
                t.taunt = 0
                t.stun = 0
                t.confuse = 0
                self._log(f"R{self.round} {t.name}[{t.side}] 复活 ({t.hp:,.0f})")
                self._fire("after_revive", t)
                self._fire_team_after_heal(t, unit)
                if op.get("immune"):
                    t.immune += int(op["immune"])
        elif kind == "flag_spend_immune":
            # [免疫之力]：受击前消耗与本次攻击倍率挂钩的格挡之力获得 1 层免疫
            fname = op.get("flag", "格挡之力")
            cost = float(ctx.get("mult", 0.0)) * 100.0 * float(op.get("k", 2))
            for t in targets:
                have = float(t.flags.get(fname, 0))
                if cost > 0 and have + 1e-6 >= cost:
                    t.flags[fname] = have - cost
                    t.immune += int(op.get("charges", 1))
        elif kind == "copy_buffs":
            # 复制目标身上的正面 mod（正向 dealt / 负向 taken）给自身；不改动目标。
            # 其他 flag 类资源/状态未纳入复制，模型 notes 需写明。
            copied = 0
            for t in targets:
                if not t.alive:
                    continue
                for kk, vv, until in list(t.mods):
                    if (kk == "dealt" and vv > 0) or (kk == "taken" and vv < 0):
                        unit.mods.append((kk, vv, until))
                        copied += 1
            if copied:
                self._log(f"R{self.round} {unit.name}[{unit.side}] 领悟目标增益 {copied} 项")
        elif kind == "dispel_buff":
            # [强化消除]：按现有 mod 近似移除 1 层正面增伤/减伤（优先 dealt，其次 taken）
            n_disp = int(op.get("n", 1))
            for t in targets:
                for _ in range(n_disp):
                    idx = None
                    for i in range(len(t.mods) - 1, -1, -1):
                        kk, vv, _until = t.mods[i]
                        if kk == "dealt" and vv > 0:
                            idx = i
                            break
                    if idx is None:
                        for i in range(len(t.mods) - 1, -1, -1):
                            kk, vv, _until = t.mods[i]
                            if kk == "taken" and vv < 0:
                                idx = i
                                break
                    if idx is not None:
                        t.mods.pop(idx)
                    t.flags["强化消除"] = t.flags.get("强化消除", 0) + 1
        elif kind == "soul":
            side = unit.side if op.get("side") == "self" else ("B" if unit.side == "A" else "A")
            self._gain_soul(side, int(op["delta"]), unit)
        elif kind == "heal":
            for t in targets:
                # 默认按效果来源最大生命；base=true 按被治疗者基础生命上限（[生命补给·x%] 口径）
                heal_base = t.base_life if op.get("base") else unit.max_hp
                amt = heal_base * float(op["pct"])
                if t.heal_decay:
                    ent = t.heal_decay[0]
                    amt = max(0.0, amt - ent[0] * ent[1])
                    ent[2] -= 1
                    if ent[2] <= 0:
                        t.heal_decay.pop(0)
                before_hp = t.hp
                t.hp = min(t.max_hp, t.hp + amt)
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", max(0.0, t.hp - before_hp))
                if (not op.get("require_recovery")) or t.hp > before_hp + 1e-9:
                    self._fire("after_heal", t, {"src": unit})
                    self._fire_team_after_heal(t, unit)
        elif kind == "heal_lowest_incl_dead":
            cand = [x for x in self.by_side[unit.side]
                    if x.alive or x.uid not in self.contract_uids]
            al = sorted(cand,
                        key=lambda x: (-1.0 if not x.alive else x.hp_frac(), x.cell))[:int(op.get("n", 2))]
            for t in al:
                amt = unit.max_hp * float(op.get("pct", 0.2))
                if not t.alive:
                    t.alive = True
                    t.hp = min(t.max_hp, amt)
                    t.shield = 0.0
                    t.dots.clear()
                    t.focus_until = None
                    t.focus_src = None
                    t.focus_remove_below = None
                    t.focus_remove_shield = None
                    t.taunt = 0
                    t.stun = 0
                    t.confuse = 0
                    self._log(f"R{self.round} {unit.name}[{unit.side}] 令阵亡的{t.name}[{t.side}]复活 {amt:,.0f}")
                else:
                    if t.heal_decay:
                        ent = t.heal_decay[0]
                        amt = max(0.0, amt - ent[0] * ent[1])
                        ent[2] -= 1
                        if ent[2] <= 0:
                            t.heal_decay.pop(0)
                    t.hp = min(t.max_hp, t.hp + amt)
                    self._log(f"R{self.round} {unit.name}[{unit.side}] 令{t.name}[{t.side}]恢复 {amt:,.0f}")
                self._fire("after_heal", t, {"src": unit})
                self._fire_team_after_heal(t, unit)
        elif kind == "heal_flat":
            for t in targets:
                amt = float(op["v"])
                if t.heal_decay:
                    ent = t.heal_decay[0]
                    amt = max(0.0, amt - ent[0] * ent[1])
                    ent[2] -= 1
                    if ent[2] <= 0:
                        t.heal_decay.pop(0)
                before_hp = t.hp
                t.hp = min(t.max_hp, t.hp + amt)
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", max(0.0, t.hp - before_hp))
                if (not op.get("require_recovery")) or t.hp > before_hp + 1e-9:
                    self._fire("after_heal", t, {"src": unit})
                    self._fire_team_after_heal(t, unit)
        elif kind == "confuse":
            for t in targets:
                t.confuse += int(op.get("n", 1))
        elif kind == "next_round_revive":
            self.pending_revives.append([unit.uid, float(op.get("pct", 1.0)), self.round + 1])
        elif kind == "next_round_heal":
            for t in targets:
                self.pending_heals.append([unit.uid, t.uid, float(op.get("pct", 1.0)),
                                           self.round + 1, bool(op.get("base", False))])
        elif kind == "next_round_heal_flat":
            for t in targets:
                self.pending_heals_flat.append([unit.uid, t.uid, float(op.get("v", 0.0)), self.round + 1])
        elif kind == "heal_decay":
            for t in targets:
                t.heal_decay.append([float(op.get("pct", 0.0)), unit.max_hp, int(op.get("n", 1))])
        elif kind == "taunt":
            for t in targets:
                t.taunt += int(op.get("hits", 1))
        elif kind == "focus":
            for t in targets:
                t.focus_until = self._until(op) if op.get("rounds") else 9999
                t.focus_src = unit.uid if not op.get("rounds") else None
                t.focus_remove_below = (float(op["remove_below"])
                                        if op.get("remove_below") is not None else None)
                t.focus_remove_shield = (0.0 if op.get("remove_when_shield_zero")
                                         else (float(op["remove_shield_at"])
                                               if op.get("remove_shield_at") is not None else None))
        elif kind == "immune":
            for t in targets:
                t.immune += int(op.get("charges", op.get("n", 1)))
        elif kind == "dot":
            for t in targets:
                new_dot = {"owner": unit.uid, "ratio": float(op.get("ratio", 0.75)),
                           "until": self.round + int(op.get("rounds", 3))}
                same = [d for d in t.dots if d["owner"] == unit.uid]
                for d in same:
                    t.dots.remove(d)          # 同名持续状态只刷新，不叠加
                t.dots.append(new_dot)
        elif kind == "soul_silence":
            for t in targets:
                t.silence_until = max(t.silence_until, self.round + int(op.get("rounds", 2)))
        elif kind == "stealth":
            for t in targets:
                t.stealth_until = self.round + int(op.get("rounds", 1))
        elif kind == "form":
            unit.flags["form"] = op["value"]
        elif kind == "transform":
            # 变身（持续 1 次出手）：只替换目标模型/技能与属性，保留六维与生命条；
            # 下次完整出手结束后由 _expire_transform 还原。目标模型缺失则不生效并记录。
            tsid = str(op.get("sid") or op.get("to_sid") or "")
            spec = (self.rules.get("spirits") or {}).get(tsid)
            if not spec:
                self._log(f"R{self.round} 变身目标模型 {tsid} 缺失：{unit.name}")
                return
            flag = str(op.get("unless_flag") or "")
            cost = int(op.get("flag_cost", 0) or 0)
            for t in targets:
                if not t.alive:
                    continue
                if flag and t.flags.get(flag, 0) >= cost:
                    t.flags[flag] -= cost
                    self._log(f"R{self.round} {t.name}[{t.side}] 消耗 {cost} 点[{flag}]令变身无效")
                    continue
                if "_transform" not in t.used:
                    removed_mods = []
                    for tr in t.spec.get("triggers") or []:
                        if tr.get("on") != "battle_start":
                            continue
                        for top in tr.get("do") or []:
                            kind = top.get("op")
                            if kind not in ("mod_dealt", "mod_taken"):
                                continue
                            if top.get("who", "self") != "self":
                                continue
                            mkind = "dealt" if kind == "mod_dealt" else "taken"
                            mval = float(top.get("v", 0.0))
                            for idx, mod in enumerate(t.mods):
                                if mod[0] == mkind and abs(mod[1] - mval) < 1e-9:
                                    removed_mods.append(t.mods.pop(idx))
                                    break
                    t.used["_transform"] = {
                        "spec": t.spec, "name": t.name, "attr": t.attr,
                        "st": dict(t.st), "removed_mods": removed_mods,
                    }
                # 变身按目标模型与对应面板重算六维（保留当前生命/护盾与额外增减伤）。
                tst = {k: float(spec["stats"][k]) for k in STAT_KEYS}
                panel = ((self.stage.get("own_panel") if t.side == "A"
                          else self.stage.get("enemy_panel")) or {}).get(tsid)
                if isinstance(panel, dict):
                    for k, v in panel.items():
                        if k in tst:
                            tst[k] = float(v)
                mults = ((self.stage.get("own_panel_mult") if t.side == "A"
                          else self.stage.get("enemy_panel_mult")) or {}).get(tsid)
                if isinstance(mults, dict):
                    for k, m in mults.items():
                        if k in tst:
                            tst[k] = tst[k] * float(m)
                if t.side == "B" and isinstance(panel, dict):
                    for k in ("pa", "ma"):
                        try:
                            lb = float(panel.get(f"min_{k}") or 0.0)
                        except (TypeError, ValueError):
                            continue
                        lb *= float((mults if isinstance(mults, dict) else {}).get(k, 1.0) or 1.0)
                        if lb > tst[k]:
                            tst[k] = lb
                if "_transform" in t.used and isinstance(t.used["_transform"], dict):
                    tst["life"] = float(t.used["_transform"]["st"]["life"]) if isinstance(t.used["_transform"].get("st"), dict) else tst["life"]
                t.st = tst
                t.spec = spec
                if spec.get("name"):
                    t.name = str(spec.get("name"))
                if spec.get("attr"):
                    t.attr = str(spec.get("attr"))
                # after_act 触发的变身服务于之后的额外出手：本次出手结束时不立即还原，
                # 等下一次完整出手结束后由 _expire_transform 还原。
                if "kind" in ctx:
                    t.used["_transform_fresh"] = 1
                self._log(f"R{self.round} {t.name}[{t.side}] 变身为 {spec.get('name')}（持续 1 次出手）")
        elif kind == "taboo_field":
            if unit.flags.get("龙尊权能", 0) <= 0:
                return
            rounds = int(op.get("rounds", 4))
            was_active = self._taboo_active(unit.side)
            if was_active:
                # 多次触发叠加回合数，并保留当前领域累计点数
                until = int(self.taboo_until.get(unit.side, self.round)) + rounds
            else:
                until = self.round + rounds - 1
                self.taboo_accum[unit.side] = {"soul": 0, "value": 0.0}
            self.taboo_until[unit.side] = until
            unit.used["_taboo_released"] = 1
            self._log(f"R{self.round} {unit.name}[{unit.side}] 释放[禁忌领域]（至 R{until}）")
        elif kind == "holy_avatar_mark":
            if unit.flags.get("圣像现世", 0) <= 0:
                return
            foe_side = "B" if unit.side == "A" else "A"
            self.pending_holy_avatar.setdefault(foe_side, []).append({
                "src": unit.uid,
                "round": self.round,
                "resist_cost": int(op.get("resist_cost", 480)),
            })
            self._log(f"R{self.round} {unit.name}[{unit.side}] [圣像现世]：令敌阵下1位出手精灵获得[圣像附身]")
        elif kind == "inspire":
            v = float(op.get("v", 0.0))
            for t in targets:
                t.used["_inspire_add"] = float(t.used.get("_inspire_add", 0.0)) + v
                self._log(f"R{self.round} {t.name}[{t.side}] 获得[战意激增·{int(round(v * 100))}%]（下次攻击倍率 +{v:g}）")
        elif kind == "hemi_field":
            for t in targets:
                t.used["_hemi_until"] = max(int(t.used.get("_hemi_until", 0) or 0), self.round + int(op.get("rounds", 2)))
                t.flags["骸笔成界"] = 1
                self._log(f"R{self.round} {t.name}[{t.side}] 获得[骸笔成界]（持续至 R{t.used['_hemi_until']}）")
        elif kind == "flag":
            name = op["name"]
            if op.get("total") is not None:
                total = int(op["total"])
                i = 0
                while total > 0 and targets:
                    t = targets[i % len(targets)]
                    t.flags[name] = t.flags.get(name, 0) + 1
                    total -= 1
                    i += 1
            else:
                for t in targets:
                    val = t.flags.get(name, 0) + int(op.get("add", 1))
                    if op.get("cap") is not None:
                        val = min(val, int(op["cap"]))
                    t.flags[name] = val
        elif kind == "grant_revive":
            if op.get("sid") is not None:
                targets = [a for a in self.allies(unit) if a.sid == op["sid"]]
            for a in targets:
                a.revives.append({"pct": float(op["pct"]), "times": int(op.get("n", 1))})
        elif kind == "soul_drain_tag":
            tag, cap = op.get("tag", ""), int(op.get("cap", 99))
            cnt = sum(1 for a in self.allies(unit) if tag in a.spec.get("tags", []))
            if cnt:  # type: ignore[attr-defined]
                self._gain_soul("B" if unit.side == "A" else "A", -min(cnt, cap), unit)
        elif kind == "shield_flat":
            for t in targets:
                amt = float(op["v"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "hp_loss":
            for t in targets:
                t.hp -= float(op["v"])
                self._check_focus_removal(t)
                if t.hp <= 0:
                    self._kill(t)
        elif kind == "sacrifice_shield_flags":
            # 献祭己阵带 from_flag 的存活友军全部当前生命值，令带 to_flag 的存活友军合计获得等量灵盾（均分）
            f_from = op.get("from_flag", "")
            f_to = op.get("to_flag", "")
            srcs = [a for a in self.allies(unit) if a.flags.get(f_from, 0) > 0]
            recips = [a for a in self.allies(unit) if a.flags.get(f_to, 0) > 0]
            if srcs and recips:
                total = sum(max(0.0, a.hp) for a in srcs)
                if total > 0:
                    each = total / len(recips)
                    for r in recips:
                        r.shield += each
                    self._log(f"R{self.round} {unit.name} 献祭[{f_from}]×{len(srcs)} → [{f_to}] 灵盾合计 {total:,.0f}")
                for a in srcs:
                    a.hp = 0.0
                    self._kill(a)
        elif kind == "flat_taken":
            for t in targets:
                t.mods.append(("flat_taken", float(op["v"]), self._until(op)))
        elif kind == "flat_dealt":
            # [固伤提升·N]：攻击伤害提升 x 点，x = 攻击伤害倍率 × 100 × N
            for t in targets:
                t.mods.append(("flat", float(op["v"]), self._until(op)))
        elif kind == "attr_counter":
            src = ctx.get(op.get("by", "target"))
            if src is not None:
                ca = counter_attr(src.attr)
                if ca:
                    unit.attr = ca
        elif kind == "attr_set":
            for t in targets:
                t.attr = op["v"]
        elif kind == "flag_add_mult":
            unit.flags[op["name"]] = unit.flags.get(op["name"], 0) + int(round(
                float(ctx.get("mult", 0.0)) * float(op.get("k", 100))))
        elif kind == "super_mult_add":
            # 超杀倍率永久 +v（记在精灵身上，_skill_for 取超杀时叠加）
            unit.used["_super_mult_add"] = float(unit.used.get("_super_mult_add", 0.0)) + float(op["v"])
        elif kind == "super_seal":
            hit_uids = ctx.get("hitUids")
            if op.get("who") == "target" and isinstance(hit_uids, (set, list, tuple)):
                targets = [t for t in targets if t.uid in hit_uids]
            for t in targets:
                t.flags["超杀封印"] = t.flags.get("超杀封印", 0) + int(op.get("n", 1))
        elif kind == "revive_self":
            fname = op.get("flag")
            if fname:
                unit.flags[fname] = unit.flags.get(fname, 0) - 1
            if not unit.alive:
                pct = float(op.get("pct", 1.0))
                unit.alive = True
                unit.hp = max(1.0, unit.max_hp * pct)
                unit.shield = 0.0
                unit.dots.clear()
                unit.focus_until = None
                unit.focus_src = None
                unit.focus_remove_below = None
                unit.focus_remove_shield = None
                unit.taunt = 0
                unit.stun = 0
                unit.confuse = 0
                self._log(f"R{self.round} {unit.name}[{unit.side}] 复活 ({pct:.0%})")
                self._fire("after_revive", unit)
        elif kind == "true_damage":
            # 毁灭伤害：无视防御/减伤，按攻击方双攻最大值 × v（split=合计均摊；v_flag=[flag, k] 按目标持有该 flag 次数 ×k）
            for t in targets:
                if not t.alive:
                    continue
                orig_t = t
                t = self._taboo_true_damage_target(t, unit)
                if t is None or not t.alive:
                    continue
                if "v_flag" in op:
                    fname, k = op["v_flag"]
                    v = float(t.flags.get(fname, 0)) * float(k)
                else:
                    v = float(op["v"])
                dmg = unit.top_atk() * v
                if op.get("split") and targets:
                    dmg /= len(targets)
                if t is not orig_t:
                    self._taboo_accum_add(orig_t.side, "value", dmg)
                self._record_damage(unit.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._check_focus_removal(t)
                self._log(f"R{self.round} {unit.name} 毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                if t.hp <= 0:
                    self._kill(t, unit)
        elif kind == "non_direct_damage":
            # 非直接伤害（预留 op）：按与真伤同口径作引擎约定，但会被「受到的非直接伤害降为0」免疫。
            # 当前模型未把任何技能归类为此 op；[灵力枷锁]等灵初负面与毁灭伤害都不走这里。
            for t in targets:
                if not t.alive:
                    continue
                if t.non_direct_immune:
                    self._log(f"R{self.round} {t.name}[{t.side}] 受到的非直接伤害降为0")
                    continue
                dmg = unit.top_atk() * float(op.get("v", 1.0))
                if op.get("split") and targets:
                    dmg /= len(targets)
                self._record_damage(unit.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._check_focus_removal(t)
                self._log(f"R{self.round} {unit.name} 非直接伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                if t.hp <= 0:
                    self._kill(t, unit)
        elif kind == "link":
            for t in targets:
                if self.link_gained[unit.side] >= 4:
                    break
                self.link_gained[unit.side] += 1
                t.used["_links"] = t.used.get("_links", 0) + 1
        elif kind == "hit_mod":
            for t in targets:
                t.hit_mods.append([op.get("kind", "taken"), float(op["v"]), int(op.get("hits", 1))])
        elif kind == "soul_per_ally_immune":
            cnt = sum(1 for x in self.allies(unit) if x.immune > 0)
            if cnt:
                self._gain_soul("B" if unit.side == "A" else "A", int(op.get("delta", -1)) * cnt, unit)
        elif kind == "marked_strike":
            t = ctx.get(op.get("by", "stunned"))
            if t is not None and t.alive and t.flags.get(op["flag"], 0) > 0:
                dmg = unit.top_atk() * float(op.get("v", 1.5))
                self._record_damage(unit.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._log(f"R{self.round} {unit.name} [{op['flag']}] 毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                cnt_key = op["flag"] + "_cnt"
                cnt = t.flags.get(cnt_key, 0) + 1
                if cnt >= int(op.get("max", 3)):
                    t.flags[op["flag"]] = 0
                    t.flags[cnt_key] = 0
                else:
                    t.flags[cnt_key] = cnt
                if t.hp <= 0:
                    self._kill(t, unit)
        elif kind == "counter_to_soul":
            acc = float(unit.used.get("_counter_acc", 0.0))
            per = float(op.get("per", 200))
            cnt = int(acc // per)
            if cnt:
                unit.used["_counter_acc"] = acc - cnt * per
                self._gain_soul("B" if unit.side == "A" else "A", int(op["delta"]) * cnt, unit)
        else:
            raise ValueError(f"unknown op: {kind}")

    def _until(self, op: dict) -> Optional[int]:
        r = op.get("rounds")
        return None if r is None else self.round + int(r)

    def _fiction_upgrade(self, nf: Unit) -> None:
        """[虚构神力]累计 160 万灵盾后逐级强化（第 3 次仅记录，气势/暴击率项未写入 chance）。"""
        total = float(nf.used.get("虚构神力累计", 0.0))
        done = int(nf.used.get("虚构神力强化", 0))
        while done < 3 and total >= 1600000.0 * (done + 1):
            done += 1
            nf.used["虚构神力强化"] = done
            if done == 1:
                # 原文：累计获得160万点灵盾值后，神运奈非利塔回收[虚构神力]并获得强化效果。
                # 回收后持有者不再通过攻击/受击继续获得虚构神力灵盾。
                for u in self.by_side.get(nf.side, []):
                    if u.flags.pop("虚构神力", None) is not None:
                        self._log(f"R{self.round} [虚构神力]回收：{u.name}[{u.side}] 失去[虚构神力]")
                self._log(f"R{self.round} [虚构神力]第1次强化：命中/破击/暴击率+200%（引擎仅记录）")
            elif done == 2:
                nf.flags["虚构领域"] = 4
                self._log(f"R{self.round} [虚构神力]第2次强化：释放[虚构领域]（4 次 80 万致命护盾）")
            else:
                nf.flags["虚构领域强化"] = 1
                self._log(f"R{self.round} [虚构神力]第3次强化：虚构领域强化（每损 40 万灵盾获 1 点[心化万象]）")

    def _fire_team_after_heal(self, healed: Unit, src: Unit) -> None:
        for a in list(self.by_side[healed.side]):
            if a.alive:
                self._fire("team_after_heal", a, {"src": src, "healed": healed})

    def _check_focus_removal(self, u: Unit) -> None:
        if u.focus_until is None or self.round > u.focus_until:
            return
        removed = False
        if (u.focus_remove_below is not None
                and u.hp < u.max_hp * float(u.focus_remove_below)):
            removed = True
        if (u.focus_remove_shield is not None
                and u.shield <= float(u.focus_remove_shield) + 1e-6):
            removed = True
        if removed:
            self._log(f"R{self.round} {u.name}[{u.side}] [集中]移除")
            u.focus_until = None
            u.focus_src = None
            u.focus_remove_below = None
            u.focus_remove_shield = None

    @staticmethod
    def _is_hero_aura_trigger(tr: dict) -> bool:
        ops = tr.get("do") or []
        has_add = any(op.get("op") == "stat_add" and op.get("who") == "team" for op in ops)
        has_mod = any(op.get("op") in ("mod_dealt", "mod_taken") and op.get("who") == "team" for op in ops)
        return has_add and has_mod

    @staticmethod
    def _is_hero_aura_op(op: dict) -> bool:
        return (op.get("op") == "stat_add" and op.get("who") == "team") or (
            op.get("op") in ("mod_dealt", "mod_taken") and str(op.get("who", "")).startswith("team"))

    def _fire(self, event: str, unit: Unit, ctx: Optional[dict] = None,
              hero_aura_filter: Optional[bool] = None) -> None:
        ctx = dict(ctx or {})
        trigs = unit.spec.get("triggers") or []
        for i, tr in enumerate(trigs):  # type: ignore[attr-defined]
            if tr.get("on") != event:
                continue
            if event == "battle_start" and hero_aura_filter is not None:
                is_aura = self._is_hero_aura_trigger(tr)
                if is_aura != hero_aura_filter:
                    continue
            if not self._cond_ok(tr.get("cond"), unit, ctx):
                continue
            # 同一侧只能有一个英雄技光环生效：若己方已有英雄光环，后续英雄单位只执行自身效果，不再叠加团队光环。
            skip_aura = False
            if event == "battle_start" and self._is_hero_aura_trigger(tr):
                if self._hero_aura_applied.get(unit.side):
                    skip_aura = True
                else:
                    self._hero_aura_applied[unit.side] = True
            for j, op in enumerate(tr.get("do", [])):
                if skip_aura and self._is_hero_aura_op(op):
                    continue
                self._do_op(op, unit, ctx, tag=f"{event}:{i}:{j}")

    # ---------------- 通灵 ----------------
    def _on_stunned(self, t: Unit) -> None:
        """敌阵精灵首次 / 后续获得无法行动 → 伏妖方回魂；并触发敌方的 enemy_stunned。"""
        for x in self.foes(t):
            self._fire("enemy_stunned", x, {"stunned": t})
        sm = self._soul_master("B" if t.side == "A" else "A")
        if sm and sm.soul_cfg and "on_enemy_stun" in sm.soul_cfg:
            if not t.flags.get("soul_stun_used"):
                t.flags["soul_stun_used"] = True
                self._gain_soul(sm.side, int(sm.soul_cfg["on_enemy_stun"]), sm)
            else:
                self._gain_soul(sm.side, int(sm.soul_cfg.get("on_enemy_stun_after", 0)), sm)

    def _gain_soul(self, side: str, delta: int, source: Optional[Unit] = None) -> None:
        owner = self._taboo_owner()
        if owner and (source is None or era_at_least_lingchu(source)):
            orig_side = side
            if owner == "A":
                if side == "B" and delta > 0:
                    side = "A"
                elif side == "A" and delta < 0:
                    side = "B"
            elif owner == "B":
                if side == "A" and delta > 0:
                    side = "B"
                elif side == "B" and delta < 0:
                    side = "A"
            if side != orig_side:
                self._taboo_accum_add(owner, "soul", abs(int(delta)))
                self._log(f"R{self.round} [禁忌领域]扭转通灵之魂：{orig_side} {delta:+d} → {side}")
        sm = self._soul_master(side)
        if not sm or not sm.soul_cfg:
            return
        if sm.soul_cfg.get("periodic_rounds") and sm.transformed:
            return
        sm.soul = max(0, sm.soul + delta)
        if "soul_cap" in sm.soul_cfg:
            sm.soul = min(sm.soul, int(sm.soul_cfg["soul_cap"]))
        # 周期通灵 / 指定时机通灵：存活时不在加魂瞬间检查，由回合结束或本回合时机钩子触发；
        # 通灵师自身已阵亡且满魂时仍立即触发（恢复20%生命并出手）。
        if sm.alive and (sm.soul_cfg.get("periodic_rounds") or sm.soul_cfg.get("check_on")):
            return
        self._check_transmigrate(sm)

    def _do_transmigrate(self, sm: Unit, consumed: int) -> None:
        sm.soul -= int(consumed)
        sm.heal_decay.clear()
        was_dead = not sm.alive
        if was_dead:
            # 通灵技原文：若自身死亡，则改为恢复20%生命值并立刻出手1次（不获得30%灵盾）
            sm.alive = True
            sm.hp = max(1.0, sm.max_hp * 0.2)
            sm.shield = 0.0
            sm.dots.clear()
            sm.stun = 0
            sm.confuse = 0
            sm.taunt = 0
            sm.focus_until = None
            sm.focus_src = None
            sm.focus_remove_below = None
            sm.focus_remove_shield = None
            sm.transformed = True
            self._log(f"R{self.round} {sm.name}[{sm.side}] 阵亡通灵复活（20%）")
            self._fire("after_revive", sm)
        else:
            sm.shield += 0.3 * sm.max_hp
            sm.transformed = True
            self._log(f"R{self.round} {sm.name}({sm.side}) 通灵（消耗 {int(consumed)} 魂）")
        self._trans_counts[self.round] = int(self._trans_counts.get(self.round, 0)) + 1
        trans_round_count = self._trans_counts[self.round]
        # 通灵师触发通灵获得的灵盾/生命值不被[禁忌领域]扭转。
        self._transmigrate_ctx = True
        try:
            self._fire("after_transmigrate", sm, {"consumed": int(consumed), "was_dead": was_dead})
        finally:
            self._transmigrate_ctx = False
        for x in list(self.units):
            if x.alive:
                self._fire("any_transmigrate", x,
                           {"soul_master": sm, "side": sm.side, "round_count": trans_round_count})
        sm.in_trans_turn = True
        try:
            self._take_turn(sm)  # 通灵后立刻出手 1 次
        finally:
            sm.in_trans_turn = False

    def _check_transmigrate(self, sm: Unit) -> None:
        cfg = sm.soul_cfg
        if not cfg:
            return
        if cfg.get("periodic_rounds"):
            return  # 周期通灵只在己阵完整回合结束时结算
        while sm.soul >= cfg["threshold"]:
            if self.round <= sm.silence_until:
                return  # [命运渺远] 压制中，魂够了也不通灵
            self._do_transmigrate(sm, int(cfg["threshold"]))
            if not sm.alive:
                return

    # ---------------- 技能 / 目标 ----------------
    def _skill_for(self, u: Unit, kind: str) -> dict:
        spec = u.spec  # type: ignore[attr-defined]
        form = u.flags.get("form")
        if form and spec.get("form_skills", {}).get(form, {}).get(kind):
            sk = spec["form_skills"][form][kind]
        elif u.transformed and spec.get("transformed_skills", {}).get(kind):
            sk = spec["transformed_skills"][kind]
        else:
            sk = spec[kind]
        if kind == "super":
            bonus = float(u.used.get("_super_mult_add", 0.0))
            if bonus:
                sk = dict(sk)
                sk["mult"] = float(sk["mult"]) + bonus
            bif = sk.get("bonus_if")
            if bif and self._cond_ok(bif.get("cond"), u, {}):
                sk = dict(sk)
                sk["mult"] = float(bif.get("mult", sk["mult"]))
        return sk

    def _visible_foes(self, att: Unit) -> list[Unit]:
        foes = [f for f in self.foes(att) if not f.untargetable]
        vis = [f for f in foes if f.stealth_until < self.round]
        return vis if vis else foes

    def _pick_targets(self, att: Unit, skill: dict) -> list[Unit]:
        foes = self._visible_foes(att)
        if not foes:
            return []
        # 嘲讽 > 集中 > 目标策略
        taunters = [f for f in foes if f.taunt > 0]
        if taunters:
            return [taunters[0]]
        focused = [f for f in foes if f.focus_until is not None and self.round <= f.focus_until]
        if focused:
            return [focused[0]]

        n = int(skill.get("targets", 1)) + int(att.flags.get("wide_strike", 0))
        mode = skill.get("mode")

        def key_single(f: Unit):
            if self.policy == "threat":
                return (-f.top_atk(), f.eff(), f.cell)
            if self.policy == "soul":
                return (0 if f.soul_master else 1, f.eff(), f.cell)
            return (f.eff(), -f.top_atk(), f.cell)

        if mode == "row_last":
            # 官方词条「攻击目标所在横排最后1位精灵」：先按当前策略选基础目标，再取同横排最后位
            # （A 侧前排为每行最右，最后位为每行最左；B 侧前排为每行最左，最后位为每行最右）。
            if self.policy == "random":
                base = self.rng.choice(foes)
            elif self.policy == "column":
                col = att.cell % 3
                same_col = [f for f in foes if f.cell % 3 == col]
                base = (min(same_col, key=lambda f: (f.cell // 3, f.cell))
                        if same_col else self.rng.choice(foes))
            else:
                base = min(foes, key=key_single)
            row = [f for f in foes if f.cell // 3 == base.cell // 3]
            return [max(row, key=lambda f: f.cell) if base.side == "B"
                    else min(row, key=lambda f: f.cell)]

        if mode is None and self.policy == "random":
            # 实战中「攻击1位精灵」的未指定目标在存活敌方间随机；按固定种子从 self.rng 抽取，保证可复现
            if n <= 1:
                return [self.rng.choice(foes)]
            pool = list(foes)
            self.rng.shuffle(pool)
            return pool[:max(1, min(n, len(pool)))]

        if mode is None and self.policy == "column":
            # 服务端日志观测：无特殊索敌模式的单体攻击优先同列站位最前者（x 相同、y 小到大），
            # 同列无存活目标时在存活敌方间随机（按固定种子可复现）。
            col = att.cell % 3
            same_col = [f for f in foes if f.cell % 3 == col]
            if n <= 1:
                if same_col:
                    return [min(same_col, key=lambda f: (f.cell // 3, f.cell))]
                return [self.rng.choice(foes)]
            if same_col:
                front = sorted(same_col, key=lambda f: (f.cell // 3, f.cell))[:max(1, n)]
                rest = [f for f in foes if f not in front]
                if len(front) < max(1, n):
                    self.rng.shuffle(rest)
                    front += rest[:max(1, n) - len(front)]
                return front
            pool = list(foes)
            self.rng.shuffle(pool)
            return pool[:max(1, min(n, len(pool)))]

        if mode == "lowest_power_enemy":
            return sorted(foes, key=lambda f: (f.power, f.cell))[:max(1, n)]

        if mode == "highest_power_enemy":
            return sorted(foes, key=lambda f: (-f.power, f.cell))[:max(1, n)]
        if mode == "lowest_hp_enemy":
            return sorted(foes, key=lambda f: (f.hp, f.cell))[:max(1, n)]

        if mode == "enemy_last":
            return sorted(foes, key=lambda f: -f.cell)[:max(1, n)]

        if mode == "prefer_active":
            # 优先攻击可以行动（无无法行动）的精灵
            return sorted(foes, key=lambda f: (1 if f.stun > 0 else 0,) + key_single(f))[:max(1, n)]

        if mode == "all":
            return list(foes)

        if mode == "front_each_row":
            out = []
            for r in range(3):
                row = [f for f in foes if f.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda f: f.cell))
            return out

        if n <= 1:
            return [min(foes, key=key_single)]

        if mode == "row":
            # 同一横排，最多 n 位
            rows = {}
            for f in foes:
                rows.setdefault(f.cell // 3, []).append(f)
            best_row, best_key = None, None
            for r, fs in rows.items():
                fs_sorted = sorted(fs, key=key_single)[:n]
                k = (sum(x.eff() for x in fs_sorted), r)
                if best_key is None or k < best_key:
                    best_key, best_row = k, fs_sorted
            return best_row

        if mode == "col":
            # 同一纵列，最多 n 位
            cols = {}
            for f in foes:
                cols.setdefault(f.cell % 3, []).append(f)
            best_col, best_key = None, None
            for c, fs in cols.items():
                fs_sorted = sorted(fs, key=key_single)[:n]
                k = (sum(x.eff() for x in fs_sorted), c)
                if best_key is None or k < best_key:
                    best_key, best_col = k, fs_sorted
            return best_col

        if mode == "adjacent":
            # 主目标 + 离主目标最近的其余目标
            first = min(foes, key=key_single)
            fr, fc = first.cell // 3, first.cell % 3
            rest = sorted([f for f in foes if f.uid != first.uid],
                          key=lambda f: (abs(f.cell // 3 - fr) + abs(f.cell % 3 - fc), f.eff(), f.cell))
            return [first] + rest[:max(0, n - 1)]

        return sorted(foes, key=key_single)[:n]

    # ---------------- 概率掷骰 ----------------
    def _roll_chance(self, kind: str, prob: float) -> bool:
        """按固定种子掷骰：prob<=0 必失败，prob>=1 必成功，其余走 Battle.rng。

        概率属性口径：攻击方概率 - 受击方对应概率，结果截断到 [0, 1]。
        """
        p = max(0.0, min(1.0, float(prob)))
        if p <= 0.0:
            return False
        if p >= 1.0 - 1e-12:
            return True
        self.chance_rolls[kind][0] += 1
        ok = self.rng.random() < p
        if ok:
            self.chance_rolls[kind][1] += 1
        return ok

    # ---------------- 伤害 ----------------
    def _damage(self, att: Unit, dfd: Unit, skill: dict, crit: bool = False) -> float:
        use = skill.get("use", "pa")
        atk = att.st[use]
        dfn = dfd.st["pd" if use == "pa" else "md"]
        raw = max(0.0, atk - dfn) * float(skill["mult"]) + 0.05 * atk
        flat = sum(v for k, v, until in att.mods
                   if k == "flat" and (until is None or self.round <= until))
        flat_taken = sum(v for k, v, until in dfd.mods
                         if k == "flat_taken" and (until is None or self.round <= until))
        flat = max(0.0, flat - flat_taken)
        if flat:
            raw += float(skill["mult"]) * 100.0 * flat
        k = elem_mult(att.attr, dfd.attr)
        if k < 1.0 and att.spec.get("no_disadvantage"):
            k = 1.0
        k *= max(0.05, 1.0 + att.mod_sum("dealt", self.round)
                 + sum(v for kk, v, h in att.hit_mods if kk == "dealt" and h > 0))
        # [受伤降低] 等减伤叠加后按原文上限 60% 生效（受伤倍率不得低于 0.4）。
        k *= max(0.4, 1.0 + dfd.mod_sum("taken", self.round)
                 + sum(v for kk, v, h in dfd.hit_mods if kk == "taken" and h > 0))
        if crit:
            # 暴击：基础 2 倍 + 本次出手快照的暴伤提升
            k *= 2.0 + float(att.used.get("_crit_bonus_this_action", 0.0))
        return raw * k

    def _consume_immune(self, dfd: Unit, att: Unit, mult: float, tag: str) -> None:
        """消耗 1 层免疫：记录累计免疫倍率（满 600% 触发一次）并触发 immune_triggered。"""
        dfd.immune -= 1
        self._log(f"R{self.round} {att.name}→{dfd.name} {tag}")
        self.immune_pool[dfd.side] = self.immune_pool.get(dfd.side, 0.0) + float(mult) * 100.0
        self._fire("immune_triggered", dfd, {"attacker": att, "mult": mult})
        while self.immune_pool[dfd.side] >= 600.0:
            self.immune_pool[dfd.side] -= 600.0
            for a in self.by_side[dfd.side]:
                if a.alive:
                    self._fire("immune_pool_full", a, {"src": dfd})
        sm = self._soul_master(dfd.side)
        cfg = sm.soul_cfg if (sm and sm.alive and sm.soul_cfg) else None
        pool_cfg = cfg.get("immune_pool") if cfg else None
        if pool_cfg:
            thr = float(pool_cfg.get("threshold", 600))
            gain = int(pool_cfg.get("soul_gain", 0))
            self.soul_immune_pool[dfd.side] = self.soul_immune_pool.get(dfd.side, 0.0) + float(mult) * 100.0
            while self.soul_immune_pool[dfd.side] >= thr:
                self.soul_immune_pool[dfd.side] -= thr
                if gain:
                    self._gain_soul(dfd.side, gain, sm)
                self._fire("soul_immune_pool_full", sm, {"src": dfd})

    def _hit(self, att: Unit, dfd: Unit, skill: dict, kind: str = "normal") -> bool:
        if not dfd.alive:
            return False
        if skill.get("no_damage"):
            self._log(f"R{self.round} {att.name} [{skill.get('label', '')}] 辅助（无攻击伤害）")
            return False
        mult = float(skill["mult"])
        elem = elem_mult(att.attr, dfd.attr)
        # 闪避：受击方闪避率 - 攻击方命中率；闪避成功则本次攻击完全落空
        dodge_chance = float(dfd.chance.get("dodge_rate", 0.0)) - float(att.chance.get("hit_rate", 0.0))
        if not skill.get("ignore_dodge") and self._roll_chance("dodge", dodge_chance):
            self._log(f"R{self.round} {att.name}[{att.side}{att.cell}]→{dfd.name}[{dfd.side}{dfd.cell}] 闪避")
            return False
        # 免疫（次数盾）
        if dfd.immune > 0:
            self._consume_immune(dfd, att, mult, "被免疫")
            return False
        # 受击前触发（如 药郎 [渡劫金丹]：倍率≥400% 则获得免疫）
        bctx = {"attacker": att, "defender": dfd, "mult": mult, "elem": elem}
        self._fire("before_damage", dfd, bctx)
        # 全队受击前触发（如 坎德尔 [烛烬永燃]：己阵精灵受到伤害前…）
        for a in self.by_side[dfd.side]:
            if a.alive:
                self._fire("ally_before_damage", a, bctx)
        blocked = bool(dfd.used.pop("_blocked_this_hit", 0))
        if not blocked:
            block_chance = float(dfd.chance.get("block_rate", 0.0)) - float(att.chance.get("pierce_rate", 0.0))
            blocked = self._roll_chance("block", block_chance)
        if dfd.immune > 0:
            self._consume_immune(dfd, att, mult, "被免疫(受击前获得)")
            return False

        # 暴击：显式[暴击蓄力·100%]必暴；否则按攻击方暴击率 - 受击方防暴率掷骰
        crit = bool(att.used.get("_crit_guaranteed_this_action"))
        if not crit:
            crit_chance = float(att.chance.get("crit_rate", 0.0)) - float(dfd.chance.get("anti_crit_rate", 0.0))
            crit = self._roll_chance("crit", crit_chance)
        dmg = self._damage(att, dfd, skill, crit=crit)
        if dfd.hit_guards:
            keep = []
            for g in dfd.hit_guards:
                if g["hits"] <= 0:
                    continue
                dmg *= (1.0 - g["reduce"])
                g["hits"] -= 1
                self._log(f"R{self.round} {dfd.name}[{dfd.side}] 受击守卫减伤 {g['reduce']:.0%}（剩 {g['hits']} 次）")
                if g["soul_drain"]:
                    self._gain_soul(att.side, -g["soul_drain"], dfd)
                if g["hits"] > 0:
                    keep.append(g)
            dfd.hit_guards = keep
        if blocked:
            dmg *= 0.5
        hemi_owner = None
        if att.side == "A" and dfd.side == "B" and mult <= 2.0 + 1e-9:
            for x in self.by_side["B"]:
                if x.flags.get("骸笔成界", 0) and self.round <= int(x.used.get("_hemi_until", 0) or 0):
                    hemi_owner = x
                    break
        if hemi_owner is not None:
            hemi_owner.used["_hemi_absorbed"] = float(hemi_owner.used.get("_hemi_absorbed", 0.0)) + dmg
            self._log(f"R{self.round} [骸笔成界] 吞噬 {att.name}→{dfd.name} 的 {dmg:,.0f} 伤害（累计 {hemi_owner.used['_hemi_absorbed']:,.0f}）")
            dmg = 0.0
        self._record_damage(att.side, dmg)
        # 受到致命伤害前（如 [虚构灵力]：获得 200 万点灵盾值）
        if dfd.hp + dfd.shield + 1e-6 < dmg:
            fctx = {"attacker": att, "defender": dfd, "mult": mult,
                    "incoming": dmg, "skill": skill, "kind": kind}
            self._fire("before_fatal", dfd, fctx)
            for a in list(self.by_side[dfd.side]):
                if a.alive:
                    self._fire("team_before_fatal", a, fctx)
        if att.hit_mods:
            for hm in att.hit_mods:
                if hm[0] == "dealt":
                    hm[2] -= 1
            att.hit_mods = [hm for hm in att.hit_mods if hm[2] > 0]
        absorbed = min(dfd.shield, dmg)
        dfd.shield -= absorbed
        rest = dmg - absorbed
        dfd.hp -= rest
        self._check_focus_removal(dfd)
        if dfd.hit_mods:
            for hm in dfd.hit_mods:
                hm[2] -= 1
            dfd.hit_mods = [hm for hm in dfd.hit_mods if hm[2] > 0]
        tags = (" 暴击" if crit else "") + (" 格挡" if blocked else "")
        self._log(f"R{self.round} {att.name}[{att.side}{att.cell}]→{dfd.name}[{dfd.side}{dfd.cell}] "
                  f"x{mult:g} dmg={dmg:,.0f} (盾{absorbed:,.0f}) hp={max(0, dfd.hp):,.0f}/{dfd.max_hp:,.0f}{tags}")
        if self.wanhua and att.side == "A" and dfd.side == "B" and elem <= 1.0:
            # 规则4：敌阵精灵受到非克制攻击后获得1点[心象]
            self._wanhua_add_heart(1)
        if elem > 1.0:
            # 属性克制的攻击伤害累计（究：通灵魂 / 降敌阵魂）
            att.used["_counter_acc"] = att.used.get("_counter_acc", 0.0) + mult * 100.0
            self.counter_pool[att.side] += mult * 100.0
            sm = self._soul_master(att.side)
            cs = (sm.soul_cfg or {}).get("counter_soul") if (sm and sm.alive) else None
            if cs:
                per = float(cs["per"])
                while self.counter_pool[att.side] >= per:
                    self.counter_pool[att.side] -= per
                    self._gain_soul(att.side, int(cs["gain"]), sm)
        if dfd.hp <= 0:
            self._kill(dfd, att)
        if dfd.alive:
            # [免疫之力] 等：累计失去 1 个生命上限的生命值触发一次
            pool = float(dfd.used.get("_loss_pool", 0.0)) + max(0.0, rest)
            while dfd.alive and pool >= dfd.max_hp:
                pool -= dfd.max_hp
                self._fire("loss_pool_full", dfd, {"loss": rest})
            dfd.used["_loss_pool"] = pool
            self._fire("after_damaged", dfd,
                       {"attacker": att, "elem": elem, "kind": kind, "skill": skill, "mult": mult,
                        "hp_loss": rest, "blocked": blocked})
        dctx = {"attacker": att, "defender": dfd, "elem": elem, "kind": kind, "skill": skill,
                "mult": mult, "hp_loss": rest, "blocked": blocked}
        for a in self.by_side[dfd.side]:
            if a.alive:
                self._fire("ally_damaged", a, dctx)
        if att.alive:
            hctx = {"target": dfd, "attacker": att, "kind": kind, "skill": skill,
                    "mult": mult, "elem": elem, "hp_loss": rest, "crit": bool(crit)}
            self._fire("after_hit", att, hctx)
            for a in list(self.by_side[att.side]):
                if a.alive:
                    self._fire("team_after_hit", a, hctx)
        return True

    def _first_death_soul(self, u: Unit) -> None:
        """己阵首次死亡 → 通灵之魂 +2（即使本次由死亡复生立即救回也触发）。"""
        sm = self._soul_master(u.side)
        if not sm or u.first_death:
            return
        u.first_death = True
        gain = 2
        if u.flags.get("轮回止境", 0) > 0 and u.flags.get("轮回跃境", 0) > 0:
            # [轮回止境] 与 [轮回跃境] 相抵消：均消耗，回魂仍为 2
            u.flags["轮回止境"] -= 1
            u.flags["轮回跃境"] -= 1
        elif u.flags.get("轮回止境", 0) > 0:
            u.flags["轮回止境"] -= 1
            gain = 0
        elif u.flags.get("轮回跃境", 0) > 0:
            u.flags["轮回跃境"] -= 1
            gain = 4
        if gain:
            self._gain_soul(u.side, gain, u)

    def _kill(self, u: Unit, killer: Optional[Unit] = None) -> None:
        if not u.alive:
            return
        # 首次死亡回魂在复活分支前结算：死亡复生立即救回仍属于首次死亡
        self._first_death_soul(u)
        # 复活（死亡复生 / 天命技复活）
        for rv in u.revives:
            if rv.get("times", 0) > 0:
                rv["times"] -= 1
                u.alive = True
                u.hp = max(1.0, u.max_hp * float(rv["pct"]))
                u.shield = 0.0
                u.dots.clear()
                u.focus_until = None
                u.focus_src = None
                u.focus_remove_below = None
                u.focus_remove_shield = None
                u.taunt = 0
                u.stun = 0
                u.confuse = 0
                self._log(f"R{self.round} {u.name}[{u.side}] 复活 ({rv['pct']:.0%}, 剩 {rv['times']} 次)")
                self._fire("after_revive", u)
                return
        u.alive = False
        u.hp = 0.0
        u.shield = 0.0
        for x in self.units:
            if not x.flags.get("噬神灵界", 0):
                continue
            if int(x.used.get("_tunshi_deaths", 0)) >= 4:
                continue
            x.used["_tunshi_deaths"] = int(x.used.get("_tunshi_deaths", 0)) + 1
            x.flags["吞噬灵力"] = int(x.flags.get("吞噬灵力", 0)) + 1
            if int(x.flags.get("吞噬灵力", 0)) >= 5:
                x.flags["吞噬灵力"] = int(x.flags["吞噬灵力"]) - 2
                x.used["_hemi_until"] = max(int(x.used.get("_hemi_until", 0) or 0), self.round + 2)
                x.flags["骸笔成界"] = 1
                self._log(f"R{self.round} {x.name}[{x.side}] 消耗2点[吞噬灵力]令己阵获得[骸笔成界]（至 R{x.used['_hemi_until']}）")
        for cu in self.contracts_by_owner.get(u.sid, []):
            if cu.alive:
                cu.alive = False
                cu.hp = 0.0
                cu.shield = 0.0
                self._log(f"R{self.round} {cu.name}[{cu.side}] 随契约主人阵亡")
        u.focus_until = None
        u.focus_src = None
        u.focus_remove_below = None
        u.focus_remove_shield = None
        u.taunt = 0
        u.confuse = 0
        for x in self.units:            # 「死亡时移除」的[集中·全体]
            if x.focus_src == u.uid:
                x.focus_until = None
                x.focus_src = None
                x.focus_remove_below = None
                x.focus_remove_shield = None
        self._log(f"R{self.round} {u.name}[{u.side}] 阵亡")
        if (u.side == "B" and u.flags.get("敌标记", 0)
                and isinstance(getattr(self, "_lczl_rule", None), dict)
                and not self._lczl_reduction_released):
            self._lczl_reduction_released = True
            rel = float(self._lczl_rule.get("marked_death_release", 0.15) or 0.15)
            for e in self.by_side["B"]:
                if e.alive:
                    e.mods.append(("taken", rel, None))
            self._log(f"R{self.round} 规则：敌阵标记精灵首次阵亡，敌阵减伤降低 {rel:.0%}")
        # 阵亡者身上带[因缘果报]等标记时，给同阵持有 flag_death_gain 配置的友军发层数
        for a in self.by_side[u.side]:
            cfg = a.spec.get("flag_death_gain") if a.alive else None  # type: ignore[attr-defined]
            if not cfg:
                continue
            fname = cfg.get("flag", "")
            if u.flags.get(fname, 0) > 0 and not u.used.get("fdg:" + fname):
                u.used["fdg:" + fname] = 1
                a.flags[cfg["name"]] = a.flags.get(cfg["name"], 0) + int(cfg.get("per", 1))
        for x in self.foes(u):
            self._fire("enemy_death", x, {"dead": u, "killer": killer})
        for x in self.by_side[u.side]:
            if x.alive:
                self._fire("ally_death", x, {"dead": u, "killer": killer})
        self._fire("on_death", u)

    # ---------------- 回合 ----------------
    def _opening_turn_kind(self, u: Unit) -> str:
        """首次行动的气势判定：服务端日志实际气势优先，其次星神开局势能/回气储备。

        标准被动/原文含「大回合开始时（自身）恢复满气势（第 1 大回合除外）」的精灵，
        从第 2 大回合起即使首次主行动也按满气势超杀。
        """
        need = 100  # 超杀统一 100 气势；神攻 150 是气势上限，不是超杀门槛
        if self.round >= 2 and u.round_start_full_vigour:
            return "super"
        if u.flags.get("初始气势") is not None:
            if int(u.flags["初始气势"]) >= need:
                return "super"
            if u.flags.get("回气储备", 0) > 0:
                u.flags["回气储备"] -= 1
                return "super"
            return "normal"
        if u.flags.get("开局势能", 0) > 0:
            if 50 + u.flags["开局势能"] >= need:
                return "super"
        if u.flags.get("回气储备", 0) > 0:
            u.flags["回气储备"] -= 1   # [回气储备]：出手前气势不足 100 则恢复至 100 → 第 1 回合也能超杀
            return "super"
        return "normal"

    def _next_cycle_unit(self, side: str) -> Optional[Unit]:
        """cycle 模式：按站位顺序轮转取该侧下一位存活主行动单位。"""
        order = sorted(self.by_side[side], key=lambda x: x.cell)
        if not order:
            return None
        cur = int(self.turn_cursor.get(side, 0))
        for off in range(len(order)):
            u = order[(cur + off) % len(order)]
            if u.alive and not u.untargetable:
                self.turn_cursor[side] = (cur + off + 1) % len(order)
                return u
        self.turn_cursor[side] = cur
        return None

    def _apply_holy_avatar_pending(self, u: Unit) -> None:
        """[圣像现世]：让敌阵下 1 位出手精灵获得 1 次[圣像附身]；可消耗 480[抵抗之力]无效。"""
        q = self.pending_holy_avatar.get(u.side) or []
        if not q:
            return
        item = q.pop(0)
        if isinstance(item, dict):
            src_uid = item.get("src")
            cost = float(item.get("resist_cost", 480))
            applied_round = int(item.get("round", self.round))
        else:
            src_uid = item
            cost = 480.0
            applied_round = self.round
        if self.round > applied_round + 1:
            self._log(f"R{self.round} {u.name}[{u.side}] 的[圣像附身]已超过1个完整回合失效")
            return
        have = float(u.flags.get("抵抗之力", 0) or 0)
        if have + 1e-6 >= cost:
            u.flags["抵抗之力"] = have - cost
            self._log(f"R{self.round} {u.name}[{u.side}] 消耗 {cost:g} [抵抗之力]令[圣像附身]无效（剩 {have - cost:g}）")
            return
        u.flags["圣像附身"] = int(u.flags.get("圣像附身", 0)) + 1
        u.used["_holy_avatar_src"] = src_uid
        self._log(f"R{self.round} {u.name}[{u.side}] 获得[圣像附身]（来源 uid={src_uid}）")

    def _grant_holy_link(self, t: Unit) -> None:
        if self.link_gained[t.side] < 4:
            self.link_gained[t.side] += 1
            t.used["_links"] = t.used.get("_links", 0) + 1
            self._log(f"R{self.round} {t.name}[{t.side}] 获得[连携]")

    def _do_holy_avatar_turn(self, u: Unit, main: bool = False) -> None:
        """[圣像附身]完整出手：出手无效果；出手后按正式服词条结算修伯里斯与强化。"""
        if int(u.flags.get("圣像附身", 0)) > 0:
            u.flags["圣像附身"] = int(u.flags.get("圣像附身", 0)) - 1
        src_uid = u.used.pop("_holy_avatar_src", None)
        if main:
            self.action_trace.append({
                "round": self.round, "side": u.side, "cell": u.cell,
                "sid": u.sid, "name": u.name, "kind": "holy_avatar",
            })
        # 根据「己阵化身为无面圣像的次数」结算（按附身目标所在阵营计数）
        cnt = int(self.holy_avatar_counts.get(u.side, 0)) + 1
        self.holy_avatar_counts[u.side] = cnt
        self._log(f"R{self.round} {u.name}[{u.side}] [圣像附身] 化身无面圣像（该侧第 {cnt} 次）：出手无效果")
        src = None
        for x in self.units:
            if x.uid == src_uid:
                src = x
                break
        if src is not None:
            # 灵初修伯里斯令自身受到自身350%双攻最大值的毁灭伤害（可被[禁忌领域]转移）
            dmg = src.top_atk() * 3.5
            target = src
            if src.alive:
                target = self._taboo_true_damage_target(src, src) or src
                if target is not src:
                    owner = self._taboo_owner()
                    if owner:
                        self._taboo_accum_add(owner, "value", dmg)
                self._record_damage(src.side, dmg)
                absorbed = min(target.shield, dmg)
                target.shield -= absorbed
                target.hp -= (dmg - absorbed)
                self._check_focus_removal(target)
                self._log(f"R{self.round} {src.name}[{src.side}] 自身毁灭伤害→{target.name} {dmg:,.0f} hp={max(0.0, target.hp):,.0f}")
                if target.hp <= 0:
                    self._kill(target, src)
            if src.alive:
                # 若修伯里斯释放了[禁忌领域]，领域额外延长1个完整回合
                if self._taboo_active(src.side):
                    self.taboo_until[src.side] = int(self.taboo_until.get(src.side, 0)) + 1
                    self._log(f"R{self.round} [圣像附身] [禁忌领域]延长1回合（至 R{self.taboo_until[src.side]}）")
                # 按己阵化身为无面圣像次数给修伯里斯强化（仅第1/2/3次）
                if cnt == 1:
                    src.chance["crit_rate"] = round(float(src.chance.get("crit_rate", 0.0)) + 0.30, 6)
                    self._log(f"R{self.round} [圣像附身]第1次：{src.name}[{src.side}] 暴击率提升30%")
                elif cnt == 2:
                    src.used["_inspire_add"] = float(src.used.get("_inspire_add", 0.0)) + 4.0
                    self._log(f"R{self.round} [圣像附身]第2次：{src.name}[{src.side}] 获得[战意激增·400%]")
                elif cnt == 3:
                    amt = src.base_life * 0.5
                    before_hp = src.hp
                    src.hp = min(src.max_hp, src.hp + amt)
                    self._log(f"R{self.round} [圣像附身]第3次：{src.name}[{src.side}] 恢复50%基础生命 + 获得[连携]")
                    if src.hp > before_hp + 1e-9:
                        self._fire("after_heal", src, {"src": src})
                    self._grant_holy_link(src)
                else:
                    self._log(f"R{self.round} [圣像附身]第{cnt}次：正式服词条只定义第1/2/3次强化，后续不重复结算")
        u.acted_round = self.round
        self.act_count[u.side] = self.act_count.get(u.side, 0) + 1

    def _take_turn(self, u: Unit, main: bool = False, force_kind: Optional[str] = None) -> None:
        if self._deadline_hit() or not u.alive:
            return
        if u.stun > 0:
            u.stun -= 1
            self._log(f"R{self.round} {u.name}[{u.side}] 无法行动（剩余 {u.stun}）")
            return
        self._apply_holy_avatar_pending(u)
        if int(u.flags.get("圣像附身", 0)) > 0:
            self._do_holy_avatar_turn(u, main=main)
            return
        # 实测服务端战报（灵初正理）：[轮回] 标记只用于记录“已获得过”，
        # 被标记的己阵非通灵师仍会正常出手，不能在这里跳过行动。
        if force_kind in ("normal", "super"):
            kind = force_kind
        elif self.turn_mode == "cycle":
            if u.used.get("_main_turns", 1) <= 1:
                kind = self._opening_turn_kind(u)
            else:
                kind = "super"
        else:
            kind = "super" if self.round >= 2 else "normal"
            if kind == "normal" and self.round <= 1:
                kind = self._opening_turn_kind(u)
        if kind == "super" and u.flags.get("超杀封印", 0) > 0:
            u.flags["超杀封印"] -= 1   # [超杀封印]：本次出手只能释放普攻
            self._log(f"R{self.round} {u.name}[{u.side}] [超杀封印] 改为释放普攻")
            kind = "normal"
        if main:
            self.action_trace.append({
                "round": self.round, "side": u.side, "cell": u.cell,
                "sid": u.sid, "name": u.name, "kind": kind,
            })
        reserved = False
        if u.flags.get("连携储备", 0) > 0:   # [连携储备]：下 1 次出手后，获得[连携]
            u.flags["连携储备"] -= 1
            reserved = True
        skill = self._skill_for(u, kind)
        assumptions = u.spec.get("model_assumptions") or []
        if assumptions and not skill.get("no_damage"):
            self.assumption_uses.append({
                "round": self.round, "side": u.side, "cell": u.cell,
                "modelSid": str(u.spec.get("_model_sid") or u.sid),
                "name": u.name, "kind": kind, "mainTurn": bool(main),
                "alreadyActedThisRound": u.acted_round == self.round,
                "assumptions": [str(x) for x in assumptions],
            })
        elite_strike = bool(self.wanhua and "精英狩猎" in (self.stage.get("modes") or [])
                            and u is self.elite)
        if elite_strike:
            skill = dict(skill)
            skill.update({"label": "精英狩猎·横排首位", "use": "pa", "targets": 3,
                          "split_total": 18.0})
        if u.flags.get("纵列强击", 0) > 0:
            # [纵列强击]：下 1 次出手改为攻击 1 纵列，合计造成 300% 伤害
            u.flags["纵列强击"] -= 1
            skill = dict(skill)
            skill.update({"targets": 3, "mode": "col", "split_total": 3.0})
        insp = float(u.used.pop("_inspire_add", 0.0) or 0.0)
        if insp:
            skill = dict(skill)
            skill["mult"] = float(skill.get("mult", 1.0)) + insp
            self._log(f"R{self.round} {u.name}[{u.side}] [战意激增] 本次攻击倍率 +{insp:g} → {skill['mult']:g}")
        u.used["_counter_acc"] = 0.0
        if u.confuse > 0:
            # [灵力迷惑]：本次出手的全部目标改为自身
            u.confuse -= 1
            self._log(f"R{self.round} {u.name}[{u.side}] [灵力迷惑] 改为攻击自身")
            targets = [u]
        elif elite_strike:
            # 万化唯心规则3：敌阵精英每次出手固定攻击己阵各横排首位
            targets = self._row_fronts("A")
            self._log(f"R{self.round} {u.name}[{u.side}{u.cell}] 精英狩猎：攻击己阵各横排首位（合计1800%）")
            self._fire("before_act", u, {"skill": skill, "kind": kind,
                                         "target": targets[0] if targets else None,
                                         "targets": list(targets)})
        else:
            targets = self._pick_targets(u, skill)
            self._fire("before_act", u, {"skill": skill, "kind": kind,
                                         "target": targets[0] if targets else None,
                                         "targets": list(targets)})
            targets = self._pick_targets(u, skill)  # before_act 可能改了状态（如[嘲讽]），重取
        for a in self.by_side[u.side]:
            if a.alive:
                self._fire("ally_before_act", a, {"actor": u, "targets": list(targets),
                                                  "skill": skill, "kind": kind})
        # 本次完整出手的显式必暴/暴伤提升快照（同类[暴击蓄力]只取数值最高 1 个）。
        # chance.crit_rate 的随机暴击在每次命中时按固定种子单独掷骰，并受目标防暴率抵扣。
        crit_guaranteed = any(float(v) >= 1.0 - 1e-9 for v in u.crit_charge)
        u.used["_crit_guaranteed_this_action"] = 1 if crit_guaranteed else 0
        u.used["_crit_bonus_this_action"] = sum(float(v) for v in u.crit_dmg_bonus)
        u.crit_charge.clear()
        u.crit_dmg_bonus.clear()
        pre_hp = {t.uid: t.hp for t in targets}
        n_targets = len(targets)
        all_targets = n_targets > 0 and n_targets >= len(self.foes(u))
        sk = skill
        if skill.get("split_total") and targets:
            sk = dict(skill)
            sk["mult"] = float(skill["split_total"]) / len(targets)
        fjmf_x = None
        tdfm_x = None
        orig_mult = float(sk["mult"])
        if u.flags.get("焚烬封魔", 0) > 0:
            # [焚烬封魔]：本次攻击倍率降低至 100%，攻击后令目标受 原倍率×100% 双攻最大值毁灭伤害
            u.flags["焚烬封魔"] -= 1
            if sk is skill:
                sk = dict(sk)
            fjmf_x = orig_mult
            sk["mult"] = 1.0
        if u.flags.get("天道封魔", 0) > 0:
            # [天道封魔]：攻击前倍率降至 100%，攻击后按自身属性结算（神光/火/幻毁灭伤害；
            # 神草/灵/水生命补给；神无极/暗降敌阵通灵之魂）
            u.flags["天道封魔"] -= 1
            if sk is skill:
                sk = dict(sk)
            tdfm_x = orig_mult
            sk["mult"] = 1.0
        n_hits = max(1, int(sk.get("hits", 1)))
        attacked: list[Unit] = []
        attacked_uids: set[int] = set()
        hit_uids: set[int] = set()
        for hit_idx in range(n_hits):
            if self._deadline_hit():
                return
            if hit_idx > 0:
                # 连续出手：每次命中前重新选目标（前一击击杀后转火）
                targets = self._pick_targets(u, sk)
                if not targets:
                    break
            for t in targets:
                if self._deadline_hit() or not u.alive:
                    break
                landed = self._hit(u, t, sk, kind)
                if landed:
                    hit_uids.add(t.uid)
                if landed and t.alive and t.uid not in attacked_uids:
                    attacked_uids.add(t.uid)
                    attacked.append(t)
                if self.deadline_exceeded:
                    return
        if self._deadline_hit():
            return
        for t in attacked:
            if t.alive:
                self._fire("after_attacked", t, {"attacker": u, "kind": kind, "skill": sk})
        if elite_strike:
            # 规则3：出手后若任一受击精灵血量不足受击前的75% → +2[心象]，否则 +1
            low = any(t.hp < 0.75 * pre_hp.get(t.uid, t.hp) - 1e-6 for t in targets)
            self._wanhua_add_heart(2 if low else 1)
        if fjmf_x is not None:
            for t in targets:
                if not t.alive:
                    continue
                orig_t = t
                t = self._taboo_true_damage_target(t, u)
                if t is None or not t.alive:
                    continue
                dmg = u.top_atk() * fjmf_x
                if t is not orig_t:
                    self._taboo_accum_add(orig_t.side, "value", dmg)
                self._record_damage(u.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._log(f"R{self.round} {u.name} [焚烬封魔]毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                if t.hp <= 0:
                    self._kill(t, u)
        if tdfm_x is not None and u.alive:
            delta_pct = round((tdfm_x - 1.0) * 100.0)
            if delta_pct > 0:
                if u.attr in ("神光", "神火", "神幻"):
                    dmg = u.top_atk() * delta_pct / 100.0
                    for t in targets:
                        if not t.alive:
                            continue
                        orig_t = t
                        t = self._taboo_true_damage_target(t, u)
                        if t is None or not t.alive:
                            continue
                        if t is not orig_t:
                            self._taboo_accum_add(orig_t.side, "value", dmg)
                        self._record_damage(u.side, dmg)
                        absorbed = min(t.shield, dmg)
                        t.shield -= absorbed
                        t.hp -= (dmg - absorbed)
                        self._log(f"R{self.round} {u.name} [天道封魔]毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                        if t.hp <= 0:
                            self._kill(t, u)
                elif u.attr in ("神草", "神灵", "神水"):
                    self.pending_heals_flat.append(
                        [u.uid, u.uid, delta_pct * 20000.0, self.round + 1])
                elif u.attr in ("神无极", "神暗"):
                    xs = int(delta_pct * 0.02)
                    if xs > 0:
                        self._gain_soul("B" if u.side == "A" else "A", -xs, u)
        if u.flags.get("wide_strike", 0) > 0:
            # [广域打击·N] 持续 1 次出手：无论数值多少，本次出手后整体消耗
            u.flags["wide_strike"] = 0
        u.acted_round = self.round
        self.act_count[u.side] = self.act_count.get(u.side, 0) + 1
        for a in self.by_side[u.side]:
            if a.alive:
                self._fire("team_act", a, {"actor": u})
        if kind == "super":
            sk = f"_supers:{self.round}"
            u.used[sk] = u.used.get(sk, 0) + 1
        self._fire("after_act", u, {"skill": skill, "kind": kind,
                                    "target": targets[0] if targets else None,
                                    "targets": list(targets), "hitUids": set(hit_uids)})
        sm_act = self._soul_master(u.side)
        if sm_act and sm_act.soul_cfg and n_targets:
            cfg_act = sm_act.soul_cfg.get("on_act_target_soul")
            if cfg_act:
                gain = int(cfg_act.get("per_target", 1)) * n_targets
                if n_targets >= int(cfg_act.get("multi_at", 99)):
                    gain += int(cfg_act.get("multi_gain", 0))
                if all_targets:
                    gain += int(cfg_act.get("all_gain", 0))
                if gain:
                    self._gain_soul(u.side, gain, u)
        act_key = f"_acts:{self.round}"
        u.used[act_key] = u.used.get(act_key, 0) + 1
        if (u.soul_master and u.alive and u.soul_cfg
                and "own_after_act" in (u.soul_cfg.get("check_on") or [])
                and not u.in_trans_turn and not u.used.get("_first_act_done")):
            u.used["_first_act_done"] = 1
            self._check_transmigrate(u)
        self._expire_transform(u)
        # [连携储备]：本次出手结束时才转化为[连携]；必须等下一次己阵精灵出手后触发，
        # 不能在本次出手的 _run_links(u) 里立刻自我触发（本阵每大回合合计上限 4 次）。
        # 连击 / 二段连击（额外出手）：每大回合至多 spec.extra_action_cap 次（默认 1）
        cap = int(u.spec.get("extra_action_cap", 1))  # type: ignore[attr-defined]
        key = f"_extra_used:{self.round}"
        while (u.alive and u.flags.get("extra_actions", 0) > 0
               and u.used.get(key, 0) < cap):
            if self._deadline_hit():
                return
            u.used[key] = u.used.get(key, 0) + 1
            u.flags["extra_actions"] -= 1
            self._take_turn(u)
            if self.deadline_exceeded:
                return
        if (self.wanhua and u.side == "B" and u.alive and u is not self.elite
                and u.flags.get("标记", 0) > 0 and self.elite and self.elite.alive
                and self._wanhua_link_round != self.round):
            # 规则4：敌阵标记精灵出手后令精英获得1次[连携]（每个完整回合触发1次）
            self._wanhua_link_round = self.round
            if self.link_gained["B"] < 4:
                self.link_gained["B"] += 1
                self.elite.used["_links"] = self.elite.used.get("_links", 0) + 1
                self._log(f"R{self.round} 标记精灵 {u.name} 出手 → 精英 {self.elite.name} 获得[连携]")
        self._run_links(u)
        if self.deadline_exceeded:
            return
        if reserved and u.alive and self.link_gained[u.side] < 4:
            self.link_gained[u.side] += 1
            u.used["_links"] = u.used.get("_links", 0) + 1
            self._log(f"R{self.round} {u.name}[{u.side}] [连携储备]获得[连携]（下一次己阵精灵出手后触发）")

    def _expire_transform(self, u: Unit) -> None:
        """变身持续 1 次出手：出手结束后还原模型/技能/属性（生命与护盾保持不变）。"""
        if u.used.pop("_transform_fresh", 0):
            return
        snap = u.used.pop("_transform", None)
        if not snap:
            return
        u.spec = snap["spec"]
        u.name = snap["name"]
        u.attr = snap["attr"]
        if isinstance(snap.get("st"), dict):
            u.st = dict(snap["st"])
        for mod in snap.get("removed_mods") or []:
            u.mods.append(mod)
        self._log(f"R{self.round} {u.name}[{u.side}] 变身结束，恢复原形态")

    def _run_links(self, actor: Unit) -> None:
        """[连携]：己阵精灵出手后，立刻出手 1 次。"""
        if self._link_depth > 20 or self._deadline_hit():
            return
        for a in list(self.by_side[actor.side]):
            if self._deadline_hit():
                return
            if a is actor or not a.alive:
                continue
            if a.used.get("_links", 0) > 0:
                a.used["_links"] -= 1
                a.used["_link_turn_round"] = self.round
                self._link_depth += 1
                try:
                    self._take_turn(a)
                finally:
                    self._link_depth -= 1
                if self._over() or self.deadline_exceeded:
                    return

    def _round_start(self) -> None:
        self.link_gained = {"A": 0, "B": 0}
        if isinstance(getattr(self, "_lczl_rule", None), dict):
            self._lczl_round_start()
        for ent in list(self.pending_revives):
            uid, pct, rnd = ent
            if self.round >= rnd:
                self.pending_revives.remove(ent)
                u = self.units[uid]
                if uid in self.contract_uids:
                    continue
                if not u.alive:
                    u.alive = True
                    u.hp = max(1.0, u.max_hp * pct)
                    u.shield = 0.0
                    u.dots.clear()
                    u.focus_until = None
                    u.focus_src = None
                    u.focus_remove_below = None
                    u.focus_remove_shield = None
                    u.taunt = 0
                    u.stun = 0
                    u.confuse = 0
                    self._log(f"R{self.round} {u.name}[{u.side}] 延迟复活 ({pct:.0%})")
                    self._fire("after_revive", u)
        for ent in list(self.pending_heals):
            src_uid, tgt_uid, pct, rnd = ent[:4]
            use_base = bool(ent[4]) if len(ent) > 4 else False
            if self.round >= rnd:
                self.pending_heals.remove(ent)
                src, t = self.units[src_uid], self.units[tgt_uid]
                redirected = False
                if t.alive:
                    mapped = self._taboo_redirect_targets([t], src)
                    if mapped and mapped[0] is not t:
                        t = mapped[0]
                        redirected = True
                heal_base = t.base_life if use_base else src.max_hp
                amt = heal_base * pct
                if not t.alive:
                    t.alive = True
                    t.hp = min(t.max_hp, amt)
                    t.shield = 0.0
                    t.dots.clear()
                    t.focus_until = None
                    t.focus_src = None
                    t.focus_remove_below = None
                    t.focus_remove_shield = None
                    t.taunt = 0
                    t.stun = 0
                    t.confuse = 0
                    self._log(f"R{self.round} {t.name}[{t.side}] 复生 ({amt:,.0f})")
                    self._fire("after_revive", t)
                else:
                    before_hp = t.hp
                    t.hp = min(t.max_hp, t.hp + amt)
                    if redirected:
                        owner = self._taboo_owner()
                        if owner:
                            self._taboo_accum_add(owner, "value", max(0.0, t.hp - before_hp))
                    self._fire("after_heal", t, {"src": src})
                    self._fire_team_after_heal(t, src)
        for ent in list(self.pending_heals_flat):
            src_uid, tgt_uid, amt, rnd = ent
            if self.round >= rnd:
                self.pending_heals_flat.remove(ent)
                src, t = self.units[src_uid], self.units[tgt_uid]
                redirected = False
                if t.alive:
                    mapped = self._taboo_redirect_targets([t], src)
                    if mapped and mapped[0] is not t:
                        t = mapped[0]
                        redirected = True
                if t.alive:
                    before_hp = t.hp
                    t.hp = min(t.max_hp, t.hp + amt)
                    if redirected:
                        owner = self._taboo_owner()
                        if owner:
                            self._taboo_accum_add(owner, "value", max(0.0, t.hp - before_hp))
                    self._fire("after_heal", t, {"src": src})
        # 大回合开始触发按回合开始时的形态快照触发；本回合内被变身的单位不再追加触发新形态的 round_start。
        start_specs = {u.uid: u.spec for u in self.units if u.alive}
        for u in list(self.units):
            if u.alive and u.spec is start_specs.get(u.uid):
                self._fire("round_start", u)
        # [抢占先机]：大回合开始时立刻普攻 1 次（不计入主行动队列）。
        for u in sorted(self.units, key=lambda x: (x.side, x.cell)):
            if not u.alive or u.untargetable:
                continue
            if u.flags.get("抢占先机", 0) <= 0:
                continue
            u.flags["抢占先机"] -= 1
            self._log(f"R{self.round} {u.name}[{u.side}] 触发[抢占先机]立刻普攻")
            self._take_turn(u, main=False, force_kind="normal")
            if self._over() or self._deadline_hit():
                break

    def _lczl_round_start(self) -> None:
        """灵初正理规则：己阵轮回轮转 + 敌阵最低血量回血/连携。"""
        cfg = self._lczl_rule or {}
        if cfg.get("own_mark_enabled", True):
            for u in self.by_side["A"]:
                if u.flags.get("轮回当前", 0):
                    u.flags["轮回当前"] = 0
            cand = [u for u in self.by_side["A"]
                    if u.alive and not u.soul_master and not u.flags.get("轮回历史", 0)]
            # 己阵 A 站位靠后对应高 cell（cell0/1 为前排先手）；从后往前取未轮回的 N 只
            cand.sort(key=lambda x: x.cell, reverse=True)
            for u in cand[:int(cfg.get("own_mark_count", 3) or 3)]:
                u.flags["轮回当前"] = 1
                u.flags["轮回历史"] = 1
                self._log(f"R{self.round} {u.name}[A] 获得[轮回]（记录已获得标记）")
        b_alive = [u for u in self.by_side["B"] if u.alive]
        if b_alive:
            marked = [u for u in b_alive if u.flags.get("敌标记", 0)]
            pool = marked or b_alive
            tgt = min(pool, key=lambda u: (u.hp / max(1.0, u.max_hp), u.cell))
            heal = float(cfg.get("enemy_heal", 0.0) or 0.0)
            if heal > 0:
                before = tgt.hp
                tgt.hp = min(tgt.max_hp, tgt.hp + heal)
                if tgt.hp > before:
                    self._log(f"R{self.round} 规则：{tgt.name}[B] 恢复 {tgt.hp-before:,.0f} 生命")
            tgt.used["_links"] = tgt.used.get("_links", 0) + 1
            self._log(f"R{self.round} 规则：{tgt.name}[B] 获得 1 次[连携]")

    def _round_end(self) -> None:
        # 持续伤害（[热血焚火] 等）
        for u in list(self.units):
            if not u.alive:
                continue
            for d in list(u.dots):
                if self.round > d["until"]:
                    continue
                owner = self.units[d["owner"]]
                dmg = d["ratio"] * owner.top_atk()
                self._record_damage(owner.side, dmg)
                absorbed = min(u.shield, dmg)
                u.shield -= absorbed
                u.hp -= dmg - absorbed
                self._check_focus_removal(u)
                self._log(f"R{self.round} {u.name} 持续伤害 {dmg:,.0f}")
                if u.hp <= 0:
                    self._kill(u)
                    if not u.alive:
                        break
            u.dots = [d for d in u.dots if d["until"] >= self.round]
        # 通灵技：完整回合结束的回魂
        for side in ("A", "B"):
            sm = self._soul_master(side)
            if not sm or not sm.alive or not sm.soul_cfg:
                continue
            cfg = sm.soul_cfg
            if cfg.get("periodic_rounds") and sm.transformed:
                continue
            if "round_end_if_attr_acted" in cfg:
                attrs = cfg["round_end_if_attr_acted"]
                if any(x.acted_round == self.round and x.attr in attrs for x in self.by_side[side]):
                    self._gain_soul(side, int(cfg["round_end_gain"]), sm)
            if "round_end_per_attr" in cfg:
                spec = cfg["round_end_per_attr"]
                cnt = sum(1 for x in self.by_side[side] if x.alive and x.attr == spec["attr"])
                if cnt:
                    self._gain_soul(side, min(cnt, int(spec.get("max", 99))) * int(spec.get("gain", 1)), sm)
            if "round_end_if_tag_acted" in cfg:
                tag = cfg["round_end_if_tag_acted"]
                acted = [x for x in self.by_side[side]
                         if x.acted_round == self.round and tag in x.spec.get("tags", [])]
                if acted:
                    if cfg.get("round_end_gain_each", 0):
                        unowned = [x for x in self.by_side[side]
                                   if x.alive and tag in x.spec.get("tags", [])
                                   and not x.flags.get("幻梦成真", 0)]
                        each_n = len(unowned)
                    else:
                        each_n = 0
                    gain = int(cfg["round_end_gain"]) + int(cfg.get("round_end_gain_each", 0)) * each_n
                    self._gain_soul(side, gain, sm)
            if "round_end_if_role_acted" in cfg:
                spec = cfg["round_end_if_role_acted"]
                roles = spec["roles"] if isinstance(spec["roles"], list) else [spec["roles"]]
                acted = [x for x in self.by_side[side]
                         if x.acted_round == self.round
                         and any(r in x.role for r in roles)]
                if acted:
                    if len(acted) >= int(spec.get("multi_at", 2)):
                        gain = int(spec.get("gain_multi", spec["gain"]))
                    else:
                        gain = int(spec["gain"])
                    self._gain_soul(side, gain, sm)
            if "round_end_balance_buff" in cfg:
                # 完整回合结束后：若有任意该职业精灵出手，统计存活且带正向增伤/减伤 mod 的该职业精灵
                spec = cfg["round_end_balance_buff"]
                role = spec.get("role", "神平衡")
                acted = any(x.acted_round == self.round and role in x.role
                            for x in self.by_side[side])
                if acted:
                    gain = 0
                    for x in self.by_side[side]:
                        if not x.alive or role not in x.role:
                            continue
                        has_dealt = any(k == "dealt" and (until is None or self.round <= until) and v > 0
                                        for k, v, until in x.mods)
                        has_taken = any(k == "taken" and (until is None or self.round <= until) and v < 0
                                        for k, v, until in x.mods)
                        if has_dealt and has_taken:
                            gain += 2
                        elif has_dealt or has_taken:
                            gain += 1
                    if gain:
                        self._gain_soul(side, min(gain, int(spec.get("max", 6))), sm)
            if "round_end_team_actions" in cfg:
                # 按全阵本完整回合合计出手次数分档回魂（tiers 下标为次数，超出取末档）
                spec = cfg["round_end_team_actions"]
                tiers = spec.get("tiers") or []
                if tiers:
                    total_acts = sum(int(x.used.get(f"_acts:{self.round}", 0))
                                     for x in self.by_side[side])
                    gain = int(tiers[min(total_acts, len(tiers) - 1)])
                    if gain:
                        self._gain_soul(side, gain, sm)
            if (cfg.get("periodic_rounds") and not sm.transformed
                    and self.round % int(cfg["periodic_rounds"]) == 0):
                self._do_transmigrate(sm, int(sm.soul))
            if "round_end" in (cfg.get("check_on") or []):
                self._check_transmigrate(sm)
        for u in list(self.units):
            if u.alive:
                self._fire("round_end", u)
        for u in list(self.units):
            if not u.alive:
                self._fire("round_end_dead", u)
        for x in list(self.units):
            if not x.flags.get("骸笔成界", 0):
                continue
            if self.round < int(x.used.get("_hemi_until", 0) or 0):
                continue
            x.flags.pop("骸笔成界", None)
            absorbed_amt = float(x.used.pop("_hemi_absorbed", 0.0) or 0.0)
            cand = [t for t in self.by_side[x.side] if t.alive or t.uid not in self.contract_uids]
            cand.sort(key=lambda t: (0 if not t.alive else 1, -t.power, t.cell))
            for t in cand[:2]:
                amt = x.base_life * 0.3
                if not t.alive:
                    t.alive = True
                    t.hp = min(t.max_hp, amt)
                    t.shield = 0.0
                    self._log(f"R{self.round} [骸笔成界]结束：令阵亡的{t.name}[{t.side}]复活 {amt:,.0f}")
                else:
                    t.hp = min(t.max_hp, t.hp + amt)
                    self._log(f"R{self.round} [骸笔成界]结束：令{t.name}[{t.side}]恢复 {amt:,.0f}")
            drain = int(absorbed_amt // 2_000_000)
            if drain:
                self._gain_soul("A", -drain, x)
                self._log(f"R{self.round} [骸笔成界]结束：吞噬 {absorbed_amt:,.0f} → 降低敌阵 {drain} 点通灵之魂")
        # 未消耗的[圣像附身]最多保留 1 个完整回合
        for sd in ("A", "B"):
            keep = []
            for item in self.pending_holy_avatar.get(sd, []):
                if isinstance(item, dict):
                    if self.round <= int(item.get("round", self.round)):
                        keep.append(item)
                else:
                    keep.append(item)
            self.pending_holy_avatar[sd] = keep
        self._taboo_check_removal()

    def _apply_stage_rule(self) -> None:
        rule = self.stage.get("rule") or {}
        if not rule:
            return
        applied = False
        for buff in rule.get("role_stat_buffs") or []:
            if not isinstance(buff, dict):
                continue
            roles = buff.get("roles") or ([buff.get("role")] if buff.get("role") else [])
            sides = buff.get("sides") or ([buff.get("side")] if buff.get("side") else ["A", "B"])
            stats = [k for k in (buff.get("stats") or STAT_KEYS) if k in STAT_KEYS]
            mult = float(buff.get("mult", 1.0) or 1.0)
            add = float(buff.get("add", 0.0) or 0.0)
            hit = 0
            for side in sides:
                for u in self.by_side.get(side, []):
                    if not any(str(r) in u.role for r in roles):
                        continue
                    for k in stats:
                        u.st[k] = u.st[k] * mult + add
                    hit += 1
            if hit:
                applied = True
                self._log(
                    f"关卡规则生效：{'+'.join(sides)} 方 {'/'.join(roles)} 职业 "
                    f"{','.join(stats)} ×{mult:g}+{add:,.0f}（{hit} 只）")
        own_add = self.stage.get("own_team_stats_add")
        if isinstance(own_add, dict):
            stats_add = {k: float(v or 0) for k, v in own_add.items()
                         if k in STAT_KEYS and k != "speed"}
            if stats_add:
                for u in self.by_side["A"]:
                    for k, v in stats_add.items():
                        u.st[k] += v
                    if "life" in stats_add:
                        u.hp += stats_add["life"]
                applied = True
                shown = ",".join(f"{k}+{v:,.0f}" for k, v in stats_add.items() if v)
                self._log(f"关卡规则生效：己阵全队 {shown}")
        sm = self._soul_master("A")
        if sm and sm.sid in rule.get("soul_skills_sids", []):
            add = rule.get("stats_add", 0)
            if isinstance(add, dict):
                stats_add = {k: float(v or 0) for k, v in add.items() if k in STAT_KEYS}
                for u in self.by_side["A"]:
                    for k, v in stats_add.items():
                        u.st[k] += v
                    if "life" in stats_add:
                        u.hp += stats_add["life"]
                applied = True
                shown = ",".join(f"{k}+{v:,.0f}" for k, v in stats_add.items() if v)
                self._log(f"关卡规则生效：己阵 {shown}")
            else:
                add_f = float(add or 0)
                for u in self.by_side["A"]:
                    for k in STAT_KEYS:
                        if k == "speed":
                            continue
                        u.st[k] += add_f
                    u.hp += add_f
                applied = True
                self._log(f"关卡规则生效：己阵全属性（不含速度） +{add_f:,.0f}")
        cfg = rule.get("lingchu_lunhui")
        if isinstance(cfg, dict):
            self._lczl_rule = dict(cfg)
            self._lczl_reduction_released = False
            add = float(cfg.get("enemy_stat_add", 0.0) or 0.0)
            taken = float(cfg.get("enemy_taken_mod", 0.0) or 0.0)
            marked_ids = {str(x) for x in (cfg.get("enemy_marked_sids") or [])}
            b_alive = [u for u in self.by_side["B"] if u.alive]
            for u in self.by_side["B"]:
                if u.alive:
                    for k in ("pa", "ma", "pd", "md"):
                        u.st[k] += add
                    if taken:
                        u.mods.append(("taken", taken, None))
            marked = [u for u in b_alive if u.sid in marked_ids]
            if not marked and b_alive:
                marked = [min(b_alive, key=lambda x: x.cell)]
            for u in marked:
                u.flags["敌标记"] = 1
            for u in self.by_side["A"]:
                u.flags.setdefault("轮回历史", 0)
                u.flags.setdefault("轮回当前", 0)
            applied = True
            self._log(f"关卡规则生效：敌阵双攻双防 +{add:,.0f}、减伤 {-taken:.0%}；"
                      f"标记={','.join(u.name for u in marked)}")
        if applied:
            self._stage_rule_applied = True

    def _over(self) -> Optional[str]:
        a = any(u.alive for u in self.by_side["A"])
        b = any(u.alive and not u.untargetable for u in self.by_side["B"])
        if a and not b:
            if isinstance(getattr(self, "_lczl_rule", None), dict):
                ok = all(u.soul_master or u.flags.get("轮回历史", 0) > 0
                         for u in self.by_side["A"] if not u.untargetable)
                if not ok:
                    return "B"   # 灵初正理：胜利但除通灵师外未全部获得过[轮回] → 非法通关
            return "A"
        if b and not a:
            return "B"
        if not a and not b:
            return "draw"
        return None

    # ---------------- 入口 ----------------
    def _is_dragon_lord(self, u: Unit) -> bool:
        if u.spec.get("dragon_lord"):  # type: ignore[attr-defined]
            return True
        return any(h in u.name for h in DRAGON_LORD_NAME_HINTS)

    def _assign_dragon_lord_authority(self) -> None:
        """[龙尊觉醒]：己阵使用的龙尊精灵中，极限战力最高的 2 位获得[龙尊权能]。"""
        for side in ("A", "B"):
            alive = [u for u in self.by_side[side] if u.alive]
            if not any((u.spec.get("passive_flags") or {}).get("dragon_lord_awakening")
                       for u in alive):  # type: ignore[attr-defined]
                continue
            lords = sorted((u for u in alive if self._is_dragon_lord(u)),
                           key=lambda u: (-u.power, u.cell))
            for u in lords[:2]:
                u.flags["龙尊权能"] = 1
                self._log(f"进入战斗：{u.name}[{u.side}] 获得[龙尊权能]")

    def _apply_initial_shields(self) -> None:
        """按服务端战报观测到的进场灵盾（shp）覆盖开局护盾。

        必须在 battle_start 全部结算（含英雄技光环与模型开局护盾）之后调用，
        避免与模型同类触发重复叠加。
        """
        for side, key in (("A", "own_initial_shield"), ("B", "enemy_initial_shield")):
            shield_map = self.stage.get(key) if isinstance(self.stage.get(key), dict) else {}
            for u in self.by_side[side]:
                val = shield_map.get(u.sid)
                if val is None:
                    continue
                try:
                    u.shield = max(0.0, float(val))
                except (TypeError, ValueError):
                    continue

    def _fire_battle_start(self) -> None:
        """先结算自身与普通进战效果，再结算英雄技团队光环。

        团队光环的固定生命/攻防加成在服务端口径中晚于自身百分比倍率生效；
        不按站位顺序混算，避免自身生命倍率把 +50000 生命光环也乘倍。
        """
        for u in self.units:
            self._fire("battle_start", u, hero_aura_filter=False)
        for u in self.units:
            self._fire("battle_start", u, hero_aura_filter=True)

    def run(self) -> dict:
        self.deadline_exceeded = False
        # 进入战斗；若进入前已到墙钟时限，直接按中止返回，不再执行开场触发。
        if not self._deadline_hit():
            self._assign_dragon_lord_authority()
            self._fire_battle_start()
            # 服务端战斗日志观测到的进场灵盾（shp）：按战斗开始后的实际护盾值写入关卡，
            # 覆盖模型推算的同类开局护盾，避免与模型触发重复叠加。
            self._apply_initial_shields()
            self._apply_stage_rule()

        winner = None
        rounds_played = 0
        hard_cap = min(self.max_rounds, 3) if self.wanhua else self.max_rounds
        rule_max = (self.stage.get("rule") or {}).get("max_rounds")
        if rule_max is not None:
            hard_cap = min(hard_cap, int(rule_max))
        # 关卡规则可以在某个大回合「开始时」直接判定胜负（如 70062：第3大回合开始时
        # buffhost 阵型立即胜利）。这是一条阶段规则，不绑定任何具体精灵/阵容。
        round_start_winner = ((self.stage.get("rule") or {}).get("round_start_winner")
                              or self.stage.get("round_start_winner"))
        for r in (range(1, hard_cap + 1) if not self.deadline_exceeded else ()):
            if self._deadline_hit():
                break
            self.round = r
            rounds_played = r
            if round_start_winner:
                side = str(round_start_winner.get("side", "")).upper()
                at_round = int(round_start_winner.get("round", 1) or 1)
                if side in ("A", "B") and r >= at_round:
                    winner = side
                    self._log(f"第{r}大回合开始：关卡规则判定 {side} 方胜利")
                    break
            self._round_start()
            if self.turn_mode == "cycle":
                # 显式 turn_mode=cycle 时：每个大回合双方各 1 个主行动单位，按站位顺序轮转；
                # 额外出手/连携/通灵在该主行动内立即结算；先后手由 cycle_first_side 指定。
                sides = ("A", "B") if self.cycle_first_side == "A" else ("B", "A")
                for sd in sides:
                    u = self._next_cycle_unit(sd)
                    if u is None:
                        continue
                    u.used["_main_turns"] = u.used.get("_main_turns", 0) + 1
                    self._take_turn(u, main=True)
                    if self._over():
                        break
                    if self._deadline_hit():
                        break
                    if self.stop_on_assumption and self.assumption_uses:
                        self._stopped_on_assumption = True
                        break
            else:
                first_side = str((self.stage.get("rule") or {}).get("first_side")
                                 or (self.stage.get("rule") or {}).get("cycle_first_side")
                                 or self.stage.get("first_side") or "A").upper()
                if first_side not in ("A", "B"):
                    first_side = "A"
                sides_all = ("A", "B") if first_side == "A" else ("B", "A")
                queues = {sd: sorted([u for u in self.by_side[sd]
                                      if u.alive and not u.untargetable],
                                     key=lambda u: u.cell) for sd in ("A", "B")}
                n_turn = max(len(queues["A"]), len(queues["B"]))
                for _idx in range(n_turn):
                    for sd in sides_all:
                        # 跳过本轮已死亡/不可选中的待行动单位，由该侧下一位存活单位接替本次主行动。
                        while queues[sd] and (not queues[sd][0].alive or queues[sd][0].untargetable):
                            queues[sd].pop(0)
                        if not queues[sd]:
                            continue
                        u = queues[sd].pop(0)
                        self._take_turn(u, main=True)
                        if self._over():
                            break
                        if self._deadline_hit():
                            break
                        if self.stop_on_assumption and self.assumption_uses:
                            self._stopped_on_assumption = True
                            break
                    if self._over() or self._stopped_on_assumption or self.deadline_exceeded:
                        break
            if self._over() or self._stopped_on_assumption or self.deadline_exceeded:
                break
            if self._deadline_hit():
                break
            self._round_end()
            if self._over() or self._deadline_hit():
                break
        if self.deadline_exceeded:
            winner = None
        elif winner is None:
            winner = self._over() or ("B" if self._stopped_on_assumption else "draw")
        if winner == "draw" and not self.deadline_exceeded:
            timeout_winner = (self.stage.get("rule") or {}).get("timeout_winner")
            if timeout_winner in ("A", "B"):
                winner = timeout_winner
        if self.wanhua and winner == "draw" and not self.deadline_exceeded:
            # 万化唯心/精英狩猎：第4大回合开始前结束，存活满3个大回合也视为挑战成功（[龙之力]按存活数结算）。
            winner = "A"
        a_hp = sum(u.eff() for u in self.by_side["A"])
        a_max = sum(u.max_hp for u in self.by_side["A"])
        b_hp = sum(u.eff() for u in self.by_side["B"])
        b_max = sum(u.max_hp for u in self.by_side["B"])
        alive_a = sum(1 for u in self.by_side["A"] if u.alive)
        alive_b = sum(1 for u in self.by_side["B"] if u.alive)
        res = {
            "winner": winner,
            "rounds": rounds_played,
            "seed": self.seed,
            "chance_rolls": {
                k: {"rolls": v[0], "triggered": v[1]} for k, v in self.chance_rolls.items()
            },
            "a_hp_frac": round(min(1.0, a_hp / max(1.0, a_max)), 4),
            "b_hp_frac": round(min(1.0, b_hp / max(1.0, b_max)), 4),
            "rule_applied": self._stage_rule_applied,
            "alive_a": alive_a,
            "alive_b": alive_b,
        }
        if self.wanhua:
            res["survive_a"] = alive_a   # 破阵成功时每存活1只己方获得1点[龙之力]
            res["heart"] = self.heart
        res["damage_dealt_a"] = round(self.damage_dealt["A"], 1)
        if self.assumption_uses:
            res["model_assumption_uses"] = list(self.assumption_uses)
        if self._stopped_on_assumption:
            res["stopped_on_assumption"] = True
        if self.own_affix:
            res["own_affix"] = self.own_affix
        if self.deadline_exceeded:
            res["deadline_exceeded"] = True
            res["aborted"] = True
        return res

    def score(self) -> dict:
        """打一场并打分：普通关卡胜 +1000000、血差 ×10000、回合数扣分；
        万化唯心/精英狩猎按挑战目标打分：存活数（[龙之力]）优先，其次己方血量比例。"""
        res = self.run()
        if res.get("deadline_exceeded"):
            res["score"] = -1e15
            return res
        if self.wanhua:
            s = res["survive_a"] * 1_000_000 + res["a_hp_frac"] * 10000 - res["b_hp_frac"] * 100
        else:
            s = (res["a_hp_frac"] - res["b_hp_frac"]) * 10000
            s -= res["rounds"]
            if res["winner"] == "A":
                s += 1_000_000
            elif res["winner"] == "B":
                s -= 1_000_000
        res["score"] = round(s, 1)
        return res


# ---------------------------------------------------------------------------
def simulate(rules: dict, stage: dict, own, enemy, **kw) -> dict:
    return Battle(rules, stage, own, enemy, **kw).score()


def with_enemy_attack_mult(stage: dict, mult: float) -> dict:
    """返回敌方双攻按 ``mult`` 缩放后的关卡副本（不修改原关卡）。

    只缩放 ``enemy_panel_mult`` 的 pa/ma；``enemy_panel`` 覆盖与
    ``min_pa/min_ma`` 攻击下界都在升级后的倍率下生效，口径与 confirm 的
    敌方攻击敏感性复测一致。
    """
    st = copy.deepcopy(stage)
    em = st.setdefault("enemy_panel_mult", {})
    for e in st.get("enemy") or []:
        sid = str(e.get("sid"))
        cur = dict(em.get(sid) or {}) if isinstance(em.get(sid), dict) else {}
        for k in ("pa", "ma"):
            cur[k] = float(cur.get(k, 1.0) or 1.0) * float(mult)
        em[sid] = cur
    return st
