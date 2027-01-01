# 培养与扫描

返回主文档：[SKILL.md](../SKILL.md)

## 精灵培养状态统一查询

- 先一次只读采集全量培养快照，再按专项算法取所需字段；避免为源兽、星神、元魂各登录扫描一遍或逐页点界面：
  ```bash
  python3 scripts/aoqi-cultivation-scan.py --cdp http://127.0.0.1:9333 \
      --eras 灵初,神运 --out ../aoqi-cultivation-state.json
  ```
- 导出模拟器 profile 时必须把账号宠物实例 id 按图鉴名/属性映射为模型/图鉴 sid（复用 `aoqi-scan.py` 的匹配规则），不能直接把实例 id 当模型 sid 输出；映射结果写仓库外，未匹配记入 `meta.json.sidMapping.unmapped`。
- 时代筛选同时按名称前缀与 `docs/data/spirits-index.json` 的官方时代匹配：无 `[灵初]` 前缀但图鉴时代为灵初的精灵（如 `诸神禁忌·修伯里斯`）也纳入培养与星神扫描，不能因名称格式漏掉。
- 背包精灵由 `PetDataService.getMyPets` 返回的 `petBuild` 与各子系统字段一次取全：等级、六维、天赋、星神槽位、星轮、源兽、元魂、专精、装备；仓库列表只读一次，仅当目标时代精灵在仓库时才逐只 `viewSinglePet` 并节流。
- 读取星神槽位等可能含空槽的对象时只取安全字段并逐字段容错，不能让单个槽位 getter 异常中断整批采集；单只精灵异常隔离并记录 `pet:` 错误，失败结果写 `<out>.failed.json` 且不覆盖已有主快照；结果只写仓库外，禁止提交账号培养数据。
- 若页面 `PetDataService._petData` 为空，扫描先只读从 `config/petdata.json.aqz` 构建 `PetDataItem` 并重置 `petBuild` 派生缓存（`anyChanged`），再读取面板与战力；补载失败记录 `petdata:` 错误且不覆盖主快照。

## 精灵接口培养（单只）

- 用户点名培养某只精灵时，使用 `scripts/aoqi-cultivate.py`，先只读预览，再在用户明确指令下才加 `--apply`：
  ```bash
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op levelup --type one
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op talent --talent-action star-exchange \
      --talent-from-property 0 --talent-to-property 1
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op stargod --slot 0 --stargod-mode step
  python3 scripts/aoqi-cultivate.py --pet <精灵id> --op equipment --slot 0 --equipment-action breakthrough
  python3 scripts/aoqi-cultivate.py --op exp-convert --exp-need 2361903 --apply
  ```
- `--op` 支持 levelup / exp-convert / talent / stargod / starwheel / source / badge / proficient / equipment；完整参数与默认只读预览/`--apply` 写入门禁见 `--help`。以下为关键口径：
- `--op levelup`：`--type` 支持 `one` / `ten` / `max`；走 `PetExpPoolService.getInfo`（等待回调）→ `getMyExp` → `PetDataService.getPetExpByRaceIdAndLevel` 计算消耗 →
  `PetExpPoolService.levelUp` → 回读 `getMyPets` 与经验池余额。带 `--auto-convert-exp` 时，若经验池不足，先按经验果目录（含 `switchExp` 单颗经验值）生成转换计划并转经验池，再执行升级；
  默认不自动转换。
- `--op exp-convert`：无需 `--pet`；只读读取全部经验果库存与经验池余额，按 `switchExp` 从大到小贪心选择整颗经验果凑够 `--exp-need` 目标经验（省略时转换全部可用经验果）；显式 `--apply` 才调用 `PetExpPoolService.switchExp`（协议 `2_45_1`，
  `{cv:"id:count#..."}`），写入后回读经验池增量与各经验果库存扣减，任何不一致或读取失败都阻断并报错。`aoqi-cultivate-pareto-auto.py` 的 `levelup` 已启用自动转换。
