# sim/ —— 把技能原文翻成「可执行规则」，在给定候选池内搜较优布阵

把 `docs/data/spirits/*.json` 里的中文技能原文，翻译成机器可读的规则（`sim/rules/*.json`），
喂给确定性战斗引擎（`sim/engine.py`），再用布阵求解器（`sim/solve.py`）在九宫格里搜「能赢、还赢得快」的摆法。

- **全量自动翻译**：`sim/translate.py` 把 `era=灵初` 的 **333 只** 精灵原文逐只翻成 `rules/lingchu.json`
  （普攻/超杀倍率与目标数 284 只 full、15 只 partial、34 只 none；能自动建模的效果句覆盖 85 只；
  没建模的 2629 条句子原样存 `parse.unparsed`）。覆盖率见 `rules/lingchu_coverage.json`。
- **这一关的手写规则**：`rules/wen1.json`，16 只（己阵 7 只 + 诺雅 + 敌阵 8 只），人工核对过，带 `notes`。
- **「较优」只是限定条件下的排序**：规则只含能自动/人工翻译的效果，模型省略了概率项与部分机制（见「模型边界」）；
  候选池由你传入（默认读 `stages/wen1.json` 的 `own_pool`，也可用 `--own/--own-file` 给你的 box）。
  不是全灵初精灵池的全局最优，也不是对任意己方阵容的「最优解」——换候选池或换口径结论都会变。
- 纯 Python 3.10+，无第三方依赖。
- 具体关卡的求解结论不写进仓库（`solve.py` 的结果只在本机打印）。

## 快速开始

```sh
python3 sim/translate.py          # 重新生成 rules/lingchu.json + 覆盖率报告
python3 sim/solve.py              # 爬山搜索（默认 8 个随机起点），结果只在本机打印
python3 sim/solve.py --policy threat --restarts 12
python3 sim/solve.py --own 318831,317791,316740,316429,316481,318792,318875,321610   # 传自己的候选池
python3 sim/solve.py --own-file my_box.json     # ["sid", ...] 或 {"own_pool": [...]}
python3 sim/solve.py --out /tmp/solve.json
python3 sim/test_sim.py           # 自测：规则完整性 + 引擎断言 + 翻译器/求解器断言
```

## 目录

```
sim/
├── engine.py             # 确定性战斗引擎（伤害/克制/灵盾/通灵/状态/触发）
├── translate.py          # 技能原文 → 规则 的自动翻译器（era=灵初 全量）
├── rules/wen1.json       # 第 1/15 阵 16 只精灵的手写规则（技能原文 → 数值 + trigger 列表）
├── rules/lingchu.json    # 333 只灵初精灵的自动翻译规则（含 parse.unparsed）
├── rules/lingchu_coverage.json  # 自动翻译覆盖率报告
├── stages/wen1.json      # 关卡：规则、敌阵 8 只站位、己阵候选池与默认阵、面板覆盖
├── solve.py              # 布阵求解器：爬山 + 多起点随机重启（候选池可外部传入）
└── test_sim.py           # 自测
```

## 全灵初自动翻译（translate.py → lingchu.json）

自动翻译**只认明确句式 + 无条件数值**，其余一律不猜，原样记在 `parse.unparsed`：

| 能自动翻的 | 说明 |
| --- | --- |
| `normal` / `super` | 「攻击N位精灵，造成X%伤害」「攻击1横排2位」「攻击1纵列」「攻击敌阵最后1位」「优先攻击…」等 10 种句式；吃物攻/魔攻看技能名括注或面板 |
| `triggers` | 神运技/天命技里无条件的 `受伤减少N%`、`拥有[受伤降低·N%]`、`生命值和生命上限提升N%` 等（词表里还有 `伤害提升N%`、`拥有N次[免疫]`；目前实际命中 52 条：受伤降低 42 + 生命上限 10） |
| `revives` | `拥有N次[死亡复生·X%]` |
| `soul.threshold` | 通灵技「每集齐 N 点通灵之魂」 |
| `keywords` | 常见词条标签（连携/免疫/灵力枷锁/…），只用于检索，不进模型 |

不自动翻的：带「若/时/后/每/概率/第N次」的句子、英雄技/召唤技/元素技/赋能技等团队技能、
`[灵初被动]` 等没有统一定义的词条、需要临场选人（契约、变身、选目标）的效果。

