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

## 快速开始

```sh
python3 sim/solve.py              # 爬山 + 迭代局部搜索/交叉强化，结果只在本机打印
python3 sim/solve.py --policy threat --restarts 12 --battle-seed 123
python3 sim/solve.py --own 318831,317791,316740,316429,316481,318792,318875,321610   # 传自己的候选池
python3 sim/solve.py --own-file my_box.json     # ["sid", ...] 或 {"own_pool": [...]}
python3 sim/solve.py --own-file my_box.json --summon-pair OWNER_SID:CONTRACT_SID   # 契约配对：自动补入契约兽，固定 cell1=召唤师/cell2=契约兽，默认槽位+1
python3 sim/solve.py --out /tmp/solve.json
python3 sim/solve.py --stargod-file stargods.json --stargod-search --stargod-max-steps 4   # 星神槽位重分配搜索（默认关闭）
python3 sim/solve.py --astrolabe-file astrolabe.json --effects-file effects.json     --astrolabe-search --astrolabe-max-steps 4   # 星轨闪耀选择搜索（默认关闭）
python3 sim/solve.py --stargod-file stargods.json --astrolabe-file astrolabe.json \
    --effects-file effects.json --stargod-search --astrolabe-search \
    --joint-max-rounds 2 --joint-eval-budget 1600   # 星神+星轨交替联合搜索（两开关同时开启时自动启用）
python3 sim/solve.py --battle-seeds 1,2,3 --seed-top-k 3   # 最终候选多 seed 复评（默认关闭，--seed-jobs N 并行）
python3 sim/confirm.py --stages wanhua1 --lineup-file lineups.json --battle-seeds 1,2,3 --jobs 4   # 多 seed 并行确认
python3 sim/confirm.py --stages wanhua1 --own-file my_box.json --lineup-file lineups.json --summon-pair OWNER_SID:CONTRACT_SID --slots 7   # 强制契约配对与 cell1/cell2 站位
python3 sim/replay_gate.py --battle-log log.json --stage-file stage.json --lineup-file lineup.json --panel-file panels.json   # 战报回放门禁
python3 tests/test_sim.py         # 自测：模型文件完整性 + 引擎断言 + 求解器断言
```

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
- `replay_gate.py` 用真实服务端战报检查：初始气势与关卡配置一致（己方必须显式写入 `own_initial_vigour`，同格多单位按 `raceId` 匹配）、模型无条件复生与契约精灵携带关系一致、引擎 `battle_start` 后进场 `maxHp` 与日志一致（默认 2% 容差）、至少一个给定 seed 复现真实胜负且前 3 个主行动一致；主行动优先按 `seqa/seqb` 余队列还原固定循环队列，排除额外出手、伴随单位与多段重复记录，无余队列字段的旧日志回退每方每 `pr` 首个动作；退出码 0/2/1。
- `confirm.py --battle-seeds ... --jobs N` 在单进程内用 fork 进程池按 seed 并行计算，与顺序结果一致；`solve.py --battle-seeds ... --seed-jobs N` 对最终候选多 seed 复评并行。

回归测试统一放在顶层 `tests/`，与 `sim/`、`scripts/` 分离。

## 模型文件怎么读

`models/<sid>.json` 一只精灵一份，顶层字段：

| 字段 | 说明 |
| --- | --- |
| `sid` / `name` / `attr` / `role` / `power` / `stats` | 图鉴身份与面板（`life/pa/pd/ma/md/speed`） |
| `skills` | **整段技能原文**（`[{cat, name, effect}]`，照 `docs/data/spirits` 原文不改） |
| `normal` / `super` | 普攻 / 超杀：`use` 物攻 `pa` 或魔攻 `ma`、`mult` 倍率、`targets` 目标数、`mode`：`row` 同横排 / `col` 同纵列 / `adjacent` 主目标 + 最近目标 / `front_each_row` 敌阵各横排站位最前的存活精灵 / `lowest_power_enemy` 敌阵战力最低者 / `all` 敌阵全部存活 / `prefer_active` 优先攻击可以行动（无无法行动）的精灵 / `highest_power_enemy` 敌阵极限战力（`power`）最高者 / `enemy_last` 敌阵站位最后者（`cell` 最大）；`bonus_if`：`{"cond": {...}, "mult": N}` 超杀满足 `cond` 时倍率改为 N（如「若自身有[免疫]则强化至 600%」）；`split_total`：把总倍率按实际目标数均摊（如「敌阵所有精灵合计 800%」）；`no_damage`: `true` 为辅助技不造成伤害 |
| `no_disadvantage` | 为 `true` 时攻击逆克制属性的目标伤害不减少（按 1.0 倍计） |
| `form_skills` / `transformed_skills` | 变形态（如爆破形态）/ 通灵后的技能 |
| `extra_action_cap` | 每大回合额外出手上限（`[二段连击]` 等给 2） |
| `flag_death_gain` | `{"flag": "..", "name": "..", "per": N}`：阵亡者身上带该 flag 时给阵亡者方存活友军发 N 层 `name`（如[因缘果报]→[因缘之力]，每个持有者只发一次） |
| `dragon_lord` | 可选 `true`：标记该精灵为「龙尊精灵」（[龙尊觉醒]分配[龙尊权能]的候选；不写时引擎按名称含「龙尊」或年费名识别） |
| `triggers` | `on` 触发时点 + `cond` 条件 + `do` 效果列表 |
| `revives` | 复活次数与比例（`[死亡复生·x%]`） |
| `soul` | 通灵师配置：阈值 / 魂上限 / 回魂来源 / 通灵时机（`periodic_rounds` 每 N 个大回合结束周期通灵、`check_on` 指定时机通灵） |
| `notes` | 还没写进模型的部分、默认假设 |
| `passive_flags`（引擎派生） | 不写进 JSON；`load_models()` 按官方原文固定条款识别的共享被动标记（`standard_passive` / `primary_negative_immune` / `control_immune` / `non_direct_immune` / `immune_unstoppable` / `dragon_lord_awakening`），详见「模型边界」 |

