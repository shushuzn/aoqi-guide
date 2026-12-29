# 脚本与目录索引

返回主文档：[SKILL.md](../SKILL.md)

本文件维护「功能 → 脚本 → 测试」轻量索引：每个 `scripts/*.py` 必须在此登记，并标明对应测试或手工/校验入口；每个 `tests/test_*.py` 必须在 [tests/README.md](../../../tests/README.md) 登记。脚本完整参数与协议细节查
  `python3 scripts/<脚本> --help` 或对应主题 reference。

## 问题关键词快速定位

| 关键词 / 问题 | 优先查看 | 对应测试 |
| --- | --- | --- |
| 天赋培养、经验池、升级、经验果转换 | `scripts/aoqi-cultivate.py` | `tests/test_aoqi_cultivate.py` |
| 自动培养、帕累托、短批次、金币天赋目标值 | `scripts/aoqi-cultivate-pareto.py`、`scripts/aoqi-cultivate-pareto-auto.py` | `tests/test_aoqi_cultivate_pareto.py`、`tests/test_aoqi_cultivate_pareto_auto.py` |
| 培养状态扫描、天赋/星神/星轮/元魂/专精/装备状态 | `scripts/aoqi-cultivation-scan.py` | `tests/test_aoqi_cultivation_scan.py` |
| 星神、星轮、星神推荐与红色星神选择 | `scripts/aoqi-cultivate.py`、`scripts/aoqi-stargod-scan.py`、`scripts/aoqi-stargod-pareto.py` | `tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_stargod_scan.py`、`tests/test_aoqi_stargod_pareto.py` |
| 源兽神觉、徽章、专精、装备 | `scripts/aoqi-cultivate.py`、`scripts/aoqi-source-scan.py`、`scripts/aoqi-source-pareto.py` | `tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py`、`tests/test_aoqi_source_scan.py`、`tests/test_aoqi_source_pareto.py` |
| 活动领取、回归兑换、月福利、联盟商店、逐梦之途、离线阵容 | `scripts/aoqi-activity.py`、`scripts/aoqi-newbietraining.py`、`scripts/aoqi-reback-exchange-plan.py` | `tests/test_aoqi_activity.py`、`tests/test_aoqi_newbietraining.py` |
| 精灵图鉴、获得方式、开启进化入口、图鉴入口活动不在线 | `scripts/aoqi-pet-dict.py` | `tests/test_aoqi_pet_dict.py` |
| 契约兽绑定、解绑、契约材料、金币契约费用 | `scripts/aoqi-contract.py` | `tests/test_aoqi_contract.py` |
| 每日签到、签到固定奖励、今日/本周活跃度奖励 | `scripts/aoqi-daily.py` | `tests/test_aoqi_daily.py` |
| 荣誉勋章、成就等级奖励、荣誉等级奖励 | `scripts/aoqi-honor-medal.py` | `tests/test_aoqi_honor_medal.py` |
| 阵型方案列表、切换当前方案、重命名方案 | `scripts/aoqi-formation.py` | `tests/test_aoqi_formation.py` |
| 邮件、离线附件、一键领附件、标记已读、删除邮件 | `scripts/aoqi-mail.py` | `tests/test_aoqi_mail.py` |
| 精灵治疗、跟随精灵、修改精灵名 | `scripts/aoqi-pet-basic.py` | `tests/test_aoqi_pet_basic.py` |
| 精灵多形态切换、形态组、切换形态 | `scripts/aoqi-multiform.py` | `tests/test_aoqi_multiform.py` |
| VIP 每周礼包、VIP 每月礼包、礼包领取状态 | `scripts/aoqi-vipgift.py` | `tests/test_aoqi_vipgift.py` |
| 精灵皮肤、皮肤切换、体验卡、皮肤购买/兑换、分享奖励 | `scripts/aoqi-petskin.py` | `tests/test_aoqi_petskin.py` |
| 精灵领取、候选核验、进化、仓库取回、官方挑战攻略 | `scripts/aoqi-challenge-candidates.py`、`scripts/aoqi-claim-check.py`、`scripts/aoqi-claim-apply.py`、`scripts/aoqi-pet-evo.py` | `tests/test_aoqi_claim_check.py`、`tests/test_aoqi_claim_apply.py` |
| 账号扫描、缓存刷新、拥有精灵、操作门禁 | `scripts/aoqi-scan.py`、`scripts/aoqi-refresh.py`、`scripts/aoqi-preclaim-refresh.py`、`scripts/aoqi-op-guard.py` | `tests/test_aoqi_scan.py`、`tests/test_aoqi_refresh.py`、`tests/test_aoqi_preclaim_refresh.py`、`tests/test_aoqi_op_guard.py` |
| 背包/仓库整理、模拟画像导出 | `scripts/aoqi-pet-organize.py`、`scripts/aoqi-sim-profile.py` | `tests/test_aoqi_pet_organize.py`、`tests/test_aoqi_sim_profile.py` |
| 官方进化配置生成、已建模 id 导出 | `scripts/fetch_h5_evo_config.py`、`scripts/export_modeled.py` | `tests/test_fetch_h5_evo_config.py`、`tests/test_export_modeled.py` |
| 挑战、本地确认、模拟器、求解器、战报回放门禁 | `scripts/aoqi-challenge.py`、`scripts/aoqi-newbietraining-loop.py`、`sim/engine.py`、`sim/solve.py`、`sim/confirm.py` | `tests/test_aoqi_challenge.py`、`tests/test_sim.py`、`tests/test_sim_solve.py`、`tests/test_sim_confirm.py` |

