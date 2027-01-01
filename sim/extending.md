# 扩展模拟引擎与求解器

返回模拟器说明：[README.md](README.md) · 返回模拟器与挑战参考：[simulation-and-challenge.md](../skills/aoqi-guide/references/simulation-and-challenge.md)

## 扩展流程与口径

1. 先读相关代码、模型、关卡、`sim/README.md` 与现有测试，按已有 op/flag 风格做最小扩展。
2. 新规则必须补 `tests/test_sim.py` 回归用例（如模式规则、光环唯一性、存活判定等），并同步 `sim/README.md`。
3. 求解器/确认目标必须按关卡规则结算；万化唯心/精英狩猎按存活数（[龙之力]）打分，不沿用普通关卡的击杀评分。
4. 模拟引擎校准无需用户单独下达“改进”命令：依据服务端战斗日志/技能原文发现引擎或回退偏差时，直接修改 `sim/engine.py`/相关模型/测试/文档并提交推送；但不得借此发送兑换、领取、培养或挑战写请求。关卡可选 `rule.turn_mode`：默认 `all`
   为全部单位每大回合按站位各行动一次（服务端 `csn` 是大回合编号、`pr` 是跨大回合累计主行动序号，`all` 与真实主队列一致）；`cycle` 仅作显式可选的轮转模式（双方每大回合各 1 个主行动单位，额外出手/连携/通灵在该主行动内立即结算，
   `rule.cycle_first_side`（`"A"` 默认或 `"B"`）指定每回合先手），
   回退校准不得按 `pr` 推断 cycle；普通索敌按服务端日志用 `--policy column`（同列最前优先，同列无目标随机）校准，`sim/confirm.py` 与 `sim/solve.py` 均支持 `--policy column`。关卡 `own_initial_vigour` /
     `enemy_initial_vigour`（`{sid: vigour}`）来自日志实际进场气势，优先于星神开局加成；`cycle` 下每个单位首次主行动按初始气势判定普攻/超杀，之后主行动默认超杀；
   引擎 `Battle.action_trace` 记录每次主行动的 `round/side/cell/sid/name/kind`（额外连击/通灵出手不写入主行动序列），供战报回放门禁核对。
