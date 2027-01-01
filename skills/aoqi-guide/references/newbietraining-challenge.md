# 逐梦之途挑战参考

返回主文档：[SKILL.md](../SKILL.md)

模拟器与挑战总览：[simulation-and-challenge.md](simulation-and-challenge.md)

## 逐梦之途挑战失败后的本地模拟回退

- `scripts/aoqi-newbietraining.py --op set-formation` 写前校验九宫格 9 槽最多 7 个有效位（服务端只接收 7 只），8/9 人阵直接报错停止，不得发送写请求；除 `--hero-skill`/`--psychics-skill`/`--affix` 外支持 `--transform-target <精灵实例id>`：写入当前赋能技的 `tsd` 目标（`<赋能技id>&<实例id>:0`）并校验回读目标；省略时保持当前 `transformSkillToString()` 不变。

### 直接单次挑战与后台回退

- 直接单次实战（`--op challenge` / `challenge-boss` / `try-use-pass --apply`）响应 `br.win != 0` 时，`scripts/aoqi-newbietraining.py` 自动执行回退准备：按挑战前
  `before` 状态（`curm/curn/ps`）与 `newbietraining-stages.json` 生成 `stopContext`（含 `levelIndex/enemyTeamId/stageId`），把失败场次 `br` 落盘到仓库外（
  `--battle-log-dir` 或输出文件同级 `<stem>-battlelogs/`），
  在同一只读会话查询敌方队伍 JSON，并把临时结果写入仓库外后调用 `scripts/aoqi-newbietraining-fallback.py`；`--fallback-mode background|sync|none` 控制回退方式：默认 `background` 用独立会话后台启动回退并写
    `<fallbackOut>.log`，失败结果与战报落盘后立即退出（`fallback.status=running/pid/logPath`），不再被外层超时拖住；`sync` 保留旧同步阻塞，`none` 跳过；
  全程向 stderr 输出 `[progress +Xs]`。结果 JSON 写 `battleLost=true`、`stopReason=battle-lost`、`stopContext`、`battleLogPath`、`enemyTeamPath`、`steps` 与 `fallback`（状态/输出路径/`sim`）。
    回退只读本地数据，本身不发送新的挑战请求；但回退完成不是流程终点：按主 SKILL「挑战失败不得停止」，必须立即用背包+仓库全量拥有候选池（`bag=pack` 与 `bag=vip` 合并，仓库条目标注“仓库，需取回”；禁止只算背包；普通池排除 `summonerId>0` 契约兽，但存在合法契约配对时必须用 `--summon-pair 召唤师sid:契约兽sid` 把契约兽补入并求 7 位阵，禁止只出 6 人阵）在仓库外求解、运行多 seed `sim/confirm.py` 确认；命中仓库精灵先用 `scripts/aoqi-pet-move.py` 取回背包并重扫，再把 sid 映射为背包实例 id 并 `set-formation`
    回读校验后再次发起挑战；再次失败继续同一流程，直到通关；缺模型时必须按官方技能原文逐只整段补充建模、补测试并导出 `modeled-sids.json` 后重新求解，缺面板时补齐/刷新面板，均不得作为停止理由；
  只有本地无解、掉线、停服、凭据失效或用户明确打断等硬阻塞才停止；本地无解必须由 `sim/solve.py` 输出 `verdict=no_solution_found` 的完整模拟证明并通过 `stop-check --no-solution-proof` 校验，单纯换阵全败或官方无攻略不算。不得停在“已进入本地模拟”，不得等待用户再次下达“继续挑战”。
- `scripts/aoqi-newbietraining.py auto-challenge --battle-log-dir <仓库外目录>` 会把每场实战回包中的服务端 `br` 落盘为逐回合日志（`battle-<seq>-<bi>.json`，保留 `raw`
  与回合摘要；活动 `br.fr` 为分段列表时合并各段 `rl` 计算回合）。战斗失败步骤在结果中记录 `battleLogPath` / `battleLogSummary`，停止时在 `stopContext` 记录
  `mapId/nodeId/nodeName/levelIndex/levelType/typeParams/enemyTeamId/stageId`。
### 回退脚本与关卡校准

