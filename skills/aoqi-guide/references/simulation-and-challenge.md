# 模拟器与挑战

返回主文档：[SKILL.md](../SKILL.md)

## 精灵建模

1. 一只精灵一份 `sim/models/<sid>.json`，完整读该精灵整段技能原文后手工翻译，禁止自动翻译或只正则抽取片段；不要拆分文件偷工减料。
2. 模型包含 `stats`、`normal`、`super`、`triggers`、`skills` 原文与 `notes`。`notes` 明确写已建模与未建模项（未建模不能默默省略）。
3. 敌方模型同样按关卡原文逐项校准；关卡专属玩法通过 `modes`、`own_flags`/`enemy_flags`、`enemy_panel` 表达，不在引擎里写死某一关阵容。敌方不设满配假设，只采用 `enemy_panel` 已采集字段与战斗日志推断写入的字段（`enemy_inference` 记录生命/攻防反推方法与样本数），未观测字段保留模型基础值；未按官方推荐生成星神/星轨/元魂配置，采用字段与 `unmodeled` 缺口在 `enemy_build` 审计。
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
4. 模拟引擎校准无需用户单独下达“改进”命令：依据服务端战斗日志/技能原文发现引擎或回退偏差时，直接修改 `sim/engine.py`/相关模型/测试/文档并提交推送；但不得借此发送兑换、领取、培养或挑战写请求。关卡可选 `rule.turn_mode`：默认 `all`
   为全部单位每大回合按站位各行动一次（服务端 `csn` 是大回合编号、`pr` 是跨大回合累计主行动序号，`all` 与真实主队列一致）；`cycle` 仅作显式可选的轮转模式（双方每大回合各 1 个主行动单位，额外出手/连携/通灵在该主行动内立即结算，
   `rule.cycle_first_side`（`"A"` 默认或 `"B"`）指定每回合先手），
   回退校准不得按 `pr` 推断 cycle；普通索敌按服务端日志用 `--policy column`（同列最前优先，同列无目标随机）校准，`sim/confirm.py` 与 `sim/solve.py` 均支持 `--policy column`。关卡 `own_initial_vigour` / `enemy_initial_vigour`（`{sid: vigour}`）来自日志实际进场气势，优先于星神开局加成；`cycle` 下每个单位首次主行动按初始气势判定普攻/超杀，之后主行动默认超杀；
   引擎 `Battle.action_trace` 记录每次主行动的 `round/side/cell/sid/name/kind`（额外连击/通灵出手不写入主行动序列），供战报回放门禁核对。
