---
name: aoqi-guide
display_name: "奥奇攻略项目工程"
description: 维护和改进《奥奇传说》页游攻略仓库 aoqi-guide 时使用：更新攻略文档与静态站点、归档精灵图鉴、逐只手工建模精灵技能、扩展战斗引擎与求解器、运行本地确认门禁、使用账号扫描缓存，以及按要求校验并推送到 origin/main。遇到“改进/优化项目”“给某只精灵建模”“本地确认能不能打”“推送改动”“扫描拥有精灵”等任务时触发；只收页游内容，不含手游。
---

# 奥奇攻略项目工程

仓库：`shushuzn/aoqi-guide`（工作区父目录下的 `aoqi-guide-repo/`，分支 `main`）。项目包含攻略文档与静态站 `docs/`、H5 账号扫描与图鉴归档 `scripts/`、逐只手工建模的模拟器 `sim/`，以及本 skill。

## 硬约束

- **严格按授权范围改动**：用户只要求核实、解释或区分归属时，只做只读核对并回答；未经用户明确指定，不得擅自修改代码、模型、测试、README，不得执行 `git revert`，不得覆盖工作区已有改动。整改必须严格限定在用户指定范围和文件内，不得扩大范围或顺手改动。
- **文本只写事实性建模信息**：模型 notes、README、提交说明只写可验证的建模事实，禁止写“按当前游戏技能描述更新”这类无信息过程套话、过程自述或多余括注。
- **区分关卡特调与精灵本身技能**：关卡/敌队专属 buff、回合规则、起始气势与近似面板只写 `sim/stages/<stage>.json`，不得写进 `sim/models/<sid>.json`；官方精灵技能与天命技写 `sim/models/<sid>.json`，不得写进 stage。
- **有 diff 必须推送**：任何改动完成并通过 `make check` 后提交并推送 `origin/main`，禁止只做本地 git 提交。
- **不推送具体解法**：公开仓库和线上站点禁止写具体攻略配阵、最优阵、通关解法、求解结论；本地确认用的具体布阵、结果与账号面板不提交，临时文件写到仓库外（如 `/tmp/`）。
- **README 不写数量表述**：`README.md`、`sim/README.md` 等 README 禁止写已建模只数、图鉴总量、攻略条数等统计数字；公式常量与参数阈值除外。
- **凭据不入库**：`.aoqi-login/`、`aoqi-owned.json`、`aoqi-own-pool.json`、`aoqi-own-panels.json` 均被 `.gitignore` 忽略，禁止提交账号凭据或把账号数据（含实际六维面板）写入版本库。
- **只收页游**：剔除手游来源与手游术语；资料与结论不确定时写“以游戏内为准”，不编造。
- **先契约后操作**：任何账号 GUI / computer use 操作前，先把用户点名的目标与入口写成任务契约（如 `/tmp/aoqi-task.json`，不写入仓库），并通过 `scripts/aoqi-op-guard.py check`；契约未通过不得点击。
- **领取精灵前必须刷新拥有状态**：任何领取/进化/兑换精灵的写操作前，必须先用当前登录会话实时读取背包 + 仓库精灵并刷新 `aoqi-owned.json`；禁止凭过期拥有缓存直接领取或确认方案。`scripts/aoqi-claim-apply.py --apply` 与 `scripts/aoqi-activity.py` 的 `--select-*` / `--qjfk-*` / `reback-task --apply` 已内置刷新门禁（`scripts/aoqi-preclaim-refresh.py`），刷新失败立即中止且不发送写请求；结果 JSON 的 `ownedRefresh` 记录 `scannedAt / petCount / added / removed`。选精灵方案前也应先刷新拥有列表，旧缓存只作参考。
- **回归兑换区分“开启进化”与“直接获得”**：回归兑换商店商品必须按官方元数据区分 `PetOpen`（开启进化：兑换后仍须拥有前置形态并进入进化面板，不是直接领取）、`PetGain`（兑换后直接获得）和 `Choice`（任选，需展开选项）。`scripts/aoqi-activity.py` 预览会为每个可兑换项输出 `exchangeType / exchangeTypeLabel / raceId / prereqRaceId / prereqName / prereqOwned / obtainableNow / blockedReason`（任选在 `options` 内逐项标注）；拥有缓存缺失、类型未知或任选元数据缺失时 `obtainableNow` 为 `null`，**禁止**把它说成可领取或推荐。给用户推荐兑换前必须重新只读预览并刷新拥有缓存，只把 `obtainableNow == true` 的项纳入方案；`PetOpen` 方案必须写明“需已拥有前置并去进化面板完成进化”。可用 `scripts/aoqi-reback-exchange-plan.py --preview ../aoqi-activity-reback-task-preview.json --owned ../aoqi-owned.json --out ../aoqi-reback-exchange-plan.json` 生成只读可行组合（自动排除阻断/未知项，不发送游戏写请求）；具体兑换仍必须由用户明确确认后按 `kind: select` 门禁执行，禁止自动兑换。
- **回归兑换写操作统一走 `scripts/aoqi-reback-exchange-apply.py`**：默认只读预览；`--apply` 必须同时提供已批准的 `kind:select` 契约 `--task`、用户确认原话 `--user-said` 和明确商品 `--items <index,...>`。脚本写前先刷新 `aoqi-owned.json`（失败即中止），只支持 `PetOpen`（兑换后必须用已拥有前置发送 `1022_1` 进化）与 `PetGain`（直接获得），不支持 `Choice` 任选；会阻断已兑换/次数用尽/余额不足/目标已拥有/缺前置/前置在仓库但背包已满；每笔写请求前调用 `aoqi-op-guard.py step`（surface 写具体精灵名），逐只发送、失败即停不重试，并回读兑换商店与背包/仓库校验。禁止用临时脚本或手动接口绕过此包装。
- **经验果库存必须按官方目录查全**：查询或决策经验果库存统一走 `scripts/aoqi-inventory.py`（只读调用 `ActUtil.getMyMaterilaById(4,id)`，默认读取 `scripts/data/experience-fruits.json` 的全部 17 种经验果）；禁止只查单一 `4:177` 或把读取失败/回包缺项当成 0 后宣称「没有经验果」。经验果兑换类计划（如月福利中心 20万经验果）必须汇总全部经验果库存并在 `plan.warnings` 显式提示已有库存。
- **月福利中心商店写操作统一走 `scripts/aoqi-monthly-welfare.py`**：月福利商店是统一商店框架 `serverId=5`（活动 1792），只读 `1008_20260313_es_0`，写入 `1008_20260313_es_1`；支持 `BatchMaterial`（`n` 数量）、`Choice`（`ch` 0 基选项下标）与 `CommonEnhancePrize`（`ch:0 + pi` 背包精灵实例；专属元魂觉醒 type44 另按客户端发送 `x`=可觉醒槽位下标、`y:1`，脚本从 `yuanhunSlotList` 选首个 `exclusiveId>0 && !isActivateExclusive` 槽位并回读该槽位觉醒状态）三类。默认只读预览，`--pick` 逐项指定商品与目标（`9:pet=raceId` / `13:opt=类型:id` / `15:qty=9`）；`--apply` 必须同时提供已批准的 `kind:select` 契约 `--task`、用户确认原话 `--user-said`，写前刷新 `aoqi-owned.json`（失败即中止），逐笔 `aoqi-op-guard.py step`（surface `月福利兑换：<guardChoice>`），逐笔请求前重读商店/余额/目标精灵状态、写后回读限购计数、福利币与目标养成/素材库存，失败即停不重试；结果只写仓库外。商品静态配置在 `scripts/data/monthly-welfare-shop.json`。禁止用临时脚本或手动接口绕过此包装。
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
- **失败即停**：一次操作无响应或出现非预期页面，先读状态确认；两次无效即停止并汇报，不得盲点翻页硬找目标。
- **长任务必须持续可见**：逐梦之途 `auto-challenge` 每完成一小关、领取节点奖励、战斗失败切换候选阵都会向 stderr 输出带耗时的 `[progress +Xs] ...` 进度并写入结果 `progress` 数组；代理执行长任务时必须拆成短批次/按节点边界推进，至少每完成一关或每 2 分钟向用户汇报一次当前节点、关卡、阵容和结果，禁止长时间静默运行。 `auto-challenge` 默认单批次最多 120 秒（`--max-duration-sec`），到点必须在关卡/战斗边界停下并汇报，禁止一次跑十分钟无进展；需要继续时再开下一短批次。
- **当前桌面优先**：用户在 Windows 桌面已打开游戏时，直接用 computer use 接管当前可见主桌面（main）操作该窗口；不得改在虚拟桌面或另开浏览器重新登录操作。切回环境后先确认活动桌面与目标窗口，操作结束及时 handoff。

## 目录速查

