# 关卡文件怎么读

返回 README：[README.md](README.md)

## 关卡文件 `stages/m5boss.json`（第 3 大回合判负规则示例）

- 归属：御神 `70062`、`40120` 来自本关敌队 `pets[御神].buff`，只写 `stages/m5boss.json`；龙尊连续出手与 `[御界次元]` 来自官方精灵技能/天命技，写 `models/319314.json`；敌方首回合 `回气储备` 来自本关敌队起始气势，写 stage 的 `enemy_flags`。
- `stages/m5boss.json` 记录敌阵站位与敌方队伍配置；`rule.round_start_winner = {"side": "B", "round": 3}` 对应 `70062`，`40120` 的固定生命提升折入 `enemy_panel.life`。
- 引擎在每大回合开始检查 `round_start_winner`，也支持顶层同名键；命中即结束战斗并返回该方胜。`Battle.run()` 仅在尚未判定胜负时用全灭或回合耗尽结果补默认值。
- `enemy_panel` 攻防按实战日志承伤反算，未采集字段用模型基础属性补齐；该 stage 只存关卡规则与敌方建模，不存我方布阵与求解结论。

## 关卡文件 `stages/wen1.json`

- `rule`：本关规则「己阵生效灵初诺雅通灵技 → 全属性 +60w」。`soul_skills_sids` 判定己阵通灵师是不是 321610 / 321609；`stats_add` 可为数值（全属性）或按属性字典（如 `{"pa":400000,"ma":400000,"pd":200000,"md":200000}`，只加指定属性）。
- `enemy`：敌阵的格位（0–8 = 上左→下右，`row = cell // 3`，`col = cell % 3`）。
- `enemy_panel` / `own_panel`：截图 / 归一后的面板覆盖（见下）。
- `own_panel_mult`：`{sid: {stat: 倍率}}` 关卡专属己方面板倍率，在 `own_panel` 覆盖后、`battle_start` 团队光环前生效；只写仓库外关卡草稿，不改模型。
- `enemy_panel_mult`：`{sid: {stat: 倍率}}` 敌方外推属性倍率，在 `enemy_panel` 覆盖后生效；`confirm.py` 用它对敌方双攻做 1.5x / 2.0x 敏感性复测，`solve.py --gate-search` 用同一缩放口径参与搜索排序，`enemy_panel.min_pa/min_ma` 下界同样按该倍率缩放。
- `own_contracts`：`[{owner, contract}]`；契约兽进场生命只在条目显式提供 `lifeMult`/`life_mult` 时按该倍率放大，缺省不放大。
- `opening` / `model_gaps`：校准脚本从服务端日志 `orrt=2`（`si=None`）进场前动作解析出的变身与未知事件；变身目标 race 无模型或开局动作未建模时 `replay_gate.py` 返回不一致、`confirm.py` 列入 `model_gaps` 并阻断 `confirmed`。
- `calibratedFrom`：校准关卡来源（含 `fightFile`）；带该字段的关卡运行 `confirm.py` 必须同时传 `--replay-file`，且回放结果 `ok=true` 与来源战报一致才可能 `confirmed`。
- `own_pool`：可供选择的候选；`own_default`：截图里的阵。
- `own_flags` / `enemy_flags`：开局前赋予指定 sid 精灵的初始 flag（列表或 `{flag: 层数}`），用于表示进场前已确定的赋能/形态等状态；`own_initial_vigour` / `enemy_initial_vigour`：`{sid: vigour}`
  服务端日志观测的进场实际气势（优先于星神开局加成）；`rule.turn_mode`：默认 `all`（服务端 `csn` 为大回合编号、`pr` 为跨大回合累计主行动序号，回退校准按默认 all 大回合模拟，不再按 `pr` 推断 cycle）；
  `rule.first_side`（`"A"` 默认或 `"B"`）指定 `all` 模式每轮先手；`cycle` 仅作显式可选的轮转模式（每回合双方各 1 个主行动单位，`rule.cycle_first_side` 为 `"A"` 默认或 `"B"`）；`rule.role_stat_buffs`：按显式配置放大指定职业属性（`roles`/`stats`/`mult`/`add`，可指定 `sides` 或 `side`）；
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

### 全民挑战·温前 3 阵（`stages/wen1..wen3.json`）

- `wen2` 规则为「己阵生效灵初昆吾通灵技 → 全属性 +60w」，`soul_skills_sids=["321902","321903"]`（昆吾两形态）。
- `wen3` 规则为「己阵生效灵初弥娅通灵技 → 全属性 +60w」，`soul_skills_sids=["322148","322149"]`（弥娅两形态），敌方含金玉 `319012`。
- `wen1`–`wen3` 按官方 `ConfigureFormationDefines` 敌队 `ps` 直接写入 `enemy` 格位（`ps` 槽位索引 = 行优先 cell）；`enemy_panel` 未采集时用模型图鉴属性，实战后按服务端战报日志校准。

## 万化唯心挑战模式（`stages/wanhua*.json`）

关卡用 `modes: ["精英狩猎", "心象"]` 开启挑战专属规则；引擎只读这些模式名与关卡里的 `enemy_flags`，不写死任何一关的阵容。

