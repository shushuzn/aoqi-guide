# 变更记录

本项目变更按**重要里程碑**记录，不逐条罗列每个提交；具体细节以 `git log` 为准。正式版本从 `0.1.0` 起按语义化版本记录，尚未发布的变更维护在 `Unreleased` 段。较早条目见 [CHANGELOG-ARCHIVE.md](CHANGELOG-ARCHIVE.md)。

## [Unreleased]

- 模拟器拆分：`sim/engine.py` 收敛为门面（681 行），基础类型抽到 `engine_types.py`，操作符/条件/目标解析拆到 `engine_ops.py`，回合/伤害/运行拆到 `engine_turns.py`；`sim/solve.py` 的 CLI 编排迁到 `solve_cli.py`，结果判定与复评汇总迁到 `solve_verdict.py`。
- 公共核心继续下沉：`aoqi/compliance_guard.py` 承载门禁核心（`scripts/aoqi-compliance-guard.py` 变为薄包装），校准审计抽到 `calibration_audit.py`，`sim/replay_gate.py` 改为静态导入；`aoqi/activity_core.py` 的汇总迁到 `activity_summary.py`，`aoqi/seasonpves4.py` 的结果判定迁到 `seasonpves4_eval.py`，`aoqi/cultivate_pareto_auto.py` 的主循环/CLI 迁到 `cultivate_pareto_auto_run.py`。
- 新增架构约束门禁 `tests/test_architecture_guard.py`：禁止生产代码动态 importlib 加载、限制模块/函数行数并锁定已拆分边界。
- 逐梦自动挑战循环下沉至 `aoqi/newbietraining_auto.py`（1955→1407 行）。
- 下沉逐梦闭环 run_loop 至 `aoqi/newbietraining_loop_runner.py`（635→180 行），回退战报反推拆至 `aoqi/newbietraining_battle_infer.py`（2011→1331 行）。
- 活动 CLI 主流程下沉至 `aoqi/activity_cli.py`：脚本保留可注入 loader、QJFK 选择入口与 `main` 薄包装（539→374 行）。
- 阵型方案核心下沉至 `aoqi/formation.py`：状态/计划/CLI 下沉，脚本保留注入入口与薄包装（550→72 行）。
- VIP 礼包核心下沉至 `aoqi/vipgift.py`：协议/状态/计划/CLI 下沉，脚本保留注入入口与薄包装（573→72 行）。
- 精灵多形态核心下沉：将 `scripts/aoqi-multiform.py` 的读取/切换/回读 JS、状态归一、多形态切换计划、回包解析与 CLI `run_main` 迁入 `aoqi/multiform.py`，CLI 通过 `load_api` 注入 loader；脚本保留可注入 `load_api_module`、静态兼容导出与 `main` 薄包装，由 574 行收紧到约 75 行。
- 全民挑战·温校准与 CLI 下沉：将 `scripts/aoqi-lingchuwen.py` 的敌方观测校准解析、`run_calibrate` 与 `main` 迁入 `aoqi/lingchuwen_cli.py`，通过 `load_api`/`load_fallback` 注入 loader；脚本保留静态兼容导入、可注入 `load_api_module`/`load_fallback_module` 与薄包装，由 584 行收紧到约 124 行。
- 全民挑战·温闭环核心下沉：将 `scripts/aoqi-lingchuwen-loop.py` 的参数解析、子进程 JSON 执行/进度转发/超时进程组清理、候选计数、prepare 超时估算、状态机 `run_loop` 与 CLI `main` 迁入 `aoqi/lingchuwen_loop.py`；脚本保留静态兼容导出与入口薄包装，由 601 行收紧到约 39 行。
- 每日签到 CLI 下沉：将 `scripts/aoqi-daily.py` 的 `main` 参数校验、读写编排、门禁调用与结果输出迁入 `aoqi/daily_cli.py`，CLI 通过 `load_api`/`guard_select` 注入入口；脚本保留静态兼容导出、可注入 `load_api_module` 与 `main` 薄包装，由 691 行收紧到约 115 行。
- 神裁探秘 CLI 下沉：将 `scripts/aoqi-seasonpves4.py` 的 `main` 参数校验、在线读写编排与结果输出迁入 `aoqi/seasonpves4_cli.py`，CLI 入口通过 `load_api` 注入 API loader；脚本保留静态兼容导出、可注入 `load_api_module` 与 `main` 薄包装，由 681 行收紧到约 111 行。
- 账号扫描核心下沉：将 `scripts/aoqi-scan.py` 的扫描 JS 模板、时间/历史读取、面板归一、已知面板解析、`--need` 范围解析、JSON 缓存读取与面板合并迁入扫描子包 `aoqi/scan/`（`core.py` 核心、`plan.py` 候选与面板目标规划、`cache.py` 结果落盘与候选池重建）；脚本保留凭据/会话、索引与已建模清单读取、扫描执行与 CLI `main`，由 1069 行收紧到约 524 行。
- 逐梦之途闭环核心下沉：将 `scripts/aoqi-newbietraining-loop.py` 的仓库外路径校验、缓存摘要、消耗与候选池/阵容转换、命令执行、战报摘要、培养计划、solve 候选与参数解析迁入 `aoqi/newbietraining_loop.py`；脚本保留可注入 loader、`run_cmd` 兼容导出、回放门禁包装、`run_loop` 与 CLI `main`，由 1071 行收紧到约 635 行。
- 活动脚本去重收口：清理 `scripts/aoqi-activity.py` 中与 `aoqi/activity_core.py` 重复的规则装配、候选池初始化与静态表定义，仅保留原始说明、静态兼容导出、测试注入入口（QJFK 候选池/进化校验、选择门禁、API/刷新 loader）与 CLI `main`，由 780 行收紧到约 539 行。
- 活动脚本核心下沉：将 `scripts/aoqi-activity.py` 的活动规则装配、领取 JS 构造、汇总解析与选择契约配置迁入 `aoqi/activity_core.py`；脚本保留静态兼容导入、可注入入口与 CLI `main`，由 1768 行收紧到约 750 行。
- 官网精灵归档核心下沉：将 `scripts/archive_spirits.py` 的列表/图鉴/数值接口解析、头图抓取转换与归档构建迁入 `aoqi/spirits_archive.py`；脚本保留CLI 参数解析 `main` 与静态兼容导出，由 829 行收紧到约 229 行。
- VIP 兑豪礼/组队兑钻核心下沉：将 `scripts/aoqi-vipdiamond-events.py` 的协议常量、状态归一、个人花钻/V币兑换计划与命令/探测 JS 构造迁入 `aoqi/vipdiamond_events.py`；脚本保留可注入 API/拥有刷新入口、门禁与实时探测、写入编排、参数解析与 CLI `main`，由 657 行收紧到约 354 行。
- 外部阵容核对核心下沉：将 `scripts/aoqi-lineup-audit.py` 的图鉴目录构建、别名匹配/消歧、名单解析、仓库/背包拥有状态判定与目标前置隔离迁入 `aoqi/lineup_audit.py`；脚本保留参数解析、CLI `main` 与静态兼容导出，由 666 行收紧到约 108 行。
- 星神魔盒兑换核心下沉：将 `scripts/aoqi-stargod-exchange.py` 的页签目录、限购状态、兑换计划、读写 JS 模板与应用评估迁入 `aoqi/stargod_exchange.py`；脚本保留`guard_check`/`guard_step` 写操作门禁、`--apply --task --user-said` 编排与 CLI `main`，由 658 行收紧到约 186 行；不确定写静态护栏同步覆盖公共核心，更新架构测试与文档。
- 活跃福利签到核心下沉：将 `scripts/aoqi-urc.py` 的活动常量、TAB1 奖励目录、SSS 任选池、状态归一、任选计划、JS 构造与领取状态核验迁入 `aoqi/urc.py`；脚本保留可注入 API/拥有刷新/门禁入口、`apply_select` 写编排、参数解析与 CLI `main`，由 798 行收紧到约 441 行。
- 精灵羁绊/团队核心下沉：将 `scripts/aoqi-relation.py` 的 2_43 命令常量、状态归一、激活/战力验证/阶段领奖计划、JS 构造与写后回读核验迁入 `aoqi/relation.py`；脚本保留`load_api_module` 注入、参数解析、CLI `main` 与静态兼容导出，由 757 行收紧到约 244 行。
- 永恒战场核心下沉：将 `scripts/aoqi-eternalbattlefield.py` 的协议常量、战役状态解析、增益/挑战计划、状态与动作 JS 构造、战报/失败即停判定及尝试台账迁入 `aoqi/eternalbattlefield.py`；脚本保留`load_api_module` 注入、`build_parser`、CLI `main` 与静态兼容导出，由 878 行收紧到约 317 行。
- 通用精灵领取/进化核心下沉：将 `scripts/aoqi-claim-apply.py` 的活动目录、目标规格、快照/前置解析、计划、读写 JS 构造与回读核验迁入 `aoqi/claim_apply_core.py`；脚本保留`load_claim_check`/`load_api_module`/`load_refresh_module` 注入、写入编排、CLI `main` 与静态兼容导出，由 872 行收紧到约 310 行。
- 联盟商店核心下沉：将 `scripts/aoqi-league-shop.py` 的配置解析、限购/解锁快照归一、任选与养成计划、协议 JS 构造与刷新状态收口迁入 `aoqi/league_shop.py`；脚本保留写操作门禁、`--apply --user-said` 编排、CLI `main` 与静态兼容导出，由 1045 行收紧到约 363 行；测试任选元数据补丁同步到公共包，更新架构与门禁测试及文档。
- 月福利中心商店核心下沉：将 `scripts/aoqi-monthly-welfare.py` 的配置解析、快照归一、任选/养成计划、协议 JS 构造与刷新状态收口迁入 `aoqi/monthly_welfare.py`；脚本保留写操作门禁、`--apply --user-said` 编排、CLI `main` 与静态兼容导出，由 1146 行收紧到约 391 行；测试任选元数据补丁同步到公共包，更新架构与门禁测试及文档。
- 兑换中心商店核心下沉：将 `scripts/aoqi-exchangecenter-shop.py` 的 page7/8/9 目录加载、限购快照解析、购买计划、读写 JS 模板与应用结果评估迁入 `aoqi/exchangecenter_shop.py`；脚本保留写操作门禁、`--apply --user-said` 编排与 CLI `main`，由 695 行收紧到约 228 行。
- 逐梦之途离线阵容核心下沉：将 `scripts/aoqi-newbietraining-lineup.py` 的属性克制表、拥有/仓库快照归一、盟约配对、候选打分与计划构建迁入 `aoqi/newbietraining_lineup.py`；脚本保留CLI 参数解析 `main` 与静态兼容导出，由 760 行收紧到约 112 行。
- 排位赛商店核心下沉：将 `scripts/aoqi-s4-shop.py` 的 S4 赛季商店配置/状态解析、禁换与限购计划、协议 JS 构造迁入 `aoqi/s4_shop.py`；脚本保留`load_api_module`、写操作门禁、`--apply --task --user-said` 编排与 CLI `main`，由 746 行收紧到约 263 行。
- 排位赛兑换商店核心下沉公共包：将 `scripts/aoqi-qualifying-shop.py` 的商店配置解析、快照归一、任选/养成计划与读写 JS 构造迁入 `aoqi/qualifying_shop.py`；脚本保留写操作门禁、`--apply --user-said` 编排、CLI `main` 与静态兼容导出，由 919 行收紧到约 237 行。
- 永恒战场兑换商店核心下沉公共包：将 `scripts/aoqi-eternalbattlefield-shop.py` 的商店配置解析、状态/快照归一、限购与可兑换计划、读写 JS 构造与总览迁入 `aoqi/eternalbattlefield_shop.py`；脚本保留写操作门禁、`--apply --user-said` 编排、CLI `main` 与静态兼容导出，由 1151 行收紧到约 376 行。
- 本地可视化服务核心下沉公共包：将 `scripts/aoqi-gui.py` 的可视化会话、文本树定位、鼠标键盘动作、登录复用与 HTTP Handler 迁入 `aoqi/gui.py`；脚本保留原始接口说明、CLI `main` 与静态兼容导出，由 801 行收紧到约 109 行。
- 竞技场核心下沉公共包：将 `scripts/aoqi-arena.py` 的经典/传奇竞技场状态归一、计划、挑战/奖励 JS 构造与战报解析迁入 `aoqi/arena.py`；脚本保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 798 行收紧到约 401 行。
- 精灵基础操作核心下沉公共包：将 `scripts/aoqi-pet-basic.py` 的加载/跟随/治疗/查看/改名状态归一、计划、JS 构造与响应分类迁入 `aoqi/pet_basic.py`；脚本保留可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 803 行收紧到约 378 行。
- 灵初黑金但丁/星绛挑战核心下沉公共包：将 `scripts/aoqi-lingchu-challenge.py` 的状态解析、阵型与拥有校验、挑战/重置计划、协议 JS 构造、写后判定与下一步建议迁入 `aoqi/lingchu_challenge.py`；脚本保留CLI `main` 与静态兼容导出，由 715 行收紧到约 159 行。
- 禁果圣树核心下沉公共包：将 `scripts/aoqi-ss4-tree.py` 的配置校验、状态解析、升级/方案计划、读写 JS 构造与回读判定迁入 `aoqi/ss4_tree.py`；脚本保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 801 行收紧到约 199 行。
- 模拟器画像核心下沉公共包：将 `scripts/aoqi-sim-profile.py` 的面板/星神/星轨/元魂/效果配置解析、概率与标记汇总、账号快照导出迁入 `aoqi/sim_profile.py`；脚本保留CLI `main` 与静态兼容导出，由 807 行收紧到约 118 行。
- 荣誉勋章核心下沉公共包：将 `scripts/aoqi-honor-medal.py` 的荣誉值/成就状态概览、奖励解析、成就/等级领取计划、读写 JS 构造与回读校验迁入 `aoqi/honor_medal.py`；脚本仅保留协议说明、CLI `main` 与静态兼容导出，由 796 行收紧到约 228 行。
- 拆分脚本索引文档：将 `skills/aoqi-guide/references/scripts-index.md` 的 90 条脚本明细按活动/商店/挑战、账号/养成、公共模块/门禁/归档拆为 `index-activity.md`、`index-account.md`、`index-core.md`，主索引保留关键词快速定位与子索引导航；`check_repo_hygiene.py` 改为合并校验索引文档组，解除单文件 50KB 文档上限对索引维护的阻塞，并同步 SKILL 参考目录与回归测试。
- 钻石任务纯逻辑下沉公共包：将 `scripts/aoqi-diamond-task.py` 的任务状态归一、活跃领取/日常动作计划、读写 JS 构造与回包判定迁入 `aoqi/diamond_task.py`；脚本保留写操作门禁、实际发送/回读编排、可注入 `load_api_module` 与 CLI `main`，由 915 行收紧到约 450 行。
- 邮件接口核心下沉公共包：将 `scripts/aoqi-mail.py` 的邮件状态归一、附件解析、领取/已读/删除计划与读写 JS 构造迁入 `aoqi/mail.py`；脚本保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 894 行收紧到约 437 行。
- 契约兽核心下沉公共包：将 `scripts/aoqi-contract.py` 的状态解析、配对/绑定/解绑计划与读写 JS 构造迁入 `aoqi/contract.py`；脚本保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 899 行收紧到约 286 行。
- 下一步建议核心下沉公共包：将 `scripts/aoqi-next-step.py` 的来源新鲜度校验、账号快照收集、尝试台账与报告构建迁入 `aoqi/next_step.py`；脚本仅保留 CLI `main` 与静态兼容导出，由 969 行收紧到约 125 行。
- 活动静态数据拆分 JS 模板：将 `aoqi/activity_data.py` 中约 2640 行的 `ACTIVITY_JS_TEMPLATE` 拆到 `aoqi/activity_templates.py`，`activity_data.py` 保留规则表并静态再导出模板（由 3677 行收紧到约 1037 行），活动脚本与兼容属性不变；同步架构护栏测试与参考文档。
- 精灵皮肤核心下沉公共包：将 `scripts/aoqi-petskin.py` 的皮肤状态归一、选项/计划、读写 JS 构造、回包与回读解析迁入 `aoqi/petskin.py`；脚本保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 1329 行收紧到约 406 行。
- 排位赛核心下沉公共包：将 `scripts/aoqi-qualifying.py` 的状态解析、计划、JS 构造、对局流程、摘要与回读逻辑迁入 `aoqi/qualifying.py`；脚本保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 1421 行收紧到约 278 行。
- 每日签到/活跃核心下沉公共包：将 `scripts/aoqi-daily.py` 的每日状态解析、签到/领取/自选计划、读写 JS 构造与可领校验迁入 `aoqi/daily_core.py`；脚本保留原始模块说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 1431 行收紧到约 692 行。
- 龙庭巡礼核心下沉公共包：将 `scripts/aoqi-longtingxunli.py` 的状态解析、计划、JS 构造、结算评估与参数解析迁入 `aoqi/longtingxunli.py`；脚本仅保留原始模块说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 1435 行收紧到约 294 行。
- 全民挑战·温核心下沉公共包：将 `scripts/aoqi-lingchuwen.py` 的状态解析、计划、JS 构造、结算评估、候选池、求解/确认命令与 prepare 流程迁入 `aoqi/lingchuwen.py`；脚本仅保留原始模块说明、可注入 `load_api_module`/`load_fallback_module`、校准与 CLI 调度并静态转发，由 2009 行收紧到约 592 行。
- 神裁探秘核心下沉公共包：将 `scripts/aoqi-seasonpves4.py` 的状态解析、计划生成、JS 构造、结算评估、分页读取与写后回读编排迁入 `aoqi/seasonpves4.py`，改用静态 `challenge_policy` 导入；脚本仅保留原始模块说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，由 2506 行收紧到约 681 行。
- 通用精灵领取/进化 JS 模板下沉公共包：将 `scripts/aoqi-claim-apply.py` 的 `READ_JS_TEMPLATE` 与 `APPLY_JS_TEMPLATE`（约 315 行）拆入 `aoqi/claim_apply_templates.py`，脚本改为静态导入并保留全部原有属性；脚本由 1185 行收紧到约 872 行。
- 联盟商店 JS 模板下沉公共包：将 `scripts/aoqi-league-shop.py` 的 `READ_JS_TEMPLATE` 与 `BUY_JS_TEMPLATE`（约 625 行）拆入 `aoqi/league_shop_templates.py`，脚本改为静态导入并保留全部原有属性；脚本由 1670 行收紧到约 1045 行。
- 永恒战场商店 JS 模板下沉公共包：将 `scripts/aoqi-eternalbattlefield-shop.py` 的 `READ_JS_TEMPLATE` 与 `BUY_JS_TEMPLATE`（约 720 行）拆入 `aoqi/eternalbattlefield_shop_templates.py`，脚本改为静态导入并保留全部原有属性；脚本由 1869 行收紧到约 1151 行。
- 月福利中心商店 JS 模板下沉公共包：将 `scripts/aoqi-monthly-welfare.py` 的 `READ_JS_TEMPLATE` 与 `BUY_JS_TEMPLATE`（约 820 行）拆入 `aoqi/monthly_welfare_templates.py`，脚本改为静态导入并保留全部原有属性；脚本由 1965 行收紧到约 1146 行。
- 回归兑换 JS 模板下沉子模块：将 `aoqi/reback_exchange_apply.py` 的 `READ_JS_TEMPLATE` 与 `EXCHANGE_JS_TEMPLATE`（约 760 行）拆入 `aoqi/reback_exchange_templates.py`，主模块静态兼容导出，文件由 2021 行收敛到约 1260 行。
- 活动静态数据下沉公共包：将 `scripts/aoqi-activity.py` 的五日目标/回归签到/回归任务/回归皮肤/年费抽奖锻造预约/四期宝库/小诺通行证/奥奇之星等规则表、`AQSTAR_CONFIG` 与 2642 行 `ACTIVITY_JS_TEMPLATE` 迁入 `aoqi/activity_data.py`，活动脚本改为静态导入并保留全部原有属性；脚本由 5377 行收紧到约 1768 行。
- 逐梦之途核心拆分为职责子模块：从 `aoqi/newbietraining.py` 拆出 `aoqi/newbietraining_config.py`（默认路径、活动/命令常量、`ConfigError` 与地图进度解析）、`aoqi/newbietraining_js.py`（请求/领取/敌队/阵型 JS 构造）、`aoqi/newbietraining_formation.py`（阵型差异、契约校验与写后评估）、`aoqi/newbietraining_direct_failure.py`（失败上下文与回退编排）；主模块保留静态兼容导出与可 patch 的顶层符号，文件由 2834 行收敛到约 1955 行。
- 培养等级经验核心拆出：将 `aoqi/cultivate.py` 的等级/经验池升级、经验果目录/读取/转换计划与批量经验池读取迁入 `aoqi/cultivate_level.py`，将 `_extract_server_write_resp`/`call_service_write`/`merge_write_fields` 共享写响应助手迁入 `aoqi/cultivate_support.py`；主模块保留静态兼容导出，文件由约 855 行收敛到约 537 行。
- 培养核心天赋与星神子模块化：从 `aoqi/cultivate.py` 拆出 `aoqi/cultivate_talent.py`（金币天赋、天赋双星与钻石/金币读取）与 `aoqi/cultivate_stargod.py`（星神槽升级、装备/卸下与星神包解锁），`call_xt`/`_r_int_value` 下沉到 `aoqi/cultivate_support.py` 供天赋与共享链路复用；主模块保留静态兼容导出，文件由约 1820 行收敛到约 855 行。
- 培养核心继续按子系统拆分：从 `aoqi/cultivate.py` 拆出 `aoqi/cultivate_starwheel.py`（星轮点亮/闪耀/突破与星迹缓存）、`aoqi/cultivate_source.py`（源兽神觉升星/升阶）、`aoqi/cultivate_badge.py`（元魂升级/觉醒与徽记定义缓存）、`aoqi/cultivate_proficient.py`（专精选择/升级与配置缓存）；主模块保留静态兼容导出与共享缓存对象，文件由约 3200 行进一步收敛到约 1820 行。
- 培养核心拆分公共支持与装备子模块：将 `aoqi/cultivate.py` 中的共享接口读写、XT/批量请求、材料余额预取与材料名称缓存拆入 `aoqi/cultivate_support.py`，将装备（源兽）装配/升星/突破/吸收经验的读取、计划与写入回读拆入 `aoqi/cultivate_equipment.py`；`aoqi/cultivate.py` 通过静态导入兼容导出全部原有符号，保持缓存对象与脚本/测试调用口径不变，主文件由 4474 行收敛到约 3200 行。
- 星神批量卸下核心公共化：将 `scripts/aoqi-cultivate-unload.py` 的可卸槽位快照、无用精灵计划、逐槽批量卸载、结果组装与 CLI 迁入 `aoqi/cultivate_unload.py`，公共包内静态复用 `aoqi.cultivate`、`aoqi.cultivate_pareto` 与 `aoqi.write_utils`，原脚本收敛为静态转发入口；同步回归测试与索引文档。
- 自动培养循环核心公共化：将 `scripts/aoqi-cultivate-pareto-auto.py` 的自动培养动作上限分配、材料/余额预检、阻断缓存持久化、单轮/多轮循环、信号中断与 CLI 迁入 `aoqi/cultivate_pareto_auto.py`，公共包内静态复用 `aoqi.cultivate`、`aoqi.cultivate_pareto`、`aoqi.cultivation_scan`、`aoqi.cultivation_policy` 与 `aoqi.write_utils`，原脚本收敛为静态转发入口并显式转发测试所用私有助手；同步回归测试与索引文档。
- 培养与采集核心公共化：将 `scripts/aoqi-cultivate.py` 的全子系统培养规划/预览/写入/回读与 CLI 迁入 `aoqi/cultivate.py`，将 `scripts/aoqi-cultivation-scan.py` 的扫描 JS/状态解析/汇总与 CLI 迁入 `aoqi/cultivation_scan.py`，两个原脚本收敛为静态转发入口；`scripts/aoqi-cultivate-unload.py` 与 `scripts/aoqi-cultivate-pareto-auto.py` 改为静态导入公共模块并移除 `load_mod`/动态加载与 `importlib`，脚本层动态加载至此清零；服务引用扫描同步覆盖 `aoqi/` 公共包（排除包装自身），避免脚本迁入包后误报未引用服务，同步回归测试与索引文档。
- 回归兑换执行包装公共化：将 `scripts/aoqi-reback-exchange-apply.py` 的兑换/任选/养成规划、兑换后进化与取回流程、读写 JS 模板、门禁调用、写后回读校验与 CLI 迁入 `aoqi/reback_exchange_apply.py`，原脚本收敛为静态转发入口；`build_read_js`/`build_exchange_js` 增加可选 `shop_id`/`template` 参数，`scripts/aoqi-qualifying-shop.py` 改为静态复用该公共模块并传入排位商店参数，不再修改共享模板/商店 id，同时移除对执行脚本的动态加载与 `importlib`，同步回归测试与索引文档。
- 官方活动配置解析公共化：将 `scripts/aoqi-activity-config.py` 的官方活动 JS 资源抓取、商品对象解析、tier 归一化、与回归兑换静态表逐项比对及 CLI 迁入 `aoqi/activity_config.py`，原脚本收敛为静态转发入口；`scripts/aoqi-reback-exchange-apply.py` 改为静态导入 `aoqi.activity_config` 与 `aoqi.reback_exchange`，移除对活动/配置脚本的动态加载与 `importlib`，同步回归测试与索引文档。
- 逐梦之途接口核心公共化：将 `scripts/aoqi-newbietraining.py` 的查询/领取/自动挑战、阵型与战报解析、回退触发与 CLI 迁入 `aoqi/newbietraining.py`，原脚本收敛为静态转发入口并显式转发私有助手；`scripts/aoqi-newbietraining-loop.py` 改为静态导入 `aoqi.newbietraining` 并移除对应动态加载与 `importlib`，同步回归测试与索引文档。
- 回归兑换规则公共化：将 `scripts/aoqi-activity.py` 中的回归兑换商店静态配置、奖励元数据、拥有精灵缓存读取、可获取性标注与汇总（`REBACK_EXCHANGE_*`、`load_owned_races`、`annotate_exchange_offer`、`summarize_exchange_pets`、`annotate_reback_exchange`）迁入 `aoqi/reback_exchange.py`，活动脚本改为静态复用；`scripts/aoqi-reback-exchange-plan.py` 与 `scripts/aoqi-activity-config.py` 改为静态导入该公共模块并移除对活动脚本的动态加载与 `importlib`，同步回归测试与索引文档。
- 逐梦失败本地回退公共化：将 `scripts/aoqi-newbietraining-fallback.py` 的失败上下文解析、服务端日志校准、关卡草稿/面板模型严格读取、本地求解子进程与 CLI 迁入 `aoqi/newbietraining_fallback.py`，原脚本收敛为静态转发入口（显式转发私有助手）；`scripts/aoqi-lingchuwen.py` 改为静态导入 `aoqi.newbietraining_fallback` 并移除对应动态加载器与 `importlib`，同步回归测试与索引文档。
- 移除扫描脚本动态加载：`fetch_h5_pet.py` 改用 `aoqi.credentials` 凭据加载与 `aoqi.api_client`，`aoqi-sim-profile.py` 与 `aoqi-newbietraining-fallback.py` 改用 `aoqi.pet_matching.make_pet_sid_resolver`，`aoqi-gui.py` 改用 `aoqi.credentials.load_account_for_login_dir`，`aoqi-newbietraining-fallback.py` 同时静态导入 `sim.replay_gate`；四个脚本均移除 `importlib` 动态加载并同步回归测试。
- 单次挑战执行核心公共化：将 `scripts/aoqi-challenge.py` 的计划校验与指纹、确认门禁、单次发送、战报日志归一化/摘要与战报报告迁入 `aoqi/challenge.py`，脚本收敛为静态转发入口并保留私有 `_assert_outside_repo` 兼容；`scripts/aoqi-newbietraining.py`、`scripts/aoqi-newbietraining-loop.py`、`scripts/aoqi-qualifying.py` 改为静态导入 `aoqi.challenge`，移除对应动态加载，同步回归测试与索引文档。
- 百变阵加成与拥有契约关系公共化：将 `sim/affix.py`、`sim/owned_contracts.py` 核心迁入 `aoqi/affix.py`、`aoqi/owned_contracts.py`，原 `sim/` 文件保留静态兼容转发；`scripts/aoqi-lingchuwen.py` 与 `scripts/aoqi-lingchuwen-loop.py` 改为静态导入 `aoqi.affix` / `aoqi.owned_contracts`，移除对应动态加载并同步求解摘要缓存依赖与回归测试。
- 清理零调用动态加载器：移除 11 个账号/商店/同步脚本中已无调用点的通用 `load_module` / `_load_module` 定义与 `importlib.util` 导入（永恒战场商店、兑换中心商店、荣誉勋章、联盟商店、月卡福利、S4 商店、星神兑换、星神猎取、精灵周同步、URC、VIP 钻石活动）；新增 AST 回归护栏禁止脚本保留零调用动态加载器。
- 精灵进化接口包装公共化：将 `scripts/aoqi-pet-evo.py` 的官方进化配置校验、前置/目标实例规划、`1022_1` 调用 JS 构造、写后回读与拥有缓存刷新迁入 `aoqi/pet_evo.py`，脚本收敛为静态转发入口；`scripts/aoqi-daily.py` 改为静态导入 `aoqi.pet_evo` 并移除动态加载，同步回归测试与索引文档。
- 挑战候选收益排序公共化：将 `scripts/aoqi-challenge-candidates.py` 的候选分类/评分、图鉴与进化前置链匹配、桥接细化与 CLI 迁入 `aoqi/challenge_candidates.py`，脚本收敛为静态转发入口，并静态复用 `aoqi.spirits_index` 与 `aoqi.cultivation_policy`；`scripts/aoqi-pet-dict.py` 与 `scripts/export_challenge_pool.py` 改为静态导入 `aoqi.challenge_candidates`，移除动态加载与通用 `load_module`，同步回归测试与索引文档。
- 未引用 AQLib 服务统一包装公共化：将 `scripts/aoqi-service-content.py` 的接口目录/策略加载、全量策略覆盖校验、只读/写调用参数与任务契约门禁、JS 构造与 CLI 迁入 `aoqi/service_content.py`，脚本收敛为静态转发入口；写前任务契约校验改为直接复用 `aoqi.op_guard` 而不再启动 `aoqi-op-guard.py` 子进程；`scripts/aoqi-service-policy-sync.py` 改为静态导入 `aoqi.service_content`，同步回归测试与索引文档。
- 精灵背包/仓库互转公共化：将 `scripts/aoqi-pet-move.py` 的取回/放回协议构造、响应分类、回读校验、写前拥有刷新与 CLI 入口迁入 `aoqi/pet_move.py`，脚本收敛为静态转发入口；`scripts/aoqi-newbietraining-loop.py` 移除对 `aoqi-pet-move.py` 的动态加载，改为静态导入 `aoqi.pet_move`，同步回归测试与索引文档。
- 挑战-培养桥接公共化：将 `scripts/aoqi-challenge-bridge.py` 的只读桥接计划、sid/同名阵容映射、瓶颈排序、新鲜度校验与 CLI 入口迁入 `aoqi/challenge_bridge.py`，脚本收敛为静态转发入口（保留 `_int_list` 兼容转发）；`scripts/aoqi-newbietraining-loop.py` 移除对桥接脚本的动态加载，改为静态导入 `aoqi.challenge_bridge`，桥接模块内部静态复用 `aoqi.cultivate_pareto`，同步回归测试与索引文档。
- 培养帕累托分析公共化：将 `scripts/aoqi-cultivate-pareto.py` 的帕累托前沿、缺口/进化链分析、目标加权、状态新鲜度校验与 CLI 入口迁入 `aoqi/cultivate_pareto.py`，脚本收敛为静态转发入口（保留测试所用私有助手转发）；`scripts/aoqi-cultivate-unload.py`、`scripts/aoqi-cultivate-pareto-auto.py`、`scripts/aoqi-challenge-bridge.py` 移除对帕累托脚本的动态加载，改为静态导入 `aoqi.cultivate_pareto`（保留原可注入加载函数），同步回归测试与索引文档。
- 官方通用挑战攻略公共化：将 `scripts/aoqi-challenge-strategies.py` 的 1036_1 只读查询、阵容槽位解析、进化配置与缺失精灵可获取判定及 CLI 入口迁入 `aoqi/challenge_strategies.py`，脚本收敛为静态转发入口；`scripts/aoqi-newbietraining.py`、`scripts/aoqi-newbietraining-loop.py` 移除对攻略脚本的动态加载，改为静态导入 `aoqi.challenge_strategies`（保留原可注入加载函数），同步回归测试与索引文档。
- 领取状态只读核验公共化：将 `scripts/aoqi-claim-check.py` 的候选探针计划、只读判定、进化前置核验与 CLI 入口迁入 `aoqi/claim_check.py`，脚本收敛为静态转发入口；`aoqi-claim-apply.py`、`aoqi-reback-exchange-apply.py`、`aoqi-qualifying-shop.py`、`aoqi-pet-dict.py`、`aoqi-monthly-welfare.py`、`aoqi-league-shop.py`、`aoqi-eternalbattlefield-shop.py` 改为静态导入 `aoqi.claim_check`（保留原可注入包装函数），同步回归测试与索引文档。
- 拥有刷新与图鉴匹配公共化：将 `scripts/aoqi-preclaim-refresh.py` 的领取前/写后拥有精灵刷新核心迁入 `aoqi/preclaim.py`，脚本收敛为静态转发入口；将扫描器的图鉴名称/旧名/别名/属性消歧与近似匹配规则迁入 `aoqi/pet_matching.py`（索引路径可显式传入，`scripts/aoqi-scan.py` 保留带 `INDEX_FILE` 的兼容包装）；12 个领取/活动/商店/精灵脚本移除对 `aoqi-preclaim-refresh.py` 的动态加载，改为静态导入 `aoqi.preclaim`，同步回归测试与索引文档。
- 操作门禁核心迁入公共包：将 `scripts/aoqi-op-guard.py` 的任务契约/状态核验/方案确认/兑换确认校验与 CLI 解析迁入 `aoqi/op_guard.py`，脚本收敛为 CLI 与静态转发入口；`scripts/aoqi-challenge.py` 改为静态导入 `aoqi.op_guard` 校验 `guardTask`，`aoqi/shop_support.py` 的 `guard_check`/`guard_step` 改为直接调用包内校验而不再启动 `aoqi-op-guard.py` 子进程并保持原有退出文案；同步包共享/商店回归测试与索引文档，新增回归测试校验包边界且禁止动态加载门禁脚本。
- 接口客户端消费方静态化：51 个脚本移除按文件动态加载 `scripts/aoqi-api.py` 的模块加载器，统一静态导入 `aoqi.api_client`（共享登录会话与凭据默认走包内实现）；账号扫描、GUI、活动配置、商店/挑战/日常等包装保持原有测试可注入接口，新增回归测试禁止脚本再动态加载 `aoqi-api.py`。
- 共享会话与凭据核心迁入公共包：新增 `aoqi/credentials.py`（账号凭据读取/迁移、QQ 登录回调与 `h5_auth_sid` 重试换取）与 `aoqi/session.py`（共享 CDP 会话守护/锁/启停逻辑），`scripts/aoqi-session.py` 收敛为 CLI 入口；`scripts/aoqi-scan.py` 复用公共凭据/回调实现，`aoqi.api_client` 默认使用包内会话与凭据而无需运行时脚本加载器注入；公共包继续无 `importlib` 动态加载。
- 接口客户端核心迁入公共包：将 `scripts/aoqi-api.py` 的接口目录解析、请求构造、页面诊断、共享页面连接与 `AQLibClient` 迁入 `aoqi/api_client.py`，脚本仅保留 CLI 与账号扫描/共享会话加载器注入，公共包继续无 `importlib`/动态加载；新增包共享回归测试。
- 公共模块收口与旧入口清零：将无 I/O 的拥有精灵状态口径迁入 `aoqi/pet_status.py`，`aoqi-challenge-strategies.py`、`aoqi-lineup-audit.py` 改为静态导入并删除 `scripts/aoqi-pet-status-utils.py`；删除最后两个脚本兼容壳 `scripts/aoqi-local-confirm-gate.py`（改由 `python3 -m aoqi.local_confirm_gate` 直接提供 CLI）并同步测试与索引文档，新增回归测试校验包共享与旧入口不得复活。
- 兼容入口脚本清理：删除已迁入 `aoqi/` 公共包的 6 个脚本转发壳（`aoqi-write-utils.py`、`aoqi-challenge-policy.py`、`aoqi-cultivation-policy.py`、`aoqi-exchange-policy.py`、`aoqi-spirits-index.py`、`aoqi-pet-acquire-utils.py`）；`sim/owned_contracts.py` 改为静态导入 `aoqi.spirits_index`，相关测试改为直接导入 `aoqi.*`，新增回归测试禁止旧兼容入口复活，并同步脚本索引与技能参考文档。
- 写工具静态导入收口：全部脚本移除 `_load_write_utils`、本地 `load_write_utils` 与 `_load_module("aoqi-write-utils.py")` 等动态加载兼容包装，统一静态导入 `from aoqi import write_utils as WRITE_UTILS`；`aoqi-next-step.py` 移除包装函数，`aoqi-service-policy-sync.py` 直接导入公共写工具而不再经 `aoqi-service-content.py` 间接转发；新增回归测试禁止脚本再动态加载 `aoqi-write-utils.py`，并同步测试直接使用 `WRITE_UTILS`。
- 商店公共层收敛：新增 `aoqi/shop_support.py`，统一商店包装的商品价格/选项解析、严格计数、Choice 宠物获取串接与操作门禁调用；`aoqi-eternalbattlefield-shop.py`、`aoqi-league-shop.py`、`aoqi-monthly-welfare.py` 删除重复实现并改为复用公共层，同步包边界与共享行为回归测试。
- 架构第一阶段收敛：新增 `aoqi/` 公共包（`paths.py` 统一登录/数据目录与 CDP 地址/端口解析，兼容 `AQ_*`/`AOQI_*` 环境变量；`state.py` 提供原子 JSON 写入与 schema 校验），`scripts/aoqi-session.py` 改为复用公共路径与原子写入，`scripts/aoqi-write-utils.py` 的文本/JSON 原子写入统一委托 `aoqi.state`；随后将公共写工具完整迁入 `aoqi/write_utils.py`、本地确认硬门禁迁入 `aoqi/local_confirm_gate.py`，脚本仅保留兼容入口，65 个脚本的 `_load_write_utils` 改为静态导入 `aoqi.write_utils` 并移除对应的 `importlib` 加载；`Makefile` 的 `test` 目标改为 `$(wildcard tests/test_*.py)` 自动发现，卫生门禁同步支持并校验自动发现规则；新增 `tests/test_aoqi_package.py` 回归包边界与配置行为；拆分 `aoqi/domain/daily_select.py` 承接每日签到自选奖励纯规则（选项目录、别名、PetOpen/PetGain 标注），新增 `aoqi/domain/daily.py` 承接签到/活跃状态归一化与签到、领取计划生成；`scripts/aoqi-daily.py` 改为导入纯规则层，并通过 `test_aoqi_package.py` 校验 domain 无 I/O 依赖及计划行为；新增 `aoqi/domain/daily_verify.py` 承接签到/活跃写后回读校验与写前重读规则（无 I/O），`scripts/aoqi-daily.py` 改为导入该纯规则层并补回归测试；`aoqi-scan.py`/`aoqi-gui.py`/`aoqi-qualifying-shop.py`/`aoqi-lingchu-challenge.py`/`aoqi-activity-live.py` 的默认登录与数据目录改由 `aoqi.paths` 统一计算；账号级禁换策略迁入 `aoqi/exchange_policy.py`，8 个调用脚本改为静态导入并保留脚本兼容入口；精灵图鉴主索引模块迁入 `aoqi/spirits_index.py`，8 个调用脚本改为静态导入并保留兼容入口；培养资源权重与目标排序策略迁入 `aoqi/cultivation_policy.py`，6 个调用脚本改为静态导入；挑战同阵刷关策略迁入 `aoqi/challenge_policy.py`，宠物获取与 PetOpen 进化公共工具迁入 `aoqi/pet_acquire.py`，12 个调用脚本改为静态导入并保留兼容入口。

