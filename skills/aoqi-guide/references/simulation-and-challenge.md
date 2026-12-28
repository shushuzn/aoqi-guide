# 模拟器与挑战

返回主文档：[SKILL.md](../SKILL.md)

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

## 改引擎或求解器

1. 先读相关代码、模型、关卡、`sim/README.md` 与现有测试，按已有 op/flag 风格做最小扩展。
2. 新规则必须补 `tests/test_sim.py` 回归用例（如模式规则、光环唯一性、存活判定等），并同步 `sim/README.md`。
3. 求解器/确认目标必须按关卡规则结算；万化唯心/精英狩猎按存活数（[龙之力]）打分，不沿用普通关卡的击杀评分。
4. 模拟引擎校准无需用户单独下达“改进”命令：依据服务端战斗日志/技能原文发现引擎或回退偏差时，直接修改 `sim/engine.py`/相关模型/测试/文档并提交推送；但不得借此发送兑换、领取、培养或挑战写请求。关卡可选 `rule.turn_mode`：默认 `all` 为全部单位每大回合按站位各行动一次；`cycle` 为双方每大回合各 1 个主行动单位按站位轮转（服务端日志 `pr` 口径），额外出手/连携/通灵在该主行动内立即结算，`rule.cycle_first_side`（`"A"` 默认或 `"B"`）指定每回合先手；普通索敌按服务端日志用 `--policy column`（同列最前优先，同列无目标随机）校准，`sim/confirm.py` 与 `sim/solve.py` 均支持 `--policy column`。关卡 `own_initial_vigour` / `enemy_initial_vigour`（`{sid: vigour}`）来自日志实际进场气势，优先于星神开局加成；`cycle` 下每个单位首次主行动按初始气势判定普攻/超杀，之后主行动默认超杀。
5. 求解输出必须带完整养成配置：`solve.py` 输出 `profile`（输入文件哈希）、`battle_seed` 与 `results[].star_gods`（每只上场精灵的星神槽位、等级、已模拟效果）、`results[].astrolabe`（选中星迹、突破状态、概率属性）、`results[].yuanhun`（元魂槽位职业、等阶、概率属性）；`confirm.py` 支持 `--astrolabe-file/--yuanhun-file/--effects-file/--battle-seed` 并在汇总结果中给出 `battle_seed` 与每关配置。`--stargod-search`（默认关闭，`--stargod-fixed` 保持原固定配置）在固定布阵上局部搜索非万变星神槽位重分配：副本来自 `--stargod-file` 全部 sid（含未上阵精灵）、不可重复分配、万变槽固定、同一精灵普通槽不重复同类星神；结果输出 `stargod_search` / `results[].stargod_search` 审计与最终 `star_gods`；`--stargod-max-steps` 默认 6，`--stargod-eval-budget` 默认 800 种不同效果配置。只模拟面板外效果，六维属性率随拆卸变化、职业限制/专用背包限制未建模，须按审计逐槽核对；本地可用 `confirm.py --stargod-file ... --stargod-plan-file <solve输出>`（支持 `--stargod-plan-index`）直接按方案重算确认，脚本会校验槽位覆盖/副本唯一/同类约束并输出 `stages[].stargod_plan` 审计；实际在游戏里重配后仍需重新导出 profile 再跑 `confirm.py` 做最终确认。`--astrolabe-search`（默认关闭，`--astrolabe-fixed` 保持原配置）在固定布阵（及其星神方案）上搜索星轨闪耀选择：候选来自新版 `astrolabe.json.candidates`（每条链已点亮资深星迹，链不重复、选择数不超过 `maxTwinkleCount`），只重算面板外概率属性，替换 `effects.json` 中原 `astrolabe` 来源 chance 并保留元魂等阶/专属 chance/mods，避免重复叠加；`--astrolabe-max-steps` 默认 6、`--astrolabe-eval-budget` 默认 800、`--astrolabe-top-k` 默认 1；结果输出 `astrolabe_search` / `results[].astrolabe_search` 审计与最终 `astrolabe`；`confirm.py --astrolabe-file ... --effects-file ... --astrolabe-plan-file <solve输出>` 可校验方案并重算确认。**同时开启 `--stargod-search` 与 `--astrolabe-search`** 时走交替坐标搜索：每轮先固定当前星轨优化星神、再固定当前星神优化星轨，直到整轮不再严格提升、达到 `--joint-max-rounds`（默认 2）或 `--joint-eval-budget`（默认 1600 场合计）即停；输出顶层 `joint_search`、`results[].joint_loadout` 与最终双方案，`confirm.py` 可同时传 `--stargod-plan-file` 与 `--astrolabe-plan-file` 联合重算并输出双审计。**最终候选多 seed 复评**：`--battle-seeds 1,2,3 --seed-top-k 3` 对排前最终方案按多 seed 重跑，`results[].seed_sweep` 记录每个 seed 摘要与 `aggregate`（胜场/均分/最低分/平均伤害/稳健键），按 `winCount > scoreMin > scoreMean > damageMean > -heartMean` 排序；启用复评后只有全部复评 seed 都同时满足胜利与存活门槛才判 `solved`，部分 seed 达标或仅获胜但存活不足会在 `verdict_note` 明确标注；`solve.py` 的存活门槛与 `confirm.py` 对齐：默认取关卡 `rule.pass_survive_num`（累计[龙之力]类关卡单关求解也按该累计门槛判定，不会把单关获胜直接判 solved），可用 `--threshold N` 覆盖、`0` 只看胜负，输出 `survive_threshold`/`threshold_source`。元魂等阶/专属 jobId/jobLevel 绑定账号与精灵，当前保持固定输入（结果中 `yuanhunSearch.mode=fixed`），不宣称跨系统联合全局最优；星轨/星神的非概率文本、六维属性变化与未点亮星迹写入审计、不臆造。
6. 防重复计算口径：`--panel-file` 的实际六维是唯一属性来源（已包含等级、天赋、星神、星轮、源兽、元魂、专精、装备的属性加成），任何代码不得再叠加子系统属性；面板之外只接入有明确来源的效果：`sim/stargod.py` 按官方等级表接入开局气势（气吞山河/气贯星河 8 级 +80，按神攻 150、其余 100 判定第 1 回合超杀）与概率属性（暴击/防暴/命中/闪避/破击/格挡）；敌方开启 `enemy_stargod_mode: official_max` 时按官方推荐拉满星神+星轨（核心+4连结+专属匹配+职业默认星运）+元魂（职业最高两个等阶），未采集面板按三系统属性率与元魂固定六维补齐并输出 `enemy_build` 审计（含官方无逐只推荐时的满配假设与 `unmodeled`）；`--astrolabe-file` / `--yuanhun-file` 结合官方 `astrolabeconfig.json` / `petbadgeconfig.json` 解析选中星迹与元魂等阶（`jobLevel`）里的暴击/防暴/命中/闪避/破击/格挡，汇总到 `effects.json.chance` 并挂到单位，模拟时按 `--battle-seed` 固定种子掷骰（默认 1；暴击/防暴、闪避/命中、格挡/破击差额截断 [0,1]；同种子可复现；显式暴击蓄力必暴不受防暴率抵扣；结果记录 `seed`/`chance_rolls`）；`--effects-file` 另外导出已激活元魂专属的伤害/减伤（只进 mods，跳过速度/攻防/生命/生命率等属性行、未激活不导出、重复去重）；抵抗/强化之力、特殊触发文本、天煞孤星及无精确数值的星神（如诛敌不息）保留配置/审计记录但不臆造。
7. 改完运行 `make check`（lint、compile、js-check、data-check、hygiene、test 全过）再提交；提交信息用 `feat(sim): ...`、`fix(sim): ...` 等简短说明。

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

