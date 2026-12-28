---
name: aoqi-guide
display_name: "奥奇攻略项目工程"
description: 维护和改进《奥奇传说》页游攻略仓库 aoqi-guide 时使用：更新攻略文档与静态站点、归档精灵图鉴、逐只手工建模精灵技能、扩展战斗引擎与求解器、运行本地确认门禁、使用账号扫描缓存，以及按要求校验并推送到 origin/main。遇到“改进/优化项目”“给某只精灵建模”“本地确认能不能打”“推送改动”“扫描拥有精灵”等任务时触发；只收页游内容，不含手游。
---

# 奥奇攻略项目工程

仓库：`shushuzn/aoqi-guide`（工作区父目录下的 `aoqi-guide-repo/`，分支 `main`）。项目包含攻略文档与静态站 `docs/`、H5 账号扫描与图鉴归档 `scripts/`、逐只手工建模的模拟器 `sim/`，以及本 skill。

## 检索范围

- 查规则、脚本或测试：只用 `rg`/`Grep` 扫 `skills/aoqi-guide/`、`scripts/`、`tests/` 中明确的文件或目录。
- `docs/data/` 是归档/生成的大 JSON 数据，禁止纳入常规关键词搜索；查图鉴或站点数据时按 id 定向读取。
- 细节按主题拆分到以下参考文档，修改对应任务前先读对应文档，避免在主文档里翻找命令细节。

## 硬约束
- **检索先限域**：排查规则、代码或培养逻辑时只检索 `skills/aoqi-guide/`、`scripts/`、`tests/` 等目标目录；`docs/data/` 是生成数据，禁止把 `docs/data/` 全量纳入 grep 或输出大段 JSON；只有明确查图鉴或站点数据时才定向读取具体文件。

