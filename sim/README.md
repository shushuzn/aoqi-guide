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

求解、确认、搜索参数与本地门禁命令见 [模拟器与挑战参考](../skills/aoqi-guide/references/simulation-and-challenge.md) 和
  [脚本索引](../skills/aoqi-guide/references/scripts-index.md)；模型边界见本文件，关卡字段见 [stages.md](stages.md)，扩展见 [extending.md](extending.md)。
  自测运行 `python3 tests/test_sim.py`、`python3 tests/test_sim_solve.py` 与 `python3 tests/test_sim_solve_own_file.py`。

## 目录

```
sim/
├── engine.py             # 固定种子概率战斗引擎（伤害/克制/灵盾/通灵/状态/触发/概率掷骰）
├── stargod.py            # 星神官方效果表（开局气势/概率属性/属性率）与配置输出
├── affix.py              # 百变阵加成（阵法属性）0..9 官方描述与效果表
├── enemy_build.py        # 敌方日志推断/关卡面板与未建模缺口审计
├── data/loadout_max_effects.json # 官方 astrolabeconfig/petbadgeconfig 派生满配表
├── data/stargod_effects.json # 官方 stargodconfig.json 派生表（开局气势/概率/属性率）
├── loadout.py            # 星轨（天迹星轮）与元魂等阶配置输出；星轨闪耀选择搜索空间/方案/审计
├── models/<sid>.json     # 每只精灵一份模型：整段技能原文 + 可执行模型
├── stages/wen1.json      # 关卡：敌阵站位、己阵候选池与默认阵、面板覆盖
├── confirm.py            # 多关本地确认门禁、多 seed 复评与 --jobs 并行
├── replay_gate.py        # 服务端战报回放门禁（初始气势/契约复生/进场生命/开场动作/主行动序列）
├── log_events.py         # 服务端日志进场前动作（orrt=2）解析与模型缺口标注
└── solve.py              # 布阵求解器：平台感知爬山 + 迭代局部搜索（候选池可外部传入）
```

## 战报回放门禁与多 seed 并行