| 路径 | 用途 |
| --- | --- |
| `guides/` | Markdown 攻略：新手、精灵与养成、PVE、PVP |
| `docs/` | GitHub Pages 静态站与生成数据（`docs/data/`） |
| `scripts/archive_spirits.py`、`scripts/archive_avatars.py` | 图鉴存档与头像指纹的抓取/构建脚本 |
| `scripts/aoqi-scan.py` | 按需扫描账号：`--need owned,pool,panels,cards` 只刷新指定域，`--panel-sids` 定点补抓面板，`--refresh-panels` 全量补抓；默认写仓库外缓存目录 |
| `scripts/aoqi-refresh.py` | 按需刷新规划器：检查所选缓存域新鲜度（支持面板目标 sid），只刷新缺失/过期域，并生成最小扫描命令 |
| `scripts/aoqi-preclaim-refresh.py` | 领取精灵前的拥有精灵刷新门禁：用当前会话只读读取背包 + 仓库并只刷新 `aoqi-owned.json` 的身份字段（保留旧面板/昵称卡，候选池仅变更时重写）；快照为空/有错/写失败即拒绝领取，输出 `ownedRefresh` 摘要（`scannedAt / petCount / added / removed`） |
| `scripts/aoqi-source-scan.py` | 只读采集灵初 / 神运两个时代的源兽神觉状态（默认跳过旧时代仓库精灵），生成仓库外的 `aoqi-source-state.json` |
| `scripts/aoqi-source-pareto.py` | 基于账号实际源兽阶数与候选池，计算神源兽任选的多目标帕累托前沿与推荐 |
| `scripts/aoqi-stargod-scan.py` | 只读采集灵初 / 神运两个时代的星神槽位、官方推荐红星与背包库存，生成仓库外的 `aoqi-stargod-state.json` |
| `scripts/aoqi-sim-profile.py` | 从培养/星神快照导出模拟器输入 `panels.json`、`stargods.json`、`astrolabe.json`、`yuanhun.json`、`effects.json`（仓库外） |
| `scripts/aoqi-stargod-pareto.py` | 基于账号实际星神槽位、推荐缺口与库存，计算红色星神任选的多目标帕累托前沿与推荐 |
| `scripts/aoqi-pet-organize.py` | 按时代整理精灵背包与仓库：默认只读预览计划，显式 `--apply` 才把非目标时代放回仓库并取回目标时代精灵 |
| `scripts/aoqi-cultivation-scan.py` | 一次只读接口调用采集目标时代精灵的完整培养状态（天赋 / 星神 / 星轮 / 源兽 / 元魂 / 专精 / 装备 / 六维） |
| `scripts/aoqi-cultivate-pareto.py` | 基于账号实际培养状态计算精灵培养的帕累托前沿与下一步只读预览命令；默认按官方进化链保留每条链的已拥有最终形态（排除进化前位，保留无灵初版本的精灵与并行分支） |
| `scripts/aoqi-cultivate-pareto-auto.py` | 按帕累托前沿自动逐项培养精灵（金币天赋需显式设置目标值），材料不足或培养完毕即停（默认只读，显式 `--apply` 写入；`--rounds 0` 复用同一登录会话连续轮转，跨轮缓存持久阻断；`--pet-ids` 只培养指定实例；默认 `--max-actions 20` 短批次；每个动作向 stderr 输出带耗时进度并原子写检查点，SIGINT/SIGTERM 在当前动作后停止并保存部分结果） |
| `scripts/aoqi-cultivate.py` | 用接口培养单只精灵（经验池升级 / 经验果转经验池 / 金币天赋培养 / 天赋双星星能分配与重组 / 星神槽升级 / 星神穿戴 / 星轮点亮 / 星轮闪耀 / 星轮突破 / 源兽神觉升星升阶 / 元魂升级觉醒 / 专精选择升级 / 装备源兽装配升星）：默认只读预览，显式 `--apply` 写入并回读校验 |
| `scripts/aoqi-api.py` | 游戏 H5 接口统一包装：离线查接口目录、经 CDP 实时调用方法 / 读属性、等待事件或回调；目录在 `docs/data/aqlib-api.json` |
| `scripts/aoqi-challenge.py` | 自动挑战最小闭环：`preview` 只读预览计划，`apply` 需计划指纹与用户确认原话，只发送一次、不循环、不自动重试，结果写仓库外 |
| `scripts/aoqi-challenge-candidates.py` | 只读可获取精灵收益排序：结合账号拥有/图鉴字典获得方式 birth/send/图鉴属性与本地关卡建模，按 `direct_challenge` 直接挑战、`evolution_challenge` 挑战进化、`event_evolution` 活动进化、`direct_claim` 直接领取/参与领取分类筛出未拥有候选，输出 `priorityScore`、`acquisitionType`、`canLocalConfirm`、`entry` 等；支持 `--claims-only` / `--evolutions-only` / `--acquisition-types`（仓库外 JSON；不验证活动在线状态、不发请求） |
| `scripts/aoqi-claim-check.py` | 只读核验 `direct_claim` 候选真实领取状态：按入口内置活动 getInfo / 荣誉勋章只读协议探针，输出 `claimable / not_ready / already_obtained / unsupported / error` 与证据；结合 `docs/data/pet-evo-config.json` 与账号拥有缓存输出前置形态、是否拥有、可放入进化继承还是只能直接领取1只1级（神运全继承/非神运部分继承）；支持 `--raw-probes` 离线回放、`--pet-evo-config`、`--owned`，不领取、不抽字、不购买、写入仓库外 |
| `scripts/aoqi-pet-evo.py` | 精灵进化接口包装（XT `1022_1` `{ci,pi,ri,evi,ch}`）：默认只读预览，读官方 `docs/data/pet-evo-config.json` 校验 `requiredRaces / cmdEvoId`（`evi` 默认官方值），前置精灵在仓库时自动 `sendPet2Package` 取回背包；显式 `--apply --user-said` 才写入，写前用 `aoqi-preclaim-refresh.py` 实时刷新拥有缓存，写后重读背包+仓库校验；输出仓库外 JSON 并带 `timings` |
| `scripts/aoqi-pet-move.py` | 精灵仓库取回背包包装（`PetDataService.sendPet2Package(pi, 0)`）：默认只读预览，核对实例当前位置；显式 `--apply --user-said` 才发送并等待 `PACK_SEQUENCE_UPDATE`，写前检查背包容量，满包时不发送请求并提示先手动放回一只精灵，写后回读背包/仓库校验；供进化后或羁绊激活前把仓库精灵放回背包，结果写仓库外 JSON |
| `scripts/aoqi-claim-apply.py` | 活动精灵领取/进化接口包装（XT `1022_1`，`{ci,pi,ri,evi,ch}`）：默认只读预览，显式 `--apply --activities <逗号分隔> --user-said <用户原话>` 才发送；`--mode auto` 优先把已拥有的前置形态放入进化（仓库中的前置先 `sendPet2Package` 取回背包），否则直接领取1级；不耗钻石、逐只发送、失败即停不重试，发送后回读活动状态与背包/仓库校验；结果写仓库外 |
| `scripts/fetch_h5_evo_config.py` | 从官方 H5 静态配置 `config/pet/petevoconfig.json` 与 `petdictionarydata.json.aqz` 生成 `docs/data/pet-evo-config.json`（归档 evoType 2/3 的前置形态 raceId/名称、`cmdEvoId`（作 `1022_1` 的 `evi`）与“仅进化/新获得或进化”类型），支持 `--config` / `--dictionary` 离线重建 |
| `scripts/aoqi-activity.py` | 活动奖励接口包装：只读预览 / 显式 `--apply --activities` 领取固定奖励（五日目标、关注Bilibili、回归签到固定项、回归收集奖励、回归每日任务与兑换商店 `reback-task`（含可兑换精灵预览，并标注 `exchangeType / prereqOwned / obtainableNow` 区分开启进化与直接获得）、年费团队送豪礼 `qjfk` 预览与已开启档位校验）；年费福利中心 `yp-draw`（抽年费）、`yp-forge`（试炼熔炉）、`yp-preorder`（年费预约）只读预览状态/进度；回归签到「指定精灵神运极品」与 `qjfk` Strengthen 档位可凭已批准 `kind:select` 契约按 `--select-*` / `--qjfk-*` 领取并回读校验，其它任选仅标记 `needsSelect`，结果写仓库外 |
| `scripts/aoqi-reback-exchange-plan.py` | 回归兑换商店只读可行组合规划：读取 `aoqi-activity.py` 预览与拥有精灵缓存，按 `exchangeType / prereqOwned / obtainableNow` 只保留可直接获得或已拥有进化前置的商品，任选展开具体选项，明确列出阻断/未知项并拒绝推荐；按回归精灵币预算输出可行组合与战力参考，不发送游戏写请求、不自动兑换，结果写仓库外 |
| `scripts/aoqi-reback-exchange-apply.py` | 回归兑换商店兑换+进化接口包装：默认只读预览；`--apply --task <已批准kind:select契约> --user-said <原话> --items <index,...>` 才发送 `1008_20260313_es_1` 兑换与 `1022_1` 进化；写前刷新拥有缓存；只支持 PetOpen/PetGain，不支持 Choice；逐只发送、失败即停不重试，回读兑换商店/背包/仓库校验，结果写仓库外 |
| `scripts/aoqi-inventory.py` | 只读查询账号材料库存：按官方经验果目录一次读全全部 17 种经验果，或 `--item type:id` 指定条目；读取失败/缺项显式报错，结果写仓库外 |
| `scripts/aoqi-monthly-welfare.py` | 月福利中心商店（统一商店框架 serverId=5）接口包装：只读预览 / `--apply` 兑换三类商品（BatchMaterial / Choice / CommonEnhancePrize）；写前刷新拥有缓存、逐笔 `kind:select` 门禁、请求前重读状态、写后回读限购/福利币/目标养成或库存，失败即停不重试，结果写仓库外 |
| `scripts/aoqi-newbietraining.py` | 主线「逐梦之途」活动 `newbietraining`（ACT_ID 5545）接口包装：`1034_2_*` 全量命令；默认只读预览 `--op info` / `--op claimable` / `--op auto-challenge`；`--op claim-tasks` 默认只读列出已完成未领取固定任务奖励，`--apply --user-said` 才批量调用 `1034_2_21`；`--op auto-challenge` 按 `scripts/data/newbietraining-stages.json` 地图/节点顺序推进，优先 `quick-pass`，`-8/-9` 时按关卡类型回退 `challenge`/`challenge-boss`，助力关（`levelType=3`）快速通过失败后走 `try-use-pass`（`1034_2_7`，payload 合并当前阵型 `toServerObj()`），开宝箱并领取带奖励节点的 `pass-reward`；`--max-nodes N` 限制单次最多处理的未通关节点数（按节点边界退出，结果含 `batchLimitReached`），用于短批次推进；可选 `--lineup-file` 读取离线阵容候选，首次战斗前写入候选 0、战斗失败自动切换下一候选重试同一小关（`--max-lineup-tries` 限制次数）；相邻实战由 `--battle-interval-ms`（默认 6000）节流，回包无 `br`（未结算/挑战过频）时不轮换阵容，同阵最多重试 `--battle-retry-limit`（默认 3）次；战斗回包同时带 `br` 时按 `br.win` 识别胜负（0 胜 / 1 负），`r=-6`/`$` 不覆盖战斗结果；`--op set-formation --ps <9槽阵型> [--hero-skill N] [--psychics-skill N] [--affix 0..9]` 默认只读预览阵型写入、`--apply --user-said` 才写入指定阵型/英雄技/通灵战术技/阵法属性并回读校验；`auto-challenge --lineup-file` 也支持 `--hero-skill` / `--psychics-skill` / `--affix`，每次换候选阵都显式带上这些配置并在步骤中记录回读值，避免换阵时把英雄技或阵法属性静默清空；写前读状态、写后回读 `1034_2_0`，结果写仓库外 |
| `scripts/aoqi-newbietraining-lineup.py` | 逐梦之途离线阵容候选算法（纯只读、不连接游戏）：读取仓库外 `aoqi-owned.json` 与可选敌队 JSON（`--enemy-team`），按战力与属性克制收益/被克制风险打分，生成九槽位 `ps` 候选（均衡/纯战力/克制优先、敌方主属性克制锁、替补变体）；`--summon-pair 召唤师实例id:召唤兽实例id` 启用 7 人阵（召唤师 2 号位、召唤兽 3 号位，槽位 4/7 留 0；缺一或与排除冲突直接报错，不允许召唤兽单独上阵）；`--exclude-ids` 可排除不能单独上阵的实例；`--include-ids` 强制低战力机制精灵进入候选，`--require-attr 神暗:4`（可逗号分隔多项）约束上阵属性人数下限，缺失/冲突/不可满足直接报错；输出为启发式候选排序，不保证必胜，结果默认写仓库外 `aoqi-newbietraining-lineup.json`，可交给 `aoqi-newbietraining.py --lineup-file` |
| `scripts/aoqi-relation.py` | 精灵羁绊/团队（`RelationService` / `RelationClient`，XT `2_43_1..4`）接口包装：`--op info` 默认只读读取团队点数、阶段、成员激活与战力验证状态并列出背包匹配精灵；`--op activate` / `verify-zdl` 默认只读预览，显式 `--apply --user-said` 才发 `2_43_2 {pids}` / `2_43_3 {pids}`，写前检查成员在背包、已激活/战力门槛，写后重读 `2_43_1` 回读校验；`--op claim-phase --phase N` 领阶段奖励（仅阶段 4 起有奖励，`2_43_4 {ti,index}`），默认只读预览；`--team-id 70` 为「[灵初]伟大航路团队」；无头启动 `settle_sec=0` 并在页内等待服务就绪、`--team-id` 命中即停止扫描，输出含 `timings`；结果只写仓库外，失败即停 |
| `scripts/aoqi-gui.py` | 本地可视化服务（H5 操作固定流程） |
| `scripts/aoqi-op-guard.py` | 账号操作任务契约、养成状态核验与方案确认门禁（GUI 操作前必须调用） |
| `scripts/check_repo_hygiene.py` | 仓库卫生与项目管理门禁：禁止跟踪账号凭据/本地缓存/运行结果文件，检查冲突标记、必需文档、脚本索引、CI 与 `.gitignore`；已纳入 `make check` |
| `scripts/export_modeled.py` | 从 `sim/models/` 导出已建模 id 列表 `docs/data/modeled-sids.json` |
| `sim/engine.py` | 固定种子概率战斗引擎与技能 op 集合 |
| `sim/models/<sid>.json` | 每只精灵一份独立模型文件 |
| `sim/stages/<stage>.json` | 关卡敌阵、规则、面板、模式（不含我方布阵或结论） |
| `sim/solve.py` | 布阵爬山求解器，支持外部候选池、实际面板、星神槽位、星轨闪耀与初始 flag；`--stargod-search` / `--astrolabe-search` 可分别搜索星神槽位与星轨闪耀选择（均默认关闭，同时开启自动走交替联合搜索），`--battle-seeds` 可做最终候选多 seed 复评 |
| `sim/stargod.py` | 星神模拟口径：己方属性已含在实际面板，按官方等级表接入开局气势与概率属性；星神副本池/重分配校验与审计 |
| `sim/official_build.py` | 敌方官方推荐配置：按官方 `rec.星神推荐` 拉满星神，并按官方配置满配假设拉满星轨/元魂，输出审计 |
| `sim/loadout.py` | 星轨（天迹星轮）与元魂等阶配置输出；星轨候选空间、方案替换 effects、合法性与审计 |
| `sim/confirm.py` | 多关本地确认门禁与结构化判定 |
| `tests/test_aoqi_*.py` | 账号 / 接口 / 整理脚本的离线回归测试（与实现脚本分离） |
| `tests/test_sim.py` | 模拟器与求解器回归测试；`make check` 统一校验入口 |