- 直接单次挑战失败（`br.win != 0`）或启发式候选全部失败（`stopReason=battle-lost`）后必须运行 `scripts/aoqi-newbietraining-fallback.py`，它只读本地结果/敌队/日志，不连接游戏：

  ```bash
  python3 scripts/aoqi-newbietraining-fallback.py \
      --result ../aoqi-newbietraining.json \
      --enemy-team ../aoqi-enemy-team-m6n45l3.json \
      --out ../aoqi-newbietraining-fallback.json
  ```

  - 优先读取已有 `sim/stages/<stageId>.json`，并用服务端日志校准敌方生命、双方初始气势（`enemy_initial_vigour` / `own_initial_vigour`）与进场灵盾（队伍快照 `cts[].shp` → `enemy_initial_shield` / `own_initial_shield`）并删除旧的 `enemy_stargod_mode`
    字段（不覆盖日志未观测的攻防字段；同一校准差异只追加一次 `calibrationDiffs`）；校准同时按战斗日志伤害反推 `enemy_panel.pa/pd/ma/md`（每单位至少 3 条非致死有效命中取中位数，2 条时仅当两者相差 ≤35% 取均值；按属性克制/暴击/格挡修正——日志 `isbl` 为格挡标记、本次伤害减半，护盾吸收看 `att_shps`/`shp`，不混作格挡——并扣除攻击方 `battle_start` 无条件 `mod_dealt self/team` 增伤，排除免疫/未命中/非正样本），敌方击杀己方的致死伤害仅反推攻击力下界写入 `enemy_panel.min_pa/min_ma`（`lowerBound=true`，字段审计记录 `attackerDealtBonus`/`attackerBonusSources`），写入
    `enemy_inference` 审计与 `calibrationDiffs`；同时解析 `orrt=2`/`si=None` 进场前动作写入 `opening` 与 `model_gaps`；
    未达到样本门槛的字段保留模型基础值并列入 `unmodeled`；旧关卡里的 `rule.turn_mode="cycle"`/`rule.cycle_first_side` 会改回 `turn_mode="all"` 并移除 `cycle_first_side`，随后合并官方关卡规则；敌方生命校准后还会按引擎
      `battle_start` 实际 `max_hp` 反推 `enemy_panel.life`：服务端 `br` 的 `maxHp` 已含英雄技光环（如 +50000）与模型自带生命倍率，脚本通过探测引擎对该单位 `panel.life` 的线性响应求真正前面板值，
    避免把战后 `maxHp` 直接写入面板导致光环/倍率重复叠加；
  - 本地关卡缺失时，用敌方队伍 `pose` 生成仓库外 `<stageId>.stage.json` 草稿：站位按 `cell = slot - 1`，敌方生命取服务端 `br.or.team[1]...cts[].maxHp`，初始气势按日志双方 `cts[].vigour` 写入 `own_initial_vigour` /
    `enemy_initial_vigour`（敌方 `vigour >= 100` 或 `vigour < 100` 但日志首次动作超杀时写入 `[回气储备]=1`），缺少敌方队伍 JSON 时从服务端战报 `or.team[1]` 快照恢复站位；
    敌方模型优先按 `raceId` 同名模型文件解析、关卡条目写入 `raceId`，模型声明 `contract_owner_raceId` 且日志出现伴随单位时写入 `enemy_contracts`，写入 `rule.turn_mode="all"`（旧草稿里的 `cycle`/`cycle_first_side`
      在保存前改回并移除）；草稿生成后同样按战斗日志伤害反推敌方攻防面板并写入 `enemy_inference`，不写 `enemy_stargod_mode`；
    并按 `mapId/nodeId/levelIndex` 从 `scripts/data/newbietraining-stages.json` 的官方 `LEVEL_CONFIG.rule` 写入 `rule.text`/`rule.officialRule`：
      `需N个大回合（内）击杀所有敌人或胜利` 转 `rule.win_condition` 与 `rule.round_start_winner={"side":"B","round":N+1}`，`击杀所有敌人即可获胜` 转 `eliminate_all`，职业强化仅有明确
      `%/倍` 数值时写入 `rule.role_stat_buffs`，
    `我方/敌方打出无法行动效果时，秒杀对手` 写入 `rule.stun_kill_sides`，`己阵生效X通灵技时，全阵双攻+N万，双防+M万` 解析为 `rule.soul_skills_sids` 与按属性字典 `rule.stats_add`（引擎在 `battle_start` 后对满足通灵师条件的己阵生效），
      其余未建模条款（如“神平衡职业双攻和双防大幅提升”无倍率）全部写入 `rule.unmodeled_effects`，同行复合条款逐段审计；
      回退求解默认传 `--policy column`，`--summon-pair 召唤师模型sid:契约兽模型sid` 可透传 `sim/solve.py` 并自动把普通位上阵数 +1（用于 7 位契约阵）；
    其余规则字段不臆造并在 `calibrationDiffs` 记录来源；
  - 敌方模型、候选池、实际面板齐全时调用 `sim/solve.py --stage-file <stage.json> ...` 做本地布阵求解并将命令行/日志写入结果；缺模型或账号模拟输入时返回码 3 且 `sim.status=blocked-missing-data`，列出 `missingModels` /
    `missingLocalInputs`，不执行求解；该返回码只是“待补齐数据”的中间状态，不是停止条件：缺模型时按主 SKILL 从官方技能原文整段补充模型、补测试并 `scripts/export_modeled.py`，缺实际面板时刷新面板，
    然后重新求解并继续挑战；
  - 官方规则存在 `rule.unmodeled_effects`（如节点38“神平衡职业双攻和双防大幅提升”只有文字没有倍率）时，回退不执行求解，返回码 3 且 `sim.status="blocked-unmodeled-rule"`、`ruleUnmodeledEffects` 列出未建模条款；`sim/solve.py`
    对这类关卡返回 `incomplete_rule_model` 而不是 `no_solution_found`，`sim/confirm.py` 列入 `rule_gaps` 且不得给出 `confirmed`。
    必须先补齐规则数值/引擎建模（`rule.role_stat_buffs` 等）再求解，不能臆造倍率或把不完整模拟当成无解。
  - `--no-solve` 只生成/校准关卡；`--stage-file` 同样可用于 `sim/solve.py` 与 `sim/confirm.py`，允许直接验证仓库外草稿，不把草稿写回仓库。
