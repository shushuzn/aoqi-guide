# sim/ —— 每只精灵一个模型，在给定候选池内搜较优布阵

把 `docs/data/spirits/*.json` 里的中文技能原文，**一只精灵一只精灵地**翻译成可执行模型
（`sim/models/<sid>.json`），喂给固定种子概率战斗引擎（`sim/engine.py`），再用布阵求解器
（`sim/solve.py`）在九宫格里搜「能赢、还赢 得快」的摆法。

- **每只精灵一份独立模型**：`sim/models/<sid>.json`，内含该精灵**整段技能原文** + 人工逐只翻译的
  可执行模型（普攻/超杀、触发时点、条件、目标、联动、形态…）。不用自动翻译、不用片段正则抽数字：
  技能是整段表达的（条件、时点、目标、后续联动都在整段里），拆成片段就会把语义弄丢。
- **逐只补建中**：全灵初精灵的独立模型逐个补建，每建一只都要把整段技能的每条效果写进模型，
  缺的机制同步补进 `engine.py`。
- **「较优」只是限定条件下的排序**：候选池由你传入（默认读 `stages/wen1.json` 的 `own_pool`，
  也可用 `--own/--own-file` 给你的 box）。不是全灵初精灵池的全局最优，也不是任意己方阵容的最优解。
- 纯 Python 3.10+，无第三方依赖。
- 具体关卡的求解结论不写进仓库（`solve.py` 的结果只在本机打印）。

## 运行与参考

求解、确认、搜索参数与本地门禁命令见 [模拟器与挑战参考](../skills/aoqi-guide/references/simulation-and-challenge.md) 和 [脚本索引](../skills/aoqi-guide/references/scripts-index.md)；模型与关卡字段口径以本文件为准。
  自测运行 `python3 tests/test_sim.py`、`python3 tests/test_sim_solve.py` 与 `python3 tests/test_sim_solve_own_file.py`。

## 目录

```
sim/
├── engine.py             # 固定种子概率战斗引擎（伤害/克制/灵盾/通灵/状态/触发/概率掷骰）
├── stargod.py            # 星神官方效果表（开局气势/概率属性/属性率）与配置输出
├── enemy_build.py        # 敌方日志推断/关卡面板与未建模缺口审计
├── data/loadout_max_effects.json # 官方 astrolabeconfig/petbadgeconfig 派生满配表
├── data/stargod_effects.json # 官方 stargodconfig.json 派生表（开局气势/概率/属性率）
├── loadout.py            # 星轨（天迹星轮）与元魂等阶配置输出；星轨闪耀选择搜索空间/方案/审计
├── models/<sid>.json     # 每只精灵一份模型：整段技能原文 + 可执行模型
├── stages/wen1.json      # 关卡：敌阵站位、己阵候选池与默认阵、面板覆盖
├── confirm.py            # 多关本地确认门禁、多 seed 复评与 --jobs 并行
├── replay_gate.py        # 服务端战报回放门禁（初始气势/契约复生/进场生命/主行动序列）
└── solve.py              # 布阵求解器：平台感知爬山 + 迭代局部搜索（候选池可外部传入）
```

## 战报回放门禁与多 seed 并行

- `engine.Battle.action_trace` 只记录每次主行动的 `round/side/cell/sid/name/kind`，额外连击/通灵/连携不写入主行动序列。
- `replay_gate.py` 用真实服务端战报检查初始气势、契约复生、进场 `maxHp`（2% 容差）与至少一个 seed 的前 3 个主行动一致，退出码 `0/2/1`。
- `solve.py --battle-seeds ... --seed-jobs N` 与 `confirm.py --battle-seeds ... --jobs N` 支持多 seed 复评/并行确认；回归测试统一放在顶层 `tests/`。

## 模型文件怎么读

模型字段、触发时机、`cond` / `op` / `who` 枚举与引擎原生状态见 [模型 schema](schema.md)；本文件保留关卡格式、万化唯心规则、求解入口与模型边界。

## 关卡文件怎么读

### 关卡文件 `stages/m5boss.json`（第 3 大回合判负规则示例）

