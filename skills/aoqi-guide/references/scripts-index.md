# 脚本与目录索引

返回主文档：[SKILL.md](../SKILL.md)

本文件同时维护「功能 → 脚本 → 测试」索引：每个 `scripts/*.py` 必须在此登记，并标明对应测试或手工/校验入口；每个 `tests/test_*.py` 必须在 [tests/README.md](../../../tests/README.md) 登记。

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
|  `scripts/aoqi-activity.py` | 账号工具 | 见下文「 `scripts/aoqi-activity.py`」 | `tests/test_aoqi_activity.py`  |
| `scripts/aoqi-api.py` | 账号工具 | 游戏 H5 接口统一包装：离线查接口目录、经 CDP 实时调用方法 / 读属性、等待事件或回调；无头页面关键资源 4xx/5xx 或请求失败时自动重载重试并输出资源错误诊断；目录在 `docs/data/aqlib-api.json` | `tests/test_aoqi_api.py` |
| `scripts/aoqi-activity-config.py` | 账号工具 | 官方活动 JS 配置抓取核对：从 H5 页面资源列表匹配 `--match`（默认 `r2026tab4dailytask`）的活动脚本并 `fetch` 读取，解析 `ArrayData` 商品对象（`index/tabId/name/kind/comboType/candidates/grant/daibiId/cost/limit` 及 `PetOpen/PetGain/Choice`），默认与 `aoqi-activity.py` 的回归兑换 lv=4 静态表逐项比对，`--check` 不一致返回非零；支持 `--js-file` 离线复算与 `--url` 直取，结果只写仓库外 | `tests/test_aoqi_activity_config.py` |
|  `scripts/aoqi-challenge-candidates.py` | 账号工具 | 见下文「 `scripts/aoqi-challenge-candidates.py`」 | `tests/test_aoqi_challenge_candidates.py`  |
|  `scripts/aoqi-challenge-strategies.py` | 账号工具 | 见下文「 `scripts/aoqi-challenge-strategies.py`」 | `tests/test_aoqi_challenge_strategies.py`  |
| `scripts/aoqi-challenge.py` | 账号工具 | 自动挑战最小闭环：`preview` 只读预览计划，`apply` 需计划指纹与用户确认原话，只发送一次、不循环、不自动重试，结果写仓库外 | `tests/test_aoqi_challenge.py` |
| `scripts/aoqi-claim-apply.py` | 账号工具 | 活动精灵领取/进化接口包装（XT `1022_1`，`{ci,pi,ri,evi,ch}`）：默认只读预览，显式 `--apply --activities <逗号分隔> --user-said <用户原话>` 才发送；`--mode auto` 优先把已拥有的前置形态放入进化（仓库中的前置先 `sendPet2Package` 取回背包），否则直接领取1级；不耗钻石、逐只发送、失败即停不重试，发送后回读活动状态与背包/仓库校验；结果写仓库外 | `tests/test_aoqi_claim_apply.py` |
| `scripts/aoqi-claim-check.py` | 账号工具 | 只读核验 `direct_claim` 候选真实领取状态：按入口内置活动 getInfo / 荣誉勋章只读协议探针，输出 `claimable / not_ready / already_obtained / unsupported / error` 与证据；结合 `docs/data/pet-evo-config.json` 与账号拥有缓存输出前置形态、是否拥有、可放入进化继承还是只能直接领取1只1级（神运全继承/非神运部分继承）；支持 `--raw-probes` 离线回放、`--pet-evo-config`、`--owned`，不领取、不抽字、不购买、写入仓库外 | `tests/test_aoqi_claim_check.py` |
|  `scripts/aoqi-contract.py` | 账号工具 | 见下文「 `scripts/aoqi-contract.py`」 | `tests/test_aoqi_contract.py`  |
|  `scripts/aoqi-daily.py` | 账号工具 | 见下文「 `scripts/aoqi-daily.py`」 | `tests/test_aoqi_daily.py`  |
|  `scripts/aoqi-formation.py` | 账号工具 | 见下文「 `scripts/aoqi-formation.py`」 | `tests/test_aoqi_formation.py`  |
|  `scripts/aoqi-mail.py` | 账号工具 | 见下文「 `scripts/aoqi-mail.py`」 | `tests/test_aoqi_mail.py`  |
|  `scripts/aoqi-pet-basic.py` | 账号工具 | 见下文「 `scripts/aoqi-pet-basic.py`」 | `tests/test_aoqi_pet_basic.py`  |
|  `scripts/aoqi-multiform.py` | 账号工具 | 见下文「 `scripts/aoqi-multiform.py`」 | `tests/test_aoqi_multiform.py`  |
|  `scripts/aoqi-vipgift.py` | 账号工具 | 见下文「 `scripts/aoqi-vipgift.py`」 | `tests/test_aoqi_vipgift.py`  |
|  `scripts/aoqi-petskin.py` | 账号工具 | 见下文「 `scripts/aoqi-petskin.py`」 | `tests/test_aoqi_petskin.py`  |
|  `scripts/aoqi-cultivate-pareto-auto.py` | 账号工具 | 见下文「 `scripts/aoqi-cultivate-pareto-auto.py`」 | `tests/test_aoqi_cultivate_pareto_auto.py`  |
| `scripts/aoqi-cultivate-pareto.py` | 账号工具 | 基于账号实际状态计算培养帕累托前沿与下一步预览；按官方进化链保留每条链的已拥有最终形态（排除进化前位，保留无灵初版本的精灵与并行分支）；全部动作（等级/天赋/多星神槽/星轮点亮与突破与闪耀/源兽升星升阶/元魂升级觉醒/专精/装备空槽与已装备槽）带成本收益字段、priorityScore 与 priorityActions，扫描余额预检不足时阻断对应动作，按星神目录筛选空槽候选并多空槽/多候选贪心配对生成 equip 预览（stargodEquipTargets），源兽候选过滤 equipmentType 与零库存并多空槽/多候选按最高星级贪心配对（equipmentEquipTargets） | `tests/test_aoqi_cultivate_pareto.py` |
| `scripts/aoqi-cultivate.py` | 账号工具 | 用接口培养单只精灵（经验池升级 / 经验果转经验池 / 金币天赋培养 / 天赋双星星能分配与重组 / 星神槽升级 / 星神穿戴 / 星轮点亮 / 星轮闪耀 / 星轮突破 / 源兽神觉升星升阶 / 元魂升级觉醒 / 专精选择升级 / 装备源兽装配升星）：默认只读预览，显式 `--apply` 写入并回读校验 | `tests/test_aoqi_cultivate.py`、`tests/test_aoqi_cultivate_stargod.py`、`tests/test_aoqi_cultivate_source.py`、`tests/test_aoqi_cultivate_equipment.py` |
| `scripts/aoqi-cultivation-scan.py` | 账号工具 | 一次只读接口调用采集目标时代精灵的完整培养状态（天赋 / 星神及星神目录库存 / 星轮 / 源兽及候选 equipmentType / 元魂等级与等级上限 / 专精 / 装备 / 职业 jobs / 六维 / 账号余额 balances 含金豆与材料）；支持 `pet_ids` 只扫指定实例与 `merge_scan_state` 合并局部重扫结果、最新余额和星神目录 | `tests/test_aoqi_cultivation_scan.py` |
| `scripts/aoqi-gui.py` | 本地可视化服务 | 本地可视化服务（H5 操作固定流程） | `tests/test_aoqi_gui.py` |
| `scripts/aoqi-inventory.py` | 账号工具 | 只读查询账号材料库存：按官方经验果目录一次读全全部 17 种经验果，或 `--item type:id` 指定条目；读取失败/缺项显式报错，结果写仓库外 | `tests/test_aoqi_inventory.py` |
| `scripts/aoqi-monthly-welfare.py` | 账号工具 | 月福利中心商店（统一商店框架 serverId=5）接口包装：只读预览 / `--apply` 兑换三类商品（BatchMaterial / Choice / CommonEnhancePrize）；写前刷新拥有缓存、逐笔 `kind:select` 门禁、请求前重读状态、写后回读限购/福利币/目标养成或库存，失败即停不重试，结果写仓库外 | `tests/test_aoqi_monthly_welfare.py` |
|  `scripts/aoqi-league-shop.py` | 账号工具 | 见下文「 `scripts/aoqi-league-shop.py`」 | `tests/test_aoqi_league_shop.py`  |
|  `scripts/aoqi-honor-medal.py` | 账号工具 | 见下文「 `scripts/aoqi-honor-medal.py`」 | `tests/test_aoqi_honor_medal.py`  |
|  `scripts/aoqi-newbietraining-lineup.py` | 账号工具 | 见下文「 `scripts/aoqi-newbietraining-lineup.py`」 | `tests/test_aoqi_newbietraining.py`  |
|  `scripts/aoqi-newbietraining-loop.py` | 账号工具 | 见下文「 `scripts/aoqi-newbietraining-loop.py`」 | `tests/test_aoqi_newbietraining_loop.py`  |
|  `scripts/aoqi-newbietraining-fallback.py` | 账号工具 | 见下文「 `scripts/aoqi-newbietraining-fallback.py`」 | `tests/test_aoqi_newbietraining_fallback.py`、`tests/test_aoqi_newbietraining_fallback_cli.py`  |
|  `scripts/aoqi-newbietraining.py` | 账号工具 | 见下文「 `scripts/aoqi-newbietraining.py`」 | `tests/test_aoqi_newbietraining.py`、`tests/test_aoqi_newbietraining_fallback.py`  |
| `scripts/aoqi-op-guard.py` | 任务契约门禁 | 账号操作任务契约、养成状态核验与方案确认门禁（GUI 操作前必须调用） | `tests/test_aoqi_op_guard.py` |
| `scripts/aoqi-password-exchange.py` | 账号工具 | 秘密口令（`passwordexchange`，社区中心「口令&兑换码」）领取：XT `1008_20230113_spw_1`，请求体 `{pw:口令, ci:getNewChangeSetId()}`；只读预览读取 `--expect type:id:num,...` 当前材料库存，默认不写；`--apply --user-said <用户原话>` 才单次发送，写前记录库存、写后回读期望材料增量并读取 `AmountUpdateService` 该 `ci` 变更集，`r=-1` 口令错误 / `r=-2` 口令无效 / `r=-4` 已领取过 / 超时均立即停止且不重试；结果只写仓库外 | `tests/test_aoqi_password_exchange.py` |
|  `scripts/aoqi-pet-dict.py` | 账号工具 | 见下文「 `scripts/aoqi-pet-dict.py`」 | `tests/test_aoqi_pet_dict.py`  |
|  `scripts/aoqi-pet-evo.py` | 账号工具 | 见下文「 `scripts/aoqi-pet-evo.py`」 | `tests/test_aoqi_pet_evo.py`  |
| `scripts/aoqi-pet-move.py` | 账号工具 | 精灵仓库取回背包包装（`PetDataService.sendPet2Package(pi, 0)`）：默认只读预览，核对实例当前位置；显式 `--apply --user-said` 才发送并等待 `PACK_SEQUENCE_UPDATE`，写前检查背包容量，满包时不发送请求并提示先手动放回一只精灵，写后回读背包/仓库校验；供进化后或羁绊激活前把仓库精灵放回背包，结果写仓库外 JSON | `tests/test_aoqi_pet_move.py` |
| `scripts/aoqi-pet-organize.py` | 账号工具 | 按时代整理精灵背包与仓库：默认只读预览计划，显式 `--apply` 才把非目标时代放回仓库并取回目标时代精灵 | `tests/test_aoqi_pet_organize.py` |
| `scripts/aoqi-preclaim-refresh.py` | 账号工具 | 领取精灵前的拥有精灵刷新门禁：用当前会话只读读取背包 + 仓库并只刷新 `aoqi-owned.json` 的身份字段（保留旧面板/昵称卡，候选池仅变更时重写）；快照为空/有错/写失败即拒绝领取，输出 `ownedRefresh` 摘要（`scannedAt / petCount / added / removed`） | `tests/test_aoqi_preclaim_refresh.py` |
|  `scripts/aoqi-reback-exchange-apply.py` | 账号工具 | 见下文「 `scripts/aoqi-reback-exchange-apply.py`」 | `tests/test_aoqi_reback_exchange_apply.py`  |
| `scripts/aoqi-reback-exchange-plan.py` | 账号工具 | 回归兑换商店只读可行组合规划：读取 `aoqi-activity.py` 预览与拥有精灵缓存，按 `exchangeType / prereqOwned / obtainableNow` 只保留可直接获得或已拥有进化前置的商品，任选展开具体选项，明确列出阻断/未知项并拒绝推荐；按回归精灵币预算输出可行组合与战力参考，不发送游戏写请求、不自动兑换，结果写仓库外 | `tests/test_aoqi_reback_exchange_plan.py` |
| `scripts/aoqi-refresh.py` | 账号工具 | 按需刷新规划器：检查所选缓存域新鲜度（支持面板目标 sid），只刷新缺失/过期域，并生成最小扫描命令 | `tests/test_aoqi_refresh.py` |
|  `scripts/aoqi-relation.py` | 账号工具 | 见下文「 `scripts/aoqi-relation.py`」 | `tests/test_aoqi_relation.py`  |
| `scripts/aoqi-scan.py` | 账号工具 | 按需扫描账号：扫描背包宠物时记录契约关系 `summonerId/summonerRaceId/summonedId`，拥有快照保留非零字段并在候选池生成时排除 `summonerId>0` 的契约兽；`--need owned,pool,panels,cards` 只刷新指定域，`--panel-sids` 定点补抓面板，`--refresh-panels` 全量补抓；`--check-credential` 只读校验已保存凭据并试换登录会话（5xx/网络异常有限重试，不启动浏览器、不写缓存）；默认写仓库外缓存目录 | `tests/test_aoqi_scan.py` |
| `scripts/aoqi-sim-profile.py` | 账号工具 | 从培养/星神快照导出模拟器输入 `panels.json`、`stargods.json`、`astrolabe.json`、`yuanhun.json`、`effects.json`（仓库外） | `tests/test_aoqi_sim_profile.py` |
| `scripts/aoqi-source-pareto.py` | 账号工具 | 基于账号实际源兽阶数与候选池，计算神源兽任选的多目标帕累托前沿与推荐 | `tests/test_aoqi_source_pareto.py` |
| `scripts/aoqi-source-scan.py` | 账号工具 | 只读采集灵初 / 神运两个时代的源兽神觉状态（默认跳过旧时代仓库精灵），生成仓库外的 `aoqi-source-state.json` | `tests/test_aoqi_source_scan.py` |
| `scripts/aoqi-stargod-pareto.py` | 账号工具 | 基于账号实际星神槽位、推荐缺口与库存，计算红色星神任选的多目标帕累托前沿与推荐 | `tests/test_aoqi_stargod_pareto.py` |
| `scripts/aoqi-stargod-scan.py` | 账号工具 | 只读采集灵初 / 神运两个时代的星神槽位、官方推荐红星与背包库存，生成仓库外的 `aoqi-stargod-state.json` | `tests/test_aoqi_stargod_scan.py` |
| `scripts/archive_avatars.py` | 离线归档/导出 | 图鉴存档与头像指纹的抓取/构建脚本 | 手工归档工具（无独立离线测试） |
| `scripts/archive_spirits.py` | 离线归档/导出 | 图鉴存档与头像指纹的抓取/构建脚本 | 手工归档工具（无独立离线测试） |
| `scripts/check_data.py` | 校验门禁 | 校验仓库内 JSON 数据、静态站点引用、图鉴数据一致性、技能契约与全 Markdown 文档过程套话；已纳入 `make check` | `make data-check` |
| `scripts/check_repo_hygiene.py` | 校验门禁 | 仓库卫生与文档规范门禁：禁止跟踪账号凭据/本地缓存/运行结果文件，检查冲突标记、必需文档、Markdown 相对链接、文档体积上限、脚本索引、CI 与 `.gitignore`；`--docs-report` 列出体积与长行体检明细；已纳入 `make check` | `tests/test_check_repo_hygiene.py` |
| `scripts/run_tests.py` | 校验门禁 | 并行运行 `tests/test_*.py` 的测试 runner：保持每个测试独立 Python 进程，按文件大小降序提交大测试优先执行，按文件输出耗时、失败输出与通过数汇总；由 `make test` 调用 | `tests/test_check_repo_hygiene.py` |
| `scripts/export_modeled.py` | 离线归档/导出 | 从 `sim/models/` 导出已建模 id 列表 `docs/data/modeled-sids.json` | `make data-check` |
| `scripts/fetch_h5_evo_config.py` | 离线归档/导出 | 从官方 H5 静态配置 `config/pet/petevoconfig.json` 与 `petdictionarydata.json.aqz` 生成 `docs/data/pet-evo-config.json`（归档 evoType 2/3 的前置形态 raceId/名称、`cmdEvoId`（作 `1022_1` 的 `evi`）与“仅进化/新获得或进化”类型），支持 `--config` / `--dictionary` 离线重建 | 手工归档工具（输出由 `check_data.py` 校验） |
| `scripts/fetch_h5_pet.py` | 离线归档/导出 | 官方精灵图鉴/头图归档抓取脚本（手工执行） | 手工归档工具（无独立离线测试） |

