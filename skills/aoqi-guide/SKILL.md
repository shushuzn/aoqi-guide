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


## 参考文档

- [账号操作与接口](references/account-operations.md)：拥有精灵与账号操作、源兽/星神状态采集、背包整理、`aoqi-api.py` 调用。
- [培养与扫描](references/cultivation-and-scan.md)：培养状态扫描、单只精灵接口培养、帕累托前沿与自动培养参数。
- [模拟器与挑战](references/simulation-and-challenge.md)：精灵建模、引擎/求解器、本地确认门禁、自动挑战闭环。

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
