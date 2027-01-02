# 测试说明

`tests/` 只放离线回归测试与共用夹具，不读取账号凭据、不连接游戏。运行全部测试用：

```sh
make test
```

`make test` 通过 `scripts/run_tests.py` 并行运行 `tests/test_*.py` 自动发现到的各个测试文件（每个文件仍是独立 Python 进程，大文件优先提交执行）；需要限制并发时可执行 `python3 scripts/run_tests.py -j 4 tests/test_aoqi_cultivate.py`。

单独运行任意测试：

```sh
python3 tests/test_aoqi_cultivate.py
python3 tests/test_sim_models_a.py
```

## 目录约定

- 测试文件统一命名 `tests/test_*.py`，每个文件可独立运行；`Makefile` 的 `test` 目标通过 `$(wildcard tests/test_*.py)` 自动发现（可显式覆盖 `TEST_FILES`），`scripts/check_repo_hygiene.py` 会校验自动发现规则与显式登记是否有失效引用。
- 共用夹具与假客户端使用非 `test_` 前缀：`sim_test_common.py`、`cultivate_test_common.py`，避免被误认为测试入口。
- 功能与脚本的对应关系维护在 `skills/aoqi-guide/references/scripts-index.md`；新增脚本或测试时同时更新该索引与本文件。

## 主题索引

### 账号、活动与接口

