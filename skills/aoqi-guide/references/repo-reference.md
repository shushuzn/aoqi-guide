# 仓库目录与补充说明

返回主文档：[SKILL.md](../SKILL.md)

本文件承接从 [脚本与目录索引](scripts-index.md) 拆出的脚本专题补充说明、模拟器求解参数与仓库目录/模拟器文件表；脚本到测试的完整登记表仍以 `scripts-index.md` 及其活动/账号/公共模块子索引为准。

## 脚本补充说明

### 活动工具

`scripts/aoqi-activity.py` 支持五日目标、回归签到与兑换、回归皮肤、年费预热、团队豪礼（含 PetPool 精灵池顺序、
`--qjfk-evolve [--qjfk-evolve-pet]` 领取前实例预检与同会话进化）、小诺生日会福利中心 TAB7 小诺生日通行证 `xnb-pass`
（`anniversarypass@20261127`，协议 `1019_0/1019_1 ai=5924`；奖励 `bi` 取官方 `AnpPrize.serverId`：免费第 n 档 `n-1`、付费第 n 档 `29+n`）等；通行证只读解析进度、3 项任务与 30 档免费/付费奖励，
`--apply` 仅自动领取已达成的免费固定材料，付费固定材料需账号已购买同心臻礼并显式 `--xnb-pass-include-paid`；
第 30 档免费强化与付费任选只标记 `needsSelect`，须另走 `kind:select` 已批准契约并通过 `--xnb-pass-level/tier/option/choice`（强化另配 `--xnb-pass-pet`）领取回读；
奥奇之星 `star-rank`（`1008_20260327_aqs_0/1/2`，配置含 1..43 期排位之星/战力之星/斗技之星/战场之星等）单次 `_0`
解析各 `act<id>` 进度奖励与宝箱次数，`--apply` 对每个有可领进度或宝箱的活动分别调用 `_1`/`_2` 并回读校验，排行榜结算奖励不在此接口；
默认只读，固定奖励 `--apply` 领取，自选/兑换须配
`kind:select` 已批准契约，成功/不确定写回包后刷新拥有缓存，摘要暴露
`writeAttempted/writeOk/ambiguousWrite/ambiguousConfirmedWrite/ambiguousPendingWrite` 并仅对未确认写给出 `verify` 待办；
PetOpen 进化 `1022_1` 超时/不确定后由写后背包/仓库回读判定 `verifiedByReadback`，回读证明进化完成时按成功处理并输出警告，
`--strict-refresh` 返回退出码 3。
回归签到输出 `claimableDetails/needsSelect/claimedDetails` 并附 `rewardDesc` 奖励明细，只读预览与写后均用 `go` 生成历史已领明细（摘要缺顶层时回退 `initial.claimedDetails`）；回归每日任务按 10 类输出 `taskProgress`
（`progress/claimedCount/totalCount/claimableIndexes/nextIndex/nextNeed/nextRemaining/nextRewardDesc/allClaimed`）；
回归回忆奖励 `reback-memory`（回归豪礼 TAB1 回忆奖励，`1039_5_0` 读取 `lv/pb`，`1039_5_1 {index,ci}` 领取固定奖励）默认纳入全活动检查，输出 `claimableDetails/items/claimedDetails`，`--apply` 逐项领取并重读 `pb` 校验已领，回读仍可领即判失败。

### 精灵皮肤

精灵皮肤（`1020_*`）状态归一、计划、JS 构造与回包/回读解析已迁入 `aoqi/pet/petskin.py`；`scripts/aoqi-petskin.py` 仅保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出。

### 排位赛

排位赛（`16_6_*`）状态解析、计划、JS 构造、对局流程与战斗摘要已迁入 `aoqi/events/qualifying.py`；`scripts/aoqi-qualifying.py` 仅保留原始协议说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，写请求仍需 `--apply --user-said`。

### 每日签到与活跃

每日签到、签到任选与今日/周活跃核心解析、计划、JS 构造和可领校验已迁入 `aoqi/exchange/daily_core.py`；`scripts/aoqi-daily.py` 仅保留原始模块说明、可注入 `load_api_module`、CLI `main` 与静态兼容导出，写操作仍需 `--apply --user-said` 并遵守 `kind:select` 契约。

### 1月通行证（allscene/novemberpass）

`allscene` 下的 `novemberpass`（界面“1月通行证”）不是赛季通行证 `seasonpass`（5846）或回归通行证 `rebackpass`：官方活动 JS `activityext/20211029/novemberpass/NovemberPass.ts` 使用主活动 5983/子活动 5984，状态读取 `1008_20230928_txz_1`，免费档领取 `1019_1 {ai:5983,bi:档位-1}`，一键领取 `1019_4 {ai:5983,name:oneKeyGet}`；`mo.c+mo.cb` 为当前活跃值，`mo.b<bi>.oo<bi>` 为已领标记，`mo.spp>0` 才解锁付费档；已登记在 `scripts/aoqi-activity-extended.py` 的 `activity-extended.json`（`bucket=allscene`，`protocol=xt`，`gain_free` 限定 `bi=0..49` 免费档，`one_key` 仅领取固定奖励）。