- **严格按授权范围改动**：用户只要求核实、解释或区分归属时，只做只读核对并回答；未经用户明确指定，不得擅自修改代码、模型、测试、README，不得执行 `git revert`，不得覆盖工作区已有改动。整改必须严格限定在用户指定范围和文件内，不得扩大范围或顺手改动。
- **兑换与程序改进是两条独立命令（模拟引擎改进除外）**：用户只下达兑换、领取、培养或挑战等账号操作命令时，只做只读预览与实际执行，不得同时修改代码、模型、测试、skill、文档，也不得发起提交推送；发现需要改程序才能继续时必须立即停下汇报，等用户单独下达改进命令后再改。**例外：模拟引擎校准/回退相关改进（`sim/engine.py`、`sim/models/`、`sim/stages/`、`scripts/aoqi-newbietraining-fallback.py` 及其测试/README/CHANGELOG）无需用户另行下达单独改进命令**，在挑战或项目推进中依据服务端战斗日志/技能原文发现偏差时直接实现、补测试并提交推送；但仍不得在只读/解释或账号操作轮顺手发送任何兑换、领取、培养或额外挑战写请求，非模拟引擎改动仍须单独改进命令。用户只下达项目改进命令时，不得发送任何兑换、领取、培养或挑战写请求，不得顺手继续未完成的账号操作批次。禁止把两类命令混在同一轮执行。`scripts/aoqi-reback-exchange-apply.py --apply` 在写前检测仓库存在未提交改动会直接拒绝并退出，不发送任何写请求。
- **未包装接口停止领取并报告**：账号操作前先匹配仓库已包装的标准脚本；遇到脚本不支持的活动、Choice 任选、商品或写接口时，遇到未包装接口必须停止领取并报告，不得用 `aoqi-api.py eval`、临时脚本、手动协议调用或 GUI 点击绕过包装发送写请求，也不得先点「选TA」「确定」「确认领取」。报告须写明未包装的活动/接口、已知命令与只读状态、需要补充的包装范围，等待用户另行下达改进命令。
- **文本只写事实性建模信息**：模型 notes、README、提交说明只写可验证的建模事实，禁止写“按当前游戏技能描述更新”这类无信息过程套话、过程自述或多余括注。
- **区分关卡特调与精灵本身技能**：关卡/敌队专属 buff、回合规则、起始气势与近似面板只写 `sim/stages/<stage>.json`，不得写进 `sim/models/<sid>.json`；官方精灵技能与天命技写 `sim/models/<sid>.json`，不得写进 stage。
- **有 diff 必须推送**：任何改动完成并通过 `make check` 后提交并推送 `origin/main`，禁止只做本地 git 提交。
- **不推送具体解法**：公开仓库和线上站点禁止写具体攻略配阵、最优阵、通关解法、求解结论；本地确认用的具体布阵、结果与账号面板不提交，临时文件写到仓库外（如 `/tmp/`）。
- **README 不写数量表述**：`README.md`、`sim/README.md` 等 README 禁止写已建模只数、图鉴总量、攻略条数等统计数字；公式常量与参数阈值除外。
- **凭据不入库**：`.aoqi-login/`、`aoqi-owned.json`、`aoqi-own-pool.json`、`aoqi-own-panels.json` 均被 `.gitignore` 忽略，禁止提交账号凭据或把账号数据（含实际六维面板）写入版本库。
- **只收页游**：剔除手游来源与手游术语；资料与结论不确定时写“以游戏内为准”，不编造。
- **先契约后操作**：任何账号 GUI / computer use 操作前，先把用户点名的目标与入口写成任务契约（如 `/tmp/aoqi-task.json`，不写入仓库），并通过 `scripts/aoqi-op-guard.py check`；契约未通过不得点击。
- **领取精灵前必须刷新拥有状态**：任何领取/进化/兑换精灵的写操作前，必须先用当前登录会话实时读取背包 + 仓库精灵并刷新 `aoqi-owned.json`；禁止凭过期拥有缓存直接领取或确认方案。`scripts/aoqi-claim-apply.py --apply` 与 `scripts/aoqi-activity.py` 的 `--select-*` / `--qjfk-*`（Strengthen 强化自选） / `reback-task --apply` / `yp-preview` 强化项计划已内置刷新门禁（`scripts/aoqi-preclaim-refresh.py`），刷新失败立即中止且不发送写请求；结果 JSON 的 `ownedRefresh` 记录 `scannedAt / petCount / added / removed`。选精灵方案前也应先刷新拥有列表，旧缓存只作参考。
- **官方活动静态配置统一走抓取/核对脚本**：核对或补充活动商品、日历任务、限购、价格、候选列表等官方 JS 静态配置时，先运行 `scripts/aoqi-activity-config.py`（活页面 `--match <活动脚本名>` 一次定位并读取 `ArrayData`，离线复算用 `--js-file`），默认与仓库静态表逐项比对；不确定/缺失配置时禁止先手工翻回包、旧缓存或反复启动无头浏览器逐资源探测。结果快照只写仓库外，`--check` 不一致时必须按官方原值修正并通过测试。
- **回归兑换区分“开启进化”“直接获得”与养成/材料商品**：回归兑换商店商品必须按官方元数据区分 `PetOpen`（开启进化：兑换后仍须拥有前置形态并进入进化面板，不是直接领取）、`PetGain`（兑换后直接获得）、`Choice`（任选，需展开选项）、`CommonEnhancePrize`（指定精灵养成，需选择背包内候选精灵实例）与 `BatchMaterial`（批量材料，按数量购买）。`scripts/aoqi-activity.py` 预览会为每个可兑换精灵输出 `exchangeType / exchangeTypeLabel / raceId / prereqRaceId / prereqName / prereqOwned / obtainableNow / blockedReason`（任选在 `options` 内逐项标注），并在 `exchangeableGoods` 列出货币足够且未达限购的非精灵商品（`index / name / kind / kindLabel / cost / remainingTimes / requiresPet / comboType / candidateCount / grant / priorityRank`），按 `priorityRank` 排序（红星 `index 152` 为最高优先，预算先覆盖红星）；**账号规则禁止兑换金币（`index 155`），预览直接排除、`apply` 直接阻断**；拥有缓存缺失、类型未知或任选元数据缺失时 `obtainableNow` 为 `null`，**禁止**把它说成可领取或推荐。给用户推荐兑换前必须重新只读预览并刷新拥有缓存，只把 `obtainableNow == true` 的项纳入方案；`PetOpen` 方案必须写明“需已拥有前置并去进化面板完成进化”。可用 `scripts/aoqi-reback-exchange-plan.py --preview ../aoqi-activity-reback-task-preview.json --owned ../aoqi-owned.json --out ../aoqi-reback-exchange-plan.json` 生成只读可行组合（自动排除阻断/未知项，不发送游戏写请求）；具体兑换仍必须由用户明确确认后按 `kind: select` 门禁执行，禁止自动兑换。
- **回归兑换写操作统一走 `scripts/aoqi-reback-exchange-apply.py`**：默认只读预览；`--apply` 必须同时提供已批准的 `kind:select` 契约 `--task`、用户确认原话 `--user-said` 和明确商品 `--items <index,...>`。脚本写前先刷新 `aoqi-owned.json`（失败即中止），支持 `PetOpen`（兑换后必须用已拥有前置发送 `1022_1` 进化）、`PetGain`（直接获得）、`BatchMaterial`（`--qty` 数量，如皮肤碎片；`index 155` 金币已禁止兑换并被硬阻断）与 `CommonEnhancePrize`（必须用 `--pet-id` 或 `--pet-race` 指定背包内候选精灵；等级/源兽/金星/元魂/红星/星迹等按 `comboType` 做写前与回读校验，专属元魂觉醒另发 `x`/`y`），不支持 `Choice` 任选；会阻断已兑换/次数用尽/余额不足/目标已拥有/缺前置/前置在仓库但背包已满/强化目标不在候选或已满；每笔写请求前调用 `aoqi-op-guard.py step`（surface 写具体商品名与目标精灵），逐笔发送、失败即停不重试，并回读兑换商店、代币与背包/仓库校验。禁止用临时脚本或手动接口绕过此包装。
- **秘密口令（PV 福利口令）统一走 `scripts/aoqi-password-exchange.py`**：官方活动 `passwordexchange`（社区中心「口令&兑换码」左侧）对应 `PEClient.exchange`，XT 命令 `1008_20230113_spw_1`，请求体 `{pw: 口令, ci: AQLib.ActUtil.getNewChangeSetId()}`；成功回包 `r` 为空或 `1`，服务端经该 `ci` 推送材料变化；`r=-1` 口令错误、`r=-2` 口令无效、`r=-4` 已经领取过该礼包。脚本默认只读预览（读取 `--expect type:id:num[,type:id:num...]` 对应材料库存，不发送写请求）；领取必须显式 `--apply --user-said <用户原话>`，单次发送、写后回读期望材料增量并读取该 `ci` 变更集，失败/回读不一致/超时立即停止且不重试，结果只写仓库外。它与另一套兑换码协议（`CardExtension` 命令 `35_1`，`{c,p}`）不同，禁止混用。其它未包装口令/兑换码接口按「未包装接口停止领取并报告」处理。
- **回归豪礼抽皮肤统一走 `scripts/aoqi-activity.py` 的 `reback-skin`**：默认只读 `1039_1_0` 预览皮肤任选 16 个选项（15 皮肤 + 皮肤碎片*100，含已拥有状态）、代币余额 `tn`、保底进度 `gc` 与进度奖励 `pb`；Choice 进度奖励预览列出选项名、`choiceType` 与可放入的背包精灵 `eligiblePets`（含未点亮专属星迹链下标）；`--apply` 只自动领固定进度奖励 `1039_1_3`，Choice 进度奖励必须走已批准 `kind:select` 契约与 `--reback-skin-progress-task / --reback-skin-progress-index / --reback-skin-progress-option / --reback-skin-progress-choice`（选「放入精灵激活专属星迹」另传 `--reback-skin-progress-pet`，该精灵有多条未点亮专属星迹链时传 `--reback-skin-progress-chain`），写前校验候选 raceId 与未点亮专属星迹、写后回读 `pb` 与专属星迹点亮状态；抽奖 `1039_1_1` 必须显式 `--reback-skin-draw N` 且仅用户明确点名时使用（每抽消耗 20 代币，回读 `tn/td` 变化）；皮肤任选大奖 `1039_1_2` 必须走已批准 `kind:select` 契约与 `--reback-skin-task / --reback-skin-option / --reback-skin-choice`，写前校验待选状态与已拥有皮肤、写后回读待选清空且所选皮肤已获得；抽奖、皮肤任选与 Choice 进度奖励三者禁止同批执行。
- **2027年费预热四期宝库统一走 `scripts/aoqi-activity.py` 的 `yp-preview`**（`YPPV2026_Client`，活动键 `yearpaypreview2026`，读取 `1019_0` / 兑换 `1019_1`，`ai=5919`）：默认只读返回四币 `3299/3300/3301/3302` 余额、今日/累计获取与 16 项宝库限购（`goods` 含 `index/serverIndex/tab/name/kind/cost/limit/totalTake/remainingTimes/affordableTimes/requiresPet/comboType`），两项强化商品同时给出候选目标精灵 `eligiblePets`（`petId/raceId/name/level`；组合 43 附未满级元魂槽数量与槽位下标，组合 34 附自动选槽的 `redStarPlan`）；兑换必须显式 `--apply` 并提供已批准 `kind:select` 契约 `--yp-preview-task`、计划 `--yp-preview-plan index[:qty],...` 与强化项目标 `--yp-preview-target index:petId[:raceId]`，目标必须在拥有缓存 `aoqi-owned.json` 唯一命中（背包 `bag=pack`、名称与 raceId 非空、raceId 属于官方候选），`guardChoice` 必须写成 `{index}:{商品名}→{raceId} {精灵名}（实例{petId}）` 并逐项过 `aoqi-op-guard.py step`（surface `兑换：<guardChoice>`）；未指定、名称/raceId 缺失或与背包实际不一致均阻断。写前预检限购/余额/候选 raceId/明确名称与 raceId/槽位，组合 43 数量 2 需两个明确目标并按顺序预检未满元魂槽，组合 34 按官方推荐红星自动选槽；逐笔发送 `1019_1 {ai:5919, ci, bi, n}` 或组合 43 `{ch:0, pi, x, y:0}`（`y:0` 对应客户端元魂升级） / 组合 34 `{ch:0, pi, si, di}`，写后回读累计兑换数、代币扣减与目标元魂/红星状态（`writes` 附 `petId/petRaceId/petName/slot/defineId/starName`）；其它组合或非强化目标直接拒绝，未提供计划不发写请求。
- **经验果库存必须按官方目录查全**：查询或决策经验果库存统一走 `scripts/aoqi-inventory.py`（只读调用 `ActUtil.getMyMaterilaById(4,id)`，默认读取 `scripts/data/experience-fruits.json` 的全部 17 种经验果）；禁止只查单一 `4:177` 或把读取失败/回包缺项当成 0 后宣称「没有经验果」。经验果兑换类计划（如月福利中心 20万经验果）必须汇总全部经验果库存并在 `plan.warnings` 显式提示已有库存。
- **月福利中心商店写操作统一走 `scripts/aoqi-monthly-welfare.py`**：月福利商店是统一商店框架 `serverId=5`（活动 1792），只读 `1008_20260313_es_0`，写入 `1008_20260313_es_1`；支持 `BatchMaterial`（`n` 数量）、`Choice`（`ch` 0 基选项下标）与 `CommonEnhancePrize`（`ch:0 + pi` 背包精灵实例；专属元魂觉醒 type44 另按客户端发送 `x`=可觉醒槽位下标、`y:1`，脚本从 `yuanhunSlotList` 选首个 `exclusiveId>0 && !isActivateExclusive` 槽位并回读该槽位觉醒状态）三类。默认只读预览，`--pick` 逐项指定商品与目标（`9:pet=raceId` / `13:opt=类型:id` / `15:qty=9`）；`--apply` 必须同时提供已批准的 `kind:select` 契约 `--task`、用户确认原话 `--user-said`，写前刷新 `aoqi-owned.json`（失败即中止），逐笔 `aoqi-op-guard.py step`（surface `月福利兑换：<guardChoice>`），逐笔请求前重读商店/余额/目标精灵状态、写后回读限购计数、福利币与目标养成/素材库存，失败即停不重试；结果只写仓库外。商品静态配置在 `scripts/data/monthly-welfare-shop.json`。禁止用临时脚本或手动接口绕过此包装。
- **年费团队送豪礼统一走 `scripts/aoqi-activity.py` 的 `qjfk`**：只读 `1019_0 {ai:5920}` 返回禁庭币、每日次数、6 档开启/领取状态与选项（Material 选项显示可读名称与数量）；已批准 `kind:select` 契约下支持 Strengthen 档位 2/5 与 Material 档位 0/1/3/4 自选领取，Strengthen 必须传 `--qjfk-pet`，Material 不传 `--qjfk-pet/--qjfk-race` 且 `--qjfk-choice` 必须包含选项名或参数。`1019_1` Strengthen 发送 `{ai:5920,ci,ch:2*option,bi:100+index,pi}`；Material 按客户端发送 `{ai:5920,ci,ch:选项serverIndex,bi:100+index}` 且不发送 `pi`，写前读取材料库存，写后回读档位 `gained=true` 且所选材料库存增量达到选项数量；PetPool 等未包装选项仍只标记 `needsSelect`，失败即停不重试。
- **按需刷新（需要什么刷新什么）**：账号缓存统一放仓库上级目录（仓库外，默认 `../aoqi-owned.json` / `../aoqi-own-pool.json` / `../aoqi-own-panels.json` / `../aoqi-cultivation-state.json` / `../aoqi-source-state.json` / `../aoqi-stargod-state.json`）。只刷新当前操作实际需要的域，不要每次全量重扫：
  - 规划与检查优先用 `python3 scripts/aoqi-refresh.py --need <域> --check`；真正刷新去掉 `--check`，已新鲜（默认 30 分钟）的域自动跳过，只有缺失/过期/目标 sid 缺面板的域才执行；`--force` 强制刷新。
  - 领域：`owned`（拥有身份清单）、`pool`（已建模候选池，可离线重算）、`panels`（六维面板，支持 `--panel-sids` 定点补抓）、`cards`（昵称卡）、`cultivation` / `source` / `stargod`（独立状态快照）。
  - `aoqi-scan.py` 默认只刷新 `owned,pool`；未请求的 `cards` / `panels` 保留旧缓存不覆盖；只有 `--need panels --panel-sids <sid,...>` 才逐只补抓目标仓库精灵详情，`--refresh-panels` 才是全量补抓；面板缓存按 sid 合并并记录 `refresh.panelSidAt`。
  - 领取/选精灵前的 `aoqi-preclaim-refresh.py` 只刷新拥有身份字段（`refreshScope=["owned"]`），保留旧 panel/power/attr 与昵称卡，候选池仅在内容变化时重写；不要为该门禁触发面板补抓或昵称卡扫描。