5. 求解输出必须带完整养成配置：`solve.py` 输出 `profile`（输入文件哈希）、`battle_seed` 与 `results[].star_gods`（每只上场精灵的星神槽位、等级、已模拟效果）、`results[].astrolabe`（选中星迹、突破状态、概率属性）、`results[].yuanhun`（元魂槽位职业、等阶、概率属性）；`confirm.py` 支持 `--astrolabe-file/--yuanhun-file/--effects-file/--battle-seed` 并在汇总结果中给出 `battle_seed` 与每关配置。
   `--stargod-search`（默认关闭，`--stargod-fixed` 保持原固定配置）在固定布阵上局部搜索非万变星神槽位重分配：副本来自 `--stargod-file` 全部 sid（含未上阵精灵）、不可重复分配、万变槽固定、同一精灵普通槽不重复同类星神；结果输出 `stargod_search` / `results[].stargod_search` 审计与最终 `star_gods`；`--stargod-max-steps` 默认 6，`--stargod-eval-budget` 默认 800 种不同效果配置。
   只模拟面板外效果，六维属性率随拆卸变化、职业限制/专用背包限制未建模，须按审计逐槽核对；本地可用 `confirm.py --stargod-file ... --stargod-plan-file <solve输出>`（支持 `--stargod-plan-index`）直接按方案重算确认，脚本会校验槽位覆盖/副本唯一/同类约束并输出 `stages[].stargod_plan` 审计；实际在游戏里重配后仍需重新导出 profile 再跑 `confirm.py` 做最终确认。
   `--astrolabe-search`（默认关闭，`--astrolabe-fixed` 保持原配置）在固定布阵（及其星神方案）上搜索星轨闪耀选择：候选来自新版 `astrolabe.json.candidates`（每条链已点亮资深星迹，链不重复、选择数不超过
     `maxTwinkleCount`），只重算面板外概率属性，替换 `effects.json` 中原 `astrolabe` 来源 chance 并保留元魂等阶/专属 chance/mods，避免重复叠加；`--astrolabe-max-steps` 默认 6、
     `--astrolabe-eval-budget` 默认 800、
   `--astrolabe-top-k` 默认 1；结果输出 `astrolabe_search` / `results[].astrolabe_search` 审计与最终 `astrolabe`；`confirm.py --astrolabe-file ... --effects-file ... --astrolabe-plan-file <solve输出>` 可校验方案并重算确认。**同时开启 `--stargod-search` 与 `--astrolabe-search`** 时走交替坐标搜索：每轮先固定当前星轨优化星神、再固定当前星神优化星轨，
   直到整轮不再严格提升、达到 `--joint-max-rounds`（默认 2）或 `--joint-eval-budget`（默认 1600 场合计）即停；输出顶层 `joint_search`、`results[].joint_loadout` 与最终双方案，
     `confirm.py` 可同时传 `--stargod-plan-file` 与 `--astrolabe-plan-file` 联合重算并输出双审计。**最终候选多 seed 复评**：`--battle-seeds 1,2,3 --seed-top-k 3`
     对排前最终方案按多 seed 重跑（`--seed-jobs N` 控制多进程并行复评，
   默认 `min(4, 任务数)`，`1` 为顺序；`sim/confirm.py` 的 `--battle-seeds ... --jobs N` 同样在单进程内并行各 seed，输出 `seed_jobs` 与每关 `seed_sweep` 的
     `clearedCount/winCount/clearedAll/surviveMin/surviveBySeed/results`；fork 进程池通过 initializer 每个 worker 只传一次共享上下文（`solve.py` 含
     `rules/stage/enemy/policy/max_rounds/星神与星轨搜索空间/候选方案`，
   `confirm.py` 含 `rules/panels/flags/max_rounds/policy` 与各关 `stage/lineup/stargods/effects`），任务列表只携带候选索引或关卡 sid 与 seed，顺序与非 fork 路径仍在任务内传完整参数），`results[].seed_sweep` 记录每个 seed 摘要与 `aggregate`（胜场/均分/最低分/平均伤害/稳健键），按 `winCount > scoreMin > scoreMean > damageMean > -heartMean` 排序；
   启用复评后只有全部复评 seed 都同时满足胜利与存活门槛才判 `solved`，部分 seed 达标或仅获胜但存活不足会在 `verdict_note` 明确标注；`solve.py` 的存活门槛与 `confirm.py` 对齐：默认取关卡 `rule.pass_survive_num`（累计[龙之力]类关卡单关求解也按该累计门槛判定，不会把单关获胜直接判 solved），可用 `--threshold N` 覆盖、`0` 只看胜负，输出 `survive_threshold`/`threshold_source`。
   元魂等阶/专属 jobId/jobLevel 绑定账号与精灵，当前保持固定输入（结果中 `yuanhunSearch.mode=fixed`），不宣称跨系统联合全局最优；星轨/星神的非概率文本、六维属性变化与未点亮星迹写入审计、不臆造。
