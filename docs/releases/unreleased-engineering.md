# 未发布变更明细：工程与文档

返回变更记录：[CHANGELOG.md](../../CHANGELOG.md) · 账号与模拟明细：[unreleased.md](unreleased.md)

## 工程与文档
- 领取前拥有刷新修复：`scripts/aoqi-preclaim-refresh.py` 的实时拥有快照读取嵌入共享 `PET_DATA_HYDRATION_JS`，先加载 `petdata.json.aqz` 再读背包，并在等待超时错误中带上数据加载失败原因；修复新会话 `PetDataService._petData` 未初始化导致 `getMyPets` 报 `myPetArr` 未定义而阻断写前刷新，补 Node mock 测试。
- 挑战-培养桥接：新增只读 `scripts/aoqi-challenge-bridge.py`（schema `aoqi-challenge-bridge/1`），读取培养状态、可选求解/多 seed 确认/战报/候选目标，按模型 sid 或官方索引同名映射阵容实例，
  输出 `target`、`confirmStatus`、`lineupPets`、`bottlenecks`、只读 `recommendedActions`、`nextCommand` 与状态/面板刷新命令；培养状态过期时阻断动作，输出均写仓库外。
  `scripts/aoqi-cultivate-pareto.py` 新增 `--goal-file`/`--goal-pet-ids` 目标加权（`challengeGoal`/`challengeRelevance`、目标前沿排序，通用无目标输出不变）；
  `scripts/aoqi-challenge-candidates.py` 新增 `--bridge-file` 按 `stageId` 合并 `cultivationBridge`，未确认/无解细化为 `cultivate_for_stage`、`confirmed` 才给 `ready_to_challenge`；
  `scripts/aoqi-newbietraining-loop.py` 在缺面板/无解/确认失败时写出只读 `<out-dir>/cultivation-plan.json` 并记录 `cultivationPlanPath`，不发送培养写请求。
  新增 `tests/test_aoqi_challenge_bridge.py`，并补帕累托目标加权、候选桥接合并与闭环培养计划回归测试。
- 排位与共享无头登录收口：`scripts/aoqi-challenge.py` 的 `--battle-log-out` 在写占位前拒绝与 `--out` 同路径；
  `scripts/aoqi-qualifying.py` 控制台 `battleSummary`/`actualBattleComparison` 只打印一次，warning/error 统一结尾输出，
  `--battle-log-out` 缺 `br` 告警只在 `--apply` 收到结算时产生（预览/未结算不误报）；`scripts/aoqi-api.py` 新增
  `wait_aqlib_ready`/`launch_game_page`（共享 Chromium 回退、SwiftShader、Cookie、WebGL 预检与就绪超时，失败关闭浏览器），
  `scripts/aoqi-scan.py` 与 `scripts/fetch_h5_pet.py` 自动登录复用该 helper 并在异常时关闭浏览器；补同路径拒绝、单次输出/预览不误报、
  共享启动/超时与 GUI 登录 Cookie/失败关闭 context 断言。
- 排位赛单局与战报增强：`scripts/aoqi-challenge.py` 的 `build_battle_report` 为每个单位补
  `damageDealt/damageTaken/deathCount/deathTurns/reviveCount/reviveTurns/finalHp/aliveAtEnd`，输出 `topDamageUnits/topDamageTakenUnits`
  与命中双方 `sourceUnitId/targetUnitId`；`aoqi-challenge.py apply` 结果新增 `battleLogReport`；`scripts/aoqi-qualifying.py`
  的 `strengthComparison` 增加 `basis: defendFormation` 并改写按守阵/段位面板的口径，结算后按 `battleSummary.teams` 增加
  `actualBattleComparison`（`basis: battleReport`、`preMatchBasis`、战力/速度差与告警）；守阵检查补充 `emptySlotIndexes`、`duplicateSlotIds`
  与重复槽位非阻断警告，预览显示空位位置；`--battle-log-out` 新增与 `--out` 同路径拒绝、已有文件拒绝覆盖与写入失败仅记 warning 不阻断主结果；
  `scripts/aoqi-api.py` 抽取 `create_game_context/open_game_page` 供无头接口与 `scripts/aoqi-gui.py` 登录复用；同步更新
  `tests/test_aoqi_qualifying.py`、`tests/test_aoqi_challenge.py`、`tests/test_aoqi_api.py` 覆盖单精灵统计、`fr` 列表/对象、实战对比、
  重复槽位、日志覆盖/写失败容错与共享上下文 helper。
