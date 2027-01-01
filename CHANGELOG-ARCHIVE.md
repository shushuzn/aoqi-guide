# 变更记录归档

本文件归档 `CHANGELOG.md` 中较早的未发布里程碑条目，保持主变更记录在 50KB 限制内。

## 历史未发布里程碑

- 全库扫描写回包 `$` 同类问题：`scripts/aoqi-write-utils.py` 公开 `is_nonfatal_dollar` 并在只读回包路径复用（养成写入 8 个 reject 函数、邮件/签到/每日活跃/排位/阵型/竞技场/VIP 礼包/皮肤与精灵详情只读解析）；星神猎取、星神兑换、皮肤与活动只读/写 JS 使用 `isNonFatalDollar`，仅 `3-` 类扩展号视为非致命提示，`1-`/`2-` 类与数字 `$` 仍报异常，业务 `r` 校验不变；补齐各模块回归断言。

- 写响应分类修复：`scripts/aoqi-write-utils.py` 的 Python/JS 共享 `classifyWriteResp` 识别服务端 `$` 扩展号 `3-` 类非致命提示（客户端 `handleExtErrCode` 只处理 1/2 类）：`$="3--117"` 等仅 3 类提示且 `r=1` 时判为成功，不再被误归为不确定写；其他 `$` 与 `r≠1` 仍保持原阻断/不确定口径，补充 Python/JS 一致性回归用例。

- 永恒战场兑换商店包装：新增 `scripts/aoqi-eternalbattlefield-shop.py` 与官方商品静态配置 `scripts/data/eternalbattlefield-shop.json`，覆盖统一商店框架 `1008_20260313_es_0/1`（`shopId=1`）的只读预览与 `--apply --task --user-said` 写入；读取 `si1.pr/ulw` 解锁进度与 `4:3237` 永恒战勋余额，支持 `CommonEnhancePrize` 组合 `11-91-31-62-41`（神运极品）、`92`、`34`、`84`（按未点亮普通星迹链逐条展开，负载带 `i`）并接入账号级禁换与 `checkPetIsReachCombo`/星迹回读校验，补充离线测试、脚本索引与账号操作文档。

- 禁换规则补充元魂觉醒碎片、金豆与永恒战勋：`scripts/aoqi-exchange-policy.py` 全局禁换清单新增元魂觉醒碎片 `4:1389`、金豆 `8:33` 与永恒战勋 `4:3237`（阻断神裁徽记兑换永恒战勋），各兑换商店与活动预览沿用统一阻断/过滤逻辑，禁换项不进入可兑换报告；同步策略与联盟商店测试、脚本索引和账号操作文档。

- 月福利中心红星兑换修复：`scripts/aoqi-monthly-welfare.py` 为 `CommonEnhancePrize` 组合 `34`（指定精灵装备1颗红星）按官方推荐红星与槽位/属性去重规则生成 `redStarPlan`，计划阶段缺方案即阻断，写前复核槽位与星神配置未变化，并在 `1008_20260313_es_1` 负载补齐 `si`（槽位下标）与 `di`（星神配置 id），修复缺字段被服务端 `r=-2` 拒绝的问题；补充回归测试。

- 月福利中心皮肤任选修复：`scripts/aoqi-monthly-welfare.py` 的 `option_owned()` 将 `pv.pl` 中的 `null` 视为未占用（兼容皮肤/皮肤碎片多选末尾材料占位条目），非 `null` 畸形条目仍严格报错；补充回归测试。

- 账号级禁换规则全局化：新增公共模块 `scripts/aoqi-exchange-policy.py`，按奖励名称与材料 key 统一维护禁换清单（金币 `8:1`、皮肤碎片 `4:3063`、神觉水晶 `4:3092`、聚星精华 `4:2078`、经验元魂 `4:1384`、经验果按 `scripts/data/experience-fruits.json` 全量材料 key 与名称后缀、潜能果 `4:1098`、微灵星元 `138:90`、拓星精华 `4:3194`），统一写入 `forbiddenReason`；排位赛兑换商店、月福利中心、联盟商店、回归兑换（含 apply 端兜底）、2027年费预热四期宝库全部接入，规划阶段硬阻断并在预览/总览标记（四期宝库预览过滤禁换商品并统计 `forbiddenGoodCount`）；Choice 商品按任选项判定，禁换项写入选项级 `forbiddenReason` 并在规划阶段阻断所选选项，仅全部选项禁换时整项阻断（皮肤允许、皮肤碎片选项禁用），强化类商品的兜底材料选项不误伤；移除排位商店按 index 硬编码禁换表；补充 `tests/test_aoqi_exchange_policy.py` 与各商店离线测试，同步脚本索引与账号操作文档。

- 排位赛兑换商店包装：新增 `scripts/aoqi-qualifying-shop.py` 与官方商品静态配置 `scripts/data/qualifying-shop.json`，覆盖统一商店框架 `1008_20260313_es_1/2`（`shopId=3`）的只读预览与 `--apply --task --user-said` 写入；复用回归兑换包装的读取、养成校验与进化模板，并按统一商店口径适配：货币从 `ActUtil.getMyMaterilaById(4, 3247/3248)` 读取，限购次数读裸状态整数 `pl`，Choice 仅阻断所选选项已占用及回读占用数恰增 1，不因其它已拥有选项误阻断；支持 Choice 的 PetOpen 继承/直接新获得与 `1022_1` 串接，以及 CommonEnhancePrize 组合 `11/91/31/41/92/34/84`（含满1条星迹按未点亮普通链连续多条）；写前实时刷新背包/仓库并在兑换 JS 内再次核对目标未拥有、前置实例与余额，写后回读限购、货币、精灵面板与拥有缓存；补充离线测试、脚本索引与文档。

