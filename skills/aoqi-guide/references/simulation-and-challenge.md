# 模拟器与挑战

返回主文档：[SKILL.md](../SKILL.md)

## 精灵建模

1. 一只精灵一份 `sim/models/<sid>.json`，完整读该精灵整段技能原文后手工翻译，禁止自动翻译或只正则抽取片段；不要拆分文件偷工减料。
2. 模型包含 `stats`、`normal`、`super`、`triggers`、`skills` 原文与 `notes`。`notes` 明确写已建模与未建模项（未建模不能默默省略）。
3. 敌方模型同样按关卡原文逐项校准；关卡专属玩法通过 `modes`、`own_flags`/`enemy_flags`、`enemy_panel` 表达，不在引擎里写死某一关阵容。敌方不设满配假设，只采用 `enemy_panel` 已采集字段与战斗日志推断写入的字段（`enemy_inference` 记录生命/攻防反推方法与样本数），
   战报命中/暴击/格挡结果按结果下界写入 `enemy_chance`（`battle_log_outcome_lower_bound`），未观测字段保留模型基础值；未按官方推荐生成星神/星轨/元魂配置，采用字段与 `unmodeled` 缺口在 `enemy_build` 审计。
4. 新增或修改模型后执行：
   ```bash
   python3 scripts/export_modeled.py
   make check
   ```
5. 本地确认必须使用真实关卡完整敌阵、规则与双方模型；禁止用单只测试敌阵冒充确认。

## 扩展引擎与求解器

引擎或求解器扩展流程、求解输出口径、星神/星轨搜索与多 seed 复评见 [扩展模拟引擎与求解器](../../../sim/extending.md)。

## 关键进展输出门禁

- 每次真正的关键节点（资源/进度实质变化、写操作成功或失败、阶段完成、确认方案、明确阻塞/待定）必须立即向用户输出一条 `关键进展：<结果/关键数值变化>（耗时 X.XXs）`，并运行 `python3 scripts/aoqi-compliance-guard.py progress --receipt <仓库外回合回执> --message '<同一句>'` 落账。
- `stop-check` 必须带 `--receipt <回合回执>`；回执缺关键进展记录、格式不含 `关键进展：` 与 `（耗时 X.XXs）`、或规则文件在 begin 后变更，均直接判违规并强制继续。禁止连续调用多条工具而全程不向用户输出进展。

## 拥有精灵全量建模门禁（模拟前必过）

- 账号本地模拟前必须检查**全部已拥有精灵**（`aoqi-owned.json` 的 `pets`，同时包含背包 `pack` 与仓库 `vip`）：每只都必须能解析到模型 sid、存在 `sim/models/<sid>.json` 且模型不含 `model_assumptions` 占位/近似项；不能只检查当前候选池或上阵阵容。
- 图鉴解析兼容：所有脚本统一通过公共模块 `aoqi.lineup.spirits_index` 读取主索引与归一化名称（去空白、全/半角括号、`•`/`・`/`．`/`‧`→`·`），对双形态图鉴名 `本体名(属性)` 按拥有实例 `attr` 回退消歧；官网未归档的 H5 精灵已合并进主索引 `docs/data/spirits-index.json` 及分桶（条目带 `source=h5-extra`），所有脚本统一只读主索引，解析后仍按 sid 进入缺模型/占位检查，不绕过全量建模门禁。每周同步运行 `python3 scripts/aoqi-spirits-weekly-sync.py`（加 `--refresh-h5` 先在线刷新 H5 字典，`--dry-run` 只预览），只并入获取方式有效且不在主索引的新增精灵，自动保留已有 `h5-extra` 的最大 id 作为基线并幂等落盘。
- 检查命令：
  ```bash
  python3 scripts/aoqi-owned-model-gate.py --owned-file ../aoqi-owned.json
  ```
  全部完成 exit 0；存在缺模型 / 无法解析 / 占位模型时**报告完整缺口清单并 exit 2**，提示“拥有精灵未全部建模完成，无法使用本地模拟”。
- `sim/solve.py` 与 `sim/confirm.py` 启动时自动执行同一门禁：账号存在任何未建模拥有精灵时直接 exit 2 中止，不会继续搜索或确认；必须先按官方原文逐只补齐缺失模型，再重新跑门禁通过后才可以 solve/confirm。离线夹具且未提供拥有清单时才跳过该门禁。

## 所有关卡挑战写前强制确认（统一硬门禁）