- 排位赛单局增强：`scripts/aoqi-challenge.py` 新增 `build_battle_report` 共享战斗摘要；`scripts/aoqi-qualifying.py` 输出
  `battleSummary`（双方阵容/战力/速度/存活、动作/回合、总伤害、最高单次、死亡与复活事件），`finishWait.finish` 剥离完整原始
  `br`，需要原始日志时用 `--battle-log-out` 另存到仓库外独立 JSON；`16_6_0` 守阵补 `slotCount/filledSlots/emptySlots`，
  `build_plan` 对守阵不足 7 格给出非阻断 `warnings`，预览打印守阵人数/战力/速度；匹配后输出 `strengthComparison`（战力/速度差、段位星差、
  越级/高战力非阻断告警，不自动取消）；认输清理不确定回包补告警并统一输出 `cleanupStatus`
  （`not_needed/cancel_ok/cancel_uncertain/cancel_failed/giveup_ok/giveup_uncertain/giveup_failed`）；`tests/test_aoqi_qualifying.py`
  补真实 `16_6_12` 脱敏夹具（`rec` 缺省 `newStar/newScore/nr`）、战斗摘要、强度对比、守阵告警、战斗日志剥离与清理状态测试。
- 浏览器启动统一：`scripts/aoqi-cultivate.py` 与 `scripts/aoqi-gui.py` 的 `find_chromium` 委托 `aoqi-api.py`；
  `scripts/aoqi-gui.py` 登录复用 `headless_launch_kwargs`（SwiftShader 参数）并在页面加载前 `probe_webgl` 预检，不可用直接报错；
  `tests/test_aoqi_cultivate.py`、`tests/test_aoqi_gui.py` 补共享 helper 参数与登录启动测试。
- 无头页面就绪与环境修复：`scripts/aoqi-api.py` 的 `READY_CHECK_JS` 增加
  `SocketClient._socketServerClient` 连接校验，未指定 Chromium 时按 `AOQI_CHROMIUM` → `/usr/local/bin/chromium` → 系统常见路径回退；
  无头启动参数启用 SwiftShader（`--use-gl=angle`、`--use-angle=swiftshader`、`--enable-unsafe-swiftshader`、`--ignore-gpu-blocklist`）
  并在加载前预检 WebGL；连接错误区分 CDP 失败与无头浏览器启动/加载失败；加载卡住诊断检查 WebGL 不可用，并识别
  `AQLib` 就绪但 `SocketClient` 未连接的状态；`scripts/aoqi-qualifying.py` 连接/读取失败时不再打印「排位状态：None」「当前可开赛」；
  `tests/test_aoqi_api.py`、`tests/test_aoqi_qualifying.py` 补对应回归测试。
- 排位赛单局包装：新增 `scripts/aoqi-qualifying.py`（协议 `16_6_0` 只读状态、`16_6_5/16_6_7` 匹配与准备、
  `16_6_11/16_6_12/16_6_13` 事件解析、`16_6_6/16_6_14` 超时清理），默认只读预览，`--apply --user-said` 才执行一局并回读
  `16_6_0` 校验战绩/段位/周进度；守阵缺失、非开放时间与匹配冷却阻断，不自动改守阵；结果只写仓库外；
  `tests/test_aoqi_qualifying.py` 覆盖归一化、阻断、JS 协议构造、Node mock 流程与 CLI 写门禁。
- 奥奇之星 `star-rank`（排位之星/战力之星/斗技之星/战场之星等，`1008_20260327_aqs_0/1/2`）：`scripts/aoqi-activity.py`
  只读解析全部 `act<id>` 进度与宝箱次数，`--apply` 逐活动领取进度奖励并开启宝箱后回读校验；`tests/test_aoqi_activity.py`
  覆盖 43 期配置、只读预览、进度+宝箱领取、无写请求与失败/回读失败路径。
- 小诺生日会福利中心 `xnb-pass`（`anniversarypass@20261127`，`1019_0/1019_1 ai=5924`）：`scripts/aoqi-activity.py` 支持只读进度/任务/
  30 档免费与付费奖励解析，`--apply` 领取免费固定材料、`--xnb-pass-include-paid` 在已购同心臻礼时领付费固定材料，第 30 档免费强化
  与付费任选走 `kind:select` 契约和 `--xnb-pass-*` 选择并回读校验；`tests/test_aoqi_activity.py` 覆盖规则配置、只读预览、固定领取、
  免费强化/补偿、满阶与未购拒绝。