### 重点脚本说明

###  `scripts/aoqi-activity.py`

- 活动奖励接口包装：只读预览 / 显式 `--apply --activities` 领取固定奖励（五日目标、关注Bilibili、回归签到固定项、回归收集奖励、回归每日任务与兑换商店 `reback-task`（含可兑换精灵预览并标注 `ex
  changeType / prereqOwned / obtainableNow`，以及 `exchangeableGoods` 回归养成币/精灵币非精灵商品预览）、回归抽皮肤 `reback-skin`（TAB3 `1039_1_0` 预览
  皮肤任选 16 选项/代币/保底/进度与 Choice 进度选项/候选精灵 `eligiblePets`，固定进度奖 `1039_1_3` 可领，抽奖 `1039_1_1` 须显式 `--reback-skin-draw N`，
  皮肤任选大奖 `1039_1_2` 须已批准 `kind:select` 契约与 `--reback-skin-task / --reback-skin-option / --reback-skin-choice` 且写后回读，
  Choice 进度奖励须已批准 `kind:select` 契约与 `--reback-skin-progress-task / -index / -option / -choice`（精灵分支 `-pet`、多链 `-chain`）且写后回
  读 `pb` 与专属星迹点亮）、年费团队送豪礼 `qjfk` 预览（Material 选项显示可读名称/数量）与已开启档位校验，
  Material 自选按 1019_1 `{ai:5920,ci,ch:选项serverIndex,bi:100+index}` 且不发送 `pi` 领取并回读材料库存）；
  年费福利中心 `yp-draw`（抽年费）、`yp-forge`（试炼熔炉）、`yp-preorder`（年费预约）只读预览状态/进度；
  2027年费预热四期宝库 `yp-preview`（活动键 `yearpaypreview2026`，
  `1019_0/1019_1 ai=5919`）只读预览四币余额/今日与累计获取/16项宝库限购及强化项候选目标精灵 `eligiblePets`，
  显式 `--apply` 按已批准 `kind:select` 契约与 `--yp-preview-plan` / `--yp-preview-target index:petId[:raceId]` 执行普通材料批量与组合43/34强化兑换
  ，强化目标必须由拥有缓存解析出明确精灵名称/raceId/实例并写入 `guardChoice`，写前校验背包实际一致、写后回读；
  回归签到「指定精灵神运极品」、`qjfk` Strengthen/Material 档位与回归皮肤任选可凭已批准 `kind:select` 契约按 `--select-*` / `--qjfk-*` / `--reback-skin-*`
  领取并回读校验，其它任选仅标记 `needsSelect`，结果写仓库外