### 同阵刷关与官方通用攻略

- **同阵刷关默认至少 10 次**：直接单次 `challenge` / `challenge-boss` / `try-use-pass --apply` 与本文件涉及的 `auto-challenge`、`scripts/aoqi-newbietraining-loop.py` 对同一小关同一阵容的已结算战败默认连续刷关 10 次（
  `--same-lineup-tries`，默认 10）：每次失败继续原阵再战并输出 `battle-retry` /
  `[progress +Xs]` 进度，结果 JSON 记录 `battleAttempts`（直接挑战）或 `battle-retry` 步骤（auto-challenge / 闭环）与 `sameLineupTries`；
  中途获胜立即停止，刷满 10 次仍失败才切换下一候选阵、进入失败回退/校准换阵或判定 `battle-lost`。回包无 `br` 的未结算重试仍由 `--battle-retry-limit` 单独控制，不混入同阵刷关次数。闭环刷满后必须先读官方通用挑战攻略（见下条），只有无可用官方攻略时才进入本地校准/求解。
- **官方通用挑战攻略读取（`normalchallengestrategies` / XT `1036_1`）**：`scripts/aoqi-challenge-strategies.py` 包装只读 `1036_1 {id: teamId}`（`scripts/aoqi-newbietraining.py --op strategy`
  同一入口；参数 `--team-id` 或 `--map-id --node --level-index` 从关卡 `typeParams` 解析，结果只写仓库外）。
  `ofl.ps` 的 9 段数字是槽位到 `ofl.cl` 中 `id`（1 基）的映射而不是 raceId；解析时按 `ps[i] -> cl[id]` 取 `r/s/n`。拥有判定按 `docs/data/pet-evo-config.json` 的
    `requiredRaces` 构造无向进化链族并与背包+仓库快照比对（同官方 `PetDataService.getPetRelatives` 口径）；官方 `ofl.cl` 槽位按族判断已拥有后，若精确 raceId 有背包/仓库实例则映射为账号实例 id（优先背包，
    仓库实例加入 `moveToPack` 由闭环先 `sendPet2Package` 取回再写阵）；
  所有槽位可映射时输出 `accountFormation.ps`（9 槽实例 id 串）供闭环写阵直接挑战，不先走本地校准。缺失精灵按 `evoType` 与逐梦之途当前状态判断：`evoType=1/3`（直接新获得/新获得或进化）须对应 `PetOpen`
    节点已通过且当前地图 `curpo=true`、`curpg!=true`、且账号未拥有目标或沿 `requiredRaces` 有向边可达的后继进化形态，才输出 `directClaimAvailable=true`、`directClaimSources`（含
    `1022_1 {pi:-1, ri, evi, ch:0}` 模板与 `scripts/aoqi-pet-evo.py --ri <raceId> --pi -1` 提示）和节点信息，
  闭环以 `strategy-missing-pet-direct-claimable` 停下提示用户确认领取，不代发领取写请求；`curpo=false` 表示节点已通过但通关奖励 `1034_2_20` 未领，只提示先 `pass-reward`；`curpg=true` 或已拥有后继形态时不可再声称可直接新获得；非当前地图缺
    `curpo/curpg` 记 `needs_verification`，不得把该缺精灵当“不可获得/无解”阻塞。
    完整只读汇总走 `scripts/aoqi-newbietraining.py --op claimable` 的 `claimablePets`（`directClaimablePets` 仅列 `direct_claim_available`）；
  `evoType=2` 缺前置时 `directClaimAvailable=false` 并写明前置进化路线。`1036_5/6/7` 写命令（上传模式/点赞/复制阵容）未包装，禁止发送。