## 精灵建模

1. 一只精灵一份 `sim/models/<sid>.json`，完整读该精灵整段技能原文后手工翻译，禁止自动翻译或只正则抽取片段；不要拆分文件偷工减料。
2. 模型包含 `stats`、`normal`、`super`、`triggers`、`skills` 原文与 `notes`。`notes` 明确写已建模与未建模项（未建模不能默默省略）。
3. 敌方模型同样按关卡原文逐项校准；关卡专属玩法通过 `modes`、`own_flags`/`enemy_flags`、`enemy_panel` 表达，不在引擎里写死某一关阵容。关卡设置 `"enemy_stargod_mode": "official_max"` 时按官方推荐拉满敌方养成：星神按官方 `rec.星神推荐` 满级，星轨按核心+4连结+专属匹配+两条职业默认星运，元魂按职业取最高两个职业魂等阶（官方图鉴没有逐只推荐的系统按官方配置满配假设并写入审计）；已采集的 `enemy_panel` 字段不重复叠，未采集攻防按三系统属性率与元魂固定六维补齐，`enemy_stargod` 可按 sid 覆盖，采用配置与未建模项在 `enemy_build` 审计。
4. 新增或修改模型后执行：
   ```bash
   python3 scripts/export_modeled.py
   make check
   ```
5. 本地确认必须使用真实关卡完整敌阵、规则与双方模型；禁止用单只测试敌阵冒充确认。

## 拥有精灵与账号操作

- 判断账号拥有哪些精灵：只用现成 `scripts/aoqi-scan.py` 及其缓存 `aoqi-owned.json` / `aoqi-own-pool.json` / `aoqi-own-panels.json`，**不要手动翻背包逐只查看**。
- 新增模型后不需要重新登录账号，刷新候选池与实际面板用：
  ```bash
  python3 scripts/aoqi-scan.py --regen-pool
  ```
- `aoqi-scan.py` 按需刷新，默认 `--need owned,pool`：只读背包 + 仓库列表并更新拥有清单/候选池（约 15 秒），跳过仓库逐只 `viewSinglePet` 详情补抓；未请求的 `cards` / `panels` 保持旧缓存，不再被空结果覆盖。
- 需要昵称卡用 `python3 scripts/aoqi-scan.py --need cards`；需要面板时先用 `python3 scripts/aoqi-scan.py --need panels`（背包面板 + 复用旧仓库面板，合并写入 `aoqi-own-panels.json`），只有养成/换装后确认某几只精灵面板才用 `python3 scripts/aoqi-scan.py --need panels --panel-sids 321581,322228` 定点补抓（只对命中的仓库精灵逐只 `viewSinglePet`）；`--refresh-panels` 才是全量补抓（耗时数分钟，非必要不用）。
- 不确定该刷新什么时用 `python3 scripts/aoqi-refresh.py --need owned,pool,panels --panel-sids 321581 --check` 先检查新鲜度；去掉 `--check` 只刷新缺失/过期域。离线派生只用 `--regen-pool` / `--regen-panels`（不登录、不清空旧面板/昵称卡）。
- 已有登录页面的浏览器调试端口时可用 `--cdp http://127.0.0.1:9333` 复用会话，避免重新登录顶号。领取/选精灵前的刷新用 `scripts/aoqi-preclaim-refresh.py`：只刷新拥有身份字段，保留旧面板与昵称卡，候选池仅内容变化时重写。
- 账号养成（升级、星神、星轮等）只做用户点名的项目，不碰年费福利或其它活动；优先走游戏接口完成（已实测经验池升级 `PetExpPoolService.levelUp`），不再强制走可视化；账号写接口必须先有用户明确指令，结果写仓库外并回读验证。
- **账号操作门禁（点击前必做）**：任何账号 GUI 操作前，把用户原话要点写成任务契约 `/tmp/aoqi-task.json`（仓库外），先通过门禁：
  ```json
  {
    "request": "用户点名要做的具体操作",
    "kind": "evolve | challenge | nurture | claim | select",
    "targets": ["用户点名的精灵或项目"],
    "entry": ["点名的入口路径"],
    "user_named_pages": ["用户明确说出的活动页，可空"],
    "subpages": ["仅 select 使用：弹窗等实际子页面标题，可空"]
  }
  ```
  ```bash
  python3 scripts/aoqi-op-guard.py check --task /tmp/aoqi-task.json
  python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json --surface "精灵图鉴"
  ```
  - `evolve` / `challenge`：`entry` 必须严格是 `["精灵图鉴", "获得方式", "挑战"]`，**不找其它活动入口**；即使截图/提示写着“请前往活动页领取”，也不得在主页翻点活动图标；按图鉴“获得方式”走不通就停下问用户。
  - `nurture`：只做用户点名的养成项；`entry` 不得含年费福利或其它活动。
  - `claim`：`entry` 必须是用户明确点名的具体页面（并写入 `user_named_pages`）；截图只写“活动页”这种泛称时，先停下问具体入口，不得自行找。
  - `select`：任选/自选奖励必须用该类型，不能用 `nurture` / `claim` 绕过；`entry` 与 `user_named_pages` 必须是用户点名的具体页面，弹窗标题写进 `subpages`（只用页面实际标题，不得写泛称、不得写未授权活动快捷入口）。契约还必须包含账号实际状态核验与待确认方案：
    ```json
    {
      "state_check": {
        "verified": true,
        "source": "游戏内精灵实际面板",
        "fields": ["源兽等级", "源兽阶数", "已装备源兽", "槽位缺口"]
      },
      "proposal": {
        "status": "pending",
        "choices": [
          {"slot": "任选奖励槽位", "choice": "候选名称", "basis": "账号实际状态依据"}
        ],
        "user_confirmation": ""
      }
    }
    ```
    - 先只查看候选页面（`step --surface "页面标题"`），不得点击选TA/确定/确认领取；核对完账号实际养成状态后才能记录方案。`state_check.verified` 未为 `true`、`source` 为空或 `fields` 只写“已查/状态”之类会被拦截。
    - 记录待确认方案：
      ```bash
      python3 scripts/aoqi-op-guard.py propose --task /tmp/aoqi-task.json \
          --slot "任选奖励槽位" --choice "候选名称" --basis "账号实际状态依据"
      ```
    - 方案必须先发给用户；只有收到用户明确确认的原话后，才能执行：
      ```bash
      python3 scripts/aoqi-op-guard.py approve --task /tmp/aoqi-task.json \
          --user-said "用户确认原话"
      python3 scripts/aoqi-op-guard.py step --task /tmp/aoqi-task.json \
          --surface "选TA：候选名称"
      ```
    - `step` 对 `选TA / 确定 / 确认领取 / 兑换 / 提交` 会做最终点击门禁：方案仍为 `pending`、缺少 `user_confirmation`，或 surface 未写具体选项名、与已确认候选不一致，一律拦截。**禁止先点「选TA」「确定」再补方案。**
    - `aoqi-owned.json` / `aoqi-actual-panels.json` 只覆盖拥有精灵与六维面板，不含源兽/元魂/星神等级；不得把攻略推荐 `rec` 当作账号当前养成状态。`state_check.source` 不得写 `aoqi-owned.json`、`aoqi-actual-panels.json` 或攻略推荐 `rec` 充当实际核验来源（门禁会直接拦截）。候选池只按账号核心精灵与缺口核对必要项，不逐页乱翻；页面选项与账号养成数据只留在本地，不写入仓库。
  - 每次进入新页面或点击新的入口前都要跑 `step`；返回非 `0` 立即停止操作并汇报，不得继续点击或关闭无关页面试错。
  - 走错页面（例如误点其它活动）时立即停止并汇报，不得用乱点关闭/乱翻页掩盖。