###  `scripts/aoqi-challenge-candidates.py`

- 只读可获取精灵收益排序：结合账号拥有/图鉴字典获得方式 birth/send/图鉴属性与本地关卡建模，
  按 `direct_challenge` 直接挑战、`evolution_challenge` 挑战进化、`event_evolution` 活动进化、`direct_claim` 直接领取/参与领取分类筛出未拥有候选，
  输出 `priorityScore`、`acquisitionType`、`canLocalConfirm`、`entry` 等；
  支持 `--claims-only` / `--evolutions-only` / `--acquisition-types`（仓库外 JSON；不验证活动在线状态、不发请求）

###  `scripts/aoqi-challenge-strategies.py`

- 官方通用挑战攻略 `normalchallengestrategies`（XT `1036_1 {id: teamId}`）只读包装与缺失精灵可获取性判定：解析 `ofl.ps` 槽位→`cl.id`→raceId、权威 `pet-evo-c
  onfig` 进化链族拥有判定（背包+仓库）与有向后代/前置关系、官方阵容映射账号实例 9 槽 `ps`（仓库实例列 `moveToPack`）；
  `build_claimable_pets_report` 结合节点 `mX`、当前地图 `curpo/curpg`、拥有快照与有向进化关系区分 `owned / already_obtained_evolved / locked / pas
  s_reward_pending / already_gained / needs_verification / direct_claim_available`，
  缺失精灵仅在 `PetOpen` 开启且未拥有目标或后续形态时输出 `directClaimAvailable` 与 `1022_1 {pi:-1,ri,evi,ch:0}`/节点领取提示；
  支持 `--team-id` 或 `--map-id --node --level-index`、`--raw` 离线回放、`--state` 判断当前状态；结果只写仓库外，不发送 `1036_5/6/7` 写命令

