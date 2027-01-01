# 模拟器模型枚举

返回模型 schema：[schema.md](schema.md) · 返回模拟器说明：[README.md](README.md)

## 触发时机 `on`

- 时机 `on`：`battle_start` / `round_start` / `before_act`（出手前，带 `target`）/ `after_act`（出手后，带 `target` / `targets`）/
  `before_damage`（成为攻击目标时，带 `mult`/`elem`）/ `before_fatal`（本次伤害将打空生命+灵盾前，带 `attacker`/`incoming`）/ `ally_before_damage`（己阵任一精灵受击前，全队触发）/
  `after_damaged`（受击后存活，`ctx.hp_loss` 为本次实际掉血量）/ `after_attacked`（实际受到攻击后，无论是否破防/闪避，受击者存活时触发）/ `after_hit`（攻击命中后，`ctx.elem` 为本次属性倍率）/ `after_heal`（恢复生命值后）/ `after_transmigrate`（通灵后，`ctx.consumed` 为本次消耗的通灵之魂数）/
    `after_revive`（复活后）/ `round_end`（完整回合结束）/ `on_death` / `enemy_stunned`（敌阵精灵获得无法行动时，`ctx.stunned` 为该精灵）/ `enemy_death`（敌阵精灵阵亡时，
    `ctx.dead` 为该精灵、`ctx.killer` 为击杀者）/ `round_end_dead`（完整回合结束时对已阵亡精灵触发，用于「完整回合结束时若自身死亡则复活」）/ `ally_death`（己阵其他精灵阵亡时，`ctx.dead` 为该精灵）/ `ally_damaged`（己阵任一精灵受到攻击后，`ctx` 带
      `attacker`/`defender`/`hp_loss`）/ `team_after_hit`（己阵任一精灵命中后给全阵触发，`ctx` 同 `after_hit`）/ `team_before_fatal`（己阵任一精灵本次伤害将致命前给全阵触发，
    `ctx` 带 `attacker`/`defender`/`incoming`）/ `ally_before_act`（己阵任一精灵出手前，`ctx` 带 `actor`/`targets`/`skill`/`kind`）/ `team_act`（己阵任一精灵每次出手结束后给全阵触发，`ctx.actor` 为出手者，连击/连携/
      通灵出手都计）/ `immune_triggered`（受击方因[免疫]挡下攻击时给被免疫者触发，`ctx.attacker`/`ctx.mult`）/ `immune_pool_full`（己阵因免疫挡下的攻击倍率累计每满 600% 时给全阵触发）；
    `loss_pool_full`（受击方累计失去每满 1 个生命上限的生命值触发一次，`ctx.loss` 为本次掉血）；`soul_immune_pool_full`（通灵师 `soul.immune_pool` 独立累计满阈触发，`ctx.src` 为本次触发免疫者）。`after_act` 的 `ctx` 同时带 `targets`
      （本次出手全部目标）；`after_hit` 的 `ctx` 带 `hp_loss`（本次命中的实际掉血量）。

## 条件 `cond`

