# 未发布变更明细

返回变更记录：[CHANGELOG.md](../../CHANGELOG.md)

### 账号与活动工具链
- 任选自选领取链路补齐 `PetOpen` 分类与进化串接：`scripts/aoqi-activity.py` 年费团队送豪礼 `QJFK_PET_POOL` 逐项写入官方 `evoType/directNew`，`--qjfk-evolve` 无已拥有前置且 `evoType=3` 时走 `1022_1 {pi:-1, ch:0}` 直接新获得、有前置时优先继承；`scripts/aoqi-daily.py` 签到自选 `PetOpen evoType=3` 有已拥有前置优先继承、无前置直接新获得，`--select-prereq-id` 支持 evoType=2/3；`scripts/aoqi-monthly-welfare.py` 与 `scripts/aoqi-league-shop.py` 的 Choice 增加已拥有目标/已开启选项阻断（`option_owned`），PetOpen 计划生成 `petChoice` 并标注 `buy_then_evolve`，购买成功后按需取回仓库前置并调用 `aoqi-reback-exchange-apply.py` 的 `1022_1` 进化/直接新获得，PetGain 购买后校验目标 raceId 入库，最终回读与写统计合并购买与进化，补充对应离线测试。
- `aoqi-vipgift.py`/`aoqi-petskin.py` 只读检查增加服务初始化与数据就绪等待，避免无头会话因服务懒加载误报读取失败；`aoqi-reback-exchange-apply.py` 预览按官方 `evoType` 标注兑换类型；新增回归兑换实时 JS 透传测试。
- 修复回归兑换商店实时回包漏传 `evoType`/`directNew` 导致 `PetOpen` 中 `evoType=3` 可直接新获得的精灵被误判为缺少进化前置的问题；补充活动测试断言。
- 星神品质下限：`scripts/aoqi-cultivate.py` 星神穿戴与星神槽升级要求目标/当前槽位品质 >= 5，`scripts/aoqi-cultivate-pareto.py` 空槽候选改为金色及以上（按品质/库存/defineId 排序，收益按实际品质计算）并跳过紫色及以下槽位的缺口与升级动作，`scripts/aoqi-cultivate-pareto-auto.py` 快照与实时槽位升级只取品质 >= 5，`scripts/aoqi-cultivation-scan.py` 星神目录库存改为采集品质 >= 5；同步测试与说明。
- 星神猎取包装：新增 `scripts/aoqi-stargod-hunt.py`，封装星神猎取页 `2_4_A` 只读状态（`sgms` 五境界可用位、`iad`、金币/钻石、星神库存与每日任务第 1 项「猎取星神」进度）及写接口单次 `2_4_B {mi, c}`、50 连猎 `2_4_N {c, mi}`（倍数 1/10/25，消耗与获得按 50×倍数）、神之境界五连猎 `2_4_T {ht:2, c}`（80000 金币，不实现钻石入口）；计划校验境界解锁与金币，`--apply --task --user-said` 走 `kind:nurture` 任务契约门禁，写前重读、写后轮询回读金币扣减与库存并解析 `pisa/pisan/exp` 奖励，接入共享写响应分类与不确定写两态统计，结果只写仓库外；新增 `tests/test_aoqi_stargod_hunt.py`。
- 星神魔盒兑换包装：新增 `scripts/aoqi-stargod-exchange.py`，封装兑换中心（`exchangecenter`）星神魔盒四页签只读概览与 `1008_20240301_shop_2` 兑换写接口（红换红 `4832` 周限 1、金换红 `5824` 总限 1、金换金 `4834` 无限、紫换金 `4835` 无限随机金）；计划校验目标/材料品质、限定/万变、库存总数与限购周期，红换红非活动期钻石消耗直接阻断；`--apply --task --user-said` 需已批准 `kind:select` 任务契约并在写前重读限购/库存、写后轮询回读目标增加、材料扣减与限购计数，接入共享写响应分类与不确定写两态统计，结果只写仓库外；新增 `tests/test_aoqi_stargod_exchange.py`。
- 星神空槽识别修正：`scripts/aoqi-cultivation-scan.py` 保留空槽 `level`；`scripts/aoqi-cultivate.py` 的 `read_stargod_slots_live` 以 `level>0` 判定槽已开启（不再用表示占用的 `isAvailable()`），真实空槽可装备；`scripts/aoqi-cultivate-pareto.py` 空槽条件改为 `defineId=0` 且非万变并保留 `state=1` 旧兼容。
- 精灵背包/仓库互转补齐：`scripts/aoqi-pet-move.py` 新增 `--direction storage`（`PetDataService.sendPet2Storage(pi, 0)` 放回仓库）及写后回读校验，默认仍为 `pack` 取回背包与满包阻断；`tests/test_aoqi_pet_move.py` 同步覆盖两方向。
- 无用精灵批量卸下：新增 `scripts/aoqi-cultivate-unload.py`，复用 `aoqi-cultivate-pareto.py` 的进化链分析筛选 `evolutionPredecessor`/`duplicateInstance`（`--include-dominated` 可选纳入 `dominated`），用 `aoqi-cultivate.py` 的星神卸下计划逐槽调用 `2_4_F` 并回读；背包 `pack` 之外的仓库精灵跳过并列入 `skippedWarehouse`，万变星神格单列不计入可卸；默认只读预览，`--apply` 写入，过期状态默认拒绝（`--allow-stale` 可覆盖），结果只写仓库外。
- 星神专用背包解锁与卸下回读修正：`scripts/aoqi-cultivate.py` 新增 `--op stargod --stargod-action unlock-space --stargod-unlock-count N` 包装 `2_4_Z {pi,uln}`，按页面同源 `UN_LOCK_SPACE` 表校验 `摘星神器`（3090）与钻石并回读 `starGodUnLockPack`/容量/扣减；星神卸下前检查专用背包容量（4+`starGodUnLockPack`）并在满包时阻断，写后回读同时校验专用背包与全局库存（修复 `2_4_F` 进入专用背包被误报未回库）。
- 精灵进化防重复：`scripts/aoqi-pet-evo.py` 的 `evaluate_evolve_state` 在目标 raceId 已拥有且前置仍存在时判 `target_owned`，`plan_evolve` 在目标已拥有时拒绝规划进化或直接新获得，避免重复发送 `1022_1`。
- 签到自选闭环与写前/写后校验补强：`scripts/aoqi-daily.py --op select` 对 PetOpen/PetGain 写前实时读取背包+仓库刷新拥有缓存并校验前置（快照失败零写入中止），PetOpen 按 `evoType=1/3` 直接新获得或 `evoType=2` 已有前置实例（自动选择或 `--select-prereq-id`）在 `1019_1` 后串接 `1022_1`，写后要求 `bX.oo`、目标 `pg=true` 且实时持有目标 raceId，PetGain 仅发 `1019_1` 并校验 `pg=true` 与实时持有；偶数天神运极品写前要求 `reachCombo` 明确为 `false`（缺失/`null`/校验错误阻断），写后必须为 `true`；修复 `--select-option` 与 `--select-race` 组合未写入 `selectedRaceId` 的问题；`scripts/aoqi-activity.py` 回归签到写后 `act.final` 补 `claimedDetails`；同步测试与账号操作/脚本索引说明。
- 签到自选与活动只读明细修正：`scripts/aoqi-daily.py --op select` 按官方 `signgetprize.js`/`ActStrengthenPayment` 补齐偶数天 StrengthenCombo 神运极品协议（`1019_1 {ai,bi,ch:0,pi,ci}`，材料补偿 `{ch:1,pi:-1,ci}`，`--select-pet-id` 指定背包目标实例并校验候选 raceId/`checkPetIsReachCombo`，写后回读校验）；PetOpen/PetGain 选项输出 `po`/`pg` 已开启/已获得状态并阻断，PetOpen 按 `pet-evo-config.json` 的 `evoType` 区分直接新获得与需前置（`evoType=2` 用拥有缓存核验，缓存不可用阻断）；`normalize_sign_state` 不再嵌入完整 `selectOptions`，状态仅保留 `optionCount`；`scripts/aoqi-activity.py` 回归签到 `rLoginRead` 将 `go` 转为 `claimedDetails`，只读预览/写后与 `summarize` 均展示历史已领明细（旧结果回退 `initial.claimedDetails`）；`scripts/aoqi-eternalbattlefield.py --op info --apply` 强制忽略 `--apply` 并按只读处理；同步测试与索引说明。
- 回归/签到工具链补强：`scripts/aoqi-reback-exchange-apply.py` 执行中门禁或校验异常时保留已完成项 outcomes 并继续写后回读与缓存刷新，结果不再丢失；`scripts/aoqi-activity.py` 为回归每日任务输出按类型聚合的 `taskProgress`（当前进度/已领档位/可领档位/下一档需求与奖励），回归签到输出 `rewardDesc`、`claimableDetails` 与 `claimedDetails`；`scripts/aoqi-daily.py` 新增 `--op select` 签到任选自选奖励包装，按官方 `SignGetPrize` 配置生成 80 精灵选项+材料补偿及神运极品选项表，校验 `kind:select` 契约 `step` 后发送 `1019_1 {ai:5784, bi, ch}` 并回读 `bX.oo`/`po`/`pg`；`scripts/aoqi-eternalbattlefield.py` 修正 `--op info` 计划为只读 allowed，`claim-progress` 不确定写明确提示 ebf0 无进度已领核验字段且禁止自动重试；同步测试、索引与说明。
- 回归兑换元数据与写包装按官方 simpleParams/evoType 修正：`scripts/aoqi-activity.py` 保留官方 `PetOpen`/`PetGain`/`Choice` 类型，`PetOpen` 中 `evoType=1/3` 标记 `directNew` 免前置、`evoType=2` 才要求已拥有前置；`scripts/aoqi-reback-exchange-plan.py` 按 `directNew` 标注新获得或进化；`scripts/aoqi-reback-exchange-apply.py` 新增 `--choice-race` 支持任选商品 `ch` 选项，PetOpen `directNew` 使用 `1022_1 {pi:-1, ch:0}` 并在兑换后进化/回读；`tests/test_aoqi_activity.py` 逐项对照官方配置校验分类，`tests/test_aoqi_reback_exchange_apply.py` 覆盖任选与直接新获得，账号操作与脚本索引同步说明。
- `scripts/aoqi-reback-exchange-apply.py` 新增 `--star-trace-count N`：商品 `154` 对同一目标精灵按未点亮非专属星迹链依次生成多条兑换步骤并检查条数/限购/余额，单会话逐条发送并校验星迹链索引与回读；兑换完成门禁 surface 同步携带目标精灵名；补充对应单测与账号操作说明。
- 回归兑换商店禁换皮肤碎片（163）：`scripts/aoqi-activity.py` 将其加入 `REBACK_EXCHANGE_FORBIDDEN_GOODS`，只读预览过滤、apply 端硬阻断；补充对应回归测试与账号操作说明。
- 登录历史与 JS 两态字段：`scripts/aoqi-scan.py` 的 `bind_from_history` 在默认登录目录无历史时回退读取旧仓库内 `.aoqi-login/profile/Default/History`；
  `scripts/aoqi-activity.py`、`scripts/aoqi-pet-organize.py` 的 JS 输出与活动 `select.evolution` 嵌套结果补齐 `ambiguousConfirmedWrite/ambiguousPendingWrite`
  并在回读确认时同步扣减；`scripts-index.md` 的脚本补充说明改为指向 `repo-reference.md` 章节锚点，`tests/test_aoqi_write_utils.py` 静态护栏按次级路径参数逐项校验。