- **自选奖励先核验再确认**：遇任选/自选奖励必须用 `kind: select`，不得用 `claim` / `nurture` 绕过；先核对账号当前精灵实际养成状态（源兽等级/阶数/已装备、元魂、星神等），不得只凭拥有精灵列表和攻略推荐推断；`aoqi-owned.json` / `aoqi-actual-panels.json` 不含这些等级数据时，必须查看游戏实际面板或停下询问，不得猜。方案写入契约并先展示给用户，**用户明确确认前不得点击「选TA」「确定」「确认领取」**；最终点击的 surface 必须写具体选项名。
- **源兽状态只读接口采集**：神源兽任选必须先通过接口只读采集账号实际源兽神觉状态（`petSacredEquipment`：源兽名称/星级/阶数/是否满阶），再交给帕累托算法比较候选；默认只扫描最新两个时代 `[灵初]`、`[神运]`，仓库先按名字过滤时代再逐只读详情，禁止把全部旧时代仓库精灵都请求一遍。账号源兽状态与算法结果只写仓库外，不得把具体选择结论、账号数据或凭据写入仓库。
- **星神状态只读接口采集**：红色星神任选必须先通过接口只读采集账号实际星神槽位（普通槽/万变槽、星神、品质、等级）、官方推荐红星与背包库存，再交给帕累托算法比较候选；默认只扫描最新两个时代 `[灵初]`、`[神运]`，仓库先按名字过滤时代再逐只读详情，禁止把全部旧时代仓库精灵都请求一遍。账号星神状态与算法结果只写仓库外，不得把具体选择结论、账号数据或凭据写入仓库。
- **背包 / 仓库按时代整理**：仅在用户点名要求整理时执行写接口；默认先跑只读预览确认待转移数量与背包容量，再显式 `--apply`。只把背包中非目标时代（默认 `[灵初]`、`[神运]`）精灵放回仓库，再把仓库中目标时代精灵取回背包；禁止用 `PetWarehouseService.sendPetToPackageWithNoPanel` 触发满包替换，容量不足直接拒绝，相邻请求节流、任一步失败即停。账号转移结果只写仓库外，不得入库。
- **培养状态统一只读接口查询**：检查账号精灵培养状态优先用 `scripts/aoqi-cultivation-scan.py`，一次 `PetDataService.getMyPets` 即返回背包精灵的等级、六维、天赋、星神、星轮、源兽、元魂、专精与装备，不逐只 `viewSinglePet`、不逐页点界面；仓库仅对目标时代精灵补详情并节流。账号培养状态只写仓库外，不提交入库。
- **不逐页乱翻候选池**：任选自选只按账号核心精灵与缺口核对必要候选，不为“看完整个池子”连续翻页；目标候选不在当前可见范围时，停下说明依据与缺口，不靠翻页凑结论。
- **禁止探索式点击**：只走用户点名的入口；不得为了找入口在主页翻点“年费福利 / 圣冕秘阁 / 最新活动 / 12月福利 / 大神攻略 / 禁忌之下”等猜测入口。入口不明确或当前页面不在契约允许范围时，立即停止并询问用户，不得连续试错。
- **操作异常即停（仅非战斗场景）**：GUI/接口操作一次无响应或出现非预期页面，先读状态确认；两次无效即停止并汇报，不得盲点翻页硬找目标。本条的“即停”不适用于逐梦之途战斗失败；战斗失败按「挑战失败不得停止」执行。
- **契约兽不得单独上阵，有合法契约配对时不得漏掉契约位**：账号扫描把实时 `_summonerId/_summonerRaceId/_summonedId` 记入 `aoqi-owned.json` 宠物对象（`summonerId/summonerRaceId/summonedId`），候选池自动排除 `summonerId>0` 的契约兽；`aoqi-newbietraining-lineup.py` 未显式传 `--summon-pair` 时自动排除契约兽，显式配对须与快照 `summonerId` 一致并固定召唤师 2 号位、契约兽 3 号位；`set-formation` 与 `auto-challenge --lineup-file` 在连接游戏前按 `--owned`（默认仓库外 `../aoqi-owned.json`）校验并阻断未配对或槽位错误的契约兽阵型，禁止把契约兽当普通精灵单独上阵。求解/确认/闭环必须支持契约配对，不得在账号背包存在有效配对时只出 6 人阵：`sim/solve.py --summon-pair 召唤师模型sid:契约兽模型sid` 自动把契约兽补入候选池并固定 cell1=召唤师、cell2=契约兽（未显式 `--slots` 时上阵位为 `own_slots+1`，邻居/扰动/交叉全部锁定配对位）；`sim/confirm.py --summon-pair 召唤师模型sid:契约兽模型sid [--slots N]` 校验配对双方同时上阵且固定在 cell1/cell2；`scripts/aoqi-newbietraining-loop.py --summon-pair 召唤师实例id:契约兽实例id` 校验快照 `summonerId/summonedId` 双向一致并解析玩家版模型 sid（同名模型优先官方图鉴索引 sid、排除敌方版本），按 7 位阵把 `--summon-pair` 与有效 `--slots` 传入 solve/confirm、映射背包实例并在写阵前校验契约兽槽位；`scripts/aoqi-newbietraining-fallback.py --summon-pair 召唤师模型sid:契约兽模型sid` 透传求解。普通候选池口径仍排除未配对契约兽，但存在合法背包契约配对时求解必须显式配对使用 7 人阵（6 个普通位+1 个召唤位）。
- **长任务必须持续可见**：逐梦之途 `auto-challenge` 每完成一小关、领取节点奖励、战斗失败切换候选阵都会向 stderr 输出带耗时的 `[progress +Xs] ...` 进度并写入结果 `progress` 数组；代理执行长任务时必须拆成短批次/按节点边界推进，至少每完成一关或每 2 分钟向用户汇报一次当前节点、关卡、阵容和结果，禁止长时间静默运行。 `auto-challenge` 默认单批次最多 120 秒（`--max-duration-sec`），到点必须在关卡/战斗边界停下并汇报，禁止一次跑十分钟无进展；需要继续时再开下一短批次。
- **夜间停服判据**：夜间停服从凌晨 02:00 开始；只有页面出现停服文案（“夜已经很深了 / 探险时间”等）或加载 `closed/closed*.mix` 资源才判为停服。02:00 前页面仅停在“100% 正在加载游戏”不得说成停服或让用户等开服，按页面加载/登录会话/网络异常排查；无头客户端就绪必须同时具备 `AQLib/ServiceContainer/ExtMap/SocketClient.instance.sendXtMessage` 且加载页 `.page` 已隐藏/淡出（计算 opacity ≤ 0.05），卡在加载阶段时回报带当前时间的诊断。
- **同阵刷关默认至少 10 次**：同一小关同一阵容已结算战败后不得只打一次就换阵或判定失败：`scripts/aoqi-newbietraining.py`（`auto-challenge`、候选阵轮换及直接单次 `challenge` / `challenge-boss` / `try-use-pass --apply`）与 `scripts/aoqi-newbietraining-loop.py` 均以 `--same-lineup-tries` 控制同阵连续刷关次数，默认 `10`；未满次数时保持原阵继续挑战并输出 `battle-retry` 进度，中途获胜立即停止刷关；刷满仍失败才进入候选阵轮换、失败落盘、校准换阵或 `battle-lost` 判定。禁止通过调小该参数绕过刷关要求（调试/离线测试除外）。
- **官方通用挑战攻略优先于本地模拟**：通用挑战（逐梦之途等）同阵刷满仍败后，`scripts/aoqi-newbietraining-loop.py` 必须先只读查询官方 `normalchallengestrategies` 协议 `1036_1 {id: teamId}`（单独入口 `python3 scripts/aoqi-newbietraining.py --op strategy` 或 `scripts/aoqi-challenge-strategies.py`），不得跳过攻略直接做本地校准/求解。`ofl.ps` 是槽位到 `ofl.cl` 中 `id` 的映射而不是 raceId；官方拥有判定按 `pet-evo-config` 进化链 `requiredRaces` 的族（含背包+仓库）。账号拥有完整官方阵容时，把各槽位 raceId 映射为背包/仓库实例（仓库精灵先用 `PetDataService.sendPet2Package` 取回背包，写阵前校验契约）并按映射后的 9 槽 `ps` 写阵继续挑战；缺少精灵时不得直接当作“缺精灵阻塞”报错：`evoType=1/3`（新获得或进化）且逐梦之途对应 `PetOpen` 节点已通过或 `PetGain` 节点奖励可直接取得时，`scripts/aoqi-challenge-strategies.py` 输出 `directClaimAvailable=true` 与 `1022_1 {pi:-1, ri, evi, ch:0}` 或节点领取提示，闭环以 `strategy-missing-pet-direct-claimable` 停下等待用户确认领取，禁止本闭环代发领取/进化写请求；`scripts/aoqi-pet-evo.py --ri <raceId> --pi -1` 必须在 `evoType=3`（或仅新获得）时支持 `pi=-1, ch=0` 直接新获得并写后核对目标数量增加。`1036_5/6/7`（上传模式/点赞/复制阵容）未包装，禁止发送。
- **挑战失败不得停止**：逐梦之途直接单次实战（`--op challenge` / `challenge-boss` / `try-use-pass`）在 `--apply` 响应 `br.win != 0` 时，`scripts/aoqi-newbietraining.py` 自动在仓库外保存失败场次服务端战斗日志、按挑战前状态与关卡配置写入 `stopReason=battle-lost` / `stopContext`、只读查询敌方队伍并调用 `scripts/aoqi-newbietraining-fallback.py` 生成本地关卡草稿并执行模拟校准/求解，`--fallback-mode background`（默认）在结果落盘后立即退出并输出 `[progress +Xs]`，`sync` 保留同步等待；结果 `fallback` 记录状态与输出路径。这只是本轮自动流程的中间步骤，不得停止、不得结束任务或停在“已进入本地模拟”，不得等待用户再次下达“继续挑战”。继续流程优先使用单命令闭环 `scripts/aoqi-newbietraining-loop.py`（同一 `AQLibClient` 会话复用、失败落盘→官方攻略 `1036_1` 优先读取与写阵→无可用攻略时校准→`sim/replay_gate.py` 回放门禁→缓存求解→多 seed 并行确认→写阵回读→再次挑战，带仓库外检查点与耗时进度；官方攻略缺可直接新获得精灵时按上一款停下提示用户确认领取）；回放门禁不一致必须停下修模型/关卡/刷新面板，禁止盲打。未用闭环而手工推进时必须立即按回退结果继续：用最新 `aoqi-owned.json` 筛出 `bag=pack` 的可上阵候选池（禁止直接使用含仓库/租赁精灵的全量 `aoqi-own-pool.json` 结果；普通池排除 `summonerId>0` 契约兽，但背包存在合法契约配对时必须用 `--summon-pair 召唤师sid:契约兽sid` 把契约兽补入并求 7 位阵，禁止只出 6 人阵），在仓库外运行 `sim/solve.py --stage-file <校准后关卡>` 求阵；无解则报告“未找到可行解”并停止，有解则运行 `sim/confirm.py` 多 seed 确认，退出码 0 后把 sid 映射为背包实例 id，经 `set-formation` 写入并回读校验后立刻发起下一次 `challenge`；再次失败则重复本流程，直到小关通关；遇到缺模型时不得停止，必须按官方技能原文逐只整段补充建模、补测试并 `scripts/export_modeled.py` 后在流程内重新求解；缺面板同样先补齐/刷新面板，而不是停下等待。只有本地无解/掉线/停服/凭据失效/用户明确打断等硬阻塞才停止。`auto-challenge` 因 `battle-lost` 停止时同样按本流程继续，不得停在候选耗尽；校准后的关卡草稿、日志和账号数据仅写仓库外。
- **当前桌面优先**：用户在 Windows 桌面已打开游戏时，直接用 computer use 接管当前可见主桌面（main）操作该窗口；不得改在虚拟桌面或另开浏览器重新登录操作。切回环境后先确认活动桌面与目标窗口，操作结束及时 handoff。

## 参考文档

- [账号操作与接口](references/account-operations.md)：拥有精灵与账号操作、源兽/星神状态采集、背包整理、`aoqi-api.py` 调用。
- [培养与扫描](references/cultivation-and-scan.md)：培养状态扫描、单只精灵接口培养、帕累托前沿与自动培养参数。
- [模拟器与挑战](references/simulation-and-challenge.md)：精灵建模、引擎/求解器、本地确认门禁、自动挑战闭环。
- [脚本与目录索引](references/scripts-index.md)：全部脚本、数据目录与校验入口的用途速查。

## 推送流程

```bash
git status --short
make check
git add <改动文件>
git commit -m "<简短说明>"
git push origin main
git log --oneline -1
```

- 只 `git add` 本次明确改动的文件，不提交凭据、账号数据、临时结果或本地布阵。
- 推送后确认 `git status --short` 为空并汇报新提交号与校验结果。