- 活动闭环与服务复核升级：① 新增 `scripts/aoqi-activity-live.py`（30 余个“可能仍在期未包装”入口接入官方 ActivityService 只读状态，分流 `activeUnwrapped`/`inactiveUnwrapped`/`pendingProbe`，探测失败不伪造）；② 新增 `scripts/aoqi-lingchu-challenge.py` 补齐 `lingchublackdante`（3 阵顺序、2 阵型×6 只灵初、`fms` 载荷）与 `sssxingjiangchallenge`（6 阵 `0-0..1-2`、当前阵型全灵初）免费挑战闭环，`1019_0/1019_1_0/1019_1_2` 写后回读断言、重置前置/金币门禁、回包不确定仅回读不重试；③ `aoqi-claim-apply.py` 为三个新活动增加专属写后证据断言（钻石但丁 gained、黑金 `pg[1]`+3/3、星绛 `pg`+6/6）与不确定写 `retryBlocked`；④ `aqlib-service-policy-review.json` 升级 schema v2，17 个高风险服务/278 个写方法逐方法记录风险、决策、理由与必填只读回读方法，`aoqi-service-policy-sync.py` 逐项校验；⑤ `aoqi-activity-coverage.py` 增加 `--refresh-config` 自动刷新快照（入口数骤降>20% 拒绝）与 `activity-wrappers.json` 的 `protocolEvidence`/命令字面证据校验，Makefile 新增 `coverage-refresh`；新增 3 组离线测试并同步索引/参考文档。