6. 防重复计算口径：`--panel-file` 的实际六维是唯一属性来源（已包含等级、天赋、星神、星轮、源兽、元魂、专精、装备的属性加成），任何代码不得再叠加子系统属性；面板之外只接入有明确来源的效果：`sim/stargod.py` 按官方等级表接入开局气势（气吞山河/气贯星河 8 级 +80，按神攻 150、其余 100 判定第 1 回合超杀）与概率属性（暴击/防暴/命中/闪避/破击/格挡）；敌方只采用 `enemy_panel` 与战斗日志推断出的有效属性并输出 `enemy_build` 审计（采用字段、来源、样本数与 `unmodeled` 缺口），
   不按官方推荐/满配假设生成星神+星轨+元魂，也不按三系统属性率补齐未采集面板；`--astrolabe-file` / `--yuanhun-file` 结合官方 `astrolabeconfig.json` / `petbadgeconfig.json` 解析选中星迹与元魂等阶（`jobLevel`）里的暴击/防暴/命中/闪避/破击/格挡，汇总到 `effects.json.chance` 并挂到单位，模拟时按 `--battle-seed` 固定种子掷骰（默认 1；
   暴击/防暴、闪避/命中、格挡/破击差额截断 [0,1]；同种子可复现；显式暴击蓄力必暴不受防暴率抵扣；结果记录 `seed`/`chance_rolls`）；`--effects-file` 另外导出已激活元魂专属的伤害/减伤（只进 mods，跳过速度/攻防/生命/生命率等属性行、未激活不导出、重复去重）；抵抗/强化之力、特殊触发文本、天煞孤星及无精确数值的星神（如诛敌不息）保留配置/审计记录但不臆造。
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

- `sim/confirm.py` 的候选池只读扫描输出，不在脚本里写死；候选池外或未建模精灵直接拒绝。`--summon-pair 召唤师sid:契约兽sid` 会把契约兽补入本次校验用候选池（扫描候选池仍排除契约兽），并强制双方同时上阵且固定在 cell1=召唤师、cell2=契约兽；未显式 `--slots` 时 required slots=`constraints.own_slots+1`，显式 `--slots` 优先。
- 退出码 `0` = `confirmed`：全部关卡过关、累计存活达标、参战精灵六维面板均有实际覆盖；只有此时才允许进入挑战。
- 退出码 `3` = `provisional`：模拟过关但仍有精灵使用模型图鉴面板，不算严格确认；需补齐实际面板后重跑。
- 退出码 `2` = `failed`：未通关或未达门槛；退出码 `1` = 输入/校验错误。都不要开战。
- `solve.py` 输出 `solution_found` / `verdict`（`solved` 或 `no_solution_found`）/ `verdict_note`：未找到可行布阵时如实汇报“未找到可行解”，可能对应当前模型/候选池/敌方日志推断口径下无解或搜索未覆盖，不能把启发式搜索说成证明无解，也不能据此发挑战。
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
  排行按时代、图鉴战力、职业缺口、属性覆盖与本地关卡可执行性综合评分；`acquisitionType` 区分直接挑战/挑战进化/活动进化/直接领取（直接领取仅纳入免费活动参与类，排除充值 VIP、皮肤抽奖、商城/兑钻/通行证等付费途径）；`--claims-only` 只看直接领取、`--evolutions-only` 只看挑战/活动进化。`requiresLiveCheck=true` 表示入口是否仍开放、领取条件与进化规则需在已登录游戏内核对，`canLocalConfirm=false` 表示尚无本地关卡模型，不能直接 solve/confirm 或发挑战。
    默认只筛 `[灵初]`、`[神运]` 两个时代。
- 直接领取候选要用 `scripts/aoqi-claim-check.py` 做只读实时核验，不能把离线 `direct_claim` 当成已确认可领取：
  ```bash
  python3 scripts/aoqi-claim-check.py --candidates ../aoqi-challenge-candidates.json \
      --cdp http://127.0.0.1:9333 --out ../aoqi-claim-check.json
  # 无已登录页面且用户允许时才用 --headless --chromium ...
  python3 scripts/aoqi-claim-check.py --candidates ../aoqi-challenge-candidates-claims.json \
      --raw-probes /tmp/aoqi-claim-check-raw-probes.json --out ../aoqi-claim-check.json
  ```
  脚本只调用已内置入口的只读 getInfo/荣誉勋章协议探针，输出 `claimable / not_ready / already_obtained / unsupported / error` 与证据；并结合 `docs/data/pet-evo-config.json` 与 `--owned` 账号拥有缓存（默认 `../aoqi-owned.json`，文件不存在时拥有状态记未知而不猜测）输出 `evolution`：目标 raceId、前置形态 raceId/名称、是否拥有、`直接领取1只1级` / `放入前一形态进化继承` 两条路线是否可用与推荐路线（神运前置继承全部养成，
    非神运只继承部分养成）。不抽字、不点亮、不购买、不领取、不触发进化，不为未知入口猜测结论；结果和原始探针响应只写仓库外，禁止提交账号数据。