- 挑战选择推荐：新增 `scripts/export_challenge_pool.py` 导出 `docs/data/challenge-pool.json`（复用 `aoqi-challenge-candidates.py` 获取方式分类与本地关卡匹配口径，
  `--check` 纳入 `make data-check`）；新增 `docs/challenge-rank.js`，`docs/owned.js` 在导入拥有清单后按账号本地计算并展示挑战优先候选、理由、下一步与筛选；
  `guides/pve.md`、`docs/data.js`、`docs/index.html`、`docs/owned.html` 与 `README.md` 同步入口与说明；`tests/test_challenge_picker.py` 校验导出过滤及 JS/Python 评分一致。
- 挑战推荐二期优化：网页默认按收益分排序，本地可执行性独立展示并可切换综合分排序或只看本地已建模；`docs/data/challenge-pool.json` 升至 `aoqi-challenge-pool/2`，
  精简冗余字段并补 `thumb` 与官方进化前置（读取 `pet-evo-config.json`），挑战进化/活动进化前置未拥有时标注并降权；新增「复制推荐给助手」按钮；
  `aoqi-challenge-candidates.py` 补 `--challenges-only`、`--sort` 与 `nextAction`/`recommendation` 输出；`tests/test_challenge_picker.py` 增加页面静态约束断言，
  `simulation-and-challenge.md` 补网页版与 CLI 分工。
- 挑战推荐三期优化：`docs/data/challenge-pool.json` 升至 `aoqi-challenge-pool/3`，进化类候选补 `prereqRaces` 与多步 `prereqChain`（节点含名称、raceId、图鉴 id、获取方式），
  未匹配官方配置时保留 `prereqKnown=false` 不猜测；网页本地模型筛选拆为「全部候选 / 仅本地可求解 / 已有本地模型」三档，职业/属性缺口统计增加
  「仅灵初/神运（默认）/ 全部拥有」口径切换，新增按名称或核心名搜索，前置展示展开最早缺失形态与图鉴链接；`aoqi-challenge-candidates.py` 补
  `--evo-config-file`、`--stats-scope`，按名称 + raceId 双匹配判断前置，缺失时 `nextAction=get_prerequisite` 并降权；`tests/test_challenge_picker.py`、
  `tests/test_aoqi_challenge_candidates.py` 覆盖新口径与前置链。
- 挑战推荐四期优化：`docs/data/challenge-pool.json` 升至 `aoqi-challenge-pool/4`，前置链节点抽为顶层共享 `prereqNodes` 字典去重，展开深度上限由 6 提至 16 并输出 `prereqChainTruncated` 截断标记，
  节点补充获取状态（旧时代/已下线/付费商城/获取方式待核对/图鉴未找到）；网页与 CLI 统一拥有统计口径（已拥有总数、图鉴匹配数、未匹配数，职业/属性只统计匹配公开图鉴的精灵），
  CLI 补 `prereqChain`/`firstMissing`/`chainTruncated` 并复用公开图鉴索引匹配；`tests/test_challenge_picker.py`、`tests/test_aoqi_challenge_candidates.py` 覆盖前置链深度/状态/截断与统计口径。
- 挑战推荐五期优化：`aoqi-challenge-candidates.py` 输出升至 `schema /2`，按公开图鉴拆分多形态候选（旧后缀与同时代近似错字归并）并补规范 `id`/名称/职业/属性/战力/缩略图，按图鉴 id 去重并排除已拥有，与网页候选集合一致；
  缺职业/属性/战力时理由改标「图鉴未收录」并保持中性分；新增 `prereqSummary` 前置状态分布（已满足/可补/已断/待核对）与 `--prereq-filter` 筛选；
  网页新增前置筛选、分布摘要、列表显示更多/收起与复制条数选择；`export_challenge_pool.py` 增加候选池 schema/唯一 id/节点引用/状态枚举/截断深度校验；
  `tests/test_challenge_picker.py`、`tests/test_aoqi_challenge_candidates.py` 补图鉴多形态、缺字段理由、候选池校验与 JS/Python 前置汇总一致测试。