最近三批活动入口登记在 `scripts/data/activity-extended.json` 共 35 个：`lingchudiamonddante`（ClientSA 5954，只读 `1019_0 {ai:5954}`）、`lingchublackdante`（5963，`1019_0 {ai:5963}`）、`sssxingjiangchallenge`（5945，`1019_0 {ai:5945}`）；三者分别对应官方 JS `20261225/lingchudiamonddante.js`、`20261225/lingchublackdante.js`、`20261218/sssxingjiangchallenge.js`。`lingchublackdante`/`sssxingjiangchallenge` 的免费挑战闭环走 `scripts/aoqi-lingchu-challenge.py`（黑金但丁 3 阵 `role=0/1/2` + `fms` 两阵型；星绛 6 阵 `role=0-0..1-2` + 当前阵型全灵初），付费一键开启仍不从脚本自动执行；全部通过后走 `scripts/aoqi-claim-apply.py` 通用进化门禁。`seasonexchangeshop`（赛季商店）已由 `scripts/aoqi-s4-shop.py` 统一商店框架 `1008_20260313_es_2/1`（shopId=10）覆盖。全量 742 官方入口归属用 `scripts/aoqi-activity-coverage.py` 审计。

### 龙庭巡礼

龙庭巡礼核心解析/规划/结算/JS 构造已迁入 `aoqi/events/longtingxunli.py`，`scripts/aoqi-longtingxunli.py` 仅保留可注入 `load_api_module` 与 CLI `main` 并静态转发；`scripts/aoqi-longtingxunli.py` 封装 `1008_20261231_ltxl_0_0` 状态、`0_6` 积分奖励领取、
`1_1` 创建队伍（按官方配置 id 1/2 发送 `tid`，消耗道具 3305/3306 门票）、`1_2` 解散队伍、`1_3` 公开队伍、`1_6` 随机匹配（等待 `1_9` 的 `team` 事件）、`1_7` 退出队伍与 `1_8` 队伍挑战；
`assist` 在同一页面会话内先随机匹配（读取 `1_9` 的 `team`）再连续发送 `1_8`，每场间隔等待 21 秒冷却并按 `--count` 截止；
挑战结果监听 `1_10` 事件，`isw` 标记首领击杀、`br` 为战报；写前校验当前阵型全部为灵初时代、
体力与 20 秒冷却，写后回读 `0_0` 校验门票/队伍/累计伤害/总积分与 `progress.ps` 已领标记。
默认只读预览；`--apply --user-said` 才发送写请求，所有写请求由 `ActUtil.getNewChangeSetId()` 注入 `ci`，积分奖励支持 `--index <serverId>` 或 `all`，结果只写仓库外。

### S4 禁果圣树

`scripts/aoqi-ss4-tree.py` 封装 `1008_20261231_sds0` 状态、`sds1` 消耗道具 `4:3303` 升级与 `sds2 {id,use,name,nodes}` 保存方案；
静态节点/层开放/等级配置在 `scripts/data/ss4-tree.json`，方案保存前按当前点数、层开放日期与前置节点校验。
默认只读预览；`--apply --user-said` 才发送写请求，升级支持 `--times N`（1-500，遇 `r=-5` 上限即停），写后重读 `sds0` 校验经验、道具与方案字段，结果只写仓库外。

### S4 赛季商店

`scripts/aoqi-s4-shop.py` 封装统一商店框架 `1008_20260313_es_2 {i:10}` 状态与 `es_1 {esi:10,bi,n,ci}` 兑换；
静态商品配置在 `scripts/data/s4-shop.json`，当前仅支持 `BatchMaterial` 直接材料商品，按禁换策略、`hwaf` 解锁层数、限购与代币余额门禁。
同货币存在未兑完的非材料奖励（精灵/养成/皮肤等，`DisplayOnly` 不计）时阻断材料兑换，材料只允许在其他奖励全部兑完后兑换；`聚星石`、`聚星结晶`、`神觉源灵`、`源兽碎片`、`炫彩喇叭`、`高级皮肤碎片` 按账号级禁换策略名称与材料 key 全量拦截。
默认只读预览；`--apply --task --user-said` 逐项走操作门禁，写前读 `es_2` 复核，写后回读 `es_2` 限购计数、代币扣减与奖励材料增加，结果只写仓库外。

### 神裁探秘