- 领取/进化上述「点亮文字」活动精灵走 `scripts/aoqi-claim-apply.py`（只支持 `lingchukala / lingchuuriel / lingchuxi / lingchuvictoria / lingchuzhugeliang`；默认只读预览；`--apply` 在发送 `1022_1` 前会用当前会话实时读取背包+仓库并刷新 `aoqi-owned.json`，刷新失败则零写入中止，摘要输出 `ownedRefresh`；可用 `--owned-out` 指定缓存路径）：
  ```bash
  # 只读预览：核对活动状态、前置形态所在位置与路线
  python3 scripts/aoqi-claim-apply.py --cdp http://127.0.0.1:9333 --out ../aoqi-claim-apply-preview.json
  # 用户明确点名领取后：必须带 --activities 和用户原话
  python3 scripts/aoqi-claim-apply.py --headless --chromium /usr/local/bin/chromium \
      --activities lingchukala,lingchuuriel,lingchuxi,lingchuvictoria,lingchuzhugeliang \
      --apply --user-said "可以，你去按要求领取" --out ../aoqi-claim-apply.json
  ```
  脚本按官方 `PetEvoPanelClient.evoPet` 协议发送 XT `1022_1`：`{ci,pi,ri,evi,ch}`，`pi=-1,ch=0` 为直接领取1只1级，`pi=前置精灵实例id,ch=1` 为放入进化（`evi` 取 `pet-evo-config.json` 的 `cmdEvoId`）。`--mode auto`（默认）有已拥有前置走进化，否则直接1级；前置在仓库时先 `PetDataService.sendPet2Package` 取回背包，背包容量不足则拒绝执行。
    逐只发送、相邻约 1 秒、任一失败立即停止不重试；不消耗钻石、不碰其它活动；无论成败都回读活动 `ho/hg`、背包与仓库，校验目标精灵入包且活动转为已获得，结果与账号数据只写仓库外。


### 逐梦之途挑战失败后的本地模拟回退

- 直接单次实战（`--op challenge` / `challenge-boss` / `try-use-pass --apply`）响应 `br.win != 0` 时，`scripts/aoqi-newbietraining.py` 自动执行回退准备：按挑战前
  `before` 状态（`curm/curn/ps`）与 `newbietraining-stages.json` 生成 `stopContext`（含 `levelIndex/enemyTeamId/stageId`），把失败场次 `br` 落盘到仓库外（
  `--battle-log-dir` 或输出文件同级 `<stem>-battlelogs/`），
  在同一只读会话查询敌方队伍 JSON，并把临时结果写入仓库外后调用 `scripts/aoqi-newbietraining-fallback.py`；`--fallback-mode background|sync|none` 控制回退方式：默认 `background` 用独立会话后台启动回退并写 `<fallbackOut>.log`，失败结果与战报落盘后立即退出（`fallback.status=running/pid/logPath`），不再被外层超时拖住；`sync` 保留旧同步阻塞，`none` 跳过；
  全程向 stderr 输出 `[progress +Xs]`。结果 JSON 写 `battleLost=true`、`stopReason=battle-lost`、`stopContext`、`battleLogPath`、`enemyTeamPath`、`steps` 与 `fallback`（状态/输出路径/`sim`）。回退只读本地数据，本身不发送新的挑战请求；但回退完成不是流程终点：按主 SKILL「挑战失败不得停止」，必须立即用背包内可上阵候选池（`bag=pack`，禁止直接用含仓库/租赁精灵的全量池；
  普通池排除 `summonerId>0` 契约兽，但背包存在合法契约配对时必须用 `--summon-pair 召唤师sid:契约兽sid` 把契约兽补入并求 7 位阵，禁止只出 6 人阵）在仓库外求解、运行多 seed `sim/confirm.py` 确认、把 sid 映射为背包实例 id 并 `set-formation` 回读校验后再次发起挑战；再次失败继续同一流程，直到通关；缺模型时必须按官方技能原文逐只整段补充建模、补测试并导出 `modeled-sids.json` 后重新求解，缺面板时补齐/刷新面板，均不得作为停止理由；
  只有本地无解、掉线、停服、凭据失效或用户明确打断等硬阻塞才停止。不得停在“已进入本地模拟”，不得等待用户再次下达“继续挑战”。
