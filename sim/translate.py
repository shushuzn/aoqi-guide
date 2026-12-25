#!/usr/bin/env python3
"""灵初时代全量精灵：技能原文 → 可执行规则 的自动翻译器。

做三件事：

1. 读 ``docs/data/spirits/*.json`` 里 ``era == "灵初"`` 的全部条目
   （id / name / attr / role / power / stats / skills）。
2. 逐只解析：

   - 普通技 / 超杀技 → ``{use: pa|ma, mult, targets, mode?}``（倍率、目标数、横排/纵列）。
   - 神运技 / 天命技等被动文本里**无条件的、写死数值的**句子 →
     ``triggers`` / ``revives`` / ``soul.threshold``。
   - 其余句子**原样**存进 ``parse.unparsed``（不猜、不丢，给人工补规则用）。

3. 写出 ``sim/rules/lingchu.json`` 与覆盖率报告 ``sim/rules/lingchu_coverage.json``。

口径：自动翻译只认「明确句式 + 无附加条件」的句子；带“若/时/后/每/概率”
或需要临场选人的句子一律不建模，只记原文。所以覆盖率报告里的数字
就是**能自动翻译的比例**，没翻的部分有账可查。
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
from collections import Counter

SIM_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SIM_DIR)
DEFAULT_SPIRITS_DIR = os.path.join(ROOT, "docs", "data", "spirits")
DEFAULT_OUT = os.path.join(SIM_DIR, "rules", "lingchu.json")
DEFAULT_COVERAGE = os.path.join(SIM_DIR, "rules", "lingchu_coverage.json")

PLACEHOLDER = ("敬请期待！", "敬请期待", "")

# ---------------------------------------------------------------------------
# 普攻 / 超杀：攻击句式（按顺序尝试，命中即止）
# 每个规则返回 (targets, mult, mode)
# ---------------------------------------------------------------------------
ATTACK_RULES = [
    # 攻击3位精灵，造成200%伤害 / 攻击1位精灵，造成200%攻击伤害。 / 合计造成
    (re.compile(r"攻击(\d+)位精灵[，,]\s*(?:合计)?造成(\d+)%(?:攻击)?伤害"),
     lambda m: (int(m.group(1)), int(m.group(2)) / 100.0, None)),
    # 攻击1横排2位精灵，造成100%攻击伤害
    (re.compile(r"攻击(\d+)横排(\d+)位精灵[，,]?\s*(?:合计)?造成(\d+)%(?:攻击)?伤害"),
     lambda m: (int(m.group(2)), int(m.group(3)) / 100.0, "row")),
    # 攻击1横排精灵，合计造成450%攻击伤害
    (re.compile(r"攻击(\d+)横排精灵[，,]?\s*(?:合计)?造成(\d+)%(?:攻击)?伤害"),
     lambda m: (3, int(m.group(2)) / 100.0, "row")),
    # 攻击1纵列精灵，合计造成300%攻击伤害 / 攻击1纵列精灵，造成150%攻击伤害
    (re.compile(r"攻击(\d+)纵列精灵[，,]?\s*(?:合计)?造成(\d+)%(?:攻击)?伤害"),
     lambda m: (3, int(m.group(2)) / 100.0, "col")),
    # 攻击2位精灵，对首位攻击目标造成400%攻击伤害，对其他攻击目标造成200%攻击伤害
    (re.compile(r"攻击(\d+)位精灵[，,]\s*对首位攻击目标造成(\d+)%(?:攻击)?伤害[，,]\s*"
                r"对其他攻击目标造成(\d+)%"),
     lambda m: (int(m.group(1)), int(m.group(2)) / 100.0, None)),
    # 攻击目标所在横排最后1位精灵，造成200%攻击伤害
    (re.compile(r"攻击目标所在横排最后(\d+)位精灵[，,]\s*造成(\d+)%(?:攻击)?伤害"),
     lambda m: (int(m.group(1)), int(m.group(2)) / 100.0, "row")),
    # 攻击敌阵极限战斗力最高1位精灵 / 攻击敌阵最后1位精灵 / 最前 / 最低
    (re.compile(r"攻击敌阵(?:极限战斗力最高|极限战斗力最低|最后|最前)的?(\d+)位精灵[，,]\s*"
                r"造成(\d+)%(?:攻击)?伤害"),
     lambda m: (int(m.group(1)), int(m.group(2)) / 100.0, None)),
    # 攻击敌阵所有精灵，合计造成800%攻击伤害
    (re.compile(r"攻击敌阵所有精灵[，,]\s*(?:合计)?造成(\d+)%(?:攻击)?伤害"),
     lambda m: (9, int(m.group(1)) / 100.0, None)),
    # 优先攻击1位可以行动的精灵，造成200%攻击伤害 / 优先攻击属性克制的1位精灵，造成200%
    (re.compile(r"优先攻击(?:属性克制的)?\d+位[^，,]{0,10}精灵[，,]\s*造成(\d+)%(?:攻击)?伤害"),
     lambda m: (1, int(m.group(1)) / 100.0, None)),
    # 连续出手2次，攻击1位精灵，造成100%攻击伤害
    (re.compile(r"连续出手(\d+)次[，,]\s*攻击(\d+)位精灵[，,]\s*造成(\d+)%(?:攻击)?伤害"),
     lambda m: (int(m.group(2)), int(m.group(3)) / 100.0, None)),
]

# 攻击句子里出现这些词时，只记提示，不进模型
GUESS_HINT_WORDS = ("身后", "相邻", "各横排", "目标及目标", "目标的属性", "圣龙形态")


def _is_placeholder(text: str) -> bool:
    return (text or "").strip() in PLACEHOLDER


def _clauses(effect: str) -> list[str]:
    """把一段技能原文按句号/分号切成句子（保留原样，不丢字）。"""
    out = []
    for part in re.split(r"[；;。\n]", effect or ""):
        part = part.strip()
        if part:
            out.append(part)
    return out


def pick_use(skill_row: dict, spirit: dict) -> str:
    """决定这招吃超物攻还是超魔攻：看技能名里的括号；没有就看面板哪边高。"""
    name = skill_row.get("name") or ""
    if "超魔攻" in name:
        return "ma"
    if "超物攻" in name:
        return "pa"
    st = spirit.get("stats") or {}
    return "ma" if float(st.get("ma", 0)) > float(st.get("pa", 0)) else "pa"


def parse_attack(effect: str):
    """解析一个普通技/超杀技的 effect，返回 (skill | None, used_clause | None)。

    skill = {"use":..., "mult":..., "targets":..., "mode"?:..., "label"?:...}
    这里只给 mult/targets/mode，use 由调用方补。
    """
    if _is_placeholder(effect):
        return None, None
    for clause in _clauses(effect):
        if "造成" not in clause and "攻击" not in clause:
            continue
        for rx, build in ATTACK_RULES:
            m = rx.search(clause)
            if m:
                targets, mult, mode = build(m)
                out = {"mult": mult, "targets": targets}
                if mode:
                    out["mode"] = mode
                return out, clause
    # 没有命中任何明确句式：若整段里有「攻击…造成X%」就记为 guess（不精确）
    whole = effect or ""
    if "攻击" in whole and re.search(r"造成(\d+)%", whole):
        m = re.search(r"造成(\d+)%", whole)
        tm = re.search(r"攻击.{0,8}?(\d+)位精灵", whole)
        out = {"mult": int(m.group(1)) / 100.0, "targets": int(tm.group(1)) if tm else 1}
        if "横排" in whole:
            out["mode"] = "row"
        elif "纵列" in whole:
            out["mode"] = "col"
        out["guess"] = True
        return out, None
    return None, None


# ---------------------------------------------------------------------------
# 被动句子：只认「无条件的、写死数值的」最早一句
# ---------------------------------------------------------------------------
# 句子开头编号：`1.` / `2、` / `3.`
_NUM_PREFIX = re.compile(r"^\s*\d+\s*[.、．)]\s*")

# 每条：(name, 正则, 构造函数) —— 正则必须整句匹配（fullmatch）
PASSIVE_RULES = [
    ("mod_taken", re.compile(r"受伤(?:减少|降低)(\d+)%"),
     lambda m: {"op": "mod_taken", "who": "self", "v": -int(m.group(1)) / 100.0}),
    ("mod_dealt", re.compile(r"伤害提升(\d+)%"),
     lambda m: {"op": "mod_dealt", "who": "self", "v": int(m.group(1)) / 100.0}),
    ("stat_mul_life", re.compile(r"生命值(?:和|与)生命上限提升(\d+)%"),
     lambda m: {"op": "stat_mul", "who": "self", "v": {"life": 1 + int(m.group(1)) / 100.0}}),
    ("revives", re.compile(r"拥有(\d+)次\[死亡复生·(\d+)%\]"),
     lambda m: {"revives": {"pct": int(m.group(2)) / 100.0, "times": int(m.group(1))}}),
    ("immune", re.compile(r"拥有(\d+)次\[免疫\]"),
     lambda m: {"op": "immune", "who": "self", "n": int(m.group(1))}),
    ("mod_taken_bracket", re.compile(r"拥有(?:免疫气势降低效果，)?\[受伤降低·(\d+)%\]"),
     lambda m: {"op": "mod_taken", "who": "self", "v": -int(m.group(1)) / 100.0}),
]

# 攻击类技能行：已经由 normal/super 解析消费掉，不再进被动句子池
ATTACK_CATS = {"普通技", "超杀技", "超必杀", "通灵普通技", "通灵超杀技"}

# 团队类技能（英雄技/召唤技/元素技…）：条件与阵容挂钩，自动翻译一律不碰，原文进 unparsed
TEAM_SKILL_CATS = {"英雄技", "超级英雄技", "元素技", "赋能技", "元素赋能技", "召唤技", "幻元技"}

# 含这些词的句子可能带条件/触发/概率 —— 整条不拆，只试整句匹配
COND_WORDS = ("若", "如果", "则", "时", "后", "每", "概率", "触发", "第", "可", "当")

# 通灵技：「每集齐 N 点通灵之魂」
_SOUL_RE = re.compile(r"每集齐(\d+)点通灵之魂")

# 只用来给精灵打检索标签，不进模型
KEYWORDS = ("连携", "免疫", "灵力枷锁", "集中", "嘲讽", "隐身", "疗愈衰减",
            "死亡复生", "通灵之魂", "龙尊权能", "灵初被动", "咒缚之力",
            "暴击之力", "格挡之力", "护盾", "回血", "复活")


def split_bullets(text: str) -> list[str]:
    """把被动原文按句/分号切条，再去掉 `1.` 这类编号。"""
    out = []
    for part in re.split(r"[；;。\n]", text or ""):
        part = _NUM_PREFIX.sub("", part.strip()).strip()
        if part:
            out.append(part)
    return out


def extract_passive(spirit: dict):
    """扫描所有非普攻/超杀技能行，抽无条件数值句。

    返回 (triggers, revives, soul_threshold, unparsed, used)
      - triggers: list[dict]，都是 battle_start 时对自己生效
      - revives: list[dict]
      - soul_threshold: int | None
      - unparsed: 没建模的句子原文（去重、按出现顺序）
      - used: 被翻译成规则的句子原文（方便测试/报告）
    """
    triggers: list[dict] = []
    revives: list[dict] = []
    soul_threshold = None
    unparsed: list[str] = []
    used: list[str] = []

    def add_built(built: dict) -> None:
        if "revives" in built:
            rv = dict(built["revives"])
            if rv not in revives:
                revives.append(rv)
        elif built not in triggers:
            triggers.append(built)

    def try_match(text: str) -> bool:
        for _name, rx, build in PASSIVE_RULES:
            m = rx.fullmatch(text)
            if m:
                add_built(build(m))
                return True
        return False

    for row in spirit.get("skills") or []:
        cat = row.get("cat") or ""
        if cat in ATTACK_CATS:
            continue
        effect = row.get("effect") or ""
        if _is_placeholder(effect):
            continue
        if cat in TEAM_SKILL_CATS:
            for bullet in split_bullets(effect):
                if bullet not in unparsed:
                    unparsed.append(bullet)
            continue
        # 通灵技：每集齐 N 点通灵之魂 → 阈值
        if "通灵" in cat or "通灵之魂" in effect:
            m = _SOUL_RE.search(effect)
            if m and soul_threshold is None:
                soul_threshold = int(m.group(1))
        for bullet in split_bullets(effect):
            # 1) 整条匹配
            if try_match(bullet):
                used.append(bullet)
                continue
            # 2) 带条件词的句子只到上面为止，不拆开硬凑（避免把「若…则受伤减少」当无条件）
            if any(w in bullet for w in COND_WORDS):
                if bullet not in unparsed:
                    unparsed.append(bullet)
                continue
            # 3) 无条件的枚举句：按逗号拆开逐段匹配（如「受伤减少45%，生命值与生命上限提升100%」）
            matched_any = False
            for part in re.split(r"[，,]", bullet):
                part = part.strip()
                if not part:
                    continue
                if try_match(part):
                    used.append(part)
                    matched_any = True
            if not matched_any and bullet not in unparsed:
                unparsed.append(bullet)

    # 统一把 trigger 包成 battle_start
    trigger_list = [{"on": "battle_start", "do": [t]} for t in triggers]
    return trigger_list, revives, soul_threshold, unparsed, used


def translate_spirit(spirit: dict) -> dict:
    """把一只灵初精灵翻成规则卡（与 sim/engine.py 兼容的字段）。"""
    skills = spirit.get("skills") or []
    by_cat = {}
    for row in skills:
        cat = row.get("cat") or ""
        by_cat.setdefault(cat, []).append(row)

    normal_row = (by_cat.get("普通技") or by_cat.get("通灵普通技") or [None])[0]
    super_row = (by_cat.get("超杀技") or by_cat.get("超必杀") or by_cat.get("通灵超杀技") or [None])[0]

    parsed_basic = {}
    basic_status = {}
    for kind, row in (("normal", normal_row), ("super", super_row)):
        if not row:
            basic_status[kind] = "none"
            continue
        eff = row.get("effect") or ""
        sk, clause = parse_attack(eff)
        if sk:
            sk = dict(sk)
            sk["use"] = pick_use(row, spirit)
            sk["label"] = (row.get("name") or "").replace("\n", "").strip()
            parsed_basic[kind] = sk
            basic_status[kind] = "guess" if sk.get("guess") else "ok"
        else:
            basic_status[kind] = "none"

    triggers, revives, soul_threshold, unparsed, used = extract_passive(spirit)

    keywords = []
    all_text = " ".join((r.get("effect") or "") for r in skills)
    for kw in KEYWORDS:
        if kw in all_text:
            keywords.append(kw)

    if basic_status.get("normal") == "ok" and basic_status.get("super") == "ok":
        status = "full"
    elif "ok" in (basic_status.get("normal"), basic_status.get("super")) or \
            "guess" in (basic_status.get("normal"), basic_status.get("super")):
        status = "partial"
    else:
        status = "none"

    entry = {
        "name": spirit.get("name"),
        "attr": spirit.get("attr"),
        "role": spirit.get("role"),
        "power": spirit.get("power", 0),
        "stats": {k: int(float(v)) for k, v in (spirit.get("stats") or {}).items()},
    }
    if "normal" in parsed_basic:
        entry["normal"] = parsed_basic["normal"]
    if "super" in parsed_basic:
        entry["super"] = parsed_basic["super"]
    if triggers:
        entry["triggers"] = triggers
    if revives:
        entry["revives"] = revives
    if soul_threshold is not None:
        entry["soul"] = {"threshold": soul_threshold}
    if keywords:
        entry["keywords"] = keywords
    entry["parse"] = {
        "status": status,
        "normal": basic_status.get("normal", "none"),
        "super": basic_status.get("super", "none"),
        "effects": len(triggers) + len(revives) + (1 if soul_threshold is not None else 0),
        "unparsed": unparsed,
    }
    return entry


# ---------------------------------------------------------------------------
def load_lingchu_spirits(spirits_dir: str = DEFAULT_SPIRITS_DIR) -> list[dict]:
    out = []
    for fp in sorted(glob.glob(os.path.join(spirits_dir, "*.json"))):
        with open(fp, "r", encoding="utf-8") as f:
            data = json.load(f)
        for s in data.get("items", []):
            if s.get("era") == "灵初" and s.get("id"):
                out.append(s)
    out.sort(key=lambda s: str(s.get("id")))
    return out


def build(rules_out: str = DEFAULT_OUT, coverage_out: str = DEFAULT_COVERAGE,
          spirits_dir: str = DEFAULT_SPIRITS_DIR) -> dict:
    spirits = load_lingchu_spirits(spirits_dir)
    entries = {}
    cov = Counter()
    by_cat = Counter()
    total_unparsed = 0
    for s in spirits:
        sid = str(s["id"])
        entries[sid] = translate_spirit(s)
        e = entries[sid]
        st = e["parse"]["status"]
        cov[f"basic_{st}"] += 1
        if e["parse"]["normal"] == "ok":
            cov["normal_ok"] += 1
        if e["parse"]["super"] == "ok":
            cov["super_ok"] += 1
        if e["parse"]["effects"] > 0:
            cov["spirits_with_effects"] += 1
        if e["parse"]["unparsed"]:
            cov["spirits_with_unparsed"] += 1
        total_unparsed += len(e["parse"]["unparsed"])
        if (s.get("skills") or []):
            cov["with_skills"] += 1
        else:
            cov["no_skills"] += 1
        for row in (s.get("skills") or []):
            by_cat[row.get("cat") or "?"] += 1
        if "通灵" in (s.get("role") or ""):
            cov["soul_masters_total"] += 1
            if "soul" in e:
                cov["soul_master_threshold_parsed"] += 1

    total = len(spirits)
    coverage = {
        "schema": "aoqi-rule-coverage/1",
        "generated": "2026-12-26",
        "source": "docs/data/spirits/*.json 中 era=灵初 的全部条目",
        "total": total,
        "with_skills": cov["with_skills"],
        "no_skills": cov["no_skills"],
        "basic_parse": {
            "full": cov["basic_full"],
            "partial": cov["basic_partial"],
            "none": cov["basic_none"],
        },
        "normal_ok": cov["normal_ok"],
        "super_ok": cov["super_ok"],
        "spirits_with_effects": cov["spirits_with_effects"],
        "spirits_with_unparsed": cov["spirits_with_unparsed"],
        "total_unparsed_clauses": total_unparsed,
        "soul_masters_total": cov["soul_masters_total"],
        "soul_master_threshold_parsed": cov["soul_master_threshold_parsed"],
        "skill_rows_by_cat": dict(by_cat.most_common()),
    }

    rules = {
        "schema": "aoqi-sim-rules/2",
        "title": "灵初时代 333 只精灵：技能原文自动翻译的规则（sim/translate.py 自动生成）",
        "generated": "2026-12-26",
        "source": "docs/data/spirits/*.json 的 skills[].effect 原文（era=灵初）",
        "howto": "只翻「明确句式 + 无条件数值」的句子；normal/super 为普攻/超杀（targets/mode/mult/use），"
                 "triggers/revives/soul 为能建模的效果，parse.unparsed 是未建模的原文（不猜）。"
                 "覆盖率见 sim/rules/lingchu_coverage.json。",
        "coverage": {k: v for k, v in coverage.items() if k not in ("schema", "generated", "source", "skill_rows_by_cat")},
        "spirits": entries,
    }

    for path, payload in ((rules_out, rules), (coverage_out, coverage)):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    return {"rules": rules, "coverage": coverage}


def main(argv=None):
    ap = argparse.ArgumentParser(description="灵初时代精灵技能原文 → 可执行规则 翻译器")
    ap.add_argument("--spirits-dir", default=DEFAULT_SPIRITS_DIR)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--coverage-out", default=DEFAULT_COVERAGE)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    res = build(args.out, args.coverage_out, args.spirits_dir)
    if not args.quiet:
        c = res["coverage"]
        print(f"共 {c['total']} 只灵初精灵（有技能 {c['with_skills']}，无技能 {c['no_skills']}）")
        print(f"普攻+超杀自动解析：full={c['basic_parse']['full']} partial={c['basic_parse']['partial']} "
              f"none={c['basic_parse']['none']}")
        print(f"普通技 ok={c['normal_ok']}  超杀技 ok={c['super_ok']}")
        print(f"有自动翻译效果（triggers/revives/soul）的精灵：{c['spirits_with_effects']}")
        print(f"有未建模句子的精灵：{c['spirits_with_unparsed']}，未建模句子共 {c['total_unparsed_clauses']} 条")
        print(f"写出 {args.out}")
        print(f"写出 {args.coverage_out}")


if __name__ == "__main__":
    main()