###  `scripts/aoqi-contract.py`

- 精灵契约兽绑定/解绑接口包装（`PJXExtension`）：`--op info` 只读读取背包+仓库契约关系与 `2_1_23` 是否契约过及材料状态；
  `--op bind/unbind` 默认只读预览，显式 `--apply --user-said` 才写入；
  bind 只走金币路线，按 `BattleConfig.getSummonDefine.price` 扣除已放材料金币价核算并校验金币余额，金币不足/未知或 `2_1_23` 失败直接阻断不自动用钻石补齐，
  按客户端顺序先发送缺失材料 `2_1_28 {si,ti,mi}` 再发送 `2_1_19 {serid,sedid,ud:false,p:"-1#-1"}`，任一前置失败立即停；
  unbind 按组合定义与双方等级>=50 选择 `2_1_20 {serid,sedid,ud:false}`，否则发送失效契约解绑 `2_1_24 {serid,sedid}`；写前重读状态、写后重读背包+仓库校验双方关系互相指向；
  结果只写仓库外 JSON

###  `scripts/aoqi-daily.py`

- 每日签到与每日/周活跃固定奖励接口包装：`--op info` 只读汇总 `SignGetPrize`（`1019_0 {ai:5784}`，
  `hs/t` 与奖励 `oo`）与 `TimelinessActExtension` 每日/周活跃奖励（`1008_20170623_dt_0`，`av/wav/bi/wbi`）；
  `--op sign` 默认预览，`--apply --user-said` 才发送 `1019_4 {ai:5784,name:"sign"}` 并回读 `hs/t`；
  `--op claim` 默认预览，显式 `--apply --user-said` 才领取固定奖励（`1019_1 {ai:5784,bi:11}` 签到第 11 天万变红星与今日/本周活跃档位 `1008_20170623_dt_1/2
  {ci,bi}`，`ci` 由页面 `ActUtil.getNewChangeSetId()` 生成），任选奖励仅列 `needsSelect` 不发送 `ch`；写前重读状态并重新规划、逐项写后回读，失败即停不重试，结果写仓库外