- 活动/策略审计升级：`scripts/data/activity-wrappers.json` 显式登记 15 个专用包装（脚本/协议/命令/操作/验证测试均校验存在），`scripts/aoqi-activity-coverage.py` 移除字面匹配假阳性（9 个仅引用入口归 `reference_only_unwrapped`），新增最近 6 批与旧全场景“可能仍在期”清单、`--state-file` 实时状态与 `--strict-possible-active`，Makefile 新增 `coverage-check`/`policy-sync-check`；`scripts/aoqi-service-content.py` 支持 `--policy` 并校验 `policyRules`/`summary`；新增 `scripts/aoqi-service-policy-sync.py` 与高风险 17 服务/278 写方法复核清单；`lingchudiamonddante`/`lingchublackdante`/`sssxingjiangchallenge` 接入只读状态与通用领取/进化门禁（付费一键开启不从通用路径执行）；旧变更条目归档至归档文件。

- 未包装内容统一接入：`scripts/aoqi-activity-extended.py`/`activity-extended.json`（35 个入口，最近三批及 1 月通行证，13 免费/只读、22 阻断，但丁/星绛只读）；`scripts/aoqi-service-content.py`+`scripts/data/aqlib-service-policies.json`（99 服务/1909 方法逐方法显式策略，0 未覆盖）；`scripts/aoqi-activity-coverage.py` 全量 742 入口归属审计（最近三批 41 入口零缺口）；补测试、索引与 Makefile。

