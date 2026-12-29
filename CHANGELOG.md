# 变更记录

本项目变更按**重要里程碑**记录，不逐条罗列每个提交；具体细节以 `git log` 为准。正式版本从 `0.1.0` 起按语义化版本记录，尚未发布的变更维护在 `Unreleased` 段。

## [Unreleased]

### 账号与活动工具链
- 写闭环与回读确认补全：`scripts/aoqi-cultivate.py` 的经验果转换、等级、天赋、双星、星神、星轮、源兽、元魂、专精、装备写链路统一接入共享 `classify_write_resp`，新增 `call_xt_write / call_service_write / record_write_status / finish_after_write`，XT 写响应严格校验 `r`，服务写按无 `r` 兼容，明确失败不再继续回读，超时/缺 `r`/`$`/异常按不确定写等待写后回读并以 `verifiedByReadback` 决定成败、累计 `writeAttempted/writeOk/ambiguousWrite/ambiguousConfirmedWrite/warnings`，自动转换经验果结果合并到等级任务写统计；`scripts/aoqi-pet-move.py` 新增 `apply_move_result` 对写响应分类并在取回超时但回读背包确认到位时判成功，保留非写读回错误；`scripts/aoqi-pet-organize.py` JS 模板注入共享 `classifyWriteResp`，搬回仓库/取回背包响应异常时先以 `listPack` 回读确认已移动/已到背包再继续并累计不确定写统计与告警；`scripts/aoqi-newbietraining.py` 新增 `evaluate_formation_write` 与 `verify_op_effect_by_state`，阵型超时但回读 `svc_ps` 匹配、普通写/自动挑战不确定但写后 `1034_2_0` 状态变化确认、批量领取不确定但写后 `tr` 已含任务时判回读确认成功并清理对应写错误，阵型/首领战/自动挑战步骤与摘要统一暴露写统计和 `warnings`，直接战斗多次尝试累计写计数。
- 写响应分类与结果原子写收口：`scripts/aoqi-contract.py`、`aoqi-daily.py`、`aoqi-formation.py`、`aoqi-mail.py`、`aoqi-pet-basic.py`、
  `aoqi-petskin.py`、`aoqi-multiform.py`、`aoqi-vipgift.py`、`aoqi-honor-medal.py`、`aoqi-relation.py`、`aoqi-password-exchange.py`、
  `aoqi-newbietraining.py` 接入共享写响应分类器（区分明确失败与不确定写，按脚本兼容历史 `r=0`），不确定写在可行路径继续回读确认并统计
  `writeAttempted/writeOk/ambiguousWrite/ambiguousConfirmedWrite/verifiedByReadback`；所有脚本含 `classifyWriteResp` 的 JS 模板统一通过
  `__WRITE_RESP_CLASSIFIER__` 占位符由 `inject_write_resp_classifier` 注入，缺占位符报错；`scripts/aoqi-pet-evo.py` 回读确认成功时同步写
  `writeResponse.confirmedByReadback/effectiveOk`；结果 JSON 写入统一走 `WRITE_UTILS.atomic_write_json`（含 `archive_avatars.py` 与各本地
  `write_json` 助手），`scripts/aoqi-preclaim-refresh.py` 候选池刷新失败不再静默，结果返回 `poolError/warnings` 并由 `attach_refresh_status`
  与活动/领取/进化结果合并暴露告警；静态测试扫描直写结果文件、本地 JSON 助手残留直写与 JS 分类器缺占位符注入。
- 写闭环与公共写工具收口：新增 `scripts/aoqi-write-utils.py`，集中提供原子文本/JSON 写入、Python/JS 写响应分类口径
  （JS/Python 均可配置 `requireR` 严格分支）、`refresh_is_stale/attach_refresh_status/result_exit_code` 与 JS 分类器片段；
  `scripts/aoqi-claim-apply.py`、`aoqi-activity.py`、`aoqi-league-shop.py`、`aoqi-monthly-welfare.py`、`aoqi-reback-exchange-apply.py`、
  `aoqi-pet-evo.py` 的结果 JSON 改由原子写入，`aoqi-preclaim-refresh.py`、`aoqi-scan.py` 的原子写函数迁移到公共模块。
  `scripts/aoqi-pet-evo.py` 改用共享写响应分类器并补充 `writeAttempted/writeOk/ambiguousWrite` 计数，`1022_1` 超时/不确定写
  在写后背包/仓库回读证明进化完成时按 `verifiedByReadback/ambiguousConfirmedByReadback` 确认成功并告警；回读未证明时保持失败。
  `scripts/aoqi-claim-apply.py` 在 `uncertainConfirmedByReadback=true` 时 summary `errors` 不再拼接已确认的写错误，原始写错误保留在 `applyErrors`。
  `scripts/aoqi-activity.py` 的 `qjfkEvolvePetOpen` 对超时/不确定写使用写后 `owned2` 快照判定 `verifiedByReadback`，回读证明目标已进化且前置已消耗时
  按成功处理、`nextAction=null`，并新增 `ambiguousConfirmedWrite/ambiguousPendingWrite` 计数供 `summarize` 仅对未确认写生成 `verify` 告警与待办。
