# 培养帕累托与自动培养

返回主文档：[SKILL.md](../SKILL.md)

返回培养与扫描：[cultivation-and-scan.md](cultivation-and-scan.md)

## 精灵培养帕累托前沿

- 用户要求按帕累托优先培养精灵时，先用 `aoqi-cultivation-scan.py` 只读采集最新两个时代的实际培养状态（含星神目录 `stargodCatalog`、账号余额 `balances`、精灵职业 `jobs`、`starGodUniquePack` 与源兽候选 `equipmentType`），再交给
  `aoqi-cultivate-pareto.py` 计算非支配前沿：
  ```bash
  python3 scripts/aoqi-cultivation-scan.py --headless --chromium /usr/local/bin/chromium \
      --out ../aoqi-cultivation-state.json
  python3 scripts/aoqi-cultivate-pareto.py --state ../aoqi-cultivation-state.json \
      --out ../aoqi-cultivate-pareto.json
  ```
- 目标向量最大化当前战力、归一化加权子系统覆盖缺口、`powerBreakdown` 可达子系统剩余战力缺口总和三目标共同判定帕累托支配，前沿内按 `current_power`、`subsystem_gap`、`power_gap` 字典序排序（加权覆盖缺口先于原始战力缺口）。加权覆盖缺口覆盖等级、天赋、星神、星轮（未点亮星迹、可突破未突破、未闪耀）、源兽神觉星级/阶数、元魂等级与未觉醒专属、专精、装备；多槽子系统的槽位比例按有效槽位求平均（不再随槽数放大）；培养资源权重 `RESOURCE_WEIGHTS`：源兽升阶 3.0、源兽升星 2.0、星神 1.5、星轮 1.2、元魂 1.0、装备 1.0、专精 0.8、天赋 0.5、等级 0.3，子系统映射见 `SUBSYSTEM_WEIGHTS`，动作到资源键的映射见 `ACTION_RESOURCE_KEYS`（未登记动作直接报错）。权重、子系统映射、动作映射、目标/动作/瓶颈排序键及官方消耗/战力表（金币天赋单次消耗、星神槽升级消耗、星神等级战力表、星神可用最低品质 `STARGOD_MIN_USABLE_QUALITY`、星神战力读取 `stargod_power`）统一由 `aoqi.cultivation.cultivation_policy` 提供，各脚本仅保留对策略模块对象的引用、不再复制字面常量；金币天赋 6 级及以上单次重随固定 1000 金币（`talent_gold_cost`）。`analyze_pet` 返回值经 `validate_record` 严格校验（`resourceWeight`、`priorityScore`、`nextActions` 与 `priorityActions` 集合一致、加权明细合计与 `subsystem_gap` 不一致即报错）；`validate_action` 同时校验 `args` 必须为成对字符串参数、必需参数齐全、参数属于该动作的 `ALLOWED_ARG_FLAGS` 白名单且已知参数值在 CLI 合法选项内，并检查条件必需项；帕累托 `analyze` 要求培养状态为对象且 `pets` 为对象列表，`extract_goal_pet_ids` 对非法 petId/畸形桥接目标文件带来源报错；`state_freshness` 对非对象状态判过期，CLI 读取/解析/内容非法返回退出码 2；局部重扫合并要求两端 `pets` 为对象列表且 id 为正整数，非法即报错；持久阻断缓存遇到损坏 JSON、未知 schema、坏 `savedAt` 或非对象条目时安全忽略对应条目而不崩溃；状态/目标文件读取走共享 `load_json_file`，目标 petId 解析走共享 `parse_positive_int_list`，扫描与自动培养的局部重扫合并共用 `merge_pet_scan_states`（如 `stargod equip` 需 `--stargod-define-id`、`equipment equip` 需定义编号与等级、`equipment absorb` 需材料、`stargod unlock-space` 需解锁数量）；`aoqi-cultivate.py` 的 `build_parser()` 动作选项直接引用 `FLAG_VALUE_CHOICES`，契约测试逐 flag 比对 `choices` 与 `INT_VALUE_FLAGS` 的 `type=int`，避免 CLI 与策略校验漂移。`power_gap` 星神项按已解锁且品质 >= 5 的槽位品质/等级战力表计算，锁定槽位与紫色及以下槽位不计入，天赋已极品/完美匹配时缺口置零，空装备系统不计缺口；原始缺口保留在
  `details.powerGapsRaw`，未加权比例、加权结果与完整权重分别写入 `details.subsystemGapRatios`、`details.subsystemGapWeighted`、`details.resourceWeights`。先求帕累托前沿，再按当前战力、加权覆盖缺口、原始战力缺口字典序推荐。
