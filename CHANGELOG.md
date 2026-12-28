# 变更记录

本项目变更按**重要里程碑**记录，不逐条罗列每个提交；具体细节以 `git log` 为准。项目尚未使用正式版本号，统一维护 `Unreleased` 段。

## [Unreleased]

### 模拟与回放校准
- 逐梦之途关卡官方规则归档与编程规划修正：`scripts/data/newbietraining-stages.json` 升级为 `aoqi-newbietraining-stages/2`，为全部 184 个小关补齐客户端 `LEVEL_CONFIG` 的 `rule`、`bonus`、`strategy`、`killingPower` 字段（其中 181 关有规则文本）。`scripts/aoqi-newbietraining-fallback.py` 按 `mapId/nodeId/levelIndex` 读取并清洗官方 `rule` 写入关卡 `rule.text`/`rule.officialRule.clauses`：`需N个大回合（内）击杀所有敌人/胜利` 转 `rule.win_condition` 与 `rule.round_start_winner={"side":"B","round":N+1}`，`击杀所有敌人即可获胜` 转 `eliminate_all`；职业强化只有含明确 `%/倍` 数值时才写 `rule.role_stat_buffs`，无数值“大幅提升”及其他无法转换的条款全部列入 `rule.unmodeled_effects`（同行复合条款逐段审计）。服务端 `csn` 为大回合编号、`pr` 为跨大回合累计主行动序号，回退草稿/校准不再按 `pr` 强制 `turn_mode="cycle"`/`cycle_first_side`，统一改回默认 `all` 并移除旧 `cycle_first_side`。`sim/engine.py` 的 `_apply_stage_rule()` 支持显式 `rule.role_stat_buffs`（按 `roles`/`stats`/`mult`/`add` 对指定阵营职业生效）。`scripts/aoqi-newbietraining-fallback.py` 在存在 `unmodeled_effects` 时不求解并返回 `sim.status="blocked-unmodeled-rule"`（退出码 3）；`sim/solve.py` 对这类关卡返回 `incomplete_rule_model` 而非 `no_solution_found`；`sim/confirm.py` 输出 `rule_gaps` 且不得给出 `confirmed`；同步更新引擎/回退/求解/确认测试与 README、技能参考文档。
- `sim/replay_gate.py` 主行动提取优先按服务端 `seqa/seqb` 余队列还原双方固定循环队列，排除额外出手/通灵/连携、伴随单位与同一技能多段记录；初始气势核对支持同格 owner+伴随单位按 `raceId` 匹配。`scripts/aoqi-newbietraining-fallback.py` 敌方模型优先按 `raceId` 同名模型文件解析、同名多形态优先非「敌方版本」模型；关卡草稿/校准写入敌方 `raceId` 与 `enemy_contracts`，并按日志首次动作超杀为低初始气势敌方写入 `[回气储备]=1`。`sim/engine.py` 支持关卡 `own_panel_mult`（在面板覆盖后、`battle_start` 光环前生效），并为原文显式含「大回合开始时（自身）恢复满气势（第1大回合除外）」的模型派生 `round_start_full_vigour`，`cycle` 模式下第 2 大回合起首次主行动按满气势超杀；新增伴随单位模型 `sim/models/6856.json`（秩序异灵）与 `sim/models/6862.json`（夏因神使正理），同步导出 `docs/data/modeled-sids.json`。