- 通用 `aoqi-challenge.py` 只实现“预览一场 + 用户确认后发送一次”，默认不连接游戏、不循环刷关、不自动改布阵、不自动重试；计划、阵容和结果都写仓库外，不入库、不提交。逐梦之途的挑战闭环不走这个一次性约束，按本节下方“挑战失败不得停止”规则自动继续。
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


### 逐梦之途挑战失败后的本地模拟回退

- 直接单次实战（`--op challenge` / `challenge-boss` / `try-use-pass --apply`）响应 `br.win != 0` 时，`scripts/aoqi-newbietraining.py` 自动执行回退准备：按挑战前 `before` 状态（`curm/curn/ps`）与 `newbietraining-stages.json` 生成 `stopContext`（含 `levelIndex/enemyTeamId/stageId`），把失败场次 `br` 落盘到仓库外（`--battle-log-dir` 或输出文件同级 `<stem>-battlelogs/`），在同一只读会话查询敌方队伍 JSON，并把临时结果写入仓库外后调用 `scripts/aoqi-newbietraining-fallback.py`；结果 JSON 写 `battleLost=true`、`stopReason=battle-lost`、`stopContext`、`battleLogPath`、`enemyTeamPath`、`steps` 与 `fallback`（状态/输出路径/`sim`）。回退只读本地数据，本身不发送新的挑战请求；但回退完成不是流程终点：按主 SKILL「挑战失败不得停止」，必须立即用背包内可上阵候选池（`bag=pack` 且 `summonerId=0`，禁止直接用含仓库/租赁精灵的全量池）在仓库外求解、运行多 seed `sim/confirm.py` 确认、把 sid 映射为背包实例 id 并 `set-formation` 回读校验后再次发起挑战；再次失败继续同一流程，直到通关；缺模型时必须按官方技能原文逐只整段补充建模、补测试并导出 `modeled-sids.json` 后重新求解，缺面板时补齐/刷新面板，均不得作为停止理由；只有本地无解、掉线、停服、凭据失效或用户明确打断等硬阻塞才停止。不得停在“已进入本地模拟”，不得等待用户再次下达“继续挑战”。
- `scripts/aoqi-newbietraining.py auto-challenge --battle-log-dir <仓库外目录>` 会把每场实战回包中的服务端 `br` 落盘为逐回合日志（`battle-<seq>-<bi>.json`，保留 `raw` 与回合摘要；活动 `br.fr` 为分段列表时合并各段 `rl` 计算回合）。战斗失败步骤在结果中记录 `battleLogPath` / `battleLogSummary`，停止时在 `stopContext` 记录 `mapId/nodeId/nodeName/levelIndex/levelType/typeParams/enemyTeamId/stageId`。
- 直接单次挑战失败（`br.win != 0`）或启发式候选全部失败（`stopReason=battle-lost`）后必须运行 `scripts/aoqi-newbietraining-fallback.py`，它只读本地结果/敌队/日志，不连接游戏：

  ```bash
  python3 scripts/aoqi-newbietraining-fallback.py \
      --result ../aoqi-newbietraining.json \
      --enemy-team ../aoqi-enemy-team-m6n45l3.json \
      --out ../aoqi-newbietraining-fallback.json
  ```

  - 优先读取已有 `sim/stages/<stageId>.json`，并用服务端日志校准敌方生命、双方初始气势（`enemy_initial_vigour` / `own_initial_vigour`）、`rule.turn_mode="cycle"`、首个 `pr` 主行动阵营写入的 `rule.cycle_first_side`（`A`/`B`）及 `enemy_stargod_mode="official_max"`（不覆盖日志未观测的攻防字段）；
  - 本地关卡缺失时，用敌方队伍 `pose` 生成仓库外 `<stageId>.stage.json` 草稿：站位按 `cell = slot - 1`，敌方生命取服务端 `br.or.team[1]...cts[].maxHp`，初始气势按日志双方 `cts[].vigour` 写入 `own_initial_vigour` / `enemy_initial_vigour`（敌方 `vigour >= 100` 同时保留 `[回气储备]` 口径兼容），写入 `rule.turn_mode="cycle"`、按首个主行动阵营推断的 `rule.cycle_first_side` 与 `enemy_stargod_mode="official_max"`；回退求解默认传 `--policy column`；其余规则字段不臆造并在 `calibrationDiffs` 记录来源；
  - 敌方模型、候选池、实际面板齐全时调用 `sim/solve.py --stage-file <stage.json> ...` 做本地布阵求解并将命令行/日志写入结果；缺模型或账号模拟输入时返回码 3 且 `sim.status=blocked-missing-data`，列出 `missingModels` / `missingLocalInputs`，不执行求解；该返回码只是“待补齐数据”的中间状态，不是停止条件：缺模型时按主 SKILL 从官方技能原文整段补充模型、补测试并 `scripts/export_modeled.py`，缺实际面板时刷新面板，然后重新求解并继续挑战；
  - `--no-solve` 只生成/校准关卡；`--stage-file` 同样可用于 `sim/solve.py` 与 `sim/confirm.py`，允许直接验证仓库外草稿，不把草稿写回仓库。
- 挑战响应中的服务端战斗日志可在 `apply` 追加 `--battle-log-out <仓库外 JSON>` 捕获：从 XT 响应 `params.br`（或 service 请求参数中的 `br`）提取原始战斗结果，写入 `raw` 原始对象及 `battleId/winnerRaw/isWin/roundCount/rounds/dropsRaw/expRaw` 摘要；未找到 `br` 时在 `battleLogError` 记录原因且不改写发送成功状态。日志文件必须仓库外且拒绝覆盖已有文件；service 响应若只返回序列化对象且请求参数不含 `br`，需另设捕获层，脚本不擅自增加全局 socket 拦截。