- 写结果与输出路径统一收口：`scripts/aoqi-write-utils.py` 新增 `finalize_write_result`，统一补齐 `ambiguousConfirmedWrite/ambiguousPendingWrite`、
  `writeUncertain/verifiedByReadback` 并幂等追加不确定写告警；`scripts/aoqi-cultivate.py`、`aoqi-newbietraining.py`、`aoqi-pet-evo.py`、`aoqi-pet-organize.py`、
  `aoqi-pet-move.py`、`aoqi-activity.py` 及单写脚本全部接入公共助手，`aoqi-pet-evo.py` 保留旧 `ambiguousConfirmedByReadback` 兼容字段；
  `scripts/aoqi-preclaim-refresh.py` 拥有缓存路径与 `scripts/aoqi-cultivate-pareto-auto.py --blocked-cache` 统一经过 `assert_outside_repo` 仓库外校验，
  `tests/test_aoqi_write_utils.py` 静态护栏覆盖 `--owned-out/--blocked-cache/--stage-out/--battle-log-out/--battle-log-dir` 与两态统计助手接入。
- 账号凭据目录迁移：`scripts/aoqi-scan.py` 与 `scripts/aoqi-gui.py` 默认凭据目录改为仓库上级 `.aoqi-login`，默认路径缺少 `account.json` 而旧仓库内 `.aoqi-login`
  存在时由 `load_account` 复制迁移并保持 600 权限（保留旧文件），`scripts/fetch_h5_pet.py` 同步优先读取仓库上级目录。