- `engine.Battle.action_trace` 只记录每次主行动的 `round/side/cell/sid/name/kind`，额外连击/通灵/连携不写入主行动序列。
- `replay_gate.py` 用真实服务端战报检查初始气势、契约复生、进场 `maxHp` 与进场灵盾 `shp`（均 2% 容差，关卡 `own_initial_shield`/`enemy_initial_shield` 在 `battle_start` 后覆盖开局护盾）、进场前动作（`orrt=2` 变身/未知事件转 `openingActions` 缺口）与至少一个 seed 的前 3 个主行动一致，退出码 `0/2/1`；日志阵容优先按拥有清单实例 id 映射规范 sid，避免同名模型歧义。与 `confirm.py` 统一支持 `--panel-file --flags-file --stargod-file --astrolabe-file --yuanhun-file --effects-file --owned-file`，摘要 `profileFiles` 记录档案路径与计数；`checks.contracts.stageIssues` 校验关卡 `own_contracts` 与阵型（契约兽在阵时必须与召唤师同阵，站位自由）。
- `confirm.py` 与 `solve.py` 接受关卡固化 `own_contracts`（可选配对：仅召唤师上阵不强制契约兽；契约兽在阵则必须与召唤师同时在阵，站位自由），并把生效契约配对自动补入校验池与模型检查；模型假设明细输出 `round/side/cell/modelSid/kind/mainTurn/alreadyActedThisRound`。
- `confirm.py --replay-file <回放结果>`：带 `calibratedFrom` 的校准关卡必须附带回放结果且 `ok=true`、战报来源一致；另做敌方双攻 1.5x/2.0x 敏感性复测，任一档不过或存在 `model_gaps` 均不得 `confirmed`；`confirm.py` 默认与 `replay_gate.py` 统一为 `--policy column`，并强制关卡 `constraints.max_soul_masters` 上阵通灵师数量门禁；`prepare --policy`（默认 `column`）同时传给求解与确认并纳入缓存键。
- 百变阵加成：`sim/affix.py` 固化官方 0..9 号阵法属性描述与效果，`Battle` 读取 `stage.own_affix` 只作用于己方 A 侧；`solve.py --affix/--affix-search/--affix-top-k` 可固定或对前 K 个候选在全部 `--battle-seeds`（未指定时用 `--battle-seed`）上比较 1..9 号加成并按跨 seed 稳健键选择，`confirm.py --affix` 透传并回显 `ownAffix`；`prepare --affix` 省略时自动选择并把选中 id 写入 `prepare.ownAffix`、确认命令和下一步 `set-formation --affix` 命令，`aoqi-lingchuwen-loop.py` 同步把该加成传给写阵。
- 模型可声明 `model_assumptions`（占位倍率/近似项）；`confirm.py` 会汇总上阵模型及其 `transform` 可达目标模型的假设并输出 `model_assumptions`。若占位模型实际出手（`assumption_uses` 非空），自动升级为 `model_gaps`（`model_assumption_exercised`）阻断 `confirmed`，避免静默按占位倍率确认。
- 契约兽是正常上阵单位：保持可选中并进入常规主行动队列，不随拥有者额外出手；拥有者阵亡时契约兽随主人阵亡（`contract_uids`），且随主人阵亡后不进入普通复活目标（`revive_flat`/`revive_from_src`/`top_hp_dead_ally`/治疗复活选择/挂起复活）；`Battle(stop_on_assumption=True)` 在首次占位假设实际出手后中止该场（`stopped_on_assumption`），供求解剪枝。
- 候选池必须同时包含 `bag=pack` 背包与 `bag=vip` 仓库的全部拥有精灵，仓库精灵标注“仓库，需取回”并参与求解；只有实际写阵/确认上阵前才要求先取回背包并重扫。
- 最终多 seed 复评的顺序路径逐任务检查 `EvalGuard`，并行路径把 `deadline` 与 `stop_on_assumption` 传入 worker；到点未执行的 seed 返回 `skipped`/`time_limit_exceeded` 并通过 `EvalGuard.release()` 退回预留预算，`--prune-assumption-uses` 在复评战斗中也生效并标记 `pruned`。
- 星神/星轨/交替联合搜索（`optimize_stargod_plan`/`optimize_astrolabe_plan`/`optimize_joint_loadout`）与 `Evaluator`/`PoolEvaluator` 共用同一个 `EvalGuard`：搜索邻居与交替轮次消耗 `--max-evals`/`--time-limit`，触发 `--prune-assumption-uses` 的场次按剪枝处理，预算耗尽即停并输出 `budgetExhausted`。
- `confirm.py` 新增 `--max-evals N`/`--time-limit S`/`--progress-every N`：顺序复评逐任务检查预算/时限，因到点跳过的任务退回预留预算；按 `(stage, seed)` 与敌方攻击敏感性复测任务计入预算与墙钟时限，超限或超时未执行的任务标记 `skipped`/`skipReason`，不冒充通过或失败；seed 未完成时 `confirmed=false`、`verdict=incomplete_seed_sweep`，敏感性复测未完成时 `verdict=incomplete_sensitivity`，均返回退出码 3；顶层输出 `seed_sweep.incomplete`/`skippedSeeds`/`completedCount`、`sensitivity_incomplete`/`sensitivity_skipped_reason`/`skipped_sensitivity` 与 `summary.evalGuard`，进度行写 stderr；规则/模型/回放/面板缺口或 seed 未完成时跳过敏感性复测并记录原因，`sensitivity_blockers` 按 verdict 优先级列出全部阻断项；仅面板缺口且已越过胜负门槛时判 `incomplete_panels`，不再误报 `sensitivity_risk`；`Battle(..., deadline=...)` 到墙钟时限在回合/主行动边界中止并标记 `deadline_exceeded`，确认/求解按 `skipped` 处理并退回预算。
- `solve.py --gate-search` 在布阵搜索阶段同时按 `--battle-seeds`（缺省用 `--battle-seed`）基础门禁与 `--gate-mults`（默认 `1.5,2.0`）敌方双攻敏感性排序，结果写入 `gate`/`enemy_attack_sensitivity`/`sensitivity_safe`，`seed_sweep` 直接汇总各基础 seed 行；`solution_verdict` 对齐 confirm 输出 `sensitivity_risk`/`incomplete_sensitivity`。当前只支持固定星神/星轨/百变阵配置（`--affix` 固定），不能与 `--stargod-search`/`--astrolabe-search`/`--affix-search` 同用。
- `solve.py` 新增 `--max-evals N`（整轮模拟预算，输出 `evalGuard`）、`--time-limit S`（墙钟时限，含多 seed 复评）、`--progress-every N`（stderr 进度）、`--prune-assumption-uses`（占位假设实际出手即中止该场并剪枝）；`--max-rounds 3` 可作为清场回合上限约束。未显式传 `--summon-pair` 时自动读取关卡 `own_contracts`（单配对直接生效，多配对要求显式指定覆盖）；多 seed 复评每次复评消耗一份预算，预算/时限耗尽被跳过的 seed 标记 `skipped` 且 `seed_sweep.incomplete=true`，结论为 `incomplete_seed_sweep` 而不是 `solved`/无解。
- `solve.py --battle-seeds ... --seed-jobs N` 与 `confirm.py --battle-seeds ... --jobs N` 支持多 seed 复评/并行确认；`solve.py` 搜索排序把「占位模型实际出手」作为劣后条件，`seed_sweep` 聚合输出 `cleanCount`/`assumptionCount`，任一复评 seed 触发占位模型则判 `incomplete_model`；`aoqi-lingchuwen.py prepare` 默认按 `--battle-seeds 1,2,3 --seed-top-k 1` 对最终方案多种子复评，并按全种子无假设优先挑选候选；回归测试统一放在顶层 `tests/`。