- 关键节点输出进展：资源/进度变化、写成功失败、阶段完成、阻塞；常规步骤合并到下一关键点；进展不是结论，输出后继续，完成或受阻结束。

- 阵型写前硬校验：百变阵 9 槽最多 7 个有效位（服务端只收 7 只），8/9 人阵直接报错且不发写请求。

- 已验证不可行阵容台账：神裁探秘刷满仍败阵容写仓库外台账（--attempt-ledger），后续同关同阵容写前阻断，禁止重复验证。

- 挑战同阵刷关策略收归全局 `scripts/aoqi-challenge-policy.py`：统一 10 次下限校验与刷满文案，神裁探秘/逐梦之途/闭环共用，低于 10 报错。

- 全局兑换确认硬门禁：`scripts/aoqi-op-guard.py` 新增 `validate_confirmation_quote`/`validate_exchange_confirmation` 与 `check-exchange --task --user-said`，强制兑换任务为已批准 `kind:select`、状态核验通过、`proposal.user_confirmation` 与本次 `--user-said` 均为明确肯定且完全一致，拒绝“继续/可以/好”等泛泛回复及否定/取消词；`approve` 同步拒绝泛泛确认；7 个商店脚本与 `aoqi-petskin.py --op exchange` 写前接入，补充测试、文档与技能契约校验。