- 条件 `cond`：`round_le` / `round_ge` / `round_eq` / `kind`（只看普攻/超杀）/ `mult_gte` / `mult_le` / `elem_le` / `elem_gte` /
  `has_shield` / `hp_below`（比例）/ `hp_gte_v` / `hp_lt_v` / `alive` / `flag_pos` / `flag_unset` /
  `flag_gte`（`[name, v]` 或多组）/ `transformed` / `col` / `col_in`（纵列属于列表）/ `col_ne` / `team_has_sid` / `team_base_role_kinds_gte`（己阵 role 中 神攻/神平衡/神速度/神盾 的种类数）/
    `actor_flag_pos` / `actor_not_self` / `actor_role_in`（`ctx.actor` 职业包含任一子串）/
    `eff_gte_base_pct` / `eff_lt_base_pct`（自身生命值+灵盾值 ≥ / < 基础生命值上限×比例）/ `attacker_flag` / `attacker_flag_pos` / `target_lingchu_negative`（目标是否带灵初负面：dot/疗愈衰减/无法行动/超杀封印/灵力枷锁/
      正受伤提升）/ `defender_flag_pos` / `target_flag_pos` /
    `dead_flag_pos` / `killer_flag_pos`（ctx.target / ctx.dead / ctx.killer 身上 flag）/ `defender_sid_in`（`ctx.defender` 的 sid 属于列表）/ `defender_hp_below` / `defender_role_in` /
      `defender_role_not_in`（ctx.actor / ctx.defender 身上 flag、
    血量与职业条件）/ `consumed_soul_gte`（`after_transmigrate` 本次消耗魂数 ≥ v）/ `stage_mode`（关卡 `modes` 包含该模式，如「精英狩猎」）
  `team_attr_kinds_gte` / `team_same_attr_others_gte` / `team_attr_count_gte`（`[attrs, n]` 己阵该属性数量）/ `team_role_count_gte`（`[role, n]`）/ `team_role_counts_gte`（
    `[[role, n], ...]` 多组职业数量同时满足）/ `team_roles_count_gte`（`[[role1, role2, ...], n]` 己阵 role 命中任一职业的精灵数合计 ≥ n）/
    `row_speed_gt`（己阵同横排存活速度之和 > 敌阵同横排）/ `target_role_in` / `target_role_not_in` / `target_dead` / `any_ally_dead` / `no_ally_focus` / `hp_loss_zero`（本次受击没掉血，
    护盾全吸收）/ `any_target_has_shield`（本次出手全部攻击目标中有任一带灵盾值）/ `super_count_eq` / `super_count_gte`（本大回合已释放超杀次数）/ `team_tag_count_gte`（`[tag, n]` 己阵带该 tags 的数量）/ `hp_full`（满血）/
      `self_stunned`（自身处于无法行动）/ `target_has_dot`（目标身上有持续伤害）/
      `target_row_count_gte`（目标所在横排敌阵存活数量 ≥ v）/ `enemy_same_row_empty`（敌阵同横排已无存活精灵）/ `enemy_same_row_count_gte`（敌阵与自身同横排的存活数量 ≥ v）/ `hp_gte_pct`（自身当前生命比例 ≥ v）/
        `row_attr_kinds_gte`（与自身同横排双方存活精灵的属性种类数 ≥ v）/ `enemy_dead_max` /
      `enemy_dead_min`（敌阵已阵亡数量 ≤ / ≥ v）/ `team_full`（己阵存活 ≥ 9）/ `round_mult_of`（当前大回合数是 v 的倍数）/ `targets_count_gte`（本次出手目标数 ≥ v）/ `stunned_same_row`（本次获无法行动的敌阵精灵与自身同横排）/
        `dead_ally_count_gte`（己阵已阵亡数量 ≥ v）/ `first_power_gt`（己阵站位最前的存活精灵极限战力 > 敌阵站位最前的存活精灵）/
      `hp_loss_zero`（`after_hit` 时本次命中未造成掉血）/ `team_role_count_lte`（`[role, n]` 己阵该职业数量 ≤ n）/ `team_act_count_eq`（己阵累计出手次数 == v）/ `all_flagholders_dead`（己阵带该 flag 的精灵全部已阵亡且至少有
        1 位持有者；
    否定用 `not_all_flagholders_dead`）/ `immune_gt`（自身免疫层数 > v）/ `defender_immune_eq`（`ctx.defender` 免疫层数 == v）/ `defender_flag_unset`（`ctx.defender` 没有该 flag）/ `acted_via_link`
      （本次出手由[连携]触发）/ `has_ally_named` / `ally_named_absent`（己阵有无名字含该子串的存活精灵）/
      `any_transmigrate_round_eq` / `any_transmigrate_round_gte`（本大回合累计通灵次数 == / ≥ v）/ `once` / `once_per_round` / `per_round_max` / `per_round_actor_max`（这四个带计数副作用的条件放在最后结算：前面的纯条件全部通过才计数；
    `per_round_actor_max: [name, n]` 按 `ctx.actor` 每大回合最多 n 次）。

## 效果 `op`