- 活跃福利 TAB1 签到送福利包装：新增 `scripts/aoqi-urc.py`，覆盖 `1019_0 {ai:5606}` 签到状态与 `1019_1 {ai:5606,bi,ch,ci}` 领取/自选；第 2/7 天 SSS 精灵任选按官方 16 项池校验 `ch`/raceId 与已拥有目标，`PetOpen`/`PetGain` 复用 `aoqi-pet-acquire-utils.py` 解析直接新获得或继承路线，写前实时刷新背包+仓库、写后回读签到已领状态并串接 `1022_1` 校验目标入库；默认只读预览，`--apply --user-said --select-task` 走 `kind:select` 门禁，补充离线测试、脚本索引与文档。`scripts/aoqi-preclaim-refresh.py` 的实时拥有快照先加载 `petdata.json.aqz`（复用 `aoqi-write-utils.py` 的 `PET_DATA_HYDRATION_JS`），修复新会话 `PetDataService._petData` 未初始化导致 `getMyPets` 报 `myPetArr` 错误、写前刷新阻断的问题，并补充 Node mock 回归测试。

- 龙庭巡礼包装：新增 `scripts/aoqi-longtingxunli.py`（状态/积分领奖/建队/公开/匹配/退出/挑战/`assist` 连续助战），写前校验门票体力冷却与全灵初阵型、写后回读，`--wait-ms >= 1`，结果仓库外；补测试与文档。

- 每日签到与回归签到自选补齐：`scripts/aoqi-daily.py` 读取 JS 在 `PetDataService` 水合后以 250ms 重试探测 `StrengthenComboService.checkPetIsReachCombo`，等待配置服务就绪后再遍历候选，修复偶数天神运极品 `reachComboError`；`scripts/aoqi-activity.py` 新增回归签到第 1 天 `通灵师任选`（index=0）Choice 包装，按官方 `simpleParams` 固定 11 项候选，写前实时读取背包+仓库确认目标未拥有并按 `evoType` 判定直接新获得，发 `1039_0_1 {id,ch,ci}` 后回读 `go`，PetOpen 直接新获得串接 `1022_1 {ci,pi:-1,ri,evi,ch:0}` 并回读背包与仓库确认入库；修复回归签到写后摘要缺少 `claimable` 键时的 `KeyError`；补充离线 mock 与配置测试。

- 只读状态读取修复：`scripts/aoqi-daily.py` 读取 JS 在 `PetDataService.petPackageDate` 未就绪时按 250ms 轮询等待并注入公共 `PET_DATA_HYDRATION_JS` 水合，改用 `getMyPets(0, false)` 读取背包精灵；读取失败时 CLI 输出错误并以 1 退出，不再在 `plan=None` 时抛 `AttributeError`。`scripts/aoqi-activity.py` 对 `qjfk`、`yp-draw`、`yp-forge`、`yp-preorder`、`xnb-pass` 的 `1019_0` 回包 `r=-26` 标记 `available=false` 与 `unavailable={code:-26,reason}`，保持 `ok=true` 且不写入 `errors`，非 `-26` 读取错误仍报错；补充离线 mock 与 CLI 失败回归测试。

- 月福利中心日/周钻石任务包装：新增 `scripts/aoqi-diamond-task.py`，覆盖 `1008_20170623_dt_0/1/2` 任务状态与活跃奖励领取，以及联盟签到 `1015_1_2`、红钻签到 `88_66_2_3`、源兽之门 `2_36_8`、金豆树 `gbt_6`、星轮探险 `swa_0_1`、灵骑破封 `129_0_1`、农场收获 `nf_2/nf_3` 日常任务动作；`all-daily` 按日任务完成状态跳过已完成项，默认只读，`--apply --user-said --task` 门禁后写并回读校验，结果只写仓库外。

- 扫描器补载精灵配置：页面 `PetDataService._petData` 为空时，四个账号扫描脚本通过 `scripts/aoqi-write-utils.py` 的 `PET_DATA_HYDRATION_JS` 只读加载 `config/petdata.json.aqz` 构建 `PetDataItem` 并重置 `petBuild` 派生缓存（`anyChanged`），修复面板/战力读取为空；补载失败记 `petdata:` 错误并拒绝覆盖主快照，同步测试与文档。

- 兑换与扫描链路加固：`scripts/aoqi-reback-exchange-apply.py` 直接新获得（`directNew`）固定 `predRace=0`（计划行实际 `directNew` 优先于静态 `targetDirectNew`）并在兑换写前预校验/构造 `1022_1` 负载，兑换成功但进化未完成时输出 `partialState` 结构化恢复信息；`scripts/aoqi-pet-acquire-utils.py` 校验 `ch=0` 时 `predRaceId` 必须为 0 且不得含前置取回；`scripts/aoqi-write-utils.py` 新增 `write_scan_snapshot` 失败写 `<out>.failed.json` 不覆盖主快照；`aoqi-cultivation-scan.py`、`aoqi-stargod-scan.py`、`aoqi-source-scan.py`、`aoqi-scan.py` 单只精灵异常隔离并记录 per-pet 错误，枚举存在错误时拒绝覆盖有效缓存/快照；同步测试与文档。