神裁探秘核心解析/规划/结算/读写编排已迁入 `aoqi/events/seasonpves4.py`，CLI 编排迁入 `aoqi/cli/seasonpves4_cli.py`，`scripts/aoqi-seasonpves4.py` 仅保留 `main` 薄包装、可注入 `load_api_module` 并静态转发；`scripts/aoqi-seasonpves4.py` 封装 `1008_20261231_sp0` 状态、`sp1` 挑战（连续挑战默认间隔 6000ms，`--challenge-interval-ms` 可调）、`sp2` 领取挂机收益、`sp3` 每周快速领取、
`sp4` 发起求助、`sp5` 盟友求助列表、`sp6` 协助盟友、`sp7` 协助记录、`sp9` 领取协助奖励、`sp10` 联盟本塔进度；
`request-help` 发送 `{ti}`，`help-list` 只读读取 `{pg,id}`，`help-member --uid --tower` 发送 `{uid,ti}`，`assist-records --page/--all-pages`
只读读取 `{pg}`，`union-progress [--tower]` 只读读取 `{ti}`，以上只读/求助类请求均不生成 `ci`；`claim-assist` 发送 `{ci}` 并在回读 `ar` 为 `false` 时确认领取。
状态解析严格校验 `sp0` 的 `f/sc/mt/ql/rl/hl/hc/lv`、`serverNow`、可选 `t/tc/ar` 与 `bp`/`ba`/`leagueId`，`f`/`bp`/`ba` 必须恰好 5 项，畸形值直接报错；
`ba` 为已获协助通关标记（影响最低战力显示），不作为待处理求助阻断；`leagueId=0` 或 `leagueId` 缺失/无法确认时，`help-list`/`request-help`/`help-member`/`union-progress` 全部 fail-closed 阻断；
JS 仅把 `myLeagueBriefInfo === null` 视为未入联盟（`leagueId=0`），`undefined` 或非法 id 记为 `leagueId=null`（未知）；状态打印 `联盟状态未知`，`union-progress` 按层倒序打印楼层分布；
求助列表缺少 `hc` 时按条目 `ch` 回退，多页汇总时一旦某页显式给出 `hc` 以该值为准、不再叠加后续页缺省 `ch` 计数，摘要输出 `helpAvailableExplicit`（缺 `hc` 时打印可协助条数及回退口径，而非“本周可协助次数”）；
仅当某页显式给出 `n` 时按总数提前停止翻页，缺少 `n` 时持续翻页到空页或最大页码 100（0..100 共 101 页上限），摘要输出 `totalKnown`/`maxPage=100`/`pagesLimit=101`；
显式 `n` 小于当前页条目数直接报错；各页显式 `n` 不一致记 `inconsistent=true`，`--all-pages` 提前遇到空页且累计条目少于显式总数记 `incomplete=true`，摘要输出 `complete` 并在 CLI 告警；
达到最大页码 100 仍有剩余条目时输出 `truncated=true` 并在摘要告警。
`request-help`/`help-member` 回包要求 `uid`/`ti`/`f` 为严格整数且 `f` 在 1..80，`request-help` 的 `f` 必须等于目标层；`help-member --floor` 可指定预期层数（1..80 且不超过当前开放层），回包 `f` 不一致即判失败。
按官方 `SPVES4Config.BOSS_PLAN` 的 5 塔各 80 层开放批次计算服务器日期已开放层数，读取当前阵型并校验全部为灵初时代；
图鉴时代查询失败时阵型项保留 `null`，计划区分「时代无法确认」与确认非灵初。
`challenge` 使用 `use`/`sweep:false`/`ti=towerId+1` 与 `ActUtil.getNewChangeSetId()` 生成的 `ci`，`--count N` 在同一页面会话
连续推进 N 层，失败时同阵至少刷关 10 次（`--max-fail-attempts` 不得低于 10，低于 10 直接参数错误；刷满 10 次仍败须先只读查询官方通用挑战攻略，再走回退/校准/求解）；刷满仍败的同塔同层同阵容写入仓库外挑战台账（默认 `--out` 同目录 `.aoqi-challenge-attempts.json`，`--attempt-ledger` 可覆盖），后续同阵容预检直接阻断且不发送写请求，必须更换未验证阵容；台账损坏或结构非法 fail-closed 阻断；`sp1` 返回 `r=-5` 时仅回读层数恰为 `floor_before+1` 才判成功，层数为 `floor_before` 记可重试战斗服务失败，其他层数变化记 `conflict`。
挑战回读在所有分支按精确层数判定：非重复挑战成功回包要求层数等于目标层（正常胜利同样置 `verifiedByReadback=true`），
未推进/回退/跳层记 `conflict`；重复挑战任意层数变化均记 `conflict`。
当某塔已通关当前最高开放层时默认阻断并提示 `--repeat`；`challenge --repeat` 按官方 `isRepeatChallenge` 重复挑战该层，
未指定 `--tower` 时自动选择已达到当前最高开放层的塔（无此塔则阻断），计划记录 `repeatPower`（`ba` 为真或无记录时不显示最低战力）；
通关 80 层后仍允许 `--repeat` 重打 80 层，普通 `challenge` 才阻断，信息输出“可重复挑战”包含 80 层；
重复挑战结果校验回读层数一致，但层数本应不变，因此只记录 `responseConfirmed`/`readbackConsistent`/`readbackLimited`，
不把 `verifiedByReadback` 置为真，效果以战斗回包为准。
`challenge` 的 `attempts[].ok` 仅在本次实际通关（非重复挑战要求层数推进到目标层）或重复挑战胜利时置真，战败/服务失败为假；
顶层 `verified` 仅在至少完成一层或一次重复挑战胜利且无错误时为真，全败或达到最大失败次数时为假。
`union-progress` 按官方过滤规则跳过 `f<=0` 或空 `nm` 的占位成员并记录 `skipped`，其余畸形条目仍报错。
`quick-gain` 在存在未领取挂机币时默认阻断，`--allow-overwrite-hangup` 显式允许并保留覆盖告警；
`--uid`/`--floor`/`--allow-overwrite-hangup`/`--use-system-training`/`--tower`/`--count`/`--page`/`--max-fail-attempts` 在不适用的操作上直接返回参数错误；
`--wait-ms >= 1`、`--tower 0..4`、`--uid > 0`、`--floor 1..80` 非法时返回退出码 2，JS 内超时使用 `max(1, int(wait_ms))`。
`sp2/sp3/sp1/request-help/help-member/claim-assist` 任意已发送写请求都回读 `sp0` 并在结果中写入 `resolution`
（`confirmed_effect`/`confirmed_no_effect`/`uncertain`/`conflict`）；明确失败回包同样对比写前/写后状态，回读显示已生效时按回读确认并保留
`originalWriteError`，出现非预期变化记为 `conflict`；成功回包后立即记录 `applied`，回读异常写入 `readbackError`、
每轮写前清空上一轮 `stateAfter`/`readbackError`/`verifiedByReadback` 且不再自动重试；多轮写按全部轮次聚合 `verifiedByReadback`
（常规战败/服务失败 `confirmed_no_effect` 且无错误的尝试不拉低聚合，战败重试后通关顶层为 `true`；已生效、未确认或带错误轮次仍按 AND 聚合并作为显式值传给 `finalize_write_result`，避免被累计统计重新推导为真）；
离线 `{"response": ...}` 包装合并外层 `serverNow`/`formation`/`userId`/`leagueId`。
默认只读预览；`--apply --user-said` 才发送写请求，结果只写仓库外。
龙庭巡礼、永恒战场与全民挑战·温同样在写后回读异常时保留 `applied` 与 `readbackError`，阵型时代未知不再当作非灵初；
全局扫描同步：三个活动脚本的普通成功分支经写后回读确认后置 `verifiedByReadback=true`；`aoqi-eternalbattlefield.py`、`aoqi-lingchuwen.py`、
`aoqi-longtingxunli.py`、`aoqi-contract.py`、`aoqi-password-exchange.py`、`aoqi-relation.py` 的 JS 超时模板统一 clamp 至 ≥1ms 且 CLI 校验 `--wait-ms >= 1`，
`aoqi-lingchuwen-loop.py`、`aoqi-newbietraining-loop.py` 同步校验透传参数。
公共 `aoqi.core.write_utils` 的 `finalize_write_result` 默认保留调用方已置位的 `verifiedByReadback=true` 再与不确定写回读确认结果合并；
新增可选 `verified_by_readback` 参数供多轮写脚本显式覆盖统计推导，其余调用点行为不变。
全民挑战·温核心解析、规划与准备求解实现位于 `aoqi/newbie/lingchuwen.py`，`scripts/aoqi-lingchuwen.py` 仅保留可注入入口、校准与 CLI 调度并静态转发。