- 修复龙庭巡礼击杀首领时 `bonusEnergy` 导致体力高于战前被误判为“回读体力增加”的假阴性：按「战前体力−消耗+击杀返还」校验上限，异常时 `verified` 置假；补回归测试。

- 新增 S4 商店包装 `scripts/aoqi-s4-shop.py`：`es_2/1`（shopId 10）仅支持 `BatchMaterial`，禁换/解锁/限购/余额门禁，同货币非材料未兑完阻断材料，聚星石/聚星结晶/神觉源灵/源兽碎片/炫彩喇叭/高级皮肤碎片全局禁换；配 `scripts/data/s4-shop.json`。

- 新增 S4 禁果圣树包装 `scripts/aoqi-ss4-tree.py`：`1008_20261231_sds0/1/2` 状态/升级/保存方案，静态配置 `scripts/data/ss4-tree.json` 校验节点/层开放/点数/前置。

- 修复神裁探秘 build_action_js 语法错误与龙庭 ci/claim-score；aoqi-newbietraining.py 新增 --transform-target 回读；神裁挑战间隔 6000ms；阵型/求解/确认/回放/校准统一契约兽配对；养成可自主执行回读；培养扫描改读 StarGodItemService。

- 神裁探秘结果语义与分页一致性收口：挑战 `attempts[].ok` 仅层数推进到目标层或重复挑战胜利时为真，全败及达最大失败次数时 `verified` 为假；80 层后允许 `--repeat` 重打 80 层；分页统一 `MAX_PAGE=100`/`MAX_PAGES=101` 输出 `maxPage`/`pagesLimit`，`n` 小于当前页条目数报错，`n` 不一致记 `inconsistent`、提前空页少于总数记 `incomplete`；summary 留 `helpAvailableExplicit` 且缺 `hc` 时按回退口径打印；JS `brief` 仅 `null` 记未入联盟，其余非法记未知。