- 归属：御神 `70062`、`40120` 来自本关敌队 `pets[御神].buff`，只写 `stages/m5boss.json`；龙尊连续出手与 `[御界次元]` 来自官方精灵技能/天命技，写 `models/319314.json`；敌方首回合 `回气储备` 来自本关敌队起始气势，写 stage 的 `enemy_flags`。
- `stages/m5boss.json` 记录敌阵站位与敌方队伍配置；`rule.round_start_winner = {"side": "B", "round": 3}` 对应 `70062`，`40120` 的固定生命提升折入 `enemy_panel.life`。
- 引擎在每大回合开始检查 `round_start_winner`，也支持顶层同名键；命中即结束战斗并返回该方胜。`Battle.run()` 仅在尚未判定胜负时用全灭或回合耗尽结果补默认值。
- `enemy_panel` 攻防按实战日志承伤反算，未采集字段用模型基础属性补齐；该 stage 只存关卡规则与敌方建模，不存我方布阵与求解结论。

### 关卡文件 `stages/wen1.json`

- `rule`：本关规则「己阵生效灵初诺雅通灵技 → 全属性 +60w」。`soul_skills_sids` 判定己阵通灵师是不是 321610 / 321609；`stats_add` 可为数值（全属性）或按属性字典（如 `{"pa":400000,"ma":400000,"pd":200000,"md":200000}`，只加指定属性）。
- `enemy`：敌阵的格位（0–8 = 上左→下右，`row = cell // 3`，`col = cell % 3`）。
- `enemy_panel` / `own_panel`：截图 / 归一后的面板覆盖（见下）。
- `own_panel_mult`：`{sid: {stat: 倍率}}` 关卡专属己方面板倍率，在 `own_panel` 覆盖后、`battle_start` 团队光环前生效；只写仓库外关卡草稿，不改模型。
- `own_pool`：可供选择的候选；`own_default`：截图里的阵。
- `own_flags` / `enemy_flags`：开局前赋予指定 sid 精灵的初始 flag（列表或 `{flag: 层数}`），用于表示进场前已确定的赋能/形态等状态；`own_initial_vigour` / `enemy_initial_vigour`：`{sid: vigour}`
  服务端日志观测的进场实际气势（优先于星神开局加成）；`rule.turn_mode`：默认 `all`（服务端 `csn` 为大回合编号、`pr` 为跨大回合累计主行动序号，回退校准按默认 all 大回合模拟，不再按 `pr` 推断 cycle）；
  `cycle` 仅作显式可选的轮转模式（每回合双方各 1 个主行动单位，`rule.cycle_first_side` 为 `"A"` 默认或 `"B"`）；`rule.role_stat_buffs`：按显式配置放大指定职业属性（`roles`/`stats`/`mult`/`add`，可指定 `sides` 或 `side`）；
    `rule.stun_kill_sides`：列表中的阵营成功施加无法行动（`stun`）时立即秒杀该敌方目标（免疫无法行动者不触发）；
    `rule.unmodeled_effects`：官方规则中尚未建模的条款，非空时 `sim/solve.py` 返回 `incomplete_rule_model`、
  `sim/confirm.py` 不给出 `confirmed`；`modes`：关卡模式列表（如「精英狩猎」），供 `stage_mode` 条件判断。同一侧多个单位的英雄技团队光环（`stat_add`/`mod_dealt`/`mod_taken` 对 `team`）只生效一次，后续英雄单位仅执行自身效果。
- 官方规则字段：`scripts/data/newbietraining-stages.json` 保存 `LEVEL_CONFIG.rule` 原文（`rule` 字段）；回退脚本按 `mapId/nodeId/levelIndex` 读取并清洗标签后写入关卡
  `rule.text` 与 `rule.officialRule.clauses`。`需 N 个大回合（内）击杀所有敌人/胜利` 转成 `rule.win_condition={type:"eliminate_all_within_rounds",rounds:N}` 与
  `rule.round_start_winner={"side":"B","round":N+1}`；
  `击杀所有敌人即可获胜` 转成 `eliminate_all`；职业强化只有含明确 `%/倍` 数值时才写入 `rule.role_stat_buffs`；`我方/敌方打出无法行动效果时，秒杀对手` 写入 `rule.stun_kill_sides`（`我方`→`"A"`、`敌方`→`"B"`）；
    `己阵生效X通灵技时，全阵双攻+N万，双防+M万` 解析为 `rule.soul_skills_sids`（按通灵师模型名称匹配）与字典 `rule.stats_add`；其余无法转换的条款一律列入 `rule.unmodeled_effects`（同行的复合条款也会逐段审计，
  不被回合限制分支吞掉）。