- 只读检查汇报过滤：`scripts/aoqi-activity.py` 的 `yp-preview` 汇总移除全量 `goods`（改报 `exchangeableGoods` 与 `soldOutGoodCount`），回归兑换标注 `targetOwned` 并在 `needsAction`/摘要中排除已拥有目标；`scripts/aoqi-reback-exchange-plan.py` 过滤已拥有目标精灵与已拥有任选选项，按阻断项处理；同步 skill/账号操作文档与回归测试，明确只读汇报只列未领取、仍可兑换、仍可操作项。

- 写入口严格解析收口：`scripts/aoqi-write-utils.py` 新增共享严格整数/布尔/精灵快照校验助手；月福利、联盟商店、回归兑换、拥有刷新、领取执行、宠物获取/进化/移动/整理、活动预览与羁绊脚本统一拒绝畸形快照与 JS 精灵记录，移除写前/写后静默过滤和空数组降级，畸形记录带下标报错并阻断写入；`tests/test_aoqi_write_utils.py` 静态护栏新增静默过滤与仓库空数组降级扫描，补齐各脚本负向测试。

- 写路径快照校验收口（六批）：`scripts/aoqi-claim-apply.py`、`aoqi-preclaim-refresh.py`、`aoqi-reback-exchange-apply.py` 严格校验实时快照的 `pets/pack/warehouse` 数组、对象条目与 `id/raceId/level/power/capacity/packCount`，畸形记录阻断领取/兑换计划、拒绝覆盖拥有缓存、写后回读判未验证（读取 JS 遇到畸形精灵记录返回带下标错误，不再过滤）；回归兑换 `cn` 货币串与 `pv/pl/tl` 商店状态、签到 `bagPets` 与每日读取 JS 的 PetDataService 失败、求解/确认候选池、月福利/联盟商店/经验果配置与活动经验果奖励名称读取全部改为严格报错，不再静默跳过或回退空值；补充负向测试。

- 契约与缓存边界收口（五批）：`sim/owned_contracts.py` 严格校验拥有记录与契约归属、拒绝无法解析的契约配对；`aoqi-pet-acquire-utils.py` 拒绝畸形精灵记录；`aoqi-activity.py` 年费候选池拒绝缺失/非法 `evoType`；`aoqi-preclaim-refresh.py` 旧候选池损坏不覆盖；`aoqi-refresh.py` 养成档案 panels/meta 校验通过前不落盘；补充负向测试。

- 输入校验收口（四批）：回归兑换/图鉴/回退校准/进化配置/契约状态/全民挑战与 scan 的配置、面板、模型与缓存读取统一严格化，拒绝损坏 JSON、畸形条目与缺失字段；全民挑战 loop 按真实拥有清单统计契约配对，源兽/星神帕累托状态损坏返回退出码 2；补充负向测试。

- 缓存与配置读取收口（三批）：`aoqi-scan.py` 对损坏拥有缓存/面板/已建模清单与非列表 pets 直接报错并拒绝静默覆盖旧缓存；`aoqi-pet-acquire-utils.py` 官方进化配置读取对损坏与非对象条目报错且不缓存失败结果；`aoqi-lingchuwen.py` 候选池与状态文件改走共享严格加载；补充负向测试。

- 输入校验统一收口（二批）：`aoqi-claim-check.py`、`aoqi-claim-apply.py`、`aoqi-preclaim-refresh.py`、`aoqi-relation.py`、`aoqi-reback-exchange-plan.py`、`aoqi-newbietraining.py` 的配置、拥有快照、进化配置、候选、羁绊与战力表读取统一走共享严格加载/校验，损坏或畸形输入带路径报错、旧缓存损坏拒绝覆盖、兑换规划对损坏输入返回 JSON 错误码 2；`aoqi-activity.py`/`aoqi-daily.py` 的拥有缓存对损坏 JSON、非列表 pets、非对象条目与非法 raceId 标记不可用，避免按部分解析结果放行；补充对应负向测试。