- 效果 `op`：`mod_dealt` 伤害提升、`mod_taken` 受伤降低(负)/提升(正)、`hit_mod` 按次数计数的增减伤
  （`hits` 次后失效；`kind: taken` 挂受击者，`kind: dealt` 挂攻击者并在每次命中后扣 1 次）、`stat_add`/`stat_mul`、`shield` 灵盾、`shield_flat` 固定值灵盾、`hp_loss` 扣血、
  `flat_dealt` [固伤提升]、`flat_taken` [固伤降低]（按倍率×100×N 从对方固伤里扣）、`attr_counter` 属性变为克制目标、`attr_set` 把 `who` 的属性改为 `v`、`true_damage` 毁灭伤害（`split: true` 时在目标横排均摊；
    `v_flag: [flag, k]` 按目标持有该 flag 次数×k；不属于非直接伤害，不会被标准被动降为 0）、`non_direct_damage` 预留非直接伤害（`v` 倍双攻最大值，`split` 均摊；
    目标有「受到的非直接伤害降为0」时归 0；当前模型没有技能使用此 op，按与 `true_damage` 同口径作引擎约定，具体游戏口径待有原文样本再校准；毁灭伤害走 `true_damage`/`dot`）、`shield_src` 按来源生命上限比例给盾（
      `base: true` 用基础生命值上限 `base_life`，不含战斗内加成）、`shield_actor_src` 按 `ctx.actor` 的基础生命值上限比例给盾、`shield_src_split` 按来源生命上限比例在 `who` 目标间均摊给盾、
      `consume_block` 消耗[格挡之力]（点数 = 攻击倍率×100，
    令本次受击伤害减半；攻击方有[无视格挡]时不消耗）、`crit_charge` / `crit_dmg_up` 给目标挂 1 次完整出手的[暴击蓄力]/[暴伤提升]（由 `_take_turn` 快照后清空）、`focus` 支持
      `remove_when_shield_zero: true`（自身灵盾值归 0 时移除），`stun` 无法行动（`who` 取多个目标时用 `turns` 指定每个目标的无法行动次数，不写 `turns` 按 `n`）、`super_seal`
      给目标叠[超杀封印]（下次出手只能放普攻并消耗 1 层）、`super_mult_add` 超杀倍率永久 +v、
    `revive_self` 阵亡状态直接复活（`pct` 比例，`flag` 指定消耗的续命层名）、
  `soul` 加/减通灵之魂、`counter_to_soul` 按克制伤害累计换算魂、`soul_silence` [命运渺远]、
  `heal`（`pct` 默认按效果来源最大生命回血，`base: true` 按被治疗者基础生命上限 `base_life`）、`heal_flat` 固定值回血、`heal_decay` [疗愈衰减]（下次回血减少来源生命上限的指定比例）、`taunt`、`focus` [集中·全体]/[集中·横向]、
  `immune` 免疫受击（`charges` 次数，不写按 `n`）、`dot` 持续伤害、
  `stealth` 隐身、`form` 变形态、`copy_buffs`（复制 `who` 目标正面 `mod`：`dealt>0` / `taken<0` 追加给自身，不改动目标；flag 类增益未纳入）、`transform`（把 `who` 目标替换为 `sid` 目标模型，保留原六维/生命，持续 1 次出手后还原；`unless_flag`/`flag_cost` 可令变身无效并扣 flag）、`flag` 计数（`total` 时在目标间轮流分配共 total 次；`cap` 可给累加值封顶）、`flag_add_mult`、`link` [连携]、`grant_revive`（带 `sid` 给该 sid 友军，不写 `sid` 时按 `who`）、`confuse`
    [灵力迷惑]（下次出手打自己）、`next_round_revive` [时光回溯]（下回合开始满血复活）、`next_round_heal`（`pct`：下 1 个大回合开始时目标存活则按来源生命上限比例回血、已死则复生；`base: true` 改按目标基础生命值上限，`times` 计次）、`next_round_heal_flat`（`v`：下 1 个大回合开始时目标存活则恢复固定值生命）、`sacrifice_shield_flags`（`from_flag`/`to_flag`：献祭己阵带前者 flag 的存活友军全部当前生命值，
      令带后者 flag 的存活友军合计获得等量灵盾，均分）、`soul_per_ally_immune`（按己阵存活中 immune 次数盾 >0 的精灵数 × `delta` 加减敌阵通灵之魂）、`marked_strike`（对 `ctx[by]`（默认 `stunned`
      ）身上带 `flag` 标记的目标结算 `v`×双攻最大值毁灭伤害，
    累计 `max` 次清除该标记）、`soul_drain_tag`、`break_armor`（[崩甲]：按 `add` 叠层，每层超物防/超魔防 ×0.9，最多 6 层，永久）、`flag_set`（把 `name` flag 直接赋值为 `v`）、`hunt_accumulate`（按受到带[精英]标识攻击的倍率累计，每满 `per`
      % 触发一次护盾与永久增伤，`times` 上限）/ `defense_shield`（按 `frac`×（超物防+超魔防）加护盾）、`hit_guard`（一次性受击守卫：`reduce` 减伤、`hits` 次数、
    `soul_drain` 受击后降攻击方通灵之魂）、`heal_lowest_incl_dead`（令己阵生命比例最低的 `n` 位回血，阵亡者按来源 `pct` 生命上限复活）、`fiction_shield`（[虚构神力]按 `pct` 生命上限或 `hp_loss_pct` 受击掉血比例加灵盾并累计强化）、
      `fiction_domain_save`（[虚构领域]致命前给 `ctx.defender` 80 万灵盾并消耗 1 层）、`revive_flat`（阵亡目标原地复活并恢复 `v` 点生命，不超过生命上限）。

