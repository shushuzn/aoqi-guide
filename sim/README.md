# sim/ —— 把技能原文翻成「可执行规则」，再让程序算最优解

把 `docs/data/spirits/*.json` 里的中文技能原文，翻译成机器可读的规则（`sim/rules/*.json`），
喂给确定性战斗引擎（`sim/engine.py`），再用布阵求解器（`sim/solve.py`）在九宫格里搜「能赢、还赢得快」的摆法。

- 已翻译：**灵初温全民挑战 · 第 1/15 阵** 的 16 只精灵（己阵 7 只 + 诺雅 + 敌阵 8 只）。
- **不是 3552 只全量**——先把这一关跑通；新关卡按需往 `rules/` 里加精灵即可（格式见下）。
- 纯 Python 3.10+，无第三方依赖。

## 快速开始

```sh
python3 sim/solve.py              # 求解第 1/15 阵（约 2 秒，8 个随机起点爬山）
python3 sim/solve.py --policy threat --restarts 12
python3 sim/solve.py --out sim/results/wen1_solve.json
python3 sim/test_sim.py           # 自测：规则完整性 + 本关 4 条结论
```

## 第 1/15 阵 求解结果（2026-12-26）

| 配置 | 结果 | 回合 | 备注 |
| --- | --- | --- | --- |
| 截图原阵（暗黑当通灵师） | **负** | 5 | 无 +60w，被敌阵超速按死 |
| 暗黑当通灵师，随机 800 种站位 | **负**（800/800） | 5–6 | 怎么摆都输 |
| **诺雅当通灵师（幻元→神灵）** | **胜** | **19** | **最优**，7 只全存活 |
| 诺雅当通灵师（幻元→神暗） | 胜 | 20 | 次优 |

- **胜负只看一件事：通灵师是不是灵初诺雅。** 带诺雅 → 规则给全队 +60w 全属性，之后**站位无所谓**
  （随机 2000 种站位全是 19 回合 7 只存活）；不带诺雅 → 怎么摆都输。
- 最优解：把通灵师从 [灵初]圣佑御魂·暗黑 换成 [灵初]日月临曦·诺雅（321610；钻石版 321609 同），
  幻元技选 **神灵**（克 我自不休 神光、敖九 神暗），其余 6 只梦队照抄。
  诺雅放 0 / 6 / 7 号空格同分（19 回合）。
- 中排右（5 号格）放 哆啦：阿瑞斯开场给同格贴 [集中·全体] + 受伤 +40%，全队都打 哆啦；
  哆啦 自身受伤 -60% + 英雄技 -20% + 600000 全属性里的双防 → 对面每下只刮 2k–7w。模型同样给出这个结论。

## 目录

```
sim/
├── engine.py          # 确定性战斗引擎（伤害/克制/灵盾/通灵/状态/触发）
├── rules/wen1.json    # 16 只精灵的可执行规则（技能原文 → 数值 + trigger 列表）
├── stages/wen1.json   # 关卡：规则、敌阵 8 只站位、己阵候选池与默认阵、面板覆盖
├── solve.py           # 布阵求解器：爬山 + 多起点随机重启
├── test_sim.py        # 自测
└── results/wen1_solve.json   # 一次完整求解的输出（可复现）
```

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

## 模型边界（看结论前先看）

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

1. `docs/data/spirits/<id//2500>.json` 里取这只的 `stats` 与 `skills[].effect`；
2. 照格式在 `rules/<stage>.json` 写 `normal` / `super` / `triggers`，省略的写 `notes`；
3. 新开 `stages/<stage>.json` 写 `enemy` 站位、`own_pool`、`rule`；
4. `python3 sim/solve.py --stage <stage>`。