- 时机 `on`：`battle_start` / `round_start` / `before_act`（出手前，带 `target`）/ `after_act`（出手后，带 `target` / `targets`）/
  `before_damage`（成为攻击目标时，带 `mult`/`elem`）/ `before_fatal`（本次伤害将打空生命+灵盾前，带 `attacker`/`incoming`）/ `ally_before_damage`（己阵任一精灵受击前，全队触发）/
  `after_damaged`（受击后存活，`ctx.hp_loss` 为本次实际掉血量）/ `after_hit`（攻击命中后，`ctx.elem` 为本次属性倍率）/ `after_heal`（恢复生命值后）/ `after_transmigrate`（通灵后，`ctx.consumed` 为本次消耗的通灵之魂数）/ `after_revive`（复活后）/ `round_end`（完整回合结束）/ `on_death` / `enemy_stunned`（敌阵精灵获得无法行动时，`ctx.stunned` 为该精灵）/ `enemy_death`（敌阵精灵阵亡时，`ctx.dead` 为该精灵、`ctx.killer` 为击杀者）/ `round_end_dead`（完整回合结束时对已阵亡精灵触发，用于「完整回合结束时若自身死亡则复活」）/ `ally_death`（己阵其他精灵阵亡时，`ctx.dead` 为该精灵）/ `ally_damaged`（己阵任一精灵受到攻击后，`ctx` 带 `attacker`/`defender`/`hp_loss`）/ `team_after_hit`（己阵任一精灵命中后给全阵触发，`ctx` 同 `after_hit`）/ `team_before_fatal`（己阵任一精灵本次伤害将致命前给全阵触发，`ctx` 带 `attacker`/`defender`/`incoming`）/ `ally_before_act`（己阵任一精灵出手前，`ctx` 带 `actor`/`targets`/`skill`/`kind`）/ `team_act`（己阵任一精灵每次出手结束后给全阵触发，`ctx.actor` 为出手者，连击/连携/通灵出手都计）/ `immune_triggered`（受击方因[免疫]挡下攻击时给被免疫者触发，`ctx.attacker`/`ctx.mult`）/ `immune_pool_full`（己阵因免疫挡下的攻击倍率累计每满 600% 时给全阵触发）；`loss_pool_full`（受击方累计失去每满 1 个生命上限的生命值触发一次，`ctx.loss` 为本次掉血）；`soul_immune_pool_full`（通灵师 `soul.immune_pool` 独立累计满阈触发，`ctx.src` 为本次触发免疫者）。`after_act` 的 `ctx` 同时带 `targets`（本次出手全部目标）；`after_hit` 的 `ctx` 带 `hp_loss`（本次命中的实际掉血量）。
- 条件 `cond`：`round_le` / `round_ge` / `round_eq` / `kind`（只看普攻/超杀）/ `mult_gte` / `mult_le` / `elem_le` / `elem_gte` /
  `has_shield` / `hp_below`（比例）/ `hp_gte_v` / `hp_lt_v` / `alive` / `flag_pos` / `flag_unset` /
  `flag_gte`（`[name, v]` 或多组）/ `transformed` / `col` / `col_in`（纵列属于列表）/ `col_ne` / `team_has_sid` / `team_base_role_kinds_gte`（己阵 role 中 神攻/神平衡/神速度/神盾 的种类数）/ `actor_flag_pos` / `actor_not_self` / `actor_role_in`（`ctx.actor` 职业包含任一子串）/ `eff_gte_base_pct` / `eff_lt_base_pct`（自身生命值+灵盾值 ≥ / < 基础生命值上限×比例）/ `attacker_flag` / `attacker_flag_pos` / `target_lingchu_negative`（目标是否带灵初负面：dot/疗愈衰减/无法行动/超杀封印/灵力枷锁/正受伤提升）/ `defender_flag_pos` / `target_flag_pos` / `dead_flag_pos` / `killer_flag_pos`（ctx.target / ctx.dead / ctx.killer 身上 flag）/ `defender_sid_in`（`ctx.defender` 的 sid 属于列表）/ `defender_hp_below` / `defender_role_in` / `defender_role_not_in`（ctx.actor / ctx.defender 身上 flag、血量与职业条件）/ `consumed_soul_gte`（`after_transmigrate` 本次消耗魂数 ≥ v）/ `stage_mode`（关卡 `modes` 包含该模式，如「精英狩猎」）
  `team_attr_kinds_gte` / `team_same_attr_others_gte` / `team_attr_count_gte`（`[attrs, n]` 己阵该属性数量）/ `team_role_count_gte`（`[role, n]`）/ `team_role_counts_gte`（`[[role, n], ...]` 多组职业数量同时满足）/ `team_roles_count_gte`（`[[role1, role2, ...], n]` 己阵 role 命中任一职业的精灵数合计 ≥ n）/ `row_speed_gt`（己阵同横排存活速度之和 > 敌阵同横排）/ `target_role_in` / `target_role_not_in` / `target_dead` / `any_ally_dead` / `no_ally_focus` / `hp_loss_zero`（本次受击没掉血，护盾全吸收）/ `any_target_has_shield`（本次出手全部攻击目标中有任一带灵盾值）/ `super_count_eq` / `super_count_gte`（本大回合已释放超杀次数）/ `team_tag_count_gte`（`[tag, n]` 己阵带该 tags 的数量）/ `hp_full`（满血）/ `self_stunned`（自身处于无法行动）/ `target_has_dot`（目标身上有持续伤害）/ `target_row_count_gte`（目标所在横排敌阵存活数量 ≥ v）/ `enemy_same_row_empty`（敌阵同横排已无存活精灵）/ `enemy_same_row_count_gte`（敌阵与自身同横排的存活数量 ≥ v）/ `hp_gte_pct`（自身当前生命比例 ≥ v）/ `row_attr_kinds_gte`（与自身同横排双方存活精灵的属性种类数 ≥ v）/ `enemy_dead_max` / `enemy_dead_min`（敌阵已阵亡数量 ≤ / ≥ v）/ `team_full`（己阵存活 ≥ 9）/ `round_mult_of`（当前大回合数是 v 的倍数）/ `targets_count_gte`（本次出手目标数 ≥ v）/ `stunned_same_row`（本次获无法行动的敌阵精灵与自身同横排）/ `dead_ally_count_gte`（己阵已阵亡数量 ≥ v）/ `first_power_gt`（己阵站位最前的存活精灵极限战力 > 敌阵站位最前的存活精灵）/ `hp_loss_zero`（`after_hit` 时本次命中未造成掉血）/ `team_role_count_lte`（`[role, n]` 己阵该职业数量 ≤ n）/ `team_act_count_eq`（己阵累计出手次数 == v）/ `all_flagholders_dead`（己阵带该 flag 的精灵全部已阵亡且至少有 1 位持有者；否定用 `not_all_flagholders_dead`）/ `immune_gt`（自身免疫层数 > v）/ `defender_immune_eq`（`ctx.defender` 免疫层数 == v）/ `defender_flag_unset`（`ctx.defender` 没有该 flag）/ `acted_via_link`（本次出手由[连携]触发）/ `has_ally_named` / `ally_named_absent`（己阵有无名字含该子串的存活精灵）/ `once` / `once_per_round` / `per_round_max` / `per_round_actor_max`（这四个带计数副作用的条件放在最后结算：前面的纯条件全部通过才计数；`per_round_actor_max: [name, n]` 按 `ctx.actor` 每大回合最多 n 次）。