- 按精灵名 `[时代]` 前缀识别时代，输出各时代统计 `eraSummary`（`eligibleCount / excludedCount / excludedByReason`）与同名跨时代选择 `crossEraSameBase`。默认 `--era-priority latest` 按官方进化链过滤：读取
  `docs/data/pet-evo-config.json` 的 `requiredRaces` 并结合 `spirits-h5.json` 的 `evoPath` 建关系，已拥有进化后代则排除前位（`evolutionPredecessor`）；没有灵初版本的精灵保留最高已有时代形态，不同并行分支都保留；同 `raceId`
  重复实例默认 `--instance-policy best` 只留养成度最高的一只（`duplicateInstance`），`--instance-policy all` 全保留；缺少官方进化关系标 `lineageUnknown` 并保留候选、在 `lineageWarnings` 提示；输出 `lineages` 汇总保留形态、
  前沿与淘汰原因。仅显式 `--era-priority all` 不做过滤。
- 挑战目标加权（只读）：传 `--goal-file ../aoqi-challenge-bridge.json` 或 `--goal-pet-ids 1,2` 时，从桥接输出的 `lineupPets`/`bottlenecks` 提取目标实例 `petId`，只在目标模式给记录与动作补
  `challengeGoal`/`challengeRelevance`（2 目标，0 非目标）并把目标前沿排到 `priorityFrontier` 前；`frontier` 集合与通用无目标行为不变，输出 `challengeGoalWeighted`、`goalPetIds`、
  `goalMatchedPetIds` 与 `goalFrontierPetIds`。`--goal-file` 若是桥接结果对象必须带 `schema: aoqi-challenge-bridge/1`，未知版本或缺 schema 的桥接结构直接报错；仅 `{petIds: [...]}`、`{goalPetIds: [...]}` 或列表形式免 schema。目标加权只是目标优先级提示，不替代帕累托目标向量或通用培养结论。
- 培养状态缓存默认有效期 30 分钟（`--max-state-age-minutes`），过期拒绝计算并提示重跑扫描，仅显式 `--allow-stale` 放行。每个动作带
  `expectedPowerGain / estimatedCost / costUnit / efficiency / priorityScore / feasible` 并输出 `priorityActions`；扫描余额不足时天赋金币与星神微灵星元升级不进入 `nextActions` 并写
  `details.preflightBlocked`。
- 星神空槽按星神目录、库存、职业排除、专用背包与同类型已装备规则筛候选写入 `details.stargodCandidates`（不含万变槽，只保留金色及以上品质，按品质/库存/defineId 排序），多空普通槽与多适配金色及以上星神按品质/库存/defineId 贪心配对写入 `details.stargodEquipTargets` 并生成逐槽 equip 预览（单目标兼容
  `stargodEquipTarget`）。源兽候选过滤 `equipmentType` 非 0 或零库存，多空装备槽与多兼容源兽按最高星级贪心配对写入 `details.equipmentEquipTargets` 并生成逐槽 equip 预览（单目标兼容 `equipmentEquipTarget`）；星神空槽按 `defineId=0` 且非万变、槽位已开启（`level>0`，兼容旧状态 `state=1`）识别并生成装备配对。`nextActions`
  覆盖等级/天赋/多星神槽/星轮点亮与突破与闪耀/源兽升星升阶/元魂升级觉醒/专精/装备空槽与已装备槽，均带 `priorityScore` 与 `resourceWeight`，动作分数按 `RESOURCE_WEIGHTS` 对应权重缩放；输出只读预览命令，不自动加 `--apply`。
- 用户明确要求“自动培养直到材料耗尽或培养完毕”后，才运行 `scripts/aoqi-cultivate-pareto-auto.py --apply`，按前沿顺序逐项调用既有培养接口，涵盖等级、星神槽、星轮点亮/闪耀/突破、源兽升星升阶、元魂升级/觉醒、专精选择/升级、装备升星/突破。星轮突破按快照/动作尝试：快照
  `canBreakthrough=true` 且未突破时，无未点亮星迹（或快照缺 `slotCount/lightedCount`）仍尝试，已有未点亮星迹时预检跳过；元魂槽按 `slotLength` 遍历并跳过满级/无专属槽（有显式元魂动作时按加权 `priorityScore` 排序觉醒/升级与槽位）；源兽先尝试一次 `max` 升满，材料不足回退 `step`，同一精灵的升星与升阶按加权 `priorityScore` 从高到低执行；已装备槽位按加权 `priorityScore` 排序；星轮闪耀达到 `maxTwinkleCounts`
  时跳过实时读取。