- 出现“用户名在其他地方登录 / 连接被断开 / 一股神秘力量将你带出”等掉线提示时，立即停止操作，不自动重登抢号。
- 账号养成完成后汇报战力与消耗；进化/挑战类任务必须从“精灵图鉴 → 获得方式 → 挑战”进入，不找其它活动入口。

## 精灵培养状态统一查询

- 先一次只读采集全量培养快照，再按专项算法取所需字段；避免为源兽、星神、元魂各登录扫描一遍或逐页点界面：
  ```bash
  python3 scripts/aoqi-cultivation-scan.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-cultivation-state.json
  ```
- 导出模拟器 profile 时必须把账号宠物实例 id 按图鉴名/属性映射为模型/图鉴 sid（复用 `aoqi-scan.py` 的匹配规则），不能直接把实例 id 当模型 sid 输出；映射结果写仓库外，未匹配记入 `meta.json.sidMapping.unmapped`。
- 背包精灵由 `PetDataService.getMyPets` 返回的 `petBuild` 与各子系统字段一次取全：等级、六维、天赋、星神槽位、星轮、源兽、元魂、专精、装备；仓库列表只读一次，仅当目标时代精灵在仓库时才逐只 `viewSinglePet` 并节流。
- 读取星神槽位等可能含空槽的对象时只取安全字段并逐字段容错，不能让单个槽位 getter 异常中断整批采集；结果只写仓库外，禁止提交账号培养数据。

## 精灵接口培养（单只）

- 用户点名培养某只精灵时，使用 `scripts/aoqi-cultivate.py`，先只读预览，再在用户明确指令下才加 `--apply`：
  ```bash
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op levelup --type one \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --talent-action star-exchange \
      --talent-from-property 0 --talent-to-property 1 --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --talent-action star-recombine \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-action equip --stargod-define-id <星神defineId> \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-mode step \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel --starwheel-action twinkle --starwheel-twinkle-chains 1,2 \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel --starwheel-action breakthrough \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op starwheel \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op source --source-part star --source-mode step \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op badge --slot 0 --badge-action upgrade \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op proficient --proficient-action select --proficient-id 1 \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op proficient --proficient-action upgrade --proficient-mode normal \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-define-id 1 \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action breakthrough \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action absorb --equipment-materials 1:1,7:1 \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action levelup \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op levelup --type one --apply \
      --cdp http://127.0.0.1:9333
  # 经验果转经验池（无需 --pet；默认只读预览，省略 --exp-need 时转换全部可用经验果）
  python3 scripts/aoqi-cultivate.py --op exp-convert --exp-need 2361903 \
      --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-cultivate.py --op exp-convert --exp-need 2361903 --apply \
      --cdp http://127.0.0.1:9333
  # 升级时经验池不足自动转换经验果补足（默认关闭，需显式传 --auto-convert-exp）
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op levelup --type max --auto-convert-exp --apply \
      --cdp http://127.0.0.1:9333
  ```
- `--op levelup`：`--type` 支持 `one` / `ten` / `max`；走 `PetExpPoolService.getInfo`（等待回调）→ `getMyExp` → `PetDataService.getPetExpByRaceIdAndLevel` 计算消耗 → `PetExpPoolService.levelUp` → 回读 `getMyPets` 与经验池余额。带 `--auto-convert-exp` 时，若经验池不足，先按经验果目录（含 `switchExp` 单颗经验值）生成转换计划并转经验池，再执行升级；默认不自动转换。
- `--op exp-convert`：无需 `--pet`；只读读取全部经验果库存与经验池余额，按 `switchExp` 从大到小贪心选择整颗经验果凑够 `--exp-need` 目标经验（省略时转换全部可用经验果）；显式 `--apply` 才调用 `PetExpPoolService.switchExp`（协议 `2_45_1`，`{cv:"id:count#..."}`），写入后回读经验池增量与各经验果库存扣减，任何不一致或读取失败都阻断并报错。`aoqi-cultivate-pareto-auto.py` 的 `levelup` 已启用自动转换。
- `--op talent`：默认金币天赋培养，走 `PJXExtension` 的 `2_1_15_0` 读今日次数、`2_1_14 {id}` 写入；每次写入前检查满天赋、今日次数与金币余额，服务端 `r=2/3`（今日已疲惫）或 `r=35` 只汇报一次不重试；写入后回读天赋战力、金币余额与今日次数。**金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币；自动培养脚本只有在显式设置目标天赋值（`--talent-target`）且当前天赋值低于目标时才执行金币培养，达到目标后立即停止，未设目标不执行；仅在用户明确点名时单次执行，不得无目标循环追练。**`--talent-action star-exchange` 走 `2_1_27 {pi,ud:true,dp:"来源属性#目标属性"}`，读取 `petBuild.pro_gifted.starsSequence`（12 项星能序列，索引即属性编号），要求来源属性星数 ≥2、目标属性未满 6 星且来源≠目标，按 `ASSIGN_STAR_ENERGY_DIAMOND` 检查钻石余额（MoneyService 2），写入后回读 `starsSequence` 来源 -1、目标 +1 与钻石扣减；`--talent-action star-recombine` 走 `2_1_27 {pi,ud:false}`，检查金币余额（1000），写入后回读星能序列与金币扣减，不按固定序列变化断言。
- `--op stargod`：星神槽升级，`--slot 0-7` + `--stargod-mode step|max`，走 `2_4_2 {pi,slotId,type}`（type=1 升一级 / 2 升满）；只允许已解锁槽位，成本按 `SLOTS_UPGRADE_COST` 累加、消耗 `微灵星元`（item 90）；服务端拒绝不重试，写入后回读槽等级、星神战力与道具余额。`--stargod-action equip|unload` 走 `2_4_E {pi,si,sl}` / `2_4_F {pi,sl}`，穿戴必填 `--stargod-define-id`；校验槽位解锁、库存、`starGodUniquePack`、万变格与 `changeable` 匹配、同类型重复、不可降到低品质及职业限制，万变星神格不可卸下；写入后回读槽位定义、星神/旧星神库存与战力。
- `--op starwheel`：星轮点亮，`--chain <链编号>` 可选（默认第一条仍有未点亮星迹的链），走 `2_42_1 {pi,i}`；从 `petAstrolabeStr`（`|` 分链、`#` 分链内星迹）定位下一条未点亮星迹，经 `AstrolabeService.getTraceDefine` 读取增益与 `lightUpCostMaterials`，检查金豆（MoneyService 33）与聚星石/聚星精华（ItemService）等材料余额；服务端拒绝不重试，写入后回读点亮数、战力与材料余额。`--starwheel-action twinkle` 走 `2_42_2 {pi,pos}`，`--starwheel-twinkle-chains` 指定链编号，校验每链资深星迹已点亮、数量不超过闪耀上限且不重复设置；`--starwheel-action breakthrough` 走 `2_42_5 {pi}`，要求 `isCanAstrolabeBreakthrough`、未突破、所有非专属星迹已点亮，并按 `astrolabeBreakCosts` 检查突破材料；写入后回读闪耀链 / 突破状态、战力与材料扣减。
- `--op source`：源兽神觉升级，`--source-part star|stage` + `--source-mode step|max`；升星走 `2_44_1 {petId,type,toLevel}`（type=0 单级 / 1 升满），升阶走 `2_44_2 {petId,type,sourceIds,toLevel}`（目标未满时 type=2 指定 toLevel，目标为满阶时 type=1、toLevel=0）；按 `SacredEquipmentService.getStarUpgradeMaterial(planId,level)` / `getStageUpgradeMaterial(defineId,planId,level)` 汇总消耗，普通材料查 ItemService / MoneyService 余额，`24:*` 源兽材料在页面内过滤 `Equipment4PetService.getAllEquipmentArr()` 库存（避开接口桥接 500 条截断）并按等级、id 升序选 `sourceIds`；服务端拒绝不重试，写入后回读星级/阶数、战力与材料库存扣减。
- `--op badge`：元魂养成，`--slot <元魂槽编号>` + `--badge-action upgrade|activate`；升级走 `2_40_1 {x,y:0,pi}`（每次一级），觉醒走 `2_40_2 {x,y:1,pi}`；从 `petBadge.slots` 读取职业与觉醒状态，经 `PetBadgeService.getBadgeJobDefine(jobId)` / `getBadgeExclusiveDefine(exclusiveId)` 读取下一级 `materialStrToUpgrade` 或觉醒 `materialStrToActivate`，检查金币（MoneyService 1）/ 经验元魂（ItemService 1384）等余额；无觉醒效果、已觉醒或满级直接阻断；服务端拒绝不重试，写入后回读元魂等级、觉醒状态、战力与材料扣减。
- `--op proficient`：专精选择 / 升级，`--proficient-action select|upgrade`；选择走 `2_1_U {pi,npi,ut}`，只允许精灵种族 `suitProficient` 列表内编号，切换时 `--proficient-keep-level` 置 `ut=true` 并按 `Cost_Keep` 检查潜能果（item 1098）；升级走 `2_1_V {pi,sf}`，按当前等级从页面同源配置 `config/proficient/proficientinfo.json` 的 `upgrade` / `steady` 消耗组读取潜能果与金币消耗（`--proficient-mode normal|steady` 对应 `sf`）；未选择、未配置可选专精、已满级、材料不足直接阻断；升级结果可能升降或不变，写入后回读专精编号、等级、专精战力与材料扣减。
- `--op equipment`：装备（源兽）装配 / 吸收经验 / 突破 / 升星，`--equipment-action equip|absorb|breakthrough|levelup`；装配走 `2_32_2 {pi,sti,dpi,lvl}`，`--equipment-define-id` 必填，`--equipment-level` 省略时选仓库中该源兽的最高星级，校验 `canEquip` / 专属适配与仓库库存，同种源兽不能替换为不高于当前星级，替换按 `E4P_ReplaceConfig` 检查金豆（MoneyService 33，材料键 `8:33`）；吸收经验走 `2_32_7 {pi,sti,eps}`，`--equipment-materials` 必填（逗号分隔 `defineId:level,...`，`eps` 为对应字符串数组），读取 `config/equipment4pet/e4p_provideexpinfos.json` 按 provideType 计算可提供经验，校验仓库库存、`canAbsorbed` 与待吸收源兽星级不高于当前装备星级，允许部分吸收并预览剩余经验；突破走 `2_32_10 {pi,si,oks:false}`，检查当前装备 `canBreakThrough(pet)` 与目标 `idAfterBreak`，按 `breakCostStoneNum` 检查突破石（ItemService 1350，材料键 `4:1350`）消耗；升星走 `2_32_3 {pi,sti}`，读取页面同源配置 `config/equipment4pet/e4p_needexpinfos.json`，要求当前经验达到下一星门槛并按配置检查金豆消耗；槽位非法、不可装备、仓库缺少、空槽、未满经验、满星、不满足突破条件、材料不足、已满经验仍吸收直接阻断；服务端拒绝不重试，写入后回读槽位装备定义、星级经验、仓库库存与材料扣减。
- 默认不带 `--apply` 不会调用写接口。满级、经验池/金币/材料/同名源兽/元魂材料不足/无觉醒效果或已觉醒/专精未选择或不在可选列表/潜能果不足/装备槽位非法或不可装备/仓库缺少目标源兽/经验未满/满星/金豆不足、服务未就绪或写入后回读不一致都会返回非 0；结果只写仓库外（默认 `../aoqi-cultivate.json`）。