- 效果 `op`：`mod_dealt` 伤害提升、`mod_taken` 受伤降低(负)/提升(正)、`hit_mod` 按次数计数的增减伤
  （`hits` 次后失效；`kind: taken` 挂受击者，`kind: dealt` 挂攻击者并在每次命中后扣 1 次）、`stat_add`/`stat_mul`、`shield` 灵盾、`shield_flat` 固定值灵盾、`hp_loss` 扣血、
  `flat_dealt` [固伤提升]、`flat_taken` [固伤降低]（按倍率×100×N 从对方固伤里扣）、`attr_counter` 属性变为克制目标、`attr_set` 把 `who` 的属性改为 `v`、`true_damage` 毁灭伤害（`split: true` 时在目标横排均摊；`v_flag: [flag, k]` 按目标持有该 flag 次数×k；不属于非直接伤害，不会被标准被动降为 0）、`non_direct_damage` 预留非直接伤害（`v` 倍双攻最大值，`split` 均摊；目标有「受到的非直接伤害降为0」时归 0；当前模型没有技能使用此 op，按与 `true_damage` 同口径作引擎约定，具体游戏口径待有原文样本再校准；毁灭伤害走 `true_damage`/`dot`）、`shield_src` 按来源生命上限比例给盾（`base: true` 用基础生命值上限 `base_life`，不含战斗内加成）、`shield_actor_src` 按 `ctx.actor` 的基础生命值上限比例给盾、`shield_src_split` 按来源生命上限比例在 `who` 目标间均摊给盾、`consume_block` 消耗[格挡之力]（点数 = 攻击倍率×100，令本次受击伤害减半；攻击方有[无视格挡]时不消耗）、`crit_charge` / `crit_dmg_up` 给目标挂 1 次完整出手的[暴击蓄力]/[暴伤提升]（由 `_take_turn` 快照后清空）、`focus` 支持 `remove_when_shield_zero: true`（自身灵盾值归 0 时移除），`stun` 无法行动（`who` 取多个目标时用 `turns` 指定每个目标的无法行动次数，不写 `turns` 按 `n`）、`super_seal` 给目标叠[超杀封印]（下次出手只能放普攻并消耗 1 层）、`super_mult_add` 超杀倍率永久 +v、`revive_self` 阵亡状态直接复活（`pct` 比例，`flag` 指定消耗的续命层名）、
  `soul` 加/减通灵之魂、`counter_to_soul` 按克制伤害累计换算魂、`soul_silence` [命运渺远]、
  `heal`、`heal_flat` 固定值回血、`heal_decay` [疗愈衰减]（下次回血减少来源生命上限的指定比例）、`taunt`、`focus` [集中·全体]/[集中·横向]、
  `immune` 免疫受击（`charges` 次数，不写按 `n`）、`dot` 持续伤害、
  `stealth` 隐身、`form` 变形态、`flag` 计数（`total` 时在目标间轮流分配共 total 次；`cap` 可给累加值封顶）、`flag_add_mult`、`link` [连携]、`grant_revive`（带 `sid` 给该 sid 友军，不写 `sid` 时按 `who`）、`confuse` [灵力迷惑]（下次出手打自己）、`next_round_revive` [时光回溯]（下回合开始满血复活）、`next_round_heal`（`pct`：下 1 个大回合开始时目标存活则按来源生命上限比例回血、已死则复生，`times` 计次）、`next_round_heal_flat`（`v`：下 1 个大回合开始时目标存活则恢复固定值生命）、`sacrifice_shield_flags`（`from_flag`/`to_flag`：献祭己阵带前者 flag 的存活友军全部当前生命值，令带后者 flag 的存活友军合计获得等量灵盾，均分）、`soul_per_ally_immune`（按己阵存活中 immune 次数盾 >0 的精灵数 × `delta` 加减敌阵通灵之魂）、`marked_strike`（对 `ctx[by]`（默认 `stunned`）身上带 `flag` 标记的目标结算 `v`×双攻最大值毁灭伤害，累计 `max` 次清除该标记）、`soul_drain_tag`、`break_armor`（[崩甲]：按 `add` 叠层，每层超物防/超魔防 ×0.9，最多 6 层，永久）、`flag_set`（把 `name` flag 直接赋值为 `v`）、`hunt_accumulate`（按受到带[精英]标识攻击的倍率累计，每满 `per`% 触发一次护盾与永久增伤，`times` 上限）/ `defense_shield`（按 `frac`×（超物防+超魔防）加护盾）、`hit_guard`（一次性受击守卫：`reduce` 减伤、`hits` 次数、`soul_drain` 受击后降攻击方通灵之魂）、`heal_lowest_incl_dead`（令己阵生命比例最低的 `n` 位回血，阵亡者按来源 `pct` 生命上限复活）、`fiction_shield`（[虚构神力]按 `pct` 生命上限或 `hp_loss_pct` 受击掉血比例加灵盾并累计强化）、`fiction_domain_save`（[虚构领域]致命前给 `ctx.defender` 80 万灵盾并消耗 1 层）、`revive_flat`（阵亡目标原地复活并恢复 `v` 点生命，不超过生命上限）。
- 选谁 `who`：`self` / `team` / `target` / `attacker` / `defender` / `lowest_ally`（`n` 位）/ `top_hp_ally` /
  `lowest_ally_same_col` / `lowest_row_ally`（同横排血量最低友军，`n` 位）/ `row_ally_front`（同横排、可按 `attrs` / `role` 过滤）/ `ally_sid` / `team_attr`（按 `attrs` 过滤，不写 `n` 即全体）/
  `allies_same_sid` / `next_role_ally` / `team_role`（按职业过滤友军）/ `team_flag`（带 `flag` 的存活友军，`order`: front/back + `n`）/ `team_flag_min`（带 `flag` 的友军中按 `by_flag` 层数升序取 `n` 位）/ `enemy_top_power_role_priority`（`roles` 优先顺序分组，组内战力降序，返回首位）/ `top_power_ally`（按战力降序，`n` 位）/ `team_tag`（带 `tags` 的友军，`order`: front/back + `n`）/ `same_col_ally`（同纵列全部存活友军，含自身）/ `top_power_role_ally`（按战力降序、可按 `role` 过滤）/ `adjacent_ally`（相邻 1 位友军，优先身前格）/ `same_row_top_hp_ally`（同横排生命上限最高的友军，`n` 位）/ `ally_sid_any`（`sids` 中任一 sid 的友军）/ `lowest_hp_enemy`（当前生命值最低的敌阵精灵，`n` 位）/ `team_role` 支持 `order`: front/back 与 `n`/ `top_hp_enemy` / `target_row`（目标所在横排全部，可带 `n` 取前 n 位、目标优先）/ `enemy_front_same_row`（同横排首位敌军）/ `enemy_same_row_ends` / `enemy_same_cell` /
  `enemy_first`（敌阵站位最前的存活精灵）/ `enemy_prefer_unstunned`（`n` 位存活敌阵精灵，无无法行动者优先、其余按站位）/ `stunned_enemies`（处于无法行动的存活敌阵精灵；配 `true_damage` 的 `split` 在带无法行动的目标间均摊）/ `next_attr_ally`（己阵下 1 位同属性存活友军：未出手优先、速度降序）/ `actor`（ctx.actor）/ `enemy_front_each_row` / `targets`（本次出手全部目标）/ `target_row_top_atk`（目标横排双攻最大值最高者）/ `lowest_power_enemy`（敌阵战力最低者）/ `next_enemy`（敌阵未出手里速度最高者；全出手过则取最快敌）/ `enemy_same_row_top_atk`（敌阵同横排双攻最大值最高者）/ `enemy_top_eff`（敌阵当前有效生命最高的 `n` 位，用作随机目标的确定性代理）/ `enemy_team` / `enemy_soulmaster` / `ally_same_row_or_col`（与自身同横排或同纵列的友军）/ `team_named`（`names` 子串匹配己阵存活友军）/ `ally_named`（同上，单指代用）/ `ally_named_any`（含已阵亡的己阵精灵）/ `front_ally_each_row`（己阵各横排站位最前的存活友军）/ `front_tag_without_flag`（己阵带 `tag` 且未持有 `flag` 的精灵中站位最前者）/ `front_each_row_team`（己阵各横排首位：己方每行最右格、敌方每行最左格）/ `front_each_row_foes`（敌阵各横排首位）/ `targets_last`（本次出手目标中站位最靠后的 `n` 位）/ `last4_balance_ally`。