- **所有关卡挑战入口**（`aoqi-challenge.py apply`、`aoqi-lingchuwen.py fight --apply`、`aoqi-lingchuzhengli.py fight --apply`、`aoqi-seasonpves4.py challenge --apply`、`aoqi-newbietraining.py challenge/challenge-boss/auto-challenge/try-use-pass --apply`、`aoqi-newbietraining-loop.py`、`aoqi-lingchuwen-loop.py`、`aoqi-arena.py fight --apply`、`aoqi-eternalbattlefield.py fight --apply`、`aoqi-longtingxunli.py fight --apply`）都必须提供 `--confirm-file <sim/confirm.py 输出 JSON>`，由 `aoqi.events.local_confirm_gate`（`python3 -m aoqi.events.local_confirm_gate`） 统一校验；包装在连接游戏前校验 `confirmed=true`、`verdict=confirmed`、`policy=column`、`panels_complete/models_complete=true`、`rule_gaps/model_gaps=[]`、`seed_sweep.incomplete=false`、`sensitivity_safe=true`，且 `stages` 中存在 `stage=lingchuzhengli-<阵位>`、`cleared=true` 且 `lineup` 非空。任一项不满足直接 exit 2、零写请求。禁止以“活动 localStage=false/没有现成关卡”为理由直接实战试探；先建本地关卡、规则和缺失模型，再 solve/confirm。

## 本地确认门禁（点击挑战前必做）

按以下顺序执行，任何一步失败都不得点击挑战：

```bash
# 1) 按需刷新已建模候选池与所需面板（养成/换装后先用 --panel-sids 刷新上阵精灵面板，或用 --refresh-panels 全量）
python3 scripts/aoqi-refresh.py --need owned,pool,panels --panel-sids <上阵sid,...> --cdp http://127.0.0.1:9333

# 2) 导出实际六维面板 + 星神 + 星轨 + 元魂等阶 + 非面板效果（仓库外）
python3 scripts/aoqi-sim-profile.py --state ../aoqi-cultivation-state.json \
    --stargod-state ../aoqi-stargod-state.json --raw-pets ../aoqi-raw-pets.json \
    --out-dir ../aoqi-sim-profile

# 3) 单关搜索（可传入实际面板、星神/星轨/元魂等阶与初始 flag；输出写到仓库外）
python3 sim/solve.py --stage wanhua1 --own-file ../aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json --stargod-file ../aoqi-sim-profile/stargods.json \
    --astrolabe-file ../aoqi-sim-profile/astrolabe.json --yuanhun-file ../aoqi-sim-profile/yuanhun.json \
    --effects-file ../aoqi-sim-profile/effects.json --flags-file /tmp/own_flags.json --out /tmp/wanhua1.json
#    大候选池可加 --pool-top 20：按实际面板优先、账号战力次之预筛（契约配对固定保留），
#    单独运行 --pool-top 时仍建议带 --owned-file ../aoqi-owned.json 做契约兽归属校验

# 4) 各关汇总确认（lineups.json 形如 {"wanhua1": [[0, "sid"], ...], ...}）
python3 sim/confirm.py --own-file ../aoqi-own-pool.json \
    --panel-file ../aoqi-own-panels.json --flags-file /tmp/own_flags.json \
    --lineup-file /tmp/lineups.json --out /tmp/confirm.json
#    若 solve 输出带星神/星轨搜索方案：加 --stargod-file ... --stargod-plan-file /tmp/wanhua1.json
#    星轨方案另需 --astrolabe-file ../aoqi-sim-profile/astrolabe.json --effects-file ../aoqi-sim-profile/effects.json --astrolabe-plan-file /tmp/wanhua1.json
#    多 seed 复评可在 solve 加 --battle-seeds 1,2,3 --seed-top-k 3（结果写仓库外）；prepare/confirm 同样支持 --battle-seeds（prepare 默认 1,2,3，结果写仓库外）
```

- `aoqi-own-panels.json` 是 `{sid: {life, pa, pd, ma, md, speed}}` 映射，来自 `aoqi-owned.json` 的 `pets[].panel`，按 sid 合并保留未复刷的旧面板；缺哪些就用
  `aoqi-refresh.py --need panels --panel-sids <sid,...> --cdp ...` 定点补抓，不要默认全量重扫；刷新成功后自动同步 `aoqi-sim-profile/panels.json` 与 `meta.json`，`check_freshness`/`resolve_sim_profile` 会对档案面板缺项或内容不一致判过期并提示 `--need panels --force`。