- 写回包分类与只读复核闭环补强：`scripts/aoqi-claim-apply.py` 统一 `classifyWriteResp` 分类，写响应统计 `writeAttempted/writeOk/ambiguousWrite`，
  不确定写回包由回读判定成功（`verifiedByReadback/uncertainConfirmedByReadback`）并输出 `writeUncertain` 警告；`scripts/aoqi-league-shop.py`、
  `scripts/aoqi-monthly-welfare.py`、`scripts/aoqi-reback-exchange-apply.py` 同步统一 `$`/超时/空回包分类，修复不确定写先写入 `errors`
  导致回读成功仍判失败的死代码，汇总补充写计数与不确定写告警；`scripts/aoqi-pet-evo.py` 新增 `evaluate_evolve_state` 只读状态判定
  （`targetOwned/piFound/piRaceId/verdict=already_evolved|not_evolved|unknown`），1022_1 超时后只读复核明确区分已完成进化与未执行；
  `scripts/aoqi-preclaim-refresh.py` 与 `scripts/aoqi-scan.py` 的拥有缓存、候选池、面板、账号凭据统一改为临时文件 + `fsync` + `os.replace`
  原子写入，失败清理临时文件并保留旧文件，凭据文件保持 600 权限。
- 写后缓存与不确定写闭环统一：`scripts/aoqi-claim-apply.py` 写后使用回读背包/仓库快照刷新拥有缓存并新增 `ownedRefreshAfter/cacheStale/warnings/--strict-refresh`；
  `scripts/aoqi-league-shop.py`、`scripts/aoqi-monthly-welfare.py`、`scripts/aoqi-reback-exchange-apply.py` 的写后 `ownedRefreshAfter` 失败
  不再静默，统一进入 `cacheStale/warnings` 与严格刷新退出码 3；`scripts/aoqi-activity.py` 摘要暴露 `writeAttempted/writeOk/ambiguousWrite`，
  不确定写回包即使写后刷新成功也输出 `verify` 待办，且活动与进化执行统一拒绝带 `$` 的成功回包；`PetOpen` 进化 `1022_1` 超时/不确定时
  `nextAction` 改为 `verifyEvolution`（`args` 只读复核，不直接提示重试 `--apply`）。
- 年费进化前置预检与写后刷新收紧：`scripts/aoqi-activity.py` 在 `1019_1` 领取前校验 `--qjfk-evolve-pet` 实例存在且属于官方前置范围，
  `nextAction` 补充 `petId/requestedPet/retrievedToPack/args`（失败时保留已取回背包与失败原因）；写请求统计新增
  `writeAttempted/ambiguousWrite`，超时或不确定回包同样触发写后拥有缓存刷新；汇总新增 `cacheStale` 与 `--strict-refresh`（刷新失败退出码 3），
  `scripts/aoqi-pet-evo.py` 同步支持 `cacheStale` 与 `--strict-refresh`。
- 年费自选与写后刷新补强：`scripts/aoqi-activity.py` 新增 `--qjfk-evolve-pet` 指定放入进化的前置实例并校验官方 `evoType`
  支持放入进化；`PetOpen` 进化失败保留 `move`/前后置状态与位置提示，汇总可同时输出 `failed` 与 `needsEvolution`；
  活动 JS 统计成功写请求 `writeOk`，仅实际写入后刷新拥有缓存，刷新失败进入 `warnings` 与 `refreshFailed` 待办；
  `scripts/aoqi-pet-evo.py` 写后刷新失败记录 `warnings`。