## 精灵培养帕累托前沿

- 用户要求按帕累托优先培养精灵时，先用 `aoqi-cultivation-scan.py` 只读采集最新两个时代的实际培养状态，再交给 `aoqi-cultivate-pareto.py` 计算非支配前沿：
  ```bash
  python3 scripts/aoqi-cultivation-scan.py --headless --chromium /usr/local/bin/chromium \
      --out ../aoqi-cultivation-state.json
  python3 scripts/aoqi-cultivate-pareto.py --state ../aoqi-cultivation-state.json \
      --out ../aoqi-cultivate-pareto.json
  ```
- 目标向量最大化当前战力、`powerBreakdown` 各子系统剩余战力缺口总和、星轮未点亮星迹 + 源兽神觉剩余阶数 + 未觉醒元魂专属数；先求帕累托前沿，再按当前战力优先做 tie-break。按精灵名 `[时代]` 前缀识别时代，输出各时代统计 `eraSummary`（含 `eligibleCount / excludedCount / excludedByReason`）与同名跨时代选择 `crossEraSameBase`。默认 `--era-priority latest` 按官方进化链过滤：读取 `docs/data/pet-evo-config.json` 的 `requiredRaces` 并结合 `spirits-h5.json` 的 `evoPath` 建立进化关系，账号已拥有进化后代则排除前位（`evolutionPredecessor`）；没有灵初版本的精灵保留其最高已有时代形态，不同并行进化分支都保留；同 `raceId` 重复实例默认 `--instance-policy best` 只留养成度最高的一只（`duplicateInstance`），`--instance-policy all` 可全部保留；缺少官方进化关系的精灵标 `lineageUnknown` 并保留候选、在 `lineageWarnings` 提示；输出 `lineages` 汇总每条进化链的保留形态、前沿与淘汰原因。只有显式 `--era-priority all` 才不做过滤纳入全部记录。培养状态缓存默认有效期 30 分钟（`--max-state-age-minutes`），过期时拒绝计算并提示重跑扫描，只有显式 `--allow-stale` 才放行。输出仅给出每只前沿精灵的只读预览命令，不自动加 `--apply`；写入必须由用户点名方案后执行。用户在明确要求“自动培养直到材料耗尽或培养完毕”后，才可运行 `scripts/aoqi-cultivate-pareto-auto.py --apply`，按前沿顺序逐项调用既有培养接口，涵盖等级、星神槽、星轮点亮/闪耀/突破、源兽神觉升阶、元魂升级/觉醒、专精选择/升级、装备升星/突破；金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币，自动培养需显式设置 `--talent-target` 目标天赋值，当前值达到目标后立即停止，未设目标不执行；单项被条件/材料阻断即停止该项并继续下一项，带动作上限并只写仓库外结果。默认 `--rounds 1` 只跑一轮；需要连续推进时传 `--rounds 0`，脚本复用同一浏览器会话逐轮“实时扫描 → 求前沿 → 培养”，直到某轮没有实际写入（材料耗尽/培养完毕/全部被阻断）或跨轮累计动作达到 `--max-actions`（硬上限 20 轮）。同一会话内会缓存“材料不足/已满级/已觉醒/今日上限”等持久阻断，后续轮次直接跳过重复探测；超时/异常/回读不一致及“星迹未点亮”等可能随本轮其他动作变化的条件不缓存。星神槽优先从培养快照判断已解锁且未满级的槽位，不再逐只实时读取槽位列表。自动流程每轮实时扫描并校验时间戳；默认按短批次执行（`--max-actions` 默认 20），每个动作向 stderr 实时打印耗时/结果并原子写入检查点，收到 SIGINT/SIGTERM 会在当前动作结束后保存部分结果；需要针对任务目标时用 `--pet-ids <实例id,...>` 只培养指定精灵（可包含不在前沿中的目标）。装备只执行升星与突破，不自动吸收仓库源兽或替换装备。账号状态与结果只写仓库外，不入库。

## 源兽神觉状态与帕累托选择

- 神源兽任选先用只读接口采集账号实际状态，禁止用 `aoqi-owned.json`、`aoqi-actual-panels.json` 或攻略推荐 `rec` 代替：
  ```bash
  # 默认复用已登录 H5 页面的 CDP（不重新登录）；只有用户明确允许时才加 --headless
  python3 scripts/aoqi-source-scan.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-source-state.json
  python3 scripts/aoqi-source-pareto.py --state ../aoqi-source-state.json \
      --candidate-count 68 --out ../aoqi-source-pareto.json
  ```
- 扫描默认只查最新两个时代 `[灵初]`、`[神运]`：背包精灵只读 `petSacredEquipment`，仓库先按名字过滤时代，再逐只 `viewSinglePet` 读取详情（相邻请求至少间隔约 1 秒，避免限频）；不要为了“保险”把全部旧时代仓库精灵都请求一遍。
- 升阶规则必须按游戏实际规则算：`1→2`、`2→3`、`3→4`、`5→6`、`6→7` 需要同名神源兽；`4→5` 消耗潜能果 + 神觉水晶，不需要同名源兽；满阶不再提升。同名源兽的收益只算到“可被推进下一阶的精灵”。
- 帕累托目标向量由账号实际状态生成：下一阶即时战力增量、可受益精灵最高当前战力、背包可受益精灵最高战力、可受益精灵数、剩余同名源兽升阶缺口、下一阶是否无需神觉水晶。先求非支配前沿，再按主力战力优先做 tie-break；最终方案仍须按 `kind: select` 写入契约并等用户明确确认后才能点击。
- 候选池按活动实际数量取在线配置顺序（例如活动写 68 种则 `--candidate-count 68`）；候选池与算法只输出到仓库外本地文件，禁止提交账号状态或具体求解结论。

## 红色星神状态与帕累托选择

- 红色星神任选先用只读接口采集账号实际星神状态，禁止用精灵池或攻略推荐表代替账号养成状态：
  ```bash
  # 默认复用已登录 H5 页面的 CDP（不重新登录）；只有用户明确允许时才加 --headless
  python3 scripts/aoqi-stargod-scan.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-stargod-state.json
  python3 scripts/aoqi-stargod-pareto.py --state ../aoqi-stargod-state.json \
      --out ../aoqi-stargod-pareto.json
  ```
- 扫描只读 `PetDataService.getMyPets` / `PetDataService.viewSinglePet` 的星神槽位、`StarGodItemService` 的星神条目 / 类型职业排除 / 背包库存与 `IdealPetService` 的官方推荐红星；仓库先按名字过滤时代，再逐只 `viewSinglePet` 读取详情（相邻请求至少间隔约 1 秒）；空槽与万变槽的 getter 会抛错，必须读取安全字段。
- 装备规则必须按游戏实际规则算：普通红星不能进万变格；已装备同类星神时只能替换同类槽；当前没有该类型时可替换任意低品质普通槽或放入空槽；职业排除与唯一限制同样生效。替换沿用槽位等级，空槽新装按 1 级，星神战力按品质与等级表结算。
- 帕累托目标向量由账号实际槽位与官方推荐缺口生成：可受益精灵最高当前战力、最高战力可受益精灵的即时星神战力增量、背包可受益精灵最高当前战力、扣除已有库存后的推荐红星缺口数、账号内任意可受益槽位的即时星神战力增量最大值、扣除已有库存后的实际可提升槽数、可受益精灵数。先求非支配前沿，再按主力战力优先做 tie-break；最终方案仍须按 `kind: select` 写入契约并等用户明确确认后才能点击。
- 候选池默认取账号状态文件中的非限定普通红星（按 `defineId` 排序，可用 `--candidate-count` 或 `--candidate-ids` 限定活动实际候选）；候选池与算法只输出到仓库外本地文件，禁止提交账号状态或具体求解结论。

## 背包与仓库按时代整理

- 仅在用户点名要求整顿时使用；先只读预览、确认数量与容量，再显式 `--apply` 执行写接口：
  ```bash
  python3 scripts/aoqi-pet-organize.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-pet-organize-dryrun.json
  python3 scripts/aoqi-pet-organize.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --apply --out ../aoqi-pet-organize-result.json
  ```