- 培养策略单一事实源：新增 `scripts/aoqi-cultivation-policy.py`，集中维护 `OBJECTIVES`、`RESOURCE_WEIGHTS`、`SUBSYSTEM_RESOURCE_KEYS/SUBSYSTEM_WEIGHTS`、`ACTION_RESOURCE_KEYS`、动作权重解析及目标/瓶颈/动作统一排序键；`aoqi-cultivate-pareto.py`、`aoqi-cultivate-pareto-auto.py`、`aoqi-challenge-bridge.py` 改为复用该模块，删除各自重复的排序与权重实现；新增 `validate_policy`/`validate_action`/`validate_record` 严格校验并在帕累托记录输出、桥接记录与候选读取桥接 `recommendedActions[0]` 时强制执行，权重、分数、加权明细或动作映射不一致直接报错；同步集中维护金币天赋/星神槽升级消耗、星神等级战力表与星神可用最低品质（含培养状态扫描 JS 模板按策略常量注入）及星神战力读取函数 `stargod_power`，统一 `talent_gold_cost` 修复帕累托与自动培养把 6 级及以上天赋单次成本算成 20000 的问题（实际为 1000 金币）；`validate_record` 增加 `nextActions` 与 `priorityActions` 动作集合一致性校验；移除帕累托脚本残留的重复常量定义（改为策略模块对象引用），候选脚本读取桥接文件时严格校验条目 schema 与动作权重；帕累托 `--goal-file` 与桥接 `--candidate-file` 同样校验 schema/结构，未知版本或畸形结构直接报错；`validate_action` 增加成对 `args` 结构、必需参数与已知参数值选项校验，桥接 `topActions` 先过滤不可行动作再截取 3 条，候选读取桥接文件拒绝无法识别的容器结构、混用/类型错误容器及容器内非对象条目；桥接候选与状态/图鉴列表中的非对象条目统一带下标报错；`validate_action` 补充 `stargod equip/unlock-space`、`equipment equip/absorb` 条件必需参数校验；`parse_eras` 集中到 `aoqi-write-utils.py` 并由四个扫描/整理脚本复用，新增 `require_object_list` 公共严格校验；`aoqi-cultivate.py` 的 `build_parser()` 动作选项直接引用策略常量并补 CLI/策略一致性契约测试；桥接索引要求 `stageId` 非空唯一并严格校验字段类型，桥接显式加载损坏关卡元数据中止、损坏精灵索引带路径报错并在计划输出 `sidIndexStatus`，候选图鉴归档/已建模/关卡元数据损坏直接报错，自动培养消耗预检及星神实时槽位读取/解析失败返回阻断原因不再放行；候选脚本公开图鉴索引/官方进化配置损坏或结构非法带路径报错，策略模块新增动作允许参数白名单拦截不属于该 op 的参数；帕累托 analyze/目标 petId 提取与桥接求解阵型提取拒绝畸形条目，损坏面板文件标记 invalid；官方挑战攻略脚本的进化配置/关卡配置/拥有快照损坏或结构非法带路径报错；帕累托 CLI 对状态读取/非法内容友好报错，局部重扫合并严格校验宠物对象与 id，阻断缓存损坏条目/坏时间戳安全跳过；桥接输入文件读取失败带路径报错，goal_pet_ids 与候选 stages 严格校验；候选脚本核心输入文件读取失败带路径报错；公共工具新增严格 JSON 读取、整数列表解析、精灵记录校验与局部重扫合并助手，候选/桥接/攻略/帕累托/扫描/自动培养核心链路统一复用；新增 `tests/test_aoqi_cultivation_policy.py` 覆盖帕累托→桥接→候选→自动培养跨脚本排序与 `resourceWeight` 契约。

- 培养资源权重：`scripts/aoqi-cultivate-pareto.py` 新增 `RESOURCE_WEIGHTS`（源兽升阶 3.0、源兽升星 2.0、星神 1.5、星轮 1.2、元魂 1.0、装备 1.0、专精 0.8、天赋 0.5、等级 0.3）与 `SUBSYSTEM_WEIGHTS` 映射；`subsystem_gap` 改为按权重求和并覆盖等级、天赋、星神、星轮点亮/突破/闪耀、源兽星级/阶数、元魂等级/专属、专精、装备，输出 `subsystemGapWeighted`/`resourceWeights`，全部动作 `priorityScore` 同步按资源权重缩放并输出 `resourceWeight`；排序目标改为 `current_power`、`subsystem_gap`、`power_gap`，同战力时高权重资源缺口不再被低权重原始缺口压过，挑战桥接 `bottlenecks` 同严重度也按加权 `subsystemGap` 优先排序，自动培养同精灵源兽升星/升阶按加权 `priorityScore` 顺序执行；多槽源兽/元魂等级缺口改为有效槽位比例平均，未知动作权重改为显式报错（`ACTION_RESOURCE_KEYS`），元魂觉醒/升级与装备槽位按加权 `priorityScore` 排序，挑战桥接动作与候选 `topAction` 透传 `resourceWeight`，补充跨精灵与顺序回归测试。

- 回归奖励补漏：`scripts/aoqi-activity.py` 新增 `reback-memory`（回归豪礼 TAB1 回忆奖励，`1039_5_0` 读取档位与 `pb` 已领标记，`1039_5_1 {index, ci}` 逐项领取固定奖励，写后重读 `pb` 校验；只读预览/写后摘要输出 `claimableDetails/items/claimedDetails`，默认全活动检查包含该项）；同时明确笼统「领取奖励」先只读汇总全部奖励包装的可领项，不只按最近上下文领取单一活动。

- 竞技场包装：新增 `scripts/aoqi-arena.py`，覆盖 ArenaV3 `16_24_A` 状态/可见对手、`16_24_F` 对手守阵、`16_24_E` 单次挑战与 `16_24_K` 排名达标奖励领取；校验入战区、守阵、每日剩余次数、目标排名及 `ppz`/赛季最高排名，默认只读预览，`--apply --user-said` 写前重读、写后回读次数、排名与已领标记，结果及可选战报只写仓库外。

- 宠物获取链路三轮审计加固：公共 `scripts/aoqi-pet-acquire-utils.py` 的 `1022_1` 回读同时识别同实例 id 原地进化为目标（新增 `inheritedTargetIds`）与新实例 id，修复原地进化成功被误判失败；`build_evolve_js`/`apply_pet_acquisition` 透传 `prereqRaces`，直接新获得（`ch=0`）写前实时发现已拥有前置形态时零写入阻断；`scripts/aoqi-pet-evo.py` 直接新获得 JS 写前同样复核官方前置，已出现前置则拒绝发送 `1022_1`；`scripts/aoqi-claim-apply.py` 仅 `ch=1` 透传 `predRace`，回读校验进化路径前置实例被消耗或变为目标；`scripts/aoqi-reback-exchange-apply.py` 与 `scripts/aoqi-monthly-welfare.py`、`scripts/aoqi-league-shop.py` 的精灵兑换/任选 `PetOpen`/`PetGain` 写前实时读取背包+仓库复核目标未拥有、前置实例 id/raceId/背包位置，`directNew` 计划发现已拥有前置则判计划过期并零写入阻断。