- 年费团队送豪礼自选领取与进化闭环：`scripts/aoqi-activity.py` 的 `qjfk` 汇总在存在 `final` 时改用终结快照的
  `coins/dailyGames/openedIndices/gainedIndices/claimableCount/needsSelect/remaining`，`runQjfk` 在 `final` 写入剩余可选项；
  `select` 新增 `claimOk/claimVerified/evolutionRequired/evolutionPending/nextAction/evolution` 区分活动已领取、
  `PetOpen` 待进化与进化失败，汇总新增 `needsEvolution` 待办；PetPool 新增 `--qjfk-evolve`，`PetOpen` 领取成功后同会话
  校验/取回前置、按 `docs/data/pet-evo-config.json` 的 `cmdEvoId` 发送 `1022_1` 并回读目标与前置；活动 `--apply` 写后自动刷新拥有缓存并输出 `ownedRefreshAfter`。
- 精灵进化写后缓存刷新：`scripts/aoqi-pet-evo.py` 在 `1022_1` 写后使用回读的背包/仓库快照刷新 `aoqi-owned.json`（`ownedRefreshAfter`），
  离线测试覆盖年费领取后汇总、`PetOpen` 自动进化成功/失败保留领取状态、活动与进化的写后拥有缓存刷新。
- 年费团队送豪礼 PetPool 精灵自选包装：`scripts/aoqi-activity.py` 固化官方 `希文豪礼2选1` 精灵池 73 项顺序、
  `PetOpen`/`PetGain` 类型与 `PetOpen` 官方进化前置，`--qjfk-index/--qjfk-option 0/--qjfk-race/--qjfk-choice`
  通过 `kind:select` 门禁提交 `ch=池索引, bi=100+档位`；写前刷新并校验目标未拥有、`PetOpen` 前置已拥有，
  写后回读 `oo` 并校验 `PetGain` 目标入库；PetPool 不走固定单选项自动领取，领取前刷新拥有缓存，预览输出候选池元数据。
- 培养静态配置缓存与组合页面调用：`scripts/aoqi-cultivate.py` 对等级经验表、星迹定义、元魂职业/觉醒定义、专精配置/候选、装备升星/源兽经验配置做进程内缓存（失败或空结果不缓存，`clear_static_caches()` 清空），装备/源兽定义拆分为按 `defineId` 缓存的
  `read_equipment_static_info` 与按宠物实时查询的专属适配/可突破判定，`read_equipment_info` 合并两者；`scripts/aoqi-api.py` 的桥接支持 `action=xt` 与 `batch` 子请求，
  新增 `build_xt_request / build_batch_request / AQLibClient.call_batch`，天赋/天赋双星/等级及星轮/星迹/元魂/专精/装备任务把写前/写后多次读取合并为一次批量页面调用，无 `call_batch` 或子请求失败时回退逐项读取。
- 培养读取层批量化：`scripts/aoqi-cultivate.py` 的 `read_pet` 优先调用 `PetDataService.getMyPetByPetId` 单只读取（异常或返回不匹配时回退 `getMyPets` 整包），新增 `read_materials / read_plan_materials` 通过一次
  `eval` 批量读取货币与道具材料数量并缓存名称（type 4/8 批量，type 24 走源兽库存批量，失败逐项回退），6 个培养任务的写前/写后循环统一改用批量读取。
- 自动培养精确预检：扫描 `readBalances` 收集源兽 `getStarUpgradeMaterial / getStageUpgradeMaterial` 的下一级消耗与元魂升级/觉醒消耗引用的材料 id，并将 `Equipment4PetService.getAllEquipmentArr()` 统计的 type 24
  源兽库存写入 `balances.sourceItems`，源兽快照记录 `starUpgradePlanId/stageUpgradePlanId/nextStarCost/nextStageCost`，装备槽位记录 `defineId/curExp`，
  元魂槽位记录 `nextUpgradeMaterial`；扫描对源兽升级材料与 `getBadgeJobDefine` 定义做页面内跨精灵缓存并复用一次 `getAllEquipmentArr()` 结果；自动培养按下一未点亮星迹 `defineId` 的
    `lightUpCostMaterials` 预检星轮材料并随点亮更新本地快照，按源兽 `nextStarCost/nextStageCost`、元魂升级/觉醒材料串、装备升星配置 `costGoldBeen/curExp` 与静态突破 `breakCostStoneNum`
    预检库存，星神 step 成功后按 `delta.slotLevel` 更新槽位等级与下一步成本并按 type 24 扣减 `sourceItems`。
