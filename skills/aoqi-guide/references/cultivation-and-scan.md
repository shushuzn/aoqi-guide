# 培养与扫描

返回主文档：[SKILL.md](../SKILL.md)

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
- `--op levelup`：`--type` 支持 `one` / `ten` / `max`；走 `PetExpPoolService.getInfo`（等待回调）→ `getMyExp` → `PetDataService.getPetExpByRaceIdAndLevel` 计算消耗 → `PetExpPoolService.levelUp` → 回读 `getMyPets` 与经验池余额。带 `--auto-convert-exp` 时，若经验池不足，先按经验果目录（含 `switchExp` 单颗经验值）生成转换计划并转经验池，再执行升级；
  默认不自动转换。
- `--op exp-convert`：无需 `--pet`；只读读取全部经验果库存与经验池余额，按 `switchExp` 从大到小贪心选择整颗经验果凑够 `--exp-need` 目标经验（省略时转换全部可用经验果）；显式 `--apply` 才调用 `PetExpPoolService.switchExp`（协议 `2_45_1`，`{cv:"id:count#..."}`），写入后回读经验池增量与各经验果库存扣减，任何不一致或读取失败都阻断并报错。`aoqi-cultivate-pareto-auto.py` 的 `levelup` 已启用自动转换。
- `--op talent`：默认金币天赋培养，走 `PJXExtension` 的 `2_1_15_0` 读今日次数、`2_1_14 {id}` 写入；每次写入前检查满天赋、今日次数与金币余额，服务端 `r=2/3`（今日已疲惫）或 `r=35` 只汇报一次不重试；写入后回读天赋战力、金币余额与今日次数。**金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币；自动培养脚本目标天赋值默认固定为 900，当前天赋值低于 900 时才执行金币培养，达到目标后立即停止（`--talent-target` 可显式覆盖目标值）；
  扫描同步记录 `gift` 与 `isGiftPerfect / isGiftMaxMatch / isGiftMaxLevel / hadOpenHigherGift`，自动培养在 `isGiftPerfect` 或 `isGiftMaxMatch` 为真时跳过金币随机重随，
    目标超过 `maxGiftPower` 时也跳过；仅在用户明确点名时单次执行，不得无目标循环追练。**`--talent-action star-exchange` 走 `2_1_27 {pi,ud:true,dp:"来源属性#目标属性"}`，读取
    `petBuild.pro_gifted.starsSequence`（12 项星能序列，
  索引即属性编号），要求来源属性星数 ≥2、目标属性未满 6 星且来源≠目标，按 `ASSIGN_STAR_ENERGY_DIAMOND` 检查钻石余额（MoneyService 2），写入后回读 `starsSequence` 来源 -1、目标 +1 与钻石扣减；`--talent-action star-recombine` 走 `2_1_27 {pi,ud:false}`，检查金币余额（1000），写入后回读星能序列与金币扣减，不按固定序列变化断言。
- `--op stargod`：星神槽升级，`--slot 0-7` + `--stargod-mode step|max`，走 `2_4_2 {pi,slotId,type}`（type=1 升一级 / 2 升满）；只允许已解锁槽位，成本按 `SLOTS_UPGRADE_COST` 累加、消耗 `微灵星元`（item 90）；服务端拒绝不重试，写入后回读槽等级、星神战力与道具余额。`--stargod-action equip|unload` 走 `2_4_E {pi,si,sl}` / `2_4_F {pi,sl}`，穿戴必填 `--stargod-define-id`；
  校验槽位解锁、库存、`starGodUniquePack`、万变格与 `changeable` 匹配、同类型重复、不可降到低品质及职业限制，万变星神格不可卸下；写入后回读槽位定义、星神/旧星神库存与战力。
- `--op starwheel`：星轮点亮，`--chain <链编号>` 可选（默认第一条仍有未点亮星迹的链），走 `2_42_1 {pi,i}`；从 `petAstrolabeStr`（`|` 分链、`#` 分链内星迹）定位下一条未点亮星迹，经 `AstrolabeService.getTraceDefine` 读取增益与 `lightUpCostMaterials`，检查金豆（MoneyService 33）与聚星石/聚星精华（ItemService）等材料余额；服务端拒绝不重试，写入后回读点亮数、战力与材料余额。
  `--starwheel-action twinkle` 走 `2_42_2 {pi,pos}`，`--starwheel-twinkle-chains` 指定链编号，校验每链资深星迹已点亮、数量不超过闪耀上限且不重复设置；`--starwheel-action breakthrough` 走 `2_42_5 {pi}`，要求 `isCanAstrolabeBreakthrough`、未突破、所有非专属星迹已点亮，并按 `astrolabeBreakCosts` 检查突破材料；
  写入后回读闪耀链 / 突破状态、战力与材料扣减。