- 写闭环与回读确认补全：`scripts/aoqi-cultivate.py` 的经验果转换、等级、天赋、双星、星神、星轮、源兽、元魂、专精、装备写链路统一接入共享 `classify_write_resp`，
  新增 `call_xt_write / call_service_write / record_write_status / finish_after_write`，XT 写响应严格校验 `r`，服务写按无 `r` 兼容，明确失败不再继续回读，
  超时/缺 `r`/`$`/异常按不确定写等待写后回读并以 `verifiedByReadback` 决定成败、累计 `writeAttempted/writeOk/ambiguousWrite/ambiguousConfirmedWrite/warnings`，自动转换经验果结果合并到等级任务写统计；
  `scripts/aoqi-pet-move.py` 新增 `apply_move_result` 对写响应分类并在取回超时但回读背包确认到位时判成功，保留非写读回错误；`scripts/aoqi-pet-organize.py` JS 模板注入共享 `classifyWriteResp`，
  搬回仓库/取回背包响应异常时先以 `listPack` 回读确认已移动/已到背包再继续并累计不确定写统计与告警；`scripts/aoqi-newbietraining.py` 新增 `evaluate_formation_write` 与 `verify_op_effect_by_state`，
  阵型超时但回读 `svc_ps` 匹配、普通写/自动挑战不确定但写后 `1034_2_0` 状态变化确认、批量领取不确定但写后 `tr` 已含任务时判回读确认成功并清理对应写错误，阵型/首领战/自动挑战步骤与摘要统一暴露写统计和 `warnings`，直接战斗多次尝试累计写计数。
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
- 模拟口径修正：`sim/models/*.json` 与 `sim/engine.py` 的「全属性」效果不再包含速度（全属性按超物攻/超魔攻/超物防/超魔防四维建模，关卡 `rule.stats_add` 同步排除 speed）；`sim/engine.py` 新增 `enemy_chance` 关卡字段并在 `enemy_build.chance_fields` 审计；`scripts/aoqi-newbietraining-fallback.py` 按战斗日志命中/暴击/格挡结果推导敌方概率下界写入 `enemy_chance`（`enemy_inference` 记录 `battle_log_outcome_lower_bound`），`aoqi-lingchuwen.py calibrate` 读取养成档案计算己方概率并记录 `own_affix`；补充模型全属性、关卡规则与敌方概率下界回归测试。
- 求解/确认闭环再完善：`sim/engine.py` 的 `Battle` 新增 `deadline` 参数与 `deadline_exceeded`/`aborted` 标记，在开局前、每大回合与每次主行动后检查墙钟时限，超时返回 `score=-1e15`、`winner=None`；`sim/solve.py` 的 `_guarded_battle_eval`/`Evaluator`/`PoolEvaluator`/`evaluate_result_with_plans`/`_seed_sweep_worker` 与 `sim/confirm.py` 的 `evaluate`/`enemy_attack_sensitivity` 透传 `deadline`，中止场次按 `skipped`/`time_limit_exceeded` 处理并退回预留预算；`sim/confirm.py` 新增 `incomplete_panels` verdict（仅 `clears_threshold` 时），与面板缺口导致的 `sensitivity_skipped_reason=panel_gaps` 统一，摘要输出 `policy`；`scripts/aoqi-lingchuwen.py` 新增 `--policy`（默认 `column`），`build_solve_command`/`build_confirm_command` 同时透传并写入求解缓存键、`prepare.policy`、`prepare.solveLimits` 与 `build_prepare_confirm_summary`，新增 `solve_command_timeout()` 按 `max(--solve-timeout, --solve-time-limit + 30)` 限制求解子进程，`prepare.solveLimits.subprocessTimeout` 记录实际值；`scripts/aoqi-lingchuwen-loop.py` 透传 `--policy` 并新增 `estimate_prepare_timeout()`，按拥有清单候选数、`--solve-jobs` 波次与确认超时累加外层超时。
- 求解/确认执行闭环再补强：`sim/confirm.py` 的 `ConfirmEvalGuard` 新增 `release()`，顺序路径改为逐任务 `begin()` 并在任务前检查时限，并行路径对 worker 到点返回 `skipped` 的任务退回预留预算；`collect_sensitivity_blockers()` 按 `rule_gaps > model_gaps > incomplete_replay > incomplete_seed_sweep > panel_gaps` 的 verdict 优先级生成 `sensitivity_blockers` 与 `sensitivity_skipped_reason`；`scripts/aoqi-lingchuwen.py` 的非流式 `_run_json_command` 改为 `Popen(start_new_session=True)` + 超时 `killpg` 清理整棵子进程树，`build_confirm_command` 将 `--solve-max-rounds` 转为 `--max-rounds` 传给 confirm，新增 `classify_prepare_failure()` 将未完成多 seed 复评与无解区分并输出可重试提示，`prepare["confirm"]` 保留 `sensitivity_blockers`。
- 求解/确认执行闭环补强：`sim/solve.py` 最终多 seed 复评不再预先一次性占用全部预算，顺序路径在每个任务执行前调用 `EvalGuard.begin()`，并行路径把 `deadline`/`stop_on_assumption` 传入 worker；worker 到点返回 `skipped`/`time_limit_exceeded`，父进程对跳过任务调用新增的 `EvalGuard.release()` 退回预算并更新 `timedOut`/`exhausted`，`evaluate_result_with_plans(..., stop_on_assumption=True)` 在占位假设实际出手后中止战斗并标记 `pruned`；`sim/confirm.py` 的 `enemy_attack_sensitivity` 支持传入 `ConfirmEvalGuard`，逐档调用 `begin()`/`record()` 并将敏感性任务计入 `evalGuard.totalTasks`，预算/时限耗尽的任务标 `skipped`/`skipReason` 且 `confirmed=false`、`verdict=incomplete_sensitivity`（退出码 3），在 `rule_gaps`/`model_gaps`/`incomplete_replay`/`panel_gaps`/`incomplete_seed_sweep` 已明确阻断时跳过敏感性复测并输出 `sensitivity_skipped_reason`/`skipped_sensitivity`；`scripts/aoqi-lingchuwen.py` 新增 `solve_payload_cacheable()` 拒绝缓存错误、`evalGuard.timedOut`/`budgetExhausted`、`seed_sweep.incomplete` 或 `incomplete_seed_sweep` 结果，新增 `build_prepare_confirm_summary()` 在 `prepare.confirm` 与成功摘要中保留 `seed_sweep`、`evalGuard`、`sensitivity_incomplete`/`sensitivity_skipped_reason`/`skipped_sensitivity`；`scripts/aoqi-lingchuwen.py` 的流式子进程与 `scripts/aoqi-lingchuwen-loop.py` 的 `run_json_command` 均以独立进程组启动，超时后 `killpg` 清理 prepare 及其 solve/confirm/进程池子进程。
- 求解/确认预算与流式进度补强：`sim/solve.py` 的 `optimize_stargod_plan`/`optimize_astrolabe_plan`/`optimize_joint_loadout` 接入 `guard` 参数，统一走 `_guarded_battle_eval` 共享 `EvalGuard` 的 `--max-evals`/`--time-limit`/`--prune-assumption-uses` 与进度，预算耗尽时停止邻居/交替搜索并输出 `budgetExhausted`；`sim/confirm.py` 新增 `ConfirmEvalGuard` 与 `--max-evals/--time-limit/--progress-every`，多个 `(stage, seed)` 任务在预算/时限耗尽后标 `skipped`/`skipReason`，跳过任务不参与确认并判 `incomplete_seed_sweep`（退出码 3），顶层 `seed_sweep` 输出 `completedCount/skippedCount/skippedSeeds/incomplete`、`summary.evalGuard` 输出预算与耗时审计；`scripts/aoqi-lingchuwen.py` 新增 `build_solve_command`/`build_confirm_command` 统一构造子进程命令与进度前缀（关卡单配对自动读取时不手工传 `--summon-pair`）并新增 `--confirm-max-evals/--confirm-time-limit/--confirm-progress-every`；`scripts/aoqi-lingchuwen-loop.py` 的 `run_json_command` 改为逐行读取子进程 stdout/stderr，实时转发 `[progress`/`[solve`/`[confirm` 开头的进度行并透传上述确认参数。
- 模拟门禁与产物治理：`scripts/aoqi-refresh.py` 新增 `sync_sim_profile_panels()`，panels 刷新成功后原子同步 `aoqi-sim-profile/panels.json` 并更新 `meta.json` 的 `panelsSyncedAt/counts.panels`；`check_freshness` 对档案 panels 缺项/内容不一致判过期并列出 `profileMissing/profileMismatched`；`scripts/aoqi-lingchuwen.py::resolve_sim_profile` 比较 `--panel-file` 与档案面板差异并输出 `mismatchedPanels` 告警和同步命令。`sim/replay_gate.py` 摘要新增 `stage`/`battleLogSha256`；`sim/confirm.py` 新增 `validate_replay_doc()` 强校验 schema、六项必需 checks、`outcomeReplay.matchedSeeds/actualWinner`、battleId、战报原文存在与 sha256，以及 `calibratedFrom.fightFile/fightFileSha256` 一致；`aoqi-lingchuwen.py calibrate` 写入 `fightFileSha256`。`scripts/aoqi-lingchuwen.py` 与 `scripts/aoqi-lingchuwen-loop.py` 默认输出改为仓库外 `../aoqi-lingchuwen-artifacts/`（闭环在 `loop/` 子目录），`prepare/calibrate` 的 `nextSteps` 同步使用该目录。`sim/solve.py` 新增 `collect_assumption_risks()` 与 `--allow-model-assumptions`：默认按模型自身 transform 链、关卡敌方 transform 与 `stage.opening.transforms` race 映射预剔除占位模型候选，锁定契约配对被剔除时明确报错，输出 `assumptionExcluded/assumptionRetained/stageAssumptionRisks/candidateStats`；`solution_verdict`/`unmodeled_rule_verdict` 返回结构化 `blockReasons`（`model_assumption_exercised`/`seed_partial`/`threshold_not_met`/`no_qualifying_lineup`/`incomplete_rule_model`）；`prepare` 透传到 `comparison/chosen`，在候选全部失败、confirm 失败和面板缺口阻断分支写入 `prepare.blockReasons` 与顶层 `blockReasons`。补充刷新同步、回放强校验、预剔除/保留开关与结构化阻断原因回归测试。
- 百变阵加成与行动内时限：新增 `sim/affix.py` 固化官方 FormationService affix 0..9 的阵法属性描述与效果（1/2/3 号乘法六维，4/5/6/7/8/9 号概率属性及抵抗/强化之力），`sim/engine.py` 的 `Battle` 读取 `stage.own_affix` 并在己方面板/星神/养成效果后仅作用于 A 侧；`sim/solve.py` 新增 `--affix`、`--affix-search`、`--affix-top-k`，求解后对前 K 个候选在全部 `--battle-seeds`（未指定时用 `--battle-seed`）上比较 1..9 号并按跨 seed 稳健键（达标数、胜场数、无占位假设、最低分/均分/伤害）选最佳，输出 `ownAffix`/`affixSearch`，复评候选按稳健键排序并透传选中加成；`sim/confirm.py` 新增 `--affix` 并在顶层摘要及关卡行回显 `ownAffix`；`scripts/aoqi-lingchuwen.py` 新增 `prepare --affix`（省略自动比较 1..9），把选中加成传给 confirm、写入 `prepare.ownAffix`/`comparison`/成功摘要与 `nextSteps` 的 `--affix` 写阵命令，缓存键纳入加成选择并拒绝不完整搜索缓存；`scripts/aoqi-lingchuwen-loop.py` 把 `prepare` 选中加成传给写阵；`Battle._take_turn` 在命中/额外出手/连携/契约随从循环中检查 `deadline`，`prepare` 离线端到端测试覆盖 policy、求解超时与加成选择。
- 模拟口径与门禁补强：`sim/engine.py` 的[连携储备]在拥有者出手结束后转为 `used["_links"]`，不在同一次出手末尾自我连携；`sim/models/321815.json` 补齐复制契约龙炎神运技的 `[受伤降低·30%]` 与前 3 大回合 `[生命补给·25%]`（自身与契约龙炎按各自基础生命上限），超杀灵盾按基础生命上限，变身契约精灵后立刻额外出手 1 次（`extra_actions+1`）并保留 1 次[连携]；`heal` 与 `shield_src` 支持 `base: true`；关卡 `own_initial_shield`/`enemy_initial_shield` 在 `battle_start` 后覆盖开局护盾，`sim/replay_gate.py` 新增 `shp` 进场灵盾校验；`scripts/aoqi-newbietraining-fallback.py` 从队伍快照 `shp` 写入初始灵盾并修复 `calibrationDiffs` 重复追加；`sim/confirm.py` 默认策略统一为 `column`，`validate_lineup` 强制 `constraints.max_soul_masters` 通灵师数量门禁；补充引擎/模型/回放/校准/确认回归测试与文档。
- `sim/solve.py` 多 seed 复评与 `sim/confirm.py` 多 seed 确认的 fork 进程池改用 initializer 每个 worker 只传一次共享上下文（solve 为 `rules/stage/enemy/policy/max_rounds/星神与星轨空间/候选方案`，confirm 为
  `rules/panels/flags/max_rounds/policy` 与各关 `stage/lineup/stargods/effects`），任务 payload 只携带候选索引或关卡 sid 与 seed；
  顺序与非 fork 路径仍在任务内传完整参数。