- 默认目标时代为最新两个时代 `[灵初]`、`[神运]`：把背包中非目标时代精灵经 `PetDataService.sendPet2Storage` 放回仓库，再把仓库中目标时代精灵经 `PetDataService.sendPet2Package` 取回背包。
- 不调用 `PetWarehouseService.sendPetToPackageWithNoPanel` 自动替换满包精灵；背包预计数量超过容量直接拒绝，有租赁精灵直接报错停止；相邻请求保持约 1 秒节流，任一步超时或回读不一致立即停止并汇报。
- 转移结果与账号列表只写到仓库外本地 JSON，禁止提交入库；`--headless` 会重新换会话，仅用户允许时使用。

## 接口查询与调用（aoqi-api.py）

- 需要查游戏里有哪些服务、方法、属性或事件常量时，先查现成接口目录 `docs/data/aqlib-api.json`，不要临时写探测脚本：
  ```bash
  python3 scripts/aoqi-api.py list --filter <关键词>
  python3 scripts/aoqi-api.py list --methods --filter <关键词>
  python3 scripts/aoqi-api.py describe <Service> [method]
  python3 scripts/aoqi-api.py events --namespace <XxxEvent>
  ```
- 实时调用走 `call <Service>.<method> [参数...]` 或 `get <Service>.<property>`；事件回传的方法用 `--event <事件名>`（如 `viewSinglePet` + `view_single_pet`），回调式方法用 `--callback`（可加 `--callback-at`）。参数按 JSON 字面量解析，结果用 `--out` 写到仓库外临时路径。Python 侧可 `importlib` 加载后 `with api.connect() as client:`，用 `client.<服务>.<方法>(...)`。
- 默认经 `--cdp http://127.0.0.1:9333`（或 `AOQI_CDP`）复用虚拟屏已登录页面，不重新登录；`--headless` 会重新换会话并可能顶掉现有登录，非必要不要用。
- 无头页面卡在“100% 正在加载游戏”时先看正文/截图或加载资源：若出现“夜已经很深了 / 探险时间”或 `closed/closed*.mix`，说明处于夜间停服（6:00—24:00，周四 6:00—22:00），接口层会明确报停服，不得继续重登或当材料不足处理。
- 只读查询可直接做；会改变账号状态的接口（放生、转移、治疗、上阵、领取、购买、活动领取、养成写操作等）必须用户点名后才可调用，只执行点名的养成项，不主动翻活动接口。
- 主线「逐梦之途」活动接口统一走 `scripts/aoqi-newbietraining.py`（活动名 `newbietraining`，ACT_ID 5545，HUD 名称「逐梦之途」；客户端 `NT_Client` 继承 `ClientXT`）：只读查询 `1034_2_0 {}`，写命令包括 `1034_2_1` 切图 `{mapId}`、`1034_2_2` 移动 `{mapId,node}`、`1034_2_3/4` 普通/Boss 挑战 `{ci}`、`1034_2_5` 快速通过 `{ci}`、`1034_2_6` 开箱 `{ci}`、`1034_2_7` 通行证挑战 `{ci}`、`1034_2_8` 视频通过 `{ci}`、`1034_2_20` 节点通关奖励 `{ci,mi,ni}`、`1034_2_21` 任务奖励 `{ci,tk}`、`1034_2_22` 完成引导 `{id}`、`1034_2_23` 老玩家补偿 `{ci,ch}`；`ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。脚本用 `scripts/data/newbietraining-tasks.json`（来自客户端 `TASK_CONFIG` 的公开静态配置）把任务进度 `tkXX` 映射到任务说明与奖励，默认只读输出 `stateBefore`（含 `claimableCount`/`claimableTasks`/`claimableRewardSummary`）；`--op claim-tasks` 默认只读预览，显式 `--apply --user-said <用户原话>` 才逐条调用 `1034_2_21` 批量领取并在写后回读 `1034_2_0`，任何失败即停止，结果只写仓库外。`--op auto-challenge` 默认只读列出地图/节点计划；显式 `--apply --user-said <用户原话>` 才按 `--maps`（默认 1..6）顺序切换地图、移动到节点、逐小关 `quick-pass`（返回 `-8/-9` 时普通关回退 `1034_2_3`、精英关回退 `1034_2_4`，要求 `br.win==0` 且 `ps` 前进）、`open-box` 开宝箱、需要时 `pass-reward` 领取带 `finishBonus` 节点奖励；战斗回包若同时带 `br` 与 `r=-6`/`$`，以 `br.win` 判胜负而不当成协议错误。可选 `--lineup-file` 传入 `scripts/aoqi-newbietraining-lineup.py` 的离线候选计划：首次战斗前写候选 0 阵型，战斗失败自动按顺序尝试下一候选（`--max-lineup-tries` 限制，默认全部候选），全部失败才停止并报告 `battle-lost`；挑战间隔默认 6000ms，回包没有 `br` 时视为未结算，同阵退避重试（默认 3 次）而不是误判失败或切换阵容；每完成一小关/领奖/失败换阵向 stderr 输出带耗时进度并写入结果 `progress`（节点奖励 `PetOpen`/`PetGain` 编号会按官方图鉴名自动补成“开启进化/直接获得 + 精灵名（编号）”，禁止只报裸编号），执行时必须分阶段或按节点汇报，禁止长时间静默；助力关 `levelType=3` 快速通过失败后走 `1034_2_7` 实战（payload 需当前阵型 `toServerObj()`，`build_js` 已按 `helperFormation` 自动合并），同样支持候选轮换；`--op set-formation --ps ... [--hero-skill ...] [--psychics-skill ...] [--affix ...]` 用于恢复阵型，默认只读预览，`--apply --user-said` 才发送 `2_2_14` 并回读校验；`auto-challenge --lineup-file` 也支持 `--hero-skill` / `--psychics-skill` / `--affix`，换阵时一并写入并记录回读值；`--max-nodes N` 按节点边界限制单次批次；`--max-duration-sec N`（默认 120，0=不限）为单批次时间上限，到点在关卡/战斗边界停止，结果置 `timeBudgetReached=true`、`stopReason="time-budget"`，避免长时间无进展占着批次。每步写后回读状态，其它无法自动处理的情况立即停止并报告；关卡结构来自 `scripts/data/newbietraining-stages.json`（客户端 `NODE_CONFIG`/`LEVEL_CONFIG` 归档），`ps` 只对当前地图有效。
- 精灵羁绊/团队接口统一走 `scripts/aoqi-relation.py`（客户端 `RelationService` / `RelationClient`，XT `2_43_1` 读信息、`2_43_2 {pids}` 激活成员、`2_43_3 {pids}` 战力验证、`2_43_4` 领阶段奖励）：`--op info [--team-id 70]` 只读列出团队点数/阶段/成员 `isActivated / verifiedZdl / reqVerifyZdl` 与背包实例匹配（含 `packPetId / packPower`），`activate` / `verify-zdl` / `claim-phase` 默认只读预览，只有显式 `--apply --user-said <用户原话>` 才写；`activate` 自动选择队内未激活且背包有匹配精灵的成员，`verify-zdl` 必须先激活且 `packPower >= reqVerifyZdl` 否则拒绝，写前读 `2_43_1`、写后用新页面重读 `2_43_1` 校验成员状态与点数增量，任何失败即停并报告；阶段 1–3 无阶段奖励（`hasReward=false`）不可领取；该脚本只做接口包装，不自动替用户选择或领取奖励，也不绕过账号写入门禁。
- 活动奖励领取统一走 `scripts/aoqi-activity.py`：默认只读预览，只有用户点名并显式 `--apply --activities <活动名>` 才调用领取接口；当前支持 `fiveday`（五日目标固定任务奖励，按官方 TASKS 阈值判定；预览必须展示任务描述与奖励明细 `claimableDetails`，领取前禁止只凭任务 id 确认，描述/奖励未解析时脚本拒绝领取）、`bilibili`（ClientSA 5157 关注奖励）、`reback-login`（回归签到固定项）、`reback-collect`（回归收集奖励 lv=4）、`reback-task`（回归豪礼 TAB4 每日任务 `1039_3_0` 与兑换商店 `1008_20260313_es_2 {i:11}`；`--apply` 会先刷新拥有精灵缓存，兑换精灵仍须另行确认；只读预览每日任务可领项与当前回归养成币/回归精灵币余额，并按 lv=4 官方配置列出货币足够且未兑换的回归精灵（含「SSS精灵任选」），并为每项标注 `exchangeType`（`PetOpen` 开启进化 / `PetGain` 直接获得 / `Choice` 任选）、`prereqRaceId / prereqName / prereqOwned / obtainableNow / blockedReason` 与 `exchangeRewardSummary`；兑换精灵消耗回归精灵币，须用户确认后手动选择，脚本不自动兑换、不替用户选择；`--apply` 仅领取每日任务固定奖励）、`qjfk`（年费团队送豪礼，ClientSA 5920：只读 GET 1019_0 `{ai:5920}`，返回禁庭币、每日次数与 6 档开启/领取状态）、`yp-draw`（年费福利中心 TAB1 抽年费 ACT_ID 5906 只读预览抽奖令牌/锦鲤/保底进度，待领 Strengthen 仅标记 `needsSelect`）、`yp-forge`（TAB3 禁忌的试炼熔炉 ActId 5930 只读预览关卡与已领标记）、`yp-preorder`（TAB4 2027年费预约 ACTIVITY_ID 5942 只读预览预约/投票状态，未投票标记 `needsSelect`）。自选奖励（如回归签到第 3 天「指定精灵神运极品」、年费团队送豪礼档位 2/5「露弥安豪礼2选1」）预览时只列出 `needsSelect`，不会自动领取；只有已完成 `kind: select` 实际状态核验、方案 `propose` 并拿到用户确认原话后，才可显式传 `--apply --activities reback-login --select-task <契约> --select-index <2|9> --select-choice <已确认选项名>`（可加 `--select-race`），或传 `--apply --activities qjfk --qjfk-task <契约> --qjfk-index <2|5> --qjfk-option <0|1> --qjfk-choice <已确认选项名> --qjfk-pet <pet实例id>`（可加 `--qjfk-race`；`qjfk` 档位领取协议为 1019_1 `{ai:5920, ci, ch:2*option, bi:100+index, pi}`，仅支持 Strengthen 档位）；脚本会在连接游戏前调用 `aoqi-op-guard.py step` 校验最终选项名，并在领取前后回读校验，失败即停。除已支持的自选组合外，其它任选仍只标记 `needsSelect`，必须另按 `kind: select` 门禁确认后再操作；脚本相邻请求节流约 1 秒，最后重读状态逐项校验到账；控制台摘要输出 `needsAction` 汇总待处理活动（`failed` / `needsSelect` / `claimable`），结果只写仓库外。回归豪礼共 6 个页签（特权/签到/抽皮肤/每日任务与兑换/收集/特惠商城），检查回归奖励时必须至少包含 `reback-login,reback-collect,reback-task`；任何一项缺失都不能宣称「回归奖励无可领取」。
  ```bash
  python3 scripts/aoqi-activity.py --cdp http://127.0.0.1:9333 \
      --activities fiveday,bilibili,reback-login,reback-collect,reback-task --out ../aoqi-activity-preview.json
  python3 scripts/aoqi-activity.py --headless --chromium /usr/local/bin/chromium \
      --activities fiveday,bilibili,reback-collect --apply --out ../aoqi-activity-apply.json
  # 自选奖励（需先有已批准的 kind:select 契约和用户确认）
  python3 scripts/aoqi-activity.py --cdp http://127.0.0.1:9333 \
      --activities reback-login --apply --select-task /tmp/aoqi-task.json \
      --select-index 2 --select-choice "[灵初]业火虚无·伏妖" --select-race 7115 \
      --out ../aoqi-select-apply.json
  # 回归兑换商店只读可行组合（先重新预览并刷新拥有缓存；只读，不自动兑换）
  python3 scripts/aoqi-activity.py --cdp http://127.0.0.1:9333 \
      --activities reback-task --out ../aoqi-activity-reback-task-preview.json
  python3 scripts/aoqi-reback-exchange-plan.py \
      --preview ../aoqi-activity-reback-task-preview.json --owned ../aoqi-owned.json \
      --out ../aoqi-reback-exchange-plan.json
  # 用户确认后兑换+进化（需已批准 kind:select 契约；先不带 --apply 只读预览计划）
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 165,172 --out ../aoqi-reback-exchange-apply.json
  python3 scripts/aoqi-reback-exchange-apply.py --cdp http://127.0.0.1:9333 \
      --items 165,172 --apply --task /tmp/aoqi-reback-task.json --user-said "可以" \
      --out ../aoqi-reback-exchange-apply.json
  ```
- 回归兑换商店预览/推荐必须读取 `exchangeRewardSummary` 与每项 `exchangeType / exchangeTypeLabel / prereqRaceId / prereqName / prereqOwned / obtainableNow / blockedReason`：`PetOpen` 只表示“开启进化”（兑换后仍需已拥有前置形态并进入进化面板），`PetGain` 才是“直接获得”，`Choice` 必须展开 `options` 逐项判断；不要把 `PetOpen` 或 `obtainableNow != true` 的商品说成可直接领取/直接获得，也不要只凭商品名和价格推断。推荐前拥有缓存不可用、类型为 `unknown` 或任选无可获取项时必须停下说明，不得给结论。规划脚本只输出仓库外 JSON，兑换仍需用户明确确认并走 `kind: select` 门禁。
- 精灵升级接口（已实测，封装入口 `scripts/aoqi-cultivate.py`）：先 `PetExpPoolService.getInfo` 等待回调就绪，用 `getMyExp` 读经验池；`PetExpPoolService.levelUp(petId, type, cb)` 的 `type` 为 `"one"` / `"ten"` / `"max"`，等待回调后用 `getMyPets` 与再次 `getInfo` 回读等级、战力和经验池消耗。
- 经验果转经验池接口（封装入口 `scripts/aoqi-cultivate.py --op exp-convert`）：`PetExpPoolService.switchExp(cv, cb)` 对应 XT `2_45_1`，payload `{cv:"177:11#731:11"}`（`materialId:count` 用 `#` 连接）；单颗经验值取 `scripts/data/experience-fruits.json` 的 `switchExp`（来自 H5 客户端 `ItemSwitchExp`）；等待回调后回读 `getMyExp` 与全部经验果库存。
- 批量调用要控制节奏（相邻请求至少间隔约 1 秒），避免服务端限频导致回调超时；创建、删除、切换类操作不要拿来试探。
- 接口目录过期或服务有变动时，用 `python3 scripts/aoqi-api.py dump-catalog` 从运行中的页面重建 `docs/data/aqlib-api.json`，再按推送流程提交。目录只含公开方法名与事件常量，调用结果和账号数据不入库。