###  `scripts/aoqi-formation.py`

- 阵型方案管理接口包装（`PJXExtension`）：`--op list` 只读读取 `2_2_10 {}` 当前阵型、常规阵型与多方案阵型（含名称/等级/9 槽 `ps`/是否当前使用）；
  `--op switch` 按 `--formation-id` 与可选 `--plan` 匹配唯一目标并预览 `2_2_11 {id,p}`；
  `--op rename` 按 `--formation-id`、可选 `--plan` 与 `--name` 预览 `2_2_19 {id,p,n}`；
  写操作必须显式 `--apply --user-said`，写前重读并重新校验计划（多方案歧义、已是当前方案、空名/换行名直接阻断），写后回读当前阵型/当前方案或方案名称，`r=104` 映射敏感名称错误，失败即停不重试；结果写仓库外

###  `scripts/aoqi-mail.py`

- 邮件/离线附件接口包装（`MailBoxExtension`）：`--op info` 只读读取 `62_2 {}` 邮件列表并解析 `li/sn/tt/ct/st/rd/gt/gf` 与附件明细（`?` 补偿组、`_` 分隔）；
  `--op claim` 默认预览，`--apply --user-said` 才发送 `62_6 {lis,ci}`（`ci` 由页面 `ActUtil.getNewChangeSetId()` 生成）领取默认全部可领邮件或 `--mail
  -ids` 限定邮件，超过 100 封分批；`--op read` 发送 `62_4 {li}` 标记已读；`--op delete` 发送 `62_3 {lis}` 删除已读且无未领取附件的邮件（超过 40 封分批）；
  状态未知或附件无法解析直接阻断领取，写前重读并重新规划、逐项写后回读 `gt=true/rd=true/邮件消失`，回包 `lis` 部分领取/删除时标记 partial 并停止不重试，
  `$="1-1000"` 与错误码 10/11/13/14/15/17 映射提示；结果只写仓库外 JSON

###  `scripts/aoqi-pet-basic.py`

- 精灵基础操作接口包装（`PJXExtension`）：`--op info` 只读列出背包精灵血量/费用/跟随与金币；
  `--op heal` 按客户端公式 `sum(ceil(0.4*level*(maxHp-curHp)/maxHp))` 计算费用，VIP 走 `QiQiExtension` `27_4 {}`，
  VIP 周年或普通非 VIP 走 `2_1_17`（普通非 VIP 校验金币余额），写后逐只 `2_1_R {pi}` 回读 `chp>=maxHp`；
  `--op follow --pet-id` 发送 `2_1_12 {id}`（0 取消跟随），写后回读 `fpid` 与 `getCurFollowPetId()`；
  `--op rename --pet-id --name` 发送 `2_1_30 {petId,name}` 并 `2_1_R` 回读名称、`r=6` 映射违规字符；
  写操作默认只读预览，必须 `--apply --user-said`，写前重读并重新校验，失败即停不重试；结果只写仓库外 JSON

###  `scripts/aoqi-multiform.py`

- 精灵多形态切换接口包装（`PetSkinExtension`）：`--op info` 只读读取 `PetDataService.getMyPets(0,false)` 与 `MultipleFormPetService.getSwitchP
  etRaceIds(raceId)`（`MultipleFormPetConfig.FORM_CONF` 形态组），列出当前 `raceId` 与同组 `forms/formNames`；
  `--op switch --pet-id --target-race-id` 校验同组、非当前形态、非租借精灵后预览 `1020_1_0 {pi,ti}`；
  写操作必须 `--apply --user-said`，写前重读并重新规划，写后以 `2_1_R {pi}` 回包 `p.r` 与背包状态双重回读 `raceId == targetRaceId`，回读不一致或失败即停不重试；
  结果只写仓库外 JSON

###  `scripts/aoqi-vipgift.py`

- VIP 周/月礼包接口包装（`GiftBagExtension`）：`--op info` 只读读取 `VipService.myVipLevel` 并经 `33_3 {ids}` 查询周礼包（`[79,53,54,55,56,57,98]`
  ）与月礼包（`[58,58,58,58,58,58,99]`）的 `r` 状态（`1` 可领）；
  `--op claim --gift weekly|monthly|both` 默认只读预览（含 `skipped` 与月礼包 `myVipLevel>0` 条件），
  `--apply --user-said` 才逐项发送 `33_2 {id,ci}`（`ci` 由页面 `ActUtil.getNewChangeSetId()` 生成）；
  写前重读并重新规划、每项写后重新 `33_3` 回读 `r!=1`，服务端失败、回读不一致或部分成功即停不重试，结果只写仓库外 JSON

###  `scripts/aoqi-petskin.py`

- 精灵皮肤接口包装（`PetSkinExtension`）：`--op info` 只读发送 `1020_0` 读取皮肤组拥有/试用/分享状态，
  结合 `ChangePetSkinService.getAllPetSkins()`、`getSwitchSkinPetRaceIds(raceId,true)`、`ItemService.getMyItemQuantityById` 列出每
  个精灵可切换/试用/购买/兑换的皮肤；
  `--op switch --pet-id --skin-race-id` 发送 `1020_1 {pi,si}`（可切回本体）、`--op try` 发送 `1020_3 {pi,si}`、`--op buy` 发送 `1020_0_0 {
  si}`（校验钻石≥`price`）、`--op exchange` 发送 `1020_0_1 {si}`（校验兑换材料库存≥`num`）、`--op share` 发送 `1020_2 {si}`（仅已拥有且未领分享奖励）；
  合体海报、租借精灵、状态未知、余额/材料不足或未拥有均阻断；
  写操作必须 `--apply --user-said`，写前重读 `1020_0` 并重新规划，写后重新 `1020_0` 校验状态/扣减与 `2_1_R` 回读 `raceId`，失败即停不重试；结果只写仓库外 JSON

###  `scripts/aoqi-cultivate-pareto-auto.py`