- 原子写静态护栏全覆盖：`scripts/aoqi-op-guard.py` 任务契约保存、`scripts/aoqi-sim-profile.py` 六份导出 JSON、`scripts/archive_spirits.py` 分桶/索引/缓存 JSON、
  `scripts/export_modeled.py` 的 `modeled-sids.json` 全部改用 `WRITE_UTILS.atomic_write_json`；
  `tests/test_aoqi_write_utils.py` 静态护栏扩展为除写工具外全部脚本禁止 `open(..., 'w'/'a')` 文本直写与 `json.dump(`，并保留本地 JSON 助手和 JS 分类器占位符检查；新增培养写超时/缺 `r`/`$`、取回超时回读、整理 JS 异常回读、
  阵型/普通写/批量领取/自动挑战状态回读确认用例。
- 测试关键路径拆分：`tests/test_sim.py` 拆出求解器用例到 `tests/test_sim_solve.py` 与 `tests/test_sim_solve_own_file.py`，`tests/test_aoqi_newbietraining_fallback.py` 拆出日志观测/CLI 门禁用例到
  `tests/test_aoqi_newbietraining_fallback_cli.py`，拆分后的测试在 `make check` 中并行执行；
  `scripts/run_tests.py` 按测试文件大小降序提交大文件优先启动，`Makefile`、`tests/README.md` 与 `scripts-index.md` 同步登记。
- `make check` 与检查脚本加速：`Makefile` 新增 `CHECK_JOBS ?= 4` 并通过 `MAKEFLAGS` 并行执行 `lint/compile/js-check/data-check/hygiene/test`；
  `scripts/check_repo_hygiene.py` 在 git 仓库内用 `git grep -n -I` 扫描冲突标记并回退逐文件读取；`scripts/aoqi-newbietraining-fallback.py` 缓存 sid
  解析器、模型名索引、模型名映射与回放门禁加载，`tests/test_aoqi_newbietraining_fallback.py` 复用模块加载结果。
- 新增 `scripts/run_tests.py` 并行测试 runner：每个 `tests/test_*.py` 仍为独立 Python 进程，默认按 CPU 并行并输出逐文件耗时、失败输出与通过数汇总；`Makefile` 的 `test` 目标改为调用该 runner 并保留完整测试清单，`tests/README.md` 与
  `skills/aoqi-guide/references/scripts-index.md` 同步登记，`tests/test_check_repo_hygiene.py` 新增 runner 通过/失败汇总回归测试。
- 补充培养读取层与自动培养新回归测试：单只读取及回退、批量材料与名称缓存、静态配置缓存命中/失败不缓存/清空、装备定义静态缓存与宠物动态判定分离、批量调用 `call_batch` 写前写后读取与回读校验、`build_xt_request / build_batch_request / call_batch` 桥接、
  同轮余额 delta、
  星轮 2076/2078 与星迹未全亮预检、点亮后同轮突破、星轮按下一槽位 defineId 精确预检、源兽与元魂升级/觉醒消耗预检、装备升星金豆/经验与突破石预检、星神 step 等级与成本更新、阻断缓存永久态与资源不足区分、
  优先精灵排序、零写入 `stopReasons` 与阻断 `kind` 持久化。

## 工程与文档
- 未发布变更归档：`CHANGELOG.md` 的 `Unreleased` 长篇明细迁移至 `docs/releases/unreleased.md`，主变更记录保留按主题的摘要与明细链接，避免主文档体积触发体检提醒。
- 脚本文档拆分：`skills/aoqi-guide/references/scripts-index.md` 的「脚本补充说明」「目录与模拟器」移至新参考文档 `skills/aoqi-guide/references/repo-reference.md`，
  `SKILL.md` 登记新参考文档，主索引保留全部脚本登记表与问题关键词定位表。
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

- 不确定写两态统计与共享仓库外输出校验：`aoqi-write-utils.py` 新增 `summarize_write_counts`、`write_uncertainty_warnings` 与
  `assert_outside_repo`；`aoqi-claim-apply.py`、`aoqi-league-shop.py`、`aoqi-monthly-welfare.py`、`aoqi-reback-exchange-apply.py`
  与 `aoqi-pet-move.py` 统一输出 `ambiguousConfirmedWrite/ambiguousPendingWrite/verifiedByReadback`，并区分“已通过回读确认成功”与
  “未确认回包”告警；所有声明 `--out` 的账号脚本统一调用 `assert_outside_repo`（`aoqi-reback-exchange-plan.py` 由仅提示改为阻断，
  `aoqi-cultivate.py` 结果写入失败返回错误退出码）；新增 `tests/test_archive_scripts.py` 覆盖 `archive_spirits.py`、`archive_avatars.py`、
  `fetch_h5_pet.py` 的离线重建、缺失缓存退出码与原子失败清理。