5. 求解输出必须带完整养成配置：`solve.py` 输出 `profile`（输入文件哈希）、`battle_seed` 与 `results[].star_gods`（每只上场精灵的星神槽位、等级、已模拟效果）、`results[].astrolabe`（选中星迹、突破状态、概率属性）、`results[].yuanhun`
   （元魂槽位职业、等阶、概率属性）；`confirm.py` 支持 `--astrolabe-file/--yuanhun-file/--effects-file/--battle-seed` 并在汇总结果中给出 `battle_seed` 与每关配置；`replay_gate.py` 与 `confirm.py` 同口径支持 `--flags-file/--astrolabe-file/--yuanhun-file/--effects-file`（`aoqi-lingchuwen.py calibrate` 生成的 `replayGate` 命令自动带全养成档案参数）。
   `--stargod-search`（默认关闭，`--stargod-fixed` 保持原固定配置；星神/星轨/交替联合搜索与候选评估共享 `EvalGuard` 的 `--max-evals`/`--time-limit`/`--prune-assumption-uses`/`--progress-every`，预算或时限耗尽即停并在结果输出 `budgetExhausted`）在固定布阵上局部搜索非万变星神槽位重分配：副本来自 `--stargod-file` 全部 sid（含未上阵精灵）、不可重复分配、万变槽固定、同一精灵普通槽不重复同类星神；结果输出 `stargod_search` /
     `results[].stargod_search` 审计与最终 `star_gods`；`--stargod-max-steps` 默认 6，`--stargod-eval-budget` 默认 800 种不同效果配置。
   只模拟面板外效果，六维属性率随拆卸变化、职业限制/专用背包限制未建模，须按审计逐槽核对；本地可用 `confirm.py --stargod-file ... --stargod-plan-file <solve输出>`（支持 `--stargod-plan-index`）直接按方案重算确认，脚本会校验槽位覆盖/副本唯一/同类约束并输出
     `stages[].stargod_plan` 审计；实际在游戏里重配后仍需重新导出 profile 再跑 `confirm.py` 做最终确认。
   `--astrolabe-search`（默认关闭，`--astrolabe-fixed` 保持原配置）在固定布阵（及其星神方案）上搜索星轨闪耀选择：候选来自新版 `astrolabe.json.candidates`（每条链已点亮资深星迹，链不重复、选择数不超过
     `maxTwinkleCount`），只重算面板外概率属性，替换 `effects.json` 中原 `astrolabe` 来源 chance 并保留元魂等阶/专属 chance/mods，避免重复叠加；`--astrolabe-max-steps` 默认 6、
     `--astrolabe-eval-budget` 默认 800、
   `--astrolabe-top-k` 默认 1；结果输出 `astrolabe_search` / `results[].astrolabe_search` 审计与最终 `astrolabe`；
     `confirm.py --astrolabe-file ... --effects-file ... --astrolabe-plan-file <solve输出>` 可校验方案并重算确认。**同时开启 `--stargod-search` 与 `--astrolabe-search`** 时走交替坐标搜索：每轮先固定当前星轨优化星神、
     再固定当前星神优化星轨，
   直到整轮不再严格提升、达到 `--joint-max-rounds`（默认 2）或 `--joint-eval-budget`（默认 1600 场合计）即停；输出顶层 `joint_search`、`results[].joint_loadout` 与最终双方案，
     `confirm.py` 可同时传 `--stargod-plan-file` 与 `--astrolabe-plan-file` 联合重算并输出双审计。**最终候选多 seed 复评**：`--battle-seeds 1,2,3 --seed-top-k 3`
     对排前最终方案按多 seed 重跑（`--seed-jobs N` 控制多进程并行复评，
   默认 `min(4, 任务数)`，`1` 为顺序；每次复评 seed 在顺序路径执行前计入 `EvalGuard` 预算、并行路径向 worker 传递 `deadline`/`stop_on_assumption`，达到 `--max-evals`/`--time-limit` 后未执行或到点的 seed 标记 `skipped`/`time_limit_exceeded` 并退回预留预算，`seed_sweep.incomplete=true` 并使求解结论返回 `incomplete_seed_sweep`；`sim/confirm.py` 的 `--battle-seeds ... --jobs N` 同样在单进程内并行各 seed，输出 `seed_jobs` 与每关 `seed_sweep` 的
     `clearedCount/winCount/clearedAll/surviveMin/surviveBySeed/results`；fork 进程池通过 initializer 每个 worker 只传一次共享上下文（`solve.py` 含
     `rules/stage/enemy/policy/max_rounds/星神与星轨搜索空间/候选方案`，
   `confirm.py` 含 `rules/panels/flags/max_rounds/policy` 与各关 `stage/lineup/stargods/effects`），任务列表只携带候选索引或关卡 sid 与 seed，顺序与非 fork 路径仍在任务内传完整参数），`results[].seed_sweep` 记录每个
     seed 摘要与 `aggregate`（胜场/无假设场次 `cleanCount`/占位假设次数 `assumptionCount`/均分/最低分/平均伤害/稳健键），按 `winCount > cleanCount > -assumptionCount > scoreMin > scoreMean > damageMean > -heartMean` 排序；
   单结果或多种子复评只要占位模型实际出手（`model_assumption_uses` 非空）即判 `solution_found=false`、`verdict="incomplete_model"`，不再算 solved；全部复评 seed 同时满足胜利与存活门槛且无占位模型出手才判 `solved`，部分 seed 达标或仅获胜但存活不足会在 `verdict_note` 明确标注；`solve.py` 的存活门槛与 `confirm.py` 对齐：默认取关卡 `rule.pass_survive_num`
     （累计[龙之力]类关卡单关求解也按该累计门槛判定，不会把单关获胜直接判 solved），可用 `--threshold N` 覆盖、`0` 只看胜负，输出 `survive_threshold`/`threshold_source`。
   元魂等阶/专属 jobId/jobLevel 绑定账号与精灵，当前保持固定输入（结果中 `yuanhunSearch.mode=fixed`），不宣称跨系统联合全局最优；星轨/星神的非概率文本、六维属性变化与未点亮星迹写入审计、不臆造。