- **精英**：`enemy_flags` 中带 `精英: 1` 的敌方单位；关卡 `enemy_panel` 可按规则覆盖其面板。精英每次出手固定攻击己方各横排首位，合计 `18.0` 倍攻击伤害（按目标数均摊；属性/减伤照常结算），出手后若任一受击目标当前生命低于受击前的 75% 则敌阵[心象] `+2`，否则 `+1`。
- **标记**：`enemy_flags` 中带 `标记: 1` 的敌方单位；其出手后令精英获得 1 次[连携]（每个完整回合最多 1 次，与普通连携共享每回合上限）。
- **非克制受击**：敌方单位受到来自己方的非克制攻击（属性倍率 ≤1.0）后，敌阵[心象] `+1`；克制攻击不增加。
- **心象触发**：累计满 `3` 点消耗 3 点，令敌方各横排首位（每行最左格）获得 `100%` 生命上限灵盾，并令敌方随机 1 只获得[连携]与[回气储备]；随机目标的确定性代理为存活敌方中双攻最高者（同值取 cell 小者）。
- **回合上限**：模式关卡强制在 `3` 大回合后结束（第 4 大回合开始即结束）；存活满 3 大回合或全歼敌阵均判挑战成功（`winner = "A"`）。结果额外返回 `survive_a`（己方存活数，即该场[龙之力]）与 `heart`，连续关卡通关要求累计 `survive_a ≥ 48`。
- **敌方日志推断与面板口径**：敌方不设 `official_max` 满配假设，也不按官方推荐生成星神/星轨/元魂配置。`enemy_panel` 中已采集字段（生命/速度/攻防等）直接生效且不重复叠；回退脚本从服务端战斗日志的敌方 `maxHp` 反推生命前面板值，并按引擎伤害公式
  `raw = max(0, atk - def) * mult + 0.05 * atk`（反推前修正属性克制、暴击 2 倍、格挡 0.5 倍，排除免疫/未命中/非正样本）对同一敌方单位的多条非致死有效命中取中位数，反解 `pa/pd/ma/md` 写入 `enemy_panel`；
  敌方击杀己方的致死伤害属于截断样本，不用于精确反推，仅反解攻击力下界写入 `enemy_panel.min_pa/min_ma`（`enemy_inference` 记录 `method=damage_inversion_lethal_lower_bound`、`lowerBound=true`，引擎将其与模型/面板攻击取较大值）；
  样本不足（少于 3 条且不满足 2 条相近）不写精确字段。反推方法与样本数写入关卡 `enemy_inference`，`solve.py` / `confirm.py` 的 `enemy_build` 审计列出采用字段、`lower_bounds`、来源与 `unmodeled` 缺口（速度、概率属性、无样本攻防等）；概率属性只记录日志命中/暴击/格挡/
    未命中计数供审计，不换算为养成概率，也不补属性率。
- **配置约定**：精英双攻/双防按规则用 `enemy_panel` 覆盖；精英生命采用游戏内面板显示原值，不做事后缩放假设；`标记` 单位先按敌方职业（通灵师/召唤师/幻元师/带转化技者）配置，实际角标以游戏内为准；各敌方模型仍保留各自 `notes` 里的未建模项。`stages/wanhua*.json` 只存关卡敌阵/规则/面板，
  不存我方具体布阵或通关结论。

## 求解与确认入口

- 完整命令、搜索开关（星神槽位/星轨闪耀/联合搜索/多 seed/契约配对）与本地确认门禁见 [模拟器与挑战参考](../skills/aoqi-guide/references/simulation-and-challenge.md)，逐脚本参数见
  [脚本索引](../skills/aoqi-guide/references/scripts-index.md)。
- 候选池来自 `--own/--own-file` 或关卡 `own_pool`，未建模 sid 由 `validate_pool` 拒绝；求解结果 `no_solution_found` 表示当前模型/候选池/搜索下未找到，不等于证明无解。
- `confirm.py` 退出码：`0` 全部关卡确认通过、`3` 通过模拟但仍有面板缺口/规则缺口/模型缺口/回放未通过/攻击敏感性不过的暂定结果、`2` 未过关或未达存活门槛、`1` 输入/校验错误；开战前只接受 `0`。
  汇总输出含 `model_gaps`、`replay_ok`/`replay_issues`、`enemy_attack_sensitivity`（逐关 1.5x / 2.0x 敌方双攻复测）与 `sensitivity_safe`；`verdict` 可为 `confirmed`、`incomplete_rule_model`、`incomplete_model`、`incomplete_replay`、`sensitivity_risk`、`provisional`、`failed`。
  候选池必须纳入 `bag=pack` 与 `bag=vip` 全部拥有精灵（排除契约兽）；仓库精灵标注“仓库，需取回”并参与搜索，命中后在写阵/确认前取回背包并重扫。
- 防重复计算：`--panel-file` 实际六维是唯一属性来源；面板外只接入星神开局气势/概率属性、星轨与元魂概率属性及已激活元魂专属增减伤，未接入项写入审计。
- 挑战候选排行与战报日志字段见 `scripts-index.md` 中 `aoqi-challenge-candidates.py`、`aoqi-challenge.py`。