### 账号与活动工具链
- 新增 `scripts/aoqi-pet-dict.py`：精灵图鉴获得方式只读查询与入口在线核验，按 `--race-id` / `--name` 读取图鉴字典缓存、官方 `pet-evo-config` 与拥有缓存，输出 `birth/send`、`arrow_*` 入口动作 `toShowNewAct(entryActivity, showEvolvePanel)`、获取方式分类与进化前置；支持 `--cdp` / `--headless` 只读调用 `PetDictionaryDataService.getDataItemByRaceId` 与 `ActUtil.actIsOnline(entryActivity)` 并检测字典漂移，支持 `--raw-probe` 离线回放；区分 `entry_offline` / `entry_online_unverified` / `already_owned` / `no_entry` / `unverified_local`，`evoType=1/3` 仅标注配置允许直接新获得且 `petOpenVerified=false`、`directNewGainReady=null`，不发送 `1022_1` 或领取写请求；新增离线测试并同步技能、参考文档、脚本索引与测试索引。
- 逐梦之途可领取精灵判定修正：`scripts/aoqi-challenge-strategies.py` 新增 `build_claimable_pets_report` 并按当前地图 `1034_2_0` 的 `curpo`（PetOpen 是否开启）/`curpg`（PetGain 是否已领）与 `pet-evo-config.requiredRaces` 有向进化关系（后继形态已拥有则 `already_obtained_evolved`、`curpg=true` 则 `already_gained`、`curpo=false` 则 `pass_reward_pending`、非当前地图 `needs_verification`）重写 `analyze_strategy` 的 `directClaimAvailable`；`scripts/aoqi-newbietraining.py --op claimable` 输出 `claimablePets` 报告与 `directClaimablePets`，不再仅凭节点 `mX=true` 与未精确拥有目标 raceId 推断可领取；补充离线测试与技能参考/索引文档。
- 官方通用挑战攻略与缺精灵可直接新获得：新增 `scripts/aoqi-challenge-strategies.py` 只读包装 `normalchallengestrategies` XT `1036_1 {id:teamId}`，解析 `ofl.ps` 槽位到 `ofl.cl` 的 raceId 与账号实例映射（进化链族拥有判定，仓库实例标记 `moveToPack`），并支持 `--raw` 离线回放、`--state` 节点状态与 `--map-id/--node/--level-index` 定位；`scripts/aoqi-newbietraining.py` 新增 `--op strategy`，`PetOpen` 奖励按 `pet-evo-config.evoType` 标注 `directNewGain`（`evoType=3` 显示“可直接新获得”）；`scripts/aoqi-pet-evo.py` 支持 `evoType=3/1` 的 `pi=-1, ch:0` 直接新获得并写后核对目标数量增加；`scripts/aoqi-newbietraining-loop.py` 同阵刷满失败后先读 `1036_1` 官方攻略，拥有齐全则取回仓库精灵/写阵直接挑战，缺 `evoType=3` 可直接新获得精灵且对应节点已通过时以 `strategy-missing-pet-direct-claimable` 停下提示用户确认领取（不代发领取、不误报缺精灵阻塞），无可用官方攻略才进入本地校准/求解；新增离线测试并同步技能、脚本索引与测试索引。
- 同阵刷关：`scripts/aoqi-newbietraining.py --same-lineup-tries`（默认 10）与 `scripts/aoqi-newbietraining-loop.py --same-lineup-tries`（默认 10）对同一小关同一阵容已结算战败连续刷关，未满次数继续原阵并输出 `battle-retry` 进度，中途获胜即停，刷满仍败才切换下一阵容候选/进入失败落盘与校准换阵；直接单次 `challenge` / `challenge-boss` / `try-use-pass --apply` 默认原阵最多连发 10 次并记录 `battleAttempts`；无 `br` 未结算重试仍由 `--battle-retry-limit` 单独控制；SKILL、模拟参考、脚本索引与 `check_data.py` 条款同步固化“同阵刷关默认至少 10 次”。
- 契约配对阵型支持：`sim/solve.py --summon-pair 召唤师sid:契约兽sid` 自动把扫描候选池排除的契约兽补入本次搜索池，固定 `cell1`=召唤师/`cell2`=契约兽，枚举、邻居（换位/挪空格/换人）、扰动与交叉全程锁定配对槽位，未显式 `--slots` 时上阵数为 `own_slots+1`；`sim/confirm.py --summon-pair ... [--slots N]` 校验配对双方同时上阵及固定站位；`scripts/aoqi-newbietraining-loop.py --summon-pair 召唤师实例id:契约兽实例id` 校验快照 `summonerId/summonedId` 双向一致、解析玩家版模型 sid、按有效 `--slots+1` 传 solve/confirm、映射契约兽背包实例并在写阵前调用契约校验，配对配置纳入求解缓存键；`scripts/aoqi-newbietraining-fallback.py --summon-pair ...` 透传求解并自动+1；SKILL、模拟参考、脚本索引与 `check_data.py` 条款同步固化“有合法背包契约配对时不得只出 6 人阵”。
- 逐梦之途挑战闭环工程化：`scripts/aoqi-newbietraining.py` 新增 `--fallback-mode background|sync|none`（默认 background，战败落盘后立即退出，后台启动回退并输出 `[progress +Xs]`）；新增单命令闭环 `scripts/aoqi-newbietraining-loop.py`，复用同一 `AQLibClient` 会话完成挑战→失败落盘→校准→`sim/replay_gate.py` 回放门禁→带缓存求解→多 seed 并行确认→写阵回读→继续挑战，状态/日志写仓库外检查点，仅在无解/门禁或确认失败/缺数据/掉线/停服/凭据失效/用户中断时停止；`scripts/aoqi-newbietraining-fallback.py` 敌方生命校准改为按引擎 `battle_start` 线性反推面板，避免日志 `maxHp` 中的光环与生命倍率重复叠加。
- 逐梦之途模拟校准：`sim/engine.py` 支持 `rule.cycle_first_side` 指定 `cycle` 模式每回合先后手，新增 `--policy column` 按服务端日志复现无特殊索敌单体攻击的同列最前优先与同列无目标随机；`sim/confirm.py` 增加 `--policy`；回退脚本生成/校准关卡时写入 `enemy_stargod_mode="official_max"`、从首个 `pr` 主行动推断 `rule.cycle_first_side`，求解默认传 `--policy column`；补齐引擎与回退测试、README 和技能参考文档。
- 修正缺模型停止规则：逐梦之途挑战失败后的回退/求解遇到 `missingModels` 或面板缺失时不再作为停止理由；缺模型须按官方技能原文逐只整段补充建模、补测试并导出 `modeled-sids.json` 后重新求解，缺面板先补齐/刷新面板，直到通关或本地无解、掉线、停服、凭据失效、用户打断等硬阻塞；`scripts/check_data.py` 技能契约校验新增对应条款。
- 修正逐梦之途失败规则：删除“不得自动重试或发送新的挑战请求”的停止表述，明确“挑战失败不得停止”——直接单次或 `auto-challenge` 战斗失败在自动落盘日志与本地模拟回退后，必须立即用背包内可上阵候选池（`bag=pack` 且非契约兽）求解、多 seed `sim/confirm.py` 确认、映射背包实例并回读阵型后继续下一次挑战，直到小关通关或本地无解、缺模型/面板、掉线、停服、凭据失效、用户打断等硬阻塞；`scripts/check_data.py` 技能契约校验新增对应强制条款。
- 契约兽上阵规则：`scripts/aoqi-scan.py` 记录背包宠物的实时契约字段 `summonerId/summonerRaceId/summonedId`，`aoqi-owned.json` 保留非零关系，候选池生成（`apply_scan_result`/`regen_pool_from_owned`）排除 `summonerId>0` 的契约兽；`scripts/aoqi-newbietraining-lineup.py` 未显式 `--summon-pair` 时自动排除契约兽，显式配对须与快照 `summonerId` 一致；`scripts/aoqi-newbietraining.py` 的 `set-formation` 与 `auto-challenge --lineup-file` 写前按 `--owned` 校验，阻断契约兽单独上阵、召唤师不在 2 号位或契约兽不在 3 号位。
- `scripts/aoqi-api.py` 无头登录页增强：关键静态资源（document/script/stylesheet/xhr/fetch）返回 4xx/5xx 或请求失败、出现“浏览器版本较低”兜底提示时，自动重新加载页面最多 3 次（退避 1.5s/3s），汇总失败资源 URL 与状态码；夜间停服不重试并直接报错。
- `scripts/aoqi-scan.py` 新增 `--check-credential` 只读凭据检查（校验字段/权限并试换 `h5_auth_sid`，不启动浏览器、不扫描、不写缓存）；`fetch_session_cookie` 对 HTTP 429/5xx 与网络异常做有限退避重试，重试耗尽提示登录服务暂时不可用、未判定凭据失效，仅 4xx 拒绝提示重新扫码；`scripts/aoqi-newbietraining.py` 的 `set-formation` 回读不一致时输出 `formationDiff`（丢弃/多出槽位与宠物 id）并提示账号阵型可能已部分变更、挑战前必须恢复校验。
- 新增 `scripts/aoqi-password-exchange.py`：包装官方活动 `passwordexchange`（社区中心「口令&兑换码」）的秘密口令领取协议 `PEClient.exchange` / XT `1008_20230113_spw_1`，请求体 `{pw, ci}`（`ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`），错误码 `-1` 口令错误、`-2` 口令无效、`-4` 已经领取过该礼包；默认只读读取 `--expect type:id:num,...` 当前材料库存，`--apply --user-said` 才单次发送，写后回读每项期望材料库存增量并读取 `AmountUpdateService.getServerMaterialValue(ci)` 变更集，回读不一致或超时立即停止且不重试；与 `CardExtension` 兑换码 `35_1 {c,p}` 区分，结果只写仓库外；新增离线测试并同步脚本索引、测试索引、SKILL 与参考文档。
- `scripts/aoqi-activity.py` 的 `qjfk` 年费团队送豪礼补齐 Material 自选领取：Material 档位 0/1/3/4 按客户端发送 `{ai:5920,ci,ch:选项serverIndex,bi:100+index}` 且不发送 `pi`，`--qjfk-choice` 必须匹配选项名或参数；写前读取所选材料库存，写后回读档位 `gained=true` 且材料库存增量达到选项数量。Material 选项预览显示可读名称与数量，Material 自选不触发拥有精灵刷新；Strengthen 档位 2/5 维持 `{ai:5920,ci,ch:2*option,bi:100+index,pi}`，PetPool 等未包装选项仍只标记 `needsSelect`。
- `scripts/aoqi-activity.py` 的 `yp-preview` 组合 43（指定精灵单个元魂满级）按客户端 `Badge_PutPetStrategy.onClickUpgrade` 发送 `{ch:0, pi, x, y:0}`（`y:0` 为升级；`y:""` 为选择元魂，原实现发送 `y:""` 与服务端升级动作不符）。
- `scripts/aoqi-activity.py` 的 `yp-preview` 强化商品目标必须明确到精灵身份：只读预览新增 `eligiblePets`（候选背包精灵 `petId/raceId/name/level`，组合 43 附未满级元魂槽数量与下标，组合 34 附 `redStarPlan`）；`--yp-preview-target` 支持 `index:petId[:raceId]`，从 `aoqi-owned.json` 唯一解析并要求背包精灵、名称/raceId 非空、raceId 属于官方候选，`guardChoice` 改为 `{index}:{商品名}→{raceId} {精灵名}（实例{petId}）`；写前校验计划名称/raceId 与背包实际一致，`writes` 记录目标身份与槽位/星神，缺失或冲突直接阻断。
- `scripts/aoqi-activity.py` 新增 2027年费预热四期宝库包装 `yp-preview`（`YPPV2026_Client`，活动键 `yearpaypreview2026`，读取 `1019_0` / 兑换 `1019_1`，`ai=5919`）：只读返回四币 `3299/3300/3301/3302` 余额、今日/累计获取与 16 项宝库限购；`--apply` 需已批准 `kind:select` 契约 `--yp-preview-task`、计划 `--yp-preview-plan index[:qty],...` 与强化项目标 `--yp-preview-target index:petId`，支持普通材料批量（`{ai,ci,bi,n}`）、组合 43 元魂满级（按未满元魂槽顺序预检并发送 `{ch:0,pi,x,y:0}`）与组合 34 红星（按官方推荐红星选槽并发送 `{ch:0,pi,si,di}`）；逐项通过门禁、写前校验限购/余额/候选 raceId/槽位，写后回读累计兑换数、余额与目标精灵状态，失败即停。
- `scripts/aoqi-activity.py` 新增回归豪礼 TAB3 抽皮肤接口包装 `reback-skin`：只读解析 `1039_1_0` 的代币、皮肤任选大奖待选次数/保底进度、16 个皮肤任选选项（15 皮肤 + 皮肤碎片*100，含已拥有状态）与进度奖励；`--apply` 领取固定进度奖励 `1039_1_3`，Choice 进度奖励默认标记 `needsSelect` 并展开选项（`index 0` 昵称卡二选一；`index 1/2/3/5/7` 专属星迹 `StrengthenCombo 83` 的放入精灵激活或聚星精华*50 补偿）及可用的背包候选精灵 `eligiblePets`；Choice 进度奖励支持已批准 `kind:select` 契约的 `--reback-skin-progress-task / -index / -option / -choice / -pet / -chain` 选择领取，按客户端协议发送 `ch/pi/i/bi` 并写后回读 `pb` 与专属星迹点亮状态；抽奖 `1039_1_1` 需显式 `--reback-skin-draw N` 并按 20 代币/抽回读校验；皮肤任选大奖 `1039_1_2` 需已批准 `kind:select` 契约与 `--reback-skin-task / --reback-skin-option / --reback-skin-choice`，写前校验待选状态与已拥有皮肤，写后回读待选清空及所选皮肤已获得；抽奖、皮肤任选与 Choice 进度奖励禁止同批执行。
- 回归兑换商店区分 `PetOpen`（开启进化）、`PetGain`（直接获得）与 `Choice`（任选），校验前置形态与可获取状态。
- 回归兑换商店新增账号规则：禁止兑换金币（`index 155`，预览排除且 `apply` 阻断）；红星（`index 152`）设为最高优先级（`priorityRank=1`），预览商品按优先级排序。
- 回归兑换脚本支持 `--pet-ids` 批量目标：同一商品多个精灵复用单个浏览器会话，逐目标重新读取商店/精灵快照、刷新拥有状态、门禁与回读校验，避免每笔重新启动浏览器。
- 回归兑换红星商品（`index 152`）按客户端 `StrengthenComboFlowStargodSingle` 补齐槽位 `si` 与星神配置 `di`：只读快照按官方推荐红星、职业限制、已有属性冲突（允许同属性槽位升级）与可替换非万变槽自动选出槽位/星神配置，写前校验后随 `pi` 发送；槽位索引 `0` 按有效槽位处理。
- 新增 `scripts/aoqi-activity-config.py`：从当前 H5 页面资源列表一次定位并读取官方活动 JS（默认 `r2026tab4dailytask`），解析 `ArrayData` 商品对象并与回归兑换 lv=4 静态表逐项比对（价格、限购、候选列表、组合类型、奖励参数与任选数量），支持 `--check` 门禁、`--js-file` 离线复算与 `--url` 直取；输出仅写仓库外。
- 回归兑换商店补齐非精灵商品接口包装：预览列出 `exchangeableGoods`（`CommonEnhancePrize` 指定精灵养成与 `BatchMaterial` 金币/皮肤碎片），写操作支持 `--qty` 批量材料与 `--pet-id` / `--pet-race` 指定养成目标，并做限购、余额、候选列表、养成组合写前与回读校验。
- 新增回归兑换只读可行组合规划与兑换+进化写接口包装，内置写前拥有状态刷新、任务契约门禁与逐笔回读校验。
- 活动、培养、领取、整理、挑战等账号脚本统一默认只读，写操作显式确认；结果输出限定在仓库外。
- 按需刷新账号缓存域（拥有/候选池/面板/昵称卡/专项状态），避免无请求的全量扫描。
- 精灵培养接入接口路径与帕累托自动培养；源兽与星神任选支持只读采集与实际状态帕累托分析。
- `scripts/aoqi-newbietraining.py` 直接单次实战（`challenge` / `challenge-boss` / `try-use-pass --apply`）返回 `br.win != 0` 时自动进入本地模拟回退：在仓库外保存失败场次 `br` 日志、按挑战前状态与关卡配置写入 `stopReason=battle-lost` / `stopContext`、只读查询敌方队伍 JSON 并调用 `aoqi-newbietraining-fallback.py` 生成/校准关卡并求解；结果 `fallback` 记录状态与输出路径，不自动重试或发送新挑战。
- 逐梦之途新增离线阵容候选算法（战力与属性克制打分、九槽位、可选召唤搭档 7 人阵），自动挑战支持按候选阵轮换重试、助力关 `1034_2_7` 自动实战，并修正同时带 `br` 与 `r`/`$` 的战斗回包胜负判定；新增挑战间隔节流与无 `br` 回包同阵重试，避免挑战过频时误轮换阵容；自动挑战每完成一小关、领奖或失败换阵输出带耗时进度并写入结果 `progress`，长任务必须分阶段汇报；新增 `set-formation` 阵型恢复入口；节点通关奖励 `PetOpen` / `PetGain` 等编号自动翻译为精灵名称与获取方式，预览与进度事件不再只输出裸编号；官方 `pet-evo-config` 目标名优先取图鉴字典全名；逐梦之途新增只读 `enemy-team` 查询，按敌方队伍 id 或关卡定位解析 `ConfigureFormation` 敌队与图鉴属性为 `pose` JSON，可直接接入离线阵容 `--enemy-team`；自动挑战新增 `--battle-log-dir` 保存每场服务端 `br` 并支持分段 `fr` 回合归一化，`battle-lost` 写入 `stopContext`；新增 `aoqi-newbietraining-fallback.py` 承接启发式失败后的本地模拟回退，缺失本地关卡时用敌队配置+服务端日志生成仓库外关卡草稿并校准可观测生命/起始气势，模型与账号面板齐全时调用 `sim/solve.py --stage-file` 求解（`solve.py`/`confirm.py` 支持仓库外 `--stage-file`）。