6. 防重复计算口径：`--panel-file` 的实际六维是唯一属性来源（已包含等级、天赋、星神、星轮、源兽、元魂、专精、装备的属性加成），任何代码不得再叠加子系统属性；面板之外只接入有明确来源的效果：`sim/stargod.py` 按官方等级表接入开局气势（气吞山河/气贯星河 8 级 +80，按神攻 150、其余 100 判定第 1
   回合超杀）与概率属性（暴击/防暴/命中/闪避/破击/格挡）；敌方只采用 `enemy_panel` 与战斗日志推断出的有效属性并输出 `enemy_build` 审计（采用字段、来源、样本数与 `unmodeled` 缺口），
   不按官方推荐/满配假设生成星神+星轨+元魂，也不按三系统属性率补齐未采集面板；`--astrolabe-file` / `--yuanhun-file` 结合官方 `astrolabeconfig.json` / `petbadgeconfig.json` 解析选中星迹与元魂等阶（`jobLevel`）里的暴击/防暴/命中/闪避/破击/
     格挡，汇总到 `effects.json.chance` 并挂到单位，模拟时按 `--battle-seed` 固定种子掷骰（默认 1；
   暴击/防暴、闪避/命中、格挡/破击差额截断 [0,1]；同种子可复现；显式暴击蓄力必暴不受防暴率抵扣；结果记录 `seed`/`chance_rolls`）；`--effects-file` 另外导出已激活元魂专属的伤害/减伤（只进 mods，跳过速度/攻防/生命/生命率等属性行、未激活不导出、重复去重）；星神命中/闪避属性按灵初规则派生 `抵抗之力`/`强化之力` 并写入单位 flags，星轨/元魂属性行中的 `抵抗之力+N`/`强化之力+N` 由 `extract_flag_points()` 提取到 `astrolabe.json.flags`/`yuanhun.json.flags` 并经 `effects.json.flags` 汇总（与 `own_flags` 取最大，用于 `unless_flag`/`flag_cost`）；特殊触发文本、
     天煞孤星及无精确数值的星神（如诛敌不息）保留配置/审计记录但不臆造。