### 战报日志捕获

- 挑战响应中的服务端战斗日志可在 `apply` 追加 `--battle-log-out <仓库外 JSON>` 捕获：从 XT 响应 `params.br`（或 service 请求参数中的 `br`）提取原始战斗结果，写入 `raw` 原始对象及
  `battleId/winnerRaw/isWin/roundCount/rounds/dropsRaw/expRaw` 摘要；未找到 `br` 时在 `battleLogError` 记录原因且不改写发送成功状态。日志文件必须仓库外且拒绝覆盖已有文件；
  service 响应若只返回序列化对象且请求参数不含 `br`，需另设捕获层，脚本不擅自增加全局 socket 拦截。


## 挑战失败单命令闭环与战报回放门禁

### 回放门禁

- **回放门禁** `sim/replay_gate.py`：每次实战失败并完成关卡校准后、重新求解/写阵/再次开战前必须运行，核对四类事实：①双方初始气势与日志 `cts[].vigour` 一致（`own_initial_vigour` 必须显式匹配，同格 owner+伴随单位按 `raceId` 匹配，敌方 `<100` 须显式或带
  `回气储备`）；②契约复生：模型带 `revives` 且由 `grant_revive` 指向某契约 `sid` 时，该契约精灵必须在本阵；
  ③进场 `maxHp` 与进场灵盾：用引擎 `Battle` 执行 `_assign_dragon_lord_authority` + `battle_start`（并按关卡 `own_initial_shield` / `enemy_initial_shield` 覆盖开局护盾）后分别与日志 `maxHp`、`shp` 比较（默认相对容差 2%）；④结果与主行动序列：在给定 seed 中至少一个 seed 复现真实胜负且前 `min(3, 实际主行动数)` 个主行动（阵营/
    站位/普攻或超杀）一致；服务端 `rl` 带 `seqa/seqb` 时按余队列还原固定循环队列（排除额外出手/伴随单位/多段重复），无余队列旧日志回退每方每 `pr` 首个动作。
  退出码 `0` 通过、`2` 不一致、`1` 输入错误；输出 `schema=aoqi-replay-gate/1`（含 `stage`、`battleLog`、`battleLogSha256`、`battleId` 与各项 checks），结果写仓库外；`confirm.py` 加载 `--replay-file` 时强校验 schema、六项必需 checks、`outcomeReplay.matchedSeeds/actualWinner`、battleId、战报原文存在与 sha256，以及 `calibratedFrom.fightFile/fightFileSha256` 一致，任一缺失或不符都阻断 `confirmed`。门禁不一致时不得盲打；若己方 `maxHp` 不一致应先用 `aoqi-refresh.py --need panels --panel-sids ...` 刷新对应面板再复跑（刷新成功会同步 `aoqi-sim-profile/panels.json` 与 `meta.json`），仍不一致或气势/契约/
    行动序列异常则修模型/关卡。