| 测试文件 | 覆盖内容 |
| --- | --- |
| `tests/test_aoqi_activity.py` | 活动奖励只读预览、领取/兑换门禁、契约校验与写后回读；`--active-only`/`summarize(active_only=True)` 过滤已结束/未开放活动；回归签到只读/写后 `rewardDesc/claimableDetails/claimedDetails`（含 `initial.claimedDetails` 回退）与回归每日任务 `taskProgress` JS 回读 |
| `tests/test_aoqi_next_step.py` | 「下一步」只读汇总：活动/每日签到/VIP礼包/活跃福利/龙庭巡礼/全民挑战·温/永恒战场/战场商店快照新鲜度与 schema/`ok` 校验、活跃福利固定/自选拆分、龙庭可领档与温下一阵、真实快照活动 `claimable` 数组与 `available=false` 处理、过期来源剔除、优先级排序、`recommended` 与只读 `suggestedCommand`、失败关卡及损坏/条目畸形尝试记录 `blocked` 阻断、战役名匹配、内层结构畸形及缺失确认布尔字段 fail-closed 记入 `errorSources`/`warnings`、战场商店 `snapshot.ok`/`after.ok` 与禁换/余量/计价/余额/可买数量复核、非法时间窗拒绝与 CLI 仓库外输出 |
| `tests/test_aoqi_activity_config.py` | 官方活动 JS 配置抓取解析、回归兑换静态表比对与离线 CLI |
| `tests/test_aoqi_activity_extended.py` | 最近三批及 allscene 共 35 个未包装活动统一扩展清单（含 1 月通行证 `novemberpass` 与但丁钻石/黑金、星绛挑战只读状态）、官方协议负载、策略分类、参数校验、写后回读与 CLI 门禁 |
| `tests/test_aoqi_activity_coverage.py` | 官方 `activityconfig.json` 全量入口归属审计：742 口径分类、显式专用包装登记与脚本/测试存在校验、协议/命令字面证据校验、字面引用假阳性剔除、最近三批未覆盖即失败、最近窗口/实时状态可能在期列表、`--refresh-config` 自动刷新与入口数骤降拒绝、严格模式与仓库外输出 |
| `tests/test_aoqi_activity_live.py` | 可能仍在期未包装入口官方实时状态分流：`--state-file`/`--eval-json`/`--cdp` 只读 ActivityService 探测、active/inactive/pending 分流、探测失败不伪造、CLI 与仓库外输出门禁 |
| `tests/test_aoqi_lingchu_challenge.py` | 灵初黑金但丁/SSS星绛挑战闭环：`1019_0` 状态解析、黑金但丁 3 阵顺序/2 阵型/6 只灵初实例校验与 `fms` payload、星绛 6 阵 role 序列/当前阵型灵初校验、重置前置与金币门禁、赢/败/点数未达/回包不确定/重置写后回读断言、协议 JS 与 CLI `--apply`/`--user-said`/离线回放/仓库外输出 |
| `tests/test_aoqi_service_content.py` | 未引用 AQLib 服务目录筛选、99 服务/1909 方法显式策略零遗漏校验、方法参数与高风险写策略、回调保护、写方法 `--apply/--user-said/--task/--verify-method` 门禁与仓库外输出 |
| `tests/test_aoqi_service_policy_sync.py` | AQLib 策略同步：当前策略与 17 个高风险服务/278 个写方法逐方法决策/风险类型/理由/必填只读回读方法一致、writeGuarded 缺回读/错误决策/非只读回读拦截、`--policy` 参数与 summary 篡改检测、漂移重建 `--apply` 确认门槛、复核清单缺失/不一致与仓库外输出 |
| `tests/test_aoqi_eternalbattlefield_shop.py` | 永恒战场兑换商店（serverId=1）配置、pr/ulw 解锁、战勋余额与禁换阻断、神运极品复合组合与满1条星迹逐链展开、JS 负载与门禁 |
| `tests/test_aoqi_eternalbattlefield.py` | 永恒战场活动包装（写后回读异常保留 `applied` 与 `readbackError`）：`1008_20240705_ebf0/ebf4/ebf7/ebf2` 状态解析、`--op info` 只读计划 allowed 且 `--apply` 被忽略、关卡解锁与小关门禁、周挑战/进度奖励载荷、claim-progress 不确定写禁止重试提示、写后回读判定（通关/周进度回读确认置 `verifiedByReadback`）、失败尝试记录阻断及损坏/条目畸形记录 fail-closed、`--wait-ms` 正值校验与 JS clamp 及离线 CLI 门禁 |
| `tests/test_aoqi_longtingxunli.py` | 龙庭巡礼活动包装：`1008_20261231_ltxl_0_0/0_6/1_1/1_8` 状态解析、积分奖励档位与 `all` 领取计划、创建/挑战/解散/退出队伍门禁与载荷、全灵初阵型（未知时代不判非灵初）/体力/冷却/门票校验、`1_10` 结果与写后回读判定（普通成功回读确认置 `verifiedByReadback`）、写后回读异常保留 `applied`、`--wait-ms` 正值校验与 JS clamp、离线 CLI 门禁 |
| `tests/test_aoqi_ss4_tree.py` | S4 禁果圣树包装：配置与状态严格校验、升级道具/次数/满级门禁、`sds2` 方案名称/节点/点数/层开放/前置门禁、升级与方案回读判定、JS 协议与离线 CLI 门禁 |
| `tests/test_aoqi_s4_shop.py` | S4 赛季商店包装：配置/状态校验、聚星石全局禁换、材料仅在同货币非材料奖励全部兑完后才允许兑换、解锁/限购/余额/商品类型门禁、组合兑换余额联动、`es_2/1` JS 载荷与离线 CLI 门禁 |
| `tests/test_aoqi_seasonpves4.py` | 神裁探秘活动包装：`1008_20261231_sp0/1/2/3/4/5/6/7/9/10` 状态与求助列表/协助记录/联盟进度解析（含 `sp10` 占位跳过与 `skipped`）、恰好 5 项的 `f`/`bp`/`ba` 与 `leagueId`/`serverNow` 严格校验、5 塔 80 层开放批次计算、挂机收益/每周快速领取/挑战（含 `--repeat` 重复挑战与自动选塔、`readbackLimited` 语义）/发起求助/协助盟友/领取协助奖励门禁与载荷、联盟状态 fail-closed 门禁（`leagueId=0`/缺失）、阵型未知时代区分、胜负/层数/次数/层数一致回读判定与 `resolution` 分类、明确失败回包对比回读与 `conflict`、`r=-5` 精确层数（仅 `floor_before+1` 成功）与服务失败重试、重复挑战层数变化冲突、`request-help`/`help-member` 回包 `uid/ti/f` 严格校验与 `--floor`、缺显式 `n` 翻页到空页/混合显式 `n`、显式 `n` 小于当前页条目数报错、总数 `n` 前后不一致 `inconsistent` 与提前空页 `incomplete`/`complete`、`helpAvailableExplicit` 与缺 `hc` 打印口径、未知联盟与楼层分布打印、`brief === null` 与 `undefined` 区分、80 层重复挑战、`attempts[].ok`/顶层 `verified` 在战败、服务失败、重复失败后胜利下的语义、`--wait-ms/--tower/--uid/--floor/--challenge-interval-ms` 值域校验与请求间隔、失败重试后多轮 `verifiedByReadback` 仍为真、`main --apply` 假客户端主循环（连续通关、重复挑战、同层失败止损、回读异常保留 `applied` 与清空上一轮 `stateAfter`、不确定回包回读、多轮 `verifiedByReadback` 全轮聚合覆盖、快速领取次数提前用完、多页求助/协助记录与联盟进度、`help-member` 在线写入）、最大页码 100/101 页截断/显式 `hc` 优先、离线 `response` 包装外层字段保留、操作级 CLI 参数门禁与 `node --check` 校验状态/写请求 JS 语法 |
| `tests/test_aoqi_api.py` | H5 接口包装（核心实现位于 `aoqi/core/api_client.py`）、离线目录查询、回包解析与共享游戏登录上下文/WebGL 预检/`launch_game_page` 就绪超时 helper |
| `tests/test_aoqi_session.py` | 共享登录会话（`aoqi/core/session.py`，CLI 为 `scripts/aoqi-session.py`）路径/端口/跨进程使用锁、`ensure_session` 复用与远端 CDP 阻断、`AQLibClient` 即使 `--headless` 也复用共享会话 |
| `tests/test_aoqi_challenge.py` | 挑战闭环预览、指纹、单次写入与回读，共享战报单精灵输出/承伤/死亡/复活/存活统计与 `fr` 列表/对象解析，`--battle-log-out` 同路径/已有文件拒绝 |
| `tests/test_architecture_guard.py` | 架构约束门禁：生产代码禁止动态加载、模块/函数行数预算、扫描子包与模拟器拆分边界 |
| `tests/test_aoqi_compliance_guard.py` | 硬约束代码门禁：规则重读回执摘要校验、内部状态/测试通过/提交必须继续且缺 next_action 违规、stage 单样本与无来源参数拦截、gate 拒绝 random 策略与缺校准审计、CLI 退出码 |
| `tests/test_aoqi_challenge_policy.py` | 挑战同阵刷关全局策略：10 次下限/上限校验、强制取值与刷满仍败统一文案、仓库外不可行阵容台账阻断与损坏 fail-closed、神裁探秘/逐梦之途/闭环脚本的 CLI 与核心函数共用同一策略模块且无本地阈值兜底 |
| `tests/test_aoqi_challenge_bridge.py` | 挑战→培养只读桥接：状态/面板新鲜度门禁、确认状态区分、战报瓶颈与只读动作、候选/CLI 组装与仓库外输出拒绝 |
| `tests/test_aoqi_challenge_candidates.py` | 可获取精灵收益排序、候选分类、图鉴多形态解析与 id 排除、缺字段中性评分、前置状态汇总/筛选、前置链与统一拥有统计、桥接结果合并与 `nextAction` 细化 |
| `tests/test_aoqi_challenge_strategies.py` | 官方通用挑战攻略 1036_1 只读解析、槽位映射、缺失精灵可直接新获得判定与仓库取回；分析输出 `availability`/`warehouseNeedsRetrievePets` 统一口径；可领取报告区分 `curpo/curpg`、已拥有后继进化形态与非当前地图需核验 |
| `tests/test_aoqi_lineup_audit.py` | 外部攻略精灵名单只读核对：官方名/简称/别名/raceId 解析、名称歧义与冲突待核对、背包/仓库/未拥有统一状态、目标进化前置仅取官方 `requiredRaces` 并与阵容隔离、严格读取、仓库外输出门禁与 SKILL 硬性事实规则文本 |
| `tests/test_aoqi_claim_apply.py` | 活动精灵领取/进化写包装与刷新门禁：三新活动专属写后断言（gained/黑金 `pg[1]`+3 阵/星绛 `pg`+6 阵）与不确定写 `retryBlocked` 禁止自动重试 |
| `tests/test_aoqi_contract.py` | 契约兽绑定/解绑接口包装：`2_1_23` 契约信息、金币费用与材料前置、阻断条件、写后回读与前置失败即停、`--wait-ms` 正值校验与 JS clamp |
| `tests/test_aoqi_daily.py` | 每日签到与每日/周活跃奖励接口包装：状态归一化（含 `po`/`pg`，状态仅 `optionCount` 不含完整选项表）、固定奖励与任选隔离、未知状态阻断、`--op select` 官方选项表/`po`/`pg` 占位与 PetOpen `evoType` 前置校验、写前实时背包+仓库快照刷新与失败零写入中止、PetOpen `1019_1→1022_1` 串接（evoType 1/3 直接新获得、evoType 2 自动/`--select-prereq-id` 选前置）、PetGain 直接获得与写后 `pg`/实时持有校验、`--select-option` 与 `--select-race` 组合补全 `selectedRaceId`、偶数天神运极品 `ch/pi/ci` 与材料补偿 `pi=-1`、`reachCombo` 缺失/None 写前阻断与写后严格回读、拥有缓存新鲜度拒绝未来时间戳与非法上限、`kind:select` 契约步骤、写入顺序/回读与失败即停 |
| `tests/test_aoqi_urc.py` | 活跃福利 TAB1 签到送福利包装：`1019_0/1019_1 {ai:5606}` 状态解析、第 2/7 天 SSS 精灵任选池与 `PetOpen`/`PetGain` 直接新获得路线、`ch` 载荷、写前实时拥有刷新与 `1022_1` 串接回读、`kind:select` 门禁与离线只读预览 |
| `tests/test_aoqi_diamond_task.py` | 月福利中心日/周钻石任务包装：`1008_20170623_dt_0/1/2` 状态归一化与活跃奖励计划、日常任务动作（联盟签到/红钻签到/源兽之门/金豆树/星轮探险/灵骑破封/农场收获）计划与回读校验、写回包错误分类、CLI 全日常动作与活跃奖励领取 |
| `tests/test_aoqi_formation.py` | 阵型方案管理接口包装：`2_2_10/2_2_11/2_2_19` 归一化、切换/改名计划、歧义与当前方案阻断、写入回读与敏感名称错误 |
| `tests/test_aoqi_qualifying.py` | 排位赛单局包装：`16_6_0` 状态与守阵归一化（含槽位数/上阵数/空位位置/重复槽位）、开放时间/冷却/守阵阻断与少上阵/重复槽位告警、`16_6_5/16_6_7` 匹配与准备、`16_6_11/16_6_12/16_6_13` 事件解析（含真实形状脱敏夹具）、按守阵面板的对手强度对比、共享战斗摘要（含单精灵统计）与结算实战面板对比（单次输出）、`--battle-log-out` 剥离/拒绝覆盖/写失败容错/预览不误报/结算缺 `br` 单次提示、胜负/对方离开/回读校验、超时取消与认输清理及 `cleanupStatus`、Node mock 与 CLI 门禁 |
| `tests/test_aoqi_arena.py` | 经典/传奇竞技场接口包装：`16_24_A` 状态归一化与对手列表解析、`16_24_F` 守阵摘要、`16_24_E` 挑战计划/用户原话/次数与守阵门禁、胜利/直接胜利战报解析、写后回读次数与排名、超时不确定写不重试、排名达标奖励 `16_24_K` 预览/领取/ppz 回读 |
| `tests/test_aoqi_mail.py` | 邮件/离线附件接口包装：`62_2/62_4/62_3/62_6` 归一化、附件解析与分页、状态未知阻断、领取/已读/删除写入回读与部分领取停止 |
| `tests/test_aoqi_pet_basic.py` | 精灵基础操作接口包装：治疗费用公式、`2_1_17/27_4/2_1_12/2_1_30/2_1_R` 计划阻断、写入回读与 VIP/周年分支 |
| `tests/test_aoqi_multiform.py` | 精灵多形态切换接口包装：`MultipleFormPetConfig` 形态组归一化、`1020_1_0` 切换计划/租借与异组阻断、`2_1_R` 回读与失败即停 |
| `tests/test_aoqi_vipgift.py` | VIP 周/月礼包接口包装：等级礼包表、`33_3` 检查归一化、`33_2` 领取计划与月礼包 VIP 阻断、写后 `33_3` 回读与失败即停 |
| `tests/test_aoqi_vipdiamond_events.py` | 充VIP兑豪礼/组队兑钻花钻包装：状态归一化、个人 100 档源兽神觉满星目标/排除名单/已满星阻断、个人 200 档三选一与背包容量/已拥有阻断、V币兑换 30 币/限购/组合未达成门禁、`kind:select` 载荷、Node JS 语法与 CLI 参数门禁 |
| `tests/test_aoqi_petskin.py` | 精灵皮肤接口包装：`1020_0` 状态与皮肤配置归一化、切换/试用/购买/兑换（强制已批准 `kind:select` 契约与明确确认原话）/分享计划与阻断、`2_1_R` 回读与失败即停 |
| `tests/test_aoqi_claim_check.py` | 直接领取候选只读核验与前置判断 |
| `tests/test_aoqi_gui.py` | 可视化会话、掉线锁定、页面文本断言与共享 Chromium/SwiftShader 登录预检、登录 Cookie 注入及 WebGL 失败关闭 context |
| `tests/test_aoqi_inventory.py` | 经验果目录与材料库存读取 |
| `tests/test_aoqi_pet_acquire_utils.py` | 公共宠物获取/进化工具：PetOpen/PetGain 路线解析、目标已拥有/缺前置/非法配置阻断、`1022_1` 负载不变量、获取执行器与写统计、Node mock 写前实时复核（目标已拥有、前置实例/raceId/背包位置）与按实例差异回读 |
| `tests/test_aoqi_exchange_policy.py` | 账号级禁换策略公共模块：全局禁换奖励名称/材料 key 匹配（含聚星石/聚星结晶/神觉源灵/源兽碎片/炫彩喇叭/高级皮肤碎片）、近似名称不误伤、Choice 禁换材料整项阻断、强化类商品兜底材料选项豁免与 `forbiddenReason` 标注/清除 |
| `tests/test_aoqi_monthly_welfare.py` | 月福利中心商店预览、兑换门禁、账号级禁换标记/阻断与回读 |
| `tests/test_aoqi_league_shop.py` | 联盟商店（serverId=6）配置/限购周期、源兽升阶与元魂觉醒计划、个人贡献币与联盟解锁阻断、账号级禁换标记/阻断、任选状态、写入 JS 与 `check-exchange` 兑换确认门禁 |
| `tests/test_aoqi_qualifying_shop.py` | 排位赛兑换商店（统一商店 serverId=3）官方配置解析、快照归一化与限购/货币提示、Choice 已拥有选项不误阻断与目标占用阻断、PetOpen 继承路线、养成组合 11/91/31/41/92/34/84 与满1条星迹多条链规划、解锁/限购/余额/候选阻断及写入 JS 适配断言 |
| `tests/test_aoqi_stargod_exchange.py` | 星神魔盒四页签配置/限购计数、金换红计划与载荷、红换红钻石阻断、写后回读/超时两态、契约门禁 |
| `tests/test_aoqi_exchangecenter_shop.py` | 兑换中心源兽/元魂/精华页签配置与限购计数、批量兑换计划与余额/限购/日期/随机奖励门禁、写后回读/超时两态、契约门禁 |
| `tests/test_aoqi_stargod_hunt.py` | 星神猎取五境界消耗与 sgms 位解析、单次/50连猎/五连猎计划与金币阻断、回包奖励解析、写后回读/超时两态、契约门禁 |
| `tests/test_aoqi_honor_medal.py` | 荣誉勋章/成就接口包装：`131_1/131_2/131_3` 状态归一化、成就等级与荣誉等级奖励计划、精灵/皮肤奖励 `pi`、写后回读校验与门禁 |
| `tests/test_aoqi_newbietraining.py` | 逐梦之途活动接口、自动挑战进度、敌队查询、官方攻略只读入口、PetOpen evoType=3 可直接新获得标签、离线阵容候选（含仓库排除披露与 `--include-ids` 仓库提示）与直接单次失败自动回退、阵型赋能技目标写入 |
| `tests/test_aoqi_newbietraining_fallback.py` | 逐梦之途失败后的本地模拟回退（核心 `aoqi.newbie.newbietraining_fallback`）、服务端日志校准（含进场光环反推不重复叠加）与缺数据拦截 |
| `tests/test_aoqi_newbietraining_fallback_cli.py` | 逐梦之途回退日志观测、关卡草稿与 CLI 门禁/缺失模型拦截 |
| `tests/test_aoqi_newbietraining_loop.py` | 逐梦之途挑战失败单命令自动闭环、官方攻略优先写阵/缺可直接新获得精灵停下、单浏览器会话复用、求解缓存与门禁硬停、无解/确认失败输出只读培养计划、拒绝非正 `--wait-ms` |
| `tests/test_aoqi_lingchuwen.py` | 全民挑战·温活动包装（写后回读异常保留 `applied` 与 `readbackError`）：`1019_0/1019_1_0/1019_1_2` 协议、状态解析、挑战/重置门禁与载荷、写回读判定、`prepare` 契约配对比较/养成档案解析与过期提示（含未来 mtime 判过期）/缺实际面板阻断与刷新命令/求解缓存键/格位映射/每日胜场门禁、`calibrate` 战报校准与 `writeResponse.br`、官方阵型 ps 与三关敌方格位/raceId/all/first_side=B 规则数据、`--wait-ms` 正值校验与 JS clamp、成功回读确认置 `verifiedByReadback` |
| `tests/test_aoqi_lingchuzhengli.py` | 灵初正理挑战活动包装（`5209`）：`1019_0/1019_1_0/1019_1_2` 协议、六阵 `p0..p5` 状态解析、仅挑战当前下一阵门禁、`role` 0..5 载荷、重置已通关阵与金币校验、写后回读胜利且阵位通过才确认（战报胜但未满足轮回标记判未通过）、离线 CLI 输出 |
| `tests/test_aoqi_local_confirm_gate.py` | 所有关卡挑战写前统一本地确认硬门禁：`sim/confirm.py` 输出必须 `verdict=confirmed` 且目标关卡 `cleared=true`；lingchuwen/seasonpves4/newbietraining/arena/lingchuzhengli/challenge 等入口缺 `--confirm-file` 连接前 exit 2 零写入 |
| `tests/test_aoqi_lingchuwen_loop.py` | 全民挑战·温单命令编排闭环：只读预览仅 info+prepare、写操作 `--user-said` 门禁、失败→校准→回放门禁→重新 prepare→再挑战顺序、回放失败硬停与胜利后推进 complete、拒绝非正 `--wait-ms` |
| `tests/test_aoqi_op_guard.py` | 任务契约、入口门禁与用户确认流程；兑换明确确认校验、`check-exchange` CLI、所有兑换写脚本门禁接入静态扫描 |
| `tests/test_aoqi_password_exchange.py` | 秘密口令接口包装：只读预览、写入门禁、单次发送与库存回读校验、`--wait-ms` 正值校验与 JS clamp |
| `tests/test_aoqi_pet_dict.py` | 精灵图鉴获得方式只读查询、入口活动在线核验与 PetOpen 语义 |
| `tests/test_aoqi_pet_evo.py` | 精灵进化/直接新获得（`pi=-1,ch:0`）接口与官方 evoType 配置校验；目标已拥有时拒绝重复规划 |
| `tests/test_aoqi_pet_move.py` | 仓库取回背包/放回仓库、满包阻断与写后回读 |
| `tests/test_aoqi_pet_organize.py` | 按时代整理背包/仓库 |
| `tests/test_aoqi_preclaim_refresh.py` | 领取前拥有精灵刷新与缓存保留 |
| `tests/test_aoqi_write_utils.py` | 账号写操作公共工具：原子文本/JSON 写入、Python/JS 写响应分类口径、刷新状态与严格退出码、不确定写两态统计/告警、`finalize_write_result` 保留已置位的 `verifiedByReadback` 并支持显式 `verified_by_readback` 覆盖、共享仓库外路径校验 |
| `tests/test_aoqi_reback_exchange_apply.py` | 回归兑换+进化写包装与门禁；evoType=3 有前置优先继承、无前置直接新获得；执行中途门禁失败保留已完成项 outcomes 并继续回读/缓存落盘 |
| `tests/test_aoqi_reback_exchange_plan.py` | 回归兑换只读可行组合规划 |
| `tests/test_aoqi_refresh.py` | 按需刷新缓存域与新鲜度判断、非法上限/未来时间戳/0 分钟强制刷新、`--cache-dir` 与养成档案同步仓库外校验、panels/meta 双写失败回滚 panels.json |
| `tests/test_aoqi_relation.py` | 精灵羁绊/团队只读信息、激活与阶段奖励、`--wait-ms` 正值校验与 JS clamp |
| `tests/test_aoqi_scan.py` | 账号扫描缓存域与候选池刷新、`fetch_scan` 复用共享登录会话与跨进程使用锁、启动失败转 SystemExit |