- 模拟预检与全民挑战流水线：`sim/solve.py` 新增 `--pool-top`（实际面板优先、账号战力/图鉴战力次之预筛，契约配对固定保留）与 `--owned-file`（读取 `aoqi-owned.json` 校验契约兽归属，单独上阵或错配直接拒绝）；`sim/confirm.py` 新增 `--owned-file` 契约校验，无 `rule.pass_survive_num` 关卡默认门槛 0 并记录 `threshold_source`；新增 `sim/owned_contracts.py` 解析账号契约配对与实例 id；`scripts/aoqi-lingchuwen.py` 新增 `--op prepare`，本地比较普通阵与各合法契约配对求解结果后确认，输出阵型 `ps` 预览与写阵/挑战下一步命令，内置每日 3 次胜场硬限制与同阵一次获胜即停策略；离线测试覆盖预筛、契约校验、无门槛确认、配对选择与 `prepare` 门禁。
- 全民挑战·温校准与模拟口径：`scripts/aoqi-lingchuwen.py` 的 `prepare` 自动传入 `aoqi-sim-profile` 的星神/星轨/元魂/效果档案并在档案过期或候选池缺面板时告警；
  新增 `--op calibrate --fight-file`，从 `writeResponse.br` 复用回退脚本的敌方观测/生命对齐/伤害反推（启用单样本模式）生成仓库外校准关卡与状态文件，
  按关卡 `raceId/cell` 映射既有 sid，固定主行动规则 `all + B 先手（first_side=B）`；`sim/engine.py` 超杀门槛统一为 100 气势（神攻 150 为气势上限），
  `sim/replay_gate.py` 支持 `--owned-file` 注入契约兽配对并兼容 `writeResponse.br`；`tests/fixtures/lingchuwen_normal_teams.json` 与回归测试锁定官方 `ps` 到三关格位/raceId 的直接映射。