- 宠物获取链路二次审计加固：月福利/联盟商店/回归兑换计划新增跨行目标精灵 raceId 去重（回归兑换同时拦截重复前置实例并回退已占用背包数量）；`scripts/aoqi-claim-apply.py` 计划阻断已拥有目标/重复前置与已有可进化前置时的 `--mode direct` 直接新获得，写前实时复核目标未拥有、前置实例 raceId/背包位置与负载不变量，取回前置校验 raceId，回读严格要求目标数量增加；`scripts/aoqi-pet-evo.py` 严格校验 `evoType` 仅 1/2/3、`evoType=1` 禁止前置进化、`evoType=3` 已有前置时禁止 `--pet -1` 强行直接新获得，进化 JS 增加写前实时复核与写后 raceId 校验；`scripts/aoqi-activity.py` 年费团队送豪礼 QJFK 进化写前实时读取背包+仓库复核目标/前置与路线，写前再次确认前置在背包，禁止陈旧快照直接发送 `1022_1`。

- 宠物获取/进化公共化与写前复核：新增 `scripts/aoqi-pet-acquire-utils.py` 统一 `PetOpen`/`PetGain` 路线解析、`1022_1` 负载不变量、前置取回与进化 JS 模板；月福利商店、联盟商店、回归兑换及签到/活动配置读取接入该公共模块（`evoType=3` 有已拥有前置固定继承，无前置才直接新获得）；计划拒绝多项共用同一前置实例；进化 JS 在发送前实时校验目标未拥有、前置实例 id/raceId/背包位置与负载合法性，写后按写前不存在的目标实例与前置实例消失判定成功，避免回读误判。

- 任选自选领取链路补齐：年费团队送豪礼 `PetOpen` 按官方 `evoType` 支持无前置直接新获得/有前置继承；每日签到 `PetOpen evoType=3` 有已拥有前置优先继承；月福利商店与联盟商店 Choice 增加已拥有阻断，`PetOpen` 购买后串接取回前置与 `1022_1` 进化/直接新获得，`PetGain` 购买后校验目标入库，最终回读与写统计合并购买与进化。

- 修复只读检查在无头会话偶发漏报：VIP 礼包读取等待 `VipService` 就绪并尝试 `init()`；皮肤读取调用 `ChangePetSkinService.init()/loadConfig()` 并等待背包数据就绪；回归兑换预览标签按 `evoType` 显示为仅新获得/仅放入进化/新获得或进化。补充回归兑换实时 JS 字段透传与只读就绪测试。

- 修复回归兑换商店实时回包未透传 `evoType`/`directNew`，导致 `evoType=3` 可直接新获得的精灵（如 `[灵初]大漠沙海·洛萨`）被误判为缺少进化前置而阻塞的问题。

- 星神品质下限：星神穿戴与星神槽升级只允许金色及以上（品质 >= 5），帕累托星神空槽候选放宽到金色与红色（按品质/库存排序，收益按实际品质计算），自动培养只升级金色及以上槽位，培养状态扫描同步采集金色及以上库存，紫色及以下被过滤或阻断。

- 星神猎取包装：新增 `scripts/aoqi-stargod-hunt.py`，覆盖猎星状态 `2_4_A`、单次 `2_4_B`、50 连猎 `2_4_N`（×1/×10/×25）与神之境界五连猎 `2_4_T`（金币 80000），按 `sgms` 解析五境界解锁与消耗，默认只读预览，写前重读与写后轮询回读金币/库存，接入 `kind:nurture` 门禁与共享写响应分类，结果只写仓库外。

- 星神魔盒兑换包装：新增 `scripts/aoqi-stargod-exchange.py`，覆盖兑换中心 page11 星神魔盒四页签只读概览与 `1008_20240301_shop_2` 自选兑换（目标/材料品质、限定/万变与限购校验，阻断钻石消耗，写前重读、写后轮询回读目标/材料/限购，`kind:select` 门禁与共享写响应分类），默认只读预览。

- 无用精灵批量卸下：新增 `scripts/aoqi-cultivate-unload.py`，按帕累托进化链的无用口径（进化前位/重复实例，可选 `--include-dominated`）筛选背包精灵，批量卸下所有非万变普通星神并回读；仓库精灵跳过单列，默认只读预览，`--apply` 写入。

- 星神空槽识别修正：真实快照空槽为 `state=0` 且槽等级 `level>0`，培养扫描保留空槽等级、星神读取以 `level>0` 判定槽已开启、帕累托空槽配对改为 `defineId=0` 且非万变并排除 `level=0` 未开启槽。

- 精灵储物移动方向补齐：`scripts/aoqi-pet-move.py` 新增 `--direction storage`，走 `PetDataService.sendPet2Storage` 放回仓库并回读校验，保留默认 `pack` 取回背包与满包阻断。

- 星神专用背包接口补强：`scripts/aoqi-cultivate.py` 的 `--op stargod` 新增 `--stargod-action unlock-space --stargod-unlock-count N`（`2_4_Z`，按官方表校验摘星神器与钻石并回读），卸下前校验专用背包 4+`starGodUnLockPack` 容量并在满包时阻断，卸下回读同时校验专用背包与全局库存，修复实际卸下成功被误报为未回库的问题。

