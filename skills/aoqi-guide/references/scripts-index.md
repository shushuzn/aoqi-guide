# 脚本与目录索引

返回主文档：[SKILL.md](../SKILL.md)

本文件维护「功能 → 脚本 → 测试」轻量索引：每个 `scripts/*.py` 必须在此登记，并标明对应测试或手工/校验入口；每个 `tests/test_*.py` 必须在 [tests/README.md](../../../tests/README.md) 登记。脚本完整参数与协议细节查
  `python3 scripts/<脚本> --help` 或对应主题 reference。

脚本专题补充说明（活动/进化工具、模拟器求解参数）与仓库目录/模拟器文件表见 [仓库目录与补充说明](repo-reference.md)。

## 问题关键词快速定位

| 关键词 / 问题 | 优先查看 | 对应测试 |
| --- | --- | --- |
| 天赋培养、经验池、升级、经验果转换 | `scripts/aoqi-cultivate.py` | `tests/test_aoqi_cultivate.py` |
| 自动培养、帕累托、培养策略契约、短批次、金币天赋目标值、无用精灵卸下星神 | `scripts/aoqi-cultivate-pareto.py`、`scripts/aoqi-cultivation-policy.py`、`scripts/aoqi-cultivate-pareto-auto.py`、`scripts/aoqi-cultivate-unload.py` | `tests/test_aoqi_cultivate_pareto.py`、`tests/test_aoqi_cultivation_policy.py`、`tests/test_aoqi_cultivate_pareto_auto.py`、`tests/test_aoqi_cultivate_unload.py` |
| 培养状态扫描、天赋/星神/星轮/元魂/专精/装备状态 | `scripts/aoqi-cultivation-scan.py` | `tests/test_aoqi_cultivation_scan.py` |
| 星神、星轮、星神推荐与红色星神选择 | `scripts/aoqi-cultivate.py`、`scripts/aoqi-stargod-scan.py`、`scripts/aoqi-stargod-pareto.py` | `tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_stargod_scan.py`、`tests/test_aoqi_stargod_pareto.py` |
| 源兽神觉、徽章、专精、装备 | `scripts/aoqi-cultivate.py`、`scripts/aoqi-source-scan.py`、`scripts/aoqi-source-pareto.py` | `tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py`、`tests/test_aoqi_source_scan.py`、`tests/test_aoqi_source_pareto.py` |
| 活动领取、回归兑换、月福利、联盟商店、逐梦之途、永恒战场、离线阵容 | `scripts/aoqi-activity.py`、`scripts/aoqi-newbietraining.py`、`scripts/aoqi-eternalbattlefield.py`、`scripts/aoqi-urc.py`、`scripts/aoqi-reback-exchange-plan.py` | `tests/test_aoqi_activity.py`、`tests/test_aoqi_newbietraining.py`、`tests/test_aoqi_eternalbattlefield.py` |
| 精灵图鉴、获得方式、开启进化入口、图鉴入口活动不在线 | `scripts/aoqi-pet-dict.py` | `tests/test_aoqi_pet_dict.py` |
| 契约兽绑定、解绑、契约材料、金币契约费用 | `scripts/aoqi-contract.py` | `tests/test_aoqi_contract.py` |
| 每日签到、签到任选奖励、今日/本周活跃度奖励 | `scripts/aoqi-daily.py` | `tests/test_aoqi_daily.py` |
| 月福利中心日/周钻石任务、每日任务动作补齐 | `scripts/aoqi-diamond-task.py` | `tests/test_aoqi_diamond_task.py` |
| 荣誉勋章、成就等级奖励、荣誉等级奖励 | `scripts/aoqi-honor-medal.py` | `tests/test_aoqi_honor_medal.py` |
| 阵型方案列表、切换当前方案、重命名方案 | `scripts/aoqi-formation.py` | `tests/test_aoqi_formation.py` |
| 排位赛状态、守阵校验、匹配准备出战、单局排位、超时取消 | `scripts/aoqi-qualifying.py` | `tests/test_aoqi_qualifying.py` |
| 经典/传奇竞技场状态、对手守阵、单次挑战、排名达标奖励、次数与守阵门禁 | `scripts/aoqi-arena.py` | `tests/test_aoqi_arena.py` |
| 邮件、离线附件、一键领附件、标记已读、删除邮件 | `scripts/aoqi-mail.py` | `tests/test_aoqi_mail.py` |
| 精灵治疗、跟随精灵、修改精灵名 | `scripts/aoqi-pet-basic.py` | `tests/test_aoqi_pet_basic.py` |
| 精灵多形态切换、形态组、切换形态 | `scripts/aoqi-multiform.py` | `tests/test_aoqi_multiform.py` |
| VIP 每周礼包、VIP 每月礼包、礼包领取状态 | `scripts/aoqi-vipgift.py` | `tests/test_aoqi_vipgift.py` |
| 精灵皮肤、皮肤切换、体验卡、皮肤购买/兑换、分享奖励 | `scripts/aoqi-petskin.py` | `tests/test_aoqi_petskin.py` |
| 精灵领取、候选核验、进化、仓库取回、官方挑战攻略 | `scripts/aoqi-challenge-candidates.py`、`scripts/aoqi-claim-check.py`、`scripts/aoqi-claim-apply.py`、`scripts/aoqi-pet-evo.py` | `tests/test_aoqi_challenge_candidates.py`、`tests/test_aoqi_claim_check.py`、`tests/test_aoqi_claim_apply.py` |
| 挑战选哪个、公开候选池、获取方式分类、统一拥有统计、本地评分一致 | `scripts/export_challenge_pool.py`、`docs/challenge-rank.js`、`docs/owned.js` | `tests/test_challenge_picker.py` |
| 挑战瓶颈、失败培养计划、目标加权、桥接候选 | `scripts/aoqi-challenge-bridge.py`、`scripts/aoqi-cultivate-pareto.py`、`scripts/aoqi-newbietraining-loop.py` | `tests/test_aoqi_challenge_bridge.py`、`tests/test_aoqi_cultivate_pareto.py`、`tests/test_aoqi_newbietraining_loop.py` |
| 账号扫描、缓存刷新、拥有精灵、操作门禁 | `scripts/aoqi-scan.py`、`scripts/aoqi-refresh.py`、`scripts/aoqi-preclaim-refresh.py`、`scripts/aoqi-op-guard.py` | `tests/test_aoqi_scan.py`、`tests/test_aoqi_refresh.py`、`tests/test_aoqi_preclaim_refresh.py`、`tests/test_aoqi_op_guard.py` |
| 背包/仓库整理、模拟画像导出 | `scripts/aoqi-pet-organize.py`、`scripts/aoqi-sim-profile.py` | `tests/test_aoqi_pet_organize.py`、`tests/test_aoqi_sim_profile.py` |
| 官方进化配置生成、已建模 id 导出 | `scripts/fetch_h5_evo_config.py`、`scripts/export_modeled.py` | `tests/test_fetch_h5_evo_config.py`、`tests/test_export_modeled.py` |
| 挑战、本地确认、模拟器、求解器、战报回放门禁、开场动作解析 | `scripts/aoqi-challenge.py`、`scripts/aoqi-newbietraining-loop.py`、`sim/engine.py`、`sim/solve.py`（默认预剔除 transform 可达占位模型，输出 `blockReasons/candidateStats`）、`sim/confirm.py`（回放摘要强校验、关卡 `own_contracts` 校验）、`sim/replay_gate.py`（摘要含 `stage/battleLogSha256/profileFiles`、完整档案与 `own_contracts` 站位校验）、`sim/log_events.py` | `tests/test_aoqi_challenge.py`、`tests/test_sim.py`、`tests/test_sim_solve.py`、`tests/test_sim_confirm.py`、`tests/test_sim_replay_gate.py` |