- `solve.py` 的星神/星轨/交替联合搜索与候选评估共用 `EvalGuard`（`--max-evals/--time-limit/--prune-assumption-uses/--progress-every`），预算耗尽即停并输出 `budgetExhausted`。`confirm.py` 支持 `--max-evals/--time-limit/--progress-every` 约束多 stage/seed 确认任务，超限任务记 `skipped`；seed 未覆盖全部任务时判 `incomplete_seed_sweep`（退出码 3）且输出 `seed_sweep.incomplete`/`evalGuard`。敌方攻击 1.5x/2.0x 敏感性加乘门禁已按用户要求删除：confirm 不再执行该复测，固定输出 `enemy_attack_sensitivity={}`、`sensitivity_safe=true`、`sensitivity_incomplete=false`，顺序复评到点跳过的任务退回预留预算，`Battle(deadline=...)` 在回合/主行动及 `_take_turn` 内连携/额外出手/契约出手循环中止超时场次并按 `skipped`/`time_limit_exceeded` 退回预算；仅面板缺口且过门槛时判 `incomplete_panels` 而非 `sensitivity_risk`；`solve.py` 最终多 seed 复评同样按任务执行检查预算/时限（超时 `skipped` 并退回预算）且 `--prune-assumption-uses` 在复评战斗生效。
- `solve.py --gate-search` 是显式可选的离线稳健性排序工具（按 `--gate-mults`，默认 `1.5,2.0`），confirm 已不再使用该门槛，输出 `gateSearch`/`results[].res.gate`/`enemy_attack_sensitivity`/`sensitivity_safe`，结论对齐 confirm 给出 `sensitivity_risk`/`incomplete_sensitivity`；当前只支持固定星神/星轨/百变阵配置（百变阵用 `--affix` 固定），不能与 `--stargod-search`/`--astrolabe-search`/`--affix-search` 同用。`solve.py` / `confirm.py` 支持 `--owned-file`（省略时取候选池同目录 `aoqi-owned.json`；显式指定其它候选池路径时不再回退仓库外账号缓存）：读取账号契约关系与 `pack_sids`（背包 sid 集合），候选池/布阵中出现仓库精灵或 `summonerId>0` 的契约兽而未用 `--summon-pair 召唤师sid:契约兽sid` 声明时直接拒绝；声明后校验双方都在背包且归属一致，避免把仓库精灵或契约兽单独上阵。`confirm.py` 同时读取关卡固化 `own_contracts` 为可选配对（仅召唤师上阵不强制契约兽；契约兽在阵则校验召唤师同时在阵（站位自由），并把生效配对自动补入校验池），`calibrate` 会从战报与拥有清单推导生效配对写入校准关卡。
- `sim/confirm.py` 在关卡没有 `rule.pass_survive_num` 时默认按门槛 0（只看胜负）确认并记录 `threshold_source=none`；关卡门槛不一致时仍要求 `--threshold`。
- 全民挑战·温本地预检可用 `python3 scripts/aoqi-lingchuwen.py --op prepare --stage <N> [--state-file /tmp/aoqi-lingchuwen-info.json]`：
  自动传入同目录 `aoqi-sim-profile` 的星神/星轨/元魂/效果档案（缺失或早于拥有清单时写入 `simProfile.warnings`，不阻断），
  读取账号拥有清单的合法契约配对，并行跑普通阵与各配对（关卡已有 `own_contracts` 时只跑关卡固定配对，单配对由 solve 自动读取；`--pool-top` 预筛，`--solve-jobs` 控制并发；按关卡/面板/候选池/拥有清单/养成档案/模拟器哈希与求解限制参数写入 `--cache-dir` 缓存，`--no-solve-cache` 强制重算）并比较模拟结果，再对选中阵型跑 `sim/confirm.py`；
  候选池缺少实际六维面板时默认明确阻断并给出 `aoqi-refresh.py --need panels --panel-sids ...` 命令（`--refresh-missing-panels` 可自动定点刷新后再求解，`--allow-panel-fallback` 才允许回退图鉴基础值）；
  `confirm` 默认策略统一为 `column` 并校验关卡 `constraints.max_soul_masters`，`replay_gate` 同时核对进场 `shp` 灵盾（关卡 `own_initial_shield`/`enemy_initial_shield` 在 `battle_start` 后覆盖）；
  `confirm` 结果透出 `model_assumptions`（阵容经 `transform` 可达模型的占位/近似项）与 `model_assumption_uses`（含 `round/side/cell/modelSid/kind/mainTurn/alreadyActedThisRound`），占位模型实际出手时按 `model_gaps` 阻断 `confirmed`，`solve` 对任一复评 seed 触发占位模型判 `incomplete_model` 且排序时规避假设出手；`solve.py` 默认在候选阶段按模型 transform 链/敌方 transform/开场变身预剔除占位模型候选（`--allow-model-assumptions` 保留）并输出 `assumptionExcluded/assumptionRetained/stageAssumptionRisks/candidateStats`，`solution_found/verdict/verdict_note` 同时带结构化 `blockReasons`（`model_assumption_exercised`/`seed_partial`/`threshold_not_met`/`no_qualifying_lineup`/`incomplete_rule_model`）；`solve.py` 支持 `--max-evals`（整轮模拟预算，输出 `evalGuard`）、`--time-limit`（墙钟时限，含多 seed 复评）、`--progress-every`（进度写 stderr）、`--prune-assumption-uses`（首次占位假设实际出手即中止该场剪枝）与 `--max-rounds 3` 清场回合上限，并自动读取关卡 `own_contracts` 单配对；多 seed 复评每次消耗预算，超预算/时限跳过的 seed 记 `skipped`、`seed_sweep.incomplete=true`，结论为 `incomplete_seed_sweep`；`prepare` 透传这些字段到 `comparison`，确认命令透传与求解一致的 `--max-rounds` 与 `--policy`（prepare 默认 `column`，同时写入缓存键、`prepare.policy` 与确认摘要），求解子进程超时至少覆盖 `--solve-time-limit + 30`，失败时区分 `incomplete_seed_sweep` 与无解并标记 `retryable`，非流式子进程超时同样按进程组清理，候选全失败、confirm 未通过或面板缺口阻断时在 `prepare.blockReasons` 与顶层 `blockReasons` 写明原因；百变阵加成由 `sim/affix.py` 定义 0..9 号效果，`solve.py --affix-search` 在全部 `--battle-seeds`（未指定时用 `--battle-seed`）上比较 1..9 号并按跨 seed 稳健键选择，`confirm.py --affix` 透传，`prepare` 默认自动选择并把 `ownAffix` 写入 `prepare`、确认摘要及 `nextSteps` 写阵 `--affix`（也可用 `--affix 0..9` 固定）；星神命中/闪避派生 `抵抗之力`/`强化之力`，`aoqi-sim-profile.py` 导出 `astrolabe/yuanhun/effects` 的 `flags` 供 `unless_flag`/`flag_cost` 使用（如星绛变身被 264 点抵抗之力抵消）；
  输出 `formationPreview.ps`（模拟格位与游戏 9 槽一一对应，`cell = 槽位 - 1`）与写阵/挑战下一步命令；`attemptPolicy` 写明每日 3 次胜场上限与
  同阵一次获胜即停，不套用通用同阵至少刷 10 次规则；需要连续推进时用单命令闭环 `python3 scripts/aoqi-lingchuwen-loop.py`（默认只读预览，`--apply --user-said` 才写阵/挑战）。