### 培养与专项选择

| 测试文件 | 覆盖内容 |
| --- | --- |
| `tests/test_aoqi_cultivate.py` | 等级、经验池、经验转换、金币天赋目标值、天赋双星与共享 Chromium helper 复用 |
| `tests/test_aoqi_cultivate_equipment.py` | 装备装配/升星/突破与吸收预览 |
| `tests/test_aoqi_cultivate_pareto.py` | 培养状态帕累托前沿、源兽星级与元魂等级缺口、星轮突破预览与候选过滤（星神仅金色及以上）、挑战目标加权与目标前沿排序 |
| `tests/test_aoqi_cultivate_pareto_auto.py` | 自动培养短批次、进度、金币天赋默认目标 900、回退/持平止损、确定性项优先、源兽升星/星轮突破与检查点 |
| `tests/test_aoqi_cultivation_policy.py` | 培养策略单一事实源：权重/目标/子系统/动作映射一致、权重与明细不一致及未知动作严格校验、帕累托→桥接→候选→自动培养跨脚本排序与 `resourceWeight` 透传契约 |
| `tests/test_aoqi_cultivate_unload.py` | 无用精灵筛选（进化前位/重复实例/可选被支配）、仓库跳过、可卸普通星神槽与万变格跳过、只读预览与批量卸下回读、过期状态门禁 |
| `tests/test_aoqi_cultivate_source.py` | 源兽、徽章、专精培养接口 |
| `tests/test_aoqi_cultivate_stargod.py` | 星神槽/穿戴/卸下（金色及以上品质门槛）、专用背包容量与解锁、星轮点亮/闪耀/突破 |
| `tests/test_aoqi_cultivation_scan.py` | 培养状态一次扫描（含元魂等级上限）、只读范围与目标时代过滤 |
| `tests/test_aoqi_sim_profile.py` | 培养/星神快照导出模拟器输入 |
| `tests/test_aoqi_source_pareto.py` | 源兽神觉帕累托候选分析 |
| `tests/test_aoqi_source_scan.py` | 源兽神觉状态采集与时代过滤 |
| `tests/test_aoqi_stargod_pareto.py` | 红色星神帕累托候选分析 |
| `tests/test_aoqi_stargod_scan.py` | 星神槽位/推荐/库存采集 |