- 全民挑战·温包装与前 3 阵：新增 `scripts/aoqi-lingchuwen.py`（`info` 读取 `1019_0`，`fight`/`restart` 预览并可由 `--apply --user-said` 发送 `1019_1_0`/`1019_1_2`，写后回读 `p2/ft` 校验）；补齐 `sim/stages/wen2.json`/`wen3.json`（灵初昆吾/弥娅通灵技 +60w 规则）与 `sim/models/319012.json`（金玉普攻 1 位 200%、超杀 3 位 220% + 4 次金玉团子，记录未建模项），离线测试覆盖状态解析、计划门禁、载荷与回读判定。
- 账号未包装接口规则调整：遇到未包装接口时不再停下等待单独改进命令，改为自行判断并补齐必需的最小标准包装（脚本、测试、索引、文档），`make check` 后推送再继续原账号操作命令。

工程与测试、工程与文档明细见 [unreleased-engineering.md](unreleased-engineering.md)。

- 模拟校准与门禁收紧：`sim/engine.py` 契约兽生命只按显式 `lifeMult`/`life_mult` 生效，支持 `enemy_panel_mult` 与 `enemy_panel.min_pa/min_ma` 攻击下界；`scripts/aoqi-newbietraining-fallback.py` 将敌方击杀己方的致死伤害反推为 `min_pa/min_ma` 并记录 `lowerBound`；新增 `sim/log_events.py` 解析 `orrt=2`/`si=None` 进场前变身与未知事件，`replay_gate.py` 输出 `openingActions` 并阻断缺口，`derive_lineup_from_log()` 优先按拥有清单实例 id 映射规范 sid；`sim/confirm.py` 支持 `--replay-file`，对 `calibratedFrom` 校准关卡强制回放 `ok=true` 且来源一致，新增 `model_gaps`、`enemy_attack_sensitivity`（1.5x/2.0x）门禁与 `incomplete_model`/`incomplete_replay`/`sensitivity_risk` 判定；`scripts/aoqi-scan.py` 与 `sim/owned_contracts.py`/`confirm.py` 候选池与配对校验只接受 `bag=pack` 背包精灵并拒绝仓库精灵，`find_owned_file()` 显式候选池不再回退仓库外真实账号缓存；补充离线回归测试与文档索引。