- 神裁探秘回读与参数校验收口：`aoqi-seasonpves4.py` 挑战按精确层数判定成功/可重试/`conflict`，正常胜利置 `verifiedByReadback=true`；多轮聚合跳过无错误常规失败重试；求助回包校验 `uid/ti/f` 与目标层一致；`--all-pages` 上限 100 页并输出 `totalKnown`；非法联盟记 `leagueId=null`；补齐 `--wait-ms/--tower/--uid/--floor` 值域校验。同步 3 个活动成功回读置 `verifiedByReadback=true`、超时模板 JS clamp 与 loop 校验。

- 神裁探秘活动包装：`scripts/aoqi-seasonpves4.py` 覆盖 `1008_20261231_sp0/1/2/3/4/5/6/7/9/10` 状态、挑战、挂机收益、快速领取、求助/盟友协助、记录与联盟本塔进度；支持 `--all-pages`、80 层后重复挑战、5 塔开放批次、同阵 10 次与仓库外失败台账，写前后回读 `sp0` 并严格校验字段；同步测试、索引与文档。


- 外部攻略阵容核对与事实汇报口径：新增只读 `scripts/aoqi-lineup-audit.py`，按官方图鉴索引/`pet-evo-config.json`/拥有快照核对攻略精灵名单，输出名称解析（完整名/简称/别名/raceId/歧义/冲突）、统一拥有状态（`pack_ready`/`warehouse_needs_retrieve`/`not_owned_exact`/`ambiguous_name`/`unverified`）与目标前置（仅取官方 `requiredRaces`，与阵容隔离）；新增公共 `scripts/aoqi-pet-status-utils.py` 统一背包/仓库状态口径；`scripts/aoqi-challenge-strategies.py` 输出 `availability`/`warehouseNeedsRetrievePets` 并区分仓库已拥有需取回；`scripts/aoqi-newbietraining-lineup.py` 显式披露仓库排除项，`--include-ids` 命中仓库实例时提示取回背包；同步 `SKILL.md` 硬性事实汇报规则、账号操作/挑战参考、脚本索引、`check_data.py` 技能契约与回归测试。