## 脚本 → 测试索引

| 脚本 | 类型 | 用途 | 对应测试 / 入口 |
| --- | --- | --- | --- |
| `scripts/aoqi-activity.py` | 账号工具 | 活动奖励预览/领取：默认只读（`qjfk`/`yp-draw`/`yp-forge`/`yp-preorder`/`xnb-pass` 的 `1019_0 r=-26` 归类 `available=false` 且不报错），固定奖励 `--apply`，自选/兑换须配 `kind:select` 契约，写后刷新拥有缓存，拥有精灵缓存损坏/畸形/非法 raceId 标记不可用，结果 JSON 原子写入；回归签到只读预览与写后摘要均输出 `claimableDetails/rewardDesc/claimedDetails`（历史已领明细取 `go`），回归每日任务按任务类型输出 `taskProgress`（进度/已领档位/可领档位/下一档需求与奖励），回归回忆奖励 `reback-memory`（TAB1 `1039_5_0/1`）默认纳入检查并按 `pb` 逐项领取回读；回归签到第1天 `通灵师任选`（index=0）Choice 支持 `PetOpen`/`PetGain`，写前实时核对目标未拥有与官方 `evoType`，PetOpen 直接新获得串接 `1022_1` 并回读；详见[活动工具补充说明](repo-reference.md#活动工具) | `tests/test_aoqi_activity.py` |
| `scripts/aoqi-api.py` | 账号工具 | H5 接口统一包装：离线查接口目录、CDP 调用方法/读属性、等待回调；共享 `create_game_context/open_game_page`、`wait_aqlib_ready/launch_game_page`（Cookie/WebGL 预检与就绪超时）；资源加载与 WebGL 失败诊断；无头模式回退系统 Chromium、启用 SwiftShader 并校验 SocketClient 连接 | `tests/test_aoqi_api.py` |
| `scripts/aoqi-activity-config.py` | 账号工具 | 官方活动 JS 静态配置抓取与回归兑换表核对；支持离线 JS/URL 复算，结果仓库外 | `tests/test_aoqi_activity_config.py` |
| `scripts/aoqi-longtingxunli.py` | 账号工具 | 龙庭巡礼活动包装：`1008_20261231_ltxl_0_0/0_6` 状态与积分奖励、`1_1/1_2/1_3/1_6/1_7` 创建/解散/公开队伍/随机匹配/退出队伍、`1_8` 队伍挑战并等待 `1_10` 结果、`assist` 在同一页面会话内随机匹配后连续助战（`--count` 控制场次）；状态读取同时校验当前阵型全部灵初时代与门票数量；默认只读预览，`--apply --user-said` 才写并回读校验，积分奖励支持单档或 `all` 逐档领取、回读 `ps` 确认，结果仓库外 | `tests/test_aoqi_longtingxunli.py` |
| `scripts/aoqi-urc.py` | 账号工具 | 活跃福利 TAB1 签到送福利包装：`1019_0 {ai:5606}` 状态、`1019_1 {ai:5606,bi,ch,ci}` 领取/自选；第 2/7 天 SSS 精灵任选池按官方 `simpleParams` 顺序列出 16 个选项，拦截已拥有目标，`PetOpen/PetGain` 复用 `aoqi-pet-acquire-utils.py` 按官方 `evoType` 解析并串接 `1022_1`；写前实时刷新背包+仓库，写后回读 `b<bi>.oo` 与目标持有；默认只读，`--apply --user-said --select-task` 走 `kind:select` 门禁，结果仓库外 | `tests/test_aoqi_urc.py` |
| `scripts/aoqi-eternalbattlefield.py` | 账号工具 | 永恒战场活动包装：`1008_20240705_ebf0/ebf4/ebf7/ebf2` 状态、普通关卡挑战、周挑战与进度奖励；`--op info` 计划为只读 allowed 且强制忽略 `--apply`（不需要 `--user-said`）；默认只读预览，`--apply --user-said` 才写并回读校验，`claim-progress` 回包不确定时提示 ebf0 无已领核验字段且禁止自动重试，结果仓库外 | `tests/test_aoqi_eternalbattlefield.py` |
| `scripts/aoqi-challenge-bridge.py` | 账号工具（只读） | 挑战→培养桥接：读取培养状态、可选求解/确认/战报/候选目标，按 sid/同名映射阵容实例，输出 `confirmStatus`、`lineupPets`、`bottlenecks`、只读 `recommendedActions`、`nextCommand` 与刷新命令；schema `aoqi-challenge-bridge/1`，状态/面板新鲜度校验，输出仓库外 | `tests/test_aoqi_challenge_bridge.py` |
| `scripts/aoqi-challenge-candidates.py` | 账号工具 | 只读获取候选排行：分类评分，输出 `nextAction`/`recommendation`/`prereqChain`/`firstMissing`/`chainTruncated` 与 `prereqSummary`；官方进化配置名称 + raceId 双匹配前置（最多 16 层与节点状态，缺失降权）；`--bridge-file` 按 `stageId` 合并 `cultivationBridge` 并把未确认/无解细化为 `cultivate_for_stage`、`confirmed` 才给 `ready_to_challenge`；`schema /2` 图鉴多形态候选（规范 id/名称/缩略图、按图鉴 id 排除已拥有、缺字段标图鉴未收录并中性评分）；支持 `--challenges-only`、`--sort benefit\|priority`、`--evo-config-file`、`--stats-scope modern\|all`、`--prereq-filter all\|met\|actionable\|blocked\|check` | `tests/test_aoqi_challenge_candidates.py` |
| `scripts/aoqi-challenge-strategies.py` | 账号工具 | 官方通用挑战攻略 `1036_1` 只读解析与缺失精灵可获取判定；不发送 `1036_5/6/7` 写命令 | `tests/test_aoqi_challenge_strategies.py` |
| `scripts/aoqi-challenge.py` | 账号工具 | 单次挑战闭环：`preview` 只读预览，`apply` 需计划指纹与用户确认原话，只发送一次、不重试；输出共享 `battleLogReport`（单精灵输出/承伤/死亡/复活/存活统计），`--battle-log-out` 拒绝仓库内/已有文件/与 `--out` 同路径 | `tests/test_aoqi_challenge.py` |
| `scripts/aoqi-claim-apply.py` | 账号工具 | 活动精灵领取/进化 `1022_1` 包装：默认预览，`--apply` 需已批准活动列表与用户原话，逐只写入并回读；共用写响应分类、刷新助手与不确定写两态统计/告警，回读确认（`verifiedByReadback`），结果 JSON 原子写入（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_claim_apply.py` |
| `scripts/aoqi-claim-check.py` | 账号工具 | 只读核验直接领取候选的活动状态、前置形态与进化路线，输出证据与可领取判定 | `tests/test_aoqi_claim_check.py` |
| `scripts/aoqi-contract.py` | 账号工具 | 契约兽绑定/解绑：默认只读；绑定仅走金币路线、不自动补钻，写前重读、写后双向校验 | `tests/test_aoqi_contract.py` |
| `scripts/aoqi-daily.py` | 账号工具 | 每日签到与每日/周活跃固定奖励：默认只读（读取签到/活跃状态时等待 `PetDataService.petPackageDate` 就绪并注入 `PET_DATA_HYDRATION_JS`），`--apply --user-said` 才写；拥有精灵缓存损坏/畸形/非法 raceId 标记不可用；`--op claim` 只领固定奖励并列出 `needsSelect`（签到固定奖励 `1019_1 {ai,bi,ci}`）；`--op select` 为签到任选标准包装（神运极品 `checkPetIsReachCombo` 在 `PetDataService` 水合后重试等待配置服务就绪）：奇数天 `1019_1 {ai,bi,ch,ci}`（80 精灵+index 80 材料补偿；全部 1019_1 按官方 `ClientSA.requestR` 用 `ActUtil.getNewChangeSetId()` 生成 `ci`），PetOpen/PetGain 写前实时读取背包+仓库刷新拥有缓存（等待 `PetDataService.petPackageDate` 就绪，失败零写入中止），PetOpen 按 `pet-evo-config.json` 的 `evoType` 与实时前置（自动选择或 `--select-prereq-id`）在 `1019_1` 后串接 `1022_1` 完成实际获得，写后校验 `bX.oo`、`pg=true` 与实时持有；偶数天神运极品走官方 StrengthenCombo `1019_1 {ai,bi,ch:0,pi,ci}`/材料补偿 `{ch:1,pi:-1,ci}`，写前要求目标 `reachCombo` 明确为 `false`、写后必须 `true`，需 `kind:select` 契约 `--select-task` 与 `--select-choice`，神运极品另需 `--select-pet-id`，`--select-option` 与 `--select-race` 组合可自动补全 `selectedRaceId`；状态仅保留 `optionCount`，选项表仅 select 计划生成 | `tests/test_aoqi_daily.py` |
| `scripts/aoqi-formation.py` | 账号工具 | 阵型方案列表/切换/改名：默认只读，写操作需 `--apply --user-said`，写后回读当前方案 | `tests/test_aoqi_formation.py` |
| `scripts/aoqi-qualifying.py` | 账号工具 | 排位赛单局：默认只读预览；`--apply --user-said` 才匹配 `16_6_5`→准备 `16_6_7`→等待 `16_6_12`→回读 `16_6_0`，开放时间/冷却/守阵阻断，守阵上阵数/空位/重复槽位与对手强度非阻断告警（`strengthComparison.basis`），共享战斗摘要 `battleSummary` 与结算实战对比 `actualBattleComparison`（控制台单次输出），`--battle-log-out` 原始日志（拒绝覆盖与写失败容错，仅结算缺 `br` 时提示），超时自动取消/认输清理与 `cleanupStatus`，不自动改守阵 | `tests/test_aoqi_qualifying.py` |
| `scripts/aoqi-arena.py` | 账号工具 | 经典/传奇竞技场（ArenaV3）：`16_24_A` 状态解析（战区/排名/剩余次数/可见对手）、`16_24_F` 对手守阵只读查看、`16_24_E` 单次挑战、`16_24_K` 排名达标奖励领取（按 `ppz` 与当前赛季最高排名判断）；默认只读预览，`--apply --user-said` 写前重读并校验已入战区/已设守阵/剩余次数/目标在对手列表或奖励可领，写后回读次数/排名/已领标记；战报 `br` 可单独落盘，结果仓库外 | `tests/test_aoqi_arena.py` |
| `scripts/aoqi-mail.py` | 账号工具 | 邮件与离线附件查询/领取/已读/删除：默认只读，分批处理，部分成功即停并回读 | `tests/test_aoqi_mail.py` |
| `scripts/aoqi-pet-basic.py` | 账号工具 | 精灵治疗/跟随/改名：默认只读，VIP/金币费用计算与写后回读 | `tests/test_aoqi_pet_basic.py` |
| `scripts/aoqi-multiform.py` | 账号工具 | 精灵多形态组查询与切换：校验同组与非租借，写前重读、写后双回读 | `tests/test_aoqi_multiform.py` |
| `scripts/aoqi-vipgift.py` | 账号工具 | VIP 周/月礼包查询与领取：校验月礼包条件，默认只读，逐项回读、失败即停 | `tests/test_aoqi_vipgift.py` |
| `scripts/aoqi-petskin.py` | 账号工具 | 精灵皮肤查询/切换/试用/购买/兑换/分享：校验状态与余额材料，写后回读 | `tests/test_aoqi_petskin.py` |
| `scripts/aoqi-exchange-policy.py` | 公共模块（只读） | 账号级禁换策略单一事实源：按奖励名称与材料 key 定义全局禁换清单（金币 `8:1`、皮肤碎片 `4:3063`、神觉水晶 `4:3092`、聚星精华 `4:2078`、经验元魂 `4:1384`、经验果按 `scripts/data/experience-fruits.json` 全量 key 与名称后缀、微灵星元 `138:90`、拓星精华 `4:3194`），提供 `forbidden_reason`/`annotate_item` 统一写入 `forbiddenReason`；Choice 任选项级标注与阻断（仅全部选项禁换时整项阻断，皮肤允许、皮肤碎片选项禁用），强化类商品兜底材料选项不误伤；供排位商店、月福利、联盟商店、回归兑换、四期宝库复用 | `tests/test_aoqi_exchange_policy.py` |
| `scripts/aoqi-cultivation-policy.py` | 公共模块（只读） | 培养策略单一事实源：`OBJECTIVES`、`RESOURCE_WEIGHTS`、`SUBSYSTEM_RESOURCE_KEYS/SUBSYSTEM_WEIGHTS`、`ACTION_RESOURCE_KEYS`、动作权重解析；统一目标/瓶颈/动作排序键，官方金币天赋/星神槽升级消耗与星神战力表；严格校验记录动作与加权明细（`validate_policy/validate_action/validate_record`） | `tests/test_aoqi_cultivation_policy.py` |
| `scripts/aoqi-cultivate-pareto-auto.py` | 账号工具 | 按帕累托前沿自动培养：短批次与检查点、同轮余额扣减、金币天赋默认目标 900 达到即停、阻断缓存与跨轮局部重扫 | `tests/test_aoqi_cultivate_pareto_auto.py` |
| `scripts/aoqi-cultivate-pareto.py` | 账号工具 | 基于账号实际状态计算培养帕累托前沿与下一步只读预览；进化链过滤、实例去重、缺口预检与动作排序；支持 `--goal-file`/`--goal-pet-ids` 目标加权（`challengeGoal`/`challengeRelevance` 与目标前沿排序） | `tests/test_aoqi_cultivate_pareto.py` |
| `scripts/aoqi-cultivate-unload.py` | 账号工具 | 针对无用精灵（默认进化前位/重复实例，可选 `--include-dominated`）批量卸下普通星神：仓库精灵跳过，万变格不可卸，专用背包满槽阻断；默认只读预览，`--apply` 写后回读 | `tests/test_aoqi_cultivate_unload.py` |
| `scripts/aoqi-cultivate.py` | 账号工具 | 单只精灵接口培养（等级/天赋/星神含专用背包解锁/星轮/源兽/元魂/专精/装备）：默认只读预览，`--apply` 写入并回读 | `tests/test_aoqi_cultivate.py`、`tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py` |
| `scripts/aoqi-cultivation-scan.py` | 账号工具 | 一次只读采集目标时代完整培养状态、余额与星神目录；支持 `pet_ids` 局部扫描与状态合并；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，失败写 `<out>.failed.json` 不覆盖主快照 | `tests/test_aoqi_cultivation_scan.py` |
| `scripts/aoqi-gui.py` | 本地可视化服务 | 本地可视化服务与 H5 固定操作流程支持；凭据默认读仓库上级 `.aoqi-login` 并兼容旧目录；登录复用共享 Chromium/SwiftShader 启动参数与 WebGL 预检 | `tests/test_aoqi_gui.py` |
| `scripts/aoqi-inventory.py` | 账号工具 | 只读查询经验果目录与账号材料库存，缺项显式报错 | `tests/test_aoqi_inventory.py` |
| `scripts/aoqi-diamond-task.py` | 账号工具 | 月福利中心日/周钻石任务与日常任务动作：`--op info` 只读 `1008_20170623_dt_0`，`--op claim-active` 领取 `dt_1/dt_2` 活跃奖励，`--op action` 支持联盟签到 `1015_1_2`、红钻签到 `88_66_2_3`、源兽之门 `2_36_8`、金豆树 `gbt_6`、星轮探险 `swa_0_1`、灵骑破封 `129_0_1`、农场收获 `nf_2/nf_3` 及 `all-daily` 跳过已完成任务；默认只读，`--apply --user-said --task` 才写，逐动作门禁与写后回读校验，结果仓库外 | `tests/test_aoqi_diamond_task.py` |
| `scripts/aoqi-monthly-welfare.py` | 账号工具 | 月福利中心商店查询/兑换：默认只读，`--apply` 走 `kind:select` 门禁并回读限购、货币与目标养成；接入共享账号级禁换策略 `aoqi-exchange-policy.py`（禁换项标记 `forbiddenReason`，Choice 选项级禁换并在总览透传 `forbiddenReason`，规划阶段硬阻断并在总览标注 `forbidden`）；共用写响应分类、刷新助手、JS 分类器片段与不确定写两态统计/告警，结果 JSON 原子写入，写后刷新拥有缓存（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_monthly_welfare.py` |
| `scripts/aoqi-league-shop.py` | 账号工具 | 联盟商店查询/兑换：校验联盟等级与限购，Choice 需 `kind:select` 契约；接入共享账号级禁换策略 `aoqi-exchange-policy.py`（禁换项标记 `forbiddenReason`，Choice 选项级禁换并在总览透传 `forbiddenReason`，规划阶段硬阻断并在总览标注 `forbidden`）；共用写响应分类、刷新助手、JS 分类器片段与不确定写两态统计/告警，结果 JSON 原子写入，写后回读并刷新拥有缓存（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_league_shop.py` |
| `scripts/aoqi-qualifying-shop.py` | 账号工具 | 排位赛兑换商店（统一商店框架 `1008_20260313_es_1/2`，`shopId=3`）接口包装：支持 Choice 任选（PetOpen/PetGain，按所选选项占用阻断，不因其它已拥有选项误阻断）与 CommonEnhancePrize 养成组合 11/91/31/41/92/34/84（满1条星迹可 `qty` 连续选多条未点亮普通链）；读取 `4:3247/3248` 库存、校验 `SAStar$` 解锁、限购与累计余额；默认只读预览，`--apply --task --user-said` 走 `kind:select` 门禁，写前刷新拥有缓存、写后回读并刷新，结果仓库外；接入共享账号级禁换策略 `aoqi-exchange-policy.py`（金币/皮肤碎片/神觉水晶/聚星精华/经验元魂/经验果/微灵星元/拓星精华按名称与材料 key 全局判定），规划阶段直接阻断；配置见 `scripts/data/qualifying-shop.json` | `tests/test_aoqi_qualifying_shop.py` |
| `scripts/aoqi-stargod-exchange.py` | 账号工具 | 兑换中心星神魔盒四页签（红换红/金换红/金换金/紫换金）只读概览与 `1008_20240301_shop_2` 兑换：默认只读预览，`--apply --task --user-said` 走 `kind:select` 门禁，校验目标/材料品质与限购、阻断钻石消耗，写前重读、写后轮询回读目标与材料及限购计数，共用写响应分类与不确定写两态统计，结果 JSON 原子写仓库外 | `tests/test_aoqi_stargod_exchange.py` |
| `scripts/aoqi-stargod-hunt.py` | 账号工具 | 星神猎取（猎星）包装：只读 `2_4_A` 解析五境界可用位与每日任务进度；支持单次 `2_4_B`、50连猎 `2_4_N`（×1/×10/×25）、神之境界五连猎 `2_4_T`（金币 80000，不含钻石入口）；默认只读预览，`--apply --task --user-said` 走 `kind:nurture` 门禁，校验境界与金币、写前重读、写后轮询回读金币与库存并汇总奖励，共用写响应分类与不确定写两态统计，结果 JSON 原子写仓库外 | `tests/test_aoqi_stargod_hunt.py` |
| `scripts/aoqi-honor-medal.py` | 账号工具 | 荣誉勋章/成就等级奖励查询与领取：未达成或已领取阻断，写后回读 | `tests/test_aoqi_honor_medal.py` |
| `scripts/aoqi-newbietraining-lineup.py` | 账号工具 | 逐梦之途离线阵容候选生成（纯只读）：按战力、属性与契约配对输出九槽候选，结果仓库外 | `tests/test_aoqi_newbietraining.py` |
| `scripts/aoqi-newbietraining-loop.py` | 账号工具 | 逐梦之途单命令挑战闭环：详见 [逐梦之途挑战参考](newbietraining-challenge.md)；缺面板/无解/确认失败时输出只读 `<out-dir>/cultivation-plan.json` 并记录 `cultivationPlanPath` | `tests/test_aoqi_newbietraining_loop.py` |
| `scripts/aoqi-newbietraining-fallback.py` | 账号工具 | 逐梦之途失败后本地回退校准与关卡草稿：详见 [逐梦之途挑战参考](newbietraining-challenge.md) | `tests/test_aoqi_newbietraining_fallback.py`、`tests/test_aoqi_newbietraining_fallback_cli.py` |
| `scripts/aoqi-newbietraining.py` | 账号工具 | 逐梦之途查询/领取/自动挑战与战报落盘：任务/关卡/进化配置/拥有快照走共享严格读取并校验结构，详见 [逐梦之途挑战参考](newbietraining-challenge.md) | `tests/test_aoqi_newbietraining.py`、`tests/test_aoqi_newbietraining_fallback.py` |
| `scripts/aoqi-op-guard.py` | 任务契约门禁 | 账号操作任务契约、状态核验与方案确认门禁（GUI/写操作前必须调用） | `tests/test_aoqi_op_guard.py` |
| `scripts/aoqi-password-exchange.py` | 账号工具 | 秘密口令兑换包装：默认只读核对库存，`--apply --user-said` 才单次发送并回读 | `tests/test_aoqi_password_exchange.py` |
| `scripts/aoqi-lingchuwen.py` | 账号工具 | 全民挑战·温（`5955`）活动包装：`--op info/fight/restart` 默认只读预览，`--apply --user-said` 才发送 `1019_1_0`/`1019_1_2` 并回读 `1019_0` 校验；`--op prepare` 本地只读预检：自动传入同目录 `aoqi-sim-profile` 的星神/星轨/元魂/效果档案并提示档案过期，候选池缺实际六维面板默认明确阻断并给出 `--panel-sids` 刷新命令（`--refresh-missing-panels` 自动定点刷新，`--allow-panel-fallback` 才允许回退图鉴基础值），候选池按实际面板/战力预筛 `--pool-top`，普通阵与合法契约配对并行求解比较（`--solve-jobs`，关卡已有 `own_contracts` 时只跑关卡固定配对且单配对由 solve 自动读取；求解限制 `--solve-max-evals/--solve-time-limit/--solve-progress-every/--solve-prune-assumption-uses/--solve-max-rounds` 与确认限制 `--confirm-max-evals/--confirm-time-limit/--confirm-progress-every` 透传（`build_solve_command`/`build_confirm_command` 构造实际命令与流式前缀，求解限制纳入缓存键；错误/超时/预算耗尽/未完成复评结果不落缓存，`prepare.confirm` 与成功摘要保留 `seed_sweep`/`evalGuard`/敏感性状态与 `policy`；`--policy`（默认 `column`）同时透传 solve/confirm 并纳入缓存键，求解子进程超时覆盖 `--solve-time-limit + 30`；确认命令透传与求解一致的 `--max-rounds`，非流式子进程超时按进程组清理，失败分类区分 `incomplete_seed_sweep` 与无解），默认按输入+模拟器哈希落 `--cache-dir` 缓存，`--no-solve-cache` 禁用），确认结果透出 `model_assumptions` 与实际出手缺口、`mismatchedPanels` 告警，阻断/确认失败时在 `prepare.blockReasons` 与顶层 `blockReasons` 写入结构化原因，输出写阵 `ps` 预览与下一步命令，默认产物落在仓库外 `../aoqi-lingchuwen-artifacts/`，内置每日 3 次胜场硬限制与同阵一次获胜即停策略；`--op calibrate --fight-file <fight输出>` 从 `writeResponse.br` 反推敌方站立/生命/初始气势与伤害样本（致死伤害反推攻击下界扣除攻击方 `battle_start` 增伤），从战报与拥有清单推导生效契约配对固化 `own_contracts`（站位不符写 `ownContractIssues`），`nextSteps.replayGate` 自动带全养成档案参数，写入 `calibratedFrom.fightFileSha256`，默认生成仓库外 `../aoqi-lingchuwen-artifacts/` 下的校准关卡和状态文件并给出回放/prepare 命令；单命令编排闭环用 `scripts/aoqi-lingchuwen-loop.py`；候选池与状态文件走共享严格读取 | `tests/test_aoqi_lingchuwen.py`、`tests/test_aoqi_lingchuwen_loop.py`；候选池与状态文件走共享严格读取 |
| `scripts/aoqi-lingchuwen-loop.py` | 账号工具 | 全民挑战·温单命令编排闭环：`info → prepare → set-formation → fight → calibrate → replay → …`；写操作必须 `--apply --user-said`，默认只读预览只跑 `info+prepare`；复用 `prepare` 的每日 3 胜场/确认门禁与 `sim/replay_gate.py`，失败自动校准并回放通过后再重新求解挑战，回放/确认/回读失败立即停止；子进程执行器逐行转发 `[progress]/[solve]/[confirm]` 进度行，超时按进程组清理整棵子进程树；透传 `--policy`，`prepare` 外层超时按候选数/`--solve-jobs` 波次与确认阶段估算；状态与每步 JSON 默认写仓库外 `../aoqi-lingchuwen-artifacts/loop/`（`--out-dir` 可覆盖） | `tests/test_aoqi_lingchuwen_loop.py` |
| `scripts/aoqi-pet-dict.py` | 账号工具 | 精灵图鉴获得方式只读查询与入口活动在线核验，区分离线/在线/已拥有/未核验 | `tests/test_aoqi_pet_dict.py` |
| `scripts/aoqi-pet-evo.py` | 账号工具 | 精灵进化/新获得 `1022_1` 包装：校验 `evoType`/前置，目标已拥有时拒绝重复规划进化或直接新获得，写前/写后刷新拥有缓存，复用共享写响应分类并支持回读确认成功；详见[精灵进化工具补充说明](repo-reference.md#精灵进化工具) | `tests/test_aoqi_pet_evo.py` |
| `scripts/aoqi-pet-move.py` | 账号工具 | 精灵背包/仓库互转包装：默认 `--direction pack` 取回背包（满包阻断），`--direction storage` 放回仓库；默认只读，`--apply --user-said` 写入并回读，输出不确定写两态计数与告警 | `tests/test_aoqi_pet_move.py` |
| `scripts/aoqi-pet-organize.py` | 账号工具 | 按时代整理精灵背包与仓库：默认只读预览，`--apply` 才移动 | `tests/test_aoqi_pet_organize.py` |
| `scripts/aoqi-preclaim-refresh.py` | 账号工具 | 领取前/写后拥有精灵刷新：只刷新身份字段，写前失败或快照异常拒绝领取，旧缓存损坏拒绝覆盖；拥有缓存与候选池改用 `aoqi-write-utils.py` 的原子写入（临时文件 + `fsync` + `os.replace`） | `tests/test_aoqi_preclaim_refresh.py` |
| `scripts/aoqi-reback-exchange-apply.py` | 账号工具 | 回归兑换+进化写包装：支持 PetOpen/PetGain/Choice（`--choice-race`）、PetOpen 的 evoType=3 有已拥有前置时优先 `1022_1 {pi:<前置实例>,ch:1}` 放入进化继承，无前置才直接新获得 `{pi:-1,ch:0}`、商品154 `--star-trace-count` 按未点亮普通星迹链连续兑换；`kind:select` 契约、刷新拥有缓存、逐笔发送并回读；执行中任一校验/门禁异常仍保留已完成项 outcomes 并继续写后回读/缓存刷新；共用写响应分类、刷新助手、兑换/进化 JS 分类器片段与不确定写两态统计/告警，`directNew` 兑换与 `1022_1` 固定 `predRace=0`，兑换前预校验/构造进化负载，兑换后进化未完成输出 `partialState` 恢复信息；接入共享账号级禁换策略 `aoqi-exchange-policy.py` 兜底阻断禁换商品；结果 JSON 原子写入，写后刷新失败进入 `cacheStale/warnings`（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_reback_exchange_apply.py` |
| `scripts/aoqi-reback-exchange-plan.py` | 账号工具 | 回归兑换只读可行组合规划：区分 PetOpen/PetGain/Choice，按前置拥有状态区分继承进化与无前置直接新获得，并标注 evoType=2 前置拥有与可获取状态 | `tests/test_aoqi_reback_exchange_plan.py` |
| `scripts/aoqi-refresh.py` | 账号工具 | 按需刷新规划器：检查缓存域新鲜度，只刷新缺失/过期域并输出最小扫描命令；panels 刷新成功后原子同步 `aoqi-sim-profile/panels.json` 与 `meta.json`，检测档案面板缺项/内容不一致 | `tests/test_aoqi_refresh.py` |
| `scripts/aoqi-relation.py` | 账号工具 | 精灵羁绊/团队信息、激活与阶段奖励：默认只读，写操作需确认与回读 | `tests/test_aoqi_relation.py` |
| `scripts/aoqi-scan.py` | 账号工具 | 按需扫描账号：记录契约关系并生成拥有/候选池/面板快照，排除未配对契约兽，缓存写仓库外；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，精灵枚举错误拒绝覆盖拥有缓存；无头登录复用共享 `launch_game_page` 并在异常时关闭浏览器；拥有缓存/候选池/面板/已建模清单损坏或结构非法直接报错并拒绝按空对象覆盖旧缓存；拥有缓存/候选池/面板/账号凭据改用 `aoqi-write-utils.py` 的原子写入（凭据默认存仓库上级 `.aoqi-login`，保持 600 权限，自动复制迁移旧仓库内凭据） | `tests/test_aoqi_scan.py` |
| `scripts/aoqi-sim-profile.py` | 账号工具 | 从培养/星神快照导出模拟器输入 panels/stargods/astrolabe/yuanhun/effects 到仓库外 | `tests/test_aoqi_sim_profile.py` |
| `scripts/aoqi-source-pareto.py` | 账号工具 | 基于实际源兽阶数与候选池计算神源兽任选帕累托前沿 | `tests/test_aoqi_source_pareto.py` |
| `scripts/aoqi-source-scan.py` | 账号工具 | 只读采集灵初/神运两时代源兽神觉状态到仓库外；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，失败写 `<out>.failed.json` 不覆盖主快照 | `tests/test_aoqi_source_scan.py` |
| `scripts/aoqi-stargod-pareto.py` | 账号工具 | 基于实际星神槽位、推荐缺口与库存计算红色星神帕累托前沿 | `tests/test_aoqi_stargod_pareto.py` |
| `scripts/aoqi-stargod-scan.py` | 账号工具 | 只读采集灵初/神运两时代星神槽位、推荐与库存到仓库外；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，失败写 `<out>.failed.json` 不覆盖主快照 | `tests/test_aoqi_stargod_scan.py` |
| `scripts/aoqi-pet-acquire-utils.py` | 公共获取工具 | `PetOpen`/`PetGain` 获取路线解析（官方 `evoType`/`cmdEvoId`/`requiredRaces`，目标已拥有阻断，`evoType=3` 有前置固定继承、无前置直接新获得）、`1022_1` 负载不变量校验、前置取回与进化 JS 模板（写前实时复核目标未拥有/前置实例与位置、写后按新增实例差异回读）、购买/领取后执行与写统计合并；供月福利、联盟商店、回归兑换等复用 | `tests/test_aoqi_pet_acquire_utils.py` |
| `scripts/aoqi-write-utils.py` | 公共写工具 | 账号脚本公共模块：原子文本/JSON 写入、写响应分类口径、刷新与严格退出码助手、不确定写两态统计/告警、仓库外路径校验、`parse_eras` 时代列表解析、`require_object_list` 对象列表严格校验、`load_json_file`/`load_json_object` 带路径严格 JSON 读取、`parse_int_list`/`parse_positive_int_list` 严格整数列表解析、`require_pet_records`/`merge_pet_scan_states` 精灵记录校验与局部重扫合并、`PET_DATA_HYDRATION_JS` 精灵配置补载与缓存重置 JS 助手 | `tests/test_aoqi_write_utils.py` |
| `scripts/archive_avatars.py` | 离线归档/导出 | 图鉴头像指纹抓取/构建脚本，支持离线缓存重建与原子 JSON 写入 | `tests/test_archive_scripts.py` |
| `scripts/archive_spirits.py` | 离线归档/导出 | 图鉴列表/分桶索引存档抓取/构建脚本，支持离线缓存重建与原子 JSON 写入 | `tests/test_archive_scripts.py` |
| `scripts/check_data.py` | 校验门禁 | 校验 JSON、站点引用、图鉴数据、技能契约与全 Markdown 过程套话 | `make data-check` |
| `scripts/check_repo_hygiene.py` | 校验门禁 | 仓库卫生与文档规范门禁：敏感文件、链接/锚点、模板、体积、索引、CI 与忽略规则 | `tests/test_check_repo_hygiene.py` |
| `scripts/run_tests.py` | 校验门禁 | 并行测试 runner：按文件大小调度并汇总耗时与结果，由 `make test` 调用 | `tests/test_check_repo_hygiene.py` |
| `scripts/export_modeled.py` | 离线归档/导出 | 从 `sim/models/` 导出已建模 id 列表到 `docs/data/modeled-sids.json` | `make data-check` |
| `scripts/export_challenge_pool.py` | 离线归档/导出 | 从公开图鉴/关卡/进化配置归档导出挑战候选池到 `docs/data/challenge-pool.json`（schema `/4`），含获取方式分类、本地建模标记、缩略图、前置 raceId、共享 `prereqNodes` 节点字典、多步前置链与截断标记、节点获取状态；导出与 `--check` 前校验 schema、唯一 id、节点引用、状态枚举与截断深度 | `tests/test_challenge_picker.py`、`make data-check` |
| `scripts/fetch_h5_evo_config.py` | 离线归档/导出 | 从官方 H5 配置离线生成 `docs/data/pet-evo-config.json`（evoType 与前置形态） | 手工归档工具（输出由 `check_data.py` 校验） |
| `scripts/fetch_h5_pet.py` | 离线归档/导出 | H5 精灵获取方式与进化链生成脚本，支持离线缓存重建与原子 JSON 写入；自动登录复用共享 `launch_game_page`，AQLib 就绪超时报错并关闭浏览器 | `tests/test_fetch_h5_evo_config.py` |