## 模型文件怎么读

模型字段、引擎原生状态与通灵师配置见 [模型 schema](schema.md)，`on` / `cond` / `op` / `who` 枚举见 [模型枚举](schema-enums.md)，引擎/求解器扩展见 [扩展模拟引擎与求解器](extending.md)；关卡格式、万化唯心规则与求解入口见 [关卡文件怎么读](stages.md)。

## 关卡文件怎么读

关卡文件格式、万化唯心挑战规则、求解与确认入口见 [关卡文件怎么读](stages.md)，本文件保留目录、运行参考、战报回放门禁与模型边界。

## 模型边界

| 项 | 处理 |
| --- | --- |
| 伤害公式 | `伤害 = 倍率 × (攻 − 防) + 5% 攻`，再 × 克制(1.5/1/0.5) × (1+伤害提升) × (1−受伤降低)；显式必暴时再 ×(2.0+暴伤提升)。倍率/加成叠乘。来源见 `sources.md` 的 B 站数值帖（神运口径，灵初沿用） |
| 随机 | 面板外概率属性按固定种子掷骰：暴击率/防暴率、闪避率/命中率、格挡率/破击率差额截断到 `[0,1]`；暴击按 `2.0+暴伤提升` 倍、闪避使本次攻击落空、格挡使本次伤害减半。`--battle-seed` 默认 `1`，同种子同输入可复现；显式 `[暴击蓄力·100%]` 必暴且不被防暴率抵消；`[格挡之力]` 仍按消耗点数确定性减伤 50% |
| 气势 | 基础起始 50；默认 `all` 模式下第 1 大回合普攻、第 2 大回合起每大回合超杀；`cycle` 模式下每个单位首次主行动按初始气势判定（之后主行动超杀），但标准被动/原文含「大回合开始时（自身）恢复满气势（第1大回合除外）」的精灵从第 2 大回合起首次主行动按满气势超杀。关卡 `own_initial_vigour` / `enemy_initial_vigour` 优先于星神计算；无该字段时带[回气储备]首回合超杀，星神「气吞山河」+50 / 「气贯星河」+80 按 `--stargod-file` 计入；所有职业超杀均需 100 气势（神攻气势上限 150） |
| 灵初标准被动 | `load_models()` 按官方原文固定条款派生 `passive_flags`（不自动抽数值）；派生标记、免疫边界与例外见下方「模型边界补充说明」。 |
| 出手顺序 | 默认 `all`：每大回合所有存活单位按站位顺序（cell）交替行动 1 次，可用 `rule.first_side`（`"A"` 默认/`"B"`）指定先手；同侧待行动单位在轮到前死亡/不可选中时，由该侧下一位存活单位接替本次主行动；`rule.turn_mode="cycle"` 仅作显式可选的轮转模式（每回合双方各 1 个主行动单位，`rule.cycle_first_side` 指定先手）；额外出手/连携/通灵在对应主行动内立即结算 |
| 目标策略 | `solve.py` 默认「血最少优先」（`--policy kill`）；`confirm.py` / `replay_gate.py` 默认 `--policy column`（服务端日志口径：无特殊索敌模式的单体攻击优先同列最前，同列无存活目标时按固定种子随机存活目标）。另有 `threat`（打攻最高）/ `soul`（先打通灵师）/ `random`（按固定种子在存活敌阵中随机选目标）；`aoqi-lingchuwen prepare --policy` 默认 `column` 并同时透传 solve/confirm |
| 目标模式 | 技能可写 `mode: "row_last"`：先按当前策略选基础目标，再改打该目标所在横排最后 1 位（B 侧为每行最右格、A 侧为每行最左格，与 `_row_fronts` 前排定义相反）；其余 `mode`（`lowest_power_enemy`/`front_each_row` 等）见 `engine.py._pick_targets` |
| 面板 | 己方：`--panel-file` 覆盖实际六维（含星神等属性养成）；敌阵：截图读到的 生命/速度（截图生命≈图鉴×1.72，含星神等养成），攻防截图没给，用图鉴极限属性 |
| 星神与其它养成 | 属性加成全部由实际面板承载、不重复加；敌方只采用 `enemy_panel` 与战斗日志推断字段，未观测字段列入 `enemy_build.unmodeled`；完整口径见下方「模型边界补充说明」。 |
| 神运生命归一 | 神运时代图鉴 life 比灵初小 10 倍（22 万 vs 220 万）→ 神运精灵（奈非利塔/龙神/炼金/哆啦）生命 ×10 |
| 连续出手 | 技能可写 `hits: N`（如「连续出手 3 次」），一次出手内重复结算 N 次命中、每次命中前按目标策略重新选目标；[连携储备] 在拥有者下一次出手结束后获得[连携]，等下一次己阵精灵出手后立刻额外出手 1 次（不在同一次出手末尾自我触发；每大回合全阵合计上限 4 次） |
| 未建模项 | 逐只写在各自模型文件的 `notes` 里（例如概率项、契约召唤、[星月同辉] 等）；占位/近似数值用 `model_assumptions` 声明，实际出手时 `confirm` 按 `model_gaps` 阻断 |
| 龙尊觉醒 | 战斗开始前对己阵有 `dragon_lord_awakening` 被动的阵营，按龙尊精灵（`dragon_lord: true` 或名称含龙尊/年费名）的极限战力 `power` 取前 2 名赋 `[龙尊权能]` flag |
| 极限 | 回合上限在 solve 里放宽；双方都活着算平局（按血量差给分） |