### 模拟与确认
- 新增服务端战报回放门禁 `sim/replay_gate.py`（核对初始气势、契约复生、进场 `maxHp` 与结果/主行动序列，退出码 0/2/1）；`sim/engine.py` 新增 `Battle.action_trace` 记录主行动；`sim/confirm.py` 新增 `--battle-seeds/--jobs` 多 seed 单进程并行确认与 `seed_sweep` 字段，`sim/solve.py` 新增 `--seed-jobs` 并行多 seed 复评。
- 战斗模拟引擎新增关卡级 `rule.turn_mode="cycle"`（每大回合双方各 1 个主行动单位按站位轮转，额外行动在本次主行动内结算）与 `own_initial_vigour` / `enemy_initial_vigour`（日志实际进场气势优先于星神开局加成，cycle 下按每个单位首次主行动判定普攻/超杀）；默认仍为 `all` 保持旧关卡行为。
- 逐梦之途回退脚本按服务端战斗日志同时提取我方/敌方初始气势，并为生成的关卡草稿及校准草稿启用 `rule.turn_mode="cycle"`；模拟引擎校准改进无需用户单独下达改进命令（见 SKILL 硬约束）。
- 战斗模拟接入固定种子概率掷骰、实际面板唯一来源、星神/星轨/元魂配置输出与审计。
- 求解器支持星神槽位搜索、星轨闪耀搜索、交替联合搜索与多 seed 复评，并区分部分种子达标与稳健过关。
- 敌方按官方推荐拉满星神/星轨/元魂，并输出 `enemy_build` 审计与未建模缺口。
- 模拟引擎按服务端战斗日志校准：通灵师阵亡满魂改为恢复 20% 生命并立刻出手；常规行动按站位队列交替；支持关卡级 `enemy_contracts` 契约神使（不可选中、随主人出手、主人阵亡消失）；`虚构神力` 改为己阵前排整行（cell 0/1/2）；阶段草稿可补入仅出现在日志中的敌方单位；星神/联合搜索在结果重排后对新的前 K 名补跑搜索，避免 top 结果缺少方案审计。