### 单命令闭环

- **单命令闭环** `scripts/aoqi-newbietraining-loop.py`（账号挑战命令，只在用户明确要求继续挑战时运行；纯项目改进轮不得执行）：在同一 `AQLibClient` 浏览器会话内循环执行「发起挑战 → 战败落盘日志/敌队 →
  优先只读读取官方攻略 `1036_1`（完整阵容映射实例并写阵继续挑战；缺可直接新获得精灵则停下提示用户确认领取）→ 无可用攻略时同步运行 `aoqi-newbietraining-fallback.py --no-solve` 校准关卡 →
  `sim/replay_gate.py` 门禁（己方进场生命不符时定点刷新面板）→ `sim/solve.py` 求解（stage/
  pool/panel/profile/模型未变时命中仓库外 `solve-cache.json` 复用）→ 依序刷新候选面板并用 `sim/confirm.py --battle-seeds ... --jobs ...` 多 seed 并行确认 → 模型名映射背包实例 id → `set-formation` 写阵回读 → 立刻再次挑战」，
  直到通关或硬阻塞。同一小关同一阵容已结算战败默认连续刷关 10 次（`--same-lineup-tries`，中途获胜即停），刷满仍败才落盘日志并优先读取官方攻略，再进入校准换阵；官方攻略结果写入 `strategy-attempt<N>.json` 与 `loop-state.json` 的 `officialStrategy`；传
    `--summon-pair 召唤师实例id:契约兽实例id` 时按快照配对解析玩家版模型 sid、总上阵数为有效 `--slots+1`（默认 7），solve/confirm 同步强制 `cell1`=召唤师、`cell2`=契约兽并纳入求解缓存键。
  每步向 stderr 输出 `[progress +Xs]` 并原子更新仓库外 `loop-state.json` 检查点（步骤、耗时、stopReason）；默认 `--max-attempts 0` 不限制次数，可用 `--max-attempts` / `--max-duration-sec` 做短批次。只有本地无解（
    `no-solution-found`）、回放门禁/确认失败（`replay-gate-failed`/`confirm-failed`）、缺数据/面板刷新失败、掉线/停服/凭据失效或用户中断（`user-interrupt`）等硬阻塞才停止，
  不得因候选耗尽停下；写阵/挑战需显式 `--user-said` 记录用户原话，且必须传 `--hero-skill/--psychics-skill/--affix` 防止换阵清空配置；`--summon-pair 召唤师实例id:契约兽实例id`（如 `OWNER_PET_ID:CONTRACT_PET_ID`）校验快照
    `summonerId/summonedId` 双向一致并解析玩家版模型 sid，自动按有效 `--slots+1`（默认 7）传 `--summon-pair` 给 solve/confirm、按配对映射背包实例并在写阵前调用契约校验，
  纳入求解缓存键。示例：
  ```bash
  python3 scripts/aoqi-newbietraining-loop.py --user-said "继续挑战" \
      --stage-file ../m6n46l3-calibrated.stage.json \
      --hero-skill 306718 --psychics-skill 806471 --affix 4 \
      --summon-pair OWNER_PET_ID:CONTRACT_PET_ID \
      --confirm-seeds 1,2,3,4,5,6,7,8,9,10,42,60 --confirm-jobs 4 \
      --max-duration-sec 600 --cdp http://127.0.0.1:9333
  ```
  状态、战报日志、校准关卡、求解/确认输出与最终结果均写 `--out-dir`（默认仓库上级 `aoqi-challenge-loop/`，拒绝写入仓库）；`--out-dir` 已有 `solve-cache.json` 且输入哈希一致时直接复用求解结果。