- 自动培养同轮状态与预检：`scripts/aoqi-cultivate-pareto-auto.py` 按动作 `delta` 扣减同轮本地余额（`materials` 的 `8:1/8:2/8:33`、`4:<id>`、`starItemBalance`、`goldBalance`）且不改写传入状态，星神/星轮/元魂/专精/装备/
  天赋循环每次迭代重新校验余额；新增星轮聚星石/聚星精华（`2076`/`2078`）同时为 0 跳过点亮与星迹未全部点亮跳过突破的预检；星轮点亮按 `delta.lightedCount` 更新本地快照后同轮继续判断突破；
  阻断缓存条目记录 `kind=permanent|resource`（`aoqi-cultivate-blocked-cache/2`，余额指纹仅失效 `resource`），多轮第二轮起按上轮写入精灵优先重排前沿，apply 模式零写入轮写入 `stopReasons` 明细；`compact_result` 的
    `planSummary` 去掉重复字段。

### 模拟与回放校准
- `sim/solve.py` 多 seed 复评与 `sim/confirm.py` 多 seed 确认的 fork 进程池改用 initializer 每个 worker 只传一次共享上下文（solve 为 `rules/stage/enemy/policy/max_rounds/星神与星轨空间/候选方案`，confirm 为
  `rules/panels/flags/max_rounds/policy` 与各关 `stage/lineup/stargods/effects`），任务 payload 只携带候选索引或关卡 sid 与 seed；
  顺序与非 fork 路径仍在任务内传完整参数。

### 工程与测试
- 原子写静态护栏全覆盖：`scripts/aoqi-op-guard.py` 任务契约保存、`scripts/aoqi-sim-profile.py` 六份导出 JSON、`scripts/archive_spirits.py` 分桶/索引/缓存 JSON、`scripts/export_modeled.py` 的 `modeled-sids.json` 全部改用 `WRITE_UTILS.atomic_write_json`；`tests/test_aoqi_write_utils.py` 静态护栏扩展为除写工具外全部脚本禁止 `open(..., 'w'/'a')` 文本直写与 `json.dump(`，并保留本地 JSON 助手和 JS 分类器占位符检查；新增培养写超时/缺 `r`/`$`、取回超时回读、整理 JS 异常回读、阵型/普通写/批量领取/自动挑战状态回读确认用例。
- 测试关键路径拆分：`tests/test_sim.py` 拆出求解器用例到 `tests/test_sim_solve.py` 与 `tests/test_sim_solve_own_file.py`，`tests/test_aoqi_newbietraining_fallback.py` 拆出日志观测/CLI 门禁用例到
  `tests/test_aoqi_newbietraining_fallback_cli.py`，拆分后的测试在 `make check` 中并行执行；
  `scripts/run_tests.py` 按测试文件大小降序提交大文件优先启动，`Makefile`、`tests/README.md` 与 `scripts-index.md` 同步登记。
- `make check` 与检查脚本加速：`Makefile` 新增 `CHECK_JOBS ?= 4` 并通过 `MAKEFLAGS` 并行执行 `lint/compile/js-check/data-check/hygiene/test`；
  `scripts/check_repo_hygiene.py` 在 git 仓库内用 `git grep -n -I` 扫描冲突标记并回退逐文件读取；`scripts/aoqi-newbietraining-fallback.py` 缓存 sid
  解析器、模型名索引、模型名映射与回放门禁加载，`tests/test_aoqi_newbietraining_fallback.py` 复用模块加载结果。
- 新增 `scripts/run_tests.py` 并行测试 runner：每个 `tests/test_*.py` 仍为独立 Python 进程，默认按 CPU 并行并输出逐文件耗时、失败输出与通过数汇总；`Makefile` 的 `test` 目标改为调用该 runner 并保留完整测试清单，`tests/README.md` 与
  `skills/aoqi-guide/references/scripts-index.md` 同步登记，`tests/test_check_repo_hygiene.py` 新增 runner 通过/失败汇总回归测试。