## 改引擎或求解器

1. 先读相关代码、模型、关卡、`sim/README.md` 与现有测试，按已有 op/flag 风格做最小扩展。
2. 新规则必须补 `tests/test_sim.py` 回归用例（如模式规则、光环唯一性、存活判定等），并同步 `sim/README.md`。
3. 求解器/确认目标必须按关卡规则结算；万化唯心/精英狩猎按存活数（[龙之力]）打分，不沿用普通关卡的击杀评分。
4. 求解输出必须带完整养成配置：`solve.py` 输出 `profile`（输入文件哈希）、`battle_seed` 与 `results[].star_gods`（每只上场精灵的星神槽位、等级、已模拟效果）、`results[].astrolabe`（选中星迹、突破状态、概率属性）、`results[].yuanhun`（元魂槽位职业、等阶、概率属性）；`confirm.py` 支持 `--astrolabe-file/--yuanhun-file/--effects-file/--battle-seed` 并在汇总结果中给出 `battle_seed` 与每关配置。`--stargod-search`（默认关闭，`--stargod-fixed` 保持原固定配置）在固定布阵上局部搜索非万变星神槽位重分配：副本来自 `--stargod-file` 全部 sid（含未上阵精灵）、不可重复分配、万变槽固定、同一精灵普通槽不重复同类星神；结果输出 `stargod_search` / `results[].stargod_search` 审计与最终 `star_gods`；`--stargod-max-steps` 默认 6，`--stargod-eval-budget` 默认 800 种不同效果配置。只模拟面板外效果，六维属性率随拆卸变化、职业限制/专用背包限制未建模，须按审计逐槽核对；本地可用 `confirm.py --stargod-file ... --stargod-plan-file <solve输出>`（支持 `--stargod-plan-index`）直接按方案重算确认，脚本会校验槽位覆盖/副本唯一/同类约束并输出 `stages[].stargod_plan` 审计；实际在游戏里重配后仍需重新导出 profile 再跑 `confirm.py` 做最终确认。`--astrolabe-search`（默认关闭，`--astrolabe-fixed` 保持原配置）在固定布阵（及其星神方案）上搜索星轨闪耀选择：候选来自新版 `astrolabe.json.candidates`（每条链已点亮资深星迹，链不重复、选择数不超过 `maxTwinkleCount`），只重算面板外概率属性，替换 `effects.json` 中原 `astrolabe` 来源 chance 并保留元魂等阶/专属 chance/mods，避免重复叠加；`--astrolabe-max-steps` 默认 6、`--astrolabe-eval-budget` 默认 800、`--astrolabe-top-k` 默认 1；结果输出 `astrolabe_search` / `results[].astrolabe_search` 审计与最终 `astrolabe`；`confirm.py --astrolabe-file ... --effects-file ... --astrolabe-plan-file <solve输出>` 可校验方案并重算确认。**同时开启 `--stargod-search` 与 `--astrolabe-search`** 时走交替坐标搜索：每轮先固定当前星轨优化星神、再固定当前星神优化星轨，直到整轮不再严格提升、达到 `--joint-max-rounds`（默认 2）或 `--joint-eval-budget`（默认 1600 场合计）即停；输出顶层 `joint_search`、`results[].joint_loadout` 与最终双方案，`confirm.py` 可同时传 `--stargod-plan-file` 与 `--astrolabe-plan-file` 联合重算并输出双审计。**最终候选多 seed 复评**：`--battle-seeds 1,2,3 --seed-top-k 3` 对排前最终方案按多 seed 重跑，`results[].seed_sweep` 记录每个 seed 摘要与 `aggregate`（胜场/均分/最低分/平均伤害/稳健键），按 `winCount > scoreMin > scoreMean > damageMean > -heartMean` 排序；启用复评后只有全部复评 seed 都同时满足胜利与存活门槛才判 `solved`，部分 seed 达标或仅获胜但存活不足会在 `verdict_note` 明确标注；`solve.py` 的存活门槛与 `confirm.py` 对齐：默认取关卡 `rule.pass_survive_num`（累计[龙之力]类关卡单关求解也按该累计门槛判定，不会把单关获胜直接判 solved），可用 `--threshold N` 覆盖、`0` 只看胜负，输出 `survive_threshold`/`threshold_source`。元魂等阶/专属 jobId/jobLevel 绑定账号与精灵，当前保持固定输入（结果中 `yuanhunSearch.mode=fixed`），不宣称跨系统联合全局最优；星轨/星神的非概率文本、六维属性变化与未点亮星迹写入审计、不臆造。
5. 防重复计算口径：`--panel-file` 的实际六维是唯一属性来源（已包含等级、天赋、星神、星轮、源兽、元魂、专精、装备的属性加成），任何代码不得再叠加子系统属性；面板之外只接入有明确来源的效果：`sim/stargod.py` 按官方等级表接入开局气势（气吞山河/气贯星河 8 级 +80，按神攻 150、其余 100 判定第 1 回合超杀）与概率属性（暴击/防暴/命中/闪避/破击/格挡）；敌方开启 `enemy_stargod_mode: official_max` 时按官方推荐拉满星神+星轨（核心+4连结+专属匹配+职业默认星运）+元魂（职业最高两个等阶），未采集面板按三系统属性率与元魂固定六维补齐并输出 `enemy_build` 审计（含官方无逐只推荐时的满配假设与 `unmodeled`）；`--astrolabe-file` / `--yuanhun-file` 结合官方 `astrolabeconfig.json` / `petbadgeconfig.json` 解析选中星迹与元魂等阶（`jobLevel`）里的暴击/防暴/命中/闪避/破击/格挡，汇总到 `effects.json.chance` 并挂到单位，模拟时按 `--battle-seed` 固定种子掷骰（默认 1；暴击/防暴、闪避/命中、格挡/破击差额截断 [0,1]；同种子可复现；显式暴击蓄力必暴不受防暴率抵扣；结果记录 `seed`/`chance_rolls`）；`--effects-file` 另外导出已激活元魂专属的伤害/减伤（只进 mods，跳过速度/攻防/生命/生命率等属性行、未激活不导出、重复去重）；抵抗/强化之力、特殊触发文本、天煞孤星及无精确数值的星神（如诛敌不息）保留配置/审计记录但不臆造。
6. 改完运行 `make check`（lint、compile、js-check、data-check、hygiene、test 全过）再提交；提交信息用 `feat(sim): ...`、`fix(sim): ...` 等简短说明。