- `--op talent`：默认金币天赋培养，走 `PJXExtension` 的 `2_1_15_0` 读今日次数、`2_1_14 {id}` 写入；每次写入前检查满天赋、今日次数与金币余额，服务端 `r=2/3`（今日已疲惫）或 `r=35` 只汇报一次不重试；写入后回读天赋战力、金币余额与今日次数。**金币天赋为随机重随，
  可能降低当前天赋战力并持续消耗金币；自动培养脚本目标天赋值默认固定为 900，当前天赋值低于 900 时执行金币培养，未达到目标前即使单次重随回退或持平也继续重随，直到达到目标、金币不足或今日次数上限才停止，并忽略旧的回退阻断缓存（`--talent-target` 可显式覆盖目标值）；
  扫描同步记录 `gift` 与 `isGiftPerfect / isGiftMaxMatch / isGiftMaxLevel / hadOpenHigherGift`，自动培养在 `isGiftPerfect` 或 `isGiftMaxMatch` 为真时跳过金币随机重随，
    目标超过 `maxGiftPower` 时也跳过；仅在用户明确点名时单次执行，不得无目标循环追练。**`--talent-action star-exchange` 走 `2_1_27 {pi,ud:true,dp:"来源属性#目标属性"}`，读取
    `petBuild.pro_gifted.starsSequence`（12 项星能序列，
  索引即属性编号），要求来源属性星数 ≥2、目标属性未满 6 星且来源≠目标，按 `ASSIGN_STAR_ENERGY_DIAMOND` 检查钻石余额（MoneyService 2），写入后回读 `starsSequence` 来源 -1、目标 +1 与钻石扣减；`--talent-action star-recombine` 走
    `2_1_27 {pi,ud:false}`，检查金币余额（1000），写入后回读星能序列与金币扣减，不按固定序列变化断言。
- `--op stargod`：星神槽升级，`--slot 0-7` + `--stargod-mode step|max`，走 `2_4_2 {pi,slotId,type}`（type=1 升一级 / 2 升满）；只允许已解锁且当前星神品质 >= 5（金色/红色）的槽位，紫色及以下直接阻断，成本按 `SLOTS_UPGRADE_COST` 累加、消耗 `微灵星元`（item 90）；
  服务端拒绝不重试，写入后回读槽等级、星神战力与道具余额。`--stargod-action equip|unload` 走 `2_4_E {pi,si,sl}` / `2_4_F {pi,sl}`，穿戴必填 `--stargod-define-id`；
  校验槽位解锁、目标星神品质 >= 5（金色及以上，紫色及以下阻断）、库存、`starGodUniquePack`、万变格与 `changeable` 匹配、同类型重复、不可降到低品质及职业限制，万变星神格不可卸下；卸下前检查专用背包容量（初始 4 格 + `starGodUnLockPack`），满包阻断并提示先解锁；
  写入后回读槽位定义、锁定目标星神、专用背包（`starGodUniquePack` 或全局库存回退）与战力。`--stargod-action unlock-space --stargod-unlock-count N` 走 `2_4_Z {pi,uln}` 解锁专用背包格数，
  按官方 `UN_LOCK_SPACE` 表检查 `摘星神器`（item 3090）与钻石消耗，写入后回读 `starGodUnLockPack`、容量与材料扣减。