覆盖率（`lingchu_coverage.json`，2026-12-26）：总数 333｜有技能 311｜无技能 22｜
普攻+超杀 full 284 / partial 15 / none 34｜有自动效果的精灵 85｜未建模句子 2629 条｜通灵师 44（阈值自动解析 31）。

**边界**：`lingchu.json` 是自动翻译，没经过人工逐只核对；拿它跑出的结果只能当参考，
某只要当主结论用，先看它的 `parse.unparsed` 里还有哪些没建模的效果。

## 规则文件怎么读

`rules/wen1.json` 里每只精灵是一张「规则卡」：

```json
"319150": {
  "name": "[灵初]无尽天命·我自不休", "attr": "神光", "role": "神平衡",
  "stats": {"life": 2334333, "pa": 581269, "pd": 255661, "ma": 26997, "md": 209260, "speed": 1475},
  "normal": {"use": "pa", "mult": 2.0, "targets": 1},
  "super":  {"use": "pa", "mult": 2.0, "targets": 2, "mode": "row"},
  "revives": [{"pct": 0.45, "times": 3}],
  "triggers": [
    {"on": "battle_start", "do": [{"op": "mod_dealt", "who": "self", "v": 0.5},
                                   {"op": "mod_taken", "who": "self", "v": -0.3}]},
    {"on": "round_start",  "do": [{"op": "soul_silence", "who": "enemy_soulmaster", "rounds": 2}]}
  ],
  "notes": "省略了什么、默认假设了什么"
}
```

- **技能**：`normal` 普攻 / `super` 超杀（`use` 选 `pa` 物攻或 `ma` 魔攻；`mult` 倍率；`targets` 目标数；
  `mode: row` = 同横排）。`transformed_skills` 是通灵后的技能，`form_skills.blast` 是爆破形态技能。
- **triggers**：`on` 时机 + `cond` 条件 + `do` 效果列表。
  - 时机 `on`：`battle_start` / `round_start` / `before_act`（出手前，带 `target`）/ `after_act`（出手后）/
    `before_damage`（成为攻击目标时，带 `mult`，用于 [渡劫金丹]）/ `after_damaged`（受击后存活）/
    `after_hit`（攻击命中后）/ `on_death`（阵亡，复活已用 `revives`）。
  - 条件 `cond`：`round_le` / `round_ge` / `mult_gte` / `has_shield` / `flag_pos` / `transformed` /
    `kind`（只看普攻/超杀）/ `elem_le`（克制倍率 ≤ x）/ `once`（一次性）。
  - 效果 `op` 词表：
    `mod_dealt` 伤害提升、`mod_taken` 受伤降低(负)/提升(正)、`stat_add`/`stat_mul` 改属性、
    `shield` 灵盾（按自身生命上限的 pct）、`stun` 无法行动（[灵力枷锁]）、`soul` 加/减通灵之魂、
    `soul_silence` [命运渺远]、`heal` 回血、`taunt` [嘲讽]、`focus` [集中·全体]、`immune` 免疫 1 次受击、
    `dot` 持续伤害（[热血焚火]）、`stealth` 隐身、`form` 变形态、`flag` 计数标记、
    `grant_revive` 给同阵某 id 1 次复活、`soul_drain_tag` 按某 tag 的存活数吸对面魂。
  - 选谁 `who`：`self` / `team` / `target` / `attacker` / `lowest_ally` / `enemy_same_cell` /
    `enemy_team` / `enemy_soulmaster` / `last4_balance_ally`。
- **通灵师**：`role` 含「通灵」+ `soul` 配置。
  - 通用：己阵每位精灵**首次**死亡 → 通灵师 +2 魂（三张通灵技都写了）。
  - 诺雅：`round_end_if_attr_acted`（神光/神暗/神灵/神无极 有人出手 → +5）、开局 +5（写在 trigger）、阈值 14。
  - 暗黑：`round_end_if_tag_acted`（灵初梦之队 有人出手 → +3，再 +1/位），阈值 12。
  - 伏妖：`on_enemy_stun`（敌阵首次无法行动 +6，后续 +4），阈值 12。
  - 满魂 → 30% 生命上限灵盾 + 立刻出手 1 次；`silence_until >= round` 时（[命运渺远]）不通灵。