- 战斗失败后可运行 `python3 scripts/aoqi-lingchuwen.py --op calibrate --stage <N> --fight-file <fight输出>`：
  从 `writeResponse.br` 读取敌方格位/生命/初始气势、按关卡 `raceId`/`cell` 映射到既有 sid（不因同名模型新增重复单位），
  反推可观测伤害字段，固定全民挑战主行动为 `all + B 先手（first_side=B）`，校准关卡与状态文件默认写到仓库外 `../aoqi-lingchuwen-artifacts/`（`--calibrated-out` 可覆盖）并给出 `replay_gate`/`prepare` 命令；`calibratedFrom` 记录 `fightFileSha256`；
  回放时同时传 `--panel-file --flags-file --owned-file --stargod-file --astrolabe-file --yuanhun-file --effects-file`（`calibrate` 生成的 `replayGate` 命令已自动带全养成档案参数，`replay_gate.py` 摘要 `profileFiles` 记录档案路径与计数），否则契约兽生命口径与账号养成会缺失。校准同时解析 `orrt=2`/`si=None` 进场前动作写入 `opening` 与 `model_gaps`（变身目标 race 无模型或未知事件），并从战报己方实例 id 与拥有清单推导生效契约配对写入 `own_contracts`；`replay_gate.py` 摘要含 `schema=aoqi-replay-gate/1`、`stage`、`battleLog`、`battleLogSha256`、`battleId`、`profileFiles` 与各检查项（`checks.contracts.stageIssues` 校验关卡 `own_contracts` 同阵关系），`confirm.py` 强校验 schema、六项必需 checks（含 `outcomeReplay.matchedSeeds/actualWinner`）、battleId、战报原文存在与 sha256、校准来源 `fightFile/fightFileSha256` 一致；`prepare` 对校准关卡要求 `--replay-file` 且回放 `ok=true`，`confirm.py` 已删除敌方双攻 1.5x/2.0x 敏感性复测，存在 `model_gaps`（含占位模型实际出手）或回放未通过不得 `confirmed`；伤害反推按攻击方 `battle_start` 无条件 `mod_dealt self/team` 增伤还原基础攻击，致命伤害反推只写 `enemy_panel.min_pa/min_ma` 攻击下界并在字段审计记录 `attackerDealtBonus`/`attackerBonusSources`。`--op prepare/calibrate/fight/restart` 默认结果 JSON 与 `nextSteps` 输出路径均在仓库外 `../aoqi-lingchuwen-artifacts/`，不再使用 `/tmp`。

- `sim/confirm.py` 的候选池只读扫描输出，不在脚本里写死；候选池外或未建模精灵直接拒绝。`--summon-pair 召唤师sid:契约兽sid` 会把契约兽补入本次校验用候选池（扫描候选池仍排除契约兽），并强制双方同时上阵（站位自由）；未显式 `--slots` 时 required
  slots=`constraints.own_slots+1`，显式 `--slots` 优先。