### 模型边界补充说明

- 灵初标准被动：`load_models()` 按官方原文固定条款派生 `passive_flags`（不自动抽数值）：显式完整展开句「免疫初级负面效果、控制技，受到的非直接伤害降为0」或「拥有[灵初被动]」→ `standard_passive`；
  原文含「大回合开始时（自身）恢复满气势」→ `round_start_full_vigour`（`cycle` 模式第 2 大回合起首次主行动按满气势超杀；仅写 `拥有[灵初被动]` 未展开该句的模型不派生，按日志实测开场动作）；另记录
  `primary_negative_immune`/`control_immune`/`non_direct_immune` 与显式「免疫无法行动效果」→ `immune_unstoppable`、含[龙尊觉醒]→
  `dragon_lord_awakening`。标准被动对旧式初级负面/控制技仅保留标记（当前模型没有此类效果来源，未做行为拦截），不免疫灵初负面/高级负面（[灵力枷锁]等 `stun`
  、[灵力迷惑]、[超杀封印]、[受伤提升]、[疗愈衰减]、[强化消除]、[崩甲]等）与毁灭伤害（`true_damage`/`dot`）；`non_direct_damage` 才会被「非直接伤害降为0」免疫。原文明确免疫无法行动的精灵（如
  318778/318786/316481）由 `immune_unstoppable` 屏蔽 `stun`。早期模型 `notes` 里「免疫初级负面/控制/非直接伤害降0/气势机制未建模」是当时单模型未手写时的记录，现在由引擎统一基线处理，边界以本表为准