## 目标选择 `who`

- 选谁 `who`：`self` / `team` / `target` / `attacker` / `defender` / `lowest_ally`（`n` 位）/ `top_hp_ally` /
  `lowest_ally_same_col` / `lowest_row_ally`（同横排血量最低友军，`n` 位）/ `row_ally_front`（同横排、可按 `attrs` / `role` 过滤）/ `ally_sid` / `team_attr`（按 `attrs` 过滤，不写 `n` 即全体）/
  `allies_same_sid` / `next_role_ally` / `team_role`（按职业过滤友军）/ `team_flag`（带 `flag` 的存活友军，`order`: front/back + `n`）/ `team_flag_min`（带 `flag` 的友军中按 `by_flag` 层数升序取 `n` 位）/
    `enemy_top_power_role_priority`（`roles` 优先顺序分组，组内战力降序，返回首位）/ `top_power_ally`（按战力降序，`n` 位）/ `team_tag`（带 `tags` 的友军，
    `order`: front/back + `n`）/ `same_col_ally`（同纵列全部存活友军，含自身）/ `top_power_role_ally`（按战力降序、可按 `role` 过滤）/ `adjacent_ally`（相邻 1 位友军，优先身前格）/ `same_row_top_hp_ally`
      （同横排生命上限最高的友军，`n` 位）/ `ally_sid_any`（`sids` 中任一 sid 的友军）/ `lowest_hp_enemy`（当前生命值最低的敌阵精灵，`n` 位）/
      `team_role` 支持 `order`: front/back 与 `n`/ `top_hp_enemy` / `target_row`（目标所在横排全部，
    可带 `n` 取前 n 位、目标优先）/ `enemy_front_same_row`（同横排首位敌军）/ `enemy_same_row_ends` / `enemy_same_cell` /
  `enemy_first`（敌阵站位最前的存活精灵）/ `enemy_prefer_unstunned`（`n` 位存活敌阵精灵，无无法行动者优先、其余按站位）/ `stunned_enemies`（处于无法行动的存活敌阵精灵；配 `true_damage` 的 `split` 在带无法行动的目标间均摊）/
    `next_attr_ally`（己阵下 1 位同属性存活友军：未出手优先、速度降序）/ `actor`（ctx.actor）/
    `enemy_front_each_row` / `targets`（本次出手全部目标）/ `target_row_top_atk`（目标横排双攻最大值最高者）/ `lowest_power_enemy`（敌阵战力最低者）/ `next_enemy`（敌阵未出手里速度最高者；
    全出手过则取最快敌）/ `enemy_same_row_top_atk`（敌阵同横排双攻最大值最高者）/ `enemy_top_eff`（敌阵当前有效生命最高的 `n` 位，用作随机目标的确定性代理）/ `enemy_team` / `enemy_soulmaster` / `ally_same_row_or_col`
      （与自身同横排或同纵列的友军）/ `team_named`（`names` 子串匹配己阵存活友军）/ `ally_named`（同上，单指代用）/
      `ally_named_any`（含已阵亡的己阵精灵）/ `front_ally_each_row`（己阵各横排站位最前的存活友军）/ `front_tag_without_flag`（己阵带 `tag` 且未持有 `flag` 的精灵中站位最前者）/ `front_each_row_team`（己阵各横排首位：己方每行最右格、
    敌方每行最左格）/ `front_each_row_foes`（敌阵各横排首位）/ `targets_last`（本次出手目标中站位最靠后的 `n` 位）/ `last4_balance_ally`。