- 模拟模型与变身修正：`sim/models/317791.json` 神运奈非利塔随新时代友军增加的生命乘区改为按 `[灵初]`/`[神运]` 友军数量每名 +6.24% 计算（`sim/engine.py` 新增 `stat_mul_ally_named`），替代固定 1.312；`sim/engine.py` 的 `op=transform` 变身期间暂挂原形态入场被动 `self` 增减伤并在恢复原形态时还原（与战报中 317791 变身为小天期间受伤减免不生效一致）；补充模型与变身回归测试。
- 模拟模型校准：`sim/models/318243.json` 图鲁斯入场生命上限按战报校准为面板 ×1.04（面板 434,741×1.04+英雄技 50,000=502,130），补充模型回归测试。
- 契约兽模型修正：`sim/engine.py` 中契约兽按服务端战报改为正常上阵单位（`seqa` 含契约兽主行动、可被敌方命中、主人阵亡时同时阵亡），不再标记 `untargetable` 或执行拥有者出手后的额外跟随出手；保留 `contract_uids` 的复活过滤并更新 `tests/test_sim.py` 回归断言。
- 模拟回合模型与变身修复：`sim/log_events.py` 只扫描首条主行动之前的 `orrt=2`/`si=None` 动作，中段 `orrt=2` 不再误判为开场；`opening_model_gaps()` 只在变身目标 race 缺模型或来源模型未声明 `op=transform` 时阻断；`sim/engine.py` 新增 `op=transform`（替换模型/技能/属性并保留原六维与生命，持续 1 次出手后还原）、`transform_only` 模板禁止直接上阵，`round_start` 按回合开始形态快照触发避免被变身单位同回合重复触发；`all` 模式支持 `rule.first_side` 先手并在本轮单位提前死亡时由同侧下一位存活单位接替主行动，`cycle` 保留为显式可选模式；`sim/models/322485.json` 建模星绛大回合开始变身（己阵最后→星绛、敌阵最前→小天），新增 `sim/models/713.json` 小天变身模板（仅替换技能，六维保留原精灵）；`scripts/aoqi-lingchuwen.py` 校准输出由强制 `cycle` 改为 `all + first_side=B`，三关关卡文件同步；补充开场前缀、all 先手接替与变身回归测试。