- 退出码 `0` = `confirmed`：全部关卡过关、累计存活达标、参战精灵六维面板均有实际覆盖；只有此时才允许进入挑战。
- 退出码 `3` = 暂定未确认：模拟过关但仍有面板缺口、规则缺口（`incomplete_rule_model`）、开场模型缺口（`incomplete_model`）或回放未通过（`incomplete_replay`），不算严格确认；需补齐后重跑。
- 退出码 `2` = `failed`：未通关或未达门槛；退出码 `1` = 输入/校验错误。都不要开战。
- `solve.py` 输出 `solution_found` / `verdict`（`solved`、`no_solution_found`，以及评估预算/时限耗尽时的 `search_incomplete`）/ `verdict_note`：预算/时限耗尽一律输出 `search_incomplete`（不得输出 `no_solution_found`），必须提高预算或缩小候选池继续；只有预算/时限未耗尽且未找到解才是 `no_solution_found`，且它仍可能对应当前模型/候选池/敌方日志推断口径下无解或搜索未覆盖，不能把启发式搜索说成证明无解，也不能据此发挑战。

### 本地模拟无解退出证明（`local-proven-no-solution`）

- 挑战失败后不得以“现有阵型全败/官方无攻略/缺关卡模型”直接以 `local-proven-no-solution` 退出；必须补齐真实关卡模型、候选池、面板与敌方数据，运行 `sim/solve.py --out <仓库外 proof.json>`。
- `aoqi-compliance-guard.py stop-check --reason local-proven-no-solution`（或 `--external-blocker local-proven-no-solution`）必须同时传 `--no-solution-proof <proof.json>`；门禁校验：`solution_found=false`、`verdict=no_solution_found`、`stage` 非空、`candidateStats.simulationCalls>0`、`candidateStats.candidateConfigs>0`、`evalGuard.budgetExhausted/timedOut/exhausted` 均为 false、`blockReasons` 含 `no_qualifying_lineup` 且不含 `threshold_not_met`/`seed_partial`。缺证明、未实际模拟、预算/时限耗尽或仅门槛不足全部判违规并强制继续。
- 汇报时明确给出 `verdict`、累计存活、门槛与面板缺口；不要把 `provisional` 说成确认通过。

## 自动挑战最小闭环

- 通用 `aoqi-challenge.py` 只实现“预览一场 + 用户确认后发送一次”，默认不连接游戏、不循环刷关、不自动改布阵、不自动重试；计划、阵容和结果都写仓库外，不入库、不提交。逐梦之途的挑战闭环不走这个一次性约束，按本节下方“挑战失败不得停止”规则自动继续。
- 计划 JSON 的 `entry` 与 `user_named_pages` 必须是用户点名的具体入口，不能写“活动/关卡/福利”等泛称，也不能含未授权活动快捷入口；`request` 只允许 `BattleService.playBattleFlow` / `playFlashBattle` 或明确的 `xt` 扩展请求，不猜测活动命令。
- 先预览并展示给用户，未拿到明确确认原话前不得 `apply`；`apply` 必须带 preview 输出的 `--confirm-hash` 与 `--user-said`，同一计划只允许执行一次：
  ```bash
  python3 scripts/aoqi-challenge.py preview --plan /tmp/aoqi-battle-plan.json
  python3 scripts/aoqi-challenge.py apply --plan /tmp/aoqi-battle-plan.json \
      --confirm-hash <preview 指纹> --user-said "用户明确确认的原话"
  ```
- 需要走 GUI/computer use 的入口仍须先写 `aoqi-op-guard.py` 任务契约并通过 `check`；挑战脚本不替代 GUI 操作门禁。默认复用已登录 CDP，不自动重新登录顶号；掉线或超时立即停止并汇报，禁止重试。
- 挑战前可用只读候选排行确定优先目标（不连接游戏、不发送请求）：
  ```bash
  python3 scripts/aoqi-challenge-candidates.py --state ../aoqi-cultivation-state.json \
      --out ../aoqi-challenge-candidates.json
  ```
  排行按时代、图鉴战力、职业缺口、属性覆盖与本地关卡可执行性综合评分；`acquisitionType` 区分直接挑战/挑战进化/活动进化/直接领取（直接领取仅纳入免费活动参与类，排除充值 VIP、皮肤抽奖、商城/兑钻/通行证等付费途径）；`--claims-only` 只看直接领取、`--evolutions-only` 只看挑战/
    活动进化。`requiresLiveCheck=true` 表示入口是否仍开放、领取条件与进化规则需在已登录游戏内核对，`canLocalConfirm=false` 表示尚无本地关卡模型，不能直接 solve/confirm 或发挑战。
    默认只筛 `[灵初]`、`[神运]` 两个时代；`--challenges-only` 只看直接挑战与挑战进化，`--sort benefit` 改按收益分排序，结果顶层 `recommendation` 与候选 `nextAction`/`nextActionHint` 给出下一步动作。