- 进化包装防重复：`scripts/aoqi-pet-evo.py` 在目标精灵已拥有时拒绝规划进化或直接新获得，只读状态新增 `target_owned` 判定，避免再次发送被服务端拒绝的重复 `1022_1` 请求。

- 回归兑换修复：PetOpen `evoType=3`（新获得或进化）在有已拥有前置时优先使用前置实例放入进化继承（`1022_1 {pi:<前置实例>, ch:1}`），无已拥有前置时才直接新获得（`{pi:-1, ch:0}`）；只读预览、推荐规划与写包装统一按前置拥有状态选择路径。
详细变更见 [docs/releases/unreleased.md](docs/releases/unreleased.md)。


- 账号与活动工具链：新增永恒战场 `scripts/aoqi-eternalbattlefield.py`（`1008_20240705_ebf0/ebf4/ebf7/ebf2` 状态、普通关卡挑战、周挑战与进度奖励，默认只读预览，`--apply --user-said` 写后回读校验）；
  新增排位赛单局 `scripts/aoqi-qualifying.py`（`16_6_0` 状态、`16_6_5/16_6_7` 匹配准备、
  `16_6_11/16_6_12/16_6_13` 事件与超时 `16_6_6/16_6_14` 清理），默认只读预览，`--apply --user-said` 才执行一局并回读校验，
  未设守阵/非开放时间/匹配冷却阻断且不自动改守阵；新增奥奇之星 `star-rank`（排位之星等 43 期）进度奖励与宝箱读写包装；新增小诺生日通行证 `xnb-pass` 活动包装（只读进度/任务/30 档奖励、免费固定材料 `--apply`、
  已购付费档固定材料 `--xnb-pass-include-paid`、免费第 30 档强化与付费任选 `kind:select` 回读校验）；
  写闭环、不确定写两态字段与仓库外输出校验统一，凭据目录迁移与旧登录历史回退，活动/整理 JS 输出补齐 pending 字段；
  无头页面就绪检查补充 SocketClient 连接校验与系统 Chromium 路径回退，无头启动启用 SwiftShader 并预检 WebGL，
  连接失败区分 CDP 与无头浏览器模式，加载卡住诊断补充 WebGL 不可用与未连接状态，排位预览连接失败不再打印“当前可开赛”。

- 工程与文档：新增挑战→培养只读桥接 `scripts/aoqi-challenge-bridge.py`（阵容瓶颈、战报标记、只读培养动作与刷新命令）、帕累托 `--goal-file`/`--goal-pet-ids` 目标加权、
  候选 `--bridge-file` 合并（`cultivate_for_stage`/`ready_to_challenge`）与逐梦之途闭环失败时输出只读 `cultivation-plan.json`；
  脚本文档拆分与索引链接、未发布变更明细归档、静态护栏细化到次级输出参数；排位单局新增共享战斗摘要 `battleSummary`、
  原始 `br` 可选 `--battle-log-out` 独立文件、守阵上阵数/空位与重复槽位及对手强度非阻断告警和清理状态输出，结算补实战面板对比
  `actualBattleComparison`（匹配强度对比标明 `basis`），单精灵战报统计与 `battleLogReport`，战斗日志拒绝覆盖/与结果同路径/写失败降级；
  排位摘要单次输出且只在结算缺 `br` 时提示日志缺失；可视化/培养/扫描/字典抓取复用统一 Chromium SwiftShader/WebGL 预检、
  共享 `launch_game_page` 登录上下文与就绪超时 helper；挑战推荐网页版补本地模型三档筛选、多步进化前置链、搜索、统计口径切换与复制推荐，CLI 补进化前置校验、`nextAction=get_prerequisite` 与 `--stats-scope`。

- 挑战推荐四期：共享前置节点 `schema /4`、16 层前置链与截断标记、节点获取状态、网页/CLI 统一拥有统计口径。

- 挑战推荐五期：CLI/网页统一图鉴多形态候选实体与 id 排除、缺字段理由改标图鉴未收录、前置状态分布与筛选、网页显示更多/收起与复制条数选择、候选池结构校验。

- 模拟校准与门禁补强：`[连携储备]` 改为拥有者出手结束后转为 `[连携]`、下一次己阵精灵出手才触发额外出手；`321815` 极补齐契约龙炎神运技减伤与前 3 回合基础生命上限生命补给、超杀灵盾按基础生命计算、变身后立刻额外出手 1 次（`extra_actions`，另保留 1 次[连携]待下一次己阵精灵出手触发）；校准从战报 `shp` 写入 `enemy_initial_shield`/`own_initial_shield` 并修复 `calibrationDiffs` 重复追加，`replay_gate` 增加进场灵盾校验；`confirm` 默认策略与 `replay_gate` 统一为 `column` 并强制 `max_soul_masters` 门禁。

- 模拟门禁一致性补强：`sim/confirm.py` 与 `sim/replay_gate.py` 统一完整养成档案口径，`replay_gate.py` 支持 `--flags-file/--stargod-file/--astrolabe-file/--yuanhun-file/--effects-file` 并把档案文件与计数写入 `profileFiles` 审计，`scripts/aoqi-lingchuwen.py calibrate` 自动生成的 `replayGate` 命令带齐养成档案参数，并从服务端战报与拥有清单推导生效契约配对写入校准关卡 `own_contracts`；`confirm.py` 读取关卡 `own_contracts` 校验召唤师/契约兽 cell1/cell2 站位（可选配对：仅召唤师上阵不强制契约兽，契约兽在阵缺召唤师或位置错误报错）并按生效配对自动补入校验池与模型检查。