- 按帕累托前沿自动逐项培养精灵（执行块按 priorityScore 降序调度，确定性培养项先于随机金币天赋且金币天赋固定最后；金币天赋默认目标值 900，已极品/已完美匹配或目标超上限跳过，回退或持平即停并跨轮缓存，达到即停；
  含源兽神觉升星/升阶、星轮点亮/突破/闪耀、元魂等级缺口与按快照槽数遍历元魂槽、专精选择/升级、装备空槽与已装备槽；
  多空装备槽/多兼容源兽贪心配对自动装配并同轮继续升星/突破，不自动吸收/替换，多空星神槽/多适配红星贪心配对自动穿戴并同轮继续升级；星轮点亮/闪耀结果回传 senior 后当轮复用，否则优先使用快照 senior；
  扫描 balances 预检金币天赋/星神/星轮金豆与突破石/元魂/专精/装备材料，不足时跳过且经验不足只探测 max；尝试次数受 `--max-attempts` 约束；默认持久化阻断缓存到仓库外 JSON，TTL 与余额指纹失效；
  `--rounds 0` 复用会话连续轮转，第二轮起按上轮写入 `pet_ids` 增量局部重扫并合并最新余额/星神目录，输出 preflight 聚合审计；`--pet-ids` 只培养指定实例；
  多精灵前沿按可行动动作数与最高 priorityScore 加权分配 `--max-actions`，支持 `--pet-action-cap` 覆盖；默认 `--max-actions 20` 短批次；
  每个动作向 stderr 输出带耗时进度并原子写检查点，SIGINT/SIGTERM 在当前动作后停止并保存部分结果）

###  `scripts/aoqi-league-shop.py`

- 联盟商店（统一商店框架 serverId=6，`eternalbattlefieldexchangeshop`，
  活动 1792）接口包装：只读 `si6` 与 `LeagueService.myMemberInfo._contributionCoin`，
  按 `si6.ulv` 校验联盟建筑解锁、按 `limit` 周期读取 `biX.{dl,wl,ml,pl,tl,sl}`；
  支持 `BatchMaterial` / `Choice`（含任选已获得阻断）/ `CommonEnhancePrize`（源兽升1阶 type92、元魂觉醒 type44 带 `x/y`）；
  默认只读预览，`--apply` 需已批准 `kind:select` 契约 `--task` 与 `--user-said`，写前刷新拥有缓存并逐笔门禁、写前重读、写后回读限购/个人贡献币/目标养成或库存，失败即停不重试，结果写仓库外

###  `scripts/aoqi-honor-medal.py`

- 荣誉勋章/成就奖励接口包装（`HonorMedalService` XT `131_1/131_2/131_3`）：`--op info` 只读汇总荣誉值 `s1..s4`、当前荣誉等级、可领荣誉等级奖励与可领成就等级；
  `--op claim-achievement --achievement-id` 发送 `131_2 {t:<成就id>[,pi:<皮肤/精灵奖励id>]}` 领取下一档已达成成就奖励；
  `--op claim-level --level` 发送 `131_3 {lv:<荣誉等级>[,pi:<皮肤/精灵奖励id>]}`；静态配置 `scripts/data/honor-medal.json`；
  写操作必须 `--apply --user-said`，写前重读并重新规划、写后重新 `131_1` 回读校验已领等级/荣誉增量/`tsgrec`，未达成、已领取、离线成就或无奖励等级阻断，失败即停不重试；结果只写仓库外

###  `scripts/aoqi-newbietraining-lineup.py`

- 逐梦之途离线阵容候选算法（纯只读、不连接游戏）：读取仓库外 `aoqi-owned.json` 与可选敌队 JSON（`--enemy-team`），按战力与属性克制收益/被克制风险打分，
  生成九槽位 `ps` 候选（均衡/纯战力/克制优先、敌方主属性克制锁、替补变体）；`--summon-pair 召唤师实例id:召唤兽实例id` 启用 7 人阵（召唤师 2 号位、召唤兽 3 号位，槽位 4/7 留 0；
  缺一、与 `--exclude-ids` 冲突或与快照 `summonerId` 不一致直接报错）；快照中 `summonerId>0` 的契约兽未显式配对时自动排除，`--exclude-ids` 仍可排除其它实例；
  `--include-ids` 强制低战力机制精灵进入候选，`--require-attr 神暗:4`（可逗号分隔多项）约束上阵属性人数下限，缺失/冲突/不可满足直接报错；
  输出为启发式候选排序，不保证必胜，结果默认写仓库外 `aoqi-newbietraining-lineup.json`，可交给 `aoqi-newbietraining.py --lineup-file`

###  `scripts/aoqi-newbietraining-loop.py`

- 逐梦之途挑战失败单命令自动闭环：同一 `AQLibClient` 会话内顺序完成挑战→失败落盘→优先只读查询官方通用挑战攻略 `1036_1`（拥有齐全则映射实例/取回仓库精灵/写阵并继续挑战；
  缺 `evoType=3` 可直接新获得精灵时以 `strategy-missing-pet-direct-claimable` 停下提示用户确认领取，不代发领取，
  不先报缺精灵或进回退）→无可用攻略时同步 fallback 校准→`sim/replay_gate.py` 门禁（己方进场生命不符时定点刷新面板）→带缓存求解→多 seed 并行确认→sid 映射实例与写阵回读→继续挑战；
  每步 stderr `[progress +Xs]` 与仓库外 `loop-state.json` 检查点，只读/写阵/挑战均以 `--user-said` 记录用户原话；
  同一小关同一阵容已结算战败默认连续刷关 `--same-lineup-tries`（默认 10）次，中途获胜即停，刷满仍败才进入校准换阵；仅无解/回放门禁不一致/缺数据/掉线/停服/凭据失效/用户中断等硬阻塞停止；
  相同输入命中 `solve-cache.json` 复用求解；
  `--summon-pair 召唤师实例id:契约兽实例id` 校验快照 `summonerId/summonedId` 双向一致并解析玩家版模型 sid，
  按有效 `--slots+1`（默认 7）传 solve/confirm、按配对映射背包实例并在写阵前校验契约槽位，配对配置纳入缓存键