- 网页版与 CLI 分工：网页版「我的精灵」挑战推荐适合用户在浏览器导入拥有清单后查看，默认按收益分排序、本地可执行性单独展示，可按综合分排序或按
  「全部候选 / 仅本地可求解 / 已有本地模型」筛选，职业/属性缺口默认只统计灵初/神运已匹配精灵（可切全部拥有），
  支持按名称/核心名搜索、前置状态筛选与分布摘要、列表显示更多/收起，复制推荐可选前 3/5/10 条或当前全部，
  并按官方 `pet-evo-config.json` 用名称 + raceId 双匹配展示最多 16 层前置链、最早缺失形态、节点获取状态与图鉴链接（超过上限标截断）；
  CLI 适合脚本/助手直接读取 `aoqi-challenge-candidates.json`（`schema /2`），输出与网页一致的图鉴多形态候选
  （规范 id/名称/缩略图、按图鉴 id 排除已拥有、缺字段标图鉴未收录）、`prereqSummary` 与 `--prereq-filter all|met|actionable|blocked|check`，
  支持 `--evo-config-file`、`--stats-scope modern|all`，输出共享前置链 `prereqChain`/`firstMissing`/`chainTruncated`，前置缺失输出 `nextAction=get_prerequisite`。
  两者都复用公开图鉴索引并按「已拥有总数 / 图鉴匹配数 / 未匹配数 / 纳入统计数」统一口径，职业/属性只统计匹配精灵；都只读离线数据，入口是否开放与前置核验仍需在游戏内或实时核验。
- 官方挑战攻略 `scripts/aoqi-challenge-strategies.py` 与外部攻略名单核对 `scripts/aoqi-lineup-audit.py` 使用统一拥有状态：`pack_ready` / `warehouse_needs_retrieve` / `owned_relative_only` / `not_owned_exact` 等；仓库已拥有（`bag=vip`）在背包取回后即可上阵，不得汇报成缺失或不能用。目标进化前置只从官方 `docs/data/pet-evo-config.json` 的 `requiredRaces` 读取，攻略阵容精灵不等于目标前置。
- 直接领取候选要用 `scripts/aoqi-claim-check.py` 做只读实时核验，不能把离线 `direct_claim` 当成已确认可领取：
  ```bash
  python3 scripts/aoqi-claim-check.py --candidates ../aoqi-challenge-candidates.json \
      --cdp http://127.0.0.1:9333 --out ../aoqi-claim-check.json
  # 无已登录页面且用户允许时才用 --headless --chromium ...
  python3 scripts/aoqi-claim-check.py --candidates ../aoqi-challenge-candidates-claims.json \
      --raw-probes /tmp/aoqi-claim-check-raw-probes.json --out ../aoqi-claim-check.json
  ```
  脚本只调用已内置入口的只读 getInfo/荣誉勋章协议探针，输出 `claimable / not_ready / already_obtained / unsupported / error` 与证据；并结合 `docs/data/pet-evo-config.json` 与 `--owned` 账号拥有缓存（默认
    `../aoqi-owned.json`，文件不存在时拥有状态记未知而不猜测）输出 `evolution`：目标 raceId、前置形态 raceId/名称、是否拥有、`直接领取1只1级` / `放入前一形态进化继承` 两条路线是否可用与推荐路线（神运前置继承全部养成，
    非神运只继承部分养成）。不抽字、不点亮、不购买、不领取、不触发进化，不为未知入口猜测结论；结果和原始探针响应只写仓库外，禁止提交账号数据。
- 领取/进化上述「点亮文字」活动精灵走 `scripts/aoqi-claim-apply.py`（当前只支持在期 `lingchuvictoria`；默认只读预览；`--apply` 在发送 `1022_1`
  前会用当前会话实时读取背包+仓库并刷新 `aoqi-owned.json`，刷新失败则零写入中止，摘要输出 `ownedRefresh`；可用 `--owned-out` 指定缓存路径）：
  ```bash
  # 只读预览：核对活动状态、前置形态所在位置与路线
  python3 scripts/aoqi-claim-apply.py --cdp http://127.0.0.1:9333 --out ../aoqi-claim-apply-preview.json
  # 用户明确点名领取后：必须带 --activities 和用户原话
  python3 scripts/aoqi-claim-apply.py --headless --chromium /usr/local/bin/chromium \
      --activities lingchuvictoria \
      --apply --user-said "可以，你去按要求领取" --out ../aoqi-claim-apply.json
  ```
  脚本按官方 `PetEvoPanelClient.evoPet` 协议发送 XT `1022_1`：`{ci,pi,ri,evi,ch}`，`pi=-1,ch=0` 为直接领取1只1级，`pi=前置精灵实例id,ch=1` 为放入进化（`evi` 取 `pet-evo-config.json` 的 `cmdEvoId`）。
    `--mode auto`（默认）有已拥有前置走进化，否则直接1级；前置在仓库时先 `PetDataService.sendPet2Package` 取回背包，背包容量不足则拒绝执行。
    逐只发送、相邻约 1 秒、任一失败立即停止不重试；不消耗钻石、不碰其它活动；无论成败都回读活动 `ho/hg`、背包与仓库，校验目标精灵入包且活动转为已获得，结果与账号数据只写仓库外。