- `constraints`：通灵师带上限、上阵精灵数上限。
- `attr_variants`：带幻元技的精灵上场时可选的属性（诺雅 321610 → 神灵 / 神暗），每个变体各算一套候选配置。

### 万化唯心挑战模式（`stages/wanhua*.json`）

关卡用 `modes: ["精英狩猎", "心象"]` 开启挑战专属规则；引擎只读这些模式名与关卡里的 `enemy_flags`，不写死任何一关的阵容。

- **精英**：`enemy_flags` 中带 `精英: 1` 的敌方单位；关卡 `enemy_panel` 可按规则覆盖其面板。精英每次出手固定攻击己方各横排首位，合计 `18.0` 倍攻击伤害（按目标数均摊；属性/减伤照常结算），出手后若任一受击目标当前生命低于受击前的 75% 则敌阵[心象] `+2`，否则 `+1`。
- **标记**：`enemy_flags` 中带 `标记: 1` 的敌方单位；其出手后令精英获得 1 次[连携]（每个完整回合最多 1 次，与普通连携共享每回合上限）。
- **非克制受击**：敌方单位受到来自己方的非克制攻击（属性倍率 ≤1.0）后，敌阵[心象] `+1`；克制攻击不增加。
- **心象触发**：累计满 `3` 点消耗 3 点，令敌方各横排首位（每行最左格）获得 `100%` 生命上限灵盾，并令敌方随机 1 只获得[连携]与[回气储备]；随机目标的确定性代理为存活敌方中双攻最高者（同值取 cell 小者）。
- **回合上限**：模式关卡强制在 `3` 大回合后结束（第 4 大回合开始即结束）；存活满 3 大回合或全歼敌阵均判挑战成功（`winner = "A"`）。结果额外返回 `survive_a`（己方存活数，即该场[龙之力]）与 `heart`，连续关卡通关要求累计 `survive_a ≥ 48`。
- **敌方日志推断与面板口径**：敌方不设 `official_max` 满配假设，也不按官方推荐生成星神/星轨/元魂配置。`enemy_panel` 中已采集字段（生命/速度/攻防等）直接生效且不重复叠；回退脚本从服务端战斗日志的敌方 `maxHp` 反推生命前面板值，并按引擎伤害公式
  `raw = max(0, atk - def) * mult + 0.05 * atk`（反推前修正属性克制、暴击 2 倍、格挡 0.5 倍，排除击杀截断/免疫/未命中/非正样本）对同一敌方单位的多条有效命中取中位数，反解 `pa/pd/ma/md` 写入 `enemy_panel`；
  样本不足（少于 3 条且不满足 2 条相近）不写字段。反推方法与样本数写入关卡 `enemy_inference`，`solve.py` / `confirm.py` 的 `enemy_build` 审计列出采用字段、来源与 `unmodeled` 缺口（速度、概率属性、无样本攻防等）；概率属性只记录日志命中/暴击/格挡/
    未命中计数供审计，不换算为养成概率，也不补属性率。
- **配置约定**：精英双攻/双防按规则用 `enemy_panel` 覆盖；精英生命采用游戏内面板显示原值，不做事后缩放假设；`标记` 单位先按敌方职业（通灵师/召唤师/幻元师/带转化技者）配置，实际角标以游戏内为准；各敌方模型仍保留各自 `notes` 里的未建模项。`stages/wanhua*.json` 只存关卡敌阵/规则/面板，
  不存我方具体布阵或通关结论。

### 求解与确认入口

- 完整命令、搜索开关（星神槽位/星轨闪耀/联合搜索/多 seed/契约配对）与本地确认门禁见 [模拟器与挑战参考](../skills/aoqi-guide/references/simulation-and-challenge.md)，逐脚本参数见 [脚本索引](../skills/aoqi-guide/references/
  scripts-index.md)。