### 活跃福利

`scripts/aoqi-urc.py` 封装活跃福利（`universalrewardscenter`）TAB1 签到送福利：
`1019_0 {ai:5606}` 只读返回登录天数 `ld` 与 `b<index>.oo` 已领状态，`1019_1 {ai:5606, bi, ch, ci}`
领取或自选第 2/7 天 SSS 精灵任选（池子 16 项，`ch` 下标 0..15，15 为微灵星元*20000 补偿）。
选项按官方 `pet-evo-config.json` 校验目标未拥有与 `PetOpen`/`PetGain` 获取路线；`PetOpen` 在领取成功后
串接 `1022_1` 直接新获得或继承前置，写前实时读取背包+仓库刷新拥有缓存，写后回读签到已领状态与目标入库。
默认只读预览；`--apply --user-said --select-task` 走 `kind:select` 门禁，结果只写仓库外。

### 排位赛单局

`scripts/aoqi-qualifying.py` 封装 `QualifyingCompetitionService` 协议 `16_6_*`：`16_6_0` 只读返回赛季进度、段位星数、
匹配冷却 `lmt` 与守阵 `dinfo`；`16_6_5` 发起匹配（无 payload），`16_6_11` 推送对手与开局信息；准备出战发送
`16_6_7 {ci, to:null}`（`ci` 来自 `ActUtil.getNewChangeSetId()`），`16_6_12` 推送结算（`r=-104` 为对方离开），
`16_6_13` 为匹配/准备超时事件；匹配超时按官方 120 秒逻辑发送 `16_6_6` 取消，准备/结果等待超时发送 `16_6_14` 退出。
默认只读预览；`--apply --user-said` 才执行一局并回读 `16_6_0` 校验战绩/段位/周进度变化。写前校验守阵已设置、
服务器时间在 03:00-05:00/08:00-22:00 与匹配 20 秒冷却，任一项不满足即阻断且不自动改守阵；结果只写仓库外 JSON。
只读状态守阵补充 `slotCount/filledSlots/emptySlots/emptySlotIndexes/duplicateSlotIds`，守阵上阵不足 7 格或存在重复槽位 id 时计划输出
非阻断 `warnings`，预览打印守阵人数/战力/速度/空位位置；
匹配成功打印对手战力/速度/段位并输出 `strengthComparison`（`basis: defendFormation`，按守阵或段位面板区分的战力/速度差、段位星差与越级/高战力非阻断告警，不自动取消）。
结算输出共享 `battleSummary`（双方阵容/战力/速度/存活、动作/回合、总伤害、最高单次、每单位输出/承伤/死亡回合/复活回合/最终血量与存活、
`topDamageUnits/topDamageTakenUnits`、死亡与复活事件，复用 `scripts/aoqi-challenge.py` 的 `build_battle_report`），并按 `battleSummary.teams`
补 `actualBattleComparison`（`basis: battleReport`、`preMatchBasis`、双方战力/速度差与告警）；主结果 `finishWait.finish` 不保留完整原始 `br`，
需原始日志时用 `--battle-log-out` 另存仓库外 JSON（拒绝与 `--out` 同路径、拒绝覆盖已有文件，写入失败仅记 warning 不阻断主结果，
缺少 `br` 的提示只在 `--apply` 收到结算时产生）；控制台摘要/实战对比只打印一次，warning/error 统一在结尾输出一次；
超时/认输清理输出 `cleanupStatus` 枚举并对不确定回包告警。