7. 契约兽（`contract_uids`）是正常上阵单位，可选中、进入常规主行动队列、不随拥有者额外出手；随主人阵亡后，`revive_flat` / `revive_from_src` / `top_hp_dead_ally` / 治疗复活选择 / `pending_revives` 均不选中，常规复活只作用于真实友军；新增复活类 op 时必须保持该过滤。
8. 占位假设诊断字段：`assumption_uses` 每项含 `round/side/cell/modelSid/name/kind/mainTurn/alreadyActedThisRound/assumptions`；`Battle(stop_on_assumption=True)` 首次记录后中止该场（`stopped_on_assumption=True`），`solve.py --prune-assumption-uses` 把该场按剪枝处理，`Evaluator`/`PoolEvaluator` 共享 `EvalGuard` 的 `--max-evals`/`--time-limit`/`--progress-every` 预算、时限与进度。
9. 旧式变身模板 `sim/models/713.json`（小天）旧版图鉴无倍率数值，按仓库内旧式精灵统一标准单体普攻 1.0 / 超杀 2.0 建模且不声明 `model_assumptions`；现有战报只记录到变身来源 `200713`/`100713`、无 713 实际出手伤害样本，H5 配置也只有效果描述无倍率字段，故 1.0/2.0 尚无官方数值或战报样本可进一步核验；其 `transform_only: true` 不可直接上阵。
10. 关卡可带 `own_contracts: [{owner, contract}]`：`solve.py` 无显式 `--summon-pair` 时自动采用关卡单配对（多配对需显式指定覆盖），`confirm.py` 与 `replay_gate.py` 校验同时上阵、站位自由，可选配对允许召唤师单独上阵；`aoqi-lingchuwen.py calibrate` 从战报己方实例 id 与拥有清单推导生效配对写入校准关卡（`ownContractsSource=battleLog+owned`）。
11. `solve.py --gate-search`（默认关闭）：布阵搜索按 `--battle-seeds`（缺省仅 `--battle-seed`）基础门禁与 `--gate-mults`（默认 1.5,2.0）敌方双攻敏感性联合打分，结果输出 `gate`/`enemy_attack_sensitivity`/`sensitivity_safe`，`seed_sweep` 由搜索时各基础 seed 行汇总而不重复模拟；`solution_verdict` 增加 `sensitivity_risk`/`incomplete_sensitivity` 阻断并与 confirm 敏感性门禁对齐。当前只支持固定星神/星轨/百变阵配置（百变阵用 `--affix` 固定），不能与 `--stargod-search`/`--astrolabe-search`/`--affix-search` 同用。
12. 改完运行 `make check`（lint、compile、js-check、data-check、hygiene、test 全过）再提交；提交信息用 `feat(sim): ...`、`fix(sim): ...` 等简短说明。
13. `7897 诸神禁忌·修伯里斯` 扩展口径（2026-12-31 正式服 `config/battleconfig.aqz` 词条）：`_pick_targets` 新增 `mode: "row_last"`（目标横排最后一位）；新 op `taboo_field` / `holy_avatar_mark` / `inspire`；新触发事件 `any_transmigrate`（双方任一通灵师通灵后对全体存活单位触发，`_trans_counts[round]` 记录本大回合累计通灵次数，条件 `any_transmigrate_round_eq/gte`）、`after_attacked`（攻击实际命中且未免疫/未闪避并造成受击后，存活时触发；2027-01-01 第1阵战报校准）；新条件 `crit`（`_hit` 的 `after_hit` 上下文新增 `crit` 布尔）。[禁忌领域] 的灵盾/治疗扭转覆盖目标型 op 与延迟治疗结算，`_transmigrate_ctx` 期间跳过；毁灭伤害转移覆盖 `true_damage`、焚烬/天道封魔直伤与[圣像附身]自身毁灭伤害，并以 `taboo_accum` 累计魂/值，`_round_end` 调用 `_taboo_check_removal` 达到 16 魂或 1600 万值移除；重复释放叠加回合数不清累计。[圣像附身] 在 `_take_turn` 的眩晕检查后、选技能前结算，消耗一次附身直接返回不执行原技能；`_do_holy_avatar_turn` 按目标侧计数第1/2/3次强化，自身毁灭伤害走 `_taboo_true_damage_target`，并实现领域延长；`resist_cost` 由 op 提供（480）。`next_round_heal` 新增 `base: true` 按目标基础生命上限恢复。领域来源时代过滤：`unit_era`/`era_at_least_lingchu`（模型显式 `era` → `docs/data/spirits` 图鉴 `era` → 名称 `[时代]` 前缀）在 `_taboo_redirect_targets`、`_taboo_true_damage_target`、`_gain_soul` 中校验来源单位，非灵初及以上来源的灵盾/治疗/毁灭伤害/通灵之魂不扭转；7897 显式 `era: 灵初`，2027-01-01 第1阵实战进场 maxHp=2,958,479（面板 2,908,479 + 英雄技 50,000），未观测到新时代同阵生命乘区，已移除按 317791 外推的 `stat_mul_ally_named` 模板；模型不含 `model_assumptions`。另补充 `hemi_field`/`骸笔成界` 吞噬（6764 龙尊权能分支、初始100%生命灵盾、受击减伤40%上限及敌方攻击实际命中口径）以及 `round_end_dead` 下爱心[爱心泉涌]阵亡后仍触发的3回合复活口径。相关模型口径见 `sim/README.md` 模型边界补充说明。

## 开场动作与确认门禁补充