## 挑战 → 培养桥接（只读）

- 新增 `scripts/aoqi-challenge-bridge.py`，输出 schema `aoqi-challenge-bridge/1` 到仓库外。输入账号培养状态 `--state`、可选 `--stage`/`--stage-file`、`--solve-file`、`--confirm-file`、
  `--battle-report`、`--candidate-file`（必须为 `aoqi-challenge-candidates/2` 且含 `candidates` 列表）、`--goal-pet-ids`；按模型 sid 或官方索引同名把求解阵容映射到账号实例 `petId`，区分 `confirmStatus`（`needs_solve` / `needs_confirm` / `confirmed` /
  `provisional` / `failed` / `no_solution_found` / `unmodeled_rule`）。
- 输出 `target`、`lineupPets`、`bottlenecks`（结合培养缺口与战报 `diedEarly` / `zeroDamage` / `died` 等标记，同严重度按加权 `subsystemGap` 优先于 `powerGap` 排序）、`recommendedActions`（复用 `aoqi-cultivate-pareto.analyze_pet` 的
  `priorityScore / resourceWeight / expectedPowerGain / estimatedCost / feasible`，瓶颈 `topActions` 同步透传 `resourceWeight`，命令均为只读预览、不带 `--apply`）与 `nextCommand`。培养状态过期时 `stateStale=true` 且不再生成动作，面板文件缺失/过期时
  `panelFreshness.status=missing|stale`，两者都会给出刷新命令；`confirmed` 也只提示本地确认通过，不代表可跳过用户授权或指定入口。瓶颈排序调用共享策略 `sort_bottlenecks`，传入记录经 `validate_record` 校验；`topActions` 先过滤 `feasible=false` 再取最多 3 条。
- `aoqi-challenge-candidates.py --bridge-file <bridge.json>` 按 `stageId` 合并 `cultivationBridge`：未确认/无解/临时确认等状态把候选 `nextAction` 细化为 `cultivate_for_stage`；规则未建模给
  `add_stage_model`；只有 `confirmed` 给 `ready_to_challenge`；不传 `--bridge-file` 时行为不变。读取桥接文件的 `recommendedActions[0]` 时用 `validate_action` 严格校验动作权重、分数与 args 结构，同时校验桥接条目 `schema` 必须为 `aoqi-challenge-bridge/1`、容器键必须恰好出现 `bridges/results/plans/byStage` 之一且类型正确、列表/字典内不得有非对象条目，不一致、混用或无法识别直接报错；桥接候选文件的 `candidates` 列表与候选/桥接脚本读取的状态 `pets`、图鉴字典非对象条目同样带下标报错，不再静默跳过；桥接索引条目要求 `stageId` 非空且唯一，`recommendedActions/bottlenecks/lineupPets` 必须为对象列表、`target/stage/nextCommand` 必须为对象；候选脚本读取图鉴归档、已建模清单、关卡元数据、公开图鉴索引与官方进化配置时，已存在文件损坏或字段类型错误带路径报错，不再静默跳过；桥接从求解结果/显式输入提取阵型时非法条目报错，面板文件损坏或非 JSON 对象标记 `invalid` 并阻断，不再按存在即 `ok`；官方挑战攻略脚本读取进化配置、关卡配置与拥有快照时损坏/结构非法带路径报错，不再静默返回空索引；桥接 `--goal-pet-ids` 对非法/非正整数报错，候选文件 `stages` 非列表或非法条目报错，状态/关卡/候选/求解/确认/战斗日志读取失败带路径报错；候选脚本读取账号状态/图鉴字典/桥接文件损坏时带路径报错；桥接/候选/攻略/帕累托/扫描共用 `aoqi.core.write_utils` 的 `load_json_file` 严格读取与 `parse_positive_int_list` 正整数解析，局部重扫合并统一走 `merge_pet_scan_states`；桥接脚本加载显式 `stageId`/候选阶段对应关卡元数据失败时直接报错中止，不再吞掉异常退化为无目标关卡；官方精灵索引已存在但 JSON 损坏、缺少 `rows` 列表或行格式/列类型非法时带路径报错，输出 `sidIndexStatus` 记录索引路径、状态与行数（缺失文件时为空映射并标 `missing`）。
- `aoqi-newbietraining-loop.py` 在缺面板、求解无解/规则未建模、候选确认失败时写 `<out-dir>/cultivation-plan.json`，结果记录 `cultivationPlanPath` 与 `cultivation-plan` 进度步；计划只读，
  不自动调用 `aoqi-cultivate.py --apply` 或任何账号写接口；`--state-file` 可指定培养状态快照，缺省尝试仓库外默认快照。