###  `scripts/aoqi-newbietraining-fallback.py`

- 逐梦之途挑战失败（直接单次 `br.win != 0` 自动触发或 `auto-challenge` 的 `stopReason=battle-lost`）后的本地模拟回退：读取 `stopContext` 定位失败关卡，
  优先加载 `sim/stages/<stageId>.json` 并用服务端战斗日志校准敌方生命/起始气势，缺本地关卡时由敌队 `pose` + 失败场次 `br` 生成仓库外关卡草稿；
  本地模型/候选池/实际面板齐全时调用 `sim/solve.py --stage-file` 求解，缺模型或缺少账号模拟输入时列出 `missingModels`/`missingLocalInputs` 并返回码 3，
  返回码 3 只是中间状态：缺模型必须按官方技能原文补充建模并导出后再求解，缺面板先刷新面板，不得停止；敌方进场生命按引擎 `battle_start` 后 `max_hp` 线性反推面板（不把光环/生命倍率重复叠加）；
  `--no-solve` 只准备关卡，输出只写仓库外；`--summon-pair 召唤师模型sid:契约兽模型sid` 透传 `sim/solve.py` 并自动把上阵数 +1

###  `scripts/aoqi-newbietraining.py`

- 主线「逐梦之途」活动 `newbietraining`（ACT_ID 5545）接口包装：`1034_2_*` 全量命令；
  默认只读预览 `--op info` / `--op claimable`（输出 `claimablePets` 报告与 `directClaimablePets`，
  按 `mX`+`curpo/curpg`+有向进化关系区分已拥有/后续形态已拥有/pass_reward_pending/已领取/需核验/可直接领取）/ `--op auto-challenge` / `--op strategy`（只读 `
  1036_1` 官方攻略，同 `aoqi-challenge-strategies.py` 解析与缺失精灵可直接新获得判定）；
  `PetOpen` 奖励按 `pet-evo-config.evoType` 标注，`evoType=3` 输出 `directNewGain=true` 与“可直接新获得”文案；
  `--op claim-tasks` 默认只读列出已完成未领取固定任务奖励，`--apply --user-said` 才批量调用 `1034_2_21`；
  `--op auto-challenge` 按 `scripts/data/newbietraining-stages.json` 地图/节点顺序推进，优先 `quick-pass`，
  `-8/-9` 时按关卡类型回退 `challenge`/`challenge-boss`，助力关（`levelType=3`）快速通过失败后走 `try-use-pass`（`1034_2_7`，
  payload 合并当前阵型 `toServerObj()`），开宝箱并领取带奖励节点的 `pass-reward`；
  `--max-nodes N` 限制单次最多处理的未通关节点数（按节点边界退出，结果含 `batchLimitReached`），用于短批次推进；
  同一小关同一阵容已结算战败默认连续刷关 `--same-lineup-tries`（默认 10）次，中途获胜即停，刷满仍败才切换下一候选阵或判定 `battle-lost`；
  直接单次 `challenge` / `challenge-boss` / `try-use-pass --apply` 同样默认原阵最多连发 10 次并在结果 `battleAttempts` 记录每场 `battleId/battleWi
  n`；可选 `--lineup-file` 读取离线阵容候选，首次战斗前写入候选 0、每套候选阵刷满次数后自动切换下一候选重试同一小关（`--max-lineup-tries` 限制候选数）；
  相邻实战由 `--battle-interval-ms`（默认 6000）节流，回包无 `br`（未结算/挑战过频）时不轮换阵容，同阵最多重试 `--battle-retry-limit`（默认 3）次；
  战斗回包同时带 `br` 时按 `br.win` 识别胜负（0 胜 / 1 负），`r=-6`/`$` 不覆盖战斗结果；
  `--op set-formation --ps <9槽阵型> [--hero-skill N] [--psychics-skill N] [--affix 0..9]` 默认只读预览阵型写入、`--apply --user-said` 才写
  入指定阵型/英雄技/通灵战术技/阵法属性并回读校验，回读不一致时输出 `formationDiff`（丢弃/多出槽位与宠物 id）并提示当前阵型可能已部分变更；
  `set-formation` 与 `auto-challenge --lineup-file` 在连接游戏前按 `--owned`（默认仓库外 `../aoqi-owned.json`）校验阵型/候选，
  阻断契约兽（宠物对象 `summonerId>0`）单独上阵、召唤师不在 2 号位或契约兽不在 3 号位；
  `auto-challenge --lineup-file` 也支持 `--hero-skill` / `--psychics-skill` / `--affix`，每次换候选阵都显式带上这些配置并在步骤中记录回读值，
  避免换阵时把英雄技或阵法属性静默清空；写前读状态、写后回读 `1034_2_0`；
  新增只读 `--op enemy-team`（`--team-id` 或 `--map-id --node --level-index` 解析关卡 `typeParams`），
  输出含 `pose`/`ps`/`heroSkill` 的敌队 JSON 可直接交给离线阵容脚本 `--enemy-team`；
  `--battle-log-dir <仓库外目录>` 可把每场实战 `br` 落盘为逐回合日志（`battle-<seq>-<bi>.json`）；
  直接单次 `challenge` / `challenge-boss` / `try-use-pass --apply` 返回 `br.win != 0` 时自动写入 `battleLost=true`、`stopReason=battle-
  lost`、`stopContext`、`battleLogPath`、`enemyTeamPath` 并调用 `aoqi-newbietraining-fallback.py` 做本地模拟校准；
  回退完成不是流程终点，按主 SKILL「挑战失败不得停止」继续用背包内可上阵候选（排除仓库/租赁与契约兽）求解、多 seed confirm 确认、回读阵型并再次挑战，直到通关或硬阻塞；
  `--fallback-mode background|sync|none` 控制直接单次挑战失败后的回退方式（默认 background：失败结果与战报落盘后立即退出并输出进度，不阻塞外层超时；sync 保留同步等待；
  none 跳过），`fallback` 记录状态与输出路径；`auto-challenge` 的 `battle-lost` 结果同样记录 `stopContext`（地图/节点/关卡/敌队 id），供回退脚本进入本地模拟；结果写仓库外