## 脚本 → 测试索引

| 脚本 | 类型 | 用途 | 对应测试 / 入口 |
| --- | --- | --- | --- |
| `scripts/aoqi-activity.py` | 账号工具 | 活动奖励预览/领取：默认只读，固定奖励 `--apply`，自选/兑换须配 `kind:select` 契约，写后刷新拥有缓存，结果 JSON 原子写入；详见「活动工具补充说明」 | `tests/test_aoqi_activity.py` |
| `scripts/aoqi-api.py` | 账号工具 | H5 接口统一包装：离线查接口目录、CDP 调用方法/读属性、等待回调；资源加载失败重载诊断 | `tests/test_aoqi_api.py` |
| `scripts/aoqi-activity-config.py` | 账号工具 | 官方活动 JS 静态配置抓取与回归兑换表核对；支持离线 JS/URL 复算，结果仓库外 | `tests/test_aoqi_activity_config.py` |
| `scripts/aoqi-challenge-candidates.py` | 账号工具 | 只读获取候选排行：区分直接挑战/挑战进化/活动进化/直接领取并评分，仅用离线数据 | `tests/test_aoqi_challenge_candidates.py` |
| `scripts/aoqi-challenge-strategies.py` | 账号工具 | 官方通用挑战攻略 `1036_1` 只读解析与缺失精灵可获取判定；不发送 `1036_5/6/7` 写命令 | `tests/test_aoqi_challenge_strategies.py` |
| `scripts/aoqi-challenge.py` | 账号工具 | 单次挑战闭环：`preview` 只读预览，`apply` 需计划指纹与用户确认原话，只发送一次、不重试 | `tests/test_aoqi_challenge.py` |
| `scripts/aoqi-claim-apply.py` | 账号工具 | 活动精灵领取/进化 `1022_1` 包装：默认预览，`--apply` 需已批准活动列表与用户原话，逐只写入并回读；共用写响应分类、刷新助手与不确定写两态统计/告警，回读确认（`verifiedByReadback`），结果 JSON 原子写入（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_claim_apply.py` |
| `scripts/aoqi-claim-check.py` | 账号工具 | 只读核验直接领取候选的活动状态、前置形态与进化路线，输出证据与可领取判定 | `tests/test_aoqi_claim_check.py` |
| `scripts/aoqi-contract.py` | 账号工具 | 契约兽绑定/解绑：默认只读；绑定仅走金币路线、不自动补钻，写前重读、写后双向校验 | `tests/test_aoqi_contract.py` |
| `scripts/aoqi-daily.py` | 账号工具 | 每日签到与每日/周活跃固定奖励：默认只读，`--apply --user-said` 才写；任选仅标 `needsSelect` | `tests/test_aoqi_daily.py` |
| `scripts/aoqi-formation.py` | 账号工具 | 阵型方案列表/切换/改名：默认只读，写操作需 `--apply --user-said`，写后回读当前方案 | `tests/test_aoqi_formation.py` |
| `scripts/aoqi-mail.py` | 账号工具 | 邮件与离线附件查询/领取/已读/删除：默认只读，分批处理，部分成功即停并回读 | `tests/test_aoqi_mail.py` |
| `scripts/aoqi-pet-basic.py` | 账号工具 | 精灵治疗/跟随/改名：默认只读，VIP/金币费用计算与写后回读 | `tests/test_aoqi_pet_basic.py` |
| `scripts/aoqi-multiform.py` | 账号工具 | 精灵多形态组查询与切换：校验同组与非租借，写前重读、写后双回读 | `tests/test_aoqi_multiform.py` |
| `scripts/aoqi-vipgift.py` | 账号工具 | VIP 周/月礼包查询与领取：校验月礼包条件，默认只读，逐项回读、失败即停 | `tests/test_aoqi_vipgift.py` |
| `scripts/aoqi-petskin.py` | 账号工具 | 精灵皮肤查询/切换/试用/购买/兑换/分享：校验状态与余额材料，写后回读 | `tests/test_aoqi_petskin.py` |
| `scripts/aoqi-cultivate-pareto-auto.py` | 账号工具 | 按帕累托前沿自动培养：短批次与检查点、同轮余额扣减、金币天赋默认目标 900 达到即停、阻断缓存与跨轮局部重扫 | `tests/test_aoqi_cultivate_pareto_auto.py` |
| `scripts/aoqi-cultivate-pareto.py` | 账号工具 | 基于账号实际状态计算培养帕累托前沿与下一步只读预览；进化链过滤、实例去重、缺口预检与动作排序 | `tests/test_aoqi_cultivate_pareto.py` |
| `scripts/aoqi-cultivate.py` | 账号工具 | 单只精灵接口培养（等级/天赋/星神/星轮/源兽/元魂/专精/装备）：默认只读预览，`--apply` 写入并回读 | `tests/test_aoqi_cultivate.py`、`tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py` |
| `scripts/aoqi-cultivation-scan.py` | 账号工具 | 一次只读采集目标时代完整培养状态、余额与星神目录；支持 `pet_ids` 局部扫描与状态合并 | `tests/test_aoqi_cultivation_scan.py` |
| `scripts/aoqi-gui.py` | 本地可视化服务 | 本地可视化服务与 H5 固定操作流程支持 | `tests/test_aoqi_gui.py` |
| `scripts/aoqi-inventory.py` | 账号工具 | 只读查询经验果目录与账号材料库存，缺项显式报错 | `tests/test_aoqi_inventory.py` |
| `scripts/aoqi-monthly-welfare.py` | 账号工具 | 月福利中心商店查询/兑换：默认只读，`--apply` 走 `kind:select` 门禁并回读限购、货币与目标养成；共用写响应分类、刷新助手、JS 分类器片段与不确定写两态统计/告警，结果 JSON 原子写入，写后刷新拥有缓存（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_monthly_welfare.py` |
| `scripts/aoqi-league-shop.py` | 账号工具 | 联盟商店查询/兑换：校验联盟等级与限购，Choice 需 `kind:select` 契约，共用写响应分类、刷新助手、JS 分类器片段与不确定写两态统计/告警，结果 JSON 原子写入，写后回读并刷新拥有缓存（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_league_shop.py` |
| `scripts/aoqi-honor-medal.py` | 账号工具 | 荣誉勋章/成就等级奖励查询与领取：未达成或已领取阻断，写后回读 | `tests/test_aoqi_honor_medal.py` |
| `scripts/aoqi-newbietraining-lineup.py` | 账号工具 | 逐梦之途离线阵容候选生成（纯只读）：按战力、属性与契约配对输出九槽候选，结果仓库外 | `tests/test_aoqi_newbietraining.py` |
| `scripts/aoqi-newbietraining-loop.py` | 账号工具 | 逐梦之途单命令挑战闭环：详见 [逐梦之途挑战参考](newbietraining-challenge.md) | `tests/test_aoqi_newbietraining_loop.py` |
| `scripts/aoqi-newbietraining-fallback.py` | 账号工具 | 逐梦之途失败后本地回退校准与关卡草稿：详见 [逐梦之途挑战参考](newbietraining-challenge.md) | `tests/test_aoqi_newbietraining_fallback.py`、`tests/test_aoqi_newbietraining_fallback_cli.py` |
| `scripts/aoqi-newbietraining.py` | 账号工具 | 逐梦之途查询/领取/自动挑战与战报落盘：详见 [逐梦之途挑战参考](newbietraining-challenge.md) | `tests/test_aoqi_newbietraining.py`、`tests/test_aoqi_newbietraining_fallback.py` |
| `scripts/aoqi-op-guard.py` | 任务契约门禁 | 账号操作任务契约、状态核验与方案确认门禁（GUI/写操作前必须调用） | `tests/test_aoqi_op_guard.py` |
| `scripts/aoqi-password-exchange.py` | 账号工具 | 秘密口令兑换包装：默认只读核对库存，`--apply --user-said` 才单次发送并回读 | `tests/test_aoqi_password_exchange.py` |
| `scripts/aoqi-pet-dict.py` | 账号工具 | 精灵图鉴获得方式只读查询与入口活动在线核验，区分离线/在线/已拥有/未核验 | `tests/test_aoqi_pet_dict.py` |
| `scripts/aoqi-pet-evo.py` | 账号工具 | 精灵进化/新获得 `1022_1` 包装：校验 `evoType`/前置，写前/写后刷新拥有缓存，复用共享写响应分类并支持回读确认成功；详见「精灵进化工具补充说明」 | `tests/test_aoqi_pet_evo.py` |
| `scripts/aoqi-pet-move.py` | 账号工具 | 精灵仓库取回背包包装：默认只读，满包阻断，`--apply --user-said` 写入并回读，输出不确定写两态计数与告警 | `tests/test_aoqi_pet_move.py` |
| `scripts/aoqi-pet-organize.py` | 账号工具 | 按时代整理精灵背包与仓库：默认只读预览，`--apply` 才移动 | `tests/test_aoqi_pet_organize.py` |
| `scripts/aoqi-preclaim-refresh.py` | 账号工具 | 领取前/写后拥有精灵刷新：只刷新身份字段，写前失败或快照异常拒绝领取；拥有缓存与候选池改用 `aoqi-write-utils.py` 的原子写入（临时文件 + `fsync` + `os.replace`） | `tests/test_aoqi_preclaim_refresh.py` |
| `scripts/aoqi-reback-exchange-apply.py` | 账号工具 | 回归兑换+进化写包装：`kind:select` 契约、刷新拥有缓存、逐笔发送并回读；共用写响应分类、刷新助手、兑换/进化 JS 分类器片段与不确定写两态统计/告警，结果 JSON 原子写入，写后刷新失败进入 `cacheStale/warnings`（`--strict-refresh` 返回退出码 3） | `tests/test_aoqi_reback_exchange_apply.py` |
| `scripts/aoqi-reback-exchange-plan.py` | 账号工具 | 回归兑换只读可行组合规划：区分 PetOpen/PetGain、前置拥有与可获取状态 | `tests/test_aoqi_reback_exchange_plan.py` |
| `scripts/aoqi-refresh.py` | 账号工具 | 按需刷新规划器：检查缓存域新鲜度，只刷新缺失/过期域并输出最小扫描命令 | `tests/test_aoqi_refresh.py` |
| `scripts/aoqi-relation.py` | 账号工具 | 精灵羁绊/团队信息、激活与阶段奖励：默认只读，写操作需确认与回读 | `tests/test_aoqi_relation.py` |
| `scripts/aoqi-scan.py` | 账号工具 | 按需扫描账号：记录契约关系并生成拥有/候选池/面板快照，排除未配对契约兽，缓存写仓库外；拥有缓存/候选池/面板/账号凭据改用 `aoqi-write-utils.py` 的原子写入（凭据保持 600 权限） | `tests/test_aoqi_scan.py` |
| `scripts/aoqi-sim-profile.py` | 账号工具 | 从培养/星神快照导出模拟器输入 panels/stargods/astrolabe/yuanhun/effects 到仓库外 | `tests/test_aoqi_sim_profile.py` |
| `scripts/aoqi-source-pareto.py` | 账号工具 | 基于实际源兽阶数与候选池计算神源兽任选帕累托前沿 | `tests/test_aoqi_source_pareto.py` |
| `scripts/aoqi-source-scan.py` | 账号工具 | 只读采集灵初/神运两时代源兽神觉状态到仓库外 | `tests/test_aoqi_source_scan.py` |
| `scripts/aoqi-stargod-pareto.py` | 账号工具 | 基于实际星神槽位、推荐缺口与库存计算红色星神帕累托前沿 | `tests/test_aoqi_stargod_pareto.py` |
| `scripts/aoqi-stargod-scan.py` | 账号工具 | 只读采集灵初/神运两时代星神槽位、推荐与库存到仓库外 | `tests/test_aoqi_stargod_scan.py` |
| `scripts/aoqi-write-utils.py` | 公共写工具 | 账号写操作公共模块：原子文本/JSON 写入、写响应分类口径、刷新与严格退出码助手、不确定写两态统计/告警、仓库外路径校验 | `tests/test_aoqi_write_utils.py` |
| `scripts/archive_avatars.py` | 离线归档/导出 | 图鉴头像指纹抓取/构建脚本，支持离线缓存重建与原子 JSON 写入 | `tests/test_archive_scripts.py` |
| `scripts/archive_spirits.py` | 离线归档/导出 | 图鉴列表/分桶索引存档抓取/构建脚本，支持离线缓存重建与原子 JSON 写入 | `tests/test_archive_scripts.py` |
| `scripts/check_data.py` | 校验门禁 | 校验 JSON、站点引用、图鉴数据、技能契约与全 Markdown 过程套话 | `make data-check` |
| `scripts/check_repo_hygiene.py` | 校验门禁 | 仓库卫生与文档规范门禁：敏感文件、链接/锚点、模板、体积、索引、CI 与忽略规则 | `tests/test_check_repo_hygiene.py` |
| `scripts/run_tests.py` | 校验门禁 | 并行测试 runner：按文件大小调度并汇总耗时与结果，由 `make test` 调用 | `tests/test_check_repo_hygiene.py` |
| `scripts/export_modeled.py` | 离线归档/导出 | 从 `sim/models/` 导出已建模 id 列表到 `docs/data/modeled-sids.json` | `make data-check` |
| `scripts/fetch_h5_evo_config.py` | 离线归档/导出 | 从官方 H5 配置离线生成 `docs/data/pet-evo-config.json`（evoType 与前置形态） | 手工归档工具（输出由 `check_data.py` 校验） |
| `scripts/fetch_h5_pet.py` | 离线归档/导出 | H5 精灵获取方式与进化链生成脚本，支持离线缓存重建与原子 JSON 写入 | `tests/test_archive_scripts.py` |

## 脚本补充说明

### 活动工具

`scripts/aoqi-activity.py` 支持五日目标、回归签到与兑换、回归皮肤、年费预热、团队豪礼（含 PetPool 精灵池顺序、
`--qjfk-evolve [--qjfk-evolve-pet]` 领取前实例预检与同会话进化）等；默认只读，固定奖励 `--apply` 领取，自选/兑换须配
`kind:select` 已批准契约，成功/不确定写回包后刷新拥有缓存，摘要暴露
`writeAttempted/writeOk/ambiguousWrite/ambiguousConfirmedWrite/ambiguousPendingWrite` 并仅对未确认写给出 `verify` 待办；
PetOpen 进化 `1022_1` 超时/不确定后由写后背包/仓库回读判定 `verifiedByReadback`，回读证明进化完成时按成功处理并输出警告，
`--strict-refresh` 返回退出码 3。

### 精灵进化工具

`scripts/aoqi-pet-evo.py` 写前/写后刷新拥有缓存（`cacheStale/warnings`，`--strict-refresh` 返回退出码 3）；复用共享
`classifyWriteResp`（`requireR=true`）并统计 `writeAttempted/writeOk/ambiguousWrite`，超时/不确定写由写后背包/仓库回读证明进化完成时
按 `verifiedByReadback/ambiguousConfirmedByReadback` 确认成功并告警，结果 JSON 原子写入；`evaluate_evolve_state` 只读判定
`verdict=already_evolved|not_evolved|unknown` 供超时复核。

### 模拟器求解参数

`sim/solve.py` 支持 `--stargod-search` / `--astrolabe-search` 分别搜索星神槽位与星轨闪耀选择（均默认关闭，同时开启自动走
交替联合搜索），`--battle-seeds` 做最终候选多 seed 复评，`--seed-jobs` 指定并行复评进程数；`--summon-pair 召唤师sid:契约兽sid`
自动补入契约兽、固定 cell1=召唤师/cell2=契约兽并锁定搜索邻居/扰动/交叉，未显式 `--slots` 时上阵数为 `own_slots+1`。

## 目录与模拟器

| 路径 | 用途 |
| --- | --- |
| `guides/` | Markdown 攻略：新手、精灵与养成、PVE、PVP |
| `docs/` | GitHub Pages 静态站与生成数据（`docs/data/`） |
| `sim/schema.md` | 模型 JSON 顶层字段、引擎原生状态与通灵师 schema |
| `sim/schema-enums.md` | 模型 `on`/`cond`/`op`/`who` 枚举 |
| `sim/extending.md` | 引擎/求解器扩展流程与求解输出口径 |
| `sim/engine.py` | 固定种子概率战斗引擎与技能 op 集合 |
| `sim/models/<sid>.json` | 每只精灵一份独立模型文件 |
| `sim/stages/<stage>.json` | 关卡敌阵、规则、面板、模式（不含我方布阵或结论） |
| `sim/solve.py` | 布阵爬山求解器：外部候选池、实际面板、星神/星轨搜索与多 seed 复评；求解参数见「模拟器求解参数」 |
| `sim/stargod.py` | 星神模拟口径：己方属性已含在实际面板，按官方等级表接入开局气势与概率属性；星神副本池/重分配校验与审计 |
| `sim/enemy_build.py` | 敌方养成审计：汇总 `enemy_panel` 与战斗日志 `enemy_inference` 的采用字段、来源、样本数与 `unmodeled` 缺口，不做满配假设 |
| `sim/loadout.py` | 星轨（天迹星轮）与元魂等阶配置输出；星轨候选空间、方案替换 effects、合法性与审计 |
| `sim/confirm.py` | 多关本地确认门禁与结构化判定；`--battle-seeds` 多 seed 复评，`--jobs` 单进程内并行进程数；`--summon-pair 召唤师sid:契约兽sid [--slots N]` 补入契约兽并强制配对双方上阵且固定 cell1/cell2 |
| `sim/replay_gate.py` | 服务端战报回放门禁（初始气势/契约复生/进场生命/结果与主行动序列），退出码 0 通过 / 2 不一致 / 1 输入错误 |
| `tests/README.md` | 测试分层、主题说明与单独运行命令 |