- 内层确认字段与双写事务收口：`scripts/aoqi-next-step.py` 将 `ltxl.summary.open`、`lingchuwen.summary.complete`、每日/每周活跃奖品 `claimable`、VIP `weekly/monthly.canClaim`、龙庭积分奖励 `eligible/claimed` 与战场 `buffIds` 元素改为必需或严格类型校验，缺失/类型错误按内层结构畸形记入 `errorSources`/`warnings` 并剔除来源；永恒战场商店复核 `snapshot.ok`/`after.ok`、条目与商店行的 `forbidden`/`unlocked`/`remaining`/`cost`/`costCurrency=4:3237`、`currency` 余额与 `maxAffordableQty`，`after.ok=false` 不参与汇总；`scripts/aoqi-activity.py` 新增只读 `summarize(active_only=True)` 与 `--active-only`，摘要过滤 `available=false` 的已结束/未开放活动并输出 `filteredUnavailable`，原始 JSON 仍保留；`scripts/aoqi-refresh.py` 的 `panels.json`/`meta.json` 双写失败时回滚 `panels.json`（原文件不存在则删除新文件），同步前严格校验原档案 panels；补充对应回归测试与文档。

- 全局同类问题扫描与门禁收口：`scripts/aoqi-next-step.py` 修复真实快照中 `activities.<name>.claimable` 为索引数组时被当作 0 的漏报，显式跳过 `ok=false` 或 `available=false` 的活动；8 类来源内层结构畸形不再静默跳过，统一记入 `errorSources`/`warnings` 并剔除该来源，所有步骤新增不带写参数的只读 `suggestedCommand`；时间戳与上限校验改用公共 `parse_utc_timestamp`/`validate_age_limit`；永恒战场尝试记录校验 schema、关卡键、条目类型与 `lastResult=failed`，条目畸形同样阻断并告警；永恒战场商店按当前 `aoqi-exchange-policy.py` 过滤禁换商品/选项，并复核 `available` 对应商店行未锁定、未禁换。`scripts/aoqi-eternalbattlefield.py` 的 `load_attempt_ledger` 同步做条目级校验并 fail-closed；`scripts/aoqi-refresh.py` 的 `--cache-dir` 与 `sync_sim_profile_panels` 强制仓库外；`scripts/aoqi-daily.py` 的拥有缓存新鲜度复用公共解析/上限校验并拒绝超过 5 分钟的未来时间戳；`scripts/aoqi-lingchuwen.py` 的养成档案解析拒绝未来 mtime；补充对应回归测试与文档。