- `--op starwheel`：星轮点亮，`--chain <链编号>` 可选（默认第一条仍有未点亮星迹的链），走 `2_42_1 {pi,i}`；从 `petAstrolabeStr`（`|` 分链、`#` 分链内星迹）定位下一条未点亮星迹，经 `AstrolabeService.getTraceDefine` 读取增益与
  `lightUpCostMaterials`，检查金豆（MoneyService 33）与聚星石/聚星精华（ItemService）等材料余额；服务端拒绝不重试，写入后回读点亮数、战力与材料余额。
  `--starwheel-action twinkle` 走 `2_42_2 {pi,pos}`，`--starwheel-twinkle-chains` 指定链编号，校验每链资深星迹已点亮、数量不超过闪耀上限且不重复设置；`--starwheel-action breakthrough` 走 `2_42_5 {pi}`，要求
    `isCanAstrolabeBreakthrough`、未突破、所有非专属星迹已点亮，并按 `astrolabeBreakCosts` 检查突破材料；
  写入后回读闪耀链 / 突破状态、战力与材料扣减。
- `--op source`：源兽神觉升级，`--source-part star|stage` + `--source-mode step|max`；升星走 `2_44_1 {petId,type,toLevel}`（type=0 单级 / 1 升满），升阶走 `2_44_2 {petId,type,sourceIds,toLevel}`
  （目标未满时 type=2 指定 toLevel，目标为满阶时 type=1、toLevel=0）；
  按 `SacredEquipmentService.getStarUpgradeMaterial(planId,level)` / `getStageUpgradeMaterial(defineId,planId,level)` 汇总消耗，
  普通材料查 ItemService / MoneyService 余额，`24:*` 源兽材料在页面内过滤 `Equipment4PetService.getAllEquipmentArr()` 库存（避开接口桥接 500 条截断）并按等级、id 升序选 `sourceIds`；服务端拒绝不重试，写入后回读星级/阶数、战力与材料库存扣减。
- `--op badge`：元魂养成，`--slot <元魂槽编号>` + `--badge-action upgrade|activate`；升级走 `2_40_1 {x,y:0,pi}`（每次一级），觉醒走 `2_40_2 {x,y:1,pi}`；从 `petBadge.slots` 读取职业与觉醒状态，经
  `PetBadgeService.getBadgeJobDefine(jobId)` / `getBadgeExclusiveDefine(exclusiveId)` 读取下一级 `materialStrToUpgrade` 或觉醒 `materialStrToActivate`，
  检查金币（MoneyService 1）/ 经验元魂（ItemService 1384）等余额；无觉醒效果、已觉醒或满级直接阻断；服务端拒绝不重试，写入后回读元魂等级、觉醒状态、战力与材料扣减。
- `--op proficient`：专精选择 / 升级，`--proficient-action select|upgrade`；选择走 `2_1_U {pi,npi,ut}`，只允许精灵种族 `suitProficient` 列表内编号，切换时 `--proficient-keep-level` 置 `ut=true` 并按
  `Cost_Keep` 检查潜能果（item 1098）；升级走 `2_1_V {pi,sf}`，按当前等级从页面同源配置 `config/proficient/proficientinfo.json` 的 `upgrade` /
  `steady` 消耗组读取潜能果与金币消耗（`--proficient-mode normal|steady` 对应 `sf`）；
  未选择、未配置可选专精、已满级、材料不足直接阻断；升级结果可能升降或不变，写入后回读专精编号、等级、专精战力与材料扣减。
- `--op equipment`：装备（源兽）装配 / 吸收经验 / 突破 / 升星，`--equipment-action equip|absorb|breakthrough|levelup`；装配走 `2_32_2 {pi,sti,dpi,lvl}`，`--equipment-define-id` 必填，
  `--equipment-level` 省略时选仓库中该源兽的最高星级，校验 `canEquip` / 专属适配与仓库库存，同种源兽不能替换为不高于当前星级，替换按 `E4P_ReplaceConfig` 检查金豆（MoneyService 33，
  材料键 `8:33`）；吸收经验走 `2_32_7 {pi,sti,eps}`，`--equipment-materials` 必填（逗号分隔 `defineId:level,...`，`eps` 为对应字符串数组），读取
    `config/equipment4pet/e4p_provideexpinfos.json` 按 provideType 计算可提供经验，校验仓库库存、`canAbsorbed` 与待吸收源兽星级不高于当前装备星级，允许部分吸收并预览剩余经验；突破走
    `2_32_10 {pi,si,oks:false}`，检查当前装备 `canBreakThrough(pet)` 与目标 `idAfterBreak`，
  按 `breakCostStoneNum` 检查突破石（ItemService 1350，材料键 `4:1350`）消耗；升星走 `2_32_3 {pi,sti}`，读取页面同源配置 `config/equipment4pet/e4p_needexpinfos.json`，要求当前经验达到下一星门槛并按配置检查金豆消耗；槽位非法、
    不可装备、仓库缺少、空槽、未满经验、满星、不满足突破条件、材料不足、已满经验仍吸收直接阻断；服务端拒绝不重试，写入后回读槽位装备定义、星级经验、仓库库存与材料扣减。
