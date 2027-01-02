# 脚本与目录索引：账号与养成

返回主文档：[SKILL.md](../SKILL.md)

返回总索引：[脚本与目录索引](scripts-index.md)

## 账号与养成脚本

账号扫描、每日/活动操作、精灵养成与资源规划类脚本的用途和测试入口。

| 脚本 | 类型 | 用途 | 对应测试 / 入口 |
| --- | --- | --- | --- |
| `scripts/aoqi-next-step.py` | 账号工具（只读） | 「下一步」聚合器：读取 `aoqi-activity/1`、`aoqi-daily/1`、`aoqi-vipgift/1`、`aoqi-urc/1`、`aoqi-longtingxunli/1`、`aoqi-lingchuwen/1`、`aoqi-eternalbattlefield/1`、`aoqi-eternalbattlefield-shop/1` 只读快照，复用公共时间戳/上限校验；过期、无效或未提供来源不出建议并记入 `staleSources`/`errorSources`/`missingSources`；内层结构畸形 fail-closed 记入 `errorSources`/`warnings`（龙庭 `open`、全民挑战 `complete`、活跃奖品 `claimable`、VIP `canClaim`、龙庭奖励 `eligible/claimed` 必须为布尔，战场 `buffIds` 必须为整数），活动 `claimable` 兼容数组/标量并跳过 `available=false`，输出排序后的 `nextSteps`/`recommended` 且每条带只读 `suggestedCommand`；永恒战场尝试记录校验 schema/关卡键/条目/lastResult，`failed` 关卡只列 `blocked` 含伤害缺口，记录不可用同样阻断；战场商店校验 `snapshot.ok`/`after.ok` 并复核禁换、余量、`4:3237` 计价、余额与 `maxAffordableQty`；结果 JSON 只写仓库外（核心在 `aoqi/next_step.py`） | `tests/test_aoqi_next_step.py` |
| `scripts/aoqi-api.py` | 账号工具 | H5 接口统一包装：离线查接口目录、CDP 调用方法/读属性、等待回调；共享 `create_game_context/open_game_page`、`wait_aqlib_ready/launch_game_page`（Cookie/WebGL 预检与就绪超时）；资源加载与 WebGL 失败诊断；无头模式回退系统 Chromium、启用 SwiftShader 并校验 SocketClient 连接 | `tests/test_aoqi_api.py` |
| `scripts/aoqi-session.py` | 会话管理（CLI 入口，实现位于 `aoqi/session.py`） | 共享会话：`.aoqi-login/profile` 持久化 Chromium + CDP 9333，`ensure/status/stop` 启动/复用/停止，锁串行访问；`AQLibClient`/`aoqi-scan.py` 自动复用 | `tests/test_aoqi_session.py` |
| `scripts/aoqi-contract.py` | 账号工具 | 契约兽绑定/解绑：默认只读；绑定仅走金币路线、不自动补钻，写前重读、写后双向校验 | `tests/test_aoqi_contract.py` |
| `scripts/aoqi-daily.py` | 账号工具 | 每日签到与每日/周活跃固定奖励（核心解析/计划/JS 构造在 `aoqi/daily_core.py`，CLI 编排在 `aoqi/daily_cli.py`，脚本保留可注入 `load_api_module`、`main` 薄包装与静态转发）：默认只读（读取签到/活跃状态时等待 `PetDataService.petPackageDate` 就绪并注入 `PET_DATA_HYDRATION_JS`），`--apply --user-said` 才写；拥有精灵缓存损坏/畸形/非法 raceId 标记不可用；`--op claim` 只领固定奖励并列出 `needsSelect`（签到固定奖励 `1019_1 {ai,bi,ci}`）；`--op select` 为签到任选标准包装（神运极品 `checkPetIsReachCombo` 在 `PetDataService` 水合后重试等待配置服务就绪）：奇数天 `1019_1 {ai,bi,ch,ci}`（80 精灵+index 80 材料补偿；全部 1019_1 按官方 `ClientSA.requestR` 用 `ActUtil.getNewChangeSetId()` 生成 `ci`），PetOpen/PetGain 写前实时读取背包+仓库刷新拥有缓存（等待 `PetDataService.petPackageDate` 就绪，失败零写入中止），PetOpen 按 `pet-evo-config.json` 的 `evoType` 与实时前置（自动选择或 `--select-prereq-id`）在 `1019_1` 后串接 `1022_1` 完成实际获得，写后校验 `bX.oo`、`pg=true` 与实时持有；偶数天神运极品走官方 StrengthenCombo `1019_1 {ai,bi,ch:0,pi,ci}`/材料补偿 `{ch:1,pi:-1,ci}`，写前要求目标 `reachCombo` 明确为 `false`、写后必须 `true`，需 `kind:select` 契约 `--select-task` 与 `--select-choice`，神运极品另需 `--select-pet-id`，`--select-option` 与 `--select-race` 组合可自动补全 `selectedRaceId`；状态仅保留 `optionCount`，选项表仅 select 计划生成 | `tests/test_aoqi_daily.py` |
| `scripts/aoqi-formation.py` | 账号工具 | 阵型方案列表/切换/改名（核心协议/状态/计划/CLI 在 `aoqi/formation.py`，脚本保留可注入 API 入口与薄包装）：默认只读，写操作需 `--apply --user-said`，写后回读当前方案 | `tests/test_aoqi_formation.py` |
| `scripts/aoqi-qualifying.py` | 账号工具 | 排位赛单局：默认只读预览；`--apply --user-said` 才匹配 `16_6_5`→准备 `16_6_7`→等待 `16_6_12`→回读 `16_6_0`，开放时间/冷却/守阵阻断，守阵上阵数/空位/重复槽位与对手强度非阻断告警（`strengthComparison.basis`），共享战斗摘要 `battleSummary` 与结算实战对比 `actualBattleComparison`（控制台单次输出），`--battle-log-out` 原始日志（拒绝覆盖与写失败容错，仅结算缺 `br` 时提示），超时自动取消/认输清理与 `cleanupStatus`，不自动改守阵（核心在 `aoqi/qualifying.py`）| `tests/test_aoqi_qualifying.py` |
| `scripts/aoqi-arena.py` | 账号工具 | 核心迁入 `aoqi/arena.py`； 经典/传奇竞技场（ArenaV3）：`16_24_A` 状态解析（战区/排名/剩余次数/可见对手）、`16_24_F` 对手守阵只读查看、`16_24_E` 单次挑战、`16_24_K` 排名达标奖励领取（按 `ppz` 与当前赛季最高排名判断）；默认只读预览，`--apply --user-said` 写前重读并校验已入战区/已设守阵/剩余次数/目标在对手列表或奖励可领，写后回读次数/排名/已领标记；战报 `br` 可单独落盘，结果仓库外 | `tests/test_aoqi_arena.py` |
| `scripts/aoqi-mail.py` | 账号工具 | 邮件与离线附件查询/领取/已读/删除：默认只读，分批处理，部分成功即停并回读 | `tests/test_aoqi_mail.py` |
| `scripts/aoqi-pet-basic.py` | 账号工具 | 核心迁入 `aoqi/pet_basic.py`； 精灵治疗/跟随/改名：默认只读，VIP/金币费用计算与写后回读 | `tests/test_aoqi_pet_basic.py` |
| `scripts/aoqi-multiform.py` | 账号工具 | 精灵多形态组查询与切换（核心协议/状态/计划/CLI 在 `aoqi/multiform.py`，脚本保留可注入 API 入口与薄包装）：校验同组与非租借，写前重读、写后双回读 | `tests/test_aoqi_multiform.py` |
| `scripts/aoqi-vipgift.py` | 账号工具 | VIP 周/月礼包查询与领取（核心协议/状态/计划/CLI 在 `aoqi/vipgift.py`，脚本保留可注入 API 入口与薄包装）：校验月礼包条件，默认只读，逐项回读、失败即停 | `tests/test_aoqi_vipgift.py` |
| `scripts/aoqi-vipdiamond-events.py` | 账号工具 | 核心迁入 `aoqi/vipdiamond_events.py`；充VIP兑豪礼（`1008_20251031_cvg_0/1`：V币余额、指定精灵金钻极品 `id=0,ch=0,pi,bi=0`，30 V币限购 1，写前校验组合未达成）与组队兑钻花钻（`1008_20200302_hzz_0/1`：个人花钻 100 档源兽神觉满星 `index=2,ch=0,pi`、200 档精灵三选一 `index=3,ch`）；写前实时刷新背包+仓库/探测目标、`kind:select` 门禁（V币兑换另走 `check-exchange`），写后回读状态与目标持有/养成，结果仓库外 | `tests/test_aoqi_vipdiamond_events.py` |
| `scripts/aoqi-petskin.py` | 账号工具 | 精灵皮肤查询/切换/试用/购买/兑换/分享：校验状态与余额材料，写后回读（核心在 `aoqi/petskin.py`）| `tests/test_aoqi_petskin.py` |
| `scripts/aoqi-cultivate-pareto-auto.py` | 账号工具 | 核心在 `aoqi/cultivate_pareto_auto.py`，脚本仅静态转发入口，无动态加载；按帕累托前沿自动培养：短批次与检查点、同轮余额扣减、金币天赋默认目标 900 达到即停、阻断缓存与跨轮局部重扫 | `tests/test_aoqi_cultivate_pareto_auto.py` |
| `scripts/aoqi-cultivate-pareto.py` | 账号工具 | 基于账号实际状态计算培养帕累托前沿与下一步只读预览（核心实现位于 `aoqi/cultivate_pareto.py`，脚本仅静态转发入口）；进化链过滤、实例去重、缺口预检与动作排序；支持 `--goal-file`/`--goal-pet-ids` 目标加权（`challengeGoal`/`challengeRelevance` 与目标前沿排序） | `tests/test_aoqi_cultivate_pareto.py` |
| `scripts/aoqi-cultivate-unload.py` | 账号工具 | 核心在 `aoqi/cultivate_unload.py`，脚本仅静态转发入口，无动态加载；静态导入 `aoqi.cultivate`，无动态加载； 针对无用精灵（默认进化前位/重复实例，可选 `--include-dominated`）批量卸下普通星神：仓库精灵跳过，万变格不可卸，专用背包满槽阻断；默认只读预览，`--apply` 写后回读 | `tests/test_aoqi_cultivate_unload.py` |
| `scripts/aoqi-cultivate.py` | 账号工具 | 核心在 `aoqi/cultivate.py`，脚本仅静态转发入口； 单只精灵接口培养（等级/天赋/星神含专用背包解锁/星轮/源兽/元魂/专精/装备）：默认只读预览，`--apply` 写入并回读 | `tests/test_aoqi_cultivate.py`、`tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py` |
| `scripts/aoqi-cultivation-scan.py` | 账号工具 | 核心在 `aoqi/cultivation_scan.py`，脚本仅静态转发入口； 一次只读采集目标时代完整培养状态、余额与星神目录；支持 `pet_ids` 局部扫描与状态合并；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，失败写 `<out>.failed.json` 不覆盖主快照 | `tests/test_aoqi_cultivation_scan.py` |
| `scripts/aoqi-inventory.py` | 账号工具 | 只读查询经验果目录与账号材料库存，缺项显式报错 | `tests/test_aoqi_inventory.py` |
| `scripts/aoqi-diamond-task.py` | 账号工具 | 月福利中心日/周钻石任务与日常任务动作：`--op info` 只读 `1008_20170623_dt_0`，`--op claim-active` 领取 `dt_1/dt_2` 活跃奖励，`--op action` 支持联盟签到 `1015_1_2`、红钻签到 `88_66_2_3`、源兽之门 `2_36_8`、金豆树 `gbt_6`、星轮探险 `swa_0_1`、灵骑破封 `129_0_1`、农场收获 `nf_2/nf_3` 及 `all-daily` 跳过已完成任务；默认只读，`--apply --user-said --task` 才写，逐动作门禁与写后回读校验，结果仓库外 | `tests/test_aoqi_diamond_task.py` |
| `scripts/aoqi-honor-medal.py` | 账号工具 | 核心迁入 `aoqi/honor_medal.py`； 荣誉勋章/成就等级奖励查询与领取：未达成或已领取阻断，写请求由 `ActUtil.getNewChangeSetId()` 生成 `ci`，写后回读 | `tests/test_aoqi_honor_medal.py` |
| `scripts/aoqi-newbietraining-lineup.py` | 账号工具 | 核心迁入 `aoqi/newbietraining_lineup.py`；逐梦之途离线阵容候选生成（纯只读）：按战力、属性与契约配对输出九槽候选；显式披露仓库排除数量/raceId（仓库已拥有，取回背包重扫后可用，不是未拥有或不能用），`--include-ids` 命中仓库实例时提示先取回；结果仓库外 | `tests/test_aoqi_newbietraining.py` |
| `scripts/aoqi-newbietraining-loop.py` | 账号工具 | 逐梦之途单命令挑战闭环（核心工具/候选池与阵容转换/摘要/参数解析在 `aoqi/newbietraining_loop.py`，主循环在 `aoqi/newbietraining_loop_runner.py`，脚本保留 loader、门禁包装与注入薄包装）：详见 [逐梦之途挑战参考](newbietraining-challenge.md)；缺面板/无解/确认失败时输出只读 `<out-dir>/cultivation-plan.json` 并记录 `cultivationPlanPath` | `tests/test_aoqi_newbietraining_loop.py` |
| `scripts/aoqi-newbietraining-fallback.py` | 账号工具 | 逐梦之途失败后本地回退校准与关卡草稿（核心在 `aoqi/newbietraining_fallback.py`，战报反推与起始生命对齐在 `aoqi/newbietraining_battle_infer.py`，脚本仅静态转发入口）：详见 [逐梦之途挑战参考](newbietraining-challenge.md) | `tests/test_aoqi_newbietraining_fallback.py`、`tests/test_aoqi_newbietraining_fallback_cli.py` |
| `scripts/aoqi-password-exchange.py` | 账号工具 | 秘密口令兑换包装：默认只读核对库存，`--apply --user-said` 才单次发送并回读 | `tests/test_aoqi_password_exchange.py` |
| `scripts/aoqi-pet-dict.py` | 账号工具 | 精灵图鉴获得方式只读查询与入口活动在线核验，区分离线/在线/已拥有/未核验 | `tests/test_aoqi_pet_dict.py` |
| `scripts/aoqi-pet-evo.py` | 账号工具 | 核心实现位于 `aoqi/pet_evo.py`，脚本仅静态转发入口；精灵进化/新获得 `1022_1` 包装：校验 `evoType`/前置，目标已拥有时拒绝重复规划进化或直接新获得，写前/写后刷新拥有缓存，复用共享写响应分类并支持回读确认成功；详见[精灵进化工具补充说明](repo-reference.md#精灵进化工具) | `tests/test_aoqi_pet_evo.py` |
| `scripts/aoqi-pet-move.py` | 账号工具 | 精灵背包/仓库互转包装（核心实现位于 `aoqi/pet_move.py`，脚本仅静态转发入口）：默认 `--direction pack` 取回背包（满包时先用 `--direction storage` 放回其他精灵腾位，再取回），`--direction storage` 放回仓库；默认只读，`--apply --user-said` 写入并回读，输出不确定写两态计数与告警；计算拥有/兑换/养成目标必须同时统计背包与仓库，不得只算背包 | `tests/test_aoqi_pet_move.py` |
| `scripts/aoqi-pet-organize.py` | 账号工具 | 按时代整理精灵背包与仓库：默认只读预览，`--apply` 才移动 | `tests/test_aoqi_pet_organize.py` |
| `scripts/aoqi-preclaim-refresh.py` | 账号工具 | 领取前/写后拥有精灵刷新：只刷新身份字段，写前失败或快照异常拒绝领取，旧缓存损坏拒绝覆盖；核心实现位于 `aoqi/preclaim.py`（图鉴匹配复用 `aoqi/pet_matching.py`），脚本仅静态转发入口；拥有缓存与候选池通过 `aoqi.write_utils` 原子写入（临时文件 + `fsync` + `os.replace`） | `tests/test_aoqi_preclaim_refresh.py` |
| `scripts/aoqi-refresh.py` | 账号工具 | 按需刷新规划器：检查缓存域新鲜度，只刷新缺失/过期域并输出最小扫描命令，`--cache-dir` 与养成档案同步强制仓库外；panels 刷新成功后原子同步 `aoqi-sim-profile/panels.json` 与 `meta.json`（双写失败回滚 panels，原文件不存在则删除新文件），同步前校验原档案 panels，检测档案面板缺项/内容不一致 | `tests/test_aoqi_refresh.py` |
| `scripts/aoqi-relation.py` | 账号工具 | 核心迁入 `aoqi/relation.py`；精灵羁绊/团队信息、激活与阶段奖励：默认只读，写操作需确认与回读 | `tests/test_aoqi_relation.py` |
| `scripts/aoqi-scan.py` | 账号工具 | 按需扫描账号（扫描 JS 模板与缓存/面板解析核心在 `aoqi/scan/` 子包（`core.py`/`plan.py`/`cache.py`），脚本保留凭据会话、索引读取与 CLI）：记录契约关系并生成拥有/候选池/面板快照，排除未配对契约兽，缓存写仓库外；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，枚举错误拒绝覆盖拥有缓存；默认复用共享登录页并通过跨进程使用锁扫描；损坏/非法缓存直接报错拒绝覆盖；缓存与凭据均原子写入（凭据仓库外 `.aoqi-login`、600 权限，兼容旧目录） | `tests/test_aoqi_scan.py` |
| `scripts/aoqi-sim-profile.py` | 账号工具 | 核心迁入 `aoqi/sim_profile.py`； 从培养/星神快照导出模拟器输入 panels/stargods/astrolabe/yuanhun/effects 到仓库外 sid 解析复用在 `aoqi.pet_matching`；| `tests/test_aoqi_sim_profile.py` |
| `scripts/aoqi-source-pareto.py` | 账号工具 | 基于实际源兽阶数与候选池计算神源兽任选帕累托前沿 | `tests/test_aoqi_source_pareto.py` |
| `scripts/aoqi-source-scan.py` | 账号工具 | 只读采集灵初/神运两时代源兽神觉状态到仓库外；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，失败写 `<out>.failed.json` 不覆盖主快照 | `tests/test_aoqi_source_scan.py` |
| `scripts/aoqi-stargod-pareto.py` | 账号工具 | 基于实际星神槽位、推荐缺口与库存计算红色星神帕累托前沿 | `tests/test_aoqi_stargod_pareto.py` |
| `scripts/aoqi-stargod-scan.py` | 账号工具 | 只读采集灵初/神运两时代星神槽位、推荐与库存到仓库外；单只精灵异常隔离，补载空 `PetDataService._petData` 并重置 `petBuild` 缓存，失败写 `<out>.failed.json` 不覆盖主快照 | `tests/test_aoqi_stargod_scan.py` |