- 补充培养读取层与自动培养新回归测试：单只读取及回退、批量材料与名称缓存、静态配置缓存命中/失败不缓存/清空、装备定义静态缓存与宠物动态判定分离、批量调用 `call_batch` 写前写后读取与回读校验、`build_xt_request / build_batch_request / call_batch` 桥接、同轮余额 delta、
  星轮 2076/2078 与星迹未全亮预检、点亮后同轮突破、星轮按下一槽位 defineId 精确预检、源兽与元魂升级/觉醒消耗预检、装备升星金豆/经验与突破石预检、星神 step 等级与成本更新、阻断缓存永久态与资源不足区分、
  优先精灵排序、零写入 `stopReasons` 与阻断 `kind` 持久化。

### 工程与文档
- 文档规范门禁：`scripts/check_repo_hygiene.py` 校验 Markdown 相对链接、文档体积上限，并新增 `--docs-report` 输出 >20KB 文件与 >300 字符长行/表格单元格体检明细；
  `scripts/check_data.py` 将过程套话检查扩展到全部 Markdown 文档，`Makefile` 新增 `docs-report` 目标，`tests/test_check_repo_hygiene.py` 补充对应回归测试。
- `PROJECT_MANAGEMENT.md` 补充文档分工表、写作规则、新增参考文档模板与文档体检流程；`SKILL.md`、`README.md`、`tests/README.md` 与脚本索引同步入口。

- 文档结构再整理：拆出 `sim/schema.md`（模型字段、条件、`op`/`who` 与引擎状态）与 `scripts-index.md` 轻量索引（脚本参数查 `--help` 或对应 reference），
  精简 `cultivation-and-scan.md`；文档体检新增标题锚点、参考文档模板与跨文档重复长句检查，长行提醒阈值收紧为 180 字符，`tests/test_check_repo_hygiene.py` 同步补测试。

- 文档再拆分与体检补漏：拆出 `skills/aoqi-guide/references/cultivation-pareto.md`（帕累托前沿与自动培养）和 `sim/stages.md`（关卡格式、万化唯心规则、求解与确认入口），
  README 账号工具入口合并为单行；文档体检扫描改为包含未跟踪但未忽略文件，补上相应回归测试，并同步换行新文档中的超长段落。

- 文档可读性与检查脚本优化：`sim/schema.md` 拆出 `sim/schema-enums.md`（`on`/`cond`/`op`/`who` 枚举），
  `simulation-and-challenge.md` 拆出 `sim/extending.md`（引擎/求解器扩展流程与求解输出口径），逐梦之途参考补三级章节；
  `scripts/check_repo_hygiene.py` 增加跨行/未闭合 Markdown 链接检测，复用文件列表并只对未跟踪文件补扫冲突标记。

## [0.1.0] - 2026-12-29

### 模拟与回放校准
- 新增 `sim/replay_gate.py` 服务端战报回放门禁（初始气势、契约复生、进场 `maxHp`、结果与主行动序列，退出码 0/2/1），以及 `sim/engine.py` 固定种子概率掷骰、`--policy column`、`rule.turn_mode`（默认 `all`，可选 `cycle`）、
  `own_initial_vigour/enemy_initial_vigour` 与关卡专属规则字段。
- 模拟属性口径统一为实际面板唯一来源，面板外只接入星神开局气势/概率属性、星轨与元魂概率属性、已激活元魂专属增减伤；求解器支持星神槽位搜索、星轨闪耀搜索、交替联合搜索、多 seed 复评与 `--summon-pair` 契约 7 人阵确认。
- 敌方不采用官方推荐/满配假设：移除 `official_max` 与 `sim/official_build.py`，只采用 `enemy_panel` 与战斗日志反推字段并输出 `enemy_build` 审计；
  `scripts/data/newbietraining-stages.json` 归档官方关卡规则并解析为
  `rule.win_condition/round_start_winner/role_stat_buffs/stun_kill_sides/soul_skills_sids/stats_add`，未建模条款进入 `rule.unmodeled_effects` 阻断确认。
- 逐梦之途回退脚本支持已有 `stages` 校准与服务端日志生成关卡草稿：按 `battle_start` 实际 `max_hp` 线性反推敌方生命面板，按命中样本中位数反推攻防并写入 `enemy_inference`，支持 `--no-solve`、`--stage-file` 与缺模型/面板阻断状态；`sim/confirm.py`
  支持多 seed 并行确认与退出码 0/3/2/1 门禁。