- `aoqi-cultivate-pareto.py --goal-file <bridge.json>` 或 `--goal-pet-ids` 启用目标加权：从 `lineupPets` / `bottlenecks` 提取 `petId`，仅在目标模式给记录/动作标 `challengeGoal` 与
  `challengeRelevance`（2=目标，0=非目标），`priorityFrontier` 把目标前沿排前；输出 `challengeGoalWeighted` / `goalPetIds` / `goalMatchedPetIds` / `goalFrontierPetIds`，不改写通用前沿集合与结论。

- 逐梦之途失败后的本地模拟回退、单命令闭环与战报回放门禁见 [逐梦之途挑战参考](newbietraining-challenge.md)。

- **禁止长时间静默**：回执中相邻关键进展时间间隔超过 300 秒即被 `aoqi-compliance-guard.py stop-check` 判违规；单次执行可能超过 300 秒前必须先向用户输出可见进展。

- **回话正文才算进展**：运行 `aoqi-compliance-guard.py progress` 时必须先已在回话正文输出同一句 `关键进展：…（耗时 X.XXs）`，再显式加 `--visible-in-reply` 落账；不加该开关会直接失败，禁止只写回执或日志。

- **非终止状态一律禁止结束**：`stop-check` 对 progress/tests-passed/commit-pushed/confirm-failed 等内部继续态返回 `allowed=false`、`mustContinue=true`；即使 next_action/evidence 齐全也只返回退出码 3（字段完整但不允许结束），必须继续执行下一步。

- **灵初[咒缚之力]对[灵力枷锁]的抵销**：引擎 `stun` 操作支持 `curse_cost`，目标 `flags["咒缚之力"]` 足够时先扣除该点数并使本次无法行动无效；模型可在顶层写 `curse_power` 作为进战初始[咒缚之力]（用于实战战报已证实拥有足够点数的单位）。梵天 `320766` 的[灵力枷锁]已写 `curse_cost: 264`；`7025` 因 2027-01-01 灵初正理第 1 阵战报中在[灵力枷锁]下仍首回合连续行动，按最低门槛写 `curse_power: 264`。缺少战报证据的单位不猜测初始值。

- **超能 `318910` 多段口径（2027-01-01 战报核对）**：普攻 `106510` 与超杀 `206510` 的单目标 `trl` 中 `att_hps` 均出现 3 个伤害数字（如 `-469540,-471704,-474857` 均打敌方哆啦 id 6），证明是**同一目标连续 3 段**，不是 3 个不同目标。模型已改为 `hits: 3`、不写 `targets`（默认单目标）；此前误写 `targets: 3` 会让求解器误以为超能 AoE 命中后排龙尊并暴击击杀，实战却只打前排导致连续失败。

- **27年费 `7897` 修伯里斯建模口径（2026-12-31 游戏实际加载的 `config/battleconfig.aqz` 正式服词条）**：普攻/超杀用 `mode: "row_last"` 取目标横排最后 1 位；超杀前有[龙尊权能]时 `taboo_field` 释放[禁忌领域]4 回合（重复释放叠加4回合）；领域期间对通灵魂正负向、敌阵灵盾/治疗目标、己阵毁灭伤害做扭转（双方同时持有抵消，`_transmigrate_ctx` 排除通灵奖励），并在 `taboo_accum` 累计；完整回合结束累计魂≥16 或毁灭伤害+生命+灵盾≥1600万移除领域；[圣像现世]由暴击/受到攻击后/本大回合累计通灵达到4次触发（每大回合最多3次），`holy_avatar_mark` 排队给敌阵下一位出手者，目标可耗480 `抵抗之力` 无效；[圣像附身]持续1个完整回合，目标出手无效果，随后修伯里斯自身受到350%双攻最大值毁灭伤害（可被领域转移），领域生效则延长1回合；按目标侧第1/2/3次分别给修伯里斯暴击率+30%、[战意激增·400%]、恢复50%基础生命+[连携]；超杀后[生命补给·50%]下回合开始恢复50%基础生命（最多3次）。领域来源时代过滤：按模型显式 `era` / `docs/data/spirits` 图鉴 `era` / 名称前缀判定来源单位，仅灵初及以上来源的灵盾、治疗、毁灭伤害、通灵之魂触发扭转。2027-01-01 灵初正理第1阵实战进场 maxHp=2,958,479（面板 2,908,479 + 英雄技 50,000），未观测到新时代同阵生命乘区，已移除 317791 的 +6.24% 外推模板；`after_attacked` 仅在实际命中且未免疫/未闪避并受击后触发。2027-01-01 第1阵还补齐了 6764 [龙尊权能]/[噬神灵界]/[骸笔成界] 与 7418 [爱心泉涌]（阵亡后仍触发）口径；气势条由引擎统一处理，[圣像附身]第4次及以后按正式词条不追加效果。模型已无 `model_assumptions`，拥有精灵门禁按完整模型放行。