- 引擎原生状态（写在 `flags` 里）：`extra_actions`（额外出手，每大回合受 `extra_action_cap` 限制）、
  `wide_strike`（[广域打击] 目标数 +N，出手后消耗）、`回气储备`（出手前补满气势 → 第 1 回合也能超杀）、
  `连携储备`（下 1 次出手后获得 1 次[连携]）、`form`（变形态）、`超杀封印`（下次出手超杀被改为普攻并消耗 1 层）、`焚烬封魔`（下次攻击倍率降至 100%，攻击后对本次目标结算 原倍率×100% 双攻最大值毁灭伤害）。另有按阵营的 `immune_pool`（因免疫挡下的攻击倍率累计，每满 600% 触发一次 `immune_pool_full`）。
- [连携]：己阵精灵出手后立刻出手 1 次（每大回合全阵最多合计获得 4 次，由引擎结算）。
- 通灵师：`role` 含「通灵」+ `soul` 配置（阈值/回魂来源）；满魂 → 灵盾（按生命上限比例）+ 立刻额外出手，并清空自身 `heal_decay`；
  `silence_until >= round` 时（[命运渺远]）不通灵。己阵首次死亡 +2 魂由引擎统一结算；该精灵带 `轮回跃境` flag 时改为 +4 并消耗 1 层。
  `soul` 可选字段：`soul_cap` 魂上限；`round_end_if_role_acted: {"roles": [...], "gain": N, "multi_at": 2, "gain_multi": M}` 完整回合结束按当回合出手过一次的对应职业精灵数回魂（≥ `multi_at` 位时取 `gain_multi`）；`periodic_rounds: 3` 每 3 个己阵完整回合结束触发一次通灵并消耗当前全部魂（`threshold` 仅作魂上限）；`check_on: ["own_after_act", "round_end"]` 加魂时不立即通灵，改在自身首次出手后 / 己阵完整回合结束检查阈值。`after_transmigrate` 的 `ctx.consumed` 可用于「通灵时按消耗魂数分档」的条件；`immune_pool: {"threshold": 500, "soul_gain": 8}` 独立累计己阵因免疫挡下的攻击倍率，每满 `threshold`% 回 `soul_gain` 点通灵之魂（与默认 600% 的 `immune_pool_full` 事件池互不干扰）。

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
- `own_flags` / `enemy_flags`：开局前赋予指定 sid 精灵的初始 flag（列表或 `{flag: 层数}`），用于表示进场前已确定的赋能/形态等状态；`own_initial_vigour` / `enemy_initial_vigour`：`{sid: vigour}` 服务端日志观测的进场实际气势（优先于星神开局加成）；`rule.turn_mode`：默认 `all`（服务端 `csn` 为大回合编号、`pr` 为跨大回合累计主行动序号，回退校准按默认 all 大回合模拟，不再按 `pr` 推断 cycle）；`cycle` 仅作显式可选的轮转模式（每回合双方各 1 个主行动单位，`rule.cycle_first_side` 为 `"A"` 默认或 `"B"`）；`rule.role_stat_buffs`：按显式配置放大指定职业属性（`roles`/`stats`/`mult`/`add`，可指定 `sides` 或 `side`）；`rule.stun_kill_sides`：列表中的阵营成功施加无法行动（`stun`）时立即秒杀该敌方目标（免疫无法行动者不触发）；`rule.unmodeled_effects`：官方规则中尚未建模的条款，非空时 `sim/solve.py` 返回 `incomplete_rule_model`、`sim/confirm.py` 不给出 `confirmed`；`modes`：关卡模式列表（如「精英狩猎」），供 `stage_mode` 条件判断。同一侧多个单位的英雄技团队光环（`stat_add`/`mod_dealt`/`mod_taken` 对 `team`）只生效一次，后续英雄单位仅执行自身效果。
- 官方规则字段：`scripts/data/newbietraining-stages.json` 保存 `LEVEL_CONFIG.rule` 原文（`rule` 字段）；回退脚本按 `mapId/nodeId/levelIndex` 读取并清洗标签后写入关卡 `rule.text` 与 `rule.officialRule.clauses`。`需 N 个大回合（内）击杀所有敌人/胜利` 转成 `rule.win_condition={type:"eliminate_all_within_rounds",rounds:N}` 与 `rule.round_start_winner={"side":"B","round":N+1}`；`击杀所有敌人即可获胜` 转成 `eliminate_all`；职业强化只有含明确 `%/倍` 数值时才写入 `rule.role_stat_buffs`；`我方/敌方打出无法行动效果时，秒杀对手` 写入 `rule.stun_kill_sides`（`我方`→`"A"`、`敌方`→`"B"`）；`己阵生效X通灵技时，全阵双攻+N万，双防+M万` 解析为 `rule.soul_skills_sids`（按通灵师模型名称匹配）与字典 `rule.stats_add`；其余无法转换的条款一律列入 `rule.unmodeled_effects`（同行的复合条款也会逐段审计，不被回合限制分支吞掉）。
- `constraints`：通灵师带上限、上阵精灵数上限。
- `attr_variants`：带幻元技的精灵上场时可选的属性（诺雅 321610 → 神灵 / 神暗），每个变体各算一套候选配置。

### 万化唯心挑战模式（`stages/wanhua*.json`）

关卡用 `modes: ["精英狩猎", "心象"]` 开启挑战专属规则；引擎只读这些模式名与关卡里的 `enemy_flags`，不写死任何一关的阵容。