### 模拟器

| 测试文件 | 覆盖内容 |
| --- | --- |
| `tests/test_sim.py` | sim 核心规则、关卡规则与基础引擎 |
| `tests/test_sim_solve.py` | sim 求解器：候选池配置、`--pool-top` 预筛与契约兽归属拦截、结论判定、爬山/扰动/交叉与缓存 |
| `tests/test_sim_solve_own_file.py` | sim 求解器外部输入 `--own-file` CLI 路径 |
| `tests/test_sim_confirm.py` | sim 本地确认门禁、无门槛默认 0、契约兽归属校验、`model_assumptions`/transform 可达模型假设列示、统计、多 seed 胜负判定与并行 `--jobs` 一致性 |
| `tests/test_sim_models_a.py` | sim 精灵模型回归 A（批次 1-8） |
| `tests/test_sim_models_b.py` | sim 精灵模型回归 B（批次 9-19） |
| `tests/test_sim_models_c.py` | sim 精灵模型回归 C（批次 20 及后续） |
| `tests/test_sim_all_attr.py` | sim「全属性」不含速度与 `enemy_chance` 注入回归 |
| `tests/test_sim_replay_gate.py` | 服务端战报回放门禁：初始气势、契约复生、契约配对注入与进场生命、主行动序列核对 |
| `tests/test_sim_search.py` | sim 星神、星轨/星盘与联携配置搜索 |