- **`notes`**：这一只省略了什么、假设了什么（下方「模型边界」有总表）。

### 关卡文件 `stages/wen1.json`

- `rule`：本关规则「己阵生效灵初诺雅通灵技 → 全属性 +60w」。`soul_skills_sids` 判定己阵通灵师是不是 321610 / 321609。
- `enemy`：敌阵 8 只的格位（0–8 = 上左→下右，`row = cell // 3`，`col = cell % 3`）。
- `enemy_panel` / `own_panel`：截图 / 归一后的面板覆盖（见下）。
- `own_pool`：可供选择的 8 只；`own_default`：截图里的阵。
- `constraints`：只能带 1 名通灵师、上 7 只。
- `attr_variants`：带幻元技的精灵上场时可选的属性（诺雅 321610 → 神灵 / 神暗），每个变体各算一套候选配置。

### 求解器输入：我方候选池来自外部

「我方有什么精灵」不写死，按以下顺序取：

1. `--own "sid,sid,..."` 或 `--own-file box.json`（`["sid",...]` / `{"own_pool":[...]}` / `{"owned":[...]}`）；
2. 否则读 `stages/<stage>.json` 的 `own_pool`。

其它参数：`--rules <name>` 换规则文件（如 `--rules lingchu`）、`--enemy "0:sid,1:sid,..."` 覆盖敌阵、
`--slots N` 上阵数量（默认读 `constraints.own_slots`）。候选池里若有精灵缺 `normal`/`super`（自动翻译没解析出来），
`validate_pool` 会直接报错列出，不会拿半套规则硬跑。

搜索策略：候选配置数（组合数 × 幻元变体）≤ 400 时逐个枚举配置、各自爬山（换位 + 挪空格）；
超过 400（如 lingchu 全量里挑 20 只）就不枚举组合，直接在整个候选池上爬山，邻居 = 换位 + 挪空格 + 换人。

## 模型边界

| 项 | 处理 |
| --- | --- |
| 伤害公式 | `伤害 = 倍率 × (攻 − 防) + 5% 攻`，再 × 克制(1.5/1/0.5) × (1+伤害提升) × (1−受伤降低)。倍率/加成叠乘。来源见 `sources.md` 两条 B 站数值帖（神运口径，灵初沿用） |
| 随机 | **不算暴击 / 格挡 / 闪避 / 命中**（确定性模型，取期望 0）。格挡之力、暴击蓄力等只记在 notes |
| 气势 | 第 1 大回合普攻，第 2 大回合起每大回合超杀（对应「大回合开始恢复满气势，第 1 回合除外」） |
| 出手顺序 | 速度降序；同速己阵先 |
| 目标策略 | 默认「血最少优先」（`--policy kill`），另有 `threat`（打攻最高）/ `soul`（先打通灵师） |
| 面板 | 敌阵：截图读到的 生命/速度（截图生命≈图鉴×1.72，含星神等养成）；攻防截图没给，用图鉴极限属性 |
| 神运生命归一 | 神运时代图鉴 life 比灵初小 10 倍（22 万 vs 220 万）→ 4 只神运精灵（奈非利塔/龙神/炼金/哆啦）生命 ×10 |
| 省略 | 概率项（暴击/格挡/破击率）、[幻梦成真] 连锁、契约召唤、[星月同辉]/[星月异彩]、[虚构神力]、[梦想无限]、气势吸收等，逐只写在 `notes` |
| 极限 | 20 回合上限在 solve 里放宽到 30；双方都活着算平局（按血量差给分） |

## 加一只新精灵 / 新关卡

1. 先跑 `python3 sim/translate.py` 看这只的 `parse.unparsed`（自动翻到了什么、还缺什么）；
2. `lingchu.json` 里 `parse.status == "full"` 且 `unparsed` 里没有关键机制的，可以直接 `--rules lingchu` 用；
   缺关键机制的，照 `wen1.json` 的格式人工补 `triggers` 并写 `notes`；
3. 新开 `stages/<stage>.json` 写 `enemy` 站位、`own_pool`、`rule`（可选 `attr_variants`）；
4. `python3 sim/solve.py --stage <stage>`。