- 模拟模型与变身修正：`sim/models/317791.json` 新时代友军生命乘区改为按友军数量每名 +6.24% 计算（`stat_mul_ally_named`）；`op=transform` 变身期间暂挂原形态入场被动 `self` 增减伤并在还原时恢复，补充模型与变身回归测试。

- 模拟模型校准：`sim/models/318243.json` 图鲁斯入场生命上限按战报校准为面板 ×1.04，补充模型回归测试。

- 契约兽模型修正：`sim/engine.py` 将契约兽按正常上阵单位处理（可选中、进入主行动队列、随主人阵亡），取消额外跟随出手，并更新契约模型回归测试。

- 模拟模型与复活门禁：`sim/engine.py` 禁止 `revive_flat`/`revive_from_src`/治疗复活选择/`top_hp_dead_ally`/挂起复活把随主人阵亡的契约伴随单位复活为不可选中存活单位；`model_assumption_uses` 增加 `mainTurn`/`alreadyActedThisRound` 诊断字段，`Battle(stop_on_assumption=True)` 在首次实际出手触发占位假设后中止该场；`sim/models/713.json` 小天普通技/超杀倍率按旧式标准单体 1.0/2.0 明确并清除 `model_assumptions`。

- 求解预算与剪枝：`sim/solve.py` 新增 `--max-evals`（整轮模拟场次上限，输出 `evalGuard` 审计）、`--progress-every`（累计进度写 stderr）与 `--prune-assumption-uses`（占位假设实际出手即中止该场并按剪枝处理），`Evaluator`/`PoolEvaluator` 共享预算与剪枝守卫。

- 求解/确认预算一致化：`sim/solve.py` 的星神、星轨与交替联合搜索接入共享 `EvalGuard` 的预算/墙钟时限/占位假设剪枝/进度（输出 `budgetExhausted`）；`sim/confirm.py` 新增 `--max-evals/--time-limit/--progress-every`，多 seed 跳过任务标记 `skipped` 并输出 `evalGuard`，未完成全部 seed 时判定 `incomplete_seed_sweep`（退出码 3）；`scripts/aoqi-lingchuwen.py prepare` 抽出 `build_solve_command`/`build_confirm_command` 并透传 `--confirm-max-evals/--confirm-time-limit/--confirm-progress-every`；`scripts/aoqi-lingchuwen-loop.py` 实时转发 `[progress]/[solve]/[confirm]` 进度行。

- 求解/确认执行闭环补强：`sim/solve.py` 最终多 seed 复评按任务执行前检查预算/墙钟时限，worker 到点返回 `skipped` 并退回预算，`--prune-assumption-uses` 在复评战斗中也中止占位假设出手；`sim/confirm.py` 的敌方攻击敏感性复测接入 `ConfirmEvalGuard`（计入 `evalGuard`、受预算/时限/进度约束，已阻断时跳过并记录原因，预算/时限未完成判 `incomplete_sensitivity`）；`scripts/aoqi-lingchuwen.py prepare` 不缓存错误、超时、预算耗尽或未完成复评结果，并在 `prepare.confirm`/成功摘要中保留 `seed_sweep`、`evalGuard` 与敏感性状态；`scripts/aoqi-lingchuwen.py` 与 `aoqi-lingchuwen-loop.py` 子进程超时按进程组清理整棵子进程树。

- 求解/确认执行闭环再补强：`sim/confirm.py` 顺序路径逐任务检查预算/时限，worker 因时限跳过的任务通过 `ConfirmEvalGuard.release()` 退回预留预算，敏感性跳过原因按 verdict 优先级输出并增加 `sensitivity_blockers`；`scripts/aoqi-lingchuwen.py` 非流式子进程超时也按进程组清理，`build_confirm_command` 透传与求解一致的 `--max-rounds`，`prepare` 失败分类区分 `incomplete_seed_sweep` 与无解并标记 `retryable`。

- 求解/确认闭环再完善：`sim/engine.py` 的 `Battle` 支持 `deadline`，到墙钟时限在回合/主行动及 `_take_turn` 内连携/额外出手/契约出手循环中止并标记 `deadline_exceeded`，`solve.py`/`confirm.py` 搜索、复评、敏感性与多 seed worker 将其按 `skipped`/`time_limit_exceeded` 处理并退回预算；`sim/confirm.py` 为面板缺口增加 `incomplete_panels` verdict（未过关时仍判失败），与 `sensitivity_skipped_reason=panel_gaps` 一致；`scripts/aoqi-lingchuwen.py` 新增 `prepare --policy`（默认 `column`）并同时透传求解/确认、写入缓存键与摘要，`solve_command_timeout()` 使求解子进程超时覆盖 `--solve-time-limit`；`scripts/aoqi-lingchuwen-loop.py` 透传 `--policy`，并按候选数/并行度与确认阶段估算 `prepare` 外层超时。

- 百变阵加成接入：新增 `sim/affix.py` 固化官方 0..9 号阵法属性描述与效果，`Battle` 读取 `stage.own_affix` 并只作用于己方 A 侧；`sim/solve.py` 新增 `--affix/--affix-search/--affix-top-k`，对前 K 个候选在全部 `--battle-seeds`（未指定时用 `--battle-seed`）上逐个比较 1..9 号加成，按跨 seed 稳健键选择并写入结果 `ownAffix`/`affixSearch`；`sim/confirm.py` 新增 `--affix` 透传并在摘要/关卡行回显 `ownAffix`；`scripts/aoqi-lingchuwen.py prepare` 默认透传 `--affix-search`，把选中加成传给 confirm 并写入 `prepare.ownAffix`/摘要与 `nextSteps` 写阵命令 `--affix`；`scripts/aoqi-lingchuwen-loop.py` 把 `prepare` 选中的加成传给写阵。