- 模拟确认与全民挑战流水线补强：新增 `model_assumptions` 模型假设字段与 `op=copy_buffs`（复制目标正面 `mod`，不改动目标）、`transform_only` 模板禁止直接上阵；`confirm.py` 汇总上阵及 `transform` 可达模型的假设，占位模型实际出手时写入 `model_assumption_uses` 并升级为 `model_gaps`（`model_assumption_exercised`）阻断 `confirmed`；`aoqi-newbietraining-fallback.py` 的伤害反推扣除攻击方 `battle_start` 无条件 `mod_dealt self/team` 增伤并在审计记录 `attackerDealtBonus`/`attackerBonusSources`；`aoqi-lingchuwen.py prepare` 对候选池缺实际六维面板默认阻断并输出刷新命令（`--refresh-missing-panels` 自动定点刷新、`--allow-panel-fallback` 显式允许回退），普通阵/契约配对求解改为 `--solve-jobs` 并行并按输入哈希走 `--cache-dir` 缓存（`--no-solve-cache` 关闭）；新增 `scripts/aoqi-lingchuwen-loop.py` 单命令编排闭环（只读预览/失败校准→回放门禁→再准备→写阵挑战，写操作需 `--apply --user-said`）；补充 `op=transform` 还原/`unless_flag`/`transform_only`、`copy_buffs`、`all` 模式先手与占位模型出手阻断、面板缺口与缓存键、闭环流程回归测试。
- 模拟口径补强：`engine.py` 按灵初规则由星神命中/闪避概率属性派生 `抵抗之力`/`强化之力` 并计入单位 flags，`aoqi-sim-profile.py` 提取星轨/元魂属性行中明示的 `抵抗之力+N`/`强化之力+N` 写入 `astrolabe.json.flags`/`yuanhun.json.flags` 和 `effects.json.flags`（与 `own_flags` 取最大）；`Battle.score()` 输出 `model_assumption_uses`，`solve.py` 排序优先无占位模型出手方案、`seed_sweep` 聚合 `cleanCount`/`assumptionCount`，任一复评 seed 触发占位模型即判 `incomplete_model`；`confirm.py` 输出 `assumptionBySeed`/`assumptionCount`；`aoqi-lingchuwen.py prepare` 新增 `--battle-seeds`（默认 `1,2,3`）与 `--seed-top-k`（默认 1），缓存键包含多种子参数，透出 `seedSweep`/`cleanCount`/`assumptionCount`/`verdictNote`/`modelAssumptionUses`，候选排序优先全种子无假设，全部候选因占位模型失败时给出 `incomplete_model` 明确错误。
- 求解闭环与校准产物补强：`sim/solve.py` 新增 `--time-limit` 墙钟时限并让 `--max-evals`/`--time-limit` 覆盖最终多 seed 复评（被跳过的 seed 记 `skipped`、`seed_sweep.incomplete=true`、结论为 `incomplete_seed_sweep`），无显式 `--summon-pair` 时自动读取关卡 `own_contracts` 单配对；`scripts/aoqi-lingchuwen.py prepare`/`scripts/aoqi-lingchuwen-loop.py` 透传求解预算、时限、进度、剪枝与回合上限（流式转发求解进度并纳入求解缓存键），关卡已有 `own_contracts` 时只跑固定配对且单配对不再手工注入，loop 回放门禁统一拼接星神/星轨/元魂/效果/`flags` 完整养成档案参数。