- `scripts/aoqi-newbietraining.py auto-challenge --battle-log-dir <仓库外目录>` 会把每场实战回包中的服务端 `br` 落盘为逐回合日志（`battle-<seq>-<bi>.json`，保留 `raw`
  与回合摘要；活动 `br.fr` 为分段列表时合并各段 `rl` 计算回合）。战斗失败步骤在结果中记录 `battleLogPath` / `battleLogSummary`，停止时在 `stopContext` 记录
  `mapId/nodeId/nodeName/levelIndex/levelType/typeParams/enemyTeamId/stageId`。
- 直接单次挑战失败（`br.win != 0`）或启发式候选全部失败（`stopReason=battle-lost`）后必须运行 `scripts/aoqi-newbietraining-fallback.py`，它只读本地结果/敌队/日志，不连接游戏：

  ```bash
  python3 scripts/aoqi-newbietraining-fallback.py \
      --result ../aoqi-newbietraining.json \
      --enemy-team ../aoqi-enemy-team-m6n45l3.json \
      --out ../aoqi-newbietraining-fallback.json
  ```

  - 优先读取已有 `sim/stages/<stageId>.json`，并用服务端日志校准敌方生命、双方初始气势（`enemy_initial_vigour` / `own_initial_vigour`）并删除旧的 `enemy_stargod_mode`
    字段（不覆盖日志未观测的攻防字段）；校准同时按战斗日志伤害反推 `enemy_panel.pa/pd/ma/md`（每单位至少 3 条有效命中取中位数，2 条时仅当两者相差 ≤35% 取均值；按属性克制/暴击/格挡修正，排除击杀截断/免疫/未命中/非正样本），写入
    `enemy_inference` 审计与 `calibrationDiffs`；
    未达到样本门槛的字段保留模型基础值并列入 `unmodeled`；旧关卡里的 `rule.turn_mode="cycle"`/`rule.cycle_first_side` 会改回 `turn_mode="all"` 并移除 `cycle_first_side`，随后合并官方关卡规则；敌方生命校准后还会按引擎 `battle_start` 实际 `max_hp` 反推 `enemy_panel.life`：服务端 `br` 的 `maxHp` 已含英雄技光环（如 +50000）与模型自带生命倍率，脚本通过探测引擎对该单位 `panel.life` 的线性响应求真正前面板值，
    避免把战后 `maxHp` 直接写入面板导致光环/倍率重复叠加；
  - 本地关卡缺失时，用敌方队伍 `pose` 生成仓库外 `<stageId>.stage.json` 草稿：站位按 `cell = slot - 1`，敌方生命取服务端 `br.or.team[1]...cts[].maxHp`，初始气势按日志双方 `cts[].vigour` 写入 `own_initial_vigour` / `enemy_initial_vigour`（敌方 `vigour >= 100` 或 `vigour < 100` 但日志首次动作超杀时写入 `[回气储备]=1`），缺少敌方队伍 JSON 时从服务端战报 `or.team[1]` 快照恢复站位；
    敌方模型优先按 `raceId` 同名模型文件解析、关卡条目写入 `raceId`，模型声明 `contract_owner_raceId` 且日志出现伴随单位时写入 `enemy_contracts`，写入 `rule.turn_mode="all"`（旧草稿里的 `cycle`/`cycle_first_side` 在保存前改回并移除）；草稿生成后同样按战斗日志伤害反推敌方攻防面板并写入 `enemy_inference`，不写 `enemy_stargod_mode`；
    并按 `mapId/nodeId/levelIndex` 从 `scripts/data/newbietraining-stages.json` 的官方 `LEVEL_CONFIG.rule` 写入 `rule.text`/`rule.officialRule`：
      `需N个大回合（内）击杀所有敌人或胜利` 转 `rule.win_condition` 与 `rule.round_start_winner={"side":"B","round":N+1}`，`击杀所有敌人即可获胜` 转 `eliminate_all`，职业强化仅有明确
      `%/倍` 数值时写入 `rule.role_stat_buffs`，
    `我方/敌方打出无法行动效果时，秒杀对手` 写入 `rule.stun_kill_sides`，`己阵生效X通灵技时，全阵双攻+N万，双防+M万` 解析为 `rule.soul_skills_sids` 与按属性字典 `rule.stats_add`（引擎在 `battle_start` 后对满足通灵师条件的己阵生效），其余未建模条款（如“神平衡职业双攻和双防大幅提升”无倍率）全部写入 `rule.unmodeled_effects`，同行复合条款逐段审计；
      回退求解默认传 `--policy column`，`--summon-pair 召唤师模型sid:契约兽模型sid` 可透传 `sim/solve.py` 并自动把普通位上阵数 +1（用于 7 位契约阵）；
    其余规则字段不臆造并在 `calibrationDiffs` 记录来源；
  - 敌方模型、候选池、实际面板齐全时调用 `sim/solve.py --stage-file <stage.json> ...` 做本地布阵求解并将命令行/日志写入结果；缺模型或账号模拟输入时返回码 3 且 `sim.status=blocked-missing-data`，列出 `missingModels` / `missingLocalInputs`，不执行求解；该返回码只是“待补齐数据”的中间状态，不是停止条件：缺模型时按主 SKILL 从官方技能原文整段补充模型、补测试并 `scripts/export_modeled.py`，缺实际面板时刷新面板，
    然后重新求解并继续挑战；
  - 官方规则存在 `rule.unmodeled_effects`（如节点38“神平衡职业双攻和双防大幅提升”只有文字没有倍率）时，回退不执行求解，返回码 3 且 `sim.status="blocked-unmodeled-rule"`、`ruleUnmodeledEffects` 列出未建模条款；`sim/solve.py` 对这类关卡返回 `incomplete_rule_model` 而不是 `no_solution_found`，`sim/confirm.py` 列入 `rule_gaps` 且不得给出 `confirmed`。
    必须先补齐规则数值/引擎建模（`rule.role_stat_buffs` 等）再求解，不能臆造倍率或把不完整模拟当成无解。
  - `--no-solve` 只生成/校准关卡；`--stage-file` 同样可用于 `sim/solve.py` 与 `sim/confirm.py`，允许直接验证仓库外草稿，不把草稿写回仓库。