- [禁忌领域]/[圣像现世]/[圣像附身]（`7897 诸神禁忌·修伯里斯`，按 2026-12-31 游戏实际加载的 `config/battleconfig.aqz` 正式服词条建模，不再使用先行版）：`taboo_field` 在超杀 `before_act` 释放（`rounds` 默认 4，含释放当回合；重复释放叠加 4 回合并保留累计点数）；`_taboo_owner()` 在双方同时持有时返回空使扭转互相抵消；领域生效时 `_gain_soul` 改写敌方正魂→己方、己方负魂→敌方并累计扭转魂点，`_do_op` 把敌方灵盾/即时治疗目标改到领域侧同横排首位并累计值（`_transmigrate_ctx` 排除通灵师触发通灵所得灵盾/生命），毁灭伤害通过 `_taboo_true_damage_target` 从领域侧转移到敌方同横排首位并累计值；双方完整回合结束 `_taboo_check_removal()` 在累计魂≥16 或毁灭伤害+生命值+灵盾值≥1600 万时移除领域。`[圣像现世]` 触发条件为 `after_hit` 且 `crit: true`、`after_attacked`（实际命中且未免疫/未闪避并受击后）、`any_transmigrate` 且 `any_transmigrate_round_gte: 4`（累计达到4次后的每次通灵），共享 `per_round_max: ["holy_avatar", 3]`；`holy_avatar_mark` 排队到敌阵下一位出手者，未消耗标记最多保留1个完整回合；目标可消耗 480 `抵抗之力` 无效；否则进入 `holy_avatar` 完整出手：当前目标侧无面圣像计数+1，随后修伯里斯自身受到其 350% 双攻最大值毁灭伤害（可由领域转移；无领域转移致死则修伯里斯阵亡），若领域生效则延长1完整回合，并按该侧第1/2/3次分别给修伯里斯暴击率+30%、[战意激增·400%]（`_inspire_add +4.0`）、恢复50%基础生命值上限+[连携]。超杀 `after_act` 获得 `[生命补给·50%]`（`next_round_heal pct=0.5 base=true times=3`）。来源时代过滤由 `unit_era`/`era_at_least_lingchu` 判定（模型显式 `era` → `docs/data/spirits` 图鉴 `era` → 名称 `[时代]` 前缀），仅灵初及以上来源的灵盾/治疗/毁灭伤害/通灵之魂效果触发领域扭转；2027-01-01 灵初正理第1阵实战 maxHp=2,958,479（面板 2,908,479+英雄技 50,000），未观测到新时代同阵生命乘区，不采用 317791 的 +6.24% 外推模板；气势条由引擎统一处理、[圣像附身]第4次及以后按正式词条不追加效果，模型不再声明 `model_assumptions`

- 星神与其它养成口径：属性加成（星神/天赋/星轮/源兽/元魂/专精/装备）全部由实际面板承载、不重复加；星神开局气势与概率属性由 `sim/stargod.py` + `--stargod-file` 按官方等级表接入；
  星轨选中星迹与元魂等阶（jobLevel）的面板外概率属性经 `--astrolabe-file`/`--yuanhun-file` 与 `--effects-file` 挂到单位 `chance`，按 `--battle-seed` 固定种子掷骰；
  元魂已激活专属的增减伤由 `--effects-file` 接入且只改 mods 不改六维。敌方只采用 `enemy_panel`/`enemy_chance` 与战斗日志推断写入的字段（`enemy_inference` 记录方法与样本数；致死伤害只写 `min_pa/min_ma` 攻击下界，命中/暴击/格挡按战报结果写 `enemy_chance` 下界），未观测字段保留模型基础值并在
  `enemy_build` 审计列出 `unmodeled`；不再按官方推荐/满配假设叠星神、星轨、元魂属性；星神命中/闪避概率属性按灵初规则派生抵抗之力/强化之力并计入单位 flag，星轨/元魂面板外属性行中明示的 `抵抗之力+N`/`强化之力+N` 由 `aoqi-sim-profile.py` 写入 `astrolabe.json`/`yuanhun.json` 并经 `effects.json.flags` 汇总（用于 `unless_flag`/`flag_cost` 检查）；无属性特殊触发文本、天煞孤星、源兽/天赋双星等缺精确数值的效果未纳入模拟


## 加一只新精灵 / 新关卡

1. 从 `docs/data/spirits/*.json` 取这只的**整段技能原文**，写进 `models/<sid>.json` 的 `skills`；
2. 按「模型文件怎么读」把整段技能逐条翻成 `normal` / `super` / `triggers` / `revives` / `soul` 等；
   引擎里还没有的机制，先补 `engine.py`（新 op / 新条件 / 新时点）再写模型；
   没写进模型的部分记在 `notes`；
3. 新开 `stages/<stage>.json` 写 `enemy` 站位、`own_pool`、`rule`（可选 `attr_variants`）；
4. `python3 sim/solve.py --stage <stage>`。