- 服务端 `fr[].rl` 中**首条主行动之前**的 `orrt=2` / `si=None` 动作由 `sim/log_events.py` 解析（中段 `orrt=2` 是通灵/连携/额外行动，不能当开场动作）：`tn.rl` 的 `cf/cr` 变化记为 `transforms`，其余事件列入 `unknown` 仅作诊断；`opening_model_gaps()` 仅在变身目标 race 缺模型或来源技能未声明 `op=transform` 时转成 `model_gaps`。
- `sim/replay_gate.py` 将开场缺口写入 `checks.openingActions` 并计入 `ok`；`confirm.py` 对带 `calibratedFrom` 的关卡要求 `--replay-file` 且回放 `ok=true`、`battleLog` 与校准来源一致，并运行 `enemy_attack_sensitivity`（1.5x/2.0x 敌方双攻）复测。
- `confirm.py` 的 `verdict` 在 `rule_gaps` 之外新增 `model_gaps`/回放未通过/未完成 seed/未完成敏感性/`incomplete_panels` 分支（面板缺口且过门槛时），退出码仍为 `0/3/2/1`；候选池允许并应包含背包+仓库全部拥有精灵（仓库条目带 `warehouse` 标注并参与搜索）；`validate_lineup` 与 `valid_summon_pairs()` 仍只允许实际背包 `pack_sids` 精灵上阵，仓库精灵需先取回背包并重扫。`Battle(..., deadline=...)` 在回合/主行动边界中止超时场次并标记 `deadline_exceeded`，solve/confirm 上层把中止场次记为 `skipped`/`time_limit_exceeded` 并退回预算；`prepare --policy` 同时透传 solve/confirm 并写入缓存键。
- 引擎 `op=transform` 替换目标 `sid` 模型（技能/属性）并保留原六维与生命，变身期间暂挂原形态入场被动 `self` 增减伤、还原时恢复，持续 1 次出手后还原（`after_act` 变身在本次出手结束不还原，下一次完整出手结束再还原），支持 `unless_flag`/`flag_cost`；`transform_only: true` 的模板模型禁止直接上阵；`op=copy_buffs` 复制目标正面 `mod`（`dealt>0` / `taken<0`）给自身，不改动目标，flag 类资源需在模型 notes 说明未建模。
- 模型 `model_assumptions` 声明占位/近似项；`engine.Battle.score()` 输出非空 `model_assumption_uses`；`confirm.py` 汇总上阵与 `transform` 可达模型的假设，并在占位模型实际出手时写入 `model_assumption_uses` 与 `model_gaps`（`model_assumption_exercised`）阻断 `confirmed`；`solve.py` 的 `search_key` 优先无假设方案，`seed_sweep` 输出 `assumptionBySeed`/`assumptionCount`；`aoqi-lingchuwen.py prepare` 透出 `seedSweep`/`cleanCount`/`assumptionCount`/`verdictNote`/`modelAssumptionUses`，默认多种子复评 `--battle-seeds 1,2,3`，全部候选因占位模型无法确认时返回 `incomplete_model` 错误。

- 进场灵盾与生命补给口径：关卡 `own_initial_shield`/`enemy_initial_shield` 在 `battle_start` 全部结算后按 sid 覆盖开局 `shield`（服务端 `shp` 观测值，`replay_gate.py` 同步校验）；`heal` 的 `base: true` 按被治疗者 `base_life` 计算，`shield_src` 的 `base: true` 按效果来源 `base_life` 计算；[连携储备] 在拥有者出手结束后转化为 `used["_links"]`，需下一次己阵精灵出手才触发[连携]额外出手。

- 百变阵加成：`sim/affix.py` 提供官方 0..9 号阵法属性表与 `affix_info()`，`Battle` 读取 `stage.own_affix` 只改 A 侧六维/概率/flag；`solve.py` 的 `--affix-search` 对前 `--affix-top-k` 个候选在全部 `--battle-seeds`（未指定时用 `--battle-seed`）上逐号模拟，按跨 seed 稳健键选择并写入结果 `affix`/`ownAffix`/`affix_search`，`confirm.py --affix` 覆盖关卡加成并回显；`prepare` 默认自动选择并透传到确认与写阵 `nextSteps`。