- 金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币：默认目标 900（`--talent-target` 可覆盖），排在确定性培养项之后；扫描完美/匹配标志为真跳过，未达到目标前即使单次重随回退或持平也不停止，持续重随直到达到目标、金币不足或服务端今日次数上限，并忽略旧的回退阻断缓存；单项被条件/材料阻断即停该项并继续下一项。多精灵前沿按可行动精灵保底 1 个动作、
  剩余预算按可行动动作数与最高 `priorityScore` 加权分配 `--max-actions`，结果写 `petActionCaps`，支持 `--pet-action-cap` 覆盖；显式 `--pet-ids` 不启用自动分配。
- 自动培养执行前按扫描 `balances` 精确预检金币天赋、星神微灵星元、星轮金豆与聚星石/聚星精华（`2076`/`2078` 同 0 跳过点亮）、突破石与已点亮星迹数、元魂材料、专精潜能果与金币、装备金豆与突破石，不足直接跳过并写 `preflightSkipped / preflightBlocks`，不调用接口探测；精确消耗读取或解析异常不再按“无缺口”放行，改为返回明确阻断原因并计入预检跳过；星神快照缺槽位时实时槽位读取异常或返回非列表同样记录 `preflightBlocks` 且不调用写接口。扫描
  `readBalances` 合并源兽升星/升阶与元魂升级/觉醒材料 id，并用 `Equipment4PetService.getAllEquipmentArr()` 统计 type 24 源兽库存写入 `balances.sourceItems`；扫描对源兽升星/升阶材料与元魂职业定义做页面内跨精灵缓存，装备槽记录
  `defineId/curExp`，元魂槽记录 `nextUpgradeMaterial`；星神升级按 `delta.slotLevel` 更新等级与下一步成本并扣减 `starItemBalance`。
- 每个动作成功后按返回 `delta` 扣减同轮本地余额（不改状态文件快照），各循环每次迭代重新校验余额；星轮点亮回传 `delta.lightedCount` 时当轮累加后再判断突破；等级经验不足（`经验` + `不足`/`已满级`）只探测一次 `max` 即停。执行块按 `priorityScore` 降序调度，金币天赋固定最后；星神/
  装备多目标穿戴成功后立即更新本地槽位并同轮继续升级/突破；默认 `--rounds 1`，`--rounds 0` 复用同一浏览器会话逐轮“实时扫描 → 求前沿 → 培养”，直到无实际写入或跨轮累计动作达到 `--max-actions`（硬上限 20 轮）。
- 同一会话缓存“材料不足/已满级/已觉醒/今日上限”等阻断；阻断缓存默认持久化到仓库外 `aoqi-cultivate-blocked-cache.json`（schema `aoqi-cultivate-blocked-cache/2`，`--blocked-cache` 可改路径、空串禁用，TTL 默认 24 小时），条目按
  `kind` 区分 `permanent`（状态类，余额变化不失效）与 `resource`（材料/金币不足，余额指纹变化只失效此类）；超时/异常/回读不一致及“星迹未点亮”等可变条件不缓存。第二轮起只按上一轮写入的 `pet_ids` 增量局部重扫并合并最新余额与星神目录，显式 `pet_ids` 局部重扫按实例 id 命中、不要求名称含 `[时代]` 前缀（进化后名称可能不带前缀）以免丢失目标精灵，把重扫精灵排在前沿前面；零写入轮在结果与摘要写
  `stopReasons`；跨轮尝试次数受 `--max-attempts`（0 自动取 `max(20, max-actions*3)`）限制，输出 `attemptCount / maxAttempts / preflightSkipped / preflightBlocks` 审计。
- 星神槽优先从快照判断已解锁、未满级且品质 >= 5（金色及以上）的槽位，不逐只实时读取；`aoqi-cultivate.py` 读取优先 `PetDataService.getMyPetByPetId` 单只（异常回退 `getMyPets`），材料经一次 `eval` 批量读取并缓存名称，写前/写后共用
  `read_materials / read_plan_materials`。自动流程每轮实时扫描并校验时间戳；默认短批次（`--max-actions` 默认 20），每个动作向 stderr 输出耗时/结果并原子写检查点，SIGINT/SIGTERM 在当前动作后保存部分结果；`--pet-ids` 只培养指定实例。
  装备对已装备槽只做升星与突破，不自动吸收或替换；星神空槽按 `details.stargodEquipTargets` 自动穿戴并在写后更新槽位继续升级；星轮点亮/闪耀接口回传 `after.senior / after.maxTwinkleCounts` 时当轮更新快照，未回传时优先用快照 `astrolabe.senior`，
  旧快照缺 `senior` 才实时读取。账号状态与结果只写仓库外，不入库。