### 共享无头登录

`scripts/aoqi-api.py` 提供 `wait_aqlib_ready` 与 `launch_game_page`（`find_chromium` 回退、`headless_launch_kwargs` SwiftShader、
`open_game_page` Cookie 与 WebGL 预检、就绪等待超时并在失败时关闭浏览器）；`scripts/aoqi-scan.py` 与 `scripts/fetch_h5_pet.py`
自动登录复用该 helper 并在异常时关闭浏览器。

### 精灵进化工具

`scripts/aoqi-pet-evo.py` 写前/写后刷新拥有缓存（`cacheStale/warnings`，`--strict-refresh` 返回退出码 3）；复用共享
`classifyWriteResp`（`requireR=true`）并统计 `writeAttempted/writeOk/ambiguousWrite`，超时/不确定写由写后背包/仓库回读证明进化完成时
按 `verifiedByReadback/ambiguousConfirmedByReadback` 确认成功并告警，结果 JSON 原子写入；`evaluate_evolve_state` 只读判定
`verdict=already_evolved|target_owned|not_evolved|unknown` 供超时复核；目标 raceId 已拥有且前置仍在时判 `target_owned`，`plan_evolve` 拒绝重复规划进化或直接新获得。

### 模拟器求解参数

`sim/solve.py` 支持 `--stargod-search` / `--astrolabe-search` 分别搜索星神槽位与星轨闪耀选择（均默认关闭，同时开启自动走
交替联合搜索；三类搜索共用 `EvalGuard` 的 `--max-evals/--time-limit/--prune-assumption-uses/--progress-every`），`--battle-seeds` 做最终候选多 seed 复评，`--seed-jobs` 指定并行复评进程数；`--summon-pair 召唤师sid:契约兽sid`
自动补入契约兽并要求双方同时在阵（站位自由），未显式 `--slots` 时上阵数为 `own_slots+1`。

## 目录与模拟器