- `--op source`：源兽神觉升级，`--source-part star|stage` + `--source-mode step|max`；升星走 `2_44_1 {petId,type,toLevel}`（type=0 单级 / 1 升满），升阶走 `2_44_2 {petId,type,sourceIds,toLevel}`（目标未满时 type=2 指定 toLevel，目标为满阶时 type=1、toLevel=0）；
  按 `SacredEquipmentService.getStarUpgradeMaterial(planId,level)` / `getStageUpgradeMaterial(defineId,planId,level)` 汇总消耗，
  普通材料查 ItemService / MoneyService 余额，`24:*` 源兽材料在页面内过滤 `Equipment4PetService.getAllEquipmentArr()` 库存（避开接口桥接 500 条截断）并按等级、id 升序选 `sourceIds`；服务端拒绝不重试，写入后回读星级/阶数、战力与材料库存扣减。
- `--op badge`：元魂养成，`--slot <元魂槽编号>` + `--badge-action upgrade|activate`；升级走 `2_40_1 {x,y:0,pi}`（每次一级），觉醒走 `2_40_2 {x,y:1,pi}`；从 `petBadge.slots` 读取职业与觉醒状态，经 `PetBadgeService.getBadgeJobDefine(jobId)` / `getBadgeExclusiveDefine(exclusiveId)` 读取下一级 `materialStrToUpgrade` 或觉醒 `materialStrToActivate`，
  检查金币（MoneyService 1）/ 经验元魂（ItemService 1384）等余额；无觉醒效果、已觉醒或满级直接阻断；服务端拒绝不重试，写入后回读元魂等级、觉醒状态、战力与材料扣减。
- `--op proficient`：专精选择 / 升级，`--proficient-action select|upgrade`；选择走 `2_1_U {pi,npi,ut}`，只允许精灵种族 `suitProficient` 列表内编号，切换时 `--proficient-keep-level` 置 `ut=true` 并按 `Cost_Keep` 检查潜能果（item 1098）；升级走 `2_1_V {pi,sf}`，按当前等级从页面同源配置 `config/proficient/proficientinfo.json` 的 `upgrade` /
  `steady` 消耗组读取潜能果与金币消耗（`--proficient-mode normal|steady` 对应 `sf`）；
  未选择、未配置可选专精、已满级、材料不足直接阻断；升级结果可能升降或不变，写入后回读专精编号、等级、专精战力与材料扣减。
- `--op equipment`：装备（源兽）装配 / 吸收经验 / 突破 / 升星，`--equipment-action equip|absorb|breakthrough|levelup`；装配走 `2_32_2 {pi,sti,dpi,lvl}`，`--equipment-define-id` 必填，`--equipment-level` 省略时选仓库中该源兽的最高星级，校验 `canEquip` / 专属适配与仓库库存，同种源兽不能替换为不高于当前星级，替换按 `E4P_ReplaceConfig` 检查金豆（MoneyService 33，
  材料键 `8:33`）；吸收经验走 `2_32_7 {pi,sti,eps}`，`--equipment-materials` 必填（逗号分隔 `defineId:level,...`，`eps` 为对应字符串数组），读取
    `config/equipment4pet/e4p_provideexpinfos.json` 按 provideType 计算可提供经验，校验仓库库存、`canAbsorbed` 与待吸收源兽星级不高于当前装备星级，允许部分吸收并预览剩余经验；突破走
    `2_32_10 {pi,si,oks:false}`，检查当前装备 `canBreakThrough(pet)` 与目标 `idAfterBreak`，
  按 `breakCostStoneNum` 检查突破石（ItemService 1350，材料键 `4:1350`）消耗；升星走 `2_32_3 {pi,sti}`，读取页面同源配置 `config/equipment4pet/e4p_needexpinfos.json`，要求当前经验达到下一星门槛并按配置检查金豆消耗；槽位非法、不可装备、仓库缺少、空槽、未满经验、满星、不满足突破条件、材料不足、已满经验仍吸收直接阻断；服务端拒绝不重试，写入后回读槽位装备定义、星级经验、仓库库存与材料扣减。