### 工程与文档
- 明确命令边界：账号兑换/领取/培养/挑战执行与项目程序改进是两条独立命令，禁止同轮混做；只下账号操作命令时不得改代码或提交推送，只下改进命令时不得发送账号写请求；`aoqi-reback-exchange-apply.py --apply` 写前检测到仓库未提交改动直接拒绝，防止同轮混合。
- 建立 `Makefile` 统一校验、离线回归测试、GitHub Actions CI 与任务契约/操作门禁。
- 主技能文档拆分到 `skills/aoqi-guide/references/`，并要求排查只检索目标目录、禁止全量 grep `docs/data/`；sim 与 cultivate 大测试按主题拆分，`Makefile` 登记全部测试文件并由仓库卫生检查校验一致性；金币天赋自动培养默认目标天赋值固定为 900，当前值达到 900 后立即停止（`--talent-target` 可显式覆盖）。
- 建立「功能 → 脚本 → 测试」索引：`scripts-index.md` 逐脚本登记类型、用途和对应测试/手工入口，新增 `tests/README.md` 汇总测试主题与运行方式，仓库卫生检查校验脚本和测试索引完整性。
- `README.md` 精简为场景入口并统一链接 `scripts-index.md`，不再重复维护逐脚本长描述；仓库卫生检查校验 README 必须链接脚本索引。
- `scripts-index.md` 增加问题关键词快速定位表，仓库卫生检查校验快速定位表存在且引用的脚本/测试路径真实有效。
- 为 `fetch_h5_evo_config.py` 与 `export_modeled.py` 补充离线回归测试，数据归档与建模 id 导出链路纳入 `make check`。
- 仓库外隔离账号凭据、实际面板与运行结果，新增公开仓库卫生检查与项目管理制度文档。
- 修正夜间停服时间口径为凌晨 02:00 开始，02:00 前停在「100% 正在加载游戏」按页面加载/会话/网络异常诊断而非停服；客户端就绪要求 `AQLib/ServiceContainer/ExtMap/SocketClient.instance.sendXtMessage` 可用且加载页 `.page` 已隐藏/淡出（计算 opacity ≤ 0.05），并在加载超时时输出带当前时间判断的诊断。
- 静态攻略站、图鉴存档、截图识精灵、我的精灵页面与操作规范文档持续同步。

## 记录约定

- 新增功能、行为变更、账号安全门禁、数据口径或项目流程变化时，在 `Unreleased` 下补充一条简短说明。
- 不记录账号实际余额/战力/拥有清单，不写具体配阵、最优阵、通关解法或求解结论。
- 不写模型/图鉴/攻略数量统计。