## 本地确认门禁（点击挑战前必做）

按以下顺序执行，任何一步失败都不得点击挑战：

```bash
# 1) 按需刷新已建模候选池与所需面板（养成/换装后先用 --panel-sids 刷新上阵精灵面板，或用 --refresh-panels 全量）
python3 scripts/aoqi-refresh.py --need owned,pool,panels --panel-sids <上阵sid,...> --cdp http://127.0.0.1:9333

# 2) 导出实际六维面板 + 星神 + 星轨 + 元魂等阶 + 非面板效果（仓库外）
python3 scripts/aoqi-sim-profile.py --state ../aoqi-cultivation-state.json \
    --stargod-state ../aoqi-stargod-state.json --raw-pets ../aoqi-raw-pets.json \
    --out-dir ../aoqi-sim-profile

# 3) 单关搜索（可传入实际面板、星神/星轨/元魂等阶与初始 flag；输出写到仓库外）
python3 sim/solve.py --stage wanhua1 --own-file ../aoqi-own-pool.json \
    --panel-file ../aoqi-sim-profile/panels.json --stargod-file ../aoqi-sim-profile/stargods.json \
    --astrolabe-file ../aoqi-sim-profile/astrolabe.json --yuanhun-file ../aoqi-sim-profile/yuanhun.json \
    --effects-file ../aoqi-sim-profile/effects.json --flags-file /tmp/own_flags.json --out /tmp/wanhua1.json

# 4) 各关汇总确认（lineups.json 形如 {"wanhua1": [[0, "sid"], ...], ...}）
python3 sim/confirm.py --own-file ../aoqi-own-pool.json \
    --panel-file ../aoqi-own-panels.json --flags-file /tmp/own_flags.json \
    --lineup-file /tmp/lineups.json --out /tmp/confirm.json
#    若 solve 输出带星神/星轨搜索方案：加 --stargod-file ... --stargod-plan-file /tmp/wanhua1.json
#    星轨方案另需 --astrolabe-file ../aoqi-sim-profile/astrolabe.json --effects-file ../aoqi-sim-profile/effects.json --astrolabe-plan-file /tmp/wanhua1.json
#    多 seed 复评可在 solve 加 --battle-seeds 1,2,3 --seed-top-k 3（结果写仓库外）
```

- `aoqi-own-panels.json` 是 `{sid: {life, pa, pd, ma, md, speed}}` 映射，来自 `aoqi-owned.json` 的 `pets[].panel`，按 sid 合并保留未复刷的旧面板；缺哪些就用 `aoqi-refresh.py --need panels --panel-sids <sid,...> --cdp ...` 定点补抓，不要默认全量重扫。

- `sim/confirm.py` 的候选池只读扫描输出，不在脚本里写死；候选池外或未建模精灵直接拒绝。
- 退出码 `0` = `confirmed`：全部关卡过关、累计存活达标、参战精灵六维面板均有实际覆盖；只有此时才允许进入挑战。
- 退出码 `3` = `provisional`：模拟过关但仍有精灵使用模型图鉴面板，不算严格确认；需补齐实际面板后重跑。
- 退出码 `2` = `failed`：未通关或未达门槛；退出码 `1` = 输入/校验错误。都不要开战。
- `solve.py` 输出 `solution_found` / `verdict`（`solved` 或 `no_solution_found`）/ `verdict_note`：未找到可行布阵时如实汇报“未找到可行解”，可能对应当前模型/候选池/敌方满配假设下无解或搜索未覆盖，不能把启发式搜索说成证明无解，也不能据此发挑战。
- 汇报时明确给出 `verdict`、累计存活、门槛与面板缺口；不要把 `provisional` 说成确认通过。

## 自动挑战最小闭环

- 只实现“预览一场 + 用户确认后发送一次”，默认不连接游戏、不循环刷关、不自动改布阵、不自动重试；计划、阵容和结果都写仓库外，不入库、不提交。
- 计划 JSON 的 `entry` 与 `user_named_pages` 必须是用户点名的具体入口，不能写“活动/关卡/福利”等泛称，也不能含未授权活动快捷入口；`request` 只允许 `BattleService.playBattleFlow` / `playFlashBattle` 或明确的 `xt` 扩展请求，不猜测活动命令。
- 先预览并展示给用户，未拿到明确确认原话前不得 `apply`；`apply` 必须带 preview 输出的 `--confirm-hash` 与 `--user-said`，同一计划只允许执行一次：
  ```bash
  python3 scripts/aoqi-challenge.py preview --plan /tmp/aoqi-battle-plan.json
  python3 scripts/aoqi-challenge.py apply --plan /tmp/aoqi-battle-plan.json \
      --confirm-hash <preview 指纹> --user-said "用户明确确认的原话"
  ```
- 需要走 GUI/computer use 的入口仍须先写 `aoqi-op-guard.py` 任务契约并通过 `check`；挑战脚本不替代 GUI 操作门禁。默认复用已登录 CDP，不自动重新登录顶号；掉线或超时立即停止并汇报，禁止重试。
- 挑战前可用只读候选排行确定优先目标（不连接游戏、不发送请求）：
  ```bash
  python3 scripts/aoqi-challenge-candidates.py --state ../aoqi-cultivation-state.json \
      --out ../aoqi-challenge-candidates.json
  ```
  排行按时代、图鉴战力、职业缺口、属性覆盖与本地关卡可执行性综合评分；`acquisitionType` 区分直接挑战/挑战进化/活动进化/直接领取（直接领取仅纳入免费活动参与类，排除充值 VIP、皮肤抽奖、商城/兑钻/通行证等付费途径）；`--claims-only` 只看直接领取、`--evolutions-only` 只看挑战/活动进化。`requiresLiveCheck=true` 表示入口是否仍开放、领取条件与进化规则需在已登录游戏内核对，`canLocalConfirm=false` 表示尚无本地关卡模型，不能直接 solve/confirm 或发挑战。默认只筛 `[灵初]`、`[神运]` 两个时代。
- 直接领取候选要用 `scripts/aoqi-claim-check.py` 做只读实时核验，不能把离线 `direct_claim` 当成已确认可领取：
  ```bash
  python3 scripts/aoqi-claim-check.py --candidates ../aoqi-challenge-candidates.json \
      --cdp http://127.0.0.1:9333 --out ../aoqi-claim-check.json
  # 无已登录页面且用户允许时才用 --headless --chromium ...
  python3 scripts/aoqi-claim-check.py --candidates ../aoqi-challenge-candidates-claims.json \
      --raw-probes /tmp/aoqi-claim-check-raw-probes.json --out ../aoqi-claim-check.json
  ```
  脚本只调用已内置入口的只读 getInfo/荣誉勋章协议探针，输出 `claimable / not_ready / already_obtained / unsupported / error` 与证据；并结合 `docs/data/pet-evo-config.json` 与 `--owned` 账号拥有缓存（默认 `../aoqi-owned.json`，文件不存在时拥有状态记未知而不猜测）输出 `evolution`：目标 raceId、前置形态 raceId/名称、是否拥有、`直接领取1只1级` / `放入前一形态进化继承` 两条路线是否可用与推荐路线（神运前置继承全部养成，非神运只继承部分养成）。不抽字、不点亮、不购买、不领取、不触发进化，不为未知入口猜测结论；结果和原始探针响应只写仓库外，禁止提交账号数据。
- 领取/进化上述「点亮文字」活动精灵走 `scripts/aoqi-claim-apply.py`（只支持 `lingchukala / lingchuuriel / lingchuxi / lingchuvictoria / lingchuzhugeliang`；默认只读预览；`--apply` 在发送 `1022_1` 前会用当前会话实时读取背包+仓库并刷新 `aoqi-owned.json`，刷新失败则零写入中止，摘要输出 `ownedRefresh`；可用 `--owned-out` 指定缓存路径）：
  ```bash
  # 只读预览：核对活动状态、前置形态所在位置与路线
  python3 scripts/aoqi-claim-apply.py --cdp http://127.0.0.1:9333 --out ../aoqi-claim-apply-preview.json
  # 用户明确点名领取后：必须带 --activities 和用户原话
  python3 scripts/aoqi-claim-apply.py --headless --chromium /usr/local/bin/chromium \
      --activities lingchukala,lingchuuriel,lingchuxi,lingchuvictoria,lingchuzhugeliang \
      --apply --user-said "可以，你去按要求领取" --out ../aoqi-claim-apply.json
  ```
  脚本按官方 `PetEvoPanelClient.evoPet` 协议发送 XT `1022_1`：`{ci,pi,ri,evi,ch}`，`pi=-1,ch=0` 为直接领取1只1级，`pi=前置精灵实例id,ch=1` 为放入进化（`evi` 取 `pet-evo-config.json` 的 `cmdEvoId`）。`--mode auto`（默认）有已拥有前置走进化，否则直接1级；前置在仓库时先 `PetDataService.sendPet2Package` 取回背包，背包容量不足则拒绝执行。逐只发送、相邻约 1 秒、任一失败立即停止不重试；不消耗钻石、不碰其它活动；无论成败都回读活动 `ho/hg`、背包与仓库，校验目标精灵入包且活动转为已获得，结果与账号数据只写仓库外。
- 挑战响应中的服务端战斗日志可在 `apply` 追加 `--battle-log-out <仓库外 JSON>` 捕获：从 XT 响应 `params.br`（或 service 请求参数中的 `br`）提取原始战斗结果，写入 `raw` 原始对象及 `battleId/winnerRaw/isWin/roundCount/rounds/dropsRaw/expRaw` 摘要；未找到 `br` 时在 `battleLogError` 记录原因且不改写发送成功状态。日志文件必须仓库外且拒绝覆盖已有文件；service 响应若只返回序列化对象且请求参数不含 `br`，需另设捕获层，脚本不擅自增加全局 socket 拦截。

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
