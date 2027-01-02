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
import time
from typing import Any, Optional

from affix import get_affix
from engine_ops import BattleOpsMixin
from engine_turns import BattleTurnsMixin
from engine_types import (  # noqa: F401
    ATTR_COUNTERS,
    ERA_RANK,
    STAT_KEYS,
    Unit,
    counter_attr,
    elem_mult,
    era_at_least_lingchu,
    unit_era,
)
from stargod import star_god_effects

# ---------------------------------------------------------------------------
# 属性克制（与 docs/data.js 的 affinity.counters 同源；神无极不克不被克）
# ---------------------------------------------------------------------------


# 「龙尊精灵」= 年费/龙尊系精灵；模型可显式写 "dragon_lord": true，否则按名称识别
DRAGON_LORD_NAME_HINTS = ("龙尊", "奈非利塔", "我自不休", "我自不动", "薄伽丘", "夏因", "敖九", "阿波尼德")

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


# ---------------------------------------------------------------------------
# 战斗
# ---------------------------------------------------------------------------
class Battle(BattleOpsMixin, BattleTurnsMixin):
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






    # ---------------- 条件 / 效果 ----------------












    # ---------------- 通灵 ----------------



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


    # ---------------- 回合 ----------------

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


    def _grant_holy_link(self, t: Unit) -> None:
        if self.link_gained[t.side] < 4:
            self.link_gained[t.side] += 1
            t.used["_links"] = t.used.get("_links", 0) + 1
            self._log(f"R{self.round} {t.name}[{t.side}] 获得[连携]")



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