| 路径 | 用途 |
| --- | --- |
| `aoqi/` | 跨脚本公共包：路径与 CDP 配置、JSON 原子读写、写工具/确认门禁（`local_confirm_gate.py`）、商店共享解析与门禁（`shop_support.py`）、操作任务契约/状态核验/兑换确认门禁（`op_guard.py`，`scripts/aoqi-op-guard.py` 仅 CLI 入口）、领取前/写后拥有精灵刷新（`preclaim.py`，`scripts/aoqi-preclaim-refresh.py` 仅静态转发入口）、图鉴名称匹配与近似消歧（`pet_matching.py`）、直接领取候选只读核验与进化前置核验（`claim_check.py`，`scripts/aoqi-claim-check.py` 仅静态转发入口）、官方通用挑战攻略 1036_1 解析与可获取判定（`challenge_strategies.py`，`scripts/aoqi-challenge-strategies.py` 仅静态转发入口）、培养帕累托前沿与进化链分析（`cultivate_pareto.py`，`scripts/aoqi-cultivate-pareto.py` 仅静态转发入口）、挑战→培养只读桥接（`challenge_bridge.py`，`scripts/aoqi-challenge-bridge.py` 仅静态转发入口）、背包/仓库精灵转移包装（`pet_move.py`，`scripts/aoqi-pet-move.py` 仅静态转发入口）、未引用 AQLib 服务统一接入包装（`service_content.py`，`scripts/aoqi-service-content.py` 仅静态转发入口）、挑战候选收益排序与前置链分析（`challenge_candidates.py`，`scripts/aoqi-challenge-candidates.py` 仅静态转发入口）、单次挑战执行与战报解析包装（`challenge.py`，`scripts/aoqi-challenge.py` 仅静态转发入口）、精灵进化与直接新获得包装（`pet_evo.py`，`scripts/aoqi-pet-evo.py` 仅静态转发入口）、百变阵加成定义（`affix.py`，`sim/affix.py` 保留兼容转发）、拥有清单契约兽关系解析（`owned_contracts.py`，`sim/owned_contracts.py` 保留兼容转发）、拥有精灵状态口径（`pet_status.py`）、接口客户端与页面桥接核心（`api_client.py`，各脚本静态导入）、账号凭据与登录回调（`credentials.py`）、共享 CDP 登录会话（`session.py`，脚本 `scripts/aoqi-session.py` 仅 CLI 入口）、逐梦之途失败本地回退与关卡校准（`newbietraining_fallback.py`，战报反推与起始生命对齐拆分至 `newbietraining_battle_infer.py`，异常类型在 `newbietraining_errors.py`，`scripts/aoqi-newbietraining-fallback.py` 仅静态转发入口）；回归兑换静态表/获取标注（`reback_exchange.py`，活动与规划/配置脚本静态导入）；阵型方案协议/状态/切换改名计划/CLI 核心（`formation.py`，`scripts/aoqi-formation.py` 保留可注入入口与薄包装）；VIP 周/月礼包协议/状态/计划/CLI 核心（`vipgift.py`，`scripts/aoqi-vipgift.py` 保留可注入入口与薄包装）；精灵多形态切换协议/状态/计划/CLI 核心（`multiform.py`，`scripts/aoqi-multiform.py` 保留可注入入口与薄包装）；全民挑战·温校准/CLI 核心（`lingchuwen_cli.py`，`scripts/aoqi-lingchuwen.py` 保留可注入 loader 与薄包装）；全民挑战·温闭环核心（`lingchuwen_loop.py`，`scripts/aoqi-lingchuwen-loop.py` 仅保留兼容导出与入口）；每日签到/活跃核心规划/JS 构造在 `daily_core.py`、CLI 编排在 `daily_cli.py`（`scripts/aoqi-daily.py` 保留可注入入口与薄包装）；账号扫描 JS 模板/面板归一/缓存合并解析核心（`scan/core.py`、`scan/plan.py`、`scan/cache.py` 组成 `aoqi/scan/` 扫描子包，`scripts/aoqi-scan.py` 保留凭据会话、索引读取与 CLI）；逐梦之途挑战失败闭环工具/候选池阵容转换/摘要/参数解析核心（`newbietraining_loop.py`）与主循环（`newbietraining_loop_runner.py`，`scripts/aoqi-newbietraining-loop.py` 保留 loader、门禁包装与注入薄包装）；H5 活动奖励规则装配/领取 JS/汇总/选择契约核心（`activity_core.py`）与 CLI 主流程（`activity_cli.py`，`scripts/aoqi-activity.py` 保留兼容导出、测试注入入口与薄包装）；官网精灵大全抓取/解析/头图/归档构建核心（`spirits_archive.py`，`scripts/archive_spirits.py` 保留 CLI）；VIP 兑豪礼/组队兑钻协议/状态/计划/JS 核心（`vipdiamond_events.py`，`scripts/aoqi-vipdiamond-events.py` 保留探测门禁与写入编排）；外部阵容图鉴核对/别名消歧/拥有状态核心（`lineup_audit.py`，`scripts/aoqi-lineup-audit.py` 保留 CLI）；星神魔盒目录/状态/计划/协议 JS/评估核心（`stargod_exchange.py`，`scripts/aoqi-stargod-exchange.py` 保留门禁与 CLI）；活跃福利签到奖励目录/状态归一/任选计划/JS 核心（`urc.py`，`scripts/aoqi-urc.py` 保留注入入口与写入编排）；精灵羁绊/团队状态归一/计划/JS/回读核心（`relation.py`，`scripts/aoqi-relation.py` 保留注入入口与 CLI）；永恒战场战役解析/计划/协议 JS/战报判定核心（`eternalbattlefield.py`，`scripts/aoqi-eternalbattlefield.py` 保留注入入口与 CLI）；通用精灵领取/进化配置/计划/JS/核验核心（`claim_apply_core.py`，`scripts/aoqi-claim-apply.py` 保留加载注入与写入编排）；联盟商店配置/计划/协议 JS/刷新状态核心（`league_shop.py`，`scripts/aoqi-league-shop.py` 保留写入编排与 CLI）；月福利中心商店配置/计划/协议 JS/刷新状态核心（`monthly_welfare.py`，`scripts/aoqi-monthly-welfare.py` 保留写入编排与 CLI）；兑换中心 page7/8/9 商店配置/计划/评估/协议 JS 核心（`exchangecenter_shop.py`，`scripts/aoqi-exchangecenter-shop.py` 保留门禁与 CLI）；逐梦之途离线阵容评分/配对/候选核心（`newbietraining_lineup.py`，`scripts/aoqi-newbietraining-lineup.py` 保留 CLI）；S4 赛季商店配置/状态/计划/协议 JS 核心（`s4_shop.py`，`scripts/aoqi-s4-shop.py` 保留门禁与 CLI）；排位赛兑换商店配置/计划/JS 核心（`qualifying_shop.py`，`scripts/aoqi-qualifying-shop.py` 保留门禁与写入编排）；永恒战场兑换商店配置/计划/JS 核心（`eternalbattlefield_shop.py`，`scripts/aoqi-eternalbattlefield-shop.py` 保留门禁与写入编排）；本地可视化服务会话/文本定位/HTTP 处理核心（`gui.py`，`scripts/aoqi-gui.py` 仅保留 CLI 与静态转发）；竞技场状态归一/计划/战报解析核心（`arena.py`，`scripts/aoqi-arena.py` 保留可注入 API 入口与 CLI）；精灵基础操作状态归一/计划/JS 核心（`pet_basic.py`，`scripts/aoqi-pet-basic.py` 保留可注入 API 入口与 CLI）；灵初黑金但丁/星绛挑战状态/阵型/写后判定核心（`lingchu_challenge.py`，`scripts/aoqi-lingchu-challenge.py` 仅保留 CLI 与静态转发）；S4 赛季禁果圣树配置/计划/回读核心（`ss4_tree.py`，`scripts/aoqi-ss4-tree.py` 保留可注入 API 入口与 CLI）；模拟器画像导出配置解析与汇总（`sim_profile.py`，`scripts/aoqi-sim-profile.py` 仅保留 CLI 与静态转发）；荣誉勋章/成就奖励配置、计划与回读核心（`honor_medal.py`，`scripts/aoqi-honor-medal.py` 仅保留 CLI 与静态转发）；钻石任务状态归一与动作/活跃计划（`diamond_task.py`，`scripts/aoqi-diamond-task.py` 保留门禁与写入编排）；邮件/离线附件状态归一与计划（`mail.py`，`scripts/aoqi-mail.py` 保留可注入 API 入口与 CLI）；契约兽绑定/解绑状态归一与计划（`contract.py`，`scripts/aoqi-contract.py` 保留可注入 API 入口与 CLI）；下一步建议来源校验与报告聚合（`next_step.py`，`scripts/aoqi-next-step.py` 仅保留 CLI 与静态转发）；活动静态规则表与领取 JS 模板（`activity_data.py`，已拆分 `activity_templates.py` 存放领取 JS 模板并静态再导出，活动汇总明细在 `activity_summary.py`；`scripts/aoqi-activity.py` 静态导入）；月福利中心商店读写 JS 模板（`monthly_welfare_templates.py`，`scripts/aoqi-monthly-welfare.py` 静态导入）；永恒战场商店读写 JS 模板（`eternalbattlefield_shop_templates.py`，`scripts/aoqi-eternalbattlefield-shop.py` 静态导入）；联盟商店读写 JS 模板（`league_shop_templates.py`，`scripts/aoqi-league-shop.py` 静态导入）；通用精灵领取/进化读写 JS 模板（`claim_apply_templates.py`，`aoqi/exchange/claim_apply_core.py` 静态导入）；官方活动配置抓取/解析/核对（`activity_config.py`，`scripts/aoqi-activity-config.py` 仅静态转发入口）；回归兑换执行与规划（`reback_exchange_apply.py`，已拆分 `reback_exchange_templates.py` 读写 JS 模板子模块并兼容导出；`scripts/aoqi-reback-exchange-apply.py` 仅静态转发入口）；全子系统培养与卸下（`cultivate.py`，已拆分 `cultivate_support.py` 共享读写/请求/材料预取、`cultivate_equipment.py` 装备养成、`cultivate_starwheel.py` 星轮、`cultivate_source.py` 源兽、`cultivate_badge.py` 元魂、`cultivate_proficient.py` 专精、`cultivate_level.py` 等级经验、`cultivate_talent.py` 天赋、`cultivate_stargod.py` 星神子模块并兼容导出；`scripts/aoqi-cultivate.py` 仅静态转发入口）、培养状态扫描（`cultivation_scan.py`，`scripts/aoqi-cultivation-scan.py` 仅静态转发入口）；按帕累托前沿自动培养循环（`cultivate_pareto_auto.py`，主循环/CLI 在 `cultivate_pareto_auto_run.py`，`scripts/aoqi-cultivate-pareto-auto.py` 仅静态转发入口）；无用精灵星神批量卸下（`cultivate_unload.py`，`scripts/aoqi-cultivate-unload.py` 仅静态转发入口）；逐梦之途接口包装与挑战流程（`newbietraining.py`，已拆分 `newbietraining_config.py` 常量/路径/进度解析、`newbietraining_js.py` JS 构造、`newbietraining_formation.py` 阵型校验、`newbietraining_direct_failure.py` 失败回退、`newbietraining_auto.py` 自动挑战循环子模块并兼容导出；`scripts/aoqi-newbietraining.py` 仅静态转发入口）；`aoqi/domain/` 放无 I/O 纯业务规则 |
| `guides/` | Markdown 攻略：新手、精灵与养成、PVE、PVP |
| `docs/` | GitHub Pages 静态站与生成数据（`docs/data/`） |
| `sim/schema.md` | 模型 JSON 顶层字段、引擎原生状态与通灵师 schema |
| `sim/schema-enums.md` | 模型 `on`/`cond`/`op`/`who` 枚举 |
| `sim/extending.md` | 引擎/求解器扩展流程与求解输出口径 |
| `sim/engine.py` | 固定种子概率战斗引擎门面（基础类型 `engine_types.py`、条件/目标/操作 `engine_ops.py`、回合与结算 `engine_turns.py`） |
| `sim/models/<sid>.json` | 每只精灵一份独立模型文件 |
| `sim/stages/<stage>.json` | 关卡敌阵、规则、面板、模式（不含我方布阵或结论） |
| `sim/solve.py` | 布阵爬山求解器（CLI 编排 `solve_cli.py`、结果判定 `solve_verdict.py`）：外部候选池、`--pool-top` 按实际面板/账号战力预筛、`--owned-file` 契约兽归属校验、实际面板、星神/星轨搜索与多 seed 复评；`--max-evals` 整轮模拟预算（`evalGuard`）、`--time-limit` 墙钟时限（含多 seed 复评）、`--progress-every` 分批进度、`--prune-assumption-uses` 占位假设出手即剪枝、自动读取关卡 `own_contracts` 单配对；多 seed 复评跳过记为 `seed_sweep.incomplete` 并返回 `incomplete_seed_sweep`；星神/星轨/联合搜索共享 `EvalGuard`；最终多 seed 复评按任务检查预算/时限，超时跳过并退回预算，`--prune-assumption-uses` 覆盖复评战斗；求解参数见「模拟器求解参数」 |
| `sim/stargod.py` | 星神模拟口径：己方属性已含在实际面板，按官方等级表接入开局气势与概率属性；星神副本池/重分配校验与审计 |
| `sim/affix.py` | 百变阵加成（阵法属性）0..9 官方描述与效果表，供引擎/求解/确认/全民挑战透传 |
| `sim/enemy_build.py` | 敌方养成审计：汇总 `enemy_panel` 与战斗日志 `enemy_inference` 的采用字段、来源、样本数与 `unmodeled` 缺口，不做满配假设 |
| `sim/loadout.py` | 星轨（天迹星轮）与元魂等阶配置输出；星轨候选空间、方案替换 effects、合法性与审计 |
| `sim/confirm.py` | 多关本地确认门禁与结构化判定（敌方攻击 1.5x/2.0x 敏感性门禁已删除，确认只依据真实校准面板与回放）；`--battle-seeds` 多 seed 复评，`--jobs` 单进程内并行进程数；`--owned-file` 校验背包 `pack_sids` 与契约兽归属，`--summon-pair 召唤师sid:契约兽sid [--slots N]` 补入契约兽并强制配对双方同时在阵（站位自由）；读取关卡固化 `own_contracts` 校验可选配对站位并补池；无 `pass_survive_num` 关卡默认门槛 0；`--replay-file` 校验校准关卡回放；`--max-evals/--time-limit/--progress-every` 约束多 stage/seed 与敏感性复测任务，跳过任务记 `skipped`，未全完成分别判 `incomplete_seed_sweep`/`incomplete_sensitivity`（退出码 3），顺序复评逐任务检查预算/时限，跳过任务退回预留预算；输出 `seed_sweep.incomplete`/`evalGuard`/`sensitivity_incomplete`/`sensitivity_skipped_reason`/`sensitivity_blockers`；`Battle` 支持 `deadline` 到点中止，仅面板缺口且过门槛时判 `incomplete_panels`；输出 `own_contracts`/带 `mainTurn`/`alreadyActedThisRound` 的假设明细/`model_gaps`/`replay_ok`；`enemy_attack_sensitivity` 固定为空对象（敏感性门禁现已删除） |
| `sim/owned_contracts.py` | 只读解析 `aoqi-owned.json` 的契约兽→召唤师归属、合法配对与实例 id，供求解/确认契约校验与全民挑战预检使用 |
| `sim/replay_gate.py` | 服务端战报回放门禁（初始气势/契约复生/进场生命/开场动作/结果与主行动序列），支持 `--owned-file` 按实例 id 解析阵容与注入本阵契约配对（显式 `lifeMult` 生效，缺省不放大）、`--flags-file/--stargod-file/--astrolabe-file/--yuanhun-file/--effects-file` 完整养成档案与 `profileFiles` 审计、`checks.contracts.stageIssues` 校验关卡 `own_contracts` 站位、`writeResponse.br` 输入，退出码 0 通过 / 2 不一致 / 1 输入错误 |
| `sim/log_events.py` | 解析服务端日志 `orrt=2`/`si=None` 进场前动作（变身等）并把未建模变身/事件标注为 `model_gaps` |
| `tests/README.md` | 测试分层、主题说明与单独运行命令 |