- **精英**：`enemy_flags` 中带 `精英: 1` 的敌方单位；关卡 `enemy_panel` 可按规则覆盖其面板。精英每次出手固定攻击己方各横排首位，合计 `18.0` 倍攻击伤害（按目标数均摊；属性/减伤照常结算），出手后若任一受击目标当前生命低于受击前的 75% 则敌阵[心象] `+2`，否则 `+1`。
- **标记**：`enemy_flags` 中带 `标记: 1` 的敌方单位；其出手后令精英获得 1 次[连携]（每个完整回合最多 1 次，与普通连携共享每回合上限）。
- **非克制受击**：敌方单位受到来自己方的非克制攻击（属性倍率 ≤1.0）后，敌阵[心象] `+1`；克制攻击不增加。
- **心象触发**：累计满 `3` 点消耗 3 点，令敌方各横排首位（每行最左格）获得 `100%` 生命上限灵盾，并令敌方随机 1 只获得[连携]与[回气储备]；随机目标的确定性代理为存活敌方中双攻最高者（同值取 cell 小者）。
- **回合上限**：模式关卡强制在 `3` 大回合后结束（第 4 大回合开始即结束）；存活满 3 大回合或全歼敌阵均判挑战成功（`winner = "A"`）。结果额外返回 `survive_a`（己方存活数，即该场[龙之力]）与 `heart`，连续关卡通关要求累计 `survive_a ≥ 48`。
- **敌方日志推断与面板口径**：敌方不设 `official_max` 满配假设，也不按官方推荐生成星神/星轨/元魂配置。`enemy_panel` 中已采集字段（生命/速度/攻防等）直接生效且不重复叠；回退脚本从服务端战斗日志的敌方 `maxHp` 反推生命前面板值，并按引擎伤害公式 `raw = max(0, atk - def) * mult + 0.05 * atk`（反推前修正属性克制、暴击 2 倍、格挡 0.5 倍，排除击杀截断/免疫/未命中/非正样本）对同一敌方单位的多条有效命中取中位数，反解 `pa/pd/ma/md` 写入 `enemy_panel`；样本不足（少于 3 条且不满足 2 条相近）不写字段。反推方法与样本数写入关卡 `enemy_inference`，`solve.py` / `confirm.py` 的 `enemy_build` 审计列出采用字段、来源与 `unmodeled` 缺口（速度、概率属性、无样本攻防等）；概率属性只记录日志命中/暴击/格挡/未命中计数供审计，不换算为养成概率，也不补属性率。
- **配置约定**：精英双攻/双防按规则用 `enemy_panel` 覆盖；精英生命采用游戏内面板显示原值，不做事后缩放假设；`标记` 单位先按敌方职业（通灵师/召唤师/幻元师/带转化技者）配置，实际角标以游戏内为准；各敌方模型仍保留各自 `notes` 里的未建模项。`stages/wanhua*.json` 只存关卡敌阵/规则/面板，不存我方具体布阵或通关结论。

### 本地确认门禁（`sim/confirm.py`）

点击游戏内挑战前统一走这一入口，避免用零散临时脚本做确认：

```bash
# 不重新登录账号，只读 aoqi-owned.json 与已建模清单，离线只刷新候选池（需要面板另跑 --regen-panels）
python3 scripts/aoqi-scan.py --regen-pool

# 从培养快照导出模拟器输入（实际六维面板 + 星神 + 星轨 + 元魂等阶 + 非面板效果，全部写仓库外）
# 星迹/元魂等阶定义默认从官网公开配置获取，也可用 --astrolabe-config / --badge-config 指定本地配置
python3 scripts/aoqi-sim-profile.py --state ../aoqi-cultivation-state.json \
    --stargod-state ../aoqi-stargod-state.json --raw-pets ../aoqi-raw-pets.json \
    --out-dir ../aoqi-sim-profile

# 单关搜索（万化唯心关卡自动按存活数打分，可传入实际面板/星神/星轨/元魂等阶/非面板效果/初始 flag）
python3 sim/solve.py --stage wanhua1 --own-file aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json --stargod-file ../aoqi-sim-profile/stargods.json \
    --astrolabe-file ../aoqi-sim-profile/astrolabe.json --yuanhun-file ../aoqi-sim-profile/yuanhun.json \
    --effects-file ../aoqi-sim-profile/effects.json --flags-file flags.json --out /tmp/wanhua1.json

# 各关汇总确认：lineups.json 形如 {"wanhua1": [[0, "sid"], ...], ...}
python3 sim/confirm.py --own-file aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json --stargod-file ../aoqi-sim-profile/stargods.json \
    --astrolabe-file ../aoqi-sim-profile/astrolabe.json --yuanhun-file ../aoqi-sim-profile/yuanhun.json \
    --effects-file ../aoqi-sim-profile/effects.json --lineup-file lineups.json

# 若 solve.py 已搜出星神方案，可直接让 confirm 按该方案重算（无需先改账号）
python3 sim/confirm.py --own-file aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json --stargod-file ../aoqi-sim-profile/stargods.json \
    --stargod-plan-file /tmp/wanhua1.json --lineup-file lineups.json
```

