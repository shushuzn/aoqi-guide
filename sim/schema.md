# 模拟器模型 schema

返回模拟器说明：[README.md](README.md)

模型枚举：[schema-enums.md](schema-enums.md)

## 模型文件怎么读

`models/<sid>.json` 一只精灵一份，顶层字段：

| 字段 | 说明 |
| --- | --- |
| `sid` / `name` / `attr` / `role` / `power` / `stats` | 图鉴身份与面板（`life/pa/pd/ma/md/speed`） |
| `skills` | **整段技能原文**（`[{cat, name, effect}]`，照 `docs/data/spirits` 原文不改） |
| `normal` / `super` | 普攻 / 超杀：`use`、`mult`、`targets`、`mode`、`bonus_if`、`split_total`、`no_damage`；字段展开见下方「`normal` / `super` 字段说明」。 |
| `no_disadvantage` | 为 `true` 时攻击逆克制属性的目标伤害不减少（按 1.0 倍计） |
| `form_skills` / `transformed_skills` | 变形态（如爆破形态）/ 通灵后的技能 |
| `extra_action_cap` | 每大回合额外出手上限（`[二段连击]` 等给 2） |
| `flag_death_gain` | `{"flag": "..", "name": "..", "per": N}`：阵亡者身上带该 flag 时给阵亡者方存活友军发 N 层 `name`（如[因缘果报]→[因缘之力]，每个持有者只发一次） |
| `dragon_lord` | 可选 `true`：标记该精灵为「龙尊精灵」（[龙尊觉醒]分配[龙尊权能]的候选；不写时引擎按名称含「龙尊」或年费名识别） |
| `triggers` | `on` 触发时点 + `cond` 条件 + `do` 效果列表 |
| `revives` | 复活次数与比例（`[死亡复生·x%]`） |
| `soul` | 通灵师配置：阈值 / 魂上限 / 回魂来源 / 通灵时机（`periodic_rounds` 每 N 个大回合结束周期通灵、`check_on` 指定时机通灵） |
| `notes` | 还没写进模型的部分、默认假设 |
| `model_assumptions` | 可选字符串列表：占位倍率/近似建模假设；`confirm.py` 在上阵或经 `transform` 可达时输出，实际出手即按模型缺口阻断 `confirmed` |
| `transform_only` | 可选 `true`：仅作 `op=transform` 目标模板（如 713 小天），禁止直接上阵 |
| `passive_flags`（引擎派生） | 不写进 JSON；`load_models()` 按官方原文固定条款识别的共享被动标记（`standard_passive` / `primary_negative_immune` / `control_immune` / `non_direct_immune` / `immune_unstoppable` / `dragon_lord_awakening`），详见「模型边界」 |

- `normal` / `super` 字段说明：普攻 / 超杀：`use` 物攻 `pa` 或魔攻 `ma`、`mult` 倍率、`targets` 目标数、`mode`：`row` 同横排 / `col` 同纵列 / `adjacent` 主目标 +
  最近目标 / `front_each_row` 敌阵各横排站位最前的存活精灵 / `lowest_power_enemy` 敌阵战力最低者 / `all` 敌阵全部存活 / `prefer_active` 优先攻击可以行动（无无法行动）的精灵 /
  `highest_power_enemy` 敌阵极限战力（`power`）最高者 / `enemy_last` 敌阵站位最后者（`cell` 最大）；`bonus_if`：`{"cond": {...}, "mult": N}` 超杀满足 `cond`
  时倍率改为 N（如「若自身有[免疫]则强化至 600%」）；`split_total`：把总倍率按实际目标数均摊（如「敌阵所有精灵合计 800%」）；`no_damage`: `true` 为辅助技不造成伤害

- 触发时机 `on`、条件 `cond`、效果 `op` 与目标选择 `who` 的完整枚举见 [模型枚举](schema-enums.md)。

- 引擎原生状态（写在 `flags` 里）：`extra_actions`（额外出手，每大回合受 `extra_action_cap` 限制）、
  `wide_strike`（[广域打击] 目标数 +N，出手后消耗）、`回气储备`（出手前补满气势 → 第 1 回合也能超杀）、
  `连携储备`（下 1 次出手后获得 1 次[连携]）、`form`（变形态）、`超杀封印`（下次出手超杀被改为普攻并消耗 1 层）、`焚烬封魔`（下次攻击倍率降至 100%，攻击后对本次目标结算 原倍率×100% 双攻最大值毁灭伤害）。另有按阵营的 `immune_pool`（因免疫挡下的攻击倍率累计，每满 600% 触发一次
    `immune_pool_full`）。
- [连携]：己阵精灵出手后立刻出手 1 次（每大回合全阵最多合计获得 4 次，由引擎结算）。
- 通灵师：`role` 含「通灵」+ `soul` 配置（阈值/回魂来源）；满魂 → 灵盾（按生命上限比例）+ 立刻额外出手，并清空自身 `heal_decay`；
  `silence_until >= round` 时（[命运渺远]）不通灵。己阵首次死亡 +2 魂由引擎统一结算；该精灵带 `轮回跃境` flag 时改为 +4 并消耗 1 层。
  `soul` 可选字段：`soul_cap` 魂上限；`round_end_if_role_acted: {"roles": [...], "gain": N, "multi_at": 2, "gain_multi": M}` 完整回合结束按当回合出手过一次的对应职业精灵数回魂（≥ `multi_at` 位时取 `gain_multi`
    ）；`periodic_rounds: 3` 每 3 个己阵完整回合结束触发一次通灵并消耗当前全部魂（`threshold` 仅作魂上限）；
    `check_on: ["own_after_act", "round_end"]` 加魂时不立即通灵，改在自身首次出手后 / 己阵完整回合结束检查阈值。`after_transmigrate` 的 `ctx.consumed` 可用于「通灵时按消耗魂数分档」的条件；
      `immune_pool: {"threshold": 500, "soul_gain": 8}` 独立累计己阵因免疫挡下的攻击倍率，每满 `threshold`% 回 `soul_gain` 点通灵之魂（与默认 600% 的 `immune_pool_full` 事件池互不干扰）。