- 候选池来自 `--own/--own-file` 或关卡 `own_pool`，未建模 sid 由 `validate_pool` 拒绝；求解结果 `no_solution_found` 表示当前模型/候选池/搜索下未找到，不等于证明无解。
- `confirm.py` 退出码：`0` 全部关卡确认通过、`3` 仍有精灵使用模型面板的暂定结果、`2` 未过关或未达存活门槛、`1` 输入/校验错误；开战前只接受 `0`。
- 防重复计算：`--panel-file` 实际六维是唯一属性来源；面板外只接入星神开局气势/概率属性、星轨与元魂概率属性及已激活元魂专属增减伤，未接入项写入审计。
- 挑战候选排行与战报日志字段见 `scripts-index.md` 中 `aoqi-challenge-candidates.py`、`aoqi-challenge.py`。

## 模型边界

| 项 | 处理 |
| --- | --- |
| 伤害公式 | `伤害 = 倍率 × (攻 − 防) + 5% 攻`，再 × 克制(1.5/1/0.5) × (1+伤害提升) × (1−受伤降低)；显式必暴时再 ×(2.0+暴伤提升)。倍率/加成叠乘。来源见 `sources.md` 的 B 站数值帖（神运口径，灵初沿用） |
| 随机 | 面板外概率属性按固定种子掷骰：暴击率/防暴率、闪避率/命中率、格挡率/破击率差额截断到 `[0,1]`；暴击按 `2.0+暴伤提升` 倍、闪避使本次攻击落空、格挡使本次伤害减半。`--battle-seed` 默认 `1`，同种子同输入可复现；显式 `[暴击蓄力·100%]` 必暴且不被防暴率抵消；`[格挡之力]` 仍按消耗点数确定性减伤 50% |
| 气势 | 基础起始 50；默认 `all` 模式下第 1 大回合普攻、第 2 大回合起每大回合超杀；`cycle` 模式下每个单位首次主行动按初始气势判定（之后主行动超杀），但标准被动/原文含「大回合开始时（自身）恢复满气势（第1大回合除外）」的精灵从第 2 大回合起首次主行动按满气势超杀。关卡 `own_initial_vigour` / `enemy_initial_vigour` 优先于星神计算；无该字段时带[回气储备]首回合超杀，星神「气吞山河」+50 / 「气贯星河」+80 按 `--stargod-file` 计入；神攻需 150 其余需 100 |
| 灵初标准被动 | `load_models()` 按官方原文固定条款派生 `passive_flags`（不自动抽数值）；派生标记、免疫边界与例外见下方「模型边界补充说明」。 |
| 出手顺序 | 默认 `all`：每大回合所有存活单位按站位顺序（cell）交替行动 1 次；服务端 `csn` 是大回合编号、`pr` 是跨大回合累计主行动序号，回退校准不按 `pr` 推断 cycle；关卡显式 `rule.turn_mode="cycle"` 才按站位轮转，每大回合双方各 1 个主行动单位，死亡/不可选中跳过，额外出手/连携/通灵在该主行动内立即结算，`rule.cycle_first_side`（`"A"` 默认/`"B"`）指定每回合先手 |
| 目标策略 | 默认「血最少优先」（`--policy kill`），另有 `threat`（打攻最高）/ `soul`（先打通灵师）/ `random`（按固定种子在存活敌阵中随机选目标）/ `column`（服务端日志口径：无特殊索敌模式的单体攻击优先同列最前，同列无存活目标时按固定种子随机存活目标） |
| 面板 | 己方：`--panel-file` 覆盖实际六维（含星神等属性养成）；敌阵：截图读到的 生命/速度（截图生命≈图鉴×1.72，含星神等养成），攻防截图没给，用图鉴极限属性 |
| 星神与其它养成 | 属性加成全部由实际面板承载、不重复加；敌方只采用 `enemy_panel` 与战斗日志推断字段，未观测字段列入 `enemy_build.unmodeled`；完整口径见下方「模型边界补充说明」。 |
| 神运生命归一 | 神运时代图鉴 life 比灵初小 10 倍（22 万 vs 220 万）→ 神运精灵（奈非利塔/龙神/炼金/哆啦）生命 ×10 |
| 连续出手 | 技能可写 `hits: N`（如「连续出手 3 次」），一次出手内重复结算 N 次命中、每次命中前按目标策略重新选目标；[连携储备] 在下一次出手后转为[连携]立刻额外出手 1 次（每大回合全阵合计上限 4 次） |
| 未建模项 | 逐只写在各自模型文件的 `notes` 里（例如概率项、契约召唤、[星月同辉] 等） |
| 龙尊觉醒 | 战斗开始前对己阵有 `dragon_lord_awakening` 被动的阵营，按龙尊精灵（`dragon_lord: true` 或名称含龙尊/年费名）的极限战力 `power` 取前 2 名赋 `[龙尊权能]` flag |
| 极限 | 回合上限在 solve 里放宽；双方都活着算平局（按血量差给分） |