- 契约配对：`sim/confirm.py --summon-pair 召唤师sid:契约兽sid` 会把契约兽补入本次校验候选池并强制双方同时上阵、召唤师固定 `cell1`（2 号位）、契约兽固定 `cell2`（3 号位）；未显式 `--slots` 时要求 `constraints.own_slots+1` 位，显式 `--slots` 覆盖优先；缺少任一方或槽位不符直接判失败。`scripts/aoqi-newbietraining-loop.py --summon-pair 召唤师实例id:契约兽实例id` 会校验快照 `summonerId/summonedId` 双向一致、解析玩家版模型 sid、按 `--slots+1` 位传 solve/confirm 并校验写阵契约槽位；`scripts/aoqi-newbietraining-fallback.py --summon-pair ...` 透传搜索。
- `aoqi-own-panels.json` 由 `scripts/aoqi-scan.py` 从游戏内 `PetDataService` 的 `battleProperty` 导出（`{sid: {life, pa, pd, ma, md, speed}}`；养成或换装后优先用 `--need panels --panel-sids <sid,...>` 定点重取，只有需要全量时才用 `--refresh-panels`）；面板按 sid 合并保留未复刷项，旧缓存没有面板时 `confirm.py` 仍会按缺口退回 `provisional`。
- `scripts/aoqi-sim-profile.py` 先把账号快照里的宠物实例 id 按图鉴名/属性映射为模型 sid（与 `aoqi-scan.py` 同一套匹配规则；匹配不到时保留实例 id 并记入 `meta.json.sidMapping.unmapped`），再导出六维完整的 `panels.json`，从 `aoqi-stargod-state.json` 按同一批 sid 导出 `stargods.json`（槽位、星神名、品质、等级），并从快照的 `astrolabe.raw` 与 `yuanhun.slots` 结合官方公开配置导出 `astrolabe.json`（选中星迹、每链已点亮资深星迹候选 `candidates`、突破状态、面板外概率属性）与 `yuanhun.json`（各槽职业与等阶、面板外概率属性）；`--raw-pets` 可补充星轮突破布尔值。输出目录放仓库外，不写账号数据入仓。
- 防重复计算口径：`panels.json` 的 `battleProperty` 实际六维是**唯一属性来源**，等级、天赋、星神、星轮、源兽、元魂、专精、装备的生命/攻防/速度加成全部已聚合其中；引擎不会从任何子系统再读取或相加属性。
- `--stargod-file` 按官方 `stargodconfig.json` 的等级表接入面板外效果：开局气势（气吞山河、气贯星河等，8 级 +80，按职业门槛判定第 1 大回合能否超杀，神攻 150、其余 100）与概率属性（暴击/防暴/命中/闪避/破击/格挡），汇总到单位 `chance` 并按 `--battle-seed` 掷骰；己方六维已在 `panels.json`，不重复叠星神属性率。天煞孤星与无属性文本的特殊星神（如诛敌不息）保留配置/审计记录但不臆造。
- **星轨（天迹星轮）与元魂等阶**：精灵卡片星神下面的三个条目属于天迹星轮，前两项是外圈星迹/星运属性，第三项是专属星轮或第三条属性；右侧罗马数字徽章对应元魂等阶（`jobLevel`）。它们带来的生命/攻防/速度与「全属性率」已经聚合在 `panels.json`（包括选中星迹的「生命率+…」，明确跳过不重复加）；选中星迹与「锤炼技巧」等元魂等阶里的**暴击率/防暴率/命中率/闪避率/破击率/格挡率**属于面板外概率属性，从官方 `astrolabeconfig.json` 的 `twinkleProps` 与 `petbadgeconfig.json` 对应等级的 `propsStr` 解析后汇总到 `effects.json.chance`，并随 `astrolabe.json`/`yuanhun.json` 输出。
- 引擎把 `effects.json.chance` 挂到单位 `chance` 上，不改六维；**概率属性按 `--battle-seed` 固定种子掷骰**（`solve.py`/`confirm.py` 默认 `1`，同种子同输入可复现）。口径：`暴击率-防暴率`、`闪避率-命中率`、`格挡率-破击率` 各自截断到 `[0,1]`；闪避使本次攻击完全落空，格挡使本次伤害减半，暴击按 `2 + 暴伤提升` 倍结算；显式 `[暴击蓄力·100%]` 必暴不受防暴率抵扣。结果中输出 `seed` 与 `chance_rolls`（rolls/triggered）便于复现核对；未配置概率属性时不产生随机效果。抵抗之力/强化之力与特殊触发文本（如条件型星迹）不硬猜，记在 `meta.json` 的 `astrolabeAudit` / `yuanhunGradeAudit` / `nonPanelUnmodeled`。
- `--effects-file` 还接入已激活元魂专属的「伤害+% / 减伤+%」与非面板概率属性；「速度+10、超物攻+…」等属性行明确跳过（已在实际面板），未激活专属不导出，同源重复去重。
- 未接入的装备/专精特殊效果与缺精确数值的星神会在 `meta.json` 的 `cultivationAudit` 中列为 `nonPanelUnmodeled`，不会混进属性重复计算。
- **星轨闪耀选择搜索（`--astrolabe-search`，默认关闭）**：需要新版 `astrolabe.json`（含 `candidates`，来自 `scripts/aoqi-sim-profile.py`）与 `effects.json`。每只精灵候选集为各链已点亮的资深星迹（每条链最后一个槽位），选择数不超过 `maxTwinkleCount`、链不重复；在固定布阵（及可选星神搜索方案）上逐只枚举合法子集做局部搜索（`--astrolabe-max-steps` 默认 6、`--astrolabe-eval-budget` 默认 800、`--astrolabe-top-k` 默认 1）。
  - 战斗接入：先扣除 `effects.json` 中原 `astrolabe` 来源的 `chance`，再加入新选中星迹概率属性，保留元魂等阶/专属及其他来源的 `chance`/`mods`，避免重复叠加；面板六维不重算。
  - 结果写入顶层 `astrolabe_search`（空间摘要、`yuanhunSearch.mode=fixed` 说明、`unmodeled`）、`results[].astrolabe_search`（步数/评估场数/方案/审计）与 `results[].astrolabe`（最终选中星迹与 chance）；`profile.astrolabeSearch` 记录开关与参数；`--astrolabe-fixed` 可显式保持原配置。
  - 元魂等阶/专属（`jobId`/`jobLevel`/`exclusiveId`）绑定账号与精灵，当前无可搜索的跨精灵重分配变量，保持固定输入并保留原有 chance/mods；星迹文本中的非概率效果、六维属性与未点亮星迹未纳入模型，均写入审计。星神搜索与星轨搜索是依次执行的坐标搜索，不宣称联合最优。
  - 确认支持：`confirm.py --astrolabe-file ... --effects-file ... --astrolabe-plan-file <solve输出> [--astrolabe-plan-index N]` 会校验方案覆盖该关全部有星轨数据的精灵、星迹键存在且不超过上限，按方案替换 `effects` 后重算，并输出 `stages[].astrolabe_plan` 审计与最终 `stages[].astrolabe`。`confirm.py` 可同时传入 `--stargod-plan-file` 与 `--astrolabe-plan-file`，按两套方案联合重算并分别输出 `stages[].stargod_plan` / `stages[].astrolabe_plan` 与最终 `star_gods` / `astrolabe`。