- **“改进”请求流程**：用户说“改进”时不得只口头说明或转去继续账号任务，更不得擅自转去模拟/无关改动；改进对象必须锁定用户点名的问题（流程违规、门禁漏洞、接口缺陷等）。流程违规类改进必须落到 `scripts/`/`skills/`/`tests/` 的规则与门禁代码及回归测试；必须把改动提交并推送 `origin/main`，执行 `python3 scripts/aoqi-compliance-guard.py improvement-check --commit <提交号> --test-log <make check日志>` 通过（改动含 `tests/` 回归测试、已推送 origin/main、工作区干净、测试全部通过）后再汇报提交号与测试结果；未完成 `improvement-check`、测试未全过、工作区有未提交改动或校准/回放未闭环时禁止擅自退出；`improvement-check` 通过只是中间节点（返回 `mustContinue=true`、退出码 3），不得当作结论或结束回复，必须继续执行用户点名的原任务/校准闭环，直到目标完成或 `stop-check` 允许的外部阻断；改进轮结束必须通过 `stop-check --require-clean-worktree`。每次 `sim/solve.py` 产出后必须执行 `scripts/aoqi-compliance-guard.py solve-check --solve-output <输出>`：求解成功仍须 confirm/真实挑战；未找到或带候选预筛(pool_top<pool_before_top)的结果不是无解证明，必须继续扩大候选池/预算重解，严禁求解后直接最终回复。