###  `scripts/aoqi-pet-dict.py`

- 精灵图鉴获得方式只读查询：按 `--race-id` / `--name` 读取 H5 图鉴字典缓存，
  输出 `birth/send`、入口动作（`arrow_*` 对应 `PetEvoPanelManager.tryEvoByPetDictionaryData -> toShowNewAct(entryActivity, showEvolve
  Panel)`）、获取方式分类、官方进化前置与账号拥有情况；
  `--cdp` / `--headless` 只读核验线上图鉴字典与 `ActUtil.actIsOnline(entryActivity)`，支持 `--raw-probe` 离线回放，
  区分 `entry_offline`（入口活动不在线）、`entry_online_unverified`（入口在线但领取/PetOpen 未核验）、`already_owned`、`no_entry`、`unverified_local`；
  `evoType=1/3` 仅标注配置允许直接新获得，`petOpenVerified=false` 且 `directNewGainReady=null`，不发送 `1022_1`/领取写请求

###  `scripts/aoqi-pet-evo.py`

- 精灵进化/新获得接口包装（XT `1022_1` `{ci,pi,ri,evi,ch}`）：默认只读预览，
  读官方 `docs/data/pet-evo-config.json` 校验 `evoType / requiredRaces / cmdEvoId`（`evi` 默认官方值）：`evoType=2` 仅放入前置进化，
  `evoType=3` 有前置优先进化、无前置或显式 `--pi -1` 发送 `pi=-1,ch:0` 直接新获得（需 `PetOpen` 已开启），`evoType=1` 仅直接新获得；
  前置在仓库时自动 `sendPet2Package` 取回背包；
  显式 `--apply --user-said` 才写入，写前用 `aoqi-preclaim-refresh.py` 实时刷新拥有缓存，写后重读背包+仓库校验（直接新获得核对目标数量增加）；输出仓库外 JSON 并带 `timings`

###  `scripts/aoqi-reback-exchange-apply.py`

- 回归兑换商店兑换+进化接口包装：默认只读预览；
  `--apply --task <已批准kind:select契约> --user-said <原话> --items <index,...>` 才发送 `1008_20260313_es_1` 兑换与 `1022_1` 进化；
  写前刷新拥有缓存；
  支持 PetOpen/PetGain/BatchMaterial（`--qty`）/CommonEnhancePrize（`--pet-id` 或 `--pet-race` 指定背包候选精灵，写前与写后校验养成组合），不支持 Choice；
  逐笔发送、失败即停不重试，回读兑换商店/代币/背包/仓库校验，结果写仓库外

###  `scripts/aoqi-relation.py`

- 精灵羁绊/团队（`RelationService` / `RelationClient`，XT `2_43_1..4`）接口包装：`--op info` 默认只读读取团队点数、阶段、成员激活与战力验证状态并列出背包匹配精灵；
  `--op activate` / `verify-zdl` 默认只读预览，显式 `--apply --user-said` 才发 `2_43_2 {pids}` / `2_43_3 {pids}`，写前检查成员在背包、已激活/战力门槛，
  写后重读 `2_43_1` 回读校验；`--op claim-phase --phase N` 领阶段奖励（仅阶段 4 起有奖励，`2_43_4 {ti,index}`），默认只读预览；
  `--team-id 70` 为「[灵初]伟大航路团队」；无头启动 `settle_sec=0` 并在页内等待服务就绪、`--team-id` 命中即停止扫描，输出含 `timings`；结果只写仓库外，失败即停

## 目录与模拟器

| 路径 | 用途 |
| --- | --- |
| `guides/` | Markdown 攻略：新手、精灵与养成、PVE、PVP |
| `docs/` | GitHub Pages 静态站与生成数据（`docs/data/`） |
| `sim/engine.py` | 固定种子概率战斗引擎与技能 op 集合 |
| `sim/models/<sid>.json` | 每只精灵一份独立模型文件 |
| `sim/stages/<stage>.json` | 关卡敌阵、规则、面板、模式（不含我方布阵或结论） |
| `sim/solve.py` | 布阵爬山求解器，支持外部候选池、实际面板、星神槽位、星轨闪耀与初始 flag；`--stargod-search` / `--astrolabe-search` 可分别搜索星神槽位与星轨闪耀选择（均默认关闭，同时开启自动走交替联合搜索），`--battle-seeds` 可做最终候选多 seed 复评，`--seed-jobs` 并行复评进程数；`--summon-pair 召唤师sid:契约兽sid` 自动补入契约兽、固定 cell1=召唤师/cell2=契约兽并锁定搜索邻居/扰动/交叉，未显式 `--slots` 时上阵数为 `own_slots+1` |
| `sim/stargod.py` | 星神模拟口径：己方属性已含在实际面板，按官方等级表接入开局气势与概率属性；星神副本池/重分配校验与审计 |
| `sim/enemy_build.py` | 敌方养成审计：汇总 `enemy_panel` 与战斗日志 `enemy_inference` 的采用字段、来源、样本数与 `unmodeled` 缺口，不做满配假设 |
| `sim/loadout.py` | 星轨（天迹星轮）与元魂等阶配置输出；星轨候选空间、方案替换 effects、合法性与审计 |
| `sim/confirm.py` | 多关本地确认门禁与结构化判定；`--battle-seeds` 多 seed 复评，`--jobs` 单进程内并行进程数；`--summon-pair 召唤师sid:契约兽sid [--slots N]` 补入契约兽并强制配对双方上阵且固定 cell1/cell2 |
| `sim/replay_gate.py` | 服务端战报回放门禁（初始气势/契约复生/进场生命/结果与主行动序列），退出码 0 通过 / 2 不一致 / 1 输入错误 |
| `tests/README.md` | 测试分层、主题说明与单独运行命令 |