- 只读配置（等级经验表 `PetDataService.getPetExpByRaceIdAndLevel`、星迹定义 `AstrolabeService.getTraceDefine`、元魂职业/觉醒定义、专精配置与候选、装备升星与源兽经验配置）在进程内按参数缓存，异常或空结果不缓存，`clear_static_caches()` 可清空缓存。`scripts/aoqi-api.py` 的 `AQLibClient.call_batch` 支持在一次页面调用内顺序执行 service 与 XT 子请求（桥接 `action=xt` 与 `batch`）；
  装备/源兽定义拆分为 `read_equipment_static_info(defineId)` 静态缓存与按宠物实时查询的专属适配/可突破判定，`read_equipment_info` 合并两部分；天赋、天赋双星、等级及星轮/星迹/元魂/专精/装备任务的写前与写后组合读取精灵、货币、材料余额与天赋次数，客户端不支持 `call_batch` 或任一子请求失败时回退逐项读取，原有回读校验保持不变。
- 默认不带 `--apply` 不会调用写接口。满级、经验池/金币/材料/同名源兽/元魂材料不足/无觉醒效果或已觉醒/专精未选择或不在可选列表/潜能果不足/装备槽位非法或不可装备/仓库缺少目标源兽/经验未满/满星/金豆不足、服务未就绪或写入后回读不一致都会返回非 0；结果只写仓库外（默认 `../aoqi-cultivate.json`）。

## 精灵培养帕累托前沿

- 用户要求按帕累托优先培养精灵时，先用 `aoqi-cultivation-scan.py` 只读采集最新两个时代的实际培养状态（含星神目录 `stargodCatalog`、账号余额 `balances`、精灵职业 `jobs`、`starGodUniquePack` 与源兽候选 `equipmentType`），再交给 `aoqi-cultivate-pareto.py` 计算非支配前沿：
  ```bash
  python3 scripts/aoqi-cultivation-scan.py --headless --chromium /usr/local/bin/chromium \
      --out ../aoqi-cultivation-state.json
  python3 scripts/aoqi-cultivate-pareto.py --state ../aoqi-cultivation-state.json \
      --out ../aoqi-cultivate-pareto.json
  ```