### 模型边界补充说明

- 灵初标准被动：`load_models()` 按官方原文固定条款派生 `passive_flags`（不自动抽数值）：显式完整展开句「免疫初级负面效果、控制技，受到的非直接伤害降为0」或「拥有[灵初被动]」→ `standard_passive`；
  原文含「大回合开始时（自身）恢复满气势」→ `round_start_full_vigour`（`cycle` 模式第 2 大回合起首次主行动按满气势超杀；仅写 `拥有[灵初被动]` 未展开该句的模型不派生，按日志实测开场动作）；另记录
  `primary_negative_immune`/`control_immune`/`non_direct_immune` 与显式「免疫无法行动效果」→ `immune_unstoppable`、含[龙尊觉醒]→
  `dragon_lord_awakening`。标准被动对旧式初级负面/控制技仅保留标记（当前模型没有此类效果来源，未做行为拦截），不免疫灵初负面/高级负面（[灵力枷锁]等 `stun`
  、[灵力迷惑]、[超杀封印]、[受伤提升]、[疗愈衰减]、[强化消除]、[崩甲]等）与毁灭伤害（`true_damage`/`dot`）；`non_direct_damage` 才会被「非直接伤害降为0」免疫。原文明确免疫无法行动的精灵（如
  318778/318786/316481）由 `immune_unstoppable` 屏蔽 `stun`。早期模型 `notes` 里「免疫初级负面/控制/非直接伤害降0/气势机制未建模」是当时单模型未手写时的记录，现在由引擎统一基线处理，边界以本表为准

- 星神与其它养成口径：属性加成（星神/天赋/星轮/源兽/元魂/专精/装备）全部由实际面板承载、不重复加；星神开局气势与概率属性由 `sim/stargod.py` + `--stargod-file` 按官方等级表接入；
  星轨选中星迹与元魂等阶（jobLevel）的面板外概率属性经 `--astrolabe-file`/`--yuanhun-file` 与 `--effects-file` 挂到单位 `chance`，按 `--battle-seed` 固定种子掷骰；
  元魂已激活专属的增减伤由 `--effects-file` 接入且只改 mods 不改六维。敌方只采用 `enemy_panel` 与战斗日志推断写入的字段（`enemy_inference` 记录方法与样本数），未观测字段保留模型基础值并在
  `enemy_build` 审计列出 `unmodeled`；不再按官方推荐/满配假设叠星神、星轨、元魂属性；抵抗/强化之力、无属性特殊触发文本、天煞孤星、源兽/天赋双星等缺精确数值的效果未纳入模拟


## 加一只新精灵 / 新关卡

1. 从 `docs/data/spirits/*.json` 取这只的**整段技能原文**，写进 `models/<sid>.json` 的 `skills`；
2. 按「模型文件怎么读」把整段技能逐条翻成 `normal` / `super` / `triggers` / `revives` / `soul` 等；
   引擎里还没有的机制，先补 `engine.py`（新 op / 新条件 / 新时点）再写模型；
   没写进模型的部分记在 `notes`；
3. 新开 `stages/<stage>.json` 写 `enemy` 站位、`own_pool`、`rule`（可选 `attr_variants`）；
4. `python3 sim/solve.py --stage <stage>`。