- **星神+星轨交替联合搜索（同时开启 `--stargod-search` 与 `--astrolabe-search` 时自动启用）**：对排前 `--joint-top-k`（默认取星神/星轨 top-k 较大值）个布阵结果，每轮先在当前星轨方案下优化星神，再在当前星神方案下优化星轨；整轮不再严格提升、达到 `--joint-max-rounds`（默认 2）或 `--joint-eval-budget`（默认 1600 场合计）即停。结果在顶层写入 `joint_search`（开关/轮数/预算/口径说明）、`results[].joint_loadout`（实际轮数/提升轮数/合计评估/初始与最终评分键）与 `profile.jointSearch`，最终配置仍由 `results[].stargod_search` / `results[].astrolabe_search` 及 `star_gods` / `astrolabe` 输出。该流程是启发式坐标搜索，不宣称两系统联合全局最优。
- **多 seed 复评（`--battle-seeds 1,2,3`，默认关闭）**：搜索完成后对排前 `--seed-top-k`（默认 3）个最终候选方案按给定 seed 列表（保留传入顺序、可重复）逐场重跑，`results[].seed_sweep` 输出 `seeds`、`perSeed`（每个 seed 的胜负/得分/存活/伤害等摘要）与 `aggregate`（胜场数、均分、最低分、最高分、平均伤害、平均心象与稳健键）；随后按 `winCount > scoreMin > scoreMean > damageMean > -heartMean` 重新排序。顶层写入 `battle_seeds`、`seed_sweep_top_k`、`seed_sweep` 与 `profile.seedSweep`。启用复评后 `solution_found` 只在复评的全部 seed 均同时满足胜利条件与存活门槛时记为 `solved`；仅部分 seed 达标或仅获胜但存活不足会在 `verdict_note` 中明确标注。`solve.py` 与 `confirm.py` 的存活门槛口径一致：默认读取关卡 `rule.pass_survive_num`（如万化唯心累计[龙之力]门槛；单关求解时该门槛为全关累计值，单关不达标不会判 solved），可用 `--threshold N` 覆盖，`0` 表示只看胜负；输出 `survive_threshold` 与 `threshold_source` 便于核对。
- **无解/未找到可行解**：`solve.py` 输出 `solution_found`、`verdict`（`solved` / `no_solution_found`）与 `verdict_note`；未找到 `winner == "A"` 的布阵时明确标为 `no_solution_found`，提示可能是当前模型/候选池/敌方日志推断口径下无解，或启发式搜索未覆盖，不把它当作已证明无解，也不允许据此发起挑战；`confirm.py` 仍判定 `failed`。
- 求解结果会带完整养成配置：`results[].star_gods`（星神槽位/已模拟效果）、`results[].astrolabe`（选中星迹、突破状态、概率属性）、`results[].yuanhun`（元魂槽位职业、等阶、概率属性）；顶层 `battle_seed` 记录战斗掷骰种子，`profile` 记录各输入文件路径与 sha256，便于复现。`confirm.py` 同样支持 `--astrolabe-file`、`--yuanhun-file`、`--effects-file`、`--battle-seed`，并在汇总结果里输出 `battle_seed` 与每关配置；支持 `--stargod-plan-file`（`solve.py --out` 输出，或 `{关卡id|all: [[slotKey, copyId], ...]}`；配合 `--stargod-plan-index` 选择 solve 输出中第几个带方案结果）按星神搜索方案重算，校验方案覆盖该关布阵全部非万变槽、副本不重复与同类约束，并在 `stages[].stargod_plan` 输出审计、`stages[].star_gods` 输出最终配置。
- **星神配置搜索（`--stargod-search`，默认关闭）**：开启后对排前 `--stargod-top-k`（默认 1）个布阵结果，在固定布阵上用局部搜索重分配星神槽位（`--stargod-max-steps` 默认 6，`--stargod-eval-budget` 默认最多评估 800 种不同效果配置，达到预算即停止）：
  - 候选副本池来自 `--stargod-file` 全部 sid 的非万变槽（含未上阵/仓库精灵身上的星神）；每个副本最多分配到上阵精灵一个槽位；
  - 万变槽（`changeable=true`）固定留在原精灵，不参与交换；同一精灵非万变槽不重复同类 `starGodType`；
  - 每步尝试跨精灵槽位交换，或用未占用的已建模有效果星神副本替换一个槽位；评估时把方案传给战斗引擎并按方案重算开局气势与概率属性（按每只精灵实际 flags/chance 效果签名缓存、同种子可复现；无建模效果差异的交换会跳过）；
  - 结果写入顶层 `stargod_search`（空间摘要）、`results[].stargod_search`（步数/评估场数/初始与最终审计）和 `results[].star_gods`（最终方案）；`profile.stargodSearch` 记录开关与步数；`--stargod-fixed` 可显式保持原固定配置（与默认一致，不改变旧结果哈希）；
  - 口径与限制：只模拟面板外效果（开局气势/概率属性）；己方六维已锁定在 `panels.json`，随拆卸产生的六维/属性率变化未建模；未纳入职业限制（`limitJobExclusion`/`limitJobNoAddZdl`）与专用星神背包限制，审计字段 `unmodeled` 会列出；把搜索方案应用到游戏前须按实际装备规则逐槽核对；本地可用 `confirm.py --stargod-file ... --stargod-plan-file <solve输出>` 直接验证该方案（无需先改账号），实际在游戏里重配后仍需重新导出 profile 再用新 profile 跑 `confirm.py` 做最终确认。元魂等阶/专属与未开启星轨搜索时仍为固定输入。

- 候选池只读现成账号扫描输出，不允许在脚本里写死；不在候选池的精灵直接拒绝；缺模型时按官方技能原文逐只整段补充建模并导出后再求解，不得以缺模型为由停止流程。
- 退出码 `0` 仅在**全部关卡过关、累计存活达标且参战精灵六维面板均有实际覆盖**时返回（`confirmed`）；
  模拟过关但仍有精灵使用模型面板时返回 `3`（`provisional`），不算严格确认；模拟未过返回 `2`。
- 脚本只读取关卡文件，不写入具体布阵、求解结论或账号数据；`--out` 请写到仓库外。

### 求解器输入：我方候选池来自外部

「我方有什么精灵」不写死，按以下顺序取：

1. `--own "sid,sid,..."` 或 `--own-file box.json`（`["sid",...]` / `{"own_pool":[...]}` / `{"owned":[...]}`）；
2. 否则读 `stages/<stage>.json` 的 `own_pool`。

其它参数：`--enemy "0:sid,1:sid,..."` 覆盖敌阵、`--slots N` 上阵数量（默认读 `constraints.own_slots`）、`--summon-pair 召唤师sid:契约兽sid` 启用契约配对（自动把扫描候选池排除的契约兽补入本次搜索池，固定 `cell1`=召唤师/`cell2`=契约兽，枚举/换位/换人/扰动/交叉全部保持锁定；未显式 `--slots` 时默认上阵数为 `own_slots+1`）、`--battle-seed N` 战斗概率掷骰种子（默认 `1`；`--seed` 只控制搜索起点/扰动）。
候选池里若有精灵还没建模型（`sim/models/<sid>.json` 不存在）或缺 `normal`/`super`，
`validate_pool` 会直接报错列出，不会拿半套规则硬跑。

搜索策略：候选配置数（组合数 × 幻元变体）不多时逐个枚举配置、各自爬山（换位 + 挪空格）；
配置太多就不枚举组合，直接在整个候选池上爬山，邻居 = 换位 + 挪空格 + 换人。

算法细节：
- 评分先比 ``score``，同分平台再比「己方实际造成伤害（含被灵盾吸收的部分）」和「压低敌阵心象」；
  万化唯心的敌阵灵盾会把血量占比顶回 1.0，只比总分会让搜索卡在大量同分的 -100 平台上。
- 评估器按阵型缓存结果，同阵型跨步/跨重启不重复模拟；属性变体也只对每个阵型取最优。
- 大候选池后半程从「最优局部解 + 随机多步扰动」继续爬（迭代局部搜索），
  再对排名靠前的局部最优做交叉强化；前排依旧保留随机起点以覆盖不同阵容。

## 挑战候选排行与战斗日志（只读/外部落盘）

- 挑战目标优先级可先用只读脚本 `scripts/aoqi-challenge-candidates.py` 评估：结合账号拥有、图鉴字典 `birth/send` 入口、图鉴时代/职业/属性/战力与本地关卡元数据建模情况，按 `acquisitionType` 区分 `direct_challenge`（直接挑战）、`evolution_challenge`（挑战进化）、`event_evolution`（活动进化）与 `direct_claim`（直接领取/参与领取；排除 VIP/皮肤/商城等付费途径），输出 `priorityScore`（收益 75% + 可执行性 25%）、`canLocalConfirm`、`stages`、`entry` 等；`--claims-only` / `--evolutions-only` / `--acquisition-types` 可按类型筛选。默认只筛 `[灵初]`、`[神运]` 两时代，结果写仓库外；`requiresLiveCheck=true` 表示入口在线状态与领取/进化条件需另行核对，`canLocalConfirm=false` 表示尚无本地关卡模型，不可直接 solve/confirm 或发挑战。
- `scripts/aoqi-challenge.py apply --battle-log-out <仓库外 JSON>` 可从响应/请求参数提取服务端 `br`，保存完整原始 `raw` 与逐回合摘要（来源/技能/目标命中、免疫、格挡、暴击、伤害、治疗、buff 变化、掉落与经验），并在执行记录写入 `battleLogPath` / `battleLogSummary` / `battleLogError`；日志写仓库外且不覆盖已有文件。service 响应若只返回序列化对象且请求参数不含 `br`，不会擅自增加全局 socket 拦截，日志缺失原因会如实记录。