- 只读配置（等级经验表 `PetDataService.getPetExpByRaceIdAndLevel`、星迹定义 `AstrolabeService.getTraceDefine`、元魂职业/觉醒定义、专精配置与候选、装备升星与源兽经验配置）在进程内按参数缓存，异常或空结果不缓存，`clear_static_caches()`
  可清空缓存。`scripts/aoqi-api.py` 的 `AQLibClient.call_batch` 支持在一次页面调用内顺序执行 service 与 XT 子请求（桥接 `action=xt` 与 `batch`）；
  装备/源兽定义拆分为 `read_equipment_static_info(defineId)` 静态缓存与按宠物实时查询的专属适配/可突破判定，`read_equipment_info` 合并两部分；天赋、天赋双星、等级及星轮/星迹/元魂/专精/装备任务的写前与写后组合读取精灵、货币、材料余额与天赋次数，客户端不支持
    `call_batch` 或任一子请求失败时回退逐项读取，原有回读校验保持不变。
- 默认不带 `--apply` 不会调用写接口。满级、经验池/金币/材料/同名源兽/元魂材料不足/无觉醒效果或已觉醒/专精未选择或不在可选列表/潜能果不足/装备槽位非法或不可装备/仓库缺少目标源兽/经验未满/满星/金豆不足、服务未就绪或写入后回读不一致都会返回非 0；结果只写仓库外（默认 `../aoqi-cultivate.json`）。

## 无用精灵批量卸下

- 先用 `scripts/aoqi-cultivation-scan.py` 刷新培养状态，再用 `scripts/aoqi-cultivate-unload.py` 对无用精灵批量卸下可卸星神：
  ```bash
  python3 scripts/aoqi-cultivate-unload.py --state ../aoqi-cultivation-state.json
  python3 scripts/aoqi-cultivate-unload.py --state ../aoqi-cultivation-state.json --apply
  ```
- 无用口径沿用帕累托进化链分析：默认 `evolutionPredecessor`（已拥有进化后代的前位）与 `duplicateInstance`（同 raceId 保留最优实例后的重复实例）；加 `--include-dominated` 才纳入 `dominated`，`--pet-ids` 可再做实例过滤。
- 只处理背包 `pack` 精灵；仓库精灵跳过并在 `skippedWarehouse` 列出，需先取回背包再刷新扫描。当前客户端仅星神有卸下协议 `2_4_F`，脚本卸下所有已装备且非万变的普通星神并回读槽位与专用背包；万变星神格不可卸，装备/源兽、元魂、专精、星轮无卸下协议。
  星神卸下进入该精灵专用背包，容量为 4 + `starGodUnLockPack`；专用背包已满的槽位会在写入前阻断，先按需用 `scripts/aoqi-cultivate.py --op stargod --stargod-action unlock-space --stargod-unlock-count N` 解锁。默认只读预览，只有 `--apply` 写入；结果只写仓库外。

## 帕累托前沿与自动培养

帕累托前沿计算、自动培养循环、预检与阻断缓存见 [培养帕累托与自动培养](cultivation-pareto.md)。