- **同阵刷关默认至少 10 次**：直接单次 `challenge` / `challenge-boss` / `try-use-pass --apply` 与本文件涉及的 `auto-challenge`、`scripts/aoqi-newbietraining-loop.py` 对同一小关同一阵容的已结算战败默认连续刷关 10 次（`--same-lineup-tries`，默认 10）：每次失败继续原阵再战并输出 `battle-retry` /
  `[progress +Xs]` 进度，结果 JSON 记录 `battleAttempts`（直接挑战）或 `battle-retry` 步骤（auto-challenge / 闭环）与 `sameLineupTries`；
  中途获胜立即停止，刷满 10 次仍失败才切换下一候选阵、进入失败回退/校准换阵或判定 `battle-lost`。回包无 `br` 的未结算重试仍由 `--battle-retry-limit` 单独控制，不混入同阵刷关次数。闭环刷满后必须先读官方通用挑战攻略（见下条），只有无可用官方攻略时才进入本地校准/求解。
- **官方通用挑战攻略读取（`normalchallengestrategies` / XT `1036_1`）**：`scripts/aoqi-challenge-strategies.py` 包装只读 `1036_1 {id: teamId}`（`scripts/aoqi-newbietraining.py --op strategy` 同一入口；参数 `--team-id` 或 `--map-id --node --level-index` 从关卡 `typeParams` 解析，结果只写仓库外）。
  `ofl.ps` 的 9 段数字是槽位到 `ofl.cl` 中 `id`（1 基）的映射而不是 raceId；解析时按 `ps[i] -> cl[id]` 取 `r/s/n`。拥有判定按 `docs/data/pet-evo-config.json` 的
    `requiredRaces` 构造无向进化链族并与背包+仓库快照比对（同官方 `PetDataService.getPetRelatives` 口径）；官方 `ofl.cl` 槽位按族判断已拥有后，若精确 raceId 有背包/仓库实例则映射为账号实例 id（优先背包，
    仓库实例加入 `moveToPack` 由闭环先 `sendPet2Package` 取回再写阵）；
  所有槽位可映射时输出 `accountFormation.ps`（9 槽实例 id 串）供闭环写阵直接挑战，不先走本地校准。缺失精灵按 `evoType` 与逐梦之途当前状态判断：`evoType=1/3`（直接新获得/新获得或进化）须对应 `PetOpen`
    节点已通过且当前地图 `curpo=true`、`curpg!=true`、且账号未拥有目标或沿 `requiredRaces` 有向边可达的后继进化形态，才输出 `directClaimAvailable=true`、`directClaimSources`（含
    `1022_1 {pi:-1, ri, evi, ch:0}` 模板与 `scripts/aoqi-pet-evo.py --ri <raceId> --pi -1` 提示）和节点信息，
  闭环以 `strategy-missing-pet-direct-claimable` 停下提示用户确认领取，不代发领取写请求；`curpo=false` 表示节点已通过但通关奖励 `1034_2_20` 未领，只提示先 `pass-reward`；`curpg=true` 或已拥有后继形态时不可再声称可直接新获得；非当前地图缺 `curpo/curpg` 记 `needs_verification`，不得把该缺精灵当“不可获得/无解”阻塞。
    完整只读汇总走 `scripts/aoqi-newbietraining.py --op claimable` 的 `claimablePets`（`directClaimablePets` 仅列 `direct_claim_available`）；
  `evoType=2` 缺前置时 `directClaimAvailable=false` 并写明前置进化路线。`1036_5/6/7` 写命令（上传模式/点赞/复制阵容）未包装，禁止发送。