### 工程门禁

| 测试文件 | 覆盖内容 |
| --- | --- |
| `tests/test_aoqi_cli_entrypoints.py` | 薄包装 CLI 入口静态扫描与 `--help` 冒烟：引用含 `main()` 公共模块的脚本必须保留 `if __name__ == "__main__"` 调用，执行 `--help` 不得静默空跑 |
| `tests/test_check_repo_hygiene.py` | 仓库卫生、Markdown 链接（含跨行/未闭合）/锚点/模板/体积/长行/重复体检（含未跟踪未忽略文件）、文档与测试索引、过程套话与项目管理门禁 |
| `tests/test_aoqi_package.py` | `aoqi/` 公共包路径/CDP 配置、JSON 原子写入与 schema 校验、每日签到自选纯规则层与状态/计划纯逻辑、会话/公共写工具/商店共享支持/操作门禁核心/拥有刷新与图鉴匹配/领取状态核验/官方挑战攻略解析/培养帕累托分析/挑战培养桥接/挑战候选排序/精灵进化包装/精灵仓库转移/未引用服务包装复用公共包；公共包测试同时守卫脚本不得残留零调用动态加载器；灵初问系列回归覆盖百变阵/拥有契约公共包复用；单次挑战与战报解析复用 `aoqi.challenges.challenge`；扫描辅助能力复用公共包且不再动态加载 scan、全部脚本静态导入 `aoqi.core.write_utils` 且无动态加载约束、Makefile 测试自动发现 |
| `tests/test_challenge_picker.py` | 公开挑战候选池 /4 导出过滤、本地建模/关卡/缩略图、共享前置节点与多步前置链（深度/截断/获取状态）、候选池结构校验、raceId 双匹配、JS/Python 评分与统计口径一致、未知字段理由、前置汇总/筛选、收益/综合排序、本地三档筛选、搜索、前置降权、复制文案与页面静态约束 |
| `tests/test_export_modeled.py` | 已建模 id 收集、`modeled-sids.json` 导出与 `--check` 一致校验 |
| `tests/test_archive_scripts.py` | 图鉴/头像/H5 归档脚本离线重建、缺失缓存退出码、原子写失败清理与结果结构 |
| `tests/test_fetch_h5_evo_config.py` | 官方进化配置解析、aqz 字典读取、离线生成 CLI 与 `fetch_h5_pet` 共享登录 helper |
| `tests/test_owned_model_gate.py` | 拥有精灵全量建模门禁：全部拥有实例（背包+仓库）必须有 `sim/models/<sid>.json` 且无 `model_assumptions`，缺失/无法解析/占位时报告清单并阻断 `solve`/`confirm` exit 2 |
| `tests/test_spirits_weekly_sync.py` | 统一图鉴公共模块名称归一化、H5 每周新增同步（有效获取方式/门槛/基线去重/幂等）与归档重建保留 `h5-extra` 补充条目 |