### 账号与活动工具链
- 账号脚本统一默认只读、写操作显式确认、结果写仓库外；按需刷新拥有/候选池/面板/昵称卡/专项状态，新增 `scripts/aoqi-refresh.py`、`aoqi-preclaim-refresh.py`、凭据检查与掉线/停服门禁。
- 新增任务契约门禁 `scripts/aoqi-op-guard.py`（`check/step/propose/approve`）；GUI 与账号写操作按 `kind: evolve|challenge|nurture|claim|select` 约束入口、状态核验与用户确认；`aoqi-scan.py` 记录契约兽关系并在候选池与写阵校验契约配对规则。
- 新增账号工具包装：`aoqi-activity.py`（五日目标、回归任务、口令、回归豪礼、`reback-skin`、`yp-preview`、年费团队豪礼、回归兑换等）、`aoqi-activity-config.py`、`aoqi-claim-check.py`、
  `aoqi-claim-apply.py`、`aoqi-reback-exchange-plan.py`、`aoqi-reback-exchange-apply.py`、`aoqi-pet-evo.py`、`aoqi-pet-dict.py`、`aoqi-pet-move.py`
  、`aoqi-pet-organize.py`、
  `aoqi-pet-basic.py`、`aoqi-contract.py`、`aoqi-daily.py`、`aoqi-formation.py`、`aoqi-mail.py`、`aoqi-multiform.py`、`aoqi-petskin.py`、`aoqi-vipgift.py`、
    `aoqi-password-exchange.py`、`aoqi-relation.py`、`aoqi-monthly-welfare.py`、`aoqi-league-shop.py`、`aoqi-honor-medal.py`、`aoqi-inventory.py`、
  `aoqi-challenge-candidates.py`、`aoqi-challenge-strategies.py`、`aoqi-challenge.py` 与 `aoqi-sim-profile.py`。
- 培养状态扫描 `aoqi-cultivation-scan.py` 一次只读采集等级/天赋/星神/星轮/源兽/元魂/专精/装备，`aoqi-cultivate.py` 接入经验池升级、天赋、星神、星轮、源兽、元魂、专精与装备接口培养；`aoqi-cultivate-pareto.py`/
  `aoqi-cultivate-pareto-auto.py` 基于实际状态计算帕累托前沿与自动培养，增加精确预检、同轮余额扣减、金币天赋目标阈值、来源/元魂/星神专项采集与帕累托选择。
- 逐梦之途：`aoqi-newbietraining.py` 接入 `1034_2_*` 查询/领取/自动挑战/阵型与战报落盘，同阵刷关默认 10 次，失败后自动回退本地校准；`aoqi-newbietraining-loop.py` 串联官方攻略读取、回放门禁、求解、多 seed 确认、写阵与再挑战；
  `aoqi-newbietraining-fallback.py` 支持日志校准、关卡草稿与 7 人契约阵求解。
- 回归兑换商店区分 `PetOpen`/`PetGain`/`Choice`，禁止兑换金币（155）并优先红星（152），支持 `--pet-ids` 批量目标与逐目标刷新校验；所有账号输出与快照保留在仓库外。

### 工程与文档
- 建立 `Makefile` 统一校验目标、离线回归测试 runner 与 GitHub Actions CI；新增仓库卫生检查 `scripts/check_repo_hygiene.py`、数据校验 `scripts/check_data.py` 与任务契约/操作门禁测试。
- 主技能文档拆分到 `skills/aoqi-guide/references/`（账号操作、培养与扫描、模拟器与挑战、脚本与目录索引），`README.md` 精简为场景入口并链接索引，`tests/README.md` 汇总测试主题与运行方式，新增 `PROJECT_MANAGEMENT.md`、`sources.md` 与
  `.gitignore` 账号数据隔离规则。
- 离线文档/归档：静态攻略站、图鉴存档、截图识精灵、我的精灵页面与 `docs/data/` 生成数据持续同步；新增 `fetch_h5_evo_config.py`、`export_modeled.py`、`archive_spirits.py`、`archive_avatars.py` 与 `fetch_h5_pet.py` 离线工具。
- 修正夜间停服口径为凌晨 02:00 开始，02:00 前停在“100% 正在加载游戏”按页面加载/会话/网络异常诊断；无头页面关键资源失败或浏览器兜底提示时自动重载重试。

## 记录约定

- 新增功能、行为变更、账号安全门禁、数据口径或项目流程变化时，在 `Unreleased` 下补充一条简短说明。
- 不记录账号实际余额/战力/拥有清单，不写具体配阵、最优阵、通关解法或求解结论。
- 不写模型/图鉴/攻略数量统计。