- 求解闭环补强：`sim/solve.py` 新增 `--time-limit` 墙钟时限，自动读取关卡 `own_contracts` 单配对（显式 `--summon-pair` 覆盖），多 seed 复评每次计入预算/时限并把跳过的 seed 标记为 `skipped`（`seed_sweep.incomplete` 时结论为 `incomplete_seed_sweep`）；`scripts/aoqi-lingchuwen.py prepare` 与 `scripts/aoqi-lingchuwen-loop.py` 透传 `--solve-max-evals/--solve-time-limit/--solve-progress-every/--solve-prune-assumption-uses/--solve-max-rounds`（流式转发求解进度，缓存键纳入限制参数），关卡已有 `own_contracts` 时只跑关卡固定配对且单配对不再手工注入 `--summon-pair`；`aoqi-lingchuwen-loop.py` 回放门禁统一拼接星神/星轨/元魂/效果/`flags` 养成档案参数。

- 模拟门禁与产物治理：`scripts/aoqi-refresh.py` 刷新 panels 后原子同步 `aoqi-sim-profile/panels.json` 与 `meta.json`，`check_freshness` 对档案面板缺项/内容不一致判过期；`sim/confirm.py` 强校验回放 schema/检查项/胜负复现/battleId/战报原文存在与 sha256；`sim/replay_gate.py` 摘要增加 `stage`/`battleLogSha256`，`calibrate` 记录 `fightFileSha256`；`sim/solve.py` 候选阶段预剔除 transform 可达占位模型（`--allow-model-assumptions` 可保留）并输出 `assumptionExcluded`/`candidateStats`/结构化 `blockReasons`，`prepare` 透传并在阻断/确认失败时落盘 `blockReasons`；`aoqi-lingchuwen.py` 与 `aoqi-lingchuwen-loop.py` 默认产物改到仓库外 `aoqi-lingchuwen-artifacts/`。


- 模拟与回放校准：多 seed 复评与战报回放门禁，详见未发布变更明细；全民挑战 `prepare` 接入账号养成档案/过期告警，新增 `calibrate` 战报校准，
  超杀门槛统一 100 气势，`replay_gate` 支持契约配对注入与 `writeResponse.br`，官方阵型 `ps` 映射回归测试固定 `all + B 先手（first_side=B）`。
  候选池只接受背包 `bag=pack` 精灵（仓库精灵需先取回背包重扫），契约兽进场生命改为显式 `lifeMult` 才放大；致死伤害反推攻击力下界
  `min_pa/min_ma`；新增 `sim/log_events.py` 解析首条主行动前 `orrt=2` 开场动作并产出 `model_gaps`；`confirm.py` 增加 `--replay-file`、
  开场模型缺口与敌方双攻 1.5x/2.0x 敏感性门禁；`replay_gate.py` 按实例 id 解析日志阵容；`sim/engine.py` 的 `all` 模式支持 `rule.first_side` 先手与
  跳过本轮死亡单位接替主行动，新增 `op=transform` 单次出手变身与大回合开始形态快照，`sim/models/322485.json` 建模星绛大回合变身；`
  `scripts/aoqi-lingchuwen.py` 校准改回 `all + first_side=B`；`model_assumptions` 声明占位倍率，占位模型实际出手时由 `confirm.py` 升级为模型缺口；星神命中/闪避按灵初规则派生 `抵抗之力`/`强化之力` 并经 `aoqi-sim-profile.py` 从星轨/元魂属性行提取 flags 写入 `effects.json.flags`；求解器搜索与多种子复评将「占位模型实际出手」纳入硬约束（`cleanCount`/`assumptionCount`、`incomplete_model`），全民挑战 `prepare` 默认按 `--battle-seeds 1,2,3` 多种子复评；`op=copy_buffs` 与 `transform_only` 模板保护；致死伤害反推扣除攻击方 `battle_start` 增伤；`aoqi-lingchuwen.py prepare` 缺实际面板默认阻断并支持定点刷新、并行求解与缓存；新增 `scripts/aoqi-lingchuwen-loop.py` 单命令编排闭环。

- 全民挑战·温（lingchuwen）：新增 `scripts/aoqi-lingchuwen.py`（`1019_0` 状态、`1019_1_0` 普通阵挑战、`1019_1_2` 重置，默认只读预览，写操作 `--apply --user-said` 并回读校验；`--op prepare` 本地比较普通阵与合法契约配对求解结果后确认并输出阵型 `ps` 预览与下一步命令，内置每日胜场硬限制）；`sim/solve.py` 新增 `--pool-top` 预筛与 `--owned-file` 契约校验，`sim/confirm.py` 新增 `--owned-file` 契约校验与无门槛关卡默认门槛 0，新增 `sim/owned_contracts.py`；补齐前 3 阵关卡 `sim/stages/wen2.json`/`wen3.json` 与金玉 `sim/models/319012.json`；新增离线测试并更新脚本/测试索引。


- 回归兑换推荐流程：兑换建议前先运行只读规划脚本，按图鉴评分、前置拥有与预算比较可行组合，不以“直接获得优先”替代战力比较；补充预算单项排序回归断言并稳定非流式超时进程组清理测试的就绪文件写入。