- 挑战响应中的服务端战斗日志可在 `apply` 追加 `--battle-log-out <仓库外 JSON>` 捕获：从 XT 响应 `params.br`（或 service 请求参数中的 `br`）提取原始战斗结果，写入 `raw` 原始对象及 `battleId/winnerRaw/isWin/roundCount/rounds/dropsRaw/expRaw` 摘要；未找到 `br` 时在 `battleLogError` 记录原因且不改写发送成功状态。日志文件必须仓库外且拒绝覆盖已有文件；
  service 响应若只返回序列化对象且请求参数不含 `br`，需另设捕获层，脚本不擅自增加全局 socket 拦截。


### 挑战失败单命令闭环与战报回放门禁

- **回放门禁** `sim/replay_gate.py`：每次实战失败并完成关卡校准后、重新求解/写阵/再次开战前必须运行，核对四类事实：①双方初始气势与日志 `cts[].vigour` 一致（`own_initial_vigour` 必须显式匹配，同格 owner+伴随单位按 `raceId` 匹配，敌方 `<100` 须显式或带 `回气储备`）；②契约复生：模型带 `revives` 且由 `grant_revive` 指向某契约 `sid` 时，该契约精灵必须在本阵；
  ③进场 `maxHp`：用引擎 `Battle` 执行 `_assign_dragon_lord_authority` + `battle_start` 后与日志 `maxHp` 比较（默认相对容差 2%）；④结果与主行动序列：在给定 seed 中至少一个 seed 复现真实胜负且前 `min(3, 实际主行动数)` 个主行动（阵营/站位/普攻或超杀）一致；服务端 `rl` 带 `seqa/seqb` 时按余队列还原固定循环队列（排除额外出手/伴随单位/多段重复），无余队列旧日志回退每方每 `pr` 首个动作。
  退出码 `0` 通过、`2` 不一致、`1` 输入错误；输出 `schema=aoqi-replay-gate/1`，结果写仓库外。门禁不一致时不得盲打；若己方 `maxHp` 不一致应先用 `aoqi-refresh.py --need panels --panel-sids ...` 刷新对应面板再复跑，仍不一致或气势/契约/行动序列异常则修模型/关卡。