- 目标向量最大化当前战力、`powerBreakdown` 可达子系统剩余战力缺口总和、归一化子系统覆盖缺口（未点亮星迹占比 + 可突破未突破星轮 + 源兽神觉星级/阶数缺口占比 + 元魂等级缺口占比 + 未觉醒元魂专属占比）；`power_gap` 的星神项按已解锁槽位的品质/等级战力表计算，锁定槽位不计入可达缺口，天赋已极品/完美匹配时天赋缺口置零，空装备系统不计装备缺口；原始缺口保留在 `details.powerGapsRaw`。先求帕累托前沿，再按当前战力优先做 tie-break。
  按精灵名 `[时代]` 前缀识别时代，输出各时代统计 `eraSummary`（含 `eligibleCount / excludedCount / excludedByReason`）与同名跨时代选择 `crossEraSameBase`。默认 `--era-priority latest` 按官方进化链过滤：读取 `docs/data/pet-evo-config.json` 的 `requiredRaces` 并结合 `spirits-h5.json` 的 `evoPath` 建立进化关系，账号已拥有进化后代则排除前位（`evolutionPredecessor`）；
  没有灵初版本的精灵保留其最高已有时代形态，不同并行进化分支都保留；同 `raceId` 重复实例默认 `--instance-policy best` 只留养成度最高的一只（`duplicateInstance`），`--instance-policy all` 可全部保留；缺少官方进化关系的精灵标 `lineageUnknown` 并保留候选、在 `lineageWarnings` 提示；输出 `lineages` 汇总每条进化链的保留形态、前沿与淘汰原因。只有显式 `--era-priority all` 才不做过滤纳入全部记录。
  培养状态缓存默认有效期 30 分钟（`--max-state-age-minutes`），过期时拒绝计算并提示重跑扫描，只有显式 `--allow-stale` 才放行。每个动作带 `expectedPowerGain / estimatedCost / costUnit / efficiency / priorityScore / feasible` 成本收益字段并输出 `priorityActions`；扫描余额不足时天赋金币动作与星神微灵星元升级动作不进入 `nextActions` 并写入 `details.preflightBlocked`。
  星神空槽按星神目录、库存、职业排除、专用背包与同类型已装备规则筛候选写入 `details.stargodCandidates`（不含万变槽）；多个空普通槽与多个适配红星按库存/defineId 贪心配对，写入 `details.stargodEquipTargets`
    （单一目标时同时保留 `details.stargodEquipTarget`）并生成逐槽只读 equip 预览。源兽仓库候选过滤 `equipmentType` 非 0 或库存为 0 的条目，多个空装备槽与多个兼容源兽按最高星级贪心配对，写入
    `details.equipmentEquipTargets`（单一目标时保留 `details.equipmentEquipTarget`）并生成逐槽 equip 预览；
  星神已升级槽位按品质表单位星元收益排序输出 `priorityActions`，`nextActions` 覆盖等级/天赋/多星神槽/星轮点亮与突破与闪耀/源兽升星升阶/元魂升级觉醒/专精/装备空槽与已装备槽全部动作并带 `priorityScore`。输出仅给出每只前沿精灵的只读预览命令，不自动加 `--apply`；写入必须由用户点名方案后执行。用户在明确要求“自动培养直到材料耗尽或培养完毕”后，才可运行 `scripts/aoqi-cultivate-pareto-auto.py --apply`，按前沿顺序逐项调用既有培养接口，涵盖等级、星神槽、
  星轮点亮/闪耀/突破、源兽神觉升星与升阶、元魂升级/觉醒、专精选择/升级、装备升星/突破；星轮突破按快照/动作尝试，快照 `canBreakthrough=true` 且未突破时，无未点亮星迹（或快照缺少 `slotCount`/`lightedCount`）仍会执行尝试，已有未点亮星迹时预检跳过，元魂槽按快照 `slotLength` 遍历并跳过已知满级/无专属槽位，源兽神觉升星/升阶先尝试一次 `max` 升满、材料不足时回退 `step` 循环，星轮闪耀已达到 `maxTwinkleCounts` 时跳过实时读取；
  金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币，自动培养默认目标天赋值为 900（`--talent-target` 可显式覆盖目标值），排在确定性培养项之后执行，扫描的完美/匹配标志为真时跳过金币重随，
    且每次重随未严格提升当前天赋战力（回退或持平）时立即停止并把原因写入跨轮阻断缓存，当前值达到 900 后停止；单项被条件/材料阻断即停止该项并继续下一项；多精灵前沿按可行动精灵保底 1 个动作、剩余预算按可行动动作数与最高 `priorityScore` 加权分配
    `--max-actions`，结果写 `petActionCaps`，并支持 `--pet-action-cap` 显式覆盖；
  显式 `--pet-ids` 模式不启用自动分配；自动培养执行前按扫描 `balances` 预检金币天赋、星神微灵星元、星轮金豆与聚星石/聚星精华（`2076`/`2078` 同时为 0 时跳过点亮）、星轮突破石与已点亮星迹数（未全部点亮时跳过突破）、元魂材料、专精潜能果与金币、装备金豆与突破石，不足时直接跳过并写入 `preflightSkipped / preflightBlocks`，不再调用接口探测；扫描 `readBalances` 合并源兽下一级升星/
    升阶、元魂升级/觉醒消耗引用的材料 id，并用 `Equipment4PetService.getAllEquipmentArr()` 统计 type 24 源兽库存写入 `balances.sourceItems`；
  扫描对源兽升星/升阶材料与元魂职业定义做页面内跨精灵缓存，装备槽位补充 `defineId/curExp`，元魂槽位补充 `nextUpgradeMaterial`；星轮点亮按下一未点亮星迹 `defineId` 的 `lightUpCostMaterials` 精确预检并随点亮更新本地快照下一槽位，源兽按快照 `nextStarCost / nextStageCost`、元魂升级/觉醒按 `nextUpgradeMaterial/materialStrToActivate` 检查缺口，装备升星按升星配置 `costGoldBeen` 与当前 `curExp`、
  装备突破按静态 `breakCostStoneNum` 检查缺口，星神逐级升级后按 `delta.slotLevel` 更新等级与下一步成本（`starItemBalance` 同步扣减 item 90）；每个动作成功后按返回 `delta` 扣减同轮本地余额（不改写状态文件快照），星神/星轮/元魂/专精/装备/天赋循环每次迭代重新校验余额；星轮点亮回传 `delta.lightedCount` 时当轮累加快照 `lightedCount` 后再判断突破；等级经验不足（`经验` + `不足`/`已满级`）时只探测一次 `max` 就停止，不再依次探测 `ten/one`；
  执行块按 `priorityScore` 降序调度，金币天赋固定最后。星神/装备多目标穿戴成功后立即更新本地快照槽位并在同轮继续升级/突破；带动作上限并只写仓库外结果。默认 `--rounds 1` 只跑一轮；需要连续推进时传 `--rounds 0`，脚本复用同一浏览器会话逐轮“实时扫描 → 求前沿 → 培养”，直到某轮没有实际写入（材料耗尽/培养完毕/全部被阻断）或跨轮累计动作达到 `--max-actions`（硬上限 20 轮）。同一会话内会缓存“材料不足/已满级/已觉醒/今日上限”等持久阻断，后续轮次直接跳过重复探测；
  阻断缓存默认持久化到仓库外 `aoqi-cultivate-blocked-cache.json`（schema `aoqi-cultivate-blocked-cache/2`，`--blocked-cache` 可改路径，空字符串禁用；TTL 默认 24 小时 `--blocked-cache-ttl-hours`），条目按 `kind` 区分 `permanent`（已满级/已觉醒/今日上限等状态类，余额变化不失效）与 `resource`（材料/金币不足，扫描余额指纹变化时只失效此类）；
  超时/异常/回读不一致及“星迹未点亮”等可能随本轮其他动作变化的条件不缓存。第二轮起只按上一轮实际写入的 `pet_ids` 做增量局部重扫，再把最新余额与星神目录合并回上一轮状态，并把重扫精灵排在前沿前面优先继续处理；apply 模式某轮零写入时在结果与该轮摘要的
    `stopReasons` 写入“本轮无可执行写入（预检跳过 N，阻断缓存跳过 M，尝试 K 次未写入）”；跨轮累计尝试次数受 `--max-attempts` 限制（0 时自动取 `max(20, max-actions*3)`），结果与每轮摘要输出
    `attemptCount / maxAttempts / preflightSkipped / preflightBlocks` 聚合审计。
  星神槽优先从培养快照判断已解锁且未满级的槽位，不再逐只实时读取槽位列表。`aoqi-cultivate.py` 的精灵读取优先 `PetDataService.getMyPetByPetId` 单只查询（异常或返回不匹配时回退 `getMyPets` 整包），材料数量通过一次 `eval` 批量读取货币与道具库存并缓存材料名称，写前/写后循环共用 `read_materials / read_plan_materials`。自动流程每轮实时扫描并校验时间戳；默认按短批次执行（`--max-actions` 默认 20），每个动作向 stderr 实时打印耗时/结果并原子写入检查点，
  收到 SIGINT/SIGTERM 会在当前动作结束后保存部分结果；需要针对任务目标时用 `--pet-ids <实例id,...>` 只培养指定精灵（可包含不在前沿中的目标）。装备对已装备槽只执行升星与突破，不自动吸收仓库源兽或替换已有装备；扫描新增源兽仓库候选，多个未装备的已解锁槽位与多个兼容源兽按最高星级贪心配对自动装配（逐槽写入 actions 并在写后回读校验），无适配候选时只写 `details.equipmentCandidates` 预览。星神空槽写入 `details.stargodEmptySlots` 与 `details.stargodCandidates`，
  多个空普通槽与多个适配红星（含库存与职业排除）按库存/defineId 贪心配对自动穿戴；旧字段 `stargodEquipTarget` 在单一目标时保留兼容。星轮点亮/闪耀接口结果回传 `after.senior / after.maxTwinkleCounts`，自动培养当轮直接更新本地星轮快照，不再实时读取；未回传时优先使用扫描快照的 `astrolabe.senior` 资深星迹信息，快照已确认无可用资深星迹时不再实时读取；旧快照缺少 `senior` 时回退实时读取。
  星神空槽快照存在适配目标时按 `details.stargodEquipTargets` 逐槽自动调用星神穿戴，写后更新本地槽位并同轮继续升级。账号状态与结果只写仓库外，不入库。