- 新鲜度门禁全局加固：`scripts/aoqi-write-utils.py` 新增 `parse_utc_timestamp`/`validate_age_limit`，统一拒绝非法时间戳与 `NaN`/`Inf`/负数/布尔上限；`scripts/aoqi-refresh.py` 的缓存新鲜度拒绝超过 5 分钟的未来刷新时间、`0` 分钟强制刷新并在 CLI 返回退出码 2；`scripts/aoqi-cultivate-pareto.py` 的 `state_freshness` 拒绝未来 `collectedAt` 与非法上限（自动培养、卸载与挑战桥接复用）；`scripts/aoqi-challenge-bridge.py` 的 `panel_freshness` 拒绝非法上限与未来 mtime；补充公共工具、刷新、帕累托与桥接回归测试。

- 「下一步」聚合扩展与安全门禁加固：`scripts/aoqi-next-step.py` 新增 `aoqi-urc/1`（固定/自选拆分 `urc:claim`/`urc:select`）、`aoqi-longtingxunli/1`（可领积分档 `ltxl:claim-score`）、`aoqi-lingchuwen/1`（未通关且有剩余胜场时给出下一阵 `lingchuwen:fight:<stage>`）来源；`--max-age-minutes` 拒绝 `nan`/`inf`/非正数，`ok` 仅接受布尔 `true`；永恒战场按 `campaignId` 匹配战役名，尝试记录读取失败/格式无效时输出 `warnings` 并在无可靠记录时阻断关卡推荐；加强活动/每日/签到/战场商店对畸形嵌套字段的容错；同步 `SKILL.md`、账号操作文档、脚本索引、`tests/README.md` 与 9 项离线回归测试。

- 过期活动清理与仓库一致性：旧候选统一 `unsupported` 不猜测；修正 `anniversarypass@20261127` 文档版本并更新领取/核验文档示例与回归测试。

- 过期活动清理：`scripts/aoqi-claim-check.py` 删已结束 8 个探针及 evaluator，仅留在期 `lingchuvictoria`/但丁/荣誉勋章；`aoqi-claim-apply.py` 仅留 `lingchuvictoria`；旧候选统一 `unsupported`。

- 下一步建议新鲜度与失败关卡阻断：新增 `scripts/aoqi-next-step.py`，聚合 `aoqi-activity/1`、`aoqi-daily/1`、`aoqi-vipgift/1`、`aoqi-eternalbattlefield/1`、`aoqi-eternalbattlefield-shop/1` 只读快照，按 `--max-age-minutes`（默认 30）校验时间戳、schema 与 `ok`，过期/无效/未提供来源不产出建议并分别记入 `staleSources`/`errorSources`/`missingSources`；输出按优先级排序的 `nextSteps` 与 `recommended`，永恒战场尝试记录中 `lastResult=failed` 的关卡只列 `blocked`（含 `bossHp`/`damage`/`damagePct`/`damageGap`）不推荐重试；同步 `SKILL.md`、账号操作文档、脚本索引、`tests/README.md`、`Makefile` 与回归测试，约束「下一步 / 不知道下一步做什么」不得复用旧快照。

- 永恒战场失败止损：`scripts/aoqi-eternalbattlefield.py` 在普通关卡结果中新增 `bossHp`/`damagePct`/`damageGap`/`stopAfterFailure` 与 `failurePolicy`，单次失败即停并在 stderr 输出伤害占比与缺口；失败关卡写入仓库外 `../.aoqi-ebf-attempts.json` 尝试记录，同关卡后续 `--apply` 未带 `--allow-retry` 直接阻断，禁止自动连续重试或切换增益连打；同步 `SKILL.md`、账号操作文档、脚本索引与回归测试。

- 自选奖励不得把选择推回用户：`scripts/aoqi-op-guard.py` 强制同一自选槽位只能给出一个具体推荐选项，拦截待定、由用户选择等占位选项与依赖用户选择的依据；`scripts/check_data.py` 技能契约新增「直接给出具体推荐选项及依据」「不得只列多个候选或把选择推回用户」校验，`SKILL.md` 与账号操作文档补充对应硬约束，补充回归测试。

- 禁换规则补充亲密度道具：`scripts/aoqi-exchange-policy.py` 全局禁换清单新增亲密度道具（鲜花，材料类型 `19:` 按前缀全量拦截，含永恒誓言 `19:4`、心之花语 `19:3`、谢谢你鲜花 `19:7`、倾世玫瑰 `19:21`、绝世流星 `19:22`、蓝羽鲜花 `19:43`，并按名称 `永恒誓言`/`心之花语`/`倾世玫瑰`/`绝世流星` 及 `*鲜花` 后缀兜底），统一写入 `forbiddenReason` 并在规划阶段硬阻断；Choice 商品按选项级禁换，强化类兜底材料仍不误伤；永恒战场商店 `available` 与月福利中心总览自动排除该道具，同步策略、永恒战场商店与月福利中心测试、脚本索引和账号操作文档。

- 永恒战场商店只报可执行项：`scripts/aoqi-eternalbattlefield-shop.py` 新增 `shop_available`，快照/回读结果写入 `available`（仅已解锁、未禁换、有余量、永恒战勋计价、当前余额买得起且 Choice 至少一个未拥有未禁换选项的商品，附 `maxAffordableQty`/`maxAffordableCost`），CLI 摘要直接输出 `available`/`availableAfter`；锁定、售罄、禁换、已拥有候选耗尽与非战勋商品不再进入可兑换清单，补充过滤规则回归测试与操作文档口径。

## [0.1.0] - 2026-12-29

发布记录见 [docs/releases/0.1.0.md](docs/releases/0.1.0.md)。

## 记录约定

- 新增功能、行为变更、账号安全门禁、数据口径或项目流程变化时，在 `Unreleased` 下补充一条简短说明。
- 不记录账号实际余额/战力/拥有清单，不写具体配阵、最优阵、通关解法或求解结论。
- 不写模型/图鉴/攻略数量统计。