- **单命令闭环** `scripts/aoqi-newbietraining-loop.py`（账号挑战命令，只在用户明确要求继续挑战时运行；纯项目改进轮不得执行）：在同一 `AQLibClient` 浏览器会话内循环执行「发起挑战 → 战败落盘日志/敌队 →
  优先只读读取官方攻略 `1036_1`（完整阵容映射实例并写阵继续挑战；缺可直接新获得精灵则停下提示用户确认领取）→ 无可用攻略时同步运行 `aoqi-newbietraining-fallback.py --no-solve` 校准关卡 →
  `sim/replay_gate.py` 门禁（己方进场生命不符时定点刷新面板）→ `sim/solve.py` 求解（stage/
  pool/panel/profile/模型未变时命中仓库外 `solve-cache.json` 复用）→ 依序刷新候选面板并用 `sim/confirm.py --battle-seeds ... --jobs ...` 多 seed 并行确认 → 模型名映射背包实例 id → `set-formation` 写阵回读 → 立刻再次挑战」，
  直到通关或硬阻塞。同一小关同一阵容已结算战败默认连续刷关 10 次（`--same-lineup-tries`，中途获胜即停），刷满仍败才落盘日志并优先读取官方攻略，再进入校准换阵；官方攻略结果写入 `strategy-attempt<N>.json` 与 `loop-state.json` 的 `officialStrategy`；传 `--summon-pair 召唤师实例id:契约兽实例id` 时按快照配对解析玩家版模型 sid、总上阵数为有效 `--slots+1`（默认 7），solve/confirm 同步强制 `cell1`=召唤师、`cell2`=契约兽并纳入求解缓存键。
  每步向 stderr 输出 `[progress +Xs]` 并原子更新仓库外 `loop-state.json` 检查点（步骤、耗时、stopReason）；默认 `--max-attempts 0` 不限制次数，可用 `--max-attempts` / `--max-duration-sec` 做短批次。只有本地无解（`no-solution-found`）、回放门禁/确认失败（`replay-gate-failed`/`confirm-failed`）、缺数据/面板刷新失败、掉线/停服/凭据失效或用户中断（`user-interrupt`）等硬阻塞才停止，
  不得因候选耗尽停下；写阵/挑战需显式 `--user-said` 记录用户原话，且必须传 `--hero-skill/--psychics-skill/--affix` 防止换阵清空配置；`--summon-pair 召唤师实例id:契约兽实例id`（如 `OWNER_PET_ID:CONTRACT_PET_ID`）校验快照 `summonerId/summonedId` 双向一致并解析玩家版模型 sid，自动按有效 `--slots+1`（默认 7）传 `--summon-pair` 给 solve/confirm、按配对映射背包实例并在写阵前调用契约校验，
  纳入求解缓存键。示例：
  ```bash
  python3 scripts/aoqi-newbietraining-loop.py --user-said "继续挑战" \
      --stage-file ../m6n46l3-calibrated.stage.json \
      --hero-skill 306718 --psychics-skill 806471 --affix 4 \
      --summon-pair OWNER_PET_ID:CONTRACT_PET_ID \
      --confirm-seeds 1,2,3,4,5,6,7,8,9,10,42,60 --confirm-jobs 4 \
      --max-duration-sec 600 --cdp http://127.0.0.1:9333
  ```
  状态、战报日志、校准关卡、求解/确认输出与最终结果均写 `--out-dir`（默认仓库上级 `aoqi-challenge-loop/`，拒绝写入仓库）；`--out-dir` 已有 `solve-cache.json` 且输入哈希一致时直接复用求解结果。