## 模型边界

| 项 | 处理 |
| --- | --- |
| 伤害公式 | `伤害 = 倍率 × (攻 − 防) + 5% 攻`，再 × 克制(1.5/1/0.5) × (1+伤害提升) × (1−受伤降低)；显式必暴时再 ×(2.0+暴伤提升)。倍率/加成叠乘。来源见 `sources.md` 的 B 站数值帖（神运口径，灵初沿用） |
| 随机 | 面板外概率属性按固定种子掷骰：暴击率/防暴率、闪避率/命中率、格挡率/破击率差额截断到 `[0,1]`；暴击按 `2.0+暴伤提升` 倍、闪避使本次攻击落空、格挡使本次伤害减半。`--battle-seed` 默认 `1`，同种子同输入可复现；显式 `[暴击蓄力·100%]` 必暴且不被防暴率抵消；`[格挡之力]` 仍按消耗点数确定性减伤 50% |
| 气势 | 基础起始 50；默认 `all` 模式下第 1 大回合普攻、第 2 大回合起每大回合超杀；`cycle` 模式下每个单位首次主行动按初始气势判定（之后主行动超杀），但标准被动/原文含「大回合开始时（自身）恢复满气势（第1大回合除外）」的精灵从第 2 大回合起首次主行动按满气势超杀。关卡 `own_initial_vigour` / `enemy_initial_vigour` 优先于星神计算；无该字段时带[回气储备]首回合超杀，星神「气吞山河」+50 / 「气贯星河」+80 按 `--stargod-file` 计入；神攻需 150 其余需 100 |
| 灵初标准被动 | `load_models()` 按官方原文固定条款派生 `passive_flags`（不自动抽数值）：显式完整展开句「免疫初级负面效果、控制技，受到的非直接伤害降为0」或「拥有[灵初被动]」→ `standard_passive`；原文含「大回合开始时（自身）恢复满气势」→ `round_start_full_vigour`（`cycle` 模式第 2 大回合起首次主行动按满气势超杀；仅写 `拥有[灵初被动]` 未展开该句的模型不派生，按日志实测开场动作）；另记录 `primary_negative_immune`/`control_immune`/`non_direct_immune` 与显式「免疫无法行动效果」→ `immune_unstoppable`、含[龙尊觉醒]→ `dragon_lord_awakening`。标准被动对旧式初级负面/控制技仅保留标记（当前模型没有此类效果来源，未做行为拦截），不免疫灵初负面/高级负面（[灵力枷锁]等 `stun`、[灵力迷惑]、[超杀封印]、[受伤提升]、[疗愈衰减]、[强化消除]、[崩甲]等）与毁灭伤害（`true_damage`/`dot`）；`non_direct_damage` 才会被「非直接伤害降为0」免疫。原文明确免疫无法行动的精灵（如 318778/318786/316481）由 `immune_unstoppable` 屏蔽 `stun`。早期模型 `notes` 里「免疫初级负面/控制/非直接伤害降0/气势机制未建模」是当时单模型未手写时的记录，现在由引擎统一基线处理，边界以本表为准 |
| 出手顺序 | 默认 `all`：每大回合所有存活单位按站位顺序（cell）交替行动 1 次；服务端 `csn` 是大回合编号、`pr` 是跨大回合累计主行动序号，回退校准不按 `pr` 推断 cycle；关卡显式 `rule.turn_mode="cycle"` 才按站位轮转，每大回合双方各 1 个主行动单位，死亡/不可选中跳过，额外出手/连携/通灵在该主行动内立即结算，`rule.cycle_first_side`（`"A"` 默认/`"B"`）指定每回合先手 |
| 目标策略 | 默认「血最少优先」（`--policy kill`），另有 `threat`（打攻最高）/ `soul`（先打通灵师）/ `random`（按固定种子在存活敌阵中随机选目标）/ `column`（服务端日志口径：无特殊索敌模式的单体攻击优先同列最前，同列无存活目标时按固定种子随机存活目标） |
| 面板 | 己方：`--panel-file` 覆盖实际六维（含星神等属性养成）；敌阵：截图读到的 生命/速度（截图生命≈图鉴×1.72，含星神等养成），攻防截图没给，用图鉴极限属性 |
| 星神与其它养成 | 属性加成（星神/天赋/星轮/源兽/元魂/专精/装备）全部由实际面板承载、不重复加；星神开局气势与概率属性由 `sim/stargod.py` + `--stargod-file` 按官方等级表接入；星轨选中星迹与元魂等阶（jobLevel）的面板外概率属性经 `--astrolabe-file`/`--yuanhun-file` 与 `--effects-file` 挂到单位 `chance`，按 `--battle-seed` 固定种子掷骰；元魂已激活专属的增减伤由 `--effects-file` 接入且只改 mods 不改六维。敌方只采用 `enemy_panel` 与战斗日志推断写入的字段（`enemy_inference` 记录方法与样本数），未观测字段保留模型基础值并在 `enemy_build` 审计列出 `unmodeled`；不再按官方推荐/满配假设叠星神、星轨、元魂属性；抵抗/强化之力、无属性特殊触发文本、天煞孤星、源兽/天赋双星等缺精确数值的效果未纳入模拟 |
| 神运生命归一 | 神运时代图鉴 life 比灵初小 10 倍（22 万 vs 220 万）→ 神运精灵（奈非利塔/龙神/炼金/哆啦）生命 ×10 |
| 连续出手 | 技能可写 `hits: N`（如「连续出手 3 次」），一次出手内重复结算 N 次命中、每次命中前按目标策略重新选目标；[连携储备] 在下一次出手后转为[连携]立刻额外出手 1 次（每大回合全阵合计上限 4 次） |
| 未建模项 | 逐只写在各自模型文件的 `notes` 里（例如概率项、契约召唤、[星月同辉] 等） |
| 龙尊觉醒 | 战斗开始前对己阵有 `dragon_lord_awakening` 被动的阵营，按龙尊精灵（`dragon_lord: true` 或名称含龙尊/年费名）的极限战力 `power` 取前 2 名赋 `[龙尊权能]` flag |
| 极限 | 回合上限在 solve 里放宽；双方都活着算平局（按血量差给分） |

## 加一只新精灵 / 新关卡

1. 从 `docs/data/spirits/*.json` 取这只的**整段技能原文**，写进 `models/<sid>.json` 的 `skills`；
2. 按「模型文件怎么读」把整段技能逐条翻成 `normal` / `super` / `triggers` / `revives` / `soul` 等；
   引擎里还没有的机制，先补 `engine.py`（新 op / 新条件 / 新时点）再写模型；
   没写进模型的部分记在 `notes`；
3. 新开 `stages/<stage>.json` 写 `enemy` 站位、`own_pool`、`rule`（可选 `attr_variants`）；
4. `python3 sim/solve.py --stage <stage>`。
